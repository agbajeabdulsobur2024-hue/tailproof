"""Tests for tailproof.identity.creator — SYNTHETIC fixtures only.

Covered: pump.fun `create` instruction decoding (Borsh strings
parsed in order, never a fixed offset); creator identification
from a creation transaction (three confirmations, plus the
unsupported / unconfirmed failure kinds, never a crash);
the bounded, checkpoint-resumed walk (budget respected, resume
across runs, completed-record reuse from a prior investigation
and from the checkpoint file, invalid records ignored, RPC
failure degrades to failed); the holding resolution (largest
accounts first, token-accounts fallback, zero balance).
No live calls; the fake RPC serves scripted pages.
"""

from __future__ import annotations

import json

import pytest

from tailproof.identity.creator import (
    CREATOR_WALK_PAGE_BUDGET,
    PUMPFUN_PROGRAM_ID,
    identify_creator_from_transaction,
    parse_pumpfun_create_instruction,
    resolve_creator,
    resolve_creator_holding,
    validate_completed_creator_record,
)
from tailproof.providers.solana_rpc.client import (
    SolanaRpcError,
    base58_decode,
    base58_encode,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
CREATOR_ATA = "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2"
SECOND_BUYER = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz"
CREATION_SIG = "earliestSig111111111111111111111111111111111"
FIRST_PURCHASE_RAW = 10_099_058_765_812


def _borsh_str(value: str) -> bytes:
    raw = value.encode("utf-8")
    return len(raw).to_bytes(4, "little") + raw


def _create_data(*, name="DogWifJob", symbol="JOB",
                 uri="https://example.invalid/ipfs/QmTest",
                 creator=CREATOR):
    raw = (
        bytes.fromhex("d6904cec5f8b31b4")
        + _borsh_str(name)
        + _borsh_str(symbol)
        + _borsh_str(uri)
        + base58_decode(creator)
    )
    return base58_encode(raw)


def _creation_tx(*, creator=CREATOR, fee_payer=CREATOR,
                 with_create=True, first_purchase=True,
                 create_data=None):
    instructions = []
    if with_create:
        instructions.append({
            "programId": PUMPFUN_PROGRAM_ID,
            "data": create_data or _create_data(creator=creator),
        })
    balances = []
    if first_purchase:
        balances.append({
            "accountIndex": 3,
            "mint": JOB_MINT,
            "owner": creator,
            "uiTokenAmount": {
                "amount": str(FIRST_PURCHASE_RAW),
                "uiAmountString": "10099058.765812",
                "decimals": 6,
            },
        })
    return {
        "slot": 462184814,
        "blockTime": 1793128408,
        "transaction": {"message": {
            "accountKeys": [
                {"pubkey": fee_payer, "signer": True, "writable": True},
                {"pubkey": JOB_MINT, "signer": True, "writable": True},
                {"pubkey": SECOND_BUYER, "signer": True,
                 "writable": True},
                {"pubkey": CREATOR_ATA, "signer": False,
                 "writable": True},
            ],
            "instructions": instructions,
        }},
        "meta": {"postTokenBalances": balances, "err": None},
    }


def _page(count, *, start=0):
    """``count`` signature rows, newest first."""
    return [
        {"signature": f"sig{start + i:06d}",
         "slot": 462184814 - start - i,
         "blockTime": 1793128408 - start - i,
         "err": None}
        for i in range(count)
    ]


class FakeRpc:
    """Scripted RPC: pages are served in order, then []."""

    def __init__(self, pages, *, tx=None, fail_on_call=None,
                 owner_accounts=None):
        self._pages = [list(p) for p in pages]
        self._tx = tx
        self._fail_on_call = fail_on_call
        self._owner_accounts = owner_accounts
        self.signature_calls: list[dict] = []
        self.transaction_calls: list[str] = []
        self.owner_calls: list[tuple[str, str]] = []

    def get_signatures_for_address(self, address, *, limit=1000,
                                   before=None, until=None):
        self.signature_calls.append(
            {"address": address, "limit": limit, "before": before,
             "until": until})
        if (self._fail_on_call is not None
                and len(self.signature_calls) == self._fail_on_call):
            raise SolanaRpcError("boom")
        return self._pages.pop(0) if self._pages else []

    def get_transaction(self, signature, **kw):
        self.transaction_calls.append(signature)
        return self._tx

    def get_token_accounts_by_owner(self, owner, mint):
        self.owner_calls.append((owner, mint))
        return self._owner_accounts


class NoMethodRpc:
    """An RPC client without the creator-walk methods (old stubs)."""


def _completed_record():
    return {
        "status": "complete",
        "mint": JOB_MINT,
        "creator": CREATOR,
        "creation_signature": CREATION_SIG,
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
        "creation_block_time_unix": 1793128408,
        "token_name": "DogWifJob",
        "token_symbol": "JOB",
        "confirmations": ["fee_payer_and_signer", "creator_argument",
                          "first_purchase"],
        "first_purchase_amount_raw": FIRST_PURCHASE_RAW,
        "first_purchase_token_account": CREATOR_ATA,
        "pages_walked": 1055,
        "pages_walked_this_run": 55,
        "signatures_walked": 1_054_702,
        "walk_complete": True,
        "observed_at_utc": "2026-12-08T02:23:00Z",
        "retrieved_from": "live_walk",
        "error": None,
        "holding": None,
        "holding_error": None,
    }


# -- instruction parsing ----------------------------------------------------

def test_parse_create_decodes_creator_after_variable_strings():
    """The creator is read after the Borsh name/symbol/URI — a
    longer URI moves it, and the parse follows."""
    parsed = parse_pumpfun_create_instruction(
        _create_data(uri="https://example.invalid/a-much-longer-uri-here"))
    assert parsed is not None
    assert parsed["creator"] == CREATOR
    assert parsed["name"] == "DogWifJob"
    assert parsed["symbol"] == "JOB"


def test_parse_create_rejects_non_create_data():
    assert parse_pumpfun_create_instruction(
        base58_encode(bytes.fromhex("0000000000000000") + b"x" * 40)
    ) is None
    assert parse_pumpfun_create_instruction("") is None
    assert parse_pumpfun_create_instruction("not base58!!") is None
    # Truncated mid-creator: unparseable, never guessed.
    raw = base58_decode(_create_data())
    assert parse_pumpfun_create_instruction(
        base58_encode(raw[:-10])) is None


# -- identification from the transaction ------------------------------------

def test_identify_creator_three_confirmations():
    identified = identify_creator_from_transaction(
        _creation_tx(), JOB_MINT)
    assert identified["creator"] == CREATOR
    assert identified["confirmations"] == [
        "fee_payer_and_signer", "creator_argument", "first_purchase"]
    assert identified["first_purchase_amount_raw"] == FIRST_PURCHASE_RAW
    assert identified["first_purchase_token_account"] == CREATOR_ATA
    assert identified["token_name"] == "DogWifJob"
    assert identified["token_symbol"] == "JOB"


def test_identify_creator_failure_kinds_never_crash():
    fee_mismatch = identify_creator_from_transaction(
        _creation_tx(fee_payer=SECOND_BUYER), JOB_MINT)
    assert fee_mismatch["kind"] == "unconfirmed"
    assert "disagree" in fee_mismatch["error"]

    no_create = identify_creator_from_transaction(
        _creation_tx(with_create=False), JOB_MINT)
    assert no_create["kind"] == "unsupported"
    assert "no pump.fun create instruction" in no_create["error"]

    no_buy = identify_creator_from_transaction(
        _creation_tx(first_purchase=False), JOB_MINT)
    assert no_buy["kind"] == "unconfirmed"
    assert "no first purchase" in no_buy["error"]

    assert identify_creator_from_transaction({}, JOB_MINT)["kind"] \
        == "unconfirmed"
    assert identify_creator_from_transaction(None, JOB_MINT)["kind"] \
        == "unconfirmed"


# -- the walk ---------------------------------------------------------------

def test_walk_completes_on_short_page_and_reads_creation_tx():
    rpc = FakeRpc([_page(1000, start=0), _page(3, start=1000)],
                  tx=_creation_tx())
    record = resolve_creator(rpc, JOB_MINT, pace_s=0)
    assert record["status"] == "complete"
    assert record["creator"] == CREATOR
    # Earliest signature is the last entry of the short page.
    assert record["creation_signature"] == "sig001002"
    assert record["creation_slot"] == 462184814 - 1002
    assert record["creation_block_time"] == "2026-10-27T18:56:46Z"
    assert record["pages_walked"] == 2
    assert record["signatures_walked"] == 1003
    assert record["walk_complete"] is True
    assert len(rpc.signature_calls) == 2
    assert rpc.signature_calls[0]["before"] is None
    assert rpc.signature_calls[0]["limit"] == 1000
    assert rpc.signature_calls[1]["before"] == "sig000999"
    assert rpc.transaction_calls == ["sig001002"]


def test_walk_budget_respected_and_resumes_from_checkpoint(tmp_path):
    pages = [_page(1000, start=0), _page(1000, start=1000),
             _page(1000, start=2000), _page(3, start=3000)]
    rpc = FakeRpc(pages, tx=_creation_tx())
    first = resolve_creator(
        rpc, JOB_MINT, checkpoint_dir=tmp_path, max_pages=2, pace_s=0)
    assert first["status"] == "incomplete"
    assert first["pages_walked"] == 2
    assert first["pages_walked_this_run"] == 2
    assert first["signatures_walked"] == 2000
    assert "2 page(s) walked" in first["error"]
    assert len(rpc.signature_calls) == 2
    checkpoint = json.loads(
        (tmp_path / f"creator-walk-{JOB_MINT}.json").read_text())
    assert checkpoint["status"] == "incomplete"
    assert checkpoint["cursor"] == "sig001999"

    second = resolve_creator(
        rpc, JOB_MINT, checkpoint_dir=tmp_path, max_pages=2, pace_s=0)
    assert second["status"] == "complete"
    assert second["pages_walked"] == 4
    assert second["pages_walked_this_run"] == 2
    assert second["signatures_walked"] == 3003
    assert second["creation_signature"] == "sig003002"
    assert len(rpc.signature_calls) == 4
    # The resume call continued from the saved cursor.
    assert rpc.signature_calls[2]["before"] == "sig001999"


def test_walk_budget_default_is_200_pages():
    assert CREATOR_WALK_PAGE_BUDGET == 200


def test_completed_checkpoint_reused_with_zero_calls(tmp_path):
    rpc = FakeRpc([_page(1000, start=0), _page(3, start=1000)],
                  tx=_creation_tx())
    first = resolve_creator(rpc, JOB_MINT, checkpoint_dir=tmp_path,
                            pace_s=0)
    assert first["status"] == "complete"
    calls_after_first = len(rpc.signature_calls)
    second = resolve_creator(rpc, JOB_MINT, checkpoint_dir=tmp_path,
                             pace_s=0)
    assert second["status"] == "complete"
    assert second["retrieved_from"] == "checkpoint"
    assert len(rpc.signature_calls) == calls_after_first
    assert rpc.transaction_calls == ["sig001002"]


def test_prior_record_reused_with_zero_calls():
    rpc = FakeRpc([_page(1000, start=0)], tx=_creation_tx())
    record = resolve_creator(
        rpc, JOB_MINT, prior_creator_record=_completed_record(),
        pace_s=0)
    assert record["status"] == "complete"
    assert record["creator"] == CREATOR
    assert record["retrieved_from"] == "prior_investigation_record"
    assert rpc.signature_calls == []
    assert rpc.transaction_calls == []


def test_invalid_prior_record_is_ignored_not_trusted():
    rpc = FakeRpc([_page(1000, start=0), _page(3, start=1000)],
                  tx=_creation_tx())
    wrong_mint = _completed_record()
    wrong_mint["mint"] = "OtherMint11111111111111111111111111111111"
    record = resolve_creator(rpc, JOB_MINT,
                             prior_creator_record=wrong_mint, pace_s=0)
    assert record["status"] == "complete"
    assert record["retrieved_from"] == "live_walk"

    incomplete_prior = _completed_record()
    incomplete_prior["status"] = "incomplete"
    rpc2 = FakeRpc([_page(1000, start=0), _page(3, start=1000)],
                   tx=_creation_tx())
    record2 = resolve_creator(rpc2, JOB_MINT,
                              prior_creator_record=incomplete_prior,
                              pace_s=0)
    assert record2["status"] == "complete"
    assert record2["retrieved_from"] == "live_walk"


def test_walk_failure_degrades_to_failed_not_crash():
    rpc = FakeRpc([_page(1000, start=0)], tx=_creation_tx(),
                  fail_on_call=1)
    record = resolve_creator(rpc, JOB_MINT, pace_s=0)
    assert record["status"] == "failed"
    assert "walk failed" in record["error"]
    assert record["creator"] is None


def test_empty_first_page_is_failed_not_zero():
    rpc = FakeRpc([], tx=_creation_tx())
    record = resolve_creator(rpc, JOB_MINT, pace_s=0)
    assert record["status"] == "failed"
    assert "no signatures returned" in record["error"]


def test_corrupt_checkpoint_is_ignored_and_walk_restarts(tmp_path):
    path = tmp_path / f"creator-walk-{JOB_MINT}.json"
    path.write_text("{not json")
    rpc = FakeRpc([_page(1000, start=0), _page(3, start=1000)],
                  tx=_creation_tx())
    record = resolve_creator(rpc, JOB_MINT, checkpoint_dir=tmp_path,
                             pace_s=0)
    assert record["status"] == "complete"
    assert rpc.signature_calls[0]["before"] is None


def test_client_without_walk_method_is_not_attempted():
    record = resolve_creator(NoMethodRpc(), JOB_MINT, pace_s=0)
    assert record["status"] == "not_attempted"
    assert "no creator lookup ran" in record["error"]


def test_validate_completed_creator_record():
    assert validate_completed_creator_record(_completed_record(), JOB_MINT)
    assert not validate_completed_creator_record(
        _completed_record(), "OtherMint11111111111111111111111111111")
    incomplete = _completed_record()
    incomplete["status"] = "incomplete"
    assert not validate_completed_creator_record(incomplete, JOB_MINT)
    no_sig = _completed_record()
    no_sig["creation_signature"] = None
    assert not validate_completed_creator_record(no_sig, JOB_MINT)
    assert not validate_completed_creator_record(None, JOB_MINT)
    assert not validate_completed_creator_record("x", JOB_MINT)


# -- holding resolution -----------------------------------------------------

def test_holding_matches_largest_accounts_first():
    rpc = FakeRpc([], tx=_creation_tx())
    largest = {"slot": 1, "accounts": [
        {"address": "Vault11111111111111111111111111111111",
         "amount": 99_000_000_000_000},
        {"address": CREATOR_ATA, "amount": 10_159_706_835_745},
    ]}
    holding, error = resolve_creator_holding(
        rpc, JOB_MINT, _completed_record(), largest_accounts=largest)
    assert error is None
    assert holding["source"] == "largest_accounts"
    assert holding["balance_raw"] == 10_159_706_835_745
    assert holding["token_account"] == CREATOR_ATA
    assert rpc.owner_calls == []


def test_holding_falls_back_to_token_accounts_by_owner():
    rpc = FakeRpc(
        [], tx=_creation_tx(),
        owner_accounts={"slot": 1, "accounts": [
            {"address": CREATOR_ATA, "amount": 6_000_000_000_000},
            {"address": "OtherAta1111111111111111111111111111",
             "amount": 4_159_706_835_745},
        ]})
    largest = {"slot": 1, "accounts": [
        {"address": "Vault11111111111111111111111111111111",
         "amount": 99_000_000_000_000},
    ]}
    holding, error = resolve_creator_holding(
        rpc, JOB_MINT, _completed_record(), largest_accounts=largest)
    assert error is None
    assert holding["source"] == "token_accounts_by_owner"
    assert holding["balance_raw"] == 10_159_706_835_745
    assert rpc.owner_calls == [(CREATOR, JOB_MINT)]


def test_holding_zero_accounts_is_zero_not_missing():
    rpc = FakeRpc([], tx=_creation_tx(),
                  owner_accounts={"slot": 1, "accounts": []})
    holding, error = resolve_creator_holding(
        rpc, JOB_MINT, _completed_record(), largest_accounts=None)
    assert error is None
    assert holding["balance_raw"] == 0
    assert holding["source"] == "token_accounts_by_owner"


def test_holding_without_creator_or_method_is_an_error():
    rpc = FakeRpc([], tx=_creation_tx())
    holding, error = resolve_creator_holding(
        rpc, JOB_MINT, {"status": "incomplete"}, largest_accounts=None)
    assert holding is None
    assert "not identified" in error

    holding, error = resolve_creator_holding(
        NoMethodRpc(), JOB_MINT, _completed_record(),
        largest_accounts=None)
    assert holding is None
    assert "not in the top 20" in error
