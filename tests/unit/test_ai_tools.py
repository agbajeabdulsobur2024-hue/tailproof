"""Tool-loop tests (no LLM, no live calls).

Regression (live Groq 400, 4 Dec 2026): the loop re-sent the
model's tool calls without an ``id`` and the tool results
without a ``tool_call_id``. Groq rejected the second round:
"'messages.N.tool_calls.0.id' : property 'id' is missing".
Every tool call the loop re-sends must carry an id, and every
tool result must carry the same id as tool_call_id — whether
the provider supplied the id or the loop synthesised one.
"""

from __future__ import annotations

import json

from tailproof.ai.protocol import AssistantReply, ToolCall
from tailproof.ai.tools import complete_with_tools


class _ScriptedProvider:
    """Returns a tool call on the first complete, then a final text.

    ``first_id`` is the id on the returned tool call ("" means the
    provider supplied none, e.g. Gemini / a mock).
    """

    def __init__(self, first_id=""):
        self.name = "fake-llm"
        self.calls = 0
        self.seen: list[list[dict]] = []
        self._first_id = first_id

    def complete(self, messages, tools=None):
        self.calls += 1
        self.seen.append(list(messages))
        if self.calls == 1:
            return AssistantReply(
                text="",
                tool_calls=[
                    ToolCall(
                        name="get_market_overview",
                        arguments={"investigation_id": "a" * 32},
                        id=self._first_id,
                    )
                ],
                provider=self.name,
            )
        return AssistantReply(
            text="The market overview is in.", provider=self.name
        )


def test_loop_preserves_provider_supplied_tool_call_id():
    provider = _ScriptedProvider(first_id="call_abc123")
    executed: list[ToolCall] = []

    def execute_tool(call):
        executed.append(call)
        return {"mint": "MINT", "market": []}

    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "What is the volume?"}],
        tools=None,
        execute_tool=execute_tool,
    )
    assert reply.text == "The market overview is in."
    assert len(executed) == 1
    second_round = provider.seen[1]
    assistant_msg = next(
        m for m in second_round if m.get("role") == "assistant"
    )
    assert assistant_msg["tool_calls"][0]["id"] == "call_abc123"
    tool_msg = next(m for m in second_round if m.get("role") == "tool")
    assert tool_msg["tool_call_id"] == "call_abc123"
    assert json.loads(tool_msg["content"])["mint"] == "MINT"


def test_loop_synthesises_id_when_provider_supplies_none():
    provider = _ScriptedProvider(first_id="")

    def execute_tool(call):
        return {"mint": "MINT", "market": []}

    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "What is the volume?"}],
        tools=None,
        execute_tool=execute_tool,
    )
    assert reply.text == "The market overview is in."
    second_round = provider.seen[1]
    assistant_msg = next(
        m for m in second_round if m.get("role") == "assistant"
    )
    call_id = assistant_msg["tool_calls"][0]["id"]
    assert call_id  # non-empty synthetic id
    tool_msg = next(m for m in second_round if m.get("role") == "tool")
    assert tool_msg["tool_call_id"] == call_id


def test_loop_returns_final_reply_when_no_tool_calls():
    class _AnsweringProvider:
        name = "fake-llm"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            return AssistantReply(
                text="No tools needed.", provider=self.name
            )

    provider = _AnsweringProvider()

    def execute_tool(call):  # pragma: no cover - never called
        raise AssertionError("no tool should execute")

    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "Hello."}],
        tools=None,
        execute_tool=execute_tool,
    )
    assert provider.calls == 1
    assert reply.text == "No tools needed."
