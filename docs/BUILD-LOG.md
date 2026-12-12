# Tailproof — build log

Moved from the README on 12 Dec 2026 so the README stays readable. Content preserved; dated figures keep their dates and builds.

## README header history (pre-restructure)

# Tailproof

Paste a Solana token mint. Tailproof checks it and shows, in plain
words first: what it found, what it still cannot see, and what to do
next. No fake "safe" or "scam" tag, and no safety score.

Beginner view (the default) leads with that gist. Professional view
opens the full evidence, classifications, figures and methodology.
Both views use the same evidence and the same conclusion. The
Beginner / Professional choice is product-wide — it applies across
the app's pages, not only the report — and can be switched at any
time from the bar above the content or in Settings.

**First open:** a new visitor is met by a short welcome that types
out what Tailproof does and what it cannot see, asks their name,
lets them choose Beginner (recommended) or Professional, and then
offers a six-step guided tour over the real interface (paste a token
address; read the conclusion gist first; blind spots shown, never
hidden; check the evidence yourself; keep watching after the check;
switch Beginner / Professional). Every step can be skipped — "Skip —
take me straight in" is always there — and no account is needed to
investigate.

**Live app / demo:** https://accomplished-optimism-production-d09a7522.up.railway.app
(judge path: https://accomplished-optimism-production-d09a7522.up.railway.app/judge)

**API:** https://tailproof-production.up.railway.app (`/health` reports the deployed commit)

**Repo:** public — https://github.com/agbajeabdulsobur2024-hue/tailproof, branch `main`.

**Demo video:** ≤3 minutes, public: https://www.youtube.com/watch?v=cK4C4aK0uEc (recorded and published 12 Dec 2026; the line below is preserved header history, superseded)
(Long Tail deadline 15 Dec 2026, 23:59 UTC). Recording script: `web/DEMO_SCRIPT.md`.

**Current build on `main`:** `55ce569` (11 Dec 2026; live `/health` reported `55ce569`, status ok, store postgres, worker healthy, 11 Dec 2026 ~23:57 WAT; PR #52 first-open onboarding — typing welcome, name, Beginner/Professional choice, six-step tour). This README refresh itself lands on top of `55ce569`; `/health` names the exact deployed commit at any moment. Landed since
`8ade577b` (10 Dec 2026; Phase 2 readability lanes R7, R4, F3, F4, R2,
R5 merged and live on that build — R5 deployment `2922464c`
live-verified): PR #19 (README header to `8ade577b`), PR #20 (R1
evidence-governed risk-conclusion model), PR #21 (README "What's
next"), PR #22 (R2 relationship-map mobile readability), PR #23 (R4
conclusion / liquidity-lock contradiction fix), PR #18 (R3 demo-record
pointer swap to `7d9b7560…`), PR #24 (R1 serve-time re-derivation of
pre-R1 stored conclusions), PR #25 (R2 relationship-map hub-and-spoke
redesign), PR #26 (stale lib-test expectations updated to the
landed R1/R4 wording), PR #27 (stale demo/seeded copies fixed),
PR #28 (R1 validation limits kept visible; README header refreshed
to `5c423a1`), PR #29 (README header refreshed to `2d8628d`;
fallback example question fixed), PR #30 (R6 conclusion revision
on new evidence, history preserved), PR #31 (R5 presentation gaps
— compare hydration, AgentStrip task wording, monitoring price
precision), PR #32 (persistence/accounting — per-run CoinGecko
counter, labelled `/health` usage, failure-survival evidence),
PR #33 (relationship-map bubble clusters; recorded lock state in
the bubble, accurate cluster captions), PR #34 (Ko-Rema price
verification — spot vs execution price pairs in the §11
disagreement module; since rendered on a fresh record with a
genuine material disagreement, residual about 120 bps),
PR #35 (Ko-Rema executable liquidity — coverage 1 of 27 pools,
token-wide liquidity UNKNOWN, aggregation gate not passed),
PR #36 (relationship-map hub intro copy fix), PR #37 (README
refresh), PR #38 (adversarial investigation — deterministic
challenges to its own conclusion before serving; survival never
means safe), PR #39 (manipulation-cost report section, measured
pool only; token-wide cost UNKNOWN behind the 80% coverage gate),
PR #40 (CoinGecko-key-absent degradation fix — health answers
promptly reporting the key not configured, monitor worker
survives health timeouts), PR #41 (vault-concentration ruling —
labelled pool vaults excluded from the top-10 concentration
figure; non-SOL-quote pool-vault labelling fixed), PR #42
(interactive Bubblemaps-style bubble clusters — clickable bubbles
with detail, no invented holder links) and PR #43 (vault
serve-text correction — served report text consistent with the
corrected conclusion), PR #44 (README header to `90fcc1e`,
validation passage, criterion 10, acceptance totals), PR #45
(monitoring signed-in session sent to the monitoring API;
footer/settings sign-in state kept current) and PR #46
(monitoring create reconciled instead of a false failure), PR #47
(README Long Tail judge-first refresh) and PR #48 (large-token
timeout fix — heuristic budget scaling; live mSOL proof completed
in 187.2 s with partial coverage disclosed, see Validation limits),
PR #49 (README large-token proof), PR #50 (plain-language gist —
Beginner gist first, Beginner/Professional toggle), PR #51
(Beginner/Professional presentation mode product-wide) and PR #52
(first-open onboarding: typing welcome, name, mode choice, six-step
guided tour).
Signed-in monitoring was proven live 11 Dec 2026, 18:09–18:11 WAT.
This header names the build current when it
was written; it does not claim live verification of `55ce569` beyond the `/health` read above and the mSOL proof at `cc587ad` —
the verification figures below keep their own builds and dates (plan-copy fix 4/4 PASS
on `c608984`, panel-freeze fix 7 PASS / 0 FAIL / 0 INCONCLUSIVE on
`b6bfdbc`, objective/stale 7 PASS / 0 PARTIAL / 0 FAIL on `e97e9be` —
static checks only; the typed-objective live run is still owed).
Dated status and verification figures below are as of 6 Dec 2026 at
`8554a5b` unless a later date is stated.

**Demo record (10 Dec 2026, R3 pointer swap; D2):** the demo JOB record — a genuine investigation, not a seeded replay — is now investigation `7d9b7560e66d43beaeb0bc0062ca3cdb`, generated 2026-12-10T18:28:00Z (live build `ac86f39e`; 47.5 s, 68 CoinGecko calls). It carries the fields the retired record predates: 18 risk facts (§10), 4 next steps (§9), 5 disagreements (§11), 9/9 resolved citations, a complete first-24h window (16,910 trades / $903,181.48), 27 pools with 1 measured, holder census 2,858, and an identified creator. The 3 Dec 2026 record `aa440eb7c9ec487884b20011717af3f9` is retired as the demo and retained for audit history — in Postgres, and as the frozen file `evidence/judge/job-fixture-aa440eb7-2026-12-03.json`. Figures below that name a 3 Dec date stay true as 3 Dec history.

**Track:** AI Agents — CoinGecko × Superteam Long Tail hackathon.

**Status (6 Dec 2026):** Stage 1 investigation engine shipped and live-verified;
workstreams WS1–WS6 all merged to `main` (see "What was built"), the WS7
gaps (46, 52, 65) and frontend audit fixes are merged too, G55 (shared
monitoring worker + unified identity) is **merged** (`8d8085a`) and
deployed, the AI-layer Stage 2 + autonomous-agent gaps are merged
(`316ed92`), and the D-A4 mint-less-follow-up fix (`9653283`), the D-A6
"What about X" guard (`a59559d`), the Groq 413 prompt-budget fix
(`22c1b44`) and the live-test-subset-isolation cleanup merge (`8554a5b`)
are all on `main`. The proper frontend rework is merged (`600d688`,
6 Dec 2026) and deployed, and the Precision spec rework is merged
(`d0cde4a`) and deployed — the deployed app serves the current
frontend.

**Since 6 Dec 2026 (on `main` as of `8ade577b`, 10 Dec 2026):**
landing polish and its caveats fix; deterministic fast-path for forced
planner steps (panel lag); market-overview data-path fix; P0
web-to-agent entry; evaluator P0 fix; pump.fun create/create_v2
decoder; transfer trace; owner scan (DAS census + vault-owner scan);
holder census via Helius DAS; census-cache DEFECT-1 fix; deployer /
creator fact; budget-await exclusion; GeckoTerminal hourly OHLCV for
PumpSwap pools; combined 10-branch frontend merge (`5310da3`):
design rules, history timestamps, landing hero proof, at-a-glance
strip, plan panel, follow-up latency, replanning, submission README,
judge path, executability tiers; insight mount-wiring and CoinGecko
badge (`c803f87`): freshness labels, source disagreement §H, time
dimension, “Powered by CoinGecko” badge; lanes 2 + 5 (`0dc99a3`):
UNKNOWN-first-class panel, LLM number validator, raw-payload
citations; lane 8 + D-19A (`e9aeaf5`): underused-evidence §10 facts,
candidate discovery (75 candidates; no originality verdict); Groq error-detail logging (`b04ba62`); 584 retrieval fix — trace and summary carry the walk counts (`d5d1908`); panel-freeze fix (`b6bfdbc`): panel Stage line follows the live investigation status; plan-copy fix (`c608984`): Plan step wording no longer reads as a live running status. These
are merged on `main`; end-to-end live re-verification for this README
passed 5 PASS / 0 PARTIAL / 0 FAIL on `0dc99a3` and 4 PASS / 1 PARTIAL
/ 0 FAIL on `e9aeaf5` (9 Dec 2026; the single partial is the seeded
record predating §10, so it carries 0 facts), and 7 PASS / 0 PARTIAL
/ 0 FAIL on `e97e9be` (9 Dec 2026; static checks only); Groq error-detail logging (`b04ba62`) 2 PASS / 0 FAIL / 2 AWAITING at verify time (end-to-end capture since proven by natural 429s); 584 retrieval fix (`d5d1908`) 2 PASS / 0 FAIL / 3 OWED-on-budget, rows fix proven end to end in the re-run; panel-freeze fix (`b6bfdbc`) 7 PASS / 0 FAIL / 0 INCONCLUSIVE and plan-copy fix (`c608984`) 4/4 PASS (9 Dec 2026); Phase 2 readability (10 Dec 2026): R7 validator-guided retry on figure mismatches (`333cae9`); R4 liquidity-lock status + holder-census gap probe (`eb95285`); F3 LaunchLab follow-through (`1abfe34`); F4 investigation-to-task link + objective persistence (`2f34d16`); R2 visual relationship map + cross-investigation timeline (`eba04b3`); R5 conclusion-led presentation across Telegram, compare, monitoring, judge, settings, evidence (`8ade577`).

No safety score, no trading, no signal. Signal A is UNVALIDATED; the
experiment verdict is INCONCLUSIVE — see `docs/RESEARCH_STATUS.md`.

Market data in this product is powered by CoinGecko.
Powered by CoinGecko (https://www.coingecko.com).

## What was built from 1 Dec onwards

The repository was created 2 Dec 2026 (first commit `32eb61e`); 289 commits
to 6 Dec 2026 (HEAD `8554a5b`). Research predating 1 Dec 2026 lives frozen in `research/`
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
  G56–G60 passing; suite green, 1,427 passed, 1,439 with the
  live-Postgres flag). G55 (shared monitoring worker + unified
  web/Telegram identity) merged 6 Dec 2026 (`8d8085a`, parents
  `75509dd` + `9be20c3`) and deployed — see "6 Dec 2026" below; the
  "G55 explicitly PARTIAL" wording in earlier revisions of this file
  is superseded.
  WS7 gaps 46 (degraded-mode investigations on Solana evidence when
  CoinGecko is blocked), 52 (per-request CoinGecko accounting) and 65
  (deployment version on `/health`) merged, all PASS (merges `b64236d`,
  `48470ac`, `494fe03`); frontend audit fixes merged (360px
  mobile-overflow fix, task-detail crash fix; merge `4b56f73`).
  Suite on merged `main`: 1,515 passed standard, 1,527 with the
  live-Postgres flag (at `cb4964c`; 1,659 / 1,673 at `8554a5b` — see
  "Verification status").

- **6 Dec 2026:** G55 merged (`8d8085a`) and deployed — one shared
  monitoring worker (`python -m backend.monitor_worker`, G55-A) and
  unified web/Telegram identity over Auth0 (G55-B); OIDC trailing-slash
  issuer fix (F4) merged; O2 live re-run PASSED (browser login,
  callback fail-closed, `/api/auth/me` anonymous). Full web login is
  still BLOCKED (F3 — no OIDC client secret on the deployed backend;
  founder-held). AI-layer Stage 2 + autonomous-agent gaps G1–G6 merged
  (`316ed92`); WS7 worker/scheduler health reporting merged
  (`165908a`); D-A4 mint-less-follow-up fix merged (`9653283`);
  A–M acceptance defects D-A1/D-A3 merged (`55254be`); D-A6 "What about
  X" guard merged (`a59559d`); Groq 413 prompt-budget fix merged
  (`22c1b44`); live-test-subset-isolation cleanup merge (`8554a5b`).
  Acceptance run 3 (6 Dec ~09:31 WAT) proved the autonomous loop end
  to end on the deployed app (see "Live verification" above); the Groq
  follow-up path was re-proven live the same day. Frontend integration
  closure (6 Dec ~13:31 WAT): the proper frontend
  (`feat/proper-frontend`, `979eafa`) correctly consumes the proof
  backend for every exercisable capability — 13 of 14 mismatches fixed
  and independently verified, proxy-timeout defect D-INT-1 fixed and
  proven in production mode — but the branch is NOT merged, NOT
  deployed, NOT pushed, and acceptance is NOT YET granted (live-browser
  check, M-01 product decision, F3, gated tasks/subscriptions lifecycle,
  D-INT-2/3/4, M-13 docs, and a real investigation through the frontend
  build are all still outstanding).

- **7 Dec 2026:** Public API enabled on the deployment (founder approval; `TAILPROOF_PUBLIC_API_ENABLED=1`, `TAILPROOF_API_KEYS` set; live `/health`: `public_api_enabled: true`, `keys_configured: 1`, `oidc_configured: true`, deployed SHA `409caf8`). Full web login deployed (F3 closed — OIDC client secret set and proven; sign-in verified live twice). Monitor worker deployed and running (live `/health`: `worker.status: healthy`, `tick_count: 502`); live subscription observation proven (baseline + worker-run, 7 Dec). External-key PAPI tests PASS (invalid key 401; full task/subscription lifecycle). Telegram `/investigate` run live (6 Dec 22:47 WAT). Proper frontend merged (`600d688`) and deployed, spec rework also merged (`d0cde4a`) and deployed; the deployed app serves the current frontend. A real investigation through the frontend build ran live 6 Dec 2026 (JOB, investigation `af7b9525fb434d489f5137c180ee1427`). Settings copy corrected (sign-in/session storage; the "no account" wording is superseded).

- **8–11 Dec 2026:** readability lanes (conclusion-led presentation,
  relationship map, validator-guided retry, LaunchLab follow-through);
  R1 evidence-governed risk-conclusion model (PR #20) with serve-time
  re-derivation (PR #24) and conclusion revision on new evidence (R6,
  PR #30, fired live 11 Dec); demo-record pointer swap to the genuine
  10 Dec JOB investigation `7d9b7560…` (PR #18); Ko-Rema price
  verification (PR #34 — §11 rendered on a fresh record with a genuine
  material disagreement, residual about +119.82 bps) and executable
  liquidity (PR #35 — coverage 1 of 27 pools, token-wide UNKNOWN behind
  the 80% aggregation gate); adversarial investigation (PR #38 —
  deterministic challenges to its own conclusion, a genuine
  did_not_survive on the fresh record; survival never means safe);
  manipulation-cost report (PR #39 — measured pool only, coverage
  1 of 27, token-wide cost UNKNOWN; low cost is economic vulnerability,
  not proof manipulation occurred); vault-concentration ruling
  (PR #41 — labelled pool vaults excluded from the top-10 figure,
  still labelled and visible) and serve-text correction (PR #43);
  interactive Bubblemaps-style bubble clusters (PR #42); monitoring
  signed-in fixes (PRs #45–#46, proven live 11 Dec 18:09–18:11 WAT).
  R1 validation: rows 1, 2 and 5 exercised on genuine fresh
  investigations (row 2 twice, both Elevated risk); rows 3, 4, 6 and 7
  remain unvalidated, disclosed in "What's next" below. Acceptance:
  11 DONE / 3 PARTIAL (criteria 9, 11, 14) / 0 NOT DONE, 11 Dec 2026.
  Plain-language Beginner gist with Beginner/Professional toggle
  (PR #50), Beginner/Professional presentation mode product-wide
  (PR #51), and first-open onboarding — typing welcome, name, mode
  choice, six-step guided tour (PR #52, merged `55ce569` and live
  11 Dec 2026) — all built in the same 1–11 Dec window.

## In progress — not yet shipped

The following work is not in the deployed app and is not described
as shipped anywhere above.

- **G55 — shared monitoring worker + unified identity: MERGED and
  DEPLOYED (`8d8085a`, 6 Dec 2026).** The shared monitoring worker
  (G55-A, `python -m backend.monitor_worker`) and unified web/Telegram
  identity (G55-B, Auth0 tenant `tailproof.eu.auth0.com`, EU) are on
  `main` and deployed. The O2 live re-run PASSED 6 Dec ~01:10 WAT
  (browser login, callback fail-closed, `/api/auth/me` anonymous).
  What is still outstanding: the `/link` round-trip has never run (O3).
  Resolved since: the monitor worker process is deployed and running
  (live `/health` 7 Dec: `worker.status: healthy`, `tick_count: 502`);
  full web login is deployed (F3 closed 6 Dec — OIDC client secret set
  and proven; sign-in verified live twice).
- **WS7 evaluation and production verification:** gaps 46, 52 and 65 are
  merged and PASS (see "What was built"). The public API
  and MCP stayed closed until the authentication mechanism, tenant
  boundaries and authorisation tests were implemented and verified
  (founder decision 6, 4 Dec 2026). That condition is now met: the
  public API is enabled on the deployment (live `/health` 7 Dec:
  `public_api_enabled: true`, `keys_configured: 1`, `oidc_configured:
  true`); the tasks/subscriptions lifecycle is proven live
  (external-key PAPI tests PASS, 7 Dec). MCP is not exposed.
- **Backend items formerly listed as open — RESOLVED (implemented and
  deployed, master-closure merge `5ca9541`, 6 Dec 2026):** D-INT-3
  (fallback generic dump for out-of-scope questions), D-INT-4
  (`tool_calls: []` recording gap), D-V-1/D-V-2, D-WS5V-1/D-WS5V-2,
  the step-B mistargeted call, and populating `solana_mint` in the
  report record. M-10 residual (session created on a bare probe):
  backend in `5ca9541`; the frontend one-liner merged separately as
  `921d1c8` (6 Dec 2026). `solana_pools` is populated on the normal path by the GeckoTerminal
  cross-check (Route 3, 7 Dec 2026 — each entry `source:
  "geckoterminal"`, no vault fields); in degraded mode it still
  carries RPC-discovered pool facts. **Decided 6 Dec ~16:32 WAT:** M-01
  ("Explain the differences" — build the both-reports seam; implementation per C1). D-INT-2 async turns shipped and deployed (`5ca9541`); live re-proof on the current build owed. **Open, needs a founder action:**
  Telegram D6 (`/setcommands` still owed; menu state as of 6 Dec: start, help, investigate, compare, evidence), the `/link` round-trip, deliberate step-M provider-failure induction, the demo video (after acceptance). D1 (double-reply on `/start`) is fixed and merged; live re-verification on the current build is owed if the submission claims it. **Resolved 6–7 Dec:** public-API enablement (enabled
  on the deployment, 7 Dec), monitor-worker deployment (deployed and
  running, 6 Dec), F3 client secret (set and proven, closed 6 Dec),
  live `/investigate` (ran live 6 Dec 22:47 WAT).

## What's next

Tailproof already investigates what a token is, where it trades, and what the evidence does and does not support. The next work follows from a capability audit conducted on 10 December 2026, which examined what the investigation still cannot answer. Some of this work has since been implemented and verified; the remaining capabilities are not yet built.

- The approved risk-conclusion model (R1) has landed. The methodology and implementation passed independent verification, and the change has been merged, deployed and live-verified (PR #20, with serve-time re-derivation of pre-R1 stored conclusions in PR #24; V4 fully re-passed on 11 Dec 2026). It enables Tailproof to draw an evidence-governed assessment — Inconclusive, Caution advised, Elevated risk, High risk, or No major risks identified within the checks completed — with the direction of the evidence shown separately. There is no safety score. The assessment must not be confused with the investigation's existing evidence-sufficiency verdict.
  - Validation limits, kept visible: decision rows 1, 2 and 5 have been exercised on genuine fresh investigations (row 2 twice, 11 Dec 2026, both Elevated risk as the table prescribes). Rows 3, 4, 6 and 7 remain unvalidated: row 3's candidates timed out, row 4 requires reassuring checks to be absent while a Significant finding completes, row 6 still cannot pass while the deployer's share is unknown and pool coverage is 1 of 27, and every completed Inconclusive record fell in row 5 rather than row 7. Five large/older tokens timed out at 600 s with no report during the validation exercise. That limitation is now addressed by heuristic budget scaling (PR #48, merged `cc587ad`, live 11 Dec 2026): shared pool-creation page budget, a soft time budget that scales stage budgets down for large tokens, tail reserves, and conditional partial-coverage disclosure — a heuristic, not a hard bound (transport retries can still overshoot). Live proof, 11 Dec 2026 ~20:34–20:37 WAT: mSOL, which previously timed out at 600 s with no report, completed in 187.2 s (investigation `67854da09c3c4f408bc0fa7e1ee406cd`, 36 CoinGecko calls) with partial coverage disclosed in the record — pool-creations budget reduced from 400 to 275 pages by the time budget, 289 pools discovered and 0 measured, assessment Elevated risk beside an INSUFFICIENT EVIDENCE verdict, confidence limited. One token proven; other large tokens are not thereby proven, and partial coverage on large tokens remains a disclosed limitation, not a hidden one. Labelled pool vaults are excluded from the top-10 concentration figure (founder ruling, 11 Dec 2026): a pool vault holds other people's liquidity, not supply under one holder's control; vaults stay labelled and visible in the census. CASH serves High risk beside INSUFFICIENT EVIDENCE; there is no verdict gate. FIGHT and QEPE serve Inconclusive (`not_established`, `limited`).

- Revising conclusions when evidence changes (R6) has landed (PR #30). A follow-up investigation that materially changes the evidence triggers reassessment and revision of the stored conclusion. Previous conclusions and their reasoning remain traceable; the current conclusion reflects the latest accepted evidence. It has fired live (11 Dec 2026: record `4e2ff424980e4913bd269e5252cdcae8` carries a `conclusion_revision` against `419643d23a6e4b0da72b9cbd3b9839e6`, the prior record is annotated superseded, and its stored conclusion is preserved).

- Executable Liquidity & Exit Intelligence has landed in part (PR #35): landed and live-verified on stored records, with coverage 1 of 27 pools, token-wide liquidity UNKNOWN, aggregation gate not passed, and real-record (fresh-investigation) validation not yet achieved. The exit evidence still covers one measured pool. The next capability will investigate what a sale could actually realise at realistic quantities across pools, how much can be sold before the price moves, and whether available liquidity supports the apparent valuation — comparing reported value against executable value.

- Market Manipulation & Resilience Intelligence has landed in part (PR #39): a manipulation-cost report section estimates the cost to move the measured pool's price by the approved 10% material threshold (5% scenario also shown), from Jupiter-tier interpolation and impact-adjusted residuals, with coverage stated before any figure. Coverage is 1 of 27 pools, token-wide cost is UNKNOWN behind the 80% aggregation gate, and a low estimated cost indicates economic vulnerability, not proof that manipulation has occurred.

- Adversarial Evidence Investigation has landed (PR #38): a deterministic pass tries to disprove the conclusion before serving — lock, concentration, price residuals, executable-depth coverage, source agreement, assessment versus material unknowns — and names every open challenge. Survival never means safe. Price verification (PR #34) has since rendered on a fresh record with a genuine material disagreement (residual about 120 bps), and the adversarial pass genuinely failed two challenges on that record.

Threading through all of this is evidence-governed autonomous investigation. The agent decides what to investigate next, but deterministic systems retain authority over what the evidence establishes and what Tailproof is permitted to conclude.

Acceptance status (11 Dec 2026): 11 DONE / 3 PARTIAL (criteria 9, 11, 14) / 0 NOT DONE against the founder's 14-point acceptance list. Criteria 9 and 11 remain PARTIAL with cross-tenant and external-key production tests disclosed as unrun (Railway free tier provides no API key; a second test account was skipped by founder decision). Criterion 14 remains PARTIAL pending independent fresh-reader verification.

## Demo video

Demo video (2:54, public): https://www.youtube.com/watch?v=cK4C4aK0uEc
— recorded and published 12 Dec 2026, ahead of the 15 Dec 2026, 23:59 UTC
deadline. Recording script: `web/DEMO_SCRIPT.md`. Screenshots are in the
README (four-screen submission set) and PRODUCT-DETAIL.md (supplementary
evidence screens).

