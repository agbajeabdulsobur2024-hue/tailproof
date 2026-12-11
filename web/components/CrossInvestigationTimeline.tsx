/**
 * Cross-investigation timeline (readability programme, Phase 2, R2).
 *
 * Timelines across investigations, plus the comparison visual
 * for the same mint over time: the first completed run next to
 * the latest one (from `deriveCrossInvestigationTimeline`,
 * web/lib/relationshipGraph.ts), with the events of both runs
 * merged into one ordered timeline.
 *
 * Every event is tagged with the run it came from. The same
 * on-chain event (a pool creation, the measurement horizon T)
 * appears once per run that records it — the run tag is what
 * makes the repetition honest: it shows the event was
 * re-recorded, not that it happened twice.
 *
 * A figure a run did not measure renders as "Not measured in
 * this run" — never zero, never carried forward from the other
 * run. The run summary compares what each run actually
 * established: pools discovered, pools measured, holders,
 * first-24h volume, and the conclusion assessment. No score,
 * no verdict, no ranking, no "improved / worsened" — a change
 * is a measured difference only.
 *
 * The timeline is an ordered list with hairline rules and mono
 * numerals (DESIGN.md rule 2: a sequence is an ordered list,
 * never boxes). Each run links to its own investigation page,
 * which ships.
 */
"use client";

import Link from "next/link";
import { useMemo } from "react";
import {
  deriveCrossInvestigationTimeline,
  type CrossInvestigationRun,
} from "@/lib/relationshipGraph";
import { formatUsd, formatUtc } from "@/lib/format";
import { EyebrowLabel, SurfaceCard } from "@/components/ui/telemetry";

function formatFigure(value: string | null): string {
  if (value === null) return "Not measured in this run";
  return formatUsd(value);
}

export function CrossInvestigationTimeline({
  runs,
}: {
  runs: CrossInvestigationRun[];
}) {
  const data = useMemo(
    () => deriveCrossInvestigationTimeline(runs),
    [runs],
  );
  if (data.runs.length === 0) return null;

  return (
    <section aria-labelledby="cross-investigation-timeline-heading">
      <SurfaceCard className="space-y-5">
        <div>
          <EyebrowLabel>Across investigations</EyebrowLabel>
          <h2
            id="cross-investigation-timeline-heading"
            className="mt-1 text-base sm:text-lg font-semibold text-ink leading-snug"
          >
            What changed between runs
          </h2>
          <p className="mt-1 text-sm leading-relaxed text-muted">
            {data.runs.length === 1
              ? "One completed run for this token — the timeline below is that run's events."
              : `${data.runs.length} completed runs for this token — the first run next to the latest, and their events on one timeline.`}{" "}
            A figure a run did not measure is shown as not measured
            in that run, never carried forward.
          </p>
        </div>

        {/* Run comparison: what each run established. */}
        <div>
          <EyebrowLabel>Run comparison</EyebrowLabel>
          <ul className="mt-2 space-y-3">
            {data.runs.map((run, index) => (
              <li
                key={run.investigationId}
                className="rounded-[var(--radius-card)] border border-border p-3 space-y-1"
              >
                <p className="text-sm leading-relaxed">
                  <span className="font-semibold text-ink">
                    {data.runs.length === 1
                      ? "This run"
                      : index === 0
                        ? "First run"
                        : index === data.runs.length - 1
                          ? "Latest run"
                          : `Run ${index + 1}`}
                  </span>{" "}
                  <Link
                    href={`/investigations/${run.investigationId}`}
                    className="font-mono text-xs text-accent underline-offset-4 hover:underline break-all"
                  >
                    {run.investigationId.slice(0, 8)}…
                  </Link>
                  {run.generatedAt && (
                    <span className="text-muted">
                      {" "}
                      — {formatUtc(run.generatedAt)}
                    </span>
                  )}
                </p>
                <p className="text-sm leading-relaxed text-muted">
                  {run.poolsDiscovered !== null
                    ? `${run.poolsDiscovered} pools discovered, ${run.poolsMeasured ?? 0} measured`
                    : "Pool count not recorded"}
                  {"; "}
                  {run.holders !== null
                    ? `${run.holders.toLocaleString("en-US")} holders`
                    : "holders not measured in this run"}
                  {"; "}
                  first-24h volume{" "}
                  <span className="font-semibold text-ink">
                    {formatFigure(run.volumeUsd)}
                  </span>
                  {run.volumeUsd !== null &&
                    (run.volumeComplete === true
                      ? " (complete)"
                      : " (partial — lower bound)")}
                  {run.tradeCount !== null &&
                    `, ${run.tradeCount.toLocaleString("en-US")} trades`}
                  {"."}
                </p>
                {run.assessment && (
                  <p className="text-sm leading-relaxed text-muted">
                    Conclusion:{" "}
                    <span className="font-semibold text-ink">
                      {run.assessment}
                    </span>
                  </p>
                )}
              </li>
            ))}
          </ul>
        </div>

        {/* Merged timeline across runs. */}
        {data.events.length > 0 && (
          <div>
            <EyebrowLabel>Timeline across runs</EyebrowLabel>
            <ol className="mt-2">
              {data.events.map((event, index) => (
                <li
                  key={`${event.runId ?? "single"}:${event.key}:${event.iso}`}
                  className="flex gap-3 border-t border-border py-3 first:border-t-0 first:pt-0 last:pb-0"
                >
                  <span className="font-mono text-sm text-faint shrink-0">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm leading-relaxed">
                      <span className="font-semibold text-ink">
                        {event.label}
                      </span>{" "}
                      —{" "}
                      <span className="tabular-data">
                        {formatUtc(event.iso)}
                      </span>
                      {event.runLabel && (
                        <span className="text-muted">
                          {" "}
                          · {event.runLabel}
                        </span>
                      )}
                    </p>
                    <p className="text-sm leading-relaxed text-muted">
                      {event.detail}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        )}
      </SurfaceCard>
    </section>
  );
}
