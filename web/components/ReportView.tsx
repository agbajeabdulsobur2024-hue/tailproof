import {
  AlertTriangle,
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
import { INSUFFICIENT_EVIDENCE, isPlainLanguageSummary } from "@/lib/types";
import {
  formatGeneratedAt,
  formatInt,
  formatPct,
  formatPriceUsd,
  formatUsd,
  formatUsdCompact,
  formatUtc,
  jupiterTokenUrl,
  shortAddress,
  solscanAccountUrl,
  solscanTxUrl,
} from "@/lib/format";
import { cn } from "@/lib/utils";

function ClassificationBadge({
  classification,
}: {
  classification: string | null;
}) {
  if (classification === "EXACT")
    return <Badge variant="accent">EXACT</Badge>;
  if (classification === "APPROXIMATE")
    return <Badge variant="warn">APPROXIMATE</Badge>;
  if (classification === "UNAVAILABLE")
    return <Badge variant="danger">UNAVAILABLE</Badge>;
  return <Badge variant="muted">{classification ?? "Unclassified"}</Badge>;
}

function ConfidenceBadge({ confidence }: { confidence: string | null }) {
  if (confidence === "HIGH") return <Badge variant="accent">HIGH</Badge>;
  if (confidence === "MEDIUM") return <Badge variant="warn">MEDIUM</Badge>;
  if (confidence === "LOW") return <Badge variant="warn">LOW</Badge>;
  if (confidence === "UNRESOLVED")
    return <Badge variant="danger">UNRESOLVED</Badge>;
  return <Badge variant="muted">{confidence ?? "Unknown"}</Badge>;
}

/** Section label: small caps, hairline above — sections are separated
 *  by hairlines, not boxes. */
function SectionLabel({
  id,
  children,
}: {
  id: string;
  children: React.ReactNode;
}) {
  return (
    <h2
      id={id}
      className="scroll-mt-24 text-xs font-semibold uppercase tracking-widest text-fg-faint"
    >
      {children}
    </h2>
  );
}

function Section({
  id,
  label,
  children,
}: {
  id: string;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={label} className="space-y-4 border-t border-line pt-6">
      <SectionLabel id={id}>{label}</SectionLabel>
      {children}
    </section>
  );
}

/** One finding row: classification badge + title + body + inline
 *  evidence links, so no finding needs a tab-hunt to be understood. */
function FindingRow({
  level,
  title,
  body,
  evidence,
}: {
  level: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";
  title: string;
  body: string;
  evidence?: React.ReactNode;
}) {
  const variant =
    level === "VERIFIED"
      ? "accent"
      : level === "OBSERVED"
        ? "info"
        : level === "UNKNOWN"
          ? "danger"
          : "warn";
  return (
    <li className="border-t border-line py-3 first:border-t-0 first:pt-0">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant={variant}>{level}</Badge>
        <span className="font-medium">{title}</span>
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
            <XCircle className="size-4 text-danger" aria-hidden />
            <span className="text-fg">No</span>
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
      <p className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-sm break-all">
          Pool {shortAddress(obs.pool, 8, 8)}
        </span>
        <ClassificationBadge classification={obs.classification} />
      </p>
      {obs.error ? (
        <p className="text-sm text-danger">
          We couldn&apos;t measure liquidity for this pool, so no
          figure is reported for it.
        </p>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-fg-faint">Boundary liquidity</dt>
              <dd className="font-medium tabular-nums">
                {formatUsd(obs.boundary_liquidity_usd)}
              </dd>
              <dd className="text-xs text-fg-faint">
                Seconds before T — not proven exact L(T)
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Data quality</dt>
              <dd className="font-medium">{obs.data_quality ?? "Unknown"}</dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Rules version</dt>
              <dd className="font-medium">
                {obs.classification_version ?? "Unknown"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Horizon T</dt>
              <dd className="font-mono text-xs break-all">
                {obs.horizon_iso ? formatUtc(obs.horizon_iso) : "Unknown"}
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
              {obs.classification_reasons.join("; ")}
            </p>
          )}
          {obs.limitation && (
            <p className="text-xs leading-relaxed text-fg-muted">
              Limitation: {obs.limitation}
            </p>
          )}
          {obs.classification !== "EXACT" && (
            <p className="text-xs text-warn">
              This measurement is not presented as EXACT. APPROXIMATE is
              never presented as EXACT.
            </p>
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
 * There is no time series in the engine output (single window, one
 * pool), so no timeline is drawn and none is implied.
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
  return (
    <figure>
      <div
        className="h-2 w-full overflow-hidden rounded-full bg-surface-3"
        role="img"
        aria-label={`${m.trade_count} trades retrieved of a ${cap}-trade fetch cap (${m.pages_fetched} pages of 100); volume is a lower bound, not the window total.`}
      >
        <div
          className="h-full rounded-full bg-accent"
          style={{ width: `${pct}%` }}
        />
      </div>
      <figcaption className="mt-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-xs text-fg-muted">
        <span>
          <span className="font-medium text-fg tabular-nums">
            {formatInt(m.trade_count)} trades retrieved
          </span>{" "}
          of a {formatInt(cap)}-trade fetch cap ({m.pages_fetched} pages
          × 100)
        </span>
        <span>
          Window {formatUtc(m.from_iso)} → {formatUtc(m.to_iso)}
        </span>
      </figcaption>
      <p className="mt-1 text-xs leading-relaxed text-fg-faint">
        The fetch stopped at the page cap, so the window may contain
        more trades — volume is a lower bound, never the window total.
        No per-trade timeline is available from this check, so none is
        shown.
      </p>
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
 * measurable pool is marked in lime; the rest are graphite. This
 * shows at a glance where the token's pools live and how little of
 * it is measurable — the central honest fact of pool discovery.
 */
function PoolCompositionStrip({ pools }: { pools: DiscoveredPool[] }) {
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
  return (
    <figure>
      <div
        className="flex h-2.5 w-full overflow-hidden rounded-full bg-surface-3"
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
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted">
          {segments.map((s) => (
            <li key={s.program} className="flex items-center gap-1.5">
              <span
                aria-hidden
                className={cn(
                  "size-2 shrink-0 rounded-full",
                  s.measurable ? "bg-accent" : "bg-line-strong",
                )}
              />
              <span>
                {programLabel(s.program)} —{" "}
                <span className="tabular-nums text-fg">{s.count}</span>
                {s.measurable ? " (measurable)" : ""}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
          {pools.length} pools by program. Only{" "}
          {pools.filter((p) => p.measurable_candidate).length} is
          measurable under the current scope — marked in lime. The rest were
          identified, not measured.
        </p>
      </figcaption>
    </figure>
  );
}

function Kpi({
  label,
  value,
  sub,
  badge,
}: {
  label: string;
  value: string;
  sub?: string;
  badge?: React.ReactNode;
}) {
  return (
    <div className="min-w-0 py-1">
      <dt className="text-xs font-medium uppercase tracking-widest text-fg-faint">
        {label}
      </dt>
      <dd className="mt-1.5 flex flex-wrap items-center gap-2 text-2xl font-semibold tracking-tight tabular-nums">
        <span className="break-words">{value}</span>
        {badge}
      </dd>
      {sub && <dd className="mt-1 text-xs leading-relaxed text-fg-faint">{sub}</dd>}
    </div>
  );
}

/**
 * Screen B header — verdict + freshness (sticky on desktop) and the
 * five-figure KPI strip. Rendered full-width above the report /
 * assistant grid: the spec's five-column strip cannot fit inside
 * the narrow report column beside the 380px assistant panel, so
 * the header spans the content width and the narrative below it
 * sits in the grid. KPI figures are text-2xl (not the spec's
 * text-4xl/5xl): the longest figure, $131,859.82, needs ~290px at
 * text-4xl against ~170px per column at five across — the spec's
 * own type scale and its five-column strip are geometrically
 * incompatible, so the figures stay the largest numerals on the
 * page after the H1 without wrapping mid-number.
 */
export function ReportHeader({ investigation }: { investigation: Investigation }) {
  const report: CheckReport | null = investigation.report;
  if (!report) return null;

  const identity = report.identity;
  const pools = identity.pools ?? [];
  const measurable = pools.filter((p) => p.measurable_candidate);
  const insufficient = report.verdict === INSUFFICIENT_EVIDENCE;
  const generatedAt = report.generated_at_utc;
  const market = report.market[0] ?? null;
  const liquidity = report.liquidity_observations[0] ?? null;

  return (
    <div className="space-y-8">
      {/* Verdict + freshness banner — sticky on desktop. */}
      <div className="lg:sticky lg:top-0 lg:z-20 lg:-mx-2 lg:bg-ink/95 lg:px-2 lg:py-3 lg:backdrop-blur">
        <div
          className={cn(
            "rounded-lg border p-4",
            insufficient
              ? "border-warn/40 bg-warn/10"
              : "border-accent/40 bg-accent/10",
          )}
          role="status"
        >
          <p className="flex items-start gap-2 text-base font-semibold">
            {insufficient ? (
              <AlertTriangle className="mt-0.5 size-5 shrink-0 text-warn" aria-hidden />
            ) : (
              <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-accent" aria-hidden />
            )}
            <span>{report.verdict}</span>
          </p>
          <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">
            {report.verdict_reason}
          </p>
          <p className="mt-2 text-xs leading-relaxed text-fg-faint">
            Generated {formatGeneratedAt(generatedAt)} — the figures below
            are as of that check, not live. Market data current as of{" "}
            {formatGeneratedAt(generatedAt)}
            {liquidity?.horizon_iso
              ? `; boundary liquidity measured at T = ${formatUtc(liquidity.horizon_iso)}`
              : ""}
            . No numeric score, no Signal A outcome, no risk tier: no
            signal is validated.
          </p>
        </div>
      </div>

      {/* Key figures — five large tabular figures, no boxes. */}
      <dl
        aria-label="Key figures"
        className="grid grid-cols-2 gap-x-6 gap-y-6 md:grid-cols-3 lg:grid-cols-5"
      >
        <Kpi
          label="Current price"
          value={formatPriceUsd(market?.current_price_usd ?? null)}
          sub="Pool state at check time, never history."
          badge={<Badge variant="outline">CURRENT</Badge>}
        />
        <Kpi
          label="24h volume"
          value={formatUsd(market?.volume_usd ?? null)}
          sub={
            market && market.trade_count !== null
              ? `${formatInt(market.trade_count)} trades, page-capped — a lower bound, not the window total.`
              : "Creation window, first 24h."
          }
          badge={
            market && !market.volume_complete ? (
              <Badge variant="warn">PARTIAL — lower bound</Badge>
            ) : market?.volume_complete ? (
              <Badge variant="accent">Complete</Badge>
            ) : undefined
          }
        />
        <Kpi
          label="Boundary liquidity"
          value={formatUsd(liquidity?.boundary_liquidity_usd ?? null)}
          sub={
            liquidity?.classification_version
              ? `At T, rules ${liquidity.classification_version}`
              : "No measurement in this check."
          }
          badge={
            liquidity ? (
              <ClassificationBadge classification={liquidity.classification} />
            ) : undefined
          }
        />
        <Kpi
          label="Pools"
          value={formatInt(pools.length)}
          sub={`${measurable.length} measurable under the current scope.`}
        />
        <Kpi
          label="Current FDV"
          value={formatUsdCompact(market?.current_fdv_usd ?? null)}
          sub="Pool state at check time, never history."
          badge={<Badge variant="outline">CURRENT</Badge>}
        />
      </dl>
    </div>
  );
}

/**
 * Screen B — the token investigation report, rendered from the
 * engine's structured JSON report as a single-scroll narrative.
 * Findings with inline evidence → identity / market / pools /
 * liquidity → unknowns → evidence. Sections are separated by
 * hairlines, not boxes; nothing is added, smoothed, or scored.
 * (The verdict banner + KPI strip live in ReportHeader, rendered
 * full-width above this narrative by the investigation page.)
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

  return (
    <div className="space-y-10 sm:space-y-12">
      {/* Findings, each with its evidence inline. */}
      <Section id="findings" label="Findings">
        <ol className="list-decimal space-y-0 pl-5 marker:text-fg-faint">
          {identity.confidence === "UNRESOLVED" ? (
            <FindingRow
              level="UNKNOWN"
              title="Token identity"
              body="The mint could not be resolved to a single token with attested pools. No downstream conclusion is possible."
              evidence={
                <EvidenceAnchor href={solscanAccountUrl(report.mint)}>
                  Mint on Solscan
                </EvidenceAnchor>
              }
            />
          ) : (
            <FindingRow
              level="VERIFIED"
              title="Token identity (mint)"
              body={`The mint address is the token's identity, with ${pools.filter((p) => p.is_base_side).length} base-side pool(s) returned by CoinGecko. Name/symbol matching is not identity proof; no creation signature was available, so confidence is at most MEDIUM.`}
              evidence={
                <>
                  <EvidenceAnchor href={solscanAccountUrl(report.mint)}>
                    Mint on Solscan
                  </EvidenceAnchor>
                  <a href="#identity" className="text-accent underline-offset-4 hover:underline">
                    Identity details ↓
                  </a>
                </>
              }
            />
          )}
          {pools.length > 0 && (
            <FindingRow
              level="OBSERVED"
              title="Pool set"
              body={`${pools.length} pool(s) discovered, of which ${measurable.length} are measurable candidates. The search covers the sources Tailproof can reach; an incomplete search is not proof no other pools exist.`}
              evidence={
                <a href="#pools" className="text-accent underline-offset-4 hover:underline">
                  Pool list ↓
                </a>
              }
            />
          )}
          {report.liquidity_observations.map((obs) =>
            obs.error ? (
              <FindingRow
                key={obs.pool}
                level="UNKNOWN"
                title={`Liquidity — ${shortAddress(obs.pool, 8, 6)}`}
                body={`We couldn't measure liquidity for this pool, so no figure is reported for it.`}
                evidence={
                  <a href="#liquidity" className="text-accent underline-offset-4 hover:underline">
                    Liquidity details ↓
                  </a>
                }
              />
            ) : obs.classification === "EXACT" ? (
              <FindingRow
                key={obs.pool}
                level="VERIFIED"
                title={`Boundary liquidity — ${shortAddress(obs.pool, 8, 6)}`}
                body={`${formatUsd(obs.boundary_liquidity_usd)} at the boundary transaction ${shortAddress(obs.boundary_tx_hash ?? "", 8, 8)}, classified EXACT under rules ${obs.classification_version ?? "unknown"}. The boundary balance is the liquidity seconds before T as verified by the intervening walk; it is a measurement, not a safety claim.`}
                evidence={
                  <>
                    {obs.boundary_tx_hash && (
                      <>
                        <EvidenceAnchor href={solscanTxUrl(obs.boundary_tx_hash)}>
                          Boundary tx {shortAddress(obs.boundary_tx_hash, 8, 8)}
                        </EvidenceAnchor>
                        <CopyButton value={obs.boundary_tx_hash} />
                      </>
                    )}
                    <a href="#evidence" className="text-accent underline-offset-4 hover:underline">
                      Evidence files ↓
                    </a>
                  </>
                }
              />
            ) : (
              <FindingRow
                key={obs.pool}
                level="OBSERVED"
                title={`Boundary liquidity — ${shortAddress(obs.pool, 8, 6)}`}
                body={`${formatUsd(obs.boundary_liquidity_usd)} at ${shortAddress(obs.boundary_tx_hash ?? "", 8, 8) || "no boundary trade"}, classified ${obs.classification ?? "UNCLASSIFIED"}. A non-EXACT measurement cannot support a conclusion beyond insufficient evidence.`}
                evidence={
                  <>
                    {obs.boundary_tx_hash && (
                      <>
                        <EvidenceAnchor href={solscanTxUrl(obs.boundary_tx_hash)}>
                          Boundary tx {shortAddress(obs.boundary_tx_hash, 8, 8)}
                        </EvidenceAnchor>
                        <CopyButton value={obs.boundary_tx_hash} />
                      </>
                    )}
                    <a href="#evidence" className="text-accent underline-offset-4 hover:underline">
                      Evidence files ↓
                    </a>
                  </>
                }
              />
            ),
          )}
        </ol>
      </Section>

      {/* Identity */}
      <Section id="identity" label="Identity">
        <div className="space-y-3">
          <p className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-lg font-semibold tracking-tight">
              {identity.name ?? "Unknown token"}
              {identity.symbol ? (
                <span className="text-fg-muted"> / {identity.symbol}</span>
              ) : null}
            </span>
            <ConfidenceBadge confidence={identity.confidence} />
          </p>
          {identity.confidence === "MEDIUM" && (
            <p className="text-sm leading-relaxed text-fg-muted">
              Confidence is MEDIUM because no creation signature was
              available — a resolver-only record caps at MEDIUM.
            </p>
          )}
          <p className="flex flex-wrap items-center gap-1 font-mono text-xs break-all">
            <span className="text-fg-faint">Mint&nbsp;</span>
            <a
              href={solscanAccountUrl(report.mint)}
              target="_blank"
              rel="noreferrer"
              className="text-accent underline-offset-4 hover:underline"
            >
              {report.mint}
            </a>
            <CopyButton value={report.mint} />
          </p>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-xs text-fg-faint">Decimals</dt>
              <dd className="font-medium tabular-nums">
                {identity.decimals ?? "Unknown"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Pools discovered</dt>
              <dd className="font-medium tabular-nums">
                {pools.length} ({measurable.length} measurable)
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">LaunchLab lineage</dt>
              <dd className="font-medium">Unknown</dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Pool list complete</dt>
              <dd className="font-medium">
                {identity.pools_complete ? "Yes" : "No — may be incomplete"}
              </dd>
            </div>
          </dl>
          <p className="text-xs leading-relaxed text-fg-faint">
            A matching name/symbol is not proof of identity. The
            token&apos;s identity is its mint address; nothing here
            declares the token original or authentic.
          </p>
          {isPlainLanguageSummary(report) && (
            <p className="text-sm">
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
        </div>
      </Section>

      {/* Market */}
      <Section id="market" label="Market activity">
        {report.market.length === 0 ? (
          <p className="text-sm text-fg-muted">
            No market summary was produced for this check.
          </p>
        ) : (
          <div className="space-y-8">
            {report.market.map((m) => (
              <div key={m.pool} className="space-y-4">
                <p className="font-mono text-sm break-all">
                  Pool {shortAddress(m.pool, 8, 8)}
                </p>
                <WindowCoverage m={m} />
                {m.error ? (
                  <p className="text-sm text-danger">
                    Market data for this pool couldn&apos;t be retrieved,
                    so no volume or trade count is shown for it.
                  </p>
                ) : (
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-3">
                    <div>
                      <dt className="text-xs text-fg-faint">Trade count</dt>
                      <dd className="font-medium tabular-nums">
                        {m.trade_count === null
                          ? "Unknown — missing data is never zero"
                          : formatInt(m.trade_count)}
                      </dd>
                      {m.trade_count !== null && (
                        <dd>
                          {m.volume_complete ? (
                            <Badge variant="accent">Complete</Badge>
                          ) : (
                            <Badge variant="warn">PARTIAL — lower bound</Badge>
                          )}
                        </dd>
                      )}
                    </div>
                    <div>
                      <dt className="text-xs text-fg-faint">
                        Window volume (USD)
                      </dt>
                      <dd className="font-medium tabular-nums">
                        {formatUsd(m.volume_usd)}
                      </dd>
                      {m.trade_count !== null && !m.volume_complete && (
                        <dd className="text-xs text-fg-faint">
                          Page-capped fetch — a lower bound, not the
                          window total.
                        </dd>
                      )}
                    </div>
                    <div>
                      <dt className="text-xs text-fg-faint">Pages fetched</dt>
                      <dd className="font-medium tabular-nums">
                        {m.pages_fetched === null
                          ? "Unknown"
                          : formatInt(m.pages_fetched)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs text-fg-faint">Data quality</dt>
                      <dd className="font-medium">
                        {m.volume_data_quality ?? "Unknown"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs text-fg-faint">
                        Current price (USD)
                      </dt>
                      <dd className="font-medium tabular-nums">
                        {formatPriceUsd(m.current_price_usd)}{" "}
                        <Badge variant="outline">CURRENT</Badge>
                      </dd>
                      <dd className="text-xs text-fg-faint">
                        Pool state at check time (
                        {formatGeneratedAt(generatedAt)}), never used as
                        history.
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs text-fg-faint">Current FDV (USD)</dt>
                      <dd className="font-medium tabular-nums">
                        {formatUsd(m.current_fdv_usd)}{" "}
                        <Badge variant="outline">CURRENT</Badge>
                      </dd>
                    </div>
                    {m.current_reserve_in_usd !== null && (
                      <div className="col-span-2">
                        <dt className="text-xs text-fg-faint">
                          Current reserve (USD)
                        </dt>
                        <dd className="font-medium tabular-nums">
                          {formatUsd(m.current_reserve_in_usd)}
                        </dd>
                        <dd className="mt-1 text-xs leading-relaxed text-warn">
                          {m.reserve_warning ??
                            "Unreliable on long-tail pools; shown for completeness only and never used as historical liquidity."}
                        </dd>
                      </div>
                    )}
                  </dl>
                )}
                {/* Price history is always the not-available
                    constant today (market.py OHLCV_NOT_AVAILABLE);
                    the sentence must be revisited if an OHLCV path
                    is ever verified for a pool. */}
                {m.ohlcv_status && (
                  <p className="text-xs leading-relaxed text-fg-muted">
                    Price history: not available in this check.
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </Section>

      {/* Pools */}
      <Section id="pools" label={`Pools (${pools.length})`}>
        {pools.length === 0 ? (
          <p className="text-sm text-fg-muted">
            No pools were returned for this mint. That is the
            provider&apos;s answer for this query, not proof no pools
            exist.
          </p>
        ) : (
          <div className="space-y-6">
            <PoolCompositionStrip pools={pools} />
            {!identity.pools_complete && (
              <p className="text-sm text-warn">
                Pool list may be incomplete — the discovery hit a provider
                limit.
              </p>
            )}
            <ul className="divide-y divide-line border-y border-line">
              {pools.map((p) =>
                p.measurable_candidate ? (
                  <li key={p.address} className="space-y-2 py-4">
                    <p className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-medium">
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
                        <dd className="text-fg-muted">{p.program ?? "Unknown"}</dd>
                      </div>
                      <div>
                        <dt className="text-fg-faint">Created</dt>
                        <dd className="text-fg-muted">
                          {p.pool_created_at
                            ? formatUtc(p.pool_created_at)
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
                  </li>
                ) : (
                  <li key={p.address} className="py-3">
                    <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="text-sm font-medium">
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

      {/* Liquidity */}
      <Section id="liquidity" label="Liquidity">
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

      {/* Unknowns and limitations */}
      <Section id="unknowns" label="Unknowns and limitations">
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
          <li>Price history was not available in this check (see Market).</li>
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

      {/* Evidence — the final section. */}
      <Section id="evidence" label="Evidence">
        <EvidenceExplorer
          observations={report.liquidity_observations}
          entries={report.evidence_entries}
          mint={report.mint}
        />
      </Section>

      {/* Quiet footnote: duration and generation time live here. */}
      <p className="border-t border-line pt-4 text-xs leading-relaxed text-fg-faint">
        Investigation took{" "}
        {investigation.duration_s !== null &&
        investigation.duration_s !== undefined
          ? `${investigation.duration_s}s`
          : "an unknown time"}
        {" · "}generated {formatGeneratedAt(generatedAt)}.
      </p>
    </div>
  );
}
