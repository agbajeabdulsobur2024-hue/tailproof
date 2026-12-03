# Tailproof — Screenshot Shot List (founder review)

**Purpose:** the exact screenshots needed of the deployed Tailproof app for
the founder review — home, investigation workspace, AI investigator, mobile
360px — with the precise state each shot must show. This file is the
specification for any capture, and the record of what has actually been
captured so far.

**Deployed app:** https://accomplished-optimism-production-d09a7522.up.railway.app

**Reference investigation for all investigation shots:**
`aa440eb7c9ec487884b20011717af3f9` — JOB
(`9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump`), completed 6.4s.
Reference facts that must be visible and intact in the shots: identity
MEDIUM, 17 pools, 999 trades PARTIAL $53,796.66, boundary liquidity
$131,859.82 EXACT (rules 2026-12-03.3). Current price ($0.005436 at last
live check) and FDV ($5.3M) are CURRENT values and move — record the
values shown at capture time, do not expect fixed numbers.

**Rule for this file:** do not claim a screenshot exists that has not been
seen. A shot is CAPTURED only when its image file has been inspected; a
shot reported captured by another workstream is recorded as REPORTED
CAPTURED with its reference, not as verified by this workstream.

---

## Capture status (3 Dec 2026)

### Desktop 1919px — REPORTED CAPTURED

A cloud-browser screenshot pass completed 3 Dec 2026, 11:31–11:32 UTC
(browser task `7463b2b9`). Six frames, refs **i1, i2, i5, i7, i8, i9**.
The image files sit in the browser task record. **This workstream has not
seen the image files**, so the ref-to-shot mapping below is not asserted
here — the six refs are recorded as covering the following shots as
reported by the pass:

- Home page top + scrolled: hero ("Know what you're holding before you
  buy it."), mint input with Investigate button, example chips (PENGU,
  USELESS, JOB, GIGACHAD), "What an investigation covers" strip, Recent
  list.
- Investigation page top (aa440eb7, JOB): verdict banner, KPI strip
  (price $0.005436 CURRENT, volume $53,796.66 PARTIAL, boundary
  liquidity $131,859.82 EXACT, pools 17, FDV $5.3M CURRENT).
- Pool composition strip + window coverage bar, both rendering correctly.
- Assistant panel open, showing the prior conversation — AND Defect 6
  still present exactly as described: panel runs off the right edge,
  intro text cut mid-word, amber banner cut at "not gener…", long JSON
  error text and message bubbles clipped, NO panel close control visible
  within the viewport. The panel was already open when the page loaded
  (resting position) with the prior conversation intact.

**As-found observation from that pass (not staged):** the home Recent
list showed SIX investigations at 11:31 UTC (four at 11:19 UTC),
including GIGACHAD — two investigations no workstream submitted.
Unexplained; recorded as an observation only. A later live snapshot
(11:34 UTC) found the API still listing exactly the same FOUR records,
so the six-vs-four discrepancy is under a separate read-only
reconciliation (home Recent data source — API vs localStorage vs seeded
entries — is unestablished). Any future capture must record the Recent
list as found at capture time AND the `/api/investigations` count
alongside it, and must not stage it. No new investigations are to be
submitted during a capture pass.

### Founder acceptance (3 Dec 2026 ~12:34 WAT)

The founder accepted the 1919px desktop screenshots as desktop
evidence — they establish the current desktop presentation. (Six frames
were reported captured, refs i1, i2, i5, i7, i8, i9; the founder's
acceptance covers the desktop evidence set. The ref-to-shot mapping is
still unconfirmed in this workstream — the image files have not been
inspected here.)

The assistant-panel defect stays **OPEN (P0)**. Its acceptance criteria
now include the missing visible close control: no clipping or
inaccessible text, no overlapping notice, a visible usable close
control, and correct behaviour with long errors / JSON / long messages.
A screenshot after the fix is required (see protocol item 6). The
defect closes only after the underlying cause is fixed AND deployed
behaviour is verified — not on a code change or a passing test alone.

Mobile stays **NOT YET TESTED** until actual device evidence exists.

### Mobile 360px — UNAVAILABLE / NOT YET TESTED

Viewport resize is blocked in both cloud browser environments (fixed
1919×998 window; DevTools shortcuts, zoom, menus and window dragging
all without effect; no resize control exists on the agent side). No
360px screenshot of the deployed app exists. The mobile shots below are
the specification for **founder real-device capture**. Mobile stays NOT
YET TESTED until actual device evidence exists (founder, 3 Dec 2026).
Do not claim responsive verification based on CSS inspection alone.

### Intermediate widths 768 / 1024 / 1280 / 1440 — NOT YET TESTED

Same blocker as 360px. If a resizable environment becomes available,
capture per the table below; otherwise these also go to real-device
capture.

---

## Shot table

### Desktop 1919px (reported captured — see status above)

| # | Shot | Required state |
|---|---|---|
| D1 | Home, top of page | Hero headline, mint input empty with Investigate button, optional question field, example chips visible |
| D2 | Home, scrolled | "What an investigation covers" strip (four columns) + Recent list fully visible; record the list as found |
| D3 | Investigation, top | Verdict banner + KPI strip in one row (price, volume PARTIAL, boundary liquidity EXACT, pools 17, FDV); no wrap/clipping |
| D4 | Investigation, pool composition | Segmented pool composition strip + legend + D-19 caption, fully visible, no clipping |
| D5 | Investigation, window coverage | Window coverage bar + "999 trades retrieved of a 1,000-trade fetch cap (10 pages × 100)" + window dates, fully visible |
| D6 | Investigation, assistant panel open | Panel open on aa440eb7 with the five prior exchanges visible; record whether Defect 6 (panel off right edge, text cut mid-word, no horizontal scroll, amber notice overlapping messages, no close control) is present or fixed — this is the defect-evidence shot |

### Mobile 360px (UNAVAILABLE — founder real-device capture)

| # | Shot | Required state | What to check in the frame |
|---|---|---|---|
| M1 | Home, 360px | Hero, mint input, Investigate button, example chips, covers strip, Recent list | Horizontal overflow? Chips wrap or clip? Input usable? Touch targets ≥44px? |
| M2 | Investigation top, 360px | Verdict banner + KPI strip | KPI strip wraps or clips? Banner readable? Values intact? |
| M3 | Investigation, pool strip + coverage bar, 360px | Pool composition strip + window coverage bar | Bar/legend wrap or clip? Caption readable? |
| M4 | Investigation, assistant open, 360px | Assistant as sheet/panel with the five exchanges | Sheet covers screen? Messages fully readable? Amber notice overlaps? Close control present and reachable? |
| M5 | Investigation, evidence + market table, 360px | Evidence section + market metrics table | Table columns: scroll, wrap, or clip? Evidence refs readable? |

### Intermediate widths (NOT YET TESTED — capture if a resizable environment becomes available)

| # | Shot | Required state | What to check in the frame |
|---|---|---|---|
| W768 | Home + investigation, 768px | As D1–D6, at 768px | Sidebar → bottom bar or hidden? KPI wrap? Assistant sheet vs side panel? |
| W1024 | Home + investigation, 1024px | As D1–D6, at 1024px | Tabs in one row? KPI wrap? Assistant reachability? |
| W1280 | Home + investigation, 1280px | As D1–D6, at 1280px | Layout gutters, panel width, clipping? |
| W1440 | Home + investigation, 1440px | As D1–D6, at 1440px | Same as 1280px; note any width-dependent defect |

---

## Capture protocol (for whoever captures)

1. Use the deployed app URL above. No sign-in, no settings changes, no
   purchases.
2. Do NOT submit new investigations and do NOT ask the assistant new
   questions during a capture pass — captures are read-only evidence.
3. Investigation shots use aa440eb7 (JOB) unless the shot explicitly
   says otherwise.
4. Assistant shots: open the assistant panel on aa440eb7 with the prior
   conversation visible. Do not clear the transcript; do not stage
   messages.
5. Record per shot: viewport width, device/browser, timestamp (UTC),
   and the values visible (price, FDV, Recent list contents as found).
6. After the Defect 6 fix lands and redeploys, re-capture D6 at 1919px
   and M4 at 360px from the ACTUAL RENDERED result — a CSS inspection
   is not sufficient evidence that the fix works. The re-capture must
   show the defect's acceptance criteria met: no clipping or
   inaccessible text, no overlapping amber notice, a visible usable
   close control, and correct behaviour with long errors / JSON / long
   messages. The defect closes only after the underlying cause is fixed
   AND deployed behaviour is verified.
7. If a shot cannot be captured, record it as UNAVAILABLE with the
   reason — never substitute a CSS audit, a description, or a shot of a
   different width.

## What this file does not do

- It does not authorise Steps 4–6 (design system, prototype, production
  replacement) — those wait for the founder's direction choice.
- It does not change the three visual directions (`design/directions/`),
  which are unaffected by this file.
- It does not present any reference-product colour as verified beyond
  what `design/reference-study.md` (live-reference verification table)
  establishes.
