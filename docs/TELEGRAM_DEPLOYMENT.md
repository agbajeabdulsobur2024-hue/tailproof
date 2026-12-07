# Tailproof — Telegram Deployment

**Status (6 Dec 2026, HEAD `8554a5b`):** the Telegram worker IS deployed
as a Railway service, but the live product path is NOT proven. Handler
simulation is 40/40; `/start` and `/help` have answered live; live
`/investigate` has never run; the `/link` round-trip has never run.
Sources: `backend/telegram/worker.py` (1,503 lines), the Telegram E2E
report (`telegram-e2e-2026-12-05/REPORT.md`), and the remaining-work
register (`REMAINING.md` §2.2/§4).

**Status update — 7 Dec 2026 (HEAD `409caf8`):** live `/investigate` ran
6 Dec 22:47 WAT (investigation `a06b6fdde532497692d57874dbda652d`, JOB);
full web login is deployed (F3 closed — OIDC client secret set and
proven); the `/link` round-trip has still never run (blocked on the
founder's OIDC session id).

## 1. What is deployed

| Item | State (6 Dec 2026) |
|---|---|
| Bot | `@tailproof_bot`, id 9206581769. Polling only (`getUpdates`, 30 s timeout). **No webhook.** |
| Worker service | Exists on Railway — the ONLY worker service on the founder's Railway (founder screenshot, 6 Dec ~02:00 WAT). Entry: `python -m backend.telegram.worker`. Whether it is running the current code, and how many instances poll, is **unverifiable from here** (no Railway access) — this is the D1 unknown. |
| Worker variables (5, set) | `DATABASE_URL`, `FRONTEND_ORIGIN`, `TAILPROOF_API_BASE_URL`, `TELEGRAM_BOT_TOKEN`, `TAILPROOF_LINK_SECRET`. `TAILPROOF_API_BASE_URL` is correctly the API service's own domain (`https://tailproof-production.up.railway.app`). |
| `TAILPROOF_LINK_SECRET` | Set by the founder on both the Worker and API services (6 Dec ~02:11 WAT). 32-char hex; the value is not saved anywhere — if lost before both services have it, a fresh one must be generated. It is the HMAC-SHA256 key for link codes (no minimum length in code; 32 random bytes recommended). |
| Command menu (live) | start, help, investigate, compare, evidence. `/link` and `/unlink` are NOT listed (D6 — see §3). |
| Behaviour | Thin client over the FastAPI backend (`POST /api/investigate`, `POST /api/assistant`, `GET /api/comparisons` probe). **Makes no CoinGecko or LLM calls itself.** Probes backend `/health` at startup and refuses to start if the backend is unreachable. Per-user, per-group and per-channel rate limits sit on top of the global budget gate. |

## 2. Commands

| Command | Live status | Notes |
|---|---|---|
| `/start` | Answered live (5 Dec ~23:53 WAT) — **D1 OPEN** (see §3). | One `/start` produced TWO replies with contradictory comparison wording. |
| `/help` | Answered live (5 Dec ~23:53 WAT). | Says comparison NOT available, monitoring available. (Comparison IS available at the backend level — the help text predates it; a copy fix is owed, not a behaviour change.) |
| `/investigate` | **DONE live 6 Dec 2026 22:47 WAT** (investigation `a06b6fdde532497692d57874dbda652d`, JOB mint). Handler proven in simulation (40/40) and live. | Ran on bounded founder authorisation (~16 CoinGecko calls, one mint). |
| `/compare` | Listed in the menu. | Comparison backend works; no live Telegram comparison run is recorded. |
| `/evidence` | Listed in the menu. | Evidence retrieval backend works; no live Telegram evidence run is recorded. |
| `/monitor`, `/watch`, `/alerts` | Implemented in code (WS6). | Monitoring backend is enabled (`public_api_enabled: true`); the monitor worker is deployed and running, observations fire on schedule (live observation proven 7 Dec). |
| `/link <code>` | **NOT DONE (O3).** | Needs: a code issued for the real OIDC tenant via `POST /api/identity/telegram-link`, then the founder sends `/link <code>` in a private chat with `@tailproof_bot`. Expected reply is recorded in the E2E report §4b. Code TTL 10 minutes; send only to the bot, never to a group or channel. |
| `/unlink` | Implemented in code; not in the menu (D6). | |

## 3. Open items (all need the founder)

| ID | Item | Status / next step |
|---|---|---|
| D1 (High) | Double-reply on `/start` | **OPEN.** One `/start` produced TWO replies with contradictory comparison wording (live, 5 Dec ~23:53 WAT). The founder's screenshot confirms the "tailproof telegram worker" is the ONLY worker service on his Railway, which weakens the two-workers hypothesis — likely a redeploy overlap or a handler-level double reply. Needs the Railway Deployments tab / worker logs (founder-only access). Risk if it is two pollers: the same double-delivery would start two investigations for one `/investigate`, spending the allowance twice (not observed). |
| D6 | BotFather command menu | **NOT DONE.** No `setMyCommands` call exists anywhere in the code. After G55 deployed, the founder must run `/setcommands` in @BotFather adding `/link` and `/unlink`. |
| O3 | `/link` round-trip (real tenant) | **NOT DONE, now unblocked at the code level.** F1 fixed and merged (`75509dd`); G55 merged (`8d8085a`) and deployed; `TAILPROOF_LINK_SECRET` set on both services. What remains: issue a code for the real OIDC tenant via the HTTP route, then the founder sends `/link <code>` in a private chat. |
| Live `/investigate` | **DONE live 6 Dec 2026 22:47 WAT** (investigation `a06b6fdde532497692d57874dbda652d`) | Ran on bounded founder authorisation. |
| F3 (auth) | **DONE — full web login deployed** | OIDC client secret set on the deployed backend and proven (sign-in verified live twice, 6–7 Dec 2026). F3 CLOSED 6 Dec 2026. |
| G7 | Telegram identity linking blocked on auth | **OPEN — blocked on the `/link` round-trip only.** F3 is resolved (sign-in deployed); what remains is issuing a code for the real OIDC tenant and the founder sending `/link <code>`. |
| O1 | Client ID shared | **DONE.** |
| O2 | Live Auth0 re-run | **PASSED** (6 Dec ~01:10 WAT: browser login, callback fail-closed with a real code, `/api/auth/me` anonymous). |

## 4. How the worker works (code, `backend/telegram/worker.py`)

- Long-polls `getUpdates` (30 s timeout). Each update is routed to a
  handler; investigation objectives go through the same shared starter
  as the web (`backend/investigation_starter.py`), so the CoinGecko
  breaker gates Telegram investigations exactly like web ones. (G55
  note: the worker's `MonitorService` is CRUD-only — it creates/lists
  subscriptions and reads events, and never runs the observation loop;
  the shared monitor worker owns the loop.)
- The worker reads `TELEGRAM_BOT_TOKEN` from the environment and fails
  loudly without it (it names the Railway variable in its error). It
  calls the API over `TAILPROOF_API_BASE_URL` (default
  `http://localhost:8000` locally).
- Rate limits: `TELEGRAM_USER_INVESTIGATIONS_PER_HOUR` and
  `TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR` (per-user / per-channel
  caps on top of the global budget gate).
- Link codes: `POST /api/identity/telegram-link` (decision-6 gated, 201)
  issues a code; the worker verifies it with the HMAC-SHA256
  `TAILPROOF_LINK_SECRET`. Without the secret configured, the route
  returns 503 "Telegram linking is not configured on this deployment".
- The worker does NOT run its own engine and never steals agent tasks;
  event follow-ups are left `awaiting_investigation` for the shared
  monitor worker (which is deployed and running — see
  `docs/MONITOR_WORKER_DEPLOYMENT.md`).

## 5. What "Telegram live" does NOT mean yet

Do not claim Telegram is production-operational merely because the worker
service exists and `/start` answered once. Live `/investigate` — the
product path — ran 6 Dec 2026 22:47 WAT; the `/link` round-trip has never
run; D1 (double-reply) is unresolved and could double-spend the CoinGecko
allowance; D6 (menu) is undone. The honest statement is: **worker
deployed, handlers simulation-verified (40/40), `/start`/`/help` live,
investigation live path proven, linking live path unproven.**
