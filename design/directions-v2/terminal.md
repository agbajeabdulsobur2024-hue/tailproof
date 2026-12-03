# TAILPROOF — Analytical Terminal: direction notes

Direction 1 of 3. Proposal, not a decision. Companion to `terminal.html`
(self-contained, no JavaScript, system fonts only, renders offline).
Branch `redesign/product-ux`, HEAD `e6a2478`. Date: 3 Dec 2026.
No commits; no files outside `design/directions-v2/` touched.

## 1. References examined

### Bloomberg Terminal — via public guides, NOT the product
- `bookdown.org/robohay/bloomberg/getting-around.html` — read in full.
  Four-panel default; colour-coded keyboard (yellow sector keys, green
  action keys incl. `<GO>`, blue `<PANEL>`, red cancel); command-line
  search, menu system, function–security pairs; as-you-type suggestions
  split functions/securities; mnemonics e.g. `DES`, `AAPL US Equity DES <GO>`.
- University Bloomberg libguides (Calgary, York, Oxford Bodleian, NYIT,
  Grand Canyon) — keyboard colour coding corroborated across five guides;
  mnemonic catalogue (`DES` description, `GP` graph price, `HP` historical
  price table, `FA` financial analysis, `COMP` comparative returns,
  `EQS` screen); amber fields are editable, grey fields select; `PgDn`
  pages multi-page functions.
- `interfacelineage.com/bloomberg-terminal-1982` — Market Master Dec 1982;
  amber-on-black unchanged since; short codes `WEI GO / WB GO / TOP GO`;
  green `GO` opposite red `CANCEL`.
- Third-party Bloomberg design spec (`github.com/chrisleekr/binance-trading-bot`,
  `docs/design/bloomberg-terminal-design-spec.md`) — secondary source only;
  the file itself warns its hex values are not Bloomberg's production values.
  Used for layout/density rules (4–8px cell padding, hairlines, no
  shadows/radii/hero, 11–13px mono, right-aligned tabular numerals,
  persistent top command bar, 2×2 tiled panels).

### LSEG Workspace — via public guides, NOT the product
- LSEG Workspace Quick-Start Guide, 09/2023 (lseg.com PDF) — single-window
  display; tabs (up to 8); search bar accepting natural language *or codes*;
  bookmarks, alerts; layouts/templates/monitor lists sync across devices.
- LSEG Workspace Monitor (MON) User Guide, 10/2024 (lseg.com PDF) — rows =
  instruments, columns = measures, right-click column header to edit,
  type-in-a-cell to add a row with autosuggest, column templates, auto-save.
- LSEG shortcut-code guide (lseg.com PDF + thesource.lseg.com lists) —
  `MON/CHT/Q/QLI/PORTF/NEWS/TAS/IVA/MM/PULSE`; F-keys `F2` Monitor,
  `F4` Quote, `F10` Chart, `Ctrl+Shift+C` quick search; RIC + code
  contextual navigation (e.g. `IBM OWNS`).
- LSEG REDI on Workspace workflow map (lseg.com) — workflow-area map
  (`MON/PULSE` → `ALERTM` → `MM` → news → `FIL/ADVEV` → `CHT` → `BOB` →
  `QLI` → `IVA` → `TAS`); each step names its starting app and question.
- LSEG Workspace mobile listings (Google Play, AppRecs iOS) —
  mobile-optimised watchlist views, cross-device sync, subscription-only.

### What could NOT be accessed
- **No Bloomberg Terminal access** (no licence/login/seat; paid subscription,
  tens of thousands per seat per year in public reporting). No live Bloomberg
  screen seen, no screenshot, no production design token read — Bloomberg's
  values are proprietary and unpublished.
- **No LSEG Workspace access** (subscription-only: desktop, web, mobile).
  No live Workspace screen seen.
- **No first-hand screenshots** of either product's current UI. All visual
  claims are about documented behaviour/structure, not pixel reproduction.
- Nothing here copies Bloomberg or LSEG trade dress, logos, or proprietary UI.
  Patterns are adapted; no screen is reproduced.

## 2. Patterns adapted (specific, not descriptive)
1. Command line + `<GO>` — persistent top bar; `MINT FUNCTION <GO>`
   grammar; suggestions split FUNCTIONS / INVESTIGATIONS.
2. Function–security pairs — every panel header shows its code
   (`JOB · LIQ`); one token, many functions; codes learned by use.
3. Four panels, broken symmetry — DES full-width lead (Identity+Findings),
   MKT and LIQ side by side, EVID full-width appendix; independent scroll,
   own function code each. (Audit revision, 3 Dec 2026: was a 2×2 grid of
   equals; the grid read as a dashboard. The lead/appendix shape restores
   the report's reading order.)
4. Amber = editable/active — amber only for input/caret/`<GO>`/active
   code/measurable-pool mark/EXACT. Amber never means "good". (Audit
   revision, 3 Dec 2026: the file as delivered violated this rule in its
   own chrome — amber h2/kickers/list markers/note boxes/view labels, an
   amber coverage-bar fill, and a five-cell quote strip. All corrected to
   neutral; the rule now holds. The text-selection highlight stays amber:
   it marks what the reader selected, a functional state.)
5. Monitor as a table (LSEG MON) — pools/evidence are sortable monitors
   with column menus and shared row selection across panels.
6. Short codes for everything (LSEG) — `DES MKT POOL LIQ EVID ASK MON HELP`;
   F-keys `F2` pools, `F4` market, `F10` evidence.
7. Provenance beside the figure — source + as-of + qualifier in the same
   row; evidence as a Data-Audit trace (figure → rule → walk page → hash).
8. Incomplete data shown as incomplete — PARTIAL/UNKNOWN as cells with
   reasons, never 0; cap marked on the coverage bar with the verbatim caption.
9. Tabs keep parallel work (LSEG) — up to 8 investigation tabs; opening a
   second mint never disturbs the first or its transcript.

## 3. The direction in one paragraph
A professional research workstation: strict grid, tables as the primary
surface, monospace tabular figures, command-line navigation, functional
amber accent, zero border-radius, no gradients, no glow, no hero, no
metric-card dashboard. Overview line (one ruled sentence) replaces KPI cards; verdict
is a status line, not a banner; findings are a numbered table with inline
evidence; the assistant is the `ASK` function — a docked strip + panel,
never a floating bubble. Desktop DES lead + MKT/LIQ + EVID appendix; mobile is three 360px
standalone phones (report / pools+evidence / assistant), per the settled
decision. Fixed section order on every viewport; tables become stacked
rows on mobile with identical field order.

## 4. Token / D-31 conflicts (founder decides; nothing silent)
- **C1 CONFLICT — accent:** lime `#B8F36A` → functional amber `#FFA028`
  (third-party Bloomberg amber; labelled as proposed, not Bloomberg's).
  Lime appears nowhere in this direction. **Audit revision, 3 Dec 2026:**
  amber's *application* narrowed to the roles §2 states (input/caret/`<GO>`/
  active code/measurable mark/EXACT + text selection); the value `#FFA028`
  is unchanged. An accent-application change is a token change and is
  flagged here, not made silently.
- **C2 CONFLICT — teal:** teal `#63D7C4` not used; assistant identified by
  code `ASK` + provider tag, not colour.
- **C3 CONFLICT — gradients:** all brief §2.3 gradients declined (brand,
  ambient, surface, chart). Panels are flat black/obsidian.
- **C4 MINOR DEVIATION — panel black:** pure `#000000` terminal panels
  inside approved obsidian `#080B10` ground; chrome keeps `#0B1017/#101720`.
- **COMPLIES:** blue/violet data accents (narrow use); semantic colours
  verbatim (incl. UNKNOWN grey, never red — fixes G16); ground/text/border
  tokens verbatim; Geist preference with system-mono/sans fallback
  (self-contained file, no webfonts); D-31 (3) no decorative charts,
  (4) overview first, (5) evidence alongside findings, (7) classifications
  + frozen Signal A; all six settled decisions; pending segment-colour
  mapping NOT applied (monochrome + amber measurable mark).
- **Fallback if C1 is rejected:** the terminal structure does not depend on
  amber — a lime-skinned terminal is coherent. What is lost is the
  Bloomberg lineage claim: amber *is* the terminal signal.

## 5. How it differs from the other directions
- **Vs "The Dossier" (editorial):** a workstation, not a document. Command
  line instead of cover; DES lead + MKT/LIQ pair + EVID appendix instead
  of a single-scroll narrative;
  mono data type instead of editorial/serif display; margin rail replaced
  by the EVID tile + linked selection; amber instead of lime/teal;
  no gradients at all.
- **Vs a restrained-software direction (Linear/GitHub-style):** denser and
  more tabular (11–13px mono, overview line, monitor tables with
  column menus); keyboard-addressed (function codes + F-keys) rather than
  mouse-navigated; provenance in the row rather than in a tooltip or
  secondary page; status bar carries operations metadata instead of a
  settings page.

## 6. JOB facts used (all verbatim from the task brief)
JOB; mint `9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`; pool
`HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8` (PumpSwap), created
2026-10-27T19:13:28Z; 17 pools — pump.fun 9, manifest 3, Meteora DAMM v2 2,
PumpSwap measurable 1, Orca 1, Meteora 1; boundary liquidity $131,859.82
EXACT; market 999 trades PARTIAL $53,796.66; identity MEDIUM; R = 7.257,
no flag, no validated Signal A outcome; caption "Coverage beyond the cap
is unknown, not zero." verbatim; investigation id
`aa440eb7c9ec487884b20011717af3f9` (JOB, completed). Derived and labelled:
T = creation+24h = 2026-10-28T19:13:28Z; pool-count shares (9/17 = 52.9%
etc.); the §6 example answer paraphrases the documented EXACT-vs-PARTIAL
relationship and is a direction mock, not engine output.

## 7. What was NOT invented
No current price, no FDV, no walk-checklist counts, no LP-event counts,
no boundary-transaction signature, no evidence-file hashes/filenames,
no second investigation, no OHLCV values. Where the product would show
such a value, the file shows "from engine record" or Unknown and says why.
No live CoinGecko or Gemini requests. No Framer. No commits.

## 8. Pattern audit + corrections (3 Dec 2026, founder instruction ~16:01 WAT)

The founder will not approve any of the three v2 directions unchanged: the
suspect was AI-generated-interface conventions (sidebar + top bar + content
cards; large rounded containers; repeated metric tiles; green highlights on
everything; generic section headings and badges; a predictable dashboard
layout). Verified against this file and its renders:

- **Confirmed — amber on everything (same failure mode as "lime highlights
  on everything", different hue).** Amber was on h2 section headers,
  kickers, list markers, `.note` borders/backgrounds, `.viewlabel` borders,
  the coverage-bar fill, the five-cell quote strip's qualifier words, and
  the FUNCTIONS / INVESTIGATIONS / RECENT group labels — against the file's
  own §2 rule (amber only for input/caret/`<GO>`/active code/measurable
  mark/EXACT). **Corrected:** all chrome uses are now neutral
  (text/muted/dim); coverage fill is muted grey with the warning cap marker
  kept; amber remains only in the §2 roles, plus the text-selection
  highlight (functional — it marks what the reader selected).
- **Confirmed — provider-health status survived.** A green "● ENGINE READY"
  dot stood in the command-bar clock (§3.1 and §7 home specimens), and the
  §3.3 status-bar prose prescribed "CoinGecko usage state, store state" —
  both against the founder's customer-facing information principle (backend
  health is internal; the CoinGecko call budget must not be displayed). The
  §4 caption claiming "No provider-health status is shown" was therefore
  false. **Corrected:** both dots removed (clock carries time only); §3.3
  now prescribes rules version + duration + investigation id only, and
  states explicitly that no provider-health or usage state is shown. The
  rendered status bars already carried only rules/duration/investigation id.
  (Note: UX_GAPS.md §5 N8 still recommends wiring `fetchHealth` into a
  visible status surface — that recommendation is superseded by the
  founder's principle and was not followed.)
- **Confirmed — the quote strip was a repeated-metric-tile row.** Five
  headline figures in five cells (Identity / Boundary liquidity / 24h
  volume / Trades / Pools) — de-carded into hairline cells, but the
  five-figure lead survived, duplicating the tiles below. **Corrected:**
  replaced by a single ruled overview line (one sentence, qualifiers in
  plain text). Overview-first (D-31 point 4) is preserved; the tile shape
  is gone.
- **Confirmed — 2×2 equal tiles read as a dashboard grid.** Four equal
  tiles with fixed reading order inside them. **Corrected:** broken
  symmetry — DES full-width lead, MKT + LIQ side by side, EVID full-width
  appendix (the `.wide` class already existed in the CSS; it was unused).
  Panel-header metas updated (LEAD / 1/2 / 2/2 / APPENDIX).
- **Confirmed — a literal card on mobile.** `.pcard` (bordered box) wrapped
  the measurable-pool block in phone 2. **Corrected:** replaced with the
  same stacked label/value rows phone 1 uses; the pool address truncates
  (`HAUVBm…x4C8`) with copy, per the file's own mobile convention. The
  `.pcard` CSS is deleted. Dead rules also removed: `.fnkey`,
  `.screen .pbody .v.amber` (both unused), `.screen .statusbar .ok/.warn`
  (unused), and the `--amber-bg` token (unused after the `.note` fix).
- **Not present (suspect list checked, not found):** no sidebar; no content
  cards on desktop; zero border-radius in CSS; no gradients, no glow, no
  hero. The verdict remains verbatim ("Checks run as described below; no
  risk conclusion is drawn."); D2 caption verbatim; all six settled
  decisions honoured; no JOB fact changed.
- **Token/D-31 flags updated:** C1 records the narrowed amber application
  (value unchanged). No new conflict is introduced by these corrections;
  the C1–C3 conflicts stand as before for the founder's selection.
