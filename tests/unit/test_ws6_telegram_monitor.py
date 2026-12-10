"""WS6 — Telegram monitoring commands (agent spec §13.3).

/monitor creates a WS5 subscription (explicit, supported
conditions only — no invented thresholds), /watch lists this
chat's subscriptions, /alerts lists this chat's detected events.
Ownership is the Telegram chat id: one chat never sees another
chat's watches or events. With no monitor service wired, the
commands keep the pre-WS6 "not available yet" answer.
"""

from __future__ import annotations

import pytest

from backend.store import MemoryStore
from backend.telegram.bot_api import BotApi
from backend.telegram.worker import TelegramWorker

ORIGIN = "https://tailproof.example"
MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


class FakeTransport:
    def __init__(self):
        self.sent: list[str] = []

    def __call__(self, method, params):
        if method == "sendMessage":
            self.sent.append(params.get("text", ""))
            return {"message_id": len(self.sent)}
        if method == "getMe":
            return {"id": 1, "username": "tailproof_test_bot"}
        return {"ok": True, "result": {}}


class FakeBackend:
    def health(self):
        return {
            "status": "ok",
            "coingecko": {"used": 100, "limit": 500000},
        }


class FakeMonitor:
    """Scripted MonitorService stand-in (owner-scoped like the real one)."""

    def __init__(self):
        self.subscriptions: list[dict] = []
        self.events: dict[str, list[dict]] = {}
        self.calls: list[tuple] = []

    def create_subscription(self, owner, mint, **kwargs):
        self.calls.append(("create", owner, mint, kwargs))
        record = {
            "subscription_id": f"sub-{len(self.subscriptions) + 1}",
            "owner": owner,
            "mint": mint,
            "state": "active",
            "baseline_status": "complete",
            "conditions": kwargs.get("conditions") or [],
        }
        self.subscriptions.append(record)
        return record

    def list_subscriptions(self, owner=None, state=None, limit=100):
        return [
            s for s in self.subscriptions
            if (owner is None or s["owner"] == owner)
            and (state is None or s["state"] == state)
        ][:limit]

    def list_events(self, subscription_id=None, limit=20):
        return list(self.events.get(subscription_id) or [])[:limit]


def _message(chat_id: int, text: str) -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "date": 1700000000,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id, "first_name": "Test"},
            "text": text,
        },
    }


def _worker(monitor=None):
    transport = FakeTransport()
    worker = TelegramWorker(
        BotApi("fake-token", request_fn=transport),
        FakeBackend(),
        MemoryStore(),
        frontend_origin=ORIGIN,
        config=None,
        monitor_service=monitor,
    )
    return worker, transport


def test_monitor_unavailable_without_service():
    worker, transport = _worker()
    worker.handle_update(_message(111, "/monitor"))
    assert "not available yet" in transport.sent[0]
    worker.handle_update(_message(111, "/watch"))
    assert "not available yet" in transport.sent[0]
    worker.handle_update(_message(111, "/alerts"))
    assert "not available yet" in transport.sent[0]


def test_monitor_usage_without_args():
    worker, transport = _worker(FakeMonitor())
    worker.handle_update(_message(111, "/monitor"))
    assert "Usage: /monitor" in transport.sent[0]
    assert "price" in transport.sent[0]


def test_monitor_invalid_mint_rejected():
    worker, transport = _worker(FakeMonitor())
    worker.handle_update(_message(111, "/monitor not-a-mint price 50"))
    assert "valid Solana mint" in transport.sent[0]


def test_monitor_unsupported_metric_shows_usage():
    monitor = FakeMonitor()
    worker, transport = _worker(monitor)
    worker.handle_update(_message(111, f"/monitor {MINT} sentiment 50"))
    assert "Usage: /monitor" in transport.sent[0]
    assert monitor.calls == []


def test_monitor_creates_price_watch_with_explicit_threshold():
    monitor = FakeMonitor()
    worker, transport = _worker(monitor)
    worker.handle_update(_message(111, f"/monitor {MINT} price 50"))
    assert monitor.calls[0][1] == "telegram:111"
    assert monitor.calls[0][2] == MINT
    conditions = monitor.calls[0][3]["conditions"]
    assert conditions == [
        {"type": "price_change_pct", "threshold_pct": 50.0}
    ]
    assert "Watching" in transport.sent[0]
    assert "price changes by 50% or more" in transport.sent[0]
    assert "sub-1" in transport.sent[0]


def test_monitor_trades_metric_maps_to_trade_count():
    monitor = FakeMonitor()
    worker, transport = _worker(monitor)
    worker.handle_update(_message(111, f"/monitor {MINT} trades 25"))
    conditions = monitor.calls[0][3]["conditions"]
    assert conditions == [
        {"type": "trade_count_change_pct", "threshold_pct": 25.0}
    ]


def test_monitor_new_pool_needs_no_threshold():
    monitor = FakeMonitor()
    worker, transport = _worker(monitor)
    worker.handle_update(_message(111, f"/monitor {MINT} new_pool"))
    assert monitor.calls[0][3]["conditions"] == [
        {"type": "new_pool"}
    ]
    assert "a new pool appears" in transport.sent[0]


def test_watch_lists_only_this_chats_subscriptions():
    monitor = FakeMonitor()
    monitor.subscriptions = [
        {
            "subscription_id": "sub-1", "owner": "telegram:111",
            "mint": MINT, "state": "active",
            "conditions": [
                {"type": "price_change_pct", "threshold_pct": 50.0}
            ],
        },
        {
            "subscription_id": "sub-2", "owner": "telegram:222",
            "mint": MINT, "state": "active",
            "conditions": [{"type": "new_pool"}],
        },
    ]
    worker, transport = _worker(monitor)
    worker.handle_update(_message(111, "/watch"))
    assert MINT in transport.sent[0]
    # R5: the watch list renders the plain-English condition label,
    # not the raw backend type name.
    assert "Price changes by at least 50%" in transport.sent[0]
    assert "price_change_pct" not in transport.sent[0]
    # The other chat's watch (new_pool) must not leak into this chat.
    assert "new_pool" not in transport.sent[0]
    assert "A new pool appears" not in transport.sent[0]


def test_watch_empty_state_is_honest():
    worker, transport = _worker(FakeMonitor())
    worker.handle_update(_message(111, "/watch"))
    assert "no watches yet" in transport.sent[0]


def test_alerts_lists_only_owned_events_with_follow_up():
    monitor = FakeMonitor()
    monitor.subscriptions = [
        {"subscription_id": "sub-1", "owner": "telegram:111"},
        {"subscription_id": "sub-2", "owner": "telegram:222"},
    ]
    monitor.events = {
        "sub-1": [{
            "event_id": "ev-1", "subscription_id": "sub-1",
            "mint": MINT, "event_type": "price_change",
            "scope": "pool-1",
            "baseline_value": "1.0", "current_value": "1.6",
            "delta_pct": 60.0, "detected_at": "2026-12-05T10:00:00Z",
            "investigation_id": "inv-9",
        }],
        "sub-2": [{
            "event_id": "ev-2", "subscription_id": "sub-2",
            "mint": MINT, "event_type": "price_change",
            "scope": "pool-1",
            "baseline_value": "1.0", "current_value": "2.0",
            "delta_pct": 100.0, "detected_at": "2026-12-05T10:00:00Z",
            "investigation_id": "inv-8",
        }],
    }
    worker, transport = _worker(monitor)
    worker.handle_update(_message(111, "/alerts"))
    assert "ev-1" not in transport.sent[0]  # event ids are not printed
    assert "inv-9" in transport.sent[0]
    assert "inv-8" not in transport.sent[0]
    # R5: /alerts renders the plain-language describe_event line —
    # the same wording the alert pipeline and the web event list
    # use — not the hand-rolled raw values.
    assert "Price for pool pool-1 changed +60.00% (1.0 -> 1.6 )" in transport.sent[0]
    assert "price_change_pct" not in transport.sent[0]


def test_alerts_empty_state_does_not_invent_changes():
    worker, transport = _worker(FakeMonitor())
    worker.handle_update(_message(111, "/alerts"))
    assert "No changes detected yet" in transport.sent[0]
    assert "never invent" in transport.sent[0]


def test_help_reflects_monitor_availability():
    worker, transport = _worker(FakeMonitor())
    worker.handle_update(_message(111, "/help"))
    assert "Monitoring is available" in transport.sent[0]
    assert "/monitor" in transport.sent[0]
    worker2, transport2 = _worker()
    worker2.handle_update(_message(111, "/help"))
    assert "Monitoring is not available yet" in transport2.sent[0]
