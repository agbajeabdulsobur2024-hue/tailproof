"""Serve-time derivation of manipulation cost (Ko-Rema lane).

A record stored before the section existed gains
``manipulation_cost`` on GET /api/investigations/{id}, derived
from its own stored tiers, pool list and CoinGecko request log
(spot observation time, D-11). The stored record is never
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


def _tier(sell, impact, jupiter, quoted):
    return {
        "sell_usd": str(sell),
        "realised_usd": "493.77",
        "slippage_pct": "1.25",
        "price_impact_pct": impact,
        "gap_bps": "-124.66",
        "jupiter_price_usd": jupiter,
        "route_pool_addresses": [POOL],
        "route_uses_measurable_pool": True,
        "quoted_at_utc": quoted,
    }


def test_stored_record_gains_manipulation_cost_at_serve_time(tmp_path):
    record = {
        "investigation_id": "b" * 32,
        "status": "completed",
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "pool": POOL,
        "coingecko_request_records": [{
            "endpoint": f"/onchain/networks/solana/pools/{POOL}",
            "outcome": "success",
            "timestamp": "2026-12-10T18:27:48Z",
        }],
        "report": {
            "verdict": "INSUFFICIENT EVIDENCE",
            "conclusion": {"assessment": "Inconclusive",
                           "direction": "not_established"},
            "identity": {"pools": [{"address": POOL}]
                         + [{"address": f"p{i}"} for i in range(26)]},
            "executability": {
                "pool": POOL, "status": "ok",
                "spot_price_usd": "0.00307334018175528405107816932683334748247415869469596049519579104",
                "spot_source": "coingecko",
                "tiers": [
                    _tier(500, "1.002355048110464758484086200",
                          "0.003035028024052338081134088236",
                          "2026-12-10T18:27:58Z"),
                    _tier(2500, "2.970658832801698110899694720",
                          "0.002975338148343510029662947271",
                          "2026-12-10T18:27:59Z"),
                    _tier(10000, "9.663330562462099745674697560",
                          "0.002770975322339527361783331181",
                          "2026-12-10T18:28:00Z"),
                ],
                "failed_tiers": [], "reason": None,
                "evidence_refs": [],
            },
        },
    }
    store = MemoryStore()
    store.save_investigation(record)
    client = TestClient(create_app(config=_config(tmp_path), store=store))
    response = client.get(f"/api/investigations/{'b' * 32}")
    assert response.status_code == 200
    mc = response.json()["report"]["manipulation_cost"]
    assert mc["finding_kind"] == "vulnerability"
    estimates = {e["target_impact_pct"]: e for e in mc["cost_estimates"]}
    assert estimates["5"]["capital_usd"] == "4774.14"
    assert estimates["10"]["method"] == "lower_bound"
    assert [r["residual_bps"] for r in mc["residuals"]] == [
        "-24.42", "-21.81", "-17.50"]
    assert mc["token_wide"]["statement"] is None
    assert mc["coverage"]["pools_discovered"] == 27
    # Stored record untouched (copy-on-write).
    stored = store.get_investigation("b" * 32)
    assert "manipulation_cost" not in stored["report"]
