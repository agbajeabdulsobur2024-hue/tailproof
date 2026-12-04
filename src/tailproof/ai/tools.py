"""Tool-calling loop over a provider.

The backend owns orchestration (which tools exist, what they do);
this helper is the small shared loop: ask the provider, execute
any tool calls it returns through ``execute_tool``, feed the
results back, and ask for a final answer. At most ``max_rounds``
tool-execution rounds run; if the model still wants tools after
that, the last reply is returned as-is so the loop always
terminates. Tool results are JSON-encoded into ``role: "tool"``
messages; the provider's own reply text is never treated as
evidence.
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
    max_rounds: int = 2,
) -> AssistantReply:
    """Run complete → execute tool calls → final answer.

    ``execute_tool`` receives each :class:`ToolCall` and returns
    its result (any JSON-serialisable value, or a string). One
    round is one ``complete`` that returns tool calls plus their
    execution; after ``max_rounds`` rounds a final ``complete``
    (with no further tool execution) produces the answer.
    """
    history = list(messages)
    reply = provider.complete(history, tools=tools)
    rounds = 0
    while reply.tool_calls and rounds < max_rounds:
        rounds += 1
        # OpenAI-compatible providers REQUIRE an id on every tool
        # call in the assistant message (Groq 400s without it:
        # "'messages.N.tool_calls.0.id' : property 'id' is
        # missing", observed live 4 Dec 2026), and the tool result
        # must carry the same id as tool_call_id. A provider that
        # returns no id (Gemini, mocks) gets a synthetic one,
        # unique per round + position, so the pair always matches.
        call_ids = [
            getattr(call, "id", "") or f"call_{rounds}_{index}"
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
        reply = provider.complete(history, tools=tools)
    return reply
