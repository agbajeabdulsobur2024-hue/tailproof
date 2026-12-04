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
    # The assistant's investigate_token tool goes through the same
    # starter: with usage unknown it must fail honestly instead of
    # running the engine or inventing a report. The tool returns
    # the started record (the deterministic path never plans
    # investigate_token, so this uses a mocked provider that
    # issues the tool call — same pattern as the mocked-provider
    # test in test_assistant.py); the record then fails fast with
    # the breaker's reason, the session rebinds to it so the
    # assistant can read and explain the refusal, and the runner
    # is never called.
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
        final_text=(
            "I've started the investigation for that token. "
            "Check the record for the report once it completes."
        ),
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
    tool_result = next(
        t for t in body["tool_results"] if t["tool"] == "investigate_token"
    )
    assert tool_result["ok"] is True
    # "running" or "failed": the refusal is instant, so the
    # worker thread may mark the record "failed" before the tool
    # result is compacted — either way the tool started the
    # record and did not invent a report.
    assert tool_result["status"] in ("running", "failed")
    assert "Investigation started" not in body["reply"]
    session = client.store.get_session(body["session_id"])
    investigation_id = tool_result["investigation_id"]
    assert session.get("current_investigation_id") == investigation_id
    record = _poll_completed(client, investigation_id)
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
