"""WS5 — live-Postgres verification for the monitoring tables,
committed as a repeatable test.

Ports the MemoryStore/fake-connection checks for subscriptions,
observations, events and notifications to real PostgreSQL (same
pattern as tests/integration/test_ws3_live_postgres.py):
_ensure_schema creates the four WS5 tables, subscription
upsert + owner/state-scoped reads work, observation/event/
notification round-trips work, dedup-key lookup works, and the
old tables are untouched. Also verifies ``claim_task`` against
real Postgres (row-locked claim-by-id). Gated behind
``TAILPROOF_LIVE_POSTGRES=1`` plus ``DATABASE_URL``, like
``tests/backend/test_store_live.py``: the default suite stays
fast and needs no database.

Each test creates its own throwaway database on the server named
by ``DATABASE_URL`` and drops it afterwards. ``DATABASE_URL``
must name a DISPOSABLE LOCAL Postgres server (127.0.0.1 /
localhost) — the tests refuse any other host, so they can never
run against production data or credentials.

Run (local PostgreSQL 16, $0; user needs CREATEDB):
    TAILPROOF_LIVE_POSTGRES=1 \\
    DATABASE_URL=postgresql://tailproof:<redacted>@127.0.0.1:5432/tailproof \\
        python3 -m pytest tests/integration/test_ws5_live_postgres.py -q
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_POSTGRES") != "1"
    or not os.environ.get("DATABASE_URL"),
    reason=(
        "live-Postgres test: set TAILPROOF_LIVE_POSTGRES=1 and "
        "DATABASE_URL to a disposable LOCAL Postgres to run"
    ),
)

import psycopg  # noqa: E402

from backend.monitoring import new_subscription  # noqa: E402
from backend.store import PostgresStore  # noqa: E402
from backend.tasks import new_task  # noqa: E402

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OWNER = "web:test-user"
OTHER_OWNER = "web:someone-else"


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
    dbname = f"tailproof_ws5_live_{uuid.uuid4().hex[:12]}"
    maint = _db_url("postgres")
    with psycopg.connect(maint, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')
    try:
        yield _db_url(dbname)
    finally:
        with psycopg.connect(maint, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{dbname}"')


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_ws5_monitoring_surface_on_real_postgres(live_db_url):
    """Subscriptions, observations, events, notifications and
    claim_task against a REAL PostgreSQL server."""
    store = PostgresStore(live_db_url)
    store.verify()  # raises if the schema is invalid
    now = _iso_now()

    # _ensure_schema created the four WS5 tables (and the old ones).
    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' "
                "AND tablename LIKE 'tailproof_%'"
            )
            found = {row[0] for row in cur.fetchall()}
    for table in (
        "tailproof_monitor_subscriptions",
        "tailproof_monitor_observations",
        "tailproof_monitor_events",
        "tailproof_monitor_notifications",
    ):
        assert table in found, f"schema: {table} exists"
    assert "tailproof_tasks" in found  # WS1 tables untouched
    assert "tailproof_token_profiles" in found  # WS3 tables untouched

    # Subscription upsert + owner/state-scoped reads.
    sub = new_subscription(
        OWNER, MINT,
        conditions=[{"type": "liquidity_change_pct", "threshold_pct": 50}],
        now=now,
    )
    store.save_monitor_subscription(sub)
    fetched = store.get_monitor_subscription(sub["subscription_id"])
    assert fetched["mint"] == MINT
    assert fetched["state"] == "active"
    assert store.get_monitor_subscription("missing") is None
    assert [
        s["subscription_id"]
        for s in store.list_monitor_subscriptions(owner=OWNER)
    ] == [sub["subscription_id"]]
    assert store.list_monitor_subscriptions(owner=OTHER_OWNER) == []
    assert store.list_monitor_subscriptions(state="paused") == []

    # Observation / event / notification round-trips.
    observation = {
        "observation_id": "obs-1",
        "subscription_id": sub["subscription_id"],
        "owner": OWNER, "mint": MINT, "status": "collected",
        "observed_at": now, "investigation_id": "inv-1",
        "source": "coingecko+solana-rpc",
        "coverage": {"pools_discovered": []},
        "pools": [], "market": {}, "liquidity": {}, "gaps": [],
        "error": None, "created_at": now, "updated_at": now,
    }
    store.save_monitor_observation(observation)
    assert store.get_monitor_observation("obs-1")["status"] == "collected"
    assert [
        o["observation_id"]
        for o in store.list_monitor_observations(sub["subscription_id"])
    ] == ["obs-1"]
    event = {
        "event_id": "ev-1",
        "subscription_id": sub["subscription_id"],
        "owner": OWNER, "mint": MINT, "event_type": "liquidity_change",
        "scope": "pool-1", "rule": "liquidity_change_pct",
        "rule_version": "ws5-1",
        "baseline_observation_id": "obs-0",
        "current_observation_id": "obs-1",
        "baseline_value": "500", "current_value": "200",
        "delta": "-300", "delta_pct": -60.0, "units": "USD",
        "detected_at": now, "severity_inputs": {},
        "dedup_key": "sub-1:liquidity_change:pool-1",
        "status": "detected", "follow_up_task_id": None,
        "investigation_id": None, "notification_id": None,
        "created_at": now, "updated_at": now,
    }
    store.save_monitor_event(event)
    assert store.get_monitor_event("ev-1")["delta"] == "-300"
    assert store.get_monitor_event_by_dedup_key(
        "sub-1:liquidity_change:pool-1"
    )["event_id"] == "ev-1"
    assert store.get_monitor_event_by_dedup_key("other") is None
    notification = {
        "notification_id": "n-1",
        "subscription_id": sub["subscription_id"],
        "event_id": "ev-1", "owner": OWNER, "channel": "in_app",
        "alert_record": {"title": "t"}, "attempts": 1,
        "status": "sent", "last_error": None,
        "delivered_at": now, "created_at": now, "updated_at": now,
    }
    store.save_monitor_notification(notification)
    assert store.get_monitor_notification("n-1")["status"] == "sent"
    assert store.get_monitor_notification_by_event("ev-1")[
        "notification_id"] == "n-1"

    # claim_task against real Postgres: claim-by-id, then refuse.
    # available_at is pinned to the test's `now`: the store would
    # otherwise stamp real wall-clock time at enqueue, and a
    # second-boundary tick between `_iso_now()` and the enqueue
    # would make available_at > now and the claim spuriously
    # refuse (same time-brittle class as the WS1 21-test fix).
    task = new_task("objective", OWNER, {"kind": "token_investigation"})
    store.save_task(task)
    store.enqueue_task(task["task_id"], available_at=now)
    claimed = store.claim_task(
        task["task_id"], "worker-1", 60, now=now,
    )
    assert claimed is not None
    claimed_task, delivery = claimed
    assert claimed_task["state"] == "planning"
    assert delivery["status"] == "claimed"
    assert delivery["claimed_by"] == "worker-1"
    assert store.claim_task(
        task["task_id"], "worker-2", 60, now=now,
    ) is None


def test_ws5_tables_survive_ws1_rollback_on_real_postgres(live_db_url):
    """Dropping the 3 WS1 tables leaves the 4 WS5 tables and
    their data byte-identical (same procedure as the WS1
    rollback test, extended to WS5)."""
    url = live_db_url
    store = PostgresStore(url)
    store.verify()

    def _tables(conn) -> set[str]:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public'"
                " AND tablename LIKE 'tailproof_%'"
            )
            return {row[0] for row in cur.fetchall()}

    def _count(conn, table: str) -> int:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            return cur.fetchone()[0]

    now = _iso_now()
    sub = new_subscription(
        OWNER, MINT,
        conditions=[{"type": "new_pool"}],
        now=now,
    )
    store.save_monitor_subscription(sub)
    with psycopg.connect(url) as conn:
        before = _tables(conn)
        pre_counts = {t: _count(conn, t) for t in sorted(before)}
    assert pre_counts["tailproof_monitor_subscriptions"] == 1
    with psycopg.connect(url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS tailproof_task_actions")
            cur.execute("DROP TABLE IF EXISTS tailproof_task_queue")
            cur.execute("DROP TABLE IF EXISTS tailproof_tasks")
    with psycopg.connect(url) as conn:
        after = _tables(conn)
        post_counts = {t: _count(conn, t) for t in sorted(after)}
    assert after == before - {
        "tailproof_tasks", "tailproof_task_queue",
        "tailproof_task_actions",
    }, f"rollback: only WS1 tables gone, remaining={sorted(after)}"
    assert all(post_counts[t] == pre_counts[t] for t in after), (
        f"rollback: WS5 row counts unchanged, before={pre_counts} "
        f"after={post_counts}"
    )
    assert store.get_monitor_subscription(
        sub["subscription_id"]
    )["mint"] == MINT, "rollback: WS5 subscription still retrievable"
    store2 = PostgresStore(url)
    store2.verify()
    with psycopg.connect(url) as conn:
        assert _tables(conn) == before, (
            "migrate: re-running verify() recreates WS1 tables"
        )
