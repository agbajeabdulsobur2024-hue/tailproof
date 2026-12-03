"""Live-engine test: proves the real engine is wired, not a mock.

Gated behind ``TAILPROOF_LIVE_TEST=1`` so the default suite stays
fast and consumes no CoinGecko calls. Runs one real JOB
investigation end to end through the HTTP API and reports the
CoinGecko calls consumed (JOB took ~24 s / 17 calls in the Stage 1
milestone). Evidence goes to a tmp dir, never the repo's
``evidence/checks``.
"""

from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from test_api import JOB_MINT, _poll_completed

pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_TEST") != "1",
    reason="live-engine test: set TAILPROOF_LIVE_TEST=1 to run",
)


def test_live_job_investigation_through_api(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    config = BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
    )
    app = create_app(config=config, store=MemoryStore())
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"], timeout_s=240.0)
    assert record["status"] == "completed", record.get("error")
    assert record["report"] is not None
    assert record["report"]["mint"] == JOB_MINT
    observations = record["report"]["liquidity_observations"]
    assert observations, "expected at least one liquidity observation"
    assert observations[0]["classification"] in ("EXACT", "APPROXIMATE", "UNAVAILABLE")
    assert isinstance(record["coingecko_calls_this_run"], int)
    assert record["coingecko_calls_this_run"] > 0
    print(
        f"\nLIVE JOB: verdict={record['verdict']!r} "
        f"classification={observations[0]['classification']} "
        f"coingecko_calls_this_run={record['coingecko_calls_this_run']} "
        f"duration_s={record['duration_s']}"
    )
