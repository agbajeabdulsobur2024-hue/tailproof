# Tailproof — Monitor Worker Deployment

**Status (6 Dec 2026, HEAD `8554a5b`):** the monitor worker is **NOT
DEPLOYED anywhere**. The code is on `main` and deployed with the API
service, but no worker process runs the loop. Live `/health`
(6 Dec ~15:00 WAT, deployed SHA `8554a5b`): `worker.status: "unknown"`,
`tick_count: 0`, `last_tick_at: null`; `scheduler.status: "unknown"`.
The health-reporting code (WS7 IDs 61/63, merged `165908a`) is deployed
and reports honestly — there is simply no worker process heartbeat.
**WS5 is therefore NOT production-verified as a running loop** (its scope
PASS was bounded, code-level). Do not claim monitoring is
production-operational because the subscription endpoints exist.

**Status update — 7 Dec 2026 (HEAD `409caf8`):** the monitor worker is
deployed and running (Railway worker service; live `/health`:
`worker.status: healthy`, ticking every 60 s). A live subscription
observation cycle is proven (baseline + worker-run, 7 Dec 2026), so WS5
is production-verified as a running loop at the observation level. No
event has fired live yet — no observed change has crossed a threshold —
and no notification has been delivered by the loop.

Sources: `backend/monitor_worker.py`, `backend/monitor_service.py`
(1,202 lines), `backend/monitoring.py`, `docs/WS5_AUTONOMOUS_MONITORING_2026-12-05.md`,
the WS5 verification report, and the remaining-work register §7.

## 1. What the worker is

The WS5 monitoring service (`backend/monitor_service.py`) already
implements the durable pieces — subscriptions, observations, events,
notifications, the observation loop (`run_due` / `run_next_observation`)
and deferred event follow-ups (`process_pending_follow_ups`) — but no
process ever called the loop: the API process and the Telegram worker
process each built their own in-process `MonitorService` and neither ran
a scheduler, so scheduled observations never fired and Telegram event
follow-ups stayed queued as `awaiting_investigation` for an agent worker
that did not exist yet (WS5's recorded gap, WS6 report "Remaining gaps").

`backend/monitor_worker.py` (G55-A) is the single owner of that loop. One
worker process runs it — `python -m backend.monitor_worker` — and the API
and Telegram stay clients of the shared monitoring infrastructure over the
shared store:

- Each tick calls `run_due` (enqueue due observations), drains
  `run_next_observation` (collect, detect, handle events) and runs
  `process_pending_follow_ups` (deferred follow-ups left
  `awaiting_investigation` by the API/Telegram services, which have no
  runtime attached).
- The agent runtime is attached in this one place: event follow-ups run
  through the WS2 runtime here. The API's `MonitorService`
  (`backend/main.py`) and the Telegram worker's
  (`backend/telegram/worker.py`) are CRUD-only — they create/list
  subscriptions and read events, and never run the loop. A regression
  test pins that: the only production caller of `run_due` /
  `run_next_observation` / `process_pending_follow_ups` is this module.
- The worker does not run its own engine. Observations and follow-up
  investigations go through the API's budget-gated starter over HTTP
  (`BackendClient`, the same seam the Telegram worker uses), so there is
  still exactly one engine path and one provider budget/breaker
  accounting. The worker also never steals agent tasks:
  `run_next_observation` is kind-filtered to `monitor_observation` tasks.
- Telegram delivery is via the worker's notifier: with
  `TELEGRAM_BOT_TOKEN` set, event notifications are delivered to the chat
  recorded on the subscription (`TelegramNotifier`); without it, delivery
  is in-app only (`PersistOnlyNotifier`) and the notification record still
  says so.

Two workers would be safe — observation tasks are claimed atomically from
the WS1 queue and `run_due` enqueues idempotently — but only one is
deployed (none, currently), so the loop has a single owner. A tick that
fails is logged and the loop continues on the next poll; the worker never
dies on one bad tick, and a restart loses nothing (all scheduling state
is in the store).

## 2. How to deploy it (no code change needed)

What deploying needs is a Railway service (or equivalent) running the
monitor worker against the shared Postgres, plus a founder decision (it
is a production deployment change).

| Item | Value |
|---|---|
| Entry | `python -m backend.monitor_worker` (one worker process per deployment) |
| Database | Same shared Postgres as the API (`DATABASE_URL`) — scheduling state lives in the store, not in the process. |
| API access | `TAILPROOF_API_BASE_URL` — the API service's public domain (same seam as the Telegram worker; default `http://localhost:8000` locally). Observations and follow-up investigations go through the API's budget-gated starter over HTTP. |
| Telegram delivery (optional) | `TELEGRAM_BOT_TOKEN` — set it for chat delivery; without it, delivery is in-app only and the record says so. |
| Poll interval | `TAILPROOF_MONITOR_POLL_SECONDS` (default 60 s; `DEFAULT_POLL_INTERVAL_S = 60.0`). |
| Max observations per tick | 50 (`MAX_OBSERVATIONS_PER_TICK`). |
| Worker identity | `DEFAULT_WORKER_ID` — names the worker in task claims. |

**Do not confuse this worker with the Telegram worker.** The Telegram
worker is a separate service and IS deployed; the monitor worker is a
separate service and IS deployed (Railway worker service, running since
6 Dec 2026). The two workers are not the same thing.

## 3. How to tell it is running (health)

`GET /health` reports `worker` and `scheduler` from the heartbeat the
shared worker writes per tick (WS7 IDs 61/63):

- `worker.status: "unknown"` + `tick_count: 0` + `last_tick_at: null` =
  no heartbeat has ever been written = **no worker running** (current
  live state, 6 Dec ~15:00 WAT).
- A running worker writes a heartbeat per tick; `tick_count` advances and
  `last_tick_at` is recent. The code never reports "healthy" by default —
  `"unknown"` when no heartbeat has ever been written.
- `monitoring` (from `monitor_service.monitor_stats()`) reports
  subscription/observation/event counts. Live queue at 6 Dec ~15:00 WAT:
  `pending 0, claimed 0, done 3, failed 0, dead 0`.

## 4. What the loop does (WS5 behaviour)

- **Subscriptions** with deterministic baselines; **scheduled
  observations** at a cadence; **deterministic threshold detection**;
  **dedup + 1-hour cooldown**; **follow-up tasks**; **notifications**.
  Catch-up policy: when the worker was down for more than a cadence, the
  tick enqueues one observation and re-anchors the schedule to now +
  cadence instead of flooding the queue with stale slots.
- Live liquidity movement is not observable through it yet (separate
  future workstream) — the loop itself has run in production (live
  observation cycle proven 7 Dec 2026), but no liquidity-movement
  observation has fired live.

## 5. Open defects (WS5 verification)

| ID | Severity | Item | Status |
|---|---|---|---|
| D-WS5V-1 | Low | Cooldown scan limited to newest 100 events | **OPEN.** No fix record, no fix branch. |
| D-WS5V-2 | Low | Dedup lookup-then-save, no DB UNIQUE constraint on `dedup_key` | **OPEN.** No fix record, no fix branch. Only one with a correctness implication, and only under concurrent duplicate delivery. |

## 6. What "monitoring" means today (honest statement)

Subscriptions can be created/listed through the public API (enabled on
the deployment 7 Dec 2026; the frontend renders the live data), the
observation loop code is merged and tested, and the health endpoint
reports worker liveness honestly. **A live observation cycle is proven
in production** (baseline + worker-run, 7 Dec 2026); no event has been
detected live yet and no notification has been delivered by the loop,
because no observed change has crossed a threshold. Monitoring is
implemented, not production-operational.
