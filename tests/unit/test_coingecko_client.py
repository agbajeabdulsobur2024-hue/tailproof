"""Unit tests for the CoinGecko client — SYNTHETIC fixtures + mocked
transport only. These prove the code runs; they are NOT historical
validation and must never be presented as such.

Covered: ISO validation (unix timestamps rejected), cursor pagination
(multi-page + end-of-data), duplicate-trade detection, empty responses,
retry/backoff (429, 5xx, transport failure), non-retryable errors,
checkpoint save/resume, request accounting, and the explicit
TruncatedError on a caller-set page cap.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.checkpoint import (
    FetchCheckpoint,
    load_checkpoint,
    save_checkpoint,
)
from tailproof.providers.coingecko.client import (
    CoinGeckoClient,
    parse_trade,
    validate_iso,
)
from tailproof.providers.coingecko.errors import (
    AuthError,
    BadRequestError,
    MissingDataError,
    RateLimitError,
    ServerError,
    TransportError,
    TruncatedError,
)

WSOL = "So11111111111111111111111111111111111111112"
TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


def _trade(i, *, volume="10.00", tx=None):
    return {
        "id": f"trade-{i}",
        "attributes": {
            "tx_hash": tx or f"sig{i:04d}",
            "block_timestamp": "2026-10-28T19:12:04Z",
            "kind": "buy",
            "volume_in_usd": volume,
            "from_token_address": WSOL,
            "to_token_address": TOKEN,
            "from_token_amount": "0.1",
            "to_token_amount": "100",
            "price_from_in_usd": "100.0",
            "price_to_in_usd": "0.001",
        },
    }


def _page(trades, next_cursor=None):
    return {"data": trades, "meta": {"next_cursor": next_cursor}}


class FakeTransport:
    """Mocked transport: scripted (status, headers, body) per request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def request(self, method, path):
        self.requests.append((method, path))
        if not self.responses:
            raise AssertionError(f"unexpected request {method} {path}")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _client(transport, **kw):
    kw.setdefault("sleep", False)
    accounting = kw.pop("accounting", None) or RequestAccounting()
    return CoinGeckoClient(transport, accounting=accounting, **kw)


# -- ISO validation ----------------------------------------------------

def test_validate_iso_accepts_minute_and_second_precision():
    assert validate_iso("2026-10-27T19:13", name="from") == "2026-10-27T19:13"
    assert validate_iso("2026-10-28T19:13:28Z", name="to") == "2026-10-28T19:13:28Z"


def test_validate_iso_rejects_unix_timestamps():
    # Unix timestamps silently returned 0 trades for PumpSwap pools in
    # the probes — rejecting them is a correctness guard, not a nicety.
    with pytest.raises(ValueError, match="never a unix timestamp"):
        validate_iso("1793214724", name="to")
    with pytest.raises(ValueError, match="never a unix timestamp"):
        validate_iso("1729424160", name="from")


def test_validate_iso_rejects_garbage():
    with pytest.raises(ValueError):
        validate_iso("not-a-date", name="from")
    with pytest.raises(ValueError):
        validate_iso("2026-13-40T99:99", name="from")


# -- pagination ----------------------------------------------------------

def test_pagination_multi_page_sums_volume_and_stops_at_null_cursor():
    t = FakeTransport([
        (200, {}, _page([_trade(1), _trade(2)], next_cursor="c1")),
        (200, {}, _page([_trade(3, volume="5.50")], next_cursor=None)),
    ])
    result = _client(t).trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 3
    assert result.total_volume_usd == Decimal("25.50")
    assert result.pages_fetched == 2
    assert result.complete is True
    assert result.data_quality == "ok"
    assert "cursor=c1" in t.requests[1][1]
    assert "from=2026-10-27T19:13" in t.requests[0][1]
    assert "to=2026-10-28T19:13" in t.requests[0][1]


def test_pagination_duplicate_trades_not_double_counted():
    t = FakeTransport([
        (200, {}, _page([_trade(1), _trade(2)], next_cursor="c1")),
        # Page 2 repeats sig0001 (overlapping page) plus a new trade.
        (200, {}, _page([_trade(1), _trade(3, volume="7")], next_cursor=None)),
    ])
    result = _client(t).trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 3
    assert result.total_volume_usd == Decimal("27.00")
    assert result.duplicates_seen == 1


def test_empty_response_is_empty_not_zero_volume_misread():
    t = FakeTransport([(200, {}, _page([], next_cursor=None))])
    result = _client(t).trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 0
    assert result.total_volume_usd == Decimal("0")
    assert result.data_quality == "empty"


def test_missing_data_field_raises_missing_data_error():
    t = FakeTransport([(200, {}, {"meta": {}})])
    with pytest.raises(MissingDataError):
        _client(t).trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")


def test_trade_missing_volume_is_skipped_and_counted_not_zeroed():
    bad = _trade(1, volume=None)
    bad["attributes"]["volume_in_usd"] = None
    t = FakeTransport([(200, {}, _page([bad, _trade(2, volume="4")]))])
    result = _client(t).trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 2  # the trade exists; its volume is missing
    assert result.total_volume_usd == Decimal("4")
    assert result.skipped_missing_volume == 1
    assert result.data_quality == "partial_skipped"


# -- truncation ------------------------------------------------------------

def test_page_cap_with_cursor_remaining_raises_truncated_error():
    t = FakeTransport([
        (200, {}, _page([_trade(1)], next_cursor="c1")),
    ])
    with pytest.raises(TruncatedError, match="max_pages=1"):
        _client(t).trades_range(
            POOL, "2026-10-27T19:13", "2026-10-28T19:13", max_pages=1
        )
    assert len(t.requests) == 1  # no silent extra fetch


def test_page_cap_without_remaining_cursor_is_not_truncation():
    t = FakeTransport([(200, {}, _page([_trade(1)], next_cursor=None))])
    result = _client(t).trades_range(
        POOL, "2026-10-27T19:13", "2026-10-28T19:13", max_pages=1
    )
    assert result.complete is True


# -- retries / error taxonomy --------------------------------------------

def test_retry_on_429_then_success_counts_both_attempts():
    t = FakeTransport([
        (429, {"Retry-After": "0"}, {"error": "rate limited"}),
        (200, {}, _page([_trade(1)])),
    ])
    client = _client(t)
    result = client.trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 1
    assert client.accounting.total_calls == 2


def test_retry_on_500_then_success():
    t = FakeTransport([
        (500, {}, {"error": "boom"}),
        (200, {}, _page([_trade(1)])),
    ])
    result = _client(t).trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 1


def test_retry_exhaustion_raises_rate_limit_error():
    t = FakeTransport([(429, {}, {"error": "slow down"})] * 10)
    with pytest.raises(RateLimitError):
        _client(t, max_retries=2).trades_range(
            POOL, "2026-10-27T19:13", "2026-10-28T19:13"
        )
    assert len(t.requests) == 3  # initial + 2 retries


def test_transport_failure_retries_then_raises():
    t = FakeTransport([TransportError("down")] * 3)
    with pytest.raises(TransportError):
        _client(t, max_retries=2).ping()


def test_400_and_401_are_not_retried():
    for status, exc in ((400, BadRequestError), (401, AuthError)):
        t = FakeTransport([(status, {}, {"error": "nope"})])
        with pytest.raises(exc):
            _client(t).ping()
        assert len(t.requests) == 1


def test_500_exhaustion_raises_server_error():
    t = FakeTransport([(500, {}, {})] * 5)
    with pytest.raises(ServerError):
        _client(t, max_retries=2).ping()


# -- checkpoint save/resume -------------------------------------------------

def test_checkpoint_save_and_resume_continues_exactly(tmp_path):
    path = tmp_path / "ckpt.json"
    t1 = FakeTransport([
        (200, {}, _page([_trade(1, volume="10"), _trade(2, volume="20")], next_cursor="c1")),
    ])
    client = _client(t1)
    with pytest.raises(TruncatedError):
        client.trades_range(
            POOL, "2026-10-27T19:13", "2026-10-28T19:13",
            max_pages=1, checkpoint_path=path,
        )
    saved = load_checkpoint(path)
    assert saved is not None
    assert saved.pages_fetched == 1
    assert saved.trades_seen == 2
    assert Decimal(saved.volume_usd) == Decimal("30.00")
    assert saved.cursor == "c1"
    assert saved.complete is False

    # Resume: must continue from cursor c1, not re-fetch page 1.
    t2 = FakeTransport([
        (200, {}, _page([_trade(3, volume="5")], next_cursor=None)),
    ])
    result = _client(t2).trades_range(
        POOL, "2026-10-27T19:13", "2026-10-28T19:13", checkpoint_path=path
    )
    assert result.pages_fetched == 2
    assert result.total_volume_usd == Decimal("35.00")
    assert result.trade_count == 1  # only this run's page is in `trades`
    assert "cursor=c1" in t2.requests[0][1]
    assert load_checkpoint(path).complete is True


def test_checkpoint_window_mismatch_rejected(tmp_path):
    path = tmp_path / "ckpt.json"
    save_checkpoint(path, FetchCheckpoint(
        pool=POOL, from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13",
        cursor="c1", pages_fetched=1,
    ))
    t = FakeTransport([])
    with pytest.raises(ValueError, match="does not match"):
        _client(t).trades_range(
            POOL, "2026-10-27T19:13", "2026-10-29T19:13", checkpoint_path=path
        )


# -- accounting --------------------------------------------------------------

def test_accounting_counts_every_attempt_and_reports_allowance():
    t = FakeTransport([
        (429, {}, {}),
        (200, {}, _page([_trade(1)])),
        (200, {}, {"status": "ok"}),
    ])
    client = _client(t)
    client.trades_range(POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    client.ping()
    summary = client.usage_summary()
    assert summary["total_calls"] == 3
    assert summary["monthly_allowance"] == 500_000
    assert summary["remaining_allowance"] == 500_000 - 3
    assert summary["calls_by_status"]["429"] == 1
    assert summary["calls_by_status"]["200"] == 2


def test_accounting_persists_across_instances(tmp_path):
    path = tmp_path / "acct.json"
    t = FakeTransport([(200, {}, {"status": "ok"})])
    _client(t, accounting=RequestAccounting(path)).ping()
    assert RequestAccounting(path).total_calls == 1


# -- boundary trade -------------------------------------------------------------

def test_last_trade_returns_newest_trade_page1():
    t = FakeTransport([(200, {}, _page([_trade(1), _trade(2)], next_cursor="c9"))])
    trade = _client(t).last_trade_at_or_before(
        POOL, "2026-10-27T19:13", "2026-10-28T19:13"
    )
    assert trade is not None and trade.tx_hash == "sig0001"
    assert len(t.requests) == 1  # only page 1 fetched


def test_last_trade_none_when_window_empty():
    t = FakeTransport([(200, {}, _page([]))])
    assert _client(t).last_trade_at_or_before(
        POOL, "2026-10-27T19:13", "2026-10-28T19:13"
    ) is None


def test_parse_trade_keeps_missing_prices_as_none():
    item = _trade(1)
    item["attributes"]["price_from_in_usd"] = None
    parsed = parse_trade(item)
    assert parsed.price_from_in_usd is None
    assert parsed.tx_hash == "sig0001"
