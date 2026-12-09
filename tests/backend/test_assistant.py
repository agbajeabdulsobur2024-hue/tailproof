"""Assistant endpoint tests.

Covers: mocked provider (tool call executed, follow-up keeps
context without repeating the mint), mocked Groq provider
(bounded report summary injected, tool schemas restricted to the
question), no-provider deterministic fallback (fallback=true,
reply quoted from the stored report, no invented facts) — now
QUESTION-AWARE: different questions produce different replies
from the relevant section(s) only, with question-relevant
evidence refs — honesty-boundary questions (copycat,
coordinated trading, recent change, comparison) answered UNKNOWN
with why and what would close the gap, and assistant validation
errors, and the investigate_token guard (3 Dec 2026): a completed
or running investigation for the token asked about removes
investigate_token from the offered tools, while no investigation,
a failed investigation (retry), and a different mint named this
turn keep it offered. Provider loading is patched at
``backend.assistant._load_provider``.
"""

from __future__ import annotations

import io
import json
import re
import time
import urllib.error

import pytest
from fastapi.testclient import TestClient

from backend.assistant import (
    AssistantReply,
    ToolCall,
    _attach_evidence_refs,
    _build_report_summary,
    _compact_tool_result,
    handle_assistant,
)
from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore, new_investigation, new_session
from test_api import (
    JOB_BOUNDARY_TX,
    JOB_MINT,
    JOB_POOL,
    _fake_report,
    _fake_runner,
    _poll_completed,
    _test_config,
)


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


def _wait_task_completed(client, task_id, timeout_s=20.0):
    """Poll the store until a task reaches a terminal state.

    WS6: assistant objectives become tasks; tests that drive the
    endpoint wait on the task, then read the investigation id
    from its stored result.
    """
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


def _completed_investigation(client):
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    return record


def test_assistant_mocked_provider_tool_call_and_followup_context(
    client, monkeypatch
):
    """WS6: an investigation objective becomes a task; the
    follow-up after it completes reuses session context through
    the provider path.

    Turn 1 names a token the session is not investigating, so
    the assistant investigates via the durable task runtime
    (provider "agent-runtime") instead of the LLM tool call.
    Turn 2, after the task completes, is a report-grounded
    follow-up: the provider reads the investigation id from the
    context note in messages, exactly as before.
    """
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
    # WS6 routes the objective to task creation.
    resp = client.post(
        "/api/assistant",
        json={"message": f"Investigate this token: {JOB_MINT}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "agent-runtime"
    assert body["fallback"] is False
    assert body["task_id"]
    assert body["task_state"] == "queued"
    assert body["tool_calls"] == []
    session_id = body["session_id"]
    task = _wait_task_completed(client, body["task_id"])
    assert task["state"] == "completed"
    investigation_id = task["result"]["investigation_id"]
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


def test_assistant_budget_truncation_is_disclosed_dv1(client, monkeypatch):
    """D-V-1 (G1): when the tool budget cuts a turn off, the reply
    says so — in the text and in the structured field.

    The provider keeps asking for the same retrieval tool past
    the QA budget (6 calls); the loop stops with the model still
    wanting tools. The reply must carry the disclosure note and
    ``budget_truncated: true``; the six executed calls stay in
    the trace.
    """
    record = _completed_investigation(client)
    investigation_id = record["investigation_id"]

    class _AlwaysTools:
        name = "always-tools"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            return AssistantReply(
                text="more tools",
                tool_calls=[
                    ToolCall(
                        name="get_liquidity_observations",
                        arguments={"investigation_id": investigation_id},
                    )
                ],
                provider=self.name,
            )

    provider = _AlwaysTools()
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    # Isolate the G1 tool-call budget: with real (large) tool
    # results the per-turn prompt budget would trip first and
    # the turn would degrade to the deterministic fallback
    # instead of reaching the tool-call budget. The prompt budget
    # is a separate bound with its own disclosure (the fallback
    # note); this test is about the tool-call cut-off only.
    monkeypatch.setattr(
        "tailproof.ai.tools.MAX_PROMPT_TOKENS_PER_TURN", 10**9
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": investigation_id,
            "message": "What is happening with its liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is False
    assert body["budget_truncated"] is True
    assert "tool-call budget" in body["reply"]
    assert "may be incomplete" in body["reply"]
    assert len(body["tool_calls"]) == 6
    assert all(
        call["name"] == "get_liquidity_observations"
        for call in body["tool_calls"]
    )
    # The disclosure rides on the saved session history and the
    # transcript too, not only the response.
    session = client.store.get_session(body["session_id"])
    assert "tool-call budget" in session["messages"][-1]["content"]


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
    # The deterministic path executes the plan's tools and
    # interprets the results: a general question reads the market,
    # liquidity, evidence, risk, and volume-liquidity tools, in
    # plan order.
    assert body["tool_calls"] == [
        {
            "name": "get_market_overview",
            "arguments": {"investigation_id": record["investigation_id"]},
        },
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": record["investigation_id"]},
        },
        {
            "name": "get_evidence",
            "arguments": {
                "investigation_id": record["investigation_id"],
                "ref": "",
            },
        },
        {
            "name": "get_risk_findings",
            "arguments": {"investigation_id": record["investigation_id"]},
        },
        {
            "name": "analyse_volume_liquidity_relationship",
            "arguments": {"investigation_id": record["investigation_id"]},
        },
    ]
    assert body["plan"]["category"] == "general"
    assert [s["tool"] for s in body["plan"]["steps"]] == [
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    ]
    assert [t["tool"] for t in body["tool_results"]] == [
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    ]
    assert body["interpretation"]["claims"]
    assert any(
        c["classification"] == "VERIFIED"
        for c in body["interpretation"]["claims"]
    )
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
        # The deterministic path executes the plan's tools: every
        # question drives at least one tool call.
        assert body["tool_calls"]
        assert "not generated by an ai model" in body["reply"].lower()
        return body

    volume = _ask("Is the volume suspicious?")
    assert "999 trades" in volume["reply"]
    assert "PARTIAL" in volume["reply"]
    assert "no validated signal" in volume["reply"].lower()
    assert "131859.82" not in volume["reply"]
    assert [c["name"] for c in volume["tool_calls"]] == [
        "get_market_overview"
    ]
    assert any("check-9Pq7aLAb.md" in r for r in volume["evidence_refs"])
    assert not any("boundary tx" in r for r in volume["evidence_refs"])

    evidence = _ask("Show me the evidence.")
    assert "check-9Pq7aLAb.md" in evidence["reply"]
    assert "999 trades" not in evidence["reply"]
    assert "131859.82" not in evidence["reply"]
    assert [c["name"] for c in evidence["tool_calls"]] == [
        "get_evidence"
    ]
    assert any("check-9Pq7aLAb.md" in r for r in evidence["evidence_refs"])
    assert any("boundary tx" in r for r in evidence["evidence_refs"])

    liquidity = _ask("What is the liquidity?")
    assert "131859.82" in liquidity["reply"]
    assert "EXACT" in liquidity["reply"]
    assert "999 trades" not in liquidity["reply"]
    assert [c["name"] for c in liquidity["tool_calls"]] == [
        "get_liquidity_observations"
    ]
    assert liquidity["evidence_refs"]
    assert not any(".md" in r for r in liquidity["evidence_refs"])

    identity = _ask("What do we know about this token's identity?")
    assert "JOB" in identity["reply"]
    assert "MEDIUM" in identity["reply"]
    # The identity tool (get_market_overview) returns the market
    # summary together with the identity, so the market figures
    # ride along — but no liquidity figure does.
    assert "131859.82" not in identity["reply"]
    assert [c["name"] for c in identity["tool_calls"]] == [
        "get_market_overview"
    ]

    general = _ask("What did you find?")
    assert "999 trades" in general["reply"]
    assert "131859.82" in general["reply"]
    assert "JOB" in general["reply"]
    assert "EXACT" in general["reply"]
    assert [c["name"] for c in general["tool_calls"]] == [
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    ]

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
    assert "trader-level clustering" in body["reply"].lower()
    # The partial answer still quotes the observed market section.
    assert "999 trades" in body["reply"]


def test_assistant_no_provider_recent_change_is_unknown(
    client, monkeypatch
):
    """Recent-change question: UNKNOWN — single window only (vision Q6).

    G2 (autonomous-agent spec, 6 Dec 2026): a recent-change
    question against a STALE stored report no longer answers
    UNKNOWN from the stored window — the stored evidence cannot
    answer what changed, so the router starts a fresh
    investigation task instead of a stale answer. The UNKNOWN
    answer is preserved as the no-runtime fallback (see
    test_g2_freshness.py::test_stale_current_state_without_
    runtime_falls_back_to_legacy): the agent never fabricates a
    "nothing changed" — it investigates, or says UNKNOWN.
    """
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
    # A fresh follow-up task was created for the stored mint.
    assert body["task_id"] is not None
    assert body["task_state"] in ("queued", "planning", "executing")
    assert "fresh investigation task" in body["reply"]
    assert "over a day old" in body["reply"]


def test_assistant_no_provider_comparison_needs_second_investigation(
    client, monkeypatch
):
    """Comparison is P1: no invented comparison from one report —
    but the one available report's findings are still quoted.

    Early-return correction (4 Dec 2026): a comparison question
    with one completed investigation in context used to return
    only the refusal template with empty evidence refs,
    discarding the report's substantive findings. Now the reply
    states the second investigation is missing, refuses to
    invent a comparison, AND quotes the available report with
    its evidence refs.
    """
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
    assert "A comparison cannot be made from a single report" in body["reply"]
    # The available report's findings are preserved, not discarded.
    assert "999 trades" in body["reply"]
    assert "131859.82" in body["reply"]
    assert body["evidence_refs"]


def test_assistant_no_provider_comparison_two_tokens_one_investigated(
    client, monkeypatch
):
    """Genuine two-token comparison, one investigated: quote the
    one report, state the second is unavailable, invent nothing.
    """
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": f"Compare {JOB_MINT} with {OTHER_MINT}.",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "two completed investigations" in body["reply"]
    assert "A comparison cannot be made from a single report" in body["reply"]
    assert "999 trades" in body["reply"]
    assert body["evidence_refs"]


def test_assistant_no_provider_comparison_no_investigation(
    client, monkeypatch
):
    """Incomplete comparison: no investigation in context, so there
    is nothing to quote — and nothing is invented to fill the gap.
    """
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    resp = client.post(
        "/api/assistant",
        json={"message": "Compare these two tokens."},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "No investigation report is available" in body["reply"]
    assert "999 trades" not in body["reply"]
    assert body["evidence_refs"] == []


def test_assistant_no_provider_measured_vs_identified_quotes_report(
    client, monkeypatch
):
    """Regression (routing fix): "measured vs only identified" + volume.

    The bare "vs" used to route this to comparison, so the reply
    was the "two completed investigations" template with empty
    evidence refs and the volume was never quoted. It must now
    answer from the report's market + identity sections.
    """
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": (
                "Which pools were measured vs only identified, and "
                "what was the 24h volume on the measured pool?"
            ),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "two completed investigations" not in body["reply"]
    assert "will not invent a comparison" not in body["reply"]
    assert "53796.66" in body["reply"]
    assert "999 trades" in body["reply"]
    assert "JOB" in body["reply"]
    assert body["evidence_refs"]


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


def test_assistant_mocked_groq_receives_summary_and_restricted_tools(
    client, monkeypatch
):
    """Groq path: bounded summary injected; tools pre-selected.

    The model investigates (calls the liquidity tool) instead of
    merely restating the summary; the schemas it is offered are
    restricted to the question's tools.
    """
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="get_liquidity_observations",
                    arguments={"investigation_id": inv},
                )
            ],
            provider="groq",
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
    assert body["provider"] == "groq"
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
    # Guard (3 Dec 2026): a completed investigation for this
    # token is already in context, so investigate_token is NOT
    # offered — offering it let the model start a duplicate
    # engine run for an already-investigated token.
    offered = {
        t["function"]["name"] for t in provider.seen_tools[0]
    }
    assert offered == {"get_liquidity_observations"}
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
    assert "No investigation report is available" in body["reply"]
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


def test_assistant_round2_429_falls_back_fast_without_sleeping(
    client, monkeypatch
):
    """Gap 2 regression: a round-2 429 degrades fast, never waits.

    The stored-evidence follow-up turn (A4 probe B wording) runs
    the real Groq provider path against mocked HTTP: round 1
    returns a get_liquidity_observations call, round 2 429s with
    the observed live Retry-After ("21", i.e. a 23s sleep on
    base). The turn must complete in under 5s as a deterministic
    fallback quoting the stored report — with exactly two HTTP
    attempts (round 1 + the failed round 2) and no retry.

    FAILS ON BASE: base sleeps 23s and retries (a third attempt),
    the turn takes ~26s and returns provider groq with
    fallback False — so the elapsed, attempt-count and fallback
    assertions all fail there. Passes with the fix.
    """
    record = _completed_investigation(client)
    inv = record["investigation_id"]

    monkeypatch.setenv("GROQ_API_KEY", "fake-key")
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)

    class _FakeResponse:
        def __init__(self, payload):
            self._body = json.dumps(payload).encode("utf-8")
            self.status = 200

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    round1 = {
        "choices": [{
            "message": {
                "content": "",
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "get_liquidity_observations",
                        "arguments": json.dumps(
                            {"investigation_id": inv}
                        ),
                    },
                }],
            },
        }],
        "usage": {"prompt_tokens": 2000, "completion_tokens": 150},
    }
    round2_final = {
        "choices": [{
            "message": {"content": "Boundary liquidity $131859.82."},
        }],
        "usage": {"prompt_tokens": 3400, "completion_tokens": 100},
    }
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return _FakeResponse(round1)
        if calls["n"] == 2:
            raise urllib.error.HTTPError(
                "https://api.groq.com/openai/v1/chat/completions",
                429,
                "Too Many Requests",
                {"Retry-After": "21"},
                io.BytesIO(
                    b'{"error": {"message": "Rate limit reached: '
                    b'Limit 8000, Used 7274, Requested 3489"}}'
                ),
            )
        # Base only: the retried round 2.
        return _FakeResponse(round2_final)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    started = time.monotonic()
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": (
                "What was the boundary liquidity measured for this "
                "token, and how many of its pools were measurable?"
            ),
        },
    )
    elapsed = time.monotonic() - started
    assert resp.status_code == 200
    body = resp.json()
    # No retry: round 1 + the failed round 2 only.
    assert calls["n"] == 2
    # The 429 degrades to the deterministic fallback, which
    # re-uses the round-1 tool result and quotes the report.
    assert body["provider"] == "deterministic-fallback"
    assert body["fallback"] is True
    assert body["fallback_reason"] == "provider_failed"
    assert body["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert "131859.82" in body["reply"]
    # The 5s follow-up target: the turn must not sleep out the
    # 21s Retry-After (base: ~26s).
    assert elapsed < 5.0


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
    """Regression: a live provider 400 (Gemini, 3 Dec 2026 — the
    provider is hard-excluded now, but the failure-handling
    contract is provider-agnostic).

    When a configured provider fails, the reply must NOT dump the
    provider's raw error body (the live reply carried truncated
    400 JSON), and must NOT name the provider or claim no LLM is
    configured. Audit B6/B7: one fixed preamble plus one fixed
    quote label; the full error is logged server-side only.
    """
    from tailproof.ai.protocol import LLMError

    class _FailingProvider:
        name = "groq"

        def complete(self, messages, tools=None):
            raise LLMError(
                'groq request failed with HTTP 400: {"error": '
                '{"message": "Invalid JSON payload received. '
                'Unknown field \\"bad_field\\" at '
                "'tools[0].function.parameters'\", "
                '"type": "invalid_request_error", '
                '"code": "invalid_request"}}'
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
    assert "bad_field" not in body["reply"]
    assert "Invalid JSON" not in body["reply"]
    assert "invalid_request_error" not in body["reply"]
    assert "groq" not in body["reply"].lower()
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


def test_assistant_provider_failure_stores_error_detail(
    client, monkeypatch, caplog
):
    """Groq failure forensics (9 Dec 2026): a real provider 429
    stores its structured error detail — HTTP status, error type,
    truncated body, timestamp — on the server log event AND on
    the transcript record, where a later investigation can read
    it. The user-facing reply still carries none of it.
    """
    from tailproof.ai.providers import GroqProvider, reset_provider_errors

    reset_provider_errors()

    def _raise_429(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            {},
            io.BytesIO(
                b'{"error": {"message": "Rate limit reached", '
                b'"type": "rate_limit_error"}}'
            ),
        )

    monkeypatch.setattr("urllib.request.urlopen", _raise_429)
    monkeypatch.setattr(
        "backend.assistant._load_provider",
        lambda: GroqProvider(api_key="sk-test-fake-key-do-not-use"),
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
    assert "429" not in body["reply"]
    assert "Rate limit" not in body["reply"]
    # Log event carries the structured detail.
    event = next(
        json.loads(r.message)
        for r in caplog.records
        if "assistant_provider_failed" in r.message
    )
    details = event["provider_error_details"]
    assert len(details) == 1
    assert details[0]["provider"] == "groq"
    assert details[0]["status"] == 429
    assert details[0]["error_type"] == "HTTPError"
    assert "Rate limit reached" in details[0]["message"]
    assert details[0]["at"]
    # Transcript record carries the same detail.
    transcript = client.get(
        f"/api/investigations/{record['investigation_id']}/transcript"
    )
    assert transcript.status_code == 200
    assistant_entries = [
        e
        for e in transcript.json()["entries"]
        if e.get("role") == "assistant"
    ]
    assert assistant_entries[-1]["fallback_reason"] == "provider_failed"
    assert (
        assistant_entries[-1]["provider_error_details"][0]["status"]
        == 429
    )


def test_assistant_provider_failure_fallback_detail_redacts_secrets(
    client, monkeypatch, caplog
):
    """D1/D2a (9 Dec 2026): an exception raised outside the provider
    HTTP layer carries no provider_error_detail, so the assistant
    fallback builds the detail from the exception string — that
    string must still be sanitised before it is logged or stored
    on the transcript, and the log event's raw ``providers`` field
    must not carry it either. No live LLM call is made: the stub
    provider raises a secret-bearing exception directly.
    """
    from tailproof.ai.providers import reset_provider_errors

    reset_provider_errors()
    secret = "sk-test-fake-key-do-not-use"
    token = "leaked-token-value"

    class _LeakingProvider:
        name = "groq"

        def complete(self, messages, tools=None):
            raise RuntimeError(
                f"boom: auth failed for Bearer {token} and "
                f'api_key "{secret}"'
            )

    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: _LeakingProvider()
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
    assert body["fallback_reason"] == "provider_failed"
    assert secret not in resp.text
    assert token not in resp.text
    # Log event: the fallback detail AND the raw providers field
    # are both redacted.
    event = next(
        json.loads(r.message)
        for r in caplog.records
        if "assistant_provider_failed" in r.message
    )
    details = event["provider_error_details"]
    assert len(details) == 1
    assert details[0]["provider"] == "groq"
    assert details[0]["status"] is None
    assert details[0]["error_type"] == "RuntimeError"
    assert secret not in json.dumps(details)
    assert token not in json.dumps(details)
    assert "[REDACTED]" in details[0]["message"]
    assert secret not in json.dumps(event["providers"])
    assert token not in json.dumps(event["providers"])
    assert "[REDACTED]" in json.dumps(event["providers"])
    # Transcript record carries the same redacted detail.
    transcript = client.get(
        f"/api/investigations/{record['investigation_id']}/transcript"
    )
    assert transcript.status_code == 200
    assistant_entries = [
        e
        for e in transcript.json()["entries"]
        if e.get("role") == "assistant"
    ]
    stored = assistant_entries[-1]["provider_error_details"]
    assert secret not in json.dumps(stored)
    assert token not in json.dumps(stored)
    assert "[REDACTED]" in stored[0]["message"]


def test_assistant_fallback_redacts_space_separated_api_key(
    client, monkeypatch, caplog
):
    """D4 (9 Dec 2026): the space-separated form. A secret-bearing
    exception raised outside the provider HTTP layer can carry a
    free-text ``api_key "value"`` (no ':' or '=') — the old
    sanitiser pattern never fired on it, so the value leaked
    into the fallback detail, the log event's ``providers``
    field, and the transcript. The secret is deliberately not
    sk-prefixed, so only the api_key pattern can redact it. No
    live LLM call is made: the stub provider raises directly.
    """
    from tailproof.ai.providers import reset_provider_errors

    reset_provider_errors()
    secret = "d4-test-api-key-99887766"

    class _LeakingProvider:
        name = "groq"

        def complete(self, messages, tools=None):
            raise RuntimeError(
                f'auth failed for api_key "{secret}"'
            )

    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: _LeakingProvider()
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
    assert body["fallback_reason"] == "provider_failed"
    assert secret not in resp.text
    event = next(
        json.loads(r.message)
        for r in caplog.records
        if "assistant_provider_failed" in r.message
    )
    details = event["provider_error_details"]
    assert len(details) == 1
    assert details[0]["error_type"] == "RuntimeError"
    assert secret not in json.dumps(details)
    assert "[REDACTED]" in details[0]["message"]
    assert secret not in json.dumps(event["providers"])
    assert "[REDACTED]" in json.dumps(event["providers"])
    transcript = client.get(
        f"/api/investigations/{record['investigation_id']}/transcript"
    )
    assert transcript.status_code == 200
    assistant_entries = [
        e
        for e in transcript.json()["entries"]
        if e.get("role") == "assistant"
    ]
    stored = assistant_entries[-1]["provider_error_details"]
    assert secret not in json.dumps(stored)
    assert "[REDACTED]" in stored[0]["message"]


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
    assert JOB_BOUNDARY_TX in body["reply"]

# -- investigate_token guard (3 Dec 2026) ----------------------------------
# Root cause: investigate_token was listed first in every category
# of _CATEGORY_TOOLS and the only narrowing branch kept it when NO
# investigation was in context — nothing removed it when a
# completed investigation already was. A model returning it for
# an already-investigated mint started a fresh engine run
# (~15 live CoinGecko calls, no dedup in start_investigation).
# The guard removes investigate_token from the offered schemas
# when a completed (or still running) investigation for the token
# being asked about is already in context — except when this turn
# names a different mint, or the in-context investigation failed
# (retry). All tests use mocked providers and the fake runner:
# no live calls, no network.

# Wrapped SOL mint: a valid-format mint distinct from JOB_MINT,
# used as the "different token" in the comparison test.
OTHER_MINT = "So11111111111111111111111111111111111111112"


def _offered_tool_names(provider) -> set:
    return {t["function"]["name"] for t in provider.seen_tools[0]}


def test_assistant_completed_investigation_excludes_investigate_token(
    client, monkeypatch
):
    """Guard (a): completed in context → investigate_token NOT offered.

    Follow-up about the already-investigated token is answered
    from the stored report via the read tools only; no duplicate
    engine run is started.
    """
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="get_liquidity_observations",
                    arguments={"investigation_id": inv},
                )
            ],
            provider="groq",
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
    assert body["fallback"] is False
    assert _offered_tool_names(provider) == {
        "get_liquidity_observations"
    }
    assert body["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert "131859.82" in body["reply"]
    # No duplicate investigation was started.
    assert len(client.store.list_investigations()) == 1


def test_assistant_completed_investigation_same_mint_named_excludes_investigate_token(
    client, monkeypatch
):
    """Guard (a, exact reported case): follow-up repeats the same mint.

    Naming the already-investigated mint in the message must not
    re-offer investigate_token for it.
    """
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="get_liquidity_observations",
                    arguments={"investigation_id": inv},
                )
            ],
            provider="groq",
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
            "message": f"What is the liquidity of {JOB_MINT}?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert _offered_tool_names(provider) == {
        "get_liquidity_observations"
    }
    assert body["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert len(client.store.list_investigations()) == 1


def test_assistant_no_investigation_still_offers_investigate_token_only(
    client, monkeypatch
):
    """Guard (b): no investigation in context → legitimate path kept.

    The model is offered only investigate_token, calls it, and a
    fresh investigation starts. WS6 routes endpoint turns that
    name a mint to task creation, so this guard — which is about
    ``handle_assistant``'s tool offering, not the router — calls
    the legacy path directly with the same message; the offering
    (investigate_token only — no read tools) and the fresh
    investigation start are unchanged.
    """
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="investigate_token",
                    arguments={"mint": JOB_MINT},
                )
            ],
            provider="groq",
        ),
        final_text="Investigation started for JOB.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    session = new_session()
    body = handle_assistant(
        client.store,
        client.app.state.tools,
        session,
        f"Investigate this token: {JOB_MINT}",
        None,
        None,
    )
    assert body["fallback"] is False
    assert _offered_tool_names(provider) == {"investigate_token"}
    assert body["tool_calls"] == [
        {"name": "investigate_token", "arguments": {"mint": JOB_MINT}}
    ]
    investigation_id = client.store.get_session(body["session_id"])[
        "current_investigation_id"
    ]
    record = _poll_completed(client, investigation_id)
    assert record["status"] == "completed"


def test_assistant_running_investigation_excludes_investigate_token(
    client, monkeypatch
):
    """Guard (c, running): a run already in flight is not duplicated.

    A follow-up while the investigation is still running is
    offered only the read tools; the model cannot start a second
    engine run for the same token while the first is in flight.
    """
    from backend.store import new_investigation

    running = new_investigation(JOB_MINT, None)
    client.store.save_investigation(running)
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="That investigation is still running.",
            provider="groq",
        ),
        final_text="That investigation is still running.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": running["investigation_id"],
            "message": "What is happening with its liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is False
    # The plan for a running investigation has no read steps —
    # there is no report to read — so no tools are offered at
    # all. The guard is that investigate_token is NOT among them:
    # a run already in flight is never duplicated.
    assert "investigate_token" not in _offered_tool_names(provider)
    assert _offered_tool_names(provider) == set()
    assert body["tool_calls"] == []
    assert len(client.store.list_investigations()) == 1


def test_assistant_failed_investigation_still_offers_investigate_token(
    client, monkeypatch
):
    """Guard (c, failed): a failed investigation stays retryable.

    A failed record has no report and no run in flight, so
    investigate_token must remain offered — retrying via the
    assistant is the legitimate path, and it starts a new run.
    """
    from backend.store import new_investigation

    failed = new_investigation(JOB_MINT, None)
    failed["status"] = "failed"
    failed["error"] = "boom"
    client.store.save_investigation(failed)
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="investigate_token",
                    arguments={"mint": JOB_MINT},
                )
            ],
            provider="groq",
        ),
        final_text="Investigation restarted for JOB.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": failed["investigation_id"],
            "message": "Try investigating this token again.",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is False
    assert "investigate_token" in _offered_tool_names(provider)
    assert body["tool_calls"] == [
        {"name": "investigate_token", "arguments": {"mint": JOB_MINT}}
    ]
    new_id = client.store.get_session(body["session_id"])[
        "current_investigation_id"
    ]
    assert new_id != failed["investigation_id"]
    record = _poll_completed(client, new_id)
    assert record["status"] == "completed"


def test_assistant_completed_investigation_different_mint_still_offers_investigate_token(
    client, monkeypatch
):
    """Guard (c, different mint): a second token stays investigable.

    Comparison names the current token first and a new mint
    second ("compare A and B"); investigate_token must stay
    offered so the model can start the second token's
    investigation — the comparison routing hint tells it to.
    compare_tokens is NOT offered here: the LLM path offers
    exactly the plan's tools, and compare_tokens is planned
    only once both investigations exist (the planner, not the
    category table, decides the offering).
    """
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="groq",
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="investigate_token",
                    arguments={"mint": OTHER_MINT},
                )
            ],
            provider="groq",
        ),
        final_text="Investigation started for the second token.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": (
                f"Compare {JOB_MINT} and {OTHER_MINT} — "
                "which has more volume?"
            ),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is False
    # The comparison plan quotes the one available report via the
    # general read, so get_evidence rides along with the market,
    # liquidity, risk, and volume-liquidity tools;
    # investigate_token stays offered for the second token.
    assert _offered_tool_names(provider) == {
        "investigate_token",
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    }
    assert body["tool_calls"] == [
        {"name": "investigate_token", "arguments": {"mint": OTHER_MINT}}
    ]
    new_id = client.store.get_session(body["session_id"])[
        "current_investigation_id"
    ]
    assert new_id != inv
    new_record = _poll_completed(client, new_id)
    assert new_record["status"] == "completed"
    assert new_record["mint"] == OTHER_MINT

# -- Workstream 1: evidence-defect regressions (4 Dec 2026) -----------------
# Defect 1: _build_report_summary listed pools[:5] only, so the model
# was shown 5 of 17 pools. Defect 2: the LLM path returned
# evidence_refs == [] for comparison-classified questions by design,
# and nothing required a VERIFIED claim to cite a ref.


def _17_pool_record() -> dict:
    """Completed JOB record mirroring the seeded investigation.

    17 pools discovered (1 measured, 16 identified-only), 5 stored
    evidence files, 7 observation refs — the shape whose evidence
    the original question's reply discarded.
    """
    report = _fake_report(JOB_MINT)
    pools = [
        {
            "address": JOB_POOL,
            "name": "JOB / SOL",
            "dex": "pumpswap",
            "program": "pumpswap",
            "pool_created_at": "2026-10-27T19:13:28Z",
            "measurable_candidate": True,
            "not_measured_reason": None,
        }
    ]
    dexes = [
        ("pump.fun", "pumpfun"),
        ("meteora", "meteora-damm-v2"),
        ("orca", "orca"),
        ("pumpswap", "pumpswap"),
    ]
    for i in range(16):
        dex, program = dexes[i % len(dexes)]
        pools.append(
            {
                "address": f"pool{i:02d}" + "B" * 38,
                "name": f"JOB / SOL ({dex})",
                "dex": dex,
                "program": program,
                "pool_created_at": "2026-10-27T19:13:28Z",
                "measurable_candidate": False,
                "not_measured_reason": "not selected as measurement candidate",
            }
        )
    report["identity"]["pools"] = pools
    report["liquidity_observations"][0]["evidence_refs"] = [
        f"boundary tx {JOB_BOUNDARY_TX}",
        f"pool {JOB_POOL}",
        f"route C measurement tx {JOB_BOUNDARY_TX}",
        f"deposit check tx {JOB_BOUNDARY_TX}",
        f"walk tx {JOB_BOUNDARY_TX}",
        f"vault tx {JOB_BOUNDARY_TX}",
        f"lp event tx {JOB_BOUNDARY_TX}",
    ]
    report["evidence_entries"] = [
        {
            "filename": f"20261203T090000Z_check-9Pq7aLAb-{n}.md",
            "sha256": f"{n}" * 64,
            "label": f"check-9Pq7aLAb-{n}",
        }
        for n in range(5)
    ]
    record = new_investigation(JOB_MINT, JOB_POOL)
    record.update(
        {
            "status": "completed",
            "verdict": report["verdict"],
            "verdict_reason": report["verdict_reason"],
            "report_markdown": "# Tailproof check — fake\n\nVerdict: checks run.",
            "report": report,
            "evidence_entries": report["evidence_entries"],
            "coingecko_calls_this_run": 17,
        }
    )
    return record


def test_build_report_summary_lists_all_17_pools():
    """Regression (Defect 1): the summary listed pools[:5] only.

    The seeded JOB investigation discovered 17 pools (1 measured,
    16 identified-only); the model was shown 5 and could present
    them as the complete inventory. Every discovered pool must
    appear, with the complete-list statement, and the inventory
    must never be cut by truncation.

    Note (BEI-2026-12-04-01): with the real 88-char boundary tx
    (not the old 31-char fake) the 17-pool summary exceeds the
    4000-char cap by ~100 chars, so the tail (last evidence refs
    and the no-validated-signal footer) is truncated. The pool
    inventory itself is intact — it sits early in the text — and
    the complete-list statement always precedes any truncation
    marker. Compacting the summary's evidence refs (or revisiting
    the cap) is a follow-up for the assistant owner, not this
    workstream.
    """
    record = _17_pool_record()
    summary = _build_report_summary(record)
    pools = record["report"]["identity"]["pools"]
    assert len(pools) == 17
    for pool in pools:
        assert pool["address"] in summary
    assert "17 pool(s) discovered" in summary
    assert "the list is complete, not a sample" in summary
    marker = summary.find("[summary truncated]")
    complete_at = summary.find("the list is complete, not a sample")
    assert complete_at != -1
    assert marker == -1 or complete_at < marker
    assert "999 trades" in summary
    assert "53796.66" in summary


def test_compact_liquidity_observations_includes_walk_counts():
    """584 retrieval gap (9 Dec 2026): the compacted trace is
    the recorded tool result — it projected each observation to
    pool / boundary_liquidity_usd / classification only, so the
    stored walk_rows_examined fact never reached the agent's
    visible result. The four walk counts must ride on the
    projection when present; old records without the field keep
    the previous shape for that field.
    """
    fresh = _compact_tool_result(
        "get_liquidity_observations",
        {
            "mint": JOB_MINT,
            "verdict": (
                "Checks run as described below; no risk "
                "conclusion is drawn."
            ),
            "liquidity_observations": [
                {
                    "pool": JOB_POOL,
                    "boundary_liquidity_usd": (
                        "131859.8152311924669298374029"
                    ),
                    "classification": "EXACT",
                    "walk_rows_examined": 584,
                    "walk_complete": True,
                    "lp_event_count": 0,
                    "unknown_event_count": 0,
                }
            ],
        },
    )
    assert fresh["ok"] is True
    obs = fresh["observations"][0]
    assert obs["pool"] == JOB_POOL
    assert (
        obs["boundary_liquidity_usd"]
        == "131859.8152311924669298374029"
    )
    assert obs["classification"] == "EXACT"
    assert obs["walk_rows_examined"] == 584
    assert obs["walk_complete"] is True
    assert obs["lp_event_count"] == 0
    assert obs["unknown_event_count"] == 0

    old = _compact_tool_result(
        "get_liquidity_observations",
        {
            "mint": JOB_MINT,
            "verdict": (
                "Checks run as described below; no risk "
                "conclusion is drawn."
            ),
            "liquidity_observations": [
                {
                    "pool": JOB_POOL,
                    "boundary_liquidity_usd": "131859.82",
                    "classification": "EXACT",
                    "walk_complete": True,
                    "lp_event_count": 0,
                    "unknown_event_count": 0,
                }
            ],
        },
    )
    old_obs = old["observations"][0]
    assert "walk_rows_examined" not in old_obs
    assert old_obs["walk_complete"] is True
    assert old_obs["lp_event_count"] == 0
    assert old_obs["unknown_event_count"] == 0


def test_build_report_summary_states_vault_walk_rows():
    """584 retrieval gap (9 Dec 2026): the live rows follow-up
    answered UNKNOWN citing the summary, which never stated the
    walk counts. A record carrying walk_rows_examined must state
    it in the liquidity line; a record without the field must
    not invent a count.
    """
    record = _17_pool_record()
    record["report"]["liquidity_observations"][0][
        "walk_rows_examined"
    ] = 584
    summary = _build_report_summary(record)
    assert "584 rows examined" in summary
    assert "0 LP events" in summary
    assert "0 unknown events" in summary
    assert "Vault walk complete" in summary

    old_record = _17_pool_record()
    old_summary = _build_report_summary(old_record)
    assert "rows examined" not in old_summary
    assert "Vault walk complete" in old_summary


def test_build_report_summary_omits_walk_clause_without_walk_fields():
    """An observation carrying no walk information at all (a
    fully old record) gets no walk clause — never a fabricated
    count.
    """
    record = _17_pool_record()
    obs = record["report"]["liquidity_observations"][0]
    for key in (
        "walk_rows_examined",
        "walk_complete",
        "lp_event_count",
        "unknown_event_count",
    ):
        obs.pop(key, None)
    summary = _build_report_summary(record)
    assert "Vault walk" not in summary
    assert "rows examined" not in summary


def test_assistant_llm_original_question_lists_all_pools_and_cites_evidence(
    client, monkeypatch
):
    """Regression (Defects 1+2, LLM path): the original question.

    "Which pools were measured vs only identified, and what was the
    24h volume on the measured pool?" The model must be shown all
    17 pools (not 5), and a reply labelling a claim VERIFIED must
    carry evidence refs.
    """
    record = _17_pool_record()
    client.store.save_investigation(record)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="fake-llm",
        first=lambda messages: AssistantReply(
            text=(
                "VERIFIED: JOB's measured pool has 24h volume "
                "$53796.66 across 999 trades (PARTIAL lower bound). "
                "The other 16 pools were only identified, not measured."
            ),
            provider="fake-llm",
        ),
        final_text="unused",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": (
                "Which pools were measured vs only identified, and "
                "what was the 24h volume on the measured pool?"
            ),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is False
    assert "VERIFIED" in body["reply"]
    assert body["evidence_refs"]
    # The summary the model was shown lists the whole inventory.
    joined = "\n".join(
        str(m.get("content", "")) for m in provider.seen_messages[0]
    )
    for pool in record["report"]["identity"]["pools"]:
        assert pool["address"] in joined
    assert "17 pool(s) discovered" in joined


def test_assistant_llm_comparison_question_keeps_evidence_refs(
    client, monkeypatch
):
    """Regression (Defect 2): comparison no longer empties refs.

    A genuine two-entity comparison question in the LLM path used
    to get evidence_refs == [] by design, even though the record
    holds evidence. It now carries the quoted report's full refs.
    """
    record = _17_pool_record()
    client.store.save_investigation(record)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="fake-llm",
        first=lambda messages: AssistantReply(
            text=(
                "VERIFIED: JOB's boundary liquidity is $131859.82, "
                "classification EXACT."
            ),
            provider="fake-llm",
        ),
        final_text="unused",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": (
                "Compare JOB with " + "So" + "1" * 42 + " — "
                "which is better?"
            ),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is False
    assert "VERIFIED" in body["reply"]
    assert body["evidence_refs"]
    assert any(".md" in r for r in body["evidence_refs"])
    assert any(
        JOB_BOUNDARY_TX in r
        for r in body["evidence_refs"]
    )


def test_attach_evidence_refs_verified_claim_widens_to_full_refs():
    """VERIFIED claim + empty section refs -> full deduped refs.

    A volume-market question on a record with no stored files has
    no section refs; a VERIFIED claim must not go out uncited, so
    the refs widen to the record's mint / boundary-tx / pool refs.
    """
    record = _17_pool_record()
    report = record["report"]
    report["evidence_entries"] = []
    record["evidence_entries"] = []
    reply = "VERIFIED: the boundary liquidity is $131859.82."
    text, refs = _attach_evidence_refs(
        record, report, "volume-market", reply
    )
    assert text == reply
    assert refs
    assert any(f"mint {JOB_MINT}" in r for r in refs)
    assert any(
        JOB_BOUNDARY_TX in r for r in refs
    )


def test_attach_evidence_refs_non_verified_claim_keeps_section_refs():
    """No VERIFIED claim: section refs stand, even when empty."""
    record = _17_pool_record()
    report = record["report"]
    report["evidence_entries"] = []
    record["evidence_entries"] = []
    text, refs = _attach_evidence_refs(
        record, report, "volume-market", "OBSERVED: something happened."
    )
    assert text == "OBSERVED: something happened."
    assert refs == []


def test_attach_evidence_refs_verified_claim_without_evidence_is_flagged():
    """VERIFIED claim + no evidence anywhere: flag it, don't cite air.

    The record holds nothing to cite (no mint, no observations, no
    files), so the reply carries an explicit uncited caveat.
    """
    record = _17_pool_record()
    report = record["report"]
    report["mint"] = None
    record["mint"] = None
    report["liquidity_observations"] = []
    report["evidence_entries"] = []
    record["evidence_entries"] = []
    text, refs = _attach_evidence_refs(
        record, report, "volume-market", "VERIFIED: the boundary is exact."
    )
    assert refs == []
    assert "uncited" in text
