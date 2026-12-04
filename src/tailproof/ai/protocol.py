"""The LLM provider protocol.

This is the contract the backend track codes against: every provider
— real or deterministic fallback — implements :class:`LLMProvider`.
Tools are described in the OpenAI function-calling shape
(``{"type": "function", "function": {"name": ..., "description": ...,
"parameters": {...}}}``); providers whose native API differs
(Gemini) translate that shape at the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

__all__ = [
    "AssistantReply",
    "LLMError",
    "LLMProvider",
    "NotConfigured",
    "ToolCall",
]


@dataclass
class ToolCall:
    name: str
    arguments: dict
    # OpenAI-compatible providers return an id per tool call and
    # REQUIRE it back on the next round (the assistant message's
    # tool_calls entry and the tool result's tool_call_id must
    # carry it). Providers without native ids (Gemini) leave it
    # empty; the tool loop synthesises one. Default keeps every
    # existing constructor working.
    id: str = ""


@dataclass
class AssistantReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    provider: str = "deterministic-fallback"


class LLMProvider(Protocol):
    name: str

    def complete(
        self, messages: list[dict], tools: list[dict] | None = None
    ) -> AssistantReply: ...


class NotConfigured(Exception):
    """A provider cannot run: its API key / env var is not set.

    The message names the missing key/env var; it never contains
    the key value (there is none to leak — this is raised exactly
    when no key was supplied).
    """


class LLMError(Exception):
    """A provider call failed (transport, HTTP error, bad response).

    The message describes the failure (status code, provider name)
    without ever including the API key.
    """
