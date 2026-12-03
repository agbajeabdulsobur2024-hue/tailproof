import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { InvestigationSummary } from "@/lib/types";
import { INSUFFICIENT_EVIDENCE } from "@/lib/types";
import { formatGeneratedAt, formatInt, shortAddress } from "@/lib/format";

function verdictBadge(inv: InvestigationSummary) {
  if (inv.status === "running")
    return <Badge variant="info">Running</Badge>;
  if (inv.status === "failed") return <Badge variant="danger">Failed</Badge>;
  if (!inv.verdict) return <Badge variant="muted">No verdict</Badge>;
  if (inv.verdict === INSUFFICIENT_EVIDENCE)
    return <Badge variant="warn">Insufficient evidence</Badge>;
  return <Badge variant="accent">Checks run — no risk conclusion</Badge>;
}

/**
 * P0 history surface: the recent-investigations list on screen A.
 * A compact, table-like list — mint, verdict, timestamp — with no
 * card per row and no operations metadata (duration and CoinGecko
 * calls live in the report's footnote instead). Historical findings
 * are labelled with their timestamp — they are not current market
 * conditions.
 */
export function RecentInvestigations({
  items,
  unavailable,
}: {
  items: InvestigationSummary[] | null;
  unavailable: boolean;
}) {
  return (
    <section id="recent" aria-label="Recent investigations" className="scroll-mt-20">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 className="text-lg font-semibold tracking-tight">
          Recent investigations
        </h2>
        <span className="text-xs text-fg-faint">
          Historical findings — not current market conditions
        </span>
      </div>

      {unavailable || items === null ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          Recent investigations are unavailable right now — the backend
          did not respond. Starting a new investigation will also fail
          until it is back; nothing here is cached or faked.
        </p>
      ) : items.length === 0 ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          No investigations yet. Run your first one above — it will
          appear here with its verdict and timestamp.
        </p>
      ) : (
        <ul className="divide-y divide-line border-y border-line">
          {items.map((inv) => (
            <li key={inv.investigation_id}>
              <Link
                href={`/investigations/${inv.investigation_id}`}
                className="flex flex-col gap-1 py-3 transition-colors hover:bg-surface-2/50 sm:flex-row sm:items-center sm:gap-4 sm:px-2"
              >
                <span className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="font-mono text-sm break-all">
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
                  {inv.coingecko_calls_this_run !== null &&
                    inv.coingecko_calls_this_run !== undefined && (
                      <span className="tabular-nums">
                        {formatInt(inv.coingecko_calls_this_run)} CoinGecko
                        calls
                      </span>
                    )}
                  {inv.error && (
                    <span className="text-danger break-all">{inv.error}</span>
                  )}
                  <span className="inline-flex items-center gap-1 text-fg-muted">
                    Open
                    <ArrowRight className="size-3.5" aria-hidden />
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
    </section>
  );
}
