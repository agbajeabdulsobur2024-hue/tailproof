"""GeckoTerminal client: keyless second source for the pool list,
and keyless hourly OHLCV for pools CoinGecko does not cover.

Route 3 (solidify by 15 Dec 2026): the free keyless GeckoTerminal
endpoint ``GET /api/v2/networks/solana/tokens/{mint}/pools`` lists
the same pools as CoinGecko ``get_token_pools`` — the CoinGecko
Onchain API is built on GeckoTerminal data. It is a SEPARATE host
with its own rate limit, so calls to it do NOT count against the
500,000/month CoinGecko allowance. Cost: 1-2 calls per
investigation (20 pools/page, short final page ends pagination).

Hourly OHLCV (8 Dec 2026, probe-verified live on JOB's PumpSwap
pool): ``GET /api/v2/networks/solana/pools/{pool}/ohlcv/hour``
returns hourly candles for a pool CoinGecko's OHLCV endpoint
returns empty for — one keyless call returned the full 25-candle
first-24h window (24 whole hours plus the partial creation-hour
candle). The shape mirrors ``CoinGeckoClient.ohlcv_hourly``:
``before_timestamp`` pagination with 1-candle-overlap dedupe, an
empty-200 retest loop before absence is recorded, malformed rows
counted and excluded. The creation-hour candle is KEPT (its hour
overlaps the window) and flagged as partial, never prorated; a
window-end candle extending past the window is kept and the
overlap stated. Candle volume is a cross-check only, never the
window volume (that still comes from trade rows).

What this is, honestly:

- A SECOND SOURCE / CROSS-CHECK of the CoinGecko pool list, not a
  more complete discovery. Both read the same underlying data, so
  the GeckoTerminal list mostly duplicates the CoinGecko list.
- It CANNOT surface inactive pools (verified finding, Phase 1:
  discovery lists are activity-ranked and never surface inactive
  pools). It does NOT close the identified-only measurement gap —
  that is D-19 scope (measurement), not discovery.
- It is FLAKY on the free tier: 429s below the documented 30/min
  rate and transient empty HTTP-200 responses are measured
  (Phase 1: 4 transient empties, all resolved on retest). This
  client therefore retries with pacing, and a single empty
  response is NEVER treated as "no pools exist" — repeated empty
  responses end the fetch with status ``empty_after_retries`` and
  the cross-check recorded as inconclusive, never as an empty
  pool list presented as a complete discovery.

Rules enforced here:

- **No silent truncation.** Pagination runs until a short page.
  With ``max_pages`` set and a full page still returned at the
  cap, the fetch stops with ``truncated=True`` recorded in the
  result — a capped fetch never looks complete.
- **Missing data is missing, never zero.** A failed fetch returns
  a result with ``status="failed"`` and a plain-language error;
  an inconclusive empty fetch returns ``status=
  "empty_after_retries"``. Neither invents pools.
- **Rate limiting.** At most one request per ``min_interval_s``
  (default 10 s — the measured effective free-tier rate is well
  below the documented 30/min; 429s were observed at 6 s pacing).
  HTTP 429 honours ``Retry-After`` when present.
- **Retries.** 429 / 5xx / transport failures retry with
  exponential backoff (base 2 s, factor 2, jitter, max 5 attempts
  per page by default). 400 / 401 / 403 / 404 are not retried.
- **No secrets.** The endpoint is keyless; no key is read, sent,
  or logged. Only counts, status codes, and pool addresses are
  ever logged; response bodies are never logged.
- **Zero CoinGecko cost.** This module never imports or calls the
  CoinGecko client. The cross-check compares address sets the
  caller already holds from the CoinGecko list.
"""

from __future__ import annotations

import json
import logging
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

logger = logging.getLogger(__name__)

BASE_URL = "https://api.geckoterminal.com/api/v2"
PAGE_SIZE = 20  # verified live 7 Dec 2026: 20 pools/page, short final page
DEFAULT_MIN_INTERVAL_S = 10.0  # measured effective rate is below 30/min
DEFAULT_MAX_ATTEMPTS = 5  # attempts per page, including the first
DEFAULT_MAX_PAGES = 5  # 100 pools; JOB lists 26
_RETRY_AFTER_CAP_S = 60.0
_BACKOFF_BASE_S = 2.0

# Statuses a fetch can end in. "ok" means a complete list was
# retrieved (subject to `truncated`); anything else means the
# cross-check is inconclusive and the CoinGecko list stands alone.
STATUS_OK = "ok"
STATUS_EMPTY_AFTER_RETRIES = "empty_after_retries"
STATUS_FAILED = "failed"

__all__ = [
    "GeckoTerminalClient",
    "GeckoTerminalPool",
    "GeckoTerminalPoolsResult",
    "GeckoTerminalOhlcvCandle",
    "GeckoTerminalOhlcvResult",
    "compare_pool_lists",
    "parse_token_pool",
    "parse_geckoterminal_ohlcv_row",
    "BASE_URL",
    "PAGE_SIZE",
]


def _decimal(value: object) -> Decimal | None:
    """Parse a number (or numeric string) as Decimal, or None.

    The probe response carries JSON numbers; the endpoint has also
    been described as returning strings, so both are accepted.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _parse_iso_ts(value: str) -> datetime | None:
    """Parse an ISO timestamp (``Z`` or offset) or return ``None``.

    A value with no offset is read as UTC, matching the CoinGecko
    client's contract for window bounds.
    """
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _strip_network_prefix(token_id: str | None) -> str | None:
    """``solana_<mint>`` -> ``<mint>``; anything else passes through."""
    if not token_id:
        return None
    if token_id.startswith("solana_"):
        return token_id[len("solana_"):]
    return token_id


class Transport(Protocol):
    """Minimal interface the client needs from any transport."""

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        """Perform one HTTP request; return (status, headers, parsed body)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # noqa: D102 - redirect refused
        raise RuntimeError("redirect refused, verify the endpoint")


class UrllibTransport:
    """Direct keyless HTTPS transport to api.geckoterminal.com.

    No key is read or sent. Redirects are refused, mirroring the
    CoinGecko transport.
    """

    def __init__(self, timeout: float = 30.0):
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        req = urllib.request.Request(BASE_URL + path, method=method)
        req.add_header("accept", "application/json")
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, dict(resp.headers), _parse(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), _parse(err.read())
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise TransportError(
                f"network failure calling {path}: {err}"
            ) from err


class TransportError(Exception):
    """A transport-level failure (network down, timeout, redirect)."""


def _parse(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return raw.decode("utf-8", "replace")


@dataclass
class GeckoTerminalPool:
    """One pool from the GeckoTerminal token->pools list.

    Carries only list facts (address, dex, name, base/quote mints,
    creation time). It has NO vault addresses and NO balances — it
    must never be shaped into a SolanaPool entry or presented as a
    vault observation. ``source`` labels every entry so a record
    holding both RPC-discovered pools and GeckoTerminal pools can
    never confuse them.
    """

    address: str
    dex: str | None = None
    name: str | None = None
    base_mint: str | None = None
    quote_mint: str | None = None
    pool_created_at: str | None = None
    source: str = "geckoterminal"

    def is_base_side(self, mint: str) -> bool:
        return self.base_mint == mint

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "dex": self.dex,
            "name": self.name,
            "base_mint": self.base_mint,
            "quote_mint": self.quote_mint,
            "pool_created_at": self.pool_created_at,
            "source": self.source,
        }


def parse_token_pool(item: dict, mint: str) -> GeckoTerminalPool | None:
    """Parse one JSON:API pool item, or None when it has no address.

    Verified live 7 Dec 2026 (JOB, 26 pools): each item carries
    ``attributes`` (address, name, pool_created_at) and
    ``relationships`` (base_token / quote_token ids as
    ``solana_<mint>``, dex id). Items without an address are
    skipped, never invented.
    """
    if not isinstance(item, dict):
        return None
    attrs = item.get("attributes") or {}
    address = attrs.get("address")
    if not isinstance(address, str) or not address:
        return None
    rels = item.get("relationships") or {}
    base_rel = (rels.get("base_token") or {}).get("data") or {}
    quote_rel = (rels.get("quote_token") or {}).get("data") or {}
    dex_rel = (rels.get("dex") or {}).get("data") or {}
    return GeckoTerminalPool(
        address=address,
        dex=dex_rel.get("id"),
        name=attrs.get("name"),
        base_mint=_strip_network_prefix(base_rel.get("id")),
        quote_mint=_strip_network_prefix(quote_rel.get("id")),
        pool_created_at=attrs.get("pool_created_at"),
    )


def parse_geckoterminal_ohlcv_row(row: object) -> GeckoTerminalOhlcvCandle | None:
    """Parse one OHLCV row ``[ts, open, high, low, close, volume]``.

    Returns ``None`` for a rejected row: wrong length, an
    unparseable timestamp or number, or a row failing the OHLC
    consistency check (``high < max(open, close)`` or ``low >
    min(open, close)`` — the feasibility ``analyse()`` convention
    shared with the CoinGecko OHLCV parser). Rejected rows are
    counted by the caller in ``bad_ohlc``. Numbers arrive as JSON
    numbers in the probe response; numeric strings are accepted
    too, so a string-valued row is parsed, never rejected for its
    type alone.
    """
    if not isinstance(row, (list, tuple)) or len(row) != 6:
        return None
    ts = row[0]
    if isinstance(ts, bool):
        return None
    if isinstance(ts, str):
        try:
            ts = int(ts) if "." not in ts else float(ts)
        except ValueError:
            return None
    if not isinstance(ts, (int, float)):
        return None
    values = [_decimal(v) for v in row[1:]]
    if any(v is None for v in values):
        return None
    open_, high, low, close, volume = values
    if high < max(open_, close) or low > min(open_, close):
        return None
    return GeckoTerminalOhlcvCandle(
        timestamp_unix=int(ts), open=open_, high=high, low=low,
        close=close, volume_usd=volume,
    )


@dataclass
class GeckoTerminalOhlcvCandle:
    """One hourly OHLCV candle from GeckoTerminal (money: Decimal).

    Same serialised shape as the CoinGecko ``OhlcvCandle``, so the
    market layer records either source uniformly.
    """

    timestamp_unix: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume_usd: Decimal

    def to_dict(self) -> dict:
        return {
            "timestamp_unix": self.timestamp_unix,
            "timestamp_iso": datetime.fromtimestamp(
                self.timestamp_unix, tz=timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "open": str(self.open),
            "high": str(self.high),
            "low": str(self.low),
            "close": str(self.close),
            "volume_usd": str(self.volume_usd),
        }


@dataclass
class GeckoTerminalOhlcvResult:
    """Result of an hourly OHLCV fetch for one pool over one window.

    Mirrors ``CoinGeckoClient``'s ``OhlcvResult``: ``status`` is
    ``AVAILABLE`` (candles present), ``NOT_AVAILABLE_EMPTY`` (no
    candles after repeated retests — recorded as unavailable,
    never as proof of no trading), or ``ERROR`` (the fetch failed;
    see ``error`` — the partial series, if any, is discarded,
    because an incomplete series would misstate coverage).
    ``candles`` includes the creation-hour candle when its hour
    overlaps the window (it starts before ``from_iso``); it is
    flagged, never prorated, by the market layer, which reads the
    timestamps against the window. ``missing_hours`` counts whole
    hours in the window with no candle whose bucket starts inside
    the window — the partial creation-hour candle does not cover
    a missing whole hour. ``candle_volume_usd`` is a cross-check
    only: it is never the window volume (window volume comes from
    trade rows). ``bad_ohlc`` counts rows excluded from the
    series: malformed rows and rows failing the OHLC consistency
    check.
    """

    pool: str
    from_iso: str
    to_iso: str
    candles: list[GeckoTerminalOhlcvCandle]  # ascending by time
    status: str
    hours_expected: int
    candles_received: int
    missing_hours: int
    bad_ohlc: int
    pages_fetched: int
    calls_made: int
    error: str | None = None

    @property
    def candle_volume_usd(self) -> Decimal | None:
        """Sum of candle volumes, or ``None`` when there are no candles.

        Cross-check only — never the window volume.
        """
        if not self.candles:
            return None
        total = Decimal("0")
        for candle in self.candles:
            total += candle.volume_usd
        return total


def compare_pool_lists(
    geckoterminal_addresses: set[str] | list[str],
    coingecko_addresses: set[str] | list[str],
) -> dict:
    """Compare two pool-address sets for the cross-check.

    Returns the address sets (sorted, for a stable record) on each
    side of the comparison. A pool only in GeckoTerminal is a pool
    CoinGecko did not list in this check; a pool only in CoinGecko
    is one GeckoTerminal did not list. Neither side proves the
    other incomplete — both read the same underlying data and
    either list may lag — so the comparison is reported, never
    used to add or remove pools from the CoinGecko list.
    """
    gt = set(geckoterminal_addresses)
    cg = set(coingecko_addresses)
    return {
        "geckoterminal_pool_count": len(gt),
        "coingecko_pool_count": len(cg),
        "in_both_count": len(gt & cg),
        "in_both": sorted(gt & cg),
        "only_in_geckoterminal_count": len(gt - cg),
        "only_in_geckoterminal": sorted(gt - cg),
        "only_in_coingecko_count": len(cg - gt),
        "only_in_coingecko": sorted(cg - gt),
    }


@dataclass
class GeckoTerminalPoolsResult:
    """Everything one GeckoTerminal token->pools fetch established.

    ``status`` is ``"ok"`` only when a complete list was retrieved
    (subject to ``truncated``); ``"empty_after_retries"`` means
    every attempt returned an empty list, so the cross-check is
    inconclusive — the empty list is NOT proof no pools exist;
    ``"failed"`` means the fetch errored (see ``error``). ``pools``
    is empty unless ``status`` is ``"ok"``. ``comparison`` holds
    the address-set comparison against the CoinGecko list when
    the caller supplied it, else None.
    """

    mint: str
    status: str
    pools: list[GeckoTerminalPool] = field(default_factory=list)
    pages_fetched: int = 0
    attempts: int = 0
    empty_responses: int = 0
    retries: int = 0
    truncated: bool = False
    observed_at_utc: str = ""
    error: str | None = None
    comparison: dict | None = None

    def to_dict(self) -> dict:
        return {
            "source": "geckoterminal",
            "mint": self.mint,
            "status": self.status,
            "pools": [p.to_dict() for p in self.pools],
            "pool_count": len(self.pools),
            "pages_fetched": self.pages_fetched,
            "attempts": self.attempts,
            "empty_responses": self.empty_responses,
            "retries": self.retries,
            "truncated": self.truncated,
            "observed_at_utc": self.observed_at_utc,
            "error": self.error,
            "comparison": self.comparison,
        }


class GeckoTerminalClient:
    """Keyless GeckoTerminal client: token->pools as a second source,
    and hourly OHLCV for pools CoinGecko's OHLCV does not cover.

    ``transport`` defaults to a direct keyless urllib transport.
    ``sleep=False`` disables real sleeping (tests); retry counts
    and pacing decisions are still recorded the same way.
    """

    def __init__(
        self,
        transport: Transport | None = None,
        *,
        min_interval_s: float = DEFAULT_MIN_INTERVAL_S,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        max_pages: int = DEFAULT_MAX_PAGES,
        sleep: bool = True,
    ):
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        if min_interval_s < 0:
            raise ValueError("min_interval_s must be >= 0")
        self.transport = transport if transport is not None else UrllibTransport()
        self.min_interval_s = min_interval_s
        self.max_attempts = max_attempts
        self.max_pages = max_pages
        self.sleep = sleep
        self._last_request_at: float | None = None

    # -- pacing + backoff ------------------------------------------------

    def _pace(self) -> None:
        """Wait until ``min_interval_s`` has passed since the last request."""
        if self._last_request_at is None or self.min_interval_s <= 0:
            return
        wait = self.min_interval_s - (
            time.monotonic() - self._last_request_at
        )
        if wait > 0 and self.sleep:
            time.sleep(wait)

    def _backoff(self, attempt: int, retry_after: str | None) -> None:
        """Sleep before a retry: Retry-After when given, else backoff."""
        if not self.sleep:
            return
        if retry_after is not None:
            try:
                wait = min(float(retry_after), _RETRY_AFTER_CAP_S)
            except (TypeError, ValueError):
                wait = _BACKOFF_BASE_S * (2 ** (attempt - 1))
        else:
            wait = _BACKOFF_BASE_S * (2 ** (attempt - 1))
            wait *= 0.5 + random.random()  # jitter, 0.5x-1.5x
        time.sleep(wait)

    # -- fetch ------------------------------------------------------------

    def get_token_pools(
        self,
        mint: str,
        *,
        coingecko_addresses: set[str] | list[str] | None = None,
    ) -> GeckoTerminalPoolsResult:
        """``GET /networks/solana/tokens/{mint}/pools`` — all pools, paged.

        Never raises for fetch failures: they are returned as a
        result with ``status="failed"`` (or ``"empty_after_retries"``
        for repeated empty responses) so the caller can record the
        attempt outcome honestly. Only a bad mint raises ValueError.
        """
        if not isinstance(mint, str) or not mint.strip():
            raise ValueError("mint must be a non-empty token address")
        mint = mint.strip()
        observed_at = _now_iso()
        pools: list[GeckoTerminalPool] = []
        pages = 0
        attempts = 0
        empty_responses = 0
        retries = 0
        truncated = False
        while True:
            pages += 1
            page_pools, page_status, page_attempts, page_empties = (
                self._fetch_page(mint, pages)
            )
            attempts += page_attempts
            empty_responses += page_empties
            retries += max(0, page_attempts - 1)
            if page_status == "failed":
                # The failure reason is the page's error, recorded
                # below; pools fetched on earlier pages are kept in
                # the result for the record but the status stays
                # failed so nothing downstream treats the list as
                # complete.
                return GeckoTerminalPoolsResult(
                    mint=mint, status=STATUS_FAILED, pools=pools,
                    pages_fetched=pages, attempts=attempts,
                    empty_responses=empty_responses, retries=retries,
                    truncated=truncated, observed_at_utc=observed_at,
                    error=page_pools,  # _fetch_page returns the error here
                    comparison=None,
                )
            if page_status == "empty_after_retries":
                return GeckoTerminalPoolsResult(
                    mint=mint, status=STATUS_EMPTY_AFTER_RETRIES,
                    pools=[], pages_fetched=pages, attempts=attempts,
                    empty_responses=empty_responses, retries=retries,
                    truncated=truncated, observed_at_utc=observed_at,
                    error=(
                        "GeckoTerminal returned an empty pool list "
                        f"after {page_attempts} attempt(s); the "
                        "cross-check is inconclusive — an empty "
                        "response is not proof no pools exist."
                    ),
                    comparison=None,
                )
            pools.extend(page_pools)
            logger.info(
                "geckoterminal tokens/%s/pools page=%d pools=%d",
                mint[:8], pages, len(page_pools),
            )
            if len(page_pools) < PAGE_SIZE:
                break
            if pages >= self.max_pages:
                # Full page at the cap: more pools may exist.
                truncated = True
                break
        comparison = None
        if coingecko_addresses is not None:
            comparison = compare_pool_lists(
                {p.address for p in pools}, coingecko_addresses,
            )
        result = GeckoTerminalPoolsResult(
            mint=mint, status=STATUS_OK, pools=pools,
            pages_fetched=pages, attempts=attempts,
            empty_responses=empty_responses, retries=retries,
            truncated=truncated, observed_at_utc=observed_at,
            error=(
                "Pool list truncated at the page cap; the cross-check "
                f"covers only the first {len(pools)} pools."
                if truncated else None
            ),
            comparison=comparison,
        )
        return result

    # -- OHLCV ------------------------------------------------------------

    def ohlcv_hourly(
        self,
        pool_address: str,
        from_iso: str,
        to_iso: str,
        *,
        network: str = "solana",
        empty_retries: int = 3,
    ) -> GeckoTerminalOhlcvResult:
        """Fetch hourly OHLCV candles overlapping ``[from_iso, to_iso)``.

        Endpoint (probe-verified live 8 Dec 2026, JOB's PumpSwap
        pool): ``GET /api/v2/networks/{network}/pools/{pool}/
        ohlcv/hour`` with ``aggregate=1&limit=100&currency=usd``
        and ``before_timestamp`` pagination (1-candle overlap,
        deduped by timestamp). Rows are ``[timestamp_unix, open,
        high, low, close, volume]``, newest-first, JSON numbers
        (numeric strings are accepted too). Candles are timestamped
        at the bucket start (the GeckoTerminal convention).

        The window filter keeps every candle whose hour overlaps
        the window — bucket ``[ts, ts+3600)`` overlapping
        ``[from, to)`` — so the creation-hour candle (which starts
        before ``from_iso`` when the pool was created mid-hour) is
        kept and flagged downstream, never silently dropped or
        prorated, and the window-end candle (which may extend past
        ``to_iso``) is kept with its overlap stated downstream.

        A single empty ``ohlcv_list`` is transient, not absence:
        the page is re-requested up to ``empty_retries`` times on a
        spaced schedule (the client's backoff discipline) before
        absence is recorded. Only after repeated retests is a
        window with no candles reported ``NOT_AVAILABLE_EMPTY``.
        Gaps are never forward-filled: a missing hour is "no trade
        observed". HTTP/transport failures are reported as
        ``ERROR`` (the partial series, if any, is discarded — an
        incomplete series would misstate coverage). Raises
        ValueError for a bad pool address or window only; fetch
        failures are reported in the result, never raised.
        """
        if not isinstance(pool_address, str) or not pool_address.strip():
            raise ValueError("pool_address must be a non-empty pool address")
        pool_address = pool_address.strip()
        from_dt = _parse_iso_ts(from_iso)
        to_dt = _parse_iso_ts(to_iso)
        if from_dt is None or to_dt is None or to_dt <= from_dt:
            raise ValueError(
                "ohlcv window must satisfy from_iso < to_iso; got "
                f"[{from_iso}, {to_iso})"
            )
        from_unix = int(from_dt.timestamp())
        to_unix = int(to_dt.timestamp())
        hours_expected = int((to_dt - from_dt).total_seconds() // 3600)
        # First keepable bucket: the hour containing `from` (the
        # creation hour when the pool was created mid-hour).
        first_bucket = from_unix - (from_unix % 3600)

        candles_by_ts: dict[int, GeckoTerminalOhlcvCandle] = {}
        bad_ohlc = 0
        pages_fetched = 0
        calls_made = 0
        error: str | None = None
        status = "AVAILABLE"

        before_ts = to_unix
        while True:
            # -- one pagination step, with the empty-200 retest loop --
            rows: list = []
            attempts = 0
            page_failed: str | None = None
            while True:
                page_rows, page_status, page_attempts, _page_empties = (
                    self._fetch_ohlcv_page(pool_address, before_ts, network)
                )
                calls_made += page_attempts
                if page_status == "failed":
                    page_failed = page_rows  # error string in first slot
                    break
                rows = page_rows
                if rows:
                    break
                attempts += 1
                if attempts > empty_retries:
                    break
                self._backoff(attempts, None)
            if page_failed is not None:
                # Discard the partial series: an incomplete series
                # would misstate coverage.
                candles_by_ts = {}
                bad_ohlc = 0
                error = f"ohlcv/hour lookup failed: {page_failed}"
                status = "ERROR"
                break
            pages_fetched += 1
            if not rows:
                # Empty after retests: no (more) candles exist.
                break
            new_rows = 0
            earliest: int | None = None
            for row in rows:
                candle = parse_geckoterminal_ohlcv_row(row)
                if candle is None:
                    bad_ohlc += 1
                    continue
                ts = candle.timestamp_unix
                if earliest is None or ts < earliest:
                    earliest = ts
                if ts in candles_by_ts:
                    continue
                if not (ts + 3600 > from_unix and ts < to_unix):
                    continue
                candles_by_ts[ts] = candle
                new_rows += 1
            if earliest is None or earliest <= first_bucket:
                break
            if new_rows == 0 and earliest >= before_ts:
                # No progress: the API returned nothing new.
                break
            before_ts = earliest

        candles = sorted(
            candles_by_ts.values(), key=lambda c: c.timestamp_unix)
        if status != "ERROR":
            status = "AVAILABLE" if candles else "NOT_AVAILABLE_EMPTY"
        in_window = sum(1 for c in candles if c.timestamp_unix >= from_unix)
        return GeckoTerminalOhlcvResult(
            pool=pool_address,
            from_iso=from_iso,
            to_iso=to_iso,
            candles=candles,
            status=status,
            hours_expected=hours_expected,
            candles_received=len(candles),
            missing_hours=max(0, hours_expected - in_window),
            bad_ohlc=bad_ohlc,
            pages_fetched=pages_fetched,
            calls_made=calls_made,
            error=error,
        )

    def _fetch_ohlcv_page(
        self, pool_address: str, before_timestamp: int, network: str
    ) -> tuple[list | str, str, int, int]:
        """Fetch one OHLCV page, with retries.

        Returns (rows-or-error, status, attempts, empty_responses)
        where status is "ok" or "failed" (error string in the first
        slot). An empty ``ohlcv_list`` is returned as "ok" with an
        empty list — the caller runs the empty-retest loop. 429 /
        5xx / transport failures retry with the client's pacing and
        backoff discipline (``Retry-After`` honoured); 400 / 401 /
        403 / 404 and shape errors are not retried.
        """
        path = (
            f"/networks/{network}/pools/{pool_address}/ohlcv/hour"
            f"?aggregate=1&limit=100&currency=usd"
            f"&before_timestamp={before_timestamp}"
        )
        attempts = 0
        empty_responses = 0
        while attempts < self.max_attempts:
            attempts += 1
            self._pace()
            try:
                status, headers, body = self.transport.request("GET", path)
            except TransportError as exc:
                logger.warning(
                    "geckoterminal pools/%s/ohlcv/hour transport "
                    "failure (attempt %d/%d)",
                    pool_address[:8], attempts, self.max_attempts,
                )
                if attempts >= self.max_attempts:
                    return (
                        f"GeckoTerminal request failed ({exc}); the "
                        "price-history lookup is inconclusive.",
                        "failed", attempts, empty_responses,
                    )
                self._backoff(attempts, None)
                continue
            self._last_request_at = time.monotonic()
            if status == 429 or 500 <= status < 600:
                retry_after = (
                    headers.get("Retry-After")
                    or headers.get("retry-after")
                )
                logger.warning(
                    "geckoterminal pools/%s/ohlcv/hour HTTP %d "
                    "(attempt %d/%d)",
                    pool_address[:8], status, attempts, self.max_attempts,
                )
                if attempts >= self.max_attempts:
                    return (
                        f"GeckoTerminal returned HTTP {status} after "
                        f"{attempts} attempt(s); the price-history "
                        "lookup is inconclusive.",
                        "failed", attempts, empty_responses,
                    )
                self._backoff(attempts, retry_after)
                continue
            if status in (400, 401, 403, 404):
                # Not retried. A 404 means GeckoTerminal has no
                # record for this pool — a failed lookup, never a
                # claim of no price history.
                return (
                    f"GeckoTerminal returned HTTP {status} for this "
                    "pool; the price-history lookup is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            if status != 200:
                return (
                    f"GeckoTerminal returned unexpected HTTP {status}; "
                    "the price-history lookup is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            if not isinstance(body, dict):
                return (
                    "GeckoTerminal ohlcv/hour returned a non-object "
                    "body; the price-history lookup is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            data = body.get("data")
            if not isinstance(data, dict):
                return (
                    "GeckoTerminal ohlcv/hour returned no 'data' "
                    "field; the price-history lookup is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            attrs = data.get("attributes")
            if not isinstance(attrs, dict) or "ohlcv_list" not in attrs:
                return (
                    "GeckoTerminal ohlcv/hour returned no "
                    "'ohlcv_list'; the price-history lookup is "
                    "inconclusive.",
                    "failed", attempts, empty_responses,
                )
            rows = attrs["ohlcv_list"]
            if not isinstance(rows, list):
                return (
                    "GeckoTerminal 'ohlcv_list' is not a list; the "
                    "price-history lookup is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            if not rows:
                empty_responses += 1
                logger.warning(
                    "geckoterminal pools/%s/ohlcv/hour empty HTTP-200 "
                    "response (attempt %d/%d) — never treated as "
                    "'no price history exists'",
                    pool_address[:8], attempts, self.max_attempts,
                )
            return rows, "ok", attempts, empty_responses
        return (
            "GeckoTerminal price-history lookup failed",
            "failed", attempts, empty_responses,
        )

    def _fetch_page(
        self, mint: str, page: int
    ) -> tuple[list[GeckoTerminalPool] | str, str, int, int]:
        """Fetch one page, with retries.

        Returns (pools-or-error, status, attempts, empty_responses)
        where status is "ok", "failed" (error string in the first
        slot), or "empty_after_retries". An empty ``data`` list on
        page 1 is retried — it is a measured transient, never
        evidence of absence. An empty list on a later page ends
        pagination normally (it is the short final page).
        """
        path = (
            f"/networks/solana/tokens/{mint}/pools?page={page}"
        )
        attempts = 0
        empty_responses = 0
        last_error = "GeckoTerminal pool fetch failed"
        while attempts < self.max_attempts:
            attempts += 1
            self._pace()
            try:
                status, headers, body = self.transport.request("GET", path)
            except TransportError as exc:
                last_error = (
                    f"GeckoTerminal request failed ({exc}); the "
                    "cross-check is inconclusive."
                )
                logger.warning(
                    "geckoterminal tokens/%s/pools page=%d transport "
                    "failure (attempt %d/%d)",
                    mint[:8], page, attempts, self.max_attempts,
                )
                if attempts >= self.max_attempts:
                    return last_error, "failed", attempts, empty_responses
                self._backoff(attempts, None)
                continue
            self._last_request_at = time.monotonic()
            if status == 429 or 500 <= status < 600:
                retry_after = (
                    headers.get("Retry-After")
                    or headers.get("retry-after")
                )
                logger.warning(
                    "geckoterminal tokens/%s/pools page=%d HTTP %d "
                    "(attempt %d/%d)",
                    mint[:8], page, status, attempts, self.max_attempts,
                )
                if attempts >= self.max_attempts:
                    return (
                        f"GeckoTerminal returned HTTP {status} after "
                        f"{attempts} attempt(s); the cross-check is "
                        "inconclusive.",
                        "failed", attempts, empty_responses,
                    )
                self._backoff(attempts, retry_after)
                continue
            if status in (400, 401, 403, 404):
                # Not retried. A 404 means GeckoTerminal has no
                # record for this mint — that is a failed
                # cross-check, never a claim of zero pools.
                return (
                    f"GeckoTerminal returned HTTP {status} for this "
                    "mint; the cross-check is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            if status != 200:
                return (
                    f"GeckoTerminal returned unexpected HTTP {status}; "
                    "the cross-check is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            if not isinstance(body, dict) or "data" not in body:
                return (
                    "GeckoTerminal returned a response without a "
                    "'data' field; the cross-check is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            data = body.get("data")
            if not isinstance(data, list):
                return (
                    "GeckoTerminal 'data' is not a list; the "
                    "cross-check is inconclusive.",
                    "failed", attempts, empty_responses,
                )
            if not data:
                empty_responses += 1
                logger.warning(
                    "geckoterminal tokens/%s/pools page=%d empty HTTP-200 "
                    "response (attempt %d/%d) — never treated as "
                    "'no pools exist'",
                    mint[:8], page, attempts, self.max_attempts,
                )
                if page > 1:
                    # A later page going empty ends pagination:
                    # the previous page was the last full page.
                    return [], "ok", attempts, empty_responses
                if attempts >= self.max_attempts:
                    return [], "empty_after_retries", attempts, empty_responses
                self._backoff(attempts, None)
                continue
            parsed = [
                pool for item in data
                if (pool := parse_token_pool(item, mint)) is not None
            ]
            return parsed, "ok", attempts, empty_responses
        return last_error, "failed", attempts, empty_responses
