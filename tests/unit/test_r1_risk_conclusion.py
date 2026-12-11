"""V1 tests for the R1 evidence-governed risk-conclusion model
(founder D1, 10 Dec 2026 — APPROVED WITH AMENDMENTS; methodology
~/workspace/tailproof-four-tracks/readability-audit-2026-12-10/
R1-METHODOLOGY-PROPOSAL.md, amended).

Coverage required by §10 V1: every row of §7 (rows 1–7), every
severity rule in §2, every coverage rule in §3, every rule in
§4–§6, and the stance table, each with at least one test — plus
the two live JOB records as golden fixtures (seeded must yield
Inconclusive / not_established / limited; fresh must yield
Inconclusive / limited, with the D4 lean away_from_identified_risk
tested SEPARATELY from the R1 extended direction
not_established, so their deliberate difference is checkable).

Fixtures are synthetic records built from real field shapes
(never invented field names). Synthetic tests prove the code
runs; they are NOT historical validation, and they do not
establish real-world validity for any assessment (§10, §8.3).

Two consequences of the rules as written are pinned here
rather than worked around:
- The engine always emits liquidity_lock and deployer_share as
  UNKNOWN (§4 M2), so row 6 cannot fire on a genuine record
  from today's engine. Row 6 is exercised on a synthetic
  FUTURE-ENGINE record whose lock/share facts are established
  (helper _with_future_engine); that fixture is labelled as
  such wherever it is used.
- R1 confidence levels are "limited" | "moderate" |
  "substantial" (L1's "low" is gone); a genuine record is capped
  at limited by the M3 questions its material unknowns raise.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from tailproof.report import (
    _collect_conclusion_gaps,
    _conclusion_lean,
    _conclusion_market,
    _conclusion_usable_measurements,
    build_report,
    conclusion_from_report_data,
)
from tests.unit.test_conclusion import (
    CHECKS_RUN,
    JOB_MINT,
    JOB_POOL,
    _complete_record,
    _pool,
    _resolution,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SEEDED_JOB_JSON = (
    _REPO_ROOT
    / "evidence"
    / "checks"
    / "20261203T082911Z_check-9Pq7aLAb.json"
)
_FRESH_JOB_JSON = (
    _REPO_ROOT
    / "tests"
    / "unit"
    / "fixtures"
    / "fresh-job-aedc5622-report.json"
)
_CASH_JSON = (
    _REPO_ROOT
    / "evidence"
    / "r1-validation"
    / "01-CASH-dc5def94cebb49a496de2f35ca868f8d.json"
)

SUPPLY = 1_000_000_000_000  # raw units, 6 decimals

FORBIDDEN_IN_R1 = (
    "risk_score",
    "risk score",
    "LOWER CONCERN",
    "HIGH RISK",
    "Signal A flag",
    "signal_a_flag",
    "safety score",
    "R > 50",
    "scam",
)


def _conclusion_text(conclusion: dict) -> str:
    """All string values in the conclusion, joined."""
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
    text = _conclusion_text(conclusion)
    for banned in FORBIDDEN_IN_R1:
        assert banned not in text.lower(), f"{where}: forbidden {banned!r}"
        assert banned not in text, f"{where}: forbidden {banned!r}"
    # "safe" as a word (the top-assessment stance legitimately
    # says "This is not a safety claim" — that is the required
    # wording, not a safety claim).
    assert not re.search(r"\bsafe\b", text, re.IGNORECASE), (
        f"{where}: forbidden bare 'safe'"
    )


def _fact(fact_id: str, classification: str) -> dict:
    return {
        "id": fact_id,
        "subject": fact_id,
        "classification": classification,
        "value": "test value",
        "address": None,
        "evidence": "test evidence",
        "observed_at_utc": "2026-12-10T00:00:00Z",
        "means": "test means",
        "does_not_establish": "test limit",
    }


def _set_fact(record: dict, fact_id: str, classification: str) -> None:
    """Upsert one §10 fact classification on a fixture record."""
    facts = record.setdefault("risk_facts", [])
    for fact in facts:
        if fact.get("id") == fact_id:
            fact["classification"] = classification
            return
    facts.append(_fact(fact_id, classification))


def _base_record() -> dict:
    """HIGH identity, 2/2 pools measured, complete volume — the
    engine-today shape: liquidity_lock and deployer_share are
    UNKNOWN (no lock check runs; no multi-wallet attribution
    source exists), so the M3 cap holds confidence at limited
    unless a test establishes those facts (future engine)."""
    record = _complete_record()
    record["risk_facts"] = [
        _fact("liquidity_lock", "UNKNOWN"),
        _fact("deployer_share", "UNKNOWN"),
    ]
    return record


def _with_future_engine(record: dict) -> dict:
    """FUTURE-ENGINE shape only: the lock/share facts are
    established (a record from an engine where R4 measures
    them). Today's engine never produces this; it exists so the
    row-6 gate logic itself is testable. Labelled wherever used."""
    _set_fact(record, "liquidity_lock", "OBSERVED")
    _set_fact(record, "deployer_share", "OBSERVED")
    return record


def _with_mint(
    record: dict,
    *,
    mint_authority=None,
    freeze_authority=None,
    error=None,
) -> dict:
    mint: dict = {
        "mint_authority": mint_authority,
        "freeze_authority": freeze_authority,
        "supply": SUPPLY,
        "decimals": 6,
    }
    if error is not None:
        mint["error"] = error
    record["solana_mint"] = mint
    if error is None:
        _set_fact(record, "mint_authority", "VERIFIED")
        _set_fact(record, "freeze_authority", "VERIFIED")
    else:
        _set_fact(record, "mint_authority", "UNKNOWN")
        _set_fact(record, "freeze_authority", "UNKNOWN")
    return record


def _extensions_record(
    *,
    status="complete",
    delegate=False,
    hook=False,
    fee_bps=None,
    frozen=False,
    initialized=False,
) -> dict:
    return {
        "status": status,
        "program": "token-2022",
        "mint": JOB_MINT,
        "audited": {
            "permanent_delegate": {"present": delegate},
            "transfer_hook": {"present": hook},
            "transfer_fee_config": {
                "present": fee_bps is not None,
                "details": (
                    {"newer_transfer_fee": {
                        "transfer_fee_basis_points": fee_bps,
                    }}
                    if fee_bps is not None
                    else None
                ),
            },
            "default_account_state": {
                "present": frozen or initialized,
                "details": (
                    {"state": "frozen"}
                    if frozen
                    else {"state": "initialized"}
                    if initialized
                    else None
                ),
            },
        },
        "extensions": [],
    }


def _with_extensions(record: dict, extensions: dict) -> dict:
    underused = record.setdefault("underused_evidence", {})
    underused["token_extensions"] = extensions
    if extensions.get("status") == "complete":
        _set_fact(record, "token_extensions", "VERIFIED")
    else:
        _set_fact(record, "token_extensions", "UNKNOWN")
    return record


def _with_creator(record: dict, pct: float) -> dict:
    record["creator"] = {
        "status": "complete",
        "creator": "Creator11111111111111111111111111111111",
        "holding": {
            "source": "largest_accounts",
            "balance_raw": int(SUPPLY * pct / 100),
            "token_account": "CreatorAcct11111111111111111111111111",
        },
    }
    # The census carries the on-chain supply figure the builder
    # uses when no mint lookup ran (see _r1_concentration_findings).
    census = record.setdefault("holder_census", {})
    census["supply_raw"] = SUPPLY
    _set_fact(record, "creator_holding", "OBSERVED")
    return record


def _with_top10(record: dict, pct: float) -> dict:
    # Provable vault-excluded figure (D1, 11 Dec 2026): a
    # vault-inclusive top_10_share_pct alone is as-recorded
    # Noting and cannot test the 25% threshold.
    record["holder_census"] = {
        "status": "complete",
        "holder_count": 100,
        "top_10_share_pct": pct,
        "top_10_non_vault_share_pct": pct,
        "pool_vault_share_pct": 0.0,
    }
    _set_fact(record, "largest_accounts", "OBSERVED")
    return record


def _with_largest_nonvault(
    record: dict, nonvault_pct: float, vault_pct: float = 50.0
) -> dict:
    record["largest_accounts"] = {
        "accounts_returned": 2,
        "total_share_of_supply_pct": vault_pct + nonvault_pct,
        "accounts": [
            {
                "address": "Vault11111111111111111111111111111111",
                "amount_raw": 1,
                "share_of_supply_pct": vault_pct,
                "is_pool_vault": True,
            },
            {
                "address": "Holder1111111111111111111111111111111",
                "amount_raw": 1,
                "share_of_supply_pct": nonvault_pct,
                "is_pool_vault": False,
            },
        ],
    }
    _set_fact(record, "largest_accounts", "OBSERVED")
    return record


def _with_flow(record: dict, outflows: list[str]) -> dict:
    underused = record.setdefault("underused_evidence", {})
    underused["top_trader_flow"] = {
        "status": "complete",
        "trader_count": 10,
        "outflow_only": [
            {
                "address": f"Trader{i}11111111111111111111111111111",
                "sell_usd": value,
                "sell_count": 1,
            }
            for i, value in enumerate(outflows)
        ],
        "both_direction_count": 10 - len(outflows),
    }
    _set_fact(record, "top_trader_flow", "OBSERVED")
    return record


def _with_disagreement(
    record: dict, pair_id: str, subject: str, outcome: str = "disagree"
) -> dict:
    record["disagreements"] = [{
        "pair_id": pair_id,
        "subject": subject,
        "outcome": outcome,
        "classification": "UNKNOWN",
        "sources": [],
        "note": "test disagreement",
    }]
    return record


def _d4_lean(record: dict) -> dict:
    """The D4 lean as the D4 code itself computes it (commit
    c3edb8f): call _conclusion_lean directly, never via the
    served conclusion (R1 serves no lean key)."""
    usable, discovered, measured = _conclusion_usable_measurements(record)
    market = _conclusion_market(record, usable)
    gaps = _collect_conclusion_gaps(
        record,
        usable=usable,
        discovered=discovered,
        measured=measured,
        market=market,
    )
    return _conclusion_lean(
        record,
        gaps=gaps,
        discovered=discovered,
        measured=measured,
        market=market,
    )


def _severity(conclusion: dict) -> list[dict]:
    return conclusion["severity"]


def _findings_by_class(conclusion: dict, severity_class: str) -> list[dict]:
    return [
        f for f in conclusion["severity"]
        if f["severity_class"] == severity_class
    ]


# -- Golden fixtures: the two live JOB records -------------------------

def test_seeded_job_record_is_inconclusive_not_established_limited():
    """Seeded JOB (§8.1): no countable evidence — solana_mint,
    risk_facts and underused_evidence are ABSENT from the record,
    so M = 0, S = 0, R = 0; row 7 Inconclusive, direction
    not_established, confidence limited. The summary is the L1
    summary unchanged (no direction/disagreement sentence to
    carry); the unresolved list is M3-first with the M3 sentence."""
    report = json.loads(_SEEDED_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["stance"] == (
        "insufficient information to make a reliable assessment"
    )
    assert conclusion["severity"] == []
    assert conclusion["reassuring"] == []
    assert conclusion["coverage"] == {
        "pools_measured": 1,
        "pools_discovered": 17,
        "volume_complete": False,
        "material_unknown_count": 2,
    }
    assert conclusion["unresolved"][0].startswith(
        "Liquidity lock status"
    )
    assert conclusion["unresolved"][0].endswith(
        "Answering this could change the assessment."
    )
    assert conclusion["unresolved"][2] == (
        "liquidity in the other 16 discovered pools. Answering "
        "this could change the assessment."
    )
    assert "lean" not in conclusion
    assert conclusion["summary"].startswith(
        "Assessment: Inconclusive. DogWifJob (JOB) was identified at "
        "MEDIUM confidence."
    )
    _check_no_forbidden(conclusion, where="seeded JOB R1")


def test_fresh_job_record_is_inconclusive_row5_not_established():
    """Fresh JOB (§8.2): the Significant outflow-only flow finding
    (2 traders, $24,050.10) beside three reassuring findings
    (mint disabled, freeze disabled, complete extensions audit)
    is row 5 (X2) — Inconclusive, NOT Caution advised — and the
    R1 direction is not_established (genuinely mixed). The
    outflow finding is shown with its limitation, not hidden
    because the assessment stays Inconclusive."""
    report = json.loads(_FRESH_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["stance"] == (
        "insufficient information to make a reliable assessment"
    )
    significant = _findings_by_class(conclusion, "Significant")
    assert len(significant) == 1
    assert significant[0]["finding"] == (
        "Outflow-only flow among top traders (2 of 10 traders, "
        "$24,050.10 combined outflow; the source states no time "
        "window for these totals)"
    )
    # X2: the no-time-window limitation surfaces in the summary.
    assert "no time window" in conclusion["summary"]
    assert len(conclusion["reassuring"]) == 3
    assert conclusion["coverage"] == {
        "pools_measured": 1,
        "pools_discovered": 27,
        "volume_complete": True,
        "material_unknown_count": 2,
    }
    assert len(conclusion["found_nothing"]) == 3
    # The X2 explanation names the flow finding, the reassuring
    # authorities, the coverage and the lock unknown.
    summary = conclusion["summary"]
    assert "The evidence points in different directions" in summary
    assert "outflow-only flow, with combined outflow of $24,050.10" in summary
    assert "The mint authority is disabled (none)" in summary
    assert "only 1 of 27 pools was measured" in summary
    assert "the liquidity-lock status is unknown" in summary
    assert "reassuring evidence does not erase" in summary or (
        "neither side supports a reliable overall assessment" in summary
    )
    assert "lean" not in conclusion
    _check_no_forbidden(conclusion, where="fresh JOB R1")


def test_d4_lean_on_seeded_job_matches_hand_computation():
    """D4 code on the seeded record (called directly): direction
    not_established, matching the §8.1 hand computation exactly
    — and the R1 direction agrees with it on this record."""
    report = json.loads(_SEEDED_JOB_JSON.read_text())
    lean = _d4_lean(report)
    assert lean["direction"] == "not_established"
    assert lean["statement"] == "The direction cannot yet be established."
    assert lean["reasoning"][0]["text"] == (
        "No verified finding indicates suspicious activity; "
        "the uncertainty comes from the unmeasured pools and "
        "the partial volume."
    )
    assert conclusion_from_report_data(report)["direction"] == (
        lean["direction"]
    )


def test_d4_lean_on_fresh_job_differs_from_r1_direction_deliberately():
    """D4 code on the fresh record (called directly): direction
    away_from_identified_risk, matching the §8.2 hand computation
    (D4 reads control/authority evidence only). The R1 extended
    direction is not_established: the Significant flow finding
    is risk-side evidence D4 did not count, so the evidence is
    genuinely mixed. The two derivations are tested separately
    so the difference is checkable, not hidden."""
    report = json.loads(_FRESH_JOB_JSON.read_text())
    lean = _d4_lean(report)
    assert lean["direction"] == "away_from_identified_risk"
    assert lean["statement"] == (
        "The evidence leans away from the identified risk."
    )
    assert conclusion_from_report_data(report)["direction"] == (
        "not_established"
    )


# -- §7 decision table, rows 1–7 ----------------------------------------

def test_row1_two_independent_material_findings_is_high_risk():
    """Mint + freeze authorities present: two independent Class A
    mechanisms -> High risk (row 1). Stance is the avoidance
    stance, qualified at limited confidence (M3 cap)."""
    record = _with_mint(
        _base_record(),
        mint_authority="Auth11111111111111111111111111111111",
        freeze_authority="Auth22222222222222222222222222222222",
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "High risk"
    assert conclusion["direction"] == "towards_risk"
    assert len(_findings_by_class(conclusion, "Material")) == 2
    assert conclusion["stance"].startswith(
        "Avoid this token. The verified findings support avoiding it."
    )
    assert "not a final verdict" in conclusion["stance"]
    assert conclusion["confidence"]["level"] == "limited"
    _check_no_forbidden(conclusion, where="row 1")


def test_row1_second_mechanism_may_be_an_extension():
    """Permanent delegate + transfer hook: two independent Class A
    mechanisms (two extensions) -> High risk. The mint lookup
    failed in this fixture, so no authority finding exists either
    way and no reassuring finding exists either."""
    record = _with_mint(_base_record(), error="getAccountInfo failed")
    _with_extensions(
        record, _extensions_record(delegate=True, hook=True)
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "High risk"
    assert conclusion["direction"] == "towards_risk"
    assert len(_findings_by_class(conclusion, "Material")) == 2


def test_row1_single_material_finding_never_gives_high_risk():
    """O1: one Material finding, even with the other authority
    verified disabled (corroboration of the same record), cannot
    produce High risk — corroboration strengthens confidence the
    finding is real; it does not create a second mechanism.
    Mint present + freeze disabled -> Caution advised (row 3),
    direction not_established (mixed)."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert conclusion["direction"] == "not_established"
    assert len(_findings_by_class(conclusion, "Material")) == 1


def test_row2_material_plus_significant_concentration_is_elevated():
    """Mint authority present + creator holding 6% (Significant
    Class B concentration) -> Elevated risk (row 2). The freeze
    authority disabled is reassuring, so the direction is
    not_established even though the assessment is Elevated —
    assessment and direction remain distinct."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    _with_creator(record, 6.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Elevated risk"
    assert conclusion["direction"] == "not_established"
    assert conclusion["stance"].startswith(
        "Exercise strong caution. Do not treat this as a routine token."
    )


def test_row2_flow_finding_does_not_corroborate():
    """F3: a Class C flow finding does not corroborate a control
    finding for row 2 — flow concerns market activity, a
    different mechanism. Mint present + Significant outflow-only
    flow -> Caution advised (row 3), not Elevated."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    _with_flow(record, ["6000.00", "6000.00"])
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert conclusion["direction"] == "not_established"


def test_row3_single_material_finding_alone_is_caution():
    """A single Material finding with no reassuring evidence:
    transfer fee present on a complete audit, mint lookup failed
    (so no authority finding either way) -> Caution advised
    (row 3), direction towards_risk."""
    record = _with_mint(_base_record(), error="getAccountInfo failed")
    _with_extensions(record, _extensions_record(fee_bps=500))
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert conclusion["direction"] == "towards_risk"
    assert conclusion["stance"].startswith(
        "Exercise caution. A transfer fee is configured"
    )


def test_row4_significant_concentration_alone_is_caution():
    """Creator holding 6% with no Material finding and no
    reassuring finding -> Caution advised (row 4), direction
    towards_risk (row-4 direction rule: assessment and direction
    agree)."""
    record = _with_creator(_base_record(), 6.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert conclusion["direction"] == "towards_risk"
    assert conclusion["stance"].startswith("Exercise caution.")
    assert "creator holds 6.00%" in conclusion["stance"].lower() or (
        "The creator holds 6.00%" in conclusion["stance"]
    )


def test_row4_significant_flow_alone_is_caution():
    """Significant outflow-only flow alone (R = 0) -> Caution
    advised (row 4), direction towards_risk."""
    record = _with_flow(_base_record(), ["13858.43", "10191.67"])
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert conclusion["direction"] == "towards_risk"


def test_row4_incomplete_check_does_not_fire():
    """Row 4 requires a complete check: a top-10 share carried
    by an INCOMPLETE census is not a finding at all, so the
    assessment stays Inconclusive (row 7)."""
    record = _base_record()
    record["holder_census"] = {
        "status": "incomplete",
        "holder_count": None,
        "top_10_share_pct": 40.0,
    }
    _set_fact(record, "largest_accounts", "OBSERVED")
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["severity"] == []


def test_row5_mixed_significant_plus_reassuring_is_inconclusive():
    """X2: Significant creator holding beside a verified disabled
    freeze authority -> Inconclusive (row 5), direction
    not_established, with the explicit explanation that
    reassuring evidence does not erase the risk finding."""
    record = _with_mint(_base_record())
    _with_creator(record, 6.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert "points in different directions" in conclusion["summary"]
    assert len(_findings_by_class(conclusion, "Significant")) == 1


def test_row6_top_assessment_on_future_engine_record():
    """Row 6 on a FUTURE-ENGINE record (lock/share established,
    creator complete, HIGH identity, 2/2 pools measured, complete
    volume, authorities disabled, complete audit): No major risks
    identified within the checks completed, direction
    away_from_identified_risk, confidence substantial. This
    fixture is synthetic by necessity — today's engine always
    emits lock/share UNKNOWN, so no genuine record can reach
    row 6 yet (§10: row 6 remains unvalidated on genuine
    investigations)."""
    record = _with_future_engine(_base_record())
    _with_mint(record)
    _with_extensions(record, _extensions_record())
    _with_creator(record, 1.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == (
        "No major risks identified within the checks completed"
    )
    assert conclusion["direction"] == "away_from_identified_risk"
    assert conclusion["confidence"]["level"] == "substantial"
    assert conclusion["stance"].startswith(
        "No major risks were identified within the checks completed. "
        "This is not a safety claim:"
    )
    _check_no_forbidden(conclusion, where="row 6")


def test_row6_refused_at_limited_confidence():
    """The builder refuses the top assessment at limited
    confidence: the row-6 gates pass except the creator holding
    is unknown (an M3 question, so confidence is capped at
    limited) -> the assessment falls back to Inconclusive."""
    record = _with_future_engine(_base_record())
    _with_mint(record)
    _with_extensions(record, _extensions_record())
    # Creator deliberately left unknown.
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["confidence"]["level"] == "limited"
    assert "not emitted at limited confidence" in (
        conclusion["confidence"]["basis"]
    )


def test_row6_material_unknown_blocks_top_assessment():
    """C3/M2: with the engine-today facts (lock/share UNKNOWN)
    the top assessment is unreachable even when every other gate
    passes -> Inconclusive (row 7)."""
    record = _base_record()
    _with_mint(record)
    _with_extensions(record, _extensions_record())
    _with_creator(record, 1.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["coverage"]["material_unknown_count"] == 2


def test_row7_otherwise_is_inconclusive():
    """A complete record with no directional finding at all:
    Inconclusive (row 7), direction not_established. Completeness
    is not reassurance, and absence of a lookup is not a
    finding."""
    conclusion = conclusion_from_report_data(_complete_record())
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert conclusion["severity"] == []
    assert conclusion["reassuring"] == []


def test_empty_record_is_inconclusive_limited():
    """A record with no usable fields at all degrades to
    Inconclusive / not_established / limited instead of
    crashing."""
    conclusion = conclusion_from_report_data({})
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["severity"] == []


# -- §2 severity rules -------------------------------------------------

def test_each_class_a_finding_is_material():
    """A1–A6 are each Material when they count under §1."""
    cases = [
        (
            "mint",
            lambda r: _with_mint(
                r, mint_authority="Auth11111111111111111111111111111111"
            ),
            "Mint authority present",
        ),
        (
            "freeze",
            lambda r: _with_mint(
                r, freeze_authority="Auth22222222222222222222222222222222"
            ),
            "Freeze authority present",
        ),
        (
            "delegate",
            lambda r: _with_extensions(
                r, _extensions_record(delegate=True)
            ),
            "Permanent delegate present",
        ),
        (
            "hook",
            lambda r: _with_extensions(r, _extensions_record(hook=True)),
            "Transfer hook present",
        ),
        (
            "fee",
            lambda r: _with_extensions(
                r, _extensions_record(fee_bps=250)
            ),
            "Transfer fee present (250 basis points)",
        ),
        (
            "frozen-state",
            lambda r: _with_extensions(
                r, _extensions_record(frozen=True)
            ),
            "Default account state frozen",
        ),
    ]
    for _name, setup, label in cases:
        record = _base_record()
        setup(record)
        conclusion = conclusion_from_report_data(record)
        material = _findings_by_class(conclusion, "Material")
        assert [f["finding"] for f in material] == [label], _name
        assert conclusion["assessment"] == "Caution advised", _name


def test_concentration_thresholds_creator():
    """Creator holding: below 5% Noting, at 5% Significant.
    Concentration is capped at Significant — never Material,
    at any magnitude."""
    below = conclusion_from_report_data(_with_creator(_base_record(), 4.99))
    assert _findings_by_class(below, "Noting")[0]["finding"] == (
        "Creator holding 4.99% of supply (single wallet)"
    )
    assert below["assessment"] == "Inconclusive"
    at = conclusion_from_report_data(_with_creator(_base_record(), 5.0))
    assert _findings_by_class(at, "Significant")[0]["finding"] == (
        "Creator holding 5.00% of supply (single wallet)"
    )
    assert at["assessment"] == "Caution advised"
    huge = conclusion_from_report_data(_with_creator(_base_record(), 60.0))
    assert _findings_by_class(huge, "Material") == []
    assert huge["assessment"] == "Caution advised"


def test_concentration_thresholds_top10_and_largest():
    """Top-10 combined: below 25% Noting, at 25% Significant.
    Largest non-vault account: below 5% Noting, at 5%
    Significant. The pool vault (50% here) is labelled, not
    removed — it never becomes the largest-non-vault finding."""
    below = conclusion_from_report_data(_with_top10(_base_record(), 24.99))
    assert below["severity"][0]["severity_class"] == "Noting"
    at = conclusion_from_report_data(_with_top10(_base_record(), 25.0))
    assert at["severity"][0]["severity_class"] == "Significant"
    assert at["assessment"] == "Caution advised"
    below_l = conclusion_from_report_data(
        _with_largest_nonvault(_base_record(), 4.99)
    )
    assert below_l["severity"][0]["severity_class"] == "Noting"
    assert below_l["severity"][0]["finding"] == (
        "Largest non-vault account holds 4.99% of supply"
    )
    at_l = conclusion_from_report_data(
        _with_largest_nonvault(_base_record(), 5.0)
    )
    assert at_l["severity"][0]["severity_class"] == "Significant"


def test_dev_holding_threshold():
    """Developer holding at 5% is Significant (same threshold as
    the creator holding — one wallet's balance)."""
    record = _base_record()
    underused = record.setdefault("underused_evidence", {})
    underused["dev_holding"] = {
        "status": "complete",
        "developer_holding_known": True,
        "developer_holding_percentage": 5.0,
    }
    _set_fact(record, "dev_holding", "OBSERVED")
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"][0]["finding"] == (
        "Developer holding 5.00% of supply (single wallet)"
    )
    assert conclusion["severity"][0]["severity_class"] == "Significant"


def test_c1_outflow_thresholds():
    """C1 is Significant only with >= 2 outflow-only traders AND
    combined outflow above $10,000 (strictly above). One trader,
    or two traders at or below $10,000, is Noting."""
    one = conclusion_from_report_data(
        _with_flow(_base_record(), ["50000.00"])
    )
    assert one["severity"][0]["severity_class"] == "Noting"
    assert one["assessment"] == "Inconclusive"
    at_cap = conclusion_from_report_data(
        _with_flow(_base_record(), ["6000.00", "4000.00"])
    )
    assert at_cap["severity"][0]["severity_class"] == "Noting"
    above = conclusion_from_report_data(
        _with_flow(_base_record(), ["6000.00", "4000.01"])
    )
    assert above["severity"][0]["severity_class"] == "Significant"
    assert above["assessment"] == "Caution advised"


def test_c2_wash_tape_never_counts():
    """C2 (wash tape) NEVER counts as risk evidence, however
    active the tape looks: wash trading is not_established by
    design (one signer per trade, no counterparty)."""
    record = _base_record()
    underused = record.setdefault("underused_evidence", {})
    underused["wash_tape"] = {
        "status": "complete",
        "trade_count": 300,
        "wallet_count": 82,
        "both_direction_wallets": 56,
    }
    _set_fact(record, "wash_tape", "OBSERVED")
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert conclusion["assessment"] == "Inconclusive"
    assert any(
        "Wash trading was not established" in f["text"]
        for f in conclusion["found_nothing"]
    )


def test_class_d_originality_never_counts():
    """Class D (originality) NEVER counts: an UNKNOWN originality
    fact and an incomplete candidate search produce no severity
    finding."""
    record = _base_record()
    record["originality"] = {
        "status": "incomplete",
        "complete": False,
        "is_earliest": None,
        "earlier_mint": None,
        "candidate_count": 65,
    }
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert conclusion["assessment"] == "Inconclusive"


def test_inferred_classification_never_counts():
    """An INFERRED classification never counts: a creator holding
    of 6% carried as INFERRED produces no finding."""
    record = _with_creator(_base_record(), 6.0)
    _set_fact(record, "creator_holding", "INFERRED")
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert conclusion["assessment"] == "Inconclusive"


def test_failed_mint_lookup_counts_neither_way():
    """A failed mint lookup is unknown, never a finding either
    way — even though the record carries authority fields."""
    record = _with_mint(
        _base_record(),
        mint_authority="Auth11111111111111111111111111111111",
        error="getAccountInfo failed: timeout",
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert conclusion["reassuring"] == []
    assert conclusion["assessment"] == "Inconclusive"


def test_incomplete_extensions_audit_counts_neither_way():
    """An incomplete extensions audit establishes nothing: a
    present delegate in a truncated read is not a finding."""
    record = _with_extensions(
        record=_base_record(),
        extensions=_extensions_record(status="incomplete", delegate=True),
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert conclusion["assessment"] == "Inconclusive"


def test_size_alone_is_not_risk():
    """Pool count, volume total and FDV on their own are not
    risk: a record with many pools and large volume but no
    countable finding stays Inconclusive with no severity."""
    record = _base_record()
    record["market"][0]["volume_usd"] = "99999999.00"
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert conclusion["assessment"] == "Inconclusive"


# -- §3 coverage rules ---------------------------------------------------

def test_c1_low_coverage_alone_is_not_risk():
    """C1: low pool coverage and partial volume never produce,
    raise or contribute to a risk assessment on their own
    (seeded JOB, 1/17 + partial volume -> Inconclusive)."""
    report = json.loads(_SEEDED_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["severity"] == []


def test_c2_verified_material_finding_stands_at_low_coverage():
    """C2: a verified Material finding stands regardless of
    coverage — mint authority present at 1 of 27 pools measured
    yields at least Caution advised."""
    record = _base_record()
    record["identity"]["pools"] = record["identity"]["pools"][:1] * 27
    record["liquidity_observations"] = record["liquidity_observations"][:1]
    _with_mint(
        record, mint_authority="Auth11111111111111111111111111111111"
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["coverage"]["pools_discovered"] == 27
    assert conclusion["coverage"]["pools_measured"] == 1
    assert conclusion["assessment"] == "Caution advised"


def test_c3_each_gate_blocks_row6():
    """C3: every gate must pass for the top assessment. From the
    passing future-engine fixture, breaking any single gate
    drops the assessment to Inconclusive."""

    def passing():
        record = _with_future_engine(_base_record())
        _with_mint(record)
        _with_extensions(record, _extensions_record())
        _with_creator(record, 1.0)
        return record

    assert conclusion_from_report_data(passing())["assessment"] == (
        "No major risks identified within the checks completed"
    )
    # Identity LOW.
    record = passing()
    record["identity"]["confidence"] = "LOW"
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # Partial volume.
    record = passing()
    record["market"][0]["volume_complete"] = False
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # 1 of 2 pools measured (< 80% of discovered).
    record = passing()
    record["liquidity_observations"] = record["liquidity_observations"][:1]
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # A D-19-measurable pool unmeasured: 5 pools discovered, 4
    # measured (80% — the fraction gate passes), but the 5th pool
    # is a measurable candidate, so the measurable gate fails.
    record = passing()
    pools = record["identity"]["pools"]
    extra = [
        dict(pools[0], address="PoolCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC0"),
        dict(pools[1], address="PoolCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC1"),
        dict(pools[0], address="PoolCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC2"),
    ]
    record["identity"]["pools"] = pools + extra
    obs = record["liquidity_observations"]
    record["liquidity_observations"] = obs + [
        dict(obs[0], pool=extra[0]["address"]),
        dict(obs[1], pool=extra[1]["address"]),
    ]
    assert conclusion_from_report_data(record)["coverage"] == {
        "pools_measured": 4,
        "pools_discovered": 5,
        "volume_complete": True,
        "material_unknown_count": 0,
    }
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # Mint lookup failed.
    record = passing()
    record["solana_mint"] = {"error": "getAccountInfo failed"}
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # Extensions audit incomplete.
    record = passing()
    record["underused_evidence"]["token_extensions"]["status"] = "incomplete"
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # A material UNKNOWN fact.
    record = passing()
    _set_fact(record, "liquidity_lock", "UNKNOWN")
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # An unresolved disagreement on a material fact.
    record = passing()
    _with_disagreement(record, "mint_authority", "Mint authority")
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"


def test_c3_strict_gate_uses_discovered_pools():
    """Q3: the 80% gate uses DISCOVERED pools, not just
    measurable pools. 4 of 5 discovered pools measured (80%)
    passes the fraction gate; 3 of 5 (60%) does not — even
    though every measurable pool is measured in both cases."""
    record = _with_future_engine(_base_record())
    _with_mint(record)
    _with_extensions(record, _extensions_record())
    _with_creator(record, 1.0)
    pools = record["identity"]["pools"]
    extra = [
        dict(pools[0], address="PoolDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD0"),
        dict(pools[1], address="PoolDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD1"),
        dict(pools[0], address="PoolDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD2",
             measurable_candidate=False),
    ]
    record["identity"]["pools"] = pools + extra
    # 2 of 5 discovered measured = 40% -> blocked.
    assert conclusion_from_report_data(record)["assessment"] == "Inconclusive"
    # Measure the 2 further measurable pools (4 of 5 = 80%) -> the
    # fraction gate passes and the top assessment is reached (the
    # one unmeasured pool is not a measurable candidate, so the
    # measurable gate passes too).
    obs = record["liquidity_observations"]
    record["liquidity_observations"] = obs + [
        dict(obs[0], pool=extra[0]["address"]),
        dict(obs[1], pool=extra[1]["address"]),
    ]
    assert conclusion_from_report_data(record)["assessment"] == (
        "No major risks identified within the checks completed"
    )


def test_c5_coverage_is_always_shown():
    """C5: the conclusion always states the pool coverage
    fraction, the volume completeness and the count of material
    UNKNOWN facts, in the same block as the assessment."""
    for record in ({}, _base_record()):
        conclusion = conclusion_from_report_data(record)
        assert set(conclusion["coverage"]) == {
            "pools_measured",
            "pools_discovered",
            "volume_complete",
            "material_unknown_count",
        }


# -- §4 missing / conflicting / unresolved -------------------------------

def test_m4_conflicted_mint_authority_is_unknown():
    """M4: a disagreement on mint_authority means the authority
    cannot support any finding — mint present in the RPC read
    but conflicted -> no Material finding from it. The freeze
    authority is NOT conflicted, so its disabled state still
    counts as reassuring; the assessment is Inconclusive (row 7:
    no Material/Significant finding, and the C3 gates fail)."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    _with_disagreement(record, "mint_authority", "Mint authority")
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert [r["text"] for r in conclusion["reassuring"]] == [
        "The freeze authority is disabled (none), so token accounts "
        "cannot be frozen through a freeze authority."
    ]
    assert conclusion["assessment"] == "Inconclusive"
    assert any(
        "Disagreement on Mint authority" in u
        for u in conclusion["unresolved"]
    )


def test_m4_conflict_on_other_mechanism_leaves_finding_standing():
    """M4 is per-fact: a freeze_authority conflict excludes the
    freeze finding only — the mint-authority Material finding
    still stands (Caution advised, row 3)."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    _with_disagreement(record, "freeze_authority", "Freeze authority")
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert len(_findings_by_class(conclusion, "Material")) == 1


def test_m4_decimals_conflict_excludes_concentration():
    """M4: a token_decimals disagreement excludes every
    concentration finding (the shares rest on supply and
    decimals) — a 6% creator holding beside it is not counted."""
    record = _with_creator(_base_record(), 6.0)
    _with_disagreement(record, "token_decimals", "Token decimals")
    conclusion = conclusion_from_report_data(record)
    assert conclusion["severity"] == []
    assert conclusion["assessment"] == "Inconclusive"


def test_m4_one_side_unmeasured_is_not_a_conflict():
    """M4: a one_side_unmeasured outcome is not a conflict — the
    measured value stands on its own (fresh JOB's §11 does this
    for mint/freeze authority)."""
    report = json.loads(_FRESH_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert len(conclusion["reassuring"]) == 3
    assert conclusion["assessment"] == "Inconclusive"


def test_m3_cap_and_ordering():
    """M3/M5: an unresolved material question caps confidence at
    limited, is listed first, and carries the M3 sentence. The
    fresh JOB record's liquidity-lock question is first."""
    report = json.loads(_FRESH_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert conclusion["confidence"]["level"] == "limited"
    assert "capped at limited" in conclusion["confidence"]["basis"]
    assert conclusion["unresolved"][0].startswith("Liquidity lock status")
    assert conclusion["unresolved"][0].endswith(
        "Answering this could change the assessment."
    )
    assert conclusion["unresolved"][1].startswith(
        "Deployer's total share"
    )


# -- §5 reassuring vs found-nothing vs not-checked ------------------------

def test_reassuring_is_exactly_the_left_column():
    """§5: only the three left-column items count as reassuring.
    A completed volume read and a complete holder census are
    measurements, not reassurance — the base record (both
    complete) carries no reassuring finding."""
    conclusion = conclusion_from_report_data(_base_record())
    assert conclusion["reassuring"] == []
    report = json.loads(_FRESH_JOB_JSON.read_text())
    fresh = conclusion_from_report_data(report)
    assert [r["text"] for r in fresh["reassuring"]] == [
        "The mint authority is disabled (none), so no new tokens "
        "can be created through a mint authority.",
        "The freeze authority is disabled (none), so token accounts "
        "cannot be frozen through a freeze authority.",
        "The Token-2022 extensions audit is complete and none of "
        "the four restrictive extensions is present: no permanent "
        "delegate, no transfer hook, no transfer fee, and new "
        "accounts do not start frozen.",
    ]


def test_found_nothing_never_moves_the_assessment():
    """§5 middle column: the vault walk, the originality search
    and the wash-tape read are recorded with their scope on the
    fresh record and never move the assessment."""
    report = json.loads(_FRESH_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert conclusion["found_nothing"] == [
        {
            "text": (
                "Nothing was found that would change the boundary "
                "balance before T."
            ),
            "scope": (
                "vault walk over (boundary, T] for the measured "
                "pool (584 rows examined)"
            ),
            "evidence_refs": [
                "liquidity_observations: walk complete, "
                "0 LP events, 0 unknown events"
            ],
        },
        {
            "text": (
                "No earlier same-symbol mint was found in the "
                "searched set."
            ),
            "scope": "same-name/same-symbol mint search (65 mints searched)",
            "evidence_refs": [
                "originality: earliest pool among searched set"
            ],
        },
        {
            "text": (
                "Wash trading was not established in the recent "
                "pool-trade flow."
            ),
            "scope": "recent pool-trade flow (300 trades from 82 wallets)",
            "evidence_refs": [
                "underused_evidence.wash_tape: wash trading "
                "not established"
            ],
        },
    ]


def test_not_checked_is_unresolved_not_reassuring():
    """§5 right column: the liquidity-lock status (no lock check
    runs) is an unresolved question, never a reassuring finding
    and never a found-nothing entry."""
    report = json.loads(_FRESH_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert not any(
        "lock" in r["text"].lower() for r in conclusion["reassuring"]
    )
    assert not any(
        "lock" in f["text"].lower() for f in conclusion["found_nothing"]
    )
    assert any(
        "Liquidity lock status" in u for u in conclusion["unresolved"]
    )


# -- §6 mixed evidence ------------------------------------------------------

def test_x1_material_finding_is_never_cancelled_by_reassurance():
    """X1/X3: mint authority present beside a disabled freeze
    authority -> the assessment is driven by the mint finding
    (Caution advised), the disabled freeze authority is listed
    as reassuring beside it, and the summary states the
    reassurance does not cancel it."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert len(conclusion["reassuring"]) == 1
    assert (
        "These reassuring findings do not cancel the findings "
        "above, because they concern different mechanisms."
        in conclusion["summary"]
    )


def test_x5_direction_and_assessment_can_disagree_with_sentence():
    """X5: reassuring-only evidence with low coverage -> the
    direction leans away from the identified risk while the
    assessment stays Inconclusive, with the explanatory sentence
    naming the finding and the reason the assessment does not
    follow it. Never silent."""
    record = _base_record()
    record["identity"]["pools"] = record["identity"]["pools"][:1] * 27
    record["liquidity_observations"] = record["liquidity_observations"][:1]
    _with_mint(record)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "away_from_identified_risk"
    assert "leans away from the identified risk because" in (
        conclusion["summary"]
    )
    assert "stays Inconclusive because" in conclusion["summary"]


def test_x4_mixed_evidence_never_produces_top_assessment():
    """X4: any Material or Significant finding blocks the top
    assessment outright — even a future-engine record with a
    Significant creator holding stays Inconclusive (row 5,
    mixed) rather than reaching the top."""
    record = _with_future_engine(_base_record())
    _with_mint(record)
    _with_extensions(record, _extensions_record())
    _with_creator(record, 6.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Inconclusive"


# -- Stance table (§7) -------------------------------------------------------

def test_stance_high_risk_at_substantial_confidence_is_unqualified():
    """High risk at substantial confidence says "Avoid this token"
    with no qualifier — the High-risk requirements are genuinely
    satisfied (future-engine record, full coverage)."""
    record = _with_future_engine(_base_record())
    _with_mint(
        record,
        mint_authority="Auth11111111111111111111111111111111",
        freeze_authority="Auth22222222222222222222222222222222",
    )
    _with_creator(record, 1.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "High risk"
    assert conclusion["confidence"]["level"] == "substantial"
    assert conclusion["stance"] == (
        "Avoid this token. The verified findings support avoiding it."
    )


def test_stance_elevated_at_substantial_confidence_is_unqualified():
    """Elevated risk at substantial confidence: the fixed stance,
    no qualifier."""
    record = _with_future_engine(_base_record())
    _with_mint(
        record, mint_authority="Auth11111111111111111111111111111111"
    )
    _with_creator(record, 6.0)
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Elevated risk"
    assert conclusion["confidence"]["level"] == "substantial"
    assert conclusion["stance"] == (
        "Exercise strong caution. Do not treat this as a routine token."
    )


def test_stance_caution_names_the_specific_finding():
    """Caution advised explains the specific finding behind the
    caution — never a bare "exercise caution"."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["stance"].startswith(
        "Exercise caution. The mint authority is present, so the "
        "holder of that authority can create new tokens."
    )


def test_stance_inconclusive_is_never_avoidance():
    """Q7: Inconclusive never quietly becomes an avoidance
    recommendation — the stance is the L1 wording verbatim."""
    for record in ({}, _base_record()):
        conclusion = conclusion_from_report_data(record)
        assert conclusion["stance"] == (
            "insufficient information to make a reliable assessment"
        )
        assert "Avoid" not in conclusion["stance"]


def test_stance_limited_confidence_carries_the_qualifier():
    """At limited confidence a risk stance carries the qualifier
    sentence naming what could change it."""
    record = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["confidence"]["level"] == "limited"
    assert "Treat this as a warning based on Mint authority present" in (
        conclusion["stance"]
    )
    assert "not a final verdict" in conclusion["stance"]
    assert "could change it." in conclusion["stance"]


# -- Direction: R1 extended derivation vs D4 code ---------------------------

def test_r1_direction_matches_d4_code_on_control_only_records():
    """On control/authority-only records the R1 direction equals
    the D4 code's actual output (call _conclusion_lean directly):
    mint present -> towards_risk; authorities disabled ->
    away_from_identified_risk; neither -> not_established."""
    mint_only = _with_mint(
        _base_record(), mint_authority="Auth11111111111111111111111111111111"
    )
    # Freeze disabled makes it mixed under D4 too; use a failed
    # freeze read instead: mint present, freeze unmeasured is not
    # possible via _with_mint (it sets both facts) — so compare
    # on the mixed record: both derivations say not_established.
    assert _d4_lean(mint_only)["direction"] == "not_established"
    assert conclusion_from_report_data(mint_only)["direction"] == (
        "not_established"
    )
    disabled = _with_mint(_base_record())
    assert _d4_lean(disabled)["direction"] == "away_from_identified_risk"
    assert conclusion_from_report_data(disabled)["direction"] == (
        "away_from_identified_risk"
    )
    neither = _base_record()
    assert _d4_lean(neither)["direction"] == "not_established"
    assert conclusion_from_report_data(neither)["direction"] == (
        "not_established"
    )


def test_r1_direction_extends_d4_to_concentration_and_flow():
    """Q4 extension: a Significant concentration or flow finding
    is risk-side evidence for the direction, where D4's
    control-only rules saw nothing. Row-4 Caution records lean
    towards_risk under R1 while D4 says not_established."""
    concentration = _with_creator(_base_record(), 6.0)
    assert _d4_lean(concentration)["direction"] == "not_established"
    assert conclusion_from_report_data(concentration)["direction"] == (
        "towards_risk"
    )
    flow = _with_flow(_base_record(), ["13858.43", "10191.67"])
    assert _d4_lean(flow)["direction"] == "not_established"
    assert conclusion_from_report_data(flow)["direction"] == (
        "towards_risk"
    )


# -- Confidence bands (§7) ----------------------------------------------------

def test_confidence_is_minimum_of_three_bands():
    """Confidence is the minimum of identity / pool-coverage /
    check-completeness. A future-engine Caution record with HIGH
    identity and complete volume but only 2 of 5 pools measured
    (40% -> moderate) is moderate, not substantial. (A risk
    assessment is used so the M3 cap does not apply: unmeasured
    pools are M3 only while the assessment is Inconclusive.)"""
    record = _with_future_engine(_base_record())
    _with_mint(
        record, mint_authority="Auth11111111111111111111111111111111"
    )
    _with_creator(record, 1.0)
    pools = record["identity"]["pools"]
    record["identity"]["pools"] = pools + [
        dict(pools[0], address=f"PoolEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE{i}",
             measurable_candidate=False)
        for i in range(3)
    ]
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Caution advised"
    assert conclusion["coverage"]["pools_measured"] == 2
    assert conclusion["coverage"]["pools_discovered"] == 5
    assert conclusion["confidence"]["level"] == "moderate"
    assert "40%" in conclusion["confidence"]["basis"]


def test_confidence_basis_names_all_three_inputs():
    """The basis string names identity, pool coverage and check
    completeness — as L1's basis did for its inputs."""
    report = json.loads(_FRESH_JOB_JSON.read_text())
    basis = conclusion_from_report_data(report)["confidence"]["basis"]
    assert basis.startswith("Identity confidence is MEDIUM (moderate);")
    assert "1 of 27 discovered pools measured (4%, limited)" in basis
    assert (
        "first-24h volume is complete but 2 material fact(s) are "
        "unknown (moderate)" in basis
    )


# -- build_report integration ---------------------------------------------------

def test_build_report_stores_r1_conclusion_without_changing_verdict():
    """build_report stores the R1 conclusion in the report JSON,
    the verdict is untouched, the served conclusion carries no
    lean key, and the stored-dict builder agrees exactly."""
    from decimal import Decimal

    from tailproof.market import MarketSummary
    from tailproof.report import LiquidityObservation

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
        solana_mint={
            "mint_authority": None,
            "freeze_authority": None,
            "supply": 1_000_000,
            "decimals": 6,
        },
    )
    assert report.verdict == CHECKS_RUN
    assert report.data["verdict"] == CHECKS_RUN
    conclusion = report.data["conclusion"]
    assert conclusion["assessment"] == "Inconclusive"
    # Reassuring-only (authorities disabled), low... full
    # coverage here (1/1) but material unknowns cap confidence
    # at limited, so the assessment stays Inconclusive (row 7:
    # the C3 gates fail on the material unknowns) while the
    # direction leans away — X5, with the sentence.
    assert conclusion["direction"] == "away_from_identified_risk"
    assert conclusion["confidence"]["level"] == "limited"
    assert "lean" not in conclusion
    assert "leans away from the identified risk because" in (
        conclusion["summary"]
    )
    assert conclusion_from_report_data(report.data) == conclusion
    _check_no_forbidden(conclusion, where="build_report R1")


# -- V2 defects found on genuine records -------------------------------------

def test_default_account_state_initialized_is_not_restrictive():
    """§2 A6 / §5 R3 (V2 defect, CASH dc5def94): a
    default-account-state extension present with state
    "initialized" is NOT the restrictive extension — the A6
    finding requires details.state == "frozen" — so the
    complete audit still counts as all-four-restrictive-absent
    and the audit finding is reassuring. Before the fix the
    builder treated any present entry as restrictive and
    dropped the reassuring finding."""
    record = _with_extensions(
        _base_record(), _extensions_record(initialized=True)
    )
    conclusion = conclusion_from_report_data(record)
    assert not any(
        f["finding"] == "Default account state frozen"
        for f in conclusion["severity"]
    )
    assert [r["text"] for r in conclusion["reassuring"]] == [
        "The Token-2022 extensions audit is complete and none of "
        "the four restrictive extensions is present: no permanent "
        "delegate, no transfer hook, no transfer fee, and new "
        "accounts do not start frozen.",
    ]


def test_cash_genuine_record_high_risk_with_mixed_evidence():
    """V2 golden fixture (genuine investigation dc5def94, CASH,
    10 Dec 2026, 67 CoinGecko calls): mint + freeze authority
    present VERIFIED (two independent Class A mechanisms) →
    row 1 High risk; the complete extensions audit with all
    four restrictive extensions absent (default account state
    present-initialized, not frozen) is reassuring, so the
    direction is not_established (genuinely mixed, §7) with
    the X3 sentence — reassurance does not cancel the
    findings. Hand-computed from the record before comparing
    with the model output; the model matched exactly after
    the two V2 fixes (R3 initialized-state, summary dedup)."""
    record = json.loads(_CASH_JSON.read_text())
    report = record["report"]
    conclusion = conclusion_from_report_data(report)
    assert conclusion["assessment"] == "High risk"
    assert conclusion["direction"] == "not_established"
    assert conclusion["confidence"]["level"] == "limited"
    assert [f["finding"] for f in conclusion["severity"]] == [
        "Mint authority present",
        "Freeze authority present",
    ]
    assert [r["text"] for r in conclusion["reassuring"]] == [
        "The Token-2022 extensions audit is complete and none of "
        "the four restrictive extensions is present: no permanent "
        "delegate, no transfer hook, no transfer fee, and new "
        "accounts do not start frozen.",
    ]
    assert conclusion["coverage"] == {
        "pools_measured": 0,
        "pools_discovered": 72,
        "volume_complete": False,
        "material_unknown_count": 2,
    }
    assert (
        "These reassuring findings do not cancel the findings "
        "above, because they concern different mechanisms."
        in conclusion["summary"]
    )
    # The 0-pool verdict reason and the liquidity gap's detail
    # are the same sentence — it is served once, not twice.
    assert conclusion["summary"].count(
        "No pool was measured: no base-side Raydium AMM V4 or "
        "PumpSwap SOL-quote pool was available to measure, so "
        "there is no liquidity observation to report."
    ) == 1
    assert conclusion["stance"].startswith(
        "Avoid this token. The verified findings support avoiding it."
    )
    _check_no_forbidden(conclusion, where="CASH genuine record")
