"""LIVE-DATA accuracy verification of Route C — these tests make real
network calls (CoinGecko via the registered helper + public Solana
RPC). They verify the accuracy investigation's claims
(research/signal_a/route_c_accuracy_investigation.md), NOT the
original 2 Dec 2026 measurements:

- the CORRECTED boundary trade is the newest trade <= T (full-precision
  T): the fixed code returns the true boundary hash, 0-17 s before T,
  and the corrected totals below (the 2 Dec values were stale by the
  minute-truncated tail: ACT +0.74%, JOB +0.40%, ABR -0.05%,
  GROKTIMUS -0.09%, Pnut -7.16%);
- CoinGecko liquidity_events cannot detect intervening LP events for
  these pools (Raydium 400 / PumpSwap sparse-or-empty, events weeks
  after T);
- the vault signature walk between the recorded boundary trade and T
  finds only trade-shaped net deltas (no LP event): the net delta vs
  the recorded boundary matches the investigation's recorded values,
  and the in-window signature counts match.

Cost per pool: ~4-5 CoinGecko calls + ~4 RPC calls. Whole file ~25
CoinGecko calls + ~20 RPC calls.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.config.client import load_config
from tailproof.liquidity.route_c import (
    WSOL_MINT,
    find_vaults,
    measure_boundary_liquidity,
)
from tailproof.providers.coingecko.client import build_client
from tailproof.providers.coingecko.errors import CoinGeckoError
from tailproof.providers.solana_rpc.client import SolanaRpcClient

# Live-data gate (BEI-2026-12-04-01): these tests make real CoinGecko
# calls. They run ONLY with TAILPROOF_LIVE_TEST=1 — the default suite
# must never spend live calls (CoinGecko freeze). The helper-presence
# skip inside the fixture remains as a second layer.
pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_TEST") != "1",
    reason="live Route C accuracy test: set TAILPROOF_LIVE_TEST=1 to run",
)

HELPER = "/home/hatch/workspace/custom-connectors/custom.coingecko/bin/coingecko.py"

# pool -> (token mint, creation_iso, recorded boundary tx, recorded
# boundary blockTime, true boundary tx, corrected total USD,
# net SOL delta vs recorded boundary, net token delta vs recorded
# boundary, in-window vault signatures (boundary, T]).
#
# Corrected totals and true boundary hashes are the fixed-code
# measurements, verified live 2 Dec 2026 (see the investigation).
# Net deltas are the vault-balance change between the recorded
# boundary trade's post-balances and the last vault-touching tx <= T.
POOLS = {
    "ACT": (
        "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX",
        "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump",
        "2024-10-19T11:36:39Z",
        "4bxhFXv9jSgvm3kJ4bQbSMCUt8pD54uv1nA5AixuGEJqfBk5U6Xu5Bqd7p6PTKLda5EMd1h8YCB9YhKDDQri4gPj",
        1729424160,
        "3kBXwsNvfqM8anFsVrwRxA27JZhRGAFxsrKuBbepmZ3HARRLGd7GfgPQGsPbeeP3GkHpJLumLukPuechidSdsPDA",
        749_580.66,
        Decimal("14.149929224"), Decimal("-188082.452660"), 415,
    ),
    "JOB": (
        "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
        "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "2026-10-27T19:13:28Z",
        "2CRiJWN7gqgppPk2549TQYF9fzvhPvTRRFLsMPDSFxM9DNiE5fpUCQH6ja8X6pYDxcYhzv3sXrNHL3WBWEbkaydd",
        1793214724,
        "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp",
        131_859.82,
        Decimal("-0.172873039"), Decimal("7663.352033"), 9,
    ),
    "ABR": (
        "5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb",
        "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump",
        "2026-11-29T17:24:56Z",
        "5RtDEHfCJMzbgpqsWm1N9wgVfx5vXaWrcy1tusgoB5s1MtFj8nkawmGjDPmsxhYmw1PNoBZGbGm5sh88GRKMrAvN",
        1796059440,
        "4k9aLRuQckh8YXm5dgpdxs8gxPNiSzKpD2SYP1v2znMPRR7KEqpe7xeBuYaYPfxvhAYRg2irtizkJmuG1Nf4aMpv",
        3_802_282.52,
        Decimal("0.218377213"), Decimal("-5.306730"), 2,
    ),
    "GROKTIMUS": (
        "2ubbtHUHAP2oQd9619SKz3nQCFXWSfLQYn4MoPNYQZJf",
        "569Mcff7sfW4C1JryZN67YUYjNfE6zMhX1Sx4co8pump",
        "2026-11-29T22:22:07Z",
        "QAcR4QZM7JCeojY3WuZHfxY3i9KetsANphqKicYD4jCbvVZgrLNP5BoFJBp9rJn1yDZtT12HdCmvXh4sRrFBMr8",
        1796077320,
        "2k1ppZyT83xr4Bihbc1Do1pYkntv4n5C6ZdR5Tk7EQCCmL9ZeKQK2x3yyPw1PH87afgsJ2qnY4jHTv1Ez4kxD9Va",
        84_453.72,
        Decimal("-0.308400003"), Decimal("18101.995233"), 21,
    ),
    "Pnut": (
        "4AZRPNEfCJ7iw28rJu5aUyeQhYcvdcNm8cswyL51AY9i",
        "2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump",
        "2024-10-31T15:06:47Z",
        "2FBzKFeKBcBp2MzcEUJ2KvV1W6C3iTHJLZvAConQzAWe3VCZH1csm4pRJnYawiJDFEQwj7MXW4J6xxnWgpD7aWp1",
        1730473558,
        "3e6oshYGGBtguWFNdPzD5P3pdeaJtKwx136V1CJxd5hZYk2tjauynmcMg6sr4R2g2FHB1eMQYbJWCtiN94QMeEmE",
        93_302.44,
        Decimal("-21.120917978"), Decimal("6121574.177723"), 73,
    ),
}

# First trade strictly after T per pool (recorded anchor, used only as
# a pagination start point for the vault walk).
ANCHORS = {
    "ACT": "65kd4LTLfL9VydgDV6mcNadTzzhTDbqSfnrQCAz9ME6996xyox9VZ1yAzXVm46TG8D3LtqsHV57zSFpVsMjQFE2S",
    "JOB": "57ABdRNPRVHntYUnwanW61FEFPYgKMScxuqiwG1E9CSDZWaAhyumnU2dzjRxu2ueRuyHx2VjkCenfPTfdtFP4kos",
    "ABR": "3G9v2kvsoezLRFLCYGPhooNPYhKWAzsvDvyTGSc4v9ypssQ8Eq9rrWtMHr2Ldq2TkSSaZtHD2ancVG6p2Ld7xEoQ",
    "GROKTIMUS": "aP9zf9hS6LaBo6RLvZbtPkK1GBH7Z8THTmYLUcYzBDoamDu5HSvRrQcAStYNgJ3WnjguT1ZLgUkTgTW5BkN5aPR",
    "Pnut": "5Vhgt1cb2k4pXk3GemV1QdgWyxVKGwmsQH4nEUAByMjWoUMe6mVjfVo4reYBhM3C9uWVGM6KXMpNVnYzWBScLXuy",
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


@pytest.mark.parametrize("name", list(POOLS))
def test_live_corrected_boundary_is_newest_trade_le_T(clients, name):
    """LIVE: the fixed code returns the true boundary trade (newest
    trade <= T) and the corrected total — not the minute-truncated
    boundary the 2 Dec measurements used."""
    cg, rpc = clients
    (pool, mint, creation, _old_tx, _old_bt, true_tx, expected,
     _d_sol, _d_tok, _n) = POOLS[name]
    result = measure_boundary_liquidity(
        pool_address=pool, token_mint=mint, creation_iso=creation,
        coingecko=cg, rpc=rpc)
    assert result.boundary_tx_hash == true_tx, (
        f"{name}: boundary {result.boundary_tx_hash[:12]} != true {true_tx[:12]}")
    assert result.boundary_seconds_before_t is not None
    assert 0 <= result.boundary_seconds_before_t <= 20
    measured = float(result.boundary_liquidity_usd)
    assert abs(measured - expected) / expected <= 0.01, (
        f"{name}: measured ${measured:,.2f} vs corrected ${expected:,}")
    assert float(result.side_gap_pct) < 3.0
    assert "NOT proven exact" in result.limitation


@pytest.mark.parametrize("name", list(POOLS))
def test_live_liquidity_events_cannot_detect_intervening_lp(clients, name):
    """LIVE: CoinGecko liquidity_events cannot detect an LP event in
    (boundary, T] for these pools — Raydium answers 400 (untracked),
    PumpSwap answers 200 with zero events (ABR, GROKTIMUS, Pnut is
    Raydium) or only events weeks after T (JOB: Nov 8 add, Nov 9
    remove). Zero events is a coverage fact, not proof of absence —
    the vault walk (next test) is the evidence for absence."""
    cg, _ = clients
    pool = POOLS[name][0]
    if name in ("ACT", "Pnut"):  # Raydium
        with pytest.raises(CoinGeckoError, match="400"):
            cg._request(
                "GET",
                f"/onchain/networks/solana/pools/{pool}/liquidity_events")
        return
    body = cg._request(
        "GET", f"/onchain/networks/solana/pools/{pool}/liquidity_events")
    assert isinstance(body.get("data"), list)
    for event in body["data"]:
        ts = (event.get("attributes") or {}).get("block_timestamp", "")
        # JOB's only events are 2026-11-08/09, weeks after T.
        assert ts > "2026-11-01", f"{name}: unexpected LP event {event}"


@pytest.mark.parametrize("name", list(POOLS))
def test_live_vault_walk_net_delta_matches_investigation(clients, name):
    """LIVE: walk both vaults' signatures from the first trade after T
    back to the recorded boundary trade; the newest vault-touching tx
    <= T must reproduce the investigation's net delta vs the recorded
    boundary exactly, and the in-window signature count must match.
    A net delta with opposite signs on the two sides is trade-shaped;
    an LP event would move both sides the same direction."""
    cg, rpc = clients
    (pool, mint, _creation, old_tx, old_bt, _true_tx, _expected,
     exp_d_sol, exp_d_tok, exp_count) = POOLS[name]
    ev = json.loads((Path(__file__).resolve().parents[2]
                     / "evidence" / "route_c_live_20261202"
                     / f"{name}.json").read_text())
    sol_vault = ev["sol_vault"]["address"]
    tok_vault = ev["token_vault"]["address"]
    t_unix = int(datetime.fromisoformat(
        ev["horizon_iso"].replace("Z", "+00:00")).timestamp())
    anchor = ANCHORS[name]
    in_window = []
    for vault in (sol_vault, tok_vault):
        sigs = rpc.call("getSignaturesForAddress", [
            vault, {"before": anchor, "until": old_tx, "limit": 1000}])
        assert len(sigs) < 1000, f"{name}: walk truncated at 1000"
        rows = [s for s in sigs
                if s.get("blockTime") is not None
                and old_bt < s["blockTime"] <= t_unix]
        if vault == sol_vault:
            in_window = rows
            assert len(rows) == exp_count, (
                f"{name}: {len(rows)} in-window sigs != {exp_count}")
    assert in_window, f"{name}: no vault tx between boundary and T"
    newest = max(in_window, key=lambda s: s["blockTime"])
    tx = rpc.get_transaction(newest["signature"])
    sol, tok = find_vaults(tx, pool, mint)
    d_sol = sol.ui_amount - Decimal(ev["sol_vault"]["ui_amount"])
    d_tok = tok.ui_amount - Decimal(ev["token_vault"]["ui_amount"])
    assert d_sol == exp_d_sol, f"{name}: net dSOL {d_sol} != {exp_d_sol}"
    assert d_tok == exp_d_tok, f"{name}: net dTOK {d_tok} != {exp_d_tok}"
    # Trade-shaped: the two sides moved in opposite directions.
    assert (d_sol > 0) != (d_tok > 0)
