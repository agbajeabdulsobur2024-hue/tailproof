# Tailproof — Agent Architecture and Lifecycle

**Verified against:** `backend/` on `main` HEAD `8554a5b`, 6 Dec 2026
(master-closure workstream E). File/line references are to that HEAD.
Companion: `docs/WS1_TASK_FOUNDATION_2026-12-04.md` (WS1 delivery record),
`docs/WS2_AUTONOMOUS_RUNTIME_2026-12-05.md` (WS2 delivery record),
`docs/AI_INVESTIGATOR.md` (assistant behaviour), `docs/API.md` (HTTP
surface), `docs/ASSISTANT_ASYNC_TURNS.md` (turn timing).

## 0. What the agent is

The Tailproof agent is an autonomous investigation loop over the shared
deterministic engine — it is not a chatbot wrapper and not a signal bot.
It takes a natural-language objective, turns it into a durable task, plans
with tools, executes against the engine, evaluates the result, and either
completes, partially completes, or parks for input. The deterministic
engine owns every factual claim; the LLM (Groq) plans and presents, and
never invents findings. Proof standard: Implemented → Connected →
Verified → Proven in use.

**Live evidence (6 Dec 2026):** acceptance run 3 proved the loop end to
end on the deployed app (deployed SHA `9653283`): objective → durable
task → engine investigation → evaluation → PARTIAL → follow-up retrieval
with real tools (steps A, C, D, E, I, J, K, L PASS; spec areas 1, 3, 4, 6
PASS). The LLM follow-up path was re-proven the same day (Groq re-proof:
provider `groq`, fallback `false`, 4.13 s, 1 real retrieval tool call,
zero new CoinGecko calls).

## 1. Components

| Component | File | Role |
|---|---|---|
| Objective interpretation | `backend/agent_objective.py` (`interpret_objective`) | Interprets a natural-language objective deterministically first, so the stored task already carries a validated subject, success criteria and ceiling-clamped budgets. A request that needs input (no mint / ambiguous symbol) still creates the task: the runtime parks it as `needs_user_input` on its first run, with the reason on the result. An unsupported request (not a token investigation at all) also creates the task; the runtime fails it with a clear error. Nothing is guessed. `subject` (G2): an explicit subject — e.g. the mint a follow-up is about when the request text does not repeat it — is preferred over a mint extracted from the text. |
| Task service | `backend/agent_service.py` (`submit_objective`, `TaskService`) | The shared entry point for agent tasks: create an agent task from a natural-language objective, run claimed tasks through the autonomous runtime. No HTTP routes live here — routes are WS6 scope, and public exposure stays gated on founder decision 6. |
| Task model + state machine | `backend/tasks.py` (`TASK_STATES`, transitions) | 13 states (see §2). Atomic claiming, leases, checkpoints, recovery, idempotency (WS1). |
| Runtime | `backend/agent_runtime.py` (`AgentRuntime`) | Claims tasks, runs plan → execute → evaluate, crash-resumes. |
| Planner — deterministic | `backend/agent_planner.py` (`DeterministicPlanner.plan`, line 210) | Rule-based plan: steps from the registered tool set, with budgets. |
| Planner — LLM | `backend/agent_planner.py` (`LLMPlanner.plan`, line 449) | Plans via Groq when configured, with deterministic fallback. **Never verified live with a real Groq call producing a valid plan** (OPEN — see §5). |
| Planner resolution | `backend/agent_service.py:91-111` (`build_runtime`) | Resolves the planner through the provider chain — Groq when configured, else `DeterministicPlanner`. Live `/health` reports `llm_provider: groq`, so the deployed runtime now resolves to `LLMPlanner` — but no live run has ever observed it producing a valid plan, and the plan itself is unobservable through the 403'd task routes. |
| Policy | `backend/agent_policy.py` | Policy validation on plans/actions (what the agent may and may not do). |
| Budgets | `backend/agent_budgets.py` (`resolve_budgets`) | Tool-call / time / retry budgets, ceiling-clamped at task creation. |
| Executor | `backend/agent_executor.py` | Executes planned tool calls against the registry. |
| Evaluator | `backend/agent_evaluator.py` | Evaluates the run against the task's success criteria; decides completed / partial / failed / needs input. |
| Classification | `backend/agent_classification.py` (`classify_report`) | Deterministic VERIFIED / OBSERVED / INFERRED / UNKNOWN report-level classification, attached to ALL completed investigations (`_on_investigation_completed`). |
| Memory | `backend/agent_memory.py` (`AgentMemory`) | Cross-investigation memory continuity: token profiles + append-only history. "Continue" resolves with zero additional tool calls. |
| Tools | `backend/tools.py` (`build_tools`) | 8 registered tools (see §3). |
| Assistant router | `backend/assistant.py` (`route_assistant_turn`), `backend/assistant_tasks.py` | `POST /api/assistant` entry: investigation objectives become durable tasks run by the runtime in the background; general questions and report-grounded follow-ups use the legacy single-turn path (`handle_assistant`). |
| Investigation starter | `backend/investigation_starter.py` | The single engine entry point, shared by the API, the assistant's `investigate_token` tool, the Telegram worker and the monitor worker — so no entry point can bypass the CoinGecko breaker. |
| Progress | `backend/progress.py` | Task progress records (`GET /api/tasks/{id}/progress`). |

## 2. Task lifecycle (WS1, 13 states)

```
queued → planning → validating → executing → awaiting_tool → evaluating
   → completed | partial | failed
   ↘ waiting_for_schedule / waiting_for_event (deferred)
   ↘ needs_user_input (parked; re-plan when input arrives)
   ↘ cancelled
```

States (`backend/tasks.py:31-45`): `queued`, `planning`, `validating`,
`executing`, `awaiting_tool`, `evaluating`, `waiting_for_schedule`,
`waiting_for_event`, `needs_user_input`, `completed`, `partial`,
`failed`, `cancelled`. Terminal: `completed`, `partial`, `failed`,
`cancelled`. Non-terminal states are unfinished work that restart
recovery must preserve (never silently dropped).

Key transitions (`backend/tasks.py:71-104`): `queued` → `planning` /
`failed` / `cancelled`; `planning` → `validating` / `needs_user_input` /
`failed` / `cancelled`; `validating` → `executing` / `needs_user_input` /
`failed` / `cancelled`; `executing` → `awaiting_tool` / `evaluating` /
`needs_user_input` / `failed` / `cancelled`; `awaiting_tool` →
`executing` / `evaluating` / `failed` / `cancelled`; `evaluating` →
`completed` / `partial` / `needs_user_input` / `failed`; `waiting_for_*`
→ `executing` / `failed` / `cancelled`; `needs_user_input` → `planning` /
`failed` / `cancelled`. Terminal states have no outgoing transitions.

Durability (WS1): durable queue, atomic claiming (one worker owns a task),
leases, checkpoints, recovery, idempotency (`Idempotency-Key` header or
body key on `POST /api/tasks`). Live queue state at 6 Dec ~15:00 WAT:
`pending 0, claimed 0, done 3, failed 0, dead 0` — the 3 done are the run-3
task plus the two earlier runs' tasks.

**Observability limit (by design, decision 6):** `/api/tasks/*` returns
the decision-6 default deny (403) on the deployed app
(`public_api_enabled: false`), so task plan/action/decision records are
unobservable through the public API. The records exist in the store; they
cannot be fetched by design. Steps B/F/G of run 3 therefore rest on
assistant replies + the investigation record, not on fetched task records.
Making them observable needs either enabling the public API or a different
evidence route — a founder/deployment decision. **Update 7 Dec 2026:** the public API is now enabled on
the deployment (live `/health`: `public_api_enabled: true`,
`keys_configured: 1`), so `/api/tasks/*` returns 200 for the owning tenant
and task plan/action/decision records are observable through the public API.

## 3. Tool registry (8 tools, `backend/tools.py:build_tools`)

| Tool | Purpose | Cost / notes |
|---|---|---|
| `investigate_token(mint)` | Start an evidence-backed investigation of a Solana token mint. Returns the investigation id; the report is produced in the background. | `cost_category: engine`, `async_op: true`, timeout 600 s, retryable. Budget-gated through the shared starter (breaker applies). |
| `await_investigation(investigation_id)` | Check whether a background investigation finished; when it has, return a summary (verdict, pools, market/liquidity counts, evidence refs). Returns `running` while in flight. | Polling seam for the async investigation — the assistant's way to wait without blocking the turn. |
| `get_market_overview(investigation_id)` | Compact pool records from the stored report (5 fields — Groq budget fix, merged `22c1b44`). | Read-only, stored data only — zero CoinGecko calls. |
| `get_liquidity_observations(investigation_id)` | Liquidity observations from the stored report. | Read-only, stored data only. |
| `compare_tokens(investigation_a_id, investigation_b_id)` | Compare two stored investigation reports (8 field rows, slot meta, staleness, difference summary). | Read-only, stored data only. On success, fills the session's comparison slots A/B (additive only — the primary slot is never rebound, D7 invariant). |
| `get_evidence(investigation_id, ref)` | Retrieve a stored evidence entry (file records + on-chain refs). | Read-only, stored data only. |
| `get_risk_findings(investigation_id)` | Risk findings from the stored report (observations only — no validated risk claims exist by design). | Read-only. Never a safety score. |
| `analyse_volume_liquidity_relationship(investigation_id)` | Reports volume and liquidity side by side and states that no validated relationship exists. | Read-only. Exists because Signal A is INCONCLUSIVE — it links the figures without claiming a relationship. |

Against the blueprint's 13 proposed tools: 5 implemented by name
(`get_market_overview`, `get_liquidity_observations`, `compare_tokens`,
`get_risk_findings`, `analyse_volume_liquidity_relationship`), 3 partial
(`resolve_token_identity` + `discover_token_pools` via `investigate_token`;
`generate_investigation_report` via `get_evidence` + the report), 5 absent
(`get_trading_activity`, `inspect_pool_lifecycle`,
`inspect_liquidity_events`, `inspect_transaction`,
`retrieve_historical_comparison`), plus `await_investigation` (not in the
13). The planner is registry-driven: a step is planned only when its tool
is registered; a missing tool becomes a plan gap, never a silent omission.

**Assistant question categories** (`backend/assistant.py:_CATEGORY_TOOLS`):
`liquidity`, `volume-market`, `identity`, `evidence`, `risk`, `new-mint`,
`general`, `coordination`, `recent-change`, `comparison` — each maps to
the tools that may answer it. Two-round tool loop max; bounded
(≤4000-char) report summary + routing hint into the LLM path; prompt
budgeted under Groq's 8,000 TPM ceiling (merged `22c1b44`,
`too_large_hits: 0` since).

## 4. The autonomous loop (14 steps, run 3 evidence)

Objective → `submit_objective` (deterministic interpretation, budgets
clamped) → durable task → `build_runtime` (planner resolution) →
claim → plan → execute tools → evaluate → `completed` / `partial` /
`failed` / `needs_user_input`. Run 3 (6 Dec ~09:31 WAT, deployed SHA
`9653283`) evidenced steps A, C, D, E, I, J, K, L PASS and spec areas 1,
3, 4, 6 PASS; no spec area fails. The task finished PARTIAL with no
closable gap (originality UNKNOWN has no available closer), so the stop
was justifiable.

**Crash-resume:** the runtime resumes a claimed task after a crash from
its checkpoints; non-terminal states are preserved by restart recovery.
Restart persistence verified 4 Dec 2026 (all records survive an API
restart); live failure-injection is code-verified only.

## 5. What is NOT proven (open, 6 Dec 2026)

| Item | Status |
|---|---|
| Replan/continuation for a closable gap | **NOT DONE / unproven.** Run 3 steps G/H PARTIAL. Needs a run in which a closable gap exists, or a deliberately constructed one. |
| Task plan/action/decision records observable | **DONE 7 Dec 2026.** `/api/tasks/*` returns 200 for the owning tenant (public API enabled on the deployment; live `/health`: `public_api_enabled: true`). Task plan/action/decision records are observable through the public API. |
| `LLMPlanner` producing a valid plan live | **OPEN.** Wiring confirmed (`agent_service.py:91-111`); live `/health` reports `llm_provider: groq`; never observed producing a plan, and the plan is now observable through the public API (enabled 7 Dec 2026). |
| D-A6 live re-proof ("What about BONK" guard) | **OPEN — dispatch only, zero CoinGecko calls.** Targeted probe on the stored run-3 session. |
| Step-B mistargeted call | **OPEN — small backend fix.** Run 3 step B's first retrieval call used the task id as `investigation_id`. A call addressed to a non-investigation id should not be issued. |
| D-INT-2 (slow turns) / D-INT-3 (fallback dump) / D-INT-4 (`tool_calls: []` gap) | **OPEN.** See `docs/ASSISTANT_ASYNC_TURNS.md` (D-INT-2) and `docs/AI_INVESTIGATOR.md`. |
| D-V-1 (G1 budget truncation not disclosed on the reply), D-V-2 (G2 plan-gap branch not a distinct check) | **OPEN (Low).** No fix record, no fix branch. |
| `solana_mint` / `solana_pools` in the report record | **RESOLVED.** `solana_mint` populated in the report record (master closure, 6 Dec 2026); `solana_pools` populated on the normal path by the GeckoTerminal cross-check (Route 3, 7 Dec 2026 — each entry `source: "geckoterminal"`, no vault fields) and carries RPC-discovered pool facts in degraded mode. |
| Assistant turns: async/polling | **NOT BUILT.** See `docs/ASSISTANT_ASYNC_TURNS.md` — PENDING the A1 async-turn contract. |

## 6. Boundaries the agent never crosses

- No universal safety score; no Signal A claim as validated; no swaps; no
  automated trading; no four-signal scoring; no Blink. (Founder decisions;
  AGENTS.md.)
- The model never gets shell access, arbitrary database queries, or
  unrestricted RPC execution. Tool calls are validated and executed by the
  backend.
- The LLM must not change an UNKNOWN into VERIFIED. Evidence
  classifications VERIFIED / OBSERVED / INFERRED / UNKNOWN are used
  consistently; an inference is never presented as a verified observation;
  UNKNOWN is never converted into a negative finding.
- Missing data is shown as unknown, never zero. A partial retrieval is
  never presented as complete.
- The CoinGecko breaker gates every investigation start, from every entry
  point (API, assistant tool, Telegram worker, monitor worker) — one
  starter, one budget, one accounting.
