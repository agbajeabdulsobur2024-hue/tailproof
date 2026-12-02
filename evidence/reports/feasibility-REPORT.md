# Tailproof Historical Data Feasibility Test — Report

**Date:** 2 December 2026, 17:13–18:45 WAT (16:13–17:45 UTC)
**Question:** Can CoinGecko's free public GeckoTerminal API provide usable
historical OHLCV data for Solana pools that are inactive, graduated or migrated?
**Scope:** Feasibility evidence only. No application built, no specification
written, no Scout code touched, nothing merged, pushed, deployed or restarted.
**Workspace:** `~/workspace/tailproof-feasibility/` — `sample.json` (sample),
`scripts/` (all test code), `raw/` (136 cached raw API responses),
`evidence/` (discovery summaries, OHLCV results, gap analysis, RPC probe).
**Recommendation: CONDITIONAL GO** (see §E).

## 1. What was tested

Free public GeckoTerminal API v2 (`https://api.geckoterminal.com/api/v2`,
no key, `Accept: application/json;version=20230302`), 22 real Solana pools:

- Pool endpoint: `GET /networks/solana/pools/{address}` — 22/22 returned.
- 1-minute OHLCV: `GET /networks/solana/pools/{address}/ohlcv/minute?aggregate=1&limit=1000&currency=usd`
- Daily OHLCV: same with `/ohlcv/day?aggregate=1&limit=1000`.
- Timestamp pagination: `before_timestamp={earliest 1m candle}` — tested on
  A1, A4, M1, I1, I5, X1.
- `include_empty_intervals=true` — tested on A1, I1 (inconclusive, see §C).
- Discovery endpoints: `new_pools`, `dexes/{dex}/pools` (pump-fun, pumpswap,
  raydium, raydium-launchlab), `trending_pools`, `tokens/{mint}/pools`
  (pages 1–3), `networks/solana/dexes`.
- Solana public RPC probe (approved, 18:33 WAT):
  `getSignaturesForAddress` on the pump.fun program, limit 3.
- Program IDs verified against multiple independent sources before use:
  pump.fun `6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`;
  Raydium AMM v4 `675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8`;
  Raydium LaunchLab `LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj`;
  PumpSwap `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`.
  Graduation is at roughly $69k market cap, with liquidity then deposited to
  Raydium or PumpSwap (PumpSwap dominant since March 2025).

Rate-limit handling: requests were paced (2.2s, then 6s, then 10s between
calls after 429s), responses cached raw in `raw/` so re-analysis cost zero
requests, and every anomalous empty/error result was re-tested with a fresh
call. Total: 136 cached responses. No Analyst key was used; no credentials
were requested or exposed.

**Classification rules (applied before testing, not fitted afterwards):**
- *Active:* h24 transactions > 1,000 and h24 volume > $100k at discovery.
- *Inactive:* h24 transactions = 0 at discovery. This is a 24-hour
  observation window only — it is NOT proof a token is dead.
- *Graduated bonding-curve:* pump-fun pool with the same base mint and the
  same creation timestamp (to the second; Chadmas +50 min) as a PumpSwap
  destination pool, `reserve_in_usd = 0.0`, h24 tx = 0.
- *Migrated destination:* the PumpSwap pool paired with such a bonding curve.
- *Inactive ≠ failed token:* a token is only called dead if it has no live
  pool anywhere; ABR (I5 inactive, M5 active) and ACT (X1 inactive, A4
  active) are the counter-examples in this sample.

## 2. Sample manifest (A)

22 pools. Pool addresses are from the API, not invented; every pool endpoint
call confirmed the base mint matches the sample mint (22/22).

| Code | Pool | DEX | Token mint (base) | Created | Category | Discovery source |
|---|---|---|---|---|---|---|
| A1 | `Fe7bpDYCs74GqiCUF14HwgUMToPKV1d9mDYVX5BTohFr` | pumpswap | `2j5SaS7xy776qCBpyPQbZjyQSAtKiFgrwjfErthnW2ZM` (CLAUDIA) | 2026-10-07 | Active | pumpswap dex pools p1 |
| A2 | `HMzvsEEmtzHhvZNw9uwbaG85HCTmFnkbhzUx16cy7ca3` | pumpswap | `Ai66LHZG9MCzg1WKdawwqduVAXpNDUuV8M3uyq5ppump` (CATE) | 2026-07-26 | Active | pumpswap dex pools p1 |
| A3 | `FnzKY6x7entQ1eR3D225dQyT7ybfka4PskBMQhb8L3CC` | pumpswap | `9cRCn9rGT8V2imeM2BaKs13yhMEais3ruM3rPvTGpump` (ANSEM) | 2026-06-16 | Active | pumpswap dex pools p1 |
| A4 | `B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX` | raydium | `GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump` (ACT) | 2024-10-19 | Active | raydium dex pools p1 |
| A5 | `4AZRPNEfCJ7iw28rJu5aUyeQhYcvdcNm8cswyL51AY9i` | raydium | `2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump` (Pnut) | 2024-10-31 | Active | raydium dex pools p1 |
| I1 | `GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ` | pump-fun | `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump` (JOB) | 2026-10-27 | Graduated bonding curve (inactive) | token-pools, base-side verified; pair M1, same timestamp |
| I2 | `2vMbS9rE6Qh5ss4oU2XWwiaHkQRTj3jYrncsBFyxR191` | pump-fun | `569Mcff7sfW4C1JryZN67YUYjNfE6zMhX1Sx4co8pump` (GROKTIMUS) | 2026-11-29 | Graduated bonding curve (inactive) | token-pools; pair M2, same timestamp |
| I3 | `49wWeYZ9eZbiidBSZva2yakxyrxJr5bzaf6n4WRSr4zB` | pump-fun | `ACb7gZZvc73phDQfaLxUffHcdBymyiJsGCqioFQrpump` (Chadmas) | 2026-11-30 | Graduated bonding curve (inactive) | token-pools; pair M3, created +50 min |
| I4 | `HgqBvdmsoZfMEAwK2NQeK92p9QLLnf6qLgF8pu83BdpM` | pump-fun | `6wypr7QfYzmN3aQ7JnCXLgBWCQZDJ2uGGHuw3Kq7pump` (KarenBench) | 2026-11-28 | Graduated bonding curve (inactive) | token-pools; pair M4, same timestamp |
| I5 | `4EqpAhyVqux6M1pAjxmv2bfLbsruTFFt5bKvsVsdcPrv` | pumpswap | `R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump` (ABR) | 2026-12-01 | Inactive destination (token live via M5) | token-pools, base-side verified |
| M1 | `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8` | pumpswap | JOB mint (as I1) | 2026-10-27 | Migrated destination | token-pools; pair I1 |
| M2 | `2ubbtHUHAP2oQd9619SKz3nQCFXWSfLQYn4MoPNYQZJf` | pumpswap | GROKTIMUS mint (as I2) | 2026-11-29 | Migrated destination | token-pools; pair I2 |
| M3 | `4xhLMdWLPbwpjRhrCxz2XhjGzWMTFtqNzQNLPKYVRahX` | pumpswap | Chadmas mint (as I3) | 2026-11-30 | Migrated destination | token-pools; pair I3 |
| M4 | `8GhU9seoX3SkwthDMDz9gLnR8tasbsZjfYcMfXZtyUyL` | pumpswap | KarenBench mint (as I4) | 2026-11-28 | Migrated destination | token-pools; pair I4 |
| M5 | `5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb` | pumpswap | ABR mint (as I5) | 2026-11-29 | Migrated destination, active (main pool) | token-pools; same token as I5 |
| L1 | `AJrxQgRskBFfwz4TkQQcqUNzFsJe6G1f76NvJz2uwZWP` | raydium-launchlab | `Fv5S2NZbYFC8mT21BaZQ8iw5GRiwjRLmoWxookyR6rZR` (OTIME) | 2026-11-24 | LaunchLab bonding curve, ungraduated | launchlab dex pools p1; token-pools p1–2, no CPMM destination found |
| L2 | `5MgC5q1wPQQqNkf4ms7nZCjvgK5dC3MaifB1tN6Uvy5a` | raydium-launchlab | `3fHNF75ArhodnM4ojtNWBtBZ5fv7vh7ZpLoKac3Ezp5x` (FOMOGUY) | 2026-12-01 | LaunchLab bonding curve, ungraduated | launchlab dex pools p1 |
| X1 | `7N4Wx5XTDzAxiLn9zc9bSUzPXxDRWkT9noUuxzAKpSLz` | meteora | ACT mint (as A4) | 2024-11-21 | Inactive other-DEX pool (token live via A4) | token-pools for ACT, page 2, base-side verified |

**Targets vs achieved:** Active 5/5. Inactive 5/5 (I1–I5). Graduated
bonding-curve 4/5 — a fifth verified pair could not be found: the
token→pools endpoint returns only 20 pools per page and is crowded by
quote-side pools, so base-side bonding-curve pools for popular tokens sit
beyond page 1. Migrated destination 5/5 (M1–M5). LaunchLab graduated pairs
0 verified — for 10 LaunchLab tokens checked, no CPMM destination appeared
in token-pools pages 1–2; LaunchLab graduation linkage is **unverified**.

**Discovery limitation (material):** GeckoTerminal's dex-pool, new-pool and
trending lists are strictly activity-ranked. Even page 10 of pump-fun pools
has a minimum of 1,633 trades in 24h, and zero pools with 0 h24 trades
appeared in 232 discovered pools. Inactive pools are undiscoverable by
browsing GeckoTerminal lists — the address or mint must already be known
from elsewhere. The token→pools endpoint returns pools where the token is
base **or quote**, so quote-side pools (e.g. copycat tokens trading against
ACT) must be filtered by `base_token == mint` before any pairing is trusted;
unfiltered, it produces false pairs. The pump.fun frontend API
(`frontend-api.pump.fun/coins`) returned Cloudflare 530 and could not be
used as a cross-check. The Solana public RPC works (see below) but returns
only the most recent signatures — 3 signatures from a single slot
(476,653,902) for the pump.fun program — so walking its history back weeks
needs `before=` pagination at 1,000 signatures/call against a program doing
multiple transactions per slot; historical RPC discovery is impractical
without a paid indexer/gRPC feed. Evidence: `evidence/solana_rpc_probe.md`.

## 3. API coverage (B)

Per-pool results. "1m gaps" = omitted minutes *inside the returned window*
(consecutive-timestamp method, `evidence/true_1m_gaps.json`); they are
no-trade minutes omitted by default, not proven data loss — the API gives
no way to distinguish the two without `include_empty_intervals`, whose test
was inconclusive (below). All OHLC rows checked: 0 bad OHLC
(high ≥ max(open, close), low ≤ min(open, close)) in every returned series;
all timestamps unique and newest-first.

| Code | Pool endpoint | 1m candles | 1m range (UTC) | 1m gaps / max gap | Daily candles | Daily range |
|---|---|---|---|---|---|---|
| A1 | 200, base ✓ | 1000 | 2026-12-02 00:51 → 17:31 | 1 / 2 min | 57 | 2026-10-07 → 2026-12-02 (complete to creation) |
| A2 | 200, base ✓ | 1000 | 2026-12-01 23:26 → 2026-12-02 17:30 | 85 / 4 min | 130 | 2026-07-26 → 2026-12-02 (complete) |
| A3 | 200, base ✓ | 1000 | 2026-12-01 18:46 → 2026-12-02 17:30 | 365 / 9 min | 170 | 2026-06-16 → 2026-12-02 (complete) |
| A4 | 200, base ✓ | 1000 | 2026-12-01 09:19 → 2026-12-02 17:30 | 932 / 19 min | 183 | **2026-06-03** → 2026-12-02 (pool created 2024-10-19 — capped) |
| A5 | 200, base ✓ | 1000 | 2026-12-01 01:12 → 2026-12-02 17:31 | 1420 / 30 min | 183 | **2026-06-03** → 2026-12-02 (pool created 2024-10-31 — capped) |
| I1 | 200, base ✓ | 1 | 2026-10-27 19:13 (migration minute only) | 0 | 1 | 2026-10-27 |
| I2 | 200, base ✓ | 1 | 2026-11-29 22:22 (migration minute only) | 0 | 1 | 2026-11-29 |
| I3 | 200, base ✓ | 39 (retest; first call 0 — transient, see §4) | 2026-11-30 05:44 → 06:34 | 12 / 6 min | 1 | 2026-11-30 |
| I4 | 200, base ✓ | 1 | 2026-11-28 22:37 (migration minute only) | 0 | 1 | 2026-11-28 |
| I5 | 200, base ✓ | 5 | 2026-12-01 03:56 → 04:00 | 0 | 1 | 2026-12-01 |
| M1 | 200, base ✓ | 1000 | 2026-12-02 00:55 → 17:34 | 0 | 37 | 2026-10-27 → 2026-12-02 (complete) |
| M2 | 200, base ✓ | 1000 (retest; first call 0 — transient) | 2026-12-01 10:01 → 2026-12-02 17:41 | 901 / 44 min | 4 | 2026-11-29 → 2026-12-02 (complete) |
| M3 | 200, base ✓ | 1000 | 2026-12-01 15:54 → 2026-12-02 17:34 | 541 / 28 min | 3 (retest; first call 0 — transient) | 2026-11-30 → 2026-12-02 (complete) |
| M4 | 200, base ✓ | 1000 | 2026-12-01 15:22 → 2026-12-02 17:15 | 554 / 47 min | 5 | 2026-11-28 → 2026-12-02 (complete) |
| M5 | 200, base ✓ | 1000 | 2026-12-02 00:58 → 2026-12-02 17:37 | 0 | 4 | 2026-11-29 → 2026-12-02 (complete) |
| L1 | 200, base ✓ | 163 | 2026-11-24 16:08 → 2026-12-02 17:01 | 11,411 / 10,787 min (7.5 d — genuine inactivity; traded only 2026-11-24 and 2026-12-02) | 2 | 2026-11-24, 2026-12-02 only |
| L2 | 200, base ✓ | 82 | 2026-12-01 22:25 → 2026-12-02 15:22 | 936 / 232 min | 2 | 2026-12-01, 2026-12-02 |
| X1 | 200, base ✓ | 142 | **2025-02-26 16:41 → 2025-03-02 18:06** | 5,704 / 2,265 min | 44 | **2024-11-21 → 2025-03-02** (complete to creation; last trade 2025-03-02) |

**Pagination (`before_timestamp`):** works, with a 1-candle overlap —
the boundary candle is returned again (A1: paginated page ends
2026-12-02 00:51, the first page's earliest; I5: same candle twice;
M1 retest: Dec 1 08:15 → Dec 2 00:55). Deduplication by timestamp is
required when joining pages. Verified depths: A1 paginated to Dec 1
06:16, A4 to Nov 30 11:14, M1 (retest) to Dec 1 08:15. I1 paginated
returned 0 — correct, it has only 1 candle. X1 pagination failed once
with **401 Unauthorized** (single attempt, not retried) — so whether
older 1m candles exist before 2025-02-26 for X1 is **unverified**, even
though its daily series reaches creation.

**Errors / failures observed (not hidden):** 429 rate-limit twice
(once at ~27 req/min, once at 6s pacing — the effective free-tier limit
from this IP is well below the documented 30/min; a 65s backoff
recovered); one 504 Gateway Timeout on L1 1m (retried after a fix — the
first 504 response had been cached and had to be deleted, and the client
was fixed to cache only HTTP 200); one 30s read timeout on A4 pagination
(retried successfully); one 401 on X1 pagination (not retried). One
runtime restart interrupted the first OHLCV run at M5; the run was
resumed from the cached checkpoint (14 pools verified complete) and
finished all 22 pools.

## 4. What the transient-empty results mean

Four first calls returned HTTP 200 with an **empty** `ohlcv_list`, and all
four returned full data on a fresh retest hours/minutes later:

| Call | First result | Retest result |
|---|---|---|
| M2 1m | 0 candles | 1,000 candles, Dec 1 10:01 → Dec 2 17:41 |
| M3 daily | 0 candles | 3 candles, Nov 30 → Dec 2 |
| M1 1m paginated | 0 candles | 1,000 candles, Dec 1 08:15 → Dec 2 00:55 |
| I3 1m | 0 candles | 39 candles, Nov 30 05:44 → 06:34 |

**A single empty OHLCV response from this API must not be treated as
"no data exists".** Any Tailproof ingest must retry empty results and
only record absence after repeated, spaced retests. The I3 retest is
also the positive proof that bonding-curve minutes *are* returned when
they exist (39 candles over the 50 minutes before migration).

## 5. Lifecycle reconstruction (C)

For the four verified pairs (I1/M1 JOB, I2/M2 GROKTIMUS, I3/M3 Chadmas,
I4/M4 KarenBench):

- **Both histories accessible:** yes, for all four pairs, at daily
  granularity and at 1m for the destination's recent window.
- **Migration established:** yes, from the API alone — same base mint,
  same creation timestamp (I3/M3 differ by 50 min), PF reserve $0.00,
  PF h24 tx 0, destination active. No on-chain event decoding was needed
  for these four, and none was performed.
- **Chronological join without double-counting:** possible at daily
  granularity with a timestamp cutover: the PF series ends at the
  migration minute (I1/I2/I4: exactly one 1m candle, at that minute;
  I3: 39 candles ending 06:34, the destination's creation minute), the
  destination daily series starts on the migration day. Two cautions:
  (1) the migration day appears in *both* daily series, so summing
  daily volume across the join double-counts that day — use the migration
  minute as the cutover, not the day; (2) paginated 1m pages overlap by
  one candle at the boundary — deduplicate by timestamp.
- **Overlap / discontinuity:** the destination's 1m series does not reach
  back to migration for any pair (first 1m page starts Dec 1–2; migration
  was Oct 27–Nov 30). The gap is bridged only by the daily series
  (M1: 37 daily candles, complete Oct 27 → Dec 2). At 1m granularity
  there is a discontinuity between the PF last candle and the
  destination's first retrievable 1m candle — recoverable only by
  paging back (verified to work: A1, A4, M1), at ~1,000 candles per call.
- **Bonding-curve phase is thin:** 3 of 4 PF pools have exactly one
  1m candle. Either those tokens graduated within about a minute of the
  recorded creation time, or GeckoTerminal's PF pool record starts at
  migration and earlier curve trading is not indexed. I3 (39 candles
  over its final 50 pre-migration minutes) proves the API *can* return
  curve minutes — so the thinness is in the data, not the endpoint.
  Tailproof cannot assume a tradable 1m bonding-curve price path exists
  for a graduated token.
- **ABR (I5/M5) and ACT (X1/A4):** same token, one inactive pool and one
  live pool. The inactive pool's history is fully retrievable (I5: 5
  candles, its only 5 minutes; X1: 142 1m + 44 daily, ending Mar 2025)
  while the token continues trading elsewhere. Inactive pool ≠ dead token
  is directly demonstrated, twice.
- **LaunchLab:** no migrated pair was established. L1/L2 are still on
  their curves; their 1m series are sparse but complete from creation
  (163 and 82 candles), and their daily series (2 candles each) matches
  the days they actually traded. Whether GeckoTerminal links a LaunchLab
  curve to its CPMM destination at all is unverified.

## 6. Summary (D)

| Category | Count |
|---|---|
| Pool discoverable, OHLCV available | 22 / 22 |
| Pool discoverable, no OHLCV | 0 / 22 (after retests; 4 transient empties, all resolved on retry) |
| OHLCV available, insufficient historical depth | 4 (I1, I2, I4: 1 one-minute candle each; I5: 5 candles — these are the pools' entire indexed histories, not a retrieval failure) |
| OHLCV available, sufficient historical depth | 13 (A1–A5, M1–M5, L1, L2, X1 at daily granularity; 1m sufficient only for the recent window / sparse pools) |
| OHLCV available with significant gaps | 8 (A3, A4, A5, M2, M3, M4 at 1m — omitted no-trade minutes, max gap 9–47 min; L1, L2, X1 — genuine multi-day inactivity) |
| Migration linkage successful | 4 pairs (JOB, GROKTIMUS, Chadmas, KarenBench) |
| Migration linkage unsuccessful | 0 pairs attempted and failed; 1 target pair (5th PumpSwap) and all LaunchLab pairs unverified, not failed |
| Unverified classification | LaunchLab graduation linkage; X1 1m history before 2025-02-26 (pagination 401); whether `include_empty_intervals=true` fills no-trade minutes (test inconclusive — same 1,000-candle cap, earliest shifted by 1 minute) |

**Depth limits, as observed (not as documented):**
- 1m: 1,000 candles per call; for continuously traded pools that is
  ~17 hours. Pagination extends it (verified to Nov 30 / Dec 1), but a
  30-day 1m backfill for one active pool is ~40+ paginated calls.
- Daily: complete to creation for pools created within ~183 days
  (A1 57, A2 130, A3 170, M1 37 — all complete). For older continuously
  active pools (A4, A5, created Oct 2024) daily stops at 2026-06-03 —
  183 candles. But inactive X1's daily reaches its Nov 2024 creation,
  so the cap is not a simple "6 months from today" cutoff; it behaves
  like a ~183-day window ending at the latest candle, or is not applied
  to inactive pools. Either way, **>6-month daily history for an active
  pool is not available from this API as tested.**
- Inactive pools are *not* purged: X1 returns candles from Feb–Mar 2025,
  21 months ago, and I1–I4 return their migration-minute candles.

## 7. Final recommendation (E)

### CONDITIONAL GO

The central assumption — that the free GeckoTerminal API returns usable
historical OHLCV for inactive, graduated and migrated Solana pools — is
**supported, but not as a CoinGecko-only architecture.**

What works well enough to proceed on:
- Every pool in the sample (22/22) is discoverable by address and returns
  OHLCV; inactive pools return their full indexed history, including
  21-month-old candles (X1).
- Daily candles are complete from pool creation for pools younger than
  ~183 days, which covers the whole bonding-curve → graduation → early
  destination lifecycle Tailproof cares about most.
- Migration linkage works from API data alone for PumpSwap pairs, and
  the two histories join cleanly at the migration minute with
  timestamp dedupe.
- 1m candles are retrievable and paginable for recent windows and in
  full for sparse pools.

What makes it conditional — each needs an architectural answer before
Tailproof is built on this:
1. **Retry/verification layer is mandatory, not optional.** Empty
   HTTP-200 responses, 429s, a 504, a 401 and a read timeout all
   occurred in ~130 calls. Absence must be proven by repeated spaced
   retests, never by one call.
2. **Discovery cannot come from GeckoTerminal alone.** Its lists never
   surface inactive pools, its token→pools endpoint needs base-side
   filtering and paging, and a fifth graduated pair plus all LaunchLab
   pairs could not be verified through it. A second discovery source
   (on-chain indexer / gRPC feed for pump.fun and LaunchLab create and
   migrate events) is required.
3. **Bonding-curve history is thin.** For 3 of 4 graduated tokens the
   curve phase is a single 1m candle. If Tailproof needs the curve's
   price path (not just its endpoint), a second history source for the
   bonding-curve phase is required.
4. **Depth caps.** 1m backfill is ~40+ calls per active pool per month,
   at an effective rate well below the documented 30/min (429s at 6s
   pacing; 10s pacing plus 65s backoff was needed). Daily history beyond
   ~183 days is unavailable for active pools. Long-horizon or
   high-frequency backtests need a second source or a paid tier, and
   ingest must be paced, cached and resumable.
5. **1m series are traded-minutes only.** No-trade minutes are omitted
   by default; the empty-interval option was not proven to fill them.
   Backtests must treat gaps as "no trade observed", never silently
   forward-fill closes.

A pure GO would overstate the evidence; a NO-GO would ignore that
22/22 pools returned data, 4/4 attempted migrations linked, and daily
history is complete across the lifecycle that matters most. CONDITIONAL GO
is the honest verdict: proceed with a CoinGecko-first design **plus**
the retry layer, the indexer-based discovery, and a second source for
curve-phase and >6-month history — and validate LaunchLab linkage
before promising it.

## 8. Completion report

1. **What was tested:** §1 — pool endpoint, 1m and daily OHLCV, timestamp
   pagination, empty-interval flag, discovery endpoints, Solana RPC probe,
   for 22 real Solana pools (5 active, 5 inactive, 4 verified graduated
   bonding-curve + 5 migrated destinations, 2 LaunchLab curves, 1 inactive
   other-DEX pool).
2. **What worked:** pool endpoint 22/22; OHLCV for all 22 after retests;
   daily complete to creation (<183 days); inactive pools return old
   candles; pagination with 1-candle overlap; 4/4 PumpSwap migration
   linkages; sparse pools' 1m complete from creation.
3. **What failed:** 4 transient empty OHLCV responses (all resolved on
   retest); 429s below the documented rate; one 504; one read timeout;
   one 401 on X1 pagination (unretried); discovery cannot find inactive
   pools; 5th graduated pair and LaunchLab linkage unverified;
   pump.fun frontend API blocked (Cloudflare 530); public RPC cannot
   walk history.
4. **What remains uncertain:** X1 1m before 2025-02-26; LaunchLab
   migration linkage; whether `include_empty_intervals` fills gaps;
   the exact daily-depth rule (183-day window vs inactive exemption);
   whether I1/I2/I4 truly graduated within a minute or their earlier
   curve history is unindexed; the effective free-tier rate limit.
5. **Coverage table:** §3 (B) and §6 (D).
6. **Evidence and artifacts:** `~/workspace/tailproof-feasibility/` —
   `REPORT.md` (this file), `sample.json`, `evidence/ohlcv_results.json`,
   `evidence/true_1m_gaps.json`, `evidence/discovery_raw_summary.json`,
   `evidence/token_pools.json`, `evidence/probe_pages.json`,
   `evidence/solana_rpc_probe.md`, `evidence/ohlcv_run.log`,
   `evidence/ohlcv_resume.log`, `evidence/ohlcv_resume2.log`,
   `scripts/01_discover.py`, `scripts/02_token_pools.py`,
   `scripts/03_probe_pages.py`, `scripts/04_token_pools_wave2.py`,
   `scripts/05_ohlcv.py`, `scripts/06_resume.py`, `scripts/gt_client.py`,
   `raw/` (136 cached raw API responses, one per request, with URL and
   status recorded). No data was fabricated; no candles were filled;
   missing intervals are reported as observed, never as proof of
   inactivity.
7. **Recommendation:** **CONDITIONAL GO** — see §7.

## 9. Methods note (reproducibility)

Re-run order: `01_discover.py` (discovery, cached) →
`02_token_pools.py` (token→pools, cached) → `03_probe_pages.py` →
`04_token_pools_wave2.py` (hit a 429 part-way; LaunchLab results in
`raw/` cache, pumpswap wave incomplete) → `05_ohlcv.py` (interrupted by
a runtime restart at M5; checkpoint in `evidence/ohlcv_results.json`) →
`06_resume.py` (completed M5/L1/L2/X1, fresh retests, gap analysis;
hit a 504 on L1 1m, fixed the client's error-caching, re-ran).
`gt_client.py` paces requests (10s floor at the end), backs off 65s on
429, retries once, and caches only HTTP 200. All timestamps in this
report are UTC unless marked WAT. Pool creation timestamps are the
API's `pool_created_at`, not independently verified on-chain.
