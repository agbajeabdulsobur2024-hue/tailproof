# Tailproof — verification and limitations

Moved from the README on 12 Dec 2026 so the README stays readable. Content preserved; dated figures keep their dates and builds.

## Judge verification (60–90 seconds, zero keys)

A judge with no account, no API key and no env config can verify
Tailproof end to end from the README, two ways. Both were measured
live on 9 Dec 2026 against the deployed app (build `7faa1dd`).

**Live — run a fresh JOB investigation.** Open
https://accomplished-optimism-production-d09a7522.up.railway.app/judge
and press **"Run the live JOB investigation →"**. The button starts
a live JOB investigation through the same web-to-agent path as
pasting the mint on the home page, then hands over to the report
when it lands. Measured 9 Dec 2026: **28.9 s** from button to
completed report (investigation `bc9ef79c96604aa5ad8e7922b1fd603a`,
generated 2026-12-09T07:22:41Z; a second run the same morning took
~28 s). Later fresh runs took 97–196 s, so the 60–90 s target is a warm-run target only; a cold first run after a deploy can exceed it.

What the judge should see on the report — the classifications
table (Section A, Overview), no score, no safe/scam verdict, ever:

| Finding | Classification | Figure |
| --- | --- | --- |
| Boundary liquidity | VERIFIED | **$131,859.82 EXACT** (rules 2026-12-03.3) |
| Trading activity, first 24 hours, measured pool | OBSERVED | 16,910 trades / $903,181.48, window complete |
| Pool set | OBSERVED | **27 pools** discovered, 1 measured |
| Token identity (mint) | VERIFIED | confidence **MEDIUM** |
| Whether this mint is the original token or a copycat | UNKNOWN | no mint chronology or manifest attestation — earliest-pool chronology is not mint chronology |

The table above is the demo record's own figures (investigation
`7d9b7560e66d43beaeb0bc0062ca3cdb`, generated 2026-12-10T18:28:00Z):
the pool count grows as new pools appear (27 on the demo record vs
17 on the retired 3 Dec record), and first-24h trading is complete
(16,910 trades / $903,181.48) where the retired record was
page-capped at 999 trades / $53,796.66 PARTIAL. Boundary liquidity
is identical in both — $131,859.82 EXACT — because Route C
re-measures it deterministically from the same boundary transaction.
The evidence-sufficiency verdict on every report is the engine's own text: "Checks run
as described below; no risk conclusion is drawn." Separately, the
conclusion carries an evidence-governed assessment (Inconclusive, Caution
advised, Elevated risk, High risk, or No major risks identified within
the checks completed — PR #20); assessment and verdict answer different
questions and are shown together, e.g. CASH serves High risk beside
INSUFFICIENT EVIDENCE with no verdict gate. There is no safety score.

**Frozen replay — check the classifications with no network.**
Open
https://accomplished-optimism-production-d09a7522.up.railway.app/judge?demo=1
(or run `python scripts/judge.py fixture` from a repo checkout).
It replays the frozen demo JOB record (investigation
`7d9b7560e66d43beaeb0bc0062ca3cdb`, generated 2026-12-10T18:28:00Z)
through the same report page, with zero network calls — the data is
bundled with the page, so it renders with the backend stopped and
the providers unreachable. The page shows the fixture's sha256
(`bf5301a7e73a7f10d5fe0b89d0c3e4aed26086e4226fbcf01bc9bb17ca5d3bc5`);
the same record is served by `GET /api/judge/fixture` with its
provenance, and the frozen file lives at
`evidence/judge/job-fixture-7d9b7560.json`. The replay's
classifications table is the same five rows as the live run, with
the demo figures: boundary $131,859.82 EXACT, 16,910 trades /
$903,181.48 complete, 27 pools, identity MEDIUM, original/copycat
UNKNOWN (creator identified — see §10). The retired 3 Dec record's
frozen file is preserved at
`evidence/judge/job-fixture-aa440eb7-2026-12-03.json`.

**From the command line.** `python scripts/judge.py live` runs the
live path above and prints the elapsed time plus the
classifications table. `python scripts/judge.py fixture` prints the
same table from the frozen record with zero network calls.
`python scripts/build_job_fixture.py --check` verifies the frozen
fixture against a rebuild from the repo's own evidence.

## Limitations — read before judging

- **Pool coverage is partial.** Only D-19-eligible pools are measured
  on-chain (Route C scope: Raydium AMM V4 / PumpSwap SOL-quote). JOB, live run 7 Dec 2026: 26 pools discovered, 1 measured (the boundary pool); the other 25 were rejected by the D-19 eligibility gate before measurement and are identified only. The 3 Dec 2026 JOB check measured 1 of 17 pools discovered then. Executable liquidity (PR #35) is landed and live-verified on stored records only: coverage 1 of 27 pools, token-wide liquidity UNKNOWN, aggregation gate not passed, and real-record (fresh-investigation) validation not yet achieved.
- **Identity is MEDIUM on originality.** The mint is the token
  (VERIFIED); whether it is the original rather than a copycat is
  UNKNOWN beyond name/symbol and metadata-authority checks. LaunchLab: Not applicable — launched on Pump.fun.
- **No safety score, no safe/scam verdict.** The verdict is always
  "Checks run as described below; no risk conclusion is drawn."
  Signal A is UNVALIDATED and its experiment verdict is INCONCLUSIVE.
- **Live verification of the newest merges.** The merges listed
  under "Since 6 Dec 2026" (now in BUILD-LOG.md) are on `main` at `8ade577b`, and
  PRs #18–#52 have since landed on top of it (current build
  `55ce569` in the header history in BUILD-LOG.md (superseded by `c171a4e`); live `/health` ok at that SHA,
  11 Dec 2026 ~23:57 WAT, and signed-in monitoring proven live
  18:09–18:11 WAT the same day); full end-to-end live
  re-verification of that newest build is not claimed here —
  end-to-end live re-verification for this README passed 5 PASS /
  0 PARTIAL / 0 FAIL on `0dc99a3` and 4 PASS / 1 PARTIAL / 0 FAIL on
  `e9aeaf5` (9 Dec 2026; the single partial is the seeded record
  predating §10), and 7 PASS / 0 PARTIAL / 0 FAIL on `e97e9be`
  (9 Dec 2026; static checks only); Groq error-detail logging (`b04ba62`) 2 PASS / 0 FAIL / 2 AWAITING at verify time (end-to-end capture since proven by natural 429s); 584 retrieval fix (`d5d1908`) 2 PASS / 0 FAIL / 3 OWED-on-budget, rows fix proven end to end in the re-run; panel-freeze fix (`b6bfdbc`) 7 PASS / 0 FAIL / 0 INCONCLUSIVE and plan-copy fix (`c608984`) 4/4 PASS (9 Dec 2026); Phase 2 readability lanes R7, R4, F3, F4, R2, R5 merged and live on `8ade577b` (R5 deployment `2922464c` live-verified).

## Verification status

- **Backend suite (6 Dec 2026, merged `main` `8554a5b`):** standard run (live files excluded) 1,659 passed,
  15 skipped, 0 failures; live-Postgres run (scratch
  database, local PostgreSQL 16) 1,673 passed, 1 skipped,
  0 failures. Zero live CoinGecko calls in either run — the two
  live files `tests/integration/test_route_c_live.py` and
  `test_route_c_accuracy_live.py` are always excluded from routine runs.
- **Backend suite (9 Dec 2026, `main` `d5d1908`, this README):**
  standard run (live files excluded) 2,540 passed, 19 skipped,
  0 failed, in 176.01 s. The known pre-existing websocket-proxy test
  (`tests/unit/test_websocket_capture.py::test_connect_via_proxy_issues_connect_and_tunnels`)
  passed in this run; it remains a documented flake — reproduced
  identically on base in prior lanes, and its failure mechanism (fake
  proxy `200` plus origin bytes in one TCP segment) was diagnosed at
  `e9aeaf5`. Zero live
  CoinGecko calls in this run. No live-Postgres run was done at
  `d5d1908` for this README. Frontend: `tsc` / `eslint` / `next build` clean on
  `d5d1908` (18/18 pages incl `/judge` and the evidence-viewer route);
  frontend unit tests were not run in that lane's gate (smoke check
  only: `tsc` / `eslint` / `next build`).
  The proper frontend is merged (`600d688`) and deployed, and the
  Precision spec rework is merged (`d0cde4a`) and deployed — the
  deployed app serves the current frontend.
- **Live verification (6 Dec 2026, acceptance run 3, deployed SHA
  `9653283`):** a fresh end-to-end investigation ran on the deployed
  app — ABR, boundary liquidity **$3,802,282.52 EXACT**, completed in
  7.5 s on 16 live CoinGecko calls, on the correct mint
  `R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump`; full 9-section
  report, 2 VERIFIED / 1 OBSERVED / 1 UNKNOWN / 0 INFERRED. The
  deployed app has since moved to `8554a5b` (tests-only delta from
  `22c1b44`, so the investigation surface is unchanged). The Groq
  follow-up path was re-proven live the same day (provider `groq`,
  fallback `false`, 1 real retrieval tool call, 4.13 s, zero new
  CoinGecko calls, quoting the exact figure
  $3,802,282.516205977). Earlier live runs (4 Dec 2026): ABR and
  GROKTIMUS investigations completed end to end on the deployed app;
  breaker verified live; Groq-through-app verified live; restart
  persistence verified (all records survive an API restart). Evidence payloads persist across redeploys via the Railway volume (proven 9/9 after two redeploys, 9 Dec 2026), and checkpoint reuse across a redeploy is now proven in use: Investigation A (record `419643d23a6e4b0da72b9cbd3b9839e6`) ran on build `8ecf916`; the bubble-map landing redeployed production to `99ac75e`; and Investigation B (record `4e2ff424980e4913bd269e5252cdcae8`), the first JOB investigation on the new build, reproduced identical figures (16,910 trades, $903,181.48 complete, 172 pages) with 2 trades/range calls versus roughly 171 for a full refetch, so the checkpoint/aggregate survived the redeploy on the evidence volume and was reused — although why 2 trades/range calls recur every run is unexplained and disclosed. Criterion 10 is DONE on founder ruling (11 Dec 2026) on the combined persistence and failure-survival evidence, with one disclosed limit: the live CoinGecko-key-disabled production observation was not completed (first attempt inconclusive; the defect it exposed was root-caused, fixed in PR #40, independently verified and deployed, with monitor-worker recovery observed live).
- **Not yet verified:** live persistence failure-injection (code-verified
  only); the D-A6 live re-proof ("What about BONK" guard — zero CoinGecko
  calls, dispatch only); a replan/continuation for a closable gap (never
  demonstrated);
  LLMPlanner producing a valid plan live (wired to Groq in production,
  never observed). The CoinGecko identity-artifact gap is CLOSED: WS3 (merged
  5 Dec 2026, `596040c`) stores the CoinGecko token→pools response as an
  evidence artifact, so the identity finding now carries evidence refs.
  Known open items: D-INT-2 (async turns shipped and deployed; live re-proof on the current build owed), D-INT-3 (deterministic fallback dumps the generic
  report for out-of-scope questions), D-INT-4 (live Groq turn records
  `tool_calls: []` while citing tool facts), M-10 residual (backend creates a session on a bare
  availability probe). The monitor worker is deployed and running
  (live `/health` 7 Dec ~10:07 WAT: `worker.status: healthy`,
  `tick_count: 859` — on 6 Dec ~15:00 WAT it was not yet deployed:
  `worker.status: "unknown"`, `tick_count: 0`); the Telegram worker
  IS deployed as a separate Railway service; live `/investigate`
  ran 6 Dec 22:47 WAT; the `/link` round-trip has still never run
  (see "Telegram" in ARCHITECTURE-DETAIL.md).

