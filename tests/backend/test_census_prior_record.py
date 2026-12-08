"""Tests for the durable holder-census-record lookup — the Postgres
path that lets a completed census survive a deploy.

Covered: the latest completed census record for a mint is
returned (newest first); incomplete / missing records are
skipped; another mint's record is never returned; a failing
store degrades to None (the walk runs instead), never a crash.
The 24-hour freshness decision lives in
``tailproof.identity.census.resolve_holder_census`` — this lookup
returns the latest validated completed record regardless of age,
mirroring the creator-record lookup. MemoryStore stands in for
PostgresStore here — both implement the same Store protocol and
list newest-first; the Postgres ordering itself is covered in
test_store.py.
"""

from __future__ import annotations

from backend.main import _latest_completed_census_record
from backend.store import MemoryStore, new_investigation

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OTHER_MINT = "OtherMint111111111111111111111111111111111"


def _census_record(*, status="complete", holder_count=2819,
                   observed_at_utc="2026-12-08T08:00:00Z"):
    return {
        "status": status,
        "mint": JOB_MINT,
        "observed_at_utc": observed_at_utc,
        "source": "Helius DAS getTokenAccounts",
        "holder_count": holder_count if status == "complete" else None,
        "account_count": 10081,
        "zero_balance_account_count": 7257,
        "distinct_owners_all": 10070,
        "total_share_of_supply_pct": 100.0,
        "top_10_share_pct": 9.9044,
        "top_25_share_pct": 15.5,
        "top_50_share_pct": 20.25,
        "top_100_share_pct": 25.75,
        "long_tail_share_pct": 74.25,
        "supply_match": True,
        "supply_known": True,
        "non_zero_supply_sum_raw": 974087433448798,
        "supply_raw": 974087433448798,
        "distribution": [
            {"owner": "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
             "amount_raw": 28082071541616,
             "share_of_supply_pct": 2.8829,
             "account_addresses": [
                 "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"],
             "is_pool_vault": True,
             "vault_label": "pool vault of pool `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`"},
        ],
        "pages_walked": 11,
        "retrieved_from": "live_walk",
        "error": None,
    }


def _save(store, mint, *, census=None, created_at=None):
    record = new_investigation(mint, None)
    record["status"] = "completed"
    record["report"] = {"holder_census": census} if census is not None else {}
    if created_at is not None:
        record["created_at"] = created_at
    return store.save_investigation(record)


def test_latest_completed_record_returned_newest_first():
    store = MemoryStore()
    _save(store, JOB_MINT, census=_census_record(holder_count=2810),
          created_at="2026-12-08T03:00:00Z")
    _save(store, JOB_MINT, census=_census_record(holder_count=2819),
          created_at="2026-12-08T05:00:00Z")
    found = _latest_completed_census_record(store, JOB_MINT)
    assert found is not None
    assert found["status"] == "complete"
    assert found["holder_count"] == 2819


def test_incomplete_and_missing_records_skipped():
    store = MemoryStore()
    _save(store, JOB_MINT,
          census=_census_record(status="incomplete"),
          created_at="2026-12-08T05:00:00Z")
    _save(store, JOB_MINT, census=None,
          created_at="2026-12-08T04:00:00Z")
    _save(store, JOB_MINT, census=_census_record(holder_count=2810),
          created_at="2026-12-08T03:00:00Z")
    found = _latest_completed_census_record(store, JOB_MINT)
    assert found is not None
    assert found["holder_count"] == 2810


def test_distribution_less_newest_record_is_skipped():
    """DEFECT-1: the newest stored record may be a
    distribution-less copy (the pre-fix reuse stored one);
    the lookup skips it and returns the older
    distribution-carrying record instead of handing the
    engine a copy that would render 0.00% shares."""
    store = MemoryStore()
    _save(store, JOB_MINT, census=_census_record(holder_count=2810),
          created_at="2026-12-08T03:00:00Z")
    bad = _census_record(holder_count=2824)
    bad["distribution"] = []
    _save(store, JOB_MINT, census=bad,
          created_at="2026-12-08T05:00:00Z")
    found = _latest_completed_census_record(store, JOB_MINT)
    assert found is not None
    assert found["holder_count"] == 2810
    assert len(found["distribution"]) == 1


def test_other_mint_never_returned_and_empty_is_none():
    store = MemoryStore()
    _save(store, OTHER_MINT, census=_census_record())
    assert _latest_completed_census_record(store, JOB_MINT) is None
    assert _latest_completed_census_record(MemoryStore(), JOB_MINT) is None
    assert _latest_completed_census_record(store, "") is None


def test_failing_store_degrades_to_none():
    class BrokenStore:
        def list_investigations(self, limit=20):
            raise RuntimeError("database down")

    assert _latest_completed_census_record(BrokenStore(), JOB_MINT) is None
