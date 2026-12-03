"""Tests for LP deposit detection (track (b), 3 Dec 2026).

Two kinds of test live here, labelled in each docstring:

- HISTORICAL EVIDENCE (offline, no network): real saved
  transactions from ``evidence/route_c_validation_20261203/`` (and
  the I5 remove transaction from the 15-pool validation) replayed
  through :func:`tailproof.liquidity.events.classify_vault_event`.
  These prove the detector identifies real deposits and withdrawals
  for both supported programs (Raydium AMM V4, PumpSwap), including
  the mixed-transaction cases where delta-shape-only classification
  fails.
- SYNTHETIC (labelled): invented transactions proving the code
  runs on the paths no real transaction in evidence exercises
  (direct SPL transfer to a vault, nested-CPI deposit, walk
  failures). Synthetic tests prove the code runs; they are NOT
  historical validation.

Classification-rule tests (v2026-12-03.3) live here too: the
deposit-detection gate, the walk-completeness gate, fee-claim /
mixed kinds as LP events, and the proof that zero deposits found
in a sample does not by itself prove coverage.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.liquidity.classifications import (
    CLASSIFICATION_VERSION,
    Classification,
    attach_classification,
    classify_measurement,
)
from tailproof.liquidity.events import (
    check_walk,
    classify_vault_event,
    deposit_detection_verified_for,
    order_vault_signatures,
)
from tailproof.liquidity.route_c import (
    RAYDIUM_AMM_V4_AUTHORITY,
    WSOL_MINT,
    VaultIdentificationError,
    find_vaults,
)
from tailproof.population.pumpswap import _b58encode

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "evidence" / "route_c_validation_20261203"

# -- pools ------------------------------------------------------------------
# A1 CLAUDIA (PumpSwap)
A1_POOL = "Fe7bpDYCs74GqiCUF14HwgUMToPKV1d9mDYVX5BTohFr"
A1_MINT = "2j5SaS7xy776qCBpyPQbZjyQSAtKiFgrwjfErthnW2ZM"
A1_SOL_VAULT = "9z96dHZQS2UYNxfdFTfcgL9C5K33JSPB7F8VYAgqeiTN"
A1_TOK_VAULT = "BrJJqWdyXtHHocPZuVwRdNSwJraNEc3VmGjguTpSGy5A"
# ACT (Raydium AMM V4)
ACT_POOL = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
ACT_MINT = "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump"
ACT_SOL_VAULT = "EbD6DssjaFdV1NyJkNcfJy545g2ATbHKnG515FwC1X6Z"
ACT_TOK_VAULT = "3p4g779bBFKvcKEJJSMofm5uvxCAkoM8KkMDhXzQFo55"
# JOB (PumpSwap)
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
JOB_TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
# I5 ABR-duplicate (PumpSwap)
I5_POOL = "4EqpAhyVqux6M1pAjxmv2bfLbsruTFFt5bKvsVsdcPrv"
I5_MINT = "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump"
I5_SOL_VAULT = "6bPPtomkopsPjynumxKiMfAjV4KVrhRpJyx4VLRB8iTT"
I5_TOK_VAULT = "rEUG6ccM4B1FdNCCzjpmg8t75Sv9MgoZh982xWhjiHz"


def _load(name: str) -> dict:
    return json.loads((EVIDENCE / name).read_text())


# ======================================================================
# HISTORICAL EVIDENCE — real deposit / withdrawal transactions
# ======================================================================

def test_pumpswap_deposit_detected():
    """HISTORICAL EVIDENCE: the real A1 PumpSwap deposit
    (3Vx2b7bC…, 2026-11-19T14:58:12Z — the CoinGecko 'add' event's
    exact second) classifies as a deposit with both vaults up."""
    tx = _load("pumpswap_deposit_tx_3Vx2b7bC.json")
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    assert event.kind == "deposit"
    assert event.has_lp_event is True
    assert event.lp_kinds == ["deposit"]
    assert event.sol_delta == Decimal("0.098232970")
    assert event.token_delta == Decimal("1182.558605")
    assert "deposit" in event.instruction_kinds
    assert event.block_time == 1795100292
    assert event.slot == 471377609


def test_raydium_deposit_detected():
    """HISTORICAL EVIDENCE: the real ACT Raydium AMM V4 deposit
    (4dA2R5u9…, 2026-12-02T15:37:11Z; first data byte 3) classifies
    as a deposit with both vaults up."""
    tx = _load("raydium_deposit_tx_4dA2R5u9.json")
    event = classify_vault_event(
        tx, ACT_POOL, ACT_MINT, ACT_SOL_VAULT, ACT_TOK_VAULT)
    assert event.kind == "deposit"
    assert event.has_lp_event is True
    assert event.lp_kinds == ["deposit"]
    assert event.sol_delta == Decimal("0.498786386")
    assert event.token_delta == Decimal("5429.914974")
    assert event.block_time == 1796225831
    assert event.slot == 476621420


def test_pumpswap_withdrawal_detected():
    """HISTORICAL EVIDENCE: the real I5 PumpSwap remove
    (LQ1TSwTf…, 2026-12-01T04:00:03Z — the LP event that emptied
    the pool) classifies as a withdrawal with both vaults down."""
    txs = _load("I5_firsthour_txs.json")
    tx = txs["LQ1TSwTfM6PmjM8mL9hKqTUCqqbfTNrk7y4ZJP6UmxV9kVPQHrj4VTAeGnksdXrS17Ju8p3eQXGLxNcRXoft8Lm"]
    event = classify_vault_event(
        tx, I5_POOL, I5_MINT, I5_SOL_VAULT, I5_TOK_VAULT)
    assert event.kind == "withdrawal"
    assert event.has_lp_event is True
    assert event.lp_kinds == ["withdraw"]
    assert event.sol_delta == Decimal("-779.943253469")
    assert event.token_delta == Decimal("-10095.465144")


def test_raydium_withdrawal_detected():
    """HISTORICAL EVIDENCE: the real ACT Raydium AMM V4 withdraw
    (mDHQT6Q2…, 2026-10-20T00:19:43Z; first data byte 4) classifies
    as a withdrawal with both vaults down."""
    tx = _load("raydium_withdraw_tx_mDHQT6Q2.json")
    event = classify_vault_event(
        tx, ACT_POOL, ACT_MINT, ACT_SOL_VAULT, ACT_TOK_VAULT)
    assert event.kind == "withdrawal"
    assert event.has_lp_event is True
    assert event.lp_kinds == ["withdraw"]
    assert event.sol_delta == Decimal("-0.063939954")
    assert event.token_delta == Decimal("-766.76534")


def test_pumpswap_swap_is_trade_not_lp():
    """HISTORICAL EVIDENCE: the real JOB boundary tx (PumpSwap
    buy_v2 as an INNER instruction of a Jupiter top-level
    instruction) classifies as a trade — nested CPI instructions
    are scanned, and a swap is not an LP event."""
    tx = _load("pumpswap_swap_buy_v2_tx_JOB.json")
    event = classify_vault_event(
        tx, JOB_POOL, JOB_MINT, JOB_SOL_VAULT, JOB_TOK_VAULT)
    assert event.kind == "trade"
    assert event.has_lp_event is False
    assert event.sol_delta == Decimal("0.128929645")
    assert event.token_delta == Decimal("-5556.621773")


def test_raydium_multihop_swap_is_trade_for_this_pool_only():
    """HISTORICAL EVIDENCE: the real ACT multi-hop tx
    (5foM9iCjg4…) carries two Raydium swap legs; classified for
    the ACT pool it is a trade with the ACT vaults' own deltas
    (the other pool's leg is ignored)."""
    envelope = json.loads(
        (REPO / "evidence" / "route_c_accuracy_20261202"
         / "ACT_multihop_tx_5foM9iCjg4.json").read_text())
    tx = envelope["result"]
    event = classify_vault_event(
        tx, ACT_POOL, ACT_MINT, ACT_SOL_VAULT, ACT_TOK_VAULT)
    assert event.kind == "trade"
    assert event.has_lp_event is False
    assert event.sol_delta == Decimal("-0.468656193")
    assert event.token_delta == Decimal("6251.840188")


def test_mixed_buy_and_deposit_is_lp_event_not_trade():
    """HISTORICAL EVIDENCE: the real A1 transaction 28EmYgXM…
    (2026-11-09T23:30:10Z) contains a PumpSwap Buy AND a PumpSwap
    Deposit. Net vault deltas are trade-shaped (SOL +0.089, token
    −1.857), so delta-shape-only classification calls it a trade
    and MISSES the deposit (0.089486704 LP minted). The
    discriminator-first classifier reports it as mixed with an LP
    event. This is the VERIFIED blind spot of shape-only walks."""
    tx = _load("pumpswap_mixed_buy_deposit_tx_28EmYgXM.json")
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    assert event.kind == "mixed"
    assert event.has_lp_event is True
    assert event.lp_kinds == ["deposit"]
    assert event.sol_delta == Decimal("0.089073136")
    assert event.token_delta == Decimal("-1.856782")


def test_mixed_withdraw_and_sell_is_lp_event_not_trade():
    """HISTORICAL EVIDENCE: the real A1 transaction 3RPrzZe8…
    (2026-11-10T00:20:38Z) contains a PumpSwap Withdraw AND a
    PumpSwap Sell. Net vault deltas are trade-shaped (SOL −0.087,
    token +0.603), so delta-shape-only classification calls it a
    trade and MISSES the withdrawal (0.089486704 LP burned). The
    discriminator-first classifier reports it as mixed with an LP
    event."""
    tx = _load("pumpswap_mixed_withdraw_sell_tx_3RPrzZe8.json")
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    assert event.kind == "mixed"
    assert event.has_lp_event is True
    assert event.lp_kinds == ["withdraw"]
    assert event.sol_delta == Decimal("-0.086566936")
    assert event.token_delta == Decimal("0.603106")


def test_failed_deposit_attempt_is_failed_not_deposit():
    """HISTORICAL EVIDENCE: the real A1 failed deposit attempt
    (53i4TU2PT8hd…, 2026-12-03T02:02:11Z; InstructionError [4,
    Custom 1]) carries a deposit discriminator but changed
    neither vault. It is a failed transaction, not a deposit — a
    walk that counted LP-mint signatures without checking err and
    deltas would falsely count it."""
    tx = _load("pumpswap_failed_deposit_tx_53i4TU2P.json")
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    assert event.kind == "failed"
    assert event.has_lp_event is False
    assert event.sol_delta == Decimal("0")
    assert event.token_delta == Decimal("0")


def test_failed_transaction_cannot_change_vaults():
    """HISTORICAL EVIDENCE: the failed I5 first-hour transaction
    (FgyvcgiK…, InstructionError [3, Custom 100]) changed no
    token balance — only the fee payer's native SOL moved (5,300
    lamports). Failed transactions are excluded from balance
    changes by construction."""
    txs = _load("I5_firsthour_txs.json")
    tx = txs["FgyvcgiK867HtDt5SHzZDiRbo6QY4qVL9ZxpmczDuhXbxvQrRSHt9w7pv6UL7CfgAnbUJvHYv7eVRcRjvnDeuX9"]
    event = classify_vault_event(
        tx, I5_POOL, I5_MINT, I5_SOL_VAULT, I5_TOK_VAULT)
    assert event.kind == "failed"
    assert event.has_lp_event is False
    assert event.sol_delta == Decimal("0")
    assert event.token_delta == Decimal("0")


def test_raydium_walk_page_contains_the_deposit():
    """HISTORICAL EVIDENCE: the saved Raydium vault-walk page
    (5,001 signatures walked from the newest vault transaction
    down to the Nov 17 deposit) contains the Dec 2 deposit
    transaction with its slot and transaction index — the walk
    surfaces the deposit. Walk cost: 5 pages of 1,000."""
    page = _load("raydium_deposit_walk_signatures.json")
    assert len(page) == 1000
    rows = [r for r in page if r["signature"].startswith("4dA2R5u9")]
    assert len(rows) == 1
    row = rows[0]
    assert row["slot"] == 476621420
    assert row["transactionIndex"] == 313
    assert row["blockTime"] == 1796225831
    assert row["err"] is None


def test_lp_mint_list_surfaces_the_pumpswap_deposit():
    """HISTORICAL EVIDENCE: the A1 LP-mint signature list (8
    signatures for the pool's whole life, 1 RPC call) contains the
    Nov 19 deposit at exactly the CoinGecko 'add' timestamp. The
    full vault walk to the same deposit was NOT completed (6,000
    signatures covered only ~25 minutes of vault activity) — for
    hot pools the LP-mint list is the feasible deposit cross-check,
    and it is verified here."""
    sigs = _load("a1_lp_mint_signatures.json")
    assert len(sigs) == 8
    rows = [s for s in sigs if s["blockTime"] == 1795100292]
    assert len(rows) == 1
    assert rows[0]["signature"].startswith("3Vx2b7bC")
    assert rows[0]["err"] is None
    census = _load("a1_lp_mint_census.json")
    by_sig = {c["sig"]: c for c in census}
    assert by_sig[rows[0]["signature"]]["disc"] == "f223c68952e1f2b6"


def test_identify_vaults_fails_loud_on_pumpswap_lp_tx():
    """HISTORICAL EVIDENCE: ``identify_vaults`` applied to the
    real I5 PumpSwap remove transaction FAILS LOUD instead of
    returning a vault: the swap layout table binds [7]/[8], which
    on an LP instruction are the user's token accounts, and the
    owner check rejects them. An LP transaction can therefore
    never silently become a boundary transaction (recorded in D-20
    §3.11(f) as well)."""
    txs = _load("I5_firsthour_txs.json")
    tx = txs["LQ1TSwTfM6PmjM8mL9hKqTUCqqbfTNrk7y4ZJP6UmxV9kVPQHrj4VTAeGnksdXrS17Ju8p3eQXGLxNcRXoft8Lm"]
    with pytest.raises(VaultIdentificationError):
        find_vaults(tx, I5_POOL, I5_MINT)


def test_deposit_detection_attestations():
    """HISTORICAL EVIDENCE: the program-level attestations name
    the real deposit transactions demonstrated in this track.
    Any other program has no attestation."""
    pump = deposit_detection_verified_for("pumpswap")
    assert pump is not None
    assert pump["deposit_signature"].startswith("3Vx2b7bC")
    assert pump["deposit_slot"] == 471377609
    ray = deposit_detection_verified_for("raydium_amm_v4")
    assert ray is not None
    assert ray["deposit_signature"].startswith("4dA2R5u9")
    assert ray["deposit_slot"] == 476621420
    assert deposit_detection_verified_for("raydium_launchlab") is None
    assert deposit_detection_verified_for("meteora") is None


# ======================================================================
# Walk ordering and completeness (unit, incl. synthetic rows)
# ======================================================================

def test_same_slot_ordering_by_transaction_index():
    """M3-style rows (slot 476066353, tx indices 93 → 161 → 169):
    the newest is index 169, not the first row returned. Ordering
    is (slot, transactionIndex), never page order."""
    rows = [
        {"signature": "sig93", "slot": 476066353, "blockTime": 1796000000,
         "transactionIndex": 93, "err": None},
        {"signature": "sig169", "slot": 476066353, "blockTime": 1796000000,
         "transactionIndex": 169, "err": None},
        {"signature": "sig161", "slot": 476066353, "blockTime": 1796000000,
         "transactionIndex": 161, "err": None},
    ]
    ordered = order_vault_signatures(rows)
    assert ordered.ambiguous is False
    assert [r["signature"] for r in ordered.ordered] == [
        "sig169", "sig161", "sig93"]


def test_missing_transaction_index_in_shared_slot_is_ambiguous():
    """A row without transactionIndex in a slot shared with another
    row cannot be ordered — the walk is ambiguous, never guessed."""
    rows = [
        {"signature": "sigA", "slot": 100, "blockTime": 1796000000,
         "transactionIndex": 5, "err": None},
        {"signature": "sigB", "slot": 100, "blockTime": 1796000000,
         "transactionIndex": None, "err": None},
    ]
    ordered = order_vault_signatures(rows)
    assert ordered.ambiguous is True
    assert any("transactionIndex" in p for p in ordered.problems)


def test_missing_blocktime_is_ambiguous():
    """A row without blockTime cannot be placed in (boundary, T]."""
    rows = [
        {"signature": "sigA", "slot": 100, "blockTime": None,
         "transactionIndex": 5, "err": None},
    ]
    ordered = order_vault_signatures(rows)
    assert ordered.ambiguous is True
    assert any("blockTime" in p for p in ordered.problems)


def test_check_walk_complete_on_short_last_page():
    """A walk whose last page is short (< limit) is complete."""
    rows = [
        {"signature": f"s{i}", "slot": 100 + i, "blockTime": 1796000000 + i,
         "transactionIndex": i, "err": None} for i in range(3)
    ]
    check = check_walk(rows, page_sizes=[1000, 3], page_limit=1000)
    assert check.complete is True
    assert check.reasons == []


def test_check_walk_complete_on_extra_empty_page():
    """A walk stopped at the page cap is complete only when an
    extra page returned zero rows (the I5 completeness proof)."""
    rows = [
        {"signature": f"s{i}", "slot": 100 + i, "blockTime": 1796000000 + i,
         "transactionIndex": i, "err": None} for i in range(2)
    ]
    check = check_walk(
        rows, page_sizes=[1000], page_limit=1000, extra_page_empty=True)
    assert check.complete is True


def test_check_walk_incomplete_at_page_cap():
    """SYNTHETIC: a walk whose last page is full (== limit) with no
    extra-page probe may have stopped at the cap with rows unseen —
    it is NOT complete."""
    rows = [
        {"signature": f"s{i}", "slot": 100 + i, "blockTime": 1796000000 + i,
         "transactionIndex": i, "err": None} for i in range(2)
    ]
    check = check_walk(rows, page_sizes=[1000], page_limit=1000)
    assert check.complete is False
    assert any("page cap" in r for r in check.reasons)


def test_check_walk_incomplete_on_error():
    """SYNTHETIC: a walk aborted by an RPC error mid-walk is NOT
    complete, even if the pages so far look clean."""
    rows = [
        {"signature": "s0", "slot": 100, "blockTime": 1796000000,
         "transactionIndex": 0, "err": None},
    ]
    check = check_walk(
        rows, page_sizes=[1], page_limit=1000,
        walk_error="RpcTransportError: IncompleteRead")
    assert check.complete is False


# ======================================================================
# SYNTHETIC — uncovered paths (labelled; prove the code runs)
# ======================================================================

def _synthetic_tx(account_keys, instructions, pre, post, err=None,
                  inner=None, slot=1, block_time=1796000000):
    """Build a minimal getTransaction-shaped dict.

    ``pre``/``post`` map address -> uiAmountString (or None to
    omit the entry). ``instructions`` are top-level dicts with
    programId/accounts/data; ``inner`` is a list of
    {"index": n, "instructions": [...]}.
    """
    def _balances(mapping):
        out = []
        for addr, ui in mapping.items():
            if ui is None:
                continue
            out.append({
                "accountIndex": account_keys.index(addr),
                "mint": WSOL_MINT if addr in (A1_SOL_VAULT,) else A1_MINT,
                "owner": A1_POOL,
                "uiTokenAmount": {"uiAmountString": ui, "amount": "0",
                                  "decimals": 9},
            })
        return out
    return {
        "slot": slot,
        "blockTime": block_time,
        "transaction": {
            "signatures": ["synthetic_sig"],
            "message": {"accountKeys": account_keys,
                        "instructions": instructions},
        },
        "meta": {
            "err": err,
            "preTokenBalances": _balances(pre),
            "postTokenBalances": _balances(post),
            "innerInstructions": inner or [],
            "preBalances": [0] * len(account_keys),
            "postBalances": [0] * len(account_keys),
        },
    }


def test_synthetic_direct_transfer_to_vault_is_unknown():
    """SYNTHETIC: a plain SPL transfer that raises the SOL vault
    (+5 SOL) with no AMM instruction at all. The walk sees the
    balance change (the vault IS in the signature list), but the
    detector cannot explain it — it is ``unknown``, never a trade
    and never a deposit. The classifier maps ``unknown`` to
    UNAVAILABLE."""
    tx = _synthetic_tx(
        [A1_POOL, A1_SOL_VAULT, A1_TOK_VAULT],
        [{"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
          "parsed": {"type": "transfer"}}],
        {A1_SOL_VAULT: "100.0", A1_TOK_VAULT: "100.0"},
        {A1_SOL_VAULT: "105.0", A1_TOK_VAULT: "100.0"},
    )
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    assert event.kind == "unknown"
    assert event.has_lp_event is False
    assert event.sol_delta == Decimal("5.0")


def test_synthetic_both_vaults_up_without_instruction_is_unknown():
    """SYNTHETIC: BOTH vaults up with no AMM instruction (e.g. two
    direct transfers in one transaction). Shape-only logic would
    call this a deposit; discriminator-first logic refuses — there
    is no deposit instruction, no LP minted, no explanation."""
    tx = _synthetic_tx(
        [A1_POOL, A1_SOL_VAULT, A1_TOK_VAULT],
        [{"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
          "parsed": {"type": "transfer"}}],
        {A1_SOL_VAULT: "100.0", A1_TOK_VAULT: "100.0"},
        {A1_SOL_VAULT: "101.0", A1_TOK_VAULT: "110.0"},
    )
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    assert event.kind == "unknown"
    assert event.has_lp_event is False


def test_synthetic_nested_cpi_deposit_is_detected():
    """SYNTHETIC: a PumpSwap deposit instruction nested as an
    inner instruction of a wrapper program's top-level call (the
    Jupiter pattern: the pool instruction is a CPI, not
    top-level). The inner scan finds it — covered."""
    keys = [A1_POOL, "globalcfg", "user", A1_MINT, WSOL_MINT,
            "lpmint", "userbase", "userquote", "userlp",
            A1_TOK_VAULT, A1_SOL_VAULT, "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb", "GS4CU59F31iL7aR2Q8zVS8DRrcRnXX1yjQ66TqNVQnaR",
            "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"]
    deposit_data = _b58encode(
        bytes.fromhex("f223c68952e1f2b6") + (1000).to_bytes(8, "little")
        + (2000).to_bytes(8, "little") + (3000).to_bytes(8, "little"))
    tx = _synthetic_tx(
        keys,
        [{"programId": "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4",
          "accounts": keys, "data": _b58encode(b"\x01\x02\x03")}],
        {A1_SOL_VAULT: "100.0", A1_TOK_VAULT: "100.0"},
        {A1_SOL_VAULT: "101.0", A1_TOK_VAULT: "110.0"},
        inner=[{"index": 0, "instructions": [
            {"programId": "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA",
             "accounts": keys, "data": deposit_data}]}],
    )
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    assert event.kind == "deposit"
    assert event.has_lp_event is True
    assert event.lp_kinds == ["deposit"]


def test_synthetic_deposit_for_another_pool_is_ignored():
    """SYNTHETIC: a PumpSwap deposit instruction naming a
    DIFFERENT pool (pool [0] != this pool) must not classify this
    pool's vaults — per-pool matching, never first-match."""
    keys = ["OtherPool1111111111111111111111111111111111111",
            "globalcfg", "user", A1_MINT, WSOL_MINT,
            "lpmint", "userbase", "userquote", "userlp",
            A1_TOK_VAULT, A1_SOL_VAULT, "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb", "GS4CU59F31iL7aR2Q8zVS8DRrcRnXX1yjQ66TqNVQnaR",
            "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"]
    deposit_data = _b58encode(
        bytes.fromhex("f223c68952e1f2b6") + (1000).to_bytes(8, "little")
        + (2000).to_bytes(8, "little") + (3000).to_bytes(8, "little"))
    tx = _synthetic_tx(
        keys,
        [{"programId": "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA",
          "accounts": keys, "data": deposit_data}],
        {A1_SOL_VAULT: "100.0", A1_TOK_VAULT: "100.0"},
        {A1_SOL_VAULT: "101.0", A1_TOK_VAULT: "110.0"},
    )
    event = classify_vault_event(
        tx, A1_POOL, A1_MINT, A1_SOL_VAULT, A1_TOK_VAULT)
    # No instruction names THIS pool: the vault moves are unexplained.
    assert event.kind == "unknown"
    assert event.has_lp_event is False


# ======================================================================
# Classification rules v2026-12-03.3 (D-21)
# ======================================================================

TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL_PUMP = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


def _vault(address, mint, owner, ui_amount="637.50603826", decimals=9):
    return {
        "address": address,
        "mint": mint,
        "owner": owner,
        "raw_amount": "637506038260",
        "ui_amount": ui_amount,
        "decimals": decimals,
    }


def _measurement(**overrides):
    """A fully clean synthetic measurement (JOB-like): vaults
    unambiguous, boundary verified on-chain-last, intervening
    activity checked with zero LP events, sides reconcile (gap
    0.95%), valuation from the boundary trade's own prices. It
    carries NO v2026-12-03.3 attestation fields unless the caller
    adds them — so under the new rules it must NOT be EXACT."""
    base = {
        "pool": POOL_PUMP,
        "token_mint": TOKEN,
        "horizon_iso": "2026-10-28T19:13:28Z",
        "boundary_tx_hash": "sigboundary",
        "boundary_block_timestamp": "2026-10-28T19:13:28Z",
        "boundary_seconds_before_t": 0,
        "signature": "sigboundary",
        "slot": 462590060,
        "block_time": 1793214724,
        "sol_vault": _vault(SOL_VAULT, WSOL_MINT, POOL_PUMP),
        "token_vault": _vault(
            TOK_VAULT, TOKEN, POOL_PUMP,
            ui_amount="28445069.730258", decimals=6,
        ),
        "sol_usd": "65043.00",
        "token_usd": "66290.00",
        "boundary_liquidity_usd": "131333.00",
        "side_gap_pct": "0.95",
        "data_quality": "ok",
        "intervening_check_performed": True,
        "intervening_lp_events": 0,
        "intervening_events": [
            {"kind": "trade"},
            {"kind": "trade"},
            {"kind": "failed"},
            {"kind": "zero_delta"},
        ],
        "boundary_verified_onchain_last": True,
        "vault_identification_method": "owner_mint",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "valuation_source": "boundary_trade",
        "expected_decimals": {"sol": 9, "token": 6},
    }
    base.update(overrides)
    return base


def test_zero_deposits_found_does_not_prove_coverage():
    """The founder's requirement as a test: a measurement whose
    intervening check found zero LP events, but whose deposit
    detection is NOT demonstrated, must NOT be EXACT. Zero found
    is not proof of absence without a demonstrated detector."""
    result = classify_measurement(_measurement())
    assert result.classification is Classification.APPROXIMATE
    assert "deposit_detection_unverified" in result.reasons
    assert "walk_completeness_unverified" in result.reasons


def test_attested_measurement_is_exact():
    """With the walk proven complete AND deposit detection
    demonstrated for the pool's program, the same measurement is
    EXACT — the gates are attestations, not a ban on EXACT."""
    result = classify_measurement(_measurement(
        walk_complete=True,
        deposit_detection_verified=True,
        deposit_detection_program="pumpswap",
        deposit_detection_evidence=(
            "evidence/route_c_validation_20261203/"
            "pumpswap_deposit_tx_3Vx2b7bC.json"),
    ))
    assert result.classification is Classification.EXACT
    assert result.reasons == []


def test_empty_window_exemption_is_exact():
    """When the exhaustive walk found NO in-window vault
    transaction at all, no event classification was needed — a
    deposit cannot occur without touching a vault — so the
    deposit gate does not apply."""
    result = classify_measurement(_measurement(
        walk_complete=True,
        intervening_events=[],
        intervening_lp_events=0,
    ))
    assert result.classification is Classification.EXACT
    assert result.reasons == []


def test_empty_window_exemption_needs_walk_complete():
    """The exemption still needs the walk proven complete: an
    unattested walk with an empty event list proves nothing."""
    result = classify_measurement(_measurement(
        intervening_events=[],
        intervening_lp_events=0,
    ))
    assert result.classification is Classification.APPROXIMATE
    assert "walk_completeness_unverified" in result.reasons
    assert "deposit_detection_unverified" not in result.reasons


def test_truncated_walk_must_not_yield_exact():
    """SYNTHETIC: a walk stopped at the page cap (walk_complete
    False) must not yield EXACT."""
    result = classify_measurement(_measurement(
        walk_complete=False,
        deposit_detection_verified=True,
    ))
    assert result.classification is Classification.APPROXIMATE
    assert "walk_incomplete" in result.reasons


def test_walk_truncated_flag_must_not_yield_exact():
    """SYNTHETIC: walk_truncated True must not yield EXACT."""
    result = classify_measurement(_measurement(
        walk_complete=True,
        walk_truncated=True,
        deposit_detection_verified=True,
    ))
    # Complete claimed while truncated: contradictory evidence.
    assert result.classification is Classification.UNAVAILABLE
    assert "walk_evidence_contradictory" in result.reasons


def test_walk_error_must_not_yield_exact():
    """SYNTHETIC: a walk aborted by an RPC error must not yield
    EXACT."""
    result = classify_measurement(_measurement(
        walk_complete=False,
        walk_error="RpcTransportError: IncompleteRead",
        deposit_detection_verified=True,
    ))
    assert result.classification is Classification.APPROXIMATE
    assert "walk_incomplete" in result.reasons


def test_missing_blocktime_must_not_yield_exact():
    """SYNTHETIC: walk rows without blockTime cannot be placed in
    (boundary, T], so the walk cannot prove the window clean."""
    result = classify_measurement(_measurement(
        walk_complete=True,
        walk_missing_blocktime=True,
        deposit_detection_verified=True,
    ))
    assert result.classification is Classification.APPROXIMATE
    assert "walk_incomplete" in result.reasons


def test_same_slot_ambiguity_must_not_yield_exact():
    """A same-second ordering ambiguity without an error bound is
    UNAVAILABLE (existing rule, re-asserted under v2026-12-03.3);
    with a bound it is APPROXIMATE, never EXACT."""
    unbounded = classify_measurement(_measurement(
        walk_complete=True,
        deposit_detection_verified=True,
        boundary_verified_onchain_last=False,
        same_second_ambiguity=True,
    ))
    assert unbounded.classification is Classification.UNAVAILABLE
    assert "same_second_ordering_unbounded" in unbounded.reasons
    bounded = classify_measurement(_measurement(
        walk_complete=True,
        deposit_detection_verified=True,
        boundary_verified_onchain_last=False,
        same_second_ambiguity=True,
        ordering_error_bound_usd="3",
    ))
    assert bounded.classification is Classification.APPROXIMATE
    assert "same_second_ordering_ambiguity" in bounded.reasons


def test_fee_claim_is_an_intervening_lp_event():
    """A fee claim withdraws fees from the vaults: it is a
    vault-affecting event and makes the measurement UNAVAILABLE,
    like a withdrawal."""
    result = classify_measurement(_measurement(
        walk_complete=True,
        deposit_detection_verified=True,
        intervening_lp_events=1,
        intervening_events=[{"kind": "fee_claim"}],
    ))
    assert result.classification is Classification.UNAVAILABLE
    assert "intervening_lp_event" in result.reasons


def test_mixed_event_is_an_intervening_lp_event():
    """A mixed event (LP instruction + other activity in one
    transaction) is an intervening LP event, however its net
    deltas look."""
    result = classify_measurement(_measurement(
        walk_complete=True,
        deposit_detection_verified=True,
        intervening_lp_events=1,
        intervening_events=[{"kind": "mixed"}],
    ))
    assert result.classification is Classification.UNAVAILABLE
    assert "intervening_lp_event" in result.reasons


def test_unknown_event_is_unavailable():
    """An unexplained vault move (e.g. a direct transfer to a
    vault) is UNAVAILABLE — it is never silently a trade."""
    result = classify_measurement(_measurement(
        walk_complete=True,
        deposit_detection_verified=True,
        intervening_lp_events=0,
        intervening_events=[{"kind": "unknown"}],
    ))
    assert result.classification is Classification.UNAVAILABLE
    assert "unexplained_intervening_change" in result.reasons


def test_classification_version_is_2026_12_03_3():
    """The new rules version is stamped on classification output."""
    assert CLASSIFICATION_VERSION == "2026-12-03.3"
    out = attach_classification(_measurement(
        walk_complete=True, deposit_detection_verified=True))
    assert out["classification"] == "EXACT"
    assert out["classification_version"] == "2026-12-03.3"
