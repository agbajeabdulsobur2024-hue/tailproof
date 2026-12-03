"""Product-workflow tests for Tailproof (Track B) — SYNTHETIC fixtures +
mocked transports only. These prove the product pipeline runs; they are
NOT historical validation and must never be presented as such.

Scope: the checks a finished ``tailproof_check`` run must perform, wired
through the components that exist today:

- token identity resolution (multi-pool, conflicting, incomplete);
- CoinGecko provider behaviour (missing responses, errors, rate limits,
  pagination edges) via a mocked transport — no API allowance spent;
- missing liquidity data through Route C with mocked clients;
- the full mocked pipeline identity -> pool -> trades -> measure ->
  classify -> eligibility gate, ending in an honest outcome (never a
  risk score, never a Signal A claim);
- evidence traceability (classification bound to one measurement
  record; write-once evidence store).

The CLI itself (``scripts/tailproof_check.py``) and the report module
are covered by ``test_product_cli_contract.py`` once Track A lands
them; this file tests the workflow those entry points must drive.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.experiments.evidence import EvidenceStore
from tailproof.experiments.eligibility import (
    BoundaryTrade,
    admit_observations,
    attach_boundary_trade,
)
from tailproof.identity.lineage import (
    Confidence,
    InsufficientEvidence,
    MigrationLink,
    PoolRecord,
    TokenRecord,
    assess_confidence,
    downstream_outcome,
    require_resolved,
)
from tailproof.liquidity.classifications import (
    Classification,
    attach_classification,
    classify_measurement,
    classification_matches_record,
    require_exact,
)
from tailproof.liquidity.route_c import (
    RAYDIUM_AMM_V4_AUTHORITY,
    WSOL_MINT,
    measure_boundary_liquidity,
)
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.client import (
    CoinGeckoClient,
    Trade,
)
from tailproof.providers.coingecko.errors import (
    AuthError,
    BadRequestError,
    CoinGeckoError,
    MissingDataError,
    NotFoundError,
    RateLimitError,
    ServerError,
    TruncatedError,
)

# Real-world identifiers from repo evidence (used as fixture values
# only; the tests below never call a live provider with them).
ACT_MINT = "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump"
ACT_POOL = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"

FORBIDDEN_VERDICT_STRINGS = (
    "risk_score",
    "risk score",
    "LOWER CONCERN",
    "HIGH RISK",
    "CAUTION",
    "Signal A flag",
    "signal_a_flag",
    "R > 50",
    "R>50",
    "safety score",
    "universal safety score",
)


def _no_forbidden_strings(payload: object, *, where: str) -> None:
    """No product output may carry an unsupported risk/score claim."""
    text = json.dumps(payload, default=str)
    for banned in FORBIDDEN_VERDICT_STRINGS:
        assert banned not in text, f"{where} contains forbidden claim {banned!r}"


# -- identity resolution for the product workflow ------------------------

def _pool(address: str, *, ts: str | None = "2026-10-27T19:13:00Z",
          sig: str | None = "sigcreation", migration=None) -> PoolRecord:
    return PoolRecord(address=address, launchpad="pump.fun",
                      creation_ts=ts, creation_signature=sig,
                      migration=migration)


def test_identity_two_pools_fully_attested_is_high():
    record = TokenRecord(mint=JOB_MINT, pools=[
        _pool(JOB_POOL),
        _pool(ACT_POOL, migration=MigrationLink(
            source_pool=JOB_POOL, destination_pool=ACT_POOL,
            slot=462590060, signature="sigmigration",
            evidence_ref="evidence/migration.json")),
    ])
    assert assess_confidence(record) is Confidence.HIGH
    assert record.all_pool_addresses() == [JOB_POOL, ACT_POOL]
    assert record.destination_pools() == [ACT_POOL]
    assert downstream_outcome(record) == "RESOLVED"


def test_identity_multiple_pools_one_missing_creation_signature_is_medium():
    record = TokenRecord(mint=JOB_MINT, pools=[
        _pool(JOB_POOL),
        _pool(ACT_POOL, sig=None),
    ])
    assert assess_confidence(record) is Confidence.MEDIUM


def test_identity_conflicting_mints_is_unresolved_and_forces_insufficient_evidence():
    record = TokenRecord(
        mint=JOB_MINT, claimed_mints=(ACT_MINT,), pools=[_pool(JOB_POOL)])
    assert assess_confidence(record) is Confidence.UNRESOLVED
    assert downstream_outcome(record) == "INSUFFICIENT_EVIDENCE"
    with pytest.raises(InsufficientEvidence, match="UNRESOLVED"):
        require_resolved(record)


def test_identity_no_mint_is_unresolved_even_with_pools():
    record = TokenRecord(mint=None, pools=[_pool(JOB_POOL)])
    assert assess_confidence(record) is Confidence.UNRESOLVED
    assert downstream_outcome(record) == "INSUFFICIENT_EVIDENCE"


def test_identity_incomplete_migration_is_low_not_unresolved():
    record = TokenRecord(mint=JOB_MINT, pools=[
        _pool(JOB_POOL, migration=MigrationLink(
            source_pool=JOB_POOL, destination_pool=ACT_POOL)),
    ])
    # LOW: the record exists but a key fact (migration evidence) is
    # unattested. The product must still not build a risk verdict on
    # LOW identity (PRODUCT.md) — LOW is recorded, never upgraded.
    assert assess_confidence(record) is Confidence.LOW


def test_identity_pool_without_creation_timestamp_is_low():
    record = TokenRecord(mint=JOB_MINT, pools=[_pool(JOB_POOL, ts=None)])
    assert assess_confidence(record) is Confidence.LOW


def test_identity_pool_without_address_is_unresolved():
    record = TokenRecord(mint=JOB_MINT, pools=[_pool("")])
    assert assess_confidence(record) is Confidence.UNRESOLVED


# -- CoinGecko provider: missing responses, errors, rate limits ----------

def _trade(i, *, volume="10.00", tx=None, price_from="100.0",
           price_to="0.001"):
    return {
        "id": f"trade-{i}",
        "attributes": {
            "tx_hash": tx or f"sig{i:04d}",
            "block_timestamp": "2026-10-28T19:12:04Z",
            "kind": "buy",
            "volume_in_usd": volume,
            "from_token_address": WSOL_MINT,
            "to_token_address": JOB_MINT,
            "from_token_amount": "0.1",
            "to_token_amount": "100",
            "price_from_in_usd": price_from,
            "price_to_in_usd": price_to,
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


def test_get_pool_404_is_not_found_not_missing_data():
    client = _client(FakeTransport([(404, {}, {"error": "not found"})]))
    with pytest.raises(NotFoundError):
        client.get_pool("solana", JOB_POOL)


def test_get_pool_without_attributes_is_missing_data_never_zero():
    client = _client(FakeTransport([(200, {}, {"data": {"id": "x"}})]))
    with pytest.raises(MissingDataError, match="no attributes"):
        client.get_pool("solana", JOB_POOL)
    client2 = _client(FakeTransport([(200, {}, {"data": None})]))
    with pytest.raises(MissingDataError):
        client2.get_pool("solana", JOB_POOL)


def test_get_pool_non_object_body_is_missing_data():
    client = _client(FakeTransport([(200, {}, ["not", "a", "dict"])]))
    with pytest.raises(MissingDataError):
        client.get_pool("solana", JOB_POOL)


def test_trades_range_empty_window_is_empty_not_zero():
    client = _client(FakeTransport([(200, {}, _page([]))]))
    result = client.trades_range(
        JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.data_quality == "empty"
    assert result.trade_count == 0
    assert result.total_volume_usd == Decimal("0")
    assert result.complete is True  # empty, not truncated


def test_trades_range_missing_data_field_is_missing_data():
    client = _client(FakeTransport([(200, {}, {"meta": {}})]))
    with pytest.raises(MissingDataError, match="no 'data'"):
        client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")


def test_trades_range_non_list_data_is_missing_data():
    client = _client(FakeTransport([(200, {}, {"data": {"id": "x"}})]))
    with pytest.raises(MissingDataError, match="not a list"):
        client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")


def test_trades_range_empty_page_with_cursor_set_is_inconsistent():
    # A cursor promises more data; an empty page behind it is a broken
    # pagination state, never a complete fetch.
    client = _client(FakeTransport([(200, {}, _page([], next_cursor="c1"))]))
    with pytest.raises(MissingDataError, match="empty page with next_cursor"):
        client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")


def test_trades_range_trade_without_tx_hash_is_skipped_not_counted():
    bad = _trade(1)
    bad["attributes"]["tx_hash"] = ""
    client = _client(FakeTransport([(200, {}, _page([bad, _trade(2)]))]))
    result = client.trades_range(
        JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 1
    assert result.skipped_missing_volume == 1


def test_trades_range_trade_without_volume_is_skipped_never_zero():
    no_volume = _trade(1, volume=None)
    client = _client(FakeTransport(
        [(200, {}, _page([no_volume, _trade(2, volume="5.00")]))]))
    result = client.trades_range(
        JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 2
    assert result.total_volume_usd == Decimal("5.00")
    assert result.skipped_missing_volume == 1
    assert result.data_quality == "partial_skipped"


def test_trades_range_unix_timestamps_rejected_for_both_bounds():
    client = _client(FakeTransport([]))
    with pytest.raises(ValueError, match="never a unix timestamp"):
        client.trades_range(JOB_POOL, "1793214724", "2026-10-28T19:13")
    with pytest.raises(ValueError, match="never a unix timestamp"):
        client.trades_range(JOB_POOL, "2026-10-27T19:13", "1793214724")


def test_trades_range_page_cap_with_cursor_raises_truncated_never_silent():
    client = _client(FakeTransport([
        (200, {}, _page([_trade(1)], next_cursor="c1")),
    ]))
    with pytest.raises(TruncatedError, match="max_pages=1"):
        client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13",
                            max_pages=1)
    # ... while a cap hit exactly at the end of data is complete.
    client2 = _client(FakeTransport([
        (200, {}, _page([_trade(1)], next_cursor=None)),
    ]))
    result = client2.trades_range(
        JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13", max_pages=1)
    assert result.complete is True and result.trade_count == 1


def test_rate_limit_429_retries_then_succeeds_and_counts_every_attempt():
    accounting = RequestAccounting()
    client = _client(FakeTransport([
        (429, {"Retry-After": "0"}, {"error": "rate limited"}),
        (200, {}, _page([_trade(1)])),
    ]), accounting=accounting)
    result = client.trades_range(
        JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert result.trade_count == 1
    assert len(client.transport.requests) == 2
    assert accounting.total_calls == 2


def test_rate_limit_429_honours_retry_after_header(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s))
    client = _client(FakeTransport([
        (429, {"Retry-After": "2"}, {"error": "rate limited"}),
        (200, {}, _page([_trade(1)])),
    ]), sleep=True)
    client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert 2.0 in sleeps


def test_rate_limit_retry_after_header_is_capped(monkeypatch):
    """A server Retry-After of 3600s must not stall one request for an hour.

    Live defect class (3 Dec 2026): ``_retry_after`` returned the
    server value unbounded, so one 429 could park an investigation
    thread for up to an hour per attempt. Capped at 60s.
    """
    sleeps: list[float] = []
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s))
    client = _client(FakeTransport([
        (429, {"Retry-After": "3600"}, {"error": "rate limited"}),
        (200, {}, _page([_trade(1)])),
    ]), sleep=True)
    client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    # The 429 sleep is capped at 60s (the client also takes a small
    # sub-second pacing sleep between requests; that is expected).
    assert 60.0 in sleeps
    assert 3600.0 not in sleeps
    assert max(sleeps) == 60.0


def test_rate_limit_429_exhausted_is_rate_limit_error():
    responses = [(429, {}, {"error": "rate limited"})] * 6
    client = _client(FakeTransport(responses), max_retries=5)
    with pytest.raises(RateLimitError):
        client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert len(client.transport.requests) == 6


def test_auth_401_is_not_retried():
    client = _client(FakeTransport([(401, {}, {"error": "bad key"})]),
                     max_retries=5)
    with pytest.raises(AuthError):
        client.get_pool("solana", JOB_POOL)
    assert len(client.transport.requests) == 1


def test_bad_request_400_is_not_retried():
    client = _client(FakeTransport([(400, {}, {"error": "bad range"})]),
                     max_retries=5)
    with pytest.raises(BadRequestError):
        client.trades_range(JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13")
    assert len(client.transport.requests) == 1


def test_server_500_retries_then_raises_after_max_attempts():
    client = _client(FakeTransport([(500, {}, {})] * 4), max_retries=3)
    with pytest.raises(ServerError):
        client.get_pool("solana", JOB_POOL)
    assert len(client.transport.requests) == 4


def test_transport_failure_retries_then_raises():
    client = _client(FakeTransport(
        [ConnectionError("dropped")] * 3), max_retries=2)
    with pytest.raises(CoinGeckoError):
        client.get_pool("solana", JOB_POOL)
    assert len(client.transport.requests) == 3


def test_last_trade_at_or_before_empty_window_returns_none_not_zero():
    client = _client(FakeTransport([(200, {}, _page([]))]))
    assert client.last_trade_at_or_before(
        JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13:28Z") is None


def test_last_trade_at_or_before_boundary_without_prices_is_missing_data():
    bad = _trade(1, price_from=None, price_to=None)
    client = _client(FakeTransport([(200, {}, _page([bad]))]))
    with pytest.raises(MissingDataError, match="lacks USD prices"):
        client.last_trade_at_or_before(
            JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13:28Z")


def test_last_trade_after_T_is_filtered_out_client_side():
    # Newest-first page: the first trade is after T, the second is the
    # boundary. A client that trusted page order / minute truncation
    # would return the wrong trade (or none).
    after = _trade(1, tx="sigafter")
    after["attributes"]["block_timestamp"] = "2026-10-28T19:13:45Z"
    boundary = _trade(2, tx="sigboundary")
    boundary["attributes"]["block_timestamp"] = "2026-10-28T19:13:28Z"
    client = _client(FakeTransport([(200, {}, _page([after, boundary]))]))
    trade = client.last_trade_at_or_before(
        JOB_POOL, "2026-10-27T19:13", "2026-10-28T19:13:28Z")
    assert trade is not None and trade.tx_hash == "sigboundary"


# -- Route C: missing liquidity data (mocked clients) ----------------------

def _tx(owner, *, sol_ui="637.50603826", tok_ui="28445069.730258"):
    """Synthetic boundary transaction in the real getTransaction shape."""
    return {
        "slot": 462590060,
        "blockTime": 1793214724,
        "transaction": {"message": {"accountKeys": [
            "somebody", SOL_VAULT, TOK_VAULT,
        ]}},
        "meta": {"postTokenBalances": [
            {"accountIndex": 1, "mint": WSOL_MINT, "owner": owner,
             "uiTokenAmount": {"amount": "637506038260",
                               "uiAmountString": sol_ui, "decimals": 9}},
            {"accountIndex": 2, "mint": JOB_MINT, "owner": owner,
             "uiTokenAmount": {"amount": "28445069730258",
                               "uiAmountString": tok_ui, "decimals": 6}},
        ]},
    }


def _boundary_trade(*, tx_hash="sigboundary",
                    timestamp="2026-10-28T19:12:04Z"):
    # SELL: from_token=JOB, to_token=WSOL — mirrors the real JOB trade.
    return Trade(
        tx_hash=tx_hash, block_timestamp=timestamp, kind="sell",
        volume_in_usd=Decimal("21.89"),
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
    def __init__(self, tx=None, error=None):
        self._tx = tx
        self._error = error

    def get_transaction(self, signature, **kw):
        if self._error is not None:
            raise self._error
        return self._tx


def test_route_c_no_trades_in_window_is_missing_data_never_zero():
    with pytest.raises(MissingDataError, match="no trades in"):
        measure_boundary_liquidity(
            pool_address=JOB_POOL, token_mint=JOB_MINT,
            creation_iso="2026-10-27T19:13:00Z",
            coingecko=_StubCoinGecko(None), rpc=_StubRpc(_tx(JOB_POOL)))


def test_route_c_missing_transaction_propagates_as_missing_data():
    from tailproof.providers.solana_rpc.client import TransactionNotFoundError
    with pytest.raises(TransactionNotFoundError):
        measure_boundary_liquidity(
            pool_address=JOB_POOL, token_mint=JOB_MINT,
            creation_iso="2026-10-27T19:13:00Z",
            coingecko=_StubCoinGecko(_boundary_trade()),
            rpc=_StubRpc(error=TransactionNotFoundError("null result")))


def test_route_c_mocked_run_produces_honest_approximate_measurement():
    """The happy path with mocks still classifies APPROXIMATE: a fresh
    measurement with no intervening-activity check must never present
    itself as exact L(T)."""
    result = measure_boundary_liquidity(
        pool_address=JOB_POOL, token_mint=JOB_MINT,
        creation_iso="2026-10-27T19:13:00Z",
        coingecko=_StubCoinGecko(_boundary_trade()),
        rpc=_StubRpc(_tx(JOB_POOL)))
    assert result.boundary_liquidity_usd > 0
    assert "NOT proven exact" in result.limitation
    classified = classify_measurement(result.to_dict())
    assert classified.classification is Classification.APPROXIMATE
    assert "intervening_activity_unchecked" in classified.reasons


# -- classification honesty: APPROXIMATE is never EXACT --------------------

def _exact_measurement(**overrides):
    """A fully EXACT-eligible synthetic measurement (PumpSwap JOB-like).

    Synthetic by construction; represents no real pool. Every gate
    field is attested so a single-field mutation isolates one rule.
    """
    base = {
        "pool": JOB_POOL,
        "token_mint": JOB_MINT,
        "horizon_iso": "2026-10-28T19:13:28Z",
        "boundary_tx_hash": "sigboundary",
        "boundary_block_timestamp": "2026-10-28T19:13:28Z",
        "boundary_seconds_before_t": 0,
        "signature": "sigboundary",
        "slot": 462590060,
        "block_time": 1793214724,
        "sol_vault": {"address": SOL_VAULT, "mint": WSOL_MINT,
                      "owner": JOB_POOL, "ui_amount": "637.50603826",
                      "decimals": 9},
        "token_vault": {"address": TOK_VAULT, "mint": JOB_MINT,
                        "owner": JOB_POOL, "ui_amount": "28445069.730258",
                        "decimals": 6},
        "sol_usd": "65043.00",
        "token_usd": "66290.00",
        "boundary_liquidity_usd": "131333.00",
        "side_gap_pct": "0.95",
        "data_quality": "ok",
        "intervening_check_performed": True,
        "intervening_lp_events": 0,
        "intervening_events": [{"kind": "trade"}, {"kind": "failed"}],
        "walk_complete": True,
        "deposit_detection_verified": True,
        "boundary_verified_onchain_last": True,
        "vault_identification_method": "owner_mint",
        "vault_candidates_sol": 1,
        "vault_candidates_token": 1,
        "valuation_source": "boundary_trade",
        "expected_decimals": {"sol": 9, "token": 6},
    }
    base.update(overrides)
    return base


def test_exact_baseline_stays_exact_under_current_rules():
    assert classify_measurement(_exact_measurement()).classification \
        is Classification.EXACT


@pytest.mark.parametrize("mutation,expected_reason", [
    ({"walk_complete": False}, "walk_incomplete"),
    ({"walk_complete": True, "walk_truncated": True},
     "walk_evidence_contradictory"),
    ({"deposit_detection_verified": False}, "deposit_detection_unverified"),
    ({"intervening_check_performed": False}, "intervening_activity_unchecked"),
    ({"intervening_check_partial": True}, "intervening_check_partial"),
    ({"boundary_verified_onchain_last": False,
      "boundary_seconds_before_t": 400}, "stale_boundary"),
    ({"side_gap_pct": "2.5"}, "large_side_gap"),
    ({"intervening_lp_events": 1}, "intervening_lp_event"),
    ({"intervening_events": [{"kind": "fee_claim"}]},
     "intervening_lp_event"),
    ({"intervening_events": [{"kind": "mixed"}]}, "intervening_lp_event"),
])
def test_single_missing_attestation_downgrades_from_exact(mutation,
                                                          expected_reason):
    """Each v2026-12-03.3 gate is load-bearing on its own: removing one
    attestation moves the measurement off EXACT, and the reason names
    the missing evidence. No mutation may silently keep EXACT."""
    result = classify_measurement(_exact_measurement(**mutation))
    assert result.classification is not Classification.EXACT
    assert expected_reason in result.reasons


def test_no_in_window_vault_transactions_exempts_deposit_gate():
    # The D-21 exemption: an exhaustive walk that found no in-window
    # vault transaction at all needs no deposit-detection attestation
    # — a deposit cannot occur without touching a vault.
    result = classify_measurement(_exact_measurement(
        deposit_detection_verified=False,
        intervening_events=[],
        intervening_lp_events=0))
    assert result.classification is Classification.EXACT


def test_require_exact_refuses_approximate_with_reasons_named():
    with pytest.raises(ValueError, match="APPROXIMATE"):
        require_exact(_exact_measurement(walk_complete=False))


# -- full mocked pipeline: identity -> measure -> classify -> gate --------

def test_full_mocked_pipeline_ends_honest_without_risk_claims(tmp_path):
    """One token, end to end, with every provider mocked: identity
    resolves, Route C measures, the classifier labels the result
    APPROXIMATE, the gate admits nothing, and no output anywhere
    carries a risk score or a Signal A claim."""
    # 1. Identity.
    record = TokenRecord(mint=JOB_MINT, pools=[_pool(JOB_POOL)])
    assert assess_confidence(record) is Confidence.HIGH

    # 2. Measure (mocked providers).
    measured = measure_boundary_liquidity(
        pool_address=JOB_POOL, token_mint=JOB_MINT,
        creation_iso="2026-10-27T19:13:00Z",
        coingecko=_StubCoinGecko(_boundary_trade()),
        rpc=_StubRpc(_tx(JOB_POOL)))
    measurement = measured.to_dict()

    # 3. Classify.
    classified = attach_classification(measurement)
    assert classified["classification"] == "APPROXIMATE"
    assert classification_matches_record(classified) is True

    # 4. Gate (D-19): in-scope program, but no boundary Trade saved
    # (D-18) and no event-verification fields -> rejected, recorded.
    gated = dict(classified)
    gated["pool_program"] = "pumpswap"
    gated["quote_asset"] = "SOL"
    report = admit_observations([gated])
    assert report.counts == {"admitted_exact": 0, "included_non_exact": 0,
                             "not_admitted": 1, "total": 1}
    assert report.not_admitted[0]["reasons"] == [
        "missing_event_verification_evidence"]

    # 5. No output in the pipeline carries an unsupported claim.
    _no_forbidden_strings(classified, where="classification output")
    _no_forbidden_strings(report.to_dict(), where="admission report")
    _no_forbidden_strings(measured.to_dict(), where="measurement")


def test_full_mocked_pipeline_with_saved_boundary_trade_still_admits_nothing():
    """Even with the D-18 boundary Trade saved, an APPROXIMATE
    measurement is excluded by the EXACT-only default — the gate
    never upgrades a label."""
    measured = measure_boundary_liquidity(
        pool_address=JOB_POOL, token_mint=JOB_MINT,
        creation_iso="2026-10-27T19:13:00Z",
        coingecko=_StubCoinGecko(_boundary_trade()),
        rpc=_StubRpc(_tx(JOB_POOL)))
    trade = BoundaryTrade(
        signature="sigboundary", block_timestamp="2026-10-28T19:12:04Z",
        slot=462590060,
        price_from_in_usd=Decimal("0.002330461028255312"),
        price_to_in_usd=Decimal("102.026699113401249"),
        pool=JOB_POOL, horizon_iso="2026-10-28T19:13:28Z")
    measurement = attach_boundary_trade(measured.to_dict(), trade)
    measurement["pool_program"] = "pumpswap"
    measurement["quote_asset"] = "SOL"
    measurement["intervening_check_performed"] = True
    measurement["intervening_check_partial"] = False
    measurement["boundary_verified_onchain_last"] = True
    report = admit_observations([measurement])
    assert report.counts["admitted_exact"] == 0
    assert report.counts["not_admitted"] == 1
    assert "non_exact_excluded_by_default" in report.not_admitted[0]["reasons"]


# -- evidence traceability --------------------------------------------------

def test_classification_bound_to_one_record_id_and_breaks_on_remeasurement():
    stamped = attach_classification(_exact_measurement())
    assert stamped["classification_record_id"] == f"{JOB_POOL}:sigboundary"
    assert classification_matches_record(stamped) is True
    # A corrected re-measurement selects a different boundary trade:
    # the old classification must not silently transfer to it.
    remeasured = dict(stamped)
    remeasured["boundary_tx_hash"] = "sigcorrected"
    remeasured["signature"] = "sigcorrected"
    assert classification_matches_record(remeasured) is False


def test_attach_classification_does_not_mutate_input():
    original = _exact_measurement()
    snapshot = json.dumps(original, default=str)
    attach_classification(original)
    assert json.dumps(original, default=str) == snapshot
    assert "classification" not in original


def test_evidence_store_write_once_and_tamper_detected(tmp_path):
    store = EvidenceStore(tmp_path / "evidence")
    entry = store.store(b'{"pool": "x"}', label="route-c-job")
    assert entry.sha256
    # Same timestamp + label refuses to overwrite (write-once).
    with pytest.raises(FileExistsError):
        store.store(b'{"pool": "y"}', label="route-c-job",
                    timestamp=entry.filename.split("_")[0])
    # Tampering with a stored file is detected by verify().
    (store.root / entry.filename).write_bytes(b'{"pool": "tampered"}')
    verification = store.verify()
    assert verification.ok is False
    assert any(m["filename"] == entry.filename
               for m in verification.mismatches)
    # A stray file with no ledger entry is reported, not ignored.
    (store.root / "20261203T000000Z_stray.json").write_bytes(b"{}")
    assert "20261203T000000Z_stray.json" in store.verify().unledgered_files


def test_evidence_store_rejects_path_like_labels(tmp_path):
    store = EvidenceStore(tmp_path / "evidence")
    with pytest.raises(ValueError, match="invalid evidence label"):
        store.store(b"{}", label="../escape")
