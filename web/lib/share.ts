/**
 * Plain-text share summary for one completed investigation
 * (Phase E share-link feature — the Blinks alternative:
 * wallets-blinks-feasibility.md §2.4. Blinks are closed; the real
 * need is a shareable link plus a plain-text rendering of the
 * serialisable verdict, baseline §1.16).
 *
 * Rules carried from the report itself: figures come only from the
 * engine's stored report, missing data is "Unknown" never zero, the
 * classifications and the coverage caveats travel with the figures,
 * and the text never makes a safety claim. The summary is capped at
 * SHARE_SUMMARY_MAX_CHARS so it pastes cleanly into a chat or feed;
 * the verdict reason is the part that shortens to fit — the
 * classifications, caveats and "no safety claim" line are never cut.
 */
import type { Investigation } from "./types";
import {
  formatBoundaryLiquidity,
  formatGeneratedAt,
  formatInt,
  formatUsd,
  shortAddress,
} from "./format";

export const SHARE_SUMMARY_MAX_CHARS = 1000;

const NO_SAFETY_CLAIM =
  "Nothing here is a safety claim, and absence of suspicious activity is not evidence a token is safe.";

function valueOrUnknown(value: string | null | undefined): string {
  return value === null || value === undefined || value === ""
    ? "Unknown"
    : value;
}

/**
 * Build the share text. `url` is the stable investigation URL
 * (the caller supplies it — `window.location.origin` + the route —
 * so this stays a pure function of the record).
 */
export function buildShareSummary(
  investigation: Investigation,
  url: string,
): string {
  const report = investigation.report;
  const identity = report?.identity;
  const market = report?.market?.[0] ?? null;
  const liquidity = report?.liquidity_observations?.[0] ?? null;
  const pools = identity?.pools ?? [];

  const name = identity?.name ?? "Unknown token";
  const symbol = identity?.symbol ? ` (${identity.symbol})` : "";
  const measurable = pools.filter((p) => p.measurable_candidate).length;

  const verdict = report
    ? valueOrUnknown(report.verdict)
    : valueOrUnknown(investigation.verdict);
  const reason = report
    ? valueOrUnknown(report.verdict_reason)
    : valueOrUnknown(investigation.verdict_reason);

  const liquidityText =
    liquidity?.boundary_liquidity_usd != null
      ? `${formatBoundaryLiquidity(
          liquidity.boundary_liquidity_usd,
          liquidity.classification,
        )} in the measured pool`
      : "Unknown";
  const volumeText =
    market?.volume_usd != null
      ? `${formatUsd(market.volume_usd)}${
          market.volume_complete ? "" : " (PARTIAL, lower bound)"
        }`
      : "Unknown";
  const tradesText =
    market?.trade_count != null
      ? `${formatInt(market.trade_count)}${market.volume_complete ? "" : ", page-capped"}`
      : "Unknown";

  // Coverage caveats: what the reader must not infer from the figures.
  const caveats: string[] = [];
  if (market && !market.volume_complete) {
    caveats.push(
      "Volume is a lower bound — coverage beyond the cap is unknown, not zero.",
    );
  }
  if (identity && !identity.pools_complete) {
    caveats.push(
      "Pool discovery may be incomplete — the count is pools found, not pools that exist.",
    );
  }
  if (liquidity?.classification === "APPROXIMATE") {
    caveats.push("Boundary liquidity is an estimate (≈), not an exact figure.");
  }
  if (liquidity?.classification === "UNAVAILABLE") {
    caveats.push("No usable boundary-liquidity measurement at T.");
  }

  const generated = report
    ? formatGeneratedAt(report.generated_at_utc)
    : "Unknown";

  // The reason shortens to fit the cap; everything else is fixed.
  const fixedLines = [
    `Tailproof investigation — ${name}${symbol}`,
    `Mint: ${shortAddress(investigation.mint, 8, 8)}`,
    `Conclusion: ${report?.conclusion?.assessment ?? "evidence and blind spots shown — no safety score"}`,
    `Identity checked with ${String(identity?.confidence ?? "unknown").toLowerCase()} confidence · Pools found: ${formatInt(pools.length)} (${measurable} measured) · Measured pool money: ${liquidityText} · First-24h volume: ${volumeText} · Trades: ${tradesText}`,
    ...(report?.conclusion?.meaning?.not_established?.[0]
      ? [`Main blind spot: ${report.conclusion.meaning.not_established[0]}.`]
      : []),
    `Full report: ${url}`,
    `Checked ${generated} — figures are as of that check, not live.`,
    ...(caveats.length > 0 ? [`Coverage: ${caveats.join(" ")}`] : []),
    NO_SAFETY_CLAIM,
  ];
  const fixedChars = fixedLines.join("\n").length + 1; // +1 for the reason line break
  const reasonBudget = SHARE_SUMMARY_MAX_CHARS - fixedChars - "Reason: ".length;
  const fittedReason =
    reasonBudget >= 20
      ? reason.length > reasonBudget
        ? `${reason.slice(0, reasonBudget - 1).trimEnd()}…`
        : reason
      : reason.slice(0, 20).trimEnd() + "…";

  return [
    fixedLines[0],
    fixedLines[1],
    fixedLines[2],
    `Why: ${fittedReason}`,
    ...fixedLines.slice(3),
  ].join("\n");
}
