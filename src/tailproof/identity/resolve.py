"""Resolve a token mint to a TokenRecord + discovered pools (live).

Builds on :mod:`tailproof.identity.lineage`: the mint is the
identity, pools come from CoinGecko ``tokens/{mint}/pools`` with
the base-side filter applied, and :func:`assess_confidence` assigns
the confidence level.

Rules enforced here:

- A matching name/symbol is NOT proof of identity. The record's
  identity is the mint address; the name/symbol from the token
  endpoint are reported as provider-supplied metadata, dated by
  the check, and never used to declare a token original or
  authentic.
- CoinGecko gives ``pool_created_at`` but no creation signature,
  so a record built from this resolver alone is at most MEDIUM
  (every pool has a timestamp, none has a creation signature).
  UNRESOLVED still stops everything downstream. A caller that
  has pool creation signatures — from
  :mod:`tailproof.identity.pool_creation` — passes them as
  ``pool_creations`` (or applies them afterwards with
  :func:`apply_pool_creations`); a fully attested record reaches
  HIGH under the unchanged confidence rules.
- LaunchLab lineage is UNKNOWN. The token endpoint's
  ``launchpad_details`` are a hint only (verified wrong for JOB),
  and no migration link is asserted from them. A migration
  destination is recorded only when corroborated by pool evidence
  (same base mint, creation ordering, curve reserve $0) — which
  this resolver does not attempt: it reports the lineage as
  UNKNOWN unless a caller supplies an attested link.
- Quote-side pools are displayed (they are real pools where the
  token appears as the quote asset) but are never treated as the
  token's pools.
- Program: the CoinGecko ``dex`` id names the DEX, not the
  on-chain program. ``"raydium"`` does not distinguish AMM V4
  from CPMM/CLMM, so a Raydium pool's program is reported as
  NOT ESTABLISHED from CoinGecko data and is only established
  later, from a swap instruction's program id during measurement.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace as _dataclass_replace
from datetime import datetime, timezone

from ..providers.coingecko.client import (
    CoinGeckoClient,
    TokenPool,
    TokenPoolsResult,
)
from ..providers.coingecko.errors import (
    AuthError,
    BadRequestError,
    CoinGeckoError,
    MissingDataError,
    NotFoundError,
    RateLimitError,
    ServerError,
    TransportError,
    TransportUnavailableError,
    TruncatedError,
)
from .lineage import (
    Confidence,
    MigrationLink,
    PoolRecord,
    TokenRecord,
    assess_confidence,
    validate_mint_address,
)

__all__ = [
    "DiscoveredPool",
    "TokenResolution",
    "LAUNCHLAB_LINEAGE_UNKNOWN",
    "LAUNCHLAB_NOT_APPLICABLE_PUMPFUN",
    "launchpad_note_for_pools",
    "apply_pool_creations",
    "failure_kind",
    "program_label",
    "is_measurable_candidate",
    "resolve_token",
]

logger = logging.getLogger("tailproof.engine")

# Plain-language failure kind (audit §3). ``pools_error`` carries
# this — never a raw provider exception: the string reaches the UI
# through the verdict reason and the Unknowns list. The full
# exception goes to the server log where it is caught.
POOL_DISCOVERY_FAILED = "Pool discovery failed"

WSOL_MINT = "So11111111111111111111111111111111111111112"

LAUNCHLAB_LINEAGE_UNKNOWN = (
    "LaunchLab lineage is UNKNOWN: no verified linkage from a "
    "LaunchLab curve pool to a destination pool exists in the "
    "evidence available to this check. A destination is neither "
    "asserted nor ruled out."
)

# Founder decision 2(b) (originality programme, 9 Dec 2026): a token
# launched on Pump.fun is not a LaunchLab token — the lineage line
# reads "not applicable", and the verified migration link is shown
# separately (F3). The wording is the decided wording, verbatim.
LAUNCHLAB_NOT_APPLICABLE_PUMPFUN = (
    "LaunchLab: Not applicable — launched on Pump.fun."
)


def launchpad_note_for_pools(pool_records) -> str:
    """Lineage note for one resolution, from its own pool evidence.

    A base-side pool whose launchpad is ``"pump-fun"`` is the
    bonding-curve pool: the token launched on Pump.fun, so the
    LaunchLab question does not apply. Anything else keeps the
    honest UNKNOWN — the note never asserts "not applicable"
    without that in-check evidence. ``pool_records`` is the
    resolution's record pools (base-side only by construction).
    Deterministic, no provider calls.
    """
    for pool in pool_records or []:
        if getattr(pool, "launchpad", None) == "pump-fun":
            return LAUNCHLAB_NOT_APPLICABLE_PUMPFUN
    return LAUNCHLAB_LINEAGE_UNKNOWN

# CoinGecko dex ids that may hold a D-19 measurable pool (Raydium
# AMM V4 or PumpSwap, SOL-quote only). "raydium" is provisional:
# the dex id does not distinguish AMM V4 / CPMM / CLMM, so the
# program is established only at measurement time, from the swap
# instruction. Every other dex is identified and displayed but
# never measured by Route C.
_MEASURABLE_DEXES = frozenset({"pumpswap", "raydium"})


def program_label(dex: str | None) -> str:
    """Human-readable program/launchpad label for a CoinGecko dex id."""
    labels = {
        "pumpswap": "pumpswap",
        "raydium": (
            "raydium (AMM version NOT ESTABLISHED from CoinGecko "
            "data — the dex id does not distinguish AMM V4 / CPMM / CLMM)"
        ),
        "pump-fun": "pump.fun bonding curve",
        "meteora": "meteora",
        "orca": "orca",
    }
    if dex is None:
        return "unknown dex"
    return labels.get(dex, dex)


def is_measurable_candidate(pool: "DiscoveredPool") -> bool:
    """May this pool be attempted by Route C (D-19 scope)?

    Only base-side PumpSwap / Raydium SOL-quote pools. A Raydium
    candidate is provisional until the swap instruction proves
    AMM V4; anything else is identified, never measured.
    """
    return (
        pool.is_base_side
        and pool.dex in _MEASURABLE_DEXES
        and pool.quote_is_wsol
    )


@dataclass
class DiscoveredPool:
    """One pool discovered for a mint, with its measurement status."""

    address: str
    name: str | None
    dex: str | None
    base_token_address: str | None
    quote_token_address: str | None
    pool_created_at: str | None
    fdv_usd: str | None = None
    reserve_in_usd: str | None = None
    queried_mint: str = ""

    @property
    def is_base_side(self) -> bool:
        return bool(self.base_token_address) and (
            self.base_token_address == self.queried_mint
        )

    @property
    def quote_is_wsol(self) -> bool:
        return self.quote_token_address == WSOL_MINT

    @property
    def program(self) -> str:
        return program_label(self.dex)

    @property
    def measurable_candidate(self) -> bool:
        return is_measurable_candidate(self)

    @property
    def not_measured_reason(self) -> str | None:
        """Why this pool is not measured, or None if it is a candidate."""
        if not self.is_base_side:
            return (
                "identified, not measured — the token is the quote "
                "asset of this pool, not the base asset"
            )
        if self.dex not in _MEASURABLE_DEXES:
            return (
                "identified, not measured — dex "
                f"{self.dex or 'unknown'} is outside the D-19 Route C "
                "measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)"
            )
        if not self.quote_is_wsol:
            if self.quote_token_address is None:
                return (
                    "identified, not measured — quote asset could "
                    "not be established; the pilot is SOL-quote "
                    "only (D-19)"
                )
            return (
                "identified, not measured — quote asset is not SOL; "
                "the pilot is SOL-quote only (D-19)"
            )
        return None

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "name": self.name,
            "dex": self.dex,
            "program": self.program,
            "base_token_address": self.base_token_address,
            "quote_token_address": self.quote_token_address,
            "pool_created_at": self.pool_created_at,
            "fdv_usd": self.fdv_usd,
            "reserve_in_usd": self.reserve_in_usd,
            "is_base_side": self.is_base_side,
            "quote_is_wsol": self.quote_is_wsol,
            "measurable_candidate": self.measurable_candidate,
            "not_measured_reason": self.not_measured_reason,
        }


def failure_kind(exc: BaseException) -> str:
    """Spec §11.4 failure kind for a CoinGecko exception.

    The kind (never the raw exception) is what the report and
    degraded-mode coverage carry: it decides whether a failure
    was a rate limit, an outage, an auth/plan error, a timeout,
    or something unclassified — and it is what a later
    investigation uses to say whether CoinGecko is worth
    re-attempting. ``budget_blocked`` is set by callers that
    never called CoinGecko at all (the breaker refused the
    spend); it is never inferred from an exception here.
    """
    if isinstance(exc, RateLimitError):
        return "rate_limited"
    if isinstance(exc, ServerError):
        return "server_error"
    if isinstance(exc, TransportUnavailableError):
        # Not configured on this host (no key/helper): permanent
        # until configuration changes, never a transient outage —
        # a later run only recovers once the key/helper exists.
        return "transport_unavailable"
    if isinstance(exc, TransportError):
        return "transport_error"
    if isinstance(exc, AuthError):
        return "auth_error"
    if isinstance(exc, NotFoundError):
        return "not_found"
    if isinstance(exc, BadRequestError):
        return "bad_request"
    if isinstance(exc, TruncatedError):
        return "truncated"
    if isinstance(exc, MissingDataError):
        return "missing_data"
    if isinstance(exc, CoinGeckoError):
        return "unknown"
    if isinstance(exc, ValueError):
        return "invalid_request"
    return "unknown"


@dataclass
class TokenResolution:
    """Everything one mint lookup established (and what it did not)."""

    mint: str
    name: str | None
    symbol: str | None
    decimals: int | None
    record: TokenRecord
    pools: list[DiscoveredPool] = field(default_factory=list)
    launchpad_hint: dict | None = None
    launchpad_note: str = LAUNCHLAB_LINEAGE_UNKNOWN
    token_lookup_error: str | None = None
    pools_error: str | None = None
    pools_complete: bool = True
    # Spec §11.4 failure kinds for the two lookups (see
    # :func:`failure_kind`). ``"budget_blocked"`` means CoinGecko
    # was never called for this resolution — the breaker refused
    # the spend before the run. None when the lookup succeeded.
    token_error_kind: str | None = None
    pools_error_kind: str | None = None
    # Which source the pool list came from: "coingecko" (the
    # normal path), "solana" (degraded mode — pools discovered
    # on-chain, see identity/solana_resolve.py), or "none" (no
    # pools were established from any source). The report's
    # attribution footer keys off this: Solana-discovered pools
    # are never presented as CoinGecko data.
    pools_source: str = "coingecko"
    # Pages the provider returned while discovering pools (None when
    # discovery failed before any page). The client computes it; the
    # resolver used to drop it, so coverage could only be stated in
    # report wording, never in data (BEI-2026-12-04-01).
    pages_fetched: int | None = None
    # Normalised record of the CoinGecko token→pools response this
    # resolution was built from (WS3, §7.1 artifact hole): the
    # endpoint, mint, network, observation time, page count,
    # completeness flag, and the pool records exactly as returned
    # (each pool's raw response item). None when pool discovery
    # failed — there is no response to record, and the identity
    # finding stays UNKNOWN with empty refs and an explicit
    # explanation. The service layer persists this as a write-once
    # evidence artifact; it is NOT included in to_dict() (the
    # report JSON already lists the pools, and the artifact is
    # referenced from the identity finding's evidence_refs and
    # the report's evidence_entries instead).
    pools_response: dict | None = None

    @property
    def confidence(self) -> Confidence | None:
        return self.record.confidence

    @property
    def base_side_pools(self) -> list[DiscoveredPool]:
        return [p for p in self.pools if p.is_base_side]

    @property
    def quote_side_pools(self) -> list[DiscoveredPool]:
        return [p for p in self.pools if not p.is_base_side]

    @property
    def measurable_candidates(self) -> list[DiscoveredPool]:
        return [p for p in self.pools if p.measurable_candidate]

    @property
    def base_side_count(self) -> int:
        return len(self.base_side_pools)

    @property
    def quote_side_count(self) -> int:
        return len(self.quote_side_pools)

    @property
    def measurable_count(self) -> int:
        return len(self.measurable_candidates)

    @property
    def identified_only_count(self) -> int:
        """Pools discovered but never measured (len − measurable).

        Consumers used to recompute this from the pool list; the
        aggregate now travels in the data so coverage is explicit.
        """
        return len(self.pools) - len(self.measurable_candidates)

    def to_dict(self) -> dict:
        attested_links = [
            {
                "source_pool": p.migration.source_pool,
                "destination_pool": p.migration.destination_pool,
                "slot": p.migration.slot,
                "signature": p.migration.signature,
                "evidence_ref": p.migration.evidence_ref,
            }
            for p in self.record.pools
            if p.migration is not None and p.migration.is_attested()
        ]
        result = {
            "mint": self.mint,
            "name": self.name,
            "symbol": self.symbol,
            "decimals": self.decimals,
            "confidence": (
                self.record.confidence.value if self.record.confidence else None
            ),
            "pools": [p.to_dict() for p in self.pools],
            "base_side_count": self.base_side_count,
            "quote_side_count": self.quote_side_count,
            "measurable_count": self.measurable_count,
            "identified_only_count": self.identified_only_count,
            "pages_fetched": self.pages_fetched,
            "launchpad_hint": self.launchpad_hint,
            "launchpad_note": self.launchpad_note,
            # Attested migration links (F3): the pump.fun migration
            # link(s) Gap 3 records on the pool record, as structured
            # data — the Markdown §1 line alone cannot be rendered
            # by the frontend. Omitted entirely when nothing is
            # attested (F3-2/F3-6); never invented.
            "token_lookup_error": self.token_lookup_error,
            "token_error_kind": self.token_error_kind,
            "pools_error": self.pools_error,
            "pools_error_kind": self.pools_error_kind,
            "pools_source": self.pools_source,
            "pools_complete": self.pools_complete,
        }
        if attested_links:
            result["migration_links"] = attested_links
        return result


def _discovered(pool: TokenPool) -> DiscoveredPool:
    return DiscoveredPool(
        address=pool.address,
        name=pool.name,
        dex=pool.dex,
        base_token_address=pool.base_token_address,
        quote_token_address=pool.quote_token_address,
        pool_created_at=pool.pool_created_at,
        fdv_usd=pool.fdv_usd,
        reserve_in_usd=pool.reserve_in_usd,
        queried_mint=pool.queried_mint,
    )


def apply_pool_creations(
    resolution: TokenResolution, pool_creations: dict | None
) -> TokenResolution:
    """Set creation signatures (and migration links) on a resolution.

    ``pool_creations`` is the record from
    :mod:`tailproof.identity.pool_creation` (``{"pools": {address:
    entry}}``). Only entries with status ``"complete"`` and a
    non-empty creation signature are applied; anything else leaves
    the pool's record untouched, so an unattested pool keeps the
    record at MEDIUM under the unchanged confidence rules. A
    migration link is attached only when it is fully attested
    (slot + signature + evidence reference) — an attested link
    without an evidence reference would itself cap the record at
    MEDIUM (``lineage.assess_confidence``). The confidence is
    re-assessed after any change. Returns the same resolution.
    Never raises on a malformed map: a bad shape is ignored.
    """
    if not isinstance(pool_creations, dict):
        return resolution
    pools = pool_creations.get("pools")
    if not isinstance(pools, dict):
        return resolution
    new_records: list[PoolRecord] = []
    changed = False
    for record in resolution.record.pools:
        entry = pools.get(record.address)
        if not isinstance(entry, dict) or entry.get("status") != "complete":
            new_records.append(record)
            continue
        signature = entry.get("creation_signature")
        if not isinstance(signature, str) or not signature:
            new_records.append(record)
            continue
        slot = entry.get("creation_slot")
        migration = record.migration
        raw_migration = entry.get("migration")
        if isinstance(raw_migration, dict):
            raw_slot = raw_migration.get("slot")
            raw_signature = raw_migration.get("signature")
            raw_evidence = raw_migration.get("evidence_ref")
            if (
                isinstance(raw_slot, int)
                and isinstance(raw_signature, str) and raw_signature
                and isinstance(raw_evidence, str) and raw_evidence
                and isinstance(raw_migration.get("source_pool"), str)
                and isinstance(raw_migration.get("destination_pool"), str)
            ):
                migration = MigrationLink(
                    source_pool=raw_migration["source_pool"],
                    destination_pool=raw_migration["destination_pool"],
                    slot=raw_slot,
                    signature=raw_signature,
                    evidence_ref=raw_evidence,
                )
        new_records.append(_dataclass_replace(
            record,
            creation_signature=signature,
            creation_slot=slot if isinstance(slot, int) else None,
            migration=migration,
        ))
        changed = True
    if changed:
        resolution.record.pools = new_records
        assess_confidence(resolution.record)
    return resolution


def resolve_token(
    mint: str,
    client: CoinGeckoClient,
    *,
    network: str = "solana",
    max_pool_pages: int | None = None,
    pool_creations: dict | None = None,
) -> TokenResolution:
    """Resolve one mint via CoinGecko: token metadata + pool discovery.

    Both lookups are attempted independently: a failed token lookup
    does not discard a successful pool discovery (name/symbol are
    metadata, not identity), and a failed pool lookup is recorded
    as an error on the resolution — never as "no pools exist".
    This function never raises CoinGeckoError: a failed pool
    discovery is recorded as ``pools_error`` and the resolution
    carries an UNRESOLVED record. Callers that need a hard failure
    should check ``pools_error`` / ``confidence`` instead of
    assuming success.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint must be a non-empty token address")
    # Full base58/length validation (BEI-2026-12-04-01): the resolver
    # used to accept any non-empty string and let a malformed mint
    # reach CoinGecko as a 400/404. check_mint validates first, but
    # any direct caller bypassed it.
    mint = validate_mint_address(mint)

    name: str | None = None
    symbol: str | None = None
    decimals: int | None = None
    launchpad_hint: dict | None = None
    token_error: str | None = None
    token_error_kind: str | None = None
    try:
        attrs = client.get_token(network, mint)
        name = attrs.get("name")
        symbol = attrs.get("symbol")
        raw_decimals = attrs.get("decimals")
        decimals = int(raw_decimals) if isinstance(raw_decimals, int) else None
        hint = attrs.get("launchpad_details")
        launchpad_hint = dict(hint) if isinstance(hint, dict) else None
    except (CoinGeckoError, ValueError) as exc:
        token_error = f"token lookup failed: {exc}"
        token_error_kind = failure_kind(exc)

    pools: list[DiscoveredPool] = []
    pools_error: str | None = None
    pools_error_kind: str | None = None
    pools_complete = True
    pages_fetched: int | None = None
    pools_response: dict | None = None
    try:
        result: TokenPoolsResult = client.get_token_pools(
            mint, network=network, max_pages=max_pool_pages
        )
        pools = [_discovered(p) for p in result.pools]
        # Deterministic report order: earliest creation first,
        # pools without a known creation time last (CoinGecko's
        # returned order varies run to run).
        pools.sort(key=lambda p: (p.pool_created_at is None,
                                  p.pool_created_at or ""))
        pools_complete = result.complete
        pages_fetched = result.pages_fetched
        # WS3 (§7.1): keep the response that was already fetched,
        # normalised, so the service layer can persist it as a
        # write-once evidence artifact with zero new live calls.
        # Pool records are the raw response items as returned
        # (TokenPool.raw); the resolver's own normalisation
        # (base/quote split, program labels) is NOT substituted
        # for them.
        pools_response = {
            "endpoint": (
                f"/onchain/networks/{network}/tokens/{mint}/pools"
            ),
            "network": network,
            "mint": mint,
            "observed_at": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "pages_fetched": result.pages_fetched,
            "complete": result.complete,
            "pools": [dict(p.raw) for p in result.pools],
        }
    except (CoinGeckoError, ValueError) as exc:
        logger.warning(
            "pool discovery failed for mint %s: %s", mint, exc,
        )
        pools_error = POOL_DISCOVERY_FAILED
        pools_error_kind = failure_kind(exc)
        pools_complete = False

    pool_records = [
        PoolRecord(
            address=p.address,
            launchpad=p.dex or "unknown",
            creation_ts=p.pool_created_at,
        )
        for p in pools
        if p.is_base_side
    ]
    record = TokenRecord(mint=mint, pools=pool_records)
    assess_confidence(record)
    if pools_error is not None:
        # No pools were established at all: the record cannot be
        # resolved from this check, whatever the token lookup said.
        record.confidence = Confidence.UNRESOLVED

    resolution = TokenResolution(
        mint=mint,
        name=name,
        symbol=symbol,
        decimals=decimals,
        record=record,
        pools=pools,
        launchpad_hint=launchpad_hint,
        # F3: the lineage note follows the token's own launch
        # evidence — a pump.fun bonding-curve pool makes LaunchLab
        # not applicable; anything else keeps the honest UNKNOWN.
        launchpad_note=launchpad_note_for_pools(pool_records),
        token_lookup_error=token_error,
        token_error_kind=token_error_kind,
        pools_error=pools_error,
        pools_error_kind=pools_error_kind,
        pools_complete=pools_complete,
        pages_fetched=pages_fetched,
        pools_response=pools_response,
    )
    if pool_creations is not None and pools_error is None:
        apply_pool_creations(resolution, pool_creations)
    return resolution
