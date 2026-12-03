"""Vault-event classification for Route C intervening-activity walks.

A Route C measurement reads the pool vaults' balances from one
boundary transaction. Between that transaction and the horizon T the
vaults may move again — trades, LP deposits, LP withdrawals, fee
claims — and any such move changes L(T). The walk that checks for
those moves is a ``getSignaturesForAddress`` pagination over both
vaults followed by a per-transaction classification. This module is
that per-transaction classifier, plus the walk-ordering and
walk-completeness checks the classifier in
:mod:`tailproof.liquidity.classifications` relies on.

Why this module exists (track (b), 3 Dec 2026;
``research/signal_a/lp_deposit_detection.md``): the walks used by
the accuracy investigation and the 15-pool validation classified
intervening transactions by vault-balance-delta SHAPE only
(both-up = LP-like, opposite signs = trade). That shape rule has a
VERIFIED blind spot: **mixed transactions**. Two real A1 (CLAUDIA)
transactions each contain a genuine LP instruction whose effect the
net shape hides:

- ``28EmYgXMJDFW5ar5…`` (2026-11-09T23:30:10Z): a PumpSwap **Buy**
  and a PumpSwap **Deposit** in one transaction. Net vault deltas
  are trade-shaped (SOL +0.089, token −1.857), but the transaction
  minted 0.089486704 LP tokens. Shape-only says "trade"; the
  deposit is missed.
- ``3RPrzZe8YcM5hoDx…`` (2026-11-10T00:20:38Z): a PumpSwap
  **Withdraw** and a PumpSwap **Sell** in one transaction. Net
  vault deltas are trade-shaped (SOL −0.087, token +0.603), but the
  transaction burned 0.089486704 LP tokens. Shape-only says
  "trade"; the withdrawal is missed.

The classifier here is therefore **discriminator-first**: it reads
the program instructions (top-level AND inner/CPI, by discriminator)
and only then reconciles with the vault deltas. A transaction that
contains an LP instruction for this pool IS an LP event however its
net deltas look; a transaction whose vaults move with no recognised
AMM instruction for this pool is ``unknown`` (unexplained) and must
never be treated as an ordinary trade. Direct SPL transfers to a
vault address land in ``unknown`` by exactly this rule.

Labels: **VERIFIED** (ran it / read the primary source),
**INFERRED** (follows from verified facts; what would confirm it is
stated), **UNKNOWN** (cannot be established).

Discriminator tables (VERIFIED on real transactions unless noted)
-----------------------------------------------------------------
PumpSwap (``pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA``) is an
Anchor program: the discriminator is ``sha256("global:<name>")[:8]``.

- ``deposit`` ``f223c68952e1f2b6`` — VERIFIED on
  ``3Vx2b7bCFLGYfDjo…`` (A1, 2026-11-19T14:58:12Z; log
  "Instruction: Deposit"; LP minted 0.172690638). Args
  ``(lp_amount, max_base_amount, max_quote_amount)`` — VERIFIED:
  ``lp_amount`` 172,690,638 equals the LP minted in base units;
  ``max_base`` 1,194,384,191 ≥ token deposited 1,182,558,605;
  ``max_quote`` 99,215,299 ≥ SOL deposited 98,232,970 lamports.
  Layout (15 accounts): pool [0], vaults [9]/[10].
- ``withdraw`` ``b712469c946da122`` — VERIFIED on
  ``LQ1TSwTfM6PmjM8…`` (I5, 2026-12-01T04:00:03Z; log
  "Instruction: Withdraw"; LP burned). Layout (15 accounts): pool
  [0], vaults [9]/[10]. NOTE: these are NOT the swap vault
  positions [7]/[8] (see ``route_c._layout_for``) — the swap table
  must never be applied to LP instructions.
- ``buy`` ``66063d1201daebea`` — VERIFIED on ``28EmYgXMJDFW5ar5…``
  (top-level, 26 accounts; log "Instruction: Buy").
- ``buy_v2`` ``b817ee6167c5d33d`` — VERIFIED on the JOB boundary tx
  ``52uZBtUyRxXG…`` (inner instruction, 17 accounts).
- ``sell`` ``33e685a4017f83ad`` — VERIFIED on ``3RPrzZe8YcM5hoDx…``
  (top-level, 24 accounts; log "Instruction: Sell").
- ``sell_v2`` ``5df6823ce7e940b2`` — computed sighash; INFERRED
  (no ``sell_v2`` transaction observed in this track). A real one
  would be recognised; a missing one is never assumed.
- ``create_pool`` ``e992d18ecf6840bc`` — VERIFIED on
  ``2gzXesHDnraUbvf8…`` (A1 creation, 2026-10-07T01:44:30Z; log
  "Instruction: CreatePool"). Not an intervening LP event: it
  seeds the pool. Classified ``creation``.
- One further inner PumpSwap instruction (discriminator
  ``e445a52e51cb9a1d``, 1 account, 272–508 bytes of data) appears
  in buy, deposit AND withdraw transactions (VERIFIED present; its
  name is UNKNOWN — no Anchor name tried matches it). It never
  moves either vault, so it does not affect classification; it is
  recorded in ``unidentified_instructions`` when seen.

Raydium AMM V4 (``675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8``)
is NOT Anchor: the discriminator is the FIRST DATA BYTE (the
instruction enum position).

- ``deposit`` byte ``3`` — VERIFIED on
  ``4dA2R5u986jKnDHJ8…`` (ACT, 2026-12-02T15:37:11Z). Layout
  (14 accounts): pool [1], vaults [6]/[7]. Data (33 bytes):
  ``max_base`` 511,256,045 ≥ SOL deposited 498,786,386 lamports;
  ``max_quote`` 5,429,914,974 equals the token deposited in base
  units exactly; remaining two u64s (``1`` and ``486,316,726``)
  are UNKNOWN (recorded verbatim, not interpreted).
- ``withdraw`` byte ``4`` — VERIFIED on
  ``mDHQT6Q2MJjUjvw1…`` (ACT, 2026-10-20T00:19:43Z). Layout
  (22 accounts): pool [1], vaults [6]/[7]. First arg is the LP
  amount burned (40,360,939 base units — VERIFIED equal to the
  burned LP balance).
- ``swap_base_in`` byte ``9`` — VERIFIED (route_c.py documents
  0x09; both Raydium legs of the ACT multi-hop tx
  ``5foM9iCjg4…`` decode to byte 9, 17 accounts).
- ``swap_base_out`` byte ``11`` and ``withdraw_pnl`` byte ``7``
  — INFERRED enum positions (Raydium AMM instruction enum:
  Initialize 0, Initialize2 1, MonitorStep 2, Deposit 3,
  Withdraw 4, MigrateToOpenBook 5, SetParams 6, WithdrawPnl 7,
  WithdrawSrm 8, SwapBaseIn 9, PreInitialize 10, SwapBaseOut 11).
  No byte-7 or byte-11 transaction was observed in this track;
  they are recognised so that a fee claim is classified
  ``fee_claim`` (a vault-affecting event) rather than ``unknown``,
  and a base-out swap is classified ``trade`` rather than
  ``unknown``. If the enum positions were wrong, the failure mode
  is conservative: the transaction would still be classified by
  its deltas, and an unrecognised instruction with nonzero deltas
  is ``unknown``, never silently a trade.
- Raydium LP layouts ([6]/[7]) differ from BOTH swap layouts
  ([4]/[5] for 17 accounts, [5]/[6] for 18) — see
  ``route_c.py``'s comment claiming the vault slots are shared
  with deposit/withdraw instructions: that comment is VERIFIED
  FALSE for both programs (PumpSwap LP [9]/[10] vs swap [7]/[8];
  Raydium LP [6]/[7] vs swap [4]/[5] or [5]/[6]). The swap table
  must never be applied to LP instructions; this module keeps its
  own LP layout table. A side effect worth knowing:
  ``route_c.identify_vaults`` applied to a PumpSwap LP
  transaction binds the WRONG accounts ([7]/[8] are the user's
  token accounts) and then fails loud on the owner check — it
  never returns a wrong vault, but an LP transaction can never be
  a boundary transaction under the current code.

Fee claims
----------
- Raydium ``WithdrawPnl`` (byte 7): INFERRED to move vault
  balances (fees accrue in-vault; the pool state carries
  ``base_need_take_pnl`` / ``quote_need_take_pnl`` precisely so
  the pnl can be withdrawn from the vaults). No byte-7 transaction
  was observed in this track, so the vault impact is INFERRED, not
  VERIFIED. Classified ``fee_claim`` when recognised; either way
  it is a vault-affecting event and the classifier in
  ``classifications.py`` treats it as an intervening LP event.
- PumpSwap: fees settle INSIDE swap transactions (VERIFIED: the
  ``3RPrzZe8…`` sell carries inner ``GetFeesWithQuoteMint`` calls
  from the fee program ``pfeeUxB6jkeY1Hxd7CsFCAjcbHA9rWtchMGdZ6VojVZ``
  and micro-transfers to fee accounts). No standalone fee-claim
  transaction was found in the A1 LP-mint census (8 signatures) or
  any walk in this track, so whether a standalone PumpSwap fee
  pull exists is UNKNOWN. Any such transaction would move both
  vaults down with no recognised AMM instruction and classify as
  ``unknown`` — conservative, never silently a trade.
- Jupiter does not route LP deposits or withdrawals (INFERRED:
  the aggregator routes swaps only; no deposit/withdraw route
  exists in its program). A deposit nested inside another
  program's CPI is covered: this module scans inner instructions
  exactly as ``route_c._all_instructions`` does (VERIFIED pattern
  on the JOB boundary tx, whose PumpSwap ``buy_v2`` is an inner
  instruction of a Jupiter top-level instruction).

Walk ordering and completeness
-------------------------------
``getSignaturesForAddress`` returns rows newest-first with
``slot``, ``blockTime``, ``transactionIndex`` and ``err``
(VERIFIED on saved evidence and live pages). Ordering within a
slot is by ``transactionIndex`` (VERIFIED: M3's slot 476066353,
tx indices 93 → 161 → 169; ACT's slot 476838700, eight vault
transactions in one second with indices 56–218). A row without
``transactionIndex`` in a shared slot cannot be ordered — the
walk must flag ambiguity, never guess. ``until`` is EXCLUSIVE
(VERIFIED): the boundary signature never appears in its own
walk, so completeness is proven by page exhaustion (a short page,
or an extra page returning zero rows), never by seeing the
boundary. ``blockTime`` missing for a row means the row cannot be
placed in (boundary, T] at all — the walk is incomplete.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ..providers.solana_rpc.client import resolve_account_keys

logger = logging.getLogger(__name__)

WSOL_MINT = "So11111111111111111111111111111111111111112"
RAYDIUM_AMM_V4_PROGRAM_ID = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
PUMPSWAP_PROGRAM_ID = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"

# -- PumpSwap Anchor discriminators: sha256("global:<name>")[:8] --------
# VERIFIED on real transactions except sell_v2 (computed, unobserved).
PUMPSWAP_DEPOSIT_DISC = bytes.fromhex("f223c68952e1f2b6")
PUMPSWAP_WITHDRAW_DISC = bytes.fromhex("b712469c946da122")
PUMPSWAP_BUY_DISC = bytes.fromhex("66063d1201daebea")
PUMPSWAP_BUY_V2_DISC = bytes.fromhex("b817ee6167c5d33d")
PUMPSWAP_SELL_DISC = bytes.fromhex("33e685a4017f83ad")
PUMPSWAP_SELL_V2_DISC = bytes.fromhex("5df6823ce7e940b2")
PUMPSWAP_CREATE_POOL_DISC = bytes.fromhex("e992d18ecf6840bc")
# Inner PumpSwap instruction seen in buy/deposit/withdraw txs; name
# UNKNOWN (no Anchor name tried matches). Never moves a vault.
PUMPSWAP_UNIDENTIFIED_INNER_DISC = bytes.fromhex("e445a52e51cb9a1d")

_PUMPSWAP_DISCS: dict[bytes, str] = {
    PUMPSWAP_DEPOSIT_DISC: "deposit",
    PUMPSWAP_WITHDRAW_DISC: "withdraw",
    PUMPSWAP_BUY_DISC: "buy",
    PUMPSWAP_BUY_V2_DISC: "buy_v2",
    PUMPSWAP_SELL_DISC: "sell",
    PUMPSWAP_SELL_V2_DISC: "sell_v2",
    PUMPSWAP_CREATE_POOL_DISC: "create_pool",
}

# -- Raydium AMM V4 first-data-byte discriminators ------------------------
# VERIFIED: deposit 3, withdraw 4, swap_base_in 9. INFERRED enum
# positions: withdraw_pnl 7, swap_base_out 11 (see module docstring).
RAYDIUM_DEPOSIT_BYTE = 3
RAYDIUM_WITHDRAW_BYTE = 4
RAYDIUM_WITHDRAW_PNL_BYTE = 7
RAYDIUM_SWAP_BASE_IN_BYTE = 9
RAYDIUM_SWAP_BASE_OUT_BYTE = 11

_RAYDIUM_BYTES: dict[int, str] = {
    RAYDIUM_DEPOSIT_BYTE: "deposit",
    RAYDIUM_WITHDRAW_BYTE: "withdraw",
    RAYDIUM_WITHDRAW_PNL_BYTE: "withdraw_pnl",
    RAYDIUM_SWAP_BASE_IN_BYTE: "swap_base_in",
    RAYDIUM_SWAP_BASE_OUT_BYTE: "swap_base_out",
}

# -- LP-instruction layouts: (pool position, vault positions) -------------
# VERIFIED on real transactions (see module docstring). These are NOT
# the swap layouts in route_c._layout_for and must never be confused
# with them: PumpSwap LP vaults are [9]/[10] (swap [7]/[8]);
# Raydium LP vaults are [6]/[7] (swap [4]/[5] or [5]/[6]).
PUMPSWAP_LP_LAYOUT: tuple[int, tuple[int, int]] = (0, (9, 10))
RAYDIUM_LP_LAYOUT: tuple[int, tuple[int, int]] = (1, (6, 7))

_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {c: i for i, c in enumerate(_B58_ALPHABET)}


def _b58decode(s: str) -> bytes:
    """Base58 decode (stdlib only; no ``base58`` dependency)."""
    n = 0
    for c in s:
        n = n * 58 + _B58_INDEX[c]
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip("1"))
    return b"\x00" * pad + raw


def _instruction_data(instruction: dict) -> bytes | None:
    """Raw bytes of one instruction's ``data`` field, or None."""
    data = instruction.get("data")
    if not isinstance(data, str) or not data:
        return None
    try:
        return _b58decode(data)
    except (KeyError, ValueError):
        return None


def _instruction_accounts(
    instruction: dict, resolved_keys: list[str]
) -> list[str] | None:
    """Account addresses of one instruction, or None if unusable.

    Mirrors ``route_c._instruction_accounts``: ``jsonParsed``
    instructions carry string addresses; other encodings carry
    numeric indices mapped through the resolved account table
    (static keys + ALT-loaded addresses). Parsed instructions
    (spl-token etc.) have no ``accounts`` list and return None.
    """
    accounts = instruction.get("accounts")
    if not isinstance(accounts, list):
        return None
    resolved: list[str] = []
    for entry in accounts:
        if isinstance(entry, str):
            resolved.append(entry)
        elif isinstance(entry, int):
            if entry < 0 or entry >= len(resolved_keys):
                return None
            resolved.append(resolved_keys[entry])
        else:
            return None
    return resolved


def _iter_program_instructions(tx: dict) -> list[tuple[str, dict, list[str] | None]]:
    """(programId, instruction, accounts) for every top-level + inner
    instruction, in execution order.

    Aggregator / wrapper instructions are included but never match an
    AMM discriminator, so they cannot misclassify a transaction —
    only a known AMM program's own instruction can, one pool per
    instruction. This is what makes a deposit nested inside another
    program's CPI detectable: the CPI'd instruction still appears
    in ``meta.innerInstructions``.
    """
    message = (tx.get("transaction") or {}).get("message") or {}
    resolved_keys = resolve_account_keys(tx)
    found: list[tuple[str, dict, list[str] | None]] = []
    for instruction in message.get("instructions") or []:
        if isinstance(instruction, dict):
            found.append((
                instruction.get("programId", ""),
                instruction,
                _instruction_accounts(instruction, resolved_keys),
            ))
    meta = tx.get("meta") or {}
    for inner in meta.get("innerInstructions") or []:
        for instruction in (inner or {}).get("instructions") or []:
            if isinstance(instruction, dict):
                found.append((
                    instruction.get("programId", ""),
                    instruction,
                    _instruction_accounts(instruction, resolved_keys),
                ))
    return found


def _vault_delta(tx: dict, vault_address: str) -> Decimal | None:
    """Post-minus-pre balance (ui units) for one vault address.

    Returns None when the vault has no balance entry in either
    pre- or post-balances (the transaction does not touch the
    vault at all, or the balances are unreadable — both are
    reported, never treated as zero).
    """
    meta = tx.get("meta") or {}
    keys = resolve_account_keys(tx)

    def _by_address(entries: list) -> Decimal | None:
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            try:
                idx = int(entry.get("accountIndex", -1))
            except (TypeError, ValueError):
                continue
            if idx < 0 or idx >= len(keys):
                continue
            if keys[idx] != vault_address:
                continue
            amount = entry.get("uiTokenAmount") or {}
            ui = amount.get("uiAmountString")
            if ui is None:
                return None
            try:
                return Decimal(str(ui))
            except Exception:
                return None
        return None

    pre = _by_address(meta.get("preTokenBalances"))
    post = _by_address(meta.get("postTokenBalances"))
    if pre is None and post is None:
        return None
    return (post if post is not None else Decimal("0")) - (
        pre if pre is not None else Decimal("0")
    )


@dataclass(frozen=True)
class VaultEvent:
    """Classification of one vault-touching transaction.

    ``kind`` is one of: ``deposit``, ``withdrawal``, ``trade``,
    ``fee_claim``, ``mixed`` (contains an LP instruction AND other
    vault-moving activity — e.g. buy+deposit or withdraw+sell in
    one transaction), ``creation`` (pool creation / initial seed),
    ``zero_delta`` (succeeded but moved neither vault),
    ``failed`` (``meta.err`` set — a failed transaction cannot
    change a vault balance), ``unknown`` (vaults moved with no
    recognised AMM instruction for this pool — e.g. a direct SPL
    transfer to a vault — or contradictory evidence).

    ``has_lp_event`` is True exactly when the transaction contains
    a deposit or withdrawal instruction for this pool AND the
    transaction succeeded — i.e. an LP event actually moved the
    vaults. A FAILED transaction carrying a deposit discriminator
    (e.g. a reverted deposit attempt) is recorded in ``lp_kinds``
    but has ``has_lp_event`` False: it changed no balance. That is
    the field the intervening check must use: net-delta shape alone
    misses LP events in mixed transactions (VERIFIED, see module
    docstring).
    """

    kind: str
    signature: str
    slot: int | None
    block_time: int | None
    sol_delta: Decimal | None  # post - pre, ui SOL (None = vault absent)
    token_delta: Decimal | None  # post - pre, ui token (None = vault absent)
    has_lp_event: bool
    lp_kinds: list[str] = field(default_factory=list)
    instruction_kinds: list[str] = field(default_factory=list)
    unidentified_instructions: list[str] = field(default_factory=list)
    detail: str = ""

    def to_dict(self) -> dict:
        """JSON-serialisable form (Decimals as strings)."""
        return {
            "kind": self.kind,
            "signature": self.signature,
            "slot": self.slot,
            "block_time": self.block_time,
            "sol_delta": str(self.sol_delta) if self.sol_delta is not None else None,
            "token_delta": (
                str(self.token_delta) if self.token_delta is not None else None
            ),
            "has_lp_event": self.has_lp_event,
            "lp_kinds": list(self.lp_kinds),
            "instruction_kinds": list(self.instruction_kinds),
            "unidentified_instructions": list(self.unidentified_instructions),
            "detail": self.detail,
        }


def classify_vault_event(
    tx: dict,
    pool_address: str,
    token_mint: str,
    sol_vault_address: str,
    token_vault_address: str,
) -> VaultEvent:
    """Classify one transaction's effect on one pool's vaults.

    Discriminator-first, delta-reconciled (see module docstring):

    1. Failed transactions (``meta.err`` set) are ``failed``. A
       failed transaction cannot change a vault balance (state
       rolls back; only the fee payer's native SOL moves) —
       VERIFIED on the failed I5 transaction (zero token-balance
       changes) and the failed A1 deposit attempt (zero vault
       deltas). A failed transaction WITH nonzero vault deltas
       would be contradictory and is classified ``unknown``.
    2. Vault deltas are read by ADDRESS from pre/post balances.
       Exact zero is zero: token transfers are exact, and no
       rounding applies within one transaction.
    3. AMM instructions for THIS pool (pool position matches the
       LP layout for LP kinds, the swap layout position for swaps
       — see below) are identified by discriminator, top-level
       and inner. An instruction naming another pool is ignored.
    4. The kind follows from (instructions, deltas) jointly; any
       contradiction is ``unknown``, never a guess.

    Swap-instruction pool matching reuses ``route_c``'s verified
    swap layouts (Raydium 17/18 accounts, pool [1]; PumpSwap
    pool [0]) because a swap instruction must name the pool to
    be this pool's trade. LP instructions use the LP layouts in
    this module. The two tables are kept separate deliberately:
    applying a swap layout to an LP instruction binds the wrong
    accounts (VERIFIED).
    """
    signature = ""
    try:
        sigs = (tx.get("transaction") or {}).get("signatures") or []
        signature = str(sigs[0]) if sigs else ""
    except Exception:
        signature = ""
    slot = tx.get("slot")
    block_time = tx.get("blockTime")
    meta = tx.get("meta") or {}
    err = meta.get("err")

    sol_delta = _vault_delta(tx, sol_vault_address)
    token_delta = _vault_delta(tx, token_vault_address)

    # -- instruction scan -------------------------------------------------
    # (instruction kind, program) for AMM instructions naming this pool.
    found_kinds: list[str] = []
    unidentified: list[str] = []
    for program_id, instruction, accounts in _iter_program_instructions(tx):
        raw = _instruction_data(instruction)
        if raw is None:
            continue
        if program_id == PUMPSWAP_PROGRAM_ID:
            disc = raw[:8]
            if disc == PUMPSWAP_UNIDENTIFIED_INNER_DISC:
                unidentified.append("pumpswap:unknown_inner_e445a52e51cb9a1d")
                continue
            kind = _PUMPSWAP_DISCS.get(disc)
            if kind is None:
                continue
            # Pool match: LP kinds use the LP layout (pool [0],
            # vaults [9]/[10]); swap/create kinds use pool [0].
            if accounts is None or len(accounts) < 1:
                continue
            if accounts[0] != pool_address:
                continue
            if kind in ("deposit", "withdraw"):
                if len(accounts) < 11:
                    continue
                vaults = (accounts[9], accounts[10])
                if set(vaults) != {sol_vault_address, token_vault_address}:
                    continue
            found_kinds.append(kind)
        elif program_id == RAYDIUM_AMM_V4_PROGRAM_ID:
            if not raw:
                continue
            kind = _RAYDIUM_BYTES.get(raw[0])
            if kind is None:
                continue
            if accounts is None or len(accounts) < 2:
                continue
            if accounts[1] != pool_address:
                continue
            if kind in ("deposit", "withdraw", "withdraw_pnl"):
                if len(accounts) < 8:
                    continue
                vaults = (accounts[6], accounts[7])
                if set(vaults) != {sol_vault_address, token_vault_address}:
                    continue
            found_kinds.append(kind)

    lp_kinds = [k for k in found_kinds if k in ("deposit", "withdraw")]
    has_lp = bool(lp_kinds)
    has_swap = any(k in ("buy", "buy_v2", "sell", "sell_v2",
                         "swap_base_in", "swap_base_out")
                   for k in found_kinds)
    has_fee_claim = "withdraw_pnl" in found_kinds
    has_creation = "create_pool" in found_kinds

    def _event(kind: str, detail: str, has_lp_event: bool | None = None) -> VaultEvent:
        return VaultEvent(
            kind=kind,
            signature=signature,
            slot=slot if isinstance(slot, int) else None,
            block_time=block_time if isinstance(block_time, int) else None,
            sol_delta=sol_delta,
            token_delta=token_delta,
            has_lp_event=has_lp if has_lp_event is None else has_lp_event,
            lp_kinds=sorted(set(lp_kinds)),
            instruction_kinds=sorted(set(found_kinds)),
            unidentified_instructions=sorted(set(unidentified)),
            detail=detail,
        )

    # -- 1. failed ---------------------------------------------------------
    if err is not None:
        if (sol_delta not in (None, Decimal("0"))
                or token_delta not in (None, Decimal("0"))):
            return _event(
                "unknown",
                "failed transaction with nonzero vault deltas — "
                "contradictory evidence; refusing to classify.",
            )
        return _event(
            "failed",
            f"transaction failed ({err}); vault balances unchanged.",
            # A failed LP instruction is an attempt, not an event:
            # it moved no vault balance.
            has_lp_event=False,
        )

    # -- 2. no vault touch at all ------------------------------------------
    if sol_delta is None and token_delta is None:
        return _event(
            "unknown",
            "neither vault appears in pre/post token balances; "
            "the transaction does not touch this pool's vaults.",
        )

    d_sol = sol_delta if sol_delta is not None else Decimal("0")
    d_tok = token_delta if token_delta is not None else Decimal("0")

    # -- 3. creation --------------------------------------------------------
    if has_creation and not has_lp and not has_swap:
        return _event(
            "creation",
            "pool creation / initial seed (create_pool); not an "
            "intervening LP event.",
        )

    # -- 4. LP events (discriminator-first: mixed txs included) ------------
    if has_lp:
        if has_swap or has_fee_claim:
            return _event(
                "mixed",
                "transaction contains LP instruction(s) "
                f"{sorted(set(lp_kinds))} AND other vault-moving "
                f"activity {sorted(set(found_kinds))}; net deltas "
                f"(SOL {d_sol}, token {d_tok}) do not describe the "
                "LP component. Shape-only classification would miss "
                "the LP event.",
            )
        if d_sol > 0 and d_tok > 0:
            return _event(
                "deposit" if lp_kinds == ["deposit"] else "mixed",
                "LP instruction(s) "
                f"{sorted(set(lp_kinds))} with both vaults up "
                f"(SOL +{d_sol}, token +{d_tok}).",
            )
        if d_sol < 0 and d_tok < 0:
            return _event(
                "withdrawal" if lp_kinds == ["withdraw"] else "mixed",
                "LP instruction(s) "
                f"{sorted(set(lp_kinds))} with both vaults down "
                f"(SOL {d_sol}, token {d_tok}).",
            )
        # LP instruction present but net deltas are not LP-shaped:
        # a mixed transaction (e.g. deposit+buy, withdraw+sell) or
        # a same-transaction offset. The LP event is real (the
        # instruction executed and LP tokens moved); the net shape
        # must not override it.
        return _event(
            "mixed",
            "LP instruction(s) "
            f"{sorted(set(lp_kinds))} present but net deltas are "
            f"not LP-shaped (SOL {d_sol}, token {d_tok}) — the LP "
            "event is real and the net shape hides it.",
        )

    # -- 5. fee claim -------------------------------------------------------
    if has_fee_claim:
        return _event(
            "fee_claim",
            "Raydium WithdrawPnl instruction for this pool; fees "
            "are withdrawn from the vaults, so this is a "
            "vault-affecting event.",
        )

    # -- 6. swaps ------------------------------------------------------------
    if has_swap:
        if (d_sol > 0) != (d_tok > 0) and d_sol != 0 and d_tok != 0:
            return _event(
                "trade",
                "swap instruction(s) "
                f"{sorted(set(found_kinds))} with opposite-sign "
                f"vault deltas (SOL {d_sol}, token {d_tok}).",
            )
        if d_sol == 0 and d_tok == 0:
            return _event(
                "unknown",
                "swap instruction present but vaults unchanged — "
                "contradictory evidence; refusing to classify.",
            )
        return _event(
            "unknown",
            "swap instruction(s) present but vault deltas are not "
            f"trade-shaped (SOL {d_sol}, token {d_tok}).",
        )

    # -- 7. no recognised AMM instruction ------------------------------------
    if d_sol == 0 and d_tok == 0:
        return _event(
            "zero_delta",
            "succeeded but moved neither vault (read-only / quote "
            "style call).",
        )
    return _event(
        "unknown",
        "vaults moved with no recognised AMM instruction for this "
        f"pool (SOL {d_sol}, token {d_tok}) — e.g. a direct SPL "
        "transfer to a vault, or an unrecognised program moving "
        "vault funds. Unexplained by construction.",
    )


# -- walk ordering ----------------------------------------------------------

@dataclass(frozen=True)
class OrderedWalk:
    """Result of ordering one vault's signature rows.

    ``ordered`` is newest-first by (slot, transactionIndex).
    ``ambiguous`` is True when the order cannot be established
    (a row missing ``transactionIndex`` in a shared slot, or a row
    missing ``blockTime`` so it cannot be placed in the window).
    ``problems`` names every such row. An ambiguous walk must
    never yield an EXACT classification (see classifications.py
    v2026-12-03.2).
    """

    ordered: list[dict]
    ambiguous: bool
    problems: list[str]


def order_vault_signatures(rows: list[dict]) -> OrderedWalk:
    """Order ``getSignaturesForAddress`` rows newest-first.

    Sort key is (slot, transactionIndex); a row missing either
    field cannot be ordered against rows in the same slot, and a
    row missing ``blockTime`` cannot be placed in (boundary, T]
    at all. Both are reported, never guessed.
    """
    problems: list[str] = []
    keyed: list[tuple[tuple[int, int], dict]] = []
    for row in rows:
        if not isinstance(row, dict):
            problems.append("non-dict signature row")
            continue
        sig = str(row.get("signature", "?"))[:12]
        slot = row.get("slot")
        tx_idx = row.get("transactionIndex")
        block_time = row.get("blockTime")
        if block_time is None:
            problems.append(f"{sig}: missing blockTime")
        if not isinstance(slot, int):
            problems.append(f"{sig}: missing slot")
            continue
        if not isinstance(tx_idx, int):
            problems.append(f"{sig}: missing transactionIndex")
            # Orderable by slot only; ambiguous if any other row
            # shares the slot.
            keyed.append(((slot, -1), row))
            continue
        keyed.append(((slot, tx_idx), row))
    slots: dict[int, int] = {}
    for (slot, _), _row in keyed:
        slots[slot] = slots.get(slot, 0) + 1
    for (slot, tx_idx), row in keyed:
        if tx_idx == -1 and slots.get(slot, 0) > 1:
            sig = str(row.get("signature", "?"))[:12]
            problems.append(
                f"{sig}: missing transactionIndex in shared slot {slot}"
            )
    ordered = [row for _, row in sorted(keyed, key=lambda kv: kv[0], reverse=True)]
    return OrderedWalk(
        ordered=ordered,
        ambiguous=bool(problems),
        problems=problems,
    )


# -- walk completeness -------------------------------------------------------

@dataclass(frozen=True)
class WalkCheck:
    """Whether a vault walk proves what it claims.

    ``complete`` is True only when: every row carries a blockTime
    (rows without one cannot be placed in the window); the rows
    order unambiguously (see :func:`order_vault_signatures`); and
    pagination was exhausted — the last page returned fewer rows
    than the requested limit, or an extra page returned zero rows.
    A walk stopped at a page cap, or aborted by an RPC error
    mid-walk, is NOT complete: the un-walked remainder may hide a
    deposit, and the walk must say so.
    """

    complete: bool
    reasons: list[str]
    rows_seen: int


def check_walk(
    rows: list[dict],
    *,
    page_sizes: list[int],
    page_limit: int,
    extra_page_empty: bool = False,
    walk_error: str | None = None,
) -> WalkCheck:
    """Check one vault walk's completeness from its own record.

    ``page_sizes`` is the row count of every page fetched, in
    order; ``page_limit`` is the requested limit per page.
    ``extra_page_empty`` records the extra-page probe (one more
    ``getSignaturesForAddress`` call after the last page, returning
    zero rows — the I5 walk's completeness proof). ``walk_error``
    records an RPC error that aborted the walk.
    """
    reasons: list[str] = []
    if walk_error:
        reasons.append(f"walk aborted by RPC error: {walk_error}")
    ordered = order_vault_signatures(rows)
    reasons.extend(ordered.problems)
    if not page_sizes:
        reasons.append("no walk pages recorded")
    elif page_sizes[-1] >= page_limit and not extra_page_empty:
        reasons.append(
            f"last page returned {page_sizes[-1]} rows (limit "
            f"{page_limit}) with no extra-page probe — the walk "
            "may have stopped at the page cap with rows unseen."
        )
    return WalkCheck(
        complete=not reasons,
        reasons=reasons,
        rows_seen=len(rows),
    )


# -- deposit-detection attestations ------------------------------------------
# Program-level evidence that the event classifier in this module
# detects deposits for each supported program. Each entry is a REAL
# deposit transaction classified by :func:`classify_vault_event`
# (see research/signal_a/lp_deposit_detection.md §2). A measurement
# may carry ``deposit_detection_verified=True`` for its pool's
# program only on the basis of an entry here (or a newer entry
# recorded with the same evidence standard: a real deposit tx,
# saved raw, classified by this module).
DEPOSIT_DETECTION_ATTESTATIONS: dict[str, dict[str, Any]] = {
    "pumpswap": {
        "program": "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA",
        "deposit_signature": (
            "3Vx2b7bCFLGYfDjoEG4N6UXYd5HHDFH5WzoPDZEqorQ1D1Y7vAGYQ65"
            "TbkR3555TcrfugMTDyujdBK6xKQhQQ1Ko"
        ),
        "deposit_slot": 471377609,
        "deposit_block_time": 1795100292,
        "deposit_discriminator": "f223c68952e1f2b6",
        "withdraw_signature": (
            "LQ1TSwTfM6PmjM8mL9hKqTUCqqbfTNrk7y4ZJP6UmxV9kVPQHrj4VTA"
            "eGnksdXrS17Ju8p3eQXGLxNcRXoft8Lm"
        ),
        "evidence": (
            "evidence/route_c_validation_20261203/"
            "pumpswap_deposit_tx_3Vx2b7bC.json"
        ),
    },
    "raydium_amm_v4": {
        "program": "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8",
        "deposit_signature": (
            "4dA2R5u986jKnDHJ8rMKHBS1Vhd7DwvEmyCGmeHsTvm1htGxer5UJYW"
            "HpkPqQg3tMLhzUMkDy8yvB5z7ZMo5mNAg"
        ),
        "deposit_slot": 476621420,
        "deposit_block_time": 1796225831,
        "deposit_discriminator": "first data byte 3",
        "withdraw_signature": (
            "mDHQT6Q2MJjUjvw1otdMVvtYv8A9Hkh6LkS2YoGvxjqQjKhC4AepS9F"
            "3urfLsHbPZAdo1GUFXzNfnYfBoq2Gu8v"
        ),
        "evidence": (
            "evidence/route_c_validation_20261203/"
            "raydium_deposit_tx_4dA2R5u9.json"
        ),
    },
}


def deposit_detection_verified_for(program: str) -> dict[str, Any] | None:
    """The deposit-detection attestation for one program, or None.

    ``program`` is ``"pumpswap"`` or ``"raydium_amm_v4"``. Any
    other program has no attestation: deposit detection for it is
    UNVERIFIED and no measurement on it may classify EXACT on the
    basis of "no deposit found".
    """
    return DEPOSIT_DETECTION_ATTESTATIONS.get(program)
