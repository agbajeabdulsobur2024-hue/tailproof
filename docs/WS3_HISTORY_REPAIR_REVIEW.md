# WS3 — History repair: integration review

Branch `fix/history-repair` (from `main` 7203053). Repair only — no
merge, push, deploy, or adoption. Returns for founder review.

## Originals preserved (main worktree, still untracked, unmodified)

| File | sha256 |
| --- | --- |
| `web/app/history/page.tsx` | `b8e82949ab700b5a51802795b2cae49eb9939ad47451959918097c7d94b34abf` |
| `web/components/AppNav.tsx` | `020475e311ef3854b0788c663bbb3fd2abcb98d076a5111c3eb15c68e288aea0` |
| `web/components/ClassificationChip.tsx` | `e2625daec808248d8cb09243583531c3910cb1b69b03f7d26f4408264ea6c712` |
| `web/components/HistoryList.tsx` | `410344703933a67787936eb8f778a7a6944944b41f4759f8ce4a50fbcf598875` |

Repaired copies live only on this branch. `AppNav.tsx` and
`ClassificationChip.tsx` were NOT copied into the branch — neither
is adopted as a component (see below).

## What was fixed

### History page (`web/app/history/page.tsx`) — blocking bug fixed
- **Bug:** the draft did `const items = await fetchRecentServer(100)`
  and then `items === null` / `<HistoryList items={items} />` — but
  `fetchRecentServer` returns `{ items, unavailableDetail }`, never
  an array or null. The page would have passed an object where an
  array is expected (TypeScript rejects it; at runtime the list
  would break). Now destructured exactly like the home page's
  `RecentSection`, including preferring the backend's plain-language
  503 detail (`unavailableDetail`) over the generic message.
- **`font-display` removed:** no such token exists (`globals.css`
  defines only `--font-sans` / `--font-mono`; the display role is
  font-sans + semibold + tight tracking at the call site). The h1
  now matches the home page exactly
  (`text-2xl font-semibold tracking-tight text-fg sm:text-3xl`).
- **"Dossier index" eyebrow removed:** "Dossier" belongs to an
  unselected direction, not the Analytical Terminal identity (D-33).
  No replacement label invented — the home page has no eyebrow
  either; the h1 plus the descriptive paragraph carry the page.
- **"G25" removed** from the comment (defined nowhere in the repo);
  the comment now cites Screen E (UI brief §6).

### HistoryList (`web/components/HistoryList.tsx`) — repaired
- "G25" removed; comment now cites Screen E and the home monitor.
- Row aligned with the shipped `RecentInvestigations` row: `group`
  hover underline on the mint, `break-all` (was `break-anywhere`),
  duration (`{duration_s}s`) in the meta row, and the R-13
  responsive verdict badge ("Checks run" on phones, full wording
  on desktop). All tokens used already exist — the file was
  token-clean as audited.
- One deliberate difference from home, documented in the code: the
  verdict reason stays visible at all sizes. This page is the
  findings index and search matches on reason text — hiding the
  matched text on desktop would hide why a row matched.

### Navigation — the AppNav History-link idea, in the terminal's own nav
`AppNav.tsx` itself was not adopted (sidebar pattern contradicts
D-33: the navigation IS the command bar). Only its History-link
idea was carried over, into `AppShell.tsx`:
- Desktop function row: `HIST history` link to `/history`, after
  MON, wearing amber + `aria-current="page"` while on `/history`.
- Mobile bottom nav: fourth item `History` (Investigate / Recent /
  History / About), with active state.
- Command grammar: bare `HIST` routes to `/history`; `HIST` as a
  second token gets the navigation-command hint, alongside MON/HELP.

## What was NOT adopted, and why

- **ClassificationChip — not adopted as a component.** It
  reintroduces retired lime/teal via the unselected "Dossier"
  proposal, and 3 of 9 kinds use undefined tokens (`text-data-blue`,
  `text-data-violet` ×2) and render colourless; `text-teal` is
  likewise undefined (teal retired under D-33). Only the chip-shape
  idea is preserved (small uppercase text + leading mark, never a
  filled pill). If a classification chip is ever needed, the
  re-mapping to current tokens is: VERIFIED / EXACT → `text-accent`
  `●`; OBSERVED → `text-info` `●`; INFERRED / APPROXIMATE →
  `text-violet` `◐`; PARTIAL → `text-warn` `◐`; UNKNOWN /
  UNAVAILABLE → `text-unknown` `○`. CURRENT has no mapping —
  teal is retired and no token replaces it; that needs a decision
  before any CURRENT chip is rendered.
- **No design-direction work.** None of the three directions in
  `~/workspace/tailproof-design-directions/` was implemented; the
  repair stays inside the current Analytical Terminal identity.

## Screen E fit (UI brief §6)

| Requirement | Status |
| --- | --- |
| Revisit previous investigations (rows link to `/investigations/[id]`) | Done — rows + search + "Show more" (20/page, max 100 from the list endpoint) |
| Retain token + mint address, timestamp, findings | Done — shortened mint, timestamp, duration, verdict badge, verdict reason |
| Evidence references | Via the row link: the investigation page carries evidence. History itself shows none inline — same as the home monitor. |
| Data freshness / historical vs current | Done — "Historical findings — not current market conditions." on both the count line and (home) the section header |
| No auth / accounts | None added |

MON (`/#recent`, home, 10 rows) vs HIST (`/history`, 100 rows +
search) are now distinct surfaces with distinct purposes; the
command bar lists both.

## Frontend checks (from the worktree, real `npm ci` install)

- `npm run lint` (eslint): **pass, no warnings/errors.**
- `npx tsc --noEmit`: **pass.**
- `API_INTERNAL_URL=http://127.0.0.1:8000 npm run build`: **pass.**
  `/history` builds as a Partial Prerender route (dynamic
  server-streamed content, `cache: "no-store"`). Note: the first
  build attempt failed only because `node_modules` was a symlink
  into the main worktree — Turbopack refuses files outside the
  workspace root. A real `npm ci` in the worktree fixed it; no
  code change was involved.

## What remains / blockers

- **Founder review is the gate.** Nothing here is merged,
  deployed, or adopted; the four originals are still untracked in
  the main worktree.
- **No live verification against a backend.** The build used the
  local-default `API_INTERNAL_URL`; no backend was running and no
  live CoinGecko calls were made (frozen). The unavailable-state
  rendering follows the home page's proven pattern but has not
  been exercised against a real 503 in this workstream.
- **No visual/viewport check.** This subagent has no live browser;
  the 360px mobile rendering of the History rows (badge + reason
  + duration stacking) still needs a real viewport check before
  adoption.
- **100-row cap is a real limit, surfaced honestly:** the page
  states "the list endpoint returns at most 100". Pagination
  beyond 100 would need backend work — out of scope here.
- **Transcript restore is browser-local** (pre-existing, same as
  the home monitor's claim); cross-device recovery remains
  impossible without a transcript endpoint.
