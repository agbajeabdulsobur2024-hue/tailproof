"""Per-request CoinGecko accounting at the backend seams (WS7 GAP 52,
spec §17 ID 52, §6.2).

Zero live CoinGecko calls: the CoinGecko client is driven by a
scripted fake transport, the usage cache is seeded directly, and
the engine is stubbed the same way test_engine_logging.py stubs
it. Covers:

- a breaker refusal is accounted (``breaker_refused``, zero live
  cost) and attached to the investigation record;
- an investigation run's requests are attributed to its
  investigation id and accumulate across runs without
  double-counting, surviving a restart of the accounting object;
- a ``/key`` read served from the 60 s cache is accounted as
  ``cached`` with zero live cost;
- ``run_investigation`` returns the run's per-request records and
  picks the investigation id up from the starter's context.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import backend.engine as engine_mod
from backend.engine import current_investigation_id, investigation_context
from backend.main import create_app
from backend.store import MemoryStore
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.client import CoinGeckoClient
from test_api import JOB_MINT, _fake_runner, _poll_completed, _test_config
from test_breaker_enforcement import _clear_cache, _seed_cache

JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


@pytest.fixture(autouse=True)
def _empty_usage_cache():
    """Each test starts with an empty usage cache (unknown)."""
    _clear_cache()
    yield
    _clear_cache()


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


def _config_with_accounting(tmp_path) -> "BackendConfig":
    return replace(
        _test_config(tmp_path),
        accounting_path=tmp_path / "accounting.json",
    )


def _ledger_records(tmp_path) -> list[dict]:
    accounting = RequestAccounting(tmp_path / "accounting.json")
    return accounting.all_records()


# -- breaker refusal ---------------------------------------------------------

def test_breaker_refusal_is_accounted_and_attached(tmp_path):
    """Unknown usage refuses the spend — and the refusal is a record.

    Zero live calls: the ledger holds one ``breaker_refused``
    record (cost 0) carrying the investigation id and mint, and
    the stored investigation record carries it too.
    """
    store = MemoryStore()
    app = create_app(
        config=_config_with_accounting(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    investigation_id = resp.json()["investigation_id"]
    record = _poll_completed(client, investigation_id)
    assert record["status"] == "failed"
    assert "CoinGecko usage unknown" in record["error"]
    assert record["coingecko_calls_this_run"] is None

    # The stored record carries the refusal.
    assert len(record["coingecko_request_records"]) == 1
    refusal = record["coingecko_request_records"][0]
    assert refusal["outcome"] == "breaker_refused"
    assert refusal["error_kind"] == "breaker_refused"
    assert refusal["cost_calls"] == 0
    assert refusal["source"] == "breaker"
    assert refusal["investigation_id"] == investigation_id
    assert refusal["mint"] == JOB_MINT

    # The durable ledger agrees, and no live call was counted.
    ledger = _ledger_records(tmp_path)
    assert len(ledger) == 1
    assert ledger[0] == refusal
    accounting = RequestAccounting(tmp_path / "accounting.json")
    assert accounting.total_calls == 0
    assert accounting.requests_by_outcome == {"breaker_refused": 1}
    assert accounting.reconcile()["consistent"] is True


# -- investigation attribution across runs ------------------------------------

def _attributed_runner(accounting_path):
    """Fake engine runner that makes real (fake-transport) CoinGecko calls.

    The calls are attributed to the investigation id the starter
    sets in context — the same attribution the real engine gets.
    """

    def _runner(mint: str, pool: str | None) -> dict:
        transport = FakeTransport([(200, {}, {"status": "ok"})] * 2)
        client = CoinGeckoClient(
            transport,
            accounting=RequestAccounting(accounting_path),
            sleep=False,
        )
        client.set_request_context(
            investigation_id=current_investigation_id(), mint=mint
        )
        client.ping()
        client.ping()
        fields = _fake_runner(mint, pool)
        # The run's own records only: the client's accounting
        # loads the shared ledger tail on construction, so
        # all_records() would also carry earlier runs.
        fields["coingecko_request_records"] = (
            client.accounting.requests_for(
                investigation_id=current_investigation_id()
            )
        )
        return fields

    return _runner


def test_investigation_requests_attributed_and_accumulate(tmp_path):
    """Two runs through the starter: 2 records each, seq 1..4, no doubles.

    Each run's records carry that run's investigation id; the
    aggregate total accumulates across runs (4 live calls); a
    fresh accounting object on the same path — the restart —
    sees the same totals and the ledger reconciles.
    """
    _seed_cache(5714)
    store = MemoryStore()
    app = create_app(
        config=_config_with_accounting(tmp_path),
        store=store,
        engine_runner=_attributed_runner(tmp_path / "accounting.json"),
    )
    client = TestClient(app)

    first = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert first.status_code == 202
    first_id = first.json()["investigation_id"]
    first_record = _poll_completed(client, first_id)
    assert first_record["status"] == "completed"
    assert len(first_record["coingecko_request_records"]) == 2
    assert all(
        r["investigation_id"] == first_id
        for r in first_record["coingecko_request_records"]
    )
    assert all(
        r["outcome"] == "success"
        for r in first_record["coingecko_request_records"]
    )
    assert all(
        r["mint"] == JOB_MINT
        for r in first_record["coingecko_request_records"]
    )

    second = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert second.status_code == 202
    second_id = second.json()["investigation_id"]
    assert second_id != first_id
    second_record = _poll_completed(client, second_id)
    assert second_record["status"] == "completed"
    assert len(second_record["coingecko_request_records"]) == 2
    assert all(
        r["investigation_id"] == second_id
        for r in second_record["coingecko_request_records"]
    )

    # Ledger: 4 records, seq 1..4 in order, 4 live calls total.
    ledger = _ledger_records(tmp_path)
    assert len(ledger) == 4
    assert [r["seq"] for r in ledger] == [1, 2, 3, 4]
    assert [r["investigation_id"] for r in ledger] == [
        first_id, first_id, second_id, second_id,
    ]
    assert all(r["cost_calls"] == 1 for r in ledger)
    accounting = RequestAccounting(tmp_path / "accounting.json")
    assert accounting.total_calls == 4
    assert accounting.requests_total == 4
    assert accounting.reconcile()["consistent"] is True


# -- cached /key read -----------------------------------------------------------

def test_cached_key_read_is_accounted_not_live(tmp_path):
    """A /key value served from the 60 s cache costs zero live calls.

    The read is still accounted — one ``cached`` record — so the
    ledger shows the health path used the cache instead of
    silently presenting a cached value as a live read.
    """
    config = _config_with_accounting(tmp_path)
    _seed_cache(5714)
    # The seeded value is a live read within its TTL: the call
    # below must be served from cache.
    value = engine_mod.get_coingecko_usage_live(config)
    assert value is not None and value["used"] == 5714
    ledger = _ledger_records(tmp_path)
    assert len(ledger) == 1
    record = ledger[0]
    assert record["endpoint"] == "/key"
    assert record["outcome"] == "cached"
    assert record["source"] == "cache"
    assert record["cost_calls"] == 0
    assert record["total_calls_after"] == 0
    accounting = RequestAccounting(tmp_path / "accounting.json")
    assert accounting.total_calls == 0
    assert accounting.requests_by_outcome == {"cached": 1}
    assert accounting.reconcile()["consistent"] is True


# -- run_investigation ----------------------------------------------------------

def _stub_engine_with_real_client(monkeypatch, tmp_path, ping_calls=2):
    """Stub the engine around a REAL CoinGecko client (fake transport).

    The stubbed ``check_mint`` makes ``ping_calls`` live calls
    through the client the engine built, then returns a completed
    outcome — so ``run_investigation``'s per-request records are
    exercised end to end without any live provider call.
    """
    transport = FakeTransport([(200, {}, {"status": "ok"})] * ping_calls)

    def _fake_check_mint(
        mint, *, coingecko, rpc, store, pool, progress,
        market_checkpoint_dir=None, geckoterminal=None,
        jupiter=None,
        jupiter_tokens=None,
        creator_checkpoint_dir=None, prior_creator_record=None,
        prior_census_record=None,
                         prior_owner_scan_record=None,
                         prior_trace_record=None,
                         prior_pool_creations_record=None,
                         prior_originality_record=None,
    ):
        # Route 3: the engine passes a real GeckoTerminal client on
        # the non-blocked path (zero CoinGecko cost cross-check).
        assert geckoterminal is not None
        # Insight 04: the engine passes a real Jupiter client on
        # the non-blocked path (keyless exit-quote simulation).
        assert jupiter is not None
        assert creator_checkpoint_dir is not None
        for _ in range(ping_calls):
            coingecko.ping()
        return SimpleNamespace(
            report=SimpleNamespace(
                verdict="Checks run.",
                verdict_reason="reason",
                markdown="# report",
                data={"mint": mint},
            ),
            selected_pool=SimpleNamespace(address=JOB_POOL),
            evidence_entries=[],
            status="completed",
            exit_code=0,
            report_entries=[],
        )

    monkeypatch.setattr(engine_mod, "check_mint", _fake_check_mint)
    monkeypatch.setattr(
        engine_mod,
        "load_config",
        lambda: SimpleNamespace(solana_rpc_url="https://example.invalid"),
    )
    monkeypatch.setattr(
        engine_mod,
        "build_client",
        lambda **kw: CoinGeckoClient(
            transport,
            accounting=RequestAccounting(kw["accounting_path"]),
            sleep=False,
        ),
    )
    monkeypatch.setattr(
        engine_mod, "SolanaRpcClient", lambda url: SimpleNamespace()
    )
    monkeypatch.setattr(
        engine_mod, "EvidenceStore", lambda d: SimpleNamespace()
    )


def test_run_investigation_returns_per_request_records(tmp_path, monkeypatch):
    _stub_engine_with_real_client(monkeypatch, tmp_path, ping_calls=2)
    result = engine_mod.run_investigation(
        JOB_MINT, None, _config_with_accounting(tmp_path),
        investigation_id="inv-explicit-123",
    )
    assert result["status"] == "completed"
    assert result["coingecko_calls_this_run"] == 2
    records = result["coingecko_request_records"]
    assert len(records) == 2
    assert [r["seq"] for r in records] == [1, 2]
    assert all(r["outcome"] == "success" for r in records)
    assert all(r["endpoint"] == "/ping" for r in records)
    assert all(
        r["investigation_id"] == "inv-explicit-123" for r in records
    )
    assert all(r["mint"] == JOB_MINT for r in records)
    # The durable ledger agrees with the returned records.
    assert _ledger_records(tmp_path) == records


def test_run_investigation_picks_up_starter_context(tmp_path, monkeypatch):
    """Without an explicit id, the starter's context attributes the run."""
    _stub_engine_with_real_client(monkeypatch, tmp_path, ping_calls=1)
    with investigation_context("inv-from-context-456"):
        result = engine_mod.run_investigation(
            JOB_MINT, None, _config_with_accounting(tmp_path),
        )
    records = result["coingecko_request_records"]
    assert len(records) == 1
    assert records[0]["investigation_id"] == "inv-from-context-456"
    assert records[0]["mint"] == JOB_MINT


def test_investigation_context_restores_previous_value():
    with investigation_context("outer"):
        assert current_investigation_id() == "outer"
        with investigation_context("inner"):
            assert current_investigation_id() == "inner"
        assert current_investigation_id() == "outer"
    assert current_investigation_id() is None


# -- concurrency: cached reads racing live writes ------------------------------

def test_concurrent_cached_key_reads_and_live_writes_share_no_ids(tmp_path):
    """Regression (VERIFICATION.md §7) at the real seams: cached
    ``/key`` reads — each building a fresh ``RequestAccounting``
    in ``_record_cached_key_read`` — racing live client writes
    on the same accounting path must never duplicate a
    sequence id, undercount ``requests_total``, or break
    reconciliation. Zero live CoinGecko calls: the cache is
    seeded and the live writer records directly."""
    config = _config_with_accounting(tmp_path)
    _seed_cache(5714)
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

    def cached_reader():
        try:
            barrier.wait()
            for _ in range(per_writer):
                value = engine_mod.get_coingecko_usage_live(config)
                assert value is not None and value["used"] == 5714
        except BaseException as exc:  # noqa: BLE001 - collected, asserted below
            errors.append(exc)

    threads = [threading.Thread(target=live_writer) for _ in range(4)]
    threads += [threading.Thread(target=cached_reader) for _ in range(2)]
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
    accounting = RequestAccounting(path)
    assert accounting.requests_total == 6 * per_writer
    assert accounting.request_seq == 6 * per_writer
    assert accounting.total_calls == 4 * per_writer
    assert accounting.requests_by_outcome == {
        "success": 4 * per_writer,
        "cached": 2 * per_writer,
    }
    assert accounting.reconcile()["consistent"] is True
