"""A4 — LLMPlanner verification (master closure, workstream A4/A5).

Proves the Groq-backed :class:`backend.agent_planner.LLMPlanner`
can produce a valid agent plan, and that every failure mode falls
back to the deterministic planner with the failure recorded —
distinguishing ACTUAL LLMPlanner execution from
DeterministicPlanner execution by the plan's ``planner`` marker
(``"llm"`` vs ``"deterministic"`` / ``"llm-fallback"``) and, at
runtime level, by a model-chosen tool order the deterministic
planner would never produce.

Live-model leg: a real Groq call from this VM is BLOCKED by
Cloudflare Error 1010 (``browser_signature_banned``) on
``api.groq.com`` — verified 6 Dec 2026 ~15:58 WAT via the
registered ``custom.groq`` helper (HTTP 403, ray id
``a65c26683b358ffa``). The deployed app reaches Groq fine
(``/api/llm/health``: chain ``["groq"]``, ok, 6 Dec ~16:00 WAT),
but no live run has ever observed an LLMPlanner plan there
(task records are 403 by design). These tests therefore verify
the planner's full decision surface with scripted providers
returning Groq-shaped replies; the live-model observation
remains an open verification item, recorded in the workstream
report — it is NOT claimed here.

Deterministic fixtures/mocks only; zero live CoinGecko calls.
"""

import json

import pytest

from backend.agent_planner import (
    DeterministicPlanner,
    LLMPlanner,
    WorkingState,
)
from backend.agent_objective import interpret_objective
from backend.agent_runtime import AgentRuntime
from backend.agent_service import build_runtime, submit_objective
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tools import build_tools

MINT = "So11111111111111111111111111111111111111112"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"


def _full_report():
    return {
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
        "identity": {
            "name": "Wrapped SOL", "symbol": "SOL", "decimals": 9,
            "confidence": "HIGH",
            "pools": [{"address": POOL, "program": "Raydium",
                       "name": "SOL/USDC"}],
        },
        "market": [{"pool": POOL, "trade_count": 42,
                    "volume_usd": "1000", "current_price_usd": "1.5"}],
        "liquidity_observations": [{
            "pool": POOL, "boundary_liquidity_usd": "500",
            "boundary_tx_hash": TX, "classification": "EXACT",
            "evidence_refs": ["ev1.json"],
        }],
    }


class FakeStarter:
    """Investigation starter: records running investigations."""

    def __init__(self, store):
        self.store = store
        self.calls: list[str] = []

    def __call__(self, mint, pool=None):
        investigation_id = f"inv-{len(self.calls) + 1}"
        self.calls.append(mint)
        record = {
            "investigation_id": investigation_id,
            "status": "running",
            "mint": mint,
            "pool": pool,
            "created_at": "2026-12-05T00:00:00Z",
            "updated_at": "2026-12-05T00:00:00Z",
        }
        self.store.save_investigation(record)
        return record


class PollingStore:
    """Wraps a store; flips a running investigation to completed
    after N get_investigation reads of it."""

    def __init__(self, store, report, *, complete_after_reads=0,
                 evidence_entries=None):
        self._store = store
        self.report = report
        self.complete_after_reads = complete_after_reads
        self.evidence_entries = (
            [{"filename": "ev1.json", "sha256": "abc"}]
            if evidence_entries is None else evidence_entries
        )
        self.reads = 0

    def __getattr__(self, name):
        return getattr(self._store, name)

    def get_investigation(self, investigation_id):
        record = self._store.get_investigation(investigation_id)
        if record is None or record.get("status") != "running":
            return record
        self.reads += 1
        if self.reads > self.complete_after_reads:
            record["status"] = "completed"
            record["error"] = None
            record["report"] = self.report
            record["evidence_entries"] = self.evidence_entries
            self._store.save_investigation(record)
            return dict(record)
        return record


class _RecordingProvider:
    """Scripted provider: returns the queued replies in order and
    records every prompt it was given."""

    name = "fake"

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts: list[list[dict]] = []
        self.calls = 0

    def complete(self, messages, tools=None):
        from tailproof.ai.protocol import AssistantReply

        self.calls += 1
        self.prompts.append(list(messages))
        if isinstance(self.replies[0], Exception):
            raise self.replies.pop(0)
        return AssistantReply(text=self.replies.pop(0), provider=self.name)


def _plan_json(action, *, reasoning="model chose this step",
               extra_actions=None):
    return json.dumps({
        "plan_version": 1, "objective_id": "obj",
        "reasoning_summary": reasoning,
        "actions": [action] + list(extra_actions or []),
        "expected_evidence": [], "known_gaps": [],
        "stop_conditions": [],
    })


def _action(action_id, tool_name, arguments, *, closes_gap="resolve_identity"):
    return {
        "action_id": action_id, "tool_name": tool_name,
        "purpose": "scripted model step", "arguments": arguments,
        "success_signal": "done", "closes_gap": closes_gap,
    }


def _setup(*, planner=None, report=None, complete_after_reads=0):
    real_store = MemoryStore()
    store = PollingStore(
        real_store, report if report is not None else _full_report(),
        complete_after_reads=complete_after_reads,
    )
    starter = FakeStarter(real_store)
    service = TaskService(store)
    runtime = AgentRuntime(
        service, build_tools(store, starter),
        planner=planner or DeterministicPlanner(),
        sleep_fn=lambda seconds: None, poll_interval_s=0,
    )
    return service, store, starter, runtime


def _run_objective(service, runtime, request, **kwargs):
    task = submit_objective(service, request, "web:test", **kwargs)
    claimed = service.claim_next("worker-1")
    assert claimed is not None
    return task, runtime.run_task(task["task_id"], "worker-1")


def _tool_trace(service, task_id):
    return [
        (a.get("payload") or {}).get("tool")
        for a in service.list_actions(task_id)
        if a.get("kind") == "tool_call"
    ]


def _state_with_completed_investigation(request, *, risk=False):
    """WorkingState: investigation completed, market + liquidity
    read, one evidence ref unretrieved."""
    objective = interpret_objective(request, "obj-a45")
    state = WorkingState(objective)
    state.investigation_id = "inv-1"
    state.investigation_status = "completed"
    state.record_observation({
        "tool_name": "get_market_overview", "status": "succeeded",
        "data": {"identity": {"name": "Wrapped SOL", "symbol": "SOL"},
                 "market": [{"pool": POOL}]},
        "evidence_refs": [],
    })
    state.record_observation({
        "tool_name": "get_liquidity_observations", "status": "succeeded",
        "data": {"liquidity_observations": [{
            "pool": POOL, "boundary_tx_hash": TX,
            "evidence_refs": ["ev1.json"]}]},
        "evidence_refs": [TX, "ev1.json"],
    })
    state.mark_completed({
        "tool_name": "get_market_overview",
        "arguments": {"investigation_id": "inv-1"},
    })
    state.mark_completed({
        "tool_name": "get_liquidity_observations",
        "arguments": {"investigation_id": "inv-1"},
    })
    return state


# -- valid plan generation -------------------------------------------

def test_valid_model_plan_is_accepted_and_marked_llm():
    """A well-formed model plan is used as-is: planner "llm",
    no error, the model's action and reasoning preserved."""
    store = MemoryStore()
    registry = build_tools(store, FakeStarter(store))
    state = _state_with_completed_investigation(
        f"Is this token safe? Investigate {MINT}")
    provider = _RecordingProvider([_plan_json(
        _action("m1", "get_evidence",
                {"investigation_id": "inv-1", "ref": TX},
                closes_gap="evidence_references"),
        reasoning="The boundary transaction is the evidence to read next.",
    )])
    plan = LLMPlanner(provider).plan(state, registry=registry)
    assert plan.planner == "llm"
    assert plan.planner_error is None
    assert len(plan.actions) == 1
    assert plan.actions[0]["tool_name"] == "get_evidence"
    assert plan.actions[0]["arguments"] == {
        "investigation_id": "inv-1", "ref": TX}
    assert plan.reasoning_summary == (
        "The boundary transaction is the evidence to read next.")
    # The deterministic planner would NOT choose this step here:
    # for a risk objective it plans get_risk_findings before any
    # evidence retrieval. The model drove the choice.
    det = DeterministicPlanner().plan(state)
    assert det.actions[0]["tool_name"] == "get_risk_findings"
    assert provider.calls == 1


def test_valid_model_plan_uses_only_its_first_action():
    """The planner proposes at most one action: extra model
    actions are dropped, never executed."""
    store = MemoryStore()
    registry = build_tools(store, FakeStarter(store))
    objective = interpret_objective(f"Investigate {MINT}", "obj-a45")
    state = WorkingState(objective)
    provider = _RecordingProvider([_plan_json(
        _action("m1", "investigate_token", {"mint": MINT}),
        extra_actions=[_action(
            "m2", "get_market_overview", {"investigation_id": "inv-1"})],
    )])
    plan = LLMPlanner(provider).plan(state, registry=registry)
    assert plan.planner == "llm"
    assert len(plan.actions) == 1
    assert plan.actions[0]["tool_name"] == "investigate_token"


def test_model_plan_drives_tool_selection_end_to_end():
    """Runtime level: the executed tool order is the MODEL's
    order, not the deterministic planner's. For a risk objective
    the deterministic order is ... liquidity, risk, evidence;
    the scripted model orders ... liquidity, evidence, risk.
    The persisted plan is marked "llm" throughout.

    Gap 1 fast-path (9 Dec 2026): the forced steps
    (await, market, liquidity) no longer consult the model, so
    the scripted replies cover only the genuinely open
    decisions — investigate, then evidence-before-risk at the
    risk step. The model's ordering power is unchanged: at the
    risk step the deterministic plan is get_risk_findings and
    the model may still answer with get_evidence instead.
    """
    replies = [
        _plan_json(_action("m1", "investigate_token", {"mint": MINT})),
        _plan_json(_action(
            "m5", "get_evidence",
            {"investigation_id": "inv-1", "ref": TX},
            closes_gap="evidence_references")),
        _plan_json(_action(
            "m6", "get_risk_findings", {"investigation_id": "inv-1"},
            closes_gap="risk")),
    ]
    provider = _RecordingProvider(replies)
    service, store, starter, runtime = _setup(
        planner=LLMPlanner(provider))
    task, outcome = _run_objective(
        service, runtime, f"Is this token safe? Investigate {MINT}")
    # P0 evaluator fix (8 Dec 2026): the risk question has no
    # validated conclusion in this build (risk_conclusion is
    # always "none_drawn"), so the run ends partial — the
    # model's tool order is what this test proves, and it is
    # unchanged by the outcome.
    assert outcome.outcome == "partial"
    assert provider.calls == 3, (
        "one model plan per OPEN decision: investigate, "
        "evidence-before-risk, risk — the forced steps "
        "(await, market, liquidity) are fast-pathed")
    assert _tool_trace(service, task["task_id"]) == [
        "investigate_token", "await_investigation",
        "get_market_overview", "get_liquidity_observations",
        "get_evidence", "get_risk_findings",
    ]
    # Deterministic order for the same objective is risk BEFORE
    # evidence — the executed order proves the model planned it.
    det_trace = [
        "investigate_token", "await_investigation",
        "get_market_overview", "get_liquidity_observations",
        "get_risk_findings", "get_evidence",
    ]
    assert _tool_trace(service, task["task_id"]) != det_trace
    checkpoint = (service.get_task(task["task_id"]).get("checkpoint")
                  or {}).get("data") or {}
    assert checkpoint["plan"]["planner"] == "llm"
    # P0 evaluator fix (8 Dec 2026): a verdict with
    # risk_conclusion "none_drawn" leaves the risk criterion
    # open; evidence_references is still satisfied.
    assert outcome.result["criteria"]["risk"]["status"] == "open"
    assert outcome.result["criteria"]["risk"]["note"] == (
        "no validated risk conclusion can be established; "
        "recorded as unknown"
    )
    assert outcome.result["criteria"]["evidence_references"]["status"] \
        == "satisfied"


# -- invalid model output --------------------------------------------

_BAD_MODEL_OUTPUTS = [
    pytest.param(
        "not json at all",
        "model returned no JSON plan",
        id="non-json",
    ),
    pytest.param(
        json.dumps({"plan_version": 1, "reasoning_summary": "no actions"}),
        "model plan has no actions list",
        id="no-actions-list",
    ),
    pytest.param(
        json.dumps({"actions": [{"action_id": "m1", "purpose": "no tool"}]}),
        "model action is not a valid action object",
        id="action-without-tool",
    ),
    pytest.param(
        _plan_json(_action("m1", "delete_everything", {})),
        "model plan failed validation",
        id="unregistered-tool",
    ),
    pytest.param(
        _plan_json(_action(
            "m1", "investigate_token", {"mint": "not-a-mint"})),
        "model plan failed validation",
        id="invalid-mint",
    ),
    pytest.param(
        _plan_json(_action(
            "m1", "get_market_overview", {"investigation_id": 123})),
        "model plan failed validation",
        id="wrong-argument-type",
    ),
]


@pytest.mark.parametrize("reply,error_fragment", _BAD_MODEL_OUTPUTS)
def test_invalid_model_output_falls_back_with_error_recorded(
        reply, error_fragment):
    """Every invalid-output shape falls back to the deterministic
    plan, with the cause recorded on the plan — never executed,
    never silent."""
    store = MemoryStore()
    registry = build_tools(store, FakeStarter(store))
    objective = interpret_objective(f"Investigate {MINT}", "obj-a45")
    state = WorkingState(objective)
    provider = _RecordingProvider([reply, reply])
    plan = LLMPlanner(provider).plan(state, registry=registry)
    assert plan.planner == "llm-fallback"
    assert plan.planner_error is not None
    assert error_fragment in plan.planner_error
    # The fallback is the deterministic plan for this state.
    assert plan.actions[0]["tool_name"] == "investigate_token"
    assert plan.actions[0]["arguments"] == {"mint": MINT}
    assert provider.calls == 2, "both model attempts are spent"


def test_unregistered_tool_plan_never_executes():
    """Runtime level: a model plan naming an unregistered tool
    is rejected by validation, falls back, and the run still
    completes with only registered tools."""
    # Round 1 spends both model attempts on the poisoned plan and
    # falls back to investigate_token; the remaining scripted
    # replies are never consumed — the forced steps (await,
    # market, liquidity, evidence) are fast-pathed, so the model
    # is not consulted for them (Gap 1, 9 Dec 2026).
    provider = _RecordingProvider([
        _plan_json(_action("m1", "delete_everything", {})),
        _plan_json(_action("m1", "delete_everything", {})),
        _plan_json(_action(
            "m2", "await_investigation", {"investigation_id": "inv-1"})),
        _plan_json(_action(
            "m3", "get_market_overview", {"investigation_id": "inv-1"})),
        _plan_json(_action(
            "m4", "get_liquidity_observations",
            {"investigation_id": "inv-1"})),
        _plan_json(_action(
            "m5", "get_evidence",
            {"investigation_id": "inv-1", "ref": TX})),
    ])
    service, store, starter, runtime = _setup(
        planner=LLMPlanner(provider))
    task, outcome = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome.outcome == "completed"
    assert "delete_everything" not in _tool_trace(service, task["task_id"])
    checkpoint = (service.get_task(task["task_id"]).get("checkpoint")
                  or {}).get("data") or {}
    # The last plan executed was a forced read, so the persisted
    # plan is honestly labelled with the fast-path, not "llm".
    assert checkpoint["plan"]["planner"] == "deterministic-fast-path"


# -- missing information ----------------------------------------------

def test_empty_model_actions_is_an_honest_no_action_plan():
    """A model that returns a valid plan with no actions is
    believed: planner "llm", no error, no invented action."""
    store = MemoryStore()
    registry = build_tools(store, FakeStarter(store))
    state = _state_with_completed_investigation(f"Investigate {MINT}")
    # Drain the evidence refs the liquidity read discovered, so
    # the deterministic planner has no forced read left: only
    # then is the model consulted at all (Gap 1 fast-path,
    # 9 Dec 2026 — a pending get_evidence would be fast-pathed,
    # never shown to the model).
    for ref in ("ev1.json", TX):
        state.record_observation({
            "tool_name": "get_evidence", "status": "succeeded",
            "data": {"ref": ref}, "evidence_refs": [],
        })
        state.mark_completed({
            "tool_name": "get_evidence",
            "arguments": {"investigation_id": "inv-1", "ref": ref},
        })
    provider = _RecordingProvider([json.dumps({
        "plan_version": 1, "objective_id": "obj",
        "reasoning_summary": "No further tool can help.",
        "actions": [], "expected_evidence": [],
        "known_gaps": ["evidence_references"], "stop_conditions": [],
    })])
    plan = LLMPlanner(provider).plan(state, registry=registry)
    assert plan.planner == "llm"
    assert plan.planner_error is None
    assert plan.actions == []
    assert plan.known_gaps == ["evidence_references"]


def test_empty_model_actions_ends_the_run_as_partial_with_gaps():
    """Runtime level: when the model says no further tool can
    help while a criterion is still open, the run ends PARTIAL
    with the gap stated — it neither completes falsely nor loops.

    Gap 1 fast-path (9 Dec 2026): the model is consulted at the
    first genuinely open decision, which for a risk objective
    is the risk read — the forced steps before it (await,
    market, liquidity) are fast-pathed, so the scripted replies
    cover investigate and then the empty plan, not one reply
    per executed action."""
    replies = [
        _plan_json(_action("m1", "investigate_token", {"mint": MINT})),
        json.dumps({
            "plan_version": 1, "objective_id": "obj",
            "reasoning_summary": "No further tool can help.",
            "actions": [], "expected_evidence": [],
            "known_gaps": ["evidence_references"],
            "stop_conditions": [],
        }),
    ]
    provider = _RecordingProvider(replies)
    service, store, starter, runtime = _setup(
        planner=LLMPlanner(provider))
    task, outcome = _run_objective(
        service, runtime, f"Is this token safe? Investigate {MINT}")
    assert outcome.outcome == "partial"
    assert outcome.terminal_state == "partial"
    assert _tool_trace(service, task["task_id"]) == [
        "investigate_token", "await_investigation",
        "get_market_overview", "get_liquidity_observations",
    ]
    assert outcome.result["criteria"]["evidence_references"]["status"] \
        == "open"
    assert outcome.result["criteria"]["risk"]["status"] == "open"
    assert outcome.result["gaps"], "the open gap must be stated"
    assert provider.calls == 2


# -- planning failure ---------------------------------------------------

def test_provider_failure_falls_back_once_and_records_the_cause():
    """A provider exception is not retried as a model call: the
    planner falls back immediately, records the cause, and the
    fallback plan is deterministic."""
    store = MemoryStore()
    registry = build_tools(store, FakeStarter(store))
    objective = interpret_objective(f"Investigate {MINT}", "obj-a45")
    state = WorkingState(objective)
    provider = _RecordingProvider([RuntimeError("groq down")])
    plan = LLMPlanner(provider).plan(state, registry=registry)
    assert plan.planner == "llm-fallback"
    assert plan.planner_error is not None
    assert "provider error" in plan.planner_error
    assert "groq down" in plan.planner_error
    assert plan.actions[0]["tool_name"] == "investigate_token"
    assert provider.calls == 1, "provider failure is not retried"


def test_provider_failure_run_still_completes_on_the_fallback():
    """Runtime level: a dead provider on every planning round
    still completes via the deterministic fallback, and the
    persisted plans say so.

    Gap 1 fast-path (9 Dec 2026): only the genuinely open
    decision (investigate) consults the provider and falls back
    after one failed call; the forced steps never call the
    provider at all, so the run costs 1 failed provider call,
    not 5 — and the final persisted plan is honestly labelled
    with the fast-path, not "llm-fallback". (The fallback
    itself, with its recorded cause, is proven at planner level
    by test_provider_failure_falls_back_once_and_records_the_cause.)
    """
    provider = _RecordingProvider([RuntimeError("groq down")] * 10)
    service, store, starter, runtime = _setup(
        planner=LLMPlanner(provider))
    task, outcome = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome.outcome == "completed"
    assert outcome.tool_calls == 4  # Gap 1 budget fix: priced only;
    # the await poll is unpriced (await_tool_calls == 1).
    assert provider.calls == 1
    checkpoint = (service.get_task(task["task_id"]).get("checkpoint")
                  or {}).get("data") or {}
    assert checkpoint["plan"]["planner"] == "deterministic-fast-path"


# -- provider-chain wiring (no network: construction only) -------------

def test_build_runtime_resolves_llm_planner_when_groq_configured(
        monkeypatch):
    """Wiring the deployed app relies on: a configured Groq key
    resolves the runtime to LLMPlanner; no key resolves to the
    deterministic planner. Construction only — no network call."""
    from tailproof.ai.providers import get_provider

    monkeypatch.setenv("GROQ_API_KEY", "dummy-key-for-resolution-only")
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert get_provider().name == "groq"
    service = TaskService(MemoryStore())
    runtime = build_runtime(service, MemoryStore(), FakeStarter(MemoryStore()))
    assert isinstance(runtime.planner, LLMPlanner)


def test_build_runtime_resolves_deterministic_planner_without_a_key(
        monkeypatch):
    from tailproof.ai.providers import get_provider

    for var in ("GROQ_API_KEY", "LLM_API_KEY", "LLM_PROVIDER",
                "LLM_MODEL", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert get_provider().name == "deterministic-fallback"
    service = TaskService(MemoryStore())
    runtime = build_runtime(service, MemoryStore(), FakeStarter(MemoryStore()))
    assert isinstance(runtime.planner, DeterministicPlanner)


def test_gemini_is_hard_excluded_from_the_provider_chain(monkeypatch):
    """Founder decision (6 Dec 2026): Gemini never resolves to a
    provider, so the runtime stays deterministic."""
    from tailproof.ai.providers import get_provider

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key-for-resolution-only")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert get_provider().name == "deterministic-fallback"
    service = TaskService(MemoryStore())
    runtime = build_runtime(service, MemoryStore(), FakeStarter(MemoryStore()))
    assert isinstance(runtime.planner, DeterministicPlanner)
