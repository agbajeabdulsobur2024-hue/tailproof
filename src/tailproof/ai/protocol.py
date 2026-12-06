"""The LLM provider protocol.

This is the contract the backend track codes against: every provider
— real or deterministic fallback — implements :class:`LLMProvider`.
Tools are described in the OpenAI function-calling shape
(``{"type": "function", "function": {"name": ..., "description": ...,
"parameters": {...}}}``); both providers speak that shape
natively, so no translation boundary is needed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

__all__ = [
    "AssistantReply",
    "LLMError",
    "LLMProvider",
    "NotConfigured",
    "PromptTooLargeError",
    "ToolCall",
]


@dataclass
class ToolCall:
    name: str
    arguments: dict
    # OpenAI-compatible providers return an id per tool call and
    # REQUIRE it back on the next round (the assistant message's
    # tool_calls entry and the tool result's tool_call_id must
    # carry it). Providers without native ids (mocks) leave it
    # empty; the tool loop synthesises one. Default keeps every
    # existing constructor working.
    id: str = ""


@dataclass
class AssistantReply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    provider: str = "deterministic-fallback"
    # D-V-1 (6 Dec 2026): True when the tool-calling loop stopped
    # with the model still wanting tools — the budget cut the turn
    # off. The caller discloses this on the reply; the flag itself
    # is never evidence, only a record that the answer may be
    # incomplete. Default False keeps every existing constructor
    # working.
    budget_truncated: bool = False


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


class PromptTooLargeError(LLMError):
    """The prompt itself exceeds the provider's token budget.

    Raised BEFORE any HTTP call is spent — by the provider's
    pre-flight estimate, or by the tool loop's per-turn cumulative
    budget. Never retryable by waiting (a 413 fails again on the
    same request) and never fixed by switching provider (the
    prompt is the problem, not the provider): the caller degrades
    to the deterministic fallback instead of retrying.
    """
