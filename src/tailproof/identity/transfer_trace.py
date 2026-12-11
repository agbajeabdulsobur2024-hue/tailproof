"""Observed direct JOB token transfers for a mint's traced wallets.

The trace answers two concrete questions — did the creator move
this token to other wallets, and where did the second buyer's
tokens go — as OBSERVED transfer facts (from/to/value/timestamp).
It does NOT establish a relationship, common control, or
coordination between any wallets: observed transfers are transfers
only. No graph, no clustering, no same-entity claim — there is no
clustering rule specified and chain data alone cannot verify
common control (see ``~/workspace/tailproof-four-tracks/
what-next-2026-12-08/ASSESSMENT_AND_PLAN.md`` §3 and the §E
unpopulated-state copy this module populates).

Trace targets are derived from the investigation's own records,
never hardcoded to one token's addresses:

- the creator wallet, from the completed creator record
  (``tailproof.identity.creator``);
- the other creation-transaction participants: the signers of the
  creation transaction (read once via ``getTransaction`` on the
  creator record's creation signature), excluding the mint
  address itself (a pump.fun mint keypair signs its own creation
  and is not a wallet). For JOB this yields the creator plus the
  second buyer, who took 9.1669% in the creation bundle. The
  bonding-curve vault is not a signer and is not traced.

The walk, per wallet, pages ``getSignaturesForAddress``
newest-first under a per-run signature budget
(:data:`TRACE_PER_WALLET_SIGNATURE_BUDGET`, 1,000 signatures —
one full page; the probe measured the creator's page 1 at 1,000
signatures in ~15 days and the second buyer's whole history at
63 signatures, ``~/workspace/tailproof-four-tracks/what-next-
2026-12-08/PROBE_REPORT.md`` probe #4) and fetches each
non-failed signature's transaction to decode SPL token
transfers. The walk resumes across runs from a checkpoint file
in the ``checkpoints/`` dir (the market-checkpoint convention:
mutable working state, ephemeral container storage — wiped on
every deploy) AND from the stored investigation record itself:
a creator-scale wallet cannot complete in one run, so the
durable resume state (cursor + transfers found so far) must
survive a deploy in Postgres, not only in the checkpoint.
Durability for a COMPLETED trace comes from the investigation
record itself (``data["transfer_trace"]``, normalized by
``tailproof.report``); the backend passes the latest record
back in as ``prior_trace_record``.

Resume modes (the record, not the checkpoint, is the authority
when the checkpoint is gone):

- complete + observed within 24 hours: reused with zero RPC
  calls;
- complete + stale: refreshed incrementally — only signatures
  newer than the record's newest signature are walked
  (``until``), so a completed trace is never re-walked from
  scratch;
- incomplete: resumed from its cursor (``before`` = oldest
  signature walked), accumulating transfers, until a short page
  reaches the beginning of the wallet's history or the per-run
  budget is hit again.

A walk that hits the budget reports its window as
BOUNDED/PARTIAL — newest/oldest signature times, pages walked,
cap — and the transfers found in that window are still OBSERVED
facts about the window, never a complete history that was not
walked. A transfer is reported only when it is decoded from a
fetched transaction; a decoding error never silently misattributes
a transfer (see :func:`decode_token_transfers`).

Counterparty honesty: token transfers move between token
accounts, not wallets directly. A counterparty is named as a
wallet only when its token-account owner is established — from
the transaction's own token balances, or because the account is
one of a traced wallet's own token accounts. When the owner is
not established, the counterparty is reported as the
token-account address with the owner not established — never a
token-account address presented as a wallet.

Cost (Helius free tier, 1,000,000 credits/month, 1 credit per
``getSignaturesForAddress`` / ``getTransaction`` /
``getTokenAccountsByOwner`` call): a fresh run costs at most one
signature page + one transaction fetch per non-failed signature
per wallet, plus one token-accounts read per wallet and one
creation-transaction read. The second buyer completes in one run
(1 page + ~63 fetches); the creator is bounded at 1,000
signatures per run and resumes across runs. A reused record
costs zero.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..providers.solana_rpc.client import resolve_account_keys

logger = logging.getLogger(__name__)

__all__ = [
    "PAGE_LIMIT",
    "PACE_S",
    "TRACE_PER_WALLET_SIGNATURE_BUDGET",
    "TRACE_REUSE_MAX_AGE_HOURS",
    "TX_PACE_S",
    "decode_token_transfers",
    "resolve_transfer_trace",
    "validate_completed_transfer_trace_record",
    "validate_transfer_trace_record",
]

# SPL Token and Token-2022 programs: the only programs whose
# instructions this module decodes as token transfers.
# Token-2022 is TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb —
# verified three ways on 8 Dec 2026: the JOB creation
# transaction's token accounts are owned by it and its
# transferChecked instructions run on it; the Helius
# getTokenAccountsByOwner docs and the Solana Token-2022 guides
# name the same address; and the repo's own earlier tests
# (test_lp_deposit_detection.py, test_product_walk.py) use it.
# A wrong tail here silently decodes nothing (the live check
# caught exactly that: instructions_examined 0 on the real
# creation transaction) — the regression test below pins the
# decoder against the real creation transaction.
SPL_TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
TOKEN_PROGRAM_IDS = (SPL_TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID)

# getSignaturesForAddress maximum page size (RPC-enforced).
PAGE_LIMIT = 1000
# Signatures examined per wallet per run (catch-up + resume
# combined). One full page: the probe's page-1 unit for the
# creator (1,000 signatures, ~15 days of activity) and far more
# than the second buyer's whole history (63 signatures).
TRACE_PER_WALLET_SIGNATURE_BUDGET = 1000
# Pacing between signature-page calls: 0.2 s keeps the walk at
# ~5 req/s, under Helius's 10 req/s free-tier limit
# (probe-measured, same as the creator walk).
PACE_S = 0.2
# Pacing between transaction fetches: 0.1 s plus request latency
# stays well under 10 req/s; fetches are small responses, unlike
# 120 KB signature pages.
TX_PACE_S = 0.1
# Reuse window (mirrors the census/owner-scan 24h rule, 8 Dec
# 2026): a completed trace observed within 24 hours is reused;
# older is refreshed incrementally (never re-walked from scratch).
TRACE_REUSE_MAX_AGE_HOURS = 24

# Statuses a trace record can carry. Only "complete" claims the
# full history was walked; "incomplete" still reports the
# transfers found in its stated (bounded) window as OBSERVED
# facts about that window — never as a complete history.
STATUSES = (
    "complete",
    "incomplete",
    "failed",
    "not_attempted",
)

# Roles a traced wallet can carry. "creator" is the wallet named
# by the completed creator record; "creation_transaction_signer"
# is any other signer of the creation transaction.
ROLES = ("creator", "creation_transaction_signer")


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

    The reuse rule: a completed trace observed within 24 hours
    is reused; older, or with an unparseable observation time,
    is refreshed incrementally. The boundary is inclusive:
    observed exactly 24 hours ago is still fresh.
    """
    observed = _parse_iso(record.get("observed_at_utc"))
    if observed is None:
        return False
    now = now or datetime.now(timezone.utc)
    return now - observed <= timedelta(hours=TRACE_REUSE_MAX_AGE_HOURS)


def _checkpoint_path(checkpoint_dir: str | Path, mint: str) -> Path:
    """Checkpoint file for one mint's transfer trace."""
    return Path(checkpoint_dir) / f"transfer-trace-{mint}.json"


def _load_trace_checkpoint(path: Path, mint: str) -> dict | None:
    """Load a transfer-trace checkpoint, or None when unusable.

    A missing, corrupt, or mint-mismatched file is the same as
    no checkpoint: the trace starts from scratch (or from the
    prior investigation record). Never raises.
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


def _save_trace_checkpoint(path: Path | None, record: dict) -> None:
    """Atomically write a transfer-trace checkpoint (temp + replace).

    Best-effort: a write failure is logged, never raised — the
    checkpoint only accelerates a later run; the trace itself
    stands on the walk that just ran and on the stored record.
    """
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2))
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 - checkpoint is best-effort
        logger.warning(json.dumps({
            "event": "transfer_trace_checkpoint_save_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))


def _blank_target(wallet: str, *, role: str) -> dict:
    """A trace target with every field present, nothing claimed."""
    return {
        "wallet": wallet,
        "role": role,
        "status": "incomplete",
        "token_accounts": [],
        "token_accounts_error": None,
        "signatures_walked": 0,
        "signatures_walked_this_run": 0,
        "transactions_fetched": 0,
        "transactions_fetched_this_run": 0,
        "transactions_skipped_failed": 0,
        "transactions_fetch_failed": 0,
        "transfers_found": 0,
        "pages_walked": 0,
        "pages_walked_this_run": 0,
        "window_newest_signature": None,
        "window_oldest_signature": None,
        "window_newest": None,
        "window_oldest": None,
        "window_complete": False,
        "error": None,
    }


def _blank_record(mint: str, *, status: str) -> dict:
    """A trace record with every field present, nothing claimed."""
    return {
        "status": status,
        "mint": mint,
        "targets": [],
        "transfers": [],
        "transfer_count": 0,
        "wallets_traced": 0,
        "signatures_walked": 0,
        "signatures_walked_this_run": 0,
        "transactions_fetched": 0,
        "transactions_fetched_this_run": 0,
        "transactions_skipped_failed": 0,
        "transactions_fetch_failed": 0,
        "transfers_skipped_unverified": 0,
        "instructions_unparsed": 0,
        "derivation": None,
        "creation_signature": None,
        "observed_at_utc": _now_iso(),
        "retrieved_from": None,
        "error": None,
    }


def validate_transfer_trace_record(record, mint: str) -> bool:
    """True when ``record`` is a structurally usable trace record.

    A usable record names the mint, carries a known status, a
    target list, and a transfer list. This validates both the
    raw walk record and the normalized report form
    (``report["transfer_trace"]``): both carry the same fields.
    Freshness and completeness are NOT checked here — they are
    the reuse/resume decision in :func:`resolve_transfer_trace`.
    """
    if not isinstance(record, dict):
        return False
    if record.get("mint") != mint:
        return False
    if record.get("status") not in STATUSES:
        return False
    if not isinstance(record.get("targets"), list):
        return False
    if not isinstance(record.get("transfers"), list):
        return False
    for target in record.get("targets") or []:
        if not isinstance(target, dict):
            return False
        if not isinstance(target.get("wallet"), str):
            return False
        if not target.get("wallet"):
            return False
    return True


def validate_completed_transfer_trace_record(record, mint: str) -> bool:
    """True when ``record`` is a completed trace record for ``mint``.

    A completed record is structurally usable, carries status
    "complete", and every target's window is complete (the
    beginning of that wallet's history was reached). Anything
    else — wrong mint, wrong status, an incomplete window — is
    not reusable as complete and must be resumed, never trusted
    as a full history.
    """
    if not validate_transfer_trace_record(record, mint):
        return False
    if record.get("status") != "complete":
        return False
    targets = record.get("targets") or []
    if not targets:
        return False
    return all(
        isinstance(target, dict)
        and target.get("window_complete") is True
        for target in targets
    )


def _balance_map(tx: dict) -> dict[str, dict]:
    """Token-account address -> {"mint", "owner"} for a transaction.

    From ``meta.preTokenBalances`` + ``meta.postTokenBalances``:
    each entry names its account by index into the full account
    table (:func:`resolve_account_keys`, static keys + loaded
    addresses). Post balances override pre balances for the same
    account — the owner is the same either way; the post balance
    is the account's state after the transaction. Entries
    without a usable index or address are skipped, never guessed.
    """
    try:
        keys = resolve_account_keys(tx)
    except Exception:  # noqa: BLE001 - malformed tx, not a crash
        return {}
    balances: dict[str, dict] = {}
    meta = tx.get("meta") or {}
    for field in ("preTokenBalances", "postTokenBalances"):
        for entry in meta.get(field) or []:
            if not isinstance(entry, dict):
                continue
            index = entry.get("accountIndex")
            if not isinstance(index, int) or isinstance(index, bool):
                continue
            if index < 0 or index >= len(keys):
                continue
            address = keys[index]
            if not isinstance(address, str) or not address:
                continue
            balances[address] = {
                "mint": entry.get("mint"),
                "owner": entry.get("owner"),
            }
    return balances


def _instruction_stream(tx: dict):
    """(index, instruction) for every instruction in a transaction.

    Top-level instructions first (index ``"0"``, ``"1"``, ...),
    then inner instructions (index ``"<top>.<inner>"`` — the
    top-level instruction they belong to, then their position
    within it). A transfer inside a swap or a bundled buy is an
    inner instruction; scanning only the top level would miss it.
    Malformed entries are skipped, never guessed.
    """
    message = (tx.get("transaction") or {}).get("message") or {}
    for index, instruction in enumerate(message.get("instructions") or []):
        if isinstance(instruction, dict):
            yield str(index), instruction
    meta = tx.get("meta") or {}
    for group in meta.get("innerInstructions") or []:
        if not isinstance(group, dict):
            continue
        top = group.get("index")
        for inner, instruction in enumerate(
            group.get("instructions") or []
        ):
            if isinstance(instruction, dict):
                yield f"{top}.{inner}", instruction


def decode_token_transfers(tx, mint: str, traced_wallets) -> tuple:
    """Decode a transaction's transfers of ``mint`` for traced wallets.

    ``traced_wallets`` maps each traced wallet to its known
    token-account addresses for this mint (from
    ``getTokenAccountsByOwner`` plus the creator record's first
    purchase account). Returns ``(transfers, stats)``.

    Rules (a decoding error never silently misattributes a
    transfer):

    - Only instructions on the SPL Token or Token-2022 program
      are decoded; every other program is ignored.
    - ``transferChecked`` / ``transferCheckedWithFee`` carry
      their mint in the instruction: accepted only when it equals
      ``mint``. A different mint is counted as wrong-mint and
      ignored — never attributed to this token.
    - ``transfer`` carries NO mint in the instruction: the mint
      is established from the transaction's token balances (the
      source account's mint, else the destination's). When
      neither side's mint can be established from the balances,
      the transfer is skipped as unverifiable and counted —
      never attributed on a guess.
    - A transfer is reported only when a traced wallet is on one
      side of it: the source or destination token account is one
      of the wallet's known accounts, or the balances name the
      wallet as that account's owner. A transfer between two
      untraced accounts in a transaction a traced wallet merely
      participates in is not the traced wallet's transfer.
    - A failed transaction (``meta.err``) carries no transfers:
      it decodes to nothing.
    - The counterparty owner comes from the transaction's token
      balances. When the balances do not name the counterparty
      account's owner, the transfer still reports the
      counterparty token-account address with the owner not
      established — never a token-account address presented as a
      wallet.
    - One transfer event per instruction, however many traced
      wallets it touches: ``traced`` maps each involved wallet
      to its direction (``"in"`` / ``"out"`` / ``"self"`` when
      both sides belong to the same wallet). A transfer between
      two traced wallets is ONE event with two entries in
      ``traced``, not two transfers.

    ``stats`` carries ``instructions_examined``,
    ``instructions_unparsed`` (token-program instructions that
    arrived without parsed data — ignored, never decoded from
    raw bytes), ``transfers_skipped_unverified`` and
    ``transfers_wrong_mint``. Never raises on a malformed
    transaction: a bad shape decodes to no transfers.
    """
    stats = {
        "instructions_examined": 0,
        "instructions_unparsed": 0,
        "transfers_skipped_unverified": 0,
        "transfers_wrong_mint": 0,
    }
    transfers: list[dict] = []
    if not isinstance(tx, dict) or not isinstance(mint, str):
        return transfers, stats
    if (tx.get("meta") or {}).get("err") is not None:
        return transfers, stats
    if not isinstance(traced_wallets, dict) or not traced_wallets:
        return transfers, stats
    signatures = (tx.get("transaction") or {}).get("signatures") or []
    signature = (
        signatures[0]
        if signatures and isinstance(signatures[0], str) else None
    )
    slot = tx.get("slot")
    block_time = _iso_from_unix(tx.get("blockTime"))
    block_time_unix = (
        tx.get("blockTime")
        if isinstance(tx.get("blockTime"), int) else None
    )
    balances = _balance_map(tx)
    for index, instruction in _instruction_stream(tx):
        program = instruction.get("programId") or instruction.get(
            "program"
        )
        if program not in TOKEN_PROGRAM_IDS:
            continue
        stats["instructions_examined"] += 1
        parsed = instruction.get("parsed")
        if not isinstance(parsed, dict):
            # Raw (unparsed) token-program instruction: ignored,
            # never decoded from raw bytes — a transfer decoded
            # from bytes we did not verify would be a guess.
            stats["instructions_unparsed"] += 1
            continue
        kind = parsed.get("type")
        info = parsed.get("info") or {}
        if not isinstance(info, dict):
            stats["transfers_skipped_unverified"] += 1
            continue
        if kind in ("transferChecked", "transferCheckedWithFee"):
            if info.get("mint") != mint:
                stats["transfers_wrong_mint"] += 1
                continue
            token_amount = info.get("tokenAmount") or {}
            try:
                amount_raw = int(token_amount.get("amount"))
            except (TypeError, ValueError):
                stats["transfers_skipped_unverified"] += 1
                continue
        elif kind == "transfer":
            # No mint in the instruction: establish it from the
            # transaction's token balances.
            source_mint = balances.get(
                info.get("source") or "", {}
            ).get("mint")
            dest_mint = balances.get(
                info.get("destination") or "", {}
            ).get("mint")
            if source_mint == mint or dest_mint == mint:
                pass
            elif source_mint is None and dest_mint is None:
                stats["transfers_skipped_unverified"] += 1
                continue
            else:
                stats["transfers_wrong_mint"] += 1
                continue
            try:
                amount_raw = int(info.get("amount"))
            except (TypeError, ValueError):
                stats["transfers_skipped_unverified"] += 1
                continue
        else:
            # Not a transfer (initializeAccount, closeAccount,
            # approve, mintTo, ...): ignored, not a skip.
            continue
        source = info.get("source")
        destination = info.get("destination")
        if not isinstance(source, str) or not source:
            stats["transfers_skipped_unverified"] += 1
            continue
        if not isinstance(destination, str) or not destination:
            stats["transfers_skipped_unverified"] += 1
            continue
        if amount_raw < 0:
            stats["transfers_skipped_unverified"] += 1
            continue
        source_owner = balances.get(source, {}).get("owner")
        dest_owner = balances.get(destination, {}).get("owner")
        traced: dict[str, str] = {}
        for wallet, accounts in traced_wallets.items():
            if not isinstance(wallet, str) or not wallet:
                continue
            known = accounts if isinstance(accounts, set) else set(
                accounts or []
            )
            source_in = source in known or source_owner == wallet
            dest_in = destination in known or dest_owner == wallet
            if source_in and dest_in:
                traced[wallet] = "self"
            elif source_in:
                traced[wallet] = "out"
            elif dest_in:
                traced[wallet] = "in"
        if not traced:
            continue
        transfers.append({
            "signature": signature,
            "instruction_index": index,
            "instruction_type": kind,
            "slot": slot if isinstance(slot, int) else None,
            "block_time": block_time,
            "block_time_unix": block_time_unix,
            "amount_raw": amount_raw,
            "source_token_account": source,
            "destination_token_account": destination,
            "source_owner": (
                source_owner if isinstance(source_owner, str) else None
            ),
            "source_owner_established": isinstance(source_owner, str)
            and bool(source_owner),
            "destination_owner": (
                dest_owner if isinstance(dest_owner, str) else None
            ),
            "destination_owner_established": isinstance(
                dest_owner, str
            ) and bool(dest_owner),
            "traced": traced,
        })
    return transfers, stats


def _creation_signers(tx: dict, mint: str) -> list[str]:
    """The signers of a creation transaction, minus the mint itself.

    In ``jsonParsed`` encoding the account keys carry an explicit
    ``signer`` flag; in raw encoding the first
    ``numRequiredSignatures`` keys sign. The mint keypair signs
    its own creation (a pump.fun mint is a fresh keypair) and is
    not a wallet, so it is excluded. Never raises: a malformed
    transaction yields no signers.
    """
    if not isinstance(tx, dict):
        return []
    message = (tx.get("transaction") or {}).get("message") or {}
    keys = message.get("accountKeys") or []
    signers: list[str] = []
    parsed_keys = [
        key for key in keys
        if isinstance(key, dict) and isinstance(key.get("pubkey"), str)
    ]
    if parsed_keys and len(parsed_keys) == len(keys):
        signers = [
            key["pubkey"] for key in keys if key.get("signer") is True
        ]
    else:
        try:
            keys = resolve_account_keys(tx)
        except Exception:  # noqa: BLE001 - malformed tx, not a crash
            return []
        header = message.get("header") or {}
        required = header.get("numRequiredSignatures")
        if isinstance(required, int) and required > 0:
            signers = keys[:required]
        else:
            signers = keys[:1]
    seen: list[str] = []
    for signer in signers:
        if not isinstance(signer, str) or not signer:
            continue
        if signer == mint:
            continue
        if signer not in seen:
            seen.append(signer)
    return seen


def _derive_targets(rpc, mint: str, creator_record: dict) -> tuple:
    """Derive trace targets from the investigation's own records.

    Returns ``(targets, derivation, creation_signature)`` where
    targets is a list of ``_blank_target`` dicts: the creator
    wallet first (role ``"creator"``), then the other signers of
    the creation transaction (role
    ``"creation_transaction_signer"``). When the creation
    transaction cannot be read, the creator alone is traced and
    the derivation says so — the other participants are not
    established, never guessed. When the creator record is not
    complete, there are no targets: ``([], reason, None)``.
    """
    if not isinstance(creator_record, dict):
        return [], (
            "no transfer trace ran in this check: no creator "
            "record was collected, so no trace targets exist"
        ), None
    if creator_record.get("status") != "complete":
        return [], (
            "no transfer trace ran in this check: the creator "
            "wallet is not identified "
            f"({creator_record.get('status') or 'no creator record'}), "
            "so no trace targets exist"
        ), None
    creator = creator_record.get("creator")
    if not isinstance(creator, str) or not creator:
        return [], (
            "no transfer trace ran in this check: the creator "
            "record names no creator wallet, so no trace targets "
            "exist"
        ), None
    creation_signature = creator_record.get("creation_signature")
    targets = [_blank_target(creator, role="creator")]
    first_account = creator_record.get("first_purchase_token_account")
    if isinstance(first_account, str) and first_account:
        targets[0]["token_accounts"] = [first_account]
    if not isinstance(creation_signature, str) or not creation_signature:
        return targets, (
            "trace targets: the creator wallet only — the creator "
            "record carries no creation signature, so the other "
            "creation-transaction participants are not established"
        ), None
    get_transaction = getattr(rpc, "get_transaction", None)
    if not callable(get_transaction):
        return targets, (
            "trace targets: the creator wallet only — the RPC "
            "client has no get_transaction method, so the "
            "creation transaction could not be read and the other "
            "creation-transaction participants are not established"
        ), creation_signature
    try:
        tx = get_transaction(creation_signature)
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        return targets, (
            "trace targets: the creator wallet only — the "
            "creation transaction could not be read "
            f"({str(exc) or exc.__class__.__name__}), so the other "
            "creation-transaction participants are not established"
        ), creation_signature
    signers = _creation_signers(tx, mint)
    others = [wallet for wallet in signers if wallet != creator]
    for wallet in others:
        targets.append(
            _blank_target(wallet, role="creation_transaction_signer")
        )
    if others:
        derivation = (
            f"trace targets derived from the creation transaction "
            f"`{creation_signature}`: the creator wallet plus "
            f"{len(others)} other signer(s) of the creation "
            "transaction"
        )
    else:
        derivation = (
            f"trace targets derived from the creation transaction "
            f"`{creation_signature}`: the creator wallet only — no "
            "other signer was found in the creation transaction"
        )
    return targets, derivation, creation_signature


def _refresh_token_accounts(rpc, mint: str, target: dict) -> None:
    """Refresh one target's known token-account set (best-effort).

    One ``getTokenAccountsByOwner`` read per wallet per run that
    walks it. The set only grows (union): an account that held
    this token once stays known even after it is closed — its
    historical transfers must still be recognised. A failed read
    leaves the stored set untouched and records the error on the
    target; detection then falls back to the transaction
    balances' owner fields. Never raises.
    """
    get_accounts = getattr(rpc, "get_token_accounts_by_owner", None)
    if not callable(get_accounts):
        target["token_accounts_error"] = (
            "the RPC client has no getTokenAccountsByOwner method"
        )
        return
    try:
        result = get_accounts(target["wallet"], mint)
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        target["token_accounts_error"] = (
            "token-accounts lookup failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
        return
    if not isinstance(result, dict):
        target["token_accounts_error"] = (
            "token-accounts lookup returned nothing"
        )
        return
    known = set(target.get("token_accounts") or [])
    for entry in result.get("accounts") or []:
        if isinstance(entry, dict) and isinstance(
            entry.get("address"), str
        ):
            known.add(entry["address"])
    target["token_accounts"] = sorted(known)
    target["token_accounts_error"] = None


def _walk_wallet(
    rpc,
    mint: str,
    target: dict,
    transfers_by_key: dict,
    *,
    max_signatures: int,
    pace_s: float,
    tx_pace_s: float,
    stats: dict,
) -> None:
    """Walk one wallet's signatures, decoding JOB transfers.

    Mutates ``target`` (window, counts, status) and merges newly
    decoded transfer events into ``transfers_by_key`` (keyed by
    ``(signature, instruction_index)`` so a resumed walk never
    double-counts). ``stats`` accumulates the run's decoding
    counters onto the record. Never raises for RPC failures: a
    signature-page failure marks the wallet failed with the
    reason; a single transaction-fetch failure is counted and
    the walk continues.

    Phase A (catch-up, only when the wallet already has a
    window): signatures newer than ``window_newest_signature``
    (``until``), so a stale complete record is refreshed without
    re-walking its history. Phase B (resume): signatures older
    than ``window_oldest_signature`` (``before``), back to the
    beginning of the wallet's history — a short page (fewer than
    1,000 entries) or an empty page is the true beginning. Both
    phases share the per-run signature budget; hitting it leaves
    the window BOUNDED (``window_complete`` False) for a later
    run to resume. Failed transactions (``err`` set on the
    signature entry) are skipped without a fetch — a failed
    transaction carries no transfers.
    """
    get_signatures = getattr(rpc, "get_signatures_for_address", None)
    get_transaction = getattr(rpc, "get_transaction", None)
    if not callable(get_signatures) or not callable(get_transaction):
        target["status"] = "failed"
        target["error"] = (
            "the RPC client has no getSignaturesForAddress or "
            "get_transaction method"
        )
        return
    traced_wallets = {
        target["wallet"]: set(target.get("token_accounts") or [])
    }
    examined = 0
    pages_this_run = 0
    fetched_this_run = 0
    catch_up_examined = 0
    newest_seen_this_run: dict | None = None
    oldest_seen_this_run: dict | None = None

    def process(entry) -> bool:
        """Examine one signature entry; False when the budget ends."""
        nonlocal examined, fetched_this_run
        nonlocal newest_seen_this_run, oldest_seen_this_run
        if examined >= max_signatures:
            return False
        if not isinstance(entry, dict) or not entry.get("signature"):
            target["status"] = "failed"
            target["error"] = (
                "getSignaturesForAddress returned an entry "
                "without a signature"
            )
            return False
        examined += 1
        signature = entry["signature"]
        block_time = _iso_from_unix(entry.get("blockTime"))
        seen = {
            "signature": signature,
            "block_time": block_time,
            "block_time_unix": (
                entry.get("blockTime")
                if isinstance(entry.get("blockTime"), int) else None
            ),
        }
        if newest_seen_this_run is None:
            newest_seen_this_run = seen
        oldest_seen_this_run = seen
        if entry.get("err") is not None:
            target["transactions_skipped_failed"] += 1
            stats["transactions_skipped_failed"] += 1
            return True
        if tx_pace_s > 0 and fetched_this_run > 0:
            time.sleep(tx_pace_s)
        try:
            tx = get_transaction(signature)
        except Exception:  # noqa: BLE001 - one bad fetch, not a crash
            target["transactions_fetch_failed"] += 1
            stats["transactions_fetch_failed"] += 1
            return True
        fetched_this_run += 1
        decoded, decode_stats = decode_token_transfers(
            tx, mint, traced_wallets
        )
        stats["transfers_skipped_unverified"] += decode_stats[
            "transfers_skipped_unverified"
        ]
        stats["instructions_unparsed"] += decode_stats[
            "instructions_unparsed"
        ]
        for event in decoded:
            key = (event["signature"], event["instruction_index"])
            transfers_by_key[key] = event
        return True

    # Phase A: catch-up — only when a window already exists.
    had_window = target.get("window_newest_signature") is not None
    catch_up_done = not had_window
    if had_window:
        until = target["window_newest_signature"]
        before: str | None = None
        while examined < max_signatures:
            if pace_s > 0 and pages_this_run > 0:
                time.sleep(pace_s)
            try:
                page = get_signatures(
                    target["wallet"], limit=PAGE_LIMIT,
                    before=before, until=until,
                )
            except Exception as exc:  # noqa: BLE001 - page failure
                target["status"] = "failed"
                target["error"] = (
                    "signature walk failed: "
                    f"{str(exc) or exc.__class__.__name__}"
                )
                break
            if not isinstance(page, list):
                target["status"] = "failed"
                target["error"] = (
                    "getSignaturesForAddress returned a non-list page"
                )
                break
            pages_this_run += 1
            if not page:
                catch_up_done = True
                break
            page_complete = True
            for entry in page:
                if not process(entry):
                    page_complete = False
                    break
                if target.get("status") == "failed":
                    page_complete = False
                    break
            catch_up_examined = examined
            if target.get("status") == "failed":
                break
            if not page_complete:
                break
            if len(page) < PAGE_LIMIT:
                catch_up_done = True
                break
            before = page[-1].get("signature")
    # Phase B: resume backwards — unless the beginning was
    # already reached AND the catch-up completed (a complete
    # window only needs its newer end refreshed).
    if (
        target.get("window_complete")
        and catch_up_done
        and target.get("status") != "failed"
    ):
        pass
    elif target.get("status") != "failed":
        before = target.get("window_oldest_signature")
        while examined < max_signatures:
            if pace_s > 0 and pages_this_run > 0:
                time.sleep(pace_s)
            try:
                page = get_signatures(
                    target["wallet"], limit=PAGE_LIMIT, before=before,
                )
            except Exception as exc:  # noqa: BLE001 - page failure
                target["status"] = "failed"
                target["error"] = (
                    "signature walk failed: "
                    f"{str(exc) or exc.__class__.__name__}"
                )
                break
            if not isinstance(page, list):
                target["status"] = "failed"
                target["error"] = (
                    "getSignaturesForAddress returned a non-list page"
                )
                break
            pages_this_run += 1
            if not page:
                # No more signatures: the beginning was reached
                # (or the wallet has no signatures at all).
                target["window_complete"] = True
                break
            page_complete = True
            for entry in page:
                if not process(entry):
                    page_complete = False
                    break
                if target.get("status") == "failed":
                    page_complete = False
                    break
            if target.get("status") == "failed":
                break
            if not page_complete:
                break
            if len(page) < PAGE_LIMIT:
                # Short page: the true beginning of the wallet's
                # history — there are no earlier signatures.
                target["window_complete"] = True
                break
            before = page[-1].get("signature")
    # Window bookkeeping. Signatures are examined newest-first,
    # so the first signature seen this run is the newest of the
    # run. On a fresh walk it is the newest overall; on a resumed
    # walk it is newer than the old window only when the catch-up
    # examined anything (phase A walks signatures newer than the
    # old newest). The last signature seen this run is the oldest
    # examined this run — the resume cursor.
    if newest_seen_this_run is not None:
        if not had_window or catch_up_examined > 0:
            target["window_newest_signature"] = newest_seen_this_run[
                "signature"
            ]
            target["window_newest"] = newest_seen_this_run["block_time"]
    if oldest_seen_this_run is not None:
        target["window_oldest_signature"] = oldest_seen_this_run[
            "signature"
        ]
        target["window_oldest"] = oldest_seen_this_run["block_time"]
    target["signatures_walked"] = int(
        target.get("signatures_walked") or 0
    ) + examined
    target["signatures_walked_this_run"] = examined
    target["transactions_fetched"] = int(
        target.get("transactions_fetched") or 0
    ) + fetched_this_run
    target["transactions_fetched_this_run"] = fetched_this_run
    target["pages_walked"] = int(
        target.get("pages_walked") or 0
    ) + pages_this_run
    target["pages_walked_this_run"] = pages_this_run
    if target.get("status") != "failed":
        target["status"] = (
            "complete" if target.get("window_complete") else "incomplete"
        )
        target["error"] = None


def resolve_transfer_trace(
    rpc,
    mint: str,
    *,
    checkpoint_dir: str | Path | None = None,
    prior_trace_record: dict | None = None,
    creator_record: dict | None = None,
    max_signatures: int = TRACE_PER_WALLET_SIGNATURE_BUDGET,
    max_signatures_total: int | None = None,
    pace_s: float = PACE_S,
    tx_pace_s: float = TX_PACE_S,
) -> dict:
    """Resolve a mint's observed direct token transfers.

    Never raises for RPC failures: a lookup failure, an
    incomplete walk, or an unidentifiable target is returned as
    a record with the status and reason stated, so the report
    renders UNKNOWN instead of crashing. Raises ValueError only
    for a bad mint argument (a usage error).

    ``prior_trace_record`` is a trace record from a stored
    investigation (the durable path — Postgres). When valid AND
    complete AND observed within 24 hours it is reused with
    zero RPC calls. Otherwise the walk resumes: from the
    checkpoint file when one exists, else from the prior record
    (complete-but-stale records refresh incrementally via
    ``until``; incomplete records resume from their cursor via
    ``before``), else from a fresh derivation of the trace
    targets. The checkpoint is ephemeral container storage
    (wiped on every deploy); the stored record is what survives
    a deploy, so a creator-scale walk that cannot complete in
    one run still progresses across deploys.

    ``creator_record`` is the completed creator record for this
    investigation: the trace targets are derived from it (the
    creator wallet plus the other signers of the creation
    transaction). Without a completed creator record there are
    no targets and the trace is "not_attempted" with the reason.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    if (
        not isinstance(max_signatures, int)
        or isinstance(max_signatures, bool)
        or max_signatures < 1
    ):
        raise ValueError("max_signatures must be a positive integer")
    if max_signatures_total is not None and (
        not isinstance(max_signatures_total, int)
        or isinstance(max_signatures_total, bool)
        or max_signatures_total < 1
    ):
        raise ValueError(
            "max_signatures_total must be a positive integer")
    get_signatures = getattr(rpc, "get_signatures_for_address", None)
    get_transaction = getattr(rpc, "get_transaction", None)
    # Reuse: a valid, fresh, completed prior record costs zero
    # calls. The per-target this-run counters are zeroed so the
    # record states what THIS run did (nothing).
    if (
        prior_trace_record is not None
        and validate_completed_transfer_trace_record(
            prior_trace_record, mint
        )
        and _is_fresh(prior_trace_record)
    ):
        record = json.loads(json.dumps(prior_trace_record))
        record["retrieved_from"] = "prior_investigation_record"
        for target in record.get("targets") or []:
            target["signatures_walked_this_run"] = 0
            target["transactions_fetched_this_run"] = 0
            target["pages_walked_this_run"] = 0
        record["signatures_walked_this_run"] = 0
        record["transactions_fetched_this_run"] = 0
        return record
    if not callable(get_signatures) or not callable(get_transaction):
        record = _blank_record(mint, status="not_attempted")
        record["error"] = (
            "no transfer trace ran in this check: the RPC client "
            "has no getSignaturesForAddress or get_transaction method"
        )
        return record
    if prior_trace_record is not None:
        logger.warning(json.dumps({
            "event": "transfer_trace_prior_record_invalid_or_stale",
            "mint": mint,
        }))
    checkpoint_path = (
        _checkpoint_path(checkpoint_dir, mint)
        if checkpoint_dir is not None else None
    )
    checkpoint = (
        _load_trace_checkpoint(checkpoint_path, mint)
        if checkpoint_path is not None else None
    )
    if (
        checkpoint is not None
        and checkpoint.get("status") == "complete"
        and validate_completed_transfer_trace_record(checkpoint, mint)
        and _is_fresh(checkpoint)
    ):
        record = json.loads(json.dumps(checkpoint))
        record["retrieved_from"] = "checkpoint"
        for target in record.get("targets") or []:
            target["signatures_walked_this_run"] = 0
            target["transactions_fetched_this_run"] = 0
            target["pages_walked_this_run"] = 0
        record["signatures_walked_this_run"] = 0
        record["transactions_fetched_this_run"] = 0
        return record
    # Resume state: the checkpoint when it carries a usable
    # walk (complete-but-stale or incomplete), else the prior
    # record when it carries one. A failed or unattempted prior
    # record carries no walk to resume — fresh derivation.
    resume_from: dict | None = None
    if checkpoint is not None and validate_transfer_trace_record(
        checkpoint, mint
    ) and checkpoint.get("status") in ("complete", "incomplete"):
        resume_from = checkpoint
    elif prior_trace_record is not None and validate_transfer_trace_record(
        prior_trace_record, mint
    ) and prior_trace_record.get("status") in ("complete", "incomplete"):
        resume_from = prior_trace_record
    if resume_from is not None:
        record = json.loads(json.dumps(resume_from))
        record["retrieved_from"] = "live_walk"
        record["observed_at_utc"] = _now_iso()
        for target in record.get("targets") or []:
            target["signatures_walked_this_run"] = 0
            target["transactions_fetched_this_run"] = 0
            target["pages_walked_this_run"] = 0
            target["status"] = "incomplete"
            target["error"] = None
    else:
        targets, derivation, creation_signature = _derive_targets(
            rpc, mint, creator_record
        )
        if not targets:
            record = _blank_record(mint, status="not_attempted")
            record["error"] = derivation
            record["derivation"] = derivation
            return record
        record = _blank_record(mint, status="incomplete")
        record["targets"] = targets
        record["derivation"] = derivation
        record["creation_signature"] = creation_signature
        record["retrieved_from"] = "live_walk"
    # Transfers found so far, keyed so a resumed walk never
    # double-counts an event.
    transfers_by_key: dict = {}
    for event in record.get("transfers") or []:
        if not isinstance(event, dict):
            continue
        key = (event.get("signature"), event.get("instruction_index"))
        if key[0]:
            transfers_by_key[key] = event
    stats = {
        "transactions_skipped_failed": int(
            record.get("transactions_skipped_failed") or 0
        ),
        "transactions_fetch_failed": int(
            record.get("transactions_fetch_failed") or 0
        ),
        "transfers_skipped_unverified": int(
            record.get("transfers_skipped_unverified") or 0
        ),
        "instructions_unparsed": int(
            record.get("instructions_unparsed") or 0
        ),
    }
    # Shared total across ALL traced wallets: the per-wallet cap
    # alone is unbounded in total (creator + every other signer
    # of the creation transaction, each fetching a transaction
    # per signature). Targets beyond the total stay incomplete
    # with their window preserved; they are not refreshed or
    # walked this run.
    total_remaining = max_signatures_total
    for target in record.get("targets") or []:
        if total_remaining is not None and total_remaining <= 0:
            target["status"] = "incomplete"
            target["error"] = (
                "transfer-trace walk incomplete: the shared "
                f"{max_signatures_total}-signature per-run budget "
                "across all traced wallets was exhausted before "
                "this wallet was walked; it resumes in a later "
                "investigation"
            )
            continue
        _refresh_token_accounts(rpc, mint, target)
        wallet_cap = max_signatures
        if total_remaining is not None:
            wallet_cap = min(wallet_cap, total_remaining)
        _walk_wallet(
            rpc, mint, target, transfers_by_key,
            max_signatures=wallet_cap,
            pace_s=pace_s,
            tx_pace_s=tx_pace_s,
            stats=stats,
        )
        if total_remaining is not None:
            total_remaining -= int(
                target.get("signatures_walked_this_run") or 0)
    # Recompute the per-wallet transfer counts from the merged
    # events (one event between two traced wallets counts for
    # both wallets' windows, once in the record's transfer list).
    for target in record.get("targets") or []:
        wallet = target.get("wallet")
        target["transfers_found"] = sum(
            1 for event in transfers_by_key.values()
            if isinstance(event, dict)
            and isinstance(event.get("traced"), dict)
            and wallet in event["traced"]
        )
    transfers = sorted(
        transfers_by_key.values(),
        key=lambda event: (
            -(
                event.get("block_time_unix")
                if isinstance(event.get("block_time_unix"), int)
                else 0
            ),
            -(
                event.get("slot")
                if isinstance(event.get("slot"), int) else 0
            ),
            str(event.get("signature") or ""),
            str(event.get("instruction_index") or ""),
        ),
    )
    record["transfers"] = transfers
    record["transfer_count"] = len(transfers)
    record["wallets_traced"] = len(record.get("targets") or [])
    record["signatures_walked"] = sum(
        int(target.get("signatures_walked") or 0)
        for target in record.get("targets") or []
    )
    record["signatures_walked_this_run"] = sum(
        int(target.get("signatures_walked_this_run") or 0)
        for target in record.get("targets") or []
    )
    record["transactions_fetched"] = sum(
        int(target.get("transactions_fetched") or 0)
        for target in record.get("targets") or []
    )
    record["transactions_fetched_this_run"] = sum(
        int(target.get("transactions_fetched_this_run") or 0)
        for target in record.get("targets") or []
    )
    record["transactions_skipped_failed"] = stats[
        "transactions_skipped_failed"
    ]
    record["transactions_fetch_failed"] = stats[
        "transactions_fetch_failed"
    ]
    record["transfers_skipped_unverified"] = stats[
        "transfers_skipped_unverified"
    ]
    record["instructions_unparsed"] = stats["instructions_unparsed"]
    targets = record.get("targets") or []
    if not targets:
        record["status"] = "not_attempted"
        record["error"] = record.get("error") or (
            "no transfer trace ran in this check: no trace "
            "targets exist"
        )
    elif all(target.get("status") == "failed" for target in targets):
        record["status"] = "failed"
        record["error"] = "; ".join(
            f"{target.get('wallet', '')[:8]}: "
            f"{target.get('error') or 'walk failed'}"
            for target in targets
        )
    elif all(
        target.get("status") == "complete" for target in targets
    ):
        record["status"] = "complete"
        record["error"] = None
    else:
        record["status"] = "incomplete"
        record["error"] = (
            "transfer-trace walk incomplete: at least one traced "
            "wallet's history was not fully walked in this run "
            "(per-run signature budget); the transfers reported "
            "are the walked windows only — see each wallet's "
            "window"
        )
    record["observed_at_utc"] = _now_iso()
    _save_trace_checkpoint(checkpoint_path, record)
    return record
