"""D-INT-3 (master closure, 6 Dec 2026): the deterministic fallback
dumped the generic investigation report for out-of-scope questions.

The stored run-3 transcript shows "What about BONK — investigate
that too." answered with the ABR report dump. The D-A6 fix closed
that phrasing for a TERMINAL task (router section 3); this file
covers the remaining holes, all in the shared ``handle_assistant``
path so both the LLM and the deterministic path benefit:

- a new-token question with NO task in context (router section 4),
- a new-token question in possessive form ("What is BONK's
  liquidity?"), which no detector caught before,
- an unrelated question ("What's the weather...?", "Tell me a
  joke") with an investigation in context,
- and guards: questions answerable from stored evidence still
  return it, and questions with insufficient evidence still say
  UNKNOWN with why.

Zero live CoinGecko calls: MemoryStore + fake starter, provider
patched to None (deterministic path) where the route is driven.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.agent_objective import extract_new_token_symbol
from backend.assistant import classify_question, handle_assistant
from backend.assistant_tasks import route_assistant_turn
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tasks import new_task
from backend.tools import build_tools
from tailproof.ai.planner import PlanContext, build_plan

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
TX = "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp"


def _report(generated_at: str) -> dict:
    return {
        "mint": MINT,
        "generated_at_utc": generated_at,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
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


def _setup(*, state: str = "completed", with_task: bool = True):
    """(store, service, tools, session, task|None, investigation_id).

    The stored investigation's report is fresh (1h old). With a
    task, the session mirrors the A-M re-run shape (terminal task
    bound to the investigation); without one, the turn takes the
    legacy report-grounded path (router section 4).
    """
    now = datetime.now(timezone.utc)
    generated = _iso(now - timedelta(hours=1))
    store = MemoryStore()
    investigation_id = "inv-dint3"
    store.save_investigation({
        "investigation_id": investigation_id,
        "mint": MINT,
        "status": "completed",
        "created_at": generated,
        "report": _report(generated),
    })
    service = TaskService(store)
    task = None
    if with_task:
        task = new_task(
            f"Investigate {MINT}", "web:test",
            {"kind": "token_investigation", "mint": MINT},
        )
        task["state"] = state
        task["result"] = {
            "investigation_id": investigation_id,
            "objective": {"mint": MINT},
            "summary": "Token investigation for mint.",
            "termination": state,
        }
        store.save_task(task)
    tools = build_tools(store, lambda mint, pool=None: {
        "investigation_id": investigation_id,
        "status": "completed", "mint": mint,
    })
    session = {
        "session_id": "s-dint3",
        "messages": [],
        "current_mint": MINT,
        "current_investigation_id": investigation_id,
    }
    if task is not None:
        session["current_task_id"] = task["task_id"]
    return store, service, tools, session, task, investigation_id


def _route(store, service, tools, session, message, monkeypatch):
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    runs: list[str] = []
    response = route_assistant_turn(
        store, tools, session, message, None, None,
        task_service=service, runtime=object(),
        run_task=lambda task_id: runs.append(task_id),
    )
    return response, runs


def _direct(store, tools, session, message, investigation_id, monkeypatch):
    """Drive handle_assistant with no provider (deterministic)."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    return handle_assistant(
        store, tools, session, message, None, investigation_id,
    )


# -- classifier: out-of-scope is a category of its own --------------

def test_unrelated_questions_classify_out_of_scope():
    for message in (
        "What's the weather in Lagos today?",
        "Tell me a joke.",
        "What is the capital of France?",
        "How are you?",
        "Hello, what can you do?",
    ):
        primary, tied = classify_question(message, has_investigation=True)
        assert primary == "out-of-scope", message
        assert tied == ["out-of-scope"]


def test_report_seeking_questions_stay_general():
    for message in (
        "What did you find?",
        "What did the investigation find? Give me the full report.",
        "Give me a summary of the report.",
        "What is the progress of the investigation?",
        "Follow-up on B?",
        "Tell me more about this token.",
    ):
        primary, tied = classify_question(message, has_investigation=True)
        assert primary == "general", message
        assert tied == ["general"]


# -- planner: out-of-scope / new-token plan no read steps -----------

def test_planner_plans_no_steps_for_out_of_scope():
    plan = build_plan(PlanContext(
        message="What's the weather in Lagos today?",
        primary="out-of-scope", tied=["out-of-scope"],
        has_investigation=True, investigation_id="inv-dint3",
        investigation_status="completed", current_mint=MINT,
        category_tools={}, available_tools=frozenset(),
    ))
    assert plan.category == "out-of-scope"
    assert plan.answerable is False
    assert plan.steps == []
    assert [g.topic for g in plan.gaps] == ["out-of-scope"]


def test_planner_plans_no_steps_for_new_token_and_names_it():
    plan = build_plan(PlanContext(
        message="What about BONK?",
        primary="new-token", tied=["new-token"],
        has_investigation=True, investigation_id="inv-dint3",
        investigation_status="completed", current_mint=MINT,
        category_tools={}, available_tools=frozenset(),
        new_token_symbol="BONK",
    ))
    assert plan.category == "new-token"
    assert plan.answerable is False
    assert plan.steps == []
    assert [g.topic for g in plan.gaps] == ["new-token"]
    assert "BONK" in plan.gaps[0].what


# -- detector: the possessive form names a new token -----------------

def test_possessive_form_names_new_token_symbol():
    assert (
        extract_new_token_symbol(
            "What is BONK's liquidity?", current_symbol="JOB"
        )
        == "BONK"
    )
    assert (
        extract_new_token_symbol(
            "Is WIF's volume higher than JOB's?", current_symbol="JOB"
        )
        == "WIF"
    )


def test_possessive_form_excludes_current_token_and_ordinary_words():
    # The current token's own possessive is a follow-up, not a
    # new token; ordinary possessives are never tickers.
    assert (
        extract_new_token_symbol(
            "What is JOB's liquidity?", current_symbol="JOB"
        )
        is None
    )
    assert (
        extract_new_token_symbol("What is today's volume?")
        is None
    )
    assert (
        extract_new_token_symbol("What is the token's liquidity?")
        is None
    )


# -- (1) "What about BONK?" with NO task in context ------------------

def test_what_about_bonk_without_task_demands_mint_not_report(monkeypatch):
    # The D-INT-3 hole the D-A6 gate does not cover: no terminal
    # task, so the router falls through to the legacy path, which
    # used to answer from the old report.
    store, service, tools, session, task, inv = _setup(with_task=False)
    response, runs = _route(
        store, service, tools, session, "What about BONK", monkeypatch,
    )
    assert runs == []
    assert len(store.list_tasks()) == 0
    assert "Token symbol 'BONK'" in response["reply"]
    assert "131859.82" not in response["reply"]
    assert "53796.66" not in response["reply"]
    assert response["tool_calls"] == []
    assert response["plan"]["category"] == "new-token"
    assert response["plan"]["answerable"] is False
    assert response["fallback"] is True
    assert response["fallback_reason"] == "needs_input"


def test_what_about_bonk_investigate_that_too_without_task(monkeypatch):
    # The exact D-A6 evidence phrasing, without a terminal task:
    # the turn must demand the mint, never the old report.
    store, service, tools, session, task, inv = _setup(with_task=False)
    response, runs = _route(
        store, service, tools, session,
        "What about BONK — investigate that too.", monkeypatch,
    )
    assert "mint" in response["reply"].lower()
    assert "131859.82" not in response["reply"]
    assert "53796.66" not in response["reply"]
    assert response["tool_calls"] == []


def test_possessive_new_token_question_without_task(monkeypatch):
    # "What is BONK's liquidity?" classifies as liquidity; the
    # question is still about BONK, so the stored report cannot
    # answer it — no current-token liquidity figure may stand in
    # for BONK's.
    store, service, tools, session, task, inv = _setup(with_task=False)
    response, runs = _route(
        store, service, tools, session,
        "What is BONK's liquidity?", monkeypatch,
    )
    assert "Token symbol 'BONK'" in response["reply"]
    assert "131859.82" not in response["reply"]
    assert response["tool_calls"] == []
    assert response["plan"]["category"] == "new-token"


def test_current_token_symbol_still_returns_report(monkeypatch):
    # Guard: naming the CURRENT token's own symbol is a
    # follow-up, not a new token.
    store, service, tools, session, task, inv = _setup(with_task=False)
    response, runs = _route(
        store, service, tools, session, "What about JOB?", monkeypatch,
    )
    assert "Token symbol" not in response["reply"]
    assert "131859.82" in response["reply"]


# -- (2) unrelated questions -----------------------------------------

@pytest.mark.parametrize(
    "message",
    [
        "What's the weather in Lagos today?",
        "Tell me a joke.",
        "What is the capital of France?",
    ],
)
def test_unrelated_question_gets_limitation_not_report(
    message, monkeypatch
):
    store, service, tools, session, task, inv = _setup(with_task=False)
    response, runs = _route(
        store, service, tools, session, message, monkeypatch,
    )
    assert runs == []
    assert "131859.82" not in response["reply"]
    assert "53796.66" not in response["reply"]
    assert "DogWifJob" not in response["reply"]
    assert "can't answer" in response["reply"]
    assert response["tool_calls"] == []
    assert response["tool_results"] == []
    assert response["evidence_refs"] == []
    assert response["plan"]["category"] == "out-of-scope"
    assert response["plan"]["answerable"] is False
    assert response["plan"]["steps"] == []
    assert response["fallback"] is True
    assert response["fallback_reason"] == "out_of_scope"
    assert response["interpretation"]["claims"] == []
    assert (
        response["interpretation"]["unknowns"][0]["topic"]
        == "out-of-scope"
    )


def test_unrelated_question_direct_path_records_turn_in_transcript(
    monkeypatch,
):
    # The short-circuit still records the turn (session save +
    # transcript), like any other turn — it only skips the
    # provider call and the tool reads.
    store, service, tools, session, task, inv = _setup(with_task=False)
    response = _direct(
        store, tools, session,
        "What's the weather in Lagos today?", inv, monkeypatch,
    )
    assert "can't answer" in response["reply"]
    transcript = store.get_transcript(inv)
    assert transcript is not None
    live = [e for e in transcript["entries"] if not e.get("superseded")]
    assert len(live) == 2
    assert live[0]["content"] == "What's the weather in Lagos today?"
    assert live[1]["content"] == response["reply"]
    assert live[1]["tool_calls"] == []


def test_unrelated_question_without_investigation_keeps_old_reply(
    monkeypatch,
):
    # No investigation in context: the existing no-investigation
    # flow already answers honestly, and its wording is pinned
    # by existing tests — the short-circuit does not replace it.
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    store = MemoryStore()
    tools = build_tools(store, lambda mint, pool=None: {})
    session = {"session_id": "s-dint3-none", "messages": []}
    response = handle_assistant(
        store, tools, session,
        "What's the weather in Lagos today?", None, None,
    )
    assert "No investigation report is available" in response["reply"]
    assert response["tool_calls"] == []


# -- (3) questions answerable from stored evidence (guards) ----------

def test_answerable_follow_up_still_returns_stored_evidence(monkeypatch):
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session,
        "What did the investigation find? Give me the full report.",
        monkeypatch,
    )
    assert runs == []
    assert "131859.82" in response["reply"]
    assert response["plan"]["category"] == "general"


def test_answerable_liquidity_question_still_returns_figure(monkeypatch):
    store, service, tools, session, task, inv = _setup(with_task=False)
    response = _direct(
        store, tools, session,
        "What is the boundary liquidity for the main pool, "
        "and what does it mean?",
        inv, monkeypatch,
    )
    assert "131859.82" in response["reply"]
    assert response["plan"]["category"] == "liquidity"
    assert response["tool_calls"]


# -- (4) questions requiring a new investigation ----------------------

def test_investigate_new_token_without_task_demands_mint(monkeypatch):
    store, service, tools, session, task, inv = _setup(with_task=False)
    response, runs = _route(
        store, service, tools, session, "Investigate BONK", monkeypatch,
    )
    assert "Token symbol 'BONK'" in response["reply"]
    assert "131859.82" not in response["reply"]
    assert response["tool_calls"] == []


# -- (5) questions with insufficient evidence -------------------------

def test_coordination_question_says_unknown_not_fabricated(monkeypatch):
    store, service, tools, session, task, inv = _setup(with_task=False)
    response = _direct(
        store, tools, session,
        "Was trading coordinated?", inv, monkeypatch,
    )
    assert "UNKNOWN" in response["reply"]
    assert "coordinat" in response["reply"].lower()
    # The read tools ran (the question is answered from stored
    # evidence plus the gap), but no coordination verdict is
    # invented: the interpretation carries the gap as unknown.
    assert response["tool_calls"]
    topics = [
        u["topic"] for u in response["interpretation"]["unknowns"]
    ]
    assert "coordination" in topics


# -- guard: comparison referents are not out-of-scope ----------------

def test_comparison_referent_still_reaches_the_provider(monkeypatch):
    """Regression (found by the full suite): "What about the first
    one?" inside a comparison names slot A, not a new token and
    not an unrelated topic — the LLM path must still run, with
    the slot labels in context."""
    from backend.assistant import AssistantReply, handle_assistant
    from backend.store import set_comparison_slots

    store, service, tools, session, task, inv = _setup(with_task=False)
    store.save_investigation({
        "investigation_id": "inv-dint3-b",
        "mint": "So11111111111111111111111111111111111111112",
        "status": "completed",
        "created_at": _iso(datetime.now(timezone.utc)),
        "report": {"mint": "So11111111111111111111111111111111111111112",
                   "identity": {"symbol": "WSOL", "name": "Wrapped SOL",
                                "confidence": "MEDIUM", "pools": []}},
    })
    set_comparison_slots(session, inv, "inv-dint3-b")

    class _Provider:
        name = "fake-llm"
        calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            return AssistantReply(
                text="Slot A it is.", provider=self.name,
            )

    provider = _Provider()
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    response = handle_assistant(
        store, tools, session, "What about the first one?", None, inv,
    )
    assert provider.calls == 1
    assert response["fallback"] is False
    assert response["plan"]["category"] == "general"
