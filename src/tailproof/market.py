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
- OHLCV: hourly pool OHLCV. Raydium pools use
  ``CoinGeckoClient.ohlcv_hourly``; PumpSwap pools — and any pool
  where the CoinGecko OHLCV is unavailable — use the keyless
  GeckoTerminal ``ohlcv_hourly`` (probe-verified live 8 Dec 2026
  on JOB's PumpSwap pool: 25 candles for the first 24h). Candles
  are OBSERVED third-party provider data, not independently
  verified by our own measurement; the source is recorded per
  summary. The creation-hour candle is kept and flagged as
  partial (the pool was created mid-hour) — never prorated; a
  window-end candle extending past the window is kept with the
  overlap stated. The candle volume sum is a cross-check only
  and is never the window volume. A pool returning empty after
  retests is recorded as unavailable, never as proof of no
  trading (the CoinGecko dex id does not distinguish AMM V4 from
  CPMM/CLMM, and OHLCV was verified on AMM V4 only). NOTE: the
  CoinGecko hourly endpoint shape is implemented from the
  recorded specification; the live re-verification of that shape
  (plan Step 0/5) is DEFERRED pending the CoinGecko usage
  reconciliation (founder stop order, 3 Dec 2026) — a response
  whose shape differs is recorded as an OHLCV error, never
  misread as data.
- Checkpoint resume (Phase C, C1): `summarize_pool_market` accepts
  `checkpoint_dir`; with it set, the summary persists checkpoint +
  aggregate files and the window completes across checks (see below).
  With `checkpoint_dir` unset, behaviour is exactly as before: a bare
  call re-fetches the first `max_pages` pages and stops at the cap. With
  ``checkpoint_dir`` set, the summary persists two files per
  (pool, window) under that directory — the client's pagination
  checkpoint (cursor + seen hashes + raw counts) and a market
  aggregate (filtered cumulative volume/trade count/skipped, so
  the summary keeps computing volume from trade rows, never from
  the client's raw total, which covers the ceiling-minute tail).
  Each check then fetches at most ``max_new_pages`` new pages and
  the window completes across checks instead of re-fetching page 1
  forever. A completed window is reused with zero further
  ``trades/range`` calls (the window is historical and immutable);
  current price/FDV are still re-fetched per check. If the two
  files disagree (a run failed or was killed after the client
  saved a page but before the aggregate was updated), both are
  discarded and the window is re-fetched from scratch — a
  "complete" volume is never reported from a gap. If the aggregate
  is missing but the checkpoint holds fetched pages, the checkpoint
  is discarded and the window is re-fetched cleanly — the aggregate
  is never seeded from the checkpoint's raw total (which covers the
  ceiling-minute tail).
- Missing data is never zero: a failed lookup leaves the fields
  ``None`` with ``error`` naming the failure.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .providers.coingecko.checkpoint import load_checkpoint
from .providers.coingecko.client import CoinGeckoClient
from .providers.coingecko.errors import CoinGeckoError
from .providers.geckoterminal.client import GeckoTerminalClient

__all__ = ["MarketSummary", "RESERVE_WARNING", "summarize_pool_market",
           "DEFAULT_TRADES_PAGE_BUDGET", "TRADES_PER_PAGE"]

logger = logging.getLogger("tailproof.engine")

# Default per-check trades page budget (Route 5 volume completion,
# 8 Dec 2026): 200 pages x 100 trades/page = 20,000 trades. JOB's
# first-24h window needs ~171 pages, so this completes it in one
# check; a fetch that still hits the cap is reported PARTIAL, never
# complete.
DEFAULT_TRADES_PAGE_BUDGET = 200
TRADES_PER_PAGE = 100

# Plain-language failure kinds (audit §3). ``summary.error`` carries
# one of these — never a raw provider exception: the string reaches
# the UI through the market section, the verdict reason, and the
# Unknowns list. The full exception goes to the server log at the
# site where it is caught, so diagnostics are not lost.
MARKET_DATA_UNAVAILABLE = "Market data for this pool couldn't be retrieved"
POOL_STATE_UNAVAILABLE = "Current pool state couldn't be retrieved"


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


# -- checkpoint-resume aggregate ------------------------------------------
#
# The client's checkpoint holds pagination state (cursor, seen
# tx_hashes, RAW volume over [from, ceil(to))). The market aggregate
# holds the FILTERED cumulative sums over the exact window
# [from, to): the summary keeps computing volume from trade rows,
# never from the client's raw total. The two files advance together:
# `pages_fetched` in the aggregate must always equal the client
# checkpoint's `pages_fetched` — a mismatch means a run saved pages
# the summary never processed (provider failure or kill mid-run),
# and both files are discarded so the window is re-fetched cleanly
# rather than reported "complete" with pages missing.

_STEM_BAD = re.compile(r"[^A-Za-z0-9._-]+")


def _checkpoint_stem(pool_address: str, from_iso: str, to_iso: str) -> str:
    """Deterministic, filesystem-safe stem for one (pool, window)."""
    raw = f"{pool_address}_{from_iso}_{to_iso}"
    return _STEM_BAD.sub("_", raw)


def _checkpoint_paths(checkpoint_dir: str | Path, pool_address: str,
                      from_iso: str, to_iso: str) -> tuple[Path, Path]:
    """(client checkpoint path, market aggregate path) for a window."""
    directory = Path(checkpoint_dir)
    stem = _checkpoint_stem(pool_address, from_iso, to_iso)
    return (
        directory / f"trades-{stem}.json",
        directory / f"market-{stem}.json",
    )


@dataclass
class MarketAggregate:
    """Filtered cumulative market sums for one (pool, window).

    All sums cover the exact window [from_iso, to_iso) — trades
    past ``to_iso`` (the ceiling-minute tail) are excluded, and
    trades with an unparseable timestamp are counted in
    ``unparseable_skipped``, never in the volume.
    """

    pool: str
    from_iso: str
    to_iso: str
    volume_usd: str = "0"  # Decimal serialised as string (exact)
    trade_count: int = 0
    skipped_missing_volume: int = 0
    unparseable_skipped: int = 0
    volume_data_quality: str = "empty"
    pages_fetched: int = 0
    complete: bool = False

    def to_dict(self) -> dict:
        return {
            "pool": self.pool,
            "from_iso": self.from_iso,
            "to_iso": self.to_iso,
            "volume_usd": self.volume_usd,
            "trade_count": self.trade_count,
            "skipped_missing_volume": self.skipped_missing_volume,
            "unparseable_skipped": self.unparseable_skipped,
            "volume_data_quality": self.volume_data_quality,
            "pages_fetched": self.pages_fetched,
            "complete": self.complete,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MarketAggregate":
        return cls(
            pool=data["pool"],
            from_iso=data["from_iso"],
            to_iso=data["to_iso"],
            volume_usd=str(data.get("volume_usd", "0")),
            trade_count=int(data.get("trade_count", 0)),
            skipped_missing_volume=int(data.get("skipped_missing_volume", 0)),
            unparseable_skipped=int(data.get("unparseable_skipped", 0)),
            volume_data_quality=str(data.get("volume_data_quality", "empty")),
            pages_fetched=int(data.get("pages_fetched", 0)),
            complete=bool(data.get("complete", False)),
        )


def _load_market_aggregate(path: str | Path) -> MarketAggregate | None:
    """Load a market aggregate, or ``None`` when no usable file exists."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        return MarketAggregate.from_dict(json.loads(path.read_text()))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


def _save_market_aggregate(path: str | Path,
                           aggregate: MarketAggregate) -> None:
    """Atomically write a market aggregate (write-temp-then-replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(aggregate.to_dict(), indent=2))
    tmp.replace(path)


def _cumulative_quality(trade_count: int, skipped: int) -> str:
    """Data quality from cumulative FILTERED counts (same rule the
    client applies to its raw counts: empty / partial_skipped / ok)."""
    if trade_count == 0:
        return "empty"
    if skipped:
        return "partial_skipped"
    return "ok"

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

OHLCV_NOT_AVAILABLE_DEX = (
    "OHLCV not available for this DEX ({dex}): hourly pool OHLCV "
    "is verified for Raydium pools via CoinGecko and for PumpSwap "
    "pools via GeckoTerminal, but no GeckoTerminal client was "
    "available in this check, so the GeckoTerminal path was not "
    "attempted. No OHLCV is synthesised or substituted."
)

OHLCV_NOT_AVAILABLE_EMPTY = (
    "OHLCV not available: the pool returned no hourly candles "
    "after repeated retests; recorded as unavailable, never as "
    "proof of no trading. No OHLCV is synthesised or substituted."
)

OHLCV_ERROR = (
    "OHLCV lookup failed; recorded as unavailable. No OHLCV is "
    "synthesised or substituted."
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
    # Route 2: the CURRENT price of the pool's quote token (SOL
    # for the SOL-quote pools in the D-19 scope), from the same
    # already-fetched get_pool response as current_price_usd —
    # zero new CoinGecko calls. It prices the SOL vault in the
    # current-liquidity figure; None when the response carries
    # no quote price (then the USD total is UNKNOWN, never
    # invented).
    current_quote_price_usd: str | None = None
    current_as_of: str | None = None  # "CURRENT" label: pool state now, not history
    ohlcv_status: str = OHLCV_NOT_AVAILABLE
    # Hourly OHLCV series (Raydium via CoinGecko, PumpSwap — and
    # any pool where CoinGecko OHLCV is unavailable — via
    # GeckoTerminal). ``ohlcv_candles`` is a list of serialised
    # candles, or ``None`` when no OHLCV was attempted (no client
    # for the pool's path) or the lookup failed; an empty list
    # means the pool was attempted and returned no candles.
    # ``ohlcv_candle_volume_usd`` is the candle volume sum — a
    # cross-check only, never the window volume. ``ohlcv_source``
    # names the provider that supplied the candles
    # (``"coingecko"`` / ``"geckoterminal"``) or the provider
    # attempted when none were retrieved; ``None`` when no OHLCV
    # was attempted at all. The edge flags are computed from the
    # candle timestamps against the window: the first candle is
    # partial when its hour starts before ``from_iso`` (the
    # creation-hour candle — kept, never prorated); the last
    # candle overlaps the window end when its hour ends after
    # ``to_iso``. Both are ``None`` when no candles were retrieved.
    ohlcv_candles: list[dict] | None = None
    ohlcv_hours_expected: int | None = None
    ohlcv_candles_received: int | None = None
    ohlcv_candle_volume_usd: Decimal | None = None
    ohlcv_error: str | None = None
    ohlcv_source: str | None = None
    ohlcv_first_candle_partial: bool | None = None
    ohlcv_last_candle_overlaps_window_end: bool | None = None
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
            "current_quote_price_usd": self.current_quote_price_usd,
            "current_as_of": self.current_as_of,
            "ohlcv_status": self.ohlcv_status,
            "ohlcv_candles": self.ohlcv_candles,
            "ohlcv_hours_expected": self.ohlcv_hours_expected,
            "ohlcv_candles_received": self.ohlcv_candles_received,
            "ohlcv_candle_volume_usd": (
                str(self.ohlcv_candle_volume_usd)
                if self.ohlcv_candle_volume_usd is not None else None
            ),
            "ohlcv_error": self.ohlcv_error,
            "ohlcv_source": self.ohlcv_source,
            "ohlcv_first_candle_partial": self.ohlcv_first_candle_partial,
            "ohlcv_last_candle_overlaps_window_end": (
                self.ohlcv_last_candle_overlaps_window_end
            ),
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
    dex: str | None = None,
    max_pages: int = DEFAULT_TRADES_PAGE_BUDGET,
    checkpoint_dir: str | Path | None = None,
    max_new_pages: int = DEFAULT_TRADES_PAGE_BUDGET,
    geckoterminal: GeckoTerminalClient | None = None,
) -> MarketSummary:
    """Summarise one pool's market activity over [from_iso, to_iso).

    ``max_pages`` caps the ``trades/range`` fetch (100 trades/page;
    default 200 pages, i.e. a 20,000-trade fetch cap); a capped fetch
    is reported partial, never complete. Provider failures are recorded
    in ``error`` with the numeric fields left ``None`` — missing data
    is never zero.

    ``dex`` is the CoinGecko dex id of the pool (``"raydium"``,
    ``"pumpswap"``, ...). It routes the hourly OHLCV attempt:
    ``"raydium"`` tries CoinGecko first and falls back to
    GeckoTerminal when the CoinGecko OHLCV is unavailable; any
    other DEX — including ``"pumpswap"`` — goes straight to the
    keyless GeckoTerminal OHLCV. ``geckoterminal`` may be ``None``:
    then no GeckoTerminal attempt is made and a non-Raydium pool
    is recorded as not available for its DEX, exactly as before.
    When ``dex`` is ``None`` (unknown), the same rule applies: a
    supplied GeckoTerminal client is attempted, else no OHLCV
    call is made.

    With ``checkpoint_dir`` set, the fetch resumes across checks:
    each check fetches at most ``max_new_pages`` new pages (default
    200, so a ~171-page window such as JOB's first 24h completes in
    one check) and the window completes over successive checks instead
    of re-fetching the first pages every time. ``max_pages`` is ignored
    on the resume path — it is a total cap, and a total cap would
    stop a resumed fetch from ever making progress. A completed
    window is reused with zero further ``trades/range`` calls.
    With ``checkpoint_dir`` unset, behaviour is exactly as before.
    """
    summary = MarketSummary(
        pool=pool_address,
        token_mint=token_mint,
        from_iso=from_iso,
        to_iso=to_iso,
    )
    if checkpoint_dir is None:
        return _summarize_without_resume(
            client, summary, pool_address=pool_address,
            token_mint=token_mint, from_iso=from_iso, to_iso=to_iso,
            network=network, dex=dex, max_pages=max_pages,
            geckoterminal=geckoterminal,
        )
    return _summarize_with_resume(
        client, summary, pool_address=pool_address,
        token_mint=token_mint, from_iso=from_iso, to_iso=to_iso,
        network=network, dex=dex, checkpoint_dir=checkpoint_dir,
        max_new_pages=max_new_pages,
        geckoterminal=geckoterminal,
    )


def _filter_new_trades(trades, to_iso: str) -> tuple[list, Decimal, int]:
    """Filter one run's trades to ``block_timestamp <= to_iso``.

    Returns (in-window trades, their volume sum, unparseable count).
    Trades past ``to_iso`` (the ceiling-minute tail) are excluded,
    never counted; trades with an unparseable timestamp are counted
    as skipped, never treated as $0.
    """
    to_dt = _parse_iso_ts(to_iso)
    in_window = []
    unparseable = 0
    for trade in trades:
        ts = _parse_iso_ts(trade.block_timestamp)
        if ts is None:
            unparseable += 1
            continue
        if to_dt is not None and ts > to_dt:
            continue
        in_window.append(trade)
    volume = Decimal("0")
    for trade in in_window:
        if trade.volume_in_usd is not None:
            volume += trade.volume_in_usd
    return in_window, volume, unparseable


def _summarize_without_resume(
    client: CoinGeckoClient,
    summary: MarketSummary,
    *,
    pool_address: str,
    token_mint: str,
    from_iso: str,
    to_iso: str,
    network: str,
    dex: str | None,
    max_pages: int,
    geckoterminal: GeckoTerminalClient | None = None,
) -> MarketSummary:
    """The original single-shot fetch (no checkpoint directory)."""
    try:
        result = client.trades_range(
            pool_address, from_iso, _ceil_minute_iso(to_iso),
            network=network, max_pages=max_pages, truncate_ok=True,
        )
    except (CoinGeckoError, ValueError) as exc:
        logger.warning(
            "windowed volume lookup failed for pool %s: %s",
            pool_address, exc,
        )
        summary.error = MARKET_DATA_UNAVAILABLE
        return summary
    # The API call widened `to` to the ceiling minute: filter
    # client-side to block_timestamp <= to_iso so the reported
    # volume covers exactly [from_iso, to_iso). Trades without a
    # parseable timestamp are excluded and counted as skipped.
    # The client's skipped count already covers trades skipped for
    # a missing tx_hash or missing volume; only add trades skipped
    # here (unparseable timestamp) to avoid double-counting.
    in_window, volume, unparseable = _filter_new_trades(
        result.trades, to_iso)
    summary.trade_count = len(in_window)
    summary.volume_usd = volume
    summary.volume_complete = result.complete
    summary.volume_data_quality = result.data_quality
    summary.pages_fetched = result.pages_fetched
    summary.skipped_missing_volume = (
        result.skipped_missing_volume + unparseable)
    summary = _attach_current_state(
        client, summary, pool_address=pool_address, network=network)
    return _attach_ohlcv(
        client, summary, pool_address=pool_address, dex=dex,
        from_iso=from_iso, to_iso=to_iso, network=network,
        geckoterminal=geckoterminal)


def _summarize_with_resume(
    client: CoinGeckoClient,
    summary: MarketSummary,
    *,
    pool_address: str,
    token_mint: str,
    from_iso: str,
    to_iso: str,
    network: str,
    dex: str | None,
    checkpoint_dir: str | Path,
    max_new_pages: int,
    geckoterminal: GeckoTerminalClient | None = None,
) -> MarketSummary:
    """Resume a windowed fetch across checks via checkpoint files."""
    ckpt_path, agg_path = _checkpoint_paths(
        checkpoint_dir, pool_address, from_iso, to_iso)
    stored = _load_market_aggregate(agg_path)
    if stored is not None and (
        stored.pool != pool_address
        or stored.from_iso != from_iso
        or stored.to_iso != to_iso
    ):
        summary.error = (
            "windowed volume lookup failed: market aggregate window "
            f"does not match this fetch: aggregate is {stored.pool} "
            f"[{stored.from_iso}, {stored.to_iso}), requested "
            f"{pool_address} [{from_iso}, {to_iso})"
        )
        return summary
    fetch_ckpt = load_checkpoint(ckpt_path)

    # -- consistency: the two files advance together ------------------
    # A gap means a run saved client pages the summary never
    # processed (provider failure or kill mid-run). Discard both
    # files and re-fetch from scratch rather than report a
    # "complete" volume with pages missing.
    if fetch_ckpt is not None and stored is not None:
        if fetch_ckpt.pages_fetched != stored.pages_fetched:
            ckpt_path.unlink(missing_ok=True)
            agg_path.unlink(missing_ok=True)
            fetch_ckpt = None
            stored = None
    if fetch_ckpt is None and stored is not None:
        agg_path.unlink(missing_ok=True)
        stored = None
    if fetch_ckpt is not None and stored is None and fetch_ckpt.pages_fetched > 0:
        # Aggregate missing but the checkpoint holds fetched pages: the
        # filtered sums for those pages are unrecoverable (the checkpoint
        # holds only the RAW total, which covers the ceiling-minute tail).
        # Discard the checkpoint and re-fetch cleanly rather than report
        # a "complete" volume with pages missing.
        ckpt_path.unlink(missing_ok=True)
        fetch_ckpt = None

    # -- completed window: reuse with zero trades/range calls ---------
    if fetch_ckpt is not None and fetch_ckpt.complete:
        if stored is None or not stored.complete:
            # Client says complete but the aggregate is missing or
            # incomplete: the crash window between the client's
            # final save and the aggregate save. Re-fetch cleanly.
            ckpt_path.unlink(missing_ok=True)
            agg_path.unlink(missing_ok=True)
            fetch_ckpt = None
            stored = None
        else:
            summary.trade_count = stored.trade_count
            summary.volume_usd = Decimal(stored.volume_usd)
            summary.volume_complete = True
            summary.volume_data_quality = stored.volume_data_quality
            summary.pages_fetched = stored.pages_fetched
            summary.skipped_missing_volume = stored.skipped_missing_volume
            summary = _attach_current_state(
                client, summary, pool_address=pool_address,
                network=network)
            return _attach_ohlcv(
                client, summary, pool_address=pool_address, dex=dex,
                from_iso=from_iso, to_iso=to_iso, network=network,
                geckoterminal=geckoterminal)

    # -- fetch up to max_new_pages new pages --------------------------
    try:
        result = client.trades_range(
            pool_address, from_iso, _ceil_minute_iso(to_iso),
            network=network, max_pages=None,
            max_new_pages=max_new_pages, truncate_ok=True,
            checkpoint_path=ckpt_path,
        )
    except (CoinGeckoError, ValueError) as exc:
        summary.error = f"windowed volume lookup failed: {exc}"
        return summary
    in_window, new_volume, new_unparseable = _filter_new_trades(
        result.trades, to_iso)
    prior_volume = Decimal(stored.volume_usd) if stored else Decimal("0")
    prior_trades = stored.trade_count if stored else 0
    prior_unparseable = stored.unparseable_skipped if stored else 0
    summary.trade_count = prior_trades + len(in_window)
    summary.volume_usd = prior_volume + new_volume
    summary.volume_complete = result.complete
    summary.skipped_missing_volume = (
        result.skipped_missing_volume
        + prior_unparseable + new_unparseable)
    summary.volume_data_quality = _cumulative_quality(
        summary.trade_count, summary.skipped_missing_volume)
    summary.pages_fetched = result.pages_fetched
    _save_market_aggregate(agg_path, MarketAggregate(
        pool=pool_address, from_iso=from_iso, to_iso=to_iso,
        volume_usd=str(summary.volume_usd),
        trade_count=summary.trade_count,
        skipped_missing_volume=summary.skipped_missing_volume,
        unparseable_skipped=prior_unparseable + new_unparseable,
        volume_data_quality=summary.volume_data_quality,
        pages_fetched=result.pages_fetched,
        complete=result.complete,
    ))
    summary = _attach_current_state(
        client, summary, pool_address=pool_address, network=network)
    return _attach_ohlcv(
        client, summary, pool_address=pool_address, dex=dex,
        from_iso=from_iso, to_iso=to_iso, network=network,
        geckoterminal=geckoterminal)


def _ohlcv_edge_notes(
    candles, from_iso: str, to_iso: str
) -> tuple[bool, int, int]:
    """Edge-candle facts for an AVAILABLE OHLCV series.

    Returns (first_candle_partial, last_candle_overlap_seconds,
    in_window_candles). The first candle is partial when its hour
    starts before ``from_iso`` (the creation-hour candle — kept,
    never prorated); the last candle overlaps the window end when
    its hour ends after ``to_iso``; in-window candles are those
    whose hour starts at or after ``from_iso``. An empty series
    returns (False, 0, 0). Candles must be ascending by time (both
    OHLCV clients sort them).
    """
    if not candles:
        return False, 0, 0
    from_dt = _parse_iso_ts(from_iso)
    to_dt = _parse_iso_ts(to_iso)
    if from_dt is None or to_dt is None:
        return False, 0, len(candles)
    from_unix = int(from_dt.timestamp())
    to_unix = int(to_dt.timestamp())
    first_partial = candles[0].timestamp_unix < from_unix
    last_overlap = max(
        0, candles[-1].timestamp_unix + 3600 - to_unix)
    in_window = sum(
        1 for c in candles if c.timestamp_unix >= from_unix)
    return first_partial, last_overlap, in_window


def _record_ohlcv_result(
    summary: MarketSummary,
    result,
    source: str,
    *,
    from_iso: str,
    to_iso: str,
) -> MarketSummary:
    """Record one OHLCV fetch outcome (either provider) on a summary.

    ``result`` is a CoinGecko ``OhlcvResult`` or a GeckoTerminal
    ``GeckoTerminalOhlcvResult`` — both carry ``status``,
    ``candles`` (with ``to_dict()``), ``hours_expected``,
    ``candles_received``, ``candle_volume_usd`` and ``error``.
    ``source`` is ``"coingecko"`` or ``"geckoterminal"`` and is
    recorded even when no candles were retrieved, so the record
    shows which provider was attempted; it stays ``None`` only
    when no OHLCV was attempted at all.
    """
    summary.ohlcv_source = source
    if result.status == "NOT_AVAILABLE_EMPTY":
        summary.ohlcv_status = OHLCV_NOT_AVAILABLE_EMPTY
        summary.ohlcv_candles = []
        summary.ohlcv_hours_expected = result.hours_expected
        summary.ohlcv_candles_received = 0
        summary.ohlcv_candle_volume_usd = None
        summary.ohlcv_first_candle_partial = None
        summary.ohlcv_last_candle_overlaps_window_end = None
        return summary
    if result.status == "ERROR":
        summary.ohlcv_error = result.error or "OHLCV lookup failed"
        summary.ohlcv_status = OHLCV_ERROR
        return summary
    if result.status != "AVAILABLE":
        summary.ohlcv_error = (
            f"OHLCV lookup failed: unexpected status {result.status!r}"
        )
        summary.ohlcv_status = OHLCV_ERROR
        return summary
    first_partial, last_overlap_s, in_window = _ohlcv_edge_notes(
        result.candles, from_iso, to_iso)
    source_label = (
        "GeckoTerminal" if source == "geckoterminal" else "CoinGecko"
    )
    status = (
        f"OHLCV available: {result.candles_received} hourly candles "
        f"from {source_label} (OBSERVED — third-party provider data, "
        "not independently verified by our own measurement), "
        f"{in_window}/{result.hours_expected} whole hours covered "
        "in the window."
    )
    if first_partial:
        first_iso = datetime.fromtimestamp(
            result.candles[0].timestamp_unix, tz=timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        status += (
            f" The first candle ({first_iso}) is partial — the window "
            f"starts {from_iso} within that hour; its volume is a "
            "cross-check only, never prorated."
        )
    if last_overlap_s > 0:
        last_iso = datetime.fromtimestamp(
            result.candles[-1].timestamp_unix, tz=timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        overlap_min = round(last_overlap_s / 60)
        status += (
            f" The last candle ({last_iso}) extends about "
            f"{overlap_min} minute"
            f"{'s' if overlap_min != 1 else ''} past the window end "
            f"({to_iso}); its full volume is not the window volume."
        )
    summary.ohlcv_status = status
    summary.ohlcv_candles = [c.to_dict() for c in result.candles]
    summary.ohlcv_hours_expected = result.hours_expected
    summary.ohlcv_candles_received = result.candles_received
    summary.ohlcv_candle_volume_usd = result.candle_volume_usd
    summary.ohlcv_first_candle_partial = first_partial
    summary.ohlcv_last_candle_overlaps_window_end = last_overlap_s > 0
    return summary


def _attach_geckoterminal_ohlcv(
    geckoterminal: GeckoTerminalClient,
    summary: MarketSummary,
    *,
    pool_address: str,
    from_iso: str,
    to_iso: str,
) -> MarketSummary:
    """Attempt the keyless GeckoTerminal hourly OHLCV enrichment.

    Failure isolation, as on the CoinGecko path: any failure is
    recorded in the summary's OHLCV fields and never fails the
    check.
    """
    try:
        result = geckoterminal.ohlcv_hourly(
            pool_address, from_iso, to_iso)
    except Exception as exc:  # failure isolation: never fail the check
        logger.warning(
            "geckoterminal OHLCV lookup failed for pool %s: %s",
            pool_address, exc,
        )
        summary.ohlcv_source = "geckoterminal"
        summary.ohlcv_error = (
            f"GeckoTerminal OHLCV lookup failed: {exc}"
        )
        summary.ohlcv_status = OHLCV_ERROR
        return summary
    return _record_ohlcv_result(
        summary, result, "geckoterminal",
        from_iso=from_iso, to_iso=to_iso)


def _attach_ohlcv(
    client: CoinGeckoClient,
    summary: MarketSummary,
    *,
    pool_address: str,
    dex: str | None,
    from_iso: str,
    to_iso: str,
    network: str,
    geckoterminal: GeckoTerminalClient | None = None,
) -> MarketSummary:
    """Attempt the hourly OHLCV enrichment.

    Routed on the pool's DEX. ``"raydium"`` tries CoinGecko first
    (the hourly endpoint is verified for Raydium AMM V4 pools
    only; the CoinGecko dex id does not distinguish AMM V4 from
    CPMM/CLMM, so a Raydium pool returning empty after retests is
    recorded as unavailable, never as proof of no trading) and
    falls back to the keyless GeckoTerminal OHLCV when the
    CoinGecko OHLCV is unavailable — empty after retests, or an
    error — and a GeckoTerminal client is supplied. Any other DEX
    — including ``"pumpswap"`` — goes straight to GeckoTerminal
    (zero CoinGecko cost); with no GeckoTerminal client it costs
    zero calls and is recorded as not available for that DEX. An
    unknown DEX (``None``) follows the same rule: GeckoTerminal
    when a client is supplied, else not attempted.

    Failure isolation: any OHLCV failure is recorded in the
    summary's OHLCV fields and NEVER fails the check — window
    volume, Route C and the report complete exactly as before.
    OHLCV is enrichment, not a gate. The candle volume sum is a
    cross-check only and is never assigned to ``volume_usd``.
    """
    if dex == "raydium":
        try:
            result = client.ohlcv_hourly(
                pool_address, from_iso, to_iso, network=network)
        except Exception as exc:  # failure isolation: never fail the check
            logger.warning(
                "coingecko OHLCV lookup failed for pool %s: %s",
                pool_address, exc,
            )
            if geckoterminal is None:
                summary.ohlcv_source = "coingecko"
                summary.ohlcv_error = f"OHLCV lookup failed: {exc}"
                summary.ohlcv_status = OHLCV_ERROR
                return summary
            # CoinGecko failed: fall through to GeckoTerminal.
        else:
            if result.status == "AVAILABLE":
                return _record_ohlcv_result(
                    summary, result, "coingecko",
                    from_iso=from_iso, to_iso=to_iso)
            if geckoterminal is None:
                # No fallback available: record the CoinGecko
                # outcome exactly as before.
                return _record_ohlcv_result(
                    summary, result, "coingecko",
                    from_iso=from_iso, to_iso=to_iso)
            # CoinGecko OHLCV unavailable: fall through to
            # GeckoTerminal.
    if geckoterminal is None:
        summary.ohlcv_status = OHLCV_NOT_AVAILABLE_DEX.format(
            dex=dex or "unknown")
        return summary
    return _attach_geckoterminal_ohlcv(
        geckoterminal, summary, pool_address=pool_address,
        from_iso=from_iso, to_iso=to_iso)


def _attach_current_state(
    client: CoinGeckoClient,
    summary: MarketSummary,
    *,
    pool_address: str,
    network: str,
) -> MarketSummary:
    """Attach CURRENT pool state (price/FDV/reserve) to a summary.

    Current state is always re-fetched per check, even when the
    windowed volume was reused from a completed checkpoint: the
    price describes the pool now, never history.
    """
    try:
        attrs = client.get_pool(network, pool_address)
    except (CoinGeckoError, ValueError) as exc:
        logger.warning(
            "current pool state lookup failed for pool %s: %s",
            pool_address, exc,
        )
        summary.error = (
            (summary.error + "; " if summary.error else "")
            + POOL_STATE_UNAVAILABLE
        )
        return summary
    price = attrs.get("base_token_price_usd")
    summary.current_price_usd = str(price) if price is not None else None
    fdv = attrs.get("fdv_usd")
    summary.current_fdv_usd = str(fdv) if fdv is not None else None
    reserve = attrs.get("reserve_in_usd")
    summary.current_reserve_in_usd = str(reserve) if reserve is not None else None
    # Route 2: the quote token's current price, from this same
    # response — it is the SOL price for SOL-quote pools and
    # prices the SOL vault. Never the reserve figure (unreliable
    # on long-tail pools) and never a second call.
    quote_price = attrs.get("quote_token_price_usd")
    summary.current_quote_price_usd = (
        str(quote_price) if quote_price is not None else None
    )
    summary.current_as_of = "CURRENT (pool state at check time, not history)"
    return summary
