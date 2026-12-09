"""Same-name/same-symbol first-creation ordering (originality evidence).

The question "is this mint the original token or a copycat?" cannot
be answered from anything the check previously collected: a matching
name/symbol is not identity proof, and a clean authority audit does
not distinguish originals from copycats. The strongest observable
proxy is first-creation ordering across same-name/same-symbol mints:
enumerate every mint whose token name and symbol exactly match this
token's, order them by earliest pool creation, and state where this
mint falls.

Enumeration source: CoinGecko ``GET /onchain/search/pools`` (the
existing Pro key; one call per results page). Each result carries
its base token (mint, name, symbol — via the ``included`` token
resources) and ``pool_created_at``. Distinct base mints with an
exact name+symbol match are the candidate set; their earliest pool
creation times give the ordering. The search is provider-bounded
and relevance-ordered, so:

- the candidate set is "found via CoinGecko search", never "all
  mints that exist";
- an incomplete search (page cap reached with a full last page)
  can never support "no earlier mint exists" — it is recorded
  incomplete, and the ordering fact stays UNKNOWN;
- even a complete search only refutes the *same-symbol* copycat
  hypothesis within the searched set. It does not rule out an
  earlier same-symbol mint outside CoinGecko's index, or copying
  of a *different*-symbol original. The report carries both
  caveats in the fact's ``does_not_establish`` line, and the fact
  is OBSERVED, never VERIFIED original.

Live shape (probed 9 Dec 2026, query ``JOB``, network ``solana``):
20 pools per page, no ``meta`` pagination object — the last page is
the one returning fewer than 20 items. The full search ran 28
pages / 554 pools, with 65 exact ``DogWifJob`` / ``JOB`` candidate
mints; this mint (``9Pq7aLAbh…``) has the earliest pool created
(2026-10-27T19:13:28Z — ``pool_created_at``, pool chronology, not
mint chronology), followed by a flood of copycats from
2026-12-01. A short symbol matches hundreds of pools, so the
default page cap is 30 — enough to complete the JOB search — and
completeness is always recorded. The record is reused from a
stored investigation when complete and observed within 24 hours
(the census freshness rule): a later copycat cannot move this
mint off the earliest spot, and a re-search within a day would
only re-find the same ordering.

Never raises for provider failures: a failed or incomplete search
is returned as a record with the status and reason stated, so the
report renders UNKNOWN instead of crashing.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

__all__ = [
    "SEARCH_POOLS_DEFAULT_MAX_PAGES",
    "ORIGINALITY_FRESHNESS_HOURS",
    "extract_candidates",
    "resolve_originality",
    "validate_completed_originality_record",
    "validate_originality_record",
]

# Default page cap for the same-symbol search. 30 pages covers the
# full JOB search (28 pages, probed 9 Dec 2026) with headroom; a
# cap hit is recorded incomplete, never treated as complete.
SEARCH_POOLS_DEFAULT_MAX_PAGES = 30
# A complete ordering record is reused within this window (the
# holder-census freshness rule): later copycats cannot displace
# the earliest mint, so a daily re-search adds no ordering value.
ORIGINALITY_FRESHNESS_HOURS = 24

STATUSES = (
    "complete",
    "incomplete",
    "failed",
    "not_attempted",
)


def _now_iso() -> str:
    """Current UTC time, seconds precision, Z-suffixed."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_observed_at(value) -> datetime | None:
    """An ISO UTC timestamp as a datetime, or None when unusable."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def extract_candidates(pages, *, name: str, symbol: str) -> list[dict]:
    """Exact name+symbol candidate mints from search result pages.

    ``pages`` are raw search-response bodies (each with ``data``
    pool items and ``included`` token resources). A pool counts
    when its base token's name AND symbol exactly equal the
    queried name and symbol (case-sensitive, no substring or
    fuzzy match — "Job", "jobcoin" and "$JOB" are different
    tokens). One entry per distinct mint: the earliest
    ``pool_created_at`` across all of that mint's pools and the
    pool it came from. Returned earliest-first.
    """
    earliest: dict[str, dict] = {}
    for body in pages or []:
        if not isinstance(body, dict):
            continue
        included = {}
        for item in body.get("included") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "token":
                continue
            included[item.get("id")] = item
        for pool in body.get("data") or []:
            if not isinstance(pool, dict):
                continue
            rels = pool.get("relationships") or {}
            base = (rels.get("base_token") or {}).get("data") or {}
            token = included.get(base.get("id")) if isinstance(base, dict) else None
            if token is None:
                continue
            attrs = token.get("attributes") or {}
            if attrs.get("name") != name or attrs.get("symbol") != symbol:
                continue
            mint = attrs.get("address")
            if not isinstance(mint, str) or not mint:
                continue
            created_at = (pool.get("attributes") or {}).get("pool_created_at")
            if not isinstance(created_at, str) or not created_at:
                continue
            pool_address = (pool.get("attributes") or {}).get("address")
            current = earliest.get(mint)
            if current is None or created_at < current["earliest_pool_created_at"]:
                earliest[mint] = {
                    "mint": mint,
                    "name": name,
                    "symbol": symbol,
                    "earliest_pool_created_at": created_at,
                    "earliest_pool": pool_address,
                }
    return sorted(
        earliest.values(),
        key=lambda c: c["earliest_pool_created_at"],
    )


def validate_originality_record(record, mint: str) -> bool:
    """True when ``record`` is a structurally valid record for ``mint``.

    Any status counts: a complete record is reusable, an
    incomplete one records that the search did not finish. Only
    shape and mint are checked.
    """
    if not isinstance(record, dict):
        return False
    if record.get("mint") != mint:
        return False
    if record.get("status") not in STATUSES:
        return False
    if not isinstance(record.get("candidate_mints"), list):
        return False
    return True


def validate_completed_originality_record(record, mint: str) -> bool:
    """True when ``record`` is a complete ordering record for ``mint``.

    A complete record searched every page (``complete`` True) and
    names the queried mint's ordering position. Anything else is
    not reusable as a whole — the search runs again.
    """
    if not validate_originality_record(record, mint):
        return False
    if record.get("status") != "complete":
        return False
    if record.get("complete") is not True:
        return False
    return record.get("queried_mint_found") is True


def _fresh(record: dict) -> bool:
    """True when a complete record was observed within the reuse window."""
    observed = _parse_observed_at(record.get("observed_at_utc"))
    if observed is None:
        return False
    age = datetime.now(timezone.utc) - observed
    return age.total_seconds() <= ORIGINALITY_FRESHNESS_HOURS * 3600


def _blank_record(mint: str, name: str, symbol: str, query: str) -> dict:
    """An originality record with every field present, nothing claimed."""
    return {
        "status": "not_attempted",
        "mint": mint,
        "name": name,
        "symbol": symbol,
        "query": query,
        "network": "solana",
        "pages_fetched": 0,
        "complete": False,
        "candidate_mints": [],
        "candidate_count": 0,
        "queried_mint_found": False,
        "is_earliest": None,
        "earlier_mint": None,
        "earlier_mint_created_at": None,
        "earliest_mint": None,
        "earliest_mint_created_at": None,
        "error": None,
        "observed_at_utc": _now_iso(),
        "retrieved_from": None,
    }


def resolve_originality(
    coingecko,
    *,
    mint: str,
    name: str | None,
    symbol: str | None,
    network: str = "solana",
    prior_record: dict | None = None,
    max_pages: int = SEARCH_POOLS_DEFAULT_MAX_PAGES,
) -> dict | None:
    """Order this mint by first creation among same-name/symbol mints.

    Returns the evidence record (see module docstring), or None
    when no search ran: no CoinGecko client, or no name/symbol to
    search by (a name/symbol is provider metadata, not identity —
    without it there is no query to run). Never raises for
    provider failures: a failed or incomplete search is a record
    with the status and reason stated.

    ``prior_record`` is a complete ordering record from a stored
    investigation (the durable path — Postgres); when fresh
    (observed within 24 hours) it is reused with zero CoinGecko
    calls, since a later copycat cannot displace the earliest
    mint.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    if not name or not symbol:
        return None
    query = symbol
    if prior_record is not None:
        if validate_completed_originality_record(prior_record, mint) \
                and _fresh(prior_record):
            record = dict(prior_record)
            record["candidate_mints"] = [
                dict(c) for c in prior_record.get("candidate_mints") or []
            ]
            record["retrieved_from"] = "prior_investigation_record"
            return record
        logger.warning(
            "originality prior record not reused for mint %s", mint,
        )
    record = _blank_record(mint, name, symbol, query)
    search_pools = getattr(coingecko, "search_pools", None) if coingecko is not None else None
    if not callable(search_pools):
        record["error"] = (
            "no same-symbol search ran in this check: the CoinGecko "
            "client has no search_pools method"
        )
        return record
    try:
        result = search_pools(
            query, network=network,
            include="base_token,quote_token,dex",
            max_pages=max_pages,
        )
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        record["status"] = "failed"
        record["error"] = (
            "same-symbol search failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
        return record
    pages = getattr(result, "pages", None)
    if pages is None:
        # A dict-shaped result is accepted for test seams.
        pages = result.get("pages") if isinstance(result, dict) else None
    pages_fetched = getattr(result, "pages_fetched", None)
    if pages_fetched is None and isinstance(result, dict):
        pages_fetched = result.get("pages_fetched")
    complete = getattr(result, "complete", None)
    if complete is None and isinstance(result, dict):
        complete = result.get("complete")
    record["pages_fetched"] = pages_fetched or 0
    record["complete"] = bool(complete)
    record["retrieved_from"] = "live_search"
    candidates = extract_candidates(pages or [], name=name, symbol=symbol)
    record["candidate_mints"] = candidates
    record["candidate_count"] = len(candidates)
    if not candidates:
        record["status"] = "complete" if complete else "incomplete"
        record["error"] = (
            "no same-name/same-symbol mint was found in the searched "
            "set" if complete else
            "the search did not complete, and no same-name/same-symbol "
            "mint was found in the pages fetched"
        )
        return record
    record["earliest_mint"] = candidates[0]["mint"]
    record["earliest_mint_created_at"] = candidates[0][
        "earliest_pool_created_at"
    ]
    own = next(
        (c for c in candidates if c["mint"] == mint), None
    )
    record["queried_mint_found"] = own is not None
    if own is None:
        record["status"] = "complete" if complete else "incomplete"
        record["error"] = (
            "this mint was not among the same-name/same-symbol mints "
            "found in the searched set"
        )
        return record
    earlier = [
        c for c in candidates
        if c["earliest_pool_created_at"] < own["earliest_pool_created_at"]
    ]
    record["status"] = "complete" if complete else "incomplete"
    if not complete:
        # An incomplete search can never support an earliest /
        # earlier claim: the ordering fields stay unset and the
        # error says so. The candidates found so far are still
        # recorded — they are observed pools, not an ordering.
        record["is_earliest"] = None
        record["error"] = (
            f"the search hit the {max_pages}-page cap with a full last "
            "page; the candidate set is incomplete and no earlier-mint "
            "claim can be made from it"
        )
        return record
    if earlier:
        record["is_earliest"] = False
        record["earlier_mint"] = earlier[0]["mint"]
        record["earlier_mint_created_at"] = earlier[0][
            "earliest_pool_created_at"
        ]
    else:
        tied = [
            c for c in candidates
            if c["earliest_pool_created_at"]
            == own["earliest_pool_created_at"] and c["mint"] != mint
        ]
        record["is_earliest"] = not tied
        if tied:
            record["error"] = (
                "another same-name/same-symbol mint shares this mint's "
                "earliest creation time; earliest is not established"
            )
    return record
