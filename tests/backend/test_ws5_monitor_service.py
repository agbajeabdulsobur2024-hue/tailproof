"""WS5 monitor service tests: subscriptions, the durable tick,
observation processing, deterministic events, event-triggered
agent follow-up and evidence-backed notification (agent spec
§10, §17 E34–E45). Deterministic fixtures/mocks only; zero live
CoinGecko calls. Acceptance IDs covered here: 34, 35, 36, 37,
38, 39, 40, 41, 42, 43, 44, 45 (+ restart survival, claim
isolation, collector failure modes).
"""

import pytest

from backend.agent_service import build_runtime
from backend.monitoring import (
    MAX_CONSECUTIVE_FAILED_OBSERVATIONS,
    MonitoringValidationError,
    extract_observation,
    failed_observation,
)
from backend.monitor_service import (
    EngineObservationCollector,
    MonitorService,
    TelegramNotifier,
)
from backend.store import MemoryStore
from backend.task_service import TaskService

MINT = "So11111111111111111111111111111111111111112"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
POOL2 = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"
WINDOW_FROM = "2026-12-01T00:00"
WINDOW_TO = "2026-12-02T00:00:00Z"
OWNER = "web:test-user"
CONDITIONS = [{"type": "liquidity_change_pct", "threshold_pct": 50}]


def _report(*, price="1.5", volume="1000", trades=42,
            liquidity="500", classification="EXACT", pools=None):
    pools = pools if pools is not None else [POOL]
    return {
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
        "identity": {
            "name": "Wrapped SOL", "symbol": "SOL", "decimals": 9,
            "confidence": "HIGH",
            "pools": [
                {"address": p, "program": "Raydium", "name": "SOL/USDC"}
                for p in pools
            ],
        },
        "market": [
            {
                "pool": p, "trade_count": trades,
                "volume_usd": volume, "volume_complete": True,
                "from_iso": WINDOW_FROM, "to_iso": WINDOW_TO,
                "current_price_usd": price,
                "current_fdv_usd": "1500000",
                "current_reserve_in_usd": "900",
            }
            for p in pools
        ],
        "liquidity_observations": [
            {
                "pool": p, "boundary_liquidity_usd": liquidity,
                "boundary_tx_hash": TX, "classification": classification,
                "evidence_refs": ["ev1.json"],
            }
            for p in pools
        ],
    }


def _full_report():
    return _report()


def _observation(report, *, subscription_id="sub-1",
                  observed_at="2026-12-05T00:00:00Z"):
    return extract_observation(
        report, subscription_id=subscription_id, owner=OWNER,
        investigation_id="inv-1", observed_at=observed_at,
    )


def _collected(report, *, observed_at="2026-12-05T00:00:00Z"):
    return {
        "status": "collected",
        "observation": _observation(
            report, observed_at=observed_at,
        ),
    }


def _failed(error="provider down"):
    return {
        "status": "failed",
        "observation": failed_observation(
            subscription_id="sub-1", owner=OWNER, mint=MINT, error=error,
        ),
        "error": error,
    }


class FakeCollector:
    """Scripted observations, in order."""

    def __init__(self, results):
        self.results = list(results)
        self.calls: list[str] = []

    def collect(self, subscription):
        self.calls.append(subscription["subscription_id"])
        assert self.results, "FakeCollector ran out of scripted results"
        result = self.results.pop(0)
        return result(subscription) if callable(result) else result


class FakeNotifier:
    """Records deliveries; optionally fails them."""

    def __init__(self, fail=False):
        self.deliveries: list[tuple] = []
        self.fail = fail

    def deliver(self, subscription, event, alert_record):
        self.deliveries.append((subscription, event, alert_record))
        if self.fail:
            return [{
                "channel": "telegram", "delivered": False,
                "detail": "bot down",
            }]
        return [{
            "channel": "telegram", "delivered": True,
            "detail": "sent to chat 123",
        }]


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
                 fail=False):
        self._store = store
        self.report = report
        self.complete_after_reads = complete_after_reads
        self.fail = fail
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
                record["evidence_entries"] = [
                    {"filename": "ev1.json", "sha256": "abc"}
                ]
            self._store.save_investigation(record)
            return dict(record)
        return record


class Clock:
    """Mutable ISO clock for the service and the task service."""

    def __init__(self, now="2026-12-05T00:00:00Z"):
        self.now = now

    def __call__(self):
        return self.now


def _services(*, collector=None, runtime=None, notifier=None,
              clock=None):
    store = MemoryStore()
    clock = clock or Clock()
    tasks = TaskService(store, now_fn=clock)
    service = MonitorService(
        store, tasks, collector=collector, runtime=runtime,
        notifier=notifier, now_fn=clock,
    )
    return store, tasks, service, clock


def _create(service, *, collector_results=None, **kwargs):
    kwargs.setdefault("conditions", CONDITIONS)
    return service.create_subscription(OWNER, MINT, **kwargs)


# -- subscription creation / baseline (E34/E35) ------------------------------

def test_create_subscription_establishes_a_complete_baseline():
    _, _, service, _ = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    sub = _create(service)
    assert sub["state"] == "active"
    assert sub["baseline_status"] == "complete"
    assert sub["baseline_missing"] == []
    assert sub["baseline_observation_id"]
    assert sub["last_successful_at"] == "2026-12-05T00:00:00Z"
    assert sub["next_observation_at"] == "2026-12-05T01:00:00Z"
    baseline = service.store.get_monitor_observation(
        sub["baseline_observation_id"]
    )
    assert baseline["liquidity"][POOL]["boundary_liquidity_usd"] == "500"


def test_partial_baseline_is_disclosed_not_hidden():
    _, _, service, _ = _services(
        collector=FakeCollector([_collected(_report(pools=[POOL]))])
    )
    # Baseline with a missing liquidity observation: build the
    # partial observation directly from a report without it.
    report = _report()
    report["liquidity_observations"] = []
    service.collector = FakeCollector([_collected(report)])
    sub = _create(service)
    assert sub["state"] == "active"
    assert sub["baseline_status"] == "partial"
    assert any("liquidity observation missing" in m
               for m in sub["baseline_missing"])


def test_missing_baseline_pauses_and_resume_recollects():
    collector = FakeCollector([_failed(), _collected(_full_report())])
    _, _, service, _ = _services(collector=collector)
    sub = _create(service)
    assert sub["state"] == "paused"
    assert sub["pause_reason"] == "baseline_unavailable"
    assert sub["baseline_status"] == "missing"
    resumed = service.resume_subscription(sub["subscription_id"])
    assert resumed["state"] == "active"
    assert resumed["baseline_status"] == "complete"
    assert len(collector.calls) == 2


def test_create_rejects_invalid_mint_conditions_and_cadence():
    _, _, service, _ = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    with pytest.raises(ValueError):
        service.create_subscription(OWNER, "not-a-mint",
                                    conditions=CONDITIONS)
    with pytest.raises(MonitoringValidationError):
        service.create_subscription(
            OWNER, MINT, conditions=[{"type": "signal_a"}]
        )
    with pytest.raises(MonitoringValidationError):
        service.create_subscription(OWNER, MINT, conditions=[])
    with pytest.raises(MonitoringValidationError):
        service.create_subscription(
            OWNER, MINT, conditions=CONDITIONS, cadence_seconds=60
        )
    with pytest.raises(MonitoringValidationError):
        service.create_subscription(
            OWNER, MINT, conditions=CONDITIONS,
            timezone_name="Not/AZone",
        )


def test_create_requires_a_collector_for_the_baseline():
    _, _, service, _ = _services(collector=None)
    with pytest.raises(MonitoringValidationError):
        service.create_subscription(OWNER, MINT, conditions=CONDITIONS)


# -- the durable tick (E36) ---------------------------------------------------

def test_run_due_enqueues_one_observation_task_per_due_subscription():
    _, _, service, clock = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    sub = _create(service)
    assert service.run_due()["enqueued"] == []
    clock.now = "2026-12-05T01:00:00Z"
    tick = service.run_due()
    assert len(tick["enqueued"]) == 1
    task = service.tasks.get_task(tick["enqueued"][0])
    assert task["subject"]["kind"] == "monitor_observation"
    assert task["subject"]["subscription_id"] == sub["subscription_id"]
    assert task["state"] == "queued"
    refreshed = service.get_subscription(sub["subscription_id"])
    assert refreshed["next_observation_at"] == "2026-12-05T02:00:00Z"
    # A repeated tick at the same instant enqueues nothing new.
    assert service.run_due()["enqueued"] == []


def test_run_due_survives_worker_restart_without_duplication():
    store, tasks, service, clock = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    sub = _create(service)
    clock.now = "2026-12-05T01:00:00Z"
    first = service.run_due()
    # A new service instance over the same store (a worker
    # restart) sees the same rows: the slot already advanced,
    # so the second tick enqueues nothing.
    restarted = MonitorService(
        store, tasks, collector=service.collector, now_fn=clock,
    )
    assert restarted.run_due()["enqueued"] == []
    assert len(store.list_tasks(limit=100)) == 1
    assert store.list_tasks(limit=100)[0]["task_id"] == first["enqueued"][0]
    assert restarted.get_subscription(
        sub["subscription_id"]
    )["next_observation_at"] == "2026-12-05T02:00:00Z"


def test_run_due_reanchors_when_far_behind_instead_of_flooding():
    _, _, service, clock = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    sub = _create(service)
    clock.now = "2026-12-06T00:00:00Z"  # 23 hours later
    tick = service.run_due()
    assert len(tick["enqueued"]) == 1
    refreshed = service.get_subscription(sub["subscription_id"])
    assert refreshed["next_observation_at"] == "2026-12-06T01:00:00Z"


def test_run_due_expires_due_subscriptions():
    _, _, service, clock = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    sub = _create(
        service, expires_at="2026-12-05T00:30:00Z",
    )
    clock.now = "2026-12-05T01:00:00Z"
    tick = service.run_due()
    assert tick["enqueued"] == []
    assert tick["expired"] == [sub["subscription_id"]]
    assert service.get_subscription(
        sub["subscription_id"]
    )["state"] == "expired"


# -- observation processing: no event -----------------------------------------

def test_observation_with_no_change_completes_quietly():
    _, _, service, clock = _services(
        collector=FakeCollector([
            _collected(_full_report()),
            _collected(
                _full_report(), observed_at="2026-12-05T01:00:00Z",
            ),
        ])
    )
    sub = _create(service)
    clock.now = "2026-12-05T01:00:00Z"
    service.run_due()
    outcome = service.run_next_observation("worker-1")
    assert outcome["outcome"] == "observed"
    assert outcome["events_detected"] == 0
    assert outcome["task_state"] == "completed"
    assert service.run_next_observation("worker-1") is None
    refreshed = service.get_subscription(sub["subscription_id"])
    assert refreshed["last_successful_at"] == "2026-12-05T01:00:00Z"
    assert len(service.list_observations(sub["subscription_id"])) == 2


def test_observation_task_does_not_steal_agent_tasks():
    from backend.agent_service import submit_objective

    store, tasks, service, clock = _services(
        collector=FakeCollector([
            _collected(_full_report()),
            _collected(
                _full_report(), observed_at="2026-12-05T01:00:00Z",
            ),
        ])
    )
    sub = _create(service)
    agent_task = submit_objective(
        tasks, f"Investigate {MINT}", owner=OWNER,
    )
    clock.now = "2026-12-05T01:00:00Z"
    service.run_due()
    outcome = service.run_next_observation("worker-1")
    assert outcome["outcome"] == "observed"
    # The agent task is untouched and still queued.
    assert tasks.get_task(agent_task["task_id"])["state"] == "queued"


# -- failed observations (E42) ------------------------------------------------

def test_failed_observation_is_a_gap_not_a_change():
    _, _, service, clock = _services(
        collector=FakeCollector([
            _collected(_full_report()),
            _failed("coingecko timeout"),
        ])
    )
    sub = _create(service)
    clock.now = "2026-12-05T01:00:00Z"
    service.run_due()
    outcome = service.run_next_observation("worker-1")
    assert outcome["outcome"] == "observation_failed"
    assert outcome["task_state"] == "completed"
    assert service.list_events(sub["subscription_id"]) == []
    refreshed = service.get_subscription(sub["subscription_id"])
    assert refreshed["consecutive_failures"] == 1
    # last_successful_at still points at the baseline, not the gap.
    assert refreshed["last_successful_at"] == "2026-12-05T00:00:00Z"
    observations = service.list_observations(sub["subscription_id"])
    assert observations[0]["status"] == "failed"
    assert observations[0]["market"] == {}


def test_repeated_failures_auto_pause_the_monitor():
    _, _, service, clock = _services(
        collector=FakeCollector(
            [_collected(_full_report())]
            + [_failed("provider down")] * MAX_CONSECUTIVE_FAILED_OBSERVATIONS
        )
    )
    sub = _create(service)
    for hour in (1, 2, 3):
        clock.now = f"2026-12-05T{hour:02d}:00:00Z"
        service.run_due()
        service.run_next_observation("worker-1")
    refreshed = service.get_subscription(sub["subscription_id"])
    assert refreshed["state"] == "paused"
    assert "provider_unavailable" in refreshed["pause_reason"]
    # No further scheduled work while paused.
    clock.now = "2026-12-05T04:00:00Z"
    assert service.run_due()["enqueued"] == []


# -- events, follow-up, notification (E37–E41, E43, E45) ----------------------

def _runtime_setup(store, tasks, *, report=None):
    """A real WS2 runtime over the store with a fake starter
    whose investigation completes with the fixture report."""
    polling = PollingStore(store, report or _full_report())
    starter = FakeStarter(polling)
    runtime = build_runtime(tasks, polling, starter, sleep_fn=lambda s: None)
    return runtime, polling


def _make_due(service, subscription_id, when):
    """Move a subscription's next slot to ``when`` (test-only
    scheduling control)."""
    sub = service.get_subscription(subscription_id)
    sub["next_observation_at"] = when
    service.store.save_monitor_subscription(sub)


def _event_flow(*, conditions=None, baseline=None, current=None,
                notifier=None, clock_now="2026-12-05T01:00:00Z"):
    """Drive one threshold crossing end to end and return the
    service, subscription and event."""
    conditions = conditions if conditions is not None else CONDITIONS
    baseline = baseline if baseline is not None else _full_report()
    current = current if current is not None else _report(liquidity="200")
    store = MemoryStore()
    clock = Clock()
    tasks = TaskService(store, now_fn=clock)
    collector = FakeCollector([
        _collected(baseline),
        _collected(current, observed_at="2026-12-05T01:00:00Z"),
    ])
    runtime, _ = _runtime_setup(store, tasks)
    service = MonitorService(
        store, tasks, collector=collector, runtime=runtime,
        notifier=notifier or FakeNotifier(), now_fn=clock,
    )
    sub = service.create_subscription(
        OWNER, MINT, conditions=conditions,
    )
    clock.now = clock_now
    service.run_due()
    outcome = service.run_next_observation("worker-1")
    events = service.list_events(sub["subscription_id"])
    return service, sub, outcome, events


def test_threshold_crossing_creates_event_followup_and_notification():
    service, sub, outcome, events = _event_flow()
    assert outcome["outcome"] == "observed"
    assert outcome["events_detected"] == 1
    assert len(events) == 1
    event = events[0]
    # E38: the event references baseline + current evidence.
    assert event["baseline_observation_id"]
    assert event["current_observation_id"]
    assert event["baseline_observation_id"] != event["current_observation_id"]
    assert event["baseline_value"] == "500"
    assert event["current_value"] == "200"
    assert event["delta"] == "-300"
    # E40/E41: one follow-up investigation ran without a user
    # prompt, and it reported evidence.
    assert event["follow_up_task_id"]
    follow_up = service.tasks.get_task(event["follow_up_task_id"])
    assert follow_up["state"] == "completed"
    assert follow_up["result"]["investigation_id"]
    assert event["investigation_id"]
    assert event["status"] == "notified"
    # E45: the notification delivery is persisted.
    notifications = service.list_notifications(sub["subscription_id"])
    assert len(notifications) == 1
    assert notifications[0]["status"] == "sent"
    assert notifications[0]["event_id"] == event["event_id"]
    assert notifications[0]["attempts"] == 1
    assert notifications[0]["delivered_at"]
    assert "500" in notifications[0]["alert_record"]["detail"]
    assert "200" in notifications[0]["alert_record"]["detail"]
    assert service.get_subscription(
        sub["subscription_id"]
    )["last_notification_id"] == notifications[0]["notification_id"]


def test_follow_up_notification_carries_the_follow_up_conclusion():
    # R5 (M3): the alert record carries the follow-up
    # investigation's L1 conclusion — read from the stored
    # follow-up record (derived with the same builder the API uses
    # when the record predates the conclusion) — and the rendered
    # alert leads with it.
    from backend.telegram.formatter import format_alert

    service, sub, outcome, events = _event_flow()
    assert len(events) == 1
    assert events[0]["investigation_id"]
    notifications = service.list_notifications(sub["subscription_id"])
    assert len(notifications) == 1
    alert = notifications[0]["alert_record"]
    follow_up = alert.get("follow_up_conclusion")
    assert follow_up is not None
    assert follow_up["assessment"] == "Inconclusive"
    assert follow_up["stance"] == (
        "insufficient information to make a reliable assessment"
    )
    text = format_alert(alert, "https://x.test")
    assert (
        "What Tailproof found next: Inconclusive — insufficient "
        "information to make a reliable assessment" in text
    )
    assert text.index("What Tailproof found next") < text.index("500")


def test_duplicate_event_is_deduplicated():
    service, sub, outcome, events = _event_flow()
    assert len(events) == 1
    # The same change observed again (same delta vs the fixed
    # baseline) is the same event, not a second one — and no
    # second notification is sent.
    service.collector = FakeCollector([
        _collected(_report(liquidity="200"),
                   observed_at="2026-12-05T02:00:00Z"),
    ])
    service._now_fn = lambda: "2026-12-05T02:00:00Z"
    service.tasks._now_fn = lambda: "2026-12-05T02:00:00Z"
    _make_due(service, sub["subscription_id"], "2026-12-05T02:00:00Z")
    service.run_due()
    outcome = service.run_next_observation("worker-1")
    assert outcome["events_detected"] == 1
    assert service.list_events(sub["subscription_id"]) == events
    assert len(service.list_notifications(sub["subscription_id"])) == 1
    assert len(service.notifier.deliveries) == 1


def test_cooldown_prevents_repeated_alert_spam():
    service, sub, _, events = _event_flow()
    assert len(events) == 1
    # A further move (a different delta, so a new event) inside
    # the one-hour cooldown is recorded but not investigated or
    # notified.
    service.collector = FakeCollector([
        _collected(_report(liquidity="100"),
                   observed_at="2026-12-05T01:30:00Z"),
    ])
    service._now_fn = lambda: "2026-12-05T01:30:00Z"
    service.tasks._now_fn = lambda: "2026-12-05T01:30:00Z"
    _make_due(service, sub["subscription_id"], "2026-12-05T01:30:00Z")
    service.run_due()
    outcome = service.run_next_observation("worker-1")
    assert outcome["events_detected"] == 1
    all_events = service.list_events(sub["subscription_id"])
    assert len(all_events) == 2
    second = next(
        e for e in all_events if e["event_id"] != events[0]["event_id"]
    )
    assert second["status"] == "cooldown_suppressed"
    assert second["follow_up_task_id"] is None
    assert len(service.list_notifications(sub["subscription_id"])) == 1
    # After the cooldown passes, a new event notifies again.
    service.collector = FakeCollector([
        _collected(_report(liquidity="50"),
                   observed_at="2026-12-05T02:30:00Z"),
    ])
    service._now_fn = lambda: "2026-12-05T02:30:00Z"
    service.tasks._now_fn = lambda: "2026-12-05T02:30:00Z"
    _make_due(service, sub["subscription_id"], "2026-12-05T02:30:00Z")
    service.run_due()
    service.run_next_observation("worker-1")
    assert len(service.list_notifications(sub["subscription_id"])) == 2


def test_no_runtime_leaves_event_awaiting_investigation():
    store = MemoryStore()
    clock = Clock()
    tasks = TaskService(store, now_fn=clock)
    collector = FakeCollector([
        _collected(_full_report()),
        _collected(_report(liquidity="200"),
                   observed_at="2026-12-05T01:00:00Z"),
    ])
    service = MonitorService(
        store, tasks, collector=collector, runtime=None,
        notifier=FakeNotifier(), now_fn=clock,
    )
    sub = service.create_subscription(OWNER, MINT, conditions=CONDITIONS)
    clock.now = "2026-12-05T01:00:00Z"
    service.run_due()
    service.run_next_observation("worker-1")
    events = service.list_events(sub["subscription_id"])
    assert len(events) == 1
    assert events[0]["status"] == "awaiting_investigation"
    assert events[0]["follow_up_task_id"]
    assert service.list_notifications(sub["subscription_id"]) == []
    # Wiring a runtime later picks the deferred follow-up up.
    runtime, _ = _runtime_setup(store, tasks)
    service.runtime = runtime
    outcomes = service.process_pending_follow_ups("worker-1")
    assert len(outcomes) == 1
    assert outcomes[0]["outcome"] == "notified"
    assert service.list_events(sub["subscription_id"])[0]["status"] == "notified"


def test_notification_failure_is_persisted_and_retry_safe():
    notifier = FakeNotifier(fail=True)
    service, sub, _, events = _event_flow(notifier=notifier)
    assert len(events) == 1
    notifications = service.list_notifications(sub["subscription_id"])
    assert len(notifications) == 1
    assert notifications[0]["status"] == "failed"
    assert notifications[0]["attempts"] == 1
    assert "bot down" in (notifications[0]["last_error"] or "")
    assert events[0]["status"] == "notification_failed"
    # Fix the channel and retry: delivered exactly once more.
    notifier.fail = False
    outcomes = service.retry_pending_notifications()
    assert len(outcomes) == 1
    assert outcomes[0]["outcome"] == "notified"
    retried = service.list_notifications(sub["subscription_id"])
    assert len(retried) == 1
    assert retried[0]["status"] == "sent"
    assert retried[0]["attempts"] == 2
    assert len(notifier.deliveries) == 2
    # A further retry does not re-send.
    assert service.retry_pending_notifications() == []
    assert len(notifier.deliveries) == 2


# -- lifecycle (E44) ------------------------------------------------------------

def test_pause_and_cancel_prevent_future_scheduled_work():
    _, _, service, clock = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    sub = _create(service)
    service.pause_subscription(sub["subscription_id"])
    clock.now = "2026-12-05T01:00:00Z"
    assert service.run_due()["enqueued"] == []
    resumed = service.resume_subscription(sub["subscription_id"])
    assert resumed["state"] == "active"
    # Resume re-anchors the schedule to now + cadence.
    assert resumed["next_observation_at"] == "2026-12-05T02:00:00Z"
    clock.now = "2026-12-05T02:00:00Z"
    assert service.run_due()["enqueued"]
    service.cancel_subscription(sub["subscription_id"])
    clock.now = "2026-12-05T03:00:00Z"
    assert service.run_due()["enqueued"] == []
    with pytest.raises(MonitoringValidationError):
        service.resume_subscription(sub["subscription_id"])
    with pytest.raises(MonitoringValidationError):
        service.cancel_subscription(sub["subscription_id"])
    with pytest.raises(MonitoringValidationError):
        service.pause_subscription(sub["subscription_id"])


def test_enqueued_observation_for_paused_subscription_is_skipped():
    _, _, service, clock = _services(
        collector=FakeCollector([
            _collected(_full_report()),
            _collected(
                _full_report(), observed_at="2026-12-05T01:00:00Z",
            ),
        ])
    )
    sub = _create(service)
    clock.now = "2026-12-05T01:00:00Z"
    service.run_due()
    service.pause_subscription(sub["subscription_id"])
    outcome = service.run_next_observation("worker-1")
    assert outcome["outcome"] == "skipped"
    assert outcome["task_state"] == "completed"
    assert service.list_observations(sub["subscription_id"]) == [
        service.store.get_monitor_observation(
            sub["baseline_observation_id"]
        )
    ]


def test_monitor_stats_reports_counts():
    _, _, service, clock = _services(
        collector=FakeCollector([_collected(_full_report())])
    )
    sub = _create(service)
    stats = service.monitor_stats()
    assert stats["subscriptions"] == {"active": 1}
    assert stats["due_observations"] == 0
    clock.now = "2026-12-05T01:00:00Z"
    stats = service.monitor_stats()
    assert stats["due_observations"] == 1
    service.cancel_subscription(sub["subscription_id"])
    assert service.monitor_stats()["subscriptions"] == {"cancelled": 1}


# -- collector + notifier units -------------------------------------------------

def test_engine_collector_collects_from_a_completed_investigation():
    store = MemoryStore()
    polling = PollingStore(store, _full_report())
    starter = FakeStarter(polling)
    collector = EngineObservationCollector(
        starter, polling, sleep_fn=lambda s: None,
    )
    sub = {
        "subscription_id": "sub-1", "owner": OWNER, "mint": MINT,
        "pool": None,
    }
    result = collector.collect(sub)
    assert result["status"] == "collected"
    assert result["observation"]["liquidity"][POOL][
        "boundary_liquidity_usd"] == "500"
    assert starter.calls == [MINT]


def test_engine_collector_failure_is_a_gap():
    store = MemoryStore()
    polling = PollingStore(store, _full_report(), fail=True)
    starter = FakeStarter(polling)
    collector = EngineObservationCollector(
        starter, polling, sleep_fn=lambda s: None,
    )
    sub = {
        "subscription_id": "sub-1", "owner": OWNER, "mint": MINT,
        "pool": None,
    }
    result = collector.collect(sub)
    assert result["status"] == "failed"
    assert result["observation"]["status"] == "failed"
    assert result["observation"]["market"] == {}
    assert "engine blew up" in result["error"]


def test_engine_collector_start_failure_is_a_gap():
    store = MemoryStore()

    def _boom(mint, pool=None):
        raise RuntimeError("starter unavailable")

    collector = EngineObservationCollector(
        _boom, store, sleep_fn=lambda s: None,
    )
    sub = {
        "subscription_id": "sub-1", "owner": OWNER, "mint": MINT,
        "pool": None,
    }
    result = collector.collect(sub)
    assert result["status"] == "failed"
    assert result["observation"]["status"] == "failed"


def test_telegram_notifier_uses_the_existing_send_alert_seam():
    from backend.telegram.formatter import format_alert

    sent = []

    class _FakeBot:
        def send_message(self, chat_id, text, **kwargs):
            sent.append((chat_id, text))

    notifier = TelegramNotifier(_FakeBot(), frontend_origin="https://x.test")
    sub = {"notify_channels": {"telegram_chat_id": 123}}
    event = {
        "event_type": "liquidity_change", "mint": MINT,
        "baseline_observation_id": "b",
        "current_observation_id": "c",
        "detected_at": "2026-12-05T01:00:00Z",
        "severity_inputs": {},
    }
    from backend.monitoring import compose_notification

    alert = compose_notification(event)
    assert format_alert(alert, "https://x.test").startswith(
        "Tailproof alert"
    )
    results = notifier.deliver(sub, event, alert)
    assert results[0]["delivered"] is True
    assert sent[0][0] == 123
    assert "Tailproof alert" in sent[0][1]
    # No chat configured: no external delivery attempted.
    assert notifier.deliver({"notify_channels": {}}, event, alert) == []
    # A failing bot is reported, never raised.
    class _FailingBot:
        def send_message(self, chat_id, text, **kwargs):
            raise RuntimeError("telegram down")

    failing = TelegramNotifier(_FailingBot())
    results = failing.deliver(sub, event, alert)
    assert results[0]["delivered"] is False

# -- D-WS5V-1: cooldown scan beyond the newest 100 events --------------
#
# The old _last_notified_at listed the newest 100 events and
# filtered in Python: a notification older than the 100 newest
# events of other types was missed and the type re-notified
# inside its cooldown. The check now asks the store for the
# last notification of (subscription, type) directly.


def _seed_decoy_events(store, subscription_id, *, count=105):
    """Newer events of OTHER types, pushing an older notified
    event outside the newest-100 page."""
    import uuid

    for i in range(count):
        store.save_monitor_event({
            "event_id": uuid.uuid4().hex,
            "subscription_id": subscription_id,
            "owner": OWNER,
            "mint": MINT,
            "event_type": "new_pool",
            "scope": f"pool-{i}",
            "dedup_key": f"sub-1:new_pool:pool-{i}:v1:x",
            "detected_at": "2026-12-05T01:01:00Z",
            "status": "detected",
        })


def test_cooldown_scan_finds_notification_beyond_newest_100_dws5v1():
    service, sub, _, events = _event_flow()
    assert len(events) == 1
    assert events[0]["notified_at"] == "2026-12-05T01:00:00Z"
    _seed_decoy_events(service.store, sub["subscription_id"])
    # 106 events now; the notified liquidity event is outside
    # the newest 100. The targeted query must still find it.
    assert len(
        service.store.list_monitor_events(
            sub["subscription_id"], limit=10000,
        )
    ) == 106
    assert service._last_notified_at(
        sub["subscription_id"], "liquidity_change",
    ) == "2026-12-05T01:00:00Z"
    assert service._last_notified_at(
        sub["subscription_id"], "new_pool",
    ) is None


def test_cooldown_still_suppresses_beyond_newest_100_dws5v1():
    service, sub, _, events = _event_flow()
    _seed_decoy_events(service.store, sub["subscription_id"])
    # A further move (different delta, so a new event) inside
    # the one-hour cooldown of the 01:00 notification — with
    # 105 newer events of other types in between.
    service.collector = FakeCollector([
        _collected(_report(liquidity="100"),
                   observed_at="2026-12-05T01:30:00Z"),
    ])
    service._now_fn = lambda: "2026-12-05T01:30:00Z"
    service.tasks._now_fn = lambda: "2026-12-05T01:30:00Z"
    _make_due(service, sub["subscription_id"], "2026-12-05T01:30:00Z")
    service.run_due()
    outcome = service.run_next_observation("worker-1")
    assert outcome["events_detected"] == 1
    all_events = service.list_events(sub["subscription_id"])
    second = next(
        e for e in all_events if e["event_id"] != events[0]["event_id"]
        and e["event_type"] == "liquidity_change"
    )
    assert second["status"] == "cooldown_suppressed"
    assert second["follow_up_task_id"] is None
    assert len(service.list_notifications(sub["subscription_id"])) == 1


# -- D-WS5V-2: dedup race ----------------------------------------------
#
# Two concurrent deliveries of the same change (same dedup_key,
# different event_ids) must store ONE event, run ONE follow-up
# task and send ONE notification. The store enforces it (UNIQUE
# index on Postgres, lock + dedup-aware save in memory); the
# service reports the loser as a duplicate.


def test_concurrent_duplicate_deliveries_create_one_task_dws5v2():
    import threading

    from backend.monitoring import detect_events

    store = MemoryStore()
    clock = Clock()
    tasks = TaskService(store, now_fn=clock)
    collector = FakeCollector([
        _collected(_full_report()),
    ])
    service = MonitorService(
        store, tasks, collector=collector, runtime=None,
        notifier=FakeNotifier(), now_fn=clock,
    )
    sub = service.create_subscription(OWNER, MINT, conditions=CONDITIONS)
    baseline = service.store.get_monitor_observation(
        sub["baseline_observation_id"]
    )
    current = _observation(
        _report(liquidity="200"),
        subscription_id=sub["subscription_id"],
        observed_at="2026-12-05T01:00:00Z",
    )
    found, _ = detect_events(
        sub, baseline, current, detected_at="2026-12-05T01:00:00Z",
    )
    assert len(found) == 1
    event = found[0]
    barrier = threading.Barrier(2)
    outcomes: list[dict] = []

    def _deliver(suffix):
        import copy

        mine = copy.deepcopy(event)
        mine["event_id"] = f"{event['event_id']}-{suffix}"
        barrier.wait(timeout=10)
        outcomes.append(
            service._handle_event(sub, current, mine, "worker-1")
        )

    threads = [
        threading.Thread(target=_deliver, args=(suffix,))
        for suffix in ("a", "b")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)
    assert sorted(o["outcome"] for o in outcomes) == [
        "awaiting_investigation", "duplicate",
    ]
    stored = [
        e for e in service.list_events(sub["subscription_id"])
        if e["dedup_key"] == event["dedup_key"]
    ]
    assert len(stored) == 1
    follow_ups = [
        t for t in store.list_tasks(limit=100)
        if (t.get("subject") or {}).get("kind")
        == "monitor_event_investigation"
    ]
    assert len(follow_ups) == 1
    assert follow_ups[0]["task_id"] == stored[0]["follow_up_task_id"]
    assert len(service.list_notifications(sub["subscription_id"])) == 0
