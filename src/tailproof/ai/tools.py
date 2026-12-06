"""Tool-calling loop over a provider.

The backend owns orchestration (which tools exist, what they do);
this helper is the small shared loop: ask the provider, execute
any tool calls it returns through ``execute_tool``, feed the
results back, and ask for a final answer. At most
``max_tool_calls`` tool executions run, under the centrally
enforced budget discipline (see ``backend.agent_budgets``): the
old fixed two-round cap is gone, so a follow-up needing three or
more tools is no longer cut off, and a model that keeps asking
for tools is still bounded. If the model still wants tools after
the budget is spent, the last reply is returned as-is so the
loop always terminates; only executed calls are ever recorded
(the caller records executions, never the reply's raw list).
Tool results are JSON-encoded into ``role: "tool"`` messages;
the provider's own reply text is never treated as evidence.

Prompt-size budgeting (Groq 413, 6 Dec 2026): the deployed
follow-up turns failed because round 2 fed back a 21,646-char
``get_market_overview`` result on top of a round-1 prompt that
already carried the full pool inventory and the session history,
pushing the turn over Groq's 8,000 tokens/min ceiling. So this
loop bounds what it feeds back AND what it spends per turn:

- every tool result is truncated to ``MAX_TOOL_RESULT_CHARS``
  (the whole round's feedback to
  ``MAX_TOOL_RESULTS_CHARS_PER_ROUND``), with a marker stating
  how much was omitted — the model is never shown a silent
  partial result;
- before each ``complete`` the loop estimates the request's
  tokens and refuses to send it when the turn's cumulative
  estimate would exceed ``MAX_PROMPT_TOKENS_PER_TURN``. The
  refusal raises :class:`PromptTooLargeError` before any HTTP
  call is spent; the caller degrades to the deterministic
  fallback, which re-uses the full (untruncated) tool results
  already executed — nothing already collected is lost.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .budget import (
    MAX_PROMPT_TOKENS_PER_TURN,
    MAX_TOOL_RESULTS_CHARS_PER_ROUND,
    MAX_TOOL_RESULT_CHARS,
    estimate_prompt_tokens,
)
from .protocol import (
    AssistantReply,
    LLMProvider,
    PromptTooLargeError,
    ToolCall,
)

__all__ = ["complete_with_tools"]

# A tool result is never fed back below this many chars: the round
# fit below shrinks the longest results first but always leaves
# each result at least this much of its head, so the model still
# sees every tool it called return something substantive.
_MIN_TOOL_RESULT_CHARS = 500


def _fit_tool_contents(raw_contents: list[str]) -> list[str]:
    """Fit one round's tool results into the feedback budget.

    Each result is capped at ``MAX_TOOL_RESULT_CHARS``; the
    round's total is then capped at
    ``MAX_TOOL_RESULTS_CHARS_PER_ROUND`` by shrinking the longest
    results first (never below ``_MIN_TOOL_RESULT_CHARS`` each).
    A result that lost content carries a marker stating how much
    of the original was shown — never a silent partial result.
    """
    capped = [text[:MAX_TOOL_RESULT_CHARS] for text in raw_contents]
    total = sum(len(text) for text in capped)
    while total > MAX_TOOL_RESULTS_CHARS_PER_ROUND:
        longest = max(range(len(capped)), key=lambda i: len(capped[i]))
        if len(capped[longest]) <= _MIN_TOOL_RESULT_CHARS:
            break
        excess = total - MAX_TOOL_RESULTS_CHARS_PER_ROUND
        cut = min(excess, len(capped[longest]) - _MIN_TOOL_RESULT_CHARS)
        capped[longest] = capped[longest][:-cut]
        total -= cut
    fitted: list[str] = []
    for original, text in zip(raw_contents, capped):
        if len(text) < len(original):
            text += (
                "\n[tool result truncated: showing first "
                f"{len(text)} of {len(original)} chars]"
            )
        fitted.append(text)
    return fitted


def _call_within_turn_budget(
    provider: LLMProvider,
    history: list[dict],
    tools: list[dict] | None,
    spent_tokens: int,
) -> tuple[AssistantReply, int]:
    """One ``provider.complete``, refused when the turn is over budget.

    Groq's limit is per MINUTE, not per request: round 1 + round 2
    of one turn must fit together. ``spent_tokens`` is the
    estimated tokens of the requests already sent this turn; when
    this request would take the turn past
    ``MAX_PROMPT_TOKENS_PER_TURN`` the call is refused with
    :class:`PromptTooLargeError` BEFORE any HTTP is spent. The
    provider's own per-call pre-flight still applies inside
    ``complete`` for real providers.
    """
    estimate = estimate_prompt_tokens(history, tools)
    if spent_tokens + estimate > MAX_PROMPT_TOKENS_PER_TURN:
        raise PromptTooLargeError(
            f"prompt too large: this turn has already spent "
            f"~{spent_tokens} estimated tokens and the next "
            f"request needs ~{estimate} more, over the "
            f"{MAX_PROMPT_TOKENS_PER_TURN}-token per-turn budget "
            "(Groq free tier: 8,000 tokens/min)"
        )
    return provider.complete(history, tools=tools), spent_tokens + estimate


def complete_with_tools(
    provider: LLMProvider,
    messages: list[dict],
    tools: list[dict] | None,
    execute_tool: Callable[[ToolCall], Any],
    *,
    max_tool_calls: int = 6,
) -> AssistantReply:
    """Run complete → execute tool calls → final answer.

    ``execute_tool`` receives each :class:`ToolCall` and returns
    its result (any JSON-serialisable value, or a string). One
    round is one ``complete`` that returns tool calls plus their
    execution; the loop runs while the model returns tool calls
    and fewer than ``max_tool_calls`` have been executed. A round
    that would take the count past the budget is not executed at
    all (so no tool call is ever left without its result in the
    history); the last reply is then returned as-is, so the loop
    always terminates. The default budget (6) covers the
    investigation read set (market + liquidity + evidence) plus
    follow-up tools, and stays well under the runtime's system
    ceiling of 24 tool calls.

    D-V-1: when the loop stops with the model still wanting
    tools, the returned reply carries ``budget_truncated=True``
    (and the unexecuted calls stay on ``reply.tool_calls``) so
    the caller can disclose the cut-off on the response — the
    enforcement was always honest, the disclosure was missing.
    """
    history = list(messages)
    spent_tokens = 0
    reply, spent_tokens = _call_within_turn_budget(
        provider, history, tools, spent_tokens
    )
    executed = 0
    round_no = 0
    while reply.tool_calls and executed < max_tool_calls:
        # Enforce the budget strictly: a round that would exceed
        # it is skipped whole, so the history never carries a
        # tool call without its matching tool result.
        if executed + len(reply.tool_calls) > max_tool_calls:
            break
        round_no += 1
        # OpenAI-compatible providers REQUIRE an id on every tool
        # call in the assistant message (Groq 400s without it:
        # "'messages.N.tool_calls.0.id' : property 'id' is
        # missing", observed live 4 Dec 2026), and the tool result
        # must carry the same id as tool_call_id. A provider that
        # returns no id (mocks) gets a synthetic one,
        # unique per round + position, so the pair always matches.
        call_ids = [
            getattr(call, "id", "") or f"call_{round_no}_{index}"
            for index, call in enumerate(reply.tool_calls)
        ]
        assistant_message: dict = {"role": "assistant", "content": reply.text}
        serialised_calls = [
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments),
                },
            }
            for call, call_id in zip(reply.tool_calls, call_ids)
        ]
        if serialised_calls:
            assistant_message["tool_calls"] = serialised_calls
        history.append(assistant_message)
        raw_contents: list[str] = []
        for call in reply.tool_calls:
            result = execute_tool(call)
            content = (
                result
                if isinstance(result, str)
                else json.dumps(result, default=str)
            )
            raw_contents.append(content)
        # Fit the round's feedback into the per-round budget
        # BEFORE it joins the history: an unbounded tool result
        # (get_market_overview returned 21,646 chars for the 39
        # pools of the ABR investigation) is what pushed round 2
        # over Groq's per-minute ceiling on the deployment.
        fitted = _fit_tool_contents(raw_contents)
        for call, call_id, content in zip(
            reply.tool_calls, call_ids, fitted
        ):
            history.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": content,
                }
            )
        executed += len(reply.tool_calls)
        reply, spent_tokens = _call_within_turn_budget(
            provider, history, tools, spent_tokens
        )
    # D-V-1: the loop ended with the model still wanting tools —
    # either the budget is spent or the next round would exceed
    # it. Say so on the reply instead of returning a thin or
    # empty answer with no explanation. A reply with no pending
    # tool calls was not truncated.
    reply.budget_truncated = bool(reply.tool_calls)
    return reply
