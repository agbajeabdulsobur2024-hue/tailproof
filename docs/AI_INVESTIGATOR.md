# AI Investigator

The AI investigator is the conversational front end of the Tailproof
deterministic engine. It understands a question, plans an
investigation, invokes registered backend tools, interprets the
returned evidence, and explains uncertainty. It investigates using
the engine and **never invents findings**: every figure in a reply
comes from a tool result or the investigation record, and every
claim is labelled VERIFIED / OBSERVED / INFERRED / UNKNOWN.

Owner: AI investigator + persistence coordinator. Status (6 Dec 2026,
HEAD `8554a5b`): **implemented, merged to `main`, verified live against
Groq** (4 Dec 2026 live turns; 6 Dec 2026 acceptance run 3 + Groq
re-proof). The `feat/ai-investigator` branch work is on `main`; the
"merge needs founder approval" line in earlier revisions is superseded.
This file is refreshed 6 Dec 2026 (master-closure workstream E); the
4 Dec live findings below are preserved as the verification record.

## Architecture

```
question → classify → plan → (LLM tool-calling loop | deterministic fallback)
              ↓            ↓
        planner.py   interpreter.py + uncertainty.py
```

- **`backend/assistant.py`** — `handle_assistant`: classifies the
  question, builds the plan, runs the LLM tool-calling loop when a
  provider is configured, and falls back to the deterministic path
  (same plan, same tools, no model) when there is no provider or
  the provider fails. The fallback is not a degraded mode: it
  answers from the same evidence with the same classifications.
- **`src/tailproof/ai/planner.py`** — `build_plan`: registry-driven.
  A step is planned only when its tool is registered; a missing
  tool becomes a plan gap, never a silent omission. Gating:
  `investigate_token` is offered only when no completed
  investigation already covers the token (or the user asks about a
  different mint); the deterministic path never starts a run.
- **`src/tailproof/ai/interpreter.py`** — `interpret_tool_results`:
  turns tool results into claims, each VERIFIED / OBSERVED /
  INFERRED / UNKNOWN with evidence refs. Enumerates EVERY pool
  in the record (see defect 1). Never invents a figure: a
  distinctive fabricated value in a fixture (424242.42,
  777777.77) appears nowhere in the output.
- **`src/tailproof/ai/uncertainty.py`** — `GAP_CATALOG` (13 topics)
  + `explain_unknowns`: every gap gets a plain-language
  explanation of what is unknown and why, rendered with an
  explicit `[UNKNOWN]` tag.
- **`src/tailproof/ai/tools.py`** — `complete_with_tools`: the
  shared tool-calling loop (max rounds, OpenAI-shaped tool
  messages). **`src/tailproof/ai/protocol.py`** — `ToolCall`
  (now carries the provider's `id`), `AssistantReply`,
  `LLMProvider`. **`src/tailproof/ai/providers.py`** — Groq /
  Gemini / OpenRouter HTTP providers, provider chain, 429 retry.
- **`backend/tools.py`** — the registered tools (8 on `main`
  `8554a5b`): `investigate_token`, `await_investigation`,
  `get_market_overview`, `get_liquidity_observations`,
  `compare_tokens`, `get_evidence`, `get_risk_findings`,
  `analyse_volume_liquidity_relationship`. Tier 1's `compare_tokens`
  has landed and the planner picks it up (registry-driven); the
  comparison routing hint now instructs the model to call
  `compare_tokens` with the session's slot A/B investigation ids
  (`backend/assistant.py`, `_ROUTING_HINTS["comparison"]`).

## LLM provider status

- **Groq is the live provider** (founder authorisation, 4 Dec 2026
  ~13:19 WAT). Model `openai/gpt-oss-120b` — the tested model.
  Configured by env: `GROQ_API_KEY` (via the custom.groq
  connector; never printed, copied, or logged), `LLM_PROVIDER=groq`,
  `LLM_MODEL=openai/gpt-oss-120b`. Code defaults:
  `src/tailproof/ai/providers.py` (`GroqProvider._default_model`,
  `_PROVIDER_DEFAULTS["groq"]`); config derivation in
  `backend/config.py:load_backend_config`.
- **Gemini is STOPPED** (founder decision, 4 Dec 2026 ~03:38 WAT,
  after five consecutive deployed failures) and the stop is
  enforced in code: `get_provider_chain()` excludes Gemini
  absolutely, even with `LLM_PROVIDER=gemini` or `GEMINI_API_KEY`
  alone. `GeminiProvider` remains for explicit construction/tests.
- **Deployment note (6 Dec 2026):** Groq IS the deployed provider —
  live `/health` reports `llm_provider: groq`, and the Groq re-proof
  (6 Dec ~10:44 WAT) confirmed a real Groq turn on the deployed app
  (provider `groq`, fallback `false`, 4.13 s, 1 real retrieval tool
  call, zero new CoinGecko calls). The earlier note that Railway sets
  `GEMINI_API_KEY` only is obsolete. The remaining provider gap is
  verification, not wiring: `LLMPlanner` has never been observed
  producing a valid plan live, and the plan itself is now observable
  through the public API (enabled on the deployment 7 Dec 2026; live
  `/health`: `public_api_enabled: true`).
- **CoinGecko freeze removed** (founder decision 1, revised 4 Dec
  2026, FD-2026-12-04-05): CoinGecko must never be deliberately
  blocked, frozen or disabled. Budget enforcement is the circuit
  breaker, not a freeze. All live verification used the seeded JOB
  investigation (stored record, zero live calls) while the freeze
  stood; live investigations now run with the breaker as the
  control.

## API contract extension (`POST /api/assistant`)

Beyond the pre-existing fields, a reply now carries:

- `plan` — `{category, categories, steps: [{tool, arguments,
  purpose}], gaps: [{topic, what, why}]}` (also stored on the
  transcript assistant entry).
- `tool_results` — compact trace per executed tool (market:
  pools_discovered / pools_with_market / total_trades /
  total_volume_usd / volume_partial; liquidity: observations;
  evidence: found / matches). Numeric strings are parsed, so a
  stored `"53796.66..."` volume is reported as 53796.66, not 0.0.
- `interpretation` — present when the deterministic path ran:
  `{claims: [{text, classification, evidence_refs}], unknowns}`.
- `evidence_refs` — refs for the reply's claims: evidence files
  with sha256 for market/evidence questions, on-chain refs
  (boundary tx + pool) for liquidity questions (see defect 2).
- `provider` is `groq` on a live turn,
  `deterministic-fallback` otherwise; `fallback_reason` is
  `not_configured` or `provider_failed`.

## The two evaluation defects — fixed, live evidence

**Defect 1 — list ALL identified-only pools.** The 4 Dec evaluation
identified 16 pools but listed only 4. Fixed three ways: a
system-prompt completeness rule (enumerate EVERY pool; a summary
count must match the list); a deterministic pool-list appendix in
the LLM path (gated on a pool question + a `get_market_overview`
plan step + a completed record); the interpreter enumerates every
pool as its own OBSERVED claim. **Live:** the evaluation question
answered via Groq lists all 17 pools in the model's own table
(1 measurable + 16 identified-only with reasons) — 17/17,
verified 4 Dec 2026 (13.51s turn).

**Defect 2 — evidence_refs for every VERIFIED claim.** The
evaluation claimed VERIFIED with no refs. Fixed: the
`_attach_evidence_refs` VERIFIED-widening rule is exercised by
both paths; unknowns render with `[UNKNOWN]`; the interpreter's
VERIFIED mint claim carries its own ref; `get_evidence` replies
list match filenames + on-chain refs. **Live:** Groq turns carry
refs (5 for market, 3 for liquidity, 8 for evidence). Honest
note: the live Groq turns made no VERIFIED claim in their prose,
so the VERIFIED→refs rule is verified by the mocked test, not by
a live VERIFIED claim.

## Live findings (4 Dec 2026, seeded JOB, zero CoinGecko calls)

- **Tool-loop 400 (real bug, fixed):** `complete_with_tools`
  re-sent tool calls without an `id` and tool results as
  `{"role": "tool", "name": ...}`. Groq requires the OpenAI shape.
  Fixed: provider id preserved (`_parse_openai_tool_call`),
  synthetic `call_{round}_{index}` when absent, tool results with
  matching `tool_call_id`. Regression tests in
  `tests/unit/test_ai_tools.py`.
- **Groq 429 / TPM (free tier 8,000 tokens/min):** a tool-calling
  turn sends two large rounds (~4,000–6,600 tokens each), so
  round 2 routinely 429s — even in isolation (round 1 used 1,955
  tokens, round 2 requested 6,537). Mitigation in the provider
  layer: one retry after `Retry-After + 2s` margin (the bare
  retry-after 429d again twice; the margin fixed it), on a fresh
  `Request` object (reusing the Request failed live twice with
  "Remote end closed connection without response"). A second 429
  raises and the handler falls back deterministically — the turn
  still answers correctly. **Throughput consequence:** back-to-back
  turns exceed the budget (3 turns ≈ 25,000 tokens in 90s vs
  12,000 allowed), so 2 of 3 back-to-back turns fell back. Live
  calls must be spaced (~1 turn/min) for reliable Groq turns;
  the acceptance re-run of point 7 must space calls.
- **Latency observed:** clean Groq turn 3.28s (evidence); with a
  429 retry ≈13.5s; back-to-back fallback turns 7–43s
  (deterministic answers are ~0.5–2s; the long ones are the
  failed LLM attempts + retries before fallback).
- **All three tools proven live via Groq:** `get_market_overview`
  (Q1, twice), `get_liquidity_observations` (Q2, 26.85s),
  `get_evidence` (isolated turn, 3.28s, refs 8).

## Tests

Suite: **1,659 passed, 15 skipped, 0 failures** (standard run, HEAD
`8554a5b`, 6 Dec 2026; live-Postgres 1,673 / 1 / 0). The 4 Dec figure
(909 passed) below is superseded. New: 46 planner/interpreter/
uncertainty/investigator tests + 3 tool-loop tests (2 id tests
+ 1 no-tool-call test) + 3 429-retry
tests + 1 compact-trace regression test. Mocked-provider tests
cover tool-calling, follow-up context retention (D7 transcript),
and the deterministic contract. Postgres live tests are gated
behind `TAILPROOF_LIVE_POSTGRES=1` + `DATABASE_URL` and were not
run here; the MemoryStore path is covered end-to-end. No live LLM
call is made anywhere in the test suite.

## Live re-proof (6 Dec 2026)

- **Acceptance run 3** (deployed SHA `9653283`, 6 Dec ~09:31 WAT):
  the autonomous loop ran end to end; 17 real retrieval tool calls
  across follow-ups with zero new CoinGecko calls; transcript 10→14
  with context preserved; D-A4 verified fixed live (three mint-less
  follow-ups resolved to the finished task, including the exact run-2
  failing phrasing). Groq failed on all four follow-up turns and the
  deterministic fallback answered honestly from the stored report each
  time, with explicit disclosure, no fabrication.
- **Groq re-proof** (6 Dec ~10:44 WAT, `GROQ_FIX_VERIFICATION.md` §9):
  targeted mint-less follow-up in the run-3 session, same K1 question
  run 3 answered by fallback — provider `groq`, fallback `false`,
  HTTP 200, 4.13 s, 1 real retrieval tool call
  (`get_liquidity_observations`), genuine LLM-generated explanation
  quoting $3,802,282.516205977, classification EXACT; zero new
  CoinGecko calls (usage 6,676 before and after); `/api/llm/health`:
  Groq ok, errors 0, rate-limit hits 0, too-large hits 0.
- **Open residuals:** D-INT-3 (deterministic fallback dumps the generic
  report for out-of-scope questions — stored transcript shows "What
  about BONK" answered with the ABR dump); D-INT-4 (a live Groq turn
  records `tool_calls: []` while citing tool facts); D-A6 live re-proof
  owed (targeted probe on the stored run-3 session, zero CoinGecko
  calls); replan/continuation for a closable gap never demonstrated;
  `LLMPlanner` never observed producing a valid plan live. Groq 413s
  are fixed by prompt budgeting (merged `22c1b44`, `too_large_hits: 0`
  since); Groq 429 rate-limiting persists (`rate_limit_hits` 3→4 during
  integration verification, 8,000 TPM ceiling) — a provider constraint
  at $0, not a defect. Assistant turns remain slow/variable (2 s–180 s+);
  turns over 120 s still 500 at the proxy — D-INT-2 (async/polling
  architecture) is open; see `docs/ASSISTANT_ASYNC_TURNS.md`.

## Merge dependencies — resolved

- Tier 1 `compare_tokens` has landed; the `_ROUTING_HINTS["comparison"]`
  text now instructs the model to call it with the slot A/B ids.
- D7 per-investigation transcript is on `main` (transcript is a
  retrievable server resource, `GET /api/investigations/{id}/transcript`).
- The AI-layer Stage 2 + autonomous-agent gaps G1–G6 are merged
  (`316ed92`, 6 Dec 2026). No merge is outstanding for this file's scope.
  `GROQ_API_KEY` is set on the Railway `tailproof` service (live provider).
