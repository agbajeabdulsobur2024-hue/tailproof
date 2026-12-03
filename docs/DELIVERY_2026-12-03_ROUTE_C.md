# Tailproof — Route C Milestone: Delivery Report

**Date:** 3 Dec 2026 (work 3 Dec 03:46–04:15 WAT, plus coordinator synthesis)
**Mission:** improve and validate Route C liquidity reconstruction so it
can eventually support the Signal A historical experiment. Engineering
task only — no full Signal A backtest, no full population extraction,
no product features.
**Budget:** $0 spent. No purchases, subscriptions, paid datasets, no
new accounts. No Scout code, config, VPS, services or automations
touched. No credentials in the repo.
**Repo:** `~/workspace/tailproof/`, branch `main`, remote
`git@github.com:agbajeabdulsobur2024-hue/tailproof.git`
(private). Local commits this milestone: 5 track commits + 1 synthesis
commit (see §12).

Labels: **VERIFIED** (ran it / read the primary source),
**INFERRED** (follows from verified facts; what would confirm it is
stated), **UNKNOWN** (cannot be established).

> **CORRECTION (audit milestone, 3 Dec 2026 — see
> `docs/DELIVERY_2026-12-03_AUDIT.md`, D-22):** the §6 tally in
> this report — **8 EXACT / 3 APPROXIMATE / 4 UNAVAILABLE** — is
> superseded. The classification table classified the corrected
> re-measurements without a record-version label, and one row was
> wrong. Corrected tally: **0 EXACT / 11 APPROXIMATE / 4
> UNAVAILABLE** (D-20: A1 CLAUDIA EXACT → APPROXIMATE, side gap
> 2.539% > 2%; D-21: rules v2026-12-03.3 require proven walk
> completeness and demonstrated deposit detection — no current
> measurement carries those attestations). Values are unchanged;
> only labels. The multi-hop fix, the M3/I5 corrections, and the
> D-16 verdict in this report are unaffected. This report's text is
> preserved as written; the correction is recorded here and in D-22.

---

## 1. Initial diagnosis of the multi-hop Raydium limitation

**File:** `research/signal_a/multihop_diagnosis.md` (track (a),
committed first, before any code change, as `f4a3d6a`).

`find_vaults` identified vaults by owner + mint only. That is
unambiguous for single-pool transactions, but the Raydium AMM V4
authority owns every V4 pool's vaults, so a Jupiter multi-hop route
through two Raydium pools puts two authority-owned WSOL balances in
`postTokenBalances` and the function refuses. The transaction already
contained the pool↔vault binding (the pool's own swap instruction) —
the code never read the instructions. The diagnosis also flagged a
latent second defect: `_account_address` resolved `accountIndex`
against static `accountKeys` only, ignoring ALT-loaded addresses.

## 2. Root cause (VERIFIED)

- Refusing path: `src/tailproof/liquidity/route_c.py::find_vaults`,
  lines 162–168 (the `len(sol_vaults) != 1` raise), fed by the owner
  set `{pool_address, RAYDIUM_AMM_V4_AUTHORITY}`.
- Reproduced on the real multi-hop tx `5foM9iCjg4…` (ACT):
  `VaultIdentificationError: ... found 2 SOL and 1 token vaults`
  for **both** pools in the route. The two SOL vaults differ ~22× in
  size (2,356 vs 107 SOL), so "pick the first" would have corrupted
  L(T) by ~$350k — fail-loud was the right stopgap.
- **Correction found by the live suite (§11 addendum):** the AMM V4
  swap has *two* account-list shapes. The diagnosis originally
  documented only the 17-account Jupiter shape (vaults [4]/[5]).
  The corrected ACT/Pnut boundary txs are direct 18-account swaps
  where [4] is `ammTargetOrders` (a non-token PDA, no
  `postTokenBalances` entry) and vaults sit at [5]/[6]. The first
  implementation failed loud on those — the 6 live failures track (c)
  reported. Root cause of *that* failure: length-insensitive vault
  positions.

## 3. Implemented correction

Commit `3e7ab60` (track (a); diagnosis `f4a3d6a`):

- `src/tailproof/liquidity/route_c.py` — new `identify_vaults()`
  (deterministic, layered, fail-loud). **Layer 1** binds vaults by
  address through the pool's swap instruction — Raydium AMM V4
  length-keyed (`17 → vaults [4]/[5]`, `18 → vaults [5]/[6]`, pool
  at [1]), PumpSwap (pool [0], vaults [7]/[8]) — then verifies each
  bound vault in `postTokenBalances` (owner ∈ {pool, V4 authority},
  mint ∈ {WSOL, token mint}, exactly one of each); conflicting
  layout instructions or failed verification raise. **Layer 2**
  keeps the legacy owner+mint scan, accepted only when unambiguous.
  `find_vaults()` keeps its `(sol, token)` return shape and
  delegates. `measure_boundary_liquidity()` attaches the evidence
  as `RouteCResult.vault_evidence`.
- `src/tailproof/providers/solana_rpc/client.py` — new
  `resolve_account_keys(tx)`: static keys +
  `meta.loadedAddresses.writable` + `readonly`, used for every
  `accountIndex` mapping (also handles numeric-index instruction
  accounts).
- Return contract (for the classifier): `VaultIdentification{pool,
  token_mint, method ("instruction_layout"|"owner_unique"),
  sol_vault, token_vault, pool_instructions,
  candidate_sol_vaults, candidate_token_vaults, checks}` — a returned
  result always has all checks `True`; `candidate_*` length > 1
  records a resolved ambiguity.
- New evidence (public RPC, $0):
  `evidence/route_c_accuracy_20261202/ACT_true_boundary_tx_3kBXwsNv.json`
  and `Pnut_true_boundary_tx_3e6oshYGGBtg.json` — the corrected
  boundary txs, whose post-balances reconcile exactly with the
  investigation's net deltas.

## 4. Tests using real transaction evidence

- `tests/unit/test_vault_discovery.py` — **26 passed** (track (a)).
  Real multi-hop tx `5foM9iCjg4…`: ACT pool → 2,356.54774341 SOL /
  31,363,840.162034 ACT; second hop pool in the *same* tx identified
  separately (proves per-pool selection, never first-match). Real
  direct (18-account) true-boundary txs ACT `3kBXwsNv…` and Pnut
  `3e6oshYGGBtg…`. All five saved boundary txs reproduce saved vault
  addresses/balances exactly via `instruction_layout` (Raydium
  ACT/Pnut, PumpSwap JOB/ABR/GROKTIMUS). Failure modes (all must
  raise, never pick wrong): conflicting swap instructions, layout
  vault missing from balances, mint mismatch, owner mismatch, wrong
  token mint on real txs, ambiguous owner match with no instruction,
  Jupiter top-level instruction alone. Versioned tx + ALT (synthetic
  — no real ALT tx exists in repo evidence; a live probe of 7 recent
  pool txs found 0 with `loadedAddresses`, so the ordering is
  INFERRED from the documented `getTransaction` layout).
  Pre-fix vs post-fix demonstrated via `git stash`: pre-fix, both
  multi-hop pools raised `VaultIdentificationError` and the ALT shape
  raised out-of-range; post-fix, all three resolve correctly.
- `tests/unit/test_classifications.py` — **62 SYNTHETIC** tests
  (track (c)); `tests/integration/test_classifications_evidence.py`
  — **18 HISTORICAL EVIDENCE** tests, offline (real multi-hop tx
  vault deltas by address vs the saved correction record, five-pool
  verdicts, recorded measurements, versioned-tx/ALT shape).

## 5. Expanded Route C validation report

**File:** `research/signal_a/expanded_validation.md` (track (b),
commit `2922a11`) + addendum
`research/signal_a/expanded_validation_ADDENDUM_2026-12-03.md`
(coordinator; queued re-measurement outcome).
Recomputation script `scripts/validate_route_c_sample.py` (offline,
71 checks passed, 0 failed). Evidence
`evidence/route_c_validation_20261203/` (38 files).

Sample: 15 pools — the 5 originals (NOT re-measured) + 10 new pools
deliberately selected from `research/feasibility/sample.json`. All 9
selection criteria addressed (Raydium AMM by originals only;
PumpSwap ×9; ages 2024→Dec 2026; $32k–$3.8M; multi-hop,
LP-withdrawal, no-LP, price-move, variant coverage). T =
pool_created_at + 24h for every pool; `pool_created_at` verified
against the CoinGecko pool endpoint for all 15 (all matched
sample.json exactly, 3 Dec 2026).

**Two new corrections that move values (VERIFIED):**
1. **M3 Chadmas — the ACT pattern reproduced.** CoinGecko boundary
   is NOT on-chain-last: two later trades share its second (slot
   476066353, txIndex 161/169 vs boundary 93). Corrected
   **$32,289.84 → $32,070.13** (−$219.71, −0.68%). Balance deltas
   are dust (~$0.003); the move is repricing (token −1.31% within
   the same second). Corrected balances match the last trade's
   post-balances exactly.
2. **I5 ABR-duplicate — first pool where Route C is catastrophically
   wrong.** Boundary 86,187 s (~24 h) stale; an LP **remove of
   $115,435 lands 2 s after it** and empties the pool. Corrected
   **$115,741.13 → $0.00028** (−100.00%), from the remove tx's own
   post-balances (SOL 0.000000887, token 0.000037), plus a 100-tx
   sample (98 zero, 2 failed) and an exhaustive 16,695-signature
   walk (completeness verified by an extra page per vault returning
   0 further sigs). One caveat: the endpoint check matches SOL
   exactly but token differs by 25 base units of dust, so
   classification stays APPROXIMATE.

The five original pools' corrected values do NOT move
(ACT $749,581 / JOB $131,860 / ABR $3,802,283 / GROKTIMUS $84,454 /
Pnut $93,302). They were not re-measured; nothing here contradicts
them.

## 6. Pool-by-pool measurement classifications

Under track (c)'s rules (D-15), applied by track (b) to the sample
and by track (c) to the five originals:

| Pool | Program | L(T) USD | Classification |
|---|---|---|---|
| A4 ACT | Raydium AMM V4 | $749,581 | APPROXIMATE (~$3 bound, same-second ordering) |
| A5 Pnut | Raydium AMM V4 | $93,302 | EXACT |
| M1 JOB | PumpSwap | $131,860 | EXACT |
| M5 ABR | PumpSwap | $3,802,283 | EXACT |
| M2 GROKTIMUS | PumpSwap | $84,454 | EXACT |
| A1 CLAUDIA | PumpSwap | $65,865.05 | EXACT |
| A2 CATE | PumpSwap | $325,756.07 | EXACT |
| A3 ANSEM | PumpSwap | $35,446.26 | EXACT |
| M3 Chadmas dest | PumpSwap | $32,070.13 | APPROXIMATE (boundary not on-chain-last; repricing) |
| M4 KarenBench dest | PumpSwap | $175,011.88 | EXACT |
| I5 ABR-duplicate | PumpSwap | $0.00028 | APPROXIMATE (LP remove 2 s after stale boundary; dust caveat) |
| L1 OTIME | Raydium LaunchLab | — | UNAVAILABLE (LaunchLab shapes unhandled) |
| L2 FOMOGUY | Raydium LaunchLab | — | UNAVAILABLE (LaunchLab shapes unhandled) |
| X1 ACT/USDC | Meteora | — | UNAVAILABLE (USDC-quote; `trades/range` 400; outside SOL-quote design) |
| I4 KarenBench curve | pump.fun | — | UNAVAILABLE (bonding curve; no WSOL vault) |

Totals: **8 EXACT, 3 APPROXIMATE, 4 UNAVAILABLE.** The five
RECORDED (pre-fix) measurements are all APPROXIMATE under D-15
(intervening activity unchecked at record time). Classifications
live in `src/tailproof/liquidity/classifications.py` (rules version
`2026-12-03.1`); `attach_classification()` stamps classification +
reasons + rule version onto every measurement;
`aggregate_measurements()` totals EXACT only by default — including
non-EXACT requires loud opt-in (`include_non_exact=True` plus a
non-empty `non_exact_reason`), reported separately, never blended.

## 7. Independent verification of intervening vault events

- A1's walk was exhaustive (167/167 fetched: 0 trade, 0 LP, 130
  zero-delta, 37 failed). Valuation uncertainty is the binding error
  (side gaps 0.04%–4.09% on CPMM pools; A1 widest at 2.54%).
- **No in-window LP deposit was found anywhere** — deposit
  detection in-window remains UNVERIFIED.
- Decimals verified for all pools (mint byte-44 cross-check).
- `liquidity_events` alone cannot detect intervening LP events
  (Raydium/LaunchLab/Meteora 400; PumpSwap sparse, no time window)
  — the vault walk is the evidence. Also pinned down:
  `getSignaturesForAddress` `until` is EXCLUSIVE, so walk
  completeness must be proven by page size + blockTime.
- **Queued re-measurement (coordinator, this synthesis):**
  `scripts/remeasure_queued_pools.py` runs the fixed
  `identify_vaults` (commit `3e7ab60`) against the saved L1/L2/I4
  boundary transactions, offline, $0. Outcome: **all three still
  REFUSED** — L1/L2 (LaunchLab shapes not in `_layout_for`, 0 vaults
  owned by pool/V4 authority), I4 (bonding curve, 0 SOL / 1 token
  vault). Evidence:
  `evidence/route_c_validation_20261203/remeasure_L1_L2_I4_20261203T041500Z.json`
  (sha256 `e102e92f…9791`). The queue is closed by a determined
  outcome, not by success: **the fix covers Raydium AMM V4 +
  PumpSwap only.**

## 8. Measurement accuracy and uncertainty findings

- Exactness now has a decision procedure, not a feeling: boundary
  verified as the on-chain-last vault-touching tx ≤ T, intervening
  activity checked, both sides reconciled, valuation from the
  boundary trade's own prices. Where any of those is missing, the
  result is APPROXIMATE or UNAVAILABLE — never silently exact.
- Valuation uncertainty is the binding error (≈ half the side gap,
  ≤ ~0.8% on the five original pools; up to ~2% on the widest new
  pool, A1 at 2.54% side gap).
- The two corrections (M3 −0.68%, I5 −100%) both come from the same
  failure mode: **a boundary that is not on-chain-last**. I5 is the
  proof that a stale boundary can be catastrophically wrong, not
  just slightly off — an LP remove 2 s after the boundary emptied
  the pool. Any cohort run must verify on-chain-last for every pool,
  not assume the CoinGecko boundary is last.
- Public-RPC flakiness required walk-level retries throughout (e.g.
  A2 needed 3 walk attempts after `IncompleteRead` exhausted all 6
  client retries) — cohort-scale runs must treat burst failures as
  normal.
- **Evidence gap (D-18):** boundary trade USD prices are saved
  nowhere (originals or new pools) — only derived `sol_usd` /
  `token_usd` — so corrected USD totals reproduce arithmetically
  but prices cannot be re-derived offline. Future measurements must
  save the boundary `Trade` object.
- No independent reserve cross-check for L(T) exists yet;
  ground-truth accuracy beyond the fifteen pools is still open.
- CPMM/CLMM vault ownership/layouts unestablished (UNKNOWN) — such
  a boundary trade fails loud, never wrong data. ALT ordering
  verified live: `meta.loadedAddresses` is absent (not `None`) in
  all five saved boundary txs and the multi-hop tx, so ALT ordering
  remains INFERRED from the documented `getTransaction` layout.
  Why one program accepts both 17- and 18-account swap shapes is
  UNKNOWN; the length-keyed rule + balance verification makes the
  behaviour safe regardless. Multi-hop frequency at cohort scale
  UNKNOWN — the failure mode is removed, not measured.

## 9. Full test-suite results

**Coordinator's independent run (repo `.venv`, pytest, 3 Dec 2026):
310 passed, 0 failed (67.37 s).** Breakdown: baseline 204 +
track (a) 26 vault-discovery + track (c) 80 classification tests
(62 synthetic + 18 historical-evidence). Track (c)'s earlier run
showed 307 collected / 301 passed / 6 failed — the 6 were baseline
live ACT/Pnut tests failing on track (a)'s then-uncommitted code
(the 18-account shape); fixed by the length-keyed layout, and the
suite has been green since (track (a) re-verified 310/310; coordinator
re-verified 310/310). No pre-existing failures. Live tests
occasionally fail transiently on the public endpoint; re-running is
the correct response. Note: pytest is not in system Python (repo
`.venv` only).

## 10. Updated architecture and research documentation

- `docs/ARCHITECTURE.md` — Route C as measurement path with
  corrected L(T), new §2a classification flow, built-vs-planned.
- `docs/RESEARCH_STATUS.md` — Route C milestone section, corrected-L(T)
  classifications, multi-hop fix status, open questions updated.
- `docs/DECISIONS.md` — D-14 vault-identification method (from
  track (a)'s code as read), D-15 classification rules, D-16
  cohort-readiness verdict (see §14), D-17 LaunchLab/bonding-curve
  scope, D-18 boundary-Trade evidence gap.
- `research/PROVENANCE.md` — §6 records this milestone's artifacts,
  tracks, commits and hashes.
- `AGENTS.md` — stale lines corrected (repo now exists on GitHub
  and is pushed; CoinGecko usage updated) and the shared-file
  ownership wording reconciled for parallel-milestone work (tracks
  may edit shared files only when explicitly assigned, with
  coordinator reconciliation at synthesis — resolves the conflict
  track (c) flagged).

## 11. Updated provenance and decision records

See §10. `research/PROVENANCE.md` §6 lists every artifact of this
milestone with track, commit and sha256. New decisions: D-14 (vault
identification), D-15 (classification rules), D-16 (cohort-readiness
verdict), D-17 (LaunchLab/bonding-curve scope), D-18 (boundary Trade
object must be saved with every future measurement). No original
evidence was rewritten; corrections are dated addenda/decisions,
never silent edits. The frozen Signal A manifest is untouched.

## 12. Git commit hashes and pushed branch status

Local commits this milestone (branch `main`):

| Commit | Track | Contents |
|---|---|---|
| `f4a3d6a` | (a) | Initial multi-hop vault diagnosis (before any code change) |
| `3e7ab60` | (a) | Vault-by-address fix + ALT resolution + tests + evidence |
| `8793983` | (c) | Classifications module + 80 tests + docs/decisions |
| `8bab1c2` | (c) | Provenance §5 |
| `2922a11` | (b) | Expanded validation — 15-pool sample, M3 + I5 corrections, queue |
| *(this commit — see git log)* | coordinator | Re-measurement script + evidence + addendum + this report + D-16/D-17/D-18 + PROVENANCE §6 + AGENTS.md |

Remote: `origin` (dedicated GitHub-only key). Pushed by the
coordinator after the final independent suite run; remote verified
to match local (same HEAD commit, same tree) — see the
coordinator's final report for the push verification.

## 13. Remaining blockers

1. **Population frame — principal blocker, unchanged.** This
   milestone does not solve it.
2. **LaunchLab instruction shapes unhandled** (D-17): L1/L2
   UNAVAILABLE. Either add the shapes (LaunchLab IDL re-verified)
   or define the pilot cohort to exclude LaunchLab pools.
3. **Bonding curves structurally out of Route C** (D-17): no WSOL
   vault; two-sided valuation breaks (59–94% side gaps).
   Methodology decision required, not a measurement fix.
4. **Meteora USDC-quote pools out of scope** (X1): need a different
   source/method.
5. **CPMM/CLMM unhandled** (UNKNOWN ownership/layouts).
6. **Multi-hop frequency at cohort scale UNKNOWN**; needs a survey.
7. **Public-RPC reliability at cohort scale untested**; burst
   failures are normal and must be handled.
8. **No independent reserve cross-check for L(T)** (ground truth).
9. **In-window LP deposit detection UNVERIFIED** (none found in
   sample).
10. **Experiment-runner wiring does not exist yet:** the call site
    that stamps classifications onto measurements before the Signal
    A experiment consumes them belongs in
    `src/tailproof/experiments/` (documented integration point, D-15).
11. **Boundary Trade object not saved** (D-18) — prices cannot be
    re-derived offline for any measurement so far.

## 14. Recommendation: is Route C ready for cohort-scale use?

**CONDITIONAL NO for unrestricted cohort-scale use. CONDITIONAL GO
for a scoped pilot.** The distinction matters and is the whole
verdict:

- **GO — scoped pilot cohort**, restricted to Raydium AMM V4 +
  PumpSwap SOL-quote pools, with classification gating enforced
  (non-EXACT excluded by default; `require_exact()` /
  `aggregate_measurements()` already implement this). The
  measurement is deterministic, tested across 15 pools and both
  swap shapes, fail-loud on the rest, and every result is traceable
  to its evidence.
- **NO — full multi-program cohort**, until the D-17 decisions land
  (LaunchLab shapes or explicit exclusion; bonding-curve
  methodology) plus: boundary-Trade saving (D-18), a multi-hop
  frequency survey, RPC reliability at cohort scale, and an
  independent reserve cross-check.

Do NOT build the Feb–Sep indexer yet. Do NOT run the Signal A
backtest yet. Next steps in order: (1) founder decision on D-17
scope; (2) experiment-runner classification wiring; (3) multi-hop
frequency survey; (4) throughput/host decision for historical
extraction (unchanged from the delivery report). The $3,000 Bitquery
purchase remains off the table unless explicitly approved.
