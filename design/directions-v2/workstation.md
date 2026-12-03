# Tailproof — Direction 3 of 3: "Restrained Workstation" (Linear + GitHub)

Companion notes for `workstation.html`. Proposal only — the founder's selection
resolves every conflict. No commits made; the coordinator commits.

## Deliverable

- `design/directions-v2/workstation.html` — self-contained, no JavaScript, no
  external dependencies (system font stack with Geist first; renders offline).
- `design/directions-v2/workstation.md` — this file.

## References examined (3 Dec 2026)

1. **Linear — The Linear Method**, `linear.app/method` (opened; text fetch
   returned only the contents index — JS-heavy page, body prose not retrievable).
2. **Linear keyboard model** — Linear's own docs as quoted in independent
   research notes (Modbot research file citing `linear.app/docs`; Descript's
   internal Linear guide on `linear.app/now`): `⌘K` command menu, `J`/`K` move,
   `X` select, `Enter`/`O` open, `Space` peek, `F` filter, `/` search, `?`
   shortcut sheet, `G`-chords, `Esc` close. No single official shortcuts page
   exists; the in-app `?` sheet is canonical.
3. **Linear design-system spec (secondary, derived)** —
   `github.com/jhoetter/sonaloop-research/spec/linear-design-system.md`,
   extracted from real Linear screens curated on Mobbin. Token values treated as
   indicative, not official: dark bg `#101113`, sidebar `#0d0e10`, 13px base UI,
   34px list rows, 6/8/10px radii, one restrained indigo accent.
4. **Linear UI teardown (secondary)** — `uigrammer.com/teardowns/linear/`:
   ~232px sidebar, 2px accent bar on the active item, issue rows with leading
   status glyph + ID + title + right-side cluster.
5. **GitHub Primer — colour foundations**, `primer.style/foundations/color/`
   (read directly): functional tokens — `fg.default #1f2328`, `fg.muted #59636e`,
   `fg.accent #0969da`, `bg.muted #f6f8fa`, `border.default #d1d9e0`,
   primary green `#1f883d`, focus `#0969da`.
6. **GitHub Primer — typography foundations**,
   `primer.style/foundations/typography/` (read directly): hierarchy by weight
   and colour, not colour as primary emphasis; ~80-char line length;
   left-aligned ragged right; rem tokens on a 4px grid.
7. **GitHub product patterns** (from Primer docs + published teardown analyses):
   14px base, weight steps 400→600, 20px titles, 12px meta, 6px radius, 1px
   borders, system sans for chrome, mono for code/SHAs/paths, green = primary
   constructive action, blue = links/focus. No Primer code copied; licence not
   re-verified in this pass — patterns only.

## What could NOT be accessed

- The **Linear app itself** (logged-in workspace, issue list, palette, detail
  rail) — requires an account and a live browser; this subagent has neither.
- **github.com logged-in UI** — no live browser, no login. Patterns come from
  Primer's public docs and teardown analyses, not direct inspection.
- Linear's **in-app `?` shortcut sheet** (canonical list, inside the app).
- Linear's **official design tokens** — Linear publishes none; §1 values are
  Mobbin-derived (secondary).
- **Screenshots** of either product — none captured, none embedded.

## Patterns adapted (specific, not descriptive)

- **Left rail + command palette navigation (Linear):** 232px rail, group labels,
  selected row marked by a 2px lime bar (never a filled background); `⌘K`
  palette as the fast path to a token, a section, or an assistant question.
- **Issue-list-style tables (Linear/GitHub):** one row per pool / evidence entry /
  investigation; hairline separators, no zebra striping, hover-only emphasis,
  row expansion in place (`<details>`), numeric columns right-aligned with
  tabular numerals, shared linked selection across pool table / liquidity /
  evidence.
- **Keyboard-first model (Linear):** `J`/`K` move, `Enter` expand, `X` select,
  `Space` peek, `/` filter, `G I` / `G H` go-to chords, `?` sheet, `Esc` close.
- **One restrained accent (Linear + Primer):** lime `#B8F36A` for the primary
  action, the selected marker, and the measurable mark/segment only.
  EXACT and the other classification qualifiers are ink text with a dot.
  Links are ink + underline, not lime. Colour otherwise
  appears as small text labels/dots.
- **Status as small text labels, not badges (both):** "Measurable" / "Not
  measured" / EXACT / PARTIAL / UNKNOWN as text with a dot; UNKNOWN never wears
  the error colour (G16 fix).
- **Hairlines instead of cards (Primer):** 1px borders do the structural work;
  4px radius on controls, 0 on rows; no shadows, no glow, no gradients.
  Selection is a 2px lime marker with ink text, never a fill.
- **Functional colour tokens (Primer):** semantic values kept from the brief,
  applied by information state only — never token safety, never a verdict.
- **Docked assistant (Linear detail rail / GitHub right sidebar):** assistant as
  a docked right panel with citations and a quiet tool-activity line — never a
  floating bubble; standalone full screen on mobile (settled decision).

## JOB facts used (exactly as documented; nothing invented)

Token JOB, mint `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`; pool
`HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8` (PumpSwap), created
2026-10-27T19:13:28Z; 17 pools — pump.fun 9, manifest 3, Meteora DAMM v2 2,
PumpSwap measurable 1, Orca 1, Meteora 1; boundary liquidity $131,859.82 EXACT;
market 999 trades PARTIAL, $53,796.66 (lower bound); identity MEDIUM;
R = 7.257, no flag (threshold R > 50), no validated Signal A outcome; coverage
caption verbatim "Coverage beyond the cap is unknown, not zero."; investigation
`aa440eb7c9ec487884b20011717af3f9` (JOB, completed); T = 2026-10-28T19:13:28Z
(creation+24h, arithmetic); rules v2026-12-03.3; D-19 measurement scope.
Price, FDV, reserve, boundary-tx hash, evidence filenames/SHA-256, walk values
and the 16 non-measured pool addresses are shown as Unknown or "in the engine
record" — never invented, never zero-filled. Six settled decisions all applied
(see §9 of the HTML).

## Token / D-31 conflicts (founder to resolve; see §9 of the HTML for the table)

- **COMPLIES:** lime accent `#B8F36A` kept as the single accent (value
  unchanged); semantic colour values kept exactly; $0 / no engine change /
  mock-only; D-31 points 1, 3–7, 9, 10; all six settled decisions; pending
  segment-colour mapping NOT applied. **Audit revision, 3 Dec 2026:**
  lime's *application* narrowed (primary action + selected marker +
  measurable mark only; EXACT/VERIFIED tags now ink, links now ink +
  underline) — an accent-application change, flagged here and in §9 of
  the HTML, not made silently. No new conflict is introduced.
- **CONFLICTS:** neutrals depart from obsidian blue-grey to neutral grey
  (`#0E0F11` family); text values dimmed/neutral; **teal removed entirely**;
  blue/violet data accents removed (blue survives only as the info semantic
  value); **all gradients removed**; no hero/landing headline (home is the
  workbench); 13px tables / 12px meta sit at the floor of the brief's "avoid
  tiny typography" rule (flagged tension); D-31 point 2 ("keep palette/tokens")
  is therefore not met on palette — composition is rethought as instructed,
  palette is not kept.
- **If selected**, the founder is approving a neutral-grey, gradient-free,
  single-accent identity against the approved obsidian + lime + teal brief. The
  direction's structure (rail, palette, tables, docked assistant) could be
  re-skinned onto obsidian tokens instead — a separate decision, not done
  silently here.

## How it differs

- **From a dense terminal direction:** no amber-on-black, no function-key
  chrome, no ticker marquee, no flashing/streaming values, no dockable or
  floating panes, no red/green performance palette. Density is *reading*
  density (more of the report visible), not *monitoring* density. Nothing moves
  unless the user acts.
- **From a light editorial direction ("The Dossier"):** no serif display type,
  no paper/ink document feel, no margin rail of marginalia, no folio numerals,
  no editorial cover. Dark workstation grey, system sans at 13–14px, lists of
  items to act on — a tool, not a document. The assistant is a docked panel,
  not a margin note that can talk.

## Scope respected

Worked only in `~/workspace/tailproof-product-ux` (branch `redesign/product-ux`,
HEAD `e6a2478`). No changes to `web/`, `backend/`, `src/`, `docs/`,
`design/refined/`, or any earlier direction file. Nothing cherry-picked or
reused from the reverted `18d424f` work or `redesign/frontend-v2`. No live
CoinGecko or Gemini requests. No Framer. No commits. Audit corrections
(3 Dec 2026, see below) were made in `~/workspace/tailproof-v2-audit`, a
fresh worktree from the same branch HEAD (`7ee5ec6`).

## Pattern audit + corrections (3 Dec 2026, founder instruction ~16:01 WAT)

The founder will not approve any of the three v2 directions unchanged: the
suspect was AI-generated-interface conventions (sidebar + top bar + content
cards; large rounded containers; repeated metric tiles; green highlights on
everything; generic section headings and badges; a predictable dashboard
layout). Verified against this file and its renders:

- **Confirmed — the suspect layout, literally.** The shell is a 232px left
  rail + top bar + content + docked assistant — the founder's first suspect
  item, present as drawn. It is a legitimate Linear/GitHub structure, and
  the direction's navigation (rail + ⌘K + section jump list) is genuinely
  good — but it is also the single most recognisable AI-dashboard shape.
  **Not removed:** the founder's instruction was to correct the patterns,
  not to generate a fourth direction, and the rail is this direction's
  identity (removing it would make it a different direction). **Corrected
  instead:** the layout's two most dashboard-like behaviours — the top bar
  no longer duplicates the rail's actions, and selection no longer fills
  rows. The founder judges whether the rail itself survives selection.
- **Confirmed — lime on everything.** `a{color:var(--ws-accent)}` made
  every link lime, against §2's claim that lime is used "for the primary
  action, the selected marker, and the EXACT qualifier only". Lime was also
  on the wordmark dot, the document title's dash, the EXACT/VERIFIED tags,
  the "Proposal status" label (warning, in the same splash family), and the
  selected row's fill. **Corrected:** all links are ink + underline;
  EXACT/VERIFIED tags are ink text with a dot; wordmark dot and title dash
  are faint; status label is ink. Lime now marks exactly three things:
  the primary action, the selected marker, and the measurable mark/segment.
  The word carries the classification, not the colour.
- **Confirmed — selected rows were filled cards-in-miniature.** The rail's
  selected row, the palette's selected row, and the open pool row all
  carried a background fill + 6px radius + (for the rail) a lime bar —
  radius + tint + border reading as a card. **Corrected:** no fill and no
  radius on any selected row; the marker alone (2px lime bar in the rail,
  inset 2px bar in the palette) plus ink text. Hover fill is kept: it is
  transient, and both references use it.
- **Confirmed — radius + tint on the search box and the palette.** The rail
  search box (border + 6px radius) and the 600px palette overlay (10px
  radius) read as rounded containers. **Corrected:** search field radius 0;
  palette overlay 10→4px; buttons/inputs/chips 6→4px; rows 0. The 26px
  phone frame radius is the device mockup, not a UI container — kept.
- **Confirmed — the top bar duplicated the rail.** "Ask assistant" (ghost)
  + "New investigation" (primary) sat in the top bar while the rail already
  carried "＋ New investigation" — two action rows, one of them redundant.
  **Corrected:** both buttons removed from the top bar (in both the §3
  shell mock and the §4 workspace); the bar is now breadcrumb + the
  investigation state in plain text, and the state no longer duplicates in
  the investigation header.
- **Not present (suspect list checked, not found):** no content cards
  (hairlines separate sections); no repeated metric tiles (key figures are
  a definition-list table); no gradients, no glow, no hero. The assistant
  is a docked panel with citations and a quiet tool line — plain paragraphs,
  not chat bubbles — on desktop and as a standalone mobile screen.
- **Token/D-31 flags updated:** §9's accent row records the narrowed lime
  application (value unchanged). No new conflict is introduced; the
  neutrals/teal/gradient conflicts stand as before for the founder's
  selection. The pending segment-colour mapping is still not applied.
