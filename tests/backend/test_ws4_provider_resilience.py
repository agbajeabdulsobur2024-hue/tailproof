"""WS4 provider resilience (founder decisions 1–4, FD-2026-12-04-05).

(a) Freeze removal: CoinGecko must never be deliberately blocked,
    frozen or disabled; budget enforcement is the circuit breaker.
(b) Usage-cache seeding: persisted last-known usage snapshot +
    staleness labelling; no automatic live /key on startup; never
    present stale usage as live.
(c) Solana continuation: when CoinGecko cannot establish pools,
    collect the independent on-chain mint facts the RPC can verify.
(d) Attribution: "Powered by CoinGecko" wherever CoinGecko-derived
    market data is presented; Solana evidence distinguished.

All fixtures are SYNTHETIC; no live CoinGecko calls are made.
"""

from __future__ import annotations

import base64
import json
import struct
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import backend.engine as engine_mod
from backend.circuit_breaker import check_coingecko_budget
from backend.config import BackendConfig
from backend.engine import (
    USAGE_SNAPSHOT_FRESHNESS_S,
    coingecko_usage_status,
    get_cached_usage,
    get_coingecko_usage_live,
    read_usage_snapshot,
    seed_coingecko_usage_cache,
    usage_snapshot_path,
)
from backend.main import create_app
from backend.store import MemoryStore, new_investigation
from backend.tools import build_tools
from tailproof.experiments.evidence import EvidenceStore
from tailproof.identity.lineage import Confidence
from tailproof.market import MarketSummary
from tailproof.providers.coingecko.errors import CoinGeckoError
from tailproof.providers.solana_rpc.client import (
    SolanaRpcClient,
    base58_encode,
    parse_spl_mint_account,
)
from tailproof.report import LiquidityObservation, build_report
from tailproof.service import check_mint
from test_api import JOB_MINT, JOB_POOL, _test_config
from test_backend_integration import (
    _observation,
    _report_resolution,
)

WSOL = "So11111111111111111111111111111111111111112"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _snapshot(*, used=4723, limit=500000, observed_at=None):
    return {
        "used": used,
        "limit": limit,
        "observed_at": observed_at or _now_iso(),
    }


def _write_snapshot(tmp_path, payload):
    path = tmp_path / "coingecko_usage_snapshot.json"
    path.write_text(json.dumps(payload))
    return path


def _app(tmp_path, **kw):
    return create_app(
        config=_test_config(tmp_path, **kw),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )


# -- (a) freeze removal -------------------------------------------------------


def test_freeze_symbols_are_gone_from_backend_engine():
    """The guard, its error and its helper no longer exist."""
    assert not hasattr(engine_mod, "CoinGeckoFrozenError")
    assert not hasattr(engine_mod, "live_coingecko_allowed")
    assert not hasattr(engine_mod, "COINGECKO_FROZEN_MESSAGE")


def test_run_investigation_proceeds_without_allow_env(tmp_path, monkeypatch):
    """No TAILPROOF_ALLOW_LIVE_COINGECKO is needed — the variable is
    ignored now (founder decision 1, revised)."""
    monkeypatch.delenv("TAILPROOF_ALLOW_LIVE_COINGECKO", raising=False)

    class _Client:
        def __init__(self):
            self.calls = 10

        def usage_summary(self):
            return {"total_calls": self.calls}

    client = _Client()
    monkeypatch.setattr(
        engine_mod, "load_config",
        lambda: SimpleNamespace(solana_rpc_url="https://example.invalid"),
    )
    monkeypatch.setattr(
        engine_mod, "build_client", lambda **kw: client
    )
    monkeypatch.setattr(
        engine_mod, "SolanaRpcClient", lambda url: SimpleNamespace()
    )
    monkeypatch.setattr(
        engine_mod, "EvidenceStore", lambda d: SimpleNamespace()
    )
    outcome = SimpleNamespace(
        report=SimpleNamespace(
            verdict="Checks run.", verdict_reason="reason",
            markdown="# report", data={"mint": JOB_MINT},
        ),
        selected_pool=None, evidence_entries=[],
        status="completed", exit_code=0, report_entries=[],
    )

    def _fake_check_mint(mint, **kw):
        client.calls = 25  # 15 calls during the run
        return outcome

    monkeypatch.setattr(engine_mod, "check_mint", _fake_check_mint)
    result = engine_mod.run_investigation(
        JOB_MINT, None, _test_config(tmp_path)
    )
    assert result["status"] == "completed"
    assert result["coingecko_calls_this_run"] == 15


# -- (b) usage-cache seeding --------------------------------------------------


def test_seed_fresh_snapshot_allows_spend_and_health_labels_snapshot(
    tmp_path,
):
    """A fresh snapshot seeds the cache: the breaker allows spend
    and /health labels it last-known, never live."""
    _write_snapshot(tmp_path, _snapshot())
    client = TestClient(_app(tmp_path))
    cached = get_cached_usage()
    assert cached is not None
    assert cached["used"] == 4723
    assert cached["limit"] == 500000
    assert cached["source"] == "snapshot"
    budget = check_coingecko_budget(_test_config(tmp_path))
    assert budget["allowed"] is True
    assert budget["used"] == 4723
    body = client.get("/health").json()
    assert body["coingecko"]["status"] == "snapshot"
    assert body["coingecko"]["used"] == 4723
    assert body["coingecko"]["limit"] == 500000
    assert body["coingecko"]["observed_at"]


def test_seed_stale_snapshot_refuses_and_health_reports_stale(tmp_path):
    """A snapshot past the freshness window is never seeded as live
    usage: the breaker refuses, /health labels it stale."""
    old = (
        datetime.now(timezone.utc)
        - timedelta(seconds=USAGE_SNAPSHOT_FRESHNESS_S + 60)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    _write_snapshot(tmp_path, _snapshot(used=6000, observed_at=old))
    client = TestClient(_app(tmp_path))
    assert get_cached_usage() is None
    budget = check_coingecko_budget(_test_config(tmp_path))
    assert budget["allowed"] is False
    assert "unknown" in budget["reason"].lower()
    body = client.get("/health").json()
    assert body["coingecko"]["status"] == "stale"
    assert body["coingecko"]["used"] == 6000
    assert body["coingecko"]["observed_at"] == old


def test_no_snapshot_health_unavailable(tmp_path):
    """No snapshot file: /health reports unavailable, never a number."""
    client = TestClient(_app(tmp_path))
    body = client.get("/health").json()
    assert body["coingecko"] == {
        "status": "unavailable",
        "used": None,
        "limit": 500000,
    }


def test_corrupt_snapshot_ignored_and_startup_survives(tmp_path):
    """A corrupt snapshot is the same as no snapshot."""
    path = tmp_path / "coingecko_usage_snapshot.json"
    path.write_text("{not json")
    config = _test_config(tmp_path)
    assert read_usage_snapshot(config) is None
    assert seed_coingecko_usage_cache(config)["seeded"] is False
    client = TestClient(_app(tmp_path))
    assert client.get("/health").json()["coingecko"]["status"] == "unavailable"


def test_snapshot_path_next_to_accounting_ledger(tmp_path):
    """With an accounting path configured, the snapshot sits next
    to the ledger (Railway: /app/evidence/)."""
    config = BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=tmp_path / "evidence" / "accounting.json",
        evidence_dir=tmp_path / "evidence" / "checks",
        coingecko_key_configured=False,
        llm_provider_configured=False,
    )
    assert usage_snapshot_path(config) == (
        tmp_path / "evidence" / "coingecko_usage_snapshot.json"
    )


def test_live_read_persists_snapshot(tmp_path, monkeypatch):
    """A successful live /key read persists the snapshot."""
    calls = []

    class _Client:
        def key_info(self):
            calls.append(1)
            return {
                "current_total_monthly_calls": 6000,
                "monthly_call_credit": 500000,
            }

    monkeypatch.setattr(
        engine_mod, "load_config",
        lambda: SimpleNamespace(),
    )
    monkeypatch.setattr(engine_mod, "build_client", lambda **kw: _Client())
    config = _test_config(tmp_path)
    value = get_coingecko_usage_live(config)
    assert value["used"] == 6000
    assert value["limit"] == 500000
    assert len(calls) == 1
    # Second call within the TTL reuses the live entry, no new read.
    assert get_coingecko_usage_live(config)["used"] == 6000
    assert len(calls) == 1
    snapshot = read_usage_snapshot(config)
    assert snapshot is not None
    assert snapshot["used"] == 6000
    assert snapshot["limit"] == 500000
    assert snapshot["observed_at"]


def test_live_read_never_returns_seeded_snapshot_as_live(
    tmp_path, monkeypatch
):
    """A seeded snapshot must not satisfy a live read: the live
    reader performs the /key call and refreshes the snapshot."""
    _write_snapshot(tmp_path, _snapshot(used=4723))
    config = _test_config(tmp_path)
    assert seed_coingecko_usage_cache(config)["seeded"] is True
    calls = []

    class _Client:
        def key_info(self):
            calls.append(1)
            return {
                "current_total_monthly_calls": 7000,
                "monthly_call_credit": 500000,
            }

    monkeypatch.setattr(
        engine_mod, "load_config",
        lambda: SimpleNamespace(),
    )
    monkeypatch.setattr(engine_mod, "build_client", lambda **kw: _Client())
    value = get_coingecko_usage_live(config)
    assert value["used"] == 7000
    assert len(calls) == 1
    assert read_usage_snapshot(config)["used"] == 7000


def test_seed_outcome_reports_stale_reason(tmp_path):
    """The seed outcome names why a stale snapshot was not seeded."""
    old = (
        datetime.now(timezone.utc)
        - timedelta(seconds=USAGE_SNAPSHOT_FRESHNESS_S + 1)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    _write_snapshot(tmp_path, _snapshot(observed_at=old))
    outcome = seed_coingecko_usage_cache(_test_config(tmp_path))
    assert outcome["seeded"] is False
    assert outcome["reason"] == "snapshot stale"
    assert outcome["observed_at"] == old


# -- (c) Solana continuation --------------------------------------------------


def test_base58_encode_vectors():
    assert base58_encode(b"") == ""
    assert base58_encode(b"\x00") == "1"
    assert base58_encode(b"\x00\x00\x01") == "112"
    assert base58_encode(b"hello world") == "StV1DL6CwTryKyV"


def _mint_bytes(*, mint_authority=True, freeze_authority=False):
    """Synthetic 82-byte SPL mint account."""
    data = bytearray(82)
    struct.pack_into("<I", data, 0, 1 if mint_authority else 0)
    data[4:36] = bytes(range(1, 33))
    struct.pack_into("<Q", data, 36, 1_000_000_000)
    data[44] = 6
    data[45] = 1
    struct.pack_into("<I", data, 46, 1 if freeze_authority else 0)
    data[50:82] = bytes(range(33, 65))
    return bytes(data)


def test_parse_spl_mint_account():
    parsed = parse_spl_mint_account(_mint_bytes())
    assert parsed["supply"] == 1_000_000_000
    assert parsed["decimals"] == 6
    assert parsed["is_initialized"] is True
    assert parsed["mint_authority"] == base58_encode(bytes(range(1, 33)))
    assert set(parsed["mint_authority"]) <= set(
        "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    )
    assert parsed["freeze_authority"] is None


def test_parse_spl_mint_account_no_authorities():
    parsed = parse_spl_mint_account(
        _mint_bytes(mint_authority=False, freeze_authority=False)
    )
    assert parsed["mint_authority"] is None
    assert parsed["freeze_authority"] is None


def test_parse_spl_mint_account_rejects_bad_data():
    with pytest.raises(ValueError):
        parse_spl_mint_account(bytes(81))
    bad = bytearray(_mint_bytes())
    struct.pack_into("<I", bad, 0, 2)
    with pytest.raises(ValueError):
        parse_spl_mint_account(bytes(bad))


class _AccountRpc:
    """Stub RPC returning one canned getAccountInfo result."""

    def __init__(self, *, account=None, error=None):
        self._account = account
        self._error = error
        self.calls = []

    def call(self, method, params):
        self.calls.append((method, params))
        if self._error is not None:
            raise self._error
        if method == "getAccountInfo":
            return {"context": {"slot": 1}, "value": self._account}
        raise AssertionError(f"unexpected method {method}")

    def get_transaction(self, signature, **kw):
        raise AssertionError("get_transaction must not be called here")


def _mint_account(*, data=None):
    raw = base64.b64encode(data if data is not None else _mint_bytes())
    return {
        "data": [raw.decode(), "base64"],
        "owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        "lamports": 1461600,
        "executable": False,
        "rentEpoch": 1,
    }


def test_get_mint_info_from_rpc():
    client = SolanaRpcClient("https://example.invalid")
    client.call = _AccountRpc(account=_mint_account()).call
    info = client.get_mint_info(JOB_MINT)
    assert info is not None
    assert info["supply"] == 1_000_000_000
    assert info["decimals"] == 6
    assert info["is_initialized"] is True
    assert info["mint_authority"] == base58_encode(bytes(range(1, 33)))
    assert info["freeze_authority"] is None
    assert info["account_owner"] == (
        "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
    )


def test_get_mint_info_none_when_no_account():
    client = SolanaRpcClient("https://example.invalid")
    client.call = _AccountRpc(account=None).call
    assert client.get_mint_info(JOB_MINT) is None


def test_get_mint_info_none_when_not_a_mint():
    client = SolanaRpcClient("https://example.invalid")
    client.call = _AccountRpc(
        account=_mint_account(data=b"too short")
    ).call
    assert client.get_mint_info(JOB_MINT) is None


class _FailingCoinGecko:
    """CoinGecko stub that fails every lookup (provider down)."""

    def get_token(self, network, mint):
        raise CoinGeckoError("provider unavailable")

    def get_token_pools(self, mint, **kw):
        raise CoinGeckoError("provider unavailable")


class _MintRpc:
    """Stub RPC with a canned mint lookup."""

    def __init__(self, *, info=None, error=None):
        self._info = info
        self._error = error

    def get_mint_info(self, address):
        if self._error is not None:
            raise self._error
        return self._info


def _mint_info():
    return {
        "supply": 1_000_000_000,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": base58_encode(bytes(range(1, 33))),
        "freeze_authority": None,
        "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def _finding_labels(report):
    """Labels of the §6 Markdown findings, in order."""
    lines = report.markdown.splitlines()
    start = lines.index("## 6. Findings")
    labels = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            labels.append(line[2:].split(" — ", 1)[0])
    return labels


def test_check_mint_coingecko_failure_collects_solana_mint(tmp_path):
    """Pool discovery fails (CoinGecko down) but the investigation
    continues with independent on-chain mint facts."""
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT,
        coingecko=_FailingCoinGecko(),
        rpc=_MintRpc(info=_mint_info()),
        store=store,
    )
    assert outcome.status == "could_not_run"
    assert outcome.report is not None
    data = outcome.report.data
    assert data["solana_mint"] is not None
    assert data["solana_mint"]["supply"] == 1_000_000_000
    assert data["solana_mint"]["decimals"] == 6
    assert data["solana_mint"]["freeze_authority"] is None
    # Markdown and structured findings agree, including the mint.
    labels = _finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]
    assert labels == ["UNKNOWN", "OBSERVED"]
    mint_finding = data["findings"][1]
    assert mint_finding["subject"] == "on-chain mint (Solana RPC)"
    assert mint_finding["evidence_refs"] == [
        f"Solana RPC getAccountInfo for {JOB_MINT}"
    ]
    assert "On-chain mint (Solana RPC" in outcome.report.markdown
    assert "CoinGecko data was unavailable" in outcome.report.markdown
    # Attribution says so: no CoinGecko market data is presented.
    assert data["attribution"]["market_data"] == (
        "CoinGecko data unavailable in this check"
    )
    assert data["attribution"]["on_chain_evidence"] == (
        "Independent Solana RPC observations"
    )
    # No market-intelligence claim: the verdict is insufficient.
    assert data["verdict"] == "INSUFFICIENT EVIDENCE"


def test_check_mint_coingecko_failure_rpc_failure_records_unknown(tmp_path):
    """The Solana lookup itself fails: recorded as unknown, never
    as missing data or a fabricated fact."""
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT,
        coingecko=_FailingCoinGecko(),
        rpc=_MintRpc(error=RuntimeError("RPC down")),
        store=store,
    )
    assert outcome.status == "could_not_run"
    data = outcome.report.data
    assert data["solana_mint"] == {"error": "Solana mint lookup failed"}
    labels = _finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]
    assert labels == ["UNKNOWN", "UNKNOWN"]
    assert data["findings"][1]["subject"] == "on-chain mint (Solana RPC)"
    assert data["attribution"]["on_chain_evidence"] is None


# -- (d) attribution ----------------------------------------------------------


def _market_summary():
    return MarketSummary(
        pool=JOB_POOL,
        token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13:00Z",
        to_iso="2026-10-28T19:13:00Z",
        trade_count=10,
        volume_usd=Decimal("21.89"),
        volume_complete=True,
        volume_data_quality="ok",
        pages_fetched=1,
        current_price_usd="0.0023",
        current_fdv_usd="100000",
    )


def test_report_attribution_present_with_coingecko_data():
    """CoinGecko-derived market data is presented with attribution,
    in the Markdown footer and the JSON data."""
    report = build_report(
        resolution=_report_resolution(),
        market_summaries=[_market_summary()],
        observations=[_observation()],
        evidence_entries=[],
        errors=[],
    )
    assert "Market data: Powered by CoinGecko (https://www.coingecko.com)." in (
        report.markdown
    )
    assert "On-chain evidence: independent Solana RPC observations." in (
        report.markdown
    )
    assert report.data["attribution"] == {
        "market_data": "Powered by CoinGecko (https://www.coingecko.com)",
        "on_chain_evidence": "Independent Solana RPC observations",
    }


def test_report_attribution_unavailable_without_coingecko_data():
    """No CoinGecko data at all: the footer says so instead of
    attributing data that is not there."""
    resolution = _report_resolution(pools=[])
    resolution.name = None
    resolution.symbol = None
    resolution.pools_error = "Pool discovery failed"
    resolution.record.confidence = Confidence.UNRESOLVED
    report = build_report(
        resolution=resolution,
        market_summaries=[],
        observations=[],
        evidence_entries=[],
        errors=["Pool discovery failed"],
    )
    assert (
        "Market data: CoinGecko data was unavailable in this check; "
        "no CoinGecko-derived market data is presented."
    ) in report.markdown
    assert "Powered by CoinGecko" not in report.markdown
    assert report.data["attribution"] == {
        "market_data": "CoinGecko data unavailable in this check",
        "on_chain_evidence": None,
    }


def test_tools_carry_attribution(tmp_path):
    """Assistant tool results carry the report's attribution."""
    report = build_report(
        resolution=_report_resolution(),
        market_summaries=[_market_summary()],
        observations=[_observation()],
        evidence_entries=[],
        errors=[],
    )
    store = MemoryStore()
    record = new_investigation(JOB_MINT, JOB_POOL)
    record["status"] = "completed"
    record["report"] = report.data
    record["report_markdown"] = report.markdown
    store.save_investigation(record)
    tools = build_tools(store, lambda mint, pool: {})
    overview = tools["get_market_overview"]({
        "investigation_id": record["investigation_id"],
    })
    assert overview["attribution"] == report.data["attribution"]
    liquidity = tools["get_liquidity_observations"]({
        "investigation_id": record["investigation_id"],
    })
    assert liquidity["attribution"] == report.data["attribution"]
