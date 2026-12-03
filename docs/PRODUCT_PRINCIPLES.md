# Tailproof, Not a Hackathon Demo — Governing Principle

*Founder-authored, saved verbatim 3 Dec 2026. The standard every
implementation phase is held to. Where a decision trades the real
product against a more presentable demo, the real product wins.*

We are not changing the product we originally set out to build just
to have something attractive to present at the hackathon.

What we established for Tailproof is what we are building.

## The original vision remains the destination

Tailproof is to become:

An evidence-backed Solana token intelligence platform that helps
people and AI agents investigate tokens, understand market
behaviour, identify potential risks, and make sense of what is
happening through verifiable data.

That means:

- CoinGecko is central to the intelligence and market-data layer.
- Solana on-chain data provides evidence that market aggregators
  alone cannot.
- The intelligence engine investigates token identity, pools,
  liquidity, trading behaviour, historical activity and potential
  risks.
- Gemini and Groq power the conversational intelligence layer.
- The AI investigates, interprets evidence, answers questions and
  follows the investigation across conversations.
- Evidence is inspectable. The system distinguishes what is
  verified, observed, inferred and unknown.
- The same intelligence engine will eventually power the website,
  Telegram, API, MCP and integrations with other applications.

These aren't separate products. They are different ways of accessing
the same Tailproof intelligence.

## So what is the hackathon building?

The hackathon is where we establish the working foundation of that
product.

We should finish with a genuinely usable version of Tailproof that
demonstrates its central promise, not a prototype that only looks
convincing in a presentation.

Some capabilities may need further development, but they must remain
part of the architecture and roadmap. We must not quietly replace
them with simpler features or abandon them because of hackathon
deadlines.

## One principle I want us to preserve

We are building Tailproof, not building a hackathon demo that we
will later have to turn into Tailproof.

Every implementation decision should move toward the product we
originally defined.

The interface can improve. The architecture can evolve. Individual
capabilities can mature. But the identity, purpose and destination
of Tailproof must remain consistent.

That's the standard we should hold Muse and every implementation
phase to.

---

## Final clarification — milestone agreement, not the complete definition (founder, 3 Dec 2026)

This direction is approved.

One distinction remains explicit: the current milestone is the
first complete, usable expression of Tailproof, not a replacement
or reduced definition of the product we originally established.

What the founder particularly values in the direction as agreed:

1. The original vision is preserved. The team isn't turning
   Tailproof into a generic AI token scanner.
2. The limitations are acknowledged honestly. It won't pretend to
   detect coordinated trading or establish token authenticity when
   the evidence isn't sufficient.
3. There is a demonstrable destination. The five demonstrations
   give the team something concrete to deliver.

What must be protected from being lost:

1. **CoinGecko must remain central.** CoinGecko isn't just a data
   source mentioned in the documentation. Its data should
   meaningfully power token discovery, identity enrichment, market
   intelligence, pool discovery and historical analysis,
   complemented by Solana on-chain evidence.
2. **The AI must be an investigator, not a report summariser.** It
   must understand questions, decide what information is needed,
   invoke the appropriate tools, interpret the results and explain
   the evidence. That is a fundamental part of Tailproof's
   identity.
3. **The milestone must establish the actual product foundation.**
   Telegram, API and MCP may come later, but the shared
   intelligence engine must remain the foundation. We shouldn't
   build a web application that requires an entirely different
   backend to support those integrations.

Governing principles to preserve throughout implementation:

1. CoinGecko must remain central to the intelligence and
   market-data layer, complemented by Solana on-chain evidence.
2. The AI must function as an investigator: understand questions,
   select and execute relevant investigations, interpret results,
   and explain evidence. It must not simply summarise stored
   reports.
3. The deterministic intelligence engine must remain the shared
   foundation for the web application and future Telegram, API and
   MCP integrations.
4. Evidence provenance, freshness, confidence classifications and
   honest UNKNOWN states must remain fundamental.
5. No arbitrary risk scores, unsupported safety claims or
   fabricated detection capabilities.
6. Preserve the original product destination. Features deferred
   from this milestone remain part of the wider product direction
   where previously established; they are not silently discarded.

The immediate priority is delivering the complete working
investigation experience and passing the end-to-end acceptance
tests.

We should not call the milestone complete because the interface
looks good or the assistant responds. It is complete when the
underlying investigation, intelligence, AI interaction and evidence
experience actually work together.

Founder's verdict: You're aligned. Don't reopen product ideation or
keep changing direction now. The priority is execution and
verifying that what the team builds genuinely delivers the
Tailproof we set out to establish.
