# Tailproof — Decisions

Recorded decisions only. Each entry names who decided, when, and what
it binds. Where documentation conflicts, the latest explicitly
approved decision governs — name the conflict. Decisions are not
reopened without a new explicit decision.

## D-01 — $0 budget (user, 2 Dec 2026 evening)

**Decision:** $0 total. No purchases, subscriptions, paid datasets,
no new accounts, no exceptions unless explicitly approved later.

**Consequences:** Birdeye Lite ($39/mo) is NOT approved. The $3,000
Bitquery 12-month dataset is NOT approved. Helius/Alchemy/Dune keys
are NOT approved (no accounts exist for them in this workspace).
$0 does not mean a weaker or misleading Tailproof — it means being
more disciplined about what can be proved with the resources
available. (The user's correction, accepted 2 Dec 2026: Birdeye Lite
had been presented as the obvious next step instead of carrying the
Bitquery-sample finding forward into the recommendation.)

**Context:** supersedes the broad "cheapest technically defensible
path" assignment issued the same evening (five investigations, eight
deliverables), which was stopped before delivering in favour of the
targeted $0 assignment (Bitquery sample → free RPC → comparison).

## D-02 — Frozen Signal A (user, via experiment manifest v1, 2 Dec 2026)

**Decision:** Signal A is frozen as R = trailing-24h USD volume /
USD liquidity at T = creation+24h, flag R > 50; secondary flag R > 50
AND unique traders < 100. Primary outcome O-A (severe liquidity
deterioration ≤50% of L(T) within 7d and still ≤50% at T+7d).
Cohorts: train Feb–Apr 2026, validation May–Jun 2026, test Jul–Sep
2026 (untouched). Thresholds frozen before the test cohort is touched.

**Rules:** the denominator stays liquidity — never FDV/market cap.
Never change the threshold, outcomes, or cohort boundaries without a
new manifest version; v1 must never be edited in place. Missing V or
L is recorded as missing, never imputed or treated as zero. A
substitute data source that changes the definition (e.g. daily OHLCV
volume instead of windowed volume) needs a manifest amendment, not a
silent swap.

**Open (not decided):** if the secondary flag (unique traders < 100)
proves unmeasurable at $0, the manifest could drop the secondary flag
and keep the primary R > 50 flag only. That is a founder decision,
NOT applied.

## D-03 — Route C as the measurement path (evidence, 2 Dec 2026)

**Decision (from the $0 free-path assignment's findings):** use Route
C for both halves of Signal A — CoinGecko `trades/range` (ISO dates,
cursor pagination) for V, and the boundary-trade + public-RPC
`getTransaction` hybrid for L(T). Do not use the Bitquery replay for
L(T) (failed the long-window test: −20.9% / +60.2% over 100 min). Do
not use CoinGecko's `reserve_usd` field as a liquidity source (ABR
flag: $3.5B reserve vs $3.2k FDV). Do not use the pure-RPC signature
walk except as a fallback for a single pool.

**Caveat (part of the decision):** Route C's L(T) is VERIFIED on five
pools by a consistency check (side gaps 0.04–1.59%), not by ground
truth. Its accuracy investigation (independent reserve comparison,
intervening LP events between boundary trade and T) is still open
and must land before Route C L(T) is presented as ground truth.

## D-04 — Trade-count survey verdict: YES, V fits the cap (evidence, 2 Dec 2026)

**Finding recorded as a decision input:** a full ~3,000-pool cohort
run fits the CoinGecko key's 500,000 calls/month cap — median scenario
55,500 calls (11.1%), mean scenario 100,179 (20.0%), p90 scenario
232,500 (46.5%); break-even cohort mean 165.7 pages/pool. Survey cost
was 3,384 calls (360 → 3,744 used). No R was computed in the survey.
The binding constraint is now the population frame, not V cost. Cost
options if the distribution turns out worse (smaller cohort; split
across two months; per-pool pagination caps; pre-screening) are
listed in the survey report, not decided — the pagination-cap option
biases V for exactly the pools where the signal is most likely to
flag and needs a founder decision.

## D-05 — Route A one-day Old Faithful test (user, 2 Dec 2026 ~22:05 WAT)

**Decision:** prove Old Faithful works on one day before committing
to the full indexer build.

**Assignment:** 1 Oct 2026. Retrieve historical blocks from Old
Faithful; decode PumpSwap pool-creation instructions including inner
instructions and transaction versions; extract pool address, mints,
creation timestamp, signature; compare against the 427 Bitquery
`create_pool` records; classify every discrepancy (missing from Old
Faithful / missing from Bitquery / duplicate / decoding failure /
definition mismatch); verify block coverage and whether failed
transactions or incomplete blocks could omit records; report runtime,
storage, and engineering effort for Feb–Sep. Plus a time-boxed Dune
enumeration probe.

**Tightening (part of the decision):** the 427 Bitquery records are a
cross-check, not ground truth. A match establishes that the decoder
can reproduce that dataset's PumpSwap records for the tested day —
not that either source captured every pool.

**Decision rule:**
- Old Faithful passes → build the historical indexer.
- Old Faithful fails → investigate discrepancies before deciding
  fixability.
- Dune works → compare coverage/reliability vs Old Faithful.
- Neither works → use the 427-pool October cohort as an explicitly
  limited pilot, never presented as Feb–Sep.

**Still off the table:** the $3,000 Bitquery purchase, unless
explicitly approved.

## D-06 — Move to active development; repo and scope (user, 2 Dec 2026 ~22:05 WAT)

**Decision:** move Tailproof from feasibility research into active
development — establish the engineering foundation: reproducible
research infrastructure, tested CoinGecko client (ISO trades/range,
pagination, rate limiting, retries/backoff, checkpoint resume,
request accounting, never silent zero), Route C implementation +
accuracy investigation (especially intervening LP events between
boundary trade and T), versioned manifests, immutable evidence,
automated tests (synthetic fixtures for unit, real evidence for
integration), and population discovery starting with the Route A
one-day Old Faithful test.

**Out of scope (same decision):** chatbot, Telegram bot, MCP, Blink,
swaps, subscriptions, four-signal scoring, automated trading,
universal safety score. Stop and report at the end; do not expand
scope.

**GitHub (same decision, blocked — see D-07):** create a private
GitHub repo `tailproof` under `agbajeabdulsobur2024-hue`.

## D-07 — GitHub repo creation blocked; manual step needed (2 Dec 2026)

**Fact:** the private GitHub repo could not be created via the GitHub
App integration: **403 "Resource not accessible by integration" on
`create_repository`**, verified 2 Dec 2026. GitHub was checked the
same day: connected as `agbajeabdulsobur2024-hue` (ghostpen); no
`tailproof` repo exists under that account (three unrelated public
`tailproof` repos exist under other owners).

**Required step (user):** create the **empty private repo
`agbajeabdulsobur2024-hue/tailproof` on github.com** (or grant the
GitHub App repo-creation permission). Then, and only then, add the
remote and push:

```sh
git -C /home/hatch/workspace/tailproof remote add origin git@github.com:agbajeabdulsobur2024-hue/tailproof.git
git -C /home/hatch/workspace/tailproof push -u origin main
```

**Do NOT attempt any GitHub write** (no repo creation, no push) until
that manual step is done. Nothing else is blocked: all work in this
repo is local and reproducible. The local repo is on branch `main`
with no remote.

## D-08 — Leave the Signal A experiment INCONCLUSIVE for now (user, 2 Dec 2026 evening)

**Decision:** after the keyed Birdeye probes, leave the experiment
inconclusive. No Birdeye Lite upgrade, no spend. The probe evidence
and both connectors remain in place if revisited. (The user's call on
combining CoinGecko volume + Birdeye Lite liquidity and procuring a
population source is still pending; the $0 free-path work in D-03
proceeded instead under D-01.)

## D-09 — Validation gates to GO (validation report, 2 Dec 2026; founder's gates)

**Recorded as the standing bar, not yet met:** Tailproof moves from
CONDITIONAL GO to GO only when all five gates pass — (1) one validated
risk claim (Signal A beats the cohort base rate out-of-sample);
(2) a survivorship-bias-free creation-event population that
cross-checks; (3) keyed provider probes confirming depth on
old/inactive tokens; (4) identity resolution validated including
LaunchLab lineage; (5) a paying-segment test. Until Gate 1 passes,
Tailproof must not claim validated risk warnings. Until Gates 2–3
pass, it must not claim historical coverage it does not have. Until
Gate 5 passes, it has a product, not a business.

## D-10 — Trade-count survey random group reconsidered (founder, 3 Dec 2026)

The 427 Bitquery records cover ~2.2 hours, not a full day (proven by
the Old Faithful test, D-11). The survey's random group (28 pools
drawn from the 427) therefore describes a ~2.2-hour window's launches,
not a full day's. What survives: the cost-per-pool measurement
(median 17.5 pages, mean 32.4 pages) and the verdict that a 3,000-pool
cohort run fits the CoinGecko cap. What is now bounded: any claim
that the group represents a day's launches. The survey report itself
was NOT rewritten; the reconsideration is recorded here and in
`evidence/reports/trade-count-survey-ADDENDUM_2026-12-03.md`.

## D-11 — Old Faithful one-day test verdict (founder assessment, 3 Dec 2026)

Old Faithful is technically viable but operationally unproven at full
scale. VERIFIED: free public archive access, no payment or
credentials; decoder reproduced 12 known pool creations from real
blocks (smoke controls) and 14/14 on a 1,000-slot Old Faithful scan
with coverage audit passed; failed creation attempts identified;
partial scan found genuine PumpSwap creations missing from the 427.
NOT yet verified: complete one-day reconstruction; coverage across
all relevant programs; every instruction variant; Feb–Sep transfer
estimate accuracy. Describe Old Faithful as a promising, technically
demonstrated discovery method — NOT a completed population solution.
Decision rule applied: the method passes on the tested window, which
justifies building the historical indexer in principle — but the
measured throughput (1.37 slots/s from this VM; ~464 days for
Feb–Sep) means the build must wait for a founder decision on
compute/host. Do not spend weeks building an indexer before knowing
whether the necessary compute and bandwidth are obtainable at $0.
The 427-pool October cohort remains an explicitly limited pilot.

## D-12 — Dune probe closed (founder, 3 Dec 2026)

DO NOT create a Dune account. The no-new-accounts constraint stands
and must not be quietly weakened because another route became
difficult. Dune free access is view-only (0 credits, no query
execution, no API — verified from Dune's own docs); any enumeration
query needs an account. The probe stays closed at the view-only
finding. Revisiting needs an explicit change of decision.

## D-13 — Corrected L(T) values supersede the recorded values (track C, 3 Dec 2026)

The 2 Dec recorded L(T) values were NOT exact: the implementation
truncated T to minute precision for the CoinGecko `to` parameter,
missing 2–62 trades in the final partial minute. Corrected values
(verified live with fixed code): ACT $749,581 (was $744,056);
JOB $131,860 (was $131,333); ABR $3,802,283 (was $3,804,022);
GROKTIMUS $84,454 (was $84,529); Pnut $93,302 (was $100,496, a real
49-second price crash). Verdict: JOB/ABR/GROKTIMUS/Pnut exact L(T)
up to valuation uncertainty (~±0.8%); ACT an approximation with
bounded error (~$3 total). No LP event occurred in (boundary, T]
for any pool. The free-path report's recorded values are superseded
by the corrected values; the original report was NOT rewritten.
Route C accuracy for Signal A is therefore: promising, with the
accuracy question now answered for the five pools — the remaining
accuracy work is cohort-scale (multi-hop frequency, RPC reliability).
One open defect remains: `find_vaults` refuses multi-hop Raydium
routes (fail-loud, never wrong data).

## D-14 — Vault-identification method (track (a), 3 Dec 2026)

**Method, as recorded from track (a)'s code and diagnosis
(`research/signal_a/multihop_diagnosis.md`, commit `f4a3d6a`;
implementation in progress, uncommitted at time of writing):**
`identify_vaults(tx, pool_address, token_mint)` is layered and
fail-loud, never guessing a vault address and never using another
pool's balances:

- **Layer 1 — instruction layout (primary).** Scan top-level and
  inner instructions for a known AMM swap program (Raydium AMM V4
  `675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8`, PumpSwap
  `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`) whose pool
  position equals `pool_address`; take its two vault positions
  (Raydium: accounts[1] = pool, accounts[4]/[5] = vaults;
  PumpSwap: accounts[0] = pool, accounts[7]/[8] = vaults; which
  vault is SOL vs token is determined by balance mint, not
  position). Every pool-matching instruction must agree on the
  same vault pair. Each bound vault is verified in
  `postTokenBalances` (owner ∈ {pool, Raydium authority}, mint ∈
  {WSOL, token mint}, exactly one of each). The Jupiter
  top-level `SharedAccountsRoute` instruction must NOT be used for
  this: its account list concatenates both hops. Success → method
  `instruction_layout`.
- **Layer 2 — owner-unique (legacy, preserved).** If no swap
  instruction for the pool is found, the owner+mint scan is
  accepted only when it yields exactly one SOL vault and exactly
  one token vault. Success → method `owner_unique`.
- **Layer 3 — fail loud.** Conflicting layout instructions, layout
  vaults failing balance verification, ambiguous owner matches with
  no resolving instruction, missing balances, or an out-of-range
  account index raise `VaultIdentificationError`. Never take the
  first match.

**Return contract:** `identify_vaults` returns a
`VaultIdentification` (`pool`, `token_mint`, `method`,
`sol_vault`, `token_vault`, `pool_instructions`,
`candidate_sol_vaults`, `candidate_token_vaults`, `checks` — a
returned instance always has every check True). `find_vaults`
keeps its `(sol_vault, token_vault)` signature and delegates to
`identify_vaults`. `measure_boundary_liquidity` attaches the
identification as `RouteCResult.vault_evidence`, serialised by
`to_dict()` as a nested dict. Account indices resolve through
`resolve_account_keys` (`providers/solana_rpc/client.py`): static
`accountKeys` + `meta.loadedAddresses.writable` +
`meta.loadedAddresses.readonly`, in that order.

**Verified layouts (track (a), real transactions):** Raydium AMM V4
swap layout verified on the ACT multi-hop tx (both hops), the ACT
boundary tx and the Pnut boundary tx; PumpSwap layout verified on
the ABR, JOB and GROKTIMUS boundary txs. **NOT handled:** Raydium
CPMM/CLMM vault ownership and layouts are UNKNOWN (no CPMM/CLMM
transaction in repo evidence); a CPMM/CLMM boundary trade fails
loud. **UNKNOWN:** ALT ordering (no saved transaction uses loaded
addresses — verified: `loadedAddresses` key absent from all five
saved boundary transactions' `meta`); multi-hop frequency at
cohort scale.

**Status (3 Dec 2026, at track (c)'s finish): IN PROGRESS, NOT
VERIFIED.** The diagnosis is committed; the implementation is
uncommitted, and the working-tree code fails 6 live tests on the
ACT/Pnut boundary transactions (`VaultIdentificationError`: a swap
instruction names vault
`8tWSYcoMmRjYUGcUoXEesV6kU6U1ikYcjEuaWMjC9pg3`, which has no
`postTokenBalances` entry). Multi-hop coverage must not be claimed
until track (a) lands a fix and the suite is green.

## D-15 — Measurement classifications (track (c), 3 Dec 2026)

**Decision (rules, version `2026-12-03.1`, implemented in
`src/tailproof/liquidity/classifications.py`):** every Route C
measurement carries one of three outcomes, decided by
`classify_measurement()` over the measurement dict plus evidence
fields:

- **EXACT** — required transaction + vault evidence available; no
  unexplained intervening balance changes; both sides reconcile;
  valuation methodology sufficiently supported. Concretely: vaults
  identified unambiguously; boundary verified as the on-chain-last
  vault-touching transaction ≤ T; intervening activity checked with
  zero LP events and no unexplained changes; side gap ≤ 2%;
  valuation from the boundary trade's own prices. A stale boundary
  (> 300 s before T) does not downgrade an otherwise EXACT
  measurement when on-chain-last is verified.
- **APPROXIMATE** — a defensible estimate exists; a known limitation
  or uncertainty remains; the uncertainty is quantified or bounded
  where possible. Concretely: intervening activity not checked;
  same-second ordering ambiguity with a quantified error bound
  (the ACT case: ~$3 on the total); side gap > 2%; stale boundary
  without on-chain-last verification; duplicate boundary-trade
  record; valuation from a source other than the boundary trade.
- **UNAVAILABLE** — required evidence missing or contradictory;
  the system cannot safely establish liquidity at T. Concretely:
  no boundary trade / transaction, missing or unresolved vaults,
  ambiguous vault selection, vault mint/ownership/decimal
  mismatches, missing prices, missing side gap, an LP event in
  (boundary, T], an unexplained intervening change, or an ordering
  ambiguity with no error bound.

**Thresholds (recorded, not fitted):** side-gap EXACT limit 2%
(matches `route_c.py`'s `large_side_gap` flag); stale-boundary
limit 300 s (matches `route_c.py`'s `stale_boundary` flag).
Valuation uncertainty of the USD total is roughly half the side
gap (accuracy investigation §6).

**Rules (binding):** approximate/unavailable measurements must
NEVER silently enter the experiment as exact. `attach_classification()`
stamps the classification, reasons and rule version onto every
measurement in experiment output. `aggregate_measurements()`
computes totals over EXACT measurements only by default; including
non-EXACT measurements requires an explicit loud opt-in
(`include_non_exact=True` plus a non-empty `non_exact_reason`),
and they are then reported in a separately labelled section, never
blended into the headline total. `require_exact()` raises instead
of letting a caller silently consume a non-EXACT measurement.

**Five-pool verdicts under these rules (VERIFIED against the
accuracy investigation record):** JOB/ABR/GROKTIMUS/Pnut EXACT;
ACT APPROXIMATE (same-second ambiguity, ~$3 bound). The five
recorded (pre-fix) measurements are APPROXIMATE (intervening
activity unchecked at record time).

**Integration point (open, for synthesis):** the classifier reads
track (a)'s nested `vault_evidence` and the flat aliases; it does
not import `route_c`. The experiment-runner call site that stamps
classifications onto measurements before the Signal A experiment
consumes them does not exist yet (belongs in
`src/tailproof/experiments/`). Track (a)'s return shape was still
in progress (uncommitted) when the classifier was written — if
track (a) renames fields, update the reader in
`classify_measurement`, not `route_c.py`.

## D-16 — Cohort-readiness verdict: CONDITIONAL NO for unrestricted cohort scale; CONDITIONAL GO for a scoped pilot (coordinator's synthesis, 3 Dec 2026)

Recorded by the coordinator on the basis of this milestone's evidence
(delivery report `docs/DELIVERY_2026-12-03_ROUTE_C.md`).

- **Multi-hop fix (D-14): VERIFIED landed.** The 6 live ACT/Pnut
  failures are fixed (length-keyed 17/18-account layouts); full suite
  310 passed, 0 failed (coordinator's independent run).
- **Classifications (D-15): VERIFIED landed.** 15-pool sample: 8 EXACT,
  3 APPROXIMATE, 4 UNAVAILABLE; non-EXACT excluded by default.
- **Verdict:** Route C is NOT ready for unrestricted cohort-scale use.
  It IS ready for a **scoped pilot cohort restricted to Raydium AMM V4
  + PumpSwap SOL-quote pools**, with classification gating enforced.
  Full multi-program cohort use requires the D-17 decisions
  (LaunchLab shapes or explicit exclusion; bonding-curve methodology)
  plus boundary-Trade saving (D-18), a multi-hop frequency survey,
  RPC reliability at cohort scale, and an independent reserve
  cross-check. Do NOT build the Feb–Sep indexer yet. Do NOT run the
  Signal A backtest yet.

**Correction note (audit milestone, 3 Dec 2026, D-22):** the
"8 EXACT, 3 APPROXIMATE, 4 UNAVAILABLE" tally in this entry is
superseded and must not be cited as the current tally. It was
corrected first to 7/4/4 (D-20: A1 CLAUDIA EXACT → APPROXIMATE,
side gap 2.539% > 2% limit) and then to **0 EXACT / 11 APPROXIMATE
/ 4 UNAVAILABLE** (D-21: rules v2026-12-03.3 require proven walk
completeness and demonstrated deposit detection; no current
measurement carries those attestations). The verdict above
(CONDITIONAL NO / CONDITIONAL GO for a scoped pilot) stands, and
is strengthened by the correction: with zero EXACT-eligible
measurements, no pilot cohort can be admitted until re-measurement
with complete walk evidence and saved boundary Trades (D-18)
restores EXACT eligibility. This entry's original text is preserved
verbatim; the correction is recorded here and in D-22.

## D-17 — LaunchLab and bonding-curve scope (coordinator, 3 Dec 2026)

**SUPERSEDED by D-19 (founder-approved lock, 3 Dec 2026).** This
coordinator-drafted entry is preserved verbatim below for the record
and is no longer operative. Reason: the founder approved the explicit
D-17 scope lock recorded as D-19, which replaces this draft's open
question ("either add LaunchLab instruction shapes or define the
pilot cohort to exclude LaunchLab pools and bonding curves
explicitly") with a binding pilot boundary. Do not cite this draft
as authority for scope; D-19 governs.

Route C as implemented covers Raydium AMM V4 + PumpSwap SOL-quote
pools only (VERIFIED: re-measurement of the queued L1/L2/I4 cases
against the fixed code still refuses all three —
`evidence/route_c_validation_20261203/remeasure_L1_L2_I4_20261203T041500Z.json`).
LaunchLab pools (L1/L2) are UNAVAILABLE because their instruction
shapes are not in `_layout_for`; bonding curves (I4) are structurally
out of the two-sided vault model (no WSOL vault; 59–94% side gaps);
Meteora USDC-quote pools (X1) are out of the SOL-quote design.
Founder decision required: either add LaunchLab instruction shapes
(with the LaunchLab IDL re-verified the way track (a) verified
PumpSwap) or define the pilot cohort to exclude LaunchLab pools and
bonding curves explicitly. Do not silently include UNAVAILABLE pools
in any cohort.

## D-18 — Boundary Trade object must be saved with every future measurement (coordinator, 3 Dec 2026)

Boundary trade USD prices are saved nowhere (originals or new pools)
— only derived `sol_usd` / `token_usd` — so corrected USD totals
reproduce arithmetically but prices cannot be re-derived offline
(track (b) finding). From this decision onward, every Route C
measurement must save the boundary `Trade` object alongside the
vault evidence. Existing measurements are not rewritten; the gap is
recorded here.

## D-19 — D-17 scope lock: pilot cohort boundary (founder, 3 Dec 2026)

**Decision (founder-approved; supersedes the coordinator-drafted
D-17, which is preserved verbatim above and no longer operative):**
the scoped pilot cohort is restricted to the two pool programs Route
C can measure defensibly. This is a scoped engineering pilot
boundary, NOT a permanent product limitation, and NOT approval for
unrestricted cohort-scale use or the Signal A backtest.

| Pool type | Pilot scope |
|---|---|
| Raydium AMM V4, SOL-quote | **IN SCOPE** |
| PumpSwap, SOL-quote | **IN SCOPE** |
| Raydium LaunchLab | **OUT OF SCOPE** |
| pump.fun bonding curves | **OUT OF SCOPE** |
| Meteora USDC-quote pools | **OUT OF SCOPE** |
| Raydium CPMM | **OUT OF SCOPE until independently investigated** |
| Raydium CLMM | **OUT OF SCOPE until independently investigated** |

**Rationale (founder's words):** "I would rather have two supported
pool programs with defensible measurements than claim coverage of
the entire Solana ecosystem with liquidity estimates we cannot
reliably reproduce."

**Rules (binding):**

- Unsupported programs must be **rejected with an explicit reason**
  at the experiment-runner gate — never skipped silently, never
  approximated, never admitted. The rejection is recorded per pool
  with the reason code (see `src/tailproof/experiments/eligibility.py`).
- The **EXACT-only aggregation default remains mandatory** (D-15):
  APPROXIMATE and UNAVAILABLE measurements are excluded by default;
  any opt-in to non-EXACT measurements requires an explicit reason
  string and is reported separately, never blended into the EXACT set.
- A classification without its event-verification evidence cannot
  enter as EXACT: the eligibility gate requires the classification
  record to carry its event-verification evidence fields; a record
  without them is rejected (see `eligibility.py`).
- Every admitted observation preserves its measurement evidence and
  classification-rule version, and (from this decision onward, per
  D-18) its boundary `Trade` record — price, timestamp, slot and
  signature. A measurement without a saved boundary Trade cannot be
  admitted; pre-D-18 measurements (all fifteen validated pools) are
  therefore inadmissible until re-measured with the Trade saved.
  Existing measurements are not rewritten.
- **The Signal A experiment is NOT yet authorised to consume these
  measurements.** This lock defines what *could* enter a pilot
  cohort; it does not authorise the backtest, the Feb–Sep
  extraction, or unrestricted cohort-scale use (D-16 stands).

**Evidence basis (VERIFIED):** the 15-pool validation
(`research/signal_a/expanded_validation.md` §6): 8 EXACT / 3
APPROXIMATE / 4 UNAVAILABLE; the four UNAVAILABLE are exactly the
out-of-scope types (LaunchLab L1/L2, Meteora USDC-quote X1,
bonding curve I4), and the queued re-measurement still refuses
L1/L2/I4 under the fixed vault code. CPMM/CLMM vault
ownership/layouts remain UNKNOWN (D-14) — no CPMM/CLMM transaction
exists in repo evidence — so they stay out until independently
investigated, not by default.

**Correction note (audit milestone, 3 Dec 2026, D-22):** the
"8 EXACT / 3 APPROXIMATE / 4 UNAVAILABLE" evidence basis above is
superseded: corrected first to 7/4/4 (D-20) and then to **0 EXACT /
11 APPROXIMATE / 4 UNAVAILABLE** (D-21, rules v2026-12-03.3).
The scope lock itself is unaffected — the four UNAVAILABLE pools
are still exactly the out-of-scope types, and the CPMM/CLMM
UNKNOWN status is unchanged. What changes is the evidence basis
for EXACT eligibility: no current measurement is EXACT-eligible,
so the gate admits nothing until re-measurement (D-22). This
entry's original text is preserved verbatim.

## D-20 — Classification reconciliation: corrected tally 7/4/4; A1 EXACT → APPROXIMATE; rules v2026-12-03.2 (track (a), 3 Dec 2026)

**Reconciliation outcome (VERIFIED):**
`research/signal_a/classification_reconciliation.md` reconciles
all 15 Route C measurements against the actual records. The
delivery report §6 sentence "the five RECORDED (pre-fix)
measurements are all APPROXIMATE under D-15" is TRUE about the
RECORDED records (2 Dec, minute-truncated T; saved as
`RouteCResult` dicts in `evidence/route_c_live_20261202/` with
`vault_evidence: null` — the classifier returns APPROXIMATE for
all five as saved). The §6 table classifies the CORRECTED
records (fixed-code re-run values) with no record-version label.
Both statements were true about different records; the table was
assembled by hand, never produced by the classifier.

**One classification changes (dated correction, old value
preserved):** A1 CLAUDIA EXACT → **APPROXIMATE**. Side gap
2.539% exceeds D-15's 2% EXACT limit
(`classifications.py` `SIDE_GAP_EXACT_MAX_PCT`; the saved
`data_quality` is itself `"large_side_gap"`); valuation
uncertainty ~±$836 (~1.27%). The table had applied track (b)'s
working EXACT definition (uncertainty noted, never gated)
instead of D-15's. No other table row changes; no value changed
— only A1's label, on evidence that was in the record all
along.

**Corrected tally: 7 EXACT / 4 APPROXIMATE / 4 UNAVAILABLE**
(was 8/3/4). EXACT-eligible: JOB, ABR, GROKTIMUS, Pnut, CATE
(A2), ANSEM (A3), KarenBench (M4). APPROXIMATE: ACT
(same-second, ~$3 bound), A1 (gap 2.539%), M3 Chadmas
(corrected $32,070.13, gap 3.43%), I5 ABR-duplicate (corrected
~$0.00028, targeted walk, dust gap 52.913%). UNAVAILABLE: L1
OTIME, L2 FOMOGUY (LaunchLab, re-measurement REFUSED), X1
ACT/USDC (no boundary trade), I4 KarenBench curve (bonding
curve, re-measurement REFUSED).

**Supersession note:** D-16's and D-19's "8 EXACT / 3
APPROXIMATE / 4 UNAVAILABLE" tallies, and the delivery report
§6 table, are superseded IN THIS RESPECT by D-20. They are not
rewritten here (not this track's files) — the coordinator
reconciles them. The D-19 scope lock itself is unaffected: the
four UNAVAILABLE pools are exactly the out-of-scope types.

**Rule change v2026-12-03.1 → v2026-12-03.2**
(`src/tailproof/liquidity/classifications.py`): (1) new
APPROXIMATE reason `intervening_check_partial` —
`intervening_check_partial is True` (with
`intervening_check_performed is True`) → APPROXIMATE, so a
targeted/sampled walk (I5: 103 of 16,695 signatures) can no
longer read as exhaustive; (2) record identity — new
`measurement_record_id` input, `record_id_for(result)`
(`"<pool>:<boundary_tx_hash>"`, signature fallback),
`attach_classification` stamps `classification_record_id`,
new `classification_matches_record` predicate, so a
classification cannot silently carry over to a re-measurement.
Thresholds (side gap 2%, staleness 300 s), the aggregation
guard, and every D-15 rule as written are UNCHANGED. Tests:
41 new (11 synthetic unit + 30 evidence/construction
integration); classification subset 121 passed; full suite 392
passed; `scripts/validate_route_c_sample.py` 71 passed.

**Founder qualification (B) — carried, not resolved.** The
founder's review (3 Dec 2026 ~05:23 WAT) accepts D-16 only WITH
QUALIFICATION on LP deposit detection: no in-window deposit was
found in any of the 15 pools, so deposit detection in-window is
UNVERIFIED, and a measurement must not be silently classified
EXACT merely because no deposit was found. The 7 EXACT verdicts
above are issued under D-15 as written WITH that qualification
attached (reconciliation report §5.7): where coverage is
exhaustive, deposit absence is established by per-tx delta
classification (same-sign shapes flagged LP-like, as the I5
withdrawal demonstrates), but the verdicts do not claim
demonstrated deposit-detection completeness. If track (b)'s
sequenced deposit-detection work shows delta classification
insufficient for deposits, or the founder so directs, the EXACT
set must be revisited (fallback: APPROXIMATE or UNAVAILABLE).
Deposit-detection rule work stays with track (b); this track
made no deposit rule change.

**Recorded, not fixed here:** the I5 remove tx is REFUSED by
`identify_vaults` (fail-loud — the remove instruction's layout
binds non-vault accounts); the correction used a known-address
balance lookup, and the `route_c.py` comment claiming
deposit/withdraw share the swap vault slots does not hold for
this remove instruction. That observation belongs to track (a)'s
code and is recorded in the reconciliation report (§3.11(f));
`route_c.py` was not touched. **Also recorded:** no saved
corrected `RouteCResult` dict exists for any pool (D-18 gap) —
every "corrected" classification in the reconciliation is a
labelled CONSTRUCTED dict. **Coordinator note:** this task
assigns the reconciliation to "track (a)"; the committed
eligibility gate calls the same work "track (b)'s
reconciliation" — substance matches (rules v2026-12-03.2,
D-20, `intervening_check_partial`, `classification_record_id`);
only the label differs.

## D-21 — LP deposit detection: demonstrated for both programs; shape-only "zero LP events" is not proof of absence; rules v2026-12-03.3 (track (b), 3 Dec 2026)

**Findings** (full record:
`research/signal_a/lp_deposit_detection.md`; detector:
`src/tailproof/liquidity/events.py`; tests:
`tests/unit/test_lp_deposit_detection.py`, 38 passing):

- Real deposit transactions VERIFIED for both programs. PumpSwap
  `3Vx2b7bCFLGYfDjoEG4N6UXYd5HHDFH5WzoPDZEqorQ1D1Y7vAGYQ65TbkR3555TcrfugMTDyujdBK6xKQhQQ1Ko`
  (A1, slot 471377609, 2026-11-19T14:58:12Z; discriminator
  `f223c68952e1f2b6` = `sha256("global:deposit")[:8]`; vaults
  [9]/[10]; SOL +0.098232970 / token +1,182.558605; LP minted
  0.172690638). Raydium AMM V4
  `4dA2R5u986jKnDHJ8rMKHBS1Vhd7DwvEmyCGmeHsTvm1htGxer5UJYWHpkPqQg3tMLhzUMkDy8yvB5z7ZMo5mNAg`
  (ACT, slot 476621420, 2026-12-02T15:37:11Z; first data byte 3;
  vaults [6]/[7]; SOL +0.498786386 / token +5,429.914974; LP minted
  0.294278068). Withdrawals VERIFIED for both programs (PumpSwap
  I5 remove `LQ1TSwTf…`; Raydium `mDHQT6Q2…`).
- **Delta-shape-only classification has a VERIFIED blind spot:**
  mixed transactions. A1 `28EmYgXM…` (buy + deposit) and
  `3RPrzZe8…` (withdraw + sell) are net trade-shaped but contain a
  real LP instruction (0.089486704 LP minted / burned). The
  historical "zero LP events" claims therefore rest on a method
  that would have labelled a mixed in-window deposit "trade". The
  historical L(T) VALUES are unaffected (net deltas reconcile to
  endpoint balances); only the absence claims are weaker than
  stated.
- **LP layouts are NOT the swap layouts** (PumpSwap vaults
  [9]/[10], not [7]/[8]; Raydium vaults [6]/[7], not [4]/[5] or
  [5]/[6]). The `route_c.py` comment claiming the vault slots are
  shared with deposit/withdraw instructions is VERIFIED FALSE for
  both programs; `route_c.py` was not touched (track (a)'s file) —
  the coordinator should correct the comment.
- Deposits via Jupiter do not exist (aggregator routes swaps
  only); nested-CPI and multi-instruction deposits are covered by
  construction (VERIFIED pattern on swaps; synthetic test for a
  nested deposit). Direct SPL transfers to a vault classify
  `unknown` → UNAVAILABLE, never silently a trade. Failed
  transactions cannot change vault balances (VERIFIED); a failed
  deposit attempt (`53i4TU2PT8hd…`) is `failed`, not a deposit.
- Walk reliability VERIFIED where stated: the Raydium vault walk
  surfaces the deposit (page 5 of 1,000-signature pages, txIdx
  313); ordering is (slot, transactionIndex); `until` is
  exclusive. The PumpSwap vault walk to the deposit was NOT
  completed in-session (~105,000 signatures ≈ 105 pages for a hot
  pool); the deposit's vault-list membership is INFERRED from its
  accountKeys, and the LP-mint list surfaces it in 1 call (8
  signatures) — for hot pools the LP-mint cross-check is the
  feasible deposit detector. Public-RPC burst failures
  (`IncompleteRead`, `RpcTransportError`) are normal; walks need
  walk-level retries and a recorded completeness outcome.
- CoinGecko `liquidity_events` undercounts LP events (VERIFIED:
  4 events listed for A1 vs 8 LP-mint signatures).

**Rule change — v2026-12-03.3** (`classifications.py`): (1) a
deposit-detection gate — EXACT requires
`deposit_detection_verified is True` (program-level attestation:
a real deposit transaction classified `deposit` by the
discriminator-aware classifier; `events.py`
`DEPOSIT_DETECTION_ATTESTATIONS`), EXCEPT when the exhaustive
walk found no in-window vault transaction at all (empty
`intervening_events` and `intervening_lp_events` 0); otherwise
APPROXIMATE `deposit_detection_unverified`. (2) A
walk-completeness gate — `walk_complete is False` /
`walk_truncated` / `walk_error` / `walk_missing_blocktime` →
APPROXIMATE `walk_incomplete`; absent `walk_complete` →
APPROXIMATE `walk_completeness_unverified`; contradictory walk
evidence (complete claimed while truncated/errored) →
UNAVAILABLE `walk_evidence_contradictory`. (3) `fee_claim` /
`collect_fee` / `mixed` / `mixed_lp` intervening kinds count as
LP events (UNAVAILABLE). Convention: negative flags default to
pass when absent; positive attestations default to fail when
absent. All other D-15/D-20 rules unchanged.

**Before/after** (computed programmatically from track (a)'s
reconciliation constructions, as recorded — no new attestation
fields; script `/tmp/lp_probe/before_after.py`, scratch):
D-20 baseline 7 EXACT / 4 APPROXIMATE / 4 UNAVAILABLE →
**0 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE**. The seven EXACTs
(JOB, ABR, GROKTIMUS, Pnut, A2, A3, M4) become APPROXIMATE
(`walk_completeness_unverified`,
`deposit_detection_unverified`); ACT, A1, M3, I5 stay
APPROXIMATE (reasons grow); L1, L2, X1, I4 stay UNAVAILABLE.
**Values are NOT changed — only labels, on the evidence
standard.** Restoration path: attach `walk_complete=True` (where
proven in the investigation record) plus either
`deposit_detection_verified=True` with a discriminator-aware
re-check of the saved in-window transactions, or the empty-window
exemption. D-19 already makes all fifteen inadmissible until
re-measured, so this changes recorded labels, not cohort
admission. No pool's classification was changed silently.

**Provenance note:** the v2026-12-03.3 code was committed in
`b4f54a1` together with track (a)'s v2026-12-03.2 + D-20 work (the
commit message names only track (a)); the working tree is clean
against it. This track's commit adds the detector, tests,
evidence, the research document, and this decision.

**Remaining limitations:** PumpSwap standalone fee pull UNKNOWN;
Raydium `WithdrawPnl` (byte 7) / `SwapBaseOut` (byte 11) INFERRED
enum positions, no live transaction observed; PumpSwap deposit
walk membership INFERRED (vault walk not completed); no nested-CPI
deposit observed in the wild (synthetic test only); PumpSwap inner
instruction `e445a52e51cb9a1d` name UNKNOWN (never moves a vault);
no CPMM/CLMM coverage (out of scope, D-19); no production walk
driver yet (the classifier and walk checks exist; the driver that
records walk completeness per walk is coordinator
re-measurement work).

## D-22 — Measurement Integrity Audit: reconciliation accepted, 0/11/4 operative tally, experiment still not authorised (coordinator synthesis, 3 Dec 2026)

Founder review of the Route C milestone (3 Dec 2026 ~05:23 WAT)
accepted the multi-hop correction and the I5 critical finding, and
accepted D-16 only WITH the qualification that the eight EXACT
classifications were not independently established. This milestone
resolved both of the founder's issues.

**Task 1 — classification discrepancy: RESOLVED (track (a),
`research/signal_a/classification_reconciliation.md`, D-20).**
Root cause (VERIFIED): both contradictory statements were true
about different records. The "five RECORDED measurements are all
APPROXIMATE" sentence describes the 2 Dec recorded records
(minute-truncated T, `vault_evidence: null`); the §6 table
classifies the later corrected re-measurements with no
record-version label, and the table was assembled by hand — the
validation script never called the classifier. One substantive
correction: A1 CLAUDIA EXACT → APPROXIMATE (side gap 2.539% >
2% D-15 limit). Corrected tally at D-20: 7 EXACT / 4 APPROXIMATE /
4 UNAVAILABLE. Rules v2026-12-03.2 added record identity
(`classification_record_id`) and the `intervening_check_partial`
reason.

**Task 2 — LP deposit detection: INVESTIGATED, gap confirmed and
closed by conservative rules (track (b),
`research/signal_a/lp_deposit_detection.md`, D-21).** Real deposit
transactions classified for both programs (PumpSwap
`3Vx2b7bCFLGYfDjoEG4N6UXYd5HHDFH5WzoPDZEqorQ1D1Y7vAGYQ65TbkR3555TcrfugMTDyujdBK6xKQhQQ1Ko`;
Raydium AMM V4
`4dA2R5u986jKnDHJ8rMKHBS1Vhd7DwvEmyCGmeHsTvm1htGxer5UJYWHpkPqQg3tMLhzUMkDy8yvB5z7ZMo5mNAg`).
Central finding (VERIFIED): a shape-only "zero LP events" claim
is a blind spot — two real A1 transactions hide a genuine LP
instruction behind net trade-shaped deltas (buy+deposit and
withdraw+sell). A new discriminator-first event classifier
(`src/tailproof/liquidity/events.py`) identifies
deposit/withdrawal/trade/fee_claim/mixed/creation/zero_delta/
failed/unknown. Rules v2026-12-03.3 (D-21): EXACT requires
`deposit_detection_verified=True` (program-level attestation) or
the empty-window exemption, plus proven walk completeness;
incomplete or absent walk evidence → APPROXIMATE; contradictory
walk evidence → UNAVAILABLE. The `route_c.py` comment claiming
deposit/withdraw share the swap vault slots was VERIFIED FALSE
for both programs (PumpSwap deposit vaults [9]/[10] vs swap
[7]/[8]; Raydium [6]/[7] vs [4]/[5] or [5]/[6]) and corrected in
commit `9265147`.

**Operative tally (D-21, computed programmatically, values
unchanged — labels only): 0 EXACT / 11 APPROXIMATE / 4
UNAVAILABLE.** The seven D-20 EXACTs (JOB, ABR, GROKTIMUS, Pnut,
A2, A3, M4) become APPROXIMATE
(`walk_completeness_unverified`, `deposit_detection_unverified`);
ACT, A1, M3, I5 stay APPROXIMATE; L1, L2, X1, I4 stay UNAVAILABLE.
The 8/3/4 tally in the Route C delivery report §6, D-16, D-19's
evidence basis, `docs/RESEARCH_STATUS.md`, and
`research/signal_a/expanded_validation.md` §6 is superseded;
those texts are preserved with dated correction notes pointing
here, not rewritten.

**Consequence: no measurement is currently EXACT-eligible, and
the Signal A experiment is still NOT authorised to consume these
measurements.** The eligibility gate (D-19) already fails closed:
it admits nothing without a saved boundary Trade (D-18), and no
measurement so far carries one. Restoration path (D-21): a
re-measurement that (a) saves complete walk evidence
(`walk_complete=True` proven, signature pages saved), (b) re-checks
the saved in-window transactions with the discriminator-aware
classifier and attaches `deposit_detection_verified=True`, and
(c) saves the boundary Trade with price, timestamp, slot and
signature. Until such re-measured data exists, the pilot cohort
cannot be admitted — this is the intended consequence of the
founder's evidence standard, not a test artifact.

**Tasks 3–4 — D-17 locked as D-19; experiment-runner integration
designed and contracts implemented (track (c)).** Scope:
Raydium AMM V4 + PumpSwap SOL-quote IN; LaunchLab, bonding
curves, Meteora USDC-quote, CPMM/CLMM OUT. Gate:
`src/tailproof/experiments/eligibility.py::admit_observations()` /
`prepare_experiment_records()` runs before `run_signal_a`;
unsupported types rejected with explicit reason codes; EXACT-only
default; non-EXACT opt-in needs a reason and is reported
separately; missing event-verification evidence is rejected, not
downgraded; Boundary Trade persistence implemented
(`BoundaryTrade`, write-once via `EvidenceStore`). Measurement-side
Trade stamping in `route_c.py` is designed but NOT implemented —
part of the re-measurement work below.

**Test suite:** 430 passed, 0 failed (coordinator's independent
run: 429 passed + 1 transient live-RPC failure in
`test_live_vault_walk_net_delta_matches_investigation[JOB]`,
passed on re-run). The 50 failures the new v2026-12-03.3 gates
introduced were fixed by updating test expectations to the new
rules (real pools) and supplying the new required fields to
synthetic fixtures only (commit `9265147`); no attestation field
was added to any real-pool record, no rule was weakened.

**Next in order (founder's sequence):** (5) multi-hop frequency
survey; (6) throughput/host decision for historical extraction.
Before either can admit a pilot cohort, the re-measurement work
above must produce EXACT-eligible data. Do NOT build the Feb–Sep
indexer yet. Do NOT run the Signal A backtest yet. The $3,000
Bitquery purchase remains off the table unless explicitly approved.
CoinGecko usage at synthesis: 4,480 / 500,000.

## D-23 — Product track supersedes the research-only scope; locked stack (founder, 3 Dec 2026)

**Decision.** Tailproof is now built on two tracks in one repo. (1)
Research track: Signal A validation and measurement integrity (D-01–D-22)
— unchanged boundaries (§21 of the blueprint): frozen Signal A, D-19
scope, D-20/D-21 rules, D-22 synthesis, no measurement silently promoted
to EXACT, no backtest with inadmissible measurements, no Feb–Sep indexer.
(2) Product track: the Stage 1 investigation engine (this milestone) and
the P0 web application governed by the founder's product blueprint
(`docs/PRODUCT_BLUEPRINT.md`, received 3 Dec 2026 ~08:43 WAT) and the
architecture/deployment/UI brief
(`docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md`, received 3 Dec 2026 ~08:56
WAT).

**Superseded by this decision.** The AGENTS.md lines "This repo is
research infrastructure and Signal A validation" and "The next milestone
is one validated risk claim (Gate 1), not a working product surface" —
superseded for the product track. AGENTS.md has been updated to record
the change and name the conflict; the founder is the final authority.
The first milestone's "simplest usable interface" instruction (CLI-first)
is superseded by the locked stack: frontend Next.js + TypeScript +
Tailwind CSS + shadcn/ui; backend Python + FastAPI wrapping the existing
Tailproof modules (no fresh duplicate application); intelligence engine =
existing modules; deployment Railway (primary; Vercel is NOT the target);
containerisation Docker; database PostgreSQL; AI = one free LLM provider
initially behind a provider abstraction; market data CoinGecko; blockchain
data Solana RPC; messaging Telegram Bot API (P1). Framer marketplace
templates are DESIGN REFERENCE only (layout, hierarchy, component
patterns, visual direction) — the locked stack stays; do not rebuild the
frontend in Framer or convert a Framer site into the Next.js app; respect
template licensing (inspiration/reference only); the brief's visual
direction still governs.

**Still standing.** No universal safety score; no Signal A claims as
validated; no swaps; no subscriptions; no paid services; no automated
trading; no four-signal scoring; no Blink. Stages 2–7 of the blueprint
are deferred (LLM layer, conversational web, Telegram, expanded
intelligence, API/MCP, ecosystem/commercial) — designed for, not built.

**Stages.** Stage 1 (core intelligence foundation) is this milestone.
Stages 2–7 deferred. P0 must work: engine integrated, Next.js app,
FastAPI backend, Railway deployment, real investigation, CoinGecko +
on-chain evidence, deterministic report, evidence explorer, AI
natural-language investigation with real backend tool calls, follow-up
context, fully responsive mobile-first experience. P1 (after P0):
Telegram, two-token comparison, history improvements, polish/demo prep.
P2 (defer): MCP, wallets, Blinks, swaps, subscriptions/payments, full
monitoring, full population indexer, unvalidated predictive models,
advanced accounts. If time constrains, cut P1/P2 first — never the core
investigation, AI experience, evidence integrity or responsive web app.

## D-24 — Product report verdict and link-out rules (coordinator synthesis, 3 Dec 2026)

**Decision.** (1) LOW identity yields INSUFFICIENT EVIDENCE, the same as
UNRESOLVED (per `docs/PRODUCT.md`: "INSUFFICIENT EVIDENCE whenever
identity is LOW or UNRESOLVED"). Previously `_verdict` in `report.py`
only special-cased UNRESOLVED, so a LOW-identity check with all-EXACT
measurements could return the plain-language summary. Fixed in
`report.py` + test `test_report_low_identity_is_insufficient_evidence_even_when_exact`.
(2) The Jupiter link-out is shown only when the verdict is the
plain-language summary, never on an INSUFFICIENT EVIDENCE verdict. The
module docstring already said "never on insufficient/unresolved
identity" and the code did not honour it. Fixed in `report.py` + test
`test_report_jupiter_link_only_on_plain_language_summary`. (3) When the
classifier judges a measurement EXACT, the observation's limitation must
state the intervening walk was performed and found no vault-affecting
event; the bare Route C note ("that check has not been done") describes
the measurement alone, not a checked EXACT measurement. Fixed in
`service.py` (keyed on the classifier's own EXACT verdict, covering the
empty-window exemption) + test
`test_verified_walk_supersedes_unchecked_limitation`.

## D-25 — LLM provider decision (founder, 3 Dec 2026)

**Decision.** Primary provider: **Gemini**. Preferred model: an
available Gemini Flash model supporting reliable function calling.
Reason: best overall fit for conversational investigation; function
calling matters because the AI must invoke our actual investigation
services, not simply generate answers. Fallback provider: **Groq**,
subject to separate testing. Reason: speed and OpenAI-compatible API.
**OpenRouter is NOT a primary dependency** — free-tier restrictions (50
requests/day without a $10 purchase) and rotating model availability
rule it out.

**Rules.** Keep the LLM provider replaceable through an abstraction;
never expose API keys in frontend code; no paid fallback or automatic
billing; do not send private credentials or sensitive information to
either provider; no account or key creation without the founder (he will
supply what's needed when integration time comes). The deterministic
engine works without any LLM throughout. Track E's work in this
milestone is evaluation + provider abstraction only — no live AI
integration into the investigation flow yet (see D-26).

## D-26 — Delivery sequence (founder, 3 Dec 2026)

**Sequence (governs the P0 tracks).** (1) Complete the investigation
engine. (Done — committed 9e4f442.) (2) Build the FastAPI backend.
(3) Build the responsive Next.js web application. (4) Integrate the AI
layer in its scheduled milestone — AFTER the web app. (5) Deploy to
Railway and verify the complete experience (Track F prepares the
configuration + checklist; deployment itself is step 5, founder-handled
account access). The provider abstraction must be ready so step 4 is a
wiring step, not a rebuild.

## D-27 — Synthesis fixes (coordinator, 3 Dec 2026)

(a) The canonical `get_provider` path is
`tailproof.ai.providers.get_provider` (as the backend brief specified);
`tailproof.ai.get_provider` re-exports the same function — the
dual-path import workaround in `backend/assistant.py` is now
unnecessary (the backend's fallback import still works). (b) Next.js
rewrites are the API proxy: verified at `next start` runtime
(`/api/health` proxies to the live backend; the config is re-read at
runtime, not baked at build time). The Dockerfile comment had already
been reconciled to say this; the rewrites-vs-Route-Handler conflict is
resolved in favour of rewrites. (c) Deterministic reply no longer
double-punctuates the verdict.

## D-28 — Deployment decisions (founder, 3 Dec 2026)

Database: Railway-managed PostgreSQL. Services: `web`, `api`,
`Postgres` (exact names). Hosting: Railway for the entire
application, no Vercel. Evidence persistence: Railway volume
mounted at `/app/evidence` on `api`. `DATABASE_URL` must reference
Railway PostgreSQL — production must never silently fall back to
MemoryStore (enforced by the D-30 guard, implemented 3 Dec 2026,
commit `73a0a03`; see `docs/DEPLOYMENT_HANDOFF.md` §6, Defect 1).
Evidence directory
`/app/evidence/checks` (`TAILPROOF_EVIDENCE_DIR`); accounting ledger
`/app/evidence/accounting.json` (`TAILPROOF_ACCOUNTING_PATH`). AI:
Gemini primary, Groq fallback, live integration deferred — P0
deploys with the deterministic assistant fallback. Budget $0.
Founder handles account access and all dashboard actions. Full
runbook: `docs/DEPLOYMENT_HANDOFF.md`.

## D-29 — CoinGecko as the foundational data layer (founder, 3 Dec 2026)

Core architectural requirement, recorded as a standing principle
(see `docs/ARCHITECTURE.md`, "Product pipeline principle (D-29)"):

CoinGecko must be central to Tailproof's intelligence engine, not
just an API used to fetch token prices or decorate investigation
reports. The intended product is much bigger than a token lookup
tool. CoinGecko is the foundational data layer supporting seven
intelligence areas: (1) token discovery and identity; (2) market
intelligence (volume, transactions, price behaviour, activity);
(3) pool intelligence (discovery, lifecycle, activity, market
relationships); (4) liquidity intelligence (measurements and
changes, complemented by independently verified on-chain data);
(5) historical intelligence (behaviour across meaningful time
windows); (6) risk intelligence (CoinGecko data + on-chain evidence
to investigate suspicious or unusual behaviour); (7) AI
investigations (users and AI agents asking questions; Tailproof
investigates using these data sources).

Pipeline principle: CoinGecko data + Solana on-chain evidence →
shared intelligence engine → AI investigation → web, Telegram, API
and MCP.

Preserved distinction: CoinGecko is central but NOT the sole source
of truth for everything. Where its coverage is incomplete, use
on-chain evidence, disclose limitations, and avoid inventing
conclusions. Implementation is assessed against this full vision,
not simply whether the current JOB demonstration works. Deployment
must not become the point where Tailproof is quietly narrowed into
a basic token lookup application.

## D-30 — Postgres production guard (founder, 3 Dec 2026)

P0 requirement: production must never silently fall back to
MemoryStore. Implemented before Railway deployment:

- `TAILPROOF_ENV=production` makes `DATABASE_URL` mandatory.
  Missing → startup fails with a clear error.
- Present but unreachable, invalid, or schema-uninitialisable →
  startup fails clearly (`PostgresStore.verify()`: connect with a
  5 s timeout + `CREATE TABLE IF NOT EXISTS` for
  `tailproof_investigations` / `tailproof_sessions` + `SELECT 1`,
  before accepting traffic).
- Never silently falls back to MemoryStore in production.
- Deliberate MemoryStore use preserved for local development
  (`TAILPROOF_ENV` unset / `development`) and tests (explicit store
  injection into `create_app` bypasses the guard; the injected
  choice is deliberate and `/health` still reports it honestly).
- `/health` exposes the active storage backend (`"store":
  "postgres" | "memory"`) and database readiness (`"database":
  {"status": "ok" | "unavailable" | "not_configured"}`) from a
  cached lightweight `SELECT 1` (30 s cache) — reporting, not an
  expensive per-request operation. A database that dies after
  startup is reported as `unavailable`; the fail-loud mechanism is
  the startup guard, not a health-check crash.
- `TAILPROOF_ENV` values are validated: anything other than
  `development` / `production` fails config load (a typo must not
  silently become development).

Tests: `tests/backend/test_production_guard.py` (12 tests: missing /
invalid / unreachable / schema-failure startup; successful Postgres
startup against a fake connection; development without DATABASE_URL;
explicit MemoryStore injection; health naming the active store;
invalid environment value). Live Postgres verification remains
outstanding until Railway deploy — the guard is verified against a
fake connection only, and the post-deploy §3 checks in
`docs/DEPLOYMENT_HANDOFF.md` (restart/redeploy persistence) are
still the proof. A JOB investigation alone is not sufficient proof
of production readiness.

## D-31 — Phase A1 + Phase B approved and implemented together (founder, 3 Dec 2026 ~11:29 WAT)

The founder reviewed the Phase A audit
(`docs/PHASE_A_AUDIT.md`) and approved proceeding with Phase A1
(frontend redesign) and Phase B (conversational AI) together, with
10 binding instructions:

1. Do NOT wait for the Gemini API key before beginning. Implement
   and test the complete provider integration using mocks and the
   existing deterministic fallback first. The founder provides the
   Gemini key through Railway environment variables when live
   provider verification is reached. No key exists now; no account
   is created, no key obtained, no live LLM called by the team.
2. The frontend redesign must be substantial. Preserve the existing
   palette and design tokens, but rethink composition, information
   hierarchy, navigation, investigation workspace, report
   presentation, data visualisation and responsive layouts. Not
   another generic card-based dashboard.
3. Do NOT add charts for decoration. Visualisations must represent
   real retrieved data, identify their time ranges, and disclose
   incomplete data.
4. Make the investigation overview immediately useful. Token
   identity, market activity, liquidity and important findings take
   precedence over decimals, investigation duration and API call
   counts.
5. Surface important evidence alongside the findings it supports.
   Do not force users through multiple tabs to understand a
   conclusion.
6. Fix the assistant architecture properly: report context,
   question interpretation, tool selection, evidence-grounded
   answers, conversation persistence and responsive state handling.
   Do not treat the Gemini key as the only fix.
7. Preserve all existing evidence classifications and the frozen
   Signal A definition. No unsupported safety claims or
   validated-signal claims. JOB facts remain intact.
8. Correct the stale demo artifact and documentation inconsistencies
   identified in the audit, including the Railway Dockerfile
   build-time `API_INTERNAL_URL` fix from commit `538fa30`.
9. Keep the $0 constraint. No paid templates, subscriptions,
   upgrades, new accounts or billing activation. No time spent
   choosing a Framer template — the founder decided against it; the
   brief's design direction governs.
10. Work in the existing repository. Do not restart the project or
    replace the investigation engine.

Acceptance (founder): genuinely redesigned desktop interface;
properly designed mobile and tablet experience; real charts and
structured data presentations where supported by the available
evidence; a conversational assistant that answers different
questions differently; answers grounded in the investigation report
and relevant evidence; follow-up conversations that retain context;
conversation persistence after reload; correct deterministic
fallback behaviour when no provider key is configured; passing
tests and a verified Railway deployment. The team does NOT deploy
or restart Railway — the founder redeploys; the team verifies live
afterwards. Postgres service name and API private domain are NOT
blockers (deployment already verified live 3 Dec 2026 ~11:19 WAT).
The full Tailproof product vision (blueprint) remains the governing
destination.

## D-32 — Gemini key live on Railway; provider-specific env vars; live provider verification in scope (founder, 3 Dec 2026 ~11:36 WAT)

The founder added the Gemini API key to the Railway `tailproof` API
service as env var `GEMINI_API_KEY` (name only — the value is
server-side only and is never in chat, code, logs, or reports). The
existing code expected `LLM_PROVIDER` + `LLM_API_KEY`, so the
resolution is a code change, not a founder action: the Gemini
provider reads `GEMINI_API_KEY` (provider-specific name), with
`LLM_API_KEY` kept as a generic fallback if present; the same
pattern for Groq (`GROQ_API_KEY`, `LLM_API_KEY` as fallback). The
founder is NOT asked to set a second variable or re-enter the key.
Provider chain: Gemini → Groq → deterministic fallback; a missing
Groq key skips cleanly to deterministic.

Live provider verification is now in scope for the A1+B milestone
and is governed by a strict standard: Gemini must NOT be reported
as connected merely because the env var exists. Verification
requires an ACTUAL successful API call and a REAL end-to-end
assistant response through the deployed app after the code is
pushed and the founder's service redeploys (the team does not
deploy or restart Railway): a real question via `/api/assistant`
must return provider `"gemini"`, fallback `false`, and an answer
that addresses the question with report-grounded content and
relevant evidence refs, then a follow-up without repeating the
mint. The failure path (provider failure → deterministic fallback,
fallback `true`, honest label, never a fabricated answer) must be
verified live or with mocks. If live verification cannot be
completed because the redeploy has not landed yet, that is stated
plainly with exactly what is needed — mock results are never
presented as live results.

The configured Gemini model identifier must be checked against
what the live API currently accepts; if the code's identifier is
retired/unavailable it is updated to a currently available Gemini
Flash model with reliable function calling, with the change
recorded with evidence. Groq live verification is BLOCKED (no Groq
key provided; no Groq account is created and no key obtained by
the team) — the fallback is code-complete and mock-tested only.
Keys stay server-side; no frontend exposure. $0; no billing, paid
services, or upgrades.

## D-33 — Visual identity: Analytical Terminal selected; amber approved as functional accent (founder, 3 Dec 2026 ~16:58 WAT)

The founder selected the Analytical Terminal direction
(`design/directions-v2/terminal.html` + `terminal.md`, as corrected
at `5de36d7`) as Tailproof's visual identity, after the pattern
audit and the side-by-side comparison
(`IDENTITY_COMPARISON.md`, outside the repo). In the founder's
words: the first direction that seriously addresses the problem —
Tailproof needs its own product identity, not another variation of
a generic SaaS dashboard. The selection was made by the founder
after delegating the pick to the assistant, which recommended
Terminal from the comparison and the emil-design-eng lens; the
founder confirmed it with "Go."

Three binding conditions:

1. **Amber is approved as the functional accent instead of lime.**
   This is an intentional visual identity change, not permission to
   introduce amber everywhere. Keep it restrained — input, caret,
   `<GO>`, active function code, measurable mark, EXACT, selection
   only, as the audited direction specifies. Do not retain lime
   merely for consistency with the old design. This resolves the
   C1 amber-vs-lime conflict in favour of amber; C2 (teal unused),
   C3 (gradients declined), C4 (pure-black panels) stand as
   recorded. This decision explicitly overrides D-31 point 2 on the
   accent colour only (lime → amber as the functional accent); the
   rest of D-31 point 2 stands.
2. **The terminal must remain approachable.** Command-line
   interaction must enhance investigation, not become a barrier.
   Users must be able to investigate through ordinary inputs,
   navigation, and visible controls too. The command line is an
   accelerator, not the only path.
3. **The research workspace matters more than the terminal
   aesthetic.** Real reports, pool data, liquidity findings,
   evidence, and limitations must be beautifully organised. Do not
   make everything look like a simulated trading terminal.

The installed emil skills (`emilkowalski/skills` @ `f2a50de`,
commit `84df822`) govern implementation throughout, not just
animation: visual hierarchy, typography, spacing, component craft,
and interaction quality receive equal attention with the motion
principles.

Implementation: build directly in the real Next.js application
using actual backend data, on branch `redesign/product-ux` only.
Preserve all backend functionality and evidence standards. No
merge, no deployment.

## Superseded

- **Broad "cheapest path" assignment (2 Dec 2026 evening):** five
  investigations (Old Faithful, Birdeye Lite, Bitquery, cohort design,
  Signal A measurement) with eight deliverables. SUPERSEDED the same
  evening by the targeted $0 assignment (D-01). Stopped before
  delivering; do not resume without a new decision.
- **"22 pools" feasibility headline:** arithmetic error, corrected to
  18 by the Phase 2 audit. The CONDITIONAL GO survives with corrected
  numbers.
- **D-17 coordinator draft (3 Dec 2026):** the LaunchLab /
  bonding-curve scope entry as first drafted (open question: add
  LaunchLab shapes or exclude explicitly). SUPERSEDED 3 Dec 2026 by
  the founder-approved D-19 lock, which replaces the open question
  with a binding pilot boundary. The draft text is preserved verbatim
  under D-17; D-19 governs.
