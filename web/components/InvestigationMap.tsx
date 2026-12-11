/**
 * Investigation map (readability programme, Phase 1, lane L4).
 *
 * ONE coverage visual + ONE timeline, built ONLY from the report JSON
 * already served to ReportView — no new data, no new chart library,
 * no new finding. It is the mockup's "Investigation Map" idea
 * (token → DEX Pools / Market Activity / Wallet Relationships) with
 * the mockup's placeholders removed:
 *
 * - No "$325,720.23" volume, no "0x7f3e...9a2c" address, no "Verified"
 *   identity label — every figure, label and address below comes
 *   from the report passed in.
 * - No "Liquidity Providers" node: no LP identity data exists in the
 *   report, so the map states that plainly instead of implying
 *   provider identities.
 * - No risk tier, no safety score, no recommendation (founder D0).
 *
 * The data mapping lives in `deriveInvestigationMap` (pure, exported
 * for tests) so the visual's counts, dates and labels are checkable
 * against the JSON without rendering: total pools, measured pools,
 * the measured pool's classification / boundary figure / horizon,
 * the first-24h window, and the three timeline dates.
 *
 * "Measured" uses the same rule as ReportView's `measuredCount`:
 * an observation with no error, a classification other than
 * UNAVAILABLE, a boundary figure present, and a pool that is a
 * measurable candidate. A pool is "identified-only" when it is in
 * `identity.pools` but has no such observation; its
 * `not_measured_reason` is shown verbatim, grouped so repeated
 * reasons are not repeated per pool.
 *
 * Wallet relationships show only what the report records: a creator
 * only when `creator.status` is "complete" (any other status renders
 * as not established, with the status); a transfer trace only when
 * `transfer_trace` is present; largest accounts only when
 * `largest_accounts` is present, with vault labels verbatim. When a
 * record predates one of those fields the map says "not recorded in
 * this report" — never an invented relationship.
 *
 * The timeline is an ordered list (DESIGN.md rule 2: a sequence is
 * an ordered list with hairline rules and mono numerals, never
 * boxes): earliest pool creation → measurement horizon T → report
 * generated. A date is shown only when the JSON carries it; a
 * missing date omits that event, it is never filled in.
 */
import type { CheckReport } from "@/lib/types";
import {
  formatUsd,
  formatUtc,
  shortAddress,
  solscanAccountUrl,
} from "@/lib/format";
import { EyebrowLabel, SurfaceCard } from "@/components/ui/telemetry";
import { AudienceLead, useAudienceMode } from "@/components/AudienceMode";

/** One pool with a usable, classified boundary measurement. */
export interface MeasuredPoolEntry {
  address: string;
  dex: string | null;
  program: string | null;
  name: string | null;
  classification: string | null;
  boundaryLiquidityUsd: string | null;
  horizonIso: string | null;
  lpEventCount: number | null;
  unknownEventCount: number | null;
  walkComplete: boolean | null;
}

/** Identified-only pools sharing one verbatim `not_measured_reason`. */
export interface UnmeasuredReasonGroup {
  reason: string;
  pools: { address: string; dex: string | null; name: string | null }[];
}

export interface TimelineEvent {
  key: "pool-created" | "horizon" | "generated";
  label: string;
  iso: string;
  detail: string;
}

export interface InvestigationMapData {
  token: {
    name: string | null;
    symbol: string | null;
    mint: string;
    confidence: string | null;
  };
  totalPools: number;
  measuredPools: MeasuredPoolEntry[];
  unmeasuredGroups: UnmeasuredReasonGroup[];
  /** First-24h window for the measured pool only. Null when no pool
   *  was measured — a market window is never attached to an
   *  unmeasured pool. */
  market: {
    pool: string;
    volumeUsd: string | null;
    volumeComplete: boolean;
    tradeCount: number | null;
    pagesFetched: number | null;
    fromIso: string;
    toIso: string;
  } | null;
  wallets: {
    creatorPresent: boolean;
    creatorStatus: string | null;
    creatorAddress: string | null;
    transferTracePresent: boolean;
    transferTraceStatus: string | null;
    transferCount: number | null;
    walletsTraced: number | null;
    largestAccountsPresent: boolean;
    largestAccountCount: number | null;
    vaultCount: number | null;
    vaultLabels: string[];
  };
  timeline: TimelineEvent[];
}

/** The measured rule, shared with ReportView's `measuredCount`:
 *  no error, classified, not UNAVAILABLE, a boundary figure, and a
 *  pool that is a measurable candidate. Array position never
 *  attaches a measurement to a different pool — the match is by
 *  pool address. */
export function deriveInvestigationMap(report: CheckReport): InvestigationMapData {
  const pools = report.identity.pools ?? [];
  const measuredByAddress = new Map<string, MeasuredPoolEntry>();
  for (const observation of report.liquidity_observations ?? []) {
    if (
      observation.error ||
      !observation.classification ||
      observation.classification === "UNAVAILABLE" ||
      observation.boundary_liquidity_usd === null ||
      observation.boundary_liquidity_usd === undefined
    ) {
      continue;
    }
    const pool = pools.find(
      (candidate) =>
        candidate.address === observation.pool &&
        candidate.measurable_candidate,
    );
    if (!pool || measuredByAddress.has(pool.address)) continue;
    measuredByAddress.set(pool.address, {
      address: pool.address,
      dex: pool.dex,
      program: pool.program,
      name: pool.name,
      classification: observation.classification,
      boundaryLiquidityUsd: observation.boundary_liquidity_usd,
      horizonIso: observation.horizon_iso,
      lpEventCount: observation.lp_event_count ?? null,
      unknownEventCount: observation.unknown_event_count ?? null,
      walkComplete: observation.walk_complete ?? null,
    });
  }
  const measuredPools = [...measuredByAddress.values()];

  const unmeasuredGroups: UnmeasuredReasonGroup[] = [];
  for (const pool of pools) {
    if (measuredByAddress.has(pool.address)) continue;
    const reason =
      pool.not_measured_reason ?? "No reason recorded in this report.";
    const group = unmeasuredGroups.find((g) => g.reason === reason);
    const entry = { address: pool.address, dex: pool.dex, name: pool.name };
    if (group) group.pools.push(entry);
    else unmeasuredGroups.push({ reason, pools: [entry] });
  }

  const firstMeasured = measuredPools[0] ?? null;
  const marketRow =
    firstMeasured === null
      ? null
      : (report.market ?? []).find((row) => row.pool === firstMeasured.address) ??
        null;
  const market =
    marketRow === null
      ? null
      : {
          pool: marketRow.pool,
          volumeUsd: marketRow.volume_usd,
          volumeComplete: marketRow.volume_complete,
          tradeCount: marketRow.trade_count ?? null,
          pagesFetched: marketRow.pages_fetched ?? null,
          fromIso: marketRow.from_iso,
          toIso: marketRow.to_iso,
        };

  const creator = report.creator ?? null;
  const trace = report.transfer_trace ?? null;
  const largest = report.largest_accounts ?? null;
  const largestAccounts = largest?.accounts ?? null;
  const vaultLabels = (largestAccounts ?? [])
    .filter((account) => account.is_pool_vault && account.vault_label)
    .map((account) => account.vault_label as string);
  const wallets: InvestigationMapData["wallets"] = {
    creatorPresent: creator !== null,
    creatorStatus: creator?.status ?? null,
    creatorAddress:
      creator?.status === "complete" ? (creator.creator ?? null) : null,
    transferTracePresent: trace !== null,
    transferTraceStatus: trace?.status ?? null,
    transferCount: trace?.transfer_count ?? null,
    walletsTraced: trace?.wallets_traced ?? null,
    largestAccountsPresent: largest !== null,
    largestAccountCount:
      largestAccounts === null ? null : largestAccounts.length,
    vaultCount:
      largestAccounts === null
        ? null
        : largestAccounts.filter((account) => account.is_pool_vault).length,
    vaultLabels,
  };

  const timeline: TimelineEvent[] = [];
  const createdAts = pools
    .map((pool) => pool.pool_created_at)
    .filter((value): value is string => Boolean(value))
    .sort();
  const earliestCreated = createdAts[0] ?? null;
  if (earliestCreated) {
    const earliestPool =
      pools.find((pool) => pool.pool_created_at === earliestCreated) ?? null;
    timeline.push({
      key: "pool-created",
      label: "Earliest pool created",
      iso: earliestCreated,
      detail:
        earliestPool !== null
          ? `First of ${pools.length} pools discovered — ${earliestPool.dex ?? "unknown venue"}${earliestPool.name ? ` ${earliestPool.name}` : ""}.`
          : `First of ${pools.length} pools discovered.`,
    });
  }
  const horizonIso = firstMeasured?.horizonIso ?? market?.toIso ?? null;
  if (horizonIso) {
    timeline.push({
      key: "horizon",
      label: "T — measurement horizon",
      iso: horizonIso,
      detail:
        firstMeasured !== null
          ? `Boundary liquidity measured on the ${firstMeasured.dex ?? "measured"} pool, classified ${firstMeasured.classification ?? "unclassified"} — 24 hours after the earliest pool was created.`
          : "End of the first-24-hours window.",
    });
  }
  if (report.generated_at_utc) {
    timeline.push({
      key: "generated",
      label: "Report generated",
      iso: report.generated_at_utc,
      detail:
        "Investigation report generated from the stored record — not live market data.",
    });
  }

  return {
    token: {
      name: report.identity.name,
      symbol: report.identity.symbol,
      mint: report.identity.mint,
      confidence: report.identity.confidence ?? null,
    },
    totalPools: pools.length,
    measuredPools,
    unmeasuredGroups,
    market,
    wallets,
    timeline,
  };
}

/** Coverage visual + timeline for one report. Pure CSS/SVG-free:
 *  the stack has no chart library, and one visual does not justify
 *  adding one. `className` carries the mobile order from ReportView
 *  (the map sits after the KPI grid on small screens). */
export function InvestigationMap({
  report,
  className,
}: {
  report: CheckReport;
  className?: string;
}) {
  const { mode: audience } = useAudienceMode();
  const data = deriveInvestigationMap(report);
  const measuredCount = data.measuredPools.length;
  const identifiedOnlyCount = data.totalPools - measuredCount;
  const measuredPct =
    data.totalPools > 0 ? (measuredCount / data.totalPools) * 100 : 0;
  const tokenLabel =
    data.token.name ?? data.token.symbol ?? "Unknown token";
  const horizonFigure =
    data.measuredPools[0]?.boundaryLiquidityUsd != null
      ? formatUsd(data.measuredPools[0].boundaryLiquidityUsd)
      : null;

  return (
    <section aria-labelledby="investigation-map-heading" className={className}>
      <SurfaceCard className="space-y-5">
        <div>
          <EyebrowLabel>{audience === "beginner" ? "The picture in one view" : "Investigation map"}</EyebrowLabel>
          <h2
            id="investigation-map-heading"
            className="mt-1 text-base sm:text-lg font-semibold text-ink leading-snug"
          >
            {audience === "beginner" ? "What we checked, and what we could not see" : "What the investigation covered"}
          </h2>
          <AudienceLead surface="evidence-map" className="mt-2" headingClassName="sr-only" />
          <p className="mt-1 text-sm leading-relaxed text-muted">
            {tokenLabel}
            {data.token.symbol ? ` (${data.token.symbol})` : ""}
            {data.token.confidence
              ? ` — ${data.token.confidence} confidence`
              : ""}{" "}
            — {data.totalPools} pool{data.totalPools === 1 ? "" : "s"} found,{" "}
            {measuredCount} measured, {identifiedOnlyCount} identified only.
            The map shows only relationships this report supports.
          </p>
        </div>

        {/* Coverage bar: measured vs identified-only. The bar is a
            proportion, not a chart — the counts sit in text above
            it so the 1-of-17 slice stays readable at 390px. */}
        <div>
          <EyebrowLabel>{audience === "beginner" ? "Pools we could measure" : "Pool coverage"}</EyebrowLabel>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            <span className="font-semibold text-ink">
              {measuredCount} of {data.totalPools} pools measured
            </span>{" "}
            — {identifiedOnlyCount} identified only, never measured.
          </p>
          <div
            className="mt-2 flex h-2.5 w-full overflow-hidden rounded-full bg-surface-muted"
            role="img"
            aria-label={`${measuredCount} of ${data.totalPools} discovered pools measured; ${identifiedOnlyCount} identified only`}
          >
            <div
              className="h-full bg-accent"
              style={{ width: `${measuredPct}%` }}
            />
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-faint">
            Measured means a boundary-liquidity figure classified from
            on-chain evidence. Identified-only pools were found but
            never measured — their figures are not shown because they
            do not exist.
          </p>
        </div>

        {/* Measured pool(s): full detail, one block each. */}
        {data.measuredPools.length > 0 && (
          <div>
            <EyebrowLabel>{audience === "beginner" ? "The pool we measured" : "Measured pool"}</EyebrowLabel>
            <ul className="mt-2 space-y-3">
              {data.measuredPools.map((pool) => (
                <li
                  key={pool.address}
                  className="rounded-[var(--radius-card)] border border-border p-3 space-y-1"
                >
                  <p className="text-sm leading-relaxed">
                    <span className="font-semibold text-ink">
                      {pool.dex ?? "Unknown venue"}
                      {pool.name ? ` — ${pool.name}` : ""}
                    </span>{" "}
                    <a
                      href={solscanAccountUrl(pool.address)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-xs text-accent underline-offset-4 hover:underline break-all"
                    >
                      {shortAddress(pool.address, 8, 8)}
                    </a>
                  </p>
                  <p className="text-sm leading-relaxed text-muted">
                    Boundary liquidity{" "}
                    <span className="font-semibold text-ink">
                      {formatUsd(pool.boundaryLiquidityUsd)}
                    </span>{" "}
                    at T{" "}
                    {pool.horizonIso ? formatUtc(pool.horizonIso) : "Unknown"}
                    , classified {pool.classification ?? "unclassified"}.
                  </p>
                  {pool.lpEventCount !== null &&
                    pool.unknownEventCount !== null && (
                      <p className="text-xs leading-relaxed text-faint">
                        Vault walk between the boundary trade and T:{" "}
                        {pool.lpEventCount} LP events,{" "}
                        {pool.unknownEventCount} unknown events
                        {pool.walkComplete ? " — walk complete" : ""}.
                      </p>
                    )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Identified-only pools, grouped by the verbatim reason
            they were not measured. */}
        {data.unmeasuredGroups.length > 0 && (
          <div>
            <EyebrowLabel>
              Identified only — {identifiedOnlyCount} pool
              {identifiedOnlyCount === 1 ? "" : "s"} not measured
            </EyebrowLabel>
            <ul className="mt-2 space-y-3">
              {data.unmeasuredGroups.map((group) => (
                <li
                  key={group.reason}
                  className="rounded-[var(--radius-card)] border border-border p-3 space-y-1"
                >
                  <p className="text-sm leading-relaxed text-muted">
                    <span className="font-semibold text-ink">
                      {group.pools.length} pool
                      {group.pools.length === 1 ? "" : "s"}
                    </span>{" "}
                    — {group.reason}
                  </p>
                  <p className="font-mono text-xs leading-relaxed text-faint break-all">
                    {group.pools
                      .map(
                        (pool) =>
                          `${pool.dex ?? "unknown"} ${shortAddress(pool.address, 6, 6)}`,
                      )
                      .join(" · ")}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Market activity: the first-24h window on the measured
            pool only. */}
        <div>
          <EyebrowLabel>Market activity</EyebrowLabel>
          {data.market ? (
            <p className="mt-2 text-sm leading-relaxed text-muted">
              First 24 hours on the measured pool:{" "}
              <span className="font-semibold text-ink">
                {formatUsd(data.market.volumeUsd)}
              </span>{" "}
              {data.market.volumeComplete
                ? "(complete)"
                : "(partial — lower bound)"}
              {data.market.tradeCount !== null &&
                `, ${data.market.tradeCount.toLocaleString("en-US")} trades`}
              {data.market.pagesFetched !== null &&
                `, ${data.market.pagesFetched} pages fetched`}
              {`, ${formatUtc(data.market.fromIso)} → ${formatUtc(data.market.toIso)}.`}
            </p>
          ) : (
            <p className="mt-2 text-sm leading-relaxed text-muted">
              No first-24-hours window in this report — no pool was
              measured, so no market window is attached to one.
            </p>
          )}
        </div>

        {/* Wallet relationships: only what the report records. The
            Liquidity Providers node from the mockup is concept-only:
            no LP identity data exists, so no provider is named or
            implied. */}
        <div>
          <EyebrowLabel>Wallet relationships</EyebrowLabel>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-muted">
            <li>
              Creator:{" "}
              {data.wallets.creatorAddress ? (
                <>
                  established —{" "}
                  <span className="font-mono text-xs break-all">
                    {shortAddress(data.wallets.creatorAddress, 8, 8)}
                  </span>
                </>
              ) : data.wallets.creatorPresent ? (
                `not established (creator record status: ${data.wallets.creatorStatus ?? "unknown"})`
              ) : (
                "not recorded in this report"
              )}
            </li>
            <li>
              Transfer trace:{" "}
              {data.wallets.transferTracePresent
                ? `recorded (status: ${data.wallets.transferTraceStatus ?? "unknown"}${
                    data.wallets.transferCount !== null
                      ? `, ${data.wallets.transferCount} transfers observed`
                      : ""
                  }${
                    data.wallets.walletsTraced !== null
                      ? ` across ${data.wallets.walletsTraced} traced wallets`
                      : ""
                  }) — observed transfers only; they do not establish a relationship between the wallets involved`
                : "not recorded in this report"}
            </li>
            <li>
              Largest accounts:{" "}
              {data.wallets.largestAccountsPresent
                ? `${data.wallets.largestAccountCount ?? "unknown number of"} largest accounts recorded` +
                  (data.wallets.vaultCount !== null
                    ? `, ${data.wallets.vaultCount} of them pool vaults` +
                      (data.wallets.vaultLabels.length > 0
                        ? ` (${data.wallets.vaultLabels.join(", ")})`
                        : "")
                    : "")
                : "not recorded in this report"}
            </li>
            <li>
              Liquidity providers: not identified — this report
              contains no liquidity-provider identity data, so no
              provider is named or implied.
            </li>
          </ul>
        </div>

        {/* Timeline: pool created → T → report generated. Ordered
            list with hairline rules and mono numerals (DESIGN.md
            rule 2). */}
        {data.timeline.length > 0 && (
          <div>
            <EyebrowLabel>Timeline</EyebrowLabel>
            <ol className="mt-2">
              {data.timeline.map((event, index) => (
                <li
                  key={event.key}
                  className="flex gap-3 border-t border-border py-3 first:border-t-0 first:pt-0 last:pb-0"
                >
                  <span className="font-mono text-sm text-faint shrink-0">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm leading-relaxed">
                      <span className="font-semibold text-ink">
                        {event.label}
                      </span>{" "}
                      —{" "}
                      <span className="tabular-data">{formatUtc(event.iso)}</span>
                    </p>
                    <p className="text-sm leading-relaxed text-muted">
                      {event.detail}
                      {event.key === "horizon" && horizonFigure !== null
                        ? ` Boundary liquidity ${horizonFigure}.`
                        : ""}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        )}
      </SurfaceCard>
    </section>
  );
}
