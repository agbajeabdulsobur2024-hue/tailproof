# Tailproof — Data Sources

**Updated: 6 Dec 2026** (CoinGecko section re-audited against the
account evidence and the live `/health` reading of 6 Dec 2026 ~15:00
WAT; all other sections unchanged since 2 Dec 2026 unless noted).
Every source used so far, with capability
verdicts. Labels: **VERIFIED** (checked against primary evidence —
a probe run in this workspace or the provider's own doc/page),
**INFERRED** (follows from verified facts), **UNKNOWN** (cannot be
established from available evidence). Prices are as reported on
2 Dec 2026 and may have changed; re-verify at purchase time.

## CoinGecko (paid key held)

- **Access:** paid key held by the user, saved to the secure connector
  `custom.coingecko` (helper
  `~/workspace/custom-connectors/custom.coingecko/bin/coingecko.py`).
  The key itself is never in this repo. `/key` reports plan
  `"Other"`, **500 req/min, 500,000 calls/mo**. VERIFIED 2 Dec 2026.
  The plan name does not match "Analyst" literally — **UNRECONCILED**;
  the user describes the key as Analyst. Which tier unlocks the gated
  endpoints (`top_holders`, `top_traders`, `liquidity_events`) is
  UNKNOWN and must be confirmed in writing before paying.
  **Reconciliation note (6 Dec 2026):** the mismatch is still open.
  An earlier README revision (merge `cb4964c`, 5 Dec 2026) claimed it
  was closed on the ground that the claimed complimentary Analyst key
  is the same key already connected. That inference is withdrawn: the
  key being the same key does not establish the plan name, and no
  account evidence in the repo records "Analyst" as the plan name —
  `/key`, the authoritative account evidence, reports `"Other"`.
  "Analyst" remains the user's description of the key, not a verified
  plan name. Gated-endpoint entitlement stays UNKNOWN.
- **Usage to date (VERIFIED):** 0 used at probe time (2 Dec 2026
  evening); 360 used before the trade-count survey; **3,744 used at
  end of the survey** (3,384 calls for the survey), 496,256 remaining.
  Trail since: 4,206 (Route C milestone, 3 Dec) → 4,948 (live
  `/health`, 3 Dec ~11:19 WAT) → 6,579 (4 Dec ~21:55 WAT) →
  **6,700 / 500,000 (1.34%) at the last observed read, live
  `/health`, 6 Dec 2026 ~15:00 WAT, deployed SHA `8554a5b`**.
  Successive `/health` reads drift by +1 per read with no
  investigation between them (the read itself is counted), so small
  deltas between reads are not investigations; the earlier
  unattributed +3s are consistent with that behaviour.
- **Budget control (VERIFIED in code on main `8554a5b`):** a circuit
  breaker refuses new CoinGecko spend at 90% of the monthly quota
  (450,000 calls) and refuses when usage cannot be established
  (`backend/circuit_breaker.py`: `COINGECKO_MONTHLY_LIMIT = 500_000`,
  `BUDGET_REFUSE_FRACTION = 0.90`). Headroom at the last observed
  reading: 443,300 calls to the breaker — ~27,700 investigations at
  the measured 16 calls per fresh investigation. The former global
  freeze guard was removed by founder decision (merged 5 Dec 2026,
  `d0475d3`); the breaker is the control, never a freeze.
  Per-investigation cost is 16 calls (ABR and GROKTIMUS, 4 Dec 2026;
  run 3, 6 Dec 2026, again 16 calls). `/health` never spends a
  CoinGecko call by default (usage from the 60 s cache or the
  persisted snapshot, labelled "snapshot" or "stale"); a live `/key`
  read happens only with `TAILPROOF_HEALTH_LIVE_USAGE=1`.
- **VERIFIED working:** `trades/range` with ISO `from`/`to` + cursor
  pagination (100 trades/page) — exact trade-level volume for Raydium
  and PumpSwap pools; pool/token current state; pool `info`
  (holder-distribution snapshot, mint/freeze authority, developer
  holding); recent trades (last 300 / 24h); `top_holders` (current
  snapshot, ACT verified); daily + recent 1m OHLCV (free
  GeckoTerminal, 18/18 pools); `launchpad_details` as a hint only —
  it is **wrong for JOB** (`completed: false`, no destination, despite
  its 27 Oct migration) while correct for GROKTIMUS and Chadmas.
- **VERIFIED not working / limited:** historical liquidity — no
  endpoint gives a historical reserve; `liquidity_events` is 400 for
  Raydium ("not tracked for this network or DEX") and sparse /
  reserve-less for PumpSwap (JOB 2 events, both weeks after T; ABR
  and GROKTIMUS 0); hourly OHLCV via `before_timestamp` works for
  Raydium only (ACT 24 candles, $140,070,974.89) and returns empty
  for PumpSwap pools at every historical date tested; unix timestamps
  in `trades/range` silently return 0 trades for PumpSwap pools (use
  ISO strings); daily OHLCV caps at ~183 days for older active pools
  (exact rule UNKNOWN); current `reserve_in_usd` is unreliable on
  long-tail pools (ABR $3.5B vs $3.2k FDV — do not trust it); new-pools
  covers only the past 48 hours, so CoinGecko cannot enumerate a
  population.
- **Free tier (GeckoTerminal, no key):** pool OHLCV works (Phase 1),
  but the endpoints Tailproof needs most for Signals B and C are 401
  on free; effective rate limit is well below the documented 30/min
  (429s observed at 6s pacing); transient empty HTTP-200 responses
  occur — retry, never treat one empty response as absence.
- **Role:** OHLCV, pool/token state, identity metadata, launchpad
  hints, recent trades, and (paid key) exact windowed volume. Never
  population discovery. Never a liquidity source.

## Birdeye (free key held)

- **Access:** free key held by the user, saved to the secure connector
  `custom.birdeye`. Standard (free) plan: **30,000 CU/mo, 1 req/sec**.
  VERIFIED 2 Dec 2026 (20-call probe run cost 146 CU; 29,854 CU
  remaining).
- **VERIFIED working (free tier):** daily OHLCV to creation (ACT 774
  candles 2024-10-20 → 2026-12-02; JOB 37; ABR 4); `token_overview`.
- **VERIFIED gated (401 on free tier, all pools tested):**
  `liquidity/ohlc/pair`, `liquidity/history/pair`,
  `txs/token/seek_by_time` — "Your API key lacks sufficient
  permissions". Matches Birdeye's own accessibility table: gated to
  **Lite ($39/mo)** and above. The free tier CANNOT measure Signal A
  as frozen. Lite is NOT approved ($0 budget stands).
- **UNKNOWN:** depth of the Lite endpoints on old/inactive tokens
  (untested on a paid key); Lite CU allowance (1.5M vs 2.5M conflict
  in sources). Birdeye is address-keyed and cannot enumerate a
  population.
- **Role (if Lite were approved):** time-ranged trades, liquidity
  history from 2024-01-01, holder-count history, top traders,
  5,000-candle OHLCV. Best secondary overall per the validation report.

## Solana public RPC (no key)

- **Endpoint:** `https://api.mainnet-beta.solana.com`. VERIFIED working
  2 Dec 2026: `getSlot`, `getAccountInfo`, `getTokenAccountsByOwner`
  (vault discovery), `getSignaturesForAddress`, `getBlockTime`,
  `getTransaction` (including 2-year-old transactions, ~1.5s).
- **VERIFIED working for Route C:** single `getTransaction` with
  `maxSupportedTransactionVersion: 1` returns `meta.postTokenBalances`
  for both pool vaults. Vault identification: PumpSwap vaults are
  token accounts owned by the pool account; Raydium AMM v4 vaults are
  owned by the pool authority
  `5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1`.
- **VERIFIED not feasible:** signature-history walking for population
  discovery — 10 pages × 1,000 signatures walked back only ~6 hours
  for JOB; reaching T needs ~100–800 pages per pool, plus one
  `getTransaction` per transaction for a full replay. Sustained
  public-RPC rate over thousands of calls is UNKNOWN (no 429s in ~20
  calls; a 3,000-call run untested).
- **Role:** Route C liquidity reads only. Not a discovery source.

## GeckoTerminal (free, no key) — see CoinGecko above

Covered under CoinGecko. Discovery lists are activity-ranked and never
surface inactive pools; token→pools needs base-side filtering.

## Bitquery

- **Free sample (VERIFIED):** Solana AMM LP Liquidity dataset sample,
  1,333 rows, 1 Oct 2026 only (00:00:10–06:40:02 UTC), sha256
  `961dbbf32d4c7e3dc402679dabc2dafeb87da70adff0f41e07d9b0a7db6fd82b`.
  Schema verified (methods, post-amounts, USD gaps, orientation
  inconsistency — base mint is WSOL in 626/772 PumpSwap rows, quote
  in 124). Sample completeness at dataset level UNKNOWN. 0 rows for
  any of the five sample tokens. The naive replay built on it FAILED
  the long-window test (−20.9% / +60.2% over 100 min).
- **Pricing (VERIFIED from the dataset page, 2 Dec 2026):** $300 for
  the latest month (Nov 1 → Dec 1, 2026); **$3,000 for the last 12
  months** (Dec 1, 2025 → Dec 1, 2026); data starts 29 Oct 2025.
  The $300 window covers only the last 30 days and is useless for
  Feb–Sep 2026 cohorts; the $3,000 window does cover them.
  **OFF the table unless the user explicitly approves** ($0 budget).
  (The experiment-era figure of $300 + $600 for the Pump.fun Parquet
  + Solana DEX Trades/Pools datasets is superseded by the page-read
  prices above for the LP-liquidity dataset; the $600 figure is
  retained here only as reported, not verified.)
- **Role:** candidate lifecycle ground truth (decoded create/trades/
  migrate) and the cross-check frame for the Route A test (427
  successful `create_pool` rows, 1 Oct 2026). Not a $0 path.

## Dune

- **Status:** batch research only; 6–7h stale; decoded pump.fun
  tables back to 2022, secondary-sourced. API returns 401 without a
  key (VERIFIED in the experiment's keyless probes). A time-boxed
  enumeration probe is part of the Route A decision (see
  `docs/DECISIONS.md`) — not yet run.
- **Pricing:** $65/mo annual (validation Part 2) vs ~$75/mo
  (validation §4 full-stack estimate) — **conflicting secondary
  figures; exact price UNKNOWN**. Commercial-use terms UNKNOWN.
- **Role:** cross-check for the population frame; offline backtesting
  only. Never live discovery.

## Triton Old Faithful (+ Anza Jetstreamer + Superbank)

- **Status:** recommended primary population method (validation Part
  2): the only route simultaneously complete from genesis, free as
  data (own compute/bandwidth only), content-addressed and
  hash-verifiable, built on open-source tooling. **Not yet tested.**
  The one-day test (1 Oct 2026) is the active work — see
  `docs/DECISIONS.md`.
- **UNKNOWN:** Triton minimum deposit ($25 vs $125 conflict in
  sources); runtime, storage, and engineering effort for a Feb–Sep
  replay (to be reported by the one-day test); whether failed
  transactions or incomplete blocks could omit records.
- **Role:** population backfill (decode five program IDs over the full
  slot range) + Yellowstone gRPC live capture going forward. Replay
  buffers are ≤ ~4 days — going-forward capture is mandatory
  whichever backfill is chosen.

## Helius (no key held)

- **Free tier (as reported in validation Part 3, not re-probed here):**
  1M credits. Best cheap per-token history engine: Parsed Events Scan
  for bonding-curve history; live discovery going forward. Cannot
  enumerate a population (address-scoped). Historical Accounts start
  7 Sep 2026 (per validation Part 2). No Helius access exists in this
  workspace; no account created.
- **Role (if a free key were obtained with approval):** per-token
  bonding-curve history, live discovery, migration lineage
  cross-check. Developer tier $49/mo only if needed (operating-cost
  estimate, not approved).

## Alchemy (no key held)

- **Free tier (as reported in validation Part 3, not re-probed here):**
  30M CU. Best historical state: pool reserves and holder snapshots
  at any slot since Jul 2025 — the "what was true at time T" evidence
  for Signals B and C. No Alchemy access exists in this workspace;
  no account created.
- **Role (if a free key were obtained with approval):** reserves/
  holders at past slots; cross-check for Route C L(T).

## Other sources

- **DexScreener:** free corroboration for current state (VERIFIED in
  keyless probes as current-state only). Flagged API-terms grey area
  (per validation Part 3) — corroboration only, never a primary
  source.
- **Jupiter Tokens API v2:** keyless (VERIFIED 2 Dec 2026, live ACT
  family data); canonical-verification checkmark for identity work.
  Verification means "canonical for this ticker", not safe. Docs
  conflict on rate limit — UNKNOWN. Jupiter verification is not an
  endorsement (Jupiter's own FAQ).
- **DeFiLlama:** daily TVL history for 4,371 Solana pools (VERIFIED),
  but no PumpSwap, ~$10k TVL floor, no Solana pool address in the
  record, current-survivor frame — **REJECTED as a population frame**.
- **Moralis:** weakest fit (no free tier; holder/launchpad endpoints
  disputed). Not used.
- **Allium:** candidate only — named `liquidity_events` schema and
  genesis balances; paid pricing undisclosed; 20k free credits to
  probe with before budgeting (per validation Part 3). Not probed.
- **Flipside:** dead — sold to SonarX, shut 17 Jun 2026 (VERIFIED in
  validation research). Any plan assuming it must be re-based.
  **SonarX:** contact-led onboarding, trial by request form only; no
  self-serve free tier (VERIFIED in experiment probes).
- **Solscan public API:** dead (404 / connection closed; VERIFIED in
  experiment probes). **pump.fun frontend API:** blocked (Cloudflare
  530 / 403 / 404; VERIFIED repeatedly). **Raydium api-v3:** current
  state only. **Google BigQuery public Solana dataset:** frozen at
  31 Mar 2025; needs a GCP account/project.
- **STA (Solana Token Alerts):** not a data source for Tailproof; a
  methodological reference. Its published outcome statistics are
  VERIFIED from its own pages (see `docs/RESEARCH_STATUS.md` §Phase 3)
  but it is NOT a valid benchmark for Signal A.
