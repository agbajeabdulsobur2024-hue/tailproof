"""WS6 — interface integration tests (agent spec §13, §17 G55–G60).

Covers, end to end over the FastAPI app with a fake engine runner
(zero live CoinGecko calls):

- Public API gating (decision 6): disabled surface denies even a
  valid key; enabled surface needs a valid bearer key; tenants are
  isolated on every read/write; lists are never global; creation
  is rate-limited; idempotent creation returns the original task.
- Task operations (§13.1): create / status / progress / result /
  evidence / continue / cancel, all on the shared WS1/WS2
  services, with the WS3 classification on the result.
- Classification on the stored report + memory for direct
  POST /api/investigate (WS6 items 2–3).
- POST /api/assistant rewired through task creation (WS2 seam):
  investigation objectives become durable tasks, active tasks
  answer with persisted progress, completed tasks answer
  follow-ups from the stored report, and non-objectives keep the
  legacy Q&A path.
- MCP over stdio (subprocess smoke test): initialize, tools/list,
  tools/call create_task, all under the same auth gate.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.agent_service import build_runtime
from backend.auth import TenantRateLimiter
from backend.config import BackendConfig
from backend.main import create_app
from backend.monitoring import extract_observation
from backend.monitor_service import MonitorService
from backend.public_api import start_task_run
from backend.store import MemoryStore
from backend.task_service import TaskService
from test_api import (
    JOB_MINT,
    _fake_report,
    _fake_runner,
    _poll_completed,
    _test_config,
)

BONK_MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"


def _enabled_config(tmp_path, *, public_api_enabled=True) -> BackendConfig:
    base = _test_config(tmp_path)
    return BackendConfig(
        frontend_origin=base.frontend_origin,
        port=base.port,
        database_url=base.database_url,
        solana_rpc_url=base.solana_rpc_url,
        accounting_path=base.accounting_path,
        evidence_dir=base.evidence_dir,
        coingecko_key_configured=base.coingecko_key_configured,
        llm_provider_configured=base.llm_provider_configured,
        llm_provider=base.llm_provider,
        environment=base.environment,
        health_live_usage=base.health_live_usage,
        telegram_bot_token_configured=base.telegram_bot_token_configured,
        api_keys={"tenant-a": "secret-a", "tenant-b": "secret-b"},
        public_api_enabled=public_api_enabled,
    )


class _FakeCollector:
    """One collected baseline observation, built from the fake report."""

    def __init__(self, report):
        self._report = report
        self.calls: list[str] = []

    def collect(self, subscription):
        self.calls.append(subscription["subscription_id"])
        return {
            "status": "collected",
            "observation": extract_observation(
                self._report,
                subscription_id=subscription["subscription_id"],
                owner=subscription["owner"],
                investigation_id="inv-1",
                observed_at="2026-12-05T00:00:00Z",
            ),
        }


def _make_client(tmp_path, monkeypatch, *, engine_runner=_fake_runner,
                 public_api_enabled=True):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = MemoryStore()
    app = create_app(
        config=_enabled_config(
            tmp_path, public_api_enabled=public_api_enabled
        ),
        store=store,
        engine_runner=engine_runner,
    )
    # Fast runtime for tests: short real await polls. A no-op
    # sleep with a zero poll interval spins through the tool-call
    # budget before the 50 ms fake runner finishes, so the task
    # ends partial; 50 ms polls let the investigation complete
    # well inside the budget.
    service = app.state.task_service
    wrapped = lambda mint, pool=None: app.state.start_investigation(
        mint, pool, source="agent_runtime"
    )
    fast_runtime = build_runtime(
        service, store, wrapped,
        sleep_fn=time.sleep, poll_interval_s=0.05,
    )
    app.state.agent_runtime = fast_runtime
    app.state.public_services.run_task = (
        lambda task_id: start_task_run(
            service, fast_runtime, task_id, worker_prefix="api"
        )
    )
    fake_monitor = MonitorService(
        store, service,
        collector=_FakeCollector(_fake_report(JOB_MINT)),
        runtime=fast_runtime,
    )
    app.state.monitor_service = fake_monitor
    app.state.public_services.monitor = fake_monitor
    client = TestClient(app)
    client.store = store
    return client


@pytest.fixture()
def client(tmp_path, monkeypatch):
    return _make_client(tmp_path, monkeypatch)


@pytest.fixture()
def disabled_client(tmp_path, monkeypatch):
    return _make_client(tmp_path, monkeypatch, public_api_enabled=False)


AUTH_A = {"Authorization": "Bearer secret-a"}
AUTH_B = {"Authorization": "Bearer secret-b"}


def _wait_task(store, task_id, states, timeout_s=15.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        task = store.get_task(task_id)
        if task is not None and task.get("state") in states:
            return task
        time.sleep(0.05)
    raise AssertionError(
        f"task {task_id} never reached {states}; "
        f"last state: "
        f"{(store.get_task(task_id) or {}).get('state')}"
    )


def _create_task(client, objective, headers=AUTH_A, **kwargs):
    resp = client.post(
        "/api/tasks", json={"objective": objective, **kwargs},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


# -- gating (decision 6) -----------------------------------------------------

def test_public_surface_disabled_denies_even_a_valid_key(disabled_client):
    resp = disabled_client.post(
        "/api/tasks",
        json={"objective": f"Investigate {JOB_MINT}"},
        headers=AUTH_A,
    )
    assert resp.status_code == 403
    assert "not enabled" in resp.json()["detail"]


def test_public_surface_needs_a_valid_bearer_key(client):
    resp = client.post(
        "/api/tasks", json={"objective": f"Investigate {JOB_MINT}"}
    )
    assert resp.status_code == 401
    resp = client.post(
        "/api/tasks",
        json={"objective": f"Investigate {JOB_MINT}"},
        headers={"Authorization": "Bearer wrong"},
    )
    assert resp.status_code == 401
    resp = client.post(
        "/api/tasks",
        json={"objective": f"Investigate {JOB_MINT}"},
        headers={"Authorization": "Basic secret-a"},
    )
    assert resp.status_code == 401


def test_health_reports_the_public_api_gate(client):
    health = client.get("/health").json()
    assert health["public_api"] == {
        "enabled": True, "keys_configured": 2, "oidc_configured": False,
    }
    assert "monitoring" in health


# -- tasks: create / status / progress / result / evidence -------------------

def test_create_task_runs_to_completed_with_classification(client):
    task = _create_task(client, f"Investigate {JOB_MINT}")
    assert task["owner"] == "tenant-a"
    assert task["state"] == "queued"
    assert task["task_id"]
    done = _wait_task(
        client.store, task["task_id"], ("completed", "partial", "failed")
    )
    assert done["state"] == "completed"
    result = done["result"]
    assert result["investigation_id"]
    classification = result["classification"]
    assert classification["coverage"], "coverage matrix is present"
    assert {a["area"] for a in classification["coverage"]} == {
        "token_identity", "pool_discovery", "market_context",
        "liquidity_measurement", "on_chain_evidence",
    }
    assert classification["completion"]["status"] == "complete"
    assert classification["action_trace"], "action trace is present"
    assert "Powered by CoinGecko" in result["attribution"]
    # The API result endpoint serves the same stored result.
    resp = client.get(
        f"/api/tasks/{task['task_id']}/result", headers=AUTH_A
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["result"]["classification"] == classification


def test_slow_investigation_completes_instead_of_burning_budget(
    tmp_path, monkeypatch,
):
    """WS6 seam fix (agent_runtime await pacing): an
    investigation slower than one poll interval must complete,
    not end partial with the tool-call budget exhausted. Before
    the fix the await loop spun through all 12 tool calls in
    milliseconds once the first await saw "running"."""
    def _slow_runner(mint, pool):
        time.sleep(0.35)
        return _fake_runner(mint, pool)

    slow = _make_client(tmp_path, monkeypatch, engine_runner=_slow_runner)
    task = _create_task(slow, f"Investigate {JOB_MINT}")
    done = _wait_task(
        slow.store, task["task_id"], ("completed", "partial", "failed")
    )
    assert done["state"] == "completed"
    assert done["result"]["classification"]["completion"]["status"] \
        == "complete"


def test_task_progress_shape(client):
    task = _create_task(client, f"Investigate {JOB_MINT}")
    resp = client.get(
        f"/api/tasks/{task['task_id']}/progress", headers=AUTH_A
    )
    assert resp.status_code == 200
    progress = resp.json()["data"]
    assert progress["task_id"] == task["task_id"]
    assert progress["stage"]
    assert progress["trying_to_establish"]
    assert progress["remaining_budget"]["max_tool_calls"] == 12
    assert progress["remaining_budget"]["tool_calls"] >= 0
    assert progress["needs_user_input"] is False
    assert progress["waiting"] is None or isinstance(
        progress["waiting"], str
    )


def test_task_result_409_while_running(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def _blocking_runner(mint, pool):
        started.set()
        assert release.wait(timeout=10.0)
        return _fake_runner(mint, pool)

    blocking = _make_client(
        tmp_path, monkeypatch, engine_runner=_blocking_runner
    )
    # Slow the runtime's await polls so the investigation is still
    # running when the result is requested.
    service = blocking.app.state.task_service if hasattr(
        blocking, "app"
    ) else None
    task = _create_task(blocking, f"Investigate {JOB_MINT}")
    assert started.wait(timeout=10.0), "runner never started"
    resp = blocking.get(
        f"/api/tasks/{task['task_id']}/result", headers=AUTH_A
    )
    assert resp.status_code == 409
    assert "no result" in resp.json()["detail"]
    progress = blocking.get(
        f"/api/tasks/{task['task_id']}/progress", headers=AUTH_A
    ).json()["data"]
    assert progress["state"] in (
        "planning", "validating", "executing", "awaiting_tool",
        "evaluating",
    )
    assert progress["waiting"] or progress["stage"]
    release.set()
    _wait_task(
        blocking.store, task["task_id"],
        ("completed", "partial", "failed"),
    )


def test_task_evidence_returns_persisted_refs_only(client):
    task = _create_task(client, f"Investigate {JOB_MINT}")
    _wait_task(
        client.store, task["task_id"], ("completed", "partial", "failed")
    )
    resp = client.get(
        f"/api/tasks/{task['task_id']}/evidence", headers=AUTH_A
    )
    assert resp.status_code == 200
    evidence = resp.json()["data"]
    assert evidence["investigation_id"]
    assert evidence["evidence_refs"], "stored refs are returned"
    assert evidence["classification"]["coverage"]
    assert evidence["evidence_entries"]


# -- tenant isolation (G58) ---------------------------------------------------

def test_tenant_isolation_on_every_task_operation(client):
    task = _create_task(client, f"Investigate {JOB_MINT}")
    task_id = task["task_id"]
    # The other tenant's list never contains it, and every direct
    # read is 404 (foreign ids are indistinguishable from unknown).
    assert client.get("/api/tasks", headers=AUTH_B).json()["data"] == []
    for path in (
        f"/api/tasks/{task_id}",
        f"/api/tasks/{task_id}/progress",
        f"/api/tasks/{task_id}/result",
        f"/api/tasks/{task_id}/evidence",
    ):
        assert client.get(path, headers=AUTH_B).status_code == 404
    assert client.post(
        f"/api/tasks/{task_id}/cancel", headers=AUTH_B
    ).status_code == 404
    assert client.post(
        f"/api/tasks/{task_id}/continue", headers=AUTH_B
    ).status_code == 404
    # The owner can still read it.
    assert client.get(
        f"/api/tasks/{task_id}", headers=AUTH_A
    ).status_code == 200


def test_task_lists_are_owner_scoped_not_global(client):
    _create_task(client, f"Investigate {JOB_MINT}")
    _create_task(client, f"Investigate {BONK_MINT}", headers=AUTH_B)
    mine = client.get("/api/tasks", headers=AUTH_A).json()["data"]
    theirs = client.get("/api/tasks", headers=AUTH_B).json()["data"]
    assert len(mine) == 1 and mine[0]["owner"] == "tenant-a"
    assert len(theirs) == 1 and theirs[0]["owner"] == "tenant-b"


def test_idempotent_task_creation_returns_the_original(client):
    headers = dict(AUTH_A, **{"Idempotency-Key": "key-1"})
    first = _create_task(
        client, f"Investigate {JOB_MINT}", headers=headers
    )
    second = _create_task(
        client, f"Investigate {JOB_MINT}", headers=headers
    )
    assert second["task_id"] == first["task_id"]
    mine = client.get("/api/tasks", headers=AUTH_A).json()["data"]
    assert len(mine) == 1


def test_task_creation_rate_limit(tmp_path, monkeypatch):
    limited = _make_client(tmp_path, monkeypatch)
    limited.app.state.public_services.rate_limiter = TenantRateLimiter(
        limit=1, window_s=3600
    )
    _create_task(limited, f"Investigate {JOB_MINT}")
    resp = limited.post(
        "/api/tasks",
        json={"objective": f"Investigate {BONK_MINT}"},
        headers=AUTH_A,
    )
    assert resp.status_code == 429


def test_invalid_task_request_is_422(client):
    resp = client.post(
        "/api/tasks", json={"objective": "   "}, headers=AUTH_A
    )
    assert resp.status_code == 422
    resp = client.post(
        "/api/tasks",
        json={
            "objective": f"Investigate {JOB_MINT}",
            "budgets": {"max_tool_calls": "many"},
        },
        headers=AUTH_A,
    )
    assert resp.status_code == 422


# -- continue / cancel --------------------------------------------------------

def test_continue_resumes_a_needs_input_task(client):
    task = _create_task(client, "Investigate BONK")
    parked = _wait_task(
        client.store, task["task_id"], ("needs_user_input",)
    )
    assert "mint" in (parked["result"]["termination_reason"] or "").lower()
    resp = client.post(
        f"/api/tasks/{task['task_id']}/continue", headers=AUTH_A
    )
    assert resp.status_code == 200
    # Without new information it parks again with the same reason.
    parked_again = _wait_task(
        client.store, task["task_id"], ("needs_user_input",),
        timeout_s=15.0,
    )
    assert parked_again["state"] == "needs_user_input"


def test_continue_terminal_task_is_409(client):
    task = _create_task(client, f"Investigate {JOB_MINT}")
    _wait_task(
        client.store, task["task_id"], ("completed", "partial", "failed")
    )
    resp = client.post(
        f"/api/tasks/{task['task_id']}/continue", headers=AUTH_A
    )
    assert resp.status_code == 409


def test_cancel_stops_a_running_task(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def _blocking_runner(mint, pool):
        started.set()
        assert release.wait(timeout=10.0)
        return _fake_runner(mint, pool)

    blocking = _make_client(
        tmp_path, monkeypatch, engine_runner=_blocking_runner
    )
    task = _create_task(blocking, f"Investigate {JOB_MINT}")
    assert started.wait(timeout=10.0)
    resp = blocking.post(
        f"/api/tasks/{task['task_id']}/cancel", headers=AUTH_A
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["state"] == "cancelled"
    release.set()
    time.sleep(0.5)
    assert blocking.store.get_task(task["task_id"])["state"] == "cancelled"
    # A terminal task cannot be cancelled again.
    assert blocking.post(
        f"/api/tasks/{task['task_id']}/cancel", headers=AUTH_A
    ).status_code == 409


# -- classification + memory on the direct endpoint (WS6 items 2–3) ----------

def test_direct_investigate_stores_classification_and_memory(client):
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    classification = record.get("classification")
    assert classification is not None, (
        "WS3 classification is attached to the stored report"
    )
    assert len(classification["coverage"]) == 5
    # No evaluator record exists for a direct engine run, so
    # completion is unknown — stated, never assumed complete.
    assert classification["completion"]["status"] == "unknown"
    assert record.get("memory_recorded", {}).get("recorded") is True
    history = client.store.list_investigation_history(
        "direct", JOB_MINT, limit=5
    )
    assert len(history) == 1
    assert history[0]["investigation_id"] == record["investigation_id"]
    # The list summary carries the completion status too.
    summaries = client.get("/api/investigations").json()
    mine = next(
        s for s in summaries
        if s["investigation_id"] == record["investigation_id"]
    )
    assert mine["completion_status"] == "unknown"


def test_direct_investigate_failure_records_no_memory(tmp_path, monkeypatch):
    def _failing_runner(mint, pool):
        raise RuntimeError("engine exploded")

    failing = _make_client(
        tmp_path, monkeypatch, engine_runner=_failing_runner
    )
    resp = failing.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    deadline = time.monotonic() + 10.0
    record = None
    while time.monotonic() < deadline:
        record = failing.get(
            f"/api/investigations/{resp.json()['investigation_id']}"
        ).json()
        if record["status"] == "failed":
            break
        time.sleep(0.05)
    assert record["status"] == "failed"
    assert "classification" not in record
    assert "memory_recorded" not in record
    assert failing.store.list_investigation_history(
        "direct", JOB_MINT, limit=5
    ) == []


# -- subscriptions / events ---------------------------------------------------

def test_subscription_lifecycle_is_owner_scoped(client):
    resp = client.post(
        "/api/subscriptions",
        json={
            "mint": JOB_MINT,
            "conditions": [
                {"type": "price_change_pct", "threshold_pct": 50.0}
            ],
        },
        headers=AUTH_A,
    )
    assert resp.status_code == 201, resp.text
    sub = resp.json()["data"]
    assert sub["owner"] == "tenant-a"
    assert sub["state"] == "active"
    assert sub["baseline_status"] == "complete"
    sub_id = sub["subscription_id"]
    # The other tenant sees nothing: empty list, 404 on direct reads.
    assert client.get(
        "/api/subscriptions", headers=AUTH_B
    ).json()["data"] == []
    assert client.get(
        f"/api/subscriptions/{sub_id}", headers=AUTH_B
    ).status_code == 404
    assert client.post(
        f"/api/subscriptions/{sub_id}/pause", headers=AUTH_B
    ).status_code == 404
    # Owner pause / resume / cancel.
    paused = client.post(
        f"/api/subscriptions/{sub_id}/pause", headers=AUTH_A
    )
    assert paused.status_code == 200
    assert paused.json()["data"]["state"] == "paused"
    resumed = client.post(
        f"/api/subscriptions/{sub_id}/resume", headers=AUTH_A
    )
    assert resumed.status_code == 200
    assert resumed.json()["data"]["state"] == "active"
    # The baseline observation is inspectable.
    obs = client.get(
        f"/api/subscriptions/{sub_id}/observations", headers=AUTH_A
    )
    assert obs.status_code == 200
    assert len(obs.json()["data"]) == 1
    cancelled = client.post(
        f"/api/subscriptions/{sub_id}/cancel", headers=AUTH_A
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["state"] == "cancelled"
    assert client.post(
        f"/api/subscriptions/{sub_id}/pause", headers=AUTH_A
    ).status_code == 409
    # No events exist yet (no observation schedule has run).
    assert client.get("/api/events", headers=AUTH_A).json()["data"] == []
    assert client.get(
        "/api/events/does-not-exist", headers=AUTH_A
    ).status_code == 404


def test_subscription_requires_explicit_conditions(client):
    resp = client.post(
        "/api/subscriptions",
        json={"mint": JOB_MINT, "conditions": []},
        headers=AUTH_A,
    )
    assert resp.status_code == 422
    resp = client.post(
        "/api/subscriptions",
        json={"mint": "not-a-mint", "conditions": [
            {"type": "price_change_pct", "threshold_pct": 50.0}
        ]},
        headers=AUTH_A,
    )
    assert resp.status_code == 422


# -- assistant rewired through task creation ----------------------------------

def _assistant(client, message, session_id=None, **kwargs):
    body = {"message": message}
    if session_id:
        body["session_id"] = session_id
    body.update(kwargs)
    return client.post("/api/assistant", json=body)


def test_assistant_investigation_creates_a_task(client):
    resp = _assistant(client, f"Investigate {JOB_MINT}")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["provider"] == "agent-runtime"
    assert data["task_id"]
    assert data["task_state"] == "queued"
    assert data["task_id"] in data["reply"]
    done = _wait_task(
        client.store, data["task_id"],
        ("completed", "partial", "failed"),
    )
    assert done["state"] == "completed"
    assert done["result"]["classification"]["coverage"]
    # Runtime runs are recorded under the session owner — and NOT
    # duplicated into the "direct" bucket.
    session_id = data["session_id"]
    history = client.store.list_investigation_history(
        f"session:{session_id}", JOB_MINT, limit=5
    )
    assert len(history) == 1
    assert client.store.list_investigation_history(
        "direct", JOB_MINT, limit=5
    ) == []


def test_assistant_progress_while_task_runs(tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def _blocking_runner(mint, pool):
        started.set()
        assert release.wait(timeout=10.0)
        return _fake_runner(mint, pool)

    blocking = _make_client(
        tmp_path, monkeypatch, engine_runner=_blocking_runner
    )
    first = _assistant(blocking, f"Investigate {JOB_MINT}")
    assert first.status_code == 200
    task_id = first.json()["task_id"]
    assert started.wait(timeout=10.0)
    second = _assistant(
        blocking, "How is it going?",
        session_id=first.json()["session_id"],
    )
    assert second.status_code == 200
    assert second.json()["task_id"] == task_id
    assert "Still working" in second.json()["reply"]
    assert second.json()["progress"]["state"] in (
        "planning", "validating", "executing", "awaiting_tool",
        "evaluating",
    )
    # No second task was created for the status check.
    assert len(blocking.store.list_tasks(limit=100)) == 1
    release.set()
    _wait_task(
        blocking.store, task_id, ("completed", "partial", "failed")
    )


def test_assistant_ambiguous_symbol_parks_as_needs_input(client):
    resp = _assistant(client, "Investigate BONK")
    assert resp.status_code == 200
    data = resp.json()
    assert data["task_id"]
    assert "mint" in data["reply"].lower()
    parked = _wait_task(
        client.store, data["task_id"], ("needs_user_input",)
    )
    assert "mint" in (
        parked["result"]["termination_reason"] or ""
    ).lower()
    # Supplying the mint starts a fresh task for the new token.
    followup = _assistant(
        client, f"Investigate {JOB_MINT}",
        session_id=data["session_id"],
    )
    assert followup.json()["task_id"] != data["task_id"]


def test_assistant_mint_field_creates_task_with_subject(client):
    """D-A1: the web UI submits the mint as a separate field, not
    in the message text. The task's subject must carry it, so the
    runtime resolves the subject and the task runs instead of
    parking at needs_user_input asking for the mint the user
    already supplied. (A–M acceptance run, 6 Dec 2026.)"""
    resp = _assistant(
        client,
        "Investigate this token fresh. I want to understand its "
        "market position, liquidity, on-chain activity and whether "
        "there are any meaningful concerns or developments I should "
        "know about.",
        mint=JOB_MINT,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["task_id"]
    task = client.store.get_task(data["task_id"])
    assert (task.get("subject") or {}).get("mint") == JOB_MINT
    done = _wait_task(
        client.store, data["task_id"],
        ("completed", "partial", "failed"),
    )
    # P0 evaluator fix (8 Dec 2026): the message asks about
    # market position AND liquidity, so the objective carries
    # a volume_liquidity_relationship criterion — and the
    # relationship is never assessed in this build, so the run
    # ends partial, not completed. What this test proves (D-A1)
    # is unchanged: the task ran with the supplied mint as its
    # subject instead of parking at needs_user_input.
    assert done["state"] == "partial"
    rel = (done.get("result") or {}).get("criteria", {}).get(
        "volume_liquidity_relationship", {})
    assert rel.get("status") == "open"


def test_assistant_supplying_mint_resumes_parked_task(client):
    """D-A1 recovery: a task parked at needs_user_input for a
    missing mint resumes when the mint is supplied in a
    follow-up. The ORIGINAL task runs — with the mint attached
    to its subject — instead of the turn falling through to the
    legacy path and starting a separate investigation while the
    original stays parked. (A–M acceptance run, 6 Dec 2026.)"""
    first = _assistant(client, "Investigate BONK")
    assert first.status_code == 200
    task_id = first.json()["task_id"]
    parked = _wait_task(client.store, task_id, ("needs_user_input",))
    assert (parked.get("subject") or {}).get("mint") is None
    followup = _assistant(
        client, f"The mint is {JOB_MINT}",
        session_id=first.json()["session_id"],
    )
    assert followup.status_code == 200
    data = followup.json()
    assert data["task_id"] == task_id
    assert "resumed" in data["reply"].lower()
    task = client.store.get_task(task_id)
    assert (task.get("subject") or {}).get("mint") == JOB_MINT
    done = _wait_task(
        client.store, task_id, ("completed", "partial", "failed"),
    )
    assert done["state"] == "completed"
    # No second task: the follow-up resumed the original.
    assert len(client.store.list_tasks(limit=100)) == 1


def test_assistant_general_question_keeps_legacy_path(client):
    resp = _assistant(client, "What is Tailproof?")
    assert resp.status_code == 200
    data = resp.json()
    assert data["task_id"] is None
    assert data["provider"] == "deterministic-fallback"
    assert data["fallback"] is True


def test_assistant_followup_uses_completed_task_report(client):
    first = _assistant(client, f"Investigate {JOB_MINT}")
    task_id = first.json()["task_id"]
    _wait_task(
        client.store, task_id, ("completed", "partial", "failed")
    )
    followup = _assistant(
        client, "What pools did it find?",
        session_id=first.json()["session_id"],
    )
    assert followup.status_code == 200
    data = followup.json()
    assert data["task_id"] == task_id
    assert "pool" in data["reply"].lower()
    # No new task: the follow-up answered from the stored report.
    assert len(client.store.list_tasks(limit=100)) == 1


def test_assistant_sessions_are_isolated(client):
    first = _assistant(client, f"Investigate {JOB_MINT}")
    task_id = first.json()["task_id"]
    other = _assistant(client, "How is it going?")
    assert other.json()["task_id"] != task_id
    assert task_id not in other.json()["reply"]


def test_assistant_failed_task_reports_its_failure(tmp_path, monkeypatch):
    def _failing_runner(mint, pool):
        raise RuntimeError("engine exploded")

    failing = _make_client(
        tmp_path, monkeypatch, engine_runner=_failing_runner
    )
    first = _assistant(failing, f"Investigate {JOB_MINT}")
    task_id = first.json()["task_id"]
    done = _wait_task(
        failing.store, task_id, ("failed", "partial", "completed"),
        timeout_s=20.0,
    )
    assert done["state"] == "failed"
    followup = _assistant(
        failing, "What did you find?",
        session_id=first.json()["session_id"],
    )
    assert followup.status_code == 200
    assert "failed" in followup.json()["reply"].lower()
    assert followup.json()["task_id"] == task_id


# -- MCP over stdio (subprocess smoke test) -----------------------------------

def test_mcp_stdio_end_to_end(tmp_path, monkeypatch):
    repo_root = str(__import__("pathlib").Path(
        __file__).resolve().parents[2])
    env = dict(os.environ)
    env["TAILPROOF_API_KEYS"] = "tenant-a:secret-a"
    env["TAILPROOF_PUBLIC_API_ENABLED"] = "1"
    env["TAILPROOF_MCP_API_KEY"] = "secret-a"
    env["TAILPROOF_ENV"] = "development"
    env.pop("DATABASE_URL", None)
    env["PYTHONPATH"] = ":".join(
        [
            repo_root,
            os.path.expanduser(
                "~/.local/lib/python3.12/site-packages"
            ),
            os.environ.get("PYTHONPATH", ""),
        ]
    )
    requests = "\n".join([
        json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {}}
        ),
        json.dumps(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
        ),
        json.dumps({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {
                "name": "create_task",
                "arguments": {"objective": f"Investigate {JOB_MINT}"},
            },
        }),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/exit"}),
    ]) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "backend.mcp_server"],
        input=requests,
        capture_output=True,
        text=True,
        timeout=30,
        cwd=str(__import__("pathlib").Path(
            __file__).resolve().parents[2]),
        env={
            **env,
            "PYTHONPATH": (
                os.environ.get("PYTHONPATH", "")
                + ":" + str(__import__("pathlib").Path(
                    __file__).resolve().parents[2])
                + ":" + os.path.expanduser(
                    "~/.local/lib/python3.12/site-packages"
                )
            ),
        },
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = [
        json.loads(line) for line in proc.stdout.splitlines()
        if line.strip()
    ]
    assert len(lines) == 3
    assert lines[0]["result"]["serverInfo"]["name"] == "tailproof"
    assert len(lines[1]["result"]["tools"]) == 10
    created = lines[2]["result"]["structuredContent"]
    assert created["owner"] == "tenant-a"
    assert created["state"] == "queued"
