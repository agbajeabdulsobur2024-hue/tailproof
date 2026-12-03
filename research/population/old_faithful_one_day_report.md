# Tailproof Route A — One-Day Old Faithful Test (1 Oct 2026)

**Track D — population discovery. Date:** 2–3 Dec 2026 (work run 2 Dec
21:25 WAT – 3 Dec 01:42 WAT)
**Budget:** $0 spent. No purchases, subscriptions, paid datasets, no new accounts.
**Scope:** Tailproof (memecoin risk-check concept) ONLY. No Scout code, VPS,
services or automations touched. Research workspace
(`~/workspace/tailproof-experiment/`, `~/workspace/tailproof-validation/`)
read, never edited.

**Labels:** **VERIFIED** (ran it / read the primary source), **INFERRED**
(follows from verified facts; what would confirm it is stated),
**UNKNOWN** (cannot be established).

---

## 0. Verdict (against the decision rule)

**The Old Faithful decoder PASSES on the tested window — but the
one-day test as specified (a full Oct 1 comparison) is still not
complete, because measured scan throughput makes the full slice a
~18-hour job from this VM.**

- **Old Faithful access: OPEN, not blocked.** The archive is free public
  HTTP, no account, no API key, no payment (VERIFIED — §2). This is the
  opposite of a blocker: the path exists and is usable.
- **Old Faithful scan: RUN and VERIFIED on a 1,000-slot window.**
  The `pumpswap-scan` plugin built successfully (3 Dec 2026 ~00:30 UTC)
  and scanned slots [452119543, 452120543) in 728.7 s: 1,000/1,000
  blocks seen, Jetstreamer's own coverage audit passed, and the decoder
  reproduced **all 14 expected `create_pool` records exactly — 0
  missing, 0 extra, 0 path mismatches, 0 field mismatches** (§6, §10).
  The same decode logic had already been verified against real Oct 1
  blocks via public RPC (§5). This is the first direct Old Faithful
  evidence in the project: the CAR range-fetch + decode path works
  end-to-end, free, with no account.
- **Full-day slice: NOT RUN — throughput-bound, not access-bound.**
  Measured throughput is **1.37 slots/s** (1,813 tx/s, ~2.3 MB/s) with
  4 threads from this VM, so the 89,811-slot sample window would take
  ~18 h and a full Oct 1 day (~323k slots) ~65 h. A 10,000-slot run
  (137 expected rows) is in progress in the background as a longer
  validation; the 89,811-slot slice is a dedicated-run job, not an
  in-session one.
- **Cross-check set: the 427 is a TRUNCATED subset, not a day — now
  PROVEN, not inferred.** The Bitquery sample contains zero
  pool-creation rows of any protocol after 02:13:20 UTC although
  other LP activity continues to 06:40:02, and the stratified block
  sample found **6 real PumpSwap pool creations in hours 03–06 that
  are absent from the sample entirely** (§5.3). The 427 covers
  00:00:27–02:13:20 only (~2.2 h of a 6.7 h sample of a 24 h day).
  A match against it would validate the decoder on that sub-window
  only, never full-day coverage.
- **Dune probe: BLOCKED by the no-new-accounts constraint.**
  Dune's own docs: free access is view-only, 0 credits, no query
  execution, no API (VERIFIED — §8). Running any enumeration query
  needs an account (trial or paid). No account was created. The probe
  stops here per the assignment.
- **Feb–Sep 2026 scale: ~90 TB of CAR data across 128 epochs, and
  ~464 days at measured throughput.** (VERIFIED epoch sizes + slot
  boundaries — §7; measured throughput §6/§8.) A full Feb–Sep Old
  Faithful scan from this VM is not a multi-day job, it is a
  ~15-month job at 1.37 slots/s. Old Faithful is a viable *source*
  for the historical indexer, but the Feb–Sep build needs a host
  with far higher throughput (and the bottleneck — range-request
  latency vs decode — investigated), not just ≥1 Gbit/s of bandwidth.

**Decision-rule mapping:** on the tested 1,000-slot window Old
Faithful **passes** — the decoder reproduces the cross-check set
exactly with full coverage, and no access blocker exists. That
justifies building the historical indexer as the next step. But the
one-day test as specified (full Oct 1 comparison) is **not complete**,
and the measured throughput rules out running it from this VM in
session. Per the rule, the fallback still applies: **the 427-pool
October cohort is an explicitly limited pilot, never presented as
Feb–Sep.** The $3,000 Bitquery purchase remains off the table (not
proposed as a next step).

---

## 1. Framing (required, stated explicitly)

**The 427 Bitquery records are a CROSS-CHECK, NOT GROUND TRUTH.** A
match establishes that the Old Faithful decoder can reproduce that
dataset's PumpSwap records for the tested window. It does NOT prove
either source captured every pool. Neither Bitquery's sample nor any
single-day Old Faithful scan can prove completeness on its own: the
sample is demonstrably truncated for creation events (§4), and a scan
proves only what its own decoder found within the slots it actually
read. Completeness would need a third independent enumeration (e.g.
Pump.fun `migrate` → inner `create_pool` linkage, or a second
indexer) agreeing on the same set — not available in this assignment.

---

## 2. Old Faithful access — VERIFIED free, no account, no key

Official sources read first: Triton blog posts
("Streaming Solana's History", "Self-Hosting Solana History:
Step-By-Step Walkthrough for Backfill"), Old Faithful docs
(`docs.old-faithful.net`), Jetstreamer README
(`github.com/anza-xyz/jetstreamer`).

| Check | Result |
|---|---|
| Archive URL pattern | `https://files.old-faithful.net/<epoch>/epoch-<epoch>.car` — VERIFIED live (HEAD 200, `Accept-Ranges: bytes`) |
| Epoch 1046 CAR size (covers Oct 1 00:00–13:40 UTC) | **744,897,011,390 bytes (~745 GB)** — VERIFIED via HEAD |
| Epoch 1047 CAR size (covers Oct 1 13:40 UTC → Oct 2) | 867,791,506,384 bytes (~868 GB) — VERIFIED via HEAD |
| Slot-ranges index | `https://files.old-faithful.net/1046/epoch-1046-slot-ranges.raw`, 5,184,000 bytes = 432,000 slots × 12 bytes — VERIFIED live; this is what lets Jetstreamer fetch only a slot range instead of the whole CAR |
| Account / API key / payment required | **None.** Public HTTP, no auth headers, no signup — VERIFIED (anonymous HEAD/GET succeed; docs describe it as a free public good "subject to change") |
| Hosted Superbank RPC (`getTransactionsForAddress`) | Paid Triton service ($50 minimum prepaid deposit per current pricing review, 28 Nov 2026) — NOT used, would violate $0/no-account. The free path is self-hosted CAR replay only. |
| Bandwidth from this VM (measured) | Single connection: 100 MB in 7.9 s ≈ **102 Mbit/s**. 8 parallel range requests: 400 MB in 83 s ≈ **38 Mbit/s aggregate** (parallelism does NOT help from here; likely Cloudflare R2 throttling / egress limits). |

**Epochs and slots for 1 Oct 2026 (VERIFIED via RPC `getBlockTime`):**
slot rate on Oct 1 ≈ **3.74 slots/s** (~323,000 slots/day); the rate
rose through 2026 (Feb 2026 ≈ 2.5 slots/s; Dec 2 2026 ≈ 4.6 slots/s
two-point estimate — INFERRED, approximate).

| Boundary | Slot | Epoch | Source |
|---|---|---|---|
| Oct 1 00:00:10 UTC (first sample row) | 452,119,543 | 1046 | RPC getBlockTime |
| Oct 1 02:13:20 UTC (last create_pool row) | 452,149,367 | 1046 | RPC getBlockTime |
| Oct 1 06:40:02 UTC (last sample row) | 452,209,354 | 1046 | RPC getBlockTime |
| Oct 1 13:40:58 UTC (epoch 1047 starts) | 452,304,000 | 1047 | 1047 × 432,000; RPC getBlockTime |
| Oct 1 16:00:02 UTC | 452,335,000 | 1047 | RPC getBlockTime |
| Oct 2 00:00 UTC (est.) | ~452,442,900 | 1047 | 452,119,543 + 86,400 × 3.74 |

The 6.7-hour Bitquery sample window is slots 452,119,543–452,209,354
(89,811 slots), entirely inside epoch 1046. A full Oct 1 day needs
epochs 1046 + 1047.

---

## 3. Discriminator + IDL re-verification — VERIFIED (not single-source)

Part 2's discriminators were flagged single-source and had to be
re-verified. Two independent checks now confirm them:

1. **Anchor sighash recomputation (direct):**
   `sha256("global:create_pool")[:8]` = `[233, 146, 209, 142, 207, 104,
   64, 188]` — exactly part 2's value. The same recomputation also
   reproduces part 2's `create`, `initialize`, `migrate`, `buy`,
   `sell`, `initialize_v2`, `initialize_with_token_2022` and
   `migrate_to_cpswap` discriminators byte-for-byte.
2. **Official PumpSwap IDL (primary source):**
   `pump-fun/pump-public-docs`, `idl/pump_amm.json` (191,835 bytes,
   fetched 2 Dec 2026), `address` =
   `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`. Its `create_pool`
   account order is 0=pool (PDA `["pool", index, creator, base_mint,
   quote_mint]`), 1=global_config, 2=creator, 3=base_mint,
   4=quote_mint, 5=lp_mint, … — exactly part 2's positions (pool 0,
   base mint 3, quote mint 4).

**Caveat:** the fetched IDL is the current version (38 instructions;
`create_pool` now carries extra args — `is_cashback_coin`,
`creator_fee_bps`, `can_edit_creator_fee`, `is_holder_reward` — beyond
the `index/base_amount_in/quote_amount_in/coin_creator/is_mayhem_mode`
in part 2's snapshot). The discriminator and the first five account
positions are version-independent; the decoder reads only the fixed
prefix (discriminator + index + two u64 amounts + coin_creator) and
tolerates variable trailing data. Oct 1 blocks decode with
`data_len` 70 in the smoke test, consistent with the newer arg layout
already being live.

---

## 4. What the 427 cross-check set actually is — TRUNCATED (VERIFIED)

Source files (read, not modified):
- `~/workspace/tailproof-experiment/free-path/evidence/bitquery_sample_20261001_20261202T185252Z.parquet`
  (sha256 `961dbbf32d4c7e3dc402679dabc2dafeb87da70adff0f41e07d9b0a7db6fd82b`)
- `~/workspace/tailproof-experiment/free-path/trade-count-survey/evidence/bitquery_create_pool_frame.json`
  (427 rows) and `bitquery_random_draw_seed20261202.json` (28 rows).

Re-inspection with DuckDB (this track, 2 Dec 2026):

| Fact | Value |
|---|---|
| Sample rows / slot range / time range | 1,333 rows; slots 452,119,543–452,209,354; 00:00:10–06:40:02 UTC — a ~6.7 h slice, not a day |
| `create_pool` rows | 431 (427 successful, 4 failed); **all** `pump_amm` |
| Frame (427) vs parquet successful `create_pool` | **Exact set match** (427/427 pool addresses identical, both directions) |
| `create_pool` time range | **00:00:27–02:13:20 UTC only** (slots 452,119,604–452,149,367) |
| `create_pool` by hour | 00: 186, 01: 196 (incl. 4 failed), 02: 49, **03: 0, 04: 0, 05: 0, 06: 0** |
| Raydium CPMM `initialize` (pool creation) by hour | 00: 12, 01: 4, 02: 0, 03–06: 0; plus 1 `initialize2` (AMM v4) at 02:03:22 |
| Other LP activity by hour (withdraw/deposit/claimFee) | 00: 479, 01: 447, 02: 166, 03: 70, 04: 63, 05: 62, 06: 46 — continues all window |
| Failed `create_pool` rows | 4, all the same pool `758kCkKRqsy8gk2y3ujKfcKBgYzRvi1NDqVPqmWYkpAP`, same slot 452138753, 4 distinct signatures — failed creation attempts, not pools |
| `create_pool` CallPath | [] (top-level) 306, [1] 21, [2] 92, [1,2] 4, [0] 2, [3,4] 1, [2,3] 1, [4,5] 2, [4] 2 — i.e. **~29% are inner (CPI) instructions**, mostly from pump.fun `migrate`; a top-level-only decoder would miss them |
| File row order | Sorted by slot (0 out-of-order rows) |

**Interpretation — now PROVEN, not inferred (§5.3):** pool creation
did not stop across all protocols for 4.5 hours while other LP
activity continued. The stratified block sample found 6 real PumpSwap
creations in hours 03–06, none of them in the sample, at the same
rate as hours 00–02. The sample is a subset/truncated extract for
creation events after ~02:13, not the complete LP-event set for the
window. The free-path report already flagged sample completeness as
UNKNOWN; this is now positive proof of incompleteness, specific to
creation events. Consequence: the 427 can validate decoder
correctness on 00:00–02:13, but **cannot** validate full-window or
full-day coverage, and a "match" must never be reported as
completeness. Implied scale of the miss: ~770 pools in hours
03:00–06:40 alone (INFERRED, §5.3).

---

## 5. Decoder validation — public-RPC block sample (NOT Old Faithful)

Because the full OF scan could not run in-session, the decoder was
validated against real Oct 1 blocks from the public RPC endpoint
(`api.mainnet-beta.solana.com`), which is BigTable-backed for old
slots — VERIFIED: `getBlock`/`getBlockTime` return Oct 2026 data
(2 Dec 2026). **This validates the decoder, not Old Faithful.**
The OF scan uses the same decode logic re-implemented in Rust
(§6); the two implementations agree by construction on
discriminator, account positions and inner-instruction handling, and
the Rust plugin's output will be diffed against this Python
decoder's output on overlapping slots when it runs.

### 5.1 Tooling notes (measured)

- `getBlock` full JSON for one Oct 1 block: **~2–8 MB** (smoke-test
  block 452120035: 7,701,522 bytes, 1,330 txs, 6.7 s via curl).
  A public-RPC full-day scan in JSON would be ~323k slots × ~5 MB
  ≈ **1.6 TB** — infeasible; this is why the OF binary CAR path
  (~1.7 MB/slot) is the only full-scan route.
- **urllib fails on these responses** (VERIFIED, reproduced twice):
  `http.client.IncompleteRead` (~2.4 MB read of a ~7.7 MB body,
  connection closed early). curl completes the same call every time.
  Cause unconfirmed (proxy/connection handling). The sampler uses
  curl via subprocess and records this.
- Public RPC rate: no 429s hit at 3 workers / 4 req/s in the smoke
  run; sustained multi-hundred-call behaviour is the full run's data.

### 5.2 Smoke run (27 slots: 13 controls + 14 random) — PASSED

Run `research/population/evidence/rpc_block_sample_20261202T214411Z.json`:
27/27 slots fetched, 0 errors, 0 nulls, 33,645 txs, 148 MB raw,
77.9 s elapsed.

| Check | Result |
|---|---|
| Positive controls reproduced | **12/12** successful `create_pool` records matched the expected set exactly (pool, base mint, quote mint, slot, signature); `matched_expected` 12, `missing` [], `extra` [] |
| Failed control slot 452138753 | All **4 failed attempts** reproduced (pool `758kCkKR…`, success=false, paths `1.23`/`4.22` — inner instructions) |
| Inner/CPI decoding | Confirmed in the wild: paths `2.22`, `1.23`, `4.22` (inner instruction 22/23 of a top-level instruction) |
| Random slots (14) | 0 extra creates — expected (~0.2 expected at the 00–02 rate) |

### 5.3 Full stratified sample (593 slots) — COMPLETE, 2 Dec 2026

Run `research/population/evidence/rpc_block_sample_20261202T220545Z.json`:
593 slots requested, **592 fetched, 0 null, 1 error**, 687,720 txs
(~1,162/block), 2.75 GB raw, 1,272 s elapsed (21.2 min, 3 workers,
4 req/s, 0 rate-limit errors). Design: 60 random slots/hour for
hours 00–02 + 100 random slots/hour for hours 03–06 + 13 controls;
seed 20261202.

| Result | Count |
|---|---|
| Successful `create_pool` decoded | **19** |
| Matched the Bitquery expected set exactly (pool + mints + slot + signature) | **13** (12 positive controls + 1 random hit in hour 02) |
| Missing from the decoder (expected record in a fetched slot, not reproduced) | **0** |
| **Extra vs Bitquery — real creations absent from the 427** | **6, all in hours 03–06** |
| Failed `create_pool` decoded (all the control slot's 4 attempts) | 4 |
| Duplicate pools (same pool, two successful creations) | 0 |
| Decoding failures | 0 |

The 6 missing-from-Bitquery records (all `pool_index` 0, canonical;
paths `2`, `2.22`, `6`, `1.23` — top-level and CPI):

| Slot | Block time (UTC) | Pool | Path |
|---|---|---|---|
| 452173076 | 03:58:54 | `4veJxo1edJRW42yu11zK2Fy6FNmAG5wiaziUYdjvHrkN` | 2 |
| 452183576 | 04:45:30 | `AwmT1diq6C2sDcw8JBqktNk7SzE5vrGegkwj2Y4zHyt6` | 2.22 |
| 452187337 | 05:02:17 | `7P77ReLgLk9HDW73o3v4BcPyfPgGoKiHsZrTWswKTy39` | 2 |
| 452188022 | 05:05:20 | `Bcdvw51g1K3mpizkp6AQAJDeNbs6FbA99CCpqTQfMxKm` | 6 |
| 452190452 | 05:16:09 | `8HiqAKnDW7hfPdLXTgnaWNVM8RMCqCGRuZLLr7QUAyKe` | 1.23 |
| 452201523 | 06:05:17 | `Db8yvcvNM2U66xpVZj3ADqSpem6kzeqLGSsF7cxH12jF` | 2.22 |

None of the 6 pools — nor their signatures — appears anywhere in
the 427 frame. Creation rate in the random slots: hours 03–06,
6/394 slots (1.52%); hours 00–02 random slots, 1/185 (0.54%,
small-number noise; the full-window rate from the 427 itself is
427/29,763 slots = 1.43%). **Creations continued at roughly the
same rate after 02:13; the sample simply stopped recording them.**
Implied missed creations in the 03:00–06:40 window alone:
50,424 slots × 6/394 ≈ **~770 pools** (INFERRED estimate).
The 427 is therefore a ~2.2-hour slice, not a day and not a complete
window — any cohort built from it would miss roughly three-quarters
of the morning's creations, and the miss is systematic (a time
cutoff), not random.

The 1 error: slot 452141754, RPC error -32009 ("Slot 452141754 was
skipped, or missing in long-term storage"). A skipped slot has no
block and cannot contain a creation; the "missing in long-term
storage" alternative cannot be distinguished from this response
alone. 1 slot in 593 is negligible for the sample, but the OF
coverage file (§6) must account for every slot in its range the same
way — a missing slot is recorded as missing, never assumed empty.

Decoded `create_pool` by hour (fetched slots): 00: 8 (69 slots),
01: 4 + 4 failed (63), 02: 1 (66), 03: 1 (96), 04: 1 (99),
05: 3 (104), 06: 1 (95). Hours 00–02 counts are control-inflated
(12 of the 13 are deliberate controls); the unbiased signal is the
6 extras in hours 03–06.

---

## 6. The Old Faithful scan — Jetstreamer plugin (status: BUILDING)

Implementation (this track, in `~/workspace/jetstreamer-build/`,
outside the repo — build scratch, not a deliverable):

- **Jetstreamer v0.8.1** (Anza; note: Anza no longer maintains it —
  development continues with Vaultic). No prebuilt binaries in the
  release (verified: release has zero assets), so it must be built
  from source. Rust 1.100.1 installed via rustup (2 Dec 2026).
- **Plugin `pumpswap-scan`** (`pumpswap-scan/src/main.rs`): implements
  the `Plugin` trait; `on_transaction` skips votes, pre-filters on
  the PumpSwap program id in static + loaded addresses, matches the
  `create_pool` discriminator on top-level and inner instructions,
  resolves accounts via static + loaded writable + loaded readonly
  (the same resolution as the Python decoder), decodes pool/base/
  quote/creator/index/amounts, and writes
  `<out>.create_pool.jsonl` plus `<out>.blocks.jsonl`
  (slot, block_time, tx count, skipped flag) for coverage accounting.
  ClickHouse disabled (`JETSTREAMER_CLICKHOUSE_MODE=off`); no DB needed.
- **Slot range support confirmed in source:** CLI accepts an explicit
  `<start>:<end>` slot range; the firehose resolves byte ranges from
  the per-epoch `slot-ranges.raw` index, so only the requested slots'
  bytes are fetched — the scan does NOT download the whole 745 GB CAR.
- **Build status: DONE.** Binary
  `~/workspace/jetstreamer-build/pumpswap-scan/target/release/pumpswap-scan`
  (696,945,704 bytes), built 3 Dec 2026 ~00:30 UTC in 19m 59s with
  `cargo build --release -j 2` (this invocation; total compile across
  the session's restarts was >2 h — RocksDB C++ is the long pole, and
  an earlier `-j 4` attempt was OOM-killed at 6 GB, so `-j 2` is the
  working setting on this VM). Build environment notes: libclang had
  to be restored from the apt cache into
  `~/workspace/jetstreamer-build/libclang/` after restarts wiped
  `/usr` (see §6 note below); `BINDGEN_EXTRA_CLANG_ARGS` must carry
  `-resource-dir=<home copy>/lib/clang/18` or bindgen cannot find
  `stdbool.h`; the `/usr/lib/llvm-18/lib` symlink must be recreated
  after every restart.
- **First Old Faithful run (VERIFIED, 3 Dec 2026 00:30–00:42 UTC):**
  slots [452119543, 452120543), 1,000 slots, 4 threads, out prefix
  `~/workspace/jetstreamer-build/of_smoke_1000`. Wall time **728.7 s**;
  txs_seen=1,321,050 (~1,321/block); blocks_seen=1,000;
  create_pool_success=**14**, create_pool_failed=0. Jetstreamer's
  firehose reported **"coverage audit passed: every present slot in
  [452119543, 452120543) was processed"**. Diff against the 427
  (`scripts/population_diff_of.py`, exit 0): **14/14 matched, 0
  missing, 0 extra, 0 path mismatches, 0 field mismatches**; coverage
  1,000/1,000 slots, 0 skipped. The 14 include inner (CPI) creates
  (e.g. path `1.22`, pool `DX74febn…`) and top-level creates
  (e.g. path `8`, pool `EwW7F9qH…`); `data_len` 60 and 70 both decoded,
  confirming the decoder tolerates the variable trailing args.
- **Measured throughput (VERIFIED): 1.37 slots/s, 1,813 tx/s**,
  ~2.3 MB/s (INFERRED from ~1.7 MB/slot). This is far below the
  bandwidth-only estimate (~100 Mbit/s would move 1.7 GB in ~2.3 min;
  the run took 12 min), so the bottleneck is range-request latency
  and/or decode, not raw bandwidth — UNKNOWN which, until a longer
  run or a better host is measured. At this rate the 89,811-slot
  sample window is ~18 h, a full Oct 1 day ~65 h, Feb–Sep ~464 days.
- **Second run in progress (background, started 00:42 UTC):** slots
  [452119543, 452129543), 10,000 slots, 137 expected rows, ~2 h at
  measured throughput; log `~/workspace/jetstreamer-build/of_10000.log`.
  It may be killed by a runtime restart (no resume); the 1,000-slot
  result above stands on its own either way.

**Why the full slice did not finish in-session:** the build alone
took most of the session (Rust workspace compile on a 4-core /
1.5-shared-CPU / 6 GB VM, repeatedly interrupted by runtime restarts
that wiped `/usr` and forced libclang recovery), and once built, the
measured scan throughput (1.37 slots/s) makes the 89,811-slot slice
an ~18-hour job. Both are one-time costs: once built, the plugin is
reusable for any slot range — but only on a host (or with a
parallelism setup) that beats 1.37 slots/s.

---

## 7. Block coverage, failed transactions, omissions

- **Skipped slots:** a slot with no block contains no transactions
  by definition and cannot contain a pool creation. The plugin
  records every slot as block or `PossibleLeaderSkipped`, so coverage
  is auditable slot-by-slot (requested range vs blocks seen vs
  skipped). **OF smoke run (VERIFIED): 1,000 requested, 1,000 seen,
  0 skipped, 0 missing — Jetstreamer's coverage audit passed.**
  No gap was observed in the public-RPC sample either (27/27 fetched,
  0 nulls; full sample 592/593 fetched, the 1 error being a skipped
  slot, §5.3). OF coverage beyond the tested 1,000 slots is UNKNOWN
  until a longer run completes.
- **Failed transactions:** must be excluded from the frame. The
  sample's 4 failed `create_pool` rows (same pool/slot) and the
  decoder's `success=false` flagging handle this; the plugin records
  failed attempts separately (`create_pool_failed` counter) so they
  can be classified, not silently dropped.
- **Incomplete blocks:** Old Faithful CARs are hash-verifiable and
  PoH-validated per Triton; a gap would surface as missing slots in
  the `.blocks.jsonl` coverage file. No gap was observed in the
  public-RPC sample (27/27 fetched, 0 nulls). OF coverage for the
  tested range is UNKNOWN until the plugin run completes.
- **What neither source can rule out:** a pool created by a program
  or instruction outside the decoded set (non-PumpSwap programs,
  direct `create_pool` with a different discriminator version,
  pools created before the program's deployment). The population
  method (§9) must account for token creation, pool creation,
  Pump.fun/PumpSwap, Raydium, Meteora, LaunchLab, migrations,
  multiple pools per token, inactive and failed tokens — this test
  covers PumpSwap `create_pool` only, by design.

---

## 8. Runtime / storage / effort — Feb–Sep 2026 estimates

Boundaries (VERIFIED via RPC `getBlockTime` binary search):
Feb 1 2026 00:00 UTC ≈ slot 397,235,106 (epoch 919); Sep 30 2026
00:00 UTC ≈ slot 451,796,582 (epoch 1045); Oct 1 00:00 UTC slot
452,119,543 (epoch 1046). **Feb–Sep window = 54,884,437 slots
across 128 epochs (919–1046).**

Epoch CAR sizes (VERIFIED via HEAD): 865: 614 GB, 900: 527 GB,
950: 673 GB, 1000: 767 GB, 1046: 745 GB, 1047: 868 GB
(mean of sampled ≈ 699 GB).

| Item | One-day test (Oct 1) | 6.7 h slice (sample window) | Feb–Sep 2026 (128 epochs) |
|---|---|---|---|
| Slots | ~323,000 | 89,811 | 54,884,437 |
| CAR bytes to transfer | ~550 GB | ~155 GB | **~90 TB** (128 × ~700 GB; range ~67–111 TB from sampled min/max) |
| Transfer @ ~100 Mbit/s (this VM, measured) | ~12 h | ~3.5 h | ~83 days |
| Transfer @ 1 Gbit/s sustained | ~1.2 h | ~21 min | ~8 days |
| Transfer @ 10 Gbit/s (datacentre) | ~7 min | ~2 min | ~20 h |
| Local disk for CARs | 0 (streamed via range requests; nothing stored) | 0 | 0 (streamed) |
| Output (decoded records) | ~4,000–4,600 PumpSwap `create_pool` rows/day (two independent estimates agree: 427 in 2.2 h ≈ 190/h ≈ 4,600/day; random-sample rate 7/579 slots ≈ 1.2% × ~323k slots/day ≈ 3,900/day — INFERRED planning figures, not facts) | 427 cross-check rows (+ ~770 missed in hours 03–06, INFERRED §5.3) | ~1M PumpSwap create_pool rows (242 days × ~4,300/day — INFERRED; the real count is UNKNOWN until scanned) |
| **Measured end-to-end throughput (VERIFIED, §6): 1.37 slots/s, 1,813 tx/s, ~2.3 MB/s, 4 threads** | **full day ~65 h** | **~18 h** | **~464 days** |
| Decode CPU | **Measured, not UNKNOWN:** the 1,000-slot run processed 1.32M txs in 728.7 s (1,813 tx/s). Whether the 1.37 slots/s ceiling is range-request latency or decode is UNKNOWN — Jetstreamer's 2.7M TPS claim is on 64 cores / 100 Gbps; this VM (4 cores, 1.5 shared CPU) is far from that. The bandwidth-only rows above are now superseded by the measured row: **the measured throughput governs, and it is worse than the bandwidth estimate**, so a faster network alone does not fix it — the host/parallelism must be tested. |
| Engineering effort (INFERRED) | Plugin written + built + Python decoder + sampler + 1,000-slot OF verification: ~1.5 days (this track, incl. build-environment recovery across restarts). Remaining: run + validate the 89,811-slot slice (~18 h wall time at measured throughput — a dedicated run, not an in-session job), then: multi-program decoder (Pump.fun create/migrate, Raydium CPMM/AMM, Meteora, LaunchLab — each needs its own IDL verification + inner-instruction handling, ~1–2 days per program family), coverage auditing + cross-source reconciliation (~2–3 days), Feb–Sep orchestration (slot-range sharding, resume/checkpointing, failure handling, ~2–3 days), storage + query layer for ~1M+ rows (~1–2 days), **plus a throughput investigation: the 1.37 slots/s ceiling must be understood (range-request latency vs decode vs thread split) and beaten before Feb–Sep is attempted anywhere**. **Total for a production-grade Feb–Sep indexer: ~2–3 engineer-weeks plus the scan time above, on a host that demonstrably beats ~1.4 slots/s by a large factor.** On this VM alone it is not a realistic build host. |

**Storage note:** the decoded output is tiny (JSONL, KB–MB per day
per program). The cost is all transfer + decode, not storage. No
CAR needs to be stored locally.

---

## 9. Population method — what this test does and does not cover

This test covers **PumpSwap `create_pool` only** (the 427's program).
A defensible population frame additionally needs, per the frozen
manifest (population = creation-event frame, cohorts by pool creation,
unit = pool):

- Pump.fun `create`/`create_v2` (token creation) and `migrate`/
  `migrate_v2` → inner `create_pool` (the graduation linkage; the
  inner path is ~29% of the sample's create_pool rows);
- Raydium LaunchLab `initialize_v2`/`initialize_with_token_2022` and
  `migrate_to_cpswap` → inner CPMM `initialize_with_permission`, plus
  legacy `migrate_to_amm` → AMM v4 `initialize2`;
- Raydium CPMM `initialize` / `initialize_with_permission` and AMM v4
  `initialize2` (direct pools);
- Meteora pool-creation instructions (DAMM v1/v2);
- Multiple pools per token, pool migrations (migration censors the
  pool-level outcome at the migration timestamp per the manifest),
  inactive/failed tokens (the archive retains them by construction —
  that is Old Faithful's core advantage over live-state sources).

Each additional program needs its discriminator re-verified against
its IDL (as done here for PumpSwap in §3) before its decoder is
trusted. **Do not declare completeness from a successful API
response, and do not declare it from a single-program scan.**

---

## 10. Discrepancy classification (template + smoke-run results)

Every discrepancy between the Old Faithful scan and the 427 is to be
classified as exactly one of: missing from Old Faithful / missing
from Bitquery / duplicate / decoding failure / definition mismatch.

Smoke run (public-RPC blocks, 13 control slots): **0 discrepancies**
— 12/12 successful records matched, 4/4 failed attempts reproduced
and correctly flagged, 0 extra, 0 missing. Full stratified sample
(593 slots): 13 matched, 0 missing from the decoder, **6 missing
from Bitquery**, 0 duplicates, 0 decoding failures, 4 failed
attempts correctly excluded (definition mismatch avoided).
**Old Faithful smoke run (1,000 slots, §6): 14/14 matched, 0 in every
discrepancy class, coverage 1,000/1,000.**

| Class | Definition | Count (smoke) | Count (full sample) | Count (OF scan) |
|---|---|---|---|---|
| Match | Same pool + mints + slot + signature in both | 12 | **13** | **14** |
| Missing from Old Faithful | In Bitquery 427, not found by the OF decoder in the same slot | 0 | **0** (decoder reproduced every expected record in every fetched slot) | **0** |
| Missing from Bitquery | Found by the decoder in a fetched block, absent from the 427 (incl. any hit in hours 03–06) | 0 | **6** (all hours 03–06; pools `4veJxo1…`, `AwmT1diq…`, `7P77ReLg…`, `Bcdvw51g…`, `8HiqAKnD…`, `Db8yvcvN…`) | **0** (smoke range is hours 00:00–00:04; the 6 extras are in hours 03–06, outside it) |
| Duplicate | Same pool created twice (same pool address, two successful create_pool) — expected 0; a second success for an existing pool would be a re-creation or a decoder error | 0 | **0** | **0** |
| Decoding failure | Block/slot unreadable, instruction undecodable, account index out of range | 0 | **0** decoded; 1 slot errored at fetch (452141754, RPC -32009 skipped-or-missing, §5.3) | **0** (1,000/1,000 blocks processed; coverage audit passed) |
| Definition mismatch | Failed-tx attempts (4 in the sample) counted as creations by one side; direct vs CPI'd creation counted differently; non-canonical (index > 0 / non-migrate-creator) pools included by one side only | 0 (4 failed correctly excluded) | **0** (4 failed correctly excluded; all 6 extras are canonical index 0) | **0** (0 failed-tx records in the OF smoke range; all 14 matched are canonical index 0) |

**Known definition-mismatch risk (INFERRED):** the 427's frame
builder may or may not include non-canonical `create_pool` rows
(index > 0, arbitrary creator). The decoder records `pool_index`
and `creator` for every hit so the frame rule can be applied
consistently on both sides; the comparison must state which rule was
used. The canonical graduation pools have index 0 and creator = the
migrate authority; direct user-created pools on the same program are
a different population and must be labelled, not silently merged.

---

## 11. Dune probe — BLOCKED (no account; time-boxed, ~20 min)

Question: can Dune's free/public tables enumerate pool creations
with addresses and timestamps for a historical window? (Enumeration
only — pricing is a separate question, and prior evidence says
Dune's pricing coverage is poor, ~1% of Raydium mints priced.)

Findings (VERIFIED from Dune's own docs, 2 Dec 2026):
- Dune indexes full Solana history: raw tables (`solana.transactions`,
  `blocks`, `instruction_calls`, `account_activity`) plus IDL-decoded
  per-program tables (docs.dune.com Solana overview). The tables
  that *could* enumerate pool creations exist in principle.
- **Free access is view-only since 10 Sep 2026** (Dune pricing FAQ +
  credits guide): "Free access is now view-only and does not include
  query execution on any engine", 0 credits/month, no API access.
  "Running queries requires an active trial with remaining credits
  or a paid plan." New accounts get a 7–14 day trial with 2,500
  credits (sources conflict on 7 vs 14 days) — but a trial requires
  creating an account, which the assignment forbids.
- **Verdict: BLOCKED.** No enumeration query could be executed
  without an account. No Dune account was created, no trial taken,
  no query run. Time spent: ~20 min of doc checks. The probe stops
  here per the assignment; it does not establish that Dune *cannot*
  enumerate — only that it cannot be tested under the $0/no-account
  constraint. Paid plans start at Analyst $75/mo (4,000 credits/mo);
  whether one enumeration query fits in a trial's 2,500 credits is
  UNKNOWN (Dune publishes no per-query formula; cost is known only
  after execution).

---

## 12. Recommendation

1. **Do NOT treat the 427 as a population.** It is a ~2.2-hour,
   likely-truncated slice. Any Signal A work that needs a cohort must
   label the 427-pool October set as an explicitly limited pilot,
   never as Feb–Sep and never as a complete day.
2. **Old Faithful remains the best $0 source for the frame** — free,
   no account, hash-verifiable, complete by construction, and the
   decoder is now verified against Old Faithful data itself (1,000
   slots, 14/14). But the Feb–Sep build is an infrastructure job:
   measured throughput is 1.37 slots/s from this VM (~464 days for
   Feb–Sep), so it needs a host that demonstrably beats that by a
   large factor, a throughput investigation (range-request latency vs
   decode), the multi-program decoders, and coverage auditing.
   **Do not attempt the Feb–Sep scan from this VM.**
3. **Next step (no approval needed, $0):** the 1,000-slot OF smoke
   run passed clean (§6, §10). A 10,000-slot run (137 expected rows)
   is in progress in the background as a longer validation
   (~2 h at measured throughput; may be killed by a runtime restart —
   no resume). After it, the remaining one-day-test step is the
   89,811-slot slice run (~18 h at measured throughput): run it as a
   dedicated background job on a host that can sustain it, diff
   against the 427 + the public-RPC full-sample results, and classify
   every discrepancy per §10. That closes the one-day test properly.
4. **Then (founder decision):** extend the decoder to the other
   program families (§9) and decide the build host for Feb–Sep
   (high-throughput host vs a hosted index). The $3,000 Bitquery dataset
   is NOT proposed as a next step — it remains off the table unless
   the user explicitly approves it, and the free-path report already
   showed its replay method fails the long-window test anyway.
5. **Dune:** no further action under $0/no-account. If the user ever
   approves a trial account, a single enumeration query
   (`solana.instruction_calls` filtered to PumpSwap `create_pool`,
   Oct 1 2026) is the test — but that needs an account and is out of
   scope here.

---

## 13. Evidence index

All under `~/workspace/tailproof/` unless stated:

- `research/population/old_faithful_one_day_report.md` — this report.
- `src/tailproof/population/pumpswap.py` — Python decoder
  (discriminator, IDL account positions, top-level + inner, failed-tx
  flagging). `src/tailproof/population/__init__.py` — exports.
- `scripts/population_sample_blocks.py` — public-RPC stratified
  sampler + Bitquery comparison (curl-based; documents the urllib
  IncompleteRead failure).
- `tests/unit/test_pumpswap_decode.py` — 7 synthetic tests, all
  passing (synthetic fixtures only, NOT validation).
- `research/population/evidence/bitquery_create_pool_expected_20261001.json`
  — all 431 Bitquery `create_pool` rows (427 success + 4 failed),
  extracted from the sample parquet (171,841 bytes).
- `research/population/evidence/control_slots_20261001.json` — 13
  control slots (12 positive + failed slot 452138753).
- `research/population/evidence/rpc_block_sample_20261202T214411Z.json`
  — smoke run (27 slots, 12/12 controls matched).
- `research/population/evidence/rpc_block_sample_20261202T220545Z.json` —
  full stratified sample (593 slots, 592 fetched, 13 matched,
  0 missing from decoder, 6 missing from Bitquery, 4 failed).
- `scripts/population_diff_of.py` — diffs a `pumpswap-scan` run
  against the expected set for a slot range (join key
  signature+pool; checks slot/mints/path; optional `--blocks`
  coverage check). Used for the OF smoke run (exit 0, 14/14).
- `research/population/evidence/of_smoke_1000_20261203T0042Z.create_pool.jsonl`
  — 14 OF-decoded `create_pool` records, slots [452119543, 452120543)
  (sha256 `bd8f840fec397beb68fbb2fb6966aa90b71fb658163e4561e9c5a7d0f2b6cbda`).
- `research/population/evidence/of_smoke_1000_20261203T0042Z.blocks.jsonl`
  — 1,000 block/coverage records for the same range, 0 skipped
  (sha256 `06b1ecc95debbb18deedb52b5aa17446f31f784bca2a13c918faf11ef98ee3f3`).
- `~/workspace/jetstreamer-build/pumpswap-scan/` — Rust plugin
  (`Cargo.toml`, `src/main.rs`, `Cargo.lock` pinning solana-ledger
  4.2.2); build scratch outside the repo.
  Binary: `~/workspace/jetstreamer-build/pumpswap-scan/target/release/pumpswap-scan`
  (696,945,704 bytes, built 3 Dec 2026 ~00:30 UTC, 19m 59s,
  `cargo build --release -j 2`). Run outputs:
  `~/workspace/jetstreamer-build/of_smoke_1000.create_pool.jsonl` /
  `.blocks.jsonl` (copied to repo evidence above) and the in-progress
  `of_10000` run + `of_10000.log`.
- `~/workspace/jetstreamer-build/libclang/` — libclang 18 files
  extracted from the apt cache (survives restarts; needed to rebuild
  the plugin after `/usr` is wiped). Rebuild requires
  `LIBCLANG_PATH` + `LD_LIBRARY_PATH` pointing here,
  `BINDGEN_EXTRA_CLANG_ARGS="-resource-dir=<here>/lib/clang/18"`,
  and recreating the `/usr/lib/llvm-18/lib` symlink.
- `~/workspace/population_blocks_20261001/` — raw public-RPC block
  JSONs for the full sample (NOT committed; ~3 GB; each file's sha256
  is recorded in the run file, blocks re-fetchable by slot).
- `/tmp/pump_amm.json` — official PumpSwap IDL (ephemeral copy;
  canonical source `github.com/pump-fun/pump-public-docs`,
  `idl/pump_amm.json`).

**Sources reused (cited, not re-probed):** free-path REPORT.md §1/§5–§6
(sample contents, USD gaps, orientation, population unsolved);
validation part 2 (program IDs, discriminators — re-verified here,
§3); experiment REPORT.md (frozen manifest: creation-event frame,
cohorts by pool creation, unit = pool).

**Spend:** $0. No Scout code, VPS, services or automations touched.
No accounts created. No credentials in code, commits or logs.
