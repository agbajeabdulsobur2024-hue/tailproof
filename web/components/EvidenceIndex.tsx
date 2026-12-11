/**
 * Evidence index (Area F) — the persistent evidence layer.
 *
 * DESIGN_INVENTORY.md §2/§7: the index gathers the same evidence
 * attached to every finding above. It adds no finding of its own.
 * R5: it marks which refs the conclusion's own reasons cite
 * ("Supports the conclusion"), from the conclusion's
 * `reasons[].evidence_refs` — a fixed prefix map, no invented
 * mapping. Each ref resolves to something real: the report
 * section for every ref, plus the stored evidence file where one
 * exists. Where no stored file exists, the ref says so — it does
 * not imply an openable record.
 *
 * Refs E1–E5 resolve honestly, derived from the report JSON:
 * only E4 has stored evidence files (1 boundary trade + 4 walk
 * pages, sha256). E1/E2/E3/E5 state "CoinGecko response at check
 * time — not stored". Nothing here is re-parsed from
 * report_markdown.
 */

import { ExternalLink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { AudienceLead, useAudienceMode } from "@/components/AudienceMode";
import { classificationPlain } from "@/lib/plainLanguage";
import { CopyButton } from "@/components/CopyButton";
import { EvidenceExplorer } from "@/components/EvidenceExplorer";
import { EvidenceFreshness } from "@/components/FreshnessLabel";
import type { WorkspaceMode } from "@/components/ReportView";
import type { CheckReport, EvidenceEntry } from "@/lib/types";
/* Beginner readability (slice 3): the plain-language layer —
   glossary definitions and the finding-label definitions, from
   the one shared source. */
import {
  findingLabelDefinitions,
  hasHolderCensus,
  plainLine,
} from "@/lib/plainLanguage";
import {
  formatGeneratedAt,
  formatInt,
  formatUsd,
  formatUtc,
  formatUtcShort,
  shortAddress,
  solscanAccountUrl,
  solscanTxUrl,
  truncateHash,
} from "@/lib/format";

export type EvidenceRefId = "E1" | "E2" | "E3" | "E4" | "E5";

export interface EvidenceRef {
  id: EvidenceRefId;
  claim: string;
  classification: string;
  classificationVariant: "accent" | "info" | "warn" | "muted" | "outline";
  /** Coverage is separate from epistemic classification (OBSERVED / UNKNOWN). */
  coverage?: string;
  coverageVariant?: "warn" | "outline" | "muted";
  storage: string;
  stored: boolean;
  reportSection: string;
  sectionAnchor: string;
  /** Direct explorer link to the underlying record, where one
   *  exists — one step from the index row to the record itself. */
  explorer?: { label: string; href: string };
  detail: string;
  doesNotEstablish: string;
}

function selectMeasuredPoolPair(report: CheckReport) {
  const pools = report.identity.pools ?? [];
  return report.liquidity_observations
    .map((observation) => ({
      observation,
      pool: pools.find(
        (pool) =>
          pool.address === observation.pool && pool.measurable_candidate,
      ) ?? null,
    }))
    .find(
      ({ observation, pool }) =>
        pool !== null &&
        !observation.error &&
        Boolean(observation.classification) &&
        observation.classification !== "UNAVAILABLE" &&
        observation.boundary_liquidity_usd !== null,
    ) ?? null;
}
/** Build the E1–E5 refs from the report JSON. No JOB hardcoding:
 *  every figure comes from the record in front of the reader. */
export function buildEvidenceRefs(report: CheckReport): EvidenceRef[] {
  const identity = report.identity;
  const pools = identity.pools ?? [];
  // A candidate is not a successful measurement. Resolve the
  // evidence pair by pool address; array order is not a join key.
  const measuredPair = selectMeasuredPoolPair(report);
  const measuredPool = measuredPair?.pool ?? null;
  const obs = measuredPair?.observation ?? null;
  const selectedCandidate = measuredPool ?? pools.find((pool) => pool.measurable_candidate) ?? null;
  const selectedCandidateObservation = selectedCandidate
    ? (measuredPair?.pool?.address === selectedCandidate.address
        ? measuredPair.observation
        : report.liquidity_observations.find((observation) => observation.pool === selectedCandidate.address) ?? null)
    : null;
  const market = report.market.find((item) =>
    selectedCandidate ? item.pool === selectedCandidate.address : false,
  ) ?? null;
  const name = identity.name ?? "Unknown token";
  const symbol = identity.symbol ? ` / ${identity.symbol}` : "";
  const checkedAt = formatGeneratedAt(report.generated_at_utc);
  const coingeckoNotStored = `CoinGecko response at check time (${checkedAt}) — not stored`;
  // M-08: in degraded mode (CoinGecko unavailable) identity and
  // pool discovery came from independent Solana RPC — the stored
  // CoinGecko prose must not claim CoinGecko data on such a run.
  const degraded = report.degraded_mode === true;
  const discoveryStorage = degraded
    ? "Independent Solana RPC observations (degraded mode — CoinGecko unavailable) — not stored"
    : coingeckoNotStored;
  const discoverySource = degraded
    ? "Independent Solana RPC pool discovery"
    : "CoinGecko's pool discovery";

  return [
    {
      id: "E1",
      claim: `Mint presented as ${name}${symbol}`,
      classification: identity.confidence ?? "UNKNOWN",
      classificationVariant: "muted",
      storage: discoveryStorage,
      stored: false,
      reportSection: "§1 Token identity",
      sectionAnchor: "overview",
      explorer: {
        label: "Mint on Solscan",
        href: solscanAccountUrl(report.mint),
      },
      detail:
        // M-07: the cap sentence is conditional on the record's own
        // confidence — the engine can return HIGH, so "capped at
        // MEDIUM" must not be hard-coded when the badge says
        // otherwise. M-08: the source is the degraded-mode source
        // when the check ran degraded.
        `The mint was presented as this token in ${degraded ? "independent Solana RPC observations" : "CoinGecko metadata"}.${identity.confidence === "MEDIUM" ? " Identity confidence is capped at MEDIUM: the pools have no creation signature of their own, so originality cannot be verified from the available evidence." : identity.confidence ? ` Identity confidence is ${identity.confidence}.` : ""} A matching name/symbol is not identity proof — the mint address is the token's identity.`,
      doesNotEstablish:
        report.creator?.status === "complete"
          ? "Does not establish that this mint is the original token or a copycat, and says nothing about the deployer's total share or authority — both are UNKNOWN. The token's creator is identified (see §10)."
          : "Does not establish that this mint is the original token or a copycat, and says nothing about a deployer, creator, or authority — all three are UNKNOWN.",
    },
    {
      id: "E2",
      claim: `${pools.length} pools identified`,
      classification: "OBSERVED",
      classificationVariant: "info",
      storage: discoveryStorage,
      stored: false,
      reportSection: "§2 Pool overview",
      sectionAnchor: "liquidity",
      detail: `${discoverySource} returned ${pools.length} pools for this mint (${pools.filter((p) => p.is_base_side).length} base-side, ${pools.filter((p) => !p.is_base_side).length} quote-side). Discovery is provider-bounded: an incomplete search is not proof no other pools exist.`,
      doesNotEstablish:
        `Does not establish that no other pools exist. Venue and creation time were retrieved for the ${pools.length} discovered pools; liquidity figures were not retrieved for the identified-only pools.`,
    },
    {
      id: "E3",
      claim: measuredPool
        ? `Successfully measured pool — ${measuredPool.program ?? "unknown venue"}, created ${measuredPool.pool_created_at ? formatUtcShort(measuredPool.pool_created_at) : "unknown"}`
        : selectedCandidate
          ? `Pool selected for measurement — ${selectedCandidate.program ?? "unknown venue"}, created ${selectedCandidate.pool_created_at ? formatUtcShort(selectedCandidate.pool_created_at) : "unknown"}`
          : "No pool selected for measurement",
      classification: measuredPool || selectedCandidate ? "OBSERVED" : "UNKNOWN",
      classificationVariant: measuredPool || selectedCandidate ? "info" : "muted",
      storage: discoveryStorage,
      stored: false,
      reportSection: "§3 Market activity",
      sectionAnchor: "liquidity",
      explorer: (measuredPool ?? selectedCandidate)
        ? {
            label: "Pool on Solscan",
            href: solscanAccountUrl(
              (measuredPool ?? selectedCandidate)!.address,
            ),
          }
        : undefined,
      detail: measuredPool
        ? `A usable boundary-liquidity observation is joined to ${measuredPool.name ?? "an unnamed pool"} (${measuredPool.program ?? "unknown venue"}) by its exact address. Pool creation time is ${degraded ? "Solana RPC" : "CoinGecko"} metadata; the liquidity classification applies only to the boundary measurement.`
        : selectedCandidate
          ? `CoinGecko selected ${selectedCandidate.name ?? "an unnamed pool"} (${selectedCandidate.program ?? "unknown venue"}) for a measurement attempt. ${selectedCandidateObservation?.error ? "The attempt returned an error." : selectedCandidateObservation?.classification === "UNAVAILABLE" ? "The observation is classified UNAVAILABLE." : "No usable classified boundary-liquidity figure was returned."} Selection is not proof of a successful measurement.`
          : "No pool was selected for a measurement attempt in this investigation.",
      doesNotEstablish:
        "Does not establish anything about the pool beyond its identity and creation time. The pool's creation time carries no badge: it is metadata, not a classified measurement.",
    },
    {
      id: "E4",
      claim: obs
        ? `Boundary liquidity ${formatUsd(obs.boundary_liquidity_usd)}`
        : "Boundary liquidity — no usable measurement",
      classification: obs?.classification ?? "UNKNOWN",
      classificationVariant:
        obs?.classification === "EXACT"
          ? "accent"
          : obs?.classification === "APPROXIMATE"
            ? "outline"
            : obs?.classification === "PARTIAL"
              ? "warn"
              : "muted",
      storage: obs && report.evidence_entries.length
        ? `Stored evidence files (${report.evidence_entries.length}), write-once, sha256`
        : report.evidence_entries.length
          ? "Stored evidence exists, but no usable pool-matched measurement is established"
          : "No stored evidence files",
      stored: Boolean(obs && report.evidence_entries.length > 0),
      reportSection: "§4 Liquidity observations",
      sectionAnchor: "liquidity",
      explorer: obs?.boundary_tx_hash
        ? {
            label: "Boundary transaction on Solscan",
            href: solscanTxUrl(obs.boundary_tx_hash),
          }
        : undefined,
      detail: obs
        ? `The boundary-liquidity observation is ${obs.classification ?? "unclassified"} and is joined to the selected pool by its exact address. ${report.evidence_entries.length ? "Stored boundary-trade and vault-walk files are listed below with sha256 hashes." : "No supporting evidence file was stored in this report."} The classification applies only to this measurement — not the pool, its creation time, or the token.`
        : "No usable, pool-matched boundary-liquidity observation exists in this report. A candidate selection or an observation for another pool cannot be used as a substitute.",
      doesNotEstablish:
        "Does not establish a safety or risk conclusion, current live liquidity, or liquidity in any other pool — it is never summed across pools.",
    },
    {
      id: "E5",
      claim:
        market && market.trade_count !== null
          ? `${formatInt(market.trade_count)} trades, ${market.volume_usd !== null ? formatUsd(market.volume_usd) : "unknown volume"}, first 24h`
          : "First-24h trading — no figures retrieved",
      classification: market ? "OBSERVED" : "UNKNOWN",
      classificationVariant: market ? "info" : "muted",
      coverage: market
        ? market.volume_complete
          ? "Complete window"
          : "PARTIAL · lower bound"
        : undefined,
      coverageVariant: market
        ? market.volume_complete
          ? "outline"
          : "warn"
        : "muted",
      storage: market
        ? `CoinGecko trade page at check time (${checkedAt}) — not stored; ${market.volume_complete ? "window complete" : "page-capped"}`
        : `CoinGecko trade page at check time (${checkedAt}) — not stored`,
      stored: false,
      reportSection: "§5 Relevant on-chain evidence",
      sectionAnchor: "trading",
      detail:
        market && market.trade_count !== null
          ? `On the ${measuredPool ? "measured pool" : "selected pool candidate"}, in its first 24 hours (${formatUtcShort(market.from_iso)} → ${formatUtcShort(market.to_iso)}): ${formatInt(market.trade_count)} trades, ${market.volume_usd !== null ? formatUsd(market.volume_usd) : "unknown volume"}. ${market.volume_complete ? "The window was fully retrieved." : `The trade page was capped at ${market.pages_fetched ?? 200} pages × 100 trades, so the figures are a lower bound. Coverage beyond the cap is unknown, not zero.`}`
          : "No trade figures were retrieved for the selected pool candidate's first 24 hours.",
      doesNotEstablish:
        market?.volume_complete
          ? "Does not establish any individual trade — the count is an aggregate, not a list of records — and no buy/sell split is surfaced in this report."
          : "Does not establish any individual trade — the count is an aggregate from the capped trade page, not a list of records — and no buy/sell split is surfaced in this report.",
    },
  ];
}

/** One stored evidence file, rendered compactly inside the E4 row.
 *  Beginner readability (slice 3, plan §6.2): the sha256 hash is
 *  Evidence only. In Understand mode the row shows the file as a
 *  stored file with its stored time and size — the hash itself, and
 *  the copy-hash button, stay behind the Evidence gate. */
function StoredFileLine({
  entry,
  mode,
}: {
  entry: EvidenceEntry;
  mode: WorkspaceMode;
}) {
  return (
    <li className="py-1.5">
      <p className="font-mono text-xs break-all text-fg-muted">
        {entry.filename}
      </p>
      {mode === "verify" ? (
        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 font-mono text-[11px] text-fg-faint">
          <span title={entry.sha256}>sha256 {truncateHash(entry.sha256)}</span>
          <CopyButton value={entry.sha256} label="Copy full SHA-256" />
          {entry.timestamp_utc ? (
            <span>Stored {formatUtc(entry.timestamp_utc)}</span>
          ) : null}
          {/* Freshness M4: the file's own retrieval time, beside
              the Stored timestamp. */}
          <EvidenceFreshness entry={entry} />
          {typeof entry.size_bytes === "number" ? (
            <span>{entry.size_bytes.toLocaleString("en-US")} bytes</span>
          ) : null}
        </p>
      ) : (
        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 font-mono text-[11px] text-fg-faint">
          <span>Stored file</span>
          {entry.timestamp_utc ? (
            <span>Stored {formatUtc(entry.timestamp_utc)}</span>
          ) : null}
          {/* Freshness M4: the file's own retrieval time, beside
              the Stored timestamp. */}
          <EvidenceFreshness entry={entry} />
          {typeof entry.size_bytes === "number" ? (
            <span>{entry.size_bytes.toLocaleString("en-US")} bytes</span>
          ) : null}
        </p>
      )}
      {entry.note ? (
        <p className="mt-0.5 text-xs text-fg-faint">{entry.note}</p>
      ) : null}
    </li>
  );
}

/** R5 (E2) — which E-refs the conclusion's reasons cite.
 *
 * The conclusion's `reasons[].evidence_refs` are field-path
 * strings ("identity.pools: 17 discovered",
 * "liquidity_observations: 1 measured", "market: ..."). A fixed
 * prefix map resolves them to the E-ref whose evidence area they
 * name: identity confidence → E1, pool discovery → E2, boundary
 * measurement → E4, market/volume → E5. Refs about the verdict,
 * degraded mode, census, scans or traces map to no E-ref and get
 * no marker — the map never guesses. Returns, per E-ref, the
 * titles of the conclusion reasons that cite it.
 */
function conclusionSupportByRef(
  report: CheckReport,
): Map<EvidenceRefId, string[]> {
  const byRef = new Map<EvidenceRefId, string[]>();
  const reasons = report.conclusion?.reasons ?? [];
  for (const reason of reasons) {
    for (const ref of reason.evidence_refs ?? []) {
      let target: EvidenceRefId | null = null;
      if (ref.startsWith("identity.confidence")) target = "E1";
      else if (ref.startsWith("identity.pools")) target = "E2";
      else if (ref.startsWith("liquidity_observations")) target = "E4";
      else if (ref.startsWith("market:")) target = "E5";
      if (!target) continue;
      const titles = byRef.get(target) ?? [];
      if (!titles.includes(reason.title)) titles.push(reason.title);
      byRef.set(target, titles);
    }
  }
  return byRef;
}

export function EvidenceIndex({
  report,
  mode,
  investigationId,
  onSelectRef,
}: {
  report: CheckReport;
  /** Verdict shows the index; Evidence adds the full explorer
   *  below it. The refs, claims, classifications, and verdict are
   *  identical in both modes. */
  mode: WorkspaceMode;
  /** Passed to the explorer so stored files render as clickable
   *  raw-payload citations (insight 05). Absent on records that
   *  predate the citation endpoint — the explorer then renders
   *  the plain file list, unchanged. */
  investigationId?: string;
  onSelectRef: (ref: EvidenceRefId) => void;
}) {
  const { mode: audience } = useAudienceMode();
  const refs = buildEvidenceRefs(report);
  const conclusionSupport = conclusionSupportByRef(report);
  /* Price history is present when the engine retrieved at least one
     hourly candle for any measured pool. The holder-census part of
     the "checked and not found" line is conditional on the
     record's own census (hasHolderCensus): a completed census
     removes "no full holder census", while records with no census
     keep it. The wallet-relationship part stays hardcoded — no
     relationship retrieval exists in the engine, so it is true
     for every record. The transfer trace does not change this:
     it retrieves transfers, not relationships, so a walked trace
     never produces a relationship record to report. */
  const hasPriceSeries = (report.market ?? []).some(
    (item) => (item.ohlcv_candles_received ?? 0) > 0,
  );
  const hasCensus = hasHolderCensus(report);
  return (
    <div className="space-y-6">
      <AudienceLead surface="evidence-index" />
      <p className="text-sm leading-relaxed text-fg-muted">
        The index gathers the same evidence attached to every finding
        above. It adds no finding and no conclusion. Each ref resolves
        to something real: the report section for every ref, plus the
        stored evidence file where one exists. Where no stored file
        exists, the ref says so — it does not imply an openable record.
      </p>
      {/* Audit 11.2: the E1–E5 labels and "write-once" are used
          throughout the report without ever being defined. */}
      <p className="text-xs leading-relaxed text-fg-muted">
        Evidence E1–E5: {plainLine("Evidence E1–E5")}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-fg-muted">
        Write-once: {plainLine("Write-once")}
      </p>
      <ol className="divide-y divide-line border-y border-line">
        {refs.map((ref) => (
          <li key={ref.id} className="py-4">
            <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
              <button
                type="button"
                onClick={() => onSelectRef(ref.id)}
                className="font-mono text-sm font-semibold text-accent underline-offset-4 hover:underline"
                aria-label={`Open the evidence detail for ${ref.id}`}
              >
                {ref.id}
              </button>
              <span className="text-sm font-semibold tracking-tight text-fg">
                {ref.claim}
              </span>
              <Badge variant={ref.classificationVariant}>
                {ref.classification}
              </Badge>
              {audience === "beginner" &&
              classificationPlain(ref.classification) ? (
                <span className="text-xs text-fg-muted">
                  {classificationPlain(ref.classification)}
                </span>
              ) : null}
              {ref.coverage ? (
                <Badge variant={ref.coverageVariant ?? "muted"}>
                  {ref.coverage}
                </Badge>
              ) : null}
            </p>
            <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">
              {ref.detail}
            </p>
            {conclusionSupport.get(ref.id) ? (
              <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
                <span className="font-semibold text-fg">
                  Supports the conclusion:{" "}
                </span>
                {conclusionSupport.get(ref.id)!.join("; ")}
              </p>
            ) : null}
            <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
              <span className="text-fg-faint">
                {ref.storage}
              </span>
              <button
                type="button"
                onClick={() => {
                  document
                    .getElementById(ref.sectionAnchor)
                    ?.scrollIntoView({ behavior: "smooth", block: "start" });
                }}
                className="text-accent underline-offset-4 hover:underline"
              >
                {ref.reportSection} ↓
              </button>
              {ref.explorer ? (
                <a
                  href={ref.explorer.href}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-accent underline-offset-4 hover:underline"
                >
                  {ref.explorer.label}
                  <ExternalLink className="size-3" aria-hidden />
                </a>
              ) : null}
            </p>
            {ref.stored && report.evidence_entries.length > 0 ? (
              <ul className="mt-2 border-t border-line pt-1">
                {report.evidence_entries.map((e) => (
                  <StoredFileLine
                    key={`${e.filename}-${e.sha256}`}
                    entry={e}
                    mode={mode}
                  />
                ))}
              </ul>
            ) : null}
          </li>
        ))}
      </ol>

      <div>
        <h3 className="mb-2 text-sm font-semibold tracking-tight text-fg">
          Classifications used
        </h3>
        {/* Rendered from the one shared source (plainLanguage.ts),
            so this list and the §A findings footer can never
            disagree. The VERIFIED badge keeps the design-system
            --color-ok token (founder decision FE-2026-12-04-01). */}
        <ul className="space-y-2">
          {findingLabelDefinitions().map((def) => (
            <li
              key={def.label}
              className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm"
            >
              {def.label === "VERIFIED" ? (
                <span className="inline-flex items-center border border-ok px-1.5 py-px font-mono text-[10px] uppercase leading-4 tracking-[0.08em] whitespace-nowrap text-ok">
                  VERIFIED
                </span>
              ) : def.label === "OBSERVED" ? (
                <Badge variant="info">OBSERVED</Badge>
              ) : def.label === "INFERRED" ? (
                <Badge variant="violet">INFERRED</Badge>
              ) : (
                <Badge variant="muted">UNKNOWN</Badge>
              )}
              <span className="text-fg-muted">{def.plain}</span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold tracking-tight text-fg">
          Checked and not found
        </h3>
        <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-muted">
          <li>
            {refs[1]
              ? `${report.identity.pools.filter((p) => !p.measurable_candidate).length} identified-only pools (no figures)`
              : "Identified-only pools (no figures)"}
            {hasCensus ? null : "; no full holder census"}; no
            relationship records
            {hasPriceSeries ? "." : "; no price series."}
          </li>
          <li>
            Current price / FDV appear in §D only as snapshots at the
            check time — never as history, never as live quotes — and
            reserve is never shown as liquidity (verified
            unreliable).
          </li>
        </ul>
        {/* Beginner readability (glossary render coverage):
            "Reserve" needs its plain line beside the row that
            mentions it. */}
        <p className="mt-2 text-xs leading-relaxed text-fg-muted">
          Reserve: {plainLine("Reserve")}
        </p>
      </div>

      <div className="border-t border-line pt-4">
        <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
          Verdict — verbatim
        </p>
        <p className="mt-1 text-[15px] leading-relaxed font-semibold text-fg">
          {report.verdict}
        </p>
        <p className="mt-1 text-sm leading-relaxed text-fg-muted">
          {report.verdict_reason}
        </p>
      </div>

      {mode === "verify" ? (
        <div className="border-t border-line-strong pt-4">
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
            Evidence explorer
          </h3>
          <p className="mb-4 text-xs leading-relaxed text-fg-muted">
            Every on-chain reference and stored file behind this
            investigation, each with a link you can check.
          </p>
          <EvidenceExplorer
            observations={report.liquidity_observations}
            entries={report.evidence_entries}
            mint={report.mint}
            investigationId={investigationId}
          />
        </div>
      ) : (
        <p className="border-t border-line pt-4 text-sm leading-relaxed text-fg-muted">
          The full evidence explorer — every on-chain reference and
          stored file, each with its proof link — is one toggle away:
          switch to Evidence above to inspect it. The findings and
          the verdict above are the same in both views.
        </p>
      )}
    </div>
  );
}

/**
 * One evidence ref, opened as a deep-dive: what backs it, what does
 * not, and where its checkable artefact lives. For E1/E2/E3/E5 the
 * artefact is the report section — there is no stored file, and the
 * panel says so instead of implying one.
 */
export function EvidenceRefDetail({
  report,
  refId,
  mode,
  onBack,
}: {
  report: CheckReport;
  refId: EvidenceRefId;
  /** The workspace mode: hashes are Evidence only (plan §6.2),
   *  so the detail panel must know which mode opened it. */
  mode: WorkspaceMode;
  onBack: () => void;
}) {
  const ref = buildEvidenceRefs(report).find((r) => r.id === refId);
  if (!ref) {
    return (
      <p className="text-sm text-fg-muted">
        Unknown evidence reference.
      </p>
    );
  }
  const obs = selectMeasuredPoolPair(report)?.observation ?? null;
  return (
    <div className="space-y-4">
      <p className="font-mono text-xs text-fg-faint">
        Evidence index → {ref.id}
      </p>
      <div>
        <p className="flex flex-wrap items-center gap-2 text-[15px] font-semibold tracking-tight text-fg">
          {ref.id} — {ref.claim}
          <Badge variant={ref.classificationVariant}>
            {ref.classification}
          </Badge>
          {ref.coverage ? (
            <Badge variant={ref.coverageVariant ?? "muted"}>
              {ref.coverage}
            </Badge>
          ) : null}
        </p>
        <p className="mt-2 text-sm leading-relaxed text-fg-muted">
          {ref.detail}
        </p>
      </div>
      <div className="border-t border-line pt-3">
        <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
          Storage
        </p>
        <p className="mt-1 text-sm leading-relaxed text-fg-muted">
          {ref.storage}
        </p>
        {ref.stored ? (
          <ul className="mt-2 divide-y divide-line border-y border-line">
            {report.evidence_entries.map((e) => (
              <StoredFileLine
                key={`${e.filename}-${e.sha256}`}
                entry={e}
                mode={mode}
              />
            ))}
          </ul>
        ) : (
          <p className="mt-1 text-xs leading-relaxed text-fg-faint">
            The checkable artefact is the report section itself —{" "}
            {ref.reportSection}. No file was stored for this ref, so
            there is nothing to download or open beyond the report.
          </p>
        )}
      </div>
      {refId === "E4" && obs?.boundary_tx_hash ? (
        <div className="border-t border-line pt-3">
          <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
            Boundary transaction
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-1 font-mono text-xs break-all">
            <a
              href={solscanTxUrl(obs.boundary_tx_hash)}
              target="_blank"
              rel="noreferrer"
              className="text-accent underline-offset-4 hover:underline"
            >
              {shortAddress(obs.boundary_tx_hash, 10, 10)}
              <ExternalLink className="ml-1 inline size-3" aria-hidden />
            </a>
            <CopyButton value={obs.boundary_tx_hash} />
          </p>
        </div>
      ) : null}
      {refId === "E3" && obs ? (
        <div className="border-t border-line pt-3">
          <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
            Selected measured pool
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-1 font-mono text-xs break-all">
            <a
              href={solscanAccountUrl(obs.pool)}
              target="_blank"
              rel="noreferrer"
              className="text-accent underline-offset-4 hover:underline"
            >
              {shortAddress(obs.pool, 8, 8)}
              <ExternalLink className="ml-1 inline size-3" aria-hidden />
            </a>
            <CopyButton value={obs.pool} />
          </p>
        </div>
      ) : null}
      <div className="border-t border-line pt-3">
        <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
          What it does not establish
        </p>
        <p className="mt-1 text-sm leading-relaxed text-fg-muted">
          {ref.doesNotEstablish}
        </p>
      </div>
      <button
        type="button"
        onClick={onBack}
        className="text-sm text-accent underline-offset-4 hover:underline"
      >
        ← Back to Evidence index
      </button>
    </div>
  );
}
