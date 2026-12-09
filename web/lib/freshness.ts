/**
 * Per-claim freshness (insights programme, lane 1).
 *
 * The report already records *when* each piece of evidence was
 * observed — risk facts carry `observed_at_utc`, stored evidence
 * files carry `timestamp_utc`, section snapshots carry their own
 * `observed_at_utc` — but the report page never said whether an
 * observation is still fresh. This module is the single place
 * that turns a recorded observation time into a Fresh / Stale /
 * Freshness-unknown label. It never invents a time: a claim with
 * no recorded observation time classifies "unknown", and the
 * resolver returns null when a finding's evidence refs match no
 * stored entry.
 *
 * Horizon: FRESHNESS_HOURS = 24, the same horizon as the
 * backend's report-freshness policy (`backend/freshness.py` —
 * a stored report older than 24h is stale for current-state
 * questions, matching the engine's 24h coverage window). One
 * policy, one number, stated in code and in the UI legend
 * (`FreshnessLegend` in `@/components/FreshnessLabel`).
 *
 * Boundary: age > 24h is Stale; age <= 24h is Fresh. A future
 * timestamp (clock skew) clamps to age 0 and is Fresh, the same
 * clamp the backend applies (`backend/freshness.py`).
 *
 * As-of resolution for engine structured findings
 * (`StructuredFinding` carries no timestamp of its own): a
 * finding's `evidence_refs` name stored files
 * ("evidence <filename> sha256 <hash>") and/or sha256 hashes.
 * `resolveEvidenceAsOf` matches those refs against the report's
 * evidence ledger (`report.evidence_entries`) by filename first,
 * then by sha256, and returns the EARLIEST matched retrieval
 * time: a claim is only as fresh as its oldest supporting
 * evidence. Refs that name no stored file (a pool address, a
 * transaction hash, a prose source such as "token→pools response
 * for this mint") match nothing and contribute no time — they are
 * not evidence of a retrieval time.
 *
 * What this module does NOT do: it does not re-derive figures,
 * change classifications, or touch methodology. The mount decides
 * which recorded time to pass for each claim (see the mount table
 * in `@/components/FreshnessLabel`); this module only classifies
 * the time it is given and resolves ledger matches.
 */

export const FRESHNESS_HOURS = 24;

export const FRESHNESS_THRESHOLD_MS = FRESHNESS_HOURS * 60 * 60 * 1000;

export type Freshness = "fresh" | "stale" | "unknown";

/** The UI words for each freshness state. Colour never carries
 *  meaning alone: every label renders its word (see
 *  `FreshnessLabel`). */
export const FRESHNESS_WORDS: Record<Freshness, string> = {
  fresh: "Fresh",
  stale: "Stale",
  unknown: "Freshness unknown",
};

/** One line, plain English: what each label means, including the
 *  threshold. Rendered once per report by `FreshnessLegend`. */
export const FRESHNESS_LEGEND =
  "Fresh means observed within the last 24 hours; Stale means " +
  "observed more than 24 hours ago; Freshness unknown means no " +
  "observation time was recorded.";

/** Parse an ISO timestamp, or null when it is absent or
 *  unparseable. An unparseable timestamp never makes a claim
 *  stale — it makes it unknown. */
export function parseObservationTime(
  value: string | null | undefined,
): Date | null {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed;
}

/** Age of an observation in milliseconds at `now`, or null when
 *  the observation time is absent or unparseable. Future times
 *  clamp to 0 (clock skew never reads as negative age). */
export function observationAgeMs(
  observedAt: string | null | undefined,
  now: Date | number | string = new Date(),
): number | null {
  const observed = parseObservationTime(observedAt);
  if (observed === null) return null;
  // A numeric `now` is epoch milliseconds (Date.now()); stringifying
  // it would make `new Date("1765268246000")` an Invalid Date.
  const moment =
    now instanceof Date
      ? now
      : typeof now === "number"
        ? new Date(now)
        : parseObservationTime(now);
  if (moment === null || Number.isNaN(moment.getTime())) return null;
  return Math.max(0, moment.getTime() - observed.getTime());
}

/** Fresh / Stale / Freshness-unknown for a recorded observation
 *  time. `now` is injectable so tests and the render harness can
 *  pin it; the live mount omits it and classifies at render time.
 *  A missing or unparseable time is "unknown" — never guessed. */
export function classifyFreshness(
  observedAt: string | null | undefined,
  now: Date | number | string = new Date(),
): Freshness {
  const ageMs = observationAgeMs(observedAt, now);
  if (ageMs === null) return "unknown";
  return ageMs > FRESHNESS_THRESHOLD_MS ? "stale" : "fresh";
}

export interface EvidenceLedgerEntry {
  filename: string;
  sha256: string;
  timestamp_utc?: string | null;
}

const SHA256_RE = /\b[0-9a-fA-F]{64}\b/;

/** The stored-file retrieval time behind a finding, from its
 *  evidence refs and the report's evidence ledger — or null when
 *  no ref matches a stored entry.
 *
 *  Matching: a ref names a stored file by its filename
 *  ("evidence 20261203T110635Z_boundary-trade-….json sha256 …")
 *  or by its sha256 hash. Filename match wins over sha match
 *  when both are present. Of the matched entries, the EARLIEST
 *  `timestamp_utc` is returned: the claim is only as fresh as
 *  its oldest supporting evidence. Entries without a recorded
 *  timestamp are skipped, never imputed. */
export function resolveEvidenceAsOf(
  evidenceRefs: string[] | null | undefined,
  evidenceEntries: EvidenceLedgerEntry[] | null | undefined,
): string | null {
  if (!evidenceRefs || evidenceRefs.length === 0) return null;
  if (!evidenceEntries || evidenceEntries.length === 0) return null;
  const byFilename = new Map<string, EvidenceLedgerEntry>();
  const bySha = new Map<string, EvidenceLedgerEntry>();
  for (const entry of evidenceEntries) {
    if (entry.filename) byFilename.set(entry.filename, entry);
    if (entry.sha256) bySha.set(entry.sha256.toLowerCase(), entry);
  }
  let earliest: Date | null = null;
  let earliestRaw: string | null = null;
  for (const ref of evidenceRefs) {
    let matched: EvidenceLedgerEntry | undefined;
    for (const filename of byFilename.keys()) {
      if (filename && ref.includes(filename)) {
        matched = byFilename.get(filename);
        break;
      }
    }
    if (!matched) {
      const sha = ref.match(SHA256_RE)?.[0]?.toLowerCase();
      if (sha) matched = bySha.get(sha);
    }
    if (!matched) continue;
    const observed = parseObservationTime(
      matched.timestamp_utc ?? null,
    );
    if (observed === null) continue;
    if (earliest === null || observed.getTime() < earliest.getTime()) {
      earliest = observed;
      earliestRaw = matched.timestamp_utc as string;
    }
  }
  return earliestRaw;
}
