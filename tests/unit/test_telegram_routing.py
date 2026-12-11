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
from backend.telegram.worker import (
    HELP_TEXT,
    START_TEXT,
    BackendClient,
    BackendError,
    TelegramWorker,
    main,
)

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
        # The worker's budget gate reads usage from the API's
        # /health (BRK-2026-12-04-01): a known usage below the
        # 90% breaker threshold, so happy-path tests are allowed.
        return {"status": "ok", "coingecko": {"used": 100, "limit": 500000}}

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


def test_help_text_has_no_literal_backslash_n():
    """Regression: /link and /unlink lines once ended with a literal
    ``\\n`` (backslash + n) instead of a real newline, so Telegram
    rendered the two characters instead of a line break."""
    assert "\\n" not in HELP_TEXT
    assert "\\n" not in START_TEXT
    lines = HELP_TEXT.split("\n")
    link = next(i for i, line in enumerate(lines) if line.startswith("/link"))
    unlink = next(i for i, line in enumerate(lines) if line.startswith("/unlink"))
    help_line = next(i for i, line in enumerate(lines) if line.startswith("/help"))
    assert unlink == link + 1
    assert help_line == unlink + 1
    assert lines[link] == "/link <code> — link this chat to your Tailproof account"
    assert lines[unlink] == "/unlink — remove the account link"
    assert lines[help_line] == "/help — this message"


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


def test_investigate_refused_when_budget_denied(worker_env):
    # BRK-2026-12-04-01: the gate reads the API's /health, not the
    # in-process breaker — an exhausted usage there refuses.
    worker, transport, backend, _ = worker_env
    backend.health = lambda: {
        "status": "ok",
        "coingecko": {"used": 480000, "limit": 500000},
    }
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    assert "monthly allowance" in transport.sent[0]
    assert backend.investigate_calls == []


def test_investigate_refused_when_budget_unknown():
    # BRK-2026-12-04-01: the gate reads the API's /health as the
    # source of truth. When /health carries no known usage, the
    # gate refuses before any backend call — the API's own 503 is
    # only the race backstop. (The in-process no-module path is
    # covered at the adapter level in test_telegram_budget.py.)
    transport = FakeTransport()
    backend = FakeBackend()
    backend.health = lambda: {"status": "ok"}  # no coingecko block
    worker = TelegramWorker(
        BotApi("fake-token", request_fn=transport),
        backend,
        MemoryStore(),
        frontend_origin=ORIGIN,
        config=None,
    )
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    assert "budget is unavailable" in transport.sent[0]
    assert backend.investigate_calls == []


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
        main([], _health_max_attempts=2, _sleep_fn=lambda s: None)


# -- comparison slots + Tier 1 response contract (TEL-2026-12-04-03) -------

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


class CompareBackend(FakeBackend):
    """Fake backend with the comparisons API available."""

    def __init__(self):
        super().__init__()
        self.compared: tuple[str, str] | None = None

    def compare_supported(self):
        return True

    def create_comparison(self, a, b):
        self.compared = (a, b)
        return {
            "difference_summary": "A has exact liquidity; B is approximate.",
            "comparability_warnings": ["B was measured 30h ago."],
            "staleness": {
                "note": "Slot B is stale (>24h); the comparison is partial."
            },
        }


@pytest.fixture
def compare_env(breaker):
    transport = FakeTransport()
    bot = BotApi("fake-token", request_fn=transport)
    backend = CompareBackend()
    store = MemoryStore()
    worker = TelegramWorker(
        bot,
        backend,
        store,
        frontend_origin=ORIGIN,
        config=None,
        compare_available=True,
        bot_username="tailproof_test_bot",
    )
    return worker, transport, backend, store


def test_investigate_fills_comparison_slots_most_recent_two(worker_env):
    worker, _, _, store = worker_env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    worker.handle_update(_message(111, f"/investigate {JOB_MINT}"))
    session = store.get_session("tg-111")
    assert session["comparison"]["slot_a"] == "inv1"
    assert session["comparison"]["slot_b"] == "inv2"
    # A third investigation shifts the window: the oldest drops out.
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    session = store.get_session("tg-111")
    assert session["comparison"]["slot_a"] == "inv2"
    assert session["comparison"]["slot_b"] == "inv3"
    # The primary slot is untouched by the comparison bookkeeping.
    assert session["current_investigation_id"] == "inv3"


def test_investigate_failed_does_not_fill_slots(worker_env, monkeypatch):
    worker, _, backend, store = worker_env
    monkeypatch.setattr(
        backend,
        "wait_for_investigation",
        lambda *a, **k: {
            "investigation_id": "inv1",
            "status": "failed",
            "mint": MINT,
            "error": "boom",
        },
    )
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    session = store.get_session("tg-111")
    assert session["comparison"]["slot_a"] is None
    assert session["comparison"]["slot_b"] is None


def test_record_completed_investigation_same_id_does_not_shift():
    from backend.telegram.session import (
        new_telegram_session,
        record_completed_investigation,
    )

    session = new_telegram_session(7)
    record_completed_investigation(session, "aaa")
    assert session["comparison"] == {
        "slot_a": None,
        "slot_b": "aaa",
        "created_at": session["comparison"]["created_at"],
        "basis": "stored-reports",
    }
    record_completed_investigation(session, "aaa")
    assert session["comparison"]["slot_a"] is None
    assert session["comparison"]["slot_b"] == "aaa"
    record_completed_investigation(session, "bbb")
    assert session["comparison"]["slot_a"] == "aaa"
    assert session["comparison"]["slot_b"] == "bbb"


def test_create_comparison_accepts_201_envelope():
    client = BackendClient(
        "https://api.example",
        request_fn=lambda m, p, pl: (
            201,
            {
                "data": {"difference_summary": "real summary"},
                "meta": {"coverage": "stored reports"},
            },
        ),
    )
    assert client.create_comparison("aaa", "bbb") == {
        "difference_summary": "real summary"
    }


def test_create_comparison_rejects_non_201():
    client = BackendClient(
        "https://api.example",
        request_fn=lambda m, p, pl: (200, {"difference_summary": "x"}),
    )
    with pytest.raises(BackendError, match="/api/comparisons returned 200"):
        client.create_comparison("aaa", "bbb")


def test_compare_renders_summary_warnings_and_staleness(compare_env):
    worker, transport, backend, _ = compare_env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    worker.handle_update(_message(111, f"/investigate {JOB_MINT}"))
    transport.sent.clear()
    worker.handle_update(_message(111, "/compare"))
    assert backend.compared == ("inv1", "inv2")
    sent = "\n".join(transport.sent)
    assert "A has exact liquidity; B is approximate." in sent
    assert "B was measured 30h ago." in sent
    assert "Slot B is stale" in sent


def test_help_reflects_compare_availability(compare_env, worker_env):
    compare_worker, transport, _, _ = compare_env
    compare_worker.handle_update(_message(111, "/help"))
    assert "Comparison is available" in transport.sent[0]
    worker, transport, _, _ = worker_env
    worker.handle_update(_message(111, "/help"))
    assert "not available yet" in transport.sent[0]
