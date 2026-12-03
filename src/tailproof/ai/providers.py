"""HTTP LLM providers: Gemini, Groq, OpenRouter.

Stdlib only (``urllib``). Each provider is inert without a key:
constructing one with no key raises :class:`NotConfigured` naming
the missing env var. Keys come from the environment (or an explicit
constructor argument, used by tests with fake keys) and are sent
only in the ``Authorization`` / ``x-goog-api-key`` header — never
in a URL, never in an error message, never logged.

Request/response shapes (verified against each provider's docs,
see docs/LLM_PROVIDER_EVALUATION.md):

- Groq and OpenRouter speak the OpenAI chat-completions shape:
  ``POST {base}/chat/completions`` with ``model``, ``messages``
  (``role``/``content``) and ``tools`` in OpenAI function form;
  replies carry ``choices[0].message.content`` and
  ``message.tool_calls[].function.{name, arguments}`` (arguments a
  JSON string).
- Gemini speaks its own shape: ``POST
  https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent``
  with ``contents`` (``role``/``parts``), an optional
  ``systemInstruction``, and ``tools: [{functionDeclarations}]``;
  replies carry ``candidates[0].content.parts`` with ``text`` or
  ``functionCall {name, args}`` parts.

Tools arrive in the OpenAI function shape and are translated to
Gemini's ``functionDeclarations`` at the boundary. A tool call
whose arguments are not valid JSON is returned with empty
arguments rather than raising — the backend validates tool calls
before executing them.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .fallback import DeterministicFallback
from .protocol import AssistantReply, LLMError, NotConfigured, ToolCall

__all__ = [
    "GeminiProvider",
    "GroqProvider",
    "OpenRouterProvider",
    "get_provider",
]

_TIMEOUT_SECONDS = 60


def _require_key(api_key: str | None, env_name: str) -> str:
    key = (api_key or os.environ.get("LLM_API_KEY") or "").strip()
    if not key:
        raise NotConfigured(
            f"{env_name} is not set: no LLM API key is configured. "
            "Set LLM_API_KEY (and LLM_PROVIDER) in the environment; "
            "no key is obtained or stored by this code."
        )
    return key


def _post_json(url: str, payload: dict, headers: dict, *, provider: str) -> dict:
    """POST JSON and return the parsed response dict.

    Raises LLMError (never including any credential) on transport
    failure, non-2xx status, or a non-JSON response.
    """
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:
            detail = ""
        raise LLMError(
            f"{provider} request failed with HTTP {exc.code}"
            + (f": {detail}" if detail else "")
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError(f"{provider} request failed: {exc}") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LLMError(f"{provider} returned a non-JSON response") from exc
    if not isinstance(parsed, dict):
        raise LLMError(f"{provider} returned an unexpected response shape")
    if parsed.get("error"):
        raise LLMError(f"{provider} returned an error: {parsed['error']}")
    return parsed


def _parse_openai_tool_call(raw: dict) -> ToolCall | None:
    function = raw.get("function") or {}
    name = function.get("name")
    if not name:
        return None
    arguments = function.get("arguments") or {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            arguments = {}
    if not isinstance(arguments, dict):
        arguments = {}
    return ToolCall(name=str(name), arguments=arguments)


def _parse_openai_reply(data: dict, *, provider: str) -> AssistantReply:
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise LLMError(f"{provider} returned no choices")
    message = choices[0].get("message") or {}
    text = message.get("content") or ""
    if not isinstance(text, str):
        text = ""
    tool_calls = [
        call
        for raw in (message.get("tool_calls") or [])
        if isinstance(raw, dict) and (call := _parse_openai_tool_call(raw))
    ]
    usage = data.get("usage") or {}
    return AssistantReply(
        text=text,
        tool_calls=tool_calls,
        usage=usage if isinstance(usage, dict) else {},
        provider=provider,
    )


def _openai_tools(tools: list[dict] | None) -> list[dict] | None:
    if not tools:
        return None
    return [t for t in tools if isinstance(t, dict)]


class _OpenAICompatibleProvider:
    """Shared chat-completions handling for Groq and OpenRouter."""

    name: str = "openai-compatible"
    _base_url: str = ""
    _extra_headers: dict = {}
    _default_model: str = ""

    def __init__(self, *, api_key: str | None = None, model: str = "") -> None:
        self._api_key = _require_key(api_key, "LLM_API_KEY")
        self.model = model or self._default_model

    def complete(
        self, messages: list[dict], tools: list[dict] | None = None
    ) -> AssistantReply:
        payload: dict = {"model": self.model, "messages": list(messages)}
        openai_tools = _openai_tools(tools)
        if openai_tools:
            payload["tools"] = openai_tools
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }
        data = _post_json(
            f"{self._base_url}/chat/completions",
            payload,
            headers,
            provider=self.name,
        )
        return _parse_openai_reply(data, provider=self.name)


class GroqProvider(_OpenAICompatibleProvider):
    """Groq Cloud chat completions (OpenAI-compatible).

    Free-tier model default: ``openai/gpt-oss-20b``. Endpoint:
    ``https://api.groq.com/openai/v1/chat/completions``.
    """

    name = "groq"
    _base_url = "https://api.groq.com/openai/v1"
    _default_model = "openai/gpt-oss-20b"


class OpenRouterProvider(_OpenAICompatibleProvider):
    """OpenRouter chat completions (OpenAI-compatible).

    Default model is the ``openrouter/free`` router, which picks a
    free model per request. Endpoint:
    ``https://openrouter.ai/api/v1/chat/completions``. The
    ``HTTP-Referer``/``X-Title`` headers identify the app, as
    OpenRouter's docs request; they carry no credential.
    """

    name = "openrouter"
    _base_url = "https://openrouter.ai/api/v1"
    _default_model = "openrouter/free"
    _extra_headers = {
        "HTTP-Referer": "https://github.com/agbajeabdulsobur2024-hue/tailproof",
        "X-Title": "Tailproof",
    }


def _gemini_contents(messages: list[dict]) -> tuple[dict | None, list[dict]]:
    """Split messages into a Gemini systemInstruction + contents.

    Gemini roles are ``user``/``model`` (system goes in
    ``systemInstruction``; ``assistant`` maps to ``model``). Tool
    result messages (``role == "tool"``) are passed through as
    user text naming the tool, because this layer does not keep
    Gemini-native function-response parts.
    """
    system_parts: list[dict] = []
    contents: list[dict] = []
    for message in messages:
        role = message.get("role", "user")
        content = message.get("content", "")
        if isinstance(content, dict):
            content = json.dumps(content)
        content = "" if content is None else str(content)
        if role == "system":
            system_parts.append({"text": content})
        elif role == "assistant":
            parts: list[dict] = []
            if content:
                parts.append({"text": content})
            for call in message.get("tool_calls") or []:
                if isinstance(call, dict):
                    fn = call.get("function") or {}
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args) if args.strip() else {}
                        except json.JSONDecodeError:
                            args = {}
                    parts.append(
                        {
                            "functionCall": {
                                "name": fn.get("name", ""),
                                "args": args if isinstance(args, dict) else {},
                            }
                        }
                    )
            if parts:
                contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            name = message.get("name", "tool")
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {"text": f"Tool result from {name}: {content}"}
                    ],
                }
            )
        else:
            contents.append({"role": "user", "parts": [{"text": content}]})
    system = (
        {"parts": system_parts} if system_parts else None
    )
    return system, contents


def _gemini_tools(tools: list[dict] | None) -> list[dict] | None:
    if not tools:
        return None
    declarations: list[dict] = []
    for tool in tools:
        function = tool.get("function") or tool
        if not isinstance(function, dict) or not function.get("name"):
            continue
        declaration: dict = {"name": function["name"]}
        if function.get("description"):
            declaration["description"] = function["description"]
        if function.get("parameters"):
            declaration["parameters"] = function["parameters"]
        declarations.append(declaration)
    if not declarations:
        return None
    return [{"functionDeclarations": declarations}]


class GeminiProvider:
    """Google Gemini Developer API (``generateContent``).

    Default model: ``gemini-3.8-flash`` (free tier: free of charge
    for input and output; see docs/LLM_PROVIDER_EVALUATION.md).
    The key is sent in the ``x-goog-api-key`` header, never in
    the URL.
    """

    name = "gemini"

    def __init__(self, *, api_key: str | None = None, model: str = "") -> None:
        self._api_key = _require_key(api_key, "LLM_API_KEY")
        self.model = model or "gemini-3.8-flash"

    def complete(
        self, messages: list[dict], tools: list[dict] | None = None
    ) -> AssistantReply:
        system, contents = _gemini_contents(messages)
        payload: dict = {"contents": contents}
        if system is not None:
            payload["systemInstruction"] = system
        gemini_tools = _gemini_tools(tools)
        if gemini_tools:
            payload["tools"] = gemini_tools
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        data = _post_json(
            url,
            payload,
            {
                "x-goog-api-key": self._api_key,
                "Content-Type": "application/json",
            },
            provider=self.name,
        )
        candidates = data.get("candidates") or []
        if not candidates or not isinstance(candidates[0], dict):
            raise LLMError("gemini returned no candidates")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            if isinstance(part.get("text"), str):
                text_parts.append(part["text"])
            call = part.get("functionCall")
            if isinstance(call, dict) and call.get("name"):
                args = call.get("args") or {}
                tool_calls.append(
                    ToolCall(
                        name=str(call["name"]),
                        arguments=args if isinstance(args, dict) else {},
                    )
                )
        usage = data.get("usageMetadata") or {}
        return AssistantReply(
            text="".join(text_parts),
            tool_calls=tool_calls,
            usage=usage if isinstance(usage, dict) else {},
            provider=self.name,
        )


# Provider name (LLM_PROVIDER) -> (provider class, default model).
# Defaults are the free-tier models named in
# docs/LLM_PROVIDER_EVALUATION.md; override with LLM_MODEL.
# Canonical home of get_provider (D-27 synthesis fix): the backend
# brief's import path is `tailproof.ai.providers.get_provider`;
# `tailproof.ai.get_provider` re-exports it. Defined here, after the
# provider classes, because the mapping references them.
_PROVIDER_DEFAULTS: dict[str, tuple[type, str]] = {
    "gemini": (GeminiProvider, "gemini-3.8-flash"),
    "groq": (GroqProvider, "openai/gpt-oss-20b"),
    "openrouter": (OpenRouterProvider, "openrouter/free"),
}


def get_provider() -> LLMProvider:
    """Return the configured provider, or the deterministic fallback.

    The provider is configured when ``LLM_PROVIDER`` names a known
    provider (``gemini`` | ``groq`` | ``openrouter``) AND
    ``LLM_API_KEY`` is set. Anything else — no env vars, an unknown
    name, a missing key — returns :class:`DeterministicFallback`.
    This function never raises for a missing key: an unconfigured
    LLM is a normal state, and the deterministic engine still
    returns its report.
    """
    name = os.environ.get("LLM_PROVIDER", "").strip().lower()
    key = os.environ.get("LLM_API_KEY", "").strip()
    entry = _PROVIDER_DEFAULTS.get(name)
    if entry is None or not key:
        return DeterministicFallback()
    cls, default_model = entry
    model = os.environ.get("LLM_MODEL", "").strip() or default_model
    try:
        return cls(api_key=key, model=model)
    except NotConfigured:
        return DeterministicFallback()
