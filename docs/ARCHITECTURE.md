# Tailproof — Architecture

**Status: 3 Dec 2026.** Providers, liquidity measurement and
measurement classifications are built and tested; the
vault-identification fix is in progress (track (a)); population
discovery and the Signal A experiment run remain open. Everything
below marked **planned** is design, not built. The other tracks own
`src/` and `tests/`; this document is the shared design they build
against.

**Status refresh — 6 Dec 2026 (HEAD `8554a5b`, master-closure workstream
E).** This document is a 3 Dec design record; the body is preserved as
written. What has changed since: the vault-identification fix is BUILT
and verified (multi-hop fix landed); identity resolution is BUILT
(CoinGecko-only, MEDIUM cap); the product surface is BUILT — Stage 1
engine, FastAPI backend (**32 routes**, not the 5 endpoints this doc's
era counted), web app deployed, Telegram worker deployed, public API +
MCP implemented but disabled by default, monitor worker implemented but
NOT deployed anywhere. Groq is the live LLM provider
(`openai/gpt-oss-120b`); Gemini is STOPPED by founder decision (4 Dec
2026) — the "Gemini primary / Groq fallback" framing in this doc's era
is superseded. Deployed SHA `8554a5b` confirmed live via `/health`
6 Dec ~15:00 WAT (CoinGecko 6,700 / 500,000). The CoinGecko plan name
is UNRECONCILED (`/key` reports `"Other"`; the user describes the key
as Analyst; gated-endpoint entitlement UNKNOWN). Current architecture
reference: `docs/AGENT_ARCHITECTURE.md` (agent + lifecycle),
`docs/API.md` (32 routes), `docs/PRODUCTION_CONFIG.md` (services,
variables, security boundaries), `docs/PRODUCT_CAPABILITY_BASELINE.md`
§0 (6 Dec re-audit). Population discovery and the Signal A experiment
run remain open, unchanged.

**Status refresh — 7 Dec 2026 (HEAD `409caf8`).** Deployed SHA `409caf8`
confirmed live via `/health` 7 Dec (CoinGecko 6,915 / 500,000). What has
changed since 6 Dec: the public API is enabled on the deployment
(`public_api_enabled: true`, `keys_configured: 1`, `oidc_configured: true`)
— disabled by default, enabled explicitly on founder approval. Sign-in
via Auth0 is deployed and working (F3 closed 6 Dec — OIDC client secret
set and proven). The monitor worker is deployed and running (live
`/health`: `worker.status: healthy`, `tick_count: 502`); a live
subscription observation cycle is proven (baseline + worker-run, 7 Dec).
MCP is not exposed (no `/mcp` route).

## Product pipeline principle (D-29, founder, 3 Dec 2026)

CoinGecko is the **foundational data layer** of Tailproof's
intelligence engine — central, not ornamental. The product is much
bigger than a token lookup tool. The pipeline is:

```
CoinGecko data + Solana on-chain evidence
        → shared intelligence engine
        → AI investigation
        → web, Telegram, API and MCP
```

CoinGecko supports seven intelligence areas (status as of 3 Dec
2026 — honest, not aspirational):

| Area | What it covers | Status |
|---|---|---|
| Token discovery & identity | Identifying tokens, markets, associated pools | Built in part — `identity/resolve.py::resolve_token`, live CoinGecko token→pools, staged HIGH/MEDIUM/LOW/UNRESOLVED confidence. LaunchLab lineage and copycat determination remain open. |
| Market intelligence | Trading volume, transactions, price behaviour, market activity | Built in part — `market.py` summary, `get_token` / `get_token_pools`, trades. Present in investigation reports. |
| Pool intelligence | Pool discovery, lifecycle, activity, market relationships | Partial — discovery built; lifecycle limited (CoinGecko `liquidity_events` sparse / 400 for Raydium; no full lifecycle event stream). |
| Liquidity intelligence | Liquidity measurements and changes, complemented by independently verified on-chain data | Partial — Route C + EXACT/APPROXIMATE/UNAVAILABLE classifications built; only 1 EXACT measurement (JOB); cohort-scale unvalidated; no independent reserve cross-check yet. |
| Historical intelligence | Token behaviour across meaningful time windows | Partial — `trades/range` windows work for single tokens; population frame unresolved; no Feb–Sep indexer; no historical-comparison module in the product yet. |
| Risk intelligence | Combining CoinGecko data with on-chain evidence to investigate suspicious or unusual behaviour | Not built as validated claims — Signal A is INCONCLUSIVE; no risk scores by design. The product reports evidence observations only. This is the thinnest area and must stay honest until a signal passes historical validation. |
| AI investigations | Users and AI agents asking questions; Tailproof investigates using these data sources | Abstraction built (`src/tailproof/ai/`), live integration deferred to Step 4 (D-26); deterministic fallback only today. |

Distinction that must be preserved: **CoinGecko is central but not
the sole source of truth.** Where its coverage is incomplete, use
on-chain evidence, disclose limitations, and never invent a
conclusion. Deployment must not quietly narrow Tailproof into a
basic token lookup application. Implementation is assessed against
this full vision, not merely against whether the current JOB
demonstration works.

## Layers

```
providers → liquidity → experiments → population
                │              │
                └──── evidence (write-once, hashed) ────┘
```

### 1. Providers (`src/tailproof/providers/`)

One client per data source, each responsible for its own auth,
pagination, rate limiting, retries/backoff, checkpoint resume, and
request accounting. A client never silently returns zero: an empty
response is retried on a spaced schedule and only recorded as absence
after repeated retests.

- **CoinGecko** (`providers/coingecko/`) — built. Pro API key via
  the registered `custom.coingecko` connection inside Muse; `.env`
  outside Muse (never committed). Required behaviours, all VERIFIED
  by probe: `trades/range` with **ISO date strings** for `from`/`to`
  (unix timestamps silently return 0 trades for PumpSwap pools);
  cursor pagination (100 trades/page); 500 req/min, 500,000 calls/mo
  on the held key. Known limits: hourly OHLCV via `before_timestamp`
  works for Raydium only, not PumpSwap; `liquidity_events` is 400 for
  Raydium ("not tracked for this network or DEX") and sparse /
  reserve-less for PumpSwap; the pool endpoint's current
  `reserve_in_usd` is unreliable on long-tail pools (ABR: $3.5B
  reserve vs $3.2k FDV) and must never be used as a liquidity source.
- **Solana RPC** (`providers/solana_rpc/`) — planned. Public endpoint
  `https://api.mainnet-beta.solana.com`, no key. Used by Route C for
  single `getTransaction` lookups with `maxSupportedTransactionVersion:
  1` (versioned transactions fail at 0). Signature-history walking is
  NOT a supported path: ~100–800 pages per pool makes it infeasible
  at cohort scale.
- **Birdeye** — planned, gated. Free (Standard) key held in the
  `custom.birdeye` connector: OHLCV to creation works, but liquidity
  history, liquidity OHLC, and time-ranged trades (`seek_by_time`)
  return 401 — gated to Lite ($39/mo). Lite is NOT approved; $0
  budget stands. Birdeye is address-keyed and cannot enumerate a
  population.
- **Other providers** (Helius, Alchemy, Bitquery, Dune, Old
  Faithful/Yellowstone) — planned, none connected in this repo. See
  `docs/DATA_SOURCES.md` for capability verdicts. No new accounts
  without explicit approval.

### 2. Liquidity — Route C (`src/tailproof/liquidity/`)

**Route C is the measurement path** (free-path report, 2 Dec 2026):
CoinGecko `trades/range` finds the last trade at or before T; one
public-RPC `getTransaction` on that trade's `tx_hash` reads the pool
vaults' post-transaction balances from `meta.postTokenBalances`; USD
value uses the boundary trade's own prices. VERIFIED on all five
sample pools (L(T): ACT $744,056; JOB $131,333; ABR $3,804,022;
GROKTIMUS $84,529; Pnut $100,496; side gaps 0.04–1.59%).

Accuracy status: the accuracy investigation has landed
(`research/signal_a/route_c_accuracy_investigation.md`): the 2 Dec
recorded values were the liquidity at the last trade ≤ minute(T),
not ≤ T. Corrected L(T) (verified live): ACT $749,581; JOB
$131,860; ABR $3,802,283; GROKTIMUS $84,454; Pnut $93,302. With the
measurement classifications (`src/tailproof/liquidity/
classifications.py`, see below): JOB/ABR/GROKTIMUS/Pnut are **EXACT**
up to valuation uncertainty (~±0.8% worst case) and ACT is
**APPROXIMATE** with a bounded error (~$3 on the total — same-second
ordering ambiguity). The side-balance check is consistency, not
ground truth; no independent reserve cross-check exists yet.

### 2a. Measurement classifications (`src/tailproof/liquidity/classifications.py`)

Every Route C measurement carries an explicit outcome —
**EXACT**, **APPROXIMATE**, or **UNAVAILABLE** — decided by
`classify_measurement()` over the measurement dict (the
`RouteCResult.to_dict()` shape plus optional evidence fields):

- **EXACT:** vaults identified unambiguously; boundary verified as
  the on-chain-last vault-touching transaction ≤ T; intervening
  activity checked with zero LP events and no unexplained changes;
  both sides reconcile (side gap ≤ 2%); valuation from the boundary
  trade's own prices. A stale boundary does not downgrade an
  otherwise EXACT measurement: if the boundary is verified as the
  on-chain-last vault transaction, the vault balances at the
  boundary equal the balances at T.
- **APPROXIMATE:** a defensible estimate with a known limitation —
  intervening activity not checked (the state of every Route C
  result before the accuracy investigation), a same-second ordering
  ambiguity with a quantified error bound, a side gap above 2%, a
  stale boundary (> 300 s before T) without on-chain-last
  verification, a duplicate boundary-trade record, or valuation
  from a source other than the boundary trade.
- **UNAVAILABLE:** required evidence missing or contradictory — no
  boundary trade / transaction, missing or unresolved vaults,
  ambiguous vault selection, vault mint/ownership/decimal
  mismatches, missing prices, an LP event in (boundary, T], an
  unexplained intervening change, or an ordering ambiguity with no
  error bound.

`attach_classification()` stamps the classification, reasons and
rule version onto a copy of the measurement dict; every measurement
in experiment output must pass through it. `aggregate_measurements()`
computes totals over EXACT measurements only by default; including
non-EXACT measurements requires an explicit loud opt-in
(`include_non_exact=True` plus a non-empty `non_exact_reason`), and
they are then reported separately, never blended into the headline
total. `require_exact()` raises instead of letting a caller silently
consume a non-EXACT measurement as exact L(T).

The classifier reads the vault-identification evidence track (a)
attaches to the result (`RouteCResult.vault_evidence`, the nested
`VaultIdentification`: `method`, `candidate_*_vaults` lists,
`checks`, `pool_instructions`) and falls back to the flat
`vault_identification_method` / `vault_candidates_*` fields. The
classifier does not import `route_c`: the dict contract is the
interface, so it keeps working if the measurement code changes
shape. The experiment-runner call site that stamps classifications
onto measurements before they enter the Signal A experiment does
not exist yet — it belongs in `src/tailproof/experiments/` at
synthesis time (see `docs/DECISIONS.md` D-15/D-16 and the
`INTEGRATION POINT` section of `classifications.py`).

### 2b. Pilot scope — D-19 lock (founder, 3 Dec 2026)

The scoped pilot cohort is restricted to the two pool programs
Route C can measure defensibly. This is a scoped engineering pilot
boundary, not a permanent product limitation, and not approval for
unrestricted cohort-scale use or the Signal A backtest. It
supersedes the coordinator-drafted D-17 (preserved verbatim in
`docs/DECISIONS.md`, no longer operative).

| Pool type | Pilot scope |
|---|---|
| Raydium AMM V4, SOL-quote | **IN SCOPE** |
| PumpSwap, SOL-quote | **IN SCOPE** |
| Raydium LaunchLab | **OUT OF SCOPE** |
| pump.fun bonding curves | **OUT OF SCOPE** |
| Meteora USDC-quote pools | **OUT OF SCOPE** |
| Raydium CPMM | **OUT OF SCOPE until independently investigated** |
| Raydium CLMM | **OUT OF SCOPE until independently investigated** |

Founder's rationale: "I would rather have two supported pool
programs with defensible measurements than claim coverage of the
entire Solana ecosystem with liquidity estimates we cannot reliably
reproduce." Unsupported programs are **rejected with an explicit
reason** at the experiment-runner gate (see §3a) — never skipped
silently, never approximated, never admitted. The EXACT-only
aggregation default remains mandatory (D-15). The Signal A
experiment is **not** yet authorised to consume these measurements.

Vault identification (track (a); see `docs/DECISIONS.md` D-14 and
`research/signal_a/multihop_diagnosis.md`): `identify_vaults` is
layered — Layer 1 binds vaults BY ADDRESS through the pool's own
swap instruction (Raydium AMM V4 and PumpSwap layouts, top-level
and inner instructions, verified against `postTokenBalances`);
Layer 2 falls back to the legacy owner+mint scan, accepted only
when it yields exactly one vault per side; anything else fails
loud. `find_vaults` keeps its `(sol_vault, token_vault)` return
shape. Account indices resolve through the full table (static keys
+ `meta.loadedAddresses` writable + readonly). Status at
3 Dec 2026: the diagnosis is committed; the implementation is in
progress and uncommitted, and the working-tree code fails 6 live
tests on the ACT/Pnut boundary transactions (a swap instruction
naming a vault with no `postTokenBalances` entry) — the fix is NOT
yet verified and must land before any claim is made about
multi-hop coverage. CPMM/CLMM vaults are not handled (UNKNOWN).

Rejected routes, kept rejected unless new evidence arrives:

- **Route A** (Bitquery LP events + CoinGecko trade replay): naive
  replay is accurate to <0.5% over 8 minutes but fails at −20.9% /
  +60.2% over 100 minutes; the full dataset costs $3,000 (off the
  table). Not the measurement path. (Route A now also names the
  Old Faithful one-day population test — see `docs/DECISIONS.md` —
  a different use of the name; do not confuse the two.)
- **Route B** (pure public RPC signature walk): ~100–800 signature
  pages per pool; infeasible at cohort scale.

### 3. Experiments (`src/tailproof/experiments/`)

Frozen Signal A manifest v1 governs all experiment work
(`research/signal_a/EXPERIMENT_MANIFEST_v1_2026-12-02.md` — copy
verbatim, never edit in place). R = trailing-24h USD volume /
USD liquidity at T = creation+24h; flag R > 50; secondary flag R > 50
AND unique traders < 100. Cohorts: train Feb–Apr 2026, validation
May–Jun 2026, test Jul–Sep 2026 (untouched). Primary outcome O-A:
severe liquidity deterioration (≤50% of L(T) within 7d and still
≤50% at T+7d); secondaries O-B (sustained inactivity), O-C (price
deterioration), O-D (pool failure/abandonment). Migration censors the
pool-level outcome at the migration timestamp; token-level outcomes
follow the destination pool.

Point-in-time integrity is enforced by construction: signal functions
take only data ≤ T; outcome functions only data > T; current pool
state is never used as L(T); missing data is recorded as missing,
never imputed or treated as zero; no missing candles are filled.
Thresholds are frozen before the test cohort is touched. Any change
to the manifest requires a new version; v1 must never be edited.

### 3a. Experiment-runner integration — eligibility gate (D-19)

**Integration point (VERIFIED by inspection):**
`src/tailproof/experiments/runner.py::run_signal_a(records, manifest,
code_path, output_path)` consumes `records` (a list of dicts) and
passes them straight to the reference `signal_a.evaluate(records)`.
It performs no admission check of its own — there is no call site
where a pool is admitted to a cohort, and no place where a Route C
measurement is stamped before the experiment consumes it. That is
the gap this gate closes.

**The gate:** `src/tailproof/experiments/eligibility.py` —
`admit_observations(measurements, include_non_exact=False,
non_exact_reason="")` and `prepare_experiment_records(...)`. The
gate must run **before** `run_signal_a`: feed only the returned
`admitted` (EXACT) records to the runner and keep the
`AdmissionReport` as part of the run evidence. `runner.py` is
deliberately **not** modified, so the gate is an explicit,
separately auditable step and a run record can never silently
contain a measurement that bypassed it.

**Data flow (designed, contracts implemented):**

```
Route C measurement dict (RouteCResult.to_dict() + evidence fields
  + boundary_trade record, stamped at measurement time)
        │  pool_program / quote_asset (explicit, or derived from
        │  vault_evidence.pool_instructions + WSOL vault)
        ▼
eligibility.admit_observations()
  1. pool-type check (D-19 scope table) — before any measurement
     is trusted; explicit vs derived program conflict rejects
  2. event-verification evidence present (intervening_check_performed,
     boundary_verified_onchain_last as keys) — absence rejects,
     never silently re-labelled
  3. boundary Trade record present and valid (D-18) — absence rejects
  4. fresh classification via attach_classification() (current rules
     version); EXACT admitted, non-EXACT excluded by default or
     reported separately under a loud opt-in
        │
        ├─► admitted (EXACT only) ──► run_signal_a(records, …)
        ├─► included_non_exact (opt-in ledger, never runner input)
        └─► not_admitted (per-pool explicit reason codes; nothing
            silently dropped — every input lands in exactly one bucket)
```

**Contracts implemented** (`eligibility.py`, 38 tests in
`tests/test_eligibility.py`): D-19 scope enforcement (LaunchLab,
bonding curve, Meteora USDC-quote, CPMM, CLMM, unknown programs all
rejected with explicit reasons); EXACT-only default with loud
opt-in (`include_non_exact=True` + non-empty reason, reported
separately); evidence + classification-rule version preserved on
every admitted observation (`classification_version`,
`vault_evidence`, `boundary_trade`, `eligibility` stamp); the
`BoundaryTrade` record type (signature, block timestamp, slot,
block time, both USD prices, trade amounts) with validation and
write-once persistence via `EvidenceStore`
(`save_boundary_trade`); event-verification evidence required
(absent fields reject; explicitly recorded `None` is classified on
its merits; a partial/targeted intervening check is APPROXIMATE,
never EXACT, per rules v2026-12-03.2). The gate consumes the classifier's output
(`classify_measurement`, rules v2026-12-03.2, D-20) and does **not**
re-implement LP-event detection or on-chain-last verification —
if track (b)'s reconciliation changes what counts as complete event
verification, the gate's required-fields list must be updated to
match; the classifier remains the single authority on EXACT.

**Designed but NOT yet implemented:** the measurement-side wiring
that stamps the boundary `Trade` onto the result at measurement
time — `attach_boundary_trade()` exists and is tested, but
`measure_boundary_liquidity` in `src/tailproof/liquidity/route_c.py`
(track (a)) does not yet call it, because the `Trade` object is
held only transiently there and `route_c.py` is not this track's
file. Until that wiring lands, no measurement carries a
`boundary_trade` record and the gate admits nothing — which is the
fail-closed consequence of D-18, not a bug: pre-D-18 measurements
(all fifteen validated pools) are inadmissible until re-measured
with the Trade saved. Also not implemented: live cohort ingestion
into the runner, the actual `run_signal_a` call on a real cohort,
and the Signal A backtest — none of these is authorised (D-16,
D-19).

### 4. Population (`src/tailproof/population/`)

The population frame is built from **creation events only** — never a
live, ranked, trending, or activity-filtered list, never a CoinGecko
listing. Unit: pool. Cluster: token (mint). Inactive and failed pools
are retained. Current status: **no defensible population exists**.
The active work is the Route A one-day Old Faithful test (1 Oct
2026, 427 Bitquery `create_pool` records as cross-check, not ground
truth) — see `docs/DECISIONS.md`. If neither Old Faithful nor Dune
works, the fallback is the 427-pool October cohort as an explicitly
limited pilot, never presented as Feb–Sep.

## Data flow (planned)

```
creation events (Old Faithful / Dune / Bitquery)
        │  pool address, mint, launchpad, creation ts, lineage
        ▼
population frame (one cohort, cross-checked by 2 sources)
        │
        ├─► V: CoinGecko trades/range, ISO, cursor pagination
        ├─► L(T): Route C — boundary trade + RPC getTransaction
        │         + classification (EXACT / APPROXIMATE / UNAVAILABLE)
        │           on every measurement; EXACT-only aggregation
        └─► outcomes O-A..O-D: same method at T+7d / T+30d
        │
        ▼
frozen manifest evaluation (train → validate → test, once)
        │
        ▼
evidence/ (write-once reports + manifests, hashed)
```

## Evidence discipline

- **Write-once evidence.** Raw responses are cached once and never
  overwritten; retests are new files with timestamps. (The
  feasibility audit found the original cache overwrote transient
  empty responses, leaving the reliability finding resting on logs
  alone — do not repeat that.)
- **Labels on every claim:** VERIFIED (ran it / read the primary
  source), INFERRED (follows from verified facts; what would confirm
  it is stated), UNKNOWN (cannot be established from available
  evidence). HYPOTHESIS for plausible, untested claims.
- **Missing ≠ zero.** An empty response is never evidence of absence;
  a 1m gap is "no trade observed", never a forward-filled close;
  paginated pages overlap by one candle — dedupe by timestamp.
- **No synthetic results as validation.** Self-tests on synthetic
  fixtures prove the code runs; they are not historical results and
  must never be presented as such.
- **Provenance.** Every imported artifact is recorded in
  `research/PROVENANCE.md` with source path, date, and sha256.
  Large raw collections stay in the research workspace and are
  referenced by absolute path + hash, never copied into the repo
  (see `.gitignore`: `*.parquet`, `**/*_page*.json`, `*.log`).
- **Implemented ≠ verified ≠ merged ≠ deployed.** Do not claim a
  later stage on the evidence of an earlier one.

## What is built vs planned (3 Dec 2026)

| Component | Status |
|---|---|
| Repo skeleton (dirs, README, `.gitignore`, `.env.example`) | Built |
| Docs (`docs/`, `AGENTS.md`) and research imports (`research/`, `evidence/reports/`) | Built (this track) |
| CoinGecko client (ISO trades/range, pagination, rate limit, retries, checkpoint resume, accounting) | Built |
| Solana RPC client (Route C `getTransaction`) | Built |
| Route C liquidity measurement + accuracy investigation | Built — accuracy answered for the five pools (corrected L(T); JOB/ABR/GROKTIMUS/Pnut EXACT, ACT APPROXIMATE) |
| Measurement classifications (`liquidity/classifications.py`: EXACT / APPROXIMATE / UNAVAILABLE, aggregation guard) | Built |
| Pilot scope lock (D-19) + experiment-runner eligibility gate (`experiments/eligibility.py`: D-19 scope enforcement, EXACT-only default with loud opt-in, event-verification evidence requirement, `BoundaryTrade` record type + write-once persistence) | Built — 38 tests; measurement-side Trade stamping in `route_c.py` still pending (track (a)), so the gate currently admits nothing until re-measured data exists |
| Boundary Trade saving at measurement time (`attach_boundary_trade` call in `measure_boundary_liquidity`) | Designed, not implemented — needs track (a)'s `route_c.py` change; see §3a |
| Vault identification by instruction layout (track (a): `identify_vaults`, `VaultIdentification`, `resolve_account_keys`) | In progress — diagnosis committed, implementation uncommitted; 6 live tests failing on ACT/Pnut at 3 Dec 2026 |
| Experiment-runner wiring (stamp classifications onto measurements before the Signal A experiment consumes them) | Built as the eligibility gate (§3a) — the gate must be called before `run_signal_a`; the runner itself is unchanged by design; live cohort ingestion NOT connected |
| Identity resolution | Planned (methodology defined in research) |
| Identity resolution | Planned (methodology defined in research) |
| Population discovery (Route A one-day Old Faithful test) | Planned / in progress on another track |
| Signal A experiment run on a real cohort | Blocked — no population frame yet; NOT authorised (D-16, D-19) |
| Any product surface (chat, API, Telegram, MCP, Blink, swaps) | Out of scope |

**Update — product milestone (3 Dec 2026, D-23/D-24).** The rows above
describe the state during the Route C milestone and are now stale in four
places; the table is preserved, the corrections are: (1) Vault
identification by instruction layout is BUILT (`identify_vaults`,
`VaultIdentification`, `resolve_account_keys`; multi-hop fix verified).
(2) Boundary Trade saving at measurement time is BUILT
(`attach_boundary_trade` wired into `measure_boundary_liquidity`, plus
`from_dict` round-trip validation). (3) Identity resolution is BUILT
(`identity/resolve.py::resolve_token`, live CoinGecko token→pools). (4)
Product surface is NO LONGER out of scope: the Stage 1 engine is built
(`service.check_mint` as the shared engine + thin CLI
`scripts/tailproof_check.py` + static Markdown/JSON reports), and the P0
web application (Next.js + FastAPI + Railway config) is built and
verified locally — see `docs/DELIVERY_2026-12-03_P0_WEB.md`. Deployment
is NOT done: blocked on the founder's Railway account access
(founder-handled, D-26 step 5). New in this milestone: walk
driver (`liquidity/walk.py`), market summary (`market.py`), report
builder (`report.py`), CoinGecko `get_token` / `get_token_pools`.
Research track unchanged: Signal A still INCONCLUSIVE, experiment not
authorised, no Feb–Sep indexer. See `docs/DELIVERY_2026-12-03_PRODUCT.md`
and `docs/IMPLEMENTATION_ASSESSMENT.md`.
