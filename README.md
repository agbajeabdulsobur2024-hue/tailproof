# Tailproof

Evidence-backed Solana token intelligence. Paste a token mint and Tailproof
writes down what it found, what it only identified, and what it does not
know — in plain language, with the evidence next to every claim.

**Live app:** https://accomplished-optimism-production-d09a7522.up.railway.app

**Repo:** public, `agbajeabdulsobur2024-hue/tailproof`, branch `main`
(262 commits, 2–6 Dec 2026; HEAD `cb4964c` at the time of writing).

**Track:** AI Agents — CoinGecko × Superteam Long Tail hackathon.

**Status (6 Dec 2026):** Stage 1 investigation engine shipped and live-verified;
workstreams WS1–WS6 all merged to `main` (see "What was built"), and the WS7
gaps (46, 52, 65) and frontend audit fixes are merged too. G55 is
explicitly PARTIAL (see "In progress — not yet shipped").
No safety score, no trading, no signal. Signal A is UNVALIDATED; the
experiment verdict is INCONCLUSIVE — see `docs/RESEARCH_STATUS.md`.

Market data in this product is powered by CoinGecko.
Powered by CoinGecko (https://www.coingecko.com).

## What it does

1. **Paste a mint.** One Solana token mint address is the whole starting point.
   No account, no wallet connection.
2. **Identity resolution.** CoinGecko resolves the token (name, symbol,
   decimals, pools). Identity confidence caps at MEDIUM — deployer, creator
   and mint/freeze authority are not established by an investigation.
3. **Pool discovery.** CoinGecko lists the token's pools; the engine keeps
   measured pools apart from pools that were only identified.
4. **Market data.** CoinGecko supplies trading activity for the first 24
   hours after pool creation — page-capped, so volume is a lower bound,
   never a total.
5. **On-chain evidence.** Independent Solana RPC evidence verifies boundary
   liquidity trade by trade (Route C). The two sources are kept apart: a
   CoinGecko figure is never presented as on-chain evidence, and cached data
   is never presented as live.
6. **Report.** Findings carry classifications (VERIFIED / OBSERVED / INFERRED /
   UNKNOWN), evidence references, and stated limits. The verdict is always
   "Checks run as described below; no risk conclusion is drawn."
7. **Ask the investigator.** Follow-up questions stay in the investigation's
   context; answers cite the stored report and say when the evidence is not
   stored.

What it cannot answer is stated up front: price history, holder
distribution and wallet relationships are unavailable — no holder retrieval
exists, and no picture of data that was never retrieved is ever drawn.

## How CoinGecko API is used

CoinGecko is central to Tailproof, not an optional integration. It drives
token identity, pool discovery and market intelligence.

- **Endpoints used:** token (`/onchain/networks/solana/tokens/{mint}`),
  token pools (`/onchain/networks/solana/tokens/{mint}/pools`),
  pool (`/onchain/networks/solana/pools/{network}/{pool}`),
  trades range (`/onchain/networks/solana/pools/{pool}/trades/range`),
  hourly OHLCV (`/onchain/networks/solana/pools/{pool}/ohlcv/hour`).
- **Plan:** Analyst (founder-confirmed 4 Dec 2026) — limits 500
  requests/min, 500,000 calls/month (verified 2 Dec 2026). `/key`
  reports plan `"Other"`, which is the endpoint's reporting label, not
  a different plan: the claimed complimentary Analyst key is the same
  key already connected, so the plan-name mismatch open since 2 Dec 2026
  is closed. (The "UNRECONCILED" wording still in
  `docs/DATA_SOURCES.md` and `docs/PRODUCT_CAPABILITY_BASELINE.md`
  predates that confirmation and is stale — a separate doc-correction
  item, not changed here.)
- **Measured cost:** 16 calls per fresh investigation (ABR and GROKTIMUS,
  4 Dec 2026 — the earlier 15-call assumption was falsified by
  measurement). The key reported 6,579 used / 493,421 remaining at the
  last authorised read on 4 Dec 2026 (~21:55 WAT); the bounded
  verification that day spent 35 calls against a 33-call budget (2 over,
  owned). Derived current use 6,595 (6,579 + the final 16-call GROKTIMUS
  run) was never observed — no closing `/key` read was taken.
  Unattributed usage since the 5,172 reading totals 1,383 calls (542 at
  the R4 decision + 841 more to the 6,555 reading on 4 Dec 2026); per
  founder decision R4 (FD-2026-12-04-04) they are treated as consumed
  but unexplained — they count against the monthly quota and must not
  be retrospectively attributed.
- **Budget control:** a circuit breaker refuses CoinGecko spend above 90% of
  the monthly quota and refuses when usage cannot be established; per-attempt
  accounting counts every call including retries, and `/key` usage is cached
  (60 s) so `/health` never spends a call by default.
- **Live verification (4 Dec 2026):** two fresh end-to-end investigations ran
  on the deployed app — ABR, boundary liquidity **$3,802,282.52 EXACT**;
  GROKTIMUS, boundary liquidity **$84,453.72 EXACT**. The worked example
  (JOB, 3 Dec 2026) measured boundary liquidity **$131,859.82 EXACT**,
  999 trades / **$53,796.66 PARTIAL** in its first 24 hours.
- **Freeze:** the former global freeze guard was removed (merged 5 Dec 2026,
  commit `d0475d3`) following the founder's 4 Dec 2026 decision — CoinGecko
  is never deliberately blocked, frozen or disabled by Tailproof. Live
  investigations ran on the deployed app on 4 Dec 2026; the breaker above
  remains the cost control.

Powered by CoinGecko (https://www.coingecko.com). CoinGecko-derived market
data is attributed wherever it is shown; Solana evidence is labelled as
independent on-chain evidence, never as CoinGecko data.

## How Solana is used

Solana provides the independent on-chain check on market data — it
complements CoinGecko, it does not replace it.

- **Route C measurement:** boundary liquidity is verified trade by trade with
  `getTransaction` per pool against public Solana RPC; the vault walk over
  (boundary, T] is complete and stated in the report.
- **RPC (Helius connector + public RPC):** `getBlock`, `getSignaturesForAddress`,
  `getTransaction` for enumeration and verification support; evidence links
  point at Solscan.
- **Capture:** a `logsSubscribe` filter records PumpSwap `create_pool` events.
  Raydium `initialize2` is not identifiable from logs — the filter is
  PumpSwap-only, and the asymmetry is stated wherever capture is described.
- **Not available:** no on-chain mint read, so mint/freeze authority is
  UNKNOWN; no holder distribution; no wallet relationships; no price history.
  Identity stays at MEDIUM for exactly these reasons.

## The AI investigator

The investigator understands the question, plans the investigation, invokes
registered tools, and interprets the returned evidence — it never invents
findings. The deterministic engine owns every factual claim; the AI presents
and interrogates.

- Provider: **Groq**, model `openai/gpt-oss-120b` (free tier, 8,000 TPM).
  Five registered server-side tools; a two-round tool loop; a deterministic
  fallback when no provider is configured, clearly labelled as such.
- **Gemini is stopped** by founder decision (4 Dec 2026) after five
  consecutive deployed failures — no Gemini calls are made while the stop
  stands, even when a Gemini key is set.
- Live turns verified on the deployed app (4 Dec 2026): Groq tool calls with
  evidence references, follow-up context retained across turns.

## Telegram

Telegram bot **@tailproof_bot** (`/start` verified live 4 Dec 2026). Investigate
from chat with the same shared engine; completed results are published with
attribution. Per-user, per-group and per-channel rate limits sit on top of the
global budget gate. The worker is a separate service (`python -m
backend.telegram.worker`).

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

## Verification status

- **Backend suite (6 Dec 2026, merged `main` `cb4964c`):** standard run (live files excluded) 1,515 passed,
  13 skipped, 1 warning, 0 failures; live-Postgres run (scratch
  database, local PostgreSQL 16) 1,527 passed, 1 skipped, 1 warning,
  0 failures. Zero live CoinGecko calls in either run — the two
  live files `tests/integration/test_route_c_live.py` and
  `test_route_c_accuracy_live.py` are always excluded from routine runs.
  The known pre-existing flaky websocket-proxy test is intermittent and
  passes on re-run. Frontend: `tsc` / `eslint` / `next build` clean on the
  merged branch (verified in the frontend audit, 5 Dec 2026, including the
  360px fix re-verification); no frontend test suite.
- **Live verification (4 Dec 2026):** OHLCV steps 0 and 5 pass; ABR and
  GROKTIMUS investigations completed end to end on the deployed app; breaker
  verified live; Groq-through-app verified live; restart persistence verified
  (all records survive an API restart).
- **Not yet verified:** live persistence failure-injection (code-verified
  only). The CoinGecko identity-artifact gap is CLOSED: WS3 (merged
  5 Dec 2026, `596040c`) stores the CoinGecko token→pools response as an
  evidence artifact, so the identity finding now carries evidence refs.

## What was built from 1 Dec onwards

The repository was created 2 Dec 2026 (first commit `32eb61e`); 262 commits
to 6 Dec 2026 (HEAD `cb4964c`). Research predating 1 Dec 2026 lives frozen in `research/`
(imported with provenance in `research/PROVENANCE.md`) — it is not December
product work.

- **3 Dec 2026:** Stage 1 investigation engine (mint → identity → pools →
  market data → on-chain evidence → report); P0 web application (Next.js +
  FastAPI + Railway); CoinGecko client with budget accounting and breaker;
  Route C measurement, verified on five pools; 15-pool validation.
- **4 Dec 2026:** AI investigator (Groq, including the D7 per-investigation
  transcript restore, merged `10c306c`); Telegram worker and channel
  publishing; safety breaker reconciliation; backend-integration package
  (evidence references, structured findings, on-chain locators, accounting
  enforcement); PR #3 frontend — evidence integrity, Understand/Verify
  modes, four-stage walkthrough, fixed worked-example links; autonomous-agent
  current-state mapping (WS0); bounded live verification (ABR, GROKTIMUS);
  identity-strip removal.
- **5 Dec 2026:** WS1 durable task foundation merged (objective/task model,
  13-state machine, durable queue, atomic claiming, leases, checkpoints,
  recovery, idempotency; suite green, 1,184 passed on the standard run —
  no live-Postgres run was done at WS1 merge (still owed then; the first
  green live run came at WS2, 1,256 passed); WS4 provider resilience merged (freeze guard removed
  — CoinGecko is never deliberately blocked, frozen or disabled; usage-cache
  seeding from a persisted snapshot; Solana mint-facts continuation on
  pool-discovery failure; "Powered by CoinGecko" attribution in stored
  reports; stale freeze banner corrected); WS2 autonomous runtime merged
  (deterministic planner + Groq LLM planner with deterministic fallback,
  policy validation, tool-call/time/retry budgets, evaluator, crash-resume;
  full flow completes in 5 tool calls; suite green, 1,251 passed, 1,256 with
  the live-Postgres flag; POST /api/assistant not yet rewired — WS6 seam);
  WS3 evidence and memory continuity merged (deterministic
  VERIFIED/OBSERVED/INFERRED/UNKNOWN report-level classification;
  CoinGecko token→pools response stored as an evidence artifact, closing
  the identity-finding evidence gap; cross-investigation memory continuity
  with token profiles and append-only history; "continue" resolves with
  zero additional tool calls; C18–C25 all passing; suite green, 1,314
  passed, 1,321 with the live-Postgres flag); WS5 autonomous monitoring merged
  (subscriptions with deterministic baselines, scheduled observations,
  deterministic threshold detection, dedup + 1-hour cooldown, follow-up
  tasks, notifications; E34–E45 all passing; suite green, 1,365 passed,
  1,374 with the live-Postgres flag; no worker loop wired in production
  yet; live liquidity movement not observable — separate future
  workstream); WS6 interface integration merged (assistant rewired
  through durable tasks, WS3 classification surfaced on web/Telegram/
  public API, authenticated tenant-isolated public API + MCP with the
  surface disabled by default, Telegram /monitor, /watch, /alerts;
  G56–G60 passing, G55 explicitly PARTIAL — the shared monitoring
  worker and unified web/Telegram identity are outstanding follow-ups;
  suite green, 1,427 passed, 1,439 with the live-Postgres flag);
  WS7 gaps 46 (degraded-mode investigations on Solana evidence when
  CoinGecko is blocked), 52 (per-request CoinGecko accounting) and 65
  (deployment version on `/health`) merged, all PASS (merges `b64236d`,
  `48470ac`, `494fe03`); frontend audit fixes merged (360px
  mobile-overflow fix, task-detail crash fix; merge `4b56f73`).
  Suite on merged `main`: 1,515 passed standard, 1,527 with the
  live-Postgres flag.

## In progress — not yet shipped

The following work is not in the deployed app and is not described
as shipped anywhere above.

- **G55 — shared monitoring worker + unified identity (PARTIAL):**
  implemented and independently verified on branch
  `feat/g55-unification` (now `9be20c3`, after the F4 OIDC trailing-slash
  fix merged into the branch), NOT merged to `main`. The shared
  monitoring worker (G55-A) and unified web/Telegram identity (G55-B)
  are outstanding follow-ups; the live Auth0 check is still owed — the
  founder created the Auth0 tenant (`tailproof.eu.auth0.com`, EU),
  application `Tailproof` and API `Tailproof API` on 5 Dec 2026 and
  completed the connector OAuth the same day (the tenant user exists and
  is verified); the live check then found defect F4 (Auth0's discovery
  issuer carries a trailing slash), now fixed and merged into the G55
  branch, and the O2 re-run (browser login, callback, `/api/auth/me`)
  is still owed.
- **WS7 evaluation and production verification:** gaps 46, 52 and 65 are
  merged and PASS (see "What was built"). The public API
  and MCP stay closed until the authentication mechanism, tenant
  boundaries and authorisation tests are implemented and verified
  (founder decision 6, 4 Dec 2026).

## Quick start

Backend (Python 3.12):

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt
pip install -e .
cp .env.example .env   # fill in COINGECKO_API_KEY; never commit .env
python3 -m pytest -q --ignore=tests/integration/test_route_c_live.py --ignore=tests/integration/test_route_c_accuracy_live.py
```

The two excluded test files call the real CoinGecko API and spend quota;
they are excluded from routine runs and need an explicit live run.

```sh
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Frontend (Node 24, in `web/`):

```sh
npm ci
API_INTERNAL_URL=http://127.0.0.1:8000 npm run build
API_INTERNAL_URL=http://127.0.0.1:8000 npm run start
```

`API_INTERNAL_URL` is needed at build time as well as runtime — the build
bakes the `/api/*` rewrite destinations from it. With no backend running,
the frontend serves the seeded replay only.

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

## Demo video

Demo video (≤3 minutes, YouTube / Loom / X, viewable by anyone with the
link) — not yet recorded; the link will be added once the video is
recorded. Submission closes 15 Dec 2026, 23:59 UTC. Screenshots (2–4) are
deferred until the product is finished, per founder decision.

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
