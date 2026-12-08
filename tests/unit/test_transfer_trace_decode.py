"""Unit tests for SPL transfer decoding (transfer-trace module)
— SYNTHETIC fixtures only, plus one REAL transaction (the JOB
creation transaction, fetched read-only from Helius on 8 Dec
2026 and stored as tests/unit/fixtures/creation_tx_job.json)
that pins the decoder — and the Token-2022 program ID it
filters on — against on-chain data. These prove the decoder
handles ``transfer`` / ``transferChecked`` /
``transferCheckedWithFee``, filters to the JOB mint (via the
instruction mint for checked variants, via the transaction's
token balances for plain ``transfer``), ignores non-transfer
instructions, never attributes a transfer it cannot verify,
and names a counterparty wallet only when the token-account
owner is established. The synthetic tests are NOT historical
validation; the creation-transaction test is a regression
guard for the real program ID and the real instruction shape.
"""

from __future__ import annotations

import json
from pathlib import Path

from tailproof.identity.transfer_trace import (
    SPL_TOKEN_PROGRAM_ID,
    TOKEN_2022_PROGRAM_ID,
    decode_token_transfers,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OTHER_MINT = "OtherMint11111111111111111111111111111111111"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
BUYER2 = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz"
OTHER_WALLET = "OtherWallet1111111111111111111111111111111"
ATA_CREATOR = "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2"
ATA_BUYER2 = "2Ndgr9sNMQkWCLqhxaXGz534PzKNxMHfAXgL9dNeJsgx"
ATA_OTHER = "OtherAcct111111111111111111111111111111111"
ATA_UNKNOWN = "UnknownAcct11111111111111111111111111111111"

TRACED = {CREATOR: {ATA_CREATOR}, BUYER2: {ATA_BUYER2}}


def _keys():
    # Static account table: creator, mint, buyer2, creator ATA,
    # buyer2 ATA, other ATA, unknown ATA, token program.
    return [
        CREATOR,
        JOB_MINT,
        BUYER2,
        ATA_CREATOR,
        ATA_BUYER2,
        ATA_OTHER,
        ATA_UNKNOWN,
        TOKEN_2022_PROGRAM_ID,
    ]


def _balance(index, mint, owner, amount):
    return {
        "accountIndex": index,
        "mint": mint,
        "owner": owner,
        "uiTokenAmount": {"amount": str(amount), "decimals": 6},
    }


def _tx(
    signature="sig1",
    instructions=None,
    inner=None,
    balances=None,
    *,
    block_time=1793128408,
    slot=462184814,
    err=None,
):
    return {
        "slot": slot,
        "blockTime": block_time,
        "transaction": {
            "signatures": [signature],
            "message": {
                "accountKeys": _keys(),
                "instructions": instructions or [],
            },
        },
        "meta": {
            "err": err,
            "preTokenBalances": balances or [],
            "postTokenBalances": balances or [],
            "innerInstructions": inner or [],
        },
    }


def _checked_ix(source, destination, mint=JOB_MINT, amount=1_000_000,
                kind="transferChecked"):
    info = {
        "source": source,
        "destination": destination,
        "authority": CREATOR,
        "mint": mint,
        "tokenAmount": {"amount": str(amount), "decimals": 6},
    }
    if kind == "transferCheckedWithFee":
        info["feeAmount"] = {"amount": "1000", "decimals": 6}
    return {
        "programId": TOKEN_2022_PROGRAM_ID,
        "parsed": {"type": kind, "info": info},
    }


def _plain_ix(source, destination, amount=2_000_000):
    return {
        "programId": TOKEN_2022_PROGRAM_ID,
        "parsed": {
            "type": "transfer",
            "info": {
                "source": source,
                "destination": destination,
                "authority": CREATOR,
                "amount": str(amount),
            },
        },
    }


def _job_balances():
    # Creator ATA (index 3) and other ATA (index 5) hold JOB.
    return [
        _balance(3, JOB_MINT, CREATOR, 10_000_000),
        _balance(5, JOB_MINT, OTHER_WALLET, 5_000_000),
    ]


def test_transfer_checked_out_of_creator():
    tx = _tx(instructions=[_checked_ix(ATA_CREATOR, ATA_OTHER)],
             balances=_job_balances())
    transfers, stats = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    event = transfers[0]
    assert event["signature"] == "sig1"
    assert event["amount_raw"] == 1_000_000
    assert event["instruction_type"] == "transferChecked"
    assert event["traced"] == {CREATOR: "out"}
    assert event["destination_owner"] == OTHER_WALLET
    assert event["destination_owner_established"] is True
    assert event["source_owner"] == CREATOR
    assert stats["transfers_wrong_mint"] == 0


def test_transfer_checked_into_creator():
    tx = _tx(instructions=[_checked_ix(ATA_OTHER, ATA_CREATOR)],
             balances=_job_balances())
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    assert transfers[0]["traced"] == {CREATOR: "in"}
    assert transfers[0]["source_owner"] == OTHER_WALLET


def test_transfer_checked_with_fee_decodes():
    tx = _tx(
        instructions=[_checked_ix(
            ATA_CREATOR, ATA_OTHER, kind="transferCheckedWithFee")],
        balances=_job_balances(),
    )
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    assert transfers[0]["instruction_type"] == "transferCheckedWithFee"
    assert transfers[0]["amount_raw"] == 1_000_000


def test_transfer_checked_wrong_mint_filtered_out():
    tx = _tx(instructions=[_checked_ix(
        ATA_CREATOR, ATA_OTHER, mint=OTHER_MINT)],
        balances=_job_balances())
    transfers, stats = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []
    assert stats["transfers_wrong_mint"] == 1


def test_plain_transfer_mint_from_balances():
    # Plain `transfer` carries no mint: the source account's
    # balance entry establishes it is JOB.
    tx = _tx(instructions=[_plain_ix(ATA_CREATOR, ATA_OTHER)],
             balances=_job_balances())
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    assert transfers[0]["instruction_type"] == "transfer"
    assert transfers[0]["amount_raw"] == 2_000_000


def test_plain_transfer_wrong_mint_from_balances():
    balances = [
        _balance(3, OTHER_MINT, CREATOR, 10_000_000),
        _balance(5, OTHER_MINT, OTHER_WALLET, 5_000_000),
    ]
    tx = _tx(instructions=[_plain_ix(ATA_CREATOR, ATA_OTHER)],
             balances=balances)
    transfers, stats = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []
    assert stats["transfers_wrong_mint"] == 1


def test_plain_transfer_unverifiable_mint_is_skipped_not_attributed():
    # Neither side appears in the token balances: the mint cannot
    # be established, so the transfer is skipped and counted —
    # never attributed on a guess.
    tx = _tx(instructions=[_plain_ix(ATA_CREATOR, ATA_OTHER)],
             balances=[])
    transfers, stats = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []
    assert stats["transfers_skipped_unverified"] == 1


def test_non_transfer_instructions_ignored():
    ix = {
        "programId": TOKEN_2022_PROGRAM_ID,
        "parsed": {
            "type": "closeAccount",
            "info": {
                "account": ATA_CREATOR,
                "destination": CREATOR,
                "owner": CREATOR,
            },
        },
    }
    tx = _tx(instructions=[ix], balances=_job_balances())
    transfers, stats = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []
    assert stats["transfers_skipped_unverified"] == 0


def test_other_program_instructions_ignored():
    ix = {
        "programId": "SystemProgram1111111111111111111111111111111",
        "parsed": {
            "type": "transfer",
            "info": {
                "source": CREATOR,
                "destination": OTHER_WALLET,
                "lamports": 1000,
            },
        },
    }
    tx = _tx(instructions=[ix], balances=_job_balances())
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []


def test_spl_token_program_also_decodes():
    ix = _checked_ix(ATA_CREATOR, ATA_OTHER)
    ix["programId"] = SPL_TOKEN_PROGRAM_ID
    tx = _tx(instructions=[ix], balances=_job_balances())
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1


def test_inner_instruction_transfer_decodes():
    inner = [{
        "index": 0,
        "instructions": [_checked_ix(ATA_BUYER2, ATA_OTHER)],
    }]
    balances = [
        _balance(4, JOB_MINT, BUYER2, 90_000_000),
        _balance(5, JOB_MINT, OTHER_WALLET, 5_000_000),
    ]
    tx = _tx(instructions=[], inner=inner, balances=balances)
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    assert transfers[0]["instruction_index"] == "0.0"
    assert transfers[0]["traced"] == {BUYER2: "out"}


def test_transfer_between_two_traced_wallets_is_one_event():
    tx = _tx(instructions=[_checked_ix(ATA_CREATOR, ATA_BUYER2)],
             balances=[
                 _balance(3, JOB_MINT, CREATOR, 10_000_000),
                 _balance(4, JOB_MINT, BUYER2, 90_000_000),
             ])
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    assert transfers[0]["traced"] == {CREATOR: "out", BUYER2: "in"}


def test_self_transfer_between_own_accounts():
    tx = _tx(
        instructions=[_checked_ix(ATA_CREATOR, ATA_CREATOR)],
        balances=_job_balances(),
    )
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    assert transfers[0]["traced"] == {CREATOR: "self"}


def test_untraced_transfer_in_same_transaction_ignored():
    # The traced wallet is not on either side: not its transfer,
    # even though the transaction mentions the wallet elsewhere
    # (the fee payer is the creator in _keys).
    tx = _tx(instructions=[_checked_ix(ATA_OTHER, ATA_UNKNOWN)],
             balances=[
                 _balance(5, JOB_MINT, OTHER_WALLET, 5_000_000),
                 _balance(6, JOB_MINT, "Nobody11111111111111111111111",
                          1_000),
             ])
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []


def test_counterparty_owner_not_established_reports_token_account():
    # The destination account has no balance entry: the transfer
    # is still the creator's (the source account is known), but
    # the counterparty owner is not established — the address is
    # reported as a token account, never as a wallet.
    tx = _tx(instructions=[_checked_ix(ATA_CREATOR, ATA_UNKNOWN)],
             balances=[_balance(3, JOB_MINT, CREATOR, 10_000_000)])
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert len(transfers) == 1
    event = transfers[0]
    assert event["destination_token_account"] == ATA_UNKNOWN
    assert event["destination_owner"] is None
    assert event["destination_owner_established"] is False


def test_failed_transaction_decodes_to_nothing():
    tx = _tx(instructions=[_checked_ix(ATA_CREATOR, ATA_OTHER)],
             balances=_job_balances(), err={"InstructionError": [0, "Custom"]})
    transfers, _ = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []


def test_unparsed_token_program_instruction_counted_not_decoded():
    ix = {
        "programId": TOKEN_2022_PROGRAM_ID,
        "data": "deadbeef",
    }
    tx = _tx(instructions=[ix], balances=_job_balances())
    transfers, stats = decode_token_transfers(tx, JOB_MINT, TRACED)
    assert transfers == []
    assert stats["instructions_unparsed"] == 1


def test_malformed_transaction_decodes_to_nothing():
    transfers, _ = decode_token_transfers(None, JOB_MINT, TRACED)
    assert transfers == []
    transfers, _ = decode_token_transfers({}, JOB_MINT, TRACED)
    assert transfers == []
    transfers, _ = decode_token_transfers(
        {"meta": {}, "transaction": {}}, JOB_MINT, TRACED)
    assert transfers == []


def test_no_traced_wallets_decodes_to_nothing():
    tx = _tx(instructions=[_checked_ix(ATA_CREATOR, ATA_OTHER)],
             balances=_job_balances())
    transfers, _ = decode_token_transfers(tx, JOB_MINT, {})
    assert transfers == []


def test_token_2022_program_id_is_the_on_chain_address():
    """Regression guard (8 Dec 2026): the module first shipped
    with a wrong Token-2022 tail
    (``...EPFUv6PH3k4mPjJk9b``), which silently decoded nothing
    on real transactions — the own live check found
    ``instructions_examined: 0`` on the real creation
    transaction. The on-chain address, confirmed by the creation
    transaction itself (its token accounts are owned by it, its
    transferChecked instructions run on it), by the Helius docs
    and the Solana Token-2022 guides, and by the repo's own
    earlier tests, is ``...EPFLC1PHnBqCXEpPxuEb``."""
    assert TOKEN_2022_PROGRAM_ID == (
        "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
    )


def test_real_creation_transaction_decodes_both_purchases():
    """The real JOB creation transaction (read-only Helius fetch,
    8 Dec 2026; fixture trimmed to the message, the balances and
    the inner instructions — no fields added or altered) carries
    two Token-2022 transferChecked instructions: the bonding
    curve vault -> creator ATA (10,099,058.765812 JOB) and the
    bonding curve vault -> second-buyer ATA
    (91,668,723.978398 JOB). The decoder must find both, with
    the counterparty owners established from the balances on
    both sides (the vault's owner is the bonding-curve
    authority, named in the balances). This test would have
    caught the wrong Token-2022 program ID: with it, zero
    instructions are examined and zero transfers are found."""
    fixture = json.loads(
        (
            Path(__file__).parent
            / "fixtures"
            / "creation_tx_job.json"
        ).read_text()
    )
    transfers, stats = decode_token_transfers(
        fixture, JOB_MINT, TRACED)
    assert stats["instructions_examined"] > 0
    assert len(transfers) == 2
    by_destination = {
        event["destination_token_account"]: event
        for event in transfers
    }
    creator_event = by_destination[ATA_CREATOR]
    assert creator_event["amount_raw"] == 10_099_058_765_812
    assert creator_event["instruction_type"] == "transferChecked"
    assert creator_event["instruction_index"] == "3.2"
    assert creator_event["traced"] == {CREATOR: "in"}
    assert creator_event["destination_owner"] == CREATOR
    assert creator_event["destination_owner_established"] is True
    # The source is the bonding-curve vault; its owner (the
    # bonding-curve authority) IS named in the balances.
    assert creator_event["source_token_account"] == (
        "Bhy13qjo7tso6HEA5xzVbjocoGrxhuuM7XixAvCEyhHW"
    )
    assert creator_event["source_owner"] == (
        "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ"
    )
    assert creator_event["source_owner_established"] is True
    buyer_event = by_destination[ATA_BUYER2]
    assert buyer_event["amount_raw"] == 91_668_723_978_398
    assert buyer_event["instruction_type"] == "transferChecked"
    assert buyer_event["instruction_index"] == "5.2"
    assert buyer_event["traced"] == {BUYER2: "in"}
    assert buyer_event["destination_owner"] == BUYER2
    assert buyer_event["destination_owner_established"] is True
    assert buyer_event["source_token_account"] == (
        "Bhy13qjo7tso6HEA5xzVbjocoGrxhuuM7XixAvCEyhHW"
    )
    assert buyer_event["source_owner"] == (
        "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ"
    )
    assert buyer_event["source_owner_established"] is True
    assert (
        creator_event["signature"]
        == buyer_event["signature"]
        == fixture["transaction"]["signatures"][0]
    )
