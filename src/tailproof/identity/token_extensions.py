"""Token-2022 extensions audit (insight-08 read (a)).

Reads a mint account via Solana RPC ``getAccountInfo`` (base64) and
reports the four audited Token-2022 extensions — permanent delegate,
transfer hook, transfer fee, default account state — as present /
absent / unmeasurable, with the source and a UTC timestamp. It also
lists every other extension found on the mint, so the audit never
implies the four are the only extensions that exist.

Wire format (verified against the SPL Token-2022 interface source,
``solana-program/token-2022`` ``interface/src/extension/mod.rs``,
read 2026-12-09, and against live mainnet mints the same day):

- The base mint is 82 bytes. The TLV extension area does NOT start
  at 82: it starts at 166 — ``Account::LEN`` (165) plus the 1-byte
  account-type tag (1 = Mint). Bytes 82..165 are zero padding.
  (JOB's mint account is 418 bytes: 82 base + 83 zero bytes +
  account-type 1 at 165 + a 68-byte metadata-pointer entry +
  a 184-byte token-metadata entry.)
- Each TLV entry is ``type`` u16 LE, ``length`` u16 LE, then
  ``length`` value bytes. A type-0 entry terminates the walk; a
  value running past the end of the data is truncation, recorded
  as unmeasurable rather than read past.
- Extension discriminants (declaration order in ``ExtensionType``):
  0 Uninitialized, 1 TransferFeeConfig, 2 TransferFeeAmount,
  3 MintCloseAuthority, 4 ConfidentialTransferMint,
  5 ConfidentialTransferAccount, 6 DefaultAccountState,
  7 ImmutableOwner, 8 MemoTransfer, 9 TransferHook,
  10 NonTransferable, 11 InterestBearingConfig, 12 CpiGuard,
  13 PermanentDelegate, 14 NonTransferableAccount,
  15 TransferHookAccount, 16 ConfidentialTransferFeeConfig,
  17 ConfidentialTransferFeeAmount, 18 MetadataPointer,
  19 TokenMetadata, 20 GroupPointer, 21 TokenGroup,
  22 GroupMemberPointer, 23 TokenGroupMember, 24 ConfidentialMintBurn,
  25 ScaledUiAmount, 26 Pausable, 27 PausableAccount,
  28 PermissionedBurn.
- Value layouts (``MaybeNull<Address>`` is one 32-byte slot on the
  wire, null = all zeros — pinned by JOB's 64-byte metadata-pointer
  entry, whose first 32 zero bytes the RPC's own ``jsonParsed``
  output maps to ``authority: null``):
  TransferFeeConfig 108 bytes: config authority (32), withdraw
  authority (32), withheld amount u64 (8), older fee (18: epoch u64,
  maximum fee u64, basis points u16), newer fee (18). TransferHook
  64 bytes: authority (32), program id (32). PermanentDelegate
  32 bytes: delegate (32). DefaultAccountState 1 byte: 0
  uninitialized, 1 initialized, 2 frozen. MetadataPointer 64
  bytes: authority (32), metadata address (32). TokenMetadata is
  variable length: update authority (32), mint (32), then
  length-prefixed strings for name, symbol and URI.

A mint on the SPL Token program has no extension mechanism: the
four extensions are reported absent as "not applicable", never as
a zero or a guess. A lookup failure is a record with the status
and reason stated, never a crash — the report renders UNKNOWN.
No verdict is drawn anywhere in this module.
"""

from __future__ import annotations

import base64
import binascii
import logging
import struct
from datetime import datetime, timezone

from ..providers.solana_rpc.client import (
    base58_encode,
    parse_spl_mint_account,
)

logger = logging.getLogger(__name__)

TOKEN_2022_PROGRAM_ID = (
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
)
SPL_TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"

MINT_BASE_LEN = 82
# TLV starts after Account::LEN (165) + the 1-byte account-type tag.
TLV_START = 166
ACCOUNT_TYPE_MINT = 1

EXTENSION_NAMES = {
    0: "uninitialized",
    1: "transfer_fee_config",
    2: "transfer_fee_amount",
    3: "mint_close_authority",
    4: "confidential_transfer_mint",
    5: "confidential_transfer_account",
    6: "default_account_state",
    7: "immutable_owner",
    8: "memo_transfer",
    9: "transfer_hook",
    10: "non_transferable",
    11: "interest_bearing_config",
    12: "cpi_guard",
    13: "permanent_delegate",
    14: "non_transferable_account",
    15: "transfer_hook_account",
    16: "confidential_transfer_fee_config",
    17: "confidential_transfer_fee_amount",
    18: "metadata_pointer",
    19: "token_metadata",
    20: "group_pointer",
    21: "token_group",
    22: "group_member_pointer",
    23: "token_group_member",
    24: "confidential_mint_burn",
    25: "scaled_ui_amount",
    26: "pausable",
    27: "pausable_account",
    28: "permissioned_burn",
}

# The four audited extensions, in the order the fact reports them.
AUDITED_EXTENSIONS = (
    (13, "permanent_delegate"),
    (9, "transfer_hook"),
    (1, "transfer_fee_config"),
    (6, "default_account_state"),
)

_ACCOUNT_STATE_NAMES = {
    0: "uninitialized",
    1: "initialized",
    2: "frozen",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _maybe_pubkey(raw: bytes) -> str | None:
    """A 32-byte address slot: None when all zeros, else base58."""
    if len(raw) != 32:
        return None
    if raw == bytes(32):
        return None
    return base58_encode(raw)


def _parse_fee(value: bytes, offset: int) -> dict:
    """One ``TransferFee`` (18 bytes): epoch, maximum fee, basis points."""
    epoch, maximum_fee = struct.unpack_from("<QQ", value, offset)
    basis_points = struct.unpack_from("<H", value, offset + 16)[0]
    return {
        "epoch": epoch,
        "maximum_fee_raw": maximum_fee,
        "transfer_fee_basis_points": basis_points,
    }


def _parse_extension_details(type_id: int, value: bytes) -> dict | None:
    """Parsed details for a known extension value, else None.

    A length that does not match the fixed size for a known type is
    not parsed: the entry is reported with its length and no
    details, never with fields read at wrong offsets.
    """
    if type_id == 1:  # TransferFeeConfig, 108 bytes
        if len(value) != 108:
            return None
        return {
            "transfer_fee_config_authority": _maybe_pubkey(value[0:32]),
            "withdraw_withheld_authority": _maybe_pubkey(value[32:64]),
            "withheld_amount_raw": struct.unpack_from("<Q", value, 64)[0],
            "older_transfer_fee": _parse_fee(value, 72),
            "newer_transfer_fee": _parse_fee(value, 90),
        }
    if type_id == 9:  # TransferHook, 64 bytes
        if len(value) != 64:
            return None
        return {
            "authority": _maybe_pubkey(value[0:32]),
            "program_id": _maybe_pubkey(value[32:64]),
        }
    if type_id == 13:  # PermanentDelegate, 32 bytes
        if len(value) != 32:
            return None
        return {"delegate": _maybe_pubkey(value[0:32])}
    if type_id == 6:  # DefaultAccountState, 1 byte
        if len(value) != 1:
            return None
        state = value[0]
        return {
            "state": _ACCOUNT_STATE_NAMES.get(state, f"unknown({state})"),
            "state_byte": state,
        }
    if type_id == 18:  # MetadataPointer, 64 bytes
        if len(value) != 64:
            return None
        return {
            "authority": _maybe_pubkey(value[0:32]),
            "metadata_address": _maybe_pubkey(value[32:64]),
        }
    if type_id == 19:  # TokenMetadata, variable length
        if len(value) < 68:
            return None
        details: dict = {
            "update_authority": _maybe_pubkey(value[0:32]),
            "mint": _maybe_pubkey(value[32:64]),
        }
        offset = 64
        strings = []
        for _ in range(3):
            if offset + 4 > len(value):
                details["trailing_bytes_unparsed"] = len(value) - offset
                return details
            (size,) = struct.unpack_from("<I", value, offset)
            offset += 4
            if offset + size > len(value):
                details["trailing_bytes_unparsed"] = len(value) - offset + 4
                return details
            try:
                strings.append(value[offset:offset + size].decode("utf-8"))
            except UnicodeDecodeError:
                strings.append(None)
            offset += size
        details["name"], details["symbol"], details["uri"] = strings
        if offset < len(value):
            # Newer TokenMetadata carries an additional-metadata
            # vector after the URI; older mints end here. Record
            # the remainder as unparsed rather than guessing its
            # shape.
            details["trailing_bytes_unparsed"] = len(value) - offset
        return details
    return None


def parse_mint_extensions(data: bytes, *, owner: str | None) -> dict:
    """Parse a mint account's base fields and TLV extensions.

    ``data`` is the raw mint-account bytes; ``owner`` is the
    account's program id (``None`` when unknown). Returns
    ``{"program", "base", "account_type", "padding_nonzero",
    "extensions", "truncated", "error", "account_length_bytes"}``.
    ``extensions`` lists every TLV entry found, in order, as
    ``{"type", "name", "length", "details"}``. ``base`` is the
    82-byte mint parse (supply, decimals, authorities) or None
    when the data is not a mint account. Never raises for bad
    data: the failure is returned as ``error``.
    """
    result: dict = {
        "program": None,
        "base": None,
        "account_type": None,
        "padding_nonzero": False,
        "extensions": [],
        "truncated": False,
        "error": None,
        "account_length_bytes": len(data),
    }
    if owner == TOKEN_2022_PROGRAM_ID:
        result["program"] = "token-2022"
    elif owner == SPL_TOKEN_PROGRAM_ID:
        result["program"] = "spl-token"
    elif owner is not None:
        result["program"] = f"other:{owner}"
    if len(data) < MINT_BASE_LEN:
        result["error"] = (
            f"mint account data is {len(data)} bytes, expected >= 82"
        )
        return result
    try:
        result["base"] = parse_spl_mint_account(data)
    except ValueError as exc:
        result["error"] = str(exc)
        return result
    if result["program"] != "token-2022":
        # The SPL Token program (and any other owner) defines no
        # extensions: there is no TLV area to walk.
        if len(data) > MINT_BASE_LEN:
            result["error"] = (
                "mint account is longer than the 82-byte base mint "
                f"({len(data)} bytes) but its program defines no "
                "extensions, so the extra bytes are not parsed"
            )
        return result
    if len(data) < TLV_START:
        # A Token-2022 mint with no room for the account-type tag
        # and TLV area carries no extensions.
        return result
    result["account_type"] = data[165]
    if data[MINT_BASE_LEN:165] != bytes(165 - MINT_BASE_LEN):
        result["padding_nonzero"] = True
    offset = TLV_START
    while offset + 4 <= len(data):
        type_id, length = struct.unpack_from("<HH", data, offset)
        if type_id == 0:
            # Uninitialized slot: the TLV walk ends here; the
            # remaining bytes are uninitialized slack.
            break
        value_start = offset + 4
        value_end = value_start + length
        if value_end > len(data):
            result["truncated"] = True
            result["error"] = (
                f"truncated TLV entry at offset {offset}: type "
                f"{type_id} declares {length} value bytes but only "
                f"{len(data) - value_start} remain"
            )
            break
        value = data[value_start:value_end]
        details = _parse_extension_details(type_id, value)
        entry: dict = {
            "type": type_id,
            "name": EXTENSION_NAMES.get(type_id, f"unknown({type_id})"),
            "length": length,
            "details": details,
        }
        if details is None and type_id in EXTENSION_NAMES:
            entry["details_note"] = (
                "value length does not match the expected size for "
                "this extension, so the value is not parsed"
            )
        result["extensions"].append(entry)
        offset = value_end
    return result


def _blank_record(mint: str, *, status: str, observed_at: str) -> dict:
    return {
        "status": status,
        "mint": mint,
        "program": None,
        "program_id": None,
        "supply": None,
        "decimals": None,
        "mint_authority": None,
        "freeze_authority": None,
        "account_length_bytes": None,
        "account_type": None,
        "padding_nonzero": None,
        "extensions": [],
        "audited": {
            name: {
                "present": False,
                "state": "unmeasurable",
                "details": None,
                "reason": "no extensions lookup ran in this check",
            }
            for _, name in AUDITED_EXTENSIONS
        },
        "observed_at_utc": observed_at,
        "source": f"Solana RPC getAccountInfo for {mint}",
        "error": None,
    }


def resolve_token_extensions(
    rpc, mint: str, *, observed_at: str | None = None,
) -> dict:
    """Audit a mint's Token-2022 extensions via ``getAccountInfo``.

    Never raises for RPC failures: a failed lookup, a missing
    account, or unparsable data is returned as a record with the
    status and reason stated, so the report renders UNKNOWN
    instead of crashing. Raises ValueError only for a bad mint
    argument (a usage error). ``rpc`` is a
    :class:`SolanaRpcClient` (or any object with
    ``get_account_info``).
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    observed = observed_at or _now_iso()
    get_account_info = getattr(rpc, "get_account_info", None)
    if rpc is None or not callable(get_account_info):
        record = _blank_record(mint, status="not_attempted", observed_at=observed)
        record["error"] = (
            "no Token-2022 extensions lookup ran in this check: "
            "the RPC client has no get_account_info method"
        )
        for entry in record["audited"].values():
            entry["reason"] = record["error"]
        return record
    try:
        account = rpc.get_account_info(mint)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["error"] = f"getAccountInfo failed: {exc}"
        for entry in record["audited"].values():
            entry["reason"] = record["error"]
        return record
    if not isinstance(account, dict):
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["error"] = (
            "getAccountInfo returned no account for this mint"
        )
        for entry in record["audited"].values():
            entry["reason"] = record["error"]
        return record
    data = account.get("data")
    if not isinstance(data, list) or not data or not isinstance(data[0], str):
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["error"] = (
            "getAccountInfo returned account data in an unexpected shape"
        )
        for entry in record["audited"].values():
            entry["reason"] = record["error"]
        return record
    try:
        raw = base64.b64decode(data[0], validate=True)
    except (ValueError, binascii.Error) as exc:
        record = _blank_record(mint, status="failed", observed_at=observed)
        record["error"] = f"getAccountInfo returned unparsable base64 data: {exc}"
        for entry in record["audited"].values():
            entry["reason"] = record["error"]
        return record
    parsed = parse_mint_extensions(raw, owner=account.get("owner"))
    record = _blank_record(mint, status="complete", observed_at=observed)
    record["program"] = parsed["program"]
    record["program_id"] = account.get("owner")
    record["account_length_bytes"] = parsed["account_length_bytes"]
    record["account_type"] = parsed["account_type"]
    record["padding_nonzero"] = parsed["padding_nonzero"]
    record["extensions"] = parsed["extensions"]
    if parsed["base"] is not None:
        record["supply"] = parsed["base"]["supply"]
        record["decimals"] = parsed["base"]["decimals"]
        record["mint_authority"] = parsed["base"]["mint_authority"]
        record["freeze_authority"] = parsed["base"]["freeze_authority"]
    if parsed["error"] is not None and parsed["base"] is None:
        record["status"] = "failed"
        record["error"] = parsed["error"]
        for entry in record["audited"].values():
            entry["reason"] = parsed["error"]
        return record
    by_type = {entry["type"]: entry for entry in parsed["extensions"]}
    if parsed["program"] is None:
        record["status"] = "failed"
        record["error"] = (
            "getAccountInfo returned no account owner, so the mint "
            "program cannot be established"
        )
        for entry in record["audited"].values():
            entry["reason"] = record["error"]
        return record
    if parsed["program"].startswith("other:"):
        for entry in record["audited"].values():
            entry["state"] = "unmeasurable"
            entry["reason"] = (
                "mint uses program "
                f"{parsed['program'][len('other:'):]} — neither the "
                "SPL Token nor the Token-2022 program"
            )
        if parsed["error"] is not None:
            record["error"] = parsed["error"]
        return record
    if parsed["program"] != "token-2022":
        reason = (
            "mint uses the SPL Token program, which defines no "
            "extensions"
        )
        for _, name in AUDITED_EXTENSIONS:
            record["audited"][name] = {
                "present": False,
                "state": "absent",
                "details": None,
                "reason": reason,
            }
        if parsed["error"] is not None:
            record["error"] = parsed["error"]
        return record
    if parsed["truncated"]:
        record["status"] = "incomplete"
        record["error"] = parsed["error"]
    for type_id, name in AUDITED_EXTENSIONS:
        entry = by_type.get(type_id)
        if entry is None:
            state = (
                "unmeasurable"
                if parsed["truncated"]
                else "absent"
            )
            reason = (
                parsed["error"]
                if parsed["truncated"]
                else (
                    "no entry of this type in the mint's TLV "
                    "extension area"
                )
            )
            record["audited"][name] = {
                "present": False,
                "state": state,
                "details": None,
                "reason": reason,
            }
        else:
            record["audited"][name] = {
                "present": True,
                "state": "present",
                "details": entry["details"],
                "reason": (
                    "value length does not match the expected size, "
                    "so the value is not parsed"
                    if entry["details"] is None
                    else None
                ),
            }
    return record
