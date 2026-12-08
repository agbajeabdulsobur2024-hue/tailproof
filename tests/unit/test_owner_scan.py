"""Unit tests for the owner scan (DAS census + vault-owner scan)
— SYNTHETIC fixtures only. These prove the scan reuses a fresh
prior record, runs only on a complete census, reads its owner
list from the matching census checkpoint (forcing a live walk
otherwise), checks the owner program BEFORE parsing (the §5.3
mis-parse footgun), verifies base/quote mints, deduplicates,
cross-checks provider lists, fails (never silently skips) on a
batch failure, and respects the batch budget. They are NOT
historical validation.
"""

from __future__ import annotations

import base64
import json
import struct
from datetime import datetime, timedelta, timezone

import pytest

from tailproof.identity.owner_scan import (
    OWNER_SCAN_COVERAGE,
    resolve_owner_scan,
    validate_completed_owner_scan_record,
)
from tailproof.providers.solana_rpc.client import (
    SolanaRpcError,
    base58_decode,
    base58_encode,
)
from tailproof.providers.solana_rpc.pools import (
    PUMPSWAP_PROGRAM_ID,
    RAYDIUM_AMM_V4_PROGRAM_ID,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
WSOL = "So11111111111111111111111111111111111111112"
HAUV = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
HAUV_BASE_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
HAUV_QUOTE_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
RAYDIUM_CPMM = "CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C"
PUMP_FUN = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
CENSUS_OBSERVED = "2026-12-08T10:00:00Z"


def _pk(seed: int) -> str:
    """A deterministic synthetic 32-byte pubkey."""
    return base58_encode(bytes([seed % 256]) * 32)


OTHER_MINT = _pk(77)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _census_record(*, observed=CENSUS_OBSERVED, status="complete"):
    return {
        "status": status,
        "mint": JOB_MINT,
        "holder_count": 3,
        "observed_at_utc": observed,
        "error": None,
    }


def _pumpswap_pool_bytes(*, base=JOB_MINT, quote=WSOL,
                         base_vault=None, quote_vault=None,
                         lp=None):
    """A 244-byte PumpSwap Pool account with the mints/vaults placed."""
    data = bytearray(244)
    data[0:8] = b"\x00" * 8  # discriminator (unused by the parser)
    for offset, mint in (
        (43, base), (75, quote), (107, lp or _pk(7)),
        (139, base_vault or _pk(8)), (171, quote_vault or _pk(9)),
    ):
        data[offset:offset + 32] = base58_decode(mint)
    return bytes(data)


def _raydium_pool_bytes(*, base=JOB_MINT, quote=WSOL,
                        base_vault=None, quote_vault=None,
                        lp=None, open_time=1700000000):
    """A 752-byte Raydium AMM V4 state account with fields placed."""
    data = bytearray(752)
    struct.pack_into("<Q", data, 224, open_time)
    for offset, mint in (
        (336, base_vault or _pk(18)), (368, quote_vault or _pk(19)),
        (400, base), (432, quote), (464, lp or _pk(17)),
    ):
        data[offset:offset + 32] = base58_decode(mint)
    return bytes(data)


def _account(program, raw: bytes):
    return {
        "data": [base64.b64encode(raw).decode(), "base64"],
        "executable": False,
        "lamports": 1000000,
        "owner": program,
        "rentEpoch": 1,
    }


def _token_account_bytes(mint: str, amount: int) -> bytes:
    """A 165-byte SPL token account holding ``amount`` of ``mint``."""
    data = bytearray(165)
    data[0:32] = base58_decode(mint)
    data[32:64] = base58_decode(_pk(99))
    struct.pack_into("<Q", data, 64, amount)
    return bytes(data)


class FakeRpc:
    """Scripted RPC: getMultipleAccounts + get_account_info."""

    def __init__(self, accounts=None, *, vaults=None, fail_on_batch=None):
        self.accounts = dict(accounts or {})
        self.vaults = dict(vaults or {})  # vault address -> (mint, amount)
        self.fail_on_batch = fail_on_batch
        self.multi_calls: list[list[str]] = []
        self.account_info_calls: list[str] = []

    def get_multiple_accounts(self, addresses):
        self.multi_calls.append(list(addresses))
        if (
            self.fail_on_batch is not None
            and len(self.multi_calls) == self.fail_on_batch
        ):
            raise SolanaRpcError("RPC getMultipleAccounts error -32603: boom")
        return [self.accounts.get(a) for a in addresses]

    def get_account_info(self, address):
        self.account_info_calls.append(address)
        vault = self.vaults.get(address)
        if vault is None:
            return None
        mint, amount = vault
        return _account(
            "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            _token_account_bytes(mint, amount),
        )


class FakeDas:
    """Scripted DAS client: pages by number (short page stops)."""

    def __init__(self, pages=None):
        self.pages = dict(pages or {})
        self.calls: list[tuple] = []

    def get_token_accounts(self, mint, *, page, limit):
        self.calls.append((mint, page, limit))
        return {
            "last_indexed_slot": 478914654,
            "total": limit,
            "token_accounts": list(self.pages.get(page, [])),
        }


def _das_account(address, owner, amount):
    return {
        "address": address, "mint": JOB_MINT, "owner": owner,
        "amount": amount, "delegated_amount": 0, "frozen": False,
    }


def _write_checkpoint(tmp_path, *, observed=CENSUS_OBSERVED,
                      owners, status="complete", mint=JOB_MINT):
    path = tmp_path / f"census-walk-{mint}.json"
    path.write_text(json.dumps({
        "status": status,
        "mint": mint,
        "holder_count": len(owners),
        "account_count": len(owners),
        "observed_at_utc": observed,
        "owner_totals": [
            {"owner": owner, "amount_raw": amount,
             "account_addresses": [f"acct-{owner[:8]}"]}
            for owner, amount in owners
        ],
    }))
    return path


def _scan(rpc, das, tmp_path, **kw):
    kw.setdefault("checkpoint_dir", tmp_path)
    kw.setdefault("census_record", _census_record())
    kw.setdefault("pace_s", 0)
    return resolve_owner_scan(rpc, das, JOB_MINT, **kw)


# -- reuse / validation ---------------------------------------------------

def test_reuse_fresh_prior_with_matching_snapshot_costs_zero_calls(tmp_path):
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    prior = {
        "status": "complete", "mint": JOB_MINT, "pools": [],
        "pool_count": 0, "owners_scanned": 10070,
        "observed_at_utc": _now_iso(),
        "census_observed_at_utc": CENSUS_OBSERVED,
    }
    record, census_to_use = _scan(
        rpc, FakeDas(), tmp_path, prior_scan_record=prior)
    assert record["retrieved_from"] == "prior_investigation_record"
    assert record["status"] == "complete"
    assert rpc.multi_calls == []
    assert census_to_use is None


def test_reuse_rejected_when_census_snapshot_mismatches(tmp_path):
    """Same prior scan, different census snapshot: re-scan, not reuse."""
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    _write_checkpoint(tmp_path, owners=[(HAUV, 100), (_pk(1), 50)])
    prior = {
        "status": "complete", "mint": JOB_MINT, "pools": [],
        "pool_count": 0, "owners_scanned": 2,
        "observed_at_utc": _now_iso(),
        "census_observed_at_utc": "2026-12-07T10:00:00Z",
    }
    record, _ = _scan(rpc, FakeDas(), tmp_path, prior_scan_record=prior)
    assert record["retrieved_from"] == "live_scan"
    assert record["pool_count"] == 1
    assert len(rpc.multi_calls) == 1


def test_reuse_rejected_when_prior_is_stale(tmp_path):
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    _write_checkpoint(tmp_path, owners=[(HAUV, 100), (_pk(1), 50)])
    stale = (
        datetime.now(timezone.utc) - timedelta(hours=25)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    prior = {
        "status": "complete", "mint": JOB_MINT, "pools": [],
        "pool_count": 0, "owners_scanned": 2,
        "observed_at_utc": stale,
        "census_observed_at_utc": CENSUS_OBSERVED,
    }
    record, _ = _scan(rpc, FakeDas(), tmp_path, prior_scan_record=prior)
    assert record["retrieved_from"] == "live_scan"
    assert len(rpc.multi_calls) == 1


def test_validate_completed_owner_scan_record():
    good = {
        "status": "complete", "mint": JOB_MINT, "pools": [],
        "pool_count": 0, "owners_scanned": 5,
        "observed_at_utc": _now_iso(),
        "census_observed_at_utc": CENSUS_OBSERVED,
    }
    assert validate_completed_owner_scan_record(good, JOB_MINT) is True
    for bad in (
        {**good, "status": "incomplete"},
        {**good, "mint": OTHER_MINT},
        {**good, "pool_count": -1},
        {**good, "owners_scanned": "5"},
        {**good, "observed_at_utc": ""},
        {**good, "census_observed_at_utc": None},
        {**good, "pools": None},
        "not a dict",
    ):
        assert validate_completed_owner_scan_record(bad, JOB_MINT) is False


# -- census gating ---------------------------------------------------------

def test_incomplete_census_is_not_attempted(tmp_path):
    rpc = FakeRpc()
    record, census_to_use = _scan(
        rpc, FakeDas(), tmp_path,
        census_record=_census_record(status="incomplete"),
    )
    assert record["status"] == "not_attempted"
    assert "not complete" in record["error"]
    assert rpc.multi_calls == []
    assert census_to_use is None


def test_no_census_is_not_attempted(tmp_path):
    rpc = FakeRpc()
    record, _ = _scan(rpc, FakeDas(), tmp_path, census_record=None)
    assert record["status"] == "not_attempted"
    assert rpc.multi_calls == []


def test_no_rpc_method_is_not_attempted(tmp_path):
    record, _ = _scan(object(), FakeDas(), tmp_path)
    assert record["status"] == "not_attempted"
    assert "getMultipleAccounts" in record["error"]


# -- checkpoint owner list -------------------------------------------------

def test_checkpoint_match_scans_its_owners_and_finds_pumpswap_pool(tmp_path):
    vaults = {
        HAUV_BASE_VAULT: (JOB_MINT, 28_013_694_880_000),
        HAUV_QUOTE_VAULT: (WSOL, 5_000_000_000),
    }
    rpc = FakeRpc(
        {HAUV: _account(
            PUMPSWAP_PROGRAM_ID,
            _pumpswap_pool_bytes(
                base_vault=HAUV_BASE_VAULT,
                quote_vault=HAUV_QUOTE_VAULT))},
        vaults=vaults,
    )
    _write_checkpoint(
        tmp_path, owners=[(HAUV, 100), (_pk(1), 50), (_pk(2), 0)])
    record, census_to_use = _scan(
        rpc, FakeDas(), tmp_path,
        provider_addresses={HAUV, _pk(3)},
    )
    assert record["status"] == "complete"
    assert record["pool_count"] == 1
    assert record["owners_scanned"] == 3
    assert record["batches"] == 1
    assert record["census_observed_at_utc"] == CENSUS_OBSERVED
    assert record["retrieved_from"] == "live_scan"
    assert record["provider_lists_complete"] is True
    assert record["on_chain_only_count"] == 0
    assert record["in_provider_lists_count"] == 1
    assert record["coverage"] == OWNER_SCAN_COVERAGE
    assert census_to_use is None
    pool = record["pools"][0]
    assert pool["address"] == HAUV
    assert pool["dex"] == "pumpswap"
    assert pool["base_mint"] == JOB_MINT
    assert pool["quote_mint"] == WSOL
    assert pool["in_provider_lists"] is True
    assert pool["base_vault_amount_raw"] == 28_013_694_880_000
    assert pool["quote_vault_amount_raw"] == 5_000_000_000
    assert pool["vault_balances_verified"] is True
    assert pool["vault_balance_error"] is None


def test_on_chain_only_pool_marked_and_provider_lists_incomplete(tmp_path):
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    _write_checkpoint(tmp_path, owners=[(HAUV, 100)])
    record, _ = _scan(rpc, FakeDas(), tmp_path, provider_addresses=set())
    assert record["pool_count"] == 1
    assert record["pools"][0]["in_provider_lists"] is False
    assert record["on_chain_only_count"] == 1
    assert record["in_provider_lists_count"] == 0
    assert record["provider_lists_complete"] is False


def test_cross_check_uses_union_of_both_provider_lists(tmp_path):
    """A pool in either list (CoinGecko or GeckoTerminal) counts."""
    ray_pool = _pk(21)
    rpc = FakeRpc({
        HAUV: _account(
            PUMPSWAP_PROGRAM_ID,
            _pumpswap_pool_bytes(
                base_vault=HAUV_BASE_VAULT,
                quote_vault=HAUV_QUOTE_VAULT)),
        ray_pool: _account(
            RAYDIUM_AMM_V4_PROGRAM_ID, _raydium_pool_bytes()),
    })
    _write_checkpoint(tmp_path, owners=[(HAUV, 100), (ray_pool, 50)])
    # HAUV only in the CoinGecko set, ray_pool only in GeckoTerminal's.
    record, _ = _scan(
        rpc, FakeDas(), tmp_path,
        provider_addresses={HAUV, ray_pool},
    )
    assert record["pool_count"] == 2
    assert all(p["in_provider_lists"] for p in record["pools"])
    assert record["provider_lists_complete"] is True
    ray = next(p for p in record["pools"] if p["address"] == ray_pool)
    assert ray["dex"] == "raydium"
    assert ray["pool_created_at"] == "2023-11-14T22:13:20Z"


def test_program_before_parse_cpmm_misparse_case(tmp_path):
    """INVESTIGATION §5.3: a Raydium CPMM account whose bytes would
    parse as a pumpswap pool with garbage mints must never be
    parsed — the owner program is not in scope, so no pool."""
    garbage = _pumpswap_pool_bytes(base=_pk(31), quote=_pk(32))
    rpc = FakeRpc({_pk(41): _account(RAYDIUM_CPMM, garbage)})
    _write_checkpoint(tmp_path, owners=[(_pk(41), 100)])
    record, _ = _scan(rpc, FakeDas(), tmp_path)
    assert record["status"] == "complete"
    assert record["pool_count"] == 0
    assert record["provider_lists_complete"] is True


def test_pump_fun_bonding_curve_and_other_programs_ignored(tmp_path):
    rpc = FakeRpc({_pk(42): _account(
        PUMP_FUN, _pumpswap_pool_bytes())})
    _write_checkpoint(tmp_path, owners=[(_pk(42), 100)])
    record, _ = _scan(rpc, FakeDas(), tmp_path)
    assert record["pool_count"] == 0


def test_pool_with_wrong_base_or_quote_is_not_in_scope(tmp_path):
    rpc = FakeRpc({
        _pk(51): _account(
            PUMPSWAP_PROGRAM_ID,
            _pumpswap_pool_bytes(base=OTHER_MINT)),
        _pk(52): _account(
            PUMPSWAP_PROGRAM_ID,
            _pumpswap_pool_bytes(quote=OTHER_MINT)),
    })
    _write_checkpoint(
        tmp_path, owners=[(_pk(51), 100), (_pk(52), 50)])
    record, _ = _scan(rpc, FakeDas(), tmp_path)
    assert record["pool_count"] == 0


def test_null_accounts_cannot_hide_a_pool(tmp_path):
    rpc = FakeRpc({})
    _write_checkpoint(tmp_path, owners=[(_pk(61), 100), (_pk(62), 50)])
    record, _ = _scan(rpc, FakeDas(), tmp_path)
    assert record["status"] == "complete"
    assert record["owners_scanned"] == 2
    assert record["pool_count"] == 0


def test_scan_result_pool_addresses_are_unique(tmp_path):
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    _write_checkpoint(tmp_path, owners=[(HAUV, 100), (_pk(1), 50)])
    record, _ = _scan(rpc, FakeDas(), tmp_path)
    addresses = [p["address"] for p in record["pools"]]
    assert len(addresses) == len(set(addresses))


# -- forced walk (bootstrap path) ------------------------------------------

def test_checkpoint_snapshot_mismatch_forces_live_walk(tmp_path):
    """Checkpoint from another snapshot: re-walk, scan from the
    fresh snapshot, and return the fresh census for the report."""
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    _write_checkpoint(
        tmp_path, observed="2026-12-07T10:00:00Z",
        owners=[(_pk(71), 100)])
    das = FakeDas(pages={1: [
        _das_account("acct-h", HAUV, 100),
        _das_account("acct-x", _pk(1), 50),
    ]})
    record, census_to_use = _scan(rpc, das, tmp_path)
    assert das.calls, "the forced walk must run"
    assert record["status"] == "complete"
    assert record["pool_count"] == 1
    assert record["owners_scanned"] == 2
    assert census_to_use is not None
    assert census_to_use["status"] == "complete"
    assert census_to_use["observed_at_utc"] != CENSUS_OBSERVED
    assert (
        record["census_observed_at_utc"]
        == census_to_use["observed_at_utc"]
    )


def test_no_checkpoint_forces_live_walk(tmp_path):
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    das = FakeDas(pages={1: [_das_account("acct-h", HAUV, 100)]})
    record, census_to_use = _scan(rpc, das, tmp_path)
    assert record["status"] == "complete"
    assert record["pool_count"] == 1
    assert census_to_use is not None
    assert census_to_use["status"] == "complete"


def test_forced_walk_incomplete_census_is_not_attempted(tmp_path):
    """A forced walk that cannot complete leaves the reused census
    in place (census_to_use None) and the scan not attempted."""
    rpc = FakeRpc()
    das = FakeDas(pages={})  # empty page 1... supply mismatch path
    record, census_to_use = _scan(
        rpc, das, tmp_path, supply=999,
    )
    assert record["status"] == "not_attempted"
    assert census_to_use is None
    assert rpc.multi_calls == []


def test_forced_walk_without_das_is_failed(tmp_path):
    rpc = FakeRpc()
    record, census_to_use = _scan(rpc, None, tmp_path)
    assert record["status"] == "failed"
    assert "no DAS client" in record["error"]
    assert census_to_use is None


def test_corrupt_checkpoint_falls_through_to_forced_walk(tmp_path):
    rpc = FakeRpc({HAUV: _account(
        PUMPSWAP_PROGRAM_ID,
        _pumpswap_pool_bytes(
            base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT))})
    (tmp_path / f"census-walk-{JOB_MINT}.json").write_text("{not json")
    das = FakeDas(pages={1: [_das_account("acct-h", HAUV, 100)]})
    record, census_to_use = _scan(rpc, das, tmp_path)
    assert record["status"] == "complete"
    assert record["pool_count"] == 1
    assert census_to_use is not None


# -- failures and budgets ---------------------------------------------------

def test_batch_failure_fails_the_scan_never_skips(tmp_path):
    rpc = FakeRpc(
        {HAUV: _account(PUMPSWAP_PROGRAM_ID, _pumpswap_pool_bytes())},
        fail_on_batch=1,
    )
    _write_checkpoint(tmp_path, owners=[(HAUV, 100), (_pk(1), 50)])
    record, _ = _scan(rpc, FakeDas(), tmp_path)
    assert record["status"] == "failed"
    assert record["pool_count"] == 0
    assert record["pools"] == []
    assert record["error"]


def test_batch_budget_exceeded_is_incomplete_never_partial(tmp_path):
    owners = [(_pk(100 + i), 10) for i in range(250)]
    rpc = FakeRpc()
    _write_checkpoint(tmp_path, owners=owners)
    record, _ = _scan(
        rpc, FakeDas(), tmp_path, batch_size=100, max_batches=2)
    assert record["status"] == "incomplete"
    assert record["pool_count"] == 0
    assert rpc.multi_calls == []
    assert "budget" in record["error"]


def test_batching_splits_owners_into_100s(tmp_path):
    owners = [(_pk(200 + i), 10) for i in range(250)]
    rpc = FakeRpc()
    _write_checkpoint(tmp_path, owners=owners)
    record, _ = _scan(rpc, FakeDas(), tmp_path)
    assert record["status"] == "complete"
    assert record["batches"] == 3
    assert [len(c) for c in rpc.multi_calls] == [100, 100, 50]
    assert record["owners_scanned"] == 250


def test_bad_mint_raises_value_error(tmp_path):
    with pytest.raises(ValueError):
        resolve_owner_scan(FakeRpc(), FakeDas(), "  ", pace_s=0)
