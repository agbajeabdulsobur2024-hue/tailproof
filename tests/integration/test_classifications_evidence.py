"""Integration tests for measurement classifications — HISTORICAL
EVIDENCE (offline, no network).

These replay saved real evidence; they do not make live calls and do
not re-measure anything. Two kinds of test live here:

1. Recorded measurements: the five saved Route C results in
   ``evidence/route_c_live_20261202/`` (2 Dec 2026, pre-fix) are
   classified as recorded. They must come out APPROXIMATE — at record
   time the intervening-activity check had not been run, so no
   recorded value may present itself as exact L(T).
2. Constructed measurements from the accuracy investigation record
   (``research/signal_a/route_c_accuracy_investigation.md`` +
   ``evidence/route_c_accuracy_20261202/SUMMARY.json``): the corrected
   L(T) values with the investigation's evidence findings attached.
   These are CONSTRUCTED dicts, not re-measurements — the corrected
   USD split is reconstructed from the corrected total + side gap,
   and the vault balances are the recorded-boundary balances (the
   classification depends on their presence, not their values).
   They must reproduce the investigation's corrected VALUES — but
   under rules v2026-12-03.3 (D-21) not its EXACT verdicts: JOB /
   ABR / GROKTIMUS / Pnut are APPROXIMATE
   (``walk_completeness_unverified`` + ``deposit_detection_unverified``
   — no real pool carries the walk-completeness or deposit-detection
   attestations the new gates require) and ACT is APPROXIMATE with
   those two reasons plus its same-second ordering bound (~$3).
   The values are unchanged; only the labels moved.
3. The real multi-hop transaction
   (``evidence/route_c_accuracy_20261202/ACT_multihop_tx_5foM9iCjg4.json``):
   vaults resolved BY ADDRESS from the saved transaction, with
   deltas checked against the saved correction record. The tx is an
   intervening trade in the ACT window, not a boundary trade — the
   measurement built from it is a HYPOTHETICAL ("if this tx were the
   boundary"), labelled as such, testing that the classifier handles
   a real multi-hop tx correctly in both resolution modes.

Live-data verification of the classifier against fresh measurements
is not possible in this file: classification is a judgement over a
measurement dict, and the live measurements it judges are covered by
``tests/integration/test_route_c_accuracy_live.py`` (track C).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.liquidity.classifications import (
    Classification,
    attach_classification,
    classify_measurement,
)
from tailproof.liquidity.route_c import RAYDIUM_AMM_V4_AUTHORITY, WSOL_MINT

REPO = Path(__file__).resolve().parents[2]
LIVE_EVIDENCE = REPO / "evidence" / "route_c_live_20261202"
ACCURACY_EVIDENCE = REPO / "evidence" / "route_c_accuracy_20261202"

# Corrected L(T) (USD totals) and corrected side gaps (%), from the
# accuracy investigation §0/§6 and SUMMARY.json — VERIFIED live values,
# recorded here, not recomputed.
CORRECTED = {
    "ACT": {"total": "749580.66", "side_gap_pct": "0.040",
            "seconds_before_t": 0},
    "JOB": {"total": "131859.82", "side_gap_pct": "1.450",
            "seconds_before_t": 0},
    "ABR": {"total": "3802282.52", "side_gap_pct": "0.131",
            "seconds_before_t": 17},
    "GROKTIMUS": {"total": "84453.72", "side_gap_pct": "1.595",
                  "seconds_before_t": 0},
    "Pnut": {"total": "93302.44", "side_gap_pct": "0.118",
             "seconds_before_t": 0},
}


def _load_live(name):
    return json.loads((LIVE_EVIDENCE / f"{name}.json").read_text())


def _constructed_corrected_measurement(name):
    """CONSTRUCTED from the investigation record (see module
    docstring): corrected total + side gap, recorded vaults, and the
    investigation's evidence findings. Not a re-measurement."""
    recorded = _load_live(name)
    corrected = CORRECTED[name]
    total = Decimal(corrected["total"])
    gap = Decimal(corrected["side_gap_pct"])
    # Reconstructed USD split from total + gap (sol side larger by
    # convention); the classification depends on the gap magnitude,
    # not on which side is larger.
    sol_usd = total * (Decimal("100") + gap) / Decimal("200")
    token_usd = total * (Decimal("100") - gap) / Decimal("200")
    measurement = {
        "pool": recorded["pool"],
        "token_mint": recorded["token_mint"],
        "horizon_iso": recorded["horizon_iso"],
        "boundary_tx_hash": recorded["boundary_tx_hash"],
        "boundary_seconds_before_t": corrected["seconds_before_t"],
        "sol_vault": recorded["sol_vault"],
        "token_vault": recorded["token_vault"],
        "sol_usd": str(sol_usd),
        "token_usd": str(token_usd),
        "boundary_liquidity_usd": corrected["total"],
        "side_gap_pct": corrected["side_gap_pct"],
        "data_quality": "ok",
        "intervening_check_performed": True,
        "intervening_lp_events": 0,
        "intervening_events": [{"kind": "trade"}],
        "vault_identification_method": "owner_mint",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "valuation_source": "boundary_trade",
        "expected_decimals": {
            "sol": recorded["sol_vault"]["decimals"],
            "token": recorded["token_vault"]["decimals"],
        },
    }
    if name == "ACT":
        # Same-second ordering (investigation §3): two trades share
        # slot 296675486 / blockTime 1729424199; CoinGecko page order
        # picks 3kBXwsNv (tx index 953) while the on-chain-last trade
        # is 3aBoTf5i (tx index 955). Bounded error ~$3 on the total.
        measurement["boundary_verified_onchain_last"] = False
        measurement["same_second_ambiguity"] = True
        measurement["ordering_error_bound_usd"] = "3"
    else:
        # Verified by the vault walk: the corrected boundary IS the
        # on-chain-last vault-touching transaction <= T.
        measurement["boundary_verified_onchain_last"] = True
    return measurement


# -- 1. Recorded (pre-fix) measurements -------------------------------------

@pytest.mark.parametrize("name", ["ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"])
def test_historical_recorded_measurements_are_approximate_not_exact(name):
    """HISTORICAL EVIDENCE: the five recorded Route C results (2 Dec
    2026) carry the 'NOT proven exact' limitation and no
    intervening-activity evidence — the classifier must refuse to
    call any of them EXACT, even though their side gaps are small
    (0.04–1.59%) and their data_quality is 'ok'."""
    recorded = _load_live(name)
    assert "NOT proven exact" in recorded["limitation"]
    result = classify_measurement(recorded)
    assert result.classification is Classification.APPROXIMATE
    assert "intervening_activity_unchecked" in result.reasons
    assert "lp_event_risk_unbounded" in result.reasons


def test_historical_recorded_measurements_carry_classification():
    """HISTORICAL EVIDENCE: every recorded measurement gains a
    classification through attach_classification (experiment output
    must carry one on every measurement)."""
    for name in ["ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"]:
        out = attach_classification(_load_live(name))
        assert out["classification"] == "APPROXIMATE"
        assert out["classification_version"]
        assert "intervening_activity_unchecked" in out["classification_reasons"]


# -- 2. Corrected measurements (investigation verdicts) -----------------------

@pytest.mark.parametrize("name", ["JOB", "ABR", "GROKTIMUS", "Pnut"])
def test_historical_corrected_measurements_are_approximate_under_v2026_12_03_3(name):
    """HISTORICAL EVIDENCE (constructed — see module docstring):
    the investigation's corrected values for JOB/ABR/GROKTIMUS/Pnut
    are unchanged, but under rules v2026-12-03.3 (D-21) they are
    APPROXIMATE, not EXACT: the corrected boundary is verified as
    the on-chain-last vault tx <= T, zero LP events in (boundary, T],
    sides reconcile — but neither the intervening walk's completeness
    nor deposit detection for the pool's program is attested for
    these real pools, and the new gates require both for EXACT.
    The classifier must reproduce that verdict (run the classifier
    to confirm the reasons; do not guess them)."""
    result = classify_measurement(_constructed_corrected_measurement(name))
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "walk_completeness_unverified",
        "deposit_detection_unverified",
    ]
    # Valuation uncertainty is roughly half the side gap.
    total = Decimal(CORRECTED[name]["total"])
    gap = Decimal(CORRECTED[name]["side_gap_pct"])
    assert result.valuation_uncertainty_usd == pytest.approx(
        total * gap / Decimal("200"), rel=Decimal("0.01")
    )


def test_historical_corrected_act_is_approximate_with_bound():
    """HISTORICAL EVIDENCE (constructed): the investigation's verdict
    for ACT is approximation with a bounded error — the corrected
    boundary is one trade before the on-chain-last trade <= T (same
    slot/second, tx index 953 vs 955), ~$3 on the total — and under
    rules v2026-12-03.3 (D-21) the walk-completeness and
    deposit-detection gates add two further APPROXIMATE reasons
    (no attestation for either on this real pool)."""
    result = classify_measurement(_constructed_corrected_measurement("ACT"))
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "walk_completeness_unverified",
        "deposit_detection_unverified",
        "same_second_ordering_ambiguity",
    ]
    assert result.ordering_error_bound_usd == Decimal("3")
    assert result.valuation_uncertainty_usd == pytest.approx(
        Decimal("749580.66") * Decimal("0.040") / Decimal("200"),
        rel=Decimal("0.01"),
    )


# -- 3. Real multi-hop transaction ---------------------------------------------

def _load_multihop_tx():
    envelope = json.loads(
        (ACCURACY_EVIDENCE / "ACT_multihop_tx_5foM9iCjg4.json").read_text()
    )
    return envelope["result"]


def _account_address(tx, index):
    keys = tx["transaction"]["message"]["accountKeys"]
    key = keys[index]
    return key if isinstance(key, str) else key["pubkey"]


def test_historical_multihop_tx_has_two_authority_owned_wsol_balances():
    """HISTORICAL EVIDENCE: the real ACT multi-hop tx
    (5foM9iCjg4…) carries TWO Raydium-authority-owned WSOL balances
    in meta.postTokenBalances — the ACT vault and another pool's
    vault. Owner+mint matching alone cannot tell them apart; this is
    the open find_vaults defect (investigation §5)."""
    tx = _load_multihop_tx()
    balances = tx["meta"]["postTokenBalances"]
    authority_wsol = [
        b for b in balances
        if b["mint"] == WSOL_MINT and b["owner"] == RAYDIUM_AMM_V4_AUTHORITY
    ]
    assert len(authority_wsol) == 2
    addresses = {_account_address(tx, b["accountIndex"]) for b in authority_wsol}
    assert addresses == {
        "EbD6DssjaFdV1NyJkNcfJy545g2ATbHKnG515FwC1X6Z",  # ACT SOL vault
        "8mXxnbZGq9zLqqbS925fgnBhtDGArqBkPnq2zL11LziN",  # other pool
    }


def test_historical_multihop_tx_vault_deltas_match_correction_record():
    """HISTORICAL EVIDENCE: vault deltas BY ADDRESS for the real
    multi-hop tx match the saved correction record exactly — SOL
    vault -0.468656193, token vault +6251.840188 (trade-shaped,
    opposite signs). Keying by mint instead of address reads the
    WRONG WSOL account (the probe-helper bug, investigation §4)."""
    tx = _load_multihop_tx()
    correction = json.loads(
        (ACCURACY_EVIDENCE / "ACT_remaining_correction.json").read_text()
    )
    meta = tx["meta"]
    pre = {
        _account_address(tx, b["accountIndex"]): Decimal(
            b["uiTokenAmount"]["uiAmountString"]
        )
        for b in meta["preTokenBalances"]
    }
    post = {
        _account_address(tx, b["accountIndex"]): Decimal(
            b["uiTokenAmount"]["uiAmountString"]
        )
        for b in meta["postTokenBalances"]
    }
    sol_vault = "EbD6DssjaFdV1NyJkNcfJy545g2ATbHKnG515FwC1X6Z"
    tok_vault = "3p4g779bBFKvcKEJJSMofm5uvxCAkoM8KkMDhXzQFo55"
    assert post[sol_vault] - pre[sol_vault] == Decimal("-0.468656193")
    assert post[tok_vault] - pre[tok_vault] == Decimal("6251.840188")
    # Cross-check against the correction record's own strings.
    deltas = correction["true_vault_deltas_by_address"]
    assert deltas["sol_vault_EbD6DssjaFdV1NyJkNcfJy545g2ATbHKnG515FwC1X6Z"] == "-0.468656193"
    assert deltas["token_vault_3p4g779bBFKvcKEJJSMofm5uvxCAkoM8KkMDhXzQFo55"] == "+6251.840188"
    assert deltas["shape"] == "trade-shaped (opposite signs)"
    # The other pool's WSOL vault moved the opposite way — it is a
    # different pool's balance, not the ACT vault's.
    other = "8mXxnbZGq9zLqqbS925fgnBhtDGArqBkPnq2zL11LziN"
    assert post[other] - pre[other] == Decimal("0.468656193")


def _hypothetical_multihop_measurement(method):
    """HYPOTHETICAL measurement built from the real multi-hop tx:
    'if this tx were the boundary trade'. Vault balances are the
    tx's own postTokenBalances by address; USD values use the
    recorded ACT boundary trade's prices only to give the dict a
    complete shape — the classification under test does not depend
    on the USD values beyond their presence and the side gap."""
    tx = _load_multihop_tx()
    recorded = _load_live("ACT")
    return {
        "pool": recorded["pool"],
        "token_mint": recorded["token_mint"],
        "boundary_tx_hash": "5foM9iCjg4Tcr6tewrPqep271DF1Gz5iVaNquZgUnhvtzGcHC49NULbhmdU2rRoKc6EV5w2TA2dxGAPjZsTo7DpV",
        "boundary_seconds_before_t": 8,
        "sol_vault": recorded["sol_vault"],
        "token_vault": recorded["token_vault"],
        "sol_usd": recorded["sol_usd"],
        "token_usd": recorded["token_usd"],
        "boundary_liquidity_usd": recorded["boundary_liquidity_usd"],
        "side_gap_pct": recorded["side_gap_pct"],
        "data_quality": "ok",
        "intervening_check_performed": True,
        "intervening_lp_events": 0,
        "intervening_events": [{"kind": "trade"}],
        "boundary_verified_onchain_last": True,
        "multi_hop": True,
        "pools_in_transaction": 2,
        "vault_identification_method": method,
        "vault_candidates_sol": 1 if method == "address" else 2,
        "vault_candidates_token": 1,
        "expected_sol_vault": "EbD6DssjaFdV1NyJkNcfJy545g2ATbHKnG515FwC1X6Z",
        "expected_token_vault": "3p4g779bBFKvcKEJJSMofm5uvxCAkoM8KkMDhXzQFo55",
        "valuation_source": "boundary_trade",
    }


def test_historical_multihop_tx_resolved_by_address_is_approximate():
    """HISTORICAL EVIDENCE (hypothetical measurement — see module
    docstring): the real multi-hop tx, with vaults resolved by
    address, classifies APPROXIMATE under rules v2026-12-03.3
    (D-21): address resolution is the fix the open defect needs
    and the classifier accepts it, but the hypothetical measurement
    carries no walk-completeness or deposit-detection attestation
    for this real pool, so it cannot be EXACT."""
    result = classify_measurement(_hypothetical_multihop_measurement("address"))
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "walk_completeness_unverified",
        "deposit_detection_unverified",
    ]


def test_historical_multihop_tx_resolved_by_owner_mint_is_unavailable():
    """HISTORICAL EVIDENCE (hypothetical measurement): the same real
    multi-hop tx, resolved by owner+mint only, classifies
    UNAVAILABLE — two authority-owned WSOL candidates, no safe
    selection. This is the current find_vaults behaviour's
    consequence, stated as a classification, not as a code test."""
    result = classify_measurement(_hypothetical_multihop_measurement("owner_mint"))
    assert result.classification is Classification.UNAVAILABLE
    assert "ambiguous_vault_selection" in result.reasons


def test_historical_multihop_tx_other_pool_vault_is_not_act_vault():
    """HISTORICAL EVIDENCE: the tx touches a second Raydium pool
    (multiple pools in one transaction). A measurement that claimed
    the other pool's WSOL vault as ACT's must fail the
    expected-address comparison."""
    m = _hypothetical_multihop_measurement("address")
    m["sol_vault"] = dict(m["sol_vault"])
    m["sol_vault"]["address"] = "8mXxnbZGq9zLqqbS925fgnBhtDGArqBkPnq2zL11LziN"
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_address_mismatch" in result.reasons


# -- 4. Versioned transactions / address lookup tables (real shape) ----------

def test_historical_saved_txs_use_address_lookup_tables():
    """HISTORICAL EVIDENCE: the saved real boundary transactions
    carry address lookup tables (accountKeys with source
    'lookupTable') — the versioned-tx shape Route C must handle.
    The multi-hop tx is version 0 (``result['version']``) and the
    GROKTIMUS boundary tx is version 1; neither uses loaded
    addresses (``meta.loadedAddresses`` is None), so ALT ordering is
    still unverified live (diagnosis §8.1)."""
    tx = _load_multihop_tx()
    assert tx["version"] == 0
    assert tx["transaction"]["message"]["addressTableLookups"]
    # No loaded addresses were used: meta carries no loadedAddresses
    # key at all (VERIFIED — .get() returning None masks this, so the
    # absence itself is asserted). ALT ordering is therefore still
    # unverified live (diagnosis §8.1).
    assert "loadedAddresses" not in tx["meta"]
    live_act = _load_live("ACT")
    assert live_act["raw_transaction"]["version"] == 0
    assert "loadedAddresses" not in live_act["raw_transaction"]["meta"]
    sources = {
        k.get("source")
        for k in live_act["raw_transaction"]["transaction"]["message"]["accountKeys"]
        if isinstance(k, dict)
    }
    assert "lookupTable" in sources
    assert "transaction" in sources
    live_grok = _load_live("GROKTIMUS")
    assert live_grok["raw_transaction"]["version"] == 1
    assert "loadedAddresses" not in live_grok["raw_transaction"]["meta"]


def test_historical_lookup_table_use_does_not_downgrade():
    """HISTORICAL EVIDENCE: an EXACT-eligible-shaped measurement built
    from the saved ACT evidence classifies the SAME with and without
    the address_lookup_tables_used flag — ALT use is informational,
    not a downgrade. Under rules v2026-12-03.3 (D-21) that shared
    verdict is APPROXIMATE (walk completeness + deposit detection
    unattested for this real pool), in both cases."""
    base = _constructed_corrected_measurement("JOB")
    base["transaction_version"] = 0
    for flag in (True, False):
        m = dict(base)
        m["address_lookup_tables_used"] = flag
        result = classify_measurement(m)
        assert result.classification is Classification.APPROXIMATE
        assert result.reasons == [
            "walk_completeness_unverified",
            "deposit_detection_unverified",
        ]
