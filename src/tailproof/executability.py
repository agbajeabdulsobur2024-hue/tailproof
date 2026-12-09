"""Measured executability: what a sell would actually realise.

The most verifiable numbers in the field are not scores but
simulations: a Jupiter exit quote at $500 / $2,500 / $10,000,
plus the CoinGecko-spot-vs-Jupiter gap in basis points. A trader
sees what a sell would actually realise. No score, no safe/scam
verdict, ever.

How it works
------------
For each tier, the token amount that $X buys at the CoinGecko
spot price (``market.current_price_usd`` — the spot) is quoted
for sale into SOL on the Jupiter Swap API v1 quote endpoint
(keyless, $0, quote only — no swap is executed). The realised
USD is the quoted SOL output priced at the CoinGecko SOL price
(``market.current_quote_price_usd``), so the spot and the
realised figure share one price basis; Jupiter's own
``swapUsdValue`` is kept as a cross-check, never mixed in.
Slippage is ``(sell - realised) / sell``; the Jupiter price is
``realised / tokens sold``; the gap is ``(jupiter - spot) /
spot`` in basis points (negative = Jupiter executes below the
CoinGecko spot).

Rules (the repo's evidence rules, applied here):

- **OBSERVED, never a verdict.** Each tier is an OBSERVED
  measurement with its quote UTC timestamp. Nothing here is
  labelled "low liquidity risk" or any other risk tier.
- **The measurable pool is the exit venue.** The simulation
  runs only for the investigation's measured pool. The route
  Jupiter actually chose is recorded per tier
  (``route_pool_addresses``) with a flag for whether it used
  the measured pool (``route_uses_measurable_pool``) — the
  route is reported as observed, never assumed.
- **No measurable pool means UNKNOWN, never a number.** When
  there is no measured pool, or the spot / SOL price / token
  decimals were not established, or a quote fails after
  retries, the result is UNKNOWN with the reason — never a
  simulated number from an unmeasured pool.
- **A quote is a point in time.** Quotes move; each tier
  carries its own ``quoted_at_utc``. A re-run re-quotes; no
  quote is carried across investigations.
- **Price impact is Jupiter's field, verbatim.** Jupiter
  reports ``priceImpactPct`` as a fraction (verified live 9
  Dec 2026: 0.0137 on a $500 JOB quote whose realised value
  was 1.29% below nominal — consistent with a fraction, not
  with a percent). It is shown as a percentage and its raw
  string is kept in the record.

This module is pure except for the injected ``jupiter``
client: :func:`simulate_exit` never raises for bad inputs or
a failed quote — it returns an UNKNOWN / partial result with
the reason, so the service layer can always render the
outcome honestly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .providers.jupiter.client import (
    DEFAULT_SLIPPAGE_BPS,
    WSOL_DECIMALS,
    WSOL_MINT,
    JupiterClient,
    JupiterError,
    JupiterQuote,
)

# Exit sizes, in USD at the CoinGecko spot price.
EXIT_TIERS_USD: tuple[int, int, int] = (500, 2500, 10000)

# Classifications used here are the repo's own: OBSERVED for a
# quoted tier, UNKNOWN when nothing could be quoted.
OBSERVED = "OBSERVED"
UNKNOWN = "UNKNOWN"


@dataclass
class ExitTier:
    """One quoted exit tier: what a $X sell would realise.

    All money/price figures are exact decimal strings (never
    floats, never re-rendered from floats) so the record is
    auditable against the raw quote. ``slippage_pct`` is the
    shortfall of the realised USD against the tier size, in
    percent; ``gap_bps`` is the Jupiter-vs-CoinGecko-spot gap
    in basis points (negative = Jupiter below spot).
    """

    sell_usd: str
    token_amount_raw: str
    token_amount_ui: str
    out_amount_sol: str
    realised_usd: str
    slippage_pct: str
    jupiter_price_usd: str
    gap_bps: str
    price_impact_pct: str | None = None
    price_impact_raw: str | None = None
    route_pool_addresses: list[str] = field(default_factory=list)
    route_uses_measurable_pool: bool = False
    jupiter_swap_usd_value: str | None = None
    quoted_at_utc: str = ""
    endpoint: str = ""

    def to_dict(self) -> dict:
        return {
            "sell_usd": self.sell_usd,
            "token_amount_raw": self.token_amount_raw,
            "token_amount_ui": self.token_amount_ui,
            "out_amount_sol": self.out_amount_sol,
            "realised_usd": self.realised_usd,
            "slippage_pct": self.slippage_pct,
            "jupiter_price_usd": self.jupiter_price_usd,
            "gap_bps": self.gap_bps,
            "price_impact_pct": self.price_impact_pct,
            "price_impact_raw": self.price_impact_raw,
            "route_pool_addresses": list(self.route_pool_addresses),
            "route_uses_measurable_pool": self.route_uses_measurable_pool,
            "jupiter_swap_usd_value": self.jupiter_swap_usd_value,
            "quoted_at_utc": self.quoted_at_utc,
            "endpoint": self.endpoint,
        }


@dataclass
class ExecutabilityResult:
    """The exit simulation for one investigation.

    ``status`` is ``"ok"`` (all tiers quoted), ``"partial"``
    (some tiers quoted, the rest failed — see ``failed_tiers``)
    or ``"unknown"`` (nothing quoted — see ``reason``).
    ``classification`` is OBSERVED when at least one tier was
    quoted, else UNKNOWN. ``quotes`` holds the raw
    :class:`JupiterQuote` objects for the evidence store; it is
    deliberately excluded from :meth:`to_dict` — the stored
    record carries ``evidence_refs`` instead, pointing at the
    write-once raw files.
    """

    mint: str
    pool: str | None
    status: str
    classification: str
    spot_price_usd: str | None
    spot_source: str | None
    sol_price_usd: str | None
    decimals: int | None
    tiers: list[ExitTier] = field(default_factory=list)
    failed_tiers: list[dict] = field(default_factory=list)
    reason: str | None = None
    evidence_refs: list[str] = field(default_factory=list)
    quotes: list[JupiterQuote] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "mint": self.mint,
            "pool": self.pool,
            "status": self.status,
            "classification": self.classification,
            "spot_price_usd": self.spot_price_usd,
            "spot_source": self.spot_source,
            "sol_price_usd": self.sol_price_usd,
            "decimals": self.decimals,
            "tiers": [t.to_dict() for t in self.tiers],
            "failed_tiers": [dict(f) for f in self.failed_tiers],
            "reason": self.reason,
            "evidence_refs": list(self.evidence_refs),
        }


def unknown_executability(
    *, mint: str, pool: str | None, reason: str,
) -> ExecutabilityResult:
    """An UNKNOWN result: no exit simulation could be reported."""
    return ExecutabilityResult(
        mint=mint,
        pool=pool,
        status="unknown",
        classification=UNKNOWN,
        spot_price_usd=None,
        spot_source=None,
        sol_price_usd=None,
        decimals=None,
        reason=reason,
    )


def _parse_price(value: object) -> Decimal | None:
    """A price as a positive Decimal, or None when unusable."""
    if value is None or isinstance(value, bool):
        return None
    try:
        price = Decimal(str(value))
    except InvalidOperation:
        return None
    if price <= 0:
        return None
    return price


def _price_impact_pct(raw: str | None) -> str | None:
    """Jupiter's ``priceImpactPct`` fraction as a percent string.

    Jupiter reports the field as a fraction (0.0137 = 1.37%);
    the record keeps the raw string separately, and this is the
    display value only. None when the field is missing.
    """
    if raw is None:
        return None
    try:
        return str(Decimal(raw) * Decimal(100))
    except InvalidOperation:
        return None


def simulate_exit(
    *,
    jupiter: JupiterClient | None,
    mint: str,
    pool: str | None,
    spot_price_usd: object,
    sol_price_usd: object,
    decimals: object,
    tiers: tuple[int, ...] = EXIT_TIERS_USD,
    slippage_bps: int = DEFAULT_SLIPPAGE_BPS,
) -> ExecutabilityResult:
    """Quote selling $X of ``mint`` into SOL at each tier size.

    Never raises for bad inputs or a failed quote: those become
    an UNKNOWN (or partial) result with the reason recorded.
    ``spot_price_usd`` is the CoinGecko spot price, ``sol_price_usd``
    the CoinGecko SOL price, ``decimals`` the token's mint
    decimals — all three must be established, or no tier is
    attempted. ``pool`` is the measured pool (the exit venue);
    None means no measurable pool exists and the result is
    UNKNOWN without attempting a quote.
    """
    spot = _parse_price(spot_price_usd)
    sol_price = _parse_price(sol_price_usd)
    decimals_int: int | None = None
    if isinstance(decimals, int) and not isinstance(decimals, bool):
        if decimals >= 0:
            decimals_int = decimals
    if pool is None:
        return unknown_executability(
            mint=mint, pool=None,
            reason=(
                "No measurable pool exists for this token, so there "
                "is no measured exit venue to quote against."
            ),
        )
    if jupiter is None:
        return ExecutabilityResult(
            mint=mint, pool=pool, status="unknown",
            classification=UNKNOWN,
            spot_price_usd=str(spot) if spot is not None else None,
            spot_source="coingecko",
            sol_price_usd=str(sol_price) if sol_price is not None else None,
            decimals=decimals_int,
            reason=(
                "No exit simulation ran in this check: no Jupiter "
                "quote client was provided."
            ),
        )
    if spot is None:
        return ExecutabilityResult(
            mint=mint, pool=pool, status="unknown",
            classification=UNKNOWN, spot_price_usd=None,
            spot_source="coingecko",
            sol_price_usd=str(sol_price) if sol_price is not None else None,
            decimals=decimals_int,
            reason=(
                "No exit simulation ran: the CoinGecko spot price "
                "for this token was not established, so no tier "
                "size could be converted to a token amount."
            ),
        )
    if sol_price is None:
        return ExecutabilityResult(
            mint=mint, pool=pool, status="unknown",
            classification=UNKNOWN, spot_price_usd=str(spot),
            spot_source="coingecko", sol_price_usd=None,
            decimals=decimals_int,
            reason=(
                "No exit simulation ran: the CoinGecko SOL price "
                "was not established, so a quoted SOL output could "
                "not be priced in USD."
            ),
        )
    if decimals_int is None:
        return ExecutabilityResult(
            mint=mint, pool=pool, status="unknown",
            classification=UNKNOWN, spot_price_usd=str(spot),
            spot_source="coingecko", sol_price_usd=str(sol_price),
            decimals=None,
            reason=(
                "No exit simulation ran: the token's decimals were "
                "not established, so no tier size could be "
                "converted to a base-unit quote amount."
            ),
        )
    quoted: list[ExitTier] = []
    failed: list[dict] = []
    quotes: list[JupiterQuote] = []
    for sell_usd in tiers:
        amount_raw = int(
            (Decimal(sell_usd) / spot) * (Decimal(10) ** decimals_int)
        )
        if amount_raw <= 0:
            failed.append({
                "sell_usd": str(sell_usd),
                "reason": "the tier size converts to zero base units",
            })
            continue
        try:
            quote = jupiter.get_quote(
                input_mint=mint,
                output_mint=WSOL_MINT,
                amount_raw=amount_raw,
                slippage_bps=slippage_bps,
            )
        except Exception as exc:  # noqa: BLE001 - failed quote = failed tier
            # A failed quote is a failed tier, never a number.
            failed.append({
                "sell_usd": str(sell_usd),
                "reason": f"Jupiter quote failed: {exc}",
            })
            continue
        quotes.append(quote)
        tokens_ui = Decimal(amount_raw) / (Decimal(10) ** decimals_int)
        out_sol = Decimal(quote.out_amount_raw) / (
            Decimal(10) ** WSOL_DECIMALS
        )
        realised = out_sol * sol_price
        slippage = (
            (Decimal(sell_usd) - realised) / Decimal(sell_usd)
        ) * Decimal(100)
        jupiter_price = realised / tokens_ui
        gap_bps = ((jupiter_price - spot) / spot) * Decimal(10000)
        quoted.append(ExitTier(
            sell_usd=str(sell_usd),
            token_amount_raw=str(amount_raw),
            token_amount_ui=str(tokens_ui.normalize()),
            out_amount_sol=str(out_sol.normalize()),
            realised_usd=str(realised),
            slippage_pct=str(slippage),
            jupiter_price_usd=str(jupiter_price),
            gap_bps=str(gap_bps),
            price_impact_pct=_price_impact_pct(quote.price_impact_pct),
            price_impact_raw=quote.price_impact_pct,
            route_pool_addresses=list(quote.route_amm_keys),
            route_uses_measurable_pool=pool in quote.route_amm_keys,
            jupiter_swap_usd_value=quote.swap_usd_value,
            quoted_at_utc=quote.quoted_at_utc,
            endpoint=quote.endpoint,
        ))
    if not quoted:
        reasons = "; ".join(
            f"${f['sell_usd']}: {f['reason']}" for f in failed
        )
        return ExecutabilityResult(
            mint=mint, pool=pool, status="unknown",
            classification=UNKNOWN, spot_price_usd=str(spot),
            spot_source="coingecko", sol_price_usd=str(sol_price),
            decimals=decimals_int, failed_tiers=failed,
            reason=(
                "No exit simulation could be quoted: " + reasons
                if reasons else
                "No exit simulation could be quoted."
            ),
        )
    return ExecutabilityResult(
        mint=mint, pool=pool,
        status="ok" if not failed else "partial",
        classification=OBSERVED,
        spot_price_usd=str(spot),
        spot_source="coingecko",
        sol_price_usd=str(sol_price),
        decimals=decimals_int,
        tiers=quoted,
        failed_tiers=failed,
        quotes=quotes,
    )


def _fmt_usd(value: str | None) -> str:
    """A USD figure as $X,XXX.XX, or UNKNOWN when missing."""
    if value is None:
        return "UNKNOWN"
    try:
        return f"${Decimal(value):,.2f}"
    except InvalidOperation:
        return str(value)


def _fmt_pct(value: str | None) -> str:
    """A percent figure to 2 decimals (no % sign), or UNKNOWN."""
    if value is None:
        return "UNKNOWN"
    try:
        return f"{Decimal(value):.2f}"
    except InvalidOperation:
        return str(value)


def _fmt_price(value: str | None) -> str:
    """A price to 6 significant figures, or UNKNOWN."""
    if value is None:
        return "UNKNOWN"
    try:
        return format(Decimal(value), ".6g")
    except InvalidOperation:
        return str(value)


def render_executability_lines(
    executability: dict | None,
) -> list[str]:
    """Markdown lines for the §4 exit-simulation subsection.

    Takes the stored ``executability`` dict (or None when no
    simulation ran). Every quoted tier is an OBSERVED
    measurement with its quote time; an UNKNOWN result states
    its reason and reports no figure. No risk label is ever
    rendered here.
    """
    lines = ["### Exit simulation (Jupiter quote)", ""]
    if not isinstance(executability, dict):
        lines.append(
            "- Exit simulation: UNKNOWN — no exit simulation ran "
            "in this check (no Jupiter quote client was provided)."
        )
        lines.append("")
        return lines
    status = executability.get("status")
    pool = executability.get("pool")
    if status == "unknown" or not executability.get("tiers"):
        reason = executability.get("reason") or (
            "no exit simulation could be quoted"
        )
        lines.append(f"- Exit simulation: UNKNOWN — {reason}")
        lines.append("")
        return lines
    spot = _fmt_price(executability.get("spot_price_usd"))
    lines.append(
        "- Method: Jupiter Swap API v1 quote endpoint (keyless, "
        "quote only — no swap was executed, no token was bought "
        "or sold). Each tier sells the token amount that the tier "
        "size buys at the CoinGecko spot price "
        f"(${spot}) into SOL, and the realised USD prices the "
        "quoted SOL output at the CoinGecko SOL price. The exit "
        f"venue is the measured pool `{pool}`; the route Jupiter "
        "actually chose is stated per tier."
    )
    lines.append(
        "- Classification: **OBSERVED** (each tier is a quoted "
        "measurement at its quote time, not a live price and not "
        "a guarantee of what a later sell would realise)."
    )
    for tier in executability.get("tiers") or []:
        if not isinstance(tier, dict):
            continue
        sell = _fmt_usd(tier.get("sell_usd"))
        realised = _fmt_usd(tier.get("realised_usd"))
        slippage = _fmt_pct(tier.get("slippage_pct"))
        gap = _fmt_pct(tier.get("gap_bps"))
        gap_direction = (
            "below" if (tier.get("gap_bps") or "").startswith("-")
            else "above"
        )
        jupiter_price = _fmt_price(tier.get("jupiter_price_usd"))
        route = tier.get("route_pool_addresses") or []
        route_text = (
            ", ".join(f"`{address}`" for address in route)
            if route else "UNKNOWN"
        )
        uses_measured = tier.get("route_uses_measurable_pool")
        lines.append(
            f"- A {sell} sell would realise {realised} "
            f"({slippage}% less than {sell}) at "
            f"{tier.get('quoted_at_utc') or 'UNKNOWN'} "
            f"(OBSERVED). Jupiter price ${jupiter_price} vs "
            f"CoinGecko spot ${spot} — {gap} bps {gap_direction} "
            "spot."
        )
        impact = tier.get("price_impact_pct")
        lines.append(
            "  - Jupiter-reported price impact: "
            + (f"{_fmt_pct(impact)}%" if impact is not None else "UNKNOWN")
            + f"; exit route: {route_text}"
            + (
                " (includes the measured pool)"
                if uses_measured is True else
                " (does not include the measured pool)"
                if uses_measured is False else ""
            )
            + "."
        )
    for failed in executability.get("failed_tiers") or []:
        if not isinstance(failed, dict):
            continue
        lines.append(
            f"- A ${_fmt_usd(failed.get('sell_usd')).lstrip('$')} "
            f"sell could not be quoted: UNKNOWN — "
            f"{failed.get('reason') or 'no reason recorded'}."
        )
    lines.append("")
    return lines
