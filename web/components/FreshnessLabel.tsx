/**
 * FreshnessLabel — per-claim freshness labels and "as of"
 * timestamps for the investigation report (insights programme,
 * lane 1).
 *
 * The report records when each piece of evidence was observed
 * but never said whether an observation is still fresh. These
 * components close that gap using ONLY timestamps the evidence
 * already records. A claim with no recorded time renders
 * "Freshness unknown" — never a guessed or imputed time.
 *
 * Design (Precision Paper & Ink Telemetry + DESIGN.md):
 * - Pill badge, mono 10px uppercase, word always present —
 *   colour never carries meaning alone (spec §1; the `Badge`
 *   variants already carry the tints: `verified` green Fresh,
 *   `warn` amber Stale, `muted` grey unknown).
 * - Non-interactive: no hover state, no transition, no button
 *   (DESIGN.md rule 3). No new routes, no duplicated facts
 *   (rules 4, 6): the legend mounts exactly once, in the header.
 * - No score, verdict, or safe/scam language anywhere.
 *
 * MOUNT POINTS — the merge coordinator wires these into
 * `web/components/ReportView.tsx` (this lane does NOT edit that
 * file: the at-a-glance strip lane owns changes to it in
 * parallel). Each mount below names its anchor in the base
 * (7faa1dd) file; none overlaps the strip's insertion region
 * (after the header block, above Section A).
 *
 * M1 — Report-level freshness (ReportHeader, Row 3 "Generated
 *   …" line): <ClaimFreshness observedAt={generatedAt} /> beside
 *   the Generated timestamp, and <FreshnessLegend /> once
 *   directly beneath Row 3.
 * M2 — §A findings (FindingRow evidence line): for engine
 *   structured findings, <FindingFreshness finding={f}
 *   evidenceEntries={report.evidence_entries}
 *   checkTime={generatedAt} />; for the locally-derived findings
 *   list, pass each finding's recorded time per the table in
 *   IMPLEMENT_REPORT.md (boundary → its evidence refs resolved
 *   against the ledger; trading / pool-set / identity → the
 *   recorded check time `generatedAt`; originality →
 *   `report.creator?.observed_at_utc ?? null`; unmeasured /
 *   unestablished → null, rendering "Freshness unknown").
 * M3 — §G risk facts ("Evidence: … — observed …" line):
 *   <ClaimFreshness observedAt={fact.observed_at_utc} />.
 * M4 — §F evidence ledger (EvidenceIndex `StoredFileLine`, both
 *   modes, beside "Stored {timestamp}"): <EvidenceFreshness
 *   entry={entry} />.
 *
 * `checkTime` in FindingFreshness is the mount's explicit
 * decision, not an invention by this component: it is the
 * report's recorded check time (`generated_at_utc`), which the
 * report already attributes to run-time provider observations
 * ("CoinGecko (cached, checked {generatedAt})"). It applies
 * only when none of the finding's refs matches a stored file;
 * pass null to render "Freshness unknown" instead.
 */

"use client";

import { Badge } from "@/components/ui/badge";
import { formatGeneratedAt } from "@/lib/format";
import {
  FRESHNESS_LEGEND,
  FRESHNESS_WORDS,
  classifyFreshness,
  resolveEvidenceAsOf,
  type EvidenceLedgerEntry,
} from "@/lib/freshness";
import type { StructuredFinding } from "@/lib/types";

/** The threshold, in words, for the `title` tooltip on every
 *  label: the rule behind Fresh / Stale is visible wherever the
 *  label is, not only in the legend. */
const THRESHOLD_TITLE =
  "Fresh means observed within the last 24 hours; Stale means " +
  "observed more than 24 hours ago.";

/**
 * One claim's freshness: pill label + its "as of" timestamp.
 * `observedAt` is the recorded observation time for this claim
 * (or null when none was recorded). `now` is injectable for
 * tests; the live mount omits it and classifies at render time.
 */
export function ClaimFreshness({
  observedAt,
  now,
}: {
  observedAt: string | null | undefined;
  now?: Date | number | string;
}) {
  const freshness = classifyFreshness(observedAt, now);
  const variant =
    freshness === "fresh"
      ? "verified"
      : freshness === "stale"
        ? "warn"
        : "muted";
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      <Badge variant={variant} title={THRESHOLD_TITLE}>
        {FRESHNESS_WORDS[freshness]}
      </Badge>
      {observedAt ? (
        <span
          className="font-mono text-[11px] text-fg-faint"
          title={THRESHOLD_TITLE}
        >
          As of {formatGeneratedAt(observedAt)}
        </span>
      ) : (
        <span className="font-mono text-[11px] text-fg-faint">
          No observation time recorded
        </span>
      )}
    </span>
  );
}

/**
 * Freshness for one engine structured finding: resolves its
 * "as of" from its evidence refs against the report's evidence
 * ledger (earliest matched retrieval time), falling back to the
 * report's recorded check time (`checkTime`) only when no ref
 * matches a stored file. Pass `checkTime={null}` to render
 * "Freshness unknown" for unmatched findings instead.
 */
export function FindingFreshness({
  finding,
  evidenceEntries,
  checkTime,
  now,
}: {
  finding: StructuredFinding;
  evidenceEntries: EvidenceLedgerEntry[];
  checkTime?: string | null;
  now?: Date | number | string;
}) {
  const observedAt =
    resolveEvidenceAsOf(finding.evidence_refs, evidenceEntries) ??
    checkTime ??
    null;
  return <ClaimFreshness observedAt={observedAt} now={now} />;
}

/**
 * Freshness for one stored evidence file in the §F ledger:
 * the file's own recorded retrieval time, or "Freshness unknown"
 * when the entry carries none.
 */
export function EvidenceFreshness({
  entry,
  now,
}: {
  entry: EvidenceLedgerEntry;
  now?: Date | number | string;
}) {
  return (
    <ClaimFreshness observedAt={entry.timestamp_utc ?? null} now={now} />
  );
}

/**
 * The threshold, stated once per report (mount M1, beneath the
 * header's Generated row). One fact in exactly one place.
 */
export function FreshnessLegend() {
  return (
    <p className="text-xs leading-relaxed text-fg-faint">
      {FRESHNESS_LEGEND}
    </p>
  );
}
