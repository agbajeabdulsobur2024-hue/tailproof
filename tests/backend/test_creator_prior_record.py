"""Tests for the durable creator-record lookup — the Postgres path
that lets a completed creator walk survive a deploy.

Covered: the latest completed creator record for a mint is
returned (newest first); incomplete / missing records are
skipped; another mint's record is never returned; a failing
store degrades to None (the walk runs instead), never a crash.
MemoryStore stands in for PostgresStore here — both implement
the same Store protocol and list newest-first; the Postgres
ordering itself is covered in test_store.py.
"""

from __future__ import annotations

from backend.main import _latest_completed_creator_record
from backend.store import MemoryStore, new_investigation

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OTHER_MINT = "OtherMint111111111111111111111111111111111"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"


def _creator_record(*, status="complete", creator=CREATOR,
                    signature="sig-creation"):
    return {
        "status": status,
        "mint": JOB_MINT,
        "creator": creator if status == "complete" else None,
        "creation_signature": signature if status == "complete" else None,
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
        "creation_block_time_unix": 1793128408,
        "token_name": "DogWifJob",
        "token_symbol": "JOB",
        "confirmations": ["fee_payer_and_signer", "creator_argument",
                          "first_purchase"],
        "first_purchase_amount_raw": 10_099_058_765_812,
        "first_purchase_token_account": "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2",
        "pages_walked": 1055,
        "pages_walked_this_run": 55,
        "signatures_walked": 1_054_702,
        "walk_complete": status == "complete",
        "observed_at_utc": "2026-12-08T02:23:00Z",
        "retrieved_from": "live_walk",
        "error": None,
        "holding": None,
        "holding_error": None,
    }


def _save(store, mint, *, creator=None, created_at=None):
    record = new_investigation(mint, None)
    record["status"] = "completed"
    record["report"] = {"creator": creator} if creator is not None else {}
    if created_at is not None:
        record["created_at"] = created_at
    return store.save_investigation(record)


def test_latest_completed_record_returned_newest_first():
    store = MemoryStore()
    _save(store, JOB_MINT, creator=_creator_record(signature="sig-old"),
          created_at="2026-12-08T03:00:00Z")
    _save(store, JOB_MINT, creator=_creator_record(signature="sig-new"),
          created_at="2026-12-08T05:00:00Z")
    found = _latest_completed_creator_record(store, JOB_MINT)
    assert found is not None
    assert found["status"] == "complete"
    assert found["creator"] == CREATOR
    assert found["creation_signature"] == "sig-new"


def test_incomplete_and_missing_records_skipped():
    store = MemoryStore()
    _save(store, JOB_MINT,
          creator=_creator_record(status="incomplete"),
          created_at="2026-12-08T05:00:00Z")
    _save(store, JOB_MINT, creator=None,
          created_at="2026-12-08T04:00:00Z")
    _save(store, JOB_MINT, creator=_creator_record(signature="sig-old"),
          created_at="2026-12-08T03:00:00Z")
    found = _latest_completed_creator_record(store, JOB_MINT)
    assert found is not None
    assert found["creation_signature"] == "sig-old"


def test_other_mint_never_returned_and_empty_is_none():
    store = MemoryStore()
    _save(store, OTHER_MINT, creator=_creator_record())
    assert _latest_completed_creator_record(store, JOB_MINT) is None
    assert _latest_completed_creator_record(MemoryStore(), JOB_MINT) is None
    assert _latest_completed_creator_record(store, "") is None


def test_failing_store_degrades_to_none():
    class BrokenStore:
        def list_investigations(self, limit=20):
            raise RuntimeError("database down")

    assert _latest_completed_creator_record(BrokenStore(), JOB_MINT) is None
