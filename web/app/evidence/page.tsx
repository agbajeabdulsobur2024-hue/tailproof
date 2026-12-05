import { EvidenceSearchView } from "@/components/EvidenceSearchView";
import { fetchRecentServer } from "@/lib/api";

/**
 * Evidence (spec §3.1): search stored evidence by token, mint,
 * pool, transaction, investigation or source. There is no backend
 * evidence-search route on main, so the page searches what the web
 * can already fetch — the stored investigation list plus each
 * stored full record — and says how many records it searched.
 * Stored records only: no live calls, no re-investigation.
 */
export default async function EvidencePage() {
  const { items, unavailableDetail } = await fetchRecentServer(100);
  return (
    <div className="space-y-6">
      <section aria-label="Evidence">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Evidence
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-fg-muted">
          Every finding carries its evidence: transaction signatures,
          pool addresses, and stored files with sha256 hashes. Search
          the stored investigations — or open one and read its
          evidence index.
        </p>
      </section>
      <EvidenceSearchView
        items={items}
        unavailableDetail={unavailableDetail}
      />
    </div>
  );
}
