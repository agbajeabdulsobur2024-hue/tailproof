"""Comparison persistence on both stores (Phase E Tier 1, 2.1).

Covers: ``save_comparison`` / ``get_comparison`` /
``list_comparisons`` on MemoryStore, and the same on
PostgresStore against a mocked connection (same fake-connection
pattern as ``tests/backend/test_store.py``), including the
``tailproof_comparisons`` table in the schema.
"""

from __future__ import annotations

import json

from backend.comparison import build_comparison
from backend.store import MemoryStore, PostgresStore
from test_comparison import MINT_A, MINT_B, _record


class _FakeCursor:
    def __init__(self, conn):
        self._conn = conn
        self._result = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._conn.executed.append(sql)
        if "CREATE TABLE" in sql:
            return
        # Integration: the schema advisory lock is a no-op in the
        # fake (no real locking semantics to simulate).
        if sql.startswith("SELECT pg_advisory_xact_lock"):
            self._result = [(True,)]
            return
        if sql.startswith("INSERT INTO tailproof_comparisons"):
            self._conn.tables["tailproof_comparisons"][params[0]] = params[1]
            return
        if sql.startswith("SELECT data FROM tailproof_comparisons WHERE"):
            payload = self._conn.tables["tailproof_comparisons"].get(params[0])
            self._result = [(payload,)] if payload is not None else None
            return
        if sql.startswith("SELECT data FROM tailproof_comparisons"):
            rows = sorted(
                self._conn.tables["tailproof_comparisons"].items(),
                key=lambda kv: json.loads(kv[1])["created_at"],
                reverse=True,
            )
            self._result = [(payload,) for _, payload in rows[: params[0]]]
            return
        raise AssertionError(f"unexpected SQL in fake cursor: {sql!r}")

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return list(self._result or [])


class _FakeConnection:
    def __init__(self):
        self.tables = {"tailproof_comparisons": {}}
        self.executed = []

    def cursor(self):
        return _FakeCursor(self)

    def commit(self):
        pass

    def close(self):
        pass


def _comparison():
    return build_comparison(_record("aaa", MINT_A), _record("bbb", MINT_B))


def test_memory_store_comparison_round_trip():
    store = MemoryStore()
    record = _comparison()
    store.save_comparison(record)
    fetched = store.get_comparison(record["comparison_id"])
    assert fetched["slot_a_investigation_id"] == "aaa"
    assert fetched["slot_b_investigation_id"] == "bbb"
    assert len(fetched["field_comparisons"]) == 8
    assert store.get_comparison("missing") is None
    assert [c["comparison_id"] for c in store.list_comparisons()] == [
        record["comparison_id"]
    ]


def test_postgres_store_comparison_round_trip_and_schema():
    conn = _FakeConnection()
    store = PostgresStore(
        "postgresql://user:pass@localhost:5432/tailproof",
        connection_factory=lambda: conn,
    )
    record = _comparison()
    store.save_comparison(record)
    assert any(
        "CREATE TABLE IF NOT EXISTS tailproof_comparisons" in s
        for s in conn.executed
    )
    fetched = store.get_comparison(record["comparison_id"])
    assert fetched["slot_a_investigation_id"] == "aaa"
    assert fetched["difference_summary"] == record["difference_summary"]
    assert store.get_comparison("missing") is None
    assert [c["comparison_id"] for c in store.list_comparisons()] == [
        record["comparison_id"]
    ]
    # Upsert: saving again updates, never duplicates.
    record["status"] = "partial"
    store.save_comparison(record)
    assert store.get_comparison(record["comparison_id"])["status"] == "partial"
    assert len(conn.tables["tailproof_comparisons"]) == 1
