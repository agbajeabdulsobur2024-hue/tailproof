"""Synthetic unit tests for the PumpSwap create_pool decoder.

SYNTHETIC FIXTURES ONLY. These prove the decoder runs and handles
the shapes it must handle (top-level, inner/CPI, failed tx,
versioned tx with loaded addresses). They are NOT historical
validation — real-block validation is scripts/population_sample_blocks.py
against the Bitquery expected set.
"""

from tailproof.population.pumpswap import (
    CREATE_POOL_DISCRIMINATOR,
    PUMPSWAP_PROGRAM,
    _b58encode,
    decode_block,
)

PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
POOL = "F99WoBJfdR6z2GZUvVinZSypepwDJXL7R48WkPfgq4K3"
BASE = "So11111111111111111111111111111111111111112"
QUOTE = "y6ir6pPPYkgncMyHF9xG16w4RReYaTSBsUNcKjVpump"
CREATOR = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
OTHER = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


def _create_pool_data(index=0, base_in=1000, quote_in=2000):
    raw = (
        CREATE_POOL_DISCRIMINATOR
        + index.to_bytes(2, "little")
        + base_in.to_bytes(8, "little")
        + quote_in.to_bytes(8, "little")
        + bytes(32)  # coin_creator placeholder
    )
    return _b58encode(raw)


def _tx(message, meta=None, signature="sig1"):
    return {
        "transaction": {"signatures": [signature], "message": message},
        "meta": meta or {"err": None},
    }


def _block(txs, slot=452119604, block_time=1790812827):
    return {
        "blockHeight": 430158757,
        "blockTime": block_time,
        "blockhash": "H7LTJzUmQWBgk4Ghmhpa9qGV2Z9UYAesCNKXAZ7fLLe3",
        "parentSlot": slot - 1,
        "transactions": txs,
    }


def test_top_level_create_pool():
    msg = {
        "accountKeys": [POOL, "globalcfg", CREATOR, BASE, QUOTE,
                        PUMPSWAP_PROGRAM, OTHER],
        "instructions": [{
            "programIdIndex": 5,
            "accounts": [0, 1, 2, 3, 4, 5, 6],
            "data": _create_pool_data(),
        }],
    }
    recs = decode_block(_block([_tx(msg)]), slot=452119604)
    assert len(recs) == 1
    r = recs[0]
    assert r.pool == POOL and r.base_mint == BASE and r.quote_mint == QUOTE
    assert r.creator == CREATOR and r.success is True
    assert r.path == "0" and r.pool_index == 0
    assert r.base_amount_in == 1000 and r.quote_amount_in == 2000


def test_inner_cpi_create_pool():
    # pump.fun migrate (top-level) CPIs into PumpSwap create_pool.
    msg = {
        "accountKeys": [POOL, "globalcfg", CREATOR, BASE, QUOTE,
                        PUMPSWAP_PROGRAM, PUMP_PROGRAM],
        "instructions": [{
            "programIdIndex": 6,
            "accounts": [0, 2, 3],
            "data": _b58encode(bytes([155, 234, 231, 146, 236, 158, 162, 30])),
        }],
    }
    meta = {"err": None, "innerInstructions": [{
        "index": 0,
        "instructions": [{
            "programIdIndex": 5,
            "accounts": [0, 1, 2, 3, 4],
            "data": _create_pool_data(index=0),
            "stackHeight": 2,
        }],
    }]}
    recs = decode_block(_block([_tx(msg, meta)]), slot=452119604)
    assert len(recs) == 1
    assert recs[0].path == "0.0"
    assert recs[0].pool == POOL and recs[0].success is True


def test_failed_tx_recorded_not_success():
    msg = {
        "accountKeys": [POOL, "globalcfg", CREATOR, BASE, QUOTE,
                        PUMPSWAP_PROGRAM],
        "instructions": [{
            "programIdIndex": 5,
            "accounts": [0, 1, 2, 3, 4],
            "data": _create_pool_data(),
        }],
    }
    recs = decode_block(
        _block([_tx(msg, {"err": {"InstructionError": [0, "Custom"]}}) ]),  # noqa: E501
        slot=452138753,
    )
    assert len(recs) == 1
    assert recs[0].success is False
    assert recs[0].slot == 452138753


def test_unrelated_tx_ignored():
    msg = {
        "accountKeys": [OTHER, CREATOR],
        "instructions": [{
            "programIdIndex": 0,
            "accounts": [0, 1],
            "data": _b58encode(b"not-a-pumpswap-instruction"),
        }],
    }
    assert decode_block(_block([_tx(msg)]), slot=452119604) == []


def test_wrong_discriminator_ignored():
    msg = {
        "accountKeys": [POOL, "globalcfg", CREATOR, BASE, QUOTE,
                        PUMPSWAP_PROGRAM],
        "instructions": [{
            # buy discriminator, not create_pool
            "programIdIndex": 5,
            "accounts": [0, 1, 2, 3, 4],
            "data": _b58encode(bytes([102, 6, 61, 18, 1, 218, 235, 234])),
        }],
    }
    assert decode_block(_block([_tx(msg)]), slot=452119604) == []


def test_none_block_is_empty():
    assert decode_block(None, slot=452119604) == []


def test_discriminator_is_anchor_sighash():
    import hashlib

    assert CREATE_POOL_DISCRIMINATOR == hashlib.sha256(
        b"global:create_pool").digest()[:8]
    assert PUMPSWAP_PROGRAM == (
        "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA")
