# Tailproof — First Product Milestone: Delivery Report

*Stage 1 core intelligence foundation: a working investigation workflow
(mint → identity → pools → market data → on-chain evidence → report).
3 Dec 2026 ~09:10 WAT. $0 spent. No Scout code touched. No backtest, no
extraction. Signal A UNVALIDATED; experiment verdict INCONCLUSIVE.*

## 0. What this milestone is

The first usable Tailproof product workflow: a user submits a Solana token
mint address and receives a structured, evidence-backed investigation
report explaining what Tailproof can establish, what the evidence
suggests, and what remains unknown. It is a read-only vertical slice.
It is NOT a validated risk score, NOT a Signal A warning, and NOT the
full product vision — that vision is now recorded in
`docs/PRODUCT_BLUEPRINT.md` (founder-authored, received 3 Dec 2026
~08:43 WAT) and the locked stack in
`docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md` (received 3 Dec 2026 ~08:56
WAT). The §14 implementation assessment for the brief is
`docs/IMPLEMENTATION_ASSESSMENT.md`.

## 1. What already existed and was reused

- **CoinGecko client** (`src/tailproof/providers/coingecko/`): ISO-only
  `trades/range`, `get_pool`, cursor pagination with no silent truncation,
  rate pacing, retry + backoff, persisted accounting vs 500,000/mo.
- **Route C** (`liquidity/route_c.py`): `identify_vaults`,
  `measure_boundary_liquidity`, `value_vaults`, `save_evidence`.
- **Classifications v2026-12-03.3** (`liquidity/classifications.py`),
  **discriminator-first event classifier** (`liquidity/events.py`),
  **D-19 eligibility gate** (`experiments/eligibility.py`),
  **EvidenceStore** (write-once, sha256, manifest).
- **Identity lineage** (`identity/lineage.py`): `TokenRecord`,
  `assess_confidence`, `require_resolved`, `downstream_outcome`.
- **Solana RPC client** (`providers/solana_rpc/`): `getTransaction`,
  `getSignaturesForAddress`, ALT-aware account resolution.
- **CLI pattern** from `scripts/route_c_measure.py` (argparse, stdlib only).
- **Evidence:** the 15 validated pools' records
  (`evidence/route_c_accuracy_20261202/`,
  `evidence/route_c_validation_20261203/`).

## 2. What was implemented

- **`src/tailproof/service.py::check_mint()`** — the shared intelligence
  engine (blueprint §5): the whole pipeline as reusable service
  functions with an optional `progress` callback. The CLI is a thin
  caller; web / Telegram / API / MCP call this same service later.
- **`src/tailproof/providers/coingecko/client.py`** — new `get_token(mint)`
  (name/symbol/decimals/`launchpad_details`) and `get_token_pools(mint)`
  (20/page, no `meta`; short final page ends pagination; full page at
  `max_pages` raises `TruncatedError`, never silent truncation; base/quote
  split via relationships).
- **`src/tailproof/identity/resolve.py`** — `resolve_token()`,
  `DiscoveredPool`, `TokenResolution`, `program_label()`,
  `is_measurable_candidate()`. Base-side filter; Raydium dex labelled
  "AMM version NOT ESTABLISHED" (dex id does not distinguish V4/CPMM/CLMM
  — program proven only from the swap instruction); LaunchLab lineage
  always UNKNOWN; CoinGecko-only record caps at MEDIUM. Pools sorted by
  creation time (None last) for deterministic reports (synthesis fix).
- **`src/tailproof/market.py`** — `summarize_pool_market()`: windowed
  volume/trades via `trades_range()` (page-capped → PARTIAL lower bound),
  current price/FDV via `get_pool()` labelled CURRENT, `reserve_in_usd`
  with the unreliability warning, OHLCV "not available". Missing data
  stays `None`, never zero. Fixed live: `trades/range` rejects
  second-precision `to` with HTTP 400 — widened to ceiling-minute at the
  adapter boundary, filtered client-side to ≤ T.
- **`src/tailproof/liquidity/walk.py`** — `walk_pool_vaults()`: pages
  `getSignaturesForAddress` per vault (walk-level retries, `before` =
  post-T anchor / `until` = boundary, extra-page probe for exhaustion),
  saves pages via `EvidenceStore`, classifies each in-window tx with
  `events.py`, records `walk_complete` / `deposit_detection_verified` /
  `boundary_verified_onchain_last`. Incomplete walks set
  `intervening_check_partial=True` (APPROXIMATE, never EXACT). Fixed:
  same-second successor invisible to the walk (strict `blockTime >`
  filter hid a vault tx in the boundary's own second) — lower bound now
  inclusive, justified by `until` exclusivity.
- **D-18 wiring** (`liquidity/route_c.py`): `measure_boundary_liquidity()`
  now builds a `BoundaryTrade` (trade prices + timestamp + RPC
  slot/block-time) and stamps it via `attach_boundary_trade()`; missing /
  non-integer slot logs a warning and leaves the measurement unstamped
  (the gate refuses it). Synthesis fix: the stamped record is now
  actually validated through `BoundaryTrade.from_dict` round-trip before
  leaving (the comment previously claimed a validation that
  `attach_boundary_trade` does not perform on instances).
- **`src/tailproof/report.py`** — `build_report()`: all 8 sections
  (identity, pool overview, market activity, liquidity observations,
  on-chain evidence, findings, unknowns & limitations, evidence
  references). Verdict ONLY `INSUFFICIENT EVIDENCE` or a plain-language
  summary; no numeric score, no Signal A outcome, no risk tier. Findings
  VERIFIED / OBSERVED / INFERRED / UNKNOWN with evidence refs. Jupiter
  link-out only, never a swap. Synthesis fixes (D-24): LOW identity now
  yields INSUFFICIENT EVIDENCE (was: plain-language summary possible);
  the Jupiter link is shown only when the verdict is the plain-language
  summary (the module docstring already said "never on
  insufficient/unresolved identity" and the code did not honour it).
- **`scripts/tailproof_check.py <mint> [--pool] [--out-dir]`** — thin CLI;
  exit 0 = report written, 2 = could not run / bad input (no report for
  an invalid mint). Reports stored write-once (Markdown + JSON) in
  `evidence/checks/`.
- **Service-layer limitation fix** (coordinator's own JOB demo): once the
  classifier judges a measurement EXACT, the observation's limitation
  states the intervening walk was performed and found no vault-affecting
  event — the bare Route C note ("that check has not been done") is true
  of the measurement alone but false of a checked EXACT measurement.

## 3. Architecture and data flow

```
mint ──▶ resolve_token (CoinGecko get_token + get_token_pools)
   ──▶ select earliest-created D-19 candidate (or --pool)
   ──▶ summarize_pool_market (trades_range volume + get_pool CURRENT)
   ──▶ measure_boundary_liquidity (Route C at T, D-18 Trade stamped)
   ──▶ _find_post_t_anchor (first post-T trade)
   ──▶ walk_pool_vaults (vault walk over (boundary, T])
   ──▶ attach_classification (rules v2026-12-03.3)
   ──▶ build_report (8 sections, verdict rule D-24)
   ──▶ EvidenceStore (Markdown + JSON, write-once, sha256)
```

One shared engine (`service.check_mint`), thin interfaces on top.
Provider specifics are normalised at the adapter boundary
(`TokenPool` / `DiscoveredPool` / `MarketSummary`); the report sees only
normalised objects. No LLM in this milestone; deterministic intelligence
works without one. No web server, no Telegram/MCP/API, no database yet —
those are the P0 web build governed by the deployment brief and the §14
assessment.

## 4. Files created or modified

Created: `src/tailproof/service.py`, `src/tailproof/market.py`,
`src/tailproof/report.py`, `src/tailproof/identity/resolve.py`,
`src/tailproof/liquidity/walk.py`, `scripts/tailproof_check.py`,
`docs/PRODUCT_BLUEPRINT.md` (founder's document, saved verbatim — not
edited), `docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md` (founder's document,
saved verbatim — not edited), `docs/IMPLEMENTATION_ASSESSMENT.md`,
`docs/DELIVERY_2026-12-03_PRODUCT.md` (this file),
`evidence/checks/` (write-once check reports + walk pages + boundary
trades), `evidence/product_demo/` (demo copies),
`tests/unit/test_product_{workflow,gate_behaviour,track_a_components,walk,report,service_layer,cli_contract}.py`,
`tests/integration/test_product_workflow_evidence.py`.

Modified: `src/tailproof/providers/coingecko/client.py`
(`get_token`/`get_token_pools`), `src/tailproof/liquidity/route_c.py`
(D-18 stamping + round-trip validation), `src/tailproof/report.py`
(D-24 verdict/link rules), `src/tailproof/identity/resolve.py`
(unknown-quote wording, docstring, pool sort),
`src/tailproof/service.py` (limitation supersession),
`tests/unit/test_product_{report,service_layer}.py` (3 synthesis tests),
`AGENTS.md` (D-23 scope supersession), `docs/DECISIONS.md` (D-23, D-24),
`docs/ARCHITECTURE.md`, `docs/RESEARCH_STATUS.md`,
`research/PROVENANCE.md` (§8), `README.md` + `DELIVERY.md` (stale
repo-not-created lines corrected).

## 5. API endpoints / application entry points

- **CLI:** `python scripts/tailproof_check.py <mint> [--pool <pool>] [--out-dir DIR]`
  (run from the repo root with the repo `.venv`). Exit 0 = report written;
  2 = could not run / bad input.
- **Service (the shared engine):** `tailproof.service.check_mint(mint,
  coingecko=..., rpc=..., store=..., progress=...)` — the function every
  future interface (web, Telegram, API, MCP) must call.
- No HTTP API yet — that is the P0 web build (FastAPI), per the
  deployment brief and §14 assessment.

## 6. How to run the product locally

```bash
cd ~/workspace/tailproof
.venv/bin/python scripts/tailproof_check.py <mint>
# report: evidence/checks/<timestamp>_check-<mint8>.md (+ .json)
# CoinGecko key via COINGECKO_API_KEY in .env, or the registered
# custom.coingecko helper (default). No key → the client refuses
# authenticated calls rather than silently degrading.
```

## 7. Demonstrated example investigation

**JOB** — `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump` (PumpSwap pool
`HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`, T 2026-10-28T19:13:28Z).
Run live 5 times (3× Track A, 1× Track B, 1× coordinator — the last at
2026-12-03T07:58:30Z, 24 s, 17 CoinGecko calls, exit 0). Identical every
time: 17 pools discovered (9 base-side, 1 measurable candidate); market
999 trades / $53,796.66 PARTIAL (10-page cap, honest lower bound);
boundary tx `52uZBtUyRxXG…`; boundary liquidity **$131,859.82** (reproduces
the corrected $131,860 exactly), side gap 1.45%; walk 584 rows, 0
in-window, 0 LP events, complete; classification **EXACT** (rules
2026-12-03.3); verdict plain-language summary. Reports:
`evidence/product_demo/check-job.md` and `check-job.json` (copies of the
write-once originals in `evidence/checks/`); `EvidenceStore.verify()` ok.
The 07:46 run is itself an honesty proof: a transient CoinGecko HTTP 400
on the volume lookup produced verdict INSUFFICIENT EVIDENCE ("Required
data retrieval failed") while still showing the EXACT measurement —
failure disclosed, verdict downgraded, nothing hidden.

**Tally update (VERIFIED):** JOB is now the first measurement to earn
EXACT back after the audit reset the operative tally to 0/11/4 — the
re-measurement path works. Operative tally is now **1 EXACT / 11
APPROXIMATE / 4 UNAVAILABLE** (values unchanged; JOB re-measured with a
complete walk + saved boundary Trade). The other 14 pools remain
APPROXIMATE/UNAVAILABLE until re-measured the same way. The Signal A
experiment is still NOT authorised to consume measurements.

## 8. Test results

- **Baseline (coordinator's own run, before changes): 427 passed, 3
  failed** — all three live RPC vault-walk tests (transient public-RPC
  failures; the two named were ACT/ABR net-delta walks). The claimed
  430/0 baseline did not reproduce on the coordinator's hardware; the
  failures are live-test flakes, not regressions. Track A measured
  428/2, Track B 429/1 (passed on re-run) — same pattern.
- **Final (coordinator's independent run, after synthesis fixes): 641
  passed, 0 failed** (56 s). 430 baseline + 211 new (208 Track B +
  3 synthesis: LOW-identity verdict, Jupiter-link rule, verified-walk
  limitation). No existing test weakened, deleted, or edited.
- One synthesis failure found and fixed in the open: my first version
  of the verified-walk limitation test failed because the stub walk
  classifies EXACT via the empty-window exemption with
  `deposit_detection_verified=False` — the fix now keys the limitation
  on the classifier's own EXACT verdict, not a re-stated conjunction.
- Live smoke: JOB reproduced independently by Track B and the
  coordinator (see §7). ACT pool discovery verified live (227 pools
  over 12 pages; base/quote split essential).

## 9. Known limitations and unresolved blockers

- **Only JOB re-measured live.** ACT/Pnut would exercise Raydium AMM V4
  + the anchor path on old hot pools; same code path, more calls — left
  for the re-measurement work.
- **No OHLCV method.** Raydium-only hourly path not verified live for
  any pool; PumpSwap OHLCV stays "not available".
- **Walk page cap 100, market cap 10 pages.** Caps fail loud
  (incomplete, never silent); a hot pool's 24h volume is usually
  PARTIAL — by design.
- **No second pool measured live; no production walk driver at cohort
  scale; RPC reliability at cohort scale untested; no independent
  reserve cross-check; population frame unresolved (principal blocker).**
- **Minor observations recorded, not fixed (Track B O-B5–O-B10):**
  `store_report` not atomic (same-second repeat runs can orphan a
  ledgered md); market summary returns early on volume failure (current
  state then never fetched); `get_token_pools` silently drops non-dict /
  address-less items without a count; walk `before="None"` risk if a row
  lacks a signature (fails loud, bounded); `decimals` as string →
  UNKNOWN; mint validation is length (32–44) + base58 charset only (no
  decoded-32-byte check — fails safe at lookup).
- **P0 web build blockers (from the §14 assessment):** Railway account
  not accessible from this VM (no CLI, no login, no token) — deployment
  cannot be executed here; no Docker binary locally; no local
  PostgreSQL; no LLM provider selected and no API key (separate founder
  decision). None of these blocks the engine or the local product.
- **AGENTS.md conflict, resolved (D-23):** the repo's AGENTS.md said
  "research infrastructure and Signal A validation" / "No chatbot, no
  Telegram bot, no MCP server…" / "The next milestone is one validated
  risk claim (Gate 1), not a working product surface." That is now
  superseded for the product track by the founder's product mission
  (3 Dec 2026) and the blueprint — the founder is the final authority.
  AGENTS.md has been updated to record the change. Prohibitions that
  still stand: no universal safety score, no Signal A claims as
  validated, no swaps, no subscriptions, no paid services.
- **Interface supersession (D-23):** the first milestone's "simplest
  usable interface" instruction (CLI-first) is superseded by the
  founder's locked stack in the deployment brief (Next.js + FastAPI +
  Railway). The CLI remains as the engine's thin caller and local demo
  path.

## 10. CoinGecko API calls consumed during development

- Usage 4,480 / 500,000 at audit synthesis (3 Dec 2026 ~06:10 WAT) →
  **4,683 / 500,000 (0.94%) at this synthesis.** +203 calls across the
  milestone: Track A ≈ 50 (9 probes + 41 CLI runs), Track B 32 direct
  + suite live runs, coordinator 17 (JOB demo) + suite live runs.
  All live-test, probe and demo calls. No other consumer touched the
  key from this workspace during the milestone.

## 11. Money / accounts

$0 spent. No new external accounts created. No paid services, no
subscriptions, no billing activated. No Scout changes. No credentials in
the repo. **$0 spent on UI assets:** the five Framer marketplace
templates shortlisted 3 Dec 2026 (Sable Data $59, Finboard $49, Clario
free, Sightline $129, Revenue free) were used as design reference only —
layout, information hierarchy, component patterns, visual direction.
No template was purchased; paid templates are inspiration only (study
structure/direction, do not buy, do not copy assets or code wholesale);
free templates referenced the same way. If any template element would
require payment or a licence to use, it is skipped and designed
ourselves.

## 12. Git commit hash and repository status

Commit `3c2faae5d0cbfb9868536fd66b4f16d9797f08f3` — "Stage 1 product
milestone: investigation engine + CLI + reports (D-23/D-24)". Branch
`main`, remote `origin`
(`git@github.com:agbajeabdulsobur2024-hue/tailproof.git`), pushed and
verified: local HEAD = `origin/main` (checked via `git ls-remote` and
the GitHub API at synthesis). Tree clean. Push used the dedicated
GitHub-only key via `GIT_SSH_COMMAND`; the VPS key was never used for
GitHub. `docs/PRODUCT_BLUEPRINT.md` and
`docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md` are committed in the repo
(saved verbatim, founder's documents — not edited).

---

## Appendix A — Blueprint mapping (§25 of PRODUCT_BLUEPRINT.md)

What already exists / this milestone implements / foundations / deferred
/ research-dependent / credential-dependent / free-service achievable —
related to the actual codebase, not a generic proposal.

| Blueprint area | Already existed | This milestone implements (Stage 1) | Foundations for the full vision | Deferred | Depends on research validation | Depends on external credentials | Achievable with existing free services |
|---|---|---|---|---|---|---|---|
| Token identity (§5 Mod 1) | `identity/lineage.py` scoring only (no live resolver) | `identity/resolve.py::resolve_token` — live CoinGecko token→pools, base-side filter, MEDIUM cap, LaunchLab UNKNOWN | `TokenRecord` / `Confidence` / `TokenResolution` types; write-once evidence | Copycat detection beyond name/symbol mismatch; metadata-authority checks | LaunchLab curve→CPMM lineage (UNKNOWN) | CoinGecko key (have it) | Yes — CoinGecko + public RPC |
| Pool discovery (§5 Mod 2) | PumpSwap `create_pool` decoder only; no live enumeration | `get_token_pools` live discovery; all pools displayed; D-19 gate as display rule | `DiscoveredPool` + `is_measurable_candidate`; decoder pattern per program | Raydium/CPMM/Meteora decoders; migration tracking | Population frame (principal blocker) | CoinGecko key | Yes, for discovery; no for full enumeration |
| Market intelligence (§5 Mod 3) | `trades_range`, `get_pool`, accounting | `market.py` summary; PARTIAL labelling; CURRENT labelling; reserve warning | Adapter boundary (`MarketSummary` normalised) | OHLCV (Raydium hourly unverified live); buy/sell split; holder/trader data (Birdeye gated) | — | CoinGecko key | Yes, within tested endpoints |
| Liquidity intelligence (§5 Mod 4) | Route C, classifications v2026-12-03.3, event classifier, D-19 gate | `walk.py` driver; D-18 Trade stamping (wired); JOB re-measured to EXACT | `VaultIdentification`, `WalkResult`, `ClassificationResult`, `BoundaryTrade` | Deeper liquidity (distribution, historical series) | EXACT eligibility at cohort scale; reserve cross-check | Public RPC (have it) | Yes |
| Trading behaviour (§5 Mod 5) | Nothing (only the frozen Signal A definition) | Nothing — deliberately not implemented | Volume/window data the module will consume | All of it (volume/liquidity relationship, concentration, abnormal activity) | Signal A validation (INCONCLUSIVE); every indicator needs definition + data + tests | — | Partially (volume/trades exist; trader identity does not — no wallet field in CoinGecko trades) |
| Historical intelligence (§5 Mod 6) | Frozen manifest v1; 15-pool validation sample | Nothing | `experiments/runner.py`, `eligibility.py` gate, `data/datasets.py` manifests | All of it | Population frame; Feb–Sep indexer NOT started; backtest not authorised | — | No — needs the unresolved population |
| Risk intelligence (§5 Mod 7) | Verdict taxonomy in PRODUCT.md (shape only) | Honesty rules only: INSUFFICIENT EVIDENCE / plain-language summary; no score, no tiers | `Classification` + evidence refs per finding | Validated risk findings with severity/confidence | Everything here — no risk finding is validated yet | — | No — validation-gated, not data-gated |
| AI conversational layer (§6) | Nothing | Nothing (deterministic fallback is the whole product today) | `service.check_mint` as the callable engine; tool-shaped service functions; report JSON as structured output | Stage 2 entirely: provider evaluation, abstraction, NLU, planning, tool calling, conversation context | Tool-call correctness (each tool needs the engine's evidence) | LLM provider (none selected, no key — founder decision) | Evaluation only (research); runtime needs a key |
| Web application (§8) | Nothing | CLI + static report artifact (the engine's thin caller) | Engine + JSON report contract the frontend renders | Stages 3: Next.js app, chat, comparison, history | — | Railway account (not accessible from here) | Locally yes; deployed no (blocked on B-1) |
| Telegram (§9) | Nothing | Nothing | Same `check_mint` service; no duplicated logic by design | Stage 4 (P1) | — | Telegram Bot API token (not requested) | Needs a bot token (founder decision) |
| Public API + MCP (§10–11) | Nothing | Nothing | Service layer + JSON report; tool-shaped functions | Stage 6 (P2) | — | — | Yes, once the backend exists |
| Evidence & trust (§13–15) | EvidenceStore, PROVENANCE.md, classification rules | Walk-page + boundary-Trade evidence saved per check; sha256 refs in every report | Write-once store, manifest, versioned rules | Postgres-backed evidence index (P0 web build) | Reserve cross-check | — | Yes |
| Monitoring (§17) | Nothing | Nothing | Walk + classification machinery that can produce events | P2 (full monitoring) | Validated thresholds | — | No — needs validated triggers |

**Deferred safely:** Stages 2–7 (LLM, conversational web, Telegram,
expanded intelligence, API/MCP, ecosystem/commercial). Nothing in Stage 1
needs them to be useful, and nothing built here has to be rebuilt for
them — the engine is the shared core by construction.

**What the first milestone contributes to the full vision:** the
deterministic engine, the evidence discipline, the adapter boundary, and
the report contract. The web app, AI layer, Telegram and API are
interfaces on top of this — they do not reimplement it.
