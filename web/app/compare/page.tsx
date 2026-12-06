import { Suspense } from "react";
import CompareView from "@/components/CompareView";
import { EyebrowLabel } from "@/components/ui/telemetry";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Screen D route — /compare?a=<investigation_id>&b=<investigation_id>.
 *
 * The search params are runtime data, so they stay behind a
 * Suspense boundary (same pattern as the investigation route).
 * The view itself fetches the comparison from the backend contract
 * (a stored record is reused when one exists for the pair, else
 * POST /api/comparisons creates one) and renders loading / partial
 * / error states; a slot that is not a completed investigation is
 * a plain-language message, never an empty table.
 *
 * Spec §6.3 (Comparisons): side-by-side 2-column SurfaceCard
 * comparison grid where matching metric rows align horizontally
 * with tabular-data figures and ClassificationPill deltas. Route
 * mapping: "Comparisons (/comparisons)" is this route /compare —
 * there is no /comparisons route. The grid itself lives in
 * CompareView (slots a/b, stored-record reuse) and is untouched
 * here; this page applies the spec's header system and tokens,
 * and the grid styling is flagged to that component's owner.
 */
async function CompareRouteInner({
  searchParams,
}: {
  searchParams: Promise<{ a?: string; b?: string }>;
}) {
  const params = await searchParams;
  const aId = params.a ?? null;
  const bId = params.b ?? null;
  // Keyed per id pair: a new pair remounts the view (fresh loading
  // state, no stale comparison shown while the new one resolves).
  return <CompareView key={`${aId ?? ""}|${bId ?? ""}`} aId={aId} bId={bId} />;
}

export default function CompareRoute({
  searchParams,
}: {
  searchParams: Promise<{ a?: string; b?: string }>;
}) {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section aria-label="Compare investigations">
        <EyebrowLabel>Comparisons</EyebrowLabel>
        <h1 className="mt-3 text-[28px] font-bold leading-[1.2] tracking-[-0.025em] text-ink">
          Compare
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-[1.6] text-muted">
          Two completed investigations, side by side over the same
          fields. A difference is only stated where both values were
          measured the same way — otherwise the row says why they
          can&apos;t be compared. No score, no winner: just the two
          reports, next to each other.
        </p>
      </section>
      <Suspense
        fallback={
          <div className="space-y-3" aria-label="Loading comparison">
            <Skeleton className="h-8 w-2/3" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        }
      >
        <CompareRouteInner searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
