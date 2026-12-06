"""Master closure workstream D — regression tests (D1–D3).

- D1: Telegram duplicate-update guard. One /start delivered twice
  (restart re-delivery, or two concurrent pollers during a Railway
  redeploy) must produce exactly one reply; one /investigate
  delivered twice must start exactly one investigation. The guard
  is the durable update-id claim in the shared store
  (``claim_telegram_update``), applied in the poll loop
  (``run_forever``) — the offset only confirms on the NEXT
  getUpdates call, so a restart in that window re-delivers, and
  the claim is what skips the second delivery. It lives in the
  poll loop, not in ``handle_update``: the handler tests and the
  E2E harness drive ``handle_update`` directly with reused
  synthetic ids, and those direct calls must keep working.
- D1/D2: graceful shutdown. Both workers exit on SIGTERM/SIGINT
  (Railway stop) between polls/ticks instead of dying mid-reply
  or mid-tick.
- D2: WS5 cooldown scan (D-WS5V-1) — the most recent notification
  for a type must be found even past 100 stored events.
- D2: WS5 dedup race (D-WS5V-2) — a concurrent duplicate that
  passes the lookup and hits the UNIQUE index on dedup_key is
  reported as a duplicate, not a tick failure.

Zero live calls: fake transports/stores throughout, except the
two tests gated behind TAILPROOF_LIVE_POSTGRES=1 + DATABASE_URL,
which run against a disposable LOCAL Postgres only.
"""

from __future__ import annotations

import os
import signal
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.monitor_service import MonitorService  # noqa: E402
from backend.monitor_worker import MonitorWorker  # noqa: E402
from backend.store import MemoryStore  # noqa: E402
from backend.task_service import TaskService  # noqa: E402
from backend.telegram.bot_api import BotApi  # noqa: E402
from backend.telegram.worker import TelegramWorker  # noqa: E402

MINT = "So11111111111111111111111111111111111111112"
ORIGIN = "https://tailproof.example"


# -- shared fakes ------------------------------------------------------------

class FakeTransport:
    """Fake Bot API transport: records sends, returns canned results."""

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
    """Minimal backend stub: /start never calls it."""

    def health(self):
        return {"status": "ok", "coingecko": {"used": 100, "limit": 500000}}

    def compare_supported(self):
        return False


def _worker(store, transport):
    return TelegramWorker(
        BotApi("test-token", request_fn=transport),
        FakeBackend(),
        store,
        frontend_origin=ORIGIN,
        compare_available=False,
    )


def _start_update(update_id, chat_id=111001):
    return {
        "update_id": update_id,
        "message": {
            "message_id": 1,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": 7},
            "text": "/start",
        },
    }


# -- D1: duplicate-update guard -----------------------------------------------

def _run_polling(worker, transport, batches):
    """Drive run_forever() once over scripted getUpdates batches,
    then stop it. ``batches`` is a list of update lists, one per
    poll; later polls return []."""
    transport.batches = list(batches)
    timer = threading.Timer(0.5, worker._stop_requested.set)
    try:
        timer.start()
        worker.run_forever(poll_timeout=30)
    finally:
        timer.cancel()


class PollingTransport(FakeTransport):
    """Fake transport whose getUpdates replays scripted batches."""

    def __init__(self):
        super().__init__()
        self.batches: list[list[dict]] = []

    def __call__(self, method, params):
        if method == "getUpdates":
            self.calls.append((method, params))
            if self.batches:
                return self.batches.pop(0)
            return []
        return super().__call__(method, params)


def test_duplicate_start_update_replies_once():
    """The live D1 defect, reproduced at code level through the
    poll loop: the same update_id delivered twice in one batch
    must produce one reply, not two."""
    store = MemoryStore()
    transport = PollingTransport()
    worker = _worker(store, transport)
    update = _start_update(4242)
    _run_polling(worker, transport, [[update, update]])
    assert len(transport.sent) == 1


def test_distinct_updates_each_reply():
    """The guard keys on update_id: different updates are not
    suppressed."""
    store = MemoryStore()
    transport = PollingTransport()
    worker = _worker(store, transport)
    _run_polling(
        worker, transport, [[_start_update(1), _start_update(2)]]
    )
    assert len(transport.sent) == 2


def test_duplicate_update_skipped_across_worker_instances():
    """Redeploy case: a second worker incarnation sharing the
    store must not re-answer an update the first one handled —
    across two separate poll loops, as across a restart."""
    store = MemoryStore()
    transport = PollingTransport()
    first = _worker(store, transport)
    second = _worker(store, transport)
    update = _start_update(99)
    _run_polling(first, transport, [[update]])
    _run_polling(second, transport, [[update]])
    assert len(transport.sent) == 1


def test_update_without_id_still_handled():
    """Updates with no update_id are always processed, never
    dropped by the guard."""
    store = MemoryStore()
    transport = FakeTransport()
    worker = _worker(store, transport)
    assert worker._claim_update(None) is True
    update = _start_update(5)
    del update["update_id"]
    worker.handle_update(update)
    assert len(transport.sent) == 1


def test_claim_failure_processes_update_anyway():
    """A claim failure must not drop a live update: dedup is
    best-effort, availability wins (fail open)."""

    class FailingClaimStore(MemoryStore):
        def claim_telegram_update(self, update_id):
            raise RuntimeError("store down")

    worker = _worker(FailingClaimStore(), FakeTransport())
    assert worker._claim_update(7) is True


def test_claim_telegram_update_store():
    """Store-level contract: first claim wins, second loses,
    another id is independent."""
    store = MemoryStore()
    assert store.claim_telegram_update(10) is True
    assert store.claim_telegram_update(10) is False
    assert store.claim_telegram_update(11) is True


# -- D1/D2: graceful shutdown -------------------------------------------------

def _restore_signals(orig_term, orig_int):
    signal.signal(signal.SIGTERM, orig_term)
    signal.signal(signal.SIGINT, orig_int)


def test_telegram_worker_stops_on_sigterm():
    """Railway stops with SIGTERM: run_forever must exit
    promptly instead of polling forever."""
    orig_term = signal.getsignal(signal.SIGTERM)
    orig_int = signal.getsignal(signal.SIGINT)
    store = MemoryStore()
    transport = FakeTransport()
    worker = _worker(store, transport)
    timer = threading.Timer(
        0.3, lambda: os.kill(os.getpid(), signal.SIGTERM)
    )
    try:
        timer.start()
        worker.run_forever(poll_timeout=30)
    finally:
        timer.cancel()
        _restore_signals(orig_term, orig_int)


def test_monitor_worker_stops_on_sigterm():
    """Same stop contract for the monitor worker: a SIGTERM
    between ticks ends the loop without starting another tick,
    even with a 60 s poll interval (the wait is interrupted)."""

    class FakeService:
        def __init__(self):
            self.ticks = 0

        def run_due(self):
            self.ticks += 1
            return {"enqueued": [], "expired": []}

        def run_next_observation(self, worker_id):
            return None

        def process_pending_follow_ups(self, worker_id):
            return []

        def record_worker_heartbeat(self, *args, **kwargs):
            return {}

    orig_term = signal.getsignal(signal.SIGTERM)
    orig_int = signal.getsignal(signal.SIGINT)
    service = FakeService()
    worker = MonitorWorker(service)
    timer = threading.Timer(
        0.3, lambda: os.kill(os.getpid(), signal.SIGTERM)
    )
    try:
        timer.start()
        ticks = worker.run_forever(poll_interval_s=60)
    finally:
        timer.cancel()
        _restore_signals(orig_term, orig_int)
    assert ticks == 1
    assert service.ticks == 1


# -- D2: cooldown scan past 100 events (D-WS5V-1) ----------------------------

def _iso(minutes_ago=0):
    return (
        datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_last_notified_at_found_beyond_100_events():
    """101 events, the only notification on the oldest: the
    cooldown must still see it. With the old limit=100 scan
    the oldest event fell outside the window and the cooldown
    failed to suppress."""
    store = MemoryStore()
    service = MonitorService(store, TaskService(store))
    sub_id = "sub-cooldown"
    notified_at = _iso(minutes_ago=10)
    for i in range(101):
        store.save_monitor_event({
            "event_id": f"ev-{i:03d}",
            "subscription_id": sub_id,
            "event_type": "price_change_pct",
            "mint": MINT,
            "owner": "web:user",
            "dedup_key": f"key-{i:03d}",
            "detected_at": _iso(minutes_ago=101 - i),
            # Only the oldest event was ever notified, 10
            # minutes ago — inside the 1 h cooldown.
            "notified_at": notified_at if i == 0 else None,
        })
    assert service._last_notified_at(sub_id, "price_change_pct") == (
        notified_at
    )


# -- D2: dedup race (D-WS5V-2) -----------------------------------------------

# Reconciliation (master closure integration): workstream D's race
# test drove a store whose save_monitor_event RAISED UniqueViolation
# and a ``_save_event_deduped`` wrapper that caught it. Workstream
# B's store is the kept implementation: ``save_monitor_event``
# handles the conflict itself and RETURNS the winner row, so no
# UniqueViolation ever escapes the save. The tests below pin the
# same observable behaviour through that seam instead — a save
# that returns the winner is a duplicate with no second task and
# no second alert, and any other store error still fails loudly.
# See INTEGRATION.md.


class RaceStore(MemoryStore):
    """Simulates the concurrent-duplicate race under B's store
    contract: the first lookup misses (the race window), and
    the save returns the winner row instead of the new event."""

    def __init__(self, winner):
        super().__init__()
        self._winner = winner

    def get_monitor_event_by_dedup_key(self, dedup_key):
        return None

    def save_monitor_event(self, record):
        return dict(self._winner)


def _event(dedup_key="race-key"):
    return {
        "event_id": "ev-race",
        "subscription_id": "sub-race",
        "event_type": "price_change_pct",
        "mint": MINT,
        "owner": "web:user",
        "dedup_key": dedup_key,
        "detected_at": _iso(),
        "status": "detected",
    }


def test_handle_event_save_returning_winner_returns_duplicate():
    """A save that returns the winner row (the store lost a
    dedup race) is a duplicate, not a tick failure — no second
    investigation is started and no second alert is sent."""
    winner = _event()
    winner["event_id"] = "ev-winner"
    store = RaceStore(winner)
    service = MonitorService(store, TaskService(store))
    subscription = {
        "subscription_id": "sub-race",
        "owner": "web:user",
        "cooldown_seconds": 3600,
    }
    outcome = service._handle_event(
        subscription, {}, _event(), "worker-1",
    )
    assert outcome == {
        "outcome": "duplicate",
        "event_id": "ev-winner",
    }


def test_handle_event_propagates_non_dedup_store_errors():
    """A store error that is not a dedup race still fails
    loudly — _handle_event does not swallow it."""

    class BrokenStore(MemoryStore):
        def save_monitor_event(self, record):
            raise ValueError("disk full")

    service = MonitorService(BrokenStore(), TaskService(MemoryStore()))
    subscription = {
        "subscription_id": "sub-race",
        "owner": "web:user",
        "cooldown_seconds": 3600,
    }
    with pytest.raises(ValueError, match="disk full"):
        service._handle_event(subscription, {}, _event(), "worker-1")


# -- live Postgres (gated, disposable local server only) ----------------------

pytestmark_live = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_POSTGRES") != "1"
    or not os.environ.get("DATABASE_URL"),
    reason=(
        "live-Postgres test: set TAILPROOF_LIVE_POSTGRES=1 and "
        "DATABASE_URL to a disposable LOCAL Postgres to run"
    ),
)


def _require_local_scratch_server(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    assert host in ("localhost", "127.0.0.1", "::1"), (
        f"refusing non-local Postgres host {host!r}"
    )
    assert "railway" not in url.lower(), (
        "refusing Railway URL: disposable local server only"
    )


@pytest.fixture
def live_db_url():
    """A throwaway database, created and dropped around the test."""
    import psycopg

    _require_local_scratch_server(os.environ["DATABASE_URL"])
    dbname = f"tailproof_mc_d_live_{uuid.uuid4().hex[:12]}"
    base = os.environ["DATABASE_URL"].rsplit("/", 1)[0]
    maint = base + "/postgres"
    with psycopg.connect(maint, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')
    try:
        yield base + "/" + dbname
    finally:
        with psycopg.connect(maint, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{dbname}"')


@pytestmark_live
def test_claim_telegram_update_on_real_postgres(live_db_url):
    """The durable claim on real Postgres: first claim wins
    across store instances (the redeploy case), and the table
    exists after schema creation."""
    import psycopg

    from backend.store import PostgresStore

    first = PostgresStore(live_db_url)
    first.verify()
    second = PostgresStore(live_db_url)
    assert first.claim_telegram_update(4242) is True
    assert second.claim_telegram_update(4242) is False
    assert second.claim_telegram_update(4243) is True
    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' "
                "AND tablename = 'tailproof_telegram_updates'"
            )
            assert cur.fetchone() is not None


@pytestmark_live
def test_monitor_event_dedup_key_unique_index_on_real_postgres(
    live_db_url,
):
    """The D-WS5V-2 index exists on real Postgres and rejects a
    second event row carrying the same dedup_key. (Index name is
    workstream B's ``..._dedup_key_uidx`` — the kept
    implementation; see INTEGRATION.md.)"""
    import psycopg

    from backend.store import PostgresStore

    store = PostgresStore(live_db_url)
    store.verify()
    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'tailproof_monitor_events' "
                "AND indexname = "
                "'tailproof_monitor_events_dedup_key_uidx'"
            )
            assert cur.fetchone() is not None
            cur.execute(
                "INSERT INTO tailproof_monitor_events"
                " (id, data, created_at, updated_at) VALUES"
                " ('ev-a', '{\"dedup_key\": \"dup-key\"}'::jsonb,"
                " NOW(), NOW())"
            )
            with pytest.raises(psycopg.errors.UniqueViolation):
                cur.execute(
                    "INSERT INTO tailproof_monitor_events"
                    " (id, data, created_at, updated_at) VALUES"
                    " ('ev-b', '{\"dedup_key\": \"dup-key\"}'::jsonb,"
                    " NOW(), NOW())"
                )
        conn.rollback()
