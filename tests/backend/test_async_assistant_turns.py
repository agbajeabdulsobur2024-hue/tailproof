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


# -- PR 2: linked investigation task on the turn poll -----------------------
# The mint journey submits its objective as an async turn; the
# turn's router starts the investigation as a separate WS1 task.
# The turn poll must carry that linked task's live progress,
# investigation id and (once terminal) result summary, because
# the gated /api/tasks surface cannot serve the anonymous web UI
# and nothing in the runtime writes the investigation id back to
# the session or the turn record. No live engine, no provider:
# the linked task is seeded directly through the task service.


class LinkedTaskRoute:
    """Fake router that starts a linked investigation task, like
    route_assistant_turn §2 does for a mint objective: the turn's
    response carries the linked task id, and the linked task's
    checkpoint/result carry the investigation id and outcome."""

    def __init__(self, *, investigation_id="inv-linked-1",
                 complete=False):
        self.investigation_id = investigation_id
        self.complete = complete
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
        worker = f"linked-test-{task['task_id'][:8]}"
        task_service.claim_task(task["task_id"], worker)
        task_service.checkpoint(
            task["task_id"], worker, "step-1", 1,
            {
                "investigation_id": self.investigation_id,
                "investigation_status": "running",
                "completed": [],
                "observations": [],
                "evidence_refs": ["ev-1"],
            },
        )
        task_service.record_action(
            task["task_id"], worker, "act-1", "tool_call", "completed",
            payload={"tool": "investigate_token"},
        )
        if self.complete:
            task_service.transition(task["task_id"], "validating")
            task_service.transition(task["task_id"], "executing")
            task_service.transition(task["task_id"], "evaluating")
            # The runtime checkpoints the awaited investigation's
            # terminal status before finishing, so the checkpoint
            # — which build_progress reads first — agrees with
            # the result below.
            task_service.checkpoint(
                task["task_id"], worker, "step-2", 2,
                {
                    "investigation_id": self.investigation_id,
                    "investigation_status": "completed",
                    "completed": ["investigate_token"],
                    "observations": [],
                    "evidence_refs": ["ev-1", "ev-2"],
                },
            )
            task_service.complete_task(
                task["task_id"], worker,
                result={
                    "kind": "token_investigation",
                    "summary": "linked task finished",
                    "termination": "completed",
                    "termination_reason": "all criteria evaluated",
                    "gaps": [{"what": "holder count unknown"}],
                    "unknowns": ["holder count"],
                    "conflicts": [],
                    "evidence_refs": ["ev-1", "ev-2"],
                    "investigation_id": self.investigation_id,
                    "investigation_status": "completed",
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


_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


def test_turn_poll_carries_linked_task_progress(tmp_path):
    """PR 2 (B3–B5): while the linked task runs, the turn poll
    carries its id, live state, investigation id/status,
    completed actions and checkpointed evidence refs."""
    route = LinkedTaskRoute(investigation_id="inv-linked-1")
    client = _make_client(tmp_path, route)
    created = client.post("/api/assistant", json={
        "message": f"Investigate {_MINT}",
        "mint": _MINT,
        "async_turn": True,
    }).json()
    turn = _poll_turn(client, created["turn_id"])
    assert turn["state"] == "completed"
    assert turn["task_id"] == route.linked_task_id
    linked = turn.get("linked_task")
    assert linked is not None
    assert linked["task_id"] == route.linked_task_id
    assert linked["objective"] == f"Investigate {_MINT}"
    assert linked["investigation_id"] == "inv-linked-1"
    assert linked["investigation_status"] == "running"
    assert linked["progress"]["actions_completed"] == 1
    assert linked["progress"]["completed_actions"][0]["tool"] == (
        "investigate_token"
    )
    assert linked["evidence_refs"] == ["ev-1"]
    # Not terminal yet: no result summary is invented.
    assert linked["result_summary"] is None


def test_turn_poll_carries_terminal_linked_task_result(tmp_path):
    """PR 2 (B6): once the linked task is terminal, the turn
    poll carries its stored result summary and evidence refs."""
    route = LinkedTaskRoute(
        investigation_id="inv-linked-2", complete=True,
    )
    client = _make_client(tmp_path, route)
    created = client.post("/api/assistant", json={
        "message": f"Investigate {_MINT}",
        "mint": _MINT,
        "async_turn": True,
    }).json()
    turn = _poll_turn(client, created["turn_id"])
    linked = turn.get("linked_task")
    assert linked is not None
    assert linked["state"] == "completed"
    assert linked["investigation_id"] == "inv-linked-2"
    assert linked["investigation_status"] == "completed"
    assert linked["evidence_refs"] == ["ev-1", "ev-2"]
    summary = linked["result_summary"]
    assert summary is not None
    assert summary["summary"] == "linked task finished"
    assert summary["termination"] == "completed"
    assert summary["termination_reason"] == "all criteria evaluated"
    assert summary["gaps"] == ["holder count unknown"]
    assert summary["unknowns"] == ["holder count"]
    assert summary["conflicts"] == []


def test_turn_without_linked_task_has_no_linked_view(tmp_path):
    """PR 2: a turn that started no task carries no linked
    view — absence is honest, never an empty placeholder."""
    client = _make_client(tmp_path, FakeRoute())
    created = client.post("/api/assistant", json={
        "message": "hello", "async_turn": True,
    }).json()
    turn = _poll_turn(client, created["turn_id"])
    assert "linked_task" not in turn


def test_linked_task_view_none_without_task_id():
    """Unit: no task id in the turn response means no linked
    view, without touching the store."""
    from backend.assistant_turns import linked_task_view

    assert linked_task_view(MemoryStore(), {"result": {}}) is None
    assert linked_task_view(
        MemoryStore(), {"result": {"response": {"task_id": "nope"}}},
    ) is None


def test_linked_task_view_survives_app_restart(tmp_path):
    """PR 2 (B2/reload): the turn -> task -> investigation link
    is persisted state — a fresh app over the same store still
    polls it, so a reload never loses the investigation."""
    route = LinkedTaskRoute(investigation_id="inv-linked-3")
    store = MemoryStore()
    client = _make_client(tmp_path, route, store=store)
    created = client.post("/api/assistant", json={
        "message": f"Investigate {_MINT}",
        "mint": _MINT,
        "async_turn": True,
    }).json()
    turn = _poll_turn(client, created["turn_id"])
    assert turn["linked_task"]["investigation_id"] == "inv-linked-3"
    client2 = _make_client(tmp_path, FakeRoute(), store=store)
    again = client2.get(
        f"/api/assistant/turns/{created['turn_id']}"
    ).json()
    assert again["linked_task"]["investigation_id"] == "inv-linked-3"
    assert again["linked_task"]["task_id"] == route.linked_task_id
    listed = client2.get(
        "/api/assistant/turns"
        f"?session_id={created['session_id']}"
    ).json()
    assert listed["turns"][0]["linked_task"]["task_id"] == (
        route.linked_task_id
    )


def test_mint_journey_async_turn_runs_agent_task_to_investigation(
    tmp_path, monkeypatch,
):
    """PR 2 (B1–B2, B6) end to end, real router + real runtime:
    POST /api/assistant async_turn with ``Investigate <mint>``
    routes through route_assistant_turn §2 into the agent runtime;
    the agent's investigate_token starts the (fake) engine; the
    turn poll carries the linked task and its investigation id;
    the investigation record exists for that mint. No live
    CoinGecko calls (fake engine runner), no provider (the
    deterministic planner plans the run)."""
    from test_api import _fake_runner, _test_config as _api_config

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
        config=_api_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    client = TestClient(app)
    resp = client.post("/api/assistant", json={
        "message": f"Investigate {_MINT}",
        "mint": _MINT,
        "async_turn": True,
    })
    assert resp.status_code == 202
    turn_id = resp.json()["turn_id"]
    assert resp.json()["message"] == f"Investigate {_MINT}"
    turn = _poll_turn(client, turn_id, timeout_s=15.0)
    assert turn["state"] == "completed"
    assert turn["result"]["task_id"]
    # The linked agent task runs in the background; poll the turn
    # until it reports the investigation id the engine run created.
    deadline = time.monotonic() + 90.0
    linked = None
    while time.monotonic() < deadline:
        view = client.get(f"/api/assistant/turns/{turn_id}").json()
        linked = view.get("linked_task")
        if linked and linked.get("investigation_id"):
            break
        time.sleep(0.5)
    assert linked is not None, "turn poll never carried a linked task"
    inv_id = linked.get("investigation_id")
    assert inv_id, "linked task never reported an investigation id"
    # The investigation id appears as soon as the engine run
    # starts, while its record is still running — poll the record
    # itself until the (fake) engine finishes it.
    deadline = time.monotonic() + 30.0
    record_body = None
    while time.monotonic() < deadline:
        record = client.get(f"/api/investigations/{inv_id}")
        assert record.status_code == 200
        record_body = record.json()
        if record_body["status"] in ("completed", "failed"):
            break
        time.sleep(0.25)
    assert record_body is not None
    assert record_body["mint"] == _MINT
    assert record_body["status"] == "completed"
    # Then until the linked task itself is terminal, with its
    # stored result summary on the poll.
    deadline = time.monotonic() + 90.0
    while time.monotonic() < deadline:
        view = client.get(f"/api/assistant/turns/{turn_id}").json()
        linked = view.get("linked_task") or {}
        if linked.get("state") in ("completed", "partial", "failed",
                                   "cancelled"):
            break
        time.sleep(0.5)
    assert linked.get("state") in ("completed", "partial"), (
        f"linked task ended {linked.get('state')!r}, not a "
        "successful terminal state"
    )
    assert linked.get("result_summary") is not None
    assert linked["result_summary"].get("summary")
