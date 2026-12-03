# Tailproof — Research Status

**Updated: 3 Dec 2026.** Faithful summary of all five research phases
plus the Route C milestone (measurement classifications + multi-hop
vault fix, 3 Dec 2026). Full reports are imported under `research/`
and `evidence/reports/`; this file summarises them and does not
replace them. Labels: **VERIFIED** (checked against primary
evidence), **INFERRED** (follows from verified facts), **UNKNOWN**
(cannot be established).

## At a glance

| Phase | Date (2026) | Verdict |
|---|---|---|
| 1. Feasibility (GeckoTerminal free) | 2 Dec, 17:13–18:45 WAT | CONDITIONAL GO |
| 2. Product validation | 2 Dec | CONDITIONAL GO, 5 gates to GO |
| 3. Signal A experiment | 2 Dec | INCONCLUSIVE |
| 4. $0 free-path assignment | 2 Dec, 18:52–19:15 WAT | Free path EXISTS (Route C); replay route FAILED |
| 5. Trade-count survey | 2 Dec, 19:16–20:31 UTC | YES — a 3,000-pool cohort fits the CoinGecko cap |
| Route C milestone: measurement classifications (track (c)) + multi-hop vault fix (track (a)) + expanded validation (track (b)) | 3 Dec | Classifications built (80 new tests); multi-hop fix VERIFIED landed, full suite 310 passed, 0 failed; 15-pool sample 8 EXACT / 3 APPROXIMATE / 4 UNAVAILABLE at the time — **CORRECTED by the audit milestone (3 Dec, D-22) to 0 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE**; verdict CONDITIONAL NO for unrestricted cohort scale, CONDITIONAL GO for a scoped pilot (D-16) |
| P0 web application (FastAPI backend + Next.js frontend + LLM abstraction + Docker/Railway config) | 3 Dec | Built and verified locally end to end (JOB: EXACT, $131,859.82, 15 calls, 20.9 s, via the web proxy); full suite 691 passed, 1 skipped; **NOT deployed** — blocked on the founder's Railway account access (founder-handled, D-26 step 5); no live LLM yet (step 4, founder key) |

**Standing position:** Signal A is UNVALIDATED. No predictive signal
is validated. No historical population exists. The Stage 1 product engine
is built and the P0 web application is built and verified locally (see
`docs/DELIVERY_2026-12-03_P0_WEB.md`; not deployed — founder's Railway
account access pending); the next research milestone remains one
validated risk claim (Gate 1), and the product track proceeds in parallel
under D-23.

## Phase 1 — Feasibility: can free GeckoTerminal supply historical OHLCV for inactive/migrated Solana pools?

Report: `evidence/reports/feasibility-REPORT.md`;
sample: `research/feasibility/sample.json`.

- **Sample: 18 pools, not 22.** The report's "22/22" headline is an
  arithmetic error, corrected by the Phase 2 audit (5+5+5+2+1 = 18):
  5 active, 4 graduated bonding-curve + 1 inactive destination,
  5 migrated destinations, 2 LaunchLab curves, 1 inactive other-DEX
  pool. Every pool is real and its results recompute correctly.
- Pool endpoint 18/18; OHLCV retrievable for 18/18 after retests.
  Daily candles complete to creation for pools younger than ~183 days
  (A1: 57 candles; M1: 37); for older continuously active pools
  (A4/A5, created Oct 2024) daily stops at 2026-06-03 — 183 candles.
  Inactive X1's daily reaches its Nov 2024 creation, so the exact
  depth rule is UNKNOWN (183-day window vs inactive-pool exemption).
- 1m: 1,000 candles per call (~17h for continuously traded pools);
  pagination works with a 1-candle overlap (dedupe by timestamp).
  1m series are traded-minutes only; no-trade minutes are omitted.
- **Migration linkage works from API data alone for PumpSwap pairs:**
  4/4 pairs (JOB, GROKTIMUS, Chadmas, KarenBench) — same base mint,
  same creation timestamp (Chadmas +50 min), bonding-curve reserve
  $0.00, destination active. This is INFERRED, not VERIFIED on-chain
  (no migration instruction was decoded). LaunchLab graduation linkage
  is UNKNOWN (0 pairs verified).
- **Discovery cannot come from GeckoTerminal alone.** Its lists never
  surface inactive pools (even page 10 of pump-fun pools has ≥1,633
  trades/24h); token→pools returns quote-side pools too and needs
  base-side filtering. A second discovery source is required.
- **Reliability:** 4 transient empty HTTP-200 OHLCV responses (all
  resolved on retest — a single empty response must never be treated
  as "no data exists"); 429s below the documented 30/min rate; one
  504; one read timeout; one 401 on X1 pagination (unretried, so X1's
  1m history before 2025-02-26 is UNKNOWN). Bonding-curve history is
  thin: 3 of 4 graduated pools have exactly one 1m candle.
- **Verdict: CONDITIONAL GO** — proceed with a CoinGecko-first design
  plus a retry layer, indexer-based discovery, and a second source for
  curve-phase and >6-month history. The audit (Phase 2, Part 1) found
  16/18 recomputation checks passed; it also found the "significant
  gaps" count is 9 pools, not 8, and that "significant" was never
  defined, so the category is not reproducible.

## Phase 2 — Product validation: is Tailproof viable?

Report: `evidence/reports/validation-REPORT.md` (+
`research/validation/parts/` Parts 1–7).

- **Verdict: CONDITIONAL GO, with 5 gates to GO:** (1) one validated
  risk claim — Signal A beats the cohort base rate out-of-sample;
  (2) a survivorship-bias-free creation-event population that
  cross-checks; (3) keyed provider probes confirming depth on
  old/inactive tokens; (4) identity resolution validated including
  LaunchLab lineage; (5) a paying-segment test.
- **Signal matrix:** A (abnormal volume/liquidity) UNVALIDATED; B
  (liquidity removal) UNVALIDATED; C (top-holder concentration)
  UNVALIDATED; D (market-structure breakdown) NOT FEASIBLE WITH
  AVAILABLE DATA at 1m. No signal is VALIDATED or PARTIALLY
  VALIDATED. Scout's detectors contribute methodology, not evidence,
  and must not be copied into a backtester on the assumption they
  transfer.
- **Population method (recommended):** Triton Old Faithful + Anza
  Jetstreamer + Superbank (self-hosted) backfill, cross-checked by
  QuickNode archive RPC; Yellowstone gRPC live capture going forward.
  Cheaper path if replay is deferred: Bitquery datasets + Dune.
  CoinGecko's role is price/market metadata and OHLCV enrichment
  only — never population discovery.
- **Provider split (recommended):** CoinGecko-first (OHLCV/state/
  identity); Birdeye Lite $39/mo secondary (time-ranged trades,
  liquidity history, holder-count history); Helius/Alchemy free
  tiers; Bitquery archive gated last resort; Dune offline backtesting
  only. Costs: MVP $0; operating ~$88/mo (Birdeye Lite $39 + Helius
  Developer $49, the latter only if needed); + CoinGecko Analyst
  ~$217/mo (Analyst $129, secondary-sourced); full stack ~$500–575/mo.
- **Identity:** a token *is* its mint address. Worked examples
  (VERIFIED, live Jupiter data 2 Dec 2026): real ACT (verified,
  45,516 holders) vs ACT3, ACTII, Actlll (visual spoof, lowercase
  L's for I's). ACT is verified yet has organicScore 0 — organic
  score must never be an identity/safety signal. Identity is assessed
  as the most defensible single element of Tailproof.
- **Market (23 products surveyed):** the four-differentiator
  combination is unoccupied, but the moat is thin — STA already
  publishes live outcome statistics (flagged tokens lost liquidity
  within 24h 81% of the time, N=9,392, vs 46% zero-flag, N=324) and
  Launchtape records launch data. Willingness to pay is UNKNOWN in
  every segment; recommended first segment is AI agents / B2B API,
  retail chat free. Blink is effectively dead (Phantom discontinued
  it). MVP links out to Jupiter, never shows an in-chat swap on HIGH
  RISK / INSUFFICIENT EVIDENCE / unresolved identity.
- **Base rates (secondary sources, calibration only):** Anceta, Oct
  2026 — 346,512 pump.fun launches in 8 days, 1.8% graduated, 27.5%
  of traded tokens rugged; Bitbase — 18.67M tokens Jan 2024–Jun 2026,
  4.55% actively traded beyond 90 days. Most tokens die, most die
  fast, most die small.
- The user registered Tailproof for the CoinGecko hackathon on
  2 Dec 2026 (context, not a research finding).

## Phase 3 — Signal A experiment

Report: `evidence/reports/experiment-REPORT.md`; frozen manifest:
`research/signal_a/EXPERIMENT_MANIFEST_v1_2026-12-02.md`.

- **Verdict: INCONCLUSIVE.** Data quality, population size, and
  historical coverage prevent a defensible conclusion. The signal was
  not disproven — it was not tested. No out-of-sample result exists.
- **Frozen definition:** at T = pool creation + 24h, R = V / L, where
  V = USD volume in [T−24h, T) and L = USD liquidity at T. Flag if
  R > 50 (grounded in Birdeye's published wash-trading detector, not
  fitted to Tailproof data). Secondary flag: R > 50 AND unique traders
  < 100. Sensitivity grid {25, 50, 100} on train/validation only.
  Primary outcome O-A: severe liquidity deterioration (≤50% of L(T)
  within 7d and still ≤50% at T+7d). Cohorts: train Feb–Apr 2026,
  validation May–Jun 2026, test Jul–Sep 2026 (untouched). Power:
  ~1,500 flagged and ~1,500 unflagged pools needed in the test cohort.
- **Stop condition met:** the available population is too small and
  biased. GeckoTerminal `new_pools` is capped at ~10 pages (~5 min of
  launches); DeFiLlama daily TVL exists for 4,371 Solana pools but
  has no PumpSwap, a ~$10k TVL floor, no pool address, and a
  current-survivor frame — REJECTED as the frame. The 18-pool
  feasibility sample was not used (n=18 vs ~1,500/group).
- **STA comparison** (`research/population/sta_comparison.md`): STA's
  81%-vs-46% is VERIFIED from its own pages (Wilson CIs flagged
  [80.2%, 81.8%], clean [40.7%, 51.4%]; risk ratio 1.76), but it is
  NOT a valid benchmark for Signal A — trending-only population
  (~80% base rate vs ~27.5% for all launches), no volume/liquidity
  ratio in its flags, reactive timing (median flag-to-pull 16.7 min),
  descriptive flag comparison; its risk-score model has a time-based
  test (AUC 0.68 [0.64, 0.72], n=2,829, 22 Nov–1 Dec) but is
  miscalibrated in every band and refit nightly with private
  features/weights.
- **Keyed probes, 2 Dec 2026 evening (addenda to the experiment
  report):**
  - *Birdeye (free key, user-created):* key works; Standard plan,
    30,000 CU/mo, 146 CU spent on the 20-call probe run, 29,854
    remaining. Daily OHLCV verified to creation (ACT 774 candles
    2024-10-20 → 2026-12-02; JOB 37; ABR 4). Liquidity history,
    liquidity OHLC, and time-ranged trades (`seek_by_time`) all
    return 401 on all pools tested — gated to Lite ($39/mo). The free
    tier CANNOT measure Signal A as frozen.
  - *CoinGecko (paid key, user-obtained):* key works; `/key` reports
    plan `"Other"`, 500 req/min, 500,000 calls/mo, 0 used at probe
    time. Volume V: SOLVED exactly via `trades/range` with ISO
    `from`/`to` + cursor pagination (unix timestamps silently return
    0 trades for PumpSwap pools). Hourly pool OHLCV works for Raydium
    only (ACT: 24 candles, $140,070,974.89); PumpSwap returns empty
    for every historical date tested. Liquidity L: UNSOLVED on
    CoinGecko, paid key included — `liquidity_events` 400 for Raydium
    and sparse/reserve-less for PumpSwap; no endpoint gives a
    historical reserve. Top holders works (current snapshot).
    `pool_created_at` is earlier than the feasibility sample's
    creation values (ACT 11:36:39Z vs 13:36; JOB 19:13:28Z vs 19:53)
    — T must come from `pool_created_at`. The paid key does NOT
    unblock Signal A as frozen. User's call pending: combine
    CoinGecko (volume) + Birdeye Lite (liquidity) and procure the
    population source, or leave it inconclusive.
- The user chose on 2 Dec 2026 evening to leave the experiment
  inconclusive for now. No Lite upgrade, no spend.

## Phase 4 — $0 free-path assignment

Report: `evidence/reports/free-path-REPORT.md`.

- **Budget $0 spent.** Frozen Signal A preserved (denominator stays
  liquidity, never FDV/market cap).
- **Route C (RECOMMENDED) — VERIFIED on all five sample pools:**
  CoinGecko `trades/range` finds the last trade ≤ T; one public-RPC
  `getTransaction` reads the pool vaults' post-transaction balances.
  L(T): ACT $744,056; JOB $131,333; ABR $3,804,022; GROKTIMUS
  $84,529; Pnut $100,496. Side gaps 0.04–1.59%. Vault deltas match
  the boundary trade exactly (JOB/ABR/ACT/Pnut) or to within a
  sub-1% routing difference (GROKTIMUS, multi-hop). 2-year-old
  boundary transactions return in ~1.5s on public RPC.
  `maxSupportedTransactionVersion: 1` is required (versioned txs
  fail at 0 — VERIFIED failure, then fixed).
- **Route A (Bitquery replay) — FAILED for L(T):** naive replay
  (last LP event's post-amounts + summed trade deltas) is accurate to
  <0.5% over 8-minute windows but fails at −20.9% / +60.2% on net
  reserves over a 100-minute window, despite a complete trade feed
  and complete LP events. Mechanism UNKNOWN (fee accounting is the
  leading hypothesis but does not close the numbers). A 24-hour
  replay — the distance the real experiment needs — is not
  defensible on this method.
- **Bitquery free sample:** 1,333 rows, 1 Oct 2026 only, 00:00:10–
  06:40:02 UTC; 0 rows for any of the five sample tokens. Schema
  verified; sample completeness at dataset level UNKNOWN. Pricing
  VERIFIED from the dataset page: $300 latest month, $3,000 last 12
  months; data starts 29 Oct 2025.
- **One-token illustration only — NOT a result:** JOB, R = 7.287
  (V = $956,990.08 over 17,100 trades; L(T) = $131,332.76), no flag.
  Five tokens are not a population. Signal A remains UNVALIDATED.
- **Secondary flag unmeasurable from CoinGecko:** trade records
  carry no trader/wallet field (VERIFIED). Birdeye time-ranged
  trades are Lite-gated.
- **Still unsolved after Phase 4:** the population frame; cohort-scale
  costs (estimated, not measured — resolved in Phase 5 for V);
  ground-truth accuracy of Route C's L(T) (side-balance check is
  consistency, not ground truth); outcome measurement O-A..O-D;
  the replay discrepancy's mechanism.

## Phase 5 — Trade-count survey: does V fit the CoinGecko cap?

Report: `evidence/reports/trade-count-survey-REPORT.md`.

- **Verdict: YES.** A full ~3,000-pool cohort run fits inside the
  500,000 calls/month cap on the measured distribution. Basis: the
  least-biased group, 28 randomly drawn 1 Oct 2026 PumpSwap launches
  (seed 20261202; median 17.5 pages/pool, mean 32.4 lower bound, p90
  76.5). Median scenario: 55,500 calls (11.1% of cap); mean scenario:
  100,179 (20.0%); p90 scenario: 232,500 (46.5%). The cap breaks only
  if the cohort mean exceeds 165.7 pages/pool — 5× the measured mean.
  Outcome windows add ~2–4 calls/pool (~1–2% of cap, estimated).
- **Measured:** 43 pools, 3,384 CoinGecko calls by `/key` accounting
  (360 → 3,744 used), inside the 5,000-call survey budget; zero HTTP
  errors; no 429s. 9 of 43 pools (21%) hit the 250-page cap, so all
  means and upper percentiles are lower bounds. Distribution is
  extremely heavy-tailed: a typical launch needs ~18 pages; ~1 in 28
  random launches and every "active" pool needs 250+.
- **Caveats:** the random group is 1 Oct 2026 PumpSwap launches
  only — a Feb–Sep 2026 cohort could differ by era. The population
  frame is still unsolved; this survey answers cost, not
  availability. No R was computed for any pool. The experiment
  verdict stays INCONCLUSIVE.

## Corrections since import (3 Dec 2026 — coordinator synthesis)

These supersede statements in the imported verbatim reports above.
The original reports were NOT rewritten; the corrections live here
and in `docs/DECISIONS.md` (D-10 to D-13).

1. **L(T) values corrected (track C).** The 2 Dec recorded values
   were the liquidity at the last trade ≤ minute(T), not ≤ T — the
   implementation truncated T to minute precision and missed 2–62
   trades in the final partial minute. Corrected: ACT $749,581
   (was $744,056); JOB $131,860 (was $131,333); ABR $3,802,283
   (was $3,804,022); GROKTIMUS $84,454 (was $84,529); Pnut
   $93,302 (was $100,496 — a real 49-second price crash, not a
   method artifact). Verdict: JOB/ABR/GROKTIMUS/Pnut exact L(T)
   up to valuation uncertainty (~±0.8%); ACT an approximation with
   bounded error (~$3 total). No LP event occurred in (boundary, T]
   for any pool. See
   `research/signal_a/route_c_accuracy_investigation.md`.
2. **The 427 Bitquery records are a ~2.2-hour slice, not a day
   (track D, proven).** `create_pool` rows cover 00:00:27–02:13:20
   UTC only; zero creation rows of any protocol after 02:13:20
   although other LP activity continues to 06:40:02. A stratified
   block sample found 6 real PumpSwap creations in hours 03–06
   absent from the sample; ~770 pools inferred missed in
   03:00–06:40 alone. The 427 remain a comparison dataset, never
   ground truth and never a population frame.
3. **Trade-count survey random group reconsidered (D-10).** The 28
   random pools describe a ~2.2-hour window's launches, not a full
   day's. The cost-per-pool measurement and the fits-in-cap verdict
   survive; the day-representativeness claim is bounded. See the
   addendum in `evidence/reports/`.
4. **Old Faithful one-day test (track D).** Free public access
   VERIFIED (no account/key/payment); decoder verified on a
   1,000-slot Old Faithful scan (14/14 exact, coverage audit
   passed). Full-day reconstruction NOT yet established; measured
   throughput 1.37 slots/s from this VM (~18 h for the 6.7-hour
   slice, ~65 h for a full day, ~464 days for Feb–Sep). Feb–Sep
   CAR transfer extrapolated at ~90 TB (128 epochs × ~700 GB
   mean, from HEAD-verified epoch sizes 527–868 GB) — an
   extrapolation, not a measured fact; the measured throughput
   governs and is worse than the bandwidth-only estimate.
5. **Dune probe closed (D-12).** Free access is view-only; no
   account created; do not create one without an explicit change
   of decision.
6. **Bottleneck restated.** Historical data acquisition and
   population completeness — not API pricing. CoinGecko volume
   looks affordable; Route C is promising pending cohort-scale
   accuracy work; Old Faithful data is public but extraction
   needs substantial infrastructure.

## Route C milestone — measurement classifications + multi-hop fix (3 Dec 2026)

Work: track (c) (classifications + tests + docs/provenance) and
track (a) (multi-hop vault discovery) in parallel. $0 spent.

- **Measurement classifications — BUILT** (track (c),
  `src/tailproof/liquidity/classifications.py`, rules v2026-12-03.1,
  decisions D-15): every Route C measurement now carries an explicit
  outcome — EXACT / APPROXIMATE / UNAVAILABLE — decided from the
  measurement dict plus evidence fields (intervening-walk findings,
  on-chain-last verification, vault-identification method and
  candidate lists, same-second findings). Aggregation defaults to
  EXACT-only; including non-EXACT measurements requires a loud
  opt-in and they are reported separately, never blended into the
  headline total. The classifier reads track (a)'s nested
  `vault_evidence` (`VaultIdentification`: method,
  `candidate_*_vaults`, `checks`) and the flat aliases.
- **Five-pool classifications (VERIFIED against the accuracy
  investigation record):** corrected L(T) — ACT $749,581,
  JOB $131,860, ABR $3,802,283, GROKTIMUS $84,454, Pnut $93,302 —
  classify as JOB/ABR/GROKTIMUS/Pnut **EXACT** (up to valuation
  uncertainty ~±0.8%) and ACT **APPROXIMATE** (same-second ordering
  ambiguity, error bounded ~$3 on the total). The five RECORDED
  (pre-fix) measurements classify **APPROXIMATE**: at record time
  the intervening-activity check had not been run, so none may
  present itself as exact L(T).
- **Tests:** 80 new tests (track (c)) + 26 vault-discovery tests
  (track (a)). Full suite at milestone end (coordinator's
  independent run, 3 Dec 2026): **310 passed, 0 failed (67.37 s).**
  The 6 live ACT/Pnut failures seen mid-milestone were the
  18-account direct-swap shape (vaults at [5]/[6], `ammTargetOrders`
  at [4]); fixed by the length-keyed layout in commit `3e7ab60`.
- **Multi-hop vault fix — VERIFIED LANDED** (track (a), commit
  `3e7ab60`): Layer 1 binds vaults by address through the pool's
  swap instruction (Raydium AMM V4 length-keyed 17/18-account
  layouts, PumpSwap), verified against `postTokenBalances`; Layer 2
  owner+mint fallback only when unambiguous; Layer 3 fails loud.
  All five saved boundary txs reproduce vault addresses/balances
  exactly. Coverage: Raydium AMM V4 + PumpSwap only — LaunchLab
  shapes unhandled, CPMM/CLMM unhandled (UNKNOWN), ALT ordering
  unverified live (no saved transaction uses loaded addresses).
- **Expanded validation — 15 pools** (track (b), commit `2922a11`):
  8 EXACT, 3 APPROXIMATE, 4 UNAVAILABLE (see
  `research/signal_a/expanded_validation.md`). Two corrections: M3
  Chadmas $32,289.84 → $32,070.13 (−0.68%, boundary not
  on-chain-last); I5 ABR-duplicate $115,741.13 → $0.00028 (−100%,
  LP remove 2 s after a 24 h-stale boundary emptied the pool).
  Queued L1/L2/I4 re-measurement (coordinator): all three still
  REFUSED under the fixed code — LaunchLab/bonding curves remain
  UNAVAILABLE (D-17).
- **CORRECTION (audit milestone, 3 Dec 2026, D-22):** the
  "8 EXACT, 3 APPROXIMATE, 4 UNAVAILABLE" tally above is
  superseded. Corrected tally: **0 EXACT / 11 APPROXIMATE / 4
  UNAVAILABLE** (D-20: A1 CLAUDIA EXACT → APPROXIMATE, side gap
  2.539% > 2%; D-21: rules v2026-12-03.3 require proven walk
  completeness and demonstrated deposit detection — no current
  measurement carries those attestations). Values unchanged; only
  labels. The M3/I5 corrections and the multi-hop fix are
  unaffected. Full reconciliation:
  `research/signal_a/classification_reconciliation.md`; deposit
  investigation: `research/signal_a/lp_deposit_detection.md`.
- **Cohort-readiness verdict: CONDITIONAL NO for unrestricted
  cohort scale; CONDITIONAL GO for a scoped pilot** (D-16,
  coordinator's synthesis). The experiment-runner wiring that stamps
  classifications onto measurements before the Signal A experiment
  consumes them does not exist yet.
- **D-17 scope lock (D-19, founder, 3 Dec 2026).** The coordinator's
  D-17 draft is superseded (preserved verbatim in
  `docs/DECISIONS.md`); the founder-approved lock governs: pilot
  scope is Raydium AMM V4 SOL-quote + PumpSwap SOL-quote pools
  only. OUT: Raydium LaunchLab, pump.fun bonding curves, Meteora
  USDC-quote pools, CPMM and CLMM until independently investigated.
  Pilot boundary, not a permanent product limitation; the EXACT-only
  default remains mandatory; the Signal A experiment is NOT yet
  authorised to consume these measurements. The experiment-runner
  eligibility gate is built (`src/tailproof/experiments/
  eligibility.py`, 41 tests): D-19 scope enforcement with explicit
  per-pool rejection reasons, EXACT-only default with loud opt-in
  reported separately, event-verification evidence required on every
  admitted record, and the `BoundaryTrade` record type (price,
  timestamp, slot, signature) with write-once persistence in the
  evidence store. The measurement-side wiring that stamps the
  boundary Trade onto results at measurement time is designed but
  NOT implemented (`route_c.py` belongs to track (a)); until it
  lands, the gate admits nothing — the fail-closed consequence of
  D-18, since no measurement so far carries a saved boundary Trade.

## Open questions (carried forward)

1. Can Signal A beat the cohort base rate out-of-sample? (Gate 1 —
   the decisive unknown.)
2. What is the population frame? (Old Faithful method passes on the
   tested window; full-day reconstruction and Feb–Sep build host
   undecided — founder decision; see `docs/DECISIONS.md` D-11.)
3. What is Route C's ground-truth accuracy for L(T) at cohort
   scale? (Five-pool accuracy answered — JOB/ABR/GROKTIMUS/Pnut
   EXACT, ACT APPROXIMATE with a ~$3 bound; 15-pool sample answered
   8 EXACT / 3 APPROXIMATE / 4 UNAVAILABLE at the time — CORRECTED
   by the audit milestone (D-22) to 0 EXACT / 11 APPROXIMATE / 4
   UNAVAILABLE under rules v2026-12-03.3; remaining: multi-hop
   boundary frequency — fix landed and verified, frequency at cohort
   scale UNKNOWN — public-RPC reliability at 3,000-pool scale,
   independent reserve cross-check.)
4. Which CoinGecko tier unlocks the gated endpoints, and what is the
   exact daily-OHLCV depth rule? (UNKNOWN.)
5. Can the secondary flag (unique traders < 100) be measured at $0,
   or must the manifest drop it (founder decision, not applied)?
6. LaunchLab curve→CPMM lineage — by which source? (UNKNOWN; blocks
   MEDIUM+ identity confidence for LaunchLab tokens.)
7. Did I1/I2/I4 graduate within ~a minute, or is their earlier curve
  history unindexed? (UNKNOWN.)
8. Does `include_empty_intervals` fill no-trade minutes? (UNKNOWN —
   feasibility test inconclusive.)
9. All LaunchLab/CPMM discriminators and the `migrate_v2`
   discriminator are single-source; re-verify against current IDLs.
10. Is there agent/API call volume at a price above $0.02/check?
    (UNKNOWN — the commercial gate.)
11. What are the LaunchLab instruction shapes, and do CPMM/CLMM
    vault ownership/layouts admit a defensible Route C variant?
    (UNKNOWN — both are out of the D-19 pilot scope until
    independently investigated; no CPMM/CLMM transaction exists in
    repo evidence.)
12. When will the boundary Trade be stamped onto measurements at
    measurement time (the `route_c.py` wiring for D-18)? Until it
    lands, the eligibility gate admits nothing — pre-D-18
    measurements are inadmissible until re-measured with the Trade
    saved. (Open — track (a) owns `route_c.py`.)
