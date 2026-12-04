"""Tests for the Telegram worker routing (commands, follow-ups).

Fake Bot API transport (no network, no token) + fake backend
client + MemoryStore. The worker must call the same backend
endpoints the web app calls and never invent a capability.
"""

from __future__ import annotations

import sys

import pytest

from backend.store import MemoryStore
from backend.telegram.bot_api import BotApi
from backend.telegram.worker import BackendClient, TelegramWorker, main

MINT = "So11111111111111111111111111111111111111112"
ORIGIN = "https://tailproof.example"


class FakeTransport:
    """Fake Bot API transport: records calls, returns canned results."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.sent: list[str] = []

    def __call__(self, method, params):
        self.calls.append((method, params))
        if method == "sendMessage":
            self.sent.append(params["text"])
            return {"message_id": len(self.sent)}
        if method == "getMe":
            return {"id": 1, "username": "tailproof_test_bot"}
        if method == "answerCallbackQuery":
            return True
        if method == "getUpdates":
            return []
        raise AssertionError(f"unexpected Bot API method {method}")


class FakeBackend:
    """Fake Tailproof backend client (same method surface)."""

    def __init__(self):
        self.investigations: dict[str, dict] = {}
        self.investigate_calls: list[str] = []
        self.assistant_calls: list[dict] = []
        self._next = 0

    def health(self):
        return {"status": "ok"}

    def investigate(self, mint):
        self.investigate_calls.append(mint)
        self._next += 1
        investigation_id = f"inv{self._next}"
        self.investigations[investigation_id] = {
            "investigation_id": investigation_id,
            "status": "completed",
            "mint": mint,
            "verdict": "INSUFFICIENT EVIDENCE",
            "verdict_reason": "Liquidity could not be measured exactly.",
            "report_markdown": "Short report.",
            "evidence_entries": [],
        }
        return investigation_id

    def get_investigation(self, investigation_id):
        return self.investigations.get(investigation_id)

    def wait_for_investigation(self, investigation_id, **kwargs):
        return self.investigations.get(investigation_id)

    def assistant(self, session_id, message, **kwargs):
        self.assistant_calls.append(
            {"session_id": session_id, "message": message, **kwargs}
        )
        return {"reply": f"Answer about {message}", "session_id": session_id}

    def compare_supported(self):
        return False

    def create_comparison(self, a, b):
        raise AssertionError("compare must not be called when unavailable")


class FakeBreaker:
    """Fake circuit-breaker module with the exact Tier 1 contract."""

    def __init__(self, *, budget_allowed=True, rate_allowed=True):
        self.budget_allowed = budget_allowed
        self.rate_allowed = rate_allowed

    def check_coingecko_budget(self, config):
        return {
            "allowed": self.budget_allowed,
            "used": 100,
            "limit": 500_000,
            "reason": "ok" if self.budget_allowed else "limit_reached",
        }

    def check_caller_rate(self, caller_key, limit_per_hour):
        return {
            "allowed": self.rate_allowed,
            "retry_after_s": 0 if self.rate_allowed else 3600,
        }


@pytest.fixture
def breaker(monkeypatch):
    """Install a permissive fake circuit-breaker for the worker."""
    fake = FakeBreaker()
    monkeypatch.setitem(sys.modules, "backend.circuit_breaker", fake)
    return fake


@pytest.fixture
def worker_env(breaker):
    transport = FakeTransport()
    bot = BotApi("fake-token", request_fn=transport)
    backend = FakeBackend()
    store = MemoryStore()
    worker = TelegramWorker(
        bot,
        backend,
        store,
        frontend_origin=ORIGIN,
        config=None,
        compare_available=False,
        bot_username="tailproof_test_bot",
    )
    return worker, transport, backend, store


def _message(chat_id, text, chat_type="private"):
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": chat_id, "type": chat_type},
            "text": text,
        },
    }


def test_start_sends_intro_and_commands(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, "/start"))
    assert len(transport.sent) == 1
    assert "/investigate" in transport.sent[0]
    assert "Tailproof" in transport.sent[0]


def test_help_lists_commands(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, "/help"))
    assert "/investigate" in transport.sent[0]
    assert "/evidence" in transport.sent[0]


def test_investigate_without_arg_shows_usage(worker_env):
    worker, transport, backend, _ = worker_env
    worker.handle_update(_message(111, "/investigate"))
    assert "Usage: /investigate" in transport.sent[0]
    assert backend.investigate_calls == []


def test_investigate_invalid_mint_rejected(worker_env):
    worker, transport, backend, _ = worker_env
    worker.handle_update(_message(111, "/investigate not-a-mint"))
    assert "valid Solana mint" in transport.sent[0]
    assert backend.investigate_calls == []


def test_investigate_happy_path_sends_summary(worker_env):
    worker, transport, backend, store = worker_env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    assert backend.investigate_calls == [MINT]
    # Progress message + summary message.
    assert "Investigating" in transport.sent[0]
    assert "INSUFFICIENT EVIDENCE" in transport.sent[1]
    assert f"{ORIGIN}/investigations/inv1" in transport.sent[1]
    session = store.get_session("tg-111")
    assert session["current_mint"] == MINT
    assert session["current_investigation_id"] == "inv1"


def test_investigate_refused_when_budget_denied(worker_env, breaker, monkeypatch):
    worker, transport, backend, _ = worker_env
    breaker.budget_allowed = False
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    assert "monthly allowance" in transport.sent[0]
    assert backend.investigate_calls == []


def test_investigate_refused_when_budget_unknown(monkeypatch):
    # No circuit-breaker module at all: budget unknown → refuse.
    from backend.telegram import budget as budget_module

    monkeypatch.setattr(budget_module, "_load_circuit_breaker", lambda: None)
    transport = FakeTransport()
    worker = TelegramWorker(
        BotApi("fake-token", request_fn=transport),
        FakeBackend(),
        MemoryStore(),
        frontend_origin=ORIGIN,
        config=None,
    )
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    assert "budget is unavailable" in transport.sent[0]


def test_followup_routes_to_assistant_with_chat_session(worker_env):
    worker, transport, backend, store = worker_env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    transport.sent.clear()
    worker.handle_update(_message(111, "What's happening with its liquidity?"))
    assert backend.assistant_calls[-1]["session_id"] == "tg-111"
    assert backend.assistant_calls[-1]["investigation_id"] == "inv1"
    assert "Answer about" in transport.sent[0]


def test_compare_not_available_yet(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, "/compare"))
    assert "not available yet" in transport.sent[0]
    assert "can't improvise" in transport.sent[0]


def test_watch_not_available_yet(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, "/watch"))
    assert "not available yet" in transport.sent[0]


def test_evidence_without_investigation(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, "/evidence"))
    assert "No investigation in this chat yet" in transport.sent[0]


def test_evidence_with_investigation(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    transport.sent.clear()
    worker.handle_update(_message(111, "/evidence"))
    assert f"{ORIGIN}/investigations/inv1" in transport.sent[0]
    assert f"https://solscan.io/token/{MINT}" in transport.sent[0]


def test_unknown_command_points_to_help(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, "/frobnicate"))
    assert "don't know that command" in transport.sent[0]
    assert "/investigate" in transport.sent[0]


def test_callback_evidence_button(worker_env):
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    transport.sent.clear()
    worker.handle_update({
        "update_id": 2,
        "callback_query": {
            "id": "cb1",
            "data": "evidence",
            "message": {"chat": {"id": 111, "type": "private"}},
        },
    })
    assert any("Evidence" in text for text in transport.sent)


def test_main_fails_loudly_without_token(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="TELEGRAM_BOT_TOKEN is not set"):
        main([])


def test_main_fails_loudly_when_backend_unreachable(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fake-token")
    monkeypatch.setenv("TAILPROOF_API_BASE_URL", "http://127.0.0.1:1")
    with pytest.raises(SystemExit, match="not reachable"):
        main([])
