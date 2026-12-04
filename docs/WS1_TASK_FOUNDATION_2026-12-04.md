# WS1 — Durable Task Foundation: Implementation Report

- **Date:** 4 December 2026 (~21:45–22:05 WAT)
- **Authorisation:** Founder, 4 Dec 2026 ~21:44 WAT — "Have Muse begin
  with task model/persistence and the state machine, then build the
  queue, leases and recovery on top of those foundations. Do not let
  it jump straight into the agent loop." (dependency-ordered WS1
  sequence, 9 steps; out-of-scope list as specified).
- **Spec:** `~/workspace/user/files/Tailproof_Product_and_Technical_Implementation_Specification.docx`
  (§12 WS1, §7.1, §5.1, §13, §14) + `TAILPROOF_AUTONOMOUS_AGENT_ARCHITECTURE_AND_ACCEPTANCE_SPEC.md`
  (§16 WS1, §17 D26–D33) + WS0 mapping
  (`~/workspace/tailproof-four-tracks/agent-spec/WS0_CURRENT_STATE_MAPPING_2026-12-04.md`).
- **Repo basis:** `origin/main` = `f7966a2` (worktree
  `~/workspace/tailproof-ws1-agent`, branch `feat/ws1-durable-tasks`).
  **Note:** `origin/main` moved to `80eb98a` during this work
  (identity-strip removal, frontend-only, register MG-2026-12-04-19).
  This branch is backend-only; rebase onto `80eb98a` at merge time —
  no conflicts expected.
- **Status:** IMPLEMENTED + TESTED. Not merged, not pushed, not
  deployed (merge/deployment need the founder's separate go-ahead).

## Scope — the founder's 9 steps, in order

1. **Task model and persistence** — canonical task record
   (`task_id`, objective, owner, subject, success criteria,
   constraints, budgets, requested output, source, idempotency
   key, state, result, error, checkpoint, attempts, timestamps).
2. **Central task state machine** — all 13 specified states,
   centrally validated transitions, terminal states with no
   outgoing transitions.
3. **Durable queue and task claiming** — queue storage, atomic
   claiming, worker consumption; two workers cannot claim the
   same task.
4. **Leases and heartbeats** — worker ownership, lease expiry,
   abandoned-work detection.
5. **Checkpoints and action persistence** — execution progress
   and completed actions persisted; safe recovery points.
6. **Idempotency and duplicate prevention** — no duplicate
   actions, results or notifications, including after retries
   or restarts.
7. **Retries, cancellation and dead-letter handling** — bounded
   retries with deterministic backoff, cancellation, terminal
   failure handling.
8. **Restart recovery** — expired leases reclaimed, in-progress
   actions reconciled, unfinished tasks resumed from checkpoints.
9. **Task operations** — shared create / retrieve / status /
   cancel / recovery operations for WS2 and the interfaces.

## Files

| File | Change |
| --- | --- |
| `backend/tasks.py` (new) | Task model + state machine. Pure logic, no I/O. `TRANSITIONS`, `new_task`, `validate_transition`, `transition_record`, `reset_for_recovery` (privileged recovery-only reset, documented). |
| `backend/store.py` | Extended `_SCHEMA` (+3 tables), `Store` protocol (+16 methods), `MemoryStore` + `PostgresStore` implementations. Atomic ops: `SELECT ... FOR UPDATE SKIP LOCKED` claim, compare-and-swap transition (`ANY` state guard), `ON CONFLICT DO NOTHING` action idempotency. |
| `backend/task_service.py` (new) | `TaskService`: create/get/list/transition, claim, heartbeat, checkpoint, record actions, complete/partial/fail, fail-attempt (retry/dead-letter), cancel, `recover()`, `queue_stats()`, `list_dead_letters()`, `recover_tasks()` startup entry point. Lease enforcement on every worker-facing mutation. |
| `backend/main.py` | `create_app` runs `recover_tasks(store)` at startup (best-effort, never fails startup); `/health` gains an additive `"queue"` key (depth, oldest pending, expired leases; `{"status": "unavailable"}` when the store has no queue support). No routes added. |
| `tests/unit/test_ws1_task_model.py` (new) | 11 tests: record shape, validation, full transition matrix (every legal transition allowed, every illegal one rejected). |
| `tests/unit/test_ws1_task_service.py` (new) | 23 tests on MemoryStore: all 9 gate conditions, real-thread concurrency, restart simulation, backoff/dead-letter, cancel, recovery details. |
| `tests/unit/test_ws1_postgres_tasks.py` (new) | 9 tests on PostgresStore via a faithful fake connection emulating the exact SQL semantics + assertions on the atomicity SQL (`FOR UPDATE SKIP LOCKED`, `ANY` guard, `ON CONFLICT DO NOTHING`). |
| `tests/unit/test_ws1_recovery.py` (new) | 3 tests: startup recovery via `create_app`, recovery failure never fails startup, `/health` queue key + graceful degradation. |
| `tests/backend/test_store_schema.py` | `EXPECTED_TABLES` extended with the 3 new tables (schema regression test pins the exact set). |

## Data changes / migrations

- **Schema extension only** — 3 new tables appended to `_SCHEMA`
  (`tailproof_tasks`, `tailproof_task_queue`,
  `tailproof_task_actions`). The 4 existing tables are untouched:
  no migration, no rewrite, no record format change. Existing
  investigation/session/comparison/transcript records remain
  intact (gate 9, test-guarded on both stores).
- The schema regression test (`test_store_schema.py`) was updated
  for the new table set; a SQL comment initially placed inside
  the `_SCHEMA` string broke its statement splitter and was moved
  to a Python comment above the string.

## Design decisions (recorded, not invented)

- **Claim accepts any non-terminal task state.** First found as a
  bug during testing: after a failed attempt the task keeps its
  working state (e.g. `executing`) while the delivery returns to
  `pending`; the first claim implementation required `queued` and
  stranded the task. Re-claim now leaves a working state alone
  (resume from checkpoint) and moves `queued → planning` only on
  first claim. Terminal/missing tasks still cause the delivery
  to be marked cancelled and skipped.
- **Recovery reset is privileged, not a transition.**
  `reset_for_recovery` bypasses `validate_transition` by design
  and is documented as recovery-only: the state machine governs
  worker behaviour; recovery is a system-level reset of work a
  dead worker abandoned. Only `TaskService.recover()` /
  store `reclaim_lease` use it, only for non-terminal tasks,
  checkpoint preserved.
- **Owner is a minimal opaque string** (e.g. `telegram:12345`).
  Founder decision #6 (authorisation/tenant model) is still
  pending: WS1 records the owner and enforces it only as an
  ownership match on cancel. No tenant isolation, no auth model
  invented. Public API/MCP exposure remains gated.
- **One delivery row per task** (`delivery_id == task_id`):
  retries reuse the row (attempts increment); double-enqueue is
  a no-op that never resets an in-flight delivery.
- **One action row per (task, action_id)** (row id
  `task_id:action_id`): recording the same action twice returns
  the original with `created=False`.
- **Bounded retries:** `max_attempts` default 3, deterministic
  backoff `base * 2**(attempt-1)` capped at 300 s (default base
  5 s). Exhaustion → dead letter + task `failed` with
  `dead_letter` error; never silently retried, never silently
  dropped.
- **Lease enforcement:** every worker-facing mutation
  re-reads the task and the delivery; a lost/expired lease or a
  terminal/cancelled task raises `LeaseLostError` and the worker
  must stop. A cancelled task never executes new actions (D32).
- **No routes, no planner, no evaluator, no monitoring, no MCP,
  no auth model** — WS2/WS5/WS6 scope, explicitly not started.

## Tests

- **Full suite: 1,184 passed, 4 skipped, 1 warning, 0 failures**
  (41.82 s, live files excluded, `TZ=Africa/Lagos`).
  Baseline before WS1: 1,138 passed / 4 skipped / 1 warning.
  **46 new WS1 tests, all passing.** The 1 warning is the
  pre-existing Starlette/httpx deprecation.
- WS1 tests: `test_ws1_task_model.py` 11, `test_ws1_task_service.py`
  23, `test_ws1_postgres_tasks.py` 9, `test_ws1_recovery.py` 3.
- No live CoinGecko calls. No Postgres available in this VM, so
  Postgres behaviour is verified against a faithful fake
  connection (exact SQL semantics) + real-thread MemoryStore
  concurrency tests; a live-Postgres run is still owed before
  production (see remaining gaps).

## Runtime evidence

- Suite run: 1,184 passed / 4 skipped / 1 warning (see above).
- Concurrency: 8 threads claiming 1 task → exactly 1 winner;
  5 threads × 5 tasks → each task claimed exactly once.
- Restart simulation: worker claims → executing → checkpoint →
  process "dies" → new `TaskService` over the same store →
  `recover()` reclaims the lease → task `queued` with checkpoint
  intact → re-claim resumes; completed actions not duplicated.
- Startup: `create_app` with a seeded orphaned task recovers it
  to `queued`/`pending` before serving; `/health` reports
  `queue.pending/claimed/oldest_pending_at/expired_leases`.

## Provider usage

Zero. No CoinGecko, Helius, Birdeye, Groq or any live calls in
this workstream. All tests use fixtures/mocks/in-process stores.

## Acceptance — D26–D33 (agent spec §17)

| ID | Result | Evidence |
| --- | --- | --- |
| D26 Task persists after API process restart | PASS | `test_create_persist_transition_and_restart_keeps_task` (new `TaskService` over the same store); `test_create_app_recovers_orphaned_task_at_startup`. |
| D27 Task persists after worker restart | PASS | `test_worker_restart_resumes_from_checkpoint_without_loss` (new service instance, same store, checkpoint intact). |
| D28 Expired lease is reclaimed safely | PASS | `test_expired_lease_reclaimed_and_task_requeued`; `test_reclaim_lease_and_cancel_delivery` (Postgres fake); recovery is idempotent. |
| D29 Completed action is not duplicated after recovery | PASS | Restart test re-records `act-1` → `created=False`, action list unchanged. |
| D30 Duplicate queue delivery is idempotent | PASS | Idempotent create (owner-scoped key), double-enqueue no-op, duplicate action record no-op, on both stores. |
| D31 Concurrent workers cannot corrupt task state | PASS | 8-thread single-task claim → 1 winner; 5-thread distribution → each task once; CAS transition loses cleanly on stale state. |
| D32 Cancelled tasks do not continue executing new actions | PASS | Cancel queued → claim skips it; cancel claimed → heartbeat/record/complete all raise `LeaseLostError`. |
| D33 Outbox/queue writer and consumer proven operational end-to-end | PASS | Enqueue → claim → heartbeat → finish flow on both stores; `queue_stats` observability; startup recovery exercises the full cycle. |

Founder's 9 gate conditions: all 9 demonstrated by the tests
above (create/persist/transition; no double-claim;
leases/heartbeats; safe lease recovery; restart keeps unfinished
tasks; checkpoints resume; no retry duplication;
cancel/dead-letter; existing records intact).

## Remaining gaps / not verified

- **Live Postgres run not performed** (no Postgres in this VM):
  the SQL was verified against a faithful fake, not a real
  server. Before production, run the suite with
  `TAILPROOF_LIVE_POSTGRES=1` + a scratch `DATABASE_URL`
  (the `test_store_schema.py` live gate exists for this).
- **No production deployment or live verification** — merge,
  push and deploy need the founder's separate go-ahead.
- **Branch base is one commit behind `origin/main`** (`f7966a2`
  vs `80eb98a`, strip removal, frontend-only): rebase at merge
  time.
- **Founder decisions #1–#7 (spec §13) still pending** — WS1
  does not depend on them except #6 (owner/tenant model),
  which is flagged above as minimal and ungated for WS6.
- **WS2 is unblocked by this work** (task store, leases,
  checkpoints, recovery all exist); the iterative runtime,
  planner, validator, evaluator and budgets are WS2 scope and
  were not started.
