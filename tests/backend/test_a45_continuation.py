"""A5 — autonomous-agent continuation proof (master closure,
workstream A4/A5).

Closes the run-3 steps G/H remainder: a controlled scenario with
a genuinely closable evidence gap, proving gap identification,
continuation decision, replanning, follow-up tool execution,
updated evidence, and the correct terminal decision.

The scenario is seeded from the STORED run-3 investigation
record (``autonomous-agent-2026-12-06/run3-investigation-
0a22dde3.json`` — investigation ``0a22dde38c25418293768ac58a5
ef924``, ABR mint ``R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump``,
measured pool ``5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb``,
boundary liquidity $3,802,282.52 EXACT, boundary transaction
``4k9aLRuQckh8YXm5dgpdxs8gxPNiSzKpD2SYP1v2znMPRR7KEqpe7xeBuYaY
PfxvhAYRg2irtizkJmuG1Nf4aMpv``). The starter returns that stored
completed record instead of running the engine, so the whole
proof uses stored records / local runs only: ZERO new CoinGecko
calls, no new live investigation.

Defect found and fixed here (D-A5-C1): a failed follow-up
retrieval used to be marked completed, so the deterministic
planner never re-planned it and the run ended PARTIAL on a
genuinely closable gap. See ``test_failed_evidence_retrieval_
is_retried_and_closes_the_gap`` — it FAILS on the pre-fix code
(terminal partial, evidence_references open) and PASSES with
the fix (``backend/agent_runtime.py``: only succeeded actions
are marked completed).

Deterministic fixtures/mocks only; zero live CoinGecko calls.
"""

from backend.agent_planner import DeterministicPlanner
from backend.agent_runtime import AgentRuntime
from backend.agent_service import submit_objective
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tools import build_tools

MINT = "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump"
INVESTIGATION_ID = "0a22dde38c25418293768ac58a5ef924"
POOL = "5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb"
TX = "4k9aLRuQckh8YXm5dgpdxs8gxPNiSzKpD2SYP1v2znMPRR7KEqpe7xeBuYaYPfxvhAYRg2irtizkJmuG1Nf4aMpv"
BOUNDARY_FILE = (
    "20261206T083128Z_boundary-trade-5ogNiNC1-4k9aLRuQ.json"
)
BOUNDARY_SHA = (
    "a3978c3489a3a791f99403c7503263e9c147600079149afe5b9068d5b3c2a02a"
)


def _abr_report(*, evidence_refs):
    """The run-3 ABR report shape, with a caller-chosen
    evidence-ref list on the single liquidity observation."""
    return {
        "mint": MINT,
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
        "identity": {
            "name": "ABR", "symbol": "ABR", "decimals": 6,
            "confidence": "MEDIUM",
            "pools": [{"address": POOL, "name": "ABR/SOL",
                       "dex": "PumpSwap", "measurable_candidate": True}],
        },
        "market": [{"pool": POOL, "trade_count": 998,
                    "volume_usd": "17662.62"}],
        "liquidity_observations": [{
            "pool": POOL,
            "boundary_liquidity_usd": "3802282.516205977",
            "boundary_tx_hash": TX, "classification": "EXACT",
            "evidence_refs": list(evidence_refs),
        }],
    }


class CompletedStarter:
    """Investigation starter that returns the STORED completed
    record: no engine run, no CoinGecko calls, no new
    investigation id."""

    def __init__(self):
        self.calls: list[str] = []

    def __call__(self, mint, pool=None):
        self.calls.append(mint)
        return {
            "investigation_id": INVESTIGATION_ID,
            "status": "completed",
            "mint": mint,
        }


def _setup(*, evidence_refs, flaky_evidence=False,
           always_failing_evidence=False, budgets=None):
    """(service, store, starter, runtime, evidence_calls) over a
    MemoryStore seeded with the stored run-3 ABR record."""
    store = MemoryStore()
    store.save_investigation({
        "investigation_id": INVESTIGATION_ID,
        "status": "completed", "mint": MINT,
        "report": _abr_report(evidence_refs=evidence_refs),
        "evidence_entries": [{
            "filename": BOUNDARY_FILE, "sha256": BOUNDARY_SHA,
            "label": "boundary-trade-5ogNiNC1-4k9aLRuQ",
            "note": "boundary trade for pool 5ogNiNC1",
        }],
    })
    starter = CompletedStarter()
    tools = build_tools(store, starter)
    calls = {"n": 0}
    if flaky_evidence or always_failing_evidence:
        real_fn = tools["get_evidence"].function

        def _flaky(**kwargs):
            calls["n"] += 1
            if always_failing_evidence or calls["n"] == 1:
                raise RuntimeError("evidence store unavailable")
            return real_fn(**kwargs)

        tools["get_evidence"].function = _flaky
    service = TaskService(store)
    runtime = AgentRuntime(
        service, tools, planner=DeterministicPlanner(),
        sleep_fn=lambda seconds: None, poll_interval_s=0,
    )
    return service, store, starter, runtime, calls


def _run(service, runtime, **kwargs):
    task = submit_objective(
        service, f"Investigate {MINT}", "web:test", **kwargs)
    claimed = service.claim_next("worker-1")
    assert claimed is not None
    return task, runtime.run_task(task["task_id"], "worker-1")


def _tool_calls(service, task_id):
    return [
        a for a in service.list_actions(task_id)
        if a.get("kind") == "tool_call"
    ]


def _tool_trace(service, task_id):
    return [
        (a.get("payload") or {}).get("tool")
        for a in _tool_calls(service, task_id)
    ]


def _decisions(service, task_id):
    return [
        a.get("payload") or {}
        for a in service.list_actions(task_id)
        if a.get("kind") == "decision"
    ]


# -- the continuation proof --------------------------------------------

def test_continuation_closes_a_genuine_evidence_gap():
    """Run 3 G/H, closed. The stored ABR record carries a real
    evidence gap after market + liquidity are read: the boundary
    transaction is an unretrieved reference, and the
    evidence_references criterion is open. The run must:
    identify the gap, decide CONTINUE naming it, replan with a
    NEW plan (get_evidence), execute the follow-up, update the
    evidence, and terminate COMPLETE."""
    service, store, starter, runtime, _ = _setup(evidence_refs=[
        f"boundary tx {TX}",
        f"pool {POOL}",
        f"evidence {BOUNDARY_FILE} sha256 {BOUNDARY_SHA}",
    ])
    task, outcome = _run(service, runtime)
    assert outcome.outcome == "completed"
    assert outcome.terminal_state == "completed"
    # Follow-up tool execution: investigate -> market ->
    # liquidity -> evidence (no await: the stored investigation
    # is already completed; no new investigation started).
    assert starter.calls == [MINT]
    assert _tool_trace(service, task["task_id"]) == [
        "investigate_token", "get_market_overview",
        "get_liquidity_observations", "get_evidence",
    ]
    # Gap identification + continuation decision: a persisted
    # CONTINUE names the open evidence_references criterion and
    # the tool that can close it.
    gap_continues = [
        p for p in _decisions(service, task["task_id"])
        if p.get("decision") == "continue"
        and "evidence_references" in (p.get("reason") or "")
    ]
    assert gap_continues, "no continue decision names the evidence gap"
    assert gap_continues[0]["next_tool"] == "get_evidence"
    # Replanning: the durable checkpoint carries the NEW plan
    # generated after the evaluation — get_evidence, not the
    # original investigate_token plan.
    checkpoint = (service.get_task(task["task_id"]).get("checkpoint")
                  or {}).get("data") or {}
    assert checkpoint["plan"]["actions"][0]["tool_name"] == "get_evidence"
    assert checkpoint["plan"]["actions"][0]["arguments"]["ref"] == TX
    # Updated evidence: the follow-up retrieved the boundary
    # transaction record, and the criterion is satisfied.
    evidence_call = _tool_calls(service, task["task_id"])[-1]
    assert evidence_call["payload"]["arguments"]["ref"] == TX
    assert evidence_call["result"]["status"] == "succeeded"
    assert evidence_call["result"]["data"]["found"] is True
    assert TX in outcome.result["evidence_refs"]
    assert outcome.result["criteria"]["evidence_references"]["status"] \
        == "satisfied"
    # Correct terminal decision: complete, with every checkable
    # criterion satisfied and no gaps left.
    decisions = _decisions(service, task["task_id"])
    assert decisions[-1]["decision"] == "complete"
    assert outcome.result["gaps"] == []
    assert outcome.result["investigation_status"] == "completed"
    assert outcome.result["investigation_id"] == INVESTIGATION_ID


# -- D-A5-C1: a failed follow-up must be retried, not abandoned --------

def test_failed_evidence_retrieval_is_retried_and_closes_the_gap():
    """REGRESSION (D-A5-C1). The record's ONLY evidence ref is
    the boundary transaction, and the first get_evidence attempt
    fails transiently. The gap is genuinely closable — the
    evidence is in the store — so the run must retry the
    retrieval and complete, not end PARTIAL with the criterion
    open. Pre-fix this test FAILS (terminal partial)."""
    service, store, starter, runtime, calls = _setup(
        evidence_refs=[], flaky_evidence=True)
    task, outcome = _run(service, runtime)
    assert outcome.outcome == "completed"
    assert outcome.terminal_state == "completed"
    assert calls["n"] == 2, "the failed retrieval must be attempted again"
    assert _tool_trace(service, task["task_id"]) == [
        "investigate_token", "get_market_overview",
        "get_liquidity_observations", "get_evidence", "get_evidence",
    ]
    # The retry addresses the SAME ref — the failed attempt is
    # not skipped in favour of another ref.
    evidence_calls = [
        a for a in _tool_calls(service, task["task_id"])
        if (a.get("payload") or {}).get("tool") == "get_evidence"
    ]
    assert [c["payload"]["arguments"]["ref"] for c in evidence_calls] == [
        TX, TX]
    assert evidence_calls[0]["result"]["status"] == "failed"
    assert evidence_calls[1]["result"]["status"] == "succeeded"
    assert evidence_calls[1]["result"]["data"]["found"] is True
    assert outcome.result["criteria"]["evidence_references"]["status"] \
        == "satisfied"
    # The failure is disclosed, not hidden: it stays in the
    # result's unknowns.
    assert any(
        "get_evidence failed" in u
        for u in outcome.result["unknowns"]
    )


def test_failed_retrieval_retries_the_same_ref_not_a_different_one():
    """With several refs available, a failed first retrieval is
    retried on the SAME ref (the boundary transaction itself),
    not skipped while a looser string match closes the
    criterion instead."""
    service, store, starter, runtime, calls = _setup(
        evidence_refs=[
            f"boundary tx {TX}",
            f"pool {POOL}",
            f"evidence {BOUNDARY_FILE} sha256 {BOUNDARY_SHA}",
        ],
        flaky_evidence=True,
    )
    task, outcome = _run(service, runtime)
    assert outcome.outcome == "completed"
    evidence_calls = [
        a for a in _tool_calls(service, task["task_id"])
        if (a.get("payload") or {}).get("tool") == "get_evidence"
    ]
    assert [c["payload"]["arguments"]["ref"] for c in evidence_calls] == [
        TX, TX]
    assert outcome.result["criteria"]["evidence_references"]["status"] \
        == "satisfied"


def test_deterministically_failing_tool_ends_via_budget_not_a_loop():
    """Boundedness guard for the retry: a tool that fails every
    time is re-planned until the tool-call budget is exhausted,
    then the run ends PARTIAL with the budget reason — it never
    spins forever."""
    service, store, starter, runtime, calls = _setup(
        evidence_refs=[], always_failing_evidence=True)
    task, outcome = _run(
        service, runtime, budgets={"max_tool_calls": 6})
    assert outcome.outcome == "partial"
    assert outcome.tool_calls == 6
    assert "budget" in outcome.result["termination_reason"].lower()
    assert outcome.result["criteria"]["evidence_references"]["status"] \
        == "open"
    assert _tool_trace(service, task["task_id"]).count("get_evidence") == 3
