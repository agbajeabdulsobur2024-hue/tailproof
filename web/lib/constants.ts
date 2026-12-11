/**
 * Shared constants that server components may import.
 *
 * This module must stay free of "use client": page.tsx (a server
 * component) imports JOB_INVESTIGATION_ID from here. Importing it
 * from a client component (it used to live in MintForm.tsx) made
 * Next.js replace the value with a client-reference stub, so the
 * home page's "See the worked example" links rendered a broken href
 * (the stringified stub) instead of the JOB report URL.
 */

/** Demo JOB investigation id (API_CONTRACT §1) — the regenerated
 *  record, 10 Dec 2026 (R3 pointer swap; D2). The retired 3 Dec
 *  record aa440eb7c9ec487884b20011717af3f9 stays in Postgres and in
 *  evidence/judge/ under its dated name, retrievable, no longer the
 *  demo. */
export const JOB_INVESTIGATION_ID = "7d9b7560e66d43beaeb0bc0062ca3cdb";

/** When the demo JOB record above was generated (its stored
 *  report.generated_at_utc). The one literal every demo-date label
 *  derives from, so the labels cannot drift apart again. */
export const JOB_DEMO_GENERATED_AT = "2026-12-10T18:28:00Z";

/** The retired seeded JOB record (3 Dec 2026). It alone carries the
 *  seeded / prototype-replay label; the demo record above is a
 *  genuine investigation and must never be described as seeded. */
export const SEEDED_JOB_INVESTIGATION_ID =
  "aa440eb7c9ec487884b20011717af3f9";

/** JOB mint — the token the judge path investigates live. */
export const JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump";
