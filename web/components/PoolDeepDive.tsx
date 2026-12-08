/**
 * Pool deep-dive — the pool investigation panel.
 *
 * DESIGN_INVENTORY.md §2/§5: a contextual panel opened from a
 * finding (here: from the C4 measured row or the B pool list). One
 * level deep at most; it never opens another deep-dive. The spine
 * stays visible and in place behind it; closing returns to the same
 * place. Breadcrumb: token → section → item. Mint + identity stay
 * visible in the header (rendered by the DetailPanel shell).
 *
 * Only the measured pool has a deep-dive. Identified-only pools
 * have none — nothing was measured for them, so there is nothing to
 * investigate in a panel.
 */

import { ExternalLink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { CopyButton } from "@/components/CopyButton";
import {
  COVERAGE_CAPTION,
  MeasuredPoolFigure,
} from "@/components/PoolCharts";
import type {
  CheckReport,
  LiquidityObservation,
  MarketSummary,
} from "@/lib/types";
import {
  formatBoundaryLiquidity,
  formatInt,
  formatPct,
  formatUsd,
  formatUtc,
  formatUtcShort,
  shortAddress,
  solscanAccountUrl,
  solscanTxUrl,
} from "@/lib/format";

export function PoolDeepDive({
  report,
  poolAddress,
  onSelectEvidence,
  onOpenTrading,
  onBack,
}: {
  report: CheckReport;
  poolAddress: string;
  onSelectEvidence: (ref: "E1" | "E2" | "E3" | "E4" | "E5") => void;
  /** J1 step 4: from the pool deep-dive to §D trading activity for
   *  this pool, restoring the spine position on return. */
  onOpenTrading?: () => void;
  onBack: () => void;
}) {
  const pool = report.identity.pools.find((p) => p.address === poolAddress);
  const poolObservations = report.liquidity_observations.filter(
    (observation) => observation.pool === poolAddress,
  );
  const obs: LiquidityObservation | undefined =
    poolObservations.find(
      (observation) =>
        !observation.error &&
        Boolean(observation.classification) &&
        observation.classification !== "UNAVAILABLE" &&
        observation.boundary_liquidity_usd !== null,
    ) ?? poolObservations[0];
  const market: MarketSummary | undefined = report.market.find(
    (m) => m.pool === poolAddress,
  );
  const tokenSymbol = report.identity.symbol ?? "token";
  const hasUsableMeasurement = Boolean(
    obs &&
      !obs.error &&
      obs.classification &&
      obs.classification !== "UNAVAILABLE" &&
      obs.boundary_liquidity_usd !== null,
  );

  if (!pool) {
    return (
      <div>
        <p className="text-sm text-fg-muted">
          That pool is not part of this investigation&apos;s discovered
          set.
        </p>
        <button
          type="button"
          onClick={onBack}
          className="mt-3 text-sm text-accent underline-offset-4 hover:underline"
        >
          ← Back to Liquidity and pools
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <p className="font-mono text-xs text-fg-faint">
        {tokenSymbol} → Liquidity and pools →{" "}
        <span className="text-fg-muted">{pool.name ?? "Unnamed pool"}</span>
      </p>

      <div>
        <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
          Pool address
        </p>
        <p className="mt-1 flex flex-wrap items-center gap-1 font-mono text-xs break-all">
          <a
            href={solscanAccountUrl(pool.address)}
            target="_blank"
            rel="noreferrer"
            className="text-accent underline-offset-4 hover:underline"
          >
            {pool.address}
            <ExternalLink className="ml-1 inline size-3" aria-hidden />
          </a>
          <CopyButton value={pool.address} />
        </p>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
          <div>
            <dt className="text-xs text-fg-faint">Venue</dt>
            <dd className="text-fg-muted">
              {pool.program ?? "Unknown program"}
              {pool.quote_is_wsol ? " · SOL quote" : ""}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-fg-faint">Side</dt>
            <dd className="text-fg-muted">
              {pool.is_base_side ? "Base-side" : "Quote-side"}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-fg-faint">Created</dt>
            <dd
              className="font-mono text-xs text-fg-muted"
              title={pool.pool_created_at ? formatUtc(pool.pool_created_at) : undefined}
            >
              {pool.pool_created_at
                ? formatUtcShort(pool.pool_created_at)
                : "Unknown"}
            </dd>
          </div>
        </dl>
      </div>

      {hasUsableMeasurement && obs ? (
        <div className="border-t border-line pt-4">
          <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
            Boundary liquidity
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-2 font-mono text-2xl text-fg tabular-nums">
            {formatBoundaryLiquidity(
              obs.boundary_liquidity_usd,
              obs.classification,
            )}
            <Badge
              variant={
                obs.classification === "EXACT"
                  ? "accent"
                  : obs.classification === "PARTIAL"
                    ? "warn"
                    : obs.classification === "APPROXIMATE"
                      ? "outline"
                      : "muted"
              }
            >
              {obs.classification}
            </Badge>
          </p>
          <p className="mt-1 text-xs text-fg-faint">
            {obs.horizon_iso
              ? `T = ${formatUtc(obs.horizon_iso)} (creation+24h)`
              : "T unknown"}{" "}
            · Route C · rules {obs.classification_version ?? "Unknown"}
          </p>
          <p className="mt-2 text-sm leading-relaxed text-fg-muted">
            Boundary liquidity is the amount measured in this pool at
            a specific time, using stated rules — not a live price, not
            a guarantee of how much could be traded now, and not the
            token&apos;s total liquidity across all pools. It is never
            summed across pools, and never presented as volume.
          </p>
          {obs.limitation ? (
            <p className="mt-2 text-xs leading-relaxed text-fg-muted">
              {obs.limitation}
            </p>
          ) : null}
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <div>
              <dt className="text-xs text-fg-faint">Walk over (boundary, T]</dt>
              <dd className="text-fg-muted">
                {obs.walk_complete === null
                  ? "Unknown"
                  : obs.walk_complete
                    ? "Complete"
                    : "Incomplete"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">LP events</dt>
              <dd className="text-fg-muted tabular-nums">
                {obs.lp_event_count ?? "Unknown"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Unknown events</dt>
              <dd className="text-fg-muted tabular-nums">
                {obs.unknown_event_count ?? "Unknown"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Side gap</dt>
              <dd className="text-fg-muted tabular-nums">
                {formatPct(obs.side_gap_pct)}
              </dd>
            </div>
          </dl>
          {obs.boundary_tx_hash ? (
            <p className="mt-3 flex flex-wrap items-center gap-1 text-xs text-fg-muted">
              Boundary transaction{" "}
              <a
                href={solscanTxUrl(obs.boundary_tx_hash)}
                target="_blank"
                rel="noreferrer"
                className="font-mono text-accent break-all underline-offset-4 hover:underline"
              >
                {shortAddress(obs.boundary_tx_hash, 10, 10)}
                <ExternalLink className="ml-1 inline size-3" aria-hidden />
              </a>
              <CopyButton value={obs.boundary_tx_hash} />
            </p>
          ) : null}
          <p className="mt-2 text-xs leading-relaxed text-fg-faint">
            {obs.classification} classifies only the boundary-liquidity measurement —
            not the pool, not its creation time, not the token.
          </p>
        </div>
      ) : (
        <div className="border-t border-line pt-4">
          <p className="text-sm text-fg-muted">
            {obs?.error
              ? "The measurement attempt returned an error."
              : obs?.classification === "UNAVAILABLE"
                ? "The observation is classified UNAVAILABLE."
                : obs
                  ? "An observation exists, but it does not contain a usable classified boundary-liquidity figure."
                  : "No boundary-liquidity observation was returned for this pool."}
          </p>
          {obs?.limitation ? (
            <p className="mt-2 text-xs leading-relaxed text-fg-faint">
              {obs.limitation}
            </p>
          ) : null}
        </div>
      )}

      {market && !market.error ? (
        <div className="border-t border-line pt-4">
          <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
            First-24h trading on this pool
          </p>
          <p className="mt-1 text-sm text-fg">
            <span className="font-mono font-semibold tabular-nums">
              {market.trade_count !== null
                ? formatInt(market.trade_count)
                : "Unknown"}
            </span>{" "}
            trades ·{" "}
            <span className="font-mono font-semibold tabular-nums">
              {market.volume_usd !== null
                ? formatUsd(market.volume_usd)
                : "Unknown"}
            </span>{" "}
            {market.volume_complete ? null : (
              <Badge variant="warn">PARTIAL</Badge>
            )}
          </p>
          <p className="mt-1 text-xs text-fg-faint">
            Window{" "}
            <span title={`${formatUtc(market.from_iso)} → ${formatUtc(market.to_iso)}`}>
              {formatUtcShort(market.from_iso)} →{" "}
              {formatUtcShort(market.to_iso)}
            </span>{" "}
            — the pool&apos;s first 24 hours, not the trailing 24
            hours and not current activity.
          </p>
          {!market.volume_complete ? (
            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
              The trade page was capped at{" "}
              {market.pages_fetched !== null
                ? `${market.pages_fetched} pages × 100 trades`
                : "200 pages × 100 trades"}
              , so the figures are a lower bound. {COVERAGE_CAPTION}
            </p>
          ) : null}
          {onOpenTrading ? (
            <p className="mt-2">
              <button
                type="button"
                onClick={onOpenTrading}
                className="min-h-11 touch-manipulation text-sm font-medium text-accent underline-offset-4 hover:underline"
              >
                See this pool&apos;s trading activity in §D →
              </button>
            </p>
          ) : null}
        </div>
      ) : null}

      <div className="border-t border-line pt-4">
        <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
          Evidence
        </p>
        <p className="mt-2 flex flex-wrap gap-2">
          {(["E3", "E4", "E5"] as const).map((ref) => (
            <button
              key={ref}
              type="button"
              onClick={() => onSelectEvidence(ref)}
              className="min-h-9 touch-manipulation border border-line-strong px-2 py-1 font-mono text-xs text-accent hover:border-accent"
            >
              {ref}
            </button>
          ))}
        </p>
        <p className="mt-2">
          <a
            href={solscanAccountUrl(pool.address)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-sm text-accent underline-offset-4 hover:underline"
          >
            Open pool on Solscan
            <ExternalLink className="size-3.5" aria-hidden />
          </a>
        </p>
      </div>

      <button
        type="button"
        onClick={onBack}
        className="text-sm text-accent underline-offset-4 hover:underline"
      >
        ← Back to Liquidity and pools
      </button>
    </div>
  );
}

/** The one-line measured-pool figure used by the B section header. */
export function MeasuredPoolLine({
  obs,
}: {
  obs: LiquidityObservation | null;
}) {
  return <MeasuredPoolFigure obs={obs} />;
}
