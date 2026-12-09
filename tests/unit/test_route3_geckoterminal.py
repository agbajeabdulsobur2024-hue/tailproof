"""Tests for Route 3 — GeckoTerminal pool-list cross-check —
SYNTHETIC fixtures only. These prove the cross-check is recorded
honestly; they are NOT historical validation.

Covered: the collector (no client -> None, fake client -> result
dict, raising client -> failed dict, never a raise); the report
carries the GeckoTerminal list as ``solana_pools`` with every
entry labelled source "geckoterminal", plus the full attempt
outcome in ``geckoterminal_pools``; §2/§5/§7 say it is a second
source / cross-check, never "more complete discovery", and that
it cannot surface inactive pools and does not close the D-19
measurement gap; a failed or inconclusive fetch leaves
``solana_pools`` empty and records the outcome as inconclusive —
never an empty list as a complete discovery; degraded-mode RPC
pool facts still render as vault observations and are never
confused with GeckoTerminal entries; the footer attributes
GeckoTerminal separately and never counts it as Solana RPC
evidence; the verdict is unchanged; no forbidden risk-tier or
score claim appears; end to end, ``check_mint`` with a
GeckoTerminal client makes zero additional CoinGecko calls.
"""

from __future__ import annotations

import json

from tailproof.experiments.evidence import EvidenceStore
from tailproof.identity.lineage import (
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.market import MarketSummary
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
)
from tailproof.providers.geckoterminal.client import (
    GeckoTerminalPool,
    GeckoTerminalPoolsResult,
    compare_pool_lists,
)
from tailproof.report import (
    FORBIDDEN_VERDICTS,
    LiquidityObservation,
    build_report,
)
from tailproof.service import _collect_geckoterminal_pools, check_mint

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
OTHER_POOL = "OtherPool11111111111111111111111111111111111"
METEORA_POOL = "MeteoraPool11111111111111111111111111111111"
WSOL = "So11111111111111111111111111111111111111112"
SOL_VAULT = "SolVault11111111111111111111111111111111111"
TOK_VAULT = "TokVault11111111111111111111111111111111111"

FORBIDDEN_STRINGS = (
    "risk_score", "risk score", "LOWER CONCERN", "HIGH RISK", "CAUTION",
    "safety score", "risk tier", "Signal A flag", "signal_a_flag",
    "R > 50", "top holders", "more complete discovery",
    "complete discovery",
)


def _gt_pool(address=JOB_POOL, *, dex="pumpswap", base=JOB_MINT,
             quote=WSOL, created="2026-10-27T19:13:28Z"):
    return GeckoTerminalPool(
        address=address, dex=dex, name="JOB / SOL",
        base_mint=base, quote_mint=quote, pool_created_at=created,
    )


def _gt_result_ok(*, pools=None, coingecko_addresses=None):
    pools = list(pools) if pools is not None else [_gt_pool()]
    comparison = None
    if coingecko_addresses is not None:
        comparison = compare_pool_lists(
            {p.address for p in pools}, coingecko_addresses,
        )
    return GeckoTerminalPoolsResult(
        mint=JOB_MINT, status="ok", pools=pools, pages_fetched=1,
        attempts=1, empty_responses=0, retries=0, truncated=False,
        observed_at_utc="2026-12-07T19:00:00Z", error=None,
        comparison=comparison,
    ).to_dict()


def _gt_result_failed(*, status="failed"):
    return GeckoTerminalPoolsResult(
        mint=JOB_MINT, status=status, pools=[], pages_fetched=1,
        attempts=3, empty_responses=3 if status == "empty_after_retries" else 0,
        retries=2, truncated=False,
        observed_at_utc="2026-12-07T19:00:00Z",
        error=(
            "GeckoTerminal returned an empty pool list after 3 "
            "attempt(s); the cross-check is inconclusive — an empty "
            "response is not proof no pools exist."
            if status == "empty_after_retries"
            else "GeckoTerminal returned HTTP 429 after 3 attempt(s); "
            "the cross-check is inconclusive."
        ),
        comparison=None,
    ).to_dict()


def _pool(address=JOB_POOL, *, dex="pumpswap", base=JOB_MINT, quote=WSOL,
          created="2026-10-27T19:13:28Z"):
    return DiscoveredPool(address=address, name="JOB / SOL", dex=dex,
                          base_token_address=base,
                          quote_token_address=quote,
                          pool_created_at=created, queried_mint=JOB_MINT)


def _resolution(*, pools=None):
    pools = list(pools) if pools is not None else [_pool()]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side])
    assess_confidence(record)
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=pools, pools_complete=True)


def _observation(*, classification="APPROXIMATE"):
    return LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification=classification,
        classification_reasons=["intervening_activity_unchecked"],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=False, deposit_detection_verified=False,
        boundary_verified_onchain_last=False,
        lp_event_count=None, unknown_event_count=None,
        sol_vault=SOL_VAULT, token_vault=TOK_VAULT,
        evidence_refs=["sigboundary", JOB_POOL])


def _report(*, geckoterminal_pools=None, solana_pool_facts=None,
            resolution=None, observations=None):
    return build_report(
        resolution=resolution or _resolution(),
        market_summaries=[],
        observations=list(observations if observations is not None
                          else [_observation()]),
        evidence_entries=[], errors=[],
        solana_pool_facts=solana_pool_facts,
        geckoterminal_pools=geckoterminal_pools,
    )


def _assert_no_forbidden(markdown, data):
    blob = markdown + json.dumps(data, sort_keys=True)
    # The report disclaims risk tiers / scores in negation form
    # ("never a risk tier", "no risk tier", "not a more complete
    # discovery") — those are honest disclaimers, not claims.
    # Strip the known negation phrases first, then assert no
    # positive claim of a tier, score, verdict, or "more complete
    # discovery" remains.
    for negation in (
        "never a risk tier",
        "and no risk tier",
        "no risk tier",
        "not a more complete discovery",
    ):
        blob = blob.replace(negation, "")
    for forbidden in FORBIDDEN_STRINGS:
        assert forbidden not in blob, f"forbidden string present: {forbidden}"
    for forbidden in FORBIDDEN_VERDICTS:
        assert forbidden not in markdown


# -- collector ------------------------------------------------------------

class _FakeGT:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def get_token_pools(self, mint, *, coingecko_addresses=None):
        self.calls.append((mint, coingecko_addresses))
        return self.result


class _RaisingGT:
    def get_token_pools(self, mint, *, coingecko_addresses=None):
        raise RuntimeError("boom")


def test_collector_no_client_returns_none():
    assert _collect_geckoterminal_pools(None, JOB_MINT, {JOB_POOL}) is None
    assert _collect_geckoterminal_pools(object(), JOB_MINT, {JOB_POOL}) is None


def test_collector_passes_coingecko_addresses_for_comparison():
    fake = _FakeGT(_gt_result_ok(coingecko_addresses={JOB_POOL}))
    result = _collect_geckoterminal_pools(fake, JOB_MINT, {JOB_POOL})
    assert result is not None
    assert result["status"] == "ok"
    assert result["comparison"]["in_both_count"] == 1
    assert fake.calls == [(JOB_MINT, {JOB_POOL})]


def test_collector_raising_client_returns_failed_dict_never_raises():
    result = _collect_geckoterminal_pools(_RaisingGT(), JOB_MINT, set())
    assert result["status"] == "failed"
    assert result["pools"] == []
    assert "failed" in result["error"]


# -- report: ok cross-check -------------------------------------------------

def test_ok_cross_check_populates_solana_pools_with_source_labels():
    gt = _gt_result_ok(
        pools=[_gt_pool(), _gt_pool(OTHER_POOL, dex="raydium")],
        coingecko_addresses={JOB_POOL},
    )
    report = _report(geckoterminal_pools=gt)
    data = report.data
    assert len(data["solana_pools"]) == 2
    assert {p["address"] for p in data["solana_pools"]} == {
        JOB_POOL, OTHER_POOL,
    }
    assert all(p["source"] == "geckoterminal" for p in data["solana_pools"])
    # GeckoTerminal entries carry no vault fields — never shaped
    # into SolanaPool entries.
    assert all("base_vault" not in p for p in data["solana_pools"])
    assert all("vault_balances_verified" not in p
               for p in data["solana_pools"])
    assert data["geckoterminal_pools"]["status"] == "ok"
    assert data["geckoterminal_pools"]["attempts"] == 1
    assert data["geckoterminal_pools"]["comparison"]["in_both_count"] == 1
    assert data["geckoterminal_pools"]["comparison"][
        "only_in_geckoterminal"] == [OTHER_POOL]


def test_ok_cross_check_copy_is_honest_in_sections_2_5_7():
    gt = _gt_result_ok(
        pools=[_gt_pool(), _gt_pool(OTHER_POOL, dex="raydium")],
        coingecko_addresses={JOB_POOL},
    )
    report = _report(geckoterminal_pools=gt)
    md = report.markdown
    assert "second source / cross-check of the CoinGecko pool list" in md
    assert "not a more complete discovery" in md
    assert "never surface inactive pools" in md
    assert "does not close the identified-only measurement gap" in md
    # The pool CoinGecko missed is named, the CoinGecko list stands.
    assert OTHER_POOL in md
    # Footer attributes GeckoTerminal separately from Solana RPC.
    assert "Pool list cross-check: GeckoTerminal" in md
    _assert_no_forbidden(md, report.data)


def test_ok_cross_check_section_7_states_the_limitation():
    report = _report(geckoterminal_pools=_gt_result_ok(
        coingecko_addresses={JOB_POOL}))
    section7 = report.markdown.split("## 7. Unknowns and limitations")[1]
    section7 = section7.split("## 8.")[0]
    assert "Pool-list cross-check" in section7
    assert "cannot surface inactive pools" in section7
    assert "does not close the identified-only measurement gap" in section7


# -- report: failed / inconclusive ------------------------------------------

def test_failed_cross_check_leaves_solana_pools_empty_and_says_so():
    report = _report(geckoterminal_pools=_gt_result_failed())
    data = report.data
    assert data["solana_pools"] == []
    assert data["geckoterminal_pools"]["status"] == "failed"
    assert data["geckoterminal_pools"]["attempts"] == 3
    md = report.markdown
    assert "INCONCLUSIVE" in md
    assert "no pool was added or removed on the basis of this check" in md
    assert "The CoinGecko list above stands on its own" in md
    _assert_no_forbidden(md, data)


def test_empty_after_retries_is_inconclusive_never_zero_pools():
    report = _report(
        geckoterminal_pools=_gt_result_failed(status="empty_after_retries"))
    data = report.data
    assert data["solana_pools"] == []
    assert data["geckoterminal_pools"]["status"] == "empty_after_retries"
    md = report.markdown
    assert "INCONCLUSIVE" in md
    assert "an empty response is not proof no pools exist" in md
    # The report never claims the token has no pools.
    assert "No pools were returned for this mint." not in md
    _assert_no_forbidden(md, data)


def test_no_cross_check_keeps_solana_pools_empty_and_no_gt_copy():
    report = _report(geckoterminal_pools=None)
    assert report.data["solana_pools"] == []
    assert report.data["geckoterminal_pools"] is None
    # Insight 08: the §10 pool-trade-flow fact names its source
    # endpoint (GeckoTerminal pool trades) even when the lookup
    # did not run — that is the fact's evidence, not a pool-list
    # cross-check. No cross-check copy exists outside §10.
    before_section_10 = report.markdown.split(
        "## 10. Risk-relevant facts")[0]
    assert "GeckoTerminal" not in before_section_10


# -- report: degraded-mode RPC facts are not confused with GT ---------------

def test_degraded_rpc_facts_still_render_as_vault_observations():
    rpc_fact = {
        "address": JOB_POOL, "dex": "raydium", "base_mint": JOB_MINT,
        "quote_mint": WSOL, "base_vault": SOL_VAULT,
        "quote_vault": TOK_VAULT, "lp_mint": None,
        "pool_open_time": None, "pool_created_at": "2026-10-27T19:13:28Z",
        "base_vault_amount_raw": 500_000_000_000,
        "quote_vault_amount_raw": 123_456_789,
        "vault_balances_observed_at": "2026-12-07T19:00:00Z",
        "vault_balances_verified": True,
        "vault_balance_error": None,
    }
    report = _report(solana_pool_facts=[rpc_fact])
    data = report.data
    assert len(data["solana_pools"]) == 1
    assert data["solana_pools"][0]["base_vault_amount_raw"] == 500_000_000_000
    assert "source" not in data["solana_pools"][0]
    md = report.markdown
    assert "Pools discovered on-chain (Solana RPC" in md
    assert "500,000,000,000 raw units" in md
    # Insight 08: the §10 pool-trade-flow fact names its source
    # endpoint (GeckoTerminal pool trades) even when the lookup
    # did not run — that is the fact's evidence, not a pool-list
    # cross-check. The RPC pool facts above it carry no GT copy.
    before_section_10 = md.split("## 10. Risk-relevant facts")[0]
    assert "GeckoTerminal" not in before_section_10
    _assert_no_forbidden(md, data)


def test_gt_entries_do_not_count_as_solana_rpc_evidence():
    # A report with ONLY GeckoTerminal pools (no observations, no
    # mint facts, no vault facts) must not claim "On-chain
    # evidence: independent Solana RPC observations" — the GT list
    # is a second API source, not RPC evidence.
    report = build_report(
        resolution=_resolution(),
        market_summaries=[],
        observations=[],
        evidence_entries=[], errors=[],
        geckoterminal_pools=_gt_result_ok(coingecko_addresses={JOB_POOL}),
    )
    md = report.markdown
    assert "On-chain evidence: independent Solana RPC observations." not in md
    assert "Pool list cross-check: GeckoTerminal" in md


# -- verdict unchanged ------------------------------------------------------

def test_verdict_unchanged_by_cross_check():
    plain = _report(geckoterminal_pools=None)
    checked = _report(geckoterminal_pools=_gt_result_ok(
        coingecko_addresses={JOB_POOL}))
    assert checked.verdict == plain.verdict
    assert checked.verdict_reason == plain.verdict_reason


# -- end to end through check_mint ------------------------------------------

class _StubCoinGecko:
    """Minimal CoinGecko stub: one Meteora base-side pool, so no pool
    is a D-19 measurable candidate and check_mint returns on the
    no-measurable-pool path (no market / Route C calls). Counts
    CoinGecko calls so the test can prove Route 3 adds none."""

    def __init__(self):
        self.calls = []

    def get_token(self, network, mint):
        self.calls.append(("get_token", mint))
        return {"name": "JOB", "symbol": "JOB", "decimals": 6}

    def get_token_pools(self, mint, **kw):
        self.calls.append(("get_token_pools", mint))
        return TokenPoolsResult(
            mint=mint,
            pools=[TokenPool(
                address=METEORA_POOL, name="JOB / SOL", dex="meteora",
                base_token_address=JOB_MINT,
                quote_token_address=WSOL,
                pool_created_at="2026-10-27T19:13:00Z",
                fdv_usd="100000", reserve_in_usd="50000",
                queried_mint=JOB_MINT,
            )],
            pages_fetched=1, complete=True,
        )


class _BareRpc:
    """RPC client with no lookups at all."""


def test_check_mint_with_geckoterminal_populates_solana_pools(tmp_path):
    cg = _StubCoinGecko()
    fake_gt = _FakeGT(_gt_result_ok(
        pools=[_gt_pool(METEORA_POOL, dex="meteora")],
        coingecko_addresses={METEORA_POOL},
    ))
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=_BareRpc(), store=store,
        geckoterminal=fake_gt,
    )
    assert outcome.status == "completed"
    data = outcome.report.data
    assert len(data["solana_pools"]) == 1
    assert data["solana_pools"][0]["address"] == METEORA_POOL
    assert data["solana_pools"][0]["source"] == "geckoterminal"
    assert data["geckoterminal_pools"]["status"] == "ok"
    assert data["geckoterminal_pools"]["comparison"]["in_both_count"] == 1
    assert "second source / cross-check" in outcome.report.markdown
    # Zero new CoinGecko calls: resolve only (get_token +
    # get_token_pools), identical with and without the GT client.
    assert cg.calls == [
        ("get_token", JOB_MINT), ("get_token_pools", JOB_MINT),
    ]


def test_check_mint_without_geckoterminal_keeps_solana_pools_empty(tmp_path):
    cg = _StubCoinGecko()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=_BareRpc(), store=store)
    assert outcome.status == "completed"
    assert outcome.report.data["solana_pools"] == []
    assert outcome.report.data["geckoterminal_pools"] is None
    assert cg.calls == [
        ("get_token", JOB_MINT), ("get_token_pools", JOB_MINT),
    ]
