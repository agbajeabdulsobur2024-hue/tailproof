# Tailproof — Railway Setup Checklist

*Track F, 3 Dec 2026. One Railway project, separate services, internal
networking. Railway hosts the ENTIRE Tailproof web application.
**Vercel is completely out of the initial architecture** — no Vercel
account, no separate Vercel deployment, no splitting frontend and
backend across hosting providers. Introduce Vercel later only if
there is a concrete reason.*

*Budget: $0. No paid services, no subscriptions, no new accounts, no
billing changes without the founder's explicit approval.*

*Founder-handled: opening/accessing the Railway account. Nothing in
this repo attempts to access, log into, or create any Railway
account — no Railway CLI login, no tokens, no dashboard actions
from here. This checklist exists so the founder's account step is
fast.*

**Status refresh — 6 Dec 2026 (HEAD `8554a5b`, master-closure workstream
E).** The 3 Dec body below is preserved as the setup record. What has
changed since: deployed SHA `8554a5b` confirmed live via `/health`
6 Dec ~15:00 WAT (CoinGecko 6,700 / 500,000 — the 4,948 figure below is
stale). Services now: API `tailproof`, Web, Postgres, Telegram worker
(deployed, 5 variables set incl. `TAILPROOF_LINK_SECRET` on both Worker
and API services, 6 Dec ~02:11 WAT) — plus a monitor worker that is
implemented but NOT deployed anywhere (no worker service runs the loop;
deploying it needs a Railway worker service + a founder decision). Groq
is the live LLM provider (`GROQ_API_KEY` set on the `tailproof` service);
Gemini is STOPPED (founder decision 4 Dec 2026) and inert even though
`GEMINI_API_KEY` is set. Full web login is BLOCKED (F3 — no OIDC client
secret on the deployed backend; founder-held). The public API surface is
disabled by default (`public_api_enabled: false`, `keys_configured: 0`).
The CoinGecko plan name is UNRECONCILED (`/key` reports `"Other"`;
gated-endpoint entitlement UNKNOWN). Current configuration reference:
`docs/PRODUCTION_CONFIG.md`.

**Status refresh — 7 Dec 2026 (HEAD `409caf8`).** Deployed SHA `409caf8`
confirmed live via `/health` 7 Dec (CoinGecko 6,915 / 500,000). What has
changed since 6 Dec: the public API is enabled on the deployment
(`public_api_enabled: true`, `keys_configured: 1`, `oidc_configured: true`)
— disabled by default, enabled explicitly on founder approval. Full web
login is deployed (F3 closed 6 Dec — OIDC client secret set and proven;
sign-in verified live twice). The monitor worker is deployed and running
(Railway worker service; live `/health`: `worker.status: healthy`,
`tick_count: 502`); a live subscription observation cycle is proven
(baseline + worker-run, 7 Dec). Telegram `/investigate` run live (6 Dec
22:47 WAT); `/link` round-trip still owed (blocked on the founder's OIDC
session id).

*Status of the code this checklist deploys (3 Dec 2026): backend
(FastAPI, `backend/`) and web (Next.js, `web/`) have both landed and
were verified locally against each other (see §13). Correction
3 Dec 2026 ~11:19 WAT: the app IS now deployed live — web URL
https://accomplished-optimism-production-d09a7522.up.railway.app
renders and `/api/health` returns the live backend payload
(`store: postgres`, CoinGecko 4,948 / 500,000). The "nothing here is
deployed yet" line below is superseded; this checklist remains the
reference for the settings that produced the live deployment.*

## Why there is no `railway.json`

**Deliberately omitted — do not add one.** Railway's Config as Code
(`railway.json` / `railway.toml`) stopped being read on **2026-12-01**:
Railway's own support channel states *"After 2026-12-01,
`railway.json` is no longer read, even if it is still in the
repository, and deploys do not fail because of it. The service
settings take over."* (Railway Central Station, Railway BOT reply;
see also Railway docs, "Config as Code".) Today is 3 Dec 2026 —
past the cutoff. A `railway.json` in the repo would be silently
ignored, which is worse than useless: it would look configured
while nothing in it applies. **All settings in §4 must be entered
in the Railway dashboard** (or via the `serviceInstanceUpdate` API).
If Railway re-enables config-as-code later, the §4 settings are
the ones to encode. (Railway's replacement direction is
Infrastructure as Code — not attempted here; do not guess at it.)

## §1 — Services

One Railway project, separate services. The browser never calls the
backend directly — the web service proxies `/api/*` to the backend's
private URL server-side (rewrites in `web/next.config.ts`).

| Service | Purpose | Build source | Dockerfile / setup |
|---|---|---|---|
| `web` (name UNKNOWN — do not guess; the live web service name was never confirmed, §12 Q3) | Next.js + TypeScript frontend: screens A/B/C, mobile-first, dark theme. The only public service. | GitHub repo `agbajeabdulsobur2024-hue/tailproof`, branch `main` | `web/Dockerfile` (Node 24, `npm ci`, `next build`, `next start` on `$PORT`) |
| `tailproof` (FOUNDER-CONFIRMED live name, 3 Dec 2026 ~11:30 WAT — NOT `api`) | Python + FastAPI backend incl. the intelligence engine (`service.check_mint()`). No separate engine service. | Same repo + branch | `backend/Dockerfile` (Python 3.12 slim, `backend/requirements.txt`, `uvicorn backend.main:app` on `$PORT`) |
| `Postgres` (FOUNDER-CONFIRMED, 3 Dec 2026 ~11:30 WAT — from the Railway dashboard fragments in the deployment-details message) | Railway managed PostgreSQL: investigations, sessions, conversation context. | Railway Postgres template (no code) | No Dockerfile. `DATABASE_URL` is auto-provided by Railway; the `tailproof` service references it (see §3). |

*Naming note (correction 3 Dec 2026): the backend service's live name
is `tailproof`, not `api` as this checklist assumed. Where the body
below still says "api service" it means the `tailproof` service (the
backend role); the `API_INTERNAL_URL` / `DATABASE_URL` references
have been corrected to `tailproof` / `Postgres` wherever they appear
as reference variables. The web service name is UNKNOWN — it was
never confirmed; do not guess it.*
| Telegram bot | P1, later. Python, same backend API, no duplicated logic. **Do not create now.** | — | — |

Build settings that apply to BOTH code services (set in each
service's Settings tab — see §4):

- **Root Directory: empty (repo root).** Do NOT set it to `/backend`
  or `/web`: the backend shares `src/` with the rest of the repo, so
  a subdirectory-only context could not build it. Railway's monorepo
  docs describe per-directory roots for *isolated* monorepos; this
  repo is a *shared* monorepo, so the root stays the repo root and
  the Dockerfile path selects the service.
- **Dockerfile Path:** `backend/Dockerfile` (api), `web/Dockerfile` (web).
- **Watch Paths** (so a change to one service does not rebuild the other):
  api: `/backend/**`, `/src/**`, `/pyproject.toml`;
  web: `/web/**`.

## §2 — Order of operations

1. **Project + repo.** Founder: open the existing Railway account
   (do not create a new one), create a new project (name — see §12),
   connect the GitHub repo `agbajeabdulsobur2024-hue/tailproof`
   (private, branch `main`). Use an environment named `production`
   (add `staging` later if wanted — see §8).
2. **Postgres.** Add a Postgres service from Railway's database
   template (plan/size — see §12). Note its exact service name: the
   api service's `DATABASE_URL` references it (§3).
3. **api service.** Create an *empty* service (so variables and
   settings go in before the first deploy), name it (see §12),
   connect the repo, set Root Directory empty, Dockerfile Path
   `backend/Dockerfile`, Watch Paths (§1). Set the api env vars (§3),
   healthcheck (§4), and attach the volume (§6). **Do NOT generate a
   public domain for api** — it is internal-only. Deploy.
4. **web service.** Create an empty service, name it, connect the
   repo, set Root Directory empty, Dockerfile Path `web/Dockerfile`,
   Watch Paths (§1). Set the web env vars (§3 — `API_INTERNAL_URL`
   is a reference to the api service, so api must exist first).
   Healthcheck (§4). **Generate a public domain** for web. Deploy.
5. **CORS origin.** Set `FRONTEND_ORIGIN` on api to the web
   service's public URL from step 4, then redeploy api. (The browser
   never calls api directly, so this is defence-in-depth, not the
   main wiring — but set it correctly anyway.)
6. **Health checks.** Confirm both services report healthy in the
   dashboard. From any machine: open the web public URL `/` and
   `/api/health` — the latter must return the backend's live
   `/health` payload through the proxy (see §10).
7. **End-to-end verification.** Run the §10 checks (JOB mint,
   mobile + desktop, follow-up question, evidence links, CoinGecko
   usage delta 15 calls — correction 3 Dec 2026 ~11:19 WAT: the two
   deployed JOB runs each cost exactly 15 calls, not ≈17).
8. **Report back.** Send the items in §11 so deployment can proceed
   immediately on confirmation. Record the deployed URLs in the repo
   docs (coordinator).

## §3 — Environment variables and secrets

**NAMES ONLY for secrets — no secret values are in this file, and
none may ever be committed to the repo.** Values marked
`[reference]` are Railway reference-variable templates, not secret
values: they resolve inside Railway from the named service.
Values marked `[path]` are non-secret filesystem paths.

### api service

| Variable | Required? | Notes |
|---|---|---|
| `PORT` | Railway-injected | Do NOT set manually. Railway assigns it; uvicorn binds to it. |
| `COINGECKO_API_KEY` | **Yes, for production** | Secret. Without it, the engine falls back to the Muse helper transport, which does not exist on Railway — CoinGecko calls fail, `/health` reports CoinGecko `unavailable`, and investigations fail. Set it from the existing key (the 500,000 calls/mo plan). Never paste it anywhere except Railway variables. |
| `DATABASE_URL` | **Yes, for production** | Railway-provided. Set as a reference to the Postgres service, e.g. `[reference]` `${{Postgres.DATABASE_URL}}` — use the *actual* Postgres service name from step 2. **Enforced by the D-30 guard:** with `TAILPROOF_ENV=production` a missing, invalid, or unreachable database fails startup loudly — the backend no longer silently runs on MemoryStore. |
| `TAILPROOF_ENV` | **Yes, for production** | `production`. Makes `DATABASE_URL` mandatory and verifies live PostgreSQL at startup (D-30). Leave unset / `development` only for local dev. |
| `SOLANA_RPC_URL` | No | Optional. Default is the public keyless endpoint `https://api.mainnet-beta.solana.com`. Set only if a different RPC is chosen. |
| `LLM_PROVIDER` | No (P0) | Optional until the Step 4 AI milestone. Founder-locked values: `gemini` (primary) / `groq` (fallback); OpenRouter rejected as a primary dependency. Unset → the assistant degrades to a deterministic reply quoted from the stored report (`fallback: true`). |
| `LLM_API_KEY` | No (P0) | Secret. Only when the founder approves/provides a key. Never expose it in frontend code. No paid fallback, no automatic billing. |
| `TAILPROOF_ACCOUNTING_PATH` | **Yes, for production** | `[path]` Value: `/app/evidence/accounting.json` (on the §6 volume, so CoinGecko request counts survive restarts). Unset → in-memory counts only. **Required** per D-28.7 (corrected 3 Dec 2026 — was "Recommended"). |
| `TAILPROOF_EVIDENCE_DIR` | **Yes, for production** | `[path]` Value: `/app/evidence/checks` (on the §6 volume; this is also the backend's default layout — `evidence/checks` under the app root). **Required** per D-28.6 (corrected 3 Dec 2026 — was "Recommended"). |
| `FRONTEND_ORIGIN` | Yes | The web service's public URL from step 4 (e.g. `https://<web-domain>`). CORS allow-list, single origin. Set in step 5. |

### web service

| Variable | Required? | Notes |
|---|---|---|
| `PORT` | Railway-injected | Do NOT set manually. |
| `API_INTERNAL_URL` | **Yes** | `[reference]` `http://${{tailproof.RAILWAY_PRIVATE_DOMAIN}}:${{tailproof.PORT}}` — the live backend service is named `tailproof`, not `api` (corrected 3 Dec 2026). Plain `http` (private network, no TLS on `.railway.internal`), with the `tailproof` service's `$PORT`. `${{tailproof.RAILWAY_PRIVATE_DOMAIN}}` is expected to resolve to `accomplished-optimism.railway.internal` (FOUNDER-CONFIRMED 3 Dec 2026 ~11:30 WAT — expected value, not live-verified from outside Railway's network). This value is needed at **build time as well as runtime**: Railway builds do not expose service variables to build stages unless declared as `ARG`; `web/Dockerfile` declares `ARG API_INTERNAL_URL` in both the builder and runner stages (founder's `538fa30`), and `web/next.config.ts` generates the `/api/*` rewrite destinations during `next build` — so the backend URL must be available when the image builds, not only when `next start` runs. A changed api private domain needs a web rebuild. Private networking is per-environment: production web reaches production api only. |
| `NODE_ENV` | Yes | `production`. |

**Do NOT set `NEXT_PUBLIC_API_URL`.** There are no browser-to-
backend calls by design (`web/next.config.ts` says so explicitly):
the browser calls same-origin `/api/*` and the web server proxies
them. A `NEXT_PUBLIC_*` value would be inlined into client code at
build time and would imply a direct browser call that must not exist.
If the web track ever adds a genuine `NEXT_PUBLIC_*` variable, it
must be set on the service *before* the build runs.

### db (Postgres) service

No manual variables. Railway provides `DATABASE_URL` (and
`PGUSER` / `PGPASSWORD` / `PGDATABASE` / `PGPORT` / `PGHOST`)
automatically. Do not copy the connection string into another
service by hand — use the §3 reference.

### Telegram bot (P1, later — do not create now)

When it lands it will need `TELEGRAM_BOT_TOKEN` (secret, founder-
provided) and the same `API_INTERNAL_URL` reference as web. No
other service is planned.

## §4 — Dashboard settings per service

Set these in each service's **Settings** tab (there is no
`railway.json` — see the note at the top).

| Setting | api | web |
|---|---|---|
| Root Directory | (empty — repo root) | (empty — repo root) |
| Dockerfile Path | `backend/Dockerfile` | `web/Dockerfile` |
| Watch Paths | `/backend/**`, `/src/**`, `/pyproject.toml` | `/web/**` |
| Healthcheck Path | `/health` | `/` |
| Healthcheck Timeout | 300 s (first start is slow: engine import + first CoinGecko call) | 120 s |
| Restart Policy | `ON_FAILURE`, max retries 3 | `ON_FAILURE`, max retries 3 |
| Public domain | **None** (internal-only) | **Generate one** (this is the app's URL) |
| Volume | `/app/evidence` (see §6) | None |

## §5 — Health checks, logs, timeouts, error handling

- **Health checks.** api: `GET /health` → `{"status":"ok",
  "version":"0.1.0","coingecko":{"used":N,"limit":500000}}`. The
  CoinGecko monthly total is read live from CoinGecko `/key` with a
  60 s cache, so a health-check loop does not burn a call per probe.
  If the lookup fails, `coingecko` reports `{"status":"unavailable",
  "used":null,"limit":500000}` — never a faked number. web: `GET /`
  must return 200; `GET /api/health` must return the backend's
  `/health` payload through the proxy (proves the private-network
  wiring, not just that web is up).
- **Structured logs.** The backend logs one JSON line per request
  (request id, route, duration, outcome) on the `tailproof.backend`
  logger, to stdout. Read them in Railway's Logs tab (build, deploy,
  HTTP and runtime logs). Do not write log files inside the
  container — container storage is ephemeral (§6).
- **Timeouts — investigations are slow by design.** A live JOB
  investigation takes ~24 s locally and ~15 CoinGecko calls.
  Correction 3 Dec 2026 ~11:19 WAT: the two deployed JOB runs took
  6.5 s / 6.9 s and exactly 15 CoinGecko calls each (the "≈17 calls"
  figure is superseded for deployed runs — it likely included
  retries or health reads). Budget: **≥ 120 s** end-to-end. The design already respects this:
  `POST /api/investigate` returns 202 immediately and the run
  happens in a background thread; the client polls
  `GET /api/investigations/{id}` until `completed`/`failed`. No
  request is held open for the whole investigation, and uvicorn has
  no request timeout that would kill a run mid-flight. The frontend
  must show progress while polling — never a fake instant result.
- **Error handling (what "failed" looks like — none of these is a
  crash).** Invalid mint → 422 with a clear error, never a report.
  Unknown investigation id → 404. Unknown session id on
  `/api/assistant` → a fresh session starts (the response carries
  the new id) rather than failing the turn. CoinGecko/RPC failure
  mid-investigation → the investigation records `failed` with an
  `error`, or the report verdict drops to `INSUFFICIENT EVIDENCE`
  with the failure disclosed — missing data is never turned into
  zero, and never into a reassuring conclusion. No LLM configured →
  assistant replies with `fallback: true`, a deterministic reply
  quoted from the stored report.

## §6 — Database persistence, evidence, caching

- **Postgres (Railway managed) is the durable store.** When
  `DATABASE_URL` is set, investigations, sessions and conversation
  context persist in Postgres (schema created lazily on first use).
  Postgres data survives deploys and restarts. Back it up before
  any manual schema change; there are no migrations in P0.
- **Without `DATABASE_URL` the api service still starts in local
  dev** — with an in-memory store, and everything is lost on
  restart. In production (`TAILPROOF_ENV=production`) it does not:
  the D-30 guard fails startup loudly instead (see §3). Do not
  treat a deploy without `DATABASE_URL` as a working production
  deploy — it will not start at all.
- **Evidence files need a volume.** Railway container storage is
  ephemeral: a redeploy wipes it. The backend's write-once evidence
  store (reports, walk pages, boundary trades) and the CoinGecko
  accounting ledger live on disk, so attach a Railway volume to the
  **api** service: **Mount Path `/app/evidence`**. With
  `TAILPROOF_EVIDENCE_DIR=/app/evidence/checks` and
  `TAILPROOF_ACCOUNTING_PATH=/app/evidence/accounting.json` (§3),
  evidence and counts survive deploys/restarts. Postgres rows
  reference evidence by filename + sha256; the files themselves live
  on this volume. (Do not set a `VOLUME` in a Dockerfile — Railway
  does not support it; the volume is a dashboard setting.)
- **Caching.** Deliberately minimal in P0. The `/health` CoinGecko
  `/key` read is cached 60 s (§5). Evidence is write-once: raw
  responses are cached once and never overwritten; retests are new
  timestamped files. No other caching layer is configured — do not
  add Redis or a CDN in P0.

## §7 — Usage monitoring (CoinGecko + Railway trial credit)

- **CoinGecko.** Plan: 500,000 calls/mo. Usage at last check
  (3 Dec 2026 ~11:19 WAT, live `/health` read): **4,948 / 500,000
  (0.99%)**. Cost per investigation: **15 calls** (deployed JOB
  runs, measured live — two runs, 15 calls each; the earlier "≈17"
  figure is superseded for deployed runs).
  The live count is always visible on `GET /health` (and via
  `/api/health` on the web service) — check it after every demo
  session. If usage ever jumps unexpectedly, the accounting ledger
  (`TAILPROOF_ACCOUNTING_PATH`, §6) shows the per-run counts.
- **Railway trial credit is temporary.** Check consumption in the
  Railway dashboard (Usage / Metrics per service) after the first
  deploy and after each demo day. **No paid upgrades, no paid
  services, no automatic billing without the founder's explicit
  approval.** If trial credit runs low, the decision is the
  founder's — do not enable billing to keep a demo alive.
- **What to watch.** Sustained high CPU/memory on web during builds
  is normal (Next.js builds are memory-heavy; Railway builds in the
  cloud). Sustained high CPU on api outside investigations, or a
  climbing restart count, is not — check the logs first.

## §8 — Dev/prod separation

- Railway **environments** are isolated copies of the project:
  production and staging have separate services, separate variables
  and separate private networks — production web cannot reach
  staging api. Deploy P0 to `production`. If a `staging` environment
  is wanted, create it in Railway (it gets its own Postgres and its
  own `DATABASE_URL`); **never point staging at the production
  database**.
- No Railway-specific application logic exists in the code (verified
  in `backend/README.md` and `web/next.config.ts`): the same
  Dockerfiles run anywhere that sets `$PORT` and the §3 variables.
  Railway is the host, not a dependency.
- Local dev stays local: backend via `uvicorn backend.main:app`,
  web via `npm run dev` in `web/`. `.env` is gitignored; never
  commit one.

## §9 — Custom domain (option, not configured)

A custom domain **may** be used if one is available — it is an
option, **not** configured here. Do NOT configure one without the
founder confirming the domain (§12). If confirmed later: add it in
the web service's Settings → Networking → Custom Domain, update DNS
as Railway instructs, then set `FRONTEND_ORIGIN` on api to the
custom-domain URL and redeploy api. Nothing else changes — the api
service stays internal-only.

## §10 — Verification after deploy

Run these in order; all must pass before the deploy counts as done.

1. Dashboard: both services healthy; no restart loop.
2. `GET <web-public-url>/` → 200, app renders.
3. `GET <web-public-url>/api/health` → 200 with the backend's
   `/health` payload (`status: ok`, live CoinGecko `used` count).
   This proves web → api private networking, not just web alone.
4. Investigate the demo mint **JOB**
   `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump` from a **mobile**
   viewport and a **desktop** viewport: report renders, evidence
   explorer shows transaction/pool references, no field is displayed
   as if its data existed when it does not.
5. Ask a natural-language follow-up **without repeating the mint**
   (session context must persist); if no LLM key is set yet, the
   reply must be the deterministic fallback (`fallback: true`),
   quoted from the stored report — not an invented answer.
6. Confirm CoinGecko usage moved by 15 calls for the investigation
   (compare `/api/health` before/after; correction 3 Dec 2026
   ~11:19 WAT — deployed JOB runs cost exactly 15 calls, not ≈17).

## §11 — What to send back

So deployment can proceed immediately on confirmation, send back:

- The **web public URL** and the **api private domain** (hostname
  only, e.g. `accomplished-optimism.railway.internal` — the
  FOUNDER-CONFIRMED private domain, 3 Dec 2026 ~11:30 WAT; expected
  value of `${{tailproof.RAILWAY_PRIVATE_DOMAIN}}`, not live-verified
  from outside Railway's network — never a secret).
- The **Postgres service name** used in the `DATABASE_URL`
  reference.
- The output of steps §10.2–§10.3 (status codes + the `/health`
  payload).
- The result of §10.4–§10.6 (did the JOB investigation complete?
  CoinGecko `used` before/after?).
- **Any error output, in full** — deploy logs, health-check
  failures, or 4xx/5xx responses — plus which step (§2) it happened
  at. Do not summarise errors away; paste them.
- Trial-credit remaining, if the dashboard shows it.

## §12 — Questions for the founder (do not guess)

1. **Project name** — what should the Railway project be called?
2. **Region** — which Railway region should the services run in?
3. **Service names** — CONFIRMED (correction 3 Dec 2026 ~11:30 WAT,
   founder, from the Railway dashboard fragments in the
   deployment-details message): backend service is `tailproof` (not
   `api`); Postgres service is `Postgres`. The web service name is
   still UNKNOWN — it was never confirmed; do not guess it. The
   `API_INTERNAL_URL` and `DATABASE_URL` references in §3 use the
   confirmed names verbatim, so a rename must be reflected there.
4. **Postgres plan/size** — which Railway Postgres plan/size?
   (P0 load is tiny — investigations/sessions only — but the choice
   is yours, not ours to guess.)
5. **Custom domain** — yes/no, and if yes, which domain? (See §9.
   Nothing is configured until you confirm.)
6. **Trial-credit budget/alerts** — is there a spend/usage level at
   which we should stop and ask before continuing? Any alert you
   want set?
7. **LLM key (separate decision, not blocking P0)** — the founder
   decision is Gemini primary / Groq fallback. Is a key approved /
   provided now, or does the P0 deploy go out with the deterministic
   fallback (`fallback: true`) and the key added at the Step 4 AI
   milestone?
8. **GitHub authorisation** — confirm the Railway account may be
   connected to the private repo `agbajeabdulsobur2024-hue/tailproof`
   (and which GitHub account authorises it, if that matters).

## §13 — What was verified, and what was not

*How the Dockerfiles were verified without a local Docker binary
(no Docker binary exists on this VM — `which docker` absent,
verified 3 Dec 2026; local container builds cannot be verified).*

Verified by review + local (non-Docker) runs, 3 Dec 2026:

- **Backend Dockerfile vs the landed backend track.** Reconciled
  line-by-line with `backend/main.py`, `backend/requirements.txt`
  (fastapi==0.165.0, uvicorn==0.55.0, httpx==0.29.0,
  psycopg[binary]==3.3.9) and `backend/README.md` (start command
  `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, from the
  repo root). The image mirrors a repo checkout: venv (engine
  installed via `pip install .`) + `src/` + `backend/`, WORKDIR
  `/app`. Verified live in a throwaway venv: `pip install .` +
  pinned requirements import cleanly, and the exact Dockerfile
  start command serves `GET /health` → 200 with a live CoinGecko
  read (correction 3 Dec 2026: the usage figure recorded here at the
  time of that local verification is superseded — the live figure is
  4,948 / 500,000, see §7). One real defect caught and fixed in
  review: an earlier draft ran `uvicorn main:app` from
  `/app/backend`, which would have failed because `backend/main.py`
  uses absolute `from backend.config import …` imports — the
  Dockerfile now uses the documented `backend.main:app` from `/app`.
- **Web Dockerfile vs the landed web track.** Reconciled with
  `web/package.json` (Next.js 16.5.0, React 19, `build`/`start`
  scripts), the committed `web/package-lock.json`, and
  `web/next.config.ts` (server-side `/api/*` rewrites to
  `API_INTERNAL_URL`, read at `next start` runtime — which is why
  the Dockerfile copies `next.config.ts` into the runner stage).
  Correction 3 Dec 2026 (founder's `538fa30`, missing from the audit
  until the D3 corrections): `API_INTERNAL_URL` is also needed at
  BUILD time, not only at runtime — Railway builds do not expose
  service variables to build stages unless declared as `ARG`, and
  `web/Dockerfile` declares `ARG API_INTERNAL_URL` in both the
  builder and runner stages because `next.config.ts` generates the
  `/api/*` rewrite destinations during `next build`. A changed api
  private domain needs a web rebuild.
  Verified live on disk-backed storage: `npm ci` from the committed
  lockfile (394 packages), `next build` compiles cleanly, `next
  start -H 0.0.0.0 -p $PORT` serves `/` → 200, and `/api/health`
  proxies through to the real backend → 200 with the live CoinGecko
  payload. (First `next build` attempt failed with `Bus error` —
  root cause was the 512 MB tmpfs `/tmp` at 93% full, not the app;
  the build succeeds on disk-backed storage. Railway builds in the
  cloud, so this is a local note only.)
- **Shell/syntax checks.** Both `CMD` strings pass `sh -n`; both
  `HEALTHCHECK` one-liners compile/run (Python `urllib` for api,
  Node `fetch` for web). Every `COPY` source in both Dockerfiles
  exists in the repo. `.dockerignore` patterns were checked not to
  exclude any `COPY` source.
- **Railway schema.** `railway.json` intentionally omitted — see
  the note at the top (Config as Code cutoff 2026-12-01, Railway's
  own support reply). The private-network wiring form
  (`http://${{tailproof.RAILWAY_PRIVATE_DOMAIN}}:${{tailproof.PORT}}`)
  follows Railway's own lockdown guide and reference-variable docs.
  (Correction 3 Dec 2026: the pre-deploy form used the assumed `api`
  service name — the live backend service is `tailproof`;
  `${{tailproof.RAILWAY_PRIVATE_DOMAIN}}` is expected to resolve to
  `accomplished-optimism.railway.internal`, founder-confirmed 3 Dec
  2026 ~11:30 WAT.)

**Not verified (cannot be, from here):** the Railway cloud build
itself (no Docker binary, no Railway account access from this VM —
by design, §12). The Railway build is the verification step for the
Dockerfiles. If the build fails, send back the full log (§11) —
the most likely causes are a missing `Dockerfile Path` / wrong
`Root Directory` (§1/§4), not the Dockerfiles themselves.

*Related docs: `docs/IMPLEMENTATION_ASSESSMENT.md` §5 (Railway-only
deployment plan), `docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md` §10,
`backend/README.md`, `web/next.config.ts`.*
