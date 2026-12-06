"""Tests for get_provider selection by environment.

No live LLM call is made: providers are constructed with a fake
key from the environment and never called. Missing provider/key
is a normal state and must return the deterministic fallback —
get_provider never raises for it.
"""

from __future__ import annotations

import pytest

from tailproof.ai import (
    DeterministicFallback,
    GroqProvider,
    OpenRouterProvider,
    get_provider,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)


def test_no_env_returns_fallback():
    provider = get_provider()
    assert isinstance(provider, DeterministicFallback)
    assert provider.name == "deterministic-fallback"


def test_provider_without_key_returns_fallback(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    assert isinstance(get_provider(), DeterministicFallback)


def test_key_without_provider_returns_fallback(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-test-fake-key")
    assert isinstance(get_provider(), DeterministicFallback)


def test_unknown_provider_returns_fallback(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "not-a-provider")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-fake-key")
    assert isinstance(get_provider(), DeterministicFallback)


@pytest.mark.parametrize(
    "name, cls, default_model",
    [
        ("groq", GroqProvider, "openai/gpt-oss-120b"),
        ("openrouter", OpenRouterProvider, "openrouter/free"),
    ],
)
def test_configured_provider_selected(monkeypatch, name, cls, default_model):
    monkeypatch.setenv("LLM_PROVIDER", name)
    monkeypatch.setenv("LLM_API_KEY", "sk-test-fake-key")
    provider = get_provider()
    assert isinstance(provider, cls)
    assert provider.model == default_model


def test_gemini_is_hard_excluded(monkeypatch):
    """GEMINI HARD-EXCLUDED (founder, 6 Dec 2026): Gemini was
    removed from the provider code, not gated — selecting it (or
    setting only its key) yields no provider, and get_provider
    returns the fallback. There is no GeminiProvider class to
    construct any more."""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-fake-key")
    assert isinstance(get_provider(), DeterministicFallback)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "sk-test-fake-key")
    assert isinstance(get_provider(), DeterministicFallback)


def test_provider_name_is_case_insensitive(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "Groq")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-fake-key")
    assert isinstance(get_provider(), GroqProvider)


def test_llm_model_env_overrides_default(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-fake-key")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    provider = get_provider()
    assert isinstance(provider, GroqProvider)
    assert provider.model == "openai/gpt-oss-120b"


def test_get_provider_never_raises_for_missing_key(monkeypatch):
    # Every combination of missing/partial config returns the fallback.
    for provider_name in ("", "groq", "gemini", "openrouter", "bogus"):
        monkeypatch.setenv("LLM_PROVIDER", provider_name)
        monkeypatch.delenv("LLM_API_KEY", raising=False)
        assert isinstance(get_provider(), DeterministicFallback)


def test_get_provider_canonical_path_is_providers_module():
    """D-27 synthesis fix: the brief's import path is
    ``tailproof.ai.providers.get_provider`` — it must be the same
    function the package re-exports, not a second copy."""
    import tailproof.ai
    from tailproof.ai.providers import get_provider as canonical

    assert canonical is tailproof.ai.get_provider
    assert canonical is get_provider
