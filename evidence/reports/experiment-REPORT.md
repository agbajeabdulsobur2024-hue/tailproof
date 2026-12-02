# Signal A Experiment — Final Report (2026-12-02)

**Experiment:** does abnormal trading volume relative to available
liquidity predict subsequent adverse outcomes for Solana token pools?
**Verdict: INCONCLUSIVE** — data quality, population size and historical
coverage prevent a defensible conclusion. No out-of-sample result exists,
because the experiment could not be run on a defensible population with
keyless data. This is a failure of data access, not of the signal: the
signal itself remains untested.

## 1. What was done

- Read the product-validation report, the feasibility investigation and
  the corrected 18-pool sample manifest; worked in the isolated
  `~/workspace/tailproof-experiment/` workspace; no original evidence
  overwritten (all new outputs timestamped, write-once); no Scout code
  touched; nothing built beyond the experiment itself.
- Defined the hypothesis, signal, outcomes, population, validation
  design and metrics, and froze them in
  `manifest/EXPERIMENT_MANIFEST_v1_2026-12-02.md` BEFORE any test-set
  evaluation (no test data exists, so nothing could leak).
- Implemented the signal/outcome/evaluation code
  (`code/signal_a.py`, sha256 `769bebc5…f709`), self-tested on synthetic
  fixtures only (log in `evidence/`; synthetic output is NOT a result).
- Probed every keyless route to historical liquidity and to a
  creation-event population (`parts/keyless_sources.md`, probe script
  and timestamped probe evidence in `evidence/keyless_probes/`).
- Independently inspected STA's original sources
  (`parts/sta_comparison.md`).

## 2. Hypothesis and signal (frozen)

**Primary hypothesis:** pools with unusually high trading volume
relative to available liquidity have a higher probability of a
subsequent adverse outcome than comparable pools without that signal.

**Signal (frozen, manifest §3):** at T = pool creation + 24h,
R = V / L, where V = USD volume in [T−24h, T) and L = USD liquidity at
T. **Flag if R > 50** (threshold grounded in Birdeye's published
wash-trading detector, not fitted to Tailproof data). Secondary flag:
R > 50 AND unique traders < 100. Sensitivity grid {25, 50, 100} is
compared on train/validation only; the primary stays 50 regardless.
Stratification pre-registered by liquidity tier, launchpad, cohort
month and lifecycle stage. Missing V or L is recorded as missing, never
imputed or treated as zero.

## 3. Outcomes (primary selected before any test evaluation)

- **Primary O-A — severe liquidity deterioration:** liquidity ≤50% of
  L(T) at some point in (T, T+7d] AND still ≤50% at T+7d.
- **Secondary O-B — sustained inactivity:** zero trades in [T+27d, T+30d].
- **Secondary O-C — price deterioration:** close ≥50% below price at T
  in (T, T+7d], not recovered above −30% by T+7d.
- **Secondary O-D — pool failure/abandonment:** zero trades for 30 days
  after T AND liquidity ≤ $100 at T+30d.
- **Migration is not failure:** a migration inside a window censors the
  pool-level outcome at the migration timestamp; token-level outcomes
  follow the destination pool.

## 4. Population — attempted, not built

**Stop condition met (mission §4): the available population is too
small and biased.** Full record in
`population/POPULATION_MANIFEST_v1_2026-12-02.md`. What was tried:
GeckoTerminal `new_pools` (capped at ~10 pages, ~5 minutes of
launches — cannot reach any historical cohort); dex-pool lists
(activity-ranked, survivorship-biased); token→pools (per-mint only);
public RPC program-history walk (infeasible without an indexer);
pump.fun frontend API (blocked); DeFiLlama (daily TVL for 4,371 Solana
pools, but no PumpSwap, ~$10k TVL floor, no pool address, and a
current-survivor frame — using it would test Signal A on the opposite
of the target population, so it was REJECTED as the frame); Solscan
public API (dead); Raydium api-v3 (current state only); Dune without a
key (401); DexScreener/Jupiter (current state only); SonarX
(contact-led); BigQuery public dataset (frozen Mar 2025, needs GCP).

The only pool population in the workspace is the feasibility sample
(n=18, selected from activity-ranked lists, no historical liquidity
series) — insufficient against a ~1,500-per-group power requirement and
unable to supply the signal's denominator. It was not used.

## 5. Point-in-time integrity

Enforced by construction in the code: signal functions take only data
≤ T; outcome functions only data > T; current pool state is never used
as L(T); no missing candles are filled; migrations are handled
explicitly (§3). No data was collected, so no integrity violation could
occur — and none is claimed.

## 6. Validation design (frozen, not executed)

Chronological cohorts by pool creation: train Feb–Apr 2026, validation
May–Jun 2026, test Jul–Sep 2026 (untouched). Comparison: flagged vs
unflagged vs cohort base rate; stratification per §2; clustering by
token (cluster-bootstrap CIs, seed 20261202); Wilson 95% CIs on all
rates. The design was frozen before any test data existed.

## 7. Performance metrics — NOT AVAILABLE

No eligible pools, no flagged/unflagged rates, no risk difference, no
precision/recall, no lead time — because no population and no liquidity
series exist to compute them on. The metric definitions and the code
that computes them are frozen (manifest §6, `code/signal_a.py`
`evaluate()`); the results table is empty by design, not by omission.
Reporting a percentage from the 18-pool sample or from the DeFiLlama
survivor subset would have been misleading, and was not done.

## 8. STA methodology comparison (full: parts/sta_comparison.md)

STA's 81%-vs-46% figures are **VERIFIED** from its own pages (flagged
N=9,392 vs zero-flag N=324, cohort 31 Oct–01 Dec 2026, 24h window;
Wilson CIs flagged [80.2%, 81.8%], clean [40.7%, 51.4%]; risk ratio
1.76 [1.56, 1.98]). But the headline flatters STA: the flagged group is
~97% of its population and the overall base rate is ~80% pulled in 24h,
so flagged precision (81%) barely beats "always predict pull". Red-flag
count does not predict risk monotonically (3+ flags: 45% vs 2+ flags:
53%). **Timing is reactive, not predictive** — median flag-to-pull
16.7 min on already-trending tokens; STA is a detection product
(3.7 min median alert delay). **Out-of-sample status is split:** the
flag comparison is descriptive (fixed rules, no holdout); the risk-score
model has a time-based test (AUC 0.68 [0.64, 0.72], n=2,829, 22 Nov–
01 Dec) but calibration under-predicts in every band, the live model is
refit nightly and recalibrated hourly, and features/weights are private.
Reproducibility is the best in this market but incomplete (flag rules
and pull definition published; daily prediction logs downloadable with
SHA-256 fingerprints; every alert has a public proof page — but the
trending population is not independently re-derivable, logs contain
`pulled_before_log: true` entries of unclear handling, and no
independent audit exists). **STA is NOT a valid benchmark for Signal A:**
different population (trending-only, ~80% base rate vs ~27.5% for all
launches), different signal (no volume/liquidity ratio in its flags),
different timing (minutes vs days), different outcome (migrations
included as pulls). It is useful as a methodological floor (time-based
testing, leakage checks, tamper-evident logs); Tailproof's additional
value — if Signal A validates — is any-token coverage, a
volume/liquidity claim, migration-aware outcomes, longer horizons, and
a bias-free population.

## 9. Data-provider verification (full: data/DATA_COVERAGE_v1_2026-12-02.md)

CoinGecko free is sufficient for daily OHLCV price/volume only. It
cannot supply historical liquidity (pool endpoint is current-state
only; `liquidity_events` is 401 on free tier) or windowed volume or
unique-trader counts. Birdeye without a key is 401 (verified). The
cheapest verified route to the missing fields is Birdeye Lite ($39/mo),
but its depth on old/inactive tokens still needs the keyed probe Part 3
specified. The population needs Bitquery datasets (from $300 + $600) or
an Old Faithful replay, cross-checked with Dune ($65/mo). Cheapest
credible path: Birdeye Lite + Dune ≈ $104/mo if Dune's tables verify.
Spent on this attempt: **$0**. No accounts created, no keys requested,
no payments made.

## 10. Experiment integrity

Frozen manifest v1 (population, sources, observation period, signal,
thresholds, outcomes, exclusions, train/validation/test boundaries,
metrics, code version + hash, data hashes — none yet, as no data was
collected). All new outputs write-once and timestamped; original
evidence untouched; every probe response preserved in
`evidence/keyless_probes/`; retries recorded without overwriting. The
final results are independently reproducible in the sense that matters
here: any party can re-run the probes, re-read the manifest, and see
exactly why the experiment stopped.

## 11. Final verdict

### INCONCLUSIVE

Data quality, population size and historical coverage prevent a
defensible conclusion. The signal was not disproven — it was not tested.
No predictive claim about Signal A may be displayed, quoted or built
on from this experiment.

## 12. Recommendation

The unblock is small and specific: **one Birdeye API key (free tier
first, $0) plus the keyed probes Part 3 specified, and one population
source (Bitquery or Old Faithful).** With those, the frozen manifest
runs as written — no redesign needed. Sequence:

1. Obtain a Birdeye key (free tier) and run the keyed probes on 3–5
   old/inactive tokens (liquidity history, time-ranged trades). If the
   free tier lacks those endpoints, Birdeye Lite ($39/mo).
2. Procure the population source (Bitquery datasets or Old Faithful
   replay) and build the Feb–Sep 2026 creation-event frame with the
   Dune cross-check.
3. Run manifest v1 as written. If the test cohort is under-powered,
   report INCONCLUSIVE on power grounds rather than shrinking the
   cohorts to fit.
4. Only if Gate 1 passes (Signal A beats the base rate out-of-sample)
   proceed to Signals B/C and to any product build.

**What not to do:** do not run a substitute experiment on the DeFiLlama
survivor subset or the 18-pool sample and present it as Signal A
validation; do not lower the population standard to get a result; do
not treat STA's 81% as a benchmark or a target.

## 12 deliverables — status

1. Frozen experiment manifest — DONE (`manifest/…v1…md`).
2. Population manifest — DONE (attempted, stopped, documented).
3. Data coverage report — DONE (`data/DATA_COVERAGE_v1…md`).
4. Signal definition and implementation — DONE (`code/signal_a.py`,
   self-test passes on synthetic fixtures).
5. Reproducible experiment code — DONE (same file; stdlib only).
6. Out-of-sample results — NOT AVAILABLE (no data; see §7).
7. Comparison against cohort base rates — NOT AVAILABLE (no data).
8. STA methodology comparison — DONE (`parts/sta_comparison.md`).
9. Limitations and unresolved questions — see §10 of this report and
   below.
10. Final verdict and recommendation — INCONCLUSIVE; see §11–12.

## Limitations and unresolved questions

- Whether Birdeye's free tier includes liquidity history and
  time-ranged trades (keyed probe needed).
- Whether Dune's `pumpdotfun_solana.*` tables exist and `dex_solana.trades`
  carries pool addresses (catalog check needed).
- Whether Bitquery's datasets cover pre-Oct-2025 creation events with
  pool addresses (sample check needed).
- LaunchLab curve→CPMM lineage (UNKNOWN — blocks token-level outcomes
  for LaunchLab tokens).
- The exact CoinGecko daily-OHLCV depth rule and the tier that unlocks
  `liquidity_events` / `top_holders` (UNKNOWN).
- Whether the test cohort (Jul–Sep 2026) will reach the ~1,500-per-group
  power threshold once built (UNKNOWN until the frame exists).
- STA's `pulled_before_log` handling in its AUC test (UNKNOWN).

## Addendum — keyed Birdeye probes, 2 Dec 2026 (after the INCONCLUSIVE verdict)

The user created a free Birdeye account and saved the API key to the
secure connector `custom.birdeye`. The keyed probes specified in Part 3
of the validation report were run the same evening (20 calls, run
`20261202T182858Z`, report
`evidence/birdeye_keyed_probes/PROBE_REPORT_2026-12-02.md`).

- Key works. Standard (free) plan confirmed: 30,000 CU/mo, 1 req/sec,
  146 CU spent on the whole probe run, 29,854 CU remaining.
- Daily OHLCV depth verified to creation on the free tier: ACT 774
  candles 2024-10-20 → 2026-12-02, JOB 37, ABR 4. Price/volume history
  is available back to creation, including for old tokens.
- Historical liquidity and windowed trades are GATED to Lite and
  above. `liquidity/ohlc/pair`, `liquidity/history/pair` and
  `txs/token/seek_by_time` all returned 401 ("lacks sufficient
  permissions") on all 5 tokens/pools tested, matching Birdeye's own
  accessibility table. This is a plan gate, not a bad key.
- Consequence: the free tier CANNOT measure Signal A as frozen (it
  needs windowed volume and liquidity at T). Lite ($39/mo) unlocks all
  three gated endpoints. No money spent; key stays on Standard.
- The population frame remains a separate, unsolved blocker: Birdeye
  is address-keyed and cannot enumerate the Feb–Sep 2026 creation
  population. That still needs Bitquery datasets or an Old Faithful
  replay.
- The verdict stays INCONCLUSIVE. Decision (user, 2 Dec 2026
  evening): leave it inconclusive for now. No Lite upgrade, no
  spend. The probe evidence and the connector remain in place if he
  revisits it.

## Addendum — keyed CoinGecko probes, 2 Dec 2026 (paid key)

After choosing to leave the experiment inconclusive, the user obtained
a paid CoinGecko API key and asked whether it could measure Signal A.
The key was saved to the secure connector `custom.coingecko`, and the
probes were run the same evening (runs `20261202T183523Z`,
`20261202T183707Z`, `20261202T183817Z`, report
`evidence/coingecko_keyed_probes/PROBE_REPORT_2026-12-02.md`).

- Key works. `/key` reports plan `"Other"`, 500 requests/min, 500,000
  monthly calls, 0 used at probe time.
- Volume V: SOLVED, exactly. `trades/range` with ISO `from`/`to`
  returns trade-level data inside the observation window for all 5
  pools (Raydium and PumpSwap). Unix timestamps silently returned 0
  trades for PumpSwap pools; ISO strings must be used. Full-window
  volume needs cursor pagination (100 trades/page), so cost scales
  with trade count and must be budgeted across a ~3,000-pool cohort.
- Volume via hourly pool OHLCV works for Raydium only: ACT returned 24
  contiguous hourly candles, volume sum $140,070,974.89. For PumpSwap
  pools, `before_timestamp` returns empty lists at every date tested
  (Oct 28, Nov 1, Nov 15, Dec 1) while the same call without it returns
  the latest 24 candles — historical OHLCV is not available for
  PumpSwap pools.
- Liquidity L: UNSOLVED on CoinGecko, paid key included.
  `liquidity_events` returns 400 ("not tracked for this network or
  DEX") for Raydium pools, and 200 but sparse and reserve-less for
  PumpSwap pools (JOB: 2 events, both weeks after T; ABR and GROKTIMUS:
  0). No endpoint returns a historical reserve at T. The pool endpoint's
  current reserve is also unreliable on long-tail pools (ABR reports a
  $3.5B reserve against a $3.2k FDV).
- `top_holders` works (current snapshot, ACT verified) — relevant to
  Signal C, not Signal A.
- Pool creation times: CoinGecko's `pool_created_at` is earlier than the
  creation values in the feasibility sample (ACT 11:36:39Z vs 13:36,
  JOB 19:13:28Z vs 19:53). T must come from `pool_created_at` if the
  experiment runs on CoinGecko.
- Consequence: the paid CoinGecko key removes the volume half of the
  problem but does NOT unblock Signal A as frozen. The liquidity half
  still needs Birdeye Lite ($39/mo, untested on a paid key) or another
  source. The population frame remains unsolved (new-pools covers only
  the past 48 hours).
- The verdict stays INCONCLUSIVE. The user's call is pending: combine
  CoinGecko (volume) with Birdeye Lite (liquidity) and then procure the
  population source, or leave it inconclusive.
