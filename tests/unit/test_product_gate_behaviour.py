"""D-19 gate-behaviour verification for Tailproof (Track B) — SYNTHETIC
fixtures only, no network. Feeds every out-of-scope pool program
through the admission pipeline and verifies each is handled as
identified-not-measured with an explicit reason: never measured by
Route C, never admitted, never silently dropped.

Out-of-scope programs (D-19): Raydium LaunchLab, pump.fun bonding
curves, Meteora USDC-quote pools, Raydium CPMM, Raydium CLMM.
In scope: Raydium AMM V4 SOL-quote and PumpSwap SOL-quote only.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tailproof.experiments.eligibility import (
    RAYDIUM_AMM_V4_PROGRAM_ID,
    PUMPSWAP_PROGRAM_ID,
    LAUNCHLAB_PROGRAM_ID,
    BoundaryTrade,
    EligibilityError,
    admit_observations,
    check_pool_eligibility,
    prepare_experiment_records,
)

WSOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


def _exact_measurement(**overrides):
    """A fully EXACT-eligible synthetic measurement (PumpSwap JOB-like),
    so that scope — not measurement quality — decides admission.
    Synthetic by construction; represents no real pool."""
    base = {
        "pool": POOL,
        "token_mint": TOKEN,
        "horizon_iso": "2026-10-28T19:13:28Z",
        "boundary_tx_hash": "sigboundary",
        "boundary_block_timestamp": "2026-10-28T19:13:28Z",
        "boundary_seconds_before_t": 0,
        "signature": "sigboundary",
        "slot": 462590060,
        "block_time": 1793214724,
        "sol_vault": {"address": SOL_VAULT, "mint": WSOL_MINT,
                      "owner": POOL, "ui_amount": "637.50603826",
                      "decimals": 9},
        "token_vault": {"address": TOK_VAULT, "mint": TOKEN,
                        "owner": POOL, "ui_amount": "28445069.730258",
                        "decimals": 6},
        "sol_usd": "65043.00",
        "token_usd": "66290.00",
        "boundary_liquidity_usd": "131333.00",
        "side_gap_pct": "0.95",
        "data_quality": "ok",
        "intervening_check_performed": True,
        "intervening_check_partial": False,
        "intervening_lp_events": 0,
        "intervening_events": [{"kind": "trade"}],
        "walk_complete": True,
        "deposit_detection_verified": True,
        "boundary_verified_onchain_last": True,
        "vault_identification_method": "owner_mint",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "valuation_source": "boundary_trade",
        "expected_decimals": {"sol": 9, "token": 6},
        "pool_program": "pumpswap",
        "quote_asset": "SOL",
        "boundary_trade": BoundaryTrade(
            signature="sigboundary",
            block_timestamp="2026-10-28T19:13:28Z", slot=462590060,
            price_from_in_usd=Decimal("0.002330461028255312"),
            price_to_in_usd=Decimal("102.026699113401249"),
            pool=POOL, horizon_iso="2026-10-28T19:13:28Z").to_dict(),
    }
    base.update(overrides)
    return base


# Program inputs: (label, pool_program value, quote_asset, reason code).
OUT_OF_SCOPE_PROGRAMS = [
    ("launchlab", "raydium_launchlab", "SOL", "unsupported_pool_program"),
    ("launchlab-alias", "launchlab", "SOL", "unsupported_pool_program"),
    ("bonding-curve", "pumpfun_bonding_curve", "SOL",
     "unsupported_pool_program"),
    ("bonding-curve-alias", "pumpfun", "SOL", "unsupported_pool_program"),
    ("meteora-usdc-quote", "meteora", "USDC", "unsupported_pool_program"),
    ("cpmm", "raydium_cpmm", "SOL", "unsupported_pool_program"),
    ("clmm", "raydium_clmm", "SOL", "unsupported_pool_program"),
]


@pytest.mark.parametrize("label,program,quote,reason",
                         OUT_OF_SCOPE_PROGRAMS)
def test_out_of_scope_program_rejected_with_explicit_reason(
        label, program, quote, reason):
    """Each out-of-scope program is rejected with an explicit reason
    code — even when the measurement itself would classify EXACT.
    Scope is decided before any measurement is trusted."""
    measurement = _exact_measurement(pool_program=program, quote_asset=quote)
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is False
    assert reason in decision.reasons
    report = admit_observations([measurement])
    assert report.counts["admitted_exact"] == 0
    assert report.counts["not_admitted"] == 1
    rejected = report.not_admitted[0]
    assert rejected["pool"] == POOL
    assert reason in rejected["reasons"]
    # Identified, never measured: the rejection carries no liquidity
    # value and no classification that could be read as a measurement.
    assert "boundary_liquidity_usd" not in rejected
    assert "classification" not in rejected


def test_meteora_sol_quote_still_rejected_program_not_quote():
    # Meteora is out of scope as a program, not only as USDC-quote.
    measurement = _exact_measurement(pool_program="meteora",
                                     quote_asset="SOL")
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is False
    assert "unsupported_pool_program" in decision.reasons


def test_supported_program_non_sol_quote_rejected():
    measurement = _exact_measurement(pool_program="pumpswap",
                                     quote_asset="USDC")
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is False
    assert "unsupported_quote_asset" in decision.reasons


def test_launchlab_derived_from_vault_program_id_rejected():
    measurement = _exact_measurement()
    del measurement["pool_program"]
    del measurement["quote_asset"]
    measurement["vault_evidence"] = {
        "pool_instructions": [LAUNCHLAB_PROGRAM_ID]}
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is False
    assert "unsupported_pool_program" in decision.reasons
    assert decision.program == "raydium_launchlab"


def test_unknown_program_id_in_vault_evidence_is_not_established():
    # A program id the gate does not know is never assumed supported.
    # (CPMM/CLMM have no verified program id in evidence — D-14.)
    measurement = _exact_measurement()
    del measurement["pool_program"]
    del measurement["quote_asset"]
    measurement["vault_evidence"] = {
        "pool_instructions": ["CpMM111111111111111111111111111111111111111"]}
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is False
    assert "pool_program_not_established" in decision.reasons


def test_bare_raydium_is_ambiguous_and_rejected():
    # "raydium" spans AMM V4 / LaunchLab / CPMM / CLMM: ambiguity
    # fails closed rather than guessing a supported program.
    measurement = _exact_measurement(pool_program="raydium")
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is False
    assert "pool_program_not_established" in decision.reasons


def test_mixed_batch_every_input_accounted_exactly_once():
    """A batch holding all five out-of-scope types plus in-scope
    measurements: every input lands in exactly one bucket, nothing
    is silently dropped, and no out-of-scope pool is admitted or
    opt-in included."""
    batch = []
    for label, program, quote, _reason in OUT_OF_SCOPE_PROGRAMS:
        batch.append(_exact_measurement(
            pool=f"pool-{label}", pool_program=program, quote_asset=quote))
    # In-scope but APPROXIMATE (no intervening check attested).
    batch.append(_exact_measurement(
        pool="pool-approx", intervening_check_performed=False))
    # In-scope EXACT-shaped but missing its D-18 boundary Trade.
    no_trade = _exact_measurement(pool="pool-no-trade")
    del no_trade["boundary_trade"]
    batch.append(no_trade)

    report = admit_observations(batch)
    counts = report.counts
    assert counts["total"] == len(batch) == 9
    assert counts["admitted_exact"] == 0
    assert counts["included_non_exact"] == 0
    assert counts["not_admitted"] == 9
    seen = [entry["pool"] for entry in report.not_admitted]
    assert sorted(seen) == sorted(
        [f"pool-{label}" for label, _, _, _ in OUT_OF_SCOPE_PROGRAMS]
        + ["pool-approx", "pool-no-trade"])
    reasons = {entry["pool"]: entry["reasons"]
               for entry in report.not_admitted}
    for label, _, _, _ in OUT_OF_SCOPE_PROGRAMS:
        assert "unsupported_pool_program" in reasons[f"pool-{label}"]
    assert "non_exact_excluded_by_default" in reasons["pool-approx"]
    assert "missing_boundary_trade_record" in reasons["pool-no-trade"]


def test_loud_opt_in_never_admits_out_of_scope_pools():
    """The non-EXACT opt-in only affects in-scope measurements; an
    out-of-scope pool stays rejected under every opt-in."""
    batch = [
        _exact_measurement(pool="pool-launchlab",
                           pool_program="raydium_launchlab"),
        _exact_measurement(pool="pool-approx",
                           intervening_check_performed=False),
    ]
    report = admit_observations(batch, include_non_exact=True,
                                non_exact_reason="sensitivity analysis only")
    assert report.counts["admitted_exact"] == 0
    assert report.counts["included_non_exact"] == 1
    assert report.included_non_exact[0]["pool"] == "pool-approx"
    assert report.counts["not_admitted"] == 1
    assert report.not_admitted[0]["pool"] == "pool-launchlab"
    assert "unsupported_pool_program" in report.not_admitted[0]["reasons"]


def test_opt_in_without_reason_refuses_loudly():
    with pytest.raises(EligibilityError, match="non-empty"):
        admit_observations([_exact_measurement()],
                           include_non_exact=True, non_exact_reason="  ")


def test_in_scope_exact_measurement_admitted_as_positive_control():
    """The gate is a scope filter, not a blanket refusal: a fully
    attested in-scope EXACT measurement with its boundary Trade is
    admitted, stamped with program, quote and scope decision."""
    report = admit_observations([_exact_measurement()])
    assert report.counts == {"admitted_exact": 1, "included_non_exact": 0,
                             "not_admitted": 0, "total": 1}
    admitted = report.admitted[0]
    assert admitted["classification"] == "EXACT"
    assert admitted["eligibility"]["program"] == "pumpswap"
    assert admitted["eligibility"]["quote_asset"] == "SOL"
    assert admitted["eligibility"]["scope_decision"] == "D-19"
    assert admitted["classification_version"] == "2026-12-03.3"


def test_prepare_experiment_records_returns_only_exact():
    records, report = prepare_experiment_records(
        [_exact_measurement(),
         _exact_measurement(pool="pool-launchlab",
                            pool_program="raydium_launchlab")])
    assert len(records) == 1
    assert records[0]["pool"] == POOL
    assert report.counts["not_admitted"] == 1


def test_explicit_vs_derived_program_conflict_rejected():
    measurement = _exact_measurement(pool_program="pumpswap")
    measurement["vault_evidence"] = {
        "pool_instructions": [RAYDIUM_AMM_V4_PROGRAM_ID]}
    # Explicit pumpswap vs derived raydium_amm_v4: the gate never
    # guesses which is right.
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is False
    assert "program_conflict" in decision.reasons


def test_derived_program_from_vault_evidence_admits_in_scope():
    measurement = _exact_measurement()
    del measurement["pool_program"]
    del measurement["quote_asset"]
    measurement["vault_evidence"] = {
        "pool_instructions": [PUMPSWAP_PROGRAM_ID]}
    decision = check_pool_eligibility(measurement)
    assert decision.eligible is True
    assert decision.program == "pumpswap"
    assert decision.program_source == "derived"
