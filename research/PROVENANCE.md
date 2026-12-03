# Tailproof — Research Provenance

**Updated: 3 Dec 2026.** Every imported artifact, its source, and its
integrity hash. "Verbatim" means byte-identical to the source at
import time (verified with `diff` for text files, sha256 below).
Nothing in `research/` has been edited after import; the frozen
manifest must never be edited in place. Large raw collections were
NOT copied — see §3.

## 1. Copied verbatim into this repo

| Repo path | Source path (absolute) | Date | sha256 | Status |
|---|---|---|---|---|
| `research/signal_a/EXPERIMENT_MANIFEST_v1_2026-12-02.md` | `/home/hatch/workspace/tailproof-experiment/manifest/EXPERIMENT_MANIFEST_v1_2026-12-02.md` | 2 Dec 2026 | `dd603be3e7b4458ceeccc42331434137689aa8450e6f0ab3f9b231e859d20da5` | Verbatim |
| `research/manifest/POPULATION_MANIFEST_v1_2026-12-02.md` | `/home/hatch/workspace/tailproof-experiment/population/POPULATION_MANIFEST_v1_2026-12-02.md` | 2 Dec 2026 | `245ab9510a8a078deb055ba66b92a5e791bc38afdc9c73cb92a42ca523052a54` | Verbatim |
| `research/manifest/DATA_COVERAGE_v1_2026-12-02.md` | `/home/hatch/workspace/tailproof-experiment/data/DATA_COVERAGE_v1_2026-12-02.md` | 2 Dec 2026 | `461469816a45e2e6ff9a3c6566d9e4bdbbe59cd7715c1b62be3675c80bdbcc48` | Verbatim |
| `research/population/keyless_sources.md` | `/home/hatch/workspace/tailproof-experiment/parts/keyless_sources.md` | 2 Dec 2026 | `5f35aad389920aeb8aaa6f747a9fd8e5094f8894a43651041d0cd157dbfaca9a` | Verbatim — research note, not ground truth |
| `research/population/sta_comparison.md` | `/home/hatch/workspace/tailproof-experiment/parts/sta_comparison.md` | 2 Dec 2026 | `afec3202b69eaf22cf3de4e4cbb0a2c4f12fbec16c0171fcb92568b429f9c257` | Verbatim — research note, not ground truth |
| `research/validation/REPORT.md` | `/home/hatch/workspace/tailproof-validation/REPORT.md` | 2 Dec 2026 | `f4fc14d386b6b6f105865ee474ef5ea8660e5b7dbb79a144ce00364137d311a7` | Verbatim |
| `research/validation/parts/part1_audit.md` | `/home/hatch/workspace/tailproof-validation/parts/part1_audit.md` | 2 Dec 2026 | `0f272cf1da9e30170c385b8f7ffc5ce2eb4ce7462eb7d93f2509d261fb54b2de` | Verbatim |
| `research/validation/parts/part2_population.md` | `/home/hatch/workspace/tailproof-validation/parts/part2_population.md` | 2 Dec 2026 | `c3e02ba352038461362c31c91c754542e5c941c5b8b78bbd6cdda7746d4ece1e` | Verbatim |
| `research/validation/parts/part3_providers.md` | `/home/hatch/workspace/tailproof-validation/parts/part3_providers.md` | 2 Dec 2026 | `134bb80db83975479a7bc447e97260b2745865bd91b2785ec081c60ba37d7f0b` | Verbatim |
| `research/validation/parts/part4_signals.md` | `/home/hatch/workspace/tailproof-validation/parts/part4_signals.md` | 2 Dec 2026 | `98e4a7a8ed3856c6ffe61daef297afda8f62a341bc5337e3a53f8e57e12d10ad` | Verbatim |
| `research/validation/parts/part5_7_identity_experience.md` | `/home/hatch/workspace/tailproof-validation/parts/part5_7_identity_experience.md` | 2 Dec 2026 | `3105c5d593933028c55738a67285cbd347d83c426c6437f614610fed9e25fa59` | Verbatim |
| `research/validation/parts/part6_market.md` | `/home/hatch/workspace/tailproof-validation/parts/part6_market.md` | 2 Dec 2026 | `269f03b7f72787fcb083b33df910bee957b8956ded5a8ad21a50ab009c98d33b` | Verbatim |
| `research/feasibility/sample.json` | `/home/hatch/workspace/tailproof-feasibility/sample.json` | 2 Dec 2026 | `d96ca881310eae224c31fc5a42fed5f34b86c8dab956cb7fe7ea5fb53c26171f` | Verbatim — 18 pools (the "22 pools" headline in the feasibility report is a corrected counting error) |
| `evidence/reports/feasibility-REPORT.md` | `/home/hatch/workspace/tailproof-feasibility/REPORT.md` | 2 Dec 2026 | `d87375dfac2efc7ccfc61db212d1f161aecc20ec9423d7945cba40644e4c5735` | Verbatim |
| `evidence/reports/validation-REPORT.md` | `/home/hatch/workspace/tailproof-validation/REPORT.md` | 2 Dec 2026 | `f4fc14d386b6b6f105865ee474ef5ea8660e5b7dbb79a144ce00364137d311a7` | Verbatim (same file as `research/validation/REPORT.md`) |
| `evidence/reports/experiment-REPORT.md` | `/home/hatch/workspace/tailproof-experiment/REPORT.md` | 2 Dec 2026 | `b1e47303da407df012e070a0d7fb08fc9750440be0d5d83e25f8d2a57cef2dfe` | Verbatim (includes the Birdeye + CoinGecko keyed-probe addenda) |
| `evidence/reports/free-path-REPORT.md` | `/home/hatch/workspace/tailproof-experiment/free-path/REPORT.md` | 2 Dec 2026 | `4149fd4e6fa6cc6be4c3ecf863ddd19e81fca75585e78c22662f0c7fbd79c592` | Verbatim |
| `evidence/reports/trade-count-survey-REPORT.md` | `/home/hatch/workspace/tailproof-experiment/free-path/trade-count-survey/REPORT.md` | 2 Dec 2026 | `791c69bb1c26180d5594e962712e30bcf0998f9ebca4209bca9a71dd2403b3bd` | Verbatim |

Verification: every text file above was compared with `diff` against
its source at import time — all identical. The experiment report's
frozen signal code (`code/signal_a.py`) was NOT copied; code lives
under `src/`/`tests/` on other tracks. Its full sha256, as recorded in
the pre-existing skeleton file `research/manifest/EXPERIMENT_MANIFEST_V1.json`
(a machine-readable transcription of the frozen manifest; the markdown
is authoritative, and that JSON was part of the repo skeleton, not
written by this track), is
`769bebc5b466c77e5a9eb78c27996695b91d0f9fd462c537e22536d579d1f709`,
and the JSON's recorded sha256 for the markdown manifest
(`dd603be3…20da5`) matches the copy in this repo. That JSON also
references a `research/manifest/AMENDMENTS.md` that does not exist yet;
creating it is for a future manifest-amendment decision, not this track.

## 4. Created in this repo during the build (coordinator synthesis, 3 Dec 2026)

These were written by the build tracks, not imported. Provenance is
track + commit; sha256 taken at synthesis time.

| Repo path | Author track / commit | Date | sha256 | Status |
|---|---|---|---|---|
| `research/signal_a/route_c_accuracy_investigation.md` | Track C (verification) / `b2b9a0c` | 3 Dec 2026 | `9d933296b5d093d7b26e23a4eb9e0ea843ebf1b077be90c73afd72669ae0607b` | Original investigation; supersedes the 2 Dec recorded L(T) values (see D-13) |
| `research/population/old_faithful_one_day_report.md` | Track D (population) / `4a29f42` | 3 Dec 2026 | `ef72ad9ad133b8879bbd3e4af833174d2e02a2ff772480174b80253d7a790296` | Original investigation; proves the 427 is a ~2.2 h truncated slice (see D-10, D-11) |
| `evidence/reports/trade-count-survey-ADDENDUM_2026-12-03.md` | Coordinator synthesis | 3 Dec 2026 | — (written at synthesis; see git log) | Addendum only; the original survey report was NOT edited |

## 2. Referenced, not copied (small files in the research workspace)

These are cited in the imported reports and are small enough to
reference by path + hash rather than duplicate:

| File | sha256 |
|---|---|
| `/home/hatch/workspace/tailproof-experiment/evidence/birdeye_keyed_probes/PROBE_REPORT_2026-12-02.md` | `99027007a2ee48eeadf87b7f0e88cc14bb4e2df7e1231c0e38e80aad3e71d294` |
| `/home/hatch/workspace/tailproof-experiment/evidence/coingecko_keyed_probes/PROBE_REPORT_2026-12-02.md` | `defce1d4597c876c58ff19b10585a9dfd6c2ef4ba48d87347f6c4bbda1cad779` |
| `/home/hatch/workspace/tailproof-experiment/free-path/trade-count-survey/evidence/survey_state.json` | `a60983373474c36399b82a26506128d2d58fea46ccaf043b621b2bb5383f56f8` |
| `/home/hatch/workspace/tailproof-experiment/free-path/trade-count-survey/evidence/sample_design.json` | `f2be7373b9ae6a812ea2ea03d38bd683eaf03a6ff46ea977a73a4059e16d7519` |
| `/home/hatch/workspace/tailproof-experiment/free-path/trade-count-survey/evidence/bitquery_random_draw_seed20261202.json` | `88010f359c5e46b132dc2c115d93c325a2937a3d905caf4e0b0b668434f06589` |
| `/home/hatch/workspace/tailproof-experiment/free-path/trade-count-survey/evidence/bitquery_create_pool_frame.json` | `f2d0c4c379c76e44b0b639cf330e7e51e8193ac224c17b81be2a05fc07d4ee4e` |

## 3. Large raw collections — NOT copied (referenced by path + hash)

Per `.gitignore` (`*.parquet`, `**/*_page*.json`, `*.log`). Combined
hashes below are `find <dir> -type f | sort | xargs sha256sum |
sha256sum` over the directory as it stood on 2 Dec 2026; they cover
every file in the directory, so a later addition would change them.
Recompute before relying on them.

| Collection | Path | Size / files | Combined sha256 |
|---|---|---|---|
| Bitquery free Parquet sample (1,333 rows, 1 Oct 2026) | `/home/hatch/workspace/tailproof-experiment/free-path/evidence/bitquery_sample_20261001_20261202T185252Z.parquet` | 362,705 bytes | `961dbbf32d4c7e3dc402679dabc2dafeb87da70adff0f41e07d9b0a7db6fd82b` |
| Free-path evidence (replay raw trade pages, JOB volume pages, boundary trades/txs, logs) | `/home/hatch/workspace/tailproof-experiment/free-path/evidence/` | 36,138,529 bytes / 356 files (incl. 172 JOB `volsum_page` files, 146 replay `replay_trades_page` files) | `547860473ba05800bac836fcab4553f3a26266a0de4eac877c7894683aa914db` |
| Trade-count survey evidence (raw page-1 responses, chunk logs, survey state) | `/home/hatch/workspace/tailproof-experiment/free-path/trade-count-survey/evidence/` | 4,457,811 bytes / 60 files | `99e330dc9ad9fea2295078193dccb65d0549b078be9920d3e45fa799bf91df12` |

Also not copied: the feasibility workspace's `raw/` cache (136 cached
GeckoTerminal responses) under
`/home/hatch/workspace/tailproof-feasibility/raw/` — referenced by the
feasibility and validation reports; no per-directory hash was computed
for it in this import (it predates this repo's evidence rules and the
audit notes its cache overwrote transient empty responses).

## 4. Summarised, not copied

`docs/RESEARCH_STATUS.md`, `docs/DATA_SOURCES.md`, and
`docs/PRODUCT.md` summarise the reports above. Summaries are not a
substitute for the source reports: where a summary and a report
disagree, the report governs and the discrepancy should be recorded
in `docs/DECISIONS.md`.

## 5. Created in this repo during the Route C milestone (tracks (a) + (c), 3 Dec 2026)

Work in parallel: track (a) multi-hop vault discovery, track (c)
measurement classifications + tests + docs/provenance. $0 spent.
No Scout code touched. Track (a)'s implementation files were
uncommitted at the time this section was written (its working-tree
changes to `src/tailproof/liquidity/route_c.py`,
`src/tailproof/providers/solana_rpc/client.py`, and its new
`tests/unit/test_vault_discovery.py` and
`evidence/route_c_validation_20261203/` are track (a)'s to commit
and record — they are NOT listed with hashes here, because an
uncommitted working-tree file has no stable hash to record).

| Repo path | Author track / commit | Date | sha256 | Status |
|---|---|---|---|---|
| `research/signal_a/multihop_diagnosis.md` | Track (a) / `f4a3d6a` | 3 Dec 2026 | `26e65ef4943848ee341b3125f13727e7483d71805d2f3843d039d4ef1b13f019` | Original diagnosis (committed); `find_vaults` owner+mint-only refusal reproduced on the real ACT multi-hop tx; fix design Layer 1 instruction-layout / Layer 2 owner-unique / Layer 3 fail-loud (see D-14) |
| `src/tailproof/liquidity/classifications.py` | Track (c) / `8793983` | 3 Dec 2026 | `2e0e602397525cce108d582b967bd400504904879983bdeb1f04ee9b946ae08a` | Original module; EXACT/APPROXIMATE/UNAVAILABLE rules v2026-12-03.1, aggregation guard (see D-15) |
| `tests/unit/test_classifications.py` | Track (c) / `8793983` | 3 Dec 2026 | `646efb29fc34604beedaac04887b9caa58ad8f52ec119d984da1123ccc68d989` | Original tests; SYNTHETIC fixtures (62 tests) |
| `tests/integration/test_classifications_evidence.py` | Track (c) / `8793983` | 3 Dec 2026 | `4345664cbfa4c05bdccf45c852fa7db4717eda61346bbe6bfa0cffa66d0beaa7` | Original tests; HISTORICAL EVIDENCE offline (18 tests) |
| `docs/ARCHITECTURE.md` | Track (c) / `8793983` | 3 Dec 2026 | `2a50c8053acf12f4ab6dcec94f3b768ec94ff97c81fed235a74c43ced05213a6` | Updated: Route C as measurement path, classification flow (§2a), built-vs-planned |
| `docs/RESEARCH_STATUS.md` | Track (c) / `8793983` | 3 Dec 2026 | `9af832d685933a4b6449a37840e4afa9242ea6cad1023a14cdb1704e77a2ed93` | Updated: current validation state, corrected L(T) classifications, multi-hop fix status |
| `docs/DECISIONS.md` | Track (c) / `8793983` | 3 Dec 2026 | `235e8cbe40bc49116101de7d33562c246e1812923a03fb523bd24990a73239fd` | Updated: D-14 vault-identification method, D-15 classification rules, D-16 cohort-readiness PENDING |
| `research/PROVENANCE.md` | Track (c) / (this commit — see git log) | 3 Dec 2026 | — (this file; hash not self-recorded) | Updated: this §5 |

Test-suite record for this milestone: baseline 204 passed, 0 failed
(3 Dec 2026, before the milestone); final full run 307 collected,
301 passed, 6 failed — the 6 are baseline live ACT/Pnut tests
failing on track (a)'s uncommitted `route_c.py` (see
`docs/RESEARCH_STATUS.md` and D-14); track (c) 80/80 pass,
track (a)'s `test_vault_discovery.py` 23/23 pass. No CoinGecko spend
beyond the live-test calls inside the suite runs; $0 total.

## 6. Created in this repo during the Route C milestone, continued (track (b) + coordinator synthesis, 3 Dec 2026)

Correction to §5's test-suite record: the "301 passed, 6 failed"
figure was track (c)'s run against track (a)'s then-uncommitted
code. The final state, verified by track (a) and independently by
the coordinator: **310 passed, 0 failed** (coordinator's run:
67.37 s, 3 Dec 2026). The 6 failures were the 18-account
direct-swap shape, fixed by the length-keyed layout in `3e7ab60`.

| Repo path | Author track / commit | Date | sha256 | Status |
|---|---|---|---|---|
| `research/signal_a/multihop_diagnosis.md` | Track (a) / `f4a3d6a` (+ §11 addendum in `3e7ab60`) | 3 Dec 2026 | `26e65ef4943848ee341b3125f13727e7483d71805d2f3843d039d4ef1b13f019` | Initial diagnosis (committed before any code change); §11 corrects §6.2 (17- vs 18-account swap shapes) |
| `src/tailproof/liquidity/route_c.py` | Track (a) / `3e7ab60` | 3 Dec 2026 | `39a46e20dc3b4d47…` (first 16 hex; full hash in git) | `identify_vaults()` Layer 1 instruction-layout (Raydium AMM V4 length-keyed, PumpSwap) + Layer 2 owner-unique + Layer 3 fail-loud; `VaultIdentification` return contract |
| `src/tailproof/providers/solana_rpc/client.py` | Track (a) / `3e7ab60` | 3 Dec 2026 | `5951a225ed32b758…` | `resolve_account_keys()` (static + loaded-writable + loaded-readonly) |
| `tests/unit/test_vault_discovery.py` | Track (a) / `3e7ab60` | 3 Dec 2026 | `9543bcb69d491a5d…` | 26 tests (real multi-hop + direct boundary txs; pre-fix vs post-fix via `git stash`) |
| `evidence/route_c_accuracy_20261202/ACT_true_boundary_tx_3kBXwsNv.json` | Track (a) / `3e7ab60` | 3 Dec 2026 | `ba3717e4…` (per track (a) report) | Corrected ACT boundary tx (public RPC, $0) |
| `evidence/route_c_accuracy_20261202/Pnut_true_boundary_tx_3e6oshYGGBtg.json` | Track (a) / `3e7ab60` | 3 Dec 2026 | `79414076…` (per track (a) report) | Corrected Pnut boundary tx (public RPC, $0) |
| `research/signal_a/expanded_validation.md` | Track (b) / `2922a11` | 3 Dec 2026 | `58957a0bf155b1e3…` | 15-pool validation report; M3 + I5 corrections; per-pool classifications |
| `scripts/validate_route_c_sample.py` | Track (b) / `2922a11` | 3 Dec 2026 | `dde8c0596090b98d…` | Offline recomputation; 71 checks passed, 0 failed |
| `evidence/route_c_validation_20261203/` | Track (b) / `2922a11` | 3 Dec 2026 | `SAMPLE.json  f9fd1ff32fbbd101…`; 38 files total | Per-pool routec/investigation/walk evidence (see `SAMPLE.json` for the design) |
| `scripts/remeasure_queued_pools.py` | Coordinator / (this synthesis commit — see git log) | 3 Dec 2026 | — (this commit) | Re-ran fixed `identify_vaults` on saved L1/L2/I4 boundary txs; all three REFUSED (see addendum) |
| `evidence/route_c_validation_20261203/remeasure_L1_L2_I4_20261203T041500Z.json` | Coordinator / (this synthesis commit) | 3 Dec 2026 | `e102e92f3bdef9431beb36607cd41aa768756b227dcf05dfc8f6941776239791` | Queued re-measurement results (L1/L2/I4 REFUSED) |
| `research/signal_a/expanded_validation_ADDENDUM_2026-12-03.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (this commit) | Queue closure: fix covers Raydium AMM V4 + PumpSwap only (D-17) |
| `docs/DELIVERY_2026-12-03_ROUTE_C.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (this commit) | Milestone delivery report (14 deliverables) |
| `docs/DECISIONS.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (this commit) | D-16 verdict (CONDITIONAL NO / CONDITIONAL GO scoped pilot), D-17, D-18 |
| `docs/RESEARCH_STATUS.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (this commit) | Milestone section + at-a-glance + open questions updated to final state |
| `AGENTS.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (this commit) | Stale GitHub lines corrected; shared-file ownership wording reconciled |

CoinGecko usage at synthesis: **4,206 / 500,000 calls used**
(read live by the coordinator, 3 Dec 2026). Sequence of `/key`
readings this milestone: 3,989 (delivery synthesis) → 4,012
(track (b) start) → 4,178 (track (a) finish) → 4,205
(track (b) finish) → 4,206 (coordinator synthesis). Total
milestone spend: 217 calls, all live-test and probe calls. $0 total.

## 7. Created in this repo during the Measurement Integrity Audit and D-17 Lock (tracks (a)+(b)+(c) + coordinator synthesis, 3 Dec 2026)

Founder review of the Route C milestone (3 Dec 2026 ~05:23 WAT):
engineering milestone successful, but the Signal A experiment NOT
yet authorised to consume the measurements; two issues — (A) the
classification table contradicts the report, (B) LP deposit
detection remains unverified — plus the founder-approved D-17 scope
lock. $0 spent. No Scout code touched. No backtest run. No Feb–Sep
extraction.

| Repo path | Author track / commit | Date | sha256 | Status |
|---|---|---|---|---|
| `research/signal_a/classification_reconciliation.md` | Track (a) / `b4f54a1` | 3 Dec 2026 | `bba8cb44f3b0ab738e44a89e39c047a1cc6b350933e18fe793cf018e3cad9aaa` | Pool-by-pool reconciliation (15 pools, 9 fields each); root cause: RECORDED vs CORRECTED records conflated, table assembled by hand; A1 EXACT → APPROXIMATE; tally 7/4/4 (D-20). Disclosure: report file overwritten mid-write and rebuilt from verified findings; §§4–9 + appendix unaffected |
| `src/tailproof/liquidity/classifications.py` | Track (a) `b4f54a1` (v2026-12-03.2) + track (b) code in same commit (v2026-12-03.3) | 3 Dec 2026 | — (see git; rules v2026-12-03.3) | Rules v2026-12-03.2: record identity + `intervening_check_partial`; v2026-12-03.3: walk-completeness + deposit-detection gates (D-21). Commit-sweep note: the 3.3 code landed inside `b4f54a1`, whose message names only track (a); history not rewritten (see D-21) |
| `tests/unit/test_classification_reconciliation.py` | Track (a) / `b4f54a1` | 3 Dec 2026 | — (see git) | 11 tests, synthetic |
| `tests/integration/test_classification_reconciliation_evidence.py` | Track (a) / `b4f54a1` | 3 Dec 2026 | — (see git) | 30 tests, historical-evidence / CONSTRUCTED as labelled |
| `research/signal_a/lp_deposit_detection.md` | Track (b) / `ee590ab` | 3 Dec 2026 | `5525d21d7fc5c6eda6f09bdcf77ed60e573c4e4e3fa69f2ae5602b52c6e6fa2b` | Six-question investigation; real deposits for both programs; VERIFIED blind spot in shape-only classification (A1 buy+deposit, withdraw+sell); rules v2026-12-03.3 + D-21; before/after 7/4/4 → 0/11/4 |
| `src/tailproof/liquidity/events.py` | Track (b) / `ee590ab` | 3 Dec 2026 | `85db7d118b4de0ccc4b26ff9ebe7cdf3dd1c14d5906c2e46575d0af33db86c12` | Discriminator-first event classifier (deposit/withdrawal/trade/fee_claim/mixed/creation/zero_delta/failed/unknown); `DEPOSIT_DETECTION_ATTESTATIONS` |
| `tests/unit/test_lp_deposit_detection.py` | Track (b) / `ee590ab` | 3 Dec 2026 | `5edcf0b492bb08d7480647657919012c5a76ceb241a15aafd2a5ca1f54913d65` | 38 tests, offline; real-evidence + labelled-synthetic + rule tests |
| `evidence/route_c_validation_20261203/` (11 new files) | Track (b) / `ee590ab` | 3 Dec 2026 | sha256s in `research/signal_a/lp_deposit_detection.md` | Raydium/PumpSwap deposit + withdraw txs, A1 LP mint census, mixed txs, failed deposit, Raydium walk signatures |
| `src/tailproof/experiments/eligibility.py` | Track (c) / `00d32cf` | 3 Dec 2026 | `5ba366f6b4ffcf7a0d208d56f8ea1dc55c008944a616e2c0b508434e3480534e` | Experiment-runner gate: D-19 scope enforcement, EXACT-only default, loud non-EXACT opt-in, event-verification evidence required (REJECT, not downgrade), BoundaryTrade persistence (D-18) |
| `tests/test_eligibility.py` | Track (c) / `00d32cf` | 3 Dec 2026 | `0dadb9e38f335921d8ea9505cb62912565ff1722305cdfe6de07a23ccc1d08ad` | 41 tests covering every eligibility contract |
| `docs/DECISIONS.md` | Tracks (a)(b)(c) + coordinator synthesis | 3 Dec 2026 | — (see git) | D-19 (D-17 scope lock, founder), D-20 (reconciliation, tally 7/4/4), D-21 (deposit detection, rules v2026-12-03.3, tally 0/11/4), D-22 (audit synthesis, operative tally 0/11/4); dated correction notes on D-16 and D-19 |
| `docs/DELIVERY_2026-12-03_AUDIT.md` | Coordinator / (this synthesis commit — see git log) | 3 Dec 2026 | `8a40fd31aef60e0e10cc06d1a6993c6d86626f69921f6a9890a7cff98f9785c0` | Audit delivery report (8 deliverables) |
| `docs/DELIVERY_2026-12-03_ROUTE_C.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (see git) | Dated correction note added (§6 tally 8/3/4 superseded); original text preserved |
| `research/signal_a/expanded_validation.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (see git) | Dated correction note added (§6 tally 8/3/4 superseded); original text preserved |
| `docs/RESEARCH_STATUS.md` | Coordinator / (this synthesis commit) | 3 Dec 2026 | — (see git) | Tally corrections (8/3/4 → 0/11/4, D-22); eligibility-test count corrected 38 → 41 |
| `src/tailproof/liquidity/route_c.py` | Synthesis fix / `9265147` | 3 Dec 2026 | — (see git) | Comment only, no logic: LP layouts differ from swap layouts (PumpSwap deposit [9]/[10] vs swap [7]/[8]; Raydium [6]/[7] vs [4]/[5] or [5]/[6]); the shared-slots claim was VERIFIED FALSE |

Test-suite record for this milestone: the v2026-12-03.3 gates
introduced 50 failures (coordinator's independent run: 50 failed,
380 passed) in tests written against v2026-12-03.1/2. Fixed in
commit `9265147` by updating test expectations to the new rules
(real pools) and supplying the new required fields to synthetic
fixtures only — no attestation field added to any real-pool record,
no rule weakened. Final state, verified by the coordinator:
**430 passed, 0 failed** (429 passed + 1 transient live-RPC
failure in `test_live_vault_walk_net_delta_matches_investigation[JOB]`,
passed on re-run).

CoinGecko usage at synthesis: **4,480 / 500,000 calls used**
(read live by the coordinator, 3 Dec 2026). Sequence of `/key`
readings this milestone: 4,206 (start) → 4,261 (track (c) finish)
→ 4,262 (track (b) finish) → 4,263 (track (a) finish) → 4,480
(coordinator synthesis). Total milestone spend: 274 calls, all
live-test and probe calls. $0 total.

## 8. Created in this repo during the first product milestone (tracks 1/A/B + coordinator synthesis, 3 Dec 2026)

Stage 1 core intelligence foundation: mint → identity → pools → market
data → on-chain evidence → investigation report. Full report:
`docs/DELIVERY_2026-12-03_PRODUCT.md`. Blueprint mapping in its
Appendix A. Implementation assessment for the deployment brief:
`docs/IMPLEMENTATION_ASSESSMENT.md`. Decisions D-23 (product track
supersedes research-only scope; locked stack) and D-24 (verdict/link
rules) in `docs/DECISIONS.md`.

New engine modules (sha256 at synthesis commit):

- `src/tailproof/service.py` — 9d619f12626851abab6a046e13b607a5381998e84170147ecab70413ddf71c9b
- `src/tailproof/market.py` — f4ce1381c1e66fecf6b14386f819cf2ac6e0cc8d859295b619b921c349a29bfe
- `src/tailproof/report.py` — 7e0ac4a9b9707975102a9f314d1d450eeb795eea8f37ad8f10e9ad703dae09c3
- `src/tailproof/identity/resolve.py` — 47d5fe8e97f4f0195c38ba70a2300d34f0384716480f888285203038b523c595
- `src/tailproof/liquidity/walk.py` — 0b9bb0bfb3165d3a37d6999a716c1a67c6bb7487aeb148068cc0464fe7465618
- `scripts/tailproof_check.py` — 4debe5f59f2e3e8a6525455dfa0719417dde16436e7e7e769c224ca54ce7468f

Modified: `src/tailproof/providers/coingecko/client.py`
(`get_token`/`get_token_pools`), `src/tailproof/liquidity/route_c.py`
(D-18 stamping + `from_dict` round-trip validation).

Tests: 211 new (208 Track B + 3 coordinator synthesis). Full suite at
synthesis: **641 passed, 0 failed** (coordinator's independent run).
Baseline at milestone start (coordinator's run): 427 passed, 3 failed —
all three live-RPC vault-walk flakes, pre-existing, not regressions.

Founder documents (saved verbatim, NOT edited — do not modify):

- `docs/PRODUCT_BLUEPRINT.md` — 906d6a93316f26bc5cf63a7a70dec155a1e918fc3c725b5edc50589b9d071c89
- `docs/ARCHITECTURE_DEPLOYMENT_UI_BRIEF.md` — 5492cbe274a04821156e026fd4f4d0d62ed243336da656b5aa3e62b98250e84a

Demonstration (JOB, live, 5 runs, identical boundary + liquidity):

- `evidence/product_demo/check-job.md` — ceae59fb81e4ff5bddd43b8d12014d2e3146b5c7dae8067be7db2b0e423354bc
- `evidence/product_demo/check-job.json` — 271a1ae7f9314936306e8234ffefee9ae0ba37a8b627a94bbe716fffd85e8176
- Write-once originals in `evidence/checks/` (per-run boundary trades,
  walk pages, reports; manifest `evidence/checks/evidence_manifest.jsonl`).

Tally update: JOB re-measured to EXACT (complete walk + saved boundary
Trade) — operative tally now **1 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE**
(values unchanged; JOB only). The other 14 pools remain
APPROXIMATE/UNAVAILABLE until re-measured the same way.

CoinGecko usage at synthesis: **4,683 / 500,000** (0.94%). Sequence:
4,480 (audit synthesis) → 4,542 (Track A start) → 4,599 (Track A finish)
→ 4,659 (Track B close) → 4,683 (coordinator JOB demo + suite live
runs). $0 total.

## 9. Created in this repo during the P0 web application milestone (tracks C/D/E/F + coordinator synthesis, 3 Dec 2026)

P0: FastAPI backend + responsive Next.js web app + LLM provider
abstraction + Docker/Railway configuration, on the Stage 1 engine.
Full report: `docs/DELIVERY_2026-12-03_P0_WEB.md`. Blueprint mapping
in its Appendix A. Decisions D-25 (LLM: Gemini primary, Groq fallback,
OpenRouter out), D-26 (delivery sequence), D-27 (canonical
`get_provider` path + rewrites proxy) in `docs/DECISIONS.md`.

New backend (sha256 at synthesis commit):

- `backend/main.py` — 46191155b406e716e9f39f37cc17ab17eb4f61b342a6417253d364e741b3d3a9
- `backend/engine.py` — f9e2a7efd2a58216a9ce88d15c4cd64320fbf89a368d732b09ec11d66b9e1aea
- `backend/store.py` — c53d934d40a7a26749419a5f2b52a9c2f84527ca89fd55920f7428c02614b49c
- `backend/tools.py` — e7f8ad5fed8a7dbfd3188d6aec11e49405180af67dd0dc72972c592506b043a2
- `backend/assistant.py` — cdea33dd0e41bdf5508876c94052aa12dcb6634ce37afb83fd1cf920b6a290c6
- `backend/config.py` — 893fcf0607c29b58dd5c6fcf701a1bb158ae9d8d6ba723eadea95de52fc010bd
- `backend/requirements.txt` — 01fcf17eaf4a2a72c38ee5014b667586d3f458e9e61e4c589b020e155b82ef96
- `backend/Dockerfile` — ba23c9331339cfd91af9bb1e9807b1d62c2c48562c3046372e2c6c3f365a8e33

New LLM abstraction, stdlib-only (sha256 at synthesis commit):

- `src/tailproof/ai/__init__.py` — 60b4a508ba887d26801e196116c52a6c93c8cdc1d89038998c33ae6384eed489
- `src/tailproof/ai/protocol.py` — 1cff7aeb5beb60d3695bb3d7a68bb4355233f3fa095e09b0670e35d370718224
- `src/tailproof/ai/fallback.py` — 1ab5ed058e0680d9ebaca913597ea3187d72ca46c86784f86ccaef85e9befdfe
- `src/tailproof/ai/providers.py` — b8a992515fae7918c323ff1aea63b0afc0f3d8f76540c24072974a1d6f50d84c
- `src/tailproof/ai/tools.py` — a9f96d9c81936cbfad3c00c72343b3b7b245639d417ce4d82a680f67a0691628

New frontend (sha256 at synthesis commit; full tree in `web/`):

- `web/next.config.ts` — 9e9f9e443a60034bf9d7fdbb7211f9f439d252633af8cc06d3eff832abbbf088
- `web/package.json` — 6fbdd97656967406762991f86d92fa94cf9ea253decf4af43be68c870a769e9f
- `web/Dockerfile` — 8b1351039f162255d63ab2ad0110c6799f288f9af52f81dc71d88898faed24dc

Docs (sha256 at synthesis commit):

- `docs/LLM_PROVIDER_EVALUATION.md` — 2d5d2afab72bd677f4e420b85b8f074215c8c07a520446bbd7fb7b9042157c30
- `docs/RAILWAY_SETUP_CHECKLIST.md` — 475ebfcd9413c847cfc0993b9cf5846d695595e08798c7d162e5bbcf03387da7
- `docs/DELIVERY_2026-12-03_P0_WEB.md` — c9b38959ed0fad90640792e5e6bd5a352b488907de5ba331c0a0836802128956
- `docs/IMPLEMENTATION_ASSESSMENT.md` — 6a45be028d0f026a3480917a78db1c809f59d449c1c7e7da249846c5ac44377d

No `railway.json` — deliberate: Railway's Config as Code stopped being
read on 2026-12-01 (verified from Railway's own support channel);
settings are manual dashboard steps in the checklist. No Railway
account was accessed. No LLM account or key was created; no live LLM
call was made.

Tests: 51 new (28 AI + 22 backend incl. live + 1 synthesis canonical
path); 50 pass + 1 skipped (live, gated). Full suite at synthesis:
**691 passed, 1 skipped** (coordinator's independent run). Baseline at
P0 start: 641 passed.

Demonstration (JOB, live, via the web proxy at synthesis): boundary
liquidity $131,859.82, classification EXACT, 15 CoinGecko calls,
20.9 s; assistant on deterministic fallback, 12 evidence refs.
Write-once evidence in `evidence/checks/` (per-run boundary trades,
walk pages, reports; manifest `evidence/checks/evidence_manifest.jsonl`).

CoinGecko usage at synthesis: **4,873 / 500,000** (0.97%). Tally
unchanged: 1 EXACT / 11 APPROXIMATE / 4 UNAVAILABLE. Deployment
NOT done — blocked on the founder's Railway account access
(founder-handled, step 5 of D-26).
