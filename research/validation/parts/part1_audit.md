# Part 1 — Audit of the initial feasibility investigation

**Auditor's method:** independent recomputation from the original cached raw
responses in `~/workspace/tailproof-feasibility/raw/` (136 files), the run
logs in `evidence/`, and `sample.json` — not from the report's own summary
files. Recomputation script:
`~/workspace/tailproof-validation/scripts/audit_recompute.py`, output
`~/workspace/tailproof-validation/evidence/audit_checks.json` (16/18 checks
passed; the 2 failures are the findings below).

## Finding 1 — MATERIAL: the sample is 18 pools, not 22 (VERIFIED)

`sample.json` contains **18** pools, not 22. The report's headline claim
("22 real Solana pools", "22/22 pools returned pool data", "OHLCV
retrievable for all 22") is wrong in every place it appears, as is the
memory note that repeats it. The correct counts:

| Category | Report claimed | Actual (sample.json) |
|---|---|---|
| Active | 5 | 5 |
| Inactive (graduated bonding curve) | 5 | 4 |
| Inactive destination | — | 1 |
| Migrated destination | 5 | 4 + 1 active = 5 |
| LaunchLab bonding curve | — | 2 |
| Inactive other-DEX | — | 1 |
| **Total** | **22** | **18** |

The error is arithmetic (5+5+5+2+1 = 18, not 22), not data fabrication:
every pool in the file is real, its address matches the API, and the
per-pool results recompute correctly. But every aggregate that used 22 as
its denominator is wrong, and the "22/22" framing overstates the evidence
base by 22%. **Correction: all "22/22" claims become "18/18".**

Downstream counts re-checked against the corrected n=18:
- Pool endpoint returned: 18/18 (recomputed from raw cache; base mint
  matches sample mint for all 18; `pool_created_at` matches sample for
  all 18). **VERIFIED.**
- OHLCV retrievable after retests: 18/18. **VERIFIED.**
- "Sufficient historical depth" 13: still correct as a count — A1–A5,
  M1–M5, L1, L2, X1 = 13 of 18. **VERIFIED as a count; denominator
  corrected.**
- "Significant gaps" 8: **WRONG — it is 9.** Pools with >100 missing
  minutes inside the returned 1m window: A3, A4, A5, M2, M3, M4, L1,
  L2, X1 (from `true_1m_gaps.json`, recomputed). The report undercounted
  by one, and — more importantly — never defined "significant", so the
  category is not reproducible. Any future gap claim needs an explicit
  threshold (e.g. >100 omitted minutes, or max gap >60 min).

## Finding 2 — Transient empties: logs corroborate, raw cache does not (VERIFIED, with a methodological weakness)

The report claims 4 first-call empty OHLCV responses, all resolved on
retest. Recomputing from the raw cache finds only **1** cached empty-200
response (I1's paginated 1m call, which is a *genuine* empty — I1 has one
candle). The other four empties are not in the cache because the retest
calls used the same URL/parameters and **overwrote the cached empty
response with the full-data response**. The primary evidence was destroyed
by the retest design.

The run logs do corroborate the claim: `ohlcv_run.log` contains five
`n=0` lines — I1 paginated (genuine), M1 paginated, M2 1m, I3 1m, M3
daily (the four transients). So the claim is **supported by logs, not by
the raw cache**. Weakness to fix in any future test: cache files must be
write-once (append a run id / timestamp to the filename), never
overwritten by a retest, or the "transient" claim is unverifiable after
the fact. The same flaw affects the error evidence: only one 429 remains
in the cache; the 504 (L1 1m) and 401 (X1 pagination) survive only in
the logs (`ohlcv_resume.log` line 23; `ohlcv_resume2.log` line 16) — the
504 file was deliberately deleted and the 401 was never cached. Both log
lines were checked and match the report's description. **VERIFIED via
logs; cache-evidence practice is a defect.**

## Finding 3 — Daily depth cap: VERIFIED for A4/A5, rule still unknown

Recomputed from raw daily rows: A4 n=183, earliest 2026-06-03; A5 n=183,
earliest 2026-06-03; A1 n=57, earliest 2026-10-07 (creation); M1 n=37,
earliest 2026-10-27 (creation); X1 n=44, earliest 2024-11-21
(creation). **All VERIFIED.** The report's interpretation — a ~183-day
window ending at the latest candle, or an exemption for inactive pools —
remains **UNKNOWN**: both hypotheses fit the data, and no test
distinguishes them (e.g. an inactive pool whose last trade was >183 days
after creation *and* whose daily history was requested — X1's last trade
was 2025-03-02, only ~101 days after creation, so it does not test the
rule).

## Finding 4 — Migration pairs: VERIFIED

Recomputed from raw pool responses: I1/M1, I2/M2 and I4/M4 share the same
`pool_created_at` to the second; I3/M3 differ by 50 minutes
(05:44:09 → 06:34:25); all four PF pools have `reserve_in_usd = 0.0`.
**VERIFIED.** The report's caution is correct: same-timestamp creation
is strong evidence of a migration pair, but it is not on-chain proof —
no migration instruction was decoded. The linkage is **INFERRED** from
API metadata, not **VERIFIED** on-chain. For Tailproof's purposes that
distinction matters: a claim "these two pools are the same token's
migration" should be labelled as API-inferred until an on-chain
`migrate` event is matched (see Part 2).

## Finding 5 — Pagination overlap: VERIFIED

Recomputed: A1's paginated 1m page (before_timestamp = first page's
earliest, 1796172660) returns that same candle as its latest, n=1000.
**VERIFIED.** The dedupe-by-timestamp rule is correctly derived.

## Finding 6 — Classification evidence: VERIFIED, with a scope limit

- Active pools: h24 transactions at discovery were 3,189–90,688, all
  >1,000. **VERIFIED** (from discovery/token-pools records).
- Graduated PF pools: h24 tx = 0 and reserve $0.00 for all four.
  **VERIFIED.**
- "Inactive" classification rests on a single 24-hour observation
  window. The report states this limitation, but it is worth stressing:
  I5 (ABR) was classified inactive on 2 Dec 2026 with h24 tx = 0 while
  its token's main pool was doing $1.34M/day — "inactive pool" is a
  property of the pool, never of the token. The report handles this
  correctly; any downstream use of the sample must preserve the
  distinction. **VERIFIED with the stated scope limit.**

## Finding 7 — What the audit could NOT verify

- The 429-at-6s-pacing claim: only one 429 survives in the cache; the
  pacing history is in the scripts' comments, not in a request log with
  timestamps. **INFERRED from the operator's account, not independently
  reproducible.** A future test should log every request's timestamp and
  status.
- The `include_empty_intervals` test: A1's empty-included call returned
  1,000 candles starting 00:52 vs 00:51 for the plain call — the report
  correctly calls this inconclusive. **VERIFIED as inconclusive.**
- Whether I1/I2/I4 graduated within ~a minute or their earlier curve
  history is unindexed: **UNKNOWN**, unchanged. I3's 39 candles prove the
  API *can* return curve minutes, which makes the "unindexed" hypothesis
  live, but neither hypothesis is tested.
- Discovery claims (page-10 pump-fun pools ≥1,633 trades/24h; quote-side
  pollution): spot-checked against `discovery_raw_summary.json` and
  `token_pools.json` — consistent with the report. Not exhaustively
  recomputed. **INFERRED as consistent, not fully re-verified.**

## Verdict on the CONDITIONAL GO

**The verdict survives the audit, with corrected numbers.** The core
evidence — pool endpoint 18/18, OHLCV 18/18 after retests, daily
complete to creation under ~183 days, inactive pools returning old
candles, 4/4 attempted migration linkages, pagination working with a
1-candle overlap — all recompute correctly. The conditions attached to
the GO (retry layer, external discovery, second source for curve-phase
and >6-month history, rate-limit-tolerant ingest) are each supported by
a verified finding, and the audit adds one more condition: **future
tests must preserve write-once evidence** (no cache overwrites, request
timestamps logged), because the transient-empty claim — the single most
consequential reliability finding — currently rests on logs alone.

The sample-size error does not change the verdict, but it does change
the weight: n=18 with only 4 graduated pairs and 2 LaunchLab pools is a
thinner base than n=22 implied, and the graduated-pair count (4, not 5)
was already honestly stated in the report. The verdict should be read as
"conditional go on a small, non-representative sample" — which is what
the report's own limitations section says, and what Part 2 of this
validation must now fix with a proper population.
