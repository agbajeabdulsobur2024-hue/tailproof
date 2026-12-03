# TAILPROOF — POST-DEPLOYMENT PRODUCT COMPLETION DIRECTIVE

*Founder-authored directive, saved verbatim 3 Dec 2026. Governs the
phase after the first deployed vertical slice. Where it conflicts
with earlier plans, this directive governs.*

## Founder's assessment: where Tailproof actually stands

| Area | Current position |
|---|---|
| Backend investigation engine | First vertical slice working |
| Token identity | Working, but confidence can be limited |
| CoinGecko integration | Working; 4,918 calls used out of 500,000 |
| Solana evidence retrieval | Working for the tested investigation |
| Pool discovery | Working, but provider-bounded |
| Historical liquidity | Working for qualifying EXACT measurements |
| Market intelligence | Incomplete; the JOB test had a page-capped trade fetch |
| Evidence references | Working |
| PostgreSQL | Connected and confirmed |
| Railway deployment | Working |
| Frontend | Deployed, but visually unacceptable |
| Responsive experience | Structural work exists; real device testing outstanding |
| Conversational AI | Not demonstrated; currently appears to return stored report content |
| Gemini/Groq integration | Not live |
| Telegram | Not implemented |
| Public API/MCP | Not implemented |
| Historical intelligence | Not complete |
| Validated risk signals | None |

The JOB investigation is a successful first end-to-end test. It is
not proof that all of Tailproof's intelligence capabilities are
complete.

## What remains, in priority order

### 1. Premium frontend redesign — P0

This is not optional. The current interface should not be treated
as the finished design.

The design direction we previously agreed on:

Premium, dark intelligence workspace. Near-black and charcoal
surfaces. Restrained electric lime/emerald accents. Strong
typography and deliberate spacing. Clean, sophisticated data
presentation. No generic AI dashboard appearance. No excessive
glowing borders, gradients, or decorative cards.

The frontend needs to feel like a serious intelligence product,
not a basic admin template.

The experience should include:

A polished investigation workspace. A proper token investigation
input. A well-designed investigation overview. A clear identity and
confidence presentation. A market intelligence section with useful
visualisations. A pool explorer. Liquidity intelligence and
historical measurements. A transaction and evidence explorer. A
genuinely useful AI investigation assistant. Investigation history
and the ability to reopen previous investigations. A clear way to
start another investigation.

Desktop should feel like a professional research terminal. Mobile
should feel like a deliberately designed mobile application, not a
compressed desktop page.

### 2. Real AI conversational investigation — P0

This is one of the biggest unfinished parts.

The assistant must do more than quote the stored report.

It should:

Understand natural-language questions. Interpret the
investigation's existing evidence. Explain what the evidence means
and what it does not mean. Distinguish VERIFIED, OBSERVED, INFERRED
and UNKNOWN. Identify gaps and suggest specific next
investigations. Retrieve additional evidence through registered
backend tools. Answer follow-up questions without requiring the
user to repeat the mint address. Maintain conversation context.
Never invent evidence or produce unsupported risk conclusions.

Gemini is the agreed primary provider, with Groq as fallback. The
integration was deferred, so Muse must first inspect the existing
provider abstraction and connect it properly. Do not pretend the
current deterministic fallback is a working AI assistant.

### 3. Complete the investigation experience — P0/P1

The current JOB test exposed an important limitation: market data
retrieval was page-capped.

We need to improve the intelligence engine without weakening its
evidence standards.

Outstanding work includes:

More complete market activity retrieval. Explicit treatment of
partial and page-capped results. Better pool coverage and
discovery. Continued investigation of LaunchLab lineage. Clearer
pool lifecycle and migration intelligence. Better historical market
intelligence. Better liquidity coverage, without treating trading
volume as historical liquidity. Proper handling of unavailable,
stale, incomplete and failed retrievals.

CoinGecko must remain central to the product. It should contribute
to market data, pool discovery, trading activity, token discovery
and historical intelligence. Solana on-chain evidence should
complement it where necessary.

Do not change the frozen Signal A definition or claim that any
signal has been validated.

### 4. Make the intelligence understandable

The report should not just expose technical measurements.

It should help users understand:

What is verified about this token? What is happening in its market?
What is happening with its pools and liquidity? What unusual
activity has actually been observed? What remains unknown? What
evidence supports each statement? What should be investigated next?

Users should be able to move from a conclusion to the underlying
evidence.

### 5. Complete production verification

We have confirmed the web app communicates with the API and that
PostgreSQL is connected. But there are still acceptance tests
outstanding:

Investigation persistence after navigation and reload.
Conversation/session persistence. API restart and data persistence.
Evidence-file and accounting-ledger persistence on the Railway
volume. Real desktop and mobile viewport testing. Evidence-link
verification. Loading, empty, partial-data and error states. A
second real-token investigation.

### 6. Build the wider Tailproof product

These are part of the product destination, not all immediate P0
tasks.

| Capability | Purpose |
|---|---|
| Token comparison | Investigate and compare multiple tokens |
| Historical intelligence | Understand token and pool behaviour over time |
| Monitoring | Track changes in tokens and pools |
| Alerts | Notify users about meaningful developments |
| Telegram | Full conversational investigation interface |
| Public API | Allow external applications to use Tailproof |
| MCP | Allow AI agents to investigate through Tailproof |
| Wallet integrations | Bring intelligence into trading workflows |
| Solana-native integrations | Explore Blinks and other native interfaces |

All these interfaces must use the same underlying intelligence
engine. We should not build separate, inconsistent versions of
Tailproof for each platform.

---

## The directive (as sent to Muse)

### 1. Context

Tailproof has successfully reached its first deployed investigation
milestone.

The repository is deployed through Railway. The web frontend
communicates with the API, PostgreSQL is connected, CoinGecko
authentication works, and a real JOB token investigation has
completed successfully.

However, the current product is not complete.

The deployed frontend is visually unacceptable and does not meet
the intended premium product standard.

The Ask Assistant experience has also not demonstrated genuine
conversational intelligence. It has returned the stored
investigation report instead of interpreting the user's question.

We are not finished.

This directive defines the next phase of Tailproof.

### 2. Non-negotiable instruction: preserve existing work

Repository: "agbajeabdulsobur2024-hue/tailproof". Branch: "main".
Deployment: Railway.

Before making changes:

1. Inspect the current repository and deployment architecture.
2. Inspect the existing frontend, backend, intelligence engine, AI provider abstraction and database implementation.
3. Identify what is genuinely implemented, what is partially implemented, and what is only represented in the interface.
4. Preserve the existing working investigation pipeline.
5. Do not restart the project or replace working components without a demonstrated technical reason.
6. Do not duplicate existing functionality.
7. Do not weaken evidence classifications or historical measurement rules.

The JOB investigation is our first real end-to-end reference case.

Its important properties must remain intact:

- Identity confidence: MEDIUM.
- 17 pools discovered.
- Market retrieval: 999 trades, page-capped and therefore PARTIAL.
- Historical boundary liquidity: $131,859.82, classified EXACT under rules 2026-12-03.3.
- No validated Signal A outcome.
- No unsupported safety or risk conclusion.

Do not change these facts to make the interface look better.

### 3. P0 — Complete frontend redesign

The current frontend must undergo a substantial visual and UX
redesign.

Do not approach this as a minor styling task.

Design Tailproof as a premium Solana intelligence workspace.

Visual identity

- Near-black and deep charcoal foundation.
- Restrained electric lime/emerald accent colour.
- Sophisticated typography.
- Excellent spacing and alignment.
- Clear visual hierarchy.
- Refined data tables, charts and evidence presentation.
- Subtle interactions and transitions.
- Consistent component system.
- Professional, uncluttered presentation.

Avoid:

- Generic admin-dashboard templates.
- Excessive cards.
- Excessive neon effects.
- Decorative charts without useful data.
- Unnecessary gradients.
- Oversized empty sections.
- Dense technical text dumped onto the user.
- Repeated disclaimers that dominate the interface.

The design should communicate confidence, precision and analytical
depth.

Required application experience

Redesign the following:

A. Main workspace

- Clear Tailproof identity and navigation.
- Prominent token investigation input.
- Recent investigations.
- Useful overview of the user's investigation activity.
- Clear primary action to investigate a token.

B. Investigation workspace

- Strong token identity header.
- Mint address and confidence.
- Investigation timestamp and data freshness.
- Clear investigation summary.
- Market intelligence.
- Pool discovery and pool details.
- Liquidity intelligence.
- Historical measurements.
- Evidence explorer.
- Findings and unknowns.
- Next investigation opportunities.

C. AI investigation assistant

- A proper conversational interface.
- Natural-language question input.
- Conversation history.
- Contextual follow-up questions.
- Clear separation between assistant interpretation and source evidence.
- Ability to inspect the evidence supporting an answer.

D. Investigation history

- Browse previous investigations.
- Reopen an investigation.
- Preserve its report and evidence.
- Continue a conversation using the investigation context.

Responsive requirements

Desktop:

- Professional multi-panel intelligence workspace.
- Efficient use of available screen space.
- Readable data and evidence.

Tablet:

- Adaptive layout without broken panels or overcrowding.

Mobile:

- Deliberately designed mobile experience.
- No horizontal page overflow.
- Clear navigation.
- Stacked investigation sections.
- Accessible charts, tables and evidence.
- Assistant should open as a proper full-screen conversational experience where appropriate.
- Touch targets should be comfortably usable.

Do not merely shrink desktop components.

Use actual viewport testing, not only structural CSS checks.

### 4. P0 — Make Ask Assistant a real AI investigation interface

The existing Ask Assistant behaviour is insufficient.

It currently appears to return the stored report instead of
answering the user's actual question.

Investigate the complete request path:

- Frontend request.
- Backend endpoint.
- Session and investigation context.
- Provider selection.
- Tool execution.
- Response generation.
- Evidence references.

Determine precisely why the user's question is not being
interpreted.

Required behaviour

A user should be able to ask:

- What do we know about this token?
- What is happening with its liquidity?
- Which pools matter most?
- What evidence supports this observation?
- What remains unverified?
- What should we investigate next?
- Compare this token with another token.
- Explain this finding in plain English.

The assistant must:

1. Understand the question.
2. Retrieve the relevant investigation context.
3. Decide which additional backend tools are required.
4. Execute supported tools where appropriate.
5. Interpret the resulting evidence.
6. Produce a useful answer.
7. Reference supporting evidence.
8. Preserve conversational context for follow-up questions.

The assistant must distinguish VERIFIED, OBSERVED, INFERRED and
UNKNOWN.

It must not:

- Invent data.
- Turn missing data into zero.
- Present partial retrievals as complete.
- Present historical measurements as current.
- Claim a token is safe or unsafe without validated supporting methodology.
- Claim Signal A or other signals are validated when they are not.

Provider integration

The agreed direction remains:

- Gemini: primary.
- Groq: fallback.
- Deterministic fallback: available when AI providers are unavailable.

Inspect the existing provider abstraction and connect it correctly.

Do not build a second AI architecture unnecessarily.

Do not expose API keys in frontend code, commits, logs or responses.

Do not purchase subscriptions, activate billing or introduce paid
services without explicit founder approval.

### 5. P1 — Improve investigation intelligence

The first JOB investigation exposed limitations that need further
work.

Investigate and improve:

- Page-capped market retrieval.
- Market data completeness.
- Pool discovery coverage.
- Pool lifecycle and migration tracking.
- LaunchLab lineage investigation.
- Historical market intelligence.
- Liquidity measurement coverage.
- Evidence completeness and retrieval failure handling.

CoinGecko remains a foundational source, not a decorative price
provider.

It should contribute centrally to:

- Token discovery.
- Market data.
- Trading activity.
- Pool discovery.
- Historical intelligence.
- Market relationships.
- Investigation context.

Use Solana on-chain evidence to complement CoinGecko where
appropriate.

Do not infer historical liquidity from trading volume.

Do not weaken the current EXACT measurement requirements.

Do not alter the frozen Signal A definition or claim historical
validation without completing the required validation process.

### 6. P1 — Improve the investigation report

The report should be understandable to traders and investigators,
not only developers.

Organise information into a clear hierarchy:

1. Token identity.
2. Investigation summary.
3. Market activity.
4. Pool intelligence.
5. Liquidity intelligence.
6. Important observations.
7. Unknowns and limitations.
8. Supporting evidence.
9. Suggested next investigations.

Every important statement should be traceable to evidence.

The interface should communicate partial results and unknowns
clearly without making the entire report unreadable.

### 7. P1 — Production reliability and acceptance tests

Complete the outstanding production checks:

- Investigation persistence after reload.
- Conversation persistence.
- API restart persistence.
- Railway volume persistence.
- Evidence directory persistence.
- Accounting ledger persistence.
- Real mobile viewport verification.
- Real desktop viewport verification.
- Solscan evidence-link verification.
- Loading, empty, partial-data and error states.
- Second real-token investigation.

Do not treat a successful health endpoint as proof of full product
readiness.

### 8. Full product destination

Tailproof is not intended to remain a token lookup website.

It is an AI-powered Solana token intelligence and investigation
platform.

The same intelligence engine must eventually power:

- Web application.
- Conversational AI assistant.
- Telegram.
- Public API.
- MCP server.
- Wallet integrations.
- Trading application integrations.
- Solana-native interfaces, including exploration of Blinks.

Additional capabilities include:

- Token comparison.
- Historical intelligence.
- Monitoring.
- Alerts.
- Pool lifecycle intelligence.
- More advanced evidence-backed risk investigations.

These should be implemented progressively, not all at once.

Do not create separate intelligence engines for different
interfaces.

### 9. Architecture principles

Maintain the agreed architecture:

Data acquisition and provider adapters
→ Evidence storage
→ Deterministic intelligence engine
→ Investigation orchestration
→ AI conversational layer
→ Web, Telegram, API and MCP interfaces.

The deterministic engine remains the source of truth.

AI interprets and orchestrates; it does not manufacture evidence.

Keep the architecture practical. Do not introduce unnecessary
microservices or infrastructure.

### 10. Budget and operating constraints

Budget: $0.

- Use the existing Railway account and deployment.
- Use the existing GitHub repository.
- Use the existing CoinGecko Analyst API access.
- Do not introduce paid infrastructure.
- Do not purchase API credits.
- Do not activate billing or upgrades.
- Do not create additional accounts without approval.
- Do not introduce Vercel dependencies.
- Do not expose secrets.

### 11. Execution order

Work in this order:

Phase A — Audit and design

- Inspect the live application and current frontend implementation.
- Identify the exact design shortcomings.
- Produce a coherent redesign direction and component plan.
- Implement the premium frontend redesign.

Phase B — Conversational intelligence

- Trace the current Ask Assistant request path.
- Fix the question/context handling.
- Connect the existing provider abstraction.
- Implement genuine evidence-grounded answers and contextual follow-ups.

Phase C — Investigation improvements

- Address the market retrieval and coverage limitations.
- Improve investigation reporting and evidence presentation.
- Continue the outstanding pool and lineage work.

Phase D — Production acceptance

- Verify persistence, responsiveness, evidence links and real investigation workflows.

Phase E — Wider product

- Plan and progressively implement comparison, monitoring, Telegram, API and MCP.

Do not skip Phase A and go directly into adding more backend
features while the user-facing product remains visually
unacceptable.

### 12. Reporting requirements

Before implementation, provide a concise audit identifying:

- What is already working.
- What is incomplete.
- What is broken.
- What needs redesign.
- What can be reused.

Then execute the work in coherent, verifiable milestones.

For each milestone, report:

- Files changed.
- What changed.
- Tests run.
- Test results.
- Deployment status.
- Remaining limitations.

Do not declare Tailproof complete merely because the frontend
builds or the API responds.

The goal is a genuinely usable, premium, evidence-backed AI
investigation product.

Founder direction: We have completed the first deployed vertical
slice. Now build the actual Tailproof product.

## Founder's recommendation (3 Dec 2026)

I would make the next milestone the frontend redesign and the
conversational AI working together, rather than spending the next
several days adding more backend measurements while the product
still looks unfinished.

The interface is how people will experience the intelligence. And
the AI assistant is central to the product vision, not an optional
extra.

Muse should first audit the current frontend and then implement
the redesign in the existing repository. We should review the
actual deployed result before moving on to the next major feature.
