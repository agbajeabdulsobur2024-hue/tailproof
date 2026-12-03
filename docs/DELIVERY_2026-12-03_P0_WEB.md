# P0 Web Application — Delivery Report

**Date:** 3 December 2026 (synthesis ~09:35 WAT)
**Scope:** P0 of the founder's architecture/deployment/UI brief —
FastAPI backend + responsive Next.js web app + LLM provider
abstraction + Docker/Railway configuration, on top of the Stage 1
investigation engine (committed `9e4f442`).
**Status:** COMPLETE locally and verified end to end. **Not deployed** —
deployment is step 5 of the founder's sequence (D-26) and is blocked
on the founder's Railway account access (founder-handled).
**Money spent:** $0. **New accounts created:** none.
**CoinGecko usage:** 4,873 / 500,000 (0.97%) at synthesis.

Read with: `docs/DELIVERY_2026-12-03_PRODUCT.md` (Stage 1 engine),
`docs/IMPLEMENTATION_ASSESSMENT.md` (§14 assessment),
`docs/LLM_PROVIDER_EVALUATION.md`, `docs/RAILWAY_SETUP_CHECKLIST.md`,
`docs/PRODUCT_BLUEPRINT.md` (founder, do not edit),
`docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md` (founder, do not edit).

---

## 1. What already existed and was reused

- **Stage 1 investigation engine** (`src/tailproof/service.py::check_mint`,
  `identity/resolve.py`, `market.py`, `liquidity/walk.py`,
  `liquidity/route_c.py`, `liquidity/classifications.py`,
  `report.py`, `experiments/eligibility.py`): reused untouched as the
  single shared intelligence engine. The backend wraps it; nothing
  in it was reimplemented or duplicated. One engine serves the web
  app, the CLI, and (later) Telegram/API/MCP — per the blueprint's
  one-shared-engine rule.
- **CoinGecko client** (`src/tailproof/providers/coingecko/`): ISO-only
  `trades/range`, cursor pagination, no silent truncation, 500 req/min
  limiting, persisted request accounting. The backend reads its
  accounting and live `/key` usage; it does not reimplement any
  provider call.
- **Solana RPC client** and **EvidenceStore**: reused for vault walks
  and evidence persistence. Investigation evidence lands in
  `evidence/checks/` exactly as the CLI produced it.
- **Route C classifications (rules v2026-12-03.3)** and the D-19 scope
  (Raydium AMM V4 + PumpSwap SOL-quote): unchanged. The operative
  tally is still **1 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE**
  (JOB re-measured in Stage 1); no measurement was promoted.
- **Research evidence and write-once records**: untouched.

## 2. What was implemented (P0)

**FastAPI backend** (`backend/`, new): app factory + 5 endpoints,
background-thread investigations, MemoryStore default + PostgresStore
only when `DATABASE_URL` is set, server-side tool registry
(`investigate_token`, `get_market_overview`,
`get_liquidity_observations`, `get_evidence`), assistant sessions
with follow-up context (the mint is never repeated), deterministic
fallback when no LLM is configured, env-only config, CORS restricted
to `FRONTEND_ORIGIN`, JSON-lines request logging. No Railway-specific
logic. New deps (pinned): fastapi 0.165.0, uvicorn 0.55.0, httpx
0.29.0, psycopg[binary] 3.3.9. `pyproject.toml` untouched — the engine
stays stdlib-only.

**Next.js frontend** (`web/`, new): Next.js 16.5.0, React 19,
TypeScript, Tailwind v4, App Router, hand-written shadcn/ui-style
primitives (button, input, card, badge, skeleton, tabs, dialog).
Screens A (home / investigation workspace, with recent-investigations
list), B (token investigation report — verdict banner, Summary /
Pools / Market / Liquidity / Evidence tabs, evidence explorer with
Solscan links and sha256, Jupiter link-out only on a plain-language
summary per D-24), C (AI assistant — right-hand panel on desktop,
full-screen sheet on mobile, honest fallback banner when
`fallback: true`). Comparison (D) and history improvements are P1 —
not built. Browser calls go through Next.js rewrites (`/api/*` →
backend at `API_INTERNAL_URL`); the browser never calls the backend
directly. Dark-only theme per the brief (§6): near-black `#0a0a0b`,
graphite surfaces, electric lime `#a3e635` accent.

**LLM provider abstraction** (`src/tailproof/ai/`, new, stdlib-only):
`ToolCall` / `AssistantReply` / `LLMProvider` protocol,
`get_provider()` (configured provider when `LLM_PROVIDER` +
`LLM_API_KEY` are set, else `DeterministicFallback`, never raises
for a missing key), `GeminiProvider` / `GroqProvider` /
`OpenRouterProvider` (keys from env only, header-only, never logged,
`NotConfigured` naming the missing env), `DeterministicFallback`
(summarises the stored report, states no LLM is configured, never
invents facts), `complete_with_tools` (max 2 tool rounds).
Evaluation + abstraction only — **no live AI integration into the
investigation flow yet** (step 4, after the web app, per D-26).
The deterministic engine works without any LLM throughout.

**Docker + Railway configuration** (new): `backend/Dockerfile`
(Python 3.12 slim, two-stage), `web/Dockerfile` (Node 24 slim,
three-stage), `.dockerignore` files, `docs/RAILWAY_SETUP_CHECKLIST.md`
(services, env var names only, order of operations 1–8, health
checks, timeouts ≥120 s, usage monitoring, dev/prod separation,
custom-domain option, 8 questions for the founder). **No
`railway.json` — deliberate:** Railway's Config as Code stopped
being read on 2026-12-01 (verified 3 Dec 2026 from Railway's own
support channel: *"After 2026-12-01, `railway.json` is no longer
read, even if it is still in the repository"*). A file would be
silently ignored; all settings are documented as manual dashboard
steps instead.

## 3. Architecture and data flow

```
Browser ──/api/*──▶ Next.js (web, :3000, rewrites at runtime)
                        │ server-side proxy, API_INTERNAL_URL
                        ▼
                   FastAPI (backend, :8000)
                        │  background thread per investigation
                        ▼
              service.check_mint()  ── the ONE engine
                 │           │              │
            CoinGecko     Solana RPC    EvidenceStore
            adapter       (public)      evidence/checks/
                        │
                   report JSON + Markdown
                        │
              MemoryStore / PostgresStore
                        │
              assistant: provider abstraction
              (deterministic fallback until step 4)
```

- One shared engine: the web app, the CLI and future interfaces all
  call `service.check_mint()`. No intelligence logic is duplicated
  per interface.
- Provider integrations are adapters: CoinGecko lives behind
  `src/tailproof/providers/coingecko/`; the LLM behind
  `src/tailproof/ai/`. Business logic never parses provider payloads
  directly.
- Deterministic first: every investigation is produced by the engine
  with no LLM. The AI layer only explains stored reports and calls
  registered backend tools; it never invents market facts.
- Evidence is the product: every substantive finding carries a
  reference (transaction signature, pool address, evidence file +
  sha256, Solscan link). Missing data renders as "Unknown", never
  zero. No numerical risk score. No Signal A as a validated warning.
- State: investigations + sessions persist in memory by default and
  in Postgres when `DATABASE_URL` is set. Evidence files are
  write-once under `evidence/checks/`.

## 4. Files created or modified

Created (all new, none overwriting research evidence):

- `backend/main.py`, `engine.py`, `store.py`, `tools.py`,
  `assistant.py`, `config.py`, `requirements.txt`, `README.md`,
  `Dockerfile`, `.dockerignore`
- `backend/` tests: `tests/backend/test_api.py`,
  `test_assistant.py`, `test_store.py`, `test_live_engine.py`
- `web/` (full Next.js app): `next.config.ts`, `.env.example`,
  `README.md`, `Dockerfile`, `.dockerignore`, `app/` (layout,
  home, `investigations/[id]`, not-found), `components/`
  (AppShell, MintForm, RecentInvestigations, ReportView,
  EvidenceExplorer, AssistantPanel, InvestigationPage,
  HealthStatus, CopyButton, `ui/*`), `lib/` (types, api, format,
  utils), `app/globals.css`, `package.json`, `package-lock.json`
- `src/tailproof/ai/`: `__init__.py`, `protocol.py`,
  `fallback.py`, `providers.py`, `tools.py`
- `src/tailproof/ai/` tests: `tests/unit/test_ai_fallback.py`,
  `test_ai_providers.py`, `test_ai_get_provider.py`
- `docs/LLM_PROVIDER_EVALUATION.md`,
  `docs/RAILWAY_SETUP_CHECKLIST.md`,
  `docs/DELIVERY_2026-12-03_P0_WEB.md` (this report),
  `docs/IMPLEMENTATION_ASSESSMENT.md` (updated: Railway-only)
- `.dockerignore` (repo root), `backend/.dockerignore`,
  `web/.dockerignore`
- `evidence/checks/` — new write-once files from live verification
  runs (boundary trade, walk pages, check JSON + Markdown, manifest
  appends). These are evidence, not code.

Modified (coordinator synthesis only):

- `docs/DECISIONS.md` — D-25 (LLM decision), D-26 (sequence),
  D-27 (canonical `get_provider` path + rewrites decision).
- `docs/ARCHITECTURE.md`, `docs/RESEARCH_STATUS.md` — P0 status.
- `research/PROVENANCE.md` §9 — P0 artifacts + hashes.
- `src/tailproof/ai/__init__.py`, `src/tailproof/ai/providers.py` —
  `get_provider` moved to its canonical home (D-27).
- `backend/assistant.py` — double-period fix in the deterministic
  reply (D-27).
- `.gitignore` — `build/` + `dist/` (a `pip install .` verification
  artifact had landed untracked; removed, now ignored).

Notes: `web/AGENTS.md` is a Next.js-generated tooling file
(`next dev` writes and re-adds it; its own header says removing it
only re-creates the uncommitted change). It is committed
deliberately as a tooling artifact, not a Tailproof instruction
file — it carries no project decisions. `web/node_modules/` and
`web/.next/` are not committed.

## 5. API endpoints and application entry points

Backend (`uvicorn backend.main:app`, default :8000):

- `GET /health` → `{"status":"ok","version":"0.1.0","coingecko":
  {"used":N,"limit":500000}}` (live `/key`, 60 s cache; on failure
  `{"status":"unavailable","used":null,"limit":500000}` — never a
  faked number).
- `POST /api/investigate` `{mint}` → 202
  `{investigation_id, status:"running"}` (invalid mint → 422).
- `GET /api/investigations/{id}` → running | completed (+ report) |
  failed (unknown id → 404).
- `GET /api/investigations` → recent list, newest first, summaries
  only (no report Markdown), `?limit=` default 20 / max 100.
- `POST /api/assistant` `{session_id, message, mint?,
  investigation_id?}` → `{session_id, reply, tool_calls,
  evidence_refs, provider, fallback}`. Unknown `session_id` starts
  a fresh session (response carries the new id). With no LLM env:
  `provider:"deterministic-fallback"`, `fallback:true`, reply quoted
  from the stored report.

Frontend (`npm run dev` / `npm start`, default :3000): `/` (Screen A),
`/investigations/[id]` (Screen B + assistant panel/sheet, Screen C).
`GET /docs` on the backend serves the OpenAPI docs.

## 6. How to run the product locally

```bash
cd ~/workspace/tailproof
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
# separate terminal:
cd ~/workspace/tailproof/web
cp .env.example .env.local   # API_INTERNAL_URL defaults to http://127.0.0.1:8000
npm install
npm run dev                  # http://localhost:3000
# production: npm run build && npm start   (port from $PORT, default 3000)
```

Open http://localhost:3000, paste a Solana mint (e.g. the JOB mint
below), submit, and watch the report arrive. No LLM key is needed:
the assistant answers from the stored report and says so.

## 7. Demonstrated example investigation (JOB, verified live)

Mint `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump` (DogWifJob /
JOB), PumpSwap pool `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`,
T 2026-10-28T19:13:28Z. Run three times independently during P0
(Track C ×2, Track D ×1, coordinator synthesis ×1 — the last two
through the web app's proxy):

- `POST /api/investigate` → 202 running; polled to `completed` in
  **20.9 s**; **15 CoinGecko calls**.
- Verdict (exactly the Stage 1 plain-language summary): "Checks run
  as described below; no risk conclusion is drawn." Identity MEDIUM
  (DogWifJob / JOB), **17 pools** discovered, market **999 trades /
  $53,796.66 PARTIAL** (10-page cap, honest lower bound).
- Boundary liquidity **$131,859.82**, classification **EXACT**
  (rules 2026-12-03.3), boundary tx `52uZBtUyRxXG…`, walk 584 rows,
  0 in-window, 0 LP events, complete — reproduces the corrected
  $131,860 exactly.
- Evidence: 5 entries with sha256 in the report; the web evidence
  explorer shows boundary txs, pool addresses and evidence files
  with Solscan links.
- Assistant (through the proxy, no LLM): "Is the volume
  suspicious?" → `provider: deterministic-fallback`,
  `fallback: true`, **12 evidence refs**, reply quotes the stored
  report. Follow-up "Show me the evidence." with only `session_id`
  → same session, no mint repeated.
- Web: home 200 (recent list shows the completed JOB
  investigation), investigation page 200, `/api/health` proxied
  correctly with the live CoinGecko payload.

Synthesis investigation id: `f4fd2761c2e94feab710481bcf0f9074`
(earlier: `255a492f78364dd0beb214fa63734e01`). Reports in
`evidence/checks/` (check JSON + Markdown for each run).

## 8. Test results

Independent coordinator run, full repo suite, 3 Dec 2026 ~09:35 WAT:

- **691 passed, 1 skipped, 1 warning, 52 s** (`.venv/bin/python -m
  pytest tests/ -q`). Baseline at P0 start: **641 passed**
  (verified by Track C). No existing test weakened, deleted, or
  edited.
- New tests: **51 collected, 50 pass + 1 skipped** — 28 AI
  (`tests/unit/test_ai_*`: protocol conformance, fallback replies,
  `NotConfigured` without keys, key never in URLs/errors, mocked
  response parsing for all three providers, env selection, tool-round
  limits, canonical `get_provider` path), 22 backend
  (`tests/backend/`: health live/unavailable, investigate 202 +
  poll-to-completed with mocked engine, invalid mint 422, unknown
  investigation 404, list ordering, engine-failure → failed,
  mocked-provider tool call + follow-up context, no-provider
  fallback, provider-failure degradation, assistant 422/404s,
  MemoryStore + PostgresStore against a mocked connection,
  live-engine JOB test), 1 synthesis (canonical path identity).
  The 1 skipped test is the live-engine test, gated behind
  `TAILPROOF_LIVE_TEST=1` — it passed when run live (JOB, twice).
- Frontend: `npm run build` **passes** (Next 16.5, Turbopack, 3
  routes); `npm run lint` **clean, 0 errors**.
- The 1 warning is cosmetic: Starlette's `TestClient` deprecation
  (`httpx` vs `httpx2`, starlette 1.10.0).
- Live tests occasionally fail transiently on public RPC — re-run is
  the correct response; none failed in the synthesis run.

## 9. Known limitations and unresolved blockers

1. **Deployment BLOCKED (founder-handled, not a code blocker).**
   No Railway account is accessible from this VM (no CLI, no login,
   no connector, no `RAILWAY_*` env) — by design; the founder is
   opening/accessing the account himself. Everything deployable is
   ready: Dockerfiles (verified by review + local non-Docker runs of
   the exact start commands), Railway setup checklist with the 8
   founder questions (§12 of the checklist: project name, region,
   service names, Postgres plan/size, custom domain, trial-credit
   budget/alerts, LLM key now or at step 4, confirmation Railway
   may connect to the private repo). When he confirms access,
   deployment proceeds per the checklist; the Railway cloud build
   is the remaining verification step for the Dockerfiles. Most
   likely failure causes if it fails are a wrong Dockerfile Path /
   Root Directory in the dashboard, not the Dockerfiles.
2. **LLM provider key missing (founder-handled, step 4).** No Gemini
   or Groq key exists; no account was created. The assistant works
   today on the deterministic fallback and says so. Live LLM wiring
   is step 4, after the web app (D-26); the founder supplies the key
   at integration time. Gemini's free per-model rate limits are
   UNKNOWN until an AI Studio project exists (Google publishes only
   the mechanism); Groq tool calling + no-training position still
   need empirical verification with a real key; commercial-use
   restrictions are UNKNOWN for all three providers (see the
   evaluation brief).
3. **Real viewport/device testing outstanding.** No headless browser
   exists in this environment (no chromium/playwright). Structural
   checks verified instead: viewport meta in served HTML,
   `overflow-x: clip` in built CSS, 0 `<table>` elements, no fixed
   pixel widths, `break-all` on addresses/hashes, 44 px touch
   targets, mobile bottom nav + desktop sidebar both in served HTML,
   assistant as right-hand panel at `xl` and full-screen sheet
   below. A browser/device pass is still needed before demo.
4. **Postgres live verification outstanding.** `PostgresStore` is
   tested against a mocked connection only (no local Postgres).
   Live verification must happen at Railway deploy.
5. **`/key` counter lags local accounting.** Observed during P0:
   after a run, local accounting said 15 calls but the immediate
   `/key` read had moved only +4. Per-run `coingecko_calls_this_run`
   (local accounting) is the authoritative per-run figure; `/key`
   is the authoritative monthly total.
6. **No live LLM calls were made anywhere in P0.** All provider
   tests use mocked HTTP responses. The abstraction is ready for
   step 4; it is not yet proven against a real provider.
7. **MemoryStore is the default.** Restarting the backend loses
   investigation/session records (observed during synthesis: an
   investigation id from a previous backend process 404'd after
   restart). Postgres (step 5) fixes this; until then it is a known
   local-dev limitation.

## 10. CoinGecko API calls consumed

Trail (live `/key` readings, / 500,000): **4,683** (Stage 1
synthesis, 3 Dec ~09:00) → **4,810** (Track C session end) →
**4,826** (Track D session end) → **4,873** (synthesis, final).
**+190 total across P0 (0.04% of the monthly allowance; 0.97% used
overall).** Per-track attribution is approximate because runs
overlapped: Track C ~87 (2 live JOB runs × 15 calls + `/key`
probes + full-suite live tests), Track D 15 (one live JOB run),
Track F ~6 (health smoke test), synthesis ~45 (2 live JOB runs +
`/key` reads + full-suite live tests). The frontend itself makes
**0** CoinGecko calls — it never calls CoinGecko or the backend
directly.

## 11. Money spent and accounts created

**$0 spent. No new external accounts created.** No subscriptions,
no paid datasets, no paid infrastructure, no template purchases
(Framer templates used as design reference only — Sable Data $59,
Finboard $49, Sightline $129 studied for structure/direction, not
bought; Clario and Revenue referenced the same way; $0 on UI
assets). No Railway account accessed, logged into, or created. No
LLM account created, no API key obtained. No Scout code, VPS,
config, service, or automation touched.

## 12. Git commit and repository status

Commit to follow (coordinator synthesis commit on `main`, pushed
with the dedicated GitHub-only key
`GIT_SSH_COMMAND='ssh -i /home/hatch/.ssh/id_github_tailproof -o
IdentitiesOnly=yes'`; the VPS key is never used for GitHub).
Remote verification: `git ls-remote` / local HEAD equals
`origin/main` after push. (Hash recorded in the parent agent's
delivery message — this report is written before the commit lands.)

---

## Appendix A — Blueprint mapping (§25)

| Blueprint area | Already exists | This milestone implements | Deferred / depends on |
|---|---|---|---|
| Shared intelligence engine (§2) | `service.check_mint()` + identity/market/liquidity/report modules (Stage 1) | FastAPI backend wraps it; Next.js consumes it; no per-interface logic | Telegram/API/MCP reuse the same engine later (Stages 4–6) |
| Provider adapters (§3) | CoinGecko client adapter; Solana RPC client | LLM provider abstraction (`src/tailproof/ai/`); backend tool registry | Live LLM wiring (step 4, founder key); Birdeye as second market adapter (not needed for P0) |
| Deterministic intelligence (§4) | Engine works with no LLM; VERIFIED/OBSERVED/INFERRED/UNKNOWN; no score | Deterministic fallback in the assistant; honesty rules in the UI (missing = "Unknown") | AI layer (Stage 2) explains reports; never replaces the engine |
| Evidence & traceability (§5) | EvidenceStore, write-once records, sha256 manifest | Evidence explorer (Screen B) with Solscan links + file hashes | History improvements (P1) |
| Investigation report (§6) | 8-section Markdown/JSON report | Web report view with tabs + verdict banner | Comparison workspace (P1) |
| Conversational AI (§7) | — | Assistant endpoint + panel on deterministic fallback; sessions + follow-ups | Live Gemini integration (step 4); Groq fallback testing |
| Web app (§8) | — | Next.js app, screens A/B/C, mobile-first responsive | Comparison (P1); polish/demo prep (P1) |
| Telegram (§9) | — | Nothing (same backend API will serve it) | P1, same backend, no duplicated logic |
| Deployment (§10) | — | Dockerfiles + Railway checklist; Railway-only, one project, internal networking | Actual deploy (step 5, founder account access) |
| Database (§10) | EvidenceStore files | MemoryStore default; PostgresStore (mock-tested) | Postgres live verification at deploy |
| Research validation (§21) | Signal A INCONCLUSIVE; D-19 scope; rules v2026-12-03.3; tally 1/11/4 | Nothing changed; engine classifications flow through unchanged | Re-measurement work; multi-hop survey; host decision (research track, separate) |
| Free services (§22) | CoinGecko Analyst key (existing); public Solana RPC | All P0 work on existing free services | LLM free tier (Gemini) at step 4 |

**What needs to be added now:** nothing beyond this milestone for
P0 to be demonstrable locally. **What can be deferred safely:**
Telegram, comparison, history improvements, MCP, wallets, Blinks,
swaps, subscriptions, full monitoring, full population indexer,
unvalidated predictive models (all P1/P2). **What depends on
research validation:** any Signal A claim (remains INCONCLUSIVE;
nothing in P0 displays it). **What depends on external
credentials:** Railway deployment (founder's account) and live LLM
(founder's key at step 4).

## Appendix B — Decisions recorded in this milestone

- **D-25 — LLM provider decision (founder, 3 Dec 2026).** Primary
  Gemini (available Flash model, reliable function calling —
  function calling matters because the AI must invoke real
  investigation services); fallback Groq (speed + OpenAI-compatible
  API, subject to separate testing); OpenRouter NOT a primary
  dependency (50 requests/day free tier without a $10 purchase,
  rotating availability). Rules: replaceable abstraction; never
  expose keys in frontend code; no paid fallback or automatic
  billing; no private credentials/sensitive info to providers; no
  account/key creation without the founder.
- **D-26 — Delivery sequence (founder, 3 Dec 2026).** (1) Engine
  (done). (2) FastAPI backend. (3) Next.js web app. (4) AI layer
  integration after the web app. (5) Railway deploy + verify
  (founder-handled account access).
- **D-27 — Synthesis fixes (coordinator, 3 Dec 2026).** (a) The
  canonical `get_provider` path is
  `tailproof.ai.providers.get_provider` (as the backend brief
  specified); `tailproof.ai.get_provider` re-exports the same
  function — the dual-path import workaround in `backend/assistant.py`
  is now unnecessary (the backend's fallback import still works).
  (b) Next.js rewrites are the API proxy: verified at `next start`
  runtime (`/api/health` proxies to the live backend; the config is
  re-read at runtime, not baked at build time). The Dockerfile
  comment had already been reconciled to say this; the rewrites-vs-
  Route-Handler conflict is resolved in favour of rewrites.
  (c) Deterministic reply no longer double-punctuates the verdict.

## Appendix C — §14 assessment verdict (updated)

From `docs/IMPLEMENTATION_ASSESSMENT.md` (Railway-only): Railway
account NOT accessible from this VM (verified: no CLI, no login, no
connector, no env) — gates the deployed URL only, not the build.
No Docker binary locally — Dockerfiles verified by review + local
non-Docker runs of the exact start commands; Railway cloud build is
the verification step. No local Postgres — backend runs on
MemoryStore locally, Postgres only when `DATABASE_URL` is set. No
LLM provider key — deterministic fallback is the P0 behaviour.
No FastAPI/uvicorn in the repo venv at assessment time — now
installed via pinned `backend/requirements.txt`. Node 24 / npm 10
present; disk 134 GB free. Build order followed: backend → LLM
abstraction/evaluation → frontend → Docker/Railway config → deploy
(blocked on founder access) → P1 → P2 deferred.

## Appendix D — LLM provider evaluation (summary)

Full brief: `docs/LLM_PROVIDER_EVALUATION.md` (claims labelled
VERIFIED / INFERRED / UNKNOWN with provider-page URLs, read
3 Dec 2026). **Gemini (primary):** function calling and structured
outputs VERIFIED on Google's model page; 1,048,576-token input
context VERIFIED; free tier VERIFIED "Free of charge" with no
billing account; free-tier content is used to improve Google's
products (VERIFIED) — so no private credentials/sensitive info may
be sent; per-model RPM/TPM/RPD UNKNOWN (visible only in AI Studio
after a project exists). **Groq (fallback, needs testing):** fastest
(VERIFIED ~1,000 tok/s), most precisely specified free tier
(VERIFIED 30 RPM / 1,000 RPD / 8,000 TPM / 200,000 TPD,
org-level), OpenAI-compatible API; tool calling + strict structured
outputs only INFERRED, with a documented history of gpt-oss
tool-call argument failures — must be tested empirically; 8,000 TPM
is the binding constraint. **OpenRouter (ruled out):** 50
requests/day unfunded (VERIFIED), 1,000/day requires a $10 credit
purchase; free roster churns; weakest reliability (INFERRED — 127
upstream 429s in 19 days in independent Nov 2026 testing); data
policy varies per upstream provider. **No account created, no key
obtained, no live LLM call made.** Provisioning is the founder's
step-4 action; exact steps are in §6 of the brief.
