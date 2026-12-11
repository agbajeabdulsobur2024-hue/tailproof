"""Unit tests for the liquidity-lock check (R4) — SYNTHETIC fixtures
only. These prove the collector determines locked / unlocked /
unresolved per pool from the LP mint account and the LP holder
walk, never invents a status, records mint authority as evidence
without using it as the decider, and bounds pools + pages. They
are NOT historical validation.
"""

from __future__ import annotations

import base64
import struct

import pytest

from tailproof.identity.liquidity_lock import (
    resolve_liquidity_lock,
    validate_completed_lock_record,
)
from tailproof.providers.solana_rpc.client import (
    base58_decode,
    base58_encode,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
LP_MINT = "5dgT8286qy4nRPqKid6DFZuoD8zWbbwJUdnhxWWNend5"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
HOLDER_B = "52xusPktoLA1HpgDYqoGfX2cA74f7MMbgZTL72i8GG37"
HOLDER_C = "481TtQGmm2JuAXhNG3N7HC8zEAZCnJ6oV3bLNSHd5pkJ"
# The PumpSwap program id stands in for an LP mint authority: both
# in-scope programs hold the LP mint authority under normal
# operation, so it must be recorded, never decisive.
PUMPSWAP_PROGRAM = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
SUPPLY = 1_000_000


def _mint_account(*, supply, mint_authority=None, decimals=9):
    """An 82-byte SPL mint account, base64 data as getAccountInfo returns."""
    data = bytearray(82)
    if mint_authority is not None:
        struct.pack_into("<I", data, 0, 1)
        data[4:36] = base58_decode(mint_authority)
    else:
        struct.pack_into("<I", data, 0, 0)
    struct.pack_into("<Q", data, 36, supply)
    data[44] = decimals
    data[45] = 1  # is_initialized
    struct.pack_into("<I", data, 46, 0)  # no freeze authority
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
    """Scripted RPC client: LP mint account by mint, or raises."""

    def __init__(self, accounts=None, *, fail=False):
        self.accounts = dict(accounts or {})
        self.fail = fail
        self.calls: list[str] = []

    def get_account_info(self, address):
        self.calls.append(address)
        if self.fail:
            raise RuntimeError("RPC transport failed")
        return self.accounts.get(address)


class FakeDas:
    """Scripted DAS client: pages by (mint, page), or raises."""

    def __init__(self, pages=None, *, fail_on=None):
        # pages: {(mint, page): [accounts]}; a missing page is [].
        self.pages = dict(pages or {})
        self.fail_on = fail_on  # (mint, page) that raises
        self.calls: list[tuple] = []

    def get_token_accounts(self, mint, *, page, limit):
        self.calls.append((mint, page, limit))
        if self.fail_on == (mint, page):
            raise RuntimeError("DAS transport failed")
        accounts = self.pages.get((mint, page), [])
        return {
            "last_indexed_slot": 478914654,
            "total": limit,  # the probe's trap, scripted: total = limit
            "limit": limit,
            "token_accounts": list(accounts),
        }


def _pool(**overrides):
    entry = {"address": POOL, "dex": "pumpswap", "lp_mint": LP_MINT}
    entry.update(overrides)
    return entry


def _holders_page():
    # CREATOR 500k, B 300k, C 200k — sums to SUPPLY exactly.
    return [
        _lp_account("lp-a1", CREATOR, 500_000),
        _lp_account("lp-b1", HOLDER_B, 300_000),
        _lp_account("lp-c1", HOLDER_C, 200_000),
    ]


def test_unlocked_when_lp_tokens_are_in_circulation():
    rpc = FakeRpc({LP_MINT: _mint_account(
        supply=SUPPLY, mint_authority=PUMPSWAP_PROGRAM)})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], creator_wallet=CREATOR,
        pace_s=0,
    )
    assert record["status"] == "complete"
    assert record["pools_determined"] == 1
    assert record["pools_unresolved"] == 0
    pool = record["pools"][0]
    assert pool["status"] == "unlocked"
    assert pool["lp_mint_supply"] == SUPPLY
    # Mint authority is recorded as evidence — and is NOT the
    # decider: the program holds it and the pool is still
    # unlocked, because LP tokens are in circulation.
    assert pool["lp_mint_authority"] == PUMPSWAP_PROGRAM
    assert pool["lp_holder_count"] == 3
    assert pool["lp_supply_reconciled"] is True
    assert pool["lp_walk_complete"] is True
    assert pool["lp_top_holders"][0]["owner"] == CREATOR
    assert pool["lp_top_holders"][0]["share_of_lp_supply_pct"] == 50.0
    assert pool["lp_top_holders"][0]["is_creator"] is True
    assert pool["lp_top_holders"][1]["is_creator"] is False
    assert "in circulation" in pool["reason"]
    assert "creator wallet holds" in pool["reason"]
    assert pool["evidence"] == [
        f"Solana RPC getAccountInfo for LP mint `{LP_MINT}`",
        "Helius DAS getTokenAccounts for LP mint "
        f"`{LP_MINT}`, 1 page(s) walked",
    ]
    assert pool["observed_at_utc"]
    assert validate_completed_lock_record(record, JOB_MINT) is True


def test_locked_when_every_lp_token_is_burned():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=0, mint_authority=None)})
    das = FakeDas({(LP_MINT, 1): []})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    assert record["status"] == "complete"
    pool = record["pools"][0]
    assert pool["status"] == "locked"
    assert pool["lp_mint_supply"] == 0
    assert pool["lp_holder_count"] == 0
    assert "burned" in pool["reason"]
    assert validate_completed_lock_record(record, JOB_MINT) is True


def test_unresolved_when_no_lp_mint_is_established():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool(lp_mint=None)], pace_s=0,
    )
    assert record["status"] == "failed"
    assert record["pools_determined"] == 0
    pool = record["pools"][0]
    assert pool["status"] == "unresolved"
    assert "no LP mint is established" in pool["reason"]
    assert pool["lp_mint_supply"] is None
    # No RPC/DAS call was made: nothing could be determined.
    assert rpc.calls == []
    assert das.calls == []
    assert validate_completed_lock_record(record, JOB_MINT) is False


def test_unresolved_when_mint_account_lookup_fails():
    rpc = FakeRpc(fail=True)
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    pool = record["pools"][0]
    assert pool["status"] == "unresolved"
    assert "lookup failed" in pool["reason"]
    assert das.calls == []  # the holder walk never starts


def test_unresolved_when_mint_account_is_missing():
    rpc = FakeRpc({})  # getAccountInfo returns None
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    assert record["pools"][0]["status"] == "unresolved"
    assert "not established" in record["pools"][0]["reason"]


def test_unresolved_when_mint_account_is_unparseable():
    bad = {"data": [base64.b64encode(b"short").decode(), "base64"]}
    rpc = FakeRpc({LP_MINT: bad})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    assert record["pools"][0]["status"] == "unresolved"
    assert "not a mint account" in record["pools"][0]["reason"]


def test_unresolved_when_holder_walk_fails():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas(fail_on=(LP_MINT, 1))
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    pool = record["pools"][0]
    assert pool["status"] == "unresolved"
    assert "holder walk failed" in pool["reason"]
    assert pool["lp_walk_complete"] is False


def test_unresolved_when_holder_walk_hits_the_page_budget():
    # Every page is full (1000 accounts), so the walk never sees
    # a short page: with max_pages=1 it is incomplete, never
    # certified from a partial walk.
    full = [
        _lp_account(f"lp-{i}", CREATOR, 1) for i in range(1000)
    ]
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): full, (LP_MINT, 2): full})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], max_pages=1, pace_s=0,
    )
    pool = record["pools"][0]
    assert pool["status"] == "unresolved"
    assert "walk incomplete" in pool["reason"]
    assert pool["lp_walk_complete"] is False
    assert pool["lp_holder_count"] is None


def test_unresolved_when_walk_does_not_reconcile_with_supply():
    # Holders sum to 900k against a 1,000,000 supply: a torn
    # snapshot, reported as unresolved — never certified.
    short = [
        _lp_account("lp-a1", CREATOR, 500_000),
        _lp_account("lp-b1", HOLDER_B, 300_000),
        _lp_account("lp-c1", HOLDER_C, 100_000),
    ]
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): short})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    pool = record["pools"][0]
    assert pool["status"] == "unresolved"
    assert pool["lp_supply_reconciled"] is False
    assert "does not reconcile" in pool["reason"]
    assert pool["lp_holder_count"] is None  # no count is certified


def test_walk_stops_on_short_page_and_never_trusts_total():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    # One short page ends the walk even though `total` = limit.
    assert das.calls == [(LP_MINT, 1, 1000)]
    assert record["pools"][0]["lp_walk_complete"] is True


def test_zero_balance_lp_accounts_hold_nothing():
    page = _holders_page() + [_lp_account("lp-z1", HOLDER_B, 0)]
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): page})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    pool = record["pools"][0]
    assert pool["status"] == "unlocked"
    assert pool["lp_holder_count"] == 3
    assert pool["lp_supply_reconciled"] is True


def test_mixed_pools_are_incomplete_not_failed():
    other_pool = "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ"
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT,
        pools=[_pool(), _pool(address=other_pool, lp_mint=None)],
        pace_s=0,
    )
    assert record["status"] == "incomplete"
    assert record["pools_determined"] == 1
    assert record["pools_unresolved"] == 1
    assert [p["status"] for p in record["pools"]] == [
        "unlocked", "unresolved",
    ]


def test_pool_cap_counts_skipped_pools():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    pools = [
        _pool(address=f"pool-{i:02d}") for i in range(3)
    ]
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=pools, max_pools=2, pace_s=0,
    )
    assert record["pools_attempted"] == 2
    assert record["pools_skipped"] == 1
    assert len(record["pools"]) == 2


def test_no_pools_is_not_attempted():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(rpc, das, JOB_MINT, pools=[])
    assert record["status"] == "not_attempted"
    assert "no pools were supplied" in record["error"]
    assert rpc.calls == [] and das.calls == []


def test_no_usable_clients_is_not_attempted():
    record = resolve_liquidity_lock(
        object(), object(), JOB_MINT, pools=[_pool()],
    )
    assert record["status"] == "not_attempted"
    assert "no Solana RPC account read" in record["error"]


def test_bad_mint_raises_value_error_only():
    rpc = FakeRpc()
    das = FakeDas()
    with pytest.raises(ValueError, match="mint address is empty"):
        resolve_liquidity_lock(rpc, das, "  ", pools=[_pool()])


def test_bad_budgets_raise_value_error():
    rpc = FakeRpc()
    das = FakeDas()
    with pytest.raises(ValueError, match="max_pools"):
        resolve_liquidity_lock(rpc, das, JOB_MINT, pools=[_pool()],
                               max_pools=0)
    with pytest.raises(ValueError, match="max_pages"):
        resolve_liquidity_lock(rpc, das, JOB_MINT, pools=[_pool()],
                               max_pages=0)


def test_every_pool_result_carries_the_locker_limitation():
    rpc = FakeRpc({LP_MINT: _mint_account(supply=SUPPLY)})
    das = FakeDas({(LP_MINT, 1): _holders_page()})
    record = resolve_liquidity_lock(
        rpc, das, JOB_MINT, pools=[_pool()], pace_s=0,
    )
    assert "locker-program registry" in record["pools"][0]["limitation"]
    assert base58_encode(base58_decode(LP_MINT)) == LP_MINT
