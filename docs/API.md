# Tailproof — API Reference

**Verified against:** `backend/main.py` (1,686 lines) on `main` HEAD `8554a5b`,
6 Dec 2026 (master-closure workstream E). Every route below was checked
against the route decorators in that file — **32 routes**, not 34 (the
frontend audit's "34" counted the logging middleware as a route; the
integration closure §2 corrected this). Frontend-caller status was checked
against both the deployed old frontend (`main`, `web/`) and the proper
frontend branch (`feat/proper-frontend`, `979eafa`, unmerged).

**What this document is not:** it does not describe the async-turn contract
— no async/polling API exists yet (see `docs/ASSISTANT_ASYNC_TURNS.md`,
which flags the async sections PENDING the A1 async-turn contract). It
does not describe the comparison-context contract — comparison slots are
set server-side only (see §4 below and the C1 comparison-context contract,
PENDING at the time of writing).

## 0. Conventions

- **Base URL (production):** the API service `tailproof` on Railway,
  public domain `https://tailproof-production.up.railway.app`. The web app
  proxies `/api/*` to it (Next.js rewrites, `API_INTERNAL_URL`).
- **Open routes** (investigations, assistant, comparisons, auth, health)
  need no bearer token. Sessions are identified by `session_id`, carried
  in the request/response body — there is no cookie or header session.
- **Gated routes** (tasks, subscriptions, events, Telegram link) are the
  WS6 public API (founder decision 6): the surface must be explicitly
  enabled (`TAILPROOF_PUBLIC_API_ENABLED=1`) AND the caller must present a
  valid bearer token (`TAILPROOF_API_KEYS`, `tenant_id:secret`). A disabled
  surface or a missing/invalid credential denies every route (decision-6
  default deny: 403 when disabled, 401 when enabled but unauthenticated).
  On the deployed app the surface is DISABLED (`public_api_enabled: false`,
  `keys_configured: 0`, live `/health` 6 Dec 2026 ~15:00 WAT) — the
  tasks/subscriptions lifecycle cannot be proven live until enablement is
  decided (founder/deployment decision). The frontend renders honest gated
  panels; it does not fake lists.
- **Envelope:** gated routes and comparisons return the shared
  response-contract envelope `{"data": ..., "meta": {...}}`
  (`backend/response_contract.py`). Open investigation/assistant routes
  return their own shapes (see below).
- **Errors:** 404 unknown id; 422 invalid mint / empty message; 400 slot
  not a completed investigation (comparisons); 503 store failure or a
  dependency not configured (OIDC, Telegram linking); 429 Groq rate limit
  surfaces as a deterministic fallback turn, not an HTTP 429 (see
  `docs/ASSISTANT_ASYNC_TURNS.md`).
- **CoinGecko spend:** only investigation starts spend calls (16 per fresh
  investigation, breaker-gated at 90% of 500,000/mo). Comparisons, assistant
  follow-ups on stored reports, and `/health` spend zero by default
  (`/health` live read only with `TAILPROOF_HEALTH_LIVE_USAGE=1`).

## 1. Health

| Route | Auth | Behaviour |
|---|---|---|
| `GET /health` | Open | `{"status": "ok", "version", "deployment": {...}, "coingecko": {"used", "limit"} \| {"status": "unavailable", "used": null}, "store": "postgres" \| "memory", "database": {"status"}, "queue": {...}, "public_api": {"enabled", "keys_configured"}, "monitoring": {...}, "worker": {...}, "scheduler": {...}, "degraded_investigations": bool}`. `deployment` (WS7 gap 65) carries the exact deployed commit SHA (`RAILWAY_GIT_COMMIT_SHA` → `TAILPROOF_DEPLOY_SHA` → build-time `backend/VERSION` → local git HEAD → honest `"unknown"`), branch, environment, Railway ids, and behaviour flags — names and booleans only, no secrets. `worker`/`scheduler` report liveness from the shared worker's heartbeat (`"unknown"` when no heartbeat was ever written — never "healthy" by default). At 6 Dec ~15:00 WAT on deployed SHA `8554a5b`: `worker.status: "unknown"`, `tick_count: 0`, `last_tick_at: null` — the monitor worker is NOT deployed. Usage comes from the 60 s cache or the persisted snapshot ("snapshot"/"stale"), never live by default. |
| `GET /api/llm/health` | Open | LLM provider health: Groq ok/errors/`rate_limit_hits`/`too_large_hits`/`last_error`. At the Groq re-proof (6 Dec ~10:44 WAT): Groq ok, errors 0, rate_limit_hits 0, too_large_hits 0, last_error null. |

## 2. Investigations (open)

| Route | Request | Response / notes |
|---|---|---|
| `POST /api/investigate` → 202 | `{"mint", "pool"?}` | `{"investigation_id", "status": "running"}` immediately. The run happens in a background thread; the request never blocks. Invalid mint → 422. The CoinGecko budget breaker is ENFORCED on every start in the worker thread immediately before the engine is invoked: unknown usage or usage ≥90% refuses the SPEND, not the investigation — the record is created and reaches terminal `failed` carrying the breaker's plain-language reason, with zero CoinGecko calls made. Investigations take ~24 s+ live (run 3: 7.5 s). |
| `GET /api/investigations/{id}` | — | The investigation record (`running` \| `completed` \| `failed`); 404 when unknown. Report fields present only when completed; `error` only when failed. Open observation (not a failure): the run-3 report record's `solana_mint` is null and `solana_pools` is `[]` even though real Solana on-chain evidence was collected — the mint-account lookup is not populated in the report record for this path (small backend fix owed). |
| `GET /api/investigations` | `?limit=` (default 20, max 100) | Recent investigations, newest first (summary fields; summaries gain `completion_status` from classification, None until classified). |
| `GET /api/investigations/{id}/transcript` | — | Stored per-investigation transcript `{"investigation_id", "entries", "truncated"}` (superseded entries excluded, seq ascending); 404 when unknown, `[]` when it has no turns yet (D7). |

## 3. Assistant (open, synchronous — see `docs/ASSISTANT_ASYNC_TURNS.md`)

| Route | Request | Response / notes |
|---|---|---|
| `POST /api/assistant` → 200 | `{"session_id"?, "message", "mint"?, "investigation_id"?, "retry"?}` | `{"session_id", "reply", "tool_calls", "tool_results", "plan", "interpretation", "evidence_refs", "provider", "fallback", "fallback_reason"}`. Session context (current mint/investigation) persists in the store, so a follow-up never requires repeating the mint. `retry: true` re-asks the previous question: the old assistant entry is superseded instead of duplicating the user entry (D7). **Synchronous:** the HTTP request blocks until the turn completes. Turns take 2 s–180 s+; there is no turn id, no polling endpoint, and no 202. Turns over 120 s still 500 at the frontend proxy (D-INT-2, open). Investigation objectives become durable WS1 tasks run by the WS2 runtime in the background (`backend/assistant_tasks.py`); general questions and report-grounded follow-ups use the legacy single-turn path (`handle_assistant`). `provider` is `groq` on a live turn, `deterministic-fallback` otherwise; `fallback_reason` is `not_configured` or `provider_failed`. `interpretation` is present only when the deterministic path ran (null on Groq turns — code-verified, unobserved live). `plan` is `{category, categories, steps: [{tool, arguments, purpose}], gaps: [{topic, what, why}]}`. Unknown `session_id` (e.g. after a restart with the memory store) starts a fresh session rather than failing the turn; the response carries the new session id. Empty message → 422; unknown `investigation_id` → 404. |

## 4. Comparisons (open)

Stored-report comparison only: zero CoinGecko calls, zero re-investigation.
All comparison responses use the envelope; `meta` carries the cached
CoinGecko budget status (reported only — the breaker does not gate
comparisons) plus `coverage` ("Two stored investigation reports compared
as measured; no fresh data was fetched and no investigation was re-run"),
`limitations` (comparability warnings), and `evidence` (the two stored
report refs).

| Route | Request | Response / notes |
|---|---|---|
| `POST /api/comparisons` → 201 | `{"investigation_a_id", "investigation_b_id"}` | The stored comparison record. 404 for an unknown id, 400 for a slot that is not a completed investigation. Reuse: an exact same-order pair returns the existing record (M-03 fix) — one comparison created live during integration verification (JOB→ABR, 201, reuse confirmed, total stays 1). No refresh endpoint exists (Tier 1 explicitly excluded). |
| `GET /api/comparisons/{id}` | — | A stored comparison; 404 when unknown. |
| `GET /api/comparisons` | `?limit=` (default 20, max 100) | Recent comparisons, newest first. |

**Comparison slots (M-01 — OPEN, needs a founder product decision).**
The assistant session carries an ADDITIVE `comparison` object (slot A /
slot B, investigation ids). The primary slot (`current_mint` /
`current_investigation_id`) is NEVER rebound for a comparison (D7
invariant). Slots are filled explicitly only — by an explicit compare
request, or by a successful `compare_tokens` tool call
(`backend/assistant.py:1044-1060`, `backend/store.py:comparison_slots`).
There is NO API to set slots from the web, so no frontend-only fix exists
for M-01: "Explain the differences" answers from slot A only, while the
UI claims it answers from the two stored reports. Either a backend seam
to set comparison slots from the web (new request fields on
`/api/assistant` or a slot-setting call), or the frontend stops claiming
two-report answers. **PENDING the C1 comparison-context contract** — when
it lands, the slot semantics here must be reconciled against it.

## 5. Tasks — public API (decision-6 gated)

Durable WS1 tasks: 13 states (`queued`, `planning`, `validating`,
`executing`, `awaiting_tool`, `evaluating`, `waiting_for_schedule`,
`waiting_for_event`, `needs_user_input`, `completed`, `partial`,
`failed`, `cancelled`; terminal: `completed`, `partial`, `failed`,
`cancelled`). Full lifecycle: `docs/AGENT_ARCHITECTURE.md`.

| Route | Request | Response / notes |
|---|---|---|
| `POST /api/tasks` → 201 | Objective + optional `success_criteria`, `constraints`, `budgets`, `requested_output`, `subject`, `idempotency_key` (`Idempotency-Key` header or body key) | The created task. |
| `GET /api/tasks` | `?limit=` | Task list (tenant-scoped; nothing is ever globally listable). |
| `GET /api/tasks/{id}` | — | One task. |
| `GET /api/tasks/{id}/progress` | — | Progress record. |
| `GET /api/tasks/{id}/result` | — | Result record. |
| `GET /api/tasks/{id}/evidence` | — | Evidence record. |
| `POST /api/tasks/{id}/continue` | — | Continues a parked task (e.g. `needs_user_input` with input arrived). Replan/continuation for a closable gap is UNPROVEN live — no CONTINUE/REPLAN decision has ever been demonstrated (run 3 finished PARTIAL with no closable gap). |
| `POST /api/tasks/{id}/cancel` | — | Cancels a task. |

## 6. Monitoring — public API (decision-6 gated)

WS5 subscriptions with deterministic baselines, scheduled observations,
deterministic threshold detection, dedup + 1-hour cooldown, follow-up
tasks, notifications. The observation loop itself runs only in the shared
monitor worker (`python -m backend.monitor_worker`), which is NOT
deployed — see `docs/MONITOR_WORKER_DEPLOYMENT.md`.

| Route | Request | Response / notes |
|---|---|---|
| `POST /api/subscriptions` → 201 | `SubscriptionCreateRequest` | The created subscription. |
| `GET /api/subscriptions` | — | Subscription list. |
| `GET /api/subscriptions/{id}` | — | One subscription. **No frontend caller** (see §9, M-13). |
| `POST /api/subscriptions/{id}/pause` | — | Updated subscription. |
| `POST /api/subscriptions/{id}/resume` | — | Updated subscription (missing baseline re-established). |
| `POST /api/subscriptions/{id}/cancel` | — | Updated subscription. |
| `GET /api/subscriptions/{id}/observations` | `?limit=` (default 20, max 100) | Observation records, newest first. |
| `GET /api/events` | — | Monitor event list. |
| `GET /api/events/{id}` | — | One event. **No frontend caller** (audit G8, agreed — the list is the surface). |

## 7. Auth + identity (open unless noted)

Auth0 tenant `tailproof` (`tailproof.eu.auth0.com`, EU), application
"Tailproof" (Regular Web App), API "Tailproof API"
(`https://tailproof/api`, RS256). Client ID (public):
`F1PlSMJ1bNPTGH2jfnfuBlWPbUoNZhRn`. Tenant user exists and is verified.
OIDC scopes default to `openid` only (recorded founder decision).

| Route | Request | Response / notes |
|---|---|---|
| `GET /api/auth/login` | `?session_id=` | Redirects to Auth0. 503 "OIDC not configured" when the client secret is not set — **F3 (OPEN)**: the stored credential is an access token for the Tailproof API audience, NOT the client secret, so the backend cannot do a live token exchange. Full web login cannot complete on the deployed backend until the client secret is set on the API service (Railway; founder-held). Until then `/signin` honestly reports "isn't set up on this deployment yet" and no button is rendered. |
| `GET /api/auth/callback` | `?code=` (+ `state`) | OIDC callback; redirects onward (M-02: failed login lands on a notice, not silently at the root). F4 (trailing-slash issuer) fixed. |
| `GET /api/auth/me` | — | The authenticated principal, or anonymous when no session. O2 re-run PASSED 6 Dec ~01:10 WAT (browser login, callback fail-closed with a real code, `/api/auth/me` anonymous). |
| `POST /api/auth/logout` | `{"session_id"?}` | Ends the session. |
| `POST /api/identity/telegram-link` → 201 | (bearer token required — decision-6 gated) | Issues a short-lived link code: `{"code", "expires_in_s", "tenant_id"}`. Code TTL 10 minutes; HMAC-SHA256 over `TAILPROOF_LINK_SECRET`. 503 "Telegram linking is not configured on this deployment" when the secret is not set. **No frontend caller** (audit G7 — needs an authenticated principal; not simulated in the frontend). The `/link` round-trip (O3) has never run live. |

## 8. Route inventory (32 routes — verified)

Counted from the `@app` decorators in `backend/main.py` at `8554a5b`:

1. `GET /health` · 2. `POST /api/investigate` · 3. `GET /api/investigations/{id}` ·
4. `GET /api/investigations` · 5. `GET /api/llm/health` · 6. `POST /api/assistant` ·
7. `POST /api/tasks` · 8. `GET /api/tasks` · 9. `GET /api/tasks/{id}` ·
10. `GET /api/tasks/{id}/progress` · 11. `GET /api/tasks/{id}/result` ·
12. `GET /api/tasks/{id}/evidence` · 13. `POST /api/tasks/{id}/continue` ·
14. `POST /api/tasks/{id}/cancel` · 15. `POST /api/subscriptions` ·
16. `GET /api/subscriptions` · 17. `GET /api/subscriptions/{id}` ·
18. `POST /api/subscriptions/{id}/pause` · 19. `POST /api/subscriptions/{id}/resume` ·
20. `POST /api/subscriptions/{id}/cancel` · 21. `GET /api/subscriptions/{id}/observations` ·
22. `GET /api/events` · 23. `GET /api/events/{id}` · 24. `GET /api/auth/login` ·
25. `GET /api/auth/callback` · 26. `GET /api/auth/me` · 27. `POST /api/auth/logout` ·
28. `POST /api/identity/telegram-link` · 29. `POST /api/comparisons` ·
30. `GET /api/comparisons/{id}` · 31. `GET /api/comparisons` ·
32. `GET /api/investigations/{id}/transcript`.

The only other `@app` decorator in the file is the logging middleware —
that is what the audit's "34" counted. The MCP server
(`backend/mcp_server.py`) exposes the same public-API operations over
MCP, under the same gating; it is not an HTTP route and is not counted
here.

## 9. Frontend-caller coverage table (M-13 corrected)

Checked against `web/` on `main` (old frontend, deployed) and
`feat/proper-frontend` (`979eafa`, unmerged). "Caller" means a live call
site, not a defined-but-unused client function.

| Route | Frontend caller (proper-frontend branch) | Frontend caller (`main` old frontend) |
|---|---|---|
| `GET /health` | Yes — `SystemStatus` (direct fetch) | Yes |
| `GET /api/llm/health` | Yes — `SystemStatus` (direct fetch) | Yes |
| `GET /api/auth/login` | Yes — `/signin` probe + link | Yes |
| `GET /api/auth/callback` | Yes — IdP redirect target (no page) | Yes |
| `GET /api/auth/me` | Yes — header `AuthStatus` + `/signin` | Yes |
| `POST /api/auth/logout` | Yes — header sign-out button | Yes |
| `POST /api/investigate` | Yes — home mint form + retry | Yes |
| `GET /api/investigations/{id}` | Yes — investigation page poll + others | Yes |
| `GET /api/investigations` | Yes — home/history/evidence lists | Yes |
| `GET /api/investigations/{id}/transcript` | Yes — `AssistantPanel` restore | Yes |
| `POST /api/assistant` | Yes — `AssistantPanel.send()` | Yes |
| `POST /api/tasks` | **No UI caller** — `createTask` defined, zero call sites; tasks are created server-side by the assistant router. By design, not a gap. | **No UI caller** (same) |
| `GET /api/tasks` | Yes — `/tasks` list (gated panel while 403) | Yes |
| `GET /api/tasks/{id}` | Yes — task detail (gated panel while 403) | Yes |
| `GET /api/tasks/{id}/progress` | Yes — task detail | Yes |
| `GET /api/tasks/{id}/result` | Yes — task detail | Yes |
| `GET /api/tasks/{id}/evidence` | Yes — task detail | Yes |
| `POST /api/tasks/{id}/continue` | Yes — detail control (gated while 403) | Yes |
| `POST /api/tasks/{id}/cancel` | Yes — detail control (gated while 403) | Yes |
| `POST /api/subscriptions` | Yes — monitoring create form (gated while 403) | Yes |
| `GET /api/subscriptions` | Yes — monitoring load (gated while 403) | Yes |
| `GET /api/subscriptions/{id}` | **NO — no client function, no UI. The list is the only surface.** (M-13) | **NO** (same) |
| `POST /api/subscriptions/{id}/pause` | Yes — monitoring row control | Yes |
| `POST /api/subscriptions/{id}/resume` | Yes — monitoring row control | Yes |
| `POST /api/subscriptions/{id}/cancel` | Yes — monitoring row control | Yes |
| `GET /api/subscriptions/{id}/observations` | Yes — monitoring observations section (`limit: 10`) | Yes |
| `GET /api/events` | Yes — monitoring load (gated while 403) | Yes |
| `GET /api/events/{id}` | **NO — no client function, no UI. The list is the only surface** (audit G8, agreed). | **NO** (same) |
| `POST /api/identity/telegram-link` | **NO — no rewrite, no client function, no UI** (audit G7 — needs an authenticated principal). | **NO** (same) |
| `POST /api/comparisons` | Yes — `/compare` | Yes |
| `GET /api/comparisons/{id}` | **YES — since the M-03 fix: `CompareView.tsx:668` (`if (match) record = await fetchComparison(match.comparison_id)`) on the reuse path.** The audit §3 table's "covered" claim was wrong at audit time (zero call sites then); it is true now on this branch because the fix added the caller. | **NO — `fetchComparison` is defined in `web/lib/api.ts:152` but has zero call sites on `main`.** (M-13, as corrected) |
| `GET /api/comparisons` | Yes — compare recent list + home list | Yes |

**M-13 correction (B8, 6 Dec 2026):** the frontend audit's §3 coverage
table overstated two routes — it listed `GET /api/subscriptions/{id}` as
covered by MonitorView and `GET /api/comparisons/{id}` as covered, when
neither had a frontend caller. The correction, as of this refresh:
`GET /api/subscriptions/{id}` still has NO frontend caller on either
branch (the list is the only surface); `GET /api/comparisons/{id}` has
NO caller on `main` but GAINED one on the proper-frontend branch via the
M-03 reuse fix (`CompareView.tsx:668`) — so the audit table's claim is
now true for that route on that branch only, and only via the reuse
path. The audit document itself is a dated record and is not rewritten
here; this table is the corrected reference. Gated routes (tasks,
subscriptions, events) have callers, but their lifecycle is not
exercisable live while `public_api_enabled: false` — the frontend shows
honest gated panels.
