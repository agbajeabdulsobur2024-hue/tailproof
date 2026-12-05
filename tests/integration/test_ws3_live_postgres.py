"""WS3 — live-Postgres verification for the memory tables,
committed as a repeatable test.

Ports the MemoryStore/fake-connection checks for token profiles
and investigation history to real PostgreSQL (same pattern as
tests/integration/test_ws1_live_postgres.py): _ensure_schema
creates the two WS3 tables, profile upsert + owner-scoped reads
work, history append/list/retention work, and the old tables are
untouched. Gated behind ``TAILPROOF_LIVE_POSTGRES=1`` plus
``DATABASE_URL``, like ``tests/backend/test_store_live.py``: the
default suite stays fast and needs no database.

Each test creates its own throwaway database on the server named
by ``DATABASE_URL`` and drops it afterwards. ``DATABASE_URL``
must name a DISPOSABLE LOCAL Postgres server (127.0.0.1 /
localhost) — the tests refuse any other host, so they can never
run against production data or credentials.

Run (local PostgreSQL 16, $0; user needs CREATEDB):
    TAILPROOF_LIVE_POSTGRES=1 \\
    DATABASE_URL=postgresql://<user>:<pass>@127.0.0.1/<db> \\
        python3 -m pytest tests/integration/test_ws3_live_postgres.py -q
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

from backend.agent_memory import (  # noqa: E402
    MAX_HISTORY_PER_MINT_OWNER,
    AgentMemory,
)
from backend.store import PostgresStore  # noqa: E402

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OTHER_MINT = "So11111111111111111111111111111111111111112"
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
    dbname = f"tailproof_ws3_live_{uuid.uuid4().hex[:12]}"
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


def _plus(iso: str, seconds: int) -> str:
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (moment + timedelta(seconds=seconds)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def test_ws3_memory_surface_on_real_postgres(live_db_url):
    """Profiles + history against a REAL PostgreSQL server."""
    store = PostgresStore(live_db_url)
    store.verify()  # raises if the schema is invalid
    memory = AgentMemory(store)
    now = _iso_now()

    # _ensure_schema created the two WS3 tables (and the old ones).
    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' "
                "AND tablename LIKE 'tailproof_%'"
            )
            found = {row[0] for row in cur.fetchall()}
    assert "tailproof_token_profiles" in found
    assert "tailproof_investigation_history" in found
    assert "tailproof_tasks" in found  # WS1 tables untouched

    # Profile upsert + owner-scoped reads.
    profile = memory.save_token_profile(
        OWNER, MINT, name="JOB", symbol="JOB", decimals=6,
        confidence="MEDIUM", pools=["pool-1"],
        investigation_id="inv-1", task_id="task-1", observed_at=now,
    )
    assert profile["mint"] == MINT
    assert memory.get_token_profile(OWNER, MINT)["name"] == "JOB"
    assert memory.get_token_profile(OTHER_OWNER, MINT) is None
    assert [p["mint"] for p in store.list_token_profiles(OWNER)] == [MINT]
    assert store.list_token_profiles(OTHER_OWNER) == []

    # History append: supersedes links the second row to the first;
    # the first row is never edited.
    first = memory.record_investigation(
        owner=OWNER, mint=MINT, task_id="task-1",
        investigation_id="inv-1", verdict="INSUFFICIENT EVIDENCE",
        status="completed", finding_labels=["VERIFIED", "UNKNOWN"],
        evidence_refs=["evidence cg.json sha256 abc"],
        name="JOB", symbol="JOB", decimals=6, confidence="MEDIUM",
        pools=["pool-1"], observed_at=now,
    )["history"]
    second = memory.record_investigation(
        owner=OWNER, mint=MINT, task_id="task-2",
        investigation_id="inv-2", verdict="INSUFFICIENT EVIDENCE",
        status="completed", finding_labels=["UNKNOWN"],
        evidence_refs=[], observed_at=_plus(now, 3600),
    )["history"]
    assert second["supersedes"] == first["history_id"]
    rows = memory.list_investigations(OWNER, MINT)
    assert [r["investigation_id"] for r in rows] == ["inv-2", "inv-1"]
    assert rows[1]["finding_labels"] == ["VERIFIED", "UNKNOWN"]
    assert rows[0]["freshness"].startswith("observed at")
    assert memory.list_investigations(OTHER_OWNER, MINT) == []
    assert memory.list_investigations(OWNER, OTHER_MINT) == []

    # Follow-up load: profile + prior history for the same mint.
    context = memory.load_task_memory(OWNER, MINT)
    assert context["has_prior_context"] is True
    assert context["prior_pools"] == ["pool-1"]
    assert len(context["prior_investigations"]) == 2

    # Bounded retention on real Postgres: rows beyond the cap are
    # dropped, oldest first, and the drop is counted.
    base = _plus(now, 7200)
    pruned_total = 0
    for index in range(MAX_HISTORY_PER_MINT_OWNER):
        result = memory.record_investigation(
            owner=OWNER, mint=MINT, task_id=f"task-x-{index}",
            investigation_id=f"inv-x-{index}", status="completed",
            observed_at=_plus(base, index),
        )
        pruned_total += result["pruned"]
    assert pruned_total == 2  # the two rows above are the excess
    kept = memory.list_investigations(
        OWNER, MINT, limit=MAX_HISTORY_PER_MINT_OWNER + 10
    )
    assert len(kept) == MAX_HISTORY_PER_MINT_OWNER
    kept_ids = {r["investigation_id"] for r in kept}
    assert "inv-1" not in kept_ids and "inv-2" not in kept_ids
    assert f"inv-x-{MAX_HISTORY_PER_MINT_OWNER - 1}" in kept_ids


def test_ws3_schema_rollback_on_real_postgres(live_db_url):
    """Dropping the WS3 tables and re-running _ensure_schema
    recreates them: the schema is CREATE TABLE IF NOT EXISTS, so
    a partial schema self-heals without touching other tables."""
    store = PostgresStore(live_db_url)
    store.verify()
    with psycopg.connect(live_db_url, autocommit=True) as conn:
        conn.execute("DROP TABLE tailproof_token_profiles")
        conn.execute("DROP TABLE tailproof_investigation_history")
    # A fresh store instance re-runs _ensure_schema (the flag is
    # per-instance, like production restarts).
    fresh = PostgresStore(live_db_url)
    fresh.verify()
    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' "
                "AND tablename LIKE 'tailproof_%'"
            )
            found = {row[0] for row in cur.fetchall()}
    assert "tailproof_token_profiles" in found
    assert "tailproof_investigation_history" in found
    assert "tailproof_tasks" in found
