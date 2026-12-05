"""G55-A — live-Postgres verification for the shared monitoring
worker, committed as a repeatable test.

One worker tick end to end against real PostgreSQL (same gating
as tests/integration/test_ws5_live_postgres.py): a subscription
created over the live store is enqueued, observed, detected
(baseline $500 → current $200, −60% vs 50%), its follow-up runs
through the real WS2 runtime over a fake starter, and the
notification is persisted — then re-read through a fresh store
to prove the state is durable, not in-memory. Gated behind
``TAILPROOF_LIVE_POSTGRES=1`` plus ``DATABASE_URL``; the default
suite stays fast and needs no database. ``DATABASE_URL`` must
name a DISPOSABLE LOCAL Postgres server — the tests refuse any
other host, so they can never run against production data.

Run (local PostgreSQL 16, $0; user needs CREATEDB):
    TAILPROOF_LIVE_POSTGRES=1 \\
        DATABASE_URL=<redacted>
        python3 -m pytest tests/integration/test_g55_live_postgres.py -q
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_POSTGRES") != "1"
    or not os.environ.get("DATABASE_URL"),
    reason=(
        "live-Postgres test: set TAILPROOF_LIVE_POSTGRES=1 and "
        "DATABASE_URL to a disposable LOCAL Postgres to run"
    ),
)

import psycopg  # noqa: E402

from backend.agent_service import build_runtime  # noqa: E402
from backend.monitor_service import MonitorService  # noqa: E402
from backend.monitor_worker import MonitorWorker  # noqa: E402
from backend.store import PostgresStore  # noqa: E402
from backend.task_service import TaskService  # noqa: E402
from test_ws5_monitor_service import (  # noqa: E402
    Clock,
    FakeCollector,
    FakeNotifier,
    FakeStarter,
    PollingStore,
    _collected,
    _full_report,
    _report,
)

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OWNER = "web:test-user"
CONDITIONS = [{"type": "liquidity_change_pct", "threshold_pct": 50}]


def _server_url() -> str:
    return os.environ["DATABASE_URL"]


def _require_local_scratch_server(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    assert host in ("localhost", "127.0.0.1", "::1"), (
        f"refusing non-local Postgres host {host!r}: this test only "
        "runs against a disposable local server, never production"
    )
    assert "railway" not in url.lower(), (
        "refusing Railway URL: this test only runs against a "
        "disposable local server, never production"
    )


def _db_url(dbname: str) -> str:
    base = _server_url()
    return base.rsplit("/", 1)[0] + "/" + dbname


@pytest.fixture
def live_db_url():
    """A throwaway database, created and dropped around the test."""
    _require_local_scratch_server(_server_url())
    dbname = f"tailproof_g55_live_{uuid.uuid4().hex[:12]}"
    maint = _db_url("postgres")
    with psycopg.connect(maint, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')
    try:
        yield _db_url(dbname)
    finally:
        with psycopg.connect(maint, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{dbname}"')


def test_g55_worker_tick_on_real_postgres(live_db_url):
    """One shared-worker tick end to end on real Postgres.

    The fixture observations/events carry observed_at /
    detected_at but no created_at — the production shape from
    extract_observation / detect_events. Before the G55-A store
    fix this crashed on Postgres (KeyError) while MemoryStore
    passed; this test is the regression pin for that parity gap.
    """
    store = PostgresStore(live_db_url)
    store.verify()  # raises if the schema is invalid
    clock = Clock()
    tasks = TaskService(store, now_fn=clock)
    collector = FakeCollector([
        _collected(_full_report()),
        _collected(
            _report(liquidity="200"),
            observed_at="2026-12-05T01:00:00Z",
        ),
    ])
    polling = PollingStore(store, _full_report())
    starter = FakeStarter(polling)
    runtime = build_runtime(tasks, polling, starter, sleep_fn=lambda s: None)
    service = MonitorService(
        store, tasks, collector=collector, runtime=runtime,
        notifier=FakeNotifier(), now_fn=clock,
    )
    worker = MonitorWorker(service)
    sub = service.create_subscription(OWNER, MINT, conditions=CONDITIONS)
    assert sub["state"] == "active"
    clock.now = "2026-12-05T01:00:00Z"
    summary = worker.run_once()
    assert len(summary["enqueued"]) == 1
    assert summary["observations"][0]["events_detected"] == 1
    events = service.list_events(sub["subscription_id"])
    assert len(events) == 1
    assert events[0]["status"] == "notified"
    assert events[0]["follow_up_task_id"]
    follow_up = tasks.get_task(events[0]["follow_up_task_id"])
    assert follow_up["state"] == "completed"
    notifications = service.list_notifications(sub["subscription_id"])
    assert len(notifications) == 1
    assert notifications[0]["status"] == "sent"
    # Durable, not in-memory: a fresh store over the same DB
    # sees the subscription, the event and the notification.
    fresh = PostgresStore(live_db_url)
    assert fresh.get_monitor_subscription(
        sub["subscription_id"]
    )["state"] == "active"
    assert len(fresh.list_monitor_events(
        sub["subscription_id"], limit=20)) == 1
    assert len(fresh.list_monitor_notifications(
        sub["subscription_id"], limit=20)) == 1
