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
- **Accounting.** Every HTTP attempt is counted and persisted.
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
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .accounting import RATE_LIMIT_PER_MINUTE, RequestAccounting
from .checkpoint import FetchCheckpoint, load_checkpoint, save_checkpoint
from .errors import (
    RETRYABLE,
    CoinGeckoError,
    MissingDataError,
    TruncatedError,
    error_for_status,
)
from .transport import HelperTransport, Transport, UrllibTransport

logger = logging.getLogger(__name__)

BASE_PATH = "/onchain"
PAGE_SIZE = 100  # documented CoinGecko trades/range page size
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
        self._sleep_enabled = sleep
        self._last_request_at = 0.0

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
        retries. The endpoint label used for accounting strips query
        strings (no pool addresses or cursors in the label).
        """
        endpoint = path.split("?")[0]
        last_error: CoinGeckoError | None = None
        for attempt in range(self.max_retries + 1):
            self._rate_limit_wait()
            try:
                status, headers, body = self.transport.request(method, path)
            except Exception as err:  # transport-level failure: retryable
                self.accounting.record(endpoint, None)
                last_error = err if isinstance(err, CoinGeckoError) else None
                if attempt == self.max_retries:
                    raise last_error or CoinGeckoError(str(err)) from err
                self._backoff(attempt, retry_after=None)
                continue
            self.accounting.record(endpoint, status)
            if status == 200:
                return body
            err = error_for_status(status, body)
            if not isinstance(err, RETRYABLE) or attempt == self.max_retries:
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

    # -- trades/range ----------------------------------------------------
    def trades_range(
        self,
        pool_address: str,
        from_iso: str,
        to_iso: str,
        *,
        network: str = "solana",
        max_pages: int | None = None,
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

        With ``checkpoint_path`` set, a previous run's checkpoint is
        resumed exactly (same pool + window required); progress is
        saved after every page.
        """
        from_iso = validate_iso(from_iso, name="from")
        to_iso = validate_iso(to_iso, name="to")
        if max_pages is not None and max_pages < 1:
            raise ValueError("max_pages must be >= 1")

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


def _retry_after(headers: dict) -> float | None:
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_client(
    *,
    use_helper: bool | None = None,
    accounting_path: str | Path | None = None,
    **client_kwargs,
) -> CoinGeckoClient:
    """Build a client the way this workspace does it.

    Default: the registered helper transport (key via surrogate, never
    in code/args/logs). Pass ``use_helper=False`` for standalone use
    with ``COINGECKO_API_KEY`` in the environment.
    """
    if use_helper is None:
        use_helper = "COINGECKO_API_KEY" not in os.environ
    transport: Transport = (
        HelperTransport() if use_helper else UrllibTransport()
    )
    return CoinGeckoClient(
        transport, accounting_path=accounting_path, **client_kwargs
    )
