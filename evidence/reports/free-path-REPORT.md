# Tailproof — $0 Free-Path Assignment: Report

**Date:** 2 December 2026 (all work run 18:52–19:15 WAT)
**Workspace:** `~/workspace/tailproof-experiment/free-path/`
**Budget:** $0 spent. No purchases, no subscriptions, no paid datasets, no new accounts.
**Frozen definition preserved:** Signal A is unchanged — R = trailing-24h USD volume / USD liquidity at creation+24h, flag R > 50. The denominator stays liquidity, never FDV/market cap. No definitional change was applied.

## 0. Bottom line

**There IS a genuinely free path to reconstruct L(T) — but it is not the Bitquery-replay route. It is a hybrid: CoinGecko `trades/range` (already-held paid key) to find the last trade at or before T, plus one public-RPC `getTransaction` to read the pool vaults' post-transaction balances. That method is VERIFIED on all five sample pools.** L(T) was measured for all five; the two sides of each pool balance to within 0.04–1.59% in USD, and the vault deltas match the boundary trade's amounts exactly (JOB/ABR/ACT/Pnut) or to within a sub-1% routing difference (GROK, multi-hop).

**The Bitquery-sample + CoinGecko-trades replay route is NOT recommended for L(T).** Naive replay (last LP event's post-amounts + summed trade deltas) is accurate to <0.5% over 8-minute windows but fails badly over a 100-minute window: −20.9% / +60.2% error on net reserves, despite a complete trade feed and complete LP events. The error grows with replay length and volume, and its mechanism is not fully explained. A 24-hour replay — the distance the real experiment needs — is not defensible on this method without a fee-aware model and long-window validation that was not done here.

**One token was measured end-to-end as an illustration only: JOB, R = 7.287 (V = $956,990.08, L(T) = $131,332.76), no flag.** This is a single-token measurement, not a signal result. Five tokens are not a population, and Signal A remains UNVALIDATED. Nothing in this report validates Signal A.

**What is still unsolved:** the population frame (enumerating a survivorship-bias-free Feb–Sep 2026 cohort) — this assignment did not solve it; the Bitquery $3,000 dataset and Old Faithful remain the candidates, both outside $0 or unbuilt. Cohort-scale costs are estimated, not measured (see §6). The secondary flag (unique traders < 100) cannot be computed from CoinGecko trades — the records carry no trader/wallet field (VERIFIED).

Labels used throughout: **VERIFIED** (ran it / read the doc), **INFERRED** (reasoned; what would confirm it is stated), **UNKNOWN** (not established).

---

## 1. Step 1 — Bitquery free Parquet sample: what it contains

**Source:** `https://bitquery.io/datastore/datasets/solana-amm-lp-liquidity` — dataset page re-read 2 Dec 2026; sample downloaded from `https://bitquery-blockchain-dataset.s3.us-east-1.amazonaws.com/datashare/solana/solana_amm_lp_liquidity/dex_pools/452119504_452209503.parquet` (362,705 bytes, sha256 `961dbbf32d4c7e3dc402679dabc2dafeb87da70adff0f41e07d9b0a7db6fd82b`, saved as `evidence/bitquery_sample_20261001_20261202T185252Z.parquet`).

**Pricing VERIFIED from the page itself** (not copied from the brief): "Latest month" Nov 1 → Dec 1, 2026 costs **$300**; "Last 12 months" Dec 1, 2025 → Dec 1, 2026 costs **$3,000**. Data starts 29 Oct 2025. ~2.8M rows / 0.8 GB total. On 15 Sep 2026 the table had 10,862 rows. The $300 window covers only the last 30 days and is useless for Feb–Sep 2026 cohorts; the $3,000 window does cover Feb–Sep 2026.

**Sample contents VERIFIED** (DuckDB/pyarrow inspection, logs `evidence/sample_inspection_20261202T185330Z.log` and `evidence/sample_inspection2_20261202T185356Z.log`):

| Fact | Value |
|---|---|
| Rows / columns | 1,333 rows, 64 columns |
| Time coverage | All Block_Date = 2026-10-01, but only 00:00:10–06:40:02 UTC (slots 452,119,543–452,209,354) — a ~6.7-hour slice, not a full day |
| Protocols | PumpSwap 772 (pump_amm, program `pAMMBay6…`), Meteora 387 (amm), Raydium 174 (raydium_cp_swap 136, raydium_amm 38) |
| Methods (`Instruction_Program_Method`) | withdraw 440, create_pool 431, claimFee 381, deposit 58, initialize 16, addBalanceLiquidity 3, removeBalanceLiquidity 3, initialize2 1 |
| Distinct pools / base mints / quote mints | 865 / 172 / 719 |
| Success | 1,325 true, 8 false (4 create_pool, 2 deposit, 2 withdraw) |
| Post-amount fields | Never NULL (all 1,333 rows) |
| USD post-amount = 0 | base 225/1,333 (16.9%), quote 1,104/1,333 (82.8%), both zero 25 (1.9%), either zero 1,304 (97.8%) — verifies the page's claim that 1,308/1,333 rows have at least one side priced |
| create_pool rows | PostAmount == ChangeAmount in 427/427 successful rows; **both sides priced in USD in 0/427** (base priced 305, quote 121, never both) — total USD liquidity at creation can NEVER be read directly from the dataset's USD fields; the unpriced (token) side must be priced externally |
| PumpSwap base/quote orientation | NOT consistent: base mint is WSOL in 626/772 pump_amm rows, quote is WSOL in 124 — reconstruction code must determine per-pool which side is SOL vs token, never assume base=WSOL |
| claimFee rows | DO carry post-amounts (381 rows, 0 nulls) — they are reserve snapshots too; change amounts are small negative fee claims |
| Gap between consecutive successful LP events, same pool | median 8 min, p90 61 min, max 300 min (truncated by the 6.7h window) — the "last LP event ≤ T" is typically minutes before T *for pools that have a later LP event* |
| Five sample tokens in the sample | **0 rows each** (by mint and by pool address) |

**Honesty constraint (stated explicitly, as required):** the sample covers 1 Oct 2026 only. None of the five tokens' creation+24h windows fall in it (ACT/Pnut 2024, JOB 27 Oct 2026, ABR/GROKTIMUS 29 Nov 2026), so the sample CANNOT test reconstruction for those tokens directly. It verifies the schema, the methods present, and field completeness only. Everything in §2 below is a test *in principle* on pools that happen to be in the sample, not a test on the five tokens.

**Sample completeness: UNKNOWN at dataset level.** The page calls the file a "sample"; whether the 1,333 rows are the complete LP-event set for those slots or a subset is not stated on the page. One consistency check passed: for test pool 3 (§2), CoinGecko's `liquidity_events` independently confirms the same single remove event with identical amounts, so the sample was complete for that pool. That is one pool, not a dataset-level proof.

---

## 2. Step 1 — Replay validation: last LP event + CoinGecko trades

**Method:** start from a Bitquery LP event's post-amounts, sum CoinGecko `trades/range` deltas (ISO dates, cursor pagination, already verified working) up to the next LP event, compare predicted vs actual pre-event reserves. Script: `code/replay_validation.py` (page cap 300). All three test pools are "create then rug within minutes" cases — good for validation mechanics, not representative of the population.

| Pool | Window | Trades | Base (SOL) error | Quote (token) error | Verdict |
|---|---|---|---|---|---|
| 1 — `6UuwNCg2…` (PumpSwap) | 00:09:35 → 00:17:44, 8 min | 290 (226 buys / 64 sells) | −0.087 SOL (**−0.017%**) | +409.6 tokens (**+0.057%**) | VERIFIED accurate |
| 2 — `7TQD2HGpLyJ9dhkxw6UMevBZYsTa32CmcXzdEJhgx6UY` (PumpSwap) | 01:23:39 → 01:31:52, 8 min | 266 | +2.54 SOL (**+0.456%**) | −3,223.8 tokens (**−0.426%**) | VERIFIED accurate |
| 3 — `3HW7KhnEEgxSx7Pw9w1SADLrqHwnmZLNxdtQ7VSUYxvG` (PumpSwap) | 00:05:02 → 01:45:01, ~100 min | 8,900 (5,594 buys / 3,306 sells), 90 pages, gross volume $1,181,094 | **−30.00 SOL (−20.9%)** | **+70,203,402 tokens (+60.2%)** | **FAILED** |

Logs: `evidence/replay_validation_20261202T185448Z.log` (pool 1), `evidence/replay_validation2_20261202T185512Z.log` (pool 2), `evidence/replay_validation3b_20261202T185713Z.log` (pool 3, full fetch) plus raw pages `20261202T185713Z_replay_trades_page*.json`. The first pool-3 run (`replay_validation3_20261202T185541Z.log`) hit the original 50-page cap at 5,000 trades and showed −15.8% / +39.1% — an incomplete fetch, NOT a falsification; it was re-run with the 300-page cap.

**Diagnostics run on pool 3 to isolate the failure (all VERIFIED):**
- **Trade feed is complete.** 8,900 trades, 0 duplicate tx hashes, 0 duplicate trade ids, max gap between consecutive trades 26s (no gaps >30s), first trade exactly at creation (00:05:02), last at 01:45:00. Gross token volume from CoinGecko trades (15.125B) is **98.2%** of the independent Birdeye hourly-OHLCV volume for the same token and hours (15.399B; Birdeye log `evidence/20261202T190207Z_birdeye_token_ohlcv_pool3.json`).
- **LP events are complete for this pool.** CoinGecko `liquidity_events` returns exactly one event — the 01:45:01 remove, base 116,564,446.015854 tokens / quote 143.428581265 SOL — identical to the Bitquery withdraw row (`evidence/20261202T190123Z_pool3_liq_events.json`). No missing deposit or withdrawal explains the gap (and a missing LP event could not explain it anyway: the missing flow is +30 SOL / −70.2M tokens, i.e. buy-shaped, while deposits/withdrawals move both sides the same direction).
- **The error grows with replay length/volume.** Replayed constant-product k grows 63% over the window (k/k0: 0.95 → 0.97 → 1.04 → 1.29 → 1.46 → 1.63) while the actual k grew only 28.6%. The net flow is small relative to gross flow (net +80.4 SOL vs gross 5,030 SOL in), so a systematic per-trade bias of only ~0.6% of gross SOL flow (30/5,030) and ~0.9% of gross token flow (70.2M/7,553M) fully explains the discrepancy.
- **A second red flag at creation:** the first trades price the pool at ~1.50M TOK/SOL, while the create_pool row's post-amounts imply 3.28M TOK/SOL (206,351,476 / 62.99). The create row's reserves do not reconcile with the opening trade prices. Mechanism UNKNOWN.
- **Fee accounting is the leading hypothesis but does not close the numbers.** One directly observed case (JOB boundary trade, §4) shows the pool losing 0.000054119 SOL more than the trader received (a ~0.025% routing/fee difference on a Jupiter-routed swap); direct swaps (ABR, ACT, Pnut) match the trade amounts exactly. A 0.25% swap fee alone does not explain a 0.6–0.9% accumulated bias, and the sign analysis is inconsistent across sides. Confirming the mechanism needs program-level fee analysis, which was not done here.

**Interpretation (INFERRED):** the naive replay is usable for short windows (minutes, hundreds of trades) but NOT for the 24-hour replay the experiment needs. Most pools have no LP event between creation and T, so the replay distance IS the full 24h — the long-window failure is the common case, not the exception. A fee-aware CPMM model plus long-window validation would be required to rescue this route; that work was not done and is not $0-trivial.

**What the sample proves / cannot prove about the full $3,000 dataset:** it proves the schema (methods, post-amounts, USD gaps, orientation inconsistency) and that short replays work. It cannot prove the full dataset is complete, that long replays work, or that the Feb–Sep 2026 cohorts are reconstructable — those need the full dataset ($3,000, outside this budget) and the long-window validation that failed here.

---

## 3. Step 2 — Free on-chain (RPC) reconstruction

**No Helius or Alchemy access exists in this workspace.** `muse.connector_search` returned no matches; `~/workspace/custom-connectors/` contains only `custom.birdeye`, `custom.coingecko`, `custom.supabase`. No accounts were created. All RPC work used the public endpoint `https://api.mainnet-beta.solana.com`.

### 3.1 Basic probe (JOB pool) — VERIFIED working

Script `code/rpc_probe.py`; log `evidence/rpc_probe_JOB_20261202T190321Z.log`. 6 calls, 9.7s total, 0 errors, 0 rate limits:
- `getSlot` → 476,679,027. `getAccountInfo` (pool) → owner = PumpSwap program, data_len 404.
- **Vault discovery works via `getTokenAccountsByOwner`:** WSOL vault `DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D` (1,528.06 WSOL) and JOB vault `58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww` (29,932,788.64 JOB) — current reserves, Dec 2. (One call took 6.91s; the rest <1s.)
- `getSignaturesForAddress` (limit 5) → 5 recent signatures; `getBlockTime` works.

### 3.2 Signature-history walk (JOB) — the pure-RPC route does not scale

Script `code/rpc_walk.py`; log `evidence/rpc_walk_JOB_stdout_20261202T190357Z.log`. 10 pages × 1,000 signatures = 10,000 signatures in 31.5s, 0 errors, 0 rate limits — but it only walked back ~6 hours (to 13:07 Dec 2); the target (28 Oct 2026, T for JOB) was not reached. Recent activity is ~1,000–1,700 txs/hour and bursty (one page covered 3 minutes). Extrapolating: reaching T for one pool needs on the order of 100–800 signature pages (~5–40 min per pool), and a full replay would additionally need one `getTransaction` per transaction in the window (JOB's first 24h alone had 17,100 trades). For ~3,000 pools that is hundreds of thousands to millions of RPC calls — not feasible on the public endpoint. The walk was stopped at the 10-page cap; the extrapolation is INFERRED from the measured page rate.

### 3.3 The hybrid method — VERIFIED on all five pools

**Method (no walk needed):** (1) one CoinGecko `trades/range` call with `to` = T returns the newest trade ≤ T on page 1 (newest-first) — that trade's `tx_hash` is the boundary transaction; (2) one public-RPC `getTransaction` on that hash returns `meta.postTokenBalances`, which include both vaults' balances immediately after that trade — i.e. the pool's reserves ~seconds before T. (3) USD value uses the boundary trade's own `price_from_in_usd` / `price_to_in_usd` (SOL price and token price at T).

**Gotcha encountered and fixed (VERIFIED):** the GROKTIMUS boundary transaction is a versioned (v1) transaction. With `maxSupportedTransactionVersion: 0` the RPC returns error −32015 ("Transaction version (1) is not supported…"). With `maxSupportedTransactionVersion: 1` it returns normally. Always request version 1. Log of the failure: `evidence/rpc_boundary_tx_GROK_20261202T190651Z.log`; success: `evidence/rpc_boundary_tx_GROK2_20261202T190700Z.log`.

**L(T) results — all five pools (VERIFIED):**

| Token | Pool | T (creation+24h) | Boundary tx (Δ from T) | SOL reserve | Token reserve | SOL USD | Token USD | **L(T) USD** | Side gap |
|---|---|---|---|---|---|---|---|---|---|
| ACT | Raydium `B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX` | 2024-10-20T11:36:39Z | 11:36:00Z (−39s) | 2,345.17720524 | 31,515,167.876312 | $372,165 | $371,890 | **$744,056** | 0.04% |
| JOB | PumpSwap `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8` | 2026-10-28T19:13:28Z | 19:12:04Z (−84s) | 637.50603826 | 28,445,069.730258 | $65,043 | $66,290 | **$131,333** | 0.95% |
| ABR | PumpSwap `5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb` | 2026-11-30T17:24:56Z | 17:24:00Z (−56s) | 26,722.776507039 | 659,067.698877 | $1,899,512 | $1,904,510 | **$3,804,022** | 0.13% |
| GROKTIMUS | PumpSwap `2ubbtHUHAP2oQd9619SKz3nQCFXWSfLQYn4MoPNYQZJf` | 2026-11-30T22:22Z (approx) | 22:22:00Z (~0s) | 577.47537781 | 34,744,131.597087 | $41,594 | $42,935 | **$84,529** | 1.59% |
| Pnut | Raydium `4AZRPNEfCJ7iw28rJu5aUyeQhYcvdcNm8cswyL51AY9i` | 2024-11-01T15:06Z (approx) | 15:05:58Z (−2s) | 294.912976257 | 78,995,523.1585 | $50,310 | $50,185 | **$100,496** | 0.12% |

Notes per pool (all VERIFIED from the raw transaction JSONs):
- **Vault identification:** PumpSwap vaults are token accounts owned by the pool account itself. Raydium AMM V4 vaults are owned by the pool authority `5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1` (same authority for both ACT and Pnut). The boundary transaction's `postTokenBalances` contains both vaults in every case — no separate vault-discovery call is needed.
- **Vault deltas match the boundary trade exactly** for JOB, ABR, ACT, Pnut (e.g. ACT: vault +55,550.405482 ACT / −4.130687728 SOL = the trade's amounts to the last decimal). GROK differs slightly on the SOL side (vault +0.136168885 SOL vs trader sent 0.135257717; +0.000911168, 0.67%) — that transaction is a multi-hop route through USDC accounts, so the vault received slightly more SOL than the single trade leg shows. The vault balance is authoritative either way; the trade amounts are not used for L(T).
- **Side-gap check:** in a CPMM the two sides should be ~equal in USD. Gaps of 0.04–1.59% are consistent with the boundary trade's own bid/ask spread and price staleness (the pool ratio vs the trade's implied price differ by the same ~1–3%). This is a consistency check, not ground truth (see §7).
- **2-year-old history works on public RPC:** the ACT (Oct 2024) and Pnut (Nov 2024) boundary transactions returned in 1.5s and 1.4s respectively, with full `preTokenBalances`/`postTokenBalances`. BigTable history depth is not a blocker for single-transaction lookups.
- **ABR data-quality flag (from the CoinGecko probe report, reused):** CoinGecko's own `reserve_usd` field for ABR was reported as $3.5B vs a $3.2k FDV — roughly 1,000× the directly-measured $3.80M L(T). The on-chain vault balances (26,722.78 SOL × $71.08 = $1.90M per side) are authoritative; CoinGecko's reserve field for this pool is not to be trusted. Do not use `reserve_usd` as a liquidity source.
- **Cost per pool (measured):** 1 CoinGecko call + 1 RPC `getTransaction` (~1–3s each), 0 errors across 5 pools (plus 1 error that was a version-parameter mistake, fixed). No rate limits hit in ~20 RPC calls total.

Raw evidence: boundary-trade responses `evidence/20261202T190446Z_JOB_boundary_trade.json`, `20261202T190610Z_ABR_boundary_trade.json`, `20261202T190646Z_GROK_boundary_trade.json`, `20261202T190710Z_ACT_boundary_trade.json`, `20261202T190710Z_Pnut_boundary_trade.json`; boundary-transaction raws `evidence/20261202T190453Z_JOB_boundary_tx_raw.json`, `20261202T190624Z_ABR_boundary_tx_raw.json`, `20261202T190700Z_GROK_boundary_tx_raw.json`, `20261202T190716Z_ACT_boundary_tx_raw.json`, `20261202T190716Z_Pnut_boundary_tx_raw.json`; per-call logs `evidence/rpc_boundary_tx_*.log`.

### 3.4 Volume V for JOB (the other half of R)

Script `code/volume_sum.py`; log `evidence/volume_sum_JOB_20261202T190610Z.log`; raw pages `evidence/20261202T190611Z_volsum_page*.json` (172 pages). JOB's first 24h [2026-10-27T19:13, 2026-10-28T19:13): **17,100 trades (7,744 buys / 9,356 sells), total volume $956,990.08**, in 190.9s. Minute-precision `from`/`to` excludes trades in [19:13:00, 19:13:28) on Oct 28 — at the observed rate near T this is a small underestimate, well under 1% (INFERRED). **No trader/wallet field exists in the trade attributes (VERIFIED)** — the secondary flag (unique traders < 100) cannot be computed from CoinGecko trades; it needs another source (Birdeye time-ranged trades are Lite-gated).

---

## 4. One-token end-to-end illustration (JOB) — NOT a result

JOB: V = $956,990.08, L(T) = $131,332.76 → **R = 7.287, flag R > 50: False.** This is a single-token arithmetic demonstration that both halves of the frozen definition are now measurable at $0. It is not a backtest, not a population result, and says nothing about whether Signal A predicts anything. Signal A remains UNVALIDATED; the experiment verdict remains INCONCLUSIVE.

---

## 5. Step 3 — Comparison and recommendation

### 5.1 Comparison table

| Dimension | Route A: Bitquery LP events + CoinGecko trade replay | Route B: Pure public RPC (signature walk + tx fetch) | Route C (RECOMMENDED): Hybrid — CoinGecko boundary tx + RPC `getTransaction` |
|---|---|---|---|
| L(T) accuracy | <0.5% over 8 min; **−21% / +60% over 100 min** (VERIFIED failure) | Exact vault balances in principle; never reached T in the test (walk too slow) | **Exact vault balances, VERIFIED on 5/5 pools** |
| V (24h volume) | CoinGecko pagination; measured for JOB: 172 pages / 191s | Would need every tx in 24h — infeasible | Same CoinGecko pagination as A (measured) |
| Cost | $0 for the sample; **$3,000 for the full 365-day dataset** (outside budget) | $0 | **$0 marginal** (uses already-held CoinGecko key + public RPC) |
| Implementation effort | Moderate: LP-event indexing, orientation handling, replay code — plus a fee model that does not yet exist | High: signature paging, instruction decoding per program (PumpSwap/Raydium/Meteora/CPMM), vault discovery per program | **Low:** 2 calls per pool; vault identification from the tx itself; version-1 parameter required |
| Coverage | Sample is 1 Oct 2026 only; full dataset starts 29 Oct 2025 (misses pre-Oct-2025 cohorts entirely) | Full history in principle (2-year-old txs verified retrievable) | Full history (2-year-old boundary txs verified); limited only by CoinGecko trade history depth |
| Main limitation | Replay error grows with window; dataset costs $3,000; sample completeness UNKNOWN | Signature paging: ~100–800 pages/pool, hours per pool; full replay needs 1 tx fetch per trade | V pagination cost scales with 24h trade count (JOB: 172 pages); secondary flag (unique traders) unavailable from CoinGecko |
| Rate limits hit | None on CoinGecko (paid key, 500 req/min, 500k/mo) | None in 10 pages, but sustained multi-hour paging untested | None in ~20 RPC calls; sustained 3,000-call run untested |

### 5.2 Recommended free path

**Use Route C for both halves of Signal A:**
1. **L(T):** CoinGecko `trades/range` (`from`=creation, `to`=T, page 1) → newest trade ≤ T → `tx_hash` → public-RPC `getTransaction` with `maxSupportedTransactionVersion: 1` → `meta.postTokenBalances` for the two vaults → USD via the boundary trade's `price_from_in_usd`/`price_to_in_usd`.
2. **V:** CoinGecko `trades/range` paginated over [creation, T), summing `volume_in_usd` (script `code/volume_sum.py`).
3. **Outcome windows (O-A..O-D)** use the same method at T+7d and T+30d (boundary tx at each horizon; L(T+7d) and L(T+30d) from vault balances; O-B/O-D zero-trade checks from an empty `trades/range` page).
4. **Do not use** the Bitquery replay for L(T), and do not use CoinGecko's `reserve_usd` field (ABR flag above). Do not use the pure-RPC signature walk except as a fallback for a single pool.

### 5.3 Scaling estimate for a ~3,000-pool cohort (INFERRED — needs measurement)

- **L(T) via Route C:** 2 calls per pool (1 CoinGecko + 1 RPC) = ~6,000 calls; at ~1–3s each, ~2–5 hours sequential, minutes if parallelised (10 workers). Public-RPC sustained rate for 3,000 calls is UNKNOWN — the probe sustained ~1 call/s without 429s, but a 3,000-call run has not been tested.
- **V via Route C:** the dominant cost. JOB needed 172 pages; a median pool will need far fewer (most pools trade far less than JOB in their first 24h), but the trade-count distribution across a real cohort is UNKNOWN. Bounds: if the median pool needs 1 page, V costs ~3,000 CoinGecko calls (trivial against the 500,000/month cap); if the median were JOB-like, it would exceed the monthly cap. **A trade-count survey across a sample of pools is the next measurement before committing to a cohort run.**
- **Route B for comparison:** ~100–800 signature pages per pool → 300k–2.4M RPC calls for 3,000 pools — infeasible on public RPC. **Route A (full dataset):** $3,000 — outside the $0 budget, and its replay method failed the long-window test anyway.

---

## 6. What remains unproven

1. **Ground-truth accuracy of Route C's L(T).** The side-balance check (0.04–1.59%) is consistency, not ground truth. The true test is comparing Route C's L(T) against an independent reserve reading for the same pool and time — e.g. a Bitquery LP event whose post-amounts land within minutes of T, or a second boundary transaction. Not done here (no LP event lands near T for any of the five pools).
2. **V accuracy over a full 24h window.** The 98% Birdeye cross-check covered one pool's 100-minute window, not a 24h window and not JOB's. CoinGecko trade completeness for high-volume 24h windows is INFERRED, not verified.
3. **The population frame.** Enumerating a survivorship-bias-free Feb–Sep 2026 creation cohort is still unsolved. Candidates (Bitquery $3,000 dataset; Triton Old Faithful backfill + Yellowstone live capture) are outside $0 or unbuilt. Five tokens are not a population.
4. **Cohort-scale costs.** Trade-count distribution, sustained public-RPC rate over thousands of calls, and total CoinGecko calls against the 500k/month cap are all UNKNOWN until measured on a pool sample.
5. **The secondary flag.** Unique traders < 100 cannot be computed from CoinGecko trades (no trader field). Birdeye time-ranged trades are Lite-gated ($39/mo, outside $0). An on-chain alternative (distinct signers across the 24h window's transactions) would need the full tx set — i.e. Route B's cost.
6. **Outcome measurement (O-A..O-D).** The method extends to T+7d/T+30d in principle (same boundary-tx technique), but no outcome was measured here.
7. **The replay discrepancy's mechanism.** Why the naive replay fails at 100 minutes (fee accounting? create-row staleness? aggregator routing?) is UNKNOWN. It does not block Route C, but it means Route A cannot be rescued without further research.
8. **Signal A itself.** Nothing here validates, partially validates, or invalidates Signal A. The experiment verdict stays INCONCLUSIVE.

## 7. Definitional changes — none applied; one separate recommendation

No change was made to the frozen Signal A definition. Listed separately, for the founder's decision only: **if** the secondary flag (unique traders < 100) proves unmeasurable at $0, the manifest could drop the secondary flag and keep the primary R > 50 flag only — but that is a design decision, not a finding of this assignment, and it is NOT applied here.

---

## 8. Evidence index

All under `~/workspace/tailproof-experiment/free-path/`:

- `REPORT.md` — this report.
- `code/inspect_bitquery_sample.py`, `code/inspect_bitquery_sample2.py` — sample inspection.
- `code/replay_validation.py` — replay test (page cap 300, CLI args for pool/mint/window/expected reserves).
- `code/rpc_probe.py` — basic RPC probe (pool account, vaults, signatures, block time).
- `code/rpc_walk.py` — signature-history walk with page cap and target timestamp.
- `code/volume_sum.py` — 24h volume summation with write-once raw pages.
- `evidence/bitquery_sample_20261001_20261202T185252Z.parquet` — the sample (sha256 `961dbbf32d4c7e3dc402679dabc2dafeb87da70adff0f41e07d9b0a7db6fd82b`).
- `evidence/sample_inspection_20261202T185330Z.log`, `evidence/sample_inspection2_20261202T185356Z.log` — sample findings.
- `evidence/replay_validation_20261202T185448Z.log`, `evidence/replay_validation2_20261202T185512Z.log`, `evidence/replay_validation3_20261202T185541Z.log` (capped run), `evidence/replay_validation3b_20261202T185713Z.log` (full run) + `20261202T185448Z/185512Z/185541Z/185713Z_replay_trades_page*.json` — replay raw pages.
- `evidence/20261202T190123Z_pool3_liq_events.json` — CoinGecko LP-event cross-check for pool 3.
- `evidence/20261202T190207Z_birdeye_token_ohlcv_pool3.json` — Birdeye independent volume cross-check.
- `evidence/rpc_probe_JOB_20261202T190321Z.log`, `evidence/rpc_walk_JOB_stdout_20261202T190357Z.log`, `evidence/rpc_walk_20261202T190357Z.log` — RPC probe and walk.
- `evidence/20261202T190446Z_JOB_boundary_trade.json`, `20261202T190610Z_ABR_boundary_trade.json`, `20261202T190646Z_GROK_boundary_trade.json`, `20261202T190710Z_ACT_boundary_trade.json`, `20261202T190710Z_Pnut_boundary_trade.json` — boundary trades.
- `evidence/20261202T190453Z_JOB_boundary_tx_raw.json`, `20261202T190624Z_ABR_boundary_tx_raw.json`, `20261202T190700Z_GROK_boundary_tx_raw.json`, `20261202T190716Z_ACT_boundary_tx_raw.json`, `20261202T190716Z_Pnut_boundary_tx_raw.json` — boundary transactions (raw).
- `evidence/rpc_boundary_tx_JOB_20261202T190453Z.log`, `rpc_boundary_tx_ABR_20261202T190624Z.log`, `rpc_boundary_tx_GROK_20261202T190651Z.log` (v0 failure), `rpc_boundary_tx_GROK2_20261202T190700Z.log`, `rpc_boundary_tx_ACT_20261202T190716Z.log`, `rpc_boundary_tx_Pnut_20261202T190716Z.log` — boundary-tx logs.
- `evidence/volume_sum_JOB_20261202T190610Z.log` + `evidence/20261202T190611Z_volsum_page*.json` (172 pages) — JOB 24h volume.
- `venv/` — clean Python venv (duckdb 2.0.1, pyarrow 26.0.1, pandas 3.1.2, numpy 2.5.5; no system-site-packages).

**Sources reused (cited, not re-probed):** dataset page `https://bitquery.io/datastore/datasets/solana-amm-lp-liquidity`; `~/workspace/tailproof-experiment/REPORT.md` (frozen manifest, INCONCLUSIVE verdict); `~/workspace/tailproof-experiment/evidence/coingecko_keyed_probes/PROBE_REPORT_2026-12-02.md` (trades/range with ISO dates, hourly OHLCV Raydium-only, liquidity_events limits, ABR reserve/FDV flag); `~/workspace/tailproof-experiment/evidence/birdeye_keyed_probes/PROBE_REPORT_2026-12-02.md` (free-tier 401s on liquidity endpoints).

**Spend:** $0. No Scout code, VPS, services, or automations were touched. No accounts created. No product features built.
