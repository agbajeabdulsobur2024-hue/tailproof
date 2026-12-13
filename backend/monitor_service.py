"""WS5 — autonomous monitoring service (agent spec §10, §16 WS5).

Orchestration over :mod:`backend.store` (subscriptions,
observations, events, notifications), :mod:`backend.task_service`
(the WS1 durable queue) and the WS2 runtime (event-triggered
follow-up investigations). Deterministic detection lives in
:mod:`backend.monitoring`; this module wires it to durable
state, the queue, the runtime and the notifier.

Flow:
- ``create_subscription`` — validate, collect the baseline
  observation, persist the subscription (active only with a
  clear baseline status; a missing baseline leaves the
  subscription paused with the reason recorded).
- ``run_due`` (the tick) — find due active subscriptions and
  enqueue one observation task each via TaskService. All
  scheduling state is in the store, so a worker restart loses
  nothing: the next tick re-reads the same rows (E36).
- ``run_next_observation`` — claim the next due observation
  task (kind-filtered, so agent tasks are never stolen) and
  process it: collect, persist, detect, handle events.
- ``_handle_event`` — persist + dedupe + cooldown, create ONE
  follow-up agent task via the WS1 queue, run it through the
  WS2 runtime when one is wired, then notify evidence-backed.
- Notifications reuse the existing ``format_alert`` /
  ``send_alert`` renderer; delivery is persisted and
  retry-safe (E45).

No routes live here — interface wiring is WS6. No live
CoinGecko calls are made by this module itself: observations
go through the injected collector, which in production is the
budget-gated engine investigation starter.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

from backend.monitoring import (
    DEFAULT_CADENCE_SECONDS,
    DEFAULT_COOLDOWN_SECONDS,
    MAX_CONSECUTIVE_FAILED_OBSERVATIONS,
    MAX_SUBSCRIPTIONS_PER_OWNER,
    MonitoringValidationError,
    baseline_summary,
    compose_notification,
    describe_event,
    detect_events,
    extract_observation,
    failed_observation,
    new_subscription,
)
from backend.task_service import LeaseLostError

logger = logging.getLogger("tailproof.monitoring")

# Follow-up investigation budgets: a bounded token investigation
# of the event context (WS2 defaults apply through
# resolve_budgets; these are ceilings, not targets).
FOLLOW_UP_BUDGETS = {"max_actions": 12, "max_tool_calls": 24}

# The one shared monitoring worker's id (WS7 IDs 61/63). One
# worker process per deployment (backend/monitor_worker.py);
# its heartbeat row in the store is keyed by this id, and
# /health reads it back through worker_health() /
# scheduler_health() below.
DEFAULT_WORKER_ID = "monitor-worker-1"

# Worker-health staleness (WS7 IDs 61/63): a tick is expected
# every poll interval (60 s default); a heartbeat older than
# this is "stale". 180 s = 3x the default interval, so one
# missed tick plus scheduling jitter does not flip the status.
WORKER_HEARTBEAT_STALE_AFTER_S = 180.0

FOLLOW_UP_CRITERIA_NOTE = (
    "Retrieve prior observations and current evidence; "
    "investigate the event context and corroborate where possible; "
    "identify what remains unknown."
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# -- observation collection -------------------------------------------------
#
# A collector turns a subscription into one observation result:
# {"status": "collected", "observation": {...}} or
# {"status": "failed", "observation": <failed_observation>, "error": str}.
# The engine collector below runs a real investigation through
# the injected (budget-gated) starter; tests inject a fake.

class EngineObservationCollector:
    """Collect one observation via an engine investigation.

    ``start_investigation(mint, pool)`` is the app's starter
    (budget-gated in ``backend.main``) — the observation goes
    through the same provider budget/breaker accounting as any
    investigation. The collector polls the stored record until
    terminal (bounded); a failure or timeout is a gap, never a
    zero and never "no change".
    """

    def __init__(self, start_investigation, store, *,
                 poll_interval_s: float = 2.0, max_wait_s: float = 300.0,
                 sleep_fn=None, clock=None) -> None:
        self._start = start_investigation
        self._store = store
        self.poll_interval_s = poll_interval_s
        self.max_wait_s = max_wait_s
        self._sleep = sleep_fn or time.sleep
        self._clock = clock or time.monotonic

    def collect(self, subscription: dict) -> dict:
        mint = subscription["mint"]
        pool = subscription.get("pool")
        try:
            record = self._start(mint, pool)
        except Exception as exc:  # noqa: BLE001 - collection failure is a gap
            return {
                "status": "failed",
                "observation": failed_observation(
                    subscription_id=subscription["subscription_id"],
                    owner=subscription["owner"],
                    mint=mint,
                    error=f"investigation start failed: {exc}",
                ),
                "error": str(exc),
            }
        investigation_id = record["investigation_id"]
        deadline = self._clock() + self.max_wait_s
        while True:
            current = self._store.get_investigation(investigation_id)
            if current is None:
                return {
                    "status": "failed",
                    "observation": failed_observation(
                        subscription_id=subscription["subscription_id"],
                        owner=subscription["owner"],
                        mint=mint,
                        error="investigation record vanished",
                        investigation_id=investigation_id,
                    ),
                    "error": "investigation record vanished",
                }
            status = current.get("status")
            if status == "completed":
                observation = extract_observation(
                    current.get("report") or {},
                    subscription_id=subscription["subscription_id"],
                    owner=subscription["owner"],
                    investigation_id=investigation_id,
                )
                return {"status": "collected", "observation": observation}
            if status == "failed":
                error = current.get("error") or "investigation failed"
                return {
                    "status": "failed",
                    "observation": failed_observation(
                        subscription_id=subscription["subscription_id"],
                        owner=subscription["owner"],
                        mint=mint,
                        error=str(error),
                        investigation_id=investigation_id,
                    ),
                    "error": str(error),
                }
            if self._clock() >= deadline:
                return {
                    "status": "failed",
                    "observation": failed_observation(
                        subscription_id=subscription["subscription_id"],
                        owner=subscription["owner"],
                        mint=mint,
                        error="observation timed out waiting for the "
                              "investigation to finish",
                        investigation_id=investigation_id,
                    ),
                    "error": "observation timed out",
                }
            self._sleep(self.poll_interval_s)


# -- notification -----------------------------------------------------------

class PersistOnlyNotifier:
    """Default notifier: in-app only.

    The notification record itself IS the in-app delivery, so
    this notifier reports no external channels. A Telegram (or
    other) channel is added by passing a notifier that returns
    channel results.
    """

    def deliver(self, subscription: dict, event: dict,
                alert_record: dict) -> list[dict]:
        return []


class TelegramNotifier:
    """Telegram delivery via the existing send_alert seam.

    The chat id comes from the subscription's notify_channels
    (authorised at creation). Failures are reported, never
    raised: the service persists the failure and the
    notification stays retryable.
    """

    def __init__(self, bot_api, *, frontend_origin: str = "") -> None:
        self._bot_api = bot_api
        self._frontend_origin = frontend_origin

    def deliver(self, subscription: dict, event: dict,
                alert_record: dict) -> list[dict]:
        from backend.telegram.worker import send_alert

        chat_id = (subscription.get("notify_channels") or {}).get(
            "telegram_chat_id"
        )
        if chat_id is None:
            return []
        try:
            send_alert(
                self._bot_api, chat_id, alert_record,
                self._frontend_origin,
            )
        except Exception as exc:  # noqa: BLE001 - delivery failure is data
            return [{
                "channel": "telegram",
                "delivered": False,
                "detail": str(exc) or exc.__class__.__name__,
            }]
        return [{
            "channel": "telegram",
            "delivered": True,
            "detail": f"sent to chat {chat_id}",
        }]


# -- service ----------------------------------------------------------------

class MonitorService:
    """Monitoring subscriptions, observations, events and
    notifications over a store + TaskService.

    ``collector`` collects observations (an
    EngineObservationCollector in production; a fake in tests).
    ``runtime`` is the WS2 AgentRuntime: when set, a detected
    event's follow-up investigation runs immediately; when
    unset, the follow-up task stays queued for the agent worker
    (WS6 wiring) and the event waits as
    ``awaiting_investigation``. ``notifier`` delivers external
    channels; in-app delivery is the persisted notification
    record itself. ``now_fn`` injects the clock (tests move
    time without sleeping).
    """

    def __init__(
        self, store, task_service, *, collector=None, runtime=None,
        notifier=None, now_fn=None,
    ) -> None:
        self.store = store
        self.tasks = task_service
        self.collector = collector
        self.runtime = runtime
        self.notifier = notifier or PersistOnlyNotifier()
        self._now_fn = now_fn or _now_iso

    def _now(self) -> str:
        return self._now_fn()

    # -- subscriptions --------------------------------------------------------

    def create_subscription(
        self, owner: str, mint: str, *, pool: str | None = None,
        objective: str = "", conditions=None,
        cadence_seconds: int | None = None,
        timezone_name: str = "UTC",
        cooldown_seconds: int | None = None,
        notify_channels: dict | None = None,
        expires_at: str | None = None,
        baseline_observation: dict | None = None,
        async_baseline: bool = False,
    ) -> dict:
        """Create a subscription and establish its baseline (§10.3).

        The mint is validated as a Solana address. The baseline
        is collected through the collector (or taken from
        ``baseline_observation`` when explicitly supplied, e.g.
        by tests seeding a fixture). The subscription activates
        only with a clear baseline status: ``complete`` or
        ``partial`` (gaps disclosed on the record); a missing
        baseline leaves it ``paused`` with the reason recorded,
        and resume re-attempts collection. Returns the
        subscription record.
        """
        from tailproof.service import validate_mint_address

        mint = validate_mint_address(mint)
        active = [
            s for s in self.store.list_monitor_subscriptions(
                owner=owner, limit=10000,
            )
            if s.get("state") in ("active", "paused")
        ]
        if len(active) >= MAX_SUBSCRIPTIONS_PER_OWNER:
            raise MonitoringValidationError(
                f"owner {owner!r} already has "
                f"{MAX_SUBSCRIPTIONS_PER_OWNER} monitoring "
                "subscriptions"
            )
        record = new_subscription(
            owner,
            mint,
            pool=pool,
            objective=objective,
            conditions=conditions,
            cadence_seconds=(
                cadence_seconds
                if cadence_seconds is not None
                else DEFAULT_CADENCE_SECONDS
            ),
            timezone_name=timezone_name,
            cooldown_seconds=(
                cooldown_seconds
                if cooldown_seconds is not None
                else DEFAULT_COOLDOWN_SECONDS
            ),
            notify_channels=notify_channels,
            expires_at=expires_at,
            now=self._now(),
        )
        if async_baseline and baseline_observation is None:
            # Honest async baseline: persist first with status
            # collecting, enqueue baseline collection on the
            # existing worker queue, return fast. The rule only
            # activates when the baseline lands; a missing
            # baseline leaves it paused, reason recorded.
            if self.collector is None:
                raise MonitoringValidationError(
                    "no observation collector configured: cannot "
                    "establish a baseline"
                )
            record["state"] = "paused"
            record["baseline_status"] = "collecting"
            record["baseline_missing"] = []
            record["pause_reason"] = "baseline_collecting"
            record["updated_at"] = self._now()
            self.store.save_monitor_subscription(record)
            self.tasks.create_task(
                "Monitor baseline for token "
                f"{record['mint']} (subscription "
                f"{record['subscription_id']}): collect the "
                "baseline observation, then activate the watch.",
                record["owner"],
                {
                    "kind": "monitor_observation",
                    "baseline": True,
                    "mint": record["mint"],
                    "subscription_id": record["subscription_id"],
                },
                source="monitor",
                idempotency_key=(
                    "monitor-baseline:"
                    f"{record['subscription_id']}"
                ),
            )
            return record
        if baseline_observation is not None:
            observation = dict(baseline_observation)
            observation["subscription_id"] = record["subscription_id"]
            observation["owner"] = owner
        elif self.collector is None:
            raise MonitoringValidationError(
                "no observation collector configured: cannot "
                "establish a baseline"
            )
        else:
            collected = self.collector.collect(record)
            observation = collected["observation"]
            observation["subscription_id"] = record["subscription_id"]
            observation["owner"] = owner
        self.store.save_monitor_observation(observation)
        summary = baseline_summary(observation)
        record["baseline_observation_id"] = observation["observation_id"]
        record["baseline_status"] = summary["status"]
        record["baseline_missing"] = summary["missing"]
        if summary["status"] == "missing":
            record["state"] = "paused"
            record["pause_reason"] = "baseline_unavailable"
        else:
            record["last_attempted_at"] = observation["observed_at"]
            record["last_successful_at"] = observation["observed_at"]
        record["updated_at"] = self._now()
        self.store.save_monitor_subscription(record)
        logger.info(json.dumps({
            "event": "monitor_subscription_created",
            "subscription_id": record["subscription_id"],
            "owner": owner,
            "mint": mint,
            "baseline_status": summary["status"],
        }))
        return record

    def create_watch_rule(
        self, owner: str, mint: str, rule_text: str, *,
        pool: str | None = None,
        notify_channels: dict | None = None,
        idempotency_key: str | None = None,
        preview_expires_at: str | None = None,
    ) -> dict:
        """Create an autonomous watch rule from plain words.

        Parsing is deterministic and bounded
        (backend/watch_rules.py); the strict preview the user
        confirmed is stored on the subscription record, with its
        expiry and hard check cap. Baseline, scheduling,
        detection, pause/resume/cancel and notifications are the
        existing monitoring machinery, unchanged.
        """
        from backend.watch_rules import parse_watch_rule

        if idempotency_key is not None and (
                not isinstance(idempotency_key, str)
                or not idempotency_key.strip()):
            raise MonitoringValidationError(
                "idempotency_key must be a non-empty string "
                "when given")
        if idempotency_key:
            # Refresh-retry safety: same owner + key returns the
            # rule already created, never a duplicate.
            for existing in self.store.list_monitor_subscriptions(
                    owner=owner, limit=10000):
                if (existing.get("watch_rule") or {}).get(
                        "idempotency_key") == idempotency_key:
                    return existing
        channels = dict(notify_channels or {})
        if channels.get("telegram_chat_id") is None:
            # Wire Telegram from the linked account: identity
            # links map chat -> tenant; reverse-lookup by owner.
            # Most recently updated link wins when several chats
            # are linked. No link, no Telegram channel — copy
            # stays conditional.
            chat_id = None
            if owner.startswith("telegram:"):
                try:
                    chat_id = int(owner.split(":", 1)[1])
                except ValueError:
                    chat_id = None
            else:
                list_links = getattr(
                    self.store, "list_identity_links", None)
                if list_links is not None:
                    links = list_links(tenant_id=owner) or []
                    links = [l for l in links
                             if isinstance(l.get("chat_id"), int)]
                    if links:
                        links.sort(key=lambda l: (
                            l.get("updated_at") or "",
                            l.get("created_at") or ""))
                        chat_id = links[-1]["chat_id"]
            if chat_id is not None:
                channels["telegram_chat_id"] = chat_id
        preview = parse_watch_rule(
            rule_text, now=self._now(),
            expires_at=preview_expires_at)
        if idempotency_key:
            preview["idempotency_key"] = idempotency_key
        record = self.create_subscription(
            owner, mint,
            pool=pool,
            objective=preview["rule_text"],
            conditions=preview["conditions"],
            cadence_seconds=preview["cadence_seconds"],
            notify_channels=channels or None,
            expires_at=preview["expires_at"],
            async_baseline=True,
        )
        record["watch_rule"] = preview
        record["max_checks"] = preview["max_checks"]
        record["checks_done"] = 0
        record["updated_at"] = self._now()
        return self.store.save_monitor_subscription(record)

    def get_subscription(self, subscription_id: str) -> dict:
        record = self.store.get_monitor_subscription(subscription_id)
        if record is None:
            raise KeyError(f"unknown subscription: {subscription_id}")
        return record

    def list_subscriptions(
        self, owner: str | None = None, state: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        return self.store.list_monitor_subscriptions(
            owner=owner, state=state, limit=limit,
        )

    def pause_subscription(
        self, subscription_id: str, *, reason: str | None = None,
    ) -> dict:
        record = self.get_subscription(subscription_id)
        if record["state"] not in ("active", "paused"):
            raise MonitoringValidationError(
                f"cannot pause a {record['state']} subscription"
            )
        record["state"] = "paused"
        record["pause_reason"] = reason or "paused by owner"
        record["updated_at"] = self._now()
        return self.store.save_monitor_subscription(record)

    def resume_subscription(self, subscription_id: str) -> dict:
        """Resume a paused subscription.

        When the baseline is missing (the pause reason was a
        failed baseline), resume re-attempts baseline collection
        first: the monitor only re-activates with a clear
        baseline status, otherwise it stays paused with the
        reason recorded.
        """
        record = self.get_subscription(subscription_id)
        if record["state"] != "paused":
            raise MonitoringValidationError(
                f"cannot resume a {record['state']} subscription"
            )
        if record.get("baseline_status") == "collecting":
            raise MonitoringValidationError(
                "baseline is still collecting; the watch "
                "activates on its own when it lands"
            )
        if record.get("baseline_status") == "missing":
            if self.collector is None:
                raise MonitoringValidationError(
                    "no observation collector configured: cannot "
                    "re-establish the baseline"
                )
            collected = self.collector.collect(record)
            observation = collected["observation"]
            observation["subscription_id"] = record["subscription_id"]
            observation["owner"] = record["owner"]
            self.store.save_monitor_observation(observation)
            summary = baseline_summary(observation)
            record["baseline_observation_id"] = observation["observation_id"]
            record["baseline_status"] = summary["status"]
            record["baseline_missing"] = summary["missing"]
            if summary["status"] == "missing":
                record["pause_reason"] = "baseline_unavailable"
                record["updated_at"] = self._now()
                return self.store.save_monitor_subscription(record)
            record["last_attempted_at"] = observation["observed_at"]
            record["last_successful_at"] = observation["observed_at"]
        record["state"] = "active"
        record["pause_reason"] = None
        record["consecutive_failures"] = 0
        record["next_observation_at"] = self._add_seconds(
            self._now(), record["cadence_seconds"]
        )
        record["updated_at"] = self._now()
        return self.store.save_monitor_subscription(record)

    def cancel_subscription(self, subscription_id: str) -> dict:
        """Cancel: no future scheduled work (E44). The record
        and its history are preserved; only the state changes."""
        record = self.get_subscription(subscription_id)
        if record["state"] in ("cancelled", "expired"):
            raise MonitoringValidationError(
                f"subscription is already {record['state']}"
            )
        record["state"] = "cancelled"
        record["updated_at"] = self._now()
        saved = self.store.save_monitor_subscription(record)
        logger.info(json.dumps({
            "event": "monitor_subscription_cancelled",
            "subscription_id": subscription_id,
        }))
        return saved

    def expire_due(self, *, now: str | None = None) -> list[dict]:
        """Expire subscriptions whose expires_at has passed."""
        now = now or self._now()
        expired = []
        for record in self.store.list_monitor_subscriptions(limit=10000):
            if (
                record.get("state") in ("active", "paused")
                and record.get("expires_at")
                and record["expires_at"] <= now
            ):
                record["state"] = "expired"
                record["updated_at"] = now
                expired.append(
                    self.store.save_monitor_subscription(record)
                )
        return expired

    # -- scheduling (the tick) ------------------------------------------------

    def run_due(self, *, now: str | None = None) -> dict:
        """The durable tick (§10.6, E36).

        Expires due subscriptions, then enqueues one observation
        task per due active subscription via the WS1 queue. The
        task is idempotent on (subscription, scheduled slot), so
        a repeated tick never double-enqueues. The next slot
        advances by one cadence; when the worker was down for
        more than a cadence the schedule re-anchors to now +
        cadence instead of flooding the queue with catch-up
        tasks. All state is in the store — a restart loses
        nothing and the next tick resumes from the same rows.
        """
        now = now or self._now()
        expired = self.expire_due(now=now)
        enqueued: list[str] = []
        for record in self.store.list_monitor_subscriptions(
            state="active", limit=10000,
        ):
            max_checks = record.get("max_checks")
            if (
                isinstance(max_checks, int)
                and (record.get("checks_done") or 0) >= max_checks
            ):
                # Watch-rule hard cap reached: stop, never run
                # past the number of checks the user confirmed.
                record["state"] = "expired"
                record["pause_reason"] = (
                    f"watch rule check cap reached "
                    f"({max_checks} checks)"
                )
                record["updated_at"] = now
                self.store.save_monitor_subscription(record)
                expired.append(record)
                continue
            slot = record.get("next_observation_at")
            if slot is None or slot > now:
                continue
            task = self.tasks.create_task(
                "Monitor observation for token "
                f"{record['mint']} (subscription "
                f"{record['subscription_id']}): collect the scheduled "
                "market/on-chain observation and detect changes "
                "against the stored baseline.",
                record["owner"],
                {
                    "kind": "monitor_observation",
                    "mint": record["mint"],
                    "subscription_id": record["subscription_id"],
                },
                source="monitor",
                idempotency_key=(
                    "monitor-observation:"
                    f"{record['subscription_id']}:{slot}"
                ),
            )
            enqueued.append(task["task_id"])
            cadence = record["cadence_seconds"]
            if self._add_seconds(slot, cadence) <= now:
                record["next_observation_at"] = self._add_seconds(
                    now, cadence
                )
            else:
                record["next_observation_at"] = self._add_seconds(
                    slot, cadence
                )
            record["updated_at"] = now
            self.store.save_monitor_subscription(record)
        return {
            "enqueued": enqueued,
            "expired": [r["subscription_id"] for r in expired],
        }

    # -- observation processing -----------------------------------------------

    def run_next_observation(self, worker_id: str) -> dict | None:
        """Claim and process the next due observation task.

        Kind-filtered: only tasks whose subject kind is
        ``monitor_observation`` are claimed, so agent tasks are
        never stolen from the agent worker. Returns None when no
        observation task is due.
        """
        now = self._now()
        candidates = [
            t for t in self.store.list_tasks(limit=10000, state="queued")
            if (t.get("subject") or {}).get("kind") == "monitor_observation"
        ]
        candidates.sort(key=lambda t: t.get("created_at", ""))
        for task in candidates:
            delivery = self.store.get_delivery(task["task_id"])
            if (
                delivery is None
                or delivery.get("status") != "pending"
                or (delivery.get("available_at") or "") > now
            ):
                continue
            claimed = self.tasks.claim_task(task["task_id"], worker_id)
            if claimed is None:
                continue
            claimed_task, _delivery = claimed
            return self._process_observation_task(
                claimed_task, worker_id
            )
        return None

    def _move_to_evaluating(self, task_id: str) -> None:
        """planning -> validating -> executing -> evaluating (the
        legal WS1 path to a finishable state)."""
        current = self.tasks.get_task(task_id)["state"]
        if current == "planning":
            self.tasks.transition(task_id, "validating")
            current = "validating"
        if current == "validating":
            self.tasks.transition(task_id, "executing")
            current = "executing"
        if current == "executing":
            self.tasks.transition(task_id, "evaluating")

    def _finish_observation_task(
        self, task_id: str, worker_id: str, result: dict,
    ) -> dict:
        self._move_to_evaluating(task_id)
        return self.tasks.complete_task(task_id, worker_id, result)

    def _record_baseline_failure(
        self, subscription_id: str, missing: list,
    ) -> dict:
        """Record a failed baseline without overriding the owner.

        Re-reads first: a cancel, expiry or owner pause landing
        while collection was failing stands; only a rule still
        collecting is paused as baseline_unavailable.
        """
        fresh = self.get_subscription(subscription_id)
        fresh["baseline_status"] = "missing"
        fresh["baseline_missing"] = missing
        owner_paused = (
            fresh["state"] == "paused"
            and fresh.get("pause_reason") not in (
                None, "baseline_collecting"))
        if fresh["state"] in ("cancelled", "expired") or owner_paused:
            pass  # owner's decision stands, reason unchanged
        else:
            fresh["state"] = "paused"
            fresh["pause_reason"] = "baseline_unavailable"
        fresh["updated_at"] = self._now()
        self.store.save_monitor_subscription(fresh)
        return fresh

    def _process_baseline_task(
        self, task: dict, worker_id: str, subscription: dict,
    ) -> dict:
        """Collect a watch rule's baseline asynchronously.

        Queued at create; status collecting until this runs.
        Complete/partial baseline activates the rule; missing
        leaves it paused with baseline_unavailable (resume
        re-attempts). Cancelled/expired/already-baselined rules
        are skipped, never collected.
        """
        task_id = task["task_id"]
        subscription_id = subscription["subscription_id"]
        if (
            subscription["state"] in ("cancelled", "expired")
            or subscription.get("baseline_observation_id")
        ):
            result = {
                "outcome": "skipped",
                "reason": (
                    f"subscription is {subscription['state']} or "
                    "already has a baseline; no baseline collected"
                ),
                "subscription_id": subscription_id,
            }
            finished = self._finish_observation_task(
                task_id, worker_id, result)
            return {**result, "task_state": finished["state"]}
        if self.collector is None:
            self._record_baseline_failure(
                subscription_id,
                list(subscription.get("baseline_missing") or []))
            result = {
                "outcome": "baseline_failed",
                "reason": "no observation collector configured",
                "subscription_id": subscription_id,
            }
            finished = self._finish_observation_task(
                task_id, worker_id, result)
            return {**result, "task_state": finished["state"]}
        try:
            collected = self.collector.collect(subscription)
        except Exception as exc:  # collector failure, not a crash
            # Never leave the rule stuck collecting: record the
            # baseline as missing so resume re-attempts it. A
            # cancel or owner pause landing during the failing
            # collect is re-read and respected, never overwritten.
            self._record_baseline_failure(
                subscription_id, ["collector_error"])
            result = {
                "outcome": "baseline_failed",
                "reason": f"collector failed: {exc}"[:300],
                "subscription_id": subscription_id,
            }
            finished = self._finish_observation_task(
                task_id, worker_id, result)
            return {**result, "task_state": finished["state"]}
        observation = collected["observation"]
        observation["subscription_id"] = subscription_id
        observation["owner"] = subscription["owner"]
        self.store.save_monitor_observation(observation)
        summary = baseline_summary(observation)
        # The owner may have paused (or cancelled) while the
        # baseline was collecting; re-read so their decision is
        # never overridden by activation.
        fresh = self.get_subscription(subscription_id)
        owner_paused = (
            fresh["state"] == "paused"
            and fresh.get("pause_reason") not in (
                None, "baseline_collecting"))
        subscription = fresh
        subscription["baseline_observation_id"] = (
            observation["observation_id"])
        subscription["baseline_status"] = summary["status"]
        subscription["baseline_missing"] = summary["missing"]
        subscription["last_attempted_at"] = (
            observation["observed_at"])
        if fresh["state"] in ("cancelled", "expired"):
            # Owner decision during collection stands even when
            # the collected baseline is missing.
            if summary["status"] != "missing":
                subscription["last_successful_at"] = (
                    observation["observed_at"])
            outcome_name = (
                "baseline_failed"
                if summary["status"] == "missing"
                else "baseline_collected")
        elif owner_paused and summary["status"] == "missing":
            subscription["state"] = "paused"
            subscription["pause_reason"] = (
                fresh.get("pause_reason") or "paused by owner")
            outcome_name = "baseline_failed"
        elif summary["status"] == "missing":
            subscription["state"] = "paused"
            subscription["pause_reason"] = "baseline_unavailable"
            outcome_name = "baseline_failed"
        elif owner_paused:
            # Baseline lands, rule stays paused with the owner's
            # reason; activation and next slot wait for resume.
            subscription["state"] = "paused"
            subscription["pause_reason"] = (
                fresh.get("pause_reason") or "paused by owner")
            subscription["last_successful_at"] = (
                observation["observed_at"])
            outcome_name = "baseline_collected"
        else:
            subscription["state"] = "active"
            subscription["pause_reason"] = None
            subscription["last_successful_at"] = (
                observation["observed_at"])
            subscription["next_observation_at"] = self._add_seconds(
                self._now(), subscription["cadence_seconds"])
            outcome_name = "baseline_collected"
        subscription["updated_at"] = self._now()
        self.store.save_monitor_subscription(subscription)
        result = {
            "outcome": outcome_name,
            "subscription_id": subscription_id,
            "observation_id": observation["observation_id"],
            "baseline_status": summary["status"],
        }
        finished = self._finish_observation_task(
            task_id, worker_id, result)
        return {**result, "task_state": finished["state"]}

    def _process_observation_task(
        self, task: dict, worker_id: str,
    ) -> dict:
        """Run one claimed observation task to completion."""
        task_id = task["task_id"]
        subject = task.get("subject") or {}
        subscription_id = subject.get("subscription_id")
        try:
            subscription = self.get_subscription(subscription_id)
        except KeyError:
            self._move_to_evaluating(task_id)
            failed = self.tasks.fail_task(
                task_id, worker_id,
                error={
                    "kind": "subscription_missing",
                    "message": f"unknown subscription {subscription_id}",
                },
            )
            return {
                "task_id": task_id,
                "outcome": "failed",
                "reason": "subscription_missing",
                "task_state": failed["state"],
            }
        if subject.get("baseline"):
            return self._process_baseline_task(
                task, worker_id, subscription)
        if subscription["state"] != "active":
            # E44: pause/cancel prevents future scheduled work —
            # an already-enqueued observation for a paused or
            # cancelled subscription is skipped, not run.
            result = {
                "outcome": "skipped",
                "reason": (
                    f"subscription is {subscription['state']}; "
                    "no observation collected"
                ),
                "subscription_id": subscription_id,
            }
            finished = self._finish_observation_task(
                task_id, worker_id, result
            )
            return {**result, "task_state": finished["state"]}
        if self.collector is None:
            self._move_to_evaluating(task_id)
            failed = self.tasks.fail_task(
                task_id, worker_id,
                error={
                    "kind": "collector_missing",
                    "message": "no observation collector configured",
                },
            )
            return {
                "task_id": task_id,
                "outcome": "failed",
                "reason": "collector_missing",
                "task_state": failed["state"],
            }
        collected = self.collector.collect(subscription)
        observation = collected["observation"]
        observation["subscription_id"] = subscription_id
        observation["owner"] = subscription["owner"]
        self.store.save_monitor_observation(observation)
        subscription["checks_done"] = (
            subscription.get("checks_done") or 0) + 1
        subscription["last_attempted_at"] = observation["observed_at"]
        subscription["updated_at"] = self._now()
        outcome: dict = {
            "task_id": task_id,
            "subscription_id": subscription_id,
            "observation_id": observation["observation_id"],
        }
        if collected["status"] != "collected":
            # E42: a failed provider observation is a gap, never
            # zero and never "no change" — the detector does not
            # run, and the failure is recorded on the subscription.
            subscription["consecutive_failures"] = (
                subscription.get("consecutive_failures", 0) + 1
            )
            auto_paused = False
            if (
                subscription["consecutive_failures"]
                >= MAX_CONSECUTIVE_FAILED_OBSERVATIONS
            ):
                subscription["state"] = "paused"
                subscription["pause_reason"] = (
                    "provider_unavailable: "
                    f"{MAX_CONSECUTIVE_FAILED_OBSERVATIONS} "
                    "consecutive failed observations"
                )
                auto_paused = True
            self.store.save_monitor_subscription(subscription)
            outcome.update({
                "outcome": "observation_failed",
                "reason": collected.get("error") or "observation failed",
                "gaps": list(observation.get("gaps") or []),
                "consecutive_failures": subscription["consecutive_failures"],
                "auto_paused": auto_paused,
            })
            finished = self._finish_observation_task(
                task_id, worker_id, outcome
            )
            return {**outcome, "task_state": finished["state"]}
        subscription["last_successful_at"] = observation["observed_at"]
        subscription["consecutive_failures"] = 0
        baseline = self.store.get_monitor_observation(
            subscription["baseline_observation_id"]
        )
        events, incomparable = detect_events(
            subscription, baseline, observation,
            detected_at=self._now(),
        )
        handled: list[dict] = []
        for event in events:
            handled.append(self._handle_event(
                subscription, observation, event, worker_id,
            ))
        # Merge the event-driven updates back in: _handle_event /
        # _notify wrote last_event_id / last_notification_id to
        # the stored subscription; copy those onto the local
        # record (which also carries last_attempted_at,
        # last_successful_at and the reset failure count) and
        # save once. Saving a blind re-fetch would discard the
        # local updates; saving the stale local copy alone would
        # clobber the event updates.
        fresh = self.get_subscription(subscription_id)
        for key in ("last_event_id", "last_notification_id"):
            if fresh.get(key) is not None:
                subscription[key] = fresh[key]
        subscription["updated_at"] = self._now()
        self.store.save_monitor_subscription(subscription)
        outcome.update({
            "outcome": "observed",
            "events_detected": len(events),
            "events": [h.get("event_id") for h in handled],
            "event_outcomes": [h.get("outcome") for h in handled],
            "incomparable": incomparable,
            "gaps": list(observation.get("gaps") or []),
        })
        finished = self._finish_observation_task(task_id, worker_id, outcome)
        return {**outcome, "task_state": finished["state"]}

    # -- events -----------------------------------------------------------------

    def _last_notified_at(
        self, subscription_id: str, event_type: str,
    ) -> str | None:
        """Most recent notification time for (subscription, event
        type), for the cooldown check (decision 7).

        D-WS5V-1: answered by a targeted store query
        (``get_last_notified_at``) — database-side filtered on
        Postgres, whole-set scan on MemoryStore — never by
        paging through the newest 100 events. A notification
        older than the 100 newest events of other types used to
        be missed by the cooldown and re-notified.

        Reconciliation (master closure integration): workstream D
        fixed the same defect by widening the scan to 10,000
        events; the store-query form above (workstream B) is
        kept instead — it answers the same question with no scan
        bound at all on Postgres, so D's 10,000-event scan is
        not stacked on top of it. See INTEGRATION.md.
        """
        return self.store.get_last_notified_at(
            subscription_id, event_type,
        )

    # NOTE (master closure integration): workstream D's
    # ``_save_event_deduped`` wrapper (catch a UniqueViolation
    # escaping save_monitor_event, re-read the winner) is NOT
    # kept. Workstream B's store handles the race itself:
    # ``PostgresStore.save_monitor_event`` catches the conflict
    # behind a SAVEPOINT and returns the winner row, and
    # ``MemoryStore.save_monitor_event`` dedups under its lock,
    # so no UniqueViolation ever escapes the save — the wrapper
    # would be dead code duplicating the store's contract.
    # ``_handle_event`` below detects the lost race by the
    # returned row's event_id instead. See INTEGRATION.md.

    def _handle_event(
        self, subscription: dict, observation: dict, event: dict,
        worker_id: str,
    ) -> dict:
        """Persist, dedupe, cool down, investigate, notify (§10.5)."""
        existing = self.store.get_monitor_event_by_dedup_key(
            event["dedup_key"]
        )
        if existing is not None:
            return {
                "outcome": "duplicate",
                "event_id": existing["event_id"],
            }
        cooldown_s = subscription.get("cooldown_seconds") or 3600
        last_notified = self._last_notified_at(
            subscription["subscription_id"], event["event_type"],
        )
        if last_notified is not None:
            elapsed = (
                _parse_iso(self._now()) - _parse_iso(last_notified)
            ).total_seconds()
            if elapsed < cooldown_s:
                # E43: same event type inside the cooldown —
                # recorded, but no second investigation and no
                # second alert.
                event["status"] = "cooldown_suppressed"
                saved = self.store.save_monitor_event(event)
                if saved.get("event_id") != event["event_id"]:
                    # D-WS5V-2: the save lost a dedup race — the
                    # same change is already stored under another
                    # id. Report the duplicate, do not record a
                    # second suppressed event.
                    return {
                        "outcome": "duplicate",
                        "event_id": saved["event_id"],
                    }
                logger.info(json.dumps({
                    "event": "monitor_event_cooldown_suppressed",
                    "event_id": saved["event_id"],
                    "subscription_id": subscription["subscription_id"],
                    "event_type": event["event_type"],
                }))
                return {
                    "outcome": "cooldown_suppressed",
                    "event_id": saved["event_id"],
                }
        saved = self.store.save_monitor_event(event)
        if saved.get("event_id") != event["event_id"]:
            # D-WS5V-2: the pre-save lookup passed, but a
            # concurrent handler saved the same dedup_key first
            # and the store returned the winner. This handler
            # creates NO follow-up task and sends NO
            # notification for the duplicate.
            return {
                "outcome": "duplicate",
                "event_id": saved["event_id"],
            }
        subscription["last_event_id"] = saved["event_id"]
        self.store.save_monitor_subscription(subscription)
        task = self.tasks.create_task(
            "Investigate monitoring event "
            f"{saved['event_type']} for token {saved['mint']}: "
            f"{describe_event(saved)} This event was detected "
            "deterministically against the stored baseline; "
            "retrieve the prior observations and current evidence, "
            "investigate the context, corroborate where possible, "
            "and identify what remains unknown. "
            + FOLLOW_UP_CRITERIA_NOTE,
            subscription["owner"],
            {
                "kind": "monitor_event_investigation",
                "mint": saved["mint"],
                "subscription_id": subscription["subscription_id"],
                "event_id": saved["event_id"],
            },
            source="monitor",
            budgets=dict(FOLLOW_UP_BUDGETS),
            idempotency_key=f"monitor-event-task:{saved['event_id']}",
        )
        saved["follow_up_task_id"] = task["task_id"]
        if self.runtime is None:
            # No runtime wired: the follow-up task waits in the
            # WS1 queue for the agent worker (WS6 wiring). The
            # event stays visible as awaiting investigation; the
            # notification is deferred, never invented.
            saved["status"] = "awaiting_investigation"
            self.store.save_monitor_event(saved)
            return {
                "outcome": "awaiting_investigation",
                "event_id": saved["event_id"],
                "follow_up_task_id": task["task_id"],
            }
        return self._investigate_and_notify(saved, worker_id)

    def _investigate_and_notify(
        self, event: dict, worker_id: str,
    ) -> dict:
        """Run the follow-up task through the WS2 runtime, then
        notify evidence-backed (§10.5 steps 4–8, E40/E41/E45)."""
        task_id = event["follow_up_task_id"]
        claimed = self.tasks.claim_task(task_id, worker_id)
        if claimed is None:
            event["status"] = "awaiting_investigation"
            self.store.save_monitor_event(event)
            return {
                "outcome": "awaiting_investigation",
                "event_id": event["event_id"],
                "follow_up_task_id": task_id,
                "reason": "follow-up task could not be claimed",
            }
        outcome = self.runtime.run_task(task_id, worker_id)
        result = outcome.result or {}
        event["status"] = "investigated"
        if outcome.outcome in ("completed", "partial"):
            event["investigation_id"] = result.get("investigation_id")
        self.store.save_monitor_event(event)
        investigation_result = {
            "summary": result.get("summary") or "",
            "unknowns": list(result.get("unknowns") or []),
        }
        # R5: carry the follow-up investigation's L1 conclusion so
        # the alert can lead with it. Read from the stored
        # follow-up record; derived with the same builder the API
        # uses when the record predates the conclusion. Any failure
        # drops the conclusion — the alert renders without one,
        # never a fallback.
        follow_up_id = event.get("investigation_id")
        if follow_up_id:
            try:
                follow_up = self.store.get_investigation(follow_up_id)
                follow_up_report = (
                    follow_up.get("report")
                    if isinstance(follow_up, dict)
                    else None
                )
                if isinstance(follow_up_report, dict):
                    follow_up_conclusion = follow_up_report.get(
                        "conclusion"
                    )
                    if not isinstance(follow_up_conclusion, dict):
                        from tailproof.report import (
                            conclusion_from_report_data,
                        )

                        follow_up_conclusion = (
                            conclusion_from_report_data(follow_up_report)
                        )
                    investigation_result["conclusion"] = (
                        follow_up_conclusion
                    )
            except Exception:  # noqa: BLE001 - alert without conclusion
                pass
        if outcome.outcome == "failed":
            error = outcome.error or {}
            investigation_result["summary"] = (
                "Agent follow-up failed: "
                f"{error.get('message') or error.get('kind') or 'unknown error'}."
            )
        return self._notify(event, investigation_result)

    def _notify(
        self, event: dict, investigation_result: dict | None = None,
    ) -> dict:
        """Compose + deliver the evidence-backed notification and
        persist the delivery record (E45).

        Idempotent on the event: a notification already recorded
        for this event is returned without re-sending, so a retry
        or a duplicate delivery can never double-alert.
        """
        existing = self.store.get_monitor_notification_by_event(
            event["event_id"]
        )
        if existing is not None and existing.get("status") == "sent":
            return {
                "outcome": "already_notified",
                "event_id": event["event_id"],
                "notification_id": existing["notification_id"],
            }
        subscription = self.get_subscription(event["subscription_id"])
        alert_record = compose_notification(
            event, investigation_result=investigation_result,
        )
        channel_results = self.notifier.deliver(
            subscription, event, alert_record,
        )
        external_failed = [
            r for r in channel_results if not r.get("delivered")
        ]
        sent = not external_failed
        now = self._now()
        if existing is not None:
            notification = existing
            notification["attempts"] = notification.get("attempts", 0) + 1
        else:
            notification = {
                "notification_id": uuid.uuid4().hex,
                "subscription_id": event["subscription_id"],
                "event_id": event["event_id"],
                "owner": event["owner"],
                "channel": "in_app"
                + (
                    "+telegram"
                    if (subscription.get("notify_channels") or {}).get(
                        "telegram_chat_id"
                    ) is not None
                    else ""
                ),
                "alert_record": alert_record,
                "attempts": 1,
                "created_at": now,
            }
        notification["channel_results"] = [
            {"channel": "in_app", "delivered": True,
             "detail": "stored as the in-app notification record"},
            *channel_results,
        ]
        notification["status"] = "sent" if sent else "failed"
        notification["last_error"] = (
            external_failed[0].get("detail") if external_failed else None
        )
        notification["delivered_at"] = now if sent else None
        notification["updated_at"] = now
        saved = self.store.save_monitor_notification(notification)
        event["notification_id"] = saved["notification_id"]
        if sent:
            event["status"] = "notified"
            event["notified_at"] = now
            subscription["last_notification_id"] = saved["notification_id"]
            self.store.save_monitor_subscription(subscription)
        else:
            event["status"] = "notification_failed"
        self.store.save_monitor_event(event)
        logger.info(json.dumps({
            "event": "monitor_notification",
            "event_id": event["event_id"],
            "notification_id": saved["notification_id"],
            "status": saved["status"],
        }))
        return {
            "outcome": "notified" if sent else "notification_failed",
            "event_id": event["event_id"],
            "notification_id": saved["notification_id"],
        }

    # -- deferred follow-up / retry ---------------------------------------------

    def process_event_follow_up(
        self, event_id: str, worker_id: str,
    ) -> dict:
        """Run a deferred follow-up (event left in
        ``awaiting_investigation`` because no runtime was wired
        when it was detected)."""
        event = self.store.get_monitor_event(event_id)
        if event is None:
            raise KeyError(f"unknown event: {event_id}")
        if event.get("status") not in (
            "awaiting_investigation", "investigated",
            "notification_failed",
        ):
            return {
                "outcome": "not_applicable",
                "event_id": event_id,
                "status": event.get("status"),
            }
        if self.runtime is None:
            raise MonitoringValidationError(
                "no runtime configured: cannot run the follow-up"
            )
        if event.get("status") == "notification_failed":
            return self._notify(event)
        return self._investigate_and_notify(event, worker_id)

    def process_pending_follow_ups(self, worker_id: str) -> list[dict]:
        """Run every deferred follow-up / failed notification."""
        outcomes = []
        for event in self.store.list_monitor_events(
            None, limit=1000,
        ):
            if event.get("status") in (
                "awaiting_investigation", "notification_failed",
            ):
                outcomes.append(
                    self.process_event_follow_up(
                        event["event_id"], worker_id
                    )
                )
        return outcomes

    def retry_notification(self, notification_id: str) -> dict:
        """Re-attempt a failed notification delivery, retry-safe:
        an already-sent notification is returned untouched, never
        re-sent (E45)."""
        notification = self.store.get_monitor_notification(notification_id)
        if notification is None:
            raise KeyError(f"unknown notification: {notification_id}")
        if notification.get("status") == "sent":
            return {
                "outcome": "already_notified",
                "notification_id": notification_id,
            }
        event = self.store.get_monitor_event(notification["event_id"])
        if event is None:
            raise KeyError(
                "notification has no event: "
                f"{notification['event_id']}"
            )
        result = self._notify(event)
        return result

    def retry_pending_notifications(self) -> list[dict]:
        outcomes = []
        for notification in self.store.list_monitor_notifications(
            None, limit=1000,
        ):
            if notification.get("status") == "failed":
                outcomes.append(
                    self.retry_notification(
                        notification["notification_id"]
                    )
                )
        return outcomes

    # -- reads / observability --------------------------------------------------

    def list_observations(
        self, subscription_id: str, limit: int = 20,
    ) -> list[dict]:
        return self.store.list_monitor_observations(
            subscription_id, limit=limit
        )

    def list_check_log(
        self, subscription_id: str, limit: int = 100,
    ) -> list[dict]:
        """Fired/skipped log for one subscription, derived from
        its stored observations and events (backend/watch_rules.py
        check_log). Presentation over persisted records only."""
        from backend.watch_rules import check_log

        subscription = self.get_subscription(subscription_id)
        observations = self.store.list_monitor_observations(
            subscription_id, limit=limit)
        events = self.store.list_monitor_events(
            subscription_id, limit=10000)
        return check_log(subscription, observations, events)

    def list_events(
        self, subscription_id: str | None = None, limit: int = 20,
    ) -> list[dict]:
        return self.store.list_monitor_events(subscription_id, limit=limit)

    def list_notifications(
        self, subscription_id: str | None = None, limit: int = 20,
    ) -> list[dict]:
        return self.store.list_monitor_notifications(
            subscription_id, limit=limit
        )

    def monitor_stats(self, *, now: str | None = None) -> dict:
        """Observability (§15): subscription/event/notification
        counts and due observations. Cheap, no live calls."""
        now = now or self._now()
        subscriptions = self.store.list_monitor_subscriptions(limit=10000)
        by_state: dict[str, int] = {}
        due = 0
        for record in subscriptions:
            by_state[record.get("state", "?")] = (
                by_state.get(record.get("state", "?"), 0) + 1
            )
            if (
                record.get("state") == "active"
                and (record.get("next_observation_at") or "") <= now
            ):
                due += 1
        events = self.store.list_monitor_events(None, limit=10000)
        events_by_status: dict[str, int] = {}
        for event in events:
            events_by_status[event.get("status", "?")] = (
                events_by_status.get(event.get("status", "?"), 0) + 1
            )
        notifications = self.store.list_monitor_notifications(
            None, limit=10000
        )
        notifications_by_status: dict[str, int] = {}
        for notification in notifications:
            notifications_by_status[notification.get("status", "?")] = (
                notifications_by_status.get(
                    notification.get("status", "?"), 0
                ) + 1
            )
        return {
            "subscriptions": by_state,
            "due_observations": due,
            "events": events_by_status,
            "notifications": notifications_by_status,
        }

    # -- worker / scheduler health (WS7 IDs 61/63) --------------------
    #
    # The shared monitoring worker (backend/monitor_worker.py)
    # writes one heartbeat row per tick to the shared store;
    # /health reads it back through these methods. The worker IS
    # the scheduler — the poll loop in MonitorWorker.run_forever()
    # is the only scheduler — so both entries read the same
    # heartbeat record and present different facets of it:
    # "worker" is liveness, "scheduler" is the loop state (last
    # tick, tick count, poll interval, last tick outcome).
    # No heartbeat at all is "unknown" — never "healthy", because
    # absence of a heartbeat is not evidence the worker is alive.

    def record_worker_heartbeat(
        self, worker_id: str, *, tick_summary: dict | None = None,
        status: str = "ok", error: str | None = None,
        poll_interval_s: float | None = None,
        now: str | None = None,
    ) -> dict:
        """Persist this tick's heartbeat. ``tick_summary`` is the
        run_once() return (enqueued/expired/observations/
        follow_ups); ``status`` is "ok" or "error". ``started_at``
        and ``tick_count`` carry forward from the previous row,
        so the count survives as long as the store does.
        Returns the saved record."""
        now = now or self._now()
        previous = self.store.get_worker_heartbeat(worker_id) or {}
        counts = {}
        if tick_summary:
            counts = {
                "enqueued": len(tick_summary.get("enqueued") or []),
                "expired": len(tick_summary.get("expired") or []),
                "observations": len(
                    tick_summary.get("observations") or []
                ),
                "follow_ups": len(tick_summary.get("follow_ups") or []),
            }
        record = {
            "worker_id": worker_id,
            "started_at": previous.get("started_at") or now,
            "last_tick_at": now,
            "last_tick_status": status,
            "last_tick_error": error,
            "tick_count": int(previous.get("tick_count") or 0) + 1,
            "poll_interval_s": poll_interval_s,
            "last_tick": counts,
        }
        return self.store.save_worker_heartbeat(record)

    def _heartbeat_liveness(
        self, record: dict | None, *, now: str | None = None,
        stale_after_s: float | None = None,
    ) -> tuple[str, float | None]:
        """Liveness of a heartbeat row: ("healthy" | "stale" |
        "unknown", seconds since the last tick, or None). A row
        whose timestamp cannot be parsed is "unknown", not
        healthy — a corrupt heartbeat must not read as alive."""
        if record is None:
            return "unknown", None
        now = now or self._now()
        try:
            age = (
                _parse_iso(now) - _parse_iso(record["last_tick_at"])
            ).total_seconds()
        except (KeyError, TypeError, ValueError):
            return "unknown", None
        threshold = (
            stale_after_s
            if stale_after_s is not None
            else WORKER_HEARTBEAT_STALE_AFTER_S
        )
        return ("healthy" if age <= threshold else "stale"), age

    def worker_health(
        self, worker_id: str = DEFAULT_WORKER_ID, *,
        now: str | None = None,
        stale_after_s: float | None = None,
    ) -> dict:
        """Worker liveness for /health (ID 61). Names and
        timestamps only — no secrets, no counts that could leak
        user data."""
        record = self.store.get_worker_heartbeat(worker_id)
        status, age = self._heartbeat_liveness(
            record, now=now, stale_after_s=stale_after_s,
        )
        return {
            "status": status,
            "worker_id": worker_id,
            "last_tick_at": (record or {}).get("last_tick_at"),
            "seconds_since_tick": age,
            "tick_count": int((record or {}).get("tick_count") or 0),
            "last_tick_status": (record or {}).get("last_tick_status"),
        }

    def scheduler_health(
        self, worker_id: str = DEFAULT_WORKER_ID, *,
        now: str | None = None,
        stale_after_s: float | None = None,
    ) -> dict:
        """Scheduler loop state for /health (ID 63): the last
        tick, the tick count, the poll interval and the last
        tick's outcome. The scheduler is the worker's poll loop,
        so this reads the same heartbeat row as worker_health."""
        record = self.store.get_worker_heartbeat(worker_id)
        status, age = self._heartbeat_liveness(
            record, now=now, stale_after_s=stale_after_s,
        )
        return {
            "status": status,
            "worker_id": worker_id,
            "last_tick_at": (record or {}).get("last_tick_at"),
            "seconds_since_tick": age,
            "tick_count": int((record or {}).get("tick_count") or 0),
            "poll_interval_s": (record or {}).get("poll_interval_s"),
            "last_tick_status": (record or {}).get("last_tick_status"),
            "last_tick_error": (record or {}).get("last_tick_error"),
            "last_tick": (record or {}).get("last_tick") or {},
        }

    @staticmethod
    def _add_seconds(value: str, seconds: int) -> str:
        moment = _parse_iso(value) + timedelta(seconds=seconds)
        return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
