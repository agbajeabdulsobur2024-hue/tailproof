"""Tests for the Track A product components that landed during this
milestone (Track B verification) — SYNTHETIC fixtures + mocked
transports only. These prove the new code runs; they are NOT
historical validation.

Covered:

- ``CoinGeckoClient.get_token`` / ``get_token_pools`` (pagination,
  base/quote-side split, no silent truncation, missing responses);
- ``identity.resolve.resolve_token`` (identity is the mint, name /
  symbol are metadata only, quote-side pools displayed but never
  treated as the token's pools, out-of-scope pools identified with
  an explicit reason, failed lookups recorded not zeroed);
- ``market.summarize_pool_market`` (windowed volume, CURRENT-labelled
  state, reserve warning, missing data never zero);
- D-18 boundary-Trade stamping in ``measure_boundary_liquidity``
  (saved with the measurement, round-trips through the gate's
  reader, absent when the transaction carries no integer slot).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tailproof.experiments.eligibility import (
    BoundaryTrade,
    admit_observations,
)
from tailproof.identity.lineage import Confidence
from tailproof.identity.resolve import (
    DiscoveredPool,
    is_measurable_candidate,
    program_label,
    resolve_token,
)
from tailproof.liquidity.route_c import (
    WSOL_MINT,
    measure_boundary_liquidity,
)
from tailproof.market import summarize_pool_market
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.client import (
    CoinGeckoClient,
    Trade,
    parse_token_pool,
)
from tailproof.providers.coingecko.errors import (
    CoinGeckoError,
    MissingDataError,
    NotFoundError,
    TruncatedError,
)

WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
ACT_MINT = "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
ACT_POOL = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


# -- shared fakes ----------------------------------------------------------

class FakeTransport:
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
    return CoinGeckoClient(transport,
                           accounting=kw.pop("accounting", None)
                           or RequestAccounting(), **kw)


def _pool_item(address, *, dex, base, quote, created="2026-10-27T19:13:28Z"):
    return {
        "id": f"solana_{address}",
        "attributes": {
            "address": address,
            "name": f"{base[:4]} / SOL",
            "pool_created_at": created,
            "fdv_usd": "100000",
            "reserve_in_usd": "50000",
            "base_token_price_usd": "0.001",
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{base}"}},
            "quote_token": {"data": {"id": f"solana_{quote}"}},
            "dex": {"data": {"id": dex}},
        },
    }


def _pools_page(items):
    return {"data": items}


def _trade(i, *, volume="10.00", tx=None):
    return {
        "id": f"trade-{i}",
        "attributes": {
            "tx_hash": tx or f"sig{i:04d}",
            "block_timestamp": "2026-10-28T19:12:04Z",
            "kind": "buy",
            "volume_in_usd": volume,
            "from_token_address": WSOL,
            "to_token_address": JOB_MINT,
            "from_token_amount": "0.1",
            "to_token_amount": "100",
            "price_from_in_usd": "100.0",
            "price_to_in_usd": "0.001",
        },
    }


# -- get_token / get_token_pools --------------------------------------------

def test_get_token_returns_attributes():
    client = _client(FakeTransport([
        (200, {}, {"data": {"attributes": {
            "name": "JOB", "symbol": "JOB", "decimals": 6,
            "launchpad_details": {"completed": False}}}}),
    ]))
    attrs = client.get_token("solana", JOB_MINT)
    assert attrs["name"] == "JOB"
    assert attrs["decimals"] == 6


def test_get_token_without_attributes_is_missing_data():
    client = _client(FakeTransport([(200, {}, {"data": None})]))
    with pytest.raises(MissingDataError):
        client.get_token("solana", JOB_MINT)


def test_get_token_404_is_not_found():
    client = _client(FakeTransport([(404, {}, {"error": "not found"})]))
    with pytest.raises(NotFoundError):
        client.get_token("solana", JOB_MINT)


def test_parse_token_pool_splits_base_and_quote_side():
    item = _pool_item(JOB_POOL, dex="pumpswap", base=JOB_MINT, quote=WSOL)
    pool = parse_token_pool(item, JOB_MINT)
    assert pool.address == JOB_POOL
    assert pool.dex == "pumpswap"
    assert pool.is_base_side is True
    assert pool.quote_is_wsol is True
    # The same pool seen from the quote token's side is NOT base-side.
    quote_side = parse_token_pool(item, WSOL)
    assert quote_side.is_base_side is False


def test_get_token_pools_single_short_page():
    client = _client(FakeTransport([
        (200, {}, _pools_page([
            _pool_item(JOB_POOL, dex="pumpswap", base=JOB_MINT, quote=WSOL),
            _pool_item(ACT_POOL, dex="raydium", base=JOB_MINT, quote=WSOL),
        ])),
    ]))
    result = client.get_token_pools(JOB_MINT)
    assert result.complete is True
    assert result.pages_fetched == 1
    assert [p.address for p in result.pools] == [JOB_POOL, ACT_POOL]
    assert len(result.base_side_pools) == 2


def test_get_token_pools_paginates_to_short_final_page():
    full = [_pool_item(f"pool{i:02d}", dex="pumpswap",
                       base=JOB_MINT, quote=WSOL) for i in range(20)]
    short = [_pool_item("pool-last", dex="raydium",
                        base=JOB_MINT, quote=WSOL)]
    client = _client(FakeTransport([
        (200, {}, _pools_page(full)),
        (200, {}, _pools_page(short)),
    ]))
    result = client.get_token_pools(JOB_MINT)
    assert result.pages_fetched == 2
    assert len(result.pools) == 21
    assert result.complete is True
    assert result.pools[-1].address == "pool-last"


def test_get_token_pools_exact_multiple_of_20_fetches_one_more_page():
    # 20 pools, then an empty page: the fetch ends complete, never
    # by assuming the full page was the last one.
    full = [_pool_item(f"pool{i:02d}", dex="pumpswap",
                       base=JOB_MINT, quote=WSOL) for i in range(20)]
    client = _client(FakeTransport([
        (200, {}, _pools_page(full)),
        (200, {}, _pools_page([])),
    ]))
    result = client.get_token_pools(JOB_MINT)
    assert len(result.pools) == 20
    assert result.complete is True
    assert result.pages_fetched == 2


def test_get_token_pools_page_cap_with_full_page_raises_truncated():
    full = [_pool_item(f"pool{i:02d}", dex="pumpswap",
                       base=JOB_MINT, quote=WSOL) for i in range(20)]
    client = _client(FakeTransport([(200, {}, _pools_page(full))]))
    with pytest.raises(TruncatedError, match="max_pages=1"):
        client.get_token_pools(JOB_MINT, max_pages=1)
    # ... while a cap hit on a short final page is complete.
    client2 = _client(FakeTransport([
        (200, {}, _pools_page([_pool_item(JOB_POOL, dex="pumpswap",
                                          base=JOB_MINT, quote=WSOL)])),
    ]))
    assert client2.get_token_pools(JOB_MINT, max_pages=1).complete is True


def test_get_token_pools_empty_result_is_empty_not_an_error():
    client = _client(FakeTransport([(200, {}, _pools_page([]))]))
    result = client.get_token_pools(JOB_MINT)
    assert result.pools == []
    assert result.complete is True


def test_get_token_pools_missing_data_field_is_missing_data():
    client = _client(FakeTransport([(200, {}, {"meta": {}})]))
    with pytest.raises(MissingDataError, match="no 'data'"):
        client.get_token_pools(JOB_MINT)


def test_get_token_pools_rejects_empty_mint():
    client = _client(FakeTransport([]))
    with pytest.raises(ValueError, match="non-empty token address"):
        client.get_token_pools("   ")


def test_get_token_pools_keeps_quote_side_pools_visible():
    # A pool where the mint is the quote token (JOB as quote of a
    # pump.fun pool for another mint) is returned and listed as
    # quote-side — visible, never silently dropped, never treated
    # as the token's own pool.
    other_mint = "OtherMint111111111111111111111111111111111"
    client = _client(FakeTransport([
        (200, {}, _pools_page([
            _pool_item(JOB_POOL, dex="pumpswap", base=JOB_MINT, quote=WSOL),
            _pool_item("quote-pool", dex="pump-fun", base=other_mint,
                       quote=JOB_MINT),
        ])),
    ]))
    result = client.get_token_pools(JOB_MINT)
    assert len(result.pools) == 2
    assert len(result.base_side_pools) == 1
    assert len(result.quote_side_pools) == 1
    assert result.quote_side_pools[0].address == "quote-pool"


# -- identity resolution -----------------------------------------------------

class _StubResolveClient:
    """Stub for resolve_token: scripted get_token / get_token_pools."""

    def __init__(self, *, token_attrs=None, token_error=None,
                 pools=None, pools_error=None):
        self._token_attrs = token_attrs
        self._token_error = token_error
        self._pools = pools
        self._pools_error = pools_error

    def get_token(self, network, mint):
        if self._token_error is not None:
            raise self._token_error
        return self._token_attrs or {}

    def get_token_pools(self, mint, **kw):
        if self._pools_error is not None:
            raise self._pools_error
        from tailproof.providers.coingecko.client import TokenPoolsResult
        return TokenPoolsResult(mint=mint, pools=self._pools or [],
                                pages_fetched=1, complete=True)


def _token_pool(address, *, dex, base, quote):
    from tailproof.providers.coingecko.client import TokenPool
    return TokenPool(address=address, name=f"{base[:4]} / SOL", dex=dex,
                     base_token_address=base, quote_token_address=quote,
                     pool_created_at="2026-10-27T19:13:28Z",
                     queried_mint=JOB_MINT)


def _mixed_pools():
    return [
        _token_pool(JOB_POOL, dex="pumpswap", base=JOB_MINT, quote=WSOL),
        _token_pool(ACT_POOL, dex="raydium", base=JOB_MINT, quote=WSOL),
        _token_pool("bonding-pool", dex="pump-fun", base=JOB_MINT,
                    quote=WSOL),
        _token_pool("meteora-pool", dex="meteora", base=JOB_MINT,
                    quote=USDC),
        _token_pool("quote-pool", dex="pump-fun", base=ACT_MINT,
                    quote=JOB_MINT),
    ]


def test_resolve_token_mixed_pools_confidence_medium_and_candidates():
    """CoinGecko gives pool_created_at but no creation signature, so
    a resolver-built record is at most MEDIUM — never HIGH."""
    client = _StubResolveClient(
        token_attrs={"name": "JOB", "symbol": "JOB", "decimals": 6,
                     "launchpad_details": {"completed": False}},
        pools=_mixed_pools())
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.name == "JOB"
    assert resolution.confidence is Confidence.MEDIUM
    assert len(resolution.pools) == 5  # every discovered pool displayed
    assert len(resolution.base_side_pools) == 4
    assert len(resolution.quote_side_pools) == 1
    # Only base-side PumpSwap / Raydium SOL-quote pools are candidates.
    assert {p.address for p in resolution.measurable_candidates} == {
        JOB_POOL, ACT_POOL}
    # The record's pools are the base-side pools only.
    assert resolution.record.all_pool_addresses() == [
        JOB_POOL, ACT_POOL, "bonding-pool", "meteora-pool"]
    # Launchpad details are a hint only, never lineage proof.
    assert resolution.launchpad_hint == {"completed": False}
    # F3: the stub's base-side bonding pool is dex "pump-fun", so
    # the lineage note carries the decided "not applicable" wording
    # for a Pump.fun launch — not UNKNOWN.
    assert resolution.launchpad_note == (
        "LaunchLab: Not applicable — launched on Pump.fun."
    )


def test_resolve_token_out_of_scope_pools_carry_explicit_reasons():
    client = _StubResolveClient(pools=_mixed_pools())
    resolution = resolve_token(JOB_MINT, client)
    by_address = {p.address: p for p in resolution.pools}
    assert by_address["bonding-pool"].not_measured_reason is not None
    assert "outside the D-19" in by_address["bonding-pool"].not_measured_reason
    assert "outside the D-19" in by_address["meteora-pool"].not_measured_reason
    assert "quote asset" in by_address["quote-pool"].not_measured_reason
    assert by_address[JOB_POOL].not_measured_reason is None
    assert by_address[ACT_POOL].not_measured_reason is None


def test_program_label_raydium_says_version_not_established():
    assert "NOT ESTABLISHED" in program_label("raydium")
    assert program_label("pumpswap") == "pumpswap"
    assert program_label("pump-fun") == "pump.fun bonding curve"
    assert program_label(None) == "unknown dex"
    assert program_label("some-new-dex") == "some-new-dex"


def test_is_measurable_candidate_requires_base_side_and_sol_quote():
    base = DiscoveredPool(address=JOB_POOL, name=None, dex="pumpswap",
                          base_token_address=JOB_MINT,
                          quote_token_address=WSOL,
                          pool_created_at="2026-10-27T19:13:28Z",
                          queried_mint=JOB_MINT)
    assert is_measurable_candidate(base) is True
    assert is_measurable_candidate(DiscoveredPool(
        address="x", name=None, dex="pumpswap",
        base_token_address=JOB_MINT, quote_token_address=USDC,
        pool_created_at=None, queried_mint=JOB_MINT)) is False
    assert is_measurable_candidate(DiscoveredPool(
        address="x", name=None, dex="meteora",
        base_token_address=JOB_MINT, quote_token_address=WSOL,
        pool_created_at=None, queried_mint=JOB_MINT)) is False


def test_resolve_token_failed_token_lookup_keeps_pool_discovery():
    """Name/symbol are metadata, not identity: a failed token lookup
    does not discard a successful pool discovery."""
    client = _StubResolveClient(
        token_error=MissingDataError("token endpoint returned no attributes"),
        pools=_mixed_pools())
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.name is None
    assert resolution.token_lookup_error is not None
    assert "token lookup failed" in resolution.token_lookup_error
    assert len(resolution.pools) == 5
    assert resolution.confidence is Confidence.MEDIUM


def test_resolve_token_failed_pool_discovery_is_unresolved_not_empty():
    """A failed pool lookup is recorded as an error — never as
    "no pools exist" — and the record is UNRESOLVED."""
    client = _StubResolveClient(
        token_attrs={"name": "JOB", "symbol": "JOB", "decimals": 6},
        pools_error=CoinGeckoError("boom"))
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.pools == []
    assert resolution.pools_error is not None
    assert resolution.pools_complete is False
    assert resolution.confidence is Confidence.UNRESOLVED


def test_resolve_token_truncated_pool_list_is_incomplete_and_unresolved():
    client = _StubResolveClient(pools_error=TruncatedError("capped"))
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.pools_complete is False
    assert resolution.pools_error is not None
    assert "Pool discovery failed" in resolution.pools_error
    assert resolution.confidence is Confidence.UNRESOLVED


def test_resolve_token_no_pools_is_unresolved():
    client = _StubResolveClient(
        token_attrs={"name": "JOB", "symbol": "JOB", "decimals": 6},
        pools=[])
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.confidence is Confidence.UNRESOLVED
    assert resolution.pools == []


def test_resolve_token_rejects_empty_mint():
    with pytest.raises(ValueError, match="non-empty token address"):
        resolve_token("  ", _StubResolveClient())


# -- market summary -----------------------------------------------------------

class _StubMarketClient:
    def __init__(self, *, trades=None, trades_error=None, pool_attrs=None,
                 pool_error=None):
        self._trades = trades
        self._trades_error = trades_error
        self._pool_attrs = pool_attrs
        self._pool_error = pool_error

    def trades_range(self, pool, from_iso, to_iso, **kw):
        if self._trades_error is not None:
            raise self._trades_error
        return self._trades

    def get_pool(self, network, pool):
        if self._pool_error is not None:
            raise self._pool_error
        return self._pool_attrs or {}


def _trades_result(*, volumes=("1234.50",), complete=True,
                   quality="ok", skipped=0, total=None,
                   timestamps=None):
    """A TradesResult whose rows carry the volumes (the summary
    recomputes volume from the rows — it never trusts the client's
    total_volume_usd). ``total`` overrides the client total to test
    that the summary uses the row sum, not the client aggregate."""
    from tailproof.providers.coingecko.client import (
        TradesResult,
        parse_trade,
    )
    trades = []
    for i, volume in enumerate(volumes):
        item = _trade(i, volume=volume)
        if timestamps is not None:
            item["attributes"]["block_timestamp"] = timestamps[i]
        trades.append(parse_trade(item))
    row_sum = sum((t.volume_in_usd or Decimal("0") for t in trades),
                  Decimal("0"))
    return TradesResult(pool=JOB_POOL, from_iso="2026-10-27T19:13",
                        to_iso="2026-10-28T19:13", trades=trades,
                        pages_fetched=1,
                        total_volume_usd=(
                            Decimal(total) if total is not None else row_sum),
                        data_quality=quality,
                        skipped_missing_volume=skipped,
                        complete=complete)


def test_market_summary_success_labels_current_state():
    client = _StubMarketClient(
        trades=_trades_result(),
        pool_attrs={"base_token_price_usd": "0.001",
                    "fdv_usd": "100000", "reserve_in_usd": "50000"})
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    assert summary.trade_count == 1  # one in-window trade row
    assert summary.volume_usd == Decimal("1234.50")
    assert summary.volume_complete is True
    assert summary.current_price_usd == "0.001"
    assert summary.current_fdv_usd == "100000"
    assert "CURRENT" in (summary.current_as_of or "")
    assert "not history" in (summary.current_as_of or "")
    assert "unreliable" in summary.reserve_warning
    assert "not available" in summary.ohlcv_status.lower()
    assert summary.error is None


def test_market_summary_capped_fetch_is_partial_lower_bound():
    client = _StubMarketClient(
        trades=_trades_result(complete=False, quality="ok"),
        pool_attrs={"base_token_price_usd": "0.001"})
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    assert summary.volume_complete is False
    # The volume is still reported (a lower bound), but flagged
    # incomplete — never silently presented as the window total.
    assert summary.volume_usd == Decimal("1234.50")


def test_market_summary_failed_volume_lookup_is_missing_never_zero():
    client = _StubMarketClient(
        trades_error=CoinGeckoError("provider down"),
        pool_attrs={"base_token_price_usd": "0.001"})
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    assert summary.volume_usd is None
    assert summary.trade_count is None
    assert summary.error is not None and "Market data for this pool couldn't be retrieved" in summary.error
    # The function returns early on a volume failure, so the
    # current-state lookup does not run either: both are honestly
    # missing (None), never zero. (Whether the current-state lookup
    # should still run independently is a Track A design note, not
    # a dishonesty — see the verification report.)
    assert summary.current_price_usd is None


def test_market_summary_failed_pool_lookup_keeps_volume_and_records_error():
    client = _StubMarketClient(
        trades=_trades_result(),
        pool_error=NotFoundError("unknown pool"))
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    assert summary.volume_usd == Decimal("1234.50")
    assert summary.current_price_usd is None
    assert summary.current_as_of is None
    assert "Current pool state couldn't be retrieved" in (summary.error or "")


def test_market_summary_unix_timestamps_recorded_as_error():
    """The client rejects unix timestamps; the summary records the
    failure instead of returning a silently-zero volume."""
    client = _client(FakeTransport([]))
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="1793214724", to_iso="2026-10-28T19:13")
    assert summary.volume_usd is None
    assert summary.error is not None


def test_market_summary_volume_is_row_sum_not_client_total():
    """The summary recomputes volume from the in-window trade rows
    and never trusts the client's total_volume_usd aggregate."""
    client = _StubMarketClient(
        trades=_trades_result(volumes=("100.00", "23.50"), total="99999.00"),
        pool_attrs={"base_token_price_usd": "0.001"})
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    assert summary.trade_count == 2
    assert summary.volume_usd == Decimal("123.50")


def test_market_summary_excludes_trades_after_to_from_volume():
    """The API call widens `to` to the ceiling minute, so trades
    after T can arrive in the page: they are filtered client-side
    and excluded from the reported window volume."""
    client = _StubMarketClient(
        trades=_trades_result(
            volumes=("100.00", "50.00"),
            timestamps=["2026-10-28T19:12:04Z", "2026-10-28T19:13:45Z"]),
        pool_attrs={"base_token_price_usd": "0.001"})
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    assert summary.trade_count == 1
    assert summary.volume_usd == Decimal("100.00")


def test_market_summary_unparseable_timestamp_trade_is_skipped():
    client = _StubMarketClient(
        trades=_trades_result(
            volumes=("100.00", "50.00"),
            timestamps=["2026-10-28T19:12:04Z", "not-a-timestamp"]),
        pool_attrs={"base_token_price_usd": "0.001"})
    summary = summarize_pool_market(
        client, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    assert summary.trade_count == 1
    assert summary.volume_usd == Decimal("100.00")
    assert summary.skipped_missing_volume == 1


# -- D-18 boundary-Trade stamping ----------------------------------------------

def _tx(owner, *, slot=462590060):
    return {
        "slot": slot,
        "blockTime": 1793214724,
        "transaction": {"message": {"accountKeys": [
            "somebody", SOL_VAULT, TOK_VAULT,
        ]}},
        "meta": {"postTokenBalances": [
            {"accountIndex": 1, "mint": WSOL_MINT, "owner": owner,
             "uiTokenAmount": {"amount": "637506038260",
                               "uiAmountString": "637.50603826",
                               "decimals": 9}},
            {"accountIndex": 2, "mint": JOB_MINT, "owner": owner,
             "uiTokenAmount": {"amount": "28445069730258",
                               "uiAmountString": "28445069.730258",
                               "decimals": 6}},
        ]},
    }


def _boundary_trade(*, tx_hash="sigboundary"):
    return Trade(
        tx_hash=tx_hash, block_timestamp="2026-10-28T19:12:04Z",
        kind="sell", volume_in_usd=Decimal("21.89"),
        from_token_address=JOB_MINT, to_token_address=WSOL_MINT,
        from_token_amount="9396.663248", to_token_amount="0.214635558",
        price_from_in_usd=Decimal("0.002330461028255312"),
        price_to_in_usd=Decimal("102.026699113401249"),
        raw={},
    )


class _StubCoinGecko:
    def __init__(self, trade):
        self._trade = trade

    def last_trade_at_or_before(self, pool, from_iso, to_iso, **kw):
        return self._trade


class _StubRpc:
    def __init__(self, tx):
        self._tx = tx

    def get_transaction(self, signature, **kw):
        return self._tx


def _measure(tx=None):
    return measure_boundary_liquidity(
        pool_address=JOB_POOL, token_mint=JOB_MINT,
        creation_iso="2026-10-27T19:13:00Z",
        coingecko=_StubCoinGecko(_boundary_trade()),
        rpc=_StubRpc(tx if tx is not None else _tx(JOB_POOL)))


def test_route_c_stamps_boundary_trade_with_slot_and_prices():
    result = _measure()
    assert result.boundary_trade is not None
    trade = result.boundary_trade
    assert trade.signature == "sigboundary"
    assert trade.slot == 462590060
    assert trade.block_timestamp == "2026-10-28T19:12:04Z"
    assert trade.price_from_in_usd == Decimal("0.002330461028255312")
    assert trade.price_to_in_usd == Decimal("102.026699113401249")
    assert trade.pool == JOB_POOL
    # The serialised record carries the D-18 record the gate reads.
    data = result.to_dict()
    assert data["boundary_trade"]["signature"] == "sigboundary"
    assert data["boundary_trade"]["slot"] == 462590060
    assert BoundaryTrade.from_dict(data["boundary_trade"]).signature \
        == "sigboundary"


def test_route_c_without_integer_slot_stamps_no_trade():
    """A transaction with no integer slot cannot validly carry a
    D-18 record: the measurement is returned without one (and the
    gate will refuse it) rather than stamping a half-record."""
    tx = _tx(JOB_POOL)
    tx["slot"] = None
    result = _measure(tx)
    assert result.boundary_trade is None
    assert "boundary_trade" not in result.to_dict()


def test_route_c_stamped_trade_passes_gate_step_three():
    """With the D-18 Trade saved, the gate's boundary-trade step
    passes: the measurement is then decided on its classification
    (APPROXIMATE here — no intervening check — so it is excluded by
    the EXACT-only default, not by a missing Trade)."""
    result = _measure()
    measurement = result.to_dict()
    measurement["pool_program"] = "pumpswap"
    measurement["quote_asset"] = "SOL"
    measurement["intervening_check_performed"] = True
    measurement["intervening_check_partial"] = False
    measurement["boundary_verified_onchain_last"] = True
    report = admit_observations([measurement])
    assert report.counts["admitted_exact"] == 0
    assert report.counts["not_admitted"] == 1
    assert report.not_admitted[0]["reasons"][0] == \
        "non_exact_excluded_by_default"
