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
    report["conclusion"]["stance"] = (
        "Avoid this token. The verified findings support "
        "avoiding it.")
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


# ---------------------------------------------------------------------------
# Independent-verification defect regressions (11 Dec 2026).
# Each probe below previously returned a vacuous survival, a
# did_not_survive for an honest unknown, or a plain retained
# disposition hiding open unknowns.
# ---------------------------------------------------------------------------

def test_unresolved_lock_is_unknown_not_disproved():
    # M1: attempted pool unresolved, Inconclusive, lock listed
    # as a could-change unknown.
    report = _report()
    report["liquidity_lock"]["pools"] = [{
        "pool": POOL, "status": "unresolved",
        "error": "RPC timeout",
    }]
    report["risk_facts"][0]["classification"] = "UNKNOWN"
    report["conclusion"]["unresolved"].append(
        "Liquidity lock status — unknown. Answering this "
        "could change the assessment.")
    review = build_adversarial_review(report)
    lock = _by_id(review)["liquidity_lock"]
    assert lock["outcome"] == "not_run"
    assert review["summary"]["did_not_survive"] == 0
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")


def test_locked_plus_unresolved_pool_survives_scoped_with_open():
    report = _report()
    report["liquidity_lock"]["pools"].append({
        "pool": "other", "status": "unresolved"})
    report["risk_facts"][0]["classification"] = "UNKNOWN"
    review = build_adversarial_review(report)
    lock = _by_id(review)["liquidity_lock"]
    assert lock["outcome"] == "survived"
    assert lock["open_items"]
    assert "unresolved" in lock["evidence_in_record"]


def test_lock_non_dict_and_unknown_status_never_survive():
    for pools in ([42], [{"pool": POOL, "status": "unknown"}],
                  ["x", None]):
        report = _report()
        report["liquidity_lock"]["pools"] = pools
        lock = _by_id(build_adversarial_review(report))[
            "liquidity_lock"]
        assert lock["outcome"] == "not_run", pools


def test_source_agreement_banana_and_all_unmeasured_not_run():
    for outcome in ("banana", "one_side_unmeasured",
                    "both_unmeasured"):
        report = _report()
        report["disagreements"] = [{
            "pair_id": "x", "subject": "X", "outcome": outcome}]
        challenge = _by_id(build_adversarial_review(report))[
            "source_agreement"]
        assert challenge["outcome"] == "not_run", outcome


def test_depth_no_estimates_and_unknown_method_never_survive():
    report = _report()
    report["executable_liquidity"]["depth_estimates"] = []
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "not_run"

    report = _report()
    report["executable_liquidity"]["depth_estimates"] = [{
        "target_impact_pct": "10", "method": "unknown",
        "capital_usd": "4774.14", "bracketing_tiers_usd": []}]
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "did_not_survive"

    report = _report()
    report["executable_liquidity"]["depth_estimates"] = [{
        "target_impact_pct": "10", "method": "unknown",
        "capital_usd": None, "bracketing_tiers_usd": []}]
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "not_run"


def test_price_comparable_without_residual_never_survives():
    report = _report()
    report["disagreements"] = [_price_pair(
        comparable=True, band="below_materiality", residual=None)]
    price = _by_id(build_adversarial_review(report))["price"]
    assert price["outcome"] == "not_run"


def test_empty_manipulation_cost_section_is_not_run():
    report = _report()
    report["manipulation_cost"] = {}
    review = build_adversarial_review(report)
    challenge = _by_id(review)["manipulation_cost"]
    assert challenge["outcome"] == "not_run"
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")


def test_census_negative_shares_and_no_holder_count_fail():
    report = _report()
    report["holder_census"].update({
        "top_10_share_pct": -5, "top_25_share_pct": 0,
        "top_50_share_pct": 0, "top_100_share_pct": 0,
        "holder_count": None})
    challenge = _by_id(build_adversarial_review(report))[
        "concentration"]
    assert challenge["outcome"] == "did_not_survive"


def test_depth_insane_coverage_never_survives():
    report = _report()
    report["executable_liquidity"]["coverage"].update({
        "pools_measured": 5, "pools_discovered": None})
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "did_not_survive"
    assert "5 of None" not in depth["evidence_in_record"]


def test_price_materiality_rederived_not_flag_trusted():
    report = _report()
    pair = _price_pair(
        comparable=True, band="below_materiality",
        residual="9999")
    pair["price_verification"]["materiality"][
        "exceeds_materiality"] = False
    report["disagreements"] = [pair]
    review = build_adversarial_review(report)
    assert _by_id(review)["price"]["outcome"] == (
        "did_not_survive")
    assert review["conclusion_disposition"] == (
        "not_retained_as_stated")


def test_manipulation_gate_rederived_from_coverage_numbers():
    report = _report()
    report["manipulation_cost"] = {
        "status": "ok",
        "coverage": {
            "pools_measured": 1, "pools_discovered": 27,
            "gate_passed": True, "identity_verified": True},
        "token_wide": {"status": "stated",
                       "statement": "Token-wide cost is $4,774."},
        "cost_estimates": [{
            "target_impact_pct": "10", "method": "interpolated",
            "capital_usd": "4774.14",
            "bracketing_tiers_usd": ["2500", "10000"]}],
    }
    challenge = _by_id(build_adversarial_review(report))[
        "manipulation_cost"]
    assert challenge["outcome"] == "did_not_survive"
    assert "80%" in challenge["evidence_in_record"]


def test_manipulation_cost_real_shape_survives_scoped():
    report = _report()
    report["manipulation_cost"] = {
        "status": "partial",
        "coverage": {
            "pools_measured": 1, "pools_discovered": 27,
            "gate_passed": False, "identity_verified": True},
        "token_wide": {"status": "unknown", "statement": None},
        "cost_estimates": [{
            "target_impact_pct": "10", "method": "interpolated",
            "capital_usd": "4774.14",
            "bracketing_tiers_usd": ["2500", "10000"]}],
    }
    challenge = _by_id(build_adversarial_review(report))[
        "manipulation_cost"]
    assert challenge["outcome"] == "survived"
    assert challenge["open_items"]  # unmeasured pools stay open


def test_depth_bracket_checks_any_count_and_upper_bound():
    for brackets in ([], ["2500"], ["2500", "10000", "20000"]):
        report = _report()
        report["executable_liquidity"]["depth_estimates"] = [{
            "target_impact_pct": "10", "method": "interpolated",
            "capital_usd": "999999",
            "bracketing_tiers_usd": brackets}]
        depth = _by_id(build_adversarial_review(report))[
            "executable_depth"]
        assert depth["outcome"] == "did_not_survive", brackets

    report = _report()
    report["executable_liquidity"]["depth_estimates"] = [{
        "target_impact_pct": "5", "method": "upper_bound",
        "capital_usd": "999999",
        "bracketing_tiers_usd": ["500"]}]
    depth = _by_id(build_adversarial_review(report))[
        "executable_depth"]
    assert depth["outcome"] == "did_not_survive"


def _all_surviving_report():
    """A record where every challenge can run and survive with
    nothing open: full lock coverage, no unknowns, comparable
    agreeing price, full depth coverage, all sources agree."""
    report = _report()
    report["identity"] = {"pools": [{"address": POOL}]}
    report["conclusion"]["unresolved"] = []
    report["risk_facts"] = [
        {"id": "liquidity_lock", "classification": "OBSERVED"},
        {"id": "deployer_share", "classification": "OBSERVED"},
    ]
    report["disagreements"] = [
        {"pair_id": "token_decimals",
         "subject": "Token decimals", "outcome": "agree"},
        _price_pair(comparable=True, band="below_materiality",
                    residual="-24.42"),
    ]
    report["executable_liquidity"]["coverage"].update({
        "pools_measured": 1, "pools_discovered": 1,
        "fraction_pct": "100.00", "gate_passed": True})
    return report


def test_plain_retained_only_when_nothing_open():
    review = build_adversarial_review(_all_surviving_report())
    assert review["summary"]["not_run"] == 0
    assert review["conclusion_disposition"] == "retained"


def test_could_change_unknown_opens_disposition():
    report = _all_surviving_report()
    report["conclusion"]["unresolved"] = [
        "Deployer's total share of supply — unknown. "
        "Answering this could change the assessment."]
    review = build_adversarial_review(report)
    assert _by_id(review)["assessment"]["outcome"] == "survived"
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")
    assert "could change the assessment" in review[
        "conclusion_disposition_reason"]


def test_non_comparable_tier_beside_agreeing_tier_stays_open():
    report = _all_surviving_report()
    non_comparable = _price_pair(
        comparable=False, band="material", residual="900")
    # Genuine generation: a non-comparable pair is recorded
    # one_side_unmeasured, never as a disagreement finding.
    non_comparable["outcome"] = "one_side_unmeasured"
    report["disagreements"].append(non_comparable)
    review = build_adversarial_review(report)
    price = _by_id(review)["price"]
    assert price["outcome"] == "survived"
    assert any("900" in item for item in price["open_items"])
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")


def test_unmeasured_source_pair_opens_disposition():
    report = _all_surviving_report()
    report["disagreements"].append({
        "pair_id": "mint_authority",
        "subject": "Mint authority",
        "outcome": "one_side_unmeasured"})
    review = build_adversarial_review(report)
    assert _by_id(review)["source_agreement"][
        "outcome"] == "survived"
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")


def test_assessment_label_and_stance_validated():
    report = _all_surviving_report()
    report["conclusion"]["assessment"] = "Safe"
    report["conclusion"]["stance"] = "proceed, safe to trade"
    assessment = _by_id(build_adversarial_review(report))[
        "assessment"]
    assert assessment["outcome"] == "did_not_survive"

    report = _all_surviving_report()
    report["conclusion"]["stance"] = "proceed with confidence"
    assessment = _by_id(build_adversarial_review(report))[
        "assessment"]
    assert assessment["outcome"] == "did_not_survive"

    report = _all_surviving_report()
    report["conclusion"]["assessment"] = (
        "No major risks identified within the checks completed")
    report["conclusion"]["confidence"] = {"level": "limited"}
    report["conclusion"]["stance"] = (
        "No major risks were identified within the checks "
        "completed. This is not a safety claim: the checks "
        "completed cover only what they measured.")
    assessment = _by_id(build_adversarial_review(report))[
        "assessment"]
    assert assessment["outcome"] == "did_not_survive"


def test_status_not_complete_when_nothing_ran():
    review = build_adversarial_review({})
    assert review["summary"]["challenges_run"] == 0
    assert review["status"] == "not_run"


def test_section12_no_unnegated_forbidden_claims():
    import re

    review = build_adversarial_review(_report())
    text = "\n".join(render_adversarial_lines(review))
    forbidden = (
        "is safe", "safe to trade", "manipulation occurred",
        "hard to manipulate", "rug-proof", "guaranteed",
    )
    negations = (
        "not ", "never", "no ", "does not", "do not",
        "nothing", "unknown", "without",
    )
    for sentence in re.split(r"[.!?]\s", text):
        lowered = sentence.lower()
        for phrase in forbidden:
            if phrase in lowered:
                assert any(n in lowered for n in negations), (
                    phrase, sentence)


# ---------------------------------------------------------------------------
# Narrow re-verification defect regressions (11 Dec 2026).
# Token-wide identity fail-open, UNKNOWN fact beside plain
# retained, stance marker evasion, fraction/count mismatch.
# ---------------------------------------------------------------------------

def _mc_token_wide_report(identity_marker):
    report = _report()
    coverage = {
        "pools_measured": 9, "pools_discovered": 10,
        "gate_passed": True,
    }
    if identity_marker != "missing":
        coverage["identity_verified"] = identity_marker
    report["manipulation_cost"] = {
        "status": "ok",
        "coverage": coverage,
        "token_wide": {"status": "stated",
                       "statement": "Token-wide cost is $4,774."},
        "cost_estimates": [{
            "target_impact_pct": "10", "method": "interpolated",
            "capital_usd": "4774.14",
            "bracketing_tiers_usd": ["2500", "10000"]}],
    }
    return report


def test_mc_token_wide_requires_identity_verified_true():
    # 9/10 coverage passes the gate numerically; identity
    # missing, None or False must still fail closed.
    for identity in ("missing", None, False):
        challenge = _by_id(build_adversarial_review(
            _mc_token_wide_report(identity)))["manipulation_cost"]
        assert challenge["outcome"] == "did_not_survive", identity
        assert "identity verified" in challenge[
            "evidence_in_record"]
    # Positive control: positively verified identity at gate
    # coverage survives (scoped, with unmeasured pool open).
    challenge = _by_id(build_adversarial_review(
        _mc_token_wide_report(True)))["manipulation_cost"]
    assert challenge["outcome"] == "survived"
    assert challenge["open_items"]


def test_depth_token_wide_identity_false_does_not_survive():
    for identity, expected in (
        (False, "did_not_survive"),
        # Matching executable_liquidity's gate logic, only an
        # explicit False voids the coverage fraction.
        (None, "survived"),
        ("missing", "survived"),
        (True, "survived"),
    ):
        report = _all_surviving_report()
        coverage = report["executable_liquidity"]["coverage"]
        coverage["token_wide_claim_allowed"] = True
        if identity != "missing":
            coverage["identity_verified"] = identity
        report["executable_liquidity"]["token_wide"] = {
            "statement": "Market-wide depth is deep."}
        depth = _by_id(build_adversarial_review(report))[
            "executable_depth"]
        assert depth["outcome"] == expected, identity


def test_unknown_risk_fact_beside_all_surviving_stays_open():
    report = _all_surviving_report()
    report["risk_facts"].append(
        {"id": "mint_authority", "classification": "UNKNOWN"})
    review = build_adversarial_review(report)
    assessment = _by_id(review)["assessment"]
    assert assessment["outcome"] == "survived"
    assert any("mint_authority" in item
               for item in assessment["open_items"])
    assert review["summary"]["did_not_survive"] == 0
    assert review["conclusion_disposition"] == (
        "retained_with_open_challenges")
    assert "mint_authority" in review[
        "conclusion_disposition_reason"]
    assert "no material unknown is left open" not in review[
        "conclusion_disposition_reason"]


def test_stance_marker_evasions_do_not_survive():
    for stance in (
        "safe  to trade",          # double space
        "safe\tto\ntrade",         # tab / newline
        "totally safe",
        "no risk here",
        "green light, buy it",
    ):
        report = _all_surviving_report()
        report["conclusion"]["stance"] = stance
        assessment = _by_id(build_adversarial_review(report))[
            "assessment"]
        assert assessment["outcome"] == "did_not_survive", stance


def test_mc_fraction_pct_contradicting_counts_flagged_open():
    report = _report()
    report["manipulation_cost"] = {
        "status": "partial",
        "coverage": {
            "pools_measured": 1, "pools_discovered": 27,
            "fraction_pct": "90.00",
            "gate_passed": False, "identity_verified": True},
        "token_wide": {"status": "unknown", "statement": None},
        "cost_estimates": [{
            "target_impact_pct": "10", "method": "interpolated",
            "capital_usd": "4774.14",
            "bracketing_tiers_usd": ["2500", "10000"]}],
    }
    challenge = _by_id(build_adversarial_review(report))[
        "manipulation_cost"]
    # Flagged open, not a survival blocker on its own: the
    # gate is re-derived from the counts regardless.
    assert challenge["outcome"] == "survived"
    assert any("fraction_pct" in item
               for item in challenge["open_items"])

    report["manipulation_cost"]["coverage"][
        "fraction_pct"] = "3.70"
    challenge = _by_id(build_adversarial_review(report))[
        "manipulation_cost"]
    assert challenge["outcome"] == "survived"
    assert not any("fraction_pct" in item
                   for item in challenge["open_items"])
