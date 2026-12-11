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
        "identity": {"pools": [{"address": f"p{i}"} for i in range(27)]},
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
