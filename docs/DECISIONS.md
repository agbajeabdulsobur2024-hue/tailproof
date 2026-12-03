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

## Superseded

- **Broad "cheapest path" assignment (2 Dec 2026 evening):** five
  investigations (Old Faithful, Birdeye Lite, Bitquery, cohort design,
  Signal A measurement) with eight deliverables. SUPERSEDED the same
  evening by the targeted $0 assignment (D-01). Stopped before
  delivering; do not resume without a new decision.
- **"22 pools" feasibility headline:** arithmetic error, corrected to
  18 by the Phase 2 audit. The CONDITIONAL GO survives with corrected
  numbers.
