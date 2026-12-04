"""LIVE-DATA verification of Route C — these tests make real network
calls (CoinGecko via the registered helper + public Solana RPC) and
reproduce the boundary-liquidity values verified on 2 Dec 2026
(free-path report §3.3). They are labelled live-data verification;
they are NOT synthetic tests and must not be confused with them.

Expected values (boundary-trade liquidity, seconds before T — NOT
proven exact L(T); see the Route C limitation note):
  ACT $749,581 | JOB $131,860 | ABR $3,802,283 | GROKTIMUS $84,454 | Pnut $93,302
These are the CORRECTED values (accuracy investigation, 2 Dec 2026):
the fixed code selects the newest trade <= full-precision T. The
2 Dec values (ACT $744,056 | JOB $131,333 | ABR $3,804,022 |
GROKTIMUS $84,529 | Pnut $100,496) were the liquidity at the last
trade <= minute(T) — the minute-truncated tail hid 2-62 trades,
most materially Pnut (-7.16%, a real 49 s price crash).
Tolerance: 2% relative (the verified side gaps run 0.04–1.59%, so a
2% band catches method drift without hiding it).

Cost per pool: 1 CoinGecko pool call (pool_created_at) + 1 CoinGecko
trades/range page-1 call + 1 RPC getTransaction = 3 calls. The whole
file costs ~17 CoinGecko calls including /ping and /key.
"""

from __future__ import annotations

import os

import pytest

from tailproof.config.client import load_config
from tailproof.liquidity.route_c import measure_boundary_liquidity
from tailproof.providers.coingecko.client import build_client
from tailproof.providers.solana_rpc.client import SolanaRpcClient

# Live-data gate (BEI-2026-12-04-01): these tests make real CoinGecko
# calls. They run ONLY with TAILPROOF_LIVE_TEST=1 — the default suite
# must never spend live calls (CoinGecko freeze). The helper-presence
# skip inside the fixture remains as a second layer.
pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_TEST") != "1",
    reason="live Route C test: set TAILPROOF_LIVE_TEST=1 to run",
)

HELPER = "/home/hatch/workspace/custom-connectors/custom.coingecko/bin/coingecko.py"

# pool -> (token mint, expected boundary liquidity USD, verified 2026-12-02)
POOLS = {
    "ACT": (
        "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX",
        "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump",
        749_581,
    ),
    "JOB": (
        "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
        "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        131_860,
    ),
    "ABR": (
        "5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb",
        "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump",
        3_802_283,
    ),
    "GROKTIMUS": (
        "2ubbtHUHAP2oQd9619SKz3nQCFXWSfLQYn4MoPNYQZJf",
        "569Mcff7sfW4C1JryZN67YUYjNfE6zMhX1Sx4co8pump",
        84_454,
    ),
    "Pnut": (
        "4AZRPNEfCJ7iw28rJu5aUyeQhYcvdcNm8cswyL51AY9i",
        "2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump",
        93_302,
    ),
}


@pytest.fixture(scope="module")
def clients(tmp_path_factory):
    import os

    if not os.path.exists(HELPER):
        pytest.skip("CoinGecko helper not present; live verification needs it")
    cfg = load_config()
    cg = build_client(accounting_path=str(
        tmp_path_factory.mktemp("acct") / "accounting.json"))
    rpc = SolanaRpcClient(cfg.solana_rpc_url)
    return cg, rpc


def test_live_ping_and_key(clients):
    cg, _ = clients
    ping = cg.ping()
    assert "gecko_says" in ping  # live body: {"gecko_says": "(V3) To the Moon!"}
    key = cg.key_info()
    # Verified field names from the live /key response (2 Dec 2026):
    # plan "Other", 500 req/min, 500,000 monthly calls.
    assert key.get("plan") == "Other"
    assert key.get("rate_limit_request_per_minute") == 500
    assert key.get("monthly_call_credit") == 500_000
    assert key.get("current_total_monthly_calls") is not None
    assert key.get("current_remaining_monthly_calls") is not None


@pytest.mark.parametrize("name", list(POOLS))
def test_live_route_c_reproduces_boundary_liquidity(clients, name):
    cg, rpc = clients
    pool, mint, expected = POOLS[name]
    attrs = cg.get_pool("solana", pool)
    created = attrs.get("pool_created_at")
    assert created, f"pool_created_at missing for {name}"
    result = measure_boundary_liquidity(
        pool_address=pool, token_mint=mint, creation_iso=created,
        coingecko=cg, rpc=rpc,
    )
    measured = float(result.boundary_liquidity_usd)
    rel_err = abs(measured - expected) / expected
    assert rel_err <= 0.02, (
        f"{name}: measured ${measured:,.2f} vs verified ${expected:,} "
        f"(rel err {rel_err:.2%})"
    )
    # Side-gap consistency check (verified range was 0.04–1.59%).
    assert float(result.side_gap_pct) < 3.0
    # Boundary trade must be close to T (verified: 0–84 s before T).
    assert result.boundary_seconds_before_t is not None
    assert 0 <= result.boundary_seconds_before_t <= 300
    # The limitation travels with the result.
    assert "NOT proven exact" in result.limitation
