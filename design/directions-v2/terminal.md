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
3. Four tiled panels — 2×2 grid (DES+findings / MKT / POOL+LIQ / EVID),
   independent scroll, own function code each.
4. Amber = editable/active — amber only for input/caret/`<GO>`/active
   code/measurable-pool mark/EXACT. Amber never means "good".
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
metric-card dashboard. Quote strip (5 cells) replaces KPI cards; verdict
is a status line, not a banner; findings are a numbered table with inline
evidence; the assistant is the `ASK` function — a docked strip + panel,
never a floating bubble. Desktop 2×2 tiles; mobile is three 360px
standalone phones (report / pools+evidence / assistant), per the settled
decision. Fixed section order on every viewport; tables become stacked
rows on mobile with identical field order.

## 4. Token / D-31 conflicts (founder decides; nothing silent)
- **C1 CONFLICT — accent:** lime `#B8F36A` → functional amber `#FFA028`
  (third-party Bloomberg amber; labelled as proposed, not Bloomberg's).
  Lime appears nowhere in this direction.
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
  line instead of cover; 2×2 tiles instead of a single-scroll narrative;
  mono data type instead of editorial/serif display; margin rail replaced
  by the EVID tile + linked selection; amber instead of lime/teal;
  no gradients at all.
- **Vs a restrained-software direction (Linear/GitHub-style):** denser and
  more tabular (11–13px mono, 5-cell quote strip, monitor tables with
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
