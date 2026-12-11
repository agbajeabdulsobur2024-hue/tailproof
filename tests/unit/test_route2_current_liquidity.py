"""Tests for Route 2 narrow — current liquidity for the
already-measured pool only — SYNTHETIC fixtures only. These prove
the figure is an honest point-in-time OBSERVED read; they are NOT
historical validation.

Covered: ``getTokenAccountBalance`` parses raw amount + decimals
from the account (decimals never hardcoded, exact decimal
arithmetic, no float); the collector prices both vaults from the
pool's current prices (token price + quote/SOL price from the
already-fetched get_pool response, zero new CoinGecko calls);
a side that cannot be priced is reported in native units with
the USD total UNKNOWN, never invented; a SOL vault that does not
hold WSOL is left unpriced rather than mispriced; a failed or
half-finished read reports no figure at all, never a one-sided
balance as a total; the report carries the figure in §4 beside
the boundary liquidity (never merged into it), in the §10 pool
concentration fact, in §7/§9 when it is missing, and in the
JSON record — labelled CURRENT / OBSERVED, never EXACT; the
verdict is unchanged; no forbidden risk-tier or score claim
appears.
"""

from __future__ import annotations

import json
import urllib.error
from dataclasses import dataclass
from decimal import Decimal
from unittest.mock import patch

import pytest

from tailproof.identity.lineage import (
    Confidence,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.market import MarketSummary, _attach_current_state
from tailproof.providers.coingecko.errors import CoinGeckoError
from tailproof.providers.solana_rpc.client import (
    SolanaRpcClient,
    SolanaRpcError,
)
from tailproof.report import (
    FORBIDDEN_VERDICTS,
    LiquidityObservation,
    build_report,
)
from tailproof.service import _collect_current_liquidity

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOL_VAULT = "SolVault11111111111111111111111111111111111"
TOK_VAULT = "TokVault11111111111111111111111111111111111"

FORBIDDEN_STRINGS = (
    "risk_score", "risk score", "safety score", "risk tier",
    "LOWER CONCERN", "HIGH RISK", "CAUTION", "severity",
    "safe", "scam", "buy", "sell", "avoid", "recommend",
    "top holders",
)


# -- RPC client: getTokenAccountBalance ---------------------------------------

class _Resp:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode()
        self.headers = {}

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _client(**kw):
    kw.setdefault("sleep", False)
    return SolanaRpcClient(**kw)


def _balance_payload(*, amount="500000000000", decimals=9, slot=462590060):
    return {
        "jsonrpc": "2.0", "id": 1,
        "result": {
            "context": {"slot": slot},
            "value": {
                "amount": amount, "decimals": decimals,
                "uiAmount": 500.0, "uiAmountString": "500",
            },
        },
    }


def test_get_token_account_balance_parses_raw_and_decimals():
    seen = {}

    def fake_open(req, timeout=None):
        seen["body"] = json.loads(req.data)
        return _Resp(_balance_payload())

    with patch("urllib.request.urlopen", fake_open):
        result = _client().get_token_account_balance(SOL_VAULT)
    assert seen["body"]["method"] == "getTokenAccountBalance"
    assert seen["body"]["params"][0] == SOL_VAULT
    assert seen["body"]["params"][1] == {"commitment": "confirmed"}
    assert result["slot"] == 462590060
    assert result["amount"] == 500_000_000_000
    assert isinstance(result["amount"], int)
    assert result["decimals"] == 9
    # Exact decimal arithmetic from raw + decimals — the RPC's
    # float uiAmount (500.0) is never trusted for the figure.
    assert Decimal(result["ui_amount"]) == Decimal("500")


def test_get_token_account_balance_decimals_come_from_the_account():
    # A 6-decimal token vault: 26,409,276 JOB, not 500 SOL.
    payload = _balance_payload(
        amount="26409276000000", decimals=6, slot=7)
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        result = _client().get_token_account_balance(TOK_VAULT)
    assert result["decimals"] == 6
    assert Decimal(result["ui_amount"]) == Decimal("26409276")
    # And an 8-decimal account: the divisor follows the account.
    payload = _balance_payload(amount="1234567890", decimals=8, slot=8)
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        result = _client().get_token_account_balance(TOK_VAULT)
    assert Decimal(result["ui_amount"]) == Decimal("12.34567890")


def test_get_token_account_balance_null_result_is_missing_not_zero():
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp({"result": None})):
        assert _client().get_token_account_balance(SOL_VAULT) is None


def test_get_token_account_balance_null_value_is_missing_not_zero():
    payload = {"result": {"context": {"slot": 1}, "value": None}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        assert _client().get_token_account_balance(SOL_VAULT) is None


def test_get_token_account_balance_unparseable_value_raises():
    payload = {"result": {"context": {"slot": 1},
                          "value": {"amount": "not-a-number",
                                    "decimals": 9}}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        with pytest.raises(SolanaRpcError, match="unparseable"):
            _client().get_token_account_balance(SOL_VAULT)


def test_get_token_account_balance_negative_amount_raises():
    payload = {"result": {"context": {"slot": 1},
                          "value": {"amount": "-5", "decimals": 9}}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        with pytest.raises(SolanaRpcError, match="negative"):
            _client().get_token_account_balance(SOL_VAULT)


def test_get_token_account_balance_rpc_error_passthrough():
    payload = {"error": {"code": -32602, "message": "Invalid params"}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        with pytest.raises(SolanaRpcError, match="-32602"):
            _client().get_token_account_balance(SOL_VAULT)


def test_get_token_account_balance_transport_failure_retries():
    calls = {"n": 0}

    def flaky(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.URLError("down")

    with patch("urllib.request.urlopen", flaky):
        with pytest.raises(Exception):
            _client(max_retries=2).get_token_account_balance(SOL_VAULT)
    assert calls["n"] == 3  # initial + 2 retries


# -- Market: quote price from the already-fetched response --------------------

class _FakePoolClient:
    def __init__(self, attrs=None, error=None):
        self.attrs = attrs
        self.error = error
        self.calls = 0

    def get_pool(self, network, pool_address):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.attrs


def _summary():
    return MarketSummary(
        pool=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13:28Z", to_iso="2026-10-28T19:13:28Z",
    )


def test_attach_current_state_carries_quote_price():
    client = _FakePoolClient(attrs={
        "base_token_price_usd": "0.005",
        "quote_token_price_usd": "200",
        "fdv_usd": "1000000", "reserve_in_usd": "232046.38",
    })
    summary = _attach_current_state(
        client, _summary(), pool_address=JOB_POOL, network="solana")
    assert client.calls == 1  # one get_pool call, shared by all fields
    assert summary.current_price_usd == "0.005"
    assert summary.current_quote_price_usd == "200"
    assert summary.current_fdv_usd == "1000000"


def test_attach_current_state_quote_price_absent_is_none_not_zero():
    client = _FakePoolClient(attrs={"base_token_price_usd": "0.005"})
    summary = _attach_current_state(
        client, _summary(), pool_address=JOB_POOL, network="solana")
    assert summary.current_price_usd == "0.005"
    assert summary.current_quote_price_usd is None


def test_attach_current_state_failure_leaves_prices_none():
    client = _FakePoolClient(error=CoinGeckoError("down"))
    summary = _attach_current_state(
        client, _summary(), pool_address=JOB_POOL, network="solana")
    assert summary.current_price_usd is None
    assert summary.current_quote_price_usd is None
    assert summary.error is not None


# -- Service: collect + price current liquidity -------------------------------

@dataclass
class _Vault:
    address: str
    mint: str


class _FakeRpc:
    def __init__(self, balances=None, error=None):
        self.balances = balances or {}
        self.error = error
        self.calls = []

    def get_token_account_balance(self, address):
        self.calls.append(address)
        if self.error is not None:
            raise self.error
        return self.balances.get(address)


def _balances(*, sol_amount=500_000_000_000, token_amount=26_409_276_000_000,
              sol_decimals=9, token_decimals=6):
    def _ui(amount, decimals):
        value = Decimal(amount).scaleb(-decimals)
        return format(value.normalize(), "f") if value != 0 else "0"
    return {
        SOL_VAULT: {"slot": 462590060, "amount": sol_amount,
                    "decimals": sol_decimals,
                    "ui_amount": _ui(sol_amount, sol_decimals)},
        TOK_VAULT: {"slot": 462590061, "amount": token_amount,
                    "decimals": token_decimals,
                    "ui_amount": _ui(token_amount, token_decimals)},
    }


def _collect(*, rpc=None, token_price="0.005", sol_price="200",
             sol_mint=WSOL):
    return _collect_current_liquidity(
        rpc if rpc is not None else _FakeRpc(_balances()),
        pool=JOB_POOL,
        sol_vault=_Vault(SOL_VAULT, sol_mint),
        token_vault=_Vault(TOK_VAULT, JOB_MINT),
        token_price_usd=token_price, sol_price_usd=sol_price,
        token_symbol="JOB",
    )


def test_collect_prices_both_vaults_exactly():
    result = _collect()
    assert result["classification"] == "OBSERVED"
    # 500 SOL x $200 = $100,000; 26,409,276 JOB x $0.005 = $132,046.38.
    assert Decimal(result["sol_usd"]) == Decimal("100000")
    assert Decimal(result["token_usd"]) == Decimal("132046.38")
    assert Decimal(result["liquidity_usd"]) == Decimal("232046.38")
    assert result["sol_ui_amount"] == "500"
    assert result["token_ui_amount"] == "26409276"
    assert result["sol_decimals"] == 9
    assert result["token_decimals"] == 6
    assert result["unpriced_reason"] is None
    assert result["observed_at_utc"]
    assert result["sol_slot"] == 462590060
    assert result["token_slot"] == 462590061


def test_collect_decimals_are_read_not_hardcoded():
    # 8-decimal token vault: 12.34567890 units, priced the same way.
    rpc = _FakeRpc(_balances(token_amount=1_234_567_890,
                             token_decimals=8))
    result = _collect(rpc=rpc, token_price="2")
    assert Decimal(result["token_ui_amount"]) == Decimal("12.34567890")
    assert Decimal(result["token_usd"]) == Decimal("24.69135780")


def test_collect_missing_token_price_is_native_only_not_invented():
    result = _collect(token_price=None)
    assert result["liquidity_usd"] is None
    assert result["sol_usd"] is not None
    assert result["token_usd"] is None
    assert "token price was not available" in result["unpriced_reason"]
    # The balances themselves are still reported.
    assert result["sol_ui_amount"] == "500"
    assert result["token_ui_amount"] == "26409276"


def test_collect_missing_sol_price_is_native_only_not_invented():
    result = _collect(sol_price=None)
    assert result["liquidity_usd"] is None
    assert result["sol_usd"] is None
    assert result["token_usd"] is not None
    assert "SOL price was not available" in result["unpriced_reason"]


def test_collect_unparseable_price_is_missing_not_zero():
    result = _collect(token_price="not-a-price")
    assert result["liquidity_usd"] is None
    assert "token price was not available" in result["unpriced_reason"]


def test_collect_non_wsol_sol_vault_is_left_unpriced():
    # The quote price prices the quote token. A SOL vault holding
    # USDC must not be priced as SOL.
    result = _collect(sol_mint=USDC_MINT)
    assert result["sol_usd"] is None
    assert result["liquidity_usd"] is None
    assert "does not hold WSOL" in result["unpriced_reason"]
    assert result["token_usd"] is not None


def test_collect_one_vault_failing_reports_no_figure():
    rpc = _FakeRpc(_balances(), error=RuntimeError("down"))
    result = _collect(rpc=rpc)
    assert result == {"error": "Current vault-balance lookup failed"}


def test_collect_one_vault_missing_reports_no_figure():
    balances = _balances()
    del balances[TOK_VAULT]
    result = _collect(rpc=_FakeRpc(balances))
    assert result["error"].startswith(
        "Current vault-balance lookup did not return")
    assert "token vault" in result["error"]
    # No one-sided balance is ever presented as a total.
    assert "liquidity_usd" not in result


def test_collect_rpc_without_method_returns_none():
    assert _collect(rpc=object()) is None


def test_collect_reads_both_vaults():
    rpc = _FakeRpc(_balances())
    _collect(rpc=rpc)
    assert rpc.calls == [SOL_VAULT, TOK_VAULT]  # exactly 2 RPC calls


# -- Report: §4, §7, §9, §10 --------------------------------------------------

def _pool(address=JOB_POOL, *, dex="pumpswap", base=JOB_MINT, quote=WSOL,
          created="2026-10-27T19:13:28Z"):
    return DiscoveredPool(address=address, name="JOB / SOL", dex=dex,
                          base_token_address=base,
                          quote_token_address=quote,
                          pool_created_at=created, queried_mint=JOB_MINT)


def _resolution(*, pools=None, confidence=None):
    pools = list(pools) if pools is not None else [_pool()]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side])
    assess_confidence(record)
    if confidence is not None:
        record.confidence = confidence
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=pools, pools_complete=True)


def _market(*, trade_count=999, volume="53796.66", complete=False):
    summary = MarketSummary(
        pool=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13:28Z", to_iso="2026-10-28T19:13:28Z",
        trade_count=trade_count, volume_usd=Decimal(volume),
        volume_complete=complete,
        current_price_usd="0.005", current_quote_price_usd="200",
    )
    return summary


def _current(*, liquidity_usd="232046.38", error=None):
    if error is not None:
        return {"error": error}
    return {
        "pool": JOB_POOL, "classification": "OBSERVED",
        "sol_vault": SOL_VAULT, "token_vault": TOK_VAULT,
        "sol_amount": 500_000_000_000, "sol_decimals": 9,
        "sol_ui_amount": "500",
        "token_amount": 26_409_276_000_000, "token_decimals": 6,
        "token_ui_amount": "26409276", "token_symbol": "JOB",
        "sol_price_usd": "200", "token_price_usd": "0.005",
        "sol_usd": "100000", "token_usd": "132046.38",
        "liquidity_usd": liquidity_usd,
        "unpriced_reason": None,
        "sol_slot": 462590060, "token_slot": 462590061,
        "observed_at_utc": "2026-12-07T19:00:00Z",
    }


def _observation(*, classification="EXACT", current="priced"):
    current_liquidity = None
    if current == "priced":
        current_liquidity = _current()
    elif current == "unpriced":
        current_liquidity = _current(liquidity_usd=None)
        current_liquidity["sol_usd"] = None
        current_liquidity["token_usd"] = None
        current_liquidity["sol_price_usd"] = None
        current_liquidity["token_price_usd"] = None
        current_liquidity["unpriced_reason"] = (
            "SOL price was not available")
    elif current == "error":
        current_liquidity = _current(
            error="Current vault-balance lookup failed")
    return LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131859.82", side_gap_pct="0.95",
        data_quality="ok", classification=classification,
        classification_reasons=[],
        classification_version="2026-12-03.3",
        limitation="Boundary-trade balance: liquidity seconds before T.",
        walk_complete=True, deposit_detection_verified=True,
        boundary_verified_onchain_last=True,
        lp_event_count=0, unknown_event_count=0,
        sol_vault=SOL_VAULT, token_vault=TOK_VAULT,
        evidence_refs=["sigboundary", JOB_POOL],
        current_liquidity=current_liquidity)


def _report(*, observation=None, market=None):
    return build_report(
        resolution=_resolution(),
        market_summaries=[market if market is not None else _market()],
        observations=[observation if observation is not None
                      else _observation()],
        evidence_entries=[], errors=[],
        solana_mint={"supply": 974_087_433_448_798, "decimals": 6,
                     "is_initialized": True, "mint_authority": None,
                     "freeze_authority": None,
                     "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"},
        largest_accounts={"slot": 462590060, "accounts": []},
    )


def _section_4(report):
    start = report.markdown.index("## 4. Liquidity observations")
    end = report.markdown.index("## 5. Relevant on-chain evidence")
    return report.markdown[start:end]


def _section_10(report):
    # §10 only: §11/§12 follow it, and §12's required wording
    # (surviving a challenge never means safe) is outside this
    # section's forbidden-language scope.
    start = report.markdown.index("## 10. Risk-relevant facts")
    end = report.markdown.index("## 11. Source disagreements", start)
    return report.markdown[start:end]


def test_section_4_priced_current_liquidity_is_observed_not_exact():
    report = _report()
    section = _section_4(report)
    assert "- Current liquidity (USD): $232,046.38 — OBSERVED" in section
    assert "point-in-time read" in section
    assert "500 SOL and 26409276 JOB" in section
    assert "getTokenAccountBalance" in section
    assert "not the boundary liquidity above" in section
    assert "not EXACT under Route C rules" in section
    # The boundary figure is still there, distinct and untouched.
    assert "- Boundary liquidity (USD): $131,859.82" in section
    assert section.index("Boundary liquidity (USD)") < section.index(
        "Current liquidity (USD)")


def test_section_4_unpriced_reports_native_balances_not_usd():
    report = _report(observation=_observation(current="unpriced"))
    section = _section_4(report)
    assert "- Current liquidity (USD): UNKNOWN" in section
    assert "SOL price was not available" in section
    assert "500 SOL and 26409276 JOB" in section
    assert "Native balances only" in section
    assert "never presented as a USD figure" in section


def test_section_4_failed_read_is_unknown_not_partial():
    report = _report(observation=_observation(current="error"))
    section = _section_4(report)
    assert "- Current liquidity (USD): UNKNOWN" in section
    assert "Current vault-balance lookup failed" in section
    assert "No partial figure is reported" in section
    assert "$232,046.38" not in section


def test_section_4_no_read_is_unknown_with_reason():
    report = _report(observation=_observation(current=None))
    section = _section_4(report)
    assert "- Current liquidity (USD): UNKNOWN" in section
    assert "no current vault-balance read ran" in section


def test_section_10_pool_concentration_carries_current_figure():
    report = _report()
    facts = {f["id"]: f for f in report.data["risk_facts"]}
    assert len(report.data["risk_facts"]) == 18
    fact = facts["pool_concentration"]
    assert fact["classification"] == "OBSERVED"
    assert "Boundary liquidity $131,859.82 (EXACT)" in fact["value"]
    assert "current liquidity $232,046.38 (OBSERVED" in fact["value"]
    assert "The vaults now hold 500 SOL and 26409276 JOB" in fact["means"]
    assert "not a boundary measurement and not EXACT" in (
        fact["does_not_establish"])
    assert "getTokenAccountBalance" in fact["evidence"]
    # The Markdown §10 renders the same fact from the same list.
    assert "current liquidity $232,046.38" in _section_10(report)


def test_section_10_no_current_read_keeps_boundary_only_wording():
    report = _report(observation=_observation(current=None))
    facts = {f["id"]: f for f in report.data["risk_facts"]}
    fact = facts["pool_concentration"]
    assert "current liquidity UNKNOWN" in fact["value"]
    assert "no current vault-balance read ran" in fact["value"]
    assert "not the liquidity now" in fact["does_not_establish"]


def test_section_7_and_9_name_the_current_gap():
    report = _report(observation=_observation(current=None))
    assert "Current liquidity for the measured pool was not read" in (
        report.markdown)
    assert "Read the measured pool's current vault balances" in (
        report.markdown)
    priced = _report()
    assert "Current liquidity for the measured pool was not read" not in (
        priced.markdown)
    assert "Read the measured pool's current vault balances" not in (
        priced.markdown)


def test_current_liquidity_in_json_record():
    report = _report()
    stored = report.data["liquidity_observations"][0]["current_liquidity"]
    assert stored["liquidity_usd"] == "232046.38"
    assert stored["classification"] == "OBSERVED"
    assert stored["sol_vault"] == SOL_VAULT
    assert stored["token_vault"] == TOK_VAULT


def test_verdict_unchanged_by_current_liquidity():
    report = _report()
    assert report.verdict == (
        "Checks run as described below; no risk conclusion is drawn.")
    # And a report without the read has the same verdict.
    assert _report(observation=_observation(current=None)).verdict == (
        report.verdict)


def test_no_forbidden_language_in_current_liquidity_sections():
    for report in (
        _report(),
        _report(observation=_observation(current="unpriced")),
        _report(observation=_observation(current="error")),
        _report(observation=_observation(current=None)),
    ):
        blob = _section_4(report) + _section_10(report)
        for forbidden in FORBIDDEN_VERDICTS:
            assert forbidden not in blob
        for phrase in FORBIDDEN_STRINGS:
            assert phrase.lower() not in blob.lower()
        # The current figure itself is never labelled EXACT: the
        # only EXACT in its line is the "not EXACT" disclaimer.
        for line in blob.splitlines():
            if line.startswith("- Current liquidity"):
                assert "— OBSERVED" in line or "UNKNOWN" in line
                assert "— EXACT" not in line
