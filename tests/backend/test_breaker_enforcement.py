"""Breaker enforcement on POST /api/investigate (BRK-2026-12-04-01,
reconciled BRK-2026-12-04-02).

The safety breaker (REFUSE when CoinGecko usage is unknown) is
wired into the single investigation choke point
``start_investigation`` in ``backend/main.py`` — the endpoint AND
the assistant's ``investigate_token`` tool share it, and
comparisons spend no CoinGecko calls so they must NOT be gated.

Reconciliation (BRK-2026-12-04-02, founder nuance 4 Dec 2026):
the breaker refuses the CoinGecko SPEND, not the investigation.
The gate runs in the worker thread immediately before the engine
is invoked: a refusal creates no engine run and spends zero
CoinGecko calls, but the investigation record IS created and
reaches a terminal ``failed`` state carrying the breaker's
plain-language reason — the product stays usable (history,
comparisons, assistant over stored evidence) while new live
spend is honestly paused.

Four scenarios, all with mocked/seeded usage states — NEVER a
live CoinGecko call (the freeze is in force):

1. known usage -> proceeds (202, completes, runner called);
2. unknown usage -> 202, record created, polls to "failed" with
   the plain reason, runner not called, no report invented;
3. exhausted quota -> same shape, 90% reason;
4. recovery -> failed record while unknown, completes once known.

Plus bypass tests: a direct ``start_investigation`` call and the
assistant's ``investigate_token`` tool cannot skip the gate, and
a comparison still works with an unknown usage.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.store import MemoryStore
from test_api import JOB_MINT, _fake_runner, _poll_completed, _test_config
from test_assistant import ScriptedProvider
from backend.assistant import AssistantReply, ToolCall

# Second mint for the comparison test: ACT, a real probe token
# (same mint used by the Signal A probe set).
ACT_MINT = "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump"


def _wait_task_terminal(client, task_id, timeout_s=20.0):
    """Poll the store until a task reaches a terminal state."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        task = client.store.get_task(task_id)
        if task is not None and task.get("state") in (
            "completed", "partial", "failed", "cancelled",
        ):
            return task
        time.sleep(0.05)
    raise AssertionError(
        f"task {task_id} never reached a terminal state; last: "
        f"{(client.store.get_task(task_id) or {}).get('state')}"
    )


def _seed_cache(used, limit=500000) -> None:
    """Seed the engine usage cache with a known value."""
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": used, "limit": limit}
        _key_cache["at"] = time.monotonic()


def _clear_cache() -> None:
    """Empty the engine usage cache (the unknown state)."""
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = None
        _key_cache["at"] = 0.0


@pytest.fixture(autouse=True)
def _empty_usage_cache():
    """Each test starts with an empty usage cache (unknown)."""
    _clear_cache()
    yield
    _clear_cache()


@pytest.fixture()
def client(tmp_path):
    calls: list[str] = []

    def _recording_runner(mint: str, pool: str | None) -> dict:
        calls.append(mint)
        return _fake_runner(mint, pool)

    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_recording_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    test_client.runner_calls = calls
    return test_client


def test_known_usage_proceeds(client):
    _seed_cache(5714)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    assert client.runner_calls == [JOB_MINT]


def test_unknown_usage_records_refusal(client):
    # Cache is empty (autouse fixture): usage unknown. The
    # investigation is accepted (202) and the record is created,
    # but the engine never runs: the record reaches "failed"
    # carrying the breaker's plain-language reason, with zero
    # CoinGecko calls spent and no report invented.
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "failed"
    assert "CoinGecko usage unknown" in record["error"]
    assert "still available" in record["error"]
    assert record["report"] is None
    assert record["coingecko_calls_this_run"] is None
    assert client.runner_calls == []


def test_exhausted_quota_records_refusal(client):
    _seed_cache(450000)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "failed"
    assert "90%" in record["error"]
    assert record["report"] is None
    assert client.runner_calls == []


def test_recovery_unknown_then_known(client):
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "failed"
    assert "CoinGecko usage unknown" in record["error"]
    assert client.runner_calls == []
    _seed_cache(5714)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    assert client.runner_calls == [JOB_MINT]


def test_direct_start_investigation_cannot_bypass(client):
    # The endpoint is not the gate: the shared starter itself
    # refuses the engine run, so no entry point can skip the
    # breaker by calling it directly. The record is created and
    # fails honestly; the runner is never invoked. (No assertion
    # on the returned dict's status: the refusal is instant, so
    # the worker thread may mark it "failed" before the caller
    # copies the record — the same race as any fast-failing run.)
    record = client.app.state.start_investigation(JOB_MINT)
    assert record["investigation_id"]
    completed = _poll_completed(client, record["investigation_id"])
    assert completed["status"] == "failed"
    assert "CoinGecko usage unknown" in completed["error"]
    assert client.runner_calls == []
    _seed_cache(5714)
    record = client.app.state.start_investigation(JOB_MINT)
    assert record["investigation_id"]
    completed = _poll_completed(client, record["investigation_id"])
    assert completed["status"] == "completed"


def test_assistant_investigate_tool_cannot_bypass(client, monkeypatch):
    # WS6: the assistant investigates through task creation, and
    # the task runtime goes through the same starter — so with
    # usage unknown the task must fail honestly instead of
    # running the engine or inventing a report. The objective
    # becomes a task (provider "agent-runtime"); the runtime's
    # investigate call hits the breaker, the investigation record
    # fails fast with the breaker's reason, and the runner is
    # never called.
    resp = client.post(
        "/api/assistant",
        json={"message": f"Investigate this token: {JOB_MINT}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "agent-runtime"
    assert body["task_id"]
    task = _wait_task_terminal(client, body["task_id"])
    assert task["state"] == "failed"
    # The runtime retried the refused investigation (up to the
    # per-action retry budget), so several refused records may
    # exist — every one must have failed fast with the breaker's
    # reason, produced no report, and never invoked the runner.
    refused = [
        record
        for record in client.store.list_investigations(limit=20)
        if record.get("mint") == JOB_MINT
    ]
    assert refused, "the refused investigation must be recorded"
    for record in refused:
        assert record["status"] == "failed"
        assert "CoinGecko usage unknown" in record["error"]
        assert record["report"] is None
    assert client.runner_calls == []


def test_comparison_unaffected_by_unknown_usage(client):
    # Comparisons spend zero CoinGecko calls (stored reports only)
    # and must NOT be gated: two completed investigations compare
    # fine even after the usage cache is emptied again.
    _seed_cache(5714)
    resp_a = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp_a.status_code == 202
    resp_b = client.post("/api/investigate", json={"mint": ACT_MINT})
    assert resp_b.status_code == 202
    _poll_completed(client, resp_a.json()["investigation_id"])
    _poll_completed(client, resp_b.json()["investigation_id"])
    _clear_cache()
    resp = client.post(
        "/api/comparisons",
        json={
            "investigation_a_id": resp_a.json()["investigation_id"],
            "investigation_b_id": resp_b.json()["investigation_id"],
        },
    )
    assert resp.status_code == 201
