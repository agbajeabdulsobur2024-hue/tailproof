"""Regression test for the truncated ``tailproof_comparisons`` schema.

P0, 4 Dec 2026: the AI merge (10c306c) botched the store.py conflict
resolution and left the comparisons table as a bare opening line
(``CREATE TABLE IF NOT EXISTS tailproof_comparisons (`` immediately
followed by the transcripts ``CREATE``). Postgres died with
``syntax error at or near "CREATE"`` in ``verify()`` → ``create_store()``
→ ``create_app()``, so the deployed API crash-looped on every replica.
No test caught it because nothing validated ``_SCHEMA`` and nothing ran
``_ensure_schema`` against real Postgres (the suite uses MemoryStore and
mocked connections).

The structural test below runs on every suite run with no database: it
fails on the truncated schema and passes on the complete one. The live
test runs ``_ensure_schema`` against real Postgres when one is available
(same gate as ``test_store_live.py``); point ``DATABASE_URL`` at a
scratch/throwaway database, never production.
"""

from __future__ import annotations

import os
import re

import pytest

from backend.store import _SCHEMA

EXPECTED_TABLES = {
    "tailproof_investigations",
    "tailproof_sessions",
    "tailproof_comparisons",
    "tailproof_transcripts",
    # WS1 durable task foundation (4 Dec 2026): task records, one
    # queue delivery per task, one action row per (task, action).
    "tailproof_tasks",
    "tailproof_task_queue",
    "tailproof_task_actions",
    # WS3 memory (5 Dec 2026): token profiles (one row per
    # owner+mint) + append-only investigation history.
    "tailproof_token_profiles",
    "tailproof_investigation_history",
    # WS5 monitoring (5 Dec 2026): subscriptions, observations,
    # events, notifications.
    "tailproof_monitor_subscriptions",
    "tailproof_monitor_observations",
    "tailproof_monitor_events",
    "tailproof_monitor_notifications",
    # G55-B identity (5 Dec 2026): Telegram chat -> tenant links.
    "tailproof_identity_links",
    # Single-use link codes (6 Dec 2026): one row per consumed
    # code, keyed by the code's SHA-256 fingerprint.
    "tailproof_used_link_codes",
    # WS7 health reporting (6 Dec 2026): one heartbeat row per
    # worker, keyed by worker id (IDs 61/63).
    "tailproof_worker_heartbeats",
    # Master closure D1 (6 Dec 2026): claimed Telegram update
    # ids — the durable duplicate-delivery guard.
    "tailproof_telegram_updates",
}

EXPECTED_COLUMNS = ("id", "data", "created_at", "updated_at")


def _statements(schema: str) -> list[str]:
    return [s.strip() for s in schema.split(";") if s.strip()]


def test_schema_statements_are_complete_create_tables():
    """Every _SCHEMA statement is one complete CREATE TABLE,
    plus the two D-WS5V-2 migration statements.

    Catches a truncated table (bare opening line, missing body/close):
    on the broken schema the comparisons + transcripts text collapses
    into a single statement with two CREATEs, unbalanced parens, and a
    missing table, so this fails three independent ways. The
    migration statements are the exception: a pre-dedupe DELETE and
    the dedup UNIQUE INDEX, both matched exactly below.
    """
    statements = _statements(_SCHEMA)
    assert len(statements) == len(EXPECTED_TABLES) + 2
    migration = [
        s for s in statements if "CREATE TABLE" not in s
    ]
    assert len(migration) == 2
    assert migration[0].startswith(
        "DELETE FROM tailproof_monitor_events a"
    )
    assert "dedup_key" in migration[0]
    assert migration[1].startswith(
        "CREATE UNIQUE INDEX IF NOT EXISTS"
        " tailproof_monitor_events_dedup_key_uidx"
    )
    seen: set[str] = set()
    for stmt in statements:
        if "CREATE TABLE" not in stmt:
            continue
        assert stmt.count("CREATE TABLE") == 1, stmt[:80]
        match = re.match(r"CREATE TABLE IF NOT EXISTS (tailproof_\w+) \(", stmt)
        assert match is not None, stmt[:80]
        seen.add(match.group(1))
        assert stmt.endswith(")"), stmt[:80]
        depth = 0
        for ch in stmt:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            assert depth >= 0, stmt[:80]
        assert depth == 0, stmt[:80]
        body = stmt[stmt.index("(") + 1 : stmt.rindex(")")]
        for column in EXPECTED_COLUMNS:
            assert column in body, (match.group(1), column)
    assert seen == EXPECTED_TABLES


live_postgres = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_POSTGRES") != "1"
    or not os.environ.get("DATABASE_URL"),
    reason=(
        "live-Postgres test: set TAILPROOF_LIVE_POSTGRES=1 and "
        "DATABASE_URL to run"
    ),
)


@live_postgres
def test_ensure_schema_runs_on_real_postgres():
    """_ensure_schema executes on real Postgres; all four tables exist.

    This is the exact production path that died with the truncated
    schema (SyntaxError inside verify()). DATABASE_URL must name a
    scratch/throwaway database, never production.
    """
    import psycopg

    from backend.store import PostgresStore

    url = os.environ["DATABASE_URL"]
    store = PostgresStore(url)
    store.verify()  # raises RuntimeError if the schema is invalid
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename LIKE 'tailproof_%'"
            )
            found = {row[0] for row in cur.fetchall()}
            # D-WS5V-2: the dedup UNIQUE index is part of the
            # schema now — verify() must have created it.
            cur.execute(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND tablename = "
                "'tailproof_monitor_events'"
            )
            indexes = {row[0] for row in cur.fetchall()}
    assert EXPECTED_TABLES <= found
    assert (
        "tailproof_monitor_events_dedup_key_uidx" in indexes
    )
