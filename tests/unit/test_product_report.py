"""Tests for the Track A report builder (Track B verification) —
SYNTHETIC fixtures only. These prove the report is honest; they are
NOT historical validation.

Covered: all ten sections present; the INSUFFICIENT EVIDENCE paths
(unresolved identity, pool-discovery failure, retrieval errors, no
observations, failed measurement, non-EXACT measurement);
the plain-language summary path (resolved identity + all EXACT);
APPROXIMATE never presented as EXACT; no forbidden risk-tier or
score claims anywhere in the Markdown or JSON; evidence references
traceable (filename + sha256); no Jupiter link-out on unresolved
identity.
"""

from __future__ import annotations

import json

import pytest

from tailproof.identity.lineage import (
    Confidence,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.market import MarketSummary
from tailproof.report import (
    FORBIDDEN_VERDICTS,
    INSUFFICIENT_EVIDENCE,
    LiquidityObservation,
    build_report,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"

REPORT_SECTIONS = (
    "## 1. Token identity",
    "## 2. Pool overview",
    "## 3. Market activity",
    "## 4. Liquidity observations",
    "## 5. Relevant on-chain evidence",
    "## 6. Findings",
    "## 7. Unknowns and limitations",
    "## 8. Evidence references",
    "## 9. Suggested next investigations",
    "## 10. Risk-relevant facts",
)

FORBIDDEN_STRINGS = (
    "risk_score", "risk score", "LOWER CONCERN", "HIGH RISK", "CAUTION",
    "Signal A flag", "signal_a_flag", "safety score", "R > 50",
)


def _pool(address=JOB_POOL, *, dex="pumpswap", base=JOB_MINT, quote=WSOL,
          created="2026-10-27T19:13:28Z"):
    return DiscoveredPool(address=address, name="JOB / SOL", dex=dex,
                          base_token_address=base,
                          quote_token_address=quote,
                          pool_created_at=created, queried_mint=JOB_MINT)


def _resolution(*, pools=None, confidence=None, pools_error=None,
                token_error=None):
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
        record=record, pools=pools,
        token_lookup_error=token_error, pools_error=pools_error,
        pools_complete=pools_error is None)


def _market(*, volume="1234.50", complete=True, error=None):
    from decimal import Decimal
    summary = MarketSummary(
        pool=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13",
        trade_count=3, volume_usd=Decimal(volume),
        volume_complete=complete, volume_data_quality="ok",
        pages_fetched=1, current_price_usd="0.001",
        current_fdv_usd="100000", current_reserve_in_usd="50000",
        current_as_of="CURRENT (pool state at check time, not history)",
        error=error)
    return summary


def _observation(*, classification="APPROXIMATE",
                 reasons=("intervening_activity_unchecked",),
                 error=None):
    return LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification=classification,
        classification_reasons=list(reasons),
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T, "
                   "NOT proven exact L(T)",
        walk_complete=False, deposit_detection_verified=False,
        boundary_verified_onchain_last=False,
        lp_event_count=None, unknown_event_count=None,
        error=error,
        evidence_refs=["sigboundary", JOB_POOL])


def _entries():
    return [{"filename": "20261203T000000Z_route-c-job.json",
             "sha256": "a" * 64, "label": "route-c-job",
             "note": "boundary measurement"}]


def _check_no_forbidden(report, *, where):
    text = report.markdown + json.dumps(report.data, default=str)
    for banned in FORBIDDEN_STRINGS:
        assert banned not in text, f"{where}: forbidden claim {banned!r}"
    for banned in FORBIDDEN_VERDICTS:
        assert banned not in report.verdict, (
            f"{where}: verdict claims risk tier {banned!r}")


def _check_sections(report, *, where):
    for section in REPORT_SECTIONS:
        assert section in report.markdown, f"{where}: missing {section!r}"


# -- INSUFFICIENT EVIDENCE paths --------------------------------------------

def test_report_unresolved_identity_is_insufficient_evidence():
    resolution = _resolution(pools=[], confidence=Confidence.UNRESOLVED)
    report = build_report(resolution=resolution, market_summaries=[],
                          observations=[], evidence_entries=[])
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "UNRESOLVED" in report.verdict_reason
    assert "jup.ag" not in report.markdown  # no link-out on unresolved
    _check_sections(report, where="unresolved report")
    _check_no_forbidden(report, where="unresolved report")


def test_report_pool_discovery_failure_is_insufficient_evidence():
    resolution = _resolution(pools=[], pools_error="pool discovery failed: boom")
    report = build_report(resolution=resolution, market_summaries=[],
                          observations=[], evidence_entries=[])
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "Pool discovery FAILED" in report.markdown
    assert "not proof no other pools exist" in report.markdown
    _check_sections(report, where="pools-error report")
    _check_no_forbidden(report, where="pools-error report")


def test_report_retrieval_errors_are_insufficient_evidence():
    resolution = _resolution()
    report = build_report(resolution=resolution, market_summaries=[],
                          observations=[], evidence_entries=[],
                          errors=["windowed volume lookup failed: boom"])
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "Retrieval failure" in report.markdown
    _check_no_forbidden(report, where="errors report")


def test_report_no_observations_is_insufficient_evidence():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[], evidence_entries=[])
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "No pool was measured" in report.verdict_reason
    assert "No liquidity measurement was performed" in report.markdown
    _check_sections(report, where="no-observations report")
    _check_no_forbidden(report, where="no-observations report")


def test_report_failed_measurement_is_insufficient_evidence():
    resolution = _resolution()
    obs = _observation(error="no trades in window")
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[obs], evidence_entries=_entries())
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "Measurement FAILED" in report.markdown
    assert "no classification" in report.markdown
    _check_no_forbidden(report, where="failed-measurement report")


def test_report_approximate_measurement_is_insufficient_evidence():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[_observation()],
                          evidence_entries=_entries())
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "not EXACT" in report.verdict_reason
    # APPROXIMATE is shown as APPROXIMATE, never upgraded.
    assert "Classification: **APPROXIMATE**" in report.markdown
    assert "NOT presented as EXACT" in report.markdown
    assert "intervening_activity_unchecked" in report.markdown
    _check_sections(report, where="approximate report")
    _check_no_forbidden(report, where="approximate report")


def test_report_unclassified_measurement_is_insufficient_evidence():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[_observation(classification=None,
                                                     reasons=[])],
                          evidence_entries=[])
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "UNCLASSIFIED" in report.markdown


def test_report_low_identity_is_insufficient_evidence_even_when_exact():
    # D-24 (synthesis fix for O-B1): LOW identity cannot support a
    # conclusion beyond insufficient evidence, even if every
    # measurement is EXACT.
    resolution = _resolution(confidence=Confidence.LOW)
    obs = _observation(classification="EXACT", reasons=[])
    obs.walk_complete = True
    obs.deposit_detection_verified = True
    obs.boundary_verified_onchain_last = True
    obs.lp_event_count = 0
    obs.unknown_event_count = 0
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[obs], evidence_entries=_entries())
    assert report.verdict == INSUFFICIENT_EVIDENCE
    assert "LOW confidence" in report.verdict_reason
    assert "jup.ag" not in report.markdown
    _check_sections(report, where="low-identity report")
    _check_no_forbidden(report, where="low-identity report")


def test_report_jupiter_link_only_on_plain_language_summary():
    # D-24 (synthesis fix for O-B11): the Jupiter link-out is shown
    # only when the verdict is the plain-language summary, never on
    # an INSUFFICIENT EVIDENCE verdict — the module docstring already
    # said "never on insufficient/unresolved identity" and the code
    # did not honour it.
    approx = build_report(resolution=_resolution(),
                          market_summaries=[_market()],
                          observations=[_observation()],
                          evidence_entries=_entries())
    assert approx.verdict == INSUFFICIENT_EVIDENCE
    assert "jup.ag" not in approx.markdown
    obs = _observation(classification="EXACT", reasons=[])
    obs.walk_complete = True
    obs.deposit_detection_verified = True
    obs.boundary_verified_onchain_last = True
    obs.lp_event_count = 0
    obs.unknown_event_count = 0
    exact = build_report(resolution=_resolution(),
                         market_summaries=[_market()],
                         observations=[obs], evidence_entries=_entries())
    assert exact.verdict != INSUFFICIENT_EVIDENCE
    assert "jup.ag" in exact.markdown


# -- plain-language summary path ----------------------------------------------

def test_report_all_exact_resolved_is_plain_language_summary():
    resolution = _resolution()
    obs = _observation(classification="EXACT", reasons=[])
    obs.walk_complete = True
    obs.deposit_detection_verified = True
    obs.boundary_verified_onchain_last = True
    obs.lp_event_count = 0
    obs.unknown_event_count = 0
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[obs], evidence_entries=_entries())
    assert report.verdict != INSUFFICIENT_EVIDENCE
    assert "no risk conclusion is drawn" in report.verdict
    assert "not a safety claim" in report.verdict_reason
    assert "Classification: **EXACT**" in report.markdown
    _check_sections(report, where="all-exact report")
    _check_no_forbidden(report, where="all-exact report")


# -- honesty details -----------------------------------------------------------

def test_report_partial_volume_is_labelled_partial_not_total():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market(complete=False)],
                          observations=[], evidence_entries=[])
    assert "PARTIAL" in report.markdown
    assert "lower bound, not the window total" in report.markdown


# -- D-PROD-1: §7 OHLCV line is conditional on candles -----------------------
# The fresh production investigation 6014140f078c4a809615e8d5cb6c0d3c had
# 25 hourly candles in §3 while §7 still claimed "OHLCV was not
# available in this check". The standing §7 line is now emitted only
# when no candles were retrieved in the check.

OHLCV_UNAVAILABLE_LINE = "- OHLCV was not available in this check (see §3)."


def _market_with_candles(*, n=25):
    # Fresh-production shape: GeckoTerminal hourly candles for the
    # PumpSwap pool, with the available status §3 reports verbatim.
    summary = _market()
    summary.ohlcv_candles = [
        {"timestamp": "2026-10-27T19:00:00Z", "open": "0.00005017",
         "high": "0.00020426", "low": "0.00005017",
         "close": "0.00020426", "volume": "1000"}
        for _ in range(n)
    ]
    summary.ohlcv_candles_received = n
    summary.ohlcv_hours_expected = 24
    summary.ohlcv_source = "geckoterminal"
    summary.ohlcv_status = (
        "OHLCV available: 25 hourly candles from GeckoTerminal "
        "(OBSERVED — third-party provider data, not independently "
        "verified by our own measurement), 24/24 whole hours covered "
        "in the window.")
    return summary


def _section7(markdown):
    start = markdown.index("## 7. Unknowns and limitations")
    end = markdown.index("## 8. Evidence references")
    return markdown[start:end]


def test_report_section7_omits_ohlcv_unavailable_when_candles_present():
    report = build_report(resolution=_resolution(),
                          market_summaries=[_market_with_candles()],
                          observations=[_observation()],
                          evidence_entries=_entries())
    assert "OHLCV available: 25 hourly candles from GeckoTerminal" \
        in report.markdown
    assert OHLCV_UNAVAILABLE_LINE not in _section7(report.markdown)
    assert OHLCV_UNAVAILABLE_LINE not in report.markdown
    # No other section changes: the §9 next step for missing OHLCV
    # stays absent too, and the verdict is untouched.
    assert "do not substitute another pool's candles" not in report.markdown
    assert report.verdict == INSUFFICIENT_EVIDENCE


def test_report_section7_keeps_ohlcv_unavailable_when_no_candles():
    # The seeded record has no candles; §7 must keep the line exactly
    # as before the fix — once in the check-specific list, once in the
    # standing limitations.
    report = build_report(resolution=_resolution(),
                          market_summaries=[_market()],
                          observations=[_observation()],
                          evidence_entries=_entries())
    assert _section7(report.markdown).count(OHLCV_UNAVAILABLE_LINE) == 2
    assert "do not substitute another pool's candles" in report.markdown
    assert report.verdict == INSUFFICIENT_EVIDENCE


def test_report_missing_volume_is_unknown_never_zero():
    resolution = _resolution()
    summary = _market()
    summary.trade_count = None
    summary.volume_usd = None
    report = build_report(resolution=resolution,
                          market_summaries=[summary],
                          observations=[], evidence_entries=[])
    assert "UNKNOWN (missing data is never zero)" in report.markdown


def test_report_current_state_labelled_current_never_history():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[], evidence_entries=[])
    assert "CURRENT, pool state at check time, never used as history" \
        in report.markdown
    assert "reserve_in_usd" in report.markdown
    assert "unreliable" in report.markdown


def test_report_evidence_references_carry_filename_and_sha256():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[_observation()],
                          evidence_entries=_entries())
    assert "20261203T000000Z_route-c-job.json" in report.markdown
    assert "a" * 64 in report.markdown
    assert report.data["evidence_entries"] == _entries()
    # The observation's own evidence refs (signature + pool) are shown.
    assert "sigboundary" in report.markdown
    assert JOB_POOL in report.markdown


def test_report_findings_use_verified_observed_unknown_labels():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[_observation()],
                          evidence_entries=[])
    assert "VERIFIED — token identity" in report.markdown
    assert "OBSERVED — pool set" in report.markdown
    assert "OBSERVED — boundary liquidity" in report.markdown


def test_report_no_pools_states_provider_answer_not_proof_of_absence():
    resolution = _resolution(pools=[])
    # No pools returned and no error: MEDIUM confidence is impossible
    # with no pools, so force the record the resolver would build.
    resolution.record.confidence = Confidence.UNRESOLVED
    report = build_report(resolution=resolution, market_summaries=[],
                          observations=[], evidence_entries=[])
    assert "No pools were returned for this mint." in report.markdown
    assert "not proof no pools exist" in report.markdown


def test_report_json_data_matches_markdown_verdict():
    resolution = _resolution()
    report = build_report(resolution=resolution,
                          market_summaries=[_market()],
                          observations=[_observation()],
                          evidence_entries=_entries())
    assert report.data["verdict"] == report.verdict == INSUFFICIENT_EVIDENCE
    assert report.data["mint"] == JOB_MINT
    assert report.data["liquidity_observations"][0]["classification"] \
        == "APPROXIMATE"
    assert report.data["identity"]["confidence"] == "MEDIUM"
    assert len(report.data["market"]) == 1
    assert report.data["market"][0]["pool"] == JOB_POOL


def test_partial_market_line_states_20000_trade_cap():
    """Route 5: the rendered PARTIAL line states the new 200-page /
    20,000-trade fetch cap (derived from market.py's shared budget),
    never the old 1,000-trade cap — and still reports PARTIAL, never
    complete."""
    from decimal import Decimal
    summary = _market(volume="53796.66", complete=False)
    summary.trade_count = 20000
    summary.pages_fetched = 200
    report = build_report(resolution=_resolution(),
                          market_summaries=[summary],
                          observations=[], evidence_entries=[])
    assert "20,000-trade fetch cap" in report.markdown
    assert "1,000-trade" not in report.markdown
    assert "PARTIAL" in report.markdown
    assert "lower bound" in report.markdown
