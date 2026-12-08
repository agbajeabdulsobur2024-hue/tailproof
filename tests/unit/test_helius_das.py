"""Unit tests for the Helius DAS client — SYNTHETIC / mocked HTTP only.

Covered: the named-params shape (params is a single object, never
an array — the exact trap the probe documented), getTokenAccounts
success shape, RPC-error passthrough, transport-failure retry,
unparseable-JSON failure, null/non-object results, limit/page
validation, and the no-credential rule (the URL, which carries the
api-key query param, never appears in a log record or an exception
message). No live calls.
"""

from __future__ import annotations

import gzip
import json
import logging
import urllib.error
from unittest.mock import patch

import pytest

from tailproof.providers.helius.das import (
    HeliusDasClient,
    HeliusDasError,
    HeliusDasTransportError,
)

FAKE_URL = "https://mainnet.helius-rpc.com/?api-key=FAKEKEY123"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


class _Resp:
    def __init__(self, payload, *, headers=None):
        self._payload = payload
        self.headers = headers or {}

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _result(*, accounts=None, total=1000, slot=478914654):
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "last_indexed_slot": slot,
            "total": total,
            "limit": 1000,
            "page": 1,
            "token_accounts": accounts if accounts is not None else [],
        },
    }


def _client(**kw):
    kw.setdefault("sleep", False)
    return HeliusDasClient(FAKE_URL, **kw)


def _patch_open(fake_open):
    """Patch the opener the DAS client builds (not urlopen)."""
    return patch(
        "urllib.request.OpenerDirector.open", fake_open
    )


def test_get_token_accounts_sends_named_params_object():
    seen = {}

    def fake_open(self, req, timeout=None):
        seen["body"] = json.loads(req.data)
        seen["url"] = req.full_url
        return _Resp(json.dumps(_result()).encode())

    with _patch_open(fake_open):
        result = _client().get_token_accounts(JOB_MINT, page=2, limit=1000)
    assert result["last_indexed_slot"] == 478914654
    body = seen["body"]
    assert body["method"] == "getTokenAccounts"
    # THE trap: DAS params must be a single object, never an array.
    assert isinstance(body["params"], dict)
    assert body["params"] == {
        "mint": JOB_MINT,
        "page": 2,
        "limit": 1000,
        "options": {"showZeroBalance": True},
    }
    assert seen["url"] == FAKE_URL


def test_call_rejects_array_params_without_any_http_call():
    def fake_open(self, req, timeout=None):  # pragma: no cover
        raise AssertionError("no HTTP call must be made")

    with _patch_open(fake_open):
        with pytest.raises(ValueError, match="named parameters"):
            _client().call("getTokenAccounts", [JOB_MINT])


def test_get_token_accounts_returns_accounts():
    accounts = [
        {"address": "acct1", "mint": JOB_MINT, "owner": "owner1",
         "amount": 100, "delegated_amount": 0, "frozen": False},
        {"address": "acct2", "mint": JOB_MINT, "owner": "owner2",
         "amount": 0, "delegated_amount": 0, "frozen": False},
    ]

    def fake_open(self, req, timeout=None):
        return _Resp(json.dumps(_result(accounts=accounts)).encode())

    with _patch_open(fake_open):
        client = _client()
        result = client.get_token_accounts(JOB_MINT)
    assert result["token_accounts"] == accounts
    assert client.calls_made == 1


def test_gzip_response_is_decompressed():
    payload = json.dumps(_result()).encode()
    gzipped = gzip.compress(payload)

    def fake_open(self, req, timeout=None):
        return _Resp(
            gzipped, headers={"Content-Encoding": "gzip"}
        )

    with _patch_open(fake_open):
        result = _client().get_token_accounts(JOB_MINT)
    assert result["limit"] == 1000


def test_rpc_error_is_not_retried_and_names_the_method():
    def fake_open(self, req, timeout=None):
        return _Resp(json.dumps({
            "jsonrpc": "2.0", "id": 1,
            "error": {"code": -32602, "message": "Invalid param"},
        }).encode())

    with _patch_open(fake_open):
        client = _client()
        with pytest.raises(HeliusDasError, match="getTokenAccounts"):
            client.get_token_accounts(JOB_MINT)
    assert client.calls_made == 1


def test_transport_failure_retries_then_succeeds():
    attempts = {"n": 0}

    def fake_open(self, req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise urllib.error.URLError("connection reset")
        return _Resp(json.dumps(_result()).encode())

    with _patch_open(fake_open):
        client = _client()
        result = client.get_token_accounts(JOB_MINT)
    assert result["limit"] == 1000
    assert attempts["n"] == 3
    assert client.calls_made == 3


def test_transport_failure_exhausts_bounded_retries():
    def fake_open(self, req, timeout=None):
        raise urllib.error.URLError("connection reset")

    with _patch_open(fake_open):
        client = _client(max_retries=2)
        with pytest.raises(HeliusDasTransportError):
            client.get_token_accounts(JOB_MINT)
    assert client.calls_made == 3


def test_unparseable_json_is_a_transport_error():
    def fake_open(self, req, timeout=None):
        return _Resp(b"not json{")

    with _patch_open(fake_open):
        with pytest.raises(HeliusDasTransportError,
                           match="unparseable JSON"):
            _client().get_token_accounts(JOB_MINT)


def test_null_result_raises():
    def fake_open(self, req, timeout=None):
        return _Resp(json.dumps(
            {"jsonrpc": "2.0", "id": 1, "result": None}
        ).encode())

    with _patch_open(fake_open):
        with pytest.raises(HeliusDasError, match="null result"):
            _client().get_token_accounts(JOB_MINT)


def test_non_object_result_raises():
    def fake_open(self, req, timeout=None):
        return _Resp(json.dumps(
            {"jsonrpc": "2.0", "id": 1, "result": ["not", "an", "object"]}
        ).encode())

    with _patch_open(fake_open):
        with pytest.raises(HeliusDasError, match="non-object"):
            _client().get_token_accounts(JOB_MINT)


def test_non_list_token_accounts_raises():
    def fake_open(self, req, timeout=None):
        return _Resp(json.dumps({
            "jsonrpc": "2.0", "id": 1,
            "result": {"token_accounts": "not-a-list"},
        }).encode())

    with _patch_open(fake_open):
        with pytest.raises(HeliusDasError, match="non-list"):
            _client().get_token_accounts(JOB_MINT)


def test_page_and_limit_validation():
    client = _client()
    with pytest.raises(ValueError, match="page numbers start at 1"):
        client.get_token_accounts(JOB_MINT, page=0)
    with pytest.raises(ValueError, match="between 1 and 1000"):
        client.get_token_accounts(JOB_MINT, limit=0)
    with pytest.raises(ValueError, match="between 1 and 1000"):
        client.get_token_accounts(JOB_MINT, limit=1001)
    with pytest.raises(ValueError, match="mint address is empty"):
        client.get_token_accounts("  ")


def test_client_requires_a_url():
    with pytest.raises(ValueError, match="RPC URL is required"):
        HeliusDasClient("  ")


def test_url_and_key_never_appear_in_logs_or_errors(caplog):
    """The URL carries the api-key query param: it must never
    reach a log record or an exception message, on success or
    on failure."""
    def fake_open_ok(self, req, timeout=None):
        return _Resp(json.dumps(_result()).encode())

    with caplog.at_level(logging.DEBUG):
        with _patch_open(fake_open_ok):
            _client().get_token_accounts(JOB_MINT)
    assert "FAKEKEY123" not in caplog.text
    assert "mainnet.helius-rpc.com" not in caplog.text

    def fake_open_fail(self, req, timeout=None):
        raise urllib.error.URLError("connection reset")

    with caplog.at_level(logging.DEBUG):
        with _patch_open(fake_open_fail):
            with pytest.raises(HeliusDasTransportError) as excinfo:
                _client(max_retries=0).get_token_accounts(JOB_MINT)
    assert "FAKEKEY123" not in str(excinfo.value)
    assert "mainnet.helius-rpc.com" not in str(excinfo.value)
    assert "FAKEKEY123" not in caplog.text
    assert "mainnet.helius-rpc.com" not in caplog.text
