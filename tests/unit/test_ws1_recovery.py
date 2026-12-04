"""WS1 — startup recovery wiring and /health queue observability.

Covers: create_app runs task recovery at startup (orphaned
in-flight tasks return to queued with checkpoints intact);
recovery failure never fails startup; /health reports the queue
(additive key, D62 partial) and degrades gracefully when the
store has no queue support.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import _queue_status, create_app
from backend.store import MemoryStore
from backend.task_service import TaskService

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


def _test_config(tmp_path) -> BackendConfig:
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
    )


def _seed_orphaned_task(store):
    """A task mid-flight when the process died: claimed,
    executing, checkpointed, lease long expired in real time."""
    service = TaskService(store, lease_seconds=60)
    task = service.create_task(
        f"Investigate mint {MINT}",
        "telegram:12345",
        {"kind": "token", "mint": MINT},
    )
    service.claim_next("worker-a")
    service.transition(task["task_id"], "validating")
    service.transition(task["task_id"], "executing")
    service.checkpoint(task["task_id"], "worker-a", "cp-1", 1, {"pools": 3})
    # The lease expired long before this test runs (real time).
    delivery = store.get_delivery(task["task_id"])
    delivery["lease_expires_at"] = "2026-01-01T00:00:00Z"
    store._queue[task["task_id"]] = delivery
    return task


def test_create_app_recovers_orphaned_task_at_startup(tmp_path):
    store = MemoryStore()
    task = _seed_orphaned_task(store)
    assert store.get_task(task["task_id"])["state"] == "executing"
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=lambda m, p: {},
    )
    assert app is not None
    recovered = store.get_task(task["task_id"])
    assert recovered["state"] == "queued"
    assert recovered["checkpoint"]["step"] == 1
    assert recovered["checkpoint"]["data"] == {"pools": 3}
    assert store.get_delivery(task["task_id"])["status"] == "pending"
    # And it is claimable again by a fresh worker.
    service = TaskService(store)
    claimed = service.claim_next("worker-b")
    assert claimed[0]["task_id"] == task["task_id"]


def test_create_app_startup_survives_recovery_failure(tmp_path):
    class _BrokenStore(MemoryStore):
        def list_tasks(self, limit=20, state=None):
            raise RuntimeError("db down")

    app = create_app(
        config=_test_config(tmp_path),
        store=_BrokenStore(),
        engine_runner=lambda m, p: {},
    )
    assert app is not None


def test_health_reports_queue_and_degrades_gracefully(tmp_path):
    store = MemoryStore()
    service = TaskService(store)
    task = service.create_task(
        f"Investigate mint {MINT}",
        "telegram:12345",
        {"kind": "token", "mint": MINT},
    )
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=lambda m, p: {},
    )
    client = TestClient(app)
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["queue"]["pending"] == 1
    assert body["queue"]["claimed"] == 0
    assert body["queue"]["oldest_pending_at"] == task["created_at"]
    service.claim_next("worker-a")
    body = client.get("/health").json()
    assert body["queue"]["pending"] == 0
    assert body["queue"]["claimed"] == 1
    # A store without queue support reports unavailable, and
    # /health still returns 200.
    assert _queue_status(object()) == {"status": "unavailable"}

    class _FailingQueueStore(MemoryStore):
        def queue_stats(self, *, now=None):
            raise RuntimeError("db down")

    assert _queue_status(_FailingQueueStore()) == {"status": "unavailable"}
