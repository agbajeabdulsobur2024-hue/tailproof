"""Deployer/creator identification from a mint's earliest signature.

The mint's creation transaction names its creator three ways
(probe-verified for JOB, 8 Dec 2026 — see
``~/workspace/tailproof-four-tracks/deployer-probe-2026-12-08/
PROBE_REPORT.md``):

1. the fee payer and signer of the creation transaction;
2. the named ``creator`` argument of the pump.fun ``create``
   instruction (discriminator ``d6904cec5f8b31b4``);
3. the first purchase bundled in the same transaction.

All three must agree on one wallet for the creator to be
VERIFIED. A creation transaction that is not a pump.fun launch
carries no creator argument (status ``unsupported``); a
transaction where the three do not agree is ``unconfirmed``.
Nothing is ever guessed: every other outcome is UNKNOWN with
the reason stated.

The walk is bounded per run
(:data:`CREATOR_WALK_PAGE_BUDGET`, 200 pages of 1,000
signatures — the same per-check budget the volume lane set for
trades) and resumes across checks from a checkpoint file in the
``checkpoints/`` dir (the market-checkpoint convention: the
file is mutable working state, NOT write-once evidence, and it
is ephemeral container storage on the API service — wiped on
every deploy). Durability for a COMPLETED walk comes from the
investigation record itself: the completed creator record is
stored in the report data (``data["creator"]``) and therefore
persists in Postgres with the investigation; the backend passes
the latest completed record for the mint back in as
``prior_creator_record``, so a completed walk is never
re-run. Only in-flight partial progress is lost on a deploy.

Cost (Helius free tier, 1,000,000 credits/month, 1 credit per
``getSignaturesForAddress`` / ``getTransaction`` /
``getTokenAccountsByOwner`` call): a full walk costs one call
per page plus one ``getTransaction`` — JOB needed 1,055 pages
(1,054,702 signatures), so 1,056 credits, ~0.11% of the monthly
free tier. At the 200-page budget JOB completes in 6 runs
(5 x 200 + 55 pages). Latency is ~1 page/second at the 0.2 s
pace (probe-measured, dominated by ~120 KB pages), so a
200-page run adds up to ~3.5 minutes of RPC time to that
investigation; runs after completion cost zero creator calls.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from ..providers.solana_rpc.client import (
    base58_decode,
    base58_encode,
    resolve_account_keys,
)

logger = logging.getLogger(__name__)

__all__ = [
    "CREATOR_WALK_PAGE_BUDGET",
    "PAGE_LIMIT",
    "PUMPFUN_CREATE_DISCRIMINATOR",
    "PUMPFUN_PROGRAM_ID",
    "identify_creator_from_transaction",
    "parse_pumpfun_create_instruction",
    "resolve_creator",
    "resolve_creator_holding",
    "validate_completed_creator_record",
]

# pump.fun program + the `create` instruction discriminator
# (probe-verified on JOB's creation transaction, 8 Dec 2026).
PUMPFUN_PROGRAM_ID = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
PUMPFUN_CREATE_DISCRIMINATOR = bytes.fromhex("d6904cec5f8b31b4")

# getSignaturesForAddress maximum page size (RPC-enforced).
PAGE_LIMIT = 1000
# Pages walked per investigation run. Mirrors the volume lane's
# per-check trades budget (200 pages x 100 trades); JOB's
# 1,055-page history completes in 6 runs at this budget.
CREATOR_WALK_PAGE_BUDGET = 200
# Pacing between paged calls: 0.2 s keeps the walk at ~5 req/s,
# under Helius's 10 req/s free-tier limit (probe-measured).
PACE_S = 0.2

# Statuses a creator record can carry. Only "complete" names a
# creator; every other status renders as UNKNOWN with its reason.
STATUSES = (
    "complete",
    "incomplete",
    "failed",
    "unsupported",
    "unconfirmed",
    "not_attempted",
)


def _now_iso() -> str:
    """Current UTC time, seconds precision, Z-suffixed."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_from_unix(value) -> str | None:
    """A unix block time as ISO UTC, or None when unusable."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    try:
        return datetime.fromtimestamp(
            value, tz=timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError, OSError):
        return None


def _read_borsh_string(data: bytes, offset: int) -> tuple[str, int] | None:
    """Read one Borsh string (u32 LE length + UTF-8 bytes).

    Returns ``(value, next_offset)`` or None when the buffer
    ends first — a truncated instruction is unparseable, never
    guessed.
    """
    if offset + 4 > len(data):
        return None
    length = int.from_bytes(data[offset:offset + 4], "little")
    start = offset + 4
    if start + length > len(data):
        return None
    try:
        value = data[start:start + length].decode("utf-8")
    except UnicodeDecodeError:
        return None
    return value, start + length


def parse_pumpfun_create_instruction(data_b58: str) -> dict | None:
    """Decode a pump.fun ``create`` instruction's data.

    Layout: 8-byte discriminator, then Borsh strings for name,
    symbol and metadata URI, then the 32-byte creator pubkey.
    The creator offset depends on the name/URI lengths, so the
    strings are parsed in order — never a fixed offset (the
    probe's bytes 120:152 hold only for JOB's own lengths).
    Returns ``{"name", "symbol", "uri", "creator"}`` or None
    when the data is not a ``create`` instruction.
    """
    if not isinstance(data_b58, str) or not data_b58:
        return None
    try:
        raw = base58_decode(data_b58)
    except ValueError:
        return None
    if len(raw) < 8 or raw[:8] != PUMPFUN_CREATE_DISCRIMINATOR:
        return None
    offset = 8
    parsed = _read_borsh_string(raw, offset)
    if parsed is None:
        return None
    name, offset = parsed
    parsed = _read_borsh_string(raw, offset)
    if parsed is None:
        return None
    symbol, offset = parsed
    parsed = _read_borsh_string(raw, offset)
    if parsed is None:
        return None
    uri, offset = parsed
    if offset + 32 > len(raw):
        return None
    return {
        "name": name,
        "symbol": symbol,
        "uri": uri,
        "creator": base58_encode(raw[offset:offset + 32]),
    }


def identify_creator_from_transaction(tx: dict, mint: str) -> dict:
    """Identify the creator from a creation transaction.

    Returns ``{"creator", "confirmations", "first_purchase_... ",
    "token_name", "token_symbol"}`` when the fee payer, the
    named ``creator`` argument and the first purchase all agree
    on one wallet, else ``{"error": <reason>, "kind": ...}``
    where kind is ``unsupported`` (no pump.fun ``create``
    instruction — this launch method carries no creator
    argument) or ``unconfirmed`` (the three checks do not
    agree). Never raises on a malformed transaction: a bad
    shape is an ``unconfirmed`` error, never a crash.
    """
    if not isinstance(tx, dict):
        return {"error": "creation transaction is not an object",
                "kind": "unconfirmed"}
    try:
        keys = resolve_account_keys(tx)
    except Exception:  # noqa: BLE001 - malformed tx, not a crash
        return {"error": "creation transaction has no account keys",
                "kind": "unconfirmed"}
    if not keys or not keys[0]:
        return {"error": "creation transaction has no fee payer",
                "kind": "unconfirmed"}
    fee_payer = keys[0]
    # The fee payer is a signer by Solana construction (account
    # key 0 always signs); when the jsonParsed entry carries an
    # explicit signer flag, honour it.
    message = (tx.get("transaction") or {}).get("message") or {}
    first_key = (message.get("accountKeys") or [None])[0]
    if isinstance(first_key, dict) and first_key.get("signer") is False:
        return {"error": "creation transaction fee payer is not a signer",
                "kind": "unconfirmed"}
    create = None
    for instruction in message.get("instructions") or []:
        if not isinstance(instruction, dict):
            continue
        program = instruction.get("programId") or instruction.get("program")
        if program != PUMPFUN_PROGRAM_ID:
            continue
        parsed = parse_pumpfun_create_instruction(
            instruction.get("data") or ""
        )
        if parsed is not None:
            create = parsed
            break
    if create is None:
        return {
            "error": "no pump.fun create instruction in the creation "
                     "transaction",
            "kind": "unsupported",
        }
    creator = create["creator"]
    if fee_payer != creator:
        return {
            "error": "the fee payer and the named creator argument "
                     "disagree",
            "kind": "unconfirmed",
        }
    # Third confirmation: the creator's first purchase in the
    # same transaction — a postTokenBalance for this mint owned
    # by the creator with a positive amount. The largest such
    # balance wins when several exist.
    best: dict | None = None
    for balance in (tx.get("meta") or {}).get("postTokenBalances") or []:
        if not isinstance(balance, dict):
            continue
        if balance.get("mint") != mint:
            continue
        if balance.get("owner") != creator:
            continue
        amount = (balance.get("uiTokenAmount") or {}).get("amount")
        try:
            amount_raw = int(amount)
        except (TypeError, ValueError):
            continue
        if amount_raw <= 0:
            continue
        if best is None or amount_raw > best["amount_raw"]:
            index = balance.get("accountIndex")
            token_account = (
                keys[index]
                if isinstance(index, int) and 0 <= index < len(keys)
                else None
            )
            best = {"amount_raw": amount_raw,
                    "token_account": token_account}
    if best is None:
        return {
            "error": "no first purchase by the creator in the "
                     "creation transaction",
            "kind": "unconfirmed",
        }
    return {
        "creator": creator,
        "confirmations": [
            "fee_payer_and_signer",
            "creator_argument",
            "first_purchase",
        ],
        "first_purchase_amount_raw": best["amount_raw"],
        "first_purchase_token_account": best["token_account"],
        "token_name": create["name"],
        "token_symbol": create["symbol"],
    }


def _checkpoint_path(checkpoint_dir: str | Path, mint: str) -> Path:
    """Checkpoint file for one mint's creator walk."""
    return Path(checkpoint_dir) / f"creator-walk-{mint}.json"


def _load_creator_checkpoint(path: Path, mint: str) -> dict | None:
    """Load a creator-walk checkpoint, or None when unusable.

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


def _save_creator_checkpoint(path: Path, record: dict) -> None:
    """Atomically write a creator-walk checkpoint (temp + replace).

    Best-effort: a write failure is logged, never raised — the
    checkpoint only accelerates a later run; the fact itself
    stands on the walk that just ran.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2))
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 - checkpoint is best-effort
        logger.warning(json.dumps({
            "event": "creator_checkpoint_save_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))


def validate_completed_creator_record(record, mint: str) -> bool:
    """True when ``record`` is a completed creator record for ``mint``.

    A completed record names a creator wallet and a creation
    signature. Anything else — wrong mint, wrong status, missing
    fields — is not reusable and must be ignored, never trusted.
    """
    if not isinstance(record, dict):
        return False
    if record.get("mint") != mint:
        return False
    if record.get("status") != "complete":
        return False
    creator = record.get("creator")
    signature = record.get("creation_signature")
    return (
        isinstance(creator, str) and bool(creator)
        and isinstance(signature, str) and bool(signature)
    )


def _blank_record(mint: str, *, status: str) -> dict:
    """A creator record with every field present, nothing claimed."""
    return {
        "status": status,
        "mint": mint,
        "creator": None,
        "creation_signature": None,
        "creation_slot": None,
        "creation_block_time": None,
        "creation_block_time_unix": None,
        "token_name": None,
        "token_symbol": None,
        "confirmations": [],
        "first_purchase_amount_raw": None,
        "first_purchase_token_account": None,
        "pages_walked": 0,
        "pages_walked_this_run": 0,
        "signatures_walked": 0,
        "walk_complete": False,
        "observed_at_utc": _now_iso(),
        "retrieved_from": None,
        "error": None,
        "holding": None,
        "holding_error": None,
    }


def resolve_creator(
    rpc,
    mint: str,
    *,
    checkpoint_dir: str | Path | None = None,
    prior_creator_record: dict | None = None,
    max_pages: int = CREATOR_WALK_PAGE_BUDGET,
    pace_s: float = PACE_S,
) -> dict:
    """Resolve a mint's creator by walking to its earliest signature.

    Never raises for RPC failures: a lookup failure, an
    incomplete walk, or an unidentifiable creator is returned
    as a record with the status and reason stated, so the
    report renders UNKNOWN instead of crashing. Raises
    ValueError only for a bad mint argument (a usage error).

    ``prior_creator_record`` is a completed record from a
    stored investigation (the durable path — Postgres); when
    valid it is reused with zero RPC calls. Otherwise the walk
    pages ``getSignaturesForAddress`` newest-first under
    ``max_pages`` per run, resuming from the checkpoint file
    when one exists, and stops at the first short page (fewer
    than 1,000 entries), which is the true beginning of the
    mint's history. The earliest signature's transaction is
    then read once and identified three ways.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    get_signatures = getattr(rpc, "get_signatures_for_address", None)
    if prior_creator_record is not None and validate_completed_creator_record(
        prior_creator_record, mint
    ):
        record = dict(prior_creator_record)
        record["retrieved_from"] = "prior_investigation_record"
        record["pages_walked_this_run"] = 0
        return record
    if not callable(get_signatures):
        record = _blank_record(mint, status="not_attempted")
        record["error"] = (
            "no creator lookup ran in this check: the RPC client "
            "has no getSignaturesForAddress method"
        )
        return record
    if prior_creator_record is not None:
        logger.warning(json.dumps({
            "event": "creator_prior_record_invalid",
            "mint": mint,
        }))
    checkpoint_path = (
        _checkpoint_path(checkpoint_dir, mint)
        if checkpoint_dir is not None else None
    )
    checkpoint = (
        _load_creator_checkpoint(checkpoint_path, mint)
        if checkpoint_path is not None else None
    )
    if checkpoint is not None and checkpoint.get("status") == "complete" \
            and validate_completed_creator_record(checkpoint, mint):
        record = dict(checkpoint)
        record["retrieved_from"] = "checkpoint"
        record["pages_walked_this_run"] = 0
        return record
    # Resume state: the cursor is the `before` signature for the
    # next page (the last signature of the last page walked).
    before: str | None = None
    pages_walked = 0
    signatures_walked = 0
    if checkpoint is not None and checkpoint.get("status") == "incomplete":
        before = checkpoint.get("cursor")
        pages_walked = int(checkpoint.get("pages_walked") or 0)
        signatures_walked = int(checkpoint.get("signatures_walked") or 0)
    record = _blank_record(mint, status="incomplete")
    record["pages_walked"] = pages_walked
    record["signatures_walked"] = signatures_walked
    record["retrieved_from"] = "live_walk"
    earliest: dict | None = None
    pages_this_run = 0
    try:
        while pages_this_run < max_pages:
            if pace_s > 0 and pages_this_run > 0:
                time.sleep(pace_s)
            page = get_signatures(
                mint, limit=PAGE_LIMIT, before=before,
            )
            if not isinstance(page, list):
                raise ValueError(
                    "getSignaturesForAddress returned a non-list page"
                )
            pages_this_run += 1
            pages_walked += 1
            signatures_walked += len(page)
            if not page:
                # No more signatures: the oldest seen on the
                # previous page is the earliest — unless no page
                # ever returned one, in which case this mint has
                # no signatures at all.
                if earliest is None:
                    record["status"] = "failed"
                    record["error"] = (
                        "no signatures returned for this mint"
                    )
                else:
                    record["walk_complete"] = True
                break
            oldest = page[-1]
            if not isinstance(oldest, dict) or not oldest.get("signature"):
                record["status"] = "failed"
                record["error"] = (
                    "getSignaturesForAddress returned an entry "
                    "without a signature"
                )
                break
            earliest = oldest
            if len(page) < PAGE_LIMIT:
                # Short page: the true beginning of the mint's
                # history — there are no earlier signatures.
                record["walk_complete"] = True
                break
            before = oldest["signature"]
        else:
            # Budget exhausted without reaching a short page:
            # incomplete; resume in a later investigation.
            record["status"] = "incomplete"
            record["error"] = (
                f"creation-signature walk incomplete: {pages_walked} "
                f"page(s) walked at the {max_pages}-page per-run "
                "budget; the earliest signature has not been reached"
            )
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        record["status"] = "failed"
        record["error"] = (
            "creation-signature walk failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
    record["pages_walked"] = pages_walked
    record["pages_walked_this_run"] = pages_this_run
    record["signatures_walked"] = signatures_walked
    if record["status"] == "failed":
        if checkpoint_path is not None:
            _save_creator_checkpoint(checkpoint_path, {
                **record, "cursor": before,
            })
        return record
    if not record["walk_complete"]:
        # Incomplete (budget exhausted): save the resume cursor.
        if checkpoint_path is not None:
            _save_creator_checkpoint(checkpoint_path, {
                **record, "cursor": before,
            })
        return record
    # Walk complete: read the creation transaction once.
    assert earliest is not None  # walk_complete implies a page was seen
    signature = earliest["signature"]
    slot = earliest.get("slot")
    block_time = earliest.get("blockTime")
    record["creation_signature"] = signature
    record["creation_slot"] = slot if isinstance(slot, int) else None
    record["creation_block_time_unix"] = (
        block_time if isinstance(block_time, int) else None
    )
    record["creation_block_time"] = _iso_from_unix(block_time)
    get_transaction = getattr(rpc, "get_transaction", None)
    if not callable(get_transaction):
        record["status"] = "failed"
        record["error"] = (
            "creation transaction could not be read: the RPC "
            "client has no get_transaction method"
        )
        if checkpoint_path is not None:
            _save_creator_checkpoint(checkpoint_path, {
                **record, "cursor": before,
            })
        return record
    try:
        tx = get_transaction(signature)
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        record["status"] = "failed"
        record["error"] = (
            "creation transaction lookup failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
        if checkpoint_path is not None:
            _save_creator_checkpoint(checkpoint_path, {
                **record, "cursor": before,
            })
        return record
    identified = identify_creator_from_transaction(tx, mint)
    if "error" in identified:
        record["status"] = identified.get("kind") or "unconfirmed"
        if record["status"] not in ("unsupported", "unconfirmed"):
            record["status"] = "unconfirmed"
        record["error"] = identified["error"]
        if checkpoint_path is not None:
            _save_creator_checkpoint(checkpoint_path, {
                **record, "cursor": before,
            })
        return record
    record["status"] = "complete"
    record["creator"] = identified["creator"]
    record["confirmations"] = list(identified["confirmations"])
    record["first_purchase_amount_raw"] = identified[
        "first_purchase_amount_raw"
    ]
    record["first_purchase_token_account"] = identified[
        "first_purchase_token_account"
    ]
    record["token_name"] = identified["token_name"]
    record["token_symbol"] = identified["token_symbol"]
    record["observed_at_utc"] = _now_iso()
    if checkpoint_path is not None:
        _save_creator_checkpoint(checkpoint_path, record)
    return record


def resolve_creator_holding(
    rpc,
    mint: str,
    creator_record: dict,
    *,
    largest_accounts: dict | None = None,
) -> tuple[dict | None, str | None]:
    """Resolve the creator's CURRENT holding for one investigation.

    The holding is always read fresh — a completed creator
    record is durable identity, but the balance is a snapshot
    that changes. Match first against the largest-accounts read
    the report already holds (the creator's token account from
    the creation transaction, by address); when it is not in
    the top 20, fall back to a single ``getTokenAccountsByOwner``
    read for the creator wallet, summed across its accounts for
    this mint. Returns ``(holding, None)`` or ``(None, reason)``;
    never raises. ``holding`` carries ``source``,
    ``balance_raw``, ``token_account`` and ``observed_at_utc`` —
    rank and share are derived at report time from the same
    largest-accounts data, never here.
    """
    if not isinstance(creator_record, dict):
        return None, "no creator record was supplied"
    if creator_record.get("status") != "complete":
        return None, (
            "the creator wallet is not identified, so no holding "
            "can be matched"
        )
    creator = creator_record.get("creator")
    token_account = creator_record.get("first_purchase_token_account")
    if not isinstance(creator, str) or not creator:
        return None, "the creator record names no creator wallet"
    if isinstance(largest_accounts, dict) and not largest_accounts.get(
        "error"
    ):
        for entry in largest_accounts.get("accounts") or []:
            if not isinstance(entry, dict):
                continue
            if token_account and entry.get("address") == token_account:
                try:
                    balance = int(entry.get("amount"))
                except (TypeError, ValueError):
                    continue
                return {
                    "source": "largest_accounts",
                    "balance_raw": balance,
                    "token_account": token_account,
                    "observed_at_utc": _now_iso(),
                }, None
    get_accounts = getattr(rpc, "get_token_accounts_by_owner", None)
    if not callable(get_accounts):
        return None, (
            "the creator's token account is not in the top 20 "
            "largest accounts, and no token-accounts lookup is "
            "available in this check"
        )
    try:
        result = get_accounts(creator, mint)
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        return None, (
            "creator-holding lookup failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
    if result is None:
        return None, "creator-holding lookup returned nothing"
    accounts = result.get("accounts") or []
    total = 0
    largest_account: str | None = None
    largest_amount = -1
    for entry in accounts:
        if not isinstance(entry, dict):
            continue
        try:
            amount = int(entry.get("amount"))
        except (TypeError, ValueError):
            continue
        total += amount
        if amount > largest_amount:
            largest_amount = amount
            largest_account = entry.get("address")
    return {
        "source": "token_accounts_by_owner",
        "balance_raw": total,
        "token_account": largest_account,
        "observed_at_utc": _now_iso(),
    }, None
