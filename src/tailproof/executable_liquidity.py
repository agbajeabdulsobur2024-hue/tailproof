"""Executable exit depth for the measured pool (Ko-Rema slice 1).

Deterministic, pure derivation from the stored exit-simulation
tiers (``executability``) plus the discovered-pool count. No new
provider call, no LLM, no score.

Method (founder rulings 11 Dec 2026, methodology proposal
§3/§5/§6/§9/§10, D-2/D-3/D-13):

- Depth is what a sell would realistically realise / how much
  price impact a sell of a given size caused at quote time, for
  ONE measured pool. It is never whole-market or total liquidity.
- Between two measured Jupiter tiers the capital for a target
  price impact is interpolated linearly (D-2). Beyond the largest
  measured tier only a lower bound is stated; there is no
  extrapolation. Below the smallest measured tier only an upper
  bound is stated, for the same reason.
- The 80% gate (D-3) governs token-wide manipulation-cost
  aggregation in a separate, later capability; it is not
  permission to claim complete liquidity coverage. This lane
  therefore never states a token-wide or market-wide liquidity
  figure at any coverage: ``token_wide.statement`` is always
  None here, and the gate result is reported only as coverage
  context. Depths are never summed across pools.
- Coverage caps market-scope confidence only (D-13). Per-pool
  confidence reflects that pool's own tier evidence; it is also
  capped at moderate here because price verification is a
  separate check (the disagreement module) and is not assessed
  in this section — claiming substantial without it would
  overstate the basis.
- A tier whose Jupiter route did not include the measured pool
  is not evidence about that pool's depth and is excluded from
  the depth curve (it stays visible in the exit simulation).
- Price verification is a distinct question (Lane A): this
  section makes no price-agreement or market-resilience claim.
  The frozen contract carried here is pool identity, base and
  quote assets, available reserves beside executable depth,
  tested transaction size, expected output, price impact, data
  timestamp, measurement coverage, and unavailable/unverified
  measurements stated as such.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

# Founder-approved thresholds, subject to V3 validation before
# freezing (proposal §14). Do not change without a founder ruling.
TARGET_IMPACTS_PCT: tuple[Decimal, Decimal] = (Decimal(5), Decimal(10))
MATERIAL_IMPACT_PCT = Decimal(10)
AGGREGATION_GATE = Decimal("0.8")  # D-3: 80% of discovered pools

DOES_NOT_ESTABLISH = (
    "This does not establish the cost of moving the token's price "
    "across the market as a whole, that anyone moved or intends to "
    "move the price, or whether to trade. "
    "A quote is a point in time, not a guarantee of what a later "
    "exit realises."
)


def _dec(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    if not result.is_finite():
        return None
    # Absurd-magnitude guard (Lane A lesson): a stored figure
    # beyond 10**18 is a data-quality event, not a measurement;
    # it must never reach quantize/interpolation and crash.
    if result != 0 and result.adjusted() > 18:
        return None
    return result


def _fmt_usd(value: Decimal | None) -> str:
    return "UNKNOWN" if value is None else f"${value:,.2f}"


def _fmt_pct(value: Decimal | None) -> str:
    return "UNKNOWN" if value is None else f"{value:.2f}%"


def _parse_ts(value: object) -> datetime | None:
    """Parse an ISO timestamp; naive values are read as UTC.

    Returns None for missing/unparseable values — a timestamp that
    cannot be read is unverified timing, never assumed current.
    """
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


def _usable_tiers(
    executability: dict,
) -> tuple[list[dict], list[dict], list[dict], list[str]]:
    """Tiers that are evidence about the measured pool's depth.

    Returns (usable, excluded, duplicates, ambiguous_sell_sizes).
    A tier counts only when it quoted, carries a price impact,
    and its route included the measured pool. Sorted by sell
    size. Duplicate sell sizes: identical evidence is
    deduplicated deterministically (recorded in ``duplicates``);
    conflicting evidence at one size makes that size ambiguous —
    the tiers stay listed as observed, but no depth estimate may
    interpolate across an ambiguous size.
    """
    usable: list[dict] = []
    excluded: list[dict] = []
    raw_tiers = executability.get("tiers")
    for tier in raw_tiers if isinstance(raw_tiers, list) else []:
        if not isinstance(tier, dict):
            continue
        sell = _dec(tier.get("sell_usd"))
        impact = _dec(tier.get("price_impact_pct"))
        if sell is None or sell <= 0 or impact is None or impact < 0:
            excluded.append({
                "sell_usd": tier.get("sell_usd"),
                "reason": "no usable price-impact figure was recorded",
            })
            continue
        if tier.get("route_uses_measurable_pool") is not True:
            excluded.append({
                "sell_usd": tier.get("sell_usd"),
                "reason": (
                    "the Jupiter route did not include the measured "
                    "pool, so this quote is not evidence about that "
                    "pool's depth"
                ),
            })
            continue
        usable.append({
            "sell_usd": str(sell),
            "tested_transaction_size_usd": str(sell),
            "realised_usd": tier.get("realised_usd"),
            "expected_output_usd": tier.get("realised_usd"),
            "expected_output_sol": tier.get("out_amount_sol"),
            "slippage_pct": tier.get("slippage_pct"),
            "price_impact_pct": str(impact),
            "quoted_at_utc": tier.get("quoted_at_utc") or None,
            "data_timestamp_utc": tier.get("quoted_at_utc") or None,
            "route_uses_measurable_pool": True,
            "_sell": sell,
            "_impact": impact,
        })
    usable.sort(key=lambda t: t["_sell"])
    duplicates: list[dict] = []
    ambiguous: list[str] = []
    deduped: list[dict] = []
    evidence_fields = (
        "realised_usd", "expected_output_sol", "slippage_pct",
        "price_impact_pct", "quoted_at_utc",
    )
    for tier in usable:
        prior = next(
            (t for t in deduped if t["_sell"] == tier["_sell"]), None)
        if prior is None:
            deduped.append(tier)
            continue
        if all(prior[f] == tier[f] for f in evidence_fields):
            duplicates.append({
                "sell_usd": tier["sell_usd"],
                "resolution": (
                    "identical duplicate evidence deduplicated; "
                    "the size is counted once"
                ),
            })
        else:
            # Conflicting evidence at one size: keep both tiers
            # visible, mark the size ambiguous for the curve.
            deduped.append(tier)
            if tier["sell_usd"] not in ambiguous:
                ambiguous.append(tier["sell_usd"])
            duplicates.append({
                "sell_usd": tier["sell_usd"],
                "resolution": (
                    "conflicting duplicate evidence at this exit "
                    "size; the size is ambiguous and no depth "
                    "estimate interpolates across it"
                ),
            })
    return deduped, excluded, duplicates, ambiguous


def estimate_capital_for_impact(
    tiers: list[dict], target_pct: Decimal,
) -> dict:
    """Capital for ``target_pct`` price impact from measured tiers.

    ``tiers`` are usable-tier dicts carrying Decimal ``_sell`` /
    ``_impact`` (see :func:`_usable_tiers`). Linear interpolation
    between bracketing tiers only (D-2); beyond the largest tier a
    lower bound; below the smallest an upper bound; an exact tier
    impact is the measured tier itself. Never extrapolates.
    """
    base = {
        "target_impact_pct": str(target_pct),
        "method": "unknown",
        "capital_usd": None,
        "bracketing_tiers_usd": [],
        "quote_times_utc": [],
        "wording": (
            f"The exit size that would move this pool's price by "
            f"{target_pct}% was not measured."
        ),
    }
    if not tiers:
        return base
    sells = [t["_sell"] for t in tiers]
    if any(b <= a for a, b in zip(sells, sells[1:])):
        base["wording"] = (
            "Two or more tiers share one exit size with conflicting "
            "evidence, so that size is ambiguous and no depth "
            f"estimate is stated for a {target_pct}% move; no "
            "interpolation crosses an ambiguous duplicate. The "
            "tier figures themselves stand as observed."
        )
        return base
    impacts = [t["_impact"] for t in tiers]
    if any(b <= a for a, b in zip(impacts, impacts[1:])):
        base["wording"] = (
            "The measured tiers do not form a rising price-impact "
            "curve, so no depth estimate is stated for a "
            f"{target_pct}% move; the tier figures themselves stand "
            "as observed."
        )
        return base
    for tier in tiers:
        if tier["_impact"] == target_pct:
            return {
                **base,
                "method": "measured_tier",
                "capital_usd": str(tier["_sell"].quantize(Decimal("0.01"))),
                "bracketing_tiers_usd": [tier["sell_usd"]],
                "quote_times_utc": [tier["quoted_at_utc"]],
                "wording": (
                    f"A {_fmt_usd(tier['_sell'])} exit moved this "
                    f"pool's price by {_fmt_pct(target_pct)} at "
                    f"{tier['quoted_at_utc'] or 'an unrecorded quote time'} "
                    f"{'(timing unverified) ' if not tier['quoted_at_utc'] else ''}"
                    "(measured tier, OBSERVED)."
                ),
            }
    if target_pct > impacts[-1]:
        largest = tiers[-1]
        return {
            **base,
            "method": "lower_bound",
            "capital_usd": str(largest["_sell"].quantize(Decimal("0.01"))),
            "bracketing_tiers_usd": [largest["sell_usd"]],
            "quote_times_utc": [largest["quoted_at_utc"]],
            "wording": (
                f"Moving this pool's price by {target_pct}% would "
                f"have cost more than {_fmt_usd(largest['_sell'])} — "
                "the largest exit measured, which moved the price "
                f"by {_fmt_pct(largest['_impact'])}. The exact cost "
                "was not measured and is not extrapolated."
            ),
        }
    if target_pct < impacts[0]:
        smallest = tiers[0]
        return {
            **base,
            "method": "upper_bound",
            "capital_usd": str(smallest["_sell"].quantize(Decimal("0.01"))),
            "bracketing_tiers_usd": [smallest["sell_usd"]],
            "quote_times_utc": [smallest["quoted_at_utc"]],
            "wording": (
                f"Moving this pool's price by {target_pct}% would "
                f"have cost less than {_fmt_usd(smallest['_sell'])} — "
                "the smallest exit measured already moved the price "
                f"by {_fmt_pct(smallest['_impact'])}. The exact cost "
                "was not measured and is not extrapolated."
            ),
        }
    for lower, upper in zip(tiers, tiers[1:]):
        if lower["_impact"] < target_pct < upper["_impact"]:
            capital = lower["_sell"] + (
                (target_pct - lower["_impact"])
                / (upper["_impact"] - lower["_impact"])
                * (upper["_sell"] - lower["_sell"])
            )
            capital = capital.quantize(Decimal("0.01"))
            return {
                **base,
                "method": "interpolated",
                "capital_usd": str(capital),
                "bracketing_tiers_usd": [
                    lower["sell_usd"], upper["sell_usd"],
                ],
                "quote_times_utc": [
                    lower["quoted_at_utc"], upper["quoted_at_utc"],
                ],
                "wording": (
                    f"Moving this pool's price by {target_pct}% would "
                    f"have cost about {_fmt_usd(capital)} at the quote "
                    "time (interpolated linearly between the "
                    f"{_fmt_usd(lower['_sell'])} tier at "
                    f"{_fmt_pct(lower['_impact'])} impact and the "
                    f"{_fmt_usd(upper['_sell'])} tier at "
                    f"{_fmt_pct(upper['_impact'])} impact). That is an "
                    "estimate from two measurements, not a measurement."
                ),
            }
    return base


def _confidence(
    *, usable_count: int, failed_count: int, excluded_count: int,
    coverage_fraction: Decimal | None,
    curve_valid: bool = True, timing_verified: bool = True,
    coverage_identity_verified: bool | None = None,
) -> dict:
    """Per-pool and market-scope confidence (D-13).

    Coverage caps market scope only. Per-pool reflects tier
    completeness, capped at moderate because price verification
    is not assessed in this section.
    """
    if usable_count >= 3 and not failed_count and not excluded_count:
        tier_band, tier_text = "substantial", (
            "all three tiers quoted and every route included the "
            "measured pool"
        )
    elif usable_count >= 2:
        tier_band, tier_text = "moderate", (
            f"{usable_count} usable tier(s) quoted"
            + (f", {failed_count} failed" if failed_count else "")
            + (f", {excluded_count} excluded" if excluded_count else "")
        )
    elif usable_count == 1:
        tier_band, tier_text = "limited", "only one usable tier quoted"
    else:
        tier_band, tier_text = "limited", "no usable tier quoted"
    order = {"limited": 0, "moderate": 1, "substantial": 2}
    per_pool = min((tier_band, "moderate"), key=lambda b: order[b])
    # A curve that cannot support a depth estimate (non-rising
    # impacts or an ambiguous duplicate size), or tiers whose
    # quote timing is unverified, cannot carry moderate per-pool
    # confidence in the depth figures (D-13: confidence is in the
    # evidential basis).
    caveats = []
    if not curve_valid:
        caveats.append(
            "the tiers do not form a usable rising price-impact "
            "curve, so both depth estimates are unknown")
    if not timing_verified:
        caveats.append(
            "at least one usable tier has no recorded quote "
            "timestamp, so its timing is unverified")
    if caveats:
        per_pool = "limited"
        tier_text = tier_text + "; " + "; ".join(caveats)
    if coverage_fraction is None:
        coverage_band, coverage_text = "limited", (
            "the discovered-pool coverage could not be verified "
            "(the measured pool is not established in the "
            "discovered list, or the list is malformed)"
            if coverage_identity_verified is False else
            "the number of discovered pools was not established"
        )
    elif coverage_fraction >= AGGREGATION_GATE:
        coverage_band, coverage_text = "substantial", (
            "pool coverage meets the 80% gate"
        )
    elif coverage_fraction >= Decimal("0.2"):
        coverage_band, coverage_text = "moderate", (
            "pool coverage is between 20% and 80%"
        )
    else:
        coverage_band, coverage_text = "limited", (
            "pool coverage is below 20%"
        )
    market = min(
        (per_pool, coverage_band), key=lambda b: order[b],
    )
    return {
        "per_pool": {
            "level": per_pool,
            "basis": (
                f"Tier evidence: {tier_text} "
                f"({per_pool if caveats else tier_band}). Price "
                "verification is a separate check and is not assessed "
                "in this section, so per-pool confidence is capped at "
                "moderate here. Pool coverage does not cap this "
                "per-pool figure (D-13); it caps market-scope "
                "confidence only. Confidence is in the evidential "
                "basis for this pool's depth figures, not in whether "
                "the token is hard to move."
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


def build_executable_liquidity(
    executability: dict | None,
    *,
    pools_discovered: int | None,
    discovered_pool_addresses: list | None = None,
    pool_record: dict | None = None,
    observation: dict | None = None,
) -> dict:
    """Executable exit depth for the one measured pool.

    ``pools_discovered`` is derived by the caller from the stored
    identity pool list (never hardcoded). When the caller also
    passes ``discovered_pool_addresses`` (the production paths
    do), coverage is computed over the deduplicated identities
    and fails closed — no fraction, no gate pass, market-scope
    confidence limited — unless the measured pool is established
    in that list and every entry is a usable identity. Pools
    measured here means pools with a measured exit depth — in
    this build at most the one measured pool, because the exit
    simulation quotes that pool only.
    """
    ex = executability if isinstance(executability, dict) else {}
    pool = ex.get("pool")
    usable, excluded, duplicates, ambiguous = _usable_tiers(ex)
    raw_failed = ex.get("failed_tiers")
    failed = [
        f for f in (raw_failed if isinstance(raw_failed, list) else [])
        if isinstance(f, dict)
    ]
    pools_measured = 1 if usable else 0
    discovered = (
        pools_discovered
        if isinstance(pools_discovered, int)
        and not isinstance(pools_discovered, bool)
        and pools_discovered >= 0
        else None
    )
    identity_verified: bool | None = None
    duplicate_identities = 0
    malformed_identities = 0
    if discovered_pool_addresses is not None:
        if not isinstance(discovered_pool_addresses, list):
            discovered_pool_addresses = [None]
        identities = [
            a for a in discovered_pool_addresses
            if isinstance(a, str) and a.strip()
        ]
        malformed_identities = (
            len(discovered_pool_addresses) - len(identities))
        unique_identities = list(dict.fromkeys(identities))
        duplicate_identities = len(identities) - len(unique_identities)
        discovered = len(unique_identities)
        identity_verified = bool(
            not malformed_identities
            and isinstance(pool, str) and pool in unique_identities
        ) if usable else bool(not malformed_identities)
    fraction = (
        Decimal(pools_measured) / Decimal(discovered)
        if discovered and identity_verified is not False else None
    )
    gate_passed = bool(
        fraction is not None and fraction >= AGGREGATION_GATE
    )
    impacts = [t["_impact"] for t in usable]
    curve_valid = bool(usable) and not ambiguous and all(
        b > a for a, b in zip(impacts, impacts[1:]))
    untimed = [
        t for t in usable if _parse_ts(t["quoted_at_utc"]) is None]
    timing_verified = not untimed
    estimates = [
        estimate_capital_for_impact(usable, target)
        for target in TARGET_IMPACTS_PCT
    ]
    sensitivity = None
    if usable and usable[0]["sell_usd"] not in ambiguous:
        first = usable[0]
        sensitivity = {
            "sell_usd": first["sell_usd"],
            "realised_usd": first["realised_usd"],
            "slippage_pct": first["slippage_pct"],
            "price_impact_pct": first["price_impact_pct"],
            "quoted_at_utc": first["quoted_at_utc"],
            "wording": (
                f"A {_fmt_usd(first['_sell'])} exit would have "
                f"realised {_fmt_usd(_dec(first['realised_usd']))} "
                f"and moved this pool's price by "
                f"{_fmt_pct(first['_impact'])} at "
                f"{first['quoted_at_utc'] or 'an unrecorded quote time'} "
                f"{'(timing unverified) ' if not first['quoted_at_utc'] else ''}"
                "(OBSERVED Jupiter quote; no swap was executed)."
            ),
        }
    tiers_public = [
        {k: v for k, v in t.items() if not k.startswith("_")}
        for t in usable
    ]
    if usable and identity_verified is False:
        scope_statement = (
            f"The depth figures below are for one pool, `{pool}`. "
            "That pool is not established in the discovered-pool "
            "list for this record (or the list is malformed), so "
            "measurement coverage is unresolved: no coverage "
            "fraction or gate result is stated, and no token-wide "
            "statement is made. The pool's own tier figures stand "
            "as observed."
        )
    elif usable and discovered:
        scope_statement = (
            f"The depth figures below are for one pool, `{pool}`, "
            f"the only pool of {discovered} discovered pools with a "
            "measured exit simulation. They describe that pool only. "
            "The cost of moving the token's price across the market "
            "as a whole was not measured and is UNKNOWN."
            if not gate_passed else
            f"The depth figures below are for one pool, `{pool}`. "
            f"Exit depth was measured for {pools_measured} of "
            f"{discovered} discovered pools. Even at or above 80% "
            "coverage this section states no token-wide liquidity "
            "figure: the 80% gate governs manipulation-cost "
            "aggregation elsewhere, not liquidity coverage here."
        )
    elif usable:
        scope_statement = (
            f"The depth figures below are for one pool, `{pool}`. "
            "The number of discovered pools was not established, so "
            "coverage cannot be stated and no token-wide statement "
            "is made."
        )
    else:
        reason = ex.get("reason") or (
            "no exit simulation tier could be used as evidence "
            "about a measured pool's depth"
        )
        scope_statement = (
            f"Executable exit depth is UNKNOWN — {reason}"
        )
    # No token-wide liquidity claim at any coverage in this lane
    # (direction 11 Dec): the 80% gate is a manipulation-cost
    # aggregation gate, not liquidity-coverage permission, and no
    # approved token-wide liquidity coverage requirement exists.
    # Enforced in the builder: statement is always None.
    token_wide = {
        "status": "unknown",
        "statement": None,
        "reason": (
            "No token-wide or market-wide liquidity figure is "
            "stated: "
            + (
                "measurement coverage is unresolved because the "
                "measured pool is not established in the "
                "discovered-pool list, and one pool's depth is "
                "not the whole market's. "
                if identity_verified is False else
                f"exit depth was measured for {pools_measured} "
                f"of {discovered if discovered is not None else 'an unknown number of'} "
                "discovered pools, and one pool's depth is not "
                "the whole market's. "
            )
            + "The 80% gate (D-3) applies to "
            "token-wide manipulation-cost aggregation in a "
            "separate capability; it does not establish complete "
            "liquidity coverage here."
        ),
    }
    unresolved = []
    if identity_verified is False:
        unresolved.append(
            "Coverage identity is unresolved: the measured pool "
            "is not established in the discovered-pool list"
            + (f" ({malformed_identities} malformed entr"
               f"{'y' if malformed_identities == 1 else 'ies'})"
               if malformed_identities else "")
            + ", so no coverage fraction, gate result, or "
            "market-scope confidence above limited is stated."
        )
    if duplicate_identities:
        unresolved.append(
            f"The discovered-pool list contained "
            f"{duplicate_identities} duplicate pool "
            f"identit{'y' if duplicate_identities == 1 else 'ies'}; "
            "coverage counts each pool once."
        )
    if ambiguous:
        unresolved.append(
            "Conflicting duplicate tiers at exit size(s) "
            + ", ".join(_fmt_usd(_dec(s)) for s in ambiguous)
            + " make that size ambiguous; no depth estimate "
            "interpolates across it and both estimates are "
            "unknown."
        )
    elif duplicates:
        unresolved.append(
            f"{len(duplicates)} identical duplicate tier(s) were "
            "deduplicated deterministically; each exit size is "
            "counted once."
        )
    if usable and not curve_valid and not ambiguous:
        unresolved.append(
            "The usable tiers do not form a rising price-impact "
            "curve, so both depth estimates are unknown; the "
            "tier figures themselves stand as observed."
        )
    if untimed:
        unresolved.append(
            "Quote timestamp missing or unreadable for usable "
            "tier(s) at exit size(s) "
            + ", ".join(_fmt_usd(t["_sell"]) for t in untimed)
            + "; the timing of those quotes is unverified."
        )
    if (discovered and discovered > pools_measured
            and identity_verified is not False):
        unresolved.append(
            f"Exit depth in the other {discovered - pools_measured} "
            "discovered pools was not measured. Answering this could "
            "change the market-wide picture; it does not change this "
            "pool's measured figures."
        )
    if excluded:
        unresolved.append(
            f"{len(excluded)} quoted tier(s) were excluded from the "
            "depth curve because the route did not include the "
            "measured pool or no usable impact was recorded."
        )
    if failed:
        unresolved.append(
            f"{len(failed)} tier(s) could not be quoted; the depth "
            "curve rests on the tiers that quoted."
        )
    unresolved.append(
        "Quotes are point-in-time; depth at a later time was not "
        "measured. Re-quote before relying on these figures."
    )
    pool_rec = pool_record if isinstance(pool_record, dict) else {}
    obs = observation if isinstance(observation, dict) else {}
    current = obs.get("current_liquidity")
    current = current if isinstance(current, dict) else {}
    # Reserves are "observed" only as a coherent observation: a
    # readable figure, a readable observation timestamp, and an
    # OBSERVED classification. A figure missing any of those is
    # unavailable/unverified — never presented as observed, and
    # never as zero. No approved numeric staleness threshold
    # exists, so none is invented: alignment with the quote
    # window is disclosed exactly (state + seconds), and a
    # reserve time outside that window is flagged as not
    # simultaneous with the quotes without a staleness verdict.
    reserve_figure = _dec(current.get("liquidity_usd"))
    reserve_at = _parse_ts(current.get("observed_at_utc"))
    reserve_coherent = bool(
        reserve_figure is not None and reserve_figure >= 0
        and reserve_at is not None
        and current.get("classification") == "OBSERVED"
    )
    quote_times = sorted(
        ts for ts in (_parse_ts(t["quoted_at_utc"]) for t in usable)
        if ts is not None
    )
    if reserve_at is None or not quote_times:
        alignment_state = "unknown"
        alignment_delta = None
    elif quote_times[0] <= reserve_at <= quote_times[-1]:
        alignment_state = "aligned_with_quote_window"
        alignment_delta = 0
    else:
        alignment_state = "outside_quote_window"
        nearest = min(
            quote_times, key=lambda ts: abs((reserve_at - ts).total_seconds()))
        alignment_delta = int(
            (reserve_at - nearest).total_seconds())
    reserves_status = (
        "observed" if reserve_coherent
        else "unverified" if current.get("liquidity_usd") is not None
        else "unavailable"
    )
    if reserves_status == "observed":
        reserves_note = (
            "Reserves are what is in the pool's vaults at the "
            "stated times; executable depth is what an exit of a "
            "stated size realises. The two are never substituted "
            "for each other. A reserve figure without a current "
            "observation time, or classified unavailable, is "
            "stated as unavailable/unverified, never as zero."
        )
        if alignment_state == "outside_quote_window":
            reserves_note += (
                " The current-reserve observation at "
                f"{current.get('observed_at_utc')} is "
                f"{abs(alignment_delta)} second(s) "
                f"{'before' if alignment_delta < 0 else 'after'} "
                "the nearest exit quote, so reserves and depth "
                "were not observed simultaneously; no approved "
                "staleness threshold exists, so the age is "
                "disclosed rather than judged stale or fresh."
            )
        elif alignment_state == "unknown" and usable:
            reserves_note += (
                " Alignment with the exit quotes could not be "
                "established because a quote timestamp is "
                "missing or unreadable."
            )
    elif reserves_status == "unverified":
        missing = []
        if reserve_figure is None or reserve_figure < 0:
            missing.append("no readable reserve figure")
        if reserve_at is None:
            missing.append("no readable observation timestamp")
        if current.get("classification") != "OBSERVED":
            missing.append(
                "classification is "
                f"{current.get('classification') or 'missing'}, "
                "not OBSERVED")
        reserves_note = (
            "A current-reserve figure is present in this record "
            "but is unavailable/unverified as an observation ("
            + "; ".join(missing)
            + "), so it is not stated as observed reserves and "
            "never as zero; the depth figures rest on the "
            "quoted tiers."
        )
    else:
        reserves_note = (
            "Current reserves for this pool were not available in "
            "this record and are stated as unavailable, never as "
            "zero; the depth figures rest on the quoted tiers."
        )
    reserves = {
        "boundary_liquidity_usd": obs.get("boundary_liquidity_usd"),
        "boundary_classification": obs.get("classification"),
        "boundary_at_utc": obs.get("horizon_iso"),
        "current_liquidity_usd": current.get("liquidity_usd"),
        "current_observed_at_utc": current.get("observed_at_utc"),
        "current_classification": current.get("classification"),
        "status": reserves_status,
        "alignment_with_quotes": alignment_state,
        "alignment_delta_seconds": alignment_delta,
        "note": reserves_note,
    }
    if reserves_status != "observed":
        unresolved.append(
            "Current reserves for the measured pool are "
            "unavailable/unverified in this record."
        )
    elif alignment_state == "outside_quote_window":
        unresolved.append(
            "Current reserves were observed "
            f"{abs(alignment_delta)} second(s) "
            f"{'before' if alignment_delta < 0 else 'after'} the "
            "nearest exit quote, not simultaneously with the "
            "depth quotes; no approved staleness threshold "
            "exists, so the misalignment is disclosed, not "
            "judged."
        )
    size_words = {1: "one", 2: "two", 3: "three"}
    usable_count = len(usable)
    if usable_count == 3 and curve_valid:
        what_was_measured = (
            "What an exit realistically realises, and the price "
            "impact of exiting, at three exit sizes quoted on "
            "Jupiter (quote only — no swap was executed), plus the "
            "exit size implied for a 5% and a 10% price move in "
            "this pool by interpolation between those tiers."
        )
    elif usable:
        what_was_measured = (
            "What an exit realistically realises, and the price "
            "impact of exiting, at "
            f"{size_words.get(usable_count, usable_count)} "
            f"usable exit size{'s' if usable_count != 1 else ''} "
            "quoted on Jupiter (quote only — no swap was "
            "executed)"
            + (
                ", plus the exit size implied for a 5% and a 10% "
                "price move in this pool by interpolation between "
                "those tiers or as a bound beyond them."
                if curve_valid else
                ". The usable tiers do not form a rising "
                "price-impact curve, so no exit size for a 5% or "
                "10% price move is stated; both depth estimates "
                "are unknown."
            )
        )
    else:
        what_was_measured = (
            "No usable exit size was quoted for a measured pool, "
            "so executable exit depth was not measured."
        )
    return {
        "status": (
            "ok" if usable and not failed and not excluded
            and curve_valid and timing_verified
            and identity_verified is not False
            else "partial" if usable
            else "unknown"
        ),
        "classification": "OBSERVED" if usable else "UNKNOWN",
        "pool": pool,
        "pool_identity": {
            "address": pool,
            "dex": pool_rec.get("dex"),
            "base_asset": pool_rec.get("base_token_address"),
            "quote_asset": pool_rec.get("quote_token_address"),
            "measurable_candidate": pool_rec.get("measurable_candidate"),
        },
        "reserves": reserves,
        "what_was_measured": what_was_measured,
        "how_measured": (
            "Each tier exits the token amount that tier size represents "
            "at the CoinGecko spot price into SOL; realised USD "
            "prices the quoted SOL output at the CoinGecko SOL "
            "price. Price impact is Jupiter's reported figure. "
            "Interpolation is linear between measured tiers only; "
            "beyond the largest tier only a lower bound is stated."
        ),
        "spot_price_usd": ex.get("spot_price_usd"),
        "spot_source": ex.get("spot_source"),
        "coverage": {
            "pools_measured": pools_measured,
            "pools_discovered": discovered,
            "fraction_pct": (
                str((fraction * 100).quantize(Decimal("0.01")))
                if fraction is not None else None
            ),
            "gate_pct": "80",
            "gate_passed": gate_passed,
            "identity_verified": identity_verified,
            "duplicate_pool_identities_removed": duplicate_identities,
            "token_wide_claim_allowed": False,
            "gate_applies_to": (
                "token-wide manipulation-cost aggregation "
                "(separate capability), not liquidity coverage"
            ),
        },
        "scope_statement": scope_statement,
        "represents": (
            "Executable exit depth for the measured pool at the "
            "quote times — not headline reserves, not total "
            "liquidity, and not the whole market."
        ),
        "does_not_establish": DOES_NOT_ESTABLISH,
        "sensitivity": sensitivity,
        "tiers": tiers_public,
        "excluded_tiers": excluded,
        "duplicate_tiers": duplicates,
        "failed_tiers": failed,
        "depth_estimates": estimates,
        "token_wide": token_wide,
        "confidence": _confidence(
            usable_count=len(usable),
            failed_count=len(failed),
            excluded_count=len(excluded),
            coverage_fraction=fraction,
            curve_valid=curve_valid if usable else True,
            timing_verified=timing_verified,
            coverage_identity_verified=identity_verified,
        ),
        "unresolved": unresolved,
        "evidence_refs": (
            [r for r in ex["evidence_refs"] if isinstance(r, str)]
            if isinstance(ex.get("evidence_refs"), list) else []),
    }


def build_executable_liquidity_from_report(report: dict) -> dict:
    """Derive from a stored report dict (serve time / re-render).

    Discovered pools come from the stored identity pool list;
    tiers from the stored ``executability`` record. Nothing is
    fetched and the stored report is not mutated.
    """
    identity = report.get("identity") if isinstance(report, dict) else None
    pools = identity.get("pools") if isinstance(identity, dict) else None
    pools = pools if isinstance(pools, list) else None
    discovered = len(pools) if isinstance(pools, list) else None
    ex = report.get("executability") if isinstance(report, dict) else None
    pool_address = ex.get("pool") if isinstance(ex, dict) else None
    pool_record = next(
        (p for p in pools or []
         if isinstance(p, dict) and p.get("address") == pool_address),
        None,
    )
    observations = (
        report.get("liquidity_observations")
        if isinstance(report, dict) else None
    )
    observations = (
        observations if isinstance(observations, list) else [])
    observation = next(
        (o for o in observations
         if isinstance(o, dict) and o.get("pool") == pool_address),
        None,
    )
    return build_executable_liquidity(
        ex,
        pools_discovered=discovered,
        discovered_pool_addresses=(
            [p.get("address") if isinstance(p, dict) else None
             for p in pools]
            if isinstance(pools, list) else None
        ),
        pool_record=pool_record,
        observation=observation,
    )


def render_executable_liquidity_lines(
    executable_liquidity: dict | None,
) -> list[str]:
    """Markdown lines for the executable-exit-depth subsection."""
    lines = ["### Executable exit depth (measured pool)", ""]
    if not isinstance(executable_liquidity, dict):
        lines.append(
            "- Executable exit depth: UNKNOWN — it was not derived "
            "for this record."
        )
        lines.append("")
        return lines
    el = executable_liquidity
    coverage = el.get("coverage") or {}
    lines.append(f"- {el.get('scope_statement')}")
    if coverage.get("identity_verified") is False:
        lines.append(
            "- Coverage: unresolved — the measured pool is not "
            "established in the discovered-pool list, so no "
            "coverage fraction is stated; manipulation-cost "
            f"aggregation gate {coverage.get('gate_pct')}% — "
            "not passed."
        )
    else:
        discovered_label = coverage.get("pools_discovered")
        if discovered_label is None:
            discovered_label = "an unknown number of"
        lines.append(
            "- Coverage: exit depth measured for "
            f"{coverage.get('pools_measured')} of "
            f"{discovered_label} discovered pools"
            + (
                f" ({coverage.get('fraction_pct')}%)"
                if coverage.get("fraction_pct") is not None else ""
            )
            + f"; manipulation-cost aggregation gate {coverage.get('gate_pct')}% — "
            + ("passed." if coverage.get("gate_passed") else "not passed.")
        )
    identity = el.get("pool_identity") or {}
    lines.append(
        "- Pool: "
        f"`{identity.get('address') or 'UNKNOWN'}`"
        + (f" ({identity.get('dex')})" if identity.get("dex") else "")
        + f"; base asset `{identity.get('base_asset') or 'UNKNOWN'}`; "
        f"quote asset `{identity.get('quote_asset') or 'UNKNOWN'}`."
    )
    reserves = el.get("reserves") or {}
    lines.append(
        "- Reserves beside depth: current "
        + (
            f"{_fmt_usd(_dec(reserves.get('current_liquidity_usd')))} "
            f"observed {reserves.get('current_observed_at_utc')}"
            if reserves.get("status") == "observed"
            and reserves.get("current_observed_at_utc")
            else "UNKNOWN (unavailable/unverified in this record)"
        )
        + "; boundary "
        + (
            f"{_fmt_usd(_dec(reserves.get('boundary_liquidity_usd')))}"
            + (
                f" ({reserves.get('boundary_classification')})"
                if reserves.get("boundary_classification") else ""
            )
            if reserves.get("boundary_liquidity_usd") is not None
            and reserves.get("boundary_classification")
            not in (None, "UNAVAILABLE", "unavailable")
            else "UNKNOWN"
        )
        + f". {reserves.get('note') or ''}"
    )
    lines.append(f"- What was measured: {el.get('what_was_measured')}")
    lines.append(f"- How: {el.get('how_measured')}")
    lines.append(f"- Represents: {el.get('represents')}")
    sensitivity = el.get("sensitivity")
    if sensitivity:
        lines.append(f"- Sensitivity: {sensitivity['wording']}")
    for estimate in el.get("depth_estimates") or []:
        lines.append(
            f"- Depth at {estimate['target_impact_pct']}% impact "
            f"({estimate['method']}): {estimate['wording']}"
        )
    token_wide = el.get("token_wide") or {}
    if token_wide.get("statement"):
        lines.append(f"- {token_wide['statement']}")
    else:
        lines.append(
            "- Token-wide cost: UNKNOWN — "
            f"{token_wide.get('reason')}"
        )
    confidence = el.get("confidence") or {}
    for scope in ("per_pool", "market_scope"):
        entry = confidence.get(scope) or {}
        label = "Per-pool" if scope == "per_pool" else "Market-scope"
        lines.append(
            f"- {label} confidence: {entry.get('level')} — "
            f"{entry.get('basis')}"
        )
    for item in el.get("unresolved") or []:
        lines.append(f"- Unresolved: {item}")
    lines.append(
        f"- What this does not establish: {el.get('does_not_establish')}"
    )
    lines.append("")
    return lines
