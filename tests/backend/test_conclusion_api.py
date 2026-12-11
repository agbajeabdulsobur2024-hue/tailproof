"""API tests for the L1 conclusion block served on stored records.

GET /api/investigations/{id} derives the conclusion at serve time for
records completed before the conclusion existed (the retired 3 Dec
JOB record included), from the stored report dict itself — the stored
record is never rewritten and the frozen judge fixture route is untouched.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.judge import (
    RETIRED_JOB_INVESTIGATION_ID,
    build_retired_job_record,
)
from backend.main import create_app
from backend.store import MemoryStore

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
STANCE = "insufficient information to make a reliable assessment"


def _test_config(tmp_path) -> BackendConfig:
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


def _client_with_retired_job(tmp_path) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    store.save_investigation(build_retired_job_record())
    app = create_app(config=_test_config(tmp_path), store=store)
    return TestClient(app), store


def test_retired_job_served_with_d0_conclusion(tmp_path):
    """The stored JOB record has no conclusion key; the served record
    carries the founder-approved D0 conclusion derived from it."""
    client, _store = _client_with_retired_job(tmp_path)
    resp = client.get(f"/api/investigations/{RETIRED_JOB_INVESTIGATION_ID}")
    assert resp.status_code == 200
    conclusion = resp.json()["report"]["conclusion"]
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert "lean" not in conclusion
    assert conclusion["stance"] == STANCE
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["confidence"]["basis"] == (
        "Identity confidence is MEDIUM (moderate); 1 of 17 "
        "discovered pools measured (6%, limited); first-24h volume "
        "is a partial lower bound and 2 material fact(s) are unknown "
        "(limited). Confidence is capped at limited because the "
        "liquidity-lock status could change the assessment."
    )
    assert conclusion["coverage"] == {
        "pools_measured": 1,
        "pools_discovered": 17,
        "volume_complete": False,
        "material_unknown_count": 2,
    }
    assert conclusion["unresolved"][0].startswith("Liquidity lock status")
    assert [r["title"] for r in conclusion["reasons"]] == [
        "16 of 17 discovered pools unmeasured",
        "First-24h volume is a partial lower bound",
        "Identity confidence capped at MEDIUM",
    ]
    assert "$131,859.82" in conclusion["summary"]
    assert "$53,796.66" in conclusion["summary"]


def test_serve_time_derivation_does_not_rewrite_the_store(tmp_path):
    """Copy-on-write: the stored record keeps no conclusion key after
    the endpoint derived one for the response."""
    client, store = _client_with_retired_job(tmp_path)
    assert "conclusion" not in store.get_investigation(
        RETIRED_JOB_INVESTIGATION_ID
    )["report"]
    resp = client.get(f"/api/investigations/{RETIRED_JOB_INVESTIGATION_ID}")
    assert resp.status_code == 200
    assert "conclusion" in resp.json()["report"]
    assert "conclusion" not in store.get_investigation(
        RETIRED_JOB_INVESTIGATION_ID
    )["report"]


def test_record_with_conclusion_is_served_unchanged(tmp_path):
    """A record that already carries a conclusion (a fresh report) is
    served verbatim — the endpoint never recomputes over it."""
    store = MemoryStore()
    record = build_retired_job_record()
    marker = {"assessment": "Inconclusive", "marker": "already-present"}
    record["report"] = {**record["report"], "conclusion": marker}
    store.save_investigation(record)
    app = create_app(config=_test_config(tmp_path), store=store)
    resp = TestClient(app).get(f"/api/investigations/{RETIRED_JOB_INVESTIGATION_ID}")
    assert resp.status_code == 200
    assert resp.json()["report"]["conclusion"] == marker
