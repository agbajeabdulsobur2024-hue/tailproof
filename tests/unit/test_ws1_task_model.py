"""WS1 steps 1-2 — task model and central state machine.

Covers: canonical record shape, field validation, the full
13-state machine (every legal transition allowed, every illegal
one rejected, terminal states have no outgoing transitions),
and the timestamp stamps on start/completion.
"""

from __future__ import annotations

import pytest

from backend.tasks import (
    NON_TERMINAL_STATES,
    TASK_STATES,
    TERMINAL_STATES,
    TRANSITIONS,
    InvalidTransitionError,
    TaskValidationError,
    is_terminal,
    new_task,
    transition_record,
    validate_transition,
)


def _task(**overrides):
    kwargs = {
        "objective": "Investigate mint 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "owner": "telegram:12345",
        "subject": {"kind": "token", "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"},
    }
    kwargs.update(overrides)
    return new_task(**kwargs)


def test_task_states_are_the_spec_thirteen():
    assert TASK_STATES == (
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
    assert TERMINAL_STATES == {"completed", "partial", "failed", "cancelled"}
    assert NON_TERMINAL_STATES == set(TASK_STATES) - TERMINAL_STATES
    assert set(TRANSITIONS) == set(TASK_STATES)


def test_new_task_canonical_record():
    task = _task(
        success_criteria=["identity resolved", "pools listed"],
        constraints={"no_live_calls": True},
        budgets={"max_actions": 10, "max_seconds": 300},
        requested_output="investigation report",
        source="telegram",
        idempotency_key="idem-1",
    )
    assert task["state"] == "queued"
    assert task["objective"].startswith("Investigate mint")
    assert task["owner"] == "telegram:12345"
    assert task["subject"] == {
        "kind": "token",
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    }
    assert task["success_criteria"] == ["identity resolved", "pools listed"]
    assert task["constraints"] == {"no_live_calls": True}
    assert task["budgets"] == {"max_actions": 10, "max_seconds": 300}
    assert task["requested_output"] == "investigation report"
    assert task["source"] == "telegram"
    assert task["idempotency_key"] == "idem-1"
    assert task["result"] is None
    assert task["error"] is None
    assert task["checkpoint"] is None
    assert task["attempts"] == 0
    assert task["started_at"] is None
    assert task["completed_at"] is None
    assert task["created_at"] and task["updated_at"]
    assert task["task_id"]


def test_new_task_defaults():
    task = _task()
    assert task["success_criteria"] == []
    assert task["constraints"] == {}
    assert task["budgets"] == {}
    assert task["requested_output"] is None
    assert task["source"] is None
    assert task["idempotency_key"] is None


def test_new_task_rejects_malformed_fields():
    with pytest.raises(TaskValidationError):
        _task(objective="  ")
    with pytest.raises(TaskValidationError):
        _task(objective=42)
    with pytest.raises(TaskValidationError):
        _task(owner="")
    with pytest.raises(TaskValidationError):
        _task(subject={"mint": "abc"})
    with pytest.raises(TaskValidationError):
        _task(subject="token")
    with pytest.raises(TaskValidationError):
        _task(success_criteria=["ok", ""])
    with pytest.raises(TaskValidationError):
        _task(constraints=["no"])
    with pytest.raises(TaskValidationError):
        _task(budgets={"max_actions": -1})
    with pytest.raises(TaskValidationError):
        _task(budgets={"max_actions": 1.5})
    with pytest.raises(TaskValidationError):
        _task(budgets={"unknown_key": 1})
    with pytest.raises(TaskValidationError):
        _task(requested_output=7)
    with pytest.raises(TaskValidationError):
        _task(idempotency_key="  ")


def test_every_legal_transition_passes_validation():
    for from_state, targets in TRANSITIONS.items():
        for to_state in targets:
            validate_transition(from_state, to_state)


def test_every_illegal_transition_is_rejected():
    for from_state in TASK_STATES:
        for to_state in TASK_STATES:
            if to_state in TRANSITIONS[from_state]:
                continue
            with pytest.raises(InvalidTransitionError):
                validate_transition(from_state, to_state)


def test_terminal_states_have_no_outgoing_transitions():
    for state in TERMINAL_STATES:
        assert TRANSITIONS[state] == frozenset()
        assert is_terminal(state)
    for state in NON_TERMINAL_STATES:
        assert not is_terminal(state)


def test_transition_record_stamps_start_and_completion():
    task = _task()
    assert task["started_at"] is None
    transition_record(task, "planning")
    assert task["state"] == "planning"
    assert task["started_at"] is not None
    assert task["completed_at"] is None
    transition_record(task, "validating")
    transition_record(task, "executing")
    transition_record(task, "evaluating")
    transition_record(task, "completed", result={"summary": "done"})
    assert task["state"] == "completed"
    assert task["result"] == {"summary": "done"}
    assert task["completed_at"] is not None


def test_transition_record_rejects_illegal_move_and_leaves_state():
    task = _task()
    with pytest.raises(InvalidTransitionError):
        transition_record(task, "completed")
    assert task["state"] == "queued"
    with pytest.raises(InvalidTransitionError):
        transition_record(task, "bogus")
    assert task["state"] == "queued"


def test_full_happy_path_walk():
    task = _task()
    for state in (
        "planning",
        "validating",
        "executing",
        "awaiting_tool",
        "executing",
        "evaluating",
        "waiting_for_schedule",
        "executing",
        "evaluating",
        "completed",
    ):
        transition_record(task, state)
    assert task["state"] == "completed"


def test_needs_user_input_resumes_through_planning():
    task = _task()
    transition_record(task, "planning")
    transition_record(task, "needs_user_input")
    transition_record(task, "planning")
    transition_record(task, "validating")
    transition_record(task, "executing")
    transition_record(task, "evaluating")
    transition_record(task, "partial", result={"coverage": "partial"})
    assert task["state"] == "partial"
    assert task["completed_at"] is not None
