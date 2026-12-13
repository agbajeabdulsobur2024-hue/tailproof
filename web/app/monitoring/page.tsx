import { Suspense } from "react";
import { MonitorView } from "@/components/MonitorView";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Monitoring (spec §3.1): subscriptions, observations, events.
 * The view calls the real WS5 backend through the same-origin
 * public API, credentialed by the signed-in session; when the
 * deployment's public surface is disabled or this browser is
 * signed out, it renders the honest gated state instead of data
 * — never a failure, never fake data.
 *
 * The optional `?mint=` prefill (from an investigation's "Keep
 * watching this token" link) is runtime data, so it stays behind
 * a Suspense boundary — same pattern as /compare — letting the
 * static shell prerender under Cache Components.
 */
async function MonitoringRouteInner({
  searchParams,
}: {
  searchParams: Promise<{ mint?: string }>;
}) {
  const { mint } = await searchParams;
  return <MonitorView initialMint={mint ?? null} />;
}

export default function MonitoringPage({
  searchParams,
}: {
  searchParams: Promise<{ mint?: string }>;
}) {
  return (
    <div className="space-y-6">
      <section aria-label="Monitoring">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Monitoring
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-fg-muted">
          You leave. The token changes. Write a watch rule in plain
          words, confirm the strict preview, and Tailproof checks on
          its own — every check logged fired, skipped or gap. Creating
          a rule needs sign-in; the recorded specimen on the judge page
          needs no account. It alerts you; it never trades for you.
        </p>
      </section>
      <Suspense
        fallback={
          <div className="space-y-3" aria-label="Loading your watch rules">
            <p className="text-sm text-fg-muted">
              Loading your watch rules…
            </p>
            <Skeleton className="h-8 w-2/3" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        }
      >
        <MonitoringRouteInner searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
