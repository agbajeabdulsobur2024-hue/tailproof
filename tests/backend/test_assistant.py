"""Assistant endpoint tests.

Covers: mocked provider (tool call executed, follow-up keeps
context without repeating the mint), mocked Gemini provider
(bounded report summary injected, tool schemas restricted to the
question), no-provider deterministic fallback (fallback=true,
reply quoted from the stored report, no invented facts) — now
QUESTION-AWARE: different questions produce different replies
from the relevant section(s) only, with question-relevant
evidence refs — honesty-boundary questions (copycat,
coordinated trading, recent change, comparison) answered UNKNOWN
with why and what would close the gap, and assistant validation
errors. Provider loading is patched at
``backend.assistant._load_provider``.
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
    # One fixed provenance label (audit B7): a quote of the stored
    # report, not generated AI — never a configuration claim.
    assert (
        "Quoted from the investigation report — not generated by "
        "an AI model." in body["reply"]
    )
    assert body["evidence_refs"]
    assert any("check-9Pq7aLAb.md" in ref for ref in body["evidence_refs"])


def test_assistant_no_provider_replies_differ_by_question(
    client, monkeypatch
):
    """Regression: the deterministic reply differs by question type.

    Each question is answered from its relevant section only, with
    question-relevant evidence refs — never the identical
    full-report dump the old fallback returned for every question.
    """
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    inv = record["investigation_id"]

    def _ask(message):
        resp = client.post(
            "/api/assistant",
            json={"investigation_id": inv, "message": message},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["fallback"] is True
        assert body["provider"] == "deterministic-fallback"
        assert body["tool_calls"] == []
        assert "not generated by an ai model" in body["reply"].lower()
        return body

    volume = _ask("Is the volume suspicious?")
    assert "999 trades" in volume["reply"]
    assert "PARTIAL" in volume["reply"]
    assert "no validated signal" in volume["reply"].lower()
    assert "131859.82" not in volume["reply"]
    assert any("check-9Pq7aLAb.md" in r for r in volume["evidence_refs"])
    assert not any("boundary tx" in r for r in volume["evidence_refs"])

    evidence = _ask("Show me the evidence.")
    assert "check-9Pq7aLAb.md" in evidence["reply"]
    assert "999 trades" not in evidence["reply"]
    assert "131859.82" not in evidence["reply"]
    assert any("check-9Pq7aLAb.md" in r for r in evidence["evidence_refs"])
    assert any("boundary tx" in r for r in evidence["evidence_refs"])

    liquidity = _ask("What is the liquidity?")
    assert "131859.82" in liquidity["reply"]
    assert "EXACT" in liquidity["reply"]
    assert "999 trades" not in liquidity["reply"]
    assert liquidity["evidence_refs"]
    assert not any(".md" in r for r in liquidity["evidence_refs"])

    identity = _ask("What do we know about this token's identity?")
    assert "JOB" in identity["reply"]
    assert "MEDIUM" in identity["reply"]
    assert "999 trades" not in identity["reply"]
    assert "131859.82" not in identity["reply"]

    general = _ask("What did you find?")
    assert "999 trades" in general["reply"]
    assert "131859.82" in general["reply"]
    assert "JOB" in general["reply"]
    assert "EXACT" in general["reply"]

    replies = {
        volume["reply"],
        evidence["reply"],
        liquidity["reply"],
        identity["reply"],
        general["reply"],
    }
    assert len(replies) == 5, "each question must get a distinct reply"


def test_assistant_no_provider_copycat_is_unknown(client, monkeypatch):
    """Copycat question: UNKNOWN, no invented verdict (vision Q1)."""
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "Is this the original token or a copycat?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "UNKNOWN" in body["reply"]
    assert "MEDIUM" in body["reply"]
    assert "attested creation/lineage link" in body["reply"]
    assert "No copycat verdict is drawn" in body["reply"]
    assert "is a copycat" not in body["reply"].lower()


def test_assistant_no_provider_coordinated_trading_is_unknown(
    client, monkeypatch
):
    """Coordinated-trading question: UNKNOWN, never inferred (vision Q5)."""
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "Are there signs of coordinated trading?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "UNKNOWN" in body["reply"]
    assert "no coordinated-trading detection" in body["reply"].lower()
    assert "no trader or wallet field" in body["reply"].lower()
    assert "Volume alone is not evidence of coordination" in body["reply"]
    assert "trader-level clustering" in body["reply"]
    # The partial answer still quotes the observed market section.
    assert "999 trades" in body["reply"]


def test_assistant_no_provider_recent_change_is_unknown(
    client, monkeypatch
):
    """Recent-change question: UNKNOWN — single window only (vision Q6)."""
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What changed recently?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "UNKNOWN" in body["reply"]
    assert "single window" in body["reply"].lower()
    assert "multi-window" in body["reply"].lower()
    assert "Phase C" in body["reply"]
    # Partial answer from the one window that exists.
    assert "999 trades" in body["reply"]
    assert "131859.82" in body["reply"]


def test_assistant_no_provider_comparison_needs_second_investigation(
    client, monkeypatch
):
    """Comparison is P1: no invented comparison from one report."""
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "Compare these two tokens.",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "two completed investigations" in body["reply"]
    assert "will not invent a comparison" in body["reply"]
    assert body["evidence_refs"] == []


def test_assistant_followup_liquidity_references_liquidity_section(
    client, monkeypatch
):
    """Follow-up 'what about its liquidity?' uses session context."""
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
    session_id = resp.json()["session_id"]
    assert "999 trades" in resp.json()["reply"]
    resp = client.post(
        "/api/assistant",
        json={
            "session_id": session_id,
            "message": "what about its liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] == session_id
    assert body["fallback"] is True
    assert "131859.82" in body["reply"]
    assert "EXACT" in body["reply"]
    assert "999 trades" not in body["reply"]


class RecordingProvider:
    """Fake LLM that records what it was sent, then answers."""

    def __init__(self, name, first, final_text):
        self.name = name
        self._first = first
        self._final_text = final_text
        self.calls = 0
        self.seen_messages = []
        self.seen_tools = []

    def complete(self, messages, tools=None):
        self.calls += 1
        self.seen_messages.append(list(messages))
        self.seen_tools.append(list(tools or []))
        if self.calls == 1:
            return self._first(messages)
        return AssistantReply(text=self._final_text, provider=self.name)


def test_assistant_mocked_gemini_receives_summary_and_restricted_tools(
    client, monkeypatch
):
    """Gemini path: bounded summary injected; tools pre-selected.

    The model investigates (calls the liquidity tool) instead of
    merely restating the summary; the schemas it is offered are
    restricted to the question's tools.
    """
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="gemini",
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="get_liquidity_observations",
                    arguments={"investigation_id": inv},
                )
            ],
            provider="gemini",
        ),
        final_text=(
            "Liquidity for JOB: boundary liquidity $131859.82, "
            "classification EXACT."
        ),
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": "What is happening with its liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "gemini"
    assert body["fallback"] is False
    assert body["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert "EXACT" in body["reply"]
    assert "131859.82" in body["reply"]
    # Bounded report summary injected as a system message.
    first_messages = provider.seen_messages[0]
    joined = "\n".join(str(m.get("content", "")) for m in first_messages)
    assert "Investigation report summary" in joined
    assert "131859.82" in joined
    assert "999 trades" in joined
    assert f"Current investigation: {inv}" in joined
    # Tool schemas restricted to the liquidity question's tools.
    offered = {
        t["function"]["name"] for t in provider.seen_tools[0]
    }
    assert offered == {"investigate_token", "get_liquidity_observations"}
    # Evidence refs are the liquidity section's refs only.
    assert body["evidence_refs"]
    assert not any(".md" in r for r in body["evidence_refs"])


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
    # Audit B6: one fixed preamble — the assistant couldn't answer,
    # so the reply quotes the report. No provider name, no error.
    assert (
        "The AI assistant couldn't answer right now" in body["reply"]
    )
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

def test_assistant_provider_failure_short_note_and_reason(
    client, monkeypatch, caplog
):
    """Regression: the live Gemini 400 (3 Dec 2026).

    When a configured provider fails, the reply must NOT dump the
    provider's raw error body (the live reply carried truncated
    400 JSON), and must NOT name the provider or claim no LLM is
    configured. Audit B6/B7: one fixed preamble plus one fixed
    quote label; the full error is logged server-side only.
    """
    from tailproof.ai.protocol import LLMError

    class _FailingProvider:
        name = "gemini"

        def complete(self, messages, tools=None):
            raise LLMError(
                'gemini request failed with HTTP 400: {"error": '
                '{"code": 400, "message": "Invalid JSON payload '
                'received. Unknown name \\"additionalProperties\\" '
                'at \'tools[0].function_declarations[0].parameters\'", '
                '"status": "INVALID_ARGUMENT"}}'
            )

    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: _FailingProvider()
    )
    monkeypatch.setattr(
        "backend.assistant._load_next_provider", lambda name: None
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
    assert body["fallback_reason"] == "provider_failed"
    assert body["reply"].startswith(
        "The AI assistant couldn't answer right now, so this reply "
        "quotes the investigation report directly."
    )
    assert "400" not in body["reply"]
    assert "additionalProperties" not in body["reply"]
    assert "Invalid JSON" not in body["reply"]
    assert "INVALID_ARGUMENT" not in body["reply"]
    assert "gemini" not in body["reply"].lower()
    assert "no llm configured" not in body["reply"].lower()
    assert (
        "Quoted from the investigation report — not generated by "
        "an AI model." in body["reply"]
    )
    # The deterministic content itself is unchanged and honest.
    assert "131859.82" in body["reply"]
    assert "EXACT" in body["reply"]
    # Full error went to the server log, not the user.
    assert "assistant_provider_failed" in caplog.text


def test_assistant_no_provider_fallback_reason_not_configured(
    client, monkeypatch
):
    """No LLM configured: fallback_reason names that state exactly."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What did you find?",
        },
    )
    body = resp.json()
    assert body["fallback"] is True
    assert body["fallback_reason"] == "not_configured"
    # Audit B7: the reply carries the single quote label — never a
    # configuration claim. The reason lives in the response dict
    # (and the banner), not in the reply text.
    assert (
        "Quoted from the investigation report — not generated by "
        "an AI model." in body["reply"]
    )
    assert "no llm configured" not in body["reply"].lower()


def test_assistant_evidence_refs_deduped_with_mint_and_onchain_body(
    client, monkeypatch
):
    """Regression: evidence refs duplicated files; body omitted on-chain refs.

    Live (3 Dec 2026): "Evidence refs (12)" listed the 5 stored
    files twice (plain + "evidence "-prefixed) and omitted the
    mint; the "Show me the evidence" body omitted the boundary tx
    and pool. Refs are now deduplicated from the record's own
    fields, mint first; the evidence-only body carries the
    on-chain references.
    """
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    resp = client.post(
        "/api/assistant",
        json={"investigation_id": inv, "message": "Show me the evidence."},
    )
    body = resp.json()
    refs = body["evidence_refs"]
    assert len(refs) == len(set(refs)), "refs must not repeat"
    assert not any(r.startswith("evidence ") for r in refs)
    assert f"mint {JOB_MINT}" in refs
    assert any("boundary tx" in r for r in refs)
    assert any(f"pool {JOB_POOL}" in r for r in refs)
    assert any("check-9Pq7aLAb.md" in r for r in refs)
    assert "On-chain references:" in body["reply"]
    assert "52uZBtUyRxXGtestboundarytxhash" in body["reply"]
