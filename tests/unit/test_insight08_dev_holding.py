"""Tests for insight-08 read (c) — developer holding %.

Live fixture (write-once, never overwritten):
``pool_info_job_2026-12-09.json`` — the real CoinGecko pool
``/info`` response for JOB's measured pool saved 2026-12-09
(HTTP 200; provenance in the implement report). The absent-field
path uses a SYNTHETIC minimal body, labelled as such: it proves
an absent field renders UNKNOWN, never zero.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tailproof.identity.dev_holding import (
    parse_pool_info,
    resolve_dev_holding,
)
from tailproof.providers.coingecko.errors import (
    AuthError,
    CoinGeckoError,
)

FIXTURES = Path(__file__).parent / "fixtures" / "insight08"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
DEV_ADDRESS = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"


def _load_body() -> dict:
    env = json.loads(
        (FIXTURES / "pool_info_job_2026-12-09.json").read_text()
    )
    assert env["status"] == 200
    return env["body"]


def _fake_request(body):
    def call(method, path):
        assert method == "GET"
        assert path == f"/onchain/networks/solana/pools/{JOB_POOL}/info"
        return body

    return call


def test_job_dev_holding_from_live_fixture():
    parsed = parse_pool_info(_load_body(), JOB_MINT)
    assert parsed["developer_address"] == DEV_ADDRESS
    assert parsed["developer_holding_percentage"] == 1.04
    assert parsed["developer_holding_known"] is True
    assert parsed["mint_authority"] == "no"
    assert parsed["freeze_authority"] == "no"
    assert parsed["is_honeypot"] == "unknown"
    assert parsed["holders_count"] == 2806


def test_job_resolve_complete_from_live_fixture():
    record = resolve_dev_holding(
        None, JOB_POOL, mint=JOB_MINT,
        observed_at="2026-12-09T07:24:00Z",
        request=_fake_request(_load_body()),
    )
    assert record["status"] == "complete"
    assert record["http_status"] == 200
    assert record["pool"] == JOB_POOL
    assert record["mint"] == JOB_MINT
    assert record["developer_address"] == DEV_ADDRESS
    assert record["developer_holding_percentage"] == 1.04
    assert record["developer_holding_known"] is True
    assert record["source"] == (
        "CoinGecko GET /onchain/networks/solana/pools/"
        f"{JOB_POOL}/info"
    )


def test_absent_field_is_unknown_never_zero():
    """SYNTHETIC minimal body: the field is missing, so the read
    must report the holding as unknown — never as 0."""
    body = {"data": [{
        "id": f"solana_{JOB_MINT}",
        "type": "token",
        "attributes": {"developer_address": DEV_ADDRESS},
    }]}
    record = resolve_dev_holding(
        None, JOB_POOL, mint=JOB_MINT, request=_fake_request(body),
    )
    assert record["status"] == "complete"
    assert record["developer_holding_known"] is False
    assert record["developer_holding_percentage"] is None
    assert record["developer_address"] == DEV_ADDRESS


def test_blocked_and_failed_paths():
    def blocked(method, path):
        raise AuthError("CoinGecko HTTP 401", status=401)

    record = resolve_dev_holding(
        None, JOB_POOL, mint=JOB_MINT, request=blocked,
    )
    assert record["status"] == "blocked"
    assert record["http_status"] == 401

    def failing(method, path):
        raise CoinGeckoError("CoinGecko HTTP 500", status=500)

    record = resolve_dev_holding(
        None, JOB_POOL, mint=JOB_MINT, request=failing,
    )
    assert record["status"] == "failed"
    # No entry for the mint -> failed with the reason stated.
    record = resolve_dev_holding(
        None, JOB_POOL, mint=JOB_MINT,
        request=_fake_request({"data": [{
            "id": "solana_So11111111111111111111111111111111111111112",
            "type": "token", "attributes": {},
        }]}),
    )
    assert record["status"] == "failed"
    assert "no entry" in record["error"]
    # No request entry point -> not attempted.
    record = resolve_dev_holding(object(), JOB_POOL, mint=JOB_MINT)
    assert record["status"] == "not_attempted"
    with pytest.raises(ValueError):
        resolve_dev_holding(None, "", mint=JOB_MINT)
    with pytest.raises(ValueError):
        resolve_dev_holding(None, JOB_POOL, mint="")
