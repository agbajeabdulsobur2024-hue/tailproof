import type { Metadata } from "next";
import { Suspense } from "react";
import { JudgePage } from "@/components/JudgePage";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = {
  title: "Tailproof — Judge verification",
  description:
    "See Tailproof investigate a Solana token and keep watching after you leave. Recorded specimen and frozen demo need no account; a live run can take a few minutes.",
};

/**
 * Judge verification route (insights-programme lane 7).
 *
 * `/judge` — the live path: one button runs a fresh JOB
 * investigation through the web-to-agent path and hands over to
 * the report. `/judge?demo=1` — fixture mode: the frozen demo
 * JOB record renders from a bundled import, zero runtime fetches.
 * `useSearchParams` is runtime data, so the page stays behind a
 * Suspense boundary like the [id] route.
 */
export default function JudgeRoute() {
  return (
    <>
      <section aria-label="Watching specimen at a glance" className="mx-auto mb-8 max-w-3xl border border-border p-4 md:p-5">
        <p className="text-xs font-semibold tracking-wide text-accent uppercase">
          Autonomous watching · recorded specimen · no account needed
        </p>
        <h1 className="mt-2 text-lg font-semibold">
          You leave. The token changes. Nobody is watching — until now.
        </h1>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Rule as written: “Alert me if the price moves 10% from the
          baseline, check every hour for 7 days.” Strict preview first:
          nothing runs until you confirm what will be checked, how
          often, when it stops, and what Tailproof will never do.
          Recorded replay of stored 3 December 2026 JOB observations,
          minutes apart: baseline, six skipped checks and one fired.
          No alert went out in the replay. On a live rule, a firing
          re-investigates and alerts you in the app, and on Telegram
          if your account is linked. It never trades for you.
        </p>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Withheld: liquidity in the other 26 pools found in the
          stored 10 December 2026 demo record — only 1 of 27 was
          measured then. Evidence receipt: all 9 stored files from
          that demo investigation are listed below with fingerprints;
          Verify checks internal consistency, not independent proof.
        </p>
      </section>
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
    </>
  );
}
