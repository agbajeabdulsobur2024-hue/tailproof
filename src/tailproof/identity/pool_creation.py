"""Pool creation signatures: one attestation per base-side pool.

A pool's *creation signature* is the signature of the transaction
that created the pool account (plus its slot). It is the attestation
anchor behind identity confidence: :func:`assess_confidence`
caps a record at MEDIUM while any pool lacks one
(``tailproof.identity.lineage``). CoinGecko supplies a creation
*timestamp* per pool but no creation signature, so a record built
from CoinGecko alone is at most MEDIUM — this module closes that
gap by walking each pool's history to its oldest signature, the
same resume pattern the creator walk uses
(:mod:`tailproof.identity.creator`).

Two verification tiers, and the lane picks one per DEX — never
both, never a weaker fallback:

- **Tier 1 (instruction proof, where a decoder exists):**
  decode the creation instruction in the oldest transaction.
  PumpSwap ``create_pool`` (top-level and inner/CPI from pump.fun
  ``migrate``) via :mod:`tailproof.population.pumpswap`, and
  pump.fun ``create`` / ``create_v2`` (bonding curve at account 2)
  via :mod:`tailproof.population.pumpfun`. Orca Whirlpool
  ``initialize_pool_v2`` (whirlpool at account 6) and Meteora
  DLMM ``initialize_lb_pair2`` (lb pair at account 0) are checked
  the same way — program id + Anchor sighash discriminator
  (recomputed here, never typed from memory) + the pool at the
  IDL-verified account position — against the programs' IDLs
  (Orca Whirlpools IDL via the Carbon decoder; DLMM IDL via the
  Carbon decoder; both discriminators also recompute exactly
  from ``sha256("global:<name>")[:8]``). The decoders in the
  population modules expect ``getBlock`` (``encoding: "json"``)
  shape — ``programIdIndex`` + account *indexes* — but the walk
  reads the oldest transaction with ``getTransaction`` (``encoding:
  "jsonParsed"``), where instructions carry ``programId`` and
  account *pubkeys* directly. The Tier 1 checks here therefore
  decode the jsonParsed shape themselves (discriminators imported
  from the population modules where they exist, recomputed for
  Orca/DLMM), and never reuse the json-shape decoders on a
  jsonParsed transaction.
- **Tier 2 (oldest-signature + timestamp-match attestation):**
  for Meteora DAMM v2 only. The premise that makes Tier 2 honest
  is that the pool account is a program-derived address (PDA): a
  PDA cannot exist before its creation transaction, so first
  appearance *is* creation. The premise is VERIFIED for DAMM v2:
  the pool is ``derivePoolAddress(config, tokenAMint,
  tokenBMint)``, seeds ``pool``, config, sorted mints (Meteora
  docs, DAMM v2 Program Accounts), and both JOB DAMM v2 pools
  are off the ed25519 curve (checked 9 Dec 2026). Tier 2
  additionally requires the oldest transaction to be successful,
  to contain the pool in its account keys, and for its block time
  to equal CoinGecko's ``pool_created_at`` for the pool, to the
  second. Any of those failing leaves the pool unattested.

  Tier 2 was *not* used for Orca or DLMM, although the diagnosis
  proposed it: the live probe (9 Dec 2026) refuted its
  timestamp premise. CoinGecko's ``pool_created_at`` lags the
  real creation transaction — by 8 s for the Orca pool (creation
  tx 2026-10-28T01:23:55Z, CoinGecko 01:24:03Z) and by 47 s for
  the DLMM pool (creation tx 2026-10-29T19:12:16Z, CoinGecko
  19:13:03Z) — so an exact timestamp match would falsely reject
  genuine creation transactions. The diagnosis's own fallback
  applies ("verify it per DEX ... or fall back to writing a
  Tier 1 decoder for that DEX"): Orca and DLMM are attested by
  the Tier 1 initialize-instruction check instead, which is
  strictly stronger than the timestamp match (it names the
  creation instruction and the pool's account position in it).
  The CoinGecko time is still recorded in the evidence as
  corroboration, never as the gate.

- **Manifest: premise FAILED, pool stays unattested.** Manifest
  market accounts are NOT PDAs: all three JOB Manifest pools
  are *on* the ed25519 curve (same 9 Dec 2026 check), so they
  cannot be program-derived addresses — a market account is a
  caller-supplied keypair account, and its first signature need
  not be its creation. No walk is run for a Manifest pool and no
  Tier 2 attestation is issued for it; the pool stays
  unattested and identity stays MEDIUM for any token with one.
  A future lane could attest a Manifest market by proving the
  account itself was created in the same transaction as the
  ``create_market`` instruction (system ``create_account`` for
  the market address + ``create_market`` initializing it) — that
  is a Tier 1 decoder, not a Tier 2 relaxation, and it is not
  built here.

- **Raydium: no verified premise, pool stays unattested.** No
  Tier 1 decoder for Raydium AMM pool creation exists in this
  codebase and no Tier 2 PDA premise has been verified for it,
  so a Raydium pool is never attested here. (Raydium pools only
  reach this module on the degraded path.)

The bonding-curve pool is free: the pump.fun bonding curve is
created by the mint creation transaction itself (account 2 of
the ``create`` instruction), so when the creator record is
complete and exactly one base-side pump-fun pool shares the
mint's creation block time, that pool takes the creator
record's creation signature and slot with **zero new RPC
calls**. "Exactly one" is the guard: an ambiguous match wires
nothing. See :func:`bonding_curve_creation`.

The pump.fun migration link rides free on the PumpSwap walk:
when a PumpSwap pool's oldest transaction is verified by Tier 1
and the same transaction carries a pump.fun ``migrate``
instruction naming both the bonding-curve pool and the PumpSwap
pool, the bonding-curve pool's entry gains a ``migration`` link
(source bonding curve -> destination PumpSwap pool, slot +
signature + evidence reference) — the attested
:class:`~tailproof.identity.lineage.MigrationLink` for JOB.
The "LaunchLab lineage" copy label is NOT renamed here; that
is a founder decision.

The walk is bounded per pool (:data:`POOL_CREATION_WALK_PAGE_BUDGET`,
200 pages of 1,000 signatures per run) and resumes across runs
from a checkpoint file (``checkpoints/pool-creation-walk-<mint>.json``,
mutable working state, NOT write-once evidence) and from the
durable completed record in the investigation report data
(``data["pool_creations"]``), passed back in as ``prior_record``.
A completed per-pool entry is never re-walked. Never raises for
RPC failures: a lookup failure, an incomplete walk, or an
unverifiable pool is returned as a record with the status and
reason stated, so the report renders MEDIUM instead of crashing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from ..population.pumpfun import (
    CREATE_DISCRIMINATOR as PUMPFUN_CREATE_DISCRIMINATOR,
)
from ..population.pumpfun import (
    CREATE_V2_DISCRIMINATOR as PUMPFUN_CREATE_V2_DISCRIMINATOR,
)
from ..population.pumpfun import PUMPFUN_PROGRAM
from ..population.pumpswap import (
    CREATE_POOL_DISCRIMINATOR as PUMPSWAP_CREATE_POOL_DISCRIMINATOR,
)
from ..population.pumpswap import PUMPSWAP_PROGRAM
from ..providers.solana_rpc.client import base58_decode, resolve_account_keys

logger = logging.getLogger(__name__)

__all__ = [
    "POOL_CREATION_TOTAL_PAGE_BUDGET",
    "POOL_CREATION_WALK_PAGE_BUDGET",
    "PAGE_LIMIT",
    "TIER2_DEX_PREMISES",
    "bonding_curve_creation",
    "resolve_pool_creations",
    "validate_completed_pool_creations_record",
    "validate_pool_creations_record",
    "verify_pool_creation_transaction",
]

# getSignaturesForAddress maximum page size (RPC-enforced).
PAGE_LIMIT = 1000
# Pages walked per pool per investigation run. Mirrors the creator
# walk's per-run budget (200 pages x 1,000 signatures); a busy pool
# completes across runs exactly as the creator walk did.
POOL_CREATION_WALK_PAGE_BUDGET = 200
# Pages walked across ALL pools per investigation run. The per-pool
# budget alone is unbounded in total: a large token with N busy
# base-side pools could walk N x 200 pages sequentially (11 Dec 2026
# validation: mSOL/bSOL/rhea/chex/HNT all hit the 600s investigation
# timeout with no report). The shared budget caps the stage; pools
# beyond it stay "incomplete" with their resume cursor preserved, so
# coverage is partial and labelled, never silently complete, and a
# later investigation resumes where this one stopped.
POOL_CREATION_TOTAL_PAGE_BUDGET = 400
# Pacing between paged calls: 0.2 s keeps the walk at ~5 req/s,
# under Helius's 10 req/s free-tier limit (creator-walk pacing).
PACE_S = 0.2

# pump.fun `migrate` discriminator: sha256("global:migrate")[:8],
# recomputed here (Anchor sighash). VERIFIED against JOB's real
# PumpSwap-pool creation transaction (9 Dec 2026): the oldest HAUV
# transaction (signature 4M31S4Bbe2z3WavmY1RT…, slot 462184814,
# 2026-10-27T19:13:28Z) carries a top-level pump.fun instruction
# with this discriminator naming both the bonding curve
# (GxTmE6…) and the PumpSwap pool (HAUVBmNt…), and a PumpSwap
# create_pool inner instruction for HAUVBmNt….
PUMPFUN_MIGRATE_DISCRIMINATOR = hashlib.sha256(
    b"global:migrate"
).digest()[:8]

# Orca Whirlpool program + `initialize_pool_v2` (Anchor sighash
# sha256("global:initialize_pool_v2")[:8], recomputed; the IDL
# account order puts the whirlpool at index 6 — verified against
# the Orca Whirlpools IDL via the Carbon decoder, and against
# JOB's real oldest Orca transaction, 9 Dec 2026).
ORCA_WHIRLPOOL_PROGRAM = "whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc"
ORCA_INITIALIZE_POOL_V2_DISCRIMINATOR = hashlib.sha256(
    b"global:initialize_pool_v2"
).digest()[:8]
IX_ORCA_WHIRLPOOL = 6

# Meteora DLMM program + `initialize_lb_pair2` (Anchor sighash
# sha256("global:initialize_lb_pair2")[:8], recomputed; the IDL
# account order puts the lb pair at index 0 — verified against
# the DLMM IDL via the Carbon decoder, and against JOB's real
# oldest DLMM transaction, 9 Dec 2026).
DLMM_PROGRAM = "LBUZKhRxPF3XUpBCjp4YzTKgLccjZhTSDM9YuVaPwxo"
DLMM_INITIALIZE_LB_PAIR2_DISCRIMINATOR = hashlib.sha256(
    b"global:initialize_lb_pair2"
).digest()[:8]
IX_DLMM_LB_PAIR = 0

# DEXes Tier 2 may attest, with the verified PDA premise for each.
# The premise is the whole of Tier 2: a pool address that is a PDA
# cannot exist before its creation transaction, so the oldest
# signature *is* the creation signature when the timestamp also
# matches. A DEX absent from this map is never Tier 2 attested.
# Orca and DLMM are NOT here: the live probe refuted Tier 2's
# timestamp premise for them (CoinGecko lags creation by 8 s /
# 47 s), so they are attested by Tier 1 instead (see module
# docstring). DAMM v2's exact match held for both JOB pools.
TIER2_DEX_PREMISES = {
    "meteora-damm-v2": (
        "Meteora DAMM v2 pool is a PDA: derivePoolAddress(config, "
        "tokenAMint, tokenBMint), seeds `pool`, config, sorted mints "
        "(Meteora docs, DAMM v2 Program Accounts)."
    ),
}

# Statuses a per-pool entry can carry. Only "complete" attests a
# pool; every other status leaves it unattested (MEDIUM persists).
POOL_STATUSES = (
    "complete",
    "incomplete",
    "failed",
    "unattested",
    "not_attempted",
)

# DEXes whose pools are never walked: the Tier 2 premise failed
# for them (see module docstring) and no Tier 1 decoder exists.
UNWALKABLE_DEXES = {
    "manifest": (
        "Manifest market accounts are not program-derived addresses: "
        "all three JOB Manifest pools are on the ed25519 curve, so "
        "first appearance is not creation evidence."
    ),
}


def _now_iso() -> str:
    """Current UTC time, seconds precision, Z-suffixed."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_from_unix(value) -> str | None:
    """A unix block time as ISO UTC, or None when unusable."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    try:
        return datetime.fromtimestamp(
            value, tz=timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError, OSError):
        return None


def _unix_from_iso(value) -> int | None:
    """An ISO 8601 UTC timestamp as unix seconds, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp())


def _pool_address(pool) -> str:
    """A pool entry's address, from a dict or a DiscoveredPool."""
    if isinstance(pool, dict):
        return pool.get("address") or ""
    return getattr(pool, "address", "") or ""


def _pool_dex(pool) -> str | None:
    """A pool entry's dex id, from a dict or a DiscoveredPool."""
    if isinstance(pool, dict):
        return pool.get("dex")
    return getattr(pool, "dex", None)


def _pool_created_at(pool) -> str | None:
    """A pool entry's creation timestamp, from a dict or object."""
    if isinstance(pool, dict):
        return pool.get("pool_created_at") or pool.get("creation_ts")
    return getattr(pool, "pool_created_at", None) or getattr(
        pool, "creation_ts", None
    )


def _iter_json_parsed_instructions(tx: dict):
    """Yield ``(program_id, accounts, data, path)`` per instruction.

    The ``getTransaction`` jsonParsed shape: top-level instructions
    carry ``programId`` and account *pubkeys* in ``accounts`` (or
    ``None`` when the instruction was parsed into ``parsed`` — those
    are system / token / ATA instructions, never an unparsed DEX
    program, so they are skipped); inner instructions carry the
    same fields. Only instructions with base58 ``data`` are
    yielded — a ``parsed`` instruction has no creation data to
    decode.
    """
    message = (tx.get("transaction") or {}).get("message") or {}
    for index, instruction in enumerate(message.get("instructions") or []):
        if not isinstance(instruction, dict):
            continue
        data = instruction.get("data")
        if not isinstance(data, str) or not data:
            continue
        yield (
            instruction.get("programId") or instruction.get("program"),
            instruction.get("accounts") or [],
            data,
            str(index),
        )
    for inner in (tx.get("meta") or {}).get("innerInstructions") or []:
        if not isinstance(inner, dict):
            continue
        top = inner.get("index")
        for j, instruction in enumerate(inner.get("instructions") or []):
            if not isinstance(instruction, dict):
                continue
            data = instruction.get("data")
            if not isinstance(data, str) or not data:
                continue
            yield (
                instruction.get("programId")
                or instruction.get("program"),
                instruction.get("accounts") or [],
                data,
                f"{top}.{j}",
            )


def _decode_b58(data: str) -> bytes | None:
    """Base58 instruction data as bytes, or None when undecodable."""
    try:
        return base58_decode(data)
    except ValueError:
        return None


def _find_migrate(tx: dict, *, source_pool: str, destination_pool: str,
                  slot: int | None) -> dict | None:
    """The pump.fun migration link in ``tx``, or None.

    A migration is attested only when one top-level pump.fun
    instruction in this transaction carries the ``migrate``
    discriminator AND names both the bonding-curve pool (source)
    and the PumpSwap pool (destination) in its accounts. The
    discriminator check names the instruction; the two-pool
    account check ties it to this migration, not to any other
    pool the same transaction may have migrated. ``slot`` is the
    transaction's slot; the signature is read from the tx.
    """
    if not source_pool or not destination_pool:
        return None
    message = (tx.get("transaction") or {}).get("message") or {}
    signature = ((tx.get("transaction") or {}).get("signatures") or [None])[0]
    for instruction in message.get("instructions") or []:
        if not isinstance(instruction, dict):
            continue
        program = instruction.get("programId") or instruction.get("program")
        if program != PUMPFUN_PROGRAM:
            continue
        raw = _decode_b58(instruction.get("data") or "")
        if raw is None or len(raw) < 8:
            continue
        if raw[:8] != PUMPFUN_MIGRATE_DISCRIMINATOR:
            continue
        accounts = instruction.get("accounts") or []
        if source_pool in accounts and destination_pool in accounts:
            return {
                "source_pool": source_pool,
                "destination_pool": destination_pool,
                "slot": slot,
                "signature": signature,
                "evidence_ref": (
                    f"creation transaction {signature}"
                    if signature else None
                ),
            }
    return None


def verify_pool_creation_transaction(
    tx: dict, pool: str, dex: str | None,
    expected_created_unix: int | None,
    *, migration_source_pool: str | None = None,
) -> dict:
    """Verify the oldest transaction created ``pool``.

    Returns ``{"status", "verification_method", "evidence",
    "error", "migration"}``. ``status`` is ``"complete"`` only
    when the transaction proves creation; otherwise
    ``"unattested"`` with the reason — never a crash on a
    malformed transaction. ``migration_source_pool`` is the
    bonding-curve pool address when the caller wants the
    pump.fun migration link checked (PumpSwap pools only); the
    link is returned in ``migration`` when the same transaction
    attests it.
    """
    if not isinstance(tx, dict):
        return {
            "status": "unattested",
            "verification_method": None,
            "evidence": None,
            "error": "oldest transaction is not an object",
            "migration": None,
        }
    meta = tx.get("meta") or {}
    if meta.get("err") is not None:
        return {
            "status": "unattested",
            "verification_method": None,
            "evidence": None,
            "error": "oldest transaction failed; a failed transaction "
                     "cannot create a pool",
            "migration": None,
        }
    try:
        keys = resolve_account_keys(tx)
    except Exception:  # noqa: BLE001 - malformed tx, not a crash
        return {
            "status": "unattested",
            "verification_method": None,
            "evidence": None,
            "error": "oldest transaction has no account keys",
            "migration": None,
        }
    if pool not in keys:
        return {
            "status": "unattested",
            "verification_method": None,
            "evidence": None,
            "error": "oldest transaction does not contain the pool "
                     "account in its account keys",
            "migration": None,
        }
    signature = ((tx.get("transaction") or {}).get("signatures") or [None])[0]
    block_time = tx.get("blockTime")
    slot = tx.get("slot")

    # Tier 1 — PumpSwap create_pool (top-level or inner CPI).
    if dex == "pumpswap":
        for program, accounts, data, _path in _iter_json_parsed_instructions(tx):
            if program != PUMPSWAP_PROGRAM:
                continue
            raw = _decode_b58(data)
            if raw is None or len(raw) < 8:
                continue
            if raw[:8] != PUMPSWAP_CREATE_POOL_DISCRIMINATOR:
                continue
            if not accounts or accounts[0] != pool:
                continue
            migration = _find_migrate(
                tx, source_pool=migration_source_pool or "",
                destination_pool=pool, slot=slot if isinstance(slot, int) else None,
            )
            return {
                "status": "complete",
                "verification_method": "instruction_create_pool",
                "evidence": (
                    "oldest transaction contains a PumpSwap "
                    "create_pool instruction for this pool"
                ),
                "error": None,
                "migration": migration,
            }
        return {
            "status": "unattested",
            "verification_method": None,
            "evidence": None,
            "error": "oldest transaction contains no PumpSwap "
                     "create_pool instruction for this pool",
            "migration": None,
        }

    # Tier 1 — pump.fun create / create_v2 (bonding curve, account 2).
    if dex == "pump-fun":
        for program, accounts, data, _path in _iter_json_parsed_instructions(tx):
            if program != PUMPFUN_PROGRAM:
                continue
            raw = _decode_b58(data)
            if raw is None or len(raw) < 8:
                continue
            if raw[:8] not in (
                PUMPFUN_CREATE_DISCRIMINATOR,
                PUMPFUN_CREATE_V2_DISCRIMINATOR,
            ):
                continue
            if len(accounts) < 3 or accounts[2] != pool:
                continue
            return {
                "status": "complete",
                "verification_method": "instruction_create",
                "evidence": (
                    "oldest transaction contains a pump.fun create "
                    "instruction naming this pool as the bonding curve"
                ),
                "error": None,
                "migration": None,
            }
        return {
            "status": "unattested",
            "verification_method": None,
            "evidence": None,
            "error": "oldest transaction contains no pump.fun create "
                     "instruction for this pool",
            "migration": None,
        }

    # Tier 1 — Orca Whirlpool initialize_pool_v2 (whirlpool, account 6)
    # and Meteora DLMM initialize_lb_pair2 (lb pair, account 0).
    # These are the diagnosis's prescribed fallback: Tier 2's exact
    # timestamp match fails for these DEXes because CoinGecko's
    # pool_created_at lags the creation transaction (8 s Orca,
    # 47 s DLMM, probed 9 Dec 2026), so the creation instruction
    # itself is the attestation. The CoinGecko time is recorded as
    # corroboration in the evidence, never as the gate.
    if dex in ("orca", "meteora"):
        if dex == "orca":
            program = ORCA_WHIRLPOOL_PROGRAM
            discriminator = ORCA_INITIALIZE_POOL_V2_DISCRIMINATOR
            pool_index = IX_ORCA_WHIRLPOOL
            instruction_name = "initialize_pool_v2"
        else:
            program = DLMM_PROGRAM
            discriminator = DLMM_INITIALIZE_LB_PAIR2_DISCRIMINATOR
            pool_index = IX_DLMM_LB_PAIR
            instruction_name = "initialize_lb_pair2"
        for ix_program, accounts, data, _path in _iter_json_parsed_instructions(tx):
            if ix_program != program:
                continue
            raw = _decode_b58(data)
            if raw is None or len(raw) < 8:
                continue
            if raw[:8] != discriminator:
                continue
            if len(accounts) <= pool_index \
                    or accounts[pool_index] != pool:
                continue
            evidence = (
                f"oldest transaction contains a {instruction_name} "
                f"instruction for this pool"
            )
            if isinstance(block_time, int) and not isinstance(block_time, bool):
                evidence += (
                    f" (creation transaction block time "
                    f"{_iso_from_unix(block_time)}"
                )
                if expected_created_unix is not None:
                    lag = expected_created_unix - block_time
                    evidence += (
                        f"; CoinGecko pool_created_at "
                        f"{_iso_from_unix(expected_created_unix)} is "
                        f"{lag}s later — first observation, not creation"
                    )
                evidence += ")"
            return {
                "status": "complete",
                "verification_method": f"instruction_{instruction_name}",
                "evidence": evidence,
                "error": None,
                "migration": None,
            }
        return {
            "status": "unattested",
            "verification_method": None,
            "evidence": None,
            "error": f"oldest transaction contains no {instruction_name} "
                     "instruction for this pool",
            "migration": None,
        }

    # Tier 2 — oldest signature + timestamp match, PDA DEXes only.
    if dex in TIER2_DEX_PREMISES:
        if expected_created_unix is None:
            return {
                "status": "unattested",
                "verification_method": None,
                "evidence": None,
                "error": "no creation timestamp to match against the "
                         "oldest transaction's block time",
                "migration": None,
            }
        if not isinstance(block_time, int) or isinstance(block_time, bool):
            return {
                "status": "unattested",
                "verification_method": None,
                "evidence": None,
                "error": "oldest transaction has no block time",
                "migration": None,
            }
        if block_time != expected_created_unix:
            return {
                "status": "unattested",
                "verification_method": None,
                "evidence": None,
                "error": (
                    "oldest transaction block time "
                    f"{_iso_from_unix(block_time)} does not match the "
                    "pool creation time "
                    f"{_iso_from_unix(expected_created_unix)}"
                ),
                "migration": None,
            }
        return {
            "status": "complete",
            "verification_method": "oldest_signature_timestamp_match",
            "evidence": (
                f"oldest transaction block time matches the pool "
                f"creation time ({_iso_from_unix(block_time)}); the "
                f"{dex} pool account is a PDA, so first appearance "
                "is creation"
            ),
            "error": None,
            "migration": None,
        }

    # No Tier 1 decoder and no verified Tier 2 premise for this DEX.
    if dex in UNWALKABLE_DEXES:
        reason = UNWALKABLE_DEXES[dex]
    else:
        reason = (
            f"no verified Tier 1 decoder or Tier 2 PDA premise for "
            f"dex {dex or 'unknown'}"
        )
    return {
        "status": "unattested",
        "verification_method": None,
        "evidence": None,
        "error": reason,
        "migration": None,
    }


def bonding_curve_creation(
    creator_record: dict | None, pools
) -> dict | None:
    """The bonding-curve pool's creation from the creator record.

    Returns ``{"pool", "creation_signature", "creation_slot",
    "creation_block_time", "creation_block_time_unix",
    "verification_method", "evidence"}`` when exactly one
    base-side pump-fun pool shares the mint's creation block
    time — that pool is the bonding curve created by the mint
    creation transaction itself — else None. Zero RPC calls:
    everything comes from the already-held creator record and
    the pool list. ``pools`` are dicts or DiscoveredPools.
    """
    if not isinstance(creator_record, dict):
        return None
    if creator_record.get("status") != "complete":
        return None
    signature = creator_record.get("creation_signature")
    if not isinstance(signature, str) or not signature:
        return None
    created_unix = creator_record.get("creation_block_time_unix")
    if not isinstance(created_unix, int) or isinstance(created_unix, bool):
        created_unix = _unix_from_iso(
            creator_record.get("creation_block_time")
        )
    if created_unix is None:
        return None
    matches = []
    for pool in pools or []:
        if _pool_dex(pool) != "pump-fun":
            continue
        if _unix_from_iso(_pool_created_at(pool)) == created_unix:
            matches.append(_pool_address(pool))
    if len(matches) != 1:
        return None
    return {
        "pool": matches[0],
        "creation_signature": signature,
        "creation_slot": creator_record.get("creation_slot"),
        "creation_block_time": creator_record.get("creation_block_time"),
        "creation_block_time_unix": created_unix,
        "verification_method": "creator_record_bonding_curve",
        "evidence": (
            "the bonding-curve pool was created by the mint "
            "creation transaction itself (account 2 of the pump.fun "
            "create instruction); the signature is the mint's "
            "creation signature from the completed creator record"
        ),
    }


def _blank_pool_entry(pool: str, dex: str | None) -> dict:
    """A per-pool entry with every field present, nothing claimed."""
    return {
        "pool": pool,
        "dex": dex,
        "status": "not_attempted",
        "creation_signature": None,
        "creation_slot": None,
        "creation_block_time": None,
        "creation_block_time_unix": None,
        "verification_method": None,
        "evidence": None,
        "error": None,
        "pages_walked": 0,
        "pages_walked_this_run": 0,
        "signatures_walked": 0,
        "walk_complete": False,
        "migration": None,
        "observed_at_utc": _now_iso(),
        "retrieved_from": None,
    }


def validate_pool_creations_record(record, mint: str) -> bool:
    """True when ``record`` is a structurally valid record for ``mint``.

    Any status counts: a partial / incomplete record carries the
    durable resume state (per-pool cursors and completed entries)
    a later run must pick up. Only shape and mint are checked.
    """
    if not isinstance(record, dict):
        return False
    if record.get("mint") != mint:
        return False
    pools = record.get("pools")
    if not isinstance(pools, dict) or not pools:
        return False
    for address, entry in pools.items():
        if not isinstance(entry, dict):
            return False
        if entry.get("pool") != address:
            return False
        if entry.get("status") not in POOL_STATUSES:
            return False
    return True


def validate_completed_pool_creations_record(record, mint: str) -> bool:
    """True when ``record`` attests every pool for ``mint``.

    A completed record names a creation signature for every pool
    it lists. Anything else is not reusable as a whole — the
    resolver reuses its completed per-pool entries and re-walks
    the rest.
    """
    if not validate_pool_creations_record(record, mint):
        return False
    if record.get("status") != "complete":
        return False
    for entry in record["pools"].values():
        if entry.get("status") != "complete":
            return False
        if not isinstance(entry.get("creation_signature"), str) \
                or not entry.get("creation_signature"):
            return False
    return True


def _checkpoint_path(checkpoint_dir: str | Path, mint: str) -> Path:
    """Checkpoint file for one mint's pool-creation walks."""
    return Path(checkpoint_dir) / f"pool-creation-walk-{mint}.json"


def _load_checkpoint(path: Path, mint: str) -> dict | None:
    """Load a pool-creation checkpoint, or None when unusable.

    A missing, corrupt, or mint-mismatched file is the same as
    no checkpoint: the walks start from scratch. Never raises.
    """
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("mint") != mint:
        return None
    if not isinstance(data.get("pools"), dict):
        return None
    return data


def _save_checkpoint(path: Path, record: dict) -> None:
    """Atomically write a pool-creation checkpoint (temp + replace).

    Best-effort: a write failure is logged, never raised — the
    checkpoint only accelerates a later run; the record itself
    stands on the walks that just ran.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=2))
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 - checkpoint is best-effort
        logger.warning(json.dumps({
            "event": "pool_creation_checkpoint_save_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))


def _walk_oldest_signature(
    get_signatures, pool: str, *, before: str | None,
    max_pages: int, pace_s: float,
) -> tuple[dict | None, dict]:
    """Page backwards to a pool's oldest signature.

    Returns ``(oldest_entry, progress)`` where ``progress`` carries
    ``pages_walked``, ``signatures_walked``, ``walk_complete``,
    ``cursor`` (the ``before`` for the next page) and ``error``.
    Stops at the first short page (<1,000 entries) — the true
    beginning of the pool's history. Raises nothing: an RPC
    failure is returned as ``oldest None`` with the error in
    ``progress``.
    """
    pages = 0
    signatures = 0
    oldest: dict | None = None
    error: str | None = None
    walk_complete = False
    try:
        while pages < max_pages:
            if pace_s > 0 and pages > 0:
                time.sleep(pace_s)
            page = get_signatures(pool, limit=PAGE_LIMIT, before=before)
            if not isinstance(page, list):
                raise ValueError(
                    "getSignaturesForAddress returned a non-list page"
                )
            pages += 1
            signatures += len(page)
            if not page:
                if oldest is None:
                    error = "no signatures returned for this pool"
                else:
                    walk_complete = True
                break
            candidate = page[-1]
            if not isinstance(candidate, dict) \
                    or not candidate.get("signature"):
                error = (
                    "getSignaturesForAddress returned an entry "
                    "without a signature"
                )
                break
            oldest = candidate
            if len(page) < PAGE_LIMIT:
                walk_complete = True
                break
            before = oldest["signature"]
        else:
            error = (
                f"creation-signature walk incomplete: {pages} page(s) "
                f"walked at the {max_pages}-page per-run budget; the "
                "earliest signature has not been reached"
            )
    except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
        error = (
            "creation-signature walk failed: "
            f"{str(exc) or exc.__class__.__name__}"
        )
    return oldest, {
        "pages_walked": pages,
        "signatures_walked": signatures,
        "walk_complete": walk_complete,
        "cursor": before,
        "error": error,
    }


def resolve_pool_creations(
    rpc,
    pools,
    *,
    mint: str,
    checkpoint_dir: str | Path | None = None,
    prior_record: dict | None = None,
    creator_record: dict | None = None,
    max_pages_per_pool: int = POOL_CREATION_WALK_PAGE_BUDGET,
    max_pages_total: int = POOL_CREATION_TOTAL_PAGE_BUDGET,
    pace_s: float = PACE_S,
) -> dict:
    """Resolve one creation signature per base-side pool.

    ``pools`` are the base-side pools (dicts with ``address`` /
    ``dex`` / ``pool_created_at`` or ``creation_ts``, or
    DiscoveredPools). Never raises for RPC failures: a lookup
    failure, an incomplete walk, or an unverifiable pool is
    returned as a record with the status and reason stated, so
    the report renders MEDIUM instead of crashing. Raises
    ValueError only for a bad mint argument (a usage error).

    ``prior_record`` is a pool-creations record from a stored
    investigation (the durable path — Postgres); completed
    per-pool entries are reused with zero RPC calls and
    incomplete entries resume from their stored cursor.
    ``creator_record`` is the completed creator record for the
    mint; it wires the bonding-curve pool with zero new calls
    (see :func:`bonding_curve_creation`).
    """
    if not isinstance(mint, str) or not mint.strip():
        raise ValueError("mint address is empty; a mint address is required")
    mint = mint.strip()
    for name, value in (
        ("max_pages_per_pool", max_pages_per_pool),
        ("max_pages_total", max_pages_total),
    ):
        if (not isinstance(value, int) or isinstance(value, bool)
                or value < 1):
            raise ValueError(f"{name} must be a positive integer")
    pool_list = list(pools or [])
    get_signatures = getattr(rpc, "get_signatures_for_address", None)
    get_transaction = getattr(rpc, "get_transaction", None)

    entries: dict[str, dict] = {}
    for pool in pool_list:
        address = _pool_address(pool)
        if not address:
            continue
        entries[address] = _blank_pool_entry(address, _pool_dex(pool))

    def _overall_status() -> str:
        if not entries:
            return "not_attempted"
        statuses = {e["status"] for e in entries.values()}
        if statuses == {"complete"}:
            return "complete"
        if "incomplete" in statuses:
            return "incomplete"
        if "complete" in statuses:
            return "partial"
        if statuses == {"not_attempted"}:
            return "not_attempted"
        return "partial"

    if not callable(get_signatures):
        for entry in entries.values():
            entry["status"] = "not_attempted"
            entry["error"] = (
                "no pool-creation lookup ran in this check: the RPC "
                "client has no getSignaturesForAddress method"
            )
        return {
            "mint": mint,
            "status": "not_attempted",
            "pools": entries,
            "attested_count": 0,
            "pool_count": len(entries),
            "pages_walked": 0,
            "pages_walked_this_run": 0,
            "observed_at_utc": _now_iso(),
            "retrieved_from": None,
            "error": (
                "no pool-creation lookup ran in this check: the RPC "
                "client has no getSignaturesForAddress method"
            ),
        }

    # Durable reuse: completed per-pool entries from a stored
    # investigation are reused with zero RPC calls; incomplete
    # entries resume from their stored cursor.
    prior_cursors: dict[str, str | None] = {}
    prior_pages: dict[str, int] = {}
    prior_sigs: dict[str, int] = {}
    if prior_record is not None:
        if validate_pool_creations_record(prior_record, mint):
            for address, prior in prior_record["pools"].items():
                if address not in entries:
                    continue
                if prior.get("status") == "complete":
                    entry = dict(prior)
                    entry["retrieved_from"] = "prior_investigation_record"
                    entry["pages_walked_this_run"] = 0
                    entries[address] = entry
                else:
                    prior_cursors[address] = prior.get("cursor")
                    prior_pages[address] = int(
                        prior.get("pages_walked") or 0
                    )
                    prior_sigs[address] = int(
                        prior.get("signatures_walked") or 0
                    )
        else:
            logger.warning(json.dumps({
                "event": "pool_creations_prior_record_invalid",
                "mint": mint,
            }))

    checkpoint_path = (
        _checkpoint_path(checkpoint_dir, mint)
        if checkpoint_dir is not None else None
    )
    checkpoint = (
        _load_checkpoint(checkpoint_path, mint)
        if checkpoint_path is not None else None
    )
    if checkpoint is not None:
        for address, saved in checkpoint["pools"].items():
            if address not in entries:
                continue
            entry = entries[address]
            if entry["status"] == "complete":
                continue
            if saved.get("status") == "complete" and isinstance(
                saved.get("creation_signature"), str
            ) and saved.get("creation_signature"):
                restored = _blank_pool_entry(address, entry["dex"])
                restored.update({
                    key: value for key, value in saved.items()
                    if key in restored
                })
                restored["retrieved_from"] = "checkpoint"
                restored["pages_walked_this_run"] = 0
                entries[address] = restored
            elif address not in prior_cursors:
                prior_cursors[address] = saved.get("cursor")
                prior_pages[address] = int(saved.get("pages_walked") or 0)
                prior_sigs[address] = int(
                    saved.get("signatures_walked") or 0
                )

    # The bonding curve is wired from the creator record with
    # zero new calls — before any walk runs, so a later migration
    # link found in the PumpSwap pool's creation transaction can
    # attach to it.
    bonding = bonding_curve_creation(creator_record, pool_list)
    if bonding is not None and bonding["pool"] in entries:
        entry = entries[bonding["pool"]]
        if entry["status"] != "complete":
            entry.update({
                "status": "complete",
                "creation_signature": bonding["creation_signature"],
                "creation_slot": bonding["creation_slot"],
                "creation_block_time": bonding["creation_block_time"],
                "creation_block_time_unix": bonding[
                    "creation_block_time_unix"
                ],
                "verification_method": bonding["verification_method"],
                "evidence": bonding["evidence"],
                "error": None,
                "walk_complete": True,
                "retrieved_from": "creator_record",
                "observed_at_utc": _now_iso(),
            })

    pages_this_run = 0
    tx_fetches_this_run = 0
    walked_addresses: set[str] = set()
    for pool in pool_list:
        address = _pool_address(pool)
        if not address or address not in entries:
            continue
        if address in walked_addresses:
            # Duplicate pool address: never walk it twice.
            continue
        walked_addresses.add(address)
        entry = entries[address]
        if entry["status"] == "complete":
            continue
        dex = _pool_dex(pool)
        if dex in UNWALKABLE_DEXES:
            entry.update({
                "status": "unattested",
                "error": UNWALKABLE_DEXES[dex],
                "observed_at_utc": _now_iso(),
            })
            continue
        expected_unix = _unix_from_iso(_pool_created_at(pool))
        before = prior_cursors.get(address)
        base_pages = prior_pages.get(address, 0)
        base_sigs = prior_sigs.get(address, 0)
        remaining_total = max_pages_total - pages_this_run
        if remaining_total <= 0:
            # Shared stage budget exhausted: do not start this
            # pool's walk. It stays incomplete with its resume
            # cursor preserved (partial coverage, disclosed).
            entry.update({
                "status": "incomplete",
                "error": (
                    "creation-signature walk incomplete: the shared "
                    f"{max_pages_total}-page per-run budget across "
                    "all pools was exhausted before this pool was "
                    "walked; it resumes in a later investigation"
                ),
                "cursor": before,
                "pages_walked": base_pages,
                "pages_walked_this_run": 0,
                "signatures_walked": base_sigs,
                "observed_at_utc": _now_iso(),
            })
            continue
        oldest, progress = _walk_oldest_signature(
            get_signatures, address, before=before,
            max_pages=min(max_pages_per_pool, remaining_total),
            pace_s=pace_s,
        )
        entry["pages_walked"] = base_pages + progress["pages_walked"]
        entry["pages_walked_this_run"] = progress["pages_walked"]
        entry["signatures_walked"] = (
            base_sigs + progress["signatures_walked"]
        )
        pages_this_run += progress["pages_walked"]
        if not progress["walk_complete"]:
            # Incomplete (budget exhausted) or failed (no signature
            # ever returned / RPC failure): the distinction is
            # whether the walk made progress. A budget exhaustion
            # resumes in a later investigation; a failure names its
            # reason and does not resume from a cursor.
            if progress["error"] and "incomplete" in progress["error"]:
                entry["status"] = "incomplete"
            elif oldest is None:
                entry["status"] = "failed"
            else:
                entry["status"] = "incomplete"
            entry["error"] = progress["error"]
            if remaining_total < max_pages_per_pool and progress["error"]:
                entry["error"] = (
                    f"{progress['error']} (shared "
                    f"{max_pages_total}-page per-run budget across "
                    "all pools)"
                )
            entry["cursor"] = progress["cursor"]
            entry["observed_at_utc"] = _now_iso()
            continue
        # Walk complete: read the creation transaction once.
        assert oldest is not None  # walk_complete implies a page was seen
        signature = oldest["signature"]
        slot = oldest.get("slot")
        block_time = oldest.get("blockTime")
        entry["creation_signature"] = signature
        entry["creation_slot"] = slot if isinstance(slot, int) else None
        entry["creation_block_time_unix"] = (
            block_time if isinstance(block_time, int) else None
        )
        entry["creation_block_time"] = _iso_from_unix(block_time)
        entry["walk_complete"] = True
        if not callable(get_transaction):
            entry["status"] = "failed"
            entry["error"] = (
                "creation transaction could not be read: the RPC "
                "client has no get_transaction method"
            )
            entry["observed_at_utc"] = _now_iso()
            continue
        tx_fetches_this_run += 1
        try:
            tx = get_transaction(signature)
        except Exception as exc:  # noqa: BLE001 - lookup failure, not a crash
            entry["status"] = "failed"
            entry["error"] = (
                "creation transaction lookup failed: "
                f"{str(exc) or exc.__class__.__name__}"
            )
            entry["observed_at_utc"] = _now_iso()
            continue
        verified = verify_pool_creation_transaction(
            tx, address, dex, expected_unix,
            migration_source_pool=(
                bonding["pool"] if bonding is not None and dex == "pumpswap"
                else None
            ),
        )
        entry["status"] = verified["status"]
        entry["verification_method"] = verified["verification_method"]
        entry["evidence"] = verified["evidence"]
        entry["error"] = verified["error"]
        entry["observed_at_utc"] = _now_iso()
        entry["retrieved_from"] = "live_walk"
        if verified["migration"] is not None and bonding is not None:
            source = verified["migration"]["source_pool"]
            if source in entries:
                entries[source]["migration"] = verified["migration"]
                entries[source]["observed_at_utc"] = _now_iso()

    record = {
        "mint": mint,
        "status": _overall_status(),
        "pools": entries,
        "attested_count": sum(
            1 for e in entries.values() if e["status"] == "complete"
        ),
        "pool_count": len(entries),
        "pages_walked": sum(e["pages_walked"] for e in entries.values()),
        "pages_walked_this_run": pages_this_run,
        "pages_budget_total": max_pages_total,
        "tx_fetches_this_run": tx_fetches_this_run,
        "observed_at_utc": _now_iso(),
        "retrieved_from": "live_walk",
        "error": None,
    }
    if checkpoint_path is not None:
        _save_checkpoint(checkpoint_path, {
            "mint": mint,
            "pools": {
                address: {
                    **entry,
                    "cursor": entry.get("cursor"),
                }
                for address, entry in entries.items()
            },
            "observed_at_utc": record["observed_at_utc"],
        })
    return record
