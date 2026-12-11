"""F4 (readability programme, Phase 2): investigation→task link
and objective persistence.

The agent runtime stamps the investigation a task started with
that task's id and the objective request (verbatim) on the
investigation record, so a stored report page can link to the
agent task and show what the agent understood. No migration:
investigation records are a JSONB ``data`` dict, so ``task_id`` /
``objective`` are plain new keys.

Deterministic fixtures/mocks only; zero live CoinGecko calls.
The runtime harness (FakeStarter / PollingStore / _setup /
_run_objective) mirrors tests/backend/test_ws2_agent_runtime.py.
"""

from backend.agent_objective import interpret_objective
from backend.agent_planner import DeterministicPlanner, WorkingState
from backend.agent_runtime import (
    AgentRuntime,
    link_investigation_to_task,
)
from backend.agent_service import submit_objective
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tools import build_tools

MINT = "So11111111111111111111111111111111111111112"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"


def _full_report():
    return {
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
        "identity": {
            "name": "Wrapped SOL", "symbol": "SOL", "decimals": 9,
            "confidence": "HIGH",
            "pools": [{"address": POOL, "program": "Raydium",
                       "name": "SOL/USDC"}],
        },
        "market": [{"pool": POOL, "trade_count": 42,
                    "volume_usd": "1000", "current_price_usd": "1.5"}],
        "liquidity_observations": [{
            "pool": POOL, "boundary_liquidity_usd": "500",
            "boundary_tx_hash": TX, "classification": "EXACT",
            "evidence_refs": ["ev1.json"],
        }],
    }


class FakeStarter:
    """Investigation starter: records running investigations."""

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


def _setup(report=None, *, complete_after_reads=0, fail=False):
    """(service, store, starter, runtime) over a MemoryStore."""
    real_store = MemoryStore()
    store = PollingStore(
        real_store, report if report is not None else _full_report(),
        complete_after_reads=complete_after_reads, fail=fail,
    )
    starter = FakeStarter(real_store)
    service = TaskService(store)
    runtime = AgentRuntime(
        service, build_tools(store, starter),
        planner=DeterministicPlanner(),
        clock=None, sleep_fn=lambda seconds: None,
        poll_interval_s=0,
    )
    return service, store, starter, runtime


def _run_objective(service, runtime, request, **kwargs):
    task = submit_objective(service, request, "web:test", **kwargs)
    claimed = service.claim_next("worker-1")
    assert claimed is not None
    return task, runtime.run_task(task["task_id"], "worker-1")


def _bare_record(investigation_id="inv-1"):
    return {
        "investigation_id": investigation_id,
        "status": "completed",
        "mint": MINT,
        "pool": POOL,
        "created_at": "2026-12-05T00:00:00Z",
        "updated_at": "2026-12-05T00:00:00Z",
    }


# -- link_investigation_to_task ---------------------------------------

def test_link_stamps_task_id_and_verbatim_objective():
    store = MemoryStore()
    store.save_investigation(_bare_record())
    assert link_investigation_to_task(
        store, "inv-1", "task-abc", f"Investigate {MINT}"
    ) is True
    record = store.get_investigation("inv-1")
    assert record["task_id"] == "task-abc"
    assert record["objective"] == f"Investigate {MINT}"


def test_link_never_overwrites_an_existing_task_id():
    store = MemoryStore()
    record = _bare_record()
    record["task_id"] = "task-first"
    record["objective"] = "Investigate first"
    store.save_investigation(record)
    assert link_investigation_to_task(
        store, "inv-1", "task-second", "Investigate second"
    ) is False
    record = store.get_investigation("inv-1")
    assert record["task_id"] == "task-first"
    assert record["objective"] == "Investigate first"


def test_link_blank_objective_stamps_task_only():
    store = MemoryStore()
    store.save_investigation(_bare_record())
    assert link_investigation_to_task(store, "inv-1", "task-abc", "   ") \
        is True
    record = store.get_investigation("inv-1")
    assert record["task_id"] == "task-abc"
    assert "objective" not in record


def test_link_missing_record_is_a_quiet_no():
    store = MemoryStore()
    assert link_investigation_to_task(
        store, "inv-missing", "task-abc", f"Investigate {MINT}"
    ) is False


def test_link_save_failure_never_raises():
    store = MemoryStore()
    store.save_investigation(_bare_record())

    class FailingStore:
        def get_investigation(self, investigation_id):
            return store.get_investigation(investigation_id)

        def save_investigation(self, record):
            raise RuntimeError("store down")

    assert link_investigation_to_task(
        FailingStore(), "inv-1", "task-abc", f"Investigate {MINT}"
    ) is False
    # The in-memory record the helper mutated is not persisted —
    # the stored record still carries no link, honestly.
    assert "task_id" not in store.get_investigation("inv-1")


# -- runtime wiring ----------------------------------------------------

def test_full_run_links_investigation_to_task_and_objective():
    service, store, starter, runtime = _setup()
    task, outcome = _run_objective(
        service, runtime, f"Investigate {MINT}")
    assert outcome.outcome == "completed"
    assert starter.calls == [MINT]
    record = store.get_investigation("inv-1")
    assert record is not None
    assert record["task_id"] == task["task_id"]
    assert record["objective"] == f"Investigate {MINT}"
    # The task result still carries the investigation id the
    # other way round.
    assert outcome.result["investigation_id"] == "inv-1"


def test_direct_engine_record_keeps_no_link_or_objective():
    # A record the runtime never touched (direct engine check,
    # like the seeded JOB record) carries neither field — the
    # strip's honest absence, not a backfill.
    store = MemoryStore()
    store.save_investigation(_bare_record("inv-direct"))
    record = store.get_investigation("inv-direct")
    assert "task_id" not in record
    assert "objective" not in record


# -- _finish_evaluation backstop ---------------------------------------
# A run resumed from a pre-F4 checkpoint has investigate_token
# already completed, so the loop never stamps the link; the
# finish path must stamp it before the task closes.

def test_finish_evaluation_backstop_links_resumed_run():
    from backend.agent_budgets import BudgetTracker, resolve_budgets
    from backend.agent_evaluator import Evaluation

    service, store, starter, runtime = _setup()
    task = submit_objective(service, f"Investigate {MINT}", "web:test")
    claimed = service.claim_next("worker-1")
    assert claimed is not None
    # The investigation exists (started pre-F4) but carries no
    # link — the shape a resumed run finds.
    record = _bare_record("inv-9")
    record["status"] = "completed"
    record["report"] = _full_report()
    record["evidence_entries"] = [{"filename": "ev1.json",
                                    "sha256": "abc"}]
    store.save_investigation(record)
    objective = interpret_objective(
        f"Investigate {MINT}", task["task_id"])
    state = WorkingState(objective, {"investigation_id": "inv-9"})
    tracker = BudgetTracker(resolve_budgets(None, {}))
    outcome = runtime._finish_evaluation(
        task["task_id"], "worker-1", state, objective, tracker,
        Evaluation(decision="partial", reason="test backstop"),
    )
    assert outcome.outcome == "partial"
    record = store.get_investigation("inv-9")
    assert record["task_id"] == task["task_id"]
    assert record["objective"] == f"Investigate {MINT}"
