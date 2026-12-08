"""Pump.fun ``create`` / ``create_v2`` decoding from Solana block JSON.

Pure stdlib. Follows the ``pumpswap.py`` pattern exactly: discriminator
recomputed from the Anchor sighash, account positions verified against
the public IDL, top-level **and** inner instructions decoded, failed
transactions flagged ``success=False`` (a failed ``create`` is NOT a
creation).

One deliberate deviation from ``pumpswap.py``: ``decode_transaction``
and ``decode_block`` return a ``DecodeOutcome`` (``records`` plus
``failures``) instead of a bare record list. The lane spec requires
unrecognized pump.fun instructions to be counted as decoding failures,
never silently dropped, so the failures must travel alongside the
records in the return.

Verification status
-------------------
- Program id ``6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`` — VERIFIED
  (official pump-fun/pump-public-docs ``idl/pump.json`` ``address``).
- ``create`` discriminator = sha256("global:create")[:8]
  = [24, 30, 200, 40, 5, 28, 7, 119] — VERIFIED by direct recomputation;
  matches Part 2 §1.1, the official IDL (July 2026 pin and current
  main, both read 8 Dec 2026), AllenHark (31 Oct 2026) and SolanaTracker.
- ``create_v2`` discriminator = sha256("global:create_v2")[:8]
  = [214, 144, 76, 236, 95, 139, 49, 180] — VERIFIED the same way.
- Account positions — VERIFIED against the official IDL, both versions:
  ``create``: mint 0, bonding curve 2, user 7 (14 accounts);
  ``create_v2``: mint 0, bonding curve 2, user 5 (16 base accounts).
  The 27 Oct 2026 JOB creation transaction decodes against the
  ``create_v2`` layout at all 16 positions. Account counts are NOT
  hard-coded: ``create_v2`` takes extra remaining accounts for
  non-SOL quote mints (see ``IX_QUOTE_MINT_CREATE_V2``).
- Args — VERIFIED against the official IDL: both instructions take
  ``name`` (string), ``symbol`` (string), ``uri`` (string),
  ``creator`` (pubkey) as a fixed Borsh prefix. ``create_v2`` appends
  ``is_mayhem_mode`` (bool), ``is_cashback_enabled`` (OptionBool),
  and — current main IDL only — EOF-tolerant ``creator_fee_bps``
  (OptionU64) and ``is_holder_reward`` (OptionBool). Only the fixed
  prefix is decoded; trailing args are ignored.
- Quote mint — VERIFIED against the current main IDL's ``create_v2``
  docs: "Remaining accounts select the quote mint (none = SOL):
  ``quote_mint``, ``associated_quote_bonding_curve``,
  ``quote_token_program`` …". So for ``create_v2`` the quote mint is
  the first remaining account (position 16) when present, else WSOL
  (SOL quote). ``create`` has no remaining-accounts mechanism and is
  always SOL-quoted. The ``creator`` recorded is the ``creator``
  argument; on holder-reward coins the curve's creator becomes the
  holder-rewards PDA, but the argument is still the launching wallet
  (stored as the curve's ``tax_exempt_creator`` per the IDL docs).

IDL provenance (fetched 8 Dec 2026, via browser tools, $0)
----------------------------------------------------------
- Primary: official pump-fun/pump-public-docs, ``idl/pump.json``,
  current ``main`` —
  https://github.com/pump-fun/pump-public-docs/blob/main/idl/pump.json
  (raw form fetched the same day; 30,388 rendered lines). The
  ``create``/``create_v2`` discriminators, account layouts and arg
  lists above were read from this copy. It is a moving target
  (``main``); no file-level SHA-256 can be pinned for it, and none is
  claimed here — the browser fetch returns rendered text, not raw
  bytes, so no byte hash was computed in this lane.
- Pinned cross-check: the same file at commit
  ``9c82f61cb711b044a17f770ab8ce9f9bdf78f333`` (repo commit timestamp
  2026-07-16T02:22:27+08:00) —
  https://raw.githubusercontent.com/pump-fun/pump-public-docs/9c82f61cb711b044a17f770ab8ce9f9bdf78f333/idl/pump.json
  — published SHA-256
  ``b90bc471327f671449271d5d1d42354d1fae6f5a06502f5834459a3108138e49``
  (per the independent provenance record SOL-PUMP-PROVENANCE-001.md;
  NOT independently recomputed in this lane, for the reason above).
  The July pin's ``create``/``create_v2`` discriminators and account
  positions are identical to current ``main``; the differences are
  elsewhere (new instructions, two extra EOF-tolerant ``create_v2``
  args). The July pin is therefore a valid cross-check for the fields
  this decoder relies on, but it is NOT the current IDL: re-verify
  before any replay window that starts after a program upgrade.
- Corroboration: AllenHark Solana IDL library (pump.fun IDL, 57
  instructions) and SolanaTracker gRPC guide (``create`` 14 accounts,
  ``create_v2`` 16 accounts, same discriminators and positions).

Decoding-failure semantics
---------------------------
An instruction on the pump.fun program is a failure unless it decodes
as a ``create``/``create_v2`` record. That is the literal lane spec:
any pump.fun instruction whose discriminator is not ``create`` /
``create_v2`` — including known non-creations such as ``buy``,
``sell`` and ``buy_exact_sol_in`` — is recorded as a
``DecodeFailure`` with its discriminator hex, never silently dropped.
The discriminator is preserved on every failure row so the replay can
separately classify genuinely-unknown discriminators (a possible new
creation variant — the case the failure count exists to catch) from
known non-creations. Malformed ``create``/``create_v2`` instructions
(short data, undecodable args, missing mint/bonding-curve account)
are failures too. A transaction that does not touch the pump.fun
program at all decodes to an empty outcome — there is nothing on it
to account for (same fast path as ``pumpswap.py``).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

PUMPFUN_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
WSOL_MINT = "So11111111111111111111111111111111111111112"

# sha256("global:create")[:8] and sha256("global:create_v2")[:8],
# recomputed 8 Dec 2026; see module docstring for the IDL verification.
CREATE_DISCRIMINATOR = bytes([24, 30, 200, 40, 5, 28, 7, 119])
CREATE_V2_DISCRIMINATOR = bytes([214, 144, 76, 236, 95, 139, 49, 180])

# IDL account positions (idl/pump.json, current main, read 8 Dec 2026).
# create:      mint 0, bonding_curve 2, user 7 (14 accounts).
# create_v2:   mint 0, bonding_curve 2, user 5 (16 base accounts).
IX_MINT = 0
IX_BONDING_CURVE = 2
IX_USER_CREATE = 7
IX_USER_CREATE_V2 = 5
# First remaining account of create_v2: quote_mint, present only for a
# non-SOL quote (16 base accounts, then quote_mint, associated quote
# bonding curve, quote token program, ...). Absent means SOL quote.
IX_QUOTE_MINT_CREATE_V2 = 16
N_BASE_ACCOUNTS_CREATE_V2 = 16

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
class CreateRecord:
    """One decoded pump.fun ``create`` / ``create_v2`` instruction."""

    slot: int
    block_time: int | None
    signature: str
    tx_index: int
    success: bool
    # e.g. "1" (top-level instruction 1) or "1.0" (inner 0 of top-level 1)
    path: str
    instruction: str  # "create" or "create_v2"
    pool: str  # bonding-curve PDA (account 2)
    base_mint: str  # account 0
    quote_mint: str  # WSOL unless create_v2 carries a quote-mint account
    creator: str  # creator argument (pubkey); "" only if undecodable
    user: str  # signer account (create: 7, create_v2: 5); "" if absent
    name: str
    symbol: str
    uri: str
    data_len: int = 0

    @property
    def event_key(self) -> tuple[str, str, str, int, str]:
        """The five-field §2.3 matching key: pool, base mint, quote
        mint, slot, signature."""
        return (self.pool, self.base_mint, self.quote_mint, self.slot,
                self.signature)


@dataclass
class DecodeFailure:
    """One pump.fun instruction that did not decode as a creation.

    ``discriminator`` is the 8-byte discriminator as hex ("" when the
    instruction carried no decodable data). ``reason`` names the
    failure: "unrecognized instruction" (discriminator matches neither
    create nor create_v2), "short instruction data", "undecodable
    instruction data", "malformed create args", or "missing account".
    """

    slot: int
    block_time: int | None
    signature: str
    tx_index: int
    path: str
    discriminator: str
    reason: str


@dataclass
class DecodeOutcome:
    """Records plus decoding failures for one transaction or block."""

    records: list[CreateRecord] = field(default_factory=list)
    failures: list[DecodeFailure] = field(default_factory=list)


def _decode_create_args(data: bytes) -> dict | None:
    """Decode create/create_v2 args after the 8-byte discriminator.

    Layout (IDL, both instructions): name string, symbol string, uri
    string, creator pubkey (32 bytes). Borsh strings are u32-LE length
    + UTF-8 bytes. Trailing args (is_mayhem_mode, is_cashback_enabled,
    creator_fee_bps, is_holder_reward on create_v2) are ignored.
    Returns None when the fixed prefix cannot be decoded.
    """
    try:
        off = 8
        fields: dict = {}
        for key in ("name", "symbol", "uri"):
            if off + 4 > len(data):
                return None
            n = int.from_bytes(data[off:off + 4], "little")
            off += 4
            if off + n > len(data):
                return None
            fields[key] = data[off:off + n].decode("utf-8")
            off += n
        if off + 32 > len(data):
            return None
        fields["creator"] = _b58encode(data[off:off + 32])
        return fields
    except (UnicodeDecodeError, ValueError):
        return None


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
) -> DecodeOutcome:
    """Decode all pump.fun ``create``/``create_v2`` instructions in one tx.

    ``tx`` is one element of a ``getBlock`` (encoding json) result's
    ``transactions`` array, or a ``getTransaction`` result (same
    shape). Returns an empty outcome when the transaction does not
    touch the pump.fun program at all (fast path, no decoding).
    """
    message = tx.get("transaction", {}).get("message", {})
    meta = tx.get("meta") or {}
    account_keys = message.get("accountKeys", [])
    loaded = meta.get("loadedAddresses") or {}
    if (
        PUMPFUN_PROGRAM not in account_keys
        and PUMPFUN_PROGRAM not in (loaded.get("writable") or [])
        and PUMPFUN_PROGRAM not in (loaded.get("readonly") or [])
    ):
        return DecodeOutcome()

    full_keys = _full_account_keys(message, meta)
    signature = tx.get("transaction", {}).get("signatures", [None])[0]
    success = meta.get("err") is None
    outcome = DecodeOutcome()

    def fail(path: str, discriminator: str, reason: str) -> None:
        outcome.failures.append(
            DecodeFailure(
                slot=slot,
                block_time=block_time,
                signature=signature or "",
                tx_index=tx_index,
                path=path,
                discriminator=discriminator,
                reason=reason,
            )
        )

    def check(program_id_index: int, ix_accounts: list[int],
              data_b58: str, path: str) -> None:
        if program_id_index >= len(full_keys):
            return
        if full_keys[program_id_index] != PUMPFUN_PROGRAM:
            return
        try:
            data = b58decode(data_b58)
        except (KeyError, ValueError):
            fail(path, "", "undecodable instruction data")
            return
        if len(data) < 8:
            fail(path, data.hex(), "short instruction data")
            return
        disc = data[:8]
        if disc == CREATE_DISCRIMINATOR:
            instruction = "create"
            ix_user = IX_USER_CREATE
        elif disc == CREATE_V2_DISCRIMINATOR:
            instruction = "create_v2"
            ix_user = IX_USER_CREATE_V2
        else:
            fail(path, disc.hex(), "unrecognized instruction")
            return

        def acct(pos: int) -> str:
            if pos < len(ix_accounts):
                idx = ix_accounts[pos]
                if idx < len(full_keys):
                    return full_keys[idx]
            return ""

        pool = acct(IX_BONDING_CURVE)
        base_mint = acct(IX_MINT)
        if not pool or not base_mint:
            fail(path, disc.hex(), "missing account")
            return
        if instruction == "create_v2" and len(ix_accounts) > N_BASE_ACCOUNTS_CREATE_V2:
            quote_mint = acct(IX_QUOTE_MINT_CREATE_V2)
            if not quote_mint:
                fail(path, disc.hex(), "missing account")
                return
        else:
            quote_mint = WSOL_MINT
        args = _decode_create_args(data)
        if args is None:
            fail(path, disc.hex(), "malformed create args")
            return
        outcome.records.append(
            CreateRecord(
                slot=slot,
                block_time=block_time,
                signature=signature or "",
                tx_index=tx_index,
                success=success,
                path=path,
                instruction=instruction,
                pool=pool,
                base_mint=base_mint,
                quote_mint=quote_mint,
                creator=args["creator"],
                user=acct(ix_user),
                name=args["name"],
                symbol=args["symbol"],
                uri=args["uri"],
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
    return outcome


def decode_block(block: dict | None, *, slot: int) -> DecodeOutcome:
    """Decode all pump.fun ``create``/``create_v2`` instructions in one block.

    ``block`` is a ``getBlock`` result (encoding json,
    transactionDetails full). ``None`` (skipped slot / unavailable
    slot) decodes to an empty outcome — a skipped slot has no
    transactions by definition, so it cannot contain a creation.
    """
    outcome = DecodeOutcome()
    if not block:
        return outcome
    block_time = block.get("blockTime")
    for tx_index, tx in enumerate(block.get("transactions") or []):
        tx_outcome = decode_transaction(
            tx, slot=slot, block_time=block_time, tx_index=tx_index
        )
        outcome.records.extend(tx_outcome.records)
        outcome.failures.extend(tx_outcome.failures)
    return outcome
