"""Independent Solana pool discovery (WS7 gap 46).

When CoinGecko is unavailable, pools for a mint are discovered
on-chain from the public Solana RPC with ``getProgramAccounts``
against the two DEX programs in the D-19 measurement scope:

- Raydium AMM V4 (``675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8``):
  ``LIQUIDITY_STATE_LAYOUT_V4`` (752 bytes, @raydium-io/raydium-sdk;
  verified against the SDK layout mirror in raydium_py and the
  Raydium AMM v4 account docs, Dec 2026). Field offsets used:
  ``poolOpenTime`` u64 @224, base vault (``poolCoinTokenAccount``)
  @336, quote vault (``poolPcTokenAccount``) @368, base mint
  (``coinMintAddress``) @400, quote mint (``pcMintAddress``) @432,
  LP mint @464. The memcmp filter is the mint's raw 32 bytes at
  offset 400 (base58-encoded, which is the mint address itself).
- PumpSwap (``pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA``):
  Anchor ``Pool`` account (min 244 bytes; field order verified
  against the PumpSwap docs: discriminator 8, ``pool_bump`` u8 @8,
  ``index`` u16 @9, ``creator`` @11, ``base_mint`` @43,
  ``quote_mint`` @75, ``lp_mint`` @107,
  ``pool_base_token_account`` @139, ``pool_quote_token_account``
  @171, ``lp_supply`` u64 @203; the 8+1+2+32*6+8+32 = 243-byte
  prefix plus the 1-byte ``is_mayhem_mode`` flag = 244 total
  cross-checks the offsets). The memcmp filter is the mint at
  offset 43. A PumpSwap pool carries no creation timestamp, so
  ``pool_created_at`` is UNKNOWN for PumpSwap pools found here.

Rules:

- Only these two programs are searched. Pools on any other
  program are not discovered here — absence from the result is
  never proof no other pools exist, and the report must say so.
- Every parsed account is verified: the parsed base mint must
  equal the queried mint (the memcmp filter is a server-side
  hint, not proof), and every vault balance is read from the
  vault token account and checked against the mint the pool
  account names before it is trusted.
- Vault balances are CURRENT observations (raw token units, at
  the observation time), never a T-anchored liquidity
  measurement and never a USD value: no market price exists in
  degraded mode. Route C does not run on these pools.
- Nothing here raises for a failed program lookup: a program
  whose ``getProgramAccounts`` fails is recorded as an error on
  the discovery result (``UNKNOWN`` for that program), and the
  other program is still attempted. The public endpoint
  rate-limits ``getProgramAccounts``; a failure is a coverage
  gap, never a negative finding.
- No CoinGecko call is made anywhere in this module.
"""

from __future__ import annotations

import base64
import binascii
import logging
import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .client import base58_decode, base58_encode, parse_spl_token_account

__all__ = [
    "PUMPSWAP_PROGRAM_ID",
    "RAYDIUM_AMM_V4_PROGRAM_ID",
    "SolanaPool",
    "SolanaPoolDiscovery",
    "collect_pool_vault_balances",
    "discover_pools_for_mint",
    "parse_pumpswap_pool",
    "parse_raydium_amm_v4_pool",
]

logger = logging.getLogger("tailproof.engine")

RAYDIUM_AMM_V4_PROGRAM_ID = (
    "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
)
PUMPSWAP_PROGRAM_ID = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"

# Raydium AMM V4 LIQUIDITY_STATE_LAYOUT_V4: 752 bytes.
_RAYDIUM_STATE_LEN = 752
_RAYDIUM_POOL_OPEN_TIME_OFFSET = 224
_RAYDIUM_BASE_VAULT_OFFSET = 336
_RAYDIUM_QUOTE_VAULT_OFFSET = 368
_RAYDIUM_BASE_MINT_OFFSET = 400
_RAYDIUM_QUOTE_MINT_OFFSET = 432
_RAYDIUM_LP_MINT_OFFSET = 464

# PumpSwap Anchor Pool account: min 244 bytes.
_PUMPSWAP_STATE_MIN_LEN = 244
_PUMPSWAP_BASE_MINT_OFFSET = 43
_PUMPSWAP_QUOTE_MINT_OFFSET = 75
_PUMPSWAP_LP_MINT_OFFSET = 107
_PUMPSWAP_BASE_VAULT_OFFSET = 139
_PUMPSWAP_QUOTE_VAULT_OFFSET = 171

# Bounded vault-balance reads: a mint with many pools must not
# turn one degraded investigation into an unbounded RPC walk.
# Balances are read for the earliest pools first; the cap and
# any skipped pools are recorded on the discovery result.
MAX_VAULT_BALANCE_POOLS = 10


def _pubkey(data: bytes, offset: int) -> str:
    return base58_encode(data[offset:offset + 32])


def _iso_from_unix(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    try:
        return datetime.fromtimestamp(
            seconds, tz=timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError, OSError):
        return None


@dataclass
class SolanaPool:
    """One pool discovered on-chain, with its current vault facts."""

    address: str
    dex: str  # "raydium" | "pumpswap"
    base_mint: str
    quote_mint: str
    base_vault: str
    quote_vault: str
    lp_mint: str | None = None
    pool_open_time: int | None = None
    pool_created_at: str | None = None
    # Current vault balances (raw token units), read from the
    # vault token accounts at ``vault_balances_observed_at``.
    # None when not read (cap reached) or the read failed; the
    # failure is recorded in ``vault_balance_error`` and is never
    # a zero.
    base_vault_amount_raw: int | None = None
    quote_vault_amount_raw: int | None = None
    vault_balances_observed_at: str | None = None
    vault_balances_verified: bool | None = None
    vault_balance_error: str | None = None

    @property
    def is_base_side(self) -> bool:
        return bool(self.base_mint)

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "dex": self.dex,
            "base_mint": self.base_mint,
            "quote_mint": self.quote_mint,
            "base_vault": self.base_vault,
            "quote_vault": self.quote_vault,
            "lp_mint": self.lp_mint,
            "pool_open_time": self.pool_open_time,
            "pool_created_at": self.pool_created_at,
            "base_vault_amount_raw": self.base_vault_amount_raw,
            "quote_vault_amount_raw": self.quote_vault_amount_raw,
            "vault_balances_observed_at": (
                self.vault_balances_observed_at
            ),
            "vault_balances_verified": self.vault_balances_verified,
            "vault_balance_error": self.vault_balance_error,
        }


@dataclass
class SolanaPoolDiscovery:
    """Everything one on-chain pool search established."""

    mint: str
    pools: list[SolanaPool] = field(default_factory=list)
    attempted_programs: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    vault_balance_pools_read: int = 0
    vault_balance_pools_skipped: int = 0

    def to_dict(self) -> dict:
        return {
            "mint": self.mint,
            "pools": [p.to_dict() for p in self.pools],
            "attempted_programs": list(self.attempted_programs),
            "errors": dict(self.errors),
            "vault_balance_pools_read": self.vault_balance_pools_read,
            "vault_balance_pools_skipped": (
                self.vault_balance_pools_skipped
            ),
        }


def parse_raydium_amm_v4_pool(data: bytes, address: str) -> dict | None:
    """Parse a Raydium AMM V4 pool state account, or None.

    None when the data is not a 752-byte AmmInfo account. The
    caller verifies the parsed base mint against the queried
    mint; this function only decodes.
    """
    if len(data) < _RAYDIUM_STATE_LEN:
        return None
    pool_open_time = struct.unpack_from(
        "<Q", data, _RAYDIUM_POOL_OPEN_TIME_OFFSET
    )[0]
    return {
        "address": address,
        "dex": "raydium",
        "base_mint": _pubkey(data, _RAYDIUM_BASE_MINT_OFFSET),
        "quote_mint": _pubkey(data, _RAYDIUM_QUOTE_MINT_OFFSET),
        "base_vault": _pubkey(data, _RAYDIUM_BASE_VAULT_OFFSET),
        "quote_vault": _pubkey(data, _RAYDIUM_QUOTE_VAULT_OFFSET),
        "lp_mint": _pubkey(data, _RAYDIUM_LP_MINT_OFFSET),
        "pool_open_time": pool_open_time or None,
        "pool_created_at": _iso_from_unix(pool_open_time or None),
    }


def parse_pumpswap_pool(data: bytes, address: str) -> dict | None:
    """Parse a PumpSwap Pool account, or None.

    None when the data is shorter than the 244-byte minimum.
    A PumpSwap pool carries no creation timestamp, so
    ``pool_open_time`` / ``pool_created_at`` are None.
    """
    if len(data) < _PUMPSWAP_STATE_MIN_LEN:
        return None
    return {
        "address": address,
        "dex": "pumpswap",
        "base_mint": _pubkey(data, _PUMPSWAP_BASE_MINT_OFFSET),
        "quote_mint": _pubkey(data, _PUMPSWAP_QUOTE_MINT_OFFSET),
        "base_vault": _pubkey(data, _PUMPSWAP_BASE_VAULT_OFFSET),
        "quote_vault": _pubkey(data, _PUMPSWAP_QUOTE_VAULT_OFFSET),
        "lp_mint": _pubkey(data, _PUMPSWAP_LP_MINT_OFFSET),
        "pool_open_time": None,
        "pool_created_at": None,
    }


def _decode_account_data(item: dict) -> bytes | None:
    """Base64 account data from a getProgramAccounts item."""
    account = item.get("account") if isinstance(item, dict) else None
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


def _discover_program(
    rpc, *, program_id: str, dex: str, mint: str, memcmp_offset: int,
    parse,
) -> tuple[list[SolanaPool], str | None]:
    """One program's pools for a mint, or ([], error reason).

    Never raises: transport/RPC failures are returned as the
    error string so the other program is still attempted and the
    failure is recorded as UNKNOWN coverage for this program.
    """
    try:
        mint_bytes = base58_decode(mint)
    except ValueError:
        return [], f"invalid mint address for {dex} discovery"
    filters = [{"memcmp": {"offset": memcmp_offset, "bytes": mint}}]
    try:
        items = rpc.get_program_accounts(program_id, filters)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        logger.warning(
            "Solana pool discovery failed for program %s: %s",
            program_id, exc,
        )
        return [], (
            f"Solana pool discovery for {dex} failed: "
            f"{exc.__class__.__name__}"
        )
    pools: list[SolanaPool] = []
    seen: set[str] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        address = item.get("pubkey")
        if not isinstance(address, str) or address in seen:
            continue
        raw = _decode_account_data(item)
        if raw is None:
            continue
        parsed = parse(raw, address)
        if parsed is None:
            continue
        # Defence in depth: the memcmp filter is a server-side
        # hint; only a pool whose parsed base mint IS the queried
        # mint is a pool of this token.
        if parsed["base_mint"] != mint:
            continue
        seen.add(address)
        pools.append(SolanaPool(**parsed))
    return pools, None


def discover_pools_for_mint(rpc, mint: str) -> SolanaPoolDiscovery:
    """Discover Raydium AMM V4 + PumpSwap pools for a mint, on-chain.

    Never raises. A failed program lookup is recorded in
    ``errors`` (that program's coverage is UNKNOWN); the other
    program is still attempted. Pools are ordered earliest
    creation first, pools without a known creation time last
    (mirroring the CoinGecko resolver's ordering).
    """
    discovery = SolanaPoolDiscovery(mint=mint)
    programs = (
        (
            RAYDIUM_AMM_V4_PROGRAM_ID, "raydium",
            _RAYDIUM_BASE_MINT_OFFSET, parse_raydium_amm_v4_pool,
        ),
        (
            PUMPSWAP_PROGRAM_ID, "pumpswap",
            _PUMPSWAP_BASE_MINT_OFFSET, parse_pumpswap_pool,
        ),
    )
    for program_id, dex, offset, parse in programs:
        discovery.attempted_programs.append(dex)
        pools, error = _discover_program(
            rpc, program_id=program_id, dex=dex, mint=mint,
            memcmp_offset=offset, parse=parse,
        )
        if error is not None:
            discovery.errors[dex] = error
        discovery.pools.extend(pools)
    discovery.pools.sort(
        key=lambda p: (
            p.pool_created_at is None, p.pool_created_at or ""
        )
    )
    return discovery


def _read_vault_balance(rpc, *, vault: str, expected_mint: str) -> tuple[int | None, str | None]:
    """Current raw balance of one vault token account.

    Returns ``(amount, None)`` on success, ``(None, reason)``
    when the account is missing, unparseable, or holds a
    different mint than the pool account names. Never raises.
    """
    try:
        account = rpc.get_account_info(vault)
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        return None, f"vault lookup failed: {exc.__class__.__name__}"
    if account is None:
        return None, "vault account was not established"
    data = account.get("data")
    if not isinstance(data, list) or not data:
        return None, "vault account data was not returned"
    raw_b64 = data[0]
    if not isinstance(raw_b64, str):
        return None, "vault account data was not returned"
    try:
        raw = base64.b64decode(raw_b64, validate=True)
    except (ValueError, binascii.Error):
        return None, "vault account data could not be decoded"
    try:
        parsed = parse_spl_token_account(raw)
    except ValueError:
        return None, "vault account is not a token account"
    if parsed["mint"] != expected_mint:
        return (
            None,
            "vault holds a different mint than the pool account names",
        )
    return parsed["amount"], None


def collect_pool_vault_balances(
    rpc, pools: list[SolanaPool], *, max_pools: int = MAX_VAULT_BALANCE_POOLS
) -> list[SolanaPool]:
    """Read current vault balances for up to ``max_pools`` pools.

    Mutates and returns the pool list. Pools past the cap keep
    ``None`` balances with ``vault_balance_error`` unset and are
    counted as skipped on the discovery result by the caller.
    Balances are raw token units at the observation time — never
    converted to USD, never a T-anchored measurement. A failed
    vault read is recorded per pool, never a zero.
    """
    observed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for pool in pools[:max_pools]:
        base_amount, base_error = _read_vault_balance(
            rpc, vault=pool.base_vault, expected_mint=pool.base_mint
        )
        quote_amount, quote_error = _read_vault_balance(
            rpc, vault=pool.quote_vault, expected_mint=pool.quote_mint
        )
        pool.base_vault_amount_raw = base_amount
        pool.quote_vault_amount_raw = quote_amount
        pool.vault_balances_observed_at = observed_at
        errors = [e for e in (base_error, quote_error) if e]
        if errors:
            pool.vault_balances_verified = False
            pool.vault_balance_error = "; ".join(errors)
        else:
            pool.vault_balances_verified = True
            pool.vault_balance_error = None
    return pools
