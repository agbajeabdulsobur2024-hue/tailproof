import { Fragment } from "react";
import {
  CheckCircle2,
  ExternalLink,
  Minus,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { CopyButton } from "@/components/CopyButton";
import { EvidenceExplorer } from "@/components/EvidenceExplorer";
import type {
  CheckReport,
  DiscoveredPool,
  Investigation,
  LiquidityObservation,
  MarketSummary,
} from "@/lib/types";
import { isPlainLanguageSummary } from "@/lib/types";
import {
  formatBoundaryLiquidity,
  formatGeneratedAt,
  formatInt,
  formatPct,
  formatPriceUsd,
  formatShare,
  formatUsd,
  formatUsdCompact,
  formatUtc,
  formatUtcShort,
  humanizeReasonCode,
  jupiterTokenUrl,
  shortAddress,
  solscanAccountUrl,
  solscanTxUrl,
} from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Liquidity classification tag, per terminal.html's tag CSS (§2, §4):
 * EXACT wears amber (the accent); PARTIAL wears the warning amber in
 * the market rows. UNKNOWN is grey and NEVER red. APPROXIMATE and
 * UNAVAILABLE have no explicit rule in terminal.html, so they render
 * neutral (ink/grey hairline, no colour) per the plan's fallback rule.
 */
function ClassificationBadge({
  classification,
}: {
  classification: string | null;
}) {
  if (classification === "EXACT")
    return <Badge variant="accent">EXACT</Badge>;
  if (classification === "APPROXIMATE")
    return <Badge variant="default">APPROXIMATE</Badge>;
  if (classification === "UNAVAILABLE")
    return <Badge variant="default">UNAVAILABLE</Badge>;
  return <Badge variant="muted">{classification ?? "Unclassified"}</Badge>;
}

/**
 * Identity confidence: terminal.html shows the confidence word as plain
 * text (DES tile) with no coloured tag of its own, so every level renders
 * neutral — grey hairline, no colour. UNRESOLVED is an unknown, never an
 * error, so it never wears red.
 */
function ConfidenceBadge({ confidence }: { confidence: string | null }) {
  return <Badge variant="muted">{confidence ?? "Unknown"}</Badge>;
}

/**
 * Finding-level tag, per terminal.html: OBSERVED wears blue (§5.2
 * evidence table, §9 C5); UNKNOWN wears grey and never red (§4 note,
 * fixes G16); VERIFIED wears the semantic verified token (founder
 * decision, 4 Dec 2026 — Badge variant "verified", --color-verified
 * aliases the existing --color-ok; evidence checked against its
 * stated source/methodology, not a guarantee of the interpretation).
 * INFERRED wears violet (§9 C5: "violet reserved for data-only use
 * (INFERRED tag)"); the shared Badge carries the violet variant (R-39).
 */
function FindingLevelTag({
  level,
}: {
  level: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";
}) {
  if (level === "VERIFIED") return <Badge variant="verified">VERIFIED</Badge>;
  if (level === "OBSERVED") return <Badge variant="info">OBSERVED</Badge>;
  if (level === "UNKNOWN") return <Badge variant="muted">UNKNOWN</Badge>;
  return <Badge variant="violet">INFERRED</Badge>;
}

/**
 * Panel header, terminal-style: mono function code + sans semibold
 * title (R-17 — the code stays mono amber, the title is the display
 * voice), meta at the right, hairline beneath. Sections are separated
 * by a stronger hairline and wider rhythm than the rows inside them
 * (R-03a: depth by rhythm, not cards).
 */
function Section({
  id,
  code,
  title,
  meta,
  children,
}: {
  id?: string;
  code?: string;
  title: string;
  meta?: string;
  children: React.ReactNode;
}) {
  return (
    <section
      id={id}
      aria-label={title}
      className="min-w-0 scroll-mt-24 border-t border-line-strong pt-5"
    >
      <div className="flex items-baseline justify-between gap-4 border-b border-line pb-2">
        <h2 className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-fg">
          {code ? (
            <span className="font-mono text-xs font-semibold tracking-widest text-accent">
              {code} —
            </span>
          ) : null}
          <span className="text-sm font-semibold tracking-tight">{title}</span>
        </h2>
        {meta ? (
          <span className="shrink-0 font-mono text-label tracking-widest text-fg-faint uppercase">
            {meta}
          </span>
        ) : null}
      </div>
      <div className="pt-4">{children}</div>
    </section>
  );
}

/** One terminal rowline: muted label left, value right (wraps below the
 *  label when it cannot fit — long mints and timestamps never overflow). */
function Rowline({
  label,
  stack,
  children,
}: {
  label: string;
  stack?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "flex gap-x-4 gap-y-1 border-b border-line py-2 last:border-b-0",
        stack ? "flex-col" : "flex-wrap items-baseline justify-between",
      )}
    >
      <dt className="shrink-0 font-mono text-label tracking-widest text-fg-faint uppercase">
        {label}
      </dt>
      <dd
        className={cn(
          "min-w-0 text-sm text-fg",
          stack ? "break-all" : "text-right break-words tabular-nums",
        )}
      >
        {children}
      </dd>
    </div>
  );
}

type FindingLevel = "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";

interface Finding {
  level: FindingLevel;
  title: string;
  body: string;
  evidence?: React.ReactNode;
}

/** One finding row of the numbered Terminal table: number, level tag,
 *  title, body, and its evidence inline — no finding needs a tab-hunt. */
function FindingRow({
  index,
  level,
  title,
  body,
  evidence,
}: Finding & { index: number }) {
  return (
    <li className="border-t border-line py-3 first:border-t-0 first:pt-0">
      <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm">
        <span className="font-mono text-xs text-fg-faint tabular-nums">
          {String(index).padStart(2, "0")}
        </span>
        <FindingLevelTag level={level} />
        <span className="text-[15px] font-semibold tracking-tight">{title}</span>
      </p>
      <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">{body}</p>
      {evidence && (
        <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          {evidence}
        </p>
      )}
    </li>
  );
}

function EvidenceAnchor({
  href,
  children,
}: {
  href: string;
  children: React.ReactNode;
}) {
  return (
    <a
      href={href}
      className="inline-flex items-center gap-1 text-accent underline-offset-4 hover:underline"
    >
      {children}
      <ExternalLink className="size-3" aria-hidden />
    </a>
  );
}

/** One walk-checklist row: label + yes / no / unknown / count. */
function WalkCheck({
  label,
  value,
}: {
  label: string;
  value: boolean | number | null | undefined;
}) {
  const state =
    value === null || value === undefined
      ? "unknown"
      : typeof value === "number"
        ? "count"
        : value
          ? "yes"
          : "no";
  return (
    <li className="flex items-center justify-between gap-3 py-1.5 text-sm">
      <span className="text-fg-muted">{label}</span>
      <span className="flex items-center gap-1.5 text-xs font-medium tabular-nums">
        {state === "yes" && (
          <>
            <CheckCircle2 className="size-4 text-accent" aria-hidden />
            <span className="text-fg">Yes</span>
          </>
        )}
        {state === "no" && (
          <>
            {/* Neutral, not a failure (R-24): a negative walk fact is
                informative; red is reserved for actual failures. */}
            <XCircle className="size-4 text-fg-faint" aria-hidden />
            <span className="text-fg-muted">No</span>
          </>
        )}
        {state === "unknown" && (
          <>
            <Minus className="size-4 text-fg-faint" aria-hidden />
            <span className="text-fg-faint">Unknown</span>
          </>
        )}
        {state === "count" && (
          <span className="text-fg">{formatInt(value as number)}</span>
        )}
      </span>
    </li>
  );
}

/** Liquidity observation, rendered as a labelled checklist instead
 *  of a run-on sentence. */
function LiquidityObservationView({ obs }: { obs: LiquidityObservation }) {
  return (
    <div className="space-y-4 border-t border-line pt-4 first:border-t-0 first:pt-0">
      <p className="flex flex-wrap items-center gap-1 font-mono text-sm break-all">
        <span className="text-fg-faint">Pool&nbsp;</span>
        <a
          href={solscanAccountUrl(obs.pool)}
          target="_blank"
          rel="noreferrer"
          className="text-accent underline-offset-4 hover:underline"
        >
          {shortAddress(obs.pool, 8, 8)}
        </a>
        <CopyButton value={obs.pool} />
      </p>
      {obs.error ? (
        <p className="text-sm text-danger">
          We couldn&apos;t measure liquidity for this pool, so no
          figure is reported for it.
        </p>
      ) : (
        <>
          <div>
            <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
              Boundary liquidity
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-2 font-mono text-2xl text-fg tabular-nums">
              {formatBoundaryLiquidity(
                obs.boundary_liquidity_usd,
                obs.classification,
              )}
              <ClassificationBadge classification={obs.classification} />
            </p>
            {/* Terminal LIQ sub-line (fixes G11): T fully explained
                plus the rules version. It never says "not proven
                exact" under an EXACT measurement. */}
            <p className="mt-1 text-xs text-fg-faint">
              {obs.horizon_iso
                ? `T = ${formatUtc(obs.horizon_iso)} (creation+24h)`
                : "T unknown"}{" "}
              · Route C · rules{" "}
              {obs.classification_version ?? "Unknown"}
            </p>
          </div>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-fg-faint">Data quality</dt>
              <dd className="font-medium">{obs.data_quality ?? "Unknown"}</dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Horizon T</dt>
              <dd
                className="font-mono text-xs break-all"
                title={obs.horizon_iso ?? undefined}
              >
                {obs.horizon_iso ? formatUtcShort(obs.horizon_iso) : "Unknown"}
              </dd>
            </div>
          </dl>
          {obs.boundary_tx_hash && (
            <p className="flex flex-wrap items-center gap-1 text-xs text-fg-muted">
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
          )}
          <ul className="divide-y divide-line border-y border-line">
            <WalkCheck label="Walk complete" value={obs.walk_complete} />
            <WalkCheck
              label="Deposit detection verified"
              value={obs.deposit_detection_verified}
            />
            <WalkCheck
              label="Boundary verified on-chain-last"
              value={obs.boundary_verified_onchain_last}
            />
            <WalkCheck
              label="LP events in (boundary, T]"
              value={obs.lp_event_count}
            />
            <WalkCheck label="Unknown events" value={obs.unknown_event_count} />
            <li className="flex items-center justify-between gap-3 py-1.5 text-sm">
              <span className="text-fg-muted">Side gap</span>
              <span className="text-xs font-medium tabular-nums text-fg">
                {formatPct(obs.side_gap_pct)}
              </span>
            </li>
          </ul>
          {obs.classification_reasons.length > 0 && (
            <p className="text-xs leading-relaxed text-fg-muted">
              Classification reasons:{" "}
              {obs.classification_reasons
                .map(humanizeReasonCode)
                .join("; ")}
            </p>
          )}
          {obs.limitation && (
            <p className="text-xs leading-relaxed text-fg-muted">
              Limitation: {obs.limitation}
            </p>
          )}
          {/* Non-EXACT wording is classification-aware: the old
              line said "APPROXIMATE is never presented as EXACT"
              for every non-EXACT measurement, including
              UNAVAILABLE ones — where no figure is usable at all.
              APPROXIMATE reads as an estimate (≈); UNAVAILABLE
              reads as missing, never as a figure. */}
          {/* R-41: warn is reserved for PARTIAL / the cap marker.
              These classification notes are informational, so they
              read in muted text — an APPROXIMATE or UNAVAILABLE
              measurement is not a warning. */}
          {obs.classification === "UNAVAILABLE" ? (
            <p className="text-xs leading-relaxed text-fg-muted">
              No usable measurement — required evidence is missing or
              contradictory, so no figure is reported as a
              measurement.
            </p>
          ) : obs.classification === "APPROXIMATE" ? (
            <p className="text-xs leading-relaxed text-fg-muted">
              ≈ Approximate, not exact — a defensible estimate with
              a known limitation; see the reasons below.
            </p>
          ) : (
            obs.classification !== "EXACT" && (
              <p className="text-xs leading-relaxed text-fg-muted">
                This measurement is not presented as EXACT.
              </p>
            )
          )}
        </>
      )}
    </div>
  );
}

/**
 * The one visualisation: window retrieval coverage, drawn from the
 * engine's own market summary — trades retrieved against the fetch
 * cap, with the window's time range and the PARTIAL disclosure.
 * Terminal-style: muted grey fill, amber cap marker, verbatim D2
 * caption. There is no time series in the engine output (single
 * window, one pool), so no timeline is drawn and none is implied.
 */
function WindowCoverage({ m }: { m: MarketSummary }) {
  if (m.trade_count === null || m.pages_fetched === null) {
    return (
      <p className="text-sm text-fg-muted">
        Retrieval coverage is unknown for this window — no trade or
        page count was recorded for it.
      </p>
    );
  }
  const cap = m.pages_fetched * 100; // CoinGecko page size is 100 trades
  const pct = cap > 0 ? Math.min(100, (m.trade_count / cap) * 100) : 0;
  const capped = !m.volume_complete;
  return (
    <figure>
      <div
        className="relative h-3 w-full border border-line-strong bg-surface-2"
        role="img"
        aria-label={`${m.trade_count} trades retrieved of a ${cap}-trade fetch cap (${m.pages_fetched} pages of 100); volume is a lower bound, not the window total.`}
      >
        <div
          className="absolute inset-y-0 left-0 bg-fg-faint"
          style={{ width: `${pct}%` }}
        />
        {capped && (
          <div
            aria-hidden
            className="absolute top-[-3px] right-0 bottom-[-3px] w-0.5 bg-warn"
          />
        )}
      </div>
      <figcaption className="mt-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-xs text-fg-muted">
        <span>
          <span className="font-medium text-fg tabular-nums">
            {formatInt(m.trade_count)} trades retrieved
          </span>{" "}
          of a {formatInt(cap)}-trade fetch cap ({m.pages_fetched} pages
          × 100)
          {capped && (
            <>
              {" "}
              <span className="text-warn">▮ cap</span>
            </>
          )}
        </span>
        <span title={`${formatUtc(m.from_iso)} → ${formatUtc(m.to_iso)}`}>
          Window {formatUtcShort(m.from_iso)} → {formatUtcShort(m.to_iso)}
        </span>
      </figcaption>
      <p className="mt-1 text-xs leading-relaxed text-fg-muted">
        {capped ? (
          <>
            {formatInt(m.trade_count)} trades retrieved · page-capped ·
            volume is a lower bound.
          </>
        ) : (
          <>
            {formatInt(m.trade_count)} trades retrieved · window fully
            retrieved, no page cap reached. No per-trade timeline is
            available from this check, so none is shown.
          </>
        )}
      </p>
      {capped && (
        <p className="mt-0.5 text-xs font-medium text-fg">
          Coverage beyond the cap is unknown, not zero.
        </p>
      )}
    </figure>
  );
}

/** Display label for a pool program value from the engine. */
function programLabel(program: string | null): string {
  switch ((program ?? "").toLowerCase()) {
    case "pump.fun bonding curve":
      return "Pump.fun bonding curve";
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

/**
 * Visualisation 2 — pool composition strip: one segmented bar of
 * all discovered pools grouped by program, computed from the
 * engine's pool list (never hardcoded). The segment holding the
 * measurable pool is marked in amber; the rest are monochrome
 * graphite — the pending segment-colour mapping is NOT applied.
 * This shows at a glance where the token's pools live and how little
 * of it is measurable — the central honest fact of pool discovery.
 */
function PoolCompositionStrip({
  pools,
  discoveryComplete,
}: {
  pools: DiscoveredPool[];
  discoveryComplete: boolean;
}) {
  if (pools.length === 0) return null;
  const groups = new Map<string, { count: number; measurable: boolean }>();
  for (const p of pools) {
    const key = p.program ?? "Unknown program";
    const g = groups.get(key) ?? { count: 0, measurable: false };
    g.count++;
    if (p.measurable_candidate) g.measurable = true;
    groups.set(key, g);
  }
  const segments = [...groups.entries()]
    .map(([program, g]) => ({ program, ...g }))
    .sort((a, b) => b.count - a.count);
  const measurableCount = pools.filter((p) => p.measurable_candidate).length;
  return (
    <figure>
      <div
        className="flex h-3.5 w-full overflow-hidden border border-line-strong bg-surface-2"
        role="img"
        aria-label={`Pool composition: ${segments
          .map((s) => `${s.count} ${programLabel(s.program)}`)
          .join(", ")} — ${pools.length} pools total.`}
      >
        {segments.map((s) => (
          <div
            key={s.program}
            className={cn(
              "h-full",
              s.measurable ? "bg-accent" : "bg-line-strong",
            )}
            style={{ width: `${(s.count / pools.length) * 100}%` }}
          />
        ))}
      </div>
      <figcaption className="mt-2.5">
        <table className="w-full text-xs">
          <tbody>
            {segments.map((s) => (
              <tr
                key={s.program}
                className={cn(
                  "border-b border-line last:border-b-0",
                  s.measurable && "text-accent",
                )}
              >
                <td className="py-1 pr-2">
                  <span className="flex items-center gap-1.5">
                    <span
                      aria-hidden
                      className={cn(
                        "size-2 shrink-0",
                        s.measurable ? "bg-accent" : "bg-line-strong",
                      )}
                    />
                    <span className={cn(s.measurable && "font-medium")}>
                      {programLabel(s.program)}
                      {s.measurable ? " (measurable)" : ""}
                    </span>
                  </span>
                </td>
                <td className="py-1 pr-2 text-right font-medium text-fg tabular-nums">
                  {s.count}
                </td>
                <td className="py-1 text-right text-fg-muted tabular-nums">
                  {formatShare(s.count, pools.length)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
          {pools.length} pools by program. Only {measurableCount}{" "}
          {measurableCount === 1 ? "is" : "are"} measurable under the
          current scope — marked in amber. The rest were identified,
          not measured.
          {discoveryComplete ? " Discovery complete." : ""}
        </p>
      </figcaption>
    </figure>
  );
}

/**
 * Report header — the overview line plus the verdict as a status line.
 * One ruled sentence (identity · boundary liquidity · volume · trades ·
 * pools), then the engine verdict verbatim with its reason in plain
 * text. No banner, no tinted card, no KPI strip, no metric tiles: a
 * figure without its qualifier and as-of is a bug, and a banner would
 * give a non-verdict the visual weight of a verdict.
 */
export function ReportHeader({ investigation }: { investigation: Investigation }) {
  const report: CheckReport | null = investigation.report;
  if (!report) return null;

  const identity = report.identity;
  const pools = identity.pools ?? [];
  const measurable = pools.filter((p) => p.measurable_candidate);
  const generatedAt = report.generated_at_utc;
  const market = report.market[0] ?? null;
  const liquidity = report.liquidity_observations[0] ?? null;

  const overviewParts: React.ReactNode[] = [
    <>
      Identity{" "}
      <strong className="font-semibold text-fg">
        {identity.confidence ?? "Unknown"}
      </strong>
    </>,
    liquidity?.boundary_liquidity_usd != null ? (
      <>
        Boundary liquidity{" "}
        <strong className="font-semibold text-fg tabular-nums">
          {formatBoundaryLiquidity(
            liquidity.boundary_liquidity_usd,
            liquidity.classification,
          )}
        </strong>{" "}
        {liquidity.classification === "UNAVAILABLE"
          ? "no usable measurement at T"
          : `${liquidity.classification ?? "unclassified"} at T`}
      </>
    ) : (
      <>
        Boundary liquidity{" "}
        <strong className="font-semibold text-fg">Unknown</strong>
      </>
    ),
    market?.volume_usd != null ? (
      <>
        24h volume{" "}
        <strong className="font-semibold text-fg tabular-nums">
          {formatUsd(market.volume_usd)}
        </strong>
        {market.volume_complete ? "" : " PARTIAL, lower bound"}
      </>
    ) : (
      <>
        24h volume{" "}
        <strong className="font-semibold text-fg">Unknown</strong>
      </>
    ),
    market?.trade_count != null ? (
      <>
        <strong className="font-semibold text-fg tabular-nums">
          {formatInt(market.trade_count)}
        </strong>{" "}
        trades{market.volume_complete ? "" : ", page-capped"}
      </>
    ) : (
      <>
        trades{" "}
        <strong className="font-semibold text-fg">Unknown</strong>
      </>
    ),
    <>
      <strong className="font-semibold text-fg tabular-nums">
        {formatInt(pools.length)}
      </strong>{" "}
      pools, {measurable.length} measurable
    </>,
  ];

  return (
    <div>
      <p className="border-b border-line pb-3 text-[15px] leading-relaxed text-fg-muted">
        <span className="font-mono text-label tracking-widest text-fg-faint uppercase">
          Overview ·{" "}
        </span>
        {overviewParts.map((part, i) => (
          <Fragment key={i}>
            {i > 0 ? <span aria-hidden> · </span> : null}
            {/* Each fact is one non-breaking segment, so wrapping
                happens at fact boundaries only (R-15). */}
            <span className="whitespace-nowrap">{part}</span>
          </Fragment>
        ))}
      </p>
      <div className="py-3">
        <p className="text-lg leading-snug">
          <span className="font-mono text-label tracking-widest text-fg-faint uppercase">
            Verdict —{" "}
          </span>
          <span className="font-semibold text-fg">{report.verdict}</span>
        </p>
        <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">
          <span className="font-mono text-label tracking-widest text-fg-faint uppercase">
            Reason —{" "}
          </span>
          {report.verdict_reason}
        </p>
        <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
          Generated {formatGeneratedAt(generatedAt)} — the figures below
          are as of that check, not live.
        </p>
      </div>
    </div>
  );
}

/** One market window, rendered from the engine's market summary. */
function MarketSummaryView({
  m,
  pools,
  generatedAt,
}: {
  m: MarketSummary;
  pools: DiscoveredPool[];
  generatedAt: string;
}) {
  const pool = pools.find((p) => p.address === m.pool) ?? null;
  const asOf = m.current_as_of ?? generatedAt;
  return (
    <div className="space-y-4">
      <dl>
        <Rowline label="Pool">
          <span className="font-mono text-xs break-all">
            <a
              href={solscanAccountUrl(m.pool)}
              target="_blank"
              rel="noreferrer"
              className="text-accent underline-offset-4 hover:underline"
            >
              {shortAddress(m.pool, 8, 8)}
            </a>
          </span>{" "}
          <CopyButton value={m.pool} />
        </Rowline>
        <Rowline label="Venue">
          {pool ? (
            <>
              {programLabel(pool.program)}
              {pool.quote_is_wsol ? " · SOL-quote" : ""}
            </>
          ) : (
            "Unknown"
          )}
        </Rowline>
        <Rowline label="Pool created">
          {pool?.pool_created_at ? (
            <span title={formatUtc(pool.pool_created_at)}>
              {formatUtcShort(pool.pool_created_at)}
            </span>
          ) : (
            "Unknown"
          )}
        </Rowline>
        <Rowline label="Window">
          <span title={`${formatUtc(m.from_iso)} → ${formatUtc(m.to_iso)}`}>
            {formatUtcShort(m.from_iso)} → {formatUtcShort(m.to_iso)}
          </span>
        </Rowline>
        <Rowline label="T (boundary)">
          <span title={formatUtc(m.to_iso)}>{formatUtcShort(m.to_iso)}</span>
        </Rowline>
        <Rowline label="Trades">
          {m.trade_count === null ? (
            "Unknown"
          ) : (
            <>
              {formatInt(m.trade_count)}{" "}
              {m.volume_complete ? (
                <Badge variant="outline">Complete</Badge>
              ) : (
                <Badge variant="warn">PARTIAL</Badge>
              )}
            </>
          )}
        </Rowline>
        <Rowline label="Volume USD">
          {m.volume_usd === null ? (
            "Unknown"
          ) : (
            <>
              {formatUsd(m.volume_usd)}{" "}
              {!m.volume_complete && (
                <Badge variant="warn">PARTIAL</Badge>
              )}
            </>
          )}
        </Rowline>
        {!m.volume_complete && m.trade_count !== null && (
          <Rowline label="Volume note">
            <span className="text-fg-muted">
              lower bound — page cap reached
            </span>
          </Rowline>
        )}
        <Rowline label="Current price">
          {m.current_price_usd === null ? (
            <>
              Unknown <Badge variant="muted">UNKNOWN</Badge>
            </>
          ) : (
            <>
              {formatPriceUsd(m.current_price_usd)}{" "}
              <Badge variant="outline">CURRENT</Badge>
            </>
          )}
        </Rowline>
        <Rowline label="Current FDV">
          {m.current_fdv_usd === null ? (
            <>
              Unknown <Badge variant="muted">UNKNOWN</Badge>
            </>
          ) : (
            <>
              {formatUsd(m.current_fdv_usd)}{" "}
              <Badge variant="outline">CURRENT</Badge>
            </>
          )}
        </Rowline>
      </dl>
      <p className="text-xs leading-relaxed text-fg-faint">
        Current price / FDV are the engine&apos;s CURRENT figures as of{" "}
        {formatGeneratedAt(asOf)} — pool state at check time, never used
        as history.
      </p>
      <WindowCoverage m={m} />
      {m.error ? (
        <p className="text-sm text-danger">
          Market data for this pool couldn&apos;t be retrieved, so no
          volume or trade count is shown for it.
        </p>
      ) : (
        <>
          {/* Rowlines, not a grid: the old 3-cell grid left its third
              cell empty (R-22). */}
          <dl>
            <Rowline label="Pages fetched">
              {m.pages_fetched === null
                ? "Unknown"
                : formatInt(m.pages_fetched)}
            </Rowline>
            <Rowline label="Data quality">
              {m.volume_data_quality ?? "Unknown"}
            </Rowline>
            {m.current_reserve_in_usd !== null && (
              <Rowline label="Current reserve (USD)">
                {formatUsd(m.current_reserve_in_usd)}
              </Rowline>
            )}
          </dl>
          {m.current_reserve_in_usd !== null && (
            /* Quiet full-width footnote below the rows (R-22): the
               dense amber paragraph inside the grid is gone; warn
               survives only on the word "Unreliable". */
            <p className="text-xs leading-relaxed text-fg-muted">
              <span className="text-warn">Unreliable</span> on long-tail
              pools —{" "}
              {(() => {
                const w =
                  m.reserve_warning ??
                  "Unreliable on long-tail pools; shown for completeness only and never used as historical liquidity.";
                return w.replace(/^Unreliable on long-tail pools[;:]?\s*/i, "");
              })()}
            </p>
          )}
        </>
      )}
      {/* Price history renders the engine's own OHLCV status verbatim
          — never the hardcoded "not available" line (fixes G13). */}
      {m.ohlcv_status && (
        <p className="text-xs leading-relaxed text-fg-muted">
          Price history: {m.ohlcv_status}
        </p>
      )}
    </div>
  );
}

/**
 * Screen B — the token investigation report, rendered from the
 * engine's structured JSON report in the Terminal shape: DES
 * full-width lead (identity + findings), MKT + LIQ side by side,
 * pools, unknowns, EVID full-width appendix. Findings are
 * synthesised from the engine report by the existing logic — the
 * frontend never re-derives them and never invents a figure.
 * Sections are separated by hairlines, not boxes; nothing is added,
 * smoothed, or scored. (The overview line + verdict status line live
 * in ReportHeader, rendered full-width above this report by the
 * investigation page.)
 */
export function ReportView({ investigation }: { investigation: Investigation }) {
  const report: CheckReport | null = investigation.report;
  if (!report) {
    return (
      <p className="py-6 text-sm text-fg-muted">
        This investigation has no stored report to render.
      </p>
    );
  }

  const identity = report.identity;
  const pools = identity.pools ?? [];
  const measurable = pools.filter((p) => p.measurable_candidate);
  const generatedAt = report.generated_at_utc;

  /* Findings, synthesised from the engine report (existing logic,
     unchanged in substance): identity, pool set, then one row per
     liquidity observation. */
  const findings: Finding[] = [];
  if (identity.confidence === "UNRESOLVED") {
    findings.push({
      level: "UNKNOWN",
      title: "Token identity",
      body: "The mint could not be resolved to a single token with attested pools. No downstream conclusion is possible.",
      evidence: (
        <EvidenceAnchor href={solscanAccountUrl(report.mint)}>
          Mint on Solscan
        </EvidenceAnchor>
      ),
    });
  } else {
    findings.push({
      level: "VERIFIED",
      title: "Token identity (mint)",
      body: `The mint address is the token's identity, with ${pools.filter((p) => p.is_base_side).length} base-side pool(s) returned by CoinGecko. Name/symbol matching is not identity proof; no creation signature was available, so confidence is at most MEDIUM.`,
      evidence: (
        <>
          <EvidenceAnchor href={solscanAccountUrl(report.mint)}>
            Mint on Solscan
          </EvidenceAnchor>
          <a
            href="#des"
            className="text-accent underline-offset-4 hover:underline"
          >
            Identity details ↓
          </a>
        </>
      ),
    });
  }
  if (pools.length > 0) {
    findings.push({
      level: "OBSERVED",
      title: "Pool set",
      body: `${pools.length} pool(s) discovered, of which ${measurable.length} are measurable candidates. The search covers the sources Tailproof can reach; an incomplete search is not proof no other pools exist.`,
      evidence: (
        <a
          href="#pools"
          className="text-accent underline-offset-4 hover:underline"
        >
          Pool list ↓
        </a>
      ),
    });
  }
  for (const obs of report.liquidity_observations) {
    if (obs.error) {
      findings.push({
        level: "UNKNOWN",
        title: `Liquidity — ${shortAddress(obs.pool, 8, 6)}`,
        body: "We couldn't measure liquidity for this pool, so no figure is reported for it.",
        evidence: (
          <a
            href="#liq"
            className="text-accent underline-offset-4 hover:underline"
          >
            Liquidity details ↓
          </a>
        ),
      });
    } else if (obs.classification === "EXACT") {
      findings.push({
        level: "VERIFIED",
        title: `Boundary liquidity — ${shortAddress(obs.pool, 8, 6)}`,
        body: `${formatUsd(obs.boundary_liquidity_usd)} at the boundary transaction ${shortAddress(obs.boundary_tx_hash ?? "", 8, 8)}, classified EXACT under rules ${obs.classification_version ?? "unknown"}. The boundary balance is the liquidity seconds before T as verified by the intervening walk; it is a measurement, not a safety claim.`,
        evidence: (
          <>
            {obs.boundary_tx_hash && (
              <>
                <EvidenceAnchor href={solscanTxUrl(obs.boundary_tx_hash)}>
                  Boundary tx {shortAddress(obs.boundary_tx_hash, 8, 8)}
                </EvidenceAnchor>
                <CopyButton value={obs.boundary_tx_hash} />
              </>
            )}
            <a
              href="#evid"
              className="text-accent underline-offset-4 hover:underline"
            >
              Evidence files ↓
            </a>
          </>
        ),
      });
    } else {
      // The figure is qualified by its classification: an
      // APPROXIMATE figure carries ≈ (an estimate, never exact);
      // an UNAVAILABLE measurement has no usable figure at all —
      // the engine still computes a number, but reporting it here
      // would present it as a measurement.
      const body =
        obs.classification === "UNAVAILABLE"
          ? `No usable liquidity figure for this pool, classified UNAVAILABLE under rules ${obs.classification_version ?? "unknown"} — required evidence is missing or contradictory, so no measurement is reported. A non-EXACT measurement cannot support a conclusion beyond insufficient evidence.`
          : `${obs.classification === "APPROXIMATE" ? "≈" : ""}${formatUsd(obs.boundary_liquidity_usd)} at ${shortAddress(obs.boundary_tx_hash ?? "", 8, 8) || "no boundary trade"}, classified ${obs.classification ?? "UNCLASSIFIED"}. ${obs.classification === "APPROXIMATE" ? "An approximate figure is an estimate, not an exact measurement. " : ""}A non-EXACT measurement cannot support a conclusion beyond insufficient evidence.`;
      findings.push({
        level: "OBSERVED",
        title: `Boundary liquidity — ${shortAddress(obs.pool, 8, 6)}`,
        body,
        evidence: (
          <>
            {obs.boundary_tx_hash && (
              <>
                <EvidenceAnchor href={solscanTxUrl(obs.boundary_tx_hash)}>
                  Boundary tx {shortAddress(obs.boundary_tx_hash, 8, 8)}
                </EvidenceAnchor>
                <CopyButton value={obs.boundary_tx_hash} />
              </>
            )}
            <a
              href="#evid"
              className="text-accent underline-offset-4 hover:underline"
            >
              Evidence files ↓
            </a>
          </>
        ),
      });
    }
  }

  return (
    <div className="space-y-12 sm:space-y-14">
      {/* DES — identity + findings, full-width lead. */}
      <Section id="des" code="DES" title="Identity + findings">
        <dl>
          <Rowline label="Token">
            {identity.name ?? "Unknown token"}
            {identity.symbol ? ` / ${identity.symbol}` : ""}
          </Rowline>
          <Rowline label="Mint" stack>
            <span className="flex flex-wrap items-center gap-1">
              <a
                href={solscanAccountUrl(report.mint)}
                target="_blank"
                rel="noreferrer"
                className="font-mono text-xs text-accent underline-offset-4 hover:underline"
              >
                {report.mint}
              </a>
              <CopyButton value={report.mint} />
            </span>
          </Rowline>
          <Rowline label="Confidence">
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <ConfidenceBadge confidence={identity.confidence} />
              {identity.confidence === "MEDIUM" && (
                <span className="text-xs text-fg-faint">
                  resolver-only record; max MEDIUM
                </span>
              )}
            </span>
          </Rowline>
          <Rowline label="LaunchLab lineage">Unknown</Rowline>
          <Rowline label="Decimals">
            {identity.decimals ?? "Unknown"}
          </Rowline>
          <Rowline label="Pools discovered">
            {pools.length} ({measurable.length} measurable)
          </Rowline>
          <Rowline label="Discovery">
            {identity.pools_complete
              ? "Complete"
              : "May be incomplete — the discovery hit a provider limit"}
          </Rowline>
        </dl>
        {identity.confidence === "MEDIUM" && (
          <p className="mt-3 text-sm leading-relaxed text-fg-muted">
            Confidence is MEDIUM because no creation signature was
            available — a resolver-only record caps at MEDIUM.
          </p>
        )}
        <p className="mt-3 text-xs leading-relaxed text-fg-faint">
          A matching name/symbol is not proof of identity. The
          token&apos;s identity is its mint address; nothing here
          declares the token original or authentic.
        </p>
        {isPlainLanguageSummary(report) && (
          <p className="mt-3 text-sm">
            <a
              href={jupiterTokenUrl(report.mint)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-accent underline-offset-4 hover:underline"
            >
              View on Jupiter (link-out, not a swap)
              <ExternalLink className="size-3.5" aria-hidden />
            </a>
          </p>
        )}
        <h3 className="mt-6 mb-1 text-sm font-semibold tracking-tight text-fg">
          Findings{" "}
          <span className="font-normal text-fg-faint">
            — numbered, evidence inline
          </span>
        </h3>
        <ol>
          {findings.map((f, i) => (
            <FindingRow key={`${f.title}-${i}`} index={i + 1} {...f} />
          ))}
        </ol>
        <p className="mt-3 text-xs leading-relaxed text-fg-faint">
          Each finding is labelled VERIFIED, OBSERVED, INFERRED or
          UNKNOWN, and links to its evidence in the EVID section
          below — the link is the finding&apos;s row, not a separate
          tab-hunt.
        </p>
      </Section>

      {/* MKT + LIQ side by side; stacked in fixed order below xl
          (R-18: ~340px columns at lg wrapped long UTC timestamps). */}
      <div className="grid gap-12 xl:grid-cols-2">
        <Section
          id="mkt"
          code="MKT"
          title="Market window"
          meta={`Market · ${report.market.length} window${report.market.length === 1 ? "" : "s"}`}
        >
          {report.market.length === 0 ? (
            <p className="text-sm text-fg-muted">
              No market summary was produced for this check.
            </p>
          ) : (
            <div className="space-y-8">
              {report.market.map((m) => (
                <MarketSummaryView
                  key={m.pool}
                  m={m}
                  pools={pools}
                  generatedAt={generatedAt}
                />
              ))}
            </div>
          )}
        </Section>

        <Section
          id="liq"
          code="LIQ"
          title="Boundary liquidity"
          meta={`Liquidity · ${report.liquidity_observations.length} pool${report.liquidity_observations.length === 1 ? "" : "s"}`}
        >
          {report.liquidity_observations.length === 0 ? (
            <p className="text-sm text-fg-muted">
              No liquidity measurement was performed in this check.
            </p>
          ) : (
            <div className="space-y-6">
              {report.liquidity_observations.map((obs) => (
                <LiquidityObservationView key={obs.pool} obs={obs} />
              ))}
            </div>
          )}
        </Section>
      </div>

      {/* Pools. */}
      <Section
        id="pools"
        code="POOL"
        title={`Pools (${pools.length})`}
        meta={`${pools.length} pools`}
      >
        {pools.length === 0 ? (
          <p className="text-sm text-fg-muted">
            No pools were returned for this mint. That is the
            provider&apos;s answer for this query, not proof no pools
            exist.
          </p>
        ) : (
          <div className="space-y-6">
            <PoolCompositionStrip
              pools={pools}
              discoveryComplete={identity.pools_complete}
            />
            {!identity.pools_complete && (
              <p className="text-sm text-warn">
                Pool list may be incomplete — the discovery hit a provider
                limit.
              </p>
            )}
            <p className="text-xs leading-relaxed text-fg-faint">
              Measurable pool selected as the earliest-created measurable
              candidate; no pool override offered in this milestone.
            </p>
            <ul className="divide-y divide-line border-y border-line">
              {pools.map((p) =>
                p.measurable_candidate ? (
                  <li
                    key={p.address}
                    className="space-y-2 bg-surface-2 px-3 py-4"
                  >
                    <p className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-semibold tracking-tight">
                        {p.name ?? "Unnamed pool"}
                      </span>
                      <Badge variant="accent">Measurable</Badge>
                    </p>
                    <p className="flex flex-wrap items-center gap-1 font-mono text-xs break-all">
                      <a
                        href={solscanAccountUrl(p.address)}
                        target="_blank"
                        rel="noreferrer"
                        className="text-accent underline-offset-4 hover:underline"
                      >
                        {p.address}
                      </a>
                      <CopyButton value={p.address} />
                    </p>
                    <dl className="grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
                      <div>
                        <dt className="text-fg-faint">Program</dt>
                        <dd className="text-fg-muted">
                          {programLabel(p.program)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-fg-faint">Created</dt>
                        <dd
                          className="text-fg-muted"
                          title={
                            p.pool_created_at
                              ? formatUtc(p.pool_created_at)
                              : undefined
                          }
                        >
                          {p.pool_created_at
                            ? formatUtcShort(p.pool_created_at)
                            : "Unknown"}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-fg-faint">Side</dt>
                        <dd className="text-fg-muted">
                          {p.is_base_side ? "Base-side" : "Quote-side"}
                          {p.quote_is_wsol ? " · SOL quote" : ""}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-fg-faint">Current FDV</dt>
                        <dd className="text-fg-muted tabular-nums">
                          {formatUsdCompact(p.fdv_usd)}{" "}
                          <span className="text-fg-faint">(CURRENT)</span>
                        </dd>
                      </div>
                    </dl>
                    {(() => {
                      const obs = report.liquidity_observations.find(
                        (o) => o.pool === p.address,
                      );
                      return obs && !obs.error ? (
                        <p className="font-mono text-xs text-fg-muted tabular-nums">
                          Boundary liquidity{" "}
                          <span className="text-fg">
                            {formatBoundaryLiquidity(
                              obs.boundary_liquidity_usd,
                              obs.classification,
                            )}
                          </span>{" "}
                          <ClassificationBadge
                            classification={obs.classification}
                          />{" "}
                          at T
                        </p>
                      ) : null;
                    })()}
                  </li>
                ) : (
                  <li key={p.address} className="py-3">
                    <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="text-sm font-semibold tracking-tight">
                        {p.name ?? "Unnamed pool"}
                      </span>
                      <Badge variant="muted">Not measured</Badge>
                      <a
                        href={solscanAccountUrl(p.address)}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-xs text-accent underline-offset-4 hover:underline"
                      >
                        {shortAddress(p.address, 8, 8)}
                      </a>
                      <CopyButton value={p.address} />
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-fg-faint">
                      {programLabel(p.program)}
                      {p.is_base_side ? " · Base-side" : " · Quote-side"}
                      {p.quote_is_wsol ? " · SOL quote" : ""}
                      {p.pool_created_at ? (
                        <span title={formatUtc(p.pool_created_at)}>
                          {" · Created "}
                          {formatUtcShort(p.pool_created_at)}
                        </span>
                      ) : (
                        " · Created Unknown"
                      )}
                      {p.not_measured_reason
                        ? ` — ${p.not_measured_reason}`
                        : ""}
                    </p>
                  </li>
                ),
              )}
            </ul>
          </div>
        )}
      </Section>

      {/* Unknowns and limitations. */}
      <Section title="Unknowns and limitations">
        <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-muted">
          <li>
            LaunchLab lineage is UNKNOWN
            {identity.launchpad_note
              ? `: ${identity.launchpad_note}`
              : ". No destination pool is asserted or ruled out."}
          </li>
          <li>
            The pool list covers the sources Tailproof can reach:
            an incomplete search is not proof no other pools exist,
            and pools outside the measured scope were identified but
            not measured.
          </li>
          <li>
            Current reserve (USD) is unreliable on long-tail pools and
            is never used as historical liquidity; historical liquidity
            must not be inferred from trading volume.
          </li>
          <li>{report.verdict_rule}</li>
          <li>
            No signal is validated. This report contains no numeric
            score, no Signal A outcome, and no risk tier.
          </li>
          {report.errors.map((e, i) => (
            <li key={i} className="text-danger">
              {/* Error entries are plain-language kinds from the
                  engine (audit §3); the pool-discovery kind gets
                  its fuller sentence, the rest render as-is. */}
              {e === "Pool discovery failed"
                ? "Pool discovery failed for this check: the pool list may be incomplete, and no pool was measured from it."
                : e}
            </li>
          ))}
        </ul>
      </Section>

      {/* Evidence — the full-width appendix. */}
      <Section
        id="evid"
        code="EVID"
        title="Evidence"
        meta={`Evidence · ${report.evidence_entries.length} file${report.evidence_entries.length === 1 ? "" : "s"}`}
      >
        <EvidenceExplorer
          observations={report.liquidity_observations}
          entries={report.evidence_entries}
          mint={report.mint}
        />
      </Section>

    </div>
  );
}
