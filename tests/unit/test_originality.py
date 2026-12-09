"""Tests for tailproof.identity.originality + the CoinGecko
``search_pools`` client method — SYNTHETIC fixtures only, plus one
fixture built from the real 28-page JOB search probed live 9 Dec 2026.

Covered: exact name+symbol candidate extraction (case-sensitive,
no substring match), earliest-pool ordering across pages and
within a mint, distinct-mint set; resolve_originality — JOB
earliest among the real candidate set, an earlier mint when one
exists, incomplete search never claims an ordering (candidates
recorded, is_earliest stays None), page-cap behaviour, prior
complete-record reuse with zero calls, missing name/symbol runs
no search; search_pools — pagination to the short final page,
page-cap completeness flag (never a TruncatedError), empty
query rejected. No live calls; the fake CoinGecko transport
serves scripted pages.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tailproof.identity.originality import (
    ORIGINALITY_FRESHNESS_HOURS,
    SEARCH_POOLS_DEFAULT_MAX_PAGES,
    extract_candidates,
    resolve_originality,
    validate_completed_originality_record,
    validate_originality_record,
)
from tailproof.providers.coingecko.client import (
    CoinGeckoClient,
    RequestAccounting,
    SearchPoolsResult,
)

FIXTURES = Path(__file__).parent / "fixtures"

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_NAME = "DogWifJob"
JOB_SYMBOL = "JOB"
COPYCAT_A = "CLuL5fpfQds1RrREz5ZVDoM1frETjj5pfeVc55xupump"
COPYCAT_B = "HieHSqtcEaPRTfXmpY4Gu8t5inkcsHHE8hV5JPmqtAHu"


def _token(token_id, address, name=JOB_NAME, symbol=JOB_SYMBOL):
    return {
        "id": token_id,
        "type": "token",
        "attributes": {
            "address": address,
            "name": name,
            "symbol": symbol,
        },
    }


def _pool_page(pools, included):
    return {"data": pools, "included": included}


def _pool(pool_address, base_token_id, created_at):
    return {
        "id": f"solana_{pool_address}",
        "type": "pool",
        "attributes": {
            "address": pool_address,
            "pool_created_at": created_at,
        },
        "relationships": {
            "base_token": {"data": {"id": base_token_id, "type": "token"}},
        },
    }


def _search_fixture_pages():
    """Two search pages shaped like the real JOB probe payload."""
    return [
        _pool_page(
            [
                _pool("PoolAAAA1111111111111111111111111111111111",
                      "solana_" + JOB_MINT, "2026-10-27T19:13:28Z"),
                _pool("PoolBBBB2222222222222222222222222222222222",
                      "solana_" + COPYCAT_A, "2026-12-02T18:25:18Z"),
                _pool("PoolCCCC3333333333333333333333333333333333",
                      "solana_" + COPYCAT_A, "2026-12-03T10:00:00Z"),
                # Same symbol, different name: not a candidate.
                _pool("PoolDDDD4444444444444444444444444444444444",
                      "solana_OtherMint1111111111111111111111111111",
                      "2026-10-01T00:00:00Z"),
                # Same name, different symbol: not a candidate.
                _pool("PoolEEEE5555555555555555555555555555555555",
                      "solana_OtherMint2222222222222222222222222222",
                      "2026-10-01T00:00:00Z"),
            ],
            [
                _token("solana_" + JOB_MINT, JOB_MINT),
                _token("solana_" + COPYCAT_A, COPYCAT_A),
                _token("solana_OtherMint1111111111111111111111111111",
                       "OtherMint1111111111111111111111111111",
                       name="SomeOtherJob", symbol="JOB"),
                _token("solana_OtherMint2222222222222222222222222222",
                       "OtherMint2222222222222222222222222222",
                       name=JOB_NAME, symbol="DOGWIFJOB"),
            ],
        ),
        _pool_page(
            [
                _pool("PoolFFFF6666666666666666666666666666666666",
                      "solana_" + COPYCAT_B, "2026-12-04T07:47:24Z"),
                # An earlier pool for the JOB mint itself: the
                # earliest pool wins per mint.
                _pool("PoolGGGG7777777777777777777777777777777777",
                      "solana_" + JOB_MINT, "2026-10-27T19:13:28Z"),
            ],
            [
                _token("solana_" + COPYCAT_B, COPYCAT_B),
            ],
        ),
    ]


class FakeSearchClient:
    """A CoinGecko-shaped stub serving scripted search pages."""

    def __init__(self, pages, complete=True):
        self.pages = list(pages)
        self.complete = complete
        self.calls = []

    def search_pools(self, query, *, network="solana",
                     include="base_token,quote_token,dex", max_pages=30):
        self.calls.append((query, network, include, max_pages))
        return SearchPoolsResult(
            query=query, pages=self.pages,
            pages_fetched=len(self.pages), complete=self.complete,
        )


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


def _search_page_body(n_pools):
    return {
        "data": [
            {
                "id": f"solana_Pool{i:04d}",
                "type": "pool",
                "attributes": {
                    "address": f"Pool{i:04d}",
                    "pool_created_at": "2026-12-01T00:00:00Z",
                },
                "relationships": {
                    "base_token": {
                        "data": {"id": "solana_Tok", "type": "token"}
                    },
                },
            }
            for i in range(n_pools)
        ],
        "included": [],
    }


# -- candidate extraction --------------------------------------------------

def test_extract_candidates_exact_match_only_earliest_first():
    candidates = extract_candidates(
        _search_fixture_pages(), name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert [c["mint"] for c in candidates] == [
        JOB_MINT, COPYCAT_A, COPYCAT_B,
    ]
    assert candidates[0]["earliest_pool_created_at"] == "2026-10-27T19:13:28Z"
    assert candidates[1]["earliest_pool_created_at"] == "2026-12-02T18:25:18Z"
    assert candidates[2]["earliest_pool_created_at"] == "2026-12-04T07:47:24Z"
    # The copycat's later pool never displaces its earliest one.
    assert candidates[1]["earliest_pool"] == (
        "PoolBBBB2222222222222222222222222222222222"
    )


def test_extract_candidates_case_sensitive():
    candidates = extract_candidates(
        _search_fixture_pages(), name="dogwifjob", symbol="job",
    )
    assert candidates == []


def test_extract_candidates_ignores_malformed_pages():
    candidates = extract_candidates(
        [None, "nope", {"data": None}, {"data": [{"relationships": {}}]}],
        name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert candidates == []


# -- resolve_originality ----------------------------------------------------

def test_job_is_earliest_among_real_shaped_candidates():
    client = FakeSearchClient(_search_fixture_pages(), complete=True)
    record = resolve_originality(
        client, mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["status"] == "complete"
    assert record["complete"] is True
    assert record["pages_fetched"] == 2
    assert record["candidate_count"] == 3
    assert record["queried_mint_found"] is True
    assert record["is_earliest"] is True
    assert record["earliest_mint"] == JOB_MINT
    assert record["earlier_mint"] is None
    assert len(client.calls) == 1
    assert client.calls[0][0] == "JOB"


def test_earlier_mint_exists_when_job_is_not_earliest():
    pages = _search_fixture_pages()
    # Move the JOB mint's earliest pool later than the copycat's.
    pages[0]["data"][0]["attributes"]["pool_created_at"] = (
        "2026-12-05T00:00:00Z"
    )
    pages[1]["data"][1]["attributes"]["pool_created_at"] = (
        "2026-12-05T00:00:00Z"
    )
    client = FakeSearchClient(pages, complete=True)
    record = resolve_originality(
        client, mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["status"] == "complete"
    assert record["is_earliest"] is False
    assert record["earlier_mint"] == COPYCAT_A
    assert record["earlier_mint_created_at"] == "2026-12-02T18:25:18Z"


def test_incomplete_search_never_claims_an_ordering():
    client = FakeSearchClient(_search_fixture_pages(), complete=False)
    record = resolve_originality(
        client, mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["status"] == "incomplete"
    assert record["complete"] is False
    # Candidates found are recorded as observed pools — but the
    # ordering fields stay unset: no "no earlier mint exists".
    assert record["candidate_count"] == 3
    assert record["is_earliest"] is None
    assert record["earlier_mint"] is None
    assert "page cap" in record["error"]


def test_page_cap_is_passed_through():
    client = FakeSearchClient(_search_fixture_pages(), complete=True)
    resolve_originality(
        client, mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
        max_pages=2,
    )
    assert client.calls[0][3] == 2
    assert SEARCH_POOLS_DEFAULT_MAX_PAGES == 30


def test_no_search_without_name_or_symbol():
    client = FakeSearchClient(_search_fixture_pages())
    assert resolve_originality(
        client, mint=JOB_MINT, name=None, symbol=JOB_SYMBOL,
    ) is None
    assert resolve_originality(
        client, mint=JOB_MINT, name=JOB_NAME, symbol=None,
    ) is None
    assert client.calls == []
    # No client at all: a not_attempted record, never a crash —
    # the service layer maps this to "no search ran" (None).
    record = resolve_originality(
        None, mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["status"] == "not_attempted"
    assert "no same-symbol search ran" in record["error"]


def test_search_failure_degrades_to_failed_not_a_crash():
    class FailingClient:
        def search_pools(self, *args, **kwargs):
            raise RuntimeError("CoinGecko down")

    record = resolve_originality(
        FailingClient(), mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["status"] == "failed"
    assert "CoinGecko down" in record["error"]
    assert record["is_earliest"] is None


def test_mint_not_found_in_candidates_is_recorded():
    client = FakeSearchClient(_search_fixture_pages(), complete=True)
    record = resolve_originality(
        client, mint="UnrelatedMint11111111111111111111111111111",
        name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["status"] == "complete"
    assert record["queried_mint_found"] is False
    assert record["is_earliest"] is None
    assert "not among" in record["error"]


def test_prior_complete_fresh_record_reused_with_zero_calls():
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    prior = {
        "status": "complete",
        "mint": JOB_MINT,
        "name": JOB_NAME,
        "symbol": JOB_SYMBOL,
        "query": JOB_SYMBOL,
        "network": "solana",
        "pages_fetched": 28,
        "complete": True,
        "candidate_mints": [
            {
                "mint": JOB_MINT,
                "name": JOB_NAME,
                "symbol": JOB_SYMBOL,
                "earliest_pool_created_at": "2026-10-27T19:13:28Z",
                "earliest_pool": "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
            },
        ],
        "candidate_count": 1,
        "queried_mint_found": True,
        "is_earliest": True,
        "earlier_mint": None,
        "earlier_mint_created_at": None,
        "earliest_mint": JOB_MINT,
        "earliest_mint_created_at": "2026-10-27T19:13:28Z",
        "error": None,
        "observed_at_utc": now,
        "retrieved_from": None,
    }
    assert validate_completed_originality_record(prior, JOB_MINT) is True
    client = FakeSearchClient(_search_fixture_pages())
    record = resolve_originality(
        client, mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
        prior_record=prior,
    )
    assert record["is_earliest"] is True
    assert record["retrieved_from"] == "prior_investigation_record"
    assert client.calls == []
    assert ORIGINALITY_FRESHNESS_HOURS == 24


def test_stale_prior_record_is_not_reused():
    prior = {
        "status": "complete",
        "mint": JOB_MINT,
        "name": JOB_NAME,
        "symbol": JOB_SYMBOL,
        "query": JOB_SYMBOL,
        "network": "solana",
        "pages_fetched": 28,
        "complete": True,
        "candidate_mints": [],
        "candidate_count": 0,
        "queried_mint_found": True,
        "is_earliest": True,
        "earlier_mint": None,
        "earlier_mint_created_at": None,
        "earliest_mint": JOB_MINT,
        "earliest_mint_created_at": "2026-10-27T19:13:28Z",
        "error": None,
        "observed_at_utc": "2026-12-01T00:00:00Z",
        "retrieved_from": None,
    }
    client = FakeSearchClient(_search_fixture_pages(), complete=True)
    record = resolve_originality(
        client, mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
        prior_record=prior,
    )
    assert len(client.calls) == 1
    assert record["retrieved_from"] == "live_search"


def test_validate_originality_record_shapes():
    good = {
        "status": "incomplete", "mint": JOB_MINT, "candidate_mints": [],
    }
    assert validate_originality_record(good, JOB_MINT) is True
    assert validate_originality_record(good, "OtherMint") is False
    assert validate_originality_record({"status": "complete"}, JOB_MINT) \
        is False
    assert validate_originality_record(
        {"status": "bogus", "mint": JOB_MINT, "candidate_mints": []},
        JOB_MINT,
    ) is False


# -- search_pools client ------------------------------------------------------

def test_search_pools_paginates_to_short_final_page():
    transport = FakeTransport([
        (200, {}, _search_page_body(20)),
        (200, {}, _search_page_body(20)),
        (200, {}, _search_page_body(7)),
    ])
    result = _client(transport).search_pools("JOB")
    assert isinstance(result, SearchPoolsResult)
    assert result.pages_fetched == 3
    assert result.complete is True
    assert result.pool_count == 47
    assert "page=1" in transport.requests[0][1]
    assert "page=3" in transport.requests[2][1]
    assert "query=JOB" in transport.requests[0][1]
    assert "network=solana" in transport.requests[0][1]


def test_search_pools_page_cap_returns_incomplete_not_truncated():
    transport = FakeTransport([
        (200, {}, _search_page_body(20)),
        (200, {}, _search_page_body(20)),
    ])
    result = _client(transport).search_pools("JOB", max_pages=2)
    assert result.pages_fetched == 2
    assert result.complete is False
    assert len(transport.requests) == 2


def test_search_pools_query_is_url_encoded():
    transport = FakeTransport([(200, {}, _search_page_body(0))])
    _client(transport).search_pools("DOG WIF")
    assert "query=DOG%20WIF" in transport.requests[0][1]


def test_search_pools_rejects_empty_query():
    transport = FakeTransport([])
    with pytest.raises(ValueError, match="non-empty search string"):
        _client(transport).search_pools("  ")
    with pytest.raises(ValueError, match="max_pages must be >= 1"):
        _client(transport).search_pools("JOB", max_pages=0)
