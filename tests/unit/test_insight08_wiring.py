"""Tests for the insight-08 wiring (report + service layers).

The four reads themselves are unit-tested in
``tests/unit/test_insight08_*.py``; these tests prove the wiring
only: the records reach ``build_report`` and land as §10 facts
with the written disclaimer, the records are stored verbatim in
the report JSON, and the service collectors never raise. Fixtures
are the saved live responses (see ``IMPLEMENT_REPORT.md``); the
tests use stub clients only. They are NOT historical validation.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tailproof.experiments.evidence import EvidenceStore
from tailproof.identity.dev_holding import resolve_dev_holding
from tailproof.identity.token_extensions import resolve_token_extensions
from tailproof.identity.top_trader_flow import resolve_top_trader_flow
from tailproof.identity.underused_evidence import (
    UNDERUSED_EVIDENCE_DISCLAIMER,
    UNDERUSED_EVIDENCE_FACT_IDS,
)
from tailproof.identity.wash_tape import resolve_wash_tape
from tailproof.report import (
    FORBIDDEN_VERDICTS,
    build_report,
)
from tailproof.service import (
    _collect_dev_holding,
    _collect_token_extensions,
    _collect_top_trader_flow,
    _collect_wash_tape,
    check_mint,
)
from test_route4_risk_facts import (
    FORBIDDEN_SECTION_STRINGS,
    _largest_accounts,
    _market,
    _mint_info,
    _observation,
    _resolution,
)
from test_transfer_trace_service import (
    FakeDas,
    StubCoinGecko,
    StubRpc,
)

FIXTURES = Path(__file__).parent / "fixtures" / "insight08"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
GENERATED_AT = "2026-12-09T07:24:00Z"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _job_records():
    """The four JOB records, resolved from the saved fixtures."""
    extensions = resolve_token_extensions(
        _FakeRpc(_load("mint_account_job_2026-12-09.json")),
        JOB_MINT, observed_at=GENERATED_AT,
    )
    top_traders = resolve_top_trader_flow(
        None, JOB_MINT, observed_at=GENERATED_AT,
        request=lambda method, path: (
            _load("top_traders_job_2026-12-09.json")["body"]
        ),
    )
    dev_holding = resolve_dev_holding(
        None, JOB_POOL, mint=JOB_MINT, observed_at=GENERATED_AT,
        request=lambda method, path: (
            _load("pool_info_job_2026-12-09.json")["body"]
        ),
    )
    wash_tape = resolve_wash_tape(
        JOB_POOL,
        fetch_trades=lambda pool: _load("pool_trades_job_2026-12-09.json"),
        observed_at=GENERATED_AT,
    )
    return extensions, top_traders, dev_holding, wash_tape


class _FakeRpc:
    def __init__(self, body: dict):
        self.body = body

    def get_account_info(self, address):
        return self.body["result"]["value"]


class _RaisingRpc:
    def get_account_info(self, address):
        raise RuntimeError("RPC unavailable")


class _NoMethodRpc:
    """RPC stub with no get_account_info: no lookup can run."""


class _FakeCoinGecko:
    """CoinGecko stub whose _request serves the saved fixtures."""

    def __init__(self, *, fail=False):
        self.fail = fail
        self.paths: list[str] = []

    def _request(self, method, path):
        self.paths.append(path)
        if self.fail:
            raise RuntimeError("CoinGecko unavailable")
        if path.endswith("/top_traders"):
            return _load("top_traders_job_2026-12-09.json")["body"]
        if path.endswith("/info"):
            return _load("pool_info_job_2026-12-09.json")["body"]
        raise AssertionError(f"unexpected CoinGecko path {path}")


class _NoMethodCoinGecko:
    """CoinGecko stub with no _request: no lookup can run."""


def _report(*, records=None):
    kwargs = {}
    if records is not None:
        kwargs = {
            "token_extensions": records[0],
            "top_trader_flow": records[1],
            "dev_holding": records[2],
            "wash_tape": records[3],
        }
    return build_report(
        resolution=_resolution(),
        market_summaries=[_market()],
        observations=[_observation()],
        evidence_entries=[], errors=[],
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
        generated_at=GENERATED_AT,
        **kwargs,
    )


def _section_10(report):
    """The §10 Markdown slice (up to §11; §11/§12 follow it
    before the attribution footer, and §12's required wording —
    surviving a challenge never means safe — is outside this
    section's forbidden-language scope)."""
    text = report.markdown
    start = text.index("## 10. Risk-relevant facts")
    end = text.index("## 11. Source disagreements", start)
    return text[start:end]


def _fact(report, fact_id):
    return next(
        f for f in report.data["risk_facts"] if f["id"] == fact_id
    )


def _check_no_forbidden_in_section(report, *, where):
    text = _section_10(report).lower()
    text += json.dumps(report.data["risk_facts"], default=str).lower()
    for banned in FORBIDDEN_SECTION_STRINGS:
        assert banned not in text, f"{where}: forbidden phrase {banned!r}"
    for banned in FORBIDDEN_VERDICTS:
        assert banned.lower() not in text, (
            f"{where}: forbidden verdict {banned!r}")


# -- report level ---------------------------------------------------------

def test_wired_facts_land_in_risk_facts_and_json():
    """All four records become §10 facts (appended in lane order
    after the Route 4 facts), the disclaimer is in the §10
    intro, and the records are stored verbatim under
    ``underused_evidence``."""
    records = _job_records()
    report = _report(records=records)
    facts = report.data["risk_facts"]
    assert [f["id"] for f in facts][-4:] == list(
        UNDERUSED_EVIDENCE_FACT_IDS
    )
    assert _fact(report, "token_extensions")["classification"] == (
        "VERIFIED"
    )
    assert "permanent delegate: absent" in (
        _fact(report, "token_extensions")["value"]
    )
    assert _fact(report, "top_trader_flow")["classification"] == (
        "OBSERVED"
    )
    assert "2 of 10 show outflow-only flow" in (
        _fact(report, "top_trader_flow")["value"]
    )
    assert _fact(report, "dev_holding")["classification"] == "OBSERVED"
    assert "1.04% of supply" in _fact(report, "dev_holding")["value"]
    assert _fact(report, "wash_tape")["classification"] == "OBSERVED"
    assert "300 recent trades" in _fact(report, "wash_tape")["value"]
    for fact in facts[-4:]:
        assert fact["observed_at_utc"] == GENERATED_AT
        assert f"### {fact['subject']}" in _section_10(report)
    section = _section_10(report)
    assert UNDERUSED_EVIDENCE_DISCLAIMER in section
    stored = report.data["underused_evidence"]
    assert stored["token_extensions"] == records[0]
    assert stored["top_trader_flow"] == records[1]
    assert stored["dev_holding"] == records[2]
    assert stored["wash_tape"] == records[3]
    _check_no_forbidden_in_section(report, where="wired facts")


def test_unrun_reads_render_unknown_with_disclaimer():
    """No records passed: four UNKNOWN facts with the not-run
    reason, the disclaimer still present, ``underused_evidence``
    stored with None values."""
    report = _report()
    for fact_id in UNDERUSED_EVIDENCE_FACT_IDS:
        fact = _fact(report, fact_id)
        assert fact["classification"] == "UNKNOWN"
        assert "no " in fact["value"] and "lookup ran" in fact["value"]
    assert UNDERUSED_EVIDENCE_DISCLAIMER in _section_10(report)
    assert report.data["underused_evidence"] == {
        "token_extensions": None,
        "top_trader_flow": None,
        "dev_holding": None,
        "wash_tape": None,
    }
    _check_no_forbidden_in_section(report, where="unrun reads")


def test_failed_and_blocked_records_render_unknown_with_reason():
    """Failed / blocked reads degrade to UNKNOWN with the reason
    stated, never a crash."""
    extensions = resolve_token_extensions(
        _RaisingRpc(), JOB_MINT, observed_at=GENERATED_AT,
    )
    assert extensions["status"] == "failed"
    top_traders = resolve_top_trader_flow(
        _FakeCoinGecko(fail=True), JOB_MINT,
        observed_at=GENERATED_AT,
    )
    assert top_traders["status"] == "failed"
    report = _report(records=(
        extensions, top_traders, None, None,
    ))
    fact = _fact(report, "token_extensions")
    assert fact["classification"] == "UNKNOWN"
    assert "getAccountInfo failed" in fact["value"]
    fact = _fact(report, "top_trader_flow")
    assert fact["classification"] == "UNKNOWN"
    assert "top-trader lookup failed" in fact["value"]
    _check_no_forbidden_in_section(report, where="failed reads")


def test_forbidden_verdict_assertion_covers_wired_facts(monkeypatch):
    """The existing forbidden-verdict assertion runs over the
    appended facts too: a wired fact carrying a forbidden
    verdict fails the report build."""
    import tailproof.report as report_module

    def _poisoned(*, token_extensions=None, top_trader_flow=None,
                  dev_holding=None, wash_tape=None, generated_at):
        return [{
            "id": "token_extensions",
            "subject": "Token-2022 extensions",
            "classification": "UNKNOWN",
            "value": "LOWER CONCERN",
            "address": None,
            "evidence": "test",
            "observed_at_utc": generated_at,
            "means": "test",
            "does_not_establish": "test",
        }]

    monkeypatch.setattr(
        report_module, "build_underused_evidence_facts", _poisoned,
    )
    with pytest.raises(
        AssertionError, match="risk facts must never claim a risk tier",
    ):
        _report()


# -- service collectors ---------------------------------------------------

def test_collect_token_extensions_complete_and_failed():
    record = _collect_token_extensions(
        _FakeRpc(_load("mint_account_job_2026-12-09.json")), JOB_MINT,
    )
    assert record["status"] == "complete"
    assert record["program"] == "token-2022"
    assert record["audited"]["permanent_delegate"]["present"] is False
    # A raising RPC never raises out of the collector: the
    # failure is a record with the status and reason stated
    # (the resolver's own failed record, with the cause).
    failed = _collect_token_extensions(_RaisingRpc(), JOB_MINT)
    assert failed["status"] == "failed"
    assert failed["mint"] == JOB_MINT
    assert "getAccountInfo failed" in failed["error"]
    # A client without the lookup means no lookup ran.
    assert _collect_token_extensions(_NoMethodRpc(), JOB_MINT) is None
    assert _collect_token_extensions(None, JOB_MINT) is None


def test_collect_top_trader_flow_complete_and_failed():
    record = _collect_top_trader_flow(_FakeCoinGecko(), JOB_MINT)
    assert record["status"] == "complete"
    assert record["trader_count"] == 10
    assert record["outflow_only_count"] == 2
    failed = _collect_top_trader_flow(
        _FakeCoinGecko(fail=True), JOB_MINT,
    )
    assert failed["status"] == "failed"
    assert failed["mint"] == JOB_MINT
    assert "top_traders lookup failed" in failed["error"]
    assert _collect_top_trader_flow(None, JOB_MINT) is None
    assert _collect_top_trader_flow(
        _NoMethodCoinGecko(), JOB_MINT) is None


def test_collect_dev_holding_complete_and_failed():
    record = _collect_dev_holding(
        _FakeCoinGecko(), JOB_POOL, mint=JOB_MINT,
    )
    assert record["status"] == "complete"
    assert record["developer_holding_known"] is True
    assert record["developer_holding_percentage"] == 1.04
    assert record["developer_address"] == (
        "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
    )
    failed = _collect_dev_holding(
        _FakeCoinGecko(fail=True), JOB_POOL, mint=JOB_MINT,
    )
    assert failed["status"] == "failed"
    assert failed["pool"] == JOB_POOL
    assert "pool info lookup failed" in failed["error"]
    # No pool to query means no lookup ran.
    assert _collect_dev_holding(
        _FakeCoinGecko(), None, mint=JOB_MINT) is None
    assert _collect_dev_holding(None, JOB_POOL, mint=JOB_MINT) is None


def test_collect_wash_tape_complete_and_failed():
    record = _collect_wash_tape(
        JOB_POOL,
        fetch_trades=lambda pool: _load("pool_trades_job_2026-12-09.json"),
    )
    assert record["status"] == "complete"
    assert record["trade_count"] == 300
    assert record["wallet_count"] == 77
    assert record["both_direction_wallets"] == 54
    assert record["wash_trading"] == "not_established"
    assert record["detection"] == "deferred"

    def _raising(pool):
        raise RuntimeError("GeckoTerminal unavailable")

    failed = _collect_wash_tape(JOB_POOL, fetch_trades=_raising)
    assert failed["status"] == "failed"
    assert failed["pool"] == JOB_POOL
    assert "pool trades lookup failed" in failed["error"]
    # The failed record still states the non-establishment.
    assert failed["wash_trading"] == "not_established"
    assert failed["detection"] == "deferred"
    assert _collect_wash_tape(None) is None


def test_collectors_record_unexpected_resolver_raise(monkeypatch):
    """If a resolver itself raises (a bug, not a provider
    failure), the collector still never raises: it returns a
    failed record with the status and reason stated."""
    import tailproof.service as service_module

    def _boom(*args, **kwargs):
        raise RuntimeError("unexpected resolver failure")

    monkeypatch.setattr(
        service_module, "resolve_token_extensions", _boom)
    failed = _collect_token_extensions(_FakeRpc({}), JOB_MINT)
    assert failed["status"] == "failed"
    assert failed["error"] == "Token-2022 extensions lookup failed"

    monkeypatch.setattr(
        service_module, "resolve_top_trader_flow", _boom)
    failed = _collect_top_trader_flow(_FakeCoinGecko(), JOB_MINT)
    assert failed["status"] == "failed"
    assert failed["error"] == "top-trader lookup failed"

    monkeypatch.setattr(
        service_module, "resolve_dev_holding", _boom)
    failed = _collect_dev_holding(
        _FakeCoinGecko(), JOB_POOL, mint=JOB_MINT)
    assert failed["status"] == "failed"
    assert failed["error"] == "developer-holding lookup failed"

    monkeypatch.setattr(service_module, "resolve_wash_tape", _boom)
    failed = _collect_wash_tape(JOB_POOL)
    assert failed["status"] == "failed"
    assert failed["error"] == "pool-trade flow lookup failed"
    assert failed["wash_trading"] == "not_established"
    assert failed["detection"] == "deferred"


# -- check_mint: normal + degraded paths ----------------------------------

class _RpcWithMintInfo(StubRpc):
    """Stub RPC with the mint's getAccountInfo (JOB fixture)."""

    def get_account_info(self, address):
        return _load(
            "mint_account_job_2026-12-09.json")["result"]["value"]


class _CgWithRequest(StubCoinGecko):
    """Stub CoinGecko (identified-only pool) with _request serving
    the saved top-traders / pool-info fixtures."""

    def _request(self, method, path):
        if path.endswith("/top_traders"):
            return _load("top_traders_job_2026-12-09.json")["body"]
        if path.endswith("/info"):
            return _load("pool_info_job_2026-12-09.json")["body"]
        raise AssertionError(f"unexpected CoinGecko path {path}")


def test_check_mint_normal_path_wires_underused_evidence(tmp_path):
    """No-measurable-pool path: the RPC + CoinGecko reads run and
    reach the report; the pool-dependent reads do not run (no
    selected pool) and render UNKNOWN."""
    cg = _CgWithRequest()
    rpc = _RpcWithMintInfo()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
    )
    assert outcome.status == "completed"
    stored = outcome.report.data["underused_evidence"]
    assert stored["token_extensions"]["status"] == "complete"
    assert stored["token_extensions"]["program"] == "token-2022"
    assert stored["top_trader_flow"]["status"] == "complete"
    assert stored["top_trader_flow"]["outflow_only_count"] == 2
    assert stored["dev_holding"] is None
    assert stored["wash_tape"] is None
    facts = {
        f["id"]: f for f in outcome.report.data["risk_facts"]
    }
    assert facts["token_extensions"]["classification"] == "VERIFIED"
    assert facts["top_trader_flow"]["classification"] == "OBSERVED"
    assert facts["dev_holding"]["classification"] == "UNKNOWN"
    assert "no developer-holding lookup ran" in (
        facts["dev_holding"]["value"]
    )
    assert facts["wash_tape"]["classification"] == "UNKNOWN"
    assert "no pool-trade flow lookup ran" in (
        facts["wash_tape"]["value"]
    )
    assert UNDERUSED_EVIDENCE_DISCLAIMER in outcome.report.markdown
    _check_no_forbidden_in_section(
        outcome.report, where="check_mint normal path")


def test_check_mint_degraded_path_wires_extensions_only(tmp_path):
    """Degraded path (no CoinGecko): only the RPC-only
    extensions audit runs; the CoinGecko reads and the
    pool-trade flow do not run."""
    rpc = _RpcWithMintInfo()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=None, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
        coingecko_block_reason="budget block",
    )
    # No get_program_accounts on the stub: the legacy
    # could_not_run path — but the extensions audit still ran
    # (RPC only).
    assert outcome.status == "could_not_run"
    stored = outcome.report.data["underused_evidence"]
    assert stored["token_extensions"]["status"] == "complete"
    assert stored["top_trader_flow"] is None
    assert stored["dev_holding"] is None
    assert stored["wash_tape"] is None
    facts = {
        f["id"]: f for f in outcome.report.data["risk_facts"]
    }
    assert facts["token_extensions"]["classification"] == "VERIFIED"
    assert facts["top_trader_flow"]["classification"] == "UNKNOWN"
    assert "no top-trader lookup ran" in (
        facts["top_trader_flow"]["value"]
    )
    assert UNDERUSED_EVIDENCE_DISCLAIMER in outcome.report.markdown
