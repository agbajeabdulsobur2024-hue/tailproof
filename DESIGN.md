# DESIGN.md — Tailproof design and frontend implementation rules

Canonical reference for how Tailproof's user interface is built. These
rules are **mandatory** unless explicitly superseded by a founder
decision. They were approved by the founder on 9 December 2026
("WRITE ALL SEVEN", plus the additional rule 8 below) and record the
design corrections from the landing-page polish of 8 December 2026.

Scope: the rules below govern the landing page directly and, where
stated, the wider web application (`web/`). Where a rule says
"landing page", it applies to `web/app/page.tsx` and the global footer
in `web/components/AppShell.tsx`. Nothing here changes Signal A, the
frozen manifest, D-19 eligibility, Route C, or the evaluator.

Related governing material, not repeated here:

- **Motion** is governed by the emil design-engineering skill
  (exact transition properties, 160–200 ms ease-out, press feedback,
  reduced-motion, hover gating) — see [Interaction](#interaction).
  The repo already carries the `--ease-out-strong` token
  (`cubic-bezier(0.23, 1, 0.32, 1)`, `web/app/globals.css`); use it,
  do not re-derive it.
- **Type scale and tokens** are specified in the Precision spec
  (section heading 18 px, body 14 px/1.6); this document does not
  restate them.
- Enforcement: `web/scripts/check-design-transitions.sh`, wired into
  `npm run lint` (see [Enforcement](#enforcement)).

## Surfaces

### 1. Unlike content never shares a uniform grid of identical cards

Landing surfaces never use a uniform grid of identical cards for
unlike content; each block gets the structure its job needs
(sequence → list, statement → columns, figure → figure card,
routing → rows).

**Why:** identical boxes make unlike content look generated and hide
which block matters.

### 2. A sequence of steps is an ordered list, never boxes

A sequence of steps is an ordered list with hairline rules and mono
numerals, never boxes.

**Why:** steps represent a sequence, not independent features;
ordered lists, hairline separators and monospaced numerals
communicate progression and hierarchy; boxes incorrectly suggest
equal, independent items.

### 5. A card that routes to two destinations splits into one row per destination

A card that routes to two destinations splits into one row per
destination, each with its own scope line and link.

**Why:** each destination represents a distinct route and scope;
separate rows make the choices immediately understandable and
independently actionable.

## Interaction

### 3. Non-interactive elements get no hover state

Elements that are not links or buttons get no hover state.

**Why:** hover states communicate affordance; if an element cannot
be clicked or activated, it should not visually suggest that it can.

**Clarification:** this does **not** prohibit keyboard focus
indicators or appropriate hover states on actual interactive
elements. Hover colour feedback on a link, button, tab, checkbox or
clickable row is allowed — and is the only thing the grandfathered
`transition-colors` baseline covers (see
[Enforcement](#enforcement)).

### Motion (emil — governing, not re-derived here)

The emil design-engineering skill governs motion. In brief, as
already applied to the landing page:

- **Specify exact transition properties.** Never `transition-all`
  and never the vague `transition-colors` for new code; name the
  property, e.g. `transition-[color]`, `transition-[background-color,transform]`,
  `transition-transform`.
- **Duration 160–200 ms with the strong ease-out** (`--ease-out-strong`,
  `cubic-bezier(0.23, 1, 0.32, 1)`); press feedback 100–160 ms.
- **Press feedback on buttons:** `active:scale(0.97)` (range 0.95–0.98).
- **Reduced motion means fewer and gentler animations, not zero:**
  keep opacity and colour transitions that aid comprehension; remove
  movement and position animations (`motion-reduce:transition-none`
  on transforms, `motion-reduce:active:scale-100` on press feedback;
  `prefers-reduced-motion` guard for smooth scrolling in
  `web/app/globals.css`).
- **Gate hover animations** behind `@media (hover:hover)` — touch
  devices trigger hover on tap, causing false positives.

New motion that breaks any of the above is a defect, not a style
preference. The lint check in [Enforcement](#enforcement) catches
the two vague transition utilities at the source.

## Copy

### 4. One fact appears in exactly one place

One fact appears in exactly one place on the landing page.

**Why:** duplicated copy reads as filler and lets the two copies
drift apart.

### 6. Footer (and nav) links only to routes that ship in the build

Footer (and nav) links only to routes that ship in the build.

**Why:** an invented link is a dead end presented as navigation.

### 7. The footer claims only capabilities Tailproof has

The footer claims only capabilities Tailproof has; the honesty line
(no trade execution, no safety score, no Signal A claim) stays.

**Why:** stating limits is the product's evidence-led identity, not
a footnote.

### 8. No content merely to fill visual space

Do not introduce new landing-page content merely to fill visual
space. Every section must communicate something distinct and useful.

**Why:** a section that exists only to fill space communicates
nothing; every section must earn its place by saying something
distinct and useful. (This rule was added by the founder with the
"WRITE ALL SEVEN" decision, 9 December 2026.)

## Enforcement

### Lint check: no new `transition-colors` / `transition-all`

`web/scripts/check-design-transitions.sh` (run by `npm run lint`,
and therefore by the frontend-validation CI job on any pull request
touching `web/**`) forbids `transition-colors` and `transition-all`
in `web/app/**` and `web/components/**`, **beyond a grandfathered
baseline**. It fails loudly if:

- any file contains more `transition-colors` occurrences than its
  baseline count;
- `transition-colors` appears in a file outside the baseline;
- any `transition-all` appears anywhere in the two trees (baseline
  zero).

Removing a baseline occurrence is always allowed; adding one is
never allowed without a founder decision that updates the baseline
in this document and in the script together.

### Grandfathered baseline — 14 sites, all on interactive elements

Verified on `origin/main` (`90ede9c`) by `git grep`. Every site is
hover colour feedback on an element the user can click or activate,
which rule 3 explicitly allows. No site is on a non-interactive
element, and none is in `web/app/page.tsx` (the landing polish
removed them there).

| File | Sites | Element (all interactive) |
| --- | --- | --- |
| `web/components/AppNav.tsx` | 2 | Desktop nav link; mobile nav link |
| `web/components/HistoryList.tsx` | 2 | Compare-select checkbox button; investigation row link |
| `web/components/RecentInvestigations.tsx` | 1 | Investigation row link |
| `web/components/ReportView.tsx` | 2 | Verdict / Evidence tab triggers |
| `web/components/SpineRail.tsx` | 2 | Section-nav button; jump-strip button |
| `web/components/UnderstandVerify.tsx` | 1 | Understand / Verify mode toggle button |
| `web/components/ui/button.tsx` | 1 | Button primitive |
| `web/components/ui/telemetry.tsx` | 3 | Button primitive; CopyHashPill button; copy icon inside that button |
| **Total** | **14** | `transition-all`: 0 |

The three `web/components/ui/telemetry.tsx` sites are recorded
technical debt (removal candidates: replace the vague
`transition-colors` with exact properties per the motion rules
above). They are **not** fixed by the lane that introduced this
document; removal is a separate change that lowers the baseline
counts here and in the script.

### What this document does not do

- It does not authorise new landing-page content, new routes, new
  capabilities, or any change to what Tailproof claims. Rule 8 and
  rule 7 forbid exactly that without a separate founder decision.
- It does not change any component. The baseline sites stay as they
  are until their removal is separately approved and landed.
