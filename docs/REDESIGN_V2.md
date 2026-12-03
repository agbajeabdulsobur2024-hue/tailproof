# Tailproof Frontend Redesign v2 — Editorial Research Workspace

*Branch `redesign/frontend-v2`, base `origin/main` `6f7b11e`
(Docs: apply C1/OHLCV correction package). Implemented and validated
locally 3 Dec 2026. Not merged, not deployed — merge/deploy is the
coordinator's step, after review.*

## 1. Design research used

`research/REFERENCE_ASSESSMENT.md` (107 lines; nine references,
text-fetch evidence, 3 Dec 2026). Patterns adapted, never copied;
no reference's palette, typeface or layout reproduced. Onchain Thesis
was unassessable (404) and is not cited as evidence. All five GitHub
repos MIT; Loky/Basis/Token Terminal proprietary — patterns only.

Synthesis applied:

1. **Boot straight into the workspace** (OpenCharts, Basis) — mint
   input first, no marketing hero.
2. **One investigation, one spine** (Loky, Basis) — mint → identity →
   result → market → pools → liquidity → evidence → unknowns, current
   stage always visible in the left rail.
3. **Linked selection** (FinTrader Pro, Loky) — selecting a pool
   re-points market, liquidity and evidence together.
4. **Scan-first, then depth** (Loky, Shadcn Fintech) — table rows
   carry triage context; detail opens on demand (expandable rows).
5. **Assistant as follow-through, not a chatbot** (Loky, OpenTerminal,
   Basis) — inherits token/pool/evidence on screen, cites what it
   used, admits gaps; docked subordinate at ≥1280px, sheet below.
6. **Evidence attached to every claim** (Basis, Token Terminal) —
   VERIFIED / OBSERVED / INFERRED / UNKNOWN on findings; source,
   timestamp, hash next to figures.
7. **Graduated risk language, never a verdict** (Loky) — no "Safe",
   no universal score; inconclusive checks say what is/isn't
   established.
8. **Table-first for comparison; cards only for the single item**
   (Loky, Token Terminal, FinTrader Pro) — pools/evidence are dense
   tables; only the token identity header is card-like.
9. **One semantic palette, one formatting system** (FinTrader Pro,
   Monoth, Loky) — green/red mean up/down only, always with arrow/±;
   tabular numerals; no zebra striping.
10. **Command palette + keyboard fast path** (OpenTerminal, Monoth) —
    ⌘K to enter a mint, jump stages, reopen recents.
11. **Honest states everywhere** (OpenCharts, Loky, Basis) — loading,
    empty, error and stale states with a next action, never a blank
    panel pretending to work.
12. **Editorial typography, restrained chrome** (Loky, Token
    Terminal) — reading serif for prose, monospace for addresses/
    hashes/figures, hairline dividers instead of rounded-card grids.

## 2. New visual direction (and why)

**Editorial research workspace, light "paper" theme** — a deliberate
break from the superseded dark Obsidian/Lime direction. The product
reads like a premium research note / financial statement, not a
dashboard. Selected because the founder's 3 Dec 2026 ~14:24 WAT
instruction explicitly rejected another Obsidian/Lime polish ("the
previous interface has not achieved the required experience") and
because the research synthesis points at reading, not monitoring:
one token, one question, evidence attached to every claim.

- Palette: paper `#FAF9F6`; surface `#FFFFFF`; raised `#F3F1EC`;
  hairline `#E5E2DA`; ink `#191817`; secondary `#57534A`; muted
  `#8A8578`. One restrained accent, deep teal `#0D5C54`, used
  sparingly for active/selected/links. Evidence semantics, muted:
  VERIFIED `#166534`; OBSERVED `#1E40AF`; INFERRED `#92400E`;
  UNKNOWN `#6B7280`. Up `#15803D` / down `#B91C1C` only with arrow
  or ±, never colour alone.
- Typography: serif (`"Iowan Old Style", "Palatino Linotype",
  Palatino, Georgia, serif`) for report prose, headlines, wordmark;
  system sans for UI; `ui-monospace, "SF Mono", Menlo, Consolas`
  for addresses, hashes, figures, tabular numerals. System stacks
  only — `next/font/google` removed so an offline build can never
  break on font fetching.
- Chrome: hairline dividers, generous whitespace, no gradients, no
  glowing borders, no decorative charts, no KPI-card grids, no giant
  AI headlines, no chatbot-first layout, no unnecessary badges.
- Single light theme this milestone; tokens are CSS variables in
  Tailwind 4 `@theme`, so a dark variant is a future one-line
  addition — no second theme built now.

**CONFLICT (named, latest decision governs):**
`docs/DESIGN_DIRECTION.md` is the Phase A1 Obsidian/Lime spec (dark
ground, lime accent). It is SUPERSEDED as the visual direction by
the founder's 3 Dec 2026 ~14:24 WAT instruction. It stays in the repo
as history; `web/app/globals.css` implements the new direction and
says so in its header comment.

## 3. Information architecture

- **Shell:** minimal top bar (serif wordmark, ⌘K entry, History);
  left stage rail ≥1024px with the 7-stage spine; editorial content
  column ~1100px max; mobile bottom nav (Investigate / Recent /
  About / Compare-soon).
- **Home (A):** mint input first, optional question, recent
  investigations, what Tailproof investigates + will-never-do line,
  "How to read a report" disclosure.
- **Workspace (B):** one investigation on the spine — (1) token
  identity, (2) result & evidence confidence, (3) market activity,
  (4) pool intelligence, (5) liquidity findings, (6) evidence &
  verification, (7) unknowns & limitations. Essentials first;
  deeper investigation via expandable rows, never hidden behind tabs.
- **Identity (C):** name/symbol, mint, confidence, decimals,
  lineage, explicit unknowns; copyable addresses.
- **Market (D):** price, volume, trade count, FDV, retrieval window,
  coverage/completeness, freshness. PARTIAL volume always visible.
  No fake historical charts; the only visualisation is the
  window-coverage bar drawn from the engine's own trade/page counts.
- **Pools (E):** table-first with measurability/program filters and
  expandable rows; no card per pool.
- **Liquidity (F):** measurement + classification, walk checklist,
  limitations, transaction evidence.
- **Evidence (G):** on-chain references (tx, pool, mint) + stored
  files with truncated sha256, sizes, timestamps; full hash via copy.
- **Assistant (H):** docked narrow right column ≥1280px, sheet
  below; context-aware, cites evidence, honest fallback banner.
- **History (I):** recent investigations list; reopens records;
  no persistence guarantees beyond what the backend provides
  (MemoryStore locally, Postgres in production).

## 4. User journeys (redesigned)

1. **Investigate:** home → paste mint (or ⌘K anywhere) → optional
   question → submit → workspace polls until the report lands →
   read verdict + key figures → findings → sections via the rail.
2. **Understand:** key-figures statement table → findings with
   inline evidence → identity → market coverage → unknowns.
3. **Examine pools:** pools table → filter Measurable / Not measured
   / program → expand a row for addresses, side, base/quote and the
   reason it was not measured.
4. **Verify evidence:** finding → evidence anchor → on-chain
   reference or stored file → truncated hash + copy full sha256 →
   Solscan link.
5. **Ask deeper:** assistant (docked or sheet) → follow-up inherits
   the investigation → answer quotes the report with evidence refs
   (fallback) or live model + tools (after PR #2 deployment) →
   transcript persists per investigation in localStorage.
6. **Recover:** failed investigation → plain-language failure +
   Retry starts a fresh investigation for the same mint; the failed
   record stays in Recent, never mutated.

## 5. Frontend architecture / component structure

Next.js 16.5, React 19, TypeScript 5, Tailwind CSS 4, App Router,
Radix UI primitives, Lucide icons — stack preserved, no new
framework. `web/` only; **no backend changes**.

- `web/app/layout.tsx` — server layout, system font stacks.
- `web/app/globals.css` — Tailwind 4 `@theme` paper tokens.
- `web/app/page.tsx` — home (server; recent via `fetchRecentServer`).
- `web/app/investigations/[id]/page.tsx` — route (unchanged shape).
- `web/components/AppShell.tsx` — server shell (top bar slot,
  content column, footer).
- `web/components/ShellChrome.tsx` — client chrome behind
  `<Suspense>`: top bar, stage rail, mobile nav (`usePathname`).
- `web/components/StageRail.tsx` — 7-stage spine.
- `web/components/CommandPalette.tsx` — ⌘K / `/` palette.
- `web/components/MintForm.tsx` — mint + question (merged audit
  error text kept).
- `web/components/InvestigationPage.tsx` — polling, running/failed/
  completed states, demo banner, `?assistant=1`, retry (merged).
- `web/components/ReportView.tsx` — verdict banner, key-figures
  statement table, findings, identity, market, pools, liquidity,
  unknowns, evidence.
- `web/components/PoolsTable.tsx` — table-first pools + filters +
  expandable rows (desktop table / mobile stacked rows).
- `web/components/EvidenceExplorer.tsx` — on-chain refs + files.
- `web/components/AssistantPanel.tsx` — transcript (localStorage),
  fallback-reason banner, plain-language tool labels (merged).
- `web/components/RecentInvestigations.tsx` — history list (merged:
  no call counts, no raw errors).
- `web/components/CopyButton.tsx`, `web/components/ui/*` — primitives.
- `web/lib/api.ts` — same-origin client + server fetchers; health
  helpers deleted (no customer-facing backend status).
- `web/lib/format.ts` — formatters + `MEASUREMENT_SCOPE`,
  `displayScopeText`, `truncateHash`.
- `web/lib/types.ts` — backend contract (unchanged except health
  type removed; `fallback_reason` from the merge kept).

API communication stays separate from visual components; all figures
come from the backend record; missing data renders as unknown, never
zero. Server components fetch; client components only where
interaction/browser state requires it.

## 6. Files changed (vs `6f7b11e`)

```
web/app/globals.css, web/app/layout.tsx, web/app/page.tsx
web/components/AppShell.tsx, ShellChrome.tsx (new),
  StageRail.tsx (new), CommandPalette.tsx (new),
  PoolsTable.tsx (new), AssistantPanel.tsx,
  EvidenceExplorer.tsx, InvestigationPage.tsx, ReportView.tsx,
  ui/badge.tsx
web/lib/api.ts, web/lib/format.ts, web/lib/types.ts
web/next.config.ts (comment only)
docs/REDESIGN_V2.md (new, this file)
.gitignore (shots/ added — screenshots stay untracked)
```
17 files changed vs `6f7b11e`, +1218/−419. `HealthStatus.tsx` was
deleted by this redesign against the old base and the merge deleted
it too — the result on the rebased branch is deleted, with no
HealthStatus change in the diff vs `6f7b11e`.

Rebase note: the branch was rebased onto `origin/main` `694cd26`
(Gemini PR #2 merge) then `6f7b11e` (docs correction package).
Conflicts were resolved by keeping the merged fixes intact and
adapting the redesign around them (see §8). `git rebase --continue`
refused to proceed after a manual conflict commit in this
environment (no unmerged files remained, `ls-files -u` empty);
the rebase was finished with `git rebase --quit` + moving the
branch to the resolved HEAD — history verified clean afterwards.

## 7. Settled decisions applied (founder, 3 Dec 2026 ~14:28 WAT)

1. **"measurement scope"**, not "D-19 Route C scope". Definition
   preserved verbatim everywhere: "Raydium AMM V4 / PumpSwap
   SOL-quote only" (`MEASUREMENT_SCOPE_DEFINITION`). Engine field
   unchanged; `displayScopeText` translates engine text for display
   only.
2. **"discovery complete"**, not "pools_complete: true" (display
   only; engine field unchanged).
3. **"Boundary liquidity"** short label; T in full in the sub-line
   (`T = … (pool creation + 24h) · rules 2026-12-03.3`).
4. **Mobile assistant as a third standalone phone** — captures show
   the sheet at real proportions (`assistant-mobile-390.png`).
5. **Direction 1 evidence-hash truncations kept** — first 8 + `…` +
   last 6 (e.g. `848f027f…db5e9d`); filenames, sizes, retrieval
   timestamps in full; full SHA-256 via copy.
6. **Coverage caption restored verbatim:** "Coverage beyond the cap
   is unknown, not zero." (in the WindowCoverage note).

## 8. Conflicts with the merged PR #2 audit (flagged, not silent)

The merge (694cd26) introduced wording that overlaps the redesign;
the merged behaviour was kept wherever it did not contradict a
later settled decision:

- **CoinGecko call counts removed from the UI entirely** (audit).
  The original brief said "state 15 if the cost is shown at all";
  the merge's choice not to show a cost satisfies that conditional,
  so the redesign shows no count anywhere (home, palette footer,
  recent rows, report footnote). The stale "roughly 17" line is
  gone either way. The verified figure (exactly 15 per
  investigation) is recorded here and in the product docs, not on
  screen.
- **"the current scope" / "the measured scope" (merge) vs
  "measurement scope" (settled decision).** The merge's audit used
  "current scope" / "measured scope" in three ReportView places.
  The founder's later settled decision names "measurement scope",
  so the redesign standardises on it (ReportView strip caption,
  key-figures sub, findings, unknowns). Flagged for the
  coordinator: the two wordings should be reconciled in one place.
- **Engine-output dump removed** (merge) — the redesign does not
  resurrect the `report_markdown` `<details>` in the evidence
  section.
- **Plain-language errors kept** (merge): liquidity/market/pool
  errors, load errors, assistant errors, MintForm errors, and the
  "Price history: not available in this check." rendering all kept;
  raw engine error strings never reach the user.
- **Assistant fallback-reason banner, plain-language tool labels,
  fixed error text, panel overflow fix (`min-w-0` / `break-words`),
  `fallback_reason` type, retry-as-new-record, panel-dismiss
  behaviour** — all kept from the merge; only breakpoints moved to
  xl (assistant docks at ≥1280px) per the new direction.
- **HealthStatus.tsx deletion converges** — both the merge and this
  branch deleted it; result is deleted, no resurrection.

## 9. Segment-colour mapping — STILL PENDING (separate approval)

The proposed mapping (pump.fun 9 → violet 45%; manifest 3 → blue
55%; Meteora DAMM v2 2 → teal 55%; PumpSwap measurable 1 → lime
100%; Orca 1 → success 60%; Meteora 1 → warning 60%; cap hatch →
warning 90%/22%) is **NOT** applied. The composition strip uses
only the brief's palette (teal for the measurable segment, quiet
grey for the rest) and its caption says so. Do not treat the mapping
as approved.

## 10. Validation (local, rebased tree `6f7b11e` + 4 commits)

- `npx tsc --noEmit`: clean.
- `npm run build` (Next.js 16.5.0, Turbopack): passes; routes `/`,
  `/investigations/[id]`.
- `npm run lint` (ESLint): clean, exit 0.
- Python suite: not re-run by this workstream — the branch changes
  no backend code (`git diff 6f7b11e HEAD -- backend/ src/ tests/`
  is empty); the merge coordinator verified **776 passed / 1
  skipped / 1 warning** on this base (694cd26), and 6f7b11e is
  docs-only.
- Local verification servers: seeded FastAPI backend
  (`/tmp/seed_backend.py`, not committed) serving the JOB reference
  record from `evidence/product_demo/check-job.json` as
  `demo-job-20261203` (completed) + `demo-failed-example` (failed);
  engine_runner raises for every POST /investigate, so no live
  CoinGecko call could occur. Production frontend build served on
  :3000. **$0 spent; no live CoinGecko or Gemini calls.**
- CDP checks (headless Chromium, real running app): **34/36 passed**
  on the first pass; the 2 failures were selector bugs in the test
  script (it queried `#pools table`, but the id lives on the `h2`),
  re-tested correctly afterwards: pools filter 17 → 1 measurable,
  row expand shows full address + Base-side, program filter works.
  Zero browser console errors/exceptions across the whole pass.
  No horizontal overflow at 360 / 390 / 768 / 1024 / 1280 / 1440.
- Journey exercised end to end: home → investigation (demo JOB
  record) → findings → pools filter/expand → evidence (truncated
  hashes, copy affordances) → assistant follow-up "What remains
  unverified?" → deterministic-quote reply with evidence refs →
  reload → transcript + investigation persist.
- Freeze-protection check: POST /investigate against the demo
  backend returns 202, then the record transitions to `failed`
  with plain-language error — no live call, no report.

### Nine-check demonstration — honest self-score (local only)

| # | Check | This delivery |
|---|---|---|
| 1 | Real token, data retrieved and analysed | **YES (local)** — JOB record, real recorded values, 17 pools, $131,859.82 EXACT. Live retrieval not re-run here (freeze). |
| 2 | Findings with evidence references | **YES** — findings carry inline evidence; evidence explorer verified with real refs/hashes. |
| 3 | A question requiring investigation | **PARTIAL (unchanged)** — fallback quotes the report; no live model with tools. Needs live Gemini after deploy + founder decision. |
| 4 | Context-dependent follow-up | **UX READY, NOT YET live** — assistant inherits investigation context; follow-up asked and answered from the report locally. Live context-aware model answer not yet demonstrated. |
| 5 | Relevance / evidence check | **UX READY, NOT YET live** — fallback reply carries `evidence_refs` (verified in the API response); live evidence-grounded model answer not yet demonstrated. |
| 6 | Reload persistence | **YES (local)** — investigation reloads from the store; transcript restored after reload. Server-side (D7) restore remains unevaluated. |
| 7 | Mobile + desktop | **YES (local)** — desktop 1024/1280/1440 and mobile 360/390 + tablet 768 tested with real screenshots and overflow checks. |
| 8 | Graceful provider / data-source failure | **PARTIAL (local)** — failed record renders with plain-language failure + Retry; fallback banner distinguishes `not_configured` vs `provider_failed`; POST /investigate freeze-failure recorded truthfully. Live provider failure still unverified. |
| 9 | Overall experience working together | **NOT YET** — the workspace journey works end to end locally on demo data; the live loop (fresh investigation → live Gemini follow-up) awaits merge + deploy + the founder's live-demonstration decision. |

No mocked verification is presented as a live check passed. Checks
3, 4, 5 and the live part of 8 require the merged + deployed
Gemini path and a founder decision on a live demonstration
investigation; the freeze was not lifted here.

## 11. Known limitations

- **Live investigation not demonstrated locally** — by design
  (freeze). Mint submission against the demo backend returns a
  truthful `failed` record; a real fresh investigation needs the
  deployed backend after the founder's live-demonstration decision.
- **Live Gemini not demonstrated** — no key configured locally;
  the assistant answers from the deterministic fallback, labelled
  as such on every reply.
- **Floating "Ask assistant" button overlaps body text** while
  scrolling on mobile (pre-existing v1 behaviour, not introduced
  here). It never blocks an interaction; it is a floating action
  button over scrollable content.
- **Timestamps render with `.000` milliseconds** (`formatUtc`,
  pre-existing: "2026-10-28 19:13:28.000 UTC"). Cosmetic; unchanged
  from v1.
- **Assistant transcript persists per browser only** (localStorage);
  server-side restore (D7) is unevaluated — not invented.
- **No full-page screenshots** — viewport captures at each width
  plus section captures (pools, evidence, assistant); the report is
  one long scroll, captured in sections.
- **Screenshots are untracked** (`shots/`, gitignored) in
  `~/workspace/tailproof-redesign/shots/`: home-1440, home-390,
  inv-1440-top, inv-1440-pools, inv-1440-pools-filtered,
  inv-1440-pools-expanded, inv-1440-evidence, inv-1280-assistant,
  inv-1024, inv-768, inv-390-top, inv-390-pools, inv-390-evidence,
  inv-360, assistant-mobile-390, assistant-desktop-1440,
  assistant-desktop-reloaded, cmdk-1440, inv-failed-1440.
