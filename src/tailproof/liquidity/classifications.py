"""Measurement classifications for Route C liquidity measurements.

A Route C measurement is the liquidity of a pool at a horizon T, read
from the pool vaults' post-transaction balances in one boundary
transaction (see :mod:`tailproof.liquidity.route_c`). The raw number
alone does not say how much it may be trusted: the boundary trade may
not be the last vault-touching transaction at or before T, an LP
deposit/withdrawal may have landed between the boundary trade and T,
the vaults may have been identified ambiguously (notably on multi-hop
Jupiter routes through two Raydium pools), or the USD valuation may
not reconcile. This module makes that trust explicit, per
measurement, so that no approximate or unavailable measurement can
silently enter the Signal A experiment as an exact one.

Outcomes (frozen for this milestone; see ``docs/DECISIONS.md`` D-15):

- ``EXACT`` — the required transaction + vault evidence is available;
  no unexplained intervening balance changes exist; both sides
  reconcile; the valuation methodology is sufficiently supported.
- ``APPROXIMATE`` — a defensible estimate exists; a known limitation
  or uncertainty remains; the uncertainty is quantified or bounded
  where possible.
- ``UNAVAILABLE`` — required evidence is missing or contradictory;
  the system cannot safely establish liquidity at T.

Rules summary (the code is authoritative; see
:func:`classify_measurement`):

- ``UNAVAILABLE`` if any required evidence is missing or
  contradictory: no boundary trade / transaction, missing vaults,
  unresolved vault addresses, vault addresses that do not match the
  expected vaults, ambiguous vault selection (e.g. two
  authority-owned WSOL balances on a multi-hop transaction resolved
  by owner+mint only), vault mint or ownership mismatches, vault
  decimal mismatches, missing USD prices, missing side gap, an LP
  event (deposit/withdrawal) in (boundary, T], an unexplained
  intervening balance change, or a same-second ordering ambiguity
  with no error bound.
- ``APPROXIMATE`` if the estimate is defensible but a known
  limitation remains: intervening activity not checked (the
  pre-investigation state — every Route C result that still carries
  the ``NOT proven exact`` limitation note), a same-second ordering
  ambiguity with a quantified error bound (the ACT case: ~$3 on the
  total), a side gap above 2%, a stale boundary (>300 s before T)
  without on-chain-last verification, a duplicate boundary-trade
  record, or valuation from a source other than the boundary trade.
- ``EXACT`` otherwise: vaults identified unambiguously, boundary
  verified as the on-chain-last vault-touching transaction at or
  before T, intervening activity checked with zero LP events and no
  unexplained changes, both sides reconcile (side gap <= 2%), and
  valuation from the boundary trade's own prices. A stale boundary
  does not downgrade an otherwise EXACT measurement: if the boundary
  is verified as the on-chain-last vault transaction, the vault
  balances at the boundary equal the balances at T regardless of
  the seconds between them. Since v2026-12-03.3 EXACT additionally
  requires the intervening walk to be proven complete AND deposit
  detection to be demonstrated for the pool's program (or the walk
  to have found no in-window vault transaction at all) — "no
  deposit found" by an unproven check is APPROXIMATE, never EXACT.

Rules v2026-12-03.2 (see ``docs/DECISIONS.md`` D-20) add two
representations the v2026-12-03.1 rules could not express, found by
the classification reconciliation (``research/signal_a/
classification_reconciliation.md``, 3 Dec 2026):

- A *partial* intervening-activity check — the walk was targeted or
  sampled rather than exhaustive (the I5 case: 103 of 16,695
  in-window signatures classified). ``intervening_check_partial``
  (bool) marks it: the measurement is APPROXIMATE, never EXACT,
  even when no LP event was found in the checked part. EXACT
  requires the intervening check to have been exhaustive; the
  classifier trusts the caller's attestation either way, but a
  caller can now record partiality instead of silently presenting
  a targeted check as exhaustive. The I5 corrected value is
  APPROXIMATE for this reason as well as its dust-scale side gap.
- A *record identity*: a classification is stamped onto one
  measurement record (one evidence version), not onto a pool.
  ``attach_classification`` stamps ``classification_record_id``
  (explicit ``measurement_record_id`` when the caller supplies
  one, else ``"<pool>:<boundary_tx_hash>"``), and
  :func:`classification_matches_record` reports whether the
  stamped classification still belongs to the record it sits on.
  A re-measurement has a different boundary transaction, hence a
  different record id, so a classification stamped on the recorded
  (pre-fix) measurement can never silently be inherited by the
  corrected re-measurement — the reconciliation's root cause was
  exactly that confusion (delivery report §6's sentence about the
  five RECORDED measurements vs its table of the CORRECTED ones).

Rules v2026-12-03.3 (see ``docs/DECISIONS.md`` D-21) close the
deposit-detection gap (``research/signal_a/lp_deposit_detection.md``;
detector in ``src/tailproof/liquidity/events.py``):

- A *deposit-detection gate*: ``deposit_detection_verified`` (bool)
  must be True for EXACT when the intervening check classified any
  in-window vault transaction. The attestation is program-level
  and demonstrated, not asserted: a real deposit transaction for
  the pool's program, saved raw, classified ``deposit`` by the
  discriminator-aware event classifier (``events.py``
  ``DEPOSIT_DETECTION_ATTESTATIONS``). Exception: when the
  exhaustive walk found NO in-window vault transaction at all
  (``intervening_events`` empty and ``intervening_lp_events`` 0),
  no classification was needed and the gate does not apply — a
  deposit cannot occur without touching a vault. Absent the
  attestation (and absent the exemption), the measurement is
  APPROXIMATE (``deposit_detection_unverified``). The gate exists
  because delta-SHAPE-only classification misses LP events in
  mixed transactions (VERIFIED: an A1 buy+deposit and a
  withdraw+sell, both net trade-shaped, both containing a real LP
  instruction).
- A *walk-completeness gate*: ``walk_complete`` (bool) must be True
  for EXACT. ``walk_complete is False``, ``walk_truncated``,
  ``walk_error`` or ``walk_missing_blocktime`` (rows without a
  blockTime cannot be placed in the window) make the measurement
  APPROXIMATE (``walk_incomplete``); an absent ``walk_complete``
  makes it APPROXIMATE (``walk_completeness_unverified``). Only
  contradictory walk evidence — complete claimed while truncated
  or errored — is UNAVAILABLE (``walk_evidence_contradictory``).
  Convention: negative flags (``intervening_check_partial``)
  default to pass when absent; positive attestations
  (``walk_complete``, ``deposit_detection_verified``) default to
  fail when absent.
- ``fee_claim`` / ``collect_fee`` / ``mixed`` / ``mixed_lp``
  intervening-event kinds count as LP events (UNAVAILABLE), like
  deposits and withdrawals: a fee claim withdraws fees from the
  vaults, and a ``mixed`` event contains an LP instruction by
  definition (``events.py``).

Aggregation guard: :func:`aggregate_measurements` computes totals
over EXACT measurements only by default. Non-EXACT measurements are
listed as excluded. Including them requires an explicit, loud opt-in
(``include_non_exact=True`` plus a non-empty ``non_exact_reason``);
they are then reported in a separately labelled section, never
blended into the headline total.

Input contract
-------------
:class:`classify_measurement` takes a plain ``dict`` as produced by
``RouteCResult.to_dict()`` (``route_c.py``) plus optional evidence
fields. It deliberately does NOT import ``route_c``: the classifier
operates on data, so it keeps working if the measurement code
changes shape. Fields read (all optional except where noted; a
missing critical field is itself a reason for UNAVAILABLE):

Core (from ``RouteCResult.to_dict()``): ``pool``, ``token_mint``,
``boundary_tx_hash``, ``boundary_seconds_before_t``, ``side_gap_pct``,
``data_quality``, ``sol_usd``, ``token_usd``,
``boundary_liquidity_usd``, ``sol_vault`` / ``token_vault`` (each
``address``, ``mint``, ``owner``, ``ui_amount``, ``decimals``),
``limitation``.

Optional evidence fields (absence means "unknown", which downgrades
as documented per rule — see the ``INTEGRATION POINT`` section):

- ``intervening_check_performed`` (bool): was the (boundary, T]
  vault walk / LP-event check actually run for this measurement?
- ``intervening_check_partial`` (bool, v2026-12-03.2): the
  intervening check was targeted or sampled rather than exhaustive
  (e.g. I5: 103 of 16,695 in-window signatures classified). A
  partial check is APPROXIMATE, never EXACT, even with zero LP
  events found in the checked part. Absent means "not stated as
  partial" — the classifier cannot audit exhaustiveness itself, so
  callers MUST set this whenever the walk was not exhaustive.
- ``measurement_record_id`` (str, v2026-12-03.2): caller-supplied
  stable identity for this measurement record (one evidence
  version), e.g. an evidence-file path plus boundary hash. When
  absent, the record id is derived as
  ``"<pool>:<boundary_tx_hash>"``. See :func:`record_id_for` and
  :func:`classification_matches_record`.
- ``intervening_lp_events`` (int): LP deposits/withdrawals found in
  (boundary, T].
- ``intervening_events`` (list of dicts with ``kind``): per-event
  kinds — ``trade``, ``failed``, ``zero_delta``, ``deposit``,
  ``withdrawal``, ``fee_claim`` (v2026-12-03.3: a fee claim is a
  vault-affecting event, counted as an LP event),
  ``mixed`` / ``mixed_lp`` (v2026-12-03.3: contains an LP
  instruction, counted as an LP event however the net deltas
  look), ``creation``, ``unknown`` / ``unexplained``.
- ``deposit_detection_verified`` (bool, v2026-12-03.3): deposit
  detection is demonstrated for the pool's program (see
  ``events.py`` ``DEPOSIT_DETECTION_ATTESTATIONS``). Required for
  EXACT when any in-window vault transaction was classified; the
  exemption (no in-window vault transaction at all) is documented
  in the v2026-12-03.3 rules above. ``deposit_detection_program``
  (str, e.g. ``"pumpswap"`` / ``"raydium_amm_v4"``) and
  ``deposit_detection_evidence`` (str, e.g. the evidence-file
  path) record which program the attestation covers and where the
  demonstrating transaction is saved; the classifier reads the
  boolean, the caller is responsible for the program match.
- ``walk_complete`` (bool, v2026-12-03.3): the intervening walk
  was proven complete (page exhaustion — a short final page, or
  an extra page returning zero rows). ``walk_truncated`` (bool),
  ``walk_error`` (str) and ``walk_missing_blocktime`` (bool or
  count) record the incomplete modes. Absent ``walk_complete``
  means "completeness not attested" and downgrades to APPROXIMATE.
- ``intervening_unexplained`` (int): intervening balance changes
  with no explanation.
- ``boundary_verified_onchain_last`` (bool | None): is the boundary
  trade the on-chain-last vault-touching transaction <= T (slot +
  transaction-index order)?
- ``same_second_ambiguity`` (bool) and ``ordering_error_bound_usd``
  (number/str): two trades share the boundary second and on-chain
  order disagrees with CoinGecko page order; the bound is the last
  trade's effect on the total.
- ``boundary_known_not_last`` (bool): the boundary is known NOT to
  be the last vault transaction <= T.
- ``vault_identification_method`` (str): how the vaults were found.
  Track (a)'s names (see ``route_c.py::identify_vaults``):
  ``"instruction_layout"`` — vaults bound BY ADDRESS through the
  pool's own swap instruction (multi-hop-safe); ``"owner_unique"``
  — the legacy owner+mint scan, accepted only when it yields exactly
  one vault per side. The aliases ``"address"`` /
  ``"owner_mint"`` are accepted with the same meanings.
- ``vault_evidence`` (dict, nested): the serialised
  ``VaultIdentification`` attached to the result by track (a)
  (``RouteCResult.vault_evidence``): ``method``,
  ``candidate_sol_vaults`` / ``candidate_token_vaults`` (lists of
  every owner+mint-matching vault address seen before resolution —
  length > 1 records that the transaction was ambiguous, e.g.
  multi-hop / multi-pool), ``checks`` (per-vault verification
  outcomes; a returned result never carries a failed check — a
  ``False`` entry in a dict presented to the classifier is
  contradictory evidence and classifies UNAVAILABLE),
  ``pool_instructions`` (program ids of the swap instructions that
  named this pool). The classifier reads this nested shape first
  and falls back to the flat ``vault_identification_method`` /
  ``vault_candidates_sol`` / ``vault_candidates_token`` fields.
- ``vault_candidates_sol`` / ``vault_candidates_token`` (int):
  how many balances matched each side.
- ``expected_sol_vault`` / ``expected_token_vault`` (str): the pool's
  known vault addresses, when available, for address comparison.
- ``vault_address_resolved`` (bool): False when a vault address
  could not be resolved (e.g. an account index pointing into an
  unresolvable address lookup table).
- ``multi_hop`` (bool), ``pools_in_transaction`` (int).
- ``transaction_version`` (int | None),
  ``address_lookup_tables_used`` (bool): informational; using lookup
  tables does not downgrade a measurement by itself.
- ``duplicate_boundary_trade`` (bool).
- ``valuation_source`` (str): ``"boundary_trade"`` (default when
  absent — Route C always prices from the boundary trade) or another
  source, which downgrades to APPROXIMATE; ``"missing"`` is
  UNAVAILABLE.
- ``prices_missing`` (bool).
- ``expected_decimals`` (dict ``{"sol": int, "token": int}``).
- ``measurement_error`` (str): a failure recorded instead of a
  measurement (e.g. ``"no trades in window"``).

INTEGRATION POINT (for the coordinator's synthesis)
--------------------------------------------------
Track (a) owns ``route_c.py`` and was still implementing its return
shape while this module was written. What this module relies on is
the contract track (a) committed in
``research/signal_a/multihop_diagnosis.md`` (commit ``f4a3d6a``) and
implemented in its uncommitted working tree at the time of writing
(3 Dec 2026, read directly from ``route_c.py`` — re-verify at
synthesis, as track (a) may still change field names):

- ``identify_vaults(tx, pool_address, token_mint)`` returns a
  ``VaultIdentification`` with ``method`` (``"instruction_layout"``
  | ``"owner_unique"``), ``candidate_sol_vaults`` /
  ``candidate_token_vaults``, ``checks``, and ``pool_instructions``.
- ``find_vaults`` keeps its ``(sol_vault, token_vault)`` return
  shape and delegates to ``identify_vaults``.
- ``measure_boundary_liquidity`` attaches the identification as
  ``RouteCResult.vault_evidence``; ``to_dict()`` serialises it as a
  nested dict (Decimals as strings).

The final wiring is NOT in this module and must not be guessed at
here:

1. ``measure_boundary_liquidity`` (track (a)) returns a
   ``RouteCResult``; ``to_dict()`` serialises it, including the
   nested ``vault_evidence`` this classifier reads.
2. The caller attaches the evidence fields listed above that the
   measurement run actually established (intervening-walk findings,
   on-chain-last verification, same-second findings). Fields that
   were not established are left ABSENT — the classifier treats
   absence as unknown and downgrades accordingly; never fill them
   with defaults that would fake an EXACT.
3. The caller passes the dict through :func:`attach_classification`
   and writes the result (classification + reasons + version) into
   the experiment output. Every measurement in experiment output
   must carry a classification; :func:`aggregate_measurements`
   refuses to blend unclassified or non-EXACT measurements into a
   headline total.
4. The call site for step 3 does not exist yet: it belongs in the
   experiment runner (``src/tailproof/experiments/``) when Route C
   measurements are first consumed by the Signal A experiment. That
   is a synthesis task, not part of this module.

If track (a) renames fields on ``VaultIdentification`` or
``RouteCResult``, update the reader in :func:`classify_measurement`
(the ``vault_evidence`` block) to match; no change to
``route_c.py`` is needed from this module, and this module must not
be changed to match an unfinished API — the dict contract above is
the interface.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)

# Version of the classification rules. Bump on any rule change and
# record the change in docs/DECISIONS.md.
# v2026-12-03.2 (D-20, classification reconciliation, 3 Dec 2026):
# + intervening_check_partial -> APPROXIMATE (targeted/sampled walk
#   can no longer present as exhaustive); + classification_record_id
#   stamping and classification_matches_record (a classification is
#   bound to one measurement record / evidence version).
# v2026-12-03.3 (D-21, LP deposit detection, track (b), 3 Dec 2026):
# + deposit-detection gate (deposit_detection_verified, with an
#   exemption when the exhaustive walk found no in-window vault
#   transactions at all) + walk-completeness gate (walk_complete /
#   walk_truncated / walk_error / walk_missing_blocktime) ->
#   APPROXIMATE; contradictory walk evidence (complete claimed
#   while truncated/errored) -> UNAVAILABLE; fee_claim / mixed /
#   mixed_lp event kinds count as intervening LP events. See
#   research/signal_a/lp_deposit_detection.md and
#   src/tailproof/liquidity/events.py.
CLASSIFICATION_VERSION = "2026-12-03.3"

WSOL_MINT = "So11111111111111111111111111111111111111112"
RAYDIUM_AMM_V4_AUTHORITY = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"

# Side-gap threshold for EXACT. Matches route_c.py: side_gap > 2%
# sets data_quality "large_side_gap". A gap at or below 2% is
# consistent with the boundary trade's own bid/ask spread
# (accuracy investigation §6: worst observed corrected gap 1.595%).
SIDE_GAP_EXACT_MAX_PCT = Decimal("2")

# Stale-boundary threshold for APPROXIMATE. Matches route_c.py:
# boundary_seconds_before_t > 300 sets data_quality "stale_boundary".
# Only applies when the boundary is NOT verified as the on-chain-last
# vault transaction (if it is verified, staleness is immaterial).
STALE_BOUNDARY_SECONDS = 300.0


class Classification(StrEnum):
    """Measurement outcome for one Route C liquidity measurement."""

    EXACT = "EXACT"
    APPROXIMATE = "APPROXIMATE"
    UNAVAILABLE = "UNAVAILABLE"


# -- reason codes (stable, machine-readable) -------------------------------
# UNAVAILABLE reasons: required evidence missing or contradictory.
# APPROXIMATE reasons: defensible estimate with a known limitation.
REASON_MISSING_BOUNDARY_TRADE = "missing_boundary_trade"
REASON_MISSING_TRANSACTION_DATA = "missing_transaction_data"
REASON_MISSING_VAULT_EVIDENCE = "missing_vault_evidence"
REASON_MEASUREMENT_FAILED = "measurement_failed"
REASON_VAULT_ADDRESS_UNRESOLVED = "vault_address_unresolved"
REASON_VAULT_ADDRESS_MISMATCH = "vault_address_mismatch"
REASON_AMBIGUOUS_VAULT_SELECTION = "ambiguous_vault_selection"
REASON_VAULT_CHECK_FAILED = "vault_verification_check_failed"
REASON_VAULT_MINT_MISMATCH = "vault_mint_mismatch"
REASON_VAULT_OWNERSHIP_MISMATCH = "vault_ownership_mismatch"
REASON_VAULT_DECIMALS_MISMATCH = "vault_decimals_mismatch"
REASON_PRICE_VALUATION_FAILED = "price_valuation_failed"
REASON_SIDE_GAP_UNAVAILABLE = "side_gap_unavailable"
REASON_INTERVENING_LP_EVENT = "intervening_lp_event"
REASON_UNEXPLAINED_INTERVENING_CHANGE = "unexplained_intervening_change"
REASON_SAME_SECOND_ORDERING_UNBOUNDED = "same_second_ordering_unbounded"
REASON_BOUNDARY_KNOWN_NOT_LAST_UNBOUNDED = "boundary_known_not_last_unbounded"
REASON_INTERVENING_ACTIVITY_UNCHECKED = "intervening_activity_unchecked"
REASON_INTERVENING_CHECK_PARTIAL = "intervening_check_partial"
REASON_DEPOSIT_DETECTION_UNVERIFIED = "deposit_detection_unverified"
REASON_WALK_COMPLETENESS_UNVERIFIED = "walk_completeness_unverified"
REASON_WALK_INCOMPLETE = "walk_incomplete"
REASON_WALK_EVIDENCE_CONTRADICTORY = "walk_evidence_contradictory"
REASON_LP_EVENT_RISK_UNBOUNDED = "lp_event_risk_unbounded"
REASON_SAME_SECOND_ORDERING_AMBIGUITY = "same_second_ordering_ambiguity"
REASON_BOUNDARY_KNOWN_NOT_LAST = "boundary_known_not_last"
REASON_LARGE_SIDE_GAP = "large_side_gap"
REASON_STALE_BOUNDARY = "stale_boundary"
REASON_DUPLICATE_BOUNDARY_TRADE = "duplicate_boundary_trade"
REASON_VALUATION_SOURCE_NOT_BOUNDARY_TRADE = "valuation_source_not_boundary_trade"

UNAVAILABLE_REASONS = frozenset(
    {
        REASON_MISSING_BOUNDARY_TRADE,
        REASON_MISSING_TRANSACTION_DATA,
        REASON_MISSING_VAULT_EVIDENCE,
        REASON_MEASUREMENT_FAILED,
        REASON_VAULT_ADDRESS_UNRESOLVED,
        REASON_VAULT_ADDRESS_MISMATCH,
        REASON_AMBIGUOUS_VAULT_SELECTION,
        REASON_VAULT_CHECK_FAILED,
        REASON_VAULT_MINT_MISMATCH,
        REASON_VAULT_OWNERSHIP_MISMATCH,
        REASON_VAULT_DECIMALS_MISMATCH,
        REASON_PRICE_VALUATION_FAILED,
        REASON_SIDE_GAP_UNAVAILABLE,
        REASON_INTERVENING_LP_EVENT,
        REASON_UNEXPLAINED_INTERVENING_CHANGE,
        REASON_SAME_SECOND_ORDERING_UNBOUNDED,
        REASON_BOUNDARY_KNOWN_NOT_LAST_UNBOUNDED,
        REASON_WALK_EVIDENCE_CONTRADICTORY,
    }
)


@dataclass(frozen=True)
class ClassificationResult:
    """Outcome of :func:`classify_measurement` for one measurement."""

    classification: Classification
    reasons: list[str] = field(default_factory=list)
    detail: str = ""
    # Valuation uncertainty of the USD total: roughly half the side
    # gap (accuracy investigation §6). Present whenever the side gap
    # and total are available, for every outcome.
    valuation_uncertainty_usd: Decimal | None = None
    # Bound on the total from same-second ordering ambiguity, when
    # one was supplied (the ACT case: ~$3 on the total).
    ordering_error_bound_usd: Decimal | None = None

    def to_dict(self) -> dict:
        """JSON-serialisable form (Decimals as strings)."""
        return {
            "classification": self.classification.value,
            "reasons": list(self.reasons),
            "detail": self.detail,
            "classification_version": CLASSIFICATION_VERSION,
            "valuation_uncertainty_usd": (
                str(self.valuation_uncertainty_usd)
                if self.valuation_uncertainty_usd is not None
                else None
            ),
            "ordering_error_bound_usd": (
                str(self.ordering_error_bound_usd)
                if self.ordering_error_bound_usd is not None
                else None
            ),
        }


def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation:
            return None
    return None


def _vault(result: dict, side: str) -> dict | None:
    vault = result.get(f"{side}_vault")
    return vault if isinstance(vault, dict) else None


def classify_measurement(result: dict) -> ClassificationResult:
    """Classify one Route C measurement dict.

    Takes a dict as produced by ``RouteCResult.to_dict()`` plus the
    optional evidence fields documented in the module docstring.
    Never raises on malformed input: a dict that cannot be evaluated
    is UNAVAILABLE, with reasons naming what is missing. Never
    returns EXACT on incomplete evidence — absence of an evidence
    field is treated as unknown, not as a pass.
    """
    if not isinstance(result, dict):
        return ClassificationResult(
            classification=Classification.UNAVAILABLE,
            reasons=[REASON_MISSING_TRANSACTION_DATA],
            detail="measurement is not a dict; no evidence to evaluate.",
        )

    unavailable: list[str] = []
    approximate: list[str] = []

    def _add(code: str) -> None:
        if code in UNAVAILABLE_REASONS:
            if code not in unavailable:
                unavailable.append(code)
        elif code not in approximate:
            approximate.append(code)

    # -- 0. A recorded failure is not a measurement ----------------------
    error = result.get("measurement_error")
    if error:
        return ClassificationResult(
            classification=Classification.UNAVAILABLE,
            reasons=[REASON_MEASUREMENT_FAILED],
            detail=f"measurement failed instead of producing a value: {error}",
        )

    # -- 1. Boundary trade / transaction evidence -------------------------
    tx_hash = result.get("boundary_tx_hash") or result.get("signature")
    if not tx_hash:
        _add(REASON_MISSING_BOUNDARY_TRADE)
    if result.get("raw_transaction") is None and result.get("transaction_present") is False:
        _add(REASON_MISSING_TRANSACTION_DATA)
    # A null transaction (RPC returned no result) is missing data,
    # never zero. Callers record it as transaction_present=False or
    # measurement_error; a present-but-empty raw_transaction also
    # counts when no vault evidence can be read from it.
    raw_tx = result.get("raw_transaction")
    if raw_tx is not None and raw_tx == {}:
        _add(REASON_MISSING_TRANSACTION_DATA)

    # -- 2. Vault evidence -------------------------------------------------
    pool = result.get("pool") or ""
    token_mint = result.get("token_mint") or ""
    sol_vault = _vault(result, "sol")
    token_vault = _vault(result, "token")
    if sol_vault is None or token_vault is None:
        _add(REASON_MISSING_VAULT_EVIDENCE)
    else:
        # Addresses must resolve (a vault whose address could not be
        # determined — e.g. an account index into an unresolvable
        # address lookup table — cannot be checked against the pool).
        if result.get("vault_address_resolved") is False:
            _add(REASON_VAULT_ADDRESS_UNRESOLVED)
        for side_vault in (sol_vault, token_vault):
            if not side_vault.get("address"):
                _add(REASON_VAULT_ADDRESS_UNRESOLVED)
        # Address comparison against the pool's known vaults, when
        # the caller supplies them (the only check that can catch a
        # wrong-vault selection on a multi-pool transaction).
        expected_sol = result.get("expected_sol_vault")
        expected_tok = result.get("expected_token_vault")
        if expected_sol and sol_vault.get("address") != expected_sol:
            _add(REASON_VAULT_ADDRESS_MISMATCH)
        if expected_tok and token_vault.get("address") != expected_tok:
            _add(REASON_VAULT_ADDRESS_MISMATCH)
        # Mint checks: the SOL vault must hold WSOL, the token vault
        # must hold this pool's token mint.
        if sol_vault.get("mint") not in (None, "", WSOL_MINT):
            _add(REASON_VAULT_MINT_MISMATCH)
        if token_mint and token_vault.get("mint") not in (None, "", token_mint):
            _add(REASON_VAULT_MINT_MISMATCH)
        if not sol_vault.get("mint") or not token_vault.get("mint"):
            _add(REASON_MISSING_VAULT_EVIDENCE)
        # Ownership: a vault must be owned by the pool account itself
        # (PumpSwap) or the Raydium AMM V4 authority. Any other owner
        # is a different account's balance, not this pool's vault.
        allowed_owners = {pool, RAYDIUM_AMM_V4_AUTHORITY} if pool else {
            RAYDIUM_AMM_V4_AUTHORITY
        }
        for side_vault in (sol_vault, token_vault):
            owner = side_vault.get("owner")
            if owner and owner not in allowed_owners:
                _add(REASON_VAULT_OWNERSHIP_MISMATCH)
        # Amounts must be present (a vault with no readable balance
        # cannot be valued). Decimals must match the token's known
        # decimals when the caller supplies them.
        for side_vault in (sol_vault, token_vault):
            if side_vault.get("ui_amount") is None:
                _add(REASON_MISSING_VAULT_EVIDENCE)
        expected_decimals = result.get("expected_decimals")
        if isinstance(expected_decimals, dict):
            if (
                "sol" in expected_decimals
                and sol_vault.get("decimals") is not None
                and sol_vault.get("decimals") != expected_decimals["sol"]
            ):
                _add(REASON_VAULT_DECIMALS_MISMATCH)
            if (
                "token" in expected_decimals
                and token_vault.get("decimals") is not None
                and token_vault.get("decimals") != expected_decimals["token"]
            ):
                _add(REASON_VAULT_DECIMALS_MISMATCH)

    # Vault-selection ambiguity. Two shapes exist and they mean
    # different things:
    # - Flat ``vault_candidates_sol`` / ``vault_candidates_token``
    #   (int): the post-resolution match count — must be exactly one
    #   per side, whatever the method.
    # - Nested ``vault_evidence.candidate_*_vaults`` (lists, track
    #   (a)'s VaultIdentification): every owner+mint-matching vault
    #   address seen BEFORE resolution. Length > 1 records that the
    #   transaction was ambiguous (e.g. multi-hop / multi-pool) and
    #   had to be resolved by instruction; it is only a failure when
    #   the method did NOT resolve by address (owner-only method, or
    #   no method recorded).
    # Owner+mint matching cannot disambiguate a multi-hop transaction
    # (VERIFIED: the ACT multi-hop tx carries two
    # Raydium-authority-owned WSOL balances), so a multi-hop
    # measurement resolved by owner+mint only is UNAVAILABLE;
    # resolved by address (track (a)'s "instruction_layout" method,
    # or the "address" alias) it is eligible.
    candidates_sol = result.get("vault_candidates_sol")
    candidates_tok = result.get("vault_candidates_token")
    method = result.get("vault_identification_method")
    nested_sol_count: int | None = None
    nested_tok_count: int | None = None
    evidence = result.get("vault_evidence")
    if isinstance(evidence, dict):
        if method is None:
            method = evidence.get("method")
        sol_cands = evidence.get("candidate_sol_vaults")
        if isinstance(sol_cands, list):
            nested_sol_count = len(sol_cands)
        tok_cands = evidence.get("candidate_token_vaults")
        if isinstance(tok_cands, list):
            nested_tok_count = len(tok_cands)
        checks = evidence.get("checks")
        if isinstance(checks, dict):
            # A returned VaultIdentification never carries a failed
            # check (track (a)); a False entry in a dict presented
            # here is contradictory evidence.
            for check_name, check_ok in checks.items():
                if check_ok is False:
                    _add(REASON_VAULT_CHECK_FAILED)
                    break
    address_bound = method in ("instruction_layout", "address")
    if candidates_sol is not None and candidates_sol != 1:
        _add(REASON_AMBIGUOUS_VAULT_SELECTION)
    if candidates_tok is not None and candidates_tok != 1:
        _add(REASON_AMBIGUOUS_VAULT_SELECTION)
    if not address_bound:
        if nested_sol_count is not None and nested_sol_count != 1:
            _add(REASON_AMBIGUOUS_VAULT_SELECTION)
        if nested_tok_count is not None and nested_tok_count != 1:
            _add(REASON_AMBIGUOUS_VAULT_SELECTION)
    if result.get("multi_hop") and method in ("owner_mint", "owner_unique"):
        _add(REASON_AMBIGUOUS_VAULT_SELECTION)

    # -- 3. Valuation -------------------------------------------------------
    sol_usd = _as_decimal(result.get("sol_usd"))
    token_usd = _as_decimal(result.get("token_usd"))
    total = _as_decimal(result.get("boundary_liquidity_usd"))
    if result.get("prices_missing") or sol_usd is None or token_usd is None:
        _add(REASON_PRICE_VALUATION_FAILED)
    valuation_source = result.get("valuation_source", "boundary_trade")
    if valuation_source == "missing":
        _add(REASON_PRICE_VALUATION_FAILED)
    elif valuation_source not in (None, "boundary_trade"):
        _add(REASON_VALUATION_SOURCE_NOT_BOUNDARY_TRADE)

    side_gap = _as_decimal(result.get("side_gap_pct"))
    valuation_uncertainty: Decimal | None = None
    if side_gap is None:
        # Without a side gap the two sides cannot be reconciled.
        if sol_usd is not None and token_usd is not None:
            _add(REASON_SIDE_GAP_UNAVAILABLE)
    else:
        if total is not None:
            # Roughly half the side gap (accuracy investigation §6).
            valuation_uncertainty = abs(total) * side_gap / Decimal("200")
        if side_gap > SIDE_GAP_EXACT_MAX_PCT:
            _add(REASON_LARGE_SIDE_GAP)
        elif result.get("data_quality") == "large_side_gap":
            _add(REASON_LARGE_SIDE_GAP)

    # -- 4. Intervening activity between boundary trade and T -------------
    intervening_checked = result.get("intervening_check_performed") is True
    onchain_last = result.get("boundary_verified_onchain_last")
    if intervening_checked:
        lp_events = result.get("intervening_lp_events")
        if isinstance(lp_events, int) and lp_events > 0:
            _add(REASON_INTERVENING_LP_EVENT)
        unexplained = result.get("intervening_unexplained")
        if isinstance(unexplained, int) and unexplained > 0:
            _add(REASON_UNEXPLAINED_INTERVENING_CHANGE)
        events = result.get("intervening_events") or []
        for event in events:
            if not isinstance(event, dict):
                continue
            kind = str(event.get("kind", "")).lower()
            if kind in (
                "deposit",
                "withdrawal",
                "add_liquidity",
                "remove_liquidity",
                "lp",
                # v2026-12-03.3 (D-21): a fee claim withdraws fees
                # from the vaults, so it is a vault-affecting event
                # like a withdrawal; a "mixed" event (see
                # events.py) contains an LP instruction by
                # definition, however its net deltas look.
                "fee_claim",
                "collect_fee",
                "mixed",
                "mixed_lp",
            ):
                _add(REASON_INTERVENING_LP_EVENT)
            elif kind in ("unknown", "unexplained"):
                _add(REASON_UNEXPLAINED_INTERVENING_CHANGE)
            # "trade", "failed", "zero_delta" and "creation" are
            # explained and do not change the verdict.
        # v2026-12-03.2 (D-20): a targeted or sampled walk is not an
        # exhaustive check. No LP event found in the checked part
        # does not establish that none occurred in the unchecked
        # remainder, so the measurement is APPROXIMATE even when
        # everything else is clean. Callers MUST set this flag
        # whenever the walk was not exhaustive (the I5 case: 103 of
        # 16,695 in-window signatures classified).
        if result.get("intervening_check_partial") is True:
            _add(REASON_INTERVENING_CHECK_PARTIAL)
        # v2026-12-03.3 (D-21): walk completeness + deposit
        # detection. "No deposit found" is evidence of absence only
        # when (a) the walk that looked is proven complete and (b)
        # the event classification used to look can in fact detect
        # a deposit for this pool's program. Both are POSITIVE
        # attestations: absence downgrades (contrast
        # intervening_check_partial above, a NEGATIVE flag whose
        # absence means "not stated as partial"). A walk honestly
        # recorded as incomplete is APPROXIMATE — the boundary
        # balance remains a defensible estimate; only
        # contradictory walk evidence is UNAVAILABLE.
        walk_complete = result.get("walk_complete")
        walk_truncated = result.get("walk_truncated") is True
        walk_error = result.get("walk_error")
        walk_missing_blocktime = result.get("walk_missing_blocktime")
        walk_missing_blocktime = (
            walk_missing_blocktime is True
            or (isinstance(walk_missing_blocktime, int)
                and walk_missing_blocktime > 0)
        )
        if walk_complete is True and (walk_truncated or walk_error):
            # Complete claimed while the walk itself reports
            # truncation or an aborting error: contradictory
            # evidence about the very check EXACT would rest on.
            _add(REASON_WALK_EVIDENCE_CONTRADICTORY)
        elif walk_complete is False or walk_truncated or walk_error \
                or walk_missing_blocktime:
            _add(REASON_WALK_INCOMPLETE)
        elif walk_complete is not True:
            _add(REASON_WALK_COMPLETENESS_UNVERIFIED)
        # Deposit-detection gate. EXACT requires demonstrated
        # deposit detection for the pool's program
        # (deposit_detection_verified — see events.py
        # DEPOSIT_DETECTION_ATTESTATIONS: a real deposit
        # transaction classified by the discriminator-aware event
        # classifier), EXCEPT when the exhaustive walk found no
        # in-window vault transaction at all: then no event
        # classification was needed, because there was nothing to
        # classify — a deposit cannot have occurred without
        # touching a vault. A shape-only "zero LP events" claim
        # over real in-window transactions does NOT satisfy the
        # gate: shape-only classification misses LP events in
        # mixed transactions (VERIFIED: A1 buy+deposit and
        # withdraw+sell — see events.py / lp_deposit_detection.md).
        deposit_verified = result.get("deposit_detection_verified") is True
        no_in_window_txs = (
            isinstance(events, list)
            and len(events) == 0
            and lp_events == 0
        )
        if not deposit_verified and not no_in_window_txs:
            _add(REASON_DEPOSIT_DETECTION_UNVERIFIED)
    else:
        # Not checked: the boundary balance is a defensible estimate
        # of L(T) (the pool's liquidity seconds before T), but an LP
        # event in the unchecked window would move it by an unbounded
        # amount. APPROXIMATE, never EXACT. This is the state every
        # Route C result was in before the accuracy investigation.
        _add(REASON_INTERVENING_ACTIVITY_UNCHECKED)
        _add(REASON_LP_EVENT_RISK_UNBOUNDED)

    # -- 5. Boundary ordering ----------------------------------------------
    ordering_bound = _as_decimal(result.get("ordering_error_bound_usd"))
    same_second = result.get("same_second_ambiguity") is True
    known_not_last = result.get("boundary_known_not_last") is True
    if onchain_last is True:
        # Verified as the on-chain-last vault transaction <= T: the
        # vault balances at the boundary equal the balances at T.
        # Staleness and duplicate CoinGecko records are immaterial.
        pass
    elif same_second or known_not_last:
        if ordering_bound is not None:
            _add(
                REASON_SAME_SECOND_ORDERING_AMBIGUITY
                if same_second
                else REASON_BOUNDARY_KNOWN_NOT_LAST
            )
        else:
            _add(
                REASON_SAME_SECOND_ORDERING_UNBOUNDED
                if same_second
                else REASON_BOUNDARY_KNOWN_NOT_LAST_UNBOUNDED
            )
    # Staleness only matters when on-chain-last is not verified.
    seconds_before = result.get("boundary_seconds_before_t")
    if onchain_last is not True:
        try:
            seconds_before_f = (
                float(seconds_before) if seconds_before is not None else None
            )
        except (TypeError, ValueError):
            seconds_before_f = None
        if seconds_before_f is not None and seconds_before_f > STALE_BOUNDARY_SECONDS:
            _add(REASON_STALE_BOUNDARY)
        elif result.get("data_quality") == "stale_boundary":
            _add(REASON_STALE_BOUNDARY)

    # Duplicate boundary-trade records make the selection suspect
    # unless on-chain order resolves which record is the boundary.
    if result.get("duplicate_boundary_trade") and onchain_last is not True:
        _add(REASON_DUPLICATE_BOUNDARY_TRADE)

    # -- Verdict ------------------------------------------------------------
    if unavailable:
        classification = Classification.UNAVAILABLE
        reasons = unavailable
    elif approximate:
        classification = Classification.APPROXIMATE
        reasons = approximate
    else:
        classification = Classification.EXACT
        reasons = []

    if classification is Classification.EXACT:
        detail = (
            "EXACT: vaults identified unambiguously; boundary verified "
            "as the on-chain-last vault transaction at or before T; "
            "intervening activity checked with zero LP events and no "
            "unexplained changes, the walk proven complete, and "
            "deposit detection demonstrated for the pool's program "
            "(or no in-window vault transaction at all); both sides "
            "reconcile; valuation from the boundary trade's own prices."
        )
    elif classification is Classification.APPROXIMATE:
        detail = (
            "APPROXIMATE: defensible estimate with known limitation(s): "
            + ", ".join(reasons)
            + ". Must not be used as exact L(T)."
        )
    else:
        detail = (
            "UNAVAILABLE: required evidence missing or contradictory: "
            + ", ".join(reasons)
            + ". Liquidity at T cannot safely be established from "
            "this measurement."
        )

    return ClassificationResult(
        classification=classification,
        reasons=reasons,
        detail=detail,
        valuation_uncertainty_usd=valuation_uncertainty,
        ordering_error_bound_usd=ordering_bound,
    )


def record_id_for(result: dict) -> str | None:
    """Stable identity for one measurement record (one evidence version).

    The explicit ``measurement_record_id`` wins when the caller
    supplies one (e.g. an evidence-file path plus boundary hash).
    Otherwise the id is derived as ``"<pool>:<boundary_tx_hash>"``:
    a re-measurement selects a different boundary transaction, so
    it is a different record by construction. Returns None when
    neither form can be derived — such a dict carries no bindable
    identity and a stamped classification on it cannot be verified
    as belonging to it (see :func:`classification_matches_record`).
    """
    if not isinstance(result, dict):
        return None
    explicit = result.get("measurement_record_id")
    if isinstance(explicit, str) and explicit.strip():
        return explicit
    pool = result.get("pool") or ""
    tx_hash = result.get("boundary_tx_hash") or result.get("signature") or ""
    if pool and tx_hash:
        return f"{pool}:{tx_hash}"
    return None


def classification_matches_record(result: dict) -> bool:
    """Does the classification stamped on ``result`` belong to this record?

    True only when ``result`` carries a ``classification`` stamped by
    :func:`attach_classification` whose ``classification_record_id``
    equals the record id derived from the record's CURRENT fields
    (:func:`record_id_for`). Editing the record after stamping —
    notably replacing the boundary transaction with a corrected
    re-measurement — breaks the match, so a classification stamped
    on the recorded (pre-fix) measurement can never silently be
    read as the corrected measurement's classification. A dict with
    no stamped classification, no stamped record id, or no
    derivable record id does not match.
    """
    if not isinstance(result, dict):
        return False
    if not result.get("classification"):
        return False
    stamped = result.get("classification_record_id")
    if not isinstance(stamped, str) or not stamped:
        return False
    current = record_id_for(result)
    return current is not None and stamped == current


def attach_classification(result: dict) -> dict:
    """Return a copy of ``result`` carrying its classification.

    The copy gains ``classification``, ``classification_reasons``,
    ``classification_detail``, ``classification_version`` and (when
    computable) ``valuation_uncertainty_usd`` /
    ``ordering_error_bound_usd``. The input dict is not mutated.
    Every measurement in experiment output must pass through this
    function before it is written.

    The copy also gains ``classification_record_id`` — the record
    id (:func:`record_id_for`) this classification was computed
    for. Use :func:`classification_matches_record` to check it
    before trusting a stamped classification on a record that may
    have been re-measured since stamping.
    """
    classified = classify_measurement(result)
    out = dict(result)
    out["classification"] = classified.classification.value
    out["classification_reasons"] = list(classified.reasons)
    out["classification_detail"] = classified.detail
    out["classification_version"] = CLASSIFICATION_VERSION
    record_id = record_id_for(result)
    if record_id is not None:
        out["classification_record_id"] = record_id
    if classified.valuation_uncertainty_usd is not None:
        out["valuation_uncertainty_usd"] = str(
            classified.valuation_uncertainty_usd
        )
    if classified.ordering_error_bound_usd is not None:
        out["ordering_error_bound_usd"] = str(
            classified.ordering_error_bound_usd
        )
    return out


def require_exact(result: dict) -> dict:
    """Return ``result`` if it classifies EXACT, else raise.

    Use at the point a measurement is consumed as exact L(T) (e.g.
    computing R for Signal A). The error names the reasons, so a
    caller can never silently consume a non-EXACT measurement.
    """
    classified = classify_measurement(result)
    if classified.classification is not Classification.EXACT:
        raise ValueError(
            f"measurement for pool {result.get('pool', '?')} is "
            f"{classified.classification.value}, not EXACT: "
            + ", ".join(classified.reasons)
        )
    return result


def aggregate_measurements(
    measurements: list[dict],
    *,
    include_non_exact: bool = False,
    non_exact_reason: str = "",
) -> dict:
    """Aggregate Route C measurements with the non-EXACT guard.

    By default (``include_non_exact=False``) only EXACT measurements
    contribute to the headline total; APPROXIMATE and UNAVAILABLE
    measurements are listed under ``excluded_non_exact`` and
    contribute nothing. This is the safe default: an experiment
    aggregation must refuse — or explicitly exclude — non-EXACT
    measurements unless a caller explicitly opts in.

    Opting in is loud, not a default: it requires
    ``include_non_exact=True`` AND a non-empty ``non_exact_reason``
    stating why non-EXACT data is being included. The included
    non-EXACT measurements are then reported in a separately
    labelled section (``included_non_exact``) with their own total
    (``total_including_non_exact_usd``); the headline total
    (``exact_total_usd``) still covers EXACT measurements only, and
    the returned dict carries ``non_exact_included: True`` plus a
    warning. A warning is also logged.

    Measurements without a ``classification`` field are classified
    here and flagged under ``classified_on_the_fly`` — they are
    never assumed EXACT.
    """
    if include_non_exact and not non_exact_reason.strip():
        raise ValueError(
            "include_non_exact=True requires a non-empty "
            "non_exact_reason stating why non-EXACT measurements are "
            "being included; refusing to blend them silently."
        )

    exact: list[dict] = []
    approximate: list[dict] = []
    unavailable: list[dict] = []
    classified_on_the_fly: list[str] = []

    for measurement in measurements:
        if not isinstance(measurement, dict):
            unavailable.append(
                {
                    "classification": Classification.UNAVAILABLE.value,
                    "classification_reasons": [REASON_MISSING_TRANSACTION_DATA],
                    "classification_detail": "measurement is not a dict.",
                }
            )
            continue
        if "classification" not in measurement:
            measurement = attach_classification(measurement)
            classified_on_the_fly.append(str(measurement.get("pool", "?")))
        label = measurement.get("classification")
        if label == Classification.EXACT.value:
            exact.append(measurement)
        elif label == Classification.APPROXIMATE.value:
            approximate.append(measurement)
        else:
            unavailable.append(measurement)

    def _total(items: list[dict]) -> Decimal:
        total = Decimal("0")
        for item in items:
            value = _as_decimal(item.get("boundary_liquidity_usd"))
            if value is not None:
                total += value
        return total

    exact_total = _total(exact)
    warnings: list[str] = []
    if classified_on_the_fly:
        warnings.append(
            "measurements without a classification were classified "
            f"on the fly: {classified_on_the_fly}; experiment output "
            "must carry a classification on every measurement."
        )
    excluded = approximate + unavailable
    result: dict[str, Any] = {
        "classification_version": CLASSIFICATION_VERSION,
        "count_exact": len(exact),
        "count_approximate": len(approximate),
        "count_unavailable": len(unavailable),
        "exact": exact,
        "approximate": approximate,
        "unavailable": unavailable,
        "exact_total_usd": str(exact_total),
        "non_exact_included": False,
        "warnings": warnings,
    }
    if include_non_exact:
        non_exact_total = _total(excluded)
        warning = (
            "NON-EXACT MEASUREMENTS INCLUDED in this aggregation: "
            f"{len(excluded)} of {len(measurements)} "
            f"(approximate={len(approximate)}, "
            f"unavailable={len(unavailable)}). Reason given: "
            f"{non_exact_reason}. Headline total still covers EXACT "
            "only; see total_including_non_exact_usd for the blended "
            "figure, which must never be presented as exact L(T)."
        )
        logger.warning(warning)
        warnings.append(warning)
        result["non_exact_included"] = True
        result["non_exact_reason"] = non_exact_reason
        result["included_non_exact"] = excluded
        result["excluded_non_exact"] = []
        result["total_including_non_exact_usd"] = str(exact_total + non_exact_total)
    else:
        result["excluded_non_exact"] = excluded
        result["included_non_exact"] = []
    return result
