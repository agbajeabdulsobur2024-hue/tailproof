"""Tests for the Telegram channel capability (TEL-2026-12-04-05).

A channel owner adds the bot as a channel admin with permission
to post, and links the channel's discussion group. Members
request investigations in the group; the bot publishes the
completed result to the channel and confirms in the group.
Admins may also post /investigate directly in the channel.
Requests are never restricted to the owner or admins — but
every request is attributed, and the per-user (in groups),
per-group, and per-channel hourly limits apply on top of the
global budget gate.

Fake Bot API transport (no network, no token) + fake backend
client + MemoryStore, following the existing Telegram tests.
No live CoinGecko calls anywhere here.
"""

from __future__ import annotations

import sys

import pytest

from backend.store import MemoryStore
from backend.telegram.bot_api import BotApi, TelegramApiError
from backend.telegram.budget import (
    TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR,
    TELEGRAM_USER_INVESTIGATIONS_PER_HOUR,
    check_channel_rate,
    check_user_rate,
    reset_fallback_rate_limits,
)
from backend.telegram.formatter import (
    format_channel_publication,
    request_attribution,
)
from backend.telegram.worker import TelegramWorker

MINT = "So11111111111111111111111111111111111111112"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
ORIGIN = "https://tailproof.example"
GROUP_ID = -222
CHANNEL_ID = -100123456789
ALICE = {"id": 7, "username": "alice", "first_name": "Alice"}


class FakeTransport:
    """Fake Bot API transport: records calls, returns canned results."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.sent: list[tuple[int, str]] = []
        self.chats: dict[int, dict] = {}
        self.get_chat_calls: list[int] = []
        self.fail_send_to: set[int] = set()
        self.fail_get_chat = False

    def __call__(self, method, params):
        self.calls.append((method, params))
        if method == "sendMessage":
            if params["chat_id"] in self.fail_send_to:
                raise TelegramApiError(
                    "Telegram Bot API HTTP 403 on sendMessage"
                )
            self.sent.append((params["chat_id"], params["text"]))
            return {"message_id": len(self.sent)}
        if method == "getMe":
            return {"id": 999, "username": "tailproof_test_bot"}
        if method == "getChat":
            self.get_chat_calls.append(params["chat_id"])
            if self.fail_get_chat:
                raise TelegramApiError(
                    "Telegram Bot API HTTP 400 on getChat"
                )
            return dict(self.chats.get(params["chat_id"], {}))
        if method == "answerCallbackQuery":
            return True
        if method == "getUpdates":
            return []
        raise AssertionError(f"unexpected Bot API method {method}")

    def sent_to(self, chat_id: int) -> list[str]:
        return [text for cid, text in self.sent if cid == chat_id]


class FakeBackend:
    """Fake Tailproof backend client (same method surface)."""

    def __init__(self):
        self.investigations: dict[str, dict] = {}
        self.investigate_calls: list[str] = []
        self.assistant_calls: list[dict] = []
        self.compared: tuple[str, str] | None = None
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
        return True

    def create_comparison(self, a, b):
        self.compared = (a, b)
        return {
            "difference_summary": "A has exact liquidity; B is approximate.",
            "comparability_warnings": [],
            "staleness": {},
        }


class FakeBreaker:
    """Fake circuit-breaker module with the exact Tier 1 contract."""

    def __init__(self, *, budget_allowed=True, limits=None):
        self.budget_allowed = budget_allowed
        # limits: {caller-key substring: max allowed calls} — a
        # counting limiter for the key being tested, so the
        # per-user / per-channel counting behaviour is exercised
        # without the process-global fallback windows.
        self.limits = limits or {}
        self.counts: dict[str, int] = {}

    def check_coingecko_budget(self, config):
        return {
            "allowed": self.budget_allowed,
            "used": 100,
            "limit": 500_000,
            "reason": "ok" if self.budget_allowed else "limit_reached",
        }

    def check_caller_rate(self, caller_key, limit_per_hour):
        for substr, limit in self.limits.items():
            if substr in caller_key:
                seen = self.counts.get(caller_key, 0)
                if seen >= limit:
                    return {"allowed": False, "retry_after_s": 3600}
                self.counts[caller_key] = seen + 1
                return {"allowed": True, "retry_after_s": 0}
        return {"allowed": True, "retry_after_s": 0}


def _make_worker(transport, backend, store, *, compare_available=True):
    return TelegramWorker(
        BotApi("fake-token", request_fn=transport),
        backend,
        store,
        frontend_origin=ORIGIN,
        config=None,
        compare_available=compare_available,
        bot_username="tailproof_test_bot",
        bot_id=999,
    )


@pytest.fixture
def channel_env(monkeypatch):
    """Worker + fakes with the group linked to a channel."""
    monkeypatch.setitem(sys.modules, "backend.circuit_breaker", FakeBreaker())
    transport = FakeTransport()
    transport.chats[GROUP_ID] = {
        "id": GROUP_ID,
        "type": "supergroup",
        "title": "Test Group",
        "linked_chat_id": CHANNEL_ID,
    }
    backend = FakeBackend()
    store = MemoryStore()
    worker = _make_worker(transport, backend, store)
    return worker, transport, backend, store


def _message(chat_id, text, chat_type="private", sender=None, title=None):
    chat = {"id": chat_id, "type": chat_type}
    if title is not None:
        chat["title"] = title
    msg = {"message_id": 1, "chat": chat, "text": text}
    if sender is not None:
        msg["from"] = sender
    return {"update_id": 1, "message": msg}


def _channel_post(channel_id, text, title="Test Channel", sender=None):
    chat = {"id": channel_id, "type": "channel", "title": title}
    post = {"message_id": 1, "chat": chat, "text": text}
    if sender is not None:
        post["from"] = sender
    return {"update_id": 2, "channel_post": post}


def _group_investigate(worker, mint=MINT, sender=None):
    worker.handle_update(
        _message(
            GROUP_ID,
            f"/investigate {mint}",
            chat_type="supergroup",
            sender=sender or ALICE,
            title="Test Group",
        )
    )


# -- channel_post routing ---------------------------------------------------

def test_channel_post_non_command_ignored(channel_env):
    worker, transport, backend, _ = channel_env
    worker.handle_update(_channel_post(CHANNEL_ID, "Hello everyone"))
    assert transport.sent == []
    assert backend.investigate_calls == []


def test_channel_post_investigate_publishes_to_channel(channel_env):
    worker, transport, backend, _ = channel_env
    worker.handle_update(_channel_post(CHANNEL_ID, f"/investigate {MINT}"))
    assert backend.investigate_calls == [MINT]
    published = transport.sent_to(CHANNEL_ID)
    assert any("INSUFFICIENT EVIDENCE" in text for text in published)
    assert any("Requested in Test Channel" in text for text in published)
    assert any(f"{ORIGIN}/investigations/inv1" in text for text in published)
    # No other chat is touched, and no getChat is needed: the
    # channel id comes from the update itself.
    assert {cid for cid, _ in transport.sent} == {CHANNEL_ID}
    assert transport.get_chat_calls == []


def test_channel_post_ignores_own_post(channel_env):
    worker, transport, backend, _ = channel_env
    worker.handle_update(
        _channel_post(
            CHANNEL_ID,
            f"/investigate {MINT}",
            sender={"id": 999, "username": "tailproof_test_bot"},
        )
    )
    assert transport.sent == []
    assert backend.investigate_calls == []


def test_channel_post_unknown_command_ignored(channel_env):
    worker, transport, backend, _ = channel_env
    worker.handle_update(_channel_post(CHANNEL_ID, "/help"))
    worker.handle_update(_channel_post(CHANNEL_ID, "/start"))
    worker.handle_update(_channel_post(CHANNEL_ID, "/frobnicate"))
    assert transport.sent == []
    assert backend.investigate_calls == []


def test_channel_post_investigate_refused_when_budget_unknown(channel_env):
    # BRK-2026-12-04-01: the gate reads the API's /health, not the
    # in-process breaker — an exhausted usage there refuses, and
    # the refusal is published to the channel (not the requester).
    worker, transport, backend, _ = channel_env
    backend.health = lambda: {
        "status": "ok",
        "coingecko": {"used": 480000, "limit": 500000},
    }
    worker.handle_update(_channel_post(CHANNEL_ID, f"/investigate {MINT}"))
    assert backend.investigate_calls == []
    published = transport.sent_to(CHANNEL_ID)
    assert len(published) == 1
    assert "monthly allowance" in published[0]


def test_compare_unavailable_is_silent_in_channel(monkeypatch):
    monkeypatch.setitem(sys.modules, "backend.circuit_breaker", FakeBreaker())
    transport = FakeTransport()
    worker = _make_worker(
        transport, FakeBackend(), MemoryStore(), compare_available=False
    )
    worker.handle_update(_channel_post(CHANNEL_ID, "/compare"))
    assert transport.sent == []


def test_channel_post_evidence_publishes_links(channel_env):
    worker, transport, backend, store = channel_env
    worker.handle_update(_channel_post(CHANNEL_ID, f"/investigate {MINT}"))
    transport.sent.clear()
    worker.handle_update(_channel_post(CHANNEL_ID, "/evidence"))
    published = transport.sent_to(CHANNEL_ID)
    assert any("Evidence" in text for text in published)
    assert any(f"{ORIGIN}/investigations/inv1" in text for text in published)


# -- linked discussion group -> channel -------------------------------------

def test_linked_group_investigate_publishes_to_channel(channel_env):
    worker, transport, backend, _ = channel_env
    _group_investigate(worker)
    assert backend.investigate_calls == [MINT]
    assert transport.get_chat_calls == [GROUP_ID]
    published = transport.sent_to(CHANNEL_ID)
    assert any("INSUFFICIENT EVIDENCE" in text for text in published)
    assert any(
        "Requested by @alice in Test Group" in text for text in published
    )
    group = transport.sent_to(GROUP_ID)
    assert any("Investigating" in text for text in group)
    assert any("Published to the linked channel." in text for text in group)
    assert any(
        f"{ORIGIN}/investigations/inv1" in text for text in group
    )


def test_unlinked_group_investigate_replies_in_group(monkeypatch):
    monkeypatch.setitem(sys.modules, "backend.circuit_breaker", FakeBreaker())
    transport = FakeTransport()
    transport.chats[GROUP_ID] = {
        "id": GROUP_ID,
        "type": "supergroup",
        "title": "Test Group",
    }
    worker = _make_worker(transport, FakeBackend(), MemoryStore())
    _group_investigate(worker)
    assert transport.get_chat_calls == [GROUP_ID]
    assert transport.sent_to(CHANNEL_ID) == []
    group = transport.sent_to(GROUP_ID)
    assert any("INSUFFICIENT EVIDENCE" in text for text in group)


def test_get_chat_failure_falls_back_to_group(channel_env):
    worker, transport, backend, _ = channel_env
    transport.fail_get_chat = True
    _group_investigate(worker)
    assert backend.investigate_calls == [MINT]
    assert transport.sent_to(CHANNEL_ID) == []
    group = transport.sent_to(GROUP_ID)
    assert any("INSUFFICIENT EVIDENCE" in text for text in group)


def test_channel_publish_failure_falls_back_to_group(channel_env):
    worker, transport, backend, _ = channel_env
    transport.fail_send_to = {CHANNEL_ID}
    _group_investigate(worker)
    assert backend.investigate_calls == [MINT]
    assert transport.sent_to(CHANNEL_ID) == []
    group = transport.sent_to(GROUP_ID)
    assert any("couldn't publish" in text for text in group)
    assert any("admin with permission" in text for text in group)
    assert any("INSUFFICIENT EVIDENCE" in text for text in group)


def test_group_followup_answered_in_group_not_published(channel_env):
    worker, transport, backend, _ = channel_env
    _group_investigate(worker)
    before = len(transport.sent_to(CHANNEL_ID))
    worker.handle_update(
        _message(
            GROUP_ID,
            "@tailproof_test_bot what's happening with its liquidity?",
            chat_type="supergroup",
            sender=ALICE,
            title="Test Group",
        )
    )
    assert backend.assistant_calls[-1]["session_id"] == "tg--222"
    assert any(
        "Answer about" in text for text in transport.sent_to(GROUP_ID)
    )
    assert len(transport.sent_to(CHANNEL_ID)) == before


def test_group_compare_publishes_to_channel(channel_env):
    worker, transport, backend, _ = channel_env
    _group_investigate(worker, MINT)
    _group_investigate(worker, JOB_MINT)
    transport.sent.clear()
    worker.handle_update(
        _message(
            GROUP_ID,
            "/compare",
            chat_type="supergroup",
            sender=ALICE,
            title="Test Group",
        )
    )
    assert backend.compared == ("inv1", "inv2")
    published = transport.sent_to(CHANNEL_ID)
    assert any("A has exact liquidity" in text for text in published)
    assert any(
        "Requested by @alice in Test Group" in text for text in published
    )
    group = transport.sent_to(GROUP_ID)
    assert any(
        "Comparison published to the linked channel." in text
        for text in group
    )
    assert any(f"{ORIGIN}/investigations/inv1" in text for text in group)
    assert any(f"{ORIGIN}/investigations/inv2" in text for text in group)


# -- rate limits / abuse protection -----------------------------------------

def test_per_user_rate_limit_in_group(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "backend.circuit_breaker",
        FakeBreaker(limits={"user:7": TELEGRAM_USER_INVESTIGATIONS_PER_HOUR}),
    )
    transport = FakeTransport()
    transport.chats[GROUP_ID] = {
        "id": GROUP_ID,
        "type": "supergroup",
        "title": "Test Group",
        "linked_chat_id": CHANNEL_ID,
    }
    worker = _make_worker(transport, FakeBackend(), MemoryStore())
    _group_investigate(worker, MINT)
    _group_investigate(worker, JOB_MINT)
    before = len(transport.sent_to(CHANNEL_ID))
    get_chat_before = len(transport.get_chat_calls)
    _group_investigate(worker, MINT)
    group = transport.sent_to(GROUP_ID)
    assert any("your investigation limit in this chat" in text for text in group)
    assert any("2 per hour" in text for text in group)
    # Third request never reaches the backend or the channel.
    assert len(transport.sent_to(CHANNEL_ID)) == before
    assert len(transport.get_chat_calls) == get_chat_before


def test_per_channel_rate_limit(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "backend.circuit_breaker",
        FakeBreaker(
            limits={"channel:": TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR}
        ),
    )
    transport = FakeTransport()
    transport.chats[GROUP_ID] = {
        "id": GROUP_ID,
        "type": "supergroup",
        "title": "Test Group",
        "linked_chat_id": CHANNEL_ID,
    }
    backend = FakeBackend()
    worker = _make_worker(transport, backend, MemoryStore())
    _group_investigate(worker, MINT)
    _group_investigate(worker, JOB_MINT)
    _group_investigate(worker, MINT)
    assert len(backend.investigate_calls) == 3
    before = len(transport.sent_to(CHANNEL_ID))
    _group_investigate(worker, JOB_MINT)
    assert len(backend.investigate_calls) == 3
    assert len(transport.sent_to(CHANNEL_ID)) == before
    group = transport.sent_to(GROUP_ID)
    assert any("channel has reached its investigation limit" in text for text in group)
    assert any("3 per hour" in text for text in group)


def test_dm_investigate_unchanged_and_not_per_user_limited(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "backend.circuit_breaker",
        FakeBreaker(limits={"telegram:111": 3}),
    )
    transport = FakeTransport()
    backend = FakeBackend()
    worker = _make_worker(transport, backend, MemoryStore())
    for _ in range(3):
        worker.handle_update(_message(111, f"/investigate {MINT}"))
    assert len(backend.investigate_calls) == 3
    assert transport.get_chat_calls == []
    assert transport.sent_to(CHANNEL_ID) == []
    # Fourth DM request is refused by the per-chat limit (3/hour),
    # not by any per-user limit — DMs are one user per chat.
    worker.handle_update(_message(111, f"/investigate {MINT}"))
    assert len(backend.investigate_calls) == 3
    assert any("this chat (3 per hour)" in text for text in transport.sent_to(111))


def test_user_and_channel_rate_fallback_windows(monkeypatch):
    from backend.telegram import budget as budget_module

    monkeypatch.setattr(budget_module, "_load_circuit_breaker", lambda: None)
    reset_fallback_rate_limits()
    assert check_user_rate(7, -222)["allowed"] is True
    assert check_user_rate(7, -222)["allowed"] is True
    denied = check_user_rate(7, -222)
    assert denied["allowed"] is False
    assert denied["retry_after_s"] > 0
    # A different user in the same group has a fresh quota.
    assert check_user_rate(8, -222)["allowed"] is True
    # A different group is a separate quota too.
    assert check_user_rate(7, -333)["allowed"] is True
    reset_fallback_rate_limits()
    for _ in range(TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR):
        assert check_channel_rate(CHANNEL_ID)["allowed"] is True
    denied = check_channel_rate(CHANNEL_ID)
    assert denied["allowed"] is False
    reset_fallback_rate_limits()


# -- formatter ---------------------------------------------------------------

def test_request_attribution_variants():
    assert (
        request_attribution(ALICE, "Test Group")
        == "Requested by @alice in Test Group"
    )
    assert (
        request_attribution({"id": 9, "first_name": "Bob"}, "Test Group")
        == "Requested by Bob in Test Group"
    )
    assert (
        request_attribution({}, "Test Channel")
        == "Requested in Test Channel"
    )


def test_channel_publication_carries_attribution():
    record = {
        "investigation_id": "inv1",
        "status": "completed",
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Liquidity could not be measured exactly.",
        "report_markdown": "Short report.",
        "evidence_entries": [],
    }
    messages = format_channel_publication(
        record, ORIGIN, attribution="Requested by @alice in Test Group"
    )
    assert messages
    assert "Requested by @alice in Test Group" in messages[0]
    assert all(len(m) <= 4096 for m in messages)


def test_bot_api_get_chat():
    transport = FakeTransport()
    transport.chats[GROUP_ID] = {
        "id": GROUP_ID,
        "type": "supergroup",
        "linked_chat_id": CHANNEL_ID,
    }
    bot = BotApi("fake-token", request_fn=transport)
    assert bot.get_chat(GROUP_ID)["linked_chat_id"] == CHANNEL_ID
    assert ("getChat", {"chat_id": GROUP_ID}) in transport.calls
