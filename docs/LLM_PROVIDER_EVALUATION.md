# LLM Provider Evaluation — Tailproof P0 (Stage 2)

Decision brief for the founder. **The provider decision is made
(founder, 3 Dec 2026 ~09:09 WAT) and recorded here as decided:**

- **Primary: Gemini** — an available Flash model supporting
  reliable function calling. Reason: best overall fit for
  conversational investigation; function calling matters because
  the AI must invoke Tailproof's actual investigation services,
  not simply generate answers.
- **Fallback: Groq**, subject to separate testing. Reason: speed
  and OpenAI-compatible API.
- **OpenRouter: NOT a primary dependency** — free-tier
  restrictions (50 requests/day without a $10 purchase) and
  rotating model availability rule it out.
- **Rules:** provider replaceable through an abstraction; never
  expose API keys in frontend code; no paid fallback or automatic
  billing; do not send private credentials or sensitive
  information to either provider; no account or key creation
  without the founder (he will supply what's needed when
  integration time comes).

**Sequencing (founder):** (1) investigation engine — done;
(2) FastAPI backend; (3) responsive Next.js web app; (4) AI
layer integration AFTER the web app; (5) Railway deploy +
verify. Consequence: this track's work is evaluation +
provider abstraction ONLY — no live AI integration into the
investigation flow yet. The abstraction is built so step 4 is
a wiring step, not a rebuild, and the deterministic engine
works without any LLM throughout. No live wiring was done by
this track; the deferral is recorded here explicitly.

The evidence below supports the founder's decision; it does not
reopen it. No account has been created and no API key has been
obtained by this evaluation.

- **Researched:** 3 Dec 2026, by Track E (LLM provider evaluation
  + provider abstraction).
- **Scope:** one free LLM provider initially, behind the provider
  abstraction in `src/tailproof/ai/` (blueprint §7, brief §8).
  The deterministic engine is the source of market truth and
  works without any LLM; the LLM only explains evidence.
- **Budget:** $0. No paid services, no subscriptions, no new
  accounts created by this evaluation, no billing activated.
- **Claim labels (repo standard):** **VERIFIED** — read on the
  provider's own page, URL + date given. **INFERRED** — follows
  from verified facts or from a secondary source quoting the
  provider; says what would confirm it. **UNKNOWN** — could not
  be established from a primary source; not guessed.

> Free tiers move fast. Every limit below was true on the page
> on 3 Dec 2026; re-check the provider's own page at
> provisioning time. Model IDs especially churn: Groq removed
> its Llama chat models from the free tier in Aug 2026, and
> OpenRouter's free roster turns over weekly.

## 1. Candidates and the free model each would use

| Provider | Free model proposed for P0 | Why this one |
|---|---|---|
| Google Gemini | `gemini-3.8-flash` | Current free Flash flagship; 1M-token context; function calling + structured outputs supported |
| Groq | `openai/gpt-oss-20b` | Fastest free chat model on Groq (~1,000 tok/s); free tier; strict structured outputs |
| OpenRouter (free models) | `openrouter/free` router, or a pinned `:free` model such as `google/gemma-4-31b-it:free` | Only way to use OpenRouter at $0; the router picks a free model per request |

## 2. Side-by-side comparison

### 2.1 Free request / rate limits

| | Gemini (`gemini-3.8-flash`) | Groq (`openai/gpt-oss-20b`) | OpenRouter (`:free` models) |
|---|---|---|---|
| Requests / min | **UNKNOWN** — Google no longer publishes per-model RPM/TPM/RPD; exact limits are shown per project in AI Studio only | **VERIFIED** 30 RPM | **VERIFIED** 20 RPM |
| Requests / day | **UNKNOWN** — same as above; RPD resets at midnight Pacific time | **VERIFIED** 1,000 RPD | **VERIFIED** 50 RPD if < $10 credits ever bought; 1,000 RPD if ≥ $10 ever bought (granted from 9 credits) |
| Tokens / min | **UNKNOWN** — same as above | **VERIFIED** 8,000 TPM | No token cap — limits count requests, not tokens |
| Tokens / day | **UNKNOWN** | **VERIFIED** 200,000 TPD | No token cap |
| Scope of limits | Per Google Cloud project, not per key | Per organisation, not per key/user; whichever threshold is hit first stops you | Per account, across all `:free` models together; extra accounts/keys do not add quota |
| On exceeding | `429 RESOURCE_EXHAUSTED` | `429 Too Many Requests` | `429` — from OpenRouter itself or from the upstream provider (shared capacity); a negative credit balance gives `402` even on free models |
| Cost to raise the cap | Link a billing account (paid tier) | Add a card for the Developer tier (paid per-token rates apply beyond free) | **A $10 credit purchase** (one-time, + 5.5% fee, $0.80 minimum — so $10.80) raises the daily cap to 1,000 |

**Sources (VERIFIED, read 3 Dec 2026):**

- Gemini rate limits — https://ai.google.dev/gemini-api/docs/rate-limits :
  "Rate limits depend on a variety of factors (such as your usage
  tier) and can be viewed in Google AI Studio." "Specified rate
  limits are not guaranteed and actual capacity may vary." Free
  tier qualification: "Active project or free trial; some projects
  need verification."
- Groq rate limits — https://console.groq.com/docs/rate-limits :
  `openai/gpt-oss-20b` 30 RPM / 1K RPD / 8K TPM / 200K TPD
  (same for `openai/gpt-oss-120b` and `qwen/qwen3.8-27b`).
  Caveat: the page labels the table "the base limits for the
  Developer plan" while every secondary source treats these
  values as the free-plan limits; the console Limits page shows
  the exact per-organisation limits, so confirm there at
  provisioning.
- OpenRouter limits — https://openrouter.ai/docs/api/reference/limits
  (page updated 2026-12-03): free-model table "Less than 10
  [credits purchased, all time] · 20 · 50; At least 10 · 20 ·
  1000". Daily counter visible at `GET /api/v1/key`
  (`free_model_daily_requests`).

**What this means for P0:** a demo investigation with tool
calling costs several requests (plan → tool calls → final
answer). OpenRouter's 50/day unfunded cap is ~10–15
investigations a day at most, and a single busy demo could
exhaust it. Groq's 1,000/day and 200K tokens/day comfortably
covers a hackathon demo; its binding constraint is 8,000 TPM —
a full report JSON plus history in one prompt can approach
that, so prompts must stay small (send the report summary, not
the whole evidence dump). Gemini's free allowance cannot be
stated as a number until a project exists — that is itself a
finding: its capacity is unverifiable before provisioning.

### 2.2 Context window

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Context | **VERIFIED** 1,048,576 input tokens; 65,536 output tokens (`gemini-3.8-flash`) — https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash | **VERIFIED** 131,072 tokens; max completion 65,536 (`openai/gpt-oss-20b`) — https://console.groq.com/docs/models | Depends on the model routed to. **INFERRED** (secondary source reading OpenRouter's public models API, 2 Dec 2026): free chat models range 262K–1M tokens, e.g. `google/gemma-4-31b-it:free` 262,144; `nvidia/nemotron-3-ultra-550b-a55b:free` 1,000,000; `openrouter/free` router 200K. Verify against the live models API at provisioning — the roster churns. |

Tailproof's use needs far less than any of these windows: a
report JSON is a few thousand tokens. Context is not the
deciding factor; the 131K Groq window is ample if prompts are
kept to the report summary plus short history (blueprint §6E:
bounded context, stored investigation records).

### 2.3 Tool / function calling

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Supported? | **VERIFIED** — function calling listed as supported on the `gemini-3.8-flash` model page (same URL as §2.2) | **INFERRED** — Groq's own docs were not read for this in this evaluation; secondary sources quoting Groq's docs (groq-python SDK docs; independent provider-landscape research, Sep 2026) state tool use is supported on all hosted models, up to 128 functions, with parallel tool calls on some models. **Confirm empirically** before relying on it: gpt-oss models have a documented history of `tool_use_failed` / unparseable tool-call arguments in secondary reports. | **INFERRED** — depends on the model. OpenRouter documents `provider.require_parameters: true` to restrict routing to providers supporting all supplied parameters, and the `openrouter/free` router filters by capability (tools, structured output). Whether a given `:free` model supports tools must be checked per model in the models API. |

Our abstraction (`src/tailproof/ai/`) sends tools in the
OpenAI function shape to Groq/OpenRouter and translates them to
Gemini `functionDeclarations`; the backend validates every tool
call before executing it, and the model never gets shell or
arbitrary-RPC access (blueprint §6C).

### 2.4 Structured outputs

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Supported? | **VERIFIED** — structured outputs listed as supported on the `gemini-3.8-flash` model page | **INFERRED** — secondary sources quoting Groq's docs: strict mode (`response_format.json_schema.strict: true`) uses constrained decoding on `openai/gpt-oss-20b`, `openai/gpt-oss-120b` and `qwen/qwen3.8-27b`; "streaming and tool use are not currently supported with Structured Outputs". Confirm empirically. | **INFERRED** — per-model; some free models support `response_format`, some (e.g. Nemotron free variants, per secondary research) do not, in which case tool calling is the fallback for extraction. |

Structured output matters less for P0 than tool calling: the
report JSON is produced deterministically by the engine, and
the LLM's job is explanation, not schema-constrained
extraction. It matters for Stage 2 intent detection if that
uses a JSON plan.

### 2.5 Response speed

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Speed | **UNKNOWN** — Google publishes no latency figure for the free tier on the pages read | **VERIFIED** ~1,000 tokens/s for `openai/gpt-oss-20b`, ~500 tok/s for `openai/gpt-oss-120b`, ~450 tok/s for `qwen/qwen3.8-27b` (Groq models page). Groq is the fastest of the three by design (LPU inference). | **UNKNOWN** as a number; **INFERRED** slower and more variable — free models run on shared upstream capacity and "latency rises at peak" (secondary sources, Sep–Nov 2026). |

### 2.6 Reliability

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Reliability | **INFERRED** weak guarantee: Google states "Specified rate limits are not guaranteed and actual capacity may vary." No uptime SLA on the free tier was found on the pages read — **UNKNOWN**. | **INFERRED** — Groq's docs note the published table is "a high level summary and there may be exceptions"; exact limits live in the console. No free-tier SLA found — **UNKNOWN**. Model deprecation is a real risk: Llama chat models were shut down for free/Developer users 16 Aug 2026 with ~2 months' notice. | **INFERRED** weakest: independent testing (Nov 2026, secondary source) recorded 127 `429` errors in 19 days while staying under OpenRouter's own limits — the upstream provider's shared pool is usually the binding constraint, not your quota. Free-model availability "varies and some are temporarily unavailable" (OpenRouter's own free-router caveats, via secondary sources). |

All three need the same mitigation, already in the design:
rate-limit handling with backoff, graceful failure, and the
deterministic fallback (blueprint §7). No provider's free tier
is production-grade; for the P0 demo that is acceptable.

### 2.7 Data retention and training policies

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Training on your prompts? | **VERIFIED Yes on the free tier.** Pricing page — https://ai.google.dev/gemini-api/docs/pricing — free tier: "Content used to improve our products"; paid tier: "Content **not** used to improve our products". So free-tier prompts (including any user question and any report content sent) may be used to improve Google's products. | **INFERRED No.** Secondary sources quoting Groq's Services Agreement: "Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models" without explicit permission, account-wide, not split by tier; and "By default, Groq does not retain customer data for inference requests", with troubleshooting/abuse logs kept at most 30 days and Zero Data Retention self-serve in the console. **This was not read on Groq's own page in this evaluation — verify on Groq's terms/data page before sending real user content.** | **VERIFIED — varies by upstream provider.** Provider-logging page — https://openrouter.ai/docs/guides/privacy/provider-logging (updated 2026-11-24): each provider has its own policy; account settings can block routing to providers that may train (separate settings for paid and free models); opting out can leave fewer free models available. OpenRouter itself does not log prompts by default (opt-in). Retention tiers: zero retention (ZDR), safety retention, or retained-for-a-period (per provider). Some free endpoints explicitly state inputs/outputs may be used to train. |
| Retention | **UNKNOWN** in detail — not stated on the pricing/rate-limit pages read; the terms page governs. | **INFERRED** — no routine retention by default (see above); verify. | **VERIFIED** — per provider, shown on each endpoint; ZDR routing available via `provider.zdr: true`. |

**Consequence:** Tailproof sends mint addresses, report
summaries and user questions to the provider. Mint addresses
are public on-chain data, but user questions are user content.
On Gemini free tier that content may be used for product
improvement; on Groq it contractually may not (to be verified);
on OpenRouter it depends on which upstream provider serves the
request, which the founder must control via the privacy
settings. Do not send private user data to any provider without
considering its data policy (blueprint §7).

### 2.8 Commercial usage restrictions

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Commercial use | **UNKNOWN** — the free tier is described as "For developers and small projects getting started with the Gemini API." No explicit commercial prohibition or permission was found on the pages read. | **UNKNOWN** — no commercial-use restriction for the free plan was found in the secondary sources read; Groq's own terms were not read. | **UNKNOWN** — no prohibition found; OpenRouter's FAQ (via secondary sources) says free models "are usually not suitable for production use" because of the rate limits, which is a practical restriction, not a legal one. |

None of the three was verified as commercially unrestricted on
its free tier. The founder should read the terms of the chosen
provider before any commercial use; for the P0 hackathon demo
this is not a blocker.

### 2.9 API key without payment

| | Gemini | Groq | OpenRouter |
|---|---|---|---|
| Key without payment? | **VERIFIED** — free tier needs no billing account: pricing page "Start building free of charge"; free-tier qualification is an "Active project or free trial". Caveat: "some projects need verification" (rate-limits page) — what that verification requires (e.g. a card) is **UNKNOWN** until a project is created. | **INFERRED** — multiple secondary sources state the Free plan needs no credit card and a key is created in the GroqCloud console; the Developer tier (higher limits) is the one that needs a card. Groq's own signup page was not read. | **INFERRED** — multiple secondary sources state no credit card is needed to sign up and use `:free` models at the 50/day level. OpenRouter's own signup page was not read. |

## 3. What the $0 posture does and does not allow

- **Allowed at $0:** Gemini free tier; Groq free plan; OpenRouter
  `:free` models at 50 requests/day.
- **Not allowed at $0 without a founder decision:** OpenRouter's
  1,000/day tier (needs a one-time $10 credit purchase, $10.80
  with fees); any paid tier, billing account, or card-linked
  upgrade on any provider; any spend on fallback models.
- **Standing constraint (D-01, D-23):** no new accounts were
  created by this evaluation. Creating the provider account is
  the founder's step (§6) — it is a new account, and the
  founder must do it personally.

## 4. Founder decision (decided 3 Dec 2026) and the evidence for it

**Primary: Gemini (`gemini-3.8-flash`). Fallback: Groq
(`openai/gpt-oss-20b`), subject to separate testing. OpenRouter:
ruled out as a primary dependency.** The evidence in §2
supports each point of the decision:

**Why Gemini is primary — function calling is the deciding
capability.** The AI must invoke Tailproof's actual
investigation services, not generate answers, so reliable
function calling outranks raw speed. Gemini is the only
candidate whose function calling is **VERIFIED on the
provider's own model page** (supported badge on
`gemini-3.8-flash`), alongside structured outputs (also
VERIFIED supported) and the largest context window (VERIFIED
1,048,576 input tokens). Groq's tool calling and structured
outputs are only INFERRED from secondary sources quoting
Groq's docs, with a documented history of gpt-oss tool-call
argument failures — good enough for a fallback, not the basis
for the primary. Gemini's free tier is genuinely $0 for input
and output on the Flash models (VERIFIED "Free of charge"),
with no billing account needed, so the primary costs nothing
to run.

**Why Groq is the fallback — speed and a shared API shape.**
Groq is the fastest candidate (VERIFIED ~1,000 tok/s on
`gpt-oss-20b`) and speaks the OpenAI chat-completions shape,
so the abstraction already covers both providers with one
code path and a swap is a one-line env change. Its free tier
is the most precisely specified of the three (VERIFIED 30 RPM
/ 1,000 RPD / 8,000 TPM / 200,000 TPD), which makes its
capacity plannable — the fallback must be dependable when the
primary is not, and Groq's numbers are known in advance.
Separate testing is required before the fallback is relied on:
tool calling must be verified empirically with a real key
(secondary reports of gpt-oss argument-parsing failures), and
Groq's no-training position must be confirmed on Groq's own
terms page (currently INFERRED from secondary quotes).

**Why OpenRouter is ruled out — the free tier cannot carry
the product.** The 50 requests/day unfunded cap (VERIFIED on
OpenRouter's own limits page) is too thin for a tool-calling
chat demo — a few investigations exhaust the day — and the
only documented way to 1,000/day is a $10 credit purchase,
which breaks the $0 posture unless the founder explicitly
approves it. The free roster also churns weekly (a pinned
model may disappear mid-demo), and reliability is the weakest
of the three (INFERRED: independent Nov 2026 testing recorded
127 upstream `429`s in 19 days while staying under OpenRouter's
own limits). Data policy is per upstream provider and must be
managed in settings. OpenRouter stays a known future option
(a multi-provider router once a credit decision exists), not a
P0 dependency.

**What the decision costs.** Gemini primary trades data policy
and verifiable capacity for the verified function-calling
capability: free-tier content is used to improve Google's
products (VERIFIED), so user questions and report content sent
to Gemini may be used for product improvement — the founder's
rule (do not send private credentials or sensitive information
to either provider) is the mitigation, and mint addresses
themselves are public on-chain data. Gemini's free rate limits
are unpublished per model and only visible in AI Studio after
a project exists, so capacity cannot be verified in advance;
the Groq fallback (known limits, fastest) is the mitigation
for that too, and the deterministic fallback guarantees the
product works with no LLM at all.

## 5. Trade-offs, stated plainly

- **Gemini as primary** trades data policy and verifiable
  capacity for verified function calling, structured outputs
  and a 1M context. The free tier's training use (VERIFIED)
  is the real cost: never send private credentials or
  sensitive information to it (founder's rule), and keep
  prompts to the report summary plus the user's question.
  Its unpublished per-model limits mean the first capacity
  numbers come from AI Studio after provisioning — record
  them here when known. Its paid prices double on 1 Jan 2027,
  which does not affect the free tier but shows terms move
  without notice.
- **Groq as fallback** trades model capability for speed,
  known limits and a shared API shape. `gpt-oss-20b` is a
  smaller open-weight model; its tool-call argument parsing
  has failed in secondary reports, so it must be tested
  separately with a real key before it is relied on. Its
  8,000 TPM cap is the binding constraint: long report JSONs
  must be summarised before being sent. Groq has removed free
  models before (Llama, Aug 2026), so the model ID must be
  re-checked at provisioning and the swap must stay a
  one-line env change — it is, by design.
- **OpenRouter ruled out** trades away model choice for a
  dependency the free tier cannot carry (50/day, churn,
  shared-capacity `429`s). Its real value is as a future
  multi-provider router once a $10 credit decision exists —
  not as the P0 primary or fallback.
- **Whatever is chosen**, no free tier is production-grade:
  no SLA, no guaranteed capacity, and terms that change. The
  product must never depend on the LLM being available — the
  deterministic report is the product; the LLM is the
  explanation layer. That is already the architecture.

## 6. Exact next step for the founder

No action has been taken by Track E. The founder — and only
the founder — provisions the keys, at integration time
(sequencing step 4, after the web app), not now:

1. **Create a Google AI Studio project and a Gemini API key**
   (no billing account — free tier). **In AI Studio, read the
   project's actual rate limits** for `gemini-3.8-flash` (or
   the current available Flash model with function calling, if
   the model ID has changed) and record them here — they are
   not published per model.
2. **Verify function calling empirically** with a real key
   before the demo: one investigation through the chat path
   where the model must call a real backend tool (e.g.
   `get_liquidity_observations`), not answer from its own
   knowledge.
3. **Set the key in Railway variables** (backend service):
   `GEMINI_API_KEY=<the key>` (`LLM_PROVIDER=gemini` is
   optional when only `GEMINI_API_KEY` is set — a
   provider-specific key implies its provider; `LLM_API_KEY`
   remains accepted as a generic fallback, and
   `LLM_MODEL=gemini-3.8-flash` pins the model). Never put the
   key in the repo, in a file, or in chat. The backend reads it
   from the environment only; the key must never reach frontend
   code. Resolution order is documented in
   `src/tailproof/ai/providers.py:get_provider_chain`.
4. **Verify with a real investigation:** one mint
   investigation through the chat path, one follow-up
   question, and one run with the key removed to confirm the
   deterministic fallback still returns the report.
5. **Separately, provision and test the Groq fallback:** create
   a GroqCloud account (no card for the Free plan, per
   secondary sources), create one API key, confirm the exact
   limits for `openai/gpt-oss-20b` on the console Limits page
   (expect 30 RPM / 1,000 RPD / 8,000 TPM / 200,000 TPD),
   read Groq's Services Agreement / data page to confirm the
   no-training and retention position quoted in §2.7, enable
   Zero Data Retention if offered, and test tool calling with
   a real key. Only then is the fallback relied on. Switch
   with `LLM_PROVIDER=groq` / `LLM_MODEL=openai/gpt-oss-20b`.
6. **Do not create an OpenRouter account or buy OpenRouter
   credits** unless a separate decision approves it; at $0
   the 50/day cap stands and it is not a P0 dependency.

## 7. Sources

Primary (provider's own pages, read 3 Dec 2026):

- Gemini pricing — https://ai.google.dev/gemini-api/docs/pricing
- Gemini rate limits — https://ai.google.dev/gemini-api/docs/rate-limits
- Gemini 3.8 Flash model — https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash
- Groq rate limits — https://console.groq.com/docs/rate-limits
- Groq models — https://console.groq.com/docs/models
- OpenRouter limits — https://openrouter.ai/docs/api/reference/limits
- OpenRouter provider logging — https://openrouter.ai/docs/guides/privacy/provider-logging

Secondary (used only where marked INFERRED; each quotes or
re-checks the provider's docs — re-verify on the primary
source at provisioning):

- Groq tool use / structured outputs / no-training terms:
  Groq Python SDK docs via docsearch; independent provider
  landscape research (Sep 2026) and LLM-JSON fallback vendor
  research (Aug 2026), both quoting Groq's Services Agreement
  and Structured Outputs docs.
- Groq free plan without a card: Groq API key guides, Nov 2026.
- OpenRouter free-model roster and per-model context (2 Dec
  2026, from OpenRouter's public models API); OpenRouter free
  limits independently tested Nov 2026 (50/day, 20/min, 127
  upstream `429`s in 19 days under quota); OpenRouter FAQ on
  free models and production suitability.

## 8. How this maps to the implementation

- `src/tailproof/ai/protocol.py` — the `LLMProvider` protocol
  (ToolCall / AssistantReply), `NotConfigured`, `LLMError`.
- `src/tailproof/ai/fallback.py` — `DeterministicFallback`:
  summarises the report JSON deterministically, states no LLM
  is configured, never invents facts, never converts UNKNOWN
  into a confident answer.
- `src/tailproof/ai/providers.py` — `GeminiProvider`,
  `GroqProvider`, `OpenRouterProvider` (stdlib `urllib` only;
  keys from env only, never logged; inert without keys).
- `src/tailproof/ai/tools.py` — `complete_with_tools` loop
  (max 2 tool rounds).
- `src/tailproof/ai/__init__.py` — `get_provider()` and
  `get_provider_chain()`: configured provider(s) when a
  provider-specific key is set (`GEMINI_API_KEY` /
  `GROQ_API_KEY` / `OPENROUTER_API_KEY`, each with `LLM_API_KEY`
  as generic fallback) or when `LLM_PROVIDER` names a provider
  whose key resolves — `LLM_PROVIDER` unset plus
  `GEMINI_API_KEY` present resolves to Gemini; a bare
  `LLM_API_KEY` with no `LLM_PROVIDER` and no provider-specific
  key selects no provider; else the deterministic fallback;
  never raises for a missing key.
- Tests: `tests/unit/test_ai_fallback.py`,
  `tests/unit/test_ai_providers.py`,
  `tests/unit/test_ai_get_provider.py` — mocked HTTP only, no
  live LLM calls.

## 9. Revision — 6 Dec 2026 (supersedes §4 and §8 where they conflict)

The 3 Dec 2026 decision in §4 (Gemini primary, Groq fallback,
OpenRouter ruled out as primary) is **superseded by the
founder's Gemini hard-exclusion** (6 Dec 2026). Gemini is not
evaluated further, not used, and not proposed. The code was
changed to match: `GeminiProvider` and all Gemini schema
helpers were removed from `src/tailproof/ai/providers.py`;
`LLM_PROVIDER=gemini` (or any unknown name) now selects
nothing and fails closed with no silent substitution; the
`DEFERRED_IMPORTS` constraint that core modules must not pull
in the Gemini SDK is kept. §4 and §8 are preserved as history
and are not rewritten.

### 9.1 Revised recommendation

- **Primary: Groq, model `openai/gpt-oss-120b`.** Live evidence
  (6 Dec 2026): a Groq surrogate fetched via the registered
  `custom.groq` credential returns HTTP 200 with
  `User-Agent: Tailproof/1.0` (11 models listed, both gpt-oss
  models present); the urllib default User-Agent is rejected
  with Cloudflare HTTP 403 error 1010 — the User-Agent
  hypothesis is confirmed, and the repo's provider always
  sends the descriptive User-Agent. Rate limits re-verified
  on Groq's own docs (crawled 6 Dec): gpt-oss-120b and
  gpt-oss-20b both 30 RPM / 1K RPD / 8K TPM / 200K TPD
  (unchanged from 3 Dec). Groq data policy verified on Groq's
  own page: "By default, Groq does not retain customer data
  for inference requests"; Services Agreement §4.2 prohibits
  using inputs/outputs for training or fine-tuning; ZDR
  available to all customers; reliability/abuse logs up to 30
  days only. This upgrades the 3 Dec evaluation's INFERRED to
  VERIFIED. gpt-oss makes one tool call per reply (no parallel
  tool calls) — the tool-loop design accounts for it.
- **Secondary (optional): OpenRouter free models.** Docs-based
  only (no account, no key): free models with <10 credits
  purchased are 20 RPM / 50 RPD; ≥10 credits 20 RPM / 1000
  RPD; 402 for negative balance; 429 with exponential
  backoff. OpenRouter is never auto-selected; it joins the
  chain only when `LLM_PROVIDER=openrouter` names it.
- **Gemini: hard-excluded.** No evaluation, no use, no proposal.

### 9.2 Live proof (6 Dec 2026, zero CoinGecko calls)

A real AI investigation plus two follow-ups ran against the
local backend with a real Groq provider and the seeded JOB
investigation (mint `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`).
Transcript:
`~/workspace/tailproof-four-tracks/autonomous-agent-2026-12-06/live_proof_transcript.json`.

- Turn 1 (5.33 s): Groq, no fallback, answered from the
  context summary (no tool calls) — verdict INSUFFICIENT
  EVIDENCE, DogWifJob/JOB, 17 pools, correct.
- Turn 2 (52.9 s): Groq 429'd on the 8,000 TPM budget (three
  turns back-to-back exceeded it); the retry also 429'd, so
  the deterministic fallback ran the plan's
  `get_liquidity_observations` (recorded) and quoted the
  report honestly ("not generated by an AI model") with the
  exact boundary value $131,859.8152311924669298374029.
- Turn 3 (46.64 s): Groq, real tool call `get_evidence` with
  the boundary transaction hash (2 matches); the reply lists
  all five evidence files with SHA-256 hashes, every one
  verified exact against the seeded report — no fabricated
  hash. (The full five-file list came from the tool result
  plus the bounded investigation summary, which carries the
  evidence entries; the tool call confirmed the boundary file.)
- Usage: 5 logical requests, 19,253 total tokens, 4
  rate-limit hits, 1 error, 0 health checks. Zero CoinGecko
  calls. The 429 retry + deterministic fallback worked as
  designed under real rate pressure.

### 9.3 Implementation mapping (current, supersedes §8)

- `src/tailproof/ai/providers.py` — `GroqProvider`,
  `OpenRouterProvider` only (Gemini removed). Per-provider
  usage tracking (requests, tokens, errors, rate-limit hits,
  health checks, last error, last call); 429 retry once after
  Retry-After + 2 s (cap 30 s); `check_provider_health`
  (GET `{base}/models`, metadata only) and `get_llm_health()`
  (health probes cached 60 s). A 429 that retries counts as
  one logical request.
- `backend/main.py` — `GET /api/llm/health` (public like
  `/health`; no keys ever included).
- `src/tailproof/ai/tools.py` — `complete_with_tools` now
  takes a tool-call budget (`max_tool_calls`, default 6)
  instead of the fixed two-round cap; a round that would
  exceed the budget is skipped whole, so no tool call is ever
  left without its result. The Q&A budget (6) is clamped to
  the runtime's system ceiling (24).
- `backend/tools.py` — 8 tools (was 6): `get_risk_findings`
  and `analyse_volume_liquidity_relationship` added (both
  store-backed, read-only, deterministic; neither draws a
  risk conclusion or assesses a volume–liquidity relationship).
- `backend/assistant.py` — `risk` category added; the
  planner appends the relationship tool only when the tied
  categories include both volume-market and liquidity, so a
  volume question never leaks liquidity figures and vice
  versa.
- `src/tailproof/ai/uncertainty.py` / `planner.py` — `risk`
  gap and honesty-boundary topic added.
- Tests: `tests/unit/test_ai_llm_health.py`,
  `tests/backend/test_ai_stage2.py` (new);
  `tests/unit/test_ai_providers.py` (budget semantics),
  `tests/backend/test_assistant.py`,
  `tests/backend/test_ai_investigator.py`,
  `tests/backend/test_transcript.py` (updated tool lists).
