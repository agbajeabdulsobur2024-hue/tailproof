"""Integration tests for the classification reconciliation (D-20) —
HISTORICAL EVIDENCE (offline, no network).

These replay the saved evidence to reproduce the CORRECTED 15-pool
table from ``research/signal_a/classification_reconciliation.md``
(3 Dec 2026), instead of the delivery report §6 table (8 EXACT / 3
APPROXIMATE / 4 UNAVAILABLE). The D-20 corrected tally was **7 EXACT / 4
APPROXIMATE / 4 UNAVAILABLE**: A1 CLAUDIA moves EXACT → APPROXIMATE
because its side gap is 2.539%, above the 2% EXACT limit in D-15.
Under rules v2026-12-03.3 (D-21) the tally is **0 EXACT / 11
APPROXIMATE / 4 UNAVAILABLE**: the 7 former EXACTs become
APPROXIMATE because no real pool carries the walk-completeness or
deposit-detection attestations the new gates require. The values
are unchanged — only the labels moved. Everything else in the
table is confirmed against the records.

Construction rules (no record is rewritten; every value below is
read from a saved evidence file, with the source named):

- Originals, CORRECTED version: corrected totals from
  ``evidence/route_c_accuracy_20261202/SUMMARY.json`` (asserted
  equal to the hardcoded values at test time) and corrected side
  gaps from the accuracy investigation §0/§6; vaults are the
  RECORDED boundary vaults (the corrected boundary transactions'
  post-balances are saved only for ACT/Pnut — see the reconciliation
  report; the classification depends on the vaults' presence, mint
  and owner, not their values). Evidence fields are the
  investigation's findings: intervening walk run, zero LP events,
  boundary verified on-chain-last (ACT excepted: same-second
  ambiguity, ~$3 bound). This follows the construction in
  ``test_classifications_evidence.py`` EXCEPT for one deliberate
  difference: the boundary hash here is the TRUE corrected
  boundary transaction (investigation §2), not the recorded one,
  because the corrected measurement is a different record from
  the recorded one — that difference is what test (iii) pins.
- New pools, measured version: the ``*_routec.json`` dict plus the
  intervening evidence from ``*_investigation.json`` (vault-walk
  summary: trade-shaped / LP-like / zero / failed counts;
  same-second newer trade-shaped count). ``boundary_verified_
  onchain_last=True`` is asserted only where the walk found zero
  trade-shaped in-window txs AND zero trade-shaped same-second
  newer txs. A2's walk is the weakest in the sample (5 full pages,
  5,000 signatures, no saved signature pages — see the
  reconciliation report §5.4); under rules v2026-12-03.3 its
  verdict is APPROXIMATE (walk completeness + deposit detection
  unattested), with that caveat carried in the report, not hidden
  by the test.
- M3, CORRECTED version: ``M3_correction.json`` (last same-second
  trade is the corrected boundary; corrected balances equal that
  trade's post-balances exactly). Corrected side gap is recomputed
  from the correction file's USD values (3.43%).
- I5, CORRECTED version: ``I5_correction.json`` (the LP-remove
  transaction's post-balances are the corrected measurement; the
  remove tx is the record's boundary). The post-remove walk was
  TARGETED, not exhaustive (103 of 16,695 in-window signatures
  classified), so ``intervening_check_partial=True``; on-chain-last
  is NOT verified (later vault txs exist — the newest before T only
  bounds them to within dust). Corrected side gap is recomputed
  from the correction file's USD values (52.91% — a dust-scale
  artifact; the value is ~$0 either way).
- L1/L2/I4: the queued re-measurement
  (``remeasure_L1_L2_I4_20261203T041500Z.json``) REFUSED all three
  under the fixed vault code → UNAVAILABLE. X1: the failure record
  (``X1_routec_failure.json``, CoinGecko 400, no boundary trade)
  → UNAVAILABLE.
- Originals, RECORDED version: the saved
  ``evidence/route_c_live_20261202/*.json`` dicts, classified as
  recorded — all APPROXIMATE. These are the delivery §6 sentence's
  referent, and they are DIFFERENT RECORDS from the corrected
  versions above (different boundary transactions, different
  record ids).

Labels: HISTORICAL EVIDENCE for the recorded dicts and for every
value read from a saved file; CONSTRUCTED for the corrected
measurement dicts themselves (no saved corrected RouteCResult
exists for any pool — that absence is itself a reconciliation
finding, D-18).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.liquidity.classifications import (
    Classification,
    attach_classification,
    classification_matches_record,
    classify_measurement,
    record_id_for,
)

REPO = Path(__file__).resolve().parents[2]
LIVE_EVIDENCE = REPO / "evidence" / "route_c_live_20261202"
ACCURACY_EVIDENCE = REPO / "evidence" / "route_c_accuracy_20261202"
VALIDATION_EVIDENCE = REPO / "evidence" / "route_c_validation_20261203"

# Corrected (true) boundary transactions, from the accuracy
# investigation §2 table and the per-pool evidence files
# (ACT_same_slot.json, GROKTIMUS_pagination.json, and the
# intervening_deltas newest entries in <POOL>.json). Unlike the
# construction in test_classifications_evidence.py — which reuses
# the RECORDED boundary hash — this construction uses the true
# corrected boundary hash, because the corrected measurement IS a
# different record from the recorded one (different boundary
# transaction, different record id). That difference is exactly
# what test (iii) pins.
CORRECTED_BOUNDARY_TX = {
    "ACT": (
        "3kBXwsNvfqM8anFsVrwRxA27JZhRGAFxsrKuBbepmZ3HARRLGd7GfgPQGsPbeeP3GkHpJLumLukPuechidSdsPDA",
        "2024-10-20T11:36:39Z",
    ),
    "JOB": (
        "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp",
        "2026-10-28T19:13:28Z",
    ),
    "ABR": (
        "4k9aLRuQckh8YXm5dgpdxs8gxPNiSzKpD2SYP1v2znMPRR7KEqpe7xeBuYaYPfxvhAYRg2irtizkJmuG1Nf4aMpv",
        "2026-11-30T17:24:39Z",
    ),
    "GROKTIMUS": (
        "2k1ppZyT83xr4Bihbc1Do1pYkntv4n5C6ZdR5Tk7EQCCmL9ZeKQK2x3yyPw1PH87afgsJ2qnY4jHTv1Ez4kxD9Va",
        "2026-11-30T22:22:07Z",
    ),
    "Pnut": (
        "3e6oshYGGBtguWFNdPzD5P3pdeaJtKwx136V1CJxd5hZYk2tjauynmcMg6sr4R2g2FHB1eMQYbJWCtiN94QMeEmE",
        "2024-11-01T15:06:47Z",
    ),
}

# Corrected L(T) totals (USD) and corrected side gaps (%), from the
# accuracy investigation §0/§6. Totals are cross-checked against
# SUMMARY.json at test time; gaps are not in SUMMARY.json, so they
# are pinned here with their source.
CORRECTED_ORIGINALS = {
    "ACT": {"total": "749580.66", "side_gap_pct": "0.040", "seconds_before_t": 0},
    "JOB": {"total": "131859.82", "side_gap_pct": "1.450", "seconds_before_t": 0},
    "ABR": {"total": "3802282.52", "side_gap_pct": "0.131", "seconds_before_t": 17},
    "GROKTIMUS": {"total": "84453.72", "side_gap_pct": "1.595", "seconds_before_t": 0},
    "Pnut": {"total": "93302.44", "side_gap_pct": "0.118", "seconds_before_t": 0},
}


def _load_live(name):
    return json.loads((LIVE_EVIDENCE / f"{name}.json").read_text())


def _corrected_original(name):
    """CONSTRUCTED corrected measurement for one original pool (see
    module docstring)."""
    recorded = _load_live(name)
    corrected = CORRECTED_ORIGINALS[name]
    total = Decimal(corrected["total"])
    gap = Decimal(corrected["side_gap_pct"])
    sol_usd = total * (Decimal("100") + gap) / Decimal("200")
    token_usd = total * (Decimal("100") - gap) / Decimal("200")
    measurement = {
        "pool": recorded["pool"],
        "token_mint": recorded["token_mint"],
        "horizon_iso": recorded["horizon_iso"],
        "boundary_tx_hash": CORRECTED_BOUNDARY_TX[name][0],
        "boundary_block_timestamp": CORRECTED_BOUNDARY_TX[name][1],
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
        measurement["boundary_verified_onchain_last"] = False
        measurement["same_second_ambiguity"] = True
        measurement["ordering_error_bound_usd"] = "3"
    else:
        measurement["boundary_verified_onchain_last"] = True
    return measurement


def _measured_new_pool(code):
    """CONSTRUCTED measured measurement for one new pool: the saved
    *_routec.json dict plus the intervening evidence from the saved
    *_investigation.json vault-walk summary."""
    routec = json.loads((VALIDATION_EVIDENCE / f"{code}_routec.json").read_text())
    inv = json.loads((VALIDATION_EVIDENCE / f"{code}_investigation.json").read_text())
    walk = inv["vault_walk"]["summary"]
    assert walk["lp_like"] == 0, f"{code}: walk found LP-like txs"
    assert walk["trade_shaped"] == 0, f"{code}: walk found in-window trades"
    assert walk["same_second_trade_shaped"] == 0, f"{code}: same-second trades exist"
    measurement = dict(routec)
    measurement["intervening_check_performed"] = True
    measurement["intervening_lp_events"] = 0
    measurement["intervening_events"] = [
        {"kind": "zero_delta"} for _ in range(min(walk["zero"], 1))
    ] or [{"kind": "failed"}]
    # The boundary is the on-chain-last BALANCE-CHANGING vault tx
    # <= T: zero in-window trades and zero trade-shaped same-second
    # newer txs (the walk's failed/zero-delta txs change no balance).
    measurement["boundary_verified_onchain_last"] = True
    measurement["vault_identification_method"] = "instruction_layout"
    measurement["vault_candidates_sol"] = 1
    measurement["vault_candidates_token"] = 1
    measurement["valuation_source"] = "boundary_trade"
    measurement["expected_decimals"] = {"sol": 9, "token": 6}
    return measurement


def _corrected_m3():
    """CONSTRUCTED M3 corrected measurement from M3_correction.json."""
    corr = json.loads((VALIDATION_EVIDENCE / "M3_correction.json").read_text())
    routec = json.loads((VALIDATION_EVIDENCE / "M3_routec.json").read_text())
    sol_vault = dict(routec["sol_vault"])
    sol_vault["ui_amount"] = corr["corrected_sol_balance"]
    token_vault = dict(routec["token_vault"])
    token_vault["ui_amount"] = corr["corrected_token_balance"]
    sol_usd = Decimal(corr["corrected_sol_usd"])
    token_usd = Decimal(corr["corrected_token_usd"])
    total = Decimal(corr["corrected_total_usd"])
    gap = abs(sol_usd - token_usd) / total * 100
    assert gap == pytest.approx(Decimal("3.43"), abs=Decimal("0.01"))
    return {
        "pool": routec["pool"],
        "token_mint": routec["token_mint"],
        "boundary_tx_hash": corr["last_same_second_trade"]["tx_hash"],
        "boundary_seconds_before_t": 0,
        "sol_vault": sol_vault,
        "token_vault": token_vault,
        "sol_usd": corr["corrected_sol_usd"],
        "token_usd": corr["corrected_token_usd"],
        "boundary_liquidity_usd": corr["corrected_total_usd"],
        "side_gap_pct": str(gap),
        "data_quality": "large_side_gap",
        "intervening_check_performed": True,
        "intervening_lp_events": 0,
        "intervening_events": [{"kind": "trade"}],
        # The corrected boundary IS the last same-second trade: the
        # walk classified both later same-second trades and the last
        # one is the boundary now.
        "boundary_verified_onchain_last": True,
        "vault_identification_method": "instruction_layout",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "valuation_source": "boundary_trade",
        "expected_decimals": {"sol": 9, "token": 6},
    }


def _corrected_i5():
    """CONSTRUCTED I5 corrected measurement from I5_correction.json.
    The record's boundary is the LP-remove transaction itself: the
    corrected value is that transaction's post-balances (~$0)."""
    corr = json.loads((VALIDATION_EVIDENCE / "I5_correction.json").read_text())
    routec = json.loads((VALIDATION_EVIDENCE / "I5_routec.json").read_text())
    sol_vault = dict(routec["sol_vault"])
    sol_vault["ui_amount"] = corr["post_remove_balances"]["sol"]
    token_vault = dict(routec["token_vault"])
    token_vault["ui_amount"] = corr["post_remove_balances"]["token"]
    sol_usd = Decimal(corr["corrected_sol_usd"])
    token_usd = Decimal(corr["corrected_token_usd"])
    total = Decimal(corr["corrected_total_usd"])
    gap = abs(sol_usd - token_usd) / total * 100
    assert gap == pytest.approx(Decimal("52.91"), abs=Decimal("0.01"))
    return {
        "pool": routec["pool"],
        "token_mint": routec["token_mint"],
        "boundary_tx_hash": corr["remove_tx"]["signature"],
        # Remove tx 2026-12-01T04:00:03Z; T 2026-12-02T03:56:28Z.
        "boundary_seconds_before_t": 86185,
        "sol_vault": sol_vault,
        "token_vault": token_vault,
        "sol_usd": corr["corrected_sol_usd"],
        "token_usd": corr["corrected_token_usd"],
        "boundary_liquidity_usd": corr["corrected_total_usd"],
        "side_gap_pct": str(gap),
        "data_quality": "stale_boundary",
        "intervening_check_performed": True,
        # TARGETED, not exhaustive: 103 of 16,695 in-window
        # signatures classified (first hour + newest + 100-sample).
        "intervening_check_partial": True,
        "intervening_lp_events": 0,
        "intervening_events": [{"kind": "zero_delta"}],
        # NOT verified on-chain-last: later vault txs exist (newest
        # before T 14:18:31Z); the endpoint check only bounds them
        # to within 25 base units of dust of the post-remove state.
        "boundary_verified_onchain_last": False,
        "vault_identification_method": "instruction_layout",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "valuation_source": "boundary_trade",
        "expected_decimals": {"sol": 9, "token": 6},
    }


def _unavailable(code):
    """UNAVAILABLE measurement dict built from the saved refusal /
    failure record for one pool."""
    if code in ("L1", "L2", "I4"):
        remeasure = json.loads(
            (VALIDATION_EVIDENCE / "remeasure_L1_L2_I4_20261203T041500Z.json").read_text()
        )
        case = next(c for c in remeasure["cases"] if c["code"] == code)
        assert case["outcome"] == "REFUSED"
        return {
            "pool": case["pool"],
            "token_mint": case["token_mint"],
            "boundary_tx_hash": case["boundary_tx"],
            "measurement_error": case["error"],
        }
    if code == "X1":
        failure = json.loads((VALIDATION_EVIDENCE / "X1_routec_failure.json").read_text())
        assert failure["error"] == "CoinGecko HTTP 400"
        return {
            "pool": failure["pool"],
            "measurement_error": "no boundary trade: CoinGecko HTTP 400",
        }
    raise AssertionError(code)


# -- Corrected totals cross-checked against SUMMARY.json --------------------

def test_reconciliation_corrected_totals_match_summary():
    """HISTORICAL EVIDENCE: the corrected totals used by the
    constructions above equal SUMMARY.json's per-pool corrected
    totals exactly. If SUMMARY.json ever changed, these tests fail
    instead of silently classifying stale numbers."""
    summary = json.loads((ACCURACY_EVIDENCE / "SUMMARY.json").read_text())
    for name, corrected in CORRECTED_ORIGINALS.items():
        assert Decimal(corrected["total"]) == Decimal(
            str(summary["per_pool"][name]["corrected_total_usd"])
        )


# -- (i) Recorded measurements: all APPROXIMATE ------------------------------

@pytest.mark.parametrize("name", ["ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"])
def test_reconciliation_recorded_originals_are_approximate(name):
    """HISTORICAL EVIDENCE: the five saved recorded measurements
    (2 Dec 2026, pre-fix) classify APPROXIMATE — the delivery §6
    sentence's referent. No recorded value may present as exact."""
    result = classify_measurement(_load_live(name))
    assert result.classification is Classification.APPROXIMATE
    assert "intervening_activity_unchecked" in result.reasons


# -- (ii) Corrected table, originals -----------------------------------------

@pytest.mark.parametrize("name", ["JOB", "ABR", "GROKTIMUS", "Pnut"])
def test_reconciliation_corrected_originals_are_approximate_under_v2026_12_03_3(name):
    """HISTORICAL EVIDENCE (constructed): the corrected JOB / ABR /
    GROKTIMUS / Pnut measurements are APPROXIMATE under rules
    v2026-12-03.3 (D-21) — the delivery §6 table's EXACT for these
    four (and the D-20 tally's) no longer holds, because no real
    pool carries the walk-completeness or deposit-detection
    attestations the new gates require. The corrected values are
    unchanged; only the labels moved."""
    result = classify_measurement(_corrected_original(name))
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "walk_completeness_unverified",
        "deposit_detection_unverified",
    ]


def test_reconciliation_corrected_act_is_approximate():
    """HISTORICAL EVIDENCE (constructed): corrected ACT is
    APPROXIMATE (same-second ordering, ~$3 bound) — the table is
    right about ACT too — and under rules v2026-12-03.3 (D-21) the
    walk-completeness and deposit-detection gates add two further
    APPROXIMATE reasons."""
    result = classify_measurement(_corrected_original("ACT"))
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "walk_completeness_unverified",
        "deposit_detection_unverified",
        "same_second_ordering_ambiguity",
    ]


# -- (ii) Corrected table, new pools ------------------------------------------

def test_reconciliation_a1_is_approximate_not_exact():
    """HISTORICAL EVIDENCE (constructed from A1_routec.json +
    A1_investigation.json): A1 CLAUDIA is APPROXIMATE, not EXACT.
    Its side gap is 2.539% — above the 2% EXACT limit — while its
    walk is otherwise clean (167/167 fetched: 0 trade, 0 LP, 130
    zero, 37 failed; 12 same-second txs, 0 trade-shaped). This is
    the one EXACT classification the delivery §6 table gets wrong,
    and the correction that moves the tally from 8/3/4 to 7/4/4
    under D-20 (and to 0/11/4 under rules v2026-12-03.3, D-21,
    when the walk-completeness and deposit-detection reasons are
    added — see below)."""
    result = classify_measurement(_measured_new_pool("A1"))
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "large_side_gap",
        "walk_completeness_unverified",
        "deposit_detection_unverified",
    ]


@pytest.mark.parametrize("code", ["A2", "A3", "M4"])
def test_reconciliation_new_exact_pools_are_approximate_under_v2026_12_03_3(code):
    """HISTORICAL EVIDENCE (constructed): CATE, ANSEM and
    KarenBench were EXACT in the D-20 table, but under rules
    v2026-12-03.3 (D-21) they are APPROXIMATE — no real pool
    carries the walk-completeness or deposit-detection attestations
    the new gates require. The values are unchanged; only the
    labels moved."""
    result = classify_measurement(_measured_new_pool(code))
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "walk_completeness_unverified",
        "deposit_detection_unverified",
    ]


def test_reconciliation_corrected_m3_is_approximate():
    """HISTORICAL EVIDENCE (constructed from M3_correction.json):
    corrected Chadmas ($32,070.13) is APPROXIMATE — the boundary is
    now the on-chain-last trade, but the corrected side gap is
    3.43%, above the 2% EXACT limit, and under rules v2026-12-03.3
    (D-21) the walk-completeness and deposit-detection gates add
    two further APPROXIMATE reasons."""
    result = classify_measurement(_corrected_m3())
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "large_side_gap",
        "walk_completeness_unverified",
        "deposit_detection_unverified",
    ]


def test_reconciliation_corrected_i5_is_approximate():
    """HISTORICAL EVIDENCE (constructed from I5_correction.json):
    corrected ABR-duplicate (~$0) is APPROXIMATE — over-determined:
    the post-remove walk was targeted not exhaustive
    (intervening_check_partial) and the dust-scale corrected side
    gap is 52.91% (large_side_gap); the stale boundary (86,185 s,
    on-chain-last not verified) and, under rules v2026-12-03.3
    (D-21), the walk-completeness and deposit-detection gates add
    three further APPROXIMATE reasons."""
    result = classify_measurement(_corrected_i5())
    assert result.classification is Classification.APPROXIMATE
    assert result.reasons == [
        "large_side_gap",
        "intervening_check_partial",
        "walk_completeness_unverified",
        "deposit_detection_unverified",
        "stale_boundary",
    ]


@pytest.mark.parametrize("code", ["L1", "L2", "I4", "X1"])
def test_reconciliation_unavailable_pools_are_unavailable(code):
    """HISTORICAL EVIDENCE: L1/L2/I4 (re-measurement REFUSED) and
    X1 (no boundary trade) are UNAVAILABLE."""
    result = classify_measurement(_unavailable(code))
    assert result.classification is Classification.UNAVAILABLE


def test_reconciliation_corrected_tally_is_0_exact_11_approximate_4_unavailable():
    """The corrected 15-pool tally under rules v2026-12-03.3 (D-21),
    reproduced by the classifier from the saved evidence: 0 EXACT /
    11 APPROXIMATE / 4 UNAVAILABLE — not the delivery §6 table's
    8 / 3 / 4, and not the D-20 corrected tally's 7 / 4 / 4. The
    only change from D-20 is the 7 former EXACTs (JOB/ABR/GROKTIMUS/
    Pnut/A2/A3/M4) moving to APPROXIMATE on the two new gates; the
    values are unchanged."""
    records = (
        [_corrected_original(n) for n in ("ACT", "JOB", "ABR", "GROKTIMUS", "Pnut")]
        + [_measured_new_pool(c) for c in ("A1", "A2", "A3", "M4")]
        + [_corrected_m3(), _corrected_i5()]
        + [_unavailable(c) for c in ("L1", "L2", "I4", "X1")]
    )
    assert len(records) == 15
    counts = {"EXACT": 0, "APPROXIMATE": 0, "UNAVAILABLE": 0}
    exact_pools = []
    for record in records:
        label = classify_measurement(record).classification.value
        counts[label] = counts.get(label, 0) + 1
        if label == "EXACT":
            exact_pools.append(record.get("pool"))
    assert counts == {"EXACT": 0, "APPROXIMATE": 11, "UNAVAILABLE": 4}
    # No pool is EXACT-eligible for aggregation under v2026-12-03.3:
    # every real pool lacks the walk-completeness and/or
    # deposit-detection attestation the new gates require.
    assert exact_pools == []


# -- (iii) Recorded vs corrected are different records -------------------------

def test_reconciliation_recorded_and_corrected_act_are_different_records():
    """HISTORICAL EVIDENCE: the recorded ACT measurement (boundary
    4bxhFXv9…, 11:36:00Z) and the corrected ACT re-measurement
    (boundary 3kBXwsNv…, 11:36:39Z) are DIFFERENT records with
    different record ids, and a classification stamped on the
    recorded record does not match the corrected record. This is
    the confusion the delivery §6 sentence + table created: one
    sentence about the RECORDED records next to a table of the
    CORRECTED ones, with no record-version label anywhere. The
    same holds for the other four originals (recorded boundary
    2CRiJWN7…/5RtDEHfC…/QAcR4QZM…/2FBzKFeK… vs corrected
    52uZBtUy…/4k9aLRuQ…/2k1ppZyT…/3e6oshYG…)."""
    recorded = _load_live("ACT")
    assert recorded["boundary_tx_hash"].startswith("4bxhFXv9")
    assert recorded["boundary_block_timestamp"] == "2024-10-20T11:36:00Z"
    corrected = _corrected_original("ACT")
    assert corrected["boundary_tx_hash"].startswith("3kBXwsNv")
    assert corrected["boundary_block_timestamp"] == "2024-10-20T11:36:39Z"
    assert record_id_for(recorded) != record_id_for(corrected)
    stamped_recorded = attach_classification(recorded)
    assert stamped_recorded["classification"] == "APPROXIMATE"
    assert stamped_recorded["classification_reasons"] == [
        "intervening_activity_unchecked",
        "lp_event_risk_unbounded",
    ]
    assert classification_matches_record(stamped_recorded) is True
    # The stamped recorded classification does not match the
    # corrected record: different boundary transaction, different
    # record id — even though the pool is the same.
    carried = dict(stamped_recorded)
    carried["boundary_tx_hash"] = corrected["boundary_tx_hash"]
    assert classification_matches_record(carried) is False
    # The corrected record's own fresh stamp matches, and carries
    # the same-second reason plus the two v2026-12-03.3 gate
    # reasons, not the unchecked reason.
    stamped_corrected = attach_classification(corrected)
    assert stamped_corrected["classification"] == "APPROXIMATE"
    assert stamped_corrected["classification_reasons"] == [
        "walk_completeness_unverified",
        "deposit_detection_unverified",
        "same_second_ordering_ambiguity",
    ]
    assert classification_matches_record(stamped_corrected) is True


@pytest.mark.parametrize(
    "name", ["ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"]
)
def test_reconciliation_recorded_and_corrected_boundaries_differ(name):
    """HISTORICAL EVIDENCE: for every original pool, the recorded
    boundary transaction and the corrected boundary transaction are
    different transactions (the minute-truncation fix moved the
    boundary). Recorded and corrected are two records per pool,
    never one record with two values."""
    recorded = _load_live(name)
    corrected = _corrected_original(name)
    assert recorded["boundary_tx_hash"] != corrected["boundary_tx_hash"]
    assert record_id_for(recorded) != record_id_for(corrected)
