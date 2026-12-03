# Route C expanded validation — 15-pool sample

**Date:** 3 December 2026 (track b)
**Question:** does Route C measure L(T) exactly, approximately, or not at
all — beyond the five original pools, on a deliberately varied sample,
with intervening vault events checked directly on-chain?
**Labels:** **VERIFIED** (ran it / read the primary source),
**INFERRED** (follows from verified facts; what would confirm it is
stated), **UNKNOWN** (cannot be established). Classifications
**EXACT / APPROXIMATE / UNAVAILABLE** are working labels for track (c)'s
data model: EXACT means the boundary trade is verified as the
on-chain-last vault transaction ≤ T AND no LP-shaped transaction occurs
in (boundary, T], up to the valuation uncertainty (half the side gap).
**Budget:** $0 spent. No purchases, subscriptions, paid datasets, no new
accounts. No Scout code, config, VPS, services or automations touched.
No credentials in any file, commit, log, or doc. No full historical
extraction. No production deployment.

> **CORRECTION (audit milestone, 3 Dec 2026 — see
> `docs/DELIVERY_2026-12-03_AUDIT.md`, D-22):** the §6 tally in
> this report — **8 EXACT / 3 APPROXIMATE / 4 UNAVAILABLE** — is
> superseded. Corrected tally: **0 EXACT / 11 APPROXIMATE / 4
> UNAVAILABLE** (D-20: A1 CLAUDIA EXACT → APPROXIMATE, side gap
> 2.539% > 2%; D-21: rules v2026-12-03.3 require proven walk
> completeness and demonstrated deposit detection — no current
> measurement carries those attestations). The §6 table classified
> the corrected re-measurements without a record-version label; the
> reconciliation is in
> `research/signal_a/classification_reconciliation.md`. Values are
> unchanged; only labels. This report's text is preserved as
> written; the correction is recorded here and in D-22.

## 0. Bottom line

**Route C works exactly on ordinary PumpSwap/Raydium CPMM pools — and
fails exactly where it should.** Of the 10 new pools: 5 measured and
verified (4 EXACT, 1 APPROXIMATE after correction), 4 UNAVAILABLE
(LaunchLab ×2, Meteora, bonding curve), 1 measured-then-corrected from
$115,741 to ~$0. The sample produced **two new corrections that move
values**:

1. **M3 Chadmas — the ACT pattern reproduced.** The CoinGecko boundary
   is NOT the on-chain-last trade ≤ T: two later trades share its
   second (slot 476066353, tx indices 161/169 vs boundary 93).
   Corrected L(T) = **$32,070.13** (was $32,289.84, −$219.71, −0.68%).
   The balance deltas are dust (~$0.003); the move is repricing — the
   token fell 1.31% between tx 93 and tx 169 in the same second.
   VERIFIED by the last trade's post-balances matching the corrected
   balances exactly.
2. **I5 ABR-duplicate — the first pool where Route C is catastrophically
   wrong.** The boundary trade is 86,187 s (~24 h) stale, and an LP
   **remove of $115,435 lands 2 s after it**, emptying the pool
   completely. Corrected L(T) = **$0.00028 ≈ $0** (was $115,741.13,
   −100.00%). VERIFIED by the remove transaction's own post-balances
   (SOL 0.000000887, token 0.000037) plus a 100-tx systematic sample
   (98 zero-delta, 2 failed, 0 trade, 0 LP) and an exhaustive 16,695-signature
   walk. This is the case the accuracy investigation warned about: a
   stale boundary plus an intervening LP event.

**The five original pools' corrected values do NOT move.** They were not
re-measured (per the assignment); nothing in this track contradicts
them. ACT $749,581 / JOB $131,860 / ABR $3,802,283 / GROKTIMUS $84,454 /
Pnut $93,302 stand.

**Multi-hop:** no new PumpSwap/Raydium boundary trade triggers the
narrow detector (two Raydium-authority WSOL balances). But L1/L2
boundary trades ARE Jupiter multi-hop routes (SharedAccountsRoute,
LaunchLab + Whirlpool legs) — QUEUED FOR RE-MEASUREMENT after track (a)'s
vault-by-address fix (see §6). The narrow detector does not fire for
LaunchLab routes because their vaults are owned by the LaunchLab
authority `WLHv2UAZm6z4`, not the Raydium AMM authority.

**Bonding curves break the two-sided valuation.** L1/L2/I4 manual
valuations have side gaps of 59–94% — not measurement error but the
shape of a bonding curve (huge token supply, little SOL). The token
side valued at the marginal price is not realisable liquidity. Route C's
side-gap quality check assumes CPMM-like balance; bonding-curve
liquidity needs a methodology decision (founder / track (a)/(c)), not a
code tweak.

**Recomputation:** `scripts/validate_route_c_sample.py` recomputes every
number below from the saved evidence (offline, no network):
**71 checks passed, 0 failed.**

## 1. Sample design

Reuse the 5 original pools from `evidence/route_c_accuracy_20261202/`
(NOT re-measured) and add 10 new pools from
`research/feasibility/sample.json`. T = `pool_created_at` + 24 h for
every pool. `pool_created_at` was verified against the CoinGecko pool
endpoint for all 15 pools — all matched `sample.json` exactly (15 calls).
Design record: `evidence/route_c_validation_20261203/SAMPLE.json`.

| Criterion | Yield |
|---|---|
| Raydium AMM v4 pools | COVERED by originals only (ACT, Pnut). No new Raydium AMM v4 pool exists in `sample.json`; none added. |
| PumpSwap pools | COVERED: 3 originals + 6 new (CLAUDIA, CATE, ANSEM, Chadmas, KarenBench, ABR-duplicate). |
| Different pool ages | COVERED: 2024 (ACT, Pnut, ACT-Meteora), mid-2026 (CATE Jul, ANSEM Jun), Oct–Dec 2026 (rest). |
| Different liquidity sizes | COVERED: ~$32k (Chadmas) to ~$3.8M (ABR). |
| Pools with multi-hop transactions | COVERED (two senses, §6): narrow detector — none of the 10 new boundaries triggers it; Jupiter multi-hop — L1 + L2 (QUEUED). |
| Pools with LP deposits/withdrawals | PARTLY COVERED: I5 has a VERIFIED LP remove in (boundary, T]. NO in-window LP deposit was found in any pool; deposits remain uncovered in-window. `liquidity_events` lists later deposits/removes for A1/A2/A3 (all weeks–months after T). |
| Pools with no observed LP events | COVERED: A1, A2, A3, M3, M4 + all 5 originals (vault-walk verified). |
| Pools with unusual price movements | COVERED: Pnut −14% token in 49 s (original); M3 −1.31% token within one second + 4.09% side gap; A1 2.54% side gap; I5 −100% via LP remove. |
| Relevant Raydium pool variants | COVERED as variants, all UNAVAILABLE via Route C code: Raydium LaunchLab bonding curves (L1, L2), Meteora USDC-quote pool (X1), pump-fun bonding curve (I4). Manual raw-tx analysis for L1/L2/I4; X1 has no boundary trade (CoinGecko 400). |

## 2. Per-pool table

Values are L(T) unless noted. "Val. unc." = half the side gap (the
valuation uncertainty from §7 of the accuracy investigation).

| ID | Pool | DEX | T | Measured | Corrected / manual | Class | Boundary before T | Side gap | In-window vault txs (walk) |
|---|---|---|---|---|---|---|---|---|---|
| O1 | ACT | raydium | 2024-10-20T11:36:39Z | $744,056 (recorded) | **$749,581** | APPROXIMATE | 0 s (corrected) | 0.040% | 23 trades, 0 LP (track C) |
| O2 | Pnut | raydium | 2024-11-01T15:06:47Z | $100,496 (recorded) | **$93,302** | EXACT | 0 s (corrected) | 0.118% | 62 trades, 0 LP (track C) |
| O3 | JOB | pumpswap | 2026-10-28T19:13:28Z | $131,333 (recorded) | **$131,860** | EXACT | 0 s (corrected) | 1.450% | 2 trades, 0 LP (track C) |
| O4 | ABR | pumpswap | 2026-11-30T17:24:56Z | $3,804,022 (recorded) | **$3,802,283** | EXACT | 17 s (corrected) | 0.131% | 2 trades, 0 LP (track C) |
| O5 | GROKTIMUS | pumpswap | 2026-11-30T22:22:07Z | $84,529 (recorded) | **$84,454** | EXACT | 0 s (corrected) | 1.595% | 18 trades, 0 LP (track C) |
| V01 | CLAUDIA | pumpswap | 2026-10-08T01:44:30Z | **$65,865.05** | — | EXACT | 39 s | 2.539% | 167 fetched (exhaustive): 0 trade, 0 LP, 130 zero, 37 failed |
| V02 | CATE | pumpswap | 2026-07-27T16:32:43Z | **$325,756.07** | — | EXACT | 0 s | 0.393% | 0 |
| V03 | ANSEM | pumpswap | 2026-06-17T21:05:48Z | **$35,446.26** | — | EXACT | 79 s | 0.041% | 0 |
| V04 | Chadmas | pumpswap | 2026-12-01T06:34:25Z | $32,289.84 | **$32,070.13** | APPROXIMATE | 0 s | 4.086% → 3.43% | 0 in-window; 2 same-second trades |
| V05 | KarenBench | pumpswap | 2026-11-29T22:37:04Z | **$175,011.88** | — | EXACT | 0 s | 0.808% | 0 |
| V06 | ABR-duplicate | pumpswap | 2026-12-02T03:56:28Z | $115,741.13 | **$0.00028** | APPROXIMATE | 86,187 s | 0.384% | 16,695 (walk exhaustive); 1 LP remove |
| V07 | OTIME | raydium-launchlab | 2026-11-25T16:08:10Z | — (find_vaults: 0/0) | manual $2,109.65 * | UNAVAILABLE | ~18.7 h (boundary trade) | 88.38% * | walk not possible (no vaults) |
| V08 | FOMOGUY | raydium-launchlab | 2026-12-02T22:25:18Z | — (find_vaults: 0/0) | manual $14,600.23 * | UNAVAILABLE | ~4.4 h (boundary trade) | 93.61% * | walk not possible (no vaults) |
| V09 | ACT/USDC | meteora | 2024-11-22T13:48:00Z | — (CoinGecko 400) | — | UNAVAILABLE | — (no boundary) | — | not possible (no boundary) |
| V10 | KarenBench curve | pump-fun | 2026-11-29T22:37:04Z | — (find_vaults: 0 SOL / 1 token) | manual $7,610.10 * | UNAVAILABLE | 24 h (boundary = creation trade) | 58.87% * | walk not possible (no WSOL vault) |

\* Manual values are **boundary-time** values (at the boundary trade,
hours before T), not L(T) — and vault identity is INFERRED by
delta-matching (§5), not proven. They are estimates for the queue, not
measurements.

## 3. The eight exactness questions, per pool

Answered from the vault walks (direct on-chain evidence) wherever the
code produced vaults; carried forward from the accuracy investigation
for the originals; unanswerable where Route C refused the pool.

**(1) Does the boundary trade occur at or before T?** VERIFIED for all
11 measured pools (boundary `block_timestamp` ≤ T in every case; 0 s
for A2/M3/M4 and the four corrected originals). V07/V08/V10 boundaries
are also ≤ T but hours stale. V09 has no boundary trade at all.

**(2) Are there vault-affecting transactions between the boundary trade
and T?** VERIFIED by the vault walk for A1 (167/167 fetched, exhaustive),
A2/A3/M4 (0 in-window txs), M3 (0 in-window + 2 same-second, §4), I5
(16,695 sigs, targeted classification, §4), and the 5 originals
(track C). Only I5 has a balance-changing in-window tx — the LP remove.
Everything else in-window is failed transactions or zero-delta reads.

**(3) Can LP deposits and withdrawals be detected?** VERIFIED for
withdrawals: I5's remove is detected twice over — CoinGecko
`liquidity_events` (1 event, $115,435 at 04:00:03Z) AND the vault walk
(LP-shaped tx, −779.94 SOL / −10,095.47 token at the same second).
Deposits: NO in-window deposit exists in this sample to detect, so
deposit detection in-window is UNVERIFIED (not disproven — the
classifier would flag same-sign positive deltas the same way; the
`liquidity_events` endpoint does list deposits for A1/A2/A3, all after
T). `liquidity_events` alone cannot answer (2): Raydium 400, LaunchLab /
pump-fun / Meteora 400, PumpSwap sparse with no time window — its
silence is never evidence of absence. The walk is the evidence.

**(4) Can other vault balance changes be detected?** VERIFIED: every
successful in-window tx was classified by vault-address pre/post
deltas (trade / LP-like / zero / other). Trade-shaped txs are the only
balance-changing kind found besides I5's remove. Zero-delta reads (A1:
130) and failed txs (A1: 37) are distinguished from balance changes,
not conflated with them.

**(5) Are transaction ordering and timestamp boundaries handled
correctly?** Mostly VERIFIED, with one reproduced failure (M3, §4).
The same-second check is the key addition over track C: for each pool
the walk's signatures at the boundary second (which are on-chain NEWER
than the boundary, because `until` is exclusive) were classified too.
A1: 12 same-second txs, 0 trade-shaped. A2/A3/M4: 0. M3: 2 trade-shaped
— the boundary is not on-chain-last. Ordering evidence is
`transactionIndex` from `getSignaturesForAddress` (M3: boundary 93 →
161 → 169 in slot 476066353). **Walk-completeness semantics (VERIFIED
live 3 Dec 2026):** `until` is EXCLUSIVE — the boundary signature
never appears in the page — so completeness is proven by page size +
blockTime (a short page exhausts the range), not by seeing the boundary.
For I5 this was verified with an extra page per vault after the run
(0 further sigs).

**(6) Are token decimals applied correctly?** VERIFIED for all 10 new
pools and the 5 originals' recorded values: `raw_amount / 10**decimals
== ui_amount` exactly for both vaults (validate script), and the mint
account's decimals byte (offset 44, independent RPC `getAccountInfo`)
agrees with the token vault decimals (6 for all 10 new tokens; SOL 9).
One oddity, immaterial: I4's mint account data is 418 bytes, not the
usual 82 — the decimals byte still reads 6 and the vault decimals agree.

**(7) Is the USD valuation independently defensible?** VERIFIED with
bounds for the 6 measured new pools; see §7. The anchor check (first
trade after T) shows token prices move fast around T (A2 −8.05% in
~4.5 min, A3 +8.02% in ~4 min), which is why the boundary trade's OWN
prices must be used — and why a stale boundary is dangerous (I5).
Side gaps: A3 0.04% / A2 0.39% / I5 0.38% / M4 0.81% / A1 2.54% /
M3 4.09% (3.43% corrected). The corrected originals' USD totals cannot
be re-derived offline — the corrected boundary trades' prices were
never saved (evidence gap, §8).

**(8) Are CoinGecko trade records sufficiently complete for the selected
boundary?** VERIFIED for 10 of 11 measured pools: every trade-shaped
in-window tx found by the walk has a CoinGecko counterpart (in-window
CoinGecko trade count is 0 for all new pools, matching the walks), and
no trade-shaped vault tx lacks a CoinGecko record. M3 is the exception
in the other direction: the 2 later same-second trades ARE in
CoinGecko's records (found on page 5 of the minute window) — CoinGecko
has them, the boundary SELECTION picked the earlier one. X1 is the
completeness failure: CoinGecko `trades/range` returns 400 for the
Meteora pool, so no boundary exists at all.

## 4. The two corrections

### 4.1 M3 Chadmas — same-second ordering (APPROXIMATE, corrected $32,070.13)

- Measured (Route C as-is): $32,289.84, boundary
  `5CdTi3YqU8LB…` at 06:34:25Z = T exactly, side gap 4.086%.
- Walk: 0 txs with `blockTime` in (boundary, T], but **2 txs at the
  boundary second**, both trade-shaped, both in slot 476066353:
  `3gaFc3fhK9Ev…` (txIndex 161) and `2Nvk72EnJVoc…` (txIndex 169);
  boundary is txIndex 93. On-chain order is therefore boundary → 161 →
  169: the CoinGecko-selected boundary is NOT the on-chain-last trade
  ≤ T. This is the ACT pattern (track C §3) reproduced on a new pool.
- Deltas are dust: −0.000019583 SOL / +6.725410 token each
  (−0.000039166 SOL / +13.450831 token combined, ~$0.003).
- The correction is repricing, not balances: the last trade's token
  price is $0.00021112 vs the boundary trade's $0.00021392 (−1.31%
  within the same second; SOL price identical to all digits,
  $73.1671817678167 — INFERRED: CoinGecko's SOL price is per-minute
  while the token price is per-trade). Corrected balances
  (211.641541493 SOL / 78,556,045.289085 Chadmas) equal the last
  trade's post-balances EXACTLY (VERIFIED). Corrected total
  **$32,070.13** (−$219.71, −0.68%), corrected side gap 3.43%
  (valuation uncertainty ~±1.7% — the largest in the sample after the
  bonding curves). The last trade was found on CoinGecko page 5 of the
  [06:34, 06:35) minute (dense minute, >200 trades).
- Evidence: `M3_correction.json`, `M3_walk_signatures.json`.

### 4.2 I5 ABR-duplicate — LP remove empties the pool (APPROXIMATE, corrected ~$0)

- Measured (Route C as-is): $115,741.13 (SOL 779.943254356 × $73.914 +
  token 10,095.465181 × $5.754), boundary `3zkApjCdhTvW…` at
  2026-12-01T04:00:01Z — **86,187 s (~24 h) before T**. No trades in
  (boundary, T] (CoinGecko, complete) and no trade after T for 5+ min:
  the pool is dead. `data_quality: stale_boundary`.
- CoinGecko `liquidity_events`: 1 event — a REMOVE of $115,435 at
  2026-12-01T04:00:03Z, 2 s after the boundary trade.
- Vault walk (exhaustive, VERIFIED complete by an extra page per vault
  returning 0 further sigs): **16,695 unique in-window signatures**.
  First 60 s after the boundary: 2 txs — 1 failed, and the remove
  `LQ1TSwTfM6Pm…` (slot 476023077, LP-shaped, −779.943253469 SOL /
  −10,095.465144 token). Its post-balances: SOL 0.000000887, token
  0.000037 — the pool was left with dust.
- Corrected L(T) = **$0.00028** at the boundary trade's prices
  (−$115,741.13, −100.00%). The CoinGecko remove volume ($115,435)
  and the measured total ($115,741) differ by ~$306 only because they
  are valued at different prices; the remove took everything.
- Endpoint check: the newest vault tx before T (Dec 1 14:18:31Z) has
  pre-balances SOL 0.000000887 (exact match) and token 0.000012 vs
  post-remove 0.000037 — a 25-base-unit dust difference (~$0.00007),
  immaterial but NOT exactly equal, so the endpoint check does not
  exactly confirm; it confirms to within dust. Systematic sample of
  the remaining window (100 of 16,692): 98 zero-delta, 2 failed,
  0 trade, 0 LP. No vault tx exists between Dec 1 14:18:31Z and T.
- Residual: exhaustive classification of ~16,700 sigs was infeasible;
  the correction rests on the remove tx itself (VERIFIED), the sample,
  and the endpoint check. A second balance-changing tx hiding in the
  unsampled remainder cannot be excluded by sampling alone — but any
  such tx would have to net to ~dust by 14:18:31Z, since the newest
  pre-balances equal the post-remove state to within 25 base units.
  Classification stays APPROXIMATE for this reason.
- Evidence: `I5_correction.json`, `I5_firsthour_txs.json`,
  `I5_walk_signatures.json`.

## 5. The UNAVAILABLE pools — raw-tx analysis

### V07 L1 OTIME / V08 L2 FOMOGUY (Raydium LaunchLab, Jupiter multi-hop)

- Route C fails LOUD: `find_vaults` finds 0 SOL / 0 token vaults among
  pool/authority-owned balances (the LaunchLab vaults are owned by
  `WLHv2UAZm6z4`, not the pool account or the AMM authority).
- Both boundary trades are **Jupiter `SharedAccountsRoute` multi-hop**
  transactions (top-level program `JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4`,
  inner programs LaunchLab `LanMV9sAd7wArD4vJFi2qDdfnVhFxYSUg6eADduJ3uj`
  + Orca Whirlpool `whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc`).
  Boundary volumes are dust ($0.23 / $1.24) — the last trade before a
  dead pool goes quiet (boundaries 18.7 h / 4.4 h before T; no trades
  after T for 5+ min). `liquidity_events` 400 for both.
- Vaults identified from the raw tx by **delta-matching** (INFERRED,
  needs track (a) confirmation): the WSOL/token accounts referenced by
  the LaunchLab inner instruction whose deltas equal the trade size and
  share owner `WLHv2UAZm6z4`:
  - L1: SOL vault `4wGreugvpng1…` (1.763583784 SOL, Δ −0.003392703) +
    token vault `55fAd1pMijrM…` (962,432,907.477786 OTIME, Δ +113,268.027004).
    Manual total **$2,109.65** (SOL $122.55 + token $1,987.10), side gap 88.38%.
  - L2: SOL vault `3RJGVQaraN3v…` (6.461773074 SOL, Δ −0.017280855) +
    token vault `CyXzza3ZqrT…` (996,093,991.190956 FOMOGUY, Δ +87,233.576948).
    Manual total **$14,600.23** (SOL $466.35 + token $14,133.88), side gap 93.61%.
- The largest-balance heuristic FAILS here (95.8% / 85.7% side gaps —
  it picks other pools' vaults from the Jupiter route). Only
  delta-matching + instruction-account membership identifies the right
  pair. The same owner `WLHv2UAZm6z4` owns both L1 and L2 vaults
  (INFERRED: the LaunchLab vault authority).
- These manual totals are boundary-time values, not L(T), and the
  bonding-curve caveat (§7) applies. QUEUED FOR RE-MEASUREMENT (§6).

### V10 I4 KarenBench (pump-fun bonding curve)

- Route C fails LOUD: `find_vaults` finds 0 SOL / 1 token vault. The
  token vault exists (`FvarTKmqEd2b…`, 206,900,000 KarenBench, owned by
  the curve account) but there is NO WSOL vault: a bonding curve holds
  native SOL, not WSOL, so the SOL leg never appears in
  `postTokenBalances`.
- The boundary tx IS the creation trade (block_timestamp = creation
  exactly, volume $5,998.60): buyer `ZXezTa6K1KEt…` spent 86.08 SOL;
  the curve account received 85.67 SOL (remainder ~0.41 SOL to a fee
  account); buyer received 793,100,000 tokens; curve vault holds
  206,900,000 (total 1B = supply). Program `6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`
  (Pump.fun) throughout; `liquidity_events` 400.
- Manual valuation from native SOL + token vault at the boundary
  trade's prices: SOL 85.665847311 × $70.567 = $6,045.21; token
  206,900,000 × $0.0000075635 = $1,564.89; total **$7,610.10**, side gap
  58.87%. Boundary-time value, not L(T) (24 h stale). QUEUED (§6) —
  though re-measurement needs a bonding-curve method, not just the
  vault fix.

### V09 X1 ACT/USDC (Meteora, USDC quote)

- UNAVAILABLE at the first step: CoinGecko `trades/range` returns
  HTTP 400 for this pool (and `liquidity_events` 400 too); `get_pool`
  returns 200. No boundary trade can be selected, so no raw tx exists
  to analyse. The pool is ACT quoted in USDC (`EPjFWdd5Aufq`), not SOL
  — Route C is SOL-quote-only by design (`find_vaults` looks for a WSOL
  vault), so even a working boundary would need a different valuation
  path. No GeckoTerminal fallback was used: its trades endpoint serves
  recent trades only and cannot reach a Nov 2024 boundary.
- Evidence: `X1_routec_failure.json`, `X1_investigation.json`.

## 6. Queued for re-measurement (after track (a)'s fix lands)

| Pool | Why queued | Raw-tx analysis attached |
|---|---|---|
| L1 OTIME `AJrxQgRskBFfwz4TkQQcqUNzFsJe6G1f76NvJz2uwZWP` | Jupiter multi-hop boundary + LaunchLab vaults; `find_vaults` 0/0 | `L1_boundary_raw.json`, `L1_rawtx_analysis.json` (vaults delta-matched: SOL `4wGreugvpng1…`, token `55fAd1pMijrM…`) |
| L2 FOMOGUY `5MgC5q1wPQQqNkf4ms7nZCjvgK5dC3MaifB1tN6Uvy5a` | Jupiter multi-hop boundary + LaunchLab vaults; `find_vaults` 0/0 | `L2_boundary_raw.json`, `L2_rawtx_analysis.json` (vaults delta-matched: SOL `3RJGVQaraN3v…`, token `CyXzza3ZqrT…`) |
| I4 KarenBench curve `HgqBvdmsoZfMEAwK2NQeK92p9QLLnf6qLgF8pu83BdpM` | No WSOL vault (native-SOL bonding curve); `find_vaults` 0 SOL / 1 token | `I4_boundary_raw.json`, `I4_rawtx_analysis.json` (SOL leg: curve native balance 85.665847311; token vault `FvarTKmqEd2b…`) |

X1 is NOT queued for re-measurement under the current method: its
blocker is CoinGecko coverage (400), not vault discovery, and it is a
USDC-quote pool outside Route C's SOL-quote design. It needs a
different data source / valuation path (founder decision), not the
track (a) fix. The original ACT multi-hop in-window case (track C §4,
tx `5foM9iCjg4…`) remains the reference case for the two-AMM-v4
multi-hop failure mode; no new pool reproduced that narrow mode.

## 7. Measurement accuracy and uncertainty findings

- **Exactness rate on CPMM pools:** 8 of 9 measured CPMM pools are
  EXACT up to valuation uncertainty (4 originals + A1/A2/A3/M4); M3
  and ACT are APPROXIMATE with bounded errors (M3 −0.68% repricing,
  ACT ±~$10 on $749,581); I5 is APPROXIMATE only because its corrected
  value rests on targeted rather than exhaustive classification — the
  value itself (~$0) is not in doubt.
- **Valuation uncertainty is the binding error, not balances.** Vault
  balances are exact on-chain states (decimals verified, vaults
  re-identified from saved raw txs). The USD total carries ~half the
  side gap: A3 ±0.02%, A2 ±0.20%, M4 ±0.40%, A1 ±1.27%, M3 ±1.7%
  (corrected). A1's 2.54% side gap is the largest among ordinary CPMM
  pools — no cause found in the evidence (boundary prices are the
  trade's own; the anchor 4 min later shows the token −3.34%, so the
  pool was moving fast). INFERRED: wide side gaps track fast-moving
  / thin pools; what would confirm it is a second price source at T.
- **Sub-second ordering is a real, recurring error source, not an
  ACT one-off.** M3 reproduces it (2 later trades, same second). The
  bound is always the last trade's size — here dust in balances but
  −0.68% in price. Selecting the boundary by on-chain order (slot +
  transaction index) instead of CoinGecko page order would remove it.
- **Stale boundaries are the catastrophic mode.** I5 shows a 24 h
  stale boundary producing a 6-figure error. `data_quality:
  stale_boundary` (>300 s) must be treated as "do not use without a
  walk", not as a quality flag to note and proceed. The walk is what
  saves it — and the walk is only feasible because the vaults are known.
- **Bonding curves need their own method.** L1/L2/I4 side gaps
  (88% / 94% / 59%) are structural: the token side at the marginal
  price dwarfs the SOL side. Summing both sides as "liquidity"
  overstates exitable liquidity for a curve. This is a methodology
  decision (founder / track (a)/(c)), not a measurement defect — the
  vaults and prices are correct; the aggregation is what needs defining.
- **Public-RPC reliability is the operational bottleneck.** Walk
  attempts failed repeatedly with `IncompleteRead` AFTER all 6 client
  retries (A2 needed 3 walk attempts; A1/M3/M4/I5 similar). Walk-level
  retries (3 attempts + 30 s sleeps) fixed every case in this track,
  but a cohort-scale run cannot rely on per-pool babysitting: the
  retry/checkpoint design needs to assume burst failures as normal.
  One RPC semantic was pinned down (VERIFIED): `getSignaturesForAddress`
  `until` is EXCLUSIVE — completeness must be proven by page size +
  blockTime, not by seeing the boundary signature.
- **No multi-hop boundary among ordinary pools.** All 6 measured new
  boundaries are single-hop (0 authority-owned WSOL balances), and
  the 5 originals' corrected boundaries are too. The multi-hop
  failure mode is real (ACT in-window, L1/L2 boundaries) but its
  frequency at the boundary specifically is UNKNOWN from this sample
  — 0 of 11 measured boundaries, 2 of 2 LaunchLab boundaries.

## 8. Remaining limitations and evidence gaps

1. **Boundary trade prices are not saved as raw evidence.** Neither
   the originals' corrected boundaries nor the 10 new pools' boundaries
   have their `price_from/to_in_usd` in any saved file — only the
   derived `sol_usd`/`token_usd`. The validate script verifies all
   arithmetic from the saved values, but the prices themselves cannot
   be re-derived offline. The anchor comparison is the available
   independent price check. Fix for future runs: save the boundary
   `Trade` object (prices, amounts, `from`/`to`) alongside the result.
2. **I5 is targeted, not exhaustive.** 103 of 16,695 in-window txs
   classified (first 60 s + newest + 100-sample). The correction is
   VERIFIED at the remove tx and bounded by the endpoint check, but a
   second balance-changing tx in the unsampled remainder is excluded
   only by the endpoint argument (§4.2), not by direct classification.
3. **No in-window LP deposit was found.** Deposit detection in-window
   is UNVERIFIED (the classifier handles it symmetrically to removes,
   but no case exercised it).
4. **L1/L2/I4 vault identity is INFERRED** (delta-matching + shared
   owner + instruction-account membership), not proven by pool-account
   decode. Their manual totals are estimates, and re-measurement must
   confirm the vaults through track (a)'s method.
5. **X1 has no path under the current method** (CoinGecko 400 +
   USDC quote). Needs a founder decision on a different source/method.
6. **CoinGecko trade completeness beyond the boundary window was not
   re-tested** (the survey's page-count findings stand; this track
   checked only the boundary minute + anchor window per pool).
7. **The corrected five-pool USD totals still rest on track C's live
   run**, not on saved evidence (same gap as item 1, for the originals).
   Nothing here moves them, but nothing here re-proves them either.

## 9. CoinGecko usage

`/key` before this track: **4,012 used / 500,000** (3 Dec 2026; the
4,012 reading itself is included in the count). `/key` after:
**4,205 used / 495,795 remaining**. Net **+193 calls**, of which 2 are
the `/key` reads themselves — **191 measurement/probe calls** for 10
new pools (pool-creation checks 15, measurements ~10, anchors 10,
`liquidity_events` 10, boundary-window checks ~10, M3 correction 15 —
the last inflated by ~10 calls from two script bugs on my side, fixed
in-script with no evidence impact). $0 spent.

## 10. Files (this track — owned files only)

- `research/signal_a/expanded_validation.md` — this report.
- `scripts/validate_route_c_sample.py` — offline recomputation;
  run: `.venv/bin/python scripts/validate_route_c_sample.py`
  → **71 passed, 0 failed**.
- `evidence/route_c_validation_20261203/` — write-once evidence:
  `SAMPLE.json` (design + 15-pool table + queue),
  `<CODE>_routec.json` (6 measured), `<CODE>_routec_failure.json` (4),
  `<CODE>_investigation.json` (10), `<CODE>_inwindow_txs.json`
  (A1 exhaustive 167 txs, others as fetched; the fetch-resume `.jsonl`
  logs were merged into the `.json` files and removed before commit as
  redundant copies — the merged `.json` is authoritative; the I5
  investigation's 16,695-entry inline signature list was likewise
  replaced by a pointer to `I5_walk_signatures.json`, which holds the
  same signatures per vault),
  `<CODE>_walk_signatures.json` (full walk pages),
  `M3_correction.json`, `I5_correction.json`,
  `I5_firsthour_txs.json`, `<CODE>_boundary_raw.json` (L1/L2/I4),
  `<CODE>_rawtx_analysis.json` (L1/L2/I4, incl. second-pass +
  delta-matched manual valuations), `_pool_created_at.json`.
- Probe scripts (`driver.py`, `walk2.py`, `fetch_rest.py`,
  `correct_m3.py`, `correct_i5.py`, `rawtx.py`, `rawtx2.py`) are scratch
  in `/tmp/validate_track_b/` and are NOT committed; their outputs are
  the evidence files above.
- NOT changed: `src/` (read-only; `scripts/route_c_measure.py` run
  as-is), `docs/`, `research/PROVENANCE.md`, the frozen manifest, the
  research workspace, any Scout file. No push (coordinator pushes).

## 11. What would change the verdicts

- A second price source at T (independent of the boundary trade)
  would upgrade the valuation claim from "defensible with bounded
  uncertainty" to "cross-checked" — most valuable for A1 (2.54% gap)
  and M3 (3.43% corrected gap).
- Track (a)'s vault-by-address fix + re-measurement of L1/L2 (and a
  bonding-curve method for I4) would close the UNAVAILABLE set.
- An in-window LP deposit case would close the deposit-detection gap.
- Saving the boundary `Trade` object with every future measurement
  would close evidence gap 1 and make corrected totals
  independently reproducible offline.
