/**
 * TimeComparisonView — "what changed since" (insight lane 6).
 *
 * Pure render of a TimeComparison record
 * (web/lib/time-comparison.ts): the stored first investigation
 * for a mint next to the stored latest one, field by field, each
 * figure carrying the timestamp it was measured at. A figure
 * measured in one run and not the other is shown as "Not
 * measured in the first/latest run" — never imputed, never
 * carried forward silently. A change is a measured difference
 * only: the difference pill says higher / lower / equal /
 * different, never improved / worsened. No score, no verdict,
 * no ranking.
 *
 * MOUNT POINT — for the merge coordinator (this lane does not
 * edit any page file; another lane owns backend/main.py and the
 * endpoint wiring):
 *
 *   import { TimeComparisonView } from "@/components/TimeComparisonView";
 *   import { fetchTimeComparison } from "@/lib/time-comparison";
 *
 *   const comparison = await fetchTimeComparison(mint);
 *   <TimeComparisonView comparison={comparison} />
 *
 * Suggested mount: the investigation page for a mint with two or
 * more completed investigations (below the report), and a link
 * from the history row of the latest run. The two run links below
 * go to /investigations/[id], which ships. The endpoint
 * GET /api/time-comparison?mint=... is wired by the coordinator
 * onto backend.time_comparison.build_time_comparison_for_mint.
 *
 * Design: one SurfaceCard holding an ordered list of rows with
 * hairline rules (DESIGN.md rules 1–2: unlike content never
 * shares a uniform grid of identical cards; a sequence is a list,
 * not boxes). Figures are tabular-data mono (spec §3.1). Rows are
 * not interactive, so they carry no hover state (rule 3). No
 * animation: this is a repeatedly-read table, and per the emil
 * skill a repeatedly-seen surface does not animate. No
 * transition-all / transition-colors anywhere in this file.
 */
import Link from "next/link";
import { ComparabilityBadge } from "@/components/ComparabilityBadge";
import {
  ClassificationPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import type {
  TimeComparison,
  TimeComparisonRow,
} from "@/lib/time-comparison";

/** Short clock time for a measured-at timestamp (UTC, as stored). */
function formatMeasuredAt(value: string | null): string {
  if (!value) return "—";
  return value.replace("T", " ").replace("Z", " UTC");
}

/** Difference pill label. The difference describes the FIRST
 *  value relative to the latest (Tier 1 convention), so the label
 *  names the side it describes. */
function differenceLabel(row: TimeComparisonRow): string | null {
  if (row.comparable !== "yes" || row.difference === null) return null;
  if (row.difference === "not-comparable") return null;
  if (row.difference === "different") return "Different";
  if (row.difference === "equal") return "Equal";
  return `First run ${row.difference}`;
}

/** Classification pill tone (same mapping as CompareView). */
function classificationTone(
  word: string | null,
): "exact" | "partial" | "neutral" {
  if (word === "EXACT" || word === "VERIFIED") return "exact";
  if (word === "PARTIAL" || word === "APPROXIMATE" || word === "MEDIUM")
    return "partial";
  return "neutral";
}

function displayValue(
  value: string | number | null,
  notMeasuredIn: "first" | "latest" | null,
  side: "first" | "latest",
): string {
  if (value === null || value === "") {
    return notMeasuredIn === side
      ? `Not measured in the ${side} run`
      : "Not measured";
  }
  return String(value);
}

function ValueLine({
  label,
  value,
  measuredAt,
  classification,
  notMeasuredIn,
  side,
}: {
  label: string;
  value: string | number | null;
  measuredAt: string | null;
  classification: string | null;
  notMeasuredIn: "first" | "latest" | null;
  side: "first" | "latest";
}) {
  const missing = value === null || value === "";
  return (
    <div className="min-w-0">
      <p className="text-xs font-medium text-muted">{label}</p>
      <p
        className={
          "tabular-data mt-1 font-mono text-sm break-words " +
          (missing ? "text-faint" : "text-ink")
        }
      >
        {displayValue(value, notMeasuredIn, side)}
      </p>
      {classification && !missing && (
        <ClassificationPill
          label={classification}
          tone={classificationTone(classification)}
          className="mt-2"
        />
      )}
      <p className="mt-2 text-xs text-faint">
        Measured {formatMeasuredAt(measuredAt)}
      </p>
    </div>
  );
}

function TimeRow({ row }: { row: TimeComparisonRow }) {
  const diff = differenceLabel(row);
  return (
    <li className="border-t border-border py-4 first:border-t-0 first:pt-0 last:pb-0">
      <div className="flex items-start justify-between gap-2">
        <EyebrowLabel>{row.label}</EyebrowLabel>
        {diff && (
          <ClassificationPill label={diff} tone="neutral" />
        )}
      </div>
      <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <ValueLine
          label="First run"
          value={row.value_first}
          measuredAt={row.measured_at_first}
          classification={row.classification_first}
          notMeasuredIn={row.not_measured_in}
          side="first"
        />
        <ValueLine
          label="Latest run"
          value={row.value_latest}
          measuredAt={row.measured_at_latest}
          classification={row.classification_latest}
          notMeasuredIn={row.not_measured_in}
          side="latest"
        />
      </div>
      <div className="mt-3">
        <ComparabilityBadge
          comparable={row.comparable}
          reason={row.comparability_reason}
        />
      </div>
    </li>
  );
}

export function TimeComparisonView({
  comparison,
}: {
  comparison: TimeComparison;
}) {
  const { first, latest } = comparison;
  return (
    <section aria-label="What changed since the first memo">
      <EyebrowLabel>What changed since</EyebrowLabel>
      <h2 className="mt-3 text-[18px] font-bold leading-[1.2] tracking-[-0.025em] text-ink">
        First memo vs latest memo
      </h2>
      <p className="mt-4 max-w-2xl text-sm leading-[1.6] text-muted">
        The first stored investigation for this token, next to the
        latest one. Every figure carries the time it was measured
        at; a figure one run did not measure is labelled as such,
        never filled in. A difference is a measured difference
        only — no score, no verdict.
      </p>
      <p className="mt-4 font-mono text-xs leading-relaxed text-faint break-words">
        {comparison.mint}
      </p>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-faint">
        <span>
          First run:{" "}
          <Link
            href={`/investigations/${first.investigation_id}`}
            className="underline underline-offset-2"
          >
            {formatMeasuredAt(first.generated_at_utc)}
          </Link>
        </span>
        <span>
          Latest run:{" "}
          <Link
            href={`/investigations/${latest.investigation_id}`}
            className="underline underline-offset-2"
          >
            {formatMeasuredAt(latest.generated_at_utc)}
          </Link>
        </span>
        {comparison.gap_hours !== null && (
          <span>{comparison.gap_hours}h apart</span>
        )}
      </div>
      {comparison.difference_summary && (
        <p className="mt-4 max-w-2xl text-sm leading-[1.6] text-ink">
          {comparison.difference_summary}
        </p>
      )}
      <SurfaceCard className="mt-6">
        <ol>
          {comparison.field_comparisons.map((row) => (
            <TimeRow key={row.field} row={row} />
          ))}
        </ol>
      </SurfaceCard>
      <p className="mt-4 text-xs text-faint">
        Stored reports only — no live calls, no re-investigation.
        Historical findings, not current market conditions.
      </p>
    </section>
  );
}
