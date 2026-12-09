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
    "MATCH_REASONS",
    "JUPITER_SEARCH_DEFAULT_CAP",
    "extract_candidates",
    "resolve_originality",
    "validate_completed_originality_record",
    "validate_originality_record",
    "match_reasons",
    "build_candidate_discovery",
    "discover_candidates",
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


# -- Candidate discovery (D-19A) -------------------------------------------
#
# The same-symbol ordering above answers one question ("where does
# this mint fall by earliest pool creation among exact matches?").
# Candidate discovery answers the wider one: which other mints
# share relevant identity characteristics with the submitted mint
# — same/similar name or symbol, same/similar metadata, same image
# or metadata URI, same website/social links, related creator or
# launch addresses — and what is known about each of them.
#
# The search returns CANDIDATES, never verdicts: a candidate is a
# mint that shares identity characteristics, not a copycat. An
# earlier pool creation date is pool chronology, never an
# originality verdict (PLAN.md §1, §4). ``mint_created_at`` stays
# None on every candidate until D-19C(i) attests mint creation
# transactions; ``pool_created_at`` and mint creation are separate
# fields, never conflated.
#
# Sources (each recorded with its own coverage boundary):
# - CoinGecko ``search_pools`` (exact name+symbol, paged, the
#   ordering source — reused from the ordering above);
# - Jupiter Token API v2 ``/search`` (keyless; name/symbol search
#   returns the 20 closest matches by default — a capped source,
#   recorded as such — plus exact batch mint lookup);
# - Helius DAS ``getAssetBatch`` (Metaplex metadata: description,
#   json_uri, image, links, creators, authorities, mutable — one
#   call for up to 1,000 mints, 10 credits).
#
# ``complete`` is True only when every source ran cleanly:
# CoinGecko complete, Jupiter name search uncapped, DAS enriched
# without error. Any cap, truncation, or provider failure makes
# the record incomplete with the boundary stated — an incomplete
# search never becomes "no competing token found" (A3).

MATCH_REASONS = (
    "exact_name_symbol",
    "same_name_diff_symbol",
    "same_symbol_diff_name",
    "similar_name",
    "similar_symbol",
    "same_description",
    "same_metadata_uri",
    "same_image",
    "same_website",
    "same_twitter",
    "same_telegram",
    "shared_dev",
    "shared_creator",
)

# Jupiter name/symbol search returns the 20 closest matches by
# default (docs; verified live 9 Dec 2026): a result set of
# exactly this size may be truncated.
JUPITER_SEARCH_DEFAULT_CAP = 20


def _normalize_identity_text(value) -> str:
    """Lowercased alphanumeric-only form, for similarity rules."""
    if not isinstance(value, str):
        return ""
    return "".join(ch for ch in value.lower() if ch.isalnum())


def _levenshtein(a: str, b: str, *, limit: int) -> int:
    """Edit distance, capped: returns limit + 1 when over limit.

    Small bounded implementation (names/symbols are short); the
    cap keeps it linear in the shorter string for distant pairs.
    """
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = i
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost))
            best = min(best, cur[j])
        if best > limit:
            return limit + 1
        prev = cur
    return prev[len(b)]


def _similar_name_reason(name_a, name_b) -> str | None:
    """``similar_name`` when two names are close by the coded rule.

    The rule is defined here, not a judgement: normalized
    (lowercase, alphanumeric-only) forms are similar when they
    are equal up to case ("DogWifJob" vs "dogwifjob"), within
    edit distance 2 (both normalized lengths >= 5), or one
    contains the other with the shorter normalized form >= 4
    characters. "DogWifJob" vs "DogWifJobs" (distance 1) matches;
    "DogWifJob" vs "Jobcoin" does not.
    """
    norm_a = _normalize_identity_text(name_a)
    norm_b = _normalize_identity_text(name_b)
    if not norm_a or not norm_b:
        return None
    if norm_a == norm_b:
        # Equal up to case/punctuation: similar, not exact (the
        # exact match is case-sensitive by design).
        return "similar_name" if name_a != name_b else None
    if len(norm_a) >= 5 and len(norm_b) >= 5:
        if _levenshtein(norm_a, norm_b, limit=2) <= 2:
            return "similar_name"
    short, long_ = (
        (norm_a, norm_b) if len(norm_a) <= len(norm_b)
        else (norm_b, norm_a)
    )
    if len(short) >= 4 and short in long_:
        return "similar_name"
    return None


def _similar_symbol_reason(symbol_a, symbol_b) -> str | None:
    """``similar_symbol`` when two symbols are close by the coded rule.

    Normalized forms are similar when they are equal up to case
    ("JOB" vs "job" — the exact match is case-sensitive, so this
    is a distinct reason) or within edit distance 1 (both
    normalized lengths >= 3). "JOB" vs "JOBS" matches; "JOB" vs
    "JUP" does not.
    """
    norm_a = _normalize_identity_text(symbol_a)
    norm_b = _normalize_identity_text(symbol_b)
    if not norm_a or not norm_b:
        return None
    if norm_a == norm_b:
        # Equal up to case: similar, not exact (the exact match
        # is case-sensitive by design).
        return "similar_symbol" if symbol_a != symbol_b else None
    if len(norm_a) >= 3 and len(norm_b) >= 3:
        if _levenshtein(norm_a, norm_b, limit=1) <= 1:
            return "similar_symbol"
    return None


def match_reasons(submitted: dict, candidate: dict) -> list[str]:
    """Match reasons between the submitted mint and one candidate.

    ``submitted`` / ``candidate`` are metadata summaries with
    ``name``, ``symbol``, ``description``, ``json_uri``,
    ``image_uri``, ``website``, ``twitter``, ``telegram``, ``dev``
    and ``creators`` (a list of creator addresses). Every reason
    is a deterministic code (see ``MATCH_REASONS``); distinct
    mints are never merged — each candidate carries its own list.
    Reasons are returned in ``MATCH_REASONS`` order, each at most
    once. A candidate with no reason is not a candidate at all
    and is never produced by the discovery builder.
    """
    reasons: list[str] = []
    sub_name = submitted.get("name")
    sub_symbol = submitted.get("symbol")
    cand_name = candidate.get("name")
    cand_symbol = candidate.get("symbol")
    exact_name = (
        isinstance(sub_name, str) and sub_name
        and sub_name == cand_name
    )
    exact_symbol = (
        isinstance(sub_symbol, str) and sub_symbol
        and sub_symbol == cand_symbol
    )
    if exact_name and exact_symbol:
        reasons.append("exact_name_symbol")
    elif exact_name:
        reasons.append("same_name_diff_symbol")
    elif exact_symbol:
        reasons.append("same_symbol_diff_name")
    similar_name = _similar_name_reason(sub_name, cand_name)
    if similar_name and "exact_name_symbol" not in reasons \
            and "same_name_diff_symbol" not in reasons:
        reasons.append(similar_name)
    similar_symbol = _similar_symbol_reason(sub_symbol, cand_symbol)
    if similar_symbol and "exact_name_symbol" not in reasons \
            and "same_symbol_diff_name" not in reasons:
        reasons.append(similar_symbol)
    for field, reason in (
        ("description", "same_description"),
        ("json_uri", "same_metadata_uri"),
        ("image_uri", "same_image"),
        ("website", "same_website"),
        ("twitter", "same_twitter"),
        ("telegram", "same_telegram"),
    ):
        sub_value = submitted.get(field)
        cand_value = candidate.get(field)
        if (
            isinstance(sub_value, str) and sub_value
            and sub_value == cand_value
        ):
            reasons.append(reason)
    sub_dev = submitted.get("dev")
    cand_dev = candidate.get("dev")
    if (
        isinstance(sub_dev, str) and sub_dev
        and sub_dev == cand_dev
    ):
        reasons.append("shared_dev")
    sub_creators = {
        c for c in (submitted.get("creators") or [])
        if isinstance(c, str) and c
    }
    cand_creators = {
        c for c in (candidate.get("creators") or [])
        if isinstance(c, str) and c
    }
    if sub_creators and cand_creators and sub_creators & cand_creators:
        reasons.append("shared_creator")
    order = {reason: i for i, reason in enumerate(MATCH_REASONS)}
    return sorted(set(reasons), key=lambda r: order[r])


def _verification_status(is_verified) -> str | None:
    """Jupiter ``isVerified`` as a record status, or None.

    True -> "verified"; False -> "unverified"; absent (None) ->
    None — Jupiter did not state a verification level, which is
    not the same as "unverified". No "banned" mapping exists:
    no banned token object has been observed in a probe, so no
    field is invented for it.
    """
    if is_verified is True:
        return "verified"
    if is_verified is False:
        return "unverified"
    return None


def build_candidate_discovery(
    *,
    mint: str,
    name: str | None,
    symbol: str | None,
    submitted_metadata: dict | None = None,
    coingecko_candidates: list[dict] | None = None,
    coingecko_status: dict | None = None,
    jupiter_tokens: list[dict] | None = None,
    jupiter_status: dict | None = None,
    das_assets: dict | None = None,
    das_status: dict | None = None,
) -> dict:
    """Build a CandidateDiscovery record from source payloads.

    Pure function over already-fetched data (no network): the
    live runner is :func:`discover_candidates`. ``coingecko_
    candidates`` are the exact-match entries from
    :func:`extract_candidates` (each with ``mint`` /
    ``earliest_pool_created_at`` / ``earliest_pool``).
    ``jupiter_tokens`` are parsed Jupiter token dicts (the
    ``to_dict`` shape). ``das_assets`` maps mint -> parsed DAS
    asset dict (the ``to_dict`` shape). ``submitted_metadata``
    carries the submitted mint's own metadata summary for
    matching (description / json_uri / image_uri / website /
    twitter / telegram / dev / creators); when absent, only
    name/symbol reasons can fire.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    submitted = dict(submitted_metadata or {})
    submitted.setdefault("name", name)
    submitted.setdefault("symbol", symbol)
    cg_status = dict(coingecko_status or {})
    ju_status = dict(jupiter_status or {})
    das_status = dict(das_status or {})
    cg_complete = cg_status.get("complete") is True
    ju_ok = ju_status.get("status") == "ok"
    ju_capped = ju_status.get("may_be_capped") is True
    das_ok = das_status.get("status") == "ok"
    das_attempted = das_status.get("status") in ("ok", "failed")
    complete = bool(cg_complete and ju_ok and not ju_capped and das_ok)
    # Merge by mint: CoinGecko candidates carry pool chronology,
    # Jupiter tokens carry verification/links/dev, DAS assets carry
    # metadata. A mint seen by any source becomes one candidate;
    # distinct mints are never merged into one record.
    merged: dict[str, dict] = {}
    for entry in coingecko_candidates or []:
        if not isinstance(entry, dict):
            continue
        cand_mint = entry.get("mint")
        if not isinstance(cand_mint, str) or not cand_mint:
            continue
        merged.setdefault(cand_mint, {
            "mint": cand_mint,
            "name": name if cand_mint == mint else entry.get("name"),
            "symbol": symbol if cand_mint == mint else entry.get("symbol"),
            "pool_created_at": entry.get("earliest_pool_created_at"),
            "earliest_pool": entry.get("earliest_pool"),
            "jupiter_created_at": None,
            "verification_status": None,
            "metadata": {},
            "sources": ["coingecko"],
        })
    for token in jupiter_tokens or []:
        if not isinstance(token, dict):
            continue
        cand_mint = token.get("mint")
        if not isinstance(cand_mint, str) or not cand_mint:
            continue
        entry = merged.get(cand_mint)
        if entry is None:
            entry = {
                "mint": cand_mint,
                "name": token.get("name"),
                "symbol": token.get("symbol"),
                "pool_created_at": None,
                "earliest_pool": None,
                "jupiter_created_at": token.get("created_at"),
                "verification_status": _verification_status(
                    token.get("is_verified")
                ),
                "metadata": {},
                "sources": [],
            }
            merged[cand_mint] = entry
        else:
            entry["jupiter_created_at"] = token.get("created_at")
            entry["verification_status"] = _verification_status(
                token.get("is_verified")
            )
        if "jupiter" not in entry["sources"]:
            entry["sources"].append("jupiter")
        meta = entry["metadata"]
        for field in (
            "website", "twitter", "telegram", "dev", "launchpad",
        ):
            if token.get(field) is not None:
                meta[field] = token.get(field)
        if token.get("name") is not None:
            entry["name"] = token.get("name")
        if token.get("symbol") is not None:
            entry["symbol"] = token.get("symbol")
    for cand_mint, asset in (das_assets or {}).items():
        if not isinstance(asset, dict):
            continue
        entry = merged.get(cand_mint)
        if entry is None:
            # DAS only enriches mints the search already found;
            # an asset for an unknown mint is not a candidate on
            # its own (it was never discovered by a search).
            continue
        if "das" not in entry["sources"]:
            entry["sources"].append("das")
        meta = entry["metadata"]
        for field in (
            "description", "json_uri", "image_uri", "website",
        ):
            if asset.get(field) is not None:
                meta[field] = asset.get(field)
        if asset.get("creators"):
            meta["creators"] = [
                c.get("address") for c in asset["creators"]
                if isinstance(c, dict) and c.get("address")
            ]
        for field in ("mutable", "interface", "token_program"):
            if asset.get(field) is not None:
                meta[field] = asset.get(field)
        if asset.get("name") is not None and entry.get("name") is None:
            entry["name"] = asset.get("name")
        if asset.get("symbol") is not None and entry.get("symbol") is None:
            entry["symbol"] = asset.get("symbol")
    candidates: list[dict] = []
    for cand_mint, entry in merged.items():
        candidate_meta = {
            "name": entry.get("name"),
            "symbol": entry.get("symbol"),
            "description": entry["metadata"].get("description"),
            "json_uri": entry["metadata"].get("json_uri"),
            "image_uri": entry["metadata"].get("image_uri"),
            "website": entry["metadata"].get("website"),
            "twitter": entry["metadata"].get("twitter"),
            "telegram": entry["metadata"].get("telegram"),
            "dev": entry["metadata"].get("dev"),
            "creators": entry["metadata"].get("creators") or [],
        }
        reasons = match_reasons(submitted, candidate_meta)
        if cand_mint == mint and not reasons:
            # The submitted mint itself always matches itself
            # exactly; if the sources disagree about its own
            # name/symbol, that is a data conflict to record, not
            # a reason to drop it.
            reasons = ["exact_name_symbol"]
        if not reasons:
            continue
        metadata = dict(entry["metadata"])
        metadata.setdefault("creators", [])
        candidates.append({
            "mint": cand_mint,
            "name": entry.get("name"),
            "symbol": entry.get("symbol"),
            "match_reasons": reasons,
            "pool_created_at": entry.get("pool_created_at"),
            "earliest_pool": entry.get("earliest_pool"),
            # Mint creation chronology is NOT established here:
            # left null until D-19C(i) attests creation
            # transactions. Never inferred from pool_created_at
            # or from Jupiter's createdAt.
            "mint_created_at": None,
            "jupiter_created_at": entry.get("jupiter_created_at"),
            "verification_status": entry.get("verification_status"),
            "metadata": metadata,
            "sources": list(entry["sources"]),
        })
    # Earliest pool first; candidates with no pool time (Jupiter-
    # only) last, in discovery order. The order is a presentation
    # order, not a verdict.
    candidates.sort(key=lambda c: (
        c["pool_created_at"] is None,
        c["pool_created_at"] or "",
    ))
    boundaries: list[str] = []
    if not cg_complete:
        boundaries.append(
            "CoinGecko search incomplete: "
            f"{cg_status.get('pages_fetched', 0)} page(s) fetched; "
            f"{cg_status.get('error') or 'page cap hit'}"
        )
    if not ju_ok:
        boundaries.append(
            "Jupiter search did not run: "
            f"{ju_status.get('error') or 'no Jupiter client provided'}"
        )
    elif ju_capped:
        boundaries.append(
            "Jupiter name/symbol search returned "
            f"{ju_status.get('returned_count', 0)} results — the "
            "20-result default cap, so further matches may exist "
            "that Jupiter did not return"
        )
    if das_attempted and not das_ok:
        boundaries.append(
            "Helius DAS enrichment failed: "
            f"{das_status.get('error') or 'unknown error'}"
        )
    elif not das_attempted:
        boundaries.append(
            "Helius DAS enrichment did not run: no DAS client "
            "available in this check"
        )
    return {
        "status": "complete" if complete else "incomplete",
        "mint": mint,
        "name": name,
        "symbol": symbol,
        "observed_at_utc": _now_iso(),
        "complete": complete,
        "coverage_boundaries": boundaries,
        "sources": {
            "coingecko": {
                "status": cg_status.get("status"),
                "pages_fetched": cg_status.get("pages_fetched", 0),
                "complete": cg_complete,
                "candidate_count": len(coingecko_candidates or []),
                "error": cg_status.get("error"),
            },
            "jupiter": {
                "status": ju_status.get("status"),
                "query": ju_status.get("query"),
                "returned_count": ju_status.get("returned_count", 0),
                "may_be_capped": ju_capped,
                "skipped": ju_status.get("skipped", 0),
                "error": ju_status.get("error"),
            },
            "das": {
                "status": das_status.get("status"),
                "enriched_count": das_status.get("enriched_count", 0),
                "calls_made": das_status.get("calls_made", 0),
                "credits_estimated": das_status.get(
                    "credits_estimated", 0
                ),
                "error": das_status.get("error"),
            },
        },
        "candidate_count": len(candidates),
        "candidates": candidates,
        "error": None if complete else (
            "candidate discovery incomplete: "
            + "; ".join(boundaries)
            if boundaries else None
        ),
    }


def discover_candidates(
    coingecko,
    jupiter_tokens,
    das,
    *,
    mint: str,
    name: str | None,
    symbol: str | None,
    submitted_metadata: dict | None = None,
    max_pages: int = SEARCH_POOLS_DEFAULT_MAX_PAGES,
) -> dict | None:
    """Run candidate discovery across CoinGecko, Jupiter, and DAS.

    Returns the CandidateDiscovery record (see
    :func:`build_candidate_discovery`), or None when no discovery
    ran: no name/symbol to search by. Never raises for provider
    failures: a failed or capped source is recorded with its
    boundary, and the record states ``complete: False`` — an
    incomplete search never becomes "no competing token found".

    ``jupiter_tokens`` is a :class:`JupiterTokenClient` (or None:
    the Jupiter source is recorded not-attempted — the service
    layer never auto-builds a live client inside a check, so
    tests with stub clients make no network calls). ``das`` is a
    :class:`HeliusDasClient` (or None: DAS is recorded
    not-attempted). The submitted mint's own DAS asset is fetched
    as part of the batch when its mint is among the candidates.
    DAS cost is one ``getAssetBatch`` call (10 credits) for the
    whole candidate set, however many candidates there are.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    if not name or not symbol:
        return None
    cg_candidates: list[dict] | None = None
    cg_status: dict = {"status": "not_attempted", "complete": False}
    if coingecko is not None:
        try:
            ordering = resolve_originality(
                coingecko,
                mint=mint, name=name, symbol=symbol,
                max_pages=max_pages,
            )
        except Exception as exc:  # noqa: BLE001 - recorded, not raised
            ordering = None
            cg_status = {
                "status": "failed",
                "complete": False,
                "pages_fetched": 0,
                "error": (
                    "CoinGecko same-symbol search failed: "
                    f"{str(exc) or exc.__class__.__name__}"
                ),
            }
        if ordering is not None:
            cg_candidates = ordering.get("candidate_mints") or []
            cg_status = {
                "status": ordering.get("status"),
                "complete": bool(ordering.get("complete")),
                "pages_fetched": ordering.get("pages_fetched", 0),
                "error": ordering.get("error"),
            }
    else:
        cg_status = {
            "status": "not_attempted",
            "complete": False,
            "pages_fetched": 0,
            "error": "no CoinGecko client in this check",
        }
    ju_tokens: list[dict] = []
    ju_status: dict = {
        "status": "not_attempted",
        "query": symbol,
        "returned_count": 0,
        "may_be_capped": False,
        "skipped": 0,
        "error": "no Jupiter token client in this check",
    }
    if jupiter_tokens is not None:
        search = getattr(jupiter_tokens, "search", None)
        if not callable(search):
            ju_status = {
                "status": "failed",
                "query": symbol,
                "returned_count": 0,
                "may_be_capped": False,
                "skipped": 0,
                "error": (
                    "the Jupiter client has no search method"
                ),
            }
        else:
            try:
                result = search(symbol)
                tokens = getattr(result, "tokens", None)
                if tokens is None and isinstance(result, dict):
                    tokens = result.get("tokens")
                ju_tokens = [
                    t.to_dict() if hasattr(t, "to_dict") else t
                    for t in (tokens or [])
                    if isinstance(t, dict) or hasattr(t, "to_dict")
                ]
                returned = getattr(result, "returned_count", None)
                if returned is None and isinstance(result, dict):
                    returned = result.get("returned_count")
                may_be_capped = getattr(
                    result, "may_be_capped", None
                )
                if may_be_capped is None and isinstance(result, dict):
                    may_be_capped = result.get("may_be_capped")
                skipped = getattr(result, "skipped", 0)
                if isinstance(result, dict):
                    skipped = result.get("skipped", 0)
                ju_status = {
                    "status": "ok",
                    "query": symbol,
                    "returned_count": returned
                    if isinstance(returned, int) else len(ju_tokens),
                    "may_be_capped": bool(may_be_capped)
                    if may_be_capped is not None
                    else len(ju_tokens) >= JUPITER_SEARCH_DEFAULT_CAP,
                    "skipped": skipped if isinstance(skipped, int) else 0,
                    "error": None,
                }
            except Exception as exc:  # noqa: BLE001 - recorded
                ju_status = {
                    "status": "failed",
                    "query": symbol,
                    "returned_count": 0,
                    "may_be_capped": False,
                    "skipped": 0,
                    "error": (
                        "Jupiter token search failed: "
                        f"{str(exc) or exc.__class__.__name__}"
                    ),
                }
    # DAS enrichment: one getAssetBatch for the whole candidate
    # set (submitted mint included), 10 credits. A batch that
    # returns no assets for a mint is missing data for that mint,
    # never proof the mint has no metadata.
    das_assets: dict = {}
    das_status: dict = {
        "status": "not_attempted",
        "enriched_count": 0,
        "calls_made": 0,
        "credits_estimated": 0,
        "error": "no Helius DAS client in this check",
    }
    get_batch = getattr(das, "get_asset_batch", None) \
        if das is not None else None
    if callable(get_batch):
        candidate_mints = [c["mint"] for c in (cg_candidates or [])]
        for token in ju_tokens:
            if token.get("mint") not in candidate_mints:
                candidate_mints.append(token.get("mint"))
        if mint not in candidate_mints:
            candidate_mints.append(mint)
        calls_before = getattr(das, "calls_made", 0)
        try:
            from tailproof.providers.helius.das import parse_asset
            raw_assets = get_batch(candidate_mints)
            for raw in raw_assets or []:
                try:
                    asset = parse_asset(raw)
                except Exception:  # noqa: BLE001 - one bad asset
                    continue
                das_assets[asset.mint] = asset.to_dict()
            calls_made = getattr(das, "calls_made", calls_before + 1) \
                - calls_before
            das_status = {
                "status": "ok",
                "enriched_count": len(das_assets),
                "calls_made": calls_made,
                "credits_estimated": calls_made * 10,
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001 - recorded
            calls_made = getattr(das, "calls_made", calls_before) \
                - calls_before
            das_status = {
                "status": "failed",
                "enriched_count": len(das_assets),
                "calls_made": calls_made,
                "credits_estimated": calls_made * 10,
                "error": (
                    "Helius DAS enrichment failed: "
                    f"{str(exc) or exc.__class__.__name__}"
                ),
            }
    submitted_meta = dict(submitted_metadata or {})
    submitted_asset = das_assets.get(mint)
    if submitted_asset is not None:
        for field in (
            "description", "json_uri", "image_uri", "website",
        ):
            submitted_meta.setdefault(field, submitted_asset.get(field))
        if submitted_asset.get("creators"):
            submitted_meta.setdefault(
                "creators",
                [c.get("address") for c in submitted_asset["creators"]
                 if isinstance(c, dict) and c.get("address")],
            )
    submitted_token = next(
        (t for t in ju_tokens if t.get("mint") == mint), None
    )
    if submitted_token is not None:
        for field in ("website", "twitter", "telegram", "dev"):
            submitted_meta.setdefault(
                field, submitted_token.get(field)
            )
    return build_candidate_discovery(
        mint=mint,
        name=name,
        symbol=symbol,
        submitted_metadata=submitted_meta,
        coingecko_candidates=cg_candidates,
        coingecko_status=cg_status,
        jupiter_tokens=ju_tokens,
        jupiter_status=ju_status,
        das_assets=das_assets,
        das_status=das_status,
    )
