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

from ..providers.coingecko.client import CoinGeckoClient, Trade
from ..providers.coingecko.errors import MissingDataError
from ..providers.solana_rpc.client import SolanaRpcClient

logger = logging.getLogger(__name__)

WSOL_MINT = "So11111111111111111111111111111111111111112"
RAYDIUM_AMM_V4_AUTHORITY = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"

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

    def to_dict(self) -> dict:
        """JSON-serialisable form (Decimals as strings, raw tx included)."""
        data = asdict(self)
        for key in ("sol_usd", "token_usd", "boundary_liquidity_usd", "side_gap_pct"):
            data[key] = str(data[key])
        data["sol_vault"]["ui_amount"] = str(data["sol_vault"]["ui_amount"])
        data["token_vault"]["ui_amount"] = str(data["token_vault"]["ui_amount"])
        return data


def _account_address(tx: dict, index: int) -> str:
    keys = (tx.get("transaction") or {}).get("message", {}).get("accountKeys") or []
    if index >= len(keys):
        raise VaultIdentificationError(
            f"postTokenBalances index {index} out of range "
            f"({len(keys)} account keys)"
        )
    key = keys[index]
    return key if isinstance(key, str) else key.get("pubkey", "")


def find_vaults(tx: dict, pool_address: str, token_mint: str) -> tuple[VaultBalance, VaultBalance]:
    """Identify the SOL and token vaults in ``meta.postTokenBalances``.

    A vault is a balance whose ``owner`` is the pool account (PumpSwap)
    or the Raydium AMM V4 authority. Exactly one WSOL vault and exactly
    one token-mint vault must match; anything else raises
    :class:`VaultIdentificationError` (missing/ambiguous data is
    recorded as such, never guessed).
    """
    meta = tx.get("meta") or {}
    balances = meta.get("postTokenBalances")
    if not isinstance(balances, list):
        raise VaultIdentificationError("transaction has no postTokenBalances")
    owners = {pool_address, RAYDIUM_AMM_V4_AUTHORITY}
    sol_vaults: list[VaultBalance] = []
    token_vaults: list[VaultBalance] = []
    for entry in balances:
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
    if len(sol_vaults) != 1 or len(token_vaults) != 1:
        raise VaultIdentificationError(
            f"expected exactly 1 SOL vault and 1 token vault for pool "
            f"{pool_address}; found {len(sol_vaults)} SOL and "
            f"{len(token_vaults)} token vaults among pool/authority-owned "
            "balances"
        )
    return sol_vaults[0], token_vaults[0]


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
    sol_vault, token_vault = find_vaults(tx, pool_address, token_mint)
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
