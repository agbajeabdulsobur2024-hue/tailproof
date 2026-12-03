"""Provider chain tests (mocked only — no live LLM calls).

Covers: provider-specific env var resolution
(``GEMINI_API_KEY`` / ``GROQ_API_KEY`` with ``LLM_API_KEY`` as
generic fallback, and the live Railway case — ``GEMINI_API_KEY``
alone resolves to Gemini); the Gemini → Groq → deterministic
chain at the assistant endpoint (Gemini failure retries with
Groq when no tool has executed; a failure after a tool executed
never retries, so no tool runs twice; both failing degrades to
the honest deterministic fallback). No key value is real: all
keys here are fake strings, and no value is ever logged.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.assistant import AssistantReply, ToolCall
from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from tailproof.ai import DeterministicFallback, get_provider, get_provider_chain
from tailproof.ai.providers import GeminiProvider, GroqProvider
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

def test_gemini_api_key_alone_resolves_to_gemini(monkeypatch):
    """Live Railway case: only GEMINI_API_KEY is set (D-32)."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["gemini"]
    assert isinstance(chain[0], GeminiProvider)
    assert chain[0].model == "gemini-3.8-flash"
    assert isinstance(get_provider(), GeminiProvider)


def test_groq_api_key_alone_resolves_to_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["groq"]
    assert isinstance(chain[0], GroqProvider)


def test_both_specific_keys_chain_gemini_then_groq(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["gemini", "groq"]
    assert isinstance(get_provider(), GeminiProvider)


def test_bare_llm_api_key_without_provider_selects_nothing(monkeypatch):
    """Generic key alone is not a selector (existing contract)."""
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    assert get_provider_chain() == []
    assert isinstance(get_provider(), DeterministicFallback)


def test_llm_provider_with_generic_key_selects_it(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["gemini"]
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    chain = get_provider_chain()
    assert [p.name for p in chain] == ["groq"]


def test_llm_provider_gemini_adds_groq_fallback_on_its_own_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key")
    assert [p.name for p in get_provider_chain()] == ["gemini", "groq"]


def test_unknown_provider_selects_nothing(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "not-a-provider")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    assert get_provider_chain() == []
    assert isinstance(get_provider(), DeterministicFallback)


def test_specific_key_beats_generic_key_for_the_same_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-specific-key")
    monkeypatch.setenv("LLM_API_KEY", "fake-generic-key")
    provider = get_provider()
    assert isinstance(provider, GeminiProvider)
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


def test_chain_gemini_failure_retries_with_groq(
    client, monkeypatch
):
    """Gemini fails before any tool runs → Groq answers the turn."""
    monkeypatch.setattr(
        "backend.assistant._load_provider",
        lambda: _FailingProvider("gemini"),
    )
    groq = _AnsweringProvider(
        "groq",
        "Liquidity for JOB: boundary liquidity $131859.82, EXACT.",
    )
    monkeypatch.setattr(
        "backend.assistant._load_next_provider", lambda failed: groq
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
    assert body["provider"] == "groq"
    assert body["fallback"] is False
    assert "131859.82" in body["reply"]
    assert groq.calls == 1


def test_chain_both_providers_failing_degrades_to_fallback(
    client, monkeypatch
):
    """Gemini and Groq both fail → honest deterministic fallback."""
    monkeypatch.setattr(
        "backend.assistant._load_provider",
        lambda: _FailingProvider("gemini"),
    )
    monkeypatch.setattr(
        "backend.assistant._load_next_provider",
        lambda failed: _FailingProvider("groq"),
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
    assert "gemini" not in body["reply"].lower()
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
        lambda: _ToolThenFailProvider("gemini", inv),
    )
    groq = _AnsweringProvider("groq", "Groq should never be reached.")
    monkeypatch.setattr(
        "backend.assistant._load_next_provider", lambda failed: groq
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
    assert groq.calls == 0, "the next provider must not run after a tool"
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

    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    config = BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=True,
        llm_provider="gemini",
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
    assert '"provider": "gemini"' in logged
    assert '"configured": true' in logged
    assert "fake-gemini-key" not in logged
