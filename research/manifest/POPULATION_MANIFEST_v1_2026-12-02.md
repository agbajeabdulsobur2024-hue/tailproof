# Signal A Experiment — Population Manifest v1 (2026-12-02)

**Status: ATTEMPTED — no defensible population could be constructed
from keyless sources. This manifest records what was tried, what failed,
and what is needed. It is not a population.**

## 1. Target population (per manifest §1)

Creation-event frame: all Solana token pools created by pump.fun,
Raydium LaunchLab, or Raydium CPMM/AMM v4 migration, created
2026-02-01 – 2026-09-30, split into train (Feb–Apr), validation
(May–Jun) and test (Jul–Sep) cohorts. Inactive and failed pools
retained. Unit: pool. Cluster: token (mint).

## 2. Sources attempted (all keyless)

| Source | Method tried | Result (VERIFIED) |
|---|---|---|
| GeckoTerminal `new_pools` | Pages 1, 2, 3, 5, 10, 15, 20, 100 | Pages 1–10 work (200 pools, created within ~5 minutes of the call); page 15+ returns HTTP 401. Creation-ordered but capped at ~10 pages — cannot reach any historical cohort. |
| GeckoTerminal dex-pool lists | Feasibility test (prior work) | Activity-ranked; even page 10 of pump-fun pools has ≥1,633 trades/24h. Inactive pools never surface. Survivorship-biased by construction — rejected as a frame. |
| GeckoTerminal `tokens/{mint}/pools` | Feasibility test (prior work) | Per-mint only; returns quote-side pools too (must filter `base_token == mint`); 20 pools/page. Cannot enumerate a population. |
| Solana public RPC `getSignaturesForAddress` (pump.fun program) | Feasibility probe (prior work) | Works (3 signatures, one slot) but returns only the most recent signatures; walking back weeks needs `before=` pagination at 1,000 signatures/call against a program doing multiple transactions per slot, plus one `getTransaction` per signature to decode creates. Infeasible without an indexer. |
| pump.fun frontend API | `frontend-api.pump.fun/coins`, v2, `api.pump.fun` (this experiment, `parts/keyless_sources.md`) | Still blocked: 530 / 403 / 404. No bypass attempted. |
| DeFiLlama yields API | `/pools` + `/chart/{pool}` (this experiment) | Daily TVL history exists for 4,371 Solana pools — but no PumpSwap project, ~$10k TVL floor, no Solana pool address in the record (identity inferential), and the list is a current-survivor frame. REJECTED as the frame: measuring outcomes on pools conditioned on surviving to Dec 2026 with ≥$10k TVL would test Signal A on the opposite of the target population. |
| Solscan public API | Keyless endpoints | Dead (404 / connection closed); Pro API 401. |
| Raydium api-v3 | Pool-by-id | Current state only (TVL + day/week/month volume aggregates); no time series. |
| Dune (public) | Dashboards + API without a key | Dashboards viewable; API 401 without a key. No row-level data. |
| DexScreener / Jupiter | Public APIs | Current state only. |
| SonarX (Flipside successor) | Website | Contact-led onboarding; trial by request form only. No self-serve free tier. |
| Google BigQuery public Solana dataset | Research | Frozen at 31 Mar 2025; needs a GCP account/project. |

## 3. Available but insufficient population

The feasibility sample: 18 pools (5 active, 4 graduated bonding-curve
+ 1 inactive destination, 5 migrated destinations, 2 LaunchLab,
1 inactive other-DEX), in `~/workspace/tailproof-feasibility/sample.json`.
It is the only pool population in the workspace with verified pool
addresses and OHLCV — and it is **insufficient and biased** for this
experiment: n=18 against a ~1,500-per-group power requirement; selected
from activity-ranked lists and known mints (survivorship-biased); and
it has no historical liquidity series, so the Signal A ratio cannot be
computed for it at all. It was NOT used as the experiment population.

## 4. Coverage and exclusions

- Pools covered by any attempted keyless frame: 0 in the target
  cohorts (the `new_pools` pages cover only ~200 pools created within
  minutes of the call, i.e. outside every cohort window).
- Exclusions applied: none — there is no population to exclude from.
- Coverage gaps: the entire target population (Feb–Sep 2026 launches)
  is uncovered keylessly. Pre-June-2024 history has no cheap source at
  all (see validation report Part 2).

## 5. What is needed to build the population

One keyed source, in priority order (from validation report Part 2):
1. **Bitquery Data Store** Pump.fun Parquet (from $300, last 12 months)
   + Solana DEX Trades/Pools (from $600) — the only off-the-shelf
   artefact containing creation, curve trades, migration and pools;
   validate the sample first (pre-Oct-2025 coverage, pool addresses
   present). Cross-check with Dune Analyst ($65/mo annual).
2. **Or** Triton Old Faithful + Jetstreamer replay (self-hosted; data
   free, compute/bandwidth own cost) with QuickNode archive RPC as the
   cross-check.
3. Going-forward capture (Yellowstone gRPC on the five program IDs)
   must start the day the backfill is chosen — replay buffers are
   ≤ ~4 days.

## 6. Conclusion

**Stop condition met (mission §4): the available population is too
small and biased, so the experiment cannot proceed to evaluation.**
The population work is documented here rather than silently replaced
with a biased substitute. The frozen manifest (v1) specifies exactly
what to build once a keyed source is available.
