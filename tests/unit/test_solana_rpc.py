"""Unit tests for the Solana RPC client — SYNTHETIC / mocked HTTP only.

Covered: getTransaction success shape, null result (missing data),
version-unsupported error (-32015), RPC error passthrough, and
transport-failure retry. No live calls.
"""

from __future__ import annotations

import json
import urllib.error
from unittest.mock import patch

import pytest

from tailproof.providers.solana_rpc.client import (
    RpcTransportError,
    SolanaRpcClient,
    SolanaRpcError,
    TransactionNotFoundError,
    VersionUnsupportedError,
)


class _Resp:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode()

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _client(**kw):
    kw.setdefault("sleep", False)
    return SolanaRpcClient(**kw)


def test_get_transaction_success_passes_version_1():
    seen = {}

    def fake_open(req, timeout=None):
        seen["body"] = json.loads(req.data)
        return _Resp({"jsonrpc": "2.0", "id": 1,
                      "result": {"slot": 123, "blockTime": 456, "meta": {}}})

    with patch("urllib.request.urlopen", fake_open):
        result = _client().get_transaction("sig123")
    assert result["slot"] == 123
    assert seen["body"]["params"][1]["maxSupportedTransactionVersion"] == 1
    assert seen["body"]["params"][1]["encoding"] == "jsonParsed"


def test_get_transaction_null_result_is_missing_not_zero():
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp({"result": None})):
        with pytest.raises(TransactionNotFoundError):
            _client().get_transaction("sig123")


def test_version_unsupported_error_is_explicit():
    payload = {"error": {"code": -32015,
                         "message": "Transaction version (1) is not supported"}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        with pytest.raises(VersionUnsupportedError, match="maxSupportedTransactionVersion"):
            _client().get_transaction("sig123")


def test_other_rpc_error_passthrough():
    payload = {"error": {"code": -32602, "message": "Invalid params"}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        with pytest.raises(SolanaRpcError, match="-32602"):
            _client().get_transaction("sig123")


def test_transport_failure_retries_then_raises():
    calls = {"n": 0}

    def flaky(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.URLError("down")

    with patch("urllib.request.urlopen", flaky):
        with pytest.raises(RpcTransportError):
            _client(max_retries=2).get_transaction("sig123")
    assert calls["n"] == 3  # initial + 2 retries


# -- Route 1: getTokenLargestAccounts -----------------------------------------

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


def _largest_payload():
    return {
        "jsonrpc": "2.0", "id": 1,
        "result": {
            "context": {"slot": 462590060},
            "value": [
                {"address": "VaultAddr11111111111111111111111111111111",
                 "amount": "26409276000000", "decimals": 6,
                 "uiAmount": 26409276.0, "uiAmountString": "26409276"},
                {"address": "HolderAddr2222222222222222222222222222222",
                 "amount": "1000000000000", "decimals": 6,
                 "uiAmount": 1000000.0, "uiAmountString": "1000000"},
            ],
        },
    }


def test_get_token_largest_accounts_parses_amounts_and_slot():
    seen = {}

    def fake_open(req, timeout=None):
        seen["body"] = json.loads(req.data)
        return _Resp(_largest_payload())

    with patch("urllib.request.urlopen", fake_open):
        result = _client().get_token_largest_accounts(JOB_MINT)
    assert seen["body"]["method"] == "getTokenLargestAccounts"
    assert seen["body"]["params"][0] == JOB_MINT
    assert result["slot"] == 462590060
    assert len(result["accounts"]) == 2
    assert result["accounts"][0]["address"].startswith("VaultAddr")
    assert result["accounts"][0]["amount"] == 26_409_276_000_000
    assert isinstance(result["accounts"][0]["amount"], int)
    assert result["accounts"][1]["amount"] == 1_000_000_000_000


def test_get_token_largest_accounts_null_result_is_missing_not_zero():
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp({"result": None})):
        assert _client().get_token_largest_accounts(JOB_MINT) is None


def test_get_token_largest_accounts_null_value_is_missing_not_zero():
    payload = {"result": {"context": {"slot": 1}, "value": None}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        assert _client().get_token_largest_accounts(JOB_MINT) is None


def test_get_token_largest_accounts_skips_malformed_entries():
    payload = {
        "result": {
            "context": {"slot": 7},
            "value": [
                {"address": "GoodAddr1111111111111111111111111111111",
                 "amount": "5000"},
                {"address": "", "amount": "9999"},
                {"amount": "9999"},
                {"address": "BadAmount1111111111111111111111111111",
                 "amount": "not-a-number"},
                "not-a-dict",
            ],
        },
    }
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        result = _client().get_token_largest_accounts(JOB_MINT)
    assert [a["address"] for a in result["accounts"]] == [
        "GoodAddr1111111111111111111111111111111"
    ]
    assert result["accounts"][0]["amount"] == 5000


def test_get_token_largest_accounts_non_list_value_raises():
    payload = {"result": {"context": {"slot": 1}, "value": {"a": 1}}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        with pytest.raises(SolanaRpcError, match="non-list"):
            _client().get_token_largest_accounts(JOB_MINT)


def test_get_token_largest_accounts_rpc_error_passthrough():
    payload = {"error": {"code": -32602, "message": "Invalid params"}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(payload)):
        with pytest.raises(SolanaRpcError, match="-32602"):
            _client().get_token_largest_accounts(JOB_MINT)


def test_get_token_largest_accounts_transport_failure_retries():
    calls = {"n": 0}

    def flaky(req, timeout=None):
        calls["n"] += 1
        raise urllib.error.URLError("down")

    with patch("urllib.request.urlopen", flaky):
        with pytest.raises(RpcTransportError):
            _client(max_retries=2).get_token_largest_accounts(JOB_MINT)
    assert calls["n"] == 3  # initial + 2 retries
