"""Market-overview data-path gap (8 Dec 2026): regression tests.

Root cause (see DIAGNOSIS in
``~/workspace/tailproof-four-tracks/market-overview-gap-fix-2026-12-08/``):
``backend.agent_executor._truncate`` replaced any tool result over
8,000 chars with an opaque ``{"_truncated", "_chars", "summary"}``
dict. A completed JOB investigation's ``get_market_overview``
result is 15,222 chars (26 pools + a market row carrying 25 OHLCV
candles), so the persisted envelope ``data`` lost its ``identity``
and ``market`` fields entirely. The evaluator, the result
composer and the memory recorder all read those fields from
``data`` — so the task ended PARTIAL on "Resolve token identity"
and "Collect available CoinGecko market context" with the panel
reading "Pools discovered: 0. Market sections returned: 0.",
while the stored engine report was complete (26 pools, 1
measured, boundary liquidity $131,859.82 EXACT) and a follow-up
turn through ``backend.assistant`` — which never passes through
the executor — returned the full data. The liquidity result
(3,246 chars) stayed under the cap, which is why the panel
showed "Liquidity observations: 1" throughout.

The large report below is built programmatically to the real
JOB shape (26 pools, one market row with 25 hourly candles,
16,910 trades / $903,181.48 volume, one liquidity observation);
it is a shape fixture for the truncation path, not a claim
about any token. The evaluator semantics are untouched — the
volume/liquidity relationship still ends ``open`` on
``not_assessed``, exactly as the PR 1 evaluator fix requires.
"""

import json

from backend.agent_executor import (
    MAX_PERSISTED_RESULT_CHARS,
    _truncate,
    execute_action,
)
from backend.agent_planner import DeterministicPlanner
from backend.agent_runtime import AgentRuntime
from backend.agent_service import submit_objective
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tools import build_tools
from tests.backend.test_ws2_agent_runtime import (
    FakeStarter,
    PollingStore,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
BOUNDARY_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
BOUNDARY_TX = (
    "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp"
)


def _large_job_report(pool_count: int = 26):
    """A completed-report dict at the real JOB shape and size."""
    pools = []
    for index in range(pool_count):
        pools.append({
            "address": f"{BOUNDARY_POOL[:8]}{index:02d}" + "A" * 34,
            "name": "JOB / SOL",
            "dex": "pumpswap" if index == 0 else "meteora-damm-v2",
            "measurable_candidate": index == 0,
            "not_measured_reason": (
                None if index == 0 else
                "identified, not measured — dex meteora-damm-v2 is "
                "outside the D-19 Route C measurement scope "
                "(Raydium AMM V4 / PumpSwap SOL-quote only)"
            ),
        })
    pools[0]["address"] = BOUNDARY_POOL
    candles = [
        {
            "low": "0.00004315147178729652",
            "high": "0.0002960482097665531",
            "open": "0.000050168946110587686",
            "close": "0.0002042639813450313",
            "volume_usd": "142271.4400042573",
            "timestamp_iso": f"2026-10-27T{index:02d}:00:00Z",
            "timestamp_unix": 1793127600 + index * 3600,
        }
        for index in range(25)
    ]
    return {
        "mint": JOB_MINT,
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "verdict_reason": (
            "Every liquidity measurement in this check classified "
            "EXACT under the current rules, and the identity is resolved."
        ),
        "attribution": {
            "market_data": "Powered by CoinGecko (https://www.coingecko.com)",
            "on_chain_evidence": "Independent Solana RPC observations",
        },
        "identity": {
            "name": "DogWifJob",
            "symbol": "JOB",
            "decimals": 6,
            "confidence": "MEDIUM",
            "pools": pools,
        },
        "market": [{
            "pool": BOUNDARY_POOL,
            "error": None,
            "to_iso": "2026-10-28T19:13:28Z",
            "from_iso": "2026-10-27T19:13",
            "token_mint": JOB_MINT,
            "volume_usd": "903181.4792070998999720388575",
            "ohlcv_error": None,
            "trade_count": 16910,
            "ohlcv_source": "geckoterminal",
            "ohlcv_status": (
                "OHLCV available: 25 hourly candles from GeckoTerminal "
                "(OBSERVED — third-party provider data, not independently "
                "verified by our own measurement), 24/24 whole hours "
                "covered in the window."
            ),
            "current_as_of": "CURRENT (pool state at check time, not history)",
            "ohlcv_candles": candles,
            "pages_fetched": 172,
            "current_fdv_usd": "3406493.89775881",
            "volume_complete": True,
            "current_price_usd": "0.003500233548",
            "volume_data_quality": "complete",
            "ohlcv_hours_expected": 24,
            "current_reserve_in_usd": "209728.726",
            "ohlcv_candles_received": 25,
            "skipped_missing_volume": 0,
            "current_quote_price_usd": "0.000000000000000000000000000001",
            "ohlcv_candle_volume_usd": "903181.48",
            "ohlcv_first_candle_partial": True,
            "ohlcv_last_candle_overlaps_window_end": True,
            "reserve_warning": None,
        }],
        "liquidity_observations": [{
            "pool": BOUNDARY_POOL,
            "boundary_liquidity_usd": "131859.82",
            "boundary_tx_hash": BOUNDARY_TX,
            "classification": "EXACT",
            "evidence_refs": ["20261208T191033Z_boundary-trade-HAUVBmNt-52uZBtUy.json"],
        }],
    }


def _market_overview_result(report):
    """The exact dict ``tools.get_market_overview`` returns."""
    identity = report.get("identity") or {}
    return {
        "mint": report.get("mint"),
        "verdict": report.get("verdict"),
        "verdict_reason": report.get("verdict_reason"),
        "attribution": report.get("attribution"),
        "identity": {
            "name": identity.get("name"),
            "symbol": identity.get("symbol"),
            "decimals": identity.get("decimals"),
            "confidence": identity.get("confidence"),
            "pools_discovered": len(identity.get("pools") or []),
            "pools": [
                {
                    "address": pool.get("address"),
                    "name": pool.get("name"),
                    "dex": pool.get("dex"),
                    "measurable_candidate": pool.get("measurable_candidate"),
                    "not_measured_reason": pool.get("not_measured_reason"),
                }
                for pool in (identity.get("pools") or [])
                if isinstance(pool, dict)
            ],
        },
        "market": report.get("market") or [],
    }


# -- _truncate unit level ---------------------------------------------

def test_large_market_overview_result_exceeds_the_cap():
    """Guard: the fixture really is over the 8,000-char cap, so
    this test exercises the truncation path, not the passthrough."""
    result = _market_overview_result(_large_job_report())
    assert len(json.dumps(result, default=str)) > MAX_PERSISTED_RESULT_CHARS


def test_truncate_keeps_identity_and_market_on_large_result():
    """The fix: a truncated market overview still carries the
    structured fields the evaluator/composer read. Fails on the
    old code, where ``data`` was only ``_truncated/_chars/summary``."""
    truncated = _truncate(_market_overview_result(_large_job_report()))
    assert len(json.dumps(truncated, default=str)) <= MAX_PERSISTED_RESULT_CHARS
    assert truncated["_truncated"] is True
    assert truncated["_chars"] > MAX_PERSISTED_RESULT_CHARS
    identity = truncated["identity"]
    assert identity["name"] == "DogWifJob"
    assert identity["symbol"] == "JOB"
    assert identity["confidence"] == "MEDIUM"
    assert identity["pools_discovered"] == 26
    assert len(identity["pools"]) == 26
    # Pool addresses are identifiers: never cut or dropped.
    assert identity["pools"][0]["address"] == BOUNDARY_POOL
    assert truncated["verdict"].startswith("Checks run as described")
    market = truncated["market"]
    assert len(market) == 1
    assert market[0]["trade_count"] == 16910
    assert round(float(market[0]["volume_usd"]), 2) == 903181.48
    # The bulk that pushed the result over the cap is gone.
    assert "ohlcv_candles" not in market[0]


def test_truncate_small_result_is_returned_unchanged():
    result = {"mint": JOB_MINT, "identity": {"name": "DogWifJob"}}
    assert _truncate(result) == result


def test_truncate_volume_liquidity_result_keeps_side_by_side():
    """The same truncation also hid the volume/liquidity tool's
    data (its result carries the same candle-heavy market row):
    the compacted copy must keep market + liquidity + the
    ``not_assessed`` relationship the evaluator keys on."""
    report = _large_job_report()
    result = {
        "mint": report["mint"],
        "verdict": report["verdict"],
        "attribution": report["attribution"],
        "market": report["market"],
        "liquidity_observations": report["liquidity_observations"],
        "relationship": "not_assessed",
        "note": (
            "Volume and liquidity are reported side by side "
            "from the same stored report. No validated "
            "relationship between them is assessed: no signal "
            "links volume to liquidity in this build, and "
            "neither figure on its own proves anything "
            "unusual, coordinated, or risky."
        ),
    }
    assert len(json.dumps(result, default=str)) > MAX_PERSISTED_RESULT_CHARS
    truncated = _truncate(result)
    assert len(json.dumps(truncated, default=str)) <= MAX_PERSISTED_RESULT_CHARS
    assert len(truncated["market"]) == 1
    assert len(truncated["liquidity_observations"]) == 1
    assert truncated["relationship"] == "not_assessed"


def test_truncate_pathological_pool_count_still_fits_and_keeps_identity():
    """Last-resort fit: a 200-pool identity still fits the cap
    with name/symbol intact (trailing pools may be trimmed to
    fit — the structured scalars always survive)."""
    truncated = _truncate(_market_overview_result(_large_job_report(200)))
    assert len(json.dumps(truncated, default=str)) <= MAX_PERSISTED_RESULT_CHARS
    assert truncated["identity"]["name"] == "DogWifJob"
    assert truncated["identity"]["symbol"] == "JOB"
    assert truncated["market"]


def test_execute_action_envelope_data_keeps_identity_on_large_result():
    """Through the real executor: the envelope's ``data`` — the
    copy the evaluator reads — carries identity/market, while
    ``observations`` still carries the full result."""
    report = _large_job_report()
    store = MemoryStore()
    record = {
        "investigation_id": "inv-large",
        "status": "completed",
        "mint": JOB_MINT,
        "report": report,
        "evidence_entries": [],
    }
    store.save_investigation(record)
    tools = build_tools(store, lambda mint, pool=None: record)
    envelope = execute_action(tools, {
        "action_id": "a-market",
        "tool_name": "get_market_overview",
        "arguments": {"investigation_id": "inv-large"},
    })
    assert envelope["status"] == "succeeded"
    data = envelope["data"]
    assert data["identity"]["name"] == "DogWifJob"
    assert len(data["identity"]["pools"]) == 26
    assert len(data["market"]) == 1
    assert len(json.dumps(data, default=str)) <= MAX_PERSISTED_RESULT_CHARS
    assert envelope["observations"][0]["identity"]["pools"][0]["address"] == BOUNDARY_POOL


# -- end-to-end through the agent runtime ------------------------------

def test_runtime_reads_large_completed_report():
    """End to end, the live failure mode: a completed large
    report must satisfy identity + market context and the result
    summary must read Pools discovered: 26 / Market sections
    returned: 1. Fails on the old code (Pools 0 / Market 0,
    both criteria open, summary without the identity)."""
    report = _large_job_report()
    real_store = MemoryStore()
    store = PollingStore(real_store, report, complete_after_reads=0)
    starter = FakeStarter(real_store)
    service = TaskService(store)
    runtime = AgentRuntime(
        service, build_tools(store, starter),
        planner=DeterministicPlanner(),
        clock=None, sleep_fn=lambda seconds: None,
        poll_interval_s=0,
    )
    task = submit_objective(
        service,
        f"Investigate {JOB_MINT} fresh. I want to understand its "
        "market position, liquidity, on-chain activity and whether "
        "there are any meaningful concerns.",
        "web:test",
    )
    claimed = service.claim_next("worker-1")
    assert claimed is not None
    outcome = runtime.run_task(task["task_id"], "worker-1")
    result = outcome.result
    assert result["criteria"]["resolve_identity"]["status"] == "satisfied"
    assert result["criteria"]["market_context"]["status"] == "satisfied"
    assert result["criteria"]["solana_evidence"]["status"] == "satisfied"
    assert "DogWifJob (JOB)" in result["summary"]
    assert "Pools discovered: 26." in result["summary"]
    assert "Market sections returned: 1." in result["summary"]
    assert "Liquidity observations: 1." in result["summary"]
    # The only open criteria left are the ones open by design
    # (PR 1 evaluator fix): no validated volume/liquidity
    # relationship is assessed, so findings_explained stays open.
    assert result["criteria"]["volume_liquidity_relationship"]["status"] == "open"
    assert result["criteria"]["volume_liquidity_relationship"]["note"] == (
        "volume and liquidity returned side by side; no relationship "
        "assessed — recorded as unknown"
    )
    assert outcome.outcome == "partial"
