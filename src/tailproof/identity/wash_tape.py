"""Pool-trade flow (insight-08 read (d)) — wash-trade tape.

Reads the most recent pool trades from the keyless GeckoTerminal
endpoint ``GET /api/v2/networks/solana/pools/{pool}/trades``
(at most 300 trades, newest first) and reports the bounded
two-sided-flow statistics: how many wallets traded, how many
traded in both directions, and how often each wallet changed
direction.

What this read does NOT do — and why its wash-trade detection is
DEFERRED, not landed: pool trade records carry one signer per
trade (``tx_from_address``) and no counterparty, so self-trading
— the same entity on both sides of one trade — cannot be
established from them at all. And alternating direction is what
ordinary active trading looks like: in JOB's window 54 of 77
wallets traded in both directions and 31 changed direction at
least twice. Any ping-pong threshold would flag normal flow as
"wash tape", so no such threshold is defined here. A genuine
wash-trade finding would need counterparty-level evidence (both
sides of a trade identified), which this read does not have.

The record therefore carries the observed flow statistics (status
``complete`` when the fetch and the count completed) alongside
``wash_trading: "not_established"`` and
``detection: "deferred"`` with the reason above. The fact renders
the statistics and states the non-establishment plainly. No
verdict is drawn anywhere in this module.
"""

from __future__ import annotations

import json
import logging
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from ..providers.geckoterminal.client import BASE_URL

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
_BACKOFF_BASE_S = 2.0
_RETRY_AFTER_CAP_S = 60.0
# Direction changes that mark the "repeated round-trip" band in
# the reported statistics. These are reporting bands for the
# observed flow, not a wash-trade threshold — no threshold is
# defined (see the module docstring).
ALTERNATION_BANDS = (1, 2, 3)

DETECTION_DEFERRED_REASON = (
    "Pool trade records carry one signer per trade and no "
    "counterparty, so self-trading cannot be established from "
    "them; alternating direction is also produced by ordinary "
    "active trading, so the pattern cannot separate wash trading "
    "from normal flow. A wash-trade finding would need "
    "counterparty-level evidence, which this read does not have."
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class PoolTradesError(Exception):
    """A pool-trades fetch failed (transport, HTTP or shape)."""


def _retry_after(headers) -> float | None:
    value = headers.get("Retry-After") or headers.get("retry-after")
    if value is None:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(seconds, _RETRY_AFTER_CAP_S))


def fetch_recent_trades(pool: str, *, sleep: bool = True) -> dict:
    """Fetch the most recent pool trades (keyless GeckoTerminal).

    One page, at most 300 trades, newest first. Retries 429 / 5xx
    / transport failures (3 attempts, backoff, Retry-After
    honoured capped at 60 s). An empty 200 page is retested once:
    a single empty response is never treated as "no trades
    exist" (the free tier returns transient empties). Returns
    the parsed body. Raises :class:`PoolTradesError` on failure.
    """
    url = f"{BASE_URL}/networks/solana/pools/{pool}/trades"
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            req = urllib.request.Request(
                url, headers={"Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                headers = getattr(resp, "headers", None) or {}
                status = getattr(resp, "status", 200)
                if status != 200:
                    raise PoolTradesError(
                        f"pool trades returned HTTP {status}"
                    )
                body = json.loads(raw.decode())
        except PoolTradesError as exc:
            last_error = exc
            if attempt == MAX_ATTEMPTS - 1:
                raise
            if sleep:
                time.sleep(_BACKOFF_BASE_S * (2 ** attempt))
            continue
        except urllib.error.HTTPError as exc:
            status = exc.code
            retry_after = _retry_after(exc.headers or {})
            if status in (429,) or status >= 500:
                last_error = PoolTradesError(
                    f"pool trades returned HTTP {status}"
                )
                if attempt == MAX_ATTEMPTS - 1:
                    raise last_error from exc
                if sleep:
                    wait = (
                        retry_after
                        if retry_after is not None
                        else _BACKOFF_BASE_S * (2 ** attempt)
                    )
                    time.sleep(wait + random.uniform(0, 0.5))
                continue
            raise PoolTradesError(
                f"pool trades returned HTTP {status}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError,
                ValueError) as exc:
            last_error = PoolTradesError(f"pool trades fetch failed: {exc}")
            if attempt == MAX_ATTEMPTS - 1:
                raise last_error from exc
            if sleep:
                time.sleep(
                    _BACKOFF_BASE_S * (2 ** attempt)
                    + random.uniform(0, 0.5)
                )
            continue
        if isinstance(body, dict) and body.get("data") == []:
            # Empty page: retest once before recording absence.
            if attempt == 0:
                if sleep:
                    time.sleep(_BACKOFF_BASE_S)
                continue
        return body
    raise last_error or PoolTradesError("pool trades fetch failed")


def count_alternations(kinds: list[str]) -> int:
    """Direction changes in a time-ordered kind list."""
    return sum(
        1 for i in range(1, len(kinds)) if kinds[i] != kinds[i - 1]
    )


def _to_decimal(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def summarize_pool_trades(trades: list) -> dict:
    """Summarise pool-trade rows (pure function).

    Returns ``{"trade_count", "window_start_utc",
    "window_end_utc", "wallet_count", "both_direction_wallets",
    "alternation_counts", "top_wallets",
    "trades_skipped_malformed", "kinds"}``. ``kinds`` counts
    trades by direction as returned. ``top_wallets`` lists the
    five wallets with the most direction changes (address, trade
    count, inflow/outflow counts, alternations, volume USD).
    Rows missing a direction, a signer, or a timestamp are
    skipped and counted, never invented. Timestamps order each
    wallet's trades; ties keep the returned order.
    """
    parsed: list[dict] = []
    skipped = 0
    kinds: dict[str, int] = {}
    for entry in trades:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        attributes = entry.get("attributes")
        if not isinstance(attributes, dict):
            skipped += 1
            continue
        kind = attributes.get("kind")
        wallet = attributes.get("tx_from_address")
        timestamp = attributes.get("block_timestamp")
        if kind not in ("buy", "sell"):
            skipped += 1
            continue
        if not isinstance(wallet, str) or not wallet:
            skipped += 1
            continue
        if not isinstance(timestamp, str) or not timestamp:
            skipped += 1
            continue
        kinds[kind] = kinds.get(kind, 0) + 1
        parsed.append({
            "kind": kind,
            "wallet": wallet,
            "timestamp": timestamp,
            "volume_usd": _to_decimal(attributes.get("volume_in_usd")),
            "tx_hash": attributes.get("tx_hash"),
        })
    by_wallet: dict[str, list[dict]] = {}
    for row in parsed:
        by_wallet.setdefault(row["wallet"], []).append(row)
    both_direction = 0
    alternation_counts = {f"at_least_{n}": 0 for n in ALTERNATION_BANDS}
    wallet_rows = []
    for wallet, rows in by_wallet.items():
        ordered = sorted(rows, key=lambda r: r["timestamp"])
        row_kinds = [r["kind"] for r in ordered]
        alternations = count_alternations(row_kinds)
        buys = sum(1 for k in row_kinds if k == "buy")
        sells = len(row_kinds) - buys
        if buys > 0 and sells > 0:
            both_direction += 1
        for n in ALTERNATION_BANDS:
            if alternations >= n:
                alternation_counts[f"at_least_{n}"] += 1
        volume = sum(
            (r["volume_usd"] for r in rows if r["volume_usd"] is not None),
            Decimal(0),
        )
        wallet_rows.append({
            "address": wallet,
            "trade_count": len(rows),
            "buy_count": buys,
            "sell_count": sells,
            "alternations": alternations,
            "volume_usd": str(volume),
        })
    wallet_rows.sort(
        key=lambda r: (-r["alternations"], -r["trade_count"], r["address"])
    )
    timestamps = sorted(r["timestamp"] for r in parsed)
    return {
        "trade_count": len(parsed),
        "window_start_utc": timestamps[0] if timestamps else None,
        "window_end_utc": timestamps[-1] if timestamps else None,
        "wallet_count": len(by_wallet),
        "both_direction_wallets": both_direction,
        "alternation_counts": alternation_counts,
        "top_wallets": wallet_rows[:5],
        "trades_skipped_malformed": skipped,
        "kinds": kinds,
    }


def _blank_record(pool: str, *, status: str, observed_at: str) -> dict:
    return {
        "status": status,
        "pool": pool,
        "trade_count": None,
        "window_start_utc": None,
        "window_end_utc": None,
        "wallet_count": None,
        "both_direction_wallets": None,
        "alternation_counts": None,
        "top_wallets": [],
        "trades_skipped_malformed": None,
        "kinds": {},
        "wash_trading": "not_established",
        "detection": "deferred",
        "detection_deferred_reason": DETECTION_DEFERRED_REASON,
        "observed_at_utc": observed_at,
        "source": (
            "GeckoTerminal GET /api/v2/networks/solana/pools/"
            f"{pool}/trades (keyless, most recent 300 trades)"
        ),
        "error": None,
    }


def resolve_wash_tape(
    pool: str, *, fetch_trades=None, observed_at: str | None = None,
    sleep: bool = True,
) -> dict:
    """Resolve a pool's recent-trade flow (wash-trade tape).

    ``fetch_trades`` is a callable taking the pool address and
    returning the parsed trades body; it defaults to the keyless
    GeckoTerminal fetch. Tests pass a fake returning a saved
    response. Never raises for fetch failures: a failed fetch is
    returned as a record with the status and reason stated.
    Raises ValueError only for a bad pool argument. The returned
    record always carries ``wash_trading: "not_established"``
    and ``detection: "deferred"`` — see the module docstring.
    """
    if not isinstance(pool, str) or not pool.strip():
        raise ValueError("pool address is empty; a pool address is required")
    pool = pool.strip()
    observed = observed_at or _now_iso()
    fetch = fetch_trades
    if fetch is None:
        def fetch(pool_address: str) -> dict:
            return fetch_recent_trades(pool_address, sleep=sleep)
    try:
        body = fetch(pool)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        record = _blank_record(pool, status="failed", observed_at=observed)
        record["error"] = f"pool trades lookup failed: {exc}"
        return record
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        record = _blank_record(pool, status="failed", observed_at=observed)
        record["error"] = "pool trades returned no trade list"
        return record
    record = _blank_record(pool, status="complete", observed_at=observed)
    record.update(summarize_pool_trades(body["data"]))
    if record["trade_count"] == 0:
        record["error"] = (
            "no trades returned in the most recent page: the pool "
            "may be inactive, or the response may be transient "
            "(an empty page was retested once)"
        )
    return record
