"""Tests for the liquidity-lock wiring in the service layer —
SYNTHETIC fixtures + stub clients only. Covered: the helper
returns None with no pools or no usable clients; it returns the
collector record on success (unlocked / locked / unresolved per
pool); a failing resolver is a failed record, never a crash. They
are NOT historical validation.
"""

from __future__ import annotations

import base64
import struct

from tailproof.experiments.evidence import EvidenceStore
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
)
from tailproof.providers.solana_rpc.client import (
    base58_decode,
    base58_encode,
)
from tailproof.service import _collect_liquidity_lock, check_mint

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
LP_MINT = "5dgT8286qy4nRPqKid6DFZuoD8zWbbwJUdnhxWWNend5"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
HOLDER_B = "52xusPktoLA1HpgDYqoGfX2cA74f7MMbgZTL72i8GG37"
SUPPLY = 1_000_000


def _mint_account(*, supply, mint_authority=None):
    data = bytearray(82)
    if mint_authority is not None:
        struct.pack_into("<I", data, 0, 1)
        data[4:36] = base58_decode(mint_authority)
    else:
        struct.pack_into("<I", data, 0, 0)
    struct.pack_into("<Q", data, 36, supply)
    data[44] = 9
    data[45] = 1
    struct.pack_into("<I", data, 46, 0)
    return {
        "data": [base64.b64encode(bytes(data)).decode(), "base64"],
        "executable": False,
        "lamports": 1,
        "owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        "rentEpoch": 0,
    }


def _lp_account(address, owner, amount):
    return {
        "address": address,
        "mint": LP_MINT,
        "owner": owner,
        "amount": amount,
        "delegated_amount": 0,
        "frozen": False,
    }


class FakeRpc:
    def __init__(self, accounts=None):
        self.accounts = dict(accounts or {})

    def get_account_info(self, address):
        return self.accounts.get(address)


class FakeDas:
    def __init__(self, pages=None):
        self.pages = dict(pages or {})

    def get_token_accounts(self, mint, *, page, limit):
        return {
            "last_indexed_slot": 478914654,
            "total": limit,
            "limit": limit,
            "token_accounts": list(self.pages.get((mint, page), [])),
        }


def _pool(**overrides):
    entry = {"address": POOL, "dex": "pumpswap", "lp_mint": LP_MINT}
    entry.update(overrides)
    return entry


def test_collect_returns_none_without_pools():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): []})
    assert _collect_liquidity_lock(rpc, das, JOB_MINT, pools=[]) is None
    assert _collect_liquidity_lock(rpc, das, JOB_MINT) is None


def test_collect_returns_none_without_any_client():
    assert (
        _collect_liquidity_lock(None, None, JOB_MINT, pools=[_pool()])
        is None
    )


def test_collect_returns_unlocked_record_on_success():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): [
        _lp_account("lp-a1", CREATOR, 600_000),
        _lp_account("lp-b1", HOLDER_B, 400_000),
    ]})
    record = _collect_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], creator_wallet=CREATOR,
    )
    assert record is not None
    assert record["status"] == "complete"
    assert record["mint"] == JOB_MINT
    assert record["pools"][0]["status"] == "unlocked"
    assert record["pools"][0]["lp_top_holders"][0]["is_creator"] is True


def test_collect_returns_locked_record_when_supply_is_zero():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=0)})
    das = FakeDas({(LP_MINT, 1): []})
    record = _collect_liquidity_lock(rpc, das, JOB_MINT, pools=[_pool()])
    assert record is not None
    assert record["status"] == "complete"
    assert record["pools"][0]["status"] == "locked"


def test_collect_returns_failed_record_when_resolver_raises(monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("resolver exploded")

    # The service helper imports the resolver name directly, so
    # patch it on the service module.
    import tailproof.service as service_module

    monkeypatch.setattr(
        service_module, "resolve_liquidity_lock", _boom,
    )
    record = _collect_liquidity_lock(
        FakeRpc(), FakeDas(), JOB_MINT, pools=[_pool()],
    )
    assert record is not None
    assert record["status"] == "failed"
    assert record["error"] == "liquidity-lock lookup failed"
    assert record["pools"] == []


# -- check_mint: normal + degraded paths ----------------------------------
# The owner-scan stubs below mirror
# tests/unit/test_owner_scan_service.py: the census pages name the
# pool as an owner (acct-hauv), the getMultipleAccounts stub
# returns the PumpSwap pool account for it, and the pool bytes
# carry _pk(7) as the LP mint. The LP mint account has supply 0,
# so the pool determines "locked" — the probe result for JOB.

WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
HAUV_BASE_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
HAUV_QUOTE_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
PUMPSWAP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
SCAN_LP_MINT = base58_encode(bytes([7]) * 32)
OWNER_A = "OwnerA11111111111111111111111111111111111"
OWNER_B = "OwnerB11111111111111111111111111111111111"
OWNER_C = "OwnerC11111111111111111111111111111111111"
OWNER_D = "OwnerD11111111111111111111111111111111111"
OWNER_FILLER = "OwnerFiller11111111111111111111111111111"
# Page 1 (1000 accounts): A 300k+200k, B 300k, 997 filler x1.
# Page 2 (short): C 200k, D 0, the pool 1,000,000. Non-zero sum
# 2,000,997; holders A, B, C, filler, pool = 5.
CENSUS_SUPPLY = 2_000_997


def _census_account(address, owner, amount):
    return {
        "address": address, "mint": JOB_MINT, "owner": owner,
        "amount": amount, "delegated_amount": 0, "frozen": False,
    }


def _census_pages():
    page1 = [
        _census_account("acct-a1", OWNER_A, 300_000),
        _census_account("acct-a2", OWNER_A, 200_000),
        _census_account("acct-b1", OWNER_B, 300_000),
    ]
    page1 += [
        _census_account(f"acct-f{i:03d}", OWNER_FILLER, 1)
        for i in range(997)
    ]
    page2 = [
        _census_account("acct-c1", OWNER_C, 200_000),
        _census_account("acct-d1", OWNER_D, 0),
        _census_account("acct-hauv", POOL, 1_000_000),
    ]
    assert len(page1) == 1000
    return {1: page1, 2: page2}


class RoutingFakeDas:
    """DAS client routing by mint: census pages for the token
    mint, an empty first page for any LP mint (no LP holders)."""

    def __init__(self):
        self.calls: list[tuple] = []

    def get_token_accounts(self, mint, *, page, limit):
        self.calls.append((mint, page, limit))
        if mint == JOB_MINT:
            return {
                "last_indexed_slot": 478914654,
                "total": limit,
                "limit": limit,
                "token_accounts": list(_census_pages().get(page, [])),
            }
        return {
            "last_indexed_slot": 478914654,
            "total": 0,
            "limit": limit,
            "token_accounts": [],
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


class ScanStubRpc:
    """Minimal RPC stub: mint facts, largest accounts, owner scan,
    LP mint account (supply 0 — the pool is locked)."""

    def __init__(self, *, lp_supply=0):
        self._lp_supply = lp_supply
        self.multi_calls: list[list[str]] = []

    def get_mint_info(self, mint):
        return {
            "supply": CENSUS_SUPPLY,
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
            if address == POOL:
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
        elif address == SCAN_LP_MINT:
            return _mint_account(
                supply=self._lp_supply, mint_authority=POOL,
            )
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


class NoScanRpc(ScanStubRpc):
    """RPC stub without getMultipleAccounts: no scan can run."""

    get_multiple_accounts = None


class DiscoveryStubRpc(ScanStubRpc):
    """RPC stub with on-chain pool discovery (PumpSwap only)."""

    def get_program_accounts(self, program_id, filters):
        if program_id == PUMPSWAP:
            return [{
                "pubkey": POOL,
                "account": {
                    "data": [base64.b64encode(
                        _pumpswap_pool_bytes()).decode(), "base64"],
                    "executable": False,
                    "lamports": 1000000,
                    "owner": PUMPSWAP,
                    "rentEpoch": 1,
                },
            }]
        return []


class StubCoinGecko:
    """Minimal CoinGecko stub: one identified-only pool, so the
    normal path stops at 'no measurable pool' without Route C."""

    def get_token(self, network, mint):
        return {"name": "JOB", "symbol": "JOB", "decimals": 6}

    def get_token_pools(self, mint, **kw):
        pool = TokenPool(
            address=POOL, name="JOB / USDC", dex="pumpswap",
            base_token_address=JOB_MINT, quote_token_address=USDC,
            pool_created_at="2026-10-27T19:13:00Z",
            fdv_usd="100000", reserve_in_usd="50000",
            queried_mint=JOB_MINT)
        return TokenPoolsResult(mint=mint, pools=[pool],
                                pages_fetched=1, complete=True)


def _lock_fact(outcome):
    return next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "liquidity_lock"
    )


def test_normal_path_collects_the_lock_from_the_owner_scan(tmp_path):
    cg = StubCoinGecko()
    rpc = ScanStubRpc()
    das = RoutingFakeDas()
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
    assert scan["pools"][0]["lp_mint"] == SCAN_LP_MINT
    lock = outcome.report.data["liquidity_lock"]
    assert lock is not None
    assert lock["status"] == "complete"
    assert lock["pools_attempted"] == 1
    assert lock["pools_determined"] == 1
    assert lock["pools_unresolved"] == 0
    assert lock["pools"][0]["pool"] == POOL
    assert lock["pools"][0]["status"] == "locked"
    assert lock["pools"][0]["lp_mint_supply"] == 0
    assert lock["pools"][0]["lp_holder_count"] == 0
    assert lock["pools"][0]["lp_supply_reconciled"] is True
    fact = _lock_fact(outcome)
    assert fact["classification"] == "OBSERVED"
    assert "Locked" in fact["value"]
    assert POOL in fact["value"]
    assert "all LP tokens burned" in fact["value"]
    assert "Locked" in outcome.report.markdown


def test_normal_path_without_an_owner_scan_has_no_lock(tmp_path):
    cg = StubCoinGecko()
    rpc = NoScanRpc()
    das = RoutingFakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
    )
    assert outcome.status == "completed"
    assert outcome.report.data["owner_scan"] is None
    assert outcome.report.data["liquidity_lock"] is None
    fact = _lock_fact(outcome)
    assert fact["classification"] == "UNKNOWN"
    assert fact["value"] == "UNKNOWN"


def test_degraded_path_collects_the_lock_from_discovery(tmp_path):
    rpc = DiscoveryStubRpc()
    das = RoutingFakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=None, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
        coingecko_block_reason="budget block",
    )
    assert outcome.status == "completed"
    assert outcome.report.data["degraded_mode"] is True
    lock = outcome.report.data["liquidity_lock"]
    assert lock is not None
    assert lock["status"] == "complete"
    assert lock["pools_attempted"] == 1
    assert lock["pools"][0]["pool"] == POOL
    assert lock["pools"][0]["status"] == "locked"
    fact = _lock_fact(outcome)
    assert fact["classification"] == "OBSERVED"
    assert "Locked" in fact["value"]


def test_degraded_legacy_path_has_no_lock(tmp_path):
    rpc = NoScanRpc()
    das = RoutingFakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=None, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
        coingecko_block_reason="budget block",
    )
    # No get_program_accounts on the stub: the legacy
    # could_not_run path — no pools were discovered, so no
    # lock check ran.
    assert outcome.status == "could_not_run"
    assert outcome.report.data["liquidity_lock"] is None
    fact = _lock_fact(outcome)
    assert fact["classification"] == "UNKNOWN"
    assert fact["value"] == "UNKNOWN"
