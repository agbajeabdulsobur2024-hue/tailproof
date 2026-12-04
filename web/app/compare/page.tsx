import { Suspense } from "react";
import CompareView from "@/components/CompareView";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Screen D route — /compare?a=<investigation_id>&b=<investigation_id>.
 *
 * The search params are runtime data, so they stay behind a
 * Suspense boundary (same pattern as the investigation route).
 * The view itself fetches the comparison from the backend contract
 * (POST /api/comparisons) and renders loading / partial / error
 * states; a slot that is not a completed investigation is a
 * plain-language message, never an empty table.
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
  );
}
