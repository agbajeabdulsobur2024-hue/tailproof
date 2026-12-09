"""WS2 — deterministic policy validation (agent spec §3.1 D, §5.2).

Every proposed action is validated here, deterministically and
independently of the model, BEFORE execution:

- tool allowlist: only tools present in the registry may run.
  There is no shell, filesystem, database or unrestricted RPC
  tool in the registry, so the model cannot reach one.
- strict schemas: arguments must match the tool's declared
  JSON schema (required fields, types, no extra properties);
  mint arguments must validate as Solana mint addresses.
- budgets: the action must fit the remaining tool-call, action
  and time budgets (centrally enforced ceilings, see
  :mod:`backend.agent_budgets`).

A rejected action is never executed. Rejections are structured
(``code`` + ``reason``) so the runtime can replan, fall back, or
fail honestly instead of silently reinterpreting prose as an
instruction.
"""

from __future__ import annotations

from dataclasses import dataclass

PLAN_KEYS = frozenset({
    "plan_version", "objective_id", "reasoning_summary", "actions",
    "expected_evidence", "known_gaps", "stop_conditions",
    "planner", "planner_error",
    # Gap 3 (9 Dec 2026): a revised plan carries why it exists
    # and what it supersedes; stamped by the runtime, never by
    # the model. Allowlisted here so the LLM planner's internal
    # validation does not reject plans carrying them.
    "replan_reason", "revised_from",
})
ACTION_KEYS = frozenset({
    "action_id", "tool_name", "purpose", "arguments",
    "success_signal", "depends_on", "priority", "closes_gap",
})

_TYPE_NAMES = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "object": dict,
    "array": list,
}


@dataclass
class PolicyRejection(Exception):
    """A plan or action failed deterministic validation."""

    code: str
    reason: str

    def __str__(self) -> str:  # noqa: D105
        return f"{self.code}: {self.reason}"


def _validate_value(value, schema: dict, where: str) -> None:
    """Minimal strict JSON-schema check for tool arguments."""
    expected = schema.get("type")
    if expected is not None:
        python_type = _TYPE_NAMES.get(expected)
        if python_type is not None:
            if expected == "integer" and isinstance(value, bool):
                raise PolicyRejection(
                    "invalid_arguments",
                    f"{where} must be an integer",
                )
            if not isinstance(value, python_type):
                raise PolicyRejection(
                    "invalid_arguments",
                    f"{where} must be of type {expected}",
                )
    if expected == "string" and isinstance(value, str):
        min_length = schema.get("minLength")
        if min_length is not None and len(value) < min_length:
            raise PolicyRejection(
                "invalid_arguments",
                f"{where} is shorter than minLength {min_length}",
            )
    if "enum" in schema and value not in schema["enum"]:
        raise PolicyRejection(
            "invalid_arguments",
            f"{where} must be one of {list(schema['enum'])}",
        )


def validate_arguments(tool_name: str, arguments, parameters: dict) -> dict:
    """Validate ``arguments`` against a tool's JSON schema.

    Returns a cleaned copy (exactly the declared properties).
    Raises :class:`PolicyRejection` on any mismatch.
    """
    if not isinstance(arguments, dict):
        raise PolicyRejection(
            "invalid_arguments",
            f"arguments for {tool_name!r} must be an object",
        )
    if not isinstance(parameters, dict) or parameters.get("type") != "object":
        raise PolicyRejection(
            "invalid_arguments",
            f"tool {tool_name!r} has no object schema to validate against",
        )
    properties = parameters.get("properties") or {}
    required = parameters.get("required") or []
    for name in required:
        if name not in arguments or arguments[name] is None:
            raise PolicyRejection(
                "invalid_arguments",
                f"missing required argument {name!r} for tool {tool_name!r}",
            )
    if parameters.get("additionalProperties") is False:
        for name in arguments:
            if name not in properties:
                raise PolicyRejection(
                    "invalid_arguments",
                    f"unexpected argument {name!r} for tool {tool_name!r}",
                )
    cleaned: dict = {}
    for name, value in arguments.items():
        if name not in properties:
            continue
        _validate_value(value, properties[name], f"argument {name!r}")
        cleaned[name] = value
    # Address arguments are validated, not merely typed: a mint
    # that fails validation is rejected here, never executed.
    if "mint" in cleaned:
        from tailproof.service import validate_mint_address

        try:
            cleaned["mint"] = validate_mint_address(cleaned["mint"])
        except ValueError as exc:
            raise PolicyRejection(
                "invalid_arguments", f"invalid mint address: {exc}"
            )
    for name in ("investigation_id",):
        if name in cleaned and not str(cleaned[name]).strip():
            raise PolicyRejection(
                "invalid_arguments",
                f"argument {name!r} must be a non-empty string",
            )
    return cleaned


class PolicyValidator:
    """Deterministic gate between planner output and execution."""

    def __init__(self, registry: dict, *, budgets=None) -> None:
        self.registry = dict(registry)
        self.budgets = budgets

    def validate_action(self, action: dict) -> dict:
        """Validate one proposed action; return the cleaned action.

        Raises :class:`PolicyRejection` — the caller must not
        execute a rejected action.
        """
        if not isinstance(action, dict):
            raise PolicyRejection("invalid_plan", "action must be an object")
        unknown = set(action) - ACTION_KEYS
        if unknown:
            raise PolicyRejection(
                "invalid_plan",
                f"unknown action fields: {sorted(unknown)}",
            )
        tool_name = action.get("tool_name")
        if not isinstance(tool_name, str) or not tool_name:
            raise PolicyRejection(
                "invalid_plan", "action is missing 'tool_name'"
            )
        if tool_name not in self.registry:
            # The allowlist: an unknown tool name — including one
            # invented by the model or injected via tool output —
            # is rejected here and can never execute.
            raise PolicyRejection(
                "unknown_tool",
                f"tool {tool_name!r} is not registered",
            )
        arguments = action.get("arguments")
        if arguments is None:
            raise PolicyRejection(
                "invalid_arguments",
                f"action for {tool_name!r} is missing 'arguments'",
            )
        tool = self.registry[tool_name]
        cleaned_arguments = validate_arguments(
            tool_name, arguments, tool.parameters
        )
        if self.budgets is not None and not self.budgets.can_call_tool():
            raise PolicyRejection(
                "budget_exceeded",
                "no tool-call, action or time budget remains for "
                f"tool {tool_name!r}",
            )
        action_id = action.get("action_id")
        if not isinstance(action_id, str) or not action_id.strip():
            raise PolicyRejection(
                "invalid_plan", "action is missing 'action_id'"
            )
        return {
            "action_id": action_id,
            "tool_name": tool_name,
            "purpose": action.get("purpose") or "",
            "arguments": cleaned_arguments,
            "success_signal": action.get("success_signal") or "",
            "depends_on": list(action.get("depends_on") or []),
            "priority": action.get("priority") or "required",
            "closes_gap": action.get("closes_gap") or "",
        }

    def validate_plan(self, plan: dict) -> dict:
        """Validate a whole plan object; return the cleaned plan."""
        if not isinstance(plan, dict):
            raise PolicyRejection("invalid_plan", "plan must be an object")
        unknown = set(plan) - PLAN_KEYS
        if unknown:
            raise PolicyRejection(
                "invalid_plan",
                f"unknown plan fields: {sorted(unknown)}",
            )
        actions = plan.get("actions")
        if not isinstance(actions, list):
            raise PolicyRejection(
                "invalid_plan", "plan 'actions' must be a list"
            )
        cleaned_actions = [self.validate_action(a) for a in actions]
        return {
            "plan_version": plan.get("plan_version", 1),
            "objective_id": plan.get("objective_id", ""),
            "reasoning_summary": plan.get("reasoning_summary") or "",
            "actions": cleaned_actions,
            "expected_evidence": list(plan.get("expected_evidence") or []),
            "known_gaps": list(plan.get("known_gaps") or []),
            "stop_conditions": list(plan.get("stop_conditions") or []),
            "planner": plan.get("planner") or "unknown",
            "planner_error": plan.get("planner_error"),
            "replan_reason": plan.get("replan_reason"),
            "revised_from": plan.get("revised_from"),
        }
