import { Suspense } from "react";
import { HistoryList } from "@/components/HistoryList";
import { EyebrowLabel } from "@/components/ui/telemetry";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchRecentServer } from "@/lib/api";

/**
 * History: investigation index, newest first. Repeated checks of
 * one token group under its latest check in HistoryList. Rows show
 * token, plain conclusion and date; figures live in full reports.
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
          Every investigation, newest first. Repeated checks of one
          token are grouped under its latest check. Open one to
          re-read its full report, evidence and blind spots. A
          running investigation continues in place when you open it.
        </p>
        <p className="mt-1 text-xs text-faint">
          Historical findings — not current market conditions. No safety score, no safe or scam call.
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
