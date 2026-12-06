"""Assistant comparison referents (Phase E Tier 1, 1.1).

Covers: the ``compare_tokens`` tool (validates, returns rows +
summary + warnings, never invents a verdict), the deterministic
comparison reply when both slots are set, the clarification
reply for an unqualified "its liquidity" inside a comparison,
"first one" / "second one" resolving to slot A / slot B, and the
primary slot never being rebound by a comparison turn.
"""

from __future__ import annotations

import pytest

from backend.assistant import (
    AssistantReply,
    ToolCall,
    _comparison_ambiguous,
    _comparison_context_note,
    _comparison_referent,
    handle_assistant,
)
from backend.store import MemoryStore, new_session, set_comparison_slots
from backend.tools import build_tools
from test_comparison import MINT_A, MINT_B, _record


@pytest.fixture()
def store():
    store = MemoryStore()
    store.save_investigation(_record("aaa", MINT_A))
    store.save_investigation(
        _record("bbb", MINT_B, liquidity_classification="APPROXIMATE")
    )
    return store


@pytest.fixture()
def tools(store):
    return build_tools(store, lambda mint, pool=None: {})


def _session_with_slots():
    session = new_session()
    session["current_mint"] = MINT_A
    session["current_investigation_id"] = "aaa"
    set_comparison_slots(session, "aaa", "bbb")
    return session


def test_compare_tokens_tool_returns_rows_and_summary(store, tools):
    result = tools["compare_tokens"](
        {"investigation_a_id": "aaa", "investigation_b_id": "bbb"}
    )
    assert "error" not in result
    assert result["basis"] == "stored-reports"
    assert len(result["field_comparisons"]) == 8
    assert result["difference_summary"]
    assert result["comparability_warnings"]
    assert "signal" not in str(result).lower()


def test_compare_tokens_tool_rejects_running_slot(store, tools):
    store.save_investigation(_record("run", MINT_A, status="running"))
    result = tools["compare_tokens"](
        {"investigation_a_id": "aaa", "investigation_b_id": "run"}
    )
    assert "still running" in result["error"]


def test_compare_tokens_tool_rejects_unknown_id(store, tools):
    result = tools["compare_tokens"](
        {"investigation_a_id": "aaa", "investigation_b_id": "nope"}
    )
    assert "unknown investigation" in result["error"]


def test_eight_tools_registered(tools):
    # WS2 added await_investigation as the sixth registered tool;
    # Stage 2 (6 Dec 2026) added get_risk_findings and
    # analyse_volume_liquidity_relationship as the seventh and
    # eighth.
    assert set(tools) == {
        "investigate_token",
        "await_investigation",
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "compare_tokens",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    }


def test_first_one_second_one_resolve_to_slots():
    assert _comparison_referent("What about the first one?") == "a"
    assert _comparison_referent("And the second token?") == "b"
    assert _comparison_referent("What is its liquidity?") is None


def test_context_note_carries_slot_labels(store):
    session = _session_with_slots()
    note = _comparison_context_note(session, store)
    assert note is not None
    assert "slot A" in note
    assert "slot B" in note
    assert "aaa" in note and "bbb" in note
    assert "first one" in note and "second one" in note
    assert "ask which token is meant" in note


def test_context_note_none_without_both_slots(store):
    session = new_session()
    assert _comparison_context_note(session, store) is None
    set_comparison_slots(session, "aaa", None)
    assert _comparison_context_note(session, store) is None


def test_unqualified_its_liquidity_is_ambiguous(store):
    session = _session_with_slots()
    assert _comparison_ambiguous(store, session, "What is its liquidity?")
    assert _comparison_ambiguous(store, session, "How is the volume?")
    # A named referent resolves it.
    assert not _comparison_ambiguous(
        store, session, "What is the first one's liquidity?"
    )
    assert not _comparison_ambiguous(
        store, session, "Compare their liquidity"
    )
    # No slots set: the primary slot resolves "its" as before.
    plain = new_session()
    plain["current_investigation_id"] = "aaa"
    assert not _comparison_ambiguous(store, plain, "What is its liquidity?")


def test_deterministic_path_clarifies_instead_of_guessing(store, tools):
    session = _session_with_slots()
    response = handle_assistant(
        store, tools, session, "What is its liquidity?", None, None
    )
    assert "does not say which one" in response["reply"]
    assert "first one (slot A)" in response["reply"]
    assert response["evidence_refs"] == []


def test_deterministic_path_compares_when_slots_set(store, tools):
    session = _session_with_slots()
    response = handle_assistant(
        store, tools, session, "Compare these two tokens", None, None
    )
    reply = response["reply"]
    assert "Identity confidence" in reply
    # Field rows render under their dotted field names
    # (interpreter quotes the comparator's field_comparisons).
    assert "liquidity.measurement_classification" in reply
    assert "no ranking" in reply
    assert "cannot compare tokens from a single report" not in reply
    # Evidence refs attached (primary report's full set — see the
    # merge note: the old path cited both reports' refs).
    assert response["evidence_refs"]


def test_deterministic_path_without_slots_keeps_single_report_note(
    store, tools
):
    session = new_session()
    session["current_mint"] = MINT_A
    session["current_investigation_id"] = "aaa"
    response = handle_assistant(
        store, tools, session, "Compare these two tokens", None, None
    )
    assert "cannot be made from a single report" in response["reply"]


class ScriptedProvider:
    """Fake LLM: first reply calls a tool, second returns final text."""

    def __init__(self, first, final_text):
        self.name = "fake-llm"
        self._first = first
        self.final_text = final_text
        self.calls = 0
        self.seen_messages = None

    def complete(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            self.seen_messages = list(messages)
            return self._first(messages)
        return AssistantReply(text=self.final_text, provider=self.name)


def test_compare_tokens_call_fills_slots_without_rebinding_primary(
    store, tools, monkeypatch
):
    """A provider-driven compare_tokens turn sets the additive slots
    and leaves the primary slot exactly as it was (D7 invariant)."""
    session = new_session()
    session["current_mint"] = MINT_A
    session["current_investigation_id"] = "aaa"
    provider = ScriptedProvider(
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="compare_tokens",
                    arguments={
                        "investigation_a_id": "aaa",
                        "investigation_b_id": "bbb",
                    },
                )
            ],
            provider="fake-llm",
        ),
        final_text="Compared the two tokens.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    response = handle_assistant(
        store, tools, session, "Compare these two tokens", None, None
    )
    assert response["reply"] == "Compared the two tokens."
    assert response["tool_calls"][0]["name"] == "compare_tokens"
    # Additive slots filled by the explicit compare request…
    assert session["comparison"]["slot_a"] == "aaa"
    assert session["comparison"]["slot_b"] == "bbb"
    # …primary slot untouched (D7 invariant).
    assert session["current_mint"] == MINT_A
    assert session["current_investigation_id"] == "aaa"


def test_llm_path_receives_slot_labels_in_context(
    store, tools, monkeypatch
):
    """The provider sees the slot A/B labels so 'first one' /
    'second one' resolve to slot A / slot B."""
    session = _session_with_slots()
    seen = {}

    def _first(messages):
        seen["messages"] = list(messages)
        return AssistantReply(text="Slot A it is.", provider="fake-llm")

    provider = ScriptedProvider(_first, "Slot A it is.")
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    handle_assistant(
        store, tools, session, "What about the first one?", None, None
    )
    joined = "\n".join(
        m.get("content", "") for m in seen["messages"]
    )
    assert "slot A is" in joined
    assert "slot B is" in joined
    assert "aaa" in joined and "bbb" in joined


def test_handle_assistant_deterministic_comparison_turn(store, tools):
    session = _session_with_slots()
    response = handle_assistant(
        store, tools, session, "Compare these two tokens", None, None
    )
    assert "Identity confidence" in response["reply"]
    assert response["session_id"] == session["session_id"]
    # Primary slot untouched by the comparison turn.
    assert session["current_investigation_id"] == "aaa"
    assert session["comparison"]["slot_a"] == "aaa"
