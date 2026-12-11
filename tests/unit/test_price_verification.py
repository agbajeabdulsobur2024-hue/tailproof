"""Tests for Ko-Rema Lane A price verification.

Synthetic fixtures plus the two genuine stored records' tier
values (demo ``7d9b7560…`` with its request-log spot time, fresh
``c703e259…`` whose stored record carries no spot observation
time). Synthetic tests prove behaviour, not live-market validity.
"""

from __future__ import annotations

import json

from tailproof.disagreement import (
    OUTCOME_AGREE,
    OUTCOME_BOTH_UNMEASURED,
    OUTCOME_DISAGREE,
    OUTCOME_ONE_SIDE_UNMEASURED,
    detect_disagreements,
    price_verification_records,
    render_disagreement_section,
)

POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SPOT_AT = "2026-12-10T18:27:48Z"


def _tier(sell="500", price="0.99", impact="0.0",
          quoted="2026-12-10T18:27:58Z", route=None, uses=True):
    return {
        "sell_usd": sell,
        "jupiter_price_usd": price,
        "gap_bps": "0",
        "price_impact_pct": impact,
        "quoted_at_utc": quoted,
        "route_pool_addresses": [POOL] if route is None else route,
        "route_uses_measurable_pool": uses,
    }


def _exec(tiers, spot="1.0", pool=POOL, reason=None):
    return {
        "pool": pool, "status": "ok", "spot_price_usd": spot,
        "spot_source": "coingecko", "tiers": tiers,
        "reason": reason,
    }


def _one(tier=None, spot="1.0", spot_at=SPOT_AT, **kwargs):
    records = price_verification_records(
        _exec([tier or _tier()], spot=spot),
        spot_observed_at_utc=spot_at, **kwargs,
    )
    assert len(records) == 1
    return records[0]


def test_agree_within_materiality_and_contract_fields():
    record = _one()
    assert record["outcome"] == OUTCOME_AGREE
    assert record["classification"] is None
    v = record["price_verification"]
    # Frozen contract + seven fields all present.
    for field in (
        "pool", "market_identity", "sources", "observed_prices_usd",
        "observed_at_utc", "difference", "comparable", "equivalence",
        "materiality", "resolution_status", "confidence",
        "pools_sources", "prices_compared", "equivalent",
        "exceeds_materiality",
    ):
        assert field in v, field
    assert v["difference"]["gap_bps"] == "-100.00"
    assert v["difference"]["residual_bps"] == "-100.00"
    assert v["materiality"]["band"] == "below_materiality"
    assert v["exceeds_materiality"] is False
    assert v["resolution_status"] == "resolved"
    assert v["observed_at_utc"]["gap_seconds"] == 10
    assert v["observed_at_utc"]["within_window"] is True
    assert v["sources"]["independence"] == "independent"
    assert "corroboration" in v["sources"]["independence_note"]
    assert "does not establish" in record["note"]
    assert "liquidity" in record["note"]


def test_impact_adjusted_residual_removes_sale_impact():
    # Raw gap -124.66 bps, impact 100.24 bps -> residual -24.42.
    record = _one(
        _tier(price="0.987534", impact="1.0024"), spot="1.0",
    )
    v = record["price_verification"]
    assert v["difference"]["gap_bps"] == "-124.66"
    assert v["difference"]["impact_bps"] == "+100.24"
    assert v["difference"]["residual_bps"] == "-24.42"
    assert record["outcome"] == OUTCOME_AGREE


def test_material_band_above_100_bps_is_disagreement_unknown():
    record = _one(_tier(price="0.9899"))  # -101 bps
    assert record["outcome"] == OUTCOME_DISAGREE
    assert record["classification"] == "UNKNOWN"
    v = record["price_verification"]
    assert v["materiality"]["band"] == "material"
    assert v["exceeds_materiality"] is True
    assert v["resolution_status"] == "unresolved"
    assert v["confidence"] == "low"
    assert "not, by itself, evidence of" in record["note"]
    assert "manipulation" in record["note"]  # negated, never labelled
    assert "suspicious" not in json.dumps(record).lower()


def test_large_band_above_500_and_material_movement_10pct():
    record = _one(_tier(price="0.94"))  # -600 bps: large, <10%
    v = record["price_verification"]
    assert v["materiality"]["band"] == "large"
    assert v["materiality"]["material_movement"] is False
    record = _one(_tier(price="0.89"))  # -1100 bps: >=10%
    v = record["price_verification"]
    assert v["materiality"]["band"] == "large"
    assert v["materiality"]["material_movement"] is True
    assert v["materiality"]["material_movement_threshold_pct"] == "10"
    assert "10% material-movement" in record["note"]


def test_exact_band_edges_are_not_above_threshold():
    assert _one(_tier(price="0.99"))["outcome"] == OUTCOME_AGREE
    record = _one(_tier(price="0.95"))  # exactly -500: material
    assert record["price_verification"]["materiality"]["band"] == "material"


def test_outside_60s_window_is_not_simultaneous_or_disagreement():
    record = _one(_tier(
        price="0.90", quoted="2026-12-10T18:29:30Z",
    ))
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    v = record["price_verification"]
    assert v["comparable"] is False
    assert v["observed_at_utc"]["within_window"] is False
    assert v["resolution_status"] == "insufficient_evidence"
    assert "not presented as" in json.dumps(v)
    # Exactly 60 seconds is within the window.
    record = _one(_tier(quoted="2026-12-10T18:28:48Z"))
    assert record["price_verification"]["comparable"] is True


def test_missing_spot_time_never_substituted():
    record = _one(spot_at=None)
    v = record["price_verification"]
    assert v["comparable"] is False
    assert v["observed_at_utc"]["spot"] is None
    assert "never substituted" in json.dumps(v)
    assert record["outcome"] != OUTCOME_DISAGREE


def test_missing_impact_route_and_decimals_void_comparison():
    record = _one(_tier(impact=None))
    assert record["price_verification"]["comparable"] is False
    record = _one(_tier(route=["OtherPool1111111111111111111111111111111"]))
    assert record["price_verification"]["comparable"] is False
    record = _one(_tier(route=[POOL, "OtherPool111111111111111111111111111"]))
    assert record["price_verification"]["comparable"] is False
    record = _one(decimals_disagree=True)
    assert record["price_verification"]["comparable"] is False
    assert "decimals" in json.dumps(record["price_verification"])


def test_missing_and_zero_prices_are_data_quality_not_disagreement():
    for spot, price in ((None, "0.99"), ("0", "0.99"),
                        ("1.0", "0"), ("1.0", None)):
        record = _one(_tier(price=price), spot=spot)
        assert record["outcome"] != OUTCOME_DISAGREE
        assert record["price_verification"]["comparable"] is False


def test_no_simulation_and_no_tiers_are_visible_unmeasured():
    records = price_verification_records(None)
    assert records[0]["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert records[0]["classification"] == "UNKNOWN"
    records = price_verification_records(
        _exec([], reason="no measurable pool"),
    )
    assert records[0]["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert "no measurable pool" in json.dumps(records[0])


def test_detect_appends_price_pairs_after_existing_five():
    records = detect_disagreements(
        generated_at="2026-12-10T18:28:00Z",
        executability=_exec([_tier(), _tier(sell="2500")]),
        spot_observed_at_utc=SPOT_AT,
    )
    assert [r["pair_id"] for r in records[:5]] == [
        "token_decimals", "mint_authority", "freeze_authority",
        "pool_set", "pool_coverage",
    ]
    assert [r["pair_id"] for r in records[5:]] == [
        "pool_price_spot_vs_execution:500",
        "pool_price_spot_vs_execution:2500",
    ]


def test_render_shows_residual_band_and_resolution():
    lines, records = render_disagreement_section([_one()])
    text = "\n".join(lines)
    assert "impact-adjusted residual -100.00 bps" in text
    assert "resolution resolved" in text
    assert records[0]["price_verification"]["comparable"] is True
    for forbidden in ("risk score", "safety score", "safe", "scam"):
        assert forbidden not in text.lower()


# -- regression: non-finite / absurd magnitude, D-1 gating ------------
# Independent verification narrow FAIL (11 Dec 2026): NaN/Infinity
# inputs crashed report generation via InvalidOperation, and the
# D-1 material-movement flag fired on non-comparable pairs.

def test_non_finite_and_absurd_magnitude_inputs_are_unmeasured():
    bad = ["NaN", "Infinity", "-Infinity", "1e999", "-1e999",
           float("nan"), float("inf"), float("-inf")]
    for value in bad:
        # In each parsed position: spot, execution price, impact.
        for record in (
            _one(spot=value),
            _one(_tier(price=value)),
            _one(_tier(impact=value)),
        ):
            v = record["price_verification"]
            assert record["outcome"] != OUTCOME_DISAGREE
            assert v["comparable"] is False
            assert v["resolution_status"] == "insufficient_evidence"
            assert v["materiality"]["band"] == "not_assessed"
            assert v["materiality"]["material_movement"] is False
            # Report generation must not crash on the record.
            lines, records = render_disagreement_section([record])
            assert "not assessed (non-comparable)" in "\n".join(lines)
            json.dumps(records)


def test_tiny_spot_ratio_residual_formats_without_quantize_crash():
    # In-bound inputs can still yield a residual whose integer
    # part exceeds the Decimal context (ratio vs a tiny spot);
    # formatting it must not raise InvalidOperation.
    record = _one(_tier(price="1.0"), spot="1e-100")
    v = record["price_verification"]
    assert v["difference"]["residual_bps"].endswith("E+104")
    lines, _ = render_disagreement_section([record])
    assert "E+104" in "\n".join(lines)


def test_non_comparable_pair_over_10pct_never_flags_material_movement():
    # -2000 bps raw residual (>=10%), but outside the 60s window,
    # so the pair is non-comparable: no D-1 flag, no assessed
    # residual in §11, no disagreement finding.
    record = _one(_tier(
        price="0.80", quoted="2026-12-10T18:29:30Z",
    ))
    v = record["price_verification"]
    assert v["comparable"] is False
    assert v["difference"]["residual_bps"] == "-2000.00"
    assert v["materiality"]["material_movement"] is False
    assert v["materiality"]["band"] == "not_assessed"
    assert v["exceeds_materiality"] is False
    assert record["outcome"] != OUTCOME_DISAGREE
    assert "material-movement" not in record["note"]
    lines, _ = render_disagreement_section([record])
    text = "\n".join(lines)
    assert "impact-adjusted residual not assessed (non-comparable)" in text
    assert "-2000.00 bps" not in text
    # The same movement on a comparable pair still flags (D-1
    # itself is unchanged).
    comparable = _one(_tier(price="0.80"))
    assert comparable["price_verification"]["materiality"][
        "material_movement"
    ] is True


# -- genuine stored records -------------------------------------------
# Demo 7d9b7560e66d43beaeb0bc0062ca3cdb tier values verbatim from
# the stored record; spot time is the request-log get_pool time
# recorded in the methodology proposal (18:27:48Z).
DEMO_SPOT = (
    "0.00307334018175528405107816932683334748247415869469596049519579104"
)
DEMO_TIERS = [
    _tier("500", "0.003035028024052338081134088236",
          "1.002355048110464758484086200", "2026-12-10T18:27:58Z"),
    _tier("2500", "0.002975338148343510029662947271",
          "2.970658832801698110899694720", "2026-12-10T18:27:59Z"),
    _tier("10000", "0.002770975322339527361783331181",
          "9.663330562462099745674697560", "2026-12-10T18:28:00Z"),
]


def test_genuine_demo_record_residuals_agree():
    records = price_verification_records(
        _exec(DEMO_TIERS, spot=DEMO_SPOT),
        spot_observed_at_utc=SPOT_AT,
    )
    residuals = [
        r["price_verification"]["difference"]["residual_bps"]
        for r in records
    ]
    assert residuals == ["-24.42", "-21.81", "-17.50"]
    assert all(r["outcome"] == OUTCOME_AGREE for r in records)
    assert [
        r["price_verification"]["observed_at_utc"]["gap_seconds"]
        for r in records
    ] == [10, 11, 12]


def test_genuine_fresh_record_without_spot_time_is_insufficient():
    # Fresh c703e25958af4d3694510ac5d7411b3a: stored record has
    # tiers but no spot observation time, so equivalence cannot
    # be established from the stored record alone — honestly
    # insufficient, never manufactured from generated_at.
    tiers = [
        _tier("500", "0.002640210272518755027180732235",
              "0.6278979222499754734086379700", "2026-12-11T07:53:52Z"),
        _tier("2500", "0.002583414925078576862106866579",
              "2.769331257423239045083939590", "2026-12-11T07:53:53Z"),
        _tier("10000", "0.002390205859238941562110255234",
              "10.00704913902547879149259943", "2026-12-11T07:53:54Z"),
    ]
    records = price_verification_records(
        _exec(tiers, spot=(
            "0.00265719717768970104007958600340683717450376812868974577077439906"
        )),
        spot_observed_at_utc=None,
    )
    assert all(
        r["price_verification"]["resolution_status"]
        == "insufficient_evidence" for r in records
    )
    # Residuals are still computed and shown, unassessed.
    assert [
        r["price_verification"]["difference"]["residual_bps"]
        for r in records
    ] == ["-1.14", "-0.74", "-4.08"]
