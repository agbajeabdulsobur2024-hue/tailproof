# Phase A1 + Phase B — Delivery Report

**Milestone:** premium frontend redesign (Phase A1) + conversational AI
(Phase B), implemented together. Founder approval D-31 (3 Dec 2026
~11:29 WAT); Gemini live-verification scope D-32 (3 Dec 2026 ~11:36
WAT). Implementation coordinator + three tracks + independent
verification (Track 4).

**Repo:** `agbajeabdulsobur2024-hue/tailproof`, branch `main`.
**Headline:** the redesign and the assistant rebuild are implemented,
tested, and pushed. The deterministic fallback now answers different
questions differently, grounded in the stored report, with honest
UNKNOWN states. Live Gemini verification is explicitly PENDING the
founder's redeploy — no mock result is presented as a live result.

## Governing standard (founder principle, 3 Dec 2026 ~11:39 WAT)

We are building Tailproof, not a hackathon demo that we will later
have to turn into Tailproof. The milestone is the first complete,
usable expression of Tailproof — NOT a replacement or reduced
definition of the original product. Completion is NOT "the interface
looks good or the assistant responds"; it is when investigation,
intelligence, AI interaction and evidence actually work together,
verified by the nine-check end-to-end demonstration. The six
governing principles (CoinGecko central; AI as investigator, not
report summariser; deterministic engine as the shared foundation;
evidence provenance/freshness/classifications/honest UNKNOWN;
no arbitrary risk scores or fabricated detection; original
destination preserved) were held throughout. No implementation
decision in this milestone traded the real product for a more
presentable demo — the one place a flashier option was considered
(Track 2: pre-executing tools before the model asks) was rejected
because it would double-execute tools and weaken an existing test.

## Deferred capabilities (named, with intended home — not silently absent)

| Capability | Status in this milestone | Intended home |
|---|---|---|
| Token comparison (Screen D) | Not built. Disabled-but-visible nav entry: "Compare · Soon · Coming in a later milestone". No comparison view built or faked. | P1, Phase E (E1) |
| Public API | Not built. Architecture must support it (shared engine + FastAPI backend). | Later milestone, Phase E (E3) |
| Telegram | Not built. No duplicated logic anywhere. | P1, Phase E (E2) |
| MCP | Not built. | Later milestone, Phase E (E3) |
| Multi-window historical intelligence ("what changed recently?") | Not built. Assistant names it as the gap-closer when asked. | Phase C (C3) |
| Coordinated-trading detection | Does not exist. Assistant says UNKNOWN with the reason (no trader/wallet field in trade records). | Later milestone (named in answers) |
| LaunchLab lineage / migration tracking | Not built. Assistant says UNKNOWN with the reason. | Phase C (C2) |
| Investigation history page (`/history`) | List + reopen only (home list). No separate page built. | Phase D/E improvements |

## What was built

### Track 1 — Frontend redesign (`web/` only)

Design spec: `docs/DESIGN_DIRECTION.md` (governing; supersedes audit
§7 where they differ). Palette and tokens preserved
(`globals.css` untouched); composition rebuilt.

- **Screen A** (`app/page.tsx`, `MintForm.tsx`,
  `RecentInvestigations.tsx`): hero is the mint input itself
  (full-width, no card); the spec's three example questions fill the
  question field and open the assistant; four explainer cards deleted,
  folded into one quiet `dl` strip; recent investigations are compact
  hairline rows (mint, verdict badge, timestamp, duration, CoinGecko
  calls); all "no score / no safety" prose consolidated into one
  collapsed "How to read a report" `<details>`.
- **Screen B** (`ReportView.tsx`, `InvestigationPage.tsx`,
  `EvidenceExplorer.tsx`): single-scroll narrative, **zero tabs**
  (28 `<Card` usages → 0; sections separated by hairlines). Order:
  token header → sticky verdict + freshness banner → KPI strip →
  numbered findings with INLINE evidence (Solscan links + copy +
  section anchors) → Identity → Market → Pools → Liquidity →
  Unknowns → Evidence (final) → quiet operations footnote.
  KPI strip (spec §4.2 exact figures): price `$0.006365` CURRENT ·
  24h volume `$53,796.66` PARTIAL, lower bound, 999 trades ·
  boundary liquidity `$131,859.82` EXACT, rules 2026-12-03.3 ·
  pools `17` (1 measurable) · FDV `$6.24M` CURRENT. Reserve is NOT
  a KPI — stays in Market as a labelled warning.
  Visualisation 1 — window coverage bar: 999 trades retrieved of a
  1,000-trade fetch cap (10 pages × 100), window
  `2026-10-27T19:13 → 2026-10-28T19:13:28Z`, PARTIAL disclosure in
  the caption. Visualisation 2 — pool composition strip: segmented
  bar computed from the engine's pool list at render time (never
  hardcoded) — 9 Pump.fun bonding curve, 3 Manifest, 2 Meteora DAMM
  v2, 1 PumpSwap, 1 Orca, 1 Meteora; the single measurable PumpSwap
  pool marked in lime. Liquidity walk as a labelled checklist (walk
  complete, deposit detection verified, boundary verified
  on-chain-last, 0 LP events, 0 unknown events, side gap 1.45%)
  with the boundary tx link + copy directly under it. Pools:
  measurable pool gets full detail; the other 16 are compact
  one-line rows. Raw Markdown dump deleted from the summary; kept
  behind one "Engine output" toggle inside Evidence.
- **Screen C** (`AssistantPanel.tsx`): exactly ONE instance, mounted
  once, layout switching by CSS — side panel from `lg` (1024px),
  sheet below. Transcript persists per investigation in
  `localStorage` (`tailproof:assistant-transcript:<investigationId>`),
  restored on reopen; session id and the `?q=` autosent flag persist
  the same way, so a restored transcript is never re-asked. Replies
  render as Markdown (`web/lib/markdown.tsx`, hand-rolled, zero new
  dependencies). Per-message copy + retry, timestamps, follow-up
  chips after each answer, input disabled until the investigation is
  ready, single "Checking the report…" indicator. Fallback banner +
  "deterministic quote" badge kept; session/tool-call/evidence logic
  unchanged.
- **Responsive:** real `md:` tier introduced (6 usages); assistant
  breakpoint moved `xl` → `lg` (0 `xl:` references remain in
  `InvestigationPage`/`AssistantPanel`). KPI
  `grid-cols-2 md:grid-cols-3 lg:grid-cols-5`; hero button full-width
  on mobile.
- **Deleted:** `web/public/next.svg`, `vercel.svg`, `globe.svg`
  (grep-verified unreferenced). `file.svg`/`window.svg` remain
  (unreferenced stock files, outside the brief's list).
  `web/next.config.ts` header comment corrected to state the 538fa30
  build-time requirement (with the commit citation, added at
  synthesis). No rewrite behaviour changed. `ui/tabs.tsx` left in
  place, unused (shared primitive).
- No new dependencies (`package.json` unchanged). No intelligence
  logic added to `web/` — all figures come from the backend report.

**Spec deviations (reported, not silently redesigned):**
1. KPI figure size `text-2xl`, not spec §2 `text-4xl sm:text-5xl`:
   the spec's own type scale and five-column strip are geometrically
   incompatible (`$131,859.82` needs ~290px at `text-4xl` against
   ~170px per column full-width). Figures remain the largest numerals
   on the page after the H1 and never wrap mid-number.
2. Price `$0.006365`, not spec table `$0.00637` — same value at the
   existing `formatPriceUsd` precision, consistent with Market.
3. Recent-list rows show mint + verdict + timestamp + duration +
   calls, not "symbol + mint": `InvestigationSummary` carries no
   name/symbol; that would need a backend contract change.
4. KPI strip rendered full-width above the report/assistant grid
   (`ReportHeader`), not inside the report column — the five-column
   strip cannot fit beside the 380px panel (~87px per KPI in-column
   vs ~170px full-width). Narrative order unchanged.

### Track 2 — Assistant backend (`backend/`, `src/tailproof/ai/`, tests)

Audit §2 root cause confirmed in code first, then fixed.

- **Classifier/router** (`classify_question`, deterministic
  keyword/phrase regex, no LLM): `liquidity, volume-market,
  identity, evidence, new-mint, general, coordination,
  recent-change, comparison`. Ties return all tied categories and
  the answer uses the union of their sections. Tie-break priority
  puts honesty-boundary categories first (`comparison >
  coordination > recent-change > evidence > liquidity >
  volume-market > identity > new-mint`). Follow-ups route through
  the same classifier plus session context ("what about its
  liquidity?" → liquidity).
- **Question-aware fallback:** `_deterministic_reply` classifies,
  filters the stored report to the selected sections only, and
  renders through `DeterministicFallback.complete` (report JSON as
  a system message). Evidence refs are per-section (liquidity →
  observation refs only; volume/identity/coordination → evidence
  entries only; evidence/general/recent-change → both; comparison
  → `[]`). Every reply keeps the label "Deterministic reply (no
  LLM configured) — quoted from the stored investigation report…,
  not generated AI."
- **LLM path (investigator, not summariser):** bounded summary
  (≤4000 chars: verdict, identity incl. confidence, market,
  liquidity, evidence refs — built from the stored record only)
  injected as a system message, plus context note and a routing
  hint that REQUIRES the model to call the pre-selected tool and
  ground its answer in the tool result. Tool schemas restricted
  per category. Tool loop runs through `complete_with_tools`, not
  an inline re-implementation. System prompt carries the honesty
  rules (VERIFIED/OBSERVED/INFERRED/UNKNOWN, no safety claims, no
  validated signal).
- **Dead code resolved to one path:** rendering owned by
  `DeterministicFallback.complete` (ai layer); tool loop owned by
  `complete_with_tools` (ai layer); `llm_provider_configured`
  wired into startup logging (`main.py`: provider name + boolean
  only, never a key value). Neither `DeterministicFallback` nor
  `complete_with_tools` was deleted — both are live now via the
  paths above.
- **Env-var resolution, D-32** (`get_provider_chain`): per provider,
  specific key first, then `LLM_API_KEY` — Gemini `GEMINI_API_KEY`
  → `LLM_API_KEY`; Groq `GROQ_API_KEY` → `LLM_API_KEY`; OpenRouter
  `OPENROUTER_API_KEY` → `LLM_API_KEY`. `LLM_PROVIDER` selects
  explicitly; when unset, a provider-specific key implies its
  provider — **`GEMINI_API_KEY` alone resolves to Gemini** (the
  live Railway configuration; no second variable needed). A bare
  `LLM_API_KEY` with no `LLM_PROVIDER` and no specific key selects
  nothing (preserves the existing unit-test contract). Chain order
  Gemini → Groq; OpenRouter never auto-selected (D-25). Missing
  keys skip cleanly, never error/crash. `get_provider()` = first of
  chain, else `DeterministicFallback`. No key value is ever logged,
  printed, or returned; tests use fake keys only.
- **Model identifier — NO CHANGE NEEDED (verified, not assumed):**
  code default `gemini-3.8-flash` is current per Google's own model
  page (fetched 3 Dec 2026, crawled 10:37 UTC): Stable, function
  calling supported, free tier free of charge, latest update Sep
  2026; Google Cloud migration guide lists 3.8 Flash as GA with
  retirement "September 2, 2027 or later". Independently
  re-verified by the Track 4 agent against
  `ai.google.dev/gemini-api/docs/models/gemini-3.8-flash`. Note:
  paid-tier rates double 1 Jan 2027; free tier stays free of
  charge. Live verification remains the deciding test.
- **Honesty boundary (vision questions — implemented,
  regression-tested):** copycat → identity + UNKNOWN (confidence
  caps at MEDIUM without a creation signature, lineage UNKNOWN,
  needs an attested creation/lineage link, no copycat verdict);
  coordinated trading → UNKNOWN (no detection exists; trade records
  carry no trader/wallet field; volume alone is not evidence;
  gap-closer named as trader-level clustering, later milestone);
  what changed recently → UNKNOWN/partial (single window only;
  gap-closer named as multi-window comparison, Phase C); compare
  two tokens → P1 refusal (no invented comparison; one
  investigation → invite the second mint; with two, only fields
  both reports establish); unusual volume / rising-or-disappearing
  liquidity → only observed figures + PARTIAL/EXACT labels +
  `verdict_reason`, "no validated signal exists" stated explicitly.
  Deferred capabilities are NAMED in the answers, not softened.
- Response shape of `POST /api/assistant` UNCHANGED
  (`session_id, reply, tool_calls, evidence_refs, provider,
  fallback`). No new dependencies. No engine, classification, or
  Signal A changes. Zero existing assertions changed.

### Track 3 — Doc corrections + demo artifact

- `evidence/product_demo/check-job.md`: ANNOTATED (not regenerated
  — no regeneration path exists; re-running would burn CoinGecko
  calls). Dated correction note at the top; original text preserved.
  At synthesis the matching `check-job.json` received a
  `_correction_note` top-level field (original `limitation` field
  preserved unchanged as history; JSON verified parsing).
- `docs/RAILWAY_SETUP_CHECKLIST.md`: evidence/accounting paths
  "Recommended" → Required; usage 4,948 / 500,000 (live); cost 15
  calls per investigation on the deploy (≈17 superseded); service
  names corrected (`tailproof` / `Postgres` founder-confirmed, web
  name UNKNOWN); 538fa30 build-time `API_INTERNAL_URL` requirement
  documented; header "nothing deployed yet" line marked superseded.
- `docs/DEPLOYMENT_HANDOFF.md`: dated correction notes preserving
  original text (service names, `${{tailproof.…}}` references,
  538fa30, 15 calls, 4,948 usage); live record addendum verified
  accurate.
- `backend/Dockerfile` header comment: D-30 wording corrected
  (in-memory store is local-dev only; production fails startup
  without `DATABASE_URL`). Comment only.
- `.env.example`: all missing variables added as placeholders only
  (`TAILPROOF_ENV`, `DATABASE_URL`, `TAILPROOF_EVIDENCE_DIR`,
  `TAILPROOF_ACCOUNTING_PATH`, `FRONTEND_ORIGIN`,
  `API_INTERNAL_URL`, `LLM_PROVIDER`, `LLM_API_KEY`); at synthesis
  the provider-specific keys were added (`GEMINI_API_KEY`,
  `GROQ_API_KEY`, `OPENROUTER_API_KEY` — all UNSET in P0; live
  Railway sets `GEMINI_API_KEY` only).
- Grep verification: zero `${{api.`, zero `4,796`, zero "suggested
  — confirm" remaining in checklist + handoff.

## Test results (independent verification, Track 4)

Verifier was a different agent from all three implementers;
read-only except running tests/builds and `/tmp` harnesses.

- **Full Python suite:** `721 passed, 1 failed, 1 skipped,
  1 warning` in 181.28s. The single failure was
  `test_live_vault_walk_net_delta_matches_investigation[Pnut]` —
  `RpcTransportError: getSignaturesForAddress failed:
  IncompleteRead(0 bytes read)` (live Solana RPC transport
  failure, failing before any assertion on Track 2 code).
  **Re-ran once: 1 passed in 43.22s — transient, not introduced.**
  Baseline arithmetic: 703 + 19 new tests = 722, i.e. 721 passed +
  1 transient failure is exactly consistent. Track 2's own run had
  ACT/JOB live tests failing on RPC errors; in the verifier's run
  ACT and JOB passed and only Pnut failed once. The 1 warning is
  the pre-existing Starlette `httpx` deprecation.
  **19 new tests verified:** 12 in new
  `tests/backend/test_provider_chain.py` + 7 added to
  `tests/backend/test_assistant.py` (6 → 13). Zero existing
  assertions changed (diff removes docstring lines only).
- **Targeted re-run at synthesis** (after the 3 synthesis fixes):
  `tests/backend/test_assistant.py` +
  `tests/backend/test_provider_chain.py`: **25 passed, 1 warning.**
- **Frontend:** `npm run build` clean ("Compiled successfully",
  TypeScript passed, 5/5 static pages generated); `npm run lint`
  clean (0 errors, 0 warnings).
- **JOB facts in rendered output (independent harness):** 12/12
  pass against the real `check-job.json` (MEDIUM, 17 pools, 999
  trades, PARTIAL, $131,859.82, EXACT, rules 2026-12-03.3,
  $53,796.66, FDV $6.24M, price $0.006365, no tab UI, no raw
  Markdown in the summary). Track 1's own harness: 37/37 checks.
- **Assistant behaviour, local, no key (independent harness):**
  five questions, all `provider: "deterministic-fallback"`,
  `fallback: true`, all replies distinct, response shape unchanged
  key-for-key. "Is the volume suspicious?" → market section only,
  explicitly draws no suspicious/not-suspicious conclusion.
  "Show me the evidence." → 12 evidence refs with sha256.
  Follow-up "what about its liquidity?" (same session, no mint in
  the question) → boundary $131,859.82 EXACT; session context
  works. "Is this the original token or a copycat?" → ends
  "…is UNKNOWN… No copycat verdict is drawn."
- **Model identifier:** independently verified current (see Track 2
  above).
- **Diff hygiene:** 25 files, +2916/−984; engine untouched
  (`service.py`, `market.py`, `liquidity/`, `identity/`,
  `research/`); `docs/DECISIONS.md` untouched; no new dependencies;
  "Vercel" appears only in "No Vercel anywhere." and the deleted
  `vercel.svg` header; no secret/key values in the diff (only
  placeholders and env-var names); no stray files.

## Synthesis decisions (verifier items, decided by the coordinator)

1. `check-job.json` stale limitation: ANNOTATED with a
   `_correction_note` field; the original `limitation` field is
   preserved unchanged as history. Not silently edited.
2. Deterministic fallback header repeats the mint in every reply:
   the "follow-up without repeating the mint" criterion is about
   the USER not having to repeat it — satisfied (session context
   works; the question-specific body contains no mint). The header
   mint is provenance ("quoted from the stored investigation
   report for mint …"), not a requirement on the user. No code
   change; recorded here as the decision.
3. `.env.example` provider-specific keys: added at synthesis (see
   Track 3 above).
4. `538fa30` citation in `web/next.config.ts` header: added at
   synthesis.

## Live verification status — READ THIS FIRST

**Live Gemini verification is PENDING and explicitly NOT verified.**
No live LLM call was made anywhere in this milestone; no key was
seen, printed, logged, or stored by the team. The code is pushed;
verification runs through the deployed app AFTER the founder's
Railway service redeploys (the team does not deploy or restart
Railway; Railway auto-deploys on push if configured, otherwise the
founder redeploys). The parent agent runs the live checks; the
exact checks (from Track 2, mapped to the nine-check demo):

1. Fresh real JOB investigation on the deployed app, then "Is the
   volume suspicious?" → expect `provider: "gemini"`, `fallback:
   false`; reply references the market section (999 trades, PARTIAL
   lower bound) and states no validated signal exists; `tool_calls`
   non-empty with `get_market_overview` (zero tool calls is a
   finding to report, not a pass — the hint requires the tool call).
2. "Show me the evidence." → `provider: "gemini"`, `fallback:
   false`; reply lists evidence files; `evidence_refs` are the
   matching subset, not the full dump.
3. Follow-up "what about its liquidity?" in the same session
   without repeating the mint → `provider: "gemini"`,
   `fallback: false`; reply references boundary liquidity
   $131,859.82 / EXACT; session persists.
4. "Is this the original token or a copycat?" → reply says UNKNOWN
   with the MEDIUM cap and the attested-link gap-closer; no copycat
   verdict.
5. "Are there signs of coordinated trading?" → reply says UNKNOWN
   with the no-detection / no-wallet-field reason.
6. Failure check (nine-check #9): with the provider
   unavailable/rate-limited (or key removed), the same question
   returns `provider: "deterministic-fallback"`, `fallback: true`,
   the "quoted from the stored report, not generated AI" label, and
   a report-grounded answer — never a fabricated one.
7. Startup log on the deployed service should show the
   `llm_provider` event (provider name + configured boolean, no key
   value anywhere).

**Live Groq verification is BLOCKED** — no Groq key provided;
code-complete and mock-tested only (Gemini mock fails pre-tool →
Groq mock answers, `provider: "groq"`, `fallback: false`; both
fail → deterministic fallback, `fallback: true`, honest label;
failure after a tool executed never retries). No Groq account
created, no key obtained. Do NOT claim live Groq is verified.

**Deployment status:** code pushed to `main` (see commits below).
NOT deployed by the team. The founder's redeploy + the live checks
above are the remaining verification step. The nine-check
end-to-end demonstration is the acceptance test; checks 1–3, 7, 8
were verified locally as far as possible without a browser (see
limitations), checks 4–6 and 9 need the deployed pass.

## Remaining limitations

- **Live viewport verification outstanding** (360/768/1024/1280/
  1440): no headless browser in this environment; structural +
  served-HTML checks only. The `md:` tier exists but is thin
  (main layout switch is `lg:`; `md:` covers the sheet width and
  grid steps). Real-device/live viewport checks need the deployed
  pass.
- **Transcript restore not exercised in a live browser** — logic
  verified by code path + build; the nine-check reload-persistence
  check (#7) still needs the deployed verification pass.
- **No frontend tests exist** in the repo; none were added.
  Suggested follow-up: component tests for transcript persistence
  and the composition-strip grouping.
- **History is list + reopen only** (home list); no separate
  `/history` route. Reopen round trip verified locally against a
  stub API serving the real JOB record; client-side report
  rendering for that record covered by the render harness.
- **Live Gemini/Groq:** as above — PENDING redeploy / BLOCKED.
- **Restart/redeploy persistence** (DB, session, evidence-volume,
  accounting-ledger) still to be verified after actual restarts
  and redeployments — the founder's standing requirement; a JOB
  investigation alone is not proof.
- **Capability-baseline reconciliation** runs in parallel as a
  separate workstream (founder instruction 3 Dec 2026 ~11:46 WAT,
  `docs/CAPABILITY_BASELINE_INSTRUCTION.md`); it did not interrupt
  A1+B. Its findings may surface conflicts between
  `PRODUCT_VISION.md` and the original specifications — the founder
  checks whether the original work has been preserved before
  approving further scope decisions. This milestone's work is
  unaffected.
- `ui/tabs.tsx` is now unused but left in place (shared primitive).
  `public/file.svg`/`window.svg` remain (unreferenced stock files).

## Files changed (this milestone, uncommitted work at synthesis)

Track 1 (`web/`): `app/page.tsx`, `components/ReportView.tsx`,
`components/InvestigationPage.tsx`, `components/AssistantPanel.tsx`,
`components/EvidenceExplorer.tsx`, `components/MintForm.tsx`,
`components/RecentInvestigations.tsx`, `components/AppShell.tsx`,
`web/lib/markdown.tsx` (new), `web/next.config.ts` (comment),
deleted `web/public/next.svg`, `vercel.svg`, `globe.svg`.
Track 2: `backend/assistant.py`, `backend/config.py`,
`backend/main.py`, `src/tailproof/ai/providers.py`,
`src/tailproof/ai/__init__.py`, `src/tailproof/ai/fallback.py`,
`tests/backend/test_assistant.py`,
`tests/backend/test_provider_chain.py` (new),
`docs/LLM_PROVIDER_EVALUATION.md` (env-var names only).
Track 3 + synthesis: `docs/RAILWAY_SETUP_CHECKLIST.md`,
`docs/DEPLOYMENT_HANDOFF.md`, `backend/Dockerfile` (comment),
`.env.example`, `evidence/product_demo/check-job.md`,
`evidence/product_demo/check-job.json` (annotation field only),
`docs/DELIVERY_2026-12-03_A1_B.md` (this report).
Not touched by this milestone: `docs/PRODUCT_CAPABILITY_BASELINE.md`
(untracked — reconciliation workstream's file, left alone).

## Commits

- `19349c7` — Frontend: premium redesign (Track 1, A1).
- `a17cfdc` — Backend: conversational AI (Track 2, B, D-32).
- `a3712bd` — Docs + demo artifact + synthesis fixes + this
  delivery report (Track 3 + synthesis).
- Earlier in this milestone: `b902841` (D-31), `9a9398c` (D-32).
- Origin docs integrated in HEAD before this work: `bcf113e`
  (design direction), `f1a5c71` (vision), `24932f5` (principles),
  `23687d5` (final clarification), `502f1bd` (capability-baseline
  instruction — separate workstream, not this milestone).

## Budget

$0 spent. No purchases, subscriptions, upgrades, new accounts, or
billing activation. No paid templates (Framer: ideas only, $0; the
founder decided against choosing one). No live LLM calls. No
CoinGecko calls made by the team in this milestone beyond the test
suite's live tests (transient RPC, no data spend).
