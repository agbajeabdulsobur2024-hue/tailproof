# Tailproof — §14 Implementation Assessment (Architecture / Deployment / UI Brief)

*Assessment for the founder's Architecture, Deployment & UI/UX brief
(`docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md`, received 3 Dec 2026 ~08:56 WAT).
Written 3 Dec 2026 ~09:05 WAT, after the Stage 1 engine milestone
(`docs/DELIVERY_2026-12-03_PRODUCT.md`). No code in this document changes
the frozen Signal A definition, research decisions D-01–D-24, or the $0 budget.*

## 1. What already exists

- **Stage 1 intelligence engine, complete and verified.** `src/tailproof/service.py::check_mint()`
  is the shared engine: mint input → identity resolution → pool discovery →
  market data → on-chain evidence (Route C + vault walk) → classification →
  evidence-backed report (Markdown + JSON, write-once via `EvidenceStore`).
  Thin CLI `scripts/tailproof_check.py` is only a caller of the engine.
- **CoinGecko adapter** (`src/tailproof/providers/coingecko/`): ISO-only
  `trades/range`, `get_pool`, `get_token`, `get_token_pools`; cursor
  pagination with no silent truncation; rate pacing; retry + backoff;
  persisted accounting vs 500,000 calls/mo (4,683 used at this writing).
- **Route C measurement + vault identification** (`liquidity/route_c.py`),
  **classifications v2026-12-03.3** (`liquidity/classifications.py`),
  **discriminator-first event classifier** (`liquidity/events.py`),
  **walk driver** (`liquidity/walk.py`), **D-19 eligibility gate**
  (`experiments/eligibility.py`), **D-18 boundary-Trade stamping** (wired
  into `measure_boundary_liquidity`).
- **Demonstrated live:** JOB mint investigated end to end 5 times
  (3× Track A, 1× Track B, 1× coordinator), identical boundary tx and
  liquidity ($131,859.82, EXACT) every time; reports in
  `evidence/product_demo/` and `evidence/checks/`.
- **Tests:** 641 tests (430 baseline + 211 new), full suite green on the
  coordinator's independent run. Stdlib-only Python 3.12, no dependencies.
- **Repo:** private GitHub `agbajeabdulsobur2024-hue/tailproof`, main,
  pushed and in sync; dedicated GitHub-only SSH key for remote operations.

## 2. What can be reused directly

- Every engine module above, unchanged: the FastAPI backend wraps
  `service.check_mint()` — it does not reimplement the pipeline.
- The CoinGecko client and accounting as the market-data adapter.
- `report.py` (Markdown + JSON) as the deterministic report contract the
  frontend renders; the JSON shape is already machine-readable.
- `EvidenceStore` + `evidence_manifest.jsonl` for evidence persistence
  and verification (sha256, write-once).
- Classification/eligibility rules as the admission gate for any
  measurement the product displays.
- The JOB demo evidence as the first reliable demonstration token.

## 3. What is missing (P0)

- FastAPI backend: HTTP API over `check_mint`, session/conversation
  context, a registered tool layer for the AI assistant (tools map to
  the blueprint's capability list), health endpoint, request validation,
  error mapping, CoinGecko-usage reporting.
- LLM provider abstraction + deterministic fallback: provider interface,
  one free provider selected by evaluation (no account/key yet), tool
  calling wired to the backend tools, conversation context bounded and
  stored with investigation records. The engine must return its report
  when no LLM is available.
- Next.js + TypeScript + Tailwind + shadcn/ui frontend: screens A (home /
  investigation workspace), B (token investigation report + evidence
  explorer — the most important screen), C (AI investigation assistant),
  mobile-first responsive (desktop sidebar + right-hand AI panel; tablet
  collapsible nav; mobile bottom nav, stacked findings, full-screen AI).
  Dark premium theme per §6 of the brief. **Design reference:** Framer
  marketplace templates (founder tip, 3 Dec 2026) are DESIGN REFERENCE
  only — layout, information hierarchy, component patterns, visual
  direction. The locked stack stays Next.js + TypeScript + Tailwind +
  shadcn/ui; do NOT rebuild the frontend in Framer or convert a Framer
  site into the Next.js app. Respect template licensing
  (inspiration/reference only; do not copy paid assets, code or
  trademarked design wholesale). The brief's visual direction still
  governs — a template that conflicts with it is not a fit. A founder
  shortlist / specific template link, when provided, is the visual
  reference for the UI track; do not wait on it — build, and apply the
  reference when it lands.
- PostgreSQL integration: investigations/sessions/conversations persisted;
  backend must run locally without Postgres (EvidenceStore files) and use
  Postgres only when `DATABASE_URL` is set.
- Dockerfiles (frontend + backend) and Railway configuration
  (`railway.json` / service definitions, env-based config, health checks).
- Deployment itself (see §5 — blocked on account access).

## 4. Compatibility blockers (actual, verified)

| # | Blocker | Verified how | Impact |
|---|---|---|---|
| B-1 | **Railway account not accessible from this VM.** No Railway CLI installed, no `~/.railway` login, no `RAILWAY_*` env vars, no Railway connector in this environment. | `which railway` (absent), `ls ~/.railway` (no such directory), env scan (no Railway vars), 3 Dec 2026 ~09:00 WAT. | **P0 deployment cannot be executed from here.** This gates the deployed URL only — not the build. Frontend + backend runnable locally, Dockerfiles and Railway config can all be completed. Needs the founder: either a Railway API token via the secure flow, or a Railway project connected to the GitHub repo created in the Railway dashboard. Do NOT create a new Railway account. |
| B-2 | **No Docker binary locally.** | `which docker` (absent). | Local container builds cannot be verified. Not a deployment blocker: Railway builds Dockerfiles in its cloud builder. Dockerfiles must be written carefully and verified by the Railway build, not locally. |
| B-3 | **No local PostgreSQL.** | `which psql` (absent), no server. | Backend must not require Postgres locally. Design: Postgres when `DATABASE_URL` is set (Railway managed Postgres in production); file-based EvidenceStore otherwise. |
| B-4 | **No LLM provider selected, no API key.** | No account exists; evaluation not yet done. | AI experience cannot run until a provider is chosen AND a key is approved/provided. This is a separate founder decision. The deterministic engine works without it; the AI layer must report the missing provider as a blocker, not work around it. |
| B-5 | **No FastAPI/uvicorn in the repo venv.** | `.venv/bin/pip list` — absent. | New dependencies required by the locked stack. PyPI reachable (200). Install into the repo venv / backend requirements; pin versions. |
| — | Node 24.22.1 / npm 10.9.4 present; npm registry and PyPI reachable (200). Disk 134 GB free. RAM ~700 MB available at check time — Next.js builds are memory-heavy; watch build memory and prefer `next build` with default settings, no extra workers. | — | No blocker, but a watch item. |

No other compatibility blocker was found. The locked stack fits the
existing codebase: the engine is stdlib Python, FastAPI wraps it without
modification, and the frontend is a new, separate Next.js app that talks
to the backend over HTTP.

## 5. Deployment plan (Railway-only — founder-locked, 3 Dec 2026)

Railway hosts the ENTIRE Tailproof web application. Vercel is completely
out of the initial architecture; introduce it later only if there is a
concrete reason to do so. No Vercel account, no separate Vercel
deployment, no splitting frontend and backend across hosting providers.

- **One Railway project, separate services, internal networking:**
  (1) `web` — Next.js frontend (Dockerfile, `next start`, `PORT` from
  Railway); (2) `api` — FastAPI backend incl. the intelligence engine
  (Dockerfile, `uvicorn`, `PORT` from Railway; the engine lives in the
  same backend service — no separate engine service unless the
  assessment justifies it; do not create unnecessary services merely
  for appearance); (3) `db` — Railway managed PostgreSQL; (4) Telegram
  worker later (P1), also Railway. Frontend↔backend communicate over
  Railway internal networking (private domain); the browser never calls
  the backend directly — the web service proxies `/api/*` to the
  backend's private URL server-side.
- **Config:** env-based only (`COINGECKO_API_KEY`, `DATABASE_URL`,
  `SOLANA_RPC_URL`, `LLM_PROVIDER`, `LLM_API_KEY` when approved,
  `TAILPROOF_ACCOUNTING_PATH`, `NEXT_PUBLIC_API_URL`, `API_INTERNAL_URL`).
  Secrets in Railway variables only; no hardcoded credentials; no keys
  in the repo. A custom domain may be used if available — an option in
  the plan, not configured without the founder confirming the domain.
- **Wiring:** frontend calls the backend's private URL server-side;
  CORS restricted to the frontend origin. Health checks:
  `GET /health` (backend, incl. CoinGecko accounting read) and the
  frontend's own route. Request timeouts: investigation calls are slow
  (JOB took ~24 s live) — backend timeout ≥ 120 s, frontend shows
  progress; no fake instant results.
- **Persistence:** investigations + evidence references in Postgres when
  available; raw evidence files remain write-once in the backend's
  evidence store (Railway volume or object path — to be decided at
  deploy time; do not over-engineer: Postgres rows reference evidence
  by filename + sha256, and the deployed backend keeps its own
  `evidence/` directory).
- **Portability:** no Railway-specific application logic. The same
  Dockerfiles run anywhere; Railway is the host, not a dependency.
- **Verification after deploy:** open the public URL; run a JOB
  investigation from mobile + desktop viewports; ask a natural-language
  follow-up; inspect evidence links; confirm CoinGecko usage moved by
  the expected ~17 calls per investigation.
- **Founder-handled (3 Dec 2026):** opening/accessing the Railway
  account. Do NOT attempt to access, log into, or create any Railway
  account from here. The setup checklist
  (`docs/RAILWAY_SETUP_CHECKLIST.md`) has the services, env var/secret
  names, Dockerfiles and order of operations ready so the founder's
  step is fast; open questions (project name, region, service names,
  Postgres plan, custom domain) are listed there, not guessed.

## 6. Build order (P0 first, P1 after, P2 deferred)

1. **Backend (FastAPI)** — wrap `check_mint`; sessions + conversation
   context; tool registry; health; tests against the real engine.
2. **LLM abstraction + evaluation** — evaluate Gemini / Groq / OpenRouter
   free tiers (limits, tool calling, retention) without signing up;
   provider interface + deterministic fallback; wire tool calling to the
   backend tools. Provider selection + key = founder decision.
3. **Frontend (Next.js)** — screens A/B/C, mobile-first, dark theme;
   verify against the real backend, not mocks; test mobile/tablet/desktop
   layouts.
4. **Docker + Railway config** — Dockerfiles, `railway.json`, env docs.
5. **Deploy** — blocked on B-1 until Railway access is resolved; then
   deploy, verify, demonstrate.
6. **P1 (after P0 works):** Telegram (same backend API), two-token
   comparison, history improvements, polish/demo prep.
7. **P2 (deferred):** MCP, wallets, Blinks, swaps, subscriptions/payments,
   full monitoring, full population indexer, unvalidated predictive models,
   advanced accounts.

## 7. What the assessment does not change

- The Stage 1 engine and its evidence rules (D-19/D-20/D-21/D-22,
  classifications v2026-12-03.3, EXACT-only aggregation) are unchanged.
- The CLI remains as the engine's thin caller and the local
  demonstration path; the web app is an additional interface on the same
  engine, not a replacement.
- $0 budget; no Scout changes; frozen Signal A; no backtest with
  inadmissible measurements; no Feb–Sep indexer; no invented data.
