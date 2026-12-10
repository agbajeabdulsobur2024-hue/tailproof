"""Degraded-mode identity resolution from Solana evidence (WS7 gap 46).

When CoinGecko cannot establish pools — breaker/budget refusal,
outage, rate limit, timeout — the investigation continues on
independent Solana evidence. This module builds the
:class:`TokenResolution` for that path from what the RPC could
actually verify:

- the mint account (supply, decimals, authorities) — the mint
  address IS the token's identity, and an on-chain mint account
  verifies it exists as an SPL mint;
- pools discovered on-chain (Raydium AMM V4 + PumpSwap — see
  ``tailproof.providers.solana_rpc.pools``);
- any CoinGecko token metadata that DID succeed before pool
  discovery failed (partial availability: name/symbol/decimals
  from the live token lookup are kept, labelled as CoinGecko
  data — never re-labelled, never dropped).

Confidence rules (the frozen lineage rules in
``tailproof.identity.lineage`` still apply to the pool records;
this module only adds the on-chain-mint override):

- pools discovered: the lineage rules on the discovered pools
  (MEDIUM when every pool has a creation time — the Raydium
  ``poolOpenTime`` — but no creation signature; LOW when any
  pool lacks a creation time, e.g. PumpSwap pools, which carry
  none on-chain). A failed mint-account lookup does not
  unresolve pools discovered on-chain naming this mint as base;
  the mint facts are the unattested part, recorded UNKNOWN.
- no pools + mint verified on-chain → LOW (the token exists,
  only its pools are unattested; "no pools found on-chain" is
  not proof no pools exist);
- no pools + mint NOT verified on-chain → UNRESOLVED (nothing
  downstream may proceed on such a record).

The resolution keeps ``pools_error`` ("Pool discovery failed")
and the spec §11.4 failure kind, so the report states exactly
which CoinGecko coverage is missing and why. ``pools_source``
is ``"solana"``: the report's attribution footer keys off it,
so Solana-discovered pools are never presented as CoinGecko
data (acceptance 48).
"""

from __future__ import annotations

from .lineage import Confidence, PoolRecord, TokenRecord, assess_confidence
from .resolve import (
    DiscoveredPool,
    TokenResolution,
    apply_pool_creations,
    launchpad_note_for_pools,
)

__all__ = ["build_degraded_resolution"]


def build_degraded_resolution(
    *,
    mint: str,
    coingecko_resolution: TokenResolution | None = None,
    solana_mint: dict | None = None,
    discovery=None,
    coingecko_block_reason: str | None = None,
    pool_creations: dict | None = None,
) -> TokenResolution:
    """Build the degraded-mode resolution for one mint.

    ``coingecko_resolution`` is the failed CoinGecko resolution
    (``pools_error`` set) when CoinGecko was attempted, or None
    when CoinGecko was never called (budget block).
    ``solana_mint`` is the on-chain mint info dict (or
    ``{"error": ...}`` / None when the lookup failed).
    ``discovery`` is a ``SolanaPoolDiscovery`` (or None when pool
    discovery was not attempted). ``pool_creations`` is the record
    from :mod:`tailproof.identity.pool_creation`; completed
    entries are applied to the on-chain-discovered pools (RPC-only,
    so they run in degraded mode too) and the confidence is
    re-assessed. Never raises.
    """
    cg = coingecko_resolution
    mint_verified = bool(
        isinstance(solana_mint, dict) and not solana_mint.get("error")
    )
    pools = []
    pool_records = []
    if discovery is not None:
        for pool in discovery.pools:
            pools.append(DiscoveredPool(
                address=pool.address,
                name=None,
                dex=pool.dex,
                base_token_address=pool.base_mint,
                quote_token_address=pool.quote_mint,
                pool_created_at=pool.pool_created_at,
                fdv_usd=None,
                reserve_in_usd=None,
                queried_mint=mint,
            ))
            if pool.base_mint == mint:
                pool_records.append(PoolRecord(
                    address=pool.address,
                    launchpad=pool.dex or "unknown",
                    creation_ts=pool.pool_created_at,
                ))
    # Earliest creation first, pools without a known creation
    # time last — the same deterministic order as the CoinGecko
    # resolver.
    pools.sort(key=lambda p: (
        p.pool_created_at is None, p.pool_created_at or ""
    ))
    record = TokenRecord(mint=mint, pools=pool_records)
    assess_confidence(record)
    if record.confidence is Confidence.UNRESOLVED and mint_verified:
        # The lineage rule says "no pools → UNRESOLVED", but the
        # mint account itself was verified on-chain: the token
        # exists, only its pools are unattested. LOW (not
        # MEDIUM): the record exists but a key fact — the pool
        # set — is unattested, and no pool was found on-chain.
        record.confidence = Confidence.LOW
    if cg is not None:
        name = cg.name
        symbol = cg.symbol
        decimals = cg.decimals
        launchpad_hint = cg.launchpad_hint
        token_lookup_error = cg.token_lookup_error
        token_error_kind = cg.token_error_kind
        pools_error_kind = cg.pools_error_kind
    else:
        name = symbol = None
        decimals = None
        launchpad_hint = None
        token_lookup_error = (
            "CoinGecko unavailable: "
            f"{coingecko_block_reason or 'budget block'}"
        )
        token_error_kind = "budget_blocked"
        pools_error_kind = "budget_blocked"
    if decimals is None and mint_verified:
        # On-chain decimals from the verified mint account (not
        # CoinGecko metadata — the report labels the source).
        raw_decimals = solana_mint.get("decimals")
        decimals = raw_decimals if isinstance(raw_decimals, int) else None
    resolution = TokenResolution(
        mint=mint,
        name=name,
        symbol=symbol,
        decimals=decimals,
        record=record,
        pools=pools,
        launchpad_hint=launchpad_hint,
        # F3: same lineage rule as the live resolver — a pump.fun
        # bonding-curve pool makes LaunchLab not applicable.
        launchpad_note=launchpad_note_for_pools(pool_records),
        token_lookup_error=token_lookup_error,
        token_error_kind=token_error_kind,
        pools_error="Pool discovery failed",
        pools_error_kind=pools_error_kind,
        pools_source="solana" if discovery is not None else "none",
        pools_complete=False,
        pages_fetched=None,
        pools_response=None,
    )
    if pool_creations is not None:
        apply_pool_creations(resolution, pool_creations)
    return resolution
