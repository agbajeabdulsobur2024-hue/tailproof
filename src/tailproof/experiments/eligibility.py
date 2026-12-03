"""Experiment-runner eligibility gate for Route C measurements (D-19).

Integration point
-----------------
:func:`tailproof.experiments.runner.run_signal_a` consumes a list of
``records`` and passes them straight to the reference
``signal_a.evaluate()`` — it performs NO admission check of its own.
This module is the gate that must run BEFORE ``run_signal_a``: call
:func:`admit_observations` (or :func:`prepare_experiment_records`) on
the raw measurement dicts, feed only the returned ``admitted``
(EXACT) records to the runner, and keep the admission report as part
of the run evidence. ``runner.py`` is deliberately NOT modified: the
gate is an explicit, separately auditable step, so a run record can
never silently contain a measurement that bypassed it.

Contracts enforced here (D-15, D-18, D-19)
-------------------------------------------
1. **Pilot scope (D-19).** Only Raydium AMM V4 SOL-quote and
   PumpSwap SOL-quote pools may enter the pilot. Anything else —
   LaunchLab, pump.fun bonding curves, Meteora USDC-quote, CPMM,
   CLMM, unknown programs — is rejected with an explicit reason
   code, recorded per pool in the report's ``not_admitted`` list.
   Nothing is silently dropped: every input dict is accounted for
   in exactly one of ``admitted`` / ``included_non_exact`` /
   ``not_admitted``.
2. **EXACT-only by default (D-15).** APPROXIMATE and UNAVAILABLE
   measurements are excluded by default. Including them requires an
   explicit loud opt-in (``include_non_exact=True`` plus a non-empty
   ``non_exact_reason``); they are then reported in the separately
   labelled ``included_non_exact`` section, never blended into the
   admitted EXACT set. ``prepare_experiment_records`` returns only
   the EXACT records for the runner.
3. **Evidence + rules version preserved.** Every admitted
   observation is a copy of the measurement dict re-stamped by
   ``attach_classification()`` (fresh classification under the
   current rules version), with its ``vault_evidence``,
   ``boundary_trade`` and ``classification_version`` intact, plus an
   ``eligibility`` stamp naming the program, quote asset, scope
   decision (D-19) and admission path.
4. **Boundary Trade (D-18).** Every admitted observation must carry
   a saved :class:`BoundaryTrade` record (original prices,
   timestamp, slot, signature). A measurement without one is
   rejected — pre-D-18 measurements (all fifteen validated pools)
   are therefore inadmissible until re-measured with the Trade
   saved. Existing measurements are not rewritten.
5. **Event-verification evidence required.** A classification
   without its event-verification evidence cannot enter as EXACT.
   This gate requires the classification record to carry the
   evidence fields (``intervening_check_performed`` and
   ``boundary_verified_onchain_last`` present as keys — their
   values may be True/False/None, i.e. "checked and true", "checked
   and false", or "recorded as unknown"; the classifier downgrades
   accordingly). A record where the fields are ABSENT is rejected
   with ``missing_event_verification_evidence``: absence means the
   check was never recorded, and the gate cannot tell a checked
   limitation from an unchecked guess. Rejection — not downgrade —
   was chosen because the missing field is evidence about the
   measurement process itself, not a property of the pool; silently
   re-labelling it would invent a provenance the record does not
   have.

Dependency on track (b)
-----------------------
This module does NOT re-implement LP-event detection or
on-chain-last verification. It consumes the output of
``tailproof.liquidity.classifications.classify_measurement``
(rules version ``CLASSIFICATION_VERSION``) and the evidence-field
contract documented in that module. Track (b)'s reconciliation
landed in the working tree during this milestone as rules
v2026-12-03.2 (see ``classifications.py``; D-20): a *partial*
intervening check (``intervening_check_partial`` — targeted or
sampled walk, e.g. the I5 case: 103 of 16,695 in-window signatures
classified) is APPROXIMATE, never EXACT, and ``attach_classification``
now stamps a ``classification_record_id`` binding the classification
to one measurement record, so a classification stamped on the
recorded (pre-fix) measurement can never silently be inherited by
a corrected re-measurement. This gate consumes both: it requires
``intervening_check_partial`` to be present as a key (EXACT
requires an exhaustive check, and exhaustiveness must be attested
explicitly — the classifier trusts the caller's attestation and
cannot audit it), and it re-stamps every admitted observation via
``attach_classification``, so a stale stamped classification is
always replaced by a fresh one bound to the record's current
fields. If track (b) changes the rules version or the evidence
fields again, this module's ``REQUIRED_EVENT_VERIFICATION_FIELDS``
and version expectations must be updated to match; the classifier
remains the single authority on what EXACT means. NOTE (3 Dec
2026): the D-20 decision entry and the reconciliation note
(``research/signal_a/classification_reconciliation.md``) had not
landed in this checkout when this gate was finalised — the code
references D-20 but no D-20 entry exists in ``docs/DECISIONS.md``
yet. That is track (b)'s / the coordinator's to reconcile; this
module pins the rules version it was verified against
(v2026-12-03.2) so any later change fails loud in tests rather
than silently.

Pool-program determination
--------------------------
The program is read, in order: (a) explicit ``pool_program`` /
``quote_asset`` fields when the caller supplies them (e.g. from the
population frame); (b) derived from the measurement's
``vault_evidence.pool_instructions`` program ids and the WSOL vault
mint. If the explicit and derived programs disagree, the pool is
rejected (``program_conflict``) — the gate never guesses which is
right. If neither source establishes the program, the pool is
rejected (``pool_program_not_established``). Program ids below
mirror ``route_c._layout_for`` / D-14; they are duplicated here
rather than imported so the experiments layer keeps the dict
contract with the liquidity layer (the same boundary
``classifications.py`` keeps with ``route_c``). A test asserts the
duplicated ids match ``route_c``'s constants, so drift fails loud.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from tailproof.experiments.compute import canonical_json
from tailproof.experiments.evidence import EvidenceStore
from tailproof.liquidity.classifications import (
    CLASSIFICATION_VERSION,
    Classification,
    attach_classification,
)

logger = logging.getLogger(__name__)

__all__ = [
    "SCOPE_DECISION",
    "SUPPORTED_POOLS",
    "BoundaryTrade",
    "EligibilityDecision",
    "EligibilityError",
    "AdmissionReport",
    "attach_boundary_trade",
    "save_boundary_trade",
    "check_pool_eligibility",
    "admit_observations",
    "prepare_experiment_records",
    "REQUIRE_BOUNDARY_TRADE_RECORD",
]

SCOPE_DECISION = "D-19"

# D-19 pilot scope: (program, quote asset) pairs admitted to the pilot.
SUPPORTED_POOLS: frozenset[tuple[str, str]] = frozenset(
    {
        ("raydium_amm_v4", "SOL"),
        ("pumpswap", "SOL"),
    }
)

# Program ids, mirroring route_c.py / D-14 (see module docstring).
# LaunchLab id verified from expanded_validation §5 (Jupiter
# multi-hop boundary txs); Meteora/CPMM/CLMM program ids are NOT
# listed here — those programs are rejected via the explicit
# ``pool_program`` field or as unknown programs, never by guessing
# an id. Do not add an id without a verified transaction in evidence.
RAYDIUM_AMM_V4_PROGRAM_ID = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
PUMPSWAP_PROGRAM_ID = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
LAUNCHLAB_PROGRAM_ID = "LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj"

WSOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"

_PROGRAM_IDS: dict[str, str] = {
    RAYDIUM_AMM_V4_PROGRAM_ID: "raydium_amm_v4",
    PUMPSWAP_PROGRAM_ID: "pumpswap",
    LAUNCHLAB_PROGRAM_ID: "raydium_launchlab",
}

# Explicit ``pool_program`` spellings accepted (normalised: lowercased,
# spaces/hyphens collapsed to underscores). Bare "raydium" is
# deliberately NOT mapped: it is ambiguous across AMM V4 / LaunchLab /
# CPMM / CLMM, and ambiguity fails closed.
_PROGRAM_ALIASES: dict[str, str] = {
    "raydium_amm_v4": "raydium_amm_v4",
    "raydium_ammv4": "raydium_amm_v4",
    "raydium_v4": "raydium_amm_v4",
    "amm_v4": "raydium_amm_v4",
    "pumpswap": "pumpswap",
    "pump_swap": "pumpswap",
    "raydium_launchlab": "raydium_launchlab",
    "launchlab": "raydium_launchlab",
    "raydium_cpmm": "raydium_cpmm",
    "cpmm": "raydium_cpmm",
    "raydium_clmm": "raydium_clmm",
    "clmm": "raydium_clmm",
    "meteora": "meteora",
    "pumpfun_bonding_curve": "pumpfun_bonding_curve",
    "pump_fun_bonding_curve": "pumpfun_bonding_curve",
    "pumpfun": "pumpfun_bonding_curve",
    "bonding_curve": "pumpfun_bonding_curve",
}

# Evidence fields the classification record must carry (presence of
# the key, not truthiness of the value — see module docstring §5).
# ``intervening_check_partial`` is required as a key per D-20 /
# rules v2026-12-03.2: EXACT requires an exhaustive intervening
# check, and exhaustiveness must be attested explicitly (False =
# exhaustive, True = partial, which the classifier makes
# APPROXIMATE). An absent key would let a targeted walk silently
# present as exhaustive.
REQUIRED_EVENT_VERIFICATION_FIELDS: tuple[str, ...] = (
    "intervening_check_performed",
    "intervening_check_partial",
    "boundary_verified_onchain_last",
)

# D-18 policy switch. True = a measurement without a saved boundary
# Trade record cannot be admitted. Relaxing this needs a new
# decision; do not flip it to work around a missing record.
REQUIRE_BOUNDARY_TRADE_RECORD = True

# -- reason codes (stable, machine-readable) -------------------------------
REASON_UNSUPPORTED_POOL_PROGRAM = "unsupported_pool_program"
REASON_UNSUPPORTED_QUOTE_ASSET = "unsupported_quote_asset"
REASON_POOL_PROGRAM_NOT_ESTABLISHED = "pool_program_not_established"
REASON_AMBIGUOUS_POOL_PROGRAM = "ambiguous_pool_program"
REASON_PROGRAM_CONFLICT = "program_conflict"
REASON_MISSING_EVENT_VERIFICATION = "missing_event_verification_evidence"
REASON_MISSING_BOUNDARY_TRADE = "missing_boundary_trade_record"
REASON_INVALID_BOUNDARY_TRADE = "invalid_boundary_trade_record"
REASON_NON_EXACT_EXCLUDED = "non_exact_excluded_by_default"


class EligibilityError(ValueError):
    """Misuse of the eligibility gate itself (e.g. a loud opt-in
    without a reason). Distinct from per-pool rejections, which are
    recorded in the admission report, never raised."""


# -- Boundary Trade (D-18) ---------------------------------------------------

@dataclass(frozen=True)
class BoundaryTrade:
    """The boundary Trade object, saved with every Route C measurement.

    This is the record D-18 requires: the CoinGecko boundary trade's
    own prices (``price_from_in_usd`` / ``price_to_in_usd``) plus its
    timestamp, slot and signature, so corrected USD totals can be
    re-derived offline. The prices come from the trade; the slot and
    block time come from the RPC transaction (``RouteCResult.slot`` /
    ``block_time``) — the CoinGecko ``Trade`` carries no slot.
    ``from_token_*`` / ``to_token_*`` and ``volume_in_usd`` are kept
    so the record is a faithful copy of the trade, not just its
    prices.
    """

    signature: str
    block_timestamp: str  # ISO 8601 UTC, the trade's block_timestamp
    slot: int
    price_from_in_usd: Decimal
    price_to_in_usd: Decimal
    block_time: int | None = None
    kind: str | None = None
    volume_in_usd: Decimal | None = None
    from_token_address: str | None = None
    to_token_address: str | None = None
    from_token_amount: str | None = None
    to_token_amount: str | None = None
    pool: str | None = None
    horizon_iso: str | None = None

    def to_dict(self) -> dict:
        """JSON-serialisable form (Decimals as strings)."""
        data = asdict(self)
        for key in ("price_from_in_usd", "price_to_in_usd", "volume_in_usd"):
            value = data[key]
            data[key] = str(value) if value is not None else None
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "BoundaryTrade":
        """Validate a boundary-trade dict and build the record.

        Raises ValueError naming the missing/invalid field. A record
        that cannot be validated is never stored or attached: a
        half-saved Trade is worse than a missing one, because it
        looks like evidence.
        """
        if not isinstance(data, dict):
            raise ValueError("boundary trade record must be a dict")
        signature = data.get("signature") or data.get("tx_hash")
        if not isinstance(signature, str) or not signature:
            raise ValueError(
                "boundary trade record is missing a signature/tx_hash")
        block_timestamp = data.get("block_timestamp")
        if not isinstance(block_timestamp, str) or not block_timestamp:
            raise ValueError(
                "boundary trade record is missing block_timestamp")
        slot = data.get("slot")
        if isinstance(slot, bool) or not isinstance(slot, int):
            raise ValueError(
                "boundary trade record is missing slot (int, from the "
                "RPC transaction — the CoinGecko trade carries no slot)")
        block_time = data.get("block_time")
        if block_time is not None and (
                isinstance(block_time, bool)
                or not isinstance(block_time, int)):
            raise ValueError("boundary trade record block_time must be an int")
        prices = {}
        for key in ("price_from_in_usd", "price_to_in_usd"):
            raw = data.get(key)
            try:
                value = Decimal(str(raw)) if raw is not None else None
            except InvalidOperation:
                value = None
            if value is None or value <= 0:
                raise ValueError(
                    f"boundary trade record is missing a positive {key}")
            prices[key] = value
        volume = data.get("volume_in_usd")
        if volume is not None:
            try:
                volume = Decimal(str(volume))
            except InvalidOperation as exc:
                raise ValueError(
                    "boundary trade record volume_in_usd is not a number"
                ) from exc
        return cls(
            signature=signature,
            block_timestamp=block_timestamp,
            slot=slot,
            price_from_in_usd=prices["price_from_in_usd"],
            price_to_in_usd=prices["price_to_in_usd"],
            block_time=block_time,
            kind=data.get("kind"),
            volume_in_usd=volume,
            from_token_address=data.get("from_token_address"),
            to_token_address=data.get("to_token_address"),
            from_token_amount=(
                str(data["from_token_amount"])
                if data.get("from_token_amount") is not None else None),
            to_token_amount=(
                str(data["to_token_amount"])
                if data.get("to_token_amount") is not None else None),
            pool=data.get("pool"),
            horizon_iso=data.get("horizon_iso"),
        )

    @classmethod
    def from_route_c_dict(cls, result: dict) -> "BoundaryTrade":
        """Build the record from a ``RouteCResult.to_dict()``-shaped dict.

        The dict must already carry a ``boundary_trade`` sub-dict
        (stamped by :func:`attach_boundary_trade` at measurement
        time); the slot/block time are taken from the result when the
        sub-dict omits them. A result with no ``boundary_trade``
        sub-dict raises: its prices were never saved (the D-18 gap),
        and no price can be reconstructed from the derived
        ``sol_usd`` / ``token_usd`` fields.
        """
        if not isinstance(result, dict):
            raise ValueError("measurement must be a dict")
        trade = result.get("boundary_trade")
        if not isinstance(trade, dict):
            raise ValueError(
                "measurement carries no boundary_trade record "
                "(D-18: the boundary Trade was not saved with this "
                "measurement); existing measurements are not rewritten, "
                "re-measure with the Trade saved")
        merged = dict(trade)
        merged.setdefault("signature", result.get("signature")
                          or result.get("boundary_tx_hash"))
        merged.setdefault("slot", result.get("slot"))
        merged.setdefault("block_time", result.get("block_time"))
        merged.setdefault("block_timestamp",
                          result.get("boundary_block_timestamp"))
        merged.setdefault("pool", result.get("pool"))
        merged.setdefault("horizon_iso", result.get("horizon_iso"))
        return cls.from_dict(merged)


def attach_boundary_trade(measurement: dict, trade: BoundaryTrade | dict
                          ) -> dict:
    """Return a copy of ``measurement`` carrying its boundary Trade.

    This is the call the measurement path must make: in
    ``measure_boundary_liquidity`` (track (a)) the ``Trade`` returned
    by the CoinGecko client is still in hand alongside the RPC
    transaction's slot — that call site builds the
    :class:`BoundaryTrade` and stamps it here before the result is
    serialised. The input dict is not mutated.
    """
    if not isinstance(measurement, dict):
        raise ValueError("measurement must be a dict")
    record = trade if isinstance(trade, BoundaryTrade) else \
        BoundaryTrade.from_dict(trade)
    out = dict(measurement)
    out["boundary_trade"] = record.to_dict()
    return out


def save_boundary_trade(store: EvidenceStore, trade: BoundaryTrade | dict,
                        label: str | None = None,
                        note: str = "") -> dict:
    """Persist a boundary Trade record write-once in an evidence store.

    Returns the stored record's evidence entry as a dict (filename,
    sha256, size). The store refuses to overwrite, so a saved Trade
    is immutable evidence; re-saving the same trade under the same
    timestamp+label raises FileExistsError from the store.
    """
    record = trade if isinstance(trade, BoundaryTrade) else \
        BoundaryTrade.from_dict(trade)
    if label is None:
        pool_part = (record.pool or "unknown-pool")[:8]
        label = f"boundary-trade-{pool_part}-{record.signature[:8]}"
    entry = store.store(
        canonical_json(record.to_dict()), label=label, note=note or
        f"boundary trade {record.signature} for pool {record.pool}")
    return entry.as_dict()


# -- Pool eligibility (D-19) -------------------------------------------------

def _normalise_program(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    key = "_".join(value.strip().lower().replace("-", " ").split())
    return _PROGRAM_ALIASES.get(key)


def _normalise_quote(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    quote = value.strip().upper()
    if quote in ("SOL", "WSOL"):
        return "SOL"
    return quote


def _derive_program(measurement: dict) -> tuple[str | None, list[str]]:
    """Program derived from ``vault_evidence.pool_instructions``.

    Returns (program, reasons). ``None`` program with no reasons
    means "no derivation source present"; with reasons means the
    derivation itself failed (ambiguous/conflicting instructions).
    """
    evidence = measurement.get("vault_evidence")
    if not isinstance(evidence, dict):
        return None, []
    programs = evidence.get("pool_instructions")
    if not isinstance(programs, list) or not programs:
        return None, []
    derived = {_PROGRAM_IDS.get(p) for p in programs if isinstance(p, str)}
    derived.discard(None)
    unknown = [p for p in programs
               if isinstance(p, str) and p not in _PROGRAM_IDS]
    if len(derived) > 1:
        return None, [REASON_AMBIGUOUS_POOL_PROGRAM]
    if len(derived) == 1:
        return next(iter(derived)), []
    if unknown:
        # Instructions name a program this gate does not know: the
        # pool's program is not established, never assumed supported.
        return None, [REASON_POOL_PROGRAM_NOT_ESTABLISHED]
    return None, []


def _derive_quote(measurement: dict) -> str | None:
    sol_vault = measurement.get("sol_vault")
    if isinstance(sol_vault, dict) and sol_vault.get("mint") == WSOL_MINT:
        return "SOL"
    if isinstance(sol_vault, dict) and sol_vault.get("mint") == USDC_MINT:
        return "USDC"
    return None


@dataclass(frozen=True)
class EligibilityDecision:
    """Outcome of :func:`check_pool_eligibility` for one pool."""

    eligible: bool
    pool: str
    program: str | None
    quote_asset: str | None
    program_source: str  # "explicit" | "derived" | "none"
    reasons: list[str] = field(default_factory=list)
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def check_pool_eligibility(measurement: dict) -> EligibilityDecision:
    """Decide whether one pool may enter the D-19 pilot cohort.

    Reads explicit ``pool_program`` / ``quote_asset`` fields when
    present, else derives the program from the vault evidence and
    the quote asset from the WSOL vault. Never raises on malformed
    input: an undecidable pool is ineligible, with reasons naming
    why. The classification of the measurement plays no part here —
    eligibility is about the pool type, decided before any
    measurement is trusted.
    """
    if not isinstance(measurement, dict):
        return EligibilityDecision(
            eligible=False, pool="?", program=None, quote_asset=None,
            program_source="none",
            reasons=[REASON_POOL_PROGRAM_NOT_ESTABLISHED],
            detail="measurement is not a dict; pool type cannot be established.",
        )
    pool = str(measurement.get("pool") or "?")

    explicit_program = _normalise_program(measurement.get("pool_program"))
    explicit_quote = _normalise_quote(measurement.get("quote_asset"))
    derived_program, derive_reasons = _derive_program(measurement)
    derived_quote = _derive_quote(measurement)

    reasons: list[str] = list(derive_reasons)
    program: str | None
    source: str
    if explicit_program is not None and derived_program is not None:
        if explicit_program != derived_program:
            reasons.append(REASON_PROGRAM_CONFLICT)
            return EligibilityDecision(
                eligible=False, pool=pool, program=explicit_program,
                quote_asset=explicit_quote or derived_quote,
                program_source="explicit",
                reasons=reasons,
                detail=(
                    f"explicit pool_program {explicit_program!r} "
                    f"disagrees with the program derived from the "
                    f"vault evidence ({derived_program!r}); refusing "
                    "to guess which is right."),
            )
        program, source = explicit_program, "explicit"
    elif explicit_program is not None:
        program, source = explicit_program, "explicit"
    elif derived_program is not None:
        program, source = derived_program, "derived"
    else:
        program, source = None, "none"
        if REASON_POOL_PROGRAM_NOT_ESTABLISHED not in reasons:
            reasons.append(REASON_POOL_PROGRAM_NOT_ESTABLISHED)

    quote = explicit_quote or derived_quote
    if program is None:
        return EligibilityDecision(
            eligible=False, pool=pool, program=None, quote_asset=quote,
            program_source=source, reasons=reasons,
            detail=(
                "pool program cannot be established from the "
                "measurement (no pool_program field and no known "
                "swap-program id in vault_evidence.pool_instructions); "
                "an unestablished program is never assumed supported."),
        )
    if (program, quote) not in SUPPORTED_POOLS:
        if quote is None:
            reasons.append(REASON_UNSUPPORTED_QUOTE_ASSET)
            detail = (
                f"pool program is {program} but the quote asset cannot "
                "be established (no WSOL vault, no quote_asset field); "
                "a non-SOL-quote pool cannot be admitted to the "
                "SOL-quote pilot.")
        elif program not in {p for p, _ in SUPPORTED_POOLS}:
            reasons.append(REASON_UNSUPPORTED_POOL_PROGRAM)
            detail = (
                f"pool program {program} is out of the D-19 pilot "
                f"scope (supported: Raydium AMM V4 and PumpSwap, "
                "SOL-quote only).")
        else:
            reasons.append(REASON_UNSUPPORTED_QUOTE_ASSET)
            detail = (
                f"pool program {program} is supported but the quote "
                f"asset is {quote}, not SOL; the pilot is SOL-quote "
                "only (D-19).")
        return EligibilityDecision(
            eligible=False, pool=pool, program=program, quote_asset=quote,
            program_source=source, reasons=reasons, detail=detail)

    return EligibilityDecision(
        eligible=True, pool=pool, program=program, quote_asset=quote,
        program_source=source, reasons=[],
        detail=(
            f"eligible for the D-19 pilot: {program} SOL-quote pool "
            f"(program established via {source})."),
    )


# -- Admission -----------------------------------------------------------------

@dataclass
class AdmissionReport:
    """Everything the gate decided about one batch of measurements."""

    admitted: list[dict] = field(default_factory=list)
    included_non_exact: list[dict] = field(default_factory=list)
    not_admitted: list[dict] = field(default_factory=list)
    non_exact_included: bool = False
    non_exact_reason: str = ""
    classification_version: str = CLASSIFICATION_VERSION
    scope_decision: str = SCOPE_DECISION

    def to_dict(self) -> dict:
        return {
            "admitted": self.admitted,
            "included_non_exact": self.included_non_exact,
            "not_admitted": self.not_admitted,
            "non_exact_included": self.non_exact_included,
            "non_exact_reason": self.non_exact_reason,
            "classification_version": self.classification_version,
            "scope_decision": self.scope_decision,
            "counts": self.counts,
        }

    @property
    def counts(self) -> dict:
        return {
            "admitted_exact": len(self.admitted),
            "included_non_exact": len(self.included_non_exact),
            "not_admitted": len(self.not_admitted),
            "total": (len(self.admitted) + len(self.included_non_exact)
                      + len(self.not_admitted)),
        }


def _require_event_verification_evidence(measurement: dict) -> list[str]:
    """Reason codes for missing event-verification evidence fields."""
    missing = [f for f in REQUIRED_EVENT_VERIFICATION_FIELDS
               if f not in measurement]
    if missing:
        return [REASON_MISSING_EVENT_VERIFICATION]
    return []


def admit_observations(
    measurements: list[dict],
    *,
    include_non_exact: bool = False,
    non_exact_reason: str = "",
) -> AdmissionReport:
    """Gate a batch of Route C measurements for the D-19 pilot.

    Every input is accounted for in exactly one of ``admitted``
    (EXACT), ``included_non_exact`` (opt-in only) or
    ``not_admitted`` (with per-pool reasons) — nothing is silently
    dropped. Raises :class:`EligibilityError` if ``include_non_exact``
    is requested without a non-empty reason (the loud opt-in rule,
    mirroring ``aggregate_measurements``).
    """
    if include_non_exact and not non_exact_reason.strip():
        raise EligibilityError(
            "include_non_exact=True requires a non-empty "
            "non_exact_reason stating why non-EXACT measurements are "
            "being included; refusing to blend them silently.")

    report = AdmissionReport(
        non_exact_included=bool(include_non_exact),
        non_exact_reason=non_exact_reason if include_non_exact else "",
    )

    for measurement in measurements:
        pool = (measurement.get("pool") if isinstance(measurement, dict)
                else "?")
        pool = str(pool or "?")

        def _reject(reasons: list[str], detail: str) -> None:
            report.not_admitted.append({
                "pool": pool,
                "reasons": list(reasons),
                "detail": detail,
                "classification_version": CLASSIFICATION_VERSION,
                "scope_decision": SCOPE_DECISION,
            })

        # 1. Pool type (D-19 scope), decided before any measurement
        #    is trusted.
        decision = check_pool_eligibility(
            measurement if isinstance(measurement, dict) else {})
        if not decision.eligible:
            _reject(decision.reasons, decision.detail)
            continue

        # 2. Event-verification evidence must be carried by the
        #    record (see module docstring §5). Absence rejects.
        missing_evidence = _require_event_verification_evidence(measurement)
        if missing_evidence:
            _reject(
                missing_evidence,
                "classification record does not carry its "
                "event-verification evidence fields "
                f"({', '.join(REQUIRED_EVENT_VERIFICATION_FIELDS)}); "
                "a classification without that evidence cannot enter "
                "as EXACT, and the gate will not invent the "
                "provenance by re-labelling it.")
            continue

        # 3. Boundary Trade record (D-18).
        if REQUIRE_BOUNDARY_TRADE_RECORD:
            trade = measurement.get("boundary_trade")
            if not isinstance(trade, dict):
                _reject(
                    [REASON_MISSING_BOUNDARY_TRADE],
                    "measurement carries no saved boundary Trade record "
                    "(D-18); prices cannot be re-derived offline, so "
                    "the measurement cannot be admitted. Existing "
                    "measurements are not rewritten — re-measure with "
                    "the Trade saved.")
                continue
            try:
                BoundaryTrade.from_dict(trade)
            except ValueError as exc:
                _reject(
                    [REASON_INVALID_BOUNDARY_TRADE],
                    f"saved boundary Trade record is invalid: {exc}")
                continue

        # 4. Fresh classification under the current rules version.
        #    The classifier is the single authority on EXACT; this
        #    gate consumes its output, never re-implements it.
        admitted = attach_classification(measurement)
        label = admitted.get("classification")
        stamp = {
            "program": decision.program,
            "quote_asset": decision.quote_asset,
            "program_source": decision.program_source,
            "scope_decision": SCOPE_DECISION,
        }
        if label == Classification.EXACT.value:
            admitted["eligibility"] = {**stamp, "admission_path": "exact"}
            report.admitted.append(admitted)
        elif include_non_exact:
            admitted["eligibility"] = {
                **stamp, "admission_path": "non_exact_opt_in"}
            report.included_non_exact.append(admitted)
            logger.warning(
                "non-EXACT measurement admitted via loud opt-in: pool "
                "%s classification %s reason: %s",
                pool, label, non_exact_reason)
        else:
            _reject(
                [REASON_NON_EXACT_EXCLUDED] + list(
                    admitted.get("classification_reasons") or []),
                f"measurement classifies {label}, not EXACT, and no "
                "non-EXACT opt-in was given (D-15 EXACT-only default). "
                "Re-run with include_non_exact=True and a reason to "
                "report it separately, never blended into the EXACT set.")
    return report


def prepare_experiment_records(
    measurements: list[dict],
    *,
    include_non_exact: bool = False,
    non_exact_reason: str = "",
) -> tuple[list[dict], AdmissionReport]:
    """Gate measurements and return the records for ``run_signal_a``.

    Returns ``(exact_records, report)``. ``exact_records`` contains
    ONLY the admitted EXACT observations — the only records the
    Signal A runner may consume as measurements. Non-EXACT
    measurements admitted via opt-in live in
    ``report.included_non_exact`` as a separate ledger and are NEVER
    returned here: a caller that wants a sensitivity analysis must
    take them from the report explicitly, not from the runner input.
    The Signal A experiment itself is NOT authorised to consume
    these measurements (D-19); this function prepares the gate, not
    the run.
    """
    report = admit_observations(
        measurements, include_non_exact=include_non_exact,
        non_exact_reason=non_exact_reason)
    return list(report.admitted), report
