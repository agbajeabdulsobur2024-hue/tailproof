"""CoinGecko Pro API client: authenticated access, trades/range with ISO
timestamps, cursor pagination, rate limiting, retries, checkpoints and
request accounting.

Verified contract (probe report 2026-12-02):

- ``trades/range``: ``from``/``to`` are ISO date strings, NEVER unix
  timestamps. 100 trades/page, newest-first, ``meta.next_cursor``.
- Key limits: 500 requests/min, 500,000 calls/month.

Rules enforced here:

- **No silent truncation.** Pagination runs until ``next_cursor`` is
  null. If the caller sets ``max_pages`` and the cursor is still set
  when the cap is hit, :class:`TruncatedError` is raised and the
  checkpoint is saved — a partial fetch can never look complete.
- **Missing data is missing, never zero.** An empty page ends a fetch
  with ``data_quality="empty"``; trades lacking ``volume_in_usd`` are
  skipped and counted, not treated as $0; a trade lacking ``tx_hash``
  or prices raises :class:`MissingDataError` where the caller needs it.
- **Rate limiting.** At most 500 requests/minute (min 0.12 s between
  requests); HTTP 429 honours ``Retry-After`` when present.
- **Retries.** 429 / 5xx / transport failures retry with exponential
  backoff (base 1 s, factor 2, jitter, max 5 attempts by default).
  400 / 401 / 403 / 404 are not retried.
- **Accounting.** Every HTTP attempt is counted and persisted,
  and every attempt produces exactly one per-request record
  (timestamp, endpoint, task/investigation attribution where
  known, success/failure classification, cost) in the
  accounting ledger — see
  ``tailproof.providers.coingecko.accounting`` (WS7 GAP 52).
  Retries are recorded per attempt, never merged; a cached
  response served without a live call is recorded as ``cached``
  with zero live cost.
- **No secrets in logs.** Only counts, cursors-as-booleans and status
  codes are ever logged; response bodies are never logged at info
  level (full trade pages are never logged at all).
"""

from __future__ import annotations

import logging
import os
import random
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .accounting import (
    RATE_LIMIT_PER_MINUTE,
    RequestAccounting,
    classify_transport_error,
)
from .checkpoint import FetchCheckpoint, load_checkpoint, save_checkpoint
from .errors import (
    CoinGeckoError,
    MissingDataError,
    TransportUnavailableError,
    TruncatedError,
    error_for_status,
    is_retryable,
)
from .transport import (
    HelperTransport,
    Transport,
    UnavailableTransport,
    UrllibTransport,
)

logger = logging.getLogger(__name__)

BASE_PATH = "/onchain"
PAGE_SIZE = 100  # documented CoinGecko trades/range page size
TOKEN_POOLS_PAGE_SIZE = 20  # verified live 3 Dec 2026: token->pools returns 20/page
SEARCH_POOLS_PAGE_SIZE = 20  # verified live 9 Dec 2026: search/pools returns 20/page
WSOL_MINT = "So11111111111111111111111111111111111111112"
MIN_INTERVAL_S = 60.0 / RATE_LIMIT_PER_MINUTE  # 0.12 s between requests
_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(Z|[+-]\d{2}:?\d{2})?$")
_UNIX_RE = re.compile(r"^\d{9,}$")


def validate_iso(value: str, *, name: str) -> str:
    """Validate a ``from``/``to`` value is an ISO date string.

    Unix timestamps are rejected outright: the probes showed they
    silently return 0 trades for PumpSwap pools, which would corrupt
    any volume or boundary-trade result built on them.
    """
    if not isinstance(value, str) or _UNIX_RE.match(value.strip()):
        raise ValueError(
            f"{name} must be an ISO date string (e.g. '2026-10-27T19:13'), "
            f"never a unix timestamp; got {value!r}"
        )
    text = value.strip()
    if not _ISO_RE.match(text):
        raise ValueError(f"{name} is not an ISO date string: {value!r}")
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as err:
        raise ValueError(f"{name} is not a valid ISO date: {value!r}") from err
    return text


@dataclass
class Trade:
    """One CoinGecko on-chain trade (attributes only, as returned)."""

    tx_hash: str
    block_timestamp: str
    kind: str | None
    volume_in_usd: Decimal | None  # None = missing in the source record
    from_token_address: str | None
    to_token_address: str | None
    from_token_amount: str | None
    to_token_amount: str | None
    price_from_in_usd: Decimal | None
    price_to_in_usd: Decimal | None
    raw: dict = field(repr=False)


@dataclass
class TokenPool:
    """One pool from ``GET /onchain/networks/{network}/tokens/{mint}/pools``.

    The endpoint returns pools where the token is the base token OR
    the quote token (verified live: JOB appears as the quote token
    of pump.fun pools for other mints). ``is_base_side`` is False
    for those — callers MUST filter to base-side pools before
    treating a pool as belonging to the token. ``dex`` is the
    CoinGecko dex id (``"pumpswap"``, ``"raydium"``, ``"pump-fun"``,
    ``"orca"``, ``"meteora"``, ...): it names the DEX, not the
    on-chain program — ``"raydium"`` does not distinguish AMM V4
    from CPMM/CLMM, so the program is only established later, from
    a swap instruction's program id (see ``route_c``).
    ``reserve_in_usd`` is carried verbatim and is NOT trusted: the
    current reserve is unreliable on long-tail pools (ABR $3.5B vs
    $3.2k FDV, verified) and is never used as historical liquidity.
    """

    address: str
    name: str | None
    dex: str | None
    base_token_address: str | None
    quote_token_address: str | None
    pool_created_at: str | None
    fdv_usd: str | None = None
    reserve_in_usd: str | None = None
    base_token_price_usd: str | None = None
    queried_mint: str = ""
    raw: dict = field(repr=False, default_factory=dict)

    @property
    def is_base_side(self) -> bool:
        """True when the queried mint is this pool's base token."""
        return bool(self.base_token_address) and (
            self.base_token_address == self.queried_mint
        )

    @property
    def quote_is_wsol(self) -> bool:
        """True when the pool's quote token is WSOL (a SOL-quote pool)."""
        return self.quote_token_address == WSOL_MINT

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "name": self.name,
            "dex": self.dex,
            "base_token_address": self.base_token_address,
            "quote_token_address": self.quote_token_address,
            "pool_created_at": self.pool_created_at,
            "fdv_usd": self.fdv_usd,
            "reserve_in_usd": self.reserve_in_usd,
            "base_token_price_usd": self.base_token_price_usd,
            "is_base_side": self.is_base_side,
            "quote_is_wsol": self.quote_is_wsol,
            "queried_mint": self.queried_mint,
        }


@dataclass
class TokenPoolsResult:
    """Result of a ``tokens/{mint}/pools`` fetch."""

    mint: str
    pools: list[TokenPool]
    pages_fetched: int
    complete: bool = True  # False only when TruncatedError was raised (via exception)

    @property
    def base_side_pools(self) -> list[TokenPool]:
        return [p for p in self.pools if p.is_base_side]

    @property
    def quote_side_pools(self) -> list[TokenPool]:
        return [p for p in self.pools if not p.is_base_side]


@dataclass
class SearchPoolsResult:
    """Result of an ``onchain/search/pools`` fetch.

    ``pages`` are the raw response bodies in fetch order (each with
    ``data`` pool items and ``included`` token/dex resources) —
    the caller (``tailproof.identity.originality``) resolves base
    tokens through the ``included`` map and filters by exact
    name+symbol. ``complete`` is False when the page cap was hit
    with a full last page: the candidate set is then incomplete
    and must never support a "no earlier mint exists" claim. A
    capped search returns ``complete=False`` instead of raising
    :class:`TruncatedError` (unlike :meth:`get_token_pools`):
    the search is advisory ordering evidence, never a hard
    failure, and the incompleteness is the fact the caller
    records.
    """

    query: str
    pages: list[dict]
    pages_fetched: int
    complete: bool = True

    @property
    def pool_count(self) -> int:
        """Total pool items across all fetched pages."""
        return sum(
            len(page.get("data") or [])
            for page in self.pages
            if isinstance(page, dict)
        )


def _strip_network_prefix(token_id: str | None) -> str | None:
    """``"solana_<mint>"`` -> ``"<mint>"``; anything else returned as-is."""
    if not token_id:
        return None
    return token_id.split("_", 1)[1] if "_" in token_id else token_id


def parse_token_pool(item: dict, mint: str) -> TokenPool:
    """Parse one ``data`` item of a token->pools page.

    ``mint`` is the queried mint: a pool is base-side for it only
    when the relationship's base token id matches it.
    """
    attrs = item.get("attributes") or {}
    rels = item.get("relationships") or {}

    def _rel_id(name: str) -> str | None:
        rel = rels.get(name) or {}
        data = rel.get("data") or {}
        return _strip_network_prefix(data.get("id")) if isinstance(data, dict) else None

    base = _rel_id("base_token")
    return TokenPool(
        address=attrs.get("address") or "",
        name=attrs.get("name"),
        dex=_rel_id("dex"),
        base_token_address=base,
        quote_token_address=_rel_id("quote_token"),
        pool_created_at=attrs.get("pool_created_at"),
        fdv_usd=(
            str(attrs["fdv_usd"]) if attrs.get("fdv_usd") is not None else None
        ),
        reserve_in_usd=(
            str(attrs["reserve_in_usd"])
            if attrs.get("reserve_in_usd") is not None else None
        ),
        base_token_price_usd=(
            str(attrs["base_token_price_usd"])
            if attrs.get("base_token_price_usd") is not None else None
        ),
        queried_mint=mint,
        raw=item,
    )


@dataclass
class TradesResult:
    """Result of a ``trades/range`` fetch."""

    pool: str
    from_iso: str
    to_iso: str
    trades: list[Trade]
    pages_fetched: int
    total_volume_usd: Decimal
    data_quality: str  # "ok" | "empty" | "partial_skipped"
    duplicates_seen: int = 0
    skipped_missing_volume: int = 0
    complete: bool = True  # False only when TruncatedError was raised (via exception)

    @property
    def trade_count(self) -> int:
        return len(self.trades)


@dataclass
class OhlcvCandle:
    """One hourly OHLCV candle (all money fields Decimal)."""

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
class OhlcvResult:
    """Result of an hourly OHLCV fetch for one pool over one window.

    ``status`` is ``AVAILABLE`` (candles present),
    ``NOT_AVAILABLE_EMPTY`` (no candles after repeated retests —
    recorded as unavailable, never as proof of no trading), or
    ``ERROR`` (the fetch failed; see ``error`` — the partial series,
    if any, is discarded, because an incomplete series would
    misstate coverage). ``candle_volume_usd`` is a cross-check only:
    it is never the window volume (window volume comes from trade
    rows). ``bad_ohlc`` counts rows excluded from the series:
    malformed rows (wrong length / unparseable numbers) and rows
    failing the OHLC consistency check (``high < max(open, close)``
    or ``low > min(open, close)`` — the feasibility ``analyse()``
    convention).
    """

    pool: str
    from_iso: str
    to_iso: str
    candles: list[OhlcvCandle]  # ascending by time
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

        Cross-check only — never the window volume."""
        if not self.candles:
            return None
        total = Decimal("0")
        for candle in self.candles:
            total += candle.volume_usd
        return total


def _parse_ohlcv_row(row: object) -> OhlcvCandle | None:
    """Parse one OHLCV row ``[ts, open, high, low, close, volume]``.

    Returns ``None`` for a rejected row: wrong length, an
    unparseable timestamp or number, or a row failing the OHLC
    consistency check. Rejected rows are counted by the caller in
    ``bad_ohlc`` — the count is the number of rows excluded from
    the series, whatever the reason.
    """
    if not isinstance(row, (list, tuple)) or len(row) != 6:
        return None
    ts = row[0]
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return None
    values = [_decimal(v) for v in row[1:]]
    if any(v is None for v in values):
        return None
    open_, high, low, close, volume = values
    if high < max(open_, close) or low > min(open_, close):
        return None
    return OhlcvCandle(
        timestamp_unix=int(ts), open=open_, high=high, low=low,
        close=close, volume_usd=volume,
    )


def _parse_iso_ts(value: str) -> datetime | None:
    """Parse an ISO timestamp (``Z`` or offset) or return ``None``.

    A value with no offset is read as UTC: every timestamp in this
    client (CoinGecko ``block_timestamp`` and the caller-supplied
    window bounds) is UTC by contract."""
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
    """Round an ISO timestamp UP to the next minute boundary (a no-op
    when already on one). CoinGecko ``trades/range`` applies ``to`` at
    minute precision, so a full-precision ``to`` must be widened to the
    ceiling minute for the API call and filtered client-side instead
    (see :meth:`CoinGeckoClient.last_trade_at_or_before`)."""
    dt = _parse_iso_ts(value)
    if dt is None:
        return value
    if dt.second == 0 and dt.microsecond == 0:
        return value
    return (dt + timedelta(minutes=1)).replace(
        second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")


def _decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def parse_trade(item: dict) -> Trade:
    """Parse one ``data`` item; missing numeric fields stay ``None``."""
    attrs = item.get("attributes") or {}
    return Trade(
        tx_hash=attrs.get("tx_hash") or "",
        block_timestamp=attrs.get("block_timestamp") or "",
        kind=attrs.get("kind"),
        volume_in_usd=_decimal(attrs.get("volume_in_usd")),
        from_token_address=attrs.get("from_token_address"),
        to_token_address=attrs.get("to_token_address"),
        from_token_amount=(
            str(attrs["from_token_amount"])
            if attrs.get("from_token_amount") is not None
            else None
        ),
        to_token_amount=(
            str(attrs["to_token_amount"])
            if attrs.get("to_token_amount") is not None
            else None
        ),
        price_from_in_usd=_decimal(attrs.get("price_from_in_usd")),
        price_to_in_usd=_decimal(attrs.get("price_to_in_usd")),
        raw=item,
    )


class CoinGeckoClient:
    """Authenticated CoinGecko Pro client with accounting and checkpoints."""

    def __init__(
        self,
        transport: Transport | None = None,
        *,
        accounting: RequestAccounting | None = None,
        accounting_path: str | Path | None = None,
        max_retries: int = 5,
        backoff_base_s: float = 1.0,
        sleep: bool = True,
    ):
        self.transport = transport or HelperTransport()
        self.accounting = accounting or RequestAccounting(accounting_path)
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        # Attempts made through THIS client instance (criterion-10
        # accounting fix, 11 Dec 2026): incremented once per live
        # HTTP attempt in _request, retries and failures included,
        # exactly matching the per-request records this client
        # writes. The shared accounting file's total_calls is a
        # different figure — every writer on that path (a
        # concurrent investigation, a live /key read) moves it —
        # so a run's own spend must be read from this counter (or
        # from its attributed records), never from a before/after
        # delta of the shared total.
        self.calls_made = 0
        self._sleep_enabled = sleep
        self._last_request_at = 0.0
        # Per-request attribution (WS7 GAP 52): the task /
        # investigation / mint this client's requests belong to,
        # where known. Set by the caller (the engine sets it per
        # investigation run); every record the client writes
        # carries it. Empty when the caller never sets it.
        self._request_context: dict = {}

    def set_request_context(
        self,
        *,
        task_id: str | None = None,
        investigation_id: str | None = None,
        mint: str | None = None,
    ) -> None:
        """Attribute this client's requests to a task/investigation.

        Replaces the whole context: pass only what is known
        (``None`` clears that field). Applies to every request
        made after the call, until replaced or cleared.
        """
        self._request_context = {
            key: value
            for key, value in {
                "task_id": task_id,
                "investigation_id": investigation_id,
                "mint": mint,
            }.items()
            if value is not None
        }

    def clear_request_context(self) -> None:
        """Drop the attribution set by :meth:`set_request_context`."""
        self._request_context = {}

    # -- low level -----------------------------------------------------
    def _sleep(self, seconds: float) -> None:
        if self._sleep_enabled and seconds > 0:
            time.sleep(seconds)

    def _rate_limit_wait(self) -> None:
        now = time.monotonic()
        wait = MIN_INTERVAL_S - (now - self._last_request_at)
        if wait > 0:
            self._sleep(wait)
        self._last_request_at = time.monotonic()

    def _request(self, method: str, path: str) -> object:
        """One request with rate limiting, retry/backoff and accounting.

        Returns the parsed body. Every attempt is counted, including
        retries, and every attempt produces exactly one per-request
        accounting record (WS7 GAP 52) carrying the attempt number
        and the caller's task/investigation attribution. The
        endpoint label used for accounting strips query strings,
        so cursors never appear in the label.
        """
        endpoint = path.split("?")[0]
        last_error: CoinGeckoError | None = None
        for attempt in range(self.max_retries + 1):
            self.calls_made += 1
            self._rate_limit_wait()
            try:
                status, headers, body = self.transport.request(method, path)
            except Exception as err:  # transport-level failure: retryable
                self.accounting.record_request(
                    endpoint,
                    method=method,
                    status=None,
                    error_kind=classify_transport_error(err),
                    attempt=attempt + 1,
                    **self._request_context,
                )
                last_error = err if isinstance(err, CoinGeckoError) else None
                # Permanent configuration failure (no key and no
                # helper on this host): retrying cannot fix it and
                # the backoff chain blocked /health for ~32 s per
                # probe on 11 Dec 2026. Fail fast, one attempt,
                # recorded above like every other attempt.
                if isinstance(err, TransportUnavailableError):
                    raise
                if attempt == self.max_retries:
                    raise last_error or CoinGeckoError(str(err)) from err
                self._backoff(attempt, retry_after=None)
                continue
            self.accounting.record_request(
                endpoint,
                method=method,
                status=status,
                attempt=attempt + 1,
                **self._request_context,
            )
            if status == 200:
                return body
            err = error_for_status(status, body)
            if not is_retryable(err) or attempt == self.max_retries:
                raise err
            retry_after = _retry_after(headers)
            logger.warning(
                "CoinGecko %s %s -> %s (attempt %d/%d), retrying",
                method, endpoint, status, attempt + 1, self.max_retries + 1,
            )
            self._backoff(attempt, retry_after=retry_after)
            last_error = err
        raise last_error or CoinGeckoError("request failed without an error")

    def _backoff(self, attempt: int, *, retry_after: float | None) -> None:
        if retry_after is not None:
            self._sleep(retry_after)
            return
        delay = self.backoff_base_s * (2 ** attempt)
        self._sleep(delay + random.uniform(0, 0.5))

    # -- simple endpoints ----------------------------------------------
    def ping(self) -> dict:
        """``GET /ping`` — harmless connectivity check."""
        body = self._request("GET", "/ping")
        if not isinstance(body, dict):
            raise MissingDataError(f"/ping returned non-object body: {body!r}"[:200])
        return body

    def key_info(self) -> dict:
        """``GET /key`` — plan, per-minute limit, monthly usage.

        Returns the raw body (plan, rate limit, monthly calls used /
        remaining as reported by CoinGecko). Call this before and after
        live runs to record usage.
        """
        body = self._request("GET", "/key")
        if not isinstance(body, dict):
            raise MissingDataError(f"/key returned non-object body: {body!r}"[:200])
        return body

    def get_pool(self, network: str, pool_address: str) -> dict:
        """``GET /onchain/networks/{network}/pools/{pool}`` — pool attributes.

        The returned ``attributes`` include ``pool_created_at`` — the
        creation time Signal A must use (it is earlier than the
        feasibility-sample creation values).
        """
        body = self._request(
            "GET", f"/onchain/networks/{network}/pools/{pool_address}"
        )
        if not isinstance(body, dict):
            raise MissingDataError("pool endpoint returned a non-object body")
        data = body.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("attributes"), dict):
            raise MissingDataError(
                f"pool endpoint returned no attributes for {pool_address}"
            )
        return data["attributes"]

    def get_token(self, network: str, token_address: str) -> dict:
        """``GET /onchain/networks/{network}/tokens/{token}`` — token attributes.

        The returned ``attributes`` include ``name``, ``symbol``,
        ``decimals`` and ``launchpad_details``. The launchpad
        details are a HINT only: they are verified wrong for JOB
        (``completed: false`` despite its 27 Oct 2026 migration),
        so they are never treated as lineage proof.
        """
        body = self._request(
            "GET", f"/onchain/networks/{network}/tokens/{token_address}"
        )
        if not isinstance(body, dict):
            raise MissingDataError("token endpoint returned a non-object body")
        data = body.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("attributes"), dict):
            raise MissingDataError(
                f"token endpoint returned no attributes for {token_address}"
            )
        return data["attributes"]

    def get_token_pools(
        self,
        mint: str,
        *,
        network: str = "solana",
        max_pages: int | None = None,
    ) -> TokenPoolsResult:
        """``GET /onchain/networks/{network}/tokens/{mint}/pools`` — all pools for a mint.

        Verified live 3 Dec 2026 (ACT, JOB):

        - 20 pools per page, ``?page=N``; the response carries no
          ``meta`` pagination object, so the last page is the one
          returning fewer than 20 items.
        - The endpoint returns pools where the mint is the base
          token OR the quote token. Every returned pool is kept in
          the result, but only base-side pools belong to the token
          — see :attr:`TokenPool.is_base_side` and
          :attr:`TokenPoolsResult.base_side_pools`.
        - Each pool carries ``pool_created_at`` (the T anchor),
          ``reserve_in_usd`` (unreliable on long-tail pools — never
          used as historical liquidity) and a ``dex`` relationship
          id (``"pumpswap"``, ``"raydium"``, ``"pump-fun"``,
          ``"orca"``, ``"meteora"``, ...).

        No silent truncation: with ``max_pages`` set and the last
        fetched page still full (20 items), :class:`TruncatedError`
        is raised — a capped fetch must never look complete, and
        an incomplete pool search is never proof no other pools
        exist. Without ``max_pages`` pagination runs to the short
        final page.
        """
        if not isinstance(mint, str) or not mint.strip():
            raise ValueError("mint must be a non-empty token address")
        mint = mint.strip()
        if max_pages is not None and max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        pools: list[TokenPool] = []
        pages = 0
        while True:
            pages += 1
            body = self._request(
                "GET",
                f"/onchain/networks/{network}/tokens/{mint}/pools?page={pages}",
            )
            if not isinstance(body, dict):
                raise MissingDataError("token pools endpoint returned a non-object body")
            data = body.get("data")
            if data is None:
                raise MissingDataError("token pools endpoint returned no 'data' field")
            if not isinstance(data, list):
                raise MissingDataError("token pools 'data' is not a list")
            for item in data:
                if not isinstance(item, dict):
                    continue
                pool = parse_token_pool(item, mint)
                if pool.address:
                    pools.append(pool)
            logger.info(
                "tokens/%s/pools page=%d pools=%d",
                mint[:8], pages, len(data),
            )
            if len(data) < TOKEN_POOLS_PAGE_SIZE:
                break
            if max_pages is not None and pages >= max_pages:
                raise TruncatedError(
                    f"tokens/{mint}/pools hit max_pages={max_pages} with a "
                    f"full page ({TOKEN_POOLS_PAGE_SIZE} pools) still "
                    f"returned ({len(pools)} pools so far); the pool list "
                    "is incomplete — raise max_pages or resume paging"
                )
        return TokenPoolsResult(
            mint=mint, pools=pools, pages_fetched=pages, complete=True,
        )

    def search_pools(
        self,
        query: str,
        *,
        network: str = "solana",
        include: str = "base_token,quote_token,dex",
        max_pages: int | None = None,
    ) -> SearchPoolsResult:
        """``GET /onchain/search/pools`` — pools matching a query.

        Searches pools by token name, symbol, or address on one
        network. Each result carries its base token (mint, name,
        symbol — via the ``included`` token resources when
        ``include`` names ``base_token``) and ``pool_created_at``,
        which is what the same-symbol ordering in
        :mod:`tailproof.identity.originality` consumes.

        Verified live 9 Dec 2026 (query ``JOB``, network
        ``solana``):

        - 20 pools per page, ``?page=N``; the response carries no
          ``meta`` pagination object, so the last page is the one
          returning fewer than 20 items. The full ``JOB`` search
          ran 28 pages / 554 pools — a short symbol matches
          hundreds of pools, so callers must cap pages and record
          completeness.
        - Results are relevance-ordered, not creation-ordered:
          exact-match candidates can appear on any page, so a
          capped search is an incomplete candidate set, never
          proof no earlier mint exists.

        No silent truncation: with ``max_pages`` set and the last
        fetched page still full (20 items), the result carries
        ``complete=False`` instead of raising — the caller records
        the incompleteness as its fact. Without ``max_pages``
        pagination runs to the short final page.
        """
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty search string")
        query = query.strip()
        if max_pages is not None and max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        encoded = urllib.parse.quote(query, safe="")
        pages: list[dict] = []
        page_no = 0
        complete = True
        while True:
            page_no += 1
            body = self._request(
                "GET",
                f"/onchain/search/pools?query={encoded}"
                f"&network={network}&include={include}&page={page_no}",
            )
            if not isinstance(body, dict):
                raise MissingDataError(
                    "search pools endpoint returned a non-object body"
                )
            data = body.get("data")
            if data is None:
                raise MissingDataError(
                    "search pools endpoint returned no 'data' field"
                )
            if not isinstance(data, list):
                raise MissingDataError("search pools 'data' is not a list")
            pages.append(body)
            logger.info(
                "search/pools query=%s page=%d pools=%d",
                query[:8], page_no, len(data),
            )
            if len(data) < SEARCH_POOLS_PAGE_SIZE:
                break
            if max_pages is not None and page_no >= max_pages:
                complete = False
                break
        return SearchPoolsResult(
            query=query, pages=pages, pages_fetched=page_no,
            complete=complete,
        )

    # -- trades/range ----------------------------------------------------
    def trades_range(
        self,
        pool_address: str,
        from_iso: str,
        to_iso: str,
        *,
        network: str = "solana",
        max_pages: int | None = None,
        max_new_pages: int | None = None,
        checkpoint_path: str | Path | None = None,
        truncate_ok: bool = False,
    ) -> TradesResult:
        """Fetch all trades in ``[from_iso, to_iso)`` via cursor pagination.

        ``from_iso``/``to_iso`` must be ISO date strings (unix
        timestamps are rejected). Runs until ``next_cursor`` is null.
        With ``max_pages`` set and the cursor still set at the cap,
        raises :class:`TruncatedError` after saving the checkpoint —
        never silently drops pages — unless ``truncate_ok`` is set, in
        which case the fetch ends with ``complete=False`` (used by
        :meth:`last_trade_at_or_before`, which only needs page 1).

        ``max_pages`` is a TOTAL cap (pages already fetched under a
        resumed checkpoint count toward it). ``max_new_pages`` is a
        PER-RUN budget: the run fetches at most that many new pages
        beyond the checkpoint, however many pages earlier runs
        fetched — this is what lets a resumed fetch make progress
        instead of stopping at the total cap with zero new pages.
        When both are set, the run stops at whichever hits first.

        With ``checkpoint_path`` set, a previous run's checkpoint is
        resumed exactly (same pool + window required); progress is
        saved after every page.
        """
        from_iso = validate_iso(from_iso, name="from")
        to_iso = validate_iso(to_iso, name="to")
        if max_pages is not None and max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        if max_new_pages is not None and max_new_pages < 1:
            raise ValueError("max_new_pages must be >= 1")

        checkpoint: FetchCheckpoint | None = None
        if checkpoint_path is not None:
            checkpoint = load_checkpoint(checkpoint_path)
            if checkpoint is not None and (
                checkpoint.pool != pool_address
                or checkpoint.from_iso != from_iso
                or checkpoint.to_iso != to_iso
            ):
                raise ValueError(
                    "checkpoint window/pool does not match this fetch: "
                    f"checkpoint is {checkpoint.pool} [{checkpoint.from_iso}, "
                    f"{checkpoint.to_iso}), requested {pool_address} "
                    f"[{from_iso}, {to_iso})"
                )
            if checkpoint is not None and checkpoint.complete:
                raise ValueError(
                    "checkpoint already complete; start a new fetch "
                    "or delete the checkpoint to re-run"
                )
        if checkpoint is None:
            checkpoint = FetchCheckpoint(
                pool=pool_address, from_iso=from_iso, to_iso=to_iso
            )

        seen: set[str] = set(checkpoint.seen_tx_hashes)
        trades: list[Trade] = []
        # NOTE: resumed runs do not re-fetch earlier pages, so `trades`
        # holds only this run's pages; counts/volume come from the
        # checkpoint. Callers needing the full trade list should run
        # without a checkpoint or collect pages themselves.
        volume = Decimal(checkpoint.volume_usd)
        duplicates = checkpoint.duplicates_seen
        skipped = checkpoint.skipped_missing_volume
        cursor = checkpoint.cursor
        pages = checkpoint.pages_fetched
        pages_at_start = pages

        truncated = False
        while True:
            if max_pages is not None and pages >= max_pages and cursor is not None:
                # Cap hit with more data waiting: explicit truncation.
                if checkpoint_path is not None:
                    save_checkpoint(checkpoint_path, checkpoint)
                if truncate_ok:
                    truncated = True
                    break
                raise TruncatedError(
                    f"trades/range hit max_pages={max_pages} for pool "
                    f"{pool_address} with next_cursor still set "
                    f"({pages} pages, {checkpoint.trades_seen} trades so far); "
                    "fetch is incomplete — resume from the checkpoint"
                )
            if max_pages is not None and pages >= max_pages:
                break
            if (
                max_new_pages is not None
                and pages - pages_at_start >= max_new_pages
                and cursor is not None
            ):
                # Per-run budget spent with more data waiting:
                # explicit truncation, same as the total cap.
                if checkpoint_path is not None:
                    save_checkpoint(checkpoint_path, checkpoint)
                if truncate_ok:
                    truncated = True
                    break
                raise TruncatedError(
                    f"trades/range hit max_new_pages={max_new_pages} "
                    f"for pool {pool_address} with next_cursor still set "
                    f"({pages} pages total, {checkpoint.trades_seen} "
                    "trades so far); fetch is incomplete — resume from "
                    "the checkpoint"
                )
            if (
                max_new_pages is not None
                and pages - pages_at_start >= max_new_pages
            ):
                break
            path = (
                f"/onchain/networks/{network}/pools/{pool_address}/trades/range"
                f"?from={from_iso}&to={to_iso}"
            )
            if cursor:
                path += f"&cursor={cursor}"
            body = self._request("GET", path)
            if not isinstance(body, dict):
                raise MissingDataError("trades/range returned a non-object body")
            data = body.get("data")
            if data is None:
                raise MissingDataError("trades/range returned no 'data' field")
            if not isinstance(data, list):
                raise MissingDataError("trades/range 'data' is not a list")
            pages += 1
            for item in data:
                trade = parse_trade(item)
                if not trade.tx_hash:
                    # A trade without an id cannot be de-duplicated or
                    # used as a boundary trade: record it as missing.
                    skipped += 1
                    continue
                if trade.tx_hash in seen:
                    duplicates += 1
                    continue
                seen.add(trade.tx_hash)
                trades.append(trade)
                if trade.volume_in_usd is None:
                    skipped += 1
                else:
                    volume += trade.volume_in_usd
            checkpoint.cursor = (body.get("meta") or {}).get("next_cursor")
            checkpoint.pages_fetched = pages
            checkpoint.trades_seen = len(seen)
            checkpoint.volume_usd = str(volume)
            checkpoint.seen_tx_hashes = sorted(seen)
            checkpoint.skipped_missing_volume = skipped
            checkpoint.duplicates_seen = duplicates
            cursor = checkpoint.cursor
            if checkpoint_path is not None:
                save_checkpoint(checkpoint_path, checkpoint)
            logger.info(
                "trades/range pool=%s page=%d trades=%d has_next=%s",
                pool_address, pages, len(data), bool(cursor),
            )
            if not cursor:
                break
            if not data:
                # Cursor set but page empty: do not spin forever.
                raise MissingDataError(
                    "trades/range returned an empty page with next_cursor set; "
                    "pagination state is inconsistent"
                )

        if checkpoint_path is not None:
            checkpoint.complete = not truncated
            save_checkpoint(checkpoint_path, checkpoint)

        quality = "ok"
        if not trades and checkpoint.trades_seen == 0:
            quality = "empty"
        elif skipped:
            quality = "partial_skipped"
        return TradesResult(
            pool=pool_address,
            from_iso=from_iso,
            to_iso=to_iso,
            trades=trades,
            pages_fetched=pages,
            total_volume_usd=volume,
            data_quality=quality,
            duplicates_seen=duplicates,
            skipped_missing_volume=skipped,
            complete=not truncated,
        )

    # -- OHLCV -----------------------------------------------------------
    def ohlcv_hourly(
        self,
        pool_address: str,
        from_iso: str,
        to_iso: str,
        *,
        network: str = "solana",
        empty_retries: int = 3,
    ) -> OhlcvResult:
        """Fetch hourly OHLCV candles for ``[from_iso, to_iso)``.

        Endpoint (recorded specification):
        ``GET /onchain/networks/{network}/pools/{pool}/ohlcv/hour``
        with ``aggregate=1&limit=1000&currency=usd`` and
        ``before_timestamp`` pagination (1-candle overlap, deduped
        by timestamp). Rows are ``[timestamp_unix, open, high, low,
        close, volume]``, newest-first. Candles are assumed
        timestamped at the bucket start (the GeckoTerminal
        convention for this endpoint family); the window filter
        keeps candles with ``from_iso <= ts < to_iso``. A live
        probe (Step 0, deferred) will confirm the bucket alignment.

        **Step 0 live probe DEFERRED** (founder stop order, 3 Dec
        2026 — non-production live CoinGecko probes stopped while
        the usage reconciliation is a priority): the hourly endpoint
        shape is implemented from the recorded specification (the
        feasibility script verified 1m/day on the same path family;
        the baseline records ACT returning 24 contiguous hourly
        candles). It has NOT been re-verified live. A response whose
        shape differs from the recorded one is reported as status
        ``ERROR`` rather than misread as data.

        A single empty ``ohlcv_list`` is transient, not absence:
        the page is re-requested up to ``empty_retries`` times on a
        spaced schedule before absence is recorded. Only after
        repeated retests is a window with no candles reported
        ``NOT_AVAILABLE_EMPTY``. Gaps are never forward-filled: a
        missing hour is "no trade observed". HTTP/transport failures
        are reported as ``ERROR`` (the partial series, if any, is
        discarded — an incomplete series would misstate coverage).
        """
        from_iso = validate_iso(from_iso, name="from")
        to_iso = validate_iso(to_iso, name="to")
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

        candles_by_ts: dict[int, OhlcvCandle] = {}
        bad_ohlc = 0
        pages_fetched = 0
        calls_made = 0
        error: str | None = None
        status = "AVAILABLE"

        def _fetch_page(before: int) -> list:
            """One OHLCV page; returns the raw ``ohlcv_list``.

            Raises :class:`MissingDataError` when the response shape
            differs from the recorded specification, and propagates
            the transport/HTTP errors :meth:`_request` raises after
            its retries.
            """
            nonlocal calls_made
            path = (
                f"/onchain/networks/{network}/pools/{pool_address}/ohlcv/hour"
                f"?aggregate=1&limit=1000&currency=usd&before_timestamp={before}"
            )
            body = self._request("GET", path)
            calls_made += 1
            if not isinstance(body, dict):
                raise MissingDataError("ohlcv/hour returned a non-object body")
            data = body.get("data")
            if not isinstance(data, dict):
                raise MissingDataError("ohlcv/hour returned no 'data' field")
            attrs = data.get("attributes")
            if not isinstance(attrs, dict) or "ohlcv_list" not in attrs:
                raise MissingDataError("ohlcv/hour returned no 'ohlcv_list'")
            rows = attrs["ohlcv_list"]
            if not isinstance(rows, list):
                raise MissingDataError("ohlcv/hour 'ohlcv_list' is not a list")
            return rows

        try:
            before_ts = to_unix
            while True:
                # -- one pagination step, with the empty-200 retest loop --
                rows: list = []
                attempts = 0
                while True:
                    rows = _fetch_page(before_ts)
                    if rows:
                        break
                    attempts += 1
                    if attempts > empty_retries:
                        break
                    self._sleep(float(2 ** (attempts - 1)))
                pages_fetched += 1
                if not rows:
                    # Empty after retests: no (more) candles exist.
                    break
                new_rows = 0
                earliest: int | None = None
                for row in rows:
                    candle = _parse_ohlcv_row(row)
                    if candle is None:
                        bad_ohlc += 1
                        continue
                    ts = candle.timestamp_unix
                    if earliest is None or ts < earliest:
                        earliest = ts
                    if ts in candles_by_ts:
                        continue
                    if not (from_unix <= ts < to_unix):
                        continue
                    candles_by_ts[ts] = candle
                    new_rows += 1
                if earliest is None or earliest <= from_unix:
                    break
                if new_rows == 0 and earliest >= before_ts:
                    # No progress: the API returned nothing new.
                    break
                before_ts = earliest
        except (CoinGeckoError, MissingDataError) as exc:
            # Discard the partial series: an incomplete series would
            # misstate coverage (fetched hours would be
            # indistinguishable from no-trade hours).
            candles_by_ts = {}
            bad_ohlc = 0
            error = f"ohlcv/hour lookup failed: {exc}"
            status = "ERROR"

        candles = sorted(
            candles_by_ts.values(), key=lambda c: c.timestamp_unix)
        if status != "ERROR":
            status = "AVAILABLE" if candles else "NOT_AVAILABLE_EMPTY"
        return OhlcvResult(
            pool=pool_address,
            from_iso=from_iso,
            to_iso=to_iso,
            candles=candles,
            status=status,
            hours_expected=hours_expected,
            candles_received=len(candles),
            missing_hours=max(0, hours_expected - len(candles)),
            bad_ohlc=bad_ohlc,
            pages_fetched=pages_fetched,
            calls_made=calls_made,
            error=error,
        )

    def last_trade_at_or_before(
        self,
        pool_address: str,
        from_iso: str,
        to_iso: str,
        *,
        network: str = "solana",
    ) -> Trade | None:
        """Newest trade at or before ``to_iso`` (page 1, newest-first).

        ``to_iso`` may carry full (second) precision. CoinGecko applies
        ``to`` at minute precision, so the API call widens ``to`` to the
        ceiling minute and the page-1 trades are filtered client-side
        to ``block_timestamp <= to_iso`` — otherwise every trade in the
        final partial minute [minute(T), T] would be missed (verified
        live 2 Dec 2026: ACT, JOB, ABR and Pnut all had trades in that
        tail after the recorded boundary trade).

        A busy final minute can push the boundary trade off page 1
        (verified live: GROKTIMUS had 148 trades in [22:22, 22:23),
        page 1 holding only trades after T). Pages are therefore
        fetched one at a time (via a temporary checkpoint) until a
        trade <= ``to_iso`` is found, up to 10 pages.

        Residual limitation: if more than 1,000 trades occur in
        (T, ceil-minute(T)], the true boundary trade is beyond the
        page bound and this returns ``None`` (missing data, never a
        wrong trade).

        This is the Route C boundary trade. Returns ``None`` when the
        window holds no trades — recorded as missing, never as zero.
        Raises :class:`MissingDataError` when the boundary trade lacks
        the ``tx_hash`` or prices Route C needs.
        """
        import os
        import tempfile

        to_api = _ceil_minute_iso(to_iso)
        to_dt = _parse_iso_ts(to_iso)
        with tempfile.TemporaryDirectory(prefix="route_c_boundary_") as tmp:
            checkpoint_path = os.path.join(tmp, "checkpoint.json")
            for page_no in range(1, 11):
                result = self.trades_range(
                    pool_address, from_iso, to_api, network=network,
                    max_pages=page_no, truncate_ok=True,
                    checkpoint_path=checkpoint_path,
                )
                for candidate in result.trades:
                    ts = _parse_iso_ts(candidate.block_timestamp)
                    if ts is not None and (to_dt is None or ts <= to_dt):
                        return self._checked_boundary_trade(candidate)
                if result.complete:
                    return None
        return None

    @staticmethod
    def _checked_boundary_trade(trade: Trade) -> Trade:
        """Validate a selected boundary trade has what Route C needs."""
        if not trade.tx_hash:
            raise MissingDataError("boundary trade has no tx_hash")
        if trade.price_from_in_usd is None or trade.price_to_in_usd is None:
            raise MissingDataError(
                f"boundary trade {trade.tx_hash} lacks USD prices"
            )
        return trade

    # -- accounting ------------------------------------------------------
    def usage_summary(self) -> dict:
        """Request-accounting totals vs the 500,000/month allowance."""
        return self.accounting.summary()


# CoinGecko may send Retry-After in seconds. Cap it: an unbounded
# server value would stall one request — and therefore one
# investigation thread — for that long per attempt (live defect
# class, 3 Dec 2026: a 3600s value would sleep an hour per retry).
# Floor at zero: time.sleep() rejects negative values.
MAX_RETRY_AFTER_S = 60.0


def _retry_after(headers: dict) -> float | None:
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value is None:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(seconds, MAX_RETRY_AFTER_S))


def build_client(
    *,
    use_helper: bool | None = None,
    accounting_path: str | Path | None = None,
    timeout: float | None = None,
    **client_kwargs,
) -> CoinGeckoClient:
    """Build a client the way this workspace does it.

    Default: the registered helper transport (key via surrogate, never
    in code/args/logs). Pass ``use_helper=False`` for standalone use
    with ``COINGECKO_API_KEY`` in the environment. A present but
    empty/blank key counts as absent (a renamed-away or blanked
    variable must degrade, not select a transport that can only
    fail). ``timeout`` bounds each transport attempt — callers on
    boot/health paths pass a short bound so a provider call can
    never block them for the transports' default 30 s/120 s.
    """
    if use_helper is None:
        use_helper = not (os.environ.get("COINGECKO_API_KEY") or "").strip()
    transport_kwargs = {} if timeout is None else {"timeout": timeout}
    if use_helper:
        transport: Transport = HelperTransport(**transport_kwargs)
    else:
        try:
            transport = UrllibTransport(**transport_kwargs)
        except TransportUnavailableError as err:
            # No/blank key on the standalone path: do not vanish
            # at construction with no accounting record (the
            # helper path records its failed attempt). The
            # client builds over an unavailable transport and the
            # first request fails fast through the normal attempt
            # path — one accounted record, distinct
            # ``transport_unavailable`` kind, exactly like the
            # missing-helper attempt.
            transport = UnavailableTransport(str(err))
    return CoinGeckoClient(
        transport, accounting_path=accounting_path, **client_kwargs
    )
