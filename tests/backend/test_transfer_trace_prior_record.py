"""Tests for the durable transfer-trace-record lookup — the
Postgres path that lets a trace survive a deploy.

Covered: the latest trace record for a mint is returned
(newest first) whether complete OR incomplete — the durable
resume state must survive a deploy, so unlike the
creator/census/owner-scan lookups this one does NOT skip
incomplete records; missing/invalid records are skipped;
another mint's record is never returned; a failing store
degrades to None (the trace runs instead), never a crash.
The 24-hour freshness, refresh and resume decisions live in
``tailproof.identity.transfer_trace.resolve_transfer_trace`` —
this lookup returns the latest validated record regardless of
age or completeness. MemoryStore stands in for PostgresStore
here — both implement the same Store protocol and list
newest-first; the Postgres ordering itself is covered in
test_store.py.
"""

from __future__ import annotations

from backend.main import _latest_transfer_trace_record
from backend.store import MemoryStore, new_investigation

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OTHER_MINT = "OtherMint111111111111111111111111111111111"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
BUYER2 = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz"
CREATION_SIG = "earliestSig111111111111111111111111111111111"


def _target(wallet, role, *, status="complete",
            window_complete=True, transfers_found=0):
    return {
        "wallet": wallet,
        "role": role,
        "status": status,
        "token_accounts": [],
        "signatures_walked": 1,
        "signatures_walked_this_run": 1,
        "transactions_fetched": 1,
        "transactions_fetched_this_run": 1,
        "transfers_found": transfers_found,
        "pages_walked": 1,
        "pages_walked_this_run": 1,
        "window_newest_signature": "sig-new",
        "window_oldest_signature": "sig-old",
        "window_newest": "2026-12-08T07:44:56Z",
        "window_oldest": "2026-12-08T07:00:00Z",
        "window_complete": window_complete,
        "error": None,
    }


def _trace_record(*, status="complete", transfer_count=0,
                  observed_at_utc="2026-12-08T10:05:00Z"):
    return {
        "status": status,
        "mint": JOB_MINT,
        "targets": [
            _target(CREATOR, "creator",
                    status="complete" if status == "complete"
                    else "incomplete",
                    window_complete=status == "complete",
                    transfers_found=transfer_count),
            _target(BUYER2, "creation_transaction_signer",
                    transfers_found=0),
        ],
        "transfers": [],
        "transfer_count": transfer_count,
        "wallets_traced": 2,
        "signatures_walked": 2,
        "transactions_fetched": 2,
        "transactions_skipped_failed": 0,
        "transactions_fetch_failed": 0,
        "transfers_skipped_unverified": 0,
        "instructions_unparsed": 0,
        "derivation": {
            "creator_wallet": CREATOR,
            "creation_transaction_signers": [CREATOR, BUYER2],
        },
        "creation_signature": CREATION_SIG,
        "observed_at_utc": observed_at_utc,
        "retrieved_from": "live_walk",
        "error": None,
    }


def _save(store, mint, *, trace=None, created_at=None):
    record = new_investigation(mint, None)
    record["status"] = "completed"
    record["report"] = {"transfer_trace": trace} if trace is not None else {}
    if created_at is not None:
        record["created_at"] = created_at
    return store.save_investigation(record)


def test_latest_complete_record_returned_newest_first():
    store = MemoryStore()
    _save(store, JOB_MINT, trace=_trace_record(transfer_count=0),
          created_at="2026-12-08T03:00:00Z")
    _save(store, JOB_MINT, trace=_trace_record(transfer_count=3),
          created_at="2026-12-08T05:00:00Z")
    found = _latest_transfer_trace_record(store, JOB_MINT)
    assert found is not None
    assert found["status"] == "complete"
    assert found["transfer_count"] == 3


def test_latest_incomplete_record_is_returned_not_skipped():
    """The deliberate difference from the completed-only
    lookups: an incomplete trace is durable resume state."""
    store = MemoryStore()
    _save(store, JOB_MINT,
          trace=_trace_record(status="incomplete"),
          created_at="2026-12-08T05:00:00Z")
    found = _latest_transfer_trace_record(store, JOB_MINT)
    assert found is not None
    assert found["status"] == "incomplete"
    assert found["targets"][0]["status"] == "incomplete"
    assert found["targets"][0]["window_complete"] is False


def test_incomplete_record_beats_older_complete_one():
    """Newest-first: a newer incomplete record is the resume
    state even when an older complete record exists."""
    store = MemoryStore()
    _save(store, JOB_MINT, trace=_trace_record(transfer_count=3),
          created_at="2026-12-08T03:00:00Z")
    _save(store, JOB_MINT,
          trace=_trace_record(status="incomplete"),
          created_at="2026-12-08T05:00:00Z")
    found = _latest_transfer_trace_record(store, JOB_MINT)
    assert found is not None
    assert found["status"] == "incomplete"


def test_missing_and_invalid_records_skipped():
    store = MemoryStore()
    _save(store, JOB_MINT, trace=None,
          created_at="2026-12-08T05:00:00Z")
    _save(store, JOB_MINT,
          trace={"status": "complete", "mint": JOB_MINT},
          created_at="2026-12-08T04:00:00Z")
    assert _latest_transfer_trace_record(store, JOB_MINT) is None


def test_other_mint_never_returned():
    store = MemoryStore()
    _save(store, OTHER_MINT, trace=_trace_record(),
          created_at="2026-12-08T05:00:00Z")
    assert _latest_transfer_trace_record(store, JOB_MINT) is None


def test_failing_store_returns_none():
    class FailingStore:
        def list_investigations(self, limit=None):
            raise RuntimeError("store down")

    assert _latest_transfer_trace_record(FailingStore(), JOB_MINT) is None
