"""Same-mint time comparison (insight lane 6).

Covers: the first-vs-latest stored JOB pair (real records —
the seeded aa440eb7… run and the stored fresh 1a25a8f1… run),
the "not measured in <run>" labelling (never imputed), the
refusals (different mints, same investigation twice, fewer than
two completed runs), the store lookup (first/latest selection,
failed and other-mint records ignored), and the hard bans — no
Signal A field, no score/verdict/ranking, no judgement language.

The two real-record fixtures live in tests/fixtures/:

- job_first_aa440eb7.json — byte-for-byte the stored record
  served by the deployed app (sha256 be9a4dd4…; see its
  .provenance.json sidecar).
- job_latest_1a25a8f1.projection.json — a projection of the
  stored fresh record containing exactly the fields the module
  reads, transcribed verbatim (see its .provenance.json for the
  source URL and why it is a projection, not a byte copy).

Small synthetic records are used ONLY for the both-measured
numeric paths (top-10, authority change, current liquidity)
that the real pair does not exercise; they are labelled
synthetic in the test names and are never presented as runs.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from backend.store import MemoryStore
from backend.time_comparison import (
    TimeComparisonError,
    build_time_comparison,
    build_time_comparison_for_mint,
    compute_time_rows,
    find_first_and_latest,
)

_FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
FIRST_ID = "aa440eb7c9ec487884b20011717af3f9"
LATEST_ID = "1a25a8f158304fada37c2b3d02fae57a"

_JUDGEMENT_WORDS = (
    "improved",
    "worsened",
    "better",
    "worse",
    "safer",
    "riskier",
    "healthier",
    "unhealthier",
)


def _load_first() -> dict:
    return json.loads(
        (_FIXTURES / "job_first_aa440eb7.json").read_text()
    )


def _load_latest() -> dict:
    return json.loads(
        (_FIXTURES / "job_latest_1a25a8f1.projection.json").read_text()
    )


def _rows_by_field(record: dict) -> dict:
    return {row["field"]: row for row in record["field_comparisons"]}


# -- real-record pair -------------------------------------------------------


def test_real_job_pair_figures_are_the_stored_figures():
    first = _load_first()
    latest = _load_latest()
    assert first["investigation_id"] == FIRST_ID
    assert first["created_at"] == "2026-12-03T11:06:31Z"
    assert latest["investigation_id"] == LATEST_ID
    assert latest["created_at"] == "2026-12-09T06:34:32Z"
    assert first["mint"] == latest["mint"] == JOB_MINT

    record = build_time_comparison(first, latest)
    assert record["mint"] == JOB_MINT
    assert record["first_investigation_id"] == FIRST_ID
    assert record["latest_investigation_id"] == LATEST_ID
    assert record["status"] == "complete"
    assert record["basis"] == "stored-reports"
    assert record["gap_hours"] == pytest.approx(139.5, abs=0.1)

    rows = _rows_by_field(record)
    # Boundary liquidity: the same historical moment, same value.
    liq = rows["liquidity.value_usd"]
    assert liq["comparable"] == "yes"
    assert liq["value_first"] == "131859.8152311924669298374029"
    assert liq["value_latest"] == "131859.8152311924669298374029"
    assert liq["difference"] == "equal"
    # Pools discovered: 17 then, 26 now (discovery coverage).
    pools = rows["pools.discovered_count"]
    assert pools["comparable"] == "partial"
    assert pools["value_first"] == 17
    assert pools["value_latest"] == 26
    # Market: same window, but the first run's window is PARTIAL
    # (10 pages, 999 trades) so the figures are not like-for-like.
    trades = rows["market.trade_count"]
    assert trades["comparable"] == "partial"
    assert trades["value_first"] == 999
    assert trades["value_latest"] == 16910
    volume = rows["market.volume_24h_usd"]
    assert volume["value_first"] == "53796.66289089655007565247499"
    assert volume["value_latest"] == "903181.4792070998999720388575"
    # Identity confidence MEDIUM in both runs.
    assert rows["identity.confidence"]["value_first"] == "MEDIUM"
    assert rows["identity.confidence"]["value_latest"] == "MEDIUM"


def test_real_job_pair_unmeasured_figures_are_labelled_not_imputed():
    first = _load_first()
    latest = _load_latest()
    record = build_time_comparison(first, latest)
    rows = _rows_by_field(record)

    # The 3 Dec run measured no holder census, no on-chain mint
    # facts and no current-liquidity snapshot. Each row must say
    # so, name the run and its timestamp, and carry no value.
    top10 = rows["holders.top_10_share_pct"]
    assert top10["not_measured_in"] == "first"
    assert top10["value_first"] is None
    assert top10["value_latest"] == "10.0367"
    assert top10["measured_at_latest"] == "2026-12-08T11:28:31Z"
    assert "Not measured in the first run" in top10[
        "comparability_reason"
    ]
    assert "2026-12-03T11:06:37Z" in top10["comparability_reason"]
    # The latest run's census was carried in from a prior record
    # (observed 2026-12-08T11:28:31Z, ~19h before the latest run):
    # the reason must say so, not just show the older timestamp.
    assert "carried" in (top10["comparability_reason"] or "")
    assert "2026-12-08T11:28:31Z" in (top10["comparability_reason"] or "")
    assert top10["difference"] is None
    assert top10["comparable"] == "no"

    accounts = rows["holders.account_count"]
    assert accounts["not_measured_in"] == "first"
    assert accounts["value_first"] is None
    assert accounts["value_latest"] == 10093
    assert "carried" in (accounts["comparability_reason"] or "")

    mint_auth = rows["mint.mint_authority"]
    assert mint_auth["not_measured_in"] == "first"
    assert mint_auth["value_first"] is None
    assert mint_auth["value_latest"] == "disabled (none)"

    freeze_auth = rows["mint.freeze_authority"]
    assert freeze_auth["not_measured_in"] == "first"
    assert freeze_auth["value_latest"] == "disabled (none)"

    current = rows["liquidity.current_usd"]
    assert current["not_measured_in"] == "first"
    assert current["value_first"] is None
    assert current["value_latest"] == "206582.7453937576611511921336"
    assert current["measured_at_latest"] == "2026-12-09T06:35:39Z"

    # The summary states the gaps in plain language too.
    summary = record["difference_summary"]
    assert "was not measured in the first run" in summary
    assert "10.0367%" in summary
    assert "2026-12-08T11:28:31Z" in summary
    assert "disabled (none)" in summary


def test_every_row_carries_its_measurement_timestamp():
    record = build_time_comparison(_load_first(), _load_latest())
    for row in record["field_comparisons"]:
        if row["not_measured_in"] == "first":
            assert row["measured_at_first"] is None
            assert row["measured_at_latest"] is not None
        elif row["not_measured_in"] == "latest":
            assert row["measured_at_latest"] is None
            assert row["measured_at_first"] is not None
        elif row["value_first"] is None and row["value_latest"] is None:
            continue
        else:
            assert row["measured_at_first"] is not None
            assert row["measured_at_latest"] is not None


def test_no_score_no_verdict_no_judgement_language():
    record = build_time_comparison(_load_first(), _load_latest())
    blob = json.dumps(record).lower()
    assert "signal a" not in blob
    assert "volume_liquidity" not in blob and "volume/liquidity" not in blob
    for word in _JUDGEMENT_WORDS:
        assert word not in blob, f"judgement word {word!r} in record"
    assert "winner" not in blob
    assert "safe" not in blob and "scam" not in blob
    # No Tier 1 "slot A"/"slot B" labels survive: this is a time
    # axis, so the rows name the first and latest runs.
    assert "slot a" not in blob and "slot b" not in blob
    assert " a's " not in blob and " b's " not in blob
    # The only "score"/"verdict" wording is the explicit negation
    # (the same sentence Tier 1 uses): no score is ever assigned.
    assert (
        "no score, ranking, or verdict is drawn" in record[
            "difference_summary"
        ].lower()
    )
    fields = [row["field"] for row in record["field_comparisons"]]
    assert fields == [
        "identity.confidence",
        "pools.discovered_count",
        "market.trade_count",
        "market.volume_24h_usd",
        "market.completeness",
        "liquidity.measurement_classification",
        "liquidity.value_usd",
        "risk.observations",
        "holders.top_10_share_pct",
        "holders.account_count",
        "mint.mint_authority",
        "mint.freeze_authority",
        "liquidity.current_usd",
    ]


def test_summary_is_deterministic():
    first = _load_first()
    latest = _load_latest()
    a = build_time_comparison(first, latest)
    b = build_time_comparison(first, latest)
    assert a["difference_summary"] == b["difference_summary"]
    assert a["field_comparisons"] == b["field_comparisons"]


# -- refusals ---------------------------------------------------------------


def test_refuses_different_mints():
    first = _load_first()
    latest = _load_latest()
    latest = copy.deepcopy(latest)
    latest["mint"] = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
    with pytest.raises(TimeComparisonError, match="same mint"):
        build_time_comparison(first, latest)


def test_refuses_same_investigation_twice():
    first = _load_first()
    with pytest.raises(TimeComparisonError, match="same investigation"):
        build_time_comparison(first, copy.deepcopy(first))


def test_refuses_running_and_failed_slots():
    first = _load_first()
    latest = _load_latest()
    running = copy.deepcopy(latest)
    running["status"] = "running"
    with pytest.raises(TimeComparisonError, match="still running"):
        build_time_comparison(first, running)
    failed = copy.deepcopy(latest)
    failed["status"] = "failed"
    failed["error"] = "boom"
    with pytest.raises(TimeComparisonError, match="failed"):
        build_time_comparison(first, failed)


def test_find_first_and_latest_needs_two_completed_runs():
    store = MemoryStore()
    store.save_investigation(_load_first())
    with pytest.raises(TimeComparisonError, match="at least two"):
        build_time_comparison_for_mint(store, JOB_MINT)
    with pytest.raises(TimeComparisonError, match="at least two"):
        build_time_comparison_for_mint(
            store, "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
        )


def test_find_first_and_latest_ignores_failed_and_other_mints():
    store = MemoryStore()
    first = _load_first()
    latest = _load_latest()
    failed = copy.deepcopy(latest)
    failed["investigation_id"] = "f" * 32
    failed["status"] = "failed"
    failed["created_at"] = "2026-12-10T00:00:00Z"
    other = copy.deepcopy(latest)
    other["investigation_id"] = "a" * 32
    other["mint"] = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
    other["created_at"] = "2026-12-10T00:00:00Z"
    # Save out of order: newest first must still win as "latest".
    store.save_investigation(latest)
    store.save_investigation(failed)
    store.save_investigation(other)
    store.save_investigation(first)
    found_first, found_latest = find_first_and_latest(store, JOB_MINT)
    assert found_first["investigation_id"] == FIRST_ID
    assert found_latest["investigation_id"] == LATEST_ID
    record = build_time_comparison_for_mint(store, JOB_MINT)
    assert record["first_investigation_id"] == FIRST_ID
    assert record["latest_investigation_id"] == LATEST_ID


# -- synthetic both-measured paths (labelled synthetic) ---------------------
# The real JOB pair has no census / mint facts / current liquidity
# in its first run, so the both-measured branches are exercised
# with small synthetic records built from the real latest record.


def _synthetic_pair(*, top10_first="12.5", top10_latest="10.0367"):
    first = _load_latest()
    latest = _load_latest()
    first["investigation_id"] = "b" * 32
    first["created_at"] = "2026-12-04T00:00:00Z"
    first["report"] = copy.deepcopy(first["report"])
    first["report"]["generated_at_utc"] = "2026-12-04T00:01:00Z"
    first["report"]["holder_census"]["top_10_share_pct"] = float(top10_first)
    first["report"]["holder_census"]["observed_at_utc"] = (
        "2026-12-04T00:00:30Z"
    )
    first["report"]["holder_census"]["retrieved_from"] = None
    latest["report"]["holder_census"]["top_10_share_pct"] = float(
        top10_latest
    )
    return first, latest


def test_synthetic_both_measured_top10_compares_numerically():
    first, latest = _synthetic_pair()
    record = build_time_comparison(first, latest)
    rows = _rows_by_field(record)
    top10 = rows["holders.top_10_share_pct"]
    assert top10["comparable"] == "yes"
    assert top10["value_first"] == "12.5"
    assert top10["value_latest"] == "10.0367"
    # Difference describes the FIRST value (Tier 1 convention):
    # the first run's 12.5% was the higher one.
    assert top10["difference"] == "higher"
    assert top10["measured_at_first"] == "2026-12-04T00:00:30Z"
    assert top10["measured_at_latest"] == "2026-12-08T11:28:31Z"
    assert "carried" in (top10["comparability_reason"] or "")
    accounts = rows["holders.account_count"]
    assert accounts["comparable"] == "yes"
    assert accounts["difference"] == "equal"


def test_synthetic_authority_change_is_stated_not_judged():
    first, latest = _synthetic_pair()
    first["report"]["solana_mint"]["mint_authority"] = (
        "Auth111111111111111111111111111111111111111"
    )
    record = build_time_comparison(first, latest)
    rows = _rows_by_field(record)
    mint_auth = rows["mint.mint_authority"]
    assert mint_auth["comparable"] == "yes"
    assert mint_auth["value_first"] == (
        "Auth111111111111111111111111111111111111111"
    )
    assert mint_auth["value_latest"] == "disabled (none)"
    assert mint_auth["difference"] == "different"
    assert "Mint authority: Auth" in record["difference_summary"]


def test_synthetic_current_liquidity_compares_as_snapshots():
    first, latest = _synthetic_pair()
    obs = first["report"]["liquidity_observations"][0]
    obs["current_liquidity"] = {
        "liquidity_usd": "190000.00",
        "observed_at_utc": "2026-12-04T00:01:00Z",
        "classification": "OBSERVED",
    }
    record = build_time_comparison(first, latest)
    rows = _rows_by_field(record)
    current = rows["liquidity.current_usd"]
    assert current["comparable"] == "yes"
    assert current["value_first"] == "190000.00"
    # Difference describes the FIRST value: 190,000 is lower than
    # the latest run's 206,582.75.
    assert current["difference"] == "lower"
    assert "snapshot" in (current["comparability_reason"] or "")


def test_synthetic_incomplete_census_counts_as_not_measured():
    first, latest = _synthetic_pair()
    first["report"]["holder_census"]["status"] = "partial"
    record = build_time_comparison(first, latest)
    rows = _rows_by_field(record)
    assert rows["holders.top_10_share_pct"]["not_measured_in"] == "first"
    assert rows["holders.top_10_share_pct"]["value_first"] is None


def test_synthetic_not_measured_census_carried_in_is_noted():
    # Mirror image of the real JOB pair: the FIRST run's census
    # was carried in from a prior record and the latest run
    # measured none — the not-measured rows must still state the
    # carried-in provenance of the side that did measure it.
    first, latest = _synthetic_pair()
    first["report"]["holder_census"]["retrieved_from"] = (
        "prior_investigation_record"
    )
    del latest["report"]["holder_census"]
    record = build_time_comparison(first, latest)
    rows = _rows_by_field(record)
    top10 = rows["holders.top_10_share_pct"]
    assert top10["not_measured_in"] == "latest"
    assert top10["value_first"] == "12.5"
    assert top10["value_latest"] is None
    assert "carried" in (top10["comparability_reason"] or "")
    assert "first run" in (top10["comparability_reason"] or "")
    accounts = rows["holders.account_count"]
    assert accounts["not_measured_in"] == "latest"
    assert "carried" in (accounts["comparability_reason"] or "")


def test_compute_time_rows_row_shape_is_stable():
    rows = compute_time_rows(_load_first(), _load_latest())
    assert len(rows) == 13
    for row in rows:
        assert set(row) == {
            "field",
            "label",
            "value_first",
            "value_latest",
            "measured_at_first",
            "measured_at_latest",
            "comparable",
            "comparability_reason",
            "classification_first",
            "classification_latest",
            "difference",
            "not_measured_in",
        }
        assert row["comparable"] in ("yes", "partial", "no")
        if row["comparable"] != "yes":
            assert row["difference"] is None
