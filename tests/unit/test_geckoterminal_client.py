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
