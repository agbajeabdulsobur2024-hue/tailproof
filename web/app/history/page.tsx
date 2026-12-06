import { Suspense } from "react";
import { HistoryList } from "@/components/HistoryList";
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
 */
async function HistorySection() {
  const { items, unavailableDetail } = await fetchRecentServer(100);
  if (items === null) {
    return (
      <p className="border-y border-line py-4 text-sm text-fg-muted">
        {unavailableDetail ??
          "History is unavailable right now — this may be temporary; try reloading the page. Nothing here is cached or faked."}
      </p>
    );
  }
  return <HistoryList items={items} />;
}

export default function HistoryPage() {
  return (
    <div className="space-y-6">
      <section aria-label="Investigation history">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          History
        </h1>
        <p className="mt-1 max-w-2xl text-sm leading-relaxed text-fg-muted">
          Every investigation, newest first. Open one to re-read its
          report — and, in this browser, to pick up its assistant
          conversation where it left off. A running investigation
          continues in place when you open it.
        </p>
        <p className="mt-1 text-xs text-fg-faint">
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
