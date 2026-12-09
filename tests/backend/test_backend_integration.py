"""Backend-integration completion tests (BEI-2026-12-04-01).

Covers the eight uncommitted files on fix/backend-integration:
could_not_run propagation, report file refs, structured findings,
on-chain locators, resolution counts/pages, mint validation moved
to the identity leaf, and the D-28.7 accounting enforcement.

The CoinGecko freeze guard that this file used to test was REMOVED
(founder decision 1, revised 4 Dec 2026, FD-2026-12-04-05):
CoinGecko must never be deliberately blocked, frozen or disabled.
Budget enforcement is the circuit breaker, not a freeze.

All fixtures are SYNTHETIC or the seeded JOB record; no live
CoinGecko calls are made.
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
from backend.engine import run_investigation
from backend.investigation_starter import _plain_investigation_error
from backend.main import create_app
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


# -- no freeze guard: runs proceed without the env var ---------------------
# (Founder decision 1, revised 4 Dec 2026, FD-2026-12-04-05: the
# CoinGecko freeze guard was REMOVED. CoinGecko must never be
# deliberately blocked, frozen or disabled; budget enforcement is
# the circuit breaker. The old tests asserting the guard refused
# runs were deleted with it.)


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
    # No TAILPROOF_ALLOW_LIVE_COINGECKO needed: the run proceeds
    # without it (and with it set to any value — the variable is
    # ignored now). The stub proves the no-freeze behaviour.
    monkeypatch.delenv("TAILPROOF_ALLOW_LIVE_COINGECKO", raising=False)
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
                         market_checkpoint_dir=None, geckoterminal=None,
                         jupiter=None,
                         jupiter_tokens=None,
                         creator_checkpoint_dir=None,
                         prior_creator_record=None,
                         prior_census_record=None,
                         prior_owner_scan_record=None,
                         prior_trace_record=None,
                         prior_pool_creations_record=None,
                         prior_originality_record=None):
        assert market_checkpoint_dir is not None
        assert creator_checkpoint_dir is not None
        # Route 3: the engine passes a real GeckoTerminal client on
        # the non-blocked path (zero CoinGecko cost cross-check).
        assert geckoterminal is not None
        # Insight 04: the engine passes a real Jupiter client on
        # the non-blocked path (keyless exit-quote simulation).
        assert jupiter is not None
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


# -- plain-language error mapping (backend/main.py) ------------------------
# (The frozen-error branch was deleted with the freeze guard.)


def test_plain_investigation_error_maps_unknown_to_generic():
    """An unknown failure maps to the generic kind, never raw text."""
    text = _plain_investigation_error(
        RuntimeError("raw detail that must never leak")
    )
    assert text == (
        "This investigation failed before a report could be produced."
    )
    assert "raw detail" not in text
    assert "RuntimeError" not in text


def test_api_failed_investigation_marks_failed_with_plain_message(tmp_path):
    """A failing run fails the record with plain language, no raw text."""
    # Seed a known usage (BRK-2026-12-04-01/02): the budget gate
    # reads the usage cache only, so the gate must pass here for
    # the stub runner's error to reach the record. Seeding mirrors
    # test_api.py / test_assistant.py; conftest clears the cache
    # after the test.
    with engine_mod._key_cache_lock:
        engine_mod._key_cache["value"] = {"used": 4723, "limit": 500000}
        engine_mod._key_cache["at"] = time.monotonic()

    def _failing_runner(mint, pool):
        raise RuntimeError("raw detail that must never leak")

    app = create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=_failing_runner,
    )
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "failed"
    assert record["error"] == (
        "This investigation failed before a report could be produced."
    )
    assert "raw detail" not in record["error"]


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


def test_liquidity_observation_walk_rows_examined_in_to_dict():
    # Validator-584-fact: the vault-walk row count rides on the
    # observation as walk_rows_examined — None when no walk ran
    # (failed measurement, or a record predating the field), the
    # count when one did.
    obs = _observation()
    assert obs.to_dict()["walk_rows_examined"] is None
    obs.walk_rows_examined = 584
    assert obs.to_dict()["walk_rows_examined"] == 584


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


_MISSING = object()


class _StubRpc:
    def __init__(self, tx, *, mint_info=_MISSING, largest_accounts=_MISSING):
        self._tx = tx
        self._mint_info = mint_info
        self._largest_accounts = largest_accounts

    def call(self, method, params):
        assert method == "getSignaturesForAddress"
        return []

    def get_transaction(self, signature, **kw):
        return self._tx

    def get_mint_info(self, mint):
        # B7: the normal path collects the independent on-chain
        # mint facts. A stub built without mint_info simulates
        # an RPC client without the lookup (getattr finds it
        # here, so _MISSING is returned as None info).
        if self._mint_info is _MISSING:
            return None
        return self._mint_info

    def get_token_largest_accounts(self, mint):
        # Route 1: same _MISSING convention — a stub built
        # without largest_accounts simulates a lookup that
        # returns nothing (recorded as an unreturned lookup).
        if self._largest_accounts is _MISSING:
            return None
        return self._largest_accounts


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


def _b7_mint_info():
    return {
        "supply": 1_000_000_000,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": None,
        "freeze_authority": None,
        "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def test_check_mint_normal_path_carries_solana_mint(tmp_path):
    """B7: the normal CoinGecko path collects the independent
    on-chain mint facts (run-3 §3D) — the report carries
    solana_mint when the RPC provides it. solana_pools stays
    []: no Solana pool discovery runs in the normal path, and
    the boundary vault balances are not current
    getProgramAccounts discoveries, so they must not be shaped
    into SolanaPool entries.
    """
    cg = _StubCoinGecko()
    rpc = _StubRpc(_stub_tx(JOB_POOL), mint_info=_b7_mint_info())
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    data = outcome.report.data
    assert data["solana_mint"] is not None
    assert data["solana_mint"]["supply"] == 1_000_000_000
    assert data["solana_mint"]["decimals"] == 6
    assert data["solana_mint"]["is_initialized"] is True
    assert data["solana_pools"] == []


def test_check_mint_normal_path_without_mint_lookup_keeps_none(tmp_path):
    """B7: when the RPC client has no get_mint_info lookup the
    normal-path report keeps solana_mint None — nothing is
    invented. (The stub returns None info here, which the
    collector records as an unestablished mint account.)
    """
    cg = _StubCoinGecko()
    rpc = _StubRpc(_stub_tx(JOB_POOL))  # no mint_info supplied
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    data = outcome.report.data
    assert data["solana_mint"] == {
        "error": "Solana mint account was not established"
    }
    assert data["solana_pools"] == []


def test_check_mint_normal_path_without_get_mint_info_method(tmp_path):
    """B7: an RPC object with no get_mint_info attribute at all
    leaves solana_mint None — the collector's getattr guard,
    same as the degraded path.
    """
    cg = _StubCoinGecko()

    class _BareRpc(_StubRpc):
        get_mint_info = None  # not callable: no lookup available

    rpc = _BareRpc(_stub_tx(JOB_POOL))
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert outcome.report.data["solana_mint"] is None
    assert outcome.report.data["solana_pools"] == []


def _route1_largest_accounts():
    # Amounts fit _b7_mint_info supply (1,000,000,000 raw units):
    # 264,092,760 -> 26.4093%, 100,000,000 -> 10.0%.
    return {
        "slot": 462590060,
        "accounts": [
            {"address": TOK_VAULT, "amount": 264_092_760,
             "decimals": 6, "ui_amount": 264.09276},
            {"address": "HolderAddr2222222222222222222222222222222",
             "amount": 100_000_000, "decimals": 6,
             "ui_amount": 100.0},
        ],
    }


def test_check_mint_normal_path_carries_largest_accounts(tmp_path):
    """Route 1: the normal CoinGecko path collects the top-20
    token accounts (one RPC call, zero CoinGecko cost) and the
    report carries them with shares of supply and the measured
    pool's token vault labelled."""
    cg = _StubCoinGecko()
    rpc = _StubRpc(
        _stub_tx(JOB_POOL), mint_info=_b7_mint_info(),
        largest_accounts=_route1_largest_accounts(),
    )
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    data = outcome.report.data
    largest = data["largest_accounts"]
    assert largest["accounts_returned"] == 2
    assert largest["total_share_of_supply_pct"] == 36.4093
    assert largest["accounts"][0]["share_of_supply_pct"] == 26.4093
    assert largest["accounts"][0]["is_pool_vault"] is True
    assert largest["accounts"][1]["is_pool_vault"] is False
    assert "Largest token accounts (includes pool vaults)" in (
        outcome.report.markdown
    )
    assert "Holder count is UNKNOWN" in outcome.report.markdown
    # Markdown and structured findings agree, including the new one.
    labels = _markdown_finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]
    subjects = [f["subject"] for f in data["findings"]]
    assert "largest token accounts (Solana RPC)" in subjects


def test_check_mint_largest_accounts_failure_is_unknown_not_crash(tmp_path):
    """Route 1: an RPC failure on the largest-accounts lookup is
    recorded as UNKNOWN — the investigation still completes and
    no account list is reported."""
    cg = _StubCoinGecko()

    class _FailingLargestRpc(_StubRpc):
        def get_token_largest_accounts(self, mint):
            raise RuntimeError("RPC down")

    rpc = _FailingLargestRpc(
        _stub_tx(JOB_POOL), mint_info=_b7_mint_info()
    )
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    data = outcome.report.data
    assert data["largest_accounts"] == {
        "error": "Largest token accounts lookup failed"
    }
    finding = next(
        f for f in data["findings"]
        if f["subject"] == "largest token accounts (Solana RPC)"
    )
    assert finding["label"] == "UNKNOWN"
    assert "Largest token accounts are UNKNOWN" in outcome.report.markdown


def test_check_mint_without_largest_accounts_method_keeps_none(tmp_path):
    """Route 1: an RPC object with no get_token_largest_accounts
    attribute at all leaves largest_accounts None — the
    collector's getattr guard, same as the mint-facts path."""
    cg = _StubCoinGecko()

    class _BareRpc(_StubRpc):
        get_token_largest_accounts = None  # not callable

    rpc = _BareRpc(_stub_tx(JOB_POOL), mint_info=_b7_mint_info())
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert outcome.report.data["largest_accounts"] is None
