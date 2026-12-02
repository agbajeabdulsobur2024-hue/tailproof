# Tailproof — Trade-Count Survey: Report

**Date:** 2 December 2026 (survey run 19:16–20:31 UTC)
**Workspace:** `~/workspace/tailproof-experiment/free-path/trade-count-survey/`
**Question:** does measuring V (first-24h volume, via CoinGecko `trades/range` pagination) for a ~3,000-pool cohort fit inside the CoinGecko key's 500,000 calls/month cap?
**Budget:** $0 spent. Survey cost 3,384 CoinGecko calls by `/key` accounting (360 → 3,744), inside the 5,000-call survey budget. No purchases, subscriptions, paid datasets, or new accounts. Frozen Signal A untouched — **no R was computed for any pool in this survey**; this is a cost measurement, not a signal result.

## 0. Bottom line — VERDICT: YES, it fits

**A full 3,000-pool cohort run fits inside the 500,000 calls/month cap on the measured distribution — comfortably.** Using the least-biased group (28 randomly drawn 1 Oct 2026 PumpSwap launches):

| Scenario (pages/pool) | V calls | + L(T) boundary calls | Total | % of 500k cap |
|---|---|---|---|---|
| Median (17.5) | 52,500 | 3,000 | **55,500** | **11.1%** |
| p75 (24.2) | 72,750 | 3,000 | **75,750** | **15.2%** |
| Mean (32.4) | 97,179 | 3,000 | **100,179** | **20.0%** |
| p90 (76.5) | 229,500 | 3,000 | **232,500** | **46.5%** |

The cap only breaks if the cohort's **mean** exceeds **165.7 pages/pool** — 5× the measured random-group mean (32.4) and 2× the all-groups mean lower bound (76.5). Even the p90 scenario, which treats every censored pool at its 250-page floor, uses under half the cap. Time at the measured ~1.3 s/page: median scenario ≈ 20 h sequential, ≈ 2 h at 10 workers (rate limit 500/min ≈ 8.3 calls/s; 10 workers at ~1.3 s/call ≈ 7.7 calls/s, just under — use ≤8 workers for margin).

**Caveats that bound the verdict (see §7):** the estimate covers V + the L(T) boundary call only; outcome windows add ~2–4 calls/pool (~1–2% of cap). The random group is 1 Oct 2026 PumpSwap launches (n=28) — a Feb–Sep 2026 cohort could differ by era. The population frame itself is still unsolved; this survey answers cost, not availability.

Labels: **VERIFIED** (ran it / read the doc), **INFERRED** (reasoned; what would confirm it is stated), **UNKNOWN** (not established).

---

## 1. Sample design

Seed **20261202**. Window per pool: **[creation, creation+24h)**, ISO minute precision (`from`/`to` truncated to the minute, e.g. `2026-10-27T19:13`). Trades in the final partial minute are excluded and up to 59 s of pre-creation trades may be included at the start — a small underestimate, well under 1% at observed rates (same caveat as the free-path report §3.4). Per-pool cap **250 pages** (100 trades/page); anything hitting it is recorded as censored ("25,000+ trades"). Total survey budget **5,000 calls** (internal guard 4,500, later 4,000 for the chunked runner — see §2).

| Group | n | Composition |
|---|---|---|
| Anchors | 5 | ACT, Pnut, JOB, ABR, GROKTIMUS. JOB **not re-measured** (17,100 trades / 172 pages, free-path report §3.4) — counted as the known anchor. |
| Feasibility | 10 | From the 18-pool feasibility sample: CLAUDIA, CATE, ANSEM (active), Chadmas + KarenBench destination pools, JOB + Chadmas bonding-curve pools, ABR inactive pool, OTIME (LaunchLab), ACT Meteora pool. |
| Bitquery random | 28 | Random draw (seed 20261202) from the **427** successful `create_pool` rows in the Bitquery 1 Oct 2026 sample. Reproducible: `evidence/bitquery_random_draw_seed20261202.json`. |

**Two design facts that matter:**
- **Group (b) is PumpSwap-only (VERIFIED).** All 427 successful `create_pool` rows in the Bitquery sample are `pump_amm`. Raydium CPMM creations use method `initialize` (16 rows) and Meteora other methods — they are not in the `create_pool` frame. The random group therefore estimates the PumpSwap-launch distribution only.
- **Exclusion:** L2 FOMOGUY (created 2026-12-01T22:25:18Z) — its first 24 h ended after the survey ran, so its window was incomplete. Excluded, not measured.

Full design (pool addresses, creation times, windows): `evidence/sample_design.json`.

---

## 2. Execution — four runtime restarts, zero lost pools

The survey was interrupted **four times** by runtime restarts. Recovery was by checkpoint, and the final tally reconciles (see call accounting below):

1. **First run (19:16:22Z)** — plain sequential script. Killed mid-Pnut after ACT finished (25,000 trades, 250 pages, censored). Pnut's partial progress (~218 calls) was lost: the script only wrote results at the end.
2. **Resume run (19:27:19Z)** — killed 54 s in, again mid-Pnut (~38 calls lost).
3. **Chunked runner, v1 (19:28:52Z)** — new script persisting state after **every page** (cursor-based resume, including mid-pagination). Ran to 19:47, then crashed on a **helper empty-output failure** (the CoinGecko helper subprocess returned empty stdout on CLAUDIA's 47th page — a transient failure, not an API error). No pool data lost; CLAUDIA resumed from its saved cursor at page 47.
4. **Chunked runner, v2 (19:47:10Z)** — `cg_get` hardened (retries helper failures with backoff; persistent failure stops the chunk cleanly with state saved instead of crashing). Also fixed a bug found live: the runner was **re-measuring JOB** (6 calls wasted) because the skip-check for checkpoint pools was missing from the loop; patched and relaunched. Killed by a third restart mid-ANSEM; state survived.
5. **Chunked runner, v2 relaunched (19:55:35Z, 20:01:22Z)** — completed all 43 pools at 20:31Z.

**Call accounting (VERIFIED via `/key`):** before 360 used / 499,640 remaining; after 3,744 used / 496,256 remaining → **3,384 calls for the whole exercise**, inside the 5,000 budget. Reconciliation: 2,877 productive runner calls + ~506 spent in the two killed runs (250 ACT + ~218 Pnut attempt 1 + ~38 Pnut attempt 2) + 1 for the final `/key` read = 3,384. Of the 506, ~256 were lost to restarts and 6 to the JOB re-measurement bug — both recorded here, not hidden. **Zero HTTP errors across all 43 pools; no 429 rate-limit responses observed at any point.**

---

## 3. Per-pool results

Pool addresses truncated to 12 chars; full addresses in `evidence/sample_design.json` and `evidence/survey_state.json`. "25,000+" = censored at the 250-page cap (true count UNKNOWN, ≥25,000). Trades counted exactly by paginating (100/page); pages = CoinGecko calls for that pool's V.

### Anchors

| Pool | Program | Created | Trades | Pages | Censored |
|---|---|---|---|---|---|
| ACT `B4PHSkL6CeZb` | raydium | 2024-10-19T11:36:39Z | 25,000+ | 250 | yes |
| Pnut `4AZRPNEfCJ7i` | raydium | 2024-10-31T15:06:47Z | 25,000+ | 250 | yes |
| JOB `HAUVBmNthCFm` | pumpswap | 2026-10-27T19:13:28Z | 17,100 | 172 | no (known anchor) |
| ABR `5ogNiNC1Qv7c` | pumpswap | 2026-11-29T17:24:56Z | 25,000+ | 250 | yes |
| GROKTIMUS `2ubbtHUHAP2o` | pumpswap | 2026-11-29T22:22:07Z | 25,000+ | 250 | yes |

### Feasibility group

| Pool | Program | Created | Trades | Pages | Censored |
|---|---|---|---|---|---|
| CLAUDIA (A1) `Fe7bpDYCs74G` | pumpswap | 2026-10-07T01:44:30Z | 25,000+ | 250 | yes |
| CATE (A2) `HMzvsEEmtzHh` | pumpswap | 2026-07-26T16:32:43Z | 25,000+ | 250 | yes |
| ANSEM (A3) `FnzKY6x7entQ` | pumpswap | 2026-06-16T21:05:48Z | 19,062 | 191 | no |
| Chadmas dest (M3) `4xhLMdWLPbwp` | pumpswap | 2026-11-30T06:34:25Z | 25,000+ | 250 | yes |
| KarenBench dest (M4) `8GhU9seoX3Sk` | pumpswap | 2026-11-28T22:37:04Z | 25,000+ | 250 | yes |
| JOB curve (I1) `GxTmE6dZZt79` | pump-fun | 2026-10-27T19:13:28Z | 10 | 1 | no |
| Chadmas curve (I3) `49wWeYZ9eZbi` | pump-fun | 2026-11-30T05:44:09Z | 513 | 6 | no |
| ABR inactive (I5) `4EqpAhyVqux6` | pumpswap | 2026-12-01T03:56:28Z | 675 | 7 | no |
| OTIME (L1) `AJrxQgRskBFf` | launchlab | 2026-11-24T16:08:10Z | 296 | 3 | no |
| ACT Meteora (X1) `7N4Wx5XTDzAx` | meteora | 2024-11-21T13:48:00Z | 141 | 2 | no |

### Bitquery random group (seed 20261202)

| # | Pool | Created (UTC) | Trades | Pages | Censored |
|---|---|---|---|---|---|
| BQ-1 | `544362ibB2iB` | 2026-10-01 01:27:49 | 2,288 | 23 | no |
| BQ-2 | `EKqnq37hrhCL` | 2026-10-01 02:10:41 | 299 | 3 | no |
| BQ-3 | `84EGAwMQhs4J` | 2026-10-01 00:10:43 | 25,000+ | 250 | yes |
| BQ-4 | `2EAaGPioFDfq` | 2026-10-01 00:02:26 | 539 | 6 | no |
| BQ-5 | `GZio3FdzGUM8` | 2026-10-01 01:40:43 | 1,124 | 12 | no |
| BQ-6 | `4KpSub1uneJ2` | 2026-10-01 01:34:09 | 776 | 8 | no |
| BQ-7 | `BpkEi5T4pSxz` | 2026-10-01 01:41:54 | 277 | 3 | no |
| BQ-8 | `6ccSy9NDFppZ` | 2026-10-01 01:46:06 | 14,647 | 147 | no |
| BQ-9 | `D6Fn2wsYyLb8` | 2026-10-01 00:34:52 | 1,604 | 17 | no |
| BQ-10 | `6bgLtPPXTHip` | 2026-10-01 02:08:09 | 2,068 | 21 | no |
| BQ-11 | `28XaTLCTDNtd` | 2026-10-01 01:46:07 | 393 | 4 | no |
| BQ-12 | `7rGEMxi6DgiD` | 2026-10-01 00:59:15 | 6,523 | 66 | no |
| BQ-13 | `AvL1cCr5b5Pj` | 2026-10-01 01:59:22 | 1,221 | 13 | no |
| BQ-14 | `D9AmWddzvzus` | 2026-10-01 01:46:23 | 191 | 2 | no |
| BQ-15 | `2apE215V21Vei` | 2026-10-01 00:30:52 | 529 | 6 | no |
| BQ-16 | `8R4hp6EG61r2` | 2026-10-01 00:27:57 | 1,785 | 18 | no |
| BQ-17 | `F99WoBJfdR6z` | 2026-10-01 00:00:27 | 1,039 | 11 | no |
| BQ-18 | `4psKxE3Nhkf9` | 2026-10-01 00:43:03 | 821 | 9 | no |
| BQ-19 | `4tkwJ7kHw1kx` | 2026-10-01 01:14:43 | 4,213 | 43 | no |
| BQ-20 | `3euuysLDw9iD` | 2026-10-01 00:32:01 | 0 | 1 | no |
| BQ-21 | `DCJDW2we5kz5` | 2026-10-01 01:38:15 | 3,150 | 32 | no |
| BQ-22 | `3TUS8vYGm13z` | 2026-10-01 01:38:30 | 2,068 | 21 | no |
| BQ-23 | `FhnEUH22xz53` | 2026-10-01 01:36:58 | 2,752 | 28 | no |
| BQ-24 | `82CiKqMSaVA9` | 2026-10-01 01:36:49 | 1,861 | 19 | no |
| BQ-25 | `FPsWYx1xDCfE` | 2026-10-01 01:15:30 | 1,768 | 18 | no |
| BQ-26 | `Fb8AscZJi8Mw` | 2026-10-01 01:21:10 | 10,092 | 101 | no |
| BQ-27 | `8qxyjFnFLbTUk` | 2026-10-01 01:48:19 | 2,019 | 21 | no |
| BQ-28 | `BeNKZDrsqpa8` | 2026-10-01 02:07:11 | 454 | 5 | no |

**BQ-20 (0 trades) note (VERIFIED as observed, mechanism UNKNOWN):** the pool has a genuine on-chain `create_pool` row but CoinGecko returned an empty first page — either the token genuinely had zero trades in its first 24 h, or CoinGecko does not index the pool. The two are indistinguishable from this endpoint. Cost is 1 call either way; 1 of 28 random pools behaved this way.

---

## 4. Distribution

Censored values are treated as 25,000 trades / 250 pages (lower bounds); every mean and p90 that includes them is therefore a **lower bound**, stated as such.

### All 43 pools

Trades: min 0, **median 1,861**, p25 534, p75 15,874, p90 25,000, mean ≥7,608. Pages: min 1, **median 19**, p25 6, p75 159.5, p90 250, mean ≥76.5. Page buckets: 1 page: 2 pools; 2–10: 13; 11–100: 15; 101–249: 4; 250 (censored): 9. Total pages 3,289; total trades ≥327,163.

### Anchors (n=5) — selected famous tokens, NOT representative

4 of 5 censored at 250 pages; JOB exact at 17,100 / 172 pages. Median 25,000+ trades / 250 pages; mean ≥23,420 trades / 234.4 pages. Total pages 1,172 (36% of the survey's pages from 5 pools).

### Feasibility group (n=10) — mixed, selected for variety

Median 9,868.5 trades / 99 pages; p25 350 / 3.8; p75 25,000 / 250; mean ≥12,070 / 121. 4 censored (the three "active" pools + Chadmas dest + KarenBench dest — i.e. every pool selected for being active at discovery). Exact-only median 404 trades. The group is **bimodal by construction**: destination/active pools are 19,000–25,000+, while curve pools (10, 513), the inactive pool (675), LaunchLab (296) and the Meteora pool (141) are all under 700 trades. Total pages 1,210.

### Bitquery random group (n=28) — the least-biased basis, used for the extrapolation

Trades: min 0, **median 1,686**, p25 536, p75 2,404, p90 7,594, mean ≥3,192. Pages: min 1, **median 17.5**, p25 6, p75 24.2, p90 76.5, mean ≥32.4. Exact trade counts sorted: 0, 191, 277, 299, 393, 454, 529, 539, 776, 821, 1039, 1124, 1221, 1604, 1768, 1785, 1861, 1933, 2019, 2068, 2288, 2752, 3150, 4213, 6523, 10092, 14647 (plus 1 censored at 25,000+). Page buckets: 1: 1; 2–10: 9; 11–100: 15; 101–249: 2; 250 (censored): 1. Total pages 907 (mean 32.4/pool).

**Reading (INFERRED):** the distribution is extremely heavy-tailed. A typical launch needs ~18 pages; but ~1 in 28 random launches (BQ-3) and every "active" pool needs 250+. Any cohort budget must be set by the tail, not the median — which is exactly why the extrapolation below is shown under three scenarios rather than one.

---

## 5. Cohort extrapolation — 3,000 pools

Basis: the Bitquery-random pages distribution (the only random group). V calls = 3,000 × pages/pool; L(T) = 1 boundary `trades/range` call per pool (Route C, free-path report §3.3); cap 500,000/month. Outcome windows (O-A..O-D) are **not** in these totals — they add ~2–4 calls/pool (boundary trades at T+7d/T+30d + zero-trade checks), i.e. ~6,000–12,000 calls, ~1–2% of cap.

| Scenario | Pages/pool | V calls | + L(T) 3,000 | Total | % of cap |
|---|---|---|---|---|---|
| Median | 17.5 | 52,500 | 3,000 | **55,500** | **11.1%** |
| p75 | 24.2 | 72,750 | 3,000 | **75,750** | **15.2%** |
| Mean | 32.4 | 97,179 | 3,000 | **100,179** | **20.0%** |
| p90 | 76.5 | 229,500 | 3,000 | **232,500** | **46.5%** |

**Break-even (VERIFIED arithmetic):** the cap breaks only if the cohort mean exceeds (500,000 − 3,000) / 3,000 = **165.7 pages/pool**. Measured means: random group 32.4 (lower bound), all-groups 76.5 (lower bound, dragged up by deliberately selected heavy pools). For reference, a cohort composed entirely of anchor-like pools (mean 234.4 pages) would need ~706,000 calls and would **not** fit — but that composition is not a plausible cohort; it is the selected-famous-token extreme.

**Time (VERIFIED pace):** ~1.3 s/call sequential (ACT 331.5 s / 250 pages; JOB 191 s / 172 pages ≈ 1.11 s/page; per-pool elapsed sum 3,735 s / 2,867 pages ≈ 1.30 s/page). Median scenario: 55,500 calls ≈ 20 h sequential, ≈ 2.0 h at 10 workers. p75: ≈ 27 h / 2.7 h. p90: ≈ 84 h / 8.4 h. Rate limit is 500/min (≈ 8.3 calls/s); 10 workers at ~1.3 s/call ≈ 7.7 calls/s — just under the limit, so use ≤8 workers for margin. No 429s were observed in this survey at ~0.8 calls/s sequential.

---

## 6. Verdict

**A full ~3,000-pool cohort run fits in the CoinGecko 500,000 calls/month cap.** The mean-based estimate uses 20% of the cap; even the p90 scenario uses 46.5%. The binding constraint is no longer V cost — it is the **population frame** (still unsolved: enumerating a survivorship-bias-free Feb–Sep 2026 creation cohort) and, secondarily, run time (a ~2 h parallel run, not a cost problem).

**If the distribution turned out worse than measured, the options — listed, not implemented — would be:**
1. **Smaller cohort:** 1,500 pools halves every total above (median scenario → 5.6% of cap).
2. **Split across two calendar months:** the cap resets monthly; run half the cohort in each month.
3. **Cap per-pool V pagination** (e.g. stop at 100 pages and record high-trade pools as censored): saves calls but **biases V** for exactly the pools where the signal is most likely to flag — a measurement-quality tradeoff, not a free saving. Not recommended without a founder decision.
4. **Raydium-only OHLCV shortcut:** 1 call returns 24 hourly candles — but historical OHLCV via `before_timestamp` does not work for PumpSwap pools (CoinGecko probe report), which are the majority of the population, so this saves at most a minority share.
5. **Pre-screen on a cheap signal first** (e.g. 1-page `trades/range` probe to rank pools by activity, then full pagination only for a subset): changes the experiment design; needs a manifest decision, not an implementation shortcut.

---

## 7. What remains unproven

1. **The population frame.** This survey measures cost per pool, not how to enumerate a survivorship-bias-free Feb–Sep 2026 cohort. Still unsolved.
2. **Era transfer.** The random group is 1 Oct 2026 PumpSwap launches (n=28). A Feb–Sep 2026 cohort could have a different trade-count distribution (different market regime, different bot activity). The break-even margin (165.7 vs measured 32.4 mean) is wide, but it is not a proof about another era.
3. **Censoring.** 9 of 43 pools (21%) hit the 250-page cap, so all means and upper percentiles are lower bounds. The true mean is higher by an UNKNOWN amount; the p90 scenario partially covers this, the median does not need to (median is below the cap point in every group).
4. **Outcome-window costs.** Estimated at ~2–4 calls/pool, not measured. The zero-trade check for O-B/O-D costs 1 call when the window is empty and more when it is not — the distribution of that cost is UNKNOWN.
5. **Sustained parallel rate.** No 429s were observed sequentially (~0.8 calls/s). A 8–10-worker run at ~7 calls/s has not been tested against the 500/min limit.
6. **BQ-20's zero.** Whether that pool was genuinely untraded or simply unindexed by CoinGecko is UNKNOWN. If unindexed pools are common in a real cohort, V would be missing (not zero) for them — a coverage question, not a cost question.
7. **Signal A itself.** Nothing here validates, partially validates, or invalidates Signal A. No R was computed. The experiment verdict stays INCONCLUSIVE.

---

## 8. Evidence index

All under `~/workspace/tailproof-experiment/free-path/trade-count-survey/`:

- `REPORT.md` — this report.
- `code/trade_count_survey.py` — first (killed) sequential script.
- `code/trade_count_survey_resume.py` — resume script (killed at 54 s).
- `code/trade_count_survey_chunked.py` — chunked runner with per-page state persistence (final version; includes the JOB skip-check fix and the helper-failure retry handling).
- `code/analyse_survey.py` — reproduces every statistic in §4–§5 from `survey_state.json`.
- `evidence/sample_design.json` — sample design (groups, seed 20261202, windows, exclusions).
- `evidence/bitquery_create_pool_frame.json` — all 427 successful `create_pool` pools (the sampling frame).
- `evidence/bitquery_random_draw_seed20261202.json` — the 28-pool random draw.
- `evidence/survey_state.json` — final per-pool results (43 rows) + call accounting.
- `evidence/20261202T191622Z_survey_run.log` — killed run 1 (ACT only).
- `evidence/20261202T192719Z_survey_resume_run.log`, `20261202T192719Z_survey_results_resume.json` — killed run 2.
- `evidence/20261202T192852Z_chunk.log`, `20261202T193437Z_chunk.log`, `20261202T195535Z_chunk.log`, `20261202T200122Z_chunk.log` — chunked-run logs (incl. the helper-crash traceback in the 19:34 run and the JOB-skip line).
- `evidence/20261202T*_page1_*.json` — page-1 raw response per measured pool (audit sample).
- `evidence/analysis_20261202T203200Z.log` — output of `analyse_survey.py`.
- `evidence/resume_stdout.log` — stdout of the killed resume run.

**Sources reused (cited, not re-probed):** `~/workspace/tailproof-experiment/free-path/REPORT.md` (Route C, JOB 17,100 trades / 172 pages, L(T) method); `~/workspace/tailproof-experiment/evidence/coingecko_keyed_probes/PROBE_REPORT_2026-12-02.md` (trades/range ISO rule, 500 req/min, 500,000 calls/month, `/key` 0 used at probe time); `~/workspace/tailproof-feasibility/sample.json` (18-pool sample); `~/workspace/tailproof-experiment/free-path/code/volume_sum.py` (reference pagination implementation).

**Spend:** $0. Survey used 3,384 CoinGecko calls by `/key` accounting (360 → 3,744), inside the 5,000-call budget. No Scout code, VPS, services, or automations touched. No accounts created. No product features built.
