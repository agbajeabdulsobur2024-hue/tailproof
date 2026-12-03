"""Tests for the experiment-runner eligibility gate — SYNTHETIC fixtures.

These prove the contracts in ``src/tailproof/experiments/eligibility.py``
(D-15, D-18, D-19) behave as documented. Fixtures are invented
measurements shaped like real ``RouteCResult.to_dict()`` output; they
are NOT historical validation.

Covered (task list): unsupported pool types rejected (LaunchLab,
bonding curve, Meteora USDC-quote, CPMM, CLMM); APPROXIMATE /
UNAVAILABLE excluded by default; opt-in with reason reported
separately; opt-in without reason rejected; evidence + rules version
preserved on admitted observations; Boundary Trade saved with price /
timestamp / slot / signature; a classification without
event-verification evidence cannot enter as EXACT.
"""

from __future__ import annotations

import json

import pytest

from tailproof.experiments.eligibility import (
    CLASSIFICATION_VERSION,
    AdmissionReport,
    BoundaryTrade,
    EligibilityError,
    admit_observations,
    attach_boundary_trade,
    check_pool_eligibility,
    prepare_experiment_records,
    save_boundary_trade,
)
from tailproof.experiments.evidence import EvidenceStore
from tailproof.liquidity.classifications import Classification
from tailproof.liquidity.route_c import (
    PUMPSWAP_PROGRAM_ID,
    RAYDIUM_AMM_V4_AUTHORITY,
    RAYDIUM_AMM_V4_PROGRAM_ID,
    WSOL_MINT,
)
from tailproof.experiments import eligibility as eligibility_mod

TOKEN = "9xKQ9sKqKqKqKqKqKqKqKqKqKqKqKqKqKqKqKqKqKqKqK"
POOL_PUMP = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
POOL_RAY = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
LAUNCHLAB_PROGRAM_ID = "LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj"


def _vault(address, mint, owner, ui_amount="637.50603826", decimals=9):
    return {
        "address": address,
        "mint": mint,
        "owner": owner,
        "raw_amount": "637506038260",
        "ui_amount": ui_amount,
        "decimals": decimals,
    }


def _boundary_trade(**overrides):
    base = {
        "signature": "sigboundary",
        "block_timestamp": "2026-10-28T19:13:28Z",
        "slot": 462590060,
        "block_time": 1793214724,
        "price_from_in_usd": "73.50",
        "price_to_in_usd": "0.00233",
        "kind": "buy",
        "volume_in_usd": "1234.56",
        "from_token_address": WSOL_MINT,
        "to_token_address": TOKEN,
        "from_token_amount": "16.8",
        "to_token_amount": "529000",
        "pool": POOL_PUMP,
        "horizon_iso": "2026-10-28T19:13:28Z",
    }
    base.update(overrides)
    return base


def _measurement(**overrides):
    """A fully EXACT-eligible synthetic PumpSwap measurement.

    PumpSwap SOL-quote pool, vaults bound by instruction layout,
    boundary verified on-chain-last, intervening activity checked
    with zero LP events, sides reconcile, boundary Trade saved.
    Since rules v2026-12-03.3 EXACT additionally requires
    ``walk_complete`` and ``deposit_detection_verified`` (both
    attested here); this fixture is synthetic, so supplying them is
    legitimate — it represents no real pool.
    """
    base = {
        "pool": POOL_PUMP,
        "token_mint": TOKEN,
        "pool_program": "pumpswap",
        "quote_asset": "SOL",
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
        "intervening_check_partial": False,  # exhaustive walk attested (D-20)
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
        "vault_identification_method": "instruction_layout",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "vault_evidence": {
            "method": "instruction_layout",
            "pool_instructions": [PUMPSWAP_PROGRAM_ID],
            "candidate_sol_vaults": [SOL_VAULT],
            "candidate_token_vaults": [TOK_VAULT],
            "checks": {
                "sol_owner_ok": True,
                "sol_mint_ok": True,
                "token_owner_ok": True,
                "token_mint_ok": True,
                "layout_vaults_agree": True,
                "balances_reconciled": True,
            },
        },
        "valuation_source": "boundary_trade",
        "expected_decimals": {"sol": 9, "token": 6},
        "boundary_trade": _boundary_trade(),
    }
    base.update(overrides)
    return base


def _raydium_measurement(**overrides):
    """An EXACT-eligible synthetic Raydium AMM V4 SOL-quote measurement."""
    base = _measurement(
        pool=POOL_RAY,
        pool_program="raydium_amm_v4",
        sol_vault=_vault(SOL_VAULT, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY),
        token_vault=_vault(
            TOK_VAULT, TOKEN, RAYDIUM_AMM_V4_AUTHORITY,
            ui_amount="28445069.730258", decimals=6,
        ),
    )
    base["vault_evidence"] = dict(base["vault_evidence"])
    base["vault_evidence"]["pool_instructions"] = [RAYDIUM_AMM_V4_PROGRAM_ID]
    base["boundary_trade"] = _boundary_trade(pool=POOL_RAY)
    base.update(overrides)
    return base


def _unsupported_measurement(program, **overrides):
    """A measurement whose explicit program is unsupported, with the
    vault evidence aligned (no derived program to conflict with it).
    """
    measurement = _measurement(pool_program=program, **overrides)
    measurement["vault_evidence"] = dict(measurement["vault_evidence"])
    measurement["vault_evidence"]["pool_instructions"] = []
    return measurement


def _rejected_reasons(report):
    assert len(report.not_admitted) == 1
    return report.not_admitted[0]["reasons"]


# -- D-19 scope: supported pools admitted --------------------------------------

def test_pumpswap_sol_quote_admitted():
    records, report = prepare_experiment_records([_measurement()])
    assert len(records) == 1
    assert report.counts == {
        "admitted_exact": 1, "included_non_exact": 0,
        "not_admitted": 0, "total": 1,
    }
    admitted = records[0]
    assert admitted["classification"] == Classification.EXACT.value
    assert admitted["eligibility"]["program"] == "pumpswap"
    assert admitted["eligibility"]["quote_asset"] == "SOL"
    assert admitted["eligibility"]["scope_decision"] == "D-19"
    assert admitted["eligibility"]["admission_path"] == "exact"


def test_raydium_amm_v4_sol_quote_admitted():
    records, _ = prepare_experiment_records([_raydium_measurement()])
    assert len(records) == 1
    assert records[0]["eligibility"]["program"] == "raydium_amm_v4"


def test_program_derived_from_vault_evidence_alone():
    # No explicit pool_program/quote_asset: the swap-program id in
    # vault_evidence is enough to establish the program.
    measurement = _measurement()
    del measurement["pool_program"]
    del measurement["quote_asset"]
    records, _ = prepare_experiment_records([measurement])
    assert len(records) == 1
    assert records[0]["eligibility"]["program_source"] == "derived"


def test_program_ids_match_route_c():
    # Drift guard: the ids duplicated in eligibility.py must match
    # route_c's constants.
    assert (eligibility_mod.RAYDIUM_AMM_V4_PROGRAM_ID
            == RAYDIUM_AMM_V4_PROGRAM_ID)
    assert eligibility_mod.PUMPSWAP_PROGRAM_ID == PUMPSWAP_PROGRAM_ID


# -- D-19 scope: unsupported pools rejected, never silently dropped ------------

def test_launchlab_rejected_explicit():
    report = admit_observations([_unsupported_measurement("raydium_launchlab")])
    assert _rejected_reasons(report) == ["unsupported_pool_program"]
    assert report.counts["total"] == 1


def test_launchlab_rejected_derived_from_program_id():
    measurement = _measurement()
    del measurement["pool_program"]
    measurement["vault_evidence"] = dict(measurement["vault_evidence"])
    measurement["vault_evidence"]["pool_instructions"] = [LAUNCHLAB_PROGRAM_ID]
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["unsupported_pool_program"]


def test_bonding_curve_rejected():
    measurement = _unsupported_measurement("pumpfun_bonding_curve")
    # A bonding curve has no WSOL vault: drop the SOL vault entirely.
    del measurement["sol_vault"]
    report = admit_observations([measurement])
    assert "unsupported_pool_program" in _rejected_reasons(report)


def test_meteora_usdc_quote_rejected():
    report = admit_observations(
        [_unsupported_measurement("meteora", quote_asset="USDC")])
    assert "unsupported_pool_program" in _rejected_reasons(report)


def test_supported_program_non_sol_quote_rejected():
    report = admit_observations([_measurement(quote_asset="USDC")])
    assert _rejected_reasons(report) == ["unsupported_quote_asset"]


def test_cpmm_rejected():
    report = admit_observations([_unsupported_measurement("raydium_cpmm")])
    assert _rejected_reasons(report) == ["unsupported_pool_program"]


def test_clmm_rejected():
    report = admit_observations([_unsupported_measurement("raydium_clmm")])
    assert _rejected_reasons(report) == ["unsupported_pool_program"]


def test_unknown_program_rejected():
    measurement = _measurement()
    del measurement["pool_program"]
    measurement["vault_evidence"] = dict(measurement["vault_evidence"])
    measurement["vault_evidence"]["pool_instructions"] = [
        "UnknownProgram1111111111111111111111111111111"]
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["pool_program_not_established"]


def test_program_not_established_rejected():
    measurement = _measurement()
    del measurement["pool_program"]
    del measurement["quote_asset"]
    measurement["vault_evidence"] = dict(measurement["vault_evidence"])
    measurement["vault_evidence"]["pool_instructions"] = []
    # No WSOL-derived quote either: drop the SOL vault mint signal.
    measurement["sol_vault"] = _vault(SOL_VAULT, "OtherMint11111111111111111111111111111111", POOL_PUMP)
    report = admit_observations([measurement])
    assert "pool_program_not_established" in _rejected_reasons(report)


def test_explicit_vs_derived_program_conflict_rejected():
    measurement = _raydium_measurement(pool_program="pumpswap")
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["program_conflict"]


def test_owner_unique_without_instructions_needs_explicit_program():
    # owner_unique fallback carries no pool_instructions: without an
    # explicit pool_program the program cannot be established.
    measurement = _measurement(vault_identification_method="owner_unique")
    del measurement["pool_program"]
    measurement["vault_evidence"] = dict(measurement["vault_evidence"])
    measurement["vault_evidence"]["pool_instructions"] = []
    measurement["vault_evidence"]["method"] = "owner_unique"
    report = admit_observations([measurement])
    assert "pool_program_not_established" in _rejected_reasons(report)


# -- EXACT-only default (D-15) --------------------------------------------------

def test_approximate_excluded_by_default():
    measurement = _measurement(intervening_check_performed=False)
    report = admit_observations([measurement])
    reasons = _rejected_reasons(report)
    assert "non_exact_excluded_by_default" in reasons
    assert "intervening_activity_unchecked" in reasons
    assert report.counts["admitted_exact"] == 0


def test_unavailable_excluded_by_default():
    measurement = _measurement(
        intervening_check_performed=True, intervening_lp_events=1,
        intervening_events=[{"kind": "withdrawal"}])
    report = admit_observations([measurement])
    assert "non_exact_excluded_by_default" in _rejected_reasons(report)


def test_non_exact_opt_in_reported_separately():
    measurement = _measurement(intervening_check_performed=False)
    records, report = prepare_experiment_records(
        [_measurement(), measurement],
        include_non_exact=True,
        non_exact_reason="sensitivity analysis only: checked-limited sample")
    assert len(records) == 1  # only the EXACT record goes to the runner
    assert report.non_exact_included is True
    assert report.non_exact_reason == (
        "sensitivity analysis only: checked-limited sample")
    assert len(report.included_non_exact) == 1
    assert report.included_non_exact[0]["classification"] == (
        Classification.APPROXIMATE.value)
    assert report.included_non_exact[0]["eligibility"]["admission_path"] == (
        "non_exact_opt_in")
    assert report.counts == {
        "admitted_exact": 1, "included_non_exact": 1,
        "not_admitted": 0, "total": 2,
    }


def test_non_exact_opt_in_without_reason_rejected():
    with pytest.raises(EligibilityError, match="non_exact_reason"):
        admit_observations(
            [_measurement(intervening_check_performed=False)],
            include_non_exact=True, non_exact_reason="  ")


def test_mixed_batch_fully_accounted():
    measurements = [
        _measurement(),
        _raydium_measurement(),
        _unsupported_measurement("raydium_launchlab"),
        _unsupported_measurement("raydium_cpmm"),
        _measurement(intervening_check_performed=False),
        _unsupported_measurement("meteora", quote_asset="USDC"),
    ]
    report = admit_observations(measurements)
    assert report.counts == {
        "admitted_exact": 2, "included_non_exact": 0,
        "not_admitted": 4, "total": 6,
    }
    rejected_pools = {entry["pool"] for entry in report.not_admitted}
    assert rejected_pools == {POOL_PUMP}
    for entry in report.not_admitted:
        assert entry["reasons"], "every rejection names its reason"
        assert entry["detail"], "every rejection explains itself"


# -- Evidence + rules version preserved ----------------------------------------

def test_admitted_observation_preserves_evidence_and_version():
    records, _ = prepare_experiment_records([_measurement()])
    admitted = records[0]
    assert admitted["classification_version"] == CLASSIFICATION_VERSION
    assert admitted["classification_version"] == "2026-12-03.3"
    assert admitted["classification_record_id"] == (
        f"{POOL_PUMP}:sigboundary")
    assert admitted["vault_evidence"]["pool_instructions"] == [
        PUMPSWAP_PROGRAM_ID]
    assert admitted["vault_evidence"]["method"] == "instruction_layout"
    assert admitted["boundary_trade"]["signature"] == "sigboundary"
    assert admitted["boundary_trade"]["price_from_in_usd"] == "73.50"
    assert admitted["boundary_trade"]["slot"] == 462590060


def test_admission_does_not_mutate_input():
    measurement = _measurement()
    before = json.dumps(measurement, sort_keys=True)
    admit_observations([measurement])
    assert json.dumps(measurement, sort_keys=True) == before


# -- Event-verification evidence required ---------------------------------------

def test_missing_intervening_check_field_rejected_not_downgraded():
    measurement = _measurement()
    del measurement["intervening_check_performed"]
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["missing_event_verification_evidence"]


def test_missing_onchain_last_field_rejected():
    measurement = _measurement()
    del measurement["boundary_verified_onchain_last"]
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["missing_event_verification_evidence"]


def test_missing_partial_check_field_rejected():
    # D-20: exhaustiveness must be attested explicitly; an absent
    # intervening_check_partial would let a targeted walk silently
    # present as exhaustive.
    measurement = _measurement()
    del measurement["intervening_check_partial"]
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["missing_event_verification_evidence"]


def test_partial_intervening_check_is_approximate_excluded_by_default():
    # D-20: a targeted/sampled walk (the I5 case) is APPROXIMATE,
    # never EXACT, even with zero LP events in the checked part.
    measurement = _measurement(intervening_check_partial=True)
    report = admit_observations([measurement])
    reasons = _rejected_reasons(report)
    assert "non_exact_excluded_by_default" in reasons
    assert "intervening_check_partial" in reasons


def test_partial_check_opt_in_reported_separately():
    measurement = _measurement(intervening_check_partial=True)
    _, report = prepare_experiment_records(
        [measurement], include_non_exact=True,
        non_exact_reason="I5-style targeted walk; sensitivity only")
    assert len(report.included_non_exact) == 1
    assert report.included_non_exact[0]["classification"] == (
        Classification.APPROXIMATE.value)


def test_evidence_fields_present_but_unknown_still_classified():
    # Presence is the requirement, not truthiness: an explicitly
    # recorded None ("not established") is classified on its merits
    # by the classifier, not rejected by the gate.
    measurement = _measurement(boundary_verified_onchain_last=None)
    records, _ = prepare_experiment_records([measurement])
    assert len(records) == 1
    assert records[0]["classification"] == Classification.EXACT.value


# -- Boundary Trade (D-18) -------------------------------------------------------

def test_boundary_trade_round_trip():
    trade = BoundaryTrade.from_dict(_boundary_trade())
    assert trade.signature == "sigboundary"
    assert trade.slot == 462590060
    assert trade.block_timestamp == "2026-10-28T19:13:28Z"
    assert str(trade.price_from_in_usd) == "73.50"
    assert str(trade.price_to_in_usd) == "0.00233"
    data = trade.to_dict()
    assert json.dumps(data)  # JSON-serialisable
    assert BoundaryTrade.from_dict(data) == trade


def test_boundary_trade_missing_price_rejected():
    trade = _boundary_trade(price_to_in_usd=None)
    with pytest.raises(ValueError, match="price_to_in_usd"):
        BoundaryTrade.from_dict(trade)


def test_boundary_trade_missing_signature_rejected():
    trade = _boundary_trade()
    del trade["signature"]
    with pytest.raises(ValueError, match="signature"):
        BoundaryTrade.from_dict(trade)


def test_boundary_trade_missing_slot_rejected():
    trade = _boundary_trade()
    del trade["slot"]
    with pytest.raises(ValueError, match="slot"):
        BoundaryTrade.from_dict(trade)


def test_boundary_trade_slot_must_be_int():
    with pytest.raises(ValueError, match="slot"):
        BoundaryTrade.from_dict(_boundary_trade(slot="462590060"))


def test_boundary_trade_from_route_c_dict_without_trade():
    measurement = {k: v for k, v in _measurement().items()
                   if k != "boundary_trade"}
    with pytest.raises(ValueError, match="no boundary_trade record"):
        BoundaryTrade.from_route_c_dict(measurement)


def test_boundary_trade_from_route_c_dict_uses_result_slot():
    measurement = _measurement()
    trade = dict(measurement["boundary_trade"])
    del trade["slot"]
    measurement["boundary_trade"] = trade
    record = BoundaryTrade.from_route_c_dict(measurement)
    assert record.slot == 462590060  # filled from the result's slot


def test_attach_boundary_trade_stamps_copy():
    measurement = {k: v for k, v in _measurement().items()
                   if k != "boundary_trade"}
    stamped = attach_boundary_trade(measurement, _boundary_trade())
    assert "boundary_trade" not in measurement  # input not mutated
    assert stamped["boundary_trade"]["signature"] == "sigboundary"
    records, _ = prepare_experiment_records([stamped])
    assert len(records) == 1


def test_measurement_without_boundary_trade_rejected():
    measurement = {k: v for k, v in _measurement().items()
                   if k != "boundary_trade"}
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["missing_boundary_trade_record"]


def test_measurement_with_invalid_boundary_trade_rejected():
    measurement = _measurement(
        boundary_trade=_boundary_trade(price_from_in_usd="not-a-number"))
    report = admit_observations([measurement])
    assert _rejected_reasons(report) == ["invalid_boundary_trade_record"]


def test_save_boundary_trade_in_evidence_store(tmp_path):
    store = EvidenceStore(tmp_path / "evidence")
    trade = BoundaryTrade.from_dict(_boundary_trade())
    entry = save_boundary_trade(store, trade)
    stored_path = tmp_path / "evidence" / entry["filename"]
    assert stored_path.is_file()
    saved = json.loads(stored_path.read_text())
    assert saved["signature"] == "sigboundary"
    assert saved["block_timestamp"] == "2026-10-28T19:13:28Z"
    assert saved["slot"] == 462590060
    assert saved["price_from_in_usd"] == "73.50"
    assert saved["price_to_in_usd"] == "0.00233"
    verification = store.verify()
    assert verification.ok
    assert verification.checked == 1
    assert verification.mismatches == []


def test_save_boundary_trade_refuses_invalid_record(tmp_path):
    store = EvidenceStore(tmp_path / "evidence")
    with pytest.raises(ValueError, match="price_from_in_usd"):
        save_boundary_trade(
            store, _boundary_trade(price_from_in_usd=None))


def test_admission_report_is_an_admission_report():
    report = admit_observations([_measurement()])
    assert isinstance(report, AdmissionReport)
    assert report.scope_decision == "D-19"
    assert report.classification_version == CLASSIFICATION_VERSION
    data = report.to_dict()
    assert json.dumps(data)  # report serialises for run evidence
