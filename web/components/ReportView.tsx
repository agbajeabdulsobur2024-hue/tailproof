import { AlertTriangle, CheckCircle2, ExternalLink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CopyButton } from "@/components/CopyButton";
import { EvidenceExplorer } from "@/components/EvidenceExplorer";
import type {
  CheckReport,
  Investigation,
  LiquidityObservation,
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

function FindingRow({
  level,
  title,
  body,
}: {
  level: "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";
  title: string;
  body: string;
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
    <li className="rounded-md border border-line bg-surface-2 p-3">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant={variant}>{level}</Badge>
        <span className="font-medium">{title}</span>
      </p>
      <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">{body}</p>
    </li>
  );
}

function LiquidityCard({ obs }: { obs: LiquidityObservation }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="font-mono break-all">
            Pool {shortAddress(obs.pool, 8, 8)}
          </span>
          <ClassificationBadge classification={obs.classification} />
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {obs.error ? (
          <p className="text-danger">
            Measurement failed: {obs.error}. No liquidity figure is
            reported for this pool.
          </p>
        ) : (
          <>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3">
              <div>
                <dt className="text-xs text-fg-faint">Boundary liquidity</dt>
                <dd className="font-medium">{formatUsd(obs.boundary_liquidity_usd)}</dd>
                <dd className="text-xs text-fg-faint">
                  seconds before T — not proven exact L(T)
                </dd>
              </div>
              <div>
                <dt className="text-xs text-fg-faint">Side gap</dt>
                <dd className="font-medium">{formatPct(obs.side_gap_pct)}</dd>
              </div>
              <div>
                <dt className="text-xs text-fg-faint">Data quality</dt>
                <dd className="font-medium">{obs.data_quality ?? "Unknown"}</dd>
              </div>
              <div>
                <dt className="text-xs text-fg-faint">Horizon T</dt>
                <dd className="font-mono text-xs break-all">
                  {obs.horizon_iso ? formatUtc(obs.horizon_iso) : "Unknown"}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-fg-faint">Rules version</dt>
                <dd className="font-medium">
                  {obs.classification_version ?? "Unknown"}
                </dd>
              </div>
            </dl>
            {obs.boundary_tx_hash && (
              <p className="text-xs text-fg-muted">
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
              </p>
            )}
            <p className="text-xs text-fg-muted">
              Walk complete:{" "}
              {obs.walk_complete === null
                ? "Unknown"
                : String(obs.walk_complete)}
              {" · "}Deposit detection verified:{" "}
              {obs.deposit_detection_verified === null
                ? "Unknown"
                : String(obs.deposit_detection_verified)}
              {" · "}Boundary verified on-chain-last:{" "}
              {obs.boundary_verified_onchain_last === null
                ? "Unknown"
                : String(obs.boundary_verified_onchain_last)}
              {" · "}LP events in (boundary, T]:{" "}
              {obs.lp_event_count ?? "Unknown"}
              {" · "}Unknown events: {obs.unknown_event_count ?? "Unknown"}
            </p>
            {obs.classification_reasons.length > 0 && (
              <p className="text-xs text-fg-muted">
                Classification reasons:{" "}
                {obs.classification_reasons.join("; ")}
              </p>
            )}
            {obs.limitation && (
              <p className="rounded-md border border-line bg-surface-2 p-2.5 text-xs leading-relaxed text-fg-muted">
                Limitation: {obs.limitation}
              </p>
            )}
            {obs.classification !== "EXACT" && (
              <p className="text-xs text-warn">
                This measurement is not presented as EXACT. APPROXIMATE
                is never presented as EXACT.
              </p>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

/**
 * Screen B — the token investigation report, rendered from the
 * engine's structured JSON report. Every section maps to the
 * report's 8 sections; nothing is added, smoothed, or scored.
 */
export function ReportView({ investigation }: { investigation: Investigation }) {
  const report: CheckReport | null = investigation.report;
  if (!report) {
    return (
      <Card>
        <CardContent className="py-6">
          <p className="text-sm text-fg-muted">
            This investigation has no stored report to render.
          </p>
        </CardContent>
      </Card>
    );
  }

  const identity = report.identity;
  const pools = identity.pools ?? [];
  const measurable = pools.filter((p) => p.measurable_candidate);
  const insufficient = report.verdict === INSUFFICIENT_EVIDENCE;
  const generatedAt = report.generated_at_utc;

  return (
    <div className="space-y-4">
      {/* Verdict banner */}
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
          are as of that check, not live. No numeric score, no Signal A
          outcome, no risk tier: no signal is validated.
        </p>
      </div>

      {/* Token overview */}
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {identity.name ?? "Unknown token"}
              {identity.symbol ? ` / ${identity.symbol}` : ""}
            </span>
            <ConfidenceBadge confidence={identity.confidence} />
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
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
              <dd className="font-medium">
                {identity.decimals ?? "Unknown"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Pools discovered</dt>
              <dd className="font-medium">
                {pools.length} ({measurable.length} measurable)
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">Investigation time</dt>
              <dd className="font-medium">
                {investigation.duration_s !== null &&
                investigation.duration_s !== undefined
                  ? `${investigation.duration_s}s`
                  : "Unknown"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-fg-faint">CoinGecko calls</dt>
              <dd className="font-medium">
                {investigation.coingecko_calls_this_run !== null &&
                investigation.coingecko_calls_this_run !== undefined
                  ? formatInt(investigation.coingecko_calls_this_run)
                  : "Unknown"}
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
        </CardContent>
      </Card>

      <Tabs defaultValue="summary" className="w-full">
        <TabsList aria-label="Report sections">
          <TabsTrigger value="summary">Summary</TabsTrigger>
          <TabsTrigger value="pools">Pools ({pools.length})</TabsTrigger>
          <TabsTrigger value="market">Market</TabsTrigger>
          <TabsTrigger value="liquidity">Liquidity</TabsTrigger>
          <TabsTrigger value="evidence">Evidence</TabsTrigger>
        </TabsList>

        {/* Summary = findings + unknowns (§6 + §7) */}
        <TabsContent value="summary">
          <div className="space-y-4">
            <section aria-label="Findings">
              <h3 className="mb-2 text-sm font-semibold">Findings</h3>
              <ul className="space-y-2">
                {identity.confidence === "UNRESOLVED" ? (
                  <FindingRow
                    level="UNKNOWN"
                    title="Token identity"
                    body="The mint could not be resolved to a single token with attested pools. No downstream conclusion is possible."
                  />
                ) : (
                  <FindingRow
                    level="VERIFIED"
                    title="Token identity (mint)"
                    body={`The mint address is the token's identity, with ${pools.filter((p) => p.is_base_side).length} base-side pool(s) returned by CoinGecko. Name/symbol matching is not identity proof; no creation signature was available, so confidence is at most MEDIUM.`}
                  />
                )}
                {pools.length > 0 && (
                  <FindingRow
                    level="OBSERVED"
                    title="Pool set"
                    body={`${pools.length} pool(s) discovered, of which ${measurable.length} are D-19 measurable candidates. The search is provider-bounded; an incomplete search is not proof no other pools exist.`}
                  />
                )}
                {report.liquidity_observations.map((obs) =>
                  obs.error ? (
                    <FindingRow
                      key={obs.pool}
                      level="UNKNOWN"
                      title={`Liquidity — ${shortAddress(obs.pool, 8, 6)}`}
                      body={`The measurement failed (${obs.error}). No liquidity figure is reported for this pool.`}
                    />
                  ) : obs.classification === "EXACT" ? (
                    <FindingRow
                      key={obs.pool}
                      level="VERIFIED"
                      title={`Boundary liquidity — ${shortAddress(obs.pool, 8, 6)}`}
                      body={`${formatUsd(obs.boundary_liquidity_usd)} at the boundary transaction ${shortAddress(obs.boundary_tx_hash ?? "", 8, 8)}, classified EXACT under rules ${obs.classification_version ?? "unknown"}. The boundary balance is the liquidity seconds before T as verified by the intervening walk; it is a measurement, not a safety claim.`}
                    />
                  ) : (
                    <FindingRow
                      key={obs.pool}
                      level="OBSERVED"
                      title={`Boundary liquidity — ${shortAddress(obs.pool, 8, 6)}`}
                      body={`${formatUsd(obs.boundary_liquidity_usd)} at ${shortAddress(obs.boundary_tx_hash ?? "", 8, 8) || "no boundary trade"}, classified ${obs.classification ?? "UNCLASSIFIED"}. A non-EXACT measurement cannot support a conclusion beyond insufficient evidence.`}
                    />
                  ),
                )}
              </ul>
            </section>

            <section aria-label="Unknowns and limitations">
              <h3 className="mb-2 text-sm font-semibold">
                Unknowns and limitations
              </h3>
              <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-muted">
                <li>
                  LaunchLab lineage is UNKNOWN
                  {identity.launchpad_note
                    ? `: ${identity.launchpad_note}`
                    : ". No destination pool is asserted or ruled out."}
                </li>
                <li>
                  The pool list is provider-bounded: an incomplete
                  search is not proof no other pools exist, and pools
                  outside the D-19 scope were identified but not
                  measured.
                </li>
                <li>
                  Current reserve_in_usd is unreliable on long-tail
                  pools and is never used as historical liquidity;
                  historical liquidity must not be inferred from
                  trading volume.
                </li>
                <li>OHLCV was not available in this check (see Market).</li>
                <li>{report.verdict_rule}</li>
                <li>
                  No signal is validated. This report contains no
                  numeric score, no Signal A outcome, and no risk tier.
                </li>
                {report.errors.map((e, i) => (
                  <li key={i} className="text-danger">
                    Retrieval failure: {e}
                  </li>
                ))}
              </ul>
            </section>

            {investigation.report_markdown && (
              <details className="rounded-lg border border-line bg-surface p-4">
                <summary className="cursor-pointer text-sm font-medium">
                  Raw report (Markdown, as generated by the engine)
                </summary>
                <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words font-mono text-xs leading-relaxed text-fg-muted">
                  {investigation.report_markdown}
                </pre>
              </details>
            )}
          </div>
        </TabsContent>

        {/* Pools (§2) — cards on every viewport; no table overflow */}
        <TabsContent value="pools">
          {pools.length === 0 ? (
            <p className="text-sm text-fg-muted">
              No pools were returned for this mint. That is the
              provider&apos;s answer for this query, not proof no pools
              exist.
            </p>
          ) : (
            <>
              {!identity.pools_complete && (
                <p className="mb-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">
                  Pool list may be incomplete — the discovery hit a
                  provider limit.
                </p>
              )}
              <ul className="grid gap-2 sm:grid-cols-2">
                {pools.map((p) => (
                  <li
                    key={p.address}
                    className="rounded-lg border border-line bg-surface p-4"
                  >
                    <p className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium text-sm">
                        {p.name ?? "Unnamed pool"}
                      </span>
                      {p.measurable_candidate ? (
                        <Badge variant="accent">Measurable (D-19)</Badge>
                      ) : (
                        <Badge variant="muted">Not measured</Badge>
                      )}
                    </p>
                    <p className="mt-1 flex flex-wrap items-center gap-1 font-mono text-xs break-all">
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
                    <dl className="mt-2 grid grid-cols-2 gap-2 text-xs">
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
                        <dd className="text-fg-muted">
                          {formatUsdCompact(p.fdv_usd)}{" "}
                          <span className="text-fg-faint">(CURRENT)</span>
                        </dd>
                      </div>
                    </dl>
                    {p.not_measured_reason && (
                      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
                        {p.not_measured_reason}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </TabsContent>

        {/* Market (§3) */}
        <TabsContent value="market">
          {report.market.length === 0 ? (
            <p className="text-sm text-fg-muted">
              No market summary was produced for this check.
            </p>
          ) : (
            <div className="space-y-3">
              {report.market.map((m) => (
                <Card key={m.pool}>
                  <CardHeader>
                    <CardTitle className="font-mono text-sm break-all">
                      Pool {shortAddress(m.pool, 8, 8)}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <p className="text-xs text-fg-faint">
                      Window {formatUtc(m.from_iso)} → {formatUtc(m.to_iso)}
                    </p>
                    {m.error ? (
                      <p className="text-danger">Error: {m.error}</p>
                    ) : (
                      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                        <div>
                          <dt className="text-xs text-fg-faint">Trade count</dt>
                          <dd className="font-medium">
                            {m.trade_count === null
                              ? "Unknown — missing data is never zero"
                              : formatInt(m.trade_count)}
                          </dd>
                          {m.trade_count !== null && (
                            <dd>
                              {m.volume_complete ? (
                                <Badge variant="accent">Complete</Badge>
                              ) : (
                                <Badge variant="warn">
                                  PARTIAL — lower bound
                                </Badge>
                              )}
                            </dd>
                          )}
                        </div>
                        <div>
                          <dt className="text-xs text-fg-faint">
                            Window volume (USD)
                          </dt>
                          <dd className="font-medium">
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
                          <dt className="text-xs text-fg-faint">
                            Current price (USD)
                          </dt>
                          <dd className="font-medium">
                            {formatPriceUsd(m.current_price_usd)}{" "}
                            <Badge variant="outline">CURRENT</Badge>
                          </dd>
                          <dd className="text-xs text-fg-faint">
                            Pool state at check time ({formatGeneratedAt(generatedAt)}),
                            never used as history.
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-fg-faint">Current FDV (USD)</dt>
                          <dd className="font-medium">
                            {formatUsd(m.current_fdv_usd)}{" "}
                            <Badge variant="outline">CURRENT</Badge>
                          </dd>
                        </div>
                        {m.current_reserve_in_usd !== null && (
                          <div className="col-span-2">
                            <dt className="text-xs text-fg-faint">
                              Current reserve_in_usd
                            </dt>
                            <dd className="font-medium">
                              {formatUsd(m.current_reserve_in_usd)}
                            </dd>
                            <dd className="mt-1 rounded-md border border-warn/40 bg-warn/10 p-2 text-xs leading-relaxed text-warn">
                              {m.reserve_warning ??
                                "Unreliable on long-tail pools; shown for completeness only and never used as historical liquidity."}
                            </dd>
                          </div>
                        )}
                      </dl>
                    )}
                    {m.ohlcv_status && (
                      <p className="text-xs leading-relaxed text-fg-muted">
                        OHLCV: {m.ohlcv_status}
                      </p>
                    )}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        {/* Liquidity (§4) */}
        <TabsContent value="liquidity">
          {report.liquidity_observations.length === 0 ? (
            <p className="text-sm text-fg-muted">
              No liquidity measurement was performed in this check.
            </p>
          ) : (
            <div className="space-y-3">
              {report.liquidity_observations.map((obs) => (
                <LiquidityCard key={obs.pool} obs={obs} />
              ))}
            </div>
          )}
        </TabsContent>

        {/* Evidence (§5 + §8) */}
        <TabsContent value="evidence">
          <EvidenceExplorer
            observations={report.liquidity_observations}
            entries={report.evidence_entries}
            mint={report.mint}
          />
        </TabsContent>
      </Tabs>
    </div>
  );
}
