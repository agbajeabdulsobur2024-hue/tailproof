"""HTTP LLM providers: Groq and OpenRouter.

Stdlib only (``urllib``). Each provider is inert without a key:
constructing one with no key raises :class:`NotConfigured` naming
the missing env var. Keys come from the environment (or an explicit
constructor argument, used by tests with fake keys) and are sent
only in the ``Authorization`` header — never in a URL, never in an
error message, never logged.

Request/response shape (verified against each provider's docs,
see docs/LLM_PROVIDER_EVALUATION.md):

- Groq and OpenRouter speak the OpenAI chat-completions shape:
  ``POST {base}/chat/completions`` with ``model``, ``messages``
  (``role``/``content``) and ``tools`` in OpenAI function form;
  replies carry ``choices[0].message.content`` and
  ``message.tool_calls[].function.{name, arguments}`` (arguments a
  JSON string).

Tools arrive in the OpenAI function shape. A tool call whose
arguments are not valid JSON is returned with empty arguments
rather than raising — the backend validates tool calls before
executing them.

API keys — provider-specific env vars, generic fallback, selection
(see :func:`get_provider_chain` for the exact resolution order):

- Groq reads ``GROQ_API_KEY`` first, then ``LLM_API_KEY``.
- OpenRouter reads ``OPENROUTER_API_KEY`` first, then ``LLM_API_KEY``.
- ``LLM_PROVIDER`` (``groq`` | ``openrouter``) selects one
  provider explicitly. When it is unset, a provider-specific key
  implies its provider. A bare ``LLM_API_KEY`` with no
  ``LLM_PROVIDER`` and no provider-specific key implies NO provider
  (it is a generic key, not a selector). Keys are never logged;
  only their presence (boolean) is ever reported.

GEMINI HARD-EXCLUDED (founder decision, 6 Dec 2026): Gemini was
stopped 4 Dec 2026 after five consecutive deployed failures and
is now hard-excluded — the provider code was REMOVED from this
module, not gated. ``LLM_PROVIDER=gemini`` and ``GEMINI_API_KEY``
select nothing and resolve to nothing. Re-adding Gemini would
require a new founder decision and new code, not a gate flip.
This supersedes D-25's "Gemini primary, Groq fallback" order;
the conflict is named here deliberately.

Usage tracking and health checks (Stage 2, 6 Dec 2026): every
``complete()`` call records per-provider usage (requests, tokens,
errors, rate-limit hits) in a module-level tracker — see
:func:`get_usage_snapshot`. :func:`check_provider_health` probes
``GET {base}/models`` (a metadata call: no chat tokens, no
investigation cost) and :func:`get_llm_health` reports the chain
with cached health + usage for ``GET /api/llm/health``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone

from .budget import (
    MAX_PROMPT_TOKENS_PER_CALL,
    estimate_prompt_tokens,
)
from .fallback import DeterministicFallback
from .protocol import (
    AssistantReply,
    LLMError,
    NotConfigured,
    PromptTooLargeError,
    ToolCall,
)

__all__ = [
    "GroqProvider",
    "OpenRouterProvider",
    "check_provider_health",
    "get_last_provider_error",
    "get_llm_health",
    "get_provider",
    "get_provider_chain",
    "get_recent_provider_errors",
    "get_usage_snapshot",
    "reset_health_cache",
    "reset_provider_errors",
    "reset_usage",
]

logger = logging.getLogger("tailproof.ai.providers")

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
# generic fallback.
_PROVIDER_KEY_ENVS: dict[str, tuple[str, ...]] = {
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


# -- usage tracking ---------------------------------------------------------
# Module-level, per-provider counters (Stage 2, 6 Dec 2026). The
# assistant rebuilds provider instances per turn, so per-instance
# counters would be lost; the module-level tracker survives across
# turns in the same process. It records only counts and token
# totals — never prompts, replies, or key values. Reset by
# :func:`reset_usage` (tests). Read by :func:`get_usage_snapshot`
# (``GET /api/llm/health``).

_USAGE: dict[str, dict] = {}


def _usage_entry(name: str) -> dict:
    return _USAGE.setdefault(
        name,
        {
            "requests": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "errors": 0,
            "rate_limit_hits": 0,
            "too_large_hits": 0,
            "health_checks": 0,
            "last_error": None,
            # Structured detail of the latest failure (see the
            # provider-error-detail section below): set by
            # ``_capture_error`` independently of the counters, so
            # a failure whose detail was captured at the call site
            # is visible here even when the counters were not
            # incremented for it (e.g. a 200 with no choices).
            "last_error_detail": None,
            "last_call_at": None,
        },
    )


def _record(
    name: str,
    *,
    usage: dict | None = None,
    error: str | None = None,
    rate_limited: bool = False,
    too_large: bool = False,
    health_check: bool = False,
    count_request: bool = True,
) -> None:
    """Record one provider event in the usage tracker.

    A health check is not a chat request: it increments only
    ``health_checks`` (and ``errors`` when it failed), never
    ``requests`` or token totals. A rate-limit hit mid-call is
    not a separate request either: the 429 branch records it
    with ``count_request=False`` so one logical call that 429d
    and retried still counts as one request. A too-large hit
    (HTTP 413, or a pre-flight refusal) is likewise recorded
    with ``count_request=False`` when no request was sent, and
    always increments ``too_large_hits`` so GET /api/llm/health
    surfaces prompt-size failures distinctly from rate limits.
    ``last_error`` keeps 500 chars: Groq's 413 body puts the
    diagnostic tail ("Limit 8000, Requested 9521 …") past the old
    200-char clip, so the health endpoint cut it off. It is also
    sanitised (see :func:`_sanitize_detail`): the raw exception
    string can carry a secret-bearing body, and ``last_error`` is
    surfaced on GET /api/llm/health next to the already-redacted
    ``last_error_detail``.
    """
    entry = _usage_entry(name)
    if count_request and not health_check:
        entry["requests"] += 1
    entry["last_call_at"] = time.time()
    if usage:
        prompt = usage.get("prompt_tokens") or 0
        completion = usage.get("completion_tokens") or 0
        total = usage.get("total_tokens") or (prompt + completion)
        try:
            entry["prompt_tokens"] += int(prompt)
            entry["completion_tokens"] += int(completion)
            entry["total_tokens"] += int(total)
        except (TypeError, ValueError):
            pass
    if error:
        entry["errors"] += 1
        entry["last_error"] = _sanitize_detail(str(error))
    if rate_limited:
        entry["rate_limit_hits"] += 1
    if too_large:
        entry["too_large_hits"] += 1
    if health_check:
        entry["health_checks"] += 1


def _usage_copy(entry: dict) -> dict:
    """Copy one usage entry, including the nested error detail."""
    return {
        key: (dict(value) if isinstance(value, dict) else value)
        for key, value in entry.items()
    }


def get_usage_snapshot() -> dict[str, dict]:
    """Per-provider usage counters (a copy; keys never included).

    The ``last_error_detail`` dict (when set) is copied too, so
    mutating a snapshot cannot corrupt the tracker's record.
    """
    return {name: _usage_copy(entry) for name, entry in _USAGE.items()}


def reset_usage() -> None:
    """Clear all usage counters (tests)."""
    _USAGE.clear()


def reset_health_cache() -> None:
    """Clear the cached health probes (tests)."""
    _HEALTH_CACHE.clear()


# -- provider error detail --------------------------------------------------
# Groq failure forensics (9 Dec 2026): when a provider call fails,
# the cause used to be unrecoverable — the assistant degraded to
# the deterministic fallback with ``provider_failed`` and the only
# surviving trace was the exception string in one log line, with
# no HTTP status, no error type, no timestamp, and (for a 200
# carrying an error payload, an empty choices list, or a non-JSON
# body) no body at all. Every failure site in this module now
# captures a structured, bounded detail record:
# ``{provider, error_type, status, message, at}``.
#
# - ``status`` is the HTTP status when the provider answered with
#   one, else None (transport failure, timeout, local refusal).
# - ``message`` is the first 500 chars of the error body /
#   exception text, sanitised (see :func:`_sanitize_detail`).
# - ``at`` is the UTC ISO-8601 timestamp of the failure.
#
# The record is kept three ways, all logging-only (no fallback,
# retry, validator, or user-facing change):
#
# 1. Attached to the raised exception as
#    ``provider_error_detail``, so the caller (``backend.assistant``)
#    can log it with the ``assistant_provider_failed`` event and
#    store it on the transcript record — the detail travels with
#    the exact failure, never a stale record from an earlier turn.
# 2. In a bounded in-memory ring (last 20, all providers) readable
#    via :func:`get_recent_provider_errors` — a later
#    investigation can read what the last failures actually were.
# 3. As ``last_error_detail`` on the provider's usage entry, so
#    ``GET /api/llm/health`` surfaces the latest failure next to
#    the existing ``last_error`` string.
#
# Nothing captured here ever includes an API key, an
# ``Authorization`` header, or a request payload: only the
# provider's error body / exception text, truncated and redacted
# (see :func:`_sanitize_detail`).

_ERROR_DETAIL_MAX_CHARS = 500
_RECENT_ERRORS_MAX = 20

_SECRET_PATTERNS: tuple[tuple[re.Pattern, str], ...] = (
    # "Bearer <token>" — an Authorization header value echoed in
    # an error body or exception text.
    (re.compile(r"Bearer\s+\S+", re.IGNORECASE), "Bearer [REDACTED]"),
    # Groq/OpenAI-style keys ("sk-...") anywhere in captured text.
    (re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), "[REDACTED]"),
    # An api_key value echoed in an error body, in any of its
    # spellings: JSON ("api_key": "..."), equals/colon forms,
    # space-separated free text (api_key "..."), and the
    # backslash-escaped JSON that json.dumps produces when an
    # api_key value is nested inside a 200 error payload's
    # message string (\"api_key\": \"...\"). The separator is
    # optional (space-only counts) and a backslash may precede
    # either quote; without both, a nested or free-text api_key
    # value leaks verbatim (D4, 9 Dec 2026).
    (
        re.compile(
            r"(\\?[\"']?api[_-]?key\\?[\"']?\s*[=:]*\s*\\?[\"']?)"
            r"[^\"',}\s]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
)


def _sanitize_detail(text: str) -> str:
    """Redact credential-looking material, then truncate to 500 chars.

    The provider's error body should never contain a key, but a
    misbehaving proxy or an echoed request can put one there —
    never trust the body. Truncation happens after redaction so
    a redacted value cannot push the tail past the bound.
    """
    cleaned = str(text or "")
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned[:_ERROR_DETAIL_MAX_CHARS]


def _error_detail(
    provider: str, *, error_type: str, status: int | None, message: str
) -> dict:
    """One structured provider-failure record (see section header)."""
    return {
        "provider": provider,
        "error_type": error_type,
        "status": status,
        "message": _sanitize_detail(message),
        "at": datetime.now(timezone.utc).isoformat(),
    }


_RECENT_ERRORS: deque = deque(maxlen=_RECENT_ERRORS_MAX)


def _capture_error(
    provider: str, *, error_type: str, status: int | None, message: str
) -> dict:
    """Capture one provider failure: ring + usage entry + server log.

    Returns the detail dict (also attached to the raised exception
    by the call sites). The detail is JSON-safe by construction
    (strings, int, None), so logging it cannot raise.
    """
    detail = _error_detail(
        provider, error_type=error_type, status=status, message=message
    )
    _RECENT_ERRORS.append(dict(detail))
    _usage_entry(provider)["last_error_detail"] = dict(detail)
    logger.warning("provider call failed: %s", json.dumps(detail))
    return detail


def get_last_provider_error(provider: str) -> dict | None:
    """Latest captured failure detail for ``provider``, or None.

    A copy: mutating the return must not corrupt the ring.
    """
    for detail in reversed(_RECENT_ERRORS):
        if detail.get("provider") == provider:
            return dict(detail)
    return None


def get_recent_provider_errors(provider: str | None = None) -> list[dict]:
    """Captured failure details, oldest first (copies).

    ``provider`` narrows to one provider; None returns all.
    Bounded to the last 20 failures across providers.
    """
    return [
        dict(detail)
        for detail in _RECENT_ERRORS
        if provider is None or detail.get("provider") == provider
    ]


def reset_provider_errors() -> None:
    """Clear captured failure details (tests)."""
    _RECENT_ERRORS.clear()


def _post_json(url: str, payload: dict, headers: dict, *, provider: str) -> dict:
    """POST JSON and return the parsed response dict.

    Raises LLMError (never including any credential) on transport
    failure, non-2xx status, or a non-JSON response. A descriptive
    ``User-Agent`` is always sent (a caller-supplied one wins);
    the urllib default is never exposed on the wire.

    Rate limits (HTTP 429) are NOT retried (Gap 2, 9 Dec 2026):
    the retry slept Retry-After + 2s (up to 30s) per 429, and a
    rate-limited follow-up turn measured 26.5s (one 429) and
    47.2s (two 429s) against the <5s follow-up target — the
    sleeps were 87–94% of the turn. The retry's premise (4 Dec
    2026: round 2 routinely 429d even in isolation, round 1
    1,955 + round 2 6,537 tokens over the 8,000/min budget) is
    obsolete: the 6 Dec per-turn budget (6,000 estimated tokens)
    plus tool-result caps keep one turn at ~5,400–6,300 actual
    tokens, inside 8,000 alone — a clean turn measures ~2.9s
    with no 429. The 429s that remain are cross-turn
    accumulation (two turns ≈ 12,000 tokens in one rolling
    minute > 8,000), which no in-turn wait can fix: waiting
    only burns the turn budget. So a 429 raises immediately
    and the caller degrades to the deterministic fallback,
    which answers the same stored-evidence question from the
    report in ~10ms. The hit is still recorded in usage
    (``rate_limit_hits``) so GET /api/llm/health surfaces it.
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
        if exc.code == 413:
            # Request too large (Groq: over the 8,000 TPM ceiling
            # for this model). NOT retryable — the same request
            # fails again — and NOT a rate-limit hit: record it
            # distinctly (too_large_hits, no extra request count)
            # so GET /api/llm/health surfaces it as a prompt-size
            # failure. The caller's error record (in complete())
            # still counts the failed request once.
            _record(provider, too_large=True, count_request=False)
            raise _http_error(exc, provider) from exc
        if exc.code == 429:
            # Gap 2 (9 Dec 2026): no retry — see the _post_json
            # docstring. The hit is recorded in usage (the
            # signal the free tier's token budget was exceeded,
            # and the counter GET /api/llm/health reports) and
            # the error raises at once, so the caller degrades
            # to the deterministic fallback instead of sleeping
            # out the token-bucket refill (18–21s observed).
            # It is not a separate request (count_request=False):
            # the caller's error record counts the failed
            # request once.
            _record(provider, rate_limited=True, count_request=False)
            raise _http_error(exc, provider) from exc
        raise _http_error(exc, provider) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        # No HTTP status exists for a transport failure — the
        # error type (URLError / TimeoutError / OSError) and the
        # exception text are the whole diagnosis, so capture
        # them structurally instead of leaving only the flat
        # "request failed: ..." string.
        err = LLMError(f"{provider} request failed: {exc}")
        err.provider_error_detail = _capture_error(
            provider,
            error_type=type(exc).__name__,
            status=None,
            message=str(exc) or type(exc).__name__,
        )
        raise err from exc
    return _parse_json_response(raw, provider)


def _http_error(exc: urllib.error.HTTPError, provider: str) -> LLMError:
    detail = ""
    try:
        detail = exc.read().decode("utf-8", "replace")[:500]
    except Exception:
        detail = ""
    err = LLMError(
        f"{provider} request failed with HTTP {exc.code}"
        + (f": {detail}" if detail else "")
    )
    # Structured capture (9 Dec 2026): the status + body travel
    # with the exception so the assistant can log/store them with
    # the provider_failed record; the ring + usage entry keep
    # them readable afterwards. The message itself is unchanged.
    err.provider_error_detail = _capture_error(
        provider,
        error_type="HTTPError",
        status=exc.code,
        message=detail or f"HTTP {exc.code} {exc.msg}",
    )
    return err


def _parse_json_response(raw: bytes, provider: str) -> dict:
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        err = LLMError(f"{provider} returned a non-JSON response")
        # The raw body is the only evidence of what a 200
        # actually carried — capture its first 500 chars here;
        # the exception message itself stays unchanged.
        err.provider_error_detail = _capture_error(
            provider,
            error_type="NonJSONResponse",
            status=None,
            message=raw.decode("utf-8", "replace"),
        )
        raise err from exc
    if not isinstance(parsed, dict):
        err = LLMError(f"{provider} returned an unexpected response shape")
        err.provider_error_detail = _capture_error(
            provider,
            error_type="UnexpectedResponse",
            status=None,
            message=raw.decode("utf-8", "replace"),
        )
        raise err
    if parsed.get("error"):
        err = LLMError(f"{provider} returned an error: {parsed['error']}")
        err.provider_error_detail = _capture_error(
            provider,
            error_type="ProviderError",
            status=None,
            message=json.dumps(parsed["error"], default=str),
        )
        raise err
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
        err = LLMError(f"{provider} returned no choices")
        # A 200 with no usable choice otherwise leaves no trace
        # of what the provider sent — capture the response body.
        err.provider_error_detail = _capture_error(
            provider,
            error_type="NoChoices",
            status=None,
            message=json.dumps(data, default=str),
        )
        raise err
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
        # Pre-flight (Groq 413, 6 Dec 2026): estimate the prompt
        # BEFORE spending the call. A request over the per-call
        # ceiling cannot succeed even alone — refuse it here so
        # the caller degrades to the deterministic fallback
        # instead of burning a Groq call on a certain 413.
        estimate = estimate_prompt_tokens(messages, openai_tools)
        if estimate > MAX_PROMPT_TOKENS_PER_CALL:
            error = (
                f"prompt too large: ~{estimate} estimated tokens "
                f"exceeds the {MAX_PROMPT_TOKENS_PER_CALL}-token "
                "per-call ceiling for "
                f"{self.name}/{self.model} "
                "(Groq free tier: 8,000 tokens/min)"
            )
            _record(self.name, error=error, too_large=True)
            err = PromptTooLargeError(error)
            err.provider_error_detail = _capture_error(
                self.name,
                error_type="PromptTooLarge",
                status=None,
                message=error,
            )
            raise err
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }
        try:
            data = _post_json(
                f"{self._base_url}/chat/completions",
                payload,
                headers,
                provider=self.name,
            )
        except LLMError as exc:
            _record(self.name, error=str(exc))
            raise
        reply = _parse_openai_reply(data, provider=self.name)
        _record(self.name, usage=reply.usage)
        return reply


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
    "groq": (GroqProvider, "openai/gpt-oss-120b"),
    "openrouter": (OpenRouterProvider, "openrouter/free"),
}


def get_provider_chain() -> list:
    """Configured real providers, in try order: Groq (then OpenRouter
    only when explicitly selected).

    GEMINI HARD-EXCLUDED (founder decision, 6 Dec 2026): Gemini
    is removed from this module — ``LLM_PROVIDER=gemini`` and
    ``GEMINI_API_KEY`` select and resolve to nothing. This
    supersedes D-25's "Gemini primary, Groq fallback" order; the
    conflict is named here deliberately.

    Resolution order:

    - ``LLM_PROVIDER`` names one provider explicitly: that
      provider joins when its key resolves (provider-specific key
      first, ``LLM_API_KEY`` as generic fallback). ``groq`` /
      ``openrouter`` select only themselves. ``gemini`` (or any
      unknown name) joins nothing.
    - ``LLM_PROVIDER`` unset: a provider-specific key implies its
      provider — ``GROQ_API_KEY`` present resolves to Groq.
      OpenRouter is never auto-selected (D-25 rules it out as a
      primary dependency).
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

    if selected == "groq":
        _add("groq", generic_ok=True)
    elif selected == "openrouter":
        _add("openrouter", generic_ok=True)
    elif selected:
        return []  # Unknown name (incl. "gemini"): no provider configured.
    else:
        _add("groq", generic_ok=False)
    return chain


def get_provider() -> LLMProvider:
    """Return the first configured provider, or the deterministic fallback.

    The first entry of :func:`get_provider_chain` (Groq when its
    key resolves, else OpenRouter when explicitly selected).
    Gemini is hard-excluded (removed from the codebase, 6 Dec
    2026) and never returns a provider. Anything else — no env
    vars, an unknown name, a missing key — returns
    :class:`DeterministicFallback`. This function never raises for
    a missing key: an unconfigured LLM is a normal state, and the
    deterministic engine still returns its report. A bare
    ``LLM_API_KEY`` with no ``LLM_PROVIDER`` and no
    provider-specific key returns the fallback: the generic key
    alone does not select a provider.
    """
    chain = get_provider_chain()
    return chain[0] if chain else DeterministicFallback()


# -- provider health checks -------------------------------------------------
# GET {base}/models is a metadata call: it proves the provider is
# reachable and the key is accepted without spending chat tokens
# or starting an investigation. Health is cached for 60s so a
# status endpoint polled in a loop does not hammer the provider.
# The check never logs or returns a key value.

_HEALTH_TTL_SECONDS = 60.0
_HEALTH_TIMEOUT_SECONDS = 10
_HEALTH_CACHE: dict[str, tuple[float, dict]] = {}


def _get_json(url: str, headers: dict, *, provider: str) -> dict:
    """GET JSON and return the parsed response dict.

    Raises LLMError (never including any credential) on transport
    failure, non-2xx status, or a non-JSON response.
    """
    request = urllib.request.Request(
        url,
        headers={"User-Agent": _USER_AGENT, **headers},
        method="GET",
    )
    try:
        with urllib.request.urlopen(
            request, timeout=_HEALTH_TIMEOUT_SECONDS
        ) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise _http_error(exc, provider) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        # Health-probe transport failure (9 Dec 2026): capture it
        # like the chat path's transport failures, so the ring and
        # the usage entry record the probe failure instead of
        # leaving only the flat "request failed: ..." string.
        err = LLMError(f"{provider} request failed: {exc}")
        err.provider_error_detail = _capture_error(
            provider,
            error_type=type(exc).__name__,
            status=None,
            message=str(exc) or type(exc).__name__,
        )
        raise err from exc
    return _parse_json_response(raw, provider)


def check_provider_health(provider) -> dict:
    """Probe one provider's /models endpoint (no chat tokens).

    Returns ``{"provider", "model", "ok", "status", "latency_ms",
    "models", "error"}``. ``ok`` is False (never an exception)
    when the provider is unreachable or the key is rejected. The
    check is recorded in usage (``health_checks``).
    """
    name = getattr(provider, "name", "unknown")
    base_url = getattr(provider, "_base_url", "")
    api_key = getattr(provider, "_api_key", "")
    started = time.monotonic()
    result: dict = {
        "provider": name,
        "model": getattr(provider, "model", ""),
        "ok": False,
        "status": None,
        "latency_ms": None,
        "models": None,
        "error": None,
    }
    if not base_url or not api_key:
        result["error"] = "provider is not configured"
        return result
    try:
        data = _get_json(
            f"{base_url}/models",
            {"Authorization": f"Bearer {api_key}"},
            provider=name,
        )
    except LLMError as exc:
        result["error"] = str(exc)[:200]
        result["latency_ms"] = round(
            (time.monotonic() - started) * 1000, 1
        )
        _record(name, health_check=True, error=str(exc))
        return result
    models = data.get("data")
    result["ok"] = True
    result["status"] = 200
    result["models"] = len(models) if isinstance(models, list) else None
    result["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
    _record(name, health_check=True)
    return result


def get_llm_health(*, force_refresh: bool = False) -> dict:
    """Chain health + usage for ``GET /api/llm/health``.

    ``{"chain": [names], "providers": [{name, model, configured,
    "health", "usage"}], "fallback": "deterministic-fallback"}``.
    Health probes are cached for 60s unless ``force_refresh`` is
    set. No key value is ever included. An unconfigured chain
    returns an empty provider list with the fallback named.
    """
    chain = get_provider_chain()
    now = time.monotonic()
    providers: list[dict] = []
    for provider in chain:
        cache_key = f"{provider.name}:{provider.model}"
        cached = _HEALTH_CACHE.get(cache_key)
        if (
            not force_refresh
            and cached is not None
            and now - cached[0] < _HEALTH_TTL_SECONDS
        ):
            health = dict(cached[1])
        else:
            health = check_provider_health(provider)
            _HEALTH_CACHE[cache_key] = (now, dict(health))
        providers.append(
            {
                "name": provider.name,
                "model": provider.model,
                "configured": True,
                "health": health,
                "usage": _usage_copy(_usage_entry(provider.name)),
            }
        )
    return {
        "chain": [p["name"] for p in providers],
        "providers": providers,
        "fallback": "deterministic-fallback",
    }
