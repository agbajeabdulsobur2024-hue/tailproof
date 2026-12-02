# Tailproof — Architecture

**Status: 2 Dec 2026.** Initial architecture. The repo is a skeleton:
directory structure, README, `.gitignore`, and `.env.example` exist;
no provider, liquidity, experiment, population, or identity code is
implemented yet. Everything below marked **planned** is design, not
built. The other tracks own `src/` and `tests/`; this document is the
shared design they build against.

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

- **CoinGecko** (`providers/coingecko/`) — planned. Pro API key via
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

Accuracy status: the side-balance check is consistency, not ground
truth. The open accuracy investigation (other tracks) is to compare
Route C's L(T) against an independent reserve reading for the same
pool and time, and to handle intervening LP events between the
boundary trade and T. Do not present Route C L(T) as ground truth
until that investigation lands.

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

## What is built vs planned (2 Dec 2026)

| Component | Status |
|---|---|
| Repo skeleton (dirs, README, `.gitignore`, `.env.example`) | Built |
| Docs (`docs/`, `AGENTS.md`) and research imports (`research/`, `evidence/reports/`) | Built (this track) |
| CoinGecko client (ISO trades/range, pagination, rate limit, retries, checkpoint resume, accounting) | Planned |
| Solana RPC client (Route C `getTransaction`) | Planned |
| Route C liquidity measurement + accuracy investigation | Planned |
| Identity resolution | Planned (methodology defined in research) |
| Population discovery (Route A one-day Old Faithful test) | Planned / in progress on another track |
| Signal A experiment run on a real cohort | Blocked — no population frame yet |
| Any product surface (chat, API, Telegram, MCP, Blink, swaps) | Out of scope |
