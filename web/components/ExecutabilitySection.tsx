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
import type { ExecutabilityResult } from "@/lib/types";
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

export function ExecutabilitySection({
  executability,
  mode,
}: {
  executability: ExecutabilityResult | null | undefined;
  mode: WorkspaceMode;
}) {
  return (
    <div>
      <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
        Exit simulation
      </h3>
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
    </div>
  );
}
