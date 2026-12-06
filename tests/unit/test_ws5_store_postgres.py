"""WS5 — PostgresStore monitoring tables + claim-by-id (spec §10).

The fake connection emulates the exact SQL statements the store
issues for the four WS5 tables and for ``claim_task`` (same
pattern as tests/unit/test_ws3_store_postgres.py): upserts,
owner/state-scoped selects, dedup-key lookup, and the
row-locked claim. These tests prove the SQL is correct and the
service logic works on Postgres, not just on memory.
Cross-process atomicity rests on the single statements, which
the tests also assert by inspecting the issued SQL. The
live-Postgres run (tests/integration/test_ws5_live_postgres.py)
executes the same statements against real Postgres.
"""

from __future__ import annotations

import json

import pytest

from backend.monitoring import new_subscription
from backend.store import PostgresStore, _SCHEMA
from backend.tasks import new_task

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OWNER = "web:test-user"
OTHER_OWNER = "web:someone-else"

_MONITOR_TABLES = (
    "tailproof_monitor_subscriptions",
    "tailproof_monitor_observations",
    "tailproof_monitor_events",
    "tailproof_monitor_notifications",
)


class _FakeCursor:
    def __init__(self, conn):
        self._conn = conn
        self._result = None
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._conn.executed.append(sql)
        params = params or ()
        tables = self._conn.tables
        if "CREATE TABLE" in sql:
            self._result = None
            self.rowcount = 0
            return
        # D-WS5V-2: savepoint statements are no-ops in the fake.
        if sql.startswith(
            ("SAVEPOINT ", "ROLLBACK TO SAVEPOINT ", "RELEASE SAVEPOINT ")
        ):
            self._result = None
            self.rowcount = 0
            return
        # Integration: the schema advisory lock is a no-op in the
        # fake (no real locking semantics to simulate).
        if sql.startswith("SELECT pg_advisory_xact_lock"):
            self._result = [(True,)]
            self.rowcount = 1
            return
        # -- generic upsert (save_task / monitor rows) ------------------
        if sql.startswith("INSERT INTO tailproof_"):
            table = sql.split()[2]
            if table == "tailproof_task_queue":
                if params[0] in tables[table]:
                    # ON CONFLICT DO NOTHING: no RETURNING row.
                    self._result = None
                else:
                    tables[table][params[0]] = params[2]
                    self._result = [(params[2],)]
                self.rowcount = 1
                return
            tables[table][params[0]] = params[1]
            self._result = None
            self.rowcount = 1
            return
        # -- monitor selects ---------------------------------------------
        for table in _MONITOR_TABLES:
            if sql.startswith(f"SELECT data FROM {table}"):
                rows = list(tables[table].values())
                if "WHERE id = %s" in sql:
                    payload = tables[table].get(params[0])
                    self._result = (
                        [(payload,)] if payload is not None else None
                    )
                    self.rowcount = 1 if payload is not None else 0
                    return
                # Consume filter params in SQL order.
                idx = 0
                if "data->>'owner' = %s" in sql:
                    rows = [
                        p for p in rows
                        if json.loads(p).get("owner") == params[idx]
                    ]
                    idx += 1
                if "data->>'state' = %s" in sql:
                    rows = [
                        p for p in rows
                        if json.loads(p).get("state") == params[idx]
                    ]
                    idx += 1
                if "data->>'subscription_id' = %s" in sql:
                    rows = [
                        p for p in rows
                        if json.loads(p).get("subscription_id")
                        == params[idx]
                    ]
                    idx += 1
                if "data->>'dedup_key' = %s" in sql:
                    rows = [
                        p for p in rows
                        if json.loads(p).get("dedup_key") == params[idx]
                    ]
                    idx += 1
                if "data->>'event_id' = %s" in sql:
                    rows = [
                        p for p in rows
                        if json.loads(p).get("event_id") == params[idx]
                    ]
                    idx += 1
                limit = (
                    params[-1]
                    if params and "LIMIT %s" in sql
                    else None
                )
                if "ORDER BY data->>'observed_at' DESC" in sql:
                    rows.sort(
                        key=lambda p: json.loads(p).get("observed_at", ""),
                        reverse=True,
                    )
                elif "ORDER BY data->>'detected_at' DESC" in sql:
                    rows.sort(
                        key=lambda p: json.loads(p).get("detected_at", ""),
                        reverse=True,
                    )
                else:
                    rows.sort(
                        key=lambda p: json.loads(p).get("created_at", ""),
                        reverse=True,
                    )
                if limit is not None:
                    rows = rows[:limit]
                self._result = [(p,) for p in rows]
                self.rowcount = len(self._result)
                return
        # -- claim_task ----------------------------------------------------
        if sql.startswith("SELECT data FROM tailproof_task_queue"):
            payload = tables["tailproof_task_queue"].get(params[0])
            self._result = [(payload,)] if payload is not None else None
            self.rowcount = 1 if payload is not None else 0
            return
        if sql.startswith("SELECT data FROM tailproof_tasks"):
            payload = tables["tailproof_tasks"].get(params[0])
            self._result = [(payload,)] if payload is not None else None
            self.rowcount = 1 if payload is not None else 0
            return
        if sql.startswith("UPDATE tailproof_task_queue"):
            tables["tailproof_task_queue"][params[2]] = params[0]
            self._result = None
            self.rowcount = 1
            return
        if sql.startswith("UPDATE tailproof_tasks"):
            tables["tailproof_tasks"][params[2]] = params[0]
            self._result = None
            self.rowcount = 1
            return
        raise AssertionError(f"unhandled SQL in fake: {sql[:100]}")

    def fetchone(self):
        if self._result is None:
            return None
        return self._result[0] if self._result else None

    def fetchall(self):
        return list(self._result or [])


class _FakeConnection:
    def __init__(self):
        self.tables = {
            "tailproof_tasks": {},
            "tailproof_task_queue": {},
            **{t: {} for t in _MONITOR_TABLES},
        }
        self.executed = []

    def cursor(self):
        return _FakeCursor(self)

    def commit(self):
        pass

    def close(self):
        pass


def _store():
    conn = _FakeConnection()
    store = PostgresStore(
        "postgresql://user:pass@localhost:5432/tailproof",
        connection_factory=lambda: conn,
    )
    return store, conn


def _subscription(**kwargs):
    kwargs.setdefault("owner", OWNER)
    return new_subscription(
        kwargs.pop("owner"), MINT,
        conditions=[{"type": "liquidity_change_pct", "threshold_pct": 50}],
        now="2026-12-05T00:00:00Z", **kwargs,
    )


def test_schema_adds_the_four_ws5_tables():
    for table in _MONITOR_TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in _SCHEMA


def test_subscription_round_trip_and_owner_state_filters():
    store, conn = _store()
    sub = _subscription()
    store.save_monitor_subscription(sub)
    assert store.get_monitor_subscription(
        sub["subscription_id"]
    )["mint"] == MINT
    assert store.get_monitor_subscription("missing") is None
    assert [
        s["subscription_id"]
        for s in store.list_monitor_subscriptions(owner=OWNER)
    ] == [sub["subscription_id"]]
    assert store.list_monitor_subscriptions(owner=OTHER_OWNER) == []
    assert store.list_monitor_subscriptions(state="paused") == []
    assert store.list_monitor_subscriptions(state="active") != []
    # The owner/state filters are in the SQL, not just in Python.
    assert any("data->>'owner' = %s" in sql for sql in conn.executed)
    assert any("data->>'state' = %s" in sql for sql in conn.executed)


def test_observation_event_notification_round_trips_and_dedup_lookup():
    store, _ = _store()
    sub = _subscription()
    store.save_monitor_subscription(sub)
    observation = {
        "observation_id": "obs-1",
        "subscription_id": sub["subscription_id"],
        "owner": OWNER, "mint": MINT, "status": "collected",
        "observed_at": "2026-12-05T00:00:00Z",
        "investigation_id": "inv-1", "source": "coingecko+solana-rpc",
        "coverage": {"pools_discovered": []},
        "pools": [], "market": {}, "liquidity": {}, "gaps": [],
        "error": None, "created_at": "2026-12-05T00:00:00Z",
        "updated_at": "2026-12-05T00:00:00Z",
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
        "detected_at": "2026-12-05T01:00:00Z",
        "severity_inputs": {}, "dedup_key": "sub-1:liquidity_change:pool-1",
        "status": "detected", "follow_up_task_id": None,
        "investigation_id": None, "notification_id": None,
        "created_at": "2026-12-05T01:00:00Z",
        "updated_at": "2026-12-05T01:00:00Z",
    }
    store.save_monitor_event(event)
    assert store.get_monitor_event("ev-1")["delta"] == "-300"
    assert store.get_monitor_event_by_dedup_key(
        "sub-1:liquidity_change:pool-1"
    )["event_id"] == "ev-1"
    assert store.get_monitor_event_by_dedup_key("other") is None
    assert [
        e["event_id"]
        for e in store.list_monitor_events(sub["subscription_id"])
    ] == ["ev-1"]
    notification = {
        "notification_id": "n-1",
        "subscription_id": sub["subscription_id"],
        "event_id": "ev-1", "owner": OWNER, "channel": "in_app",
        "alert_record": {"title": "t"}, "attempts": 1,
        "status": "sent", "last_error": None,
        "delivered_at": "2026-12-05T01:00:00Z",
        "created_at": "2026-12-05T01:00:00Z",
        "updated_at": "2026-12-05T01:00:00Z",
    }
    store.save_monitor_notification(notification)
    assert store.get_monitor_notification("n-1")["status"] == "sent"
    assert store.get_monitor_notification_by_event("ev-1")[
        "notification_id"] == "n-1"
    assert store.get_monitor_notification_by_event("ev-2") is None


def test_claim_task_claims_by_id_and_refuses_second_claim():
    store, conn = _store()
    task = new_task("objective", OWNER, {"kind": "token_investigation"})
    store.save_task(task)
    store.enqueue_task(task["task_id"])
    # No explicit `now`: the delivery's available_at was stamped
    # at real wall-clock time by enqueue_task, so the claim must
    # use the same real clock to be due.
    claimed = store.claim_task(task["task_id"], "worker-1", 60)
    assert claimed is not None
    claimed_task, delivery = claimed
    assert claimed_task["state"] == "planning"
    assert delivery["status"] == "claimed"
    assert delivery["claimed_by"] == "worker-1"
    # A second claim of the same task refuses: it is no longer pending.
    assert store.claim_task(task["task_id"], "worker-2", 60) is None
    # An unknown task refuses too.
    assert store.claim_task("missing", "worker-2", 60) is None
    # The claim is row-locked in SQL (FOR UPDATE on both rows).
    assert any(
        "SELECT data FROM tailproof_task_queue" in sql
        and "FOR UPDATE" in sql
        for sql in conn.executed
    )
    assert any(
        "SELECT data FROM tailproof_tasks" in sql
        and "FOR UPDATE" in sql
        for sql in conn.executed
    )
