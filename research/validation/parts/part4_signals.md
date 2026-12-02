# Part 4 — Predictive signal validation

**Scope note:** no model was built and no backtest was run in this
assignment, per the mission boundary. What follows is the validation
*design* for each signal — exact definitions, data requirements, outcomes,
baselines and testability — plus a status verdict based on whether the
data to run that design exists and whether the signal is even observable
before the outcome it claims to predict. A signal earns VALIDATED only
from actual out-of-sample results; none has them, so none is VALIDATED.

## Shared validation protocol (applies to all four signals)

- **Population:** a defined launch cohort from the Part 2 population
  frame (creation events only — never trending/discoverable lists), with
  inactive and failed tokens retained. No signal is tested on the 18-pool
  feasibility sample; it is far too small and survivorship-biased.
- **Chronological split:** train on an early cohort, validate on a middle
  cohort, test on a later cohort (e.g. launches Jan–Mar 2026 / Apr–Jun /
  Jul–Sep, or the Oct 2026 Anceta window as a test cohort). Thresholds
  are set on train, frozen, and evaluated once on test. Optimising and
  evaluating on the same observations is prohibited.
- **Known-at discipline:** every feature uses only data timestamped at or
  before the observation time. No feature may use the pool endpoint's
  *current* reserve, the *current* holder list, or any value that is only
  known after the observation. GeckoTerminal's pool endpoint returns
  current state only — it cannot supply a historical feature value.
- **Baseline:** the cohort base rate for the same outcome and window.
  The best published base rates (see below) are ~27.5% rugged among
  traded pump.fun tokens (Anceta, Oct 2026) and ~1.8% graduation. A
  signal must beat the base rate by a margin outside its confidence
  interval, and must be reported as precision/recall (or lift) — never
  as accuracy, which the base rate dominates.
- **Uncertainty:** Wilson 95% confidence intervals on all rates; sample
  sizes chosen so the interval on the flagged group's outcome rate is
  narrower than the claimed lift. Illustrative power note: to distinguish
  a flagged-group rug rate of 35% from a 27.5% base rate at 80% power,
  roughly 1,500 flagged and 1,500 unflagged tokens are needed — so a
  credible test needs thousands of tokens per cohort, not dozens.
- **Confounders (all signals):** token age at observation, market-cap /
  liquidity tier, launchpad, creator history, market regime (SOL price,
  overall launch volume), and whether the token graduated. Report
  stratified results (e.g. graduated vs ungraduated) alongside pooled
  results.
- **Adverse outcomes (standardised):** O1 = price ≥80% below its
  post-observation peak within the window *and* no recovery above −50%
  by window end (the Anceta rug definition, adapted); O2 = pool death
  (no trades for 30 consecutive days after the window); O3 = liquidity
  removal event (Signal B's own outcome must not be its own input).
  Outcomes are measured from *price/pool data*, never from a competitor's
  label.

**Base rates used (sources, all secondary — treat as calibration, not
ground truth):** Anceta Solana Rug Pull Report, Oct 2026
(https://anceta.com/research/solana-rug-pull-report-october-2026):
346,512 pump.fun launches in 8 days; 55.6% had ≤2 holders at 10 minutes;
1.8% graduated; of the 153,941 that traded (≥3 holders at 10 min),
27.5% rugged (≥80% below peak with creator/launch wallets selling, or
collapsed and stopped trading); only 8.4% were judged survivors. Most
rugs are fast: of rugged tokens, 39.2% were already ≥80% below peak at
30 seconds, 65.4% at 1 minute, 85.2% at 10 minutes. Bitbase Research
(https://www.cmnrdz.com/blog/meme-coin-community-analysis), citing the
18.67M-token pump.fun dataset Jan 2024–Jun 2026: 4.55% remained actively
traded beyond 90 days; 68.67% recorded their last trade on launch day.
Solidus Labs 2025 (via WazirX coverage): 93% of ~388,000 Raydium pools
showed soft-rug characteristics; median Raydium rug ~$2,832. These
figures frame the central difficulty: **most tokens die, most die
fast, and most die small** — so a risk signal must predict *which*
tokens die *before* they do, in a population where death is the norm
and happens in minutes.

## Signal A — Abnormal volume relative to liquidity

**Exact definition (proposed):** at observation time t, compute
turnover = (USD volume in the trailing 24h, summed across the token's
pools) / (USD liquidity in the token's main pool at t). Flag if turnover
exceeds a threshold set on the training cohort, banded by liquidity
tier (the ratio's healthy range depends on pool size: thin pools churn
faster). A second, stronger form adds wallet breadth: unique traders in
the window / trade count — a high turnover with few unique wallets is
the wash-trading pattern (Birdeye's wash-trading detector flags volume
>~50× liquidity, high trade count against low unique wallets, and
buy≈sell volume; Kaiko flags volume >100× order-book depth).
**Observation timestamp:** t = a fixed age after pool creation (e.g.
6h, 24h) or a fixed clock time for already-live tokens; never "when the
ratio first looks high" (that is the outcome selecting the observation).
**Required input data:** trade-level volume and wallet counts per
window (not daily OHLCV alone — daily candles give volume but not
unique wallets, and CoinGecko's pool endpoint gives *current* liquidity
only, so the denominator at t is unavailable from CoinGecko); historical
pool reserves at t.
**Prediction window:** 7 days after t (and 30 days as a secondary).
**Adverse outcome:** O1 (≥80% below peak, no recovery) or O2 (pool
death) within the window.
**Comparison population:** all tokens in the cohort observed at the same
age; flagged vs unflagged.
**Baseline:** cohort rug/death rate in the window (~27.5% rugged among
traded tokens, Anceta — but that is a whole-life rate, not a 7-day
post-24h rate; the correct baseline must be computed from the test
cohort itself).
**Out-of-sample:** thresholds from train cohort, frozen, evaluated on
the later test cohort; report precision, recall, lift over baseline,
Wilson CIs.
**Sample size:** thousands per cohort (see protocol).
**Confounders:** age, liquidity tier, graduation status (graduated
tokens have deeper pools and different turnover physics), market regime,
wash-trading cost (wash swaps pay pool fees + gas, so the ratio's
informative range is bounded by economics).
**Data limitations:** **CoinGecko cannot supply this signal
historically** — no historical liquidity series, no unique-wallet counts,
no trade-level data. It requires a trade-level provider (Birdeye trade
data / Helius enhanced transactions / an indexer — see Part 3). Daily
OHLCV volume is usable for the numerator only if the denominator comes
from elsewhere, and the two sources must be joined on the same pool and
timestamp.
**Status: UNVALIDATED.** The ratio is a recognised wash-trading screen
(Birdeye, Kaiko thresholds cited above), but no published result shows
it *predicting* a subsequent adverse outcome out-of-sample on Solana
memecoins, and the data to run the test is not in the current stack.
Testable — but only after the Part 3 trade-level source is in place.
First-gate candidate: it is the most directly measurable of the four.

## Signal B — Liquidity removal

**Exact definition (proposed):** a removal event = USD liquidity in the
token's main pool falls by ≥50% within a 1-hour (or 24-hour) window,
measured from on-chain reserve changes, excluding (a) migration events
(a known graduation/migration instruction for the same mint, with a
destination pool created within the window — see Part 2), and (b)
removals that are reversed within the window (ordinary LP
rebalancing). Two severities: partial (50–90%) and near-total (>90%).
**Observation timestamp:** the end of the window in which the removal
is first *observable* on-chain (reserve change confirmed in a
finalised slot) — not the time a price chart later shows the effect.
**Required input data:** a time series of pool reserves (or LP-token
burn/mint events) at ≤1h resolution; migration event records for the
same mint; price series for the outcome.
**Prediction window:** 24h and 7 days after the observation.
**Adverse outcome:** O1 or O2 within the window; a secondary outcome is
"price ≥50% below the pre-removal price within 24h".
**Comparison population:** tokens with a removal event vs matched tokens
without one (matched on age, liquidity tier, graduation status).
**Baseline:** cohort O1/O2 rate over the same windows.
**Out-of-sample:** as per protocol; thresholds (50%/90%) frozen on
train.
**Sample size:** thousands per cohort; removal events are common in the
population (Solidus: 93% of Raydium pools showed soft-rug
characteristics — so the signal's value is in *timing and severity*,
not in the mere existence of a removal).
**Confounders:** migration (the dominant false positive — a graduation
*is* a liquidity move out of the curve pool); LP rebalancing and
fee-harvesting; pool age; the fact that most removals follow, rather
than precede, a price collapse (sellers exit, then LPs pull).
**Data limitations:** CoinGecko has no historical liquidity series and
no LP events — **unavailable from CoinGecko**. Requires on-chain reserve
reconstruction (Helius/indexer) or a provider with historical liquidity
(see Part 3).
**The timing problem (HYPOTHESIS, grounded in Anceta's timing data):**
65.4% of rugged tokens were already ≥80% below peak within 1 minute
of launch, and 85.2% within 10 minutes. For the dominant pump.fun rug
pattern, the adverse outcome happens *before* any 1-hour or 24-hour
observation window closes — the signal would be describing the rug,
not predicting it. Signal B may still have predictive value for
*graduated* tokens (slower, larger pools, where a removal precedes the
collapse by hours), but for ungraduated tokens it is likely
post-hoc. This must be tested separately by population, not pooled.
**Status: UNVALIDATED.** Testable in principle for graduated tokens;
probably descriptive rather than predictive for ungraduated tokens.
Not the best first gate.

## Signal C — Top-holder concentration

**Exact definition (proposed):** at observation time t, compute the
share of circulating supply held by the top 10 wallets, **excluding**
the liquidity-pool accounts, the bonding-curve account, burn addresses,
and known exchange/protocol wallets. Two variants: (i) raw top-10 share;
(ii) cluster-adjusted share, where wallets funded from the same source
within a short window are merged (funding-graph clustering). Flag if
top-10 share exceeds a threshold set on train (published rules of thumb
are 30–40%; one secondary source cites top-10 >50% → 73% failure within
12 months, and top-10 30–40% → 34% — theledgermind.com citing CoinGecko
data; **treat as unverified secondary, not evidence**).
**Observation timestamp:** t = fixed age after creation (e.g. 1h, 24h)
or at graduation, using the holder snapshot *at t*.
**Required input data:** historical holder snapshots at t (balances per
wallet, at a known slot) — plus funding-graph data for the clustered
variant.
**Prediction window:** 7 and 30 days after t.
**Adverse outcome:** O1 or O2.
**Comparison population:** cohort tokens at the same age; flagged vs
unflagged, stratified by graduated/ungraduated.
**Baseline:** cohort O1/O2 rate.
**Out-of-sample:** as per protocol; thresholds frozen on train.
**Sample size:** thousands per cohort.
**Confounders (severe):** the LP/bonding-curve exclusion changes the
number by tens of percentage points (Raydium AMM commonly holds 30–50%
of supply); exchange wallets look like insiders on large tokens;
bundler/sniper wallets split supply across many fresh wallets, so raw
top-10 *understates* true concentration exactly where it matters most
— the clustered variant is the honest version, and it needs a funding
graph no current provider supplies out of the box; holder count and
concentration interact (a token with 50 holders and top-10 at 40% is a
different object from one with 50,000 holders at 40%).
**Data limitations:** **CoinGecko has no holder data at all** (current
or historical). Current holder lists exist (Birdeye, Solscan, Helius);
*historical* holder snapshots at a past slot require an archive indexer
or Tailproof's own capture — see Part 3. Without snapshots, the signal
can only be computed for tokens observed live going forward, which
means the first backtest cannot start until the capture has been
running.
**Status: UNVALIDATED.** The concentration→failure association is
widely asserted and mechanistically plausible (a few wallets *can*
crash the price), but no out-of-sample, known-at-time result was found
in this research, and the measurement itself (exclusions + clustering)
is the hard part. Do not present any concentration threshold as
validated until the backtest exists. The mission's warning stands: high
concentration does not automatically mean manipulation — it means a
small number of wallets *could* move the price, which is a risk
statement, not a manipulation finding.

## Signal D — Market-structure breakdown

**Exact definition (proposed):** a structural event is one of: BOS
(break of structure — close beyond a prior swing in the trend
direction), CHoCH (change of character — close beyond a prior swing
against the trend), a liquidity sweep (wick beyond a prior swing high/low
followed by a close back inside), displacement (an impulsive candle or
candle sequence breaking structure with above-average range), or
order-block failure (price returns to a previously respected
order-block zone and closes through it). Each event needs: event
timestamp (the candle that completes it), known-at timestamp (the close
of the confirming candle — never the swing's formation time), and an
explicit invalidation rule (the protected swing whose breach would void
the structure — see Scout's structure-gate discipline: Daily = context,
4H = thesis, 1H = setup development, 15M = execution; a Daily swing
must not silently substitute for a 4H protected swing).
**Observation timestamp:** the confirming candle's close.
**Required input data:** continuous, gap-free candle series at the
event timeframe, with timestamps; for memecoins this means 1m candles
with no-trade minutes handled explicitly (never silently forward-filled
— see feasibility report §6).
**Prediction window:** 24h and 7 days after confirmation.
**Adverse outcome:** O1 or O2; secondary: a defined drawdown (e.g.
≥30% below the confirmation close) within 24h.
**Comparison population:** tokens with the event vs matched tokens
without it, at the same age and liquidity tier; plus a "no-event"
baseline within the same token's history.
**Baseline:** cohort O1/O2 rate.
**Out-of-sample:** as per protocol; event definitions frozen before the
test cohort is touched.
**Sample size:** thousands of events (not tokens) per cohort; structure
events are rarer than volume flags, so the cohort must be large.
**Confounders (severe):** timeframe authority (a 1m BOS on a memecoin
is not the same object as a 1H BOS on a liquid market — Scout's
detectors were built and validated for the latter); gaps in the 1m
series break swing detection (the feasibility test found up to 47-minute
gaps in active pools and multi-day gaps in sparse ones); the bonding-curve
phase has essentially no 1m history (3 of 4 graduated pools: 1 candle),
so no structure can be defined there at all; most tokens die within
minutes, so a "structure breakdown" is usually just the death itself.
**Data limitations:** CoinGecko 1m is paginable but sparse and capped
(1,000 candles/call); daily is capped at ~183 days for active pools.
Scout's existing detectors are an asset *only* if re-validated on this
population — they must not be copied into a backtester on the assumption
that they transfer. Their value is methodological (event timestamps,
known-at discipline, protected-swing invalidation), not evidential.
**Status: NOT FEASIBLE WITH AVAILABLE DATA** for the target population
at 1m granularity via CoinGecko. A narrowed version — structure events
on *daily* candles for *graduated* tokens only — is testable in
principle, but that is a different, survivor-only population and would
need its own validation; it must not be presented as validating Signal D
for memecoins generally.

## Signal-validation matrix

| Signal | Status | Why | First testable on |
|---|---|---|---|
| A — Abnormal volume / liquidity | **UNVALIDATED** | Recognised screen (Birdeye ~50×, Kaiko 100×), no out-of-sample predictive result found; needs trade-level data CoinGecko lacks | Trade-level provider (Part 3); graduated + ungraduated cohorts at fixed ages |
| B — Liquidity removal | **UNVALIDATED** | Testable for graduated tokens; timing data suggests it describes rather than predicts rugs for ungraduated tokens (65% already −80% at 1 min) | On-chain reserve series; graduated cohort first |
| C — Top-holder concentration | **UNVALIDATED** | Plausible mechanism, no known-at-time out-of-sample result; measurement (LP/curve/exchange exclusions + wallet clustering) is the hard part; no historical snapshots in current stack | Historical holder snapshots (archive indexer or own capture) |
| D — Market-structure breakdown | **NOT FEASIBLE WITH AVAILABLE DATA** | 1m series too sparse/gappy for the target population; bonding-curve phase has ~no history; Scout detectors do not transfer without re-validation | Daily candles, graduated tokens only — a different, narrower claim |

**No signal is VALIDATED or PARTIALLY VALIDATED.** That is the honest
matrix: the product's central differentiation — historically validated
risk warnings — is currently an unproven claim for all four signals.

## Recommended first proof (the next milestone)

**Signal A, on a defined cohort, with one claim:** "Tokens whose
24h volume exceeds N× their pool liquidity at 24h after creation,
with fewer than M unique traders, rug or die within 7 days at a rate
significantly above the cohort base rate." Test it on a single launch
cohort (train/validate/test split, thresholds frozen before the test
cohort), using a trade-level provider for volume/wallets and an
indexer for historical liquidity. If Signal A cannot beat the base
rate, the product's central claim fails at the first gate and that
result must be reported, not worked around by switching signals until
one passes (that would be optimisation on the test set). If it does
beat the base rate, the second gate is Signal B on graduated tokens,
and only then Signal C (which needs capture running first) and the
narrowed daily version of Signal D.
