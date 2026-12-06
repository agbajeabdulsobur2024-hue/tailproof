# Tailproof — Assistant Asynchronous Turns

**Status (6 Dec 2026, master-closure integration branch
`fix/master-closure-integration`):** the async API now EXISTS, implemented
by workstream A1 (D-INT-2) and merged here — unmerged to `main`,
undeployed. This document is reconciled against the A1 contract
(`~/workspace/tailproof-four-tracks/master-closure-2026-12-06/a1/ASYNC_API_CONTRACT.md`,
which governs; this document summarises it). The PENDING flags from the
E refresh are removed. §1 below still describes the behaviour of the
DEPLOYED app (synchronous, `8554a5b`); §4 describes the merged-but-
undeployed async API.

## 1. Current behaviour (verified against `backend/main.py` at `8554a5b`)

`POST /api/assistant` is **synchronous**: the HTTP request blocks until
the turn completes, and the response carries the finished turn. There is
no turn id, no 202, no polling endpoint, and no server-sent-events or
websocket stream for turns.

Request: `{"session_id"?, "message", "mint"?, "investigation_id"?,
"retry"?}`. Response: `{"session_id", "reply", "tool_calls",
"tool_results", "plan", "interpretation", "evidence_refs", "provider",
"fallback", "fallback_reason"}`.

Routing inside the turn (`backend/main.py:891-970`,
`backend/assistant_tasks.py`): investigation objectives become durable
WS1 tasks run by the WS2 runtime in the background; general questions and
report-grounded follow-ups use the legacy single-turn path
(`handle_assistant` in `backend/assistant.py`). The durable-task path is
backgrounded at the *task* level — the HTTP turn that created the task
still runs synchronously through `route_assistant_turn` and returns the
turn's reply, not a task handle to poll.

Turn timing (observed, not a guarantee):

- Clean Groq turn: ~3.28 s (evidence question, 4 Dec 2026).
- Groq turn with a 429 retry: ~13.5 s.
- Run-3 follow-ups: 2.0 s (mint-less refusal) to 28.6 s (direct-backend
  Q1, Groq, real tool calls). Run 3 step B took 13.87 s — over the <5 s
  follow-up target, because the LLM attempt timed out before the fallback.
- Groq re-proof follow-up (6 Dec ~10:44 WAT): 4.13 s, within target — the
  budget fix improved this. The <5 s target has NOT been re-proven across
  a full follow-up sequence.
- Back-to-back fallback turns: 7–43 s (deterministic answers are ~0.5–2 s;
  the long ones are failed LLM attempts + retries before fallback).
- D-INT-2 (High, open): assistant turns are slow/variable, 2 s–180 s+
  (timeouts observed at the server level).

## 2. The proxy ceilings (D-INT-1 fixed, D-INT-2 open)

| Ceiling | Value | Where | Status |
|---|---|---|---|
| Dev-server / production rewrite proxy timeout | 30 s (`proxyTimeout: 30000`, Next.js 16.5.0 default) | `web/next.config.ts` on `main` | D-INT-1 root cause. Reproduced in production mode: slow stub (35 s) + stock build → 500 in 30.02 s. |
| Same, after fix | 120 s (`experimental.proxyTimeout: 120_000`) | `web/next.config.ts` on `feat/proper-frontend` only — **NOT on `main`** | D-INT-1 FIXED + VERIFIED (with limitation): same stub → GET 200 and POST 200 in 35.01 s, zero proxy failures since restart vs 4 before. Ships with the frontend merge. Limitation: no turn this session took >30 s, so ">30 s turn no longer 500s" was not directly re-proven live. |
| Beyond 120 s | Still 500 at the proxy | Both branches | **D-INT-2 territory (OPEN).** Raising the ceiling did not remove it. |

Consequence: any turn slower than the proxy ceiling fails at the proxy
with a 500 even though the backend may still complete the turn. The user
sees a failure; the work may have happened anyway. This is the largest
backend item in the remaining-work register (architecture, not a patch).
The async API in §4 removes the symptom for web turns: creation returns
202 in milliseconds and completion arrives via polling, so no turn
depends on a single HTTP request living longer than the ceiling. The
sync path keeps the ceiling; the `proxyTimeout: 120_000` fix (frontend
branch only) stays as its interim mitigation.

## 3. What an async design must provide (requirements, not a contract)

These are the requirements D-INT-2 imposes on the A1 contract. They are
stated here so the contract can be checked against them; they do not
prescribe the contract's shape.

1. **A turn handle:** submitting a question returns promptly (202 or a
   turn/job id) instead of blocking for the whole turn.
2. **A poll/read path:** the client can read turn status and the finished
   reply (progress, partial tool trace, final answer) without re-asking.
3. **Transcript integrity:** the turn's entries land in the stored
   per-investigation transcript exactly once, in order, including turns
   that outlive the HTTP request that started them (D7 supersede rules
   still apply: `retry: true` supersedes the old assistant entry instead
   of duplicating the user entry).
4. **Provider-failure honesty:** a turn that falls back must still say so
   (`provider: deterministic-fallback`, `fallback_reason`), and a turn
   that times out server-side must not be presented as answered.
5. **Budget compatibility:** the Groq 8,000 TPM prompt budget and the
   two-round tool loop are unchanged; async must not become a way to run
   unbounded turns (tool-call/time/retry budgets still enforced).
6. **Session semantics preserved:** `session_id` continuity, the additive
   comparison slots A/B (never rebound primary slot), mint-less
   follow-up resolution (D-A4), and the D-A6 "What about X" guard must
   behave identically under async.
7. **Proxy-proof:** no turn may depend on a single HTTP request living
   longer than the proxy ceiling.

## 4. The A1 async-turn contract (implemented, master closure)

Governing reference:
`~/workspace/tailproof-four-tracks/master-closure-2026-12-06/a1/ASYNC_API_CONTRACT.md`
(plus `ADR.md` in the same directory for why WS1 tasks were reused and
why no second queue/table was built). Summary — the contract file wins
over this summary on any discrepancy:

- **Create:** `POST /api/assistant` with `"async_turn": true` creates one
  WS1 durable task (`subject.kind == "assistant_turn"`, objective = the
  user's message) and returns **202 immediately** with the turn view
  (`turn_id` = the WS1 task id, 32-char hex; `state: "queued"`;
  `result: null`; `error: null`). The sync path is unchanged — without
  `async_turn` the same endpoint returns 200 inline. Validation
  (422/404) happens before any turn is created, identically on both
  paths. Optional `"idempotency_key"` (body) or `Idempotency-Key`
  (header, wins): re-creating with the same key returns 202 with the
  original turn view, same `turn_id`, router never executed twice.
  Scope is the turn owner (session for anonymous, tenant for
  authenticated).
- **Execution:** a background daemon worker thread claims the turn and
  executes the existing router (`route_assistant_turn`, unchanged) under
  the WS1 lease, driving planning → validating → executing → evaluating
  → completed/failed. A heartbeat thread renews the 60 s lease while
  the turn runs. The worker checkpoints `{"stage": "started"}` before
  executing and `{"stage": "completed", "response": …}` immediately
  after the router returns — so a re-claim with stage `started` fails
  honestly (`interrupted`) without executing, and a re-claim with stage
  `completed` completes from the stored response without executing.
  Retries are bounded by WS1 (`max_attempts` 3, dead-letter → terminal
  failure). **One active turn per session:** a second create while one
  runs returns **409** `{"detail": {"error": "turn_already_active",
  "message": ..., "active_turn_id": ...}}` — flow control, not a
  failure; the frontend disables send (or holds the message) while a
  turn is active, and polls `detail.active_turn_id` on 409.
- **Poll:** `GET /api/assistant/turns/{turn_id}` → 200 with the turn
  view; 404 when unknown or when the id names a task that is not an
  assistant turn. `state` is `queued` / `running` / `needs_input` /
  `completed` / `failed` / `cancelled` (projection of the WS1
  `task_state`, also returned verbatim); `partial` tasks are served as
  `completed`, the partial-ness inside the result. While running,
  `result` is null; once completed, `result` is the full assistant
  response dict, identical in shape to the sync 200 response
  (`reply`, `tool_calls`, `evidence_refs`, `provider`, `fallback`,
  `plan`, `tool_results`). Polling never executes tools; poll every
  1–2 s until terminal; **no client-side timeout**. A failed turn
  carries `error: {"kind": "turn_failed" | "interrupted", "message":
  ...}` and is terminal — never retried server-side, never resumed.
  When the turn started an investigation task, it completes with the
  acknowledgement reply and `task_id` set; the investigation keeps
  running as its own task, and progress comes from a follow-up turn.
- **List / reload recovery:** `GET /api/assistant/turns?session_id=…`
  (session id required, 422 when absent; `limit` default 20, clamp
  1–100) lists the session's turns newest first. The frontend persists
  `turn_id` alongside `session_id` and, on load, polls the stored turn
  (completed → render `result`; failed → honest error + offer retry;
  queued/running → resume polling; 404 → clear the id, offer re-send)
  or falls back to listing the session's turns.
- **Restart recovery:** `recover_tasks` at startup plus a startup sweep
  — interrupted turns fail honestly, checkpoint-completed turns
  complete from the stored response, never-started turns respawn (they
  never executed). The same honest-fail repair runs on the poll/create
  read path, so a stalled turn never blocks a session forever.
- **What did NOT change:** the router, fallback, tool execution,
  tool-call recording, transcript (D7), comparison slots, and
  investigation-task routing are untouched. No new endpoints for tasks,
  subscriptions, or investigations. No migration — turns live in the
  existing WS1 task tables; sessions gain one `current_turn_id` key
  inside the existing session JSON. No client cancel endpoint in this
  milestone. One known limitation: if a worker dies after
  `investigate_token` started an engine investigation but before the
  turn completed, the investigation record exists while the turn fails
  honestly — the plan's duplicate-investigation guard prevents a second
  engine run on re-send.

### Requirements check (§3 vs the contract)

All seven §3 requirements are met by the contract above: (1) turn handle
— 202 + `turn_id`; (2) poll/read path — `GET /api/assistant/turns/{id}`
+ list, 1–2 s cadence, terminal states, `result: null` while running;
(3) transcript integrity — the turn's entries land exactly once, inside
the worker, and polling cannot duplicate those writes; (4)
provider-failure honesty — `fallback` / `fallback_reason` render exactly
as for sync replies, and failed turns surface `turn_failed` /
`interrupted` honestly; (5) budget compatibility — the Groq 8,000 TPM
prompt budget and the two-round tool loop are unchanged (the router is
untouched); (6) session semantics preserved — `session_id` continuity,
comparison slots, mint-less follow-up resolution (D-A4), and the D-A6
guard behave identically under async (same router); (7) proxy-proof —
creation returns in milliseconds and completion arrives via polling, so
no turn depends on one long-lived request. Two items remain
unproven-by-construction and are stated honestly in the contract: no
live turn over 120 s was run (the boundary claim rests on the
construction + the heartbeat proven with a 2 s lease + 5 s turn), and
there is no live-Postgres turn test yet (follow-up F-A1-2).

## 5. Related open items

- **D-INT-2 (High, backend):** async/polling architecture — IMPLEMENTED
  on the master-closure integration branch (A1, §4 above); merge and
  deploy still owed, plus a live 202 → poll → completed check once
  deployed.
- **D-INT-3 (Medium, backend):** deterministic fallback dumps the generic
  report for out-of-scope questions ("What about BONK" → ABR dump) —
  IMPLEMENTED on the integration branch (workstream A2/A3); merge and
  deploy still owed, plus a live re-proof of the fix once deployed.
- **D-INT-4 (Low, backend):** live Groq turn records `tool_calls: []`
  while citing tool facts (recording gap) — IMPLEMENTED on the
  integration branch (workstream A2/A3); merge and deploy still owed.
- **D-INT-5 (Observation):** Groq 8k TPM rate limits hit
  (`rate_limit_hits` 3→4 during integration verification). Provider
  constraint; $0 rules out a higher tier. Design around it: live calls
  must be spaced (~1 turn/min) for reliable Groq turns; back-to-back
  turns exceed the budget (3 turns ≈ 25,000 tokens in 90 s vs 12,000
  allowed).
- **Step M (deliberate provider failure):** never deliberately induced. No
  mechanism exists to block a provider from outside the deployment. Needs
  a founder/deployment action: temporarily break one provider on the API
  service, run a turn, restore it.
- **Latency target:** <5 s follow-up target re-proven once (4.13 s, Groq
  re-proof), not across a full follow-up sequence.
