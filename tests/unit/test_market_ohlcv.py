"""Unit tests for the Raydium-only hourly OHLCV method (Phase C, C1
remainder) — SYNTHETIC fixtures + mocked transport only. These prove
the code runs; they are NOT historical validation and must never be
presented as such.

Covered (plan §5 step 4):

1. Raydium 24-candle window parses (ascending order, first open /
   last close / high / low, volume sum).
2. Pagination dedupes the 1-candle overlap.
3. Transient empty 200 retried, then resolved.
4. Persistent empty after retests -> NOT_AVAILABLE_EMPTY (never zero).
5. Malformed rows rejected; bad_ohlc rows counted and excluded.
6. Window filter; missing hours counted, never forward-filled.
7. PumpSwap gating in the market layer: zero client calls.
8. Raydium CPMM/CLMM-shaped empty -> unavailable, not "no trading".
9. OHLCV failure does not fail the check.
10. Volume invariant: window volume_usd is the trade-row sum with
    and without OHLCV present.
11. ``check_mint`` wiring (in test_product_service_layer.py):
    Raydium attempted, PumpSwap not, ``to_dict()`` round-trips.

All candle values below are invented test data, clearly labelled as
such — never measurements. The 24-candle shape (24 contiguous
hourly candles for a 24h window) is the recorded probe finding
(baseline §1.7: ACT returned 24 contiguous hourly candles); the
values themselves are synthetic.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from tailproof.market import (
    MARKET_DATA_UNAVAILABLE,
    OHLCV_NOT_AVAILABLE,
    OHLCV_NOT_AVAILABLE_DEX,
    OHLCV_NOT_AVAILABLE_EMPTY,
    summarize_pool_market,
)
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.client import (
    CoinGeckoClient,
    OhlcvCandle,
    OhlcvResult,
    Trade,
)
from tailproof.providers.coingecko.errors import CoinGeckoError

WSOL = "So11111111111111111111111111111111111111112"
RAYDIUM_POOL = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
PUMPSWAP_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
FROM_ISO = "2026-10-27T19:13"
TO_ISO = "2026-10-28T19:13:00Z"


# -- fixtures ---------------------------------------------------------------

def _unix(iso: str) -> int:
    """Unix seconds for an ISO timestamp, read as UTC.

    A value with no offset is UTC, matching the client's
    ``_parse_iso_ts`` contract ("a value with no offset is read as
    UTC"). ``datetime.timestamp()`` on a naive datetime reads LOCAL
    time instead, so under any non-UTC TZ every fixture bucket
    shifted by the local UTC offset and one bucket fell outside the
    window — reproduced as exactly one candle short in 4 tests
    under TZ=Africa/Lagos (and 5 under TZ=America/New_York).
    No expectation below changes; only the fixture construction
    now means what it always meant.
    """
    parsed = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp())


def _buckets() -> list[int]:
    """The 24 hourly bucket starts in [FROM_ISO, TO_ISO), ascending.

    The window starts at 19:13, so the first bucket is 20:00 and the
    last is 19:00 the next day — 24 buckets. Bucket -1 (19:00 on the
    27th) is outside the window; the API returns it on the final
    page, which is what terminates pagination.
    """
    from_unix = _unix(FROM_ISO)
    first = from_unix - (from_unix % 3600) + 3600
    return [first + i * 3600 for i in range(24)]


def _row(ts: int, i: int) -> list:
    """Synthetic candle row [ts, open, high, low, close, volume].

    ``i`` is the bucket index (0 = earliest). Volume 10*(i+1), so a
    full 24-candle window sums to 10 * (1+...+24) = 3000.00.
    Test data only — never a measurement.
    """
    return [ts, 100 + i, 105 + i, 95 + i, 102 + i, 10 * (i + 1)]


def _page(rows) -> dict:
    return {"data": {"attributes": {"ohlcv_list": rows}}}


def _empty_page() -> dict:
    return {"data": {"attributes": {"ohlcv_list": []}}}


def _desc_rows(buckets, indices) -> list:
    """Rows for the given bucket indices, newest-first (API order)."""
    return [_row(buckets[i], i) for i in sorted(indices, reverse=True)]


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


def _full_window_rows() -> list:
    """One page holding the whole 24h window plus the out-of-window
    bucket below it (19:00 on the 27th), which terminates pagination.
    """
    buckets = _buckets()
    rows = _desc_rows(buckets, range(24))
    rows.append(_row(_unix(FROM_ISO) - 780, -1))  # 19:00, before `from`
    return rows


# -- 1. Raydium 24-candle window parses --------------------------------------

def test_raydium_24_candle_window_parses():
    buckets = _buckets()
    transport = FakeTransport([(200, {}, _page(_full_window_rows()))])
    client = _client(transport)
    result = client.ohlcv_hourly(RAYDIUM_POOL, FROM_ISO, TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 24
    assert result.hours_expected == 24
    assert result.missing_hours == 0
    assert result.bad_ohlc == 0
    assert result.pages_fetched == 1
    assert result.calls_made == 1
    assert result.error is None
    assert [c.timestamp_unix for c in result.candles] == buckets
    assert result.candles[0].open == Decimal("100")
    assert result.candles[-1].close == Decimal("125")
    assert max(c.high for c in result.candles) == Decimal("128")
    assert min(c.low for c in result.candles) == Decimal("95")
    assert result.candle_volume_usd == Decimal("3000")
    # The request is the recorded hourly shape, paged from `to`.
    assert len(transport.requests) == 1
    method, path = transport.requests[0]
    assert method == "GET"
    assert f"/onchain/networks/solana/pools/{RAYDIUM_POOL}/ohlcv/hour" in path
    assert "aggregate=1" in path and "limit=1000" in path
    assert "currency=usd" in path
    assert f"before_timestamp={_unix(TO_ISO)}" in path


# -- 2. Pagination dedupes the 1-candle overlap ------------------------------

def test_pagination_dedupes_overlap():
    buckets = _buckets()
    page1 = _desc_rows(buckets, range(12, 24))  # hours 23..12
    page2 = _desc_rows(buckets, range(0, 13))   # hours 12..0 (12 repeats)
    page2.append(_row(_unix(FROM_ISO) - 780, -1))  # terminates pagination
    transport = FakeTransport([(200, {}, _page(page1)),
                               (200, {}, _page(page2))])
    client = _client(transport)
    result = client.ohlcv_hourly(RAYDIUM_POOL, FROM_ISO, TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 24
    assert result.missing_hours == 0
    assert result.pages_fetched == 2
    assert result.calls_made == 2
    assert [c.timestamp_unix for c in result.candles] == buckets
    # The overlap candle (hour 12) is counted once, not twice.
    assert result.candle_volume_usd == Decimal("3000")
    assert len({c.timestamp_unix for c in result.candles}) == 24
    # Page 2 was requested from the earliest candle of page 1.
    assert f"before_timestamp={buckets[12]}" in transport.requests[1][1]


# -- 3. Transient empty 200 retried, then resolved ---------------------------

def test_transient_empty_200_retried_then_resolved():
    transport = FakeTransport([(200, {}, _empty_page()),
                               (200, {}, _page(_full_window_rows()))])
    client = _client(transport)
    result = client.ohlcv_hourly(RAYDIUM_POOL, FROM_ISO, TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 24
    assert result.calls_made == 2  # 1 empty + 1 success
    assert result.pages_fetched == 1  # retests do not count as pages


# -- 4. Persistent empty after retests -> NOT_AVAILABLE_EMPTY ----------------

def test_persistent_empty_after_retests_is_not_available():
    transport = FakeTransport([(200, {}, _empty_page())] * 4)
    client = _client(transport)
    result = client.ohlcv_hourly(RAYDIUM_POOL, FROM_ISO, TO_ISO)
    assert result.status == "NOT_AVAILABLE_EMPTY"
    assert result.candles == []
    assert result.candles_received == 0
    assert result.missing_hours == 24
    assert result.candle_volume_usd is None  # never zero
    assert result.calls_made == 4  # 1 + 3 retests
    assert result.pages_fetched == 1
    assert len(transport.requests) == 4


# -- 5. Malformed rows rejected; bad_ohlc counted and excluded ---------------

def test_malformed_and_bad_ohlc_rows_rejected_and_counted():
    buckets = _buckets()
    rows = [
        _row(buckets[23], 23),
        _row(buckets[22], 22),
        [buckets[21]],  # malformed: wrong length
        # bad consistency: high (90) < max(open 100, close 102)
        [buckets[20], 100, 90, 95, 102, 5],
        # malformed: unparseable volume
        [buckets[19], 100, 105, 95, 102, "abc"],
        _row(_unix(FROM_ISO) - 780, -1),  # out-of-window, ends pagination
    ]
    transport = FakeTransport([(200, {}, _page(rows))])
    client = _client(transport)
    result = client.ohlcv_hourly(RAYDIUM_POOL, FROM_ISO, TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 2
    assert result.bad_ohlc == 3
    assert [c.timestamp_unix for c in result.candles] == [
        buckets[22], buckets[23]]


# -- 6. Window filter; missing hours never forward-filled --------------------

def test_window_filter_and_missing_hours_never_forward_filled():
    buckets = _buckets()
    missing = buckets[10]
    rows = _desc_rows(buckets, [i for i in range(24) if i != 10])
    rows.append(_row(_unix(FROM_ISO) - 780, -1))  # before `from`
    rows.append([_unix(TO_ISO), 100, 105, 95, 102, 5])  # at `to`
    rows.append([_unix(FROM_ISO) - 3600, 100, 105, 95, 102, 5])
    transport = FakeTransport([(200, {}, _page(rows))])
    client = _client(transport)
    result = client.ohlcv_hourly(RAYDIUM_POOL, FROM_ISO, TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 23
    assert result.missing_hours == 1
    assert missing not in {c.timestamp_unix for c in result.candles}
    assert _unix(TO_ISO) not in {c.timestamp_unix for c in result.candles}
    assert _unix(FROM_ISO) - 3600 not in {
        c.timestamp_unix for c in result.candles}


# -- market-layer stub ---------------------------------------------------------

class _StubMarketClient:
    """Duck-typed market client: scripted trades + pool state + OHLCV."""

    def __init__(self, *, trades, ohlcv_result=None, ohlcv_error=None,
                 trades_error=None):
        self._trades = trades
        self._ohlcv_result = ohlcv_result
        self._ohlcv_error = ohlcv_error
        self._trades_error = trades_error
        self.ohlcv_calls: list = []

    def trades_range(self, pool, from_iso, to_iso, **kw):
        if self._trades_error is not None:
            raise self._trades_error
        from tailproof.providers.coingecko.client import TradesResult
        return TradesResult(
            pool=pool, from_iso=from_iso, to_iso=to_iso,
            trades=self._trades, pages_fetched=1,
            total_volume_usd=sum(
                (t.volume_in_usd for t in self._trades
                 if t.volume_in_usd is not None), Decimal("0")),
            data_quality="ok", complete=True)

    def get_pool(self, network, pool):
        return {"base_token_price_usd": "0.001", "fdv_usd": "100000",
                "reserve_in_usd": "50000"}

    def ohlcv_hourly(self, pool, from_iso, to_iso, **kw):
        self.ohlcv_calls.append((pool, from_iso, to_iso))
        if self._ohlcv_error is not None:
            raise self._ohlcv_error
        return self._ohlcv_result


def _trade():
    return Trade(
        tx_hash="sig0001", block_timestamp="2026-10-28T19:12:04Z",
        kind="sell", volume_in_usd=Decimal("21.89"),
        from_token_address=MINT, to_token_address=WSOL,
        from_token_amount="9396.663248", to_token_amount="0.214635558",
        price_from_in_usd=Decimal("0.002330461028255312"),
        price_to_in_usd=Decimal("102.026699113401249"),
        raw={},
    )


def _ohlcv_result(candles) -> OhlcvResult:
    return OhlcvResult(
        pool=RAYDIUM_POOL, from_iso=FROM_ISO, to_iso=TO_ISO,
        candles=candles, status="AVAILABLE", hours_expected=24,
        candles_received=len(candles),
        missing_hours=24 - len(candles), bad_ohlc=0,
        pages_fetched=1, calls_made=1)


def _candle(ts: int, i: int) -> OhlcvCandle:
    return OhlcvCandle(
        timestamp_unix=ts, open=Decimal(100 + i), high=Decimal(105 + i),
        low=Decimal(95 + i), close=Decimal(102 + i),
        volume_usd=Decimal(10 * (i + 1)))


# -- 7. PumpSwap gating: zero client calls ------------------------------------

def test_pumpswap_pool_costs_zero_ohlcv_calls():
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap")
    assert client.ohlcv_calls == []
    assert summary.ohlcv_status == OHLCV_NOT_AVAILABLE_DEX.format(
        dex="pumpswap")
    assert "pumpswap" in summary.ohlcv_status
    assert summary.ohlcv_candles is None
    assert summary.volume_usd == Decimal("21.89")

    # Unknown DEX is likewise not attempted.
    client2 = _StubMarketClient(trades=[_trade()])
    summary2 = summarize_pool_market(
        client2, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex=None)
    assert client2.ohlcv_calls == []
    assert "unknown" in summary2.ohlcv_status


# -- 8. Raydium CPMM/CLMM-shaped empty -> unavailable, not "no trading" ------

def test_raydium_empty_after_retests_is_unavailable_not_no_trading():
    # Client-level persistent-empty behaviour is covered by test 4
    # (4 retests, NOT_AVAILABLE_EMPTY). Here the market layer must
    # render that result as unavailable — never as proof of no
    # trading — while the trade window stays intact.
    empty = OhlcvResult(
        pool=RAYDIUM_POOL, from_iso=FROM_ISO, to_iso=TO_ISO,
        candles=[], status="NOT_AVAILABLE_EMPTY", hours_expected=24,
        candles_received=0, missing_hours=24, bad_ohlc=0,
        pages_fetched=1, calls_made=4)
    client = _StubMarketClient(trades=[_trade()], ohlcv_result=empty)
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium")
    assert summary.ohlcv_status == OHLCV_NOT_AVAILABLE_EMPTY
    assert "unavailable" in summary.ohlcv_status
    assert "never as proof of no trading" in summary.ohlcv_status
    assert summary.ohlcv_candles == []
    assert summary.ohlcv_candles_received == 0
    assert summary.volume_usd == Decimal("21.89")


# -- 9. OHLCV failure does not fail the check ---------------------------------

def test_ohlcv_failure_does_not_fail_the_check():
    client = _StubMarketClient(
        trades=[_trade()], ohlcv_error=RuntimeError("boom"))
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium")
    assert summary.trade_count == 1
    assert summary.volume_usd == Decimal("21.89")
    assert summary.volume_complete is True
    assert summary.error is None  # the volume lookup succeeded
    assert summary.ohlcv_error is not None
    assert "boom" in summary.ohlcv_error
    assert summary.ohlcv_candles is None
    assert "failed" in summary.ohlcv_status


# -- 10. Volume invariant -------------------------------------------------------

def test_volume_invariant_with_and_without_ohlcv():
    buckets = _buckets()
    candles = [_candle(ts, i) for i, ts in enumerate(buckets)]
    assert sum(c.volume_usd for c in candles) == Decimal("3000")
    with_ohlcv = _StubMarketClient(
        trades=[_trade()], ohlcv_result=_ohlcv_result(candles))
    summary = summarize_pool_market(
        with_ohlcv, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium")
    assert summary.volume_usd == Decimal("21.89")  # trade-row sum
    assert summary.ohlcv_candle_volume_usd == Decimal("3000")
    assert summary.volume_usd != summary.ohlcv_candle_volume_usd
    assert summary.ohlcv_candles_received == 24

    without_ohlcv = _StubMarketClient(trades=[_trade()])
    summary2 = summarize_pool_market(
        without_ohlcv, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap")
    assert summary2.volume_usd == Decimal("21.89")
    assert summary2.ohlcv_candle_volume_usd is None


# -- to_dict round-trip (part of 11) -------------------------------------------

def test_summary_to_dict_round_trips_ohlcv_fields_decimal_safe():
    buckets = _buckets()
    candles = [_candle(ts, i) for i, ts in enumerate(buckets)]
    client = _StubMarketClient(
        trades=[_trade()], ohlcv_result=_ohlcv_result(candles))
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium")
    payload = json.loads(json.dumps(summary.to_dict()))
    assert payload["ohlcv_candles_received"] == 24
    assert payload["ohlcv_hours_expected"] == 24
    assert payload["ohlcv_candle_volume_usd"] == "3000"
    assert len(payload["ohlcv_candles"]) == 24
    assert payload["ohlcv_candles"][0]["open"] == "100"
    assert payload["ohlcv_error"] is None
    assert "available" in payload["ohlcv_status"]


# -- 12. Market error path with OHLCV wired (rebase hardening) ---------------

def test_volume_lookup_failure_keeps_plain_error_and_skips_ohlcv():
    """Rebase hardening (Gemini branch × OHLCV): when the volume lookup
    fails for a Raydium pool, the summary carries the branch's
    plain-language error kind — not the raw provider exception — and
    the OHLCV attempt is never made, so every OHLCV field stays
    ``None``. The error path returns before ``_attach_ohlcv`` runs."""
    client = _StubMarketClient(
        trades=[_trade()], trades_error=CoinGeckoError("boom"))
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium")
    assert summary.error == MARKET_DATA_UNAVAILABLE
    assert client.ohlcv_calls == []  # OHLCV never attempted
    assert summary.ohlcv_candles is None
    assert summary.ohlcv_hours_expected is None
    assert summary.ohlcv_candles_received is None
    assert summary.ohlcv_candle_volume_usd is None
    assert summary.ohlcv_error is None
    assert summary.ohlcv_status == OHLCV_NOT_AVAILABLE
    # Missing data is never zero.
    assert summary.volume_usd is None
    assert summary.trade_count is None


# -- 13. to_dict round-trip: OHLCV fields + a set error kind ------------------

def test_to_dict_round_trips_ohlcv_fields_with_error_kind_set():
    """Rebase hardening (Gemini branch × OHLCV): ``MarketSummary.to_dict()``
    round-trips the OHLCV fields and a set plain-language ``error`` kind
    together, JSON-safe.

    The live flow never produces both at once — the error path returns
    before ``_attach_ohlcv`` runs (see the test above) — so the error
    kind is set on the in-memory summary to exercise the key set
    itself: the OHLCV branch's ``to_dict()`` keys against the Gemini
    branch's error-field usage."""
    buckets = _buckets()
    candles = [_candle(ts, i) for i, ts in enumerate(buckets)]
    client = _StubMarketClient(
        trades=[_trade()], ohlcv_result=_ohlcv_result(candles))
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium")
    summary.error = MARKET_DATA_UNAVAILABLE
    payload = json.loads(json.dumps(summary.to_dict()))
    assert payload["error"] == MARKET_DATA_UNAVAILABLE
    assert payload["ohlcv_candles_received"] == 24
    assert payload["ohlcv_hours_expected"] == 24
    assert payload["ohlcv_candle_volume_usd"] == "3000"
    assert len(payload["ohlcv_candles"]) == 24
    assert payload["ohlcv_candles"][0]["open"] == "100"
    assert payload["ohlcv_error"] is None
    assert "available" in payload["ohlcv_status"]
    # And the failure-path summary round-trips the same keys with
    # the OHLCV fields None.
    failing = _StubMarketClient(
        trades=[_trade()], trades_error=CoinGeckoError("boom"))
    failed = summarize_pool_market(
        failing, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium")
    failed_payload = json.loads(json.dumps(failed.to_dict()))
    assert failed_payload["error"] == MARKET_DATA_UNAVAILABLE
    assert failed_payload["ohlcv_candles"] is None
    assert failed_payload["ohlcv_hours_expected"] is None
    assert failed_payload["ohlcv_candles_received"] is None
    assert failed_payload["ohlcv_candle_volume_usd"] is None
    assert failed_payload["ohlcv_error"] is None


# -- GeckoTerminal wiring (PumpSwap + CoinGecko-unavailable fallback) -------
#
# The GeckoTerminal path (8 Dec 2026): PumpSwap pools — and any pool
# whose CoinGecko OHLCV is unavailable — get hourly candles from the
# keyless GeckoTerminal endpoint, recorded OBSERVED with source
# "geckoterminal". The stub below stands in for the real client;
# the client's own behaviour is covered in test_geckoterminal_client.py.

from tailproof.providers.geckoterminal.client import (
    GeckoTerminalOhlcvCandle,
    GeckoTerminalOhlcvResult,
)


class _StubGeckoTerminal:
    """Duck-typed GeckoTerminal client: scripted OHLCV result/error."""

    def __init__(self, *, result=None, error=None):
        self._result = result
        self._error = error
        self.calls: list = []

    def ohlcv_hourly(self, pool, from_iso, to_iso, **kw):
        self.calls.append((pool, from_iso, to_iso))
        if self._error is not None:
            raise self._error
        return self._result


def _gt_candle(ts: int, i: int) -> GeckoTerminalOhlcvCandle:
    return GeckoTerminalOhlcvCandle(
        timestamp_unix=ts, open=Decimal(100 + i), high=Decimal(105 + i),
        low=Decimal(95 + i), close=Decimal(102 + i),
        volume_usd=Decimal(10 * (i + 1)))


def _gt_result(candles, *, status="AVAILABLE", error=None) -> GeckoTerminalOhlcvResult:
    in_window = sum(
        1 for c in candles if c.timestamp_unix >= _unix(FROM_ISO))
    return GeckoTerminalOhlcvResult(
        pool=PUMPSWAP_POOL, from_iso=FROM_ISO, to_iso=TO_ISO,
        candles=candles, status=status, hours_expected=24,
        candles_received=len(candles),
        missing_hours=24 - in_window, bad_ohlc=0,
        pages_fetched=1, calls_made=1, error=error)


def _gt_three_candles() -> list:
    """Creation-hour candle + first whole hour + window-end candle.

    Synthetic values (test data only). The first candle starts
    19:00, before the 19:13 window start, so it is partial; the
    last starts 19:00 next day and its hour runs 47 minutes past
    the 19:13 window end.
    """
    return [
        _gt_candle(_unix(FROM_ISO) - 780, 0),  # 19:00, partial
        _gt_candle(_buckets()[0], 1),           # 20:00
        _gt_candle(_buckets()[-1], 2),          # 19:00 next day
    ]


# -- 14. PumpSwap attempts GeckoTerminal; CoinGecko untouched ---------------

def test_pumpswap_pool_attempts_geckoterminal_ohlcv():
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap",
        geckoterminal=gt)
    assert client.ohlcv_calls == []  # no CoinGecko OHLCV call
    assert len(gt.calls) == 1
    assert gt.calls[0][0] == PUMPSWAP_POOL
    assert "available" in summary.ohlcv_status
    assert "GeckoTerminal" in summary.ohlcv_status
    assert "OBSERVED" in summary.ohlcv_status
    assert summary.ohlcv_source == "geckoterminal"
    assert summary.ohlcv_candles_received == 3
    assert summary.ohlcv_hours_expected == 24
    assert summary.ohlcv_candle_volume_usd == Decimal("60")
    # Window volume still comes from trade rows, never candles.
    assert summary.volume_usd == Decimal("21.89")
    assert summary.volume_usd != summary.ohlcv_candle_volume_usd


# -- 15. Partial creation-hour candle flagged, never prorated ---------------

def test_pumpswap_partial_creation_hour_candle_flagged():
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap",
        geckoterminal=gt)
    assert summary.ohlcv_first_candle_partial is True
    assert "partial" in summary.ohlcv_status
    assert "19:00" in summary.ohlcv_status
    assert "never prorated" in summary.ohlcv_status
    # The partial candle is kept in the series, not dropped.
    assert summary.ohlcv_candles[0]["timestamp_unix"] == _unix(FROM_ISO) - 780


# -- 16. Window-end overlap stated ------------------------------------------

def test_pumpswap_window_end_overlap_stated():
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap",
        geckoterminal=gt)
    assert summary.ohlcv_last_candle_overlaps_window_end is True
    assert "47 minutes past the window end" in summary.ohlcv_status
    assert "its full volume is not the window volume" in summary.ohlcv_status


# -- 17. PumpSwap GeckoTerminal empty -> unavailable, not "no trading" ------

def test_pumpswap_geckoterminal_empty_is_unavailable_not_no_trading():
    empty = _gt_result([], status="NOT_AVAILABLE_EMPTY")
    gt = _StubGeckoTerminal(result=empty)
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap",
        geckoterminal=gt)
    assert summary.ohlcv_status == OHLCV_NOT_AVAILABLE_EMPTY
    assert "never as proof of no trading" in summary.ohlcv_status
    assert summary.ohlcv_source == "geckoterminal"
    assert summary.ohlcv_candles == []
    assert summary.ohlcv_candles_received == 0
    assert summary.volume_usd == Decimal("21.89")


# -- 18. GeckoTerminal failure does not fail the check -----------------------

def test_pumpswap_geckoterminal_failure_does_not_fail_the_check():
    gt = _StubGeckoTerminal(error=RuntimeError("boom"))
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap",
        geckoterminal=gt)
    assert summary.trade_count == 1
    assert summary.volume_usd == Decimal("21.89")
    assert summary.volume_complete is True
    assert summary.error is None  # the volume lookup succeeded
    assert summary.ohlcv_error is not None
    assert "boom" in summary.ohlcv_error
    assert summary.ohlcv_source == "geckoterminal"
    assert summary.ohlcv_candles is None
    assert "failed" in summary.ohlcv_status


# -- 19. Raydium CoinGecko-empty falls back to GeckoTerminal ----------------

def test_raydium_coingecko_empty_falls_back_to_geckoterminal():
    empty = OhlcvResult(
        pool=RAYDIUM_POOL, from_iso=FROM_ISO, to_iso=TO_ISO,
        candles=[], status="NOT_AVAILABLE_EMPTY", hours_expected=24,
        candles_received=0, missing_hours=24, bad_ohlc=0,
        pages_fetched=1, calls_made=4)
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(trades=[_trade()], ohlcv_result=empty)
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium",
        geckoterminal=gt)
    assert len(client.ohlcv_calls) == 1  # CoinGecko tried first
    assert len(gt.calls) == 1  # then GeckoTerminal
    assert "available" in summary.ohlcv_status
    assert summary.ohlcv_source == "geckoterminal"
    assert summary.ohlcv_candles_received == 3


# -- 20. Raydium CoinGecko error falls back to GeckoTerminal ----------------

def test_raydium_coingecko_error_falls_back_to_geckoterminal():
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(
        trades=[_trade()], ohlcv_error=RuntimeError("cg boom"))
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium",
        geckoterminal=gt)
    assert len(client.ohlcv_calls) == 1
    assert len(gt.calls) == 1
    assert "available" in summary.ohlcv_status
    assert summary.ohlcv_source == "geckoterminal"
    assert summary.error is None


# -- 21. Raydium CoinGecko-available never calls GeckoTerminal --------------

def test_raydium_coingecko_available_does_not_call_geckoterminal():
    buckets = _buckets()
    candles = [_candle(ts, i) for i, ts in enumerate(buckets)]
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(
        trades=[_trade()], ohlcv_result=_ohlcv_result(candles))
    summary = summarize_pool_market(
        client, pool_address=RAYDIUM_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="raydium",
        geckoterminal=gt)
    assert len(client.ohlcv_calls) == 1
    assert gt.calls == []
    assert summary.ohlcv_source == "coingecko"
    assert "CoinGecko" in summary.ohlcv_status
    assert summary.ohlcv_candles_received == 24
    # No edge candles on the CoinGecko path: the first candle starts
    # at the first whole hour, and the last hour ends at the window
    # end only when the window aligns — here the window ends 19:13,
    # so the 19:00 candle still overlaps the end.
    assert summary.ohlcv_first_candle_partial is False
    assert summary.ohlcv_last_candle_overlaps_window_end is True


# -- 22. Unknown DEX with a GeckoTerminal client is attempted ---------------

def test_unknown_dex_with_geckoterminal_client_is_attempted():
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex=None,
        geckoterminal=gt)
    assert len(gt.calls) == 1
    assert "available" in summary.ohlcv_status
    assert summary.ohlcv_source == "geckoterminal"


# -- 23. to_dict round-trips the new GeckoTerminal fields -------------------

def test_to_dict_round_trips_geckoterminal_fields():
    gt = _StubGeckoTerminal(result=_gt_result(_gt_three_candles()))
    client = _StubMarketClient(trades=[_trade()])
    summary = summarize_pool_market(
        client, pool_address=PUMPSWAP_POOL, token_mint=MINT,
        from_iso=FROM_ISO, to_iso=TO_ISO, dex="pumpswap",
        geckoterminal=gt)
    payload = json.loads(json.dumps(summary.to_dict()))
    assert payload["ohlcv_source"] == "geckoterminal"
    assert payload["ohlcv_first_candle_partial"] is True
    assert payload["ohlcv_last_candle_overlaps_window_end"] is True
    assert payload["ohlcv_candles_received"] == 3
    assert payload["ohlcv_candle_volume_usd"] == "60"
    assert len(payload["ohlcv_candles"]) == 3
    assert payload["ohlcv_candles"][0]["timestamp_unix"] == _unix(FROM_ISO) - 780
    assert payload["ohlcv_error"] is None
    assert "GeckoTerminal" in payload["ohlcv_status"]
