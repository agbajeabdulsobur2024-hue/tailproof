"""Breaker enforcement on POST /api/investigate (BRK-2026-12-04-01).

The safety breaker (REFUSE when CoinGecko usage is unknown) is
wired into the single investigation choke point
``start_investigation`` in ``backend/main.py`` — the endpoint AND
the assistant's ``investigate_token`` tool share it, and
comparisons spend no CoinGecko calls so they must NOT be gated.

Four scenarios, all with mocked/seeded usage states — NEVER a
live CoinGecko call (the freeze is in force):

1. known usage -> proceeds (202, completes, runner called);
2. unknown usage -> refuses (503, no record, runner not called);
3. exhausted quota -> refuses (503, runner not called);
4. recovery -> refuses while unknown, proceeds once known.

Plus bypass tests: a direct ``start_investigation`` call and the
assistant's ``investigate_token`` tool cannot skip the gate, and
a comparison still works with an unknown usage.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.circuit_breaker import BudgetRefused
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


def test_unknown_usage_refuses(client):
    # Cache is empty (autouse fixture): usage unknown.
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 503
    assert "CoinGecko usage unknown" in resp.json()["detail"]
    assert client.get("/api/investigations").json() == []
    assert client.runner_calls == []


def test_exhausted_quota_refuses(client):
    _seed_cache(450000)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 503
    assert "90%" in resp.json()["detail"]
    assert client.get("/api/investigations").json() == []
    assert client.runner_calls == []


def test_recovery_unknown_then_known(client):
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 503
    _seed_cache(5714)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"


def test_direct_start_investigation_cannot_bypass(client):
    # The endpoint is not the gate: the shared starter itself
    # refuses, so no entry point can skip the breaker by calling
    # it directly.
    with pytest.raises(BudgetRefused, match="CoinGecko usage unknown"):
        client.app.state.start_investigation(JOB_MINT)
    assert client.get("/api/investigations").json() == []
    _seed_cache(5714)
    record = client.app.state.start_investigation(JOB_MINT)
    assert record["status"] == "running"
    completed = _poll_completed(client, record["investigation_id"])
    assert completed["status"] == "completed"


def test_assistant_investigate_tool_cannot_bypass(client, monkeypatch):
    # The assistant's investigate_token tool goes through the same
    # starter: with usage unknown it must fail honestly instead of
    # starting a run or inventing a report. The deterministic path
    # never plans investigate_token, so this uses a mocked provider
    # that issues the tool call (same pattern as the mocked-provider
    # test in test_assistant.py).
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
            "I could not start that investigation — the CoinGecko "
            "budget is unknown, so no new investigation can start."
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
    assert tool_result["ok"] is False
    assert "CoinGecko usage unknown" in tool_result["error"]
    assert "Investigation started" not in body["reply"]
    session = client.store.get_session(body["session_id"])
    assert session.get("current_investigation_id") is None
    assert client.get("/api/investigations").json() == []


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
