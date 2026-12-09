import type { Metadata } from "next";
import { Suspense } from "react";
import { JudgePage } from "@/components/JudgePage";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = {
  title: "Tailproof — Judge verification",
  description:
    "Run a live JOB investigation in 60–90 seconds on a warm run with no keys and no sign-in, or replay the frozen seeded JOB record with no network calls.",
};

/**
 * Judge verification route (insights-programme lane 7).
 *
 * `/judge` — the live path: one button runs a fresh JOB
 * investigation through the web-to-agent path and hands over to
 * the report. `/judge?demo=1` — fixture mode: the frozen seeded
 * JOB record renders from a bundled import, zero runtime fetches.
 * `useSearchParams` is runtime data, so the page stays behind a
 * Suspense boundary like the [id] route.
 */
export default function JudgeRoute() {
  return (
    <Suspense
      fallback={
        <div className="space-y-3" aria-label="Loading judge verification">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      }
    >
      <JudgePage />
    </Suspense>
  );
}
