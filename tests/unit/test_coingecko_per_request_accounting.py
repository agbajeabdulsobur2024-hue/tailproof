"""Per-request CoinGecko accounting (WS7 GAP 52, spec §17 ID 52, §6.2).

Synthetic fixtures + mocked transport only — these prove the code
runs; they are NOT historical validation and must never be
presented as such. Zero live CoinGecko calls.

Covered: every attempt produces exactly one record (timestamp,
endpoint, attribution, classification, cost); retries are recorded
per attempt, never merged; 429 / 5xx / timeout / transport failures
are classified and never dropped or counted as success; cached and
breaker-refused records cost zero and are labelled as such; the
ledger survives a restart without losing the usage position or
double-counting; retention trimming keeps reconciliation exact.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tailproof.providers.coingecko.accounting import (
    RequestAccounting,
    classify_status,
    classify_transport_error,
)
from tailproof.providers.coingecko.client import CoinGeckoClient
from tailproof.providers.coingecko.errors import TransportError

WSOL = "So11111111111111111111111111111111111111112"
TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
INVESTIGATION_ID = "inv-0123456789abcdef0123456789abcdef"
TASK_ID = "task-abcdef0123456789abcdef0123456789"


def _trade(i, *, volume="10.00", tx=None):
    return {
        "id": f"trade-{i}",
        "attributes": {
            "tx_hash": tx or f"sig{i:04d}",
            "block_timestamp": "2026-10-28T19:12:04Z",
            "kind": "buy",
            "volume_in_usd": volume,
            "from_token_address": WSOL,
            "to_token_address": TOKEN,
            "from_token_amount": "0.1",
            "to_token_amount": "100",
            "price_from_in_usd": "100.0",
            "price_to_in_usd": "0.001",
        },
    }


def _page(trades, next_cursor=None):
    return {"data": trades, "meta": {"next_cursor": next_cursor}}


class FakeTransport:
    """Mocked transport: scripted (status, headers, body) per request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def request(self, method, path):
        self.requests.append((method, path))
        if not self.responses:
            raise AssertionError(f"unexpected request {method} {path}")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _client(transport, **kw):
    kw.setdefault("sleep", False)
    accounting = kw.pop("accounting", None) or RequestAccounting()
    return CoinGeckoClient(transport, accounting=accounting, **kw)


def _assert_record_shape(record, *, endpoint, status, outcome):
    """The fields spec §17 ID 52 requires on every record."""
    assert record["seq"] >= 1
    assert record["id"] == f"req-{record['seq']}"
    # ISO UTC timestamp, seconds precision, Z-suffixed.
    ts = record["timestamp"]
    assert ts.endswith("Z") and len(ts) == 20, ts
    assert record["endpoint"] == endpoint
    assert record["method"] == "GET"
    assert record["status"] == status
    assert record["outcome"] == outcome
    assert isinstance(record["attempt"], int) and record["attempt"] >= 1
    assert isinstance(record["cost_calls"], int)
    assert record["total_calls_after"] >= 0
    assert record["source"] in ("live", "cache", "breaker")


# -- classification helpers -------------------------------------------------

def test_classify_status_covers_the_taxonomy():
    assert classify_status(200) == ("success", None)
    assert classify_status(429) == ("failure", "rate_limit")
    assert classify_status(500) == ("failure", "server_error")
    assert classify_status(503) == ("failure", "server_error")
    assert classify_status(400) == ("failure", "client_error")
    assert classify_status(401) == ("failure", "client_error")
    assert classify_status(404) == ("failure", "client_error")
    assert classify_status(None) == ("failure", "transport_error")


def test_classify_transport_error_distinguishes_timeouts():
    assert classify_transport_error(TimeoutError("timed out")) == "timeout"
    assert classify_transport_error(
        TransportError("network failure calling /ping: timed out")
    ) == "timeout"
    assert classify_transport_error(
        TransportError("helper subprocess failed for /ping: boom")
    ) == "transport_error"


# -- success ------------------------------------------------------------------

def test_success_record_carries_all_required_fields(tmp_path):
    path = tmp_path / "accounting.json"
    t = FakeTransport([(200, {}, {"status": "ok"})])
    client = _client(t, accounting=RequestAccounting(path))
    assert client.ping() == {"status": "ok"}
    records = client.accounting.all_records()
    assert len(records) == 1
    _assert_record_shape(
        records[0], endpoint="/ping", status=200, outcome="success"
    )
    assert records[0]["error_kind"] is None
    assert records[0]["attempt"] == 1
    assert records[0]["cost_calls"] == 1
    assert records[0]["total_calls_after"] == 1
    assert records[0]["task_id"] is None
    assert records[0]["investigation_id"] is None
    assert client.accounting.total_calls == 1


# -- retries: per attempt, never merged ---------------------------------------

def test_429_retry_records_each_attempt_separately(tmp_path):
    path = tmp_path / "accounting.json"
    t = FakeTransport([
        (429, {"Retry-After": "0"}, {"error": "rate limited"}),
        (200, {}, _page([_trade(1)])),
    ])
    client = _client(t, accounting=RequestAccounting(path))
    result = client.trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 1
    records = client.accounting.all_records()
    assert len(records) == 2  # one per attempt, never merged
    first, second = records
    assert first["seq"] + 1 == second["seq"]
    assert first["id"] != second["id"]
    _assert_record_shape(
        first,
        endpoint=f"/onchain/networks/solana/pools/{POOL}/trades/range",
        status=429, outcome="failure",
    )
    assert first["error_kind"] == "rate_limit"
    assert first["attempt"] == 1
    assert first["cost_calls"] == 1
    _assert_record_shape(
        second,
        endpoint=f"/onchain/networks/solana/pools/{POOL}/trades/range",
        status=200, outcome="success",
    )
    assert second["attempt"] == 2
    assert second["cost_calls"] == 1
    # The aggregate counts both attempts (unchanged behaviour).
    assert client.accounting.total_calls == 2
    summary = client.accounting.summary()
    assert summary["calls_by_status"]["429"] == 1
    assert summary["calls_by_status"]["200"] == 1


def test_500_exhaustion_records_every_attempt_as_failure():
    t = FakeTransport([(500, {}, {"error": "boom"})] * 5)
    client = _client(t, max_retries=2)
    with pytest.raises(Exception, match="CoinGecko HTTP 500"):
        client.ping()
    records = client.accounting.all_records()
    assert len(records) == 3  # initial + 2 retries
    assert [r["attempt"] for r in records] == [1, 2, 3]
    assert all(r["outcome"] == "failure" for r in records)
    assert all(r["error_kind"] == "server_error" for r in records)
    assert all(r["status"] == 500 for r in records)
    assert all(r["cost_calls"] == 1 for r in records)
    assert client.accounting.total_calls == 3
    assert client.accounting.requests_by_outcome == {"failure": 3}


def test_timeout_is_classified_timeout_and_counted_as_failure():
    t = FakeTransport([TransportError("network failure calling /ping: timed out")] * 3)
    client = _client(t, max_retries=2)
    with pytest.raises(TransportError):
        client.ping()
    records = client.accounting.all_records()
    assert len(records) == 3
    assert all(r["outcome"] == "failure" for r in records)
    assert all(r["error_kind"] == "timeout" for r in records)
    assert all(r["status"] is None for r in records)
    assert client.accounting.total_calls == 3
    assert client.accounting.summary()["calls_by_status"]["no_response"] == 3


def test_transport_error_without_timeout_is_transport_error():
    t = FakeTransport([TransportError("helper returned unparseable output")] * 2)
    client = _client(t, max_retries=1)
    with pytest.raises(TransportError):
        client.ping()
    records = client.accounting.all_records()
    assert len(records) == 2
    assert all(r["error_kind"] == "transport_error" for r in records)


def test_400_not_retried_single_client_error_record():
    t = FakeTransport([(400, {}, {"error": "bad range"})])
    client = _client(t)
    with pytest.raises(Exception, match="CoinGecko HTTP 400"):
        client.ping()
    records = client.accounting.all_records()
    assert len(records) == 1
    assert records[0]["outcome"] == "failure"
    assert records[0]["error_kind"] == "client_error"
    assert records[0]["attempt"] == 1
    assert client.accounting.total_calls == 1


# -- attribution ---------------------------------------------------------------

def test_request_context_attributes_records():
    t = FakeTransport([(200, {}, {"status": "ok"})])
    client = _client(t)
    client.set_request_context(
        task_id=TASK_ID, investigation_id=INVESTIGATION_ID, mint=TOKEN
    )
    client.ping()
    record = client.accounting.all_records()[0]
    assert record["task_id"] == TASK_ID
    assert record["investigation_id"] == INVESTIGATION_ID
    assert record["mint"] == TOKEN
    # requests_for finds it by investigation and by task.
    assert client.accounting.requests_for(
        investigation_id=INVESTIGATION_ID
    ) == [record]
    assert client.accounting.requests_for(task_id=TASK_ID) == [record]
    assert client.accounting.requests_for(
        investigation_id="no-such-investigation"
    ) == []


def test_clear_request_context_drops_attribution():
    t = FakeTransport([(200, {}, {"status": "ok"})] * 2)
    client = _client(t)
    client.set_request_context(investigation_id=INVESTIGATION_ID, mint=TOKEN)
    client.ping()
    client.clear_request_context()
    client.ping()
    first, second = client.accounting.all_records()
    assert first["investigation_id"] == INVESTIGATION_ID
    assert second["investigation_id"] is None
    assert second["mint"] is None


def test_requests_for_ignores_other_investigations_records():
    # A fresh client loads the shared ledger tail on construction,
    # so all_records() carries earlier runs — per-run reads must
    # filter by investigation id, never take the whole tail.
    accounting = RequestAccounting()
    accounting.record_request(
        "/ping", status=200, investigation_id="inv-a"
    )
    accounting.record_request(
        "/ping", status=200, investigation_id="inv-b"
    )
    accounting.record_request(
        "/ping", status=200, investigation_id="inv-a"
    )
    assert len(accounting.all_records()) == 3
    assert [
        r["seq"]
        for r in accounting.requests_for(investigation_id="inv-a")
    ] == [1, 3]
    assert [
        r["seq"]
        for r in accounting.requests_for(investigation_id="inv-b")
    ] == [2]


def test_request_seq_property_is_monotonic():
    accounting = RequestAccounting()
    assert accounting.request_seq == 0
    accounting.record_request("/ping", status=200)
    assert accounting.request_seq == 1


def test_requests_for_requires_an_id():
    accounting = RequestAccounting()
    with pytest.raises(ValueError, match="needs investigation_id"):
        accounting.requests_for()


# -- cached / breaker-refused: zero live cost, labelled ------------------------

def test_cached_record_costs_zero_and_never_counts_as_live(tmp_path):
    path = tmp_path / "accounting.json"
    accounting = RequestAccounting(path)
    record = accounting.record_request(
        "/key", method="GET", outcome="cached", source="cache",
        investigation_id=INVESTIGATION_ID,
    )
    _assert_record_shape(record, endpoint="/key", status=None, outcome="cached")
    assert record["cost_calls"] == 0
    assert record["total_calls_after"] == 0
    assert record["source"] == "cache"
    assert record["investigation_id"] == INVESTIGATION_ID
    # Aggregates are untouched: a cached read is not a live call.
    assert accounting.total_calls == 0
    assert accounting.calls_by_endpoint == {}
    assert accounting.calls_by_status == {}
    assert accounting.requests_total == 1
    assert accounting.requests_by_outcome == {"cached": 1}


def test_breaker_refused_record_costs_zero(tmp_path):
    path = tmp_path / "accounting.json"
    accounting = RequestAccounting(path)
    record = accounting.record_request(
        "investigation:start", method="POST",
        outcome="breaker_refused", error_kind="breaker_refused",
        source="breaker", investigation_id=INVESTIGATION_ID, mint=TOKEN,
    )
    assert record["outcome"] == "breaker_refused"
    assert record["error_kind"] == "breaker_refused"
    assert record["cost_calls"] == 0
    assert record["source"] == "breaker"
    assert record["mint"] == TOKEN
    assert accounting.total_calls == 0
    assert accounting.requests_by_outcome == {"breaker_refused": 1}


def test_unknown_outcome_and_negative_cost_are_rejected():
    accounting = RequestAccounting()
    with pytest.raises(ValueError, match="unknown accounting outcome"):
        accounting.record_request("/ping", outcome="mystery")
    with pytest.raises(ValueError, match="cost_calls must be >= 0"):
        accounting.record_request("/ping", cost_calls=-1)


# -- legacy entry point ---------------------------------------------------------

def test_record_legacy_entry_point_unchanged(tmp_path):
    path = tmp_path / "accounting.json"
    accounting = RequestAccounting(path)
    assert accounting.record("/ping", 200) == 1
    assert accounting.record("/ping", 429) == 2
    assert accounting.total_calls == 2
    assert accounting.calls_by_status == {"200": 1, "429": 1}
    records = accounting.all_records()
    assert len(records) == 2
    assert [r["outcome"] for r in records] == ["success", "failure"]


# -- persistence / restart recovery --------------------------------------------

def test_restart_recovery_totals_seq_and_records_survive(tmp_path):
    path = tmp_path / "accounting.json"
    t = FakeTransport([
        (429, {}, {}),
        (200, {}, _page([_trade(1)])),
        (200, {}, {"status": "ok"}),
    ])
    client = _client(t, accounting=RequestAccounting(path))
    client.trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    client.ping()
    assert client.accounting.total_calls == 3

    # Simulate a process restart: a fresh instance on the same path.
    reloaded = RequestAccounting(path)
    assert reloaded.total_calls == 3
    assert reloaded.requests_total == 3
    assert reloaded.requests_by_outcome == {"failure": 1, "success": 2}
    records = reloaded.all_records()
    assert len(records) == 3
    assert [r["seq"] for r in records] == [1, 2, 3]
    assert records[0]["outcome"] == "failure"
    assert records[0]["error_kind"] == "rate_limit"

    # The next record continues the sequence — no reuse, no double count.
    reloaded.record_request("/ping", status=200)
    assert reloaded.all_records()[-1]["seq"] == 4
    assert reloaded.all_records()[-1]["total_calls_after"] == 4
    assert reloaded.total_calls == 4
    assert reloaded.reconcile()["consistent"] is True


def test_ledger_is_append_only_jsonl(tmp_path):
    path = tmp_path / "accounting.json"
    ledger = tmp_path / "accounting.requests.jsonl"
    t = FakeTransport([(200, {}, {"status": "ok"})])
    _client(t, accounting=RequestAccounting(path)).ping()
    assert ledger.exists()
    lines = ledger.read_text().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["id"] == "req-1"
    assert entry["endpoint"] == "/ping"
    assert entry["outcome"] == "success"
    # The aggregate state file carries the ledger counters too.
    state = json.loads(path.read_text())
    assert state["total_calls"] == 1
    assert state["requests_total"] == 1
    assert state["request_seq"] == 1
    assert state["requests_by_outcome"] == {"success": 1}


def test_reconcile_is_consistent_after_mixed_traffic(tmp_path):
    path = tmp_path / "accounting.json"
    accounting = RequestAccounting(path)
    accounting.record_request("/ping", status=200)
    accounting.record_request("/ping", status=429)
    accounting.record_request("/key", outcome="cached", source="cache")
    accounting.record_request(
        "investigation:start", outcome="breaker_refused",
        error_kind="breaker_refused", source="breaker",
    )
    result = accounting.reconcile()
    assert result["consistent"] is True
    assert result["total_calls"] == 2
    assert result["ledger_records"] == 4
    assert result["ledger_live_calls"] == 2
    assert result["requests_total"] == 4


def test_reconcile_detects_a_lost_state_file(tmp_path):
    path = tmp_path / "accounting.json"
    accounting = RequestAccounting(path)
    accounting.record_request("/ping", status=200)
    accounting.record_request("/ping", status=200)
    assert accounting.reconcile()["consistent"] is True
    # The aggregate state file is lost; the ledger survives. The
    # loss is reported, not smoothed over — totals restart from
    # zero while the ledger still holds the evidence.
    path.unlink()
    reloaded = RequestAccounting(path)
    assert reloaded.total_calls == 0
    assert reloaded.reconcile()["consistent"] is False
    # ...but the sequence still continues past the surviving
    # ledger, so no record id is ever reused.
    record = reloaded.record_request("/ping", status=200)
    assert record["seq"] == 3


def test_corrupt_ledger_lines_are_skipped_on_load(tmp_path):
    path = tmp_path / "accounting.json"
    ledger = tmp_path / "accounting.requests.jsonl"
    accounting = RequestAccounting(path)
    accounting.record_request("/ping", status=200)
    with ledger.open("a") as handle:
        handle.write("this is not json\n")
        handle.write(json.dumps({"no": "seq here"}) + "\n")
    reloaded = RequestAccounting(path)
    assert reloaded.total_calls == 1
    assert len(reloaded.all_records()) == 1
    assert reloaded.all_records()[0]["endpoint"] == "/ping"


def test_retention_trim_keeps_totals_and_reconciles(tmp_path, monkeypatch):
    import tailproof.providers.coingecko.accounting as accounting_mod

    # Trim as soon as the bound is passed (no slack in the test).
    monkeypatch.setattr(accounting_mod, "_LEDGER_TRIM_SLACK", 0)
    path = tmp_path / "accounting.json"
    ledger = tmp_path / "accounting.requests.jsonl"
    accounting = RequestAccounting(path, max_ledger_records=3)
    for _ in range(5):
        accounting.record_request("/ping", status=200)
    assert accounting.total_calls == 5
    assert accounting.requests_total == 5
    assert len(ledger.read_text().splitlines()) == 3
    kept = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert [entry["seq"] for entry in kept] == [3, 4, 5]
    assert accounting.trimmed_records == 2
    assert accounting.trimmed_live_calls == 2
    assert accounting.reconcile()["consistent"] is True
    # The trim survives a restart too.
    reloaded = RequestAccounting(path, max_ledger_records=3)
    assert reloaded.total_calls == 5
    assert reloaded.trimmed_records == 2
    assert reloaded.reconcile()["consistent"] is True


def test_summary_includes_per_request_counts(tmp_path):
    path = tmp_path / "accounting.json"
    accounting = RequestAccounting(path)
    accounting.record_request("/ping", status=200)
    accounting.record_request("/key", outcome="cached", source="cache")
    summary = accounting.summary()
    assert summary["total_calls"] == 1
    assert summary["monthly_allowance"] == 500_000
    assert summary["remaining_allowance"] == 500_000 - 1
    assert summary["requests_total"] == 2
    assert summary["requests_by_outcome"] == {"success": 1, "cached": 1}
    assert summary["request_seq"] == 2
    assert summary["trimmed_records"] == 0


def test_recent_requests_returns_newest_first():
    accounting = RequestAccounting()
    for _ in range(3):
        accounting.record_request("/ping", status=200)
    recent = accounting.recent_requests(limit=2)
    assert [r["seq"] for r in recent] == [3, 2]


# -- concurrency: no duplicate sequence ids across instances ---------------

def test_concurrent_writers_cannot_duplicate_sequence_ids(tmp_path):
    """Regression (VERIFICATION.md §7): two RequestAccounting
    instances sharing one path must never issue the same seq.

    The defect was a cached /key read (a fresh instance per
    record, exactly what ``_record_cached_key_read`` builds)
    racing a live client's writes: both loaded the same on-disk
    sequence, both incremented in memory, both appended — two
    ledger lines sharing one id and ``requests_total``
    undercounting the ledger, so ``reconcile()`` reported
    ``consistent: false``. Six writers start together behind a
    barrier: four long-lived live instances, one fresh-instance
    cached writer and one fresh-instance breaker-refusal writer.
    """
    import threading

    path = tmp_path / "accounting.json"
    per_writer = 25
    barrier = threading.Barrier(6)
    errors: list[BaseException] = []

    def live_writer():
        try:
            accounting = RequestAccounting(path)
            barrier.wait()
            for _ in range(per_writer):
                accounting.record_request("/ping", status=200)
        except BaseException as exc:  # noqa: BLE001 - collected, asserted below
            errors.append(exc)

    def fresh_cached_writer():
        # Exactly what backend/engine.py::_record_cached_key_read
        # does: a fresh instance per record.
        try:
            barrier.wait()
            for _ in range(per_writer):
                RequestAccounting(path).record_request(
                    "/key", outcome="cached", source="cache"
                )
        except BaseException as exc:  # noqa: BLE001 - collected, asserted below
            errors.append(exc)

    def fresh_refusal_writer():
        # Exactly what backend/investigation_starter.py::
        # _record_budget_refusal does: a fresh instance per record.
        try:
            barrier.wait()
            for _ in range(per_writer):
                RequestAccounting(path).record_request(
                    "investigation:start", method="POST",
                    outcome="breaker_refused",
                    error_kind="breaker_refused", source="breaker",
                )
        except BaseException as exc:  # noqa: BLE001 - collected, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=live_writer) for _ in range(4)]
    threads += [
        threading.Thread(target=fresh_cached_writer),
        threading.Thread(target=fresh_refusal_writer),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not [t for t in threads if t.is_alive()]
    assert errors == []

    ledger = tmp_path / "accounting.requests.jsonl"
    ids = [
        json.loads(line)["id"]
        for line in ledger.read_text().splitlines()
    ]
    assert len(ids) == 6 * per_writer
    assert len(set(ids)) == len(ids), "duplicate sequence ids in ledger"
    seqs = sorted(int(item.split("-")[1]) for item in ids)
    assert seqs == list(range(1, 6 * per_writer + 1))

    # Totals stay accurate: only the live writers cost calls.
    accounting = RequestAccounting(path)
    assert accounting.requests_total == 6 * per_writer
    assert accounting.request_seq == 6 * per_writer
    assert accounting.total_calls == 4 * per_writer
    assert accounting.requests_by_outcome == {
        "success": 4 * per_writer,
        "cached": per_writer,
        "breaker_refused": per_writer,
    }
    assert accounting.reconcile()["consistent"] is True

    # ...and a fresh instance after the run continues the
    # sequence without reuse.
    record = accounting.record_request("/ping", status=200)
    assert record["seq"] == 6 * per_writer + 1
    assert accounting.reconcile()["consistent"] is True
