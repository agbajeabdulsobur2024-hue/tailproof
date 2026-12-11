"""G55-A — one shared monitoring worker (agent spec §13, §17 G55).

The WS5 monitoring service (:mod:`backend.monitor_service`) already
implements the durable pieces — subscriptions, observations, events,
notifications, the observation loop (``run_due`` /
``run_next_observation``) and deferred event follow-ups
(``process_pending_follow_ups``) — but no process ever called the
loop: the API process and the Telegram worker process each built
their own in-process ``MonitorService`` and neither ran a
scheduler, so scheduled observations never fired and Telegram
event follow-ups stayed queued as ``awaiting_investigation`` for
an agent worker that did not exist yet (WS5's recorded gap, WS6
report "Remaining gaps").

This module is the single owner of that loop. One worker process
runs it — ``python -m backend.monitor_worker`` — and the API and
Telegram stay clients of the shared monitoring infrastructure
over the shared store:

- The worker owns the observation loop: each tick calls
  ``run_due`` (enqueue due observations), drains
  ``run_next_observation`` (collect, detect, handle events) and
  runs ``process_pending_follow_ups`` (deferred follow-ups left
  ``awaiting_investigation`` by the API/Telegram services, which
  have no runtime attached).
- The agent runtime is attached in this one place: event
  follow-ups run through the WS2 runtime here. The API's
  ``MonitorService`` (``backend/main.py``) and the Telegram
  worker's (``backend/telegram/worker.py``) are CRUD-only — they
  create/list subscriptions and read events, and never run the
  loop. A regression test pins that: the only production caller
  of ``run_due`` / ``run_next_observation`` /
  ``process_pending_follow_ups`` is this module.
- The worker does not run its own engine. Observations and
  follow-up investigations go through the API's budget-gated
  starter over HTTP (``BackendClient``, the same seam the
  Telegram worker uses), so there is still exactly one engine
  path and one provider budget/breaker accounting. The worker
  also never steals agent tasks: ``run_next_observation`` is
  kind-filtered to ``monitor_observation`` tasks.
- Telegram delivery is via the worker's notifier: with
  ``TELEGRAM_BOT_TOKEN`` set, event notifications are delivered
  to the chat recorded on the subscription (``TelegramNotifier``);
  without it, delivery is in-app only (``PersistOnlyNotifier``)
  and the notification record still says so.

Deployment: one worker process per deployment (a Railway worker
service alongside the API and Telegram services). Two workers
would be safe — observation tasks are claimed atomically from
the WS1 queue and ``run_due`` enqueues idempotently — but only
one is deployed, so the loop has a single owner. A tick that
fails is logged and the loop continues on the next poll; the
worker never dies on one bad tick or on a startup health-check
failure (it waits with capped backoff until the API answers),
and a restart loses nothing (all scheduling state is in the
store).
"""

from __future__ import annotations

import json
import logging
import os
import signal
import threading
import time

from backend.monitor_service import DEFAULT_WORKER_ID

logger = logging.getLogger("tailproof.monitor_worker")

DEFAULT_POLL_INTERVAL_S = 60.0
MAX_OBSERVATIONS_PER_TICK = 50


class MonitorWorker:
    """Own the monitoring observation loop over one service.

    ``service`` is a :class:`backend.monitor_service.MonitorService`
    with a collector and the WS2 runtime attached. ``worker_id``
    names this worker in task claims. ``sleep_fn`` / ``clock``
    are injectable for tests (the loop moves time without
    sleeping).
    """

    def __init__(self, service, *, worker_id: str = DEFAULT_WORKER_ID,
                 sleep_fn=None, clock=None) -> None:
        self.service = service
        self.worker_id = worker_id
        self._sleep = sleep_fn or time.sleep
        self._default_sleep = sleep_fn is None
        self._clock = clock or time.monotonic
        # Graceful shutdown (master closure D2): Railway stops a
        # service with SIGTERM. The flag is set by the signal
        # handler; run_forever() exits between ticks instead of
        # dying mid-tick. With the default sleep the wait is
        # interrupted promptly; an injected sleep_fn (tests) is
        # honoured as before and the flag is checked after it.
        self._stop_event = threading.Event()

    def _request_stop(self, signum, frame) -> None:
        self._stop_event.set()
        logger.info(json.dumps({
            "event": "monitor_worker_stop_requested",
            "signal": signum,
        }))

    def _install_stop_handlers(self) -> None:
        """Install SIGTERM/SIGINT handlers (main thread only).

        Raises ValueError outside the main thread (tests) — the
        worker then simply has no signal handlers, which is the
        correct behaviour there.
        """
        try:
            signal.signal(signal.SIGTERM, self._request_stop)
            signal.signal(signal.SIGINT, self._request_stop)
        except ValueError:
            pass

    def run_once(self, *, worker_id: str | None = None,
                 poll_interval_s: float | None = None) -> dict:
        """Run one tick: schedule, observe, follow up.

        Returns ``{"enqueued": [...], "expired": [...],
        "observations": [...], "follow_ups": [...]}`` — task ids
        enqueued by the tick, subscription ids expired, one
        outcome per observation task processed, and one outcome
        per deferred follow-up / failed notification retried.
        The observation drain is bounded (``MAX_OBSERVATIONS_PER_TICK``)
        so one tick cannot run forever on a flooded queue.
        Every tick — ok or failed — writes a heartbeat to the
        shared store (WS7 IDs 61/63) so ``/health`` can report
        worker/scheduler liveness; a failed tick re-raises after
        recording, so ``run_forever`` still logs and continues.
        """
        worker_id = worker_id or self.worker_id
        try:
            tick = self.service.run_due()
            observations: list[dict] = []
            for _ in range(MAX_OBSERVATIONS_PER_TICK):
                outcome = self.service.run_next_observation(worker_id)
                if outcome is None:
                    break
                observations.append(outcome)
            follow_ups = self.service.process_pending_follow_ups(worker_id)
            summary = {
                "enqueued": list(tick.get("enqueued") or []),
                "expired": list(tick.get("expired") or []),
                "observations": observations,
                "follow_ups": follow_ups,
            }
        except Exception as exc:  # noqa: BLE001 - record, then re-raise
            self._record_heartbeat(
                worker_id, None, status="error",
                error=str(exc) or exc.__class__.__name__,
                poll_interval_s=poll_interval_s,
            )
            raise
        self._record_heartbeat(
            worker_id, summary, status="ok",
            poll_interval_s=poll_interval_s,
        )
        return summary

    def _record_heartbeat(self, worker_id, tick_summary, *,
                          status, error=None,
                          poll_interval_s=None) -> None:
        """Write this tick's heartbeat (WS7 IDs 61/63). Best
        effort: a failing write is logged, never fatal — a
        heartbeat must not break a tick or mask its outcome.
        A service without record_worker_heartbeat (a stub in
        old tests) simply records nothing."""
        record = getattr(
            self.service, "record_worker_heartbeat", None,
        )
        if record is None:
            return
        try:
            record(
                worker_id, tick_summary=tick_summary, status=status,
                error=error, poll_interval_s=poll_interval_s,
            )
        except Exception as exc:  # noqa: BLE001 - heartbeat is best-effort
            logger.warning(json.dumps({
                "event": "monitor_worker_heartbeat_failed",
                "worker_id": worker_id,
                "error": str(exc) or exc.__class__.__name__,
            }))

    def run_forever(self, *, poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
                    stop_after: int | None = None,
                    on_tick=None) -> int:
        """Run ticks until interrupted (``stop_after`` caps the
        tick count; tests use it) or a stop is requested
        (SIGTERM/SIGINT — Railway stop). Returns the tick count.
        A failing tick is logged and retried on the next poll —
        the loop never dies on one bad tick. A stop requested
        between ticks ends the loop without starting another
        tick; a stop requested mid-tick finishes that tick (its
        work is already claimed in the store) and then exits.
        Shutdown therefore completes within one tick plus one
        poll interval at most."""
        self._install_stop_handlers()
        ticks = 0
        while stop_after is None or ticks < stop_after:
            if self._stop_event.is_set():
                break
            try:
                summary = self.run_once(poll_interval_s=poll_interval_s)
            except Exception as exc:  # noqa: BLE001 - one bad tick
                logger.exception(json.dumps({
                    "event": "monitor_worker_tick_failed",
                    "error": str(exc) or exc.__class__.__name__,
                }))
                summary = None
            ticks += 1
            if on_tick is not None:
                on_tick(ticks, summary)
            if stop_after is not None and ticks >= stop_after:
                break
            if self._stop_event.is_set():
                break
            if self._default_sleep:
                self._stop_event.wait(poll_interval_s)
            else:
                self._sleep(poll_interval_s)
        logger.info(json.dumps({
            "event": "monitor_worker_stopped",
            "ticks": ticks,
        }))
        return ticks


def build_monitor_worker(*, config=None, api_base: str | None = None,
                         telegram_token: str | None = None,
                         store=None, worker_id: str = DEFAULT_WORKER_ID,
                         sleep_fn=None, clock=None):
    """Build the shared worker over the API's engine path.

    ``config`` is a :class:`backend.config.BackendConfig`
    (``load_backend_config()`` when omitted). The store comes
    from ``create_store`` (the D-30 production guard applies),
    unless a store is injected (tests). Observations and
    follow-up investigations go through the API over HTTP — the
    same budget-gated starter the API and Telegram use — so the
    worker runs no engine of its own.
    """
    from backend.agent_service import build_runtime
    from backend.config import load_backend_config
    from backend.monitor_service import (
        EngineObservationCollector,
        MonitorService,
        PersistOnlyNotifier,
        TelegramNotifier,
    )
    from backend.store import create_store
    from backend.task_service import TaskService
    from backend.telegram.worker import BackendClient, BotApi

    config = config or load_backend_config()
    api_base = api_base or os.environ.get(
        "TAILPROOF_API_BASE_URL", "http://localhost:8000"
    )
    backend = BackendClient(api_base)
    store = store or create_store(
        config.database_url, require_postgres=config.require_postgres
    )

    def _worker_start(mint, pool=None):
        investigation_id = backend.investigate(mint)
        record = backend.wait_for_investigation(investigation_id)
        if record is None:
            from backend.telegram.worker import BackendError

            raise BackendError(
                "investigation did not finish in time"
            )
        return record

    task_service = TaskService(store)
    runtime = build_runtime(task_service, store, _worker_start)
    if telegram_token:
        notifier = TelegramNotifier(
            BotApi(telegram_token),
            frontend_origin=config.frontend_origin,
        )
    else:
        logger.info(json.dumps({
            "event": "monitor_worker_no_telegram_token",
            "detail": "TELEGRAM_BOT_TOKEN is not set: event "
                      "notifications stay in-app only",
        }))
        notifier = PersistOnlyNotifier()
    service = MonitorService(
        store, task_service,
        collector=EngineObservationCollector(_worker_start, store),
        runtime=runtime,
        notifier=notifier,
    )
    return MonitorWorker(
        service, worker_id=worker_id, sleep_fn=sleep_fn, clock=clock,
    ), backend


def main(argv: list[str] | None = None, *,
         _health_max_attempts: int | None = None,
         _sleep_fn=None) -> int:
    """Start the shared monitoring worker.

    An unreachable backend at startup is waited out with capped
    exponential backoff (``wait_for_backend``), never an exit:
    on 11 Dec 2026 the startup health check timed out against
    the key-absent /health block, the process exited into a
    platform restart loop, and monitoring never resumed after
    the API recovered. The worker stays alive, probes until the
    API answers, then starts ticking.
    """
    from backend.config import load_backend_config
    from backend.telegram.worker import wait_for_backend

    config = load_backend_config()
    api_base = os.environ.get(
        "TAILPROOF_API_BASE_URL", "http://localhost:8000"
    )
    poll_interval_s = float(os.environ.get(
        "TAILPROOF_MONITOR_POLL_SECONDS", str(DEFAULT_POLL_INTERVAL_S)
    ))
    worker, backend = build_monitor_worker(
        config=config, api_base=api_base,
        telegram_token=os.environ.get("TELEGRAM_BOT_TOKEN"),
    )
    if not wait_for_backend(
        backend, sleep_fn=_sleep_fn,
        max_attempts=_health_max_attempts,
    ):
        raise SystemExit(
            f"Tailproof backend at {api_base} is not reachable; "
            "refusing to start the monitoring worker."
        )
    logger.info(json.dumps({
        "event": "monitor_worker_started",
        "worker_id": worker.worker_id,
        "poll_interval_s": poll_interval_s,
        "store": getattr(worker.service.store, "kind", "memory"),
        "telegram_delivery": (
            "telegram" if os.environ.get("TELEGRAM_BOT_TOKEN") else "in_app"
        ),
    }))
    try:
        worker.run_forever(poll_interval_s=poll_interval_s)
    except KeyboardInterrupt:
        logger.info(json.dumps({"event": "monitor_worker_stopped"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
