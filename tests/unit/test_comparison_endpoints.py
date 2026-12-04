"""Comparison endpoints (Phase E Tier 1, 2.1 + 1.2 + 1.3).

Covers via TestClient with an injected MemoryStore and a fake
runner: POST /api/comparisons (201 + envelope, 400 for a
non-completed slot, 404 for an unknown id), GET one, GET list,
and the meta block carrying the cached CoinGecko budget status.
Existing endpoints are not behaviour-changed here — the full
suite guards that.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
# Shared fake-report fixtures live in the sibling test module
# (pytest puts tests/unit on sys.path; there is no package).
from test_comparison import MINT_A, MINT_B, _record


def _fake_runner(mint: str, pool: str | None) -> dict:
    return {"status": "completed"}


def _config(tmp_path) -> BackendConfig:
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        health_live_usage=False,
    )


@pytest.fixture()
def seeded(tmp_path):
    store = MemoryStore()
    store.save_investigation(_record("aaa", MINT_A))
    store.save_investigation(
        _record("bbb", MINT_B, liquidity_classification="APPROXIMATE")
    )
    app = create_app(
        config=_config(tmp_path), store=store, engine_runner=_fake_runner
    )
    client = TestClient(app)
    client.store = store
    # Saved AFTER app creation: create_app reconciles pre-existing
    # "running" records to "failed" at startup, so a running slot
    # for the 400 test must be added once the app is up.
    store.save_investigation(_record("run", MINT_A, status="running"))
    return client


def test_create_comparison_returns_envelope(seeded):
    resp = seeded.post(
        "/api/comparisons",
        json={"investigation_a_id": "aaa", "investigation_b_id": "bbb"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert set(body) == {"data", "meta"}
    data = body["data"]
    assert data["slot_a_investigation_id"] == "aaa"
    assert data["slot_b_investigation_id"] == "bbb"
    assert data["basis"] == "stored-reports"
    assert len(data["field_comparisons"]) == 8
    assert data["difference_summary"]
    # Meta: coverage + limitations + cached budget status.
    meta = body["meta"]
    assert meta["coverage"]
    assert meta["limitations"] == data["comparability_warnings"]
    # Unknown usage refuses (founder decision 4 Dec 2026): the
    # fresh-process cache is empty here, so the meta reports
    # refused, not allowed.
    assert meta["coingecko_budget"]["allowed"] is False
    assert meta["coingecko_budget"]["used"] is None
    assert meta["coingecko_budget"]["limit"] == 500000


def test_create_comparison_rejects_running_slot(seeded):
    resp = seeded.post(
        "/api/comparisons",
        json={"investigation_a_id": "aaa", "investigation_b_id": "run"},
    )
    assert resp.status_code == 400
    assert "still running" in resp.json()["detail"]


def test_create_comparison_unknown_id_is_404(seeded):
    resp = seeded.post(
        "/api/comparisons",
        json={"investigation_a_id": "aaa", "investigation_b_id": "nope"},
    )
    assert resp.status_code == 404
    assert "unknown investigation" in resp.json()["detail"]


def test_get_and_list_comparisons(seeded):
    created = seeded.post(
        "/api/comparisons",
        json={"investigation_a_id": "aaa", "investigation_b_id": "bbb"},
    ).json()["data"]
    comparison_id = created["comparison_id"]

    got = seeded.get(f"/api/comparisons/{comparison_id}")
    assert got.status_code == 200
    assert got.json()["data"]["comparison_id"] == comparison_id
    # Unknown usage refuses (founder decision 4 Dec 2026).
    assert got.json()["meta"]["coingecko_budget"]["allowed"] is False

    assert seeded.get("/api/comparisons/nope").status_code == 404

    listed = seeded.get("/api/comparisons")
    assert listed.status_code == 200
    assert listed.json()["data"][0]["comparison_id"] == comparison_id


def test_existing_endpoints_unchanged(seeded):
    """The new endpoints add surface; they do not change the old one."""
    assert seeded.get("/health").status_code == 200
    assert seeded.get("/api/investigations/aaa").status_code == 200
    assert seeded.get("/api/investigations").status_code == 200
