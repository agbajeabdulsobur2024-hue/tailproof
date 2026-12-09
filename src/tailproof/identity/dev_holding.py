"""Developer holding % (insight-08 read (c)).

Reads CoinGecko ``GET /onchain/networks/solana/pools/{pool}/info``
and reports the ``developer_holding_percentage`` field for the
pool's token, with the developer address as returned. An absent
field is UNKNOWN, never zero.

The ``/info`` response carries one entry per token in the pool
(``data`` is a list): the entry for the investigation's mint is
selected by id (``solana_{mint}``). The source does not state how
the developer address is identified, and this read does not
cross-check it against the creator record — that limitation is
stated in the fact. (For JOB, the reported developer address
``BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo`` matches the
first signer of the creation transaction in the repo's own
``tests/unit/fixtures/creation_tx_job.json``; that cross-check is
supporting evidence for the implement report, not part of this
read.) No verdict is drawn anywhere in this module.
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


def parse_pool_info(body, mint: str) -> dict:
    """Parse a pool ``/info`` body for one mint (pure function).

    Returns ``{"developer_address", "developer_holding_percentage",
    "developer_holding_known", "mint_authority",
    "freeze_authority", "is_honeypot", "holders_count",
    "holders_distribution"}``. ``developer_holding_percentage``
    is a float when the field is present and numeric, else None
    with ``developer_holding_known`` False. Raises ValueError
    when the body has no entry for the mint.
    """
    if not isinstance(body, dict):
        raise ValueError("pool info body is not an object")
    data = body.get("data")
    entries = data if isinstance(data, list) else [data]
    wanted = f"solana_{mint}"
    entry = None
    for item in entries:
        if not isinstance(item, dict):
            continue
        if item.get("id") == wanted or str(item.get("id") or "").endswith(mint):
            entry = item
            break
    if entry is None:
        raise ValueError(
            f"pool info returned no entry for mint {mint}"
        )
    attributes = entry.get("attributes")
    if not isinstance(attributes, dict):
        raise ValueError(
            f"pool info entry for mint {mint} has no attributes"
        )
    holding = _to_decimal(attributes.get("developer_holding_percentage"))
    holders = attributes.get("holders")
    holders_count = None
    holders_distribution = None
    if isinstance(holders, dict):
        count = holders.get("count")
        if isinstance(count, int) and not isinstance(count, bool):
            holders_count = count
        distribution = holders.get("distribution_percentage")
        if isinstance(distribution, dict):
            holders_distribution = distribution
    return {
        "developer_address": attributes.get("developer_address"),
        "developer_holding_percentage": (
            float(holding) if holding is not None else None
        ),
        "developer_holding_raw": attributes.get(
            "developer_holding_percentage"
        ),
        "developer_holding_known": holding is not None,
        "mint_authority": attributes.get("mint_authority"),
        "freeze_authority": attributes.get("freeze_authority"),
        "is_honeypot": attributes.get("is_honeypot"),
        "holders_count": holders_count,
        "holders_distribution": holders_distribution,
    }


def _blank_record(pool: str, mint: str, *, status: str, observed_at: str) -> dict:
    return {
        "status": status,
        "pool": pool,
        "mint": mint,
        "developer_address": None,
        "developer_holding_percentage": None,
        "developer_holding_raw": None,
        "developer_holding_known": False,
        "mint_authority": None,
        "freeze_authority": None,
        "is_honeypot": None,
        "holders_count": None,
        "holders_distribution": None,
        "http_status": None,
        "observed_at_utc": observed_at,
        "source": (
            "CoinGecko GET /onchain/networks/solana/pools/"
            f"{pool}/info"
        ),
        "error": None,
    }


def resolve_dev_holding(
    client, pool: str, *, mint: str, observed_at: str | None = None,
    request=None,
) -> dict:
    """Resolve a mint's developer holding % from pool ``/info``.

    ``client`` is a :class:`CoinGeckoClient`; ``pool`` is the
    pool address and ``mint`` the token mint whose entry is
    selected from the response. The request goes through the
    client's authenticated entry point (``client._request``:
    rate limiting, retries, per-request accounting) unless
    ``request`` is passed — tests pass a fake returning a saved
    response. A 401/403 is recorded as status ``blocked``; any
    other failure is ``failed`` with the reason. A successful
    lookup whose response carries no developer-holding figure is
    still status ``complete`` — the FIELD is unknown, not the
    lookup. Never raises for provider failures; raises
    ValueError only for a bad pool/mint argument.
    """
    if not isinstance(pool, str) or not pool.strip():
        raise ValueError("pool address is empty; a pool address is required")
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    pool = pool.strip()
    mint = mint.strip()
    observed = observed_at or _now_iso()
    call = request
    if call is None:
        call = getattr(client, "_request", None)
    if not callable(call):
        record = _blank_record(
            pool, mint, status="not_attempted", observed_at=observed
        )
        record["error"] = (
            "no developer-holding lookup ran in this check: the "
            "CoinGecko client has no request entry point"
        )
        return record
    path = f"/onchain/networks/solana/pools/{pool}/info"
    try:
        body = call("GET", path)
    except AuthError as exc:
        record = _blank_record(
            pool, mint, status="blocked", observed_at=observed
        )
        record["http_status"] = getattr(exc, "status", None)
        record["error"] = (
            "pool info is not available on the current CoinGecko "
            f"plan (HTTP {getattr(exc, 'status', None)}): {exc}"
        )
        return record
    except CoinGeckoError as exc:
        record = _blank_record(
            pool, mint, status="failed", observed_at=observed
        )
        record["http_status"] = getattr(exc, "status", None)
        record["error"] = f"pool info lookup failed: {exc}"
        return record
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        record = _blank_record(
            pool, mint, status="failed", observed_at=observed
        )
        record["error"] = f"pool info lookup failed: {exc}"
        return record
    try:
        parsed = parse_pool_info(body, mint)
    except ValueError as exc:
        record = _blank_record(
            pool, mint, status="failed", observed_at=observed
        )
        record["http_status"] = 200
        record["error"] = str(exc)
        return record
    record = _blank_record(
        pool, mint, status="complete", observed_at=observed
    )
    record["http_status"] = 200
    record.update(parsed)
    return record
