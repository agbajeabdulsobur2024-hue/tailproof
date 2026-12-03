# Tailproof — Design Direction 2 of 3: "Editorial Report" — Notes

Companion to `editorial.html` (self-contained, system fonts only, no
JavaScript, renders offline). Proposal, not a decision. Branch
`redesign/product-ux`, HEAD `e6a2478`. No commits made here; the
coordinator commits.

## 1. References examined — and what could NOT be accessed

Examined 3 Dec 2026, all via text search / text fetch:

| # | Reference | What was actually read | Access honesty |
|---|---|---|---|
| 1 | Financial Times & FT Alphaville | Live FT Alphaville Substack About page (`ftav.substack.com/about`, opened in full); complete Alphaville article "The quality of quantity at Netflix", Jamie Powell, 19 Oct 2018 (reproduced text, Scribd); four independent ft.com design-system measurements (webdesignhot, getappdesign, design.withfudge, designbycurio) | **Could NOT read any live ft.com article page** — `ft.com` is blocked for text fetch in this environment, and FT articles are paywalled. Typography/colour facts come from the measurements and the reproduced article, not a live article page. |
| 2 | The Economist | Brand Guidelines (Jan 2017, via docslib); full typography guide; 2014 brand book; an Economist-style editorial HTML specification | **Could NOT read any live economist.com article** — paywalled, not opened. Patterns come from the guidelines/documentation. |
| 3 | BIS Quarterly Review | Text of the June 2024, March 2024, September 2022 and June 2026 issues (bis.org PDFs, public) | Fully accessible. Contents pages, Boxes, technical annex, notations page, endnotes all read. |
| 4 | Messari research reports | Livepeer Q4 2023 Brief (public PDF, via Blockworks); OmiseGO profile (public PDF, 2018); diligence-methodology description | Fully accessible. |

Nothing in `editorial.html` claims a reading of a page that was not
opened.

## 2. Patterns adapted (specific, not atmospheric)

- **Serif display + serif body, sans only for apparatus** (FT Financier
  Display/Text; Economist Econ Serif body). The argument is serif; the
  apparatus (labels, tables, meta) is sans; identifiers are mono.
- **Rules, not boxes.** FT, Economist, BIS all separate content with
  hairlines and type size. No rounded cards anywhere in the direction.
- **One accent, used as a scalpel** (Economist Red model). Oxide red
  `#8F2D23` marks kickers and the assistant's marginalia only. (Audit
  revision, 3 Dec 2026: the file as delivered also coloured every link,
  the finding numerals, footnote markers, checklist markers, details
  summaries, the mobile nav and the mobile chat bubbles red, and carried
  five classification colours — all corrected; see §7.) (Distinct from FT claret `#990f3d` and Economist Red
  `#E3120B` — referenced, not copied.)
- **Structured explanations: observation → interpretation → evidence →
  limitation** (Alphaville's Netflix piece: observation, numbered
  method in prose, then the limit argued). Every finding in §4 follows
  that shape.
- **Evidence as footnotes / endnotes, numbered, checkable** (BIS
  endnotes; Messari source lines under tables). Superscript numbers in
  the finding; proof at the foot of the section; full record at the
  foot of the report. Evidence is never a separate room and never a
  collapsed widget.
- **Tables set in running text, with the source line attached** (BIS,
  Messari Key Metrics). Pools (§5, Tables 1–2) and evidence (Table 3)
  are introduced by a sentence and followed by a source line.
- **Uncertainty as a defined convention** (BIS notations page:
  "… not available", "– nil or negligible"). UNKNOWN / PARTIAL /
  UNAVAILABLE are typeset in place, attached to the figure.
  The D2 caption — "Coverage beyond the cap is unknown, not zero." —
  is a caption under a figure, not a footer disclaimer.
- **Contents page + technical annex** (BIS, Messari). The report opens
  with numbered findings and closes with "How this was measured"
  (method, rules version, window, cap).
- **Window-coverage figure drawn, not just written.** One ruled bar,
  fill to the page cap, hatch marking the cap, caption stating the
  truth. Corrects UX_GAPS G12 (current bar reads ~100% full at the
  cap and implies completeness).

## 3. What the file shows (all with real JOB data)

- §1 references + access honesty; §2 typography & colour (light paper
  tokens, type scale specimen); §3 navigation & page structure
  (masthead / contents / folio, no sidebar); §4 the report as a desktop
  specimen (home front page + JOB report: key-figures ruled table,
  six numbered findings with evidence refs and footnotes, margin-note
  assistant); §5 pools & evidence as tables (composition table,
  measurable-pool row with expandable detail, coverage figure,
  evidence endnotes); §6 the assistant as marginalia (desktop margin
  note, specimen answer, provider tag, deterministic-fallback
  distinction); §7 desktop + mobile behaviour with three labelled
  360px phone frames (report, pools & evidence, assistant standalone);
  §8 why the direction fits; §9 conflicts; Appendix with data
  provenance.
- JOB facts used — exactly the documented set: JOB,
  `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`,
  pool `HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8` (PumpSwap),
  created `2026-10-27T19:13:28Z`, 17 pools (pump.fun 9, manifest 3,
  Meteora DAMM v2 2, PumpSwap 1, Orca 1, Meteora 1), boundary liquidity
  $131,859.82 EXACT, 999 trades / $53,796.66 PARTIAL, identity MEDIUM,
  R = 7.257 (no flag, Signal A unvalidated), D2 caption verbatim,
  rules v2026-12-03.3, six settled decisions honoured.
- Deliberately NOT shown: JOB's recorded verdict (not stated in the
  brief — the specimen marks the slot); boundary tx hash, evidence
  filenames, SHA-256 values (not stated — cited as "in the evidence
  record"); current price, FDV, decimals (not stated — omitted, never
  filled in). No live CoinGecko or Gemini requests. No Framer.

## 4. Token / D-31 conflicts — stated in the file (§9), summary here

- **Direct conflict:** approved tokens are dark obsidian + electric
  lime (`docs/FRONTEND_DESIGN_BRIEF.md` §2.1–§2.3; D-31 point 2,
  "keep palette/tokens"). This direction is light paper (`#FBF9F3`) +
  ink (`#1C1A17`) + one oxide-red accent (`#8F2D23`), no gradients.
  It conflicts in every role: ground, surfaces, text, brand accent,
  secondary accent, gradients.
- **Audit revision, 3 Dec 2026:** the corrections narrow colour use
  (red to kickers + marginalia; classification colours to ink/amber/grey;
  home headline 36→24px; report title 34→28px; mobile assistant bubbles
  removed). They remove colour uses and add no token, so they introduce
  no new token conflict — the direct conflict above stands unchanged for
  the founder's selection. See §7.
- **If the founder selects it:** tokens need re-approval — a new light
  token table replacing §2.1–§2.3, semantic colours re-specified for
  light ground, gradients removed from the identity; D-31 point 2
  needs an explicit exception in `docs/DECISIONS.md`. No dual theme
  proposed.
- **Also flagged:** serif display/body register vs the brief's Geist
  preference (typography change to approve alongside tokens; system
  serif stacks used, no paid font either way); brief §2.2 kept and
  strengthened (UNKNOWN is grey, never red — cf. G16).
- **What survives regardless:** evidence structure (numbered findings,
  refs, footnotes/endnotes), classification & data-state vocabularies,
  workflow order, table-first pools/evidence, coverage figure + verbatim
  caption, six settled decisions, assistant-as-marginalia. Token-
  independent; re-skinnable dark without changing meaning.
- **Pre-existing conflict noted:** brief tokens vs implemented
  `web/app/globals.css` already disagree (brief `#080B10` / `#B8F36A`
  vs code `#0a0a0b` / `#a3e635`). This direction is a third position;
  the founder's selection should settle all three at once.

## 5. How it differs

- **From a dense terminal direction (Direction 1, Analytical Terminal):**
  paper vs dark ground; one narrative column read top-to-bottom vs
  numbers-first panels and widget density; a finished report with a
  contents page vs live monitoring chrome (tickers, heatmaps, dockable
  panes); ink and rules as the identity vs lime as the identity. A
  terminal is a desk you live in; this is a document you read and
  check.
- **From a restrained-software direction (Linear / GitHub-style):** a
  software UI organises features (sidebar, tabs, cards, empty states).
  This organises an argument (masthead, deck, numbered findings,
  tables in running text, footnotes, method annex). The sans here is
  apparatus, not the voice; the voice is serif. A Linear-style
  direction still looks like an app with good taste; this looks like a
  publication, and a reader treats it accordingly.
- **From "The Dossier" (`design/research/DIRECTION_RESEARCH.md` §3):**
  also editorial, but dark-token, and its signature move is the
  **margin rail** (evidence in a sticky rail beside each claim). This
  direction is light-token and its evidence lives in **footnotes and
  endnotes** (BIS/Messari manner). Same evidence standard, different
  apparatus — the two must not be confused when the founder compares
  directions.

## 6. Gaps / notes for the coordinator

- Finding wording in production must come from the engine's structured
  findings (backend need N1, UX_GAPS §5) — the HTML's findings use
  only documented JOB facts and are labelled as such.
- The provider tag in the assistant specimens is the design, not a
  verified live call — D-32 live Gemini verification is still open;
  the file says so in place.
- Mobile assistant is drawn as the third standalone phone per the
  settled decision; desktop margin note is the same assistant in its
  desktop form (one instance, two presentations).
- The file was not rendered in a browser by this agent (no live
  browser in this subagent); it is static HTML/CSS with no JS, so
  rendering risk is limited to CSS interpretation. Spot-check the
  360px phone frames at 360px width when reviewing.

## 7. Pattern audit + corrections (3 Dec 2026, founder instruction ~16:01 WAT)

The founder will not approve any of the three v2 directions unchanged: the
suspect was AI-generated-interface conventions (sidebar + top bar + content
cards; large rounded containers; repeated metric tiles; green highlights on
everything; generic section headings and badges; a predictable dashboard
layout). Verified against this file and its renders:

- **Confirmed — the home headline is a hero.** `.home-mast h3` was 36px
  ("Investigate a token. See the evidence, not just a verdict."), larger
  than the report title (34px) — against the §4 note's claim that "the
  largest type on the page is the report title, and it is 34px, not a
  hero". The specimen render shows a two-line display headline dominating
  the front page. **Corrected:** home headline 36→24px, report title
  34→28px, both in the same serif as the body; the §4 note and the §2 type
  scale now state the true sizes. (The 44px title at the top of the file
  is the direction document's own masthead, not a product screen.)
- **Confirmed — red links everywhere.** `a{color:var(--accent)}` made
  every link oxide red, against the .md's claim that red "marks kickers,
  section numerals and the assistant's marginalia — nowhere else".
  **Corrected:** all links are ink + underline. Red now marks kickers /
  folios and the assistant's marginalia only (plus the document-only
  conflict box and the cap hatch / "▲ cap" marker, which marks
  incompleteness — a functional use).
- **Confirmed — red on every other chrome element.** Finding numerals
  (30px red), footnote markers, margin-note-adjacent `details summary`,
  footnote markers, checklist "—" markers, the mobile nav's active item,
  the mobile user speaker label, and the phone-frame labels were all red.
  **Corrected:** all ink. Finding numerals keep their 30px size (folio
  numerals in ink are editorially sound); the mobile nav now distinguishes
  the active item by ink vs muted, and the user speaker label by ink vs
  the assistant's muted label.
- **Confirmed — five classification colours.** OBSERVED blue `#2F5D8A`,
  INFERRED/APPROXIMATE violet `#6B5CA5`, PARTIAL amber `#8A6D1B`, CURRENT
  teal `#0F766E`, UNKNOWN grey — plus red — against §2's "colour does
  almost nothing". **Corrected:** OBSERVED / INFERRED / APPROXIMATE /
  CURRENT are now ink; only PARTIAL (amber — incomplete, look here) and
  UNKNOWN / UNAVAILABLE (grey) wear a colour. The ●/◐/○ marks already
  differentiate the states. The blue/violet/teal tokens are deleted from
  `:root`. The provider tag ("Gemini") is ink in both specimens.
- **Confirmed — chatbot bubbles on mobile.** Phone 3 used `.phone.msg.bubble`
  — white bordered bubbles, the assistant bubble with a red left border and
  a tinted background — the chatbot pattern the founder explicitly rejected
  ("assistant inside the workflow, not a chatbot bolted on"). The desktop
  marginalia was good; the mobile rendering was not. **Corrected:** bubbles
  removed (plain paragraphs with speaker labels, as the marginalia); the
  pink-tinted `.p-ask` box (desktop + mobile) lost its tint and its red
  label. The `.bubble` markup stays as an unstyled wrapper; the
  `.accent-soft` token is deleted.
- **Not present (suspect list checked, not found):** no sidebar, no cards,
  zero border-radius, no gradients, no glow. The key figures are a real
  ruled table; the verdict slot is honestly left unfilled (not invented).
  Known limitation carried, not fixed here: mobile phone 1 omits finding 2
  (numbering jumps 1→3) — a content gap, not a pattern.
- **Token/D-31 flags updated:** no new conflict. The corrections remove
  colour uses; they do not add tokens, so §4's direct conflict stands
  unchanged for the founder's selection.
