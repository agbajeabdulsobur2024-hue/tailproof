# Classification reconciliation — Route C measurements (15 pools)

Track (a), Task 1, "Measurement Integrity Audit and D-17 Lock"
milestone. Date: 3 Dec 2026. Decision: D-20
(`docs/DECISIONS.md`). Rules:
`src/tailproof/liquidity/classifications.py` v2026-12-03.1
(as applied) → v2026-12-03.2 (this reconciliation).

Claim labels used throughout (repo `AGENTS.md`):
**VERIFIED** — ran it / read the primary source;
**INFERRED** — follows from verified facts, with what would
confirm it stated; **UNKNOWN** — cannot be established.
"Recorded" and "corrected" are record versions, not quality
judgements: RECORDED = the 2 Dec pre-fix measurement
(minute-truncated T); CORRECTED = the 2 Dec fixed-code live
re-run. Where a value is reconstructed by this track from saved
evidence it is labelled CONSTRUCTED.

## 1. Executive summary

The delivery report (`docs/DELIVERY_2026-12-03_ROUTE_C.md` §6)
states both "8 EXACT, 3 APPROXIMATE, 4 UNAVAILABLE" and "The
five RECORDED (pre-fix) measurements are all APPROXIMATE under
D-15", while its table lists four of the original five as EXACT
(ACT APPROXIMATE; Pnut, JOB, ABR, GROKTIMUS EXACT). Both
statements are true — about different records — and the table
contains exactly one wrong classification.

- **The §6 sentence is true about the RECORDED records.** The
  five 2 Dec recorded `RouteCResult` dicts
  (`evidence/route_c_live_20261202/*.json`) have
  `vault_evidence: null`, the limitation "NOT proven exact", and
  no on-chain-last proof or intervening-event walk. Run through
  the classifier as saved, all five return APPROXIMATE
  (`intervening_activity_unchecked`,
  `lp_event_risk_unbounded`) — VERIFIED by direct run (§5.1).
  D-15's own last paragraph says the same.
- **The table classifies the CORRECTED records.** Its L(T)
  column shows the corrected values ($749,581 / $93,302 /
  $131,860 / $3,802,283 / $84,454), but carries no
  record-version label — so a reader has no way to tell the
  sentence and the table are about different records (§4).
- **The table was assembled by hand, never produced by the
  classifier.** `scripts/validate_route_c_sample.py` (71 checks)
  never calls `classify_measurement`; the new-pool
  `*_routec.json` files carry `vault_evidence: null` and no
  intervening-evidence fields. The table's classifications are
  judgements synthesised from the investigation/validation
  reports (§5.1).
- **One classification in the table is wrong: A1 CLAUDIA,
  EXACT → APPROXIMATE.** Its side gap is 2.539%, above D-15's
  2% EXACT limit (`classifications.py`
  `SIDE_GAP_EXACT_MAX_PCT`; the saved `data_quality` is itself
  `"large_side_gap"`). The classifier on the evidence-backed
  construction returns APPROXIMATE `["large_side_gap"]`
  (valuation uncertainty ~±$836, ~1.27%). No other table row
  changes. Two EXACT definitions were in play (§4, link 4):
  D-15 gates on the side gap; track (b)'s working definition
  notes valuation uncertainty without gating on it. A1 is EXACT
  under track (b)'s definition and APPROXIMATE under D-15's.
- **Corrected tally: 7 EXACT / 4 APPROXIMATE / 4 UNAVAILABLE**
  (was 8/3/4). EXACT-eligible: JOB, ABR, GROKTIMUS, Pnut,
  CATE (A2), ANSEM (A3), KarenBench (M4). APPROXIMATE: ACT
  (same-second, ~$3 bound), A1 (gap 2.539%), M3 Chadmas
  (corrected $32,070.13, gap 3.43%), I5 ABR-duplicate (corrected
  ~$0.00028, targeted walk, dust gap 52.913%). UNAVAILABLE:
  L1 OTIME, L2 FOMOGUY (LaunchLab, re-measurement REFUSED),
  X1 ACT/USDC (CoinGecko 400, no boundary trade), I4
  KarenBench curve (bonding curve, re-measurement REFUSED).
  Full per-pool detail is §3; the tally and eligibility list
  are §7; the before/after is the Appendix.
- **Rule change (v2026-12-03.2, D-20):** the classifier could
  not represent a *partial* intervening check (I5: 103 of
  16,695 in-window signatures classified) or bind a
  classification to one record version. It now can:
  `intervening_check_partial` → APPROXIMATE, and
  `attach_classification` stamps a `classification_record_id`
  with `classification_matches_record` to check it. The
  deposit-detection rule work stays with track (b) of this
  milestone (see §6.3); this track did not duplicate it.

**Founder qualification (B) — carried, not resolved.** The
founder's review (3 Dec 2026 ~05:23 WAT) accepts D-16 only WITH
QUALIFICATION and directs, on LP deposits: do not silently
classify a measurement EXACT merely because no deposit was
found; if deposit-detection completeness cannot be
demonstrated, the classification must remain APPROXIMATE or
UNAVAILABLE. No in-window deposit was found in any of the 15
pools, so deposit detection in-window is UNVERIFIED. The 7
EXACT verdicts below are issued under D-15 as written — where
coverage is exhaustive, deposit absence is established by
per-tx delta classification (same-sign shapes are flagged
LP-like, as the I5 withdrawal demonstrates), not merely by "no
deposit was found" — but they are issued WITH this
qualification attached (§5.7): they do not claim
deposit-detection completeness, and if track (b)'s sequenced
deposit-detection work (founder's step 2, after this step 1)
shows delta classification insufficient for deposits, or the
founder so directs, the EXACT set must be revisited. This
reconciliation does not resolve issue (B); it records it.

## 2. Method, record versions, and evidence inventory

1. **No saved corrected measurement exists for any pool.** The
   corrected originals exist only as totals + side gaps
   (`evidence/route_c_accuracy_20261202/SUMMARY.json`) and, for
   ACT/Pnut only, raw boundary txs. The corrected M3/I5 exist
   only as correction files (`M3_correction.json`,
   `I5_correction.json`). The new pools' `*_routec.json` files
   carry no intervening-evidence fields at all (they were
   produced by the pre-fix measurement run). Every "corrected"
   classification in this report is therefore a CONSTRUCTED
   dict, labelled as such in the tests — the same honesty the
   existing evidence tests already practise.
2. **Two record versions per original pool, one of them
   unsaved.** The 2 Dec work produced a RECORDED measurement
   (minute-truncated boundary) and, hours later, a CORRECTED
   measurement (fixed-code live re-run). Only the recorded
   version was ever saved as a `RouteCResult` dict
   (`evidence/route_c_live_20261202/*.json`). The corrected
   version was saved only as totals + side gaps
   (`evidence/route_c_accuracy_20261202/SUMMARY.json`) and, for
   ACT/Pnut only, raw boundary txs. There is no saved corrected
   measurement dict for ANY pool, and therefore no saved
   classifier input or output for any pool's table
   classification. (D-18 records the same gap for prices.)
3. **What this track ran (VERIFIED, 3 Dec 2026).**
   `classify_measurement` on all five saved recorded dicts and
   all six saved new-pool `*_routec.json` files, and on
   CONSTRUCTED corrected dicts for all fifteen pools (§5.1);
   `identify_vaults` re-run offline on all saved boundary txs
   (recorded five + corrected ACT/Pnut + six new-pool
   boundaries + M3 corrected boundary); Decimal
   recomputation of recorded + net delta against
   corrected-boundary post-balances, and of the M3/I5
   corrected side gaps (§9). CoinGecko usage re-checked:
   **4,263 / 500,000** (one `/key` read by this track; was
   4,206 at synthesis — the +57 is other tracks' live test
   runs).
4. **The D-15 rules as applied (v2026-12-03.1).** EXACT
   requires: boundary verified as the on-chain-last
   vault-balance-changing transaction ≤ T; intervening activity
   checked with zero LP events and no unexplained changes;
   side gap ≤ 2%; staleness ≤ 300 s; vault evidence present.
   APPROXIMATE covers same-second ambiguity, a side gap above
   2%, a partial intervening check, and any unchecked
   intervening risk. UNAVAILABLE covers no vaults found, no
   boundary trade, or a refused re-measurement. Thresholds
   (side gap 2%, staleness 300 s) were NOT changed by this
   track (§6).
5. **Reading §3.** Each pool block covers the nine items from
   the assignment: (a) original recorded measurement; (b)
   current measurement; (c) on-chain-last verification; (d)
   intervening-event verification; (e) vault balance
   reconciliation; (f) vault identification
   (`identify_vaults`); (g) valuation evidence; (h)
   classification and reason under D-15 v2026-12-03.1; (i)
   EXACT-eligibility and sources. Pool codes: O01–O05 are the
   five originals; V01–V03, M3–M4, I4–I5, L1–L2, X1 are the
   ten new-pool validation codes from `expanded_validation.md`.

## 3. Pool-by-pool reconciliation

### 3.1 O01/ACT — APPROXIMATE (unchanged)

(a) **Recorded:** $744,055.85,
`evidence/route_c_live_20261202/ACT.json`, boundary
`4bxhFXv9…`, 2024-10-20T11:36:00Z, 39 s before T
(T = 2024-10-20T11:36:39Z). No classification was recorded at
the time; the dict carries `vault_evidence: null` and the
limitation "NOT proven exact". (b) **Current (CORRECTED):**
$749,580.66, boundary `3kBXwsNv…`, 2024-10-20T11:36:39Z = T,
slot 296675486, txIndex 953. Derived by fixed-code live
re-run (2 Dec); saved as a total + side gap in `SUMMARY.json`
and as the raw boundary tx
(`ACT_true_boundary_tx_3kBXwsNv.json`). No saved corrected
`RouteCResult` dict exists — the classification here is on a
CONSTRUCTED dict. (c) **On-chain-last: NO.** A later vault tx
`3aBoTf5i…` (txIndex 955, same slot and same second) follows
the boundary; its deltas are −1.44 SOL / +19,183 ACT
(~$229/side, ~$3 total). The corrected boundary is the last
trade at T only if the same-second ordering is taken from
txIndex, which is what the re-run did. (d) **Intervening:**
the (recorded boundary, T] window holds 415 vault
signatures: 392 failed, 23 successful, all trade-shaped after
the multi-hop correction (`ACT_remaining_correction.json`);
no LP event, no unexplained change. (e) **Reconciliation
(VERIFIED, Decimal):** recorded + net delta = post-`3aBoTf5i`
balances exactly: 2,359.327134464 SOL /
31,327,085.423652 ACT. Corrected-boundary post-balances:
2,360.769151818 SOL / 31,307,902.120603 ACT. (f) **Vault
identification:** `identify_vaults` re-run on the saved
boundary txs resolves `instruction_layout`, 1/1 candidates.
(g) **Valuation:** boundary trade's own prices; side gap
0.040%. The same-second ambiguity bounds the total at ~$3
(investigation §3, computed; §0 also states a looser ±~$10
bound — see §5.8). (h) **Classification: APPROXIMATE**
(same-second ambiguity, bounded ~$3). The recorded dict as
saved classifies APPROXIMATE
(`intervening_activity_unchecked`,
`lp_event_risk_unbounded`); the corrected construction
classifies APPROXIMATE on the same-second ground. (i)
**EXACT-eligible: NO.** Sources: `SUMMARY.json`,
`ACT_true_boundary_tx_3kBXwsNv.json`,
`ACT_same_slot.json`, `ACT_remaining_correction.json`,
investigation §§0/3/6.

### 3.2 O02/JOB — EXACT (unchanged)

(a) **Recorded:** $131,332.76,
`evidence/route_c_live_20261202/JOB.json`, boundary
`2CRiJWN7…`, 2026-10-28T19:12:04Z, 84 s before T
(T = 2026-10-28T19:13:28Z). No classification recorded at the
time; `vault_evidence: null`. (b) **Current (CORRECTED):**
$131,859.82, boundary `52uZBtUy…`, 2026-10-28T19:13:28Z = T,
slot 462590452. Fixed-code live re-run (2 Dec); saved as a
total + side gap in `SUMMARY.json`. No saved corrected
`RouteCResult` dict; corrected boundary raw tx NOT saved —
classification on a CONSTRUCTED dict. (c) **On-chain-last:
YES.** The corrected boundary is the last vault-affecting tx
≤ T. (d) **Intervening:** best-evidenced pool in the sample —
all 9 in-window signatures individually classified: 6 failed,
2 trade, 1 zero-delta (`2GgiM61TsYoQ…`). Zero LP events, no
unexplained change. (e) **Reconciliation (VERIFIED, Decimal):**
recorded + net delta = corrected-boundary post-balances
exactly: 637.333165221 SOL / 28,452,733.082291 JOB.
(f) **Vault identification:** `identify_vaults` re-run on the
saved recorded boundary tx resolves `instruction_layout`,
1/1 candidates. (g) **Valuation:** boundary trade's own
prices; side gap 1.450% (≤ 2%). (h) **Classification: EXACT**
— on-chain-last verified, intervening walk exhaustive with
zero LP events, gap within limit. The recorded dict as saved
classifies APPROXIMATE (unchecked at record time); the
corrected construction classifies EXACT. (i)
**EXACT-eligible: YES**, with the founder qualification (B)
attached (§5.7). Pool `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`.
Sources: `SUMMARY.json`, `JOB_remaining.json`,
investigation §6.

### 3.3 O03/ABR — EXACT (unchanged)

(a) **Recorded:** $3,804,022.21,
`evidence/route_c_live_20261202/ABR.json`, boundary
`5RtDEHfC…`, 2026-11-30T17:24:00Z, 56 s before T
(T = 2026-11-30T17:24:56Z). No classification recorded at the
time; `vault_evidence: null`. (b) **Current (CORRECTED):**
$3,802,282.52, boundary `4k9aLRuQ…`, 2026-11-30T17:24:39Z,
17 s before T. Fixed-code live re-run (2 Dec); saved as a
total + side gap in `SUMMARY.json`. No saved corrected
`RouteCResult` dict; corrected boundary raw tx NOT saved —
classification on a CONSTRUCTED dict. (c) **On-chain-last:
YES.** The 17 s staleness is immaterial once on-chain-last is
verified (no later vault tx ≤ T). (d) **Intervening:** 2
in-window signatures, both trade. Zero LP events, no
unexplained change. (e) **Reconciliation (VERIFIED, Decimal):**
recorded + net delta = corrected-boundary post-balances
exactly: 26,722.994884252 SOL / 659,062.392147 ABR.
(f) **Vault identification:** `identify_vaults` re-run on the
saved recorded boundary tx resolves `instruction_layout`,
1/1 candidates. (g) **Valuation:** boundary trade's own
prices; side gap 0.131%. (h) **Classification: EXACT.** The
recorded dict as saved classifies APPROXIMATE; the corrected
construction classifies EXACT. (i) **EXACT-eligible: YES**,
with the founder qualification (B) attached (§5.7). Pool
`5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb`. Sources:
`SUMMARY.json`, `ABR_remaining.json`, investigation §6.

### 3.4 O04/GROKTIMUS — EXACT (unchanged)

(a) **Recorded:** $84,529.29,
`evidence/route_c_live_20261202/GROKTIMUS.json`, boundary
`QAcR4QZM…`, 2026-11-30T22:22:00Z, 7 s before T
(T = 2026-11-30T22:22:07Z). No classification recorded at the
time; `vault_evidence: null`. (b) **Current (CORRECTED):**
$84,453.72, boundary `2k1ppZyT…`, 2026-11-30T22:22:07Z = T,
slot 475928310. Fixed-code live re-run (2 Dec); the true
boundary was found on page 2 of the trade walk — 148 trades
in the minute (`GROKTIMUS_pagination.json`). Saved as a total
+ side gap in `SUMMARY.json`. No saved corrected
`RouteCResult` dict — classification on a CONSTRUCTED dict.
(c) **On-chain-last: YES for balance-changing txs.** One
later vault tx at the same second (`55QVHGtn…`, slot
475928311) has exactly zero deltas (also `5Mn7bhxxfb…`).
The corrected boundary is the last vault-BALANCE-CHANGING tx
≤ T; D-15's "on-chain-last vault-touching" wording is
ambiguous on zero-delta txs — see §5.6. (d) **Intervening:**
21 in-window signatures: 3 failed, 18 successful (16 trade
+ 2 zero). Zero LP events, no unexplained change. (e)
**Reconciliation (VERIFIED, Decimal):** recorded + net delta
= corrected-boundary post-balances exactly:
577.166977807 SOL / 34,762,233.59232 GROKTIMUS.
(f) **Vault identification:** `identify_vaults` re-run on the
saved recorded boundary tx resolves `instruction_layout`,
1/1 candidates. (g) **Valuation:** boundary trade's own
prices; side gap 1.595% (≤ 2%). (h) **Classification:
EXACT.** The recorded dict as saved classifies APPROXIMATE;
the corrected construction classifies EXACT. (i)
**EXACT-eligible: YES**, with the founder qualification (B)
attached (§5.7) and the zero-delta wording caveat (§5.6).
Pool `2ubbtHUHAP2oQd9619SKz3nQCFXWSfLQYn4MoPNYQZJf`.
Sources: `SUMMARY.json`, `GROKTIMUS_pagination.json`,
`GROKTIMUS_remaining.json`, investigation §6.

### 3.5 O05/Pnut — EXACT, with coverage caveat (unchanged)

(a) **Recorded:** $100,495.57,
`evidence/route_c_live_20261202/Pnut.json`, boundary
`2FBzKFeK…`, 2024-11-01T15:05:58Z, 49 s before T
(T = 2024-11-01T15:06:47Z). No classification recorded at the
time; `vault_evidence: null`. (b) **Current (CORRECTED):**
$93,302.44, boundary `3e6oshYGGBtg…`, 2024-11-01T15:06:47Z
= T, slot 298927699, txIndex 76. Fixed-code live re-run
(2 Dec); saved as a total + side gap in `SUMMARY.json` and as
the raw boundary tx (`Pnut_true_boundary_tx_3e6oshYGGBtg.json`).
No saved corrected `RouteCResult` dict — classification on a
CONSTRUCTED dict. The −7.16% move is a real 49 s price crash
(token −14%, INFERRED). (c) **On-chain-last: YES.** (d)
**Intervening:** 62 successful in-window trades, 11 failed
(73 signatures). Coverage caveat (§5.5): only 1 of the 62
successful in-window txs is individually classified in saved
evidence; the rest are covered by the CoinGecko count match
(62 == 62) plus exact net reconciliation — not by per-tx
classification. Zero LP events found, no unexplained change
by those two checks. (e) **Reconciliation (VERIFIED,
Decimal):** recorded + net delta = corrected-boundary
post-balances exactly: 273.792058279 SOL /
85,117,097.336223 Pnut, confirmed against the saved raw tx.
(f) **Vault identification:** `identify_vaults` re-run on the
saved recorded and corrected boundary txs resolves
`instruction_layout`, 1/1 candidates. (g) **Valuation:**
boundary trade's own prices; side gap 0.118%.
(h) **Classification: EXACT**, with the coverage caveat
carried (§5.5). The recorded dict as saved classifies
APPROXIMATE; the corrected construction classifies EXACT.
(i) **EXACT-eligible: YES**, with the founder qualification
(B) attached (§5.7) and the coverage caveat. Pool
`4AZRPNEfCJ7iw28rJu5aUyeQhYcvdcNm8cswyL51AY9i`. Sources:
`SUMMARY.json`, `Pnut_true_boundary_tx_3e6oshYGGBtg.json`,
`Pnut_remaining.json`, investigation §§0/6.

### 3.6 V01/A1 CLAUDIA — APPROXIMATE (CORRECTED from EXACT)

(a) **Recorded:** none — A1 is a new-pool validation
measurement, not one of the five originals. The saved record
is the pre-fix measurement run's `*_routec.json`
(`evidence/route_c_validation_20261203/A1_routec.json`),
which carries `vault_evidence: null` and no
intervening-evidence fields. (b) **Current (MEASURED):**
$65,865.05, boundary `22BVhDQY…`, 01:43:51Z, 39 s before T.
Derived by the validation measurement run (3 Dec);
`A1_investigation.json` records the walk and valuation.
(c) **On-chain-last: YES.** The walk is exhaustive
(167/167 in-window signatures) and no later vault tx ≤ T
exists. (d) **Intervening:** exhaustive walk, 167/167
classified: 0 trade, 0 LP, 130 zero, 37 failed; 12
same-second signatures, 0 trade-shaped. Zero LP events, no
unexplained change. (e) **Reconciliation:** vault balances
reconciled to the boundary trade's post-balances;
`A1_investigation.json` records the vaults delta-matched.
(f) **Vault identification:** `identify_vaults` re-run on the
saved boundary tx resolves `instruction_layout`, 1/1
candidates. Mint data length 374 bytes (unusual); decimals
byte 44 reads 6, agreeing with the vaults — immaterial.
(g) **Valuation:** boundary trade's own prices; side gap
**2.539%** — above D-15's 2% EXACT limit. Valuation
uncertainty ~±$836 (~1.27%). (h) **Classification:
APPROXIMATE** `["large_side_gap"]` — the one correction in
this reconciliation. The delivery §6 table said EXACT; that
applied track (b)'s working definition (uncertainty noted,
never gated) instead of D-15's (§4, link 4; §5.2). The
classifier on the evidence-backed construction returns
APPROXIMATE. (i) **EXACT-eligible: NO.** Sources:
`A1_routec.json`, `A1_investigation.json`,
`expanded_validation.md` §0/§3, `SAMPLE.json` notes.

### 3.7 V02/A2 CATE — EXACT, with walk-verifiability caveat (unchanged)

(a) **Recorded:** none — new-pool validation measurement.
Saved record `A2_routec.json` (`vault_evidence: null`, no
intervening-evidence fields). (b) **Current (MEASURED):**
$325,756.07, boundary `2Jw4eCD…`, 16:32:43Z = T, 0 s.
Validation run (3 Dec); `A2_investigation.json`.
(c) **On-chain-last: YES** (boundary = T). (d) **Intervening:**
0 in-window signatures, 0 same-second newer. Walk
verifiability is the WEAKEST in the sample (§5.4): 5 full
pages / 5,000 signatures, `reached_boundary: false`, no
short-page exhaustion signal; the signature pages were NOT
saved (only `I5_walk_signatures.json` exists) and the walk
script is uncommitted scratch (`/tmp/validate_track_b/`).
Corroborated by a CoinGecko minute-window check (2 pages,
complete, 0 trades in (boundary, T]). Zero LP events by both
checks. (e) **Reconciliation:** vault balances reconciled to
the boundary trade's post-balances.
(f) **Vault identification:** `identify_vaults` re-run on the
saved boundary tx resolves `instruction_layout`, 1/1
candidates. (g) **Valuation:** boundary trade's own prices;
side gap 0.393%. (h) **Classification: EXACT**, with the
walk-verifiability caveat carried — kept EXACT, NOT
downgraded, because the CoinGecko corroboration closes the
window independently (§5.4). The saved `*_routec.json` as
saved classifies APPROXIMATE (no intervening evidence in the
file); the evidence-backed construction classifies EXACT.
(i) **EXACT-eligible: YES**, with the founder qualification
(B) attached (§5.7) and the walk-verifiability caveat. Pool
`HMzvsEEmtzHhvZNw9uwbaG85HCTmFnkbhzUx16cy7ca3`. Sources:
`A2_routec.json`, `A2_investigation.json`,
`expanded_validation.md` §0/§3.

### 3.8 V03/A3 ANSEM — EXACT (unchanged)

(a) **Recorded:** none — new-pool validation measurement.
Saved record `A3_routec.json` (`vault_evidence: null`, no
intervening-evidence fields). (b) **Current (MEASURED):**
$35,446.26, boundary `TZDYD2Z…`, 21:04:29Z, 79 s before T.
Validation run (3 Dec); `A3_investigation.json`.
(c) **On-chain-last: YES.** (d) **Intervening:** 0 in-window
signatures, 0 same-second newer; walk 2 pages / 47
signatures (short page — range exhausted). Zero LP events, no
unexplained change. (e) **Reconciliation:** vault balances
reconciled to the boundary trade's post-balances.
(f) **Vault identification:** `identify_vaults` re-run on the
saved boundary tx resolves `instruction_layout`, 1/1
candidates. (g) **Valuation:** boundary trade's own prices;
side gap 0.041%. (h) **Classification: EXACT.** The saved
`*_routec.json` as saved classifies APPROXIMATE (no
intervening evidence in the file); the evidence-backed
construction classifies EXACT. (i) **EXACT-eligible: YES**,
with the founder qualification (B) attached (§5.7). Pool
`FnzKY6x7entQ1eR3D225dQyT7ybfka4PskBMQhb8L3CC`. Sources:
`A3_routec.json`, `A3_investigation.json`,
`expanded_validation.md` §3.

### 3.9 M3 Chadmas — APPROXIMATE (unchanged)

(a) **Recorded:** none — new-pool validation measurement.
Saved record `M3_routec.json` (`vault_evidence: null`, no
intervening-evidence fields). (b) **Current (MEASURED then
CORRECTED):** measured $32,289.84, boundary `5CdTi3Yq…`,
txIndex 93 → corrected $32,070.13, last same-second trade
`2Nvk72EnJVoc…`, txIndex 169. Net deltas between the two:
−0.000039166 SOL / +13.450831 token, ~$0.003; repricing:
token −1.31% within the second; corrected balances = the last
trade's post-balances exactly. Unlike the originals, the
corrected prices ARE saved (`M3_correction.json`).
(c) **On-chain-last: NO for the as-measured boundary** — a
later same-second trade exists; the corrected boundary IS the
last same-second trade. (d) **Intervening:** 2 same-second
signatures, both trade-shaped; zero LP events. (e)
**Reconciliation:** corrected balances = last trade's
post-balances exactly (VERIFIED). (f) **Vault
identification:** `identify_vaults` re-run on the saved
measured boundary tx AND the corrected boundary tx resolves
`instruction_layout`, 1/1 candidates each. (g) **Valuation:**
corrected prices saved in `M3_correction.json`; corrected
side gap **3.429%** (recomputed, Decimal) — above the 2%
limit. (h) **Classification: APPROXIMATE** (boundary not
on-chain-last as measured; corrected gap above limit). The
saved `*_routec.json` as saved classifies APPROXIMATE; the
corrected construction classifies APPROXIMATE. (i)
**EXACT-eligible: NO.** Sources: `M3_routec.json`,
`M3_correction.json`, `M3_investigation.json`,
`expanded_validation.md` §3.

### 3.10 M4 KarenBench — EXACT (unchanged)

(a) **Recorded:** none — new-pool validation measurement.
Saved record `M4_routec.json` (`vault_evidence: null`, no
intervening-evidence fields). (b) **Current (MEASURED):**
$175,011.88, boundary `5zMXhCJC…`, 22:37:04Z = T, 0 s.
Validation run (3 Dec); `M4_investigation.json`.
(c) **On-chain-last: YES** (boundary = T). (d) **Intervening:**
0 in-window signatures, 0 same-second newer; walk 3 pages /
1,062 signatures (short final page — range exhausted). Zero
LP events, no unexplained change. (e) **Reconciliation:**
vault balances reconciled to the boundary trade's
post-balances. (f) **Vault identification:**
`identify_vaults` re-run on the saved boundary tx resolves
`instruction_layout`, 1/1 candidates. (g) **Valuation:**
boundary trade's own prices; side gap 0.808%.
(h) **Classification: EXACT.** The saved `*_routec.json` as
saved classifies APPROXIMATE (no intervening evidence in the
file); the evidence-backed construction classifies EXACT.
(i) **EXACT-eligible: YES**, with the founder qualification
(B) attached (§5.7). Pool
`8GhU9seoX3SkwthDMDz9gLnR8tasbsZjfYcMfXZtyUyL`. Sources:
`M4_routec.json`, `M4_investigation.json`,
`expanded_validation.md` §3.

### 3.11 I5 ABR-duplicate — APPROXIMATE (unchanged)

(a) **Recorded:** none — new-pool validation measurement.
Saved record `I5_routec.json` (`vault_evidence: null`, no
intervening-evidence fields). (b) **Current (MEASURED then
CORRECTED):** measured $115,741.13, boundary
`3zkApjCdhTvW…`, 86,187 s before T → corrected $0.00028,
via the remove tx `LQ1TSwTfM6Pm…`, 04:00:03Z
(−779.943253469 SOL / −10,095.465144 token; post-remove SOL
0.000000887 / token 0.000037). The as-measured record plus
the LP event classifies UNAVAILABLE; the corrected I5 must be
a NEW record keyed to the remove tx (record identity, §6).
(c) **On-chain-last: YES for the corrected record** — the
remove tx is the last vault-changing event ≤ T; the signature
walk is exhaustive (16,695 unique signatures, an extra page
per vault returning 0 further). (d) **Intervening:**
classification is TARGETED, not exhaustive: 103/16,695
signatures classified (first hour + newest + 100-sample: 98
zero, 2 failed, 0 trade, 0 LP). An endpoint check
corroborates: the newest-before-T pre-balances match the
post-remove balances to within 25 base units of token dust
(~$0.00007). Zero LP events found in the classified subset;
the remove itself is the LP event that defines the corrected
record. (e) **Reconciliation:** post-remove balances
0.000000887 SOL / 0.000037 token (dust); endpoint pre-balances
match to within dust (§3.11(d)). (f) **Vault identification —
`identify_vaults` REFUSED on the remove tx (fail-loud).**
The instruction layout binds non-vault accounts owned by
`ETfLmbhHYim6Q5VB3Auby3r9GyzqD2q7zUJQ4Xhcsdzt`; the
correction therefore used a known-address balance lookup, not
`identify_vaults`. The `route_c.py` comment claiming
deposit/withdraw share the swap vault slots does not hold for
this remove instruction. Recorded for track (a), not fixed
here — this track's code ownership is the classifier, and
`route_c.py` was not touched. (g) **Valuation:** scalar
prices saved in `I5_correction.json`; corrected side gap
**52.913%** (recomputed, Decimal) — a dust-scale artifact:
the side-gap concept breaks down when both sides are
~$0.0001 of dust. It does not drive the verdict (the partial
walk does), but a future rule revision should consider
exempting near-zero totals (§5.8). (h) **Classification:
APPROXIMATE** (`intervening_check_partial` +
`large_side_gap` + `stale_boundary` — over-determined). The
v2026-12-03.2 rule change (§6) exists so this verdict can be
represented: under v2026-12-03.1 the classifier had no input
for a partial walk (§5.3). (i) **EXACT-eligible: NO.**
Sources: `I5_routec.json`, `I5_correction.json`,
`I5_walk_signatures.json`, `I5_investigation.json`,
`expanded_validation.md` §3.

### 3.12 L1 OTIME — UNAVAILABLE (unchanged)

(a) **Recorded:** none — new-pool validation measurement;
no measurement was produced. (b) **Current:** NO
MEASUREMENT. `find_vaults` returned 0/0 candidates
(LaunchLab); re-measurement was REFUSED
(`remeasure_L1_L2_I4_20261203T041500Z.json`). A manual
boundary-time estimate of $2,109.65 exists (vaults
delta-matched, owner `WLHv2UAZm6z4`) — INFERRED, not proven;
it is not a measurement and is not classified. (c)
**On-chain-last:** UNKNOWN — no vaults established, so no
boundary trade exists to verify. (d) **Intervening:** not
checked — nothing to check against. (e) **Reconciliation:**
no vault balances to reconcile; the manual estimate's vaults
were delta-matched but not proven to be the pool's vaults.
(f) **Vault identification:** `find_vaults` 0/0; the
largest-balance heuristic fails for this pool. (g)
**Valuation:** manual estimate only; gap 88.38% — not a
measurement gap. (h) **Classification: UNAVAILABLE** (no
vaults, re-measurement refused). (i) **EXACT-eligible: NO.**
Sources: `L1_routec_failure.json`,
`remeasure_L1_L2_I4_20261203T041500Z.json`,
`expanded_validation.md` §3.

### 3.13 L2 FOMOGUY — UNAVAILABLE (unchanged)

(a) **Recorded:** none — new-pool validation measurement;
no measurement was produced. (b) **Current:** NO
MEASUREMENT. `find_vaults` returned 0/0 candidates
(LaunchLab); re-measurement was REFUSED
(`remeasure_L1_L2_I4_20261203T041500Z.json`). A manual
boundary-time estimate of $14,600.23 exists — INFERRED, not
proven; it is not a measurement and is not classified.
(c) **On-chain-last:** UNKNOWN — no vaults established.
(d) **Intervening:** not checked. (e) **Reconciliation:** no
vault balances to reconcile. (f) **Vault identification:**
`find_vaults` 0/0. (g) **Valuation:** manual estimate only;
gap 93.61% — not a measurement gap. (h) **Classification:
UNAVAILABLE** (no vaults, re-measurement refused). (i)
**EXACT-eligible: NO.** Sources: `L2_routec_failure.json`,
`remeasure_L1_L2_I4_20261203T041500Z.json`,
`expanded_validation.md` §3.

### 3.14 X1 ACT/USDC — UNAVAILABLE (unchanged)

(a) **Recorded:** none — new-pool validation measurement;
no measurement was produced. (b) **Current:** NO
MEASUREMENT. No boundary trade exists: CoinGecko
`trades/range` returned 400 (Meteora, USDC-quote — outside
the SOL-quote design). (c) **On-chain-last:** UNKNOWN — no
boundary trade. (d) **Intervening:** not checked.
(e) **Reconciliation:** no vault balances to reconcile.
(f) **Vault identification:** not reached — no boundary
trade to resolve vaults from. (g) **Valuation:** none.
(h) **Classification: UNAVAILABLE** (no boundary trade).
(i) **EXACT-eligible: NO.** Sources:
`X1_routec_failure.json`, `expanded_validation.md` §3.

### 3.15 I4 KarenBench curve — UNAVAILABLE (unchanged)

(a) **Recorded:** none — new-pool validation measurement;
no measurement was produced. (b) **Current:** NO
MEASUREMENT. No WSOL vault: `find_vaults` returned 0 SOL /
1 token (pump.fun bonding curve); re-measurement was
REFUSED (`remeasure_L1_L2_I4_20261203T041500Z.json`). A
manual boundary-time estimate of $7,610.10 exists (native SOL
85.665847311 + token vault `FvarTKmqEd2b…` 206,900,000) —
INFERRED, not proven; it is not a measurement and is not
classified. (c) **On-chain-last:** UNKNOWN — no vault pair
established; the boundary in the manual estimate is the
creation trade, 24 h stale. (d) **Intervening:** not
checked. (e) **Reconciliation:** no vault pair to reconcile.
(f) **Vault identification:** `find_vaults` 0 SOL / 1 token.
Mint data length 418 bytes (unusual); decimals byte reads 6
— immaterial. (g) **Valuation:** manual estimate only; gap
58.87% — not a measurement gap. (h) **Classification:
UNAVAILABLE** (no WSOL vault, re-measurement refused).
(i) **EXACT-eligible: NO.** Sources:
`I4_routec_failure.json`,
`remeasure_L1_L2_I4_20261203T041500Z.json`,
`expanded_validation.md` §3.

## 4. Root cause — how the contradictory statements arose

Six links, each verified against a named record. No single author
made a single error; the contradiction is the product of a missing
record identity, a manual table, and two different EXACT
definitions.

1. **Two record versions per original pool, one of them unsaved.**
   The 2 Dec work produced a RECORDED measurement (minute-truncated
   boundary) and, hours later, a CORRECTED measurement (fixed-code
   live re-run). Only the recorded version was ever saved as a
   `RouteCResult` dict (`evidence/route_c_live_20261202/*.json`).
   The corrected version was saved only as totals + side gaps
   (`evidence/route_c_accuracy_20261202/SUMMARY.json`) and, for
   ACT/Pnut only, raw boundary txs. There is no saved corrected
   measurement dict for ANY pool, and therefore no saved classifier
   input or output for any pool's table classification. (D-18
   records the same gap for prices.)
2. **The D-15 decision text itself states the recorded verdict
   without naming the record version in the delivery table.**
   D-15's last paragraph: "The five recorded (pre-fix) measurements
   are APPROXIMATE (intervening activity unchecked at record time)."
   The delivery report §6 copies that sentence into a section whose
   table shows CORRECTED values, with no column, footnote or label
   distinguishing recorded from corrected. A reader has no way to
   tell the sentence and the table are about different records.
3. **The table was assembled by hand, not produced by the
   classifier.** `scripts/validate_route_c_sample.py` recomputes
   arithmetic, decimals, vault reproduction, corrections and manual
   valuations (71 checks) — it never calls `classify_measurement`
   (VERIFIED: no `classif` reference in the script). The new-pool
   `*_routec.json` files carry `vault_evidence: null` and NO
   intervening-evidence fields at all (they were produced by the
   pre-fix measurement run), so running the classifier on them as
   saved returns APPROXIMATE for all six — including A2/A3/M4,
   which the table calls EXACT (VERIFIED by direct run, §5.1).
   The table's classifications are judgements synthesised from the
   investigation/validation reports, presented as "under track
   (c)'s rules (D-15)".
4. **Two different EXACT definitions were in play.** Track (c)'s
   D-15 rules require side gap ≤ 2% for EXACT. Track (b)'s working
   definition (`SAMPLE.json` notes; `expanded_validation.md` §0)
   defines EXACT as "boundary verified as the on-chain-last vault
   tx ≤ T AND no LP-shaped tx occurs in (boundary, T], up to the
   valuation uncertainty (half the side gap)" — valuation
   uncertainty is noted, never gated. A1 (gap 2.539%) is EXACT
   under track (b)'s definition and APPROXIMATE under D-15's. The
   delivery §6 claims the D-15 rules were applied; the A1 row
   applies track (b)'s instead. That is the one substantive error.
5. **The classifier could not have produced the table even if it
   had been run.** Two representational gaps (both fixed in
   v2026-12-03.2, §6): (i) no input for a *partial* intervening
   check — I5's corrected measurement would have classified EXACT
   if fed (checked, 0 LP, on-chain-last claimed) with its small
   measured gap, or UNAVAILABLE if fed the as-measured record
   (LP event present); neither is the table's APPROXIMATE, which
   rests on the walk being targeted; (ii) no record identity — a
   classification stamped on a recorded dict carried nothing
   tying it to that record version, so nothing in the machinery
   prevented the recorded-vs-corrected confusion the report
   exhibits.
6. **The tally propagated unchallenged.** D-16 repeats "8 EXACT, 3
   APPROXIMATE, 4 UNAVAILABLE" as VERIFIED, and the other track's
   D-19 (committed 3 Dec 2026 as `00d32cf`) cites the same 8/3/4
   as its evidence basis. Neither re-ran the classifier; both
   inherited the table. (D-16/D-19 are not rewritten here — see §8.)

**Which of the four candidate explanations in the assignment is
correct?** (1) The table contains incorrect classifications — YES,
exactly one: A1 EXACT → APPROXIMATE. (2) The statement about the
five originals refers to earlier records — YES: it refers to the
RECORDED (pre-fix) records, while the table classifies the
CORRECTED records. (3) Original and subsequently corrected
measurements were conflated — YES, by omission: same pool names,
no record-version label, no saved corrected records, no classifier
run to force the distinction. (4) Any other inconsistency — YES,
three more: the table is not classifier output at all (§5.1); the
classifier could not represent I5's partial walk (§5.3); and the
A2 walk's completeness is not verifiable from saved evidence
(§5.4). All are recorded below, not silently fixed.

## 5. Classifier findings (VERIFIED by direct runs)

All runs below were executed offline by this track against the
saved evidence (`.venv/bin/python`, `classify_measurement` from
`src/tailproof/liquidity/classifications.py`, rules v2026-12-03.1
before the §6 change, v2026-12-03.2 after).

### 5.1 The table is not classifier output

| Input | Classifier result |
|---|---|
| 5 recorded dicts, as saved (`route_c_live_20261202/*.json`) | All APPROXIMATE (`intervening_activity_unchecked`, `lp_event_risk_unbounded`) — this is the §6 sentence's referent, and it is correct. |
| 6 new-pool `*_routec.json` dicts, as saved (`vault_evidence: null`, no intervening fields) | All APPROXIMATE — A1/M3 also `large_side_gap`, I5 also `stale_boundary`. The table's EXACT for A1/A2/A3/M4 is NOT what the classifier returns on the saved records. |
| Constructed corrected dicts (investigation/validation records + evidence fields; method in the new integration tests) | ACT APPROXIMATE; JOB/ABR/GROKTIMUS/Pnut EXACT; A1 APPROXIMATE (`large_side_gap`); A2/A3/M4 EXACT; M3 APPROXIMATE; I5 APPROXIMATE; L1/L2/I4/X1 UNAVAILABLE. I.e. the corrected table, 7/4/4. |

The existing evidence tests (`test_classifications_evidence.py`)
already pin the five originals' corrected verdicts via constructed
dicts; the new integration tests pin all fifteen the same way.
What was missing was not the verdicts but a saved record to run the
classifier ON: no corrected `RouteCResult` exists, and the new-pool
`routec.json` files were never passed through
`attach_classification` with their walk evidence attached. The
experiment-runner wiring that would do this (D-15 integration
point) still does not exist; the eligibility gate built in this
milestone (`src/tailproof/experiments/eligibility.py`, track (c))
re-stamps via `attach_classification` and requires the evidence
fields present — it consumes the classifier, it does not replace
the missing measurement-side wiring.

### 5.2 A1 — the one wrong EXACT

On the evidence-backed construction (routec values + walk
findings), the classifier returns APPROXIMATE with the single
reason `large_side_gap` (gap 2.539190944536353325934677182% > 2%;
saved `data_quality` is itself `"large_side_gap"`). The 2% limit
is "recorded, not fitted" (D-15) and matches `route_c.py`'s
`large_side_gap` flag. Raising the threshold to accommodate one
pool would be fitting the rule to the data; the correction keeps
the rule and changes the label. Pinned by
`test_reconciliation_a1_is_approximate_not_exact` (integration)
and `test_reconciliation_a1_side_gap_over_2_pct_is_approximate_not_exact`
(unit), including the boundary case (gap exactly 2% is still EXACT).

### 5.3 I5 — the classifier could not represent a partial walk

Before v2026-12-03.2 there was no input distinguishing an
exhaustive walk from a targeted/sampled one. I5's corrected record
is the demonstration: the signature walk is exhaustive (16,695
sigs, extra-page check), but CLASSIFICATION is targeted (103
sigs). The table's APPROXIMATE rests on that targetedness. The new
`intervening_check_partial` field represents it; the corrected I5
construction now classifies APPROXIMATE with
`intervening_check_partial` among its reasons (as well as
`large_side_gap` from the 52.913% dust-scale gap and
`stale_boundary`). The field is deliberately narrow: it only fires
when the check actually ran (`intervening_check_performed=True`);
it does not change the unchecked verdict, and it is backward
compatible (absent = "not stated as partial" — the classifier
cannot audit exhaustiveness itself; callers MUST set it when the
walk was not exhaustive). The gate (`eligibility.py`) additionally
requires the key present for admission, so a targeted walk cannot
silently present as exhaustive at the gate either.

### 5.4 A2 — walk completeness not verifiable from saved evidence

A2's walk returned 5 full pages (5,000 signatures) with
`reached_boundary: false` and no short-page exhaustion signal —
the only walk in the sample without one. The signature pages were
not saved (only `I5_walk_signatures.json` exists) and the walk
script is uncommitted scratch, so completeness is UNKNOWN from
saved evidence. Mitigations that keep A2 EXACT: the boundary is AT
T (empty (boundary, T] window), and the CoinGecko minute-window
check (2 pages, complete) found 0 trades in (boundary, T]. The
caveat is a verifiability gap, not a contradiction, and A2 is NOT
downgraded on it. Recommendation (§8): future walks must save
their signature pages and the walk script must be committed; a
walk whose pages are not saved should not support an EXACT.

### 5.5 Pnut — per-tx coverage is thinner than the verdict implies

Only 1 of 62 successful in-window txs is individually classified
in the saved evidence; the rest rest on the CoinGecko count match
(62 == 62) plus exact net reconciliation. That argument is sound
(an LP event would be a 63rd successful vault tx with no CoinGecko
trade counterpart) but it assumes CoinGecko trade completeness for
the window — the same assumption the M3 case shows can fail in the
other direction (there CoinGecko HAD the trades and the SELECTION
was wrong). Pnut stays EXACT under D-15 as written; the coverage
is recorded here so a stricter future standard (per-tx
classification required for EXACT) knows exactly which pool would
move.

### 5.6 GROKTIMUS — a zero-delta tx after the boundary

One later vault signature exists at the boundary second
(`55QVHGtn…`, slot +1) with exactly zero vault deltas. The
corrected boundary is the last BALANCE-CHANGING vault tx ≤ T, but
not the last vault-touching signature. D-15's "on-chain-last
vault-touching transaction" is ambiguous on zero-delta txs; the
verdict is unaffected (balances identical), but the wording should
be tightened to "last vault-balance-changing transaction" at the
next D-15 revision.

### 5.7 Founder qualification (B) — deposit detection is UNVERIFIED

The founder's review (3 Dec 2026 ~05:23 WAT, recorded in
`MEMORY.md`) raises, alongside the classification contradiction
(issue (A), resolved here), issue (B): LP deposit detection
remains unverified — no in-window deposit was found anywhere, but
a detector that identifies withdrawals without demonstrated
deposit detection is incomplete; until established, a measurement
must not be silently classified EXACT merely because no deposit
was found; if completeness cannot be demonstrated, the
classification must remain APPROXIMATE or UNAVAILABLE. The
founder's sequence is (1) resolve the classification discrepancy
(this track), (2) close the LP deposit-detection gap (track (b)),
(3) lock D-17 + scoped pilot eligibility. This reconciliation is
step (1) and does NOT resolve (B).

What the walk evidence does and does not establish, per pool:

- The walks classify in-window vault transactions by pre/post
  balance DELTAS: trade-shaped (opposite signs), LP-like (same
  sign either direction), zero, failed. A deposit necessarily
  moves both vault balances up — the same shape class, opposite
  sign, as a withdrawal. The walk's sensitivity to that shape
  class IS demonstrated: it detected I5's remove (same-sign
  negative, twice over — endpoint AND walk) and flagged the ACT
  multi-hop tx as LP-shaped on deltas. So where coverage is
  exhaustive per-tx (JOB 9/9, ABR 2/2, GROKTIMUS 18/18 successful,
  A1 167/167, M3 same-second 2/2, A3/M4 0 in-window with exhausted
  walks), deposit absence is established by the same mechanism
  that established withdrawal absence — not merely by "no deposit
  was found".
- What is NOT established: no in-window deposit case has ever
  exercised the detector end-to-end (no pool in the sample has
  one), so deposit detection in-window is UNVERIFIED as a
  demonstrated capability. Where coverage is not exhaustive
  per-tx, deposit absence is not established at all: Pnut (1/62
  individually classified — count match + net reconciliation
  only), I5 (targeted — already APPROXIMATE, unaffected), A2
  (walk verifiability caveat, §5.4).
- The 7 EXACT verdicts are therefore issued under D-15 as written
  WITH this qualification attached: they assert the intervening
  walk found zero LP events and no unexplained changes, and they
  do NOT assert demonstrated deposit-detection completeness. If
  track (b)'s deposit-detection work shows delta-based
  classification is insufficient to establish deposit absence (for
  example, a deposit shape the delta classifier would miss), or
  the founder directs a stricter standard, the EXACT verdicts
  must be revisited — the fallback the founder states is
  APPROXIMATE or UNAVAILABLE. No rule change for
  deposit-completeness is made by this track (that is track (b)'s
  sequenced work, per the assignment); the dependency is recorded
  here and in D-20.

### 5.8 Other inconsistencies found while reconciling

- **No saved corrected measurement exists for any pool** (§2,
  item 1). The corrected originals exist only as totals + gaps;
  the corrected M3/I5 exist only as correction files; the new
  pools' routec files carry no intervening evidence. Every
  "corrected" classification in this report is therefore a
  CONSTRUCTED dict, labelled as such in the tests — the same
  honesty the existing evidence tests already practise.
- **ACT's error bound is stated two ways:** ~$3 on the total
  (investigation §3, computed; used by the evidence tests) vs
  ±~$10 (investigation §0, loose bound). Neither is re-derivable
  offline (D-18). The $3 figure is used here; the $10 is the
  looser statement of the same bound, not a second error.
- **I5's corrected side gap (52.913%) is a dust-scale artifact**
  (§3.11(g)): the side-gap concept breaks down when both sides
  are ~$0.0001 of dust. It does not drive the verdict (the
  partial walk does), but a future rule revision should consider
  exempting or redefining the gap for near-zero totals.
- **Track-label mismatch (cosmetic, for the coordinator):** this
  task assigns the reconciliation to "track (a)"; the eligibility
  gate (`eligibility.py`, committed as `00d32cf`) calls the same
  work "track (b)'s reconciliation". Substance matches exactly
  (rules v2026-12-03.2, D-20, `intervening_check_partial`,
  `classification_record_id`); only the label differs.
- **Deposit detection:** NO in-window LP deposit was found in any
  of the 15 pools, so deposit detection in-window remains
  UNVERIFIED (expanded_validation §3(3)). That is track (b)'s
  rule work in this milestone, not this track's; this track makes
  no deposit-detection rule change and notes the dependency in
  D-20. (Withdrawals ARE verified: I5's remove, detected twice
  over.)

## 6. Rule changes (v2026-12-03.2, D-20)

File: `src/tailproof/liquidity/classifications.py`
(`CLASSIFICATION_VERSION` `"2026-12-03.1"` → `"2026-12-03.2"`).

1. **New APPROXIMATE reason `intervening_check_partial`:**
   `intervening_check_partial is True` (with
   `intervening_check_performed is True`) → APPROXIMATE. EXACT
   now requires the intervening check to have been exhaustive as
   attested by the caller. No existing verdict changes except
   through the new field: all pre-existing tests still pass
   (392/392 full suite, §9).
2. **Record identity:** new `measurement_record_id` input
   (caller-supplied stable id); `record_id_for(result)` derives
   `"<pool>:<boundary_tx_hash>"` (signature fallback) when no
   explicit id is given; `attach_classification` stamps
   `classification_record_id`; new `classification_matches_record`
   predicate reports whether a stamped classification still
   belongs to the record it sits on. A re-measurement (different
   boundary tx) breaks the match by construction.
3. **NOT changed:** the EXACT/APPROXIMATE/UNAVAILABLE thresholds
   (side gap 2%, staleness 300 s), the aggregation guard, the
   `require_exact` behaviour, and every D-15 rule as written. The
   A1 correction is a rule APPLICATION, not a rule change.
   `route_c.py` was not touched (the I5 remove-tx
   `identify_vaults` observation in §3.11(f) belongs to track (a)'s
   code and is recorded, not fixed, here).
4. **Coordination note:** the eligibility gate (track (c),
   committed `00d32cf`) was built against these rules before this
   report landed — it already pins v2026-12-03.2, requires
   `intervening_check_partial` present as a key, and re-stamps via
   `attach_classification`. Its docstring notes the D-20 entry did
   not exist yet when the gate was finalised; this report + D-20
   supply it. No file owned by another track was edited by this
   track.

## 7. Corrected tally and EXACT-eligible list

| Classification | Count | Pools |
|---|---|---|
| EXACT | **7** | JOB, ABR, GROKTIMUS, Pnut, CATE (A2), ANSEM (A3), KarenBench (M4) |
| APPROXIMATE | **4** | ACT (same-second, ~$3 bound), CLAUDIA / A1 (large side gap 2.539% — CORRECTED from EXACT), Chadmas / M3 (boundary not on-chain-last, corrected; gap 3.43%), ABR-duplicate / I5 (LP remove; targeted walk; dust-scale gap 52.91%) |
| UNAVAILABLE | **4** | OTIME / L1, FOMOGUY / L2 (LaunchLab, re-measurement REFUSED), ACT/USDC / X1 (no boundary trade), KarenBench curve / I4 (bonding curve, re-measurement REFUSED) |

**EXACT-only aggregation:** the 7 EXACT measurements above are
the only ones eligible for `aggregate_measurements()` /
`require_exact()` without loud opt-in. Their pools (for the
record): JOB `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`,
ABR `5ogNiNC1Qv7cDojsGgJnPUBGDfyW1g8n177FGjpi1UQb`,
GROKTIMUS `2ubbtHUHAP2oQd9619SKz3nQCFXWSfLQYn4MoPNYQZJf`,
Pnut `4AZRPNEfCJ7iw28rJu5aUyeQhYcvdcNm8cswyL51AY9i`,
CATE `HMzvsEEmtzHhvZNw9uwbaG85HCTmFnkbhzUx16cy7ca3`,
ANSEM `FnzKY6x7entQ1eR3D225dQyT7ybfka4PskBMQhb8L3CC`,
KarenBench `8GhU9seoX3SkwthDMDz9gLnR8tasbsZjfYcMfXZtyUyL`.
Why each is eligible: §3.2–3.5, §3.7, §3.8, §3.10 (vaults
identified unambiguously via `instruction_layout`, 1/1 candidates;
boundary verified on-chain-last as balance-changing; intervening
walk run with zero LP events and no unexplained changes; side gap
≤ 2%; valuation from the boundary trade's own prices). Caveats
carried with the list: Pnut's per-tx coverage (§5.5), A2's walk
verifiability (§5.4), GROKTIMUS's zero-delta same-second tx
(§5.6). Note the D-19 lock's consequence (track (c), committed):
pre-D-18 measurements (all fifteen pools — no saved boundary
`Trade`) are inadmissible at the eligibility gate until
re-measured with the Trade saved; EXACT-eligibility here is a
classification fact, not admission to the pilot.

## 8. What still needs the coordinator / founder

1. **Delivery report §6 table and D-16/D-19 tallies still say
   8/3/4.** This track does not own those files and did not
   rewrite them. The coordinator should correct the §6 table (A1
   EXACT → APPROXIMATE, tally 7/4/4) and note in D-16 and in
   D-19's evidence basis that their 8/3/4 tally is superseded in
   this respect by D-20. The D-19 scope lock itself (which pool
   types are in/out) is unaffected — the four UNAVAILABLE pools
   are exactly the out-of-scope types, and that part of D-19's
   evidence basis is untouched by this correction.
2. **D-20 entry now exists** (this track, appended after D-19);
   it supplies the decision the committed eligibility gate
   already references. The coordinator should confirm the D-20
   number (D-19 was taken by track (c)'s in-flight commit while
   this track was working) and the (a)/(b) track-label mismatch
   (§5.8).
3. **Evidence standard for future walks:** save the walk
   signature pages and commit the walk script. A2's walk cannot be
   re-verified offline because neither was saved. Future EXACT
   claims should not rest on unsaved walks.
4. **D-15 wording (next revision):** "on-chain-last
   vault-touching transaction" → "last vault-balance-changing
   transaction" (GROKTIMUS zero-delta case, §5.6); consider a
   side-gap exemption for near-zero totals (I5 dust case, §5.8).
   Neither change is made here — both need a decision, and neither
   changes any current verdict.
5. **Deposit detection in-window remains UNVERIFIED** (no
   in-window deposit exists in the 15-pool sample). That is track
   (b)'s work; if their rule change lands, the classifier's
   deposit handling should be re-checked against it.
6. **No corrected `RouteCResult` exists for any pool.** The next
   measurement run should save the full result dict (with
   `vault_evidence`, intervening evidence fields, and the boundary
   `Trade` per D-18) so the next reconciliation can run the
   classifier on saved records instead of constructing them.

## 9. Tests and verification runs

New tests (this track):

- `tests/unit/test_classification_reconciliation.py` — 11 tests
  (SYNTHETIC): (i) recorded-shape → APPROXIMATE; (ii)
  re-measured EXACT baseline + A1 gap 2.539% → APPROXIMATE with
  valuation-uncertainty check + gap-exactly-2% boundary; (iv)
  partial-check → APPROXIMATE, flag-is-what-changes-it, partial
  without a performed check stays unchecked; (iii) record-id
  stamping, explicit id, re-measurement breaks the match,
  unstamped/unidentifiable no-match, signature fallback.
- `tests/integration/test_classification_reconciliation_evidence.py`
  — 30 tests (HISTORICAL EVIDENCE / CONSTRUCTED as labelled in
  the file): corrected totals cross-checked against SUMMARY.json;
  recorded five → APPROXIMATE; corrected JOB/ABR/GROKTIMUS/Pnut
  → EXACT; corrected ACT → APPROXIMATE; A1 → APPROXIMATE (the
  correction); A2/A3/M4 → EXACT; corrected M3 → APPROXIMATE;
  corrected I5 → APPROXIMATE (partial + gap); L1/L2/I4/X1 →
  UNAVAILABLE; corrected tally 7/4/4 with the EXACT pool set;
  recorded vs corrected boundaries differ for all five originals
  + record-id non-match on carry-over.

Results (repo `.venv`, pytest, 3 Dec 2026):

- New reconciliation tests: **41 passed, 0 failed.**
- Classification subset (`pytest tests/ -k classification`):
  **121 passed, 0 failed.**
- Full suite (`pytest tests/ -q`): **392 passed, 0 failed**
  (two consecutive green runs; a first full run showed 12
  failures, all in `tests/test_eligibility.py`, which did not
  reproduce — that file was being edited and then committed by
  track (c) (`00d32cf`) mid-run; the file passes alone (41/41)
  and in both subsequent full runs. No failure in this track's
  files at any point.)
- Offline recomputation (`scripts/validate_route_c_sample.py`,
  unaffected by this track): **71 passed, 0 failed.**
- Direct classifier runs on saved records (§5.1) and
  `identify_vaults` re-runs on all saved boundary txs (§3):
  recorded + corrected ACT/Pnut + 6 new-pool boundaries + M3
  corrected boundary all resolve `instruction_layout`, 1/1
  candidates; the I5 remove tx is REFUSED (fail-loud, §3.11(f)).
- Arithmetic re-verified by this track (Decimal, offline):
  recorded + net delta == corrected-boundary post-balances exactly
  for JOB/ABR/GROKTIMUS/Pnut; == post-`3aBoTf5i` for ACT (§3.1);
  M3 corrected gap 3.429%, I5 corrected gap 52.913%.

## Appendix — before/after (the only classification change)

| Pool | Before (delivery §6 table) | After (D-20, this reconciliation) | Reason |
|---|---|---|---|
| A1 CLAUDIA | EXACT | **APPROXIMATE** | Side gap 2.539% > 2% EXACT limit (D-15); `large_side_gap` |
| All other 14 pools | as tabled | unchanged | Verified against the records in §3 |

Tally before: 8 EXACT / 3 APPROXIMATE / 4 UNAVAILABLE. Tally
after: **7 EXACT / 4 APPROXIMATE / 4 UNAVAILABLE.** No value
changed — only A1's label, on evidence that was in the record all
along.
