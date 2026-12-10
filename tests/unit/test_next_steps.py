"""Tests for the L3 next-steps serialisation (readability programme,
Phase 1).

``build_report`` serialises the already-built §9 list
(``src/tailproof/report.py`` — a deterministic mapping from the
report's own gaps to named next steps, each with its blocker where
one exists) into the report JSON as ``data["next_steps"]``. These
tests prove the serialisation is faithful; they are NOT historical
validation and they add no inference and no data.

Covered: the seeded JOB record yields exactly the seven §9 steps
its own gaps produce, in the Markdown's order; the JSON list is
identical to the Markdown §9 bullets for every build (so the two
can never disagree); a build with no open gaps serialises the
same single fallback line the Markdown renders; the verdict is
untouched; no step presents a finding the engine did not make —
in particular there is NO liquidity-lock step in §9 (lock status
is a §10 UNKNOWN fact, never a measured finding, and no §9 step
claims otherwise); records completed before the field existed
carry no ``next_steps`` key.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from tailproof.identity.lineage import (
    Confidence,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.market import MarketSummary
from tailproof.report import LiquidityObservation, build_report

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
CHECKS_RUN = "Checks run as described below; no risk conclusion is drawn."

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SEEDED_JOB_JSON = (
    _REPO_ROOT
    / "evidence"
    / "checks"
    / "20261203T082911Z_check-9Pq7aLAb.json"
)

# The seven §9 steps the seeded JOB record's own gaps produce, in
# the order build_report emits them: LaunchLab lineage unattested,
# 16 of 17 pools unmeasured, partial first-24h volume, OHLCV
# unavailable, identity capped at MEDIUM (no creation signature),
# largest-accounts lookup never ran, current liquidity never read.
# Each bullet is verbatim from the §9 builder — including the
# "Blocker: ..." tail where the builder states one.
EXPECTED_JOB_NEXT_STEPS = [
    "- Establish an attested migration link (slot + signature) for "
    "the LaunchLab lineage, or confirm none exists. Blocker: no "
    "attested-link source exists in the current check.",
    "- Measure the next measurable pool or extend the measurement "
    "scope: 16 pool(s) were identified but not measured in this check.",
    "- Complete the market window (checkpoint resume across checks) "
    "or compare with a recent window.",
    "- OHLCV was not available in this check; do not substitute "
    "another pool's candles.",
    "- Obtain a creation signature to lift the identity confidence "
    "cap (one per pool).",
    "- Retrieve the largest token accounts for this token. Blocker: "
    "the largest-accounts lookup did not run or failed in this check "
    "(see §7).",
    "- Read the measured pool's current vault balances to establish "
    "its current liquidity. Blocker: the current-liquidity read did "
    "not run, failed, or could not be priced in this check (see §4/§7).",
]

FALLBACK_STEP = "- No open investigations follow from this check's gaps."

FORBIDDEN_IN_NEXT_STEPS = (
    "risk_score", "risk score", "LOWER CONCERN", "HIGH RISK", "CAUTION",
    "safety score", "safe", "scam", "Signal A flag",
)


def _markdown_section_9(report) -> list[str]:
    """The §9 bullets exactly as rendered into the Markdown."""
    section = report.markdown.split(
        "## 9. Suggested next investigations"
    )[1].split("## 10.")[0]
    return [ln for ln in section.strip().splitlines() if ln.startswith("- ")]


def _seeded_job_report():
    """Rebuild the seeded JOB report from the stored record's own
    fields (no CoinGecko spend — local file only): all 17 pools as
    discovered, the one measured PumpSwap observation EXACT at
    $131,859.82, the partial first-24h window (999 trades, 10
    pages), MEDIUM identity. Every other input stays at its
    default (no creator/census/trace/pool-creation/originality
    lookup ran), exactly as the stored record shows."""
    seeded = json.loads(_SEEDED_JOB_JSON.read_text())
    pools = [
        DiscoveredPool(
            address=p["address"],
            name=p["name"],
            dex=p["dex"],
            base_token_address=p["base_token_address"],
            quote_token_address=p["quote_token_address"],
            pool_created_at=p["pool_created_at"],
            queried_mint=JOB_MINT,
        )
        for p in seeded["identity"]["pools"]
    ]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[
            PoolRecord(
                address=p.address,
                launchpad=p.dex or "unknown",
                creation_ts=p.pool_created_at,
            )
            for p in pools
            if p.is_base_side
        ],
    )
    assess_confidence(record)
    assert record.confidence is Confidence.MEDIUM
    resolution = TokenResolution(
        mint=JOB_MINT,
        name="DogWifJob",
        symbol="JOB",
        decimals=6,
        record=record,
        pools=pools,
        token_lookup_error=None,
        pools_error=None,
        pools_complete=True,
    )
    stored_market = seeded["market"][0]
    market = MarketSummary(
        pool=stored_market["pool"],
        token_mint=JOB_MINT,
        from_iso=stored_market["from_iso"],
        to_iso=stored_market["to_iso"],
        trade_count=stored_market["trade_count"],
        volume_usd=Decimal(stored_market["volume_usd"]),
        volume_complete=stored_market["volume_complete"],
        volume_data_quality=stored_market["volume_data_quality"],
        pages_fetched=stored_market["pages_fetched"],
        ohlcv_status=stored_market["ohlcv_status"],
        error=None,
    )
    stored_obs = seeded["liquidity_observations"][0]
    observation = LiquidityObservation(
        pool=stored_obs["pool"],
        token_mint=JOB_MINT,
        horizon_iso=stored_obs["horizon_iso"],
        boundary_tx_hash=stored_obs["boundary_tx_hash"],
        boundary_liquidity_usd=stored_obs["boundary_liquidity_usd"],
        classification=stored_obs["classification"],
        classification_version=stored_obs["classification_version"],
        limitation=stored_obs["limitation"],
        walk_complete=True,
        deposit_detection_verified=True,
        boundary_verified_onchain_last=True,
        error=None,
        evidence_refs=list(stored_obs["evidence_refs"]),
    )
    return build_report(
        resolution=resolution,
        market_summaries=[market],
        observations=[observation],
        evidence_entries=[],
    )


# -- Seeded JOB record ------------------------------------------------------

def test_seeded_job_record_yields_seven_next_steps_in_json():
    """The seeded JOB record's own gaps produce exactly these seven
    steps in the report JSON — no more, no fewer, in §9 order."""
    report = _seeded_job_report()
    assert report.data["next_steps"] == EXPECTED_JOB_NEXT_STEPS


def test_seeded_job_next_steps_leave_verdict_untouched():
    """Serialising the steps changes nothing about the verdict."""
    report = _seeded_job_report()
    assert report.verdict == CHECKS_RUN
    assert report.data["verdict"] == CHECKS_RUN


def test_next_steps_match_markdown_section_9():
    """The JSON list is identical to the Markdown §9 bullets — the
    two renderings of the same list can never disagree."""
    report = _seeded_job_report()
    assert _markdown_section_9(report) == report.data["next_steps"]


def test_next_steps_carry_no_forbidden_claim():
    """No step is a risk tier, a score, or a safe/scam claim — the
    steps name investigations to run, never findings."""
    report = _seeded_job_report()
    text = " ".join(report.data["next_steps"])
    for banned in FORBIDDEN_IN_NEXT_STEPS:
        assert banned not in text, f"forbidden {banned!r} in next steps"


def test_next_steps_never_present_liquidity_lock_as_measured():
    """Liquidity-lock status is NOT checked by any engine capability:
    no §9 step may present it as a measured finding. (The lock
    status is a §10 UNKNOWN fact — 'no liquidity-lock check runs
    in this check' — not a §9 step at all.)"""
    report = _seeded_job_report()
    for step in report.data["next_steps"]:
        assert "liquidity lock" not in step.lower()


def test_stored_seeded_record_predates_next_steps_key():
    """The stored seeded record was written before the field
    existed, so it carries no ``next_steps`` key — the frontend
    must treat absence as 'not served', never as an empty list
    of its own. (A fresh build of the same record carries it;
    see test_seeded_job_record_yields_seven_next_steps_in_json.)"""
    stored = json.loads(_SEEDED_JOB_JSON.read_text())
    assert "next_steps" not in stored


# -- No open gaps -------------------------------------------------------------

def test_no_open_gaps_serialises_the_markdown_fallback():
    """A build with no open gap carries the single fallback line —
    in the JSON and in the Markdown §9, identically."""
    record = TokenRecord(mint=JOB_MINT, pools=[])
    assess_confidence(record)
    record.confidence = Confidence.HIGH
    resolution = TokenResolution(
        mint=JOB_MINT,
        name="TestToken",
        symbol="TEST",
        decimals=6,
        record=record,
        pools=[],
        launchpad_note=(
            "LaunchLab lineage: not applicable — launched on Pump.fun."
        ),
        token_lookup_error=None,
        pools_error=None,
        pools_complete=True,
    )
    report = build_report(
        resolution=resolution,
        market_summaries=[],
        observations=[],
        evidence_entries=[],
        largest_accounts={
            "accounts_returned": 1,
            "total_share_of_supply_pct": 10.0,
            "accounts": [{"share_of_supply_pct": 10.0}],
        },
        holder_census={"status": "complete", "holder_count": 42},
        creator={"status": "complete"},
        transfer_trace={"status": "complete", "targets": []},
    )
    assert report.data["next_steps"] == [FALLBACK_STEP]
    assert _markdown_section_9(report) == [FALLBACK_STEP]
