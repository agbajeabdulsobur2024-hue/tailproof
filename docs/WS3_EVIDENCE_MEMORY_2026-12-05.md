# WS3 — Evidence and Memory Continuity: Implementation Report

- **Date:** 5 December 2026 (~01:30–02:30 WAT)
- **Authorisation:** Founder, 5 Dec 2026 ~01:17 WAT — "Continue".
  No merge, push, deploy or PR for WS3 — implementation +
  verification only.
- **Spec:** `~/workspace/user/files/TAILPROOF_AUTONOMOUS_AGENT_ARCHITECTURE_AND_ACCEPTANCE_SPEC.md`
  (§16 WS3, §17 C18–C25) + governing product/technical spec §6.4
  (evidence ledger and reports), §7.2 (memory), §12 WS3 + WS0
  mapping
  (`~/workspace/tailproof-four-tracks/agent-spec/WS0_CURRENT_STATE_MAPPING_2026-12-04.md`
  §5.4/§5.5) + WS2 evaluator
  (`docs/WS2_AUTONOMOUS_RUNTIME_2026-12-05.md`).
- **Repo basis:** `origin/main` = `270aa71` (WS1 `f2fc76b` + WS4
  merge `d0475d3` + WS2 merge `270aa71`, worktree
  `~/workspace/tailproof-ws3-agent`, branch
  `feat/ws3-evidence-memory`). `origin/main` was still `270aa71`
  at finish — no integration merge was needed.
- **Status:** IMPLEMENTED + TESTED. Not merged, not pushed, not
  deployed, no PR (merge/deployment need the founder's separate
  go-ahead).

## Scope — agent spec §16 WS3, acceptance IDs 18–25

1. **INFERRED report-level classification** (founder decision 5):
   deterministic classification module applying VERIFIED /
   OBSERVED / INFERRED / UNKNOWN at report level to the engine's
   structured findings, consuming the WS2 evaluator's
   coverage/gaps/conflicts/uncertainty output. The evaluator is
   unchanged (it still emits NO classifications).
2. **CoinGecko artifact hole** (spec §7.1): the CoinGecko
   token→pools response already fetched by `resolve_token()` is
   persisted as a write-once evidence artifact, and the identity
   finding's `evidence_refs` carries the real artifact reference.
3. **Memory continuity** (spec §8): deterministic memory service
   with the WS3-scope layers — token profile + investigation
   history — persisted via `backend/store.py`, with WS1/WS2 seams
   (runtime loads memory at task start, evaluator consults it,
   follow-up resolution).
4. **WS0 §7.5 gaps belonging to WS3:** action trace (item 11),
   structured coverage/freshness matrix (item 8), partial
   completion status with reason (item 12) — in the classified
   report output / runtime result. The engine report's existing
   §7.5 prose sections are unchanged.

## Files

| File | Change |
| --- | --- |
| `backend/agent_classification.py` (new) | Report-level classifier: `classify_report(report, evaluation, action_trace=...)` + `classify_claim`. Preserves engine finding labels; enriches with claim ids, evidence status, numeric values (source/unit/observation time/methodology/freshness), coverage matrix, conflicts-as-UNKNOWN, gaps-as-UNKNOWN, completion status, attribution check, C18–C25 violations. INFERRED only with a stated basis; none invented. |
| `backend/agent_memory.py` (new) | `AgentMemory` + `load_task_memory` + `resolve_follow_up`. Token profiles (one row per owner+mint, provenance per field), append-only investigation history (`supersedes` links, never edited), bounded retention (50 rows per mint/owner), freshness labels ("observed at … — not a live value"), owner-scoped reads, no model prose stored. Follow-up: explicit task/mint wins; "continue" with one prior token resolves; several tokens → focused clarification; none → no_context. |
| `backend/store.py` | Two tables appended to `_SCHEMA` (`tailproof_token_profiles`, `tailproof_investigation_history`); `save/get/list_token_profiles`, `save/list/prune_investigation_history` on MemoryStore + PostgresStore + Store protocol. WS1 pattern: `CREATE TABLE IF NOT EXISTS`, no separate migrations. |
| `backend/agent_runtime.py` | Loads memory at task start into `WorkingState.memory_context` (re-loaded on resume, never checkpointed, never an override); composes the classified report into every result (`classification` key: claims, coverage, completion, action trace from WS1 records); records the investigation in memory on complete/partial/failed-with-investigation (`memory_recorded` on the result; a memory failure never fails the task). |
| `backend/agent_evaluator.py` | Consults `state.memory_context` (additive, 43 lines): notes prior coverage with its observation time, and surfaces a pool set that changed since the prior investigation as a `pool_set_changed_since_prior` conflict. No classification vocabulary added — the WS2 "no VERIFIED/OBSERVED/INFERRED/UNKNOWN in evaluator output" guard still holds. |
| `backend/agent_planner.py` | `WorkingState.memory_context` slot (default None, deliberately NOT serialised in `to_dict()`/checkpoints). |
| `src/tailproof/identity/resolve.py` | `TokenResolution.pools_response`: normalised record of the already-fetched token→pools response (endpoint, mint, network, observed_at, pages_fetched, complete, pool records as returned via `TokenPool.raw`). None when pool discovery failed. Excluded from `to_dict()` — the report JSON carries no raw provider envelope. |
| `src/tailproof/report.py` | `build_report(..., identity_evidence_refs=None)`: the identity finding (VERIFIED, and UNKNOWN when unresolved-but-fetched) carries the artifact ref in the `"evidence <filename> sha256 <hash>"` format; the §6 Markdown line names it too. Default empty preserves prior behaviour. Stale "not stored as a file" comment replaced. |
| `src/tailproof/service.py` | `_store_identity_artifact()` (write-once, same-second retry mirroring `store_report`) + wiring in `check_mint`: artifact stored after pool selection (so a caller-input ValueError still stores nothing), threaded into all report paths and `CheckOutcome.evidence_entries`. Zero new live calls; no CoinGecko client change. |
| `tests/unit/test_ws3_classification.py` (new) | 23 tests: label preservation, C18 refs/basis rules, INFERRED emitted only with basis / never invented, C19/C20 numerics, C21 stale labelling, C22 conflicts, C23 U/V regression guard, C24 gaps-as-UNKNOWN, C25 attribution, coverage/action-trace/completion. |
| `tests/unit/test_ws3_report_artifact.py` (new) | 7 tests: response capture (raw pools as returned), failure → no response, full-path artifact store + ref threading + `verify()` ok, no-measurable-pool path, could_not_run path (UNKNOWN, empty refs, explicit explanation), same-second retry (two artifacts, never overwritten), back-compat default. Fixture responses only; `get_token_pools` called exactly once per check. |
| `tests/unit/test_ws3_memory.py` (new) | 22 tests: profile upsert/provenance/caps, append-only history + supersedes, freshness labels, owner scoping, no model prose in records, bounded retention, task-start load, all follow-up resolution branches. |
| `tests/unit/test_ws3_store_postgres.py` (new) | 4 tests: fake-connection Postgres parity for the two new tables (upserts, owner-scoped SQL, retention DELETE), schema additions. |
| `tests/backend/test_ws3_agent_runtime.py` (new) | 7 tests: full flow carries classification (labels, verdict unchanged, coverage, trace, numerics, attribution, zero violations), partial flow, memory recorded + follow-up resolves without re-investigating, second run consults memory, pool-set change surfaced as conflict, needs-input records no memory, memory-load failure does not fail the task. |
| `tests/integration/test_ws3_live_postgres.py` (new) | 2 live-gated tests: memory surface + schema rollback on real Postgres (throwaway DBs, localhost-only guard). |
| `tests/backend/test_store_schema.py` | `EXPECTED_TABLES` extended with the two WS3 tables (intended; all structural invariants still hold). |
| `tests/integration/test_ws1_live_postgres.py` | Pinned table set updated 7 → 9 tables (intended extension); rollback assertions now expect the 2 WS3 tables to survive a WS1-table rollback untouched. No invariant weakened. |

## Data changes / migrations

Two tables appended to the `_SCHEMA` string in
`backend/store.py` (`CREATE TABLE IF NOT EXISTS`, same
`(id, data JSONB, created_at, updated_at)` shape as every other
table):

- `tailproof_token_profiles` — id `"{owner}:{mint}"`
  (unambiguous: a mint is base58 and can never contain `":"`).
- `tailproof_investigation_history` — id is a uuid; one
  append-only row per recorded investigation.

No separate migration files (WS1 pattern). No existing table
touched, no record rewritten. Production database not touched:
all live runs used a disposable local scratch database (see
Tests).

## Design decisions (recorded, not invented)

- **Classification is additive, never a relabel.** Engine
  finding labels are preserved. The one exception is explicit
  and recorded: an INFERRED claim with no stated inference basis
  is not a valid inference under decision 5, so it is emitted
  as UNKNOWN with a C18 violation — the relabel is visible in
  the output, never silent. A VERIFIED/OBSERVED finding with no
  evidence refs keeps its label and gains a C18 violation
  (after the artifact fix, no current engine finding trips it).
- **No INFERRED claim is invented.** The deterministic engine
  emits VERIFIED / OBSERVED / UNKNOWN only. The classifier
  reports `inferred_claims: []` with an explicit note saying so
  rather than filling the category.
- **The verdict is the engine's, unchanged.** Classification
  describes evidence; it never re-decides the verdict, and it
  never changes the JOB/ABR/GROKTIMUS facts (JOB boundary
  liquidity $131,859.82 EXACT; ABR $3,802,282.52 EXACT;
  GROKTIMUS $84,453.72 EXACT — untouched, no test re-measures
  them).
- **Artifact stored after pool selection.** A caller-input
  error (unknown/unmeasurable requested pool) raises before
  anything is stored — the pre-existing test
  `test_check_mint_unknown_requested_pool_raises_before_storing`
  caught the first placement (artifact stored before
  validation) and the store was moved below validation. The
  could_not_run path stores nothing (no response exists).
- **What is stored** (documented in `service.py`): the
  normalised token→pools response — endpoint
  `/onchain/networks/solana/tokens/{mint}/pools`, mint, network,
  observation time, pages fetched, completeness flag, and the
  pool records exactly as returned (`TokenPool.raw`). The
  resolver's own normalisation is NOT substituted for them, and
  the raw response does NOT enter the report JSON.
- **Memory is a read view, not working state.** The runtime
  loads it at task start and re-loads on resume; it is never
  checkpointed and never overrides engine findings. The
  evaluator's two memory uses (prior-coverage note, pool-set
  change conflict) are deterministic and read-only.
- **Superseded observations are preserved by linking, not
  editing.** A newer history row carries `supersedes` pointing
  at the prior row; the prior row is never modified. Retention
  drops oldest-first beyond 50 rows per (owner, mint) and
  counts the drop.
- **Same-second history rows have unspecified relative order**
  (history ids are random uuids; observation timestamps are
  second-precision). The `supersedes` link — not list position —
  is the chain. Noted in code and covered by a test that asserts
  the link by investigation id.
- **§7.5 items 8/11/12 live in the classified output / runtime
  result**, not in the stored report Markdown. The engine
  report's prose sections are unchanged except for the identity
  finding's artifact reference (item 2's requirement).
- **Owner scoping, not tenant isolation.** Every memory read
  filters on the WS1 minimal opaque `owner` string (enforced in
  SQL as well as in Python). Tenant isolation is WS6 / founder
  decision 6 — not invented here.
- **Understand/Verify consistency (C23) is regression-guarded
  at the classification layer** (classify-twice identical;
  Understand and Verify renderings of the same classified
  claims agree on verdict, labels, order and text). The
  existing U/V implementation is untouched.

## Tests

- **WS3 tests: 65 passed** — classification 23, report
  artifact 7, memory 22, Postgres fake-connection 4, runtime
  7, live-Postgres 2.
- **Full suite (standard, live files excluded): 1,314 passed /
  8 skipped / 2 warnings, 0 failures.** Baseline on `270aa71`
  before WS3: 1,251 passed / 6 skipped / 2 warnings. The +63
  are the WS3 unit/backend tests; the +2 skips are the 2 new
  live-gated WS3 tests.
- **Full suite (live-Postgres, scratch DB): 1,321 passed / 1
  skipped / 2 warnings, 0 failures.** Baseline on `270aa71`:
  1,256 passed / 1 skipped / 1 warning (merge-time figure;
  the warning count is 2 in both runs here — the extra warning
  is the pre-existing Starlette/httpx deprecation, not a WS3
  change). The +65 are the 63 WS3 unit/backend tests + the 2
  WS3 live tests.
- **Known pre-existing flake (unrelated, not fixed):**
  `test_connect_via_proxy_issues_connect_and_tunnels` failed
  once in an intermediate live-Postgres run, passed 3/3
  standalone and in the final live re-run (0 failures), and
  failed once in a file-only run — the same timing race
  documented in WS4-2026-12-04-02 and in the WS2 pre-merge
  verification. No WS3 code touches websocket capture.
- **Commands:**
  `PYTHONPATH=$HOME/.local/lib/python3.12/site-packages python3 -m pytest tests -q --ignore=tests/integration/test_route_c_live.py --ignore=tests/integration/test_route_c_accuracy_live.py -p no:cacheprovider`
  and the same with `TAILPROOF_LIVE_POSTGRES=1
  DATABASE_URL=postgresql://tailproof:***@127.0.0.1/tailproof_ws3_scratch`
  (local PostgreSQL 16; `tailproof_ws3_scratch` is a
  tailproof-owned disposable database created for this run; the
  `tailproof` role password was reset to a known scratch value,
  local scratch DB only — the same step the WS2 merge
  verification took. No production data.)
- **Environment note:** this VM sets `PYTHONNOUSERSITE=1`, so
  pytest runs as `PYTHONPATH=$HOME/.local/lib/python3.12/site-packages
  python3 -m pytest` (deps installed `--user` from
  `backend/requirements.txt` by the WS2 work, still present).
- **Frontend checks not re-run:** no frontend file was touched;
  the WS2 merge baseline (tsc/eslint/next build clean) is
  unchanged by this backend-only workstream.

## Runtime evidence

- Full flow (fake starter, polling store): investigate →
  await → market → liquidity → evidence = **5 tool calls**,
  task `completed`. Result carries `classification`: 3 claims
  (VERIFIED identity, UNKNOWN originality, VERIFIED boundary
  liquidity), verdict unchanged, completion `complete`,
  5-area coverage matrix (all `available`), action trace from
  the WS1 records (5 tools, checkpoints excluded), EXACT
  boundary liquidity as a VERIFIED numeric value with source /
  unit / observation time / methodology
  (`v2026-12-03.3`), attribution `present`, zero violations,
  `inferred_claims: []` with the explicit note.
- Memory: the completed run records profile + history
  (`memory_recorded.recorded: true`); a follow-up
  `resolve_follow_up(..., text="continue")` resolves to the
  prior task/investigation with **zero new tool calls** (the
  starter is not called again). A second run loads the prior
  context (`memory.loaded: true`, 1 prior investigation) and
  the evaluator notes it with its observation time; history is
  append-only (2 rows, second `supersedes` the first). A pool
  set that changed since the prior investigation surfaces as a
  `pool_set_changed_since_prior` conflict claim (UNKNOWN), not a
  silent reconciliation.
- Partial flow (empty report): classification completion
  `partial`, zero claims, coverage `not_collected`, gaps as
  UNKNOWNs carrying "not evidence that it does not exist".
- Failure isolation: a memory-load failure (injected) records
  `memory.load_error` and the task still completes; a
  needs-input run records no memory.

## Provider usage

Zero live calls. No CoinGecko, Helius, Birdeye, Groq or any
live calls in this workstream. All tests use fixtures, fake
providers and in-process/scratch stores. The artifact path
reuses the response `resolve_token()` already fetched —
`get_token_pools` is asserted called exactly once per check.

## Remaining gaps / not verified

- **Classified output is not yet on the stored report or any
  interface.** Coverage matrix, action trace and completion
  status live in the classified output / runtime result, not in
  the stored report Markdown or the web/Telegram/API surfaces
  — that wiring is WS6 interface work.
- **Memory recording covers agent-runtime investigations
  only.** A direct `POST /api/investigate` engine run does not
  write memory; the WS6 seam should record it there too.
- **Live Groq planning** is unchanged from the WS2 live
  verification (5 Dec 2026) and was not re-verified in WS3.
- **Per-request CoinGecko accounting (acceptance 52)** remains
  not implemented (WS4 scope, unchanged by WS3).
- **No production deployment or live verification** — merge,
  push and deploy need the founder's separate go-ahead.
- **WS5/WS6/WS7 untouched**, in dependency order.

## Commit / PR

- Branch: `feat/ws3-evidence-memory` (worktree
  `~/workspace/tailproof-ws3-agent`, base `270aa71`).
- Commit: `51ac903` (branch `feat/ws3-evidence-memory`,
  worktree `~/workspace/tailproof-ws3-agent`, base `270aa71`).
  Register entry WS3-2026-12-05-01 in
  `~/workspace/pos/decision-register.md` records this commit;
  a docs-only follow-up commit recording the head is noted
  there.
- Register: WS3-2026-12-05-01 in
  `~/workspace/pos/decision-register.md`.
- No PR, no push, no merge, no deploy.

## Acceptance — §17 IDs 18–25 + §16 WS3 bullets

| ID | Result | Evidence |
| --- | --- | --- |
| 18 Every factual claim has evidence or explicit inference/unknown status | PASS | `test_verified_finding_without_refs_keeps_label_and_flags_c18`; `test_unknown_finding_needs_explanation_not_refs`; `test_inferred_without_basis_is_emitted_as_unknown`; identity finding now carries the real artifact ref (`test_check_mint_stores_identity_artifact_and_threads_ref`) |
| 19 Every numerical value has source, unit and observation time | PASS | `test_numeric_values_carry_source_unit_time_and_methodology`; `test_missing_numerical_value_is_unknown_never_zero` |
| 20 Derived values identify methodology/version | PASS | Boundary liquidity carries `classification rules v2026-12-03.3`; market volume carries the windowed-fetch methodology (same test as 19) |
| 21 Stale/cached data is labelled | PASS | `test_partial_volume_is_labelled_a_lower_bound_not_a_total`; `test_current_figures_are_labelled_current_not_history` |
| 22 Conflicting sources are surfaced, not silently reconciled | PASS | `test_evaluator_conflicts_surface_as_unknown_claims`; runtime `test_pool_set_change_since_prior_is_surfaced_as_conflict` |
| 23 Understand and Verify have identical conclusions and confidence | PASS (regression guard) | `test_understand_and_verify_render_identically_from_classification`; existing U/V tests still pass (full suite green); no U/V code changed |
| 24 Missing evidence is not described as evidence of absence | PASS | `test_gaps_become_unknowns_not_absence_claims`; `test_check_mint_pool_discovery_failure_has_no_artifact` (UNKNOWN, empty refs, explicit explanation); `test_no_report_still_classifies_gaps_without_inventing_claims` |
| 25 CoinGecko attribution is present in relevant outputs | PASS | `test_attribution_present_when_coingecko_data_present`; `test_missing_attribution_with_coingecko_data_flags_c25`; runtime full-flow attribution `present` |
| §16 every material report claim maps to evidence or is explicitly labelled inference/unknown | PASS | Classification output: claims + violations; zero violations on the full-flow fixture |
| §16 a follow-up can refer to prior task/token context without re-investigating needlessly | PASS | `test_completed_run_records_memory_for_follow_up` (0 new tool calls); `test_follow_up_*` unit tests (resolve / clarify / no-context) |
| §16 old data is never presented as current | PASS | Freshness labels on every remembered observation (`test_history_rows_carry_provenance_and_freshness_labels`); numeric freshness labels (C21 tests) |
| §16 report action trace + coverage matrix + partial status | PASS | Runtime full-flow test (trace from WS1 records, 5-area matrix, completion `complete`); partial-flow test (completion `partial`) |
