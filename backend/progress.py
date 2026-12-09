"""WS6 — progress transparency (agent spec §13.2, governing spec
§3.2).

For a running task, users must be able to see: current task
state, current investigative stage, what the agent is trying to
establish, what it has completed, which sources are
available/unavailable, whether it is waiting for a background
investigation/provider/schedule, whether it needs user input, and
remaining budget in a useful, non-sensitive form.

Rules: no chain-of-thought or private internal reasoning is ever
exposed — only concise action purposes, tool activity, evidence
and progress summaries. Nothing is fabricated: a stage or source
state that cannot be established from the persisted task record
is reported as unknown, never as a percentage or a simulated
activity. Budgets are reported as remaining counts (tool calls /
actions), never as internal timings or provider details.
"""

from __future__ import annotations

import json

from backend.agent_budgets import resolve_budgets

# States in which the task is waiting on something other than
# itself, with the plain-language reason shown to the user.
_WAITING_STATES = {
    "awaiting_tool": "waiting for a background investigation to finish",
    "waiting_for_schedule": "waiting for its next scheduled run",
    "waiting_for_event": "waiting for a monitored event",
}

# Human-readable stage per task state. The stage is the persisted
# state, not an invented percentage.
_STAGE_LABELS = {
    "queued": "queued",
    "planning": "planning the next step",
    "validating": "checking the next step against policy",
    "executing": "running a tool",
    "awaiting_tool": "waiting for a background investigation",
    "evaluating": "evaluating what was found",
    "waiting_for_schedule": "waiting for its schedule",
    "waiting_for_event": "waiting for an event",
    "needs_user_input": "needs input from you",
    "completed": "finished",
    "partial": "finished with gaps",
    "failed": "failed",
    "cancelled": "cancelled",
}


def _action_key(tool, arguments) -> str:
    """Identity of one planned/executed step: tool + arguments.

    Arguments disambiguate repeats of one tool (await polls for
    one investigation, get_evidence per evidence ref) — a
    same-tool record for different arguments must never tick off
    this step. Keys are JSON so dict order cannot mismatch.
    """
    try:
        args = json.dumps(arguments or {}, sort_keys=True, default=str)
    except (TypeError, ValueError):
        args = ""
    return f"{tool}:{args}"


def _str_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v) for v in value if isinstance(v, (str, int, float))]


def build_plan_view(checkpoint: dict, actions: list,
                    state: str) -> dict | None:
    """The agent's current plan, from the stored task record.

    Gap 1 (9 Dec 2026): the runtime already checkpoints the full
    plan on every intent and post-execution checkpoint
    (``backend/agent_runtime.py`` — ``plan.to_dict()``), but the
    progress view never surfaced it, so the Agent task panel
    showed only actions already taken and never the plan. This
    is read-only exposure of that stored plan: no planning,
    evaluation or budget logic lives here.

    Each planned step carries its status, derived from persisted
    state only — never inferred from model output:

    - ``done`` — a completed ``tool_call`` record exists for the
      same tool with the same arguments;
    - ``in_progress`` — the step is the checkpointed
      ``intended_action`` and the task is not terminal (the step
      the agent is executing right now);
    - ``planned`` — neither yet.

    Returns None when no plan was ever checkpointed (a queued
    task has planned nothing yet) — absence is honest, never an
    empty placeholder. ``reasoning_summary`` is the planner's
    own one-sentence summary; no chain-of-thought is exposed.
    """
    raw = checkpoint.get("plan")
    if not isinstance(raw, dict):
        return None
    raw_actions = raw.get("actions")
    if not isinstance(raw_actions, list) or not raw_actions:
        return None
    completed_keys = {
        _action_key(
            (a.get("payload") or {}).get("tool"),
            (a.get("payload") or {}).get("arguments"),
        )
        for a in actions
        if a.get("kind") == "tool_call" and a.get("status") == "completed"
    }
    intended = checkpoint.get("intended_action") or {}
    intended_key = (
        _action_key(
            intended.get("tool_name"), intended.get("arguments")
        )
        if isinstance(intended, dict) and intended.get("tool_name")
        else None
    )
    terminal = state in ("completed", "partial", "failed", "cancelled")
    steps: list[dict] = []
    for action in raw_actions:
        if not isinstance(action, dict) or not action.get("tool_name"):
            continue
        key = _action_key(
            action.get("tool_name"), action.get("arguments")
        )
        if key in completed_keys:
            status = "done"
        elif intended_key is not None and key == intended_key \
                and not terminal:
            status = "in_progress"
        else:
            status = "planned"
        steps.append({
            "action_id": action.get("action_id"),
            "tool": action.get("tool_name"),
            "purpose": action.get("purpose") or "",
            "status": status,
        })
    if not steps:
        return None
    summary = raw.get("reasoning_summary")
    planner = raw.get("planner")
    return {
        "reasoning_summary": summary if isinstance(summary, str) else "",
        "planner": planner if isinstance(planner, str) else None,
        "steps": steps,
        "expected_evidence": _str_list(raw.get("expected_evidence")),
        "known_gaps": _str_list(raw.get("known_gaps")),
        "stop_conditions": _str_list(raw.get("stop_conditions")),
    }


def build_progress(task: dict, actions: list | None = None,
                   *, classification: dict | None = None) -> dict:
    """Build the §13.2 progress view for one task.

    ``task`` is the WS1 task record; ``actions`` its WS1 action
    records (the durable trace); ``classification`` is the WS3
    classified output when the task already has one (terminal
    tasks carry it on the result). All three inputs are persisted
    state — nothing here is inferred from model output.
    """
    actions = list(actions or [])
    state = task.get("state") or "unknown"
    checkpoint = (task.get("checkpoint") or {}).get("data") or {}
    result = task.get("result") or {}
    if classification is None:
        classification = result.get("classification") or {}
    budgets = resolve_budgets(
        task.get("budgets"), task.get("constraints")
    )
    # Gap 1 budget fix (9 Dec 2026): await polls are pacing, not
    # priced work — they do not consume the priced budgets, so
    # they are excluded from the remaining counts here (as in
    # the runtime) and reported separately as await_polls.
    tool_calls = sum(
        1 for a in actions
        if (a.get("payload") or {}).get("tool")
        and (a.get("payload") or {}).get("tool")
        != "await_investigation"
        and a.get("kind") == "tool_call"
    )
    await_polls = sum(
        1 for a in actions
        if (a.get("payload") or {}).get("tool") == "await_investigation"
        and a.get("kind") == "tool_call"
    )
    completed = [
        {
            "action_id": a.get("action_id"),
            "tool": (a.get("payload") or {}).get("tool"),
            # Arguments ride along so a consumer can match a
            # completed record to the planned step it executed
            # (same tool, different arguments is a different step).
            "arguments": (a.get("payload") or {}).get("arguments"),
            "status": a.get("status"),
        }
        for a in actions
        if a.get("kind") == "tool_call"
    ]
    # What the agent is trying to establish: the stored success
    # criteria, never a live model statement.
    trying = list(task.get("success_criteria") or [])
    # Current purpose: the last checkpointed intent, when one
    # exists; otherwise the objective itself.
    intended = checkpoint.get("intended_action") or {}
    purpose = None
    if intended.get("tool_name"):
        purpose = (
            f"Running {intended['tool_name']} to establish "
            f"{(intended.get('purpose') or 'the next criterion')}."
        )
    elif task.get("objective"):
        purpose = str(task["objective"])
    coverage = classification.get("coverage") or []
    sources: list[dict] = []
    for area in coverage:
        if not isinstance(area, dict):
            continue
        sources.append({
            "area": area.get("area"),
            "status": area.get("status"),
            "detail": area.get("note") or area.get("freshness"),
        })
    remaining = {
        "tool_calls": max(
            0, budgets["max_tool_calls"] - tool_calls
        ),
        "actions": max(
            0, budgets["max_actions"]
            - (len(completed) - await_polls)
        ),
        "max_tool_calls": budgets["max_tool_calls"],
        "max_actions": budgets["max_actions"],
    }
    needs_input = state == "needs_user_input"
    return {
        "task_id": task.get("task_id"),
        "state": state,
        "stage": _STAGE_LABELS.get(state, state),
        "objective": task.get("objective"),
        "trying_to_establish": trying,
        "purpose": purpose,
        # Gap 1: the agent's current plan (steps + per-step
        # status), from the stored checkpoint — None until the
        # agent has planned its first step.
        "plan": build_plan_view(checkpoint, actions, state),
        "completed_actions": completed,
        "actions_completed": len(completed),
        "tool_calls": tool_calls,
        "await_polls": await_polls,
        "sources": sources,
        "waiting": _WAITING_STATES.get(state),
        "needs_user_input": needs_input,
        "needs_input_reason": (
            (result.get("termination_reason") or "")
            if needs_input else None
        ),
        "remaining_budget": remaining,
        "investigation_id": (
            (checkpoint.get("investigation_id"))
            or (result.get("investigation_id"))
        ),
        "investigation_status": (
            (checkpoint.get("investigation_status"))
            or (result.get("investigation_status"))
        ),
        "completion": classification.get("completion"),
        "updated_at": task.get("updated_at"),
    }
