import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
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
 * Historical findings are labelled with their timestamp — they are
 * not current market conditions.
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
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight">
          Recent investigations
        </h2>
        <span className="text-xs text-fg-faint">
          Historical findings — not current market conditions
        </span>
      </div>

      {unavailable || items === null ? (
        <Card>
          <CardContent className="py-6">
            <p className="text-sm text-fg-muted">
              Recent investigations are unavailable right now — the
              backend did not respond. Starting a new investigation will
              also fail until it is back; nothing here is cached or
              faked.
            </p>
          </CardContent>
        </Card>
      ) : items.length === 0 ? (
        <Card>
          <CardContent className="py-6">
            <p className="text-sm text-fg-muted">
              No investigations yet. Run your first one above — it will
              appear here with its verdict and timestamp.
            </p>
          </CardContent>
        </Card>
      ) : (
        <ul className="space-y-2">
          {items.map((inv) => (
            <li key={inv.investigation_id}>
              <Link
                href={`/investigations/${inv.investigation_id}`}
                className="block rounded-lg border border-line bg-surface p-4 transition-colors hover:border-line-strong hover:bg-surface-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-sm break-all">
                    {shortAddress(inv.mint, 8, 8)}
                  </span>
                  {verdictBadge(inv)}
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-fg-faint">
                  <span>{formatGeneratedAt(inv.created_at)}</span>
                  {inv.duration_s !== null && inv.duration_s !== undefined && (
                    <span>{inv.duration_s}s</span>
                  )}
                  {inv.coingecko_calls_this_run !== null &&
                    inv.coingecko_calls_this_run !== undefined && (
                      <span>
                        {formatInt(inv.coingecko_calls_this_run)} CoinGecko
                        calls
                      </span>
                    )}
                  {inv.error && (
                    <span className="text-danger break-all">{inv.error}</span>
                  )}
                  <span className="ml-auto inline-flex items-center gap-1 text-fg-muted">
                    Open report
                    <ArrowRight className="size-3.5" aria-hidden />
                  </span>
                </div>
                {inv.verdict_reason && (
                  <p className="mt-2 line-clamp-2 text-sm text-fg-muted">
                    {inv.verdict_reason}
                  </p>
                )}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
