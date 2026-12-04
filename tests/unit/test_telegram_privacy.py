"""Tests for Telegram session privacy and group rules.

One session per chat id, keyed deterministically (``tg-<chat_id>``);
the chat id IS the session key — a session id is never accepted
from a user. Groups are read-only by default and never inherit
private-chat context.
"""

from __future__ import annotations

import sys

import pytest

from backend.store import MemoryStore
from backend.telegram.bot_api import BotApi
from backend.telegram.session import (
    get_or_create_session,
    new_telegram_session,
    set_comparison_slot,
    telegram_session_id,
)
from backend.telegram.worker import TelegramWorker

MINT = "So11111111111111111111111111111111111111112"
ORIGIN = "https://tailproof.example"


class FakeTransport:
    def __init__(self):
        self.sent: list[tuple[int, str]] = []

    def __call__(self, method, params):
        if method == "sendMessage":
            self.sent.append((params["chat_id"], params["text"]))
            return {"message_id": len(self.sent)}
        if method == "getMe":
            return {"id": 1, "username": "tailproof_test_bot"}
        if method == "answerCallbackQuery":
            return True
        raise AssertionError(method)


class FakeBreaker:
    def check_coingecko_budget(self, config):
        return {"allowed": True, "used": 1, "limit": 500_000, "reason": "ok"}

    def check_caller_rate(self, caller_key, limit_per_hour):
        return {"allowed": True, "retry_after_s": 0}


class FakeBackend:
    def __init__(self):
        self.investigations: dict[str, dict] = {}
        self.assistant_calls: list[dict] = []
        self._next = 0

    def health(self):
        # The worker's budget gate reads usage from the API's
        # /health (BRK-2026-12-04-01): a known usage below the
        # 90% breaker threshold, so happy-path tests are allowed.
        return {"status": "ok", "coingecko": {"used": 100, "limit": 500000}}

    def investigate(self, mint):
        self._next += 1
        investigation_id = f"inv-{self._next}"
        self.investigations[investigation_id] = {
            "investigation_id": investigation_id,
            "status": "completed",
            "mint": mint,
            "verdict": "INSUFFICIENT EVIDENCE",
            "verdict_reason": "reason",
            "report_markdown": "report",
            "evidence_entries": [],
        }
        return investigation_id

    def get_investigation(self, investigation_id):
        return self.investigations.get(investigation_id)

    def wait_for_investigation(self, investigation_id, **kwargs):
        return self.investigations.get(investigation_id)

    def assistant(self, session_id, message, **kwargs):
        self.assistant_calls.append({"session_id": session_id, "message": message})
        return {"reply": "answer", "session_id": session_id}

    def compare_supported(self):
        return False

    def create_comparison(self, a, b):
        raise AssertionError("unavailable")


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setitem(sys.modules, "backend.circuit_breaker", FakeBreaker())
    transport = FakeTransport()
    store = MemoryStore()
    worker = TelegramWorker(
        BotApi("fake-token", request_fn=transport),
        FakeBackend(),
        store,
        frontend_origin=ORIGIN,
        config=None,
        bot_username="tailproof_test_bot",
    )
    return worker, transport, store


def _message(chat_id, text, chat_type="private"):
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": chat_id, "type": chat_type},
            "text": text,
        },
    }


def test_session_id_is_deterministic_per_chat():
    assert telegram_session_id(111) == "tg-111"
    assert telegram_session_id(-222) == "tg--222"
    assert telegram_session_id(111) != telegram_session_id(222)


def test_new_session_has_additive_comparison_slots():
    session = new_telegram_session(111)
    assert session["session_id"] == "tg-111"
    assert session["current_mint"] is None
    assert session["current_investigation_id"] is None
    assert session["comparison"] == {
        "slot_a": None,
        "slot_b": None,
        "created_at": session["comparison"]["created_at"],
        "basis": "stored-reports",
    }


def test_group_session_starts_with_no_context():
    session = new_telegram_session(-222, chat_type="group")
    assert session["current_mint"] is None
    assert session["chat_type"] == "group"


def test_get_or_create_is_stable_and_additive():
    store = MemoryStore()
    first = get_or_create_session(store, 111)
    second = get_or_create_session(store, 111)
    assert first["session_id"] == second["session_id"] == "tg-111"
    # A legacy record without comparison slots gains them additively.
    legacy = {
        "session_id": "tg-999",
        "current_mint": MINT,
        "current_investigation_id": "inv1",
        "messages": [],
    }
    store.save_session(legacy)
    migrated = get_or_create_session(store, 999)
    assert migrated["current_mint"] == MINT
    assert migrated["comparison"]["slot_a"] is None
    assert migrated["comparison"]["basis"] == "stored-reports"


def test_set_comparison_slot_holds_investigation_ids():
    session = new_telegram_session(111)
    set_comparison_slot(session, "slot_a", "inv-a")
    set_comparison_slot(session, "slot_b", "inv-b")
    assert session["comparison"]["slot_a"] == "inv-a"
    assert session["comparison"]["slot_b"] == "inv-b"
    # Primary slot untouched: comparison never rebinds it.
    assert session["current_mint"] is None
    with pytest.raises(ValueError):
        set_comparison_slot(session, "slot_c", "inv-c")


def test_private_and_group_sessions_do_not_leak(env):
    worker, transport, store = env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    private = store.get_session("tg-111")
    assert private["current_mint"] == MINT
    # The same user in a group gets a fresh, empty group session.
    worker.handle_update(
        _message(-222, "/investigate " + MINT, chat_type="group")
    )
    group = store.get_session("tg--222")
    assert group is not None
    assert group["chat_type"] == "group"
    # Group investigation is its own session; the private session
    # is untouched by group activity.
    assert store.get_session("tg-111")["current_mint"] == MINT
    assert group["current_investigation_id"] != private["current_investigation_id"]


def test_group_plain_text_is_ignored(env):
    worker, transport, _ = env
    worker.handle_update(
        _message(-222, "What's happening with its liquidity?", chat_type="group")
    )
    assert transport.sent == []


def test_group_command_is_answered(env):
    worker, transport, _ = env
    worker.handle_update(_message(-222, "/help", chat_type="group"))
    assert len(transport.sent) == 1
    assert transport.sent[0][0] == -222


def test_group_mention_is_answered(env):
    worker, transport, _ = env
    worker.handle_update(
        _message(
            -222,
            "@tailproof_test_bot what's happening with its liquidity?",
            chat_type="group",
        )
    )
    assert len(transport.sent) == 1


def test_group_message_without_command_or_mention_never_volunteers(env):
    worker, transport, _ = env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    transport.sent.clear()
    # A group chat must never volunteer the private investigation.
    worker.handle_update(
        _message(-222, "any news?", chat_type="group")
    )
    assert transport.sent == []


def test_user_supplied_session_id_is_ignored(env):
    worker, transport, store = env
    backend = worker._backend
    # The user tries to smuggle another chat's session id in text.
    worker.handle_update(_message(111, "session_id=tg-999 tell me about it"))
    assert backend.assistant_calls[-1]["session_id"] == "tg-111"
    assert store.get_session("tg-999") is None


def test_two_chats_have_independent_context(env):
    worker, transport, store = env
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    worker.handle_update(_message(222, "hello"))
    assert store.get_session("tg-111")["current_mint"] == MINT
    assert store.get_session("tg-222")["current_mint"] is None
