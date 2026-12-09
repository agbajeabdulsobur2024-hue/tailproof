"""Tests for insight-08 read (a) — Token-2022 extensions audit.

Live fixtures (write-once, never overwritten): ``mint_account_job_``,
``mint_account_wsol_`` and ``mint_account_dac_`` in
``tests/unit/fixtures/insight08/`` — real ``getAccountInfo``
responses saved 2026-12-09 (provenance in the implement report).
JOB is a Token-2022 mint with the four audited extensions absent;
WSOL is an SPL Token mint (extensions not applicable); DAC is an
unrelated Token-2022 mint carrying a transfer fee (50 bps) and a
default account state (initialized) — used solely to exercise the
present path, with no claim about the token itself. The
permanent-delegate / transfer-hook present paths have no live
fixture (no such mint was obtained — see the implement report),
so they are covered by a SYNTHETIC in-test TLV, labelled as such;
that test proves the parser runs, it is not a result.
"""

from __future__ import annotations

import base64
import json
import struct
from pathlib import Path

import pytest

from tailproof.identity.token_extensions import (
    TOKEN_2022_PROGRAM_ID,
    parse_mint_extensions,
    resolve_token_extensions,
)
from tailproof.providers.solana_rpc.client import base58_encode

FIXTURES = Path(__file__).parent / "fixtures" / "insight08"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
WSOL_MINT = "So11111111111111111111111111111111111111112"
DAC_MINT = "4m9XHiFaZcoUiMxaJH9DbxSXJXuQuXASw3q35hZPjghb"
JOB_METADATA_URI = (
    "https://sumo-ipfs.quicknode-ipfs.com/ipfs/"
    "QmYipKxs7TzPP4NUS5oviSXEwVqDbQ1H3hSXD7BNTGPgda"
)


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _raw_mint_bytes(name: str) -> tuple[bytes, str]:
    env = _load(name)
    value = env["result"]["value"]
    return base64.b64decode(value["data"][0]), value["owner"]


class _FakeRpc:
    def __init__(self, body: dict):
        self.body = body

    def get_account_info(self, address):
        return self.body["result"]["value"]


class _FailingRpc:
    def get_account_info(self, address):
        raise RuntimeError("connection reset")


def test_job_mint_parses_as_token2022_with_four_absent():
    raw, owner = _raw_mint_bytes("mint_account_job_2026-12-09.json")
    parsed = parse_mint_extensions(raw, owner=owner)
    assert parsed["program"] == "token-2022"
    assert parsed["error"] is None
    assert parsed["truncated"] is False
    assert parsed["account_type"] == 1
    assert parsed["padding_nonzero"] is False
    assert parsed["account_length_bytes"] == 418
    base = parsed["base"]
    assert base["supply"] == 974087362501499
    assert base["decimals"] == 6
    assert base["mint_authority"] is None
    assert base["freeze_authority"] is None
    names = [entry["name"] for entry in parsed["extensions"]]
    assert names == ["metadata_pointer", "token_metadata"]
    pointer = parsed["extensions"][0]
    assert pointer["type"] == 18 and pointer["length"] == 64
    assert pointer["details"]["authority"] is None
    assert pointer["details"]["metadata_address"] == JOB_MINT
    metadata = parsed["extensions"][1]
    assert metadata["type"] == 19 and metadata["length"] == 180
    assert metadata["details"]["name"] == "DogWifJob"
    assert metadata["details"]["symbol"] == "JOB"
    assert metadata["details"]["uri"] == JOB_METADATA_URI
    assert metadata["details"]["mint"] == JOB_MINT
    assert metadata["details"]["update_authority"] is None


def test_job_resolve_reports_all_four_absent():
    record = resolve_token_extensions(
        _FakeRpc(_load("mint_account_job_2026-12-09.json")),
        JOB_MINT, observed_at="2026-12-09T07:24:00Z",
    )
    assert record["status"] == "complete"
    assert record["program"] == "token-2022"
    assert record["program_id"] == TOKEN_2022_PROGRAM_ID
    assert record["observed_at_utc"] == "2026-12-09T07:24:00Z"
    assert record["source"] == f"Solana RPC getAccountInfo for {JOB_MINT}"
    for name in (
        "permanent_delegate", "transfer_hook", "transfer_fee_config",
        "default_account_state",
    ):
        entry = record["audited"][name]
        assert entry["present"] is False
        assert entry["state"] == "absent"
        assert entry["details"] is None


def test_wsol_mint_is_spl_token_extensions_not_applicable():
    raw, owner = _raw_mint_bytes("mint_account_wsol_2026-12-09.json")
    assert len(raw) == 82
    record = resolve_token_extensions(
        _FakeRpc(_load("mint_account_wsol_2026-12-09.json")),
        WSOL_MINT, observed_at="2026-12-09T07:24:00Z",
    )
    assert record["status"] == "complete"
    assert record["program"] == "spl-token"
    assert record["decimals"] == 9
    assert record["mint_authority"] is None
    assert record["freeze_authority"] is None
    assert record["extensions"] == []
    for name in (
        "permanent_delegate", "transfer_hook", "transfer_fee_config",
        "default_account_state",
    ):
        entry = record["audited"][name]
        assert entry["present"] is False
        assert entry["state"] == "absent"
        assert "SPL Token program" in entry["reason"]


def test_dac_mint_present_fee_and_default_state():
    record = resolve_token_extensions(
        _FakeRpc(_load("mint_account_dac_2026-12-09.json")),
        DAC_MINT, observed_at="2026-12-09T07:24:00Z",
    )
    assert record["status"] == "complete"
    assert record["program"] == "token-2022"
    assert record["supply"] == 3000000000000000000
    assert record["decimals"] == 9
    fee = record["audited"]["transfer_fee_config"]
    assert fee["present"] is True
    assert fee["state"] == "present"
    details = fee["details"]
    assert details["transfer_fee_config_authority"] == (
        "28MLzTu2CN5A7HwJzXu84bDg54mtr4wa3hRSep3KLnpL"
    )
    assert details["withdraw_withheld_authority"] == (
        "5qUgUsQFMjGWmsZhLegZYdv9iiFoLyXvenc2jhexY4bt"
    )
    assert details["withheld_amount_raw"] == 0
    assert details["newer_transfer_fee"]["transfer_fee_basis_points"] == 50
    assert details["newer_transfer_fee"]["epoch"] == 971
    assert details["older_transfer_fee"]["transfer_fee_basis_points"] == 50
    state = record["audited"]["default_account_state"]
    assert state["present"] is True
    assert state["details"]["state"] == "initialized"
    assert record["audited"]["permanent_delegate"]["present"] is False
    assert record["audited"]["transfer_hook"]["present"] is False


def test_present_delegate_and_hook_parse_from_synthetic_tlv():
    """SYNTHETIC — no live mint carrying these two extensions was
    obtained (see the implement report). The TLV is built in-test
    on JOB's real 82 base bytes; it proves the parser reads the
    delegate and hook values at the verified offsets, it is not a
    result about any token."""
    job_raw, _ = _raw_mint_bytes("mint_account_job_2026-12-09.json")
    delegate_bytes = bytes([7]) * 32
    hook_authority = bytes([8]) * 32
    hook_program = bytes([9]) * 32
    tlv = b""
    tlv += struct.pack("<HH", 13, 32) + delegate_bytes
    tlv += struct.pack("<HH", 9, 64) + hook_authority + hook_program
    data = job_raw[:82] + bytes(83) + bytes([1]) + tlv
    parsed = parse_mint_extensions(data, owner=TOKEN_2022_PROGRAM_ID)
    assert parsed["error"] is None
    assert [e["name"] for e in parsed["extensions"]] == [
        "permanent_delegate", "transfer_hook",
    ]
    assert parsed["extensions"][0]["details"]["delegate"] == (
        base58_encode(delegate_bytes)
    )
    assert parsed["extensions"][1]["details"]["authority"] == (
        base58_encode(hook_authority)
    )
    assert parsed["extensions"][1]["details"]["program_id"] == (
        base58_encode(hook_program)
    )


def test_unmeasurable_paths():
    # RPC failure -> failed, audited unmeasurable with the reason.
    record = resolve_token_extensions(_FailingRpc(), JOB_MINT)
    assert record["status"] == "failed"
    assert "connection reset" in record["error"]
    for entry in record["audited"].values():
        assert entry["present"] is False
        assert entry["state"] == "unmeasurable"
    # No account -> failed.
    record = resolve_token_extensions(
        _FakeRpc({"result": {"value": None}}), JOB_MINT
    )
    assert record["status"] == "failed"
    assert "no account" in record["error"]
    # No get_account_info method -> not attempted.
    record = resolve_token_extensions(object(), JOB_MINT)
    assert record["status"] == "not_attempted"
    # Truncated TLV (JOB bytes cut mid-entry) -> incomplete.
    job_raw, owner = _raw_mint_bytes("mint_account_job_2026-12-09.json")
    parsed = parse_mint_extensions(job_raw[:-10], owner=owner)
    assert parsed["truncated"] is True
    assert parsed["error"] is not None
    assert parsed["extensions"][0]["name"] == "metadata_pointer"
    # Data too short to be a mint -> error, no base.
    parsed = parse_mint_extensions(b"\x00" * 10, owner=TOKEN_2022_PROGRAM_ID)
    assert parsed["base"] is None
    assert parsed["error"] is not None
    # Bad mint argument -> usage error.
    with pytest.raises(ValueError):
        resolve_token_extensions(_FakeRpc({}), "")
