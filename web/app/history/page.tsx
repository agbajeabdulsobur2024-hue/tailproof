import { Suspense } from "react";
import { HistoryList } from "@/components/HistoryList";
import { EyebrowLabel } from "@/components/ui/telemetry";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchRecentServer } from "@/lib/api";

/**
 * History (Screen E, UI brief §6): the investigation index. Rows,
 * not cards — token identity, investigation time, status, verdict —
 * with search and incremental loading beyond the home page's 10
 * rows. Uses the existing GET /api/investigations list endpoint
 * (max 100); no new backend surface was needed.
 *
 * WS3 repair: the original draft treated the fetchRecentServer
 * result as an array — it returns { items, unavailableDetail }.
 * The heading follows the home page (no eyebrow, no display font:
 * `font-display` is not a defined token, and "Dossier" belongs to
 * an unselected direction, not the Analytical Terminal identity).
 *
 * Spec §6.3 (Investigations): filterable index with tabular-data
 * columns for Liquidity, Volume, Pools Measured, Timestamp, and
 * ClassificationPill status badges. Route mapping: "Investigations
 * (/investigations)" is this list route /history — there is no
 * /investigations list page (/investigations/[id] is the report).
 * The row list itself lives in HistoryList (search, incremental
 * loading, compare-slot picker) and is untouched here; the spec's
 * tabular columns for Liquidity / Volume / Pools Measured cannot
 * be rendered from the list endpoint — InvestigationSummary
 * carries no liquidity, volume, or pools-measured fields, only
 * mint, status, verdict, duration, and timestamp — so that part
 * of §6.3 needs the list component's owner plus a backend field
 * decision, and is flagged to the coordinator rather than faked.
 * This page applies the spec's header system and tokens.
 */
async function HistorySection() {
  const { items, unavailableDetail } = await fetchRecentServer(100);
  if (items === null) {
    return (
      <p className="border-y border-border py-4 text-sm text-muted">
        {unavailableDetail ??
          "History is unavailable right now — this may be temporary; try reloading the page. Nothing here is cached or faked."}
      </p>
    );
  }
  return <HistoryList items={items} />;
}

export default function HistoryPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section aria-label="Investigation history">
        <EyebrowLabel>Investigations</EyebrowLabel>
        <h1 className="mt-3 text-[28px] font-bold leading-[1.2] tracking-[-0.025em] text-ink">
          History
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-[1.6] text-muted">
          Every investigation, newest first. Open one to re-read its
          report — and, in this browser, to pick up its assistant
          conversation where it left off. A running investigation
          continues in place when you open it.
        </p>
        <p className="mt-1 text-xs text-faint">
          Historical findings — not current market conditions.
        </p>
      </section>
      <Suspense
        fallback={
          <div className="space-y-2" aria-label="Loading history">
            <Skeleton className="h-11 w-full max-w-xl" />
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        }
      >
        <HistorySection />
      </Suspense>
    </div>
  );
}
