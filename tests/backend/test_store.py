"""Store tests: MemoryStore round-trips and PostgresStore against a
mocked connection.

No local Postgres exists, so the Postgres path is tested against a
fake connection that records SQL and stores JSON payloads in memory.
This verifies the SQL shape, JSON serialisation, upsert/get/list
semantics and schema creation. Live verification against real
Postgres happens at Railway deploy (see backend/README.md).
"""

from __future__ import annotations

import json

import pytest

from backend.store import MemoryStore, PostgresStore, new_investigation, new_session


# -- fake Postgres connection ----------------------------------------------
#
# UniqueViolation stand-in: psycopg's errors.UniqueViolation
# carries pgcode "23505"; the store's _is_unique_violation
# accepts either the pgcode or the class name, so this fake
# exercises the real conflict path without the driver.


class UniqueViolation(Exception):
    pgcode = "23505"


class _FakeCursor:
    """Minimal psycopg-cursor stand-in backed by in-memory tables."""

    def __init__(self, conn):
        self._conn = conn
        self.executed = []
        self._result = None
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.executed.append(sql)
        self._conn.executed.append(sql)
        if "CREATE TABLE" in sql:
            return
        # D-WS5V-2: savepoint statements are no-ops in the fake.
        if sql.startswith(
            ("SAVEPOINT ", "ROLLBACK TO SAVEPOINT ", "RELEASE SAVEPOINT ")
        ):
            return
        # Integration: the schema advisory lock is a no-op in the
        # fake (no real locking semantics to simulate).
        if sql.startswith("SELECT pg_advisory_xact_lock"):
            self._result = [(True,)]
            return
        if sql.startswith("INSERT INTO tailproof_monitor_events"):
            record_id, payload = params[0], params[1]
            record = json.loads(payload)
            table = self._conn.tables["tailproof_monitor_events"]
            for existing_payload in table.values():
                existing = json.loads(existing_payload)
                if (
                    existing.get("dedup_key")
                    and existing["dedup_key"] == record.get("dedup_key")
                    and existing["event_id"] != record["event_id"]
                ):
                    # Simulate Postgres: the dedup UNIQUE index
                    # rejects the second row with the same key.
                    raise UniqueViolation(
                        "duplicate key value violates unique "
                        "constraint "
                        "tailproof_monitor_events_dedup_key_uidx "
                        "(simulated)"
                    )
            table[record_id] = payload
            return
        if sql.startswith(
            "SELECT data FROM tailproof_monitor_events"
        ):
            table = self._conn.tables["tailproof_monitor_events"]
            rows = [
                (payload,)
                for payload in table.values()
                if json.loads(payload).get("dedup_key") == params[0]
            ]
            self._result = rows
            return
        if sql.startswith("SELECT data->>'notified_at'"):
            table = self._conn.tables["tailproof_monitor_events"]
            candidates = [
                json.loads(payload)
                for payload in table.values()
                if json.loads(payload).get("subscription_id") == params[0]
                and json.loads(payload).get("event_type") == params[1]
                and json.loads(payload).get("notified_at")
            ]
            candidates.sort(
                key=lambda r: r["notified_at"], reverse=True
            )
            self._result = (
                [(candidates[0]["notified_at"],)] if candidates else []
            )
            return
        if sql.startswith("INSERT INTO tailproof_investigations"):
            record_id, payload = params[0], params[1]
            self._conn.tables["tailproof_investigations"][record_id] = payload
            return
        if sql.startswith("INSERT INTO tailproof_sessions"):
            record_id, payload = params[0], params[1]
            self._conn.tables["tailproof_sessions"][record_id] = payload
            return
        if sql.startswith("SELECT data FROM tailproof_investigations WHERE"):
            payload = self._conn.tables["tailproof_investigations"].get(params[0])
            self._result = [(payload,)] if payload is not None else None
            return
        if sql.startswith("SELECT data FROM tailproof_sessions WHERE"):
            payload = self._conn.tables["tailproof_sessions"].get(params[0])
            self._result = [(payload,)] if payload is not None else None
            return
        if sql.startswith(
            "SELECT data FROM tailproof_transcripts WHERE id = %s FOR UPDATE"
        ):
            payload = self._conn.tables["tailproof_transcripts"].get(params[0])
            self._result = [(payload,)] if payload is not None else None
            return
        if sql.startswith("SELECT data FROM tailproof_transcripts WHERE"):
            payload = self._conn.tables["tailproof_transcripts"].get(params[0])
            self._result = [(payload,)] if payload is not None else None
            return
        if sql.startswith("INSERT INTO tailproof_transcripts"):
            record_id, payload = params[0], params[1]
            if (
                "ON CONFLICT" not in sql
                and record_id in self._conn.tables["tailproof_transcripts"]
            ):
                # Simulate Postgres: a plain INSERT into an existing
                # row dies on the unique violation. An INSERT ...
                # ON CONFLICT (id) DO UPDATE upserts instead.
                raise RuntimeError(
                    "duplicate key value violates unique constraint"
                    " tailproof_transcripts_pkey (simulated)"
                )
            self._conn.tables["tailproof_transcripts"][record_id] = payload
            return
        if sql.startswith("UPDATE tailproof_transcripts SET"):
            payload = params[0]
            record_id = params[2]
            self._conn.tables["tailproof_transcripts"][record_id] = payload
            return
        if sql.startswith("INSERT INTO tailproof_used_link_codes"):
            record_id, payload = params[0], params[1]
            table = self._conn.tables["tailproof_used_link_codes"]
            if record_id in table:
                # Simulate Postgres: INSERT ... ON CONFLICT DO
                # NOTHING RETURNING id yields no row.
                self._result = []
            else:
                table[record_id] = payload
                self._result = [(record_id,)]
            return
        if sql.startswith("SELECT data FROM tailproof_used_link_codes"):
            payload = self._conn.tables["tailproof_used_link_codes"].get(
                params[0]
            )
            self._result = [(payload,)] if payload is not None else None
            return
        if sql.startswith("DELETE FROM tailproof_used_link_codes"):
            table = self._conn.tables["tailproof_used_link_codes"]
            self.rowcount = 1 if table.pop(params[0], None) is not None else 0
            return
        if sql.startswith("SELECT data FROM tailproof_investigations"):
            rows = sorted(
                self._conn.tables["tailproof_investigations"].items(),
                key=lambda kv: json.loads(kv[1])["created_at"],
                reverse=True,
            )
            self._result = [(payload,) for _, payload in rows[: params[0]]]
            return
        raise AssertionError(f"unexpected SQL in fake cursor: {sql!r}")

    def fetchone(self):
        if not self._result:
            return None
        return self._result[0]

    def fetchall(self):
        return list(self._result or [])


class _FakeConnection:
    def __init__(self):
        self.tables = {
            "tailproof_investigations": {},
            "tailproof_sessions": {},
            "tailproof_transcripts": {},
            "tailproof_monitor_events": {},
            "tailproof_used_link_codes": {},
        }
        self.executed = []
        self.commits = 0
        self.closed = False

    def cursor(self):
        return _FakeCursor(self)

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


@pytest.fixture()
def pg_store():
    conn = _FakeConnection()
    store = PostgresStore(
        "postgresql://user:pass@localhost:5432/tailproof",
        connection_factory=lambda: conn,
    )
    return store, conn


# -- MemoryStore ------------------------------------------------------------

def test_memory_store_investigation_round_trip():
    store = MemoryStore()
    record = new_investigation("9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump", None)
    assert record["status"] == "running"
    store.save_investigation(record)
    fetched = store.get_investigation(record["investigation_id"])
    assert fetched == record
    assert store.get_investigation("missing") is None
    fetched["status"] = "completed"
    fetched["verdict"] = "Checks run as described below."
    store.save_investigation(fetched)
    assert store.get_investigation(record["investigation_id"])["status"] == "completed"


def test_memory_store_list_newest_first():
    store = MemoryStore()
    older = new_investigation("mint-a", None)
    older["created_at"] = "2026-12-03T09:00:00Z"
    newer = new_investigation("mint-b", None)
    newer["created_at"] = "2026-12-03T10:00:00Z"
    store.save_investigation(older)
    store.save_investigation(newer)
    items = store.list_investigations()
    assert [i["investigation_id"] for i in items] == [
        newer["investigation_id"],
        older["investigation_id"],
    ]
    assert [i["mint"] for i in store.list_investigations(limit=1)] == ["mint-b"]


def test_memory_store_session_round_trip():
    store = MemoryStore()
    session = new_session()
    session["current_mint"] = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
    session["messages"] = [{"role": "user", "content": "hi"}]
    store.save_session(session)
    fetched = store.get_session(session["session_id"])
    assert fetched["current_mint"] == session["current_mint"]
    assert fetched["messages"] == [{"role": "user", "content": "hi"}]
    assert store.get_session("missing") is None


# -- PostgresStore (mocked connection) --------------------------------------

def test_postgres_store_creates_schema_on_first_use(pg_store):
    store, conn = pg_store
    assert conn.executed == []
    store.save_investigation(new_investigation("mint-a", None))
    assert any("CREATE TABLE IF NOT EXISTS tailproof_investigations" in s for s in conn.executed)
    assert any("CREATE TABLE IF NOT EXISTS tailproof_sessions" in s for s in conn.executed)
    assert any("CREATE TABLE IF NOT EXISTS tailproof_transcripts" in s for s in conn.executed)
    assert conn.commits >= 1
    assert conn.closed


def test_postgres_store_investigation_round_trip(pg_store):
    store, conn = pg_store
    record = new_investigation("mint-a", None)
    record["status"] = "completed"
    record["verdict"] = "Checks run as described below."
    record["report"] = {"mint": "mint-a", "verdict": record["verdict"]}
    store.save_investigation(record)
    fetched = store.get_investigation(record["investigation_id"])
    assert fetched["status"] == "completed"
    assert fetched["verdict"] == "Checks run as described below."
    assert fetched["report"]["mint"] == "mint-a"
    assert store.get_investigation("missing") is None
    # Upsert: saving again updates, never duplicates.
    record["verdict"] = "updated"
    store.save_investigation(record)
    assert store.get_investigation(record["investigation_id"])["verdict"] == "updated"
    assert len(conn.tables["tailproof_investigations"]) == 1


def test_postgres_store_list_and_sessions(pg_store):
    store, _conn = pg_store
    older = new_investigation("mint-a", None)
    older["created_at"] = "2026-12-03T09:00:00Z"
    newer = new_investigation("mint-b", None)
    newer["created_at"] = "2026-12-03T10:00:00Z"
    store.save_investigation(older)
    store.save_investigation(newer)
    items = store.list_investigations(limit=1)
    assert [i["mint"] for i in items] == ["mint-b"]
    session = new_session()
    session["current_mint"] = "mint-a"
    store.save_session(session)
    fetched = store.get_session(session["session_id"])
    assert fetched["current_mint"] == "mint-a"


def test_postgres_store_uses_jsonb_cast(pg_store):
    store, conn = pg_store
    store.save_investigation(new_investigation("mint-a", None))
    inserts = [s for s in conn.executed if s.startswith("INSERT INTO")]
    assert inserts
    assert "%s::jsonb" in inserts[0]


# -- monitor events: D-WS5V-1 (targeted last-notified query) + --------
# -- D-WS5V-2 (dedup UNIQUE constraint / conflict handling) ----------

def _monitor_event(event_id, *, dedup_key="sub-1:liquidity_change:x:v1:-300",
                   event_type="liquidity_change", notified_at=None,
                   detected_at="2026-12-05T01:00:00Z"):
    return {
        "event_id": event_id,
        "subscription_id": "sub-1",
        "owner": "web:test",
        "mint": "So11111111111111111111111111111111111111112",
        "event_type": event_type,
        "dedup_key": dedup_key,
        "detected_at": detected_at,
        "notified_at": notified_at,
        "status": "detected",
    }


def test_memory_store_monitor_event_dedup_save_returns_first_row():
    store = MemoryStore()
    first = store.save_monitor_event(_monitor_event("ev-1"))
    second = store.save_monitor_event(_monitor_event("ev-2"))
    # Same dedup_key, different event_id: the second save loses
    # and returns the FIRST row unchanged — no duplicate row.
    assert second["event_id"] == "ev-1"
    assert len(store.list_monitor_events("sub-1", limit=100)) == 1
    assert store.get_monitor_event("ev-2") is None
    assert store.get_monitor_event_by_dedup_key(
        first["dedup_key"]
    )["event_id"] == "ev-1"


def test_memory_store_monitor_event_resave_same_id_updates():
    store = MemoryStore()
    store.save_monitor_event(_monitor_event("ev-1"))
    updated = store.save_monitor_event(
        _monitor_event("ev-1", notified_at="2026-12-05T01:00:00Z")
    )
    assert updated["event_id"] == "ev-1"
    assert updated["notified_at"] == "2026-12-05T01:00:00Z"
    assert len(store.list_monitor_events("sub-1", limit=100)) == 1


def test_memory_store_get_last_notified_at_ignores_other_types():
    store = MemoryStore()
    store.save_monitor_event(_monitor_event(
        "ev-old", notified_at="2026-12-05T01:00:00Z",
        detected_at="2026-12-05T00:00:00Z",
    ))
    for i in range(105):
        store.save_monitor_event(_monitor_event(
            f"ev-decoy-{i}", event_type="new_pool",
            dedup_key=f"sub-1:new_pool:pool-{i}:v1:x",
            detected_at="2026-12-05T01:01:00Z",
        ))
    assert store.get_last_notified_at(
        "sub-1", "liquidity_change",
    ) == "2026-12-05T01:00:00Z"
    assert store.get_last_notified_at("sub-1", "new_pool") is None
    assert store.get_last_notified_at("sub-2", "liquidity_change") is None


def test_postgres_store_monitor_event_dedup_conflict(pg_store):
    store, conn = pg_store
    first = store.save_monitor_event(_monitor_event("ev-1"))
    assert first["event_id"] == "ev-1"
    second = store.save_monitor_event(_monitor_event("ev-2"))
    assert second["event_id"] == "ev-1"
    assert len(conn.tables["tailproof_monitor_events"]) == 1
    # The conflict path ran through a savepoint, not a bare
    # re-raise: the SQL the fake saw includes the rollback.
    assert any(
        s.startswith("ROLLBACK TO SAVEPOINT") for s in conn.executed
    )


def test_postgres_store_monitor_event_resave_same_id_updates(pg_store):
    store, conn = pg_store
    store.save_monitor_event(_monitor_event("ev-1"))
    updated = store.save_monitor_event(
        _monitor_event("ev-1", notified_at="2026-12-05T01:00:00Z")
    )
    assert updated["event_id"] == "ev-1"
    assert updated["notified_at"] == "2026-12-05T01:00:00Z"
    assert len(conn.tables["tailproof_monitor_events"]) == 1


def test_postgres_store_get_last_notified_at(pg_store):
    store, _conn = pg_store
    store.save_monitor_event(_monitor_event(
        "ev-old", notified_at="2026-12-05T01:00:00Z",
        detected_at="2026-12-05T00:00:00Z",
    ))
    store.save_monitor_event(_monitor_event(
        "ev-new", notified_at="2026-12-05T02:00:00Z",
        dedup_key="sub-1:liquidity_change:y:v1:-400",
        detected_at="2026-12-05T02:00:00Z",
    ))
    assert store.get_last_notified_at(
        "sub-1", "liquidity_change",
    ) == "2026-12-05T02:00:00Z"
    assert store.get_last_notified_at("sub-1", "new_pool") is None
