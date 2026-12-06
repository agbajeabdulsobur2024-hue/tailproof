# Tailproof — Assistant Asynchronous Turns

**Status (6 Dec 2026, HEAD `8554a5b`):** no async/polling API exists. This
document describes the current synchronous behaviour exactly, states what
is missing, and flags every forward-looking section PENDING the A1
async-turn contract
(`~/workspace/tailproof-four-tracks/master-closure-2026-12-06/a1/ASYNC_API_CONTRACT.md`),
which did not exist at the time of writing. **Do not invent the async
API from this document** — the contract, when it lands, governs; this
document must then be reconciled against it.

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

## 4. PENDING — the A1 async-turn contract (do not invent)

The following are **explicitly PENDING** the A1 contract file
(`.../master-closure-2026-12-06/a1/ASYNC_API_CONTRACT.md`), which did not
exist when this document was written:

- The async endpoint(s): paths, methods, request/response shapes, status
  codes (e.g. whether submission is 202, what the turn handle is called).
- The poll/read path: endpoint, polling cadence, terminal states, and
  what a poll returns while the turn is running.
- Timeout and retry semantics: server-side turn timeout, client retry
  rules, and what happens to a turn whose client disconnects.
- Whether investigation-objective turns (durable WS1 tasks) and
  follow-up turns share one async shape or two.
- The migration path: whether `POST /api/assistant` stays synchronous,
  gains an async mode, or is superseded — and what the frontend changes
  to (the `proxyTimeout: 120_000` fix stays as the interim mitigation
  either way).

Until the contract lands, the synchronous behaviour in §1 is the API.
Any implementation built from this document alone would be guessing.

## 5. Related open items

- **D-INT-2 (High, backend):** async/polling architecture. Implementable
  now (design + build) once the A1 contract exists.
- **D-INT-3 (Medium, backend):** deterministic fallback dumps the generic
  report for out-of-scope questions ("What about BONK" → ABR dump).
  Backend fix; should land before submission (user-visible).
- **D-INT-4 (Low, backend):** live Groq turn records `tool_calls: []`
  while citing tool facts (recording gap).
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
