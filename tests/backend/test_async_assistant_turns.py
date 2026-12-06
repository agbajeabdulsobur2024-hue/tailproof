"""D-INT-2 (master closure, workstream A1) — asynchronous assistant turns.

Covers the async lifecycle on the WS1 durable-task
infrastructure (``backend/assistant_turns.py``):

- POST /api/assistant with ``async_turn=true`` returns 202
  promptly with a durable turn id while the turn still runs.
- Polling returns queued -> running -> completed with the
  full assistant response, and polling never re-executes
  the turn (route called exactly once).
- One active turn per session (409); idempotent creation
  replays the original turn.
- A worker crash fails the turn honestly with no duplicate
  execution; a checkpointed-completed turn finishes from
  the stored response without re-executing.
- A heartbeat keeps a slow turn's lease alive past the
  lease length.
- Restart recovery: a completed turn survives a fresh app
  over the same store; the startup sweep respawns a
  never-started turn.
- The synchronous path is unchanged (200, inline reply).

No live CoinGecko calls, no provider access: the router is
an injected fake throughout.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.assistant_turns import (
    _run_turn,
    create_assistant_turn,
    turn_view,
)
from backend.main import create_app
from backend.store import MemoryStore, new_session
from backend.task_service import TaskService
from test_api import _test_config


class FakeRoute:
    """Stand-in for route_assistant_turn: records calls,
    optionally sleeps (a slow turn) or raises (a crash)."""

    def __init__(self, *, sleep_s: float = 0.0,
                 reply: str = "fake answer", fail: Exception | None = None):
        self.calls: list[dict] = []
        self.sleep_s = sleep_s
        self.reply = reply
        self.fail = fail

    def __call__(self, store, tools, session, message, mint,
                 investigation_id, *, retry=False, task_service=None,
                 runtime=None, run_task=None):
        self.calls.append({
            "message": message, "mint": mint,
            "investigation_id": investigation_id, "retry": retry,
        })
        if self.sleep_s:
            time.sleep(self.sleep_s)
        if self.fail is not None:
            raise self.fail
        return {
            "session_id": session.get("session_id"),
            "reply": self.reply,
            "tool_calls": [{"name": "get_market_overview",
                            "arguments": {"investigation_id": "x"}}],
            "evidence_refs": [],
            "provider": "fake",
            "fallback": False,
            "fallback_reason": None,
        }


def _make_client(tmp_path, route, store=None):
    store = store or MemoryStore()
    app = create_app(
        config=_test_config(tmp_path), store=store,
        assistant_route_fn=route,
    )
    client = TestClient(app)
    client.store = store
    return client


def _poll_turn(client, turn_id, timeout_s=15.0):
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        resp = client.get(f"/api/assistant/turns/{turn_id}")
        assert resp.status_code == 200
        last = resp.json()
        if last["state"] in ("completed", "failed", "cancelled"):
            return last
        time.sleep(0.1)
    raise AssertionError(f"turn {turn_id} never reached a terminal state: {last}")


def test_async_create_returns_202_promptly_and_polls_to_completed(tmp_path):
    """Reqs 1–7, 9: creation returns promptly for a slow turn;
    polling completes with the result; the route ran once."""
    route = FakeRoute(sleep_s=2.0, reply="slow answer")
    client = _make_client(tmp_path, route)
    started = time.monotonic()
    resp = client.post("/api/assistant", json={
        "message": "What is the liquidity?",
        "async_turn": True,
    })
    elapsed = time.monotonic() - started
    assert resp.status_code == 202
    assert elapsed < 1.5, f"creation blocked {elapsed:.2f}s on a slow turn"
    body = resp.json()
    assert body["state"] == "queued"
    assert body["turn_id"]
    assert body["session_id"]
    assert body["result"] is None
    turn = _poll_turn(client, body["turn_id"])
    assert turn["state"] == "completed"
    assert turn["result"]["reply"] == "slow answer"
    assert turn["result"]["tool_calls"][0]["name"] == "get_market_overview"
    assert turn["result"]["provider"] == "fake"
    # Polling again does not re-execute the turn.
    again = client.get(f"/api/assistant/turns/{body['turn_id']}").json()
    assert again["state"] == "completed"
    assert len(route.calls) == 1


def test_slow_turn_past_old_proxy_boundary_completes_via_polling(tmp_path):
    """Req (g): the request path never executes the turn, so no
    request-side timeout can apply. A 5 s turn (same class as a
    >120 s turn: creation returns in ms, completion arrives via
    polling) proves the shape; no test sleeps 120 s."""
    route = FakeRoute(sleep_s=5.0, reply="slow answer")
    client = _make_client(tmp_path, route)
    started = time.monotonic()
    resp = client.post("/api/assistant", json={
        "message": "slow question", "async_turn": True,
    })
    assert resp.status_code == 202
    assert time.monotonic() - started < 1.5
    turn = _poll_turn(client, resp.json()["turn_id"], timeout_s=15.0)
    assert turn["state"] == "completed"
    assert turn["result"]["reply"] == "slow answer"
    assert len(route.calls) == 1


def test_poll_unknown_turn_404_and_list_requires_session(tmp_path):
    client = _make_client(tmp_path, FakeRoute())
    assert client.get("/api/assistant/turns/nope").status_code == 404
    assert client.get("/api/assistant/turns").status_code == 422
    assert client.get(
        "/api/assistant/turns?session_id=none"
    ).json() == {"session_id": "none", "turns": []}


def test_second_post_while_turn_running_is_409(tmp_path):
    """Req 11 (one active turn per session): a second message
    while a turn runs is refused with the active turn id,
    never executed concurrently over the same session."""
    route = FakeRoute(sleep_s=3.0)
    client = _make_client(tmp_path, route)
    first = client.post("/api/assistant", json={
        "message": "first", "async_turn": True,
    })
    assert first.status_code == 202
    session_id = first.json()["session_id"]
    second = client.post("/api/assistant", json={
        "session_id": session_id, "message": "second",
        "async_turn": True,
    })
    assert second.status_code == 409
    detail = second.json()["detail"]
    assert detail["error"] == "turn_already_active"
    assert detail["active_turn_id"] == first.json()["turn_id"]
    assert len(route.calls) == 1
    _poll_turn(client, first.json()["turn_id"])
    third = client.post("/api/assistant", json={
        "session_id": session_id, "message": "second",
        "async_turn": True,
    })
    assert third.status_code == 202
    assert third.json()["turn_id"] != first.json()["turn_id"]
    _poll_turn(client, third.json()["turn_id"])
    assert len(route.calls) == 2


def test_idempotent_create_replays_original_turn(tmp_path):
    """Req 11: the same Idempotency-Key returns the original
    turn instead of a duplicate execution."""
    route = FakeRoute(sleep_s=2.0)
    client = _make_client(tmp_path, route)
    first = client.post("/api/assistant", json={
        "message": "same question", "async_turn": True,
        "idempotency_key": "key-1",
    }, headers={"Idempotency-Key": "key-1"})
    assert first.status_code == 202
    # Idempotency is owner-scoped (WS1): the replay must come
    # from the same session/owner.
    second = client.post("/api/assistant", json={
        "session_id": first.json()["session_id"],
        "message": "same question", "async_turn": True,
    }, headers={"Idempotency-Key": "key-1"})
    assert second.status_code == 202
    assert second.json()["turn_id"] == first.json()["turn_id"]
    _poll_turn(client, first.json()["turn_id"])
    assert len(route.calls) == 1


def test_list_turns_for_session_newest_first(tmp_path):
    route = FakeRoute()
    client = _make_client(tmp_path, route)
    first = client.post("/api/assistant", json={
        "message": "one", "async_turn": True,
    }).json()
    _poll_turn(client, first["turn_id"])
    second = client.post("/api/assistant", json={
        "session_id": first["session_id"], "message": "two",
        "async_turn": True,
    }).json()
    _poll_turn(client, second["turn_id"])
    listed = client.get(
        f"/api/assistant/turns?session_id={first['session_id']}"
    ).json()
    # Newest first by created_at; the store stamps created_at
    # at 1 s resolution, so same-second turns may tie — assert
    # the set, not the tie order.
    assert {t["turn_id"] for t in listed["turns"]} == {
        second["turn_id"], first["turn_id"],
    }
    assert all(t["state"] == "completed" for t in listed["turns"])


def test_sync_path_unchanged(tmp_path):
    """The non-async path still answers inline with 200."""
    client = _make_client(tmp_path, FakeRoute())
    resp = client.post("/api/assistant", json={"message": "hello"})
    assert resp.status_code == 200
    assert "reply" in resp.json()


def test_completed_turn_survives_app_restart(tmp_path):
    """Req 12 (f): a finished turn and its result persist
    across a fresh app over the same store (reload recovery)."""
    route = FakeRoute(reply="durable answer")
    store = MemoryStore()
    client = _make_client(tmp_path, route, store=store)
    created = client.post("/api/assistant", json={
        "message": "durable?", "async_turn": True,
    }).json()
    _poll_turn(client, created["turn_id"])
    # Fresh app over the same store: the "restart".
    client2 = _make_client(tmp_path, FakeRoute(), store=store)
    turn = client2.get(
        f"/api/assistant/turns/{created['turn_id']}"
    ).json()
    assert turn["state"] == "completed"
    assert turn["result"]["reply"] == "durable answer"
    assert turn["session_id"] == created["session_id"]
    listed = client2.get(
        f"/api/assistant/turns?session_id={created['session_id']}"
    ).json()
    assert [t["turn_id"] for t in listed["turns"]] == [
        created["turn_id"],
    ]


def test_startup_sweep_respawns_never_started_turn(tmp_path):
    """Req 10 (f): a turn created but never started (process
    died between creation and worker start) is respawned by
    the startup sweep — it never executed, so no duplication."""
    route = FakeRoute(reply="respawned answer")
    store = MemoryStore()
    session = new_session()
    store.save_session(session)
    service = TaskService(store)
    task = create_assistant_turn(
        service, store, session, "respawn me?",
        owner=f"session:{session['session_id']}",
    )
    assert store.get_task(task["task_id"])["state"] == "queued"
    assert len(route.calls) == 0
    client = _make_client(tmp_path, route, store=store)
    turn = _poll_turn(client, task["task_id"])
    assert turn["state"] == "completed"
    assert turn["result"]["reply"] == "respawned answer"
    assert len(route.calls) == 1


def test_worker_crash_fails_honestly_and_never_reruns(tmp_path):
    """Reqs 10–11: a router crash fails the turn terminally
    with an honest error; a later worker attempt does not
    re-execute it."""
    route = FakeRoute(fail=RuntimeError("boom"))
    store = MemoryStore()
    session = new_session()
    store.save_session(session)
    service = TaskService(store)
    task = create_assistant_turn(
        service, store, session, "crash me?",
        owner=f"session:{session['session_id']}",
    )
    outcome = _run_turn(
        service, store, {}, task["task_id"], "worker-1",
        route_fn=route,
    )
    assert outcome == "failed"
    assert len(route.calls) == 1
    failed = store.get_task(task["task_id"])
    assert failed["state"] == "failed"
    assert failed["error"]["kind"] == "turn_failed"
    assert "boom" in failed["error"]["message"]
    assert turn_view(failed)["state"] == "failed"
    # A second worker attempt (e.g. after recovery) finds a
    # terminal task and does nothing.
    outcome2 = _run_turn(
        service, store, {}, task["task_id"], "worker-2",
        route_fn=route,
    )
    assert outcome2 == "not_claimed"
    assert len(route.calls) == 1


class _FakeClock:
    """Mutable clock for TaskService: the lease must expire
    (clock advances past it) while the reclaimed delivery
    stays due (available_at <= the claim-time clock)."""

    def __init__(self, now: str):
        self.now = now

    def __call__(self) -> str:
        return self.now


def _seed_checkpoint_turn(store, service, stage, response=None):
    """Build a turn stuck mid-flight: claimed, checkpointed,
    then lease expired (simulated crash) and reclaimed."""
    session = new_session()
    store.save_session(session)
    task = create_assistant_turn(
        service, store, session, "stuck turn?",
        owner=f"session:{session['session_id']}",
    )
    claimed = service.claim_task(task["task_id"], "worker-1")
    assert claimed is not None
    data = {"stage": stage}
    if response is not None:
        data["response"] = response
    service.checkpoint(
        task["task_id"], "worker-1", "assistant-turn-seed", 0, data,
    )
    return task


def test_interrupted_turn_fails_honestly_without_reexecution():
    """Reqs 10–11: a turn whose checkpoint says 'started'
    (previous worker died mid-turn) is failed honestly on
    re-claim — the router is never called again, so no tool
    call is repeated."""
    route = FakeRoute()
    store = MemoryStore()
    clock = _FakeClock("2026-12-06T16:00:00Z")
    service = TaskService(store, now_fn=clock)
    task = _seed_checkpoint_turn(store, service, "started")
    # Simulate the crash: advance past the 60 s lease, reclaim
    # (WS1 recovery), then re-claim with the new worker.
    clock.now = "2026-12-06T16:01:01Z"
    assert store.reclaim_lease(task["task_id"], now=clock.now) is not None
    outcome = _run_turn(
        service, store, {}, task["task_id"], "worker-2",
        route_fn=route,
    )
    assert outcome == "failed_interrupted"
    assert len(route.calls) == 0
    failed = store.get_task(task["task_id"])
    assert failed["state"] == "failed"
    assert failed["error"]["kind"] == "interrupted"
    assert turn_view(failed)["state"] == "failed"
    assert turn_view(failed)["result"] is None


def test_checkpoint_completed_turn_finishes_without_reexecution():
    """Req 10 (f): a turn that checkpointed its response and
    then crashed before completing finishes from the stored
    response — no re-execution, no loss."""
    route = FakeRoute()
    store = MemoryStore()
    clock = _FakeClock("2026-12-06T16:00:00Z")
    service = TaskService(store, now_fn=clock)
    response = {
        "session_id": "s", "reply": "checkpointed answer",
        "tool_calls": [], "evidence_refs": [], "provider": "fake",
        "fallback": False, "fallback_reason": None,
    }
    task = _seed_checkpoint_turn(
        store, service, "completed", response=response,
    )
    clock.now = "2026-12-06T16:01:01Z"
    assert store.reclaim_lease(task["task_id"], now=clock.now) is not None
    outcome = _run_turn(
        service, store, {}, task["task_id"], "worker-2",
        route_fn=route,
    )
    assert outcome == "completed_from_checkpoint"
    assert len(route.calls) == 0
    done = store.get_task(task["task_id"])
    assert done["state"] == "completed"
    assert done["result"]["response"]["reply"] == "checkpointed answer"
    assert turn_view(done)["result"]["reply"] == "checkpointed answer"


def test_heartbeat_keeps_slow_turn_lease_alive():
    """Req 10: with a 2 s lease and a 5 s turn, the heartbeat
    thread renews the lease — the turn completes instead of
    being reclaimed mid-flight."""
    route = FakeRoute(sleep_s=5.0, reply="slow but alive")
    store = MemoryStore()
    session = new_session()
    store.save_session(session)
    service = TaskService(store, lease_seconds=2)
    task = create_assistant_turn(
        service, store, session, "slow turn?",
        owner=f"session:{session['session_id']}",
    )
    outcome = _run_turn(
        service, store, {}, task["task_id"], "worker-1",
        route_fn=route,
    )
    assert outcome == "completed"
    assert len(route.calls) == 1
    done = store.get_task(task["task_id"])
    assert done["state"] == "completed"
    assert done["result"]["response"]["reply"] == "slow but alive"


def test_turn_state_mapping():
    assert turn_view({"task_id": "t", "state": "queued",
                      "subject": {"kind": "assistant_turn"},
                      "objective": "m", "result": None,
                      "error": None, "created_at": "c",
                      "updated_at": "u"})["state"] == "queued"
    assert turn_view({"task_id": "t", "state": "executing",
                      "subject": {"kind": "assistant_turn"},
                      "objective": "m", "result": None,
                      "error": None, "created_at": "c",
                      "updated_at": "u"})["state"] == "running"
    assert turn_view({"task_id": "t", "state": "partial",
                      "subject": {"kind": "assistant_turn"},
                      "objective": "m",
                      "result": {"response": {"reply": "r"}},
                      "error": None, "created_at": "c",
                      "updated_at": "u"})["state"] == "completed"
