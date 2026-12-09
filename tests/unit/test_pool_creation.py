"""Tests for tailproof.identity.pool_creation — SYNTHETIC fixtures
plus the four REAL oldest-transaction fixtures probed live 9 Dec 2026.

Covered: Tier 1 instruction verification against the real oldest
transactions — PumpSwap create_pool (real HAUV oldest transaction,
fetched live 9 Dec 2026) with the pump.fun migrate link,
Orca initialize_pool_v2, DLMM initialize_lb_pair2; Tier 2
oldest-signature + timestamp-match attestation against the real
DAMM v2 oldest transactions (exact match); timestamp mismatch,
failed transaction, and pool-absent-from-keys all unattested;
Manifest pools never walked and unattested without any RPC call;
the walk respects its page budget and resumes across runs from
the checkpoint file and from a prior record; the bonding-curve
pool takes the creator record's signature with zero RPC calls;
MEDIUM persists when any pool is unattested (via
apply_pool_creations + assess_confidence). No live calls; the
fake RPC serves scripted pages.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tailproof.identity.lineage import (
    Confidence,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.pool_creation import (
    POOL_CREATION_WALK_PAGE_BUDGET,
    bonding_curve_creation,
    resolve_pool_creations,
    validate_completed_pool_creations_record,
    validate_pool_creations_record,
    verify_pool_creation_transaction,
)
from tailproof.identity.resolve import TokenResolution, apply_pool_creations
from tailproof.providers.solana_rpc.client import base58_encode

FIXTURES = Path(__file__).parent / "fixtures"

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
WSOL = "So11111111111111111111111111111111111111112"
BONDING = "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ"
HAUV = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
DAMM_V2_A = "2BKNVmSEVoMVcUktzmjwquaysoVKyQ81ZUqZ6HRpBvDV"
DAMM_V2_B = "Uz7KXYnnPVoZNdwt9MkKtVm39rgig2zcSyrQ32CbgEg"
ORCA = "C6TKiorZc6XT4Nh6vvj9kGceTTyMRY34CUefawtqbjgw"
DLMM = "J5XUyytCTjoeNKze7GQrNftzLCJYx5aY5VX4rAgpLjST"
MANIFEST_A = "BXTVU4WmxS79EJCwdfp7L9egrkaqAVMrgGigPBnQNdQt"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
CREATION_SIG = "eijpZFAXyeMJvgVoJGBv8x3jcb9h2gRAeZRmPb4CcLiFgN5nsfFNaEeNqedLkXAKmFwAJrHXf9snN8NBFmqCQY7"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _pool(address, dex, created="2026-10-27T19:13:28Z"):
    return {
        "address": address,
        "dex": dex,
        "pool_created_at": created,
    }


class FakeRpc:
    """Scripted RPC: pages per pool address, one tx per signature."""

    def __init__(self, pages, transactions=None):
        # pages: {pool: [[sig-entry, ...], ...]} newest-first.
        self.pages = {k: list(v) for k, v in pages.items()}
        self.transactions = dict(transactions or {})
        self.signature_calls = []
        self.transaction_calls = []

    def get_signatures_for_address(self, address, limit=1000, before=None,
                                   until=None):
        self.signature_calls.append((address, limit, before))
        pages = self.pages.get(address)
        if pages is None:
            raise AssertionError(f"unexpected walk for {address}")
        if before is None:
            page = pages[0] if pages else []
        else:
            # The cursor is the last signature of the previous page.
            for index, page in enumerate(pages):
                if page and page[-1]["signature"] == before:
                    page = pages[index + 1] if index + 1 < len(pages) \
                        else []
                    break
            else:
                page = []
        return list(page)

    def get_transaction(self, signature, max_supported_transaction_version=1):
        self.transaction_calls.append(signature)
        tx = self.transactions.get(signature)
        if tx is None:
            raise AssertionError(f"unexpected tx fetch {signature}")
        return tx


class NoCallRpc:
    """An RPC client that raises on ANY call — proves zero-call paths."""

    def __getattr__(self, name):
        def _raise(*args, **kwargs):
            raise AssertionError(f"RPC call {name} must not happen")
        return _raise


def _sig_page(signatures, block_times):
    return [
        {"signature": sig, "slot": 462000000 + i,
         "blockTime": bt, "err": None}
        for i, (sig, bt) in enumerate(zip(signatures, block_times))
    ]


def _creator_record():
    return {
        "status": "complete",
        "creator": CREATOR,
        "creation_signature": CREATION_SIG,
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
        "creation_block_time_unix": 1793128408,
    }


# -- Tier 1: real oldest transactions -------------------------------------

def test_orca_initialize_pool_v2_verified_against_real_oldest_tx():
    tx = _fixture("pool_creation_tx_orca_c6tk.json")
    result = verify_pool_creation_transaction(
        tx, ORCA, "orca", 1793150643,
    )
    assert result["status"] == "complete"
    assert result["verification_method"] == "instruction_initialize_pool_v2"
    # The CoinGecko time lags the creation tx by 8 s — recorded as
    # corroboration, never as the gate.
    assert "8s later" in result["evidence"]


def test_orca_discriminator_recomputes_from_anchor_sighash():
    disc = hashlib.sha256(b"global:initialize_pool_v2").digest()[:8]
    assert disc.hex() == "cf2d57f21b3fcc43"


def test_dlmm_initialize_lb_pair2_verified_against_real_oldest_tx():
    tx = _fixture("pool_creation_tx_dlmm_j5xu.json")
    result = verify_pool_creation_transaction(
        tx, DLMM, "meteora", 1793301183,
    )
    assert result["status"] == "complete"
    assert result["verification_method"] == "instruction_initialize_lb_pair2"
    # The CoinGecko time lags the creation tx by 47 s.
    assert "47s later" in result["evidence"]


def test_dlmm_discriminator_recomputes_from_anchor_sighash():
    disc = hashlib.sha256(b"global:initialize_lb_pair2").digest()[:8]
    assert disc.hex() == "493b2478ed536cc6"


def test_orca_oldest_tx_without_initialize_instruction_is_unattested():
    tx = _fixture("pool_creation_tx_orca_c6tk.json")
    # Swap the program id on the initialize instruction: the
    # discriminator stays, the program no longer matches.
    import copy
    tx = copy.deepcopy(tx)
    for instruction in tx["transaction"]["message"]["instructions"]:
        if instruction.get("programId") == (
            "whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc"
        ):
            instruction["programId"] = "11111111111111111111111111111111"
    result = verify_pool_creation_transaction(
        tx, ORCA, "orca", 1793150643,
    )
    assert result["status"] == "unattested"
    assert "no initialize_pool_v2 instruction" in result["error"]


# -- Tier 2: real DAMM v2 oldest transactions -----------------------------

def test_damm_v2_timestamp_match_verified_against_real_oldest_tx():
    for fixture_name, pool, expected in (
        ("pool_creation_tx_damm_v2_2bkn.json", DAMM_V2_A, 1793144810),
        ("pool_creation_tx_damm_v2_uz7k.json", DAMM_V2_B, 1793149592),
    ):
        tx = _fixture(fixture_name)
        result = verify_pool_creation_transaction(
            tx, pool, "meteora-damm-v2", expected,
        )
        assert result["status"] == "complete", fixture_name
        assert result["verification_method"] == (
            "oldest_signature_timestamp_match"
        )


def test_damm_v2_timestamp_mismatch_is_unattested():
    tx = _fixture("pool_creation_tx_damm_v2_2bkn.json")
    result = verify_pool_creation_transaction(
        tx, DAMM_V2_A, "meteora-damm-v2", 1793144810 + 60,
    )
    assert result["status"] == "unattested"
    assert "does not match" in result["error"]


# -- Tier 1: PumpSwap create_pool + migrate (real HAUV fixture) ------

def test_pumpswap_create_pool_and_migrate_on_real_hauv_oldest_tx():
    tx = _fixture("pool_creation_tx_pumpswap_hauv.json")
    result = verify_pool_creation_transaction(
        tx, HAUV, "pumpswap", 1793128408,
        migration_source_pool=BONDING,
    )
    assert result["status"] == "complete"
    assert result["verification_method"] == "instruction_create_pool"
    migration = result["migration"]
    assert migration is not None
    assert migration["source_pool"] == BONDING
    assert migration["destination_pool"] == HAUV
    assert migration["slot"] == 462184814
    assert migration["signature"] == (
        "4M31S4Bbe2z3WavmY1RTiYyPXRmAxN4UJZYH4UYj5MHeSELWVtHLkfRzTCeNaqxBY6kgEGTmLnrALGgfrSwFGMLw"
    )
    assert migration["evidence_ref"]


def test_pumpswap_migrate_discriminator_recomputes_from_anchor_sighash():
    disc = hashlib.sha256(b"global:migrate").digest()[:8]
    assert disc.hex() == "9beae792ec9ea21e"


def test_pumpswap_without_migrate_still_attests_pool_but_no_link():
    tx = _fixture("pool_creation_tx_pumpswap_hauv.json")
    result = verify_pool_creation_transaction(
        tx, HAUV, "pumpswap", 1793128408,
        migration_source_pool=None,
    )
    assert result["status"] == "complete"
    assert result["migration"] is None


def test_pumpswap_oldest_tx_without_create_pool_is_unattested():
    tx = _fixture("pool_creation_tx_pumpswap_hauv.json")
    import copy
    tx = copy.deepcopy(tx)
    tx["meta"]["innerInstructions"] = []
    result = verify_pool_creation_transaction(
        tx, HAUV, "pumpswap", 1793128408,
        migration_source_pool=BONDING,
    )
    assert result["status"] == "unattested"
    assert "no PumpSwap create_pool instruction" in result["error"]


# -- verification guards ---------------------------------------------------

def test_failed_oldest_transaction_is_unattested():
    tx = _fixture("pool_creation_tx_damm_v2_2bkn.json")
    import copy
    tx = copy.deepcopy(tx)
    tx["meta"]["err"] = {"InstructionError": [0, "Custom", 1]}
    result = verify_pool_creation_transaction(
        tx, DAMM_V2_A, "meteora-damm-v2", 1793144810,
    )
    assert result["status"] == "unattested"
    assert "failed transaction" in result["error"]


def test_oldest_tx_without_pool_in_keys_is_unattested():
    tx = _fixture("pool_creation_tx_dlmm_j5xu.json")
    import copy
    tx = copy.deepcopy(tx)
    tx["transaction"]["message"]["accountKeys"] = [
        key for key in tx["transaction"]["message"]["accountKeys"]
        if key.get("pubkey") != DLMM
    ]
    result = verify_pool_creation_transaction(
        tx, DLMM, "meteora", 1793301183,
    )
    assert result["status"] == "unattested"
    assert "does not contain the pool" in result["error"]


def test_malformed_transaction_is_unattested_not_a_crash():
    result = verify_pool_creation_transaction(
        {"not": "a transaction"}, ORCA, "orca", 1793150643,
    )
    assert result["status"] == "unattested"
    result = verify_pool_creation_transaction(
        None, ORCA, "orca", 1793150643,
    )
    assert result["status"] == "unattested"


# -- bonding curve: zero RPC calls ------------------------------------------

def test_bonding_curve_takes_creator_signature_with_zero_rpc_calls():
    pools = [
        _pool(BONDING, "pump-fun", "2026-10-27T19:13:28Z"),
    ]
    rpc = FakeRpc({})
    record = resolve_pool_creations(
        rpc, pools, mint=JOB_MINT,
        creator_record=_creator_record(),
    )
    bonding = record["pools"][BONDING]
    assert bonding["status"] == "complete"
    assert bonding["creation_signature"] == CREATION_SIG
    assert bonding["creation_slot"] == 462184814
    assert bonding["verification_method"] == (
        "creator_record_bonding_curve"
    )
    assert bonding["retrieved_from"] == "creator_record"
    assert rpc.signature_calls == []
    assert rpc.transaction_calls == []


def test_bonding_curve_wired_while_other_pool_walk_fails():
    # The bonding curve is wired from the creator record even when
    # another pool's walk fails outright — the failure is recorded
    # on that pool, never a crash, and the bonding entry stands.
    pools = [
        _pool(BONDING, "pump-fun", "2026-10-27T19:13:28Z"),
        _pool(HAUV, "pumpswap", "2026-10-27T19:13:28Z"),
    ]
    record = resolve_pool_creations(
        NoCallRpc(), pools, mint=JOB_MINT,
        creator_record=_creator_record(),
    )
    assert record["pools"][BONDING]["status"] == "complete"
    assert record["pools"][BONDING]["creation_signature"] == CREATION_SIG
    assert record["pools"][HAUV]["status"] == "failed"


def test_bonding_curve_ambiguous_match_wires_nothing():
    pools = [
        _pool(BONDING, "pump-fun", "2026-10-27T19:13:28Z"),
        _pool("OtherPumpFun11111111111111111111111111111111",
              "pump-fun", "2026-10-27T19:13:28Z"),
    ]
    assert bonding_curve_creation(_creator_record(), pools) is None


def test_bonding_curve_requires_complete_creator_record():
    pools = [_pool(BONDING, "pump-fun", "2026-10-27T19:13:28Z")]
    incomplete = dict(_creator_record(), status="incomplete")
    assert bonding_curve_creation(incomplete, pools) is None
    assert bonding_curve_creation(None, pools) is None


# -- Manifest: never walked ---------------------------------------------------

def test_manifest_pool_never_walked_and_unattested():
    pools = [_pool(MANIFEST_A, "manifest", "2026-10-28T01:00:00Z")]
    rpc = NoCallRpc()
    record = resolve_pool_creations(rpc, pools, mint=JOB_MINT)
    entry = record["pools"][MANIFEST_A]
    assert entry["status"] == "unattested"
    assert "not program-derived" in entry["error"]
    assert entry["creation_signature"] is None
    assert record["status"] == "partial"
    # No RPC call was made: NoCallRpc raises on any attribute access.


def test_raydium_pool_unattested_without_decoder_or_premise():
    tx = _fixture("pool_creation_tx_damm_v2_2bkn.json")
    result = verify_pool_creation_transaction(
        tx, DAMM_V2_A, "raydium", 1793144810,
    )
    assert result["status"] == "unattested"
    assert "no verified Tier 1 decoder" in result["error"]


# -- walk: budget, resume, prior record --------------------------------------

def test_walk_respects_page_budget_and_resumes():
    sigs = [f"sig{i:04d}" + "1" * 40 for i in range(2500)]
    # Three pages of 1,000 + a short page of 500; the oldest tx is
    # the DAMM v2 fixture (its pool address must be in the keys).
    pages = [
        _sig_page(sigs[0:1000], [1793200000] * 1000),
        _sig_page(sigs[1000:2000], [1793150000] * 1000),
        _sig_page(sigs[2000:2500], [1793144810] * 500),
    ]
    tx = _fixture("pool_creation_tx_damm_v2_2bkn.json")
    oldest_sig = sigs[2499]
    rpc = FakeRpc(
        {DAMM_V2_A: pages},
        {oldest_sig: tx},
    )
    pools = [_pool(DAMM_V2_A, "meteora-damm-v2", "2026-10-27T23:46:50Z")]
    record = resolve_pool_creations(
        rpc, pools, mint=JOB_MINT, max_pages_per_pool=2, pace_s=0,
    )
    entry = record["pools"][DAMM_V2_A]
    assert entry["status"] == "incomplete"
    assert entry["pages_walked"] == 2
    assert entry["pages_walked_this_run"] == 2
    assert record["status"] == "incomplete"
    # Resume from the durable prior record: the third page finishes
    # the walk and the oldest tx attests the pool.
    record2 = resolve_pool_creations(
        rpc, pools, mint=JOB_MINT, prior_record=record,
        max_pages_per_pool=2, pace_s=0,
    )
    entry2 = record2["pools"][DAMM_V2_A]
    assert entry2["status"] == "complete"
    assert entry2["pages_walked"] == 3
    assert entry2["creation_signature"] == oldest_sig
    assert record2["status"] == "complete"


def test_walk_end_to_end_attests_hauv_and_attaches_migration_link():
    # The full path on the real oldest HAUV transaction: a one-page
    # walk (short page = complete) whose oldest signature is the
    # real creation signature, getTransaction returning the real tx.
    # The PumpSwap entry attests, and the migration link attaches
    # to the bonding-curve entry (wired from the creator record).
    tx = _fixture("pool_creation_tx_pumpswap_hauv.json")
    creation_sig = tx["transaction"]["signatures"][0]
    pages = [[{
        "signature": creation_sig, "slot": 462184814,
        "blockTime": 1793128408, "err": None,
    }]]
    rpc = FakeRpc({HAUV: pages}, {creation_sig: tx})
    pools = [
        _pool(BONDING, "pump-fun", "2026-10-27T19:13:28Z"),
        _pool(HAUV, "pumpswap", "2026-10-27T19:13:28Z"),
    ]
    record = resolve_pool_creations(
        rpc, pools, mint=JOB_MINT,
        creator_record=_creator_record(), pace_s=0,
    )
    assert record["status"] == "complete"
    hauv = record["pools"][HAUV]
    assert hauv["status"] == "complete"
    assert hauv["creation_signature"] == creation_sig
    assert hauv["creation_slot"] == 462184814
    bonding = record["pools"][BONDING]
    assert bonding["status"] == "complete"
    migration = bonding["migration"]
    assert migration is not None
    assert migration["source_pool"] == BONDING
    assert migration["destination_pool"] == HAUV
    assert migration["slot"] == 462184814
    assert migration["signature"] == creation_sig
    assert migration["evidence_ref"]
    assert rpc.transaction_calls == [creation_sig]


def test_walk_checkpoint_resume_across_runs(tmp_path):
    sigs = [f"sig{i:04d}" + "1" * 40 for i in range(1500)]
    pages = [
        _sig_page(sigs[0:1000], [1793200000] * 1000),
        _sig_page(sigs[1000:1500], [1793144810] * 500),
    ]
    tx = _fixture("pool_creation_tx_damm_v2_2bkn.json")
    rpc = FakeRpc({DAMM_V2_A: pages}, {sigs[1499]: tx})
    pools = [_pool(DAMM_V2_A, "meteora-damm-v2", "2026-10-27T23:46:50Z")]
    record = resolve_pool_creations(
        rpc, pools, mint=JOB_MINT, checkpoint_dir=tmp_path,
        max_pages_per_pool=1, pace_s=0,
    )
    assert record["pools"][DAMM_V2_A]["status"] == "incomplete"
    checkpoint = tmp_path / f"pool-creation-walk-{JOB_MINT}.json"
    assert checkpoint.exists()
    record2 = resolve_pool_creations(
        rpc, pools, mint=JOB_MINT, checkpoint_dir=tmp_path,
        max_pages_per_pool=1, pace_s=0,
    )
    entry2 = record2["pools"][DAMM_V2_A]
    assert entry2["status"] == "complete"
    assert entry2["creation_signature"] == sigs[1499]


def test_completed_prior_entries_reused_with_zero_rpc_calls():
    pools = [_pool(DAMM_V2_A, "meteora-damm-v2", "2026-10-27T23:46:50Z")]
    prior = {
        "mint": JOB_MINT,
        "status": "complete",
        "pools": {
            DAMM_V2_A: {
                "pool": DAMM_V2_A,
                "dex": "meteora-damm-v2",
                "status": "complete",
                "creation_signature": "priorSig11111111111111111111111111111111",
                "creation_slot": 462261739,
                "creation_block_time": "2026-10-27T23:46:50Z",
                "creation_block_time_unix": 1793144810,
                "verification_method": "oldest_signature_timestamp_match",
                "evidence": "prior",
                "error": None,
                "pages_walked": 1,
                "pages_walked_this_run": 0,
                "signatures_walked": 580,
                "walk_complete": True,
                "migration": None,
                "observed_at_utc": "2026-12-09T06:00:00Z",
                "retrieved_from": None,
            }
        },
        "attested_count": 1,
        "pool_count": 1,
        "pages_walked": 1,
        "pages_walked_this_run": 0,
        "observed_at_utc": "2026-12-09T06:00:00Z",
        "retrieved_from": None,
        "error": None,
    }
    record = resolve_pool_creations(
        NoCallRpc(), pools, mint=JOB_MINT, prior_record=prior,
    )
    entry = record["pools"][DAMM_V2_A]
    assert entry["status"] == "complete"
    assert entry["creation_signature"] == (
        "priorSig11111111111111111111111111111111"
    )
    assert entry["retrieved_from"] == "prior_investigation_record"
    assert record["status"] == "complete"


def test_rpc_failure_degrades_to_failed_not_a_crash():
    class FailingRpc:
        def get_signatures_for_address(self, *args, **kwargs):
            raise RuntimeError("RPC down")

    pools = [_pool(DAMM_V2_A, "meteora-damm-v2", "2026-10-27T23:46:50Z")]
    record = resolve_pool_creations(
        FailingRpc(), pools, mint=JOB_MINT, pace_s=0,
    )
    entry = record["pools"][DAMM_V2_A]
    assert entry["status"] == "failed"
    assert "RPC down" in entry["error"]
    assert record["status"] == "partial"


def test_empty_pool_list_is_not_attempted():
    record = resolve_pool_creations(NoCallRpc(), [], mint=JOB_MINT)
    assert record["status"] == "not_attempted"
    assert record["pool_count"] == 0


# -- record validation -------------------------------------------------------

def test_validate_pool_creations_record_shapes():
    good = {
        "mint": JOB_MINT,
        "status": "partial",
        "pools": {
            DAMM_V2_A: {
                "pool": DAMM_V2_A, "status": "complete",
                "creation_signature": "sig",
            },
            MANIFEST_A: {"pool": MANIFEST_A, "status": "unattested"},
        },
    }
    assert validate_pool_creations_record(good, JOB_MINT) is True
    assert validate_pool_creations_record(good, "OtherMint") is False
    assert validate_pool_creations_record({"mint": JOB_MINT}, JOB_MINT) \
        is False
    bad_pool = {
        "mint": JOB_MINT,
        "pools": {DAMM_V2_A: {"pool": "different", "status": "complete"}},
    }
    assert validate_pool_creations_record(bad_pool, JOB_MINT) is False
    assert validate_pool_creations_record(None, JOB_MINT) is False


def test_validate_completed_record_requires_every_pool_attested():
    complete = {
        "mint": JOB_MINT,
        "status": "complete",
        "pools": {
            DAMM_V2_A: {
                "pool": DAMM_V2_A, "status": "complete",
                "creation_signature": "sig",
            },
        },
    }
    assert validate_completed_pool_creations_record(
        complete, JOB_MINT
    ) is True
    partial = dict(complete, status="partial")
    assert validate_completed_pool_creations_record(
        partial, JOB_MINT
    ) is False
    no_sig = {
        "mint": JOB_MINT,
        "status": "complete",
        "pools": {
            DAMM_V2_A: {"pool": DAMM_V2_A, "status": "complete",
                        "creation_signature": None},
        },
    }
    assert validate_completed_pool_creations_record(
        no_sig, JOB_MINT
    ) is False


# -- confidence: MEDIUM persists when any pool is unattested ----------------

def _resolution_with_pools(pool_addresses):
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[
            PoolRecord(
                address=address, launchpad="unknown",
                creation_ts="2026-10-27T19:13:28Z",
            )
            for address in pool_addresses
        ],
    )
    assess_confidence(record)
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=[], pools_complete=True,
    )


def test_medium_persists_when_any_pool_unattested():
    resolution = _resolution_with_pools([DAMM_V2_A, MANIFEST_A])
    assert resolution.confidence is Confidence.MEDIUM
    pool_creations = {
        "mint": JOB_MINT,
        "status": "partial",
        "pools": {
            DAMM_V2_A: {
                "pool": DAMM_V2_A, "status": "complete",
                "creation_signature": "sigDammV2",
                "creation_slot": 462261739,
                "migration": None,
            },
            MANIFEST_A: {
                "pool": MANIFEST_A, "status": "unattested",
                "creation_signature": None, "migration": None,
            },
        },
    }
    apply_pool_creations(resolution, pool_creations)
    assert resolution.record.pools[0].creation_signature == "sigDammV2"
    assert resolution.record.pools[1].creation_signature is None
    assert resolution.confidence is Confidence.MEDIUM


def test_high_when_every_pool_attested_with_signatures():
    resolution = _resolution_with_pools([DAMM_V2_A, DAMM_V2_B])
    pool_creations = {
        "mint": JOB_MINT,
        "status": "complete",
        "pools": {
            DAMM_V2_A: {
                "pool": DAMM_V2_A, "status": "complete",
                "creation_signature": "sigA", "creation_slot": 1,
                "migration": None,
            },
            DAMM_V2_B: {
                "pool": DAMM_V2_B, "status": "complete",
                "creation_signature": "sigB", "creation_slot": 2,
                "migration": None,
            },
        },
    }
    apply_pool_creations(resolution, pool_creations)
    assert resolution.confidence is Confidence.HIGH


def test_migration_link_attached_only_when_fully_attested():
    resolution = _resolution_with_pools([BONDING, HAUV])
    pool_creations = {
        "mint": JOB_MINT,
        "status": "complete",
        "pools": {
            BONDING: {
                "pool": BONDING, "status": "complete",
                "creation_signature": CREATION_SIG,
                "creation_slot": 462184814,
                "migration": {
                    "source_pool": BONDING,
                    "destination_pool": HAUV,
                    "slot": 462200000,
                    "signature": "migSig",
                    "evidence_ref": "creation transaction migSig",
                },
            },
            HAUV: {
                "pool": HAUV, "status": "complete",
                "creation_signature": "hauvSig", "creation_slot": 3,
                "migration": None,
            },
        },
    }
    apply_pool_creations(resolution, pool_creations)
    migration = resolution.record.pools[0].migration
    assert migration is not None
    assert migration.is_attested()
    assert migration.source_pool == BONDING
    assert migration.destination_pool == HAUV
    assert resolution.confidence is Confidence.HIGH


def test_migration_link_without_evidence_ref_not_attached():
    resolution = _resolution_with_pools([BONDING, HAUV])
    pool_creations = {
        "mint": JOB_MINT,
        "status": "complete",
        "pools": {
            BONDING: {
                "pool": BONDING, "status": "complete",
                "creation_signature": CREATION_SIG,
                "creation_slot": 462184814,
                "migration": {
                    "source_pool": BONDING,
                    "destination_pool": HAUV,
                    "slot": 462200000,
                    "signature": "migSig",
                    "evidence_ref": None,
                },
            },
            HAUV: {
                "pool": HAUV, "status": "complete",
                "creation_signature": "hauvSig", "creation_slot": 3,
                "migration": None,
            },
        },
    }
    apply_pool_creations(resolution, pool_creations)
    assert resolution.record.pools[0].migration is None
    # An unattested migration link would itself cap at MEDIUM, so
    # it is dropped rather than attached half-attested.
    assert resolution.confidence is Confidence.HIGH


def test_apply_pool_creations_ignores_malformed_maps():
    resolution = _resolution_with_pools([DAMM_V2_A])
    apply_pool_creations(resolution, None)
    apply_pool_creations(resolution, {"pools": "not-a-dict"})
    apply_pool_creations(resolution, {"pools": {DAMM_V2_A: "nope"}})
    assert resolution.record.pools[0].creation_signature is None
    assert resolution.confidence is Confidence.MEDIUM
