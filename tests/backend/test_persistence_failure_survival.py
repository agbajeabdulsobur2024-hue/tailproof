"""Criterion 10 (persistence and failure survival) fault injection.

Founder instruction 11 Dec 2026: resolve what can be resolved
without production disruption. Zero live CoinGecko calls: every
provider interaction below is a scripted fake transport.

Covered:

- Accounting semantics: a run's ``coingecko_calls_this_run`` is its
  OWN client's attempts (retries/failures included), never inflated
  by a concurrent writer on the shared accounting file; ``/health``
  usage is labelled cached/live with its observation time, so a
  cached mid-run server total cannot be mistaken for a fresh one.
- CoinGecko failure mid-investigation (Step M M-B, unproven live):
  HTTP 500 exhaustion, 401 (disabled/invalid key), transport
  timeout, malformed 200 body, and empty pool list all degrade
  honestly — Solana mint facts collected, verdict insufficient,
  no invented market conclusion, no crash.
- Failure after partial success: a ``trades/range`` fetch that
  fails on page 2 leaves numeric fields ``None`` (never zero or a
  partial sum presented as complete), the page-1 checkpoint on
  disk, and the next run discards the inconsistent
  checkpoint/aggregate pair and re-fetches cleanly (the designed
  behaviour — the filtered aggregate for page 1 is unrecoverable
  from the raw checkpoint, so resuming would risk a silently
  incomplete volume).
- Checkpoint survival analogue: a completed window is reused by a
  FRESH client instance (the new-process-after-redeploy analogue)
  with zero ``trades/range`` calls; corrupt checkpoint/aggregate
  files are discarded and re-fetched, never trusted; the
  production checkpoint path is on the evidence volume.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import backend.engine as engine_mod
from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from tailproof.experiments.evidence import EvidenceStore
from tailproof.market import _checkpoint_paths, summarize_pool_market
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.checkpoint import (
    FetchCheckpoint,
    load_checkpoint,
    save_checkpoint,
)
from tailproof.providers.coingecko.client import CoinGeckoClient
from tailproof.service import check_mint
from test_api import JOB_MINT, JOB_POOL, _test_config

WSOL = "So11111111111111111111111111111111111111112"
FROM = "2026-10-27T19:13"
TO = "2026-10-28T19:13:28Z"


class FakeTransport:
    """Scripted (status, headers, body) or exception per request."""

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


def _client(transport, accounting_path=None, **kw):
    kw.setdefault("sleep", False)
    kw.setdefault("max_retries", 1)
    return CoinGeckoClient(
        transport,
        accounting=RequestAccounting(accounting_path),
        **kw,
    )


def _config_with_accounting(tmp_path) -> BackendConfig:
    return replace(
        _test_config(tmp_path),
        accounting_path=tmp_path / "accounting.json",
    )


# -- accounting: the run's own counter --------------------------------------


def _stub_run(monkeypatch, transport, *, during_run=None):
    """run_investigation around a real client + scripted transport."""

    def _fake_check_mint(mint, *, coingecko, **kw):
        coingecko.ping()
        if during_run is not None:
            during_run()
        coingecko.ping()
        return SimpleNamespace(
            report=SimpleNamespace(
                verdict="Checks run.",
                verdict_reason="reason",
                markdown="# report",
                data={"mint": mint},
            ),
            selected_pool=SimpleNamespace(address=JOB_POOL),
            evidence_entries=[],
            status="completed",
            exit_code=0,
            report_entries=[],
        )

    monkeypatch.setattr(engine_mod, "check_mint", _fake_check_mint)
    monkeypatch.setattr(
        engine_mod,
        "load_config",
        lambda: SimpleNamespace(solana_rpc_url="https://example.invalid"),
    )
    monkeypatch.setattr(
        engine_mod,
        "build_client",
        lambda **kw: _client(
            transport, accounting_path=kw["accounting_path"]
        ),
    )
    monkeypatch.setattr(
        engine_mod, "SolanaRpcClient", lambda url: SimpleNamespace()
    )
    monkeypatch.setattr(
        engine_mod, "EvidenceStore", lambda d: SimpleNamespace()
    )


def test_calls_this_run_not_inflated_by_concurrent_writer(
    tmp_path, monkeypatch
):
    """Regression: shared-total delta counted other writers' spend.

    The run makes 2 attempts; a concurrent writer (another
    investigation / a live /key read) records 5 live calls on the
    same accounting file during the run. The record must report 2
    — its own attempts, matching its attributed records — while
    the shared ledger total is 7.
    """
    config = _config_with_accounting(tmp_path)

    def _concurrent_writer():
        other = RequestAccounting(config.accounting_path)
        for _ in range(5):
            other.record_request("/key", status=200)

    transport = FakeTransport([(200, {}, {"status": "ok"})] * 2)
    _stub_run(monkeypatch, transport, during_run=_concurrent_writer)
    result = engine_mod.run_investigation(
        JOB_MINT, None, config, investigation_id="inv-concurrent"
    )
    assert result["coingecko_calls_this_run"] == 2
    records = result["coingecko_request_records"]
    assert len(records) == 2
    assert sum(r["cost_calls"] for r in records) == 2
    ledger = RequestAccounting(config.accounting_path)
    assert ledger.total_calls == 7
    assert ledger.reconcile()["consistent"] is True


def test_calls_this_run_counts_retries_and_failures(tmp_path, monkeypatch):
    """A 500-then-success ping is 2 attempts, both counted, both
    recorded per attempt with their outcomes."""
    config = _config_with_accounting(tmp_path)
    transport = FakeTransport([
        (500, {}, {"error": "boom"}),
        (200, {}, {"status": "ok"}),
        (200, {}, {"status": "ok"}),
    ])
    _stub_run(monkeypatch, transport)
    result = engine_mod.run_investigation(
        JOB_MINT, None, config, investigation_id="inv-retry"
    )
    assert result["coingecko_calls_this_run"] == 3
    records = result["coingecko_request_records"]
    assert [r["outcome"] for r in records] == [
        "failure", "success", "success",
    ]
    assert [r["attempt"] for r in records] == [1, 2, 1]
    assert sum(r["cost_calls"] for r in records) == 3


def test_client_calls_made_matches_its_records(tmp_path):
    """calls_made == live records written by this client, across
    success, retry exhaustion and transport failure."""
    path = tmp_path / "accounting.json"
    transport = FakeTransport([
        (200, {}, {"status": "ok"}),
        (429, {}, {}),
        (429, {}, {}),
        TimeoutError("timed out"),
        TimeoutError("timed out"),
    ])
    client = _client(transport, accounting_path=path)
    client.ping()
    with pytest.raises(Exception):
        client.ping()
    with pytest.raises(Exception):
        client.ping()
    assert client.calls_made == 5
    records = client.accounting.all_records()
    assert len(records) == 5
    assert sum(r["cost_calls"] for r in records) == client.calls_made
    assert client.accounting.total_calls == 5


def test_health_cached_usage_is_labelled_with_observed_at(tmp_path):
    """A live /key value inside its 60 s TTL is reported as cached
    with its observation time — not as a fresh total."""
    engine_mod._key_cache["at"] = time.monotonic()
    engine_mod._key_cache["value"] = {
        "used": 15415,
        "limit": 500000,
        "observed_at": "2026-12-11T07:54:00Z",
        "source": "live",
    }
    app = create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )
    body = TestClient(app).get("/health").json()
    assert body["coingecko"] == {
        "status": "cached",
        "used": 15415,
        "limit": 500000,
        "observed_at": "2026-12-11T07:54:00Z",
    }


def test_health_live_usage_labels_cache_vs_fresh(tmp_path, monkeypatch):
    """Opt-in live mode: served-from-cache and fresh reads are
    distinguishable in the /health payload."""
    for served, expected in [(True, "cached"), (False, "live")]:
        monkeypatch.setattr(
            "backend.main.get_coingecko_usage_live",
            lambda config, s=served: {
                "used": 15415,
                "limit": 500000,
                "observed_at": "2026-12-11T07:54:00Z",
                "source": "live",
                "served_from_cache": s,
            },
        )
        app = create_app(
            config=_test_config(tmp_path, health_live_usage=True),
            store=MemoryStore(),
            engine_runner=lambda m, p: {},
        )
        body = TestClient(app).get("/health").json()
        assert body["coingecko"]["status"] == expected
        assert body["coingecko"]["observed_at"] == "2026-12-11T07:54:00Z"


# -- CoinGecko failure mid-investigation (Step M M-B analogue) ---------------


class _MintRpc:
    def get_mint_info(self, address):
        return {
            "supply": 1_000_000_000,
            "decimals": 6,
            "is_initialized": True,
            "mint_authority": None,
            "freeze_authority": None,
            "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        }


def _token_body():
    return {"data": {"attributes": {
        "name": "Job", "symbol": "JOB", "decimals": 6,
    }}}


def _assert_degraded_honestly(outcome, *, coingecko_data_presented=False):
    assert outcome.status == "could_not_run"
    assert outcome.report is not None
    data = outcome.report.data
    # Independent Solana facts survive; no market conclusion is
    # invented from a provider that did not answer.
    assert data["solana_mint"]["supply"] == 1_000_000_000
    assert data["verdict"] == "INSUFFICIENT EVIDENCE"
    # Attribution follows what is actually presented: token
    # metadata from a successful lookup is CoinGecko-derived and
    # attributed; with no CoinGecko data at all the report says
    # unavailable instead of attributing absent data.
    expected = (
        "Powered by CoinGecko (https://www.coingecko.com)"
        if coingecko_data_presented
        else "CoinGecko data unavailable in this check"
    )
    assert data["attribution"]["market_data"] == expected


@pytest.mark.parametrize(
    "responses,coingecko_data_presented",
    [
        # 500 exhaustion on both lookups (max_retries=1: 2 attempts each)
        ([(500, {}, {})] * 4, False),
        # 401: disabled/invalid key — not retried, one attempt each
        ([(401, {}, {})] * 2, False),
        # Transport timeout on both lookups
        ([TimeoutError("timed out")] * 4, False),
        # Malformed 200 bodies: token ok, pools payload not a list
        ([(200, {}, _token_body()), (200, {}, {"data": {"nope": 1}})], True),
        # Malformed 200: non-object body
        ([(200, {}, "not json"), (200, {}, "not json")], False),
    ],
    ids=["http500", "http401", "timeout", "malformed-pools", "malformed-body"],
)
def test_coingecko_failure_degrades_honestly(
    tmp_path, responses, coingecko_data_presented
):
    transport = FakeTransport(responses)
    outcome = check_mint(
        JOB_MINT,
        coingecko=_client(transport),
        rpc=_MintRpc(),
        store=EvidenceStore(tmp_path / "evidence"),
    )
    _assert_degraded_honestly(
        outcome, coingecko_data_presented=coingecko_data_presented
    )


def test_empty_pool_list_is_not_a_crash_or_a_claim(tmp_path):
    """200 with zero pools: no pools established, no invented
    market data, report still produced."""
    transport = FakeTransport([
        (200, {}, _token_body()),
        (200, {}, {"data": []}),
    ])
    outcome = check_mint(
        JOB_MINT,
        coingecko=_client(transport),
        rpc=_MintRpc(),
        store=EvidenceStore(tmp_path / "evidence"),
    )
    assert outcome.report is not None
    assert outcome.report.data["verdict"] == "INSUFFICIENT EVIDENCE"


def test_token_failure_does_not_discard_pool_discovery(tmp_path):
    """Partial success: token lookup 500s, pool discovery succeeds
    — the pools are kept (metadata is not identity)."""
    from tailproof.identity.resolve import resolve_token

    pool_item = {
        "id": f"solana_{JOB_POOL}",
        "attributes": {
            "address": JOB_POOL,
            "name": "JOB / SOL",
            "pool_created_at": "2026-10-27T19:13:28Z",
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{JOB_MINT}"}},
            "quote_token": {"data": {"id": f"solana_{WSOL}"}},
            "dex": {"data": {"id": "pumpswap"}},
        },
    }
    transport = FakeTransport([
        (500, {}, {}),
        (500, {}, {}),
        (200, {}, {"data": [pool_item]}),
    ])
    resolution = resolve_token(JOB_MINT, _client(transport))
    assert resolution.pools_error is None
    assert resolution.token_lookup_error is not None
    assert [p.address for p in resolution.pools] == [JOB_POOL]


# -- failure after partial success: market checkpoint ------------------------


def _trade(i, volume="10.00"):
    return {
        "id": f"trade-{i}",
        "attributes": {
            "tx_hash": f"sig{i:04d}",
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


def _page(trades, next_cursor=None):
    return {"data": trades, "meta": {"next_cursor": next_cursor}}


def _pool_body():
    return {"data": {"attributes": {
        "base_token_price_usd": "0.001",
        "fdv_usd": "100000",
        "reserve_in_usd": "50000",
        "quote_token_price_usd": "100.0",
    }}}


def _summarize(client, checkpoint_dir):
    return summarize_pool_market(
        client,
        pool_address=JOB_POOL,
        token_mint=JOB_MINT,
        from_iso=FROM,
        to_iso=TO,
        dex="pumpswap",
        checkpoint_dir=checkpoint_dir,
    )


def test_market_failure_after_page1_then_clean_refetch(tmp_path):
    """Page 1 succeeds, page 2 500s to exhaustion: error recorded,
    numerics None (no partial sum as complete), checkpoint holds
    page 1. The next run discards the inconsistent pair and
    re-fetches cleanly to a complete, exact total."""
    ckpt_dir = tmp_path / "checkpoints"
    failing = FakeTransport([
        (200, {}, _page([_trade(1, "10")], next_cursor="c1")),
        (500, {}, {}),
        (500, {}, {}),
    ])
    summary = _summarize(_client(failing), ckpt_dir)
    assert summary.error is not None
    assert summary.volume_usd is None
    assert summary.trade_count is None
    assert summary.volume_complete is False
    ckpt_path, agg_path = _checkpoint_paths(ckpt_dir, JOB_POOL, FROM, TO)
    checkpoint = load_checkpoint(ckpt_path)
    assert checkpoint is not None and checkpoint.pages_fetched == 1
    assert not agg_path.exists()

    recovering = FakeTransport([
        (200, {}, _page([_trade(1, "10")], next_cursor="c1")),
        (200, {}, _page([_trade(2, "20")], next_cursor=None)),
        (200, {}, _pool_body()),
    ])
    summary = _summarize(_client(recovering), ckpt_dir)
    assert summary.error is None
    assert summary.volume_complete is True
    assert summary.trade_count == 2
    assert str(summary.volume_usd) == "30"


def test_completed_checkpoint_reused_by_fresh_client(tmp_path):
    """Redeploy analogue: a brand-new client instance over the
    same checkpoint dir reuses the completed window with zero
    trades/range calls (current pool state is still re-fetched)."""
    ckpt_dir = tmp_path / "checkpoints"
    first = FakeTransport([
        (200, {}, _page([_trade(1, "10")], next_cursor=None)),
        (200, {}, _pool_body()),
    ])
    summary = _summarize(_client(first), ckpt_dir)
    assert summary.volume_complete is True

    fresh = FakeTransport([(200, {}, _pool_body())])
    summary = _summarize(_client(fresh), ckpt_dir)
    assert summary.volume_complete is True
    assert summary.trade_count == 1
    assert str(summary.volume_usd) == "10"
    assert not any("trades/range" in path for _, path in fresh.requests)


def test_corrupt_checkpoint_files_discarded_and_refetched(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    ckpt_path, agg_path = _checkpoint_paths(ckpt_dir, JOB_POOL, FROM, TO)
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    ckpt_path.write_text("{corrupt")
    agg_path.write_text("{also corrupt")
    transport = FakeTransport([
        (200, {}, _page([_trade(1, "10")], next_cursor=None)),
        (200, {}, _pool_body()),
    ])
    summary = _summarize(_client(transport), ckpt_dir)
    assert summary.error is None
    assert summary.volume_complete is True
    assert str(summary.volume_usd) == "10"


def test_checkpoint_round_trip_and_corrupt_load(tmp_path):
    path = tmp_path / "ckpt.json"
    original = FetchCheckpoint(
        pool=JOB_POOL, from_iso=FROM, to_iso=TO, cursor="c9",
        pages_fetched=3, trades_seen=250, volume_usd="123.45",
        seen_tx_hashes=["a", "b"], skipped_missing_volume=2,
        duplicates_seen=1, complete=False,
    )
    save_checkpoint(path, original)
    assert load_checkpoint(path) == original
    # No partial-write residue: the tmp file was replaced, not left.
    assert not list(tmp_path.glob("*.tmp"))
    path.write_text(json.dumps({"pool": JOB_POOL}))  # missing window
    assert load_checkpoint(path) is None
    path.write_text("not json")
    assert load_checkpoint(path) is None
    assert load_checkpoint(tmp_path / "absent.json") is None


def test_production_checkpoint_dir_is_on_evidence_volume(tmp_path):
    """Prod layout: evidence /app/evidence/checks on the volume
    mounted at /app/evidence => checkpoints /app/evidence/checkpoints,
    also on the volume (survives redeploy)."""
    config = replace(
        _test_config(tmp_path),
        evidence_dir=Path("/app/evidence/checks"),
    )
    assert config.checkpoint_dir == Path("/app/evidence/checkpoints")
