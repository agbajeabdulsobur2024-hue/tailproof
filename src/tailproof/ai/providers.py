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

API keys — provider-specific env vars, generic fallback, selection
(see :func:`get_provider_chain` for the exact resolution order):

- Gemini reads ``GEMINI_API_KEY`` first, then ``LLM_API_KEY``.
- Groq reads ``GROQ_API_KEY`` first, then ``LLM_API_KEY``.
- OpenRouter reads ``OPENROUTER_API_KEY`` first, then ``LLM_API_KEY``.
- ``LLM_PROVIDER`` (``gemini`` | ``groq`` | ``openrouter``) selects
  one provider explicitly. When it is unset, a provider-specific
  key implies its provider. A bare ``LLM_API_KEY`` with no
  ``LLM_PROVIDER`` and no provider-specific key implies NO provider
  (it is a generic key, not a selector). Keys are never logged;
  only their presence (boolean) is ever reported.

GEMINI STOP (founder decision, 4 Dec 2026): Gemini is excluded
from :func:`get_provider_chain` — no Gemini call is made while
the stop stands, even when ``GEMINI_API_KEY`` is set (the live
Railway configuration sets it) or ``LLM_PROVIDER=gemini``. The
class remains for explicit construction and tests; a future
founder decision to revisit removes the gate in
``get_provider_chain``, not a rewrite.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .fallback import DeterministicFallback
from .protocol import AssistantReply, LLMError, NotConfigured, ToolCall

__all__ = [
    "GeminiProvider",
    "GroqProvider",
    "OpenRouterProvider",
    "get_provider",
    "get_provider_chain",
]

_TIMEOUT_SECONDS = 60

# Descriptive User-Agent sent on every outbound LLM request.
# Without one, urllib sends its default "Python-urllib/3.x".
# VERIFIED: the single authorised Groq call (4 Dec 2026) was rejected
# with HTTP 403 error 1010 at Cloudflare's edge before reaching
# Groq's API. SUSPECTED (not confirmed): that the missing descriptive
# User-Agent caused the rejection. The explanation is unproven until
# a call with this header succeeds.
_USER_AGENT = "Tailproof/1.0"

# Provider-specific key env vars, in resolution order per provider.
# The provider-specific name is tried first; LLM_API_KEY is the
# generic fallback. The live Railway configuration sets
# GEMINI_API_KEY only (no LLM_API_KEY), so Gemini must resolve
# from GEMINI_API_KEY alone — do not require LLM_API_KEY.
_PROVIDER_KEY_ENVS: dict[str, tuple[str, ...]] = {
    "gemini": ("GEMINI_API_KEY", "LLM_API_KEY"),
    "groq": ("GROQ_API_KEY", "LLM_API_KEY"),
    "openrouter": ("OPENROUTER_API_KEY", "LLM_API_KEY"),
}


def _resolve_key(*env_names: str) -> str:
    """First non-empty key among ``env_names``, or "".

    Reads env vars only; the value is returned to the caller for
    use as an HTTP header and is never logged.
    """
    for name in env_names:
        key = os.environ.get(name, "").strip()
        if key:
            return key
    return ""


def _require_key(
    api_key: str | None, *env_names: str, env_name: str = "LLM_API_KEY"
) -> str:
    """Resolve a key: explicit argument, then ``env_names`` in order.

    ``env_name`` names the missing variable in the error (the
    provider-specific name when ``env_names`` was given for it).
    The error never contains a key value — it is raised exactly
    when no key was supplied.
    """
    key = (api_key or "").strip() or _resolve_key(*env_names)
    if not key:
        raise NotConfigured(
            f"{env_name} is not set: no LLM API key is configured. "
            "Set the provider-specific key "
            f"({env_names[0] if env_names else env_name}) or "
            "LLM_API_KEY (and LLM_PROVIDER) in the environment; "
            "no key is obtained or stored by this code."
        )
    return key


def _post_json(url: str, payload: dict, headers: dict, *, provider: str) -> dict:
    """POST JSON and return the parsed response dict.

    Raises LLMError (never including any credential) on transport
    failure, non-2xx status, or a non-JSON response. A descriptive
    ``User-Agent`` is always sent (a caller-supplied one wins);
    the urllib default is never exposed on the wire.

    Rate limits (HTTP 429) are retried ONCE after the server's
    Retry-After (default 10s, capped at 30s): the Groq free tier
    allows 8,000 tokens/min, and a tool-calling turn sends two
    large rounds back-to-back, so round 2 routinely 429s even in
    isolation (observed live 4 Dec 2026: round 1 used 1,955
    tokens, round 2 requested 6,537 — over the minute budget).
    Without the retry the investigator could never complete a
    tool-calling turn live on the free tier; with it, the turn
    costs a few seconds of latency. A second 429 raises as before
    and the caller degrades to the deterministic fallback.
    """
    body = json.dumps(payload).encode("utf-8")
    headers = {"User-Agent": _USER_AGENT, **headers}

    def _build_request() -> urllib.request.Request:
        # A fresh Request per attempt: re-sending the same Request
        # object after an HTTPError failed live twice in a row
        # (remote end closed the connection without a response on
        # the retried request, 4 Dec 2026) — a fresh object removes
        # reuse as a suspect.
        return urllib.request.Request(
            url, data=body, headers=headers, method="POST"
        )

    try:
        with urllib.request.urlopen(
            _build_request(), timeout=_TIMEOUT_SECONDS
        ) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            wait = _retry_after_seconds(exc)
            if wait is not None:
                time.sleep(wait)
                try:
                    with urllib.request.urlopen(
                        _build_request(), timeout=_TIMEOUT_SECONDS
                    ) as resp:
                        raw = resp.read()
                except urllib.error.HTTPError as exc2:
                    raise _http_error(exc2, provider) from exc2
                except (urllib.error.URLError, TimeoutError, OSError) as exc2:
                    raise LLMError(
                        f"{provider} request failed: {exc2}"
                    ) from exc2
                return _parse_json_response(raw, provider)
            raise _http_error(exc, provider) from exc
        raise _http_error(exc, provider) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError(f"{provider} request failed: {exc}") from exc
    return _parse_json_response(raw, provider)


def _retry_after_seconds(exc: urllib.error.HTTPError) -> float | None:
    """Seconds to wait for a 429, from Retry-After (capped at 30s).

    A 2s margin is added: Groq's retry-after is a lower bound
    computed from its token-bucket refill, and a retry landing
    exactly on it 429d again live twice (4 Dec 2026, Q1/Q3 —
    210ms and 585ms waits). +2s buys ~266 tokens of headroom
    at the 8,000/min refill rate.
    """
    raw = None
    try:
        raw = exc.headers.get("Retry-After") if exc.headers else None
    except Exception:  # noqa: BLE001 - a malformed header means default
        raw = None
    try:
        wait = float(raw) if raw is not None else 10.0
    except (TypeError, ValueError):
        wait = 10.0
    if wait < 0:
        wait = 10.0
    return min(wait + 2.0, 30.0)


def _http_error(exc: urllib.error.HTTPError, provider: str) -> LLMError:
    detail = ""
    try:
        detail = exc.read().decode("utf-8", "replace")[:500]
    except Exception:
        detail = ""
    return LLMError(
        f"{provider} request failed with HTTP {exc.code}"
        + (f": {detail}" if detail else "")
    )


def _parse_json_response(raw: bytes, provider: str) -> dict:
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
    return ToolCall(
        name=str(name),
        arguments=arguments,
        id=str(raw.get("id") or ""),
    )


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
    _key_envs: tuple[str, ...] = ("LLM_API_KEY",)

    def __init__(self, *, api_key: str | None = None, model: str = "") -> None:
        self._api_key = _require_key(
            api_key, *self._key_envs, env_name=self._key_envs[0]
        )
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

    Free-tier model default: ``openai/gpt-oss-120b`` — the
    founder-approved live model (4 Dec 2026; the tested model).
    Endpoint: ``https://api.groq.com/openai/v1/chat/completions``.
    """

    name = "groq"
    _base_url = "https://api.groq.com/openai/v1"
    _default_model = "openai/gpt-oss-120b"
    _key_envs = _PROVIDER_KEY_ENVS["groq"]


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
    _key_envs = _PROVIDER_KEY_ENVS["openrouter"]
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


# Gemini's FunctionDeclaration parameters use the API's Schema
# resource, a select subset of OpenAPI 3.0 (ai.google.dev
# /api/generate-content, Resource: Schema, read 3 Dec 2026). Only
# these fields exist on that Schema. Anything else — notably
# ``additionalProperties``, which OpenAI-style tool schemas carry —
# is rejected with HTTP 400 INVALID_ARGUMENT ("Unknown name
# additionalProperties ...", observed live 3 Dec 2026 on every
# assistant turn). The sanitizer below is an allowlist applied at
# the Gemini boundary only; backend/tools.py stays the source of
# truth and Groq/OpenRouter keep the full schemas untouched.
_GEMINI_SCHEMA_FIELDS = frozenset(
    {
        "type",
        "format",
        "title",
        "description",
        "nullable",
        "enum",
        "items",
        "maxItems",
        "minItems",
        "properties",
        "required",
        "minProperties",
        "maxProperties",
        "minimum",
        "maximum",
        "minLength",
        "maxLength",
        "pattern",
        "example",
        "anyOf",
        "propertyOrdering",
        "default",
    }
)

# Schema.type is an enum (STRING, NUMBER, INTEGER, BOOLEAN, ARRAY,
# OBJECT, NULL). OpenAI-style schemas use lowercase names; normalise
# them at the boundary so a lowercase type cannot 400 after the
# field stripping. Unknown values pass through unchanged.
_GEMINI_TYPE_NAMES = {
    "string": "STRING",
    "number": "NUMBER",
    "integer": "INTEGER",
    "boolean": "BOOLEAN",
    "array": "ARRAY",
    "object": "OBJECT",
    "null": "NULL",
}


def _sanitize_gemini_schema(schema):
    """Return a copy of ``schema`` valid for Gemini declarations.

    Recursively drops every field the Gemini Schema resource does
    not define (``additionalProperties``, ``$ref``, ``oneOf``,
    ``allOf``, ``const``, ...) and upper-cases ``type`` values to
    the documented enum. The input dict is never mutated, so the
    shared tool definitions stay intact for other providers.
    Non-dict values pass through unchanged.
    """
    if not isinstance(schema, dict):
        return schema
    cleaned: dict = {}
    for key, value in schema.items():
        if key not in _GEMINI_SCHEMA_FIELDS:
            continue
        if key == "type" and isinstance(value, str):
            cleaned[key] = _GEMINI_TYPE_NAMES.get(value, value)
        elif key == "properties" and isinstance(value, dict):
            cleaned[key] = {
                name: _sanitize_gemini_schema(sub)
                for name, sub in value.items()
            }
        elif key == "items" and isinstance(value, dict):
            cleaned[key] = _sanitize_gemini_schema(value)
        elif key == "anyOf" and isinstance(value, list):
            cleaned[key] = [
                _sanitize_gemini_schema(sub) for sub in value
            ]
        else:
            cleaned[key] = value
    return cleaned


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
            declaration["parameters"] = _sanitize_gemini_schema(
                function["parameters"]
            )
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
    _key_envs = _PROVIDER_KEY_ENVS["gemini"]

    def __init__(self, *, api_key: str | None = None, model: str = "") -> None:
        self._api_key = _require_key(
            api_key, *self._key_envs, env_name=self._key_envs[0]
        )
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
# docs/LLM_PROVIDER_EVALUATION.md, except Groq: the founder's
# 4 Dec 2026 authorisation names ``openai/gpt-oss-120b`` (the
# tested model) as the live model, so the Groq default is 120b,
# not the eval doc's 20b. Override with LLM_MODEL.
# Canonical home of get_provider (D-27 synthesis fix): the backend
# brief's import path is `tailproof.ai.providers.get_provider`;
# `tailproof.ai.get_provider` re-exports it. Defined here, after the
# provider classes, because the mapping references them.
_PROVIDER_DEFAULTS: dict[str, tuple[type, str]] = {
    "gemini": (GeminiProvider, "gemini-3.8-flash"),
    "groq": (GroqProvider, "openai/gpt-oss-120b"),
    "openrouter": (OpenRouterProvider, "openrouter/free"),
}


def get_provider_chain() -> list:
    """Configured real providers, in try order: Groq (then OpenRouter
    only when explicitly selected).

    GEMINI STOP (founder decision, 4 Dec 2026): Gemini is EXCLUDED
    from the chain — after five consecutive deployed failures the
    founder stopped Gemini, and no more Gemini calls are made
    until a separate decision revisits it. The exclusion is
    absolute here: neither ``GEMINI_API_KEY`` alone nor an
    explicit ``LLM_PROVIDER=gemini`` puts Gemini in the chain.
    The ``GeminiProvider`` class itself remains (explicit
    construction and unit tests still work) so a future founder
    decision to revisit needs only this gate removed, not a
    rewrite. This supersedes D-25's "Gemini primary, Groq
    fallback" order for Gemini; the conflict is named here
    deliberately.

    Resolution order with Gemini stopped:

    - ``LLM_PROVIDER`` names one provider explicitly: that
      provider joins when its key resolves (provider-specific key
      first, ``LLM_API_KEY`` as generic fallback). ``gemini``
      selects nothing while stopped. ``groq`` / ``openrouter``
      select only themselves. An unknown name joins nothing.
    - ``LLM_PROVIDER`` unset: a provider-specific key implies its
      provider — ``GROQ_API_KEY`` present resolves to Groq.
      ``GEMINI_API_KEY`` alone resolves to nothing while Gemini
      is stopped. OpenRouter is never auto-selected (D-25 rules
      it out as a primary dependency).
    - A bare ``LLM_API_KEY`` with no ``LLM_PROVIDER`` and no
      provider-specific key implies NO provider: it is a generic
      key, not a selector. A missing key for a provider skips it
      cleanly — never an error, never a crash. This function never
      raises for a missing key.
    """
    selected = os.environ.get("LLM_PROVIDER", "").strip().lower()
    model_override = os.environ.get("LLM_MODEL", "").strip()
    chain: list = []

    def _add(name: str, *, generic_ok: bool) -> None:
        # Founder stop (4 Dec 2026): Gemini never joins the chain.
        if name == "gemini":
            return
        entry = _PROVIDER_DEFAULTS.get(name)
        if entry is None:
            return
        cls, default_model = entry
        envs = _PROVIDER_KEY_ENVS[name]
        key = _resolve_key(*envs) if generic_ok else _resolve_key(envs[0])
        if not key:
            return
        try:
            chain.append(
                cls(api_key=key, model=model_override or default_model)
            )
        except NotConfigured:
            return

    if selected == "gemini":
        _add("gemini", generic_ok=True)
        _add("groq", generic_ok=False)
    elif selected == "groq":
        _add("groq", generic_ok=True)
    elif selected == "openrouter":
        _add("openrouter", generic_ok=True)
    elif selected:
        return []  # Unknown provider name: no provider configured.
    else:
        _add("gemini", generic_ok=False)
        _add("groq", generic_ok=False)
    return chain


def get_provider() -> LLMProvider:
    """Return the first configured provider, or the deterministic fallback.

    The first entry of :func:`get_provider_chain` (Groq when its
    key resolves, else OpenRouter when explicitly selected).
    Gemini never joins the chain while the founder's 4 Dec 2026
    stop stands. Anything else — no env vars, an unknown name, a
    missing key — returns :class:`DeterministicFallback`. This
    function never raises for a missing key: an unconfigured LLM
    is a normal state, and the deterministic engine still returns
    its report. A bare ``LLM_API_KEY`` with no ``LLM_PROVIDER``
    and no provider-specific key returns the fallback: the generic
    key alone does not select a provider.
    """
    chain = get_provider_chain()
    return chain[0] if chain else DeterministicFallback()
