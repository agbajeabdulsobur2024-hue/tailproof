# Tailproof — Product

**Status: 2 Dec 2026.** Research phase. No product built. Signal A is
UNVALIDATED; the Signal A experiment verdict is INCONCLUSIVE. See
`docs/RESEARCH_STATUS.md`. Nothing in this file is a validated claim.

## What Tailproof is

Tailproof is an evidence-backed Solana token-intelligence concept whose
defining principle is **"no historical evidence, no predictive claim"**.
A user asks about a token (by mint address); Tailproof answers with a
risk verdict grounded in that token's own history and in published,
out-of-sample statistics for tokens like it — with clickable evidence
for every check — instead of a point-in-time score from current state
alone.

The next milestone is **one validated risk claim, not a working
chatbot**: Signal A (abnormal volume relative to liquidity) beating its
cohort base rate out-of-sample on a defined launch cohort. Until that
gate passes, Tailproof must not claim any validated risk warning.

## What Tailproof is not

- Not a signal bot, scanner, or trading system. It does not trade, and
  it does not tell anyone to trade.
- Not a point-in-time checker dressed up as history. Current-state
  values must never be used as historical features (look-ahead bias).
- Not a safety guarantee. A favourable verdict never means a token is
  safe; the product informs, it does not endorse.
- Not Scout (product). Tailproof is a separate project from Scout, the
  intelligent trading operating system. Do not touch Scout, its VPS,
  its code, config, services, or automations. See `AGENTS.md`.

## The four differentiators

As assessed in the validation report (2 Dec 2026, `research/validation/`,
§7), no surveyed product combines all four; the combination is
genuinely unoccupied, but the moat is thin and time-limited — STA
already publishes live outcome statistics and Launchtape records
launch data. Each differentiator is a claim to be proven, not a fact:

1. **Per-signal historical validation with published statistics.**
   Each risk signal is backtested out-of-sample on a defined cohort,
   with precision, recall, and confidence intervals published against
   the cohort base rate. Status: **none validated** (Signals A/B/C
   UNVALIDATED, Signal D NOT FEASIBLE WITH AVAILABLE DATA at 1m).
2. **A retained failed/inactive population.** The population frame is
   built from creation events only, and inactive/failed tokens are
   retained — never filtered out by an outcome. Status: **no such
   population exists yet**; the frame is the open blocker.
3. **Plain-English verdicts with clickable evidence.** Verdicts are
   expressed in plain language and every check links to its evidence.
   Status: **not built**; verdict triggers do not exist yet because no
   signal is validated.
4. **Deterministic identity resolution.** A token *is* its mint
   address; name, ticker, logo, and socials are forgeable claims about
   that mint. Original vs copycat is resolved by mint, launchpad
   lineage, and creation order — never by ticker, name, market cap, or
   volume alone. Status: **methodology defined, not validated**; the
   LaunchLab curve→CPMM lineage question is UNKNOWN and blocks
   MEDIUM+ confidence for LaunchLab tokens. This is assessed as the
   most defensible single element of the product.

## Verdict taxonomy (shape only)

The taxonomy is defensible **in shape only**; triggers are not defined
and must come from validated signals. Until then, any verdict is
provisional and scoped to the checks actually run. Missing evidence
always downgrades to INSUFFICIENT EVIDENCE — it never narrows the
claim silently.

- `LOWER CONCERN` — provisional label only. It reads as "safe" and may
  need renaming (needs user testing, not research). Never shown next to
  a swap action.
- `CAUTION`
- `HIGH RISK`
- `INSUFFICIENT EVIDENCE` — the verdict whenever the evidence needed
  for a claim is missing, and whenever identity is LOW or UNRESOLVED.

Conflicting evidence is handled by a mandatory conflicting-evidence
note, not by a fifth level. Identity confidence (HIGH / MEDIUM / LOW /
UNRESOLVED) is separate from the risk verdict; no risk verdict may be
built on UNRESOLVED identity.

## Swap safety (standing rule)

- MVP links out to Jupiter; it never builds a swap transaction in-chat.
- Never show a swap on HIGH RISK / INSUFFICIENT EVIDENCE /
  LOW-or-UNRESOLVED identity. Never pre-fill amount or direction.
  Always show the full mint next to any swap link. Fresh quote at
  signing time with a price-impact guard; hide on JupShield/audit
  flags; log every display.
- Jupiter verification is not an endorsement (Jupiter's own FAQ says
  so). The most dangerous interface is a working swap button next to a
  LOWER CONCERN verdict at MEDIUM identity confidence — the common
  case, since most tokens are unverified.

## Out of scope (explicit)

The following are **out of scope** for this repo's current mission
(user decision, 2 Dec 2026 ~22:05 WAT). Do not build them, do not
reopen them without a new explicit decision:

- Chatbot / Telegram bot / MCP server / Blink (Blink is effectively
  dead as a distribution channel — Phantom discontinued Blink support,
  and the Actions spec is transaction-only, so a Blink cannot express
  a read-only verdict at all).
- In-chat swaps or any swap transaction construction.
- Subscriptions / retail paid plans.
- Four-signal scoring (Signals B, C, D) until their data exists and
  Gate 1 (Signal A) passes.
- Automated trading.
- A universal safety score.
- Full-history population (one cohort first).
- Any claim of a validated signal before Gate 1 passes.

## Intended first segment (research recommendation, not a decision)

AI agents and B2B API consumers, with trading terminals as the
integration target — the only segment with a working payment rail for
this shape (x402 micropayments, B2B API subscriptions $40–$500/mo
already exist). Retail chat is free distribution and demonstration,
not the revenue plan. Willingness to pay is UNKNOWN in every segment,
including this one; Gate 5 (a paying-segment test) is required before
Tailproof has a business rather than a product.
