/**
 * UnknownsPanel — UNKNOWN as a first-class, prominent outcome
 * (insights programme, lane 2: insight-02-unknown).
 *
 * The counted list itself is derived in `web/lib/unknowns.ts`
 * (`collectUnknowns`) from the same investigation record the report
 * sections read — one source of truth, no score, no verdict, nothing
 * invented. This file is the render layer only.
 *
 * MOUNT POINT (for the merge coordinator — this file is standalone;
 * do not edit ReportView here):
 *   import { UnknownsPanel } from "@/components/UnknownsPanel";
 *   …inside ReportView's return, as the first child of the root
 *   `<div className="space-y-12 sm:space-y-14 xl:max-w-3xl">`,
 *   directly below the at-a-glance strip when that lane has landed
 *   and above Section A (Overview):
 *     <UnknownsPanel investigation={investigation} />
 *   `investigation` is already in scope there. No other wiring is
 *   needed: the panel reads the same record the sections read.
 *
 * DESIGN: Precision Paper & Ink Telemetry. One SurfaceCard (12px
 * radius, surface, hairline). UNKNOWN wears the grey muted badge,
 * never red, never amber. No hover state on non-interactive rows
 * (DESIGN.md rule 3); the section links are plain accent links with
 * no transition. No new motion, no new dependencies.
 */

import { Badge } from "@/components/ui/badge";
import { SurfaceCard } from "@/components/ui/telemetry";
import { collectUnknowns } from "@/lib/unknowns";
import { AudienceLead, useAudienceMode } from "@/components/AudienceMode";
import type { Investigation } from "@/lib/types";

/**
 * The prominent UNKNOWN count + list. Mounted at the top of the
 * report (see the mount point in the file header). Renders nothing
 * when the investigation has no stored report — ReportView already
 * covers that case with its own message.
 */
export function UnknownsPanel({
  investigation,
}: {
  investigation: Investigation;
}) {
  const { mode } = useAudienceMode();
  const items = collectUnknowns(investigation);
  if (!investigation.report) return null;
  const count = items.length;

  return (
    <section
      id="unknowns"
      aria-label={mode === "beginner" ? "Blind spots — what we still cannot see" : "What this investigation could not establish"}
      data-audience-mode={mode}
      data-unknowns-count={count}
    >
      <SurfaceCard>
        <AudienceLead surface="unknowns" />
        <p className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="font-mono text-2xl font-semibold text-fg tabular-nums">
            {count} unknown{count === 1 ? "" : "s"}
          </span>
          <Badge variant="muted">UNKNOWN</Badge>
        </p>
        <p className="mt-2 text-sm leading-relaxed text-fg-muted">
          {mode === "beginner"
            ? "Unknown means we could not prove it. It is never counted as zero, and never filled in with a guess."
            : "UNKNOWN means not established by this investigation. Missing is never zero — an unanswered question is listed here, never filled in with an assumption."}
        </p>
        {count === 0 ? (
          <p className="mt-3 text-sm leading-relaxed text-fg-muted">
            Everything this investigation set out to establish was
            established.
          </p>
        ) : (
          <ol className="mt-4">
            {items.map((item, i) => (
              <li
                key={item.id}
                className="border-t border-line py-3 first:border-t-0 first:pt-0"
              >
                <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm">
                  <span className="font-mono text-xs text-fg-faint tabular-nums">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <Badge variant="muted">UNKNOWN</Badge>
                  <span className="text-[15px] font-semibold tracking-tight text-fg">
                    {item.title}
                  </span>
                </p>
                <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">
                  {item.reason}
                </p>
                <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
                  What was tried: {item.attempt}
                </p>
                <p className="mt-1.5 text-xs">
                  <a
                    href={item.href}
                    className="text-accent underline-offset-4 hover:underline"
                  >
                    {item.source} ↓
                  </a>
                </p>
              </li>
            ))}
          </ol>
        )}
      </SurfaceCard>
    </section>
  );
}
