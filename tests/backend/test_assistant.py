"""Assistant endpoint tests.

Covers: mocked provider (tool call executed, follow-up keeps
context without repeating the mint), no-provider deterministic
fallback (fallback=true, reply quoted from the stored report, no
invented facts), assistant validation errors. Provider loading is
patched at ``backend.assistant._load_provider`` — Track E's
``tailproof.ai`` package has not landed yet, so the real import
path is exercised only by the no-provider tests.
"""

from __future__ import annotations

import re
import time

import pytest
from fastapi.testclient import TestClient

from backend.assistant import AssistantReply, ToolCall
from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from test_api import JOB_MINT, JOB_POOL, _fake_runner, _poll_completed, _test_config


class ScriptedProvider:
    """Fake LLM: returns a scripted first reply, then a final text.

    ``first`` is a callable(messages) -> AssistantReply; the second
    ``complete`` call always returns ``final_text``.
    """

    def __init__(self, first, final_text):
        self.name = "fake-llm"
        self._first = first
        self._final_text = final_text
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return self._first(messages)
        return AssistantReply(text=self._final_text, provider=self.name)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    return test_client


def _completed_investigation(client):
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    return record


def test_assistant_mocked_provider_tool_call_and_followup_context(
    client, monkeypatch
):
    """Provider asks to investigate; follow-up reuses session context."""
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
            "Investigation started for JOB. I will check its liquidity "
            "once the report is ready."
        ),
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )

    # Turn 1: mint appears only inside the free-text message.
    resp = client.post(
        "/api/assistant",
        json={"message": f"Investigate this token: {JOB_MINT}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "fake-llm"
    assert body["fallback"] is False
    assert body["tool_calls"] == [
        {"name": "investigate_token", "arguments": {"mint": JOB_MINT}}
    ]
    assert "Investigation started" in body["reply"]
    session_id = body["session_id"]
    investigation_id = client.store.get_session(session_id)[
        "current_investigation_id"
    ]
    assert investigation_id
    record = _poll_completed(client, investigation_id)
    assert record["status"] == "completed"

    # Turn 2: follow-up WITHOUT repeating the mint. The provider
    # reads the investigation id from the context note in messages.
    def _liquidity_first(messages):
        joined = "\n".join(str(m.get("content", "")) for m in messages)
        match = re.search(r"Current investigation: ([0-9a-f]{32})", joined)
        assert match, "context note must carry the investigation id"
        return AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="get_liquidity_observations",
                    arguments={"investigation_id": match.group(1)},
                )
            ],
            provider="fake-llm",
        )

    provider2 = ScriptedProvider(
        first=_liquidity_first,
        final_text=(
            "Liquidity for JOB: boundary liquidity $131859.82, "
            "classification EXACT."
        ),
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider2
    )
    resp = client.post(
        "/api/assistant",
        json={
            "session_id": session_id,
            "message": "What is happening with its liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] == session_id
    assert body["fallback"] is False
    assert body["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": investigation_id},
        }
    ]
    assert "EXACT" in body["reply"]
    assert "131859.82" in body["reply"]
    assert JOB_MINT not in body["reply"]  # context, not repetition
    session = client.store.get_session(session_id)
    assert session["current_mint"] == JOB_MINT
    assert session["current_investigation_id"] == investigation_id


def test_assistant_no_provider_deterministic_fallback(client, monkeypatch):
    """No LLM configured: fallback=true, reply quotes the stored report."""
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What did you find?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert body["provider"] == "deterministic-fallback"
    assert body["tool_calls"] == []
    # Quoted from the stored fake report — nothing invented.
    assert "131859.82" in body["reply"]
    assert "EXACT" in body["reply"]
    assert "999 trades" in body["reply"]
    assert "JOB" in body["reply"]
    assert "no llm configured" in body["reply"].lower()
    assert body["evidence_refs"]
    assert any("check-9Pq7aLAb.md" in ref for ref in body["evidence_refs"])


def test_assistant_no_provider_no_investigation(client, monkeypatch):
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    resp = client.post(
        "/api/assistant", json={"message": "Hello, what can you do?"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert body["provider"] == "deterministic-fallback"
    assert "No investigation is in context" in body["reply"]
    assert body["evidence_refs"] == []


def test_assistant_provider_failure_degrades_to_fallback(client, monkeypatch):
    class _BrokenProvider:
        name = "broken-llm"

        def complete(self, messages, tools=None):
            raise RuntimeError("provider exploded")

    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: _BrokenProvider()
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What did you find?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "failed" in body["reply"]
    assert "131859.82" in body["reply"]


def test_assistant_validation_errors(client):
    # Empty message → 422.
    resp = client.post("/api/assistant", json={"message": "  "})
    assert resp.status_code == 422
    # Invalid mint → 422.
    resp = client.post(
        "/api/assistant", json={"message": "hi", "mint": "not-a-mint"}
    )
    assert resp.status_code == 422
    # Unknown investigation → 404.
    resp = client.post(
        "/api/assistant",
        json={"message": "hi", "investigation_id": "nope"},
    )
    assert resp.status_code == 404


def test_assistant_unknown_session_starts_fresh(client, monkeypatch):
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    resp = client.post(
        "/api/assistant",
        json={"session_id": "deadbeef" * 4, "message": "hello"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] != "deadbeef" * 4
    assert body["fallback"] is True
