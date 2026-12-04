# Signal A Experiment — Manifest Amendment A (FINAL TEXT FOR FOUNDER VERIFICATION, 2026-12-04)

## February 1, 2026 Train-Only Pipeline Pilot

**Status: FINAL TEXT FOR FOUNDER VERIFICATION — not in force until the founder verifies it.**
**Parent manifest:** `research/signal_a/EXPERIMENT_MANIFEST_v1_2026-12-02.md` — **FROZEN (md5 `15015c330df341d91af6c4b85a7104a0`). This amendment does not edit v1; it adds a bounded pilot provision.** Any change to v1 itself still requires a new version; v1 must never be edited in place.
**What this is not:** this amendment is **not** v2. The future v2 (adopting Route C as the V/L source in place of Birdeye) is a separate, undecided matter (WS3 Decision 4, DEFERRED), pending the Birdeye-versus-Route C pilot subsample comparison. This amendment does not adopt Route C in the manifest.
**Basis:** WS3 Track 4 validation plan; frame settlement report (steps 1–3); founder decisions 4 Dec 2026.
**Governing $0 constraint:** Tailproof Track 4 proceeds on a strict $0 budget. No paid subscriptions, API plans, credits, infrastructure upgrades, purchases or unexpected usage charges. Nothing in this amendment authorises spending, account creation, or provisioning. If no defensible free independent population source or sustainable compute host exists, that is reported as a blocker, not worked around by weakening the completeness criteria.

## A. The seven approved conditions (founder, 4 Dec 2026)

1. **Pilot window: 1 February 2026 only.**
2. **Train cohort only.**
3. **Threshold exploration is train-only.**
4. **Any computed rates are pipeline diagnostics, not predictive-performance evidence.**
5. **The pilot verdict is INCONCLUSIVE on statistical power.**
6. **No Gate 1 evaluation is permitted.**
7. **The original February–April train / May–June validation / July–September untouched test structure remains unchanged.**

## B. Pilot frame

- **Scope: Tier 1 only** — Raydium AMM V4 `initialize2` + PumpSwap `create_pool`, SOL-quote pools, creation-event only. (Raydium decoder not built at the time of writing — the pilot can claim only the programs whose decoders exist at scan time, and must state which those are.)
- **Window: Sunday 2026-02-01T00:00:00Z – 2026-02-02T00:00:00Z** (one complete UTC day). Start slot **397,235,106** (VERIFIED via RPC `getBlockTime`). End slot: to be established by RPC `getBlockTime` binary search before the scan and recorded with its method — **not guessed**.
- **Cohorts:** the pilot day is train-cohort data. No validation or test data is used, touched, or evaluated in the pilot. Threshold exploration on the pilot day is train-only and does not touch validation or test data. A single train day cannot supply a train/validation/test split, and no test-cohort evaluation is performed on it.
- **Non-canonical rule (WS3 Decision 5, founder 4 Dec 2026, DECIDED):** non-canonical pools are excluded from the primary Tier 1 frame; counted and reported separately; sensitivity under the alternative inclusion rule is calculated and reported. Canonicality is determined by the deterministic predicate (`canonicality-predicate.md`); creator identity alone is not proof of canonical status.
- **Completeness:** the confirmed §2.3 formula applies to the pilot day — UTC calendar-day boundaries; per-program, per-day comparison; count discrepancy `r_d ≤ 2%` for every day; Jaccard `J_d ≥ 98%` for every day; five-field pool identity key (pool address, base mint, quote mint, slot, signature); full slot-by-slot coverage accounting; every discrepancy classified and published. Do not average away a failed day or program. A single-source day is a frame **candidate**, not a validated frame, until the cross-check passes (F2).

## C. Definitions unchanged

Signal definition (R = trailing-24h USD volume / USD liquidity at T; flag R > 50; secondary flag R > 50 AND unique traders < 100), observation time T = creation + 24h, outcome definitions O-A–O-D, migration censoring, exclusion rules, and evaluation metrics are **unchanged** from v1 §§3–6. The v1 §2 source table is unchanged by this amendment. (Route C as the V/L source is a prospective v2 matter, undecided, pending the Decision 4 subsample comparison.)

## D. What the pilot can and cannot prove

- **CAN prove:** (i) the frame pipeline end-to-end on a complete window (Old Faithful scan → decoded `create_pool` set → slot-by-slot coverage accounting → discrepancy classification against a cross-check source); (ii) the true 1 Feb creation count for Tier 1 programs (currently INFERRED ~4,300/day from October rates — the real February count is UNKNOWN); (iii) the per-pool measurement cost and EXACT-eligibility rate on real pilot-frame pools.
- **CANNOT prove Signal A.** Power (v1 §1, WS3 §6.2 E1): the manifest needs ~1,500 flagged and ~1,500 unflagged pools in the test cohort. At a hypothetical 10% flag rate a single day yields ~430 flagged at most. **The pilot verdict on Signal A is therefore INCONCLUSIVE on power grounds, BY DESIGN** — not a failure of the signal and not a validation. Any computed flagged/unflagged rates are pipeline diagnostics only.
- **No Gate 1 evaluation is permitted on the pilot, in whole or in part.**

## E. Gates before the pilot runs (all must pass; none is waived by this amendment)

1. Host decision — T0–T6 throughput investigation complete; Railway conditional investigation pending the founder's trial-credit check and benchmark approval. **Under the $0 constraint, no Railway spend, provisioning, or benchmark run is authorised; only $0 feasibility work (e.g. local peak-RSS measurement) may proceed.**
2. Decoders built and IDL-verified — Raydium AMM V4 `initialize2`; pump.fun `migrate` / `migrate_v2` for lineage.
3. Checkpoint / resume demonstrated (T6).
4. Cross-check source chosen (QuickNode feasibility investigation delivered) and run for the same day. **Under the $0 constraint, no QuickNode plan, account, or credit spend is authorised; a free independent cross-check source must be found, or the absence is reported as a blocker.**
5. Canonicality predicate implemented per the predicate document.
6. CoinGecko freeze — no live CoinGecko calls or OHLCV probes until explicitly lifted (WS3 Decision 7: freeze lift NOT APPROVED). The pilot does not lift the freeze.

**The pilot remains conditional on the infrastructure, enumeration and measurement gates. Approval of this amendment does not authorise the pilot run.**

## F. Explicit non-claims

No claim about "Solana tokens", "pump.fun launches", or "memecoins" generally; no claim about LaunchLab, CPMM, CLMM, Meteora, bonding curves, or non-SOL-quote pools; no claim that the pilot frame is the complete Solana creation population; no performance claim of any kind. The only permissible claim is the pipeline / diagnostic one in §D. The 427-pool October set remains a labelled pilot only, never Feb–Sep and never a complete day; the +74 CoinGecko discrepancy remains unattributed and is not absorbed into any dataset.

## G. Provenance and status

- Parent manifest: `research/signal_a/EXPERIMENT_MANIFEST_v1_2026-12-02.md` (frozen, unedited, md5 `15015c330df341d91af6c4b85a7104a0`).
- Basis: WS3 Track 4 validation plan (`~/workspace/tailproof-four-tracks/ws3-track4-validation-plan.md`); frame settlement report (`~/workspace/tailproof-four-tracks/frame-settlement/FRAME_SETTLEMENT_REPORT.md`); founder decisions 4 Dec 2026 (completeness formula confirmed; Decision 5 non-canonical; Decision 2 QuickNode; Feb 1 pilot amendment approved; CoinGecko central measurement source retained; Railway conditional investigation; Yellowstone endpoint verification first); $0 governing constraint (effective 4 Dec 2026).
- **Status: FINAL TEXT FOR FOUNDER VERIFICATION.** Intended repo location on verification: `research/signal_a/EXPERIMENT_MANIFEST_v1_AMENDMENT_A_2026-12-04.md` (proposed filename — founder to confirm). Not in force until the founder verifies the text. Placement in the repo is a separate step requiring founder approval; verification of the text does not by itself authorise the pilot run.
