"""Adversarial investigation, bounded first slice (Ko-Rema).

Deterministic challenges derived from evidence in the record:
lock by its on-chain basis, concentration by the census, price
by disagreement residuals and comparability, depth by coverage
and interpolation bounds, the assessment by every material
unknown. Surviving never means safe; a challenge that cannot
run is recorded not_run; a failed challenge records the
conclusion as not retained as stated and names R6 as the only
revision route — the conclusion is never edited here.
"""

import copy

from tailproof.adversarial import (
    build_adversarial_review,
    render_adversarial_lines,
)

POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


def _report():
    return {
        "verdict": "Checks run as described below; no risk "
                   "conclusion is drawn.",
        "conclusion": {
            "assessment": "Inconclusive",
            "direction": "not_established",
            "stance": "insufficient information to make a "
                      "reliable assessment",
            "confidence": {"level": "limited"},
            "severity": [],
            "reassuring": [],
            "unresolved": [
                "Deployer's total share of supply — unknown. "
                "Answering this could change the assessment.",
            ],
        },
        "identity": {"pools": [{"address": POOL}]
                     + [{"address": f"p{i}"} for i in range(26)]},
        "liquidity_lock": {
            "status": "complete",
            "pools": [{
                "pool": POOL,
                "status": "locked",
                "lp_mint_supply": 0,
                "lp_holder_count": 0,
                "lp_walk_complete": True,
                "lp_supply_reconciled": True,
            }],
        },
        "holder_census": {
            "status": "complete",
            "holder_count": 2858,
            "supply_match": True,
            "top_10_share_pct": 10.2467,
            "top_25_share_pct": 17.1415,
            "top_50_share_pct": 27.3813,
            "top_100_share_pct": 46.9533,
            "observed_at_utc": "2026-12-10T13:59:17Z",
        },
        "risk_facts": [
            {"id": "liquidity_lock", "classification": "OBSERVED"},
            {"id": "deployer_share", "classification": "UNKNOWN"},
        ],
        "disagreements": [
            {"pair_id": "token_decimals", "subject": "Token decimals",
             "outcome": "agree"},
            {"pair_id": "mint_authority", "subject": "Mint authority",
             "outcome": "one_side_unmeasured"},
        ],
        "executability": {
            "pool": POOL, "status": "ok",
            "spot_price_usd": "0.00307334",
            "tiers": [{
                "sell_usd": "500",
                "jupiter_price_usd": "0.00303502",
                "price_impact_pct": "1.002355",
                "route_pool_addresses": [POOL],
                "route_uses_measurable_pool": True,
                "quoted_at_utc": "2026-12-10T18:27:58Z",
            }],
        },
        "executable_liquidity": {
            "status": "ok",
            "pool": POOL,
            "coverage": {
                "pools_measured": 1,
                "pools_discovered": 27,
                "fraction_pct": "3.70",
                "gate_passed": False,
                "token_wide_claim_allowed": False,
            },
            "depth_estimates": [
                {"target_impact_pct": "5", "method": "interpolated",
                 "capital_usd": "4774.14",
                 "bracketing_tiers_usd": ["2500", "10000"]},
                {"target_impact_pct": "10", "method": "lower_bound",
                 "capital_usd": "10000.00",
                 "bracketing_tiers_usd": ["10000"]},
            ],
            "token_wide": {"statement": None},
        },
    }


def _by_id(review):
    return {c["id"]: c for c in review["challenges"]}


def test_genuine_shaped_record_retained_with_open_price_challenge():
    review = build_adversarial_review(_report())
    challenges = _by_id(review)
    assert challenges["liquidity_lock"]["outcome"] == "survived"
    assert "pool-scoped" in challenges["liquidity_lock"][
        "evidence_in_record"]
    assert challenges["concentration"]["outcome"] == "survived"
    assert "UNKNOWN" in challenges["concentration"][
        "evidence_in_record"]
    # Stored tiers but no spot observation time: residuals are
    # shown unassessed and the challenge is honestly not run.
    price = challenges["price"]
    assert price["outcome"] == "not_run"
    assert "residual" in price["evidence_in_record"]
    assert "neither agreement nor disagreement" in price[
        "outcome_reason"]
    depth = challenges["executable_depth"]
    assert depth["outcome"] == "survived"
    assert "1 of 27" in depth["evidence_in_record"]
    assert "token-wide" in depth["outcome_reason"]
    assert challenges["assessment"]["outcome"] == "survived"
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")
    assert "does not mean the token is safe" in review[
        "does_not_establish"]
    # Manipulation cost absent: exclusion stated, not silent.
    assert any("Manipulation-cost" in item
               for item in review["excluded"])
    assert "manipulation_cost" not in challenges


def test_lock_basis_contradiction_does_not_survive():
    report = _report()
    report["liquidity_lock"]["pools"][0]["lp_mint_supply"] = 5
    review = build_adversarial_review(report)
    lock = _by_id(review)["liquidity_lock"]
    assert lock["outcome"] == "did_not_survive"
    assert review["conclusion_disposition"] == (
        "not_retained_as_stated")
    assert "R6" in review["conclusion_disposition_reason"]
    assert "never silently overwritten" in review["revision_route"]


def test_stale_unknown_lock_fact_contradiction():
    report = _report()
    report["risk_facts"][0]["classification"] = "UNKNOWN"
    lock = _by_id(build_adversarial_review(report))["liquidity_lock"]
    assert lock["outcome"] == "did_not_survive"
    assert "contradict" in lock["evidence_in_record"]


def test_incomplete_census_is_not_run_not_low_concentration():
    report = _report()
    report["holder_census"] = {
        "status": "incomplete",
        "error": "holder-census walk incomplete",
    }
    challenge = _by_id(build_adversarial_review(report))[
        "concentration"]
    assert challenge["outcome"] == "not_run"
    assert "not treated as low or as high" in challenge[
        "outcome_reason"]


def test_inconsistent_census_shares_do_not_survive():
    report = _report()
    report["holder_census"]["top_25_share_pct"] = 5.0
    challenge = _by_id(build_adversarial_review(report))[
        "concentration"]
    assert challenge["outcome"] == "did_not_survive"


def _price_pair(*, comparable, band, residual):
    return {
        "pair_id": "pool_price_spot_vs_execution:500",
        "subject": "Pool price: spot vs execution ($500 tier)",
        "outcome": "agree" if band == "below_materiality"
                   else "disagree",
        "price_verification": {
            "comparable": comparable,
            "tier_usd": "500",
            "difference": {"residual_bps": residual},
            "materiality": {
                "band": band,
                "exceeds_materiality": band in ("material", "large"),
            },
            "resolution_reason": "stated reason",
        },
    }


def test_comparable_price_agreement_survives_scoped():
    report = _report()
    report["disagreements"].append(_price_pair(
        comparable=True, band="below_materiality",
        residual="-24.42"))
    price = _by_id(build_adversarial_review(report))["price"]
    assert price["outcome"] == "survived"
    assert "-24.42 bps" in price["evidence_in_record"]
    assert "does not mean the token is safe" in price[
        "outcome_reason"]


def test_material_price_residual_does_not_survive():
    report = _report()
    report["disagreements"].append(_price_pair(
        comparable=True, band="material", residual="+151.71"))
    review = build_adversarial_review(report)
    price = _by_id(review)["price"]
    assert price["outcome"] == "did_not_survive"
    assert "not, by itself, evidence that manipulation" in price[
        "outcome_reason"]
    assert review["conclusion_disposition"] == (
        "not_retained_as_stated")


def test_token_wide_depth_claim_below_gate_does_not_survive():
    report = _report()
    report["executable_liquidity"]["token_wide"] = {
        "statement": "Market-wide depth is deep."}
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "did_not_survive"


def test_extrapolated_depth_estimate_does_not_survive():
    report = _report()
    report["executable_liquidity"]["depth_estimates"][0][
        "capital_usd"] = "20000.00"
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "did_not_survive"
    assert "outside its bracketing tiers" in depth[
        "evidence_in_record"]


def test_unknown_depth_is_not_run():
    report = _report()
    report["executable_liquidity"] = {
        "status": "unknown",
        "coverage": {"pools_measured": 0, "pools_discovered": 72},
    }
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "not_run"
    assert "0 of 72" in depth["evidence_in_record"]


def test_disagreement_does_not_survive():
    report = _report()
    report["disagreements"].append({
        "pair_id": "token_decimals", "subject": "Token decimals",
        "outcome": "disagree"})
    challenge = _by_id(build_adversarial_review(report))[
        "source_agreement"]
    assert challenge["outcome"] == "did_not_survive"


def test_high_risk_beside_insufficient_evidence_disclosed():
    report = _report()
    report["verdict"] = "INSUFFICIENT EVIDENCE"
    report["conclusion"]["assessment"] = "High risk"
    report["conclusion"]["severity"] = [
        {"finding": "Mint authority present",
         "severity_class": "Material", "evidence_refs": []},
        {"finding": "Freeze authority present",
         "severity_class": "Material", "evidence_refs": []},
    ]
    review = build_adversarial_review(report)
    assessment = _by_id(review)["assessment"]
    # Retained on the verified Material findings, with the
    # verdict beside it disclosed and independence stated —
    # no verdict gate in either direction.
    assert assessment["outcome"] == "survived"
    assert "INSUFFICIENT EVIDENCE" in assessment[
        "evidence_in_record"]
    assert "does not gate the assessment" in assessment[
        "evidence_in_record"]


def test_material_finding_beside_inconclusive_does_not_survive():
    report = _report()
    report["conclusion"]["severity"] = [
        {"finding": "Mint authority present",
         "severity_class": "Material", "evidence_refs": []}]
    assessment = _by_id(build_adversarial_review(report))[
        "assessment"]
    assert assessment["outcome"] == "did_not_survive"


def test_manipulation_cost_challenged_only_when_present():
    report = _report()
    report["manipulation_cost"] = {
        "coverage": {"gate_passed": False},
        "token_wide": {"statement": "Token-wide cost is $4,774."},
        "estimates": [{"method": "interpolated"}],
    }
    review = build_adversarial_review(report)
    challenge = _by_id(review)["manipulation_cost"]
    assert challenge["outcome"] == "did_not_survive"
    assert review["excluded"] == []


def test_malformed_inputs_fail_closed():
    for malformed in (None, [], "x", 42,
                      {"liquidity_lock": "x",
                       "holder_census": [1],
                       "disagreements": "x",
                       "executable_liquidity": 7,
                       "conclusion": "x",
                       "risk_facts": [None, 3]}):
        review = build_adversarial_review(malformed)
        assert review["summary"]["survived"] == 0
        assert review["summary"]["did_not_survive"] == 0
        assert all(c["outcome"] == "not_run"
                   for c in review["challenges"])


def test_report_is_never_mutated_and_conclusion_never_edited():
    report = _report()
    report["liquidity_lock"]["pools"][0]["lp_mint_supply"] = 5
    before = copy.deepcopy(report)
    build_adversarial_review(report)
    assert report == before


def test_render_lines_carry_disposition_and_safety_wording():
    lines = render_adversarial_lines(
        build_adversarial_review(_report()))
    text = "\n".join(lines)
    assert lines[0] == "## 12. Adversarial review"
    assert "does not mean the token is safe" in text
    assert "retained_with_open_challenges" in text
    assert "Excluded: Manipulation-cost" in text
    assert "R6" in text


def test_fresh_report_carries_review_at_generation_time():
    from tailproof.identity.lineage import Confidence, TokenRecord
    from tailproof.identity.resolve import DiscoveredPool, TokenResolution
    from tailproof.report import build_report

    mint = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
    pool = DiscoveredPool(
        address=POOL, name="JOB / SOL", dex="pumpswap",
        base_token_address=mint,
        quote_token_address=(
            "So11111111111111111111111111111111111111112"),
        pool_created_at="2026-10-27T19:13:28Z",
        queried_mint=mint)
    record = TokenRecord(mint=mint, pools=[])
    record.confidence = Confidence.UNRESOLVED
    resolution = TokenResolution(
        mint=mint, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=[pool], pools_complete=True)
    report = build_report(
        resolution=resolution, market_summaries=[],
        observations=[], evidence_entries=[])
    review = report.data["adversarial_review"]
    assert "12. Adversarial review" in report.data["sections"]
    assert "## 12. Adversarial review" in report.markdown
    assert "does not mean the token is safe" in report.markdown
    assert review["conclusion_disposition"] in (
        "retained", "retained_with_open_challenges",
        "not_retained_as_stated")
    # Markdown and JSON render from the same review dict.
    for challenge in review["challenges"]:
        assert challenge["subject"] in report.markdown
