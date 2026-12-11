"""WS2 — iterative autonomous runtime (agent spec §4.3, §16 WS2).

The runtime owns the task lifecycle on top of the WS1 task
foundation (``backend.task_service``): it claims a task, then
loops UNDERSTAND → PLAN → VALIDATE → ACT → OBSERVE → EVALUATE
→ REPLAN → REPORT / WAIT / STOP until a defensible stop
condition is reached.

- The deterministic engine remains the analytical authority;
  the runtime only orchestrates registered tools and evaluates
  persisted observations.
- The old fixed two-round tool loop does not exist here: the
  loop continues while the evaluator finds justified work and
  budget remains, and stops the moment criteria are met — it
  never calls tools merely to consume remaining budget.
- A task is never marked complete merely because the model
  generated a response: completion is the evaluator's decision
  from persisted observations, and the result summary is
  composed deterministically from those observations.
- Tool errors are never evidence: a failed envelope satisfies
  no criterion and becomes a gap.
- Work survives worker restart: every step checkpoints into
  the WS1 task record, completed actions are never re-executed
  on resume, and an unexpected worker failure re-raises after
  checkpointing so WS1 recovery can reclaim and resume the task.

The existing ``POST /api/assistant`` single-turn Q&A path is
NOT rewired here: routing it through task creation changes its
session/transcript contract and is a WS6 interface change. The
seam is this module plus :mod:`backend.agent_service` (see
``docs/WS2_AUTONOMOUS_RUNTIME_2026-12-05.md``).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

from backend.agent_budgets import BudgetTracker, resolve_budgets
from backend.agent_classification import classify_report
from backend.agent_evaluator import detect_conflicts, evaluate
from backend.agent_executor import TRANSIENT_ERROR_CODES, execute_action
from backend.agent_memory import AgentMemory, load_task_memory
from backend.agent_objective import (
    StructuredObjective,
    interpret_objective,
)
from backend.agent_planner import (
    DeterministicPlanner,
    Plan,
    WorkingState,
)
from backend.agent_policy import PolicyRejection, PolicyValidator
from backend.task_service import LeaseLostError

ATTRIBUTION = "Powered by CoinGecko (https://www.coingecko.com)"

logger = logging.getLogger("tailproof.backend")

_MAX_PLANNER_REJECTIONS = 2

# Gap 3 meaningful replanning (9 Dec 2026): at most this many
# recorded replan decisions (plan versions) per run, counting
# plan-rejection replans and failure/contradiction replans
# together. The cap bounds recorded revisions; execution is
# additionally bounded by the priced budgets and the finite
# step sequence, so a run past the cap still terminates — the
# failure is recorded in failed_steps and the cap itself is
# noted once in plan_history, never silent.
_MAX_REPLANS = 3

# Steps whose failure is a plan failure (trigger T1). A failed
# investigation / await is NOT here: the planner's bounded
# investigate retry (3 attempts) already owns that failure,
# and re-executing the same step there is the plan, not a plan
# failure — it records no replan decision.
_REPLAN_FAILURE_TOOLS = frozenset({
    "get_market_overview",
    "get_liquidity_observations",
    "get_evidence",
    "get_risk_findings",
    "analyse_volume_liquidity_relationship",
})


@dataclass
class RunOutcome:
    """What one runtime run did (returned, never raised, except
    for lease loss before the run starts and worker crashes)."""

    task_id: str
    terminal_state: str | None
    outcome: str  # completed | partial | needs_input | failed | lease_lost | already_terminal
    result: dict | None = None
    error: dict | None = None
    tool_calls: int = 0
    actions: int = 0
    # Await polls, counted separately from priced work (Gap 1
    # budget fix, 9 Dec 2026): ``tool_calls`` / ``actions`` are
    # the priced counts that gate termination; these are the
    # unpriced await polls the run also made.
    await_tool_calls: int = 0
    await_actions: int = 0


def link_investigation_to_task(store, investigation_id: str,
                               task_id: str,
                               objective_request: str | None) -> bool:
    """F4 (readability programme, Phase 2): link a task-started
    investigation back to its agent task and persist the
    objective on the investigation record, so a stored report
    page can link to the agent task that produced it and show
    what the agent understood.

    No migration: investigation records are a JSONB ``data``
    dict (``backend/store.py``), so ``task_id`` / ``objective``
    are plain new keys on the record. Only the verbatim
    objective request is stored (``StructuredObjective.request``)
    — never a paraphrase, never an invented objective; a blank
    request stores no objective. First writer wins: a record
    that already carries a task id is left untouched, so a
    resumed run can never re-attribute an investigation to a
    different task. Best-effort: returns False (and logs) when
    the record is missing or the save fails — a linking failure
    never fails the task.
    """
    try:
        record = store.get_investigation(investigation_id)
    except Exception as exc:  # noqa: BLE001 - linking is advisory
        logger.warning(json.dumps({
            "event": "investigation_link_read_failed",
            "investigation_id": investigation_id,
            "task_id": task_id,
            "error": str(exc) or exc.__class__.__name__,
        }))
        return False
    if not isinstance(record, dict):
        return False
    if record.get("task_id"):
        return False
    record["task_id"] = task_id
    if isinstance(objective_request, str) and objective_request.strip():
        record["objective"] = objective_request
    try:
        store.save_investigation(record)
    except Exception as exc:  # noqa: BLE001 - linking is advisory
        logger.warning(json.dumps({
            "event": "investigation_link_save_failed",
            "investigation_id": investigation_id,
            "task_id": task_id,
            "error": str(exc) or exc.__class__.__name__,
        }))
        return False
    return True


class AgentRuntime:
    """Iterative agent loop over a :class:`TaskService`.

    ``tools`` is the registered-tool registry
    (:func:`backend.tools.build_tools`). ``planner`` defaults to
    the deterministic planner; pass an :class:`LLMPlanner` (via
    :func:`backend.agent_service.build_runtime`) for model-backed
    planning with deterministic fallback. ``clock`` is an
    injectable monotonic-seconds source; ``sleep_fn`` is called
    between await polls (tests inject a no-op).
    """

    def __init__(self, service, tools, *, planner=None, clock=None,
                 sleep_fn=None, poll_interval_s: float = 2.0) -> None:
        self.service = service
        self.tools = dict(tools)
        self.planner = planner or DeterministicPlanner()
        self._clock = clock or time.monotonic
        self._sleep = sleep_fn or time.sleep
        self.poll_interval_s = poll_interval_s

    # -- entry points -----------------------------------------------------

    def run_next(self, worker_id: str) -> RunOutcome | None:
        """Claim the next due task and run it. None when idle."""
        claimed = self.service.claim_next(worker_id)
        if claimed is None:
            return None
        task, _delivery = claimed
        return self.run_task(task["task_id"], worker_id)

    def run_task(self, task_id: str, worker_id: str) -> RunOutcome:
        task = self.service.get_task(task_id)
        if task["state"] in ("completed", "partial", "failed", "cancelled"):
            return RunOutcome(
                task_id=task_id,
                terminal_state=task["state"],
                outcome="already_terminal",
                result=task.get("result"),
            )
        # The caller must hold the lease (claim_next, or a resumed
        # claim after recovery). A missing lease is a caller error
        # and raises here, before any work happens.
        self.service.heartbeat(task_id, worker_id)
        budgets = resolve_budgets(task.get("budgets"), task.get("constraints"))
        tracker = BudgetTracker(budgets, clock=self._clock)
        state, objective = self._load_working_state(task)
        # WS3 memory (§8.2): load the token profile + prior
        # investigations for this mint/owner into the working
        # state. A read view only — it informs planning and
        # evaluation and is re-loaded on resume, never
        # checkpointed and never an override of engine findings.
        # A memory-load failure never fails the task: the run
        # proceeds without prior context and the error is
        # recorded on the result.
        state.memory_load_error = None
        if objective.mint:
            try:
                state.memory_context = load_task_memory(
                    self.service.store, task.get("owner") or "",
                    objective.mint,
                )
            except Exception as exc:  # noqa: BLE001 - memory is advisory
                state.memory_context = None
                state.memory_load_error = str(exc)
        if objective.unsupported_reason:
            return self._finish_failed(
                task_id, worker_id, state, objective, tracker,
                "unsupported_objective", objective.unsupported_reason,
            )
        if objective.needs_input_reason or objective.mint is None:
            return self._finish_needs_input(
                task_id, worker_id, state, objective, tracker,
                objective.needs_input_reason
                or "No token mint was supplied.",
            )
        validator = PolicyValidator(self.tools, budgets=tracker)
        rejections = 0
        decisions = 0
        step = len(state.observations)
        try:
            while True:
                try:
                    self.service.heartbeat(task_id, worker_id)
                except LeaseLostError:
                    return RunOutcome(
                        task_id=task_id,
                        terminal_state=self.service.get_task(task_id)["state"],
                        outcome="lease_lost",
                        tool_calls=tracker.tool_calls,
                        actions=tracker.actions,
                        await_tool_calls=tracker.await_tool_calls,
                        await_actions=tracker.await_actions,
                    )
                if not tracker.can_call_tool():
                    evaluation = evaluate(
                        objective, state, budgets_exhausted=True,
                        budget_reason="execution budget exhausted",
                    )
                    decisions += 1
                    self._record_decision(
                        task_id, worker_id,
                        f"step-{step}-decision-{decisions}", step,
                        decision=evaluation.decision,
                        reason=evaluation.reason,
                        next_tool=evaluation.next_tool,
                        next_arguments=evaluation.next_arguments,
                    )
                    return self._finish_evaluation(
                        task_id, worker_id, state, objective, tracker,
                        evaluation,
                    )
                current = self.service.get_task(task_id)["state"]
                if current == "evaluating":
                    evaluation = evaluate(objective, state)
                    decisions += 1
                    self._record_decision(
                        task_id, worker_id,
                        f"step-{step}-decision-{decisions}", step,
                        decision=evaluation.decision,
                        reason=evaluation.reason,
                        next_tool=evaluation.next_tool,
                        next_arguments=evaluation.next_arguments,
                    )
                    if evaluation.decision != "continue":
                        return self._finish_evaluation(
                            task_id, worker_id, state, objective, tracker,
                            evaluation,
                        )
                plan = self._plan(state, validator)
                if plan is None:
                    # Planner produced nothing usable.
                    evaluation = evaluate(
                        objective, state, no_further_action=True,
                    )
                    decisions += 1
                    self._record_decision(
                        task_id, worker_id,
                        f"step-{step}-decision-{decisions}", step,
                        decision=evaluation.decision,
                        reason=evaluation.reason,
                        next_tool=evaluation.next_tool,
                        next_arguments=evaluation.next_arguments,
                    )
                    return self._finish_evaluation(
                        task_id, worker_id, state, objective, tracker,
                        evaluation,
                    )
                try:
                    action = validator.validate_action(plan.actions[0])
                except PolicyRejection as exc:
                    rejections += 1
                    self._record_rejection(
                        task_id, worker_id, plan, exc, step
                    )
                    # G3: the plan was rejected, so the loop replans
                    # — record that as an explicit REPLAN decision
                    # (reason + next action), not a silent retry.
                    # Gap 3 (9 Dec 2026): a rejection is also a plan
                    # revision — it bumps the plan version and
                    # enters plan_history, like every other replan.
                    decisions += 1
                    self._record_replan(
                        task_id, worker_id, state, step,
                        f"step-{step}-decision-{decisions}",
                        trigger="plan_rejected",
                        reason=f"plan rejected: {exc.reason}",
                        detail={"code": exc.code},
                        dedupe=False,
                    )
                    if rejections >= _MAX_PLANNER_REJECTIONS:
                        return self._finish_failed(
                            task_id, worker_id, state, objective, tracker,
                            "invalid_plan",
                            f"planner produced invalid actions: {exc}",
                        )
                    # Replan once (the LLM planner falls back to
                    # deterministic on its next call); an invalid
                    # plan is never executed.
                    continue
                # One execution, one action id: the planner may
                # propose the same logical action repeatedly (await
                # polls), and WS1 action records are idempotent on
                # (task, action_id) — a reused id would collapse
                # distinct executions into one record and hide the
                # poll trace.
                action = dict(action)
                action["action_id"] = (
                    f"{action['action_id']}#r{step + 1}"
                )
                step += 1
                self._move_to_executing(task_id, worker_id)
                self._checkpoint(
                    task_id, worker_id, f"step-{step}-intent", step,
                    state, objective,
                    extra={
                        "intended_action": action,
                        # G3: the plan itself (reasoning, gaps,
                        # stop conditions) rides on the durable
                        # record, so the persisted intent is the
                        # full plan, not just its first action.
                        "plan": plan.to_dict(),
                    },
                )
                envelope = self._execute_with_retries(
                    task_id, worker_id, action, tracker, step,
                )
                state.record_observation(envelope)
                # F4 (readability programme, Phase 2): the moment
                # this task's investigation reaches a terminal
                # state, link it back to the task and persist the
                # objective on the investigation record. The stamp
                # is best-effort (link_investigation_to_task never
                # raises) and idempotent — a resumed run
                # re-stamping the same task is a no-op. It is
                # deliberately NOT stamped when investigate_token
                # first returns: the record is still running then,
                # and a stamp read at that point would consume a
                # store read mid-poll (the await phase counts
                # reads). _finish_evaluation / _finish_failed
                # repeat the call as a backstop for runs that end
                # while the investigation is still running, or
                # resume from a pre-F4 checkpoint.
                if (
                    action.get("tool_name") == "await_investigation"
                    and (envelope.get("data") or {}).get("status")
                    in ("completed", "failed")
                    and state.investigation_id
                ):
                    link_investigation_to_task(
                        self.service.store,
                        state.investigation_id,
                        task_id,
                        objective.request,
                    )
                # A5 (master closure, 6 Dec 2026): only a SUCCEEDED
                # action is completed. A failed envelope used to be
                # marked completed too, so the deterministic planner
                # (which skips ``already_done`` pairs) never
                # re-planned it — the evaluator would decide
                # "continue" for the still-open criterion while the
                # planner returned no further action, and the run
                # ended PARTIAL on a genuinely closable gap (a
                # failed get_evidence for the run-3 ABR record's
                # only evidence ref). Failed attempts stay
                # re-plannable; each re-attempt still consumes tool
                # budget, so a deterministically failing tool ends
                # the run via budget exhaustion, never a loop.
                if envelope.get("status") == "succeeded":
                    state.mark_completed(action)
                # Gap 1 budget fix (9 Dec 2026): await polls are
                # pacing, not priced work — count them separately
                # so a long engine run cannot exhaust the priced
                # action budget before the investigation finishes.
                # The await phase is bounded by max_seconds (wall
                # clock) instead; see BudgetTracker.can_await.
                if action["tool_name"] == "await_investigation":
                    tracker.record_await_action()
                else:
                    tracker.record_action()
                # Gap 3 meaningful replanning (9 Dec 2026): a
                # failed planned step, or new evidence
                # contradicting the plan's assumption, revises
                # the plan — recorded as an explicit REPLAN
                # decision with a new plan version, never a
                # silent retry of the same step. Runs before the
                # checkpoint so the revised state (failed step,
                # plan version, history) is durable with it.
                self._check_replan_triggers(
                    task_id, worker_id, state, action, envelope, step,
                )
                self._checkpoint(
                    task_id, worker_id, f"step-{step}", step,
                    state, objective,
                    # G3: the checkpoint is a single slot, overwritten
                    # by each step — the plan rides here too, so the
                    # durable record keeps the most recent plan
                    # (the intent checkpoint alone would be
                    # overwritten by this one immediately after).
                    extra={"plan": plan.to_dict()},
                )
                current = self.service.get_task(task_id)["state"]
                if (
                    action["tool_name"] == "investigate_token"
                    and envelope.get("status") == "succeeded"
                    and (envelope.get("data") or {}).get("status") == "running"
                ):
                    self.service.transition(task_id, "awaiting_tool")
                    self._sleep(self.poll_interval_s)
                elif (
                    action["tool_name"] == "await_investigation"
                    and envelope.get("status") == "succeeded"
                    and (envelope.get("data") or {}).get("status") == "running"
                ):
                    # The investigation is still running: pace the
                    # next poll by the poll interval, so the loop
                    # does not hammer the store. (Gap 1 budget fix:
                    # awaits no longer consume the priced tool-call
                    # budget, so the pacing is about read rate, not
                    # budget — the await phase is bounded by
                    # max_seconds wall clock instead.)
                    self._sleep(self.poll_interval_s)
                    if current == "awaiting_tool":
                        self.service.transition(task_id, "evaluating")
                elif current == "awaiting_tool":
                    self.service.transition(task_id, "evaluating")
                elif current == "executing":
                    self.service.transition(task_id, "evaluating")
        except LeaseLostError:
            raise
        except Exception:
            # Worker crash / store failure: checkpoint what we
            # have, then re-raise. The task stays non-terminal so
            # WS1 recovery reclaims the lease and resumes it from
            # the checkpoint instead of losing the work.
            try:
                self._checkpoint(
                    task_id, worker_id, f"step-{step}-crash", step,
                    state, objective,
                )
            except Exception:  # noqa: BLE001 - crash path must not mask
                pass
            raise

    # -- planning -----------------------------------------------------------

    def _plan(self, state: WorkingState, validator) -> Plan | None:
        """Ask the planner for the next plan (one action).

        A planner that raises is a worker failure, not an empty
        plan: the exception propagates to the run loop, which
        checkpoints and re-raises so WS1 recovery can resume the
        task. (The LLM planner never raises for provider errors —
        it falls back to deterministic planning internally.)

        Gap 3 (9 Dec 2026): the returned plan is stamped with
        the run's current plan version. The first plan of a new
        version carries the replan reason, what it supersedes,
        and the reason in its known_gaps — so the revised plan
        is visible as a new version in the task record, not just
        as another single-action plan.
        """
        planner = self.planner
        try:
            plan = planner.plan(
                state, budgets=validator.budgets,
                registry=self.tools,
            )
        except TypeError:
            plan = planner.plan(state, budgets=validator.budgets)
        if not isinstance(plan, Plan) or not plan.actions:
            return None
        plan.plan_version = state.plan_version
        if state.replan_note is not None:
            plan.replan_reason = state.replan_note
            plan.revised_from = state.plan_version - 1 or None
            if state.replan_note not in plan.known_gaps:
                plan.known_gaps = list(plan.known_gaps) + [
                    state.replan_note
                ]
            state.replan_note = None
        return plan

    # -- replanning (Gap 3, 9 Dec 2026) -------------------------------------

    def _record_replan(self, task_id, worker_id, state, step,
                       action_id, *, trigger, reason, detail=None,
                       dedupe=True) -> bool:
        """Record one replan: new plan version + decision record.

        ``state.plan_version`` is the version of the *next* plan
        the runtime will produce: it starts at 1 (the first plan
        is v1), and a replan bumps it before the revised plan is
        planned, so the next ``_plan()`` stamps the new version.
        The checkpoint written after the failed action therefore
        still carries the just-executed plan at its old version
        alongside the bumped ``plan_version`` — that is the
        convention, not a mismatch: the executed plan executed
        under the old version; the revision applies from the
        next plan on.

        The trigger key (``failed:<tool>``,
        ``conflict:<kind>``, or a caller-supplied key) fires at
        most once per run — a repeat of the same failure does
        not create another plan version; the failure is already
        recorded and the planner already routes around it.
        ``dedupe=False`` is for plan rejections, where each
        rejection is a distinct invalid plan (bounded separately
        by ``_MAX_PLANNER_REJECTIONS``).

        Returns True when a new plan version was created. False
        when the replan cap (``_MAX_REPLANS``) was reached: no
        new version is created, but the cap is noted once in
        ``plan_history`` so the blocked revision is visible,
        never silent — and the failure itself stays recorded in
        ``failed_steps`` / the observations / the terminal gaps.
        """
        key = trigger if dedupe else None
        if key is not None and key in state.replanned_for:
            return False
        if state.replans >= _MAX_REPLANS:
            if not state.cap_noted:
                state.cap_noted = True
                state.plan_history.append({
                    "version": state.plan_version,
                    "step": step,
                    "trigger": "replan_cap_reached",
                    "reason": (
                        f"replan cap ({_MAX_REPLANS}) reached; "
                        f"trigger {trigger!r} did not create a new "
                        "plan version — the failure is still "
                        "recorded and the planner routes around it"
                    ),
                    "detail": detail or {},
                    "revised_from": None,
                })
            return False
        revised_from = state.plan_version
        state.replans += 1
        state.plan_version += 1
        if dedupe:
            state.replanned_for.add(key)
        state.replan_note = reason
        state.plan_history.append({
            "version": state.plan_version,
            "step": step,
            "trigger": trigger,
            "reason": reason,
            "detail": detail or {},
            "revised_from": revised_from,
        })
        self._record_decision(
            task_id, worker_id, action_id, step,
            decision="replan",
            reason=reason,
            next_tool=None,
            next_arguments=None,
            extra={
                "plan_version": state.plan_version,
                "revised_from": revised_from,
                "trigger": trigger,
                "detail": detail or {},
            },
        )
        return True

    def _check_replan_triggers(self, task_id, worker_id, state,
                               action, envelope, step) -> None:
        """Check a just-executed action for replan triggers.

        Runs after the observation is recorded and before the
        checkpoint, so the revised state is durable with it.
        Two triggers (DESIGN.md §3):

        - T1 — a planned read step failed definitively: its
          attempt budget (3 executions — initial + 2 retries,
          mirroring the default max_retries_per_action) is
          exhausted. Before that the step is re-planned
          identically (the A5 continuation rule, D-A5-C1: a
          failed follow-up is retried on the same ref, not
          abandoned while its gap is genuinely closable).
          Investigate / await failures are excluded: the
          planner's bounded investigate retry owns those, and
          re-executing the same step there is the plan, not a
          plan failure.
        - T2 — new evidence contradicts the plan's assumption:
          a conflict the evaluator's detection finds now that
          was not present before this action.

        A trigger fires only while the run continues — this
        check runs mid-loop, after execution; the loop evaluates
        before the next plan, and a terminal evaluation ends
        the run with no further replan. Best-effort: a store
        failure recording the decision must never fail the run
        (the failure itself is already in the observations).
        """
        tool_name = action["tool_name"]
        if (
            envelope.get("status") == "failed"
            and tool_name in _REPLAN_FAILURE_TOOLS
        ):
            # Retry-then-replan (A5 / D-A5-C1 preserved): a
            # failed step is re-planned identically while its
            # attempt budget remains — a genuinely closable gap
            # is not abandoned after one failure. Only when the
            # budget is exhausted is the step recorded as failed
            # (the planner routes around it) and the plan
            # revised, with the replan decision recorded.
            entry = state.record_failed_attempt(action, envelope, step)
            if not entry["exhausted"]:
                return
            error = (envelope.get("error") or {})
            self._record_replan(
                task_id, worker_id, state, step,
                f"step-{step}-replan-failed-{tool_name}",
                trigger=f"failed:{tool_name}",
                reason=(
                    f"planned step {tool_name} failed "
                    f"{entry['attempts']} times "
                    f"(last: {error.get('code', 'internal_error')}: "
                    f"{error.get('message', '')}); retry budget "
                    "exhausted; revised plan removes it and "
                    "proceeds with the next step that can still "
                    "add evidence"
                ),
                detail={
                    "tool": tool_name,
                    "arguments": action["arguments"],
                    "error_code": error.get("code"),
                    "attempts": entry["attempts"],
                    "failed_step_key": (
                        f"{tool_name}:"
                        f"{json.dumps(action['arguments'], sort_keys=True)}"
                    ),
                },
            )
        # T2 runs on every action (success or failure): a
        # conflict can only appear once both sides of it have
        # been observed, which is after a successful read.
        try:
            conflicts = detect_conflicts(state.observations)
        except Exception:  # noqa: BLE001 - a detection failure
            # must never fail the run; the conflict, if any,
            # is still visible in the next evaluation.
            conflicts = []
        for conflict in conflicts:
            signature = (
                f"{conflict.get('kind')}: {conflict.get('detail')}"
            )
            if signature in state.known_conflicts:
                continue
            state.record_known_conflict(signature)
            self._record_replan(
                task_id, worker_id, state, step,
                f"step-{step}-replan-conflict-{conflict.get('kind')}",
                trigger=f"conflict:{conflict.get('kind')}",
                reason=(
                    "evidence contradicts the plan's assumption: "
                    f"{conflict.get('detail')} Revised plan "
                    "continues with the contradiction recorded, "
                    "not silently reconciled."
                ),
                detail={"kind": conflict.get("kind")},
            )

    # -- execution ----------------------------------------------------------

    def _execute_with_retries(self, task_id, worker_id, action, tracker,
                              step) -> dict:
        """Execute once; bounded retry for transient failures only.

        Await polls are recorded on the tracker's unpriced await
        counters (Gap 1 budget fix): a retry of a failed await is
        bounded by the wall-clock await bound, not the priced
        budget.
        """
        is_await = action["tool_name"] == "await_investigation"
        if is_await:
            tracker.record_await_tool_call()
        else:
            tracker.record_tool_call()
        envelope = execute_action(self.tools, action)
        self.service.record_action(
            task_id, worker_id, action["action_id"], "tool_call",
            "completed" if envelope["status"] == "succeeded" else "failed",
            payload={"tool": action["tool_name"],
                     "arguments": action["arguments"]},
            result=envelope,
            error=envelope.get("error"),
        )
        attempt = 0
        while (
            envelope.get("status") == "failed"
            and (envelope.get("error") or {}).get("code")
            in TRANSIENT_ERROR_CODES
            and (
                tracker.can_retry_await(action["action_id"])
                if is_await
                else tracker.can_retry(action["action_id"])
            )
        ):
            attempt += 1
            tracker.record_retry(action["action_id"])
            if is_await:
                tracker.record_await_tool_call()
            else:
                tracker.record_tool_call()
            retry_action = dict(action)
            retry_action["action_id"] = (
                f"{action['action_id']}:retry-{attempt}"
            )
            envelope = execute_action(self.tools, retry_action)
            self.service.record_action(
                task_id, worker_id, retry_action["action_id"], "tool_call",
                "completed"
                if envelope["status"] == "succeeded" else "failed",
                payload={"tool": retry_action["tool_name"],
                         "arguments": retry_action["arguments"]},
                result=envelope,
                error=envelope.get("error"),
            )
        return envelope

    def _record_rejection(self, task_id, worker_id, plan, exc, step) -> None:
        try:
            self.service.record_action(
                task_id, worker_id,
                f"step-{step + 1}-plan-rejected", "plan_rejected",
                "failed",
                payload={"plan": plan.to_dict()},
                result=None,
                error={"code": exc.code, "message": exc.reason},
            )
        except Exception:  # noqa: BLE001 - rejection record is best-effort
            pass

    def _record_decision(self, task_id, worker_id, action_id, step,
                         *, decision, reason, next_tool=None,
                         next_arguments=None, extra: dict | None = None) -> None:
        """Persist one evaluation decision as a WS1 action record.

        G3 (autonomous-agent spec, step 11): every evaluation
        decision — including intermediate ``continue`` and the
        ``replan`` recorded on plan rejection — is durable and
        visible in the task's action trace, with its reason and
        next action. The record itself is ``completed`` (the
        decision was made); the decision value lives in the
        payload. Best-effort: a store failure here must never
        fail the run. ``extra`` carries replan metadata
        (plan version, trigger) on ``replan`` records.
        """
        try:
            payload = {
                "decision": decision,
                "reason": reason,
                "next_tool": next_tool,
                "next_arguments": next_arguments,
                "step": step,
            }
            if extra:
                payload.update(extra)
            self.service.record_action(
                task_id, worker_id, action_id, "decision", "completed",
                payload=payload,
                result=None,
                error=None,
            )
        except Exception:  # noqa: BLE001 - decision record is best-effort
            pass

    # -- state helpers ------------------------------------------------------

    def _current_state(self, task_id: str) -> str:
        return self.service.get_task(task_id)["state"]

    def _move_to_executing(self, task_id: str, worker_id: str) -> None:
        """Move the task to ``executing`` from wherever it is.

        planning -> validating -> executing; evaluating /
        awaiting_tool -> executing. Each hop is a legal WS1
        transition; anything else raises and fails the run.
        """
        current = self._current_state(task_id)
        if current == "executing":
            return
        if current == "planning":
            self.service.transition(task_id, "validating")
            current = "validating"
        if current == "validating":
            self.service.transition(task_id, "executing")
            return
        # evaluating / awaiting_tool -> executing is legal.
        self.service.transition(task_id, "executing")

    def _move_to_evaluating(self, task_id: str, worker_id: str) -> None:
        """Move the task to ``evaluating`` (finish precondition)."""
        current = self._current_state(task_id)
        if current == "evaluating":
            return
        if current in ("planning", "validating"):
            self._move_to_executing(task_id, worker_id)
            current = "executing"
        self.service.transition(task_id, "evaluating")

    def _checkpoint(self, task_id, worker_id, action_id, step, state,
                    objective, extra: dict | None = None) -> None:
        data = state.to_dict()
        data["objective"] = objective.to_dict()
        if extra:
            data.update(extra)
        self.service.checkpoint(task_id, worker_id, action_id, step, data)

    def _load_working_state(self, task: dict):
        """Resume from the WS1 checkpoint, or interpret fresh."""
        checkpoint = task.get("checkpoint") or {}
        data = checkpoint.get("data") or {}
        objective_data = data.get("objective")
        if objective_data:
            objective = StructuredObjective.from_dict(objective_data)
            state = WorkingState(objective, data)
            return state, objective
        objective = interpret_objective(
            task.get("objective") or "",
            task["task_id"],
            subject=task.get("subject") or {},
            success_criteria=task.get("success_criteria") or None,
            constraints=task.get("constraints") or {},
            budgets=task.get("budgets") or {},
            requested_output=task.get("requested_output"),
        )
        return WorkingState(objective, data), objective

    # -- finishing ----------------------------------------------------------

    def _compose_result(self, task_id, termination: str, evaluation, state,
                        objective, tracker) -> dict:
        """Deterministic result summary from persisted observations.

        No model prose, no invented claim: what was observed, what
        is missing, and the action trace. Report-level evidence
        classifications are WS3's job: the stored engine report
        (when one exists) is classified here from the evaluator's
        record, and the classified output — claims, coverage
        matrix, completion status, action trace — rides on the
        result. The engine verdict is carried unchanged.
        """
        market = next(
            (
                env for env in state.observations
                if env.get("tool_name") == "get_market_overview"
                and env.get("status") == "succeeded"
            ),
            None,
        )
        market_data = (market or {}).get("data") or {}
        identity = market_data.get("identity") or {}
        liquidity = next(
            (
                env for env in state.observations
                if env.get("tool_name") == "get_liquidity_observations"
                and env.get("status") == "succeeded"
            ),
            None,
        )
        liquidity_data = (liquidity or {}).get("data") or {}
        lines = [
            f"Token investigation for mint {objective.mint}.",
            f"Investigation: {state.investigation_status or 'not started'}.",
        ]
        if identity.get("name") or identity.get("symbol"):
            lines.append(
                f"Identity: {identity.get('name')} "
                f"({identity.get('symbol')}), confidence "
                f"{identity.get('confidence')}."
            )
        pools = identity.get("pools") or []
        lines.append(f"Pools discovered: {len(pools)}.")
        market_rows = market_data.get("market") or []
        lines.append(f"Market sections returned: {len(market_rows)}.")
        observations = liquidity_data.get("liquidity_observations") or []
        lines.append(f"Liquidity observations: {len(observations)}.")
        if market_data.get("verdict"):
            lines.append(f"Engine verdict: {market_data['verdict']}.")
        if evaluation.gaps:
            lines.append(
                "Gaps: "
                + "; ".join(g["what"] for g in evaluation.gaps)
                + "."
            )
        if evaluation.conflicts:
            lines.append(
                "Conflicts: "
                + "; ".join(c["detail"] for c in evaluation.conflicts)
                + "."
            )
        if evaluation.unknowns:
            lines.append(
                "Unknowns: " + "; ".join(evaluation.unknowns) + "."
            )
        market_collected = market is not None
        # WS3 (§7.5 items 8/11/12 + C18–C25): classify the stored
        # engine report from the evaluator's record. The action
        # trace prefers the WS1 action records (the durable trace)
        # and falls back to the observation envelopes. When no
        # report exists (investigation failed or never started)
        # the classifier still emits completion status, gaps-as-
        # UNKNOWNs and coverage — never a fabricated claim.
        report_data = None
        if state.investigation_id:
            try:
                record = self.service.store.get_investigation(
                    state.investigation_id
                )
                report_data = (record or {}).get("report")
            except Exception:  # noqa: BLE001 - classification is advisory
                report_data = None
        try:
            stored_actions = self.service.list_actions(task_id)
        except Exception:  # noqa: BLE001 - fall back to envelopes
            stored_actions = []
        observation_trace = [
            {
                "tool": env.get("tool_name"),
                "status": env.get("status"),
                "action_id": env.get("action_id"),
            }
            for env in state.observations
        ]
        classification = classify_report(
            report_data,
            evaluation.to_dict() if evaluation is not None else None,
            action_trace=stored_actions or observation_trace,
        )
        memory_context = getattr(state, "memory_context", None)
        return {
            "objective": objective.to_dict(),
            "termination": termination,
            "termination_reason": evaluation.reason
            if evaluation is not None else "",
            "criteria": evaluation.criteria if evaluation else {},
            "gaps": evaluation.gaps if evaluation else [],
            "conflicts": evaluation.conflicts if evaluation else [],
            "unknowns": evaluation.unknowns if evaluation else [],
            "evidence_refs": list(state.evidence_refs),
            "investigation_id": state.investigation_id,
            "investigation_status": state.investigation_status,
            "action_trace": classification["action_trace"],
            # Gap 3 (9 Dec 2026): the plan-version lineage, so a
            # replan is visible on the finished task result
            # without digging into checkpoints — each entry is
            # one recorded revision with its trigger and reason.
            "plan_history": [dict(entry) for entry in state.plan_history],
            "plan_version": state.plan_version,
            "replans": state.replans,
            "classification": classification,
            "memory": {
                "loaded": bool(
                    memory_context
                    and memory_context.get("has_prior_context")
                ),
                "prior_investigations": len(
                    (memory_context or {}).get("prior_investigations")
                    or []
                ),
                "load_error": getattr(
                    state, "memory_load_error", None
                ),
            },
            "budgets_used": tracker.used(),
            "attribution": (
                ATTRIBUTION
                if market_collected
                else "CoinGecko market data was not collected; "
                "no market claim is made."
            ),
            "summary": " ".join(lines),
        }

    def _record_memory(self, task_id, state, objective,
                       evaluation) -> dict:
        """WS3 (§8): record this run in memory on completion.

        Profile (identity, pools, last refs) + one append-only
        history row (verdict, finding labels, evidence refs).
        Only persisted observations are recorded — never model
        prose as fact. A memory-write failure never fails the
        task: the outcome is recorded on the result and the run
        stands as evaluated. Nothing is recorded when no
        investigation exists for the task.
        """
        if not state.investigation_id or not objective.mint:
            return {"recorded": False, "reason": "no investigation"}
        task = self.service.get_task(task_id)
        owner = (task or {}).get("owner") or ""
        market = next(
            (
                env for env in state.observations
                if env.get("tool_name") == "get_market_overview"
                and env.get("status") == "succeeded"
            ),
            None,
        )
        market_data = (market or {}).get("data") or {}
        identity = market_data.get("identity") or {}
        pools = [
            (p.get("address") if isinstance(p, dict) else p)
            for p in (identity.get("pools") or [])
        ]
        pools = [p for p in pools if p]
        finding_labels: list[str] = []
        report_data = None
        try:
            record = self.service.store.get_investigation(
                state.investigation_id
            )
            report_data = (record or {}).get("report")
        except Exception:  # noqa: BLE001 - labels are best-effort
            report_data = None
        if isinstance(report_data, dict):
            finding_labels = [
                f.get("label")
                for f in (report_data.get("findings") or [])
                if isinstance(f, dict) and f.get("label")
            ]
        try:
            outcome = AgentMemory(self.service.store).record_investigation(
                owner=owner,
                mint=objective.mint,
                task_id=task_id,
                investigation_id=state.investigation_id,
                verdict=market_data.get("verdict"),
                status=state.investigation_status,
                finding_labels=finding_labels,
                evidence_refs=list(state.evidence_refs),
                name=identity.get("name"),
                symbol=identity.get("symbol"),
                decimals=identity.get("decimals"),
                confidence=identity.get("confidence"),
                pools=pools,
            )
            return {
                "recorded": True,
                "history_id": outcome["history"]["history_id"],
                "pruned": outcome["pruned"],
            }
        except Exception as exc:  # noqa: BLE001 - never fail the task
            return {"recorded": False, "error": str(exc)}

    def _finish_evaluation(self, task_id, worker_id, state, objective,
                           tracker, evaluation) -> RunOutcome:
        # F4 backstop (see the run loop): a run resumed from a
        # pre-F4 checkpoint, or one that ends while its
        # investigation is still running, never reaches the
        # await-terminal stamp — stamp the link here before the
        # task closes. No-op when already linked.
        if state.investigation_id:
            link_investigation_to_task(
                self.service.store,
                state.investigation_id,
                task_id,
                objective.request,
            )
        if evaluation.decision == "complete":
            self._move_to_evaluating(task_id, worker_id)
            result = self._compose_result(
                task_id, "completed", evaluation, state, objective,
                tracker,
            )
            result["memory_recorded"] = self._record_memory(
                task_id, state, objective, evaluation
            )
            task = self.service.complete_task(task_id, worker_id, result)
            return RunOutcome(
                task_id=task_id, terminal_state=task["state"],
                outcome="completed", result=result,
                tool_calls=tracker.tool_calls, actions=tracker.actions,
                await_tool_calls=tracker.await_tool_calls,
                await_actions=tracker.await_actions,
            )
        if evaluation.decision == "partial":
            self._move_to_evaluating(task_id, worker_id)
            result = self._compose_result(
                task_id, "partial", evaluation, state, objective, tracker
            )
            result["memory_recorded"] = self._record_memory(
                task_id, state, objective, evaluation
            )
            task = self.service.partial_task(task_id, worker_id, result)
            return RunOutcome(
                task_id=task_id, terminal_state=task["state"],
                outcome="partial", result=result,
                tool_calls=tracker.tool_calls, actions=tracker.actions,
                await_tool_calls=tracker.await_tool_calls,
                await_actions=tracker.await_actions,
            )
        if evaluation.decision == "needs_input":
            result = self._compose_result(
                task_id, "needs_input", evaluation, state, objective,
                tracker,
            )
            task = self._park(task_id, worker_id, "needs_user_input", result)
            return RunOutcome(
                task_id=task_id, terminal_state=task["state"],
                outcome="needs_input", result=result,
                tool_calls=tracker.tool_calls, actions=tracker.actions,
                await_tool_calls=tracker.await_tool_calls,
                await_actions=tracker.await_actions,
            )
        return self._finish_failed(
            task_id, worker_id, state, objective, tracker,
            "evaluation_failed", evaluation.reason,
            evaluation=evaluation,
        )

    def _finish_needs_input(self, task_id, worker_id, state, objective,
                            tracker, reason: str) -> RunOutcome:
        from backend.agent_evaluator import Evaluation

        evaluation = Evaluation(
            decision="needs_input", reason=reason,
            unknowns=[reason],
        )
        result = self._compose_result(
            task_id, "needs_input", evaluation, state, objective, tracker
        )
        task = self._park(task_id, worker_id, "needs_user_input", result)
        return RunOutcome(
            task_id=task_id, terminal_state=task["state"],
            outcome="needs_input", result=result,
            tool_calls=tracker.tool_calls, actions=tracker.actions,
                await_tool_calls=tracker.await_tool_calls,
                await_actions=tracker.await_actions,
        )

    def _finish_failed(self, task_id, worker_id, state, objective,
                       tracker, kind: str, message: str,
                       evaluation=None) -> RunOutcome:
        # F4 backstop (see the run loop): a run that fails after
        # its investigation started — e.g. repeated plan
        # rejections — never reaches _finish_evaluation, so the
        # link is stamped here instead. No-op when already
        # linked or when no investigation exists.
        if state.investigation_id:
            link_investigation_to_task(
                self.service.store,
                state.investigation_id,
                task_id,
                objective.request,
            )
        result = self._compose_result(
            task_id, "failed", evaluation, state, objective, tracker
        ) if evaluation is not None else None
        if result is not None:
            result["memory_recorded"] = self._record_memory(
                task_id, state, objective, evaluation
            )
        error = {"kind": kind, "message": message}
        task = self.service.fail_task(task_id, worker_id, error=error)
        return RunOutcome(
            task_id=task_id, terminal_state=task["state"],
            outcome="failed", result=result, error=error,
            tool_calls=tracker.tool_calls, actions=tracker.actions,
                await_tool_calls=tracker.await_tool_calls,
                await_actions=tracker.await_actions,
        )

    def _park(self, task_id, worker_id, new_state, result) -> dict:
        """Move to a non-terminal waiting state and release the
        delivery, so the task waits for input instead of being
        re-queued as work."""
        current = self._current_state(task_id)
        if current == "awaiting_tool":
            self.service.transition(task_id, "evaluating")
            current = "evaluating"
        if current in ("planning", "validating", "executing"):
            if current == "planning":
                self.service.transition(task_id, "validating")
                current = "validating"
            if current == "validating":
                self.service.transition(task_id, "executing")
                current = "executing"
            self.service.transition(task_id, "evaluating")
            current = "evaluating"
        return self.service.park_task(
            task_id, worker_id, new_state, result=result,
        )
