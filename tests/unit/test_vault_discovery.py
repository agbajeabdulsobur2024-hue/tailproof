"""Vault discovery tests — multi-hop Raydium routes, ALT resolution,
incorrect-vault rejection.

Labels: tests marked HISTORICAL EVIDENCE replay saved real
transactions offline (no network): the ACT multi-hop transaction
``evidence/route_c_accuracy_20261202/ACT_multihop_tx_5foM9iCjg4.json``
and the five saved boundary transactions in
``evidence/route_c_live_20261202/``. The rest are SYNTHETIC fixtures:
they prove the code runs on constructed shapes (including a versioned
transaction with address lookup tables, for which no real transaction
exists in repo evidence) and prove the failure modes fail loud.
Synthetic tests are NOT historical validation.

Covered:
- multi-hop Raydium transactions (both pools of one real route);
- multiple pools in one transaction (same tx, two different correct
  answers — never the first match);
- versioned transactions + address lookup tables (ALT-loaded vaults);
- incorrect vault selection (conflicting instructions, missing /
  wrong-mint / wrong-owner layout vaults, wrong token mint) — all
  must raise, never pick a wrong pool;
- the Jupiter aggregator instruction alone must NOT resolve a pool;
- the owner-unique fallback when no swap instruction names the pool;
- ``measure_boundary_liquidity`` attaches the vault evidence and its
  ``to_dict()`` stays JSON-serialisable.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.liquidity.route_c import (
    PUMPSWAP_PROGRAM_ID,
    RAYDIUM_AMM_V4_AUTHORITY,
    RAYDIUM_AMM_V4_PROGRAM_ID,
    VaultBalance,
    VaultIdentificationError,
    WSOL_MINT,
    find_vaults,
    identify_vaults,
    measure_boundary_liquidity,
)
from tailproof.providers.coingecko.client import Trade
from tailproof.providers.solana_rpc.client import resolve_account_keys

REPO = Path(__file__).resolve().parents[2]
MULTIHOP_PATH = (
    REPO / "evidence" / "route_c_accuracy_20261202"
    / "ACT_multihop_tx_5foM9iCjg4.json"
)
LIVE_DIR = REPO / "evidence" / "route_c_live_20261202"

TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
JUPITER_PROGRAM = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"

# Real identifiers from the saved multi-hop transaction (verified by
# reading it directly; see research/signal_a/multihop_diagnosis.md).
ACT_POOL = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
ACT_MINT = "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump"
ACT_SOL_VAULT = "EbD6DssjaFdV1NyJkNcfJy545g2ATbHKnG515FwC1X6Z"
ACT_TOK_VAULT = "3p4g779bBFKvcKEJJSMofm5uvxCAkoM8KkMDhXzQFo55"
HOP2_POOL = "EwDaM7Nup7S3yAz3m7Ni6JAznLLA1sWiqGV8tc8avQXk"
HOP2_MINT = "4kJwwTMiUXPrU4K8c9AMxBTaAWkh4MUnXWoWqig7pump"
HOP2_SOL_VAULT = "8mXxnbZGq9zLqqbS925fgnBhtDGArqBkPnq2zL11LziN"
HOP2_TOK_VAULT = "96X7x4QZjzdmgYi2TQUNbisbbvgQviRChyBjFW3P9Hy5"

TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL_PUMP = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
WRONG_MINT = "2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump"  # Pnut's mint


def _load_multihop_tx() -> dict:
    return json.loads(MULTIHOP_PATH.read_text())["result"]


def _load_live_evidence(name: str) -> dict:
    return json.loads((LIVE_DIR / f"{name}.json").read_text())


def _balance(index, mint, owner, ui, *, amount="1", decimals=9):
    return {
        "accountIndex": index,
        "mint": mint,
        "owner": owner,
        "uiTokenAmount": {
            "amount": amount,
            "uiAmountString": ui,
            "decimals": decimals,
        },
    }


def _tx(*, keys, balances, instructions=None, inner=None, loaded=None):
    """Synthetic getTransaction-shaped dict."""
    message: dict = {"accountKeys": list(keys)}
    if instructions is not None:
        message["instructions"] = instructions
    meta: dict = {"postTokenBalances": balances}
    if inner is not None:
        meta["innerInstructions"] = inner
    if loaded is not None:
        meta["loadedAddresses"] = loaded
    return {"slot": 1, "blockTime": 1, "transaction": {"message": message},
            "meta": meta}


def _ray_swap(pool, vault_a, vault_b, *, user="User111111111111111111111111111111111111111"):
    """Raydium AMM V4 swap instruction in the real 17-account shape."""
    return {
        "programId": RAYDIUM_AMM_V4_PROGRAM_ID,
        "accounts": [
            TOKEN_PROGRAM, pool, RAYDIUM_AMM_V4_AUTHORITY, pool,
            vault_a, vault_b,
            pool, pool, pool, pool, pool, pool, pool, pool,
            "Src1111111111111111111111111111111111111111",
            "Dst1111111111111111111111111111111111111111",
            user,
        ],
        "data": "AAAAAAAAAAAAAAAAAAAAAA==",
    }


def _pump_swap(pool, vault_a, vault_b):
    """PumpSwap swap instruction in the real 17-account shape."""
    return {
        "programId": PUMPSWAP_PROGRAM_ID,
        "accounts": [
            pool, "User111111111111111111111111111111111111111",
            "Cfg1111111111111111111111111111111111111111",
            TOKEN, WSOL_MINT,
            "UserBase11111111111111111111111111111111111",
            "UserQuote1111111111111111111111111111111111",
            vault_a, vault_b,
            "Fee11111111111111111111111111111111111111111",
            "FeeTok11111111111111111111111111111111111111",
            TOKEN_PROGRAM, TOKEN_PROGRAM, "11111111111111111111111111111111",
            "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL",
            "Ev111111111111111111111111111111111111111111",
            PUMPSWAP_PROGRAM_ID,
        ],
        "data": "AAAAAAAAAAAAAAAAAAAAAA==",
    }


# -- real multi-hop transaction -------------------------------------------

def test_multihop_act_pool_real_tx():
    """HISTORICAL EVIDENCE: the real Jupiter multi-hop tx 5foM9iCjg4
    resolves the ACT pool to its own vaults (not the other hop's).
    Pre-fix this raised VaultIdentificationError (2 SOL vaults)."""
    tx = _load_multihop_tx()
    sol, tok = find_vaults(tx, ACT_POOL, ACT_MINT)
    assert isinstance(sol, VaultBalance) and isinstance(tok, VaultBalance)
    assert sol.address == ACT_SOL_VAULT
    assert tok.address == ACT_TOK_VAULT
    assert sol.ui_amount == Decimal("2356.54774341")
    assert tok.ui_amount == Decimal("31363840.162034")
    assert sol.owner == RAYDIUM_AMM_V4_AUTHORITY
    assert tok.owner == RAYDIUM_AMM_V4_AUTHORITY


def test_multihop_second_pool_same_tx():
    """HISTORICAL EVIDENCE: the SAME transaction resolves the second
    hop's pool to the second hop's vaults — proving per-pool
    selection, not 'first matching pool'."""
    tx = _load_multihop_tx()
    sol, tok = find_vaults(tx, HOP2_POOL, HOP2_MINT)
    assert sol.address == HOP2_SOL_VAULT
    assert tok.address == HOP2_TOK_VAULT
    assert sol.ui_amount == Decimal("106.845426785")
    assert tok.ui_amount == Decimal("192227195.694716")


def test_multihop_identification_evidence():
    """HISTORICAL EVIDENCE: identify_vaults records how the ambiguous
    transaction was resolved — method, both candidates, all checks."""
    ident = identify_vaults(_load_multihop_tx(), ACT_POOL, ACT_MINT)
    assert ident.method == "instruction_layout"
    assert ident.pool == ACT_POOL and ident.token_mint == ACT_MINT
    assert ident.pool_instructions == [RAYDIUM_AMM_V4_PROGRAM_ID]
    assert sorted(ident.candidate_sol_vaults) == sorted(
        [ACT_SOL_VAULT, HOP2_SOL_VAULT]
    )
    assert ident.candidate_token_vaults == [ACT_TOK_VAULT]
    assert ident.checks == {
        "sol_owner_ok": True,
        "sol_mint_ok": True,
        "token_owner_ok": True,
        "token_mint_ok": True,
        "layout_vaults_agree": True,
        "balances_reconciled": True,
    }


@pytest.mark.parametrize("name", ["ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"])
def test_five_boundary_txs_reproduce_via_instruction_layout(name):
    """HISTORICAL EVIDENCE: all five saved boundary transactions still
    reproduce their saved vault addresses and balances exactly — now
    via the swap-instruction binding (Raydium AMM V4 for ACT/Pnut,
    PumpSwap for JOB/ABR/GROKTIMUS)."""
    ev = _load_live_evidence(name)
    ident = identify_vaults(ev["raw_transaction"], ev["pool"], ev["token_mint"])
    assert ident.method == "instruction_layout"
    assert ident.sol_vault.address == ev["sol_vault"]["address"]
    assert ident.token_vault.address == ev["token_vault"]["address"]
    assert ident.sol_vault.ui_amount == Decimal(ev["sol_vault"]["ui_amount"])
    assert ident.token_vault.ui_amount == Decimal(ev["token_vault"]["ui_amount"])
    assert all(ident.checks.values())


# -- direct Raydium swaps (18 accounts) ----------------------------------

TRUE_BOUNDARY_TXS = {
    # pool -> (filename, token mint, sol vault, sol ui, token vault, token ui)
    # The corrected ("true") boundary transactions from the accuracy
    # investigation §2-§3: direct top-level Raydium swaps with 18
    # accounts (ammTargetOrders at [4], vaults at [5]/[6]). Fetched
    # live from the public RPC 3 Dec 2026; saved as evidence so these
    # tests run offline. Their post-balances reconcile exactly with
    # the investigation's net deltas vs the recorded boundaries (§4).
    "ACT": (
        "ACT_true_boundary_tx_3kBXwsNv.json",
        ACT_MINT,
        ACT_SOL_VAULT, "2360.769151818",
        ACT_TOK_VAULT, "31307902.120603",
    ),
    "Pnut": (
        "Pnut_true_boundary_tx_3e6oshYGGBtg.json",
        "2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump",
        "AEwsZFbKVzf2MqADSHHhwqyWmTWYzruTG1HkMw8Mjq5", "273.792058279",
        "2zxMeSRkYa462Zo7v5K7kFKtvpRC4MpvuC1HwA88sCR3", "85117097.336223",
    ),
}

PNUT_POOL = "4AZRPNEfCJ7iw28rJu5aUyeQhYcvdcNm8cswyL51AY9i"


def _load_true_boundary_tx(filename: str) -> dict:
    return json.loads(
        (REPO / "evidence" / "route_c_accuracy_20261202" / filename).read_text()
    )


@pytest.mark.parametrize("pool", ["ACT", "Pnut"])
def test_direct_raydium_swap_18_accounts_real_tx(pool):
    """HISTORICAL EVIDENCE: the corrected boundary transactions are
    DIRECT top-level Raydium swaps with 18 accounts — vaults at
    [5]/[6], not [4]/[5] ([4] is ammTargetOrders, a non-token PDA
    with no postTokenBalances entry). The first version of this fix
    only knew the 17-account Jupiter shape and failed loud on these
    (live-suite regression, found 3 Dec 2026); the length-keyed
    layout resolves them."""
    filename, mint, sol_vault, sol_ui, tok_vault, tok_ui = TRUE_BOUNDARY_TXS[pool]
    tx = _load_true_boundary_tx(filename)
    pool_addr = ACT_POOL if pool == "ACT" else PNUT_POOL
    ident = identify_vaults(tx, pool_addr, mint)
    assert ident.method == "instruction_layout"
    assert ident.sol_vault.address == sol_vault
    assert ident.token_vault.address == tok_vault
    assert ident.sol_vault.ui_amount == Decimal(sol_ui)
    assert ident.token_vault.ui_amount == Decimal(tok_ui)
    assert all(ident.checks.values())


def test_direct_raydium_swap_18_accounts_synthetic():
    """SYNTHETIC: an 18-account direct swap binds vaults at [5]/[6];
    the account at [4] (targetOrders) is ignored, not mistaken for a
    vault."""
    keys = ["somebody", SOL_VAULT, TOK_VAULT, ACT_POOL,
            "TargetOrders111111111111111111111111111111"]
    tx = _tx(
        keys=keys,
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
            _balance(2, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
        ],
        instructions=[{
            "programId": RAYDIUM_AMM_V4_PROGRAM_ID,
            "accounts": [
                TOKEN_PROGRAM, ACT_POOL, RAYDIUM_AMM_V4_AUTHORITY,
                ACT_POOL,
                "TargetOrders111111111111111111111111111111",
                SOL_VAULT, TOK_VAULT,
                "srmqPvymJeFKQ4zGQed1GFppgkRHL9kaELCbyksJtPX",
                "Mkt1111111111111111111111111111111111111111",
                "Bids111111111111111111111111111111111111111",
                "Asks111111111111111111111111111111111111111",
                "EvQ11111111111111111111111111111111111111111",
                "SerumCoin1111111111111111111111111111111111",
                "SerumPc111111111111111111111111111111111111",
                "SerumSigner11111111111111111111111111111111",
                "Src1111111111111111111111111111111111111111",
                "Dst1111111111111111111111111111111111111111",
                "somebody",
            ],
            "data": "AAAAAAAAAAAAAAAAAAAAAA==",
        }],
    )
    sol, tok = find_vaults(tx, ACT_POOL, TOKEN)
    assert sol.address == SOL_VAULT and tok.address == TOK_VAULT


# -- owner-unique fallback -------------------------------------------------

def test_owner_unique_fallback_when_no_swap_instruction():
    """SYNTHETIC: with no instruction naming the pool, a unique
    owner+mint match still resolves (legacy behaviour preserved)."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT],
        balances=[
            _balance(1, WSOL_MINT, POOL_PUMP, "637.50603826",
                     amount="637506038260"),
            _balance(2, TOKEN, POOL_PUMP, "28445069.730258",
                     amount="28445069730258", decimals=6),
        ],
    )
    ident = identify_vaults(tx, POOL_PUMP, TOKEN)
    assert ident.method == "owner_unique"
    assert ident.sol_vault.address == SOL_VAULT
    assert ident.token_vault.address == TOK_VAULT
    assert ident.pool_instructions == []


def test_ambiguous_without_instruction_still_raises():
    """SYNTHETIC: two authority-owned SOL vaults and no swap
    instruction naming the pool must still fail loud (the pre-fix
    behaviour is preserved when there is nothing to disambiguate
    with — never pick the first)."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT, HOP2_SOL_VAULT],
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
            _balance(2, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
            _balance(3, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "200.0",
                     amount="200000000000"),
        ],
    )
    with pytest.raises(VaultIdentificationError, match="no swap instruction"):
        find_vaults(tx, ACT_POOL, TOKEN)


def test_jupiter_top_level_instruction_alone_does_not_resolve():
    """SYNTHETIC: the Jupiter aggregator instruction lists both pools
    and all vaults, so it cannot disambiguate — a transaction with
    only that instruction and two SOL candidates must raise."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT, HOP2_SOL_VAULT],
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
            _balance(2, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
            _balance(3, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "200.0",
                     amount="200000000000"),
        ],
        instructions=[{
            "programId": JUPITER_PROGRAM,
            "accounts": [TOKEN_PROGRAM, ACT_POOL, RAYDIUM_AMM_V4_AUTHORITY,
                         SOL_VAULT, TOK_VAULT, HOP2_POOL, HOP2_SOL_VAULT],
            "data": "AAAAAAAAAAAAAAAAAAAAAA==",
        }],
    )
    with pytest.raises(VaultIdentificationError):
        find_vaults(tx, ACT_POOL, TOKEN)


# -- incorrect vault selection must fail -----------------------------------

def test_conflicting_swap_instructions_raise():
    """SYNTHETIC: two swap instructions naming the same pool but
    different vault pairs — contradictory evidence, refuse."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT, HOP2_SOL_VAULT,
              HOP2_TOK_VAULT],
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
            _balance(2, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
            _balance(3, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "200.0",
                     amount="200000000000"),
            _balance(4, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "2000.0",
                     amount="2000000000", decimals=6),
        ],
        inner=[{"index": 0, "instructions": [
            _ray_swap(ACT_POOL, SOL_VAULT, TOK_VAULT),
            _ray_swap(ACT_POOL, HOP2_SOL_VAULT, HOP2_TOK_VAULT),
        ]}],
    )
    with pytest.raises(VaultIdentificationError, match="conflicting"):
        find_vaults(tx, ACT_POOL, TOKEN)


def test_duplicate_swap_instructions_same_pool_agree():
    """SYNTHETIC: two swap instructions naming the same pool with the
    SAME vault pair (e.g. a split route) agree — resolves fine."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT],
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
            _balance(2, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
        ],
        inner=[{"index": 0, "instructions": [
            _ray_swap(ACT_POOL, SOL_VAULT, TOK_VAULT),
            _ray_swap(ACT_POOL, SOL_VAULT, TOK_VAULT),
        ]}],
    )
    sol, tok = find_vaults(tx, ACT_POOL, TOKEN)
    assert sol.address == SOL_VAULT and tok.address == TOK_VAULT


def test_layout_vault_missing_balance_raises():
    """SYNTHETIC: the swap instruction names a vault with no
    postTokenBalances entry — an unverified vault, refuse."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT],
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
        ],
        inner=[{"index": 0, "instructions": [
            _ray_swap(ACT_POOL, SOL_VAULT, TOK_VAULT),
        ]}],
    )
    with pytest.raises(VaultIdentificationError, match="no postTokenBalances"):
        find_vaults(tx, ACT_POOL, TOKEN)


def test_layout_vault_mint_mismatch_raises():
    """SYNTHETIC: the instruction-named token vault's balance is a
    different mint — the binding contradicts the token, refuse."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT],
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
            _balance(2, WRONG_MINT, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
        ],
        inner=[{"index": 0, "instructions": [
            _ray_swap(ACT_POOL, SOL_VAULT, TOK_VAULT),
        ]}],
    )
    with pytest.raises(VaultIdentificationError, match="failed balance verification"):
        find_vaults(tx, ACT_POOL, TOKEN)


def test_layout_vault_owner_mismatch_raises():
    """SYNTHETIC: the instruction-named vault is owned by an unrelated
    account, not the pool or the Raydium authority — refuse."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT],
        balances=[
            _balance(1, WSOL_MINT, "SomebodyElse11111111111111111111111111111",
                     "100.0", amount="100000000000"),
            _balance(2, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
        ],
        inner=[{"index": 0, "instructions": [
            _ray_swap(ACT_POOL, SOL_VAULT, TOK_VAULT),
        ]}],
    )
    with pytest.raises(VaultIdentificationError, match="failed balance verification"):
        find_vaults(tx, ACT_POOL, TOKEN)


def test_wrong_token_mint_raises_on_real_multihop_tx():
    """HISTORICAL EVIDENCE: asking the real multi-hop tx for the ACT
    pool with the other hop's mint must raise, not return the other
    hop's token vault."""
    with pytest.raises(VaultIdentificationError):
        find_vaults(_load_multihop_tx(), ACT_POOL, HOP2_MINT)


def test_wrong_token_mint_raises_on_real_boundary_tx():
    """HISTORICAL EVIDENCE: asking a real single-pool boundary tx for
    a mint it never held must raise."""
    ev = _load_live_evidence("ACT")
    with pytest.raises(VaultIdentificationError):
        find_vaults(ev["raw_transaction"], ev["pool"], WRONG_MINT)


def test_pumpswap_layout_synthetic():
    """SYNTHETIC: PumpSwap swap layout (pool at [0], vaults at [7]/[8])
    binds the vaults even when another pool's vaults are present."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT, HOP2_SOL_VAULT],
        balances=[
            _balance(1, WSOL_MINT, POOL_PUMP, "637.50603826",
                     amount="637506038260"),
            _balance(2, TOKEN, POOL_PUMP, "28445069.730258",
                     amount="28445069730258", decimals=6),
            _balance(3, WSOL_MINT, "OtherPool11111111111111111111111111111111",
                     "5.0", amount="5000000000"),
        ],
        inner=[{"index": 0, "instructions": [
            _pump_swap(POOL_PUMP, TOK_VAULT, SOL_VAULT),
        ]}],
    )
    ident = identify_vaults(tx, POOL_PUMP, TOKEN)
    assert ident.method == "instruction_layout"
    assert ident.pool_instructions == [PUMPSWAP_PROGRAM_ID]
    assert ident.sol_vault.address == SOL_VAULT
    assert ident.token_vault.address == TOK_VAULT


# -- versioned transactions + address lookup tables ------------------------

def test_resolve_account_keys_appends_loaded_addresses():
    """SYNTHETIC: the resolved table is static keys, then loaded
    writable, then loaded readonly (Solana getTransaction layout)."""
    tx = _tx(
        keys=["somebody", POOL_PUMP],
        balances=[],
        loaded={"writable": [SOL_VAULT], "readonly": [TOK_VAULT]},
    )
    assert resolve_account_keys(tx) == [
        "somebody", POOL_PUMP, SOL_VAULT, TOK_VAULT,
    ]


def test_versioned_tx_alt_loaded_vaults():
    """SYNTHETIC: a version-1 transaction whose vaults live in an
    address lookup table (indices past the static keys) resolves.
    The pre-fix code raised out-of-range here (it read static keys
    only). No real ALT transaction exists in repo evidence, so this
    shape is synthetic; the ordering follows the documented
    getTransaction layout (see multihop_diagnosis.md §5)."""
    tx = _tx(
        keys=["somebody", POOL_PUMP],
        balances=[
            _balance(2, WSOL_MINT, POOL_PUMP, "637.50603826",
                     amount="637506038260"),
            _balance(3, TOKEN, POOL_PUMP, "28445069.730258",
                     amount="28445069730258", decimals=6),
        ],
        loaded={"writable": [SOL_VAULT], "readonly": [TOK_VAULT]},
    )
    tx["version"] = 1
    sol, tok = find_vaults(tx, POOL_PUMP, TOKEN)
    assert sol.address == SOL_VAULT
    assert tok.address == TOK_VAULT


def test_instruction_with_numeric_account_indices():
    """SYNTHETIC: a non-jsonParsed encoding carries instruction
    accounts as numeric indices; they map through the resolved
    account table."""
    tx = _tx(
        keys=["somebody", SOL_VAULT, TOK_VAULT, ACT_POOL],
        balances=[
            _balance(1, WSOL_MINT, RAYDIUM_AMM_V4_AUTHORITY, "100.0",
                     amount="100000000000"),
            _balance(2, TOKEN, RAYDIUM_AMM_V4_AUTHORITY, "1000.0",
                     amount="1000000000", decimals=6),
        ],
        inner=[{"index": 0, "instructions": [{
            "programId": RAYDIUM_AMM_V4_PROGRAM_ID,
            "accounts": [0, 3, RAYDIUM_AMM_V4_AUTHORITY, 3, 1, 2,
                         3, 3, 3, 3, 3, 3, 3, 3, 0, 0, 0],
            "data": "AAAAAAAAAAAAAAAAAAAAAA==",
        }]}],
    )
    sol, tok = find_vaults(tx, ACT_POOL, TOKEN)
    assert sol.address == SOL_VAULT and tok.address == TOK_VAULT


# -- end-to-end evidence attachment -----------------------------------------

class _FakeCG:
    def __init__(self, trade):
        self.trade = trade

    def last_trade_at_or_before(self, pool, from_iso, to_iso, network="solana"):
        return self.trade


class _FakeRPC:
    def __init__(self, tx):
        self.tx = tx

    def get_transaction(self, signature, **kwargs):
        return self.tx


def test_measure_attaches_vault_evidence():
    """HISTORICAL EVIDENCE (offline, mocked clients): running Route C
    on the real ACT boundary transaction attaches the vault
    identification, reproduces the saved total, and serialises to
    JSON (Decimals as strings)."""
    ev = _load_live_evidence("ACT")
    sol_usd = Decimal(ev["sol_usd"])
    tok_usd = Decimal(ev["token_usd"])
    trade = Trade(
        tx_hash=ev["boundary_tx_hash"],
        block_timestamp="2024-10-20T11:36:39Z",
        kind="sell",
        volume_in_usd=Decimal("1"),
        from_token_address=ev["token_mint"],
        to_token_address=WSOL_MINT,
        from_token_amount="1",
        to_token_amount="1",
        price_from_in_usd=tok_usd / Decimal(ev["token_vault"]["ui_amount"]),
        price_to_in_usd=sol_usd / Decimal(ev["sol_vault"]["ui_amount"]),
        raw={},
    )
    result = measure_boundary_liquidity(
        pool_address=ev["pool"],
        token_mint=ev["token_mint"],
        creation_iso="2024-10-19T11:36:39Z",
        horizon_iso="2024-10-20T11:36:39Z",
        coingecko=_FakeCG(trade),
        rpc=_FakeRPC(ev["raw_transaction"]),
    )
    # Prices here are re-derived from the saved USD/amounts at default
    # Decimal precision, so the total reproduces to within a cent (the
    # exact valuation reproduction from the real trade lives in
    # test_route_c_accuracy.py); the point of this test is the
    # attached vault evidence and JSON serialisability.
    assert abs(result.boundary_liquidity_usd
               - Decimal(ev["boundary_liquidity_usd"])) < Decimal("0.01")
    assert result.vault_evidence is not None
    assert result.vault_evidence.method == "instruction_layout"
    assert result.vault_evidence.sol_vault.address == ev["sol_vault"]["address"]
    assert all(result.vault_evidence.checks.values())
    serialised = json.dumps(result.to_dict())
    assert ev["sol_vault"]["address"] in serialised
    assert "instruction_layout" in serialised
