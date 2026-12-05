"""WS2 — centrally enforced execution budgets (agent spec §4.1, §5).

The autonomous runtime replaces the old fixed two-round tool loop
with configurable, bounded budgets. These are the central
defaults and the system ceilings: a task may ask for less, never
for more. The planner never enforces budgets — the policy
validator and the runtime loop check them, so a model that
ignores or misunderstands a limit still cannot exceed it.

Budget keys (WS1 ``backend.tasks`` allows exactly these on the
task record): ``max_actions``, ``max_tool_calls``,
``max_seconds``. ``max_retries_per_action`` lives in the task's
free-form ``constraints`` (WS1 does not validate constraint keys)
and is clamped here to the same ceiling discipline.
"""

from __future__ import annotations

import time

# Central defaults (spec §4.1 illustrative values, tightened to
# the smallest useful investigation: investigate -> await ->
# market -> liquidity -> evidence is five tool calls).
DEFAULT_BUDGETS: dict[str, int] = {
    "max_actions": 12,
    "max_tool_calls": 12,
    "max_seconds": 240,
    "max_retries_per_action": 2,
}

# System ceilings: no task, caller or model may raise a budget
# above these. A task that asks for more is clamped, not rejected
# — the clamp is recorded by the caller where it matters.
SYSTEM_CEILINGS: dict[str, int] = {
    "max_actions": 24,
    "max_tool_calls": 24,
    "max_seconds": 600,
    "max_retries_per_action": 3,
}


class BudgetError(ValueError):
    """A budget value is malformed (not an int, negative)."""


def resolve_budgets(
    task_budgets: dict | None,
    constraints: dict | None = None,
) -> dict[str, int]:
    """Merge task budgets over the defaults, clamped to ceilings.

    Unknown keys raise :class:`BudgetError` (WS1 already rejects
    unknown budget keys on the record; this guards direct calls).
    ``max_retries_per_action`` is read from ``constraints``.
    """
    resolved = dict(DEFAULT_BUDGETS)
    for key, value in (task_budgets or {}).items():
        if key not in ("max_actions", "max_tool_calls", "max_seconds"):
            raise BudgetError(f"unknown budget key: {key!r}")
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise BudgetError(f"budget {key!r} must be a non-negative integer")
        resolved[key] = value
    retries = (constraints or {}).get("max_retries_per_action")
    if retries is not None:
        if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
            raise BudgetError(
                "constraint 'max_retries_per_action' must be a "
                "non-negative integer"
            )
        resolved["max_retries_per_action"] = retries
    for key, value in resolved.items():
        resolved[key] = min(value, SYSTEM_CEILINGS[key])
    return resolved


class BudgetTracker:
    """Counts consumption against resolved budgets.

    ``clock`` is an injectable monotonic-seconds source (tests
    move time without sleeping). The tracker never decides what
    the agent should do — it only reports whether a further
    action, tool call or retry is within budget.
    """

    def __init__(self, budgets: dict[str, int], *, clock=None) -> None:
        self.budgets = dict(budgets)
        self._clock = clock or time.monotonic
        self.started_at = self._clock()
        self.tool_calls = 0
        self.actions = 0
        self.retries: dict[str, int] = {}

    def elapsed_s(self) -> float:
        return self._clock() - self.started_at

    def tool_calls_remaining(self) -> int:
        return self.budgets["max_tool_calls"] - self.tool_calls

    def actions_remaining(self) -> int:
        return self.budgets["max_actions"] - self.actions

    def seconds_remaining(self) -> float:
        return self.budgets["max_seconds"] - self.elapsed_s()

    def can_call_tool(self) -> bool:
        return (
            self.tool_calls_remaining() > 0
            and self.actions_remaining() > 0
            and self.seconds_remaining() > 0
        )

    def can_retry(self, action_id: str) -> bool:
        used = self.retries.get(action_id, 0)
        return used < self.budgets["max_retries_per_action"] and self.can_call_tool()

    def record_tool_call(self) -> None:
        self.tool_calls += 1

    def record_action(self) -> None:
        self.actions += 1

    def record_retry(self, action_id: str) -> None:
        self.retries[action_id] = self.retries.get(action_id, 0) + 1

    def used(self) -> dict:
        """Consumption summary, stored on the finished task result."""
        return {
            "tool_calls": self.tool_calls,
            "actions": self.actions,
            "retries": dict(self.retries),
            "elapsed_seconds": round(self.elapsed_s(), 3),
            "budgets": dict(self.budgets),
        }
