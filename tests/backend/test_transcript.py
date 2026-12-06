"""Per-investigation transcript tests (D7, 4 Dec 2026).

Covers, per the decided design:

- Store (MemoryStore + PostgresStore on the fake connection):
  concurrent appends (no lost entries, seq strictly increasing),
  concurrent first appends (first-insert race), 11-turn
  truncation (10 pairs kept, no orphan entry, seq not reset),
  supersede flag set + excluded from the endpoint, retry/new
  turn at the 20-entry cap dropping the oldest superseded entry
  first (visible turns intact), Postgres first-insert race
  upsert (simulated interleaving on the fake connection),
  get unknown -> None, transcript intact across engine terminal
  saves.
- Backend: one pair appended per turn with full display fields;
  append failure -> turn still 200 with reply, error logged,
  session saved; session-save failure -> 503 and zero transcript
  entries; retry per rule (superseded excluded, no duplicate user
  turn visible; no match -> normal pair); tool-switch turn lands
  under the final investigation id only; no-investigation turn ->
  no write, no crash.
- Assistant: seeding from the transcript on a fresh session;
  rebind clears + seeds; a None -> new-id rebind mid-turn via
  investigate_token is NOT a clear.
- Endpoint: 404 unknown investigation, [] for a known
  investigation with no turns, 503 on store failure (both a
  get_investigation failure and a get_transcript failure),
  entries carry fallback/fallback_reason/provider/tool_calls/
  evidence_refs, ascending seq, truncated flag.
"""

from __future__ import annotations

import json
import logging
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.assistant import AssistantReply, ToolCall
from backend.config import BackendConfig  # noqa: F401  (re-exported for clarity)
from backend.main import create_app
from backend.store import (
    MemoryStore,
    PostgresStore,
    new_investigation,
    new_session,
)
from test_api import (
    JOB_MINT,
    _fake_report,
    _fake_runner,
    _poll_completed,
    _test_config,
)
from test_assistant import (
    RecordingProvider,
    ScriptedProvider,
    _wait_task_completed,
)
from test_store import _FakeConnection, _FakeCursor


# -- fixtures ---------------------------------------------------------------

@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    # Breaker enforcement (BRK-2026-12-04-01): POST /api/investigate
    # refuses when CoinGecko usage is unknown. Seed the engine's
    # usage cache with the same value this fixture's live mock
    # returns, so the request reaches the runner.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    return test_client


@pytest.fixture()
def pg_store():
    conn = _FakeConnection()
    store = PostgresStore(
        "postgresql://user:pass@localhost:5432/tailproof",
        connection_factory=lambda: conn,
    )
    return store, conn


def _completed_investigation(client):
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    return record


def _ask(client, monkeypatch, session_id, investigation_id, message,
         retry=False):
    """One no-provider (deterministic fallback) turn."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    body = {
        "message": message,
        "investigation_id": investigation_id,
    }
    if session_id:
        body["session_id"] = session_id
    if retry:
        body["retry"] = True
    resp = client.post("/api/assistant", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _pair(inv: str, n: int):
    return [
        {"role": "user", "content": f"question {n}"},
        {"role": "assistant", "content": f"answer {n}"},
    ]


# -- store: MemoryStore ------------------------------------------------------

def test_transcript_memory_concurrent_appends_no_loss():
    """Concurrent appends (threads): no lost entries, seq strictly
    increasing from 1 with no gaps or duplicates."""
    store = MemoryStore()
    inv = "inv-concurrent"
    errors: list[BaseException] = []

    def _worker(n: int):
        try:
            store.append_transcript(inv, _pair(inv, n))
        except BaseException as exc:  # noqa: BLE001 - collected, asserted
            errors.append(exc)

    threads = [
        threading.Thread(target=_worker, args=(n,)) for n in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    record = store.get_transcript(inv)
    assert record is not None
    entries = record["entries"]
    assert len(entries) == 16  # 8 turns x 2, under the 20-entry cap
    seqs = [e["seq"] for e in entries]
    assert seqs == sorted(seqs) and len(set(seqs)) == 16
    assert seqs == list(range(1, 17))
    contents = {e["content"] for e in entries}
    assert {f"question {n}" for n in range(8)} <= contents
    assert {f"answer {n}" for n in range(8)} <= contents


def test_transcript_memory_concurrent_first_appends_no_loss():
    """First-insert race on MemoryStore: 8 threads racing the very
    first append for a new investigation — no lost entries, seq
    strictly increasing from 1 (the lock-held create-or-append)."""
    store = MemoryStore()
    inv = "inv-concurrent-first"
    errors: list[BaseException] = []

    def _worker(n: int):
        try:
            store.append_transcript(inv, _pair(inv, n))
        except BaseException as exc:  # noqa: BLE001 - collected, asserted
            errors.append(exc)

    threads = [
        threading.Thread(target=_worker, args=(n,)) for n in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    record = store.get_transcript(inv)
    assert record is not None
    entries = record["entries"]
    assert len(entries) == 16  # 8 turns x 2, under the 20-entry cap
    assert [e["seq"] for e in entries] == list(range(1, 17))
    contents = {e["content"] for e in entries}
    assert {f"question {n}" for n in range(8)} <= contents
    assert {f"answer {n}" for n in range(8)} <= contents


def test_transcript_memory_truncation_keeps_last_10_pairs():
    """11 turns -> 10 pairs kept, no orphan entry, seq not reset."""
    store = MemoryStore()
    inv = "inv-truncate"
    for n in range(11):
        store.append_transcript(inv, _pair(inv, n))
    record = store.get_transcript(inv)
    entries = record["entries"]
    assert len(entries) == 20
    # Pairs intact, starting with a user entry: no orphan.
    assert [e["role"] for e in entries] == ["user", "assistant"] * 10
    # Oldest turn dropped; seq keeps increasing, never reset.
    assert entries[0]["seq"] == 3
    assert entries[-1]["seq"] == 22
    assert entries[0]["content"] == "question 1"
    assert entries[-1]["content"] == "answer 10"


def test_transcript_memory_supersede_flag():
    """Retry append marks the old assistant entry superseded; the
    record keeps it (endpoint exclusion is tested at HTTP level)."""
    store = MemoryStore()
    inv = "inv-supersede"
    store.append_transcript(inv, _pair(inv, 0))
    record = store.append_transcript(
        inv,
        [{"role": "assistant", "content": "answer 0, revised"}],
        supersede_last_assistant=True,
    )
    entries = record["entries"]
    assert len(entries) == 3
    assert entries[0] == {
        "seq": 1, "role": "user", "content": "question 0",
        "ts": entries[0]["ts"],
    }
    assert entries[1]["superseded"] is True
    assert entries[1]["content"] == "answer 0"
    assert entries[2]["superseded"] is False
    assert entries[2]["seq"] == 3


def test_transcript_memory_get_unknown_is_none():
    assert MemoryStore().get_transcript("missing") is None


def _capped_record_with_superseded(store, inv):
    """A 20-entry record with superseded entries present: 9 turns,
    the last turn retried 3 times. Each retry supersedes the
    previous assistant reply and appends a new one; truncation
    drops the oldest superseded entry first, leaving 20 entries
    with 2 superseded (the first two retries) still in the record
    and 9 visible turns."""
    for n in range(9):
        store.append_transcript(inv, _pair(inv, n))
    for k in range(3):
        store.append_transcript(
            inv,
            [{"role": "assistant", "content": f"answer 8, retry {k}"}],
            supersede_last_assistant=True,
        )
    record = store.get_transcript(inv)
    assert len(record["entries"]) == 20
    assert sum(1 for e in record["entries"] if e.get("superseded")) == 2
    return record


def test_transcript_retry_at_cap_drops_oldest_superseded_first():
    """Retry at the 20-entry cap, with superseded entries already
    present: the append drops the OLDEST superseded entry first
    and the visible turns stay intact."""
    store = MemoryStore()
    inv = "inv-retry-cap"
    _capped_record_with_superseded(store, inv)
    record = store.append_transcript(
        inv,
        [{"role": "assistant", "content": "answer 8, retry 3"}],
        supersede_last_assistant=True,
    )
    entries = record["entries"]
    assert len(entries) == 20
    contents = [e["content"] for e in entries]
    assert "answer 8, retry 0" not in contents  # oldest superseded dropped
    assert "answer 8, retry 1" in contents  # newer superseded kept
    assert "answer 8, retry 2" in contents  # just superseded, kept
    assert "answer 8, retry 3" in contents
    # Visible history is identical (role, content) to an in-place
    # overwrite of the last assistant reply: the 9 turns intact.
    visible = [e for e in entries if not e.get("superseded")]
    assert [(e["role"], e["content"]) for e in visible] == (
        [(r, c) for n in range(8)
         for r, c in (("user", f"question {n}"),
                      ("assistant", f"answer {n}"))]
        + [("user", "question 8"), ("assistant", "answer 8, retry 3")]
    )


def test_transcript_new_turn_at_cap_drops_superseded_first():
    """New turn at the 20-entry cap, with superseded entries
    present: the superseded entries are dropped first, before any
    whole turn, and the visible 10 turns stay intact."""
    store = MemoryStore()
    inv = "inv-new-turn-cap"
    _capped_record_with_superseded(store, inv)
    record = store.append_transcript(inv, _pair(inv, 9))
    entries = record["entries"]
    assert len(entries) == 20
    # Both superseded entries dropped; no whole turn was dropped.
    assert not any(e.get("superseded") for e in entries)
    assert [(e["role"], e["content"]) for e in entries] == (
        [(r, c) for n in range(8)
         for r, c in (("user", f"question {n}"),
                      ("assistant", f"answer {n}"))]
        + [("user", "question 8"), ("assistant", "answer 8, retry 2"),
           ("user", "question 9"), ("assistant", "answer 9")]
    )


def test_transcript_survives_engine_terminal_save():
    """A whole-record terminal save / reconcile after transcript
    writes must not clobber the transcript (the reason it lives in
    its own table, not on the investigation record)."""
    store = MemoryStore()
    record = new_investigation(JOB_MINT, None)
    record["status"] = "completed"
    record["report"] = _fake_report(JOB_MINT)
    store.save_investigation(record)
    inv = record["investigation_id"]
    store.append_transcript(inv, _pair(inv, 0))
    # Terminal save, as the engine runner does at completion, and a
    # reconcile-style re-save: both rewrite the investigation row.
    record["verdict"] = "updated verdict"
    store.save_investigation(record)
    store.save_investigation(record)
    fetched = store.get_transcript(inv)
    assert fetched is not None
    assert [e["content"] for e in fetched["entries"]] == [
        "question 0", "answer 0",
    ]
    # The investigation record itself carries no transcript field.
    assert "entries" not in store.get_investigation(inv)
    assert "transcript" not in store.get_investigation(inv)


# -- store: PostgresStore (fake connection) ----------------------------------

def test_transcript_postgres_round_trip_uses_row_lock(pg_store):
    store, conn = pg_store
    inv = "inv-pg"
    record = store.append_transcript(inv, _pair(inv, 0))
    assert record["investigation_id"] == inv
    assert [e["seq"] for e in record["entries"]] == [1, 2]
    assert any("FOR UPDATE" in s for s in conn.executed)
    assert any("INSERT INTO tailproof_transcripts" in s for s in conn.executed)
    record = store.append_transcript(inv, _pair(inv, 1))
    assert [e["seq"] for e in record["entries"]] == [1, 2, 3, 4]
    assert any("UPDATE tailproof_transcripts SET" in s for s in conn.executed)
    assert conn.commits >= 2
    fetched = store.get_transcript(inv)
    assert [e["content"] for e in fetched["entries"]] == [
        "question 0", "answer 0", "question 1", "answer 1",
    ]
    assert store.get_transcript("missing") is None


def test_transcript_postgres_truncation_and_supersede(pg_store):
    store, _conn = pg_store
    inv = "inv-pg-truncate"
    for n in range(11):
        store.append_transcript(inv, _pair(inv, n))
    entries = store.get_transcript(inv)["entries"]
    assert len(entries) == 20
    assert entries[0]["seq"] == 3
    assert [e["role"] for e in entries] == ["user", "assistant"] * 10
    # Supersede on a fresh record: the old assistant entry is kept
    # in the record, flagged (endpoint exclusion is HTTP-level).
    # (At the cap a retry append drops the oldest superseded entry
    # first, so the visible 10 turns stay intact — see
    # _truncate_transcript_entries.)
    store.append_transcript(inv, _pair(inv, 99))
    store.append_transcript(
        "inv-pg-supersede",
        [{"role": "user", "content": "q"},
         {"role": "assistant", "content": "a"}],
    )
    store.append_transcript(
        "inv-pg-supersede",
        [{"role": "assistant", "content": "revised"}],
        supersede_last_assistant=True,
    )
    entries = store.get_transcript("inv-pg-supersede")["entries"]
    assert len(entries) == 3
    assert entries[1]["superseded"] is True
    assert entries[2]["content"] == "revised"
    assert entries[2]["superseded"] is False


def test_transcript_postgres_first_insert_race_upserts(pg_store):
    """Simulated losing side of the Postgres first-insert race:
    a concurrent first append commits between our SELECT (no row)
    and our INSERT. The INSERT ... ON CONFLICT (id) DO UPDATE
    must succeed instead of dying on a unique violation (the fake
    raises for a plain INSERT into an existing row).

    This is a deterministic interleaving simulation, not a true
    two-transaction concurrency test: the fake connection has no
    row locking, so it cannot prove the SELECT ... FOR UPDATE
    serialisation — only that the ON CONFLICT safety net holds.
    Live concurrent-transaction behaviour needs real Postgres
    (see docs/D7_TRANSCRIPT_RESTORE.md, "not verified locally").
    """
    store, conn = pg_store
    inv = "inv-pg-first-race"

    class _RacingCursor(_FakeCursor):
        def execute(self, sql, params=None):
            if sql.startswith(
                "SELECT data FROM tailproof_transcripts"
                " WHERE id = %s FOR UPDATE"
            ):
                super().execute(sql, params)
                # The concurrent first append commits now, after
                # our SELECT saw no row and before our INSERT.
                competing = {
                    "investigation_id": inv,
                    "entries": [{
                        "seq": 1, "role": "user",
                        "content": "racing question", "ts": 1,
                    }],
                    "created_at": "2026-12-04T00:00:00Z",
                    "updated_at": "2026-12-04T00:00:00Z",
                }
                self._conn.tables["tailproof_transcripts"][inv] = (
                    json.dumps(competing)
                )
                return
            return super().execute(sql, params)

    conn.cursor = lambda: _RacingCursor(conn)
    record = store.append_transcript(inv, _pair(inv, 0))
    assert [e["content"] for e in record["entries"]] == [
        "question 0", "answer 0",
    ]
    assert any(
        "INSERT INTO tailproof_transcripts" in s
        and "ON CONFLICT (id) DO UPDATE" in s
        for s in conn.executed
    )
    assert store.get_transcript(inv)["entries"] == record["entries"]


# -- backend: one pair per turn, full display fields -------------------------

def test_transcript_one_pair_per_turn_with_display_fields(
    client, monkeypatch
):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask(client, monkeypatch, None, inv, "What did you find?")
    session_id = body["session_id"]
    resp = client.get(f"/api/investigations/{inv}/transcript")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["investigation_id"] == inv
    assert payload["truncated"] is False
    entries = payload["entries"]
    assert len(entries) == 2
    user, assistant = entries
    assert user["seq"] == 1 and user["role"] == "user"
    assert user["content"] == "What did you find?"
    assert isinstance(user["ts"], int)
    assert assistant["seq"] == 2 and assistant["role"] == "assistant"
    assert assistant["content"] == body["reply"]
    # The deterministic path executes the plan's tools; the
    # transcript carries the same calls as the response.
    assert assistant["tool_calls"] == body["tool_calls"]
    assert [c["name"] for c in assistant["tool_calls"]] == [
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    ]
    assert assistant["plan"]["category"] == "general"
    assert assistant["evidence_refs"] == body["evidence_refs"]
    assert assistant["evidence_refs"]
    assert assistant["provider"] == "deterministic-fallback"
    assert assistant["fallback"] is True
    assert assistant["fallback_reason"] == "not_configured"
    assert assistant["superseded"] is False
    assert isinstance(assistant["ts"], int)
    # A second turn appends a second pair, seq ascending.
    _ask(client, monkeypatch, session_id, inv, "What about liquidity?")
    entries = client.get(
        f"/api/investigations/{inv}/transcript"
    ).json()["entries"]
    assert len(entries) == 4
    assert [e["seq"] for e in entries] == [1, 2, 3, 4]
    assert [e["role"] for e in entries] == [
        "user", "assistant", "user", "assistant",
    ]


def test_transcript_endpoint_known_investigation_no_turns(client):
    record = _completed_investigation(client)
    resp = client.get(
        f"/api/investigations/{record['investigation_id']}/transcript"
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "investigation_id": record["investigation_id"],
        "entries": [],
        "truncated": False,
    }


def test_transcript_endpoint_unknown_investigation_404(client):
    resp = client.get("/api/investigations/no-such-id/transcript")
    assert resp.status_code == 404


def test_transcript_endpoint_truncated_flag_after_11_turns(
    client, monkeypatch
):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask(client, monkeypatch, None, inv, "question 0")
    session_id = body["session_id"]
    for n in range(1, 11):
        _ask(client, monkeypatch, session_id, inv, f"question {n}")
    payload = client.get(f"/api/investigations/{inv}/transcript").json()
    assert payload["truncated"] is True
    entries = payload["entries"]
    assert len(entries) == 20
    assert entries[0]["seq"] == 3
    assert entries[0]["content"] == "question 1"
    assert [e["role"] for e in entries] == ["user", "assistant"] * 10


# -- backend: retry rule ------------------------------------------------------

def test_transcript_retry_supersedes_without_duplicate_user(
    client, monkeypatch
):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask(client, monkeypatch, None, inv, "What did you find?")
    session_id = body["session_id"]
    _ask(
        client, monkeypatch, session_id, inv, "What did you find?",
        retry=True,
    )
    payload = client.get(f"/api/investigations/{inv}/transcript").json()
    entries = payload["entries"]
    # Superseded entries are excluded from the endpoint response:
    # one visible user turn, with the NEW assistant reply only.
    assert len(entries) == 2
    assert entries[0]["role"] == "user"
    assert entries[0]["content"] == "What did you find?"
    assert entries[1]["role"] == "assistant"
    assert entries[1]["seq"] == 3
    # The record itself keeps the superseded entry.
    stored = client.store.get_transcript(inv)["entries"]
    assert len(stored) == 3
    assert stored[1]["superseded"] is True
    assert stored[1]["seq"] == 2
    assert stored[2]["superseded"] is False


def test_transcript_retry_without_match_appends_normal_pair(
    client, monkeypatch
):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask(client, monkeypatch, None, inv, "What did you find?")
    session_id = body["session_id"]
    # retry=true but a DIFFERENT question: no match -> normal pair.
    _ask(
        client, monkeypatch, session_id, inv, "What about liquidity?",
        retry=True,
    )
    entries = client.get(
        f"/api/investigations/{inv}/transcript"
    ).json()["entries"]
    assert len(entries) == 4
    assert [e["content"] for e in entries if e["role"] == "user"] == [
        "What did you find?", "What about liquidity?",
    ]
    assert not any(e.get("superseded") for e in entries)


def test_transcript_retry_at_cap_visible_turns_intact(
    client, monkeypatch
):
    """Retry at the 20-entry cap over HTTP: 10 turns, then a retry
    of the last question. The visible 10 turns stay intact and the
    endpoint output is identical (role, content) to an in-place
    overwrite of the last assistant reply; the superseded old
    reply is dropped from the stored record, not merely flagged."""
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask(client, monkeypatch, None, inv, "question 0")
    session_id = body["session_id"]
    for n in range(1, 10):
        _ask(client, monkeypatch, session_id, inv, f"question {n}")
    first_reply = body["reply"]
    _ask(
        client, monkeypatch, session_id, inv, "question 9",
        retry=True,
    )
    payload = client.get(f"/api/investigations/{inv}/transcript").json()
    entries = payload["entries"]
    assert len(entries) == 20
    assert payload["truncated"] is False
    assert [e["role"] for e in entries] == ["user", "assistant"] * 10
    assert [e["content"] for e in entries if e["role"] == "user"] == [
        f"question {n}" for n in range(10)
    ]
    assert all(
        e["content"] == first_reply
        for e in entries if e["role"] == "assistant"
    )
    # The stored record dropped the just-superseded old reply
    # (seq 20) instead of keeping it flagged: 20 entries, none
    # superseded, seqs 1..19 + 21.
    stored = client.store.get_transcript(inv)["entries"]
    assert len(stored) == 20
    assert not any(e.get("superseded") for e in stored)
    assert [e["seq"] for e in stored] == list(range(1, 20)) + [21]


# -- backend: failure behaviour ----------------------------------------------

def test_transcript_append_failure_turn_still_200(
    tmp_path, monkeypatch, caplog
):
    """A transcript-append failure must NOT fail the turn: the
    reply is still returned, the session is still saved, and the
    failure is logged loudly (retried once first)."""

    class _FailingTranscriptStore(MemoryStore):
        def __init__(self):
            super().__init__()
            self.append_calls = 0

        def append_transcript(
            self, investigation_id, entries, *,
            supersede_last_assistant=False,
        ):
            self.append_calls += 1
            raise RuntimeError("transcript store down")

    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    # Breaker enforcement (BRK-2026-12-04-01): POST /api/investigate
    # refuses when CoinGecko usage is unknown. Seed the engine's
    # usage cache with the same value this test's live mock returns,
    # so the request reaches the runner.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = _FailingTranscriptStore()
    app = create_app(
        config=_test_config(tmp_path), store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    resp = test_client.post("/api/investigate", json={"mint": JOB_MINT})
    record = _poll_completed(test_client, resp.json()["investigation_id"])
    with caplog.at_level(logging.ERROR, logger="tailproof.backend"):
        resp = test_client.post(
            "/api/assistant",
            json={
                "investigation_id": record["investigation_id"],
                "message": "What did you find?",
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "131859.82" in body["reply"]
    # Retried once: two failed append attempts.
    assert store.append_calls == 2
    assert any(
        r.message == "transcript_append_failed"
        or "transcript_append_failed" in (r.getMessage())
        for r in caplog.records
    )
    # The session itself was saved despite the transcript failure.
    assert store.get_session(body["session_id"]) is not None


def test_transcript_session_save_failure_503_zero_entries(
    tmp_path, monkeypatch
):
    """A session-save failure still 503s, with zero transcript
    entries written for that turn."""

    class _FailingSessionStore(MemoryStore):
        def save_session(self, record):
            raise RuntimeError("session store down")

    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    store = _FailingSessionStore()
    app = create_app(
        config=_test_config(tmp_path), store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    record = new_investigation(JOB_MINT, None)
    record["status"] = "completed"
    record["report"] = _fake_report(JOB_MINT)
    record["evidence_entries"] = _fake_report(JOB_MINT)["evidence_entries"]
    store.save_investigation(record)
    inv = record["investigation_id"]
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    resp = test_client.post(
        "/api/assistant",
        json={"investigation_id": inv, "message": "What did you find?"},
    )
    assert resp.status_code == 503
    assert store.get_transcript(inv) is None


def test_transcript_endpoint_503_on_store_failure(tmp_path, monkeypatch):
    """Store failure reading the transcript -> 503 via _store_503."""

    class _FailingReadStore(MemoryStore):
        def get_investigation(self, investigation_id):
            raise RuntimeError("store down")

    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    store = _FailingReadStore()
    app = create_app(
        config=_test_config(tmp_path), store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    resp = test_client.get("/api/investigations/any-id/transcript")
    assert resp.status_code == 503


def test_transcript_endpoint_503_on_transcript_read_failure(
    tmp_path, monkeypatch
):
    """Store failure reading the transcript itself (the
    investigation reads fine) -> 503 via _store_503."""

    class _FailingTranscriptReadStore(MemoryStore):
        def get_transcript(self, investigation_id):
            raise RuntimeError("transcript store down")

    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    store = _FailingTranscriptReadStore()
    app = create_app(
        config=_test_config(tmp_path), store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    record = new_investigation(JOB_MINT, None)
    record["status"] = "completed"
    record["report"] = _fake_report(JOB_MINT)
    store.save_investigation(record)
    resp = test_client.get(
        f"/api/investigations/{record['investigation_id']}/transcript"
    )
    assert resp.status_code == 503


# -- backend: attribution ------------------------------------------------------

def test_transcript_tool_switch_turn_lands_under_final_investigation(
    client, monkeypatch
):
    """WS6: a turn that starts an investigation becomes a task;
    the follow-up after it completes attributes its pair to the
    task's FINAL investigation id (post-completion binding), not
    to any id in the request (there was none).

    The creation turn itself lives in session history only —
    there is no investigation yet to attribute it to. The
    guarantee that survives is the follow-up's: once the task
    completes and the session binds to its investigation, the
    pair lands under that investigation's transcript.
    """
    provider = ScriptedProvider(
        first=lambda messages: AssistantReply(
            text="JOB's pools: one boundary pool, $131,859.82 EXACT.",
            provider="fake-llm",
        ),
        final_text="unused",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={"message": f"Investigate this token: {JOB_MINT}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "agent-runtime"
    assert body["task_id"]
    task = _wait_task_completed(client, body["task_id"])
    assert task["state"] == "completed"
    inv = task["result"]["investigation_id"]
    assert inv
    # The creation turn is in session history, not in any
    # investigation transcript yet.
    assert client.store._transcripts == {}
    # Turn 2: follow-up with no investigation id in the request.
    followup = client.post(
        "/api/assistant",
        json={
            "session_id": body["session_id"],
            "message": "What pools did it find?",
        },
    )
    assert followup.status_code == 200
    session = client.store.get_session(body["session_id"])
    assert session["current_investigation_id"] == inv
    entries = client.get(
        f"/api/investigations/{inv}/transcript"
    ).json()["entries"]
    assert len(entries) == 2
    assert entries[0]["content"] == "What pools did it find?"
    # The provider's text leads the reply; the deterministic
    # path may append the complete pool list quoted from the
    # stored record (Defect 1 fix), so match on the prefix.
    assert entries[1]["content"].startswith(
        "JOB's pools: one boundary pool, $131,859.82 EXACT."
    )
    # Exactly one transcript exists in the store, under that id.
    assert list(client.store._transcripts.keys()) == [inv]


def test_transcript_no_investigation_turn_writes_nothing(
    client, monkeypatch
):
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    resp = client.post(
        "/api/assistant", json={"message": "Hello, what can you do?"},
    )
    assert resp.status_code == 200
    assert "No investigation report is available" in resp.json()["reply"]
    assert client.store._transcripts == {}


# -- assistant: seeding + rebind ----------------------------------------------

def test_assistant_seeds_from_transcript_on_fresh_session(
    client, monkeypatch
):
    """A fresh session with an investigation in context seeds its
    LLM history from that investigation's transcript, so
    follow-ups can build on earlier turns."""
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask(client, monkeypatch, None, inv, "What did you find?")
    session_id = body["session_id"]
    _ask(client, monkeypatch, session_id, inv, "What about liquidity?")
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="Seeded follow-up answer.", provider="groq",
        ),
        final_text="Seeded follow-up answer.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    # Fresh session (no session_id): only the investigation id.
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": "And the evidence?",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["session_id"] != session_id
    seen = provider.seen_messages[0]
    joined = "\n".join(str(m.get("content", "")) for m in seen)
    assert "What did you find?" in joined
    assert "What about liquidity?" in joined
    assert "131859.82" in joined  # earlier assistant reply, seeded
    # Seeding projects to {role, content} only: no display fields
    # leak into the LLM context.
    history = [
        m for m in seen
        if m.get("role") in ("user", "assistant")
        and m.get("content") in (
            "What did you find?", "What about liquidity?",
        )
    ]
    assert history and all(
        set(m.keys()) == {"role", "content"} for m in history
    )


def test_assistant_rebind_to_other_investigation_clears_and_seeds(
    client, monkeypatch
):
    """Request naming a different investigation than the session
    holds clears the session history (no cross-token LLM
    pollution) and seeds from the NEW investigation's transcript."""
    record_a = _completed_investigation(client)
    inv_a = record_a["investigation_id"]
    body = _ask(client, monkeypatch, None, inv_a, "Question about JOB A")
    session_id = body["session_id"]
    # Second investigation for the same mint (a new record id).
    record_b = _completed_investigation(client)
    inv_b = record_b["investigation_id"]
    assert inv_b != inv_a
    _ask(client, monkeypatch, None, inv_b, "Question about JOB B")
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="Answer about B.", provider="groq",
        ),
        final_text="Answer about B.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "session_id": session_id,
            "investigation_id": inv_b,
            "message": "Follow-up on B?",
        },
    )
    assert resp.status_code == 200
    seen = provider.seen_messages[0]
    joined = "\n".join(str(m.get("content", "")) for m in seen)
    assert "Question about JOB A" not in joined
    assert "Question about JOB B" in joined  # seeded from B's transcript
    assert "Follow-up on B?" in joined
    session = client.store.get_session(session_id)
    assert session["current_investigation_id"] == inv_b


def test_assistant_none_to_new_id_rebind_is_not_a_clear(
    client, monkeypatch
):
    """A None -> new-id rebind mid-turn via investigate_token is
    NOT a clear: the opening user message stays in the history."""
    provider = ScriptedProvider(
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="investigate_token",
                    arguments={"mint": JOB_MINT},
                )
            ],
            provider="fake-llm",
        ),
        final_text="Investigation started for JOB.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={"message": f"Investigate this token: {JOB_MINT}"},
    )
    assert resp.status_code == 200
    session = client.store.get_session(resp.json()["session_id"])
    assert [m["role"] for m in session["messages"]] == [
        "user", "assistant",
    ]
    assert session["messages"][0]["content"] == (
        f"Investigate this token: {JOB_MINT}"
    )
