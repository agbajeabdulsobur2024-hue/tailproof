"""Serve-time derivation of the adversarial review (Ko-Rema).

A record stored before the review existed gains
``adversarial_review`` on GET /api/investigations/{id}, derived
from its own stored report dict after the conclusion and
executable-liquidity derivations. The stored record is never
rewritten and no investigation or provider call runs.
"""

from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore

POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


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


def test_stored_record_gains_review_at_serve_time(tmp_path):
    record = {
        "investigation_id": "b" * 32,
        "status": "completed",
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "pool": POOL,
        "report": {
            "verdict": "INSUFFICIENT EVIDENCE",
            "conclusion": {
                "assessment": "Inconclusive",
                "direction": "not_established",
                "unresolved": [],
                "severity": [],
                "reassuring": [],
            },
            "identity": {"pools": [{"address": POOL}]},
        },
    }
    store = MemoryStore()
    store.save_investigation(record)
    client = TestClient(create_app(config=_config(tmp_path), store=store))
    response = client.get(f"/api/investigations/{'b' * 32}")
    assert response.status_code == 200
    review = response.json()["report"]["adversarial_review"]
    assert review["summary"]["survived"] == 1  # assessment only
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")
    assert "does not mean the token is safe" in review[
        "does_not_establish"]
    # Stored record untouched (copy-on-write).
    stored = store.get_investigation("b" * 32)
    assert "adversarial_review" not in stored["report"]
