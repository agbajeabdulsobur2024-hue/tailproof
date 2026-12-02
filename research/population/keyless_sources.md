# Keyless data sources for the Tailproof Signal A experiment

**Date probed:** 2 December 2026, ~19:09–19:15 WAT (18:09–18:15 UTC)
**Purpose:** test whether ANY keyless source can supply (a) historical
liquidity at an observation time T, or (b) a creation-event population,
for Signal A (abnormal volume relative to liquidity). Signal A needs,
at time T: trading volume over a trailing window AND available liquidity
at T, for a historical population including inactive/failed pools, with
point-in-time integrity.
**Prior context (read first):**
`~/workspace/tailproof-validation/REPORT.md` and
`~/workspace/tailproof-validation/parts/part3_providers.md` — CoinGecko
free gives OHLCV volume but NO historical liquidity (pool endpoint is
current-state only; `liquidity_events` is 401 on the free tier);
Birdeye/Helius/Alchemy need API keys.
**Method:** real requests (Python urllib / curl), exact request, status
and body recorded. No sign-ups, no accounts, no credentials used.
**Evidence (write-once):**
`~/workspace/tailproof-experiment/evidence/keyless_probes/` — per-probe
JSON files (`<timestamp>_<slug>.json`, with URL, status, SHA-256 and a
body preview), plus `20261202T1909Z_defillama_solana_summary.json` and
`20261202T1909Z_defillama_chart_ACT.json`. Probe script:
`~/workspace/tailproof-experiment/scripts/probe_keyless.py`.
**Labels:** VERIFIED (seen in a probe I ran or an official doc I opened),
INFERRED, HYPOTHESIS, UNKNOWN.

## Verdicts at a glance

| Source | (a) Historical liquidity at T | (b) Creation-event population | Overall |
|---|---|---|---|
| DeFiLlama yields API | **PARTIAL** — daily `tvlUsd` history, but only for tracked pools ≥ ~$10k TVL, no PumpSwap, and pool identity is inferential (no Solana address in the record) | **NOT USABLE** — yield-bearing pools only; no creation events, no PumpSwap, $10k floor | Partial — the only keyless source with any historical liquidity |
| pump.fun frontend API | NOT USABLE | NOT USABLE | Still blocked (530 / 403) |
| Solscan public API | NOT USABLE | NOT USABLE | Public API dead (404 / connection closed); Pro API 401, key required |
| Raydium api-v3 | NOT USABLE — current state only | NOT USABLE — current, ranked lists only | Current-state corroboration only; access flaky (403 on re-request) |
| Dune (public) | NOT USABLE keylessly | NOT USABLE keylessly | Dashboards viewable without login; row-level data/API is 401 without a key |
| DexScreener public API | NOT USABLE — current state only | NOT USABLE | Current-state corroboration only (VERIFIED live) |
| Jupiter Tokens API | NOT USABLE — current state only | NOT USABLE | Current token metadata only; `tokens.jup.ag` unreachable from this VM, `lite-api.jup.ag` 200 |
| SonarX (Flipside successor) | NOT USABLE keylessly | NOT USABLE keylessly | Contact-led onboarding; trial by request form only; no self-serve free tier |
| Google BigQuery public Solana dataset | PARTIAL in principle, NOT keyless in practice | PARTIAL in principle, NOT keyless in practice | Frozen at 31 Mar 2025; needs a GCP account/project; not probed here |

**Overall conclusion (VERIFIED): the Signal A experiment cannot run
keyless.** No keyless source supplies historical liquidity for the
population the experiment needs (inactive/failed pools, PumpSwap pools,
sub-$10k pools, intraday resolution) or a creation-event population.
The one partial exception — DeFiLlama daily TVL — covers a biased
subset (large, tracked, mostly surviving AMM pools) at daily resolution
only, and cannot be joined to a specific Solana pool address from its
own data. Running the experiment on DeFiLlama alone would test the
signal on the wrong population. The minimum viable keyed addition is
Birdeye Lite ($39/mo, per Part 3 — time-ranged trades, liquidity
history from 2024, holder-count history), with a keyed probe still
required to confirm depth on old/inactive tokens before the experiment
is designed around it.

## 1. DeFiLlama yields API — PARTIAL for (a), NOT USABLE for (b)

**Requests tested (VERIFIED):**
- `GET https://yields.llama.fi/pools` → **200**, 10,902,230 bytes,
  15,929 pools total, **4,371 on Solana**.
- `GET https://yields.llama.fi/chart/12edc6f3-4926-4b4f-b97c-38ef6a458574`
  (a WSOL-USDC raydium-amm pool) → **200**, 104,885 bytes — daily
  `tvlUsd`/`apy` history.
- `GET https://yields.llama.fi/pool/12edc6f3-4926-4b4f-b97c-38ef6a458574`
  → **404** (the per-pool detail endpoint does not resolve for this id).
- `GET https://yields.llama.fi/chart/804a0c7b-7eb7-4b75-b066-4c568704fefe`
  (WSOL-ACT raydium-amm) → **200**, 679 daily points,
  first 2025-01-23T23:02:37Z (tvlUsd 7,176,648),
  last 2026-12-02T18:01:14Z (tvlUsd 1,001,143).

**What it covers (VERIFIED):** Solana projects present — raydium-amm
1,496; meteora-damm-v2 930; orca-dex 682; meteora-dlmm 600; plus
lending/staking vaults. **No `pumpswap` project at all** — PumpSwap
pools are absent. The yields list is yield-bearing pools, not all pools:
1,496 Raydium AMM entries vs hundreds of thousands of real Raydium
pools.

**The $10k floor (VERIFIED pattern):** minimum `tvlUsd` is exactly
10,000 / 10,001 for raydium-amm, meteora-damm-v2, meteora-dlmm and
orca-dex alike. Every AMM project bottoms out at ~$10k. INFERRED: a
~$10k TVL inclusion threshold. The vast majority of memecoin pools —
and nearly all failed/inactive ones — sit below it and are invisible.

**Sample-pool matching (VERIFIED, with an identity caveat):** matching
the 18-pool feasibility sample by mint (`underlyingTokens` contains the
mint) finds entries for A1 (CLAUDIA), A2 (CATE), A3 (ANSEM), A4 (ACT),
A5 (PNUT) — but these are pools on *other* venues holding the same
token (e.g. Meteora DLMM CLAUDIA-SOL), **not** the sample pools
themselves. The sample's PumpSwap pools (A1, A2, A3, M1–M5) have no
DeFiLlama entry as PumpSwap pools. For A4, DeFiLlama lists one
WSOL-ACT raydium-amm pool; its TVL cross-checks against independent
sources — DeFiLlama chart last point $1,001,143 (2 Dec 2026) vs
DexScreener liquidity $997,640 (same day, probed below) vs CoinGecko
reserve $995,663 (feasibility evidence, 2 Dec 2026) — all within ~0.5%.
That agreement is INFERRED evidence the entry is the A4 pool, but the
DeFiLlama record itself carries **no Solana pool address** (fields are
UUID `pool`, chain, project, symbol, tvlUsd, apy, underlyingTokens,
poolMeta), so the join is inferential, not verifiable from DeFiLlama
data alone. Any experiment joining DeFiLlama TVL to a pool address
must record the join as inferred and cross-checked, never as native.

**Resolution and history depth (VERIFIED):** chart points are **daily**
(one point per day, ~23:00 UTC). The ACT chart starts 2025-01-23 even
though the pool was created 2024-10-19 — DeFiLlama yields history does
not reach pool creation for this pool. So DeFiLlama can supply
liquidity at T only at **daily resolution, for tracked pools, from
~Jan 2025 onward** (earliest chart point observed; the global start
date was not established — UNKNOWN whether all pools start Jan 2025).

**Verdict:** PARTIAL for (a) — daily TVL for large tracked AMM pools,
usable only if the experiment is re-scoped to daily observations on
that biased subset, with inferential pool identity. NOT USABLE for (b)
— no creation events, no PumpSwap, $10k floor, yield-pools only.

## 2. pump.fun frontend API — NOT USABLE for both

**Requests tested (VERIFIED):**
- `GET https://frontend-api.pump.fun/coins` → **530** (17 bytes,
  Cloudflare error — same as the feasibility test on 2 Dec 2026).
- `GET https://frontend-api.pump.fun/coins/king-of-the-hill` → **530**.
- `GET https://frontend-api-v2.pump.fun/coins` → **403**
  (`{"error":"access_denied","rule_id":"0.18","host":"pump.fun",
  "message":"request cannot be processed"}`).
- `GET https://api.pump.fun/` → **404** (`Cannot GET /` — the host
  answers, but there is no public API at the root).

No bypass was attempted and none should be. The pump.fun frontend API
remains inaccessible keylessly. **Verdict: NOT USABLE for (a) and (b).**

## 3. Solscan public API — NOT USABLE for both

**Requests tested (VERIFIED):**
- `GET https://public-api.solscan.io/token/meta?tokenAddress={JOB mint}`
  → **404** (0 bytes).
- `GET https://public-api.solscan.io/account/{JOB mint}` → **404**.
- `GET https://api.solscan.io/v2/token/meta?address={JOB mint}` →
  **connection closed without response** (status 0).
- `GET https://pro-api.solscan.io/v2.0/token/meta?address={JOB mint}`
  → **401** (`{"success":false,"errors":{"code":401,"message":
  "Token is missing"}}` — key required).

The old public Solscan API is dead; the Pro API needs a key (Pro
pricing was not re-verified here — see Part 3, which recorded Solscan
Lite at $49/mo as secondary-sourced). **Verdict: NOT USABLE for (a)
and (b) keylessly.**

## 4. Raydium api-v3 — NOT USABLE for (a) historical, current-state only

**Requests tested (VERIFIED):**
- `GET https://api-v3.raydium.io/pools/info/ids?ids={A4 pool}` →
  **200**. Returns current pool state: `tvl` 1,000,693.01, mint amounts
  (WSOL 6,937.25 / ACT 73,742,005), price, and day/week/month volume
  aggregates (`day.volume` 198,173; `week.volume` 2,226,944;
  `month.volume` 9,547,153). **No time series, no history.**
- `GET https://api-v3.raydium.io/pools/info/list?poolType=all&…`
  → **200** — current ranked list (activity/TVL-sorted).
- A repeat request to the same pool-by-id URL without the probe's
  User-Agent header → **403 Forbidden**. Access is flaky /
  header-sensitive; do not rely on it for bulk work without testing
  the exact client configuration.

No historical TVL endpoint was found in the responses probed; whether
one exists in Raydium's docs was not verified here (UNKNOWN). The
`day`/`week`/`month` aggregates are trailing windows ending now, not
point-in-time values — they cannot reconstruct liquidity at a past T.
**Verdict: NOT USABLE for (a) historical liquidity; NOT USABLE for
(b) (ranked current lists only). Usable only as current-state
corroboration.**

## 5. Dune — NOT USABLE keylessly for (a) or (b)

**Tests (VERIFIED):**
- `GET https://api.dune.com/api/v1/query/1234567/results` (keyless)
  → **401**. `…/results/csv` → **401**. Row-level data and the API
  require a key.
- Public dashboard opened in the browser:
  `https://dune.com/web3frank/pumpfun-6-months-trader-analysis` —
  **viewable without login** (text content rendered: 7M+ wallets,
  $38.2B volume, Nov 2025–May 2026). Public dashboards are readable
  as pages; their underlying rows are not programmatically obtainable
  without a key.
- Search results confirm Dune's own FAQ: any dashboard can be public
  and "no login is required to view".

Public pump.fun dashboards exist (trader analysis, Jun–Oct 2026
trading-activity investigation), but they answer aggregate questions
(wallet PnL, platform volume), not per-pool historical liquidity at T,
and their rows cannot be fetched keylessly. CSV export from the web UI
without login was not tested here (UNKNOWN) and in any case a manual
export is not a reproducible programmatic source for an experiment.
Dune API pricing was not re-verified in this probe (Part 3 recorded
Analyst ~$75/mo, secondary-sourced). **Verdict: NOT USABLE keylessly
for (a) or (b).** Dune remains a candidate *keyed* source for the
population (decoded `pumpdotfun_solana.*` tables, per Part 2), not a
keyless one.

## 6. Other keyless sources tested

### DexScreener public API — current state only (VERIFIED live)
- `GET https://api.dexscreener.com/latest/dex/pairs/solana/{A4}` →
  **200**. Returns current price, `liquidity.usd` 997,640.14,
  trailing volumes (m5/h1/h6/h24), txns, `pairCreatedAt`
  1729337799000. No history of any kind — consistent with its docs
  (no candle/OHLC/historical endpoint; 300 req/min).
- `GET https://api.dexscreener.com/latest/dex/tokens/{ACT mint}` →
  **200** (all pairs for the token, current state).
- **Verdict: NOT USABLE for (a) historical or (b).** Current-state
  corroboration only. (Note: DexScreener's website charts come from an
  undocumented internal endpoint; calling it would sit against its
  terms — not tested, not recommended.)

### Jupiter Tokens API — current state only
- `GET https://tokens.jup.ag/token/{ACT mint}` → **connection closed
  without response** from this VM (status 0; transient vs blocked —
  UNKNOWN).
- `GET https://lite-api.jup.ag/tokens/v2/search?query=ACT` → **200**.
  Current token metadata/search only; no liquidity history.
- **Verdict: NOT USABLE for (a) or (b).**

### SonarX (Flipside successor) — NOT USABLE keylessly
- No live endpoint probed (no self-serve surface to probe). Secondary
  sources (checked 24–27 Nov 2026): Flipside sold its data business to
  SonarX on 19 May 2026; free self-serve SQL (Flipspace) shut
  17 June 2026; SonarX is contact-led onboarding with a Data Share
  Trial **by request form** (one week, evaluation only, 1 req/s),
  enterprise pricing quote-based, no public free tier. Solana
  historical snapshots at 10-minute intervals are listed as a
  capability — but only behind the trial/onboarding wall.
- **Verdict: NOT USABLE keylessly for (a) or (b).** A trial request
  would be an account/signup step and is out of scope for this probe.

### Google BigQuery public Solana dataset — not keyless in practice
- Not probed (requires a GCP account/project). Secondary source
  (madeonsol.com guide): the public dataset covers genesis through
  **31 Mar 2025, frozen** — the ingestion pipeline stopped then. It
  contains blocks, transactions, token transfers and account activity,
  so creation events and reserve reconstruction are *in principle*
  possible up to that date, but it is not anonymous keyless access and
  it cannot cover the Oct–Dec 2026 experiment window at all.
- **Verdict: PARTIAL in principle, NOT USABLE for this experiment**
  (frozen Mar 2025; account required). Labelled from a secondary
  source, not a probe — treat as INFERRED.

## 7. What this means for the Signal A experiment

1. **The experiment cannot run keyless.** The only keyless historical
   liquidity is DeFiLlama daily TVL for a biased subset, and it cannot
   be joined to a pool address from its own data.
2. **The DeFiLlama fallback would change the question.** Restricting
   to DeFiLlama-tracked pools (≥$10k TVL, Raydium/Meteora/Orca AMM,
   no PumpSwap, daily resolution) means testing Signal A on large,
   surviving, yield-bearing pools — the opposite of the population
   Tailproof cares about (small, failing, PumpSwap/graduated pools).
   Any result from that subset must be labelled as such and must not
   be presented as validating Signal A generally. It could still be a
   useful *pilot* (does the ratio predict anything at all, anywhere?),
   but it is not the experiment the mission defined.
3. **Minimum keyed addition (per Part 3, not re-probed here):**
   Birdeye Lite ($39/mo) — time-ranged trades, liquidity history from
   2024, holder-count history. Before the experiment is designed around
   it, a keyed probe must confirm depth on 3–5 old/inactive tokens
   (Part 3's stated gate). Helius (free 1M credits) and Alchemy (free
   30M CU) remain the keyed routes for per-token curve history and
   point-in-time state.
4. **CoinGecko's role is unchanged:** volume (OHLCV) is available
   keylessly; liquidity at T is not. The signal's denominator is the
   binding constraint, not its numerator.
5. **No new keyless source was found** beyond those listed above.
   If the experiment must proceed with zero spend, the honest options
   are (i) the biased DeFiLlama pilot, explicitly labelled, or (ii)
   deferring until a keyed probe is approved. There is no third keyless
   route in the sources tested.

## 8. Requests tested — full log

| # | Request | Status |
|---|---|---|
| 1 | `GET https://yields.llama.fi/pools` | 200 (15,929 pools; 4,371 Solana) |
| 2 | `GET https://yields.llama.fi/chart/12edc6f3-…` (WSOL-USDC) | 200 (daily tvlUsd history) |
| 3 | `GET https://yields.llama.fi/pool/12edc6f3-…` | 404 |
| 4 | `GET https://yields.llama.fi/chart/804a0c7b-…` (WSOL-ACT) | 200 (679 daily points, from 2025-01-23) |
| 5 | `GET https://frontend-api.pump.fun/coins` | 530 (Cloudflare) |
| 6 | `GET https://frontend-api.pump.fun/coins/king-of-the-hill` | 530 |
| 7 | `GET https://frontend-api-v2.pump.fun/coins` | 403 (access_denied) |
| 8 | `GET https://api.pump.fun/` | 404 |
| 9 | `GET https://public-api.solscan.io/token/meta?tokenAddress=…` | 404 |
| 10 | `GET https://public-api.solscan.io/account/…` | 404 |
| 11 | `GET https://api.solscan.io/v2/token/meta?address=…` | connection closed (0) |
| 12 | `GET https://pro-api.solscan.io/v2.0/token/meta?address=…` | 401 (key required) |
| 13 | `GET https://api-v3.raydium.io/pools/info/ids?ids={A4}` | 200 (current state only) |
| 14 | `GET https://api-v3.raydium.io/pools/info/list?…` | 200 (current ranked list) |
| 15 | Repeat of #13 without User-Agent | 403 |
| 16 | `GET https://api.dexscreener.com/latest/dex/pairs/solana/{A4}` | 200 (current state only) |
| 17 | `GET https://api.dexscreener.com/latest/dex/tokens/{ACT}` | 200 (current state only) |
| 18 | `GET https://tokens.jup.ag/token/{ACT}` | connection closed (0) |
| 19 | `GET https://lite-api.jup.ag/tokens/v2/search?query=ACT` | 200 (current metadata) |
| 20 | `GET https://api.dune.com/api/v1/query/1234567/results` | 401 (key required) |
| 21 | `GET https://api.dune.com/api/v1/query/1234567/results/csv` | 401 |
| 22 | Dune public dashboard page (browser) | 200, viewable without login |

## 9. Unresolved questions

- Does DeFiLlama yields history start at the same date (~Jan 2025)
  for all pools, or is the ACT chart's start pool-specific? (UNKNOWN.)
- Is there a Raydium historical-TVL endpoint in its docs that the
  probed responses do not expose? (UNKNOWN.)
- Does Dune's web UI allow CSV export of a public dashboard's rows
  without login? (UNKNOWN — not tested; not a reproducible source
  either way.)
- Is `tokens.jup.ag` unreachable generally or only from this VM?
  (UNKNOWN.)
- What is Birdeye Lite's actual depth on old/inactive tokens?
  (UNKNOWN — needs the keyed probe Part 3 specified.)
