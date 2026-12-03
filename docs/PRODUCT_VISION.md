# The Finished Tailproof — Product Vision

*Founder-authored, saved verbatim 3 Dec 2026. The governing
destination for Tailproof. Where work gets confusing, the test is:
are we making Tailproof better at investigating Solana tokens and
explaining what the evidence actually tells us? If a task doesn't
move us toward that, it shouldn't distract us from the main
objective.*

At the end, we want to see a working, polished Solana intelligence
product that someone can use to investigate a token, ask questions
about it, understand the evidence, and make better-informed
decisions.

Not just a website. Not just a chatbot. Not just a token dashboard.

We want to be able to open Tailproof, paste a Solana token address,
and watch it investigate that token.

## What the finished Tailproof should look like

Imagine someone opens Tailproof and enters a token mint address.

### 1. A proper investigation workspace

The user sees a premium interface with:

- Token identity and verification status.
- Current market activity.
- Trading volume and transaction behaviour.
- Liquidity and pool information.
- Historical activity and changes.
- Important findings, warnings and unknowns.
- Links to the evidence behind those findings.

The interface should make complex information understandable
without overwhelming the user.

### 2. A real AI investigator

This is one of the most important things we want to demonstrate.

The user can ask:

- Is this the original token or a copycat?
- What's happening with this token?
- Is trading activity unusual?
- Is liquidity increasing or disappearing?
- Are there signs of coordinated trading?
- What changed recently?
- Compare these two tokens.
- What evidence supports your conclusion?

Tailproof investigates the question using its actual data and
backend tools.

Gemini interprets the question and explains the results. Groq
provides a fallback. The deterministic intelligence engine remains
available if both AI providers fail.

The AI must investigate, not simply repeat information already on
the screen.

### 3. Evidence-backed intelligence

This is what distinguishes Tailproof from an ordinary AI crypto
chatbot.

When Tailproof makes an observation, the user should be able to
inspect its supporting evidence.

For example:

| Finding | What the user should see |
|---|---|
| Trading activity is unusual | Relevant transaction and volume evidence |
| Liquidity has changed | Pool and liquidity measurements |
| Token identity is uncertain | Conflicting identity information |
| Historical behaviour is concerning | The actual historical measurements |
| Evidence is insufficient | A clear explanation of what is missing |

We must distinguish verified facts, observations, inferences and
unknowns.

Tailproof must never invent certainty or label a token safe simply
because it cannot find evidence of a problem.

### 4. A product people can actually use

At the end, we should also have:

- A deployed, publicly accessible web application.
- Investigation history.
- Persistent conversations.
- A functional AI assistant.
- Responsive desktop and mobile experiences.
- Token comparison.
- A backend API that other applications can use.
- An architecture that can support Telegram and MCP integrations.

Some integrations may be subsequent milestones, but the underlying
architecture should support the wider vision.

## What makes this substantial enough for a hackathon?

I would want us to demonstrate five things:

| What we demonstrate | What it proves |
|---|---|
| Investigate a Solana token | We have a functioning intelligence engine. |
| Discover and analyse its pools and market activity | We are doing more than fetching token prices. |
| Ask the AI questions about the investigation | We have genuine AI-powered interaction. |
| Open the evidence behind an answer | Our intelligence is traceable and verifiable. |
| Investigate another token and compare findings | The product has practical use beyond a single demo. |

The strongest demonstration would be a complete investigation,
from entering a token address to asking follow-up questions and
inspecting the evidence.

## The final experience we are aiming for

Think of a serious market intelligence workspace, not a generic
crypto dashboard.

The user should leave thinking:

> I can bring any Solana token here, investigate what is happening,
> ask questions, and examine the evidence myself.

That is the product.

## How we will know we are finished

I want us to have one final end-to-end demonstration that passes
these checks:

1. Enter a real Solana token.
2. Tailproof successfully retrieves and analyses available data.
3. The investigation produces meaningful findings and evidence
   references.
4. Ask the assistant a question that requires investigating the
   report.
5. Ask a follow-up question that relies on conversation context.
6. Verify that answers are relevant and evidence-backed.
7. Reload the page and confirm the investigation and conversation
   persist.
8. Test the experience on mobile and desktop.
9. Demonstrate graceful behaviour when an AI provider or data
   source is unavailable.

No fake data presented as live intelligence. No mock AI responses
presented as real Gemini. No unverified risk scores.

One important distinction: We are not trying to finish every
possible feature before the hackathon. We are trying to deliver one
complete, convincing product experience, supported by a solid
architecture that can grow.

And that is what I want us to keep coming back to whenever the work
gets confusing:

Are we making Tailproof better at investigating Solana tokens and
explaining what the evidence actually tells us?

If a task doesn't move us toward that, it shouldn't distract us
from the main objective.
