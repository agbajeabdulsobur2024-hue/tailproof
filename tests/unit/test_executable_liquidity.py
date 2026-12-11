"""Ko-Rema executable-liquidity first slice.

Depth from stored Jupiter tiers only: linear interpolation
between tiers (D-2), lower bound beyond the largest tier, the
80% token-wide gate enforced in the builder (D-3), and coverage
capping market-scope confidence only (D-13). Fixtures use the
real field shapes and the verified demo-record tier figures
(7d9b7560: $500/1.00%, $2,500/2.97%, $10,000/9.66%, 1 of 27).
"""

from decimal import Decimal

from tailproof.executable_liquidity import (
    build_executable_liquidity,
    build_executable_liquidity_from_report,
    estimate_capital_for_impact,
    render_executable_liquidity_lines,
)

POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


def _tier(sell, impact, *, realised=None, gap=None, route=True,
          quoted="2026-12-10T18:27:58Z"):
    return {
        "sell_usd": str(sell),
        "realised_usd": realised,
        "slippage_pct": "1.25",
        "price_impact_pct": str(impact),
        "gap_bps": gap,
        "route_pool_addresses": [POOL] if route else ["OtherPool111"],
        "route_uses_measurable_pool": route,
        "quoted_at_utc": quoted,
    }


def _demo_executability():
    """Verified demo record 7d9b7560 tier figures (full precision)."""
    return {
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "pool": POOL,
        "status": "ok",
        "classification": "OBSERVED",
        "spot_price_usd": "0.00307334018175528",
        "spot_source": "coingecko",
        "tiers": [
            _tier(500, "1.0023550481104648", realised="493.77",
                  gap="-124.65967135816594"),
            _tier(2500, "2.9706588328016981", realised="2420.28",
                  gap="-318.87792309343995",
                  quoted="2026-12-10T18:27:59Z"),
            _tier(10000, "9.6633305624620997", realised="9016.17",
                  gap="-983.83140665888256",
                  quoted="2026-12-10T18:28:00Z"),
        ],
        "failed_tiers": [],
        "reason": None,
        "evidence_refs": ["evidence jupiter-quote-500.json sha256 abc"],
    }


def test_demo_record_depth_interpolated_and_lower_bound():
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=27)
    assert el["status"] == "ok"
    assert el["coverage"] == {
        "pools_measured": 1,
        "pools_discovered": 27,
        "fraction_pct": "3.70",
        "gate_pct": "80",
        "gate_passed": False,
        "identity_verified": None,
        "duplicate_pool_identities_removed": 0,
        "token_wide_claim_allowed": False,
        "gate_applies_to": (
            "token-wide manipulation-cost aggregation "
            "(separate capability), not liquidity coverage"
        ),
    }
    estimates = {e["target_impact_pct"]: e for e in el["depth_estimates"]}
    # 5% between the $2,500 and $10,000 tiers: proposal §13.1 $4,774.14.
    assert estimates["5"]["method"] == "interpolated"
    assert estimates["5"]["capital_usd"] == "4774.14"
    assert estimates["5"]["bracketing_tiers_usd"] == ["2500", "10000"]
    # 10% beyond the largest tier: lower bound only, no extrapolation
    # (never the hypothetical $10,377 linear extension).
    assert estimates["10"]["method"] == "lower_bound"
    assert estimates["10"]["capital_usd"] == "10000.00"
    assert "more than $10,000.00" in estimates["10"]["wording"]
    assert "10377" not in str(el) and "10,377" not in str(el)
    # Sensitivity is the observed smallest tier.
    assert el["sensitivity"]["sell_usd"] == "500"
    assert "1.00%" in el["sensitivity"]["wording"]
    # Frozen contract: tested size, expected output, impact,
    # timestamp on every tier; no price-agreement fields here.
    tier = el["tiers"][0]
    assert tier["tested_transaction_size_usd"] == "500"
    assert tier["expected_output_usd"] == "493.77"
    assert tier["data_timestamp_utc"] == "2026-12-10T18:27:58Z"
    assert "residual_bps" not in tier and "gap_bps" not in tier


def test_gate_below_80_no_token_wide_statement_can_render():
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=27)
    assert el["token_wide"]["status"] == "unknown"
    assert el["token_wide"]["statement"] is None
    text = "\n".join(render_executable_liquidity_lines(el))
    assert "Token-wide cost: UNKNOWN" in text
    assert "1 of 27" in text or "only pool of 27" in text
    assert "does not establish" in text
    # One pool is never presented as the whole market / total.
    assert "whole market" in text  # only inside the negation/scope
    assert "total liquidity" not in text.replace(
        "not total liquidity", "")


def test_gate_at_and_above_80_still_no_token_wide_liquidity_claim():
    # Direction 11 Dec: the 80% gate governs manipulation-cost
    # aggregation, not liquidity coverage. Even at 1 of 1 (100%)
    # this lane states no token-wide liquidity figure.
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=1)
    assert el["coverage"]["gate_passed"] is True
    assert el["coverage"]["token_wide_claim_allowed"] is False
    assert el["token_wide"]["statement"] is None
    assert "does not establish complete" in el["token_wide"]["reason"]
    # 1 of 2 = 50%: below gate, no statement.
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=2)
    assert el["coverage"]["gate_passed"] is False
    assert el["token_wide"]["statement"] is None
    # Unknown discovered count: gate cannot pass.
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=None)
    assert el["coverage"]["gate_passed"] is False
    assert el["token_wide"]["statement"] is None


def test_coverage_caps_market_scope_only_not_per_pool():
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=27)
    # D-13: 1/27 coverage caps market scope to limited; per-pool
    # reflects its own tier evidence (capped at moderate here
    # because price verification is a separate check).
    assert el["confidence"]["market_scope"]["level"] == "limited"
    assert el["confidence"]["per_pool"]["level"] == "moderate"
    assert "does not cap this per-pool" in (
        el["confidence"]["per_pool"]["basis"])


def test_interpolation_bounds_exact_below_and_beyond():
    tiers = [
        {"sell_usd": "500", "_sell": Decimal(500),
         "_impact": Decimal(1), "quoted_at_utc": "t1"},
        {"sell_usd": "2500", "_sell": Decimal(2500),
         "_impact": Decimal(3), "quoted_at_utc": "t2"},
    ]
    exact = estimate_capital_for_impact(tiers, Decimal(3))
    assert exact["method"] == "measured_tier"
    assert exact["capital_usd"] == "2500.00"
    between = estimate_capital_for_impact(tiers, Decimal(2))
    assert between["method"] == "interpolated"
    assert between["capital_usd"] == "1500.00"
    beyond = estimate_capital_for_impact(tiers, Decimal(10))
    assert beyond["method"] == "lower_bound"
    assert beyond["capital_usd"] == "2500.00"
    assert "not extrapolated" in beyond["wording"]
    below = estimate_capital_for_impact(tiers, Decimal("0.5"))
    assert below["method"] == "upper_bound"
    assert below["capital_usd"] == "500.00"
    assert estimate_capital_for_impact([], Decimal(5))["method"] == "unknown"


def test_route_bypassing_measured_pool_is_excluded():
    ex = _demo_executability()
    ex["tiers"][2]["route_uses_measurable_pool"] = False
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert el["status"] == "partial"
    assert len(el["excluded_tiers"]) == 1
    estimates = {e["target_impact_pct"]: e for e in el["depth_estimates"]}
    # Without the $10,000 tier the curve ends at $2,500: both
    # targets are lower bounds, never interpolated through a
    # quote that bypassed the pool.
    assert estimates["5"]["method"] == "lower_bound"
    assert estimates["5"]["capital_usd"] == "2500.00"


def test_unknown_when_no_tiers():
    el = build_executable_liquidity(
        {"pool": POOL, "status": "unknown", "tiers": [],
         "reason": "no measurable pool", "failed_tiers": []},
        pools_discovered=27)
    assert el["status"] == "unknown"
    assert el["classification"] == "UNKNOWN"
    assert el["sensitivity"] is None
    assert el["coverage"]["pools_measured"] == 0
    assert el["token_wide"]["statement"] is None
    assert all(
        e["method"] == "unknown" for e in el["depth_estimates"])


def test_non_monotonic_curve_states_no_estimate():
    ex = _demo_executability()
    ex["tiers"][1]["price_impact_pct"] = "0.5"
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert all(
        e["method"] == "unknown" for e in el["depth_estimates"])


def test_derive_from_stored_report_dict():
    report = {
        "identity": {"pools": [{"address": POOL}]
                     + [{"address": f"p{i}"} for i in range(26)]},
        "executability": _demo_executability(),
    }
    el = build_executable_liquidity_from_report(report)
    assert el["coverage"]["pools_discovered"] == 27
    assert el["coverage"]["pools_measured"] == 1
    # Stored report is not mutated.
    assert "executable_liquidity" not in report


def test_frozen_contract_pool_identity_and_reserves():
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=27,
        pool_record={
            "address": POOL, "dex": "pumpswap",
            "base_token_address": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
            "quote_token_address": "So11111111111111111111111111111111111111112",
            "measurable_candidate": True,
        },
        observation={
            "pool": POOL,
            "boundary_liquidity_usd": "131859.82",
            "classification": "EXACT",
            "horizon_iso": "2026-10-28T19:13:28Z",
            "current_liquidity": {
                "liquidity_usd": "199279.03",
                "observed_at_utc": "2026-12-10T18:27:58Z",
                "classification": "OBSERVED",
            },
        })
    assert el["pool_identity"]["dex"] == "pumpswap"
    assert el["pool_identity"]["base_asset"].startswith("9Pq7")
    assert el["pool_identity"]["quote_asset"].startswith("So11")
    assert el["reserves"]["status"] == "observed"
    assert el["reserves"]["current_liquidity_usd"] == "199279.03"
    assert "never substituted" in el["reserves"]["note"]
    text = "\n".join(render_executable_liquidity_lines(el))
    assert "Reserves beside depth" in text
    assert "base asset" in text


def test_unavailable_reserves_stated_not_zero():
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=27)
    assert el["reserves"]["status"] == "unavailable"
    assert el["reserves"]["current_liquidity_usd"] is None
    assert any("unavailable/unverified" in u for u in el["unresolved"])


def _observation(current):
    return {
        "pool": POOL,
        "boundary_liquidity_usd": "131859.82",
        "classification": "EXACT",
        "horizon_iso": "2026-10-28T19:13:28Z",
        "current_liquidity": current,
    }


def test_reserves_figure_without_timestamp_or_classification_unverified():
    # Defect 1: a figure alone is not an observation.
    for current in (
        {"liquidity_usd": "199279.03", "classification": "OBSERVED"},
        {"liquidity_usd": "199279.03",
         "observed_at_utc": "2026-12-10T18:27:58Z"},
        {"liquidity_usd": "199279.03",
         "observed_at_utc": "2026-12-10T18:27:58Z",
         "classification": "UNAVAILABLE"},
        {"liquidity_usd": "199279.03",
         "observed_at_utc": "not-a-time",
         "classification": "OBSERVED"},
    ):
        el = build_executable_liquidity(
            _demo_executability(), pools_discovered=27,
            observation=_observation(current))
        assert el["reserves"]["status"] == "unverified"
        assert "unavailable/unverified" in el["reserves"]["note"]
        assert any("unavailable/unverified" in u
                   for u in el["unresolved"])
        text = "\n".join(render_executable_liquidity_lines(el))
        assert "None" not in text
        assert "observed None" not in text
        assert "UNKNOWN (unavailable/unverified" in text
        # Depth figures are untouched by the reserves defect.
        estimates = {e["target_impact_pct"]: e
                     for e in el["depth_estimates"]}
        assert estimates["5"]["capital_usd"] == "4774.14"


def test_reserves_old_timestamp_discloses_misalignment_no_invented_threshold():
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=27,
        observation=_observation({
            "liquidity_usd": "199279.03",
            "observed_at_utc": "2026-12-09T18:27:58Z",
            "classification": "OBSERVED",
        }))
    # Coherent observation stays observed at its stated time, but
    # the 24h misalignment with the quotes is disclosed exactly;
    # no staleness verdict is invented.
    assert el["reserves"]["status"] == "observed"
    assert el["reserves"]["alignment_with_quotes"] == (
        "outside_quote_window")
    assert el["reserves"]["alignment_delta_seconds"] == -86400
    assert "86400 second(s) before" in el["reserves"]["note"]
    assert "no approved" in el["reserves"]["note"]
    assert any("not simultaneously" in u for u in el["unresolved"])
    text = "\n".join(render_executable_liquidity_lines(el))
    assert "None" not in text


def test_reserves_aligned_genuine_unchanged():
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=27,
        observation=_observation({
            "liquidity_usd": "199279.03",
            "observed_at_utc": "2026-12-10T18:27:58Z",
            "classification": "OBSERVED",
        }))
    assert el["reserves"]["status"] == "observed"
    assert el["reserves"]["alignment_with_quotes"] == (
        "aligned_with_quote_window")
    assert el["reserves"]["alignment_delta_seconds"] == 0
    assert not any("not simultaneously" in u for u in el["unresolved"])
    assert el["status"] == "ok"


def test_what_was_measured_reflects_usable_tier_count():
    # Defect 2 (wording): never a static "three".
    ex = _demo_executability()
    ex["tiers"] = ex["tiers"][:2]
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert "two usable exit sizes" in el["what_was_measured"]
    assert "three" not in el["what_was_measured"]
    ex["tiers"] = ex["tiers"][:1]
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert "one usable exit size" in el["what_was_measured"]
    el = build_executable_liquidity(
        {"pool": POOL, "tiers": [], "failed_tiers": []},
        pools_discovered=27)
    assert "No usable exit size" in el["what_was_measured"]


def test_nonmonotonic_curve_partial_and_limited_not_ok_moderate():
    # Defect 2 (status/confidence): both estimates unknown must
    # not sit beside status ok / per-pool moderate.
    ex = _demo_executability()
    ex["tiers"][1]["price_impact_pct"] = "0.5"
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert all(e["method"] == "unknown"
               for e in el["depth_estimates"])
    assert el["status"] == "partial"
    assert el["confidence"]["per_pool"]["level"] == "limited"
    assert "both depth estimates are unknown" in (
        el["confidence"]["per_pool"]["basis"])
    assert "no exit size for a 5% or 10%" in el["what_was_measured"]
    assert any("rising price-impact curve" in u
               for u in el["unresolved"])


def test_coverage_identity_dedupes_and_requires_measured_pool():
    # Defect 3: duplicates counted once; genuine 27 unchanged.
    addresses = [POOL] + [f"p{i}" for i in range(26)] + [POOL, "p0"]
    el = build_executable_liquidity(
        _demo_executability(), pools_discovered=len(addresses),
        discovered_pool_addresses=addresses)
    assert el["coverage"]["pools_discovered"] == 27
    assert el["coverage"]["fraction_pct"] == "3.70"
    assert el["coverage"]["identity_verified"] is True
    assert el["coverage"]["duplicate_pool_identities_removed"] == 2
    assert el["confidence"]["market_scope"]["level"] == "limited"
    assert el["confidence"]["per_pool"]["level"] == "moderate"
    assert el["status"] == "ok"


def test_coverage_malformed_list_without_measured_pool_fails_closed():
    # Defect 3: a 1-entry list not containing the measured pool
    # must not yield 1/1 gate_passed or inflated confidence.
    for addresses in (["SomeOtherPool"], [POOL, None], [POOL, ""],
                      [123], []):
        el = build_executable_liquidity(
            _demo_executability(),
            pools_discovered=len(addresses),
            discovered_pool_addresses=addresses)
        assert el["coverage"]["identity_verified"] is False
        assert el["coverage"]["fraction_pct"] is None
        assert el["coverage"]["gate_passed"] is False
        assert el["confidence"]["market_scope"]["level"] == "limited"
        assert el["status"] == "partial"
        assert el["token_wide"]["statement"] is None
        assert "coverage is unresolved" in el["scope_statement"]
        text = "\n".join(render_executable_liquidity_lines(el))
        assert "Coverage: unresolved" in text
        assert "None" not in text
    # Same through the stored-report path.
    report = {
        "identity": {"pools": [{"address": "SomeOtherPool"}]},
        "executability": _demo_executability(),
    }
    el = build_executable_liquidity_from_report(report)
    assert el["coverage"]["gate_passed"] is False
    assert el["coverage"]["fraction_pct"] is None


def test_missing_quote_timestamp_unresolved_partial_limited():
    # Defect 4a: unverified timing is stated and caps confidence.
    ex = _demo_executability()
    ex["tiers"][1]["quoted_at_utc"] = None
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert el["status"] == "partial"
    assert el["confidence"]["per_pool"]["level"] == "limited"
    assert "timing is unverified" in (
        el["confidence"]["per_pool"]["basis"])
    assert any("Quote timestamp missing" in u
               and "$2,500.00" in u for u in el["unresolved"])
    # Figures still derive from the tiers as observed.
    estimates = {e["target_impact_pct"]: e
                 for e in el["depth_estimates"]}
    assert estimates["5"]["capital_usd"] == "4774.14"
    text = "\n".join(render_executable_liquidity_lines(el))
    assert "None" not in text


def test_identical_duplicate_tier_deduplicated():
    # Defect 4b: identical evidence at one size counts once.
    ex = _demo_executability()
    ex["tiers"].append(dict(ex["tiers"][1]))
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert [t["sell_usd"] for t in el["tiers"]] == [
        "500", "2500", "10000"]
    assert len(el["duplicate_tiers"]) == 1
    assert "identical duplicate" in (
        el["duplicate_tiers"][0]["resolution"])
    assert el["status"] == "ok"
    estimates = {e["target_impact_pct"]: e
                 for e in el["depth_estimates"]}
    assert estimates["5"]["capital_usd"] == "4774.14"


def test_conflicting_duplicate_tier_invalidates_curve():
    # Defect 4b: conflicting evidence at one size — no
    # interpolation across the ambiguous duplicate.
    ex = _demo_executability()
    conflicting = dict(ex["tiers"][1])
    conflicting["price_impact_pct"] = "4.5"
    ex["tiers"].append(conflicting)
    el = build_executable_liquidity(ex, pools_discovered=27)
    assert el["status"] == "partial"
    assert el["confidence"]["per_pool"]["level"] == "limited"
    assert all(e["method"] == "unknown"
               and e["capital_usd"] is None
               for e in el["depth_estimates"])
    assert all("ambiguous" in e["wording"]
               for e in el["depth_estimates"])
    assert any("ambiguous" in u for u in el["unresolved"])
    assert el["token_wide"]["statement"] is None
