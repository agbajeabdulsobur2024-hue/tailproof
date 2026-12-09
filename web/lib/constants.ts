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

/** Seeded JOB investigation id (API_CONTRACT §1). */
export const JOB_INVESTIGATION_ID = "aa440eb7c9ec487884b20011717af3f9";

/** Seeded JOB mint — the token the judge path investigates live. */
export const JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump";
