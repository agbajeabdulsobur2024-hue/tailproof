"""Unit tests for the transfer-trace walk (per-wallet bounded walk,
checkpoint resume, durable resume from the stored record,
incremental refresh of a stale complete record, target derivation)
— SYNTHETIC fixtures only. They prove the walk is bounded per
wallet per run, reports a BOUNDED window when the cap is hit,
resumes across runs without double-counting, reuses a fresh
completed record with zero calls, and derives its targets from
the creation transaction (signers minus the mint) — never
hardcoded. They are NOT historical validation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tailproof.identity.transfer_trace import (
    TRACE_REUSE_MAX_AGE_HOURS,
    _is_fresh,
    resolve_transfer_trace,
    validate_completed_transfer_trace_record,
    validate_transfer_trace_record,
)
from tailproof.identity.transfer_trace import (
    TOKEN_2022_PROGRAM_ID,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
BUYER2 = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz"
OTHER_WALLET = "OtherWallet1111111111111111111111111111111"
ATA_CREATOR = "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2"
ATA_BUYER2 = "2Ndgr9sNMQkWCLqhxaXGz534PzKNxMHfAXgL9dNeJsgx"
ATA_OTHER = "OtherAcct111111111111111111111111111111111"

BASE_TIME = 1793128408  # 2026-10-27T19:13:28Z


def _keys():
    return [
        CREATOR,
        JOB_MINT,
        BUYER2,
        ATA_CREATOR,
        ATA_BUYER2,
        ATA_OTHER,
        TOKEN_2022_PROGRAM_ID,
    ]


def _balance(index, owner, amount):
    return {
        "accountIndex": index,
        "mint": JOB_MINT,
        "owner": owner,
        "uiTokenAmount": {"amount": str(amount), "decimals": 6},
    }


def _transfer_tx(signature, source, destination, amount=1_000_000,
                 *, block_time=BASE_TIME + 1000, slot=462184900):
    source_index = _keys().index(source)
    dest_index = _keys().index(destination)
    source_owner = CREATOR if source == ATA_CREATOR else (
        BUYER2 if source == ATA_BUYER2 else OTHER_WALLET)
    dest_owner = CREATOR if destination == ATA_CREATOR else (
        BUYER2 if destination == ATA_BUYER2 else OTHER_WALLET)
    return {
        "slot": slot,
        "blockTime": block_time,
        "transaction": {
            "signatures": [signature],
            "message": {
                "accountKeys": _keys(),
                "instructions": [{
                    "programId": TOKEN_2022_PROGRAM_ID,
                    "parsed": {
                        "type": "transferChecked",
                        "info": {
                            "source": source,
                            "destination": destination,
                            "authority": CREATOR,
                            "mint": JOB_MINT,
                            "tokenAmount": {
                                "amount": str(amount), "decimals": 6,
                            },
                        },
                    },
                }],
            },
        },
        "meta": {
            "err": None,
            "preTokenBalances": [
                _balance(source_index, source_owner, amount),
                _balance(dest_index, dest_owner, 0),
            ],
            "postTokenBalances": [
                _balance(source_index, source_owner, 0),
                _balance(dest_index, dest_owner, amount),
            ],
            "innerInstructions": [],
        },
    }


def _plain_tx(signature, *, block_time=BASE_TIME + 500, slot=462184850):
    # A transaction with no token instructions at all.
    return {
        "slot": slot,
        "blockTime": block_time,
        "transaction": {
            "signatures": [signature],
            "message": {"accountKeys": _keys(), "instructions": []},
        },
        "meta": {
            "err": None,
            "preTokenBalances": [],
            "postTokenBalances": [],
            "innerInstructions": [],
        },
    }


def _sig(signature, block_time, *, err=None):
    return {
        "signature": signature,
        "slot": 462184900,
        "blockTime": block_time,
        "err": err,
    }


def _creation_tx():
    return {
        "slot": 462184814,
        "blockTime": BASE_TIME,
        "transaction": {
            "signatures": ["sig-create"],
            "message": {
                "accountKeys": [
                    {"pubkey": CREATOR, "signer": True},
                    {"pubkey": JOB_MINT, "signer": True},
                    {"pubkey": BUYER2, "signer": True},
                    {"pubkey": ATA_CREATOR, "signer": False},
                ],
                "header": {"numRequiredSignatures": 3},
                "instructions": [],
            },
        },
        "meta": {
            "err": None,
            "preTokenBalances": [],
            "postTokenBalances": [],
            "innerInstructions": [],
        },
    }


def _creator_record():
    return {
        "status": "complete",
        "mint": JOB_MINT,
        "creator": CREATOR,
        "creation_signature": "sig-create",
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
        "first_purchase_token_account": ATA_CREATOR,
    }


class FakeRpc:
    """Scripted RPC: faithful before/until paging, scripted txs."""

    def __init__(self, sig_lists, txs, *, fail_sigs_for=None,
                 fail_tx_for=None):
        self.sig_lists = {
            wallet: list(entries)
            for wallet, entries in sig_lists.items()
        }
        self.txs = dict(txs)
        self.fail_sigs_for = set(fail_sigs_for or [])
        self.fail_tx_for = set(fail_tx_for or [])
        self.sig_calls: list[tuple] = []
        self.tx_calls: list[str] = []
        self.account_calls: list[tuple] = []

    def get_signatures_for_address(self, address, *, limit=1000,
                                   before=None, until=None):
        self.sig_calls.append((address, before, until))
        if address in self.fail_sigs_for:
            raise RuntimeError("RPC transport failed")
        entries = list(self.sig_lists.get(address, []))
        if until is not None:
            idx = next(
                (i for i, e in enumerate(entries)
                 if e["signature"] == until),
                None,
            )
            if idx is not None:
                entries = entries[:idx]
        if before is not None:
            idx = next(
                (i for i, e in enumerate(entries)
                 if e["signature"] == before),
                None,
            )
            if idx is not None:
                entries = entries[idx + 1:]
        return [dict(e) for e in entries[:limit]]

    def get_transaction(self, signature):
        self.tx_calls.append(signature)
        if signature in self.fail_tx_for:
            raise RuntimeError("tx lookup failed")
        if signature not in self.txs:
            raise RuntimeError(f"unknown signature {signature}")
        return self.txs[signature]

    def get_token_accounts_by_owner(self, owner, mint):
        self.account_calls.append((owner, mint))
        accounts = {
            CREATOR: [ATA_CREATOR],
            BUYER2: [ATA_BUYER2],
        }.get(owner, [])
        return {
            "accounts": [
                {"address": address} for address in accounts
            ],
        }


def _rpc_for_walk():
    # Creator: 5 signatures newest-first (s1 newest); s1 is a JOB
    # transfer out, s3 is a JOB transfer out, the rest are plain.
    # Buyer2: 2 signatures; b1 is a JOB transfer out.
    creator_sigs = [
        _sig("s1", BASE_TIME + 5000),
        _sig("s2", BASE_TIME + 4000),
        _sig("s3", BASE_TIME + 3000),
        _sig("s4", BASE_TIME + 2000),
        _sig("s5", BASE_TIME + 1000),
    ]
    buyer_sigs = [
        _sig("b1", BASE_TIME + 4500),
        _sig("b2", BASE_TIME + 1500),
    ]
    txs = {
        "sig-create": _creation_tx(),
        "s1": _transfer_tx("s1", ATA_CREATOR, ATA_OTHER,
                           block_time=BASE_TIME + 5000),
        "s2": _plain_tx("s2", block_time=BASE_TIME + 4000),
        "s3": _transfer_tx("s3", ATA_CREATOR, ATA_OTHER,
                           amount=500_000, block_time=BASE_TIME + 3000),
        "s4": _plain_tx("s4", block_time=BASE_TIME + 2000),
        "s5": _plain_tx("s5", block_time=BASE_TIME + 1000),
        "b1": _transfer_tx("b1", ATA_BUYER2, ATA_OTHER,
                           amount=9_000_000, block_time=BASE_TIME + 4500),
        "b2": _plain_tx("b2", block_time=BASE_TIME + 1500),
    }
    return FakeRpc(
        {CREATOR: creator_sigs, BUYER2: buyer_sigs}, txs,
    )


def _target(record, wallet):
    return next(
        t for t in record["targets"] if t["wallet"] == wallet
    )


def test_short_histories_complete_in_one_run(tmp_path):
    rpc = _rpc_for_walk()
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
        pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "complete"
    assert record["wallets_traced"] == 2
    assert [t["wallet"] for t in record["targets"]] == [CREATOR, BUYER2]
    assert [t["role"] for t in record["targets"]] == [
        "creator", "creation_transaction_signer",
    ]
    assert record["transfer_count"] == 3
    assert _target(record, CREATOR)["transfers_found"] == 2
    assert _target(record, BUYER2)["transfers_found"] == 1
    assert _target(record, CREATOR)["window_complete"] is True
    # The newest transfer is first (sorted newest-first).
    assert record["transfers"][0]["signature"] == "s1"
    assert record["transfers"][0]["traced"] == {CREATOR: "out"}
    assert "sig-create" in record["derivation"]


def test_creator_cap_hit_is_incomplete_with_bounded_window(tmp_path):
    rpc = _rpc_for_walk()
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
        max_signatures=2, pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "incomplete"
    assert "BOUNDED" not in (record.get("error") or "")
    creator = _target(record, CREATOR)
    assert creator["status"] == "incomplete"
    assert creator["signatures_walked"] == 2
    assert creator["signatures_walked_this_run"] == 2
    assert creator["window_complete"] is False
    # Window: newest s1, oldest s2 (the cap stopped mid-history).
    assert creator["window_newest_signature"] == "s1"
    assert creator["window_oldest_signature"] == "s2"
    # Only s1's transfer is in the window; s3's is not walked yet.
    assert creator["transfers_found"] == 1
    assert record["transfer_count"] == 2  # s1 + buyer2's b1
    assert _target(record, BUYER2)["status"] == "complete"
    assert record["error"]  # the incomplete reason is stated


def test_resume_from_checkpoint_extends_window_without_duplicates(
    tmp_path,
):
    rpc = _rpc_for_walk()
    first = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
        max_signatures=2, pace_s=0, tx_pace_s=0,
    )
    assert first["status"] == "incomplete"
    tx_calls_after_first = list(rpc.tx_calls)
    second = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
        max_signatures=2, pace_s=0, tx_pace_s=0,
    )
    assert second["status"] == "incomplete"  # 2 more of 5 walked
    assert _target(second, CREATOR)["signatures_walked"] == 4
    assert _target(second, CREATOR)["window_oldest_signature"] == "s4"
    # No transaction was fetched twice across the two runs.
    assert len(rpc.tx_calls) == len(set(rpc.tx_calls))
    assert "s1" in tx_calls_after_first
    assert rpc.tx_calls.count("s1") == 1
    third = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
        max_signatures=2, pace_s=0, tx_pace_s=0,
    )
    assert third["status"] == "complete"
    assert _target(third, CREATOR)["signatures_walked"] == 5
    assert third["transfer_count"] == 3
    assert len({(e["signature"], e["instruction_index"])
                for e in third["transfers"]}) == 3


def test_resume_from_prior_record_without_checkpoint(tmp_path):
    rpc = _rpc_for_walk()
    first = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
        max_signatures=2, pace_s=0, tx_pace_s=0,
    )
    assert first["status"] == "incomplete"
    # The checkpoint is gone (deploy wipe): resume from the stored
    # record alone, in a fresh directory.
    second = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path / "fresh",
        prior_trace_record=first,
        creator_record=_creator_record(),
        max_signatures=10, pace_s=0, tx_pace_s=0,
    )
    assert second["status"] == "complete"
    assert _target(second, CREATOR)["signatures_walked"] == 5
    assert second["transfer_count"] == 3
    # Already-walked transactions were never re-fetched.
    assert rpc.tx_calls.count("s1") == 1
    assert rpc.tx_calls.count("s2") == 1


def test_fresh_completed_record_reused_with_zero_calls(tmp_path):
    rpc = _rpc_for_walk()
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "complete"
    calls_before = (
        len(rpc.sig_calls) + len(rpc.tx_calls)
        + len(rpc.account_calls)
    )
    reused = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        prior_trace_record=record,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert reused["status"] == "complete"
    assert reused["retrieved_from"] == "prior_investigation_record"
    assert reused["transfer_count"] == record["transfer_count"]
    calls_after = (
        len(rpc.sig_calls) + len(rpc.tx_calls)
        + len(rpc.account_calls)
    )
    assert calls_after == calls_before


def test_stale_completed_record_refreshes_incrementally(tmp_path):
    rpc = _rpc_for_walk()
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "complete"
    # Age the record past the reuse window and add one newer
    # creator signature (a new JOB transfer out).
    stale = dict(record)
    stale["observed_at_utc"] = (
        datetime.now(timezone.utc)
        - timedelta(hours=TRACE_REUSE_MAX_AGE_HOURS + 1)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    new_sig = _sig("s0", BASE_TIME + 9000)
    rpc.sig_lists[CREATOR] = [new_sig] + rpc.sig_lists[CREATOR]
    rpc.txs["s0"] = _transfer_tx(
        "s0", ATA_CREATOR, ATA_OTHER, amount=7_000_000,
        block_time=BASE_TIME + 9000,
    )
    tx_calls_before = list(rpc.tx_calls)
    refreshed = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path / "other",
        prior_trace_record=stale,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert refreshed["status"] == "complete"
    assert refreshed["transfer_count"] == 4
    assert refreshed["transfers"][0]["signature"] == "s0"
    assert _target(refreshed, CREATOR)["window_newest_signature"] == "s0"
    # Only the new signature's transaction was fetched — the old
    # history was never re-walked.
    new_tx_calls = [
        sig for sig in rpc.tx_calls if sig not in tx_calls_before
    ]
    assert new_tx_calls == ["s0"]


def test_failed_signatures_skipped_without_fetch(tmp_path):
    rpc = _rpc_for_walk()
    rpc.sig_lists[CREATOR] = [
        _sig("s1", BASE_TIME + 5000),
        _sig("sX", BASE_TIME + 4500,
             err={"InstructionError": [0, "Custom"]}),
        _sig("s5", BASE_TIME + 1000),
    ]
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "complete"
    assert "sX" not in rpc.tx_calls
    assert record["transactions_skipped_failed"] == 1


def test_no_creator_record_is_not_attempted(tmp_path):
    rpc = _rpc_for_walk()
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=None, pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "not_attempted"
    assert "creator" in (record.get("error") or "").lower()
    assert rpc.sig_calls == [] and rpc.tx_calls == []


def test_incomplete_creator_record_is_not_attempted(tmp_path):
    rpc = _rpc_for_walk()
    creator = _creator_record()
    creator["status"] = "incomplete"
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=creator, pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "not_attempted"


def test_creation_tx_unreadable_traces_creator_only(tmp_path):
    rpc = _rpc_for_walk()
    rpc.txs.pop("sig-create")
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "complete"
    assert [t["wallet"] for t in record["targets"]] == [CREATOR]
    assert "creator wallet only" in (record.get("derivation") or "")
    assert record["transfer_count"] == 2


def test_no_method_client_is_not_attempted(tmp_path):
    record = resolve_transfer_trace(
        object(), JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "not_attempted"


def test_wallet_page_failure_marks_wallet_failed_record_incomplete(
    tmp_path,
):
    rpc = _rpc_for_walk()
    rpc.fail_sigs_for = {CREATOR}
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "incomplete"
    assert _target(record, CREATOR)["status"] == "failed"
    assert _target(record, BUYER2)["status"] == "complete"
    assert record["transfer_count"] == 1


def test_all_wallets_failed_is_failed(tmp_path):
    rpc = _rpc_for_walk()
    rpc.fail_sigs_for = {CREATOR, BUYER2}
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "failed"
    assert record["transfer_count"] == 0


def test_empty_wallet_history_completes_with_no_transfers(tmp_path):
    rpc = FakeRpc({CREATOR: [], BUYER2: []}, {"sig-create": _creation_tx()})
    record = resolve_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(), pace_s=0, tx_pace_s=0,
    )
    assert record["status"] == "complete"
    assert record["transfer_count"] == 0


def test_bad_mint_raises(tmp_path):
    rpc = _rpc_for_walk()
    with pytest.raises(ValueError):
        resolve_transfer_trace(
            rpc, "  ", checkpoint_dir=tmp_path,
            creator_record=_creator_record(),
        )


def test_reuse_boundary_is_inclusive():
    # Stored timestamps are second-precision; truncate `now` to
    # seconds first so the boundary is exact.
    now = datetime.now(timezone.utc).replace(microsecond=0)
    record = {
        "observed_at_utc": (
            now - timedelta(hours=TRACE_REUSE_MAX_AGE_HOURS)
        ).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    assert _is_fresh(record, now=now) is True
    record["observed_at_utc"] = (
        now - timedelta(hours=TRACE_REUSE_MAX_AGE_HOURS, seconds=1)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert _is_fresh(record, now=now) is False


def test_validation():
    rpc = _rpc_for_walk()
    record = resolve_transfer_trace(
        rpc, JOB_MINT, creator_record=_creator_record(),
        pace_s=0, tx_pace_s=0,
    )
    assert validate_transfer_trace_record(record, JOB_MINT) is True
    assert validate_completed_transfer_trace_record(
        record, JOB_MINT) is True
    assert validate_completed_transfer_trace_record(
        record, "OtherMint1111111111111111111111111111111") is False
    incomplete = dict(record)
    incomplete["status"] = "incomplete"
    assert validate_transfer_trace_record(incomplete, JOB_MINT) is True
    assert validate_completed_transfer_trace_record(
        incomplete, JOB_MINT) is False
    assert validate_transfer_trace_record(None, JOB_MINT) is False
    assert validate_transfer_trace_record(
        {"status": "complete"}, JOB_MINT) is False
