"""Tests for insight-08 read (d) — pool-trade flow (wash-trade tape).

Live fixture (write-once, never overwritten):
``pool_trades_job_2026-12-09.json`` — the real keyless
GeckoTerminal recent-trades response for JOB's measured pool
saved 2026-12-09 (300 trades; provenance in the implement
report). The test pins the observed flow statistics AND the
honest conclusion: the pattern is common in this window, so
wash trading is not established and the detection stays
deferred.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tailproof.identity.wash_tape import (
    DETECTION_DEFERRED_REASON,
    count_alternations,
    resolve_wash_tape,
    summarize_pool_trades,
)

FIXTURES = Path(__file__).parent / "fixtures" / "insight08"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


def _load_body() -> dict:
    return json.loads(
        (FIXTURES / "pool_trades_job_2026-12-09.json").read_text()
    )


def test_job_flow_statistics_from_live_fixture():
    summary = summarize_pool_trades(_load_body()["data"])
    assert summary["trade_count"] == 300
    assert summary["kinds"] == {"buy": 174, "sell": 126}
    assert summary["window_start_utc"] == "2026-12-09T06:57:18Z"
    assert summary["window_end_utc"] == "2026-12-09T07:21:29Z"
    assert summary["wallet_count"] == 77
    assert summary["both_direction_wallets"] == 54
    assert summary["alternation_counts"] == {
        "at_least_1": 54, "at_least_2": 31, "at_least_3": 18,
    }
    assert summary["trades_skipped_malformed"] == 0
    top = summary["top_wallets"][0]
    assert top["alternations"] == 6
    assert top["trade_count"] == 11
    assert top["buy_count"] == 3
    assert top["sell_count"] == 8


def test_alternation_counting():
    assert count_alternations([]) == 0
    assert count_alternations(["buy"]) == 0
    assert count_alternations(["buy", "buy", "sell"]) == 1
    assert count_alternations(["buy", "sell", "buy", "sell"]) == 3
    assert count_alternations(["sell", "sell", "sell"]) == 0


def test_job_resolve_complete_with_detection_deferred():
    record = resolve_wash_tape(
        JOB_POOL, fetch_trades=lambda pool: _load_body(),
        observed_at="2026-12-09T07:24:00Z",
    )
    assert record["status"] == "complete"
    assert record["pool"] == JOB_POOL
    assert record["trade_count"] == 300
    assert record["wallet_count"] == 77
    assert record["both_direction_wallets"] == 54
    # The honest conclusion: observed flow, no wash-trade finding.
    assert record["wash_trading"] == "not_established"
    assert record["detection"] == "deferred"
    assert record["detection_deferred_reason"] == (
        DETECTION_DEFERRED_REASON
    )
    assert "counterparty" in record["detection_deferred_reason"]
    assert record["source"].startswith(
        "GeckoTerminal GET /api/v2/networks/solana/pools/"
    )


def test_failed_and_empty_paths():
    def failing(pool):
        raise RuntimeError("connection reset")

    record = resolve_wash_tape(JOB_POOL, fetch_trades=failing)
    assert record["status"] == "failed"
    assert "connection reset" in record["error"]
    assert record["wash_trading"] == "not_established"
    assert record["detection"] == "deferred"
    record = resolve_wash_tape(
        JOB_POOL, fetch_trades=lambda pool: {"data": "not-a-list"},
    )
    assert record["status"] == "failed"
    assert "no trade list" in record["error"]
    # An empty page completes with zero trades and the reason stated.
    record = resolve_wash_tape(
        JOB_POOL, fetch_trades=lambda pool: {"data": []},
    )
    assert record["status"] == "complete"
    assert record["trade_count"] == 0
    assert "no trades returned" in record["error"]
    # Malformed rows are skipped and counted, never invented.
    summary = summarize_pool_trades([
        {"attributes": {"kind": "buy", "tx_from_address": "A",
                        "block_timestamp": "2026-12-09T07:00:00Z",
                        "volume_in_usd": "1.5"}},
        {"attributes": {"kind": "hold", "tx_from_address": "A",
                        "block_timestamp": "2026-12-09T07:01:00Z"}},
        {"attributes": {"kind": "sell",
                        "block_timestamp": "2026-12-09T07:02:00Z"}},
        "not-a-dict",
    ])
    assert summary["trade_count"] == 1
    assert summary["trades_skipped_malformed"] == 3
    with pytest.raises(ValueError):
        resolve_wash_tape("")
