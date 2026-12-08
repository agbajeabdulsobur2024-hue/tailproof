"""Tests for the owner-scan wiring in the service layer —
SYNTHETIC fixtures + stub clients only. Covered: the scan is
collected on the normal path (after the census and the
GeckoTerminal cross-check) and NOT on the degraded path; a fresh
prior scan record computed from the same census snapshot is
reused with zero RPC calls; no getMultipleAccounts method means
no scan ran; a forced live walk (bootstrap path) returns the
fresh census for the report; the scan record reaches the report
and the §10 fact. They are NOT historical validation.
"""

from __future__ import annotations

import base64
import json
import struct
from datetime import datetime, timezone

from tailproof.experiments.evidence import EvidenceStore
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
)
from tailproof.providers.solana_rpc.client import (
    base58_decode,
    base58_encode,
)
from tailproof.service import _collect_owner_scan, check_mint

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
HAUV_BASE_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
HAUV_QUOTE_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
PUMPSWAP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"

OWNER_A = "OwnerA11111111111111111111111111111111111"
OWNER_B = "OwnerB11111111111111111111111111111111111"
OWNER_C = "OwnerC11111111111111111111111111111111111"
OWNER_D = "OwnerD11111111111111111111111111111111111"
OWNER_FILLER = "OwnerFiller11111111111111111111111111111"
# Page 1 (1000 accounts): A 300k+200k, B 300k, 997 filler x1.
# Page 2 (short): C 200k, D 0, HAUV 1,000,000. Non-zero sum
# 2,000,997; holders A, B, C, filler, HAUV = 5.
SUPPLY = 2_000_997


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _account(address, owner, amount):
    return {
        "address": address, "mint": JOB_MINT, "owner": owner,
        "amount": amount, "delegated_amount": 0, "frozen": False,
    }


def _pages():
    page1 = [
        _account("acct-a1", OWNER_A, 300_000),
        _account("acct-a2", OWNER_A, 200_000),
        _account("acct-b1", OWNER_B, 300_000),
    ]
    page1 += [
        _account(f"acct-f{i:03d}", OWNER_FILLER, 1)
        for i in range(997)
    ]
    page2 = [
        _account("acct-c1", OWNER_C, 200_000),
        _account("acct-d1", OWNER_D, 0),
        _account("acct-hauv", JOB_POOL, 1_000_000),
    ]
    assert len(page1) == 1000
    return {1: page1, 2: page2}


class FakeDas:
    def __init__(self, *, fail=False):
        self.fail = fail
        self.calls: list[tuple] = []

    def get_token_accounts(self, mint, *, page, limit):
        self.calls.append((mint, page, limit))
        if self.fail:
            raise RuntimeError("DAS transport failed")
        return {
            "last_indexed_slot": 478914654,
            "total": limit,
            "limit": limit,
            "token_accounts": list(_pages().get(page, [])),
        }


def _pk(seed: int) -> str:
    """A deterministic synthetic 32-byte pubkey."""
    return base58_encode(bytes([seed % 256]) * 32)


def _pumpswap_pool_bytes():
    data = bytearray(244)
    for offset, mint in (
        (43, JOB_MINT), (75, WSOL),
        (107, _pk(7)),
        (139, HAUV_BASE_VAULT), (171, HAUV_QUOTE_VAULT),
    ):
        data[offset:offset + 32] = base58_decode(mint)
    return bytes(data)


def _token_account_bytes(mint: str, amount: int) -> bytes:
    data = bytearray(165)
    data[0:32] = base58_decode(mint)
    data[32:64] = base58_decode(
        "Owner1111111111111111111111111111111111111")
    struct.pack_into("<Q", data, 64, amount)
    return bytes(data)


class StubRpc:
    """Minimal RPC stub: mint facts, largest accounts, owner scan."""

    def __init__(self, *, supply=SUPPLY, with_scan=True):
        self._supply = supply
        self._with_scan = with_scan
        self.multi_calls: list[list[str]] = []

    def get_mint_info(self, mint):
        return {
            "supply": self._supply,
            "decimals": 6,
            "is_initialized": True,
            "mint_authority": None,
            "freeze_authority": None,
            "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        }

    def get_token_largest_accounts(self, mint):
        return {
            "slot": 478914654,
            "accounts": [
                {"address": "acct-hauv", "amount": 1_000_000,
                 "decimals": 6, "ui_amount": 1.0},
            ],
        }

    def get_multiple_accounts(self, addresses):
        self.multi_calls.append(list(addresses))
        out = []
        for address in addresses:
            if address == JOB_POOL:
                out.append({
                    "data": [base64.b64encode(
                        _pumpswap_pool_bytes()).decode(), "base64"],
                    "executable": False,
                    "lamports": 1000000,
                    "owner": PUMPSWAP,
                    "rentEpoch": 1,
                })
            else:
                out.append(None)
        return out

    def get_account_info(self, address):
        if address == HAUV_BASE_VAULT:
            mint, amount = JOB_MINT, 28_013_694_880_000
        elif address == HAUV_QUOTE_VAULT:
            mint, amount = WSOL, 5_000_000_000
        else:
            return None
        return {
            "data": [base64.b64encode(
                _token_account_bytes(mint, amount)).decode(), "base64"],
            "executable": False,
            "lamports": 1000000,
            "owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            "rentEpoch": 1,
        }


class NoScanRpc(StubRpc):
    """RPC stub without getMultipleAccounts: no scan can run."""

    get_multiple_accounts = None


class StubCoinGecko:
    """Minimal CoinGecko stub: one identified-only pool, so the
    normal path stops at 'no measurable pool' without Route C."""

    def get_token(self, network, mint):
        return {"name": "JOB", "symbol": "JOB", "decimals": 6}

    def get_token_pools(self, mint, **kw):
        pool = TokenPool(
            address=JOB_POOL, name="JOB / USDC", dex="pumpswap",
            base_token_address=JOB_MINT, quote_token_address=USDC,
            pool_created_at="2026-10-27T19:13:00Z",
            fdv_usd="100000", reserve_in_usd="50000",
            queried_mint=JOB_MINT)
        return TokenPoolsResult(mint=mint, pools=[pool],
                                pages_fetched=1, complete=True)


def _census_record(*, observed=None, status="complete"):
    return {
        "status": status,
        "mint": JOB_MINT,
        "holder_count": 5 if status == "complete" else None,
        "account_count": 1003,
        "zero_balance_account_count": 1,
        "distinct_owners_all": 6,
        "non_zero_supply_sum_raw": SUPPLY,
        "supply": SUPPLY,
        "supply_match": True,
        "supply_known": True,
        # Non-empty: DEFECT-1 (8 Dec 2026) made a complete record
        # naming holders unreusable unless it carries its top-owner
        # list, so a distribution-less fixture is re-walked live.
        "top_owners": [
            {"owner": OWNER_A, "amount_raw": 500_000,
             "account_addresses": ["acct-a1"]},
        ],
        "pages_walked": 2,
        "pages_walked_this_run": 0,
        "walk_complete": True,
        "last_indexed_slot": 478914654,
        "observed_at_utc": observed or _now_iso(),
        "retrieved_from": "live_walk",
        "error": None,
    }


def _fresh_prior_scan_record(*, census_observed):
    return {
        "status": "complete",
        "mint": JOB_MINT,
        "pools": [],
        "pool_count": 0,
        "on_chain_only_count": 0,
        "in_provider_lists_count": 0,
        "provider_lists_complete": True,
        "owners_scanned": 6,
        "batches": 1,
        "census_observed_at_utc": census_observed,
        "observed_at_utc": _now_iso(),
        "retrieved_from": "live_scan",
        "error": None,
        "coverage": "coverage statement",
    }


# -- _collect_owner_scan -----------------------------------------------

def test_collect_returns_none_without_get_multiple_accounts(tmp_path):
    census = _census_record()
    scan, census_to_use = _collect_owner_scan(
        NoScanRpc(), FakeDas(), JOB_MINT, census_record=census,
        checkpoint_dir=tmp_path,
    )
    assert scan is None
    assert census_to_use is census


def test_collect_scans_from_the_matching_checkpoint(tmp_path):
    rpc = StubRpc()
    das = FakeDas()
    # The census walk first, so its checkpoint exists for the scan.
    from tailproof.service import _collect_holder_census
    census = _collect_holder_census(
        das, JOB_MINT, checkpoint_dir=tmp_path, supply=SUPPLY)
    assert census["status"] == "complete"
    das_calls_before = len(das.calls)
    scan, census_to_use = _collect_owner_scan(
        rpc, das, JOB_MINT, census_record=census,
        checkpoint_dir=tmp_path,
        provider_addresses={JOB_POOL},
    )
    assert scan is not None
    assert scan["status"] == "complete"
    assert scan["pool_count"] == 1
    assert scan["pools"][0]["address"] == JOB_POOL
    assert scan["pools"][0]["in_provider_lists"] is True
    assert scan["provider_lists_complete"] is True
    assert scan["owners_scanned"] == 6
    assert len(das.calls) == das_calls_before  # no forced walk
    assert census_to_use is census
    assert len(rpc.multi_calls) == 1


def test_collect_forced_walk_returns_fresh_census(tmp_path):
    """Stale checkpoint (another snapshot): the scan forces a live
    walk and returns the fresh census for the report."""
    rpc = StubRpc()
    das = FakeDas()
    stale = (tmp_path / f"census-walk-{JOB_MINT}.json")
    stale.write_text(json.dumps({
        "status": "complete", "mint": JOB_MINT,
        "observed_at_utc": "2026-12-07T10:00:00Z",
        "owner_totals": [
            {"owner": OWNER_A, "amount_raw": 500_000,
             "account_addresses": ["acct-a1"]},
        ],
    }))
    census = _census_record()
    scan, census_to_use = _collect_owner_scan(
        rpc, das, JOB_MINT, census_record=census,
        checkpoint_dir=tmp_path, supply=SUPPLY,
        provider_addresses={JOB_POOL},
    )
    assert scan is not None
    assert scan["status"] == "complete"
    assert scan["pool_count"] == 1
    assert das.calls, "the forced walk must run"
    assert census_to_use is not None
    assert census_to_use is not census
    assert census_to_use["status"] == "complete"
    assert (
        scan["census_observed_at_utc"]
        == census_to_use["observed_at_utc"]
    )


# -- check_mint: normal path --------------------------------------------

def test_normal_path_collects_the_owner_scan(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
    )
    assert outcome.status == "completed"
    scan = outcome.report.data["owner_scan"]
    assert scan is not None
    assert scan["status"] == "complete"
    assert scan["pool_count"] == 1
    assert scan["pools"][0]["address"] == JOB_POOL
    assert scan["pools"][0]["in_provider_lists"] is True
    assert scan["owners_scanned"] == 6
    assert len(rpc.multi_calls) == 1
    fact = next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "pool_list_completeness"
    )
    assert fact["classification"] == "OBSERVED"
    assert "1 in-scope pool(s) found on-chain" in fact["value"]
    assert JOB_POOL in outcome.report.markdown
    assert "in provider lists" in outcome.report.markdown


def test_normal_path_reuses_a_fresh_prior_scan_record(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    observed = _now_iso()
    census = _census_record(observed=observed)
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
        prior_census_record=census,
        prior_owner_scan_record=_fresh_prior_scan_record(
            census_observed=observed),
    )
    assert outcome.status == "completed"
    assert len(das.calls) == 0
    assert rpc.multi_calls == []
    scan = outcome.report.data["owner_scan"]
    assert scan is not None
    assert scan["retrieved_from"] == "prior_investigation_record"


def test_normal_path_without_get_multiple_accounts_has_no_scan(tmp_path):
    cg = StubCoinGecko()
    rpc = NoScanRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
    )
    assert outcome.status == "completed"
    assert outcome.report.data["owner_scan"] is None
    fact = next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "pool_list_completeness"
    )
    assert fact["classification"] == "UNKNOWN"
    assert "no owner scan ran" in fact["value"]


# -- check_mint: degraded path ------------------------------------------

def test_degraded_path_runs_no_owner_scan(tmp_path):
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=None, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
        coingecko_block_reason="budget block",
    )
    assert outcome.report.data["owner_scan"] is None
    assert rpc.multi_calls == []
