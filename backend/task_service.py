"""WS1 — durable task foundation: task operations service.

The shared task operations for later integration by WS2 (the
autonomous runtime) and the interfaces (WS6): create, retrieve,
status, claim, heartbeat, checkpoint, record actions, complete /
partial / fail, cancel, retry/dead-letter, restart recovery and
queue observability (governing spec §12 WS1 steps 3–9; agent
spec §16 WS1).

The service orchestrates :mod:`backend.store` primitives; it
holds no task state itself, so a new ``TaskService`` instance
over the same store (a worker restart) sees exactly the same
tasks, leases and checkpoints — that is the restart-recovery
property the acceptance tests prove (D26/D27).

Rules enforced here, not in callers:
- A worker may act on a task only while it holds that task's
  lease (claim -> heartbeat -> finish). Anything else raises
  :class:`LeaseLostError` and the worker must stop.
- A cancelled task never executes new actions (D32): every
  worker-facing method re-reads the task and refuses when the
  task is cancelled or otherwise terminal.
- Retries are bounded (``max_attempts`` per delivery, default
  3) with deterministic backoff; an exhausted delivery is a
  dead letter and its task fails terminally — never retried
  silently, never dropped silently.
- Recovery is idempotent and safe to run at every startup: it
  reclaims expired leases, re-queues unfinished tasks from
  their checkpoints, re-enqueues queued tasks that lost their
  delivery, and cancels stale deliveries of terminal tasks.

No live CoinGecko calls, no provider access, no LLM: this is
pure task plumbing. The agent loop that USES these operations
is WS2 — this module must not grow a planner or evaluator.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from backend.tasks import (
    NON_TERMINAL_STATES,
    InvalidTransitionError,
    TaskNotFoundError,
    TaskValidationError,
    is_terminal,
    new_task,
    validate_transition,
)

logger = logging.getLogger("tailproof.tasks")

# Bounded retry backoff: base * 2**(attempt-1), capped. Deterministic
# (no jitter, no randomness) so tests and recovery are reproducible.
DEFAULT_LEASE_SECONDS = 60
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_RETRY_BASE_DELAY_S = 5
MAX_RETRY_DELAY_S = 300


class LeaseLostError(RuntimeError):
    """The worker does not hold this task's lease (expired,
    reclaimed, cancelled, or never claimed). The worker must
    stop acting on the task immediately."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _retry_delay_s(attempts: int, base_s: int) -> int:
    """Bounded exponential backoff for the next retry."""
    delay = base_s * (2 ** max(0, attempts - 1))
    return min(delay, MAX_RETRY_DELAY_S)


class TaskService:
    """Shared task operations over a :class:`backend.store.Store`.

    ``now_fn`` injects the clock (tests move time without
    sleeping); it must return an ISO-8601 UTC string in the
    store's ``_now_iso`` format.
    """

    def __init__(
        self,
        store,
        *,
        lease_seconds: int = DEFAULT_LEASE_SECONDS,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        retry_base_delay_s: int = DEFAULT_RETRY_BASE_DELAY_S,
        now_fn=None,
    ) -> None:
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if retry_base_delay_s < 0:
            raise ValueError("retry_base_delay_s must be >= 0")
        self.store = store
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.retry_base_delay_s = retry_base_delay_s
        self._now_fn = now_fn or _now_iso

    def _now(self) -> str:
        return self._now_fn()

    # -- create / retrieve / status (step 9) --------------------------------

    def create_task(
        self,
        objective: str,
        owner: str,
        subject: dict,
        *,
        success_criteria: list[str] | None = None,
        constraints: dict | None = None,
        budgets: dict | None = None,
        requested_output: str | None = None,
        source: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        """Create a task and enqueue it, in ``queued`` state.

        With an ``idempotency_key`` the create is idempotent
        (owner-scoped): a second create with the same owner and
        key returns the original task instead of a duplicate
        (D30). Raises TaskValidationError on a malformed field.
        """
        if idempotency_key:
            existing = self.store.get_task_by_idempotency_key(
                owner, idempotency_key
            )
            if existing is not None:
                return existing
        task = new_task(
            objective,
            owner,
            subject,
            success_criteria=success_criteria,
            constraints=constraints,
            budgets=budgets,
            requested_output=requested_output,
            source=source,
            idempotency_key=idempotency_key,
        )
        self.store.save_task(task)
        try:
            # available_at is the service clock's now: the store
            # would otherwise stamp real wall-clock time, which
            # disagrees with an injected clock (WS5: the monitor
            # tick moves time without sleeping, and its enqueued
            # observation tasks must be due under that same clock).
            self.store.enqueue_task(
                task["task_id"], max_attempts=self.max_attempts,
                available_at=self._now(),
            )
        except Exception:
            # The task exists; only its delivery is missing.
            # Restart recovery re-enqueues it (recover() step 2).
            # Surface the task id so the caller can reconcile.
            logger.warning(json.dumps({
                "event": "task_enqueue_failed",
                "task_id": task["task_id"],
            }))
            raise
        return task

    def get_task(self, task_id: str) -> dict:
        task = self.store.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(task_id)
        return task

    def list_tasks(
        self, limit: int = 20, state: str | None = None,
        owner: str | None = None,
    ) -> list[dict]:
        return self.store.list_tasks(
            limit=limit, state=state, owner=owner,
        )

    def resume_task(self, task_id: str, worker_id: str, *,
                    subject: dict | None = None) -> dict:
        """Resume a needs-input task from its checkpoint (WS6
        §13.1 continue/resume).

        A task parked in ``needs_user_input`` moves back to
        ``planning`` (the one resume transition the WS1 machine
        allows) and is re-enqueued, so the next worker run
        resumes it from the WS1 checkpoint instead of starting
        over. Only ``needs_user_input`` resumes this way:
        ``waiting_for_schedule`` / ``waiting_for_event`` resume
        when their schedule/event fires (WS1/WS5 semantics), and
        queued tasks are already due. The caller still has to
        claim and run it — this only re-queues.

        ``subject`` (D-A1): the missing input, supplied with
        the resume — e.g. the mint the task parked for. It is
        applied to the task's stored subject in the same
        transition, so the runtime's next run re-interprets the
        objective from it and the missing mint resolves instead
        of parking again. A needs-input task that resumes
        without new information parks again with the same
        reason, and the caller is told so by the task's result.
        """
        task = self.get_task(task_id)
        if task["state"] != "needs_user_input":
            raise TaskValidationError(
                f"cannot resume a {task['state']} task; only "
                "needs_user_input tasks resume via continue"
            )
        if subject is not None:
            moved = self.transition(
                task_id, "planning", subject=dict(subject),
            )
        else:
            moved = self.transition(task_id, "planning")
        # The parked run finished its delivery ("done"), and
        # enqueue_task is idempotent — it never touches an
        # existing row — so a plain re-enqueue would leave the
        # delivery finished and every claim returning None, with
        # the task stuck in "planning" forever. Requeue resets
        # the finished delivery to pending so the task can
        # actually be claimed and run again.
        self.store.requeue_task(task_id, available_at=self._now())
        return moved

    def transition(
        self, task_id: str, new_state: str, **updates,
    ) -> dict:
        """A validated state transition (step 2). Raises
        TaskNotFoundError when unknown, InvalidTransitionError
        when illegal from the current state or when the task
        moved under us (compare-and-swap lost)."""
        task = self.get_task(task_id)
        validate_transition(task["state"], new_state)
        moved = self.store.transition_task(
            task_id, [task["state"]], new_state, **updates
        )
        if moved is None:
            raise InvalidTransitionError(
                f"task {task_id} moved concurrently; "
                f"transition to {new_state!r} refused"
            )
        return moved

    # -- claiming, leases, heartbeats (steps 3–4) ---------------------------

    def claim_next(self, worker_id: str) -> tuple[dict, dict] | None:
        """Atomically claim the oldest due task (step 3). The
        claimed task moves queued -> planning and the worker
        owns its lease for ``lease_seconds``. Returns None when
        nothing is due. Two workers can never claim the same
        task (D31)."""
        if not worker_id:
            raise ValueError("worker_id must be non-empty")
        return self.store.claim_next_task(
            worker_id, self.lease_seconds, now=self._now()
        )

    def claim_task(self, task_id: str, worker_id: str) -> tuple[dict, dict] | None:
        """Claim ONE task by id (WS5 kind-filtered worker claim).

        The monitor worker claims a specific observation or
        follow-up task it selected, instead of the oldest due
        task of any kind — agent tasks are never stolen. Returns
        None when the task is missing, terminal, not due, or
        already claimed. The claimed task moves queued ->
        planning and the worker owns its lease for
        ``lease_seconds``.
        """
        if not worker_id:
            raise ValueError("worker_id must be non-empty")
        if not task_id:
            raise ValueError("task_id must be non-empty")
        return self.store.claim_task(
            task_id, worker_id, self.lease_seconds, now=self._now()
        )

    def _require_lease(self, task_id: str, worker_id: str) -> dict:
        """The lease check every worker-facing mutation runs
        through: the delivery must be claimed by this worker AND
        the task must be non-terminal. Raises LeaseLostError or
        TaskNotFoundError."""
        task = self.get_task(task_id)
        if is_terminal(task["state"]):
            raise LeaseLostError(
                f"task {task_id} is {task['state']}; no further actions"
            )
        delivery = self.store.get_delivery(task_id)
        if (
            delivery is None
            or delivery.get("status") != "claimed"
            or delivery.get("claimed_by") != worker_id
        ):
            raise LeaseLostError(
                f"worker {worker_id} does not hold the lease for "
                f"task {task_id}"
            )
        return delivery

    def heartbeat(self, task_id: str, worker_id: str) -> dict:
        """Extend the lease (step 4). Returns the delivery.
        Raises LeaseLostError when the lease is gone — the
        worker must stop."""
        self._require_lease(task_id, worker_id)
        delivery = self.store.heartbeat_delivery(
            task_id, worker_id, self.lease_seconds, now=self._now()
        )
        if delivery is None:
            raise LeaseLostError(
                f"worker {worker_id} lost the lease for task {task_id}"
            )
        return delivery

    # -- checkpoints and actions (step 5) ------------------------------------

    def checkpoint(
        self, task_id: str, worker_id: str, action_id: str, step: int,
        data: dict | None = None,
    ) -> dict:
        """Persist a safe recovery point (step 5): the action is
        recorded idempotently AND the task's ``checkpoint`` field
        is updated, so a restart resumes from here instead of
        from scratch. Requires the lease."""
        self._require_lease(task_id, worker_id)
        task = self.get_task(task_id)
        self.store.record_action(
            task_id,
            action_id,
            kind="checkpoint",
            status="completed",
            payload={"step": step},
            result={"data": data or {}},
            error=None,
            attempt=task["attempts"],
        )
        task["checkpoint"] = {
            "action_id": action_id,
            "step": step,
            "data": data or {},
            "updated_at": self._now(),
        }
        task["updated_at"] = self._now()
        return self.store.save_task(task)

    def record_action(
        self, task_id: str, worker_id: str, action_id: str, kind: str,
        status: str, payload: dict | None = None,
        result: dict | None = None, error: dict | None = None,
    ) -> tuple[dict, bool]:
        """Record one completed action, idempotently (step 6).
        The same (task, action_id) twice returns the original
        record with created=False — retries and restarts never
        duplicate actions (D29/D30). Requires the lease."""
        if status not in ("completed", "failed"):
            raise TaskValidationError(
                f"unknown action status: {status!r}"
            )
        self._require_lease(task_id, worker_id)
        task = self.get_task(task_id)
        return self.store.record_action(
            task_id,
            action_id,
            kind,
            status,
            payload,
            result,
            error,
            task["attempts"],
        )

    def list_actions(self, task_id: str) -> list[dict]:
        self.get_task(task_id)
        return self.store.list_actions(task_id)

    # -- completion / failure / cancellation (steps 7, 9) --------------------

    def _finish(
        self, task_id: str, worker_id: str, new_state: str,
        result: dict | None = None, error: dict | None = None,
    ) -> dict:
        """Shared terminal path for complete/partial/fail: the
        task moves to its terminal state (from ``evaluating``,
        or from any non-terminal state for fail) and its
        delivery is finished with the matching outcome."""
        self._require_lease(task_id, worker_id)
        updates: dict = {}
        if result is not None:
            updates["result"] = result
        if error is not None:
            updates["error"] = error
        task = self.get_task(task_id)
        if new_state in ("completed", "partial"):
            expected = ["evaluating"]
        else:  # failed: any non-terminal state may fail outright
            expected = list(NON_TERMINAL_STATES)
        moved = self.store.transition_task(
            task_id, expected, new_state, **updates
        )
        if moved is None:
            raise InvalidTransitionError(
                f"task {task_id} is {task['state']}; cannot move to "
                f"{new_state!r}"
            )
        outcome = "done" if new_state in ("completed", "partial") else "failed"
        self.store.finish_delivery(task_id, worker_id, outcome, now=self._now())
        return moved

    def complete_task(
        self, task_id: str, worker_id: str, result: dict | None = None,
    ) -> dict:
        """evaluating -> completed. Requires the lease."""
        return self._finish(task_id, worker_id, "completed", result=result)

    def partial_task(
        self, task_id: str, worker_id: str, result: dict | None = None,
    ) -> dict:
        """evaluating -> partial (success criteria met only as
        far as the available sources allow). Requires the lease.
        """
        return self._finish(task_id, worker_id, "partial", result=result)

    def fail_task(
        self, task_id: str, worker_id: str, error: dict | None = None,
    ) -> dict:
        """Any non-terminal state -> failed. Requires the lease.
        The delivery is finished as failed; no retry."""
        return self._finish(
            task_id, worker_id, "failed",
            error=error or {"kind": "failed", "message": "task failed"},
        )

    def fail_attempt(
        self, task_id: str, worker_id: str, error: str,
    ) -> tuple[dict, bool]:
        """One attempt failed (step 7). While attempts remain,
        the delivery goes back to pending with bounded backoff
        and the task stays unfinished for a later claim. When
        attempts are exhausted the delivery is a dead letter and
        the task fails terminally. Returns (delivery, dead)."""
        self._require_lease(task_id, worker_id)
        task = self.get_task(task_id)
        delay = _retry_delay_s(task["attempts"], self.retry_base_delay_s)
        delivery = self.store.fail_delivery(
            task_id, worker_id, error, retry_delay_s=delay, now=self._now()
        )
        if delivery is None:
            raise LeaseLostError(
                f"worker {worker_id} lost the lease for task {task_id}"
            )
        dead = delivery["status"] == "dead"
        if dead:
            moved = self.store.transition_task(
                task_id,
                list(NON_TERMINAL_STATES),
                "failed",
                error={"kind": "dead_letter", "message": error},
            )
            if moved is None:
                # The task went terminal under us (cancelled or
                # failed elsewhere); the dead letter stands.
                logger.warning(json.dumps({
                    "event": "dead_letter_task_already_terminal",
                    "task_id": task_id,
                }))
        return delivery, dead

    def park_task(
        self, task_id: str, worker_id: str, new_state: str,
        result: dict | None = None,
    ) -> dict:
        """WS2 — park a claimed task in a non-terminal waiting
        state (``needs_user_input`` / ``waiting_for_schedule`` /
        ``waiting_for_event``) and finish its delivery, so the
        task waits instead of being re-queued as work. The task
        resumes when a caller transitions it back (e.g.
        ``needs_user_input`` -> ``planning``) and re-enqueues it.
        Requires the lease; the transition must be legal from
        the task's current state."""
        if new_state not in (
            "needs_user_input",
            "waiting_for_schedule",
            "waiting_for_event",
        ):
            raise TaskValidationError(
                f"cannot park a task in {new_state!r}"
            )
        self._require_lease(task_id, worker_id)
        updates: dict = {}
        if result is not None:
            updates["result"] = result
        task = self.get_task(task_id)
        moved = self.store.transition_task(
            task_id, [task["state"]], new_state, **updates
        )
        if moved is None:
            raise InvalidTransitionError(
                f"task {task_id} is {task['state']}; cannot move to "
                f"{new_state!r}"
            )
        self.store.finish_delivery(task_id, worker_id, "done", now=self._now())
        return moved

    def cancel_task(self, task_id: str, owner: str | None = None) -> dict:
        """Cancel a task (step 7, D32). Any non-terminal state
        may be cancelled; terminal tasks cannot be. The delivery
        is cancelled too, so a claimed worker's next heartbeat
        fails and it stops — a cancelled task never executes new
        actions. When ``owner`` is given it must match the
        task's owner (minimal ownership check; full tenant
        isolation is founder decision #6, still pending)."""
        task = self.get_task(task_id)
        if owner is not None and task["owner"] != owner:
            raise TaskValidationError(
                f"owner mismatch for task {task_id}"
            )
        if is_terminal(task["state"]):
            raise InvalidTransitionError(
                f"task {task_id} is already {task['state']}"
            )
        moved = self.store.transition_task(
            task_id, list(NON_TERMINAL_STATES), "cancelled"
        )
        if moved is None:
            raise InvalidTransitionError(
                f"task {task_id} moved concurrently; cancel refused"
            )
        self.store.cancel_delivery(task_id, now=self._now())
        return moved

    # -- restart recovery (step 8) --------------------------------------------

    def recover(self, *, now: str | None = None) -> dict:
        """Restart recovery (step 8, D26/D27/D28/D29). Safe to
        run at every startup and safe to run twice: it only
        repairs, never duplicates.

        1. Reclaim expired leases: a claimed delivery whose
           lease expired returns to pending (available now) and
           its unfinished task returns to queued, checkpoint
           intact, for a fresh claim.
        2. Re-enqueue queued tasks whose delivery is missing or
           was cancelled (e.g. created but never enqueued, or a
           stale delivery skipped at claim time).
        3. Cancel stale deliveries of terminal tasks.
        4. Count (do not silently fix) queued tasks whose
           delivery is dead — a dead letter must stay dead.

        Returns a summary dict; logs every repair.
        """
        now = now or self._now()
        summary = {
            "reclaimed_leases": 0,
            "requeued": 0,
            "stale_deliveries_cancelled": 0,
            "inconsistent_dead_queued": 0,
        }
        tasks = self.store.list_tasks(limit=10000)
        for task in tasks:
            task_id = task["task_id"]
            delivery = self.store.get_delivery(task_id)
            state = task["state"]
            if is_terminal(state):
                if delivery is not None and delivery["status"] == "claimed":
                    self.store.cancel_delivery(task_id, now=now)
                    summary["stale_deliveries_cancelled"] += 1
                    logger.info(json.dumps({
                        "event": "task_recovery_stale_delivery",
                        "task_id": task_id,
                        "state": state,
                    }))
                continue
            # Unfinished task.
            if delivery is not None and delivery["status"] == "claimed":
                lease = delivery.get("lease_expires_at")
                if lease is not None and _parse_iso(lease) <= _parse_iso(now):
                    # Expired lease: reclaim atomically (delivery
                    # back to pending, task back to queued with
                    # its checkpoint intact) for a fresh claim.
                    reclaimed = self.store.reclaim_lease(
                        task_id, now=now
                    )
                    if reclaimed is not None:
                        summary["reclaimed_leases"] += 1
                        logger.info(json.dumps({
                            "event": "task_recovery_lease_reclaimed",
                            "task_id": task_id,
                            "attempts": reclaimed[1]["attempts"],
                        }))
                continue
            if delivery is None or delivery["status"] == "cancelled":
                self.store.enqueue_task(
                    task_id, max_attempts=self.max_attempts,
                    available_at=now,
                )
                summary["requeued"] += 1
                logger.info(json.dumps({
                    "event": "task_recovery_requeued",
                    "task_id": task_id,
                    "state": state,
                }))
                continue
            if delivery is not None and delivery["status"] == "dead":
                summary["inconsistent_dead_queued"] += 1
                logger.warning(json.dumps({
                    "event": "task_recovery_dead_queued",
                    "task_id": task_id,
                    "state": state,
                }))
        return summary

    # -- observability (spec §10/§15, D62 partial) ----------------------------

    def queue_stats(self) -> dict:
        """Queue depth by status, oldest pending delivery, and
        expired-lease count. Cheap, no live calls."""
        return self.store.queue_stats(now=self._now())

    def list_dead_letters(self, limit: int = 20) -> list[dict]:
        return self.store.list_dead_letters(limit=limit)


def recover_tasks(store, *, lease_seconds: int = DEFAULT_LEASE_SECONDS,
                  max_attempts: int = DEFAULT_MAX_ATTEMPTS) -> dict:
    """Startup recovery entry point for :func:`backend.main.create_app`.

    Best-effort by design: a store failure here is logged and
    startup continues (the same pattern as the investigation
    orphan sweep). Returns the recovery summary, or {} when
    recovery could not run.
    """
    try:
        service = TaskService(
            store, lease_seconds=lease_seconds, max_attempts=max_attempts
        )
        summary = service.recover()
    except Exception as exc:  # noqa: BLE001 - startup must not fail here
        logger.warning(json.dumps({
            "event": "task_recovery_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return {}
    if any(summary.values()):
        logger.info(json.dumps({
            "event": "task_recovery_summary",
            **summary,
        }))
    return summary
