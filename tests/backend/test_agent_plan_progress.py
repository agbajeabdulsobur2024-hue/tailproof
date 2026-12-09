"""Gap 1 (9 Dec 2026): the agent's plan must be visible in the
progress view the Agent task panel renders.

The runtime already checkpoints the full plan on every intent
and post-execution checkpoint (``backend/agent_runtime.py``),
but ``build_progress`` never exposed it — Run 4 step B was
PARTIAL for exactly this ("No plan was displayed at any
point"). These tests prove the plan is present in the progress
payload, that each step's status is derived from persisted
state only, and that a terminal task keeps its last plan.

Deterministic fixtures only; zero live CoinGecko calls.
"""

from backend.agent_planner import DeterministicPlanner
from backend.agent_runtime import AgentRuntime
from backend.agent_service import submit_objective
from backend.progress import build_plan_view, build_progress
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tools import build_tools

MINT = "So11111111111111111111111111111111111111112"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"


def _plan_dict(actions, reasoning="Test reasoning."):
    return {
        "plan_version": 1,
        "objective_id": "obj",
        "reasoning_summary": reasoning,
        "actions": actions,
        "expected_evidence": ["investigation_report"],
        "known_gaps": [],
        "stop_conditions": ["all readable evidence collected"],
        "planner": "deterministic",
        "planner_error": None,
    }


def _action(action_id, tool, purpose, arguments):
    return {
        "action_id": action_id,
        "tool_name": tool,
        "purpose": purpose,
        "arguments": dict(arguments),
        "success_signal": "done",
        "depends_on": [],
        "priority": "required",
        "closes_gap": "resolve_identity",
    }


def _task_dict(state="executing", checkpoint_data=None):
    return {
        "task_id": "task-plan-1",
        "state": state,
        "objective": f"Investigate {MINT}",
        "success_criteria": [],
        "budgets": None,
        "constraints": None,
        "checkpoint": {"data": checkpoint_data or {}},
        "result": {},
        "updated_at": "2026-12-09T08:00:00Z",
    }


# -- unit: the plan view from a stored checkpoint ----------------------


def test_plan_present_with_planned_step():
    """A checkpointed plan surfaces with its steps, initially
    planned — the panel can show it from the first step."""
    checkpoint = {
        "plan": _plan_dict([
            _action(
                "a-investigate", "investigate_token",
                "Start an evidence-backed investigation for the mint.",
                {"mint": MINT},
            ),
        ]),
        "intended_action": _action(
            "a-investigate#r1", "investigate_token",
            "Start an evidence-backed investigation for the mint.",
            {"mint": MINT},
        ),
    }
    view = build_progress(_task_dict(), [])
    assert view["plan"] is None  # no plan in this checkpoint
    view = build_progress(_task_dict(checkpoint_data=checkpoint), [])
    plan = view["plan"]
    assert plan is not None
    assert plan["reasoning_summary"] == "Test reasoning."
    assert plan["planner"] == "deterministic"
    assert len(plan["steps"]) == 1
    step = plan["steps"][0]
    assert step["tool"] == "investigate_token"
    assert step["purpose"].startswith("Start an evidence-backed")
    # It is the intended action and the task is running.
    assert step["status"] == "in_progress"


def test_plan_step_ticks_done_only_on_matching_arguments():
    """A step is done only when a completed tool record matches
    its tool AND arguments — the same tool for different
    arguments (another evidence ref, another poll) never ticks
    this step off."""
    plan = _plan_dict([
        _action(
            "a-evidence", "get_evidence",
            "Retrieve the stored evidence for ev1.json.",
            {"investigation_id": "inv-1", "ref": "ev1.json"},
        ),
    ])
    checkpoint = {"plan": plan}
    other_ref = {
        "action_id": "a-evidence#r5",
        "kind": "tool_call",
        "status": "completed",
        "payload": {
            "tool": "get_evidence",
            "arguments": {"investigation_id": "inv-1", "ref": "ev2.json"},
        },
    }
    view = build_progress(_task_dict(checkpoint_data=checkpoint),
                          [other_ref])
    assert view["plan"]["steps"][0]["status"] == "planned"
    matching = {
        "action_id": "a-evidence#r6",
        "kind": "tool_call",
        "status": "completed",
        "payload": {
            "tool": "get_evidence",
            "arguments": {"investigation_id": "inv-1", "ref": "ev1.json"},
        },
    }
    view = build_progress(_task_dict(checkpoint_data=checkpoint),
                          [other_ref, matching])
    assert view["plan"]["steps"][0]["status"] == "done"
    # A failed attempt never ticks the step off.
    failed = dict(matching)
    failed["status"] = "failed"
    view = build_progress(_task_dict(checkpoint_data=checkpoint),
                          [other_ref, failed])
    assert view["plan"]["steps"][0]["status"] == "planned"


def test_plan_absent_when_nothing_checkpointed():
    """A queued task that planned nothing yet carries no plan —
    absence is honest, never an empty placeholder."""
    assert build_progress(_task_dict(state="queued"), [])["plan"] is None
    assert build_plan_view({}, [], "queued") is None
    assert build_plan_view({"plan": {"actions": []}}, [], "queued") is None
    assert build_plan_view({"plan": "not-a-dict"}, [], "queued") is None


def test_completed_actions_carry_arguments():
    """The progress payload exposes each completed action's
    arguments (already stored on the record) so the panel — or
    any consumer — can match completions to planned steps."""
    actions = [{
        "action_id": "a-market#r3",
        "kind": "tool_call",
        "status": "completed",
        "payload": {
            "tool": "get_market_overview",
            "arguments": {"investigation_id": "inv-1"},
        },
    }]
    view = build_progress(_task_dict(), actions)
    assert view["completed_actions"][0]["arguments"] == {
        "investigation_id": "inv-1",
    }


# -- turn poll: the live panel's read path carries the plan --------

def test_turn_poll_carries_linked_task_plan(tmp_path):
    """The Agent task panel reads the linked task through the
    turn poll (the ungated read for the anonymous web UI) — the
    poll must carry the plan, with the executed step done and
    the next step in progress, or the panel can never show it."""
    import time

    from fastapi.testclient import TestClient

    from backend.main import create_app
    from test_api import _test_config

    class PlannedRoute:
        def __init__(self):
            self.linked_task_id = None

        def __call__(self, store, tools, session, message, mint,
                     investigation_id, *, retry=False, task_service=None,
                     runtime=None, run_task=None):
            task = task_service.create_task(
                f"Investigate {mint or 'token'}",
                "test-owner",
                {"kind": "token_investigation", "mint": mint},
                source="assistant",
            )
            self.linked_task_id = task["task_id"]
            worker = f"planned-test-{task['task_id'][:8]}"
            task_service.claim_task(task["task_id"], worker)
            task_service.checkpoint(
                task["task_id"], worker, "step-1-intent", 1,
                {
                    "investigation_id": "inv-plan-1",
                    "investigation_status": "running",
                    "completed": [],
                    "observations": [],
                    "evidence_refs": [],
                    # The runtime checkpoints the full plan here.
                    "intended_action": _action(
                        "a-investigate#r1", "investigate_token",
                        "Start an evidence-backed investigation.",
                        {"mint": mint},
                    ),
                    "plan": _plan_dict([
                        _action(
                            "a-investigate", "investigate_token",
                            "Start an evidence-backed investigation.",
                            {"mint": mint},
                        ),
                    ]),
                },
            )
            task_service.record_action(
                task["task_id"], worker, "a-investigate#r1", "tool_call",
                "completed",
                payload={
                    "tool": "investigate_token",
                    "arguments": {"mint": mint},
                },
            )
            # The post-execution checkpoint still carries the
            # same plan — now its step is done — plus the next
            # plan (await), whose step is in progress.
            task_service.checkpoint(
                task["task_id"], worker, "step-1", 1,
                {
                    "investigation_id": "inv-plan-1",
                    "investigation_status": "running",
                    "completed": ["investigate_token"],
                    "observations": [],
                    "evidence_refs": [],
                    "intended_action": _action(
                        "a-await#r2", "await_investigation",
                        "Check whether the background investigation finished.",
                        {"investigation_id": "inv-plan-1"},
                    ),
                    "plan": _plan_dict([
                        _action(
                            "a-await", "await_investigation",
                            "Check whether the background investigation finished.",
                            {"investigation_id": "inv-plan-1"},
                        ),
                    ], reasoning=(
                        "The investigation is running; await its "
                        "result before reading any report."
                    )),
                },
            )
            return {
                "session_id": session.get("session_id"),
                "reply": "started investigation task",
                "tool_calls": [],
                "evidence_refs": [],
                "provider": "agent-runtime",
                "fallback": False,
                "fallback_reason": None,
                "task_id": task["task_id"],
                "task_state": task_service.get_task(
                    task["task_id"],
                )["state"],
            }

    route = PlannedRoute()
    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path), store=store,
        assistant_route_fn=route,
    )
    client = TestClient(app)
    created = client.post("/api/assistant", json={
        "message": f"Investigate {MINT}",
        "mint": MINT,
        "async_turn": True,
    }).json()
    turn = None
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        turn = client.get(
            f"/api/assistant/turns/{created['turn_id']}"
        ).json()
        if turn["state"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(0.1)
    assert turn is not None
    linked = turn.get("linked_task")
    assert linked is not None
    plan = linked["progress"]["plan"]
    assert plan is not None
    assert plan["reasoning_summary"].startswith(
        "The investigation is running; await"
    )
    assert len(plan["steps"]) == 1
    assert plan["steps"][0]["tool"] == "await_investigation"
    assert plan["steps"][0]["status"] == "in_progress"
    # The executed investigate step is visible as a completed
    # action alongside the plan.
    tools = [
        a["tool"]
        for a in linked["progress"]["completed_actions"]
    ]
    assert tools == ["investigate_token"]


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
            "pool": pool,
            "created_at": "2026-12-05T00:00:00Z",
            "updated_at": "2026-12-05T00:00:00Z",
        }
        self.store.save_investigation(record)
        return record


class _PollingStore:
    """Flips a running investigation to completed after N reads."""

    def __init__(self, store, report, *, complete_after_reads=0):
        self._store = store
        self.report = report
        self.complete_after_reads = complete_after_reads
        self.reads = 0

    def __getattr__(self, name):
        return getattr(self._store, name)

    def get_investigation(self, investigation_id):
        record = self._store.get_investigation(investigation_id)
        if record is None or record.get("status") != "running":
            return record
        self.reads += 1
        if self.reads > self.complete_after_reads:
            record["status"] = "completed"
            record["report"] = self.report
            record["evidence_entries"] = [
                {"filename": "ev1.json", "sha256": "abc"},
            ]
            self._store.save_investigation(record)
            return dict(record)
        return record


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


def test_completed_run_progress_carries_last_plan_with_done_step():
    """End to end, real runtime + deterministic planner: the
    terminal task's progress carries its last checkpointed plan,
    the executed step is done (never left 'in progress'), and
    the terminal state is intact."""
    real_store = MemoryStore()
    store = _PollingStore(real_store, _full_report())
    starter = _FakeStarter(real_store)
    service = TaskService(store)
    runtime = AgentRuntime(
        service, build_tools(store, starter),
        planner=DeterministicPlanner(),
        sleep_fn=lambda seconds: None, poll_interval_s=0,
    )
    task = submit_objective(service, f"Investigate {MINT}", "web:test")
    claimed = service.claim_next("worker-1")
    assert claimed is not None
    outcome = runtime.run_task(task["task_id"], "worker-1")
    assert outcome.outcome == "completed"
    assert outcome.terminal_state == "completed"
    stored = service.get_task(task["task_id"])
    assert stored["state"] == "completed"
    progress = build_progress(
        stored, service.list_actions(task["task_id"]),
        classification=(stored.get("result") or {}).get("classification"),
    )
    plan = progress["plan"]
    assert plan is not None
    assert plan["reasoning_summary"]
    assert len(plan["steps"]) >= 1
    # The last plan's step ran to completion: done, not stuck
    # in progress on a finished task.
    assert all(s["status"] == "done" for s in plan["steps"])
    assert progress["state"] == "completed"
    assert progress["stage"] == "finished"
