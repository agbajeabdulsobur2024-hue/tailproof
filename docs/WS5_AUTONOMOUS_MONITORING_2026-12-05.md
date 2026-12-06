# WS5 — Autonomous Monitoring: Implementation Report

- **Date:** 5 December 2026 (~03:10–03:30 WAT)
- **Authorisation:** Founder, 5 Dec 2026 ~03:01 WAT — "APPROVE WS3 FOR MERGE... Decision: WS3 accepted → merge authorized → WS5 next." No merge, push, deploy or PR for WS5 — implementation + verification only.
- **Spec:** `~/workspace/user/files/TAILPROOF_AUTONOMOUS_AGENT_ARCHITECTURE_AND_ACCEPTANCE_SPEC.md` (§10, §16 WS5, §17 E34–E45) + governing product/technical spec §8 (autonomous monitoring) + §12 WS5 + WS0 mapping (`~/workspace/tailproof-four-tracks/agent-spec/WS0_CURRENT_STATE_MAPPING_2026-12-04.md` §5.7) + founder decision 7 (FD-2026-12-04-05, monitoring defaults, APPROVED).
- **Repo basis:** `origin/main` = `596040c` (WS3 merge; worktree `~/workspace/tailproof-ws5-agent`, branch `feat/ws5-monitoring`). `origin/main` was still `596040c` at finish — no integration merge was needed.
- **Status:** IMPLEMENTED + TESTED. Not merged, not pushed, not deployed, no PR (merge/deployment need the founder's separate go-ahead).

**Status update — 6 Dec 2026 (HEAD `8554a5b`, master-closure workstream
E):** WS5 is MERGED to `main` and its code is DEPLOYED with the API
service — but the observation loop has never run in production: the
shared monitor worker (`python -m backend.monitor_worker`, G55-A) is
NOT deployed anywhere (live `/health` 6 Dec ~15:00 WAT:
`worker.status: "unknown"`, `tick_count: 0`, `last_tick_at: null`), so
no observation has ever fired live. Deploying it needs a Railway worker
service + a founder deployment decision; no code change is needed.
Open: D-WS5V-1 (cooldown scan newest 100), D-WS5V-2 (no DB UNIQUE on
`dedup_key`). Current reference: `docs/MONITOR_WORKER_DEPLOYMENT.md`.

## Scope — agent spec §16 WS5, acceptance IDs 34–45

1. **Durable monitoring subscriptions** (spec §10.2): owner, chain/mint/optional pool scope, objective, enabled/paused/cancelled/expired state, cadence + timezone policy, source/provider requirements, baseline snapshot reference + status, deterministic conditions/threshold config, last attempted/successful observation, next scheduled observation, last event/notification IDs, cooldown/dedup settings, task/evidence refs.
2. **Baseline creation** (§10.3): resolve + collect initial market/on-chain observations via the observation collector, persist with source timestamps and coverage, disclose partial baselines, activate only with a clear baseline status.
3. **Scheduled observations** (§10.6): durable tick (`run_due`) that finds due subscriptions and enqueues observation tasks via the WS1 queue (TaskService); no in-process timers. Hourly default, user-configurable within enforced limits; re-anchors instead of flooding after downtime.
4. **Deterministic event detection** (§10.4): the DETECTOR, not the LLM, decides. Supported conditions only, explicit user-configured thresholds, validated for range.
5. **Event persistence/dedup/cooldown** (§10.5): dedup key per underlying change; 1-hour cooldown per subscription/event type.
6. **Event-triggered agent investigation** (§10.5): one follow-up WS2 runtime task per new event, without a user prompt.
7. **Evidence-backed notification** (§10.7): reuses the existing `format_alert`/`send_alert` renderer; in-app + Telegram where authorised; delivery persisted and retry-safe.
8. **Lifecycle:** create, activate, pause, resume, cancel, expiry; pause/cancel prevents future scheduled work.

## Files

| File | Change |
| --- | --- |
| `backend/monitoring.py` (new, 1,089 lines) | Pure deterministic logic: limits (hourly default, 15-min floor, 1-week ceiling; 1-hour default cooldown), condition validation (supported types only; threshold conditions require an explicit user threshold — no universal default invented), subscription record builder, observation extraction from engine reports, baseline summary (complete/partial/missing), deterministic detector, dedup keys, evidence-led notification composition (`describe_event`, `compose_notification`). |
| `backend/monitor_service.py` (new, 1,070 lines) | Orchestration: `MonitorService` (create/pause/resume/cancel/expire, `run_due` tick, kind-filtered `run_next_observation`, observation processing, `_handle_event` dedupe → cooldown → follow-up task → runtime → notify, deferred follow-up processing, notification retry, `monitor_stats`); `EngineObservationCollector` (budget-gated starter + bounded poll of the stored investigation; failure/timeout is a gap); `PersistOnlyNotifier` (default, in-app) + `TelegramNotifier` (existing `send_alert` seam). |
| `backend/store.py` | Four tables appended to `_SCHEMA` (`tailproof_monitor_subscriptions`, `tailproof_monitor_observations`, `tailproof_monitor_events`, `tailproof_monitor_notifications`; `CREATE TABLE IF NOT EXISTS`, WS1/WS3 pattern, no separate migrations); save/get/list methods on MemoryStore + PostgresStore + Store protocol; `claim_task` (claim-by-id) on both stores + protocol. |
| `backend/task_service.py` | `TaskService.claim_task` wrapper (kind-filtered worker claim). `create_task` and `recover()` now pass `available_at=self._now()` / `available_at=now` to `enqueue_task` — the store otherwise stamped real wall-clock time, which disagreed with an injected service clock (WS5 tick moves time without sleeping). Semantics-preserving in production (both are real time); no WS1/WS2 test changed. |
| `tests/unit/test_ws5_monitoring.py` (new) | 22 tests: condition/cadence/cooldown/timezone validation, subscription defaults, baseline extraction (complete/partial/missing), failed observation carries no values, all six detector conditions, window-equality + PARTIAL guards, failed-observation-never-an-event, dedup-key identity, notification composition + forbidden-trigger refusal. |
| `tests/backend/test_ws5_monitor_service.py` (new) | 25 tests: baseline complete/partial/missing-pause-resume, invalid input rejection, tick enqueue + idempotence + restart survival + re-anchor + expiry, no-change observation, agent-task isolation, failed observation as gap, 3-failure auto-pause, end-to-end threshold crossing → event → follow-up → notification, dedup, cooldown + post-cooldown re-notify, no-runtime deferral + later processing, notification failure + retry-safe, pause/cancel lifecycle, stats, collector failure modes, Telegram notifier seam. |
| `tests/unit/test_ws5_store_postgres.py` (new) | 4 tests: fake-connection Postgres parity for the four tables (upserts, owner/state SQL filters, dedup-key lookup), schema additions, `claim_task` claim-by-id + second-claim refusal + row-locked SQL. |
| `tests/integration/test_ws5_live_postgres.py` (new) | 2 live-gated tests: monitoring surface + `claim_task` on real Postgres (throwaway DBs, localhost-only guard); WS5 tables survive a WS1-table rollback untouched. |
| `tests/backend/test_store_schema.py` | `EXPECTED_TABLES` extended with the four WS5 tables (intended; all structural invariants still hold). |
| `tests/integration/test_ws1_live_postgres.py` | Pinned table set updated 9 → 13 tables (intended extension); rollback assertions now expect the 4 WS5 tables to survive a WS1-table rollback untouched. |

## Data changes / migrations

Four tables appended to the `_SCHEMA` string in `backend/store.py` (`CREATE TABLE IF NOT EXISTS`, same `(id, data JSONB, created_at, updated_at)` shape as every other table):

- `tailproof_monitor_subscriptions` — id is the subscription uuid.
- `tailproof_monitor_observations` — id is the observation uuid; one row per collection attempt (failed attempts included, carrying no values).
- `tailproof_monitor_events` — id is the event uuid; dedup key carried on the row and looked up, never overwritten.
- `tailproof_monitor_notifications` — id is the notification uuid; one row per event (unique per event).

No separate migration files (WS1 pattern). No existing table touched, no record rewritten. Production database not touched: all live runs used disposable local scratch databases (see Tests).

## Design decisions (recorded, not invented)

- **What the engine can actually observe over time.** The engine's market window is FIXED (creation+24h), so a volume/trade-count change across observations is a data revision of that fixed window, never new activity in a new window. The detector only compares volume/trade count when both observations state the same window (and volume is `complete`), and the event says so explicitly. Boundary liquidity is likewise a fixed-point re-measurement; its event text says so. `current_reserve_in_usd` is NOT a detection input: the engine has verified it unreliable on long-tail pools (`market.py` `RESERVE_WARNING` — ABR $3.5B reserve vs $3.2k FDV) and it is recorded for context only. Live liquidity movement is therefore not observable through the current engine — a genuine remaining gap (see below).
- **No invented thresholds.** Every threshold condition requires an explicit user-configured `threshold_pct` (validated 0.0001–10000). A monitor with no conditions, or a threshold condition without a threshold, is rejected. The hourly cadence default, 15-minute floor, 1-week ceiling and 1-hour cooldown come from founder decision 7.
- **Baseline is fixed, not rolling.** Each observation is compared against the baseline established at creation (spec §10.4: "against stored baselines"). A re-baseline operation is not built; it is a WS6/interface addition if wanted.
- **Dedup key = the underlying change.** Same subscription + event type + scope + rule version + delta signature. A re-observed identical change is the same event (E39); a genuinely different delta is a new event. The cooldown (1 h per subscription/event type) gates the follow-up investigation AND the notification: a same-type event inside the cooldown is recorded as `cooldown_suppressed`, not investigated or notified.
- **Failed observations are gaps.** A failed collection persists a failed observation row (audit trail), updates `last_attempted_at` (never `last_successful_at`), never runs the detector, and never produces a zero or a "no change". After 3 consecutive failed observations the subscription auto-pauses with the reason recorded (§10.6: pause when a source is unavailable); resume re-attempts collection.
- **Missing baseline pauses, it does not activate blind.** A subscription whose baseline cannot be collected is created `paused` with `pause_reason: baseline_unavailable`; resume re-collects the baseline and only re-activates on a complete/partial baseline (§10.3).
- **Observation tasks never steal agent tasks.** The monitor worker claims by task id (`claim_task`, new store primitive) after selecting kind `monitor_observation` tasks; `claim_next` is never used for observations. The follow-up task is claimed the same way before the runtime runs it.
- **Follow-up tasks are ordinary WS2 tasks.** Subject kind `monitor_event_investigation`, objective text carrying the event + mint, default success criteria (the evaluator's keyword-mapped investigation criteria), bounded budgets (12 actions / 24 tool calls). The runtime's deterministic planner investigates with the fake/real starter; no runtime change was needed.
- **Notifications are composed from persisted facts only.** `compose_notification` takes the event + the follow-up task result; the numbers, refs and rule come from the event record. The LLM's role is the investigation report, never the trigger. The existing formatter's M4/Signal A refusal is preserved (a forbidden trigger raises in `compose_notification` too).
- **Catch-up policy.** When the worker was down for more than a cadence, the tick enqueues one observation and re-anchors the schedule to now + cadence instead of flooding the queue with stale slots.
- **Per-owner cap.** 20 active/paused subscriptions per owner, bounding provider spend from unbounded hourly monitors.

## Tests

Commands (repo venv; live route C files excluded per the standing freeze rule):

- Standard suite (live files excluded):
  `~/workspace/tailproof/.venv/bin/python -m pytest tests -q --ignore=tests/integration/test_route_c_live.py --ignore=tests/integration/test_route_c_accuracy_live.py --ignore=tests/integration/test_ws1_live_postgres.py --ignore=tests/integration/test_ws3_live_postgres.py --ignore=tests/integration/test_ws5_live_postgres.py -p no:cacheprovider`
  → **1,364 passed / 4 skipped / 1 warning, 1 failed** — the 1 failure is the KNOWN pre-existing flaky `test_connect_via_proxy_issues_connect_and_tunnels` (passes standalone 1/1 and 29/29 in-file on re-run; same timing race as in the WS3/WS4 reports; WS5 touches no websocket/capture code). Baseline at `596040c`: 1,314 passed / 4 skipped / 1 warning, 0 failures. Total test count grew 1,314 → 1,365 (+51 new WS5 unit/backend tests, all passing in this run); the single failure is the pre-existing flaky test, not a new test.
- Live-Postgres suite (scratch DB, local PostgreSQL 16):
  `TAILPROOF_LIVE_POSTGRES=1 DATABASE_URL=postgresql://tailproof:<redacted>@127.0.0.1:5432/tailproof ~/workspace/tailproof/.venv/bin/python -m pytest tests -q --ignore=tests/integration/test_route_c_live.py --ignore=tests/integration/test_route_c_accuracy_live.py -p no:cacheprovider`
  → **1,374 passed / 1 skipped / 1 warning, 0 failures** (baseline 1,321/1/1; +53 = 51 WS5 unit/backend tests + 2 new live-gated tests).
- WS5 files alone: **53 new tests, all passing** (pure logic 22, Postgres fake-connection 4, service 25, live-Postgres 2).
- Environmental note: the scratch `tailproof` role password was reset to a fresh scratch-only value for this run (local PostgreSQL 16 cluster `16/main` on 127.0.0.1:5432, scratch DB `tailproof`; localhost only, never production).

## Runtime evidence

End-to-end threshold crossing (fixture reports, deterministic planner, fake starter + polling store — zero live calls):

- Subscription created with a complete baseline (boundary liquidity $500, 1 pool, identity HIGH).
- Tick at +1 h enqueues 1 observation task; the worker claims it by id and processes it: current observation boundary liquidity $200.
- Detector emits 1 event: `liquidity_change`, delta −$300 (−60.00%), rule `liquidity_change_pct threshold_pct=50 (rule ws5-1)`, baseline + current observation refs, dedup key `subscription:liquidity_change:pool:ws5-1:-300`.
- One follow-up task created (idempotency `monitor-event-task:<event_id>`), claimed and run through the WS2 runtime: task `completed`, investigation id attached, result summary + unknowns carried into the notification.
- Notification persisted `sent` (attempts 1, delivered_at set), alert detail carries $500 → $200, both observation refs, the agent follow-up summary and the remaining unknowns.
- Restart survival: a new `MonitorService` over the same store re-running the tick enqueues nothing (slot already advanced; idempotency key returns the original task).
- Duplicate re-observation of the identical change creates no second event and no second notification; a further move inside the cooldown is recorded `cooldown_suppressed`; after the cooldown a new event notifies again.
- Failed observation: no event, `last_successful_at` still points at the baseline, gaps recorded; 3 consecutive failures auto-pause the subscription.

## Provider usage

Zero live CoinGecko calls; zero live calls of any kind. All observations in tests come from fixture reports through the scripted `FakeCollector`, or from the `EngineObservationCollector` against a fake starter + polling store. The default collector in production goes through the app's budget-gated investigation starter (same choke point as `POST /api/investigate`), so observations are subject to the existing breaker accounting; per-request CoinGecko accounting (acceptance 52) is still not implemented (pre-existing gap).

## Remaining gaps

- **Live liquidity movement is not observable through the current engine.** `current_reserve_in_usd` is verified unreliable; boundary liquidity is a fixed-point re-measurement. A live current-liquidity source (e.g. a CoinGecko pool-state poller) is new provider work, out of WS5 scope — the detector documents this on every liquidity event instead of pretending otherwise.
- **No worker loop is wired in production.** `run_due` / `run_next_observation` / `process_pending_follow_ups` are services awaiting a scheduler + worker caller, exactly like the WS2 runtime's `run_next` (WS6 wiring; a cron-style tick caller is the expected shape — no in-process timers are introduced here by design).
- **No routes.** Subscription/event/notification reads and lifecycle operations are service methods; HTTP/Telegram/API/MCP exposure is WS6. Public exposure stays gated on founder decision 6 (authenticated, tenant-isolated access); the service enforces owner-scoped reads only at the call sites that pass an owner.
- **No re-baseline operation.** The baseline is fixed at creation; a re-baseline (or rolling baseline) is a WS6/interface addition if wanted.
- **Observation cost.** Each scheduled observation is a full engine investigation through the budget-gated starter (~15 CoinGecko calls per run as previously measured, not an enforced cap). Hourly cadence × subscriptions is bounded by the per-owner cap (20) and the breaker, but per-observation cost accounting (52) is still not implemented.
- **Notification channels.** In-app delivery is the persisted record. Telegram delivery exists (`TelegramNotifier` over the existing `send_alert` seam) but needs a subscription `telegram_chat_id` and a wired bot API; no chat-id mapping store exists yet (WS6).
- No production deployment or live verification (deployment is a separate founder decision).

## Commit / PR

- Branch `feat/ws5-monitoring`, worktree `~/workspace/tailproof-ws5-agent`, base `origin/main` `596040c` (verified before writing code).
- Commit: `aeec684` (11 files, worktree clean, NOT pushed, no PR, no merge, no deploy). Branch `feat/ws5-monitoring` HEAD is `aeec684`; merge-base `596040c` = origin/main.
- **Independent verification (coordinator's own runs, not the implementer's) + test-only fix:** standard suite **1,365 passed / 10 skipped / 1 warning, 0 failures**; live-Postgres suite (scratch DB) **1,374 passed / 1 skipped / 1 warning, 0 failures** (twice in a row). The 10 skips are fully explained: 1 live-engine test + 9 live-Postgres-gated (incl. the 2 new WS5 live-gated tests); baseline at `596040c` was 1,314/8. The implementer's reported "4 skipped" does not match these runs — pass counts agree exactly (1,364 + 1 flake = 1,365); the skip-count discrepancy is a reporting difference, not a missing test. One real defect was found and fixed during verification: `test_ws5_monitoring_surface_on_real_postgres` failed once in 4 full live runs — the test captured `now` at start but enqueued with a wall-clock `available_at`, so a second-boundary tick made `available_at > now` and `claim_task` spuriously refused (same time-brittle class as the WS1 21-test fix). Test-only fix, commit `2d24ca9` (pins `available_at=now` on the enqueue; no production code touched, no assertion weakened or removed); the WS5 live file then passed 5/5, and both full live re-runs were green. Branch HEAD is now `2d24ca9`.
- Register entry: WS5-2026-12-05-01 (this report's companion entry in `~/workspace/pos/decision-register.md`).

## Acceptance (§17 E34–E45)

| ID | Result | Evidence |
| --- | --- | --- |
| E34 baseline established/stored | PASS | `test_create_subscription_establishes_a_complete_baseline`; baseline observation persisted with source timestamps + coverage. |
| E35 partial baseline disclosed | PASS | `test_partial_baseline_is_disclosed_not_hidden`; `baseline_status: partial` + missing list on the record. |
| E36 scheduled observation runs after restart | PASS | `test_run_due_survives_worker_restart_without_duplication`; tick is store-driven, no timers. |
| E37 deterministic threshold crossing creates an event | PASS | Pure-logic threshold tests + end-to-end service test (500 → 200 vs 50% threshold). |
| E38 event references baseline + current evidence | PASS | Event carries both observation ids, delta + units, rule/version, dedup key; asserted in the end-to-end test. |
| E39 duplicate event deduplicated | PASS | `test_duplicate_event_is_deduplicated`; same dedup key returns the existing event, no second notification. |
| E40 event starts agent follow-up without a user prompt | PASS | End-to-end test: follow-up task created + run through the WS2 runtime, `completed`, investigation id attached. |
| E41 agent investigates event context and reports evidence | PASS | Follow-up result summary + unknowns composed into the notification; runtime result asserted. |
| E42 failed provider call does not create a false zero/change | PASS | `test_failed_observation_is_a_gap_not_a_change` + pure-logic `test_failed_observation_never_creates_an_event`; missing values are never compared. |
| E43 cooldown prevents repeated alert spam | PASS | `test_cooldown_prevents_repeated_alert_spam`; same-type event inside 1 h is `cooldown_suppressed`; re-notifies after the cooldown. |
| E44 pause/cancel prevents future scheduled work | PASS | `test_pause_and_cancel_prevent_future_scheduled_work` + `test_enqueued_observation_for_paused_subscription_is_skipped`. |
| E45 notification delivery persisted and retry-safe | PASS | `test_threshold_crossing_...` (persisted `sent`) + `test_notification_failure_is_persisted_and_retry_safe` (failed → retry → sent, attempts 2, no re-send). |

All twelve E34–E45 PASS. No acceptance ID failed or not verified.
