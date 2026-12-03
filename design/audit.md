# Tailproof Frontend — Visual Audit (Step 1)

*Design initiative, Step 1. Audited 3 Dec 2026 against
`docs/FRONTEND_DESIGN_BRIEF.md` (founder brief, commit `08ac15b`).
Source: `web/` at HEAD `08ac15b` (the A1 redesign, commit
`6deea60`). All findings below are VERIFIED from the source files
named; where a claim concerns the live render rather than the
source, it is marked INFERRED.*

## Method and limitation

**Live-verification update (3 Dec 2026, 11:57–12:14 WAT).** Since
this audit was drafted, the main agent's live browser check of the
deployed app completed and its results are recorded in MEMORY.md.
The A1 redeploy HAS landed and the redesigned render is confirmed
live: hero input not in a card, sidebar with Compare — SOON,
features as a plain strip, no cards. Investigation `aa440eb7`
(JOB, completed 6.4s) shows the KPI strip, no tabs, the window
coverage bar ("999 trades retrieved of a 1,000-trade fetch cap"),
the pool composition strip, and JOB facts intact (price moved
$0.006365 → $0.005436 CURRENT, as expected for a CURRENT price;
FDV $5.3M moved with it; volume $53,796.66 and boundary
$131,859.82 EXACT unchanged). `/api/health`: postgres, ok,
CoinGecko 5,088/500,000. The source-grounded findings below are
therefore findings about a design that is live, not a local-only
build. **Screenshot gap remains:** no screenshots were captured
in this session (live-browser capture is not available to this
coordinator). A dedicated screenshot pass of home, investigation,
assistant and mobile widths should still be attached before
founder review; until then, claims about the deployed render rest
on the live check's textual record, not images.

What was read: `web/app/globals.css`, `web/app/page.tsx`,
`web/app/layout.tsx`, `web/components/AppShell.tsx`,
`web/components/InvestigationPage.tsx`,
`web/components/ReportView.tsx` (1,087 lines),
`web/components/AssistantPanel.tsx` (525 lines),
`web/components/MintForm.tsx`, `web/components/RecentInvestigations.tsx`,
`web/components/EvidenceExplorer.tsx`,
`docs/DELIVERY_2026-12-03_A1_B.md`, `docs/DESIGN_DIRECTION.md`,
`docs/PHASE_A_AUDIT.md` §7.

## What the current frontend is

The A1 redesign (3 Dec 2026) is a competent, honest, well-engineered
single-scroll report. It removed the P0 tab bar and card grid,
built a KPI strip, two div-bar visualisations (window coverage,
pool composition), findings with inline evidence, a single assistant
instance with transcript persistence, and Markdown replies. The
evidence model (sha256 refs, Solscan links), the honesty labels
(EXACT / PARTIAL / MEDIUM / UNKNOWN / CURRENT) and the "no score,
no safety claim" discipline are all real and must survive any
redesign.

The problem is not engineering. It is identity and composition:
nothing in the interface could only be Tailproof.

## Findings

### 1. Identity — a monochrome zinc document with one lime accent

- **Palette** (`globals.css`): ground `#0a0a0b`, surfaces
  `#121214 / #17171a / #1e1e22`, hairlines `#26262b`, type
  `#f4f4f5 / #a1a1aa / #71717a`, one accent `#a3e635` (dim
  `#84cc16`). No teal, no blue, no violet anywhere. The brief
  requires Obsidian depth (`#080B10` ground, blue-tinted surfaces
  `#101720`–`#1B2735`), a lime `#B8F36A` plus a teal `#63D7C4`
  secondary, and selective blue/violet data accents.
- **Zero gradients, by explicit decision** (`DESIGN_DIRECTION.md`
  §2: "Nothing glows. Nothing gradients. Nothing decorates."). The
  brief requires disciplined gradients as part of the identity
  (brand gradient, ambient hero, teal ambient, dark surface,
  chart-area). The current interface has no ambient treatment at
  all — no hero moment, no brand moment, no depth.
- **The single accent is overworked.** The same `#a3e635` is the
  eyebrow, the logo square, the primary button, the selection
  colour, the KPI qualifier, the spinner and the focus signal.
  One accent doing every job reads as a theme, not an identity.
- **No designed mark.** The wordmark is a lime rounded square with
  a letter (`AppShell.tsx:66`), the generic startup default. There
  is no logo, no brand gradient, no distinctive shape anywhere.
- **Verdict:** against the brief's bar — "premium Solana product,
  not another generic dark-themed AI dashboard" — the current
  frontend fails on identity first. It is indistinguishable from
  any dark admin template with the accent colour changed.

### 2. Typography — one family, one volume

- **One type family (Geist)** for everything; mono is reserved
  for addresses/hashes. No display typography step exists.
- **KPI figures are `text-2xl`** (`ReportView.tsx:458`), a
  documented deviation from the A1 spec's `text-4xl/5xl` — the
  five-column strip could not fit the longest figure
  (`$131,859.82`) at display size. The brief requires price,
  volume and liquidity to be "visually strong and easy to scan";
  at `text-2xl` in a narrow column they are not.
- **Every section label is the same** `text-xs uppercase
  tracking-widest` treatment. Headline (`text-4xl/5xl`) exists
  only on the home page. The report's sections all whisper at the
  same volume — there is no hierarchy of voice, only hierarchy of
  position.
- **Numbers are tabular but undifferentiated.** Figures, labels
  and body copy share weight and size; nothing in the report
  reads as a figure first.

### 3. Composition — the scroll is undifferentiated

- `ReportView.tsx` is 1,087 lines producing one long sequence:
  section label → hairline → `text-sm` rows, repeated eight
  times. Removing the boxes removed the clutter but also removed
  all rhythm — there are no focal moments, no elevation changes,
  no visual landmarks. A reader scrolling the report sees the
  same grey texture from top to bottom.
- **The verdict bar is not sticky.** `InvestigationPage.tsx`
  renders `ReportHeader` inline; nothing pins the verdict or
  freshness line. The one sentence that frames the whole report
  scrolls away (the A1 spec called for a sticky bar on desktop;
  it was not built).
- **The layout fights itself.** The KPI strip sits full-width
  above the grid (`InvestigationPage.tsx` comment: "the spec's
  five-column strip cannot fit in the narrow report column beside
  the assistant panel"), while the narrative below is squeezed
  into the column beside the 380px assistant. Header and body
  obey different widths for no visual reason.

### 4. Home — the hero is text, and metadata sits under it

- `page.tsx`: eyebrow → headline → subcopy → `MintForm` →
  a note reading "An investigation takes about 25 seconds live
  and uses roughly 17 CoinGecko calls." Operations metadata
  directly under the hero contradicts the brief's "figures first,
  metadata last" and the new brief's "the input is the focal
  point". (The figure is also stale: live runs cost 15 calls.)
- **The explainer cards were flattened, not rethought.** The
  four-item definition list (Identity / Pools / Market /
  Liquidity & evidence) is the same four-card content as a
  bordered strip. The page still explains the product in four
  labelled boxes instead of demonstrating it.
- **No brand expression.** No gradient, no ambient treatment, no
  mark, no visual moment — the most prominent visual element on
  the landing page is the lime eyebrow text.
- The page ends in a `<details>` disclosure ("How to read a
  Tailproof report"). Correct content, but the landing page's
  closing gesture is a collapsed disclaimer.

### 5. Investigation workspace — correct, weightless

- The two visualisations are thin div bars (`WindowCoverage`,
  `PoolCompositionStrip`) with text captions. They are honest
  and correctly labelled — and visually weightless: a 6px bar
  with a legend cannot carry the market or pool story.
- Pool rows are borderless `dl` grids; the measurable pool
  "expands", the other 16 stay one-line rows. There are no
  tables anywhere in the product, although the brief's
  investigation workspace is explicitly a place for "well-designed
  tables, compact data visualisations, timelines".
- Evidence is rows of truncated mono hashes with copy buttons —
  correct, and un-designed: the evidence explorer looks like a
  log dump, not a provenance system.
- The raw engine Markdown dump survives behind a toggle
  ("Engine output") — a developer artefact visible in the
  product's final section.

### 6. AI investigator — a chatbot panel, not an integrated capability

- `AssistantPanel.tsx` (525 lines) is a message list with an
  input pinned at the bottom, a fallback banner and a
  "via {provider}" tag. It is visually identical to any chatbot
  panel: message rows, input, send button. The brief's failure
  mode is explicit — "must feel integrated into the investigation
  rather than like a chatbot pasted onto a dashboard" — and the
  current panel is the pasted-on form.
- Tool/investigation activity is small text, not a designed
  state. There is no visual distinction between an answer and
  its underlying evidence beyond inline links. Follow-up chips
  exist but sit as plain buttons under the message.
- **Live finding (12:14 WAT check): the honesty chrome misleads
  in the failure state.** Every live reply is currently the
  deterministic fallback because Gemini returns HTTP 400 — yet
  the banner says "No language model is configured" when one IS
  configured but failing, and the failure preamble dumps raw
  truncated error JSON to the user. The banner copy describes a
  configuration state that is false, and the error presentation
  is a developer artefact, not a designed state. (The Gemini 400
  itself is being fixed in a separate workstream; the banner and
  error presentation are design work for the new identity.)
- **Live finding: the evidence reference count is wrong.**
  "Evidence refs (12)" is shown for 5 evidence files — the
  refs duplicate the files and omit the mint. The evidence
  presentation overstates what it references.
- Below `lg` the assistant is a sheet opened by a floating
  "Ask assistant" button (`fixed bottom-20 right-4`), which
  floats over report content.

### 7. Navigation — the generic SaaS admin shell

- `AppShell.tsx`: fixed `w-64` sidebar (`lg+`) with wordmark,
  nav (Investigate / Recent / About), a disabled "Compare —
  Soon" entry, a backend-status box at the bottom; mobile bottom
  nav. This is the standard admin-dashboard shell pattern — the
  brief explicitly forbids looking like "an ordinary SaaS admin
  panel".
- Disabled entries advertise missing features in the primary
  navigation instead of the IA being complete and quiet.

### 8. Data visualisation — no visual data language

- Beyond the two div bars, the product has no chart language at
  all. The market section is numbers in `dl` grids; the
  liquidity section is a checklist; the pool section is rows.
  Correct — and flat. (The absence of a price chart is correct:
  no OHLCV exists for this pool and none is synthesised.)
- The coverage bar's cap marker is a small tick; PARTIAL is a
  text label. The incompleteness is written, not drawn with any
  weight.

### 9. Responsive — the `md:` tier is thin, the FAB overlaps

- The A1 report itself admits the `md:` tier is thin (6 usages;
  the main switch is `lg`). At 768–1023px the user gets the
  mobile sheet plus the floating assistant button, not a tablet
  treatment.
- The floating button (`fixed bottom-20 right-4`) can overlap
  report content on short viewports. No 390px-specific treatment
  exists.

### 10. Interaction and polish — static

- Transitions are hover colour changes and a chevron rotate.
  Skeletons are plain grey blocks; the running state is a spinner
  plus a paragraph; there is no purposeful animation, no
  focus-visible design beyond defaults, no tooltips, no
  press/active states of note. The product feels static, not
  responsive and polished.
- **Live finding (12:14 WAT check): the running state has no
  timeout, no error and no recovery.** Investigation `dc65ba55`
  showed "Investigation running…" for 15+ minutes (the page
  states ~25 seconds), with no error and the assistant disabled;
  a retry of the same mint completed in 6.4s. Whatever the
  backend cause (under investigation separately), the interface
  offers a stuck user nothing: no elapsed-time honesty, no
  "this is taking longer than expected", no retry affordance, no
  way forward except leaving. A designed loading state must
  account for the hung case, not only the happy path.

## What is fine and must survive

- The honesty label system (EXACT / PARTIAL / MEDIUM / UNKNOWN /
  CURRENT) and its consistent placement next to the figure it
  qualifies.
- The evidence model: write-once entries, sha256 refs, Solscan
  links, copy affordances.
- The single-assistant-instance architecture and transcript
  persistence.
- The `next.config.ts` rewrites, the typed API contract, the
  "no horizontal overflow" rule, the "missing = Unknown, never
  zero" discipline.
- The engine and backend: untouched by this initiative.

## Audit verdict

The A1 frontend is a competent, honest, well-engineered report
viewer. It is also, in the founder's words, unsatisfactory in its
entirety — and the source supports that judgement: the problems
are identity-level (one accent on monochrome zinc, no mark, no
gradient, no brand moment) and compositional (undifferentiated
scroll, no hierarchy of voice, a layout that fights itself, a
chatbot panel, an admin shell for navigation). These are not
fixable by adjusting the existing components; they require the
new identity this initiative is producing. Steps 2–3 address
exactly this: reference principles first, then three real
directions to choose from.
