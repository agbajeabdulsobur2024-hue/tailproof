"""WS3 — evaluator + classification + memory through the WS2
runtime seams (spec §7, §8, §16 WS3).

The runtime loads memory at task start, the evaluator consults
it for continuity, the result carries the classified report
(claims, coverage matrix, completion status, action trace), and
completion records the investigation in memory — so a follow-up
can resolve the prior task/token context without
re-investigating. Deterministic fixtures/mocks only; zero live
CoinGecko calls. Mirrors the WS2 runtime harness
(tests/backend/test_ws2_agent_runtime.py).
"""

from __future__ import annotations

import pytest

from backend.agent_memory import AgentMemory, resolve_follow_up
from backend.agent_planner import DeterministicPlanner
from backend.agent_runtime import AgentRuntime
from backend.agent_service import build_runtime, submit_objective
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tools import build_tools

MINT = "So11111111111111111111111111111111111111112"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
OTHER_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"


def _full_report(pools=None):
    return {
        "mint": MINT,
        "generated_at_utc": "2026-12-05T00:00:00Z",
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "verdict_reason": "Every measurement classified EXACT.",
        "attribution": {
            "market_data": "Powered by CoinGecko (https://www.coingecko.com)",
            "on_chain_evidence": "Independent Solana RPC observations",
        },
        "identity": {
            "name": "Wrapped SOL", "symbol": "SOL", "decimals": 9,
            "confidence": "HIGH",
            "pools": [{"address": p, "program": "Raydium", "name": "SOL/USDC"}
                      for p in (pools if pools is not None else [POOL])],
            "pools_complete": True,
        },
        "market": [{"pool": POOL, "trade_count": 42,
                    "volume_usd": "1000", "volume_complete": True,
                    "pages_fetched": 1,
                    "from_iso": "2026-12-04T00:00",
                    "to_iso": "2026-12-05T00:00",
                    "current_price_usd": "1.5"}],
        "liquidity_observations": [{
            "pool": POOL, "boundary_liquidity_usd": "500",
            "boundary_tx_hash": TX, "classification": "EXACT",
            "classification_version": "v2026-12-03.3",
            "horizon_iso": "2026-12-05T00:00:00Z",
            "evidence_refs": ["ev1.json"],
        }],
        "findings": [
            {
                "label": "VERIFIED", "subject": "token identity (mint)",
                "text": "the mint address is the token's identity.",
                "evidence_refs": ["evidence cg.json sha256 abc"],
                "limitation": "name/symbol matching is not identity proof.",
            },
            {
                "label": "UNKNOWN",
                "subject": "whether this mint is the original token or a copycat",
                "text": "confidence HIGH; originality cannot be verified.",
                "evidence_refs": [],
                "limitation": None,
            },
            {
                "label": "VERIFIED",
                "subject": f"boundary liquidity for {POOL}",
                "text": "500 USD at the boundary transaction, EXACT.",
                "evidence_refs": ["ev1.json"],
                "limitation": "a measurement, not a safety claim.",
            },
        ],
    }


def _empty_report():
    return {
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "No data could be collected.",
        "attribution": {
            "market_data": "Powered by CoinGecko (https://www.coingecko.com)",
            "on_chain_evidence": None,
        },
        "identity": {},
        "market": [],
        "liquidity_observations": [],
        "findings": [],
    }


class FakeStarter:
    def __init__(self, store):
        self.store = store
        self.calls: list[str] = []

    def __call__(self, mint, pool=None):
        investigation_id = f"inv-{len(self.calls) + 1}"
        self.calls.append(mint)
        record = {
            "investigation_id": investigation_id,
            "status": "running",
            "mint": mint,
            "pool": pool,
            "created_at": "2026-12-05T00:00:00Z",
            "updated_at": "2026-12-05T00:00:00Z",
        }
        self.store.save_investigation(record)
        return record


class PollingStore:
    """Wraps a store; flips a running investigation to completed
    (or failed) after N get_investigation reads of it."""

    def __init__(self, store, report, *, complete_after_reads=0,
                 fail=False, evidence_entries=None):
        self._store = store
        self.report = report
        self.complete_after_reads = complete_after_reads
        self.fail = fail
        self.evidence_entries = (
            [{"filename": "ev1.json", "sha256": "abc"}]
            if evidence_entries is None else evidence_entries
        )
        self.reads = 0

    def __getattr__(self, name):
        return getattr(self._store, name)

    def get_investigation(self, investigation_id):
        record = self._store.get_investigation(investigation_id)
        if record is None or record.get("status") != "running":
            return record
        self.reads += 1
        if self.reads > self.complete_after_reads:
            record["status"] = "failed" if self.fail else "completed"
            record["error"] = "engine blew up" if self.fail else None
            if not self.fail:
                record["report"] = self.report
                record["evidence_entries"] = self.evidence_entries
            self._store.save_investigation(record)
            return dict(record)
        return record


def _setup(report=None, *, complete_after_reads=0, fail=False,
           evidence_entries=None):
    real_store = MemoryStore()
    store = PollingStore(
        real_store, report if report is not None else _full_report(),
        complete_after_reads=complete_after_reads, fail=fail,
        evidence_entries=evidence_entries,
    )
    starter = FakeStarter(real_store)
    service = TaskService(store)
    runtime = AgentRuntime(
        service, build_tools(store, starter),
        planner=DeterministicPlanner(),
        sleep_fn=lambda seconds: None,
        poll_interval_s=0,
    )
    return service, store, starter, runtime


def _run_objective(service, runtime, request, **kwargs):
    task = submit_objective(service, request, "web:test", **kwargs)
    claimed = service.claim_next("worker-1")
    assert claimed is not None
    return task, runtime.run_task(task["task_id"], "worker-1")


# -- classification rides on the runtime result ---------------------------

def test_full_flow_result_carries_classification():
    service, store, starter, runtime = _setup()
    task, outcome = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome.outcome == "completed"
    result = outcome.result
    classification = result["classification"]
    # Engine findings keep their labels; nothing invented.
    assert [c["classification"] for c in classification["claims"]] == [
        "VERIFIED", "UNKNOWN", "VERIFIED",
    ]
    assert [c["subject"] for c in classification["claims"]] == [
        "token identity (mint)",
        "whether this mint is the original token or a copycat",
        f"boundary liquidity for {POOL}",
    ]
    assert classification["inferred_claims"] == []
    assert "Nothing was invented" in classification["inferred_note"]
    # The engine verdict is carried unchanged.
    assert classification["verdict"] == (
        "Checks run as described below; no risk conclusion is drawn."
    )
    # §7.5 item 12: completion status with reason.
    assert classification["completion"]["status"] == "complete"
    # §7.5 item 8: coverage matrix, all five areas.
    areas = {c["area"]: c["status"] for c in classification["coverage"]}
    assert set(areas) == {
        "token_identity", "pool_discovery", "market_context",
        "liquidity_measurement", "on_chain_evidence",
    }
    assert areas["token_identity"] == "available"
    assert areas["liquidity_measurement"] == "available"
    # §7.5 item 11: action trace from the WS1 action records.
    tools = [a["tool"] for a in classification["action_trace"]]
    assert tools == [
        "investigate_token", "await_investigation",
        "get_market_overview", "get_liquidity_observations",
        "get_evidence",
    ]
    assert result["action_trace"] == classification["action_trace"]
    # C19/C20: the EXACT boundary liquidity is a VERIFIED numeric
    # value with source, unit, observation time and methodology.
    numeric = next(
        v for v in classification["numeric_values"]
        if v["subject"] == f"boundary liquidity for {POOL}"
    )
    assert numeric["value"] == "500"
    assert numeric["unit"] == "USD"
    assert numeric["classification"] == "VERIFIED"
    assert "v2026-12-03.3" in numeric["methodology"]
    # C25: attribution present, no violations.
    assert classification["attribution"]["status"] == "present"
    assert classification["violations"] == []


def test_partial_flow_classification_marks_completion_partial():
    service, store, starter, runtime = _setup(
        report=_empty_report(), evidence_entries=[])
    task, outcome = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome.outcome == "partial"
    classification = outcome.result["classification"]
    assert classification["completion"]["status"] == "partial"
    assert classification["claims"] == []
    areas = {c["area"]: c["status"] for c in classification["coverage"]}
    assert areas["market_context"] == "not_collected"
    assert areas["liquidity_measurement"] == "not_collected"
    assert any("not evidence that it does not exist" in u
               for u in classification["unknowns"])


# -- memory: recorded on completion, loaded on the next run ----------------

def test_completed_run_records_memory_for_follow_up():
    service, store, starter, runtime = _setup()
    task, outcome = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome.outcome == "completed"
    assert outcome.result["memory_recorded"]["recorded"] is True
    memory = AgentMemory(store)
    profile = memory.get_token_profile("web:test", MINT)
    assert profile is not None
    assert profile["name"] == "Wrapped SOL"
    assert profile["confidence"] == "HIGH"
    assert profile["pools"] == [POOL]
    assert profile["last_investigation_id"] == "inv-1"
    history = memory.list_investigations("web:test", MINT)
    assert len(history) == 1
    assert history[0]["investigation_id"] == "inv-1"
    assert history[0]["task_id"] == task["task_id"]
    assert history[0]["finding_labels"] == [
        "VERIFIED", "UNKNOWN", "VERIFIED",
    ]
    assert history[0]["freshness"].startswith("observed at")
    # A follow-up resolves the prior task without re-investigating.
    resolved = resolve_follow_up(store, "web:test", text="continue")
    assert resolved["status"] == "resolved"
    assert resolved["mint"] == MINT
    assert resolved["task_id"] == task["task_id"]
    assert resolved["investigation_id"] == "inv-1"
    assert starter.calls == [MINT], "follow-up must not re-investigate"


def test_second_run_consults_memory_for_continuity():
    service, store, starter, runtime = _setup()
    task1, outcome1 = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome1.outcome == "completed"
    # Second run: the runtime loads the prior investigation, and
    # the evaluator notes the prior coverage (with its time).
    task2, outcome2 = _run_objective(
        service, runtime, f"Investigate {MINT} again")
    assert outcome2.outcome == "completed"
    assert outcome2.result["memory"]["loaded"] is True
    assert outcome2.result["memory"]["prior_investigations"] == 1
    assert any(
        "prior investigation inv-1 observed at" in u
        for u in outcome2.result["unknowns"]
    )
    # History is append-only: both runs are remembered, the second
    # linked as superseding the first. (Rows sharing one observation
    # second have unspecified relative order, so the link is
    # asserted by investigation id, not by list position.)
    history = AgentMemory(store).list_investigations("web:test", MINT)
    assert len(history) == 2
    by_inv = {r["investigation_id"]: r for r in history}
    assert by_inv["inv-2"]["supersedes"] == by_inv["inv-1"]["history_id"]
    assert by_inv["inv-1"]["supersedes"] is None


def test_pool_set_change_since_prior_is_surfaced_as_conflict():
    service, store, starter, runtime = _setup()
    task1, outcome1 = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome1.outcome == "completed"
    # Second run sees a different pool set for the same mint.
    store.report = _full_report(pools=[OTHER_POOL])
    task2, outcome2 = _run_objective(
        service, runtime, f"Investigate {MINT} again")
    assert outcome2.outcome == "completed"
    conflicts = outcome2.result["classification"]["conflicts"]
    assert any(
        c.get("kind") == "pool_set_changed_since_prior"
        for c in conflicts
    )
    assert any(
        c["classification"] == "UNKNOWN"
        and c["subject"] == "conflicting observations"
        for c in outcome2.result["classification"]["claims"]
    )


def test_needs_input_run_records_no_memory():
    service, store, starter, runtime = _setup()
    task, outcome = _run_objective(service, runtime, "Investigate BONK")
    assert outcome.outcome == "needs_input"
    assert starter.calls == []
    assert AgentMemory(store).list_investigations("web:test", MINT) == []
    assert outcome.result["memory"]["loaded"] is False


def test_memory_load_failure_does_not_fail_the_task():
    service, store, starter, runtime = _setup()
    # A store whose memory tables raise: the run must still
    # complete; the failure is recorded, not fatal.
    real_get = store.get_token_profile

    def _boom(profile_id):
        raise RuntimeError("memory unavailable")

    store.get_token_profile = _boom
    try:
        task, outcome = _run_objective(
            service, runtime, f"Investigate {MINT}")
    finally:
        store.get_token_profile = real_get
    assert outcome.outcome == "completed"
    assert outcome.result["memory"]["load_error"] == "memory unavailable"
