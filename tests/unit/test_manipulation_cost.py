"""Ko-Rema manipulation-cost report section.

Golden figures are the two genuine stored records, recomputed
independently from their full-precision stored tiers:
demo 7d9b7560 (residuals -24.42/-21.81/-17.50 bps, 5%
$4,774.14 interpolated, 10% lower bound >$10,000) and fresh
c703e259 (5% $4,811.50, 10% $9,992.70, both interpolated;
residuals -1.14/-0.74/-4.08 bps). Both 1 of 27 pools, so the
token-wide cost is UNKNOWN under the D-3 80% gate.
"""

import copy

from tailproof.manipulation_cost import (
    build_manipulation_cost,
    build_manipulation_cost_from_report,
    render_manipulation_cost_lines,
)

POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SPOT_DEMO = "2026-12-10T18:27:48Z"
SPOT_FRESH = "2026-12-11T07:53:32Z"


def _tier(sell, impact, *, realised, gap, jupiter, quoted, route=True):
    return {
        "sell_usd": str(sell),
        "realised_usd": realised,
        "slippage_pct": "1.25",
        "price_impact_pct": impact,
        "gap_bps": gap,
        "jupiter_price_usd": jupiter,
        "route_pool_addresses": [POOL] if route else ["OtherPool111"],
        "route_uses_measurable_pool": route,
        "quoted_at_utc": quoted,
    }


def _demo():
    return {
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "pool": POOL,
        "status": "ok",
        "classification": "OBSERVED",
        "spot_price_usd": "0.00307334018175528405107816932683334748247415869469596049519579104",
        "spot_source": "coingecko",
        "tiers": [
            _tier(500, "1.002355048110464758484086200",
                  realised="493.7670164310193271078783721",
                  gap="-124.6596713581659438992452036",
                  jupiter="0.003035028024052338081134088236",
                  quoted="2026-12-10T18:27:58Z"),
            _tier(2500, "2.970658832801698110899694720",
                  realised="2420.280519224358925105484994",
                  gap="-318.8779230934399463405233472",
                  jupiter="0.002975338148343510029662947271",
                  quoted="2026-12-10T18:27:59Z"),
            _tier(10000, "9.663330562462099745674697560",
                  realised="9016.168593340932727365306260",
                  gap="-983.8314066588825568571599743",
                  jupiter="0.002770975322339527361783331181",
                  quoted="2026-12-10T18:28:00Z"),
        ],
        "failed_tiers": [],
        "reason": None,
        "evidence_refs": ["evidence jupiter-quote-500.json sha256 abc"],
    }


def _fresh():
    return {
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "pool": POOL,
        "status": "ok",
        "classification": "OBSERVED",
        "spot_price_usd": "0.00265719717768970104007958600340683717450376812868974577077439906",
        "spot_source": "coingecko",
        "tiers": [
            _tier(500, "0.6278979222499754734086379700",
                  realised="496.8036046926544469426618424",
                  gap="-63.92790611690800605182040813",
                  jupiter="0.002640210272518755027180732235",
                  quoted="2026-12-11T07:53:52Z"),
            _tier(2500, "2.769331257423239045083939590",
                  realised="2430.582633053239094272148795",
                  gap="-277.6694677783533032114608777",
                  jupiter="0.002583414925078576862106866579",
                  quoted="2026-12-11T07:53:53Z"),
            _tier(10000, "10.00704913902547879149259943",
                  realised="8995.214503866340542926173284",
                  gap="-1004.785496132789688701991198",
                  jupiter="0.002390205859238941562110255234",
                  quoted="2026-12-11T07:53:54Z"),
        ],
        "failed_tiers": [],
        "reason": None,
        "evidence_refs": [],
    }


def _build(ex, *, discovered=27, addresses=None, spot=SPOT_DEMO, **kw):
    if addresses is None:
        addresses = [POOL] + [f"pool{i}" for i in range(discovered - 1)]
    return build_manipulation_cost(
        ex, pools_discovered=discovered,
        discovered_pool_addresses=addresses,
        spot_observed_at_utc=spot, **kw)


def _estimates(mc):
    return {e["target_impact_pct"]: e for e in mc["cost_estimates"]}


def test_demo_record_golden_figures():
    mc = _build(_demo())
    assert mc["status"] == "ok"
    assert mc["finding_kind"] == "vulnerability"
    assert mc["demonstrated_manipulation"] == "not_established"
    estimates = _estimates(mc)
    assert estimates["5"]["method"] == "interpolated"
    assert estimates["5"]["capital_usd"] == "4774.14"
    assert estimates["10"]["method"] == "lower_bound"
    assert estimates["10"]["capital_usd"] == "10000.00"
    assert "more than $10,000.00" in estimates["10"]["wording"]
    assert "not extrapolated" in estimates["10"]["wording"]
    # The hypothetical linear extension is never presented.
    assert "10377" not in str(mc) and "10,377" not in str(mc)
    residuals = mc["residuals"]
    assert [r["residual_bps"] for r in residuals] == [
        "-24.42", "-21.81", "-17.50"]
    assert [r["observed_gap_bps"] for r in residuals] == [
        "-124.66", "-318.88", "-983.83"]
    assert all(r["comparable"] for r in residuals)
    assert [r["gap_seconds"] for r in residuals] == [10, 11, 12]
    # D-13: coverage caps market scope only.
    assert mc["confidence"]["per_pool"]["level"] == "substantial"
    assert mc["confidence"]["market_scope"]["level"] == "limited"
    # D-3: 1/27 token-wide UNKNOWN, no statement to render.
    assert mc["coverage"]["gate_passed"] is False
    assert mc["coverage"]["token_wide_claim_allowed"] is False
    assert mc["token_wide"]["status"] == "unknown"
    assert mc["token_wide"]["statement"] is None
    assert "1 of 27" in mc["token_wide"]["reason"]
    # Workings shown for independent checking; measured vs
    # modelled distinguished; each figure keeps its scenario.
    assert "Calculation (modelled)" in estimates["5"]["workings"]
    assert "$4,774.14" in estimates["5"]["workings"]
    assert "below the 10% target" in estimates["10"]["workings"]
    assert any("5% estimate is not the" in a
               for a in mc["assumptions"])
    assert any("reserves are not executable" in a
               for a in mc["assumptions"])
    assert [o["sell_usd"] for o in mc["observations"]] == [
        "500", "2500", "10000"]
    text = "\n".join(render_manipulation_cost_lines(mc))
    # Scope and coverage before any figure.
    assert text.index("only pool of 27") < text.index("$4,774.14")
    assert "Token-wide cost: UNKNOWN" in text
    assert "not demonstrated manipulation" in text


def test_fresh_record_golden_figures_interpolated_10():
    mc = _build(_fresh(), spot=SPOT_FRESH)
    estimates = _estimates(mc)
    assert estimates["5"]["capital_usd"] == "4811.50"
    assert estimates["10"]["method"] == "interpolated"
    assert estimates["10"]["capital_usd"] == "9992.70"
    assert "about $9,992.70" in estimates["10"]["wording"]
    assert [r["residual_bps"] for r in mc["residuals"]] == [
        "-1.14", "-0.74", "-4.08"]
    assert mc["token_wide"]["statement"] is None


def test_gate_passes_only_at_full_verified_coverage():
    # 1 of 1 discovered pool measured: gate passes, token-wide
    # statement is the cheapest (only) measured pool bound.
    mc = _build(_demo(), discovered=1, addresses=[POOL])
    assert mc["coverage"]["gate_passed"] is True
    assert mc["token_wide"]["status"] == "stated"
    assert "more than $10,000.00" in mc["token_wide"]["statement"]
    assert "1 of 1" in mc["token_wide"]["statement"]
    assert "never summed" in mc["token_wide"]["statement"]


def test_malformed_coverage_never_passes_gate():
    # Measured pool absent from the discovered list.
    mc = _build(_demo(), discovered=1, addresses=["SomeOtherPool"])
    assert mc["coverage"]["identity_verified"] is False
    assert mc["coverage"]["gate_passed"] is False
    assert mc["token_wide"]["statement"] is None
    assert mc["confidence"]["market_scope"]["level"] == "limited"
    # Malformed entries in the list.
    mc = _build(_demo(), discovered=1, addresses=[POOL, None, 42])
    assert mc["coverage"]["gate_passed"] is False
    assert mc["token_wide"]["statement"] is None
    # Discovered count not established.
    mc = build_manipulation_cost(
        _demo(), pools_discovered=None, spot_observed_at_utc=SPOT_DEMO)
    assert mc["coverage"]["gate_passed"] is False
    assert mc["token_wide"]["statement"] is None
    # Boolean / string counts are not counts.
    for bad in (True, "1", -1):
        mc = build_manipulation_cost(
            _demo(), pools_discovered=bad,
            spot_observed_at_utc=SPOT_DEMO)
        assert mc["token_wide"]["statement"] is None


def test_material_disagreement_blocks_cost():
    ex = _demo()
    # Jupiter price ~5% below spot beyond impact: residual
    # far past the 100 bps materiality threshold.
    for tier in ex["tiers"]:
        tier["jupiter_price_usd"] = "0.002700000000000000000000000000"
    mc = _build(ex)
    assert mc["price_verification"]["disputed"] is True
    assert mc["finding_kind"] == "insufficient_evidence"
    assert mc["sensitivity"] is None
    for estimate in mc["cost_estimates"]:
        assert estimate["method"] == "unknown"
        assert estimate["capital_usd"] is None
        assert "disputed price" in estimate["wording"]
    assert mc["confidence"]["per_pool"]["level"] == "limited"
    assert mc["token_wide"]["statement"] is None
    # Disagreement is never labelled manipulation.
    text = "\n".join(render_manipulation_cost_lines(mc))
    assert "unexplained" in text
    assert "not, by itself, evidence of manipulation" in text


def test_noncomparable_residuals_not_assessed_cost_stands_capped():
    # No spot observation time: equivalence unestablished,
    # residuals masked, per-pool confidence capped moderate.
    mc = _build(_demo(), spot=None)
    assert all(not r["comparable"] for r in mc["residuals"])
    assert all(r["residual_bps"] is None for r in mc["residuals"])
    assert mc["finding_kind"] == "vulnerability"
    assert mc["confidence"]["per_pool"]["level"] == "moderate"
    text = "\n".join(render_manipulation_cost_lines(mc))
    assert "not assessed (non-comparable)" in text


def test_wording_never_demonstrates_manipulation_from_cost():
    for mc in (_build(_demo()), _build(_fresh(), spot=SPOT_FRESH),
               _build(None), _build({"pool": POOL, "tiers": []})):
        assert mc["demonstrated_manipulation"] == "not_established"
        assert mc["finding_kind"] in (
            "vulnerability", "insufficient_evidence")
        text = "\n".join(render_manipulation_cost_lines(mc))
        assert "manipulation occurred" not in text.replace(
            "establishes that manipulation occurred", "").replace(
            "demonstration that manipulation occurred", "")
        assert "Nothing in this check establishes" in text


def test_no_tiers_insufficient_evidence():
    mc = _build({"pool": POOL, "status": "unknown", "tiers": [],
                 "reason": "no measurable pool", "failed_tiers": []})
    assert mc["status"] == "unknown"
    assert mc["finding_kind"] == "insufficient_evidence"
    assert all(e["capital_usd"] is None for e in mc["cost_estimates"])
    assert "UNKNOWN" in mc["scope_statement"]


def test_malformed_and_nonfinite_inputs_fail_closed():
    for bad in ("NaN", "Infinity", "-Infinity", "1e999", "abc", None,
                True, {"x": 1}):
        ex = _demo()
        ex["tiers"][2]["price_impact_pct"] = bad
        mc = _build(ex)  # never crashes
        # The absurd tier is excluded by name; no figure rests
        # on it and nothing is extrapolated from it.
        assert mc["excluded_tiers"], bad
        assert "10377" not in str(mc)
    ex = _demo()
    ex["tiers"][0]["sell_usd"] = "1e999"
    ex["spot_price_usd"] = "Infinity"
    mc = _build(ex)
    assert mc["reference_price_usd"] is None
    # Wholly malformed executability shapes.
    for bad_ex in (None, "x", 42, {"tiers": "x"}, {"tiers": [None, 1]}):
        mc = build_manipulation_cost(bad_ex, pools_discovered=27)
        assert mc["finding_kind"] == "insufficient_evidence"
        assert mc["token_wide"]["statement"] is None


def test_excluded_and_failed_tiers_named():
    ex = _demo()
    ex["tiers"][0]["route_uses_measurable_pool"] = False
    ex["tiers"][0]["route_pool_addresses"] = ["OtherPool111"]
    ex["failed_tiers"] = [{"sell_usd": "500", "reason": "quote failed"}]
    mc = _build(ex)
    assert mc["excluded_tiers"]
    assert mc["failed_tiers"][0]["reason"] == "quote failed"
    assert any("excluded" in u for u in mc["unresolved"])
    assert mc["confidence"]["per_pool"]["level"] in (
        "moderate", "limited")


def test_from_report_serve_time_derivation_and_no_mutation():
    report = {
        "identity": {"pools": [{"address": POOL}]
                     + [{"address": f"p{i}"} for i in range(26)]},
        "executability": _demo(),
        "disagreements": [
            {"pair_id": "token_decimals", "outcome": "agree"}],
        "liquidity_observations": [],
    }
    before = copy.deepcopy(report)
    records = [{
        "endpoint": f"/onchain/networks/solana/pools/{POOL}",
        "outcome": "success", "timestamp": SPOT_DEMO,
    }, {
        # A later read must not manufacture simultaneity.
        "endpoint": f"/onchain/networks/solana/pools/{POOL}",
        "outcome": "success", "timestamp": "2026-12-10T19:00:00Z",
    }]
    mc = build_manipulation_cost_from_report(
        report, coingecko_request_records=records)
    assert _estimates(mc)["5"]["capital_usd"] == "4774.14"
    assert [r["residual_bps"] for r in mc["residuals"]] == [
        "-24.42", "-21.81", "-17.50"]
    assert report == before
    assert "manipulation_cost" not in report


def test_from_report_reuses_stored_price_pairs():
    from tailproof.disagreement import price_verification_records
    report = {
        "identity": {"pools": [{"address": POOL}]
                     + [{"address": f"p{i}"} for i in range(26)]},
        "executability": _demo(),
        "disagreements": price_verification_records(
            _demo(), spot_observed_at_utc=SPOT_DEMO),
    }
    mc = build_manipulation_cost_from_report(report)
    assert [r["residual_bps"] for r in mc["residuals"]] == [
        "-24.42", "-21.81", "-17.50"]
    assert mc["confidence"]["per_pool"]["level"] == "substantial"


def test_gate_unverified_identity_never_passes():
    # D1 regression: no discovered-pool list supplied means
    # identity is unverified (None) — the D-3 gate must not
    # pass and no token-wide figure may be stated, even at
    # a claimed 1 of 1 coverage.
    mc = build_manipulation_cost(
        _demo(), pools_discovered=1, spot_observed_at_utc=SPOT_DEMO)
    assert mc["coverage"]["identity_verified"] is None
    assert mc["coverage"]["gate_passed"] is False
    assert mc["coverage"]["token_wide_claim_allowed"] is False
    assert mc["token_wide"]["status"] == "unknown"
    assert mc["token_wide"]["statement"] is None
    assert mc["status"] != "ok"
    text = "\n".join(render_manipulation_cost_lines(mc))
    assert "Token-wide cost: UNKNOWN" in text
    assert "Coverage: unresolved" in text


def test_malformed_container_shapes_fail_closed():
    # D2 regression: every malformed container shape returns an
    # honest, JSON-serialisable section — never a crash.
    import json as _json

    base_report = {
        "identity": {"pools": [{"address": POOL}]
                     + [{"address": f"p{i}"} for i in range(26)]},
        "executability": _demo(),
        "disagreements": [],
        "liquidity_observations": [],
    }
    shapes = []
    report = copy.deepcopy(base_report)
    report["identity"]["pools"] = 42
    shapes.append(report)
    report = copy.deepcopy(base_report)
    report["liquidity_observations"] = 42
    shapes.append(report)
    report = copy.deepcopy(base_report)
    report["disagreements"] = [{
        "pair_id": "pool_price_spot_vs_execution:500",
        "outcome": "agree",
        "price_verification": {
            "tier_usd": "500", "comparable": True,
            "equivalence": "oops",
            "difference": {"gap_bps": "-124.66",
                           "impact_bps": "+100.24",
                           "residual_bps": "-24.42"},
            "materiality": {"band": "below_materiality",
                            "exceeds_materiality": False},
            "observed_at_utc": {"spot": SPOT_DEMO,
                                "execution": "2026-12-10T18:27:58Z",
                                "gap_seconds": 10},
            "resolution_status": "resolved",
        },
    }]
    shapes.append(report)
    for report in shapes:
        mc = build_manipulation_cost_from_report(report)
        _json.dumps(mc)
        assert mc["token_wide"]["statement"] is None
        assert mc["finding_kind"] in (
            "vulnerability", "insufficient_evidence")

    ex = _demo()
    ex["evidence_refs"] = 42
    mc = _build(ex)
    _json.dumps(mc)
    assert mc["evidence_refs"] == []

    ex = _demo()
    ex["failed_tiers"] = 42
    mc = _build(ex)
    _json.dumps(mc)
    assert mc["failed_tiers"] == []

    mc = build_manipulation_cost(
        _demo(), pools_discovered=27,
        discovered_pool_addresses=42,
        spot_observed_at_utc=SPOT_DEMO)
    _json.dumps(mc)
    assert mc["coverage"]["gate_passed"] is False
    assert mc["token_wide"]["statement"] is None

    # Malformed price_records container and tiers container.
    mc = build_manipulation_cost(
        _demo(), pools_discovered=27,
        discovered_pool_addresses=[POOL] + [f"p{i}" for i in range(26)],
        price_records=42)
    _json.dumps(mc)
    ex = _demo()
    ex["tiers"] = 42
    mc = _build(ex)
    _json.dumps(mc)
    assert mc["finding_kind"] == "insufficient_evidence"


def test_malformed_route_pool_addresses_fail_closed():
    # D2 residual regression: a malformed route_pool_addresses
    # crashed the Lane A join (', '.join(route)) via the
    # manipulation-cost builder. Every malformed shape must
    # degrade honestly: tiers route-excluded, residuals
    # non-comparable, no cost attributed, token-wide UNKNOWN,
    # and builder + markdown + JSON all succeed.
    import json as _json

    for bad in (42, True, [42], [None], [{"x": 1}], "oops",
                {"pool": POOL}):
        ex = _demo()
        for tier in ex["tiers"]:
            tier["route_pool_addresses"] = copy.deepcopy(bad)
        before = copy.deepcopy(ex)
        mc = _build(ex)
        _json.dumps(mc)
        text = "\n".join(render_manipulation_cost_lines(mc))
        assert "Token-wide cost: UNKNOWN" in text, bad
        assert mc["finding_kind"] == "insufficient_evidence", bad
        assert mc["token_wide"]["status"] == "unknown", bad
        assert mc["token_wide"]["statement"] is None, bad
        assert all(e["capital_usd"] is None
                   for e in mc["cost_estimates"]), bad
        assert mc["observations"] == [], bad
        assert len(mc["excluded_tiers"]) == 3, bad
        assert all(not r["comparable"] for r in mc["residuals"]), bad
        assert all(r["residual_bps"] is None
                   for r in mc["residuals"]), bad
        # The caller's record is never mutated.
        assert ex == before, bad

    # One malformed tier is excluded; the valid tiers still
    # carry the section (no whole-record failure).
    ex = _demo()
    ex["tiers"][0]["route_pool_addresses"] = 42
    mc = _build(ex)
    _json.dumps(mc)
    assert [o["sell_usd"] for o in mc["observations"]] == [
        "2500", "10000"]
    assert len(mc["excluded_tiers"]) == 1
    assert mc["token_wide"]["statement"] is None


def test_duplicate_tiers_single_residual_row():
    ex = _demo()
    ex["tiers"] = ex["tiers"] + [copy.deepcopy(ex["tiers"][0])]
    mc = _build(ex)
    tier_500 = [r for r in mc["residuals"]
                if str(r["tier_usd"]) == "500"]
    assert len(tier_500) == 1
