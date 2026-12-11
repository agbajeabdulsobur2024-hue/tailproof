"""Tests for the L1 conclusion block (readability programme, Phase 1)
as extended by the R1 risk-conclusion model (founder D1, 10 Dec 2026).

The conclusion object (``tailproof.report.conclusion_from_report_data``,
stored in the report JSON by ``build_report``) is a conclusion-shaped
presentation of the existing non-conclusion — deterministic, derived
only from data the engine already computes. These tests prove the
builder is honest; they are NOT historical validation.

Covered: the seeded JOB record produces the founder-approved D0
content with the R1 fields added (assessment Inconclusive,
direction not_established, the M3-ordered unresolved list, the
coverage block); a complete record still says Inconclusive (no
directional evidence) with limited confidence (the material
UNKNOWN facts cap it — see the R1 methodology §4 M3); an
INSUFFICIENT EVIDENCE record leads with the verdict blocker at
limited confidence; build_report stores the object without
changing the verdict; no forbidden risk-tier / score / safe /
scam claim appears anywhere in the conclusion; a record predating
every field still yields a valid object instead of crashing.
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
from tailproof.report import (
    INSUFFICIENT_EVIDENCE,
    LiquidityObservation,
    build_report,
    conclusion_from_report_data,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
CHECKS_RUN = "Checks run as described below; no risk conclusion is drawn."
STANCE = "insufficient information to make a reliable assessment"

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SEEDED_JOB_JSON = (
    _REPO_ROOT
    / "evidence"
    / "checks"
    / "20261203T082911Z_check-9Pq7aLAb.json"
)

# The founder-approved D0 content for the seeded JOB record
# (readability direction §3, implementation direction §4A): assessment
# Inconclusive; what was established; what remains unknown — material
# gaps + incomplete coverage; why that matters; the practical stance;
# the main reasons, each linked to its evidence.
EXPECTED_JOB_CONCLUSION = {
    "assessment": "Inconclusive",
    # R1 (founder D1): one unified conclusion — direction subsumes
    # D4's lean, so there is no separate "lean" key. Seeded JOB
    # (§8.1): no countable evidence, direction not_established.
    "direction": "not_established",
    "summary": (
        "Assessment: Inconclusive. DogWifJob (JOB) was identified at "
        "MEDIUM confidence. 17 pools were discovered where this token "
        "trades; 1 was measured. One PumpSwap pool (HAUVBmNt…x4C8) held "
        "$131,859.82 in liquidity 24 hours after creation "
        "(2026-10-28T19:13:28Z), measured EXACT. In the first 24 hours, "
        "at least $53,796.66 changed hands across 999 trades — a partial "
        "count, so the true total is higher. Only 1 of the 17 pools "
        "discovered for this token was measured, so the liquidity figure "
        "covers one pool, not the token's total liquidity. The first-24h "
        "volume of $53,796.66 covers 999 trades over 10 pages and stopped "
        "at a page limit, so the true total is unknown and higher. "
        "Identity confidence is capped at MEDIUM because the pools have no "
        "creation signature of their own, so the token's identity is not "
        "fully attested. With those questions open, the available evidence "
        "cannot support a reliable overall assessment."
    ),
    "stance": STANCE,
    "confidence": {
        "level": "limited",
        "basis": (
            "Identity confidence is MEDIUM (moderate); 1 of 17 "
            "discovered pools measured (6%, limited); first-24h "
            "volume is a partial lower bound and 2 material fact(s) "
            "are unknown (limited). Confidence is capped at limited "
            "because the liquidity-lock status could change the "
            "assessment."
        ),
    },
    "severity": [],
    "reassuring": [],
    "found_nothing": [
        {
            "text": (
                "Nothing was found that would change the boundary "
                "balance before T."
            ),
            "scope": (
                "vault walk over (boundary, T] for the measured pool"
            ),
            "evidence_refs": [
                "liquidity_observations: walk complete, "
                "0 LP events, 0 unknown events"
            ],
        },
    ],
    "coverage": {
        "pools_measured": 1,
        "pools_discovered": 17,
        "volume_complete": False,
        "material_unknown_count": 2,
    },
    # R1 unresolved (§4 M5): M3 questions first, each carrying
    # "Answering this could change the assessment.", then the
    # remaining L1 not_established phrases in order.
    "unresolved": [
        "Liquidity lock status — no liquidity-lock check runs in "
        "this check, so whether the pool's LP tokens are locked or "
        "burned is unknown. Answering this could change the "
        "assessment.",
        "Deployer's total share of supply — no multi-wallet "
        "attribution source is wired into this check, so the "
        "deployer's total share is unknown. Answering this could "
        "change the assessment.",
        "liquidity in the other 16 discovered pools. Answering "
        "this could change the assessment.",
        "the true first-24h trading total. Answering this could "
        "change the assessment.",
        "full attestation of the token's identity. Answering this "
        "could change the assessment.",
        "who holds this token. Answering this could change the "
        "assessment.",
        "whether this is the original JOB or a copy",
        "whether the provider pool list is complete",
        "the token's transfer history",
        "current liquidity for the measured pool",
        "OHLCV candles for this pool",
    ],
    "meaning": {
        "established": [
            "DogWifJob (JOB) was identified at MEDIUM confidence.",
            "17 pools were discovered where this token trades; 1 was measured.",
            "One PumpSwap pool (HAUVBmNt…x4C8) held $131,859.82 in liquidity "
            "24 hours after creation (2026-10-28T19:13:28Z), measured EXACT.",
            "In the first 24 hours, at least $53,796.66 changed hands across "
            "999 trades — a partial count, so the true total is higher.",
        ],
        "not_established": [
            "liquidity in the other 16 discovered pools",
            "the true first-24h trading total",
            "full attestation of the token's identity",
            "whether this is the original JOB or a copy",
            "who holds this token",
            "whether the provider pool list is complete",
            "the token's transfer history",
            "current liquidity for the measured pool",
            "OHLCV candles for this pool",
        ],
        "why_caution": (
            "Only 1 of the 17 pools discovered for this token was measured, "
            "so the liquidity figure covers one pool, not the token's total "
            "liquidity. The first-24h volume of $53,796.66 covers 999 trades "
            "over 10 pages and stopped at a page limit, so the true total is "
            "unknown and higher. Identity confidence is capped at MEDIUM "
            "because the pools have no creation signature of their own, so the "
            "token's identity is not fully attested. With those questions "
            "open, the available evidence cannot support a reliable overall "
            "assessment."
        ),
    },
    "reasons": [
        {
            "title": "16 of 17 discovered pools unmeasured",
            "detail": (
                "Only 1 of the 17 pools discovered for this token was measured, "
                "so the liquidity figure covers one pool, not the token's total "
                "liquidity."
            ),
            "evidence_refs": [
                "identity.pools: 17 discovered",
                "liquidity_observations: 1 measured",
            ],
        },
        {
            "title": "First-24h volume is a partial lower bound",
            "detail": (
                "The first-24h volume of $53,796.66 covers 999 trades over 10 "
                "pages and stopped at a page limit, so the true total is unknown "
                "and higher."
            ),
            "evidence_refs": [
                "market: volume_complete=false, 999 trades, 10 pages fetched"
            ],
        },
        {
            "title": "Identity confidence capped at MEDIUM",
            "detail": (
                "Identity confidence is capped at MEDIUM because the pools have "
                "no creation signature of their own, so the token's identity is "
                "not fully attested."
            ),
            "evidence_refs": ["identity.confidence: MEDIUM"],
        },
    ],
    # R1 subsumes D4 (founder decision Q4): the direction above is
    # the one direction signal; there is no separate "lean" key.
    # The D4 lean computation itself is still tested directly in
    # tests/unit/test_conclusion_lean.py::EXPECTED_JOB_LEAN.
}

FORBIDDEN_IN_CONCLUSION = (
    "risk_score", "risk score", "LOWER CONCERN", "HIGH RISK", "CAUTION",
    "Signal A flag", "signal_a_flag", "safety score", "R > 50",
    "safe", "scam",
)


def _conclusion_values_text(conclusion: dict) -> str:
    """All string values in the conclusion, joined — keys excluded,
    so the field name ``why_caution`` itself never trips the scan."""
    values: list[str] = []

    def walk(node):
        if isinstance(node, str):
            values.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(conclusion)
    return " ".join(values)


def _check_no_forbidden(conclusion: dict, *, where: str) -> None:
    text = _conclusion_values_text(conclusion)
    for banned in FORBIDDEN_IN_CONCLUSION:
        assert banned not in text.lower(), f"{where}: forbidden {banned!r}"
        assert banned not in text, f"{where}: forbidden {banned!r}"


# -- Seeded JOB record ------------------------------------------------------

def test_seeded_job_record_produces_d0_conclusion():
    """The stored JOB report (no CoinGecko spend — local file only)
    yields exactly the founder-approved D0 content."""
    report = json.loads(_SEEDED_JOB_JSON.read_text())
    assert conclusion_from_report_data(report) == EXPECTED_JOB_CONCLUSION


def test_seeded_job_conclusion_has_no_forbidden_claim():
    report = json.loads(_SEEDED_JOB_JSON.read_text())
    _check_no_forbidden(
        conclusion_from_report_data(report), where="seeded JOB conclusion"
    )


# -- Complete record ----------------------------------------------------------

def _complete_record() -> dict:
    """A synthetic record with nothing unknown: HIGH identity, both
    discovered pools measured EXACT, complete volume, completed
    census/scan/trace, current liquidity read, OHLCV available."""
    pools = [
        {
            "address": "PoolAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            "name": "TEST / SOL",
            "dex": "pumpswap",
            "program": "pumpswap",
            "pool_created_at": "2026-10-27T19:13:28Z",
            "measurable_candidate": True,
            "not_measured_reason": None,
        },
        {
            "address": "PoolBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
            "name": "TEST / SOL",
            "dex": "raydium",
            "program": "raydium",
            "pool_created_at": "2026-10-27T19:13:28Z",
            "measurable_candidate": True,
            "not_measured_reason": None,
        },
    ]
    return {
        "mint": JOB_MINT,
        "verdict": CHECKS_RUN,
        "verdict_reason": (
            "Every liquidity measurement in this check classified EXACT "
            "under the current rules, and the identity is resolved."
        ),
        "identity": {
            "mint": JOB_MINT,
            "name": "TestToken",
            "symbol": "TEST",
            "confidence": "HIGH",
            "pools": pools,
        },
        "market": [
            {
                "pool": pools[0]["address"],
                "from_iso": "2026-10-27T19:13",
                "to_iso": "2026-10-28T19:13",
                "trade_count": 10,
                "volume_usd": "1000.00",
                "volume_complete": True,
                "pages_fetched": 1,
                "ohlcv_status": "OHLCV available",
            },
            {
                "pool": pools[1]["address"],
                "from_iso": "2026-10-27T19:13",
                "to_iso": "2026-10-28T19:13",
                "trade_count": 5,
                "volume_usd": "500.00",
                "volume_complete": True,
                "pages_fetched": 1,
                "ohlcv_status": "OHLCV available",
            },
        ],
        "liquidity_observations": [
            {
                "pool": pools[0]["address"],
                "horizon_iso": "2026-10-28T19:13:28Z",
                "boundary_liquidity_usd": "10000.00",
                "classification": "EXACT",
                "error": None,
                "evidence_refs": [],
                "current_liquidity": {"liquidity_usd": "9000.00"},
            },
            {
                "pool": pools[1]["address"],
                "horizon_iso": "2026-10-28T19:13:28Z",
                "boundary_liquidity_usd": "20000.00",
                "classification": "EXACT",
                "error": None,
                "evidence_refs": [],
                "current_liquidity": {"liquidity_usd": "19000.00"},
            },
        ],
        "holder_census": {"status": "complete", "holder_count": 42},
        "owner_scan": {"status": "complete", "pools": []},
        "transfer_trace": {
            "status": "complete",
            "targets": [{"window_complete": True}],
        },
        "degraded_mode": False,
        "errors": [],
    }


def test_complete_record_is_still_inconclusive_with_moderate_confidence():
    """Even with nothing unknown, the assessment stays Inconclusive:
    no directional evidence exists in this record. Confidence is
    limited under R1 (HIGH identity and full coverage, but the two
    material UNKNOWN facts — liquidity lock, deployer share —
    cap it via §4 M3), never substantial on a record that leaves
    material questions open."""
    conclusion = conclusion_from_report_data(_complete_record())
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert conclusion["stance"] == STANCE
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["confidence"]["basis"] == (
        "Identity confidence is HIGH (substantial); 2 of 2 "
        "discovered pools measured (100%, substantial); first-24h "
        "volume is complete but 2 material fact(s) are unknown "
        "(moderate). Confidence is capped at limited because the "
        "liquidity-lock status could change the assessment."
    )
    assert conclusion["reasons"] == []
    assert conclusion["severity"] == []
    assert conclusion["reassuring"] == []
    assert conclusion["meaning"]["not_established"] == []
    assert conclusion["meaning"]["established"] == [
        "TestToken (TEST) was identified at HIGH confidence.",
        "2 pools were discovered where this token trades; 2 were measured.",
        "One PumpSwap pool (PoolAAAA…AAAA) held $10,000.00 in liquidity "
        "24 hours after creation (2026-10-28T19:13:28Z), measured EXACT.",
        "In the first 24 hours, $1,000.00 changed hands across 10 trades, "
        "and the count is complete.",
    ]
    assert "The checks that ran establish what they measured" in (
        conclusion["meaning"]["why_caution"]
    )
    _check_no_forbidden(conclusion, where="complete-record conclusion")


# -- INSUFFICIENT EVIDENCE ----------------------------------------------------

def test_insufficient_evidence_record_leads_with_verdict_blocker():
    """Unresolved identity: the verdict blocker is the first reason,
    confidence is low, and the summary is the verdict reason."""
    record = {
        "mint": JOB_MINT,
        "verdict": INSUFFICIENT_EVIDENCE,
        "verdict_reason": (
            "Token identity is UNRESOLVED: the mint could not be "
            "resolved to a single token with attested pools. No "
            "verdict beyond insufficient evidence is possible."
        ),
        "identity": {
            "mint": JOB_MINT,
            "name": None,
            "symbol": None,
            "confidence": "UNRESOLVED",
            "pools": [],
        },
        "market": [],
        "liquidity_observations": [],
        "degraded_mode": False,
        "errors": [],
    }
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["stance"] == STANCE
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["confidence"]["basis"] == (
        "Identity confidence is UNRESOLVED (limited); no pools were "
        "discovered (limited); no trading window was measured and 2 "
        "material fact(s) are unknown (limited). Confidence is "
        "capped at limited because the liquidity-lock status could "
        "change the assessment."
    )
    assert conclusion["reasons"][0]["title"] == "Insufficient evidence"
    assert conclusion["reasons"][0]["detail"] == record["verdict_reason"]
    assert conclusion["reasons"][0]["evidence_refs"] == [
        "verdict: INSUFFICIENT EVIDENCE"
    ]
    assert conclusion["meaning"]["established"] == []
    assert conclusion["summary"].startswith(
        "Assessment: Inconclusive. Token identity is UNRESOLVED:"
    )
    _check_no_forbidden(conclusion, where="insufficient-evidence conclusion")


def test_record_predating_every_field_still_yields_valid_conclusion():
    """An empty dict (a record with no usable fields at all) degrades
    to Inconclusive / limited confidence instead of crashing."""
    conclusion = conclusion_from_report_data({})
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["stance"] == STANCE
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["reasons"][0]["title"] == "Insufficient evidence"
    assert conclusion["meaning"]["established"] == []
    _check_no_forbidden(conclusion, where="empty-record conclusion")


# -- build_report integration ---------------------------------------------------

def _pool(address=JOB_POOL, *, dex="pumpswap"):
    return DiscoveredPool(
        address=address, name="JOB / SOL", dex=dex,
        base_token_address=JOB_MINT, quote_token_address=WSOL,
        pool_created_at="2026-10-27T19:13:28Z", queried_mint=JOB_MINT,
    )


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
        mint=JOB_MINT, name="DogWifJob", symbol="JOB", decimals=6,
        record=record, pools=pools,
        token_lookup_error=None, pools_error=None,
        pools_complete=True)


def test_build_report_stores_conclusion_without_changing_verdict():
    """The verdict is untouched; the conclusion lands in the report
    JSON and agrees with the stored-dict builder on the same data."""
    resolution = _resolution()
    market = MarketSummary(
        pool=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13",
        trade_count=3, volume_usd=Decimal("1234.50"),
        volume_complete=True, volume_data_quality="ok",
        pages_fetched=1, current_price_usd="0.001",
        current_fdv_usd="100000", current_reserve_in_usd="50000",
        current_as_of="CURRENT (pool state at check time, not history)",
        error=None)
    observation = LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification="EXACT",
        classification_reasons=[],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=True, deposit_detection_verified=True,
        boundary_verified_onchain_last=True,
        lp_event_count=0, unknown_event_count=0,
        error=None,
        evidence_refs=["sigboundary", JOB_POOL])
    report = build_report(
        resolution=resolution, market_summaries=[market],
        observations=[observation], evidence_entries=[],
    )
    # The verdict is exactly what _verdict returns — unchanged.
    assert report.verdict == CHECKS_RUN
    assert report.data["verdict"] == CHECKS_RUN
    conclusion = report.data["conclusion"]
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert "lean" not in conclusion
    assert conclusion["stance"] == STANCE
    assert conclusion["confidence"]["level"] == "limited"
    assert [r["title"] for r in conclusion["reasons"]] == [
        "Identity confidence capped at MEDIUM",
        "Who holds this token is unknown",
        "Pool-list completeness unknown",
    ]
    assert conclusion["meaning"]["established"] == [
        "DogWifJob (JOB) was identified at MEDIUM confidence.",
        "1 pool was discovered where this token trades; 1 was measured.",
        "One PumpSwap pool (HAUVBmNt…x4C8) held $131,333.00 in liquidity "
        "24 hours after creation (2026-10-28T19:13:28Z), measured EXACT.",
        "In the first 24 hours, $1,234.50 changed hands across 3 trades, "
        "and the count is complete.",
    ]
    # One implementation: the stored-dict builder agrees exactly.
    assert conclusion_from_report_data(report.data) == conclusion
    _check_no_forbidden(conclusion, where="build_report conclusion")
