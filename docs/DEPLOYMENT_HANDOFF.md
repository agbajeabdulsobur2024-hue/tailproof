# Tailproof — Founder Deployment Handoff (Railway)

*3 Dec 2026. P0 implementation is complete and pushed (`f616afb`).
This is the runbook for deploying it. Nothing here is deployed yet —
deployment is the founder's step: the Railway account is yours, and
no one on this side can access it.*

*Locked decisions: D-28 below. Budget $0 — no paid upgrades,
subscriptions, billing activation, or additional accounts without
the founder's explicit approval. Railway hosts the entire
application. Vercel is completely out. AI stays deferred: P0 deploys
with the deterministic assistant fallback (`fallback: true`); the
Gemini integration is the Step 4 milestone, not this one.*

***Deployment baseline: commit `73a0a03` (main, pushed, tree clean).
Full suite 703 passed, 1 skipped, 1 warning. The D-30 Postgres
production guard is implemented in this baseline — it is not an
outstanding decision.***

**Status refresh — 6 Dec 2026 (HEAD `8554a5b`, master-closure workstream
E).** The 3 Dec body below is preserved as the deployment record. What
has changed since: the app IS deployed and the deployed SHA is `8554a5b`
(confirmed live via `/health` 6 Dec ~15:00 WAT; CoinGecko 6,700 /
500,000; `public_api_enabled: false`; worker `unknown`; queue done 3).
Services now: API `tailproof`, Web, Postgres, Telegram worker (deployed)
— plus a monitor worker that is implemented but NOT deployed anywhere
(no worker service runs the loop). The AI is NOT deferred any more:
Groq is the live provider (verified live 4 Dec, re-proven 6 Dec);
Gemini is STOPPED by founder decision (4 Dec 2026) — the "Gemini
integration is the Step 4 milestone" line above is superseded. The
CoinGecko key is described in §2/§3 below as "the CoinGecko Analyst API
key" — that plan name is UNRECONCILED (`/key` reports `"Other"`;
gated-endpoint entitlement UNKNOWN; see `docs/DATA_SOURCES.md`). Usage
figures in this file (4,948) are stale — latest observed is 6,700 /
500,000 (6 Dec ~15:00 WAT). Full web login is BLOCKED (F3 — no OIDC
client secret on the deployed backend). Current deployment reference:
`docs/PRODUCTION_CONFIG.md` (services, variables, security boundaries),
`docs/TELEGRAM_DEPLOYMENT.md`, `docs/MONITOR_WORKER_DEPLOYMENT.md`.

***Live deployment record (verified 3 Dec 2026 ~11:19 WAT, live
browser check of the deployed app): web URL
https://accomplished-optimism-production-d09a7522.up.railway.app
renders; `/api/health` returns `{"status":"ok","version":"0.1.0",
"coingecko":{"used":4948,"limit":500000},"store":"postgres",
"database":{"status":"ok"}}`; `/api/investigations` lists 2
deployed JOB investigations (ids
`f72811d33a0645fdb2bc06f86bc30b27` at 10:06:35Z and
`d7a890d53b9a4f7981f0113c78149f1e` at 10:03:34Z; both completed,
same pool, 15 CoinGecko calls each, 6.5s/6.9s, no errors).
CoinGecko moved 4,918 → 4,948 between the founder's reading and
the live check — exactly +30, i.e. the two 15-call deployed JOB
runs. Per-investigation cost on the deploy is 15 calls, not ≈17.
CORRECTION: the API service is actually named `tailproof`, not
`api` as this handoff assumed — the `API_INTERNAL_URL` reference
below now uses `tailproof`. The live PostgreSQL service name and
API private domain are founder-confirmed (3 Dec 2026 ~11:30 WAT,
from the Railway dashboard fragments in the deployment-details
message): Postgres service is `Postgres`; API private domain is
`accomplished-optimism.railway.internal` (so
`${{tailproof.RAILWAY_PRIVATE_DOMAIN}}` is expected to resolve to
that value — noted as expected, not live-verified from outside
Railway's network, since the internal hostname cannot be resolved
from here and `/health` does not expose it). Restart/redeploy
persistence and real viewport checks still to run (see §3).***

*Companion doc: `docs/RAILWAY_SETUP_CHECKLIST.md` (the full
reference — §3 env vars, §4 settings, §6 persistence, §10
verification, §12 open questions). This handoff is the ordered
runbook distilled from it, with the founder's locked decisions
applied. Where the two disagree, this handoff governs and the
checklist is corrected in §7 below.*

## D-28 — Deployment decisions (founder, 3 Dec 2026)

1. Database: Railway-managed PostgreSQL.
2. Services: `web`, `api`, `Postgres` (exact names — the reference
   variables in §2 use them verbatim).
3. Hosting: Railway for the entire application. No Vercel.
4. Evidence persistence: Railway persistent volume mounted at
   `/app/evidence` on the `api` service.
5. Database connection: `DATABASE_URL` must reference Railway
   PostgreSQL. **Production must never silently fall back to
   MemoryStore** — enforced by the D-30 guard (see §6, Defect 1 —
   FIXED, commit `73a0a03`).
6. Evidence directory: `/app/evidence/checks`
   (`TAILPROOF_EVIDENCE_DIR`).
7. Accounting ledger: `/app/evidence/accounting.json`
   (`TAILPROOF_ACCOUNTING_PATH`).
8. AI: Gemini primary, Groq fallback, live integration deferred.
   P0 deploys with the deterministic assistant fallback.
9. Budget: $0.
10. The founder handles account access and all dashboard actions.

*Correction (3 Dec 2026 ~11:30 WAT, founder-confirmed): D-28.2's
`api` is NOT the live service name — the live backend service is
named `tailproof` (the `api` name was the pre-deploy assumption;
see the live record addendum at the top). The Postgres service name
`Postgres` in D-28.2 is confirmed as the live name. The web service
name was never confirmed — it remains UNKNOWN; do not guess it.*

## §1 — What you need before starting

- Your existing Railway account (do not create a new one).
- The CoinGecko API key (the 500,000 calls/mo plan; `/key` reports plan `"Other"` — the plan name is UNRECONCILED, see the 6 Dec 2026 status refresh at the top of this file). Paste
  it into Railway variables only — never into chat, email, or any
  file. If you do not have it to hand, the deploy can still proceed
  to the build/health steps, but investigations will fail until it
  is set (`/health` will report CoinGecko `unavailable`).
- Answers to §5 (project name, region, Postgres plan/size, custom
  domain, trial-credit budget, LLM key now vs Step 4, GitHub
  authorisation). Only the project name and region block step 1;
  the rest can be decided as you reach them.

## §2 — Ordered dashboard steps

### Step 1 — Project + repo

1. Open your existing Railway account. Create a new project.
   Name: your choice (see §5, Q1). Environment: `production`.
2. Connect the GitHub repo `agbajeabdulsobur2024-hue/tailproof`
   (private, branch `main`). Confirm the Railway account may be
   connected to this private repo (see §5, Q7).

### Step 2 — Postgres service (first, so the reference exists)

1. Add a service from Railway's Postgres database template.
   Name it exactly `Postgres`.
2. Plan/size: your choice (see §5, Q3). P0 load is tiny —
   investigations, sessions, conversation context only.
3. No manual variables. Railway provides `DATABASE_URL` (and
   `PGUSER` / `PGPASSWORD` / `PGDATABASE` / `PGPORT` / `PGHOST`)
   automatically. Do not copy the connection string anywhere by
   hand — the `api` service references it in Step 3.

### Step 3 — `api` service (backend)

1. Create an **empty** service first (so variables and settings go
   in before the first deploy). Name it exactly `api`.
   *Correction (3 Dec 2026 ~11:30 WAT): the live backend service is
   actually named `tailproof`, not `api` — see the live record
   addendum. (Original step text preserved; the name above was the
   pre-deploy assumption.)*
2. Connect the repo `agbajeabdulsobur2024-hue/tailproof`, branch
   `main`.
3. Settings:
   - **Root Directory:** empty (repo root). Do NOT set it to
     `/backend` — the backend shares `src/` with the rest of the
     repo, so a subdirectory-only context could not build it.
   - **Dockerfile Path:** `backend/Dockerfile`
   - **Watch Paths:** `/backend/**`, `/src/**`, `/pyproject.toml`
   - **Healthcheck Path:** `/health`
   - **Healthcheck Timeout:** 300 s (first start is slow: engine
     import + first CoinGecko call). *Confirm this value is
     available in your dashboard — see §6, Not yet verified.*
   - **Restart Policy:** `ON_FAILURE`, max retries 3. *Confirm the
     exact options in your dashboard.*
   - **Public domain:** NONE. This service is internal-only. Do not
     generate one.
   - **Volume:** attach a Railway volume, **Mount Path
     `/app/evidence`**. (Dashboard setting — do not set a `VOLUME`
     in a Dockerfile; Railway does not support it.)
4. Environment variables (exact values):

   | Variable | Value |
   |---|---|
   | `TAILPROOF_ENV` | `production` — **Required for production.** Makes `DATABASE_URL` mandatory and verifies live PostgreSQL (connect + schema) at startup; a missing, invalid, or unreachable database fails startup loudly instead of falling back to MemoryStore (D-30). |
   | `COINGECKO_API_KEY` | Secret — paste the existing CoinGecko key (500,000 calls/mo plan; `/key` reports plan `"Other"` — plan name UNRECONCILED). **Required for production.** Without it, CoinGecko calls fail and investigations fail. |
   | `DATABASE_URL` | Reference: `${{Postgres.DATABASE_URL}}` — use the exact Postgres service name from Step 2. **Required for production.** Enforced by the D-30 guard: without it the app refuses to start. |
   | `TAILPROOF_EVIDENCE_DIR` | `/app/evidence/checks` (on the §3 volume). **Required for production** (was "Recommended" in the checklist — corrected here per D-28.6). |
   | `TAILPROOF_ACCOUNTING_PATH` | `/app/evidence/accounting.json` (on the §3 volume). **Required for production** (was "Recommended" — corrected per D-28.7). Without it, CoinGecko counts are in-memory only. |
   | `FRONTEND_ORIGIN` | Set in Step 5, after the `web` public URL exists: `https://<web-domain>`. Do not guess it now. |
   | `SOLANA_RPC_URL` | Optional. Leave unset — default is the public keyless endpoint `https://api.mainnet-beta.solana.com`. |
   | `LLM_PROVIDER` / `LLM_API_KEY` | Do NOT set in P0. The assistant runs on the deterministic fallback. Set at the Step 4 AI milestone, once the founder provides a key. |

   Do NOT set `PORT` manually — Railway injects it; uvicorn binds
   to it.
5. Deploy `api`. Wait for it to report healthy.

### Step 4 — `web` service (frontend)

1. Create an **empty** service. Name it exactly `web`.
2. Connect the same repo + branch.
3. Settings:
   - **Root Directory:** empty (repo root).
   - **Dockerfile Path:** `web/Dockerfile`
   - **Watch Paths:** `/web/**`
   - **Healthcheck Path:** `/`
   - **Healthcheck Timeout:** 120 s. *Confirm the exact options in
     your dashboard.*
   - **Restart Policy:** `ON_FAILURE`, max retries 3.
   - **Public domain:** **Generate one.** This is the app's URL —
     the only public service.
   - **Volume:** none.
4. Environment variables (exact values):

   | Variable | Value |
   |---|---|
   | `API_INTERNAL_URL` | Reference: `http://${{tailproof.RAILWAY_PRIVATE_DOMAIN}}:${{tailproof.PORT}}` — use the exact `tailproof` service name (corrected 3 Dec 2026: the live API service is named `tailproof`, not `api`). Plain `http` (private network, no TLS on `.railway.internal`), with the api service's `$PORT`. **Required.** This is a runtime value: `next start` reads it when loading `web/next.config.ts`. `api` must exist first (Step 3). **Build-time requirement (founder's `538fa30`, documented 3 Dec 2026):** the value is ALSO needed at build time — Railway builds do not expose service variables to build stages unless declared as `ARG`; `web/Dockerfile` declares `ARG API_INTERNAL_URL` in both the builder and runner stages, and `web/next.config.ts` generates the `/api/*` rewrite destinations during `next build`. A changed api private domain needs a web rebuild. |
   | `NODE_ENV` | `production` |

   Do NOT set `PORT` manually. Do NOT set `NEXT_PUBLIC_API_URL` —
   there are no browser-to-backend calls by design; the browser
   calls same-origin `/api/*` and the web server proxies them.
   A `NEXT_PUBLIC_*` value would be inlined into client code at
   build time and would imply a direct browser call that must not
   exist.
5. Deploy `web`. Wait for it to report healthy.

### Step 5 — CORS origin (defence-in-depth)

1. Copy the `web` service's public URL from Step 4.
2. On `api`, set `FRONTEND_ORIGIN` to that URL
   (e.g. `https://<web-domain>`).
3. Redeploy `api`. (The browser never calls `api` directly, so this
   is defence-in-depth, not the main wiring — set it correctly
   anyway.)

### Step 6 — Health checks (dashboard + browser)

1. Dashboard: both services report healthy; no restart loop.
2. Open `<web-public-url>/` → 200, app renders.
3. Open `<web-public-url>/api/health` → 200 with the backend's
   `/health` payload (`status: ok`, live CoinGecko `used` count).
   This proves web → api private networking, not just web alone.
   Note the CoinGecko `used` number now — it is the "before" figure
   for §3, step 4.

### Step 7 — End-to-end verification (do not skip)

Run the checks in `§3` below. All must pass before the deploy
counts as done.

### Step 8 — Report back

Send back: the web public URL; the api private domain (hostname
only, e.g. `api.railway.internal` — never a secret); the Postgres
service name; the outputs of §3; any error output in full (deploy
logs, health-check failures, 4xx/5xx) plus which step it happened
at; trial-credit remaining, if the dashboard shows it.

*Correction (3 Dec 2026 ~11:30 WAT, founder-confirmed): the example
private-domain hostname above is superseded — the live API private
domain is `accomplished-optimism.railway.internal` (expected value
of `${{tailproof.RAILWAY_PRIVATE_DOMAIN}}`, not live-verified from
outside Railway's network), and the live Postgres service name is
`Postgres` (original text preserved).*

## §3 — Post-deployment verification checklist

(Owner: the assistant, once the founder sends the deployment
details. The founder runs the user-facing steps; the assistant
verifies the rest.)

1. Both application services build and become healthy; no restart
   loop.
2. PostgreSQL connects and creates the required tables:
   `tailproof_investigations`, `tailproof_sessions` (created lazily
   on first use — confirm they exist after the first investigation).
3. Investigations survive backend restarts: run a JOB investigation,
   restart `api`, fetch the same investigation id — it must return
   the completed record, not 404.
4. Assistant sessions and follow-up context survive restarts: ask a
   follow-up without repeating the mint, restart `api`, ask another
   follow-up in the same session — context must persist.
5. Evidence files and accounting records survive redeployments:
   redeploy `api`, confirm the evidence files and
   `/app/evidence/accounting.json` are still present (compare the
   CoinGecko `used` count before/after — it must not reset).
6. The web-to-API private network works: `/api/health` on the web
   URL returns the backend's live `/health` payload.
7. A real JOB investigation completes successfully from the web app:
   mint `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`, from a
   mobile viewport and a desktop viewport. Report renders; evidence
   explorer shows transaction/pool references; no field is displayed
   as if its data existed when it does not.
8. Evidence links resolve correctly (Solscan links open the right
   transactions/pools).
9. Mobile and desktop layouts work in actual viewports (not just
   CSS breakpoints).
10. CoinGecko usage is accounted for correctly: compare `/health`
    `used` before/after the JOB investigation — it should move by
    ≈ 17 calls; the accounting ledger's per-run count should agree.
    *Correction (3 Dec 2026 ~11:19 WAT, live check): deployed JOB
    runs cost exactly 15 calls each, not ≈17 — the "≈17" figure is
    superseded for deployed runs.*
11. **Store check (guards Defect 1):** confirm the running `api`
    is actually using Postgres — the restart-survival checks (3, 4)
    are the proof. A deploy that passes health checks but loses
    data on restart is NOT a working production deploy.

## §4 — Service summary

| Service | Repo / branch | Root dir | Dockerfile | Public domain | Volume |
|---|---|---|---|---|---|
| `web` | `agbajeabdulsobur2024-hue/tailproof` / `main` | (empty — repo root) | `web/Dockerfile` | **Yes — generate one** | None |
| `api` | same | (empty — repo root) | `backend/Dockerfile` | **No — internal-only** | `/app/evidence` |
| `Postgres` | Railway Postgres template (no code) | — | — | No | Managed by Railway |

*Correction (3 Dec 2026 ~11:30 WAT): the `api` row above is the
`tailproof` service — the live backend service is named `tailproof`,
not `api` (original table preserved).*

No `railway.json` — deliberate. Railway's Config as Code stopped
being read on 2026-12-01 (Railway's own support channel); a
`railway.json` in the repo would be silently ignored. All settings
above are entered in the dashboard.

## §5 — Questions for the founder (do not guess)

1. **Project name** — what should the Railway project be called?
2. **Region** — which Railway region should the services run in?
3. **Postgres plan/size** — which Railway Postgres plan/size? (P0
   load is tiny, but the choice is yours.)
4. **Custom domain** — yes/no, and if yes, which domain? (Option
   only — nothing is configured until you confirm. If confirmed
   later: add it in web Settings → Networking → Custom Domain,
   update DNS as Railway instructs, then set `FRONTEND_ORIGIN` on
   `api` to the custom-domain URL and redeploy `api`.)
5. **Trial-credit budget/alerts** — is there a spend/usage level at
   which we should stop and ask before continuing? Any alert you
   want set?
6. **LLM key (separate decision, not blocking P0)** — is a Gemini
   key approved/provided now, or does the P0 deploy go out with the
   deterministic fallback and the key added at the Step 4 AI
   milestone?
7. **GitHub authorisation** — confirm the Railway account may be
   connected to the private repo `agbajeabdulsobur2024-hue/tailproof`
   (and which GitHub account authorises it, if that matters).

Service names are already locked by D-28 (no longer a question):
`web`, `api`, `Postgres`.

*Correction (3 Dec 2026 ~11:30 WAT): the live backend service name
is `tailproof`, not `api` — D-28.2's `api` was the pre-deploy
assumption. The web service name was never confirmed and remains
UNKNOWN; do not guess it.*

## §6 — Deployment-readiness review (3 Dec 2026, against `main` @ `f616afb`)

### Verified (read the code / ran the checks)

- Both Dockerfiles build from the repo root; every `COPY` source
  exists; the repo-root `.dockerignore` is the operative one and
  excludes none of the `COPY` sources (`evidence/`, `.env`,
  `.venv`, `node_modules`, `.next` excluded — none of them are
  copied). Pinned deps: fastapi 0.165.0, uvicorn 0.55.0, httpx
  0.29.0, psycopg[binary] 3.3.9.
- `backend/Dockerfile` CMD `uvicorn backend.main:app --host 0.0.0.0
  --port ${PORT:-8000}` matches `backend/main.py` (exposes `app`);
  single worker; HEALTHCHECK hits `/health`.
- `web/Dockerfile` CMD `next start -H 0.0.0.0 -p ${PORT:-3000}`;
  `npm ci` from the committed lockfile; `next.config.ts` copied
  into the runner stage so runtime rewrites are honoured.
- Evidence path wiring: `TAILPROOF_EVIDENCE_DIR` →
  `backend/config.py` → `EvidenceStore(config.evidence_dir)`
  (`backend/engine.py:89`). Default (unset) is
  `<repo root>/evidence/checks` = `/app/evidence/checks` in the
  image — the default lands on the volume even if the variable is
  forgotten.
- Accounting path wiring: `TAILPROOF_ACCOUNTING_PATH` →
  `build_client(accounting_path=...)` (`backend/engine.py:57,87`).
  Unset → in-memory counts only, so the variable must be set for
  the ledger to survive restarts.
- Postgres wiring: `DATABASE_URL` → `create_store` →
  `PostgresStore` (`backend/store.py:264-267`); schema
  `CREATE TABLE IF NOT EXISTS` for `tailproof_investigations` and
  `tailproof_sessions`, created lazily on first use. Sessions and
  investigations both persist through the store.
- `/health` returns `{"status": "ok", "version": "0.1.0",
  "coingecko": {...}}` with a live CoinGecko `/key` read (60 s
  cache) — verified locally in P0.
- Private networking: `web/next.config.ts` rewrites `/api/*` to
  `API_INTERNAL_URL` at `next start` runtime; the browser never
  calls the backend directly. No Railway-specific logic in the app.
  No Vercel anywhere.
- CoinGecko usage at last check: 4,873 / 500,000 (0.97%).
  *Correction (3 Dec 2026 ~11:19 WAT, live `/health` read): now
  4,948 / 500,000 — the 4,918 → 4,948 move is exactly the two
  15-call deployed JOB runs (see the live record addendum).*

### Defects requiring code changes (do not deploy past these blind)

- **Defect 1 — FIXED by D-30 (Postgres production guard).**
  `TAILPROOF_ENV=production` now makes `DATABASE_URL` mandatory:
  missing, invalid, unreachable, or schema-uninitialisable
  PostgreSQL fails startup loudly (`PostgresStore.verify()`:
  connect with a 5 s timeout + schema initialisation + `SELECT 1`,
  before accepting traffic). `/health` reports the active store
  (`"store": "postgres" | "memory"`) and database readiness, so a
  MemoryStore fallback can no longer hide. 12 new tests in
  `tests/backend/test_production_guard.py`; full suite green.
  The remaining live proof is still the post-deploy §3 checks
  (restart/redeploy persistence against real Railway Postgres) —
  the guard is verified against a fake connection only.
- **Defect 2 — `/health` does not prove persistence works.**
  `/health` reports the store type and a cached `SELECT 1`, but it
  never proves data survives a restart or that evidence files
  persist across redeploys. In production the D-30 guard now
  catches a broken `DATABASE_URL` at startup, so that failure mode
  no longer surfaces only at the first write — but "both services
  healthy" in the dashboard is still NOT proof of a working
  production deploy; the JOB investigation and the
  restart-survival checks in §3 are the real proof.

### Inconsistencies found (docs, corrected in this handoff)

- Checklist §3 lists `TAILPROOF_EVIDENCE_DIR` and
  `TAILPROOF_ACCOUNTING_PATH` as "Recommended" — D-28.6/7 make
  them required production paths. Corrected to Required above.
- Checklist §7 usage figure is stale — it was recorded here as
  superseded at the time of this review.
  *Correction (3 Dec 2026 ~11:19 WAT): the live figure is 4,948 /
  500,000 — the checklist was corrected to it in the Phase A1/D3
  milestone.*
- Checklist §10 has no restart-survival checks — added in §3
  above (items 3, 4, 5, 11).

### Not yet verified (cannot be verified from here)

- The Railway cloud build of either Dockerfile (no Docker binary,
  no Railway access from this VM — by design).
- The reference-variable syntax resolving live
  (`${{tailproof.RAILWAY_PRIVATE_DOMAIN}}`,
  `${{tailproof.PORT}}`, `${{Postgres.DATABASE_URL}}`) — follows
  Railway's documented reference-variable form.
  *Correction (3 Dec 2026 ~11:30 WAT): the pre-deploy form of this
  bullet used the assumed `api` service name; the live references
  use `tailproof`. Originally recorded as "unproven in this account
  until Step 6" — that is now superseded: the deployment works
  end-to-end (verified live ~11:19 WAT), so the references must
  already resolve; the private domain is founder-confirmed as
  `accomplished-optimism.railway.internal` (expected value of
  `${{tailproof.RAILWAY_PRIVATE_DOMAIN}}`, not live-verified from
  outside Railway's network).*
- Postgres live behaviour (schema creation, persistence across
  restarts) — mock-tested only; §3 items 2–5 verify it after
  deploy.
- Real viewport/device testing — structural checks only in P0
  (0 tables, `overflow-x: clip`, 44 px touch targets, mobile nav +
  desktop sidebar in served HTML).
- Whether the dashboard offers Healthcheck Timeout 300 s (api) /
  120 s (web) and Restart Policy `ON_FAILURE` max retries 3 as
  configured — confirm the exact options in your account; if a
  value is unavailable, use the closest available and report it.

### Blocked by founder action

- Railway account access and every dashboard step in §2.
- `COINGECKO_API_KEY` value into Railway variables.
- Answers to §5.
