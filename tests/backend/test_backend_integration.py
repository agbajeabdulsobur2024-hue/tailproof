"""Backend-integration completion tests (BEI-2026-12-04-01).

Covers the eight uncommitted files on fix/backend-integration:
the CoinGecko freeze guard, could_not_run propagation, report
file refs, structured findings, on-chain locators, resolution
counts/pages, mint validation moved to the identity leaf, and the
D-28.7 accounting enforcement.

All fixtures are SYNTHETIC or the seeded JOB record; no live
CoinGecko calls are made. The freeze guard's allowed path is
exercised with stubbed clients only — a real live run is the only
true proof of the allowed path and is forbidden while frozen.
"""

from __future__ import annotations

import time
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import backend.engine as engine_mod
import backend.main as main_module
from backend.config import BackendConfig
from backend.engine import (
    COINGECKO_FROZEN_MESSAGE,
    CoinGeckoFrozenError,
    live_coingecko_allowed,
    run_investigation,
)
from backend.main import _plain_investigation_error, create_app
from backend.store import MemoryStore
from tailproof.experiments.evidence import EvidenceStore
from tailproof.identity.lineage import (
    Confidence,
    PoolRecord,
    TokenRecord,
    assess_confidence,
    validate_mint_address,
)
from tailproof.identity.resolve import (
    DiscoveredPool,
    TokenResolution,
    resolve_token,
)
from tailproof.liquidity.route_c import WSOL_MINT
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
    Trade,
    TradesResult,
)
from tailproof.report import LiquidityObservation, build_report
from tailproof.service import check_mint
from test_api import (
    JOB_BOUNDARY_TX,
    JOB_MINT,
    JOB_POOL,
    _poll_completed,
    _test_config,
)

WSOL = "So11111111111111111111111111111111111111112"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


# -- freeze guard (backend/engine.py) ----------------------------------------


def test_live_coingecko_allowed_only_exact_1(monkeypatch):
    monkeypatch.delenv("TAILPROOF_ALLOW_LIVE_COINGECKO", raising=False)
    assert live_coingecko_allowed() is False
    monkeypatch.setenv("TAILPROOF_ALLOW_LIVE_COINGECKO", "1")
    assert live_coingecko_allowed() is True
    for value in ("0", "yes", "true", "", " 1"):
        monkeypatch.setenv("TAILPROOF_ALLOW_LIVE_COINGECKO", value)
        assert live_coingecko_allowed() is False, value


def test_run_investigation_refuses_before_any_client_is_built(
    tmp_path, monkeypatch
):
    """Frozen: the guard raises before load_config/build_client."""
    monkeypatch.delenv("TAILPROOF_ALLOW_LIVE_COINGECKO", raising=False)
    called = []

    def _must_not_be_called(name):
        def _fake(*args, **kwargs):
            called.append(name)
            raise AssertionError(f"{name} must not be called while frozen")

        return _fake

    monkeypatch.setattr(
        engine_mod, "load_config", _must_not_be_called("load_config")
    )
    monkeypatch.setattr(
        engine_mod, "build_client", _must_not_be_called("build_client")
    )
    monkeypatch.setattr(
        engine_mod, "SolanaRpcClient",
        _must_not_be_called("SolanaRpcClient"),
    )
    monkeypatch.setattr(
        engine_mod, "EvidenceStore", _must_not_be_called("EvidenceStore")
    )
    monkeypatch.setattr(
        engine_mod, "check_mint", _must_not_be_called("check_mint")
    )
    with pytest.raises(CoinGeckoFrozenError) as excinfo:
        run_investigation(JOB_MINT, None, _test_config(tmp_path))
    assert str(excinfo.value) == COINGECKO_FROZEN_MESSAGE
    assert called == []


class _UsageClient:
    """Fake CoinGecko client with a controllable call count."""

    def __init__(self):
        self.calls = 10

    def usage_summary(self):
        return {"total_calls": self.calls}


def _fake_outcome(*, status, exit_code, report_entries):
    return SimpleNamespace(
        report=SimpleNamespace(
            verdict="Checks run.",
            verdict_reason="reason",
            markdown="# report",
            data={"mint": JOB_MINT},
        ),
        selected_pool=None,
        evidence_entries=[{"filename": "a.md", "sha256": "b" * 64}],
        status=status,
        exit_code=exit_code,
        report_entries=report_entries,
    )


def _stub_run(monkeypatch, outcome, client):
    monkeypatch.setenv("TAILPROOF_ALLOW_LIVE_COINGECKO", "1")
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

    def _fake_check_mint(mint, *, coingecko, rpc, store, pool, progress,
                         market_checkpoint_dir=None):
        assert market_checkpoint_dir is not None
        coingecko.calls = 25  # 15 calls during the run
        return outcome

    monkeypatch.setattr(engine_mod, "check_mint", _fake_check_mint)


def test_run_investigation_propagates_could_not_run(tmp_path, monkeypatch):
    """Pool-discovery failure is reported, not hidden as completed."""
    client = _UsageClient()
    entries = (
        {"filename": "a.md", "sha256": "a" * 64,
         "timestamp": "2026-12-04T00:00:00Z"},
        {"filename": "a.json", "sha256": "b" * 64,
         "timestamp": "2026-12-04T00:00:00Z"},
    )
    outcome = _fake_outcome(
        status="could_not_run", exit_code=2, report_entries=entries
    )
    _stub_run(monkeypatch, outcome, client)
    result = run_investigation(JOB_MINT, JOB_POOL, _test_config(tmp_path))
    assert result["status"] == "could_not_run"
    assert result["exit_code"] == 2
    assert result["pool"] == JOB_POOL
    assert result["report_entries"] == list(entries)
    assert result["coingecko_calls_this_run"] == 15
    assert result["error"] is None


def test_run_investigation_completed_with_no_report_entries(
    tmp_path, monkeypatch
):
    client = _UsageClient()
    outcome = _fake_outcome(
        status="completed", exit_code=0, report_entries=None
    )
    _stub_run(monkeypatch, outcome, client)
    result = run_investigation(JOB_MINT, None, _test_config(tmp_path))
    assert result["status"] == "completed"
    assert result["exit_code"] == 0
    assert result["report_entries"] == []
    assert result["coingecko_calls_this_run"] == 15


# -- plain-language frozen error (backend/main.py) ----------------------------


def test_plain_investigation_error_maps_frozen_to_plain_language():
    text = _plain_investigation_error(
        CoinGeckoFrozenError("raw detail that must never leak")
    )
    assert text == COINGECKO_FROZEN_MESSAGE
    assert "CoinGeckoFrozenError" not in text
    assert "raw detail" not in text
    # Unrelated failures keep the generic kind, not the frozen text.
    assert _plain_investigation_error(RuntimeError("boom")) == (
        "This investigation failed before a report could be produced."
    )


def test_api_frozen_investigation_marks_failed_with_plain_message(tmp_path):
    """A frozen run fails the record with plain language, no raw text."""
    # Seed a known usage (BRK-2026-12-04-01/02): the budget gate
    # reads the usage cache only, so the gate must pass here for
    # the stub runner's freeze error to reach the record. The live
    # read this test used to monkeypatch cannot pass the gate —
    # the reconciled breaker never performs a live read in this
    # path. Seeding mirrors test_api.py / test_assistant.py;
    # conftest clears the cache after the test.
    with engine_mod._key_cache_lock:
        engine_mod._key_cache["value"] = {"used": 4723, "limit": 500000}
        engine_mod._key_cache["at"] = time.monotonic()

    def _frozen_runner(mint, pool):
        raise CoinGeckoFrozenError(COINGECKO_FROZEN_MESSAGE)

    app = create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=_frozen_runner,
    )
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "failed"
    assert record["error"] == COINGECKO_FROZEN_MESSAGE
    assert "CoinGeckoFrozenError" not in record["error"]


# -- D-28.7 accounting enforcement (backend/main.py) --------------------------


class _FakeCursor:
    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._conn.executed.append(sql)

    def fetchone(self):
        return (1,)


class _FakeConnection:
    def __init__(self):
        self.executed = []

    def cursor(self):
        return _FakeCursor(self)

    def commit(self):
        pass

    def close(self):
        pass


def _production_config(tmp_path, *, accounting_path):
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url="postgresql://user:pass@localhost:5432/tailproof",
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=accounting_path,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        environment="production",
    )


def test_production_requires_accounting_path(tmp_path, monkeypatch):
    """No durable ledger path: production startup refuses loudly."""
    conn = _FakeConnection()
    monkeypatch.setattr(
        "psycopg.connect", lambda *args, **kwargs: conn
    )
    config = _production_config(tmp_path, accounting_path=None)
    with pytest.raises(RuntimeError) as excinfo:
        create_app(config=config, engine_runner=lambda m, p: {})
    assert "TAILPROOF_ACCOUNTING_PATH" in str(excinfo.value)
    assert "/app/evidence/accounting.json" in str(excinfo.value)


def test_production_with_accounting_path_starts(tmp_path, monkeypatch):
    conn = _FakeConnection()
    monkeypatch.setattr(
        "psycopg.connect", lambda *args, **kwargs: conn
    )
    config = _production_config(
        tmp_path, accounting_path=tmp_path / "accounting.json"
    )
    app = create_app(config=config, engine_runner=lambda m, p: {})
    assert any("CREATE TABLE IF NOT EXISTS" in s for s in conn.executed)
    body = TestClient(app).get("/health").json()
    assert body["store"] == "postgres"


def test_production_injected_store_bypasses_accounting_enforcement(
    tmp_path,
):
    """An explicitly injected store (tests, local dev) bypasses it."""
    config = _production_config(tmp_path, accounting_path=None)
    app = create_app(
        config=config, store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )
    assert TestClient(app).get("/health").json()["store"] == "memory"


def test_production_missing_database_reports_database_url_first(tmp_path):
    """The D-30 store guard still fires before the accounting check."""
    config = BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        environment="production",
    )
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_app(config=config, engine_runner=lambda m, p: {})


# -- mint validation (identity/lineage.py, service re-export) -----------------


def test_validate_mint_address_accepts_real_mints():
    assert validate_mint_address(JOB_MINT) == JOB_MINT
    assert validate_mint_address("  " + JOB_MINT + "  ") == JOB_MINT
    assert validate_mint_address("1" * 32) == "1" * 32


@pytest.mark.parametrize("bad", [
    "",
    "   ",
    None,
    123,
    "1" * 31,
    "1" * 45,
    "0" * 44,  # '0' is not base58
    JOB_MINT[:-1] + "O",  # 'O' is not base58
    JOB_MINT[:-1] + "I",  # 'I' is not base58
    JOB_MINT[:-1] + "l",  # 'l' is not base58
])
def test_validate_mint_address_rejects_bad_mints(bad):
    with pytest.raises(ValueError):
        validate_mint_address(bad)


def test_service_reexports_validate_mint_address():
    from tailproof.service import (
        validate_mint_address as service_validate,
    )

    assert service_validate is validate_mint_address


class _TouchyClient:
    """Fails loudly if any provider method is called."""

    def __getattr__(self, name):
        raise AssertionError(f"provider must not be called: {name}")


def test_resolve_token_rejects_malformed_mint_without_provider_call():
    with pytest.raises(ValueError):
        resolve_token("not-a-mint", _TouchyClient())
    # The guard is the validation, not a dead client: a valid mint
    # reaches the provider (and the touchy client refuses).
    with pytest.raises(AssertionError):
        resolve_token(JOB_MINT, _TouchyClient())


# -- resolution counts + pages_fetched (identity/resolve.py) ------------------


def _pool(address, *, dex, base, quote, created="2026-10-27T19:13:28Z"):
    return DiscoveredPool(
        address=address, name="JOB / SOL", dex=dex,
        base_token_address=base, quote_token_address=quote,
        pool_created_at=created, queried_mint=JOB_MINT,
    )


def _resolution(pools, *, pages_fetched=None):
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side],
    )
    assess_confidence(record)
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=list(pools), pools_complete=True,
        pages_fetched=pages_fetched,
    )


def test_resolution_counts_and_pages_fetched_in_to_dict():
    pools = [
        _pool(JOB_POOL, dex="pumpswap", base=JOB_MINT, quote=WSOL),
        _pool("pool02" + "B" * 38, dex="meteora", base=JOB_MINT,
              quote=WSOL),
        _pool("pool03" + "B" * 38, dex="pumpswap", base="other" + "C" * 39,
              quote=JOB_MINT),
    ]
    resolution = _resolution(pools, pages_fetched=3)
    assert resolution.base_side_count == 2
    assert resolution.quote_side_count == 1
    assert resolution.measurable_count == 1
    assert resolution.identified_only_count == 2
    data = resolution.to_dict()
    assert data["base_side_count"] == 2
    assert data["quote_side_count"] == 1
    assert data["measurable_count"] == 1
    assert data["identified_only_count"] == 2
    assert data["pages_fetched"] == 3


def test_resolve_token_propagates_pages_fetched():
    class _Client:
        def get_token(self, network, mint):
            return {"name": "JOB", "symbol": "JOB", "decimals": 6}

        def get_token_pools(self, mint, **kw):
            return TokenPoolsResult(
                mint=mint,
                pools=[TokenPool(
                    address=JOB_POOL, name="JOB / SOL", dex="pumpswap",
                    base_token_address=JOB_MINT,
                    quote_token_address=WSOL,
                    pool_created_at="2026-10-27T19:13:28Z",
                    queried_mint=JOB_MINT,
                )],
                pages_fetched=3, complete=True,
            )

    resolution = resolve_token(JOB_MINT, _Client())
    assert resolution.pages_fetched == 3
    assert resolution.to_dict()["pages_fetched"] == 3
    assert resolution.measurable_count == 1


# -- structured findings (report.py) ------------------------------------------


def _report_resolution(*, pools=None, confidence=None):
    if pools is None:
        pools = [_pool(JOB_POOL, dex="pumpswap", base=JOB_MINT, quote=WSOL)]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side],
    )
    assess_confidence(record)
    if confidence is not None:
        record.confidence = confidence
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=list(pools), pools_complete=True,
    )


def _observation(*, classification="APPROXIMATE", error=None):
    return LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash=JOB_BOUNDARY_TX,
        boundary_liquidity_usd="131859.82", side_gap_pct="1.45",
        data_quality="ok", classification=classification,
        classification_reasons=["intervening_activity_unchecked"],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=True, deposit_detection_verified=True,
        boundary_verified_onchain_last=True,
        lp_event_count=0, unknown_event_count=0,
        error=error,
        evidence_refs=[
            f"boundary tx {JOB_BOUNDARY_TX}",
            f"pool {JOB_POOL}",
        ],
    )


def _markdown_finding_labels(report):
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


def test_structured_findings_agree_with_markdown_findings():
    """The JSON findings and the §6 Markdown agree in count + order."""
    observations = [
        _observation(classification="EXACT"),
        _observation(classification="APPROXIMATE"),
        _observation(error="measurement failed"),
    ]
    # Distinct pools so each observation reads as its own finding.
    observations[1].pool = "pool02" + "B" * 38
    observations[2].pool = "pool03" + "B" * 38
    report = build_report(
        resolution=_report_resolution(),
        market_summaries=[], observations=observations,
        evidence_entries=[], errors=[],
    )
    findings = report.data["findings"]
    assert _markdown_finding_labels(report) == [f["label"] for f in findings]
    assert [f["label"] for f in findings] == [
        "VERIFIED", "UNKNOWN", "OBSERVED", "VERIFIED", "OBSERVED",
        "UNKNOWN",
    ]
    for finding in findings:
        assert set(finding) == {
            "label", "subject", "text", "evidence_refs", "limitation",
        }
    # The identity finding names its source; it has no stored file.
    assert findings[0]["subject"] == "token identity (mint)"
    assert findings[0]["evidence_refs"] == []
    # C4 F2: originality is a separate UNKNOWN finding, right after
    # the verified identity fact and before the pool set.
    assert findings[1]["subject"] == (
        "whether this mint is the original token or a copycat"
    )
    assert findings[1]["evidence_refs"] == []
    # The EXACT finding carries the observation's real refs.
    exact = findings[3]
    assert exact["subject"] == f"boundary liquidity for {JOB_POOL}"
    assert exact["evidence_refs"] == observations[0].evidence_refs
    assert JOB_BOUNDARY_TX in exact["text"]


def test_structured_findings_unresolved_identity():
    resolution = _report_resolution(
        pools=[], confidence=Confidence.UNRESOLVED
    )
    report = build_report(
        resolution=resolution, market_summaries=[], observations=[],
        evidence_entries=[], errors=[],
    )
    findings = report.data["findings"]
    assert [f["label"] for f in findings] == ["UNKNOWN"]
    assert findings[0]["subject"] == "token identity"
    assert _markdown_finding_labels(report) == ["UNKNOWN"]


# -- on-chain locators (report.py + service.py) --------------------------------


def test_liquidity_observation_locators_in_to_dict():
    obs = _observation()
    assert obs.to_dict()["boundary_slot"] is None
    assert obs.to_dict()["boundary_block_time"] is None
    assert obs.to_dict()["sol_vault"] is None
    assert obs.to_dict()["token_vault"] is None
    obs.boundary_slot = 462590060
    obs.boundary_block_time = 1793214724
    obs.sol_vault = SOL_VAULT
    obs.token_vault = TOK_VAULT
    data = obs.to_dict()
    assert data["boundary_slot"] == 462590060
    assert data["boundary_block_time"] == 1793214724
    assert data["sol_vault"] == SOL_VAULT
    assert data["token_vault"] == TOK_VAULT


class _StubCoinGecko:
    """Minimal CoinGecko-shaped stub for resolve + market + measure."""

    def __init__(self):
        self.trades = [self._trade()]

    def get_token(self, network, mint):
        return {"name": "JOB", "symbol": "JOB", "decimals": 6}

    def get_token_pools(self, mint, **kw):
        return TokenPoolsResult(
            mint=mint,
            pools=[TokenPool(
                address=JOB_POOL, name="JOB / SOL", dex="pumpswap",
                base_token_address=JOB_MINT,
                quote_token_address=WSOL,
                pool_created_at="2026-10-27T19:13:00Z",
                fdv_usd="100000", reserve_in_usd="50000",
                queried_mint=JOB_MINT,
            )],
            pages_fetched=1, complete=True,
        )

    def get_pool(self, network, pool):
        return {"base_token_price_usd": "0.001", "fdv_usd": "100000",
                "reserve_in_usd": "50000"}

    def trades_range(self, pool, from_iso, to_iso, **kw):
        return TradesResult(
            pool=pool, from_iso=from_iso, to_iso=to_iso,
            trades=self.trades, pages_fetched=1,
            total_volume_usd=Decimal("21.89"),
            data_quality="ok", complete=True,
        )

    def last_trade_at_or_before(self, pool, from_iso, to_iso, **kw):
        return self.trades[0] if self.trades else None

    def ohlcv_hourly(self, pool, from_iso, to_iso, **kw):
        raise AssertionError("ohlcv must not be called for pumpswap")

    @staticmethod
    def _trade():
        return Trade(
            tx_hash="sigboundary",
            block_timestamp="2026-10-28T19:12:04Z",
            kind="sell", volume_in_usd=Decimal("21.89"),
            from_token_address=JOB_MINT, to_token_address=WSOL_MINT,
            from_token_amount="9396.663248",
            to_token_amount="0.214635558",
            price_from_in_usd=Decimal("0.002330461028255312"),
            price_to_in_usd=Decimal("102.026699113401249"),
            raw={},
        )


def _stub_tx(owner):
    return {
        "slot": 462590060,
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


class _StubRpc:
    def __init__(self, tx):
        self._tx = tx

    def call(self, method, params):
        assert method == "getSignaturesForAddress"
        return []

    def get_transaction(self, signature, **kw):
        return self._tx


def test_check_mint_carries_onchain_locators_into_report(tmp_path):
    """The boundary slot/time/vaults reach the report JSON, not just
    the raw-tx file in the evidence store."""
    cg = _StubCoinGecko()
    rpc = _StubRpc(_stub_tx(JOB_POOL))
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert len(outcome.observations) == 1
    obs = outcome.observations[0]
    assert obs.boundary_slot == 462590060
    assert obs.boundary_block_time == 1793214724
    assert obs.sol_vault == SOL_VAULT
    assert obs.token_vault == TOK_VAULT
    data = outcome.report.data["liquidity_observations"][0]
    assert data["boundary_slot"] == 462590060
    assert data["boundary_block_time"] == 1793214724
    assert data["sol_vault"] == SOL_VAULT
    assert data["token_vault"] == TOK_VAULT
    # The report's structured findings exist alongside the locators.
    assert outcome.report.data["findings"]
    assert outcome.report_entries is not None
    assert len(outcome.report_entries) == 2
