import { Suspense } from "react";
import InvestigationPage from "@/components/InvestigationPage";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Screen B route. The `params` promise is awaited inside a
 * Suspense-wrapped inner component, and the client page uses
 * `useSearchParams` (for the optional `?q=` first assistant
 * question) — both are runtime data, so both stay behind the
 * boundary instead of blocking prerendering.
 */
async function InvestigationRouteInner({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <InvestigationPage id={id} />;
}

export default function InvestigationRoute({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  return (
    <Suspense
      fallback={
        <div className="space-y-3" aria-label="Loading investigation">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      }
    >
      <InvestigationRouteInner params={params} />
    </Suspense>
  );
}
