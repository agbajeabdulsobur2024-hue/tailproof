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
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .protocol import AssistantReply, LLMProvider, ToolCall

__all__ = ["complete_with_tools"]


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
    """
    history = list(messages)
    reply = provider.complete(history, tools=tools)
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
        for call, call_id in zip(reply.tool_calls, call_ids):
            result = execute_tool(call)
            content = (
                result
                if isinstance(result, str)
                else json.dumps(result, default=str)
            )
            history.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": content,
                }
            )
        executed += len(reply.tool_calls)
        reply = provider.complete(history, tools=tools)
    return reply
