"""Tests for the intervening-activity walk driver (Track B) —
SYNTHETIC fixtures + mocked RPC only. These prove the walk runs;
they are NOT historical validation.

Covered: the empty-window exemption (no in-window vault tx at
all); in-window trade / deposit / unknown classification; walk
incompleteness (page cap, row without blockTime, failed tx fetch)
failing loud as APPROXIMATE-never-EXACT; deposit-detection
attestation gating by program; signature pages saved write-once.

Known defect found by Track B reproduction and fixed by Track A
during this milestone (see ``test_same_second_successor_is_not_invisible``):
a vault transaction in the SAME SECOND as the boundary, after it
in slot order, was invisible to the walk — the (boundary, T]
filter compared blockTime only, so the walk reported
``boundary_verified_onchain_last=True`` (and a complete walk)
while a later same-second vault transaction was never examined.
The fix makes the lower bound inclusive (``until`` is exclusive,
so a row sharing the boundary's second is a genuine successor);
the test below is the regression test for it.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tailproof.liquidity.walk import walk_pool_vaults
from tailproof.population.pumpswap import _b58encode

WSOL_MINT = "So11111111111111111111111111111111111111112"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
PUMPSWAP_PROGRAM_ID = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
T_BOUNDARY = 1793214724  # boundary block time (seconds)
T_HORIZON = T_BOUNDARY + 100

DEPOSIT_DISC = bytes.fromhex("f223c68952e1f2b6")


def _row(sig, *, slot, index, block_time):
    return {"signature": sig, "slot": slot, "transactionIndex": index,
            "blockTime": block_time, "memo": None, "err": None}


def _tx(sig, *, slot, block_time, instructions, pre, post, err=None):
    keys = [POOL, SOL_VAULT, TOK_VAULT, TOKEN, WSOL_MINT]

    def _balances(mapping):
        out = []
        for addr, ui in mapping.items():
            out.append({
                "accountIndex": keys.index(addr),
                "mint": WSOL_MINT if addr == SOL_VAULT else TOKEN,
                "owner": POOL,
                "uiTokenAmount": {"amount": "0", "uiAmountString": ui,
                                  "decimals": 9},
            })
        return out

    return {
        "slot": slot,
        "blockTime": block_time,
        "transaction": {
            "signatures": [sig],
            "message": {"accountKeys": keys,
                        "instructions": instructions},
        },
        "meta": {
            "err": err,
            "preTokenBalances": _balances(pre),
            "postTokenBalances": _balances(post),
            "innerInstructions": [],
            "preBalances": [0] * len(keys),
            "postBalances": [0] * len(keys),
        },
    }


def _deposit_tx(sig, *, slot, block_time):
    """Synthetic PumpSwap deposit: both vaults up + deposit discriminator."""
    keys = [POOL, "globalcfg", "user", TOKEN, WSOL_MINT, "lpmint",
            "userbase", "userquote", "userlp", TOK_VAULT, SOL_VAULT,
            "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
            "GS4CU59F31iL7aR2Q8zVS8DRrcRnXX1yjQ66TqNVQnaR",
            PUMPSWAP_PROGRAM_ID]
    data = _b58encode(DEPOSIT_DISC + (1000).to_bytes(8, "little")
                      + (2000).to_bytes(8, "little")
                      + (3000).to_bytes(8, "little"))
    return {
        "slot": slot,
        "blockTime": block_time,
        "transaction": {
            "signatures": [sig],
            "message": {"accountKeys": keys, "instructions": [
                {"programId": PUMPSWAP_PROGRAM_ID, "accounts": keys,
                 "data": data}]},
        },
        "meta": {
            "err": None,
            "preTokenBalances": [
                {"accountIndex": keys.index(SOL_VAULT), "mint": WSOL_MINT,
                 "owner": POOL,
                 "uiTokenAmount": {"amount": "0", "uiAmountString": "100.0",
                                   "decimals": 9}},
                {"accountIndex": keys.index(TOK_VAULT), "mint": TOKEN,
                 "owner": POOL,
                 "uiTokenAmount": {"amount": "0", "uiAmountString": "100.0",
                                   "decimals": 6}},
            ],
            "postTokenBalances": [
                {"accountIndex": keys.index(SOL_VAULT), "mint": WSOL_MINT,
                 "owner": POOL,
                 "uiTokenAmount": {"amount": "0", "uiAmountString": "101.0",
                                   "decimals": 9}},
                {"accountIndex": keys.index(TOK_VAULT), "mint": TOKEN,
                 "owner": POOL,
                 "uiTokenAmount": {"amount": "0", "uiAmountString": "110.0",
                                   "decimals": 6}},
            ],
            "innerInstructions": [],
            "preBalances": [0] * len(keys),
            "postBalances": [0] * len(keys),
        },
    }


class StubRpc:
    """Mocked RPC: scripted signature pages per vault + tx map."""

    def __init__(self, pages, txs=None, tx_errors=None):
        # pages: list of pages returned in call order across vaults.
        self._pages = list(pages)
        self._txs = txs or {}
        self._tx_errors = tx_errors or {}
        self.calls_made = 0

    def call(self, method, params):
        assert method == "getSignaturesForAddress"
        self.calls_made += 1
        if not self._pages:
            raise AssertionError("unexpected page fetch")
        return self._pages.pop(0)

    def get_transaction(self, signature, **kw):
        if signature in self._tx_errors:
            raise self._tx_errors[signature]
        if signature not in self._txs:
            raise AssertionError(f"unexpected get_transaction {signature}")
        return self._txs[signature]


def _walk(rpc, *, program="pumpswap", boundary_time=T_BOUNDARY,
          horizon=T_HORIZON, store=None):
    return walk_pool_vaults(
        rpc, pool=POOL, token_mint=TOKEN,
        sol_vault=SOL_VAULT, token_vault=TOK_VAULT,
        boundary_signature="sigboundary",
        boundary_block_time_unix=boundary_time, horizon_unix=horizon,
        program=program, store=store)


def test_empty_window_is_complete_with_onchain_last_true():
    """No in-window vault transaction at all: the walk is complete,
    the boundary is the on-chain-last vault tx, and the D-21
    empty-window exemption applies (no deposit detection needed
    for nothing to classify)."""
    rpc = StubRpc([[], []])
    walk = _walk(rpc)
    assert walk.walk_complete is True
    assert walk.walk_reasons == []
    assert walk.in_window_signatures == 0
    assert walk.boundary_verified_onchain_last is True
    assert walk.intervening_check_partial is False
    assert walk.deposit_detection_verified is True  # pumpswap attested
    assert walk.events == []


def test_in_window_trade_is_classified_and_boundary_not_last():
    trade_tx = _tx("sig-trade", slot=462590061, block_time=T_BOUNDARY + 10,
                   instructions=[
                       {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                        "parsed": {"type": "transfer"}}],
                   pre={SOL_VAULT: "100.0", TOK_VAULT: "100.0"},
                   post={SOL_VAULT: "100.0", TOK_VAULT: "100.0"})
    rpc = StubRpc(
        [[_row("sig-trade", slot=462590061, index=2,
               block_time=T_BOUNDARY + 10)], [],
         [], []],
        txs={"sig-trade": trade_tx})
    walk = _walk(rpc)
    assert walk.walk_complete is True
    assert walk.in_window_signatures == 1
    assert walk.boundary_verified_onchain_last is False
    assert walk.lp_event_count == 0
    assert len(walk.events) == 1


def test_in_window_deposit_is_found_and_counted_as_lp_event():
    deposit = _deposit_tx("sig-deposit", slot=462590061,
                          block_time=T_BOUNDARY + 10)
    rpc = StubRpc(
        [[_row("sig-deposit", slot=462590061, index=2,
               block_time=T_BOUNDARY + 10)], [],
         [], []],
        txs={"sig-deposit": deposit})
    walk = _walk(rpc)
    assert walk.walk_complete is True
    assert walk.in_window_signatures == 1
    assert walk.lp_event_count == 1
    assert walk.events[0]["kind"] == "deposit"
    assert walk.events[0]["has_lp_event"] is True
    assert walk.boundary_verified_onchain_last is False


def test_in_window_unexplained_vault_move_is_unknown():
    tx = _tx("sig-weird", slot=462590061, block_time=T_BOUNDARY + 10,
             instructions=[
                 {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                  "parsed": {"type": "transfer"}}],
             pre={SOL_VAULT: "100.0", TOK_VAULT: "100.0"},
             post={SOL_VAULT: "105.0", TOK_VAULT: "100.0"})
    rpc = StubRpc(
        [[_row("sig-weird", slot=462590061, index=2,
               block_time=T_BOUNDARY + 10)], [],
         [], []],
        txs={"sig-weird": tx})
    walk = _walk(rpc)
    assert walk.walk_complete is True
    assert walk.unknown_count == 1
    assert walk.events[0]["kind"] == "unknown"


def test_page_cap_is_incomplete_never_silent(monkeypatch):
    """100 full pages without exhaustion: the walk stops at the cap
    and says so — the un-walked remainder may hide a deposit."""
    monkeypatch.setattr("time.sleep", lambda s: None)
    # Rows pre-date the boundary (out of window, so no tx is fetched):
    # the cap, not the classification, is what this test exercises.
    full = [_row(f"sig{i:04d}", slot=462590000 + i, index=0,
                 block_time=T_BOUNDARY - 1000) for i in range(1000)]
    # Vault 1: 100 full pages, then the cap stops it. Vault 2: empty.
    rpc = StubRpc([full] * 100 + [[], []])
    walk = _walk(rpc)
    assert walk.walk_complete is False
    assert walk.intervening_check_partial is True
    assert any("page cap" in r for r in walk.walk_reasons)


def test_row_without_blocktime_is_incomplete():
    rpc = StubRpc(
        [[_row("sig-nobt", slot=462590061, index=2, block_time=None)],
         [], [], []])
    walk = _walk(rpc)
    assert walk.walk_complete is False
    assert walk.intervening_check_partial is True
    assert any("missing blockTime" in r for r in walk.walk_reasons)


def test_failed_tx_fetch_is_incomplete_but_other_txs_classified():
    from tailproof.providers.solana_rpc.client import TransactionNotFoundError
    trade_tx = _tx("sig-trade", slot=462590061, block_time=T_BOUNDARY + 10,
                   instructions=[
                       {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                        "parsed": {"type": "transfer"}}],
                   pre={SOL_VAULT: "100.0", TOK_VAULT: "100.0"},
                   post={SOL_VAULT: "100.0", TOK_VAULT: "100.0"})
    rpc = StubRpc(
        [[_row("sig-gone", slot=462590061, index=1,
               block_time=T_BOUNDARY + 5),
          _row("sig-trade", slot=462590061, index=2,
               block_time=T_BOUNDARY + 10)], [],
         [], []],
        txs={"sig-trade": trade_tx},
        tx_errors={"sig-gone": TransactionNotFoundError("null result")})
    walk = _walk(rpc)
    assert walk.walk_complete is False
    assert walk.intervening_check_partial is True
    assert any("sig-gone"[:12] in r or "fetch failed" in r
               for r in walk.walk_reasons)
    assert len(walk.events) == 1  # the fetchable tx was still classified


def test_deposit_detection_verified_only_for_attested_programs():
    rpc = StubRpc([[], []])
    assert _walk(rpc, program="pumpswap").deposit_detection_verified is True
    assert _walk(StubRpc([[], []]),
                 program="raydium_amm_v4").deposit_detection_verified is True
    unattested = _walk(StubRpc([[], []]), program=None)
    assert unattested.deposit_detection_verified is False
    assert unattested.deposit_detection_program is None
    unknown = _walk(StubRpc([[], []]), program="raydium_cpmm")
    assert unknown.deposit_detection_verified is False


def test_signature_pages_saved_write_once(tmp_path):
    from tailproof.experiments.evidence import EvidenceStore
    store = EvidenceStore(tmp_path / "evidence")
    rows = [_row("sig-trade", slot=462590061, index=2,
                 block_time=T_BOUNDARY + 10)]
    trade_tx = _tx("sig-trade", slot=462590061, block_time=T_BOUNDARY + 10,
                   instructions=[
                       {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                        "parsed": {"type": "transfer"}}],
                   pre={SOL_VAULT: "100.0", TOK_VAULT: "100.0"},
                   post={SOL_VAULT: "100.0", TOK_VAULT: "100.0"})
    rpc = StubRpc([rows, [], [], []], txs={"sig-trade": trade_tx})
    walk = _walk(rpc, store=store)
    assert walk.walk_complete is True
    assert len(walk.evidence_entries) >= 2  # one page per vault at least
    assert store.verify().ok is True
    assert all(e["sha256"] for e in walk.evidence_entries)


def test_same_second_successor_is_not_invisible():
    """REGRESSION (defect found by Track B reproduction, fixed by
    Track A in walk.py): a vault transaction in the boundary's own
    second, after the boundary in slot order, must be seen — the
    walk's lower bound is inclusive because `until` is exclusive,
    so a row sharing the boundary's second is a genuine successor,
    never the boundary itself. The old strict `>` filter hid such
    a successor and let the walk claim on-chain-last while an LP
    event in that second went unexamined."""
    deposit = _deposit_tx("sig-same-second", slot=462590061,
                          block_time=T_BOUNDARY)
    rpc = StubRpc(
        [[_row("sig-same-second", slot=462590061, index=5,
               block_time=T_BOUNDARY)], [],
         [], []],
        txs={"sig-same-second": deposit})
    walk = _walk(rpc)
    # The successor is in the boundary's second and after it: the
    # walk must see it (in-window) and must not claim on-chain-last.
    assert walk.in_window_signatures == 1
    assert walk.lp_event_count == 1
    assert walk.boundary_verified_onchain_last is False
