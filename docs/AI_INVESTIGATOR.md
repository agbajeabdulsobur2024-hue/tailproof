# AI Investigator

The AI investigator is the conversational front end of the Tailproof
deterministic engine. It understands a question, plans an
investigation, invokes registered backend tools, interprets the
returned evidence, and explains uncertainty. It investigates using
the engine and **never invents findings**: every figure in a reply
comes from a tool result or the investigation record, and every
claim is labelled VERIFIED / OBSERVED / INFERRED / UNKNOWN.

Owner: AI investigator + persistence coordinator. Branch:
`feat/ai-investigator`. Status: implemented, tested, verified live
against Groq; merge needs founder approval.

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
- **`backend/tools.py`** — the registered tools: `investigate_token`,
  `get_market_overview`, `get_liquidity_observations`,
  `get_evidence` (Tier 1's `compare_tokens` is picked up
  automatically when it lands on this branch — the planner is
  registry-driven; the comparison routing hint still needs the
  merge follow-up noted in the register).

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
- **Deployment note:** Railway currently sets `GEMINI_API_KEY`
  only, so the deployed app reports no live LLM until
  `GROQ_API_KEY` is set where the app runs — a founder action.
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

Suite: **909 passed, 3 skipped, 1 warning** (pre-existing
Starlette/httpx deprecation). New: 46 planner/interpreter/
uncertainty/investigator tests + 3 tool-loop tests (2 id tests
+ 1 no-tool-call test) + 3 429-retry
tests + 1 compact-trace regression test. Mocked-provider tests
cover tool-calling, follow-up context retention (D7 transcript),
and the deterministic contract. Postgres live tests are gated
behind `TAILPROOF_LIVE_POSTGRES=1` + `DATABASE_URL` and were not
run here; the MemoryStore path is covered end-to-end. No live LLM
call is made anywhere in the test suite.

## Merge dependencies

- Base: D7 per-investigation transcript (`fix/d7-transcript-restore`,
  f2afc2e + 5d6d041) — already the base of this branch.
- Tier 1 `compare_tokens`: planner picks it up automatically at
  merge; the `_ROUTING_HINTS["comparison"]` text (says comparison
  is not built) needs updating at merge.
- Merge + deploy need founder approval. `GROQ_API_KEY` must be set
  on Railway by the founder for the deployed app to have a live LLM.
