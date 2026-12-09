"""Top-trader flow (insight-08 read (b)).

Reads CoinGecko ``GET /onchain/networks/solana/tokens/{mint}/
top_traders`` on the current key and reports how the returned
traders split between inflow and outflow trades. A trader with
outflow trades and zero inflow trades is reported as
"outflow-only" — a direct reading of the returned counts, nothing
more.

Availability (verified live 2026-12-09): the endpoint returns
HTTP 200 on the held key (plan label ``Other``, founder-confirmed
Analyst; 9,875 / 500,000 calls used at the start of the probe).
The 2 Dec 2026 keyless probe returned 401 — the endpoint is gated
for keyless callers but open on this key, so the read is NOT
blocked. If the key ever stops unlocking it, a 401/403 is
recorded as status ``blocked`` with the HTTP status, never as
fabricated trader data.

The source states no time window for the totals: they are
reported as lifetime totals as returned. A trader's
``token_balance`` of null is reported as "no balance reported",
never as zero. No verdict is drawn anywhere in this module.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from ..providers.coingecko.errors import AuthError, CoinGeckoError

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_decimal(value) -> Decimal | None:
    """A JSON number-or-string as Decimal, or None when unusable."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _to_int(value) -> int | None:
    """A JSON count as int, or None when it is not a whole number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            parsed = int(value)
        except ValueError:
            return None
        return parsed
    return None


def summarize_top_traders(traders: list) -> dict:
    """Summarise a ``top_traders`` trader list (pure function).

    Returns ``{"trader_count", "outflow_only_count",
    "both_direction_count", "outflow_only", "traders",
    "traders_skipped_malformed", "total_inflow_usd",
    "total_outflow_usd"}``. ``outflow_only`` lists the traders
    with outflow trades and zero inflow trades, each with its
    address, outflow count, outflow USD and reported balance.
    Traders without usable counts are skipped and counted, never
    invented. USD totals are exact-decimal sums rendered as
    strings.
    """
    parsed: list[dict] = []
    skipped = 0
    for entry in traders:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        address = entry.get("address")
        buy_count = _to_int(entry.get("total_buy_count"))
        sell_count = _to_int(entry.get("total_sell_count"))
        if not isinstance(address, str) or not address:
            skipped += 1
            continue
        if buy_count is None or sell_count is None:
            skipped += 1
            continue
        parsed.append({
            "address": address,
            "buy_count": buy_count,
            "sell_count": sell_count,
            "buy_usd": _to_decimal(entry.get("total_buy_usd")),
            "sell_usd": _to_decimal(entry.get("total_sell_usd")),
            "token_balance": entry.get("token_balance"),
        })
    outflow_only = [
        t for t in parsed
        if t["buy_count"] == 0 and t["sell_count"] > 0
    ]
    both_direction = [
        t for t in parsed
        if t["buy_count"] > 0 and t["sell_count"] > 0
    ]
    total_buy = sum(
        (t["buy_usd"] for t in parsed if t["buy_usd"] is not None),
        Decimal(0),
    )
    total_sell = sum(
        (t["sell_usd"] for t in parsed if t["sell_usd"] is not None),
        Decimal(0),
    )
    return {
        "trader_count": len(parsed),
        "outflow_only_count": len(outflow_only),
        "both_direction_count": len(both_direction),
        "outflow_only": [
            {
                "address": t["address"],
                "sell_count": t["sell_count"],
                "sell_usd": (
                    str(t["sell_usd"]) if t["sell_usd"] is not None
                    else None
                ),
                "token_balance": t["token_balance"],
            }
            for t in outflow_only
        ],
        "traders": [
            {
                "address": t["address"],
                "buy_count": t["buy_count"],
                "sell_count": t["sell_count"],
                "buy_usd": (
                    str(t["buy_usd"]) if t["buy_usd"] is not None
                    else None
                ),
                "sell_usd": (
                    str(t["sell_usd"]) if t["sell_usd"] is not None
                    else None
                ),
                "token_balance": t["token_balance"],
            }
            for t in parsed
        ],
        "traders_skipped_malformed": skipped,
        "total_inflow_usd": str(total_buy),
        "total_outflow_usd": str(total_sell),
    }


def _blank_record(mint: str, *, status: str, observed_at: str) -> dict:
    return {
        "status": status,
        "mint": mint,
        "trader_count": None,
        "outflow_only_count": None,
        "both_direction_count": None,
        "outflow_only": [],
        "traders": [],
        "traders_skipped_malformed": None,
        "total_inflow_usd": None,
        "total_outflow_usd": None,
        "time_window": None,
        "time_window_note": (
            "the source states no time window for these totals"
        ),
        "http_status": None,
        "observed_at_utc": observed_at,
        "source": (
            "CoinGecko GET /onchain/networks/solana/tokens/"
            f"{mint}/top_traders"
        ),
        "error": None,
    }


def resolve_top_trader_flow(
    client, mint: str, *, observed_at: str | None = None,
    request=None,
) -> dict:
    """Resolve a mint's top-trader flow from CoinGecko.

    ``client`` is a :class:`CoinGeckoClient`. The request goes
    through the client's authenticated entry point
    (``client._request``: rate limiting, retries, per-request
    accounting) unless ``request`` is passed — tests pass a fake
    returning a saved response. A 401/403 is recorded as status
    ``blocked`` (the endpoint is not available on the key's plan);
    any other failure is ``failed`` with the reason. Never raises
    for provider failures; raises ValueError only for a bad mint
    argument.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    observed = observed_at or _now_iso()
    call = request
    if call is None:
        call = getattr(client, "_request", None)
    if not callable(call):
        record = _blank_record(mint, status="not_attempted", observed_at=observed)
        record["error"] = (
            "no top-trader lookup ran in this check: the CoinGecko "
            "client has no request entry point"
        )
        return record
    path = f"/onchain/networks/solana/tokens/{mint}/top_traders"
    try:
        body = call("GET", path)
    except AuthError as exc:
        record = _blank_record(mint, status="blocked", observed_at=observed)
        record["http_status"] = getattr(exc, "status", None)
        record["error"] = (
            "top_traders is not available on the current CoinGecko "
            f"plan (HTTP {getattr(exc, 'status', None)}): {exc}"
        )
        return record
    except CoinGeckoError as exc:
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["http_status"] = getattr(exc, "status", None)
        record["error"] = f"top_traders lookup failed: {exc}"
        return record
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["error"] = f"top_traders lookup failed: {exc}"
        return record
    if not isinstance(body, dict):
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["error"] = "top_traders returned a non-object body"
        return record
    data = body.get("data")
    attributes = data.get("attributes") if isinstance(data, dict) else None
    traders = (
        attributes.get("traders")
        if isinstance(attributes, dict) else None
    )
    if not isinstance(traders, list):
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["http_status"] = 200
        record["error"] = (
            "top_traders returned no trader list in its attributes"
        )
        return record
    record = _blank_record(mint, status="complete", observed_at=observed)
    record["http_status"] = 200
    record.update(summarize_top_traders(traders))
    record["source"] = (
        "CoinGecko GET /onchain/networks/solana/tokens/"
        f"{mint}/top_traders"
    )
    record["observed_at_utc"] = observed
    return record
