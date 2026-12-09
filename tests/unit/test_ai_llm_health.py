"""Tests for LLM usage tracking and provider health checks.

Stage 2 (6 Dec 2026). No live LLM call is made: ``urlopen`` is
monkeypatched to return canned responses. Usage is a module-level
tracker (the assistant rebuilds provider instances per turn), so
every test resets it first — a test that forgets the reset would
see another test's counters.
"""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from tailproof.ai.providers import (
    GroqProvider,
    check_provider_health,
    get_llm_health,
    get_usage_snapshot,
    reset_health_cache,
    reset_usage,
)

FAKE_KEY = "sk-test-fake-key-do-not-use"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "GEMINI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    reset_usage()
    reset_health_cache()


class _FakeResponse:
    def __init__(self, payload: dict, status: int = 200):
        self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


GROQ_REPLY = {
    "choices": [
        {"message": {"content": "The volume looks high.", "tool_calls": []}}
    ],
    "usage": {"prompt_tokens": 120, "completion_tokens": 9},
}

MODELS_REPLY = {
    "object": "list",
    "data": [
        {"id": "openai/gpt-oss-120b"},
        {"id": "openai/gpt-oss-20b"},
    ],
}


def _install(monkeypatch, payload):
    def fake_urlopen(request, timeout=None):
        return _FakeResponse(payload)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)


# -- usage tracking ----------------------------------------------------------


def test_complete_records_requests_and_tokens(monkeypatch):
    _install(monkeypatch, GROQ_REPLY)
    reply = GroqProvider(api_key=FAKE_KEY).complete(
        [{"role": "user", "content": "hi"}]
    )
    assert reply.text == "The volume looks high."
    usage = get_usage_snapshot()["groq"]
    assert usage["requests"] == 1
    assert usage["prompt_tokens"] == 120
    assert usage["completion_tokens"] == 9
    assert usage["total_tokens"] == 129
    assert usage["errors"] == 0
    assert usage["rate_limit_hits"] == 0


def test_complete_records_error_without_tokens(monkeypatch):
    def _raise(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error": "invalid api key"}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", _raise)
    with pytest.raises(Exception, match="401"):
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    usage = get_usage_snapshot()["groq"]
    assert usage["requests"] == 1
    assert usage["errors"] == 1
    assert usage["total_tokens"] == 0
    assert usage["last_error"] is not None
    assert "401" in usage["last_error"]
    assert FAKE_KEY not in usage["last_error"]


def test_429_counts_one_request_and_one_rate_limit_hit(monkeypatch):
    # Gap 2 (9 Dec 2026): a 429 raises at once — no retry, no
    # sleep — so the one logical call counts as ONE request, ONE
    # rate-limit hit, and ONE error (the caller degrades to the
    # deterministic fallback on the raised error).
    import pytest

    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            429,
            "Too Many Requests",
            {"Retry-After": "0"},
            io.BytesIO(b'{"error": "Rate limit reached"}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr(
        "tailproof.ai.providers.time.sleep", lambda seconds: None
    )
    with pytest.raises(Exception, match="429"):
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    assert calls["n"] == 1
    usage = get_usage_snapshot()["groq"]
    assert usage["requests"] == 1
    assert usage["rate_limit_hits"] == 1
    assert usage["errors"] == 1


def test_usage_snapshot_is_a_copy():
    # Record one call, then mutate the snapshot: the tracker is
    # unaffected — the endpoint must never expose a mutable alias.
    from tailproof.ai.providers import _record

    _record("groq", usage={"prompt_tokens": 10, "completion_tokens": 5})
    snapshot = get_usage_snapshot()
    snapshot["groq"]["requests"] = 999
    assert get_usage_snapshot()["groq"]["requests"] == 1


def test_reset_usage_clears_counters():
    from tailproof.ai.providers import _record

    _record("groq", usage={"prompt_tokens": 10})
    assert get_usage_snapshot()["groq"]["requests"] == 1
    reset_usage()
    assert get_usage_snapshot() == {}


# -- health checks -----------------------------------------------------------


def test_health_check_ok_reports_models_and_latency(monkeypatch):
    seen = {}

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        return _FakeResponse(MODELS_REPLY)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    health = check_provider_health(GroqProvider(api_key=FAKE_KEY))
    assert health["ok"] is True
    assert health["status"] == 200
    assert health["models"] == 2
    assert health["latency_ms"] is not None and health["latency_ms"] >= 0
    assert health["error"] is None
    assert seen["url"] == "https://api.groq.com/openai/v1/models"
    assert seen["auth"] == f"Bearer {FAKE_KEY}"
    # A health check is not a chat request.
    usage = get_usage_snapshot()["groq"]
    assert usage["requests"] == 0
    assert usage["health_checks"] == 1


def test_health_check_failure_is_false_not_an_exception(monkeypatch):
    def _raise(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error": "invalid api key"}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", _raise)
    health = check_provider_health(GroqProvider(api_key=FAKE_KEY))
    assert health["ok"] is False
    assert health["status"] is None
    assert health["error"] is not None
    assert "401" in health["error"]
    assert FAKE_KEY not in health["error"]
    usage = get_usage_snapshot()["groq"]
    assert usage["health_checks"] == 1
    assert usage["errors"] == 1


def test_health_check_unconfigured_provider_is_not_ok():
    class _Bare:
        name = "bare"
        _base_url = ""
        _api_key = ""
        model = ""

    health = check_provider_health(_Bare())
    assert health["ok"] is False
    assert health["error"] == "provider is not configured"


def test_get_llm_health_unconfigured_chain_is_empty():
    health = get_llm_health()
    assert health["chain"] == []
    assert health["providers"] == []
    assert health["fallback"] == "deterministic-fallback"


def test_get_llm_health_configured_chain_reports_health(monkeypatch):
    _install(monkeypatch, MODELS_REPLY)
    monkeypatch.setenv("GROQ_API_KEY", FAKE_KEY)
    health = get_llm_health()
    assert health["chain"] == ["groq"]
    assert len(health["providers"]) == 1
    entry = health["providers"][0]
    assert entry["name"] == "groq"
    assert entry["model"] == "openai/gpt-oss-120b"
    assert entry["configured"] is True
    assert entry["health"]["ok"] is True
    assert entry["health"]["models"] == 2
    assert entry["usage"]["health_checks"] == 1


def test_get_llm_health_caches_probes_for_60s(monkeypatch):
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        return _FakeResponse(MODELS_REPLY)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setenv("GROQ_API_KEY", FAKE_KEY)
    get_llm_health()
    get_llm_health()
    assert calls["n"] == 1, "second call must use the cache"
    get_llm_health(force_refresh=True)
    assert calls["n"] == 2, "force_refresh must re-probe"
