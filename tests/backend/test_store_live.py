"""Live-Postgres store tests: PostgresStore against a REAL PostgreSQL.

Gated behind ``TAILPROOF_LIVE_POSTGRES=1`` plus ``DATABASE_URL`` so the
default suite stays fast and needs no database. The test creates a
throwaway database (``tailproof_live_test_<uuid>``) on the server named
by DATABASE_URL, runs the round-trips + restart-survival checks
against it, then drops it. No live external calls; the seeded JOB
record comes from the repo's own write-once evidence (Track D's
seed_job.build_job_record, 08:29:11Z check JSON).

Run (local PostgreSQL 16, $0 apt install; user needs CREATEDB):
    DATABASE_URL=postgresql://tailproof:tailproof-local@127.0.0.1:5432/tailproof \\
    TAILPROOF_LIVE_POSTGRES=1 .venv/bin/python -m pytest tests/backend/test_store_live.py -q
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path.home() / "workspace" / "tailproof-terminal-plan"))

pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_POSTGRES") != "1"
    or not os.environ.get("DATABASE_URL"),
    reason=(
        "live-Postgres test: set TAILPROOF_LIVE_POSTGRES=1 and "
        "DATABASE_URL to run"
    ),
)

from backend.store import PostgresStore, create_store, new_investigation, new_session  # noqa: E402


def _server_url() -> str:
    # DATABASE_URL names a database on the server; the throwaway DB
    # is created on the same server via the maintenance database.
    return os.environ["DATABASE_URL"]


def _db_url(dbname: str) -> str:
    base = _server_url()
    return base.rsplit("/", 1)[0] + "/" + dbname


@pytest.fixture
def live_db_url():
    """A throwaway database, created and dropped around the test."""
    import psycopg

    dbname = f"tailproof_live_test_{uuid.uuid4().hex[:12]}"
    maint = _db_url("postgres")
    with psycopg.connect(maint, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')
    try:
        yield _db_url(dbname)
    finally:
        with psycopg.connect(maint, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{dbname}"')


def test_live_postgres_round_trips_and_restart_survival(live_db_url):
    # Isolated seed import: a direct `from seed_job import ...` inserts
    # the stale tailproof-product-ux/src at sys.path[0] (no
    # tailproof.ai.interpreter there), which breaks any later
    # `import tailproof...` in this process when the live tests run as
    # a small subset. The helper restores sys.path exactly.
    from tests._seed_job_isolated import seed_job_record

    store = PostgresStore(live_db_url)
    store.verify()

    job = seed_job_record()
    store.save_investigation(job)
    got = store.get_investigation(job["investigation_id"])
    assert got is not None and got["status"] == "completed"
    assert got["report"]["liquidity_observations"][0]["classification"] == "EXACT"
    assert got["report"]["liquidity_observations"][0][
        "boundary_liquidity_usd"
    ].startswith("131859.")
    assert len(got["evidence_entries"]) == 5

    session = new_session()
    session["current_mint"] = job["mint"]
    session["current_investigation_id"] = job["investigation_id"]
    session["messages"] = [{"role": "user", "content": "Is the volume suspicious?"}]
    store.save_session(session)

    # Restart survival: a brand-new store instance, new connections.
    store2 = PostgresStore(live_db_url)
    got2 = store2.get_investigation(job["investigation_id"])
    assert got2 is not None and got2["status"] == "completed"
    assert got2["report"]["mint"] == job["mint"]
    got_s2 = store2.get_session(session["session_id"])
    assert got_s2 is not None
    assert got_s2["current_investigation_id"] == job["investigation_id"]
    assert len(got_s2["messages"]) == 1

    listed = store2.list_investigations(limit=10)
    assert listed[0]["investigation_id"] == job["investigation_id"]


def test_live_postgres_concurrent_schema_init_does_not_deadlock(
    live_db_url,
):
    """Concurrent fresh-store schema initialisation is safe.

    Integration regression (6 Dec 2026): _ensure_schema runs on
    EVERY fresh store instance, so 8 threads each with their own
    store ran the _SCHEMA DDL concurrently. With the D-WS5V-2
    migration in _SCHEMA (unconditional pre-dedupe DELETE +
    CREATE UNIQUE INDEX), 5/8 concurrent verify() calls failed —
    DeadlockDetected on ShareLock and UniqueViolation from two
    sessions both creating the index. The advisory lock in
    _ensure_schema serialises initialisation; all 8 must succeed.
    """
    import threading

    errors: list[str] = []

    def _verify() -> None:
        try:
            PostgresStore(live_db_url).verify()
        except Exception as exc:  # noqa: BLE001 - collected, asserted below
            errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=_verify) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not errors, f"concurrent verify() failed: {errors}"
    # And the schema is the one schema: the dedup UNIQUE index exists.
    import psycopg

    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'tailproof_monitor_events' "
                "AND indexname = "
                "'tailproof_monitor_events_dedup_key_uidx'"
            )
            assert cur.fetchone() is not None


def test_live_postgres_used_link_code_survives_restart(live_db_url):
    """Single-use link codes on real Postgres: the first claim wins
    across store instances (the redeploy / separate-process case),
    and the table exists after schema creation. Gated behind
    TAILPROOF_LIVE_POSTGRES=1 + DATABASE_URL like the other live
    tests in this file."""
    import psycopg

    from backend.identity import (
        link_code_fingerprint,
        new_used_link_code,
    )

    first = PostgresStore(live_db_url)
    first.verify()
    second = PostgresStore(live_db_url)
    fingerprint = link_code_fingerprint("v1.test-code-for-live-postgres")
    record = new_used_link_code(fingerprint, "tenant-live", 4242)
    assert first.claim_used_link_code(fingerprint, record) is True
    assert second.is_used_link_code(fingerprint) is True
    assert second.claim_used_link_code(fingerprint, record) is False
    assert second.release_used_link_code(fingerprint) is True
    assert second.is_used_link_code(fingerprint) is False
    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' "
                "AND tablename = 'tailproof_used_link_codes'"
            )
            assert cur.fetchone() is not None


def test_live_postgres_failure_modes(live_db_url):
    bad = PostgresStore("postgresql://tailproof:tailproof-local@127.0.0.1:5999/nope")
    assert bad.ping() is False
    with pytest.raises(RuntimeError):
        bad.verify()
    with pytest.raises(RuntimeError):
        create_store(
            "postgresql://tailproof:tailproof-local@127.0.0.1:5999/nope",
            require_postgres=True,
        )
    with pytest.raises(RuntimeError):
        create_store(None, require_postgres=True)

    # A second, still-running record is reconciled by app startup.
    from fastapi.testclient import TestClient

    from backend.config import BackendConfig
    from backend.main import create_app

    store = PostgresStore(live_db_url)
    orphan = new_investigation("9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump", None)
    store.save_investigation(orphan)
    config = BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=Path("/tmp/tp-evidence"),
        coingecko_key_configured=False,
        llm_provider_configured=False,
    )
    client = TestClient(create_app(config=config, store=PostgresStore(live_db_url)))
    resp = client.get(f"/api/investigations/{orphan['investigation_id']}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "failed"
    assert "restart" in resp.json()["error"]
