"""Service-layer tests for the Tailproof milestone (Track B, blueprint
follow-up) — SYNTHETIC fixtures + stub clients only.

Blueprint §5/§23 requires ONE shared intelligence engine: future
interfaces (web, Telegram, API, MCP) must all use the same engine,
and CoinGecko specifics must not leak into business logic or
reporting (raw provider shapes are normalised at the adapter
boundary). Stages 2–7 (LLM, Telegram, MCP, API, monitoring,
comparison) are DEFERRED and are not tested or built here.

Covered:

- the full investigation can be produced by calling the service
  layer directly — resolve -> market -> measure -> classify ->
  report — with stub providers and no CLI subprocess;
- no raw CoinGecko response shape reaches the report (no
  ``attributes`` / ``relationships`` / ``meta`` / ``next_cursor``
  envelope keys in the report JSON; the adapter drops the raw
  record when normalising);
- the milestone modules import no Stage 2–7 machinery (no LLM,
  Telegram, MCP, API-framework or monitoring imports).
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.identity.lineage import Confidence
from tailproof.identity.resolve import resolve_token
from tailproof.liquidity.classifications import attach_classification
from tailproof.liquidity.route_c import (
    WSOL_MINT,
    measure_boundary_liquidity,
)
from tailproof.liquidity.walk import WalkResult
from tailproof.market import MarketSummary, summarize_pool_market
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
    Trade,
)
from tailproof.report import (
    INSUFFICIENT_EVIDENCE,
    LiquidityObservation,
    build_report,
)

REPO = Path(__file__).resolve().parents[2]
WSOL = "So11111111111111111111111111111111111111112"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"

# -- stub providers (duck-typed: the service layer needs no real transport)

class StubCoinGecko:
    """Minimal CoinGecko-shaped stub for resolve + market + measure."""

    def __init__(self, *, token_attrs, pools, trades):
        self._token_attrs = token_attrs
        self._pools = pools
        self._trades = trades
        self.trades_range_calls: list = []
        self.ohlcv_calls: list = []
        self.ohlcv_result = None

    def get_token(self, network, mint):
        return self._token_attrs

    def get_token_pools(self, mint, **kw):
        return TokenPoolsResult(mint=mint, pools=self._pools,
                                pages_fetched=1, complete=True)

    def ohlcv_hourly(self, pool, from_iso, to_iso, **kw):
        self.ohlcv_calls.append((pool, from_iso, to_iso, dict(kw)))
        if self.ohlcv_result is None:
            raise AssertionError(
                "ohlcv_hourly called without a scripted result")
        return self.ohlcv_result

    def get_pool(self, network, pool):
        return {"base_token_price_usd": "0.001", "fdv_usd": "100000",
                "reserve_in_usd": "50000"}

    def trades_range(self, pool, from_iso, to_iso, **kw):
        from tailproof.providers.coingecko.client import TradesResult
        self.trades_range_calls.append((pool, from_iso, to_iso, dict(kw)))
        return TradesResult(pool=pool, from_iso=from_iso, to_iso=to_iso,
                            trades=self._trades, pages_fetched=1,
                            total_volume_usd=Decimal("21.89"),
                            data_quality="ok", complete=True)

    def last_trade_at_or_before(self, pool, from_iso, to_iso, **kw):
        return self._trades[0] if self._trades else None


def _token_pool(address, *, dex, base, quote):
    return TokenPool(address=address, name="JOB / SOL", dex=dex,
                     base_token_address=base, quote_token_address=quote,
                     pool_created_at="2026-10-27T19:13:00Z",
                     fdv_usd="100000", reserve_in_usd="50000",
                     queried_mint=JOB_MINT)


def _trade(*, tx_hash="sigboundary"):
    return Trade(
        tx_hash=tx_hash, block_timestamp="2026-10-28T19:12:04Z",
        kind="sell", volume_in_usd=Decimal("21.89"),
        from_token_address=JOB_MINT, to_token_address=WSOL_MINT,
        from_token_amount="9396.663248", to_token_amount="0.214635558",
        price_from_in_usd=Decimal("0.002330461028255312"),
        price_to_in_usd=Decimal("102.026699113401249"),
        raw={},
    )


def _tx(owner):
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


class StubRpc:
    def __init__(self, tx, *, pages=None):
        self._tx = tx
        self._pages = list(pages) if pages is not None else []
        self.calls_made = 0

    def call(self, method, params):
        assert method == "getSignaturesForAddress"
        self.calls_made += 1
        return self._pages.pop(0) if self._pages else []

    def get_transaction(self, signature, **kw):
        return self._tx


def _stub_walk():
    """An empty-window walk: complete, no in-window txs, pumpswap attested."""
    return WalkResult(
        pool=JOB_POOL, token_mint=JOB_MINT, program="pumpswap",
        boundary_signature="sigboundary", horizon_unix=1793214808,
        rows_seen=0, in_window_signatures=0, pages_fetched=0,
        events=[], lp_event_count=0, unknown_count=0,
        intervening_check_performed=True, intervening_check_partial=False,
        walk_complete=True, walk_reasons=[],
        boundary_verified_onchain_last=True,
        deposit_detection_verified=True,
        deposit_detection_program="pumpswap",
        deposit_detection_evidence=(
            "evidence/route_c_validation_20261203/"
            "pumpswap_deposit_tx_3Vx2b7bC.json"),
        evidence_entries=[])


# -- 1. the investigation, from the service layer directly -----------------

def _stub_clients(*, pools=None, trades=None, token_attrs=None):
    cg = StubCoinGecko(
        token_attrs=token_attrs
        if token_attrs is not None
        else {"name": "JOB", "symbol": "JOB", "decimals": 6},
        pools=pools if pools is not None else [
            _token_pool(JOB_POOL, dex="pumpswap", base=JOB_MINT,
                        quote=WSOL)],
        trades=trades if trades is not None else [_trade()])
    rpc = StubRpc(_tx(JOB_POOL))
    return cg, rpc


def test_full_investigation_via_service_layer_without_cli(tmp_path):
    """One call to the shared engine — ``service.check_mint`` with
    stub providers — runs the whole milestone workflow and stores
    the report. No subprocess, no CLI: a future interface (web,
    Telegram, API, MCP) calls this same function instead of
    rebuilding the investigation."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert outcome.exit_code == 0
    assert outcome.resolution is not None
    assert outcome.resolution.confidence is Confidence.MEDIUM
    assert len(outcome.market_summaries) == 1
    assert outcome.market_summaries[0].volume_usd == Decimal("21.89")
    assert len(outcome.observations) == 1
    # Empty intervening window + complete walk: the measurement
    # classifies EXACT via the empty-window exemption (no in-window
    # vault tx at all, so no deposit detection was needed; the
    # synthetic tx carries no swap instruction, so no program was
    # established for the walk).
    assert outcome.observations[0].classification == "EXACT"
    assert outcome.report is not None
    assert outcome.report.verdict != INSUFFICIENT_EVIDENCE
    assert "no risk conclusion is drawn" in outcome.report.verdict
    for section in ("## 1. Token identity", "## 2. Pool overview",
                    "## 3. Market activity",
                    "## 4. Liquidity observations",
                    "## 5. Relevant on-chain evidence", "## 6. Findings",
                    "## 7. Unknowns and limitations",
                    "## 8. Evidence references"):
        assert section in outcome.report.markdown
    assert outcome.report_entries is not None
    assert store.verify().ok is True
    # The stored JSON is the report data the CLI would have written.
    stored = json.loads(
        (store.root / outcome.report_entries[1]["filename"]).read_text())
    assert stored["liquidity_observations"][0]["classification"] == "EXACT"
    assert stored["verdict"] == outcome.report.verdict


def test_check_mint_passes_market_checkpoint_dir_to_summary(tmp_path):
    """Phase C, C1 wiring: with `market_checkpoint_dir` set, the
    market summary's trades/range call carries a checkpoint path
    under that directory; without it, no checkpoint path is passed
    and behaviour is the original single-shot fetch."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    ckpt_dir = tmp_path / "checkpoints"
    cg, rpc = _stub_clients()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store,
        market_checkpoint_dir=ckpt_dir)
    assert outcome.status == "completed"
    assert outcome.market_summaries[0].volume_usd == Decimal("21.89")
    market_calls = [
        call for call in cg.trades_range_calls
        if call[1] == "2026-10-27T19:13"
        and call[2] == "2026-10-28T19:13:00Z"
    ]
    assert len(market_calls) == 1
    ckpt_path = market_calls[0][3].get("checkpoint_path")
    assert ckpt_path is not None
    assert str(ckpt_path).startswith(str(ckpt_dir))
    # The aggregate was written alongside the (stub-ignored)
    # checkpoint path, so a resumed check would find it.
    assert list(ckpt_dir.glob("market-*.json")) != []

    cg2, rpc2 = _stub_clients()
    store2 = EvidenceStore(tmp_path / "evidence2")
    check_mint(JOB_MINT, coingecko=cg2, rpc=rpc2, store=store2)
    assert all(
        "checkpoint_path" not in call[3]
        for call in cg2.trades_range_calls
    )


def test_check_mint_attempts_ohlcv_for_raydium_pool(tmp_path):
    """Plan §5 test 11 (Raydium half): a Raydium pool's check attempts
    hourly OHLCV once for the measurement window; the new fields
    round-trip through ``to_dict()`` as JSON-safe values."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.providers.coingecko.client import (
        OhlcvCandle,
        OhlcvResult,
    )
    from tailproof.service import check_mint

    cg, rpc = _stub_clients(
        pools=[_token_pool(JOB_POOL, dex="raydium", base=JOB_MINT,
                           quote=WSOL)])
    # One synthetic candle (2026-10-27T20:00Z, the first window
    # bucket); test data only, never a measurement.
    cg.ohlcv_result = OhlcvResult(
        pool=JOB_POOL, from_iso="2026-10-27T19:13",
        to_iso="2026-10-28T19:13:00Z",
        candles=[OhlcvCandle(timestamp_unix=1793131200,
                             open=Decimal("100"), high=Decimal("105"),
                             low=Decimal("95"), close=Decimal("102"),
                             volume_usd=Decimal("10"))],
        status="AVAILABLE", hours_expected=24, candles_received=1,
        missing_hours=23, bad_ohlc=0, pages_fetched=1, calls_made=1)
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert len(cg.ohlcv_calls) == 1
    pool, from_iso, to_iso, _kw = cg.ohlcv_calls[0]
    assert pool == JOB_POOL
    assert from_iso == "2026-10-27T19:13"
    assert to_iso == "2026-10-28T19:13:00Z"
    market = outcome.market_summaries[0]
    assert "available" in market.ohlcv_status
    assert market.ohlcv_candles_received == 1
    assert market.ohlcv_candle_volume_usd == Decimal("10")
    payload = json.loads(json.dumps(market.to_dict()))
    assert payload["ohlcv_candles_received"] == 1
    assert payload["ohlcv_candles"][0]["open"] == "100"
    assert payload["ohlcv_candle_volume_usd"] == "10"


def test_check_mint_skips_ohlcv_for_pumpswap_pool(tmp_path):
    """Plan §5 test 11 (PumpSwap half): a PumpSwap pool's check makes
    zero OHLCV calls and records the honest-unavailable status."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert cg.ohlcv_calls == []
    market = outcome.market_summaries[0]
    assert "pumpswap" in market.ohlcv_status
    assert market.ohlcv_candles is None


def test_check_mint_attempts_geckoterminal_ohlcv_for_pumpswap_pool(tmp_path):
    """PumpSwap + GeckoTerminal client: the check attempts the
    keyless GeckoTerminal OHLCV once for the measurement window
    (zero CoinGecko OHLCV calls) and records the candles OBSERVED
    with source "geckoterminal"; the new fields round-trip through
    ``to_dict()`` as JSON-safe values, and the report carries the
    status line in §3."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.providers.geckoterminal.client import (
        GeckoTerminalOhlcvCandle,
        GeckoTerminalOhlcvResult,
    )
    from tailproof.service import check_mint

    cg, rpc = _stub_clients()
    # Two synthetic candles (creation-hour 19:00 + first whole hour
    # 20:00); test data only, never a measurement.
    gt_result = GeckoTerminalOhlcvResult(
        pool=JOB_POOL, from_iso="2026-10-27T19:13",
        to_iso="2026-10-28T19:13:00Z",
        candles=[
            GeckoTerminalOhlcvCandle(
                timestamp_unix=1793127600, open=Decimal("100"),
                high=Decimal("105"), low=Decimal("95"),
                close=Decimal("102"), volume_usd=Decimal("10")),
            GeckoTerminalOhlcvCandle(
                timestamp_unix=1793131200, open=Decimal("101"),
                high=Decimal("106"), low=Decimal("96"),
                close=Decimal("103"), volume_usd=Decimal("20")),
        ],
        status="AVAILABLE", hours_expected=24, candles_received=2,
        missing_hours=23, bad_ohlc=0, pages_fetched=1, calls_made=1)

    class StubGeckoTerminal:
        def __init__(self):
            self.calls: list = []

        def ohlcv_hourly(self, pool, from_iso, to_iso, **kw):
            self.calls.append((pool, from_iso, to_iso))
            return gt_result

    gt = StubGeckoTerminal()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, geckoterminal=gt)
    assert outcome.status == "completed"
    assert cg.ohlcv_calls == []  # no CoinGecko OHLCV call
    assert len(gt.calls) == 1
    pool, from_iso, to_iso = gt.calls[0]
    assert pool == JOB_POOL
    assert from_iso == "2026-10-27T19:13"
    assert to_iso == "2026-10-28T19:13:00Z"
    market = outcome.market_summaries[0]
    assert "available" in market.ohlcv_status
    assert "GeckoTerminal" in market.ohlcv_status
    assert market.ohlcv_source == "geckoterminal"
    assert market.ohlcv_candles_received == 2
    assert market.ohlcv_first_candle_partial is True
    assert market.ohlcv_candle_volume_usd == Decimal("30")
    payload = json.loads(json.dumps(market.to_dict()))
    assert payload["ohlcv_source"] == "geckoterminal"
    assert payload["ohlcv_first_candle_partial"] is True
    assert payload["ohlcv_candles_received"] == 2
    assert payload["ohlcv_candles"][0]["open"] == "100"
    assert payload["ohlcv_candle_volume_usd"] == "30"
    assert "GeckoTerminal" in outcome.report.markdown


def test_check_mint_raydium_route_c_failure_keeps_plain_error_kind(tmp_path):
    """Rebase hardening (Gemini branch × OHLCV): with a Raydium pool,
    ``dex`` reaches the market summary (OHLCV is attempted once) and
    a failing Route C measurement still yields the branch's
    plain-language ``LIQUIDITY_MEASUREMENT_FAILED`` kind — in the
    observation and in the errors list — not the raw exception."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.providers.coingecko.client import (
        OhlcvCandle,
        OhlcvResult,
    )
    from tailproof.service import LIQUIDITY_MEASUREMENT_FAILED, check_mint

    # No trades: Route C has no boundary trade (MissingDataError),
    # while the market summary still completes.
    cg, rpc = _stub_clients(
        pools=[_token_pool(JOB_POOL, dex="raydium", base=JOB_MINT,
                           quote=WSOL)],
        trades=[])
    # One synthetic candle (2026-10-27T20:00Z, the first window
    # bucket); test data only, never a measurement.
    cg.ohlcv_result = OhlcvResult(
        pool=JOB_POOL, from_iso="2026-10-27T19:13",
        to_iso="2026-10-28T19:13:00Z",
        candles=[OhlcvCandle(timestamp_unix=1793131200,
                             open=Decimal("100"), high=Decimal("105"),
                             low=Decimal("95"), close=Decimal("102"),
                             volume_usd=Decimal("10"))],
        status="AVAILABLE", hours_expected=24, candles_received=1,
        missing_hours=23, bad_ohlc=0, pages_fetched=1, calls_made=1)
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    # dex reached the market summary: OHLCV attempted once.
    assert len(cg.ohlcv_calls) == 1
    assert cg.ohlcv_calls[0][0] == JOB_POOL
    # The market summary itself is intact (no error).
    market = outcome.market_summaries[0]
    assert market.error is None
    assert market.ohlcv_candles_received == 1
    # Route C failed, and the failure is the plain kind, not raw text.
    assert len(outcome.observations) == 1
    assert outcome.observations[0].error == LIQUIDITY_MEASUREMENT_FAILED
    assert LIQUIDITY_MEASUREMENT_FAILED in outcome.errors
    # No classification is claimed on a failed measurement.
    assert outcome.observations[0].classification is None


def test_verified_walk_supersedes_unchecked_limitation(tmp_path):
    """Synthesis fix (coordinator's own JOB demo): once the classifier
    has judged the measurement EXACT, the observation's limitation
    must say the intervening check was done. The bare Route C note
    ("that check has not been done") is true of the measurement
    alone, but false of a check the classifier accepted — including
    via the empty-window exemption (this stub walk sees 0 rows, so
    deposit detection was not needed). An EXACT report must not
    tell the reader the intervening check had not been done, when
    it has."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.observations[0].classification == "EXACT"
    limitation = outcome.observations[0].limitation
    assert "has not been done" not in limitation
    assert "intervening vault walk" in limitation
    assert "no vault-affecting event was found" in limitation
    assert "0 rows examined" in limitation


def test_check_mint_without_walk_evidence_is_honest(tmp_path):
    """The same service-layer composition with a measurement that
    carries no walk evidence ends in INSUFFICIENT EVIDENCE — the
    service layer, not the CLI, enforces the honesty rule."""
    cg, rpc = _stub_clients()
    resolution = resolve_token(JOB_MINT, cg)
    market = summarize_pool_market(
        cg, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    result = measure_boundary_liquidity(
        pool_address=JOB_POOL, token_mint=JOB_MINT,
        creation_iso="2026-10-27T19:13:00Z",
        coingecko=cg, rpc=rpc)
    classified = attach_classification(result.to_dict())
    assert classified["classification"] == "APPROXIMATE"
    report = build_report(
        resolution=resolution, market_summaries=[market],
        observations=[LiquidityObservation(
            pool=JOB_POOL, token_mint=JOB_MINT,
            horizon_iso="2026-10-28T19:13:00Z",
            boundary_tx_hash=result.boundary_tx_hash,
            boundary_liquidity_usd=str(result.boundary_liquidity_usd),
            classification=classified["classification"],
            classification_reasons=classified["classification_reasons"],
            classification_version=classified["classification_version"],
            limitation=result.limitation)],
        evidence_entries=[])
    assert report.verdict == INSUFFICIENT_EVIDENCE


def test_validate_mint_address():
    from tailproof.service import validate_mint_address
    assert validate_mint_address(f"  {JOB_MINT}  ") == JOB_MINT
    assert validate_mint_address(WSOL) == WSOL
    for bad, why in [
            ("", "empty"), ("   ", "blank"), (None, "non-string"),
            (123, "non-string"), ("abc", "too short"),
            ("x" * 45, "too long"),
            ("0" * 44, "non-base58 '0'"),
            ("O" * 44, "non-base58 'O'")]:
        with pytest.raises(ValueError, match="mint"):
            validate_mint_address(bad)


def test_check_mint_pool_discovery_failure_writes_report(tmp_path):
    """Pool discovery failure: status could_not_run, exit 2, but a
    report IS written so the failure is on the record."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.providers.coingecko.errors import CoinGeckoError
    from tailproof.service import check_mint

    class FailingPools(StubCoinGecko):
        def get_token_pools(self, mint, **kw):
            raise CoinGeckoError("provider down")

    cg = FailingPools(token_attrs={"name": "JOB"}, pools=[], trades=[])
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=StubRpc(_tx(JOB_POOL)),
                         store=store)
    assert outcome.status == "could_not_run"
    assert outcome.exit_code == 2
    assert outcome.report is not None
    assert outcome.report.verdict == INSUFFICIENT_EVIDENCE
    assert store.verify().ok is True


def test_check_mint_unknown_requested_pool_raises_before_storing(tmp_path):
    """A requested pool that is not a discovered base-side pool is a
    caller-input error: ValueError, and nothing is stored."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients()
    store = EvidenceStore(tmp_path / "evidence")
    with pytest.raises(ValueError, match="not a discovered base-side pool"):
        check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store,
                   pool="UnknownPool11111111111111111111111111111111")
    assert list(store.root.iterdir()) == []


def test_check_mint_unmeasurable_requested_pool_raises(tmp_path):
    """A requested pool that is identified but outside D-19 scope
    (here a bonding curve) is refused with its explicit reason."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients(pools=[
        _token_pool("bonding-pool", dex="pump-fun", base=JOB_MINT,
                    quote=WSOL)])
    store = EvidenceStore(tmp_path / "evidence")
    with pytest.raises(ValueError, match="identified but not measured"):
        check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store,
                   pool="bonding-pool")


def test_check_mint_no_measurable_pool_reports_insufficient(tmp_path):
    """Every discovered pool identified-not-measured: the check
    completes with a report whose verdict is INSUFFICIENT EVIDENCE."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients(pools=[
        _token_pool("bonding-pool", dex="pump-fun", base=JOB_MINT,
                    quote=WSOL)])
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert outcome.exit_code == 0
    assert outcome.report is not None
    assert outcome.report.verdict == INSUFFICIENT_EVIDENCE
    assert "No pool was measured" in outcome.report.verdict_reason
    assert "pump.fun bonding curve" in outcome.report.markdown


def test_cli_is_a_thin_caller_of_check_mint():
    """Architectural guard (blueprint §5/§23): the CLI script must
    not contain its own investigation logic — orchestration lives
    in ``tailproof.service.check_mint``."""
    text = (REPO / "scripts" / "tailproof_check.py").read_text()
    assert "check_mint(" in text
    assert "measure_boundary_liquidity" not in text
    assert "walk_pool_vaults" not in text
    assert "def _find_post_t_anchor" not in text
    assert "build_report(" not in text


# -- 2. adapter boundary: no CoinGecko raw shapes in business logic --------

def test_report_json_contains_no_raw_provider_envelope():
    """The report's machine-readable data carries normalised
    service objects only: no CoinGecko ``data``/``attributes`` /
    ``relationships`` / ``meta`` envelope, no pagination cursor,
    no raw record."""
    cg = StubCoinGecko(
        token_attrs={"name": "JOB", "symbol": "JOB", "decimals": 6},
        pools=[_token_pool(JOB_POOL, dex="pumpswap", base=JOB_MINT,
                           quote=WSOL)],
        trades=[_trade()])
    resolution = resolve_token(JOB_MINT, cg)
    market = summarize_pool_market(
        cg, pool_address=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13")
    report = build_report(resolution=resolution,
                          market_summaries=[market],
                          observations=[], evidence_entries=[])
    blob = json.dumps(report.data, default=str)
    for key in ("\"attributes\"", "\"relationships\"",
                "\"next_cursor\"", "\"included\""):
        assert key not in blob, f"raw provider envelope key {key} in report"
    # The word "meta" must not appear as a JSON key (it is fine in prose).
    assert not re.search(r'"meta"\s*:', blob)


def test_discovered_pool_drops_the_raw_provider_record():
    """``TokenPool.raw`` (the verbatim CoinGecko item) stays behind
    the adapter: the normalised ``DiscoveredPool`` carries no raw
    record for reporting to leak."""
    pool = _token_pool(JOB_POOL, dex="pumpswap", base=JOB_MINT, quote=WSOL)
    assert pool.raw == {} or isinstance(pool.raw, dict)
    cg = StubCoinGecko(
        token_attrs={"name": "JOB", "symbol": "JOB", "decimals": 6},
        pools=[pool], trades=[])
    resolution = resolve_token(JOB_MINT, cg)
    discovered = resolution.pools[0]
    assert "raw" not in discovered.to_dict()
    assert "raw" not in json.dumps(resolution.to_dict(), default=str)


def test_market_summary_is_normalised_not_a_provider_response():
    summary = MarketSummary(
        pool=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13",
        trade_count=3, volume_usd=Decimal("21.89"),
        volume_complete=True, volume_data_quality="ok",
        current_price_usd="0.001")
    data = summary.to_dict()
    assert set(data) == {
        "pool", "token_mint", "from_iso", "to_iso", "trade_count",
        "volume_usd", "volume_complete", "volume_data_quality",
        "pages_fetched", "current_price_usd", "current_fdv_usd",
        "current_reserve_in_usd", "current_quote_price_usd",
        "current_as_of", "ohlcv_status",
        "ohlcv_candles", "ohlcv_hours_expected",
        "ohlcv_candles_received", "ohlcv_candle_volume_usd",
        "ohlcv_error", "ohlcv_source",
        "ohlcv_first_candle_partial",
        "ohlcv_last_candle_overlaps_window_end",
        "reserve_warning", "error", "skipped_missing_volume"}
    assert "attributes" not in data and "relationships" not in data


# -- 3. Stages 2-7 deferred: no such machinery in milestone modules --------

DEFERRED_IMPORTS = ("telegram", "openai", "anthropic", "gemini",
                    "google.generativeai", "groq", "mcp", "flask",
                    "fastapi", "aiohttp", "websockets", "apscheduler")

MILESTONE_MODULES = (
    REPO / "src" / "tailproof" / "market.py",
    REPO / "src" / "tailproof" / "report.py",
    REPO / "src" / "tailproof" / "identity" / "resolve.py",
    REPO / "src" / "tailproof" / "liquidity" / "walk.py",
    REPO / "src" / "tailproof" / "liquidity" / "route_c.py",
    REPO / "scripts" / "tailproof_check.py",
)


@pytest.mark.parametrize("path", MILESTONE_MODULES, ids=lambda p: p.name)
def test_milestone_modules_import_no_deferred_stage_machinery(path):
    """Stages 2–7 (LLM, Telegram, MCP, API, monitoring) are deferred:
    the milestone modules must not import that machinery."""
    text = path.read_text()
    for banned in DEFERRED_IMPORTS:
        assert not re.search(
            rf"^\s*(import|from)\s+{re.escape(banned)}\b",
            text, flags=re.MULTILINE), (
            f"{path.name} imports deferred-stage module {banned!r}")
