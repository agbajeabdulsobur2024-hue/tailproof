# Tailproof — research-led frontend redesign delivery

**Status:** frontend implementation map, UX specification and evidence-boundary assessment  
**Branch:** `fix/investigation-ux-audit`  
**Scope:** frontend prototype and documentation only. No backend, API contract, investigation engine, evidence classification, verdict, or production deployment changes.

## Product position

Tailproof is not a generic token dashboard and should not compete by copying Nansen's breadth of labels or Arkham's entity graph volume. Its differentiator is an evidence-led investigation workflow: **understand what was found, see why it matters, and verify the underlying record**. The product should be useful even when the evidence is incomplete. Coverage boundaries and unknowns are first-class output, not footnotes.

The product promise is a traceable chain:
**question → finding → classification → source record → transaction / pool / wallet → independent explorer reference**.

## Research synthesis: what to learn from Nansen and Arkham

| Reference pattern | What it teaches | Tailproof adaptation |
|---|---|---|
| Nansen Token God Mode / token profiler | Bring market, token, holder and wallet intelligence into one token-centred workflow. | One investigation workspace with Overview, Liquidity, Holders, Trading, Wallet relationships and Evidence. Only show a capability when the underlying dataset exists. |
| Nansen holder / Smart Money views | Make distribution and wallet cohorts useful for follow-up investigation. | Future holder census, concentration and wallet cohorts must disclose snapshot time, owner-resolution rules and attribution evidence. No “smart money” label without a defensible method. |
| Arkham entity profiles | Connect entity context to address-level activity. | Address and entity are separate objects. Display an entity attribution only with provenance, confidence and a route to the supporting evidence. |
| Arkham Visualizer / Tracer | Let investigators follow transaction flows rather than reading disconnected tables. | Interactive wallet graph is a planned capability, but every edge must resolve to an observed transaction. No decorative or fabricated graph. |
| Both products | Dense analytics become useful when users can move from summary to records. | Every material summary should drill into the record that supports it, while preserving filters and investigation context. |

This is a pattern synthesis, not a claim that Tailproof currently has Nansen- or Arkham-equivalent data coverage.

## Core product experience

### A. Overview
Answer: what token is this; what was observed; what is measured; what is unknown; where should I investigate next? Keep the summary selective. Surface the investigation timestamp and whether the record is a replay or live result.

### B. Liquidity and pools
Keep three states distinct:
1. **Identified** — pool address / venue was discovered.
2. **Selected for measurement** — a candidate was selected for a measurement attempt.
3. **Measured** — a matching pool observation contains a usable, classified boundary-liquidity figure.

The selected pool's observation must be joined by exact pool address. Never borrow the first observation in an array. Historical boundary liquidity is not live liquidity. Missing measurements are unknown, not zero.

JOB replay facts: 17 identified pools; one PumpSwap pool with $131,859.82 boundary liquidity, classification EXACT; 16 identified-only pools. Do not allocate a liquidity figure to the other 16.

### C. Holders and distribution
Current replay has no holder census. Show a purposeful unavailable state explaining what cannot be concluded. Do not show holder ranks, concentration charts, “insider” groups or historical balances. A future implementation needs a timestamped holder census, token-account aggregation methodology, owner resolution, and historical snapshots.

### D. Trading activity
JOB replay: 999 trades and $53,796.66 over the bounded first-24-hour window, marked PARTIAL. Present aggregate totals and coverage. Do not draw a volume timeline or activity histogram without time-bucket records. A transaction table must show only actual records and include signature, slot/time, wallet, amounts and USD value only where supplied.

### E. Wallet relationships
Current replay: no graph data. Show this limitation explicitly. Future graph contract: observed transfer edges only; each edge has direction, token, amount, timestamp/slot and signature; click edge opens the transaction record; filters preserve context. Common interaction does not prove common ownership. Inferred relationships must be visually and verbally distinguished from observed transfers.

### F. Evidence and verification
Evidence index is not a badge wall. It is the route from each claim to source, method, timestamp, limitations and raw record. Keep VERIFIED / OBSERVED / INFERRED / UNKNOWN semantics stable. Understand and Verify must render identical conclusions, classifications, unknowns, coverage limits and exact engine verdict. Verify only reveals technical detail; it never upgrades evidence.

## Signature experiences

1. **Understand / Verify** — a persistent mode switch on the same investigation. Understand explains the finding and why it matters; Verify adds addresses, signatures, amounts, timestamps, slots and methodology in place. Switching must not reset scroll, filters, selected pool, drawer, or verdict.
2. **Guided investigation** — four dismissible stages: Identify the token; Explore markets and on-chain activity; Understand the findings; Verify the evidence. Each stage says what is on screen, why it matters, what the evidence establishes, what remains unknown and one next action. It is progressive, contextual, skippable and re-enterable.
3. **Evidence-connected findings** — every important conclusion has a direct evidence action. Opening evidence preserves the user's current investigation context.
4. **Solana liquidity intelligence** — identified pools, selected candidates and successful measurements are visibly separate; protocol, measurement time, classification and boundary transaction are available.
5. **Wallet relationship investigation** — planned graph and trace capability, only activated when real transfer records and stable joins are available.
6. **Investigative learning** — teach users to distinguish observation, verification, inference and unknown rather than merely teaching where to click.


## Implementation status of Tailproof's differentiators

| Differentiator | Existing frontend implementation | Current boundary / next work |
|---|---|---|
| Understand / Verify | Implemented in `UnderstandVerify.tsx`, mounted by `InvestigationPage.tsx`, consumed by `ReportView.tsx`. Understand is default; Verify adds detail in place. | Acceptance test must prove identical findings/verdict/classifications/unknowns in both modes and preserve panel/scroll state. |
| Guided investigation | Implemented in `Walkthrough.tsx` and `walkthroughSteps.tsx`; derives stages from the current report, supports first-run, demo and re-entry. | Validate actual first-run and mobile sheet behavior against each report status. |
| Evidence-connected findings | Implemented through inline evidence refs, `EvidenceIndex`, `DetailPanel`, stored records and explorer links. | Audit every material claim for an evidence target and verify source joins / timestamps. |
| Solana liquidity intelligence | Implemented in report pool comparison, boundary measurement, pool deep-dive and evidence records. | Current backend provides one selected measurement in the JOB example; multi-pool coverage and historical liquidity remain data work. |
| Cross-view evidence consistency | Corrected across report header, A–F workspace rail, walkthrough, evidence index, evidence detail and liquidity charts: pool observations are joined by address; candidate selection is not treated as a successful measurement; classification labels reflect the actual observation. | TypeScript, ESLint and production build pass in CI; browser acceptance and dedicated regression tests remain required; backend still supplies a bounded data set. |
| Wallet relationship investigation | Current UI correctly states that relationships are not established; `WalletFlowsDemo` is explicitly future-only. | A real graph is not implemented. Requires transfer ingestion, trace schema, graph traversal, edge-to-signature drilldown and attribution provenance. |
| Investigative learning / assistant | Four-stage walkthrough plus contextual investigation assistant are integrated. | Assistant answer quality and source citation behavior require backend/LLM validation; do not treat the assistant as an independent source. |

## Revised investigation information architecture

| Area | Primary question | Key interactions | Evidence boundary |
|---|---|---|---|
| A Overview | What is established and what deserves attention? | Finding → relevant section / source | Summary never outruns underlying record |
| B Liquidity & pools | Where was liquidity found and what was measured? | Pool select → observation → boundary transaction | Identified ≠ measured; historical ≠ current |
| C Holders | Who holds supply and how concentrated is it? | Holder → wallet → balance history | Requires holder census and owner-resolution method |
| D Trading activity | What trading was observed in the available window? | Aggregate → actual trade records | PARTIAL stays partial; aggregate ≠ time series |
| E Wallet relationships | Which wallets transacted and how are flows connected? | Edge → transaction → wallet → counterparty | Interaction ≠ ownership or entity attribution |
| F Evidence | What source supports each finding? | Claim → source → raw record → explorer | Verify adds detail, not confidence |

## Eight-screen responsive acceptance map

The eight-screen set is composed from the existing product routes and in-context states. Each screen must be accepted at desktop and mobile breakpoints. No duplicate demo route is used; the real investigation page and its existing data-backed components are the implementation surface:

| Screen | Desktop composition | Mobile composition | Interaction |
|---|---|---|---|
| 1 Home / start | Existing research-led home, mint entry, replay notice, capability coverage and recent investigations | Existing responsive home flow and mobile navigation | Start investigation / open worked example |
| 2 Workspace / overview | Persistent identity header, left investigation rail, central findings and metrics | Horizontally scrolling section jump list; report content stacks | Jump to section, open evidence-linked finding |
| 3 Verify / evidence | Same findings with technical detail expanded in place and evidence index | Same mode switch and in-place details | Switch mode; inspect E4/E5 and copy identifiers |
| 4 Investigator / guided flow | Contextual learning card anchored to the current report section | Bottom-sheet walkthrough with same stage copy | Progress, skip, re-enter, demo |
| 5 Liquidity detail | Pool comparison and contextual pool deep-dive panel | Bottom-sheet pool detail | Select a real pool, inspect its joined observation |
| 6 Holders unavailable | Explicit no-census state, no fabricated distribution chart | Same text state in single column | Explain what cannot be concluded |
| 7 Trading detail | Bounded market summary, completeness, stored evidence records | Responsive stacked summary and record list | Inspect E5 and actual stored records |
| 8 Wallet relationships | Explicit not-established state; any future graph stays gated on transfer evidence | Same no-data state, no decorative graph | Explain evidence needed; no fabricated nodes/edges |

The eight entries below are eight distinct product states to review at both desktop and mobile widths; they are not eight separate routes. Current implementation surface: `web/app/page.tsx`, `web/app/investigations/[id]/page.tsx`, `web/components/InvestigationPage.tsx`, `InvestigationWorkspace.tsx`, `ReportView.tsx`, `DetailPanel.tsx`, `UnderstandVerify.tsx`, `Walkthrough.tsx`, and `SpineRail.tsx`. The existing implementation already provides a data-backed A–F spine, Understand/Verify mode, contextual four-stage learning walkthrough, pool/evidence/record detail panel, and investigation assistant. JOB-specific values are derived from the seeded investigation record and labelled as a replay. The temporary standalone `/prototype` page was removed because it contained hardcoded illustrative identifiers that were not independently sourced from the actual JOB record; it must not be treated as a valid implementation or source of evidence.

## Visual analytics and interaction specification

- Charts are permitted only when the underlying record contains a genuine series or comparable observations. An aggregate is a metric, not a chart.
- Liquidity comparison may display a measured value for the one supported pool and identified-only states for the other 16; no invented bars or values.
- Price history, holder distribution, and wallet flow graph remain unavailable until their required time series / census / transfer data exist.
- Tooltips and detail views should disclose units, window, observation timestamp, classification and source.
- Selecting a pool must join by pool address. Selecting a transaction must use its signature. Never rely on array position.
- Mobile tables may scroll horizontally; they must not truncate the identifiers needed to verify records.

## Capability / evidence matrix

| Capability | Current data available | Evidence / source | Current limitation | Prototype treatment | Additional work required |
|---|---|---|---|---|---|
| Token identity | Mint and returned metadata | Stored identity report / E1 | Metadata does not establish creator or controller | Show identity and confidence; creator remains UNKNOWN | Source provenance and independent authority / creator verification |
| Price history | No reliable time series in JOB replay | Market snapshot fields only | Snapshot is not a history | No price chart | Historical time-bucket price source, timestamp and coverage validation |
| Price snapshot | Current price field when populated | Market observation timestamp | Cached check-time value, not live | Optional OBSERVED snapshot only when present | Freshness / stale-data display contract |
| FDV | Snapshot field when populated | Market observation timestamp | Not a verified valuation and not a series | Optional timestamped OBSERVED value | Source and methodology disclosure |
| Trading volume | $53,796.66 aggregate first-24h sample | E5 / CoinGecko market observation | PARTIAL; bounded sample | Aggregate metric with PARTIAL tag | Broader source coverage and reproducible completeness checks |
| Trade count | 999 aggregate trades | E5 | No time-bucket breakdown | Aggregate metric, no timeline | Actual trade records and pagination / deduplication guarantees |
| Liquidity | $131,859.82 boundary measurement for one pool | E2 / on-chain boundary transaction | Point-in-time; not current liquidity | EXACT measurement with timestamp and transaction reference | Repeated measurements for history; explicit freshness and methodology |
| Pool identification | 17 identified pools | Identity / pool discovery report | Discovery completeness is source-bounded | 17 identified, grouped by venue | Additional venue coverage and discovery reconciliation |
| Pool activity | First-24h aggregate for selected pool | E5 | No per-pool activity series or all-pool comparison | Aggregate sample only | Pool-linked raw trade stream and time buckets |
| Holder distribution | No census in current report | No holder evidence | Cannot rank or calculate concentration | UNKNOWN state, no chart | Timestamped holder census and token-account aggregation |
| Historical balances | Not available | No historical balance snapshots | No trend can be inferred | Not rendered | Archival balance snapshots and reproducible account-owner joins |
| Buy/sell classification | No verified record-level dataset established by this JOB summary | No reliable classification evidence | Aggregate trade count does not imply reliable side classification | No buy/sell split chart | Transaction-level classification method, validation and uncertainty flags |
| Transaction records | Boundary transaction reference available; E5 aggregate does not itself establish a full public trade table | E2 / E5 | Only render records actually returned by the engine | E2 source drawer and explorer link | Stable transaction schema, slot/time, wallet, amounts and provenance |
| Wallet relationships | No graph dataset | No transfer graph evidence | No observed nodes/edges to display | Explicit unavailable / planned contract | Transfer ingestion, edge schema, filters, trace traversal, pagination |
| Entity attribution | Not established | No independent attribution source | Address ≠ person, team or entity | No labels | Attributed entity registry, provenance, confidence and review process |
| Migration relationships | Not established by this report | No verified migration link | Similar token names or pool timing are insufficient | Not shown | Explicit mint/pool migration proof and source transaction linkage |

## Screen-by-screen change log

| Screen / area | Change required | Reason |
|---|---|---|
| Home | Lead with evidence-led investigation, explain what is known vs unknown, keep replay label visible | Avoid generic token dashboard framing |
| Workspace | Persistent investigation context, A–F path, findings linked to source | Preserve one coherent investigation |
| Understand | Plain-language interpretation and limitations | Make evidence understandable without hiding caveats |
| Verify | Technical detail in place, not a separate conclusion | Prevent confidence drift |
| Liquidity | Split discovery, candidate selection and successful measurement | Prevent candidate count from overstating measurements |
| Holders | Explicit unknown state | Avoid fabricated distribution |
| Trading | Aggregate totals only; PARTIAL label | Prevent a single aggregate bar being mistaken for time series |
| Wallets | No fake graph; state future data contract | Keep graph meaningful and auditable |
| Evidence | Claim-to-source index and record detail drawer | Make verification a first-class action |
| Guided walkthrough | Four contextual, dismissible learning stages | Teach investigative reasoning, not only navigation |

## Evidence integrity report

### Supported in the JOB replay
- 17 discovered pools.
- One selected PumpSwap pool has a $131,859.82 boundary-liquidity observation classified EXACT.
- Sixteen other pools are identified-only; no liquidity values are assigned to them.
- 999 trades and $53,796.66 are present as a PARTIAL first-24-hour aggregate.
- A boundary transaction signature is associated with the measured pool.

### Not established by the JOB replay
- Complete market-wide activity or volume.
- A price-history series or holder distribution.
- Historical holder balances or concentration.
- Reliable buy/sell split or a complete trade-level timeline.
- Wallet relationship graph, common ownership or entity attribution.
- Deployer / creator / insider identity.
- Verified migration relationships.
- Current live liquidity or live market prices.

### Non-negotiable rendering rules
- Unknown is not zero.
- Identified is not measured.
- Candidate is not successful measurement.
- Snapshot is not a time series.
- Partial sample is not complete coverage.
- Address interaction is not common ownership.
- Inferred is not verified.
- Verify mode cannot upgrade the evidence status or change the verdict.

## Validation and release gates

This prototype and specification are not a production release.

### Completed validation
- GitHub Actions `Frontend validation` run 47376286979: **SUCCESS**.
- `npm ci`: PASS.
- `npx tsc --noEmit`: PASS.
- `npm run lint`: PASS.
- `npm run build`: PASS.
- The branch is reconciled with the latest `main` commit; it is no longer behind `main`.

### Remaining release acceptance
1. Inspect all eight responsive product states at desktop and mobile widths in a real browser. No browser/e2e harness is checked into this repository, so this was not automated in CI.
2. Confirm Understand / Verify switching preserves the current section, scroll, selected record and exact engine verdict.
3. Exercise every evidence link and copied identifier against the stored report.
4. Confirm all JOB-specific values are derived from the seeded report, not copied into a parallel mock.
5. Capture the agreed desktop/mobile renders before merge or deployment.

The PR remains a draft and must not be merged or deployed until the remaining browser acceptance is completed.
