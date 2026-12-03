# Phase A Audit — Tailproof Post-Deployment Product Completion

*Audit-only milestone. No code changed, no commits, no deploys, no
restarts. Conducted 3 Dec 2026 by a three-track audit coordinator
(repo/architecture + JOB verification + P1 gaps; frontend audit;
Ask Assistant path trace).*

*Verification note (main agent, 3 Dec 2026): the audit was
conducted against commit `78fd554` (docs-only directive commit).
That commit was subsequently rebased onto the founder's own
`538fa30` with no content change and pushed as `8839e61` (current
HEAD, tree clean) — the audited content is identical. The audit's
key claims were spot-checked against the repo before delivery:
`_deterministic_reply` never reads its `message` parameter
(verified); `market.py` caps at 10 pages (verified); zero `md:`
breakpoints in the frontend (verified); two mounted
`AssistantPanel` instances (verified); no chart library (verified);
checklist still lists the evidence/accounting paths as
"Recommended" (verified); the demo artifact's stale limitation is
present (verified); `llm_provider_configured` is unused outside
`config.py` (verified). One gap in the audit itself: it does not
cover the founder's `538fa30` Dockerfile fix (`ARG
API_INTERNAL_URL` in both stages — the backend URL is needed at
build time, not only runtime). That fix is real and must be folded
into the Phase A1/D3 doc corrections.*

*Scope: repo `~/workspace/tailproof`, branch `main`. Deployment
baseline `73a0a03` verified present and an ancestor of HEAD.
Working tree clean.*

**Headline:** the working parts are real and reusable — the
investigation engine, the D-30 Postgres guard, the provider
abstraction, and the evidence discipline all check out in code. The
product gaps the founder reported are confirmed precisely: the
frontend's palette is correct but its composition is a generic
card-per-fact admin layout with no data hierarchy; and Ask
Assistant returns the stored report because no LLM key is
configured, so it is on the deterministic fallback by design —
compounded by real question-interpretation gaps that will still be
there the day a key is set. **The deployment itself remains
founder-reported, UNVERIFIED from here** — no web URL, api domain,
Postgres name, or `/health` output has been sent back.

---

## 1. The audit in the directive's five buckets

### What is already working (VERIFIED in code)

- **Investigation engine — single shared engine, intact.**
  `src/tailproof/service.py:check_mint` (identity → pool discovery
  → market → Route C + walk → classification → report);
  `backend/engine.py:run_investigation` wraps it without
  reimplementing; `POST /api/investigate` → 202 + background thread,
  `GET /api/investigations/{id}` (`backend/main.py`).
- **Token identity.** `src/tailproof/identity/resolve.py:resolve_token`
  + `lineage.py:assess_confidence`. CoinGecko gives
  `pool_created_at` but no creation signature, so a resolver-only
  record caps at MEDIUM — which is exactly why JOB is MEDIUM.
- **CoinGecko integration.** ISO `trades/range`, cursor pagination,
  retries, per-run accounting; usage 4,873 / 500,000 at P0 synthesis
  (`docs/DELIVERY_2026-12-03_P0_WEB.md`). The founder's 4,918 figure
  is INFERRED-consistent (see §4), not live-verified.
- **Solana evidence retrieval (for JOB).** Route C `getTransaction`
  + vault-walk evidence files exist for JOB
  (`evidence/checks/20261203T075142Z_boundary-trade-*.json`, walk
  pages). No other pool/token has equivalent deployed evidence
  in-repo.
- **Pool discovery.** CoinGecko `tokens/{mint}/pools`, 20/page,
  unbounded pagination, fail-loud `TruncatedError` if capped
  (`providers/coingecko/client.py:454-521`). JOB: 17 pools,
  1 measurable.
- **Historical liquidity for qualifying EXACT measurements.** Route C
  + walk + rules v2026-12-03.3 (`classifications.py:327`). Only JOB
  qualifies as EXACT in the product context.
- **Evidence references.** Write-once `EvidenceStore`
  (`src/tailproof/experiments/evidence.py:59-110`, sha256 ledger),
  evidence refs in reports, Solscan links in
  `web/components/EvidenceExplorer.tsx`.
- **D-30 Postgres guard — present and tested.**
  `backend/config.py:44-52` (`TAILPROOF_ENV` validated,
  `require_postgres` only in production);
  `backend/store.py:322-344` (`create_store` raises on missing
  `DATABASE_URL`); `verify()` (`store.py:203-233`: 5 s connect
  timeout + schema init + `SELECT 1` before traffic); `/health`
  returns `"store": "postgres"|"memory"` and `"database":
  {"status": "ok"|"unavailable"|"not_configured"}` via a 30 s cached
  ping (`backend/main.py:63-88, 210-233`). 12 tests in
  `tests/backend/test_production_guard.py`. Caveat (in D-30 itself):
  verified against a fake connection only — live Postgres behaviour
  is outstanding until the post-deploy checks run.
- **Deployment config consistent with the code.** Both Dockerfiles
  build from repo root, every `COPY` source exists, root
  `.dockerignore` excludes nothing copied; `backend/Dockerfile` CMD
  `uvicorn backend.main:app --port ${PORT:-8000}`, single worker,
  `mkdir -p /app/evidence`; `web/Dockerfile` `npm ci` → `next
  build` → `next start -p ${PORT:-3000}`;
  `web/next.config.ts` rewrites all 5 `/api/*` routes to runtime
  `API_INTERNAL_URL`, browser never calls the backend; env/path
  wiring verified (`TAILPROOF_EVIDENCE_DIR` → `EvidenceStore`,
  default `/app/evidence/checks`; `TAILPROOF_ACCOUNTING_PATH` →
  client ledger; `DATABASE_URL` → `PostgresStore`). No
  `railway.json` / `vercel.json` (deliberate).
- **No validated risk signals anywhere.** Signal A INCONCLUSIVE;
  `report.py:FORBIDDEN_VERDICTS = ("LOWER CONCERN", "CAUTION",
  "HIGH RISK")`; no signal computation in `service.py`/`report.py`/
  `market.py`. The product reports evidence observations only —
  that honesty is intact.

### What is incomplete (VERIFIED)

- **Market intelligence.** `market.py:summarize_pool_market` caps at
  10 pages × 100 trades (`max_pages=10`, `truncate_ok=True`) →
  `volume_complete=False`, volume a lower bound. The client supports
  `checkpoint_path` resume in `trades_range`
  (`client.py:532-690`) but `market.py` never passes one, so each
  check re-fetches from scratch and stops at the cap. No OHLCV
  method exists; no price-behaviour/activity-trend series; no
  second window for comparison. `trades/range` rejects
  second-precision `to` (400) — handled by ceiling-minute widen +
  client-side filter (`market.py:_ceil_minute_iso`), correct but the
  final partial minute is filtered, not natively queried.
- **Pool lifecycle / migration tracking.** Data model exists
  (`lineage.py:MigrationLink`, `destination_pools()`), but no
  migration/lineage is ever established in a check:
  `resolve.py:LAUNCHLAB_LINEAGE_UNKNOWN` is always the note unless a
  caller supplies an attested link, which no caller does;
  `launchpad_details` is a hint only, "verified wrong for JOB". No
  `liquidity_events` client method exists; no migration detection or
  pool-death censoring runs in the product path.
- **LaunchLab lineage.** UNKNOWN by design today — open work, not a
  defect in the current check.
- **Historical intelligence.** Single-pool, single-window only
  (creation → creation+24h + one Route C measurement at T). No
  multi-window comparison, trend, or population context; no
  historical-comparison module; population frame unresolved; no
  Feb–Sep indexer (forbidden until a host/compute decision).
- **Liquidity coverage.** Route C covers Raydium AMM V4 + PumpSwap,
  SOL-quote only. CPMM/CLMM, LaunchLab, bonding curves, Meteora,
  Orca, non-SOL quotes, quote-side pools all fail loud
  (`MissingDataError` / `VaultIdentificationError` → observation
  `error`, verdict INSUFFICIENT EVIDENCE). Boundary-trade lookup
  pages at most 10 pages (`client.py:725`); beyond that the
  measurement fails, never guessed. 15-pool validation tally under
  v2026-12-03.3 is 0 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE (D-22);
  the "1/11/4" in P0_WEB counts JOB's separate re-measurement — not
  a contradiction, but easy to misread across docs.
- **Pool discovery coverage.** Provider-bounded (CoinGecko only);
  only base-side PumpSwap/Raydium SOL-quote pools measurable
  (`resolve.py:82-84`); a Raydium pool's program is "NOT
  ESTABLISHED" from CoinGecko data until a swap instruction proves
  AMM V4. No second discovery source wired in (Birdeye exists as
  connector/key only; no Birdeye pool adapter in `src/`).
- **Investigation history (Screen E).** List only — top 10 summaries
  on the home page (`components/RecentInvestigations.tsx`); no
  `/history` route, no search/filter/pagination, no comparison
  against current conditions. Backend has no conversation-history
  endpoint (exactly 5 routes in `backend/main.py`).
- **Token comparison (Screen D, P1).** Absent entirely — no route,
  component, nav entry, or API call.
- **Telegram / Public API / MCP.** Not implemented (checklist marks
  Telegram P1, "do not create now"). No Telegram/MCP files in the
  repo.

### What is broken (VERIFIED)

- **Ask Assistant does not interpret questions — see §2 root cause.**
  Primary cause is the missing LLM key (fallback by design);
  secondary defects are real and will survive the key being set
  (question never read in the fallback; LLM path receives no report
  in context; dead code paths).
- **Assistant transcript lost on reload.** Only `session_id` persists
  (`localStorage` per investigation); the `messages` array is
  in-memory `useState` only (`AssistantPanel.tsx`). Reopening shows
  an empty transcript with just suggestion chips. This also breaks
  Screen E's "preserve conversation context".
- **Two mounted AssistantPanel instances, separate state.** Desktop
  aside (`xl:block`) and mobile `Dialog` sheet are both mounted;
  each has its own `messages`, `autoSentRef`, `sessionId`. Switching
  breakpoints mid-conversation shows a different/empty transcript;
  opening the mobile sheet can re-fire the `?q=` auto-send.
- **Stale limitation wording in the demo artifact only (facts
  unaffected).** Committed `evidence/product_demo/check-job.json/.md`
  (generated 07:51:47Z) still carries the old Route C limitation
  *"that check has not been done"*, while current
  `service.py:406-435` overrides that text whenever the classifier
  returns EXACT — and the latest `evidence/checks/` run (08:29:11Z)
  already shows the corrected text. Within `check-job.md`, §4's stale
  limitation contradicts §6's finding. EXACT classification,
  $131,859.82, and walk evidence are unaffected. Recommend
  regenerating or annotating the demo artifact before showing it to
  anyone; do not edit the historical `evidence/checks/` runs.
- **Minor traceability gap.** P0_WEB §7 cites synthesis
  investigation id `f4fd2761c2e94feab710481bcf0f9074`, but no file in
  the repo contains that id (records lived in local MemoryStore
  unless Postgres was configured). Report files are the surviving
  evidence, not the id.
- **Doc-level inconsistencies (none code-breaking).** (a)
  `docs/RAILWAY_SETUP_CHECKLIST.md` still lists
  `TAILPROOF_EVIDENCE_DIR` / `TAILPROOF_ACCOUNTING_PATH` as
  "Recommended" (:123-124), still shows CoinGecko usage 4,796 (:242,
  :367), and still calls service names "suggested — confirm" (:49-51,
  §12 Q3) — while the handoff §6 claims these were "corrected" and
  D-28 locks names (`web`/`api`/`Postgres`) and the paths as
  Required. The handoff governs per its own text, but the checklist
  file was never updated. (b) `backend/Dockerfile` header comment
  stale vs D-30 ("runs without Postgres… otherwise an in-memory
  store" — true only for local dev now). (c) Per-investigation
  CoinGecko cost stated as 15 calls (P0_WEB §7, measured) vs ≈17
  (checklist §7, handoff §3 item 10) — plausibly run-to-run variance
  (retries counted); the verification checklist should state a
  range. (d) `.env.example` lists only `COINGECKO_API_KEY` +
  `SOLANA_RPC_URL`; omits `TAILPROOF_ENV`, `DATABASE_URL`,
  `TAILPROOF_EVIDENCE_DIR`, `TAILPROOF_ACCOUNTING_PATH`,
  `FRONTEND_ORIGIN`, `API_INTERNAL_URL`.

### What needs redesign (VERIFIED — frontend, code-read only)

The palette is right on paper and is **not** the problem:
`web/app/globals.css:13-32` — ground `--color-ink: #0a0a0b`,
graphite surfaces `#121214/#17171a/#1e1e22`, accent
`--color-accent: #a3e635` (electric lime), dim `#84cc16`, type
`#f4f4f5/#a1a1aa/#71717a`, hairlines `#26262b`, dark-only, zero
gradients, no neon excess. The failure is compositional:

- **Generic card-grid home, weak hierarchy (Screen A,
  `app/page.tsx`).** One eyebrow + `text-3xl sm:text-4xl` H1 +
  paragraph, mint form inside a `Card`, then four identical "what
  it covers" cards, then the recent list, then a full "How to read a
  report" box. The primary action is visually equal-weight to the
  explainer cards — no dominant investigation moment, no workspace
  feel.
- **Card-everything report (Screen B,
  `components/ReportView.tsx`, 639 lines).** 28 `<Card` usages across
  the app; every finding, pool, and liquidity observation is its own
  bordered rounded box; pools render as a `sm:grid-cols-2` card
  grid; sections are boxes inside boxes inside tabs — exactly the
  "excessive cards / admin template" the brief forbids.
- **No charts, no tables, no visual data presentation.** Zero chart
  code or dependency (no chart library in `package.json`); market
  data is `<dl>` grids of label/value pairs; liquidity is a
  `grid-cols-2 sm:grid-cols-3` definition list. Market/Liquidity
  tabs are walls of labelled numbers with no shape: no volume
  timeline, no liquidity-walk visualisation, no price context.
- **Token overview shows operations metadata, not market
  intelligence.** The 4-stat grid (`ReportView.tsx:261-290`) is
  Decimals / Pools discovered / Investigation time / CoinGecko
  calls. Price, volume and liquidity do not appear in the overview
  at all — price only appears inside the Market tab, per pool
  (`ReportView.tsx:497-512`).
- **Dense technical text dumped on the user.** `LiquidityCard`
  renders the walk as one run-on sentence
  (`ReportView.tsx:141-159`) plus a "seconds before T — not proven
  exact L(T)" sub-line and a repeated "not presented as EXACT"
  warning; the raw engine Markdown is dumped verbatim in
  `<details><pre>` (`ReportView.tsx:409-417`). Findings are correct
  but read as an engine log.
- **Tabs hide 4/5 of the report.** Summary / Pools / Market /
  Liquidity / Evidence (`ReportView.tsx:305-313`). Evidence — the
  differentiator — is one click away from findings, with no inline
  link from a finding to its evidence. On mobile the tab list
  scrolls horizontally.
- **Disclaimer density dominates.** 24 matches of "no score / no
  validated / no safety / not proof / never" across `app/` +
  `components/` — hero copy, mint hint, sidebar footer, About box,
  verdict banner. Required honesty, presented as repeated prose
  rather than one consolidated disclosure. (Genuine design tension:
  the directive forbids both "dense technical text" and "repeated
  disclaimers that dominate" — while the facts must stay visible.
  Resolve by consolidation, not by hiding PARTIAL/UNKNOWN states.)
- **Flat typography.** One family (Geist) throughout; `3xl/4xl` H1,
  `text-lg` H2, everything else `text-sm/xs`; no `tabular-nums` for
  figures; mono reserved for addresses; report section heads are
  `text-sm font-semibold`, barely distinct from body.
- **Responsive breakpoint gap.** No `md:` breakpoint is used
  anywhere (grep: zero matches). Tablet widths 768–1023px get the
  phone layout until `lg` 1024px, and the assistant only becomes a
  side panel at `xl` 1280px — so 1024–1279px laptops get the mobile
  FAB + sheet. The FAB (`fixed bottom-20 right-4`) can overlap
  report content; the tab bar scrolls horizontally on small screens.
  INFERRED: a likely contributor to the "visually unacceptable"
  report on laptop/tablet viewports.
- **Assistant UI gaps (component only).** No Markdown rendering
  (replies are `whitespace-pre-wrap` plain text — bold/lists/links
  in LLM replies will show raw); no streaming/typing indicator
  beyond skeleton bars; no per-message copy, retry, or regenerate;
  no timestamps; no suggested follow-ups after an answer; input not
  disabled while the investigation is still running (only the chips
  are); fixed height `h-[560px] lg:h-[calc(100vh-14rem)]`.
- **Dead weight.** `public/` still contains stock Next/Vercel SVGs
  (`next.svg`, `vercel.svg`, `globe.svg`), unused by any component
  (grep-verified).
- **No comparison/history navigation.** Nav is only Investigate /
  Recent (`/#recent`) / About (`/#about`) (`AppShell.tsx:8-12`).
  Screen D has no entry point at all, even as a disabled/P1
  placeholder.

### What can be reused (VERIFIED)

- **Deterministic engine, report builder, classification rules,
  providers, store + D-30 guard, AI provider abstraction + backend
  tool registry** — no rebuild; the redesign is a presentation +
  assistant-wiring job, not an engine job.
- **Frontend:** design tokens in `globals.css` (keep as-is);
  `next.config.ts` rewrites (keep exactly — same-origin `/api/*` →
  runtime `API_INTERNAL_URL`, no `NEXT_PUBLIC_*` API URL); typed
  contract + honesty discipline (`lib/types.ts`, `lib/format.ts` —
  missing = "Unknown", never zero; CURRENT/PARTIAL labelling);
  `EvidenceExplorer.tsx` (strongest component — Solscan links,
  sha256 + copy buttons; keep, but surface inline with findings
  rather than behind a tab); `ui/*` primitives (consistent,
  accessible, touch-sized — restyle usage, not the primitives);
  `AppShell` sidebar + bottom-nav skeleton; `HealthStatus` CoinGecko
  usage display; `Suspense` + skeleton loading; `MintForm`
  validation + demo-token affordance; `AssistantPanel`'s
  session/tool-call/evidence/fallback logic (keep logic, rebuild
  layout/state handling).
- **Assistant backend plumbing that works:** session/investigation
  context resolution, tool registry, follow-up context via
  `session_id` — see §2.

---

## 2. Ask Assistant root-cause finding (Track 3, VERIFIED)

**Verdict: (a) missing LLM key — fallback by design — is the
primary cause, with (c) tool-selection / question-interpretation
gaps as real contributing defects. No context-handling bug exists in
the session/investigation plumbing.**

Evidence chain (repo `main` @ `225fef1`/`78fd554`):

1. **Frontend is not the problem.** `web/lib/api.ts:75-87` POSTs
   `{session_id, message, mint, investigation_id}` to same-origin
   `/api/assistant`; `AssistantPanel.tsx` passes all four fields,
   persists `session_id` in `localStorage` per investigation,
   auto-sends the home-screen question once the investigation is
   ready. `web/next.config.ts:48-51` rewrites `/api/assistant` to
   the backend. The question reaches the backend intact.
2. **Backend endpoint passes the question through faithfully.**
   `backend/main.py:283-317` validates (422 empty message, 422 bad
   mint, 404 unknown investigation), looks up or creates the
   session, calls `handle_assistant(store, tools, session, message,
   mint, investigation_id)`.
3. **Session/context resolution works.**
   `backend/store.py:new_session` holds `current_mint`,
   `current_investigation_id`, `messages` (last 20).
   `backend/assistant.py:handle_assistant` (~L250-280) applies
   request mint/investigation to the session, extracts a mint from
   free text via `_extract_mint` (base58 regex, ~L60-70), appends
   the user message to history. **But the message is used for
   nothing else in the fallback path — appended to history and then
   never read.**
4. **Provider selection: no key → deterministic fallback, by
   design.** `backend/assistant.py:_load_provider` (~L89-128)
   returns `None` whenever the provider's name is
   `"deterministic-fallback"`. `src/tailproof/ai/providers.py:get_provider`
   (L368-389) returns a real provider (`gemini`/`groq`/`openrouter`)
   only if `LLM_PROVIDER` names a known provider **AND**
   `LLM_API_KEY` is set; anything else returns
   `DeterministicFallback()`, never raises.
   `backend/config.py:76-77` computes `llm_provider_configured` but
   **nothing in `main.py` consumes it** (dead flag,
   grep-confirmed). Docs confirm the key was deliberately not set in
   P0: `docs/DEPLOYMENT_HANDOFF.md:116`,
   `docs/RAILWAY_SETUP_CHECKLIST.md:121-122`; `.env.example`
   contains no LLM vars at all. **UNKNOWN:** the actual env vars on
   the live Railway service (no access). What is VERIFIED is that
   the code path requires both vars, the docs say they were not set
   for P0, and no Gemini key has been provided — and the observed
   symptom (stored-report reply + `fallback: true`) is only
   reachable via the no-key path or an LLM failure, and the failure
   path prefixes the reply with "The configured LLM provider (…)
   failed (…)" (`assistant.py` ~L320-330), which the founder did
   not report.
5. **Tool execution: fallback calls zero tools; LLM path can call
   tools but is unwired in two ways.** `backend/tools.py` has four
   tools (`investigate_token`, `get_market_overview`,
   `get_liquidity_observations`, `get_evidence`), all reading the
   stored report. The fallback calls none (`tool_calls: []`
   always); `_deterministic_reply` reads the store record directly.
   The LLM path (~L295-360) sends tool schemas, executes returned
   calls server-side (max `MAX_TOOL_ROUNDS = 2`), feeds JSON back —
   but (i) **the LLM never receives the report**: messages = system
   prompt + session history + a context note containing only the
   mint and investigation *ids* (~L295-310); the model must itself
   decide to call `get_market_overview`/`get_liquidity_observations`
   with that id; no report JSON is injected. (ii) **Dead code:**
   `src/tailproof/ai/tools.py:complete_with_tools` is never called
   by the backend (only by tests) — `handle_assistant` re-implements
   the loop inline. `DeterministicFallback.complete`
   (`src/tailproof/ai/fallback.py:84`) is likewise never invoked;
   `_load_provider` maps it to `None` and the backend uses its own
   `_deterministic_reply`. Worse, `DeterministicFallback.complete`
   relies on `extract_report` finding report JSON in the messages —
   which the backend never sends — so even if wired in, it would
   return the `_NO_REPORT` text.
6. **Response generation: the question is never interpreted
   anywhere.** `_deterministic_reply` (`assistant.py` ~L150-235)
   **takes `message` as a parameter and never references it** —
   always the same fixed template ("Deterministic reply (no LLM
   configured) — quoted from the stored investigation report…",
   verdict + `verdict_reason`, identity, one line per market
   summary, one per liquidity observation, "This is a quote of the
   stored report, not a new analysis."). Grep confirms **no intent
   detection, question-type handling, or entity extraction exists
   anywhere** in `backend/` — the only question-awareness in the
   entire path is the mint regex. "Is the volume suspicious?",
   "Show me the evidence.", and "What's happening?" all produce the
   identical full-report dump. Tests lock this in:
   `tests/backend/test_assistant.py:169-207` asserts no-provider →
   `fallback: true`, `provider == "deterministic-fallback"`, reply
   quotes the report; `test_assistant.py:72-167` shows the
   mocked-provider path does tool-call and follow-up context
   correctly.
7. **Evidence references: untied to the question.** Fallback
   (~L225-232) returns **all** `evidence_entries` plus **all**
   observation `evidence_refs` — the same full set on every turn,
   regardless of what was asked. LLM path (~L365-380): same full-set
   collection. `get_evidence` (substring search by ref) exists but
   is only reachable if the LLM chooses to call it.

**Phase B fix list (from the trace, no implementation done):** (1)
founder provides Gemini key; set `LLM_PROVIDER=gemini` +
`LLM_API_KEY` on the Railway backend service only; verify live by
an `/api/assistant` response with `provider: "gemini"`, `fallback:
false`. (2) Inject a bounded report summary (verdict, identity,
market, liquidity observations, evidence refs) as a system message
in `handle_assistant` before `provider.complete`, so the LLM can
answer directly and tools become a supplement. (3) Add a
deterministic question classifier/router in
`backend/assistant.py` (liquidity / volume-market / identity /
evidence / new-mint / general) that selects relevant report
section(s) and, in the LLM path, relevant tool(s) proactively. (4)
Make the fallback question-aware: `_deterministic_reply` should
answer the asked question from the relevant section (e.g. "Is the
volume suspicious?" → market section + `verdict_reason`; "Show me
the evidence" → evidence refs only), keeping the "quoted from the
stored report, not generated AI" label. (5) Resolve the dead code:
route the fallback through `DeterministicFallback.complete`
(requires passing report JSON as a system message) or delete
`DeterministicFallback`/`complete_with_tools` and keep the
backend's inline implementations — one owner, one path; same for
the unused `llm_provider_configured` flag (wire into startup
logging or remove). (6) Follow-up handling: extend
`test_assistant.py:72-167` to assert a follow-up ("what about its
liquidity?") references the liquidity section. (7) Live
verification after the fix: ask "Is the volume suspicious?" and
assert the reply references the market section with non-empty
`tool_calls`; ask "Show me the evidence" and assert refs are the
matching subset, not the full dump; add a regression test asserting
the deterministic reply differs by question type. (8) No change
needed: frontend already surfaces the state honestly (fallback
banner + "deterministic quote" badge in `AssistantPanel.tsx`);
session persistence via Postgres is correct for production.

---

## 3. JOB reference case — facts intact (Track 1, VERIFIED)

All six directive §2 facts verified in
`evidence/product_demo/check-job.json` + `check-job.md` and in code:

- **Identity MEDIUM** — JSON `identity.confidence: "MEDIUM"`;
  capped because no creation signature (`resolve.py`/`lineage.py`).
- **17 pools** — JSON `identity.pools`: 17 entries,
  `pools_complete: true`; 9 base-side, 1 measurable candidate
  (`HAUVBmNt…`, PumpSwap SOL-quote). The other 16 are
  identified-not-measured with reasons (quote-side, or
  Orca/Meteora/manifest/pump.fun outside D-19 scope).
- **999 trades, PARTIAL, page-capped** — JSON `market[0]`:
  `trade_count: 999`, `volume_usd: "53796.66…"`,
  `volume_complete: false`, `pages_fetched: 10`, `data_quality:
  "ok"`. Cap is `summarize_pool_market(max_pages=10)`
  (`market.py:147-160`), 100 trades/page (`client.py:58`
  `PAGE_SIZE = 100`), `truncate_ok=True` → `complete=False`,
  volume a lower bound, never total.
- **Boundary liquidity $131,859.82, EXACT, rules 2026-12-03.3** —
  JSON `liquidity_observations[0]`:
  `boundary_liquidity_usd: "131859.8152311924669298374029"`,
  `classification: "EXACT"`, `classification_version:
  "2026-12-03.3"`, boundary tx `52uZBtUyRxXG…`, `walk_complete:
  true`, `deposit_detection_verified: true`,
  `boundary_verified_onchain_last: true`, `lp_event_count: 0`,
  `unknown_event_count: 0`. `CLASSIFICATION_VERSION =
  "2026-12-03.3"` at `classifications.py:327`.
- **No validated Signal A; no safety/risk conclusion** — verdict is
  the plain-language string "Checks run as described below; no risk
  conclusion is drawn." (`report.py:150-175`); report §7: "No signal
  is validated… no numeric score, no Signal A outcome, and no risk
  tier."
- **Corroboration:** P0_WEB §7 — synthesis run 20.9 s, 15 CoinGecko
  calls, walk 584 rows, 0 in-window; 8
  `evidence/checks/20261203T*_check-9Pq7aLAb.{json,md}` runs
  (07:47–08:29Z) reproduce the same figures.

Do not change these facts to make the interface look better. The
redesign must present PARTIAL/MEDIUM/EXACT honestly (see the
disclaimer tension in §1).

---

## 4. Founder's status table — cross-check (Track 1)

| Founder's row | Audit assessment |
|---|---|
| Backend engine: first vertical slice working | VERIFIED locally, not deployed (local runs + committed evidence; deployment gap §6) |
| Token identity: working, confidence can be limited | VERIFIED (`resolve.py`, `lineage.py` MEDIUM cap) |
| CoinGecko: working; 4,918 / 500,000 | INFERRED at best — see §5. Figure exists only in the directive; no live `/key` read possible from here; no accounting ledger tracked in-repo |
| Solana evidence retrieval: working for the tested investigation | VERIFIED for JOB only |
| Pool discovery: working, but provider-bounded | VERIFIED (CoinGecko-only, fail-loud caps) |
| Historical liquidity: working for qualifying EXACT measurements | VERIFIED, narrowly (only JOB qualifies as EXACT in the product context) |
| Market intelligence: incomplete; JOB page-capped | VERIFIED (§1) |
| Evidence references: working | VERIFIED (write-once store, sha256 ledger, Solscan links) |
| PostgreSQL: connected and confirmed | UNKNOWN from here (code supports it fully; no deployment details sent back) |
| Railway deployment: working | UNKNOWN from here (no URL/domain/name/`/health` output sent back) |
| Frontend: deployed, but visually unacceptable | UNKNOWN (deployment half); the "visually unacceptable" judgement is the founder's — code audit confirms the compositional causes in §1 |
| Responsive: structural work exists; real device testing outstanding | VERIFIED as stated (handoff §6: structural checks only) |
| Conversational AI: not demonstrated; returns stored report content | VERIFIED mechanism (§2) |
| Gemini/Groq integration: not live | VERIFIED (provider code exists; deferred Step 4; no key set) |
| Telegram / Public API / MCP: not implemented | VERIFIED absent |
| Historical intelligence: not complete | VERIFIED (ARCHITECTURE.md D-29 table: "Partial") |
| Validated risk signals: none | VERIFIED (Signal A INCONCLUSIVE; forbidden verdicts) |
| JOB is a first end-to-end test, NOT proof of completeness | VERIFIED as a correct characterisation (one token, one pool measured, one page-capped window) |

## 5. CoinGecko 4,918 vs 4,873 — delta analysis (INFERRED at best)

Timeline in-repo: 4,796 → 4,826 → 4,873 (P0 synthesis) →
**4,918 (directive)**. Delta since synthesis: **+45**. Measured
per-JOB cost: 15 calls (P0 synthesis run) to ≈17 (checklist/handoff).
+45 ≈ 3 × 15, or ≈ 2.6 × 17. INFERRED: consistent in magnitude with
roughly two to three JOB investigations (or one–two investigations
plus other calls: `/health` `/key` reads, retries — which accounting
counts — or other mints). Also consistent with unrelated usage, since
the `/key` figure is the server-side monthly total covering **every
consumer of the shared key**, not this deployment alone. Cannot be
verified from here. What would verify it: `/health` `used`
before/after a known deployed investigation, with the ledger's
per-run count agreeing (≈15–17).

---

## 6. What is UNVERIFIED about the deployment (and the exact evidence that would verify each)

All deployment claims — web↔API working, Postgres connected,
CoinGecko auth working, JOB completed on Railway — remain
**founder-reported, UNVERIFIED from here**. Nothing has been sent
back as of this report.

| Claim | Evidence that would verify it |
|---|---|
| Web service live | Public web URL; `GET <url>/` → 200, app renders |
| Web→API private networking | `GET <url>/api/health` → 200 with the backend's `/health` payload |
| API healthy + Postgres in use | `/health` payload showing `"store": "postgres"` AND `"database": {"status": "ok"}` — plus a live CoinGecko `used` count (not `unavailable`) |
| Postgres connected (not just configured) | Tables `tailproof_investigations` + `tailproof_sessions` exist after first investigation; restart-survival: run JOB, restart `api`, `GET /api/investigations/{id}` returns the completed record, not 404 |
| Sessions survive restart | Assistant follow-up without repeating the mint, restart `api`, second follow-up in same session retains context |
| Evidence + accounting survive redeploy | Redeploy `api`; evidence files + `/app/evidence/accounting.json` still present; CoinGecko `used` count does not reset |
| Real JOB investigation on the deploy | Deployed-run investigation id + its completed record (verdict, 17 pools, 999 PARTIAL, $131,859.82 EXACT) — a fresh id, not the local synthesis id |
| Reference variables resolved | `API_INTERNAL_URL` and `DATABASE_URL` references actually resolving (implicit in the above; confirm exact service names `web`/`api`/`Postgres` were used) |
| Dashboard health | Both services healthy, no restart loop; trial-credit remaining if shown |
| Real viewports | Mobile + desktop JOB run with report rendering and evidence explorer (structural CSS checks are not this) |

Note the handoff's own Defect 2, still open: **"/health does not
prove persistence works."** A healthy dashboard + `store:
postgres` is necessary but not sufficient; the restart/redeploy
checks above are the proof.

---

## 7. Redesign direction + component plan (Screens A–D)

**Principle:** keep the tokens, the data layer, and the engine;
rebuild page composition and report layout. The palette is correct
— the failure is hierarchy, density, and presentation. No new
stack, no Framer rebuild, no purchased templates (borrow ideas
only, $0).

**Keep:** `globals.css` tokens; `next.config.ts` rewrites; `lib/api|
types|format|utils`; `ui/*` primitives; `EvidenceExplorer` data
model; `AssistantPanel` session/tool-call/evidence/fallback logic;
`AppShell` sidebar/bottom-nav skeleton; `MintForm` validation +
demo-token affordance; `HealthStatus`.

**Rebuild (Screen A — main workspace, `app/page.tsx`):** one
dominant investigation moment — large mint input as the hero (not
inside a generic card); example questions as the entry to Screen C;
recent investigations as a compact table-like list; delete the four
explainer cards or fold them into a single quiet strip; consolidate
all "no score / no safety" prose into one collapsible "How to read
a report" disclosure.

**Rebuild (Screen B — investigation workspace,
`ReportView.tsx`/`InvestigationPage.tsx`):** single-scroll
narrative, not five tabs — Verdict + freshness banner (sticky on
desktop) → KPI strip (price, 24h volume, boundary liquidity,
pools, FDV — `tabular-nums`, large figures) → Findings with
**inline evidence links** → Identity / Market / Liquidity as
sections separated by hairlines, not boxes → Evidence Explorer as
the final section. Replace per-pool/per-observation `Card`s with
borderless rows and `dl` grids (cut bordered-box count by roughly
two-thirds). Add **one** honest visualisation from data the engine
already returns (e.g. window volume/trade-count summary, liquidity
classification) — no decorative chart; if the data cannot support a
chart, show the numbers well and say so. Render the liquidity walk
as a small labelled checklist, not a run-on sentence; delete the
raw-Markdown dump (or keep behind a single "Engine output" toggle
in Evidence). Typography: one display step for report title/KPIs
(`text-4xl/5xl` KPI figures, `text-xs uppercase tracking-widest`
section labels), more section spacing (`space-y-10` vs current
`space-y-4`). Remove stock SVGs from `public/`.

**Rebuild (Screen C — assistant, `AssistantPanel.tsx`):** a
**single** instance whose layout switches by CSS (side panel
≥1280px — move from `xl` to `lg` — sheet below) so state survives
breakpoints; persist the transcript (localStorage per
investigation, keyed with the existing session id) so reopening
restores it; render replies as Markdown; add per-message copy +
retry, timestamps, follow-up suggestion chips after each answer;
disable input until `ready`; stream if/when the backend supports
it. Backend behaviour per §2 fix list.

**New (Screen D — comparison, P1):** route `/compare` reusing the
report KPI strip + findings side-by-side with a "meaningful
differences" summary; add a disabled-but-visible nav entry now so
the IA is complete.

**Rebuild (Screen E — history):** dedicated `/history` page (search
by mint, filter by verdict/status, pagination beyond 10) reusing
the `RecentInvestigations` row design; reopening restores the
assistant transcript (depends on the transcript-persistence fix +
a backend conversation-history read).

**Responsive:** introduce a real `md:` tier (768px: two-column
where apt, assistant sheet width) and move the side-panel
breakpoint from `xl` to `lg`; verify live at
360/768/1024/1280/1440px — this audit cannot substitute for that
check.

---

## 8. Milestone plan — Phases A–E in execution order

Per the directive §11 and the founder's milestone decision, the
next milestone is **the frontend redesign AND the conversational
AI working together** (Phases A+B), not more backend measurements
while the product looks unfinished. Do not skip Phase A. Each
milestone reports files changed, what changed, tests run, test
results, deployment status, remaining limitations.

**Phase A — Audit and design (THIS report) + premium frontend
redesign.**
- A0 (done — this audit): audit only, no code. Verifiable: this
  report; repo unchanged (HEAD `78fd554`, tree clean).
- A1 — Redesign implementation in the existing repo: rebuild
  Screens A/B/C per §7, `md:` tier, single-instance assistant
  with transcript persistence + Markdown rendering, consolidated
  disclosure, KPI strip, inline evidence links, one honest
  visualisation, delete raw-Markdown dump and stock SVGs. Verify:
  `npm run build` + `npm run lint` clean; component tests for new
  layout/transcript persistence; local `next start` runs at
  360/768/1024/1280/1440px (or live Railway viewport checks once
  the URL is available); JOB facts unchanged in rendered output
  (MEDIUM, 17 pools, 999 PARTIAL, $131,859.82 EXACT). Deploy to
  Railway and review the **actual deployed result** before the next
  major feature. Limitation carried forward: no chart library yet
  unless the chosen visualisation needs one (prefer data already
  returned; no decorative charts).

**Phase B — Conversational intelligence (with A1, per the
founder's milestone decision).**
- B1 — Founder provides the Gemini key; set `LLM_PROVIDER=gemini`
  + `LLM_API_KEY` on the Railway backend service only (no key in
  frontend/commits/logs). Verify live: `/api/assistant` response
  `provider: "gemini"`, `fallback: false`.
- B2 — Backend wiring per §2 fix list: inject bounded report
  summary as a system message; deterministic question
  classifier/router; question-aware fallback; resolve dead code
  (`complete_with_tools` / `DeterministicFallback` /
  `llm_provider_configured`); follow-up tests. Verify: backend
  suite green (703 + new tests); live checks — "Is the volume
  suspicious?" references the market section with non-empty
  `tool_calls`; "Show me the evidence" returns the matching subset,
  not the full dump; regression test asserting the deterministic
  reply differs by question type.
- B3 — Assistant UX per §7 Screen C (single instance, transcript
  persistence, Markdown, copy/retry, timestamps, follow-up chips).
  Verify with live deployed assistant on real questions, including
  the directive's eight example questions (what do we know /
  liquidity / which pools matter / evidence / unverified / next /
  compare / plain-English explanation). Comparison question is
  P1-scoped until Screen D lands — the assistant must not invent a
  comparison without a second investigation.

**Phase C — Investigation improvements (P1, after A+B).**
- C1 — Page-capped market retrieval: wire `checkpoint_path` resume
  into `check_mint` or raise the cap with explicit accounting; make
  the cap configurable per investigation; report partial volume
  honestly (already does). Verify: a busy-window investigation
  returns more than 999 trades or states the new cap explicitly;
  tests on the resume path.
- C2 — Pool coverage and lifecycle: second discovery source
  evaluation (Birdeye pool adapter — key already held, no new
  account); `liquidity_events` retrieval where available;
  migration/lineage detection wiring (attested links into
  `resolve.py`); LaunchLab lineage investigation. Verify: new
  pools/lineage surfaced in a real investigation with evidence
  refs; no weakened D-19 scope or EXACT rules.
- C3 — Historical intelligence: multi-window comparison module
  (e.g. creation+24h vs recent 24h) from existing `trades/range` +
  Route C; no Feb–Sep indexer (still forbidden until host/compute
  decision). Verify: a real token shows two windows with honest
  completeness labels.
- C4 — Report intelligibility: the §6 hierarchy (identity →
  summary → market → pools → liquidity → observations → unknowns →
  evidence → next investigations) as the single-scroll narrative
  from A1; every important statement traceable to evidence. Verify:
  JOB report re-rendered in the new hierarchy with facts unchanged.

**Phase D — Production acceptance.**
- D1 — Persistence: investigation after reload;
  conversation/session persistence; API restart persistence;
  Railway volume persistence (evidence dir + accounting ledger)
  across redeploy; verify per §6 evidence table with the deployed
  URL.
- D2 — Real viewports: mobile + desktop JOB runs at
  360/768/1024/1280/1440px; Solscan evidence-link verification
  (every link resolves to the right transaction/pool); loading,
  empty, partial-data and error states exercised; second real-token
  investigation (tests whether JOB numbers generalise at all).
- D3 — Doc corrections from §1 (checklist "Recommended" →
  Required + usage figure + service names; Dockerfile D-30 comment;
  `.env.example` completeness; 15 vs ≈17 call range; demo-artifact
  stale limitation regenerated or annotated). Verify: docs
  consistent with code at the deploy baseline.

**Phase E — Wider product (progressively, one shared engine).**
- E1 — Token comparison (Screen D `/compare`) on the shared engine;
  E2 — Telegram conversational interface on the same backend API (no
  duplicated logic); E3 — Public API + MCP mapping to the same
  capabilities; E4 — monitoring/alerts on deterministic conditions
  or validated intelligence only (AI explains alerts, never invents
  the trigger); E5 — wallet integrations, Blinks exploration. Each a
  separate verifiable milestone; none before A–D are done. No
  separate intelligence engines per interface.

---

## 9. Founder decisions / inputs still needed

1. **Deployment details for live inspection (blocking).** Web public
   URL, api private domain, Postgres service name, `/health` output
   (must show `"store": "postgres"` + `"database": {"status":
   "ok"}`), deployed JOB investigation id, trial-credit remaining.
   Without these, every deployment claim stays founder-reported and
   unverified, and Phases A1/D1/D2 cannot be verified against the
   live app.
2. **Gemini API key (Step 4, Phase B).** Founder-provided, free-tier
   Gemini; set on the Railway backend service only. Groq fallback
   subject to separate testing when reached. No key in chat,
   frontend, commits, or logs; no paid fallback or billing
   activation.
3. **Framer template pick — still open, optional.** Shortlist on
   record (Sable Data $59, Finboard $49, Clario free, Sightline
   $129, Revenue free); $0 rule means borrow ideas only, no
   purchase. The founder has not picked one. Not blocking — the
   redesign can proceed from the brief's direction alone.
4. **Remaining §5/§12 answers from the handoff** (project name,
   region, Postgres plan/size, custom domain, trial-credit
   budget/alerts, GitHub authorisation) — only insofar as they
   affect the live deployment record; not blocking the audit.
5. **Nothing else is outstanding from the audit side.** The D-30
   guard is decided and implemented (baseline `73a0a03`); D-29
   (CoinGecko foundational) is decided; LLM provider (Gemini
   primary, Groq fallback) is decided; Railway-only hosting is
   decided; the next milestone (redesign + conversational AI
   together) is decided.

**Deliverable status:** audit complete. No code changed, no commits
made, no deployment touched. The next step is the founder's review
of this audit, then Phase A1 + Phase B implementation in the
existing repository.

---

## Addendum — live deployment verification (main agent, 3 Dec 2026 ~11:19 WAT)

The founder supplied the deployment details after this audit was
written, and the live app was verified with a read-only browser
check of the deployed URL (text-fetch was denied with 403, so a
live browser read was used instead).

**VERIFIED live:**
- Web service live: https://accomplished-optimism-production-d09a7522.up.railway.app/
  renders ("Tailproof — Solana token intelligence"), with the
  investigation input, four feature cards, and a recent list.
- Web→API private networking: `/api/health` returns the backend's
  live payload through the proxy.
- `/api/health` payload verbatim:
  `{"status":"ok","version":"0.1.0","coingecko":{"used":4948,
  "limit":500000},"store":"postgres","database":{"status":"ok"}}`
  — Postgres in use (not just configured), database ok, CoinGecko
  auth working.
- Deployed JOB investigations (fresh ids, not the local synthesis
  id): `f72811d33a0645fdb2bc06f86bc30b27` (10:06:35Z, 6.5s, 15
  calls) and `d7a890d53b9a4f7981f0113c78149f1e` (10:03:34Z, 6.9s,
  15 calls); both completed, same pool
  (`HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`), no errors.
- CoinGecko delta resolved: 4,918 (founder's reading) → 4,948
  (live check) = +30, exactly the two deployed 15-call JOB runs.
  The audit's §5 "+45" analysis (4,873 → 4,918) remains INFERRED,
  but the 4,918 figure itself is now confirmed as a real
  server-side reading. Per-investigation cost on the deploy is 15
  calls — the "≈17" figure in the checklist/handoff is now
  superseded for deployed runs (likely included retries or health
  reads).

**CORRECTION — service names:** the live API service is named
`tailproof`, not `api` as the handoff/checklist assumed. The
`API_INTERNAL_URL` reference is therefore
`http://${{tailproof.RAILWAY_PRIVATE_DOMAIN}}:${{tailproof.PORT}}`
(corrected in `docs/DEPLOYMENT_HANDOFF.md`). The deployment works,
so the live references must already use `tailproof`.

**Founder-confirmed (3 Dec 2026 ~11:30 WAT, from the Railway
dashboard fragments in the deployment-details message):** the live
PostgreSQL service is `Postgres`; the API private domain is
`accomplished-optimism.railway.internal` (so
`${{tailproof.RAILWAY_PRIVATE_DOMAIN}}` is expected to resolve to
that value — expected, not live-verified from outside Railway's
network). The end-to-end deployment working (verified live) is
consistent with the private networking being correctly configured.

**Still to run:** restart/redeploy persistence (the §3/D1 checks
— `/health` shows Postgres in use but does not prove data survives
a restart); real viewport checks at 360/768/1024/1280/1440px.
