# Master Capability Framework — Founder Brief

*Founder-authored, saved verbatim 3 Dec 2026. SUPERSEDED IN
APPROACH by `docs/CAPABILITY_BASELINE_INSTRUCTION.md` (founder,
3 Dec 2026): do not invent a new framework from general knowledge.
Return to the original specifications — prebuild tasks, capability
definitions, technical investigations and Signals audits — which
remain the source of truth. The deliverable is
`docs/PRODUCT_CAPABILITY_BASELINE.md`, reconciling
`docs/PRODUCT_VISION.md` against the original prebuild work and
approved specifications. This brief is preserved verbatim below as
the record of the request that prompted the correction.*

You're right to bring this up. We've been talking heavily about the
frontend and AI assistant, but Tailproof is supposed to be much
bigger than those two things.

I don't want us to finish a beautiful website with Gemini connected
and then discover that the actual Solana intelligence we intended
to build is still incomplete.

We need to protect the entire product vision.

## 1. Solana-native intelligence

Tailproof must genuinely understand the Solana ecosystem, not
simply retrieve token prices.

It should investigate:

- SPL Token and Token-2022 assets.
- Token mint and freeze authorities.
- Metadata and token identity.
- Original tokens, competing mints and potential copycats.
- Token creation and deployment history, where verifiable.
- Wallets and holder distribution.
- Concentration of holdings.
- Funding relationships and wallet activity.
- Transfers and transaction history.
- Relevant Solana programs and protocol interactions.

## 2. DEX and liquidity intelligence

Tailproof must understand where and how tokens trade.

This includes:

- Raydium.
- PumpSwap.
- Orca.
- Meteora.
- Other relevant Solana liquidity venues.
- Pool discovery and identification.
- Pool creation and lifecycle.
- Liquidity movements.
- Pool migrations.
- Buy and sell activity.
- Trading volume and transaction patterns.
- Liquidity concentration and availability.

We should not pretend to support a venue where our data adapter
cannot actually investigate it.

## 3. Market intelligence

CoinGecko must remain a central component, complemented by on-chain
data.

We want:

- Price and market capitalisation.
- Trading volume.
- Market activity.
- Historical market behaviour.
- Market trends and changes.
- Token and pool relationships.
- Cross-source data reconciliation.
- Data freshness and coverage.

## 4. Behavioural and risk intelligence

This is particularly important.

Tailproof should progressively develop the ability to investigate:

- Unusual trading patterns.
- Possible coordinated activity.
- Wallet concentration.
- Suspicious funding relationships.
- Liquidity withdrawal patterns.
- Potential wash trading.
- Sudden changes in holder behaviour.
- Token authority risks.
- Conflicting token identity information.

These must be evidence-backed investigations, not arbitrary risk
scores.

## 5. Historical intelligence

We shouldn't only tell someone what is happening now.

We should progressively establish:

- What happened before.
- How market behaviour changed.
- How liquidity evolved.
- How trading activity developed.
- How wallet behaviour changed.
- Whether current observations differ from historical patterns.

## 6. AI and agent intelligence

Gemini and Groq should make the intelligence accessible through
natural language.

But the AI must be able to investigate using the capabilities
above.

It should also eventually support:

- Multi-token investigations.
- Token comparisons.
- Contextual follow-up questions.
- Investigation planning.
- Evidence retrieval.
- API and MCP access for other AI agents.

## 7. The wider Solana ecosystem

The longer-term vision should also account for integrations with:

- Solana wallets.
- Trading applications.
- DeFi applications.
- Telegram.
- MCP-compatible agents.
- Other Solana ecosystem products.

The same intelligence engine should power these experiences.

---

## 8. What I think we need to do now

I would establish one master capability framework covering the whole
product.

| Capability area | Product destination |
|---|---|
| Token identity | Understand what a token actually is |
| Solana on-chain intelligence | Understand its on-chain history and activity |
| Wallet intelligence | Understand relevant wallet behaviour and relationships |
| DEX intelligence | Understand where and how it trades |
| Liquidity intelligence | Understand liquidity conditions and changes |
| Market intelligence | Understand market activity and historical behaviour |
| Behavioural intelligence | Investigate unusual activity |
| Risk intelligence | Identify evidence-backed potential risks |
| Historical intelligence | Understand changes over time |
| AI investigation | Make all these capabilities accessible conversationally |
| Comparison | Investigate differences between tokens |
| Monitoring | Track changes and important developments |
| API and MCP | Make Tailproof intelligence accessible to other applications and agents |

This is the full destination. Not everything must be finished in
the hackathon, but nothing should disappear from the product
definition.

There is also an important technical distinction: standard Solana
RPC alone cannot provide all the enriched analytics we want. Some
capabilities require indexing, historical processing and
specialised data sources.

## My recommendation

Before Muse proceeds too far, I would ask it to reconcile
`docs/PRODUCT_VISION.md` against this complete capability
framework.

It should identify, for every capability:

1. What already exists.
2. What genuinely works.
3. What is partially implemented.
4. What is missing.
5. What data sources and integrations are required.
6. What belongs in the hackathon milestone.
7. What remains in the longer-term roadmap.

The important thing is that we establish the complete Tailproof
product now, then build it in phases.

I don't want us to keep discovering missing parts of our own vision
after every milestone.
