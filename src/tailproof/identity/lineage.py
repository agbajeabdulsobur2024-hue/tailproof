"""Token-to-pool lineage and identity resolution.

Identity rules (from the frozen manifest and the research workspace):

- Token identity is the mint address.
- Pool identity is the pool address.
- Lineage records token -> pool(s) -> migration destination pool(s),
  with creation timestamps and the evidence for each link.
- Identity resolution records a confidence level
  (HIGH / MEDIUM / LOW / UNRESOLVED).
- UNRESOLVED must force an INSUFFICIENT_EVIDENCE outcome downstream,
  never a silent default (manifest §5: pools whose mint cannot be
  resolved to a single token are excluded and counted).

Confidence rules implemented in :func:`assess_confidence`:

- UNRESOLVED: no mint, or more than one distinct mint claimed for the
  same token record, or a pool with no address. Nothing downstream may
  proceed on such a record.
- LOW: a migration link is claimed but has no slot/signature evidence,
  or a pool has no creation timestamp. The record exists but a key
  fact is unattested.
- MEDIUM: every pool has a creation timestamp and every claimed
  migration has slot/signature evidence, but at least one pool lacks
  a creation signature (timestamp without the attesting signature).
- HIGH: every pool has creation timestamp + creation signature, and
  every migration link has slot + signature + an evidence reference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "Confidence",
    "InsufficientEvidence",
    "MigrationLink",
    "PoolRecord",
    "TokenRecord",
    "assess_confidence",
    "require_resolved",
    "validate_mint_address",
    "INSUFFICIENT_EVIDENCE",
]

INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

_B58 = set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")


def validate_mint_address(mint: object) -> str:
    """Validate a mint address; return the stripped address.

    Raises ValueError naming the mint problem. A mint is a base58
    Solana address (32–44 characters); anything else is a usage
    error, never fuzzy-matched and never investigated. Lives here
    (the leaf identity module) so both the engine
    (:mod:`tailproof.service`) and the resolver
    (:mod:`tailproof.identity.resolve`) can validate without a
    circular import; ``tailproof.service`` re-exports it.
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    text = mint.strip()
    if len(text) < 32 or len(text) > 44:
        raise ValueError(
            f"mint address {text!r} has {len(text)} characters; a mint "
            "address is a base58 Solana address of 32–44 characters"
        )
    bad = sorted({c for c in text if c not in _B58})
    if bad:
        raise ValueError(
            f"mint address {text!r} contains non-base58 character(s) "
            f"{bad}; a mint address uses only base58 characters"
        )
    return text


class Confidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNRESOLVED = "UNRESOLVED"


class InsufficientEvidence(Exception):
    """Raised when downstream work is attempted on an UNRESOLVED identity."""


@dataclass(frozen=True)
class MigrationLink:
    """One migration step: source pool -> destination pool.

    A migration is NOT a failure (manifest §4): a migration inside an
    outcome window censors the pool-level outcome at the migration
    timestamp and the token-level outcome follows the destination pool.
    """

    source_pool: str
    destination_pool: str
    slot: int | None = None
    signature: str | None = None
    evidence_ref: str | None = None  # path + hash, or provider query ref

    def is_attested(self) -> bool:
        return self.slot is not None and self.signature is not None


@dataclass(frozen=True)
class PoolRecord:
    """One pool: identity is the pool address."""

    address: str
    launchpad: str  # pump.fun / LaunchLab / other
    creation_ts: str | None = None  # ISO 8601 UTC
    creation_slot: int | None = None
    creation_signature: str | None = None
    migration: MigrationLink | None = None


@dataclass
class TokenRecord:
    """One token (mint) and all of its pools, with lineage."""

    mint: str | None
    claimed_mints: tuple[str, ...] = ()
    pools: list[PoolRecord] = field(default_factory=list)
    confidence: Confidence | None = None  # set by assess_confidence

    def all_pool_addresses(self) -> list[str]:
        return [p.address for p in self.pools]

    def destination_pools(self) -> list[str]:
        """Pools that are migration destinations (the live lineage)."""
        return [p.migration.destination_pool for p in self.pools
                if p.migration is not None]


def assess_confidence(record: TokenRecord) -> Confidence:
    """Assign a confidence level to a token identity record.

    The record is mutated (``confidence`` set) and the level returned.
    Rules are ordered worst-first: any UNRESOLVED condition dominates.
    """
    mints = {m for m in (record.mint, *record.claimed_mints) if m}
    if not mints or len(mints) > 1:
        # No mint, or conflicting mints: cannot resolve to a single token.
        record.confidence = Confidence.UNRESOLVED
        return record.confidence
    if not record.pools or any(not p.address for p in record.pools):
        record.confidence = Confidence.UNRESOLVED
        return record.confidence

    level = Confidence.HIGH
    for pool in record.pools:
        if pool.creation_ts is None:
            level = Confidence.LOW
        elif pool.creation_signature is None and level is Confidence.HIGH:
            level = Confidence.MEDIUM
        if pool.migration is not None:
            if not pool.migration.is_attested():
                level = Confidence.LOW
            elif pool.migration.evidence_ref is None and level is Confidence.HIGH:
                level = Confidence.MEDIUM
    record.confidence = level
    return level


def require_resolved(record: TokenRecord) -> TokenRecord:
    """Return the record only if its identity is resolved.

    Raises :class:`InsufficientEvidence` on UNRESOLVED. Callers that
    need a non-raising form should check ``record.confidence`` and
    emit the ``INSUFFICIENT_EVIDENCE`` outcome instead of a signal.
    """
    confidence = record.confidence or assess_confidence(record)
    if confidence is Confidence.UNRESOLVED:
        raise InsufficientEvidence(
            f"token identity UNRESOLVED for mint={record.mint!r} "
            f"claimed_mints={list(record.claimed_mints)!r}; "
            "downstream outcome must be INSUFFICIENT_EVIDENCE, "
            "never a silent default"
        )
    return record


def downstream_outcome(record: TokenRecord) -> str:
    """Downstream outcome gate: UNRESOLVED -> INSUFFICIENT_EVIDENCE.

    Returns ``INSUFFICIENT_EVIDENCE`` when the identity is UNRESOLVED,
    otherwise ``"RESOLVED"`` (the caller then computes the real outcome).
    This is the choke point that stops an unresolved identity from
    silently becoming a signal or an outcome.
    """
    confidence = record.confidence or assess_confidence(record)
    if confidence is Confidence.UNRESOLVED:
        return INSUFFICIENT_EVIDENCE
    return "RESOLVED"
