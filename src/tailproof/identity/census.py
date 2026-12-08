"""Full holder census via Helius DAS ``getTokenAccounts``.

The census is every token account for a mint, grouped by owner:
the holder count is the DISTINCT-OWNER count of owners with a
non-zero balance — never the raw account count (10,081 for JOB)
and never the all-owners count (10,070). Zero-balance accounts
(7,257 for JOB) are excluded from the holder count. Probe-verified
8 Dec 2026 (``~/workspace/tailproof-four-tracks/what-next-2026-12-08/
PROBE_REPORT.md``, probe #2): 11 pages at limit 1000 in 9.2 s;
non-zero balances sum to exactly the current supply
(974,087,433,448,798 raw); top-20 share 14.67% vs Route 1's
14.66%; holder count 2,819 vs CoinGecko 2,820 vs Birdeye 2,825.

Mechanism rules (from the probe — all enforced here):

- DAS takes JSON-RPC NAMED parameters (``params`` is a single
  object); see ``tailproof.providers.helius.das``.
- NEVER trust the ``total`` field: it reports the limit (1000),
  not the true total. Walk pages until a page returns fewer than
  ``limit`` accounts (the short-page stop rule).
- ALSO stop when a page returns 0 accounts (the Helius V2 lesson
  — a pagination key alone never terminates on a huge program).
- SUPPLY CROSS-CHECK: when supply is known, the sum of non-zero
  balances must equal supply. A mismatch means the census is NOT
  complete — the holder count stays UNKNOWN with the reason,
  never a partial count presented as complete.

The walk is bounded per run (:data:`CENSUS_WALK_PAGE_BUDGET`, 50
pages — the probe's safety cap; JOB needs 11 and completes in
one run) and resumes across checks from a checkpoint file in the
``checkpoints/`` dir (the market-checkpoint convention: the file
is mutable working state, NOT write-once evidence, and it is
ephemeral container storage on the API service — wiped on every
deploy). Durability for a COMPLETED census comes from the
investigation record itself: the completed census record is
stored in the report data (``data["holder_census"]``, normalized
by ``tailproof.report``) and therefore persists in Postgres with
the investigation; the backend passes the latest completed
record for the mint back in as ``prior_census_record``. Only
in-flight partial progress is lost on a deploy.

REUSE RULE (coordinator decision, 8 Dec 2026): a completed
census record observed within 24 hours is reused with zero DAS
calls; a record older than 24 hours, absent, or invalid is
re-fetched. The stored record is the NORMALIZED report form
(``distribution`` / ``supply_raw``); the reuse path accepts
both it and the raw walk form (``top_owners`` / ``supply``),
and a complete record naming holders that carries neither list
is never reused — it is re-walked instead of rendering a
0.00% distribution (DEFECT-1, 8 Dec 2026). A census is a
SNAPSHOT — it is never presented as current without its
observation time, and it is NOT the historical snapshot at t
that Signal C needs. It does not solve
the bundler problem: the census is the raw distribution;
entity-level concentration remains unknown. Known vaults are
labelled at report time from the known-vault addresses the
report already holds (``tailproof.report._normalize_holder_census``)
— never silently removed.

Cost (Helius free tier, 1,000,000 credits/month, 1 credit per
``getTokenAccounts`` call): JOB costs 11 credits per fresh
census, ~0.001% of the monthly free tier; a reused record costs
zero. Latency is ~1 page/second at the 0.2 s pace
(probe-measured), so a fresh JOB census adds ~10 s to that
investigation.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

__all__ = [
    "CENSUS_PAGE_LIMIT",
    "CENSUS_REUSE_MAX_AGE_HOURS",
    "CENSUS_WALK_PAGE_BUDGET",
    "PACE_S",
    "TOP_OWNERS_STORED",
    "resolve_holder_census",
    "validate_completed_census_record",
]

# DAS maximum page size (the probe walked at limit 1000).
CENSUS_PAGE_LIMIT = 1000
# Pages walked per investigation run. The probe's safety cap (50
# pages); JOB needs 11 and completes in one run. A mint needing
# more resumes from its checkpoint in a later investigation.
CENSUS_WALK_PAGE_BUDGET = 50
# Pacing between paged calls: 0.2 s keeps the walk at ~5 req/s,
# under Helius's 10 req/s free-tier limit (probe-measured).
PACE_S = 0.2
# Reuse window (coordinator decision, 8 Dec 2026): a completed
# census observed within 24 hours is reused; older is re-fetched.
CENSUS_REUSE_MAX_AGE_HOURS = 24
# Top owners stored in the record (bounded): the report renders
# the full distribution (top-10/25/50/100 shares + long tail)
# from these, so the record need not carry all ~2,800 owners.
TOP_OWNERS_STORED = 100

# Statuses a census record can carry. Only "complete" names a
# holder count; every other status renders as UNKNOWN with its
# reason.
STATUSES = (
    "complete",
    "incomplete",
    "failed",
    "not_attempted",
)


def _now_iso() -> str:
    """Current UTC time, seconds precision, Z-suffixed."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value) -> datetime | None:
    """An ISO timestamp as an aware datetime, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00")
        )
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _is_fresh(record: dict, *, now: datetime | None = None) -> bool:
    """True when ``record`` was observed within the reuse window.

    The reuse rule: a completed census observed within 24 hours
    is reused; older, or with an unparseable observation time,
    is re-fetched. The boundary is inclusive: observed exactly
    24 hours ago is still fresh.
    """
    observed = _parse_iso(record.get("observed_at_utc"))
    if observed is None:
        return False
    now = now or datetime.now(timezone.utc)
    return now - observed <= timedelta(hours=CENSUS_REUSE_MAX_AGE_HOURS)


def _checkpoint_path(checkpoint_dir: str | Path, mint: str) -> Path:
    """Checkpoint file for one mint's census walk."""
    return Path(checkpoint_dir) / f"census-walk-{mint}.json"


def _load_census_checkpoint(path: Path, mint: str) -> dict | None:
    """Load a census-walk checkpoint, or None when unusable.

    A missing, corrupt, or mint-mismatched file is the same as
    no checkpoint: the walk starts from scratch. Never raises.
    """
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("mint") != mint:
        return None
    if data.get("status") not in STATUSES:
        return None
    return data


def _owner_totals_list(owner_totals: dict) -> list[dict]:
    """All owner totals as a JSON-able list (for the checkpoint).

    The checkpoint must carry EVERY owner, not just the top
    100: a resumed walk continues from the next page, and
    owners from already-walked pages would otherwise be lost
    permanently — the holder count and the supply cross-check
    would then be wrong on every resumed run. The record
    itself carries only the bounded top 100 (``top_owners``);
    the checkpoint carries the full set.
    """
    return [
        {
            "owner": owner,
            "amount_raw": data["amount"],
            "account_addresses": sorted(data["accounts"]),
        }
        for owner, data in owner_totals.items()
    ]


def _owner_totals_from_list(entries) -> dict[str, dict]:
    """Owner totals rebuilt from a checkpoint list, or {}."""
    totals: dict[str, dict] = {}
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        owner = entry.get("owner")
        amount = entry.get("amount_raw")
        if not isinstance(owner, str) or not isinstance(amount, int):
            continue
        totals[owner] = {
            "amount": amount,
            "accounts": set(entry.get("account_addresses") or []),
        }
    return totals


def _save_census_checkpoint(
    path: Path | None, record: dict, owner_totals: dict
) -> None:
    """Save a census-walk checkpoint with the full owner totals.

    No-op when there is no checkpoint path. Best-effort (see
    :func:`_save_census_checkpoint_file`).
    """
    if path is None:
        return
    _save_census_checkpoint_file(path, {
        **record,
        "owner_totals": _owner_totals_list(owner_totals),
    })


def _save_census_checkpoint_file(path: Path, record: dict) -> None:
    """Atomically write a census-walk checkpoint (temp + replace).

    Best-effort: a write failure is logged, never raised — the
    checkpoint only accelerates a later run; the census itself
    stands on the walk that just ran.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2))
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 - checkpoint is best-effort
        logger.warning(json.dumps({
            "event": "census_checkpoint_save_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))


def _carries_distribution(record: dict) -> bool:
    """True when a completed record carries its top-owner list.

    A complete record naming holders must carry either the raw
    walk form's ``top_owners`` list or the normalized report
    form's ``distribution`` list (the two names for the same
    top-100 owner list). A record with holders and neither list
    is a distribution-less copy: reusing it as-is would render
    the distribution as 0.00% shares (DEFECT-1, 8 Dec 2026 —
    the Postgres round-trip stores the NORMALIZED record, whose
    list is ``distribution``, and the old reuse path read only
    ``top_owners``). Such a record is never reusable; the walk
    runs instead (or, in the backend lookup, an older
    distribution-carrying record is returned). A record with
    zero holders has nothing to distribute, so an empty list
    is not a loss there.
    """
    if not isinstance(record, dict):
        return False
    holder_count = record.get("holder_count")
    if (
        not isinstance(holder_count, int)
        or isinstance(holder_count, bool)
        or holder_count <= 0
    ):
        return True
    for key in ("top_owners", "distribution"):
        entries = record.get(key)
        if isinstance(entries, list) and entries:
            return True
    return False


def validate_completed_census_record(record, mint: str) -> bool:
    """True when ``record`` is a completed census record for ``mint``.

    A completed record names the mint, carries status
    "complete", a holder count (a non-negative integer — the
    distinct-owner non-zero count), and an observation time.
    It must also carry its top-owner list — ``top_owners`` on
    a raw walk record, ``distribution`` on a normalized stored
    record — whenever it names holders (see
    :func:`_carries_distribution`): a distribution-less copy
    is not reusable, never trusted. Anything else — wrong
    mint, wrong status, missing fields — is not reusable and
    must be ignored, never trusted. This validates both the raw
    walk record and the normalized report form
    (``report["holder_census"]``). Freshness (the 24-hour reuse
    rule) is NOT checked here — it is the reuse decision in
    :func:`resolve_holder_census` and the backend lookup.
    """
    if not isinstance(record, dict):
        return False
    if record.get("mint") != mint:
        return False
    if record.get("status") != "complete":
        return False
    holder_count = record.get("holder_count")
    if (
        not isinstance(holder_count, int)
        or isinstance(holder_count, bool)
        or holder_count < 0
    ):
        return False
    observed_at = record.get("observed_at_utc")
    if not (isinstance(observed_at, str) and bool(observed_at)):
        return False
    return _carries_distribution(record)


def _blank_record(mint: str, *, status: str) -> dict:
    """A census record with every field present, nothing claimed."""
    return {
        "status": status,
        "mint": mint,
        "holder_count": None,
        "account_count": 0,
        "zero_balance_account_count": 0,
        "distinct_owners_all": 0,
        "non_zero_supply_sum_raw": 0,
        "supply": None,
        "supply_match": None,
        "supply_known": False,
        "top_owners": [],
        "pages_walked": 0,
        "pages_walked_this_run": 0,
        "walk_attempts": 0,
        "walk_complete": False,
        "last_indexed_slot": None,
        "observed_at_utc": _now_iso(),
        "retrieved_from": None,
        "error": None,
    }


def _top_owners(owner_totals: dict) -> list[dict]:
    """The largest owners by non-zero balance, bounded to the top 100.

    Each entry carries the owner, its summed raw balance across
    its accounts for this mint, and the token-account addresses
    it holds them in (so the report can label known vaults at
    render time from the known-vault addresses it already
    holds). Zero-balance owners are excluded: they hold nothing.
    """
    ranked = sorted(
        (
            (owner, data)
            for owner, data in owner_totals.items()
            if data["amount"] > 0
        ),
        key=lambda item: item[1]["amount"],
        reverse=True,
    )
    return [
        {
            "owner": owner,
            "amount_raw": data["amount"],
            "account_addresses": sorted(data["accounts"]),
        }
        for owner, data in ranked[:TOP_OWNERS_STORED]
    ]


def resolve_holder_census(
    das,
    mint: str,
    *,
    checkpoint_dir: str | Path | None = None,
    prior_census_record: dict | None = None,
    max_pages: int = CENSUS_WALK_PAGE_BUDGET,
    pace_s: float = PACE_S,
    supply: int | None = None,
    limit: int = CENSUS_PAGE_LIMIT,
) -> dict:
    """Resolve a mint's full holder census via Helius DAS.

    Never raises for DAS failures: a lookup failure, an
    incomplete walk, or a failed supply cross-check is returned
    as a record with the status and reason stated, so the
    report renders UNKNOWN instead of crashing. Raises
    ValueError only for a bad mint argument (a usage error).

    ``prior_census_record`` is a completed record from a stored
    investigation (the durable path — Postgres); when valid AND
    observed within 24 hours it is reused with zero DAS calls.
    An older, absent, or invalid prior record is re-fetched.
    The stored record is the NORMALIZED report form, whose
    top-owner list is named ``distribution`` (and whose supply
    is ``supply_raw``); the raw walk form names them
    ``top_owners`` / ``supply``. Both forms are accepted on
    reuse, and a complete record naming holders that carries
    neither list is never reused — it is re-walked instead of
    rendering a 0.00% distribution (see
    :func:`_carries_distribution`).
    Otherwise the walk pages ``getTokenAccounts`` (limit 1000)
    under ``max_pages`` per run, resuming from the checkpoint
    file when one exists, and stops at the first short page
    (fewer than 1,000 accounts) or an empty page — the
    ``total`` field is NEVER trusted (it reports the limit,
    not the true total). Accounts are grouped by owner; the
    holder count is the distinct-owner NON-ZERO count, with
    zero-balance accounts excluded.

    ``supply`` is the mint's total supply in raw units when
    known (from the on-chain mint read): the sum of non-zero
    balances must equal it. A mismatch means the census is NOT
    complete — the record carries status "incomplete" with the
    reason and no holder count. A mismatched walk is re-walked
    ONCE from page 1 within the same run (a live transfer can
    cross a page boundary mid-walk, so the first walk's sum is
    a torn snapshot); the gate stays exact equality, and a
    second mismatch is incomplete. When supply is unknown the
    cross-check cannot run (``supply_match`` is None) and a
    completed walk still completes.

    ``limit`` is the DAS page size (1000, the DAS maximum, by
    default). A page is short when it returns fewer than
    ``limit`` accounts.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    if not isinstance(limit, int) or isinstance(limit, bool) \
            or limit < 1 or limit > CENSUS_PAGE_LIMIT:
        raise ValueError(
            f"DAS limit must be between 1 and {CENSUS_PAGE_LIMIT}"
        )
    get_token_accounts = getattr(das, "get_token_accounts", None)
    if (
        prior_census_record is not None
        and validate_completed_census_record(prior_census_record, mint)
        and _is_fresh(prior_census_record)
    ):
        record = dict(prior_census_record)
        record["retrieved_from"] = "prior_investigation_record"
        record["pages_walked_this_run"] = 0
        return record
    if not callable(get_token_accounts):
        record = _blank_record(mint, status="not_attempted")
        record["error"] = (
            "no holder census ran in this check: the DAS client "
            "has no getTokenAccounts method"
        )
        return record
    if prior_census_record is not None:
        logger.warning(json.dumps({
            "event": "census_prior_record_invalid_or_stale",
            "mint": mint,
        }))
    checkpoint_path = (
        _checkpoint_path(checkpoint_dir, mint)
        if checkpoint_dir is not None else None
    )
    checkpoint = (
        _load_census_checkpoint(checkpoint_path, mint)
        if checkpoint_path is not None else None
    )
    if checkpoint is not None and checkpoint.get("status") == "complete" \
            and validate_completed_census_record(checkpoint, mint) \
            and _is_fresh(checkpoint):
        record = dict(checkpoint)
        record["retrieved_from"] = "checkpoint"
        record["pages_walked_this_run"] = 0
        return record
    # Resume state: page numbers are the pagination mechanism
    # (DAS returns no usable cursor), so the next page is
    # pages_walked + 1. Owner totals resume from the checkpoint.
    pages_walked = 0
    account_count = 0
    zero_balance_account_count = 0
    owner_totals: dict[str, dict] = {}
    last_indexed_slot = None
    # Resume ONLY an unfinished walk: status "incomplete" AND
    # walk_complete false (e.g. the per-run page budget was
    # exhausted). A record whose walk FINISHED but whose supply
    # cross-check failed is also "incomplete" — but its owner
    # totals are a stale snapshot of a finished walk, not an
    # unfinished one, and resuming them would certify stale
    # totals as a fresh census (DEFECT-1, 8 Dec 2026: the
    # resumed totals passed the sum cross-check while a holder
    # had emptied, so a stale holder count was stamped with a
    # fresh observation time). Such a record is discarded and
    # the walk restarts from page 1.
    if (
        checkpoint is not None
        and checkpoint.get("status") == "incomplete"
        and not checkpoint.get("walk_complete")
    ):
        pages_walked = int(checkpoint.get("pages_walked") or 0)
        account_count = int(checkpoint.get("account_count") or 0)
        zero_balance_account_count = int(
            checkpoint.get("zero_balance_account_count") or 0
        )
        last_indexed_slot = checkpoint.get("last_indexed_slot")
        # Full owner totals when the checkpoint carries them;
        # the bounded top-100 list is the fallback for a
        # checkpoint written without them (best-effort: owners
        # outside the top 100 re-enter through later pages, and
        # the supply cross-check is what proves the final census
        # complete, so a resumed record is never trusted on the
        # checkpoint alone).
        if checkpoint.get("owner_totals"):
            owner_totals = _owner_totals_from_list(
                checkpoint.get("owner_totals")
            )
        else:
            owner_totals = _owner_totals_from_list(
                checkpoint.get("top_owners")
            )
    record = _blank_record(mint, status="incomplete")
    record["retrieved_from"] = "live_walk"
    # Attempts: the first walk, plus ONE retry when — and only
    # when — the supply cross-check fails. A live transfer can
    # cross a page boundary mid-walk, so the first walk's sum
    # is a torn snapshot, not a wrong census; the retry gives
    # the walk a second chance at a clean snapshot. The gate
    # itself stays exact equality: a retry that also mismatches
    # is incomplete, honestly. The retry re-walks from page 1
    # (fresh) and never resumes from the mismatched walk's
    # totals. Each attempt is bounded by max_pages, so one run
    # walks at most 2 * max_pages pages.
    walk_attempts = 0
    pages_this_run_total = 0
    while True:
        walk_attempts += 1
        if walk_attempts > 1:
            # Retry: discard the mismatched walk entirely.
            pages_walked = 0
            account_count = 0
            zero_balance_account_count = 0
            owner_totals = {}
            last_indexed_slot = None
        record["pages_walked"] = pages_walked
        record["account_count"] = account_count
        record["zero_balance_account_count"] = (
            zero_balance_account_count
        )
        record["last_indexed_slot"] = last_indexed_slot
        walk_complete = False
        pages_this_run = 0
        try:
            while pages_this_run < max_pages:
                if pace_s > 0 and pages_this_run > 0:
                    time.sleep(pace_s)
                page_number = pages_walked + 1
                result = get_token_accounts(
                    mint, page=page_number, limit=limit,
                )
                if not isinstance(result, dict):
                    raise ValueError(
                        "getTokenAccounts returned a non-object result"
                    )
                page_accounts = result.get("token_accounts")
                if page_accounts is None:
                    page_accounts = []
                if not isinstance(page_accounts, list):
                    raise ValueError(
                        "getTokenAccounts returned a non-list "
                        "token_accounts"
                    )
                pages_this_run += 1
                pages_walked += 1
                if last_indexed_slot is None:
                    slot = result.get("last_indexed_slot")
                    last_indexed_slot = (
                        slot if isinstance(slot, int) else None
                    )
                for entry in page_accounts:
                    if not isinstance(entry, dict):
                        continue
                    amount = entry.get("amount")
                    owner = entry.get("owner")
                    address = entry.get("address")
                    if not isinstance(amount, int) or isinstance(amount, bool):
                        try:
                            amount = int(amount)
                        except (TypeError, ValueError):
                            continue
                    account_count += 1
                    if amount == 0:
                        zero_balance_account_count += 1
                    if not isinstance(owner, str) or not owner:
                        continue
                    bucket = owner_totals.setdefault(
                        owner, {"amount": 0, "accounts": set()}
                    )
                    bucket["amount"] += amount
                    if isinstance(address, str) and address:
                        bucket["accounts"].add(address)
                if not page_accounts:
                    # Empty page: no more accounts — the Helius V2
                    # lesson. A pagination key alone never
                    # terminates; an empty page does.
                    walk_complete = True
                    break
                if len(page_accounts) < limit:
                    # Short page: the true end of the account set.
                    # The `total` field is never consulted: it
                    # reports the limit (1000), not the true total.
                    walk_complete = True
                    break
            else:
                # Budget exhausted without reaching a short page:
                # incomplete; resume in a later investigation.
                record["status"] = "incomplete"
                record["error"] = (
                    f"holder-census walk incomplete: {pages_walked} "
                    f"page(s) walked at the {max_pages}-page per-run "
                    "budget; the account set has not been fully walked"
                )
        except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
            record["status"] = "failed"
            record["error"] = (
                "holder-census walk failed: "
                f"{str(exc) or exc.__class__.__name__}"
            )
        pages_this_run_total += pages_this_run
        # The record always carries the walk so far. A later run
        # resumes it ONLY when the walk is unfinished (status
        # "incomplete" with walk_complete false — e.g. the page
        # budget was exhausted). A finished walk — complete, or
        # incomplete because the supply cross-check failed — is
        # never resumed: the next run re-walks from page 1, and
        # a failed walk restarts from scratch. Resuming a
        # finished walk would certify stale totals as a fresh
        # census.
        record["pages_walked"] = pages_walked
        record["pages_walked_this_run"] = pages_this_run_total
        record["account_count"] = account_count
        record["zero_balance_account_count"] = zero_balance_account_count
        record["distinct_owners_all"] = len(owner_totals)
        record["top_owners"] = _top_owners(owner_totals)
        record["last_indexed_slot"] = last_indexed_slot
        record["walk_complete"] = walk_complete
        record["walk_attempts"] = walk_attempts
        _save_census_checkpoint(checkpoint_path, record, owner_totals)
        if record["status"] == "failed":
            return record
        if not walk_complete:
            # Incomplete (budget exhausted): the record above already
            # carries the reason; holder_count stays None.
            return record
        # Walk complete: the supply cross-check decides whether this
        # is a complete census. The holder count is the distinct-owner
        # NON-ZERO count — never the raw account count.
        non_zero_sum = sum(
            data["amount"] for data in owner_totals.values()
        )
        holder_count = sum(
            1 for data in owner_totals.values() if data["amount"] > 0
        )
        record["non_zero_supply_sum_raw"] = non_zero_sum
        supply_known = (
            isinstance(supply, int)
            and not isinstance(supply, bool)
            and supply > 0
        )
        record["supply_known"] = supply_known
        record["supply"] = supply if supply_known else None
        if supply_known:
            record["supply_match"] = non_zero_sum == supply
        else:
            record["supply_match"] = None
        if supply_known and non_zero_sum != supply:
            if walk_attempts == 1:
                # First walk mismatched: retry once from page 1
                # (see the attempts comment above). The gate
                # stays exact equality — only the walk is
                # repeated, never the threshold relaxed.
                logger.warning(json.dumps({
                    "event": "census_supply_mismatch_retry",
                    "mint": mint,
                    "non_zero_supply_sum_raw": non_zero_sum,
                    "supply": supply,
                }))
                continue
            record["status"] = "incomplete"
            record["error"] = (
                "holder census is not complete: the supply cross-check "
                f"failed — non-zero balances sum to "
                f"{non_zero_sum:,} raw units but total supply is "
                f"{supply:,} raw units (after {walk_attempts} walks)"
            )
            _save_census_checkpoint(checkpoint_path, record, owner_totals)
            return record
        record["status"] = "complete"
        record["holder_count"] = holder_count
        record["observed_at_utc"] = _now_iso()
        _save_census_checkpoint(checkpoint_path, record, owner_totals)
        return record
