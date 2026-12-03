"""PumpSwap ``create_pool`` decoding from Solana block JSON.

Pure stdlib. Used by the Route A one-day Old Faithful test
(1 Oct 2026) to decode PumpSwap pool-creation instructions out of
historical blocks, whether those blocks come from Old Faithful
(Jetstreamer) or, for decoder validation only, from the public RPC
``getBlock`` endpoint.

Verification status (see research/population/old_faithful_one_day_report.md):
- Program id ``pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`` — VERIFIED
  (official pump-fun/pump-public-docs idl/pump_amm.json ``address``).
- ``create_pool`` discriminator = sha256("global:create_pool")[:8]
  = [233, 146, 209, 142, 207, 104, 64, 188] — VERIFIED by direct
  recomputation; matches the value in tailproof-validation part 2.
- Account positions 0=pool, 1=global_config, 2=creator, 3=base_mint,
  4=quote_mint — VERIFIED against the official IDL above.
- ``create_pool`` appears both as a top-level instruction (direct
  calls) and as an inner instruction (CPI from pump.fun ``migrate``);
  both paths are decoded. Bitquery's sample shows CallPath [] (306),
  [1]/[2] etc. for the same method — inner decoding is required.
- Failed transactions are decoded too but flagged ``success=False``:
  a failed ``create_pool`` attempt is NOT a pool creation. The
  Bitquery sample contains 4 such rows (same pool, same slot
  452138753, 4 signatures) — they must be excluded from the frame.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

PUMPSWAP_PROGRAM = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
WSOL_MINT = "So11111111111111111111111111111111111111112"

# sha256("global:create_pool")[:8], recomputed 2 Dec 2026.
CREATE_POOL_DISCRIMINATOR = bytes([233, 146, 209, 142, 207, 104, 64, 188])

# IDL account positions for create_pool (idl/pump_amm.json).
IX_POOL = 0
IX_CREATOR = 2
IX_BASE_MINT = 3
IX_QUOTE_MINT = 4

_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {c: i for i, c in enumerate(_B58_ALPHABET)}


def b58decode(s: str) -> bytes:
    """Decode a base58 string (no external dependency)."""
    n = 0
    for c in s:
        n = n * 58 + _B58_INDEX[c]
    pad = 0
    for c in s:
        if c == "1":
            pad += 1
        else:
            break
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\x00" * pad + raw


def anchor_discriminator(instruction_name: str) -> bytes:
    """Anchor instruction discriminator: sha256("global:<name>")[:8]."""
    return hashlib.sha256(f"global:{instruction_name}".encode()).digest()[:8]


@dataclass
class CreatePoolRecord:
    """One decoded PumpSwap ``create_pool`` instruction."""

    slot: int
    block_time: int | None
    signature: str
    tx_index: int
    success: bool
    # e.g. "2" (top-level instruction 2) or "2.0" (inner 0 of top-level 2)
    path: str
    pool: str
    base_mint: str
    quote_mint: str
    creator: str
    pool_index: int | None = None
    base_amount_in: int | None = None
    quote_amount_in: int | None = None
    coin_creator: str | None = None
    data_len: int = 0


def _decode_instruction_data(data: bytes) -> dict:
    """Decode create_pool args after the 8-byte discriminator.

    Layout (IDL): index u16, base_amount_in u64, quote_amount_in u64,
    coin_creator pubkey (32 bytes), then newer optional fields
    (is_mayhem_mode, is_cashback_coin, ...). Only the fixed prefix
    is decoded; the trailing fields vary by program version.
    """
    out: dict = {}
    if len(data) >= 10:
        out["pool_index"] = int.from_bytes(data[8:10], "little")
    if len(data) >= 18:
        out["base_amount_in"] = int.from_bytes(data[10:18], "little")
    if len(data) >= 26:
        out["quote_amount_in"] = int.from_bytes(data[18:26], "little")
    if len(data) >= 58:
        # coin_creator pubkey is raw bytes; encode as base58 for output.
        out["coin_creator"] = _b58encode(data[26:58])
    return out


def _b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58_ALPHABET[r] + out
    pad = 0
    for b in raw:
        if b == 0:
            pad += 1
        else:
            break
    return "1" * pad + (out or "")


def _full_account_keys(message: dict, meta: dict) -> list[str]:
    """Static keys + loaded writable + loaded readonly, in order.

    This is the order Solana uses to resolve instruction account
    indexes in versioned transactions (json encoding exposes the
    loaded addresses under ``meta.loadedAddresses``).
    """
    keys = list(message.get("accountKeys", []))
    loaded = meta.get("loadedAddresses") or {}
    keys.extend(loaded.get("writable") or [])
    keys.extend(loaded.get("readonly") or [])
    return keys


def decode_transaction(
    tx: dict, *, slot: int, block_time: int | None, tx_index: int
) -> list[CreatePoolRecord]:
    """Decode all PumpSwap ``create_pool`` instructions in one tx.

    ``tx`` is one element of a ``getBlock`` (encoding json) result's
    ``transactions`` array. Returns [] when the transaction does not
    touch the PumpSwap program at all (fast path, no decoding).
    """
    message = tx.get("transaction", {}).get("message", {})
    meta = tx.get("meta") or {}
    account_keys = message.get("accountKeys", [])
    loaded = meta.get("loadedAddresses") or {}
    if (
        PUMPSWAP_PROGRAM not in account_keys
        and PUMPSWAP_PROGRAM not in (loaded.get("writable") or [])
        and PUMPSWAP_PROGRAM not in (loaded.get("readonly") or [])
    ):
        return []

    full_keys = _full_account_keys(message, meta)
    signature = tx.get("transaction", {}).get("signatures", [None])[0]
    success = meta.get("err") is None
    records: list[CreatePoolRecord] = []

    def check(program_id_index: int, ix_accounts: list[int],
              data_b58: str, path: str) -> None:
        if program_id_index >= len(full_keys):
            return
        if full_keys[program_id_index] != PUMPSWAP_PROGRAM:
            return
        try:
            data = b58decode(data_b58)
        except (KeyError, ValueError):
            return
        if len(data) < 8 or data[:8] != CREATE_POOL_DISCRIMINATOR:
            return

        def acct(pos: int) -> str:
            if pos < len(ix_accounts):
                idx = ix_accounts[pos]
                if idx < len(full_keys):
                    return full_keys[idx]
            return ""

        args = _decode_instruction_data(data)
        records.append(
            CreatePoolRecord(
                slot=slot,
                block_time=block_time,
                signature=signature or "",
                tx_index=tx_index,
                success=success,
                path=path,
                pool=acct(IX_POOL),
                base_mint=acct(IX_BASE_MINT),
                quote_mint=acct(IX_QUOTE_MINT),
                creator=acct(IX_CREATOR),
                pool_index=args.get("pool_index"),
                base_amount_in=args.get("base_amount_in"),
                quote_amount_in=args.get("quote_amount_in"),
                coin_creator=args.get("coin_creator"),
                data_len=len(data),
            )
        )

    for i, ix in enumerate(message.get("instructions", [])):
        check(
            ix.get("programIdIndex", -1),
            ix.get("accounts", []),
            ix.get("data", ""),
            str(i),
        )
    for inner in meta.get("innerInstructions") or []:
        top = inner.get("index")
        for j, iix in enumerate(inner.get("instructions", [])):
            check(
                iix.get("programIdIndex", -1),
                iix.get("accounts", []),
                iix.get("data", ""),
                f"{top}.{j}",
            )
    return records


def decode_block(block: dict | None, *, slot: int) -> list[CreatePoolRecord]:
    """Decode all PumpSwap ``create_pool`` instructions in one block.

    ``block`` is a ``getBlock`` result (encoding json,
    transactionDetails full). ``None`` (skipped slot / unavailable
    slot) decodes to [] — a skipped slot has no transactions by
    definition, so it cannot contain a pool creation.
    """
    if not block:
        return []
    block_time = block.get("blockTime")
    records: list[CreatePoolRecord] = []
    for tx_index, tx in enumerate(block.get("transactions") or []):
        records.extend(
            decode_transaction(
                tx, slot=slot, block_time=block_time, tx_index=tx_index
            )
        )
    return records
