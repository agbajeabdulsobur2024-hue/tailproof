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

from tailproof.providers.solana_rpc.client import base58_decode
from tailproof.service import _collect_liquidity_lock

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
