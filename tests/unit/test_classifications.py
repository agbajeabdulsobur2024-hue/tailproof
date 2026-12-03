"""Unit tests for measurement classifications — SYNTHETIC fixtures only.

These prove the classifier runs and its rules behave as documented in
``src/tailproof/liquidity/classifications.py`` and ``docs/DECISIONS.md``
D-15. They are NOT historical validation: the fixtures are invented
measurements shaped like real ``RouteCResult.to_dict()`` output.
Historical-evidence tests live in
``tests/integration/test_classifications_evidence.py``.

Covered (task list): multi-hop Raydium transactions, multiple pools
in one transaction, versioned transactions + address lookup tables,
incorrect vault selection, token mint mismatches, vault ownership
mismatches, LP deposits/withdrawals between boundary trade and T,
missing transaction data, duplicate trades, timestamp boundaries,
token decimal handling, price valuation failures, and the three
classifications (EXACT / APPROXIMATE / UNAVAILABLE) including
boundary cases (side gap exactly 2%, staleness exactly 300 s).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tailproof.liquidity.classifications import (
    CLASSIFICATION_VERSION,
    Classification,
    aggregate_measurements,
    attach_classification,
    classify_measurement,
    require_exact,
)
from tailproof.liquidity.route_c import RAYDIUM_AMM_V4_AUTHORITY, WSOL_MINT

TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL_PUMP = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
POOL_RAY = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
OTHER_SOL_VAULT = "8mXxnbZGq9zLqqbS925fgnBhtDGArqBkPnq2zL11LziN"
OTHER_POOL = "OtherPool1111111111111111111111111111111111111"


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

    Vaults identified by owner+mint (exactly one of each), boundary
    verified as the on-chain-last vault transaction <= T, intervening
    activity checked with zero LP events, sides reconcile (gap
    0.95%), valuation from the boundary trade's own prices.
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
        # Evidence fields (see classifications.py input contract).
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


def _reasons(measurement):
    return classify_measurement(measurement).reasons


# -- EXACT baseline ---------------------------------------------------------

def test_exact_pumpswap_baseline():
    result = classify_measurement(_measurement())
    assert result.classification is Classification.EXACT
    assert result.reasons == []
    assert result.detail.startswith("EXACT")


def test_exact_raydium_authority_owned_vaults():
    m = _measurement(
        pool=POOL_RAY,
        sol_vault=_vault(SOL_VAULT, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY),
        token_vault=_vault(
            TOK_VAULT, TOKEN, RAYDIUM_AMM_V4_AUTHORITY,
            ui_amount="28445069.730258", decimals=6,
        ),
    )
    assert classify_measurement(m).classification is Classification.EXACT


def test_exact_valuation_uncertainty_is_half_side_gap():
    result = classify_measurement(_measurement())
    # Total 131,333 * 0.95% / 2 = ~623.83.
    assert result.valuation_uncertainty_usd == pytest.approx(
        Decimal("623.83"), rel=Decimal("0.01")
    )


# -- multi-hop Raydium transactions + multiple pools in one tx --------------

def test_multihop_resolved_by_address_is_exact_eligible():
    """A multi-hop Jupiter route through two Raydium pools is
    measurable when the vaults are resolved BY ADDRESS: the tx
    touches two pools, but this pool's vaults are identified exactly."""
    m = _measurement(
        pool=POOL_RAY,
        sol_vault=_vault(SOL_VAULT, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY),
        token_vault=_vault(
            TOK_VAULT, TOKEN, RAYDIUM_AMM_V4_AUTHORITY,
            ui_amount="28445069.730258", decimals=6,
        ),
        multi_hop=True,
        pools_in_transaction=2,
        vault_identification_method="address",
        expected_sol_vault=SOL_VAULT,
        expected_token_vault=TOK_VAULT,
    )
    assert classify_measurement(m).classification is Classification.EXACT


def test_multihop_resolved_by_owner_mint_only_is_unavailable():
    """Owner+mint matching cannot disambiguate a multi-hop tx: the
    Raydium authority owns BOTH pools' WSOL vaults (VERIFIED on the
    real ACT multi-hop tx — two authority-owned WSOL balances)."""
    m = _measurement(
        pool=POOL_RAY,
        multi_hop=True,
        pools_in_transaction=2,
        vault_identification_method="owner_mint",
        vault_candidates_sol=2,
        vault_candidates_token=1,
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "ambiguous_vault_selection" in result.reasons


def test_multihop_ambiguous_candidate_counts_unavailable():
    m = _measurement(
        multi_hop=True,
        vault_identification_method="address",
        vault_candidates_sol=2,
        vault_candidates_token=1,
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "ambiguous_vault_selection" in result.reasons


def test_multiple_pools_in_one_tx_wrong_pool_vault_unavailable():
    """Two pools in one tx + address resolution pointing at the OTHER
    pool's vault: the expected-vault comparison catches it."""
    m = _measurement(
        multi_hop=True,
        pools_in_transaction=2,
        vault_identification_method="address",
        expected_sol_vault=OTHER_SOL_VAULT,
        expected_token_vault=TOK_VAULT,
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_address_mismatch" in result.reasons


# -- versioned transactions + address lookup tables -------------------------

def test_versioned_tx_with_lookup_tables_exact():
    """A versioned (v0) transaction whose vault accounts come from
    address lookup tables is EXACT-eligible: ALT use does not
    downgrade a measurement by itself — the resolved addresses are
    what matters."""
    m = _measurement(
        transaction_version=0,
        address_lookup_tables_used=True,
    )
    assert classify_measurement(m).classification is Classification.EXACT


def test_versioned_tx_unresolved_vault_address_unavailable():
    """An account index that cannot be resolved (e.g. into an
    unresolvable lookup table) leaves a vault address empty: the
    measurement cannot be checked against the pool."""
    m = _measurement(
        transaction_version=0,
        address_lookup_tables_used=True,
        vault_address_resolved=False,
        sol_vault=_vault("", WSOL_MINT, POOL_PUMP),
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_address_unresolved" in result.reasons


# -- incorrect vault selection / mint / ownership ---------------------------

def test_incorrect_vault_selection_expected_address_mismatch():
    m = _measurement(expected_sol_vault=OTHER_SOL_VAULT)
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_address_mismatch" in result.reasons


def test_incorrect_token_vault_selection_mismatch():
    m = _measurement(expected_token_vault=OTHER_SOL_VAULT)
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_address_mismatch" in result.reasons


def test_token_mint_mismatch_unavailable():
    m = _measurement(
        token_vault=_vault(
            TOK_VAULT, "OtherMint11111111111111111111111111111111",
            POOL_PUMP, ui_amount="28445069.730258", decimals=6,
        ),
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_mint_mismatch" in result.reasons


def test_sol_vault_mint_mismatch_unavailable():
    m = _measurement(
        sol_vault=_vault(SOL_VAULT, TOKEN, POOL_PUMP),
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_mint_mismatch" in result.reasons


def test_vault_ownership_mismatch_unavailable():
    """A balance owned by an unrelated account is not this pool's
    vault, even if the mint matches."""
    m = _measurement(
        sol_vault=_vault(SOL_VAULT, WSOL_MINT, "somebodyelse"),
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_ownership_mismatch" in result.reasons


# -- LP deposits / withdrawals between boundary trade and T -----------------

def test_lp_deposit_between_boundary_and_T_unavailable():
    m = _measurement(intervening_lp_events=1)
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "intervening_lp_event" in result.reasons


def test_lp_withdrawal_event_in_list_unavailable():
    m = _measurement(
        intervening_lp_events=1,
        intervening_events=[{"kind": "trade"}, {"kind": "withdrawal"}],
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "intervening_lp_event" in result.reasons


def test_lp_add_liquidity_kind_unavailable():
    m = _measurement(
        intervening_lp_events=1,
        intervening_events=[{"kind": "add_liquidity"}],
    )
    assert classify_measurement(m).classification is Classification.UNAVAILABLE


def test_unexplained_intervening_change_unavailable():
    m = _measurement(
        intervening_unexplained=1,
        intervening_events=[{"kind": "unknown"}],
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "unexplained_intervening_change" in result.reasons


def test_intervening_trades_failed_and_zero_delta_are_explained():
    """Trades, failed transactions and zero-delta reads between the
    boundary and T are explained intervening activity: they do not
    downgrade an otherwise EXACT measurement."""
    m = _measurement(
        intervening_events=[
            {"kind": "trade"},
            {"kind": "failed"},
            {"kind": "zero_delta"},
        ],
    )
    assert classify_measurement(m).classification is Classification.EXACT


# -- missing transaction data ------------------------------------------------

def test_missing_boundary_trade_unavailable():
    m = _measurement(boundary_tx_hash="", signature="")
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "missing_boundary_trade" in result.reasons


def test_measurement_error_recorded_instead_of_value_unavailable():
    m = _measurement(
        measurement_error="no trades in [2026-10-27T19:13, 2026-10-28T19:13:28Z)",
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "measurement_failed" in result.reasons


def test_null_transaction_unavailable():
    m = _measurement(raw_transaction={}, transaction_present=False)
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "missing_transaction_data" in result.reasons


def test_missing_vault_evidence_unavailable():
    m = _measurement()
    del m["sol_vault"]
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "missing_vault_evidence" in result.reasons


def test_missing_vault_balance_unavailable():
    m = _measurement(
        sol_vault=_vault(SOL_VAULT, WSOL_MINT, POOL_PUMP, ui_amount=None),
    )
    # ui_amount=None is recorded as missing, never as zero.
    m["sol_vault"]["ui_amount"] = None
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "missing_vault_evidence" in result.reasons


def test_non_dict_measurement_unavailable():
    result = classify_measurement(None)  # type: ignore[arg-type]
    assert result.classification is Classification.UNAVAILABLE


# -- duplicate trades ---------------------------------------------------------

def test_duplicate_boundary_trade_approximate():
    m = _measurement(
        duplicate_boundary_trade=True,
        boundary_verified_onchain_last=None,
    )
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "duplicate_boundary_trade" in result.reasons


def test_duplicate_boundary_trade_resolved_onchain_is_exact():
    """Duplicate CoinGecko records for the boundary trade are
    immaterial once on-chain order (slot + tx index) identifies the
    boundary transaction."""
    m = _measurement(duplicate_boundary_trade=True)
    assert classify_measurement(m).classification is Classification.EXACT


# -- timestamp boundaries ------------------------------------------------------

def test_timestamp_boundary_exactly_at_T_exact():
    m = _measurement(boundary_seconds_before_t=0)
    assert classify_measurement(m).classification is Classification.EXACT


def test_timestamp_T_on_minute_boundary_exact():
    """T exactly on a minute boundary (no partial-minute tail) is the
    same case as seconds_before_t == 0."""
    m = _measurement(
        horizon_iso="2026-10-28T19:13:00Z",
        boundary_block_timestamp="2026-10-28T19:13:00Z",
        boundary_seconds_before_t=0,
    )
    assert classify_measurement(m).classification is Classification.EXACT


def test_stale_boundary_unverified_is_approximate():
    m = _measurement(
        boundary_seconds_before_t=684,
        boundary_verified_onchain_last=None,
        data_quality="stale_boundary",
    )
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "stale_boundary" in result.reasons


def test_stale_boundary_verified_onchain_last_is_exact():
    """A boundary 684 s before T is still EXACT when the vault walk
    verifies it is the on-chain-last vault transaction <= T: no vault
    transaction after the boundary means the balances at the boundary
    equal the balances at T."""
    m = _measurement(
        boundary_seconds_before_t=684,
        data_quality="stale_boundary",
    )
    assert classify_measurement(m).classification is Classification.EXACT


def test_stale_boundary_exactly_300s_is_not_stale():
    """Boundary case: the stale threshold is > 300 s, so exactly
    300 s is not stale."""
    m = _measurement(
        boundary_seconds_before_t=300,
        boundary_verified_onchain_last=None,
        data_quality="ok",
    )
    result = classify_measurement(m)
    assert "stale_boundary" not in result.reasons
    assert result.classification is Classification.EXACT


def test_stale_boundary_301s_is_stale():
    m = _measurement(
        boundary_seconds_before_t=301,
        boundary_verified_onchain_last=None,
        data_quality="ok",
    )
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "stale_boundary" in result.reasons


# -- token decimal handling -----------------------------------------------------

def test_token_decimals_mismatch_unavailable():
    m = _measurement(
        token_vault=_vault(
            TOK_VAULT, TOKEN, POOL_PUMP,
            ui_amount="28445069.730258", decimals=9,
        ),
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_decimals_mismatch" in result.reasons


def test_sol_decimals_mismatch_unavailable():
    m = _measurement(
        sol_vault=_vault(SOL_VAULT, WSOL_MINT, POOL_PUMP, decimals=6),
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_decimals_mismatch" in result.reasons


def test_zero_decimal_token_is_valid():
    """A token with 0 decimals is legitimate (decimals=0, not
    missing) and classifies EXACT when everything else holds."""
    m = _measurement(
        token_vault=_vault(
            TOK_VAULT, TOKEN, POOL_PUMP,
            ui_amount="28445069", decimals=0,
        ),
        expected_decimals={"sol": 9, "token": 0},
    )
    assert classify_measurement(m).classification is Classification.EXACT


# -- price valuation failures ----------------------------------------------------

def test_price_valuation_missing_unavailable():
    m = _measurement(sol_usd=None)
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "price_valuation_failed" in result.reasons


def test_price_valuation_flagged_missing_unavailable():
    m = _measurement(prices_missing=True)
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "price_valuation_failed" in result.reasons


def test_valuation_source_other_than_boundary_trade_approximate():
    """Pricing the vaults with prices from any time other than the
    boundary trade is at most an approximation (accuracy
    investigation §6: what would make the valuation indefensible)."""
    m = _measurement(valuation_source="second_trade")
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "valuation_source_not_boundary_trade" in result.reasons


def test_valuation_source_missing_unavailable():
    m = _measurement(valuation_source="missing")
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "price_valuation_failed" in result.reasons


def test_side_gap_exactly_2_pct_is_exact():
    """Boundary case: the EXACT side-gap threshold is <= 2%."""
    m = _measurement(side_gap_pct="2")
    assert classify_measurement(m).classification is Classification.EXACT


def test_side_gap_just_over_2_pct_is_approximate():
    m = _measurement(side_gap_pct="2.01")
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "large_side_gap" in result.reasons


def test_side_gap_missing_unavailable():
    m = _measurement()
    del m["side_gap_pct"]
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "side_gap_unavailable" in result.reasons


# -- same-second ordering / boundary known not last ------------------------------

def test_same_second_ambiguity_bounded_is_approximate():
    """The ACT case in miniature: two trades share a second and
    on-chain order disagrees with CoinGecko page order, but the
    error on the total is bounded (~$3)."""
    m = _measurement(
        same_second_ambiguity=True,
        boundary_verified_onchain_last=False,
        ordering_error_bound_usd="3.00",
    )
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "same_second_ordering_ambiguity" in result.reasons
    assert result.ordering_error_bound_usd == Decimal("3.00")


def test_same_second_ambiguity_unbounded_is_unavailable():
    m = _measurement(
        same_second_ambiguity=True,
        boundary_verified_onchain_last=False,
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "same_second_ordering_unbounded" in result.reasons


def test_boundary_known_not_last_bounded_is_approximate():
    m = _measurement(
        boundary_verified_onchain_last=False,
        boundary_known_not_last=True,
        ordering_error_bound_usd="229.00",
    )
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "boundary_known_not_last" in result.reasons


def test_boundary_known_not_last_unbounded_is_unavailable():
    m = _measurement(
        boundary_verified_onchain_last=False,
        boundary_known_not_last=True,
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "boundary_known_not_last_unbounded" in result.reasons


# -- intervening activity unchecked (the pre-investigation state) ---------------

def test_intervening_activity_unchecked_is_approximate():
    """Every Route C result before the accuracy investigation carried
    the 'NOT proven exact' limitation with no intervening check: a
    defensible estimate, never EXACT, with the LP-event risk
    explicitly unbounded."""
    m = _measurement()
    for key in (
        "intervening_check_performed",
        "intervening_lp_events",
        "intervening_events",
        "boundary_verified_onchain_last",
    ):
        del m[key]
    m["limitation"] = (
        "Boundary-trade balance: liquidity seconds before T, NOT proven "
        "exact L(T). An intervening deposit/withdrawal between the "
        "boundary trade and T would change it; that check has not been done."
    )
    result = classify_measurement(m)
    assert result.classification is Classification.APPROXIMATE
    assert "intervening_activity_unchecked" in result.reasons
    assert "lp_event_risk_unbounded" in result.reasons


# -- track (a) return contract: nested vault_evidence -----------------------
# Track (a)'s VaultIdentification, as serialised by
# RouteCResult.to_dict(): method "instruction_layout" | "owner_unique",
# candidate_*_vaults lists (pre-resolution), checks dict, and
# pool_instructions. Read from route_c.py + multihop_diagnosis.md
# (commit f4a3d6a); track (a)'s implementation was uncommitted when
# these tests were written, so the shape is pinned here and must be
# re-verified at synthesis if track (a) renames fields.

def _vault_evidence(*, method, sol_cands, tok_cands, checks=None):
    return {
        "pool": POOL_PUMP,
        "token_mint": TOKEN,
        "method": method,
        "sol_vault": _vault(SOL_VAULT, WSOL_MINT, POOL_PUMP),
        "token_vault": _vault(
            TOK_VAULT, TOKEN, POOL_PUMP,
            ui_amount="28445069.730258", decimals=6,
        ),
        "pool_instructions": ["675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"],
        "candidate_sol_vaults": sol_cands,
        "candidate_token_vaults": tok_cands,
        "checks": checks if checks is not None else {
            "sol_owner_ok": True, "sol_mint_ok": True,
            "token_owner_ok": True, "token_mint_ok": True,
            "layout_vaults_agree": True, "balances_reconciled": True,
        },
    }


def test_nested_vault_evidence_instruction_layout_multihop_exact():
    """Track (a) contract: method instruction_layout with TWO
    pre-resolution SOL candidates (the multi-hop case) is EXACT —
    the candidates were resolved by instruction, and the count
    records the pre-resolution ambiguity, not a failure."""
    m = _measurement(
        vault_evidence=_vault_evidence(
            method="instruction_layout",
            sol_cands=[SOL_VAULT, OTHER_SOL_VAULT],
            tok_cands=[TOK_VAULT],
        ),
        multi_hop=True,
        pools_in_transaction=2,
    )
    # Drop the flat fields so only the nested shape is exercised.
    for key in ("vault_identification_method", "vault_candidates_sol",
                "vault_candidates_token"):
        del m[key]
    assert classify_measurement(m).classification is Classification.EXACT


def test_nested_vault_evidence_owner_unique_ambiguous_unavailable():
    """Track (a) contract: method owner_unique with two
    pre-resolution SOL candidates is UNAVAILABLE — owner+mint did
    not resolve the ambiguity."""
    m = _measurement(
        vault_evidence=_vault_evidence(
            method="owner_unique",
            sol_cands=[SOL_VAULT, OTHER_SOL_VAULT],
            tok_cands=[TOK_VAULT],
        ),
        multi_hop=True,
    )
    for key in ("vault_identification_method", "vault_candidates_sol",
                "vault_candidates_token"):
        del m[key]
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "ambiguous_vault_selection" in result.reasons


def test_nested_vault_evidence_failed_check_unavailable():
    """Track (a) contract: a returned VaultIdentification never
    carries a failed check — a False check in a presented dict is
    contradictory evidence."""
    m = _measurement(
        vault_evidence=_vault_evidence(
            method="instruction_layout",
            sol_cands=[SOL_VAULT],
            tok_cands=[TOK_VAULT],
            checks={"sol_owner_ok": True, "sol_mint_ok": False,
                    "token_owner_ok": True, "token_mint_ok": True,
                    "layout_vaults_agree": True,
                    "balances_reconciled": True},
        ),
    )
    for key in ("vault_identification_method", "vault_candidates_sol",
                "vault_candidates_token"):
        del m[key]
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "vault_verification_check_failed" in result.reasons


def test_method_name_owner_unique_multihop_unavailable():
    m = _measurement(
        multi_hop=True,
        vault_identification_method="owner_unique",
        vault_candidates_sol=2,
    )
    result = classify_measurement(m)
    assert result.classification is Classification.UNAVAILABLE
    assert "ambiguous_vault_selection" in result.reasons


def test_method_name_instruction_layout_multihop_exact():
    m = _measurement(
        multi_hop=True,
        pools_in_transaction=2,
        vault_identification_method="instruction_layout",
        vault_candidates_sol=1,
        expected_sol_vault=SOL_VAULT,
        expected_token_vault=TOK_VAULT,
    )
    assert classify_measurement(m).classification is Classification.EXACT


# -- attach_classification / require_exact ---------------------------------------

def test_attach_classification_carries_classification_on_every_measurement():
    m = _measurement()
    out = attach_classification(m)
    assert out["classification"] == "EXACT"
    assert out["classification_reasons"] == []
    assert out["classification_version"] == CLASSIFICATION_VERSION
    assert "EXACT" in out["classification_detail"]
    assert out["valuation_uncertainty_usd"] is not None
    # The input is not mutated.
    assert "classification" not in m


def test_attach_classification_approximate_carries_reasons():
    m = _measurement(same_second_ambiguity=True,
                     boundary_verified_onchain_last=False,
                     ordering_error_bound_usd="3.00")
    out = attach_classification(m)
    assert out["classification"] == "APPROXIMATE"
    assert out["classification_reasons"] == ["same_second_ordering_ambiguity"]
    assert out["ordering_error_bound_usd"] == "3.00"


def test_require_exact_passes_exact_and_raises_otherwise():
    assert require_exact(_measurement())["pool"] == POOL_PUMP
    approx = _measurement(same_second_ambiguity=True,
                          boundary_verified_onchain_last=False,
                          ordering_error_bound_usd="3.00")
    with pytest.raises(ValueError, match="APPROXIMATE, not EXACT"):
        require_exact(approx)
    missing = _measurement(boundary_tx_hash="", signature="")
    with pytest.raises(ValueError, match="UNAVAILABLE, not EXACT"):
        require_exact(missing)


# -- aggregation guard -------------------------------------------------------------

def test_aggregate_default_excludes_non_exact_from_total():
    exact = attach_classification(_measurement())
    approx = attach_classification(
        _measurement(same_second_ambiguity=True,
                     boundary_verified_onchain_last=False,
                     ordering_error_bound_usd="3.00")
    )
    unavail = attach_classification(
        _measurement(intervening_lp_events=1)
    )
    agg = aggregate_measurements([exact, approx, unavail])
    assert agg["count_exact"] == 1
    assert agg["count_approximate"] == 1
    assert agg["count_unavailable"] == 1
    # Headline total covers the EXACT measurement only.
    assert agg["exact_total_usd"] == "131333.00"
    assert agg["non_exact_included"] is False
    assert len(agg["excluded_non_exact"]) == 2
    assert agg["included_non_exact"] == []
    assert "total_including_non_exact_usd" not in agg


def test_aggregate_opt_in_without_reason_refuses():
    exact = attach_classification(_measurement())
    approx = attach_classification(
        _measurement(same_second_ambiguity=True,
                     boundary_verified_onchain_last=False,
                     ordering_error_bound_usd="3.00")
    )
    with pytest.raises(ValueError, match="non-empty non_exact_reason"):
        aggregate_measurements([exact, approx], include_non_exact=True)
    with pytest.raises(ValueError, match="non-empty non_exact_reason"):
        aggregate_measurements(
            [exact, approx], include_non_exact=True, non_exact_reason="   "
        )


def test_aggregate_opt_in_is_loud_and_keeps_totals_separate():
    exact = attach_classification(_measurement())
    approx = attach_classification(
        _measurement(same_second_ambiguity=True,
                     boundary_verified_onchain_last=False,
                     ordering_error_bound_usd="3.00")
    )
    agg = aggregate_measurements(
        [exact, approx],
        include_non_exact=True,
        non_exact_reason="sensitivity check only; not for the headline result",
    )
    assert agg["non_exact_included"] is True
    assert agg["non_exact_reason"].startswith("sensitivity check")
    # Headline total STILL covers EXACT only.
    assert agg["exact_total_usd"] == "131333.00"
    # The blended figure is separately labelled, never the headline.
    assert agg["total_including_non_exact_usd"] == "262666.00"
    assert len(agg["included_non_exact"]) == 1
    assert agg["excluded_non_exact"] == []
    assert any("NON-EXACT MEASUREMENTS INCLUDED" in w for w in agg["warnings"])


def test_aggregate_classifies_unclassified_measurements_on_the_fly():
    # No classification field: classified here, flagged loudly, never
    # assumed EXACT.
    raw = _measurement()
    agg = aggregate_measurements([raw])
    assert agg["count_exact"] == 1
    assert any("classified on the fly" in w for w in agg["warnings"])


def test_aggregate_non_dict_measurement_is_unavailable():
    agg = aggregate_measurements([None])  # type: ignore[list-item]
    assert agg["count_unavailable"] == 1
    assert agg["count_exact"] == 0


def test_aggregate_empty_list_is_zero_not_missing():
    agg = aggregate_measurements([])
    assert agg["count_exact"] == 0
    assert agg["exact_total_usd"] == "0"
    assert agg["excluded_non_exact"] == []
