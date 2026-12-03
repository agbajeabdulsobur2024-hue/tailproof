# Tailproof — Three Visual Directions (Step 3)

*Design initiative, Steps 1–3. Branch `design/directions`, worktree
`~/workspace/tailproof-design`. Read the founder brief first:
`docs/FRONTEND_DESIGN_BRIEF.md` in the main repo. Steps 4–6
(design system, prototype, production replacement) start ONLY
after the founder chooses a direction.*

## How to review

Open each `index.html` directly in a browser. Each file is one
self-contained static page (CSS inline, no JavaScript) containing
four screens: **(a)** landing/home, **(b)** investigation
workspace, **(c)** AI investigator, **(d)** mobile treatment in
360px frames — plus a specimen block (palette swatches with hex,
gradients, typography) at the top.

All three directions use the SAME real data — the JOB
investigation (`evidence/product_demo/check-job.json` in the main
repo): DogWifJob / JOB, identity MEDIUM, 17 pools (1 measurable),
999 trades PARTIAL $53,796.66, boundary liquidity $131,859.82
EXACT, price $0.006365 CURRENT, FDV $6.24M CURRENT. No figure was
invented. The only charts are the window-coverage bar and the pool
composition strip, each labelled with measure, time range, coverage
and completeness. No price line chart exists in any direction —
no historical price series exists for this pool. The current
reserve ($281,282.80) appears only with its UNRELIABLE warning,
never as a KPI. Semantic colours mark information states only,
never token safety. The AI screens are labelled static design
mocks, not claims of live behaviour.

## Direction 1 — Obsidian Intelligence + Electric Lime + Subtle Teal

**File:** `obsidian-lime/index.html`

The brief's preferred starting direction, built to its exact
tokens: obsidian field `#080B10/#0B1017`, electric lime `#B8F36A`,
subtle teal `#63D7C4`, disciplined gradients (brand, ambient hero,
teal ambient, dark surface, chart area). Lime is kept scarce by
rule — brand gradient for headline moments, lime KPI only for
boundary liquidity; teal is evidence and navigation.

**What it trades off:** warmth and approachability for authority
and restraint. The workspace feels like a forensic instrument, not
a consumer app, and asks more of a first-time visitor. Note the
reference study's hardest constraint: Jupiter already owns
lime-on-black in the Solana user's mind — this direction answers
it by giving lime one strict meaning (the finding / the primary
action) and teal a second (verified evidence), with a restraint
Jupiter does not have.

## Direction 2 — Terminal Graphite

**File:** `terminal-graphite/index.html`

A professional financial terminal: dense, tabular, hairline-ruled,
flat. JetBrains Mono carries every figure, label, address and table
cell; Inter speaks only for prose. One cool accent only — ice cyan
`#67E8F9` — on graphite `#07090C`–`#161D27`. No gradients, no glow,
no lime, no teal, no violet. Real 17-pool table, walk as a
checklist table, evidence as a sha256 table, AI pane as a mono log
with an explicit tool-activity line.

**What it trades off:** warmth and approachability for precision
and scan speed. Density rewards repeat use and punishes casual
browsing. First-time users get no decorative reassurance — only
the evidence, the gaps, and the exact words for both.

## Direction 3 — Daylight Ledger

**File:** `daylight-ledger/index.html`

A light, editorial ledger: paper `#F6F7F9/#FFFFFF`, ink `#0C1218`,
serif display headlines (Source Serif 4), deep lime `#4D7C0F`
used sparingly, hairline rules and whitespace instead of boxes.
The single restrained gradient appears only on the primary button
and logo mark. The only light-theme direction — it proves the
Tailproof identity works in daylight and reads well in bright
environments.

**What it trades off:** the dark directions' density and drama for
air and legibility. Slower, more deliberate reading, fewer figures
per screen, structure carried by rules rather than colour or
cards. It is the most distinct from the current product and from
the Solana dark-dashboard norm.

## Supporting work (Steps 1–2)

- `../audit.md` — visual audit of the current (A1) frontend:
  source-grounded findings, updated with the live verification
  results (redeploy confirmed live 3 Dec 2026, 11:57–12:14 WAT).
- `../reference-study.md` — Jupiter, Meteora, Birdeye, Nansen:
  principles worth learning, explicit do-not-borrow lists, and an
  honest record of what text-fetch inspection could and could not
  establish.

## Open items for founder review

1. **The direction choice.** That is the decision this
   deliverable exists for.
2. **Screenshots of the current deployed app** are not attached:
   live-browser screenshot capture was not available to this
   session. A dedicated capture pass (home, investigation,
   assistant, mobile widths) should accompany the review.
3. **Live 360px render check outstanding** for all three
   directions: no-overflow was verified by CSS audit only (no
   headless browser in this environment). Render each file at
   360px before treating mobile as verified.
4. **Reference colours/type/motion** from Jupiter and Meteora need
   live-browser verification before any direction cites exact
   token values from them — the reference study labels these
   INFERRED or UNKNOWN.
