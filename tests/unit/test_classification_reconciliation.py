"""Unit tests for the classification reconciliation (D-20) — SYNTHETIC
fixtures plus record-identity rules.

These pin the reconciliation in
``research/signal_a/classification_reconciliation.md`` (3 Dec 2026):
the delivery report's §6 table (8 EXACT / 3 APPROXIMATE / 4
UNAVAILABLE) was a manual synthesis, not classifier output, and one
of its EXACT labels is wrong under the D-15 rules as written: A1
CLAUDIA's side gap is 2.539%, above the 2% EXACT limit, so A1 is
APPROXIMATE. The D-20 corrected tally was 7 EXACT / 4 APPROXIMATE / 4
UNAVAILABLE (under rules v2026-12-03.3 the same 15 real pools are
0 / 11 / 4 — see the note at the end of this docstring). The historical-evidence version of the corrected table
lives in ``tests/integration/
test_classification_reconciliation_evidence.py``; these unit tests
pin the rules that produce it:

(i) a pre-fix recorded measurement without on-chain-last proof
    classifies APPROXIMATE (intervening activity unchecked);
(ii) the same pool's evidence-backed re-measurement classifies per
    the corrected table — including A1 as APPROXIMATE on its side
    gap, not EXACT;
(iii) a classification is tied to a specific evidence version /
    record id, so re-running on a different record cannot silently
    inherit it;
(iv) a targeted/sampled intervening check (I5: 103 of 16,695
    in-window signatures classified) classifies APPROXIMATE, never
    EXACT, even with zero LP events found in the checked part.

Note on tallies: the D-20 corrected tally was 7 EXACT / 4
APPROXIMATE / 4 UNAVAILABLE. Under rules v2026-12-03.3 (D-21) the
same 15 real pools classify 0 EXACT / 11 APPROXIMATE / 4
UNAVAILABLE — the values are unchanged, only the labels move,
because no real pool carries the walk-completeness or
deposit-detection attestations the new gates require. The
historical-evidence version of that tally lives in
``tests/integration/test_classification_reconciliation_evidence.py``.
The synthetic fixtures in this file DO carry both attestations, so
the rule-level behaviour pinned here is unchanged.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tailproof.liquidity.classifications import (
    CLASSIFICATION_VERSION,
    Classification,
    attach_classification,
    classification_matches_record,
    classify_measurement,
    record_id_for,
)
from tailproof.liquidity.route_c import RAYDIUM_AMM_V4_AUTHORITY, WSOL_MINT

TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL_PUMP = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


def _vault(address, mint, owner, ui_amount="637.50603826", decimals=9):
    return {
        "address": address,
        "mint": mint,
        "owner": owner,
        "raw_amount": "637506038260",
        "ui_amount": ui_amount,
        "decimals": decimals,
    }


def _measurement(**overrides):
    """A fully EXACT-eligible synthetic measurement (PumpSwap JOB-like).

    Since rules v2026-12-03.3 EXACT additionally requires
    ``walk_complete`` and ``deposit_detection_verified`` (both
    attested here); this fixture is synthetic, so supplying them is
    legitimate — it represents no real pool.
    """
    base = {
        "pool": POOL_PUMP,
        "token_mint": TOKEN,
        "horizon_iso": "2026-10-28T19:13:28Z",
        "boundary_tx_hash": "sigboundary",
        "boundary_block_timestamp": "2026-10-28T19:13:28Z",
        "boundary_seconds_before_t": 0,
        "signature": "sigboundary",
        "slot": 462590060,
        "block_time": 1793214724,
        "sol_vault": _vault(SOL_VAULT, WSOL_MINT, POOL_PUMP),
        "token_vault": _vault(
            TOK_VAULT, TOKEN, POOL_PUMP,
            ui_amount="28445069.730258", decimals=6,
        ),
        "sol_usd": "65043.00",
        "token_usd": "66290.00",
        "boundary_liquidity_usd": "131333.00",
        "side_gap_pct": "0.95",
        "data_quality": "ok",
        "intervening_check_performed": True,
        "intervening_lp_events": 0,
        "intervening_events": [
            {"kind": "trade"},
            {"kind": "trade"},
            {"kind": "failed"},
            {"kind": "zero_delta"},
        ],
        # v2026-12-03.3 gates: the intervening walk is proven
        # complete and deposit detection is demonstrated for the
        # pool's program — both required for EXACT.
        "walk_complete": True,
        "deposit_detection_verified": True,
        "boundary_verified_onchain_last": True,
        "vault_identification_method": "owner_mint",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "valuation_source": "boundary_trade",
        "expected_decimals": {"sol": 9, "token": 6},
    }
    base.update(overrides)
    return base


# -- (i) Recorded (pre-fix) measurement: APPROXIMATE, never EXACT --------

def test_reconciliation_recorded_measurement_without_onchain_last_proof_is_approximate():
    """A recorded measurement as saved on 2 Dec 2026: no intervening
    check, no on-chain-last proof, 'NOT proven exact' limitation.
    It must classify APPROXIMATE even with a small side gap (0.95%)
    and data_quality 'ok' — the gap alone never makes a measurement
    exact. This is the delivery §6 sentence's referent: the five
    RECORDED measurements are all APPROXIMATE under D-15."""
    recorded = _measurement(
        intervening_check_performed=None,
        intervening_lp_events=None,
        intervening_events=None,
        boundary_verified_onchain_last=None,
        limitation=(
            "Boundary-trade balance: liquidity seconds before T, NOT "
            "proven exact L(T). An intervening deposit/withdrawal "
            "between the boundary trade and T would change it; that "
            "check has not been done."
        ),
    )
    # The None evidence fields must read as "absent" to the classifier.
    for key in ("intervening_check_performed", "intervening_lp_events",
                "intervening_events", "boundary_verified_onchain_last"):
        recorded.pop(key)
    result = classify_measurement(recorded)
    assert result.classification is Classification.APPROXIMATE
    assert "intervening_activity_unchecked" in result.reasons
    assert "lp_event_risk_unbounded" in result.reasons


def test_reconciliation_recorded_measurement_stays_approximate_when_rerun():
    """attach_classification on a recorded-shape measurement stamps
    APPROXIMATE under the current rules version, with the record id
    of the recorded boundary — it does not become EXACT by
    re-stamping."""
    recorded = _measurement()
    for key in ("intervening_check_performed", "intervening_lp_events",
                "intervening_events", "boundary_verified_onchain_last"):
        recorded.pop(key)
    out = attach_classification(recorded)
    assert out["classification"] == "APPROXIMATE"
    assert out["classification_version"] == CLASSIFICATION_VERSION
    assert out["classification_record_id"] == f"{POOL_PUMP}:sigboundary"


# -- (ii) Re-measurement per the corrected table ----------------------------

def test_reconciliation_remeasured_exact_pool_is_exact():
    """The same pool's evidence-backed re-measurement — intervening
    walk run, zero LP events, boundary verified on-chain-last,
    sides reconcile — classifies EXACT. (JOB/ABR/GROKTIMUS/Pnut and
    A2/A3/M4 in the corrected table.)"""
    result = classify_measurement(_measurement())
    assert result.classification is Classification.EXACT
    assert result.reasons == []


def test_reconciliation_a1_side_gap_over_2_pct_is_approximate_not_exact():
    """A1 CLAUDIA correction (D-20): the evidence-backed
    re-measurement has side gap 2.539% — above the 2% EXACT limit
    in D-15 and in the classifier (which also fires on
    data_quality 'large_side_gap'). The delivery §6 table's EXACT
    for A1 is wrong under the rules as written; the corrected
    classification is APPROXIMATE (large_side_gap). Valuation
    uncertainty is roughly half the gap (~1.27% of the total)."""
    a1 = _measurement(
        side_gap_pct="2.539190944536353325934677182",
        data_quality="large_side_gap",
        sol_usd="32096.30485688577057770825978",
        token_usd="33768.74421862557989186887637",
        boundary_liquidity_usd="65865.04907551135046957713615",
    )
    result = classify_measurement(a1)
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == ["large_side_gap"]
    assert result.valuation_uncertainty_usd == pytest.approx(
        Decimal("65865.04907551135046957713615") * Decimal("2.539190944536353325934677182")
        / Decimal("200"),
        rel=Decimal("0.001"),
    )


def test_reconciliation_side_gap_exactly_2_pct_still_exact():
    """Boundary of the A1 correction: a gap of exactly 2% is still
    EXACT — only a gap strictly above 2% downgrades. A1 at 2.539%
    is over the line, not on it."""
    result = classify_measurement(_measurement(side_gap_pct="2"))
    assert result.classification is Classification.EXACT


# -- (iv) Partial intervening check: APPROXIMATE, never EXACT --------------

def test_reconciliation_partial_intervening_check_is_approximate():
    """I5 rule (D-20, rules v2026-12-03.2): a targeted/sampled walk
    — 103 of 16,695 in-window signatures classified — is
    APPROXIMATE even when the checked part found zero LP events and
    the boundary is verified on-chain-last with a small side gap.
    The unchecked remainder could hide an LP event; the classifier
    must not present the targeted check as exhaustive."""
    partial = _measurement(intervening_check_partial=True)
    result = classify_measurement(partial)
    assert result.classification is Classification.APPROXIMATE
    assert "intervening_check_partial" in result.reasons


def test_reconciliation_partial_flag_is_what_changes_the_verdict():
    """The identical measurement without the partial flag is EXACT;
    with it, APPROXIMATE. The flag — not any other field — carries
    the distinction, so a caller cannot get EXACT for a targeted
    walk by omitting the flag and also cannot lose EXACT for an
    exhaustive walk by setting it by mistake in the other
    direction: the flag must be set deliberately."""
    assert classify_measurement(_measurement()).classification is Classification.EXACT
    assert classify_measurement(
        _measurement(intervening_check_partial=True)
    ).classification is Classification.APPROXIMATE


def test_reconciliation_partial_check_without_intervening_check_stays_unchecked():
    """A partial flag on a measurement whose intervening check was
    never performed does not change the verdict: it is already
    APPROXIMATE for unchecked activity. The partial reason is only
    added for a check that actually ran."""
    m = _measurement(intervening_check_partial=True)
    for key in ("intervening_check_performed", "intervening_lp_events",
                "intervening_events"):
        m.pop(key)
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "intervening_activity_unchecked" in result.reasons
    assert "intervening_check_partial" not in result.reasons


# -- (iii) Classification bound to one record id ----------------------------

def test_reconciliation_attach_stamps_record_id():
    """attach_classification stamps the record id the classification
    was computed for: '<pool>:<boundary_tx_hash>' by default."""
    out = attach_classification(_measurement())
    assert out["classification_record_id"] == f"{POOL_PUMP}:sigboundary"
    assert classification_matches_record(out) is True


def test_reconciliation_explicit_record_id_is_carried_through():
    """A caller-supplied measurement_record_id (e.g. evidence file +
    boundary hash) wins over the derived id and is what the match
    is checked against."""
    m = _measurement(measurement_record_id="evidence/route_c_live_20261202/JOB.json:52uZBtUy")
    out = attach_classification(m)
    assert out["classification_record_id"] == (
        "evidence/route_c_live_20261202/JOB.json:52uZBtUy"
    )
    assert classification_matches_record(out) is True


def test_reconciliation_remeasurement_breaks_the_record_match():
    """The root-cause regression: a classification stamped on the
    RECORDED measurement must not match the CORRECTED
    re-measurement. Swapping in the corrected boundary transaction
    (different boundary_tx_hash) breaks the match, even though the
    pool is the same and the stamped classification string is still
    sitting on the dict."""
    recorded = attach_classification(_measurement(boundary_tx_hash="4bxhFXv9recorded"))
    assert classification_matches_record(recorded) is True
    remeasured = dict(recorded)
    remeasured["boundary_tx_hash"] = "3kBXwsNvcorrected"
    remeasured["signature"] = "3kBXwsNvcorrected"
    assert classification_matches_record(remeasured) is False
    # And the re-measurement's own fresh stamp matches again.
    assert classification_matches_record(attach_classification(remeasured)) is True


def test_reconciliation_unstamped_or_unidentifiable_record_does_not_match():
    """No stamped classification, no stamped record id, or no
    derivable record id: no match. Absence is never treated as a
    pass."""
    assert classification_matches_record(_measurement()) is False
    stamped = attach_classification(_measurement())
    assert classification_matches_record(stamped) is True
    no_id = dict(stamped)
    del no_id["classification_record_id"]
    assert classification_matches_record(no_id) is False
    assert record_id_for({}) is None
    assert record_id_for({"pool": POOL_PUMP}) is None
    assert record_id_for("not a dict") is None


def test_reconciliation_record_id_uses_signature_fallback():
    """When boundary_tx_hash is absent, the signature field is the
    fallback for the derived id (RouteCResult carries both)."""
    m = _measurement()
    del m["boundary_tx_hash"]
    assert record_id_for(m) == f"{POOL_PUMP}:sigboundary"
