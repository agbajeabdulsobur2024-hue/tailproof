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
# the smallest useful investigation: investigate -> market ->
# liquidity -> evidence is four priced tool calls).
#
# Gap 1 budget fix (9 Dec 2026): ``await_investigation`` polls
# are pacing, not investigation work — they are EXCLUDED from
# ``max_actions`` / ``max_tool_calls``. The fast-path made each
# poll cost ~3 s of wall clock, so the old 12-action budget only
# covered ~24 s of engine runtime and a 68 s engine run ended
# PARTIAL on budget exhaustion before the investigation finished.
# The await phase is bounded instead by ``max_seconds`` (wall
# clock): a run whose engine never completes still terminates
# when the time budget runs out. Await polls are still counted
# — separately, in ``BudgetTracker.await_actions`` /
# ``await_tool_calls`` and reported by ``used()`` — so the
# consumption record stays honest; they only stop gating
# termination.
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

    Priced vs await consumption (Gap 1 budget fix, 9 Dec 2026):
    ``tool_calls`` / ``actions`` count priced work only —
    ``await_investigation`` polls are recorded separately in
    ``await_tool_calls`` / ``await_actions`` and never consume
    the priced budgets. The await phase is bounded by wall
    clock alone (``max_seconds``); see :meth:`can_await`.
    """

    def __init__(self, budgets: dict[str, int], *, clock=None) -> None:
        self.budgets = dict(budgets)
        self._clock = clock or time.monotonic
        self.started_at = self._clock()
        self.tool_calls = 0
        self.actions = 0
        # Await polls: counted, never priced (see class docstring).
        self.await_tool_calls = 0
        self.await_actions = 0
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

    def can_await(self) -> bool:
        """Whether one more await poll is allowed.

        The await phase is bounded by wall clock only: the
        runtime paces each poll by ``poll_interval_s``, so real
        time advances every cycle and ``max_seconds`` ends a
        run whose engine never completes. Priced headroom is
        deliberately not required here — the polls themselves
        cost no priced budget.
        """
        return self.seconds_remaining() > 0

    def can_retry(self, action_id: str) -> bool:
        used = self.retries.get(action_id, 0)
        return used < self.budgets["max_retries_per_action"] and self.can_call_tool()

    def can_retry_await(self, action_id: str) -> bool:
        """Retry bound for a failed await poll: the per-action
        retry cap plus the same wall-clock bound as
        :meth:`can_await`."""
        used = self.retries.get(action_id, 0)
        return (
            used < self.budgets["max_retries_per_action"]
            and self.can_await()
        )

    def record_tool_call(self) -> None:
        self.tool_calls += 1

    def record_action(self) -> None:
        self.actions += 1

    def record_await_tool_call(self) -> None:
        """Count one await poll's tool call (unpriced)."""
        self.await_tool_calls += 1

    def record_await_action(self) -> None:
        """Count one completed await poll action (unpriced)."""
        self.await_actions += 1

    def record_retry(self, action_id: str) -> None:
        self.retries[action_id] = self.retries.get(action_id, 0) + 1

    def used(self) -> dict:
        """Consumption summary, stored on the finished task result.

        Await polls are reported separately (``await_tool_calls``,
        ``await_actions``) and included in the totals, so the
        record shows everything the run did even though awaits
        no longer gate termination.
        """
        return {
            "tool_calls": self.tool_calls,
            "actions": self.actions,
            "await_tool_calls": self.await_tool_calls,
            "await_actions": self.await_actions,
            "total_tool_calls": self.tool_calls + self.await_tool_calls,
            "total_actions": self.actions + self.await_actions,
            "retries": dict(self.retries),
            "elapsed_seconds": round(self.elapsed_s(), 3),
            "budgets": dict(self.budgets),
        }
