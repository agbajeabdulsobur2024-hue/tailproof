import { Suspense } from "react";
import { PendingInvestigationPage } from "@/components/PendingInvestigationPage";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * PR 2 (B1–B2): the mint journey's waiting room —
 * /investigations/pending?turn=<turn_id>&mint=<mint>&q=<question>.
 * MintForm submits the objective as an async assistant turn and
 * routes here; this page polls the turn until the linked agent
 * task reports an investigation id, then hands over to
 * /investigations/[id]. `useSearchParams` is runtime data, so
 * the page stays behind a Suspense boundary like the [id] route.
 */
export default function PendingInvestigationRoute() {
  return (
    <Suspense
      fallback={
        <div className="space-y-3" aria-label="Loading investigation">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-24 w-full" />
        </div>
      }
    >
      <PendingInvestigationPage />
    </Suspense>
  );
}
