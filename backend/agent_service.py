"""WS2 — agent service: the shared entry point for agent tasks.

This is the seam WS6 will wire interfaces to (web, Telegram,
API, MCP): create an agent task from a natural-language
objective, and run claimed tasks through the autonomous runtime.
No HTTP routes live here — routes are WS6 scope, and public
exposure stays gated on founder decision 6 (authenticated,
tenant-isolated access).

Usage::

    service = TaskService(store)
    runtime = build_runtime(service, store, start_investigation)
    task = submit_objective(service, "Investigate <mint> ...",
                            owner="web:anonymous")
    outcome = runtime.run_next("worker-1")
"""

from __future__ import annotations

from backend.agent_budgets import resolve_budgets
from backend.agent_objective import interpret_objective
from backend.agent_planner import DeterministicPlanner, LLMPlanner
from backend.agent_runtime import AgentRuntime
from backend.tools import build_tools


def submit_objective(
    service,
    request: str,
    owner: str,
    *,
    success_criteria: list | None = None,
    constraints: dict | None = None,
    budgets: dict | None = None,
    requested_output: str | None = None,
    source: str | None = None,
    idempotency_key: str | None = None,
    subject: dict | None = None,
) -> dict:
    """Create a WS1 task from a natural-language objective.

    The objective is interpreted deterministically first, so the
    stored task already carries a validated subject, success
    criteria and ceiling-clamped budgets. A request that needs
    input (no mint / ambiguous symbol) still creates the task:
    the runtime parks it as ``needs_user_input`` on its first
    run, with the reason on the result. An unsupported request
    (not a token investigation at all) also creates the task;
    the runtime fails it with a clear error. Nothing is guessed.

    ``subject`` (G2): an explicit subject — e.g. the mint a
    follow-up is about when the request text does not repeat it.
    ``interpret_objective`` prefers the subject's mint over one
    extracted from the text. Omitted, the mint comes from the
    request text alone (existing behaviour, unchanged).
    """
    # Interpret once for the stored subject/budgets; the runtime
    # re-interprets from the same inputs on its first run, so the
    # two can never drift apart.
    interpreted = interpret_objective(
        request,
        objective_id="pending",
        subject=dict(subject or {}),
        success_criteria=success_criteria,
        constraints=constraints,
        budgets=budgets,
        requested_output=requested_output,
    )
    resolved = resolve_budgets(budgets, constraints)
    subject = {"kind": "token_investigation", "mint": interpreted.mint}
    return service.create_task(
        request,
        owner,
        subject,
        success_criteria=[
            c["description"]
            for c in interpreted.success_criteria
        ],
        constraints=dict(constraints or {}),
        budgets={
            key: resolved[key]
            for key in ("max_actions", "max_tool_calls", "max_seconds")
        },
        requested_output=interpreted.requested_output,
        source=source,
        idempotency_key=idempotency_key,
    )


def build_runtime(service, store, start_investigation, *,
                  planner=None, clock=None, sleep_fn=None,
                  poll_interval_s: float = 2.0) -> AgentRuntime:
    """Build the runtime over a store and an investigation starter.

    The planner resolves through the existing provider chain
    (Groq when configured; Gemini stays hard-excluded by
    ``tailproof.ai.providers``). With no provider configured the
    deterministic planner runs — the runtime works with no LLM
    at all. An explicitly passed planner wins.
    """
    tools = build_tools(store, start_investigation)
    if planner is None:
        from tailproof.ai.fallback import DeterministicFallback
        from tailproof.ai.providers import get_provider

        provider = get_provider()
        if isinstance(provider, DeterministicFallback):
            planner = DeterministicPlanner()
        else:
            planner = LLMPlanner(provider)
    return AgentRuntime(
        service, tools, planner=planner, clock=clock,
        sleep_fn=sleep_fn, poll_interval_s=poll_interval_s,
    )
