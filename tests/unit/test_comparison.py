"""Comparison record + deterministic comparator (Phase E Tier 1, 2.1).

Covers: the §4.2 field rows and §4.3 comparability rules, the
deterministic difference summary, staleness labelling, the
slot-validation refusals (unknown / running / failed), and the
hard bans — no Signal A field anywhere, no ranking, no score,
no winner, no verdict.
"""

from __future__ import annotations

import pytest

from backend.comparison import (
    ComparisonError,
    build_comparison,
    compute_field_comparisons,
    load_completed_investigation,
)
from backend.store import MemoryStore

MINT_A = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
MINT_B = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
POOL_A = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
POOL_B = "B1ockPoo1AddressForTokenB11111111111111111111111"


def _report(
    mint: str,
    *,
    confidence: str = "MEDIUM",
    pools: int = 1,
    trade_count: int | None = 999,
    volume_usd: str | None = "53796.66",
    volume_complete: bool = False,
    window: tuple[str, str] = (
        "2026-10-27T19:13:28Z",
        "2026-10-28T19:13:28Z",
    ),
    liquidity_classification: str | None = "EXACT",
    liquidity_value: str | None = "131859.82",
) -> dict:
    market = []
    if trade_count is not None or volume_usd is not None:
        market.append(
            {
                "pool": POOL_A if mint == MINT_A else POOL_B,
                "from_iso": window[0],
                "to_iso": window[1],
                "trade_count": trade_count,
                "volume_usd": volume_usd,
                "volume_complete": volume_complete,
            }
        )
    observations = []
    if liquidity_classification is not None:
        observations.append(
            {
                "pool": POOL_A if mint == MINT_A else POOL_B,
                "token_mint": mint,
                "boundary_liquidity_usd": liquidity_value,
                "classification": liquidity_classification,
                "classification_version": "2026-12-03.3",
                "error": None,
            }
        )
    return {
        "mint": mint,
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "verdict_reason": "Every measurement classified EXACT.",
        "identity": {
            "mint": mint,
            "name": "JOB" if mint == MINT_A else "TOKB",
            "symbol": "JOB" if mint == MINT_A else "TOKB",
            "decimals": 6,
            "confidence": confidence,
            "pools": [
                {"address": f"pool-{i}-{mint[:6]}"}
                for i in range(pools)
            ],
            "pools_complete": True,
        },
        "market": market,
        "liquidity_observations": observations,
    }


def _record(
    investigation_id: str,
    mint: str,
    *,
    status: str = "completed",
    created_at: str = "2026-12-04T09:00:00Z",
    **report_kwargs,
) -> dict:
    return {
        "investigation_id": investigation_id,
        "status": status,
        "mint": mint,
        "pool": None,
        "verdict": "Checks run as described below.",
        "verdict_reason": "ok",
        "report_markdown": "# fake",
        "report": _report(mint, **report_kwargs) if status == "completed" else None,
        "evidence_entries": [],
        "coingecko_calls_this_run": 17,
        "duration_s": 24.0,
        "error": None if status != "failed" else "boom",
        "created_at": created_at,
        "updated_at": created_at,
    }


def _rows(record_a, record_b):
    return {
        row["field"]: row
        for row in compute_field_comparisons(record_a, record_b)[
            "field_comparisons"
        ]
    }


def test_field_rows_present_in_fixed_order():
    record_a = _record("aaa", MINT_A)
    record_b = _record("bbb", MINT_B)
    computed = compute_field_comparisons(record_a, record_b)
    fields = [row["field"] for row in computed["field_comparisons"]]
    assert fields == [
        "identity.confidence",
        "pools.discovered_count",
        "market.trade_count",
        "market.volume_24h_usd",
        "market.completeness",
        "liquidity.measurement_classification",
        "liquidity.value_usd",
        "risk.observations",
    ]


def test_no_signal_a_field_anywhere():
    record_a = _record("aaa", MINT_A)
    record_b = _record("bbb", MINT_B)
    record = build_comparison(record_a, record_b)
    fields = [row["field"] for row in record["field_comparisons"]]
    # No ratio/Signal A field exists at all (the ban is on the
    # field, not on the word "signal" — the summary honestly says
    # "no Signal A outcome" nowhere; it says no ranking is drawn).
    assert not any("signal" in f or "ratio" in f for f in fields)
    blob = str(record).lower()
    assert "signal_a" not in blob
    assert "volume_liquidity" not in blob
    # And the record states the absence explicitly, not silently.
    assert "no ranking, score, or winner is drawn" in record[
        "difference_summary"
    ]


def test_identity_confidence_is_partial_with_basis_reason():
    rows = _rows(_record("aaa", MINT_A), _record("bbb", MINT_B))
    row = rows["identity.confidence"]
    assert row["value_a"] == "MEDIUM"
    assert row["value_b"] == "MEDIUM"
    assert row["comparable"] == "partial"
    assert "code-MEDIUM" in row["comparability_reason"]
    # Difference is only stated when comparable is yes.
    assert row["difference"] is None


def test_pools_discovered_is_partial_discovery_coverage():
    rows = _rows(
        _record("aaa", MINT_A, pools=17),
        _record("bbb", MINT_B, pools=2),
    )
    row = rows["pools.discovered_count"]
    assert row["value_a"] == 17
    assert row["value_b"] == 2
    assert row["comparable"] == "partial"
    assert "never 'pools that exist'" in row["comparability_reason"]
    assert row["difference"] is None


def test_volume_comparable_only_same_complete_window():
    # Both complete, same window → yes, with a direction.
    rows = _rows(
        _record("aaa", MINT_A, volume_complete=True, trade_count=100,
                volume_usd="1000.00"),
        _record("bbb", MINT_B, volume_complete=True, trade_count=50,
                volume_usd="500.00"),
    )
    assert rows["market.trade_count"]["comparable"] == "yes"
    assert rows["market.trade_count"]["difference"] == "higher"
    assert rows["market.volume_24h_usd"]["comparable"] == "yes"
    assert rows["market.volume_24h_usd"]["difference"] == "higher"


def test_partial_window_blocks_volume_comparison():
    # A PARTIAL (page-capped), B complete, same window → partial.
    rows = _rows(
        _record("aaa", MINT_A, volume_complete=False),
        _record("bbb", MINT_B, volume_complete=True),
    )
    row = rows["market.volume_24h_usd"]
    assert row["comparable"] == "partial"
    assert "PARTIAL (page-capped)" in row["comparability_reason"]
    assert row["difference"] is None


def test_different_windows_block_volume_comparison():
    rows = _rows(
        _record("aaa", MINT_A, volume_complete=True),
        _record(
            "bbb", MINT_B, volume_complete=True,
            window=("2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z"),
        ),
    )
    row = rows["market.volume_24h_usd"]
    assert row["comparable"] == "no"
    assert "Different measurement windows" in row["comparability_reason"]


def test_missing_market_data_is_never_zero():
    rows = _rows(
        _record("aaa", MINT_A, trade_count=None, volume_usd=None),
        _record("bbb", MINT_B, volume_complete=True),
    )
    row = rows["market.volume_24h_usd"]
    assert row["comparable"] == "no"
    assert row["value_a"] is None
    assert "never zero" in row["comparability_reason"]


def test_liquidity_value_only_when_both_exact():
    # EXACT vs APPROXIMATE → no, classifications named.
    rows = _rows(
        _record("aaa", MINT_A, liquidity_classification="EXACT"),
        _record("bbb", MINT_B, liquidity_classification="APPROXIMATE"),
    )
    row = rows["liquidity.value_usd"]
    assert row["comparable"] == "no"
    assert "A is EXACT, B is APPROXIMATE" in row["comparability_reason"]
    assert row["difference"] is None
    # The classification row itself IS comparable.
    class_row = rows["liquidity.measurement_classification"]
    assert class_row["comparable"] == "yes"
    assert class_row["value_a"] == "EXACT"
    assert class_row["value_b"] == "APPROXIMATE"
    assert class_row["difference"] == "not-comparable"


def test_liquidity_value_compared_when_both_exact():
    rows = _rows(
        _record("aaa", MINT_A, liquidity_value="131859.82"),
        _record("bbb", MINT_B, liquidity_value="1000.00"),
    )
    row = rows["liquidity.value_usd"]
    assert row["comparable"] == "yes"
    assert row["difference"] == "higher"
    assert row["classification_a"] == "VERIFIED"
    assert row["classification_b"] == "VERIFIED"


def test_risk_row_is_not_comparable_with_nothing_to_compare():
    rows = _rows(_record("aaa", MINT_A), _record("bbb", MINT_B))
    row = rows["risk.observations"]
    assert row["comparable"] == "no"
    assert row["value_a"] is None
    assert row["value_b"] is None
    assert "No validated risk findings" in row["comparability_reason"]


def test_completeness_row_always_comparable():
    rows = _rows(_record("aaa", MINT_A), _record("bbb", MINT_B))
    row = rows["market.completeness"]
    assert row["comparable"] == "yes"
    assert row["value_a"] == "PARTIAL (0 of 1 windows complete)"
    assert row["value_b"] == "PARTIAL (0 of 1 windows complete)"
    assert row["difference"] == "equal"


def test_difference_summary_is_deterministic_and_names_limits():
    record_a = _record("aaa", MINT_A)
    record_b = _record("bbb", MINT_B, liquidity_classification="UNAVAILABLE",
                       liquidity_value=None)
    first = compute_field_comparisons(record_a, record_b)
    second = compute_field_comparisons(record_a, record_b)
    assert first["difference_summary"] == second["difference_summary"]
    assert "cannot be compared directly" in first["difference_summary"]
    assert "No validated risk findings" in first["difference_summary"]
    assert "no ranking" in first["difference_summary"]
    # Every non-yes row contributes a warning.
    assert len(first["comparability_warnings"]) == sum(
        1
        for row in first["field_comparisons"]
        if row["comparable"] != "yes"
    )


def test_difference_summary_formats_usd_figures():
    # R5 (C3): the summary renders formatted USD figures, never raw
    # Decimal strings.
    record_a = _record(
        "aaa", MINT_A,
        volume_usd="53796.66289089655007565247499",
        volume_complete=True,
        liquidity_value="131859.823456789",
    )
    record_b = _record(
        "bbb", MINT_B,
        volume_usd="10000.25",
        volume_complete=True,
        liquidity_value="50000.1",
    )
    summary = compute_field_comparisons(record_a, record_b)[
        "difference_summary"
    ]
    assert "$53,796.66" in summary
    assert "53796.66289089655007565247499" not in summary
    assert "$10,000.25" in summary
    assert "$131,859.82" in summary
    assert "131859.823456789" not in summary
    assert "$50,000.10" in summary


def test_build_comparison_record_shape():
    record = build_comparison(_record("aaa", MINT_A), _record("bbb", MINT_B))
    assert record["slot_a_investigation_id"] == "aaa"
    assert record["slot_b_investigation_id"] == "bbb"
    assert record["basis"] == "stored-reports"
    assert record["slot_a"]["mint"] == MINT_A
    assert record["slot_b"]["mint"] == MINT_B
    assert record["status"] in ("complete", "partial")
    assert "staleness" in record
    assert "note" in record["staleness"]


def test_staleness_makes_status_partial():
    # Both slots created 2026-12-04T09:00Z; "now" is later, so a
    # comparison built from them is partial by age. A fresh pair
    # (created this run) is complete.
    old_a = _record("aaa", MINT_A, created_at="2026-12-01T09:00:00Z")
    old_b = _record("bbb", MINT_B, created_at="2026-12-01T09:00:00Z")
    computed = compute_field_comparisons(old_a, old_b)
    assert computed["status"] == "partial"
    assert computed["staleness"]["slot_a_stale"] is True
    assert "stale" in computed["staleness"]["note"]


def test_load_completed_rejects_unknown_running_failed():
    store = MemoryStore()
    with pytest.raises(ComparisonError) as exc:
        load_completed_investigation(store, "nope", "A")
    assert exc.value.status_code == 404
    assert "unknown investigation" in str(exc.value)

    running = _record("run", MINT_A, status="running")
    store.save_investigation(running)
    with pytest.raises(ComparisonError) as exc:
        load_completed_investigation(store, "run", "A")
    assert exc.value.status_code == 400
    assert "still running" in str(exc.value)

    failed = _record("fail", MINT_A, status="failed")
    store.save_investigation(failed)
    with pytest.raises(ComparisonError) as exc:
        load_completed_investigation(store, "fail", "B")
    assert "failed" in str(exc.value)
    assert "no report to compare" in str(exc.value)


def test_load_completed_accepts_completed():
    store = MemoryStore()
    record = _record("ok", MINT_A)
    store.save_investigation(record)
    assert load_completed_investigation(store, "ok", "A")["mint"] == MINT_A
