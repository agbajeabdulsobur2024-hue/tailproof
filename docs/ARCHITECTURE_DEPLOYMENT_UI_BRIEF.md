# TAILPROOF — FINAL ARCHITECTURE, DEPLOYMENT & UI/UX IMPLEMENTATION BRIEF

*Founder-authored brief, received 3 Dec 2026 ~08:56 WAT. Saved from the founder's message. This brief governs the product build from here. It does not change the frozen Signal A definition, the research decisions D-01–D-22, or the $0 budget. The first product milestone (token mint input → identity resolution → pool discovery → market data → on-chain evidence → investigation report) is in progress and is now the core of the P0 web application; this brief locks the stack, the interfaces and the deployment target around it.*

## 1. OBJECTIVE

Build Tailproof as a complete, AI-powered Solana token intelligence web application with a premium, fully responsive user experience.

The application must allow users to investigate Solana tokens, ask questions in natural language, receive evidence-backed explanations, explore underlying evidence and compare tokens.

The web application and Telegram interface must use one shared backend and intelligence engine.

This is a hackathon delivery with approximately 11 days remaining. Prioritise a working, demonstrable product over infrastructure complexity.

## 2. LOCKED TECHNOLOGY STACK

Use the following architecture unless inspection reveals a concrete compatibility problem. Report such problems before changing the proposed stack.

| Component | Technology |
|---|---|
| Frontend | Next.js |
| Language | TypeScript |
| Styling | Tailwind CSS |
| UI components | shadcn/ui |
| Backend | Python + FastAPI |
| Intelligence engine | Existing Tailproof Python modules |
| Deployment | Railway |
| Containerisation | Docker |
| Service orchestration | Railway services |
| Database | PostgreSQL |
| AI | One free LLM provider initially |
| Market data | CoinGecko API |
| Blockchain data | Solana RPC |
| Messaging | Telegram Bot API |

Railway is the primary hosting platform. Vercel is not our primary deployment target.

Use the user's existing Railway account if accessible. Do not create another account.

The Railway free trial credit is temporary. Monitor consumption and do not enable paid services, paid upgrades or automatic billing without explicit approval.

Budget: $0.

## 3. APPLICATION ARCHITECTURE

Build one shared intelligence system with multiple interfaces.

Conceptually:

USERS — Web application, Telegram, API (future external integrations) — all connect to:

INVESTIGATION API — Request validation; Investigation orchestration; Session and conversation context; Tool registration and execution; Response formatting.

AI CONVERSATIONAL LAYER — Understand natural-language questions; Resolve token references and conversational context; Determine which investigation tools are required; Call registered backend tools; Interpret structured findings; Explain evidence and uncertainty; Ask for missing information when necessary.

DETERMINISTIC INTELLIGENCE ENGINE — Token identity intelligence; Pool discovery and lifecycle; Market intelligence; Liquidity intelligence; Trading activity analysis; Available historical intelligence; Evidence-backed risk observations.

DATA AND EVIDENCE — CoinGecko; Solana RPC; Other already available public data sources where justified; PostgreSQL for appropriate persistence and caching.

The AI must not invent market facts, fabricate transaction references, independently manufacture risk scores or convert missing data into reassuring conclusions.

The deterministic engine remains the source of analytical truth. AI is the conversational investigation and explanation layer.

## 4. REUSE EXISTING TAILPROOF WORK

This is critical.

Do not create a fresh application that duplicates the existing Tailproof repository.

First inspect: existing repository structure; existing Python modules; current investigation implementation; existing CoinGecko integration; Solana RPC integration; existing evidence and classification models; existing tests; existing API or interface work; current deployment readiness.

Identify what can be reused directly and what genuinely needs implementation.

Preserve existing research decisions and evidence standards.

Do not import Scout code or modify Scout's production environment.

Do not weaken research validation requirements to make the demo appear more capable.

## 5. WEB APPLICATION

The web application is a P0 deliverable.

It must be a real, working application, not merely a landing page or static dashboard.

Core functionality:

1. Accept a Solana token mint address.
2. Investigate the token using the existing backend.
3. Resolve available token identity information.
4. Discover relevant pools.
5. Retrieve available CoinGecko market data.
6. Retrieve relevant on-chain evidence.
7. Run deterministic analysis.
8. Produce a structured investigation report.
9. Allow users to inspect evidence.
10. Allow users to ask natural-language follow-up questions about the investigation.

A user must be able to complete the core investigation experience from a mobile phone without needing a desktop computer.

## 6. PREMIUM UI/UX DIRECTION

Tailproof should feel like a professional digital asset intelligence workspace.

It must not resemble a generic crypto dashboard, trading signals website or generic AI chatbot.

Visual identity — use: deep charcoal or near-black background; graphite and dark neutral surfaces; restrained electric lime or emerald accent; white and soft-grey typography; subtle borders and dividers; carefully designed data visualisations; consistent spacing and typography; restrained animations and transitions.

Avoid: excessive neon; unnecessary gradients; cluttered dashboard cards; excessive glassmorphism; decorative charts without analytical purpose; generic AI interface patterns; unnecessary information density.

The premium quality should come from information hierarchy, clarity, evidence presentation and interaction design.

### Screen A: Home / Investigation Workspace

The initial screen should communicate Tailproof's purpose immediately.

Include: Tailproof branding; clear token investigation input; natural-language question entry; example investigation questions; recent investigations where available; navigation to investigation, comparison and history.

The primary action must be obvious: investigate a Solana token.

### Screen B: Token Investigation Report

This is the most important screen.

Display:

TOKEN OVERVIEW — Token name and symbol; mint address; network; available price and market information; available volume and liquidity information; data freshness.

INVESTIGATION SUMMARY — Concise explanation of what the available evidence establishes; important observations; important uncertainties.

IDENTITY INTELLIGENCE — Token identity findings; related token or copycat observations where evidence supports them; pool information.

MARKET INTELLIGENCE — Trading activity; volume observations; price behaviour; relevant comparisons where available.

LIQUIDITY INTELLIGENCE — Relevant pools; available liquidity evidence; observed liquidity changes; important limitations.

EVIDENCE EXPLORER — Transaction signatures; pool addresses; source references; relevant timestamps; direct links to appropriate Solana explorers.

Do not display fields as if their data exists when it does not.

### Screen C: AI Investigation Assistant

Integrate a genuine conversational AI experience into the investigation workspace.

The assistant should: understand natural-language questions; know which token is currently under investigation; retain follow-up context; invoke the appropriate backend tools; explain findings in plain language; distinguish established facts from interpretations; show supporting evidence.

Example interaction:

User: What's happening with this token?

Tailproof: The available data shows increased trading activity. I will examine the relevant pools and available liquidity evidence to establish what supports that activity.

User: Is the volume suspicious?

Tailproof: I can assess whether the observed activity is unusual against available historical data. Here is what the current evidence establishes, and what remains unknown.

User: Show me the evidence.

Tailproof: Display the relevant pools, transaction references and observations.

Do not implement a chatbot that merely sends prompts to an LLM without accessing Tailproof's actual intelligence tools.

### Screen D: Token Comparison

Allow users to compare two tokens.

Compare available: identity information; market activity; volume; pool structure; liquidity evidence; risk observations; data completeness.

Explain meaningful differences rather than merely displaying two sets of numbers.

This is a P1 target after the core investigation experience works.

### Screen E: Investigation History

Allow users to revisit previous investigations.

Retain appropriate: token and mint address; investigation timestamp; findings; evidence references; data freshness.

Clearly distinguish historical findings from current market conditions.

Advanced authentication and account features are not required for the initial hackathon demo.

## 7. FULLY RESPONSIVE DESIGN — NON-NEGOTIABLE

Do not design desktop first and squeeze the interface onto mobile afterwards.

Use a mobile-first responsive implementation.

The application must work properly at: mobile phone sizes; tablet sizes; laptop screens; large desktop screens.

DESKTOP: persistent or collapsible sidebar; main investigation workspace; AI assistant in a right-hand panel; expandable evidence sections; detailed charts and information tables.

TABLET: collapsible navigation; adaptive two-column layouts where space permits; collapsible AI assistant; responsive charts and tables.

MOBILE: compact navigation or bottom navigation; prominent investigation input; vertically stacked findings; dedicated full-screen AI conversation experience; responsive charts without page-level horizontal overflow; evidence references accessible without difficult navigation; tables converted to readable cards or intentionally horizontally scrollable components; touch-friendly controls and readable typography.

The mobile experience must retain the application's core capabilities.

A user must be able to: (1) enter a mint address; (2) run an investigation; (3) read findings; (4) ask follow-up questions; (5) inspect evidence; (6) compare tokens when implemented; (7) revisit investigation history.

Do not treat responsiveness as simply passing a CSS breakpoint test. Verify actual usability at representative viewport sizes.

## 8. AI PROVIDER

Use one free LLM provider initially.

Potential providers include Gemini, Groq or an eligible OpenRouter free model.

Before selecting one: check current free-tier availability and limits; check tool/function calling support; check applicable data handling and retention terms; avoid relying on an unverified model capability.

Create a provider abstraction so the model can be changed without rewriting the investigation engine.

No paid fallback. No billing activation. No exposed API keys. No unnecessary provider integrations.

## 9. TELEGRAM

Telegram is a genuine conversational interface, not merely an alert or notification channel.

It should allow users to: submit mint addresses; ask natural-language investigation questions; ask follow-up questions; request supporting evidence; compare tokens when comparison is implemented.

Telegram must call the same backend investigation API as the web application.

Do not duplicate intelligence logic inside the Telegram bot.

Telegram is a P1 target. Do not sacrifice the working web application or AI investigation experience to deliver it.

## 10. RAILWAY DEPLOYMENT

Deploy the application through Railway.

Use separate services where technically appropriate: (1) Frontend service; (2) Python backend service; (3) Telegram worker service; (4) PostgreSQL database, if Railway-hosted storage is selected.

Do not create unnecessary services merely for architectural appearance.

Use Dockerfiles or a Docker Compose-compatible deployment strategy where appropriate to the existing Railway configuration.

Requirements: environment-based configuration; secrets stored in Railway variables; no hardcoded credentials; health checks; structured application logs; appropriate request timeouts; error handling for external API failures; database persistence; caching where appropriate; usage monitoring; clear separation between development and production configuration.

Keep the deployment portable. Do not make the product dependent on Railway-specific application logic.

## 11. EVIDENCE AND TRUST REQUIREMENTS

Every important analytical finding must have an evidence basis.

Use the existing evidence classifications:

VERIFIED — Directly established by available evidence.

OBSERVED — Directly observed in available data.

INFERRED — Derived from observations and explicitly identified as an interpretation.

UNKNOWN — Cannot be established from the available evidence.

Additional requirements: never turn missing data into zero; never present stale data as current; never fabricate evidence links; never claim a risk signal is validated when it has not passed historical validation; never claim a token is safe simply because no suspicious activity was detected; make unavailable data and coverage limitations visible; keep evidence references connected to the findings they support.

## 12. 11-DAY DELIVERY PRIORITIES

P0 — MUST WORK:

1. Existing Tailproof investigation engine integrated into the application.
2. Working Next.js web application.
3. Working FastAPI backend.
4. Railway deployment.
5. Real Solana token investigation.
6. CoinGecko and on-chain evidence integration.
7. Deterministic investigation report.
8. Evidence explorer.
9. AI natural-language investigation.
10. Follow-up conversational context.
11. Fully responsive mobile experience.

P1 — TARGET:

1. Telegram conversational interface.
2. Two-token comparison.
3. Investigation history improvements.
4. Visual polish and demo preparation.

P2 — DEFER:

MCP; wallet integrations; Blinks; in-app swaps; subscription and payment systems; full monitoring infrastructure; full historical token population indexer; unvalidated predictive risk models; advanced user account systems.

If delivery time becomes constrained, reduce P1 and P2 scope first.

Never compromise the core investigation, AI experience, evidence integrity or responsive web application to chase secondary features.

## 13. DEMONSTRATION REQUIREMENTS

The final product must demonstrate actual functionality using real Solana token data.

Prepare reliable demonstration tokens in advance.

The demonstration should show: (1) user submits a mint address; (2) Tailproof resolves and investigates the token; (3) market and on-chain information is retrieved; (4) a structured investigation report is produced; (5) user asks a natural-language question; (6) AI invokes actual Tailproof backend tools; (7) Tailproof explains the findings; (8) user requests evidence; (9) supporting references are displayed; (10) demonstrate a follow-up question without repeating the mint address.

If Telegram is ready, demonstrate the same investigation through Telegram.

Do not pretend a cached or precomputed result is a live investigation. Clearly label cached data and its timestamp.

## 14. EXECUTION INSTRUCTIONS

Do not respond with another architecture proposal instead of building.

First inspect the existing repository and current implementation.

Then provide a short implementation assessment: what already exists; what can be reused; what is missing; any actual compatibility blockers; the deployment plan.

After that, begin implementation in priority order.

Work in small, verifiable stages.

Run relevant tests after changes.

Verify the frontend against the real backend, not only mocked responses.

Test representative mobile, tablet and desktop layouts.

Deploy to Railway and verify the public application if the existing account and trial are available.

Do not create new accounts, enable paid services, purchase infrastructure or incur charges without explicit approval.

Do not modify Scout or its production environment.

## DEFINITION OF DONE

Tailproof is ready for the hackathon demonstration when:

- A user can open the deployed web application.
- The application works on desktop and mobile.
- A real Solana mint can be investigated.
- CoinGecko and on-chain evidence are integrated.
- A structured report is generated.
- Findings have appropriate evidence classifications.
- Users can inspect supporting evidence.
- The AI assistant can answer natural-language questions using real backend tools.
- Follow-up questions preserve investigation context.
- The deployment is stable enough for a live demonstration.
- No unsupported predictive or safety claims are presented.

The objective is not to produce a collection of attractive screens.

The objective is to demonstrate Tailproof as a real, AI-powered Solana token investigator: one intelligence engine, multiple interfaces, and evidence behind its conclusions.
