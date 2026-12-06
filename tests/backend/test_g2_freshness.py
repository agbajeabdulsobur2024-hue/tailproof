"""G2 (autonomous-agent spec, 6 Dec 2026): follow-up freshness
and sufficiency.

A stored report older than the 24h horizon plus a current-state
question starts a fresh investigation task instead of a stale
answer; a stale report asked about historically is answered from
it, with its age disclosed; a fresh report is answered from it
with zero new calls. Zero live CoinGecko calls.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.agent_service import submit_objective
from backend.assistant_tasks import route_assistant_turn
from backend.freshness import (
    FRESHNESS_HOURS,
    assess_follow_up,
    assess_plan_gaps,
    is_stale,
    report_age_hours,
    staleness_note,
)
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tasks import new_task
from backend.tools import build_tools

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
WSOL_MINT = "So11111111111111111111111111111111111111112"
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


def _setup(*, age_hours: float):
    """(store, service, tools, session, task, investigation_id).

    The stored investigation's report is ``age_hours`` old.
    The session has a completed task bound to it.
    """
    now = datetime.now(timezone.utc)
    generated = _iso(now - timedelta(hours=age_hours))
    store = MemoryStore()
    investigation_id = "inv-g2"
    store.save_investigation({
        "investigation_id": investigation_id,
        "mint": MINT,
        "status": "completed",
        "created_at": generated,
        "report": _report(generated),
    })
    service = TaskService(store)
    task = new_task(
        f"Investigate {MINT}", "web:test",
        {"kind": "token_investigation", "mint": MINT},
    )
    task["state"] = "completed"
    task["result"] = {
        "investigation_id": investigation_id,
        "objective": {"mint": MINT},
        "summary": "Token investigation for mint.",
        "termination": "completed",
    }
    store.save_task(task)
    tools = build_tools(store, lambda mint, pool=None: {
        "investigation_id": investigation_id,
        "status": "completed", "mint": mint,
    })
    session = {
        "session_id": "s-g2",
        "messages": [],
        "current_mint": MINT,
        "current_investigation_id": investigation_id,
        "current_task_id": task["task_id"],
    }
    return store, service, tools, session, task, investigation_id


def _route(store, service, tools, session, message, **kwargs):
    runs: list[str] = []
    response = route_assistant_turn(
        store, tools, session, message, None, None,
        task_service=service, runtime=object(),
        run_task=lambda task_id: runs.append(task_id),
        **kwargs,
    )
    return response, runs


# -- freshness unit behaviour -----------------------------------------

def test_freshness_horizon_is_24_hours():
    assert FRESHNESS_HOURS == 24


def test_stale_report_is_detected_and_fresh_is_not():
    now = datetime.now(timezone.utc)
    fresh = {"report": {"generated_at_utc": _iso(now - timedelta(hours=1))}}
    stale = {"report": {"generated_at_utc": _iso(now - timedelta(hours=72))}}
    assert not is_stale(fresh, now=now)
    assert is_stale(stale, now=now)
    assert report_age_hours(stale, now=now) == pytest.approx(72.0, abs=0.01)


def test_unparseable_timestamp_is_never_stale():
    record = {"report": {"generated_at_utc": "not-a-date"}}
    assert not is_stale(record)
    assert report_age_hours(record) is None
    assert staleness_note(record) is None


def test_assess_follow_up_matrix():
    now = datetime.now(timezone.utc)
    fresh = {"report": {"generated_at_utc": _iso(now - timedelta(hours=1))}}
    stale = {"report": {"generated_at_utc": _iso(now - timedelta(hours=72))}}
    # Fresh: always sufficient.
    assert assess_follow_up(
        "What has changed lately?", fresh, now=now)["sufficient"]
    # Stale + current-state: not sufficient.
    stale_current = assess_follow_up(
        "What has changed lately?", stale, now=now)
    assert not stale_current["sufficient"]
    assert stale_current["reason"] == "stale_current_state"
    # Stale + historical: sufficient.
    stale_hist = assess_follow_up(
        "What did the report say about the liquidity?", stale, now=now)
    assert stale_hist["sufficient"]
    assert stale_hist["reason"] == "stale_but_historical"
    # No record: sufficient (the legacy path handles it).
    assert assess_follow_up("What is this?", None)["sufficient"]


def test_staleness_note_states_the_age():
    now = datetime.now(timezone.utc)
    stale = {"report": {"generated_at_utc": _iso(now - timedelta(hours=72))}}
    note = staleness_note(stale, now=now)
    assert note is not None
    assert "3.0 days ago" in note
    assert "not current state" in note
    fresh = {"report": {"generated_at_utc": _iso(now - timedelta(hours=1))}}
    assert staleness_note(fresh, now=now) is None


# -- routing: the four G2 cases ----------------------------------------

def test_fresh_report_follow_up_uses_legacy_path_zero_new_tasks():
    store, service, tools, session, task, inv = _setup(age_hours=1)
    response, runs = _route(
        store, service, tools, session,
        "What was the boundary liquidity?",
    )
    assert response["task_id"] == task["task_id"]
    assert response["task_state"] == "completed"
    assert runs == []
    assert len(store.list_tasks()) == 1
    assert "131859.82" in response["reply"]


def test_stale_report_current_state_starts_a_follow_up_task():
    store, service, tools, session, task, inv = _setup(age_hours=72)
    response, runs = _route(
        store, service, tools, session,
        "What has changed with this token lately? Is the price still the same now?",
    )
    assert response["task_id"] != task["task_id"]
    assert runs == [response["task_id"]]
    new_task_record = store.get_task(response["task_id"])
    assert new_task_record["subject"]["mint"] == MINT
    assert "fresh investigation task" in response["reply"]
    assert session["current_task_id"] == response["task_id"]


def test_second_mint_comparison_still_starts_a_task():
    store, service, tools, session, task, inv = _setup(age_hours=1)
    response, runs = _route(
        store, service, tools, session,
        f"Investigate {WSOL_MINT} and compare it with this token",
    )
    assert response["task_id"] != task["task_id"]
    assert runs == [response["task_id"]]
    new_task_record = store.get_task(response["task_id"])
    assert new_task_record["subject"]["mint"] == WSOL_MINT


def test_stale_report_historical_question_discloses_age():
    store, service, tools, session, task, inv = _setup(age_hours=72)
    response, runs = _route(
        store, service, tools, session,
        "What did the report say about the liquidity?",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Note: this report was generated" in response["reply"]
    assert "ago" in response["reply"]
    assert "not current state" in response["reply"]


def test_stale_current_state_without_runtime_falls_back_to_legacy():
    # The endpoint never fails for want of a runtime: with no
    # task services the stale current-state question is answered
    # from the stored report (with its age disclosed) instead.
    # The answer is UNKNOWN about what changed — never a
    # fabricated "nothing changed" (vision Q6, preserved here).
    store, service, tools, session, task, inv = _setup(age_hours=72)
    response = route_assistant_turn(
        store, tools, session,
        "What has changed lately?", None, None,
    )
    assert response["task_id"] == task["task_id"]
    assert "Note: this report was generated" in response["reply"]
    assert "UNKNOWN" in response["reply"]


# -- D-V-2: the plan-gap branch, as a distinct check ------------------
#
# assess_plan_gaps consults ONLY the deterministic plan's gaps.
# A gap a new investigation would close routes to a task; any
# other gap (or the same gap with nothing to investigate) does
# not. These unit tests pin the check itself; the router tests
# below pin that route_assistant_turn consults it before the
# legacy path.

def test_plan_gap_comparison_single_with_second_mint_is_closable():
    verdict = assess_plan_gaps(
        ["comparison-single"], second_mint=WSOL_MINT, mint=MINT,
    )
    assert verdict is not None
    assert verdict["sufficient"] is False
    assert verdict["reason"] == "plan_gap_comparison_single"
    assert verdict["gap"] == "comparison-single"
    assert verdict["mint"] == WSOL_MINT


def test_plan_gap_comparison_single_without_second_mint_is_not():
    # The comparison cannot be closed — no second token was
    # named — so the turn stays on the stored report.
    assert assess_plan_gaps(["comparison-single"], mint=MINT) is None


def test_plan_gap_no_investigation_with_mint_is_closable():
    verdict = assess_plan_gaps(
        ["no-investigation"], mint=MINT,
    )
    assert verdict is not None
    assert verdict["sufficient"] is False
    assert verdict["reason"] == "plan_gap_no_investigation"
    assert verdict["mint"] == MINT


def test_plan_gap_no_investigation_without_mint_is_not():
    assert assess_plan_gaps(["no-investigation"]) is None


def test_plan_gap_report_pending_with_investigate_step_is_closable():
    # Nothing is in flight; the report comes into being only by
    # starting the investigation the plan already names.
    verdict = assess_plan_gaps(
        ["report-pending"], mint=MINT, investigate_mint=MINT,
    )
    assert verdict is not None
    assert verdict["sufficient"] is False
    assert verdict["reason"] == "plan_gap_report_pending"
    assert verdict["mint"] == MINT


def test_plan_gap_report_pending_while_running_is_not_closable():
    # The investigation is already running (the plan carries the
    # gap with NO investigate step): a second investigation
    # would duplicate work, so the turn falls through.
    assert assess_plan_gaps(["report-pending"], mint=MINT) is None


def test_plan_gap_honesty_boundary_gaps_are_not_closable():
    # A new investigation closes none of these: copycat needs a
    # creation signature, volume-signal needs a validated model,
    # recent-change needs a second window.
    for topic in ("copycat", "volume-signal", "recent-change"):
        assert assess_plan_gaps(
            [topic], second_mint=WSOL_MINT, mint=MINT,
            investigate_mint=MINT,
        ) is None


def test_plan_gap_comparison_single_routes_to_a_task_dv2_section3():
    """D-V-2 (§3): a comparison naming a second mint address —
    with NO investigation verb, so §2 does not route it — is
    NOT routed to a task by the plan-gap check. §2's own rule
    sends a comparison about an investigation in context to
    the report-grounded path, and the plan-gap check must not
    override it: the turn answers from the stored report (the
    deterministic comparison template) with zero new tasks.
    The B2 repair (6 Dec 2026) narrowed the check to
    no-investigation / report-pending after the first version
    hijacked these turns and broke three test_assistant.py
    guards (LLM comparison keeps evidence refs; no-provider
    comparison quotes the one report; a different mint stays
    investigable).
    """
    store, service, tools, session, task, inv = _setup(age_hours=1)
    response, runs = _route(
        store, service, tools, session,
        f"How does this token compare to {WSOL_MINT}?",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert len(store.list_tasks()) == 1
    assert "comparison needs two" not in response["reply"]


def test_plan_gap_comparison_without_second_mint_stays_on_report():
    """D-V-2: a comparison question naming no second token has a
    comparison-single gap nothing can close — the turn answers
    from the stored report with zero new tasks.
    """
    store, service, tools, session, task, inv = _setup(age_hours=1)
    response, runs = _route(
        store, service, tools, session,
        "How does this token compare to others?",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert len(store.list_tasks()) == 1


def test_plan_gap_comparison_single_routes_to_a_task_dv2_section4():
    """D-V-2 (§4): the same fall-through applies when a stored
    investigation is in context but no task is — the comparison
    is answered from the stored report, not routed to a task
    by the plan-gap check (see the §3 test above for why).
    """
    now = datetime.now(timezone.utc)
    generated = _iso(now - timedelta(hours=1))
    store = MemoryStore()
    investigation_id = "inv-g2-s4"
    store.save_investigation({
        "investigation_id": investigation_id,
        "mint": MINT,
        "status": "completed",
        "created_at": generated,
        "report": _report(generated),
    })
    service = TaskService(store)
    tools = build_tools(store, lambda mint, pool=None: {
        "investigation_id": investigation_id,
        "status": "completed", "mint": mint,
    })
    session = {
        "session_id": "s-g2-s4",
        "messages": [],
        "current_mint": MINT,
        "current_investigation_id": investigation_id,
    }
    response, runs = _route(
        store, service, tools, session,
        f"How does this token compare to {WSOL_MINT}?",
    )
    assert runs == []
    assert len(store.list_tasks()) == 0
    assert "comparison needs two" not in response["reply"]


def test_plan_gap_report_pending_routes_to_a_task_dv2_section4():
    """D-V-2 (§4), the live plan-gap branch: the session is
    bound to a mint (in_context) but NO stored investigation
    record exists for it, and the turn asks about that mint
    with no investigation verb — so §2 lets it through and the
    deterministic plan carries a report-pending gap with an
    investigate step. The plan-gap check routes it to a task
    for that mint instead of answering from nothing.
    """
    store = MemoryStore()
    service = TaskService(store)
    tools = build_tools(store, lambda mint, pool=None: {
        "investigation_id": "inv-g2-rp",
        "status": "completed", "mint": mint,
    })
    session = {
        "session_id": "s-g2-rp",
        "messages": [],
        "current_mint": MINT,
        "current_investigation_id": None,
    }
    response, runs = _route(
        store, service, tools, session,
        f"What is the liquidity of {MINT}?",
    )
    assert runs == [response["task_id"]]
    new_task_record = store.get_task(response["task_id"])
    assert new_task_record["subject"]["mint"] == MINT
