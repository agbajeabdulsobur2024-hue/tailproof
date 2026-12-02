# Signal A Experiment — Frozen Manifest v1 (2026-12-02)

**Status: FROZEN. No data has been collected under this manifest yet.**
**Verdict of the run attempted under it: INCONCLUSIVE — see
`../REPORT.md`. The manifest is preserved unchanged so the experiment
can be run when the blocking input (a keyed provider — see §2) is
available. Any change to this manifest requires a new version; v1 must
never be edited in place.**

**Standing instruction (user, 2 Dec 2026 19:12 WAT):** when the user is
not present, accept the requests needed for this job — after reading
what each request needs. This covers runtime/permission approvals
required to run the experiment. It does not authorise spending money,
creating accounts in the user's name, or changing production systems;
those need a separate explicit approval.

## 1. Population definition

- **Frame:** creation events only. Every Solana token pool created by
  the pump.fun program, Raydium LaunchLab, or Raydium CPMM/AMM v4
  migration, in the cohort windows below. Never a live, ranked,
  trending or activity-filtered list. Never a CoinGecko listing.
- **Unit of analysis:** pool. **Clustering unit:** token (mint address).
  Multiple pools of one token are NOT independent observations.
- **Cohorts (chronological, by pool creation timestamp):**
  - Train: pools created 2026-02-01T00:00:00Z – 2026-04-30T23:59:59Z
  - Validation: pools created 2026-05-01T00:00:00Z – 2026-06-30T23:59:59Z
  - Test (untouched): pools created 2026-07-01T00:00:00Z – 2026-09-30T23:59:59Z
  - The test cohort must not influence signal definitions, thresholds
    or parameter selection. Thresholds are set on train, checked on
    validation, frozen, then evaluated once on test.
- **Recorded per pool:** token mint, pool address, launchpad
  (pump.fun / LaunchLab / other), creation timestamp (slot + block
  time + signature), migration lineage (source curve → destination pool,
  migration slot/signature, or none), pool age at T, liquidity at T,
  historical data coverage flags, last observed trading activity,
  outcome classification. Token-level outcomes recorded separately from
  pool-level outcomes.
- **Minimum viable size:** ~1,500 flagged and ~1,500 unflagged pools in
  the test cohort (power note: distinguishing a flagged rug rate of
  35% from a 27.5% base rate at 80% power needs roughly this scale).
  If the test cohort is smaller, the verdict is INCONCLUSIVE on power
  grounds, not a failure of the signal.

## 2. Data sources

| Field | Provider | Status at v1 freeze |
|---|---|---|
| Pool creation events, migration lineage | Bitquery Data Store Pump.fun Parquet + Solana DEX Trades/Pools (primary); cross-check Dune `pumpdotfun_solana.*` | NOT YET PROCURED — needs a keyed account. Bitquery from $300 + $600 (Part 2). Cheaper alternative if validated: Old Faithful replay (Part 2). |
| Trailing volume, unique traders, liquidity history at T | Birdeye Lite (time-ranged trades incl. `pump_dot_fun`, liquidity history from 2024-01-01, holder-count history) | NOT YET PROCURED — needs an API key. $39/mo. Free tier (30k CU/mo) must be probed first; it may not include the needed endpoints. |
| Daily OHLCV (price, volume) | CoinGecko free (GeckoTerminal) | AVAILABLE keyless. Verified in the feasibility test (18 pools). |
| Point-in-time reserves/holders at past slots (fallback/cross-check) | Alchemy free (Account Archive from Jul 2025) / Helius free | NOT YET PROCURED — needs API keys (free tiers). |
| Per-token bonding-curve history | Helius free (Parsed Events Scan) | NOT YET PROCURED — needs an API key. |

**Keyless sources tested and REJECTED for this experiment (evidence in
`../parts/keyless_sources.md` and `../evidence/keyless_probes/`):**
Birdeye without a key (401); GeckoTerminal `new_pools` (capped at ~10
pages, ~5 minutes of launches); pump.fun frontend API (Cloudflare 530);
Solscan public API (dead); Raydium api-v3 (current state only);
Dune without a key (401); DexScreener/Jupiter (current state only);
DeFiLlama yields API (daily TVL history for 4,371 Solana pools, but
no PumpSwap, ~$10k TVL floor, no Solana pool address in the record,
and a current-survivor frame — using it would measure Signal A on the
opposite of the target population, so it is REJECTED as the frame; it
remains a corroboration source only).

**Reconciliation rule:** never silently combine inconsistent provider
measurements. Volume and liquidity for one pool at one timestamp must
come from the same provider unless a cross-check is recorded; any
discrepancy >5% between providers for the same field is logged and the
pool is flagged for review, not averaged.

## 3. Observation period and signal definition

- **Observation time T:** pool creation + 24 hours (fixed age — age is
  controlled by design, not adjusted post hoc).
- **Signal (primary, frozen):** R = V / L, where V = USD volume in
  [T−24h, T) summed across the pool (all trades in the window, from
  Birdeye time-ranged trades), and L = USD liquidity (reserve value)
  of the pool at T (Birdeye liquidity history). **Flag if R > 50.**
  Threshold 50 is grounded in Birdeye's published wash-trading
  detector (volume >~50× liquidity), not fitted to any Tailproof data.
- **Secondary signal (frozen):** wash pattern — R > 50 AND unique
  traders in [T−24h, T) < 100.
- **Sensitivity analysis (train/validation only, frozen grid):**
  thresholds {25, 50, 100} compared on train, checked on validation;
  the primary stays 50 regardless of which looks best on validation.
  A relative-change variant (R_T / median R over trailing 7 days) is
  exploratory only, for graduated pools with ≥7 days of history.
- **Stratification (pre-registered):** by liquidity tier at T
  (L < $10k / $10k–$100k / >$100k), by launchpad (pump.fun /
  LaunchLab), by cohort month (market regime), and by lifecycle stage
  (ungraduated / graduated).
- **Missing data:** if V or L is missing at T, the pool's signal is
  recorded as missing (not zero, not imputed) and excluded from the
  flagged/unflagged comparison, with the exclusion count reported.
- **Known-at timestamp:** T itself — the signal uses only data
  timestamped ≤ T. The pool endpoint's current reserve must never be
  used as L(T).

## 4. Outcome definitions (primary selected BEFORE test evaluation)

**Primary outcome O-A — severe liquidity deterioration:** pool
liquidity falls to ≤50% of L(T) at some point in (T, T+7d] AND is still
≤50% of L(T) at T+7d. Measured from the Birdeye liquidity-history
series. If the series has no usable point at/after T+7d, the outcome is
missing (not False).

**Secondary outcomes (reported separately):**
- **O-B — sustained trading inactivity:** zero trades in the pool
  during [T+27d, T+30d].
- **O-C — significant price deterioration:** daily close falls ≥50%
  from the price at T at some point in (T, T+7d] and has not recovered
  above −30% by T+7d (price from CoinGecko daily OHLCV).
- **O-D — pool failure/abandonment:** zero trades for 30 consecutive
  days after T AND liquidity ≤ $100 at T+30d.

**Migration handling:** a migration is NOT a failure. If a migration
event for the same mint occurs inside an outcome window, the pool-level
outcome is censored at the migration timestamp (recorded as migrated,
not deteriorated); the token-level outcome follows the destination pool.
Token-level adverse outcome = the token's main (destination) pool meets
the outcome, or the token has no live pool at window end.

**Lead time:** for each flagged pool that meets the primary outcome,
lead time = (timestamp of first liquidity reading ≤50% of L(T)) − T,
reported as median and interquartile range.

## 5. Exclusion rules (pre-registered)

- Exclude pools with no price/volume data at all in [creation, T] AND
  no liquidity record at T (unmeasurable). Count and report.
- Exclude pools whose mint cannot be resolved to a single token
  (identity UNRESOLVED per Part 5 methodology). Count and report.
- Do NOT exclude pools because they died before T, because they never
  graduated, or because they have low volume — those are the population.
- Do NOT exclude pools retrospectively for surviving or failing.

## 6. Evaluation metrics

Per outcome (primary O-A first): eligible pools, independent tokens,
signal frequency, outcome base rate (with Wilson 95% CI), outcome rate
among flagged pools (Wilson CI), outcome rate among unflagged pools
(Wilson CI), absolute risk difference (with cluster-bootstrap 95% CI
resampling tokens, seed 20261202), relative risk, precision, recall,
false-positive rate, lead time (median/IQR), calibration (N/A — the
signal is binary, no probabilities are generated; state this rather
than inventing a calibration curve). Performance broken down by
launchpad, pool age (fixed at 24h by design — report by creation
cohort month instead), and liquidity category. All metrics computed by
`../code/signal_a.py` (`evaluate()`).

## 7. Train/validation/test boundaries

See §1. Test cohort (2026-07-01 – 2026-09-30) is untouched until the
signal, thresholds, outcomes and exclusions above are frozen — which
they are, in this manifest. No test-cohort data was read while writing
v1 (no test-cohort data exists in the workspace at all).

## 8. Code version and data hashes

- Implementation: `../code/signal_a.py`,
  sha256 `769bebc5b466c77e5a9eb78c27996695b91d0f9fd462c537e22536d579d1f709`
  (self-test passes on synthetic fixtures only — see
  `../evidence/20261202T191700Z_code_selftest_synthetic.log`; the
  synthetic output is NOT an experiment result).
- Data hashes: NONE YET — no experiment data has been collected under
  this manifest. Hashes of every raw response file will be recorded in
  `../data/` at collection time, write-once, with timestamps.
- Original evidence preserved: the feasibility investigation's raw
  cache was NOT overwritten; new outputs are timestamped files in
  `../evidence/`, never replacements.

## 9. STA comparison (summary; full: ../parts/sta_comparison.md)

STA's 81%-vs-46% figures are VERIFIED from its own pages (flagged
N=9,392 vs zero-flag N=324, cohort 31 Oct–01 Dec 2026, 24h window).
But STA is NOT a valid benchmark for Signal A: different population
(trending-only, ~80% base rate vs ~27.5% for all launches), different
signal (no volume/liquidity ratio in its flags), different timing
(reactive — median flag-to-pull 16.7 min on already-trending tokens),
different outcome (migrations included as pulls), and the flag
comparison is descriptive, not out-of-sample (its risk-score model does
have a time-based test, AUC 0.68 [0.64, 0.72], n=2,829 — but features
and weights are private and the live model is refit nightly). STA is
useful as a methodological floor (time-based testing, leakage checks,
tamper-evident logs), not as a benchmark Tailproof must beat on the
same numbers.
