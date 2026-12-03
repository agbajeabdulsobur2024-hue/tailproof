# Tailproof — Measurement Integrity Audit and D-17 Lock: Delivery Report

**Date:** 3 Dec 2026 (founder review ~05:23 WAT; work completed the
same morning)
**Mission:** resolve the founder's two measurement-integrity issues from the
Route C milestone review, lock D-17, and prepare the experiment-runner
integration. Audit and correction milestone — NOT permission to start the
Signal A backtest or the historical population extraction.
**Budget:** $0 spent. No purchases, subscriptions, paid datasets, no new
accounts. No Scout code, config, VPS, services or automations touched.
No credentials in the repo.
**Repo:** `~/workspace/tailproof/`, branch `main`, remote
`git@github.com:agbajeabdulsobur2024-hue/tailproof.git` (private).
**Founder decisions carried in:** multi-hop correction ACCEPTED (fail-loud
must remain); I5 correction accepted as a CRITICAL finding; D-16 accepted
WITH the qualification that the eight EXACT classifications were not
independently established; D-17 scope approved as a pilot boundary;
Signal A experiment NOT yet authorised to consume these measurements.

Labels: **VERIFIED** (ran it / read the primary source),
**INFERRED** (follows from verified facts; what would confirm it is
stated), **UNKNOWN** (cannot be established).

---

## 1. Classification discrepancy — root cause and corrected reconciliation

**File:** `research/signal_a/classification_reconciliation.md`
(track (a), 1,052 lines, §§1–9 + appendix; commit `b4f54a1`).

**Root cause (VERIFIED).** Both contradictory statements in the Route C
delivery report §6 were true about **different records**:

1. Two record versions exist per original pool. RECORDED (2 Dec,
   minute-truncated T) saved as `RouteCResult` dicts in
   `evidence/route_c_live_20261202/*.json` (`vault_evidence: null`,
   "NOT proven exact"). CORRECTED (2 Dec, fixed-code live re-run) has
   **no saved `RouteCResult` dict for any pool** — only totals + side
   gaps in `evidence/route_c_accuracy_20261202/SUMMARY.json` and raw
   boundary transactions for ACT + Pnut only.
2. The §6 sentence ("the five RECORDED measurements are all
   APPROXIMATE under D-15") is TRUE about the RECORDED records — the
   classifier on the saved dicts returns APPROXIMATE for all five.
   The table classifies the CORRECTED records (its L(T) column shows
   corrected values) with **no record-version label**.
3. The table was assembled by hand and never produced by the
   classifier: `scripts/validate_route_c_sample.py` (71 checks) never
   calls `classify_measurement`, and new-pool `*_routec.json` files
   carry no intervening-evidence fields.
4. Two EXACT definitions were in play: D-15 gates EXACT on side gap
   ≤ 2%; track (b)'s working definition noted valuation uncertainty
   without gating on it.
5. The classifier could not have produced the table anyway: no input
   for a partial intervening check (I5) and no record identity.

**The one substantive correction: A1 CLAUDIA EXACT → APPROXIMATE.**
Side gap 2.539% > 2% D-15 limit (the saved `data_quality` field is
itself `"large_side_gap"`). Valuation uncertainty ~±$836 (~1.27%).
Recorded as a dated before/after correction in the reconciliation
report appendix and in D-20; the old value is preserved. No other row
changes at the D-20 stage.

**Corrected tally at D-20: 7 EXACT / 4 APPROXIMATE / 4 UNAVAILABLE**
(was 8/3/4). EXACT: JOB, ABR, GROKTIMUS, Pnut, CATE (A2), ANSEM (A3),
KarenBench (M4). APPROXIMATE: ACT, A1, M3 Chadmas, I5 ABR-duplicate.
UNAVAILABLE: L1, L2, X1, I4. Per-pool 9-field blocks (§3.1–§3.15)
cover recorded vs current measurement, on-chain-last verification,
intervening-event verification, vault balance reconciliation
(recorded + net delta == corrected post-balances exactly,
Decimal-verified, for JOB/ABR/GROKTIMUS/Pnut), vault identification
(`identify_vaults` re-run: `instruction_layout`, 1/1 candidates on
all saved boundary transactions), valuation, classification + reason,
EXACT-eligibility, and sources.

**Rules v2026-12-03.2 (D-20):** new APPROXIMATE reason
`intervening_check_partial` (partial walk → APPROXIMATE; I5);
record identity (`measurement_record_id` input, `record_id_for`,
`attach_classification` stamps `classification_record_id`,
`classification_matches_record` predicate). Thresholds unchanged
(gap 2%, staleness 300 s); aggregation guard unchanged; `route_c.py`
untouched; D-15 as written unchanged. A1 is a rule *application*,
not a rule change.

**Two further findings from the reconciliation.** (a) I5's remove
transaction is REFUSED by `identify_vaults` (fail-loud; the layout
binds non-vault accounts owned by
`ETfLmbhHYim6Q5VB3Auby3r9GyzqD2q7zUJQ4Xhcsdzt`) — the I5 correction
used known-address lookup; the `route_c.py` comment claiming
deposit/withdraw share the swap vault slots does not hold for this
remove instruction. Recorded, not fixed by track (a); corrected by
the synthesis fix commit (see §5). (b) No in-window LP deposit was
found in any pool — deposit detection in-window remains UNVERIFIED;
that is the subject of §2.

**Track (a) disclosure:** an intermediate write overwrote the
reconciliation report file, losing its front matter (§§1–3, title
through the §3.5 pool blocks). Track (a) rebuilt it from the verified
findings (cross-checked against `SUMMARY.json` and the passing
evidence tests, which encode the corrected values) and verified the
final file's structure, cross-references and contents before
committing. §§4–9 + appendix were unaffected. No evidence file was
modified.

## 2. LP deposit detection — investigation, real evidence, explicit limitations

**File:** `research/signal_a/lp_deposit_detection.md` (track (b),
commit `ee590ab`). Detector: `src/tailproof/liquidity/events.py`.
Rules v2026-12-03.3 in `src/tailproof/liquidity/classifications.py`.
Decision D-21.

**Q1 — how deposits are represented (VERIFIED for both programs).**

- PumpSwap deposit `3Vx2b7bCFLGYfDjoEG4N6UXYd5HHDFH5WzoPDZEqorQ1D1Y7vAGYQ65TbkR3555TcrfugMTDyujdBK6xKQhQQ1Ko`,
  slot 471377609, 2026-11-19T14:58:12Z (matches the CoinGecko `add`
  event to the second). Top-level instruction #4, 15 accounts, pool
  [0], **vaults [9]/[10]**, discriminator `f223c68952e1f2b6` =
  `sha256("global:deposit")[:8]`. Vault deltas: SOL +0.098232970 /
  token +1,182.558605 CLAUDIA; LP minted 0.172690638.
- Raydium AMM V4 deposit `4dA2R5u986jKnDHJ8rMKHBS1Vhd7DwvEmyCGmeHsTvm1htGxer5UJYWHpkPqQg3tMLhzUMkDy8yvB5z7ZMo5mNAg`,
  slot 476621420, 2026-12-02T15:37:11Z. Top-level instruction #3, 14
  accounts, pool [1], **vaults [6]/[7]**, first data byte 3. Vault
  deltas: SOL +0.498786386 / token +5,429.914974 ACT; LP minted
  0.294278068.
- Withdrawals VERIFIED for both: PumpSwap I5 remove `LQ1TSwTf…`
  (SOL −779.943253469 / token −10,095.465144); Raydium `mDHQT6Q2…`
  (SOL −0.063939954 / token −766.76534).

**Q2 — vault-affecting transaction types: the central finding is a
VERIFIED blind spot in shape-only classification.** Two real A1
transactions contain a genuine LP instruction hidden by net
trade-shaped deltas: `28EmYgXM…` (buy+deposit, 0.089486704 LP
minted) and `3RPrzZe8…` (withdraw+sell, 0.089486704 LP burned).
Historical L(T) *values* are unaffected (net deltas reconcile), but
historical "zero LP events" *claims* are weaker than stated. The new
`events.py` classifier is discriminator-first:
`deposit` / `withdrawal` / `trade` / `fee_claim` / `mixed` /
`creation` / `zero_delta` / `failed` / `unknown`. LP layouts are
**not** the swap layouts (PumpSwap [9]/[10] vs [7]/[8]; Raydium
[6]/[7] vs [4]/[5] or [5]/[6]) — the `route_c.py` comment claiming
shared vault slots is **VERIFIED FALSE for both programs** (corrected
in the synthesis fix commit, §5). Fee claims: PumpSwap fees settle
inside swaps (VERIFIED); standalone PumpSwap fee pull UNKNOWN;
Raydium `WithdrawPnl` byte 7 INFERRED, no live transaction observed.
Failed transactions cannot change vault balances (VERIFIED).
CoinGecko `liquidity_events` undercounts LP events (4 listed vs 8
LP-mint signatures for A1).

**Q3 — uncovered paths.** Jupiter deposits do not exist (swaps only,
INFERRED); nested-CPI and multi-instruction deposits are covered by
construction (swap pattern VERIFIED on the JOB boundary transaction;
nested deposit itself synthetic-only); direct SPL transfer to a vault
→ `unknown` → UNAVAILABLE, never silently a trade (synthetic test).
The LP-mint list is the feasible deposit cross-check for hot pools
but needs per-transaction classification (it contains listings, bot
transactions, failed attempts).

**Q4 — walk reliability.** Raydium vault walk VERIFIED to surface the
deposit (page 5 of 1,000, txIdx 313). Ordering is (slot,
transactionIndex); `until` is exclusive. PumpSwap vault walk to the
deposit **not completed in-session** (~105,000 signatures ≈ 105 pages
for a hot pool); membership INFERRED from accountKeys; LP-mint route
VERIFIED (1 call, 8 signatures). Public-RPC burst failures
(`IncompleteRead`, `RpcTransportError`) are normal — walks need
walk-level retries and a recorded completeness outcome.

**Q5 — incomplete history → EXACT.** Before this track, yes in
principle — the classifier trusted `intervening_check_performed`
blindly with no completeness field. After v2026-12-03.3, no:
incompleteness downgrades (proven by tests).

**Q6 — rule change v2026-12-03.3 (D-21).** (1) Deposit-detection
gate — EXACT requires `deposit_detection_verified=True`
(program-level attestation: a real deposit transaction classified by
the discriminator-aware classifier) or the empty-window exemption
(no in-window vault transaction at all); otherwise APPROXIMATE
`deposit_detection_unverified`. (2) Walk-completeness gate —
incomplete/absent → APPROXIMATE; contradictory → UNAVAILABLE.
(3) `fee_claim` / `collect_fee` / `mixed` / `mixed_lp` count as LP
events.

**Before/after (computed programmatically from track (a)'s
reconciliation constructions; values unchanged — labels only).**
D-20 baseline 7 EXACT / 4 APPROXIMATE / 4 UNAVAILABLE →
**0 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE.** The seven EXACTs
(JOB, ABR, GROKTIMUS, Pnut, A2, A3, M4) become APPROXIMATE
(`walk_completeness_unverified`, `deposit_detection_unverified`);
ACT, A1, M3, I5 stay APPROXIMATE (reasons grow); L1, L2, X1, I4
stay UNAVAILABLE. Restoration path (D-21): attach
`walk_complete=True` (where proven in the investigation record)
plus either `deposit_detection_verified=True` with a
discriminator-aware re-check of the saved in-window transactions,
or the empty-window exemption. D-19 already makes all fifteen
inadmissible until re-measured, so this changes recorded labels,
not cohort admission. No pool's classification was changed silently.

**Remaining limitations (explicit):** PumpSwap standalone fee pull
UNKNOWN; Raydium byte-7/byte-11 INFERRED; PumpSwap deposit walk
membership INFERRED; no nested-CPI deposit observed in the wild;
PumpSwap inner instruction `e445a52e51cb9a1d` name UNKNOWN; no
CPMM/CLMM; no production walk driver yet (classifier + walk checks
exist; the driver that records walk completeness per walk is
coordinator re-measurement work).

## 3. Final D-17 decision record

**Decision D-19** in `docs/DECISIONS.md` (track (c), commit
`00d32cf`) — the founder-approved D-17 scope lock. The
coordinator-drafted D-17 is preserved verbatim under a "SUPERSEDED
by D-19" banner; D-19 governs.

| Pool type | Pilot scope |
|---|---|
| Raydium AMM V4, SOL-quote | **IN SCOPE** |
| PumpSwap, SOL-quote | **IN SCOPE** |
| Raydium LaunchLab | **OUT OF SCOPE** |
| pump.fun bonding curves | **OUT OF SCOPE** |
| Meteora USDC-quote pools | **OUT OF SCOPE** |
| Raydium CPMM | **OUT OF SCOPE until independently investigated** |
| Raydium CLMM | **OUT OF SCOPE until independently investigated** |

Pilot boundary, not a permanent product limitation. EXACT-only
aggregation default remains mandatory. The Signal A experiment is
NOT yet authorised to consume these measurements. Founder rationale
quoted verbatim in D-19: "I would rather have two supported pool
programs with defensible measurements than claim coverage of the
entire Solana ecosystem with liquidity estimates we cannot reliably
reproduce." Propagated to `docs/ARCHITECTURE.md` §2b and
`docs/RESEARCH_STATUS.md`. No LaunchLab, bonding-curve, Meteora,
CPMM or CLMM support was implemented.

**Correction note:** D-19's evidence basis cited the 8/3/4 tally;
that tally is superseded (see §1–§2). A dated correction note was
added to the D-19 entry by the coordinator synthesis; the scope lock
itself is unaffected — the four UNAVAILABLE pools are still exactly
the out-of-scope types. The same correction was applied to D-16 and
to the Route C delivery report, the expanded validation report, and
`docs/RESEARCH_STATUS.md` (dated notes, original text preserved).

## 4. Experiment-runner integration — design and implementation status

**Integration point (VERIFIED by inspection, track (c)):**
`src/tailproof/experiments/runner.py::run_signal_a(records, manifest,
code_path, output_path)` passes `records` straight to
`signal_a.evaluate()` with **no admission check of its own**. There
was no call site where a pool is admitted to a cohort. The gate is
the new **`src/tailproof/experiments/eligibility.py::
admit_observations()` / `prepare_experiment_records()`**, which must
run **before** `run_signal_a`; only the returned `admitted` (EXACT)
records feed the runner, with the `AdmissionReport` kept as run
evidence. `runner.py` was deliberately **not modified**. Design
written into `docs/ARCHITECTURE.md` §3a.

**Implemented contracts (`eligibility.py`, exported from
`experiments/__init__.py`):**

- **D-19 scope:** only Raydium AMM V4 / PumpSwap SOL-quote admitted.
  Program read from explicit `pool_program`/`quote_asset` fields,
  else derived from `vault_evidence.pool_instructions` program ids +
  WSOL vault. LaunchLab, bonding curve, Meteora USDC-quote, CPMM,
  CLMM, unknown/unestablished programs → **rejected with explicit
  reason codes** (`unsupported_pool_program`,
  `unsupported_quote_asset`, `pool_program_not_established`,
  `program_conflict`, …). Every input is accounted for in exactly
  one of `admitted` / `included_non_exact` / `not_admitted` —
  nothing silently dropped.
- **EXACT-only default:** APPROXIMATE/UNAVAILABLE excluded by
  default (`non_exact_excluded_by_default`); opt-in requires
  `include_non_exact=True` + a non-empty reason (else
  `EligibilityError`), and opt-in records land in a separate
  `included_non_exact` ledger — `prepare_experiment_records`
  returns **only** EXACT records to the runner.
- **Evidence preserved:** admitted observations are re-stamped by
  `attach_classification()` (fresh classification under the current
  rules version) with `vault_evidence`, `boundary_trade`,
  `classification_version`, `classification_record_id`, and an
  `eligibility` stamp intact.
- **Event-verification evidence required — choice: REJECT, not
  downgrade.** The record must carry `intervening_check_performed`,
  `intervening_check_partial`, and `boundary_verified_onchain_last`
  as keys; absence → rejected (`missing_event_verification_evidence`).
  Presence (even `None`) is classified on its merits by the
  classifier. Rationale in code: absence is missing provenance about
  the measurement process, not a pool property. Track (c) also added
  `intervening_check_partial` to the required-evidence fields and
  pinned the verified rules version in tests; the gate imports
  `CLASSIFICATION_VERSION` dynamically, so it picked up
  v2026-12-03.3 automatically.
- **Boundary Trade (D-18):** `BoundaryTrade` record type (signature,
  block_timestamp, slot, block_time, both USD prices, amounts) with
  validation, `attach_boundary_trade()`, and `save_boundary_trade()`
  write-once persistence via `EvidenceStore`. Admission **requires**
  a valid saved boundary Trade (`REQUIRE_BOUNDARY_TRADE_RECORD =
  True`, flippable only by a new decision). **Consequence, stated
  explicitly:** no measurement so far carries one, so the gate
  currently admits nothing until re-measured data exists — fail-closed
  per D-18, not a bug; pre-D-18 measurements (all 15 validated pools)
  are inadmissible until re-measured, and existing measurements are
  not rewritten.

**Designed but NOT yet implemented (explicit):** measurement-side
Trade stamping — `attach_boundary_trade()` exists and is tested, but
`measure_boundary_liquidity` in `src/tailproof/liquidity/route_c.py`
does not yet call it; the `Trade` lives only transiently there. Live
cohort ingestion into the runner, any `run_signal_a` call on a real
cohort, and the Signal A backtest — none authorised (D-16, D-19).

**Tests:** `tests/test_eligibility.py` — 41 tests, all passing,
covering every contract (all five unsupported types, default
exclusion, opt-in with/without reason, evidence/version preservation,
BoundaryTrade save/validation, missing event-verification evidence,
partial-check handling, mixed-batch accounting, program-conflict,
program-id drift guard vs `route_c`).

## 5. New regression tests and full test-suite results

**New tests this milestone:**

- Track (a): `tests/unit/test_classification_reconciliation.py`
  (11, synthetic) + `tests/integration/
  test_classification_reconciliation_evidence.py` (30,
  historical-evidence / CONSTRUCTED as labelled).
- Track (b): `tests/unit/test_lp_deposit_detection.py` (38/38,
  offline; real-evidence + labelled-synthetic + rule tests,
  including "zero deposits found does not prove coverage").
- Track (c): `tests/test_eligibility.py` (41).

**The 50-failure incident (coordinator synthesis).** Track (b)'s
rules v2026-12-03.3 landed after the other tracks' tests were
written against v2026-12-03.1/2. The coordinator's independent full
run showed **50 failed, 380 passed** (20 in
`test_classifications.py`, 7 in
`test_classifications_evidence.py`, 4 in
`test_classification_reconciliation.py`, 11 in
`test_classification_reconciliation_evidence.py`, 8 in
`test_eligibility.py`). The rules were NOT weakened. The fix
(commit `9265147`, synthesis fix agent) followed a strict policy:
synthetic fixtures gained the two new required fields
(`walk_complete: True`, `deposit_detection_verified: True`) where
the fixture constructs a valid input to test a different rule;
real-pool expectations were changed to the new verdicts (0/11/4),
with reasons confirmed by running the classifier on each
construction (JOB/ABR/GROKTIMUS/Pnut and A2/A3/M4:
`["walk_completeness_unverified", "deposit_detection_unverified"]`;
ACT adds `"same_second_ordering_ambiguity"`; A1/M3 add
`"large_side_gap"`; I5:
`["large_side_gap", "intervening_check_partial",
"walk_completeness_unverified", "deposit_detection_unverified",
"stale_boundary"]`; L1/L2/X1/I4 stay UNAVAILABLE). No attestation
field was added to any real-pool record; no evidence file was
modified; the one permitted src/ change was the `route_c.py`
comment correction (LP layouts differ from swap layouts — see §2).
The pinned rules version in the eligibility tests was updated
2026-12-03.2 → 2026-12-03.3.

**Full-suite results (coordinator's independent runs):**

- Fix agent's run: **430 passed, 0 failed** (123.14 s).
- Coordinator's run: **429 passed, 1 failed** — the failure was
  `tests/integration/test_route_c_accuracy_live.py::
  test_live_vault_walk_net_delta_matches_investigation[JOB]`, a live
  public-RPC error; **passed on re-run (7.09 s)**. This is the same
  transient class seen in the previous milestone (a live test
  failing once on RPC flakiness, then passing). Suite is green: 430
  passed with the transient re-run.
- `scripts/validate_route_c_sample.py`: 71 passed, 0 failed.

**Commit-sweep disclosure (from track (b)):** track (b)'s
v2026-12-03.3 `classifications.py` edits were committed inside
`b4f54a1` ("Track (a): classification reconciliation…") together
with track (a)'s v2026-12-03.2 + D-20 work — the commit message
names only track (a), but the committed file already contains the
3.3 rules and the working tree was clean against it. History was
not rewritten; D-21 records this provenance.

## 6. Updated provenance, documentation, and commit hashes

**Commits this milestone (branch `main`):**

- `00d32cf` — Track (c): D-17 lock as D-19 + experiment-runner
  eligibility contracts (6 files).
- `b4f54a1` — Track (a): classification reconciliation — A1
  EXACT→APPROXIMATE, tally 7/4/4, rules v2026-12-03.2 + D-20
  (5 files; also contains track (b)'s v2026-12-03.3 code — see §5
  disclosure).
- `ee590ab` — Track (b): LP deposit detection investigation — real
  deposits for both programs, discriminator-first classifier, rules
  v2026-12-03.3 + D-21 (15 files, tree clean).
- `9265147` — Coordinator synthesis: fix test suite for rules
  v2026-12-03.3 (0 EXACT tally) + correct route_c vault-slot
  comment (6 files).
- Synthesis commit (this report, D-22, correction notes,
  provenance) — hash in §7 after push.

**Documentation updated:** `docs/DECISIONS.md` (D-19, D-20, D-21,
D-22; correction notes on D-16 and D-19; D-17 preserved verbatim as
superseded); `docs/ARCHITECTURE.md` (§2b scope table, §3a
integration design); `docs/RESEARCH_STATUS.md` (D-19 propagation,
tally corrections, eligibility-test count corrected 38 → 41);
`docs/DELIVERY_2026-12-03_ROUTE_C.md` (dated correction note, §6
tally superseded); `research/signal_a/expanded_validation.md`
(dated correction note, §6 tally superseded);
`research/PROVENANCE.md` (§7, this milestone's artifacts);
`research/signal_a/classification_reconciliation.md` (new);
`research/signal_a/lp_deposit_detection.md` (new);
`research/signal_a/experiment_runner_integration.md` — not created
as a separate file; the design is in `docs/ARCHITECTURE.md` §3a
per the repo's conventions.

**New evidence (write-once, under
`evidence/route_c_validation_20261203/`):** 11 new JSONs from track
(b) — Raydium/PumpSwap deposit and withdraw transactions, A1 LP mint
census, mixed buy+deposit / withdraw+sell transactions, failed
deposit, Raydium walk signatures (sha256s in
`research/signal_a/lp_deposit_detection.md`). No original evidence
rewritten; no historical classification erased (old values preserved
in the reconciliation appendix and in D-20/D-21).

## 7. Local/remote HEAD and clean-tree verification

**VERIFIED at push (coordinator, 3 Dec 2026):** local HEAD
`5b42e11` ("Coordinator synthesis: Measurement Integrity Audit +
D-17 lock — D-22, tally corrections, audit delivery report") =
`origin/main` `5b42e118c70728f19c8379b58241bbd7e5b00166` (confirmed
via `git ls-remote` and the GitHub API `list_commits`, which shows
`5b42e11` as the latest commit). Push went from `67fa2a3` to
`5b42e11` on `main`, fast-forward, no force. Tree clean after the
push except for this §7 fill-in, committed as the follow-up commit
below. Total commits on `main`: 19 (13 before this milestone + 6
new: `00d32cf`, `b4f54a1`, `ee590ab`, `9265147`, `5b42e11`, and this
§7 verification commit `1e8cab9`). Push used the dedicated GitHub-only key
via env var; the VPS key was never used for GitHub.

## 8. Remaining blockers and recommendation

**Remaining blockers.**

1. **No EXACT-eligible measurement exists.** The operative tally is
   0 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE. The pilot cohort
   cannot be admitted until re-measurement with complete walk
   evidence and saved boundary Trades restores EXACT eligibility.
2. **No production walk driver yet.** The classifier and walk checks
   exist; the driver that records walk completeness per walk (with
   signature pages saved) is re-measurement work.
3. **Measurement-side Trade stamping not implemented** (`route_c.py`
   does not yet call `attach_boundary_trade()`).
4. **Population frame** — principal blocker, unchanged.
5. **Multi-hop frequency at cohort scale UNKNOWN** (founder's next
   item 5).
6. **Public-RPC reliability at cohort scale untested** (burst
   failures are normal at walk scale; walks need walk-level retries).
7. **No independent reserve cross-check.**
8. **In-window LP deposit detection at cohort scale** — the
   detector exists and is VERIFIED on real deposits, but
   completeness across a full cohort walk is unproven until the
   re-measurement runs.
9. **Experiment-runner classification wiring** — contracts and gate
   implemented and tested; live cohort ingestion not built and not
   authorised.
10. **Remaining UNKNOWNs from track (b):** PumpSwap standalone fee
    pull; Raydium byte-7/byte-11 INFERRED; PumpSwap deposit walk
    membership INFERRED; no nested-CPI deposit observed in the wild;
    PumpSwap inner instruction `e445a52e51cb9a1d` name UNKNOWN.

**Recommendation.** The audit milestone's objectives are met: the
classification discrepancy is resolved against the actual records
(not by editing the report); deposit detection is investigated with
real evidence and the rules are now conservative enough that
unsupported EXACT results are impossible; D-17 is locked with
enforceable eligibility rules; the experiment-runner integration
point is designed with tests and cannot silently admit non-EXACT or
unsupported measurements; every result is traceable to its
underlying evidence; the suite is green (430 passed).

The founder's position stands and is strengthened: **the Signal A
experiment must not consume these measurements yet.** With zero
EXACT-eligible measurements, there is nothing admissible to consume.
The next engineering step is the re-measurement work — a walk driver
that records completeness per walk and saves signature pages, plus
measurement-side boundary Trade stamping — applied to the 15
validation pools first (the restoration path in D-21), so EXACT
eligibility can be earned back on evidence rather than assumed.
After that, in the founder's order: (5) multi-hop frequency survey,
(6) throughput/host decision. Do NOT build the Feb–Sep indexer yet.
Do NOT run the Signal A backtest yet. The $3,000 Bitquery purchase
remains off the table unless explicitly approved.

**Spend/usage:** $0. CoinGecko `/key` at synthesis: **4,480 /
500,000 used** (4,206 → 4,480 across the milestone; the increase is
live-test and probe calls).
