# Tailproof — architecture detail

Moved from the README on 12 Dec 2026 so the README stays readable. Content preserved; dated figures keep their dates and builds.

## Deployment

Railway: API service `tailproof` (FastAPI, `backend/Dockerfile`), Web
(Next.js), Postgres. Environment variables come from `.env.example`; in
production `DATABASE_URL` is mandatory — the app fails startup rather than
silently falling back to an in-memory store (D-30 guard). No `railway.json`
by design. See `docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md`.

### Health check

`GET /health` (proxied at `/api/health` on the web app) reports `status`,
`version`, `coingecko`, `store`, `database`, `queue`, `public_api` and
`monitoring`. By default it never spends a CoinGecko call: usage comes
from the 60 s cache or the persisted last-known snapshot, labelled
"snapshot" or "stale" — a live `/key` read happens only with
`TAILPROOF_HEALTH_LIVE_USAGE=1`.

Deployment identification (WS7 gap 65, spec §17 ID 65) is implemented
(commit `927cddd`), independently verified, and merged 5 Dec 2026
(merge `494fe03`). It adds an
additive `deployment` key to `/health`: the exact deployed commit SHA,
resolved `RAILWAY_GIT_COMMIT_SHA` → `TAILPROOF_DEPLOY_SHA` override →
build-time `backend/VERSION` → local git HEAD → honest `"unknown"`,
plus branch, environment, Railway environment/service/deployment ids,
and behaviour flags — names and booleans only, no secrets. All existing
health fields are unchanged. Two limits: the Dockerfile build-time step
was read-verified only (no Docker binary locally), and the live check —
deployed `deployment.commit_sha` against the Railway deploy log — is
still outstanding; it needs a fresh authorised `/health` hit.

## Architecture and agent autonomy

Next.js frontend (`web/`) over a FastAPI backend (`backend/`) and a
stdlib-only deterministic engine (`src/tailproof/`), on Railway with
Postgres and a write-once evidence volume. CoinGecko supplies market
intelligence; Solana RPC supplies the independent on-chain check; the
two are never blended into one figure. Investigations run as durable
tasks (queue, leases, checkpoints, recovery, idempotency) planned by
a deterministic planner, or by an LLM planner when Groq is configured
with deterministic fallback. The agent decides what to investigate
next and which registered tools to call; deterministic systems retain
authority over every factual claim and over what Tailproof is
permitted to conclude, and the number validator blocks any generated
figure that does not match a stored fact. Detail:
`docs/ARCHITECTURE.md`, `docs/AGENT_ARCHITECTURE.md`,
`docs/AI_INVESTIGATOR.md`.

## The AI investigator

The investigator interprets the objective, invokes registered tools, and presents the evidence the deterministic engine measured. The deterministic engine owns every factual claim; the number validator blocks any figure the LLM generates that does not match a stored fact, and the reply then falls back to the exact stored quotation. LLM planning (`LLMPlanner`) is wired but has not yet been observed producing a valid plan live.

- Provider: **Groq**, model `openai/gpt-oss-120b` (free tier, 8,000 TPM).
  **Eight** registered server-side tools (`investigate_token`,
  `await_investigation`, `get_market_overview`,
  `get_liquidity_observations`, `compare_tokens`, `get_evidence`,
  `get_risk_findings`, `analyse_volume_liquidity_relationship`); a
  two-round tool loop; a deterministic fallback when no provider is
  configured or the provider fails, clearly labelled as such. The
  autonomous loop runs investigations as durable WS1 tasks through the
  WS2 runtime (deterministic planner, or `LLMPlanner` when Groq is
  configured — live `/health` reports `llm_provider: groq`, but no live
  run has ever observed `LLMPlanner` producing a valid plan).
- **Gemini is stopped** by founder decision (4 Dec 2026) after five
  consecutive deployed failures — no Gemini calls are made while the stop
  stands, even when a Gemini key is set.
- Live turns verified on the deployed app (4 Dec 2026): Groq tool calls with
  evidence references, follow-up context retained across turns. Re-proven
  6 Dec 2026: acceptance run 3 (17 real retrieval tool calls across
  follow-ups, zero new CoinGecko calls) and the Groq re-proof (provider
  `groq`, fallback `false`, 4.13 s, quoting the exact boundary-liquidity
  figure). Groq 413s are fixed by prompt budgeting (merged `22c1b44`);
  `too_large_hits: 0` since. Groq 429 rate-limiting persists
  (`rate_limit_hits` 3→4 during integration verification) — a provider
  constraint at $0, not a defect. Full detail: `docs/AI_INVESTIGATOR.md`
  and `docs/AGENT_ARCHITECTURE.md`.

## Telegram

Telegram bot **@tailproof_bot** (id 9206581769, polling only, no webhook).
`/start` and `/help` answered live (5 Dec 2026 ~23:53 WAT); investigate
from chat with the same shared engine; completed results are published with
attribution. Per-user, per-group and per-channel rate limits sit on top of the
global budget gate. The worker is a separate Railway service (`python -m
backend.telegram.worker`) — the only worker service on the founder's
Railway — and makes no CoinGecko or LLM calls itself (thin client over
the FastAPI backend). Handler simulation: 40/40 tests pass. **Done live:**
`/investigate` ran 6 Dec 2026 22:47 WAT (investigation
`a06b6fdde532497692d57874dbda652d`, JOB mint). **Not yet
done live:** the `/link` round-trip
has never run (code must be issued for the real tenant, then the founder
sends `/link <code>` in a private chat); D1 — fix merged (durable update-id claim); live re-verification on the current build is owed if the submission claims it. D6 — `/setcommands` still owed (menu state as of 6 Dec: start, help, investigate, compare, evidence). `TAILPROOF_LINK_SECRET`
is set on both the Worker and API services (6 Dec ~02:11 WAT). Full detail:
`docs/TELEGRAM_DEPLOYMENT.md`.

## Evidence and classifications

- Findings: **VERIFIED** (required verification process) / **OBSERVED**
  (directly returned or recorded, no implied verification) / **INFERRED**
  (reasoned conclusion from available observations) / **UNKNOWN**
  (insufficient or unavailable evidence). An inference is never presented as a
  verified observation; UNKNOWN is never converted into a negative finding.
- Measurements: **EXACT** / **PARTIAL** / **UNAVAILABLE**. Missing data is
  shown as unknown, never zero. Coverage beyond the cap is unknown, not zero.
- Every finding carries its evidence: transaction signatures, pool addresses,
  and stored files with sha256 hashes. If a hash doesn't match, the evidence
  doesn't support the finding.

## Layout

- `docs/` — product, architecture, research status, data sources, decisions.
- `research/` — imported prior research (frozen, with provenance).
- `src/tailproof/` — providers (CoinGecko, Solana RPC), liquidity (Route C),
  identity, experiments, population, config. The engine is stdlib-only.
- `backend/` — FastAPI app, AI investigator, Telegram worker, circuit breaker.
- `web/` — Next.js frontend.
- `tests/` — unit (synthetic fixtures), integration (live-data verification).
- `scripts/` — runnable tools. `evidence/` — reports and manifests.

## Rules

- $0 budget: no purchases, subscriptions, paid datasets, new accounts.
- Frozen Signal A: R = trailing-24h volume / liquidity at creation+24h,
  flag R > 50. Never change the denominator, threshold or outcome. Signal A
  is UNVALIDATED; the experiment verdict is INCONCLUSIVE. Never present it
  as validated, and never build a safety score or a trade signal on it.
- Never interpret missing data as zero. Never present synthetic tests as
  historical validation. Never put credentials in code, commits or logs.
- Tailproof is separate from Scout (product). Do not touch Scout.

---

Powered by CoinGecko (https://www.coingecko.com). Solana data from independent
on-chain RPC (Helius / public Solana RPC).

