# Tailproof Design Direction — Premium Intelligence Workspace

*Authored by Scout (assistant) in the premium UI/UX designer role,
3 Dec 2026. Governing design spec for Phase A1 (frontend redesign).
Implements the Phase A audit §7 direction and the founder's 10
instructions with concrete, buildable decisions. Where this doc and
the audit §7 sketch differ, this doc governs. If a detail cannot be
implemented as specified, report why — do not silently redesign.*

*Grounding: every figure and field named here was read from the real
JOB reference report (`evidence/product_demo/check-job.json`).
Nothing in this spec requires data the engine does not return.*

## 0. What this product should feel like

A serious analyst's desk, not a dashboard and not a chatbot. When
someone opens a token investigation they should understand, within
seconds: what this token is, what is happening in its market, where
its liquidity sits, what the evidence actually establishes, and what
deserves further investigation. Calm, precise, dense where it
matters, quiet everywhere else. The interface earns trust by showing
its work — evidence next to every claim, incompleteness labelled,
never hidden.

## 1. Design principles

1. **One narrative, top to bottom.** The report is a single scroll:
   verdict → key figures → findings → identity → market → liquidity
   → evidence. No tabs hiding the product. A reader who stops
   halfway still saw the important part.
2. **Figures first, metadata last.** Price, volume, liquidity,
   pools, findings. Decimals, investigation duration and API call
   counts are provenance — they belong in a quiet footer line, never
   in the overview.
3. **Evidence is part of the sentence, not a separate room.** Every
   important finding carries its evidence inline (transaction,
   pool, source, timestamp) — a tap away, not a tab away.
4. **Honesty is a visual system, not a disclaimer.** PARTIAL,
   MEDIUM, EXACT, UNKNOWN and CURRENT are small, consistent labels
   attached to the figures they qualify. One consolidated "How to
   read a report" disclosure replaces the 24 scattered disclaimers.
5. **Restraint is the luxury.** Near-black ground, graphite
   surfaces, one lime accent, hairlines instead of boxes, generous
   space. Nothing glows. Nothing gradients. Nothing decorates.
6. **Data earns its pixels.** Every visualisation is real retrieved
   data with its time range shown and its incompleteness labelled.
   If the data cannot support a chart, show the numbers well and
   say so.

## 2. Tokens — keep, plus a type and spacing scale

Keep `web/app/globals.css` exactly: `--color-ink #0a0a0b`, surfaces
`#121214 / #17171a / #1e1e22`, accent `--color-accent #a3e635`,
dim `#84cc16`, type `#f4f4f5 / #a1a1aa / #71717a`, hairlines
`#26262b`, dark-only, zero gradients. Add:

- **Typography (Geist, one family).** Display/KPI figures
  `text-4xl sm:text-5xl font-semibold tabular-nums tracking-tight`.
  Page title `text-2xl sm:text-3xl font-semibold tracking-tight`.
  Section labels `text-xs font-medium uppercase tracking-widest
  text-zinc-500`. Body `text-sm text-zinc-300`. Meta/labels
  `text-xs text-zinc-500`. Mono reserved for addresses, hashes and
  ids. All figures `tabular-nums`.
- **Status labels (one system, everywhere).** Small uppercase pill
  or plain uppercase text, never a coloured card: EXACT (lime),
  PARTIAL (amber), MEDIUM (zinc), UNKNOWN (zinc, dimmed), CURRENT
  (zinc). The label always sits next to the figure it qualifies.
- **Spacing rhythm.** Sections `space-y-10 sm:space-y-12`.
  Subsections `space-y-6`. Hairline dividers between sections
  (`border-t border-zinc-800/80`), never boxes inside boxes.
  Content max width `max-w-5xl` for the report; the workspace shell
  stays full-width.
- **Touch targets.** Minimum 44px. No hover-only affordance on
  mobile.

## 3. Screen A — main workspace (`app/page.tsx`)

One dominant investigation moment. Layout, top to bottom:

1. **Top bar (AppShell, kept).** Tailproof wordmark left; nav
   Investigate / Recent / About; a disabled-but-visible
   "Compare" entry (Screen D is P1 — the entry shows the IA is
   complete, the route is not built).
2. **Hero — the investigation input, not a card.** Eyebrow
   "SOLANA TOKEN INTELLIGENCE" (section-label style). Headline
   (keep the verified copy): "Investigate a token. See the
   evidence, not just a verdict." One line of subcopy (keep).
   Then the mint input as the hero element: a large, full-width
   input (`h-14`, `text-base`) with the "Investigate" button
   attached — the single most prominent thing on the page. Below
   it, the optional "Ask a question" field as a second, quieter
   line. No card around the form. No border box.
3. **Example questions as entry points.** Three quiet text buttons
   under the input ("What do we know about this token?", "What is
   happening with its liquidity?", "Which pools matter most?") —
   each starts an investigation and opens the assistant with that
   question. These replace the four "what it covers" explainer
   cards. Delete the cards.
4. **Recent investigations — a compact list, not cards.** Rows:
   symbol + mint (truncated, mono), verdict line, timestamp,
   duration, CoinGecko calls. A row tap reopens the investigation
   and restores the assistant transcript. Paginate beyond 10 on the
   future `/history` page; the home list stays 10.
5. **One consolidated disclosure.** A single collapsed "How to
   read a report" disclosure at the foot of the page carries all
   the no-score / no-validated-signal / no-safety-claim honesty in
   one place. Delete the repeated disclaimers from the hero, the
   mint hint, the sidebar footer and the About box.

## 4. Screen B — investigation workspace (the core)

Single-scroll narrative. Exact section order, desktop and mobile
identical in order (layout adapts, order does not):

### 4.1 Sticky verdict bar (desktop sticky, mobile static)
Verdict sentence ("Checks run as described below; no risk
conclusion is drawn.") + investigation timestamp + data freshness
("Market data current as of …; boundary liquidity measured at
T = …"). The freshness line is the honest clock of the page.

### 4.2 KPI strip — five figures, no boxes
A single row (grid-cols-2 on mobile, grid-cols-5 on desktop) of
large figures with a small label above and a qualifier below.
From the real JOB report fields:

| KPI | Figure | Qualifier |
|---|---|---|
| Price | $0.00637 (`current_price_usd`) | CURRENT, as of check time |
| 24h volume | $53,796.66 (`volume_usd`) | PARTIAL — lower bound, 999 trades, page-capped |
| Boundary liquidity | $131,859.82 (`boundary_liquidity_usd`) | EXACT · at T, rules 2026-12-03.3 |
| Pools | 17 (`identity.pools`, `pools_complete: true`) | 1 measurable |
| FDV | $6.24M (`current_fdv_usd`) | CURRENT, as of check time |

Missing = "Unknown", never zero, never a dash that reads as zero.
The current reserve figure (`current_reserve_in_usd`) is NOT a KPI
— it carries a verified unreliability warning and stays in the
Market section as a labelled note, never in the strip.

### 4.3 Findings — the heart of the page
The report's findings as a numbered list of plain-language
statements, each followed immediately by its evidence inline:
small mono links (Solscan transaction / pool) with a copy button
and a timestamp. No separate Evidence tab to reach them. A finding
with no evidence says so in place ("No on-chain evidence
retrieved for this finding"). This section replaces the tabbed
Summary/Pools/Market/Liquidity/Evidence structure.

### 4.4 Identity section
Token name + symbol as the section head (DogWifJob / JOB), mint
(mono, truncated with copy), confidence MEDIUM with the reason
in one line (no creation signature — resolver-only record caps at
MEDIUM), decimals as a quiet meta line, LaunchLab lineage UNKNOWN
as a labelled line (not a warning box).

### 4.5 Market section — with the window coverage visualisation
Window first, numbers second:
- **Visualisation 1 — window coverage bar.** A single horizontal
  bar for the retrieved window (`from_iso` 2026-10-27T19:13 →
  `to_iso` 2026-10-28T19:13:28Z): the bar is filled to the
  retrieved portion and marked at the 10-page cap; caption:
  "999 trades retrieved · page-capped at 10 pages · volume is a
  lower bound". This is the honest picture of the PARTIAL state —
  the incompleteness is drawn, not just written.
- Trade count, volume (PARTIAL), pages fetched, data quality.
- The OHLCV note in place: "Hourly pool OHLCV is verified to work
  for Raydium pools only" — as a quiet line, with the
  `ohlcv_status` text, not a chart-shaped hole.
- Current price / FDV / reserve with their CURRENT labels and the
  reserve unreliability warning in place.

### 4.6 Pool section — with the composition strip
- **Visualisation 2 — pool composition strip.** One segmented
  horizontal bar of all 17 pools by program: 9 pump.fun bonding
  curve · 3 manifest · 2 Meteora DAMM v2 · 1 PumpSwap · 1 Orca ·
  1 Meteora. The single measurable pool (PumpSwap, JOB/SOL) is
  marked in lime. Legend below the bar. This shows, at a glance,
  where the token's pools live and how little of it is measurable
  — the central honest fact of pool discovery.
- **Pool rows, not pool cards.** Borderless rows (`dl` grid):
  name, dex/program, created at, FDV, base/quote, measurable or
  the `not_measured_reason` in plain words. The measurable pool
  expands to its market + liquidity detail; the other 16 stay as
  one-line rows. No `sm:grid-cols-2` card grid.

### 4.7 Liquidity section — the walk as a checklist
- Boundary liquidity figure large, with EXACT + rules version.
- **The walk as a labelled checklist** (replaces the run-on
  sentence): Walk complete ✓ · Deposit detection verified ✓ ·
  Boundary verified on-chain-last ✓ · In-window LP events: 0 ·
  Unknown events: 0 · Side gap 1.45%. Each item is a row with its
  label and value; the boundary transaction hash (mono, Solscan
  link, copy) sits directly under it.
- The limitation line stays, in place, in plain words — it is part
  of the measurement, not a footnote.

### 4.8 Evidence explorer — the final section
All 5 evidence entries (boundary trade + 4 walk pages) as rows:
label, sha256 (mono, truncated, copy), source link. This is the
same component as the existing `EvidenceExplorer` — keep its data
model, surface it here at the foot of the narrative instead of
behind a tab. Delete the raw engine Markdown dump (or keep it
behind a single "Engine output" toggle inside this section).

## 5. Screen C — AI investigation assistant

- **One instance, layout by CSS.** A single `AssistantPanel`
  whose layout switches by breakpoint: side panel from `lg`
  (1024px), full-screen sheet below. One `messages` state, one
  `sessionId` — state survives breakpoint changes and reloads.
- **Transcript persistence.** Messages persisted per investigation
  (localStorage keyed with the existing session id); reopening an
  investigation restores the transcript, including the assistant's
  evidence references.
- **Reading an answer.** Replies render as Markdown (bold, lists,
  links — no raw markup visible). Each assistant message shows:
  its evidence refs as small inline links, a timestamp, copy and
  retry actions. A follow-up suggestion row appears after each
  answer ("What remains unverified?", "What should we investigate
  next?").
- **Honesty in the chrome.** The deterministic-fallback state
  keeps its existing banner and "quoted from the stored report"
  badge — visible, calm, one line. When a live provider answers,
  the reply carries a small "Gemini" provider tag. No typing
  theatre: a single subtle indicator while waiting; input disabled
  until the investigation is ready.
- **Mobile.** Full-screen sheet, input pinned to the bottom,
  44px touch targets, no horizontal overflow.

## 6. Responsive — what changes at each width

- **360px (mobile).** Single column, in narrative order. KPI
  strip 2 columns. Hero input full-width, button full-width below
  it. Assistant is a full-screen sheet from a bottom button.
  Pool rows stack; the composition strip and coverage bar stay
  full-width. No horizontal page overflow; tables become cards.
- **768px (tablet — the missing tier).** Two-column KPI strip
  becomes three; pool rows go two-column (`md:grid-cols-2`);
  assistant sheet widens; section spacing grows. This is the tier
  the audit found entirely absent — it must exist and be checked.
- **1024px (laptop).** Assistant becomes a side panel (from
  `lg`, not `xl`). Report content `max-w-5xl`. KPI strip 5
  columns. The 1024–1279px range must get the desktop treatment,
  not the mobile sheet.
- **1280px+ (desktop).** Persistent sidebar (kept from AppShell),
  main investigation workspace, assistant in the right-hand panel.
  Sticky verdict bar. Evidence explorer full-width at the foot.

Verify live at 360 / 768 / 1024 / 1280 / 1440px. Structural CSS
checks are not verification.

## 7. Component inventory

- **Keep as-is:** design tokens (`globals.css`); `next.config.ts`
  rewrites; `lib/api|types|format|utils`; `ui/*` primitives;
  `EvidenceExplorer` data model; `AppShell` skeleton;
  `HealthStatus`; `MintForm` validation + demo-token affordance;
  `AssistantPanel` session/tool-call/evidence/fallback logic.
- **Rebuild:** `app/page.tsx` (hero + compact recent list);
  `ReportView.tsx` / `InvestigationPage.tsx` (single-scroll
  narrative, KPI strip, findings with inline evidence, pool rows,
  walk checklist, coverage bar, composition strip);
  `AssistantPanel.tsx` (single instance, persistence, Markdown,
  copy/retry, timestamps, follow-up chips).
- **Delete:** the four explainer cards; the 24 scattered
  disclaimers (consolidated into one disclosure); the
  raw-Markdown dump (or one toggle); the per-pool/per-observation
  `Card` wrappers (cut bordered-box count by roughly two-thirds);
  stock SVGs from `public/` (`next.svg`, `vercel.svg`,
  `globe.svg`); the tab bar.
- **New:** `PoolCompositionStrip`, `WindowCoverageBar`,
  `KpiStrip`, `WalkChecklist`, `FindingEvidence` (inline evidence
  row) — small, single-purpose components, not a component library.

## 8. Inspiration — Framer shortlist, ideas only ($0)

Borrow composition ideas, never assets or code. Sable Data: the
answer-card + sources-list pattern maps to Findings with inline
evidence. Finboard: the dark dashboard shell with a quiet sidebar
maps to AppShell. Sightline: the reporting structure (Overview →
Reports → filterable tables) maps to the single-scroll narrative
with the evidence explorer as the final section. No template is
purchased, copied, or rebuilt. The founder has decided against
spending time choosing one — this direction is the design.

## 9. What not to do

No generic admin-dashboard template. No card-per-fact grid. No
tabs hiding the product. No decorative charts, gradients, neon, or
glassmorphism. No operations metadata (decimals, duration, call
counts) in the overview. No duplicated disclaimers. No safety or
risk score, no validated-signal claim, no invented figure. No
chart without a labelled time range and a completeness label.

## 10. How design quality is judged

Open a JOB investigation on desktop and on a phone. Within five
seconds a reader can say: what the token is, what its market did
in the first 24 hours, where its pools are, what the boundary
liquidity was and how solid that number is, and what is still
unknown — and can tap from any of those claims straight to the
evidence behind it. If that is true, the redesign did its job.
