# Tailproof — Production Configuration and Security Boundaries

**Verified against:** `backend/config.py`, `backend/main.py`, `backend/auth.py`,
`backend/public_api.py`, `.env.example` on `main` HEAD `8554a5b`, 6 Dec 2026
(master-closure workstream E), plus the live `/health` reading of 6 Dec
2026 ~15:00 WAT (deployed SHA `8554a5b`).

## 1. Services (Railway)

| Service | Role | Live name (founder-confirmed) |
|---|---|---|
| `tailproof` | Python + FastAPI backend incl. the intelligence engine (`backend/Dockerfile`, `uvicorn backend.main:app` on `$PORT`). Public domain `https://tailproof-production.up.railway.app`. | `tailproof` (NOT `api` — corrected 3 Dec 2026) |
| Web (Next.js) | Frontend. Proxies `/api/*` to the backend via rewrites (`API_INTERNAL_URL`, needed at build time as well as runtime). Public domain `https://accomplished-optimism-production-d09a7522.up.railway.app` (3 Dec 2026 record; not re-verified 6 Dec). | Name never confirmed — UNKNOWN; do not guess. |
| `Postgres` | Railway managed PostgreSQL: investigations, sessions, conversation context, tasks, subscriptions, events. | `Postgres` |
| Telegram worker | `python -m backend.telegram.worker` (polling). The ONLY worker service on the founder's Railway. | "tailproof telegram worker" (founder screenshot, 6 Dec ~02:00 WAT) |
| Monitor worker | `python -m backend.monitor_worker`. | **Deployed and running** (Railway worker service; live `/health`: `worker.status: healthy`). |

No `railway.json` by design. The merge → Railway auto-deploy chain is
working (each merge landed and the deployed SHA moved). Deployment
identification: `/health` → `deployment.commit_sha` (WS7 gap 65).

## 2. Environment variables

Reference: `.env.example` (placeholders only — never put real keys or URLs
in it; `.env` is gitignored). Values are read at runtime only.

| Variable | Required in production? | Notes |
|---|---|---|
| `TAILPROOF_ENV` | Yes — `production` | `development` default. Production makes `DATABASE_URL` mandatory (D-30 guard — see §3). |
| `DATABASE_URL` | **Yes, mandatory in production** | Railway Postgres reference, e.g. `${{Postgres.DATABASE_URL}}`. Local dev may leave it unset (in-memory store). |
| `TAILPROOF_EVIDENCE_DIR` | **Yes, for production** (D-28.6) | Write-once evidence files (reports, walk pages, boundary trades). On Railway: the `/app/evidence` volume, e.g. `/app/evidence/checks`. |
| `TAILPROOF_ACCOUNTING_PATH` | **Yes, for production** (D-28.7) | CoinGecko accounting ledger, e.g. `/app/evidence/accounting.json` (on the volume, so counts survive restarts). Unset → in-memory counts only. |
| `COINGECKO_API_KEY` | **Yes** | Paid key. `/key` reports plan `"Other"`, 500 req/min, 500,000 calls/mo — the plan name is UNRECONCILED (user describes it as Analyst; gated-endpoint entitlement UNKNOWN — see `docs/DATA_SOURCES.md`). Inside Muse, requests go through the registered `custom.coingecko` connection. |
| `SOLANA_RPC_URL` | No (default `https://api.mainnet-beta.solana.com`) | Public Solana RPC, no key. |
| `FRONTEND_ORIGIN` | Yes | CORS allow-list, single origin — the web service's public domain. |
| `API_INTERNAL_URL` | Yes | `http://${{tailproof.RAILWAY_PRIVATE_DOMAIN}}:${{tailproof.PORT}}` — needed at build time as well as runtime (declared as `ARG` in both Dockerfile stages; `next.config.ts` generates rewrite destinations during `next build`). Plain `http` (private network, no TLS on `.railway.internal`). |
| `GROQ_API_KEY` | Yes (live LLM) | Groq is the live provider (`openai/gpt-oss-120b`, free tier, 8,000 TPM). With `LLM_PROVIDER` unset and `GROQ_API_KEY` set, Groq is auto-selected. |
| `LLM_PROVIDER` / `LLM_MODEL` | Optional | `LLM_PROVIDER=groq` explicit; `LLM_MODEL` overrides the default. **Do not set `LLM_PROVIDER=gemini`** — Gemini is STOPPED by founder decision (4 Dec 2026) and `get_provider_chain()` excludes it absolutely. |
| `GEMINI_API_KEY` | Set, but inert | Set on the Railway `tailproof` service; resolves to no provider while the stop stands. `GeminiProvider` remains for explicit construction/tests only. |
| `OPENROUTER_API_KEY` | Optional | Never auto-selected (D-25 rules it out as primary). |
| `LLM_API_KEY` | Optional fallback | Generic fallback, read only after the provider-specific key. |
| `TELEGRAM_BOT_TOKEN` | Worker service only | Set only on the Telegram worker service; never in a commit or log. |
| `TAILPROOF_API_BASE_URL` | Worker services | Public base URL of the API service, e.g. `https://tailproof-production.up.railway.app`. Local default `http://localhost:8000`. |
| `TAILPROOF_LINK_SECRET` | API + worker services | HMAC-SHA256 key for Telegram link codes. Set on both services (6 Dec ~02:11 WAT). 32 random bytes recommended. Value not saved anywhere — if lost, generate a fresh one and set it on both. |
| `TAILPROOF_API_KEYS` | Only if enabling the public API | `tenant_id:secret` pairs (F1: split on the last colon). Secrets held in memory only, never logged or printed. **A configured key alone never exposes anything** — the surface stays disabled unless `TAILPROOF_PUBLIC_API_ENABLED` is set. |
| `TAILPROOF_PUBLIC_API_ENABLED` | No (default `false`) | Master switch for the public API/MCP surface. See §4. |
| `TAILPROOF_OIDC_ISSUER` / `TAILPROOF_OIDC_CLIENT_ID` / `TAILPROOF_OIDC_CLIENT_SECRET` / `TAILPROOF_OIDC_REDIRECT_URI` | For web login | Auth0 tenant `tailproof.eu.auth0.com`, client ID `F1PlSMJ1bNPTGH2jfnfuBlWPbUoNZhRn` (public). **F3 OPEN: the client secret is NOT set on the deployed backend** — full web login cannot complete until it is (founder-held; setting it is a deployment change). OIDC scopes default to `openid` only (recorded founder decision). |
| `TAILPROOF_HEALTH_LIVE_USAGE` | No (default off) | `1` re-enables a live CoinGecko `/key` read from `/health` (each read spends one call). Default: usage from cache/snapshot or `"unavailable"`. |
| `TAILPROOF_MONITOR_POLL_SECONDS` | No (default 60) | Monitor worker tick interval. |
| `TAILPROOF_ALLOW_LIVE_COINGECKO` | **RETIRED — do not set** | WS4 (merged 5 Dec 2026, `d0475d3`) removed the freeze guard; no code reads this variable. CoinGecko is never deliberately blocked, frozen or disabled — the circuit breaker is the cost control. |
| `PORT` | Railway sets it | Backend default 8000. |

## 3. Production guards (fail-loud, not fail-silent)

- **D-30 Postgres guard:** in production (`TAILPROOF_ENV=production`),
  `DATABASE_URL` is mandatory and the store is verified against it at
  startup (5 s connect + schema init + `SELECT 1`) before traffic. The
  app refuses to start rather than silently falling back to an in-memory
  store. `/health` reports `store` + `database` status; the database
  check itself reports, it does not fail the check.
- **CoinGecko circuit breaker:** refuses new CoinGecko spend at 90% of
  the monthly quota (450,000 of 500,000) and refuses when usage cannot be
  established. The refusal applies to the SPEND, not the investigation —
  the record is created and reaches terminal `failed` with the breaker's
  plain-language reason, zero calls made. Per-attempt accounting counts
  every call including retries. No freeze exists any more (removed by
  founder decision).
- **Degraded investigations (WS7 gap 46):** whether a budget-refused
  investigation degrades to a Solana-only run instead of failing is
  reported on `/health` as `degraded_investigations` (true exactly when
  the starter was wired with a degraded runner — the production default).
  The Telegram worker reads this flag to decide whether a budget refusal
  may proceed degraded.
- **Startup provider logging:** the startup log names the provider that
  will serve (from the actual provider chain, not from env presence
  alone) without ever touching a key value. (Note: one comment in
  `backend/config.py` still describes the live Railway configuration as
  "GEMINI_API_KEY only — no live LLM"; that comment is stale — Groq is
  live — and is a code-comment fix for a later pass, not a docs change.)

## 4. Security boundaries

- **Public API / MCP — default deny (founder decision 6).** The surface
  must be explicitly enabled (`TAILPROOF_PUBLIC_API_ENABLED=1`) AND the
  caller must present a valid bearer token. Disabled → 403 for every
  route; enabled but unauthenticated → 401. Nothing on this surface is
  ever globally listable (tenant-isolated). Live state 7 Dec 2026:
  `public_api_enabled: true`, `keys_configured: 1`,
  `oidc_configured: true` (deployed SHA `409caf8`). Enabled 6 Dec 2026
  on founder approval. Tasks/subscriptions lifecycle proven live
  (external-key PAPI tests PASS, 7 Dec).
- **No credentials in the repo.** Never put API keys, tokens, or
  credentials in files, commits, logs, or docs. Keys live in the secure
  connectors or in `.env` (gitignored). `.env.example` carries
  placeholders only. Secrets are held in memory only, never logged or
  printed (`backend/config.py`, `backend/auth.py`).
- **`/health` leaks no secrets.** The `deployment` object carries names
  and booleans only — commit SHA, branch, environment, Railway ids,
  behaviour flags. Never a secret, key, token, password or connection
  string.
- **CORS:** single-origin allow-list (`FRONTEND_ORIGIN`). The API does
  not serve the frontend's pages; the frontend proxies `/api/*`.
- **OIDC:** standard-only, stdlib-only (no PyJWT / cryptography
  dependency). RS256 verification is `pow` + PKCS#1 v1.5 + SHA-256
  DigestInfo, cross-checked against OpenSSL. PKCE S256 on every login.
  ID-token validation, tenant derivation from the token. The "Dev Keys"
  alert concerns the Google social connection, not email login — it must
  be fixed before production use.
- **Telegram link codes:** HMAC-SHA256 over `TAILPROOF_LINK_SECRET`, TTL
  10 minutes, single-tenant, issued only to an authenticated principal
  over the gated route. Codes are sent only to the bot in a private chat,
  never to a group or channel.
- **Rate limits:** per-user / per-group / per-channel Telegram caps on
  top of the global CoinGecko budget gate; public-API rate limiting per
  tenant (see `backend/public_api.py`).
- **No swaps, no trading, no wallet interaction.** Read-only only. The
  product never builds a swap in-chat, never pre-fills amount/direction,
  and links out to Jupiter only on a plain-language summary.
- **$0 budget:** no purchases, subscriptions, paid datasets, no new
  accounts, no exceptions unless explicitly approved.

## 5. Configuration state (honest list, updated 7 Dec 2026)

| Item | State | What unblocks it |
|---|---|---|
| Public API / MCP surface | Enabled on this deployment (`public_api_enabled: true`, `keys_configured: 1`, live `/health` 7 Dec 2026) | Enabled 6 Dec 2026 (founder approval; `TAILPROOF_PUBLIC_API_ENABLED=1`, `TAILPROOF_API_KEYS` set). Default deny (decision 6) still stands — disabled by default, enabled explicitly. MCP is not exposed. |
| Full web login (F3) | Deployed — OIDC client secret set and proven (sign-in verified live twice, 6–7 Dec 2026) | F3 CLOSED 6 Dec 2026. Nothing outstanding. |
| Monitor worker | Deployed and running (Railway worker service; live `/health`: `worker.status: healthy`, `tick_count: 502`) | Deployed 6 Dec 2026. Nothing outstanding. |
| Telegram `/link` round-trip (O3) | Never run | Issue a code for the real tenant; founder sends `/link <code>` in a private chat. |
| Telegram `/investigate` live | Run live 6 Dec 2026 22:47 WAT (investigation `a06b6fdde532497692d57874dbda652d`) | Done. `/link` round-trip still owed (blocked on the founder's OIDC session id). |
| D1 double-reply | Open | Founder checks Railway Deployments tab / worker logs. |
| D6 BotFather menu | `/link`, `/unlink` not listed | Founder runs `/setcommands` in @BotFather. |
| Groq 429 headroom | Provider constraint (8,000 TPM) | None at $0 — design around it (space live calls ~1 turn/min). |
| Hackathon deadline | Working date 15 Dec 2026, **official date unverified** (15 vs 18 Dec discrepancy flagged, not re-checked) | Re-verify against the official source. |

## 6. Cost position (6 Dec 2026 ~15:00 WAT, live `/health`)

CoinGecko **6,700 / 500,000 used (1.34%)**; breaker refuses new spend at
450,000; headroom 443,300 calls ≈ 27,700 investigations at 16 calls
each. Per-investigation cost measured 16 calls (ABR/GROKTIMUS 4 Dec;
run 3, 6 Dec). Successive `/health` reads drift +1 per read (the read
itself is counted) — small deltas between reads are not investigations.
Monthly run-rate is $0 (key already held; Birdeye free; public RPC
keyless; Railway on the founder's existing account/trial — trial credit
is temporary, monitor consumption; no paid upgrades without explicit
approval).
