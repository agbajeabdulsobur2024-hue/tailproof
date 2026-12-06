# Tailproof backend (FastAPI) — Track C

Wraps the shared intelligence engine (`tailproof.service.check_mint`).
It never reimplements the investigation pipeline. The engine stays
stdlib-only; this app has its own `requirements.txt` — do not add
these dependencies to the repo `pyproject.toml`.

## Run locally

```bash
cd ~/workspace/tailproof
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
# or: PORT=8000 .venv/bin/uvicorn backend.main:app
```

Health: `GET http://127.0.0.1:8000/health`
Docs: `GET http://127.0.0.1:8000/docs` (FastAPI Swagger UI)

Investigations run in a background thread; `POST /api/investigate`
returns 202 immediately and the client polls
`GET /api/investigations/{id}` until `status` is `completed` or
`failed`. A live JOB investigation takes ~24 s and ~17 CoinGecko
calls.

## Environment variables

| Variable | Required | Default / notes |
|---|---|---|
| `PORT` | No | `8000` |
| `FRONTEND_ORIGIN` | No | `http://localhost:3000` (CORS allow-list, single origin) |
| `TAILPROOF_ENV` | No | `development`. Set `production` on Railway: `DATABASE_URL` becomes mandatory and the app verifies live PostgreSQL (connect + schema) at startup, failing loudly instead of falling back to MemoryStore (D-30). Any other value fails config load. |
| `DATABASE_URL` | **Yes in production** | Unset → in-memory store (local dev only, data lost on restart). Set → Postgres store (Railway managed Postgres in production). In production (`TAILPROOF_ENV=production`) a missing, invalid, or unreachable URL, or a schema that cannot be initialised, fails startup with a clear error. |
| `COINGECKO_API_KEY` | No | Unset → requests go through the registered helper (inside Muse). Set → direct transport. Never commit a key. |
| `SOLANA_RPC_URL` | No | `https://api.mainnet-beta.solana.com` (public, keyless) |
| `TAILPROOF_ACCOUNTING_PATH` | No | JSON file persisting CoinGecko request counts across restarts. Unset → in-memory counts only. A sibling `<stem>.requests.jsonl` holds the per-request ledger (WS7 GAP 52): exactly one record per CoinGecko attempt (timestamp, endpoint, task/investigation id where known, success/failure classification, live cost), including `cached` (zero live cost) and `breaker_refused` records. Aggregates count live attempts only; the ledger reconciles against them. |
| `TAILPROOF_HEALTH_LIVE_USAGE` | No | Unset / anything but `1` (default): `/health` never triggers a live CoinGecko `/key` call — usage comes from the existing cache when fresh, else `unavailable`. Set `1` to re-enable the live read (founder opt-in only; a health-check loop otherwise burns one credit per fresh process). |
| `TAILPROOF_DEPLOY_SHA` | No | Explicit deployed-commit override for `/health` (WS7 gap 65, spec §17 ID 65). Only used when Railway does not provide `RAILWAY_GIT_COMMIT_SHA` (e.g. a manual image deploy): set it to the exact deployed commit SHA. Never a guessed value — unset means `/health` falls back to the build-time `backend/VERSION` file, the local git HEAD, or the honest `"unknown"`. |
| `RAILWAY_GIT_COMMIT_SHA` | No — Railway-provided | Railway injects this automatically into GitHub-triggered builds and deployments (the commit that triggered the deploy). Nothing to configure; `/health` reads it as the primary deployed-commit source. Also available to the Docker build, where it is written to `backend/VERSION` (see `backend/Dockerfile`). |
| `TAILPROOF_EVIDENCE_DIR` | No | `evidence/checks` under the repo root (write-once evidence store, same as the CLI). |
| `LLM_PROVIDER` / `LLM_API_KEY` | No | Read by Track E's provider code (`src/tailproof/ai/`). Unset → the assistant degrades to a deterministic reply quoted from the stored report (`fallback: true`). |
| `TAILPROOF_PUBLIC_API_ENABLED` | No | `1` enables the authenticated public API (`/api/tasks`, `/api/subscriptions`, `/api/events`, `/api/identity/telegram-link`); anything else (default) keeps the whole surface denied (403), even for a valid key or a logged-in session. A configured key alone never exposes anything. |
| `TAILPROOF_API_KEYS` | No | External-integration bearer keys: `tenant_id:secret` pairs, comma-separated (e.g. `partner-a:<secret-a>,partner-b:<secret-b>`). Secrets must NOT contain `:` (the parser splits on the last `:`; a `:` in a secret fails config load loudly). The only colon-bearing tenant-id shape is an OIDC tenant id `oidc:{host}:{sub}`. Keys are held in memory only, never logged, never returned. Missing/empty → no API-key credential authenticates (401). |
| `TAILPROOF_OIDC_ISSUER` / `TAILPROOF_OIDC_CLIENT_ID` / `TAILPROOF_OIDC_CLIENT_SECRET` / `TAILPROOF_OIDC_REDIRECT_URI` | No | Standard OIDC login (Auth0). All four are required: login is denied (503 at `/api/auth/login`) while any is unset — the client secret is what the token exchange needs, so it is part of "configured", not optional. |
| `TAILPROOF_LINK_SECRET` | No | HMAC secret for Telegram link codes (`/api/identity/telegram-link` → `/link` in a private chat). Linking is disabled (503) while unset. |

## Public API authentication (decision 6)

The public surface (`/api/tasks`, `/api/subscriptions`, `/api/events`,
`/api/identity/telegram-link`) is default-deny and tenant-isolated:
every record is owned by exactly one tenant (`owner == tenant_id`),
lists are always owner-scoped, a foreign id is reported as unknown
(404 — existence never leaks across tenants), and creation is
rate-limited per tenant (20 task creations/hour; 20 subscriptions
max per tenant, enforced again by the monitor service). The same
operations back the MCP server, so API and MCP share the model.

Two credential types share the one `TAILPROOF_PUBLIC_API_ENABLED`
gate — both are denied (403) while the surface is disabled:

1. **API key (external integrations):** `Authorization: Bearer <secret>`
   where the secret is the value configured for that tenant in
   `TAILPROOF_API_KEYS`. Comparison is constant-time over a SHA-256
   digest; the secret never appears in logs or responses. Service
   API keys must never be put in frontend code — the browser uses
   credential type 2.
2. **OIDC web session (the browser user):** the session id is sent as
   the `X-Session-Id` header (preferred — it stays out of URLs) or
   the `session_id` query parameter (the `/api/auth/me` convention)
   and resolved server-side. Only a session whose `tenant_id` was set
   by the validated OIDC callback (ID-token signature, iss, aud,
   exp, nonce, PKCE, state) authenticates, and only while OIDC is
   fully configured — removing the OIDC configuration disables
   session access too. An anonymous session (no `tenant_id`) or an
   unknown session id is denied (401). A web user therefore reaches
   exactly the tasks and subscriptions owned by their own Auth0
   identity — the same tenant the assistant already uses for that
   session's tasks.

**Key provisioning / rotation / revocation (env-only, Railway):**
generate each secret with `openssl rand -hex 32` (64 hex chars, no
`:`); the founder sets `TAILPROOF_API_KEYS` on Railway and the
service restarts with the new values. To rotate a key, replace its
secret and restart — the old secret stops working at the restart.
To revoke, remove the tenant's pair from the variable and restart.
There is no in-app key store and no scope model: every configured
key has full task/subscription access within its own tenant only.
`/health` reports `public_api: {"enabled", "keys_configured",
"oidc_configured"}` — counts and booleans only, never a secret.
Auth decisions are audit-logged (tenant, method, non-secret key id,
outcome) with no credential value.

Railway provides `PORT` and `DATABASE_URL`; the app also reads
Railway's automatic deployment variables (`RAILWAY_GIT_COMMIT_SHA`,
`RAILWAY_GIT_BRANCH`, `RAILWAY_ENVIRONMENT_NAME`,
`RAILWAY_SERVICE_NAME`, `RAILWAY_DEPLOYMENT_ID`) for `/health`
reporting only (WS7 gap 65) — no Railway-specific behaviour
beyond reporting them, and the app runs the same without them.
The start command is `uvicorn backend.main:app --host 0.0.0.0
--port $PORT`.

## API

- `GET /health` → `{"status":"ok","version":"0.1.0","deployment":{"version":"0.1.0","commit_sha":"<sha>|unknown","commit_source":"railway"|"build"|"env"|"git"|"unknown","commit_branch":"main"|null,"environment":"development"|"production","railway_environment":"production"|null,"railway_service":"tailproof"|null,"railway_deployment_id":"<id>"|null,"public_api_enabled":false,"health_live_usage":false,"llm_provider":"groq"|null,"coingecko_key_configured":false,"telegram_configured":false},"coingecko":{"used":N,"limit":500000},"store":"postgres"|"memory","database":{"status":"ok"|"unavailable"|"not_configured"}}`.
  `deployment` (WS7 gap 65, spec §17 ID 65) records the exact deployed commit plus the non-sensitive environment configuration, so the running deployment can be identified from outside without the Railway dashboard: compare `deployment.commit_sha` against the SHA in the Railway deploy log for the `tailproof` service (Deployments tab → the deploy's commit). `commit_source` names where the SHA came from (`railway` = `RAILWAY_GIT_COMMIT_SHA`, `build` = the Docker build-time `backend/VERSION` file, `env` = `TAILPROOF_DEPLOY_SHA`, `git` = local checkout HEAD, `unknown` = no source had a SHA). No secrets are ever reported: names and booleans only.
  The monthly total is NEVER read live by default (no-live-cost mode, E2): it comes from the existing usage cache when a fresh value is present, and otherwise `coingecko` is `{"status":"unavailable","used":null,"limit":500000}` — never a faked number, never a live `/key` call. `TAILPROOF_HEALTH_LIVE_USAGE=1` re-enables the live read. `store` names the active storage backend;
  `database` reports Postgres readiness from a cached lightweight
  `SELECT 1` (30 s cache). In production the startup guard (D-30)
  refuses to start without a reachable, schema-ready PostgreSQL, so
  a running production `api` must report `"store": "postgres"` and
  `"database": {"status": "ok"}`.
- `POST /api/investigate` `{"mint","pool"?}` → 202 `{"investigation_id","status":"running"}`.
  Invalid mint → 422 with a clear error, never a crash, never a report.
- `GET /api/investigations/{id}` → full record (`running`/`completed`/`failed`).
  Report fields present only when completed; `error` only when failed. 404 when unknown.
- `GET /api/investigations?limit=20` → recent investigations, newest first (summaries).
- `POST /api/assistant` `{"session_id"?,"message","mint"?,"investigation_id"?}` →
  `{"session_id","reply","tool_calls":[{"name","arguments"}],"evidence_refs","provider","fallback"}`.
  Session context (current mint/investigation) persists, so follow-ups
  need not repeat the mint. An unknown `session_id` starts a fresh
  session (the response carries the new id) rather than failing the turn.
  With `"async_turn": true` (D-INT-2) the turn is created as a WS1 task
  and returns 202 with the turn stub; poll `GET /api/assistant/turns/{turn_id}`
  (or list `GET /api/assistant/turns?session_id=…`) for the answer. One
  active turn per session (409 while one runs); `Idempotency-Key` replays
  the original turn instead of executing twice.

## Tools (server-side only)

`investigate_token(mint)`, `get_market_overview(investigation_id)`,
`get_liquidity_observations(investigation_id)`,
`get_evidence(investigation_id, ref)` — see `backend/tools.py`.
Tool results are structured engine outputs; the LLM never receives
raw provider envelopes and never invents facts.

## Tests

```bash
cd ~/workspace/tailproof
.venv/bin/python -m pytest tests/backend/ -q
```

`tests/backend/` covers: health, investigate 202 + poll to completed
(mocked engine), invalid mint 422, unknown investigation 404,
assistant with a mocked provider (tool call executed, follow-up keeps
context without repeating the mint), assistant with no provider
(`fallback: true`, deterministic reply from the stored report),
MemoryStore round-trips, and PostgresStore against a mocked
connection. The gated live-store tests run against a real local
PostgreSQL 16 (see "Local PostgreSQL" below); production Postgres
verification still happens at Railway deploy. One live-engine test (JOB mint) proves the real
engine is wired, not a mock; it is skipped unless
`TAILPROOF_LIVE_TEST=1` is set, so the default suite stays fast and
does not consume CoinGecko calls.

## Local PostgreSQL

Local PostgreSQL lives outside the repo (and outside `/home/hatch`):
a VM replacement wipes it — reinstall with:

```bash
apt install postgresql-16
pg_ctlcluster 16 main start
sudo -u postgres psql -c "CREATE USER tailproof PASSWORD 'tailproof-local' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE tailproof OWNER tailproof;"
```

Then run the gated live-store tests (throwaway DB per run):

```bash
DATABASE_URL=postgresql://tailproof:tailproof-local@127.0.0.1:5432/tailproof \
  TAILPROOF_LIVE_POSTGRES=1 .venv/bin/python -m pytest tests/backend/test_store_live.py -q
```
