"""Provider chain tests (mocked only — no live LLM calls).

Covers: provider-specific env var resolution
(``GROQ_API_KEY`` with ``LLM_API_KEY`` as generic fallback, and
the live Railway case — ``GEMINI_API_KEY`` alone resolves to
nothing: Gemini is HARD-EXCLUDED by the founder's 6 Dec 2026
decision (its provider code was removed, not gated), so no
Gemini call is possible even when its key is set); the Groq →
OpenRouter chain at the assistant endpoint (provider failure
retries with the next configured provider when no tool has
executed; a failure after a tool executed never retries, so no
tool runs twice; both failing degrades to the honest
deterministic fallback). No key value is real: all keys here are
fake strings, and no value is ever logged.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.assistant import AssistantReply, ToolCall
from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from tailproof.ai import DeterministicFallback, get_provider, get_provider_chain
from tailproof.ai.providers import GroqProvider
from test_api import JOB_MINT, _fake_runner, _poll_completed, _test_config
from test_assistant import _completed_investigation


@pytest.fixture(autouse=True)
def _clean_llm_env(monkeypatch):
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    # Breaker enforcement (BRK-2026-12-04-01): POST /api/investigate
    # refuses when CoinGecko usage is unknown. Seed the engine's
    # usage cache with the same value this fixture's live mock
    # returns, so the request reaches the runner.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    return test_client


# -- env resolution ----------------------------------------------------------

def test_gemini_api_key_alone_resolves_to_nothing(monkeypatch):
    """GEMINI HARD-EXCLUDED (founder, 6 Dec 2026): the live
    Railway case.

    Only GEMINI_API_KEY is set (D-32), and Gemini's provider
    code was removed — no Gemini call is possible even with its
    key present. The assistant degrades to the deterministic
    fallback until a live provider is configured.
    """
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    assert get_provider_chain() == []
    assert isinstance(get_provider(), DeterministicFallback)


def test_groq_api_key_alone_resolves_to_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["groq"]
    assert isinstance(chain[0], GroqProvider)


def test_both_specific_keys_chain_groq_only(monkeypatch):
    """Gemini hard-excluded: both keys set still yields Groq alone."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["groq"]
    assert isinstance(get_provider(), GroqProvider)


def test_bare_llm_api_key_without_provider_selects_nothing(monkeypatch):
    """Generic key alone is not a selector (existing contract)."""
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    assert get_provider_chain() == []
    assert isinstance(get_provider(), DeterministicFallback)


def test_llm_provider_with_generic_key_selects_it(monkeypatch):
    # Gemini is hard-excluded: selecting it joins nothing, even
    # with a generic key. Groq selects itself.
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    assert get_provider_chain() == []
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["groq"]


def test_llm_provider_gemini_excluded_selects_nothing(monkeypatch):
    """LLM_PROVIDER=gemini is an explicit selection of a
    hard-excluded provider: it joins nothing, and no provider is
    substituted — the explicit selection fails closed rather
    than silently swapping in Groq. (A GROQ_API_KEY implies Groq
    only when LLM_PROVIDER is unset.)"""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    assert get_provider_chain() == []
    assert isinstance(get_provider(), DeterministicFallback)


def test_unknown_provider_selects_nothing(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "not-a-provider")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    assert get_provider_chain() == []
    assert isinstance(get_provider(), DeterministicFallback)


def test_specific_key_beats_generic_key_for_the_same_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "fake-specific-key")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    provider = get_provider()
    assert isinstance(provider, GroqProvider)
    # The specific key is the one sent in the header.
    assert provider._api_key == "fake-specific-key"


# -- chain behaviour at the assistant endpoint --------------------------------

class _FailingProvider:
    """Provider whose complete() always raises."""

    def __init__(self, name):
        self.name = name
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        raise RuntimeError(f"{self.name} exploded")


class _AnsweringProvider:
    """Provider that answers directly, with no tool calls."""

    def __init__(self, name, text):
        self.name = name
        self.text = text
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        return AssistantReply(text=self.text, provider=self.name)


class _ToolThenFailProvider:
    """Returns one tool call, then raises on the next complete."""

    def __init__(self, name, investigation_id):
        self.name = name
        self.investigation_id = investigation_id
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return AssistantReply(
                text="",
                tool_calls=[
                    ToolCall(
                        name="get_liquidity_observations",
                        arguments={
                            "investigation_id": self.investigation_id
                        },
                    )
                ],
                provider=self.name,
            )
        raise RuntimeError(f"{self.name} exploded mid-loop")


def test_chain_groq_failure_retries_with_openrouter(
    client, monkeypatch
):
    """Groq fails before any tool runs → OpenRouter answers the turn."""
    monkeypatch.setattr(
        "backend.assistant._load_provider",
        lambda: _FailingProvider("groq"),
    )
    openrouter = _AnsweringProvider(
        "openrouter",
        "Liquidity for JOB: boundary liquidity $131859.82, EXACT.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_next_provider", lambda failed: openrouter
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What is the liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "openrouter"
    assert body["fallback"] is False
    assert "131859.82" in body["reply"]
    assert openrouter.calls == 1


def test_chain_both_providers_failing_degrades_to_fallback(
    client, monkeypatch
):
    """Groq and OpenRouter both fail → honest deterministic fallback."""
    monkeypatch.setattr(
        "backend.assistant._load_provider",
        lambda: _FailingProvider("groq"),
    )
    monkeypatch.setattr(
        "backend.assistant._load_next_provider",
        lambda failed: _FailingProvider("openrouter"),
    )
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What did you find?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "deterministic-fallback"
    assert body["fallback"] is True
    # Both providers were configured and both failed: the reply
    # carries the fixed audit B6 preamble and B7 quote label —
    # never a provider name, never "no LLM configured" (live
    # defect, 3 Dec 2026). The banner, not the reply, states why
    # the fallback happened.
    assert (
        "the ai assistant couldn't answer right now"
        in body["reply"].lower()
    )
    assert "no llm configured" not in body["reply"].lower()
    assert "groq" not in body["reply"].lower()
    assert "openrouter" not in body["reply"].lower()
    assert body["fallback_reason"] == "provider_failed"
    assert "131859.82" in body["reply"]
    assert "not generated by an ai model" in body["reply"].lower()


def test_chain_never_retries_after_a_tool_has_executed(
    client, monkeypatch
):
    """A failure after a tool call degrades — it must not re-run tools."""
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    monkeypatch.setattr(
        "backend.assistant._load_provider",
        lambda: _ToolThenFailProvider("groq", inv),
    )
    openrouter = _AnsweringProvider(
        "openrouter", "OpenRouter should never be reached."
    )
    monkeypatch.setattr(
        "backend.assistant._load_next_provider", lambda failed: openrouter
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": "What is the liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "deterministic-fallback"
    assert body["fallback"] is True
    assert openrouter.calls == 0, "the next provider must not run after a tool"
    assert body["tool_calls"] == [
        {
            "name": "get_liquidity_observations",
            "arguments": {"investigation_id": inv},
        }
    ]
    assert "131859.82" in body["reply"]


def test_startup_logging_names_provider_without_key_value(
    tmp_path, monkeypatch, caplog
):
    """llm_provider_configured is consumed: startup logs name + boolean."""
    import logging

    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    config = BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=True,
        llm_provider="groq",
    )
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    with caplog.at_level(logging.INFO, logger="tailproof.backend"):
        create_app(config=config, store=MemoryStore())
    logged = "\n".join(
        r.getMessage() for r in caplog.records if "llm_provider" in r.getMessage()
    )
    assert '"provider": "groq"' in logged
    assert '"configured": true' in logged
    assert "fake-groq-key" not in logged
