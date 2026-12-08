"""Synthetic unit tests for the pump.fun create/create_v2 decoder.

SYNTHETIC FIXTURES ONLY. These prove the decoder runs and handles
the shapes it must handle (top-level create and create_v2, inner/CPI
create, failed tx, versioned tx with loaded addresses, unrecognized
discriminator counted as a failure, unrelated tx ignored). They are
NOT historical validation — real-transaction validation is the
recorded JOB creation transaction (see IMPLEMENT_REPORT.md in the
lane directory).
"""

import hashlib

from tailproof.population.pumpfun import (
    CREATE_DISCRIMINATOR,
    CREATE_V2_DISCRIMINATOR,
    PUMPFUN_PROGRAM,
    WSOL_MINT,
    _b58encode,
    anchor_discriminator,
    b58decode,
    decode_block,
)

PUMPSWAP_PROGRAM = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"
POOL = "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ"
BASE = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
QUOTE = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"  # USDC
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
USER = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz"
OTHER = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
MINT_AUTH = "TSLvdd1pWpHVjahSpsvCXUbgwsL3JAcvokwaKt1eokM"
GLOBAL = "4wTV1YmiEkRvAtNtsSGPtUrqRYQMe5SKy2uB4Jjaxnjf"
SYSTEM = "11111111111111111111111111111111"
TOKEN_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
ATOKEN = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"
MAYHEM = "MAyhSmzXzV1pTf7LsNkrNwkWKTo4ougAJ1PPg47MD4e"

NAME = "DogWifJob"
SYMBOL = "JOB"
URI = "https://example.invalid/ipfs/QmTest"


def _str_bytes(s: str) -> bytes:
    raw = s.encode("utf-8")
    return len(raw).to_bytes(4, "little") + raw


def _create_data(discriminator: bytes, name=NAME, symbol=SYMBOL,
                 uri=URI, creator=CREATOR, trailing=b""):
    raw = (
        discriminator
        + _str_bytes(name)
        + _str_bytes(symbol)
        + _str_bytes(uri)
        + b58decode(creator)
        + trailing
    )
    return _b58encode(raw)


def _create_v2_data(**kwargs):
    # is_mayhem_mode=false (1 byte) + is_cashback_enabled None (1 byte),
    # as in the recorded JOB creation transaction's trailing bytes.
    return _create_data(CREATE_V2_DISCRIMINATOR, trailing=b"\x00\x00",
                        **kwargs)


def _tx(message, meta=None, signature="sig1"):
    return {
        "transaction": {"signatures": [signature], "message": message},
        "meta": meta or {"err": None},
    }


def _block(txs, slot=462184814, block_time=1793128408):
    return {
        "blockHeight": 430158757,
        "blockTime": block_time,
        "blockhash": "H7LTJzUmQWBgk4Ghmhpa9qGV2Z9UYAesCNKXAZ7fLLe3",
        "parentSlot": slot - 1,
        "transactions": txs,
    }


def _create_accounts():
    # IDL create layout (14): mint, mint_authority, bonding_curve,
    # associated_bonding_curve, global, mpl_token_metadata, metadata,
    # user, system_program, token_program, associated_token_program,
    # rent, event_authority, program.
    return [BASE, MINT_AUTH, POOL, "vault111", GLOBAL, "metaqbxx",
            "metadata111", CREATOR, SYSTEM, OTHER, ATOKEN, "rent111",
            "eventauth11", PUMPFUN_PROGRAM]


def _create_v2_accounts():
    # IDL create_v2 layout (16 base): mint, mint_authority,
    # bonding_curve, associated_bonding_curve, global, user,
    # system_program, token_program (Token-2022),
    # associated_token_program, mayhem_program_id, global_params,
    # sol_vault, mayhem_state, mayhem_token_vault, event_authority,
    # program.
    return [BASE, MINT_AUTH, POOL, "vault111", GLOBAL, CREATOR, SYSTEM,
            TOKEN_2022, ATOKEN, MAYHEM, "globalparams", "solvault11",
            "mayhemstate", "mayhemvault", "eventauth11", PUMPFUN_PROGRAM]


def test_top_level_create():
    msg = {
        "accountKeys": _create_accounts(),
        "instructions": [{
            "programIdIndex": 13,
            "accounts": list(range(14)),
            "data": _create_data(CREATE_DISCRIMINATOR),
        }],
    }
    out = decode_block(_block([_tx(msg)]), slot=462184814)
    assert len(out.records) == 1 and out.failures == []
    r = out.records[0]
    assert r.instruction == "create"
    assert r.pool == POOL and r.base_mint == BASE
    assert r.quote_mint == WSOL_MINT  # create is always SOL-quoted
    assert r.creator == CREATOR and r.user == CREATOR
    assert r.name == NAME and r.symbol == SYMBOL and r.uri == URI
    assert r.success is True and r.path == "0"
    assert r.slot == 462184814 and r.block_time == 1793128408
    assert r.event_key == (POOL, BASE, WSOL_MINT, 462184814, "sig1")


def test_top_level_create_v2():
    msg = {
        "accountKeys": _create_v2_accounts(),
        "instructions": [{
            "programIdIndex": 15,
            "accounts": list(range(16)),
            "data": _create_v2_data(),
        }],
    }
    out = decode_block(_block([_tx(msg)]), slot=462184814)
    assert len(out.records) == 1 and out.failures == []
    r = out.records[0]
    assert r.instruction == "create_v2"
    assert r.pool == POOL and r.base_mint == BASE
    assert r.quote_mint == WSOL_MINT  # no remaining accounts: SOL quote
    assert r.creator == CREATOR and r.user == CREATOR
    assert r.name == NAME and r.symbol == SYMBOL and r.uri == URI
    assert r.success is True and r.path == "0"


def test_create_v2_non_sol_quote_mint():
    # Remaining accounts select the quote mint (IDL create_v2 docs):
    # quote_mint first (position 16), then the associated quote
    # bonding curve and the quote token program.
    accounts = _create_v2_accounts() + [QUOTE, "quotevault", OTHER]
    msg = {
        "accountKeys": accounts,
        "instructions": [{
            "programIdIndex": 15,
            "accounts": list(range(19)),
            "data": _create_v2_data(),
        }],
    }
    out = decode_block(_block([_tx(msg)]), slot=462184814)
    assert len(out.records) == 1 and out.failures == []
    assert out.records[0].quote_mint == QUOTE
    assert out.records[0].event_key[2] == QUOTE


def test_inner_cpi_create():
    # A launchpad CPI-ing into pump.fun create_v2: the create is an
    # inner instruction of a top-level instruction on another program.
    msg = {
        "accountKeys": _create_v2_accounts() + ["launcher1111111111111111111111"],
        "instructions": [{
            "programIdIndex": 16,
            "accounts": [0, 5],
            "data": _b58encode(b"launchpad-dispatch"),
        }],
    }
    meta = {"err": None, "innerInstructions": [{
        "index": 0,
        "instructions": [{
            "programIdIndex": 15,
            "accounts": list(range(16)),
            "data": _create_v2_data(),
            "stackHeight": 2,
        }],
    }]}
    out = decode_block(_block([_tx(msg, meta)]), slot=462184814)
    assert len(out.records) == 1 and out.failures == []
    assert out.records[0].path == "0.0"
    assert out.records[0].pool == POOL and out.records[0].success is True


def test_failed_tx_recorded_not_success():
    msg = {
        "accountKeys": _create_v2_accounts(),
        "instructions": [{
            "programIdIndex": 15,
            "accounts": list(range(16)),
            "data": _create_v2_data(),
        }],
    }
    out = decode_block(
        _block([_tx(msg, {"err": {"InstructionError": [0, "Custom"]}})]),
        slot=462184814,
    )
    assert len(out.records) == 1
    assert out.records[0].success is False
    assert out.records[0].slot == 462184814


def test_versioned_tx_with_loaded_addresses():
    # v0/v1 transaction: the pump program and most accounts arrive via
    # loadedAddresses; instruction indexes resolve against static keys
    # + loaded writable + loaded readonly, in that order.
    # Full keys: static [CREATOR=0, BASE=1, SYSTEM=2]
    #   + writable [POOL=3, MINT_AUTH=4, GLOBAL=5, vault=6]
    #   + readonly [TOKEN_2022=7, ATOKEN=8, MAYHEM=9,
    #     PUMPFUN_PROGRAM=10, globalparams=11, solvault11=12,
    #     mayhemstate=13, mayhemvault=14, eventauth11=15].
    # create_v2 IDL positions map to full keys as:
    #   mint 0->1, mint_authority 1->4, bonding_curve 2->3,
    #   associated_bonding_curve 3->6, global 4->5, user 5->0,
    #   system_program 6->2, token_program 7->7,
    #   associated_token_program 8->8, mayhem_program_id 9->9,
    #   global_params 10->11, sol_vault 11->12, mayhem_state 12->13,
    #   mayhem_token_vault 13->14, event_authority 14->15, program 15->10.
    msg = {
        "accountKeys": [CREATOR, BASE, SYSTEM],
        "instructions": [{
            "programIdIndex": 10,
            "accounts": [1, 4, 3, 6, 5, 0, 2, 7, 8, 9, 11, 12, 13, 14, 15, 10],
            "data": _create_v2_data(),
        }],
        "addressTableLookups": [{
            "accountKey": "lookuptable11111111111111111111111111",
            "writableIndexes": [0, 1, 2, 3],
            "readonlyIndexes": [0, 1, 2, 3, 4, 5, 6, 7, 8],
        }],
    }
    meta = {
        "err": None,
        "loadedAddresses": {
            "writable": [POOL, MINT_AUTH, GLOBAL, "vault111"],
            "readonly": [TOKEN_2022, ATOKEN, MAYHEM, PUMPFUN_PROGRAM,
                         "globalparams", "solvault11", "mayhemstate",
                         "mayhemvault", "eventauth11"],
        },
    }
    out = decode_block(_block([_tx(msg, meta)]), slot=462184814)
    assert out.failures == [], out.failures
    assert len(out.records) == 1
    r = out.records[0]
    assert r.instruction == "create_v2"
    assert r.pool == POOL and r.base_mint == BASE
    assert r.creator == CREATOR and r.user == CREATOR
    assert r.quote_mint == WSOL_MINT


def test_unrecognized_discriminator_counted_as_failure():
    # A pump.fun buy_exact_sol_in instruction: not a creation, but it
    # must be counted as a decoding failure, never silently dropped.
    buy_disc = hashlib.sha256(b"global:buy_exact_sol_in").digest()[:8]
    msg = {
        "accountKeys": _create_v2_accounts(),
        "instructions": [{
            "programIdIndex": 15,
            "accounts": list(range(16)),
            "data": _b58encode(buy_disc + b"\x00" * 17),
        }],
    }
    out = decode_block(_block([_tx(msg)]), slot=462184814)
    assert out.records == []
    assert len(out.failures) == 1
    f = out.failures[0]
    assert f.discriminator == buy_disc.hex()
    assert f.reason == "unrecognized instruction"
    assert f.path == "0" and f.slot == 462184814


def test_random_unknown_discriminator_counted_as_failure():
    msg = {
        "accountKeys": _create_v2_accounts(),
        "instructions": [{
            "programIdIndex": 15,
            "accounts": list(range(16)),
            "data": _b58encode(bytes([1, 2, 3, 4, 5, 6, 7, 8]) + b"\x00" * 4),
        }],
    }
    out = decode_block(_block([_tx(msg)]), slot=462184814)
    assert out.records == []
    assert len(out.failures) == 1
    assert out.failures[0].discriminator == "0102030405060708"


def test_malformed_create_args_counted_as_failure():
    # create_v2 discriminator, but the data ends mid-name.
    raw = CREATE_V2_DISCRIMINATOR + (10).to_bytes(4, "little") + b"ab"
    msg = {
        "accountKeys": _create_v2_accounts(),
        "instructions": [{
            "programIdIndex": 15,
            "accounts": list(range(16)),
            "data": _b58encode(raw),
        }],
    }
    out = decode_block(_block([_tx(msg)]), slot=462184814)
    assert out.records == []
    assert len(out.failures) == 1
    assert out.failures[0].reason == "malformed create args"


def test_unrelated_tx_ignored():
    msg = {
        "accountKeys": [OTHER, CREATOR],
        "instructions": [{
            "programIdIndex": 0,
            "accounts": [0, 1],
            "data": _b58encode(b"not-a-pumpfun-instruction"),
        }],
    }
    out = decode_block(_block([_tx(msg)]), slot=462184814)
    assert out.records == [] and out.failures == []


def test_none_block_is_empty():
    out = decode_block(None, slot=462184814)
    assert out.records == [] and out.failures == []


def test_discriminators_are_anchor_sighashes():
    assert CREATE_DISCRIMINATOR == hashlib.sha256(
        b"global:create").digest()[:8]
    assert CREATE_V2_DISCRIMINATOR == hashlib.sha256(
        b"global:create_v2").digest()[:8]
    assert anchor_discriminator("create") == CREATE_DISCRIMINATOR
    assert anchor_discriminator("create_v2") == CREATE_V2_DISCRIMINATOR
    assert PUMPFUN_PROGRAM == (
        "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P")
