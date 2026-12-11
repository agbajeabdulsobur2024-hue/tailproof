"""Serve-time derivation of executable exit depth (Ko-Rema slice 1).

A record stored before the section existed gains
``executable_liquidity`` on GET /api/investigations/{id}, derived
from its own stored tiers and pool list. The stored record is
never rewritten and no investigation or provider call runs.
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


def _tier(sell, impact):
    return {
        "sell_usd": str(sell),
        "realised_usd": "493.77",
        "slippage_pct": "1.25",
        "price_impact_pct": str(impact),
        "gap_bps": "-124.66",
        "route_pool_addresses": [POOL],
        "route_uses_measurable_pool": True,
        "quoted_at_utc": "2026-12-10T18:27:58Z",
    }


def test_stored_record_gains_depth_at_serve_time(tmp_path):
    record = {
        "investigation_id": "a" * 32,
        "status": "completed",
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "pool": POOL,
        "report": {
            "verdict": "INSUFFICIENT EVIDENCE",
            "conclusion": {"assessment": "Inconclusive",
                           "direction": "not_established"},
            "identity": {"pools": [{"address": POOL}]
                         + [{"address": f"p{i}"} for i in range(26)]},
            "executability": {
                "pool": POOL, "status": "ok",
                "spot_price_usd": "0.00307", "spot_source": "coingecko",
                "tiers": [_tier(500, "1.00"), _tier(2500, "2.97"),
                          _tier(10000, "9.66")],
                "failed_tiers": [], "reason": None,
                "evidence_refs": [],
            },
        },
    }
    store = MemoryStore()
    store.save_investigation(record)
    client = TestClient(create_app(config=_config(tmp_path), store=store))
    response = client.get(f"/api/investigations/{'a' * 32}")
    assert response.status_code == 200
    depth = response.json()["report"]["executable_liquidity"]
    assert depth["coverage"]["pools_measured"] == 1
    assert depth["coverage"]["pools_discovered"] == 27
    assert depth["token_wide"]["statement"] is None
    # Stored record untouched (copy-on-write).
    stored = store.get_investigation("a" * 32)
    assert "executable_liquidity" not in stored["report"]
