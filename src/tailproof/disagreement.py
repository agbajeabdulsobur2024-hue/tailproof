"""Source disagreement detection (Insight 03).

Two sources can disagree about the same fact — the chain and the
indexer are the known example — and an evidence-led report must
SHOW both values, not resolve the conflict silently. This module
is the detector: a pure function over values the investigation
already collected. It makes no new calls, changes no verdict, no
classification, no evaluator semantics, and never declares a
winner. A genuine conflict makes the claim UNKNOWN, with both
values, both sources, and both UTC observation times in the
record.

Pairs compared (see the design in
``~/workspace/tailproof-four-tracks/insights-programme-2026-12-09/insight-03-disagreement/IMPLEMENT_REPORT.md``):

- ``token_decimals`` — CoinGecko ``get_token`` decimals vs Solana
  RPC ``get_mint_info`` decimals. Exact integer comparison;
  decimals are immutable, so timing skew cannot explain a
  mismatch.
- ``mint_authority`` / ``freeze_authority`` — Solana RPC
  ``get_mint_info`` authority vs CoinGecko. CoinGecko never
  measures authorities in this pipeline (no ``/info`` call, no
  authority field), so the CoinGecko side is unmeasured in every
  current investigation; the pair is covered as one side
  unmeasured, never as a disagreement. Optional
  ``coingecko_*_authority`` inputs let the comparison activate
  without a code change if a CoinGecko authority source is ever
  added by a separate, approved lane.
- ``pool_set`` — CoinGecko token→pools list vs the GeckoTerminal
  cross-check list. A set difference is a disagreement only when
  both sides are complete; an incomplete / truncated side cannot
  support a disagreement claim (its omissions may be pagination
  artefacts), so that side is unmeasured for the comparison.
- ``pool_coverage`` — market-overview pools vs pools with a
  liquidity observation. A coverage gap, never a disagreement:
  an unmeasured pool is one side unmeasured.

Outcomes: ``agree`` / ``disagree`` / ``one_side_unmeasured`` /
``both_unmeasured``. Pair-level classification: agreement on an
immutable value is VERIFIED; a disagreement is UNKNOWN; a
one-sided pair carries no pair-level classification (the single
measured side keeps its own classification elsewhere — the pair
record never downgrades it); both sides unmeasured is UNKNOWN.
The pool-set pair never claims completeness on agreement: both
lists read the same underlying data and neither surfaces inactive
pools (identified-only, D-19 scope).

A ``None`` authority is a measured value ("disabled (none)"),
never a missing value. Only a missing / failed lookup is
unmeasured.

Price verification (Ko-Rema Lane A, founder rulings 11 Dec 2026)
extends this module with ``pool_price_spot_vs_execution`` pairs:
the CoinGecko pool spot price against each Jupiter exit-tier
execution price for the measured pool, impact-adjusted. It
answers only whether the reported price is supported by an
independent market observation and whether the sources agree.
It makes no liquidity or market-resilience claim, and a price
disagreement is never labelled manipulation: the record states
the reason and the investigation status. Thresholds are the
founder-approved anchors: 100 bps material / 500 bps large
(D-4), a 60-second comparison window (D-5), a 10% material
movement (D-1, reported distinctly from the bps bands).
CoinGecko/GeckoTerminal agreement is corroboration (same
underlying data), never independent confirmation; Jupiter is
independent (own routing) (D-10). The spot observation time is
the CoinGecko request-log ``get_pool`` time (D-11); report
generation time is never substituted for it. The cross-source
CoinGecko/GeckoTerminal price pair is deferred (D-12): stored
GeckoTerminal pool entries carry no price, so no such pair is
manufactured from stale observations.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

OUTCOME_AGREE = "agree"
OUTCOME_DISAGREE = "disagree"
OUTCOME_ONE_SIDE_UNMEASURED = "one_side_unmeasured"
OUTCOME_BOTH_UNMEASURED = "both_unmeasured"

SECTION_NUMBER = 11
SECTION_TITLE = "Source disagreements"
SECTION_HEADING = f"## {SECTION_NUMBER}. {SECTION_TITLE}"

# Sentinel: the CoinGecko authority inputs were not supplied at
# all (unmeasured). Distinct from None, which would mean a
# measured "disabled (none)" authority.
_NOT_MEASURED = object()

_COINGECKO_TOKEN_SOURCE = (
    "CoinGecko `get_token` (on-chain token endpoint)"
)
_COINGECKO_POOLS_SOURCE = (
    "CoinGecko token→pools list (on-chain endpoint)"
)
_RPC_MINT_SOURCE = "Solana RPC `getAccountInfo` (mint account)"
_GECKOTERMINAL_SOURCE = (
    "GeckoTerminal token→pools cross-check (free keyless endpoint)"
)
# Route 3 invariant: the report markdown must never name
# GeckoTerminal unless a cross-check actually ran. When no
# cross-check ran at all (``geckoterminal_pools`` is None) the
# pool-set pair's second side is labelled neutrally instead —
# the pair still renders as unmeasured, with the absence visible.
_CROSS_CHECK_SOURCE = "Pool-list cross-check (second source)"
_OVERVIEW_SOURCE = "Market overview (identified pools)"
_MEASURED_SOURCE = "Liquidity observations (Route C measurements)"


def _source(*, source, measured, value, value_text, observed_at_utc,
            complete=True):
    return {
        "source": source,
        "measured": measured,
        "value": value,
        "value_text": value_text,
        "observed_at_utc": observed_at_utc,
        "complete": complete,
    }


def _record(*, pair_id, subject, outcome, classification, sources,
            note):
    return {
        "pair_id": pair_id,
        "subject": subject,
        "outcome": outcome,
        "classification": classification,
        "sources": sources,
        "note": note,
    }


def _authority_text(authority):
    """Display text for a measured authority: address, or disabled."""
    if authority is None:
        return "disabled (none)"
    return f"`{authority}`"


def _pool_list_text(addresses):
    if not addresses:
        return "no pools listed"
    return (
        f"{len(addresses)} pool(s): "
        + ", ".join(f"`{address}`" for address in addresses)
    )


def _decimals_pair(resolution, solana_mint, *, generated_at,
                   coingecko_observed_at):
    """CoinGecko decimals vs Solana RPC mint decimals."""
    cg_decimals = None
    cg_measured = False
    if resolution is not None:
        raw = getattr(resolution, "decimals", None)
        if isinstance(raw, int):
            cg_decimals = raw
            cg_measured = True
    rpc_decimals = None
    rpc_measured = False
    rpc_error = None
    if isinstance(solana_mint, dict):
        rpc_error = solana_mint.get("error")
        if not rpc_error and isinstance(
            solana_mint.get("decimals"), int
        ):
            rpc_decimals = solana_mint["decimals"]
            rpc_measured = True
    sources = [
        _source(
            source=_COINGECKO_TOKEN_SOURCE,
            measured=cg_measured,
            value=cg_decimals,
            value_text=(
                str(cg_decimals) if cg_measured
                else "not measured in this check"
            ),
            observed_at_utc=coingecko_observed_at,
        ),
        _source(
            source=_RPC_MINT_SOURCE,
            measured=rpc_measured,
            value=rpc_decimals,
            value_text=(
                str(rpc_decimals) if rpc_measured
                else (
                    f"mint lookup failed ({rpc_error})"
                    if rpc_error
                    else "no mint lookup ran in this check"
                )
            ),
            observed_at_utc=generated_at,
        ),
    ]
    if cg_measured and rpc_measured:
        if cg_decimals == rpc_decimals:
            return _record(
                pair_id="token_decimals",
                subject="Token decimals",
                outcome=OUTCOME_AGREE,
                classification="VERIFIED",
                sources=sources,
                note=(
                    "CoinGecko and Solana RPC agree the token has "
                    f"{cg_decimals} decimals. Decimals do not change "
                    "after mint creation, so the two reads agreeing "
                    "establishes the figure."
                ),
            )
        return _record(
            pair_id="token_decimals",
            subject="Token decimals",
            outcome=OUTCOME_DISAGREE,
            classification="UNKNOWN",
            sources=sources,
            note=(
                "CoinGecko reports "
                f"{cg_decimals} decimals and Solana RPC reports "
                f"{rpc_decimals} decimals. The two sources disagree, "
                "so the decimals figure is UNKNOWN from this check. "
                "This does not establish which source is right, or "
                "that either read is wrong in general — the reads "
                "were taken at different times (shown above)."
            ),
        )
    if not cg_measured and not rpc_measured:
        return _record(
            pair_id="token_decimals",
            subject="Token decimals",
            outcome=OUTCOME_BOTH_UNMEASURED,
            classification="UNKNOWN",
            sources=sources,
            note=(
                "Neither CoinGecko nor Solana RPC measured the "
                "token decimals in this check. Nothing is "
                "established about the decimals figure."
            ),
        )
    measured_side = (
        "CoinGecko" if cg_measured else "Solana RPC"
    )
    return _record(
        pair_id="token_decimals",
        subject="Token decimals",
        outcome=OUTCOME_ONE_SIDE_UNMEASURED,
        classification=None,
        sources=sources,
        note=(
            f"Only {measured_side} measured the token decimals, "
            "so the two sources cannot be compared. The measured "
            "value stands on its own; this does not establish the "
            "other source would agree."
        ),
    )


def _authority_pair(*, pair_id, subject, rpc_authority, rpc_measured,
                    rpc_error, coingecko_authority, generated_at,
                    coingecko_observed_at):
    """One authority pair (mint or freeze).

    ``coingecko_authority`` is the ``_NOT_MEASURED`` sentinel
    unless a CoinGecko authority source supplied a value (an
    address string, or None for a measured "disabled"). The RPC
    side is measured when the mint lookup ran without error —
    including when the authority itself is None (disabled).
    """
    cg_measured = coingecko_authority is not _NOT_MEASURED
    sources = [
        _source(
            source=(
                "CoinGecko (no authority source in this pipeline)"
            ),
            measured=cg_measured,
            value=(
                coingecko_authority if cg_measured else None
            ),
            value_text=(
                _authority_text(coingecko_authority)
                if cg_measured
                else (
                    "not measured — CoinGecko returns no mint or "
                    "freeze authority in this investigation"
                )
            ),
            observed_at_utc=(
                coingecko_observed_at if cg_measured else None
            ),
        ),
        _source(
            source=_RPC_MINT_SOURCE,
            measured=rpc_measured,
            value=rpc_authority if rpc_measured else None,
            value_text=(
                _authority_text(rpc_authority) if rpc_measured
                else (
                    f"mint lookup failed ({rpc_error})"
                    if rpc_error
                    else "no mint lookup ran in this check"
                )
            ),
            observed_at_utc=generated_at if rpc_measured else None,
        ),
    ]
    if cg_measured and rpc_measured:
        if coingecko_authority == rpc_authority:
            return _record(
                pair_id=pair_id,
                subject=subject,
                outcome=OUTCOME_AGREE,
                classification="VERIFIED",
                sources=sources,
                note=(
                    "CoinGecko and Solana RPC agree on the "
                    f"{subject.lower()}. Authorities do not change "
                    "without an on-chain transaction, so the two "
                    "reads agreeing establishes the value."
                ),
            )
        return _record(
            pair_id=pair_id,
            subject=subject,
            outcome=OUTCOME_DISAGREE,
            classification="UNKNOWN",
            sources=sources,
            note=(
                "CoinGecko and Solana RPC disagree on the "
                f"{subject.lower()}. The two sources disagree, so "
                f"the {subject.lower()} is UNKNOWN from this "
                "check. This does not establish which source is "
                "right, and neither value is treated as the "
                "correct one."
            ),
        )
    if not cg_measured and not rpc_measured:
        return _record(
            pair_id=pair_id,
            subject=subject,
            outcome=OUTCOME_BOTH_UNMEASURED,
            classification="UNKNOWN",
            sources=sources,
            note=(
                f"Neither source measured the {subject.lower()} "
                "in this check. Nothing is established about it."
            ),
        )
    return _record(
        pair_id=pair_id,
        subject=subject,
        outcome=OUTCOME_ONE_SIDE_UNMEASURED,
        classification=None,
        sources=sources,
        note=(
            f"Only Solana RPC measured the {subject.lower()}, so "
            "the two sources cannot be compared. The measured "
            "value stands on its own (see the risk-relevant facts, "
            "§10); this does not establish CoinGecko would agree, "
            "and no value is treated as the correct one."
        ),
    )


def _pool_set_pair(resolution, geckoterminal_pools, *,
                   coingecko_observed_at):
    """CoinGecko pool list vs GeckoTerminal cross-check list."""
    cg_addresses: list[str] = []
    cg_measured = False
    cg_complete = False
    if resolution is not None:
        pools = getattr(resolution, "pools", None) or []
        cg_addresses = sorted({
            p.address for p in pools
            if getattr(p, "address", None)
        })
        cg_measured = getattr(resolution, "pools_error", None) is None
        cg_complete = bool(getattr(resolution, "pools_complete", False))
    gt_addresses: list[str] = []
    gt_measured = False
    gt_complete = False
    gt_status = None
    gt_error = None
    gt_observed_at = None
    # A cross-check record exists only when the cross-check
    # actually ran (ok, failed, or empty after retries). When it
    # is None no cross-check ran, and nothing in this record may
    # name the provider (Route 3 "no GT copy" invariant).
    gt_ran = isinstance(geckoterminal_pools, dict)
    if isinstance(geckoterminal_pools, dict):
        gt_status = geckoterminal_pools.get("status")
        gt_error = geckoterminal_pools.get("error")
        gt_observed_at = geckoterminal_pools.get("observed_at_utc")
        if gt_status == "ok":
            gt_measured = True
            gt_complete = not bool(
                geckoterminal_pools.get("truncated")
            )
            pools = geckoterminal_pools.get("pools") or []
            gt_addresses = sorted({
                p.get("address") for p in pools
                if isinstance(p, dict) and p.get("address")
            })
    sources = [
        _source(
            source=_COINGECKO_POOLS_SOURCE,
            measured=cg_measured,
            value=cg_addresses if cg_measured else None,
            value_text=(
                _pool_list_text(cg_addresses) if cg_measured
                else "pool discovery failed in this check"
            ),
            observed_at_utc=coingecko_observed_at,
            complete=cg_complete,
        ),
        _source(
            source=(
                _GECKOTERMINAL_SOURCE if gt_ran
                else _CROSS_CHECK_SOURCE
            ),
            measured=gt_measured,
            value=gt_addresses if gt_measured else None,
            value_text=(
                _pool_list_text(gt_addresses) if gt_measured
                else (
                    f"cross-check {gt_status or 'did not run'}"
                    + (
                        f" — {gt_error}"
                        if gt_error else ""
                    )
                )
            ),
            observed_at_utc=gt_observed_at,
            complete=gt_complete,
        ),
    ]
    if not cg_measured and not gt_measured:
        return _record(
            pair_id="pool_set",
            subject="Pool list",
            outcome=OUTCOME_BOTH_UNMEASURED,
            classification="UNKNOWN",
            sources=sources,
            note=(
                "Neither CoinGecko nor "
                + (
                    "GeckoTerminal"
                    if gt_ran
                    else "the pool-list cross-check"
                )
                + " produced a pool list in this check. Nothing "
                "is established about the pool list."
            ),
        )
    if cg_measured and gt_measured and cg_complete and gt_complete:
        if set(cg_addresses) == set(gt_addresses):
            return _record(
                pair_id="pool_set",
                subject="Pool list",
                outcome=OUTCOME_AGREE,
                classification=None,
                sources=sources,
                note=(
                    "CoinGecko and GeckoTerminal list the same "
                    f"{len(cg_addresses)} pool(s). That agreement "
                    "does not establish the list is complete — "
                    "both read the same underlying data, neither "
                    "surfaces inactive pools, and the list is "
                    "identified-only (D-19 scope). No pool was "
                    "added or removed on the basis of this "
                    "comparison."
                ),
            )
        only_cg = sorted(set(cg_addresses) - set(gt_addresses))
        only_gt = sorted(set(gt_addresses) - set(cg_addresses))
        return _record(
            pair_id="pool_set",
            subject="Pool list",
            outcome=OUTCOME_DISAGREE,
            classification="UNKNOWN",
            sources=sources,
            note=(
                "CoinGecko lists "
                f"{len(cg_addresses)} pool(s); GeckoTerminal lists "
                f"{len(gt_addresses)} pool(s); "
                f"{len(only_cg)} only in CoinGecko"
                + (
                    f" ({', '.join(only_cg)})"
                    if only_cg else ""
                )
                + f"; {len(only_gt)} only in GeckoTerminal"
                + (
                    f" ({', '.join(only_gt)})"
                    if only_gt else ""
                )
                + ". The complete pool list is UNKNOWN from this "
                "check. This does not establish either list is "
                "wrong — either list may lag, or a pool may have "
                "been created between the two reads. No pool was "
                "added or removed on the basis of this comparison."
            ),
        )
    incomplete_side = (
        "CoinGecko" if cg_measured and not cg_complete
        else "GeckoTerminal" if gt_measured and not gt_complete
        else "CoinGecko" if not cg_measured
        else "GeckoTerminal" if gt_ran
        else "cross-check"
    )
    return _record(
        pair_id="pool_set",
        subject="Pool list",
        outcome=OUTCOME_ONE_SIDE_UNMEASURED,
        classification=None,
        sources=sources,
        note=(
            f"The {incomplete_side} list is "
            + (
                "incomplete (truncated or pool discovery "
                "incomplete)"
                if (cg_measured or gt_measured)
                and not (cg_complete and gt_complete)
                and (cg_measured and gt_measured)
                else "not available"
            )
            + ", so its omissions cannot be treated as a "
            "disagreement. The comparison covers only the lists "
            "as observed; the complete pool list is UNKNOWN from "
            "this check."
        ),
    )


def _pool_coverage_pair(resolution, observations, *, generated_at):
    """Market-overview pools vs pools with a liquidity observation.

    A coverage gap, never a disagreement: outcome is agree when
    every identified pool has an observation, else one side
    unmeasured (the unmeasured pools listed). An observation for
    a pool outside the overview is listed, never dropped.
    """
    overview: list[str] = []
    overview_measured = False
    if resolution is not None:
        pools = getattr(resolution, "pools", None) or []
        overview = sorted({
            p.address for p in pools
            if getattr(p, "address", None)
        })
        overview_measured = (
            getattr(resolution, "pools_error", None) is None
        )
    measured: list[str] = []
    for obs in observations or []:
        pool = getattr(obs, "pool", None)
        error = getattr(obs, "error", None)
        if pool and error is None:
            measured.append(pool)
    measured = sorted(set(measured))
    unmeasured = sorted(set(overview) - set(measured))
    extra = sorted(set(measured) - set(overview))
    sources = [
        _source(
            source=_OVERVIEW_SOURCE,
            measured=overview_measured,
            value=overview if overview_measured else None,
            value_text=(
                _pool_list_text(overview) if overview_measured
                else "pool discovery failed in this check"
            ),
            observed_at_utc=generated_at,
        ),
        _source(
            source=_MEASURED_SOURCE,
            measured=True,
            value=measured,
            value_text=_pool_list_text(measured),
            observed_at_utc=generated_at,
        ),
    ]
    if not overview_measured:
        return _record(
            pair_id="pool_coverage",
            subject="Pool coverage",
            outcome=OUTCOME_BOTH_UNMEASURED,
            classification="UNKNOWN",
            sources=sources,
            note=(
                "The market overview produced no pool list in this "
                "check, so coverage cannot be assessed. Nothing is "
                "established about which pools were measured."
            ),
        )
    if not unmeasured:
        note = (
            "Every pool in the market overview "
            f"({len(overview)}) has a liquidity observation."
        )
        if extra:
            note += (
                " In addition, "
                f"{len(extra)} measured pool(s) sit outside the "
                "overview list: "
                + ", ".join(f"`{a}`" for a in extra)
                + ". Their observations stand on their own."
            )
        return _record(
            pair_id="pool_coverage",
            subject="Pool coverage",
            outcome=OUTCOME_AGREE,
            classification="VERIFIED",
            sources=sources,
            note=note,
        )
    return _record(
        pair_id="pool_coverage",
        subject="Pool coverage",
        outcome=OUTCOME_ONE_SIDE_UNMEASURED,
        classification=None,
        sources=sources,
        note=(
            f"{len(measured)} of {len(overview)} identified "
            "pool(s) have a liquidity observation. The remaining "
            f"{len(unmeasured)} pool(s) are unmeasured — not "
            "absent, and not measured as zero: "
            + ", ".join(f"`{a}`" for a in unmeasured)
            + ". Their liquidity is UNKNOWN from this check."
            + (
                " In addition, "
                f"{len(extra)} measured pool(s) sit outside the "
                "overview list: "
                + ", ".join(f"`{a}`" for a in extra)
                + "."
                if extra else ""
            )
        ),
    )

# -- price verification (Ko-Rema Lane A) -----------------------------
#
# Founder-approved anchors (11 Dec 2026): D-4 materiality bands,
# D-5 comparison window, D-1 material movement. Do not change
# these values without a founder decision.
PRICE_MATERIAL_BPS = Decimal("100")
PRICE_LARGE_BPS = Decimal("500")
PRICE_COMPARISON_WINDOW_SECONDS = 60
PRICE_MATERIAL_MOVEMENT_PCT = Decimal("10")

PRICE_PAIR_ID = "pool_price_spot_vs_execution"
_SPOT_SOURCE = "CoinGecko `get_pool` spot price (measured pool)"
_JUPITER_SOURCE = "Jupiter Swap API v1 execution price (independent routing)"


# Input sanity bound for parsed prices / percent impacts, not a
# methodology threshold: no USD-per-token price or percent impact
# approaches 10**19, and none is as small as 10**-100. A value
# outside this range (e.g. 1e999) is a data-quality event treated
# as unmeasured, like a missing or zero price — it must never
# reach comparisons or quantize, where non-finite and absurd-
# magnitude Decimals raise InvalidOperation and crash report
# generation.
_MAX_PARSED_ADJUSTED = 18
_MIN_PARSED_ADJUSTED = -100


def _parse_decimal(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value))
    except InvalidOperation:
        return None
    if not parsed.is_finite():
        return None
    if parsed != 0 and not (
        _MIN_PARSED_ADJUSTED <= parsed.adjusted()
        <= _MAX_PARSED_ADJUSTED
    ):
        return None
    return parsed


def _parse_utc(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _fmt_bps(value):
    # Quantize under the default 28-digit context raises
    # InvalidOperation once the integer part needs more than 26
    # digits (adjusted exponent >= 26), which a ratio against a
    # tiny spot price can still produce from in-bound inputs.
    # Scientific notation keeps such a residual representable and
    # Decimal-parseable instead of crashing.
    if value != 0 and value.adjusted() >= 26:
        return f"{value:+.2E}"
    return f"{value.quantize(Decimal('0.01')):+.2f}"


def _price_record(*, pair_id, subject, outcome, classification,
                  sources, note, verification):
    record = _record(
        pair_id=pair_id, subject=subject, outcome=outcome,
        classification=classification, sources=sources, note=note,
    )
    record["price_verification"] = verification
    return record


def _verification(*, pool, tier_usd, spot_price, jupiter_price,
                  spot_observed_at, quoted_at, gap_seconds,
                  difference, equivalent, equivalence_reasons,
                  band, resolution_status, resolution_reason,
                  confidence):
    """The frozen comparison contract plus the seven fields.

    Every field is always present; a missing input is recorded
    as None with the reason, never silently completed.
    """
    exceeds = band in ("material", "large")
    return {
        # Frozen contract.
        "pool": pool,
        "market_identity": (
            f"measured pool `{pool}`" if pool else None
        ),
        "tier_usd": tier_usd,
        "sources": {
            "spot": _SPOT_SOURCE,
            "execution": _JUPITER_SOURCE,
            "independence": "independent",
            "independence_note": (
                "Jupiter's price comes from its own routing and "
                "quote, so agreement with the CoinGecko spot is "
                "independent support. CoinGecko and GeckoTerminal "
                "read the same underlying data: agreement between "
                "them would be corroboration, not independent "
                "confirmation, and no GeckoTerminal price pair is "
                "reported (deferred, D-12)."
            ),
        },
        "observed_prices_usd": {
            "spot": str(spot_price) if spot_price is not None else None,
            "execution": (
                str(jupiter_price)
                if jupiter_price is not None else None
            ),
            "basis": "USD per token",
        },
        "observed_at_utc": {
            "spot": spot_observed_at,
            "spot_time_source": (
                "CoinGecko request log (`get_pool` read)"
                if spot_observed_at else None
            ),
            "execution": quoted_at,
            "gap_seconds": gap_seconds,
            "comparison_window_seconds":
                PRICE_COMPARISON_WINDOW_SECONDS,
            "within_window": (
                gap_seconds is not None
                and abs(gap_seconds)
                <= PRICE_COMPARISON_WINDOW_SECONDS
            ),
        },
        "difference": difference,
        "comparable": equivalent,
        "equivalence": {
            "equivalent": equivalent,
            "reasons": equivalence_reasons,
        },
        "materiality": {
            "threshold_bps": str(PRICE_MATERIAL_BPS),
            "large_threshold_bps": str(PRICE_LARGE_BPS),
            "exceeds_materiality": exceeds,
            "band": band,
            "material_movement_threshold_pct":
                str(PRICE_MATERIAL_MOVEMENT_PCT),
            # D-1 is a finding about comparable observations
            # only: a non-comparable pair never flags material
            # movement, however large the raw residual arithmetic.
            "material_movement": (
                equivalent
                and difference is not None
                and difference.get("residual_bps") is not None
                and abs(Decimal(difference["residual_bps"]))
                >= PRICE_MATERIAL_MOVEMENT_PCT * 100
            ),
        },
        "resolution_status": resolution_status,
        "resolution_reason": resolution_reason,
        "confidence": confidence,
        # The seven record fields, named as specified.
        "pools_sources": (
            f"CoinGecko spot vs Jupiter ${tier_usd}-tier execution "
            f"price, pool `{pool}`"
            if tier_usd is not None and pool
            else "CoinGecko spot vs Jupiter execution price"
        ),
        "prices_compared": {
            "spot_usd_per_token": (
                str(spot_price) if spot_price is not None else None
            ),
            "execution_usd_per_token": (
                str(jupiter_price)
                if jupiter_price is not None else None
            ),
        },
        "equivalent": equivalent,
        "exceeds_materiality": exceeds,
    }


def _price_pair_unmeasured(*, pool, spot_price, spot_observed_at,
                           reason, outcome):
    sources = [
        _source(
            source=_SPOT_SOURCE,
            measured=spot_price is not None,
            value=str(spot_price) if spot_price is not None else None,
            value_text=(
                f"${spot_price} per token"
                if spot_price is not None
                else "not measured in this check"
            ),
            observed_at_utc=spot_observed_at,
        ),
        _source(
            source=_JUPITER_SOURCE, measured=False, value=None,
            value_text="no Jupiter execution price in this check",
            observed_at_utc=None,
        ),
    ]
    verification = _verification(
        pool=pool, tier_usd=None, spot_price=spot_price,
        jupiter_price=None, spot_observed_at=spot_observed_at,
        quoted_at=None, gap_seconds=None, difference=None,
        equivalent=False, equivalence_reasons=[reason],
        band="not_assessed",
        resolution_status="insufficient_evidence",
        resolution_reason=reason, confidence="insufficient",
    )
    return _price_record(
        pair_id=PRICE_PAIR_ID,
        subject="Pool price: spot vs execution",
        outcome=outcome,
        classification=(
            "UNKNOWN" if outcome == OUTCOME_BOTH_UNMEASURED else None
        ),
        sources=sources,
        note=(
            f"{reason} The reported price is therefore not "
            "independently verified in this check; that is an "
            "absence of a comparison, not evidence the price is "
            "wrong. Nothing here establishes anything about "
            "liquidity or how much could be bought or sold."
        ),
        verification=verification,
    )


def _price_tier_pair(*, pool, spot_price, spot_observed_at, tier,
                     decimals_disagree):
    sell_usd = tier.get("sell_usd")
    jupiter_price = _parse_decimal(tier.get("jupiter_price_usd"))
    quoted_at = tier.get("quoted_at_utc") or None
    impact_pct = _parse_decimal(tier.get("price_impact_pct"))
    route = tier.get("route_pool_addresses") or []
    spot_time = _parse_utc(spot_observed_at)
    quote_time = _parse_utc(quoted_at)
    gap_seconds = (
        (quote_time - spot_time).total_seconds()
        if spot_time is not None and quote_time is not None else None
    )
    if gap_seconds is not None and gap_seconds == int(gap_seconds):
        gap_seconds = int(gap_seconds)

    reasons = []
    equivalent = True
    if decimals_disagree:
        equivalent = False
        reasons.append(
            "token decimals are in disagreement, which voids the "
            "price comparison first — a price built on disputed "
            "decimals is not a price"
        )
    if not pool or route != [pool] or not tier.get(
        "route_uses_measurable_pool"
    ):
        equivalent = False
        reasons.append(
            "the Jupiter route is not solely the measured pool "
            f"(route: {', '.join(route) if route else 'not recorded'}), "
            "so the execution price is not this pool's price alone"
        )
    else:
        reasons.append("same pool: the Jupiter route is the measured pool")
    if spot_price is None or spot_price <= 0:
        equivalent = False
        reasons.append(
            "no usable CoinGecko spot price was measured (a missing "
            "or zero price is a data-quality event, not a disagreement)"
        )
    if jupiter_price is None or jupiter_price <= 0:
        equivalent = False
        reasons.append(
            "no usable Jupiter execution price was measured for "
            "this tier"
        )
    if spot_observed_at is None or spot_time is None:
        equivalent = False
        reasons.append(
            "the spot observation time is not recorded (the "
            "CoinGecko request-log `get_pool` time is unavailable); "
            "report generation time is never substituted for it, "
            "so simultaneity cannot be established"
        )
    elif quoted_at is None or quote_time is None:
        equivalent = False
        reasons.append("the Jupiter quote time is not recorded")
    elif abs(gap_seconds) > PRICE_COMPARISON_WINDOW_SECONDS:
        equivalent = False
        reasons.append(
            f"observations are {abs(gap_seconds):g} seconds apart, "
            f"outside the {PRICE_COMPARISON_WINDOW_SECONDS}-second "
            "comparison window; they are not presented as "
            "simultaneous and a stale read is not a disagreement"
        )
    else:
        reasons.append(
            f"observations are {abs(gap_seconds):g} seconds apart, "
            f"within the {PRICE_COMPARISON_WINDOW_SECONDS}-second window"
        )
    if impact_pct is None:
        equivalent = False
        reasons.append(
            "Jupiter's price impact for this tier was not recorded, "
            "so the execution price cannot be impact-adjusted; "
            "comparing it raw would mostly compare the sale itself"
        )
    else:
        reasons.append(
            "execution price impact-adjusted using Jupiter's "
            "recorded price impact for this tier"
        )

    difference = None
    residual = None
    if (
        spot_price is not None and spot_price > 0
        and jupiter_price is not None and jupiter_price > 0
    ):
        gap_bps = (jupiter_price - spot_price) / spot_price * 10000
        impact_bps = (
            impact_pct * 100 if impact_pct is not None else None
        )
        residual = (
            gap_bps + impact_bps if impact_bps is not None else None
        )
        difference = {
            "absolute_usd": str(jupiter_price - spot_price),
            "percent": str(gap_bps / 100),
            "gap_bps": _fmt_bps(gap_bps),
            "impact_bps": (
                _fmt_bps(impact_bps) if impact_bps is not None else None
            ),
            "residual_bps": (
                _fmt_bps(residual) if residual is not None else None
            ),
        }

    sources = [
        _source(
            source=_SPOT_SOURCE,
            measured=spot_price is not None and spot_price > 0,
            value=str(spot_price) if spot_price is not None else None,
            value_text=(
                f"${spot_price} per token"
                if spot_price is not None
                else "not measured in this check"
            ),
            observed_at_utc=spot_observed_at,
        ),
        _source(
            source=_JUPITER_SOURCE,
            measured=jupiter_price is not None and jupiter_price > 0,
            value=(
                str(jupiter_price)
                if jupiter_price is not None else None
            ),
            value_text=(
                f"${jupiter_price} per token (${sell_usd} tier)"
                if jupiter_price is not None
                else "not measured in this check"
            ),
            observed_at_utc=quoted_at,
        ),
    ]
    subject = f"Pool price: spot vs execution (${sell_usd} tier)"
    pair_id = f"{PRICE_PAIR_ID}:{sell_usd}"

    if not equivalent or residual is None:
        reason = "; ".join(
            r for r in reasons
            if not r.startswith(("same pool", "observations are"))
            and "impact-adjusted using" not in r
        ) or "the observations are not comparable"
        verification = _verification(
            pool=pool, tier_usd=sell_usd, spot_price=spot_price,
            jupiter_price=jupiter_price,
            spot_observed_at=spot_observed_at, quoted_at=quoted_at,
            gap_seconds=gap_seconds, difference=difference,
            equivalent=False, equivalence_reasons=reasons,
            band="not_assessed",
            resolution_status="insufficient_evidence",
            resolution_reason=(
                f"Not comparable: {reason}. What would resolve it: "
                "a fresh pair of observations meeting the "
                "equivalence conditions."
            ),
            confidence="insufficient",
        )
        return _price_record(
            pair_id=pair_id, subject=subject,
            outcome=OUTCOME_ONE_SIDE_UNMEASURED, classification=None,
            sources=sources,
            note=(
                "These two prices cannot be compared because "
                f"{reason}. A non-equivalent comparison never "
                "produces a disagreement finding, and nothing here "
                "establishes the reported price is wrong."
            ),
            verification=verification,
        )

    magnitude = abs(residual)
    if magnitude > PRICE_LARGE_BPS:
        band = "large"
    elif magnitude > PRICE_MATERIAL_BPS:
        band = "material"
    else:
        band = "below_materiality"
    residual_text = f"{_fmt_bps(residual)} bps"
    if band == "below_materiality":
        verification = _verification(
            pool=pool, tier_usd=sell_usd, spot_price=spot_price,
            jupiter_price=jupiter_price,
            spot_observed_at=spot_observed_at, quoted_at=quoted_at,
            gap_seconds=gap_seconds, difference=difference,
            equivalent=True, equivalence_reasons=reasons, band=band,
            resolution_status="resolved",
            resolution_reason=(
                "No disagreement to resolve: the impact-adjusted "
                f"residual ({residual_text}) is within the "
                f"{PRICE_MATERIAL_BPS} bps materiality threshold; "
                "the remainder is the expected spread/fee remainder."
            ),
            confidence="moderate",
        )
        return _price_record(
            pair_id=pair_id, subject=subject,
            outcome=OUTCOME_AGREE, classification=None,
            sources=sources,
            note=(
                "Observed: the CoinGecko spot and the independent "
                f"Jupiter ${sell_usd}-tier execution price agree "
                f"within materiality after impact adjustment "
                f"(residual {residual_text}, threshold "
                f"{PRICE_MATERIAL_BPS} bps). Inferred: the reported "
                "price is supported by an independent market "
                "observation. Unknown: agreement does not establish "
                "the price is correct — two reads can share a stale "
                "pool state — and it establishes nothing about "
                "liquidity or how much could be bought or sold."
            ),
            verification=verification,
        )

    movement = (
        " It also reaches the 10% material-movement threshold."
        if magnitude >= PRICE_MATERIAL_MOVEMENT_PCT * 100 else ""
    )
    verification = _verification(
        pool=pool, tier_usd=sell_usd, spot_price=spot_price,
        jupiter_price=jupiter_price,
        spot_observed_at=spot_observed_at, quoted_at=quoted_at,
        gap_seconds=gap_seconds, difference=difference,
        equivalent=True, equivalence_reasons=reasons, band=band,
        resolution_status="unresolved",
        resolution_reason=(
            f"A {band} disagreement (residual {residual_text}) "
            "between equivalent observations. Stale reads, trade "
            "size/impact, and pool composition were excluded by "
            "the equivalence conditions; genuine market "
            "fragmentation and other causes remain possible and "
            "were not established. The disagreement is unexplained "
            "on this evidence — that is the terminal wording. "
            "What would resolve it: fresh equivalent observations "
            "showing whether the gap persists."
        ),
        confidence="low",
    )
    return _price_record(
        pair_id=pair_id, subject=subject,
        outcome=OUTCOME_DISAGREE, classification="UNKNOWN",
        sources=sources,
        note=(
            "Observed: the CoinGecko spot and the independent "
            f"Jupiter ${sell_usd}-tier execution price disagree by "
            f"{residual_text} after impact adjustment, a {band} "
            f"disagreement (material above {PRICE_MATERIAL_BPS} "
            f"bps, large above {PRICE_LARGE_BPS} bps).{movement} "
            "The pool price is therefore UNKNOWN from this check: "
            "neither source is treated as the correct one. A price "
            "disagreement is not, by itself, evidence of "
            "manipulation or of any actor's intent; thin or "
            "fragmented markets can price the same token "
            "differently. Unknown: which price, if either, "
            "describes the market, and why they differ."
        ),
        verification=verification,
    )


def price_verification_records(executability, *,
                               spot_observed_at_utc=None,
                               decimals_disagree=False):
    """Price-verification pairs from the executability record.

    Pure over values already collected: the CoinGecko spot and
    the Jupiter tier execution prices stored in ``executability``
    (or None when no exit simulation ran). ``spot_observed_at_utc``
    is the CoinGecko request-log ``get_pool`` time for the
    measured pool (D-11), or None when unavailable — never the
    report generation time. Always returns at least one record,
    so an unmeasured comparison is visible, never silent.
    """
    if not isinstance(executability, dict):
        return [_price_pair_unmeasured(
            pool=None, spot_price=None, spot_observed_at=None,
            reason=(
                "No exit simulation ran in this check, so no "
                "independent execution price was observed."
            ),
            outcome=OUTCOME_BOTH_UNMEASURED,
        )]
    pool = executability.get("pool")
    spot_price = _parse_decimal(executability.get("spot_price_usd"))
    tiers = [
        t for t in (executability.get("tiers") or [])
        if isinstance(t, dict)
    ]
    if not tiers:
        reason = executability.get("reason")
        return [_price_pair_unmeasured(
            pool=pool, spot_price=spot_price,
            spot_observed_at=spot_observed_at_utc,
            reason=(
                "No Jupiter tier was quoted in this check"
                + (f" ({reason})" if reason else "")
                + ", so there is no independent execution price "
                "to compare with the spot."
            ),
            outcome=(
                OUTCOME_ONE_SIDE_UNMEASURED
                if spot_price is not None
                else OUTCOME_BOTH_UNMEASURED
            ),
        )]
    return [
        _price_tier_pair(
            pool=pool, spot_price=spot_price,
            spot_observed_at=spot_observed_at_utc, tier=tier,
            decimals_disagree=decimals_disagree,
        )
        for tier in tiers
    ]



def detect_disagreements(
    *,
    resolution=None,
    solana_mint=None,
    geckoterminal_pools=None,
    observations=None,
    generated_at,
    coingecko_mint_authority=_NOT_MEASURED,
    coingecko_freeze_authority=_NOT_MEASURED,
    executability=None,
    spot_observed_at_utc=None,
) -> list[dict]:
    """Compare the source pairs for one investigation.

    ``resolution`` is the ``TokenResolution`` (or None when
    identity resolution did not run); ``solana_mint`` the RPC
    mint record (``{"error": ...}`` when the lookup failed, None
    when no lookup ran); ``geckoterminal_pools`` the Route 3
    cross-check record (or None); ``observations`` the Route C
    liquidity observations; ``generated_at`` the report
    generation time (UTC, ISO seconds), used as the observation
    time for reads whose own read time the pipeline does not
    record (the Solana mint read; the pool-coverage sides).

    Always returns one record per pair, in pair order, so a pair
    with no data on either side is visible as
    ``both_unmeasured``, never silent. Pure: no I/O, no new
    calls, no mutation of the inputs.
    """
    pools_response = (
        getattr(resolution, "pools_response", None)
        if resolution is not None else None
    )
    coingecko_observed_at = (
        pools_response.get("observed_at")
        if isinstance(pools_response, dict)
        else None
    ) or generated_at
    rpc_error = (
        solana_mint.get("error")
        if isinstance(solana_mint, dict) else None
    )
    rpc_measured = isinstance(solana_mint, dict) and not rpc_error
    rpc_mint_auth = (
        solana_mint.get("mint_authority") if rpc_measured else None
    )
    rpc_freeze_auth = (
        solana_mint.get("freeze_authority") if rpc_measured else None
    )
    decimals = _decimals_pair(
            resolution, solana_mint,
            generated_at=generated_at,
            coingecko_observed_at=coingecko_observed_at,
        )
    return [
        decimals,
        _authority_pair(
            pair_id="mint_authority",
            subject="Mint authority",
            rpc_authority=rpc_mint_auth,
            rpc_measured=rpc_measured,
            rpc_error=rpc_error,
            coingecko_authority=coingecko_mint_authority,
            generated_at=generated_at,
            coingecko_observed_at=coingecko_observed_at,
        ),
        _authority_pair(
            pair_id="freeze_authority",
            subject="Freeze authority",
            rpc_authority=rpc_freeze_auth,
            rpc_measured=rpc_measured,
            rpc_error=rpc_error,
            coingecko_authority=coingecko_freeze_authority,
            generated_at=generated_at,
            coingecko_observed_at=coingecko_observed_at,
        ),
        _pool_set_pair(
            resolution, geckoterminal_pools,
            coingecko_observed_at=coingecko_observed_at,
        ),
        _pool_coverage_pair(
            resolution, observations, generated_at=generated_at,
        ),
    ] + price_verification_records(
        executability,
        spot_observed_at_utc=spot_observed_at_utc,
        decimals_disagree=decimals["outcome"] == OUTCOME_DISAGREE,
    )


def render_disagreement_section(disagreements: list[dict]):
    """Render report §11 from detector records.

    Returns ``(markdown_lines, json_records)``: the Markdown
    section lines and the identical JSON records, rendered from
    the same list so the two cannot disagree. The JSON records
    are deep copies — callers may store them without the
    Markdown render mutating them, or vice versa.
    """
    lines = [SECTION_HEADING, ""]
    lines.append(
        "Where two sources report the same fact, both values are "
        "shown with their source and observation time (UTC). A "
        "genuine disagreement makes the claim UNKNOWN — neither "
        "source is treated as the correct one, and no value is "
        "resolved silently. A pair with one side unmeasured is "
        "labelled as such; it is not a disagreement."
    )
    lines.append("")
    records = copy.deepcopy(disagreements or [])
    for record in records:
        lines.append(f"### {record['subject']}")
        lines.append("")
        outcome_label = {
            OUTCOME_AGREE: "Agree",
            OUTCOME_DISAGREE: "Disagree",
            OUTCOME_ONE_SIDE_UNMEASURED: "One side unmeasured",
            OUTCOME_BOTH_UNMEASURED: "Both sides unmeasured",
        }[record["outcome"]]
        lines.append(f"- Outcome: **{outcome_label}**")
        classification = record.get("classification")
        lines.append(
            "- Classification: "
            + (
                f"**{classification}**"
                if classification
                else "— (no pair-level classification; see the note)"
            )
        )
        for source in record["sources"]:
            observed = source.get("observed_at_utc") or "UNKNOWN"
            completeness = (
                "" if source.get("complete", True)
                else " (list incomplete — not used for comparison)"
            )
            lines.append(
                f"- {source['source']}: {source['value_text']} "
                f"(observed {observed}){completeness}"
            )
        verification = record.get("price_verification")
        if isinstance(verification, dict):
            difference = verification.get("difference") or {}
            observed = verification.get("observed_at_utc") or {}
            materiality = verification.get("materiality") or {}
            # A non-comparable pair has no assessed residual: the
            # raw arithmetic may sit in the record, but §11 must
            # not present it (or any material-movement finding
            # derived from it) as an assessment.
            residual_text = (
                f"{difference.get('residual_bps') or 'UNKNOWN'} bps"
                if verification.get("comparable")
                else "not assessed (non-comparable)"
            )
            gap_text = (
                f"{difference.get('gap_bps') or 'UNKNOWN'} bps"
                if verification.get("comparable")
                else "not assessed (non-comparable)"
            )
            lines.append(
                "- Price verification: comparable "
                f"{'yes' if verification.get('comparable') else 'no'}; "
                f"gap {gap_text}; "
                "price impact "
                f"{difference.get('impact_bps') or 'UNKNOWN'} bps; "
                f"impact-adjusted residual {residual_text}; "
                f"band {materiality.get('band') or 'not assessed'} "
                f"(material above {materiality.get('threshold_bps')} "
                f"bps, large above "
                f"{materiality.get('large_threshold_bps')} bps); "
                "observations "
                f"{observed.get('gap_seconds') if observed.get('gap_seconds') is not None else 'UNKNOWN'} "
                "seconds apart (window "
                f"{observed.get('comparison_window_seconds')} seconds); "
                f"resolution {verification.get('resolution_status')}; "
                f"confidence {verification.get('confidence')}."
            )
            lines.append(
                "- Resolution: "
                f"{verification.get('resolution_reason')}"
            )
        lines.append(f"- What this means: {record['note']}")
        lines.append("")
    return lines, records
