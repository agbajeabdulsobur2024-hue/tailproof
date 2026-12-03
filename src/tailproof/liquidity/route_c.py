"""Route C — hybrid liquidity measurement (CoinGecko boundary trade +
public-RPC ``getTransaction``).

Method (verified on all five sample pools, 2 Dec 2026; see
tailproof-experiment/free-path/REPORT.md §3.3):

1. One CoinGecko ``trades/range`` call with ``to`` = T returns the
   newest trade ≤ T on page 1 (newest-first) — the boundary trade;
   its ``tx_hash`` is the boundary transaction.
2. One public-RPC ``getTransaction`` on that hash (with
   ``maxSupportedTransactionVersion: 1``) returns
   ``meta.postTokenBalances``, which include both vaults' balances
   immediately after that trade.
3. USD value uses the boundary trade's own ``price_from_in_usd`` /
   ``price_to_in_usd`` (SOL price and token price at T).

Vault identification (verified):

- PumpSwap vaults are token accounts owned by the pool account itself.
- Raydium AMM V4 vaults are owned by the pool authority
  ``5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1``.
- Multi-hop routes (e.g. a Jupiter route through two Raydium pools)
  put several authority-owned vaults of the same mint in one
  transaction, so owner+mint alone is ambiguous there. Vaults are
  therefore bound by address through the pool's own swap instruction
  (Raydium AMM V4: pool at accounts[1], vaults at accounts[4]/[5]
  for the 17-account Jupiter shape or accounts[5]/[6] for the
  18-account direct shape with ammTargetOrders at [4];
  PumpSwap: pool at accounts[0], vaults at accounts[7]/[8]) and the
  bound vaults are verified against ``postTokenBalances`` (owner +
  mint). See ``research/signal_a/multihop_diagnosis.md``. Anything
  ambiguous or unverified still fails loud, never guessed.

CURRENT LIMITATION — READ FIRST:
The boundary-trade balance is the pool's liquidity **seconds before
T, NOT proven exact L(T)**. An intervening deposit or withdrawal
between the boundary trade and T would change the reserves, and that
check is a separate investigation (track C) that has NOT been done.
Nothing in this module describes a boundary-trade balance as exact
L(T): results are labelled ``boundary_liquidity_usd`` with
``data_quality`` and a ``limitation`` note, and the docstring, field
names and report wording all carry this qualification. Do not remove
it without the intervening-activity check.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..experiments.eligibility import BoundaryTrade, attach_boundary_trade
from ..providers.coingecko.client import CoinGeckoClient, Trade
from ..providers.coingecko.errors import MissingDataError
from ..providers.solana_rpc.client import SolanaRpcClient, resolve_account_keys

logger = logging.getLogger(__name__)

WSOL_MINT = "So11111111111111111111111111111111111111112"
RAYDIUM_AMM_V4_AUTHORITY = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"
RAYDIUM_AMM_V4_PROGRAM_ID = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
PUMPSWAP_PROGRAM_ID = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"

# Swap-instruction layouts, VERIFIED against real transactions (see
# research/signal_a/multihop_diagnosis.md §6 and §11):
#
# - Raydium AMM V4 SwapBaseIn (instruction byte 0x09) appears in two
#   caller conventions. 17 accounts (Jupiter CPI): [tokenProgram,
#   pool, authority, openOrders, vaultA, vaultB, ...] — vaults at
#   [4]/[5]. 18 accounts (direct SDK call): [tokenProgram, pool,
#   authority, openOrders, targetOrders, vaultA, vaultB, ...] —
#   vaults at [5]/[6]. The extra account is ammTargetOrders (a
#   non-token PDA: it never appears in postTokenBalances). Which
#   convention applies is decided by the account-list length, never
#   by the caller.
# - PumpSwap swap: [pool, user, globalConfig, baseMint, quoteMint,
#   userBase, userQuote, poolBaseVault, poolQuoteVault, ...] — vaults
#   at [7]/[8], stable across the 17-account (inner) and 26-account
#   (top-level) shapes observed.
# Which vault is SOL vs token is decided by the balance mint, never
# by position. LP (deposit/withdraw) layouts DIFFER from the swap
# layouts above — do not reuse swap vault slots for LP instructions:
# PumpSwap deposit/withdraw vaults are at [9]/[10] (vs swap [7]/[8]);
# Raydium AMM V4 deposit/withdraw vaults are at [6]/[7] (vs swap
# [4]/[5] or [5]/[6]). VERIFIED on real deposit transactions (see
# research/signal_a/lp_deposit_detection.md): PumpSwap
# 3Vx2b7bCFLGYfDjoEG4N6UXYd5HHDFH5WzoPDZEqorQ1D1Y7vAGYQ65TbkR3555TcrfugMTDyujdBK6xKQhQQ1Ko
# and Raydium AMM V4
# 4dA2R5u986jKnDHJ8rMKHBS1Vhd7DwvEmyCGmeHsTvm1htGxer5UJYWHpkPqQg3tMLhzUMkDy8yvB5z7ZMo5mNAg.
# Every layout-derived vault is still verified against
# postTokenBalances (owner + mint) before use, so a non-swap
# instruction can only fail loud, never inject a wrong vault.
# Raydium CPMM / CLMM layouts are NOT in this table: no CPMM/CLMM
# transaction exists in repo evidence and their vault ownership is
# unestablished, so they are not guessed (see the diagnosis §6.4).
_RAYDIUM_AMM_V4_LAYOUTS: dict[int, tuple[int, tuple[int, int]]] = {
    17: (1, (4, 5)),
    18: (1, (5, 6)),
}
_PUMPSWAP_LAYOUT: tuple[int, tuple[int, int]] = (0, (7, 8))


def _layout_for(
    program_id: str, n_accounts: int
) -> tuple[int, tuple[int, int]] | None:
    """(pool position, vault positions) for a known swap instruction.

    Returns None for unknown programs, unknown account-list lengths,
    or PumpSwap instructions too short to hold the vault positions —
    such instructions are skipped, never interpreted.
    """
    if program_id == RAYDIUM_AMM_V4_PROGRAM_ID:
        return _RAYDIUM_AMM_V4_LAYOUTS.get(n_accounts)
    if program_id == PUMPSWAP_PROGRAM_ID:
        return _PUMPSWAP_LAYOUT if n_accounts >= 9 else None
    return None

LIMITATION_NOTE = (
    "Boundary-trade balance: liquidity seconds before T, NOT proven exact "
    "L(T). An intervening deposit/withdrawal between the boundary trade "
    "and T would change it; that check has not been done."
)


class VaultIdentificationError(MissingDataError):
    """The two pool vaults could not be identified unambiguously."""


@dataclass
class VaultBalance:
    """One vault's post-transaction balance from a boundary transaction."""

    address: str
    mint: str
    owner: str
    raw_amount: str  # base units, as returned by the RPC
    ui_amount: Decimal
    decimals: int


@dataclass
class VaultIdentification:
    """Structured evidence for how the two vaults were identified.

    Returned by :func:`identify_vaults` and attached to
    :class:`RouteCResult` as ``vault_evidence``. A returned instance
    always has every entry of ``checks`` True — a failed check raises
    instead of returning. ``candidate_*_vaults`` list every
    owner+mint-matching vault address seen in ``postTokenBalances``
    before resolution, so a length > 1 records that the transaction
    was ambiguous (e.g. multi-hop / multi-pool) and had to be
    resolved by instruction, not by owner+mint alone.
    """

    pool: str
    token_mint: str
    method: str  # "instruction_layout" | "owner_unique"
    sol_vault: VaultBalance
    token_vault: VaultBalance
    pool_instructions: list[str]  # program ids of swap instructions naming this pool
    candidate_sol_vaults: list[str]
    candidate_token_vaults: list[str]
    checks: dict[str, bool]


@dataclass
class RouteCResult:
    """Structured result of a Route C measurement.

    ``boundary_liquidity_usd`` is the sum of the two sides' USD values
    at the boundary trade — see the module docstring: this is the
    liquidity seconds before T, NOT proven exact L(T).
    """

    pool: str
    token_mint: str
    horizon_iso: str  # T (creation+24h)
    boundary_tx_hash: str
    boundary_block_timestamp: str
    boundary_seconds_before_t: float | None
    signature: str
    slot: int | None
    block_time: int | None
    sol_vault: VaultBalance
    token_vault: VaultBalance
    sol_usd: Decimal
    token_usd: Decimal
    boundary_liquidity_usd: Decimal
    side_gap_pct: Decimal  # |sol-token| / (sol+token) * 100 (report convention)
    data_quality: str  # "ok" | "large_side_gap" | "stale_boundary"
    limitation: str = LIMITATION_NOTE
    raw_transaction: dict = field(default_factory=dict, repr=False)
    vault_evidence: VaultIdentification | None = None
    # D-18: the boundary Trade saved with the measurement (original
    # prices + timestamp + slot + signature). Built in
    # measure_boundary_liquidity from the live trade and the RPC
    # transaction; without it the eligibility gate admits nothing.
    boundary_trade: BoundaryTrade | None = None

    def to_dict(self) -> dict:
        """JSON-serialisable form (Decimals as strings, raw tx included)."""
        data = asdict(self)
        for key in ("sol_usd", "token_usd", "boundary_liquidity_usd", "side_gap_pct"):
            data[key] = str(data[key])
        data["sol_vault"]["ui_amount"] = str(data["sol_vault"]["ui_amount"])
        data["token_vault"]["ui_amount"] = str(data["token_vault"]["ui_amount"])
        evidence = data.get("vault_evidence")
        if evidence is not None:
            for vault_key in ("sol_vault", "token_vault"):
                evidence[vault_key]["ui_amount"] = str(
                    evidence[vault_key]["ui_amount"]
                )
        # The boundary Trade is stamped via attach_boundary_trade so
        # the serialised record carries exactly the D-18 record the
        # eligibility gate requires. asdict() already rendered the
        # dataclass to a dict; attach_boundary_trade re-stamps it
        # from the validated BoundaryTrade, replacing that rendering
        # with the canonical to_dict() form (Decimals as strings).
        if self.boundary_trade is not None:
            data.pop("boundary_trade", None)
            data = attach_boundary_trade(data, self.boundary_trade)
        else:
            data.pop("boundary_trade", None)
        return data


def _account_address(tx: dict, index: int) -> str:
    keys = resolve_account_keys(tx)
    if index < 0 or index >= len(keys):
        raise VaultIdentificationError(
            f"postTokenBalances index {index} out of range "
            f"({len(keys)} resolved account keys, incl. ALT-loaded)"
        )
    return keys[index]


def _instruction_accounts(
    instruction: dict, resolved_keys: list[str]
) -> list[str] | None:
    """Account addresses of one instruction, or None if unusable.

    ``jsonParsed`` instructions carry string addresses in
    ``accounts``; non-parsed encodings carry numeric indices, which
    are mapped through the resolved account table (static keys +
    ALT-loaded addresses). Parsed instructions (spl-token etc.) have
    no ``accounts`` list and return None. An instruction whose
    accounts cannot be resolved is skipped, never guessed.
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


def _all_instructions(tx: dict) -> list[tuple[str, list[str] | None]]:
    """(programId, accounts) for every top-level + inner instruction.

    Aggregator instructions (e.g. Jupiter ``SharedAccountsRoute``)
    are included in the list but never match a swap layout, so they
    cannot resolve a pool — only a known AMM program's own swap
    instruction can, one pool per instruction.
    """
    message = (tx.get("transaction") or {}).get("message") or {}
    resolved_keys = resolve_account_keys(tx)
    found: list[tuple[str, list[str] | None]] = []
    for instruction in message.get("instructions") or []:
        if isinstance(instruction, dict):
            found.append((
                instruction.get("programId", ""),
                _instruction_accounts(instruction, resolved_keys),
            ))
    meta = tx.get("meta") or {}
    for inner in meta.get("innerInstructions") or []:
        for instruction in (inner or {}).get("instructions") or []:
            if isinstance(instruction, dict):
                found.append((
                    instruction.get("programId", ""),
                    _instruction_accounts(instruction, resolved_keys),
                ))
    return found


def _balance_vault(
    tx: dict, balances: list[dict], address: str
) -> VaultBalance | None:
    """The ``VaultBalance`` for one vault address, or None if absent."""
    for entry in balances:
        if not isinstance(entry, dict):
            continue
        try:
            entry_address = _account_address(tx, int(entry.get("accountIndex", -1)))
        except VaultIdentificationError:
            continue
        if entry_address != address:
            continue
        amount = entry.get("uiTokenAmount") or {}
        ui = amount.get("uiAmountString")
        if ui is None:
            return None
        return VaultBalance(
            address=address,
            mint=entry.get("mint", ""),
            owner=entry.get("owner", ""),
            raw_amount=str(amount.get("amount", "")),
            ui_amount=Decimal(str(ui)),
            decimals=int(amount.get("decimals", 0)),
        )
    return None


def _owner_candidates(
    tx: dict, balances: list[dict], pool_address: str, token_mint: str
) -> tuple[list[VaultBalance], list[VaultBalance]]:
    """Owner+mint vault candidates (the pre-fix rule, as evidence)."""
    owners = {pool_address, RAYDIUM_AMM_V4_AUTHORITY}
    sol_vaults: list[VaultBalance] = []
    token_vaults: list[VaultBalance] = []
    for entry in balances:
        if not isinstance(entry, dict):
            continue
        owner = entry.get("owner")
        if owner not in owners:
            continue
        amount = entry.get("uiTokenAmount") or {}
        ui = amount.get("uiAmountString")
        if ui is None:
            continue
        vault = VaultBalance(
            address=_account_address(tx, int(entry.get("accountIndex", -1))),
            mint=entry.get("mint", ""),
            owner=owner,
            raw_amount=str(amount.get("amount", "")),
            ui_amount=Decimal(str(ui)),
            decimals=int(amount.get("decimals", 0)),
        )
        if vault.mint == WSOL_MINT:
            sol_vaults.append(vault)
        elif vault.mint == token_mint:
            token_vaults.append(vault)
    return sol_vaults, token_vaults


def identify_vaults(
    tx: dict, pool_address: str, token_mint: str
) -> VaultIdentification:
    """Identify the SOL and token vaults for one pool, with evidence.

    Deterministic and fail-loud; never guesses a vault address and
    never uses another pool's balances:

    - Layer 1 (``instruction_layout``): a known AMM swap instruction
      (Raydium AMM V4, PumpSwap — see ``_layout_for``) whose pool
      position equals ``pool_address`` binds the vault addresses.
      Every pool-matching instruction must agree on the same pair.
      Each bound vault is then verified in ``postTokenBalances``
      (owner is the pool or the Raydium AMM V4 authority; mint is
      WSOL or the token mint; exactly one of each). This resolves
      multi-hop routes, where several pools share one authority and
      owner+mint alone is ambiguous.
    - Layer 2 (``owner_unique``): if no swap instruction names the
      pool, the owner+mint scan is accepted only when it yields
      exactly one SOL vault and exactly one token vault.
    - Anything else raises :class:`VaultIdentificationError`:
      conflicting layout instructions, layout vaults failing
      balance verification, ambiguous owner matches with no
      resolving instruction, missing balances, or an out-of-range
      account index.
    """
    meta = tx.get("meta") or {}
    balances = meta.get("postTokenBalances")
    if not isinstance(balances, list):
        raise VaultIdentificationError("transaction has no postTokenBalances")
    sol_cands, token_cands = _owner_candidates(tx, balances, pool_address, token_mint)

    # Layer 1 — bind vaults by address through the pool's swap instruction.
    layout_pairs: dict[tuple[str, str], str] = {}
    for program_id, accounts in _all_instructions(tx):
        if accounts is None:
            continue
        layout = _layout_for(program_id, len(accounts))
        if layout is None:
            continue
        pool_pos, vault_pos = layout
        if len(accounts) <= max(pool_pos, vault_pos[0], vault_pos[1]):
            continue
        if accounts[pool_pos] != pool_address:
            continue
        pair = (accounts[vault_pos[0]], accounts[vault_pos[1]])
        layout_pairs.setdefault(pair, program_id)
    if layout_pairs:
        if len(layout_pairs) > 1:
            raise VaultIdentificationError(
                f"conflicting swap instructions for pool {pool_address}: "
                f"{len(layout_pairs)} distinct vault pairs "
                f"{sorted(layout_pairs)}; refusing to choose"
            )
        (vault_a, vault_b), program_id = next(iter(layout_pairs.items()))
        first = _balance_vault(tx, balances, vault_a)
        second = _balance_vault(tx, balances, vault_b)
        if first is None or second is None:
            missing = vault_a if first is None else vault_b
            raise VaultIdentificationError(
                f"swap instruction for pool {pool_address} names vault "
                f"{missing}, which has no postTokenBalances entry; "
                "refusing to use an unverified vault"
            )
        by_mint = {first.mint: first, second.mint: second}
        sol_vault = by_mint.get(WSOL_MINT)
        token_vault = by_mint.get(token_mint)
        checks = {
            "sol_owner_ok": sol_vault is not None
            and sol_vault.owner in {pool_address, RAYDIUM_AMM_V4_AUTHORITY},
            "sol_mint_ok": sol_vault is not None and sol_vault.mint == WSOL_MINT,
            "token_owner_ok": token_vault is not None
            and token_vault.owner in {pool_address, RAYDIUM_AMM_V4_AUTHORITY},
            "token_mint_ok": token_vault is not None
            and token_vault.mint == token_mint,
            "layout_vaults_agree": True,
            "balances_reconciled": sol_vault is not None and token_vault is not None,
        }
        if not all(checks.values()):
            raise VaultIdentificationError(
                f"swap-instruction vaults for pool {pool_address} failed "
                f"balance verification: {checks}; vaults "
                f"{vault_a} ({first.mint}, owner {first.owner}) and "
                f"{vault_b} ({second.mint}, owner {second.owner})"
            )
        return VaultIdentification(
            pool=pool_address,
            token_mint=token_mint,
            method="instruction_layout",
            sol_vault=sol_vault,
            token_vault=token_vault,
            pool_instructions=sorted({program_id}),
            candidate_sol_vaults=[v.address for v in sol_cands],
            candidate_token_vaults=[v.address for v in token_cands],
            checks=checks,
        )

    # Layer 2 — no swap instruction names this pool: accept the
    # owner+mint scan only when it is unambiguous.
    if len(sol_cands) != 1 or len(token_cands) != 1:
        raise VaultIdentificationError(
            f"expected exactly 1 SOL vault and 1 token vault for pool "
            f"{pool_address}; found {len(sol_cands)} SOL and "
            f"{len(token_cands)} token vaults among pool/authority-owned "
            "balances, and no swap instruction names this pool"
        )
    sol_vault, token_vault = sol_cands[0], token_cands[0]
    return VaultIdentification(
        pool=pool_address,
        token_mint=token_mint,
        method="owner_unique",
        sol_vault=sol_vault,
        token_vault=token_vault,
        pool_instructions=[],
        candidate_sol_vaults=[v.address for v in sol_cands],
        candidate_token_vaults=[v.address for v in token_cands],
        checks={
            "sol_owner_ok": True,
            "sol_mint_ok": True,
            "token_owner_ok": True,
            "token_mint_ok": True,
            "layout_vaults_agree": True,
            "balances_reconciled": True,
        },
    )


def find_vaults(tx: dict, pool_address: str, token_mint: str) -> tuple[VaultBalance, VaultBalance]:
    """Identify the SOL and token vaults in ``meta.postTokenBalances``.

    Delegates to :func:`identify_vaults` and returns its two vaults,
    keeping the original ``(sol_vault, token_vault)`` return shape.
    Multi-hop Raydium routes are resolved by the pool's swap
    instruction (vault-by-address); anything ambiguous or unverified
    raises :class:`VaultIdentificationError` (missing/ambiguous data
    is recorded as such, never guessed).
    """
    identification = identify_vaults(tx, pool_address, token_mint)
    return identification.sol_vault, identification.token_vault


def value_vaults(trade: Trade, sol_vault: VaultBalance, token_vault: VaultBalance) -> tuple[Decimal, Decimal]:
    """USD value of both vaults using the boundary trade's own prices.

    ``price_from_in_usd`` prices the trade's ``from`` token and
    ``price_to_in_usd`` the ``to`` token; the WSOL side is whichever
    side's token address is the WSOL mint. The vault balance is
    authoritative for amounts (the trade amounts are not used).
    """
    if trade.price_from_in_usd is None or trade.price_to_in_usd is None:
        raise MissingDataError(
            f"boundary trade {trade.tx_hash} lacks USD prices"
        )
    prices = {
        trade.from_token_address: trade.price_from_in_usd,
        trade.to_token_address: trade.price_to_in_usd,
    }
    sol_price = prices.get(WSOL_MINT)
    token_price = prices.get(token_vault.mint)
    if sol_price is None or token_price is None:
        raise MissingDataError(
            "boundary trade does not price both the WSOL side and the "
            f"token side (from={trade.from_token_address}, "
            f"to={trade.to_token_address})"
        )
    return sol_vault.ui_amount * sol_price, token_vault.ui_amount * token_price


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def measure_boundary_liquidity(
    *,
    pool_address: str,
    token_mint: str,
    creation_iso: str,
    horizon_iso: str | None = None,
    network: str = "solana",
    coingecko: CoinGeckoClient,
    rpc: SolanaRpcClient,
) -> RouteCResult:
    """Run Route C for one pool at one horizon.

    ``creation_iso`` is the pool's ``pool_created_at``; ``horizon_iso``
    defaults to creation+24h. ``from`` is minute-truncated (the
    probe-verified form; over-inclusion at the head is harmless for a
    newest-trade lookup). ``to`` is passed at FULL precision: the
    client widens it to the ceiling minute for the API call and filters
    client-side to trades <= T, so trades in the final partial minute
    [minute(T), T] are no longer missed (accuracy investigation,
    2 Dec 2026: the minute-truncated form missed 23 trades for ACT,
    2 for JOB, 2 for ABR and the true boundary trade for Pnut).
    Returns a :class:`RouteCResult` whose ``boundary_liquidity_usd``
    is the liquidity seconds before T — NOT proven exact L(T).
    """
    created = _parse_iso(creation_iso)
    horizon = _parse_iso(horizon_iso) if horizon_iso else created + timedelta(hours=24)
    from_iso = created.strftime("%Y-%m-%dT%H:%M")
    to_iso = horizon.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    trade = coingecko.last_trade_at_or_before(
        pool_address, from_iso, to_iso, network=network
    )
    if trade is None:
        raise MissingDataError(
            f"no trades in [{from_iso}, {to_iso}) for pool {pool_address}; "
            "boundary trade is missing, not zero"
        )
    tx = rpc.get_transaction(trade.tx_hash)
    identification = identify_vaults(tx, pool_address, token_mint)
    sol_vault, token_vault = identification.sol_vault, identification.token_vault
    sol_usd, token_usd = value_vaults(trade, sol_vault, token_vault)
    total = sol_usd + token_usd
    side_gap = (abs(sol_usd - token_usd) / total * 100) if total else Decimal("0")

    boundary_dt = _parse_iso(trade.block_timestamp) if trade.block_timestamp else None
    seconds_before = (
        (horizon - boundary_dt).total_seconds() if boundary_dt else None
    )
    quality = "ok"
    if side_gap > 2:
        quality = "large_side_gap"
    if seconds_before is not None and seconds_before > 300:
        quality = "stale_boundary"

    result = RouteCResult(
        pool=pool_address,
        token_mint=token_mint,
        horizon_iso=horizon.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        boundary_tx_hash=trade.tx_hash,
        boundary_block_timestamp=trade.block_timestamp,
        boundary_seconds_before_t=seconds_before,
        signature=trade.tx_hash,
        slot=tx.get("slot"),
        block_time=tx.get("blockTime"),
        sol_vault=sol_vault,
        token_vault=token_vault,
        sol_usd=sol_usd,
        token_usd=token_usd,
        boundary_liquidity_usd=total,
        side_gap_pct=side_gap,
        data_quality=quality,
        raw_transaction=tx,
        vault_evidence=identification,
    )
    # D-18: save the boundary Trade with the measurement (original
    # prices + timestamp + slot + signature) so the eligibility
    # gate can admit it. The prices come from the trade; the slot
    # and block time come from the RPC transaction (the CoinGecko
    # Trade carries no slot). If the transaction carries no integer
    # slot, no Trade can be validly stamped: the measurement is
    # returned without one (and the gate will refuse it) rather
    # than stamping a half-record.
    slot = tx.get("slot")
    block_time = tx.get("blockTime")
    if isinstance(slot, int) and not isinstance(slot, bool):
        try:
            result.boundary_trade = BoundaryTrade(
                signature=trade.tx_hash,
                block_timestamp=trade.block_timestamp,
                slot=slot,
                price_from_in_usd=trade.price_from_in_usd,
                price_to_in_usd=trade.price_to_in_usd,
                block_time=(
                    block_time if isinstance(block_time, int)
                    and not isinstance(block_time, bool) else None
                ),
                kind=trade.kind,
                volume_in_usd=trade.volume_in_usd,
                from_token_address=trade.from_token_address,
                to_token_address=trade.to_token_address,
                from_token_amount=trade.from_token_amount,
                to_token_amount=trade.to_token_amount,
                pool=pool_address,
                horizon_iso=result.horizon_iso,
            )
            # Validate the stamped record round-trips through the
            # gate's own reader before the result leaves here: a
            # BoundaryTrade that cannot be re-validated from its
            # serialised form is not stamped at all.
            BoundaryTrade.from_dict(result.boundary_trade.to_dict())
            attach_boundary_trade(result.to_dict(), result.boundary_trade)
        except (ValueError, TypeError) as exc:
            logger.warning(
                "Route C pool=%s boundary Trade could not be stamped "
                "(D-18): %s; measurement returned without it and the "
                "eligibility gate will refuse it",
                pool_address, exc,
            )
            result.boundary_trade = None
    else:
        logger.warning(
            "Route C pool=%s RPC transaction carries no integer slot; "
            "boundary Trade not stamped (D-18) and the eligibility "
            "gate will refuse this measurement",
            pool_address,
        )
    logger.info(
        "Route C pool=%s boundary_liquidity_usd=%s side_gap_pct=%s quality=%s",
        pool_address, f"{total:.2f}", f"{side_gap:.2f}", quality,
    )
    return result


def save_evidence(result: RouteCResult, path: str | Path) -> Path:
    """Persist a Route C result + raw transaction JSON as evidence."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_dict(), indent=2))
    return path
