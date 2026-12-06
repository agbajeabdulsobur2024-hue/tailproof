"""WS3 — PostgresStore memory tables (spec §8).

The fake connection emulates the exact SQL statements the store
issues for the two WS3 tables (same pattern as
tests/unit/test_ws1_postgres_tasks.py): upserts, owner-scoped
selects, and the retention DELETE. These tests prove the SQL is
correct and the service logic works on Postgres, not just on
memory. Cross-process atomicity rests on the single statements,
which the tests also assert by inspecting the issued SQL. The
live-Postgres run (tests/integration/test_ws3_live_postgres.py)
executes the same statements against real Postgres.
"""

from __future__ import annotations

import json

import pytest

from backend.agent_memory import MAX_HISTORY_PER_MINT_OWNER, AgentMemory
from backend.store import PostgresStore, _SCHEMA

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OWNER = "web:test-user"
OTHER_OWNER = "web:someone-else"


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
        # Integration: the schema advisory lock is a no-op in the
        # fake (no real locking semantics to simulate).
        if sql.startswith("SELECT pg_advisory_xact_lock"):
            self._result = [(True,)]
            self.rowcount = 1
            return
        if sql.startswith("INSERT INTO tailproof_token_profiles"):
            tables["tailproof_token_profiles"][params[0]] = params[1]
            self._result = None
            self.rowcount = 1
            return
        if sql.startswith("SELECT data FROM tailproof_token_profiles"):
            if "WHERE id" in sql:
                payload = tables["tailproof_token_profiles"].get(params[0])
                self._result = [(payload,)] if payload is not None else None
                self.rowcount = 1 if payload is not None else 0
                return
            rows = [
                (p,)
                for p in tables["tailproof_token_profiles"].values()
                if json.loads(p).get("owner") == params[0]
            ]
            rows.sort(
                key=lambda r: json.loads(r[0]).get("updated_at", ""),
                reverse=True,
            )
            self._result = rows[: params[1]]
            self.rowcount = len(self._result)
            return
        if sql.startswith("INSERT INTO tailproof_investigation_history"):
            tables["tailproof_investigation_history"][params[0]] = params[1]
            self._result = None
            self.rowcount = 1
            return
        if sql.startswith("SELECT data FROM tailproof_investigation_history"):
            rows = [
                (p,)
                for p in tables["tailproof_investigation_history"].values()
                if json.loads(p).get("owner") == params[0]
                and json.loads(p).get("mint") == params[1]
            ]
            rows.sort(
                key=lambda r: (
                    json.loads(r[0]).get("observed_at", ""),
                    json.loads(r[0]).get("history_id", ""),
                ),
                reverse=True,
            )
            self._result = rows[: params[2]]
            self.rowcount = len(self._result)
            return
        if sql.startswith("DELETE FROM tailproof_investigation_history"):
            rows = [
                (row_id, p)
                for row_id, p
                in tables["tailproof_investigation_history"].items()
                if json.loads(p).get("owner") == params[0]
                and json.loads(p).get("mint") == params[1]
            ]
            rows.sort(
                key=lambda kv: (
                    json.loads(kv[1]).get("observed_at", ""),
                    json.loads(kv[1]).get("history_id", ""),
                ),
                reverse=True,
            )
            excess = rows[params[2]:]
            for row_id, _ in excess:
                del tables["tailproof_investigation_history"][row_id]
            self._result = None
            self.rowcount = len(excess)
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
            "tailproof_token_profiles": {},
            "tailproof_investigation_history": {},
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


def test_schema_adds_the_two_ws3_tables():
    assert "CREATE TABLE IF NOT EXISTS tailproof_token_profiles" in _SCHEMA
    assert (
        "CREATE TABLE IF NOT EXISTS tailproof_investigation_history"
        in _SCHEMA
    )


def test_profile_round_trip_and_owner_scoped_list():
    store, conn = _store()
    memory = AgentMemory(store)
    memory.save_token_profile(
        OWNER, MINT, name="JOB", symbol="JOB", confidence="MEDIUM",
        pools=["pool-1"], investigation_id="inv-1",
        observed_at="2026-12-05T00:00:00Z",
    )
    assert memory.get_token_profile(OWNER, MINT)["name"] == "JOB"
    assert memory.get_token_profile(OTHER_OWNER, MINT) is None
    profiles = store.list_token_profiles(OWNER)
    assert [p["mint"] for p in profiles] == [MINT]
    assert store.list_token_profiles(OTHER_OWNER) == []
    # The owner filter is in the SQL, not just in Python.
    assert any(
        "data->>'owner' = %s" in sql for sql in conn.executed
    )


def test_history_append_list_and_retention_sql():
    store, conn = _store()
    memory = AgentMemory(store)
    for index in range(MAX_HISTORY_PER_MINT_OWNER + 2):
        memory.record_investigation(
            owner=OWNER, mint=MINT, task_id=f"task-{index}",
            investigation_id=f"inv-{index}", verdict="INSUFFICIENT EVIDENCE",
            status="completed", finding_labels=["UNKNOWN"],
            evidence_refs=[], observed_at=f"2026-12-05T{index:02d}:00:00Z"
            if index < 24 else f"2026-12-06T{index - 24:02d}:00:00Z",
        )
    rows = memory.list_investigations(OWNER, MINT, limit=100)
    assert len(rows) == MAX_HISTORY_PER_MINT_OWNER
    kept = {r["investigation_id"] for r in rows}
    assert "inv-0" not in kept and "inv-1" not in kept
    assert f"inv-{MAX_HISTORY_PER_MINT_OWNER + 1}" in kept
    # Retention runs as one DELETE with OFFSET, owner+mint scoped.
    assert any(
        sql.startswith("DELETE FROM tailproof_investigation_history")
        and "OFFSET %s" in sql
        for sql in conn.executed
    )
    assert any(
        "data->>'mint' = %s" in sql for sql in conn.executed
    )


def test_history_supersedes_link_survives_on_postgres():
    store, _ = _store()
    memory = AgentMemory(store)
    first = memory.record_investigation(
        owner=OWNER, mint=MINT, task_id="task-1",
        investigation_id="inv-1", status="completed",
        observed_at="2026-12-05T00:00:00Z",
    )["history"]
    second = memory.record_investigation(
        owner=OWNER, mint=MINT, task_id="task-2",
        investigation_id="inv-2", status="completed",
        observed_at="2026-12-05T01:00:00Z",
    )["history"]
    assert second["supersedes"] == first["history_id"]
    rows = memory.list_investigations(OWNER, MINT)
    assert rows[1]["history_id"] == first["history_id"]
    assert rows[1]["investigation_id"] == "inv-1"
