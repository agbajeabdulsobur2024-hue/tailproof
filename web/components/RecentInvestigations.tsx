import Link from "next/link";
import { AudienceLead } from "@/components/AudienceMode";
import { Badge } from "@/components/ui/badge";
import type { InvestigationSummary } from "@/lib/types";
import { INSUFFICIENT_EVIDENCE } from "@/lib/types";
import { formatGeneratedAt, shortAddress } from "@/lib/format";

function verdictBadge(inv: InvestigationSummary) {
  if (inv.status === "running")
    return <Badge variant="info">Running</Badge>;
  if (inv.status === "failed") return <Badge variant="danger">Failed</Badge>;
  if (!inv.verdict) return null;
  if (inv.verdict === INSUFFICIENT_EVIDENCE)
    return <Badge variant="warn">Insufficient evidence</Badge>;
  // Full verdict wording on desktop; the short form on phones, where
  // the row is already 4 lines tall and the full verdict appears in
  // the reason line below (R-13).
  return (
    <Badge variant="accent">
      <span className="sm:hidden">Checks run</span>
      <span className="hidden sm:inline">
        Checks run — no risk conclusion
      </span>
    </Badge>
  );
}

/**
 * P0 history surface: the recent-investigations monitor (MON) on
 * screen A (terminal.html §3.1, §7). A compact table-like list —
 * mint, verdict, timestamp, duration — with no card per row and no
 * operations metadata (the per-run CoinGecko call count is not
 * shown here or anywhere in the UI). Historical findings are
 * labelled with their timestamp — they are not current market
 * conditions. Long mints truncate in the middle; the full mint is
 * the investigation itself, one tap away.
 */
export function RecentInvestigations({
  items,
  unavailable,
  unavailableDetail,
}: {
  items: InvestigationSummary[] | null;
  unavailable: boolean;
  /** Backend 503 detail when the store is down; generic text otherwise. */
  unavailableDetail?: string | null;
}) {
  const dedupedItems = items
    ? items.filter(
        (inv, index) =>
          items.findIndex((other) => other.mint === inv.mint) === index,
      )
    : items;
  const hasItems =
    !unavailable && dedupedItems !== null && dedupedItems.length > 0;
  return (
    <section id="recent" aria-label="Recent investigations" className="scroll-mt-20">
      <AudienceLead surface="recent" className="mb-3" headingClassName="text-sm" />
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 className="sr-only">Recent investigations</h2>
        <span className="text-xs text-fg-faint">
          Historical findings — not current market conditions
        </span>
      </div>

      {unavailable || items === null ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          {unavailableDetail ??
            "Recent investigations are unavailable right now — Tailproof couldn't load them. Starting a new investigation would fail too until the service is back; nothing here is cached or faked."}
        </p>
      ) : (dedupedItems?.length ?? 0) === 0 ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          No investigations yet. Run your first one above — it will
          appear here with its conclusion and timestamp.
        </p>
      ) : (
        <ul className="divide-y divide-line border-y border-line">
          {(dedupedItems ?? []).map((inv) => (
            <li key={inv.investigation_id}>
              <Link
                href={`/investigations/${inv.investigation_id}`}
                className="group flex min-w-0 flex-col gap-1 py-3 transition-colors hover:bg-surface-2 sm:flex-row sm:items-center sm:gap-4 sm:px-2"
              >
                <span className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="min-w-0 font-mono text-sm break-all group-hover:underline group-hover:underline-offset-4">
                    {shortAddress(inv.mint, 8, 8)}
                  </span>
                  {verdictBadge(inv)}
                </span>
                <span className="flex items-center gap-3 text-xs text-fg-faint sm:ml-auto">
                  <span className="tabular-nums">
                    {formatGeneratedAt(inv.created_at)}
                  </span>
                  {inv.duration_s !== null && inv.duration_s !== undefined && (
                    <span className="tabular-nums">{inv.duration_s}s</span>
                  )}
                  <span className="inline-flex items-center gap-1 text-fg-muted">
                    {inv.status === "running" ? "Continue" : "Open"} ›
                  </span>
                </span>
                {inv.verdict_reason && (
                  <span className="line-clamp-1 text-sm text-fg-muted sm:hidden">
                    {inv.verdict_reason}
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {hasItems && (
        <p className="mt-4">
          <Link
            href="/history"
            className="text-accent underline-offset-4 hover:underline"
          >
            See all recent investigations →
          </Link>
        </p>
      )}
    </section>
  );
}
