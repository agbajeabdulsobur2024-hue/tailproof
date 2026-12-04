# WS2 — Iterative Autonomous Runtime: Implementation Report

- **Date:** 5 December 2026 (~00:20–01:30 WAT)
- **Authorisation:** Founder, 5 Dec 2026 ~00:04 WAT — "Then proceed
  with WS2... Do not restart WS0, WS1 or WS4. Do not redesign
  completed work." No merge, push, deploy or PR for WS2 —
  implementation + verification only.
- **Spec:** `~/workspace/user/files/TAILPROOF_AUTONOMOUS_AGENT_ARCHITECTURE_AND_ACCEPTANCE_SPEC.md`
  (§16 WS2, §17 A1–B17) + governing product/technical spec §5
  (agent runtime), §12 WS2, §13 founder decisions, §14
  acceptance + WS0 mapping
  (`~/workspace/tailproof-four-tracks/agent-spec/WS0_CURRENT_STATE_MAPPING_2026-12-04.md`)
  + WS1 foundation (`docs/WS1_TASK_FOUNDATION_2026-12-04.md`)
  + WS4 resilience (`docs/WS4_PROVIDER_RESILIENCE_2026-12-04.md`).
- **Repo basis:** `origin/main` = `d0475d3` (WS1 `f2fc76b` + WS4
  merge, worktree `~/workspace/tailproof-ws2-agent`, branch
  `feat/ws2-autonomous-runtime`).
- **Status:** IMPLEMENTED + TESTED. Not merged, not pushed, not
  deployed, no PR (merge/deployment need the founder's separate
  go-ahead).

## Scope — agent spec §16 WS2, acceptance IDs 1–17

- Objective interpretation (structured objective: mint, success
  criteria, constraints, budgets, requested output).
- Planner with structured plan output (deterministic planner by
  default; LLM planner over the existing Groq provider
  abstraction with deterministic fallback).
- Deterministic policy validation (tool allowlist, strict schemas,
  budget checks — independent of the model).
- Registered tool execution with the §6.3 result envelope;
  observation persistence via WS1 action records + checkpoints.
- Evaluator (coverage / gaps / conflicts / uncertainty) and the
  replanning loop.
- Configurable bounded budgets replacing the fixed two-round loop.
- Termination: complete / partial / needs-input / failure.
- Prompt-injection handling for external content.
- `await_investigation` (§6.4): background investigations are
  awaited and their completed result is evaluated.

## Files

| File | Change |
| --- | --- |
| `backend/agent_budgets.py` (new) | Central defaults + system ceilings + `BudgetTracker`. Defaults: max_actions 12, max_tool_calls 12, max_seconds 240, max_retries_per_action 2. Ceilings: 24 / 24 / 600 s / 3. Task budgets are clamped, never raised. |
| `backend/agent_objective.py` (new) | Deterministic objective interpretation. Mint accepted only when it validates; a bare symbol (`BONK`, `$BONK`) is never guessed — it is `needs_user_input`; a missing subject is `needs_user_input`; a non-investigation request is `unsupported_objective`. Default criteria: resolve_identity, market_context, solana_evidence, evidence_references, findings_explained. |
| `backend/agent_policy.py` (new) | Deterministic policy validator: tool allowlist (unknown tools rejected, including injected ones), strict JSON-schema argument validation (required / types / no extra properties / mint validation), budget checks. Rejections are structured (`code` + `reason`); a rejected action never executes. |
| `backend/agent_planner.py` (new) | `Plan` (§5.2 shape), `WorkingState` (checkpointed, resumable), `DeterministicPlanner` (investigate → await → market → liquidity → evidence, each step chosen from observed evidence), `LLMPlanner` (strict JSON plan over the provider protocol, bounded 2 model attempts, deterministic fallback on any parse/validation/provider failure). |
| `backend/agent_executor.py` (new) | §6.3 envelope for every tool call (status, timing, provider, usage, observations, evidence refs, coverage, structured error code). Tool failures become gaps, never evidence. Transient-only bounded retry. |
| `backend/agent_evaluator.py` (new) | Deterministic evaluator: criterion coverage from persisted envelopes only, deterministic conflict detection (pool-set / verdict mismatch), gaps, unknowns. Decisions: continue / complete / partial / needs_input / failed. Deliberately emits NO report-level evidence classifications (founder decision 5 reserves VERIFIED / OBSERVED / INFERRED / UNKNOWN for WS3). |
| `backend/agent_runtime.py` (new) | `AgentRuntime`: claim → UNDERSTAND → PLAN → VALIDATE → ACT → OBSERVE → EVALUATE → REPLAN → REPORT / STOP, over `TaskService`. State transitions follow the WS1 machine exactly (planning → validating → executing → evaluating / awaiting_tool). Checkpoints after intent and after every observation; completed actions are never re-executed on resume; worker crashes checkpoint and re-raise for WS1 recovery. Result summary is composed deterministically from observations — the model never decides completion. |
| `backend/agent_service.py` (new) | `submit_objective` (natural language → WS1 task, budgets clamped at creation) and `build_runtime` (provider-chain resolution: Groq when configured, deterministic planner otherwise; Gemini stays excluded by `tailproof.ai.providers`). The WS6 seam — no HTTP routes here. |
| `backend/tools.py` | §6.2 metadata on `Tool` (version, cost category, provider, timeout, retryable, read-only, evidence types, async flag — all defaulted, existing constructions unchanged). New 6th tool `await_investigation` (§6.4, read-only, store-backed, zero live calls). `get_evidence` extended to match boundary transaction hashes and pool addresses in liquidity observations, per its own documented inputs (transaction signature, pool address, evidence filename fragment). |
| `backend/task_service.py` | Additive `park_task`: move a claimed task to a non-terminal waiting state (`needs_user_input` / `waiting_for_*`) and finish its delivery, so a parked task waits instead of being re-queued as work. No WS1 behaviour changed. |
| `tests/unit/test_ws2_agent_units.py` (new) | 28 tests: objective, budgets, policy, planners, executor envelope, evaluator. |
| `tests/backend/test_ws2_agent_runtime.py` (new) | 19 tests: full runtime flows on MemoryStore with a fake investigation starter and a polling store wrapper (acceptance 1–3, 5, 7–17, resume-after-crash, cancellation). |
| `tests/unit/test_ai_providers.py`, `tests/unit/test_assistant_comparison.py` | Registry count pins updated 5 → 6 tools (intended WS2 addition; the assertions are extended, not weakened). |

## Data changes / migrations

None. No schema changes, no new tables, no record-format
changes. WS2 uses the WS1 task/queue/action tables exactly as
merged. The runtime stores its working state inside the WS1
`checkpoint.data` field (structured objective, investigation
id/status, completed actions, observation envelopes, evidence
refs) — no store change was needed.

## Design decisions (recorded, not invented)

- **Assistant endpoint NOT rewired.** Routing `POST
  /api/assistant` through task creation changes its
  session/transcript contract and is a WS6-sized interface
  change. The seam is `backend/agent_service.py`
  (`submit_objective` + `build_runtime`) and
  `backend/agent_runtime.py::AgentRuntime`; WS6 wires the
  routes. The old `MAX_TOOL_ROUNDS = 2` loop stays for the
  single-turn Q&A path only — the agent runtime never uses it
  (it has its own budget-bounded loop).
- **Evaluator vocabulary is coverage, not classification.**
  Founder decision 5 makes INFERRED a WS3 report-level
  classification; the WS2 evaluator evaluates coverage, gaps,
  conflicts and uncertainty without inventing report-level
  classes (test-guarded: no VERIFIED / OBSERVED / INFERRED /
  UNKNOWN string appears in evaluator output).
- **Evidence references require retrieval.** A criterion is
  satisfied by a successful `get_evidence` lookup, not merely
  by a reference appearing in an observation — otherwise the
  agent would never take the gap-driven further step.
- **One execution, one action id.** The planner may propose the
  same logical action repeatedly (await polls); WS1 action
  records are idempotent on (task, action_id), so the runtime
  suffixes each execution (`#rN`). Found during testing: the
  collapse hid repeated polls in the trace.
- **Failed await surfaces as failed investigation.** A failed
  `await_investigation` envelope carries the failed status in
  its data; the working state records it, or the planner would
  poll forever.
- **Planner crashes are worker failures.** A raising planner
  checkpoints and re-raises for WS1 recovery; it is not
  silently converted into a partial result. (The LLM planner
  itself never raises for provider errors — it falls back.)
- **No tool is added for capabilities that do not exist.**
  `resolve_token_identity` / `discover_token_pools` remain
  folded into `get_market_overview` per WS0; no duplicate
  tools were created.

## Tests

- **WS2 tests: 47 passed** (`test_ws2_agent_units.py` 28,
  `test_ws2_agent_runtime.py` 19).
- **Full suite (standard, live files excluded): 1,250 passed /
  26 skipped / 2 warnings.** Baseline on `d0475d3` before WS2:
  1,204 passed / 26 skipped / 2 warnings. The +46 are the WS2
  tests (47 new minus the 1 pre-existing flake counted below
  as a failure in that run — see below).
- **Full suite (live-Postgres, scratch DB): 1,256 passed / 21
  skipped / 2 warnings, 0 failures** (`TAILPROOF_LIVE_POSTGRES=1`,
  `DATABASE_URL=postgresql://postgres:***@127.0.0.1/tailproof_ws2_scratch`;
  local Postgres 16, disposable database, no production data).
- **Known pre-existing flake:** `test_connect_via_proxy_issues_connect_and_tunnels`
  failed once in the standard run (the same timing race
  documented in WS4-2026-12-04-02: passes alone and 29/29 in
  file on re-run; unrelated to WS2 — no WS2 code touches
  websocket capture). It passed in the live-Postgres run.
- **Commands:**
  `PYTHONPATH=$HOME/.local/lib/python3.12/site-packages python3 -m pytest tests -q --ignore=tests/backend/test_live_engine.py -p no:cacheprovider`
  and the same with `TAILPROOF_LIVE_POSTGRES=1 DATABASE_URL=...`.
  (Environment note: this VM had only pytest installed;
  `fastapi==0.165.0 uvicorn==0.55.0 httpx==0.29.0
  psycopg[binary]==3.3.9` were installed with
  `pip install --user --break-system-packages` from the pinned
  `backend/requirements.txt`; `PYTHONNOUSERSITE=1` is set in
  this environment, so `PYTHONPATH=$HOME/.local/lib/python3.12/site-packages`
  is required to run pytest here.)
- **Frontend checks not re-run:** no frontend file was touched
  and `web/node_modules` is not installed in this VM; the WS4
  baseline (tsc/eslint/next build clean) is unchanged by this
  backend-only workstream.

## Runtime evidence

- Full flow (fake starter, polling store): investigate →
  await → market → liquidity → evidence = **5 tool calls**,
  task `completed`, all 4 checkable criteria satisfied,
  evidence refs attached, `Powered by CoinGecko` attribution
  on the result. The old two-round ceiling is demonstrably
  gone (5 > 2).
- Await: investigation running for 2 polls then completing is
  awaited across 3 `await_investigation` calls and evaluated.
- Budget stop: `max_tool_calls=2` → `partial` after exactly 2
  calls; `max_tool_calls=1000` requested → clamped to the 24
  ceiling (24 calls, `partial`); time budget (injected clock)
  → `partial` after 1 call.
- Resume after crash: worker dies after the first action; new
  service + runtime over the same store, lease expired,
  `recover()` reclaims 1 lease; the resumed run completes
  without re-starting the investigation (`investigate_token`
  executed once total) and without duplicating actions.
- Cancellation: a cancelled task returns `already_terminal`
  with zero tool calls.

## Provider usage

Zero live calls. No CoinGecko, Helius, Birdeye, Groq or any
live calls in this workstream. All tests use fixtures, a fake
investigation starter, scripted fake providers and in-process
stores. The live Groq planning path is NOT verified live (see
remaining gaps).

## Remaining gaps / not verified

- **Live Groq planning not verified:** `LLMPlanner` is
  exercised with scripted fake providers only (valid JSON,
  garbage JSON, unknown tool, raising provider). Real Groq
  JSON-plan behaviour needs a bounded live check before
  production reliance. The deterministic planner is the
  default and is fully tested; a provider failure always falls
  back to it.
- **Assistant endpoint seam, not wiring:** `POST
  /api/assistant` still runs its own two-round Q&A loop; the
  WS6 integration point is defined (`agent_service` +
  `AgentRuntime`) but not built.
- **WS3/WS5/WS6/WS7 untouched**, in dependency order. In
  particular: no report-level evidence classifications, no
  Understand/Verify report, no monitoring, no MCP/API routes,
  no authorisation/tenant model (founder decision 6 still
  gates public exposure).
- **Await is a synchronous poll loop.** A scheduler-driven
  resume (re-claim after the investigation completes, instead
  of polling inside one run) is future WS5/WS7 work. An await
  that exhausts the tool-call budget ends as `partial` with
  the investigation id on the result, so a follow-up can
  continue it.
- **No production deployment or live verification** — merge,
  push and deploy need the founder's separate go-ahead.
- Per-request CoinGecko accounting (acceptance 52) remains not
  implemented (WS4 scope, unchanged by WS2).

## Commit / PR

- Branch: `feat/ws2-autonomous-runtime` (worktree
  `~/workspace/tailproof-ws2-agent`, base `d0475d3`).
- Commit: `73fcd42` ("WS2: iterative autonomous runtime on the
  WS1 task foundation"), tree clean. Register:
  WS2-2026-12-05-01 in `~/workspace/pos/decision-register.md`.
- No PR, no push, no merge, no deploy.

## Acceptance — §17 IDs 1–17 + §16 WS2 bullets

| ID | Result | Evidence |
| --- | --- | --- |
| 1 Structured objective with mint + criteria | PASS | `test_objective_extracts_mint_and_defaults`; full-flow result carries mint + criteria |
| 2 Ambiguous symbol does not guess a mint | PASS | `test_objective_ambiguous_symbol_never_guesses_a_mint`; runtime parks `needs_user_input`, starter never called |
| 3 Missing subject → needs_user_input | PASS | `test_objective_missing_subject_needs_input`; `test_missing_subject_parks_without_guessing` |
| 4 Planner emits valid structured actions | PASS | `test_deterministic_planner_sequence`; `test_llm_planner_accepts_valid_json_plan`; policy validation of every executed action |
| 5 Unknown tool names rejected | PASS | `test_policy_rejects_unknown_tool`; `test_llm_planner_rejects_unknown_tool_and_falls_back`; injected-tool runtime test |
| 6 Invalid schemas/arguments rejected | PASS | `test_policy_rejects_invalid_arguments` (missing / extra / wrong type / bad mint) |
| 7 Planner cannot exceed budgets | PASS | `test_budgets_*`; `test_policy_rejects_over_budget_action`; ceiling-clamp runtime test (24, not 1000); time-budget test |
| 8 Injection treated as untrusted data | PASS | Injected tool name rejected + fallback; injected text in report data never becomes an instruction; deterministic planner keys off structured fields only |
| 9 Resolve identity + market + Solana, evaluate, report | PASS | Full-flow test: all criteria satisfied, `completed`, evidence refs + attribution on result |
| 10 Gap → further relevant tool | PASS | `test_get_evidence_uses_ref_discovered_during_task` (ref from liquidity observations); planner evidence step |
| 11 Background investigation awaited + evaluated | PASS | `test_background_investigation_awaited_across_polls` (3 awaits, then completed + evaluated) |
| 12 Continues beyond two rounds when justified | PASS | Full flow uses 5 tool calls; `test_full_investigation_completes_beyond_two_rounds` |
| 13 Stops when criteria met | PASS | `test_agent_stops_when_criteria_met_despite_remaining_budget` (5 of 12 calls) |
| 14 Partial when a required source unavailable | PASS | `test_empty_report_is_partial_with_gaps_not_completed` (gaps explicit, never `completed`); failed-investigation test ends `failed` after bounded retries |
| 15 Asks user only when essential input missing | PASS | Needs-input tests (2, 3); completable tasks never park |
| 16 No tools merely to consume budget | PASS | Stop-on-completion test (5 < 12); evaluator continues only when an unexecuted tool can address an open criterion |
| 17 Model failure falls back safely | PASS | `test_provider_failure_falls_back_to_deterministic_plan`; garbage-JSON + unknown-tool fallback tests |
| §16 multiple rounds when justified | PASS | 5-round full flow; 3-poll await flow |
| §16 new tool chosen from discovered evidence | PASS | `get_evidence` chosen from liquidity-observation refs |
| §16 no stop at two rounds while justified work + budget remain | PASS | 5 > 2 with budget remaining |
| §16 stop on completion / valid stop condition | PASS | Stop-on-completion; budget-exhausted partial; needs-input park |
| §16 invalid plans cannot execute | PASS | Policy validator + rejection recording + bounded replanning; invalid-plan runtime test |
