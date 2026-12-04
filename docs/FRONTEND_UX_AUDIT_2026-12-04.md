# Tailproof frontend UX audit — 4 December 2026

## Scope

Static source audit of the frontend at `main` commit
`4d78fabac3acd335cac0c53477c0c7c01e9c73f9`, using the approved
research-led product brief in the conversation as the acceptance
standard. This work is isolated on `fix/investigation-ux-audit`.

Frontend-only. No backend, API contract, investigation engine,
evidence classification, verdict, credentials, external data calls,
or production deployment was changed.

## Findings and corrections

### P1 — Candidate pools could be presented as successfully measured

The pool comparison and navigation counted `measurable_candidate`
as a completed measurement. Those are different facts: candidate
selection does not prove that a usable boundary-liquidity result was
produced. The selected pool also carried a hardcoded `EXACT` badge,
which could overstate an APPROXIMATE, UNAVAILABLE, or missing result.

**Correction:** count a pool as measured only when its matching
observation has a non-error, classified, non-UNAVAILABLE figure.
Render the observation's actual classification. If no usable result
exists, show that state without a numeric figure or a fabricated bar.
The remaining identified pools remain individually visible and
unmeasured.

### P1 — Liquidity evidence could be attached to the wrong pool

The report and walkthrough used the first liquidity observation as
a fallback when the selected candidate had no matching observation.
The overview header also used the first observation unconditionally.
With multiple pools, array order is not a valid join key and could
display another pool's transaction or liquidity against the selected
pool.

**Correction:** join every selected-pool observation by exact pool
address. If there is no matching record, render Unknown/unavailable;
never borrow the first observation.

### P2 — Investigation navigation did not follow the approved A–F order

The report body and rail displayed Overview, Liquidity, Trading,
Holders, Wallets, Evidence, while the approved investigation model
defines Overview, Liquidity, Holders, Trading, Wallets, Evidence.

**Correction:** reorder the report sections and navigation rail to
A–F. The sections remain one investigation workspace; no new
disconnected pages or tabs were introduced.

### P2 — Aggregate trading totals were drawn as time-series charts

The engine stores an aggregate first-24-hour trade count and volume,
not a time-bucket series. The UI drew a full-width single bar under
“Volume history” and “Activity over time”. The accompanying caveat
said no bucket breakdown existed, but the visual still resembled a
series chart.

**Correction:** remove those two one-bar visuals from the rendered
workspace. Present the aggregate-only limitation plainly and provide
a direct action to inspect E5. No synthetic buckets or activity
timeline are created.

### P2 — Supported market snapshot fields were hidden

The API contract already includes current price, FDV, and the
snapshot timestamp, but the trading detail explicitly suppressed
price and FDV.

**Correction:** surface price and FDV only when present, label them
as OBSERVED snapshots, and show the recorded snapshot time. The copy
states that these are cached check-time values, not live quotes or
price history. Current reserve is not promoted as liquidity.

## Preserved capabilities and constraints

- Understand / Verify remains the same investigation and verdict;
  Verify only adds technical detail.
- The four-stage walkthrough remains data-driven and dismissible.
- JOB remains the labelled seeded replay, not a universal fixture.
- Price history and holder distribution remain honest unavailable
  states where the report has no series/census.
- Wallet relationships remain explicitly future-only; the empty
  graph demonstration contains no fabricated nodes, edges, or
  transactions.
- Existing evidence references, pool deep-dives, and record
  inspection remain in place.
- The JOB figures are not hardcoded into the live report:
  17 identified pools, one selected measurable candidate, the
  $131,859.82 EXACT boundary measurement, 16 identified-only pools,
  and 999 trades / $53,796.66 PARTIAL continue to come from the
  stored investigation record.

## Validation status

- Source-level review and GitHub diff inspection: completed.
- Backend/API/evidence-model changes: none.
- TypeScript (`npx tsc --noEmit`): **PASS**.
- ESLint (`npm run lint`): **PASS**.
- Next.js production build (`npm run build`): **PASS**.
- GitHub Actions run 47376286979 on the merged branch commit: **SUCCESS**.
- `npm ci` completed from the committed lockfile.
- Browser acceptance at desktop/mobile breakpoints: **NOT RUN**. No
  browser/e2e acceptance script or test suite is checked into this
  repository; the earlier 40/40 result applies to the then-current
  `main` commit, not this complete branch.
- No backend, API contract, engine, evidence-classification, verdict,
  credential, or deployment changes were made.

Keep this PR in draft until the eight responsive states are inspected
in a real browser at desktop and mobile widths, Understand/Verify
state preservation is confirmed, and evidence links are exercised.
