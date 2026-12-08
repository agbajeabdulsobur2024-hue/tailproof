/**
 * Charts C1–C7 — the investigation workspace's visualisations.
 *
 * Source: ~/workspace/tailproof-four-tracks/frontend/DESIGN_INVENTORY.md
 * §6 (charts) + SEGMENT_COLOUR_DECISION.md. Every chart answers one
 * investigative question and is rendered from the engine's report
 * JSON only — never from re-parsed Markdown, never with invented
 * data. One measurement per axis, never dual-axis. A missing
 * observation is a gap, never a zero and never an interpolation.
 *
 * Segment colours (decided 4 Dec 2026, rethemed LIGHT): measured pool =
 * --color-seg-measured (aliases --color-accent, deep blue #1D4ED8);
 * identified-only pool = --color-seg-identified (neutral grey).
 * Both are semantic tokens in globals.css — no hardcoded hex
 * anywhere in this file, so the light retheme carries the charts.
 * Solid fills only, no opacity steps, no hatch, no pattern.
 * Source/venue/protocol by text label, never colour.
 *
 * Colour note: the C2/C6 single bars use the info blue
 * (--color-info, the OBSERVED hue, the same deep blue as the accent)
 * as an observed-series treatment, matching the prototype's
 * `.bar-fill.blue`; blue is a series treatment here, never a segment
 * colour and never a classification of the bar. The C4 measured
 * segment and the C3 point are the accent blue.
 */

import { Badge } from "@/components/ui/badge";
import type {
  DiscoveredPool,
  LiquidityObservation,
} from "@/lib/types";
import {
  formatBoundaryLiquidity,
  formatGeneratedAt,
  formatInt,
  formatUtc,
  formatUtcShort,
  shortAddress,
  solscanAccountUrl,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import type { WorkspaceMode } from "@/components/ReportView";
/* Beginner readability (slice 3): the plain-language layer —
   glossary definitions and "so what" lines derived from the
   report. It explains the SAME findings; it never changes them. */
import { plainLine, priceHistorySoWhat } from "@/lib/plainLanguage";

/** Display label for a pool program value from the engine.
 * ReportView carries its own copy of these labels — keep the two
 * in sync so the venue labels cannot drift. (UnderstandVerify's
 * pool-set Verify detail, the previous shared consumer, was
 * removed by the D-2 consolidation, FE-2026-12-04-01.) */
function programLabel(program: string | null): string {
  switch ((program ?? "").toLowerCase()) {
    case "pump.fun bonding curve":
      return "pump.fun";
    case "manifest":
      return "Manifest";
    case "meteora-damm-v2":
      return "Meteora DAMM v2";
    case "pumpswap":
      return "PumpSwap";
    case "orca":
      return "Orca";
    case "meteora":
      return "Meteora";
    default:
      return program ?? "Unknown program";
  }
}

/** Verbatim coverage caption (C4 F7): the D2 caption. */
export const COVERAGE_CAPTION =
  "Coverage beyond the cap is unknown, not zero.";
function LiquidityClassificationBadge({
  classification,
}: {
  classification: string | null | undefined;
}) {
  if (classification === "EXACT") return <Badge variant="accent">EXACT</Badge>;
  if (classification === "PARTIAL") return <Badge variant="warn">PARTIAL</Badge>;
  if (classification === "APPROXIMATE") return <Badge variant="outline">APPROXIMATE</Badge>;
  if (classification === "UNAVAILABLE") return <Badge variant="muted">UNAVAILABLE</Badge>;
  return <Badge variant="muted">UNKNOWN</Badge>;
}


/** Small chart header: the chart's question as its title. */
function ChartTitle({
  id,
  title,
  tag,
  children,
}: {
  id: string;
  title: string;
  tag?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-3">
      <h3 className="flex flex-wrap items-baseline gap-x-2 text-sm font-semibold tracking-tight text-fg">
        <span className="font-mono text-xs text-fg-faint">{id}</span>
        <span>{title}</span>
        {tag}
      </h3>
      {children ? (
        <p className="mt-1 text-xs leading-relaxed text-fg-muted">
          {children}
        </p>
      ) : null}
    </div>
  );
}

/** Honest unavailable state: what is missing, why, what would
 *  populate it. Never an invented chart, placeholder bars, or a
 *  synthetic curve. */
function UnavailableState({
  title,
  body,
  populate,
}: {
  title: string;
  body: string;
  populate: string;
}) {
  return (
    <div className="border border-line bg-surface-2 px-3 py-4 sm:px-4">
      <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-fg">
        {title} <Badge variant="muted">UNKNOWN</Badge>
      </p>
      <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">{body}</p>
      <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
        What would populate it: {populate}
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* C1 — Price history (Area A). Hourly candles when the engine       */
/* retrieved them: Raydium via CoinGecko, PumpSwap via the keyless    */
/* GeckoTerminal endpoint (8 Dec 2026). The engine's own              */
/* ohlcv_status is quoted verbatim; when no candles were retrieved    */
/* the unavailable state stands. No price curve is drawn in this      */
/* view either way — the candles live in the report data (§3).        */
/* ------------------------------------------------------------------ */

export function PriceHistoryChart({
  ohlcvStatus,
  candlesReceived,
}: {
  ohlcvStatus: string | null;
  candlesReceived?: number | null;
}) {
  const hasCandles = (candlesReceived ?? 0) > 0;
  return (
    <figure
      aria-label={
        hasCandles ? "Price history — available" : "Price history — unavailable"
      }
    >
      <ChartTitle
        id="C1"
        title="Price history"
        tag={
          hasCandles ? (
            <Badge variant="info">OBSERVED</Badge>
          ) : (
            <Badge variant="muted">UNKNOWN</Badge>
          )
        }
      >
        {hasCandles
          ? `What did the price do over time? ${candlesReceived} hourly candles were retrieved for this investigation.`
          : "What did the price do over time? No price curve is drawn for this investigation."}
      </ChartTitle>
      {hasCandles ? (
        <div className="border border-line bg-surface-2 px-3 py-4 sm:px-4">
          <p className="flex flex-wrap items-center gap-2 text-sm font-medium text-fg">
            Price history available for this investigation{" "}
            <Badge variant="info">OBSERVED</Badge>
          </p>
          <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">
            {ohlcvStatus ??
              "Hourly candles were retrieved for this investigation."}
          </p>
          <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
            The candles are listed in the report data (§3); no price
            curve is drawn in this view.
          </p>
        </div>
      ) : (
        <UnavailableState
          title="Price history not available for this investigation"
          body={
            ohlcvStatus ??
            "No verified price feed is connected for this token, so no price history was retrieved."
          }
          populate="a verified price source, with its interval and window stated. The trade-volume figures are not reused as a price proxy."
        />
      )}
      {/* Audit 6.15: "OHLCV" needs a plain line; the chart as a
          whole needs its "so what" line (plan §3.4). */}
      <p className="mt-2 text-xs leading-relaxed text-fg-muted">
        OHLCV: {plainLine("OHLCV / price history")}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-fg-muted">
        {priceHistorySoWhat(hasCandles)}
      </p>
    </figure>
  );
}

/* ------------------------------------------------------------------ */
/* C3 — Liquidity history (Area B). One measured point, never a line.  */
/* "One point is one point." The point sits at T on the first-24h      */
/* window axis (creation → T); the axis is the window, the point is    */
/* the measurement.                                                     */
/* ------------------------------------------------------------------ */

export function LiquidityPointChart({
  obs,
  poolCreatedAt,
}: {
  obs: LiquidityObservation | null;
  poolCreatedAt: string | null;
}) {
  const usable = Boolean(
    obs &&
      !obs.error &&
      obs.classification &&
      obs.classification !== "UNAVAILABLE" &&
      obs.boundary_liquidity_usd !== null,
  );
  const figure = usable && obs
    ? formatBoundaryLiquidity(obs.boundary_liquidity_usd, obs.classification)
    : null;
  return (
    <figure aria-label="Liquidity history — one measured point">
      <ChartTitle
        id="C3"
        title="Liquidity history — one measured point"
        tag={<LiquidityClassificationBadge classification={obs?.classification} />}
      >
        How much liquidity was measured, and when? One measurement at
        one moment — a single point, never a line.
      </ChartTitle>
      {!obs || !figure || !obs.horizon_iso ? (
        <UnavailableState
          title="No boundary-liquidity point was measured"
          body="No pool in this investigation produced a boundary-liquidity measurement, so there is no point to draw. A missing measurement is unknown, not zero."
          populate="a Route C boundary measurement for a measurable pool, with its horizon T and rules version stated."
        />
      ) : (
        <div>
          <div
            className="relative border border-line bg-surface-2 px-3 pt-8 pb-3 sm:px-4"
            role="img"
            aria-label={`One measured point: boundary liquidity ${figure}, ${obs.classification} under rules ${obs.classification_version ?? "unknown"}, at T = ${formatUtc(obs.horizon_iso)} (creation+24h).`}
          >
            {/* Window axis: creation → T. The point sits at T. */}
            <div className="relative mx-2 h-px bg-line-strong">
              <span
                aria-hidden
                className="absolute top-1/2 right-0 size-2 -translate-y-1/2 rounded-full bg-accent"
              />
              <span
                aria-hidden
                className="absolute top-1/2 left-0 size-2 -translate-y-1/2 rounded-full border border-line-hard bg-surface"
              />
            </div>
            <div className="mt-2 flex justify-between font-mono text-[11px] text-fg-faint">
              <span title={poolCreatedAt ? formatUtc(poolCreatedAt) : undefined}>
                {poolCreatedAt
                  ? `created ${formatUtcShort(poolCreatedAt)}`
                  : "created — unknown"}
              </span>
              <span title={formatUtc(obs.horizon_iso)}>
                T {formatUtcShort(obs.horizon_iso)}
              </span>
            </div>
            <p className="mt-3 text-center">
              <span className="font-mono text-xl font-semibold text-fg tabular-nums">
                {figure}
              </span>{" "}
              <LiquidityClassificationBadge classification={obs.classification} />
            </p>
            <p className="mt-1 text-center text-xs text-fg-muted">
              Boundary liquidity at T = creation+24h · Route C · rules{" "}
              {obs.classification_version ?? "unknown"}
            </p>
            <p className="mt-1 text-center text-xs text-fg-faint">
              One point is one point — a single measurement is never
              drawn as a line, and this figure is never summed with
              any other pool.
            </p>
          </div>
          <figcaption className="mt-2 text-xs leading-relaxed text-fg-muted">
            {obs.classification} classifies only this boundary-liquidity measurement
            — not the pool, not its creation time, not the token.
            Source: on-chain — the boundary transaction and the vault
            walk (E4), independently verified. Not a CoinGecko figure.
          </figcaption>
          {/* v2.1: measurement-process timeline — creation →
              boundary trade → T. A timeline of HOW the one
              measurement was taken, not a liquidity history: still
              one point, no line is drawn. */}
          <div className="mt-4 border border-line bg-surface-2 px-3 py-3 sm:px-4">
            <svg
              viewBox="0 0 660 110"
              role="img"
              aria-label="How the one boundary-liquidity measurement was taken"
              className="w-full"
            >
              <line
                x1="40"
                y1="52"
                x2="620"
                y2="52"
                className="stroke-line-strong"
                strokeWidth="1"
              />
              <circle cx="40" cy="52" r="6" className="fill-seg-identified" />
              <circle cx="620" cy="52" r="6" className="fill-seg-measured" />
              <polygon
                points="606,44 612,52 606,60 600,52"
                className="fill-seg-measured"
              />
              <text
                x="40"
                y="72"
                fontSize="11"
                className="fill-fg"
                fontFamily="ui-monospace, Menlo, Consolas, monospace"
              >
                Pool created
              </text>
              <text
                x="40"
                y="86"
                fontSize="11"
                className="fill-fg-muted"
                fontFamily="ui-monospace, Menlo, Consolas, monospace"
              >
                {poolCreatedAt ? formatUtcShort(poolCreatedAt) : "Unknown"}
              </text>
              <text
                x="620"
                y="72"
                textAnchor="end"
                fontSize="11"
                className="fill-fg"
                fontFamily="ui-monospace, Menlo, Consolas, monospace"
              >
                T — creation+24h
              </text>
              <text
                x="620"
                y="86"
                textAnchor="end"
                fontSize="11"
                className="fill-fg-muted"
                fontFamily="ui-monospace, Menlo, Consolas, monospace"
              >
                {formatUtcShort(obs.horizon_iso)}
              </text>
              {obs.boundary_tx_hash ? (
                <text
                  x="620"
                  y="30"
                  textAnchor="end"
                  fontSize="11"
                  className="fill-accent"
                  fontFamily="ui-monospace, Menlo, Consolas, monospace"
                >
                  Boundary trade — seconds before T
                </text>
              ) : null}
            </svg>
            {/* The walk facts, beside the point: what the
                measurement-process timeline establishes. Row counts
                live in the record's limitation text (rendered in the
                caption below); the typed counts are shown here. */}
            <p className="mt-1 font-mono text-[11px] leading-relaxed text-fg-muted">
              Walk over (boundary, T]:{" "}
              {obs.walk_complete === null
                ? "unknown"
                : obs.walk_complete
                  ? "complete"
                  : "incomplete"}{" "}
              · {obs.lp_event_count ?? "Unknown"} LP events ·{" "}
              {obs.unknown_event_count ?? "Unknown"} unknown events
            </p>
            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
              How the one measurement was taken: the boundary trade sits
              seconds before T.
              {obs.limitation ? (
                <> {obs.limitation}</>
              ) : null}{" "}
              One point, one measurement — no history line is drawn.
            </p>
          </div>
        </div>
      )}
    </figure>
  );
}

/* ------------------------------------------------------------------ */
/* C4 — Pool comparison (Area B). v2.1 treatment (chart/visual        */
/* revision, 4 Dec 2026): the 16-row wall is gone. The chart is now   */
/* a measured-vs-identified bar, the measured pool's bar in full, */
/* venue-distribution bars, a pool-discovery timeline, and the 16  */
/* identified-only pools grouped by venue with truncated address +    */
/* creation date each.                                                */
/*                                                                     */
/* Correction v2.1 makes to v2 (data audit of check-job.json): venue   */
/* and creation time WERE retrieved for all 17 pools (CoinGecko       */
/* response); only liquidity figures were not retrieved for the 16.    */
/* The v2 wording "no addresses, venues or figures … because none     */
/* were retrieved" is superseded: the retrieved fields are shown,     */
/* and no liquidity figure is shown for the 16 — so no bar is drawn   */
/* for them either. It is never drawn as a zero-length bar. Liquidity  */
/* is never summed across pools.                                       */
/* ------------------------------------------------------------------ */

function groupByProgram(pools: DiscoveredPool[]) {
  const groups = new Map<string, DiscoveredPool[]>();
  for (const p of pools) {
    const key = p.program ?? "Unknown program";
    const list = groups.get(key) ?? [];
    list.push(p);
    groups.set(key, list);
  }
  return [...groups.entries()]
    .map(([program, list]) => ({ program, list }))
    .sort((a, b) => b.list.length - a.list.length);
}

/** Measured-vs-identified bar (founder, 6 Dec 2026): one
 *  horizontal bar split into the measured segment and the
 *  identified-only segment, drawn from the record's own counts.
 *  The bar is the measurability chart — a count, never a liquidity
 *  figure. No pool is ever drawn as a zero-length bar. */
function MeasuredBar({
  measured,
  total,
}: {
  measured: number;
  total: number;
}) {
  const identified = Math.max(0, total - measured);
  const measuredPct = total > 0 ? (measured / total) * 100 : 0;
  const identifiedPct = total > 0 ? (identified / total) * 100 : 0;
  return (
    <div className="border border-line bg-surface-2 px-3 py-4 sm:px-4">
      <p className="flex flex-wrap items-baseline gap-x-2">
        <span className="font-mono text-xl font-semibold text-fg tabular-nums">
          {measured} of {total}
        </span>
        <Badge variant="info">OBSERVED</Badge>
        <span className="text-sm text-fg-muted">pools measured</span>
      </p>
      <div
        className="relative mt-3 h-3 w-full border border-line-strong bg-surface"
        role="img"
        aria-label={`${measured} of ${total} pools measured; ${identified} identified only`}
      >
        <div
          className="absolute inset-y-0 left-0 bg-seg-measured"
          style={{ width: `${measuredPct}%` }}
        />
        <div
          className="absolute inset-y-0 right-0 bg-seg-identified"
          style={{ width: `${identifiedPct}%` }}
        />
      </div>
      <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted">
        <span>
          <span
            aria-hidden
            className="mr-1 inline-block size-2.5 bg-seg-measured"
          />
          {measured} measured
        </span>
        <span>
          <span
            aria-hidden
            className="mr-1 inline-block size-2.5 bg-seg-identified"
          />
          {identified} identified only — no usable measurement
        </span>
      </p>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        <strong className="font-semibold text-fg">
          {measured === 0
            ? "No pools measured"
            : `${measured} ${measured === 1 ? "pool" : "pools"} measured`}
        </strong>{" "}
        — {identified} were identified but have no usable measurement.
        The bar distinguishes measured pools from identified-only
        pools; the count is OBSERVED, not a liquidity classification.
      </p>
    </div>
  );
}

/** Venue-distribution bars: counts of identified pools per venue.
 *  Grey fills count identified pools; the amber tag marks the venue
 *  holding the measured pool — the one pool whose matching
 *  observation carries a usable figure (the PoolComparisonChart
 *  rule: a measurable candidate is not itself a successful
 *  measurement). `measuredAddress` is null when no pool was
 *  measured, and no venue is badged then. */
function VenueDistributionBars({
  pools,
  measuredAddress,
}: {
  pools: DiscoveredPool[];
  measuredAddress: string | null;
}) {
  const groups = groupByProgram(pools);
  const max = Math.max(1, ...groups.map((g) => g.list.length));
  return (
    <div>
      <p className="mb-2 text-xs leading-relaxed text-fg-muted">
        <strong className="font-semibold text-fg">
          Where the {pools.length} pools sit — by venue.
        </strong>{" "}
        Counts of identified pools per venue. Grey bars count
        identified pools; the amber tag marks the one measured pool.
      </p>
      <ul className="space-y-2">
        {groups.map((g) => {
          const holdsMeasured =
            measuredAddress !== null &&
            g.list.some((p) => p.address === measuredAddress);
          return (
            <li
              key={g.program}
              className="flex items-center gap-3 text-xs"
            >
              <span className="w-36 shrink-0 truncate text-fg-muted sm:w-44">
                <strong className="font-semibold text-fg">
                  {programLabel(g.program)}
                </strong>{" "}
                · {g.list.length} pool{g.list.length === 1 ? "" : "s"}
                {holdsMeasured ? (
                  <>
                    {" "}
                    <Badge variant="accent">MEASURED</Badge>
                  </>
                ) : null}
              </span>
              <span
                className="relative h-3 flex-1 border border-line-strong bg-surface-2"
                role="img"
                aria-label={`${programLabel(g.program)}: ${g.list.length} pools`}
              >
                <span
                  className="absolute inset-y-0 left-0 bg-seg-identified"
                  style={{ width: `${(g.list.length / max) * 100}%` }}
                />
              </span>
              <span className="w-6 shrink-0 text-right font-mono font-medium text-fg tabular-nums">
                {g.list.length}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

interface DayBucket {
  dayStart: number;
  label: string;
  pools: DiscoveredPool[];
}

/** Longest run of consecutive calendar days (between min and max)
 *  on which no pool was created. Returns the run's start/end labels
 *  and length, or null when every day in the range has a pool. */
function longestEmptyRun(
  byDay: Map<string, DayBucket>,
  min: number,
  max: number,
): { start: string; end: string; days: number } | null {
  const oneDay = 86_400_000;
  const fmt = (t: number) =>
    new Date(t).toLocaleDateString("en-GB", {
      day: "numeric",
      month: "short",
      timeZone: "UTC",
    });
  const dayKey = (t: number) => {
    const d = new Date(t);
    return `${d.getUTCFullYear()}-${d.getUTCMonth()}-${d.getUTCDate()}`;
  };
  let best: { start: string; end: string; days: number } | null = null;
  let runStart: number | null = null;
  let runDays = 0;
  const flush = (endDay: number) => {
    if (runStart !== null && runDays > 0) {
      if (!best || runDays > best.days)
        best = { start: fmt(runStart), end: fmt(endDay), days: runDays };
    }
    runStart = null;
    runDays = 0;
  };
  for (let t = min; t <= max; t += oneDay) {
    if (byDay.has(dayKey(t))) flush(t - oneDay);
    else {
      if (runStart === null) runStart = t;
      runDays += 1;
    }
  }
  flush(max);
  return best;
}

/** Pool-discovery timeline: one dot per pool, placed on its
 *  creation date, stacked per day. Amber dot = the measured pool
 *  only — the one pool whose matching observation carries a usable
 *  figure. Every other dot is grey: a measurable candidate is not
 *  itself a successful measurement, so candidate dots are never
 *  coloured amber. `measuredAddress` is null when no pool was
 *  measured; the caption then says so instead of naming a
 *  measured pool. The longest gap with no new pools is stated,
 *  computed from the data — never hardcoded. */
function PoolDiscoveryTimeline({
  pools,
  measuredAddress,
  measuredCreatedAt,
}: {
  pools: DiscoveredPool[];
  measuredAddress: string | null;
  measuredCreatedAt: string | null;
}) {
  const dated = pools
    .map((p) => ({
      pool: p,
      time: p.pool_created_at ? Date.parse(p.pool_created_at) : NaN,
    }))
    .filter((d) => Number.isFinite(d.time))
    .sort((a, b) => a.time - b.time);
  const undated = pools.length - dated.length;
  if (dated.length === 0) return null;
  const min = dated[0].time;
  const max = dated[dated.length - 1].time;
  const span = Math.max(1, max - min);
  const x = (t: number) => 40 + ((t - min) / span) * 580;
  const dayKey = (t: number) => {
    const d = new Date(t);
    return `${d.getUTCFullYear()}-${d.getUTCMonth()}-${d.getUTCDate()}`;
  };
  const byDay = new Map<string, DayBucket>();
  for (const d of dated) {
    const key = dayKey(d.time);
    const bucket = byDay.get(key) ?? {
      dayStart: Date.UTC(
        new Date(d.time).getUTCFullYear(),
        new Date(d.time).getUTCMonth(),
        new Date(d.time).getUTCDate(),
      ),
      label: new Date(d.time).toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        timeZone: "UTC",
      }),
      pools: [],
    };
    bucket.pools.push(d.pool);
    byDay.set(key, bucket);
  }
  const days = [...byDay.values()].sort((a, b) => a.dayStart - b.dayStart);
  // Longest run of calendar days with no pool created, computed
  // from the data — never hardcoded.
  const gap = longestEmptyRun(byDay, min, max);
  const fmtDay = (t: number) =>
    new Date(t).toLocaleDateString("en-GB", {
      day: "numeric",
      month: "short",
      timeZone: "UTC",
    });
  const counts = days
    .map((d) => `${d.label} ×${d.pools.length}`)
    .join(", ");
  return (
    <div>
      <svg
        viewBox="0 0 660 150"
        role="img"
        aria-label={`Pool discovery timeline: ${dated.length} pools created ${fmtDay(min)} to ${fmtDay(max)}`}
        className="w-full"
      >
        <line
          x1="40"
          y1="110"
          x2="620"
          y2="110"
          className="stroke-line-strong"
          strokeWidth="1"
        />
        {days.map((d) => {
          const cx = x(d.dayStart + 12 * 3_600_000);
          return (
            <g key={d.label}>
              {d.pools.map((p, i) => (
                <circle
                  key={p.address}
                  cx={cx}
                  cy={104 - i * 12}
                  r="5"
                  className={
                    measuredAddress !== null &&
                    p.address === measuredAddress
                      ? "fill-seg-measured"
                      : "fill-seg-identified"
                  }
                />
              ))}
              <text
                x={cx}
                y={104 - d.pools.length * 12 - 4}
                textAnchor="middle"
                fontSize="11"
                className="fill-fg-muted"
                fontFamily="ui-monospace, Menlo, Consolas, monospace"
              >
                {d.pools.length}
              </text>
            </g>
          );
        })}
        <text
          x="40"
          y="128"
          fontSize="11"
          className="fill-fg-muted"
          fontFamily="ui-monospace, Menlo, Consolas, monospace"
        >
          {fmtDay(min)}
        </text>
        <text
          x="620"
          y="128"
          textAnchor="end"
          fontSize="11"
          className="fill-fg-muted"
          fontFamily="ui-monospace, Menlo, Consolas, monospace"
        >
          {fmtDay(max)}
        </text>
        {gap ? (
          <text
            x="330"
            y="128"
            textAnchor="middle"
            fontSize="11"
            className="fill-fg-faint"
            fontFamily="ui-monospace, Menlo, Consolas, monospace"
          >
            No new pools {gap.start}–{gap.end} ({gap.days} days)
          </text>
        ) : null}
      </svg>
      <p className="mt-1 text-xs leading-relaxed text-fg-muted">
        Each dot is one pool, placed on its creation date.{" "}
        {measuredAddress !== null
          ? `Amber dot: the measured pool${measuredCreatedAt && Number.isFinite(Date.parse(measuredCreatedAt)) ? ` (created ${fmtDay(Date.parse(measuredCreatedAt))})` : ""}. `
          : "No pool was measured in this investigation — every dot is an identified-only pool. "}
        New pools by day: {counts} — {dated.length} in total, across{" "}
        {days.length} days with new pools.
        {undated > 0
          ? ` ${undated} pool${undated === 1 ? "" : "s"} have no retrieved creation date and are not on the timeline.`
          : ""}
      </p>
    </div>
  );
}

export function PoolComparisonChart({
  pools,
  measured,
  measuredObs,
  generatedAt,
  onSelectPool,
}: {
  pools: DiscoveredPool[];
  measured: DiscoveredPool | null;
  measuredObs: LiquidityObservation | null;
  /** Check timestamp: pool discovery is CoinGecko data, cached. */
  generatedAt: string;
  onSelectPool: (poolAddress: string) => void;
}) {
  // A measurable candidate is not itself a successful measurement.
  // Count a pool as measured only when its matching observation carries
  // a usable figure. Keep the selected candidate separate from the
  // other identified-only pools if the measurement failed or is unknown.
  const identifiedOnly = pools.filter((p) => p.address !== measured?.address);
  const hasUsableMeasurement = Boolean(
    measured &&
      measuredObs &&
      !measuredObs.error &&
      measuredObs.classification &&
      measuredObs.classification !== "UNAVAILABLE" &&
      measuredObs.boundary_liquidity_usd !== null,
  );
  const measuredCount = hasUsableMeasurement ? 1 : 0;
  const identifiedGroups = groupByProgram(identifiedOnly);
  return (
    <figure aria-label="Pool comparison — measured vs identified-only">
      <ChartTitle
        id="C4"
        title="Pool comparison — which pools were measured, and how much where?"
        tag={
          <span className="font-mono text-xs text-fg-muted">
            {measuredCount} of {pools.length} measured
          </span>
        }
      >
        {hasUsableMeasurement
          ? "One pool has a usable boundary-liquidity measurement."
          : measured
            ? "A pool was selected for measurement, but no usable boundary-liquidity figure is available."
            : "No usable boundary-liquidity measurement is available."}{" "}
        The other {identifiedOnly.length} identified pools are grouped
        by venue with their creation dates; no liquidity figure was
        retrieved for them.
      </ChartTitle>

      <div className="space-y-6">
        <MeasuredBar measured={measuredCount} total={pools.length} />

        {measured ? (
          <div>
            <button
              type="button"
              onClick={() => onSelectPool(measured.address)}
              className="block w-full touch-manipulation text-left"
              aria-label={`Open the pool investigation for the measured pool ${measured.name ?? "Unnamed pool"}`}
            >
              <span className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <span className="text-sm font-semibold tracking-tight text-fg">
                  {measured.name ?? "Unnamed pool"}
                  <span className="ml-2 font-mono text-xs font-normal text-fg-muted">
                    {programLabel(measured.program)}
                  </span>
                  <span className="ml-2 font-mono text-xs font-normal text-fg-faint">
                    {shortAddress(measured.address, 8, 6)}
                  </span>
                </span>
                <span className="flex items-center gap-2">
                  {measuredObs?.classification ? (
                    <Badge
                      variant={
                        measuredObs.classification === "EXACT"
                          ? "accent"
                          : measuredObs.classification === "PARTIAL"
                            ? "warn"
                            : measuredObs.classification === "APPROXIMATE"
                              ? "outline"
                              : "muted"
                      }
                    >
                      {measuredObs.classification}
                    </Badge>
                  ) : (
                    <Badge variant="muted">UNKNOWN</Badge>
                  )}
                  <span aria-hidden className="text-xs text-accent">
                    Open pool investigation →
                  </span>
                </span>
              </span>
              <span className="mt-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-xs text-fg-muted">
                <span className="font-mono text-sm font-medium text-fg tabular-nums">
                  {hasUsableMeasurement
                    ? <MeasuredPoolFigure obs={measuredObs} />
                    : "No usable boundary-liquidity figure"}
                </span>
                <span title={measured.pool_created_at ? formatUtc(measured.pool_created_at) : undefined}>
                  Created{" "}
                  {measured.pool_created_at
                    ? formatUtcShort(measured.pool_created_at)
                    : "Unknown"}
                </span>
              </span>
            </button>
          </div>
        ) : null}

        <VenueDistributionBars
          pools={pools}
          measuredAddress={
            hasUsableMeasurement ? (measured?.address ?? null) : null
          }
        />

        <PoolDiscoveryTimeline
          pools={pools}
          measuredAddress={
            hasUsableMeasurement ? (measured?.address ?? null) : null
          }
          measuredCreatedAt={
            hasUsableMeasurement ? (measured?.pool_created_at ?? null) : null
          }
        />

        {/* The 16 identified-only pools, grouped by venue. Venue and
            creation time were retrieved for each; no liquidity figure
            was retrieved for any of them — so no bar, no figure, and
            no deep-dive for these rows. */}
        <div>
          <p className="mb-2 text-xs leading-relaxed text-fg-muted">
            <strong className="font-semibold text-fg">
              The {identifiedOnly.length} identified-only pools, grouped
              by venue.
            </strong>{" "}
            Venue and creation time were retrieved for each; no
            liquidity figure was retrieved for any of them.
          </p>
          {/* Audit 7.5: "venue" needs a plain line. */}
          <p className="mb-2 text-xs leading-relaxed text-fg-muted">
            Venue: {plainLine("Venue")}
          </p>
          <div className="space-y-4">
            {identifiedGroups.map((g) => (
              <div key={g.program}>
                <p className="flex flex-wrap items-baseline gap-x-2 border-b border-line pb-1 text-sm">
                  <span className="font-semibold tracking-tight text-fg">
                    {programLabel(g.program)} — {g.list.length} pool
                    {g.list.length === 1 ? "" : "s"}
                  </span>
                  <span className="text-xs text-fg-faint">
                    · liquidity not measured
                  </span>
                  <Badge variant="muted">UNKNOWN</Badge>
                </p>
                <ul className="divide-y divide-line">
                  {[...g.list]
                    .sort((a, b) =>
                      (a.pool_created_at ?? "").localeCompare(
                        b.pool_created_at ?? "",
                      ),
                    )
                    .map((p) => (
                      <li
                        key={p.address}
                        className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 py-1.5 font-mono text-xs"
                      >
                        {/* One step to the record: the pool address
                            links to its explorer account. No
                            deep-dive is offered for identified-only
                            pools — nothing was measured for them. */}
                        <a
                          href={solscanAccountUrl(p.address)}
                          target="_blank"
                          rel="noreferrer"
                          className="text-accent underline-offset-4 hover:underline"
                          title={p.address}
                        >
                          {shortAddress(p.address, 8, 5)}
                        </a>
                        <span
                          className="text-fg-faint"
                          title={
                            p.pool_created_at
                              ? formatUtc(p.pool_created_at)
                              : undefined
                          }
                        >
                          created{" "}
                          {p.pool_created_at
                            ? formatUtcShort(p.pool_created_at)
                            : "Unknown"}
                        </span>
                      </li>
                    ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      </div>
      <figcaption className="mt-3 text-xs leading-relaxed text-fg-muted">
        {pools.length} pools identified by CoinGecko (provider-bounded;
        an incomplete search is not proof no other pools exist),
        checked {formatGeneratedAt(generatedAt)} — cached data from the
        stored report, not live. The absence of a bar is the
        information — never a zero-length bar, never a zero. The
        measured bar is an on-chain measurement (E4), not a CoinGecko
        figure. Boundary liquidity is never summed across pools.
      </figcaption>
    </figure>
  );
}

/* ------------------------------------------------------------------ */
/* C2 — Volume history (Area D) and C6 — Activity over time (Area D).  */
/* One measured period only: the engine stores the aggregate count     */
/* for the window, not a bucket series, so no per-bucket breakdown is  */
/* drawn (design inventory §9 C2). The single bar is the measured      */
/* period; selection is on that period. Both carry the PARTIAL         */
/* qualification and the D2 caption on the chart itself.               */
/* ------------------------------------------------------------------ */

export function MeasuredPeriodChart({
  id,
  title,
  question,
  valueLabel,
  barLabel,
  windowLabel,
  partial,
  pagesFetched,
  tradeCount,
  generatedAt,
  mode,
  onSelect,
}: {
  id: "C2" | "C6";
  title: string;
  question: string;
  valueLabel: React.ReactNode;
  barLabel: string;
  windowLabel: string;
  partial: boolean;
  pagesFetched: number | null;
  tradeCount: number | null;
  /** Check timestamp: the trade page is CoinGecko data, cached. */
  generatedAt: string;
  /** The workspace mode: the page ticks and the "retrieved in N
   *  pages" fetch detail are Evidence only (plan §6.2 — "Pages
   *  fetched" is a retrieval detail, not a finding). The PARTIAL
   *  qualification and the coverage limitation stay in both modes. */
  mode: WorkspaceMode;
  onSelect?: () => void;
}) {
  return (
    <figure aria-label={`${title} — one measured period`}>
      <ChartTitle
        id={id}
        title={title}
        tag={
          partial ? (
            <Badge variant="warn">PARTIAL</Badge>
          ) : (
            <Badge variant="outline">Complete</Badge>
          )
        }
      >
        {question}
      </ChartTitle>
      <div className="border border-line bg-surface-2 px-3 py-4 sm:px-4">
        <p className="text-center">
          <span className="font-mono text-xl font-semibold text-fg tabular-nums">
            {valueLabel}
          </span>
        </p>
        <p className="mt-1 text-center text-xs text-fg-muted">
          {barLabel}
        </p>
        {/* The single measured period, as one bar. Info blue =
            observed-series treatment (prototype .bar-fill.blue),
            not a segment colour. */}
        <div
          className="relative mx-auto mt-3 h-24 w-full max-w-md"
          role="img"
          aria-label={`One measured period: ${barLabel}. ${partial ? "Page-capped lower bound." : "Window fully retrieved."}`}
        >
          <div className="absolute inset-x-0 bottom-6 top-0 flex items-end">
            <button
              type="button"
              onClick={onSelect}
              disabled={!onSelect}
              className={cn(
                "h-full w-full bg-info/70",
                onSelect &&
                  "touch-manipulation outline-accent focus-visible:outline-2",
              )}
              aria-label={
                onSelect
                  ? `Select the measured period: ${barLabel}`
                  : `Measured period: ${barLabel}`
              }
            />
          </div>
          <div className="absolute inset-x-0 bottom-0 border-t border-line-strong pt-1 text-center font-mono text-[11px] text-fg-faint">
            {windowLabel}
          </div>
        </div>
        {/* v2.1: page ticks — why the figure is PARTIAL. One tick
            per trade page fetched (100 trades each); the fetch
            stopped at the page cap. No per-page counts are claimed:
            the record holds the aggregate, not a per-page series.
            Evidence only (plan §6.2): the ticks name the fetch
            itself, not the finding. */}
        {mode === "verify" && pagesFetched !== null && pagesFetched > 0 ? (
          <div className="mx-auto mt-3 flex max-w-md flex-wrap items-center gap-1">
            {Array.from({ length: pagesFetched }, (_, i) => (
              <span
                key={i}
                aria-hidden
                className="flex h-6 min-w-6 items-center justify-center border border-line-strong bg-surface px-1 font-mono text-[11px] text-fg-muted"
              >
                {i + 1}
              </span>
            ))}
            <span className="ml-1 text-xs text-fg-muted">
              {pagesFetched} page{pagesFetched === 1 ? "" : "s"} fetched
              (100 trades each)
              {tradeCount !== null
                ? ` — ${formatInt(tradeCount)} trades counted`
                : ""}
              {partial
                ? ". The fetch stopped at the page cap."
                : ". Window fully retrieved."}
            </span>
          </div>
        ) : null}
        <p className="mt-2 text-center text-xs leading-relaxed text-fg-muted">
          {partial ? (
            <>
              Page-capped —{" "}
              {mode === "verify" &&
              tradeCount !== null &&
              pagesFetched !== null
                ? `${formatInt(tradeCount)} trades retrieved in ${pagesFetched} page${pagesFetched === 1 ? "" : "s"} (100 trades per page, 20,000-trade fetch cap); the true window total is unknown and is at least this figure.`
                : "the trade page was capped, so the figures are a lower bound."}{" "}
              <span className="font-medium text-fg">
                {COVERAGE_CAPTION}
              </span>
            </>
          ) : (
            "Window fully retrieved."
          )}
        </p>
        <p className="mt-1 text-center text-xs text-fg-faint">
          No per-bucket breakdown is drawn. The engine stores the
          aggregate count for the window, not a bucket series;
          splitting it across buckets would invent data.
        </p>
        <p className="mt-1 text-center text-xs text-fg-faint">
          Source: CoinGecko trade page — cached data from the stored
          report (checked {formatGeneratedAt(generatedAt)}), not live.
        </p>
      </div>
    </figure>
  );
}

/* ------------------------------------------------------------------ */
/* C5 — Holder distribution (Area C). JOB: unavailable state.          */
/* ------------------------------------------------------------------ */

export function HolderDistributionChart() {
  return (
    <figure aria-label="Holder distribution — unavailable">
      <ChartTitle
        id="C5"
        title="Holder distribution"
        tag={<Badge variant="muted">UNKNOWN</Badge>}
      >
        Who holds this token, and how is it distributed? This section
        is text, not a visualisation, until the engine can populate it.
      </ChartTitle>
      <UnavailableState
        title="Holder distribution not established for this investigation"
        body="No holder census was retrieved — no distribution, no top holders, no seniority breakdown. No holder retrieval ran for this investigation."
        populate="a holder snapshot at a stated time, with LP/curve/burn/exchange exclusions specified. Trade records describe trading, not holdings, and are never used as a substitute."
      />
      {/* Audit 9.1–9.2: "holder census", "seniority breakdown" and
          the exclusions need plain lines. */}
      <p className="mt-2 text-xs leading-relaxed text-fg-muted">
        Holder census: {plainLine("Holder census")}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-fg-muted">
        Seniority breakdown: {plainLine("Seniority breakdown")}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-fg-muted">
        LP / curve / burn / exchange exclusions:{" "}
        {plainLine("LP / curve / burn / exchange exclusions")}
      </p>
    </figure>
  );
}

/* ------------------------------------------------------------------ */
/* C7 — Wallet flows (Area E). Future capability, clearly marked as a  */
/* demonstration: filter bar, time bar, and transaction-detail panel   */
/* chrome are shown; NO fabricated nodes, edges, or transactions.      */
/* ------------------------------------------------------------------ */

export function WalletFlowsDemo() {
  return (
    <figure aria-label="Wallet flows — future capability demonstration">
      <ChartTitle
        id="C7"
        title="Wallet flows"
        tag={<Badge variant="muted">FUTURE ONLY</Badge>}
      >
        How do wallets relate through this token? No relationship is
        established by this investigation — the view below shows what
        the capability will look like, with no investigation data in it.
      </ChartTitle>
      <div className="border border-dashed border-line-hard bg-surface-2 px-3 py-4 sm:px-4">
        {/* Founder decision D4 (slice 3): one plain line above the
            demo chrome, so a beginner does not read it as a working
            feature. */}
        <p className="text-xs leading-relaxed text-fg-muted">
          This is a preview of a future feature — the wallet-flows
          graph. It shows no data from this investigation.
        </p>
        <p className="mt-2 border border-warn/50 bg-surface px-3 py-2 text-xs font-medium leading-relaxed text-fg">
          Demonstration — no investigation data. Future capability ·
          demonstration only.
        </p>
        {/* Filter bar chrome (not functional inputs). */}
        <div
          aria-hidden
          className="mt-3 flex flex-wrap gap-2"
        >
          {["Token", "USD min", "USD max", "Direction", "Time"].map(
            (label) => (
              <span
                key={label}
                className="border border-line-strong bg-surface px-2 py-1.5 font-mono text-[11px] text-fg-faint"
              >
                {label}
              </span>
            ),
          )}
        </div>
        {/* Graph canvas chrome: wireframe empty state, no nodes/edges. */}
        <div
          aria-hidden
          className="relative mt-3 h-48 border border-line-strong bg-surface"
        >
          <div className="absolute inset-0 bg-surface" />
          <p className="absolute inset-0 flex items-center justify-center px-4 text-center text-xs leading-relaxed text-fg-faint">
            No graph — no transfer set has been verified for this
            investigation.
          </p>
        </div>
        {/* Time bar chrome. */}
        <div
          aria-hidden
          className="relative mt-3 h-8 border border-line-strong bg-surface"
        >
          <span className="absolute inset-y-0 left-0 w-1/3 border-r border-line-strong bg-surface-2" />
          <span className="absolute top-1/2 left-2 -translate-y-1/2 font-mono text-[11px] text-fg-faint">
            Time
          </span>
        </div>
        {/* Transaction-detail panel chrome. */}
        <div aria-hidden className="mt-3 border border-line bg-surface px-3 py-2">
          <p className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
            Transaction detail
          </p>
          <p className="mt-1 text-xs text-fg-faint">
            Select a transfer to inspect it — no transfers are
            available to select.
          </p>
        </div>
        <p className="mt-3 text-xs leading-relaxed text-fg-muted">
          What this view will do: show observed transfers between
          wallets (from / to, amount, timestamp), so a relationship is
          shown only where the evidence establishes it. Trading
          activity is not wallet flow, and is not re-presented as a
          graph. What it needs: observed transfers with from/to, value,
          and timestamp, plus a stated retrieval cap. What is missing
          today: no transfer set exists, no funding graph, no
          clustering rule, and no provider supplies one. Interaction
          alone is not a relationship.
        </p>
      </div>
    </figure>
  );
}

/**
 * Measured-pool figure line for the C4 bar, rendered by the parent
 * section (which owns the liquidity observation). Exported so the
 * section and the chart stay in agreement about the one figure
 * EXACT classifies.
 */
export function MeasuredPoolFigure({
  obs,
}: {
  obs: LiquidityObservation | null;
}) {
  if (
    !obs ||
    obs.error ||
    !obs.classification ||
    obs.classification === "UNAVAILABLE" ||
    obs.boundary_liquidity_usd === null
  ) return null;
  const badgeVariant =
    obs.classification === "EXACT"
      ? "accent"
      : obs.classification === "PARTIAL"
        ? "warn"
        : obs.classification === "APPROXIMATE"
          ? "outline"
          : "muted";
  return (
    <>
      Boundary liquidity{" "}
      {formatBoundaryLiquidity(
        obs.boundary_liquidity_usd,
        obs.classification,
      )}{" "}
      <Badge variant={badgeVariant}>{obs.classification}</Badge>
      {obs.horizon_iso ? (
        <span className="text-fg-faint">
          {" "}
          · at T {formatUtcShort(obs.horizon_iso)}
        </span>
      ) : null}
    </>
  );
}
