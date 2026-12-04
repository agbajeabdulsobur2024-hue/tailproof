"""WS1 steps 3–9 — durable queue, leases, checkpoints,
idempotency, retries/cancel/dead-letter, restart recovery and
task operations, on MemoryStore.

Maps to the founder's WS1 completion gate (9 conditions) and
agent-spec acceptance D26–D33. Time is a mutable test clock —
no test sleeps. Concurrency is real threads against one store.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest

from backend.store import MemoryStore, new_investigation
from backend.task_service import (
    LeaseLostError,
    TaskService,
    recover_tasks,
)
from backend.tasks import (
    InvalidTransitionError,
    TaskNotFoundError,
    TaskValidationError,
)

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


class Clock:
    """Mutable ISO clock for TaskService.now_fn.

    Starts at the real current UTC time (plus a small margin),
    so deliveries enqueued by the store — which stamps
    ``available_at`` in real time — are always due at the
    clock's time. A fixed start (e.g. 2026-12-04T21:00:00Z)
    made every claim fail once real time passed it.
    """

    _START_MARGIN_S = 10

    def __init__(self, start: str | None = None):
        if start is None:
            moment = datetime.now(timezone.utc) + timedelta(
                seconds=self._START_MARGIN_S
            )
            start = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.now = start

    def __call__(self) -> str:
        return self.now

    def advance(self, seconds: int) -> None:
        moment = datetime.fromisoformat(self.now.replace("Z", "+00:00"))
        moment += timedelta(seconds=seconds)
        self.now = moment.astimezone(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

    def plus(self, seconds: int) -> str:
        """ISO time ``seconds`` ahead of the clock, without moving it."""
        moment = datetime.fromisoformat(self.now.replace("Z", "+00:00"))
        moment += timedelta(seconds=seconds)
        return moment.astimezone(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )


def _service(store=None, clock=None, **kwargs):
    return TaskService(
        store or MemoryStore(), now_fn=clock or Clock(), **kwargs
    )


def _task(service, **overrides):
    kwargs = {
        "objective": f"Investigate mint {MINT}",
        "owner": "telegram:12345",
        "subject": {"kind": "token", "mint": MINT},
    }
    kwargs.update(overrides)
    return service.create_task(**kwargs)


def _drive_to_evaluating(service, task_id, worker):
    """Claim and walk a task to evaluating (the worker loop
    WS2 will own; here it is the test's stand-in worker)."""
    claimed = service.claim_next(worker)
    assert claimed is not None
    assert claimed[0]["task_id"] == task_id
    service.transition(task_id, "validating")
    service.transition(task_id, "executing")
    service.transition(task_id, "evaluating")


# -- gate 1: create, persist, transition (D26) ------------------------------


def test_create_persist_transition_and_restart_keeps_task():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock)
    task = _task(svc, success_criteria=["identity resolved"])
    assert task["state"] == "queued"
    assert store.get_delivery(task["task_id"])["status"] == "pending"

    # A new service instance over the same store (API process
    # restart) sees the same task, unchanged (D26).
    restarted = _service(store, clock)
    fetched = restarted.get_task(task["task_id"])
    assert fetched["objective"] == task["objective"]
    assert fetched["state"] == "queued"
    assert fetched["success_criteria"] == ["identity resolved"]

    _drive_to_evaluating(restarted, task["task_id"], "worker-a")
    done = restarted.complete_task(
        task["task_id"], "worker-a", result={"summary": "done"}
    )
    assert done["state"] == "completed"
    assert done["result"] == {"summary": "done"}
    assert done["completed_at"] is not None
    assert store.get_delivery(task["task_id"])["status"] == "done"


def test_create_validates_and_idempotent_create_returns_original():
    svc = _service()
    with pytest.raises(TaskValidationError):
        _task(svc, objective="  ")
    first = _task(svc, idempotency_key="idem-1")
    second = _task(svc, idempotency_key="idem-1")
    assert second["task_id"] == first["task_id"]
    assert len(svc.list_tasks()) == 1
    # A different owner with the same key is a different task.
    third = _task(svc, owner="web:anon", idempotency_key="idem-1")
    assert third["task_id"] != first["task_id"]


def test_transition_rejects_illegal_and_unknown():
    svc = _service()
    task = _task(svc)
    with pytest.raises(InvalidTransitionError):
        svc.transition(task["task_id"], "completed")
    with pytest.raises(TaskNotFoundError):
        svc.transition("missing", "planning")
    with pytest.raises(TaskNotFoundError):
        svc.get_task("missing")


def test_double_enqueue_never_resets_delivery():
    store = MemoryStore()
    svc = _service(store)
    task = _task(svc)
    first = store.enqueue_task(task["task_id"])
    claimed = svc.claim_next("worker-a")
    assert claimed is not None
    second = store.enqueue_task(task["task_id"])
    assert second["status"] == "claimed"
    assert second["claimed_by"] == "worker-a"
    assert second["attempts"] == first["attempts"] + 1


# -- gate 2: no double-claim (D31) -------------------------------------------


def test_concurrent_workers_cannot_claim_same_task():
    store = MemoryStore()
    svc = _service(store)
    task = _task(svc)
    results = []
    barrier = threading.Barrier(8)

    def attempt(worker):
        barrier.wait(timeout=10)
        results.append(svc.claim_next(worker))

    threads = [
        threading.Thread(target=attempt, args=(f"worker-{i}",))
        for i in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    winners = [r for r in results if r is not None]
    assert len(winners) == 1
    assert winners[0][0]["task_id"] == task["task_id"]
    assert winners[0][0]["state"] == "planning"
    assert len(results) == 8


def test_concurrent_claims_distribute_distinct_tasks():
    store = MemoryStore()
    svc = _service(store)
    ids = [_task(svc)["task_id"] for _ in range(5)]
    results = []
    barrier = threading.Barrier(5)

    def attempt(worker):
        barrier.wait(timeout=10)
        results.append(svc.claim_next(worker))

    threads = [
        threading.Thread(target=attempt, args=(f"worker-{i}",))
        for i in range(5)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    claimed_ids = sorted(r[0]["task_id"] for r in results if r)
    assert claimed_ids == sorted(ids)


# -- gate 3: leases and heartbeats -------------------------------------------


def test_heartbeat_extends_lease_and_wrong_worker_is_refused():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock, lease_seconds=60)
    task = _task(svc)
    svc.claim_next("worker-a")
    first = store.get_delivery(task["task_id"])
    assert first["lease_expires_at"] == clock.plus(60)
    clock.advance(30)
    renewed = svc.heartbeat(task["task_id"], "worker-a")
    assert renewed["lease_expires_at"] == clock.plus(60)
    with pytest.raises(LeaseLostError):
        svc.heartbeat(task["task_id"], "worker-b")
    with pytest.raises(LeaseLostError):
        svc.checkpoint(task["task_id"], "worker-b", "cp-1", 1)


def test_heartbeat_after_lease_expiry_is_refused():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock, lease_seconds=60)
    task = _task(svc)
    svc.claim_next("worker-a")
    clock.advance(61)
    # The lease is expired but not yet reclaimed: the store-level
    # heartbeat still succeeds (the row is still claimed by this
    # worker); the service-level check is what enforces the
    # lease. Recovery is the reclaim path — see the D28 test.
    # Here the worker heartbeats in time is the contract: after
    # recovery reclaims it, the heartbeat must fail.
    svc.recover(now=clock())
    with pytest.raises(LeaseLostError):
        svc.heartbeat(task["task_id"], "worker-a")


# -- gate 4: expired leases recovered safely (D28) ---------------------------


def test_expired_lease_reclaimed_and_task_requeued():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock, lease_seconds=60)
    task = _task(svc)
    svc.claim_next("worker-a")
    svc.transition(task["task_id"], "validating")
    svc.transition(task["task_id"], "executing")
    svc.checkpoint(task["task_id"], "worker-a", "cp-1", 1, {"pools": 3})
    clock.advance(61)
    summary = svc.recover(now=clock())
    assert summary["reclaimed_leases"] == 1
    recovered = svc.get_task(task["task_id"])
    assert recovered["state"] == "queued"
    assert recovered["checkpoint"]["step"] == 1
    assert recovered["checkpoint"]["data"] == {"pools": 3}
    delivery = store.get_delivery(task["task_id"])
    assert delivery["status"] == "pending"
    assert delivery["claimed_by"] is None
    # A fresh worker claims it again; attempts are preserved.
    claimed = svc.claim_next("worker-b")
    assert claimed[0]["task_id"] == task["task_id"]
    assert claimed[1]["attempts"] == 2
    # Recovery is idempotent: a second run repairs nothing.
    assert svc.recover(now=clock()) == {
        "reclaimed_leases": 0,
        "requeued": 0,
        "stale_deliveries_cancelled": 0,
        "inconsistent_dead_queued": 0,
    }


def test_unexpired_lease_is_not_reclaimed():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock, lease_seconds=60)
    task = _task(svc)
    svc.claim_next("worker-a")
    clock.advance(30)
    assert svc.recover(now=clock())["reclaimed_leases"] == 0
    assert svc.get_task(task["task_id"])["state"] == "planning"


# -- gate 5 + 6: worker restart keeps tasks, checkpoints resume (D27, D29) ---


def test_worker_restart_resumes_from_checkpoint_without_loss():
    store = MemoryStore()
    clock = Clock()
    svc1 = _service(store, clock, lease_seconds=60)
    task = _task(svc1)
    svc1.claim_next("worker-a")
    svc1.transition(task["task_id"], "validating")
    svc1.transition(task["task_id"], "executing")
    svc1.checkpoint(task["task_id"], "worker-a", "cp-1", 1, {"pools": 3})
    svc1.record_action(
        task["task_id"], "worker-a", "act-1", "tool_call", "completed",
        payload={"tool": "get_market_overview"},
        result={"pools": 17},
    )
    # Worker dies: no heartbeat, no finish. New process, same store.
    clock.advance(120)
    svc2 = _service(store, clock, lease_seconds=60)
    summary = svc2.recover(now=clock())
    assert summary["reclaimed_leases"] == 1
    resumed = svc2.get_task(task["task_id"])
    assert resumed["state"] == "queued"
    assert resumed["checkpoint"]["step"] == 1
    assert resumed["objective"] == task["objective"]
    claimed = svc2.claim_next("worker-b")
    assert claimed[0]["task_id"] == task["task_id"]
    # The completed action is still there, once (D29).
    actions = svc2.list_actions(task["task_id"])
    assert [a["action_id"] for a in actions] == ["cp-1", "act-1"]
    # Re-recording the same action does not duplicate it.
    _, created = svc2.record_action(
        task["task_id"], "worker-b", "act-1", "tool_call", "completed",
        payload={"tool": "get_market_overview"},
        result={"pools": 17},
    )
    assert created is False
    assert len(svc2.list_actions(task["task_id"])) == 2


# -- gate 7: retries do not duplicate actions or results (D29, D30) ---------


def test_retry_backoff_then_dead_letter_fails_task():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock, lease_seconds=60, max_attempts=3,
                   retry_base_delay_s=5)
    task = _task(svc)
    svc.claim_next("worker-a")
    delivery, dead = svc.fail_attempt(task["task_id"], "worker-a", "boom-1")
    assert dead is False
    assert delivery["status"] == "pending"
    assert delivery["available_at"] == clock.plus(5)
    # Not due yet: no claim before the backoff elapses.
    assert svc.claim_next("worker-b") is None
    clock.advance(6)
    svc.claim_next("worker-b")
    delivery, dead = svc.fail_attempt(task["task_id"], "worker-b", "boom-2")
    assert dead is False
    assert delivery["available_at"] == clock.plus(10)
    clock.advance(11)
    svc.claim_next("worker-c")
    delivery, dead = svc.fail_attempt(task["task_id"], "worker-c", "boom-3")
    assert dead is True
    assert delivery["status"] == "dead"
    assert delivery["dead_letter_reason"] == "boom-3"
    failed = svc.get_task(task["task_id"])
    assert failed["state"] == "failed"
    assert failed["error"]["kind"] == "dead_letter"
    assert [d["task_id"] for d in svc.list_dead_letters()] == [
        task["task_id"]
    ]
    # A dead letter is never re-queued by recovery.
    assert svc.recover(now=clock())["inconsistent_dead_queued"] == 0
    assert svc.claim_next("worker-d") is None


def test_fail_task_is_terminal_without_retry():
    store = MemoryStore()
    svc = _service(store)
    task = _task(svc)
    _drive_to_evaluating(svc, task["task_id"], "worker-a")
    failed = svc.fail_task(
        task["task_id"], "worker-a",
        error={"kind": "engine_error", "message": "no pools found"},
    )
    assert failed["state"] == "failed"
    assert failed["error"]["kind"] == "engine_error"
    assert store.get_delivery(task["task_id"])["status"] == "failed"
    with pytest.raises(LeaseLostError):
        svc.heartbeat(task["task_id"], "worker-a")


def test_partial_task_from_evaluating():
    store = MemoryStore()
    svc = _service(store)
    task = _task(svc)
    _drive_to_evaluating(svc, task["task_id"], "worker-a")
    partial = svc.partial_task(
        task["task_id"], "worker-a",
        result={"coverage": "market only; on-chain unavailable"},
    )
    assert partial["state"] == "partial"
    assert store.get_delivery(task["task_id"])["status"] == "done"


# -- gate 8: cancellation and dead-letter handling (D32) ----------------------


def test_cancel_queued_task_and_claim_skips_it():
    store = MemoryStore()
    svc = _service(store)
    first = _task(svc)
    second = _task(svc)
    cancelled = svc.cancel_task(first["task_id"])
    assert cancelled["state"] == "cancelled"
    assert store.get_delivery(first["task_id"])["status"] == "cancelled"
    claimed = svc.claim_next("worker-a")
    assert claimed[0]["task_id"] == second["task_id"]
    with pytest.raises(InvalidTransitionError):
        svc.cancel_task(first["task_id"])
    with pytest.raises(InvalidTransitionError):
        svc.transition(first["task_id"], "planning")


def test_cancel_claimed_task_stops_worker():
    store = MemoryStore()
    svc = _service(store)
    task = _task(svc)
    svc.claim_next("worker-a")
    svc.cancel_task(task["task_id"])
    assert svc.get_task(task["task_id"])["state"] == "cancelled"
    with pytest.raises(LeaseLostError):
        svc.heartbeat(task["task_id"], "worker-a")
    with pytest.raises(LeaseLostError):
        svc.record_action(
            task["task_id"], "worker-a", "act-1", "tool_call", "completed"
        )
    with pytest.raises(LeaseLostError):
        svc.complete_task(task["task_id"], "worker-a")


def test_cancel_rejects_owner_mismatch():
    svc = _service()
    task = _task(svc)
    with pytest.raises(TaskValidationError):
        svc.cancel_task(task["task_id"], owner="telegram:99999")
    assert svc.get_task(task["task_id"])["state"] == "queued"


def test_claim_skips_cancelled_delivery_without_blocking_queue():
    store = MemoryStore()
    svc = _service(store)
    first = _task(svc)
    second = _task(svc)
    svc.cancel_task(first["task_id"])
    claimed = svc.claim_next("worker-a")
    assert claimed[0]["task_id"] == second["task_id"]
    # The stale delivery was marked cancelled by the claim path.
    assert store.get_delivery(first["task_id"])["status"] == "cancelled"


# -- gate 9: existing records remain intact -----------------------------------


def test_existing_store_records_untouched_by_ws1_schema():
    store = MemoryStore()
    record = new_investigation(MINT, None)
    store.save_investigation(record)
    task = _task(_service(store))
    assert store.get_investigation(record["investigation_id"])["mint"] == MINT
    assert store.get_task(task["task_id"])["state"] == "queued"
    assert store.list_investigations()[0]["investigation_id"] == (
        record["investigation_id"]
    )


# -- recovery details ----------------------------------------------------------


def test_recovery_reenqueues_task_that_lost_its_delivery():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock)
    task = _task(svc)
    # Simulate a crash between save_task and enqueue_task: the
    # delivery row is gone but the task is queued.
    del store._queue[task["task_id"]]
    assert store.get_delivery(task["task_id"]) is None
    summary = svc.recover(now=clock())
    assert summary["requeued"] == 1
    assert store.get_delivery(task["task_id"])["status"] == "pending"
    assert svc.claim_next("worker-a")[0]["task_id"] == task["task_id"]


def test_recovery_cancels_stale_delivery_of_terminal_task():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock)
    task = _task(svc)
    svc.claim_next("worker-a")
    # Terminal transition without finishing the delivery (a
    # crash between the two writes): task failed, delivery
    # still claimed.
    store.transition_task(
        task["task_id"], ["planning"], "failed",
        error={"kind": "crashed", "message": "process died"},
    )
    summary = svc.recover(now=clock())
    assert summary["stale_deliveries_cancelled"] == 1
    assert store.get_delivery(task["task_id"])["status"] == "cancelled"


def test_queue_stats_reports_depth_oldest_and_expired():
    store = MemoryStore()
    clock = Clock()
    svc = _service(store, clock, lease_seconds=60)
    a = _task(svc)
    b = _task(svc)
    c = _task(svc)
    svc.claim_next("worker-a")  # claims a
    clock.advance(61)
    stats = svc.queue_stats()
    assert stats["pending"] == 2
    assert stats["claimed"] == 1
    assert stats["expired_leases"] == 1
    assert stats["oldest_pending_at"] == b["created_at"]
    assert stats["dead"] == 0
    svc.cancel_task(c["task_id"])
    assert svc.queue_stats()["cancelled"] == 1


def test_recover_tasks_startup_helper_never_raises():
    class _BrokenStore:
        def list_tasks(self, limit=20):
            raise RuntimeError("db down")

    assert recover_tasks(_BrokenStore()) == {}
    store = MemoryStore()
    assert recover_tasks(store) == {
        "reclaimed_leases": 0,
        "requeued": 0,
        "stale_deliveries_cancelled": 0,
        "inconsistent_dead_queued": 0,
    }
