"""G55-B — live-Postgres verification for identity links,
committed as a repeatable test.

The ``tailproof_identity_links`` table (chat_id -> tenant_id)
round-trips on real PostgreSQL: save / get by chat / list by
tenant / re-link replaces / delete. Also verifies the schema
carries the table (16 tables after the WS7 health fix + the D
telegram-updates table, master closure 6 Dec 2026). Gated behind
``TAILPROOF_LIVE_POSTGRES=1`` plus ``DATABASE_URL``, like
tests/integration/test_ws5_live_postgres.py: the default suite
stays fast and needs no database. ``DATABASE_URL`` must name a
DISPOSABLE LOCAL Postgres server — the tests refuse any other
host, so they can never run against production data.

Run (local PostgreSQL 16, $0; user needs CREATEDB):
    TAILPROOF_LIVE_POSTGRES=1 \\
        DATABASE_URL=<redacted>
        python3 -m pytest tests/integration/test_g55_identity_live_postgres.py -q
"""

from __future__ import annotations

import os
import sys
import uuid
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

from backend.identity import (  # noqa: E402
    new_identity_link,
    resolve_telegram_owner,
)
from backend.store import PostgresStore  # noqa: E402

TENANT = "oidc:tailproof-test.eu.auth0.com:auth0|user-123"
OTHER_TENANT = "tenant-b"
CHAT_ID = 111222333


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
    dbname = f"tailproof_g55b_live_{uuid.uuid4().hex[:12]}"
    maint = _db_url("postgres")
    with psycopg.connect(maint, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')
    try:
        yield _db_url(dbname)
    finally:
        with psycopg.connect(maint, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{dbname}"')


def test_g55_identity_links_on_real_postgres(live_db_url):
    """Identity links round-trip on real Postgres."""
    store = PostgresStore(live_db_url)
    store.verify()  # raises if the schema is invalid
    with psycopg.connect(live_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname='public' AND tablename LIKE 'tailproof_%'"
            )
            tables = {row[0] for row in cur.fetchall()}
    assert "tailproof_identity_links" in tables
    assert len(tables) == 16

    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert resolve_telegram_owner(CHAT_ID, store) == f"telegram:{CHAT_ID}"
    link = store.save_identity_link(new_identity_link(CHAT_ID, TENANT))
    assert link["tenant_id"] == TENANT
    assert store.get_identity_link_by_chat(CHAT_ID)["link_id"] == (
        link["link_id"]
    )
    assert resolve_telegram_owner(CHAT_ID, store) == TENANT
    assert len(store.list_identity_links(tenant_id=TENANT)) == 1
    assert store.list_identity_links(tenant_id=OTHER_TENANT) == []
    # A re-link replaces the binding for that chat.
    store.save_identity_link(new_identity_link(CHAT_ID, OTHER_TENANT))
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == (
        OTHER_TENANT
    )
    assert len(store.list_identity_links()) == 1
    assert store.delete_identity_link(CHAT_ID) is True
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert store.delete_identity_link(CHAT_ID) is False
    # Durable, not in-memory: a fresh store over the same DB sees it.
    store.save_identity_link(new_identity_link(CHAT_ID, TENANT))
    fresh = PostgresStore(live_db_url)
    assert fresh.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT
