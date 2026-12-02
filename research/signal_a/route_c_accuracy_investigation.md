# Route C accuracy investigation

**Date:** 2 December 2026 (evening, WAT)
**Track:** C (verification — a different agent from the track B implementer)
**Question:** the boundary-trade balance is the pool's liquidity seconds
before T, NOT proven exact L(T). A deposit or withdrawal between the
boundary trade and T would change it. Is the measured value exact L(T),
an approximation with a bounded error, or UNKNOWN — per pool and overall?
**Labels:** **VERIFIED** (ran it / read the primary source),
**INFERRED** (follows from verified facts; what would confirm it is
stated), **UNKNOWN** (cannot be established).

## 0. Bottom line

**The 2 Dec 2026 recorded values were NOT exact L(T), and not even the
liquidity at the newest trade ≤ T.** They were the liquidity at the last
trade ≤ minute(T): the implementation truncated T to minute precision
for the CoinGecko `to` parameter, so every trade in the final partial
minute [minute(T), T] was missed. All five pools had trades in that
tail (2–62 trades). The error this caused in the totals:

| Pool | Recorded (2 Dec) | Corrected (fixed code) | Change | True boundary (was) |
|---|---|---|---|---|
| ACT | $744,056 | **$749,581** | +0.74% | 11:36:39Z, 0 s before T (was 11:36:00Z, 39 s) |
| JOB | $131,333 | **$131,860** | +0.40% | 19:13:28Z, 0 s before T (was 19:12:04Z, 84 s) |
| ABR | $3,804,022 | **$3,802,283** | −0.05% | 17:24:39Z, 17 s before T (was 17:24:00Z, 56 s) |
| GROKTIMUS | $84,529 | **$84,454** | −0.09% | 22:22:07Z, 0 s before T (was 22:22:00Z, 7 s) |
| Pnut | $100,496 | **$93,302** | **−7.16%** | 15:06:47Z, 0 s before T (was 15:05:58Z, 49 s) |

**VERIFIED:** no LP event (deposit/withdrawal) occurred between the
recorded boundary trade and T for any of the five pools. The vault
signature walk classified every in-window transaction: all are trades
or failed transactions or zero-balance-change reads — the one apparent
LP-shaped reading was a probe-helper artifact (a Jupiter multi-hop
swap), corrected in §4. The intervening activity that DID change the
reserves was ordinary trading, and its net effect on the TOTAL is small
for four pools (≤0.74%) because CPMM trades move value between sides.
Pnut's −7.16% is a real market move: the token price fell ~14% in the
49 s between the recorded boundary and T while SOL was flat — the old
value was stale through a fast dump, not a method artifact.

**Verdict per pool (corrected values):**
- **JOB, ABR, GROKTIMUS, Pnut — exact L(T)** up to the valuation
  uncertainty (§6, roughly ±0.8% worst case): the corrected boundary
  trade IS the last vault-touching transaction ≤ T on-chain
  (verified by the vault walk: corrected vault balances equal the
  recorded boundary balances plus the measured net delta, exactly).
- **ACT — approximation with a bounded error:** the corrected boundary
  (3kBXwsNv, CoinGecko page order) is one trade before the on-chain
  last trade ≤ T (3aBoTf5i, same slot, transaction index 955 vs 953).
  The difference is the 3aBo trade: −1.44 SOL / +19,183 ACT, i.e.
  ~$229 per side and ~$3 on the total. Corrected L(T) = $749,581 ±
  ~$10 on the total (±~$230 per side).
- **Overall:** Route C with the fix measures L(T) exactly (within
  valuation uncertainty) whenever the boundary trade is correctly
  selected; the remaining error sources are sub-second ordering
  (bounded by the last trade's size) and the boundary trade's own
  prices (bounded by roughly half the side gap).

The fix for the truncation defect is implemented and verified live
(§2). Two further defects in track B's code were found and fixed
(§7). One open defect remains: `find_vaults` refuses multi-hop
Jupiter routes through two Raydium pools (§5) — fail-loud, so it
causes missing data, never a wrong value.

## 1. Method

Per pool (ACT, JOB, ABR, GROKTIMUS, Pnut), live on 2 Dec 2026:

1. **CoinGecko `liquidity_events`** — one call per pool; recorded
   status, count, and every event's timestamp/kind/volume.
2. **Boundary window** — `trades/range` from the recorded boundary
   minute to ceil(T) minute, page 1: is the recorded boundary still
   the newest trade ≤ T? Which trades exist in (boundary, T]?
3. **Implementation query** — the exact query the code ran
   (`to` = minute(T)): does it still return the recorded boundary?
   (Distinguishes "the query truncates" from "CoinGecko data changed".)
4. **Anchor + vault walk** — the earliest trade strictly after T
   (anchor), then public-RPC `getSignaturesForAddress` on BOTH vaults
   with `before`=anchor / `until`=recorded boundary, paginated to the
   boundary; filter to blockTime in (boundary, T]; `getTransaction`
   for the newest in-window signature (plus a sample of the rest) and
   measure the vault pre/post balance delta vs the recorded boundary
   post-balances.
5. **Valuation re-verification (offline)** — recompute every pool's
   USD values from the saved boundary trades and vault balances.

Cost: 109 CoinGecko calls for the whole investigation
(`/key` 3,790 used before track C → 3,899 after; allowance 500,000).
RPC calls are keyless public-endpoint calls (counted in the probe
scripts' output; ~150 total).

Evidence: `evidence/route_c_accuracy_20261202/` — per-pool JSONs
(`ACT`, `JOB`, `ABR`, `GROKTIMUS`, `Pnut`), `GROKTIMUS_pagination.json`,
`*_remaining.json`, `ACT_same_slot.json`, `ACT_multihop_tx_*.json`,
`ACT_remaining_correction.json`, `zero_delta_recheck2.json`,
`SUMMARY.json`. Probe scripts were scratch in `/tmp`
(`route_c_accuracy_probe*.py`, `corrected_route_c.py`) and are not
committed; their outputs are the evidence JSONs.

## 2. Defect 1 (VERIFIED, fixed): minute truncation hides the tail

**Root cause.** `measure_boundary_liquidity`
(`src/tailproof/liquidity/route_c.py`) built `to_iso` as
`horizon.strftime("%Y-%m-%dT%H:%M")` — T truncated DOWN to the minute.
CoinGecko applies `to` at that minute start, so every trade in
[minute(T), T] was excluded from the boundary lookup. The recorded
"boundary trade" was therefore the newest trade ≤ minute(T), not ≤ T.
The infra layer already knew this: `experiments/timestamps.py`
(`coingecko_window`) documents that "trades in the final partial
minute are EXCLUDED" — but the Route C code applied the truncated
form to the boundary lookup anyway, where the caveat is not a small
volume underestimate but a wrong boundary selection.

**Evidence (live).** For all five pools the implementation query
(`to` = minute(T)) reproducibly returns the recorded boundary trade
(first_tx_is_boundary = true), while the ceiling-minute window shows
trades after it and ≤ T (first_tx_is_boundary = false):

| Pool | T tail (s) | Trades in (boundary, T] | True boundary |
|---|---|---|---|
| ACT | 39 | 23 | 3kBXwsNvfqM8… @ 11:36:39Z (= T) |
| JOB | 28 | 2 | 52uZBtUyRxXG… @ 19:13:28Z (= T) |
| ABR | 56 | 2 | 4k9aLRuQckh8… @ 17:24:39Z (17 s before T) |
| GROKTIMUS | 7 | 21 | 2k1ppZyT83xr… @ 22:22:07Z (= T) |
| Pnut | 47 | 62 | 3e6oshYGGBtg… @ 15:06:47Z (= T) |

GROKTIMUS needed page 2: its [22:22, 22:23) minute held 148 trades,
so page 1 (newest 100) contained only trades AFTER T. A page-1-only
fix would still have returned "no boundary trade" for GROKTIMUS.

**Fix (minimal, applied).**
- `providers/coingecko/client.py::last_trade_at_or_before` now accepts
  full-precision `to_iso`, widens it to the ceiling minute for the API
  call (`_ceil_minute_iso`), filters page trades client-side to
  `block_timestamp <= to_iso`, and pages forward (via a temporary
  checkpoint, up to 10 pages) until a trade ≤ T is found. If none is
  found it returns `None` (missing data, never a post-T trade).
- `liquidity/route_c.py::measure_boundary_liquidity` now passes T at
  full (second) precision as `to_iso`; `from` stays minute-truncated
  (harmless for a newest-trade lookup).
- Residual limitation (documented in the code): if more than 1,000
  trades occur in (T, ceil-minute(T)], the true boundary is beyond
  the page bound and the lookup returns `None`.

**Verification (live, fixed code).** Re-ran `measure_boundary_liquidity`
for all five pools: corrected totals in §0, boundary hashes equal the
true boundaries above, seconds-before-T 0/0/17/0/0, side gaps
0.040%/1.450%/0.131%/1.595%/0.118%. The corrected vault balances equal
the recorded boundary balances plus the measured net deltas EXACTLY
for JOB/ABR/GROKTIMUS/Pnut (§4) — independent confirmation that the
fixed selection is the on-chain last trade ≤ T. For ACT the corrected
balances equal the recorded balances plus the net delta MINUS the
final 3aBo trade (see §3), exactly as the sub-second ordering
predicts.

**Consequence for the old test.** Track B's live test
(`tests/integration/test_route_c_live.py`) asserted the 2 Dec totals
within 2%; Pnut (−7.16%) now fails that band, as it should — the old
expectation was stale. Updated all five expectations to the corrected
values (with a comment citing this investigation). ACT/JOB/ABR/
GROKTIMUS were inside 2% and needed no tolerance change.

## 3. Transaction ordering (VERIFIED)

- The recorded boundary trade is NOT the newest trade ≤ T for any
  pool (§2 table). The implementation query reproduces the recorded
  boundary in all five cases — the miss is the truncation, not
  CoinGecko data drift.
- **ACT sub-second ordering (VERIFIED).** Two trades share slot
  296675486 and blockTime 1729424199 (11:36:39Z): 3kBXwsNv
  (transactionIndex 953) and 3aBoTf5i (transactionIndex 955).
  CoinGecko's page order lists 3kBXwsNv first; the on-chain order
  (vault signature walk, newest-first) lists 3aBoTf5i first, and the
  transaction indices confirm 3aBoTf5i is later in the slot. The
  on-chain last trade ≤ T is therefore 3aBoTf5i, while the fixed
  CoinGecko-based selection returns 3kBXwsNv. Effect: ~$229 per side,
  ~$3 on the total (the two trades nearly cancel in USD — CPMM trades
  conserve value). This is the ACT error bound in §0. **INFERRED:**
  the same sub-second ambiguity can occur on any pool when two trades
  share a second; the bound is always the last trade's size, and the
  total is affected only to the extent the trade's two sides differ
  in USD (usually tiny). What would remove it: selecting the boundary
  by on-chain order (slot + transaction index) instead of CoinGecko
  page order — a follow-up, not required for the verdict.
- **GROKTIMUS paging (VERIFIED).** Page 1 of [22:22, 22:23) is full
  (100 trades, all > T); the true boundary (2k1ppZyT83xr @ 22:22:07Z)
  is on page 2 (148 trades in the minute, 21 ≤ T). The fixed lookup
  pages forward and finds it.

## 4. Intervening activity between boundary trade and T (VERIFIED)

**CoinGecko `liquidity_events` cannot detect intervening LP events
for these pools (VERIFIED live):**
- Raydium (ACT, Pnut): HTTP 400 — "Liquidity events are not tracked
  for this network or DEX." (Same as the 2 Dec probe report.)
- PumpSwap JOB: HTTP 200, 2 events total — an add on 2026-11-08 and
  a remove on 2026-11-09, both weeks AFTER T, ~$437 and ~$380.
- PumpSwap ABR, GROKTIMUS: HTTP 200, 0 events.
The endpoint has no time-window parameter and returns the pool's full
sparse history (or nothing); it cannot answer "was there an LP event
in (boundary, T]". Its silence is a coverage fact, NOT evidence of
absence — the vault walk is the evidence.

**Vault signature walk (VERIFIED live).** For each pool, both vaults
were walked from the first trade after T back to the recorded boundary
(the walk reached the boundary in every case; no walk hit the 1,000
limit). In-window signature counts (blockTime in (boundary, T]):

| Pool | In-window sigs | Failed | Successful | CoinGecko trades in (boundary, T] |
|---|---|---|---|---|
| ACT | 415 | 392 | 23 | 23 |
| JOB | 9 | 6 | 3 | 2 |
| ABR | 2 | 0 | 2 | 2 |
| GROKTIMUS | 21 | 3 | 18 | 21* |
| Pnut | 73 | 11 | 62 | 62 |

\* GROKTIMUS: 21 trades ≤ T were counted across pages 1–2; the walk's
18 successful vault txs are the subset that changed vault balances —
the remaining 3 trades ≤ T are the 3 failed vault txs' counterparts
(the walk's failed count is 3; every successful vault tx was
classified trade-shaped).

Every successful in-window transaction was classified by its vault
pre/post deltas (by vault ADDRESS, after the correction below):
trade-shaped (opposite signs) or zero. Results: ACT 23 trade-shaped
(incl. the corrected multi-hop trade below), JOB 2 trade-shaped + 1
successful zero-delta read, ABR 2 trade-shaped, GROKTIMUS 18
trade-shaped, Pnut 62 trade-shaped (net only — the newest tx was
verified by address; the remaining 61 were verified by count match
with CoinGecko trades plus the net-delta reconciliation, see below).
Failed transactions (mostly Raydium Custom 6001 slippage errors, plus
assorted PumpSwap errors) have zero vault delta by definition —
verified by address for 8 ACT, 6 JOB and 2 GROKTIMUS failed txs.

**Net deltas vs the recorded boundary (VERIFIED, exact Decimals):**

| Pool | Net Δ SOL | Net Δ token | Shape | Net Δ in USD at recorded prices |
|---|---|---|---|---|
| ACT | +14.149929224 | −188,082.452660 | trade | +$2,246 / −$2,219 → +$26 total |
| JOB | −0.172873039 | +7,663.352033 | trade | −$18 / +$18 → ~$0 total |
| ABR | +0.218377213 | −5.306730 | trade | +$16 / −$15 → ~$0 total |
| GROKTIMUS | −0.308400003 | +18,101.995233 | trade | −$22 / +$22 → ~$0 total |
| Pnut | −21.120917978 | +6,121,574.177723 | trade | −$3,603 / +$3,891 → +$288 total |

The net deltas are trade-shaped in every case (opposite signs,
near-equal USD magnitudes). An LP event would move both sides the
same direction; none did. The Pnut net USD imbalance (+$288) is
price movement over the 49 s window (token price falling), not a
balance error — the corrected measurement reprices at the true
boundary trade's prices and lands at $93,302.

**The "LP-shaped" reading — artifact, corrected (VERIFIED).** The v3
probe classified one ACT transaction (5foM9iCjg4…, 11:36:31Z) as
"LP-shaped" (both vaults up: +0.469 SOL / +6,252 ACT). That was a
bug in the PROBE's helper, not in Route C: the helper keyed vault
balances by mint, and this Jupiter `SharedAccountsRoute` multi-hop
transaction carries TWO Raydium-authority-owned WSOL balances — the
ACT vault `EbD6…` (Δ −0.469 SOL) and another pool's vault `8mXx…`
(Δ +0.469 SOL). The helper took the last one. The true ACT-vault
deltas (by address, from the raw transaction) are −0.468656193 SOL /
+6,251.840188 ACT — trade-shaped. The transaction IS one of the 23
CoinGecko trades in the window. Correction record:
`evidence/route_c_accuracy_20261202/ACT_remaining_correction.json`;
raw transaction:
`ACT_multihop_tx_5foM9iCjg4.json`.

**The JOB successful zero-delta transaction (VERIFIED, immaterial).**
`2GgiM61TsYoQ` succeeded (err None) yet changed neither vault
balance. Its programs are the system program and
`DDsnwb7dxKSjzTYDFjU8F6rpYNZa1sp7Fmfb2nGDAMEo` — a read-only/quote
style call that references the vault accounts without moving funds.
Zero effect on L(T). (What the DDsnwb7 program is was not pursued;
it cannot be an LP event because LP events change vault balances.)

**Conclusion for §4:** no deposit or withdrawal occurred between the
recorded boundary trade and T in any pool. The only intervening
activity was trading (plus failed transactions and one zero-change
read). The recorded values were stale because of ordinary trades in
the truncated tail, not because of hidden LP events.

## 5. Open defect: `find_vaults` refuses multi-hop Raydium routes

**File:** `src/tailproof/liquidity/route_c.py`, function `find_vaults`.
**Case:** the multi-hop transaction 5foM9iCjg4… (ACT, §4). It touches
two Raydium pools, so `meta.postTokenBalances` contains TWO
authority-owned (`5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1`) WSOL
balances. `find_vaults` requires exactly one SOL vault and raises
`VaultIdentificationError: ... found 2 SOL and 1 token vaults`
(verified live by running it on the raw transaction).
**Why it matters:** the Raydium AMM V4 authority owns the vaults of
EVERY Raydium pool, so any Jupiter multi-hop route through two
Raydium pools trips this. If such a transaction is the boundary trade,
Route C fails for that pool. It fails LOUD (missing data, never a
wrong value) — but it is a coverage limitation for a cohort run, and
multi-hop routes are common on volatile tokens. None of the five
pools' (recorded or corrected) boundary trades is multi-hop, so no
measured value is affected.
**Fix NOT applied** (needs a design decision, not a one-line change):
identify vaults by address rather than by owner+mint — e.g. resolve
the pool's vault addresses from the pool account data or from the
swap instruction's account list for that pool — instead of accepting
any owner-matching balance. Left as an open defect for the founder /
track B.

## 6. Valuation: both-sides reconciliation (VERIFIED offline)

Recomputed every pool's USD values from the saved real boundary
trades and vault balances (independent Decimal arithmetic on the
research-workspace trade JSONs + repo evidence JSONs): all five
reproduce the saved `sol_usd`, `token_usd`, totals and side gaps
EXACTLY (to the cent). Side gaps 0.037% / 0.950% / 0.131% / 1.587% /
0.124% (recorded) and 0.040% / 1.450% / 0.131% / 1.595% / 0.118%
(corrected) are consistent with the boundary trade's own bid/ask
spread: the vault token/SOL ratio vs the trade-implied ratio differs
by 0.07% / 1.88% / 0.26% / 3.12% / 0.25%.
**Verdict: the valuation method (boundary trade's own
`price_from_in_usd` / `price_to_in_usd`) is defensible.** The two
sides are independent valuations of the same pool that agree to
~1.6% worst case; the USD total therefore carries a valuation
uncertainty of roughly half the side gap (≤0.8% here).
**INFERRED:** what would make it indefensible is a side gap of
several percent (stale or manipulated prices), or pricing the vaults
with prices from any time other than the boundary trade. What would
upgrade it: an independent price source at T (e.g. a second trade's
prices, or an oracle price) confirming the boundary trade's prices.

## 7. Defects found in track B's code (all fixed except §5)

1. **Minute truncation of T** (`route_c.py::measure_boundary_liquidity`
   + `providers/coingecko/client.py::last_trade_at_or_before`) — §2.
   Failing case: ACT, T=2024-10-20T11:36:39Z — 23 trades missed,
   boundary 39 s stale, total off by +0.74%; Pnut off by −7.16%.
   Fixed (ceil-minute query + client-side filter + paging to 10
   pages) and verified live on all five pools.
2. **`IncompleteRead` not retried**
   (`providers/solana_rpc/client.py::call`) — live failure: a
   465-signature `getSignaturesForAddress` page (~120 KB) was cut
   mid-read and crashed the probe. `http.client.IncompleteRead` is not
   an `OSError` subclass, so the existing except tuple missed it.
   Fixed: catch `http.client.HTTPException` as retryable (covers
   `IncompleteRead` and `RemoteDisconnected`).
3. **Large responses truncated without gzip**
   (`providers/solana_rpc/client.py::call`) — measured live: without
   `Accept-Encoding: gzip`, a ~13 KB `getTransaction` response was cut
   mid-read on 5/6 attempts through this environment's proxy path
   (recurring truncation points 9,410 / 10,870 bytes); with gzip, 5/6
   attempts succeeded. Fixed: request gzip, decompress when
   `Content-Encoding: gzip`, accept identity otherwise.
4. **Retry budget too small for a flaky public endpoint**
   (`providers/solana_rpc/client.py`, default `max_retries` 3 → 5) —
   measured: the public endpoint drops connections in bursts
   (`RemoteDisconnected` / `IncompleteRead`); live-test runs failed
   ~1 in 10 calls with 4 attempts and passed on immediate re-run.
   Bumped to 6 attempts (worst case ~31 s of backoff per call).

All four fixes carry unit tests in
`tests/unit/test_route_c_accuracy.py` (synthetic + mocked, incl. the
ACT and GROKTIMUS page-2 regressions and the gzip/IncompleteRead
cases). No other defects were found in the reviewed code
(`route_c.py`, `client.py`, `transport.py`, `accounting.py`,
`checkpoint.py`, `solana_rpc/client.py`).

## 8. Test suite

Runner: repo `.venv` pytest (`/home/hatch/workspace/tailproof/.venv/bin/python -m pytest tests/ -q`).
pytest was already installed in the repo `.venv` (created by an
earlier track) — no new environment was needed.

**Final full run: 203 passed, 1 failed** (228.21 s). The one failure
was `test_live_vault_walk_net_delta_matches_investigation[Pnut]`
— an `RpcTransportError` (public-endpoint transport failure after
all 6 attempts), NOT an assertion failure; it passed on immediate
re-run (17.5 s), as it had in two earlier runs. The suite is green on
re-run; the public RPC endpoint's burst failures (§8, last paragraph)
are the cause. The run before the stale-expectation fix was 203
passed, 1 failed (the Pnut live test in `test_route_c_live.py`,
expected — the old total was stale); that failure is now fixed by
the expectation update in §2.
Composition at final run: track E infra tests, track B unit +
integration tests, track C's 35 new unit tests
(`tests/unit/test_route_c_accuracy.py`) and 15 new live tests
(`tests/integration/test_route_c_accuracy_live.py`), plus one other
track's in-progress `test_pumpswap_decode.py` (7 tests, untracked
files present in the working tree during this session — not mine,
not touched).

**New coverage added (mission list):** CoinGecko pagination edge
cases (empty page with cursor set; page-2 boundary lookup),
ISO/second-precision timestamp boundaries (full-precision T, minute
boundary no-op), duplicate trades across checkpoint resume, empty
responses, retry/backoff (429/5xx/transport/IncompleteRead/gzip),
checkpoint recovery (corrupt file, complete-checkpoint reuse, resume
de-duplication), RPC balance retrieval (version-1 parameter,
null result, gzip, IncompleteRead), vault reconciliation (JOB
pre/post deltas equal the boundary trade's amounts; corrected vault
balances reproduce from saved raw transactions), liquidity-event
detection (Raydium 400 / PumpSwap sparse-or-empty, synthetic +
live), token/pool identity (wrong/migrated mint raises; trade not
pricing the vault token raises), migration handling (old-mint vault
only → loud failure), missing/incomplete historical data (no boundary
trade, null transaction, hashless newest trade), experiment
reproducibility (all five pools' saved evidence reproduces vaults,
side gaps and USD totals exactly, offline).

**Test labels:** unit tests are marked SYNTHETIC (mocked/fixtures)
except the tests marked HISTORICAL EVIDENCE, which replay the saved
real boundary transactions and trades offline; live tests are marked
LIVE-DATA and make real network calls.

**The `test_timestamps` order-dependence (NOT reproduced).** Track B
reported 5 failures in `test_timestamps.py` on the first full-suite
run, passing in isolation/rerun. I ran the full suite 5+ times, the
timestamps file in isolation, in subsets, from a different cwd, and
under `unittest` discovery — all green every time (20/20).
`experiments/timestamps.py` is pure and stateless (no global state,
no environment dependence). No fix was applied (none is warranted on
this evidence); the most likely cause is a stale `.pyc`/first-run
cache state on track B's run, which is INFERRED, not established. If
it recurs, the `.pytest_cache/v/cache/lastfailed` record and the exact
invocation should be captured before re-running.

**Flakiness observed in this session (all RPC-transport, all passed
on immediate re-run):** 2 failures in one live-file run (ACT
corrected-boundary, GROKTIMUS walk), 1 failure in the next full run
(Pnut walk) — each `RpcTransportError` (`RemoteDisconnected` /
`IncompleteRead`) from the public Solana endpoint, fixed in flight by
the §7 items 2–4. Live tests that depend on the public endpoint will
occasionally fail this way; re-running is the correct response, and
the retry budget now in the client makes it rare.

## 9. What remains UNKNOWN

1. **Ground-truth accuracy vs an independent reserve reading.** The
   corrected values are exact on-chain states at the corrected
   boundary trades (verified by the walk), but the USD valuation rests
   on the boundary trade's own prices (§6). An independent reserve
   reading at T (e.g. a Bitquery LP event landing within minutes of
   T, or a second boundary transaction from another source) would
   upgrade the claim; none exists for these pools.
2. **Sub-second ordering beyond ACT.** The ACT case proves CoinGecko
   page order can disagree with on-chain order within a second. For
   JOB/ABR/GROKTIMUS/Pnut the corrected boundary equals the
   walk-newest tx, so no error — but a future pool could share ACT's
   pattern; the bound is always the last trade's size.
3. **The multi-hop coverage gap (§5).** How often a cohort pool's
   boundary trade is a multi-hop Jupiter route through two Raydium
   pools is UNKNOWN; each such pool currently fails loud (missing
   data). Needs the vault-by-address fix and a frequency survey.
4. **Public-RPC reliability at cohort scale.** Tonight's failure
   modes (IncompleteRead, RemoteDisconnected, 429s) are mitigated by
   gzip + retries, but a sustained 3,000-call run is untested; the
   endpoint also returned HTTP 429 during this session.
5. **The population frame, Signal A validation, and the secondary
   flag** are unchanged by this investigation (still unsolved /
   UNVALIDATED / unmeasurable from CoinGecko trades, per the
   experiment report). Nothing here validates Signal A.
6. **Pnut's −7.16% correction is a market move, not a method error**
   (INFERRED from the side-gap consistency of both measurements and
   the trade-shaped net delta; a contemporaneous independent Pnut
   price series would confirm the ~14% token-price fall in 49 s).

## 10. Files changed / added (this track)

- `research/signal_a/route_c_accuracy_investigation.md` — this file.
- `tests/unit/test_route_c_accuracy.py` — 35 new tests (synthetic +
  historical-evidence + RPC robustness).
- `tests/integration/test_route_c_accuracy_live.py` — 15 new live
  tests (corrected boundary, liquidity_events, vault-walk net delta).
- `evidence/route_c_accuracy_20261202/` — 13 JSON files (§1).
- `src/tailproof/liquidity/route_c.py` — full-precision `to`
  (§7.1; 12 lines changed).
- `src/tailproof/providers/coingecko/client.py` — ceil-minute +
  client-side filter + paging (§7.1; 59 lines changed).
- `src/tailproof/providers/solana_rpc/client.py` — IncompleteRead
  retry, gzip, max_retries 3→5 (§7.2–7.4; 8 lines changed).
- `tests/integration/test_route_c_live.py` — updated the five stale
  expected totals to the corrected values (§2; track B's file, changed
  only because the fix changed the correct answers).
- NOT changed: `docs/`, the research workspace, the frozen manifest,
  `tests/test_timestamps.py` (flakiness not reproduced), any Scout
  code/config/services (untouched, out of scope).

## 11. Call accounting

CoinGecko `/key`: 3,790 used before track C → **3,899 used after**
(+109 calls: all probe runs, corrected measurements, live test runs).
Allowance 500,000/month, plan "Other", 500 req/min. $0 spent. No
purchases, subscriptions, paid datasets, or new accounts. No
credentials in any file, commit, log, or doc.
