"""G55-A — one shared monitoring worker (agent spec §13, §17 G55).

The WS5 service already implements the durable loop; this file
verifies the G55-A wiring on top of it (zero live CoinGecko
calls — the runtime runs over a fake starter whose investigation
completes with the fixture report):

- One worker tick runs the full cycle end to end: due
  subscriptions are enqueued, observations are collected and
  detected, the event follow-up runs through the WS2 runtime,
  and the notification is delivered and persisted.
- A follow-up left ``awaiting_investigation`` by a runtime-less
  (API/Telegram) service is executed by the worker's
  ``process_pending_follow_ups`` — the Telegram gap from WS5/WS6.
- The API and Telegram monitor services are CRUD-only: neither
  runs the loop, and neither has a runtime attached. A source
  scan pins the single-owner invariant (the only production
  caller of run_due / run_next_observation /
  process_pending_follow_ups is backend/monitor_worker.py).
- API and worker share monitoring state over the same store.
- run_forever is bounded by stop_after and survives a failing tick.
- main() waits out an unreachable backend with capped backoff
  (11 Dec 2026: exiting put it in a restart loop that never
  recovered); it only refuses when a finite attempt bound —
  a test seam, never production — is exhausted.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.agent_service import build_runtime  # noqa: E402
from backend.config import BackendConfig  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.monitor_service import MonitorService  # noqa: E402
from backend.monitor_worker import (  # noqa: E402
    MonitorWorker,
    build_monitor_worker,
    main as worker_main,
)
from backend.store import MemoryStore  # noqa: E402
from backend.task_service import TaskService  # noqa: E402
from backend.telegram.worker import TelegramWorker  # noqa: E402
from test_api import _test_config  # noqa: E402
from test_ws5_monitor_service import (  # noqa: E402
    CONDITIONS,
    MINT,
    OWNER,
    Clock,
    FakeCollector,
    FakeNotifier,
    FakeStarter,
    PollingStore,
    _collected,
    _create,
    _full_report,
    _make_due,
    _report,
)


def _runtime_setup(store, tasks, *, report=None):
    """A real WS2 runtime over the store with a fake starter
    whose investigation completes with the fixture report."""
    polling = PollingStore(store, report or _full_report())
    starter = FakeStarter(polling)
    runtime = build_runtime(tasks, polling, starter, sleep_fn=lambda s: None)
    return runtime


def _worker_service(*, collector_results, notifier=None, runtime=True,
                    clock=None):
    """A MonitorService + worker over a fresh MemoryStore.

    ``collector_results`` scripts the collector in order
    (baseline first, then one result per observation).
    """
    store = MemoryStore()
    clock = clock or Clock()
    tasks = TaskService(store, now_fn=clock)
    collector = FakeCollector(collector_results)
    rt = _runtime_setup(store, tasks) if runtime else None
    service = MonitorService(
        store, tasks, collector=collector, runtime=rt,
        notifier=notifier or FakeNotifier(), now_fn=clock,
    )
    return store, tasks, service, clock, MonitorWorker(service)


def _crossing_service(*, notifier=None, runtime=True, clock=None):
    """A service whose next observation crosses the liquidity
    threshold: baseline $500 → current $200 (−60% vs 50%)."""
    return _worker_service(
        collector_results=[
            _collected(_full_report()),
            _collected(
                _report(liquidity="200"),
                observed_at="2026-12-05T01:00:00Z",
            ),
        ],
        notifier=notifier, runtime=runtime, clock=clock,
    )


# -- the tick end to end ------------------------------------------------------

def test_worker_tick_runs_scheduled_observation_and_followup():
    _, _, service, clock, worker = _crossing_service()
    sub = _create(service)
    clock.now = "2026-12-05T01:00:00Z"
    summary = worker.run_once()
    assert len(summary["enqueued"]) == 1
    assert summary["expired"] == []
    assert len(summary["observations"]) == 1
    assert summary["observations"][0]["outcome"] == "observed"
    assert summary["observations"][0]["events_detected"] == 1
    assert summary["follow_ups"] == []
    events = service.list_events(sub["subscription_id"])
    assert len(events) == 1
    event = events[0]
    assert event["status"] == "notified"
    assert event["baseline_value"] == "500"
    assert event["current_value"] == "200"
    follow_up = service.tasks.get_task(event["follow_up_task_id"])
    assert follow_up["state"] == "completed"
    assert follow_up["result"]["investigation_id"]
    notifications = service.list_notifications(sub["subscription_id"])
    assert len(notifications) == 1
    assert notifications[0]["status"] == "sent"
    assert service.notifier.deliveries


def test_worker_tick_with_no_due_subscriptions_is_a_noop():
    _, _, service, _, worker = _crossing_service()
    _create(service)  # next slot is 01:00; the clock stays at 00:00
    summary = worker.run_once()
    assert summary == {
        "enqueued": [], "expired": [],
        "observations": [], "follow_ups": [],
    }


def test_worker_executes_deferred_followup_left_by_runtime_less_service():
    """The WS5/WS6 Telegram gap: a runtime-less service detects
    the event and leaves it awaiting_investigation; the shared
    worker (same store, runtime attached) executes the follow-up
    and notifies — nothing stays queued."""
    store, tasks, service, clock, _ = _crossing_service(runtime=False)
    notifier = service.notifier
    sub = _create(service)
    clock.now = "2026-12-05T01:00:00Z"
    service.run_due()
    outcome = service.run_next_observation("api-worker")
    assert outcome["events_detected"] == 1
    event = service.list_events(sub["subscription_id"])[0]
    assert event["status"] == "awaiting_investigation"
    assert service.tasks.get_task(
        event["follow_up_task_id"]
    )["state"] in ("queued", "planning")
    assert service.list_notifications(sub["subscription_id"]) == []
    # The shared worker over the SAME store, runtime attached.
    runtime = _runtime_setup(store, tasks)
    worker_service = MonitorService(
        store, tasks, collector=FakeCollector([]), runtime=runtime,
        notifier=notifier, now_fn=clock,
    )
    worker = MonitorWorker(worker_service)
    summary = worker.run_once()
    assert summary["enqueued"] == []  # next slot is 02:00, nothing due
    assert summary["observations"] == []
    assert len(summary["follow_ups"]) == 1
    assert summary["follow_ups"][0]["outcome"] == "notified"
    event = service.list_events(sub["subscription_id"])[0]
    assert event["status"] == "notified"
    assert event["investigation_id"]
    follow_up = tasks.get_task(event["follow_up_task_id"])
    assert follow_up["state"] == "completed"
    assert len(service.list_notifications(sub["subscription_id"])) == 1


# -- single owner: API and Telegram are clients, not loop owners -------------

def test_api_monitor_service_has_no_runtime_and_never_runs_the_loop(tmp_path):
    config = _test_config(tmp_path)
    app = create_app(store=MemoryStore(), config=config)
    monitor = app.state.monitor_service
    assert monitor.runtime is None
    assert monitor.collector is not None  # baselines still collected
    # The app exposes the monitor for CRUD (subscription create
    # via the public routes needs the collector), but the loop
    # never runs in-process: no tick method is wired anywhere.
    with TestClient(app) as client:
        health = client.get("/health")
    assert health.status_code == 200


def test_telegram_worker_monitor_service_has_no_runtime():
    store = MemoryStore()
    tasks = TaskService(store)
    service = MonitorService(store, tasks, collector=FakeCollector([]))
    assert service.runtime is None
    worker = TelegramWorker(
        bot_api=None, backend=None, store=store,
        frontend_origin="https://tailproof.example",
        monitor_service=service,
    )
    assert worker._monitor is service
    assert worker._monitor.runtime is None


def test_only_the_shared_worker_calls_the_observation_loop():
    """Regression pin for G55-A: exactly one production module
    owns the loop. The service module defines the methods; the
    worker module is the only other caller."""
    repo_root = Path(__file__).resolve().parents[2]
    callers = {"run_due", "run_next_observation", "process_pending_follow_ups"}
    for path in sorted((repo_root / "backend").rglob("*.py")):
        text = path.read_text()
        for name in callers:
            if f"{name}(" not in text:
                continue
            rel = str(path.relative_to(repo_root))
            assert rel in (
                "backend/monitor_service.py",  # definitions + internal calls
                "backend/monitor_worker.py",  # the single loop owner
            ), f"{name}() is called from {rel}: the loop must have one owner"


def test_api_and_worker_share_monitoring_state():
    """A subscription created through the API's CRUD-only service
    is visible to — and processed by — the worker over the same
    store, and vice versa."""
    store = MemoryStore()
    clock = Clock()
    tasks = TaskService(store, now_fn=clock)
    # One collector shared by both services, as in production
    # both go through the same engine starter.
    collector = FakeCollector([
        _collected(_full_report()),
        _collected(
            _report(liquidity="200"),
            observed_at="2026-12-05T01:00:00Z",
        ),
    ])
    api_service = MonitorService(
        store, tasks, collector=collector, now_fn=clock,
    )
    assert api_service.runtime is None
    sub = api_service.create_subscription(OWNER, MINT, conditions=CONDITIONS)
    runtime = _runtime_setup(store, tasks)
    worker_service = MonitorService(
        store, tasks, collector=collector, runtime=runtime,
        notifier=FakeNotifier(), now_fn=clock,
    )
    # The worker sees the API-created subscription (shared store).
    assert worker_service.get_subscription(
        sub["subscription_id"]
    )["subscription_id"] == sub["subscription_id"]
    clock.now = "2026-12-05T01:00:00Z"
    worker = MonitorWorker(worker_service)
    summary = worker.run_once()
    assert summary["observations"][0]["events_detected"] == 1
    # ... and the API service sees the worker's event + notification.
    assert len(api_service.list_events(sub["subscription_id"])) == 1
    assert len(api_service.list_notifications(sub["subscription_id"])) == 1


# -- run_forever / main ---------------------------------------------------------

def test_run_forever_is_bounded_and_survives_a_failing_tick():
    _, _, service, _, worker = _crossing_service()
    _create(service)
    calls = {"n": 0}
    real_run_due = service.run_due

    def flaky_run_due(*, now=None):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("boom")
        return real_run_due(now=now)

    service.run_due = flaky_run_due
    seen: list[tuple] = []
    ticks = worker.run_forever(
        poll_interval_s=0, stop_after=3, on_tick=lambda n, s: seen.append((n, s)),
    )
    assert ticks == 3
    assert [n for n, _ in seen] == [1, 2, 3]
    assert seen[1][1] is None  # the failing tick reports no summary
    assert seen[2][1] is not None  # the loop recovered on tick 3


def test_main_refuses_to_start_when_backend_unreachable(monkeypatch):
    # Production waits indefinitely with capped backoff; the
    # finite attempt bound is the test seam that lets this test
    # observe the refusal path without hanging.
    monkeypatch.setenv("TAILPROOF_API_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="not reachable"):
        worker_main(_health_max_attempts=2, _sleep_fn=lambda s: None)


def test_build_monitor_worker_uses_in_app_delivery_without_a_token():
    worker, backend = build_monitor_worker(
        store=MemoryStore(), api_base="http://127.0.0.1:9",
        telegram_token=None,
    )
    assert worker.service.runtime is not None
    assert worker.service.collector is not None
    from backend.monitor_service import PersistOnlyNotifier

    assert isinstance(worker.service.notifier, PersistOnlyNotifier)
