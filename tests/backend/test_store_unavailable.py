"""Store-unavailable behaviour: a database that dies after startup.

When the store raises (e.g. PostgreSQL unreachable mid-run), the API
must answer 503 with a plain-language, retryable message — never an
unhandled 500. Validation errors (422/404) still surface unchanged.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.store import MemoryStore
from test_api import JOB_MINT


class _DeadStore:
    """Store whose every operation raises, simulating a DB outage."""

    kind = "postgres"

    def _boom(self, *args, **kwargs):
        raise RuntimeError("simulated DB outage")

    save_investigation = _boom
    get_investigation = _boom
    list_investigations = _boom
    save_session = _boom
    get_session = _boom

    def ping(self):
        return False


@pytest.fixture
def dead_client():
    # Breaker enforcement (BRK-2026-12-04-01): POST /api/investigate
    # refuses when CoinGecko usage is unknown. Seed a known usage
    # so the request reaches the store and the store failure — not
    # the breaker — is what the test exercises.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    app = create_app(store=_DeadStore())
    return TestClient(app, raise_server_exceptions=False)


def test_get_investigation_store_down_is_503(dead_client):
    resp = dead_client.get("/api/investigations/anything")
    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"]


def test_list_investigations_store_down_is_503(dead_client):
    resp = dead_client.get("/api/investigations")
    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"]


def test_investigate_store_down_is_503(dead_client):
    resp = dead_client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"]


def test_assistant_store_down_is_503(dead_client):
    resp = dead_client.post("/api/assistant", json={"message": "hello"})
    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"]


def test_validation_still_422_when_store_down(dead_client):
    # Mint validation happens before any store access.
    resp = dead_client.post("/api/investigate", json={"mint": "not-a-mint"})
    assert resp.status_code == 422
    resp = dead_client.post("/api/assistant", json={"message": "   "})
    assert resp.status_code == 422


def test_health_still_reports_database_unavailable(dead_client):
    # Health reports; it does not fail. CoinGecko is stubbed by the
    # conftest client fixture's monkeypatch in test_api; here the
    # live lookup may fail and report unavailable — either way the
    # database field must say unavailable, never ok.
    resp = dead_client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["database"]["status"] == "unavailable"
    assert resp.json()["store"] == "postgres"


def test_healthy_store_unaffected_by_guard():
    # Sanity: the 503 guard does not change the happy path.
    app = create_app(store=MemoryStore())
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/api/investigations").status_code == 200
    assert client.get("/api/investigations/nope").status_code == 404
