"""Tests for the durable owner-scan-record lookup — the Postgres
path that lets a completed owner scan survive a deploy.

Covered: the latest completed owner-scan record for a mint is
returned (newest first); incomplete / missing records are
skipped; another mint's record is never returned; a failing
store degrades to None (the scan runs instead), never a crash.
The 24-hour freshness and census-snapshot decisions live in
``tailproof.identity.owner_scan.resolve_owner_scan`` — this
lookup returns the latest validated completed record regardless
of age, mirroring the census-record lookup. MemoryStore stands
in for PostgresStore here — both implement the same Store
protocol and list newest-first; the Postgres ordering itself is
covered in test_store.py.
"""

from __future__ import annotations

from backend.main import _latest_completed_owner_scan_record
from backend.store import MemoryStore, new_investigation

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OTHER_MINT = "OtherMint111111111111111111111111111111111"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


def _scan_record(*, status="complete", pool_count=1,
                 observed_at_utc="2026-12-08T10:05:00Z",
                 census_observed_at_utc="2026-12-08T10:00:00Z"):
    return {
        "status": status,
        "mint": JOB_MINT,
        "pools": [{
            "address": JOB_POOL,
            "dex": "pumpswap",
            "in_provider_lists": True,
        }] if status == "complete" else [],
        "pool_count": pool_count if status == "complete" else 0,
        "on_chain_only_count": 0,
        "in_provider_lists_count": 1 if status == "complete" else 0,
        "provider_lists_complete": True if status == "complete" else None,
        "owners_scanned": 10070,
        "batches": 101,
        "census_observed_at_utc": census_observed_at_utc,
        "observed_at_utc": observed_at_utc,
        "retrieved_from": "live_scan",
        "error": None,
        "coverage": "coverage statement",
    }


def _save(store, mint, *, scan=None, created_at=None):
    record = new_investigation(mint, None)
    record["status"] = "completed"
    record["report"] = {"owner_scan": scan} if scan is not None else {}
    if created_at is not None:
        record["created_at"] = created_at
    return store.save_investigation(record)


def test_latest_completed_record_returned_newest_first():
    store = MemoryStore()
    _save(store, JOB_MINT, scan=_scan_record(pool_count=0),
          created_at="2026-12-08T03:00:00Z")
    _save(store, JOB_MINT, scan=_scan_record(pool_count=1),
          created_at="2026-12-08T05:00:00Z")
    found = _latest_completed_owner_scan_record(store, JOB_MINT)
    assert found is not None
    assert found["status"] == "complete"
    assert found["pool_count"] == 1


def test_incomplete_and_missing_records_skipped():
    store = MemoryStore()
    _save(store, JOB_MINT,
          scan=_scan_record(status="incomplete"),
          created_at="2026-12-08T05:00:00Z")
    _save(store, JOB_MINT, scan=None,
          created_at="2026-12-08T04:00:00Z")
    assert _latest_completed_owner_scan_record(store, JOB_MINT) is None


def test_other_mint_never_returned():
    store = MemoryStore()
    _save(store, OTHER_MINT, scan=_scan_record(),
          created_at="2026-12-08T05:00:00Z")
    assert _latest_completed_owner_scan_record(store, JOB_MINT) is None


def test_failing_store_returns_none():
    class FailingStore:
        def list_investigations(self, limit=None):
            raise RuntimeError("store down")

    assert _latest_completed_owner_scan_record(
        FailingStore(), JOB_MINT) is None
