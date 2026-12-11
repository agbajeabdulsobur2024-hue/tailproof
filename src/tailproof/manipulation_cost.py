"""Manipulation-cost report section for the measured pool.

Ko-Rema manipulation-cost lane (founder execution decision
11 Dec 2026; methodology proposal §2/§3/§6/§8/§9/§10/§12,
rulings D-1/D-2/D-3/D-6/D-7/D-9/D-13). Deterministic, pure
derivation from evidence the investigation already collected:
the stored Jupiter exit tiers via the executable-liquidity
builder (Lane B) and the spot-vs-execution price-verification
records from the disagreement module (Lane A). No new provider
call, no LLM, no score, no parallel conclusion system — the
conclusion/assessment/verdict derivation is untouched (D-6);
any conclusion interaction is R6's scope.

Method, in the order the section states it:

- Scope and coverage come before any figure. A cost figure is
  a statement about ONE measured pool, never about the token
  market, unless the D-3 aggregation gate passes (measured /
  discovered pools >= 80%, identities verified). Below the
  gate — including malformed or unverified coverage — the
  token-wide cost is UNKNOWN with the coverage stated, and no
  token-wide figure exists to render.
- A material movement is 10% (D-1), with 5% reported as the
  interpolated midpoint when the tiers bracket it. Capital is
  interpolated linearly between measured tiers only (D-2);
  beyond the largest tier only a lower bound is stated. There
  is no extrapolation, by rule.
- Residuals are impact-adjusted (D-7): the observed
  spot-vs-execution gap and the residual remaining after
  removing the tier's own price impact are preserved as
  distinct quantities. A material price disagreement
  (> 100 bps residual, D-4) makes the pool price UNKNOWN for
  cost purposes, so no cost is computed from a disputed price.
- Wording (D-9) keeps three states distinct: demonstrated
  manipulation, economic vulnerability, and insufficient
  evidence. This section measures what moving the price would
  cost — vulnerability. Cost alone never demonstrates that
  anyone moved the price, and no manipulation finding is
  produced here.
- Coverage caps market-scope confidence only (D-13); per-pool
  confidence is the lower of tier completeness and price
  verification for that pool.
- Malformed inputs fail closed: non-finite or absurd-magnitude
  tier figures are unusable evidence, named as excluded, and
  yield insufficient evidence — never a crash and never an
  invented figure.

Serve-time derivation: ``build_manipulation_cost_from_report``
derives the section from a stored report dict (stored tiers,
stored pool list, stored price-verification pairs when present,
otherwise the same Lane A derivation build-time uses, with the
spot observation time from the CoinGecko request log, D-11).
The stored record is never rewritten.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .disagreement import price_verification_records
from .executable_liquidity import build_executable_liquidity

# Founder-approved thresholds, subject to V3 validation before
# freezing (proposal §14). Do not change without a founder ruling.
MATERIAL_MOVE_PCT = Decimal(10)  # D-1
MIDPOINT_PCT = Decimal(5)
AGGREGATION_GATE_PCT = Decimal(80)  # D-3

DOES_NOT_ESTABLISH = (
    "This cost is the capital that would have been required to "
    "move this pool's price at the quote time. It is not evidence "
    "that anyone moved it, intends to move it, or can move the "
    "token's price as a whole. Nothing in this check establishes "
    "that manipulation occurred: the check measures what moving "
    "the price would cost; it does not observe anyone moving it."
)

# Input sanity bounds, not methodology thresholds (Lane A lesson):
# no tier size, impact, gap or price approaches these magnitudes.
# A value outside them is a data-quality event treated as
# unmeasured — it must never reach interpolation or quantize,
# where absurd-magnitude Decimals raise and crash rendering.
_MAX_ADJUSTED = 18
_MAX_IMPACT_PCT = Decimal(10000)


def _dec(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    if not result.is_finite():
        return None
    if result != 0 and result.adjusted() > _MAX_ADJUSTED:
        return None
    return result


def _fmt_usd(value: Decimal | None) -> str:
    return "UNKNOWN" if value is None else f"${value:,.2f}"


def _parse_ts(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _sanitised_executability(executability: object) -> dict:
    """Copy with absurd/non-finite tier figures nulled.

    The Lane B builder then excludes those tiers by name (no
    usable price impact / route evidence) instead of crashing
    on quantize or interpolating an invented magnitude. The
    caller's dict is never mutated.
    """
    if not isinstance(executability, dict):
        return {}
    ex = copy.deepcopy(executability)
    refs = ex.get("evidence_refs")
    ex["evidence_refs"] = (
        [r for r in refs if isinstance(r, str)]
        if isinstance(refs, list) else [])
    failed = ex.get("failed_tiers")
    ex["failed_tiers"] = (
        [f for f in failed if isinstance(f, dict)]
        if isinstance(failed, list) else [])
    if _dec(ex.get("spot_price_usd")) is None:
        ex["spot_price_usd"] = None
    tiers = ex.get("tiers")
    if not isinstance(tiers, list):
        ex["tiers"] = []
        return ex
    for tier in tiers:
        if not isinstance(tier, dict):
            continue
        if _dec(tier.get("sell_usd")) is None:
            tier["sell_usd"] = None
        impact = _dec(tier.get("price_impact_pct"))
        if impact is None or impact < 0 or impact > _MAX_IMPACT_PCT:
            tier["price_impact_pct"] = None
        for field in ("realised_usd", "slippage_pct", "gap_bps",
                      "jupiter_price_usd", "out_amount_sol"):
            if tier.get(field) is not None and _dec(tier.get(field)) is None:
                tier[field] = None
        # Route evidence: only a list of address strings is
        # usable. Anything else (a scalar, a bare string, a
        # dict, non-string entries) is malformed — sanitise to
        # the string entries (or empty) so downstream joins
        # cannot crash, and withdraw the route attribution so
        # the tier is route-excluded / non-comparable rather
        # than attributed to the measured pool on malformed
        # evidence. A valid list of strings is untouched.
        route = tier.get("route_pool_addresses")
        clean_route = (
            [r for r in route if isinstance(r, str)]
            if isinstance(route, list) else [])
        tier["route_pool_addresses"] = clean_route
        if not clean_route or clean_route != route:
            tier["route_uses_measurable_pool"] = False
        elif tier.get("route_uses_measurable_pool") is not True:
            tier["route_uses_measurable_pool"] = False
    return ex


def spot_observed_at_from_request_records(
    records: object, pool: object, *, not_after: str | None = None,
) -> str | None:
    """Spot observation time from stored CoinGecko request records.

    The latest successful ``get_pool`` request for the measured
    pool at or before ``not_after`` (the first Jupiter quote
    time) — the D-11 request-log rule the service layer applies
    at investigation time, applied to the stored record's
    request log at serve time. Never the report generation
    time. Returns None when no such record exists.
    """
    if not isinstance(records, list) or not pool:
        return None
    suffix = f"/pools/{pool}"
    latest = None
    for record in records:
        if not isinstance(record, dict):
            continue
        if not str(record.get("endpoint") or "").endswith(suffix):
            continue
        if record.get("outcome") not in ("success", "cached"):
            continue
        timestamp = record.get("timestamp")
        if not isinstance(timestamp, str) or not timestamp:
            continue
        if not_after and timestamp > not_after:
            continue
        if latest is None or timestamp > latest:
            latest = timestamp
    return latest


def _residual_rows(price_records: list) -> list[dict]:
    """Per-tier observed gap vs impact-adjusted residual (D-7).

    A non-comparable pair has no assessed residual: the raw
    arithmetic is masked, exactly as §11 renders it, so it is
    never presented as an assessment.
    """
    rows = []
    if not isinstance(price_records, list):
        return rows
    for record in price_records:
        if not isinstance(record, dict):
            continue
        verification = record.get("price_verification")
        if not isinstance(verification, dict):
            continue
        difference = verification.get("difference")
        difference = difference if isinstance(difference, dict) else {}
        observed = verification.get("observed_at_utc")
        observed = observed if isinstance(observed, dict) else {}
        materiality = verification.get("materiality")
        materiality = (
            materiality if isinstance(materiality, dict) else {})
        comparable = verification.get("comparable") is True
        equivalence = verification.get("equivalence")
        equivalence = equivalence if isinstance(equivalence, dict) else {}
        rows.append({
            "tier_usd": verification.get("tier_usd"),
            "comparable": comparable,
            "observed_gap_bps": (
                difference.get("gap_bps") if comparable else None),
            "impact_bps": difference.get("impact_bps"),
            "residual_bps": (
                difference.get("residual_bps") if comparable else None),
            "band": materiality.get("band") or "not_assessed",
            "exceeds_materiality": bool(
                comparable and materiality.get("exceeds_materiality")),
            "resolution_status": verification.get("resolution_status"),
            "spot_observed_at_utc": observed.get("spot"),
            "quoted_at_utc": observed.get("execution"),
            "gap_seconds": observed.get("gap_seconds"),
            "equivalence_reasons": (
                [r for r in equivalence.get("reasons") or []
                 if isinstance(r, str)]
                if isinstance(equivalence.get("reasons"), list)
                else []),
        })
    deduped = []
    for row in rows:
        if row not in deduped:
            deduped.append(row)
    return deduped


def _estimate_wording(pool, estimate: dict, tiers_by_sell: dict) -> str:
    """D-9 vulnerability wording for one cost estimate."""
    target = estimate.get("target_impact_pct")
    method = estimate.get("method")
    capital = _dec(estimate.get("capital_usd"))
    quote_times = [
        t for t in (estimate.get("quote_times_utc") or []) if t]
    when = (
        f" at the quote time {', '.join(quote_times)}"
        if quote_times else " at an unrecorded quote time (timing "
        "unverified)")
    pool_text = f"`{pool}`" if pool else "the measured pool"
    tail = (
        " That is the cost of moving the price — it is not "
        "evidence that anyone did so, or intends to."
    )
    if method == "lower_bound" and capital is not None:
        return (
            f"Moving the price of {pool_text} by {target}% would "
            f"have cost more than {_fmt_usd(capital)}{when} — the "
            "largest sale measured. The exact cost was not "
            "measured and is not extrapolated." + tail
        )
    if method == "upper_bound" and capital is not None:
        return (
            f"Moving the price of {pool_text} by {target}% would "
            f"have cost less than {_fmt_usd(capital)}{when} — the "
            "smallest sale measured already moved the price by "
            "more. The exact cost was not measured and is not "
            "extrapolated." + tail
        )
    if method == "measured_tier" and capital is not None:
        return (
            f"A {_fmt_usd(capital)} sale moved the price of "
            f"{pool_text} by {target}%{when} (measured tier, "
            "OBSERVED; quote only, no swap was executed)." + tail
        )
    if method == "interpolated" and capital is not None:
        brackets = estimate.get("bracketing_tiers_usd") or []
        bracket_text = " and ".join(
            f"the {_fmt_usd(_dec(sell))} tier"
            + (
                f" at {_dec(tiers_by_sell[sell]['price_impact_pct']):.2f}% impact"
                if sell in tiers_by_sell
                and _dec(tiers_by_sell[sell]['price_impact_pct']) is not None
                else ""
            )
            for sell in brackets
        )
        return (
            f"Moving the price of {pool_text} by {target}% would "
            f"have cost about {_fmt_usd(capital)}{when} "
            f"(interpolated linearly between {bracket_text}). "
            "That is an estimate from two measurements, not a "
            "measurement." + tail
        )
    return (
        f"The cost of moving the price of {pool_text} by "
        f"{target}% is UNKNOWN — insufficient evidence in this "
        "record to state it. No figure is extrapolated."
    )


def _estimate_workings(estimate: dict, tiers_by_sell: dict) -> str:
    """The calculation, shown so it can be checked independently.

    Measured evidence (tier sizes and impacts) is distinguished
    from the modelled estimate (the interpolation between them).
    """
    target = estimate.get("target_impact_pct")
    method = estimate.get("method")
    capital = _dec(estimate.get("capital_usd"))
    brackets = estimate.get("bracketing_tiers_usd") or []
    def impact_of(sell):
        tier = tiers_by_sell.get(sell) or {}
        return _dec(tier.get("price_impact_pct"))
    if method == "interpolated" and len(brackets) == 2:
        s1, s2 = _dec(brackets[0]), _dec(brackets[1])
        p1, p2 = impact_of(brackets[0]), impact_of(brackets[1])
        if None not in (s1, s2, p1, p2, capital):
            return (
                f"Calculation (modelled): {_fmt_usd(s1)} + "
                f"({target} - {p1:.4f}) / ({p2:.4f} - {p1:.4f}) x "
                f"({_fmt_usd(s2)} - {_fmt_usd(s1)}) = "
                f"{_fmt_usd(capital)}. The tier sizes and impacts "
                "are measured (OBSERVED Jupiter quotes); the "
                "linear interpolation between them is the model, "
                "and the result is an estimate for this pool and "
                f"this {target}% scenario only."
            )
    if method == "lower_bound" and brackets:
        p = impact_of(brackets[0])
        return (
            f"Calculation: the largest measured sale, "
            f"{_fmt_usd(_dec(brackets[0]))}, moved the price by "
            f"{p:.2f}% — below the {target}% target — so the "
            f"cost of a {target}% move is more than that sale "
            "size. No interpolation or extrapolation beyond the "
            "measured range is performed; the exact cost is "
            "UNKNOWN."
            if p is not None else
            "Calculation: lower bound from the largest measured "
            "tier; no extrapolation beyond the measured range."
        )
    if method == "upper_bound" and brackets:
        p = impact_of(brackets[0])
        return (
            f"Calculation: the smallest measured sale, "
            f"{_fmt_usd(_dec(brackets[0]))}, already moved the "
            f"price by {p:.2f}% — above the {target}% target — "
            "so the cost is less than that sale size. No "
            "extrapolation below the measured range is performed."
            if p is not None else
            "Calculation: upper bound from the smallest measured tier."
        )
    if method == "measured_tier":
        return (
            "Calculation: none — this is a measured tier "
            "(OBSERVED Jupiter quote), not a modelled estimate."
        )
    return (
        "Calculation: none — insufficient evidence to state a "
        "figure, and none is extrapolated."
    )


def build_manipulation_cost(
    executability: dict | None,
    *,
    pools_discovered: int | None,
    discovered_pool_addresses: list | None = None,
    pool_record: dict | None = None,
    observation: dict | None = None,
    spot_observed_at_utc: str | None = None,
    decimals_disagree: bool = False,
    price_records: list | None = None,
) -> dict:
    """Manipulation cost for the one measured pool.

    Builds on the Lane B executable-liquidity derivation (same
    usable tiers, coverage identity checks and interpolation)
    and the Lane A price-verification records. One object per
    qualifying pool; there is no token-level object — the
    token-wide statement exists only inside this object and
    only when the D-3 gate passes.
    """
    ex = _sanitised_executability(executability)
    if (discovered_pool_addresses is not None
            and not isinstance(discovered_pool_addresses, list)):
        # Malformed coverage container: fail closed as a
        # malformed identity list, never crash, never pass.
        discovered_pool_addresses = [None]
    depth = build_executable_liquidity(
        ex,
        pools_discovered=pools_discovered,
        discovered_pool_addresses=discovered_pool_addresses,
        pool_record=pool_record,
        observation=observation,
    )
    pool = depth.get("pool")
    coverage_in = depth.get("coverage") or {}
    usable = depth.get("tiers") or []
    tiers_by_sell = {t["sell_usd"]: t for t in usable}
    if price_records is None:
        price_records = price_verification_records(
            ex,
            spot_observed_at_utc=spot_observed_at_utc,
            decimals_disagree=decimals_disagree,
        )
    residuals = _residual_rows(price_records)
    usable_sells = {str(t["sell_usd"]) for t in usable}
    relevant = [
        r for r in residuals
        if r["tier_usd"] is not None and str(r["tier_usd"]) in usable_sells
    ] or residuals
    comparable = [r for r in relevant if r["comparable"]]
    material = [r for r in comparable if r["exceeds_materiality"]]
    price_disputed = bool(material)
    # Price-verification band (§9): substantial only when every
    # usable tier's comparison is equivalent and none is
    # material; one-sided / non-comparable is moderate; a
    # material disagreement is limited and blocks the cost.
    if price_disputed:
        price_band = "limited"
        price_text = (
            "a material price disagreement is unresolved "
            f"({', '.join(str(r['residual_bps']) + ' bps' for r in material)}"
            " residual after impact adjustment, above the 100 bps "
            "threshold), so the pool price is UNKNOWN for cost "
            "purposes and no cost is computed from it"
        )
    elif usable and len(comparable) >= len(usable):
        price_band = "substantial"
        price_text = (
            "every usable tier's spot-vs-execution comparison is "
            "equivalent and no residual exceeds the 100 bps "
            "materiality threshold"
        )
    elif comparable:
        price_band = "moderate"
        price_text = (
            "some tier comparisons are equivalent with no material "
            "disagreement, but equivalence was not established for "
            "every usable tier"
        )
    else:
        price_band = "moderate"
        price_text = (
            "price verification is one-sided in this record — no "
            "equivalent spot-vs-execution comparison was "
            "established, which is an absence of a comparison, "
            "not a disagreement"
        )

    estimates = []
    for estimate in depth.get("depth_estimates") or []:
        estimate = dict(estimate)
        if price_disputed and estimate.get("method") != "unknown":
            estimate = {
                "target_impact_pct": estimate.get("target_impact_pct"),
                "method": "unknown",
                "capital_usd": None,
                "bracketing_tiers_usd": [],
                "quote_times_utc": estimate.get("quote_times_utc") or [],
                "wording": (
                    "The cost of moving this pool's price by "
                    f"{estimate.get('target_impact_pct')}% is "
                    "UNKNOWN — insufficient evidence: the pool "
                    "price is in material disagreement between "
                    "sources, and a cost computed from a disputed "
                    "price is not a cost. The tier figures stand "
                    "as observed in the exit simulation."
                ),
            }
        else:
            estimate["wording"] = _estimate_wording(
                pool, estimate, tiers_by_sell)
        estimate["workings"] = _estimate_workings(
            estimate, tiers_by_sell)
        estimates.append(estimate)
    material_estimate = next(
        (e for e in estimates
         if str(e.get("target_impact_pct")) == str(MATERIAL_MOVE_PCT)),
        None,
    )
    cost_known = bool(
        material_estimate
        and material_estimate.get("method") not in (None, "unknown")
        and _dec(material_estimate.get("capital_usd")) is not None
    )
    finding_kind = "vulnerability" if cost_known else "insufficient_evidence"

    # Coverage and the D-3 gate. Malformed/unverified coverage
    # (identity not established, fraction missing) can never
    # pass the gate, whatever the counts claim.
    fraction_pct = _dec(coverage_in.get("fraction_pct"))
    gate_passed = bool(
        coverage_in.get("gate_passed")
        and coverage_in.get("identity_verified") is True
        and fraction_pct is not None
        and fraction_pct >= AGGREGATION_GATE_PCT
    )
    discovered = coverage_in.get("pools_discovered")
    measured = coverage_in.get("pools_measured")
    coverage = {
        "pools_measured": measured,
        "pools_discovered": discovered,
        "fraction_pct": coverage_in.get("fraction_pct"),
        "gate_pct": str(AGGREGATION_GATE_PCT),
        "gate_passed": gate_passed,
        "identity_verified": coverage_in.get("identity_verified"),
        "duplicate_pool_identities_removed": coverage_in.get(
            "duplicate_pool_identities_removed"),
        "token_wide_claim_allowed": bool(gate_passed and cost_known),
        "gate_applies_to": (
            "token-wide manipulation-cost aggregation (D-3)"
        ),
    }
    if gate_passed and cost_known:
        capital = _dec(material_estimate.get("capital_usd"))
        method = material_estimate.get("method")
        bound = (
            f"more than {_fmt_usd(capital)}"
            if method == "lower_bound"
            else f"less than {_fmt_usd(capital)}"
            if method == "upper_bound"
            else f"about {_fmt_usd(capital)}"
            if method == "interpolated"
            else _fmt_usd(capital)
        )
        unmeasured = (
            discovered - measured
            if isinstance(discovered, int)
            and isinstance(measured, int) else None
        )
        token_wide = {
            "status": "stated",
            "statement": (
                "Token-wide cost (cheapest measured pool, coverage "
                f"{measured} of {discovered} discovered pools, "
                f"{coverage['fraction_pct']}%, at or above the 80% "
                "gate): moving the token's price by "
                f"{MATERIAL_MOVE_PCT}% would have cost {bound} via "
                f"the cheapest measured pool, `{pool}`"
                + (
                    f"; {unmeasured} discovered pool(s) remain "
                    "unmeasured and are named in the unresolved "
                    "items. Pool depths are never summed."
                    if unmeasured else
                    "; every discovered pool was measured. Pool "
                    "depths are never summed."
                )
            ),
            "reason": None,
        }
    else:
        if coverage_in.get("identity_verified") is not True:
            reason = (
                "measurement coverage is unresolved because the "
                "measured pool is not established in the "
                "discovered-pool list (or the list is malformed "
                "or was not supplied), so no coverage fraction "
                "passes the 80% gate"
            )
        elif discovered is None:
            reason = (
                "the number of discovered pools was not "
                "established, so the 80% gate cannot pass"
            )
        elif not cost_known:
            reason = (
                "no per-pool cost is established in this record, "
                "so there is no measured-pool cost to aggregate"
            )
        else:
            reason = (
                f"cost was measured for {measured} of {discovered} "
                "discovered pools"
                + (
                    f" ({coverage['fraction_pct']}%)"
                    if coverage["fraction_pct"] is not None else ""
                )
                + ", below the 80% aggregation gate (D-3); below "
                "the gate no token-wide cost claim is made, and "
                "the unmeasured pools are UNKNOWN, never zero "
                "and never borrowed from the measured pool"
            )
        token_wide = {
            "status": "unknown",
            "statement": None,
            "reason": (
                "The cost of moving the token's price across the "
                "market as a whole was not measured and is "
                f"UNKNOWN — {reason}."
            ),
        }

    # Scope statement (§10 template): above the first figure.
    if usable and coverage_in.get("identity_verified") is not True:
        scope_statement = (
            f"The cost figures below are for one pool, `{pool}`. "
            "That pool is not established in the discovered-pool "
            "list for this record (or the list is malformed or "
            "was not supplied), so "
            "measurement coverage is unresolved and no token-wide "
            "statement is made. The pool's own tier figures stand "
            "as observed."
        )
    elif usable and discovered:
        scope_statement = (
            f"The cost figures below are for one pool, `{pool}`, "
            f"the only pool of {discovered} discovered pools with "
            "a measured exit simulation. They describe that pool "
            "only. "
            + (
                "The token-wide statement below is the cheapest "
                "measured pool's bound at the stated coverage, "
                "not a sum of pool depths."
                if token_wide["status"] == "stated" else
                "The cost of moving the token's price across the "
                "market as a whole was not measured and is UNKNOWN."
            )
        )
    elif usable:
        scope_statement = (
            f"The cost figures below are for one pool, `{pool}`. "
            "The number of discovered pools was not established, "
            "so coverage cannot be stated and no token-wide "
            "statement is made."
        )
    else:
        reason = ex.get("reason") or (
            "no exit simulation tier could be used as evidence "
            "about a measured pool's depth"
        )
        scope_statement = (
            "Manipulation cost is UNKNOWN — insufficient "
            f"evidence: {reason}. No cost figure is stated, and "
            "the absence of a measurement is not evidence the "
            "price is hard or easy to move."
        )

    # Confidence (§9, D-13): per-pool is the lower of tier
    # completeness and price verification; coverage caps
    # market scope only.
    failed = depth.get("failed_tiers") or []
    excluded = depth.get("excluded_tiers") or []
    if len(usable) >= 3 and not failed and not excluded:
        tier_band, tier_text = "substantial", (
            "all three tiers quoted and every route included the "
            "measured pool")
    elif len(usable) >= 2:
        tier_band, tier_text = "moderate", (
            f"{len(usable)} usable tier(s) quoted"
            + (f", {len(failed)} failed" if failed else "")
            + (f", {len(excluded)} excluded" if excluded else ""))
    elif len(usable) == 1:
        tier_band, tier_text = "limited", "only one usable tier quoted"
    else:
        tier_band, tier_text = "limited", "no usable tier quoted"
    curve_known = any(
        e.get("method") not in (None, "unknown") for e in estimates)
    timing_verified = bool(usable) and all(
        _parse_ts(t.get("quoted_at_utc")) is not None for t in usable)
    caveats = []
    if usable and not curve_known and not price_disputed:
        caveats.append(
            "the tiers do not form a usable rising price-impact "
            "curve, so both cost estimates are unknown")
    if usable and not timing_verified:
        caveats.append(
            "at least one usable tier has no recorded quote "
            "timestamp, so its timing is unverified")
    if caveats:
        tier_band = "limited"
        tier_text = tier_text + "; " + "; ".join(caveats)
    order = {"limited": 0, "moderate": 1, "substantial": 2}
    per_pool = min((tier_band, price_band), key=lambda b: order[b])
    if fraction_pct is None:
        coverage_band, coverage_text = "limited", (
            "the discovered-pool coverage could not be verified")
    elif fraction_pct >= AGGREGATION_GATE_PCT:
        coverage_band, coverage_text = "substantial", (
            "pool coverage meets the 80% gate")
    elif fraction_pct >= Decimal(20):
        coverage_band, coverage_text = "moderate", (
            "pool coverage is between 20% and 80%")
    else:
        coverage_band, coverage_text = "limited", (
            "pool coverage is below 20%")
    market = min((per_pool, coverage_band), key=lambda b: order[b])
    confidence = {
        "per_pool": {
            "level": per_pool,
            "basis": (
                f"Tier evidence: {tier_text} ({tier_band}). Price "
                f"verification: {price_text} ({price_band}). "
                "Per-pool confidence is the lower of the two; "
                "pool coverage does not cap this per-pool figure "
                "(D-13), it caps market-scope confidence only. "
                "Confidence is in the evidential basis for this "
                "pool's cost figure, not in whether the token is "
                "hard to move."
            ),
        },
        "market_scope": {
            "level": market,
            "basis": (
                f"Coverage: {coverage_text} ({coverage_band}); "
                f"per-pool evidence is {per_pool}. Market-scope "
                "confidence is the lower of the two."
            ),
        },
    }

    if price_disputed:
        residual_interpretation = (
            "Observed gaps and impact-adjusted residuals are "
            "shown per tier; at least one residual exceeds the "
            "100 bps materiality threshold, so the sources "
            "disagree about this pool's price after accounting "
            "for the sale's own impact. That disagreement is "
            "unexplained on this evidence — the terminal "
            "wording. It is not, by itself, evidence of "
            "manipulation or of any actor's intent; thin or "
            "fragmented markets can price the same token "
            "differently."
        )
    elif comparable:
        residual_interpretation = (
            "Observed gaps and impact-adjusted residuals are "
            "shown per tier: the gap is mostly each sale's own "
            "price impact, and the residual is what remains "
            "after removing it. No comparable residual exceeds "
            "the 100 bps materiality threshold, so there is no "
            "material price disagreement on this pool in this "
            "check. That does not establish the price is "
            "correct — two reads can share a stale pool state — "
            "and it is not evidence about whether anyone moved "
            "the price."
        )
    else:
        residual_interpretation = (
            "No equivalent spot-vs-execution comparison was "
            "established in this record, so no impact-adjusted "
            "residual is assessed; the observed gap alone is "
            "never compared raw, because it mostly reflects the "
            "sale's own price impact. The absence of a "
            "comparison is not a disagreement and not evidence "
            "the price is wrong."
        )

    unresolved = list(depth.get("unresolved") or [])
    if price_disputed:
        unresolved.insert(0, (
            "The pool price is in material disagreement between "
            "sources. Answering this could change the estimate: "
            "fresh equivalent observations would show whether "
            "the gap persists."
        ))
    elif usable and not comparable:
        unresolved.append(
            "Price verification is one-sided: no equivalent "
            "spot-vs-execution comparison was established (see "
            "the residual rows for the reason), so the reported "
            "price is not independently verified in this check."
        )
    if usable:
        unresolved.append(
            "Liquidity concentration across pools is UNKNOWN: "
            "how the token's liquidity is distributed across "
            "its discovered pools was not measured, and neither "
            "concentration in the measured pool nor "
            "diversification across pools is inferred."
        )
        unresolved.append(
            "Persistence was not observed: the tiers are "
            "point-in-time quotes, not a second independent "
            "observation of a moved price still present after "
            "the move, so no material movement event is "
            "established — only the capital a move would have "
            "required at the quote time."
        )
        unresolved.append(
            "Who could afford to move the price was not "
            "assessed: that needs verified entity-level "
            "holdings and a non-disputed price, and holder "
            "concentration, flow and wash-tape statistics are "
            "vulnerability context at most, never demonstration "
            "that manipulation occurred."
        )

    reserves = depth.get("reserves") or {}
    return {
        "status": (
            "ok" if cost_known and not failed and not excluded
            and timing_verified
            and coverage_in.get("identity_verified") is True
            and price_band == "substantial"
            else "partial" if usable and not price_disputed
            else "unknown"
        ),
        "classification": "OBSERVED" if usable else "UNKNOWN",
        "finding_kind": finding_kind,
        "demonstrated_manipulation": "not_established",
        "pool": pool,
        "scope_statement": scope_statement,
        "coverage": coverage,
        "reference_price_usd": ex.get("spot_price_usd"),
        "reference_source": ex.get("spot_source"),
        "material_move_pct": str(MATERIAL_MOVE_PCT),
        "midpoint_pct": str(MIDPOINT_PCT),
        "sensitivity": (
            None if price_disputed else depth.get("sensitivity")),
        "observations": [
            {
                "sell_usd": t.get("sell_usd"),
                "realised_usd": t.get("realised_usd"),
                "price_impact_pct": t.get("price_impact_pct"),
                "quoted_at_utc": t.get("quoted_at_utc"),
                "route_uses_measurable_pool": True,
            }
            for t in usable
        ],
        "assumptions": [
            "Material movement is 10% (D-1); 5% is reported as "
            "the interpolated midpoint scenario. Each figure "
            "keeps its own scenario: a 5% estimate is not the "
            "10% cost, and neither is the cost of moving the "
            "token's price across the market as a whole.",
            "Capital between measured tiers is interpolated "
            "linearly (D-2); beyond the largest tier only a "
            "lower bound is stated. The impact curve's shape "
            "between and beyond tiers was not measured.",
            "Tier quotes are Jupiter quotes at the stated "
            "times (quote only — no swap was executed); a "
            "quote is not a guarantee of later execution, and "
            "a route that did not include the measured pool is "
            "excluded, never attributed to it.",
            "Headline reserves are not executable liquidity "
            "and are never converted into a cost figure; the "
            "estimate rests on the quoted tiers.",
            "The reference price is the CoinGecko spot for "
            "this pool; residuals remove each tier's own price "
            "impact before comparison (D-7).",
        ],
        "cost_estimates": estimates,
        "residuals": residuals,
        "residual_interpretation": residual_interpretation,
        "price_verification": {
            "band": price_band,
            "disputed": price_disputed,
            "comparable_tiers": len(comparable),
            "usable_tiers": len(usable),
            "basis": price_text,
        },
        "reserve_check": {
            "boundary_liquidity_usd": reserves.get(
                "boundary_liquidity_usd"),
            "boundary_classification": reserves.get(
                "boundary_classification"),
            "boundary_at_utc": reserves.get("boundary_at_utc"),
            "agrees_with_tiers": "not_computed",
            "note": (
                "Reserves are a check on the tier curve, never a "
                "replacement for it: the reserve-implied bound "
                "needs the boundary vault split from the "
                "boundary-trade evidence payload, which this "
                "section does not read, so the check is stated "
                "as not computed rather than inferred from "
                "current liquidity."
            ),
        },
        "excluded_tiers": excluded,
        "duplicate_tiers": depth.get("duplicate_tiers") or [],
        "failed_tiers": failed,
        "token_wide": token_wide,
        "confidence": confidence,
        "unresolved": unresolved,
        "does_not_establish": DOES_NOT_ESTABLISH,
        "evidence_refs": list(ex.get("evidence_refs") or []),
    }


def build_manipulation_cost_from_report(
    report: dict, *, coingecko_request_records: list | None = None,
) -> dict:
    """Derive from a stored report dict (serve time / re-render).

    Discovered pools come from the stored identity pool list;
    tiers from the stored ``executability`` record. Stored
    price-verification pairs are reused when the record carries
    them; older records derive the same Lane A pairs from the
    stored tiers, with the spot observation time from the
    stored CoinGecko request log (D-11) and decimals
    disagreement from the stored pair. Nothing is fetched and
    the stored report is not mutated.
    """
    report = report if isinstance(report, dict) else {}
    identity = report.get("identity")
    pools = identity.get("pools") if isinstance(identity, dict) else None
    pools = pools if isinstance(pools, list) else None
    ex = report.get("executability")
    ex = ex if isinstance(ex, dict) else None
    pool_address = ex.get("pool") if ex else None
    pool_record = next(
        (p for p in pools or []
         if isinstance(p, dict) and p.get("address") == pool_address),
        None,
    )
    observations = report.get("liquidity_observations")
    observations = (
        observations if isinstance(observations, list) else [])
    observation = next(
        (o for o in observations
         if isinstance(o, dict) and o.get("pool") == pool_address),
        None,
    )
    disagreements = report.get("disagreements")
    disagreements = (
        disagreements if isinstance(disagreements, list) else [])
    stored_price_records = [
        r for r in disagreements
        if isinstance(r, dict)
        and isinstance(r.get("price_verification"), dict)
    ]
    decimals_disagree = any(
        isinstance(r, dict)
        and r.get("pair_id") == "token_decimals"
        and r.get("outcome") == "disagree"
        for r in disagreements
    )
    raw_tiers = (ex or {}).get("tiers")
    quote_times = sorted(
        t["quoted_at_utc"]
        for t in (raw_tiers if isinstance(raw_tiers, list) else [])
        if isinstance(t, dict) and isinstance(t.get("quoted_at_utc"), str)
    )
    spot_observed_at = spot_observed_at_from_request_records(
        coingecko_request_records, pool_address,
        not_after=quote_times[0] if quote_times else None,
    )
    return build_manipulation_cost(
        ex,
        pools_discovered=len(pools) if isinstance(pools, list) else None,
        discovered_pool_addresses=(
            [p.get("address") if isinstance(p, dict) else None
             for p in pools]
            if isinstance(pools, list) else None
        ),
        pool_record=pool_record,
        observation=observation,
        spot_observed_at_utc=spot_observed_at,
        decimals_disagree=decimals_disagree,
        price_records=stored_price_records or None,
    )


def render_manipulation_cost_lines(
    manipulation_cost: dict | None,
) -> list[str]:
    """Markdown lines for the manipulation-cost subsection.

    Scope and coverage render before any figure.
    """
    lines = ["### Manipulation cost (measured pool)", ""]
    if not isinstance(manipulation_cost, dict):
        lines.append(
            "- Manipulation cost: UNKNOWN — insufficient "
            "evidence; it was not derived for this record."
        )
        lines.append("")
        return lines
    mc = manipulation_cost
    coverage = mc.get("coverage") or {}
    lines.append(f"- {mc.get('scope_statement')}")
    if coverage.get("identity_verified") is not True:
        lines.append(
            "- Coverage: unresolved — the measured pool is not "
            "established in the discovered-pool list, so no "
            "coverage fraction is stated; token-wide aggregation "
            f"gate {coverage.get('gate_pct')}% — not passed."
        )
    else:
        discovered_label = coverage.get("pools_discovered")
        if discovered_label is None:
            discovered_label = "an unknown number of"
        lines.append(
            "- Coverage: cost measured for "
            f"{coverage.get('pools_measured')} of "
            f"{discovered_label} discovered pools"
            + (
                f" ({coverage.get('fraction_pct')}%)"
                if coverage.get("fraction_pct") is not None else ""
            )
            + f"; token-wide aggregation gate {coverage.get('gate_pct')}% — "
            + ("passed." if coverage.get("gate_passed")
               else "not passed.")
        )
    lines.append(
        "- Finding kind: "
        + (
            "economic vulnerability (what moving this pool's "
            "price would cost) — not demonstrated manipulation."
            if mc.get("finding_kind") == "vulnerability" else
            "insufficient evidence — no cost figure is stated, "
            "and nothing here demonstrates manipulation."
        )
    )
    sensitivity = mc.get("sensitivity")
    if sensitivity:
        lines.append(f"- Sensitivity: {sensitivity['wording']}")
    for estimate in mc.get("cost_estimates") or []:
        lines.append(
            f"- Cost at {estimate.get('target_impact_pct')}% "
            f"price move ({estimate.get('method')}): "
            f"{estimate.get('wording')}"
        )
        if estimate.get("workings"):
            lines.append(f"  - {estimate['workings']}")
    for row in mc.get("residuals") or []:
        if row.get("comparable"):
            lines.append(
                f"- Residual (${row.get('tier_usd')} tier): "
                f"observed gap {row.get('observed_gap_bps')} bps; "
                f"price impact {row.get('impact_bps')} bps; "
                "impact-adjusted residual "
                f"{row.get('residual_bps')} bps "
                f"({row.get('band')}; spot observed "
                f"{row.get('spot_observed_at_utc')}, quoted "
                f"{row.get('quoted_at_utc')}, "
                f"{row.get('gap_seconds')} seconds apart)."
            )
        else:
            lines.append(
                f"- Residual (${row.get('tier_usd')} tier): not "
                "assessed (non-comparable) — "
                + "; ".join(row.get("equivalence_reasons") or [])
                + "."
            )
    lines.append(
        f"- What the residuals show: {mc.get('residual_interpretation')}"
    )
    for assumption in mc.get("assumptions") or []:
        lines.append(f"- Assumption: {assumption}")
    token_wide = mc.get("token_wide") or {}
    if token_wide.get("statement"):
        lines.append(f"- {token_wide['statement']}")
    else:
        lines.append(
            f"- Token-wide cost: UNKNOWN — {token_wide.get('reason')}"
        )
    confidence = mc.get("confidence") or {}
    for scope in ("per_pool", "market_scope"):
        entry = confidence.get(scope) or {}
        label = "Per-pool" if scope == "per_pool" else "Market-scope"
        lines.append(
            f"- {label} confidence: {entry.get('level')} — "
            f"{entry.get('basis')}"
        )
    for item in mc.get("unresolved") or []:
        lines.append(f"- Unresolved: {item}")
    lines.append(
        f"- What this does not establish: {mc.get('does_not_establish')}"
    )
    lines.append("")
    return lines
