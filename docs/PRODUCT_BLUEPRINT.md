# TAILPROOF — COMPLETE PRODUCT BLUEPRINT, SYSTEM ARCHITECTURE AND IMPLEMENTATION DIRECTION

*Founder-authored product vision, received 3 Dec 2026 ~08:43 WAT. Saved verbatim from the founder's message, except that a duplicated paste fragment in §11 (the Telegram examples repeated mid-sentence inside the MCP section) was removed; the removal is noted here, not silently made. This document is the authoritative product vision. It does not change the frozen Signal A definition, the research decisions D-01–D-22, or the $0 budget. The first implementation milestone (token mint input → identity resolution → pool discovery → market data → on-chain evidence → investigation report) is already authorised and in progress; this blueprint explains what that milestone must contribute to, not a restart of it.*

## Document purpose

Establish the complete product vision, functionality, architecture, user experience, intelligence methodology, AI architecture, interfaces, and development direction for Tailproof.

Important context: The initial implementation instruction has already been issued. Work has started from the first product milestone:

Token mint input → Identity resolution → Pool discovery → Market data → On-chain evidence → Investigation report.

DO NOT discard, restart, replace or unnecessarily delay that implementation.

This document explains what we are ultimately building, how all the components fit together, and how the initial implementation must contribute to the complete product.

Do not interpret the first milestone as the entire product.

---

# PART I — UNDERSTANDING THE PRODUCT

## 1. What is Tailproof?

Tailproof is an evidence-backed intelligence platform for Solana tokens, built for traders, developers and AI agents.

Its purpose is to help people understand what is happening with a token, investigate the evidence behind its market behaviour, identify potential risks and make better-informed decisions.

Tailproof combines:

- Market data.
- On-chain data.
- Token identity intelligence.
- Pool and liquidity intelligence.
- Trading activity analysis.
- Historical behavioural analysis.
- Risk detection.
- Artificial intelligence.
- Natural-language interaction.

The important distinction:

Tailproof is not another token tracker.

It is not simply a dashboard showing price, volume, liquidity and market capitalisation.

It is not just a Telegram trading bot.

It is not an AI chatbot that answers questions by generating plausible-sounding explanations.

It is an intelligence system that collects evidence, analyses relationships between observations, identifies meaningful patterns and communicates its findings in language people can understand.

The intelligence engine is the product's foundation. AI makes that intelligence accessible and easier to use.

## 2. The problem Tailproof solves

Solana traders encounter a large number of newly launched tokens and rapidly changing market conditions.

They often have to investigate several different sources to understand a single token.

For example:

- A token's name and symbol may not establish its identity.
- Several pools may exist for the same token.
- Trading volume may look impressive without sufficient supporting liquidity.
- Liquidity may have changed without the trader understanding why.
- A token may migrate between pools or trading environments.
- Trading activity may be unusual relative to the token's liquidity.
- A token may exhibit suspicious behavioural patterns.
- Market data providers may disagree.
- Important historical information may be missing.
- Traders may see data without understanding what it means.

Tailproof should connect these fragmented observations.

Instead of requiring users to investigate multiple platforms independently, Tailproof should provide a coherent investigation supported by evidence.

## 3. Who is Tailproof for?

There are four primary user groups.

A. Traders

People who trade Solana tokens and need to understand market conditions before making decisions.

They want to ask questions, investigate tokens, identify unusual behaviour, examine liquidity and understand potential risks.

B. Advanced traders and researchers

Users who need deeper investigations, historical comparisons, transaction-level evidence and more sophisticated behavioural analysis.

C. Developers and applications

Wallets, trading platforms, token discovery applications and other Solana products that need reliable token intelligence.

D. AI agents

AI agents that need structured, independently verifiable Solana token intelligence rather than relying on unverified model-generated answers.

Tailproof should eventually serve all four groups through one intelligence platform.

---

# PART II — THE COMPLETE PRODUCT EXPERIENCE

## 4. What should a user actually be able to do?

Imagine someone opens Tailproof.

They should be able to interact with it in several ways.

### Experience A: Direct token investigation

The user submits a mint address.

Tailproof investigates the token and returns:

TOKEN IDENTITY

- Token name and symbol.
- Mint address.
- Available metadata.
- Identity verification findings.
- Possible conflicts or copycat indicators.

POOL INTELLIGENCE

- Associated pools.
- DEX/program information.
- Quote assets.
- Pool creation information.
- Pool relationships and migrations.
- Available liquidity information.

MARKET INTELLIGENCE

- Price.
- Trading volume.
- Market activity.
- Available buy/sell observations.
- Price and volume changes.
- Relevant market developments.

LIQUIDITY INTELLIGENCE

- Current liquidity observations.
- Liquidity distribution.
- Historical liquidity changes where measurable.
- Deposits and withdrawals.
- Liquidity removal evidence.
- Measurement quality and confidence.

BEHAVIOURAL INTELLIGENCE

- Unusual trading activity.
- Volume relative to liquidity.
- Observable concentration patterns.
- Abnormal market behaviour.
- Relevant transaction patterns.

RISK INTELLIGENCE

- Potential risk indicators.
- Evidence supporting each indicator.
- Severity where a defensible methodology exists.
- Confidence and limitations.
- Unknowns requiring further investigation.

OVERALL INVESTIGATION

- What is happening?
- What matters?
- What evidence supports the findings?
- What cannot yet be established?

The report should be understandable without requiring the user to interpret raw blockchain data.

However, users must be able to inspect the underlying evidence.

### Experience B: Ask Tailproof questions

A user should not need to know which endpoint or investigation module to open.

They should simply ask:

- Investigate this token.
- Is this the original token?
- Why is volume increasing?
- Is liquidity decreasing?
- Has liquidity been removed?
- What happened to this pool?
- Is the volume unusually high relative to liquidity?
- Are there unusual trading patterns?
- What are the strongest risk indicators?
- Compare this token with another one.
- Explain what happened during the last 24 hours.
- What should I be watching?
- What evidence would change your assessment?

Tailproof understands the question, determines what information is needed, performs the investigation and responds with evidence.

### Experience C: Follow-up conversations

Tailproof must understand conversational context.

Example:

User: Investigate this token: [mint A]

Tailproof: Returns an investigation.

User: What is happening with its liquidity?

Tailproof: Understands that "its" refers to mint A and investigates the liquidity evidence.

User: Has anyone removed liquidity recently?

Tailproof: Examines the relevant pool transactions and available LP evidence.

User: Compare it with this other token: [mint B]

Tailproof: Investigates mint B and compares both tokens using comparable evidence.

User: Which one has the stronger liquidity position?

Tailproof: Compares available liquidity observations, measurement quality and relevant market activity.

The AI should not require users to repeat information already established in the conversation.

### Experience D: Comparative intelligence

Users should eventually be able to compare:

- Two or more tokens.
- Liquidity conditions.
- Trading activity.
- Pool structures.
- Historical behaviour.
- Risk indicators.
- Evidence quality.

Comparisons must use compatible measurements and disclose when the underlying data differs.

### Experience E: Continuous monitoring

A later product capability should allow users to monitor tokens and receive meaningful updates.

Examples:

- A significant liquidity withdrawal was observed.
- Trading activity changed substantially.
- A new associated pool was discovered.
- A token's market behaviour crossed a validated threshold.
- A previously observed risk condition changed.

These should be evidence-based notifications, not generic alerts generated by an LLM.

Monitoring should eventually be available through the web application and Telegram.

---

# PART III — THE INTELLIGENCE ENGINE

## 5. The intelligence engine is the central product

This is the most important architectural decision.

Tailproof must have ONE shared intelligence engine.

The website, Telegram bot, API, MCP and future integrations must all use this same engine.

Do not build independent intelligence logic for each interface.

The intelligence engine should contain modular capabilities.

### Module 1: Token identity intelligence

Responsibilities:

- Resolve mint addresses.
- Retrieve token metadata.
- Identify relevant token accounts and authorities where supported.
- Examine metadata consistency.
- Identify possible duplicate or copycat tokens.
- Identify conflicting identity information.
- Preserve the distinction between verified identity and inferred identity.

A matching name or symbol is not proof that two tokens are the same.

### Module 2: Pool discovery intelligence

Responsibilities:

- Discover pools associated with a mint.
- Identify DEX and program.
- Identify quote assets.
- Identify pool creation.
- Track pool relationships.
- Identify migrations.
- Distinguish active and inactive pools where evidence permits.
- Identify incomplete discovery.

Pool discovery must be designed to support additional Solana programs over time.

Existing Route C measurement restrictions must still be respected.

### Module 3: Market intelligence

Responsibilities:

- Price and price changes.
- Trading volume.
- Historical trading activity.
- Transaction counts.
- Available buy/sell information.
- Market activity changes.
- Comparisons between time windows.

CoinGecko should be a central source.

Its API should be integrated through a dedicated provider adapter, not scattered throughout business logic.

### Module 4: Liquidity intelligence

Responsibilities:

- Current pool liquidity.
- Historical liquidity observations.
- Liquidity distribution.
- LP deposits.
- LP withdrawals.
- Liquidity removal.
- Liquidity additions.
- Pool reserve changes.
- Liquidity measurement quality.

Use independent on-chain evidence wherever necessary.

Do not assume that a market-data provider's reserve figure is correct.

Preserve the current Route C methodology, D-19 scope, D-20/D-21 rules and measurement provenance.

### Module 5: Trading behaviour intelligence

This module examines how tokens are actually being traded.

Potential analyses:

- Abnormal trading volume.
- Volume relative to liquidity.
- Changes in transaction activity.
- Buy/sell imbalances where supported.
- Trading concentration.
- Repeated behavioural patterns.
- Unusual activity around liquidity events.
- Differences between current and historical behaviour.

Do not implement unsupported indicators merely because they sound useful.

Every indicator needs a precise definition, appropriate data and tests.

### Module 6: Historical intelligence

This module compares current observations with historical token behaviour.

Potential applications:

- Compare a launch with similar historical launches.
- Identify unusual early trading activity.
- Compare liquidity development.
- Identify abnormal volume/liquidity relationships.
- Examine historical outcomes associated with observed conditions.

This module depends on a defensible historical population and validation.

The Feb–Sep population frame is still unresolved.

Do not pretend the existing sample represents the full Solana token population.

### Module 7: Risk intelligence

This module turns validated observations into defensible risk findings.

Examples of potential categories:

- Identity risk.
- Liquidity risk.
- Trading activity risk.
- Pool structure risk.
- Behavioural risk.
- Historical risk.

Each finding should contain:

- Finding identifier.
- What was observed.
- Supporting evidence.
- Methodology.
- Time of observation.
- Severity, if validated.
- Confidence, if defensible.
- Limitations.
- Conditions that could invalidate the finding.

Do not produce an unexplained universal safety score.

Do not describe a token as safe simply because no risk indicator was detected.

Absence of evidence is not evidence of safety.

Signal A remains INCONCLUSIVE. Its frozen definition, threshold, historical methodology and admission requirements must remain unchanged.

---

# PART IV — THE AI SYSTEM

## 6. AI is a core part of Tailproof

We want Tailproof to be genuinely conversational.

We should use an LLM API to improve natural-language understanding, question interpretation, investigation planning and explanations.

However, AI is not the source of market truth.

The deterministic intelligence engine is responsible for obtaining and analysing evidence.

The AI layer makes the intelligence easier to access and understand.

The AI system has six responsibilities.

### A. Natural-language understanding

Understand what the user is asking, even when the question is informal.

Examples:

"What's going on with this coin?"

"Why is everyone buying this?"

"Is the liquidity disappearing?"

"Does this volume make sense?"

"Can you check if this token is a copy?"

"Which one looks better between these two?"

The AI should map the user's actual intent to available Tailproof capabilities.

### B. Investigation planning

Determine which capabilities need to be called.

For example:

Question: Is this volume unusually high relative to liquidity?

The AI identifies the required information:

1. Token identity.
2. Relevant pool discovery.
3. Trading volume for a defined window.
4. Liquidity observations for a compatible reference time.
5. Measurement quality.
6. Historical comparison if a validated comparison population exists.

It then requests those capabilities from the backend.

It must not answer using unsupported assumptions.

### C. Tool calling

The LLM should call registered Tailproof tools.

Proposed capabilities:

- resolve_token_identity
- discover_token_pools
- get_market_overview
- get_trading_activity
- get_liquidity_observations
- inspect_pool_lifecycle
- inspect_liquidity_events
- inspect_transaction
- analyse_volume_liquidity_relationship
- compare_tokens
- retrieve_historical_comparison
- get_risk_findings
- generate_investigation_report

These are logical capabilities. Adapt their actual names to the repository.

Tool calls must be validated and executed by the backend.

The model must never have unrestricted access to shell commands, arbitrary database queries or unrestricted RPC execution.

### D. Evidence interpretation

The AI receives structured outputs.

It explains what the findings mean in plain language.

Example:

A user asks why volume is high.

Tailproof might discover:

- Trading volume increased substantially.
- Available liquidity did not increase proportionally.
- The volume/liquidity relationship is elevated.
- Historical comparison is unavailable.

The response should explain the observations and their limitations.

It must not automatically call the activity manipulation or predict a price collapse.

### E. Conversational memory

Remember relevant context within a conversation.

The system should preserve:

- Current token.
- Relevant pools.
- Investigation findings.
- Previous questions.
- Relevant evidence.
- User's current investigative focus.

Use bounded context and stored investigation records rather than endlessly resending entire conversations to the model.

### F. Response generation

Produce responses that are:

- Clear.
- Concise.
- Contextual.
- Evidence-grounded.
- Understandable.
- Honest about uncertainty.

Avoid generic AI filler and excessive technical terminology.

Give users additional detail when they request it.

---

# PART V — FREE AI AND PROVIDER STRATEGY

## 7. LLM provider architecture

We have a $0 budget.

Investigate available free API options.

Potential candidates include:

- Google Gemini API.
- Groq.
- OpenRouter free models.
- Other legitimate providers offering usable free developer access.

Do not assume every free model has the same capabilities or usage rights.

Evaluate:

- Free request limits.
- Context window.
- Tool/function calling.
- Structured outputs.
- Response speed.
- Reliability.
- Data retention and training policies.
- Commercial usage restrictions.
- Whether an API key can be obtained without payment.

Start with one suitable provider.

Build a provider-independent abstraction so we can switch models without rebuilding the AI layer.

The system should support:

- Primary provider.
- Optional secondary provider.
- Provider health checks.
- Usage tracking.
- Rate-limit handling.
- Graceful failure.
- Deterministic fallback.

No paid fallback.

Never activate billing or incur charges.

If an LLM is unavailable, the deterministic investigation engine must still return its report.

Do not send private user data to a provider without considering its data policies.

---

# PART VI — ALL USER INTERFACES

## 8. Web application

The web application is the primary visual workspace.

It should contain several connected experiences.

A. Home / investigation entry

A user can:

- Submit a token mint.
- Ask a question.
- Start an investigation.
- Continue a previous investigation.

B. Conversational workspace

A chat-style interface where users ask questions and receive intelligent responses.

The interface should support:

- Token references.
- Follow-up questions.
- Evidence links.
- Investigation progress.
- Structured findings.
- Expandable technical details.

C. Token investigation page

A structured view of:

- Identity.
- Pools.
- Market activity.
- Liquidity.
- Behaviour.
- Risk findings.
- Evidence.

D. Comparison workspace

Compare tokens and investigate differences.

E. Investigation history

Allow users to revisit previous investigations and continue conversations.

F. Monitoring workspace

A future capability for tracked tokens and meaningful evidence-based alerts.

The web application should not become a collection of disconnected dashboards.

It should connect visual exploration with conversational investigation.

## 9. Telegram — a real conversational interface

Telegram is an important part of the product.

We are not using it only for announcements, notifications or marketing.

Users must be able to converse with Tailproof through Telegram.

Examples:

"Investigate this token."

"What's happening with its liquidity?"

"Why did volume increase?"

"Check if there was a liquidity withdrawal."

"Compare this token with the one I sent earlier."

"Explain the strongest risks in simple terms."

Telegram must support:

- Natural-language questions.
- Mint addresses.
- Contextual follow-ups.
- Token investigations.
- Evidence links.
- Comparisons.
- Investigation summaries.
- Monitoring notifications.

Use the official Telegram Bot API.

The Telegram adapter must call the same backend services as the web application.

A Telegram conversation should have its own session context and must not leak private investigations between users.

For groups, define clear privacy behaviour and avoid exposing a user's private conversation context.

Telegram must not become a second intelligence engine.

## 10. Public API

Tailproof should expose its intelligence to external developers.

The API should eventually support:

- Token investigation.
- Identity resolution.
- Pool discovery.
- Market overview.
- Trading activity.
- Liquidity observations.
- Behavioural analysis.
- Risk findings.
- Token comparison.
- Evidence retrieval.

Return structured, machine-readable responses.

Include source references, timestamps, data quality and limitations.

The API should not require an LLM to return factual intelligence.

An application should be able to request deterministic findings directly.

## 11. MCP and AI agents

MCP is a natural extension of Tailproof.

External AI agents should be able to use Tailproof as an intelligence provider.

For example:

An agent receives a user's question about a Solana token.

It calls Tailproof.

Tailproof investigates the token and returns structured findings.

The agent uses those findings to answer the user.

MCP tools should map to the same intelligence capabilities used by the web application and Telegram.

Do not create duplicate analysis logic.

## 12. Future ecosystem integrations

Evaluate future integrations with:

Solana wallets.

Trading applications.

Token discovery platforms.

AI agent frameworks.

Telegram.

MCP-compatible applications.

Solana-native interfaces such as Blinks.

These are extensions of the same intelligence platform.

They should be introduced when they create real value and the underlying capabilities are sufficiently reliable.

---

# PART VII — DATA AND EVIDENCE ARCHITECTURE

## 13. Evidence is Tailproof's foundation

Every important finding must have a traceable source.

A standard evidence record should preserve, as appropriate:

Evidence ID.

Token mint.

Pool address.

Source provider.

Source record or transaction.

Observation timestamp.

Retrieval timestamp.

Relevant block or slot.

Raw or reproducible source reference.

Measurement method.

Classification.

Confidence or quality information.

Known limitations.

The precise schema should follow the existing repository conventions.

Use a consistent evidence model across the platform.

Required evidence classifications:

VERIFIED — Directly supported by evidence and a valid measurement method.

OBSERVED — Present in the available data but not sufficient to establish a stronger conclusion.

INFERRED — A reasoned interpretation with supporting evidence and explicit limitations.

UNKNOWN — Insufficient information to establish the answer.

These classifications must be used consistently.

Do not let the LLM change an UNKNOWN finding into VERIFIED.

Do not let presentation logic hide measurement limitations.

## 14. Provider architecture

Build replaceable adapters for data sources.

Initial central sources:

CoinGecko Analyst API.

Solana RPC.

Investigate additional free providers only where they fill a real gap.

Potential sources may include public Solana data infrastructure, indexers and DEX-specific endpoints.

Every new source must be evaluated for:

Availability.

Free-tier restrictions.

Historical coverage.

Rate limits.

Reliability.

Data quality.

Commercial restrictions.

Do not create a dependency on a paid provider.

Do not assume data from two providers is equivalent merely because both return a field called liquidity or volume.

## 15. Data quality and reconciliation

Different providers may disagree.

Tailproof should not silently select whichever value looks convenient.

It should:

Preserve source values.

Record observation times.

Identify differences.

Apply documented reconciliation rules.

Explain unresolved discrepancies.

For example, a CoinGecko reserve estimate should not override a verified on-chain measurement without justification.

Historical observations must retain their actual measurement times.

Stale information must not be presented as current.

---

# PART VIII — PRODUCT OUTPUTS

## 16. Investigation reports

Tailproof should produce two compatible output formats.

Human-readable: Understandable explanations with concise findings and expandable evidence.

Machine-readable: Structured results suitable for APIs and agents.

Both should represent the same underlying findings.

A typical investigation should include:

Subject.

Identity findings.

Pool findings.

Market observations.

Liquidity observations.

Behavioural findings.

Risk findings.

Overall assessment.

Unknowns.

Evidence references.

Not every section must be populated.

If the evidence is unavailable, explain that.

## 17. Monitoring and alerts

Eventually, Tailproof should allow users to monitor selected tokens.

Alerts should be triggered by deterministic conditions or validated intelligence.

Examples:

A verified liquidity withdrawal.

Significant liquidity deterioration.

An unusual volume/liquidity relationship.

A new pool or migration.

A validated behavioural warning.

Notifications should communicate:

What happened.

Why it matters.

What evidence supports it.

What the user may want to investigate next.

The AI can explain the alert, but must not invent the triggering event.

---

# PART IX — BUSINESS AND PRODUCT DIRECTION

## 18. Long-term commercial direction

Tailproof is intended to become a useful intelligence service, not merely a free demonstration.

Potential future customer segments:

Individual traders.

Advanced traders.

Trading communities.

AI agent developers.

Wallet providers.

Trading platforms.

Token discovery applications.

Potential monetisation models:

Free basic investigations.

Paid advanced intelligence.

API usage-based pricing.

Agent/API access.

Business or application integrations.

Do not build payment infrastructure now.

First establish that Tailproof produces useful, trusted intelligence.

Do not assume users will pay until that demand has been tested.

The product should be architected so commercial access can be introduced later without rewriting the intelligence engine.

---

# PART X — IMPLEMENTATION ROADMAP

## 19. What we are building now

The initial milestone already authorised remains the priority.

Build the first complete investigation workflow:

Mint address → Identity → Pools → CoinGecko → On-chain evidence → Deterministic analysis → Investigation report.

This is not the final product.

It is the first working expression of the intelligence engine.

Do not stop this work to build every interface simultaneously.

However, make the architectural decisions necessary to support the complete platform.

## 20. Development stages

Stage 1 — Core intelligence foundation

Deliver:

Token identity.

Pool discovery.

CoinGecko integration.

On-chain evidence.

Data normalisation.

Deterministic investigation.

Evidence-backed reports.

Working web experience.

Stage 2 — AI intelligence layer

Deliver:

Free LLM provider evaluation.

Provider abstraction.

Natural-language understanding.

Intent detection.

Investigation planning.

Tool calling.

Evidence-grounded explanations.

Conversation context.

Deterministic fallback.

Stage 3 — Conversational web application

Deliver:

Chat interface.

Follow-up questions.

Token context.

Investigation history.

Evidence exploration.

Token comparison.

Stage 4 — Telegram

Deliver:

Telegram bot.

User sessions.

Natural-language conversations.

Token investigation.

Follow-up context.

Evidence links.

Monitoring notifications.

Stage 5 — Expanded intelligence

Develop:

Deeper liquidity intelligence.

Trading behaviour analysis.

Pool lifecycle analysis.

Historical comparisons.

Validated risk findings.

This stage depends on the availability and validation of the required data.

Stage 6 — API and MCP

Expose the intelligence engine to external applications and AI agents.

Stage 7 — Ecosystem and commercial expansion

Evaluate wallets, trading applications, integrations, subscriptions and usage-based access.

These stages are a delivery sequence, not a restriction on parallel work. Independent components can progress together.

---

# PART XI — NON-NEGOTIABLE RESEARCH AND BUDGET BOUNDARIES

## 21. Preserve the existing research decisions

The following remain authoritative:

Signal A definition.

R = trailing-24h volume / liquidity at creation +24h.

Flag threshold R > 50.

Severe liquidity deterioration within seven days as the primary outcome.

Chronological train/validation/test methodology.

Frozen thresholds.

D-19 supported program scope.

D-20 classification reconciliation.

D-21 conservative eligibility rules.

D-22 synthesis.

No current measurement may be silently promoted to EXACT.

No Signal A risk warning may be advertised as validated.

The historical population frame remains unresolved.

Do not start the Feb–Sep indexer.

Do not run the Signal A backtest with inadmissible measurements.

The research track and product track must progress independently where possible.

## 22. Budget

Our budget is $0.

Do not:

Purchase API access.

Upgrade subscriptions.

Activate paid billing.

Create paid infrastructure.

Purchase datasets.

Introduce services that automatically incur charges.

Use existing credentials and free services.

Track API consumption.

Do not create new external accounts without explicit approval.

---

# PART XII — TECHNICAL AND ARCHITECTURAL REQUIREMENTS

## 23. One shared backend

The desired architecture is:

DATA PROVIDERS → DATA ACQUISITION AND NORMALISATION → EVIDENCE AND STORAGE LAYER → DETERMINISTIC INTELLIGENCE ENGINE → RISK AND BEHAVIOURAL ANALYSIS / INVESTIGATION ORCHESTRATION → AI CONVERSATIONAL LAYER → WEB / TELEGRAM / API/MCP → EXTERNAL AGENTS AND APPLICATIONS

This is a conceptual architecture. Adapt it to the existing repository and avoid unnecessary infrastructure.

Important distinctions:

Deterministic intelligence must work without an LLM.

The AI layer must use registered capabilities.

The interfaces must share backend services.

Evidence must remain accessible independently of AI-generated explanations.

Provider integrations must be replaceable.

New intelligence modules must be extensible.

User conversations must be isolated appropriately.

API credentials must never reach client-side code.

## 24. Engineering quality

Require:

Modular code.

Clear service boundaries.

Reusable provider adapters.

Typed data contracts where appropriate.

Structured errors.

Testable business logic.

Evidence provenance.

Explicit timestamps.

Secure credential handling.

Rate-limit management.

Caching with freshness controls.

Observability.

Clear documentation.

Do not overengineer the first milestone.

Do not create microservices merely to make the architecture look sophisticated.

Use the simplest architecture that can grow into the intended platform.

---

# PART XIII — WHAT I EXPECT FROM MUSE

## 25. Understand the complete picture before proceeding

Map the current repository against this blueprint.

Identify:

What already exists.

What the first milestone is currently implementing.

What architectural foundations already support the full vision.

What needs to be added now.

What can be deferred safely.

What depends on research validation.

What depends on external credentials.

What can be achieved using existing free services.

Do not respond with another generic architecture proposal.

Relate the blueprint to the actual codebase.

Do not discard working implementation.

## 26. Continue the implementation already authorised

The first milestone must continue.

We want an actual working token investigation, not another collection of planning documents.

While implementing it, make sure the investigation services are reusable by future AI, Telegram, API and MCP interfaces.

Do not build separate business logic for each future interface.

If a useful architectural change is necessary, explain it and implement it in a controlled way.

Do not introduce unnecessary abstractions that delay the first working product.

## 27. Delivery expectations

At the appropriate milestones, demonstrate:

A real token investigation.

Real CoinGecko data retrieval.

Available on-chain evidence.

A structured investigation report.

Evidence references.

Honest treatment of missing information.

Natural-language interaction when implemented.

Follow-up conversation context when implemented.

Telegram interaction when configured and implemented.

Consistent findings across interfaces.

Report what works, what is incomplete, what is simulated and what remains dependent on external access.

Never claim that an integration works merely because its adapter or configuration file exists.

---

# FINAL PRODUCT DEFINITION

Tailproof is an intelligent Solana token investigation and market intelligence platform.

A user should be able to interact with it naturally through a website or Telegram, submit a token, ask questions, investigate market behaviour, understand liquidity, examine on-chain activity, compare tokens and receive evidence-backed intelligence.

Developers and AI agents should eventually access those same capabilities through APIs and MCP.

Behind every interface is one intelligence engine that connects CoinGecko market data, Solana on-chain evidence, deterministic analysis, historical research and validated risk methodologies.

AI makes the system conversational and accessible.

Evidence makes it trustworthy.

The intelligence engine makes it useful.

We are building an intelligent market investigator for the Solana ecosystem, not a token dashboard with a chatbot attached.

That is the product. The first token-investigation workflow is where we begin.
