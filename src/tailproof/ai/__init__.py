"""Provider abstraction for Tailproof's AI layer (Stage 2, P0).

The deterministic intelligence engine (``tailproof.service``) is the
source of market truth and works without any LLM. This package is the
conversational layer on top of it: it turns an investigation report
into plain language, and — when a provider is configured — lets an LLM
call registered backend tools.

Rules (blueprint §6–§7, brief §8; founder decision 3 Dec 2026):
primary provider Gemini (an available Flash model with reliable
function calling), fallback Groq (speed + OpenAI-compatible API,
subject to separate testing), OpenRouter not a primary
dependency. No live AI integration yet — integration comes after
the web app (sequencing step 4); this package is evaluation +
abstraction only, ready so step 4 is a wiring step.

- One provider at a time, behind this protocol, so the model can be
  swapped without rebuilding the AI layer.
- No paid fallback, no billing activation. Providers are inert
  without keys; a missing key is a normal state, never an exception
  from :func:`get_provider`.
- API keys come from the environment only and are never logged.
- The LLM never invents market facts: tool results and the report
  JSON are the only evidence it may explain. When no LLM is
  configured, :class:`DeterministicFallback` summarises the report
  deterministically and says so plainly.
"""

from __future__ import annotations

from .fallback import DeterministicFallback
from .protocol import (
    AssistantReply,
    LLMError,
    LLMProvider,
    NotConfigured,
    ToolCall,
)
from .providers import (
    GeminiProvider,
    GroqProvider,
    OpenRouterProvider,
    get_provider,
    get_provider_chain,
)

__all__ = [
    "AssistantReply",
    "DeterministicFallback",
    "GeminiProvider",
    "GroqProvider",
    "LLMError",
    "LLMProvider",
    "NotConfigured",
    "OpenRouterProvider",
    "ToolCall",
    "complete_with_tools",
    "get_provider",
    "get_provider_chain",
]

def __getattr__(name: str):  # lazy: keeps the import cheap, no cycles
    if name == "complete_with_tools":
        from .tools import complete_with_tools

        return complete_with_tools
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
