import type { Metadata } from "next";
import { Suspense } from "react";
import InvestigationPage from "@/components/InvestigationPage";
import { Skeleton } from "@/components/ui/skeleton";
import { serverApiBase } from "@/lib/api";

/**
 * Per-investigation share metadata (Phase E share-link feature):
 * a shared /investigations/[id] URL carries the token name and
 * the engine verdict in its preview. Best-effort — any fetch
 * failure falls back to the generic app metadata, and the verdict
 * is the engine's own text, never a safety claim.
 */
export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string }>;
}): Promise<Metadata> {
  try {
    const { id } = await params;
    const res = await fetch(
      `${serverApiBase()}/api/investigations/${encodeURIComponent(id)}`,
      { cache: "no-store" },
    );
    if (!res.ok) return {};
    const inv = (await res.json()) as {
      report?: {
        identity?: { name?: string | null; symbol?: string | null };
        verdict?: string | null;
        conclusion?: {
          assessment?: string | null;
          meaning?: { not_established?: string[] } | null;
        } | null;
      } | null;
    };
    const name = inv.report?.identity?.name ?? "Unknown token";
    const symbol = inv.report?.identity?.symbol
      ? ` / ${inv.report.identity.symbol}`
      : "";
    const verdict = inv.report?.verdict;
    const assessment = inv.report?.conclusion?.assessment;
    const blindSpot =
      inv.report?.conclusion?.meaning?.not_established?.[0];
    const title = `Tailproof — ${name}${symbol}`;
    // Conclusion gist + main blind spot, no price hype: a shared
    // link must not look blank or untrusted, and must not sell.
    const gist = assessment
      ? `Conclusion: ${assessment}.`
      : verdict
        ? `Investigation of ${name}${symbol}: evidence and blind spots shown.`
        : `Evidence-backed investigation of ${name}${symbol}.`;
    const description = blindSpot
      ? `${gist} Main blind spot: ${blindSpot}. No safety score.`
      : `${gist} Evidence and blind spots shown — no safety score.`;
    return {
      title,
      description,
      openGraph: { title, description, type: "website" },
      twitter: { card: "summary", title, description },
    };
  } catch {
    return {};
  }
}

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
  // Keyed by id: navigating to a different investigation remounts
  // the page with fresh polling/mode/selection state.
  return <InvestigationPage key={id} id={id} />;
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
