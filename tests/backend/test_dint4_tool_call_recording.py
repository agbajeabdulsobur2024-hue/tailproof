"""D-INT-4 (master closure, 6 Dec 2026): a live Groq turn recorded
``tool_calls: []`` while its prose cited tool-derived figures and
named the tools (integration verification, Q1 retry).

Two recording gaps, both in the shared assistant path:

1. The LLM may answer from the report summary in context without
   calling any tool. The turn then records no call while citing
   figures the summary carries — the audit trail does not support
   the citations. The fix executes the plan's read steps after
   such an answer (stored records only), so the recorded calls
   are the actual evidence sources for the question.
2. ``_make_tool_executor`` dropped unknown-tool calls entirely:
   the error was returned but nothing was appended to the trace,
   so a call the model attempted vanished from the record.

These tests drive ``handle_assistant`` directly with scripted
providers (no live LLM, no CoinGecko): the provider answers from
"summary" prose, calls a real tool, calls an unknown tool, or
raises through a tool — and the response + transcript must show
exactly the calls that actually executed, with the right tool
identity and arguments, failed calls recorded honestly, and no
call recorded twice.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.assistant import AssistantReply, ToolCall, handle_assistant
from backend.store import MemoryStore
from backend.tools import build_tools

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
TX = "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp"
WSOL_MINT = "So11111111111111111111111111111111111111112"


def _report(generated_at: str) -> dict:
    return {
        "mint": MINT,
        "generated_at_utc": generated_at,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "identity": {
            "name": "DogWifJob", "symbol": "JOB", "decimals": 6,
            "confidence": "MEDIUM",
            "pools": [{"address": POOL, "program": "pumpswap"}],
        },
        "market": [{
            "pool": POOL, "trade_count": 999,
            "volume_usd": "53796.66", "volume_complete": False,
        }],
        "liquidity_observations": [{
            "pool": POOL, "boundary_liquidity_usd": "131859.82",
            "boundary_tx_hash": TX, "classification": "EXACT",
            "evidence_refs": [f"boundary tx {TX}"],
        }],
        "errors": [],
        "evidence_entries": [
            {"filename": "check-9Pq7aLAb.md", "sha256": "a" * 64}
        ],
    }


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _setup():
    """(store, tools, session, investigation_id, started)."""
    now = datetime.now(timezone.utc)
    generated = _iso(now - timedelta(hours=1))
    store = MemoryStore()
    investigation_id = "inv-dint4"
    store.save_investigation({
        "investigation_id": investigation_id,
        "mint": MINT,
        "status": "completed",
        "created_at": generated,
        "report": _report(generated),
    })
    started: list[str] = []

    def _start(mint: str, pool=None):
        started.append(mint)
        return {
            "investigation_id": investigation_id,
            "status": "completed", "mint": mint,
        }

    tools = build_tools(store, _start)
    session = {
        "session_id": "s-dint4",
        "messages": [],
        "current_mint": MINT,
        "current_investigation_id": investigation_id,
    }
    return store, tools, session, investigation_id, started


class ScriptedProvider:
    """Fake LLM: scripted first reply, then a final text.

    ``first`` is an AssistantReply (text and/or tool calls); every
    later ``complete`` returns ``final_text`` with no tool calls.
    """

    def __init__(self, first, final_text):
        self.name = "fake-llm"
        self._first = first
        self._final_text = final_text
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return self._first
        return AssistantReply(text=self._final_text, provider=self.name)


def _ask(store, tools, session, message, investigation_id,
         provider, monkeypatch, *, retry=False):
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    return handle_assistant(
        store, tools, session, message, None, investigation_id,
        retry=retry,
    )


def _live_transcript_entries(store, investigation_id):
    record = store.get_transcript(investigation_id)
    assert record is not None
    return [e for e in record["entries"] if not e.get("superseded")]


# -- (1) the D-INT-4 fault: answer from context, no tool called -----

def test_llm_answer_from_summary_still_records_the_evidence_call(
    monkeypatch,
):
    """The exact D-INT-4 shape: the model quotes the boundary
    figure and names get_liquidity_observations without calling
    it. The turn must now record the plan's read step, executed
    for real, so the citations have a trace."""
    store, tools, session, inv, started = _setup()
    provider = ScriptedProvider(
        AssistantReply(
            text=(
                "The boundary liquidity is $131859.82 (EXACT), "
                "from get_liquidity_observations."
            ),
            provider="fake-llm",
        ),
        final_text="unused",
    )
    response = _ask(
        store, tools, session,
        "What is the boundary liquidity for the main pool?",
        inv, provider, monkeypatch,
    )
    assert response["provider"] == "fake-llm"
    assert response["fallback"] is False
    assert "131859.82" in response["reply"]
    # The recorded call is the plan's read step, actually
    # executed in this turn — not the planned list copied over.
    assert response["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert response["tool_results"] == [
        {
            "tool": "get_liquidity_observations",
            "ok": True,
            "observations": [{
                "pool": POOL,
                "boundary_liquidity_usd": "131859.82",
                "classification": "EXACT",
            }],
        }
    ]
    # The transcript carries the same call as the response.
    live = _live_transcript_entries(store, inv)
    assert live[-1]["tool_calls"] == response["tool_calls"]
    assert started == []


def test_model_tool_call_is_recorded_exactly_once(monkeypatch):
    """Guard: when the model DOES call the tool, the grounding
    pass must not execute it a second time."""
    store, tools, session, inv, started = _setup()
    provider = ScriptedProvider(
        AssistantReply(
            text="",
            tool_calls=[ToolCall(
                name="get_liquidity_observations",
                arguments={"investigation_id": inv},
            )],
            provider="fake-llm",
        ),
        final_text="The boundary liquidity is $131859.82 (EXACT).",
    )
    response = _ask(
        store, tools, session,
        "What is the boundary liquidity for the main pool?",
        inv, provider, monkeypatch,
    )
    assert response["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert len(response["tool_results"]) == 1
    assert provider.calls == 2


def test_grounding_pass_never_starts_an_investigation(monkeypatch):
    """A question naming a DIFFERENT mint plans investigate_token
    in the LLM path. When the model answers without calling it,
    the grounding pass must not execute it — no engine run, no
    new investigation, no CoinGecko spend."""
    store, tools, session, inv, started = _setup()
    provider = ScriptedProvider(
        AssistantReply(
            text="I don't have an investigation for that token yet.",
            provider="fake-llm",
        ),
        final_text="unused",
    )
    response = _ask(
        store, tools, session,
        f"Investigate {WSOL_MINT}", inv, provider, monkeypatch,
    )
    assert response["tool_calls"] == []
    assert started == []
    assert store.get_investigation(inv)["mint"] == MINT


# -- (2) unknown and failed tool calls are recorded honestly --------

def test_unknown_tool_call_is_recorded_with_its_error(monkeypatch):
    store, tools, session, inv, started = _setup()
    provider = ScriptedProvider(
        AssistantReply(
            text="",
            tool_calls=[ToolCall(
                name="get_nonexistent_evidence",
                arguments={"investigation_id": inv},
            )],
            provider="fake-llm",
        ),
        final_text="The evidence could not be retrieved.",
    )
    response = _ask(
        store, tools, session,
        "Show me the evidence.", inv, provider, monkeypatch,
    )
    assert response["tool_calls"] == [
        {
            "name": "get_nonexistent_evidence",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert response["tool_results"] == [
        {
            "tool": "get_nonexistent_evidence",
            "ok": False,
            "error": "unknown tool: get_nonexistent_evidence",
        }
    ]
    assert "could not be retrieved" in response["reply"]
    live = _live_transcript_entries(store, inv)
    assert live[-1]["tool_calls"] == response["tool_calls"]


class _RaisingTool:
    """A registered tool whose call raises."""

    name = "get_market_overview"

    def schema(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": "raises",
                "parameters": {},
            },
        }

    def __call__(self, arguments):
        raise RuntimeError("boom: store unavailable")


def test_failed_tool_call_is_recorded_with_its_error(monkeypatch):
    store, tools, session, inv, started = _setup()
    tools["get_market_overview"] = _RaisingTool()
    provider = ScriptedProvider(
        AssistantReply(
            text="",
            tool_calls=[ToolCall(
                name="get_market_overview",
                arguments={"investigation_id": inv},
            )],
            provider="fake-llm",
        ),
        final_text="The market overview could not be read.",
    )
    response = _ask(
        store, tools, session,
        "What was the 24h volume?", inv, provider, monkeypatch,
    )
    assert response["tool_calls"] == [
        {
            "name": "get_market_overview",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert response["tool_results"][0]["tool"] == "get_market_overview"
    assert response["tool_results"][0]["ok"] is False
    assert "boom" in response["tool_results"][0]["error"]
    live = _live_transcript_entries(store, inv)
    assert live[-1]["tool_calls"] == response["tool_calls"]


# -- (3) retry / re-ask creates no duplicate tool-call records -----

def test_retry_supersedes_and_records_tool_calls_once(monkeypatch):
    store, tools, session, inv, started = _setup()
    message = "What is the boundary liquidity for the main pool?"
    first_provider = ScriptedProvider(
        AssistantReply(
            text="The boundary liquidity is $131859.82 (EXACT).",
            provider="fake-llm",
        ),
        final_text="unused",
    )
    first = _ask(
        store, tools, session, message, inv, first_provider, monkeypatch,
    )
    assert len(first["tool_calls"]) == 1
    second_provider = ScriptedProvider(
        AssistantReply(
            text="The boundary liquidity is $131859.82 (EXACT).",
            provider="fake-llm",
        ),
        final_text="unused",
    )
    second = _ask(
        store, tools, session, message, inv, second_provider,
        monkeypatch, retry=True,
    )
    assert len(second["tool_calls"]) == 1
    # One live assistant entry, carrying one call — the re-ask
    # superseded the first turn instead of duplicating it.
    record = store.get_transcript(inv)
    assert record is not None
    assistants = [
        e for e in record["entries"] if e.get("role") == "assistant"
    ]
    assert len(assistants) == 2
    assert assistants[0].get("superseded") is True
    assert assistants[1].get("superseded") is not True
    assert assistants[1]["tool_calls"] == second["tool_calls"]
    assert len(assistants[1]["tool_calls"]) == 1
