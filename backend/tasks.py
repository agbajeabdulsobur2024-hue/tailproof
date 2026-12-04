"""WS1 — durable task foundation: task model and state machine.

The canonical task record and the centrally validated state
machine (governing spec §5.1, §12 WS1 step 1; agent spec §4,
§16 WS1). Pure logic, no I/O: persistence lives in
:mod:`backend.store`, orchestration in :mod:`backend.task_service`.

A task is the unit of autonomous work. It persists a stable ID,
owner, objective, subject, success criteria, constraints,
budgets, requested output and timestamps. The state machine is
the single authority on which transitions are legal — no caller
may move a task between states without going through
:func:`validate_transition` / :func:`transition_record`.

Owner note (founder decision #6, spec §13 — STILL PENDING):
``owner`` is a minimal opaque string identifying the requesting
user/interface (for example ``"telegram:12345"`` or
``"web:anonymous"``). WS1 records it and enforces it only as an
ownership match on cancel; there is NO tenant isolation or
authorisation model yet. That model is a founder decision and
gates WS6 public exposure — WS1 must not invent it.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

# -- states (spec §5.1, verbatim order) -------------------------------------

TASK_STATES = (
    "queued",
    "planning",
    "validating",
    "executing",
    "awaiting_tool",
    "evaluating",
    "waiting_for_schedule",
    "waiting_for_event",
    "needs_user_input",
    "completed",
    "partial",
    "failed",
    "cancelled",
)

TERMINAL_STATES = frozenset({"completed", "partial", "failed", "cancelled"})

# Non-terminal states: a task in any of these is unfinished work
# that restart recovery must preserve (never silently dropped).
NON_TERMINAL_STATES = frozenset(s for s in TASK_STATES if s not in TERMINAL_STATES)

# Centrally validated transitions. A transition not listed here is
# illegal, full stop — including from a terminal state (no
# outgoing transitions at all).
#
# - queued -> planning: a worker claimed the task and owns it.
# - queued -> failed: the queue delivery exhausted its retries
#   (dead-letter) before any worker ever started planning.
# - planning -> validating: the plan is ready for policy check.
# - validating -> executing: the plan passed validation.
# - executing -> awaiting_tool / evaluating: a tool round is in
#   flight, or the step finished and is being evaluated.
# - awaiting_tool -> executing / evaluating: the tool returned.
# - evaluating -> executing: continue/replan with a new step.
# - evaluating -> completed / partial: success criteria met, or
#   met as far as the available sources allow.
# - evaluating -> waiting_for_schedule / waiting_for_event: the
#   next step is time- or event-gated, not blocked.
# - waiting_* -> executing: the schedule/event fired; resume.
# - needs_user_input -> planning: input arrived; re-plan with it.
# - Any non-terminal state -> failed / cancelled.
TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"planning", "failed", "cancelled"}),
    "planning": frozenset(
        {"validating", "needs_user_input", "failed", "cancelled"}
    ),
    "validating": frozenset(
        {"executing", "needs_user_input", "failed", "cancelled"}
    ),
    "executing": frozenset(
        {"awaiting_tool", "evaluating", "needs_user_input", "failed", "cancelled"}
    ),
    "awaiting_tool": frozenset(
        {"executing", "evaluating", "failed", "cancelled"}
    ),
    "evaluating": frozenset(
        {
            "executing",
            "completed",
            "partial",
            "needs_user_input",
            "waiting_for_schedule",
            "waiting_for_event",
            "failed",
            "cancelled",
        }
    ),
    "waiting_for_schedule": frozenset({"executing", "failed", "cancelled"}),
    "waiting_for_event": frozenset({"executing", "failed", "cancelled"}),
    "needs_user_input": frozenset({"planning", "failed", "cancelled"}),
    "completed": frozenset(),
    "partial": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}


class TaskValidationError(ValueError):
    """The task record itself is malformed (bad field, bad value)."""


class InvalidTransitionError(ValueError):
    """The requested state transition is not in TRANSITIONS."""


class TaskNotFoundError(KeyError):
    """No task with the given id exists in the store."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_terminal(state: str) -> bool:
    """True when the state is terminal (no further work possible)."""
    return state in TERMINAL_STATES


def validate_transition(from_state: str, to_state: str) -> None:
    """Raise InvalidTransitionError unless the transition is legal."""
    if from_state not in TRANSITIONS:
        raise InvalidTransitionError(f"unknown task state: {from_state!r}")
    if to_state not in TASK_STATES:
        raise InvalidTransitionError(f"unknown task state: {to_state!r}")
    if to_state not in TRANSITIONS[from_state]:
        raise InvalidTransitionError(
            f"illegal task transition: {from_state!r} -> {to_state!r}"
        )


def _validate_budgets(budgets: dict | None) -> dict:
    """Budgets are optional non-negative ints under known keys."""
    if budgets is None:
        return {}
    if not isinstance(budgets, dict):
        raise TaskValidationError("budgets must be a dict")
    allowed = {"max_actions", "max_seconds", "max_tool_calls"}
    cleaned: dict = {}
    for key, value in budgets.items():
        if key not in allowed:
            raise TaskValidationError(f"unknown budget key: {key!r}")
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise TaskValidationError(
                f"budget {key!r} must be a non-negative integer"
            )
        cleaned[key] = value
    return cleaned


def _validate_subject(subject) -> dict:
    if not isinstance(subject, dict):
        raise TaskValidationError("subject must be a dict")
    kind = subject.get("kind")
    if not isinstance(kind, str) or not kind.strip():
        raise TaskValidationError("subject must carry a non-empty 'kind'")
    return dict(subject)


def new_task(
    objective: str,
    owner: str,
    subject: dict,
    *,
    success_criteria: list[str] | None = None,
    constraints: dict | None = None,
    budgets: dict | None = None,
    requested_output: str | None = None,
    source: str | None = None,
    idempotency_key: str | None = None,
) -> dict:
    """Build a canonical task record in ``queued`` state.

    Raises TaskValidationError on a malformed field. The record is
    plain JSON-serialisable, matching the store's record shapes.
    """
    if not isinstance(objective, str) or not objective.strip():
        raise TaskValidationError("objective must be a non-empty string")
    if not isinstance(owner, str) or not owner.strip():
        raise TaskValidationError("owner must be a non-empty string")
    subject = _validate_subject(subject)
    criteria = list(success_criteria or [])
    if any(not isinstance(c, str) or not c.strip() for c in criteria):
        raise TaskValidationError(
            "success_criteria must be a list of non-empty strings"
        )
    if constraints is not None and not isinstance(constraints, dict):
        raise TaskValidationError("constraints must be a dict")
    budgets = _validate_budgets(budgets)
    if requested_output is not None and not isinstance(requested_output, str):
        raise TaskValidationError("requested_output must be a string")
    if source is not None and not isinstance(source, str):
        raise TaskValidationError("source must be a string")
    if idempotency_key is not None and (
        not isinstance(idempotency_key, str) or not idempotency_key.strip()
    ):
        raise TaskValidationError(
            "idempotency_key must be a non-empty string when given"
        )
    now = _now_iso()
    return {
        "task_id": uuid.uuid4().hex,
        "objective": objective,
        "owner": owner,
        "subject": subject,
        "success_criteria": criteria,
        "constraints": dict(constraints or {}),
        "budgets": budgets,
        "requested_output": requested_output,
        "source": source,
        "idempotency_key": idempotency_key,
        "state": "queued",
        "result": None,
        "error": None,
        # Checkpoint: the safe recovery point. ``step`` counts
        # completed worker steps; ``action_id`` is the last
        # completed action; ``data`` is worker-owned progress
        # (opaque to the state machine). Set by the service's
        # checkpoint() — never by a direct state transition.
        "checkpoint": None,
        "attempts": 0,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "completed_at": None,
    }


def reset_for_recovery(record: dict) -> dict:
    """Privileged recovery-only reset: return an unfinished task
    to ``queued`` so it can be claimed again.

    This is NOT a runtime transition and deliberately bypasses
    ``validate_transition`` — the state machine governs worker
    behaviour, while recovery is a system-level reset of work a
    dead worker abandoned. Only :mod:`backend.task_service`
    recovery may call it, only for non-terminal tasks, and only
    with the checkpoint preserved: the task resumes from its
    last checkpoint, it does not restart from scratch. Returns
    the record.
    """
    if record["state"] in TERMINAL_STATES:
        raise InvalidTransitionError(
            f"cannot reset terminal task {record['state']!r} for recovery"
        )
    record["state"] = "queued"
    record["updated_at"] = _now_iso()
    return record


def transition_record(record: dict, new_state: str, **updates) -> dict:
    """Validate and apply a state transition, in place.

    ``updates`` are field assignments applied with the transition
    (for example ``result=...``, ``error=...``). ``updated_at``
    is refreshed; ``started_at`` is stamped on the first
    departure from ``queued``; ``completed_at`` is stamped on
    entry to a terminal state. Returns the record.
    """
    validate_transition(record["state"], new_state)
    record["state"] = new_state
    record.update(updates)
    now = _now_iso()
    record["updated_at"] = now
    if record.get("started_at") is None and new_state != "queued":
        record["started_at"] = now
    if new_state in TERMINAL_STATES:
        record["completed_at"] = now
    return record
