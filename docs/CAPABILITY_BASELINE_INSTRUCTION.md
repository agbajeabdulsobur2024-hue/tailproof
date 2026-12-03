# Reconciliation and Execution Instruction — Product Capability Baseline

*Founder-authored, saved verbatim 3 Dec 2026. This instruction
CORRECTS the capability-framework approach in
`docs/CAPABILITY_FRAMEWORK_BRIEF.md`: do not invent another feature
list or redefine the product. Return to the original
specifications — prebuild tasks, capability definitions, technical
investigations and Signals audits — which remain the source of
truth. The deliverable is `docs/PRODUCT_CAPABILITY_BASELINE.md`,
not a new framework invented from general knowledge.*

Give Muse a reconciliation and execution instruction, not another
product brainstorm.

The point is to make Muse return to the work we've already done:
prebuild specifications, Signals audits, capability contracts and
implementation decisions. Those remain the source of truth.

## Instruction

I want to correct the direction before implementation proceeds
further.

We have already invested significant work in Tailproof's prebuild
tasks, capability definitions, technical investigations and Signals
audits. That work was specifically intended to establish the
complete product, its intelligence capabilities, the data
requirements, feasibility and implementation priorities.

We must not start inventing another feature list or redefining the
product.

"docs/PRODUCT_VISION.md" records the governing destination, but it
must be reconciled against the original prebuild work and approved
specifications. It does not replace them.

### 1. Return to the original specifications

Locate and review all existing relevant materials, including:

- Prebuild tasks and acceptance criteria.
- Signal definitions and Signals audit results.
- Intelligence capability specifications.
- Data-source and integration requirements.
- Technical feasibility investigations.
- Approved architecture and implementation decisions.
- Existing phase plans and deferred requirements.
- Tests and evidence supporting previous decisions.

Search the repository thoroughly, including relevant documentation,
audit reports, evidence directories and implementation references.

Do not assume a capability is new simply because it is absent from
the latest milestone summary.

### 2. Establish the complete capability baseline

For every originally specified capability and signal, establish:

- Original requirement and intended user benefit.
- Required data and its source.
- Solana programs, protocols or ecosystem integrations involved.
- Detection or measurement methodology.
- Evidence and confidence requirements.
- Implementation status.
- Verification status and existing tests.
- Known limitations and unresolved dependencies.
- Whether it belongs in the current milestone or a later phase.

Preserve the original distinctions between approved, deferred,
experimental, inconclusive and rejected capabilities.

Do not turn an inconclusive signal into a working detection claim.

### 3. Pay particular attention to the Solana intelligence layer

Reconcile the original specifications covering:

- SPL Token and Token-2022.
- Token identity, metadata and authorities.
- Wallet and holder intelligence.
- Transaction and funding relationships.
- DEX and liquidity-pool discovery.
- Solana trading venues and their pool structures.
- Liquidity behaviour and pool lifecycle.
- Market and trading activity.
- Historical intelligence.
- Behavioural analysis and risk signals.
- Cross-source evidence and data reconciliation.

Do not substitute a generic list of Solana features for the actual
capabilities and Signals we previously specified.

### 4. Preserve the established architecture

CoinGecko remains central to market and token intelligence,
complemented by Solana on-chain evidence.

The deterministic intelligence engine remains the shared
foundation.

Gemini and Groq provide conversational intelligence and
investigation orchestration, not invented facts.

The web application, future Telegram interface, API and MCP
integrations must access the same underlying intelligence
capabilities.

### 5. Reconcile against the current implementation

For every requirement, classify it as:

- IMPLEMENTED AND VERIFIED
- IMPLEMENTED BUT NOT VERIFIED
- PARTIALLY IMPLEMENTED
- NOT IMPLEMENTED
- BLOCKED BY DATA OR INTEGRATION
- DEFERRED BY APPROVED DECISION
- INCONCLUSIVE / NOT VALIDATED

Support classifications with actual code references, tests, audit
evidence or live verification where available.

Do not claim implementation based only on documentation or the
existence of an interface.

### 6. Protect the hackathon milestone

The current frontend redesign and conversational AI work must
continue.

However, the milestone must deliver a meaningful working expression
of the established Tailproof intelligence, not merely a polished
frontend and connected chatbot.

Identify the original capabilities necessary for a convincing
end-to-end demonstration, without silently removing other approved
requirements from the wider roadmap.

### 7. Deliverable

Produce one consolidated document:

"docs/PRODUCT_CAPABILITY_BASELINE.md"

It must contain:

1. Original product capability inventory.
2. Original Signals inventory and audit outcomes.
3. Required data sources and Solana integrations.
4. Implementation and verification status.
5. Missing capabilities and blockers.
6. Hackathon milestone scope.
7. Subsequent implementation phases.
8. Traceability to original specifications and evidence.

Include a section identifying any conflicts between the original
specifications, "PRODUCT_VISION.md" and the current implementation.
Do not resolve those conflicts by silently changing requirements.

## Important execution boundaries

- This is a reconciliation exercise, not permission to redesign the
  product.
- Do not invent capabilities or Signals.
- Do not discard previous work.
- Do not change approved Signal definitions or thresholds.
- Do not modify the intelligence engine during this initial
  reconciliation.
- Do not interrupt the already-approved Phase A1 + B
  implementation.
- No paid services, upgrades or new accounts.
- Preserve the $0 budget.

First complete the baseline and report your findings. We will use
the existing decisions to govern subsequent implementation.

The objective is simple: build the Tailproof we already specified,
not a smaller product that happens to carry the same name.

## Important point

Muse should not create a new Solana capability inventory from
general knowledge. It must recover the actual specifications and
Signals we previously established.

For example, Solana Token-2022 has specific extensions and
authority behaviours that need to be interpreted correctly, not
reduced to generic token-risk labels.

Once Muse returns the baseline, we can check whether the original
work has been preserved before approving further scope decisions.
