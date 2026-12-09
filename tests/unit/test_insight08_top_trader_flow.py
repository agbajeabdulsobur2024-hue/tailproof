"""Tests for insight-08 read (b) — top-trader flow.

Live fixture (write-once, never overwritten):
``top_traders_job_2026-12-09.json`` — the real CoinGecko
``top_traders`` response for JOB saved 2026-12-09 (HTTP 200 on
the held key; provenance in the implement report). The blocked /
failed paths use a fake raising the same error classes the
CoinGecko client raises; they prove the record degrades to
``blocked`` / ``failed`` instead of fabricating trader data.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tailproof.identity.top_trader_flow import (
    resolve_top_trader_flow,
    summarize_top_traders,
)
from tailproof.providers.coingecko.errors import (
    AuthError,
    CoinGeckoError,
)

FIXTURES = Path(__file__).parent / "fixtures" / "insight08"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


def _load_body() -> dict:
    env = json.loads(
        (FIXTURES / "top_traders_job_2026-12-09.json").read_text()
    )
    assert env["status"] == 200
    return env["body"]


def _fake_request(body):
    def call(method, path):
        assert method == "GET"
        assert path == (
            "/onchain/networks/solana/tokens/"
            f"{JOB_MINT}/top_traders"
        )
        return body

    return call


def test_job_top_traders_summarise_from_live_fixture():
    body = _load_body()
    traders = body["data"]["attributes"]["traders"]
    assert len(traders) == 10
    summary = summarize_top_traders(traders)
    assert summary["trader_count"] == 10
    assert summary["both_direction_count"] == 8
    assert summary["outflow_only_count"] == 2
    assert summary["traders_skipped_malformed"] == 0
    outflow = summary["outflow_only"]
    assert [t["address"] for t in outflow] == [
        "6n8TKSZ2Bp2443qZULB7u2FoZBbrrie5nyR5t1HkB98e",
        "GPWitdZ5AUmQdqs89C424GmewkWvC4zWDwKLu7mt22xf",
    ]
    assert outflow[0]["sell_count"] == 12
    assert outflow[0]["sell_usd"].startswith("13858.42745")
    assert outflow[0]["token_balance"] is None
    assert outflow[1]["sell_count"] == 45
    assert outflow[1]["sell_usd"].startswith("10191.66856")
    assert outflow[1]["token_balance"] is None
    # The largest returned trader is two-sided, not outflow-only.
    biggest = summary["traders"][0]
    assert biggest["address"] == (
        "AgmLJBMDCqWynYnQiPCuj9ewsNNsBJXyzoUhD9LJzN51"
    )
    assert biggest["buy_count"] == 2344
    assert biggest["sell_count"] == 2625
    assert biggest["token_balance"] == "8304466.418559"


def test_job_resolve_complete_from_live_fixture():
    record = resolve_top_trader_flow(
        None, JOB_MINT, observed_at="2026-12-09T07:24:00Z",
        request=_fake_request(_load_body()),
    )
    assert record["status"] == "complete"
    assert record["http_status"] == 200
    assert record["trader_count"] == 10
    assert record["outflow_only_count"] == 2
    assert record["both_direction_count"] == 8
    assert record["observed_at_utc"] == "2026-12-09T07:24:00Z"
    assert record["source"] == (
        "CoinGecko GET /onchain/networks/solana/tokens/"
        f"{JOB_MINT}/top_traders"
    )
    # The source states no time window for these totals.
    assert record["time_window"] is None


def test_blocked_when_endpoint_is_not_on_the_plan():
    def call(method, path):
        raise AuthError("CoinGecko HTTP 401", status=401)

    record = resolve_top_trader_flow(
        None, JOB_MINT, request=call,
    )
    assert record["status"] == "blocked"
    assert record["http_status"] == 401
    assert "401" in record["error"]
    assert record["trader_count"] is None
    assert record["outflow_only"] == []


def test_failed_paths_degrade_without_fabrication():
    def failing(method, path):
        raise CoinGeckoError("CoinGecko HTTP 500", status=500)

    record = resolve_top_trader_flow(None, JOB_MINT, request=failing)
    assert record["status"] == "failed"
    assert record["http_status"] == 500
    record = resolve_top_trader_flow(
        None, JOB_MINT, request=_fake_request({"unexpected": True}),
    )
    assert record["status"] == "failed"
    assert "no trader list" in record["error"]
    record = resolve_top_trader_flow(
        None, JOB_MINT, request=_fake_request("not-a-dict"),
    )
    assert record["status"] == "failed"
    # No request entry point at all -> not attempted.
    record = resolve_top_trader_flow(object(), JOB_MINT)
    assert record["status"] == "not_attempted"
    # Malformed trader rows are skipped and counted, never invented.
    summary = summarize_top_traders([
        {"address": "A", "total_buy_count": 0, "total_sell_count": 3},
        {"address": "B", "total_buy_count": "not-a-count",
         "total_sell_count": 1},
        {"total_buy_count": 0, "total_sell_count": 1},
        "not-a-dict",
    ])
    assert summary["trader_count"] == 1
    assert summary["outflow_only_count"] == 1
    assert summary["traders_skipped_malformed"] == 3
    with pytest.raises(ValueError):
        resolve_top_trader_flow(None, "")
