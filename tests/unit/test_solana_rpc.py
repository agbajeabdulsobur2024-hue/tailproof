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
