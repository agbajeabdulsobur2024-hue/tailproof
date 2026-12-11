"""Liquidity-lock status per pool, from on-chain evidence.

R4 (readability programme, Phase 2): the engine check Michael's cold read
asked for — is the liquidity locked? Until this module, no collector
produced a lock fact: ``tailproof.report`` hardcoded the §10
``liquidity_lock`` fact as UNKNOWN always. This module determines the
status per pool from the LP mint, never from a guess.

Method (per pool, from the pool list the caller supplies — the owner
scan's normalized pools on the normal path, the degraded discovery's
pools in degraded mode):

1. The pool's LP mint (``lp_mint``) comes from the pool account itself:
   Raydium AMM V4 carries it at offset 464, PumpSwap at offset 107
   (``tailproof.providers.solana_rpc.pools``). A pool with no LP mint
   established is ``unresolved`` — lock status cannot be determined
   without the LP mint.
2. The LP mint account is read via Solana RPC ``getAccountInfo`` and
   parsed with ``parse_spl_mint_account``: supply, decimals, mint
   authority, freeze authority. A failed or unparseable read is
   ``unresolved``. The mint authority is RECORDED as evidence and is
   NEVER the decider: both in-scope programs (Raydium AMM V4,
   PumpSwap) hold the LP mint authority under normal operation, so
   its presence or absence is not a lock signal.
3. The LP token accounts are walked via Helius DAS
   ``getTokenAccounts`` on the LP mint (bounded pages, short-page /
   empty-page stop, the ``total`` field never trusted — the same walk
   rules as the holder census). Holders are grouped by owner;
   zero-balance accounts hold nothing.

Decision rules (no thresholds, no invented figures):

- ``locked``: the LP mint supply is 0 — every LP token has been
  burned, so no holder exists who could remove liquidity. Evidence:
  the LP mint account (supply 0) + the holder walk (no holders).
- ``unlocked``: the LP mint supply is > 0, the holder walk completed
  and reconciled with the mint supply, and LP tokens are held by one
  or more wallets — those holders can burn LP tokens to withdraw
  liquidity. The top holders and their shares are listed; the
  creator wallet is flagged where the caller identified one.
- ``unresolved``: anything else — no LP mint, mint read failed, holder
  walk incomplete / failed / hit the page budget, or the walk's
  non-zero balances do not reconcile with the mint supply (a torn
  snapshot is reported as unresolved, never certified; the next
  investigation re-runs the check).

Limitations, stated on every record: no recognized locker-program
registry is consulted in this build — an LP holder that is a locker
program is reported as a holder, not as a lock. The check covers
only the pools in the supplied pool list (Raydium AMM V4 + PumpSwap
on the owner-scan path); a pool on any other program, or a pool
missing from the list, is not determined by this check, and absence
from the result is never proof no other pools exist.

Cost: one RPC ``getAccountInfo`` + one DAS ``getTokenAccounts``
page per LP mint in the common case (LP holder sets are small);
bounded by :data:`MAX_POOLS` pools and
:data:`MAX_PAGES_PER_LP_MINT` pages per LP mint. $0 on the free
tiers. Latency is ~1 page/second at the 0.2 s pace, so a one-pool
check adds ~1 s.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import time
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

__all__ = [
    "LOCK_STATUSES",
    "LP_HOLDER_PAGE_LIMIT",
    "LP_TOP_HOLDERS_STORED",
    "MAX_PAGES_PER_LP_MINT",
    "MAX_POOLS",
    "PACE_S",
    "resolve_liquidity_lock",
    "validate_completed_lock_record",
]

# DAS maximum page size (the census walks at limit 1000).
LP_HOLDER_PAGE_LIMIT = 1000
# Pools checked per investigation run. Mirrors the vault-balance
# cap (MAX_VAULT_BALANCE_POOLS = 10): a mint with many pools must
# not turn one investigation into an unbounded RPC walk. Pools
# past the cap are counted as skipped, never silently dropped.
MAX_POOLS = 10
# Pages walked per LP mint. LP holder sets are small (the JOB
# pool's LP mint is expected to need 1 page); the cap bounds a
# pathological holder set. A walk that hits the cap without a
# short page is unresolved, never certified from a partial walk.
MAX_PAGES_PER_LP_MINT = 10
# Top LP holders stored per pool (bounded): the report renders
# the largest LP holders and their shares from these.
LP_TOP_HOLDERS_STORED = 10
# Pacing between paged DAS calls (the census pace: ~5 req/s,
# under Helius's 10 req/s free-tier limit).
PACE_S = 0.2

# Statuses one pool's lock determination can carry. Only
# "locked" and "unlocked" are determinations; "unresolved" is
# the honest outcome when the evidence does not decide.
LOCK_STATUSES = (
    "locked",
    "unlocked",
    "unresolved",
)

# Statuses a lock record can carry. Only "complete" means every
# attempted pool was determined; "incomplete" means some were.
RECORD_STATUSES = (
    "complete",
    "incomplete",
    "failed",
    "not_attempted",
)

# The limitation carried on every pool result and on the record:
# no locker registry exists in this build.
NO_LOCKER_REGISTRY_LIMITATION = (
    "No recognized locker-program registry is consulted in this "
    "check: an LP holder that is a locker program is reported as "
    "a holder, not as a lock. The LP mint authority is recorded "
    "as evidence, not used as a lock signal — both in-scope "
    "programs (Raydium AMM V4, PumpSwap) hold it under normal "
    "operation."
)


def _now_iso() -> str:
    """Current UTC time, seconds precision, Z-suffixed."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _share_pct(amount: int, supply: int) -> float | None:
    """One holder's share of LP supply in percent, or None."""
    if not isinstance(supply, int) or supply <= 0:
        return None
    if not isinstance(amount, int) or amount < 0:
        return None
    return round(amount / supply * 100, 4)


def _decode_account_data(account: dict | None) -> bytes | None:
    """Base64 account data from a getAccountInfo result."""
    if not isinstance(account, dict):
        return None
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


def _blank_pool_result(pool: str, dex: str | None, lp_mint: str | None) -> dict:
    """A per-pool lock result with every field present, nothing claimed."""
    return {
        "pool": pool,
        "dex": dex,
        "lp_mint": lp_mint,
        "status": "unresolved",
        "lp_mint_supply": None,
        "lp_mint_decimals": None,
        "lp_mint_authority": None,
        "lp_mint_freeze_authority": None,
        "lp_holder_count": None,
        "lp_accounts_walked": 0,
        "lp_pages_walked": 0,
        "lp_walk_complete": False,
        "lp_top_holders": [],
        "lp_non_zero_sum_raw": 0,
        "lp_supply_reconciled": None,
        "evidence": [],
        "observed_at_utc": _now_iso(),
        "reason": None,
        "limitation": NO_LOCKER_REGISTRY_LIMITATION,
    }


def _blank_record(mint: str, *, status: str) -> dict:
    """A lock record with every field present, nothing claimed."""
    return {
        "status": status,
        "mint": mint,
        "pools": [],
        "pools_attempted": 0,
        "pools_determined": 0,
        "pools_unresolved": 0,
        "pools_skipped": 0,
        "observed_at_utc": _now_iso(),
        "retrieved_from": None,
        "error": None,
    }


def validate_completed_lock_record(record, mint: str) -> bool:
    """True when ``record`` is a completed lock record for ``mint``.

    A completed record names the mint, carries status "complete",
    an observation time, and a pool list whose every entry names a
    pool with a determined status — only "locked" / "unlocked"
    count as determined; "unresolved" never does. Anything
    else is not a completed record and must be ignored, never
    trusted. Freshness is NOT checked here — it is the reuse
    decision of the caller, if any.
    """
    if not isinstance(record, dict):
        return False
    if record.get("mint") != mint:
        return False
    if record.get("status") != "complete":
        return False
    if not isinstance(record.get("observed_at_utc"), str):
        return False
    pools = record.get("pools")
    if not isinstance(pools, list):
        return False
    for entry in pools:
        if not isinstance(entry, dict):
            return False
        if entry.get("status") not in ("locked", "unlocked"):
            return False
        if not isinstance(entry.get("pool"), str) or not entry["pool"]:
            return False
    return True


def _read_lp_mint(rpc, lp_mint: str) -> tuple[dict | None, str | None]:
    """The parsed LP mint account, or (None, reason).

    Never raises: a missing client method, a transport failure, a
    missing account, or an unparseable account is returned as the
    reason, so the pool renders unresolved instead of crashing.
    """
    get_account_info = getattr(rpc, "get_account_info", None)
    if rpc is None or not callable(get_account_info):
        return None, (
            "no Solana RPC account read is available for the LP mint"
        )
    try:
        account = get_account_info(lp_mint)
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        return None, (
            "LP mint account lookup failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
    if account is None:
        return None, "LP mint account was not established"
    raw = _decode_account_data(account)
    if raw is None:
        return None, "LP mint account data was not returned"
    try:
        from ..providers.solana_rpc.client import parse_spl_mint_account

        parsed = parse_spl_mint_account(raw)
    except ValueError as exc:
        return None, f"LP mint account is not a mint account: {exc}"
    return parsed, None


def _walk_lp_holders(
    das, lp_mint: str, *, max_pages: int, pace_s: float
) -> tuple[dict, str | None]:
    """Walk an LP mint's token accounts via DAS ``getTokenAccounts``.

    Returns ``(holders, None)`` where ``holders`` is
    ``{"owner_totals": {owner: {"amount": int, "accounts": set}},
    "account_count": int, "pages_walked": int, "walk_complete":
    bool}``, or ``({}, reason)`` when the walk could not run or
    did not complete. The walk stops at the first short page
    (fewer than the limit) or an empty page; the ``total`` field
    is NEVER trusted. A walk that exhausts ``max_pages`` without
    a short page is incomplete — its partial totals are returned
    only so the caller can record the walk, never certified.
    Never raises for DAS failures.
    """
    empty = {
        "owner_totals": {},
        "account_count": 0,
        "pages_walked": 0,
        "walk_complete": False,
    }
    get_token_accounts = getattr(das, "get_token_accounts", None)
    if das is None or not callable(get_token_accounts):
        return empty, (
            "no DAS token-account lookup is available for the LP mint"
        )
    owner_totals: dict[str, dict] = {}
    account_count = 0
    pages_walked = 0
    walk_complete = False
    try:
        while pages_walked < max_pages:
            if pace_s > 0 and pages_walked > 0:
                time.sleep(pace_s)
            result = get_token_accounts(
                lp_mint, page=pages_walked + 1, limit=LP_HOLDER_PAGE_LIMIT,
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
                    "getTokenAccounts returned a non-list token_accounts"
                )
            pages_walked += 1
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
                if not isinstance(owner, str) or not owner:
                    continue
                bucket = owner_totals.setdefault(
                    owner, {"amount": 0, "accounts": set()}
                )
                bucket["amount"] += amount
                if isinstance(address, str) and address:
                    bucket["accounts"].add(address)
            if not page_accounts:
                walk_complete = True
                break
            if len(page_accounts) < LP_HOLDER_PAGE_LIMIT:
                walk_complete = True
                break
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        return {
            "owner_totals": owner_totals,
            "account_count": account_count,
            "pages_walked": pages_walked,
            "walk_complete": False,
        }, (
            "LP holder walk failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
    if not walk_complete:
        return {
            "owner_totals": owner_totals,
            "account_count": account_count,
            "pages_walked": pages_walked,
            "walk_complete": False,
        }, (
            "LP holder walk incomplete: "
            f"{pages_walked} page(s) walked at the {max_pages}-page "
            "per-mint budget; the LP holder set has not been fully "
            "walked"
        )
    return {
        "owner_totals": owner_totals,
        "account_count": account_count,
        "pages_walked": pages_walked,
        "walk_complete": True,
    }, None


def _determine_pool(
    rpc, das, pool_entry: dict, *, creator_wallet: str | None,
    max_pages: int, pace_s: float,
) -> dict:
    """Determine one pool's lock status, or unresolved with reason.

    Never raises for lookup failures: every failure mode is a
    pool result with status "unresolved" and the reason stated.
    """
    address = pool_entry.get("address")
    dex = pool_entry.get("dex")
    lp_mint = pool_entry.get("lp_mint")
    result = _blank_pool_result(address, dex, lp_mint)
    if not isinstance(lp_mint, str) or not lp_mint:
        result["reason"] = (
            "no LP mint is established for this pool"
            + (f" (program {dex})" if dex else "")
            + "; lock status cannot be determined without the LP mint"
        )
        return result
    mint_parsed, mint_error = _read_lp_mint(rpc, lp_mint)
    if mint_parsed is None:
        result["reason"] = mint_error
        return result
    supply = mint_parsed["supply"]
    result["lp_mint_supply"] = supply
    result["lp_mint_decimals"] = mint_parsed["decimals"]
    result["lp_mint_authority"] = mint_parsed["mint_authority"]
    result["lp_mint_freeze_authority"] = mint_parsed["freeze_authority"]
    result["evidence"].append(
        f"Solana RPC getAccountInfo for LP mint `{lp_mint}`"
    )
    holders, walk_error = _walk_lp_holders(
        das, lp_mint, max_pages=max_pages, pace_s=pace_s,
    )
    result["lp_accounts_walked"] = holders["account_count"]
    result["lp_pages_walked"] = holders["pages_walked"]
    result["lp_walk_complete"] = holders["walk_complete"]
    if walk_error is not None:
        result["reason"] = walk_error
        return result
    result["evidence"].append(
        "Helius DAS getTokenAccounts for LP mint "
        f"`{lp_mint}`, {holders['pages_walked']} page(s) walked"
    )
    owner_totals = holders["owner_totals"]
    non_zero = {
        owner: data for owner, data in owner_totals.items()
        if data["amount"] > 0
    }
    non_zero_sum = sum(data["amount"] for data in non_zero.values())
    result["lp_non_zero_sum_raw"] = non_zero_sum
    # Supply reconciliation: the walked non-zero balances must
    # equal the LP mint supply. A mismatch means the walk is a
    # torn snapshot (a transfer crossed a page boundary) or
    # accounts were missed — the pool is unresolved, never
    # certified from a mismatched walk (the census cross-check
    # rule, applied to the LP mint). No holder count is certified
    # from a mismatched walk.
    result["lp_supply_reconciled"] = non_zero_sum == supply
    if non_zero_sum != supply:
        result["reason"] = (
            "LP holder walk does not reconcile with the LP mint "
            f"supply: non-zero balances sum to {non_zero_sum:,} raw "
            f"units but LP mint supply is {supply:,} raw units"
        )
        return result
    result["lp_holder_count"] = len(non_zero)
    ranked = sorted(
        non_zero.items(), key=lambda item: item[1]["amount"], reverse=True,
    )
    result["lp_top_holders"] = [
        {
            "owner": owner,
            "amount_raw": data["amount"],
            "share_of_lp_supply_pct": _share_pct(data["amount"], supply),
            "account_addresses": sorted(data["accounts"]),
            "is_creator": (
                creator_wallet is not None and owner == creator_wallet
            ),
        }
        for owner, data in ranked[:LP_TOP_HOLDERS_STORED]
    ]
    if supply == 0:
        # No LP tokens exist at all: every LP token has been
        # burned, so no holder could remove liquidity.
        result["status"] = "locked"
        result["reason"] = (
            "all LP tokens burned: the LP mint supply is 0 and no "
            "LP token account holds a balance"
        )
        return result
    largest = result["lp_top_holders"][0] if result["lp_top_holders"] else None
    creator_holds = next(
        (h for h in result["lp_top_holders"] if h["is_creator"]), None,
    )
    holder_word = (
        f"{result['lp_holder_count']} holder(s)"
        if result["lp_holder_count"] is not None else "holders"
    )
    if creator_holds is not None:
        creator_part = (
            f"; the creator wallet holds "
            f"{creator_holds['amount_raw']:,} LP tokens "
            f"({creator_holds['share_of_lp_supply_pct']}% of LP supply)"
        )
    else:
        creator_part = ""
    largest_part = ""
    if largest is not None:
        largest_part = (
            f"; the largest holder holds "
            f"{largest['share_of_lp_supply_pct']}% of LP supply"
        )
    result["status"] = "unlocked"
    result["reason"] = (
        f"LP tokens are in circulation: {holder_word} hold "
        f"{supply:,} LP tokens{largest_part}{creator_part}"
    )
    return result


def resolve_liquidity_lock(
    rpc,
    das,
    mint: str,
    *,
    pools: list | None = None,
    creator_wallet: str | None = None,
    max_pools: int = MAX_POOLS,
    max_pages: int = MAX_PAGES_PER_LP_MINT,
    pace_s: float = PACE_S,
) -> dict:
    """Determine liquidity-lock status per pool, from on-chain evidence.

    Never raises for lookup failures: a pool that cannot be
    determined is returned with status "unresolved" and its
    reason, so the report renders UNKNOWN instead of crashing.
    Raises ValueError only for a bad mint argument (a usage
    error).

    ``pools`` is the pool list for this mint — each entry with
    ``address``, ``dex`` (program) and ``lp_mint`` (the owner
    scan's normalized pools on the normal path, the degraded
    discovery's pools in degraded mode). ``creator_wallet`` is
    the identified creator wallet when the engine established
    one; LP holders equal to it are flagged on the pool result.
    At most ``max_pools`` pools are attempted; the rest are
    counted as skipped, never silently dropped. Each LP mint's
    holder walk is bounded by ``max_pages`` pages.

    The record carries ``status`` "complete" when every attempted
    pool was determined (locked / unlocked), "incomplete" when
    some were determined and some unresolved, "failed" when none
    was determined, and "not_attempted" when no pools were given
    or no usable clients exist. Per-pool results carry their
    status, evidence references, and observation time.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    if not isinstance(max_pools, int) or isinstance(max_pools, bool) \
            or max_pools < 1:
        raise ValueError("max_pools must be a positive integer")
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) \
            or max_pages < 1:
        raise ValueError("max_pages must be a positive integer")
    rpc_usable = (
        rpc is not None
        and callable(getattr(rpc, "get_account_info", None))
    )
    das_usable = (
        das is not None
        and callable(getattr(das, "get_token_accounts", None))
    )
    entries: list[dict] = []
    seen: set[str] = set()
    for entry in pools or []:
        if not isinstance(entry, dict):
            continue
        address = entry.get("address")
        if not isinstance(address, str) or not address or address in seen:
            continue
        seen.add(address)
        entries.append(entry)
    skipped = max(0, len(entries) - max_pools)
    attempted = entries[:max_pools]
    if not attempted:
        record = _blank_record(mint, status="not_attempted")
        record["pools_skipped"] = skipped
        record["error"] = (
            "no liquidity-lock check ran: no pools were supplied "
            "for this mint"
        )
        return record
    if not rpc_usable and not das_usable:
        record = _blank_record(mint, status="not_attempted")
        record["pools_skipped"] = skipped
        record["error"] = (
            "no liquidity-lock check ran: no Solana RPC account "
            "read and no DAS token-account lookup are available"
        )
        return record
    record = _blank_record(mint, status="failed")
    record["retrieved_from"] = "live_reads"
    record["pools_attempted"] = len(attempted)
    record["pools_skipped"] = skipped
    results = []
    for entry in attempted:
        try:
            result = _determine_pool(
                rpc, das, entry,
                creator_wallet=creator_wallet,
                max_pages=max_pages, pace_s=pace_s,
            )
        except Exception as exc:  # noqa: BLE001 - recorded, not raised
            logger.warning(json.dumps({
                "event": "liquidity_lock_pool_failed",
                "mint": mint,
                "pool": entry.get("address"),
                "error": str(exc) or exc.__class__.__name__,
            }))
            result = _blank_pool_result(
                entry.get("address"), entry.get("dex"),
                entry.get("lp_mint"),
            )
            result["reason"] = (
                "liquidity-lock check failed for this pool: "
                f"{str(exc) or exc.__class__.__name__}"
            )
        results.append(result)
    record["pools"] = results
    determined = sum(
        1 for r in results if r["status"] in ("locked", "unlocked")
    )
    unresolved = len(results) - determined
    record["pools_determined"] = determined
    record["pools_unresolved"] = unresolved
    if determined == len(results) and skipped == 0:
        record["status"] = "complete"
    elif determined == len(results):
        # Every attempted pool determined, but pools beyond the
        # cap were skipped: coverage is partial, not complete.
        record["status"] = "incomplete"
        record["error"] = (
            f"{skipped} pool(s) were skipped at the "
            f"{max_pools}-pool per-run cap and were not checked"
        )
    elif determined > 0:
        record["status"] = "incomplete"
        record["error"] = (
            f"{unresolved} of {len(results)} pool(s) could not be "
            "determined; see each pool's reason"
        )
    else:
        record["status"] = "failed"
        record["error"] = (
            "no pool's lock status could be determined; see each "
            "pool's reason"
        )
    return record
