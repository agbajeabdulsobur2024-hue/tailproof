/**
 * ExecutabilitySection — the Jupiter exit simulation (insight 04),
 * rendered inside spine section B (Liquidity and pools).
 *
 * Shows what a sell would actually realise at $500 / $2,500 /
 * $10,000, each an OBSERVED Jupiter quote with its quote time, plus
 * the CoinGecko-spot-vs-Jupiter gap in bps. No score, no risk
 * label, no safe/scam language — the numbers stand on their own.
 * When nothing could be quoted the section says UNKNOWN with the
 * reason and reports no figure.
 *
 * Visual rules (repo DESIGN.md / Precision Paper & Ink Telemetry
 * spec): the same §B vocabulary as the neighbouring blocks —
 * `h3` heading, `text-sm text-fg-muted` body, `font-mono` for
 * addresses and figures, shared `Badge` for the classification
 * (OBSERVED wears `info`, UNKNOWN wears `muted` and never red),
 * hairline `border-line` separators. No new colours, no animation:
 * this is data the reader checks often, so it renders statically.
 */
import { Badge } from "@/components/ui/badge";
import { AudienceLead, useAudienceMode } from "@/components/AudienceMode";
import type {
  ExecutabilityResult,
  ExecutableLiquidity,
  ManipulationCost,
} from "@/lib/types";
import type { WorkspaceMode } from "@/components/ReportView";
import {
  formatGeneratedAt,
  formatPct,
  formatUsd,
  shortAddress,
  solscanAccountUrl,
} from "@/lib/format";

function formatPrice6(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "Unknown";
  const n = Number(value);
  if (!Number.isFinite(n)) return "Unknown";
  return `$${n.toPrecision(6)}`;
}

function formatBps(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "Unknown";
  const n = Number(value);
  if (!Number.isFinite(n)) return "Unknown";
  const direction = n < 0 ? "below" : "above";
  return `${Math.abs(n).toFixed(2)} bps ${direction} spot`;
}

function RouteAddresses({
  addresses,
  mode,
}: {
  addresses: string[];
  mode: WorkspaceMode;
}) {
  if (addresses.length === 0) return <>Unknown</>;
  return (
    <>
      {addresses.map((address, index) => (
        <span key={address}>
          {index > 0 ? ", " : null}
          {mode === "verify" ? (
            <a
              href={solscanAccountUrl(address)}
              target="_blank"
              rel="noreferrer"
              className="font-mono text-xs break-all text-accent underline-offset-4 hover:underline"
            >
              {address}
            </a>
          ) : (
            <span className="font-mono text-xs">{shortAddress(address)}</span>
          )}
        </span>
      ))}
    </>
  );
}

/**
 * Executable exit depth (Ko-Rema slice 1): measured-pool depth
 * derived from the tiers above. Scope and coverage render before
 * any figure; the token-wide cost is always UNKNOWN in this lane
 * and `token_wide.statement` is null, so no token-wide claim can
 * render. Same §B vocabulary as the exit simulation; static.
 */
function ExecutableLiquidityBlock({
  depth,
}: {
  depth: ExecutableLiquidity | null | undefined;
}) {
  if (!depth) return null;
  const coverage = depth.coverage;
  return (
    <div className="mt-4 border-t border-line pt-3">
      <h4 className="mb-1 text-sm font-semibold tracking-tight text-fg">
        Executable exit depth (measured pool)
      </h4>
      <p className="text-sm leading-relaxed text-fg-muted">
        {depth.scope_statement}
      </p>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        {coverage.identity_verified === false
          ? "Coverage: unresolved — the measured pool is not established in the discovered-pool list, so no coverage fraction is stated"
          : `Coverage: exit depth measured for ${coverage.pools_measured} of ${coverage.pools_discovered ?? "Unknown"} discovered pools`}
        {coverage.fraction_pct !== null
          ? ` (${Number(coverage.fraction_pct).toFixed(2)}%)`
          : ""}
        ; manipulation-cost aggregation gate {coverage.gate_pct}% —{" "}
        {coverage.gate_passed ? "passed" : "not passed"} (that gate
        does not establish complete liquidity coverage).{" "}
        {depth.represents}
      </p>
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        Pool {depth.pool_identity.address ?? "Unknown"}
        {depth.pool_identity.dex
          ? ` (${depth.pool_identity.dex})`
          : ""}
        ; base asset {depth.pool_identity.base_asset ?? "Unknown"};
        quote asset {depth.pool_identity.quote_asset ?? "Unknown"}.
        Reserves beside depth: current{" "}
        {depth.reserves.status === "observed" &&
        depth.reserves.current_liquidity_usd !== null &&
        depth.reserves.current_observed_at_utc
          ? `${formatUsd(depth.reserves.current_liquidity_usd)} observed ${depth.reserves.current_observed_at_utc}`
          : "Unknown (unavailable/unverified in this record)"}
        ; boundary{" "}
        {depth.reserves.boundary_liquidity_usd !== null &&
        depth.reserves.boundary_classification &&
        depth.reserves.boundary_classification !== "UNAVAILABLE"
          ? `${formatUsd(depth.reserves.boundary_liquidity_usd)} (${depth.reserves.boundary_classification})`
          : "Unknown"}
        . {depth.reserves.note}
      </p>
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        What was measured: {depth.what_was_measured} How:{" "}
        {depth.how_measured}
      </p>
      {depth.sensitivity ? (
        <p className="mt-2 text-sm leading-relaxed text-fg">
          Sensitivity: {depth.sensitivity.wording}
        </p>
      ) : null}
      <ul className="mt-2 space-y-2">
        {depth.depth_estimates.map((estimate) => (
          <li
            key={estimate.target_impact_pct}
            className="text-sm leading-relaxed text-fg-muted"
          >
            Depth at {estimate.target_impact_pct}% impact (
            {estimate.method.replaceAll("_", " ")}): {estimate.wording}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        {depth.token_wide.statement ? (
          depth.token_wide.statement
        ) : (
          <>
            Token-wide cost: <Badge variant="muted">UNKNOWN</Badge> —{" "}
            {depth.token_wide.reason}
          </>
        )}
      </p>
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        Per-pool confidence: {depth.confidence.per_pool.level} —{" "}
        {depth.confidence.per_pool.basis}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-fg-faint">
        Market-scope confidence: {depth.confidence.market_scope.level}{" "}
        — {depth.confidence.market_scope.basis}
      </p>
      {depth.unresolved.map((item) => (
        <p
          key={item}
          className="mt-1 text-xs leading-relaxed text-fg-faint"
        >
          Unresolved: {item}
        </p>
      ))}
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        What this does not establish: {depth.does_not_establish}
      </p>
    </div>
  );
}

/**
 * Manipulation cost (Ko-Rema lane): what moving the measured
 * pool's price by the material 10% would have cost at the
 * quote time. Scope and coverage render before any figure;
 * below the 80% gate the token-wide cost is UNKNOWN and
 * `token_wide.statement` is null, so no token-wide claim can
 * render. Vulnerability or insufficient evidence only — cost
 * alone never demonstrates manipulation. Same §B vocabulary;
 * static, no animation.
 */
function ManipulationCostBlock({
  cost,
}: {
  cost: ManipulationCost | null | undefined;
}) {
  if (!cost) return null;
  const coverage = cost.coverage;
  return (
    <div className="mt-4 border-t border-line pt-3">
      <AudienceLead surface="manipulation-cost" className="mb-2" />
      <p className="text-sm leading-relaxed text-fg-muted">
        {cost.scope_statement}
      </p>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        {coverage.identity_verified === false
          ? "Coverage: unresolved — the measured pool is not established in the discovered-pool list, so no coverage fraction is stated"
          : `Coverage: cost measured for ${coverage.pools_measured} of ${coverage.pools_discovered ?? "Unknown"} discovered pools`}
        {coverage.fraction_pct !== null
          ? ` (${Number(coverage.fraction_pct).toFixed(2)}%)`
          : ""}
        ; token-wide aggregation gate {coverage.gate_pct}% —{" "}
        {coverage.gate_passed ? "passed" : "not passed"}. Finding
        kind:{" "}
        {cost.finding_kind === "vulnerability"
          ? "economic vulnerability (what moving this pool's price would cost) — not demonstrated manipulation."
          : "insufficient evidence — no cost figure is stated, and nothing here demonstrates manipulation."}
      </p>
      {cost.sensitivity ? (
        <p className="mt-2 text-sm leading-relaxed text-fg">
          Sensitivity: {cost.sensitivity.wording}
        </p>
      ) : null}
      <ul className="mt-2 space-y-2">
        {cost.cost_estimates.map((estimate) => (
          <li
            key={estimate.target_impact_pct}
            className="text-sm leading-relaxed text-fg-muted"
          >
            Cost at {estimate.target_impact_pct}% price move (
            {estimate.method.replaceAll("_", " ")}):{" "}
            {estimate.wording}
            {estimate.workings ? (
              <span className="mt-1 block text-xs leading-relaxed text-fg-faint">
                {estimate.workings}
              </span>
            ) : null}
          </li>
        ))}
      </ul>
      <ul className="mt-2 space-y-1">
        {cost.residuals.map((row, index) => (
          <li
            key={`${row.tier_usd ?? "tier"}-${index}`}
            className="text-xs leading-relaxed text-fg-faint"
          >
            {row.comparable ? (
              <>
                Residual (${row.tier_usd} tier): observed gap{" "}
                {row.observed_gap_bps} bps; price impact{" "}
                {row.impact_bps} bps; impact-adjusted residual{" "}
                {row.residual_bps} bps ({row.band.replaceAll("_", " ")};
                spot observed {row.spot_observed_at_utc ?? "Unknown"},
                quoted {row.quoted_at_utc ?? "Unknown"},{" "}
                {row.gap_seconds ?? "Unknown"} seconds apart).
              </>
            ) : (
              <>
                Residual (${row.tier_usd} tier): not assessed
                (non-comparable) — {row.equivalence_reasons.join("; ")}.
              </>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        What the residuals show: {cost.residual_interpretation}
      </p>
      {cost.assumptions.map((assumption) => (
        <p
          key={assumption}
          className="mt-1 text-xs leading-relaxed text-fg-faint"
        >
          Assumption: {assumption}
        </p>
      ))}
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        {cost.token_wide.statement ? (
          cost.token_wide.statement
        ) : (
          <>
            Token-wide cost: <Badge variant="muted">UNKNOWN</Badge> —{" "}
            {cost.token_wide.reason}
          </>
        )}
      </p>
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        Per-pool confidence: {cost.confidence.per_pool.level} —{" "}
        {cost.confidence.per_pool.basis}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-fg-faint">
        Market-scope confidence: {cost.confidence.market_scope.level}{" "}
        — {cost.confidence.market_scope.basis}
      </p>
      {cost.unresolved.map((item) => (
        <p
          key={item}
          className="mt-1 text-xs leading-relaxed text-fg-faint"
        >
          Unresolved: {item}
        </p>
      ))}
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        What this does not establish: {cost.does_not_establish}
      </p>
    </div>
  );
}

export function ExecutabilitySection({
  executability,
  executableLiquidity,
  manipulationCost,
  mode,
}: {
  executability: ExecutabilityResult | null | undefined;
  executableLiquidity?: ExecutableLiquidity | null;
  manipulationCost?: ManipulationCost | null;
  mode: WorkspaceMode;
}) {
  const { mode: audience } = useAudienceMode();
  return (
    <div>
      <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
        {audience === "beginner" ? "Could you actually sell?" : "Exit simulation"}
      </h3>
      {audience === "beginner" ? (
        <p className="mb-2 text-sm leading-relaxed text-fg-muted">
          A test quote only — nothing was bought or sold. It shows
          roughly what a sale of each size would have returned.
        </p>
      ) : null}
      {!executability ? (
        <p className="text-sm leading-relaxed text-fg-muted">
          Exit simulation: <Badge variant="muted">UNKNOWN</Badge> — no
          exit simulation ran in this check (no Jupiter quote client
          was provided).
        </p>
      ) : executability.status === "unknown" ||
        executability.tiers.length === 0 ? (
        <p className="text-sm leading-relaxed text-fg-muted">
          Exit simulation: <Badge variant="muted">UNKNOWN</Badge> —{" "}
          {executability.reason ??
            "no exit simulation could be quoted."}
        </p>
      ) : (
        <>
          <p className="text-sm leading-relaxed text-fg-muted">
            Jupiter Swap API v1 quotes (quote only — no swap was
            executed, no token was bought or sold). Each tier sells
            the token amount that tier size buys at the CoinGecko
            spot price ({formatPrice6(executability.spot_price_usd)})
            into SOL, and the realised USD prices the quoted SOL
            output at the CoinGecko SOL price. The exit venue is the
            measured pool{" "}
            {executability.pool ? (
              mode === "verify" ? (
                <a
                  href={solscanAccountUrl(executability.pool)}
                  target="_blank"
                  rel="noreferrer"
                  className="font-mono text-xs break-all text-accent underline-offset-4 hover:underline"
                >
                  {executability.pool}
                </a>
              ) : (
                <span className="font-mono text-xs">
                  {shortAddress(executability.pool)}
                </span>
              )
            ) : (
              "Unknown"
            )}
            ; the route Jupiter actually chose is stated per tier.{" "}
            <Badge variant="info">OBSERVED</Badge>
          </p>
          <ul className="mt-3 space-y-3">
            {executability.tiers.map((tier) => (
              <li
                key={tier.sell_usd}
                className="space-y-1 border-y border-line py-3"
              >
                <p className="text-sm leading-relaxed text-fg">
                  A {formatUsd(tier.sell_usd)} sell would realise{" "}
                  <span className="font-mono">
                    {formatUsd(tier.realised_usd)}
                  </span>{" "}
                  ({formatPct(tier.slippage_pct)} less than{" "}
                  {formatUsd(tier.sell_usd)}) at{" "}
                  {formatGeneratedAt(tier.quoted_at_utc)}.
                </p>
                <p className="text-xs leading-relaxed text-fg-faint">
                  Jupiter price {formatPrice6(tier.jupiter_price_usd)}{" "}
                  vs CoinGecko spot{" "}
                  {formatPrice6(executability.spot_price_usd)} —{" "}
                  {formatBps(tier.gap_bps)}. Jupiter-reported price
                  impact:{" "}
                  {tier.price_impact_pct !== null
                    ? formatPct(tier.price_impact_pct)
                    : "Unknown"}
                  ; exit route:{" "}
                  <RouteAddresses
                    addresses={tier.route_pool_addresses}
                    mode={mode}
                  />
                  {tier.route_uses_measurable_pool
                    ? " (includes the measured pool)"
                    : " (does not include the measured pool)"}
                  .
                </p>
              </li>
            ))}
          </ul>
          {executability.failed_tiers.length > 0 ? (
            <ul className="mt-3 space-y-2">
              {executability.failed_tiers.map((failed) => (
                <li
                  key={failed.sell_usd}
                  className="text-sm leading-relaxed text-fg-muted"
                >
                  A {formatUsd(failed.sell_usd)} sell could not be
                  quoted: <Badge variant="muted">UNKNOWN</Badge> —{" "}
                  {failed.reason}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
      <ExecutableLiquidityBlock depth={executableLiquidity} />
      <ManipulationCostBlock cost={manipulationCost} />
    </div>
  );
}
