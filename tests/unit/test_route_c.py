"""Unit tests for Route C — SYNTHETIC fixtures + mocked clients only.
These prove the code runs; they are NOT historical validation.

Covered: vault identification (PumpSwap pool-owned, Raydium
authority-owned), ambiguous/missing vaults, USD valuation from the
boundary trade's own prices, side-gap computation, data-quality
flags, and the CURRENT LIMITATION wording (boundary balance is the
liquidity seconds before T, NOT proven exact L(T)).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tailproof.liquidity.route_c import (
    LIMITATION_NOTE,
    RAYDIUM_AMM_V4_AUTHORITY,
    RouteCResult,
    VaultIdentificationError,
    WSOL_MINT,
    find_vaults,
    measure_boundary_liquidity,
    value_vaults,
)
from tailproof.providers.coingecko.client import Trade
from tailproof.providers.coingecko.errors import MissingDataError

TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL_PUMP = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
POOL_RAY = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


def _tx(owner, *, sol_ui="637.50603826", tok_ui="28445069.730258"):
    """Synthetic boundary transaction in the real getTransaction shape."""
    return {
        "slot": 462590060,
        "blockTime": 1793214724,
        "transaction": {"message": {"accountKeys": [
            "somebody", SOL_VAULT, TOK_VAULT,
        ]}},
        "meta": {"postTokenBalances": [
            {"accountIndex": 1, "mint": WSOL_MINT, "owner": owner,
             "uiTokenAmount": {"amount": "637506038260",
                               "uiAmountString": sol_ui, "decimals": 9}},
            {"accountIndex": 2, "mint": TOKEN, "owner": owner,
             "uiTokenAmount": {"amount": "28445069730258",
                               "uiAmountString": tok_ui, "decimals": 6}},
        ]},
    }


def _trade(*, tx_hash="sigboundary", timestamp="2026-10-28T19:12:04Z",
           price_from="0.002330461028255312", price_to="102.026699113401249"):
    # SELL: from_token=JOB (price_from = token price), to_token=WSOL
    # (price_to = SOL price) — mirrors the real JOB boundary trade.
    return Trade(
        tx_hash=tx_hash, block_timestamp=timestamp, kind="sell",
        volume_in_usd=Decimal("21.89"),
        from_token_address=TOKEN, to_token_address=WSOL_MINT,
        from_token_amount="9396.663248", to_token_amount="0.214635558",
        price_from_in_usd=Decimal(price_from),
        price_to_in_usd=Decimal(price_to),
        raw={},
    )


# -- vault identification -------------------------------------------------

def test_find_vaults_pumpswap_pool_owned():
    sol, tok = find_vaults(_tx(POOL_PUMP), POOL_PUMP, TOKEN)
    assert sol.address == SOL_VAULT and sol.ui_amount == Decimal("637.50603826")
    assert tok.address == TOK_VAULT and tok.ui_amount == Decimal("28445069.730258")


def test_find_vaults_raydium_authority_owned():
    sol, tok = find_vaults(_tx(RAYDIUM_AMM_V4_AUTHORITY), POOL_RAY, TOKEN)
    assert sol.owner == RAYDIUM_AMM_V4_AUTHORITY
    assert tok.owner == RAYDIUM_AMM_V4_AUTHORITY


def test_find_vaults_ignores_unrelated_balances():
    tx = _tx(POOL_PUMP)
    tx["meta"]["postTokenBalances"].append(
        {"accountIndex": 0, "mint": WSOL_MINT, "owner": "somebodyelse",
         "uiTokenAmount": {"amount": "1", "uiAmountString": "0.000000001",
                           "decimals": 9}})
    sol, _ = find_vaults(tx, POOL_PUMP, TOKEN)
    assert sol.address == SOL_VAULT


def test_find_vaults_missing_token_vault_raises():
    tx = _tx(POOL_PUMP)
    tx["meta"]["postTokenBalances"] = tx["meta"]["postTokenBalances"][:1]
    with pytest.raises(VaultIdentificationError):
        find_vaults(tx, POOL_PUMP, TOKEN)


def test_find_vaults_no_post_balances_raises():
    with pytest.raises(VaultIdentificationError):
        find_vaults({"meta": {}}, POOL_PUMP, TOKEN)


def test_find_vaults_ambiguous_duplicate_sol_vault_raises():
    tx = _tx(POOL_PUMP)
    dup = dict(tx["meta"]["postTokenBalances"][0])
    dup["accountIndex"] = 0
    tx["meta"]["postTokenBalances"].append(dup)
    tx["transaction"]["message"]["accountKeys"].append(SOL_VAULT)
    with pytest.raises(VaultIdentificationError):
        find_vaults(tx, POOL_PUMP, TOKEN)


# -- valuation ------------------------------------------------------------

def test_value_vaults_uses_boundary_trade_prices():
    sol, tok = find_vaults(_tx(POOL_PUMP), POOL_PUMP, TOKEN)
    sol_usd, tok_usd = value_vaults(_trade(), sol, tok)
    # SOL side: 637.50603826 * 102.026699... ; token side: 28445069.73 * 0.00233...
    assert sol_usd == pytest.approx(Decimal("65043"), rel=Decimal("0.001"))
    assert tok_usd == pytest.approx(Decimal("66290"), rel=Decimal("0.001"))


def test_value_vaults_missing_price_raises_missing_not_zero():
    sol, tok = find_vaults(_tx(POOL_PUMP), POOL_PUMP, TOKEN)
    trade = _trade()
    trade.price_from_in_usd = None
    with pytest.raises(MissingDataError):
        value_vaults(trade, sol, tok)


# -- end-to-end with mocked clients ----------------------------------------

class _FakeCG:
    def __init__(self, trade):
        self.trade = trade
        self.calls = []

    def last_trade_at_or_before(self, pool, from_iso, to_iso, network="solana"):
        self.calls.append((pool, from_iso, to_iso))
        return self.trade


class _FakeRPC:
    def __init__(self, tx):
        self.tx = tx
        self.calls = []

    def get_transaction(self, signature, **kw):
        self.calls.append(signature)
        assert kw.get("max_supported_transaction_version", 1) == 1
        return self.tx


def test_measure_boundary_liquidity_synthetic_end_to_end():
    cg = _FakeCG(_trade())
    rpc = _FakeRPC(_tx(POOL_PUMP))
    result = measure_boundary_liquidity(
        pool_address=POOL_PUMP, token_mint=TOKEN,
        creation_iso="2026-10-27T19:13:28Z",
        coingecko=cg, rpc=rpc,
    )
    assert result.boundary_tx_hash == "sigboundary"
    assert result.slot == 462590060
    assert result.block_time == 1793214724
    assert result.boundary_liquidity_usd == pytest.approx(Decimal("131333"), rel=Decimal("0.001"))
    assert result.side_gap_pct == pytest.approx(Decimal("0.95"), rel=Decimal("0.1"))
    assert result.data_quality == "ok"
    assert result.boundary_seconds_before_t == pytest.approx(84, abs=1)
    # The limitation is carried on every result.
    assert "NOT proven exact" in result.limitation
    assert "seconds before T" in result.limitation
    # Evidence fields are preserved.
    assert result.raw_transaction["slot"] == 462590060
    assert result.sol_vault.address == SOL_VAULT
    assert result.token_vault.address == TOK_VAULT
    assert rpc.calls == ["sigboundary"]


def test_measure_no_boundary_trade_is_missing_not_zero():
    cg = _FakeCG(None)
    rpc = _FakeRPC(_tx(POOL_PUMP))
    with pytest.raises(MissingDataError, match="missing, not zero"):
        measure_boundary_liquidity(
            pool_address=POOL_PUMP, token_mint=TOKEN,
            creation_iso="2026-10-27T19:13:28Z", coingecko=cg, rpc=rpc,
        )
    assert rpc.calls == []  # no RPC call without a boundary trade


def test_measure_large_side_gap_flagged():
    cg = _FakeCG(_trade())
    rpc = _FakeRPC(_tx(POOL_PUMP, sol_ui="100.0"))
    result = measure_boundary_liquidity(
        pool_address=POOL_PUMP, token_mint=TOKEN,
        creation_iso="2026-10-27T19:13:28Z", coingecko=cg, rpc=rpc,
    )
    assert result.data_quality == "large_side_gap"


def test_limitation_note_never_claims_exact_LT():
    assert "NOT proven exact" in LIMITATION_NOTE
    assert "exact L(T)" in LIMITATION_NOTE
    assert "intervening" in LIMITATION_NOTE


def test_result_serialises_with_raw_transaction():
    cg = _FakeCG(_trade())
    rpc = _FakeRPC(_tx(POOL_PUMP))
    result = measure_boundary_liquidity(
        pool_address=POOL_PUMP, token_mint=TOKEN,
        creation_iso="2026-10-27T19:13:28Z", coingecko=cg, rpc=rpc,
    )
    data = result.to_dict()
    assert data["boundary_liquidity_usd"] == str(result.boundary_liquidity_usd)
    assert data["raw_transaction"]["slot"] == 462590060
    assert data["limitation"] == LIMITATION_NOTE
