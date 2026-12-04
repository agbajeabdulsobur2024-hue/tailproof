"""Postgres production-guard tests (D-30).

Production must fail startup loudly — never silently fall back to
MemoryStore — when DATABASE_URL is missing, invalid, unreachable,
or the schema cannot be initialised. Development and tests keep
deliberate MemoryStore use. /health must name the active store.

The Postgres success path is tested against a fake connection
injected by patching ``psycopg.connect`` (no local Postgres exists).
Live verification against real Postgres happens at Railway deploy.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import backend.main as main_module
from backend.config import BackendConfig, load_backend_config
from backend.main import create_app
from backend.store import MemoryStore, PostgresStore, create_store


# -- fake connection ---------------------------------------------------------

class _GuardFakeCursor:
    def __init__(self, conn):
        self._conn = conn
        self._result = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._conn.executed.append(sql)
        if self._conn.fail_on and self._conn.fail_on in sql:
            raise RuntimeError(f"simulated failure: {sql[:40]}")
        if sql.strip().upper().startswith("SELECT 1"):
            self._result = [(1,)]

    def fetchone(self):
        return (self._result or [None])[0]

    def fetchall(self):
        return list(self._result or [])


class _GuardFakeConnection:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.executed = []
        self.closed = False

    def cursor(self):
        return _GuardFakeCursor(self)

    def commit(self):
        pass

    def close(self):
        self.closed = True


# -- helpers -----------------------------------------------------------------

def _config(tmp_path, *, environment="development", database_url=None,
              accounting_path=None):
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=database_url,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=accounting_path,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        environment=environment,
    )


@pytest.fixture(autouse=True)
def _reset_health_cache():
    # /health caches the database ping for 30 s; reset between tests
    # so one test's cached verdict cannot leak into the next.
    main_module._db_cache["at"] = 0.0
    main_module._db_cache["value"] = None
    yield
    main_module._db_cache["at"] = 0.0
    main_module._db_cache["value"] = None


@pytest.fixture()
def _no_coingecko(monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )


# -- production guard: missing / invalid / unreachable -----------------------

def test_production_missing_database_url_fails_startup(tmp_path):
    config = _config(tmp_path, environment="production", database_url=None)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app(config=config, engine_runner=lambda m, p: {})


def test_create_store_require_postgres_missing_raises():
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_store(None, require_postgres=True)


def test_production_invalid_database_url_fails_startup(tmp_path):
    config = _config(
        tmp_path, environment="production", database_url="not-a-valid-dsn"
    )
    with pytest.raises(RuntimeError, match="unreachable|not ready"):
        create_app(config=config, engine_runner=lambda m, p: {})


def test_production_unreachable_database_fails_startup(tmp_path):
    config = _config(
        tmp_path,
        environment="production",
        database_url="postgresql://user:pass@127.0.0.1:1/tailproof",
    )
    with pytest.raises(RuntimeError, match="unreachable"):
        create_app(config=config, engine_runner=lambda m, p: {})


def test_production_schema_failure_fails_startup(tmp_path, monkeypatch):
    conn = _GuardFakeConnection(fail_on="CREATE TABLE")
    monkeypatch.setattr(
        "psycopg.connect", lambda *args, **kwargs: conn
    )
    config = _config(
        tmp_path,
        environment="production",
        database_url="postgresql://user:pass@localhost:5432/tailproof",
    )
    with pytest.raises(RuntimeError, match="not ready"):
        create_app(config=config, engine_runner=lambda m, p: {})


# -- production guard: success path ------------------------------------------

def test_production_postgres_startup_succeeds_and_health_names_it(
    tmp_path, monkeypatch, _no_coingecko
):
    conn = _GuardFakeConnection()
    monkeypatch.setattr(
        "psycopg.connect", lambda *args, **kwargs: conn
    )
    config = _config(
        tmp_path,
        environment="production",
        database_url="postgresql://user:pass@localhost:5432/tailproof",
        # D-28.7 accounting enforcement (BEI-2026-12-04-01):
        # production requires a durable accounting path, mirroring
        # the live deploy (/app/evidence/accounting.json).
        accounting_path=tmp_path / "accounting.json",
    )
    app = create_app(config=config, engine_runner=lambda m, p: {})
    # Schema was verified at startup, before traffic.
    assert any("CREATE TABLE IF NOT EXISTS" in s for s in conn.executed)
    assert any("tailproof_investigations" in s for s in conn.executed)
    assert any("tailproof_sessions" in s for s in conn.executed)
    client = TestClient(app)
    body = client.get("/health").json()
    assert body["store"] == "postgres"
    assert body["database"] == {"status": "ok"}


def test_health_reports_database_unavailable_when_ping_fails(
    tmp_path, _no_coingecko
):
    conn = _GuardFakeConnection(fail_on="SELECT 1")
    store = PostgresStore(
        "postgresql://user:pass@localhost:5432/tailproof",
        connection_factory=lambda: conn,
    )
    config = _config(tmp_path, environment="production",
                     database_url="postgresql://user:pass@localhost:5432/tailproof")
    app = create_app(
        config=config, store=store, engine_runner=lambda m, p: {}
    )
    body = TestClient(app).get("/health").json()
    assert body["store"] == "postgres"
    assert body["database"] == {"status": "unavailable"}


# -- development and deliberate MemoryStore use ------------------------------

def test_development_without_database_url_uses_memory_store(
    tmp_path, _no_coingecko
):
    config = _config(tmp_path, environment="development", database_url=None)
    app = create_app(
        config=config, store=None, engine_runner=lambda m, p: {}
    )
    body = TestClient(app).get("/health").json()
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}


def test_explicit_memory_store_injection_still_works_in_production_config(
    tmp_path, _no_coingecko
):
    # Deliberate injection (tests, local dev) bypasses the guard:
    # the caller chose the store explicitly. /health still reports
    # the truth — "memory" — so a misconfigured deploy cannot hide.
    config = _config(tmp_path, environment="production",
                     database_url="postgresql://user:pass@localhost:5432/tailproof")
    app = create_app(
        config=config, store=MemoryStore(), engine_runner=lambda m, p: {}
    )
    body = TestClient(app).get("/health").json()
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}


def test_create_store_defaults_to_memory_without_requirement():
    assert isinstance(create_store(None), MemoryStore)
    assert create_store(None).kind == "memory"
    assert MemoryStore().ping() is True


def test_invalid_environment_value_fails_loud(monkeypatch):
    monkeypatch.setenv("TAILPROOF_ENV", "prod")  # typo for "production"
    with pytest.raises(ValueError, match="TAILPROOF_ENV"):
        load_backend_config()


def test_production_flag_derives_from_environment(tmp_path):
    assert _config(tmp_path, environment="production").require_postgres is True
    assert _config(tmp_path, environment="development").require_postgres is False
    assert _config(tmp_path).require_postgres is False
