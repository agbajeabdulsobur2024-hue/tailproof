"""Unit tests for the GeckoTerminal client (Route 3) — SYNTHETIC
fixtures + mocked transport only. These prove the code runs; they
are NOT historical validation and must never be presented as such.

Covered: JSON:API pool parsing (address, dex, base/quote mints,
creation time), pagination (multi-page + short final page),
comparison against the CoinGecko address set, retry/pacing
behaviour (429 with Retry-After, 5xx, transport failure),
non-retryable errors (400/404), the empty-response rule (a single
empty HTTP-200 is retried and never treated as "no pools exist";
repeated empties end as empty_after_retries, inconclusive), page
cap truncation, and malformed bodies.
"""

from __future__ import annotations

import pytest

from tailproof.providers.geckoterminal.client import (
    PAGE_SIZE,
    GeckoTerminalClient,
    TransportError,
    compare_pool_lists,
    parse_token_pool,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
OTHER_POOL = "OtherPool11111111111111111111111111111111111"


def _pool_item(address, *, dex="pumpswap", base=JOB_MINT, quote=WSOL,
               name="JOB / SOL", created="2026-10-27T19:13:28Z"):
    return {
        "id": f"solana_{address}",
        "type": "pool",
        "attributes": {
            "address": address,
            "name": name,
            "pool_created_at": created,
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{base}", "type": "token"}},
            "quote_token": {"data": {"id": f"solana_{quote}", "type": "token"}},
            "dex": {"data": {"id": dex, "type": "dex"}},
        },
    }


def _page(items):
    return {"data": list(items)}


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
    kw.setdefault("min_interval_s", 0)
    return GeckoTerminalClient(transport, **kw)


# -- parsing ------------------------------------------------------------

def test_parse_token_pool_reads_address_dex_mints_created():
    pool = parse_token_pool(
        _pool_item(JOB_POOL, dex="pumpswap"), JOB_MINT,
    )
    assert pool is not None
    assert pool.address == JOB_POOL
    assert pool.dex == "pumpswap"
    assert pool.name == "JOB / SOL"
    assert pool.base_mint == JOB_MINT
    assert pool.quote_mint == WSOL
    assert pool.pool_created_at == "2026-10-27T19:13:28Z"
    assert pool.source == "geckoterminal"
    assert pool.is_base_side(JOB_MINT) is True
    assert pool.is_base_side(WSOL) is False


def test_parse_token_pool_skips_item_without_address():
    item = _pool_item(JOB_POOL)
    item["attributes"]["address"] = None
    assert parse_token_pool(item, JOB_MINT) is None
    assert parse_token_pool("not-a-dict", JOB_MINT) is None


def test_parse_token_pool_tolerates_missing_relationships():
    item = _pool_item(JOB_POOL)
    del item["relationships"]
    pool = parse_token_pool(item, JOB_MINT)
    assert pool is not None
    assert pool.address == JOB_POOL
    assert pool.base_mint is None
    assert pool.quote_mint is None
    assert pool.dex is None


# -- pagination ----------------------------------------------------------

def test_pagination_two_pages_and_short_final_page():
    page1 = [_pool_item(f"Pool{i:02d}") for i in range(PAGE_SIZE)]
    page2 = [_pool_item(OTHER_POOL, dex="raydium")]
    t = FakeTransport([
        (200, {}, _page(page1)),
        (200, {}, _page(page2)),
    ])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert len(result.pools) == PAGE_SIZE + 1
    assert result.pages_fetched == 2
    assert result.attempts == 2
    assert result.retries == 0
    assert result.empty_responses == 0
    assert result.truncated is False
    assert result.error is None
    assert "page=1" in t.requests[0][1]
    assert "page=2" in t.requests[1][1]
    assert result.pools[-1].address == OTHER_POOL
    assert result.pools[-1].dex == "raydium"


def test_single_short_page_ends_pagination():
    t = FakeTransport([(200, {}, _page([_pool_item(JOB_POOL)]))])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert len(result.pools) == 1
    assert result.pages_fetched == 1
    assert len(t.requests) == 1


def test_page_cap_truncation_is_recorded_not_silent():
    page = [_pool_item(f"Pool{i:02d}") for i in range(PAGE_SIZE)]
    t = FakeTransport([
        (200, {}, _page(page)),
        (200, {}, _page(page)),
    ])
    result = _client(t, max_pages=2).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert result.truncated is True
    assert result.error is not None
    assert "truncated" in result.error
    assert len(result.pools) == 2 * PAGE_SIZE
    # A truncated fetch is still honest about the cap in the record.
    assert result.pages_fetched == 2


# -- comparison ----------------------------------------------------------

def test_compare_pool_lists_reports_each_side():
    comparison = compare_pool_lists(
        {JOB_POOL, OTHER_POOL}, {JOB_POOL, "CgOnlyPool111111111111111111111"},
    )
    assert comparison["geckoterminal_pool_count"] == 2
    assert comparison["coingecko_pool_count"] == 2
    assert comparison["in_both_count"] == 1
    assert comparison["in_both"] == [JOB_POOL]
    assert comparison["only_in_geckoterminal"] == [OTHER_POOL]
    assert comparison["only_in_coingecko_count"] == 1


def test_get_token_pools_fills_comparison_from_coingecko_addresses():
    t = FakeTransport([(200, {}, _page([_pool_item(JOB_POOL)]))])
    result = _client(t).get_token_pools(
        JOB_MINT, coingecko_addresses={JOB_POOL, OTHER_POOL},
    )
    assert result.status == "ok"
    assert result.comparison is not None
    assert result.comparison["in_both_count"] == 1
    assert result.comparison["only_in_coingecko"] == [OTHER_POOL]
    assert result.comparison["only_in_geckoterminal_count"] == 0


# -- retry / pacing -------------------------------------------------------

def test_429_retries_and_honours_retry_after_then_succeeds():
    t = FakeTransport([
        (429, {"Retry-After": "1"}, {"error": "rate limited"}),
        (200, {}, _page([_pool_item(JOB_POOL)])),
    ])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert len(result.pools) == 1
    assert result.attempts == 2
    assert result.retries == 1
    assert len(t.requests) == 2


def test_429_exhausted_after_max_attempts_is_failed_not_empty():
    t = FakeTransport([(429, {}, {})] * 3)
    result = _client(t, max_attempts=3).get_token_pools(JOB_MINT)
    assert result.status == "failed"
    assert result.pools == []
    assert result.attempts == 3
    assert "429" in (result.error or "")
    assert "inconclusive" in (result.error or "")


def test_5xx_retries_then_succeeds():
    t = FakeTransport([
        (502, {}, {}),
        (200, {}, _page([_pool_item(JOB_POOL)])),
    ])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert result.attempts == 2


def test_transport_failure_retries_then_succeeds():
    t = FakeTransport([
        TransportError("network failure calling /x: boom"),
        (200, {}, _page([_pool_item(JOB_POOL)])),
    ])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert result.attempts == 2


def test_transport_failure_exhausted_is_failed():
    t = FakeTransport([TransportError("down")] * 2)
    result = _client(t, max_attempts=2).get_token_pools(JOB_MINT)
    assert result.status == "failed"
    assert result.pools == []
    assert "inconclusive" in (result.error or "")


def test_404_is_not_retried_and_is_failed():
    t = FakeTransport([(404, {}, {"errors": [{"status": "404"}]})])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "failed"
    assert result.attempts == 1
    assert result.pools == []
    assert "404" in (result.error or "")


def test_400_is_not_retried():
    t = FakeTransport([(400, {}, {})])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "failed"
    assert result.attempts == 1


# -- the empty-response rule ----------------------------------------------

def test_transient_empty_200_then_populated_is_ok():
    t = FakeTransport([
        (200, {}, {"data": []}),
        (200, {}, _page([_pool_item(JOB_POOL)])),
    ])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert len(result.pools) == 1
    assert result.empty_responses == 1
    assert result.attempts == 2


def test_repeated_empty_200_is_empty_after_retries_never_zero_pools():
    t = FakeTransport([(200, {}, {"data": []})] * 3)
    result = _client(t, max_attempts=3).get_token_pools(JOB_MINT)
    assert result.status == "empty_after_retries"
    assert result.pools == []
    assert result.empty_responses == 3
    assert result.attempts == 3
    assert result.error is not None
    assert "not proof no pools exist" in result.error
    assert "inconclusive" in result.error


def test_empty_later_page_ends_pagination_normally():
    page1 = [_pool_item(f"Pool{i:02d}") for i in range(PAGE_SIZE)]
    t = FakeTransport([
        (200, {}, _page(page1)),
        (200, {}, {"data": []}),
    ])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "ok"
    assert len(result.pools) == PAGE_SIZE
    assert result.pages_fetched == 2


# -- malformed bodies ------------------------------------------------------

def test_missing_data_field_is_failed():
    t = FakeTransport([(200, {}, {"nope": []})])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "failed"
    assert "data" in (result.error or "")


def test_non_list_data_is_failed():
    t = FakeTransport([(200, {}, {"data": "not-a-list"})])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "failed"


def test_non_object_body_is_failed():
    t = FakeTransport([(200, {}, ["not", "an", "object"])])
    result = _client(t).get_token_pools(JOB_MINT)
    assert result.status == "failed"


# -- validation -------------------------------------------------------------

def test_invalid_mint_raises_value_error():
    t = FakeTransport([])
    with pytest.raises(ValueError, match="non-empty token address"):
        _client(t).get_token_pools("   ")
    assert t.requests == []


def test_result_to_dict_carries_attempt_outcome():
    t = FakeTransport([
        (200, {}, {"data": []}),
        (200, {}, _page([_pool_item(JOB_POOL)])),
    ])
    result = _client(t).get_token_pools(JOB_MINT)
    data = result.to_dict()
    assert data["source"] == "geckoterminal"
    assert data["status"] == "ok"
    assert data["pool_count"] == 1
    assert data["attempts"] == 2
    assert data["empty_responses"] == 1
    assert data["pools"][0]["source"] == "geckoterminal"
    assert data["pools"][0]["address"] == JOB_POOL
    assert data["observed_at_utc"]


# -- OHLCV (hourly, per pool) ------------------------------------------------
#
# Mirrors the CoinGecko OHLCV test shape (tests/unit/test_market_ohlcv.py):
# parse, pagination/dedupe, empty-retest, malformed rows, window
# filter, failure isolation at the client level (ERROR, never a
# raised exception for a fetch failure). The full-window fixture
# below copies the 25 real candle rows from the 8 Dec 2026 probe
# (~/workspace/tailproof-four-tracks/price-history-probe-2026-12-08/
# gt_ohlcv_hour_raw.json) — probe measurements used as a parse
# fixture, never as validation of the probe itself. All other rows
# are synthetic test data, clearly labelled as such.

from datetime import datetime as _datetime
from datetime import timezone as _timezone
from decimal import Decimal as _Decimal

from tailproof.providers.geckoterminal.client import (
    GeckoTerminalOhlcvCandle,
    parse_geckoterminal_ohlcv_row,
)

OHLCV_FROM_ISO = "2026-10-27T19:13:28Z"
OHLCV_TO_ISO = "2026-10-28T19:13:28Z"
OHLCV_FROM_UNIX = 1793128408
OHLCV_TO_UNIX = 1793214808
OHLCV_FIRST_BUCKET = 1793127600  # 19:00, the creation hour

# The probe's 25 real rows, newest-first (API order), copied verbatim
# from gt_ohlcv_hour_raw.json.
_PROBE_ROWS = [
    [1793214000, 0.002526474120451672, 0.0025586204261990207, 0.002156268455432528, 0.0022190406727351903, 13582.545830009574],
    [1793210400, 0.0026718107300033405, 0.002724107426851044, 0.002526474120451672, 0.002526474120451672, 5141.000915037224],
    [1793206800, 0.0026492982692500337, 0.002722342067352559, 0.0026138749713468796, 0.0026718107300033405, 5930.777024902979],
    [1793203200, 0.002526071777401671, 0.0026492982692500337, 0.0024841460590085294, 0.0026492982692500337, 10307.14623094716],
    [1793199600, 0.002489059008324995, 0.0025773402966901837, 0.0024595706374197553, 0.002526071777401671, 6768.87047227067],
    [1793196000, 0.0024692171732913714, 0.00249842354192343, 0.002087682269016856, 0.002489059008324995, 20891.437701624323],
    [1793192400, 0.002320372037097185, 0.0025445011180412476, 0.0022906282429616667, 0.0024692171732913714, 13033.782490062875],
    [1793188800, 0.00256790294361323, 0.002574655098268877, 0.0021991673989337993, 0.002320372037097185, 16522.866144164913],
    [1793185200, 0.0025728479196075486, 0.0026313796198996387, 0.0020800036759114327, 0.00256790294361323, 38211.585307080924],
    [1793181600, 0.002750241933126461, 0.0027545371663590607, 0.002268173008573421, 0.0025728479196075486, 33854.070690452834],
    [1793178000, 0.0022211540750864136, 0.00295969634784646, 0.002216614697209314, 0.002750241933126461, 36276.3700817653],
    [1793174400, 0.0020638895330665763, 0.0022978704709636076, 0.002036288368144427, 0.0022211540750864136, 19810.36816185729],
    [1793170800, 0.0019308306766741342, 0.002077609256234565, 0.0018341012773711077, 0.0020638895330665763, 25594.04082969143],
    [1793167200, 0.0018266734532570883, 0.0019407712355684582, 0.0018135345387051208, 0.0019308306766741342, 19533.344940801428],
    [1793163600, 0.0017138099494715794, 0.0018881086847327808, 0.0016861625739436371, 0.0018266734532570883, 20032.90208393064],
    [1793160000, 0.0017819021580945881, 0.0017905232608835585, 0.0016700055820451, 0.0017138099494715794, 15147.094878965345],
    [1793156400, 0.0019194235036378482, 0.0019860055883347944, 0.0017196517328458487, 0.0017819021580945881, 32356.156882182873],
    [1793152800, 0.0016980835717676666, 0.001922225178599503, 0.0015761667165621978, 0.0019194235036378482, 13882.869859714487],
    [1793149200, 0.002086221967436471, 0.0022060423704307356, 0.0016635299800791684, 0.0016980835717676666, 41128.17465822481],
    [1793145600, 0.0013420787717044853, 0.002264661998180748, 0.0013198371679625754, 0.002086221967436471, 111958.2484278125],
    [1793142000, 0.0010912603692512218, 0.0014312683644860102, 0.0010673242264109357, 0.0013420787717044853, 66708.82427483222],
    [1793138400, 0.0006852210784245505, 0.0012206161700533214, 0.0006768340915548025, 0.0010912603692512218, 75594.27198924692],
    [1793134800, 0.0006851191971162389, 0.0007278453987222084, 0.0005387440839135199, 0.0006852210784245505, 64560.07672376418],
    [1793131200, 0.0002042639813450313, 0.00078576214238522, 0.00017552462339962398, 0.0006851191971162389, 118953.05972148568],
    [1793127600, 5.0168946110587686e-05, 0.0002960482097665531, 4.315147178729652e-05, 0.0002042639813450313, 142271.4400042573],
]


def _ohlcv_page(rows):
    return {"data": {"attributes": {"ohlcv_list": rows}}}


def _ohlcv_empty_page():
    return {"data": {"attributes": {"ohlcv_list": []}}}


def _ohlcv_buckets():
    """The 25 keepable bucket starts, ascending: the creation-hour
    bucket (19:00) plus the 24 whole-hour buckets to 19:00 next day."""
    return [OHLCV_FIRST_BUCKET + i * 3600 for i in range(25)]


def _synthetic_row(ts: int, i: int) -> list:
    """Synthetic candle row [ts, open, high, low, close, volume].

    ``i`` is the bucket index (0 = earliest, the creation hour).
    Volume 10*(i+1), so a full 25-candle window sums to
    10 * (1+...+25) = 3250.00. Test data only — never a measurement.
    """
    return [ts, 100 + i, 105 + i, 95 + i, 102 + i, 10 * (i + 1)]


def _synthetic_desc_rows(buckets, indices) -> list:
    """Synthetic rows for the given bucket indices, newest-first."""
    return [_synthetic_row(buckets[i], i)
            for i in sorted(indices, reverse=True)]


# -- 1. Probe window parses: the same 25 candles the probe found --------

def test_ohlcv_probe_window_returns_25_candles():
    t = FakeTransport([(200, {}, _ohlcv_page(list(_PROBE_ROWS)))])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 25
    assert result.hours_expected == 24
    assert result.missing_hours == 0
    assert result.bad_ohlc == 0
    assert result.pages_fetched == 1
    assert result.calls_made == 1
    assert result.error is None
    assert [c.timestamp_unix for c in result.candles] == _ohlcv_buckets()
    # Creation-hour candle (partial hour, pool created 19:13 within
    # the 19:00 hour) is kept, first in the ascending series.
    assert result.candles[0].timestamp_unix == OHLCV_FIRST_BUCKET
    assert result.candles[0].open == _Decimal("0.000050168946110587686")
    assert result.candles[0].close == _Decimal("0.0002042639813450313")
    assert result.candles[0].volume_usd == _Decimal("142271.4400042573")
    # Window-end candle (19:00, extends past the 19:13:28 end).
    assert result.candles[-1].timestamp_unix == 1793214000
    assert result.candles[-1].close == _Decimal("0.0022190406727351903")
    # Candle volume is a cross-check sum only (probe: 24 in-window
    # candles sum to $825,779.89; all 25 to $968,051.33).
    assert result.candle_volume_usd == _Decimal("968051.326325085879")
    # The request is the probe-verified hourly shape, paged from `to`.
    assert len(t.requests) == 1
    method, path = t.requests[0]
    assert method == "GET"
    assert f"/networks/solana/pools/{JOB_POOL}/ohlcv/hour" in path
    assert "aggregate=1" in path and "limit=100" in path
    assert "currency=usd" in path
    assert f"before_timestamp={OHLCV_TO_UNIX}" in path


# -- 2. String-valued rows parse (endpoint described both ways) -----------

def test_ohlcv_string_valued_rows_parse():
    row = parse_geckoterminal_ohlcv_row(
        ["1793131200", "0.0002042639813450313", "0.00078576214238522",
         "0.00017552462339962398", "0.0006851191971162389", "118953.06"])
    assert row is not None
    assert isinstance(row, GeckoTerminalOhlcvCandle)
    assert row.timestamp_unix == 1793131200
    assert row.open == _Decimal("0.0002042639813450313")
    assert row.volume_usd == _Decimal("118953.06")
    # And through the client: a string-valued page parses the same.
    t = FakeTransport([(200, {}, _ohlcv_page([
        ["1793131200", "100", "105", "95", "102", "10"],
        [str(OHLCV_FIRST_BUCKET), "100", "105", "95", "102", "10"],
    ]))])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 2
    assert result.bad_ohlc == 0


# -- 3. Pagination dedupes the 1-candle overlap ----------------------------

def test_ohlcv_pagination_dedupes_overlap():
    buckets = _ohlcv_buckets()
    page1 = _synthetic_desc_rows(buckets, range(13, 25))  # hours 24..13
    page2 = _synthetic_desc_rows(buckets, range(0, 14))   # hours 13..0 (13 repeats)
    t = FakeTransport([(200, {}, _ohlcv_page(page1)),
                       (200, {}, _ohlcv_page(page2))])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 25
    assert result.missing_hours == 0
    assert result.pages_fetched == 2
    assert result.calls_made == 2
    assert [c.timestamp_unix for c in result.candles] == buckets
    # The overlap candle (hour 13) is counted once, not twice.
    assert result.candle_volume_usd == _Decimal("3250")
    assert len({c.timestamp_unix for c in result.candles}) == 25
    # Page 2 was requested from the earliest candle of page 1.
    assert f"before_timestamp={buckets[13]}" in t.requests[1][1]


# -- 4. Transient empty 200 retried, then resolved -------------------------

def test_ohlcv_transient_empty_200_retried_then_resolved():
    t = FakeTransport([(200, {}, _ohlcv_empty_page()),
                       (200, {}, _ohlcv_page(list(_PROBE_ROWS)))])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 25
    assert result.calls_made == 2  # 1 empty + 1 success
    assert result.pages_fetched == 1  # retests do not count as pages


# -- 5. Persistent empty after retests -> NOT_AVAILABLE_EMPTY --------------

def test_ohlcv_persistent_empty_after_retests_is_not_available():
    t = FakeTransport([(200, {}, _ohlcv_empty_page())] * 4)
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "NOT_AVAILABLE_EMPTY"
    assert result.candles == []
    assert result.candles_received == 0
    assert result.missing_hours == 24
    assert result.candle_volume_usd is None  # never zero
    assert result.calls_made == 4  # 1 + 3 retests
    assert result.pages_fetched == 1
    assert len(t.requests) == 4


# -- 6. Malformed rows rejected; bad_ohlc counted and excluded -------------

def test_ohlcv_malformed_and_bad_rows_rejected_and_counted():
    buckets = _ohlcv_buckets()
    rows = [
        _synthetic_row(buckets[24], 24),
        _synthetic_row(buckets[23], 23),
        [buckets[22]],  # malformed: wrong length
        # bad consistency: high (90) < max(open 100, close 102)
        [buckets[21], 100, 90, 95, 102, 5],
        # malformed: unparseable volume
        [buckets[20], 100, 105, 95, 102, "abc"],
        # malformed: unparseable timestamp
        ["not-a-ts", 100, 105, 95, 102, 5],
        _synthetic_row(OHLCV_FIRST_BUCKET, 0),  # creation hour: ends pagination
    ]
    t = FakeTransport([(200, {}, _ohlcv_page(rows))])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 3
    assert result.bad_ohlc == 4
    assert [c.timestamp_unix for c in result.candles] == [
        buckets[0], buckets[23], buckets[24]]


# -- 7. Window filter; missing whole hours never forward-filled ------------

def test_ohlcv_window_filter_and_missing_hours_never_forward_filled():
    buckets = _ohlcv_buckets()
    missing = buckets[11]  # one whole hour missing (10:00)
    rows = _synthetic_desc_rows(
        buckets, [i for i in range(25) if i != 11])
    rows.append([1793124000, 100, 105, 95, 102, 5])  # 18:00: hour before creation
    rows.append([OHLCV_TO_UNIX, 100, 105, 95, 102, 5])  # at `to`
    t = FakeTransport([(200, {}, _ohlcv_page(rows))])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 24
    # The missing whole hour counts; the partial creation-hour
    # candle does NOT cover for it.
    assert result.missing_hours == 1
    assert missing not in {c.timestamp_unix for c in result.candles}
    assert 1793124000 not in {c.timestamp_unix for c in result.candles}
    assert OHLCV_TO_UNIX not in {c.timestamp_unix for c in result.candles}
    # The creation-hour candle is still present.
    assert OHLCV_FIRST_BUCKET in {c.timestamp_unix for c in result.candles}


# -- 8. 429 retried (Retry-After honoured), then resolved -------------------

def test_ohlcv_429_retried_then_resolved():
    t = FakeTransport([
        (429, {"Retry-After": "0"}, {"error": "rate limited"}),
        (200, {}, _ohlcv_page(list(_PROBE_ROWS))),
    ])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "AVAILABLE"
    assert result.candles_received == 25
    assert result.calls_made == 2


# -- 9. Shape errors and 404 end as ERROR, never as "no history" -----------

def test_ohlcv_shape_error_is_error_not_empty():
    t = FakeTransport([(200, {}, {"data": {"attributes": {}}})])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "ERROR"
    assert result.candles == []
    assert result.error is not None
    assert "ohlcv_list" in result.error


def test_ohlcv_404_is_error_not_empty():
    t = FakeTransport([(404, {}, {"errors": [{"status": "404"}]})])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert result.status == "ERROR"
    assert result.candles == []
    assert result.calls_made == 1  # 404 is not retried


# -- 10. Validation ----------------------------------------------------------

def test_ohlcv_invalid_window_raises_value_error():
    t = FakeTransport([])
    with pytest.raises(ValueError, match="from_iso < to_iso"):
        _client(t).ohlcv_hourly(
            JOB_POOL, OHLCV_TO_ISO, OHLCV_FROM_ISO)
    with pytest.raises(ValueError, match="non-empty pool address"):
        _client(t).ohlcv_hourly("   ", OHLCV_FROM_ISO, OHLCV_TO_ISO)
    assert t.requests == []


def test_ohlcv_candle_to_dict_round_trips_decimal_safe():
    import json

    t = FakeTransport([(200, {}, _ohlcv_page(list(_PROBE_ROWS)))])
    result = _client(t).ohlcv_hourly(
        JOB_POOL, OHLCV_FROM_ISO, OHLCV_TO_ISO)
    payload = json.loads(json.dumps(
        [c.to_dict() for c in result.candles]))
    assert len(payload) == 25
    assert payload[0]["timestamp_iso"] == "2026-10-27T19:00:00Z"
    assert payload[0]["open"] == "0.000050168946110587686"
    assert payload[-1]["timestamp_iso"] == "2026-10-28T19:00:00Z"
    assert payload[-1]["close"] == "0.0022190406727351903"
