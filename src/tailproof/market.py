"""Thin market summary for one pool: windowed volume + current state.

Sources, and their limits (all VERIFIED in docs/DATA_SOURCES.md):

- Windowed volume + trade count come from CoinGecko
  ``trades/range`` with ISO dates (unix timestamps silently return
  0 trades for PumpSwap pools and are rejected by the client).
  The fetch is page-capped: a capped fetch reports
  ``complete=False`` and its volume as a PARTIAL lower bound,
  never as the window total.
- VERIFIED 3 Dec 2026: ``trades/range`` rejects a second-precision
  ``to`` with HTTP 400 — only minute-precision bounds are
  accepted. The adapter therefore widens ``to`` to the ceiling
  minute for the API call and filters the returned trades
  client-side to ``block_timestamp <= to`` (the same widen +
  filter the client already applies in
  ``last_trade_at_or_before``), so the reported volume covers
  exactly [from, to). Trades without a parseable timestamp are
  excluded and counted as skipped, never treated as $0.
- Current price / FDV come from ``get_pool()`` and are labelled
  CURRENT: they describe the pool now, never history, and are
  never used as the liquidity at T.
- ``reserve_in_usd`` is carried with an explicit unreliability
  warning (ABR: $3.5B reserve vs $3.2k FDV) and is never used as
  liquidity. Historical liquidity must not be inferred from
  trading volume.
- OHLCV: no OHLCV method is provided here. Hourly pool OHLCV is
  verified to work for Raydium only and returns empty for
  PumpSwap pools; until a Raydium-only hourly path is verified
  live for the pool in question, OHLCV is reported as
  "not available", never synthesised.
- Missing data is never zero: a failed lookup leaves the fields
  ``None`` with ``error`` naming the failure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from .providers.coingecko.client import CoinGeckoClient
from .providers.coingecko.errors import CoinGeckoError

__all__ = ["MarketSummary", "RESERVE_WARNING", "summarize_pool_market"]


def _parse_iso_ts(value: str) -> datetime | None:
    """Parse an ISO timestamp (``Z`` or offset) or return ``None``."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _ceil_minute_iso(value: str) -> str:
    """Round an ISO timestamp UP to the next minute boundary.

    Mirrors the client's ``_ceil_minute_iso`` (see
    ``last_trade_at_or_before``): ``trades/range`` applies its
    bounds at minute precision and rejects second-precision values
    with HTTP 400, so the API call uses the ceiling minute and the
    caller filters client-side.
    """
    dt = _parse_iso_ts(value)
    if dt is None:
        return value
    if dt.second == 0 and dt.microsecond == 0:
        return value
    return (dt + timedelta(minutes=1)).replace(
        second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")

RESERVE_WARNING = (
    "WARNING: current reserve_in_usd is unreliable on long-tail "
    "pools (verified: ABR $3.5B reserve vs $3.2k FDV). It is shown "
    "for completeness only and is never used as historical "
    "liquidity; historical liquidity must not be inferred from "
    "trading volume either."
)

OHLCV_NOT_AVAILABLE = (
    "OHLCV not available in this check: hourly pool OHLCV is "
    "verified to work for Raydium pools only and returns empty for "
    "PumpSwap pools, and no OHLCV path was verified live for this "
    "pool. No OHLCV is synthesised or substituted."
)


@dataclass
class MarketSummary:
    """Windowed activity + current state for one pool."""

    pool: str
    token_mint: str
    from_iso: str
    to_iso: str
    trade_count: int | None = None
    volume_usd: Decimal | None = None
    volume_complete: bool = False
    volume_data_quality: str | None = None
    pages_fetched: int | None = None
    current_price_usd: str | None = None
    current_fdv_usd: str | None = None
    current_reserve_in_usd: str | None = None
    current_as_of: str | None = None  # "CURRENT" label: pool state now, not history
    ohlcv_status: str = OHLCV_NOT_AVAILABLE
    reserve_warning: str = RESERVE_WARNING
    error: str | None = None
    skipped_missing_volume: int = 0

    def to_dict(self) -> dict:
        return {
            "pool": self.pool,
            "token_mint": self.token_mint,
            "from_iso": self.from_iso,
            "to_iso": self.to_iso,
            "trade_count": self.trade_count,
            "volume_usd": str(self.volume_usd) if self.volume_usd is not None else None,
            "volume_complete": self.volume_complete,
            "volume_data_quality": self.volume_data_quality,
            "pages_fetched": self.pages_fetched,
            "current_price_usd": self.current_price_usd,
            "current_fdv_usd": self.current_fdv_usd,
            "current_reserve_in_usd": self.current_reserve_in_usd,
            "current_as_of": self.current_as_of,
            "ohlcv_status": self.ohlcv_status,
            "reserve_warning": self.reserve_warning,
            "error": self.error,
            "skipped_missing_volume": self.skipped_missing_volume,
        }


def summarize_pool_market(
    client: CoinGeckoClient,
    *,
    pool_address: str,
    token_mint: str,
    from_iso: str,
    to_iso: str,
    network: str = "solana",
    max_pages: int = 10,
) -> MarketSummary:
    """Summarise one pool's market activity over [from_iso, to_iso).

    ``max_pages`` caps the ``trades/range`` fetch (100 trades/page);
    a capped fetch is reported partial, never complete. Provider
    failures are recorded in ``error`` with the numeric fields left
    ``None`` — missing data is never zero.
    """
    summary = MarketSummary(
        pool=pool_address,
        token_mint=token_mint,
        from_iso=from_iso,
        to_iso=to_iso,
    )
    try:
        result = client.trades_range(
            pool_address, from_iso, _ceil_minute_iso(to_iso),
            network=network, max_pages=max_pages, truncate_ok=True,
        )
    except (CoinGeckoError, ValueError) as exc:
        summary.error = f"windowed volume lookup failed: {exc}"
        return summary
    # The API call widened `to` to the ceiling minute: filter
    # client-side to block_timestamp <= to_iso so the reported
    # volume covers exactly [from_iso, to_iso). Trades without a
    # parseable timestamp are excluded and counted as skipped.
    to_dt = _parse_iso_ts(to_iso)
    in_window = []
    # The client's skipped count already covers trades skipped for
    # a missing tx_hash or missing volume; only add trades skipped
    # here (unparseable timestamp) to avoid double-counting.
    skipped = result.skipped_missing_volume
    for trade in result.trades:
        ts = _parse_iso_ts(trade.block_timestamp)
        if ts is None:
            skipped += 1
            continue
        if to_dt is not None and ts > to_dt:
            continue
        in_window.append(trade)
    volume = Decimal("0")
    for trade in in_window:
        if trade.volume_in_usd is not None:
            volume += trade.volume_in_usd
    summary.trade_count = len(in_window)
    summary.volume_usd = volume
    summary.volume_complete = result.complete
    summary.volume_data_quality = result.data_quality
    summary.pages_fetched = result.pages_fetched
    summary.skipped_missing_volume = skipped

    try:
        attrs = client.get_pool(network, pool_address)
    except (CoinGeckoError, ValueError) as exc:
        summary.error = (
            (summary.error + "; " if summary.error else "")
            + f"current pool state lookup failed: {exc}"
        )
        return summary
    price = attrs.get("base_token_price_usd")
    summary.current_price_usd = str(price) if price is not None else None
    fdv = attrs.get("fdv_usd")
    summary.current_fdv_usd = str(fdv) if fdv is not None else None
    reserve = attrs.get("reserve_in_usd")
    summary.current_reserve_in_usd = str(reserve) if reserve is not None else None
    summary.current_as_of = "CURRENT (pool state at check time, not history)"
    return summary
