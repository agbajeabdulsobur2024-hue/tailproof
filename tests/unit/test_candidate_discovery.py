"""Tests for D-19A candidate discovery (PLAN.md §6, tests A1–A3).

Covered:
- A1: the JOB candidate set re-derived from the saved write-once
  CoinGecko search payload (65 exact-match DogWifJob/JOB mints;
  JOB's pool earliest). The payload lives in the programme lane
  directory, not the repo — the test skips when the evidence file
  is absent, and says so.
- A2: similarity matching distinguishes, not conflates — same name
  + different symbol; similar spelling; copied description/URI;
  shared creator address. Correct match reasons per candidate;
  distinct mints are never merged into one candidate. The JOB vs
  CLuL5fpf pair is REAL (probed 9 Dec 2026: identical description,
  different metadata URI/image, different dev).
- A3: incomplete search never becomes "no copycat" — capped /
  truncated / failed searches record complete: False with the
  boundary, and no "no competing token found" claim is produced.
- Jupiter Token API v2 client: parsing of the real probe fixtures
  (search + batch mint lookup), the 20-result cap flag, retry on
  429, no retry on 400, lookup validation.
- Helius DAS getAsset / getAssetBatch: parsing of the real probe
  fixtures, batch validation, credit-cost basis.
- build_candidate_discovery / discover_candidates: record shape,
  mint_created_at stays None (D-19C(i) owns it), verification
  status mapping, per-source coverage boundaries.

Synthetic fixtures prove the code runs, never the conclusion; the
real-token assertions (A1, JOB vs CLuL5fpf) run against real saved
payloads. No live calls.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tailproof.identity.originality import (
    build_candidate_discovery,
    discover_candidates,
    extract_candidates,
    match_reasons,
)
from tailproof.providers.coingecko.client import SearchPoolsResult
from tailproof.providers.helius.das import (
    DAS_CREDITS_PER_CALL,
    parse_asset,
)
from tailproof.providers.jupiter.client import (
    JupiterTokenClient,
    JupiterTokenError,
    JupiterTokenSearchResult,
    parse_token,
)

FIXTURES = Path(__file__).parent / "fixtures"
EVIDENCE = (
    Path.home()
    / "workspace/tailproof-four-tracks/originality-programme-2026-12-09"
    / "d19a/coingecko_search_pools_JOB_2026-12-09.json"
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_NAME = "DogWifJob"
JOB_SYMBOL = "JOB"
JOB_DEV = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
COPYCAT_A = "CLuL5fpfQds1RrREz5ZVDoM1frETjj5pfeVc55xupump"
COPYCAT_A_DEV = "Dv4jXZWs4CG7TNApPLETGbNtyBnH3qhUaQht1MVEyEhY"
COPYCAT_B = "HieHSqtcEaPRTfXmpY4Gu8t5inkcsHHE8hV5JPmqtAHu"
JOB_DESCRIPTION = "IT'S\nLITERALLY\nJUST A DOG\nWIF A JOB."
JOB_JSON_URI = (
    "https://sumo-ipfs.quicknode-ipfs.com/ipfs/"
    "QmYipKxs7TzPP4NUS5oviSXEwVqDbQ1H3hSXD7BNTGPgda"
)
JOB_IMAGE_URI = (
    "https://sumo-ipfs.quicknode-ipfs.com/ipfs/"
    "Qmc6hJFNBg2aBjoAho7zWyuB2p4GKHqSD95UV8SyWQUobj"
)
COPYCAT_A_JSON_URI = (
    "https://turbo-gateway.com/FePcIm07lwOTaWDmlmcqjQiue6Z8LPTV8o2zaDWZyNA"
    "?ext=json"
)
COPYCAT_A_IMAGE_URI = (
    "https://n5rf7stblpyiu7ongwvh4yihttfff52tswpcopz7npsokvnhpzxq."
    "turbo-gateway.com/b2JfymFb8Ip9zTWqfmEHnMpS91OVnic_P2vk5VWnfm8?ext=png"
)


def _submitted_metadata(**overrides):
    meta = {
        "name": JOB_NAME,
        "symbol": JOB_SYMBOL,
        "description": JOB_DESCRIPTION,
        "json_uri": JOB_JSON_URI,
        "image_uri": JOB_IMAGE_URI,
        "website": "https://dogwifjob.com",
        "twitter": "https://x.com/dogwifjob_sol",
        "telegram": "https://t.me/dogwifjob",
        "dev": JOB_DEV,
        "creators": [],
    }
    meta.update(overrides)
    return meta


def _candidate_metadata(**overrides):
    meta = {
        "name": JOB_NAME,
        "symbol": JOB_SYMBOL,
        "description": None,
        "json_uri": None,
        "image_uri": None,
        "website": None,
        "twitter": None,
        "telegram": None,
        "dev": None,
        "creators": [],
    }
    meta.update(overrides)
    return meta


# -- A1: JOB candidate set re-derived from the saved payload ----------

def test_a1_job_candidate_set_rederivable_from_saved_payload():
    """A1: 65 exact-match DogWifJob/JOB mints, JOB's pool earliest.

    Derives the candidate set from the write-once search payload
    saved by the A1 probe (28 pages, complete, sha256 in the lane
    report) — the Gap 3 INFERRED claim becomes re-derivable.
    The 2026-12-01 copycat flood appears as candidates, not
    verdicts: the record carries no copycat conclusion.
    """
    if not EVIDENCE.exists():
        pytest.skip(
            "A1 evidence payload not present in the lane directory "
            f"({EVIDENCE}); the write-once file is filed with the "
            "D-19A lane report"
        )
    payload = json.loads(EVIDENCE.read_text())
    assert payload["query"] == "JOB"
    assert payload["network"] == "solana"
    assert payload["pages_fetched"] == 28
    assert payload["complete"] is True
    assert payload["pool_count"] == 542
    candidates = extract_candidates(
        payload["pages"], name=JOB_NAME, symbol=JOB_SYMBOL
    )
    assert len(candidates) == 65
    by_mint = {c["mint"]: c for c in candidates}
    assert JOB_MINT in by_mint
    assert by_mint[JOB_MINT]["earliest_pool_created_at"] == (
        "2026-10-27T19:13:28Z"
    )
    assert by_mint[JOB_MINT]["earliest_pool"] == (
        "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
    )
    # No earlier pool in the set: JOB is earliest by pool time.
    assert candidates[0]["mint"] == JOB_MINT
    # The named Gap 3 copycats, with the claimed times.
    assert by_mint[COPYCAT_A]["earliest_pool_created_at"] == (
        "2026-12-02T18:25:18Z"
    )
    assert by_mint[COPYCAT_B]["earliest_pool_created_at"] == (
        "2026-12-04T07:47:24Z"
    )
    # The 2026-12-01 flood: later candidates exist in bulk.
    flood = [
        c for c in candidates
        if c["earliest_pool_created_at"].startswith("2026-12-01")
    ]
    assert len(flood) >= 10
    # Every candidate is a distinct mint; none is merged.
    assert len(by_mint) == len(candidates)


# -- A2: similarity matching distinguishes, not conflates -------------

def test_a2_same_name_different_symbol_gets_own_reason():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(symbol="DOGWIFJOB"),
    )
    assert reasons == ["same_name_diff_symbol"]


def test_a2_same_symbol_different_name_gets_own_reason():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(name="SomeOtherJob"),
    )
    assert reasons == ["same_symbol_diff_name"]


def test_a2_similar_spelling_name_and_symbol():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(name="DogWifJobs", symbol="JOBS"),
    )
    assert "similar_name" in reasons
    assert "similar_symbol" in reasons
    assert "exact_name_symbol" not in reasons


def test_a2_case_only_difference_is_similar_not_exact():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(name="dogwifjob", symbol="job"),
    )
    assert "similar_name" in reasons
    assert "similar_symbol" in reasons
    assert "exact_name_symbol" not in reasons


def test_a2_dissimilar_name_and_symbol_get_no_name_reason():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(name="Jobcoin", symbol="JUP"),
    )
    assert "similar_name" not in reasons
    assert "similar_symbol" not in reasons
    assert "exact_name_symbol" not in reasons
    assert "same_name_diff_symbol" not in reasons
    assert "same_symbol_diff_name" not in reasons


def test_a2_copied_description_and_uri_are_separate_reasons():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(
            name="TotallyDifferent", symbol="DIFF",
            description=JOB_DESCRIPTION,
            json_uri=JOB_JSON_URI,
            image_uri=JOB_IMAGE_URI,
        ),
    )
    assert reasons == [
        "same_description", "same_metadata_uri", "same_image",
    ]


def test_a2_shared_creator_address():
    reasons = match_reasons(
        _submitted_metadata(creators=[JOB_DEV]),
        _candidate_metadata(
            name="TotallyDifferent", symbol="DIFF",
            creators=[JOB_DEV],
        ),
    )
    assert reasons == ["shared_creator"]


def test_a2_shared_dev_address():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(
            name="TotallyDifferent", symbol="DIFF", dev=JOB_DEV,
        ),
    )
    assert reasons == ["shared_dev"]


def test_a2_real_job_vs_clul5fpf_copied_description_not_uri():
    """REAL pair (probed 9 Dec 2026): CLuL5fpf copies JOB's
    description verbatim, but its metadata URI, image URI, and
    dev address all differ. The reasons must say exactly that —
    same_description, and NOT same_metadata_uri / same_image /
    shared_dev."""
    submitted = _submitted_metadata()
    candidate = _candidate_metadata(
        description=JOB_DESCRIPTION,
        json_uri=COPYCAT_A_JSON_URI,
        image_uri=COPYCAT_A_IMAGE_URI,
        dev=COPYCAT_A_DEV,
    )
    reasons = match_reasons(submitted, candidate)
    assert reasons == ["exact_name_symbol", "same_description"]


def test_a2_same_website_and_socials():
    reasons = match_reasons(
        _submitted_metadata(),
        _candidate_metadata(
            name="TotallyDifferent", symbol="DIFF",
            website="https://dogwifjob.com",
            twitter="https://x.com/dogwifjob_sol",
            telegram="https://t.me/dogwifjob",
        ),
    )
    assert reasons == ["same_website", "same_twitter", "same_telegram"]


def test_a2_distinct_mints_never_merged():
    """Two mints sharing every matchable field stay two candidates."""
    record = build_candidate_discovery(
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
        submitted_metadata=_submitted_metadata(),
        coingecko_candidates=[
            {
                "mint": JOB_MINT,
                "earliest_pool_created_at": "2026-10-27T19:13:28Z",
                "earliest_pool": "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
            },
            {
                "mint": COPYCAT_A,
                "earliest_pool_created_at": "2026-12-02T18:25:18Z",
                "earliest_pool": "izTfDyprKy4csG3K4b7dFGs9ALnLEUxtMkc8yrffvzB",
            },
        ],
        coingecko_status={
            "status": "complete", "complete": True, "pages_fetched": 1,
        },
        jupiter_tokens=[
            {
                "mint": JOB_MINT, "name": JOB_NAME, "symbol": JOB_SYMBOL,
                "website": "https://dogwifjob.com",
                "twitter": "https://x.com/dogwifjob_sol",
                "telegram": "https://t.me/dogwifjob",
                "dev": JOB_DEV, "launchpad": "pump.fun",
                "created_at": "2026-10-27T19:13:28Z",
                "is_verified": True,
            },
            {
                "mint": COPYCAT_A, "name": JOB_NAME, "symbol": JOB_SYMBOL,
                "website": None, "twitter": None, "telegram": None,
                "dev": COPYCAT_A_DEV, "launchpad": "pump.fun",
                "created_at": "2026-12-02T18:25:18Z",
                "is_verified": None,
            },
        ],
        jupiter_status={
            "status": "ok", "query": "JOB", "returned_count": 2,
            "may_be_capped": False, "skipped": 0,
        },
        das_assets={
            JOB_MINT: {
                "mint": JOB_MINT, "name": JOB_NAME, "symbol": JOB_SYMBOL,
                "description": JOB_DESCRIPTION,
                "json_uri": JOB_JSON_URI, "image_uri": JOB_IMAGE_URI,
                "website": "https://dogwifjob.com",
                "creators": [], "mutable": True,
                "interface": "FungibleToken",
                "token_program": "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
            },
            COPYCAT_A: {
                "mint": COPYCAT_A, "name": JOB_NAME, "symbol": JOB_SYMBOL,
                "description": JOB_DESCRIPTION,
                "json_uri": COPYCAT_A_JSON_URI,
                "image_uri": COPYCAT_A_IMAGE_URI,
                "website": None,
                "creators": [], "mutable": True,
                "interface": "FungibleToken",
                "token_program": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            },
        },
        das_status={
            "status": "ok", "enriched_count": 2, "calls_made": 1,
            "credits_estimated": 10,
        },
    )
    assert record["complete"] is True
    assert record["status"] == "complete"
    assert record["candidate_count"] == 2
    assert len(record["candidates"]) == 2
    by_mint = {c["mint"]: c for c in record["candidates"]}
    job = by_mint[JOB_MINT]
    copycat = by_mint[COPYCAT_A]
    assert job["match_reasons"] == [
        "exact_name_symbol", "same_description", "same_metadata_uri",
        "same_image", "same_website", "same_twitter", "same_telegram",
        "shared_dev",
    ]
    assert copycat["match_reasons"] == [
        "exact_name_symbol", "same_description",
    ]
    # Pool chronology, never mint chronology.
    assert job["pool_created_at"] == "2026-10-27T19:13:28Z"
    assert copycat["pool_created_at"] == "2026-12-02T18:25:18Z"
    assert job["mint_created_at"] is None
    assert copycat["mint_created_at"] is None
    # Verification status comes from Jupiter, verbatim.
    assert job["verification_status"] == "verified"
    assert copycat["verification_status"] is None
    # Sources are recorded per candidate.
    assert job["sources"] == ["coingecko", "jupiter", "das"]
    assert copycat["sources"] == ["coingecko", "jupiter", "das"]
    # DAS credit spend is recorded on the record.
    assert record["sources"]["das"]["credits_estimated"] == 10


def test_a2_mint_created_at_always_null():
    record = build_candidate_discovery(
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
        submitted_metadata=_submitted_metadata(),
        coingecko_candidates=[
            {
                "mint": JOB_MINT,
                "earliest_pool_created_at": "2026-10-27T19:13:28Z",
                "earliest_pool": "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
            },
        ],
        coingecko_status={
            "status": "complete", "complete": True, "pages_fetched": 1,
        },
        jupiter_tokens=[],
        jupiter_status={
            "status": "ok", "query": "JOB", "returned_count": 0,
            "may_be_capped": False, "skipped": 0,
        },
        das_assets={},
        das_status={
            "status": "ok", "enriched_count": 0, "calls_made": 1,
            "credits_estimated": 10,
        },
    )
    assert all(
        c["mint_created_at"] is None for c in record["candidates"]
    )


# -- A3: incomplete search never becomes "no copycat" -----------------

class _FakeCoinGecko:
    def __init__(self, *, pages, complete):
        self._pages = pages
        self._complete = complete

    def search_pools(self, query, **kw):
        return SearchPoolsResult(
            query=query, pages=self._pages,
            pages_fetched=len(self._pages), complete=self._complete,
        )


class _FailingCoinGecko:
    def search_pools(self, query, **kw):
        raise RuntimeError("provider down")


class _FakeJupiterTokens:
    def __init__(self, tokens):
        self._tokens = tokens

    def search(self, query):
        return JupiterTokenSearchResult(
            query=query, tokens=self._tokens,
            searched_at_utc="2026-12-09T00:00:00Z",
        )


class _FailingJupiterTokens:
    def search(self, query):
        raise JupiterTokenError("Jupiter token API HTTP 429")


class _FakeDas:
    def __init__(self, assets):
        self._assets = assets
        self.calls_made = 0

    def get_asset_batch(self, mints):
        self.calls_made += 1
        return [self._assets[m] for m in mints if m in self._assets]


def _cg_page(mint, created_at):
    return {
        "data": [{
            "id": f"solana_Pool{mint[:8]}",
            "type": "pool",
            "attributes": {
                "address": f"Pool{mint[:8]}",
                "pool_created_at": created_at,
            },
            "relationships": {
                "base_token": {
                    "data": {"id": f"solana_{mint}", "type": "token"}
                },
            },
        }],
        "included": [{
            "id": f"solana_{mint}",
            "type": "token",
            "attributes": {
                "address": mint, "name": JOB_NAME, "symbol": JOB_SYMBOL,
            },
        }],
    }


def test_a3_capped_coingecko_search_is_incomplete_with_boundary():
    record = discover_candidates(
        _FakeCoinGecko(
            pages=[_cg_page(JOB_MINT, "2026-10-27T19:13:28Z")],
            complete=False,
        ),
        _FakeJupiterTokens([]),
        _FakeDas({}),
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["complete"] is False
    assert record["status"] == "incomplete"
    assert record["candidate_count"] == 1
    # The candidate found is still recorded — as an observed
    # candidate, never as an ordering.
    assert record["candidates"][0]["mint"] == JOB_MINT
    assert "CoinGecko search incomplete" in (
        "; ".join(record["coverage_boundaries"])
    )
    # No "no competing token found" claim anywhere in the record.
    blob = json.dumps(record)
    assert "no competing token found" not in blob
    assert "no copycat" not in blob.lower()


def test_a3_failed_coingecko_search_is_incomplete():
    record = discover_candidates(
        _FailingCoinGecko(),
        _FakeJupiterTokens([]),
        _FakeDas({}),
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["complete"] is False
    assert record["status"] == "incomplete"
    assert record["candidate_count"] == 0
    blob = json.dumps(record)
    assert "no competing token found" not in blob


def test_a3_failed_jupiter_search_is_incomplete():
    record = discover_candidates(
        _FakeCoinGecko(
            pages=[_cg_page(JOB_MINT, "2026-10-27T19:13:28Z")],
            complete=True,
        ),
        _FailingJupiterTokens(),
        _FakeDas({}),
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["complete"] is False
    assert "Jupiter search did not run" in (
        "; ".join(record["coverage_boundaries"])
    )
    blob = json.dumps(record)
    assert "no competing token found" not in blob


def test_a3_jupiter_cap_makes_record_incomplete():
    """A Jupiter name search returning exactly 20 results may be
    truncated: the record states complete: False with the cap
    boundary, even when CoinGecko completed."""
    tokens = []
    for i in range(20):
        tokens.append({
            "mint": f"Mint{i:02d}AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            "name": JOB_NAME, "symbol": JOB_SYMBOL,
            "is_verified": None,
        })
    record = discover_candidates(
        _FakeCoinGecko(
            pages=[_cg_page(JOB_MINT, "2026-10-27T19:13:28Z")],
            complete=True,
        ),
        _FakeJupiterTokens(tokens),
        _FakeDas({}),
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["complete"] is False
    assert any(
        "20-result default cap" in b
        for b in record["coverage_boundaries"]
    )


def test_a3_complete_search_when_all_sources_clean():
    record = discover_candidates(
        _FakeCoinGecko(
            pages=[_cg_page(JOB_MINT, "2026-10-27T19:13:28Z")],
            complete=True,
        ),
        _FakeJupiterTokens([]),
        _FakeDas({}),
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
    )
    assert record["complete"] is True
    assert record["status"] == "complete"
    assert record["coverage_boundaries"] == []


def test_a3_no_name_or_symbol_runs_no_discovery():
    assert discover_candidates(
        _FakeCoinGecko(pages=[], complete=True),
        _FakeJupiterTokens([]),
        _FakeDas({}),
        mint=JOB_MINT, name=None, symbol=JOB_SYMBOL,
    ) is None


# -- Jupiter Token API client ------------------------------------------

def test_jupiter_parse_real_search_fixture():
    body = json.loads(
        (FIXTURES / "jupiter" / "jupiter_token_search_JOB_2026-12-09.json")
        .read_text()
    )
    assert isinstance(body, list) and len(body) == 20
    tokens = [parse_token(item) for item in body]
    job = tokens[0]
    assert job.mint == JOB_MINT
    assert job.name == JOB_NAME
    assert job.symbol == JOB_SYMBOL
    assert job.is_verified is True
    assert job.dev == JOB_DEV
    assert job.launchpad == "pump.fun"
    assert job.created_at == "2026-10-27T19:13:28Z"
    assert job.website == "https://dogwifjob.com"
    assert job.token_program == (
        "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
    )
    # A later same-symbol token in the same response, unverified.
    jobcoin = next(t for t in tokens if t.symbol == "JOB" and t.mint != JOB_MINT)
    assert jobcoin.is_verified is None


def test_jupiter_parse_real_lookup_fixture():
    body = json.loads(
        (FIXTURES / "jupiter"
         / "jupiter_token_lookup_JOB_CLuL5fpf_2026-12-09.json").read_text()
    )
    tokens = [parse_token(item) for item in body]
    assert len(tokens) == 2
    by_mint = {t.mint: t for t in tokens}
    assert by_mint[COPYCAT_A].dev == COPYCAT_A_DEV
    assert by_mint[COPYCAT_A].created_at == "2026-12-02T18:25:18Z"
    assert by_mint[COPYCAT_A].is_verified is None


def test_jupiter_parse_token_requires_mint():
    with pytest.raises(JupiterTokenError):
        parse_token({"name": "NoMint", "symbol": "NOMINT"})


class _ScriptedTransport:
    def __init__(self, script):
        self._script = list(script)
        self.calls = []

    def request(self, method, path):
        self.calls.append((method, path))
        status, headers, body = self._script.pop(0)
        return status, headers, body


def test_jupiter_search_may_be_capped_at_twenty():
    transport = _ScriptedTransport([
        (200, {}, [{"id": f"Mint{i:02d}", "name": "N", "symbol": "S"}
                   for i in range(20)]),
    ])
    client = JupiterTokenClient(
        transport, min_interval_s=0, sleep=lambda s: None,
    )
    result = client.search("JOB")
    assert result.returned_count == 20
    assert result.may_be_capped is True
    assert result.skipped == 0


def test_jupiter_search_retries_429_then_succeeds():
    transport = _ScriptedTransport([
        (429, {"Retry-After": "0"}, {"error": "rate limited"}),
        (200, {}, [{"id": JOB_MINT, "name": JOB_NAME, "symbol": JOB_SYMBOL}]),
    ])
    client = JupiterTokenClient(
        transport, min_interval_s=0, sleep=lambda s: None,
    )
    result = client.search("JOB")
    assert result.returned_count == 1
    assert result.tokens[0].mint == JOB_MINT
    assert len(transport.calls) == 2


def test_jupiter_search_does_not_retry_400():
    transport = _ScriptedTransport([
        (400, {}, {"error": "bad query"}),
    ])
    client = JupiterTokenClient(
        transport, min_interval_s=0, sleep=lambda s: None,
    )
    with pytest.raises(JupiterTokenError):
        client.search("JOB")
    assert len(transport.calls) == 1


def test_jupiter_lookup_rejects_empty_and_over_100():
    client = JupiterTokenClient(
        _ScriptedTransport([]), min_interval_s=0, sleep=lambda s: None,
    )
    with pytest.raises(JupiterTokenError):
        client.lookup([])
    with pytest.raises(JupiterTokenError):
        client.lookup([f"Mint{i}" for i in range(101)])


def test_jupiter_search_rejects_empty_query():
    client = JupiterTokenClient(
        _ScriptedTransport([]), min_interval_s=0, sleep=lambda s: None,
    )
    with pytest.raises(JupiterTokenError):
        client.search("  ")


# -- Helius DAS getAsset / getAssetBatch -------------------------------

def test_das_parse_real_get_asset_fixture():
    result = json.loads(
        (FIXTURES / "das_get_asset_JOB_2026-12-09.json").read_text()
    )
    asset = parse_asset(result)
    assert asset.mint == JOB_MINT
    assert asset.name == JOB_NAME
    assert asset.symbol == JOB_SYMBOL
    assert asset.description == JOB_DESCRIPTION
    assert asset.json_uri == JOB_JSON_URI
    assert asset.image_uri == JOB_IMAGE_URI
    assert asset.website == "https://dogwifjob.com"
    assert asset.creators == []
    assert asset.mutable is True
    assert asset.interface == "FungibleToken"
    assert asset.token_program == (
        "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
    )


def test_das_parse_real_batch_fixture_copied_description():
    results = json.loads(
        (FIXTURES / "das_get_asset_batch_JOB_CLuL5fpf_2026-12-09.json")
        .read_text()
    )
    assets = {a.mint: a for a in (parse_asset(r) for r in results)}
    assert len(assets) == 2
    assert assets[COPYCAT_A].description == JOB_DESCRIPTION
    assert assets[COPYCAT_A].json_uri == COPYCAT_A_JSON_URI
    assert assets[COPYCAT_A].image_uri == COPYCAT_A_IMAGE_URI
    assert assets[COPYCAT_A].json_uri != JOB_JSON_URI
    assert assets[COPYCAT_A].image_uri != JOB_IMAGE_URI


def test_das_parse_asset_requires_mint():
    with pytest.raises(Exception):
        parse_asset({"content": {"metadata": {"name": "NoMint"}}})


def test_das_credit_cost_basis_is_ten_per_call():
    assert DAS_CREDITS_PER_CALL == 10


# -- build_candidate_discovery boundaries ------------------------------

def test_discovery_jupiter_only_candidate_has_no_pool_time():
    record = build_candidate_discovery(
        mint=JOB_MINT, name=JOB_NAME, symbol=JOB_SYMBOL,
        submitted_metadata=_submitted_metadata(),
        coingecko_candidates=[],
        coingecko_status={
            "status": "complete", "complete": True, "pages_fetched": 0,
        },
        jupiter_tokens=[{
            "mint": "JupiterOnlyMint11111111111111111111111111",
            "name": JOB_NAME, "symbol": JOB_SYMBOL,
            "created_at": "2026-12-03T00:00:00Z", "is_verified": False,
        }],
        jupiter_status={
            "status": "ok", "query": "JOB", "returned_count": 1,
            "may_be_capped": False, "skipped": 0,
        },
        das_assets={},
        das_status={
            "status": "ok", "enriched_count": 0, "calls_made": 1,
            "credits_estimated": 10,
        },
    )
    assert record["complete"] is True
    assert record["candidate_count"] == 1
    candidate = record["candidates"][0]
    assert candidate["pool_created_at"] is None
    assert candidate["mint_created_at"] is None
    assert candidate["jupiter_created_at"] == "2026-12-03T00:00:00Z"
    assert candidate["verification_status"] == "unverified"
    assert candidate["sources"] == ["jupiter"]
