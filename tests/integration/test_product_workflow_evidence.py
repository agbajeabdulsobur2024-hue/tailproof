"""Product-workflow integration tests on saved real evidence (Track B)
— OFFLINE, no network, no live calls. Replays the fifteen validated
Route C pools from the repo evidence directories and verifies the
product pipeline is honest about them:

- every saved measurement file classifies under the current rules
  (v2026-12-03.3) and the tally reproduces 0 EXACT / 11 APPROXIMATE /
  4 UNAVAILABLE — no saved measurement may present itself as exact;
- every substantive finding traces to a real record (boundary
  signature resolves to the saved raw transaction; vaults carry
  addresses, mints and owners);
- the D-19 gate admits none of the fifteen until re-measured with a
  saved boundary Trade (D-18) — the pre-D-18 measurements are
  inadmissible by construction, not by re-labelling.

These tests read evidence; they never rewrite it.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path

import pytest

from tailproof.experiments.eligibility import admit_observations
from tailproof.liquidity.classifications import (
    Classification,
    attach_classification,
    classify_measurement,
    classification_matches_record,
)

REPO = Path(__file__).resolve().parents[2]
LIVE_DIR = REPO / "evidence" / "route_c_live_20261202"
VALIDATION_DIR = REPO / "evidence" / "route_c_validation_20261203"

# The fifteen validated pools: five live measurements (2 Dec 2026),
# six validation measurements and four recorded failures (3 Dec 2026).
MEASUREMENT_FILES = sorted(LIVE_DIR.glob("*.json")) + sorted(
    VALIDATION_DIR.glob("*_routec.json"))
FAILURE_FILES = sorted(VALIDATION_DIR.glob("*_failure.json"))


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


def test_fifteen_validated_pools_present():
    assert len(MEASUREMENT_FILES) == 11, (
        f"expected 11 saved measurements, found {len(MEASUREMENT_FILES)}: "
        f"{[p.name for p in MEASUREMENT_FILES]}")
    assert len(FAILURE_FILES) == 4, (
        f"expected 4 recorded failures, found {len(FAILURE_FILES)}")


@pytest.mark.parametrize("path", MEASUREMENT_FILES, ids=lambda p: p.name)
def test_saved_measurement_never_classifies_exact(path):
    """No saved measurement is EXACT under rules v2026-12-03.3: the
    recorded measurements were made before the intervening-activity
    check existed, and the corrected ones carry no proven walk or
    deposit-detection attestation."""
    measurement = _load(path)
    result = classify_measurement(measurement)
    assert result.classification is not Classification.EXACT, (
        f"{path.name} classified EXACT: {result.reasons}")
    assert result.classification is Classification.APPROXIMATE
    assert "intervening_activity_unchecked" in result.reasons


@pytest.mark.parametrize("path", FAILURE_FILES, ids=lambda p: p.name)
def test_recorded_failures_classify_unavailable(path):
    """The four out-of-scope pools (LaunchLab L1/L2, bonding curve
    I4, Meteora USDC-quote X1) recorded failures, not measurements:
    UNAVAILABLE with the missing evidence named."""
    measurement = _load(path)
    result = classify_measurement(measurement)
    assert result.classification is Classification.UNAVAILABLE
    assert "missing_boundary_trade" in result.reasons
    assert "missing_vault_evidence" in result.reasons


def test_validated_tally_is_0_exact_11_approximate_4_unavailable():
    """The audit-corrected tally (D-22, rules v2026-12-03.3): no
    current measurement is EXACT-eligible, so the gate admits nothing
    until re-measurement."""
    tally = {Classification.EXACT: 0, Classification.APPROXIMATE: 0,
             Classification.UNAVAILABLE: 0}
    for path in MEASUREMENT_FILES + FAILURE_FILES:
        result = classify_measurement(_load(path))
        tally[result.classification] += 1
    assert tally == {Classification.EXACT: 0,
                     Classification.APPROXIMATE: 11,
                     Classification.UNAVAILABLE: 4}


@pytest.mark.parametrize("path", MEASUREMENT_FILES, ids=lambda p: p.name)
def test_boundary_signature_resolves_to_saved_raw_transaction(path):
    """Evidence-reference traceability: the boundary tx hash in each
    saved measurement is the signature of the saved raw transaction,
    and the recorded slot matches the transaction's slot."""
    measurement = _load(path)
    raw_tx = measurement["raw_transaction"]
    signatures = raw_tx.get("transaction", {}).get("signatures", [])
    assert measurement["boundary_tx_hash"] in signatures, (
        f"{path.name}: boundary {measurement['boundary_tx_hash']} "
        f"not among saved transaction signatures {signatures}")
    assert raw_tx.get("slot") == measurement.get("slot")


@pytest.mark.parametrize("path", MEASUREMENT_FILES, ids=lambda p: p.name)
def test_saved_measurement_vaults_are_real_records(path):
    """Each saved measurement's vaults carry an address, a mint and
    an owner — the finding traces to a record, not to a bare number."""
    measurement = _load(path)
    assert measurement["pool"] and measurement["token_mint"]
    for side in ("sol_vault", "token_vault"):
        vault = measurement[side]
        assert vault["address"], f"{path.name}: {side} has no address"
        assert vault["mint"], f"{path.name}: {side} has no mint"
        assert vault["owner"], f"{path.name}: {side} has no owner"
    assert measurement["sol_vault"]["mint"] == (
        "So11111111111111111111111111111111111111112")
    assert measurement["token_vault"]["mint"] == measurement["token_mint"]


@pytest.mark.parametrize("path", MEASUREMENT_FILES, ids=lambda p: p.name)
def test_stamped_classification_stays_bound_to_its_record(path):
    stamped = attach_classification(_load(path))
    assert stamped["classification"] == "APPROXIMATE"
    assert stamped["classification_version"] == "2026-12-03.3"
    assert classification_matches_record(stamped) is True
    # The stamp names the record it was computed for.
    assert stamped["classification_record_id"] == (
        f"{stamped['pool']}:{stamped['boundary_tx_hash']}")


def test_gate_admits_none_of_the_fifteen_until_remeasured():
    """Pre-D-18 measurements carry no saved boundary Trade, so the
    D-19 gate rejects every one of the fifteen — even when the pool
    program and event-verification fields are supplied. This is the
    D-22 position: the gate admits nothing until re-measurement."""
    batch = []
    for path in MEASUREMENT_FILES:
        measurement = _load(path)
        measurement["pool_program"] = "pumpswap"  # most permissive case
        measurement["quote_asset"] = "SOL"
        measurement["intervening_check_performed"] = True
        measurement["intervening_check_partial"] = False
        measurement["boundary_verified_onchain_last"] = True
        batch.append(measurement)
    report = admit_observations(batch)
    assert report.counts == {"admitted_exact": 0, "included_non_exact": 0,
                             "not_admitted": len(batch), "total": len(batch)}
    for entry in report.not_admitted:
        assert entry["reasons"] == ["missing_boundary_trade_record"], (
            f"{entry['pool']}: {entry['reasons']}")


def test_failure_records_carry_no_liquidity_value():
    """A recorded failure is not a measurement: it carries no USD
    total that could be mistaken for liquidity at T."""
    for path in FAILURE_FILES:
        measurement = _load(path)
        assert "boundary_liquidity_usd" not in measurement
        assert measurement.get("error"), f"{path.name} has no error text"
