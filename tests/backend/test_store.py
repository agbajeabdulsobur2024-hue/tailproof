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

class _FakeCursor:
    """Minimal psycopg-cursor stand-in backed by in-memory tables."""

    def __init__(self, conn):
        self._conn = conn
        self.executed = []
        self._result = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.executed.append(sql)
        self._conn.executed.append(sql)
        if "CREATE TABLE" in sql:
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
