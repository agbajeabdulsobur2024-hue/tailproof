"""On-chain owner scan: enumerate a mint's in-scope pools from the census.

The mechanism (proven 8 Dec 2026, ``~/workspace/tailproof-four-tracks/
inactive-pools-discovery-2026-12-08/INVESTIGATION.md`` §5 and the full
10,070-owner probe ``~/workspace/tailproof-four-tracks/owner-scan-probe-
2026-12-08/PROBE_REPORT.md``): a pool's base/quote vault token accounts
are owned by the pool PDA, so pool PDAs appear as owners in the holder
census. Batched ``getMultipleAccounts`` (100 addresses per call) reads
the owner program of each census owner; accounts owned by the two D-19
programs (Raydium AMM V4, PumpSwap) are pool accounts; parse them and
verify ``base_mint == queried mint`` and ``quote_mint == SOL``.

Rules enforced here:

- PROGRAM-BEFORE-PARSE (hard): an account is parsed ONLY when its
  owner program is Raydium AMM V4 or PumpSwap. The parse functions
  (``tailproof.providers.solana_rpc.pools``) do not validate the owner
  program or a discriminator and mis-parse non-matching accounts with
  garbage mints (INVESTIGATION §5.3 — a Raydium CPMM account parsed
  as a "pumpswap" pool). The parsed ``base_mint`` check is defence in
  depth, never the defence.
- ONLY SCAN WHEN THE CENSUS IS COMPLETE: an incomplete census is not
  a complete owner set; a scan from it would falsely claim
  completeness. The scan returns "not_attempted" with the reason.
- OWNER LIST SOURCE (in order): (a) the census checkpoint file
  ``census-walk-{mint}.json`` in ``checkpoint_dir`` — its
  ``owner_totals`` when present AND its ``observed_at_utc`` equals
  the census record's ``observed_at_utc`` (same snapshot); (b) else
  a forced live census walk (which re-walks and saves a fresh
  checkpoint), then read the checkpoint per (a). The scan returns
  the fresh census record alongside the scan record so the service
  layer uses it in the report instead of the reused one — the scan
  was computed from the fresh snapshot, and using the reused census
  with a scan from a different snapshot would be inconsistent.
- BATCH BUDGET: 500 batches per run (50,000 owners). An owner count
  above it returns "incomplete" with the reason — never a partial
  scan presented as complete.
- BATCH FAILURE: a batch failure after the client's retries makes
  the scan "failed" with the reason — never skip owners silently,
  because skipped owners would break the completeness claim.
- CROSS-CHECK: ``in_provider_lists`` is membership in the provider
  addresses passed in by the service layer (the UNION of the
  CoinGecko pool list and the GeckoTerminal pool list when the
  cross-check ran). A pool in no provider list is "on-chain-only".
- VAULT BALANCES: read via the existing
  ``collect_pool_vault_balances`` (existing cap
  MAX_VAULT_BALANCE_POOLS=10 stands; read/skipped counts recorded).
- REUSE RULE (mirrors the census 24h rule): a prior scan record is
  reused with zero calls when valid AND observed within 24 hours AND
  its ``census_observed_at_utc`` equals the census record's
  ``observed_at_utc`` in this investigation. Otherwise the scan runs.

Coverage limit (stated in the record, never implied): the scan only
identifies pools owned by Raydium AMM V4 or PumpSwap. A pool on any
other program is not found, and a pool whose vaults were closed
leaves no trace in the census and is invisible to this scan.

Cost (Helius free tier, 1,000,000 credits/month, 1 credit per
``getMultipleAccounts`` call): JOB costs 101 credits per fresh scan
(10,070 owners); a reused record costs zero. Latency is ~1 batch
per second at the 0.2 s pace (probe-measured), so a fresh JOB scan
adds ~100 s to that investigation.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..providers.solana_rpc.pools import (
    MAX_VAULT_BALANCE_POOLS,
    PUMPSWAP_PROGRAM_ID,
    RAYDIUM_AMM_V4_PROGRAM_ID,
    SolanaPool,
    collect_pool_vault_balances,
    parse_pumpswap_pool,
    parse_raydium_amm_v4_pool,
)
from .census import (
    _checkpoint_path,
    _load_census_checkpoint,
    _owner_totals_from_list,
    resolve_holder_census,
)

logger = logging.getLogger(__name__)

__all__ = [
    "BATCH_SIZE",
    "OWNER_SCAN_BATCH_BUDGET",
    "OWNER_SCAN_COVERAGE",
    "OWNER_SCAN_REUSE_MAX_AGE_HOURS",
    "PACE_S",
    "WSOL_MINT",
    "resolve_owner_scan",
    "validate_completed_owner_scan_record",
]

# Wrapped SOL — the D-19 quote mint. A pool where the queried mint
# is the quote side is not this token's base-side pool.
WSOL_MINT = "So11111111111111111111111111111111111111112"

# Owners per getMultipleAccounts call (the probe scanned at 100).
BATCH_SIZE = 100
# Batches per run (50,000 owners). JOB needs 101 and completes in
# one run. A mint needing more returns "incomplete", never partial.
OWNER_SCAN_BATCH_BUDGET = 500
# Pacing between batches: 0.2 s keeps the scan at ~5 req/s, under
# Helius's 10 req/s free-tier limit (probe-measured, same as census).
PACE_S = 0.2
# Reuse window (mirrors the census 24h rule, 8 Dec 2026): a
# completed scan observed within 24 hours is reused; older is
# re-run.
OWNER_SCAN_REUSE_MAX_AGE_HOURS = 24

# Statuses a scan record can carry. Only "complete" names a pool
# list; every other status renders as UNKNOWN with its reason.
STATUSES = (
    "complete",
    "incomplete",
    "failed",
    "not_attempted",
)

# The coverage limit, stored on the record so the report renders
# it verbatim — stated, never implied.
OWNER_SCAN_COVERAGE = (
    "Owner-scan coverage: this scan identifies pools owned by "
    "Raydium AMM V4 "
    "(675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8) and PumpSwap "
    "(pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA) only. A pool on "
    "any other program is not found by this scan, so absence from "
    "this list is not proof no other pools exist. Pools whose "
    "vaults were closed leave no trace in the census and are "
    "invisible to this scan."
)

_PROGRAM_PARSE = {
    RAYDIUM_AMM_V4_PROGRAM_ID: ("raydium", parse_raydium_amm_v4_pool),
    PUMPSWAP_PROGRAM_ID: ("pumpswap", parse_pumpswap_pool),
}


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

    The reuse rule: a completed scan observed within 24 hours is
    reused; older, or with an unparseable observation time, is
    re-run. The boundary is inclusive: observed exactly 24 hours
    ago is still fresh.
    """
    observed = _parse_iso(record.get("observed_at_utc"))
    if observed is None:
        return False
    now = now or datetime.now(timezone.utc)
    return now - observed <= timedelta(hours=OWNER_SCAN_REUSE_MAX_AGE_HOURS)


def _blank_record(mint: str, *, status: str) -> dict:
    """A scan record with every field present, nothing claimed."""
    return {
        "status": status,
        "mint": mint,
        "pools": [],
        "pool_count": 0,
        "on_chain_only_count": 0,
        "in_provider_lists_count": 0,
        "provider_lists_complete": None,
        "owners_scanned": 0,
        "batches": 0,
        "unparseable_program_matches": 0,
        "vault_balance_pools_read": 0,
        "vault_balance_pools_skipped": 0,
        "census_observed_at_utc": None,
        "observed_at_utc": _now_iso(),
        "retrieved_from": None,
        "error": None,
        "coverage": OWNER_SCAN_COVERAGE,
    }


def validate_completed_owner_scan_record(record, mint: str) -> bool:
    """True when ``record`` is a completed owner-scan record for ``mint``.

    A completed record names the mint, carries status "complete",
    a pool list, a pool count (a non-negative integer), an owner
    count (a non-negative integer), an observation time, and the
    census observation time it was computed from. Anything else —
    wrong mint, wrong status, missing fields — is not reusable
    and must be ignored, never trusted. This validates both the
    raw scan record and the normalized report form
    (``report["owner_scan"]``): both carry the same fields.
    Freshness (the 24-hour reuse rule) and the census-snapshot
    match are NOT checked here — they are the reuse decision in
    :func:`resolve_owner_scan` and the backend lookup.
    """
    if not isinstance(record, dict):
        return False
    if record.get("mint") != mint:
        return False
    if record.get("status") != "complete":
        return False
    if not isinstance(record.get("pools"), list):
        return False
    pool_count = record.get("pool_count")
    if (
        not isinstance(pool_count, int)
        or isinstance(pool_count, bool)
        or pool_count < 0
    ):
        return False
    owners_scanned = record.get("owners_scanned")
    if (
        not isinstance(owners_scanned, int)
        or isinstance(owners_scanned, bool)
        or owners_scanned < 0
    ):
        return False
    observed_at = record.get("observed_at_utc")
    if not isinstance(observed_at, str) or not observed_at:
        return False
    census_observed = record.get("census_observed_at_utc")
    return isinstance(census_observed, str) and bool(census_observed)


def _checkpoint_owner_totals(
    checkpoint_dir: str | Path | None,
    mint: str,
    census_observed_at: str | None,
) -> dict[str, dict] | None:
    """Full owner totals from the census checkpoint, or None.

    Usable only when the checkpoint file exists, names this mint,
    carries ``owner_totals`` (the full set — never the bounded
    top-100 list, which is not a complete owner set), AND its
    ``observed_at_utc`` equals the census record's
    ``observed_at_utc`` (same snapshot). Anything else — missing
    file, corrupt file, mint mismatch, missing/empty owner
    totals, snapshot mismatch — is the same as no checkpoint:
    the caller falls through to the forced live walk. Never
    raises; never trusts the file blindly.
    """
    if checkpoint_dir is None:
        return None
    path = _checkpoint_path(checkpoint_dir, mint)
    checkpoint = _load_census_checkpoint(path, mint)
    if checkpoint is None:
        return None
    if census_observed_at is None:
        return None
    if checkpoint.get("observed_at_utc") != census_observed_at:
        return None
    owner_totals = checkpoint.get("owner_totals")
    if not isinstance(owner_totals, list) or not owner_totals:
        return None
    totals = _owner_totals_from_list(owner_totals)
    if not totals:
        return None
    return totals


def _decode_account_data(account: dict) -> bytes | None:
    """Base64 account data from a getMultipleAccounts entry."""
    data = account.get("data")
    if not isinstance(data, list) or not data:
        return None
    raw_b64 = data[0]
    if not isinstance(raw_b64, str):
        return None
    try:
        return base64.b64decode(raw_b64, validate=True)
    except (ValueError, binascii.Error):
        return None


def resolve_owner_scan(
    rpc,
    das,
    mint: str,
    *,
    checkpoint_dir: str | Path | None = None,
    prior_scan_record: dict | None = None,
    census_record: dict | None = None,
    supply: int | None = None,
    provider_addresses=None,
    batch_size: int = BATCH_SIZE,
    max_batches: int = OWNER_SCAN_BATCH_BUDGET,
    census_max_pages: int | None = None,
    pace_s: float = PACE_S,
) -> tuple[dict, dict | None]:
    """Resolve a mint's in-scope pools by scanning the census owners.

    Returns ``(scan_record, census_to_use)``. ``census_to_use`` is
    the census record the report should carry: the input
    ``census_record`` normally, or the fresh census record when
    the scan forced a live re-walk (the scan was computed from
    the fresh snapshot; using the reused census with a scan from
    a different snapshot would be inconsistent). ``None`` means
    "keep the input census record" — the service layer keeps
    what it already collected.

    Never raises for lookup failures: a lookup failure, an
    incomplete census, or a failed batch is returned as a record
    with the status and reason stated, so the report renders
    UNKNOWN instead of crashing. Raises ValueError only for a
    bad mint argument (a usage error).

    ``prior_scan_record`` is a completed record from a stored
    investigation (the durable path — Postgres); when valid AND
    observed within 24 hours AND its ``census_observed_at_utc``
    equals the census record's ``observed_at_utc`` it is reused
    with zero RPC calls. An older, absent, invalid, or
    snapshot-mismatched prior record is re-scanned.

    ``census_record`` is the census record for this investigation
    (from :func:`tailproof.identity.census.resolve_holder_census`):
    the scan runs ONLY when its status is "complete" — an
    incomplete census is not a complete owner set. ``supply`` is
    the mint's total supply in raw units when known (for the
    forced re-walk's supply cross-check). ``provider_addresses``
    is the set of pool addresses in the provider lists (the
    UNION of the CoinGecko pool list and the GeckoTerminal pool
    list when the cross-check ran); each found pool is marked
    ``in_provider_lists`` against it.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    if (
        not isinstance(batch_size, int)
        or isinstance(batch_size, bool)
        or batch_size < 1
        or batch_size > 100
    ):
        raise ValueError("batch size must be between 1 and 100")
    census_observed_at = (
        census_record.get("observed_at_utc")
        if isinstance(census_record, dict) else None
    )
    # Reuse: a valid, fresh prior scan computed from THIS census
    # snapshot costs zero calls. A snapshot mismatch is not
    # reusable even when fresh — the owners it scanned are a
    # different snapshot's owners.
    if (
        prior_scan_record is not None
        and validate_completed_owner_scan_record(prior_scan_record, mint)
        and _is_fresh(prior_scan_record)
        and prior_scan_record.get("census_observed_at_utc")
        == census_observed_at
    ):
        record = dict(prior_scan_record)
        record["retrieved_from"] = "prior_investigation_record"
        return record, None
    if prior_scan_record is not None:
        logger.warning(json.dumps({
            "event": "owner_scan_prior_record_invalid_or_stale",
            "mint": mint,
        }))
    get_multiple_accounts = getattr(rpc, "get_multiple_accounts", None)
    if rpc is None or not callable(get_multiple_accounts):
        record = _blank_record(mint, status="not_attempted")
        record["census_observed_at_utc"] = census_observed_at
        record["error"] = (
            "no owner scan ran in this check: the RPC client "
            "has no getMultipleAccounts method"
        )
        return record, None
    # Only scan when the census is complete.
    if not isinstance(census_record, dict):
        record = _blank_record(mint, status="not_attempted")
        record["error"] = (
            "no owner scan ran in this check: no holder census "
            "was collected, so the owner set is unknown"
        )
        return record, None
    if census_record.get("status") != "complete":
        record = _blank_record(mint, status="not_attempted")
        record["census_observed_at_utc"] = census_observed_at
        record["error"] = (
            "no owner scan ran in this check: the holder census "
            f"is {census_record.get('status') or 'not complete'} "
            f"({census_record.get('error') or 'the census did not complete'}), "
            "so the owner set is not complete and a scan from it "
            "would falsely claim completeness"
        )
        return record, None
    # Owner list, source (a): the census checkpoint for this
    # snapshot. Source (b): force a live census walk, then read
    # the checkpoint it saves. The forced walk is the bootstrap
    # path (first investigation after a deploy, when the census
    # is reused from Postgres but no checkpoint/scan record
    # exists); it happens at most once per mint per 24h.
    owner_totals = _checkpoint_owner_totals(
        checkpoint_dir, mint, census_observed_at
    )
    census_to_use: dict | None = None
    if owner_totals is None:
        get_token_accounts = getattr(das, "get_token_accounts", None)
        if das is None or not callable(get_token_accounts):
            record = _blank_record(mint, status="failed")
            record["census_observed_at_utc"] = census_observed_at
            record["error"] = (
                "owner scan failed: the census checkpoint does not "
                "match the census snapshot and no DAS client is "
                "available to re-walk the census, so the owner "
                "list is unavailable"
            )
            return record, None
        try:
            fresh_census = resolve_holder_census(
                das, mint,
                checkpoint_dir=checkpoint_dir,
                prior_census_record=None,
                supply=supply,
                **({"max_pages": census_max_pages}
                   if census_max_pages is not None else {}),
            )
        except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
            logger.warning(json.dumps({
                "event": "owner_scan_forced_census_walk_failed",
                "mint": mint,
                "error": str(exc) or exc.__class__.__name__,
            }))
            record = _blank_record(mint, status="failed")
            record["census_observed_at_utc"] = census_observed_at
            record["error"] = (
                "owner scan failed: the forced holder-census "
                "re-walk failed, so the owner list is unavailable"
            )
            return record, None
        if not isinstance(fresh_census, dict) \
                or fresh_census.get("status") != "complete":
            reason = (
                fresh_census.get("error")
                if isinstance(fresh_census, dict)
                else None
            ) or "the census did not complete"
            record = _blank_record(mint, status="not_attempted")
            record["census_observed_at_utc"] = census_observed_at
            record["error"] = (
                "no owner scan ran in this check: the forced "
                f"holder-census re-walk did not complete ({reason}), "
                "so the owner set is not complete"
            )
            return record, None
        fresh_observed = fresh_census.get("observed_at_utc")
        owner_totals = _checkpoint_owner_totals(
            checkpoint_dir, mint, fresh_observed
        )
        if owner_totals is None:
            record = _blank_record(mint, status="failed")
            record["census_observed_at_utc"] = census_observed_at
            record["error"] = (
                "owner scan failed: the forced holder-census "
                "re-walk completed but its checkpoint carries no "
                "owner list, so the owner set is unavailable"
            )
            return record, None
        # The scan below is computed from the FRESH snapshot:
        # the report must carry the fresh census, not the reused
        # one, or scan and census would describe different
        # snapshots.
        census_to_use = fresh_census
        census_observed_at = fresh_observed
    owners = sorted(owner_totals.keys())
    record = _blank_record(mint, status="complete")
    record["census_observed_at_utc"] = census_observed_at
    record["retrieved_from"] = "live_scan"
    record["owners_scanned"] = len(owners)
    batches_needed = (len(owners) + batch_size - 1) // batch_size
    if batches_needed > max_batches:
        record["status"] = "incomplete"
        record["batches"] = 0
        record["error"] = (
            "owner scan is not complete: "
            f"{len(owners):,} distinct owners need {batches_needed} "
            f"batches at {batch_size} per batch, above the "
            f"{max_batches}-batch per-run budget; no partial scan "
            "is reported as complete"
        )
        return record, census_to_use
    provider_set = set(provider_addresses or [])
    pools_by_address: dict[str, SolanaPool] = {}
    unparseable = 0
    batches = 0
    try:
        for start in range(0, len(owners), batch_size):
            if pace_s > 0 and start > 0:
                time.sleep(pace_s)
            chunk = owners[start:start + batch_size]
            # A batch failure after the client's retries fails
            # the whole scan: owners must never be skipped
            # silently — skipped owners would break the
            # completeness claim.
            accounts = get_multiple_accounts(chunk)
            batches += 1
            for address, account in zip(chunk, accounts):
                if not isinstance(account, dict):
                    # Null: no account at this owner address, so
                    # it cannot be a pool state account (a pool
                    # PDA must exist on-chain). Nulls cannot hide
                    # a pool.
                    continue
                program = account.get("owner")
                if program not in _PROGRAM_PARSE:
                    continue
                # PROGRAM-BEFORE-PARSE: only a matching program
                # is ever parsed (INVESTIGATION §5.3 — the parse
                # functions mis-parse non-matching accounts).
                _, parse = _PROGRAM_PARSE[program]
                raw = _decode_account_data(account)
                if raw is None:
                    unparseable += 1
                    continue
                parsed = parse(raw, address)
                if parsed is None:
                    unparseable += 1
                    continue
                if parsed["base_mint"] != mint:
                    continue
                if parsed["quote_mint"] != WSOL_MINT:
                    continue
                if address in pools_by_address:
                    continue
                pools_by_address[address] = SolanaPool(**parsed)
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        record["status"] = "failed"
        record["batches"] = batches
        record["owners_scanned"] = 0
        record["unparseable_program_matches"] = unparseable
        record["error"] = (
            "owner scan failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
        return record, census_to_use
    pools = sorted(
        pools_by_address.values(),
        key=lambda p: (
            p.pool_created_at is None, p.pool_created_at or ""
        ),
    )
    # Vault balances, via the existing bounded read (cap
    # MAX_VAULT_BALANCE_POOLS=10 stands).
    collect_pool_vault_balances(rpc, pools)
    record["vault_balance_pools_read"] = sum(
        1 for p in pools if p.vault_balances_observed_at is not None
    )
    record["vault_balance_pools_skipped"] = max(
        0, len(pools) - MAX_VAULT_BALANCE_POOLS
    )
    record["batches"] = batches
    record["unparseable_program_matches"] = unparseable
    record["pools"] = [
        {
            **pool.to_dict(),
            "in_provider_lists": pool.address in provider_set,
        }
        for pool in pools
    ]
    record["pool_count"] = len(pools)
    record["in_provider_lists_count"] = sum(
        1 for p in record["pools"] if p["in_provider_lists"]
    )
    record["on_chain_only_count"] = (
        record["pool_count"] - record["in_provider_lists_count"]
    )
    record["provider_lists_complete"] = record["on_chain_only_count"] == 0
    record["observed_at_utc"] = _now_iso()
    return record, census_to_use
