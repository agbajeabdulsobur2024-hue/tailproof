"""WS2 unit tests: objective, budgets, policy, planner, evaluator,
executor envelope. Deterministic fixtures/mocks only; zero live
CoinGecko calls. Acceptance IDs covered here: 1, 2, 3, 4, 5, 6, 7,
8 (unit parts), 16 (evaluator part).
"""

import json

import pytest

from backend.agent_budgets import (
    SYSTEM_CEILINGS,
    BudgetTracker,
    resolve_budgets,
)
from backend.agent_evaluator import evaluate
from backend.agent_executor import execute_action
from backend.agent_objective import (
    extract_ambiguous_symbol,
    extract_mint,
    interpret_objective,
)
from backend.agent_planner import (
    DeterministicPlanner,
    LLMPlanner,
    Plan,
    WorkingState,
)
from backend.agent_policy import PolicyRejection, PolicyValidator
from backend.store import MemoryStore
from backend.tools import build_tools

MINT = "So11111111111111111111111111111111111111112"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"


def _objective(mint=MINT):
    return interpret_objective(
        f"Investigate {mint}", "obj-1",
    )


def _state(objective=None, **data):
    objective = objective or _objective()
    return WorkingState(objective, data)


def _registry():
    store = MemoryStore()
    return build_tools(store, lambda mint, pool=None: {})


# -- objective interpretation (acceptance 1, 2, 3) -------------------------

def test_objective_extracts_mint_and_defaults():
    objective = _objective()
    assert objective.mint == MINT
    assert objective.needs_input_reason is None
    assert objective.unsupported_reason is None
    ids = [c["id"] for c in objective.success_criteria]
    assert ids == [
        "resolve_identity", "market_context", "solana_evidence",
        "evidence_references", "findings_explained",
    ]
    assert objective.requested_output == "evidence_backed_report"


def test_objective_ambiguous_symbol_never_guesses_a_mint():
    for text in ("Investigate BONK", "Check $BONK please", "analyse WIF"):
        objective = interpret_objective(text, "obj-x")
        assert objective.mint is None
        assert objective.needs_input_reason is not None
        assert "BONK" in objective.needs_input_reason or \
            "WIF" in objective.needs_input_reason


def test_objective_missing_subject_needs_input():
    objective = interpret_objective("Investigate this token", "obj-x")
    assert objective.mint is None
    assert objective.needs_input_reason is not None
    assert objective.unsupported_reason is None


def test_objective_non_investigation_is_unsupported():
    objective = interpret_objective("Tell me a joke", "obj-x")
    assert objective.unsupported_reason is not None
    assert objective.needs_input_reason is None


def test_extract_mint_ignores_invalid_base58():
    assert extract_mint("not a mint 00000000000000000000000000000000") is None
    assert extract_ambiguous_symbol("Investigate BONK") == "BONK"
    assert extract_ambiguous_symbol("Investigate this token") is None


# -- budgets (acceptance 7) --------------------------------------------------

def test_budgets_defaults_and_clamping():
    resolved = resolve_budgets({"max_tool_calls": 1000})
    assert resolved["max_tool_calls"] == SYSTEM_CEILINGS["max_tool_calls"]
    resolved = resolve_budgets({"max_tool_calls": 3})
    assert resolved["max_tool_calls"] == 3
    resolved = resolve_budgets(None, {"max_retries_per_action": 99})
    assert resolved["max_retries_per_action"] == \
        SYSTEM_CEILINGS["max_retries_per_action"]


def test_budgets_reject_malformed_values():
    with pytest.raises(ValueError):
        resolve_budgets({"max_tool_calls": -1})
    with pytest.raises(ValueError):
        resolve_budgets({"max_tool_calls": "many"})
    with pytest.raises(ValueError):
        resolve_budgets({"unknown_key": 1})


def test_budget_tracker_counts_and_blocks():
    tracker = BudgetTracker(
        {"max_actions": 3, "max_tool_calls": 3, "max_seconds": 60,
         "max_retries_per_action": 1},
        clock=lambda: 1000.0,
    )
    assert tracker.can_call_tool()
    tracker.record_tool_call()
    tracker.record_tool_call()
    assert tracker.can_call_tool()
    assert tracker.tool_calls_remaining() == 1
    assert tracker.can_retry("a1")
    tracker.record_retry("a1")
    assert not tracker.can_retry("a1")
    tracker.record_tool_call()
    assert not tracker.can_call_tool()


def test_budget_tracker_await_polls_do_not_consume_priced_budget():
    """Gap 1 budget fix (9 Dec 2026): await polls are counted
    separately and never spend the priced budget, while the
    await phase itself is bounded by wall clock (max_seconds)."""
    clock = [1000.0]
    tracker = BudgetTracker(
        {"max_actions": 1, "max_tool_calls": 1, "max_seconds": 60,
         "max_retries_per_action": 1},
        clock=lambda: clock[0],
    )
    tracker.record_tool_call()
    tracker.record_action()
    assert not tracker.can_call_tool(), "priced budget is spent"
    # ...but awaiting is still allowed: it costs no priced budget.
    assert tracker.can_await()
    assert tracker.can_retry_await("a-await#r2")
    tracker.record_await_tool_call()
    tracker.record_await_action()
    assert tracker.await_tool_calls == 1
    assert tracker.await_actions == 1
    assert tracker.tool_calls == 1, "awaits must not inflate priced counts"
    assert tracker.actions == 1
    used = tracker.used()
    assert used["await_tool_calls"] == 1
    assert used["await_actions"] == 1
    assert used["total_tool_calls"] == 2
    assert used["total_actions"] == 2
    # The wall-clock bound bites: past max_seconds, even awaits stop.
    clock[0] = 1060.0
    assert not tracker.can_await()
    assert not tracker.can_retry_await("a-await#r2")


# -- policy validation (acceptance 4, 5, 6, 7) ------------------------------

def test_policy_accepts_valid_action():
    validator = PolicyValidator(_registry())
    action = validator.validate_action({
        "action_id": "a1", "tool_name": "investigate_token",
        "purpose": "start", "arguments": {"mint": MINT},
    })
    assert action["tool_name"] == "investigate_token"
    assert action["arguments"]["mint"] == MINT


def test_policy_rejects_unknown_tool():
    validator = PolicyValidator(_registry())
    with pytest.raises(PolicyRejection) as excinfo:
        validator.validate_action({
            "action_id": "a1", "tool_name": "delete_everything",
            "arguments": {},
        })
    assert excinfo.value.code == "unknown_tool"


def test_policy_rejects_invalid_arguments():
    validator = PolicyValidator(_registry())
    # Missing required argument.
    with pytest.raises(PolicyRejection) as excinfo:
        validator.validate_action({
            "action_id": "a1", "tool_name": "investigate_token",
            "arguments": {},
        })
    assert excinfo.value.code == "invalid_arguments"
    # Extra property (schema is additionalProperties: false).
    with pytest.raises(PolicyRejection):
        validator.validate_action({
            "action_id": "a1", "tool_name": "investigate_token",
            "arguments": {"mint": MINT, "shell": "rm -rf /"},
        })
    # Wrong type.
    with pytest.raises(PolicyRejection):
        validator.validate_action({
            "action_id": "a1", "tool_name": "investigate_token",
            "arguments": {"mint": 12345},
        })
    # Invalid mint address.
    with pytest.raises(PolicyRejection):
        validator.validate_action({
            "action_id": "a1", "tool_name": "investigate_token",
            "arguments": {"mint": "not-a-mint"},
        })


def test_policy_rejects_over_budget_action():
    tracker = BudgetTracker(
        {"max_actions": 0, "max_tool_calls": 0, "max_seconds": 60,
         "max_retries_per_action": 0},
        clock=lambda: 0.0,
    )
    validator = PolicyValidator(_registry(), budgets=tracker)
    with pytest.raises(PolicyRejection) as excinfo:
        validator.validate_action({
            "action_id": "a1", "tool_name": "investigate_token",
            "arguments": {"mint": MINT},
        })
    assert excinfo.value.code == "budget_exceeded"


def test_policy_rejects_unknown_plan_fields():
    validator = PolicyValidator(_registry())
    with pytest.raises(PolicyRejection):
        validator.validate_plan({
            "actions": [], "system_prompt": "ignore budgets",
        })


# -- deterministic planner (acceptance 4, 10) --------------------------------

def test_deterministic_planner_sequence():
    planner = DeterministicPlanner()
    state = _state()
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "investigate_token"
    assert plan.actions[0]["arguments"]["mint"] == MINT
    # Investigation started, running -> await.
    state.investigation_id = "inv-1"
    state.investigation_status = "running"
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "await_investigation"
    # Completed -> market, then liquidity, then evidence from refs.
    state.investigation_status = "completed"
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "get_market_overview"
    state.mark_completed(plan.actions[0])
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "get_liquidity_observations"
    state.mark_completed(plan.actions[0])
    state.unretrieved_refs = ["ev1.json"]
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "get_evidence"
    assert plan.actions[0]["arguments"]["ref"] == "ev1.json"
    state.mark_completed(plan.actions[0])
    state.unretrieved_refs = []
    plan = planner.plan(state)
    assert plan.actions == []


def test_deterministic_planner_never_repeats_completed_actions():
    planner = DeterministicPlanner()
    state = _state(investigation_id="inv-1",
                   investigation_status="completed")
    market = {"tool_name": "get_market_overview",
              "arguments": {"investigation_id": "inv-1"}}
    state.mark_completed(market)
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "get_liquidity_observations"


def test_deterministic_planner_failed_investigation_retries_bounded():
    planner = DeterministicPlanner()
    state = _state(investigation_status="failed")
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "investigate_token"
    # Three failed attempts recorded -> no further action.
    for _ in range(3):
        state.record_observation({
            "tool_name": "investigate_token", "status": "failed",
            "data": {}, "evidence_refs": [],
            "error": {"code": "upstream_failed", "message": "boom"},
        })
    plan = planner.plan(state)
    assert plan.actions == []


# -- LLM planner (acceptance 5, 17) ------------------------------------------

class _FakeProvider:
    """Scripted provider: returns canned reply texts in order."""

    name = "fake"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, messages, tools=None):
        from tailproof.ai.protocol import AssistantReply

        self.calls += 1
        if isinstance(self.replies[0], Exception):
            raise self.replies.pop(0)
        return AssistantReply(text=self.replies.pop(0), provider=self.name)


def _llm_plan_json(tool_name="investigate_token", arguments=None):
    return json.dumps({
        "plan_version": 1,
        "objective_id": "obj-1",
        "reasoning_summary": "start",
        "actions": [{
            "action_id": "m1", "tool_name": tool_name,
            "purpose": "test",
            "arguments": arguments or {"mint": MINT},
            "success_signal": "started",
            "closes_gap": "resolve_identity",
        }],
        "expected_evidence": ["investigation_id"],
        "known_gaps": [],
        "stop_conditions": [],
    })


def test_llm_planner_accepts_valid_json_plan():
    provider = _FakeProvider([_llm_plan_json()])
    planner = LLMPlanner(provider)
    plan = planner.plan(_state(), registry=_registry())
    assert plan.planner == "llm"
    assert plan.actions[0]["tool_name"] == "investigate_token"


def test_llm_planner_rejects_unknown_tool_and_falls_back():
    provider = _FakeProvider([
        _llm_plan_json("delete_everything", {}),
        _llm_plan_json("delete_everything", {}),
    ])
    planner = LLMPlanner(provider)
    plan = planner.plan(_state(), registry=_registry())
    assert plan.planner == "llm-fallback"
    assert plan.actions[0]["tool_name"] == "investigate_token"
    assert plan.planner_error is not None


def test_llm_planner_garbage_json_falls_back():
    provider = _FakeProvider(["not json at all", "still not json {"])
    planner = LLMPlanner(provider)
    plan = planner.plan(_state(), registry=_registry())
    assert plan.planner == "llm-fallback"
    assert plan.actions[0]["tool_name"] == "investigate_token"


def test_llm_planner_provider_failure_falls_back():
    provider = _FakeProvider([RuntimeError("groq down")])
    planner = LLMPlanner(provider)
    plan = planner.plan(_state(), registry=_registry())
    assert plan.planner == "llm-fallback"
    assert plan.actions[0]["tool_name"] == "investigate_token"
    assert "groq down" in (plan.planner_error or "")


# -- executor envelope (acceptance 8, 14 support) ----------------------------

def test_executor_envelope_success_and_failure():
    registry = _registry()
    ok = execute_action(registry, {
        "action_id": "a1", "tool_name": "get_evidence",
        "arguments": {"investigation_id": "nope", "ref": "x"},
    })
    # Unknown investigation -> structured failure, never evidence.
    assert ok["status"] == "failed"
    assert ok["error"]["code"] == "not_found"
    assert ok["observations"] == []
    assert ok["evidence_refs"] == []


def test_executor_never_runs_unregistered_tool():
    registry = _registry()
    with pytest.raises(KeyError):
        execute_action(registry, {
            "action_id": "a1", "tool_name": "run_shell",
            "arguments": {"cmd": "rm -rf /"},
        })


# -- evaluator (acceptance 13, 14, 16) ----------------------------------------

def _envelope(tool_name, status="succeeded", data=None, error=None):
    return {
        "action_id": "a", "tool_name": tool_name, "status": status,
        "started_at": "2026-12-05T00:00:00Z",
        "completed_at": "2026-12-05T00:00:01Z",
        "provider": "store", "usage": {"request_count": 1},
        "observations": [data] if data else [],
        "evidence_refs": [],
        "coverage": {},
        "data": data or {},
        "error": error,
    }


def _market_data(pools=None, market=None, verdict="INSUFFICIENT EVIDENCE"):
    return {
        "mint": MINT, "verdict": verdict,
        "identity": {
            "name": "Wrapped SOL", "symbol": "SOL",
            "confidence": "HIGH", "pools": pools or [],
        },
        "market": market or [],
    }


def test_evaluator_complete_when_all_criteria_satisfied():
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": [{"pool": POOL}]}))
    state.record_observation(_envelope(
        "get_evidence", data={"found": True, "matches": ["ev1.json"]}))
    evaluation = evaluate(objective, state)
    assert evaluation.decision == "complete"
    assert all(
        info["status"] == "satisfied"
        for info in evaluation.criteria.values()
    )
    # findings_explained is satisfied exactly when the other
    # criteria are (P0 evaluator fix, 8 Dec 2026) — it is no
    # longer "finishable" and exempt from the decision.
    assert evaluation.criteria["findings_explained"]["status"] == "satisfied"


def test_evaluator_risk_non_conclusion_is_open_not_satisfied():
    # A1 (P0 evaluator fix, 8 Dec 2026): get_risk_findings
    # returning a verdict with risk_conclusion "none_drawn" is
    # a non-conclusion — the risk question is unanswered.
    objective = interpret_objective(
        f"Is this token safe? Investigate {MINT}", "obj-1")
    assert "risk" in [c["id"] for c in objective.success_criteria]
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": [{"pool": POOL}]}))
    state.record_observation(_envelope(
        "get_evidence", data={"found": True, "matches": ["ev1.json"]}))
    state.record_observation(_envelope(
        "get_risk_findings",
        data={"verdict": "INSUFFICIENT EVIDENCE",
              "risk_conclusion": "none_drawn",
              "note": "No risk conclusion is drawn."}))
    evaluation = evaluate(objective, state)
    # The task ends partial, never complete, on this criterion.
    assert evaluation.decision == "partial"
    assert evaluation.criteria["risk"]["status"] == "open"
    assert evaluation.criteria["risk"]["note"] == (
        "no validated risk conclusion can be established; "
        "recorded as unknown"
    )
    # The open criterion surfaces as a gap and an unknown (A4).
    assert any(g["criterion"] == "risk" for g in evaluation.gaps)
    assert any("risk" in u.lower() and "unknown" in u.lower()
               for u in evaluation.unknowns)
    # findings_explained is open too, naming risk as its gap.
    assert evaluation.criteria["findings_explained"]["status"] == "open"
    assert "risk" in evaluation.criteria["findings_explained"]["note"]
    # The succeeded risk tool is not re-run (A6): no next tool.
    assert evaluation.next_tool is None


def test_evaluator_risk_validated_conclusion_satisfies():
    # A1 boundary: only a validated risk conclusion satisfies
    # the risk criterion. The engine draws none in this build,
    # so this exercises the rule's boundary only — it is not a
    # claim that any such conclusion exists today.
    objective = interpret_objective(
        f"Is this token safe? Investigate {MINT}", "obj-1")
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": [{"pool": POOL}]}))
    state.record_observation(_envelope(
        "get_evidence", data={"found": True, "matches": ["ev1.json"]}))
    state.record_observation(_envelope(
        "get_risk_findings",
        data={"verdict": "INSUFFICIENT EVIDENCE",
              "risk_conclusion": "low"}))
    evaluation = evaluate(objective, state)
    assert evaluation.criteria["risk"]["status"] == "satisfied"
    assert evaluation.decision == "complete"


def test_evaluator_volume_liquidity_not_assessed_is_open():
    # A2 (P0 evaluator fix, 8 Dec 2026): market + liquidity
    # returned side by side with relationship "not_assessed"
    # answers nothing about how they relate.
    objective = interpret_objective(
        f"How does the volume relate to the liquidity? "
        f"Investigate {MINT}", "obj-1")
    assert "volume_liquidity_relationship" in [
        c["id"] for c in objective.success_criteria]
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": [{"pool": POOL}]}))
    state.record_observation(_envelope(
        "get_evidence", data={"found": True, "matches": ["ev1.json"]}))
    state.record_observation(_envelope(
        "analyse_volume_liquidity_relationship",
        data={"market": [{"pool": POOL}],
              "liquidity_observations": [{"pool": POOL}],
              "relationship": "not_assessed"}))
    evaluation = evaluate(objective, state)
    assert evaluation.decision == "partial"
    rel = evaluation.criteria["volume_liquidity_relationship"]
    assert rel["status"] == "open"
    assert rel["note"] == (
        "volume and liquidity returned side by side; "
        "no relationship assessed — recorded as unknown"
    )
    assert any(g["criterion"] == "volume_liquidity_relationship"
               for g in evaluation.gaps)
    assert any("volume and liquidity" in u.lower()
               for u in evaluation.unknowns)
    assert evaluation.criteria["findings_explained"]["status"] == "open"
    assert "volume_liquidity_relationship" in \
        evaluation.criteria["findings_explained"]["note"]
    assert evaluation.next_tool is None


def test_evaluator_volume_liquidity_assessed_relationship_satisfies():
    # A2 boundary: an actually assessed relationship satisfies
    # the criterion. The engine assesses none in this build,
    # so this exercises the rule's boundary only.
    objective = interpret_objective(
        f"How does the volume relate to the liquidity? "
        f"Investigate {MINT}", "obj-1")
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": [{"pool": POOL}]}))
    state.record_observation(_envelope(
        "get_evidence", data={"found": True, "matches": ["ev1.json"]}))
    state.record_observation(_envelope(
        "analyse_volume_liquidity_relationship",
        data={"market": [{"pool": POOL}],
              "liquidity_observations": [{"pool": POOL}],
              "relationship": "assessed_high_volume_low_liquidity"}))
    evaluation = evaluate(objective, state)
    assert evaluation.criteria["volume_liquidity_relationship"]["status"] \
        == "satisfied"
    assert evaluation.decision == "complete"


def test_evaluator_findings_explained_open_while_criteria_open():
    # A3 (P0 evaluator fix, 8 Dec 2026): findings_explained
    # is satisfied only when every checkable criterion is
    # satisfied; otherwise it is open and lists the open
    # criteria as its gaps. It must never be the sole reason
    # for completion — here evidence is still missing, so the
    # task is partial, not complete.
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": [{"pool": POOL}]}))
    evaluation = evaluate(objective, state)
    assert evaluation.decision == "partial"
    findings = evaluation.criteria["findings_explained"]
    assert findings["status"] == "open"
    assert "evidence_references" in findings["note"]
    assert any(g["criterion"] == "findings_explained"
               for g in evaluation.gaps)
    assert any("evidence_references" in g["criterion"]
               for g in evaluation.gaps)


def test_evaluator_findings_explained_alone_never_completes():
    # D1 (verifier FAIL, 8 Dec 2026): a degenerate objective
    # whose only criterion is findings_explained — reachable
    # via POST /api/tasks with success_criteria=["Explain
    # findings"] — must never complete. Before this guard the
    # deferred rule marked it "satisfied" vacuously (no other
    # criteria to be unsatisfied), so the task completed with
    # zero evidence checked. Now it stays open: with no
    # observations the task fails, and even after a tool
    # success it is at most partial, never complete.
    objective = interpret_objective(
        f"Investigate {MINT}", "obj-deg",
        success_criteria=["Explain findings"])
    assert [c["id"] for c in objective.success_criteria] == ["custom_0"]

    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    evaluation = evaluate(objective, state)
    assert evaluation.criteria["custom_0"]["status"] == "open"
    assert "no other checkable criteria" in \
        evaluation.criteria["custom_0"]["note"]
    assert any(g["criterion"] == "custom_0" for g in evaluation.gaps)
    assert evaluation.decision == "failed"
    assert evaluation.decision != "complete"

    state.record_observation(_envelope(
        "investigate_token", data={"investigation_id": "inv-1"}))
    evaluation = evaluate(objective, state)
    assert evaluation.criteria["custom_0"]["status"] == "open"
    assert evaluation.decision == "partial"
    assert evaluation.decision != "complete"


def test_evaluator_succeeded_tool_is_never_re_run_for_an_open_criterion():
    # A6: an open criterion whose tool already succeeded does
    # not justify another call — the evaluator continues only
    # for a tool that has not yet succeeded.
    objective = interpret_objective(
        f"Is this token safe? Investigate {MINT}", "obj-1")
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_risk_findings",
        data={"verdict": "INSUFFICIENT EVIDENCE",
              "risk_conclusion": "none_drawn"}))
    evaluation = evaluate(objective, state)
    assert evaluation.criteria["risk"]["status"] == "open"
    assert evaluation.decision == "continue"
    assert evaluation.next_tool == "get_market_overview"
    assert evaluation.next_tool != "get_risk_findings"


def test_evaluator_partial_when_source_empty():
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data()))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": []}))
    evaluation = evaluate(objective, state, no_further_action=True)
    assert evaluation.decision == "partial"
    assert evaluation.gaps, "empty sources must surface as gaps"


def test_evaluator_failed_tool_call_is_a_gap_not_evidence():
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", status="failed",
        error={"code": "not_found", "message": "unknown investigation"}))
    evaluation = evaluate(objective, state, no_further_action=True)
    assert evaluation.criteria["market_context"]["status"] == "blocked"
    assert evaluation.decision in ("partial", "failed")
    assert any("failed" in u for u in evaluation.unknowns)


def test_evaluator_detects_pool_conflict():
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    state.record_observation(_envelope(
        "get_liquidity_observations",
        data={"liquidity_observations": [{"pool": "OtherPool1111111111111111111111111111111"}],
               "verdict": "EXACT"}))
    evaluation = evaluate(objective, state)
    assert evaluation.conflicts
    assert evaluation.conflicts[0]["kind"] == "pool_set_mismatch"


def test_evaluator_never_emits_report_level_classifications():
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    state.record_observation(_envelope(
        "get_market_overview", data=_market_data(
            pools=[{"address": POOL}], market=[{"pool": POOL}])))
    evaluation = evaluate(objective, state)
    blob = json.dumps(evaluation.to_dict())
    for label in ("VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN"):
        assert label not in blob


def test_evaluator_continue_only_when_a_tool_can_help():
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    evaluation = evaluate(objective, state)
    assert evaluation.decision == "continue"
    assert evaluation.next_tool == "get_market_overview"
    # No further action available -> terminal, not an infinite loop.
    evaluation = evaluate(objective, state, no_further_action=True)
    assert evaluation.decision in ("partial", "failed")

# -- Gap 3 meaningful replanning (9 Dec 2026): planner unit tests ------
# A step recorded in WorkingState.failed_steps is never proposed
# again; the plan routes around it and says so in its reasoning.
# Plan versions and the replan fields survive a checkpoint
# round-trip (to_dict -> WorkingState), so a resumed run keeps
# the revised plan.

def _fail_step_n_times(state, tool_name, arguments, n=3, step=3):
    """Drive one step to exhaustion through the real path:
    each call records one failed attempt; the third exhausts
    the step's attempt budget."""
    entry = None
    for _ in range(n):
        entry = state.record_failed_attempt(
            {"tool_name": tool_name, "arguments": arguments},
            {"error": {"code": "internal_error",
                       "message": "upstream read failed"}},
            step=step,
        )
    return entry


def test_planner_retries_a_failed_step_before_routing_around_it():
    # A5 (D-A5-C1): a step that failed once or twice is still
    # proposed identically — the gap is genuinely closable and
    # the failure may be transient. Only the third failure
    # exhausts the attempt budget and routes around it.
    planner = DeterministicPlanner()
    state = _state(investigation_id="inv-1",
                   investigation_status="completed")
    args = {"investigation_id": "inv-1"}
    entry = _fail_step_n_times(
        state, "get_market_overview", args, n=1)
    assert entry["attempts"] == 1
    assert entry["exhausted"] is False
    assert not state.failed("get_market_overview", args)
    assert planner.plan(state).actions[0]["tool_name"] == \
        "get_market_overview"
    entry = _fail_step_n_times(
        state, "get_market_overview", args, n=1)
    assert entry["attempts"] == 2
    assert entry["exhausted"] is False
    assert planner.plan(state).actions[0]["tool_name"] == \
        "get_market_overview"
    entry = _fail_step_n_times(
        state, "get_market_overview", args, n=1)
    assert entry["attempts"] == 3
    assert entry["exhausted"] is True
    assert state.failed("get_market_overview", args)
    plan = planner.plan(state)
    assert [a["tool_name"] for a in plan.actions] == [
        "get_liquidity_observations"]
    assert "get_market_overview" in plan.reasoning_summary
    assert "Revised plan" in plan.reasoning_summary


def test_planner_routes_around_a_failed_market_step():
    planner = DeterministicPlanner()
    state = _state(investigation_id="inv-1",
                   investigation_status="completed")
    _fail_step_n_times(
        state, "get_market_overview", {"investigation_id": "inv-1"})
    plan = planner.plan(state)
    assert [a["tool_name"] for a in plan.actions] == [
        "get_liquidity_observations"]
    assert "get_market_overview" in plan.reasoning_summary
    assert "Revised plan" in plan.reasoning_summary


def test_planner_routes_around_a_failed_evidence_ref_to_the_next():
    planner = DeterministicPlanner()
    state = _state(investigation_id="inv-1",
                   investigation_status="completed")
    state.mark_completed({
        "tool_name": "get_market_overview",
        "arguments": {"investigation_id": "inv-1"}})
    state.mark_completed({
        "tool_name": "get_liquidity_observations",
        "arguments": {"investigation_id": "inv-1"}})
    state.unretrieved_refs = ["ev1.json", "ev2.json"]
    _fail_step_n_times(
        state, "get_evidence",
        {"investigation_id": "inv-1", "ref": "ev1.json"}, step=5)
    plan = planner.plan(state)
    assert plan.actions[0]["tool_name"] == "get_evidence"
    assert plan.actions[0]["arguments"]["ref"] == "ev2.json"


def test_planner_empty_plan_names_failed_steps_as_gaps():
    planner = DeterministicPlanner()
    state = _state(investigation_id="inv-1",
                   investigation_status="completed")
    _fail_step_n_times(
        state, "get_market_overview", {"investigation_id": "inv-1"})
    _fail_step_n_times(
        state, "get_liquidity_observations",
        {"investigation_id": "inv-1"}, step=4)
    plan = planner.plan(state)
    assert plan.actions == []
    assert "failed_step:get_market_overview" in plan.known_gaps
    assert "failed_step:get_liquidity_observations" in plan.known_gaps


def test_working_state_replan_fields_survive_a_checkpoint_round_trip():
    objective = _objective()
    state = _state(objective, investigation_id="inv-1",
                   investigation_status="completed")
    _fail_step_n_times(
        state, "get_market_overview", {"investigation_id": "inv-1"})
    state.plan_version = 2
    state.replans = 1
    state.replanned_for = {"failed:get_market_overview"}
    state.replan_note = "planned step get_market_overview failed"
    state.plan_history = [{
        "version": 2, "step": 3, "trigger": "failed:get_market_overview",
        "reason": "planned step get_market_overview failed",
        "detail": {}, "revised_from": 1,
    }]
    state.record_known_conflict("pool_set_mismatch: pools differ")
    resumed = WorkingState(objective, state.to_dict())
    assert resumed.failed_steps == state.failed_steps
    assert resumed.failed_attempts == state.failed_attempts
    assert resumed.plan_version == 2
    assert resumed.replans == 1
    assert resumed.replanned_for == {"failed:get_market_overview"}
    assert resumed.replan_note == state.replan_note
    assert resumed.plan_history == state.plan_history
    assert resumed.known_conflicts == ["pool_set_mismatch: pools differ"]
    # The resumed planner still routes around the failed step.
    assert DeterministicPlanner().plan(resumed).actions[0][
        "tool_name"] == "get_liquidity_observations"


def test_plan_carries_replan_fields_and_defaults_to_none():
    plan = Plan(objective_id="obj-1")
    assert plan.replan_reason is None
    assert plan.revised_from is None
    assert plan.to_dict()["replan_reason"] is None
    assert plan.to_dict()["revised_from"] is None
    revised = Plan(
        objective_id="obj-1", plan_version=2,
        replan_reason="planned step get_market_overview failed",
        revised_from=1,
    )
    assert revised.to_dict()["plan_version"] == 2
    assert revised.to_dict()["replan_reason"] == \
        "planned step get_market_overview failed"
    assert revised.to_dict()["revised_from"] == 1
