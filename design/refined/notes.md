# Refined Direction 1 — Obsidian Lime: notes

Prototype for founder approval. Design refinement stage, NOT implementation.
Branch: `design/direction-1-refined`, from `design/directions` HEAD `41986cc`.
Base: `design/directions/obsidian-lime/index.html` (unchanged). Borrowed from:
`design/directions/terminal-graphite/index.html` (Direction 2) and
`design/directions/daylight-ledger/index.html` (Direction 3).
Output: `design/refined/obsidian-lime/index.html` (self-contained, no `<script>`).

## What changed vs Direction 1, per requirement

1. **Identity** — Obsidian Lime palette, dark research environment, lime brand
   accent, restrained teal evidence accent: unchanged. No new colours except
   the segment resolution below (token hues only, via opacity). No new
   decorative effects; gradients as in Direction 1.
2. **Landing** — Direction 3 editorial layout. Eyebrow added
   ("Solana · Evidence first · No safety scores"); hero spacing increased;
   the three question chips became a three-column question grid, each with a
   one-line answer preview drawn from the JOB report; Recent investigations
   reads as a ledger row (name, mint, MEDIUM + Liquidity EXACT chips, date,
   "Read the report →"); the page now closes with a verdict footline.
   No decorative statistics cards; still one real investigation only.
3. **Workspace** — Direction 3 rhythm + Direction 2 structure. The verdict
   is a lead paragraph (18px, hairline below) instead of a boxed card. The
   six KPI cards became a ruled six-figure strip (Direction 3's ruled strip),
   boundary liquidity first (Direction 2's order), values 20px. Section
   titles 18px → 21px, section spacing 28px → 36px, findings 16px → 18px
   padding with 1.65 line-height. Identity and Liquidity key/value grids
   became Direction 2 hairline key/value rows. The unknowns cards became a
   plain "?" list (Direction 2). No content dropped.
4. **Technical tables (Direction 2)** — the walk checklist is now a
   Check / Result / Evidence table with Direction 2's precise status
   language (CONFIRMED, COMPLETE · 584 rows examined, 0, 1.45%). The
   evidence list is now a dense table: Ref / Entry (filename) / sha256 /
   Size / Retrieved (UTC), measurable-row highlight borrowed from
   Direction 3. New: the full 17-pool table (Pool / Pair / Program /
   Created (UTC) / Status), measurable row highlighted in lime-surface.
   All 17 rows and all 5 evidence rows verified against
   `evidence/product_demo/check-job.json` (addresses, pairs, programs,
   created times, filenames, sizes, timestamps, hash truncations).
5. **Readability (Direction 3)** — whitespace, typography hierarchy,
   editorial discipline: standfirst-style hero copy, section subs, chart
   captions under both bars, ruled (not boxed) sections, larger section
   titles, lead verdict paragraph, landing footline. Long reports stay
   comfortable without losing information.
6. **Assistant** — Direction 1 layout kept (report left, panel right).
   Direction 3 readability: 20px gaps between turns (was 16px), roomier
   bubbles (14px/16px padding, 1.65 line-height), "Try asking" label on
   follow-ups. Relationship with the report strengthened: the panel header
   now names its source — "Answering from: JOB report · 5 evidence entries
   [E1]–[E5] · rules 2026-12-03.3 · checked 2026-12-03T07:51:47Z".
   "Report-grounded" tags and [E1]–[E5] refs kept everywhere.
7. **Mobile (360px)** — three phones, not two: landing, complete
   investigation, and the assistant as its own full-screen sheet
   (Direction 1 embedded the assistant as a sheet at the bottom of the
   investigation phone; it is now a standalone third phone). Pool and walk
   tables collapse to labelled rows (Direction 2's mobile pattern, scoped
   to `.phone` so it applies at any viewport) instead of being squeezed.
   Long addresses still truncate with a copy affordance. Render-checked:
   no element extends beyond its phone/frame (see Verification).
8. **Product truth** — every figure, classification, uncertainty and
   limitation preserved from Direction 1: identity MEDIUM; 17 pools
   (1 measurable, PumpSwap JOB/SOL); market 999 trades PARTIAL page-capped,
   $53,796.66; boundary liquidity $131,859.82 EXACT under rules 2026-12-03.3,
   T = 2026-10-28T19:13:28Z; no validated Signal A outcome; no safety/risk
   conclusion; no numeric score; "Absence of evidence is not evidence of
   safety" kept. No UNKNOWN or PARTIAL softened; nothing invented.

## Segment-colour resolution (OPEN FLAG — for founder approval)

Six muted colours in Direction 1 sat outside the brief's token list.
Resolved INSIDE the token list as opacity variants over the dark surface
(opacity changes lightness, not hue — no new hue introduced):

| Segment (pools) | Old colour | New token colour |
|---|---|---|
| pump.fun bonding curve (9) | #3A2E4A | violet #A78BFA at 45% opacity |
| manifest (3) | #2E4A5A | cool blue #79AFFF at 55% opacity |
| Meteora DAMM v2 (2) | #4A3A2E | teal #63D7C4 at 55% opacity |
| PumpSwap — measurable (1) | lime (unchanged) | lime #B8F36A at 100% |
| Orca (1) | #2E4A3A | success #54D69A at 60% opacity |
| Meteora (1) | #4A2E3A | warning #F2B85B at 60% opacity |
| Coverage-bar cap hatch | #8a6a2e | warning #F2B85B at 90% / 22% opacity |

Rationale: the measurable pool stays full-strength lime so it keeps its
meaning; the largest segment (pump.fun, 9 of 17) is the most muted.
The cap hatch uses the warning hue because the cap means "incomplete" —
exactly what warning marks elsewhere. The mapping is also shown in the
specimen's "Pool-composition segments" swatches. No segment genuinely
required a colour outside the tokens.

## Judgement calls (not founder decisions)

- **"D-19 Route C scope" → "measurement scope"** (4 places in Direction 1:
  finding F2, pool note, unknowns, mobile unknowns line; plus the pool-table
  status strings). Per the hard constraint (no decision IDs in user-facing
  copy). The scope definition itself is preserved verbatim
  ("Raydium AMM V4 / PumpSwap SOL-quote only"). The source record
  (`check-job.json` `not_measured_reason`) still uses "D-19 Route C scope";
  the change is presentation only. Founder to confirm the wording is
  acceptable, or restore the ID.
- **"pools_complete: true" → "discovery complete"** (§04 heading). Same
  meaning in plain language; the raw field name is not user-facing copy.
- **KPI label "Boundary liquidity · at T" → "Boundary liquidity"**
  (workspace strip + assistant pane). The sub still carries the T, and the
  shorter label avoids wrapping in the six-column strip.
- **Mobile assistant is a third standalone phone** (see req. 7 above).
- **Evidence hashes**: kept Direction 1's truncations (base authority);
  filenames, sizes and retrieved timestamps added from Direction 2 and
  verified against `check-job.json`. E3/E5 note kept, plus Direction 2's
  clarification that the two p2 pages are 2-byte empty pages, recorded as
  retrieved, not as missing.
- **Coverage caption**: Direction 2's three-part caption replaced
  Direction 1's second caption span; the displaced clause ("Coverage beyond
  the cap is unknown, not zero") was restored verbatim in the note below
  the bar, so no disclosure was lost.

## Verification (run by the builder, 3 Dec 2026)

- **Leak sweep** on the refined file — all 0: "backend ok", "gemini",
  "deterministic", "coingecko" (any case), "CoinGecko calls", "v0.1.0",
  "D-19", "engine". (Direction 1 base had "D-19" ×4; now 0.)
- **Clone guard** — all 0: #c7f284, #C8F56A, #F5BD00, #F54B00, #6E45FF,
  #00FFA7, #09C385, #122927.
- **Out-of-token hexes** — all 0: #2E4A3A, #2E4A5A, #3A2E4A, #4A2E3A,
  #4A3A2E, #8a6a2e.
- **HTML validity** — parsed with Python `html.parser`: no errors, no
  unclosed tags, no stray closes, 0 `<script>` tags, `<!DOCTYPE html>`.
- **Structure** — 4 `.frame` (3 desktop screens + mobile container),
  3 `.phone`, 1 `.specimen`, 51 `data-label` attributes (collapsed tables).
- **Data** — all 34 pool-table rows (17 desktop + 17 mobile) and all 5
  evidence rows verified against `check-job.json`; key phrases
  ("absence of evidence is not evidence of safety", "no signal validated",
  "no numeric score", "no risk conclusion") all present at Direction 1
  counts or above (only additive repetitions from the new screens).
- **Render check** (Playwright, Chromium, 1600px viewport, 2×) —
  `renders/refined-obsidian-lime/`: desktop-1/2/3, mobile-1/2/3,
  specimen-1, plus clean clips (coverage bar, AI panel head, mobile
  investigation top, mobile boundary KPI). Overflow audit: no element
  extends beyond its phone/frame; the 12 flagged entries were
  `display:none` table headers (width 0), i.e. false positives. Two
  post-render polish fixes applied and re-verified: the mobile boundary
  timestamp now breaks only at the date/time boundary, and the
  "Answering from" provenance line no longer breaks mid-token.
- **Known capture artifact (not a file defect)**: the page-level sticky
  topbar renders mid-frame in full-element screenshots (it stays pinned
  to the viewport while the element is captured). Direction 1's renders
  have the same artifact; the file itself is unaffected. Clean clips
  with the topbar hidden confirm the underlying regions render correctly.

## Open flags for the founder

1. Segment-colour mapping above (exact old → new) — approve or amend.
2. "measurement scope" wording in place of "D-19 Route C scope" — approve
   or restore the ID.
3. Nothing in this prototype is approved, live, or implemented — it is a
   static mock for final approval before any frontend work.
