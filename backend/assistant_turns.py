"""D-INT-2 (master closure, workstream A1) — asynchronous assistant turns.

The assistant turn used to run synchronously inside the
``POST /api/assistant`` request: LLM + tool execution takes
2 s–180 s+, so slow turns 500'd at the 120 s proxy ceiling
(D-INT-1 raised the ceiling; it did not remove it). Turns now
run asynchronously on the WS1 durable-task infrastructure —
no second queue, no second persistence architecture:

- One assistant turn is one WS1 task (``subject.kind ==
  "assistant_turn"``), created by ``create_assistant_turn``.
  The task id IS the turn id: durable, returned at creation,
  pollable after a reload.
- ``POST /api/assistant`` with ``async_turn=true`` creates the
  task and returns 202 immediately; a daemon worker thread
  (``start_turn_run``) claims the task and executes the turn
  through the existing router (``route_assistant_turn``) — the
  fallback, tool execution and recording logic are untouched
  (parallel workstream a23 owns those; this module only
  orchestrates).
- ``GET /api/assistant/turns/{turn_id}`` is a pure read of the
  persisted task: polling never re-executes tools.
- Turn states are the WS1 states, mapped to a small turn
  vocabulary (``turn_state_for``): queued / running /
  needs_input / completed / failed / cancelled.

No duplicate execution (the property the whole design is
built around):

- The worker checkpoints ``{"stage": "started"}`` BEFORE
  executing the turn, and ``{"stage": "completed", "response":
  ...}`` immediately AFTER the router returns, before
  completing the task. Both checkpoints live on the WS1 task
  record, so they survive a worker restart.
- A worker that claims a turn whose checkpoint says
  ``"started"`` does NOT execute: the previous attempt died
  mid-turn, so the turn fails honestly (``interrupted``) with
  no tool call repeated. A worker that claims a turn whose
  checkpoint says ``"completed"`` completes it from the stored
  response, again without executing.
- A heartbeat thread extends the WS1 lease while the turn
  runs (lease 60 s default; turns run 180 s+), so a live but
  slow worker is never reclaimed mid-turn. Losing the lease
  stops the worker from completing — completion requires the
  lease — so a reclaimed turn can only be failed honestly by
  reconciliation, never executed twice.
- Retries are bounded by WS1 itself (``max_attempts`` per
  delivery, default 3, dead-letter on exhaustion). A turn
  task that dead-letters fails terminally; it is never
  retried silently and never dropped silently. Note the
  interaction: a dead-lettered turn is failed by WS1, and
  the failed turn is what the client polls — the turn is
  never re-executed by the queue.
- One active turn per session: ``POST /api/assistant``
  refuses (409) while the session has a non-terminal turn, so
  two turn workers can never interleave mutations of the same
  session record (last-write-wins on ``save_session``). The
  client re-sends after the active turn finishes.

Restart recovery:

- ``recover_tasks`` (WS1, runs at startup) reclaims expired
  leases and re-queues unfinished turns from their
  checkpoints.
- ``reconcile_assistant_turns_at_startup`` then runs, once
  the tools exist: interrupted turns (checkpoint ``started``)
  fail honestly; turns that completed their checkpoint but
  crashed before the task completed are completed from the
  stored response; turns that never started are respawned
  (they never executed, so respawning cannot duplicate).
  A turn whose delivery is still claimed with a live lease
  is skipped — a live worker owns it.
- ``reconcile_turn`` is the same honest-fail repair on the
  read path (poll / create): a turn whose checkpoint says
  ``started`` but whose lease is gone is failed without
  executing, so a stalled turn never blocks the session
  forever.

The synchronous path is unchanged: ``POST /api/assistant``
without ``async_turn`` still answers inline (200) for the
Telegram worker and existing callers, which talk to the API
directly (no Next.js proxy between them, so the 120 s proxy
bound does not apply) and already wait on slow turns. The
async path is the frontend path and the D-INT-2 fix.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone

from backend.progress import build_progress
from backend.tasks import (
    NON_TERMINAL_STATES,
    is_terminal,
)
from backend.task_service import LeaseLostError

logger = logging.getLogger("tailproof.assistant_turns")

TURN_SUBJECT_KIND = "assistant_turn"

# Heartbeat cadence: one third of the lease, so a lease is
# always renewed well before it expires.
_HEARTBEAT_FRACTION = 3

# Turn states exposed to clients, mapped from WS1 task states.
_TURN_STATE_MAP = {
    "queued": "queued",
    "planning": "running",
    "validating": "running",
    "executing": "running",
    "awaiting_tool": "running",
    "evaluating": "running",
    "waiting_for_schedule": "running",
    "waiting_for_event": "running",
    "needs_user_input": "needs_input",
    "completed": "completed",
    "partial": "completed",
    "failed": "failed",
    "cancelled": "cancelled",
}

_INTERRUPTED_ERROR = {
    "kind": "interrupted",
    "message": (
        "The assistant turn was interrupted before it finished "
        "(the worker stopped mid-turn). No tools were re-run. "
        "Send the question again to start a fresh turn."
    ),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _checkpoint_data(task: dict) -> dict:
    return ((task.get("checkpoint") or {}).get("data") or {})


def turn_state_for(task_state: str) -> str:
    """Map a WS1 task state to the turn state clients poll."""
    return _TURN_STATE_MAP.get(task_state or "", "running")


def turn_view(task: dict, store=None) -> dict:
    """The public turn shape: persisted state only, no inference.

    ``result`` is the full assistant response dict (reply,
    tool_calls, evidence_refs, provider, fallback, plan,
    tool_results) once the turn is completed; None while the
    turn is unfinished, so a client can never mistake a
    partial turn for an answer. ``error`` is the honest
    failure record when the turn failed.

    ``store`` (optional): when given, the view also carries
    ``linked_task`` — the live persisted view of the
    investigation task this turn started, if any (see
    ``linked_task_view``). Without a store the shape is
    unchanged, so existing callers and tests are unaffected.
    """
    subject = task.get("subject") or {}
    result = task.get("result") or {}
    response = result.get("response") if isinstance(result, dict) else None
    state = task.get("state")
    view = {
        "turn_id": task.get("task_id"),
        "session_id": subject.get("session_id"),
        "state": turn_state_for(state),
        "task_state": state,
        "message": task.get("objective"),
        "mint": subject.get("mint"),
        "investigation_id": subject.get("investigation_id"),
        "progress": {
            "stage": _checkpoint_data(task).get("stage"),
            "state_label": state,
        },
        "result": response if isinstance(response, dict) else None,
        "error": task.get("error"),
        "created_at": task.get("created_at"),
        "updated_at": task.get("updated_at"),
    }
    if isinstance(response, dict) and response.get("task_id"):
        view["task_id"] = response["task_id"]
    if isinstance(response, dict) and response.get("task_state"):
        view["task_state_of_investigation"] = response["task_state"]
    if store is not None:
        linked = linked_task_view(store, task)
        if linked is not None:
            view["linked_task"] = linked
    return view


def _linked_result_summary(result: dict) -> dict:
    """Compact terminal-task result, from the stored result only:
    summary, termination + reason, gaps, unknowns, conflicts.
    Never invented: a missing field is absent, not defaulted."""
    if not isinstance(result, dict):
        return {}
    gaps = result.get("gaps") or []
    unknowns = result.get("unknowns") or []
    conflicts = result.get("conflicts") or []
    return {
        "summary": result.get("summary"),
        "termination": result.get("termination"),
        "termination_reason": result.get("termination_reason"),
        "gaps": [
            g.get("what") for g in gaps
            if isinstance(g, dict) and g.get("what")
        ],
        "unknowns": [u for u in unknowns if isinstance(u, str)],
        "conflicts": [
            c.get("detail") for c in conflicts
            if isinstance(c, dict) and c.get("detail")
        ],
    }


def linked_task_view(store, turn_task: dict) -> dict | None:
    """Live view of the investigation task a turn started, if any.

    P0 web-to-agent wiring (PR 2, 8 Dec 2026): the mint journey
    submits its objective as an async assistant turn, and the
    turn's router starts the investigation as a separate WS1
    task. The turn record itself only carries the linked task's
    id (in the stored router response) — the task's live
    progress, investigation id and result live on the linked
    task record. The gated /api/tasks surface cannot serve the
    anonymous web UI (decision 6: no key, no OIDC session, so
    401/403), and nothing in the runtime writes the
    investigation id back to the session or the turn record,
    so the turn poll is the only ungated read that can carry
    the link — it does so here, as persisted state only.

    Returns None when the turn started no task, the linked task
    is unreadable, or the store fails: the poll must never fail
    for want of a linked view. Pure read; never executes
    anything and never re-runs a tool.
    """
    result = turn_task.get("result") or {}
    response = result.get("response") if isinstance(result, dict) else None
    linked_id = None
    if isinstance(response, dict):
        linked_id = response.get("task_id")
    if not linked_id:
        return None
    try:
        linked = store.get_task(linked_id)
    except Exception:  # noqa: BLE001 - poll must not fail for this
        return None
    if not isinstance(linked, dict):
        return None
    try:
        actions = store.list_actions(linked_id)
    except Exception:  # noqa: BLE001 - progress without actions
        actions = []
    linked_result = linked.get("result") or {}
    if not isinstance(linked_result, dict):
        linked_result = {}
    try:
        progress = build_progress(
            linked, actions,
            classification=linked_result.get("classification"),
        )
    except Exception:  # noqa: BLE001 - progress is best-effort
        progress = None
    # Evidence refs: the stored result's refs, plus refs the
    # runtime checkpointed mid-run — a running task has no
    # result yet, so without the checkpoint its evidence would
    # be invisible until it finishes. Deduped, order kept.
    refs: list[str] = []
    for ref in list(linked_result.get("evidence_refs") or []):
        if ref not in refs:
            refs.append(ref)
    checkpoint_data = (linked.get("checkpoint") or {}).get("data") or {}
    for ref in list(checkpoint_data.get("evidence_refs") or []):
        if ref not in refs:
            refs.append(ref)
    return {
        "task_id": linked.get("task_id"),
        "state": linked.get("state"),
        "objective": linked.get("objective"),
        "investigation_id": (
            (progress or {}).get("investigation_id")
        ),
        "investigation_status": (
            (progress or {}).get("investigation_status")
        ),
        "progress": progress,
        "evidence_refs": refs,
        "result_summary": (
            _linked_result_summary(linked_result)
            if is_terminal(linked.get("state")) else None
        ),
        "updated_at": linked.get("updated_at"),
    }


# -- creation ---------------------------------------------------------------

def create_assistant_turn(
    task_service, store, session: dict, message: str, *,
    mint: str | None = None,
    investigation_id: str | None = None,
    retry: bool = False,
    owner: str,
    idempotency_key: str | None = None,
) -> dict:
    """Create the WS1 task for one async assistant turn.

    The objective IS the user's message; the subject carries
    the turn's context (session, mint, investigation, retry)
    so a worker — including a worker in a restarted process —
    can re-run the turn from the persisted record alone. The
    session records ``current_turn_id`` so a later turn (and
    the 409 active-turn check) finds this turn. A session-save
    failure is logged, never fatal: the turn itself is durable
    and pollable by id regardless.
    """
    task = task_service.create_task(
        message,
        owner,
        {
            "kind": TURN_SUBJECT_KIND,
            "session_id": session.get("session_id"),
            "mint": mint,
            "investigation_id": investigation_id,
            "retry": bool(retry),
        },
        source="assistant",
        idempotency_key=idempotency_key,
    )
    session["current_turn_id"] = task["task_id"]
    try:
        store.save_session(session)
    except Exception as exc:  # noqa: BLE001 - turn stands regardless
        logger.warning(json.dumps({
            "event": "assistant_turn_session_save_failed",
            "turn_id": task["task_id"],
            "error": str(exc) or exc.__class__.__name__,
        }))
    return task


# -- worker -----------------------------------------------------------------

def _drive_to_evaluating(task_service, task_id: str) -> None:
    """Walk a claimed turn to ``evaluating`` along the legal
    WS1 edges (planning -> validating -> executing ->
    evaluating), so ``complete_task`` can finish it. Raises
    InvalidTransitionError when the task is not on that path
    (a turn task never legitimately is)."""
    _NEXT = {
        "planning": "validating",
        "validating": "executing",
        "executing": "evaluating",
    }
    for _ in range(4):
        task = task_service.get_task(task_id)
        state = task["state"]
        if state == "evaluating":
            return
        nxt = _NEXT.get(state)
        if nxt is None:
            raise ValueError(
                f"cannot drive turn {task_id} to evaluating "
                f"from {state!r}"
            )
        task_service.transition(task_id, nxt)


def _complete_from_checkpoint(
    task_service, task_id: str, worker_id: str, response: dict,
) -> dict:
    """Complete a turn from its stored checkpoint response.

    Used when the router already ran and checkpointed the
    response but the worker crashed before completing the
    task: no execution, just the terminal transition.
    """
    _drive_to_evaluating(task_service, task_id)
    return task_service.complete_task(
        task_id, worker_id,
        result={"kind": TURN_SUBJECT_KIND, "response": response},
    )


def _fail_interrupted(task_service, task_id: str, worker_id: str) -> dict:
    """Fail a turn that died mid-execution, honestly and
    without executing anything."""
    return task_service.fail_task(
        task_id, worker_id, error=dict(_INTERRUPTED_ERROR),
    )


class _Heartbeat:
    """Renews the WS1 lease while a turn executes.

    A turn runs 2 s–180 s+ against a 60 s lease, so the lease
    must be renewed by a second thread: the worker thread is
    blocked inside the router and cannot heartbeat itself.
    When the lease is lost the worker must stop completing —
    it sets ``lost`` and the worker abandons the turn instead
    of finishing it under a reclaimed lease.
    """

    def __init__(self, task_service, task_id: str, worker_id: str,
                 interval_s: float) -> None:
        self._service = task_service
        self._task_id = task_id
        self._worker_id = worker_id
        self._interval_s = max(1.0, interval_s)
        self._stop = threading.Event()
        self.lost = False
        self._thread = threading.Thread(
            target=self._loop,
            name=f"turn-heartbeat-{task_id[:8]}",
            daemon=True,
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self._interval_s):
            try:
                self._service.heartbeat(self._task_id, self._worker_id)
            except LeaseLostError:
                self.lost = True
                return
            except Exception as exc:  # noqa: BLE001 - heartbeat retries
                logger.warning(json.dumps({
                    "event": "assistant_turn_heartbeat_failed",
                    "turn_id": self._task_id,
                    "error": str(exc) or exc.__class__.__name__,
                }))


def _run_turn(task_service, store, tools, task_id: str, worker_id: str,
              *, route_fn, runtime=None, run_task=None) -> str:
    """Execute one claimed turn. Returns an outcome label.

    ``route_fn`` is ``route_assistant_turn`` (injectable for
    tests). ``runtime`` / ``run_task`` are passed straight
    through to the router, exactly as the synchronous endpoint
    passes them, so investigation-objective turns still start
    their WS1 investigation task in the background.
    """
    claimed = task_service.claim_task(task_id, worker_id)
    if claimed is None:
        return "not_claimed"
    task = task_service.get_task(task_id)
    checkpoint = _checkpoint_data(task)
    stage = checkpoint.get("stage")
    if stage == "completed" and isinstance(
        checkpoint.get("response"), dict,
    ):
        # The router already ran and checkpointed the response;
        # a previous worker crashed before completing the task.
        # Finish from the checkpoint — never execute again.
        try:
            _complete_from_checkpoint(
                task_service, task_id, worker_id,
                checkpoint["response"],
            )
        except LeaseLostError:
            logger.warning(json.dumps({
                "event": "assistant_turn_lease_lost",
                "turn_id": task_id,
            }))
            return "lease_lost"
        return "completed_from_checkpoint"
    if stage == "started":
        # A previous attempt died mid-turn. Fail honestly;
        # executing again would repeat tool calls.
        try:
            _fail_interrupted(task_service, task_id, worker_id)
        except LeaseLostError:
            logger.warning(json.dumps({
                "event": "assistant_turn_lease_lost",
                "turn_id": task_id,
            }))
            return "lease_lost"
        return "failed_interrupted"

    subject = task.get("subject") or {}
    heartbeat = _Heartbeat(
        task_service, task_id, worker_id,
        task_service.lease_seconds / _HEARTBEAT_FRACTION,
    )
    try:
        task_service.checkpoint(
            task_id, worker_id, "assistant-turn-started", 0,
            {"stage": "started"},
        )
        task_service.transition(task_id, "validating")
        task_service.transition(task_id, "executing")
        session = store.get_session(subject.get("session_id") or "")
        if session is None:
            raise ValueError(
                "session no longer available for this turn"
            )
        heartbeat.start()
        try:
            response = route_fn(
                store, tools, session,
                task.get("objective") or "",
                subject.get("mint"),
                subject.get("investigation_id"),
                retry=bool(subject.get("retry")),
                task_service=task_service,
                runtime=runtime,
                run_task=run_task,
            )
        finally:
            heartbeat.stop()
        if heartbeat.lost:
            # The lease went away mid-turn (reclaimed). Do not
            # complete under a lost lease: reconciliation will
            # fail this turn honestly, and nothing is executed
            # twice.
            logger.warning(json.dumps({
                "event": "assistant_turn_lease_lost",
                "turn_id": task_id,
            }))
            return "lease_lost"
        if not isinstance(response, dict):
            raise ValueError(
                "assistant router returned a non-dict response"
            )
        # Checkpoint the response BEFORE completing the task:
        # a crash after this point is recoverable from the
        # checkpoint without re-executing the turn.
        task_service.checkpoint(
            task_id, worker_id, "assistant-turn-completed", 1,
            {"stage": "completed", "response": response},
        )
        _complete_from_checkpoint(
            task_service, task_id, worker_id, response,
        )
        return "completed"
    except LeaseLostError:
        logger.warning(json.dumps({
            "event": "assistant_turn_lease_lost",
            "turn_id": task_id,
        }))
        return "lease_lost"
    except Exception as exc:  # noqa: BLE001 - worker must fail honestly
        try:
            task_service.fail_task(
                task_id, worker_id,
                error={
                    "kind": "turn_failed",
                    "message": (
                        "The assistant turn failed before an answer "
                        "could be produced: "
                        f"{str(exc) or exc.__class__.__name__}"
                    )[:500],
                },
            )
        except LeaseLostError:
            logger.warning(json.dumps({
                "event": "assistant_turn_lease_lost",
                "turn_id": task_id,
            }))
            return "lease_lost"
        except Exception:  # noqa: BLE001 - the failure stands
            logger.warning(json.dumps({
                "event": "assistant_turn_fail_failed",
                "turn_id": task_id,
            }))
        return "failed"


def start_turn_run(task_service, store, tools, task_id: str, *,
                   worker_prefix: str = "assistant-turn",
                   route_fn=None, runtime=None, run_task=None) -> None:
    """Run one turn task in a background daemon thread.

    Mirrors ``backend.public_api.start_task_run`` for agent
    tasks: the thread never blocks the request that created
    the turn, and a worker crash is WS1 recovery's job, not
    the caller's. ``route_fn`` defaults to the real router.
    """
    if route_fn is None:
        from backend.assistant_tasks import route_assistant_turn

        route_fn = route_assistant_turn
    worker_id = f"{worker_prefix}-{task_id[:8]}"

    def _run() -> None:
        _run_turn(
            task_service, store, tools, task_id, worker_id,
            route_fn=route_fn, runtime=runtime, run_task=run_task,
        )

    thread = threading.Thread(
        target=_run, name=f"turn-run-{task_id[:8]}", daemon=True,
    )
    thread.start()


# -- reconciliation / restart recovery --------------------------------------

def _lease_gone(store, task_id: str) -> bool:
    """True when no live worker can own this turn: no delivery,
    a non-claimed delivery, or a claimed delivery whose lease
    has expired. A claimed delivery with a live lease means a
    worker is (presumably) still running the turn."""
    try:
        delivery = store.get_delivery(task_id)
    except Exception:  # noqa: BLE001 - treat as gone; fail is honest
        return True
    if delivery is None:
        return True
    if delivery.get("status") != "claimed":
        return True
    lease = delivery.get("lease_expires_at")
    if not lease:
        return True
    try:
        return _parse_iso(lease) <= _parse_iso(_now_iso())
    except Exception:  # noqa: BLE001 - unparsable lease is not live
        return True


def reconcile_turn(store, task_service, task: dict) -> dict:
    """Honest-fail repair for one interrupted turn, on the read
    path (poll / create). A non-terminal turn whose checkpoint
    says ``started`` and whose lease is gone died mid-turn:
    fail it terminally WITHOUT executing, so the session is
    never blocked forever and no tool call is ever repeated.
    Any other turn is returned untouched. Best-effort: a store
    failure returns the task as read.
    """
    if is_terminal(task.get("state")):
        return task
    if _checkpoint_data(task).get("stage") != "started":
        return task
    if not _lease_gone(store, task.get("task_id")):
        return task
    try:
        moved = store.transition_task(
            task["task_id"], list(NON_TERMINAL_STATES), "failed",
            error=dict(_INTERRUPTED_ERROR),
        )
        if moved is not None:
            try:
                store.cancel_delivery(task["task_id"])
            except Exception:  # noqa: BLE001 - task already failed
                pass
            return moved
    except Exception as exc:  # noqa: BLE001 - read path must not fail
        logger.warning(json.dumps({
            "event": "assistant_turn_reconcile_failed",
            "turn_id": task.get("task_id"),
            "error": str(exc) or exc.__class__.__name__,
        }))
    try:
        return store.get_task(task["task_id"]) or task
    except Exception:  # noqa: BLE001 - return as read
        return task


def reconcile_assistant_turns_at_startup(
    store, task_service, tools, *, route_fn=None, runtime=None,
    run_task=None,
) -> dict:
    """Startup sweep for assistant turns (runs after
    ``recover_tasks`` and after the tools exist).

    For every non-terminal assistant-turn task: a turn whose
    delivery is still claimed with a live lease is skipped (a
    live worker owns it — e.g. a second app sharing the store
    in tests); a turn that checkpointed ``completed`` is
    completed from the stored response; a turn that
    checkpointed ``started`` is failed honestly; a turn that
    never started is respawned in a fresh worker thread (it
    never executed, so respawning cannot duplicate work).
    Returns a summary; never raises.
    """
    summary = {
        "completed_from_checkpoint": 0,
        "failed_interrupted": 0,
        "respawned": 0,
        "skipped_live": 0,
        "errors": 0,
    }
    try:
        tasks = store.list_tasks(limit=10000)
    except Exception as exc:  # noqa: BLE001 - startup must not fail
        logger.warning(json.dumps({
            "event": "assistant_turn_startup_sweep_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return summary
    for task in tasks:
        subject = task.get("subject") or {}
        if subject.get("kind") != TURN_SUBJECT_KIND:
            continue
        if is_terminal(task.get("state")):
            continue
        task_id = task.get("task_id")
        try:
            if not _lease_gone(store, task_id):
                summary["skipped_live"] += 1
                continue
            stage = _checkpoint_data(task).get("stage")
            if stage == "completed" and isinstance(
                _checkpoint_data(task).get("response"), dict,
            ):
                worker_id = f"assistant-turn-recovery-{task_id[:8]}"
                claimed = task_service.claim_task(task_id, worker_id)
                if claimed is None:
                    summary["errors"] += 1
                    continue
                _complete_from_checkpoint(
                    task_service, task_id, worker_id,
                    _checkpoint_data(task)["response"],
                )
                summary["completed_from_checkpoint"] += 1
            elif stage == "started":
                worker_id = f"assistant-turn-recovery-{task_id[:8]}"
                claimed = task_service.claim_task(task_id, worker_id)
                if claimed is None:
                    reconcile_turn(store, task_service, task)
                    summary["failed_interrupted"] += 1
                    continue
                _fail_interrupted(task_service, task_id, worker_id)
                summary["failed_interrupted"] += 1
            else:
                start_turn_run(
                    task_service, store, tools, task_id,
                    route_fn=route_fn, runtime=runtime,
                    run_task=run_task,
                )
                summary["respawned"] += 1
        except Exception as exc:  # noqa: BLE001 - sweep continues
            logger.warning(json.dumps({
                "event": "assistant_turn_startup_sweep_task_failed",
                "turn_id": task_id,
                "error": str(exc) or exc.__class__.__name__,
            }))
            summary["errors"] += 1
    if any(summary.values()):
        logger.info(json.dumps({
            "event": "assistant_turn_startup_sweep",
            **summary,
        }))
    return summary
