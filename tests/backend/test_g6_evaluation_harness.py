"""G6 (autonomous-agent spec, 6 Dec 2026): representative
objective set + evaluation harness for the performance contract.

Runs the deterministic runtime over a representative objective
set with a fake engine runner (zero live calls) and measures:
objective/subject resolution (target >=95%), evidence-category
coverage (target >=90%), tool-execution evidence (target 100%
of claimed executions backed by an action record), and zero
unsupported VERIFIED claims. Latency and tool calls are recorded
per objective; the fake runner is instant, so no real latency
target is asserted here — the 60-120s investigation target
belongs to the live A-M acceptance run.
"""

from __future__ import annotations

import time

from backend.agent_planner import DeterministicPlanner
from backend.agent_runtime import AgentRuntime
from backend.agent_service import build_runtime, submit_objective
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tools import build_tools

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
WSOL_MINT = "So11111111111111111111111111111111111111112"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
TX = "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp"


def _report():
    return {
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
        "identity": {
            "name": "DogWifJob", "symbol": "JOB", "decimals": 6,
            "confidence": "MEDIUM",
            "pools": [{"address": POOL, "program": "pumpswap"}],
        },
        "market": [{
            "pool": POOL, "trade_count": 999,
            "volume_usd": "53796.66", "volume_complete": False,
        }],
        "liquidity_observations": [{
            "pool": POOL, "boundary_liquidity_usd": "131859.82",
            "boundary_tx_hash": TX, "classification": "EXACT",
            "evidence_refs": [f"boundary tx {TX}"],
        }],
        "errors": [],
        "evidence_entries": [
            {"filename": "check-9Pq7aLAb.md", "sha256": "a" * 64}
        ],
    }


class _FakeStarter:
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
            "created_at": "2026-12-05T00:00:00Z",
            "updated_at": "2026-12-05T00:00:00Z",
        }
        self.store.save_investigation(record)
        return record


class _PollingStore:
    """Wraps a store; flips a running investigation to completed."""

    def __init__(self, store, report):
        self._store = store
        self.report = report
        self.reads = 0

    def __getattr__(self, name):
        return getattr(self._store, name)

    def get_investigation(self, investigation_id):
        record = self._store.get_investigation(investigation_id)
        if record is None or record.get("status") != "running":
            return record
        self.reads += 1
        record["status"] = "completed"
        record["report"] = self.report
        record["evidence_entries"] = [
            {"filename": "check-9Pq7aLAb.md", "sha256": "a" * 64}
        ]
        self._store.save_investigation(record)
        return dict(record)


# -- the representative objective set -----------------------------------
# Each entry: (objective text, expected mint or None,
# expected criterion ids, expected terminal outcome).
# The fake report satisfies every tool-checkable criterion —
# except ``risk`` and ``volume_liquidity_relationship``, which
# no report can satisfy in this build: the risk tool always
# returns risk_conclusion "none_drawn" and the relationship
# tool always returns "not_assessed", so a non-conclusion is
# recorded as unknown and the run ends partial, never
# completed (P0 evaluator fix, 8 Dec 2026).
# ``findings_explained`` is satisfied only when the other
# criteria are, so it is open on those partial runs too.
# Needs-input and unsupported objectives never run, so they
# carry no criteria.
OBJECTIVES = [
    (f"Investigate {MINT}", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"Investigate this token: {MINT}", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"Please analyse {MINT} for me", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"Check {MINT}", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"Is this token safe? Investigate {MINT}", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "risk", "findings_explained"], "partial"),
    (f"Is {MINT} a scam or a rug pull?", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "risk", "findings_explained"], "partial"),
    (f"Should I buy {MINT}?", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "risk", "findings_explained"], "partial"),
    (f"What is the volume on {MINT}?", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"What is the liquidity of {MINT}?", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"How does the volume relate to the liquidity of {MINT}?", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "volume_liquidity_relationship",
      "findings_explained"], "partial"),
    (f"What pools were found for {MINT}?", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"Give me the evidence for {MINT}", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"Investigate {MINT} again, fresh", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    (f"Is {MINT} risky and how is its volume vs liquidity?", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "risk", "volume_liquidity_relationship",
      "findings_explained"], "partial"),
    (f"Compare {MINT} with {WSOL_MINT}", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
    ("Investigate BONK", None, [], "needs_input"),
    ("What do you think of this token?", None, [], "failed"),
    ("What do you think?", None, [], "failed"),
    ("Hello", None, [], "failed"),
    (f"Monitor {MINT}", MINT,
     ["resolve_identity", "market_context", "solana_evidence",
      "evidence_references", "findings_explained"], "completed"),
]


def _run_one(objective_text: str) -> dict:
    real_store = MemoryStore()
    store = _PollingStore(real_store, _report())
    starter = _FakeStarter(real_store)
    service = TaskService(store)
    runtime = AgentRuntime(
        service, build_tools(store, starter),
        planner=DeterministicPlanner(),
        clock=None, sleep_fn=lambda seconds: None,
        poll_interval_s=0,
    )
    started = time.monotonic()
    task = submit_objective(service, objective_text, "web:harness")
    claimed = service.claim_next("worker-harness")
    if claimed is None:
        outcome = None
    else:
        outcome = runtime.run_task(task["task_id"], "worker-harness")
    elapsed = time.monotonic() - started
    stored = service.get_task(task["task_id"])
    actions = service.list_actions(task["task_id"])
    tool_records = [a for a in actions if a.get("kind") == "tool_call"]
    decision_records = [a for a in actions if a.get("kind") == "decision"]
    result = stored.get("result") or {}
    criteria = result.get("criteria") or {}
    classification = result.get("classification") or {}
    return {
        "objective": objective_text,
        "task_id": task["task_id"],
        "subject_mint": (stored.get("subject") or {}).get("mint"),
        "state": stored.get("state"),
        "outcome": outcome.outcome if outcome is not None else None,
        "elapsed_seconds": round(elapsed, 3),
        # Gap 1 budget fix (9 Dec 2026): tool_calls is now the
        # priced count only, but every execution — priced or
        # await poll — persists an action record, so the claimed
        # total must sum both counters for this check to keep
        # meaning "every claimed execution backed by a record".
        "tool_calls": (
            outcome.tool_calls + outcome.await_tool_calls
            if outcome is not None else 0
        ),
        "tool_records": len(tool_records),
        "decision_records": len(decision_records),
        "criteria": criteria,
        "gaps": result.get("gaps") or [],
        "unknowns": result.get("unknowns") or [],
        "claims": classification.get("claims") or [],
        "inferred_claims": classification.get("inferred_claims") or [],
    }


def test_evaluation_harness_measures_the_performance_contract():
    rows = [_run_one(text) for text, *_ in OBJECTIVES]
    # -- resolution: correct subject (mint, or the correct
    # needs-input / unsupported outcome) -------------------------
    resolved = 0
    for row, (_, expected_mint, _, expected_outcome) in zip(rows, OBJECTIVES):
        if expected_mint is None:
            ok = (
                row["subject_mint"] is None
                and row["outcome"] == expected_outcome
            )
        else:
            ok = (
                row["subject_mint"] == expected_mint
                and row["outcome"] == expected_outcome
            )
        if ok:
            resolved += 1
        else:
            print(f"UNRESOLVED: {row['objective']!r} -> "
                  f"mint={row['subject_mint']} outcome={row['outcome']} "
                  f"(expected mint={expected_mint} "
                  f"outcome={expected_outcome})")
    resolution = resolved / len(OBJECTIVES)
    assert resolution >= 0.95, (
        f"resolution {resolved}/{len(OBJECTIVES)} = {resolution:.2%} "
        "is below the 95% target"
    )
    # -- coverage: expected criteria satisfied across completed runs
    # (risk / volume-relationship objectives end partial by
    # design — see the OBJECTIVES comment — so they are not
    # counted here; their open criteria are asserted below)
    expected_total = 0
    satisfied_total = 0
    for row, (_, _, expected_criteria, _) in zip(rows, OBJECTIVES):
        if row["outcome"] != "completed":
            continue
        for criterion_id in expected_criteria:
            expected_total += 1
            status = (row["criteria"].get(criterion_id) or {}).get("status")
            if status == "satisfied":
                satisfied_total += 1
            else:
                print(f"UNCOVERED: {row['objective']!r} criterion "
                      f"{criterion_id} status={status}")
    coverage = satisfied_total / expected_total if expected_total else 1.0
    assert coverage >= 0.90, (
        f"coverage {satisfied_total}/{expected_total} = {coverage:.2%} "
        "is below the 90% target"
    )
    # -- partial rows: the non-conclusion criteria stay open and
    # surface as gaps, and findings_explained stays open with
    # them (P0 evaluator fix, 8 Dec 2026) -----------------------
    for row, (_, _, expected_criteria, expected_outcome) in zip(
            rows, OBJECTIVES):
        if expected_outcome != "partial":
            continue
        assert row["outcome"] == "partial", (
            f"{row['objective']!r}: expected partial, got "
            f"{row['outcome']}"
        )
        gap_ids = {g.get("criterion") for g in row["gaps"]}
        for criterion_id in ("risk", "volume_liquidity_relationship"):
            if criterion_id not in expected_criteria:
                continue
            status = (row["criteria"].get(criterion_id) or {}).get("status")
            assert status == "open", (
                f"{row['objective']!r}: {criterion_id} status={status}, "
                "expected open (no validated conclusion exists)"
            )
            assert criterion_id in gap_ids, (
                f"{row['objective']!r}: {criterion_id} missing from gaps"
            )
        findings = row["criteria"].get("findings_explained") or {}
        assert findings.get("status") == "open", (
            f"{row['objective']!r}: findings_explained status="
            f"{findings.get('status')}, expected open while a "
            "criterion is unsatisfied"
        )
        assert "findings_explained" in gap_ids
    # -- tool-execution evidence: every claimed execution backed
    # by an action record -----------------------------------------
    for row in rows:
        assert row["tool_records"] == row["tool_calls"], (
            f"{row['objective']!r}: {row['tool_calls']} tool calls "
            f"claimed but {row['tool_records']} action records"
        )
    # -- zero unsupported VERIFIED claims --------------------------
    for row in rows:
        for claim in row["claims"] + row["inferred_claims"]:
            if (claim.get("classification") or "").upper() == "VERIFIED":
                refs = (
                    claim.get("evidence_refs")
                    or claim.get("evidence")
                    or claim.get("refs")
                    or []
                )
                assert refs, (
                    f"{row['objective']!r}: VERIFIED claim without "
                    f"evidence refs: {claim}"
                )
    # -- decisions persisted on every completed run ----------------
    for row in rows:
        if row["outcome"] == "completed":
            assert row["decision_records"] >= 1, (
                f"{row['objective']!r}: no persisted decision records"
            )
    # -- latency recorded (fake runner: sanity only) ---------------
    for row in rows:
        assert row["elapsed_seconds"] < 5.0, (
            f"{row['objective']!r}: fake-run latency "
            f"{row['elapsed_seconds']}s exceeds 5s"
        )
    print(f"HARNESS: resolution {resolved}/{len(OBJECTIVES)} = "
          f"{resolution:.1%}; coverage {satisfied_total}/"
          f"{expected_total} = {coverage:.1%}; "
          f"max latency {max(r['elapsed_seconds'] for r in rows)}s; "
          f"total tool calls {sum(r['tool_calls'] for r in rows)}")
