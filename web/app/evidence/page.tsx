import { Suspense } from "react";
import { EvidenceSearchView } from "@/components/EvidenceSearchView";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchRecentServer } from "@/lib/api";
import { AudienceLead } from "@/components/AudienceMode";

/**
 * Evidence (spec §3.1): search stored evidence by token, mint,
 * pool, transaction, investigation or source. There is no backend
 * evidence-search route on main, so the page searches what the web
 * can already fetch — the stored investigation list plus each
 * stored full record — and says how many records it searched.
 * Stored records only: no live calls, no re-investigation.
 *
 * The list fetch lives in an async section behind Suspense (the
 * history page's pattern): the route streams instead of blocking
 * prerender on uncached data.
 */
async function EvidenceSection() {
  const { items, unavailableDetail } = await fetchRecentServer(100);
  return (
    <EvidenceSearchView
      items={items}
      unavailableDetail={unavailableDetail}
    />
  );
}

export default function EvidencePage() {
  return (
    <div className="space-y-6">
      <section aria-label="Evidence">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Evidence
        </h1>
        <AudienceLead surface="evidence-search" className="mt-4 max-w-2xl" headingClassName="sr-only" />
      </section>
      <Suspense
        fallback={
          <div className="space-y-2" aria-label="Loading evidence">
            <Skeleton className="h-11 w-full max-w-xl" />
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        }
      >
        <EvidenceSection />
      </Suspense>
    </div>
  );
}
