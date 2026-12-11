/**
 * ReportView — the investigation spine (Sections A–F), rendered from
 * the engine's structured JSON report. No logic is re-derived and no
 * figure is invented; missing fields render "Unknown", never zero.
 *
 * Investigation order: A Overview → B Liquidity and pools → D
 * Trading activity → C Holders and distribution → E Wallet
 * relationships → F Evidence and verification. The section rail
 * governs navigation without splitting one investigation into
 * disconnected pages. (D sits before C: the order follows the
 * investigation, not the alphabet; the letters are stable
 * identifiers.)
 *
 * Source separation (founder, CoinGecko centrality, 4 Dec 2026):
 * market observations (pool discovery, identity metadata, trading
 * figures) are CoinGecko-sourced and are labelled with their
 * provenance and check timestamp, stated as cached data from the
 * stored report — never presented as live. The boundary-liquidity
 * measurement and walk evidence are independently verified on-chain
 * evidence and are labelled as such; the two sources are never
 * blurred into a single undifferentiated figure.
 *
 * Verdict/Evidence: `mode` gates the added detail only. Verdict
 * shows every finding with its classification, coverage limit, and
 * evidence ref. Evidence adds addresses, walk counts, transaction
 * detail, methodology, and the evidence explorer in place.
 * Findings, classifications, conclusions, unknowns, and the verdict
 * are identical in both modes; Evidence never upgrades confidence.
 * The mode values stay "understand" | "verify"; only the
 * user-facing labels are "Verdict" and "Evidence" (founder,
 * 6 Dec 2026).
 *
 * Sections are clearly labelled and separated: each carries a
 * one-line plain-English description of what it shows, so a reader
 * always knows what they are looking at. Words where words belong
 * (verdict, findings, reasons, unknowns); graphs where graphs
 * belong (pools, activity, coverage) — never a graph where words
 * belong.
 */

"use client";

import { Fragment, useMemo, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import * as Tabs from "@radix-ui/react-tabs";
import {
  ArrowLeftRight,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  Info,
  Minus,
  XCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { CopyButton } from "@/components/CopyButton";
import { ShareInvestigation } from "@/components/ShareInvestigation";
import {
  Button,
  ClassificationPill,
  CopyHashPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import { buildShareSummary } from "@/lib/share";
import {
  HolderDistributionChart,
  LiquidityPointChart,
  MeasuredPeriodChart,
  PoolComparisonChart,
  PriceHistoryChart,
  WalletFlowsDemo,
  COVERAGE_CAPTION,
} from "@/components/PoolCharts";
import {
  EvidenceIndex,
  type EvidenceRefId,
} from "@/components/EvidenceIndex";
import AdversarialSection from "@/components/AdversarialSection";
import DisagreementSection from "@/components/DisagreementSection";
import { ExecutabilitySection } from "@/components/ExecutabilitySection";
import { InvestigationMap } from "@/components/InvestigationMap";
import { RelationshipGraph } from "@/components/RelationshipGraph";
import { UnknownsPanel } from "@/components/UnknownsPanel";
import {
  ClaimFreshness,
  FindingFreshness,
  FreshnessLegend,
} from "@/components/FreshnessLabel";
import { resolveEvidenceAsOf } from "@/lib/freshness";
import {
  LAUNCHLAB_NOT_APPLICABLE,
  attestedMigrationLinks,
  launchedOnPumpFun,
  lineageSentence,
} from "@/lib/launchpad";
import type {
  CheckReport,
  DiscoveredPool,
  EvidenceEntry,
  HolderCensus,
  Investigation,
  LiquidityObservation,
  MarketSummary,
  StructuredFinding,
  TransferTrace,
  TransferTraceEvent,
} from "@/lib/types";
import { INSUFFICIENT_EVIDENCE, isPlainLanguageSummary } from "@/lib/types";
import {
  formatBoundaryLiquidity,
  formatGeneratedAt,
  formatInt,
  formatPct,
  formatUnixSeconds,
  formatUsd,
  formatUtc,
  formatUtcShort,
  humanizeReasonCode,
  jupiterTokenUrl,
  shortAddress,
  solscanAccountUrl,
  solscanBlockUrl,
  solscanTxUrl,
} from "@/lib/format";
import {
  JOB_INVESTIGATION_ID,
  SEEDED_JOB_INVESTIGATION_ID,
} from "@/lib/constants";
import { cn } from "@/lib/utils";
/* Beginner readability (slice 1): the plain-language layer —
   glossary definitions and "so what" lines derived from this
   report. It explains the SAME findings; it never changes them. */
import {
  AUDIENCE_MODE_STORAGE_KEY,
  deriveGist,
  parseAudienceMode,
  type AudienceMode,
  findingLabelDefinitions,
  hasHolderCensus,
  hasOwnerScan,
  hasTransferTrace,
  hasLargestAccounts,
  kpiPlainLines,
  limitationPlainLine,
  plainLine,
  soWhatForFinding,
  soWhatForKpi,
  soWhatForSection,
  soWhatForVerdict,
  splitSummaryParagraphs,
} from "@/lib/plainLanguage";

export type WorkspaceMode = "understand" | "verify";

/**
 * Liquidity classification tag: EXACT wears amber (the accent);
 * PARTIAL wears the warning amber. UNKNOWN is grey and NEVER red.
 * APPROXIMATE and UNAVAILABLE render neutral.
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

/** Route 1: a raw token-unit amount in whole tokens, using the
 *  mint decimals when known; raw units when they are not. */
function formatTokenAmount(
  amountRaw: number,
  decimals: number | null,
): string {
  if (decimals === null || !Number.isFinite(decimals)) {
    return `${formatInt(amountRaw)} raw units`;
  }
  const units = amountRaw / 10 ** decimals;
  return units.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/**
 * Identity confidence renders neutral — grey hairline, no colour.
 * UNRESOLVED is an unknown, never an error, so it never wears red.
 */
/** R1 direction statement (founder D1): the one direction signal
 *  of the unified conclusion, in one plain-English sentence —
 *  the same three sentences D4's lean carried. Rendered from
 *  `direction`; the served conclusion carries no separate `lean`
 *  key. */
function directionStatement(
  direction: "towards_risk" | "away_from_identified_risk" | "not_established" | string,
): string {
  if (direction === "towards_risk") return "The evidence leans towards risk.";
  if (direction === "away_from_identified_risk")
    return "The evidence leans away from the identified risk.";
  return "The direction cannot yet be established.";
}

function ConfidenceBadge({ confidence }: { confidence: string | null }) {
  return <Badge variant="muted">{confidence ?? "Unknown"}</Badge>;
}

/**
 * Finding-level tag: OBSERVED wears blue (§5.2 evidence table, §9
 * C5); UNKNOWN wears grey and never red (§4 note, fixes G16);
 * INFERRED wears violet (§9 C5: "violet reserved for data-only use
 * (INFERRED tag)"); the shared Badge carries the violet variant
 * (R-39). VERIFIED wears the semantic verified token (founder
 * decision, 4 Dec 2026 — Badge variant "verified", --color-verified
 * aliases the existing --color-ok; evidence checked against its
 * stated source/methodology, not a guarantee of the interpretation).
 * F2 renders VERIFIED through that same shared Badge (not a local
 * span) so every VERIFIED tag in the app resolves to --color-ok
 * through one component.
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
 * Spine section shell: letter + title + state badge, hairline
 * beneath, the question the section answers as its lead line, plus
 * a one-line plain-English description of what the section shows
 * (founder, 6 Dec 2026 — a reader always knows what they are
 * looking at). Sections are separated by a stronger hairline and
 * wider rhythm than the rows inside them (depth by rhythm, not cards).
 * `legacyAnchor` keeps the AppShell function-code contract
 * (#des #mkt #pools #liq #evid) working against the new spine ids.
 */
function SpineSection({
  id,
  letter,
  title,
  question,
  description,
  soWhat,
  state,
  legacyAnchor,
  walkthrough,
  children,
}: {
  id: string;
  letter: string;
  title: string;
  /** The question this section answers — its lead line. */
  question?: string;
  /** One line, plain English: what this section shows. */
  description?: string;
  /** Plan §3.4: the section "so what" line, directly beneath the
   *  description, in both modes. It explains the same section; it
   *  never changes the findings. */
  soWhat?: string;
  state?: React.ReactNode;
  legacyAnchor?: string;
  walkthrough?: "identify" | "explore" | "interpret" | "verify";
  children: React.ReactNode;
}) {
  return (
    <section
      id={id}
      aria-label={title}
      data-walkthrough={walkthrough}
      className="min-w-0 scroll-mt-24 border-t border-line-strong pt-5"
    >
      {legacyAnchor ? <span id={legacyAnchor} className="sr-only" /> : null}
      <div className="flex items-baseline justify-between gap-4 border-b border-line pb-2">
        <h2 className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-fg">
          <span className="font-mono text-xs font-semibold tracking-widest text-accent">
            {letter} —
          </span>
          <span className="text-sm font-semibold tracking-tight">
            {title}
          </span>
          {state}
        </h2>
      </div>
      {question ? (
        <p className="pt-3 text-[15px] font-medium leading-snug text-fg">
          {question}
        </p>
      ) : null}
      {description ? (
        <p className="pt-2 text-xs leading-relaxed text-fg-muted">
          {description}
        </p>
      ) : null}
      {soWhat ? (
        <p className="pt-2 text-xs leading-relaxed text-fg-muted">
          {soWhat}
        </p>
      ) : null}
      <div className="space-y-6 pt-4">{children}</div>
    </section>
  );
}

/** One terminal rowline: muted label left, value right. `note` is
 *  a plain-language line directly beneath the row it explains
 *  (plan §2 rendering rule) — it sits inside the row's flex box
 *  as a full-width wrap so the row separators are untouched. */
function Rowline({
  label,
  stack,
  note,
  children,
}: {
  label: string;
  stack?: boolean;
  note?: React.ReactNode;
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
      {note ? (
        <p className="w-full text-xs leading-relaxed text-fg-faint">
          {note}
        </p>
      ) : null}
    </div>
  );
}

type FindingLevel = "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";

interface Finding {
  level: FindingLevel;
  title: string;
  body: string;
  evidence?: React.ReactNode;
  /** Plan §3.3: the "so what" line under this finding, in both
   *  modes. The engine's own structured findings carry none — that
   *  list is shown verbatim. */
  soWhat?: string;
  /** Freshness (Insight 01, mount M2-local): the recorded
   *  observation time behind this finding, threaded through at
   *  construction by the mount — boundary liquidity resolves its
   *  evidence refs against the ledger; trading / pool-set /
   *  identity use the recorded check time `generatedAt`;
   *  originality uses `report.creator?.observed_at_utc`;
   *  unmeasured findings pass null ("Freshness unknown").
   *  `undefined` means the mount supplies no time (the engine
   *  findings list, which mounts its own FindingFreshness node
   *  instead) — no label renders. */
  observedAt?: string | null;
}

/** One finding row of the numbered table: number, level tag, title,
 *  body, and its evidence inline — no finding needs a tab-hunt. */
function FindingRow({
  index,
  level,
  title,
  body,
  evidence,
  soWhat,
  observedAt,
  freshness,
}: Finding & { index: number; freshness?: React.ReactNode }) {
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
      {soWhat && (
        <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
          {soWhat}
        </p>
      )}
      {evidence && (
        <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          {evidence}
          {/* Freshness beside the evidence refs (Insight 01,
              mount M2): the locally-derived findings carry their
              time as `observedAt`; the engine findings list passes
              its FindingFreshness node as `freshness`. Exactly one
              of the two is set for any row. */}
          {observedAt !== undefined ? (
            <ClaimFreshness observedAt={observedAt} />
          ) : (
            freshness
          )}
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

/** M-08: one evidence ref from an engine structured finding. A
 *  bare pool address links to its Solscan account; anything else
 *  (e.g. an "evidence … sha256 …" artifact ref) renders as plain
 *  mono text — the ref is the engine's, never reworded.
 *  Beginner readability (slice 3, plan §6.2): the sha256 hash is
 *  Evidence-only detail, like the §F file list and the §D detail
 *  panel. In Understand mode an artifact ref renders as
 *  "evidence <filename>" with the hash value withheld; in
 *  Evidence mode the ref renders verbatim, hash included. The
 *  finding's label, subject, text, and limitation are identical
 *  in both modes — only the hash value is gated. */
const ARTIFACT_HASH = /\s+sha256\s+[0-9a-fA-F]{64}\b/;

function StructuredFindingRef({
  text,
  mode,
}: {
  text: string;
  mode: WorkspaceMode;
}) {
  const isAddress = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(text);
  if (!isAddress) {
    // Evidence-only detail: withhold the stored-file hash in
    // Understand mode. The filename stays, so the artifact is
    // still identifiable; the hash itself is shown in Evidence.
    const shown =
      mode === "understand" ? text.replace(ARTIFACT_HASH, "") : text;
    return <span className="font-mono text-xs break-all">{shown}</span>;
  }
  return (
    <EvidenceAnchor href={solscanAccountUrl(text)}>
      {shortAddress(text, 8, 8)}
    </EvidenceAnchor>
  );
}

/** M-08: the engine's own structured findings as Finding rows.
 *  The label is the engine's classification; anything outside the
 *  four known labels renders UNKNOWN rather than inventing a level.
 *  The limitation rides on the body, since it qualifies the
 *  finding. `mode` gates the evidence refs only (see
 *  StructuredFindingRef): the finding itself is verbatim in both
 *  modes. */
function structuredFindingToRow(
  f: StructuredFinding,
  mode: WorkspaceMode,
): Finding {
  const level: FindingLevel =
    f.label === "VERIFIED" ||
    f.label === "OBSERVED" ||
    f.label === "INFERRED" ||
    f.label === "UNKNOWN"
      ? f.label
      : "UNKNOWN";
  return {
    level,
    title: f.subject ?? "Finding",
    body: f.limitation ? `${f.text} Limitation: ${f.limitation}` : f.text,
    evidence: (
      <>
        {f.evidence_refs.map((ref, i) => (
          <StructuredFindingRef key={i} text={ref} mode={mode} />
        ))}
      </>
    ),
  };
}

/** One walk-checklist row: label + yes / no / unknown / count.
 *  Evidence-only detail: the walk is methodology behind the EXACT
 *  classification, shown in Evidence mode. */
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
            {/* Neutral, not a failure: a negative walk fact is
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

/**
 * Liquidity observation. Verdict shows the figure, its EXACT
 * classification, the rules version, and the limitation line.
 * Evidence adds the walk checklist, the boundary transaction, the
 * side gap, and the classification reasons — the supporting detail
 * behind the same finding, never a stronger claim.
 */
function LiquidityObservationView({
  obs,
  mode,
}: {
  obs: LiquidityObservation;
  mode: WorkspaceMode;
}) {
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
              Boundary liquidity · on-chain measurement
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-2 font-mono text-2xl text-fg tabular-nums">
              {formatBoundaryLiquidity(
                obs.boundary_liquidity_usd,
                obs.classification,
              )}
              <ClassificationBadge classification={obs.classification} />
            </p>
            <p className="mt-1 text-xs text-fg-faint">
              {obs.horizon_iso
                ? `T = ${formatUtc(obs.horizon_iso)} (creation+24h)`
                : "T unknown"}{" "}
              · Route C · rules{" "}
              {obs.classification_version ?? "Unknown"}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-fg-faint">
              Independently verified on-chain evidence (E4) — the
              boundary transaction and the vault walk. Not a CoinGecko
              figure.
            </p>
          </div>
          {/* Route 2 narrow: current liquidity for this same pool —
              a point-in-time OBSERVED read of the vault balances
              now. Shown in BOTH modes with the same figure,
              classification and wording as the report; never
              merged into the boundary figure above. A missing or
              failed read is visibly unknown, never zero-filled. */}
          <div>
            <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
              Current liquidity · point-in-time read
            </p>
            {!obs.current_liquidity ? (
              <p className="mt-1 text-xs leading-relaxed text-fg-faint">
                Not read for this investigation — no current
                vault-balance read ran, so there is no current figure
                to report.
              </p>
            ) : "error" in obs.current_liquidity ? (
              <p className="mt-1 text-xs leading-relaxed text-fg-faint">
                Unknown — {obs.current_liquidity.error}. No partial
                figure is reported.
              </p>
            ) : (
              <>
                <p className="mt-1 flex flex-wrap items-center gap-2 font-mono text-2xl text-fg tabular-nums">
                  {obs.current_liquidity.liquidity_usd != null ? (
                    formatUsd(obs.current_liquidity.liquidity_usd)
                  ) : (
                    <>
                      {formatTokenAmount(
                        obs.current_liquidity.sol_amount,
                        obs.current_liquidity.sol_decimals,
                      )}{" "}
                      SOL ·{" "}
                      {formatTokenAmount(
                        obs.current_liquidity.token_amount,
                        obs.current_liquidity.token_decimals,
                      )}{" "}
                      {obs.current_liquidity.token_symbol ??
                        "token units"}
                    </>
                  )}
                  <FindingLevelTag level="OBSERVED" />
                </p>
                <p className="mt-1 text-xs leading-relaxed text-fg-faint">
                  {obs.current_liquidity.liquidity_usd != null
                    ? `${formatTokenAmount(
                        obs.current_liquidity.sol_amount,
                        obs.current_liquidity.sol_decimals,
                      )} SOL · ${formatTokenAmount(
                        obs.current_liquidity.token_amount,
                        obs.current_liquidity.token_decimals,
                      )} ${obs.current_liquidity.token_symbol ?? "token units"}`
                    : "Native balances only — no USD total could be computed"}
                  {obs.current_liquidity.observed_at_utc
                    ? ` · observed ${formatUtc(obs.current_liquidity.observed_at_utc)}`
                    : ""}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-fg-faint">
                  {obs.current_liquidity.liquidity_usd != null
                    ? "This is the liquidity now, not the boundary liquidity above — a single point-in-time read, not EXACT under Route C rules."
                    : `No USD total: ${obs.current_liquidity.unpriced_reason ?? "a price was not available"}. Never presented as a USD figure.`}
                </p>
              </>
            )}
          </div>
          {/* M-09: the BEI on-chain locators (BEI-2026-12-04-01).
              The boundary slot, block time, and vault addresses
              were carried in the report for the UI to show and
              link — and never shown. Beginner readability (slice
              3, plan §6.2): Evidence only. In Understand mode the
              locator rows are hidden; the boundary transaction
              link below stays visible in both modes. A missing
              locator is omitted, never zero-filled. */}
          {mode === "verify" &&
            (obs.boundary_slot != null ||
              obs.boundary_block_time != null ||
              obs.sol_vault ||
              obs.token_vault) && (
            <div>
              <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
                On-chain locator
              </p>
              <dl className="mt-1 space-y-1 text-xs leading-relaxed text-fg-muted">
                {obs.boundary_slot != null && (
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <dt className="shrink-0 text-fg-faint">Boundary slot</dt>
                    <dd>
                      <a
                        href={solscanBlockUrl(obs.boundary_slot)}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-accent underline-offset-4 hover:underline"
                      >
                        {formatInt(obs.boundary_slot)}
                      </a>
                    </dd>
                  </div>
                )}
                {obs.boundary_block_time != null && (
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <dt className="shrink-0 text-fg-faint">Block time</dt>
                    <dd className="font-mono">
                      {formatUnixSeconds(obs.boundary_block_time)}
                    </dd>
                  </div>
                )}
                {obs.sol_vault && (
                  <div className="flex flex-wrap items-center gap-x-2">
                    <dt className="shrink-0 text-fg-faint">SOL vault</dt>
                    <dd className="flex flex-wrap items-center gap-1">
                      <a
                        href={solscanAccountUrl(obs.sol_vault)}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-accent break-all underline-offset-4 hover:underline"
                      >
                        {shortAddress(obs.sol_vault, 8, 8)}
                      </a>
                      <CopyButton value={obs.sol_vault} />
                    </dd>
                  </div>
                )}
                {obs.token_vault && (
                  <div className="flex flex-wrap items-center gap-x-2">
                    <dt className="shrink-0 text-fg-faint">Token vault</dt>
                    <dd className="flex flex-wrap items-center gap-1">
                      <a
                        href={solscanAccountUrl(obs.token_vault)}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-accent break-all underline-offset-4 hover:underline"
                      >
                        {shortAddress(obs.token_vault, 8, 8)}
                      </a>
                      <CopyButton value={obs.token_vault} />
                    </dd>
                  </div>
                )}
              </dl>
            </div>
          )}
          {/* §3 audit: the boundary transaction is the evidence
              behind the EXACT finding, so its explorer link is
              visible in BOTH modes — Verify adds the walk checklist
              and classification reasons, never the sole support. */}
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
          {mode === "verify" ? (
            <>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm sm:grid-cols-3">
                <div>
                  <dt className="text-xs text-fg-faint">Data quality</dt>
                  <dd className="font-medium">
                    {obs.data_quality ?? "Unknown"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-fg-faint">Horizon T</dt>
                  <dd
                    className="font-mono text-xs break-all"
                    title={obs.horizon_iso ?? undefined}
                  >
                    {obs.horizon_iso
                      ? formatUtcShort(obs.horizon_iso)
                      : "Unknown"}
                  </dd>
                </div>
              </dl>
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
                {/* Beginner readability (glossary render coverage):
                    "LP event" needs its plain line beside the row.
                    This list is Evidence only, as are the terms. */}
                <li className="py-1.5 text-xs leading-relaxed text-fg-muted">
                  LP event: {plainLine("LP event")}
                </li>
                <WalkCheck
                  label="Unknown events"
                  value={obs.unknown_event_count}
                />
                <li className="flex items-center justify-between gap-3 py-1.5 text-sm">
                  <span className="text-fg-muted">Side gap</span>
                  <span className="text-xs font-medium tabular-nums text-fg">
                    {formatPct(obs.side_gap_pct)}
                  </span>
                </li>
                {/* Beginner readability (glossary render coverage):
                    "Side gap" needs its plain line beside the row.
                    This list is Evidence only, as is the term. */}
                <li className="py-1.5 text-xs leading-relaxed text-fg-muted">
                  Side gap: {plainLine("Side gap")}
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
            </>
          ) : null}
          {obs.limitation && (
            <>
              <p className="text-xs leading-relaxed text-fg-muted">
                Limitation: {obs.limitation}
              </p>
              {/* Audit 7.10: the limitation is the most important
                  sentence for trust and the hardest to read. The
                  plain line is derived from the observation's own
                  walk fields, never from parsing the text. */}
              {limitationPlainLine(obs) && (
                <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                  {limitationPlainLine(obs)}
                </p>
              )}
            </>
          )}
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

/* Demo vs seeded JOB records (ids in lib/constants): the demo
 *  record (7d9b7560…, generated 10 Dec 2026) is a genuine stored
 *  investigation; only the retired 3 Dec record (aa440eb7…) is the
 *  seeded prototype replay. The header notice below says which is
 *  which, with the date derived from the record itself. */

/**
 * Spec §6.1.3 — the Radix Tabs segmented control that replaces the
 * old Verdict/Evidence mode toggle. Tab values are "verdict" |
 * "evidence"; the mode values stay "understand" | "verify".
 * `data-feature-walkthrough="verify-mode"` preserves the
 * walkthrough anchor the old toggle carried.
 */
export function VerdictEvidenceTabs({
  mode,
  onModeChange,
}: {
  mode: WorkspaceMode;
  onModeChange: (mode: WorkspaceMode) => void;
}) {
  const value = mode === "verify" ? "evidence" : "verdict";
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <Tabs.Root
        value={value}
        onValueChange={(v) =>
          onModeChange(v === "evidence" ? "verify" : "understand")
        }
        data-feature-walkthrough="verify-mode"
      >
        <Tabs.List
          aria-label="Verdict or Evidence"
          className="inline-flex items-center rounded-[var(--radius-control)] border border-border bg-surface p-1"
        >
          <Tabs.Trigger
            value="verdict"
            className="rounded-[6px] px-4 py-1.5 text-sm font-medium text-muted transition-colors data-[state=active]:bg-ground data-[state=active]:text-ink data-[state=active]:border data-[state=active]:border-border-strong cursor-pointer"
          >
            Verdict
          </Tabs.Trigger>
          <Tabs.Trigger
            value="evidence"
            className="rounded-[6px] px-4 py-1.5 text-sm font-medium text-muted transition-colors data-[state=active]:bg-ground data-[state=active]:text-ink data-[state=active]:border data-[state=active]:border-border-strong cursor-pointer"
          >
            Evidence
          </Tabs.Trigger>
        </Tabs.List>
      </Tabs.Root>
      <p className="text-xs text-faint">
        Evidence adds detail. It never changes a finding, a
        classification, or the verdict.
      </p>
    </div>
  );
}

/** Tone for an inline classification badge in verdict prose. */
function classificationTone(
  word: string,
): "exact" | "partial" | "neutral" {
  if (word === "EXACT" || word === "VERIFIED") return "exact";
  if (word === "PARTIAL" || word === "APPROXIMATE" || word === "MEDIUM")
    return "partial";
  return "neutral";
}

/**
 * Render the engine's verdict reason, turning cited
 * classification words (EXACT, PARTIAL, …) into inline
 * ClassificationPill badges. The wording is the engine's, never
 * reworded; only the cited words gain a badge.
 */
function ReasonWithPills({ text }: { text: string }) {
  const parts = text.split(
    /\b(EXACT|APPROXIMATE|PARTIAL|MEDIUM|UNKNOWN|OBSERVED|VERIFIED|INFERRED|UNAVAILABLE)\b/g,
  );
  return (
    <>
      {parts.map((part, i) =>
        /^(EXACT|APPROXIMATE|PARTIAL|MEDIUM|UNKNOWN|OBSERVED|VERIFIED|INFERRED|UNAVAILABLE)$/.test(
          part,
        ) ? (
          <ClassificationPill
            key={i}
            label={part}
            tone={classificationTone(part)}
            className="mx-0.5 align-middle"
          />
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  );
}

/**
 * L6 three honest states (readability programme) — what the report
 * actually says about risk, derived only from the verdict and the
 * §10 risk facts already in the report. No tier, no score, no
 * recommendation; each state is stated as a fact, or as explicitly
 * not established:
 * (a) evidence of risk — a §10 fact that bears on risk;
 * (b) absence of detected risk — the checks ran, nothing found;
 * (c) insufficient evidence — the INSUFFICIENT EVIDENCE verdict.
 * The conclusion block renders all three; the Risk-relevant facts
 * section reuses the same three states (its not-recorded branch
 * states (a) in its own short form, since that paragraph already
 * gives the §10 reason), so the two places cannot drift apart.
 */
function threeRiskStates(report: CheckReport): {
  evidenceOfRisk: string;
  absenceOfDetectedRisk: string;
  insufficientEvidence: string;
} {
  const facts = report.risk_facts;
  const factCount = Array.isArray(facts) ? facts.length : null;
  const evidenceOfRisk =
    factCount !== null && factCount > 0
      ? `${factCount} risk-relevant fact${factCount === 1 ? " is" : "s are"} recorded in the Risk-relevant facts section below. Each is stated as a fact — what was measured — not as a risk level.`
      : factCount === 0
        ? "None recorded — this investigation recorded no risk-relevant facts."
        : "None recorded — this investigation predates the risk-relevant facts section (§10), so no risk fact is available from this record.";
  const insufficient = report.verdict === INSUFFICIENT_EVIDENCE;
  const absenceOfDetectedRisk = insufficient
    ? "Not established — the verdict is INSUFFICIENT EVIDENCE, so absence of detected risk cannot be claimed from the checks that ran."
    : "The checks that ran drew no risk conclusion — nothing they measured establishes risk, and nothing establishes safety.";
  const insufficientEvidence = insufficient
    ? "Applies — this report's verdict is INSUFFICIENT EVIDENCE. The checks that ran did not establish enough to support a reliable overall assessment."
    : "Does not apply — this report's verdict is not INSUFFICIENT EVIDENCE.";
  return { evidenceOfRisk, absenceOfDetectedRisk, insufficientEvidence };
}

/**
 * Report header — the overview line plus the verdict as a status line.
 * One ruled sentence (identity · boundary liquidity · first-24h
 * volume · trades · pools), then the engine verdict verbatim with
 * its reason in plain text. No banner, no tinted card, no KPI strip,
 * no metric tiles: a figure without its qualifier and as-of is a bug,
 * and a banner would give a non-verdict the visual weight of a
 * verdict. A provenance line keeps the two sources apart: market
 * observations are CoinGecko (cached), the liquidity measurement is
 * verified on-chain.
 */

/** L3 next steps (readability programme, Phase 1) — the §9 list
 *  serialised by build_report as `next_steps`: Markdown bullets
 *  "- <step>[ Blocker: <blocker>]". The field is absent on records
 *  completed before it was added; those yield no steps, never a
 *  made-up one. The split is on the first " Blocker: " — the step
 *  templates never contain it before the separator, and blocker
 *  text after it is kept verbatim. `CheckReport` does not declare
 *  the field (types.ts is outside this lane), so it is read
 *  defensively and validated as strings. */
function nextStepsOf(report: CheckReport): {
  step: string;
  blocker: string | null;
}[] {
  const raw = (report as unknown as { next_steps?: unknown }).next_steps;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((item): item is string => typeof item === "string")
    .map((bullet) => {
      const text = bullet.startsWith("- ") ? bullet.slice(2) : bullet;
      const at = text.indexOf(" Blocker: ");
      if (at < 0) return { step: text, blocker: null };
      return {
        step: text.slice(0, at),
        blocker: text.slice(at + " Blocker: ".length),
      };
    })
    .filter(({ step }) => step.trim().length > 0);
}

export function ReportHeader({
  investigation,
  mode,
  onModeChange,
}: {
  investigation: Investigation;
  mode: WorkspaceMode;
  onModeChange: (mode: WorkspaceMode) => void;
}) {
  const report: CheckReport | null = investigation.report;
  /* Hooks first (before the null return): the copy-summary state
     and the share URL/summary memos. */
  const [summaryCopied, setSummaryCopied] = useState(false);
  /* Beginner / Professional (founder, 11 Dec 2026): Beginner is
     the default — plain words, the gist first, blind spots, next
     step. Professional opens the full detail (same evidence,
     classifications, figures, methodology). The preference is
     remembered in localStorage only — no account, no backend. */
  const storedAudience = useSyncExternalStore(
    (onChange) => {
      window.addEventListener("storage", onChange);
      return () => window.removeEventListener("storage", onChange);
    },
    () => {
      try {
        return parseAudienceMode(
          window.localStorage.getItem(AUDIENCE_MODE_STORAGE_KEY),
        );
      } catch {
        return "beginner" as AudienceMode;
      }
    },
    () => "beginner" as AudienceMode,
  );
  const [audienceOverride, setAudienceOverride] =
    useState<AudienceMode | null>(null);
  const audience = audienceOverride ?? storedAudience;
  const setAudience = (next: AudienceMode) => {
    setAudienceOverride(next);
    try {
      window.localStorage.setItem(AUDIENCE_MODE_STORAGE_KEY, next);
      document.documentElement.setAttribute("data-audience", next);
    } catch {
      // Storage unavailable: the toggle still works for this visit.
    }
  };
  const url = useMemo(
    () =>
      typeof window === "undefined"
        ? ""
        : `${window.location.origin}/investigations/${investigation.investigation_id}`,
    [investigation.investigation_id],
  );
  const summary = useMemo(
    () => buildShareSummary(investigation, url),
    [investigation, url],
  );
  if (!report) return null;

  const identity = report.identity;
  const tokenName = identity.name ?? "Unknown token";
  const tokenSymbol = identity.symbol ?? null;
  const isSeededJob =
    investigation.investigation_id === SEEDED_JOB_INVESTIGATION_ID;
  const isDemoJob =
    investigation.investigation_id === JOB_INVESTIGATION_ID;
  const pools = identity.pools ?? [];
  // Select a pool only when its own candidate has a usable, classified
  // observation. Candidate order is not evidence and array position
  // must never attach a measurement to a different pool.
  const measuredPair = report.liquidity_observations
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
    );
  const selectedPool = measuredPair?.pool ?? pools.find((pool) => pool.measurable_candidate) ?? null;
  const generatedAt = report.generated_at_utc;
  const market = report.market.find((item) =>
    selectedPool ? item.pool === selectedPool.address : false,
  ) ?? null;
  const liquidity = measuredPair?.observation ?? null;
  /* KPI derivations — every figure comes from this report; a
     missing figure renders "Unknown", never zero, never invented. */
  const measuredCount = new Set(
    report.liquidity_observations
      .filter(
        (observation) =>
          !observation.error &&
          Boolean(observation.classification) &&
          observation.classification !== "UNAVAILABLE" &&
          observation.boundary_liquidity_usd !== null &&
          pools.some(
            (pool) =>
              pool.address === observation.pool &&
              pool.measurable_candidate,
          ),
      )
      .map((observation) => observation.pool),
  ).size;
  const volumeComplete = market?.volume_complete ?? false;

  async function copySummary() {
    try {
      await navigator.clipboard.writeText(summary);
      setSummaryCopied(true);
      setTimeout(() => setSummaryCopied(false), 1600);
    } catch {
      // Clipboard fallback silent
    }
  }

  /* KPI pill labels/tones, derived from the report's own
     classifications — never hardcoded JOB figures. */
  const confidence = identity.confidence ?? null;
  const identityPill = {
    label: confidence ? `${confidence} CONFIDENCE` : "UNKNOWN CONFIDENCE",
    tone: (confidence === "MEDIUM"
      ? "partial"
      : confidence === "HIGH"
        ? "exact"
        : "neutral") as "exact" | "partial" | "neutral",
  };
  const liquidityPill =
    liquidity?.classification === "EXACT"
      ? { label: "EXACT AT T", tone: "exact" as const }
      : liquidity?.classification === "APPROXIMATE"
        ? { label: "APPROXIMATE AT T", tone: "partial" as const }
        : liquidity?.classification
          ? { label: `${liquidity.classification} AT T`, tone: "neutral" as const }
          : { label: "UNKNOWN", tone: "neutral" as const };
  const volumePill = !market
    ? { label: "UNKNOWN", tone: "neutral" as const }
    : volumeComplete
      ? { label: "COMPLETE", tone: "neutral" as const }
      : { label: "PARTIAL \u00b7 LOWER BOUND", tone: "partial" as const };
  const coveragePill =
    market?.trade_count != null
      ? {
          label: volumeComplete
            ? `${formatInt(market.trade_count)} TRADES`
            : `${formatInt(market.trade_count)} TRADES \u00b7 PAGE-CAPPED`,
          tone: "neutral" as const,
        }
      : { label: "TRADES UNKNOWN", tone: "neutral" as const };
  /* Beginner readability (slice 1): the plain line beside each
     KPI term/pill and the "so what" line under each card — both
     derived from this report, never hardcoded. The cards keep
     their exact labels, figures, and pills. */
  const kpiPlain = kpiPlainLines(report);
  const kpiSoWhat = soWhatForKpi(report);
  const verdictSoWhat = soWhatForVerdict(report);
  /* L6 three honest states (readability programme) — what the
     report says about risk, derived from the verdict and the §10
     facts; rendered in the conclusion block below. */
  const riskStates = threeRiskStates(report);
  const gist = deriveGist(report);
  const liquidityContext =
    liquidity && selectedPool
      ? ` Measured in the ${programLabel(selectedPool.program)} pool ${shortAddress(selectedPool.address, 8, 8)}, at T (${formatUtcShort(liquidity.horizon_iso)}).`
      : null;
  const volumeCountParts: string[] = [];
  if (market && !volumeComplete && market.trade_count != null) {
    volumeCountParts.push(`${formatInt(market.trade_count)} trades`);
  }
  if (market && !volumeComplete && market.pages_fetched != null) {
    volumeCountParts.push(`${formatInt(market.pages_fetched)} pages`);
  }
  const volumeContext =
    market && !volumeComplete && market.volume_usd !== null
      ? `${volumeCountParts.length > 0 ? `${volumeCountParts.join(" across ")} — ` : ""}the page cap was reached, so this is a lower bound, not the full amount.`
      : null;
  /* L3 next steps: the report's own §9 list, when the record
     carries it (new records; older records render no block). */
  const nextSteps = nextStepsOf(report);

  return (
    /* F1: the header is a container (@container) so the KPI grid
       below can count columns by the column's own width, not the
       viewport — with the assistant rail open the column is
       ~688px at any desktop width. container-type: inline-size
       only; it creates no positioning context for fixed
       descendants, and the header holds none. */
    <div className="@container flex flex-col gap-4 sm:gap-6">
      {/* Row 1 — breadcrumb + action cluster. On phones it moves
          below the gist (visual order only; DOM order unchanged)
          so the Beginner gist is in the first screen. */}
      <div className="flex flex-wrap items-center justify-between gap-2 max-sm:order-6">
        <Link
          href="/"
          className="text-xs font-medium text-faint hover:text-ink"
        >
          &larr; New investigation
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" asChild className="max-md:h-10">
            <Link href={`/compare?a=${investigation.investigation_id}`}>
              <ArrowLeftRight className="h-4 w-4" aria-hidden />
              Compare
            </Link>
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void copySummary()}
            className="max-md:h-10"
          >
            {summaryCopied ? (
              <>
                <Check
                  className="h-4 w-4 text-chip-exact-text"
                  aria-hidden
                />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-4 w-4" aria-hidden />
                Copy summary
              </>
            )}
          </Button>
          <ShareInvestigation
            investigation={investigation}
            className="max-md:h-10"
          />
        </div>
      </div>

      {/* Row 2 — token title + symbol pill. */}
      <div className="flex flex-wrap items-center gap-2 max-sm:order-1">
        <h1 className="text-2xl sm:text-[28px] font-bold tracking-[-0.025em] text-ink">
          {tokenName}
        </h1>
        <ClassificationPill tone="neutral" label={tokenSymbol ?? "Unknown"} />
      </div>

      {/* Row 3 — mint, investigation ID, timestamp. Below the gist
          on phones (visual order only), still on the page. */}
      <div className="flex flex-wrap items-center gap-2 sm:mt-2.5 max-sm:order-4">
        <CopyHashPill
          value={report.mint}
          shortValue={shortAddress(report.mint, 8, 8)}
        />
        <CopyHashPill
          prefix="ID"
          value={investigation.investigation_id}
          shortValue={shortAddress(investigation.investigation_id, 8, 6)}
        />
        <span className="font-mono text-xs text-faint">
          Generated {formatGeneratedAt(generatedAt)}
        </span>
        {/* Freshness M1: the report-level label beside the
            Generated timestamp — the check time is the as-of for
            the report as a whole. */}
        <ClaimFreshness observedAt={generatedAt} />
      </div>

      {/* Freshness M1: the threshold, stated once per report.
          Below the gist on phones, still stated once. */}
      <div className="max-sm:order-5">
        <FreshnessLegend />
      </div>

      {/* Row 4 — demo / seeded-record notice (conditional). The
          seeded label applies only to the retired 3 Dec record;
          the demo record is a genuine investigation, shown from
          storage. The date is the record's own generated_at. */}
      {isSeededJob || isDemoJob ? (
        <p className="flex items-center gap-2.5 rounded-[var(--radius-control)] border border-chip-partial-border bg-chip-partial-bg px-3.5 py-2 text-xs text-chip-partial-text max-sm:order-2">
          <Info className="h-4 w-4 shrink-0" aria-hidden />
          <span>
            {isSeededJob ? (
              <>
                Seeded record — a prototype replay from{" "}
                {formatGeneratedAt(generatedAt)}, not a live
                investigation.
              </>
            ) : (
              <>
                Demo record — a genuine stored investigation from{" "}
                {formatGeneratedAt(generatedAt)}, not live.
              </>
            )}{" "}
            Nothing here is current market activity.
          </span>
        </p>
      ) : null}

      {/* KPI grid + Tabs + Verdict in one flex column (D1 fix,
          6 Dec 2026, founder Option C): on mobile ONLY the visual
          order is Tabs, Verdict, KPI — the Verdict must be above
          the fold at 390x844 — while the DOM order stays KPI,
          Tabs, Verdict, so desktop is unchanged. No duplicated
          Verdict card, no duplicate id="verdict". The wrapper's
          gap replaces the parent space-y-6 spacing between these
          three (the KPI grid's mt-6 is removed for the same
          reason), so desktop geometry is identical. */}
      <div className="flex flex-col gap-4 sm:gap-6 max-sm:order-3">
        {/* L1 conclusion block (readability programme, founder D0) —
            first and most prominent: the assessment, its meaning in
            plain English, the stance, confidence, and the main
            reasons with their evidence refs. Rendered only when the
            report carries a conclusion (the API derives it at serve
            time for older records); absence renders nothing, never
            a fallback conclusion. No order class: first in the DOM
            and first on mobile too (the KPI grid is order-3 there). */}
        {report.conclusion && (
          <SurfaceCard
            id="conclusion"
            /* F1 conclusion layout pass (readability programme,
               founder requirement 10 Dec 2026): the block's
               content, figures, wording and order of meaning are
               unchanged — only arrangement and breathing room.
               Each part is its own section with white space
               between it and the next (space-y-6 on the card,
               space-y-2 inside each part), and a hairline rule
               separates the headline assessment (summary) from
               the supporting detail, so the block reads as
               arranged sections, not a wall of dense text. */
            className="border-l-4 border-l-accent space-y-4 sm:space-y-6 p-4 sm:p-6"
          >
            <div className="flex flex-wrap items-center gap-2">
              <EyebrowLabel>
                {audience === "beginner" ? "The gist" : "Conclusion"}
              </EyebrowLabel>
              <ClassificationPill
                label={report.conclusion.assessment}
                tone="partial"
              />
            </div>
            {/* Beginner / Professional toggle: obvious on phone and
                desktop, Beginner by default, remembered locally.
                Both modes show the same evidence and conclusion;
                neither shows a score or a safe/scam tag. */}
            <div
              role="group"
              aria-label="Beginner or Professional"
              className="grid w-full grid-cols-2 border border-line-strong sm:inline-grid sm:w-auto"
            >
              {(
                [
                  { id: "beginner", label: "Beginner" },
                  { id: "professional", label: "Professional" },
                ] as const
              ).map((option) => {
                const active = audience === option.id;
                return (
                  <button
                    key={option.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setAudience(option.id)}
                    className={cn(
                      "min-h-12 touch-manipulation px-4 py-2 text-sm font-semibold select-none transition-colors duration-150 ease-out-strong active:scale-[0.98]",
                      active
                        ? "bg-accent text-accent-ink"
                        : "text-fg-muted hover:text-fg",
                    )}
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
            {audience === "beginner" && gist && (
              <div id="gist" className="space-y-2.5 sm:space-y-3">
                <p className="text-xl sm:text-2xl font-bold text-ink leading-snug">
                  {gist.headline}
                </p>
                <ul className="list-disc space-y-1 pl-5 text-[15px] sm:text-base leading-snug sm:leading-relaxed text-fg">
                  {gist.why.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
                <p className="text-[15px] sm:text-base leading-snug sm:leading-relaxed text-fg">
                  {gist.blindSpots}
                </p>
                <p className="text-[15px] sm:text-base font-semibold leading-snug sm:leading-relaxed text-ink">
                  {gist.nextStep}
                </p>
                <p className="text-sm leading-relaxed text-muted">
                  {gist.assessmentLine}
                </p>
              </div>
            )}
            {/* R6: a superseded conclusion never presents as
                authoritative, and a revised one says what changed
                and that the previous conclusion is preserved. */}
            {report.conclusion_superseded_by && (
              <p className="text-sm leading-relaxed text-muted">
                <span className="font-semibold text-ink">
                  Superseded:{" "}
                </span>
                a later investigation revised this conclusion on{" "}
                {report.conclusion_superseded_by.revised_at}
                {report.conclusion_superseded_by.current_assessment
                  ? ` — the current assessment is ${report.conclusion_superseded_by.current_assessment}`
                  : ""}
                . This conclusion is preserved as history.
              </p>
            )}
            {report.conclusion_revision?.changed && (
              <p className="text-sm leading-relaxed text-muted">
                <span className="font-semibold text-ink">
                  Updated from the previous investigation:{" "}
                </span>
                {report.conclusion_revision.changes.join(" ")} The
                previous conclusion is preserved in this
                report&rsquo;s conclusion history.
              </p>
            )}
            {/* Full detail, retained in both modes: folded for
                Beginner (the gist above is the lead), open for
                Professional. Same evidence, classifications,
                figures and methodology either way. */}
            <details open={audience === "professional"}>
              <summary className="cursor-pointer text-sm font-semibold text-ink">
                Full detail — same evidence, classifications and figures
              </summary>
              <div className="mt-6 space-y-6">
            {/* F1 sub-item (founder visual check, 10 Dec 2026):
                the Assessment paragraph rendered as one ~15-line
                bold wall. The summary's own sentences are now
                broken into short paragraphs (splitSummaryParagraphs,
                web/lib/plainLanguage.ts) with breathing room
                between them — same sentences, same order, same
                words; joining the paragraphs with a single space
                reproduces the summary exactly. */}
            <div className="space-y-3">
              {splitSummaryParagraphs(report.conclusion.summary).map(
                (para, i) => (
                  <p
                    key={i}
                    className="text-base sm:text-lg font-semibold text-ink leading-relaxed"
                  >
                    {para}
                  </p>
                ),
              )}
            </div>
            <hr className="border-border" />
            {/* F1 sub-item: Stance and Confidence are their own
                sections now, each a direct child of the card's
                space-y-6 rhythm — they no longer sit close together
                in one tight pair. Wording unchanged. */}
            <p className="text-sm leading-relaxed text-muted">
              <span className="font-semibold text-ink">Stance: </span>
              {report.conclusion.stance}
            </p>
            <p className="text-sm leading-relaxed text-muted">
              <span className="font-semibold text-ink">
                Confidence:{" "}
              </span>
              {report.conclusion.confidence.level}
              {" — "}
              {report.conclusion.confidence.basis}
            </p>
            {/* R1 unified conclusion (founder D1, 10 Dec 2026) —
                D4 subsumed into the one conclusion object: the
                direction, shown for all five outcomes, with the
                severity findings behind it, the reassuring
                findings, what the checks found nothing on, the
                coverage, and what would settle it. Rendered from
                `direction` — the served conclusion carries no
                separate `lean` key. No score, no risk tier. */}
            <div className="space-y-2">
              <EyebrowLabel>What the evidence suggests</EyebrowLabel>
              <p className="text-sm leading-relaxed text-muted">
                <span className="font-semibold text-ink">
                  {directionStatement(report.conclusion.direction)}
                </span>
              </p>
              {(report.conclusion.severity ?? []).length > 0 && (
                <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
                  {(report.conclusion.severity ?? []).map((finding) => (
                    <li key={finding.finding}>
                      <span className="font-semibold text-ink">
                        {finding.severity_class}:{" "}
                      </span>
                      {finding.finding}
                      {finding.evidence_refs.length > 0 && (
                        <span className="mt-1 block font-mono text-xs leading-relaxed text-faint">
                          Evidence: {finding.evidence_refs.join(" · ")}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {(report.conclusion.reassuring ?? []).length > 0 && (
                <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
                  {(report.conclusion.reassuring ?? []).map((item) => (
                    <li key={item.text}>
                      {item.text}
                      {item.evidence_refs.length > 0 && (
                        <span className="mt-1 block font-mono text-xs leading-relaxed text-faint">
                          Evidence: {item.evidence_refs.join(" · ")}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {(report.conclusion.found_nothing ?? []).length > 0 && (
                <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
                  {(report.conclusion.found_nothing ?? []).map((item) => (
                    <li key={item.text}>
                      {item.text} ({item.scope})
                      {item.evidence_refs.length > 0 && (
                        <span className="mt-1 block font-mono text-xs leading-relaxed text-faint">
                          Evidence: {item.evidence_refs.join(" · ")}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {report.conclusion.coverage && (
                <p className="text-sm leading-relaxed text-muted">
                  <span className="font-semibold text-ink">
                    Coverage:{" "}
                  </span>
                  {report.conclusion.coverage.pools_measured} of{" "}
                  {report.conclusion.coverage.pools_discovered} pools
                  measured; first-24h volume{" "}
                  {report.conclusion.coverage.volume_complete
                    ? "complete"
                    : "a partial lower bound"}
                  ; {report.conclusion.coverage.material_unknown_count}{" "}
                  material fact
                  {report.conclusion.coverage.material_unknown_count === 1
                    ? ""
                    : "s"}{" "}
                  unknown.
                </p>
              )}
              {(report.conclusion.unresolved ?? []).length > 0 && (
                <p className="text-sm leading-relaxed text-muted">
                  <span className="font-semibold text-ink">
                    What would settle it:{" "}
                  </span>
                  {(report.conclusion.unresolved ?? []).join("; ")}.
                </p>
              )}
            </div>
            {report.conclusion.meaning.established.length > 0 && (
              <div className="space-y-2">
                <EyebrowLabel>What was established</EyebrowLabel>
                <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
                  {report.conclusion.meaning.established.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </div>
            )}
            {report.conclusion.meaning.not_established.length > 0 && (
              <div className="space-y-2">
                <EyebrowLabel>What could not be established</EyebrowLabel>
                <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
                  {report.conclusion.meaning.not_established.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="space-y-2">
              <EyebrowLabel>Why caution is warranted</EyebrowLabel>
              <p className="text-sm leading-relaxed text-muted">
                {report.conclusion.meaning.why_caution}
              </p>
            </div>
            {report.conclusion.reasons.length > 0 && (
              <div className="space-y-2">
                <EyebrowLabel>Main reasons</EyebrowLabel>
                <ol className="list-decimal space-y-3 pl-5">
                  {report.conclusion.reasons.map((reason) => (
                    <li
                      key={reason.title}
                      className="text-sm leading-relaxed text-muted"
                    >
                      <span className="font-semibold text-ink">
                        {reason.title}
                      </span>
                      {": "}
                      {reason.detail}
                      {reason.evidence_refs.length > 0 && (
                        <span className="mt-1 block font-mono text-xs leading-relaxed text-faint">
                          Evidence: {reason.evidence_refs.join(" · ")}
                        </span>
                      )}
                    </li>
                  ))}
                </ol>
              </div>
            )}
            {/* L6 three honest states (readability programme) —
                what the report actually says about risk. No tier,
                no score, no recommendation: evidence of risk is a
                §10 fact stated as a fact; absence of detected risk
                is what the checks that ran found; insufficient
                evidence is the verdict. */}
            <div className="space-y-2">
              <EyebrowLabel>What the evidence says about risk</EyebrowLabel>
              <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
                <li>
                  <span className="font-semibold text-ink">
                    Evidence of risk:{" "}
                  </span>
                  {riskStates.evidenceOfRisk}
                </li>
                <li>
                  <span className="font-semibold text-ink">
                    Absence of detected risk:{" "}
                  </span>
                  {riskStates.absenceOfDetectedRisk}
                </li>
                <li>
                  <span className="font-semibold text-ink">
                    Insufficient evidence:{" "}
                  </span>
                  {riskStates.insufficientEvidence}
                </li>
              </ul>
            </div>
              </div>
            </details>
          </SurfaceCard>
        )}

        {/* The old L2 intro card is removed here (11 Dec 2026):
            the Beginner gist at the top of the conclusion card
            replaces it, so the report no longer says the same
            summary twice. deriveIntro still serves the assistant
            panel, where there is no report beside it. */}

        {/* 4-card KPI telemetry grid (#overview). Replaces the dense
            inline OVERVIEW paragraph. F1 (readability programme):
            the column count follows the COLUMN width, not the
            viewport — with the assistant rail open the column is
            ~688px at any desktop width, and four-across there made
            tall narrow cards (~163px) with much empty white space
            below short text. The ReportHeader root is a container
            (@container, below); two columns until the column
            itself reaches 960px, four only then. Cards hug their
            own content (items-start) instead of stretching to the
            tallest card in the row. */}
        <div
          id="overview"
          className="grid grid-cols-1 sm:grid-cols-2 @[960px]:grid-cols-4 items-start gap-3 max-sm:order-3"
        >
          <SurfaceCard>
            <EyebrowLabel>Identity</EyebrowLabel>
            <div className="text-lg font-semibold text-ink mt-1">
              {confidence ?? "Unknown"}
            </div>
            <ClassificationPill
              label={identityPill.label}
              tone={identityPill.tone}
              className="mt-2.5"
            />
            {kpiPlain.identity && (
              <p className="text-xs leading-relaxed text-fg-muted mt-2">
                {kpiPlain.identity}
              </p>
            )}
            {/* L2: the "so what" line is the finding's primary
                explanation, so it wears the primary text style
                (text-sm, text-muted); the plain term line above
                stays subordinate (text-xs, text-fg-muted). */}
            <p className="text-sm leading-relaxed text-muted mt-1">
              {kpiSoWhat.identity}
            </p>
          </SurfaceCard>
          <SurfaceCard>
            <EyebrowLabel>Boundary Liquidity</EyebrowLabel>
            <div className="tabular-data text-xl font-semibold text-ink mt-1">
              {liquidity?.boundary_liquidity_usd != null
                ? formatBoundaryLiquidity(
                    liquidity.boundary_liquidity_usd,
                    liquidity.classification,
                  )
                : "Unknown"}
            </div>
            <ClassificationPill
              label={liquidityPill.label}
              tone={liquidityPill.tone}
              className="mt-2.5"
            />
            {/* Beginner readability (glossary render coverage):
                the EXACT pill needs its plain line beside it. It
                renders only when the classification is EXACT — the
                term appears on the page only then. */}
            {liquidity?.classification === "EXACT" && (
              <p className="text-xs leading-relaxed text-fg-muted mt-2">
                EXACT: {plainLine("EXACT")}
              </p>
            )}
            {kpiPlain.liquidity && (
              <p className="text-xs leading-relaxed text-fg-muted mt-2">
                {kpiPlain.liquidity}
              </p>
            )}
            {/* L2: pool, venue and horizon inline on the "so what"
                line, from the same measured observation the figure
                above shows. Primary explanation style (text-sm,
                text-muted), as on the other KPI cards. */}
            <p className="text-sm leading-relaxed text-muted mt-1">
              {kpiSoWhat.liquidity}
              {liquidityContext}
            </p>
          </SurfaceCard>
          <SurfaceCard>
            <EyebrowLabel>First-24h Volume</EyebrowLabel>
            <div className="tabular-data text-xl font-semibold text-ink mt-1">
              {market?.volume_usd != null
                ? formatUsd(market.volume_usd)
                : "Unknown"}
            </div>
            <ClassificationPill
              label={volumePill.label}
              tone={volumePill.tone}
              className="mt-2.5"
            />
            {kpiPlain.volume && (
              <p className="text-xs leading-relaxed text-fg-muted mt-2">
                {kpiPlain.volume}
              </p>
            )}
            <p className="text-sm leading-relaxed text-muted mt-1">
              {kpiSoWhat.volume}
            </p>
            {/* L2 (L7 folded in): the volume context beside the
                figure — trades counted, pages fetched, page cap
                reached. Rendered only for a partial read; a
                complete read needs no lower-bound note. */}
            {volumeContext && (
              <p className="text-sm leading-relaxed text-muted mt-1">
                {volumeContext}
              </p>
            )}
          </SurfaceCard>
          <SurfaceCard>
            <EyebrowLabel>Pool Coverage</EyebrowLabel>
            <div className="tabular-data text-xl font-semibold text-ink mt-1">
              {measuredCount} / {pools.length} pools
            </div>
            <ClassificationPill
              label={coveragePill.label}
              tone={coveragePill.tone}
              className="mt-2.5"
            />
            {kpiPlain.coverage && (
              <p className="text-xs leading-relaxed text-fg-muted mt-2">
                {kpiPlain.coverage}
              </p>
            )}
            <p className="text-sm leading-relaxed text-muted mt-1">
              {kpiSoWhat.coverage}
            </p>
          </SurfaceCard>
        </div>

        {/* L4 coverage visual + timeline (readability programme) —
            after the KPI grid, before the Tabs/Verdict: the
            Investigation Map idea from the design reference, built
            only from this report's JSON (token → pools, 1 measured
            of 17; market window; wallet relationships where the
            evidence supports them; no LP identities). On mobile it
            sits after the KPI grid (max-sm:order-4), never before
            the Tabs/Verdict. */}
        <InvestigationMap report={report} className="max-sm:order-4" />

        {/* R2 (readability programme, Phase 2): the full visual
            relationship system — token → pools → venues → wallets
            → activity, navigable, every relationship labelled
            verified / inferred / unverified / unresolved with a
            route to its supporting evidence. Sits alongside L4's
            coverage visual, after the KPI grid. The conclusion
            block is untouched. */}
        <RelationshipGraph report={report} className="max-sm:order-4" />

        {/* Radix Tabs segmented control (spec §6.1 item 3): after the
            KPI grid, before the Verdict & Reason card. The Tabs are
            the only mode switch; the workspace `modeToggle` slot is
            gone (founder, 6 Dec 2026 — "Follow this strictly").
            D1: the Tabs move with the Verdict on mobile — they are
            the mode switch for the Verdict card, so they come first
            (max-sm:order-1). */}
        <div className="max-sm:order-1">
          <VerdictEvidenceTabs mode={mode} onModeChange={onModeChange} />
        </div>

        {/* Verdict & Reason card (#verdict). D1: second on mobile,
            directly after the Tabs (max-sm:order-2). */}
        <SurfaceCard
          id="verdict"
          className="border-l-4 border-l-accent space-y-4 max-sm:order-2"
        >
          <EyebrowLabel>Verdict</EyebrowLabel>
          <p className="text-base sm:text-lg font-semibold text-ink leading-snug">
            {report.verdict}
          </p>
          <hr className="border-border" />
          <EyebrowLabel>Reason</EyebrowLabel>
          <p className="text-sm leading-relaxed text-muted">
            <ReasonWithPills text={report.verdict_reason} />
          </p>
          {/* Beginner readability (slice 1): what the verdict does
              and does not mean, in plain language. The verdict and
              its reason are unchanged. */}
          <p className="text-xs leading-relaxed text-fg-muted">
            {verdictSoWhat}
          </p>
        </SurfaceCard>

        {/* L3 next steps (readability programme, Phase 1) — the
            §9 list, serialised into the report JSON by
            build_report. Each step names its blocker where the
            engine stated one; a step is a next investigation to
            run, never a measured finding. Rendered only when the
            report carries the list; absence renders nothing,
            never a made-up step. No map exists on this branch
            yet (L4) — the block sits after the verdict card, the
            position the mockup order (conclusion → KPIs → map →
            next steps) gives it once the map lands.
            max-sm:order-4 keeps it last on mobile (Tabs 1,
            Verdict 2, KPI grid 3). */}
        {nextSteps.length > 0 && (
          <SurfaceCard id="next-steps" className="space-y-4 max-sm:order-4">
            <EyebrowLabel>What should happen next</EyebrowLabel>
            <ol className="list-decimal space-y-3 pl-5">
              {nextSteps.map(({ step, blocker }) => (
                <li
                  key={step}
                  /* F1 D-F2-1: long pool addresses in a step must
                     break at 390px instead of overflowing the
                     card's right edge (the step-3 addresses
                     overflowed ~104px with no wrap or scroll).
                     break-words breaks only the over-long token;
                     normal words still wrap at spaces. */
                  className="text-sm leading-relaxed text-muted break-words"
                >
                  <span className="text-ink">{step}</span>
                  {blocker && (
                    <span className="mt-1 block text-xs leading-relaxed text-fg-muted">
                      Blocker: {blocker}
                    </span>
                  )}
                </li>
              ))}
            </ol>
          </SurfaceCard>
        )}
      </div>

      {/* Provenance, kept apart: market observations are CoinGecko
          (cached), the liquidity measurement is verified on-chain. */}
      <p className="text-xs leading-relaxed text-faint max-sm:order-7">
        Market observations (identity, pools, trading): CoinGecko,
        cached from the stored report. Boundary liquidity: verified
        on-chain (E4). The two sources are kept apart — a CoinGecko
        figure is never presented as on-chain evidence, and cached
        data is never presented as live.
      </p>
      {/* Audit 1.4: the provenance terms themselves need a plain
          line — CoinGecko, cached, verified on-chain, (E4). */}
      <p className="text-xs leading-relaxed text-fg-muted max-sm:order-8">
        In plain language: {plainLine("CoinGecko / market observation")}
      </p>
    </div>
  );
}

/** One market window, rendered from the engine's market summary.
 *  CoinGecko-sourced throughout: provenance + check timestamp on the
 *  finding, cached-ness stated. Current price / FDV / reserve are
 *  NOT shown — they describe the pool at check time, not history,
 *  and reserve is verified unreliable (see §F). */
function formatObservedPrice(value: string | null): string {
  if (value === null || value === "") return "Unknown";
  const n = Number(value);
  if (!Number.isFinite(n)) return "Unknown";
  if (n === 0) return "$0";
  if (Math.abs(n) < 0.0001) return `${n.toExponential(2)}`;
  return `${n.toLocaleString("en-US", {
    maximumFractionDigits: n < 1 ? 8 : 4,
  })}`;
}

function MarketSummaryView({
  m,
  pools,
  mode,
}: {
  m: MarketSummary;
  pools: DiscoveredPool[];
  mode: WorkspaceMode;
}) {
  const pool = pools.find((p) => p.address === m.pool) ?? null;
  return (
    <div className="space-y-4">
      <dl>
        <Rowline label="Pool" note={plainLine("Pool")}>
          <span className="font-mono text-xs break-all">
            <a
              href={solscanAccountUrl(m.pool)}
              target="_blank"
              rel="noreferrer"
              className="text-accent underline-offset-4 hover:underline"
            >
              {mode === "verify"
                ? m.pool
                : shortAddress(m.pool, 8, 8)}
            </a>
          </span>{" "}
          <CopyButton value={m.pool} />
        </Rowline>
        <Rowline
          label="Venue"
          note={pool?.quote_is_wsol ? plainLine("SOL-quote") : undefined}
        >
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
        <Rowline label="Current price">
          <span className="inline-flex flex-wrap items-center justify-end gap-2">
            <span className="font-mono tabular-nums">{formatObservedPrice(m.current_price_usd)}</span>
            <Badge variant="info">OBSERVED</Badge>
          </span>
        </Rowline>
        <Rowline label="Current FDV">
          <span className="inline-flex flex-wrap items-center justify-end gap-2">
            <span className="font-mono tabular-nums">
              {m.current_fdv_usd === null ? "Unknown" : formatUsd(m.current_fdv_usd)}
            </span>
            {m.current_fdv_usd !== null ? <Badge variant="info">OBSERVED</Badge> : null}
          </span>
        </Rowline>
        <Rowline label="Snapshot time" note={plainLine("Snapshot time")}>
          {m.current_as_of ? formatUtcShort(m.current_as_of) : "Unknown"}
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
        <Rowline label="First-24h volume">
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
          <Rowline label="Volume note" note={plainLine("Lower bound")}>
            <span className="text-fg-muted">
              lower bound — page cap reached
            </span>
          </Rowline>
        )}
        {/* Beginner readability (slice 3, plan §6.2): the "Pages
            fetched" and "Data quality" rows are Evidence only —
            they describe how the count was fetched, not what was
            found. */}
        {mode === "verify" ? (
          <>
            <Rowline label="Pages fetched">
              {m.pages_fetched === null
                ? "Unknown"
                : formatInt(m.pages_fetched)}
            </Rowline>
            <Rowline label="Data quality">
              {m.volume_data_quality ?? "Unknown"}
            </Rowline>
          </>
        ) : null}
      </dl>
      <p className="text-xs leading-relaxed text-fg-faint">
        Source: CoinGecko market observation — cached data from the
        stored report, not live. Price and FDV are snapshots at the
        timestamp above; they are not price history or current live quotes.
      </p>
      {m.error ? (
        <p className="text-sm text-danger">
          Market data for this pool couldn&apos;t be retrieved, so no
          volume or trade count is shown for it.
        </p>
      ) : null}
    </div>
  );
}

/**
 * Screen B — the investigation spine, rendered from the engine's
 * structured JSON report: A Overview, B Liquidity and pools, D
 * Trading activity, C Holders and distribution, E Wallet
 * relationships, F Evidence and verification. Findings are
 * synthesised from the engine report by the existing logic — the
 * frontend never re-derives them and never invents a figure.
 * (The overview line + verdict status line live in ReportHeader,
 * rendered above this spine by the investigation workspace.)
 */
/**
 * §E populated state: the transfer trace. One block per traced
 * wallet (its walked window + counts), then that wallet's
 * observed direct transfers. The same findings render in
 * Understand and Evidence modes — Verify mode shows full
 * addresses with Solscan links; it never upgrades confidence.
 * Observed transfers are transfers only: they do not establish
 * a relationship, common control, or coordination.
 */
function TransferTraceList({
  trace,
  mode,
  decimalsOk,
  symbol,
}: {
  trace: TransferTrace;
  mode: WorkspaceMode;
  decimalsOk: number | null;
  symbol: string;
}) {
  const targets = trace.targets ?? [];
  const transfers = trace.transfers ?? [];
  const roleLabel = (role: string) =>
    role === "creator"
      ? "Creator"
      : role === "creation_transaction_signer"
        ? "Creation-transaction signer"
        : role;
  const addressNode = (address: string) => (
    <span className="font-mono text-xs break-all">
      <a
        href={solscanAccountUrl(address)}
        target="_blank"
        rel="noreferrer"
        className="text-accent underline-offset-4 hover:underline"
      >
        {mode === "verify" ? address : shortAddress(address, 8, 8)}
      </a>
    </span>
  );
  const counterpartyNode = (
    owner: string | null | undefined,
    established: boolean,
    tokenAccount: string,
  ) =>
    established && owner ? (
      addressNode(owner)
    ) : (
      <>
        {addressNode(tokenAccount)}{" "}
        <span className="text-fg-faint">(owner not established)</span>
      </>
    );
  const transferLine = (
    event: TransferTraceEvent,
    wallet: string,
  ) => {
    const direction = event.traced[wallet];
    const amount = `${formatTokenAmount(event.amount_raw, decimalsOk)} ${symbol}`;
    if (direction === "out") {
      return (
        <>
          Sent {amount} to{" "}
          {counterpartyNode(
            event.destination_owner,
            event.destination_owner_established,
            event.destination_token_account,
          )}
        </>
      );
    }
    if (direction === "in") {
      return (
        <>
          Received {amount} from{" "}
          {counterpartyNode(
            event.source_owner,
            event.source_owner_established,
            event.source_token_account,
          )}
        </>
      );
    }
    return (
      <>
        Transferred {amount} between two traced wallets — from{" "}
        {counterpartyNode(
          event.source_owner,
          event.source_owner_established,
          event.source_token_account,
        )}{" "}
        to{" "}
        {counterpartyNode(
          event.destination_owner,
          event.destination_owner_established,
          event.destination_token_account,
        )}
      </>
    );
  };
  return (
    <div className="space-y-5">
      <p className="text-sm leading-relaxed text-fg-muted">
        {trace.transfer_count ?? 0} direct transfer
        {(trace.transfer_count ?? 0) === 1 ? "" : "s"} observed
        across {trace.wallets_traced ?? targets.length} traced
        wallet{(trace.wallets_traced ?? targets.length) === 1
          ? ""
          : "s"}
        {trace.observed_at_utc
          ? `, observed ${formatUtc(trace.observed_at_utc)}`
          : ""}
        . A transfer is a transfer only: observed transfers do not
        establish a relationship, common control, or coordination
        between the wallets involved.
      </p>
      {targets.map((target) => {
        const walletTransfers = transfers.filter(
          (event) => event.traced[target.wallet] !== undefined,
        );
        return (
          <div key={target.wallet}>
            <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
              {roleLabel(target.role)} — {addressNode(target.wallet)}
            </h3>
            <p className="text-sm leading-relaxed text-fg-muted">
              {target.window_complete
                ? "Full history walked"
                : "BOUNDED window — the walk hit the per-run signature budget; earlier history was not walked"}
              {target.window_newest &&
              target.window_oldest
                ? ` (${formatUtcShort(target.window_oldest)} to ${formatUtcShort(target.window_newest)})`
                : ""}
              . {target.signatures_walked ?? 0} signature
              {(target.signatures_walked ?? 0) === 1 ? "" : "s"}{" "}
              walked, {target.transactions_fetched ?? 0} transaction
              {(target.transactions_fetched ?? 0) === 1 ? "" : "s"}{" "}
              fetched, {target.transfers_found ?? 0} transfer
              {(target.transfers_found ?? 0) === 1 ? "" : "s"} found.
            </p>
            {walletTransfers.length > 0 ? (
              <ul className="mt-2 space-y-2">
                {walletTransfers.map((event) => (
                  <li
                    key={`${event.signature}-${event.instruction_index}`}
                    className="text-sm leading-relaxed text-fg-muted"
                  >
                    {transferLine(event, target.wallet)} ·{" "}
                    {event.instruction_type}
                    {event.block_time
                      ? ` · ${formatUtcShort(event.block_time)}`
                      : ""}{" "}
                    ·{" "}
                    <a
                      href={solscanTxUrl(event.signature)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-xs text-accent underline-offset-4 hover:underline break-all"
                    >
                      {mode === "verify"
                        ? event.signature
                        : shortAddress(event.signature, 10, 10)}
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                No direct transfers observed in this window.
              </p>
            )}
          </div>
        );
      })}
    </div>
  );
}

/**
 * At-a-glance strip — a one-screen summary rendered at the top of
 * the report spine, immediately after the header block (verdict
 * card + provenance, rendered by ReportHeader) and above Section A.
 * Placement: the verdict card lives in ReportHeader while Section A
 * lives in ReportView, composed by InvestigationWorkspace, so the
 * top of ReportView is the first spot that is both below the
 * verdict card and above Section A; the derivations the strip
 * needs (measured observation, market, holder census) are already
 * in scope here, so nothing is duplicated into the header.
 *
 * Every item reads the SAME record fields the sections read (passed
 * in from ReportView, never hardcoded copies), and every item is a
 * link to the section where that figure is established — the strip
 * summarises and links; it never re-establishes a figure, never
 * adds a score, rating, or verdict language, and never changes a
 * section's content. Rule 4 in spirit: each figure's authoritative
 * place stays its section; the strip is a navigational index to
 * those places, not a second establishment.
 *
 * Non-interactive text gets no hover state (rule 3); the anchor
 * items carry hover feedback only, with exact transition
 * properties, gated behind @media (hover:hover).
 */
function AtAGlanceStrip({
  confidence,
  measuredObs,
  measuredCount,
  poolCount,
  measurableCount,
  identifiedOnlyCount,
  holderCensus,
  market,
}: {
  confidence: string | null;
  measuredObs: LiquidityObservation | null;
  measuredCount: number;
  poolCount: number;
  measurableCount: number;
  identifiedOnlyCount: number;
  holderCensus: HolderCensus | null;
  market: MarketSummary | null;
}) {
  /* Pill derivations — the same logic as ReportHeader's KPI grid,
     from the same fields. */
  const boundaryPill =
    measuredObs?.classification === "EXACT"
      ? { label: "EXACT AT T", tone: "exact" as const }
      : measuredObs?.classification === "APPROXIMATE"
        ? { label: "APPROXIMATE AT T", tone: "partial" as const }
        : measuredObs?.classification
          ? {
              label: `${measuredObs.classification} AT T`,
              tone: "neutral" as const,
            }
          : { label: "UNKNOWN", tone: "neutral" as const };
  const volumeComplete = market?.volume_complete ?? false;
  const volumePill = !market
    ? { label: "UNKNOWN", tone: "neutral" as const }
    : volumeComplete
      ? { label: "COMPLETE", tone: "neutral" as const }
      : { label: "PARTIAL · LOWER BOUND", tone: "partial" as const };
  /* Route 2 point-in-time read, same as §B: null means no read
     ran — honest Unknown, never zero-filled. */
  const current = measuredObs?.current_liquidity ?? null;

  /* One item = one link. Items size to their content and wrap
     (flex-wrap), so the strip never overflows at 390px; a long
     value wraps at spaces inside its item (min-w-0 + max-w-full). */
  const itemClass =
    "group flex min-w-0 max-w-full flex-col items-start gap-1 rounded-[var(--radius-control)] px-2 py-1.5 transition-[background-color] duration-[160ms] ease-out-strong motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent [@media(hover:hover)]:hover:bg-surface-hover";
  const labelClass =
    "font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint";
  const valueClass =
    "tabular-data text-[15px] font-semibold leading-snug text-ink [@media(hover:hover)]:group-hover:underline underline-offset-4";
  const subClass = "text-xs leading-relaxed text-fg-muted";

  return (
    <section aria-label="At a glance">
      <SurfaceCard>
        <EyebrowLabel>At a glance</EyebrowLabel>
        <p className="mt-1 text-xs leading-relaxed text-faint">
          The figures below, each linked to the section where it is
          established.
        </p>
        <div className="mt-4 flex flex-wrap gap-x-6 gap-y-4">
          {/* 1 — Boundary liquidity, §B figure with its EXACT
              classification. */}
          <a href="#liquidity" className={itemClass}>
            <span className={labelClass}>Boundary liquidity</span>
            <span className={valueClass}>
              {measuredObs
                ? formatBoundaryLiquidity(
                    measuredObs.boundary_liquidity_usd,
                    measuredObs.classification,
                  )
                : "Unknown"}
            </span>
            <ClassificationPill
              label={boundaryPill.label}
              tone={boundaryPill.tone}
            />
          </a>
          {/* 2 — Current liquidity, Route 2 OBSERVED read; Unknown
              when no read ran or the read failed. */}
          <a href="#liquidity" className={itemClass}>
            <span className={labelClass}>Current liquidity</span>
            {current === null ? (
              <>
                <span className={valueClass}>Unknown</span>
                <span className={subClass}>No current read ran</span>
              </>
            ) : "error" in current ? (
              <>
                <span className={valueClass}>Unknown</span>
                <span className={subClass}>{current.error}</span>
              </>
            ) : (
              <>
                <span className={valueClass}>
                  {current.liquidity_usd != null ? (
                    formatUsd(current.liquidity_usd)
                  ) : (
                    <>
                      {formatTokenAmount(
                        current.sol_amount,
                        current.sol_decimals,
                      )}{" "}
                      SOL ·{" "}
                      {formatTokenAmount(
                        current.token_amount,
                        current.token_decimals,
                      )}{" "}
                      {current.token_symbol ?? "token units"}
                    </>
                  )}
                </span>
                <FindingLevelTag level="OBSERVED" />
              </>
            )}
          </a>
          {/* 3 — Pool coverage: measured of identified, per the §A
              pool-set finding. */}
          <a href="#overview-section" className={itemClass}>
            <span className={labelClass}>Pool coverage</span>
            <span className={valueClass}>
              {measuredCount} of {poolCount} measured
            </span>
            <span className={subClass}>
              {measurableCount} measurable candidate
              {measurableCount === 1 ? "" : "s"} · {identifiedOnlyCount}{" "}
              identified only
            </span>
          </a>
          {/* 4 — Identity confidence, neutral ConfidenceBadge. */}
          <a href="#overview-section" className={itemClass}>
            <span className={labelClass}>Identity confidence</span>
            <ConfidenceBadge confidence={confidence} />
          </a>
          {/* 5 — Original/copycat: the §A finding is UNKNOWN in
              both branches; no originality claim is made. */}
          <a href="#overview-section" className={itemClass}>
            <span className={labelClass}>Original or copycat</span>
            <Badge variant="muted">UNKNOWN</Badge>
            <span className={subClass}>No originality claim is made.</span>
          </a>
          {/* 6 — Holder count: the census distinct-owner count
              when a census exists, else the §C fallback — never an
              invented count. */}
          <a href="#holders" className={itemClass}>
            <span className={labelClass}>Holders</span>
            {holderCensus?.holder_count != null ? (
              <>
                <span className={valueClass}>
                  {formatInt(holderCensus.holder_count)} holders
                </span>
                <span className={subClass}>Distinct owners</span>
              </>
            ) : (
              <>
                <Badge variant="muted">Not yet established</Badge>
                <span className={subClass}>No holder census exists.</span>
              </>
            )}
          </a>
          {/* 7 — First-24h volume with its completeness pill. */}
          <a href="#trading" className={itemClass}>
            <span className={labelClass}>First-24h volume</span>
            <span className={valueClass}>
              {market?.volume_usd != null
                ? formatUsd(market.volume_usd)
                : "Unknown"}
            </span>
            <ClassificationPill
              label={volumePill.label}
              tone={volumePill.tone}
            />
          </a>
        </div>
      </SurfaceCard>
    </section>
  );
}

/** CoinGecko attribution (founder decision 3, FD-2026-12-04-05):
 *  the literal "Powered by CoinGecko" badge with a link, wherever
 *  CoinGecko-derived market data is presented. Same strings as the
 *  engine (`src/tailproof/report.py::COINGECKO_ATTRIBUTION` /
 *  `COINGECKO_ATTRIBUTION_URL`); the footer badge in AppShell uses
 *  the same literal and URL. */
const COINGECKO_ATTRIBUTION_URL = "https://www.coingecko.com";
const COINGECKO_ATTRIBUTION_TEXT =
  "Powered by CoinGecko (https://www.coingecko.com)";
const SOLANA_ATTRIBUTION_TEXT = "Independent Solana RPC observations";
const COINGECKO_UNAVAILABLE_TEXT =
  "CoinGecko data unavailable in this check";

/**
 * Attribution for records that predate the stored `attribution`
 * field (added 5 Dec 2026, commit 2ad967e; the seeded JOB record
 * was generated 3 Dec 2026, so its `report.attribution` is absent
 * and the section would otherwise not render at all). The values
 * are derived from the record's own data, using the backend's own
 * rules — never assumed:
 *
 * - Market data: CoinGecko when the check was not degraded and the
 *   record carries CoinGecko-sourced market data (market summaries,
 *   a token-endpoint name, or discovered pools — the same
 *   `has_coingecko_data` rule as
 *   `backend/agent_classification.py::_attribution_status` and
 *   `src/tailproof/report.py::build_report`). Degraded mode never
 *   yields a CoinGecko claim: pools there were discovered via
 *   independent Solana RPC, so the unavailable line is shown
 *   instead — the same guard the stored attribution carries.
 * - On-chain evidence: the Solana RPC line when the record carries
 *   on-chain evidence entries (the `evidence_entries` leg of
 *   `build_report`'s `has_solana_evidence`).
 *
 * Returns null for a leg whose provenance the record does not
 * establish; the caller keeps the stored "Not recorded" /
 * "None recorded" fallback for that leg.
 */
function derivedAttribution(report: CheckReport): {
  marketData: string | null;
  onChainEvidence: string | null;
} {
  const marketData = report.degraded_mode
    ? COINGECKO_UNAVAILABLE_TEXT
    : (report.market?.length ?? 0) > 0 ||
        report.identity?.name != null ||
        (report.identity?.pools?.length ?? 0) > 0
      ? COINGECKO_ATTRIBUTION_TEXT
      : null;
  const onChainEvidence =
    (report.evidence_entries?.length ?? 0) > 0
      ? SOLANA_ATTRIBUTION_TEXT
      : null;
  return { marketData, onChainEvidence };
}

/** Render an attribution value, linking the literal "Powered by
 *  CoinGecko" badge to coingecko.com when the value is the
 *  CoinGecko attribution string. The text stays verbatim — only
 *  the badge words become the link. Any other value renders as
 *  plain text. */
function renderAttributionValue(value: string | null, fallback: string) {
  if (value === COINGECKO_ATTRIBUTION_TEXT) {
    return (
      <>
        <a
          href={COINGECKO_ATTRIBUTION_URL}
          target="_blank"
          rel="noreferrer"
          className="text-accent underline-offset-4 hover:underline"
        >
          Powered by CoinGecko
        </a>{" "}
        ({COINGECKO_ATTRIBUTION_URL})
      </>
    );
  }
  return <>{value ?? fallback}</>;
}

export function ReportView({
  investigation,
  mode,
  onSelectPool,
  onSelectEvidence,
  onSelectRecord,
}: {
  investigation: Investigation;
  mode: WorkspaceMode;
  onSelectPool: (poolAddress: string) => void;
  onSelectEvidence: (ref: EvidenceRefId) => void;
  onSelectRecord: (entry: EvidenceEntry) => void;
}) {
  const report: CheckReport | null = investigation.report;
  if (!report) {
    return (
      <p className="py-6 text-sm text-fg-muted">
        This investigation has no stored report to render.
      </p>
    );
  }

  const identity = report.identity;
  /* L6 three honest states (readability programme) — what the
     report says about risk, derived from the verdict and the §10
     facts; rendered in the Risk-relevant facts section below. */
  const riskStates = threeRiskStates(report);
  const pools = identity.pools ?? [];
  const measurableCandidates = pools.filter((pool) => pool.measurable_candidate);
  // Candidate selection is not a successful measurement. Use a valid
  // observation joined to its exact pool address for all downstream
  // liquidity and market rendering.
  const measuredPair = report.liquidity_observations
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
    );
  const measuredPool = measuredPair?.pool ?? null;
  const measuredObs = measuredPair?.observation ?? null;
  /* §B "What remains unknown" prose must match the stored record:
     the current-liquidity sentence is only true when no usable
     Route 2 read is stored (mirrors web/lib/unknowns.ts). */
  const currentLiquidity = measuredObs?.current_liquidity ?? null;
  const hasUsableCurrentLiquidityRead =
    currentLiquidity !== null &&
    typeof currentLiquidity === "object" &&
    !("error" in currentLiquidity && currentLiquidity.error);
  const currentLiquidityUsd =
    hasUsableCurrentLiquidityRead &&
    currentLiquidity !== null &&
    "liquidity_usd" in currentLiquidity
      ? currentLiquidity.liquidity_usd
      : null;
  const hasUsableMeasurement = measuredPair !== undefined;
  /* Distinct pools with a usable, classified boundary measurement
     — the same derivation as ReportHeader's KPI grid (measured of
     identified), from the same fields. */
  const measuredCount = new Set(
    report.liquidity_observations
      .filter(
        (observation) =>
          !observation.error &&
          Boolean(observation.classification) &&
          observation.classification !== "UNAVAILABLE" &&
          observation.boundary_liquidity_usd !== null &&
          pools.some(
            (pool) =>
              pool.address === observation.pool &&
              pool.measurable_candidate,
          ),
      )
      .map((observation) => observation.pool),
  ).size;
  const selectedCandidate = measuredPool ?? pools.find((pool) => pool.measurable_candidate) ?? null;
  const selectedCandidateObservation = selectedCandidate
    ? (measuredPair?.pool?.address === selectedCandidate.address
        ? measuredPair.observation
        : report.liquidity_observations.find((observation) => observation.pool === selectedCandidate.address) ?? null)
    : null;
  const market = report.market.find((item) =>
    selectedCandidate ? item.pool === selectedCandidate.address : false,
  ) ?? null;
  /* Price history is present when the engine retrieved at least one
     hourly candle for the selected pool (Raydium via CoinGecko,
     PumpSwap via GeckoTerminal). Older records predate the OHLCV
     fields, so a missing count means "not retrieved". */
  const hasPriceSeries = (market?.ohlcv_candles_received ?? 0) > 0;
  const generatedAt = report.generated_at_utc;
  /* Attribution (M-08): the stored values, quoted verbatim when
     present. Records that predate the stored field carry no
     `attribution` at all — for those, the provenance is derived
     from the record's own data (see derivedAttribution), so the
     section still credits the source instead of vanishing. */
  const storedAttribution = report.attribution ?? null;
  const derived = storedAttribution ? null : derivedAttribution(report);
  const attributionMarketData =
    storedAttribution?.market_data ?? derived?.marketData ?? null;
  const attributionOnChain =
    storedAttribution?.on_chain_evidence ?? derived?.onChainEvidence ?? null;
  const attributionDerived = derived !== null;
  const showAttribution =
    storedAttribution !== null ||
    attributionMarketData !== null ||
    attributionOnChain !== null;
  /* Route 1: the largest token accounts (report.largest_accounts)
     and the on-chain mint facts (report.solana_mint). Both are
     absent on records completed before Route 1. */
  const largestAccounts = report.largest_accounts ?? null;
  const hasLargest = hasLargestAccounts(report);
  /* Holder census (report.holder_census): the distinct-owner
     holder count and full distribution, when a completed census
     exists. Absent on records completed before the census. */
  const holderCensus = report.holder_census ?? null;
  const hasCensus = hasHolderCensus(report);
  /* Owner scan (report.owner_scan): the in-scope pools found
     on-chain, each marked in provider lists or on-chain-only.
     Absent on records completed before the owner scan. */
  const ownerScan = report.owner_scan ?? null;
  const hasScan = hasOwnerScan(report);
  /* Transfer trace (report.transfer_trace): the bounded walk of
     the creator wallet and the other creation-transaction
     signers, with each transaction decoded for direct token
     transfers. Complete or incomplete both count as populated —
     a walked window with 0 transfers is still a finding. Absent
     on records completed before the trace. */
  const transferTrace = report.transfer_trace ?? null;
  const hasTrace = hasTransferTrace(report);
  const mintFacts = report.solana_mint ?? null;
  const decimalsRaw = mintFacts?.decimals ?? identity.decimals ?? null;
  const decimals =
    decimalsRaw === null || decimalsRaw === undefined
      ? null
      : Number(decimalsRaw);
  const decimalsOk =
    decimals !== null && Number.isFinite(decimals) ? decimals : null;
  const symbol = identity.symbol ?? "tokens";
  const selectedCandidateAddresses = new Set(
    selectedCandidate ? [selectedCandidate.address] : [],
  );
  const identifiedOnlyCount = pools.filter(
    (pool) => !selectedCandidateAddresses.has(pool.address),
  ).length;
  /* Findings, synthesised from the engine report (existing logic,
     unchanged in substance): identity, pool set, then one row per
     liquidity observation. */
  const findings: Finding[] = [];
  for (const obs of report.liquidity_observations) {
    if (obs.error) {
      findings.push({
        level: "UNKNOWN",
        title: `Liquidity — ${shortAddress(obs.pool, 8, 6)}`,
        body: "We couldn't measure liquidity for this pool, so no figure is reported for it.",
        soWhat: soWhatForFinding("liquidity-unmeasured", report),
        // Freshness M2-local: nothing was measured, so no time
        // was recorded — "Freshness unknown", never guessed.
        observedAt: null,
        evidence: (
          <a
            href="#liquidity"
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
        soWhat: soWhatForFinding("liquidity", report, {
          figure: obs.boundary_liquidity_usd,
          classification: "EXACT",
        }),
        // Freshness M2-local: the boundary measurement's as-of is
        // the earliest retrieval time its evidence refs resolve
        // to in the stored ledger.
        observedAt: resolveEvidenceAsOf(
          obs.evidence_refs,
          report.evidence_entries,
        ),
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
              href="#evidence"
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
        // UNAVAILABLE carries no usable figure, so it renders the
        // no-figure template (plan §3.3); any other non-EXACT
        // figure names its own classification.
        soWhat: soWhatForFinding(
          obs.classification === "UNAVAILABLE"
            ? "liquidity-unmeasured"
            : "liquidity",
          report,
          {
            figure: obs.boundary_liquidity_usd,
            classification: obs.classification,
          },
        ),
        // Freshness M2-local: as the EXACT branch — the earliest
        // retrieval time its evidence refs resolve to.
        observedAt: resolveEvidenceAsOf(
          obs.evidence_refs,
          report.evidence_entries,
        ),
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
              href="#evidence"
              className="text-accent underline-offset-4 hover:underline"
            >
              Evidence files ↓
            </a>
          </>
        ),
      });
    }
  }
  /* Trading activity (merged from ModeFindingsList,
     FE-2026-12-04-01): PARTIAL lower bound, never a total. The
     figures are a CoinGecko market observation — what the provider
     returned at check time — not an on-chain measurement. */
  if (market && market.trade_count !== null && market.volume_usd !== null) {
    findings.push({
      level: "OBSERVED",
      title: `Trading activity — first 24 hours, ${measuredPool ? "measured pool" : "selected pool candidate"}`,
      body: `On the ${measuredPool ? "measured pool" : "selected pool candidate"}, in its first 24 hours (${formatUtcShort(market.from_iso)} → ${formatUtcShort(market.to_iso)}): ${formatInt(market.trade_count)} trades, ${formatUsd(market.volume_usd)}. ${market.volume_complete ? "The provider reports the window as complete." : `The trade page was capped at ${formatInt(market.pages_fetched ?? 0)} pages × 100 trades, so the figures are a lower bound. ${COVERAGE_CAPTION}`} This is a CoinGecko market observation — what the provider returned at check time — not an on-chain measurement, and not a live feed.`,
      soWhat: soWhatForFinding("trading", report, {
        volumeComplete: market.volume_complete,
      }),
      // Freshness M2-local: a CoinGecko market observation — the
      // recorded check time is its as-of.
      observedAt: generatedAt,
      evidence: (
        <>
          <a
            href="#trading"
            className="text-accent underline-offset-4 hover:underline"
          >
            Trading details ↓
          </a>
          <a
            href="#evidence"
            className="text-accent underline-offset-4 hover:underline"
          >
            Evidence E5 ↓
          </a>
        </>
      ),
    });
  } else {
    findings.push({
      level: "UNKNOWN",
      title: `Trading activity — first 24 hours, ${measuredPool ? "measured pool" : "selected pool candidate"}`,
      body: "No market summary was produced for this check, so trading activity is UNKNOWN — missing data is never zero.",
      soWhat: soWhatForFinding("trading", report, {
        noMarket: true,
      }),
      // Freshness M2-local: no market summary was produced, so no
      // observation time was recorded.
      observedAt: null,
      evidence: (
        <a
          href="#evidence"
          className="text-accent underline-offset-4 hover:underline"
        >
          Evidence E5 ↓
        </a>
      ),
    });
  }

  if (pools.length > 0) {
    findings.push({
      level: "OBSERVED",
      title: "Pool set",
      body: `${pools.length} pool(s) discovered; ${measurableCandidates.length} selected as measurable candidate(s). The search covers the sources Tailproof can reach; an incomplete search is not proof no other pools exist.`,
      soWhat: soWhatForFinding("pool-set", report),
      // Freshness M2-local: the pool discovery is a provider
      // observation at check time.
      observedAt: generatedAt,
      evidence: (
        <a
          href="#liquidity"
          className="text-accent underline-offset-4 hover:underline"
        >
          Pool list ↓
        </a>
      ),
    });
  }
  if (identity.confidence === "UNRESOLVED") {
    findings.push({
      level: "UNKNOWN",
      title: "Token identity",
      body: "The mint could not be resolved to a single token with attested pools. No downstream conclusion is possible.",
      soWhat: soWhatForFinding("identity", report, { unresolved: true }),
      // Freshness M2-local: the resolution attempt is a provider
      // observation at check time, even when it resolves nothing.
      observedAt: generatedAt,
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
      // M-07: the cap sentence is conditional on the record's own
      // confidence. The CoinGecko resolver path caps at MEDIUM in
      // practice, but the engine can return HIGH — so the finding
      // body must match the badge on the same page, never
      // hard-code "at most MEDIUM".
      body: `The mint address is the token's identity, with ${pools.filter((p) => p.is_base_side).length} base-side pool(s) returned by CoinGecko. Name/symbol matching is not identity proof${identity.confidence === "MEDIUM" ? "; the pools have no creation signature of their own, so confidence is at most MEDIUM" : identity.confidence ? `; confidence is ${identity.confidence}` : ""}.`,
      soWhat: soWhatForFinding("identity", report),
      // Freshness M2-local: the identity resolution is a provider
      // observation at check time.
      observedAt: generatedAt,
      evidence: (
        <>
          <EvidenceAnchor href={solscanAccountUrl(report.mint)}>
            Mint on Solscan
          </EvidenceAnchor>
          <a
            href="#liquidity"
            className="text-accent underline-offset-4 hover:underline"
          >
            Pool list ↓
          </a>
        </>
      ),
    });
  }
  /* Originality (merged from ModeFindingsList, FE-2026-12-04-01):
     UNKNOWN, never collapsed into the identity finding above.
     When the creator is identified (report.creator complete),
     the body names the wallet with the creation-signature
     evidence; otherwise it states that deployer and creator
     are not established. LaunchLab lineage is UNKNOWN; no
     originality claim is made. (Mint/freeze authority state is
     established by the on-chain mint finding and the §10 risk
     facts, not by this finding.) */
  const creatorComplete =
    report.creator?.status === "complete" ? report.creator : null;
  const creatorWallet = creatorComplete
    ? mode === "understand"
      ? shortAddress(creatorComplete.creator ?? "", 8, 8)
      : (creatorComplete.creator ?? "")
    : null;
  const creatorSignature = creatorComplete
    ? mode === "understand"
      ? shortAddress(creatorComplete.creation_signature ?? "", 8, 8)
      : (creatorComplete.creation_signature ?? "")
    : null;
  /* F3: the lineage sentence follows the report's own evidence —
     a Pump.fun launch is "not applicable", anything else UNKNOWN —
     so the finding can never contradict the Overview row above it. */
  const lineage = lineageSentence(identity);
  findings.push({
    level: "UNKNOWN",
    title: "Whether this mint is the original token or a copycat",
    body: creatorComplete
      ? `Whether this mint is the original token or a copycat is UNKNOWN. The token's creator is identified: ${creatorWallet} (creation transaction ${creatorSignature}, slot ${creatorComplete.creation_slot ?? "UNKNOWN"}, block time ${creatorComplete.creation_block_time ?? "UNKNOWN"}); see §10. ${lineage} No originality claim is made. Confidence is capped because the pools have no creation signature of their own, so originality cannot be verified from the available evidence.`
      : `Whether this mint is the original token or a copycat is UNKNOWN. Deployer and creator are not established by this investigation — both are UNKNOWN — and ${lineage} No originality claim is made. Confidence is capped because the pools have no creation signature of their own, so originality cannot be verified from the available evidence.`,
    soWhat: soWhatForFinding("originality", report),
    // Freshness M2-local: the creator record's own observation
    // time; null when no creator was established.
    observedAt: report.creator?.observed_at_utc ?? null,
    evidence: (
      <>
        <EvidenceAnchor href={solscanAccountUrl(report.mint)}>
          Mint on Solscan
        </EvidenceAnchor>
        <a
          href="#evidence"
          className="text-accent underline-offset-4 hover:underline"
        >
          Evidence E1 ↓
        </a>
      </>
    ),
  });
  const boundaryTradeEntry = report.evidence_entries.find((e) =>
    (e.label ?? "").startsWith("boundary-trade"),
  );
  const walkEntries = report.evidence_entries.filter((e) =>
    (e.label ?? "").startsWith("walk-page"),
  );

  return (
    <div className="space-y-12 sm:space-y-14 xl:max-w-3xl">
      {/* At-a-glance strip: immediately after the header block
          (verdict card + provenance) and above Section A. */}
      <AtAGlanceStrip
        confidence={identity.confidence ?? null}
        measuredObs={measuredObs}
        measuredCount={measuredCount}
        poolCount={pools.length}
        measurableCount={measurableCandidates.length}
        identifiedOnlyCount={identifiedOnlyCount}
        holderCensus={holderCensus}
        market={market}
      />

      {/* Unknowns panel: every UNKNOWN the report itself states,
          deduplicated, with reason + what was tried per item. */}
      <UnknownsPanel investigation={investigation} />

      {/* A — Overview: identity, what was checked, findings, C1,
          what remains unknown for the whole investigation. The
          #overview anchor belongs to the KPI telemetry grid in
          ReportHeader (spec §6.1.2); this section keeps its own
          anchor, and the rail's "A · Overview" jump lands here
          (F1 fix: it used to land on the KPI grid, so from deep
          in the page it jumped upward past §A instead of to it). */}
      <SpineSection
        id="overview-section"
        letter="A"
        title="Overview"
        question="What is this token?"
        description="The short answer first: what this token is, what was found, and what is still unknown."
        legacyAnchor="des"
        walkthrough="identify"
      >
        <div>
          <dl>
            <Rowline label="Token">
              {identity.name ?? "Unknown token"}
              {identity.symbol ? ` / ${identity.symbol}` : ""}
            </Rowline>
            <Rowline
              label="Mint"
              stack
              note={plainLine("Mint")}
            >
              <span className="flex flex-wrap items-center gap-1">
                <a
                  href={solscanAccountUrl(report.mint)}
                  target="_blank"
                  rel="noreferrer"
                  className="font-mono text-xs text-accent underline-offset-4 hover:underline"
                >
                  {mode === "verify"
                    ? report.mint
                    : shortAddress(report.mint, 8, 8)}
                </a>
                <CopyButton value={report.mint} />
              </span>
            </Rowline>
            <Rowline
              label="Confidence"
              note={kpiPlainLines(report).identity}
            >
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <ConfidenceBadge confidence={identity.confidence} />
                {identity.confidence === "MEDIUM" && (
                  <span className="text-xs text-fg-faint">
                    resolver-only record; max MEDIUM
                  </span>
                )}
              </span>
            </Rowline>
            {/* F3: the lineage label follows the report's own
                evidence — the backend note on fresh records, the
                pools list on frozen records (whose note predates
                the fix). Never hardcoded per token. The attested
                migration link, when the JSON carries one, is shown
                as its own row below, separately from the label. */}
            <Rowline
              label="LaunchLab lineage"
              note={plainLine("LaunchLab lineage")}
            >
              {launchedOnPumpFun(identity)
                ? LAUNCHLAB_NOT_APPLICABLE
                : "Unknown"}
            </Rowline>
            {attestedMigrationLinks(identity).map((link) => (
              <Rowline
                key={link.destination_pool}
                label="Pump.fun migration"
                stack
                note={plainLine("Migration relationship")}
              >
                {mode === "verify" ? (
                  <span className="flex flex-wrap items-center gap-1">
                    <a
                      href={solscanAccountUrl(link.source_pool)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-xs text-accent underline-offset-4 hover:underline"
                    >
                      {link.source_pool}
                    </a>
                    {" → "}
                    <a
                      href={solscanAccountUrl(link.destination_pool)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-xs text-accent underline-offset-4 hover:underline"
                    >
                      {link.destination_pool}
                    </a>
                    {link.slot != null ? ` · slot ${link.slot}` : null}
                    {link.signature ? (
                      <>
                        {" · signature "}
                        <a
                          href={solscanTxUrl(link.signature)}
                          target="_blank"
                          rel="noreferrer"
                          className="font-mono text-xs text-accent underline-offset-4 hover:underline"
                        >
                          {link.signature}
                        </a>
                      </>
                    ) : null}
                  </span>
                ) : (
                  <span>
                    {shortAddress(link.source_pool)} →{" "}
                    {shortAddress(link.destination_pool)}
                    {link.slot != null ? ` · slot ${link.slot}` : null}
                    {link.signature
                      ? ` · signature ${shortAddress(link.signature, 8, 8)}`
                      : null}
                  </span>
                )}
              </Rowline>
            ))}
            <Rowline label="Decimals" note={plainLine("Decimals")}>
              {identity.decimals ?? "Unknown"}
            </Rowline>
            <Rowline
              label="Pools discovered"
              note={plainLine("Measurable candidate / measurable")}
            >
              {pools.length} ({measurableCandidates.length} candidates)
            </Rowline>
            <Rowline label="Discovery">
              {identity.pools_complete
                ? "Complete"
                : "May be incomplete — the discovery hit a provider limit"}
            </Rowline>
          </dl>
          <p className="mt-3 text-xs leading-relaxed text-fg-faint">
            Identity source:{" "}
            {report.degraded_mode
              ? "independent Solana RPC (degraded mode — CoinGecko was unavailable for this check)"
              : `CoinGecko metadata (cached, checked ${formatGeneratedAt(generatedAt)})`}
            . A matching name/symbol is not proof of identity. The
            token&apos;s identity is its mint address; nothing here
            declares the token original or authentic.
          </p>
          {/* Audit 6.6: "metadata" and "cached" need a plain line. */}
          <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
            In plain language:{" "}
            {plainLine("CoinGecko / market observation")}
          </p>
          {identity.confidence === "MEDIUM" && (
            <>
              <p className="mt-3 text-sm leading-relaxed text-fg-muted">
                {creatorComplete
                  ? "Confidence is MEDIUM because the pools have no creation signature of their own — the mint's creation transaction is identified in §10."
                  : "Confidence is MEDIUM because the pools have no creation signature of their own — a resolver-only record caps at MEDIUM."}
              </p>
              {/* Audit 6.7: "creation signature" needs a plain line. */}
              <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
                Creation signature: {plainLine("Creation signature")}
              </p>
            </>
          )}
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
        </div>

        <div>
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
            What was checked
          </h3>
          <p className="text-sm leading-relaxed text-fg-muted">
            Where {identity.symbol ?? "this token"} trades (pool
            discovery,{" "}
            {report.degraded_mode
              ? "independent Solana RPC — degraded mode, CoinGecko unavailable"
              : "CoinGecko"}
            ), how much liquidity was measured in the selected
            pool&apos;s boundary-liquidity measurement (verified
            on-chain, Route C), when a usable result exists, and what
            trading was measured in that pool&apos;s first 24 hours
            (CoinGecko trade page). Signal A: INCONCLUSIVE — no
            validated outcome.
          </p>
          {/* Audit 6.8: "Route C" and "Signal A: INCONCLUSIVE" need
              plain lines. */}
          <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
            Route C: {plainLine("Route C")}
          </p>
          <p className="mt-1 text-xs leading-relaxed text-fg-muted">
            Signal A: {plainLine("Signal A")}
          </p>
        </div>

        {/* M-08: degraded-mode notice and the record's own
            attribution. Both come from the report JSON — the
            notice only renders when the check actually ran
            degraded, and the attribution is quoted verbatim
            instead of the hard-coded CoinGecko prose used before
            (which would still claim CoinGecko data on a
            Solana-only run). Records that predate the stored
            attribution field render the derived values instead
            (see derivedAttribution) with their basis stated, so
            the section credits the source instead of vanishing;
            degraded runs still never claim CoinGecko data. The
            market-data value links the literal "Powered by
            CoinGecko" badge to coingecko.com when it is the
            CoinGecko attribution string. */}
        {report.degraded_mode && (
          <div className="border border-warn/50 p-4">
            <p className="text-sm font-medium text-warn">
              Degraded mode — CoinGecko was unavailable for this check
            </p>
            <p className="mt-1 text-sm leading-relaxed text-fg-muted">
              Pools were discovered via independent Solana RPC, not
              CoinGecko. Market figures are limited or missing; the
              on-chain evidence is unaffected.
            </p>
          </div>
        )}

        {showAttribution && (
          <div>
            <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
              Attribution
            </h3>
            <p className="text-sm leading-relaxed text-fg-muted">
              Market data:{" "}
              {renderAttributionValue(attributionMarketData, "Not recorded")}
            </p>
            <p className="mt-1 text-sm leading-relaxed text-fg-muted">
              On-chain evidence:{" "}
              {attributionOnChain ?? "None recorded"}
            </p>
            {/* Beginner readability (glossary render coverage):
                "On-chain evidence" needs its plain line beside it. */}
            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
              On-chain evidence: {plainLine("On-chain evidence")}
            </p>
            {/* Pre-attribution records: the values above are
                derived from the report's own market data and
                on-chain evidence, not quoted from a stored
                attribution field — stated here so the badge is
                never mistaken for a stored record. */}
            {attributionDerived && (
              <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                Attribution not stored on this record — shown from
                the report&apos;s own market data and on-chain
                evidence.
              </p>
            )}
          </div>
        )}

        {investigation.classification ? (
          <div>
            <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
              Coverage and completion
            </h3>
            <p className="text-sm leading-relaxed text-fg-muted">
              Completion:{" "}
              <strong className="font-semibold text-fg">
                {investigation.classification.completion.status}
              </strong>
              {investigation.classification.completion.reason
                ? ` — ${investigation.classification.completion.reason}`
                : ""}
            </p>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm leading-relaxed text-fg-muted">
              {investigation.classification.coverage.map((area) => (
                <li key={area.area}>
                  {area.area}:{" "}
                  <strong className="font-semibold text-fg">
                    {area.status}
                  </strong>
                  {area.note ? ` — ${area.note}` : ""}
                </li>
              ))}
            </ul>
            {investigation.classification.action_trace.length > 0 ? (
              <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
                Action trace:{" "}
                {investigation.classification.action_trace
                  .map((action) => action.tool)
                  .filter(Boolean)
                  .join(" → ")}
                . No chain-of-thought is shown — only the tools run
                and their outcomes.
              </p>
            ) : null}
          </div>
        ) : null}

        <div data-walkthrough="interpret">
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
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
          {/* Audit 6.14: OBSERVED, INFERRED and UNKNOWN were never
              defined (only VERIFIED was). All four labels are now
              defined in one line each, from the same source as the
              §F "Classifications used" list. */}
          <p className="mt-3 text-xs leading-relaxed text-fg-faint">
            Each finding is labelled VERIFIED, OBSERVED, INFERRED or
            UNKNOWN, and links to its evidence in the index below —
            the link is the finding&apos;s row, not a separate
            tab-hunt.
          </p>
          <ul className="mt-2 space-y-1 text-xs leading-relaxed text-fg-muted">
            {findingLabelDefinitions().map((def) => (
              <li key={def.label}>
                <span className="font-mono font-semibold text-fg">
                  {def.label}
                </span>
                {": "}
                {def.plain}
              </li>
            ))}
          </ul>
        </div>

        {/* M-08: the engine's own structured findings
            (report.findings[]), as recorded in the stored report.
            The numbered findings above are the same record
            rendered with inline evidence links; these are the
            engine's own list — label, subject, text, limitation —
            shown as the engine wrote them. Absent on older records
            whose report JSON predates structured findings. */}
        {report.findings && report.findings.length > 0 && (
          <div>
            <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
              Findings — as recorded by the engine{" "}
              <span className="font-normal text-fg-faint">
                — the stored report&apos;s own list
              </span>
            </h3>
            <ol>
              {report.findings.map((f, i) => (
                <FindingRow
                  key={`${f.subject ?? "finding"}-${i}`}
                  index={i + 1}
                  {...structuredFindingToRow(f, mode)}
                  // Freshness M2 (engine findings): the as-of
                  // resolves from the finding's evidence refs
                  // against the ledger, falling back to the
                  // recorded check time when no ref matches a
                  // stored file.
                  freshness={
                    <FindingFreshness
                      finding={f}
                      evidenceEntries={report.evidence_entries}
                      checkTime={generatedAt}
                    />
                  }
                />
              ))}
            </ol>
          </div>
        )}

        <PriceHistoryChart
          ohlcvStatus={market?.ohlcv_status ?? null}
          candlesReceived={market?.ohlcv_candles_received ?? null}
        />

        <div>
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
            What remains unknown (whole investigation)
          </h3>
          <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-muted">
            <li>
              The {identifiedOnlyCount} identified-only pools — no
              figures were retrieved for them.
            </li>
            {!(market?.volume_complete ?? false) && (
              <li>
                Trading beyond the page cap — {COVERAGE_CAPTION}
              </li>
            )}
            {hasCensus ? null : (
              <li>
                The full distribution of who holds{" "}
                {identity.symbol ?? "this token"} — no holder census
                exists.
              </li>
            )}
            <li>How wallets relate.</li>
            {/* The wallet-relationship clause is conditional on the
                record's own transfer trace (hasTransferTrace): a
                walked trace means wallet transfer records were
                retrieved, so the clause drops — and the whole line
                drops when census and price series were retrieved
                too. The no-trace branch is byte-identical to the
                old rendering. "How wallets relate." above stays:
                the trace observes transfers, not relationships. */}
            {hasTrace && hasCensus && hasPriceSeries ? null : (
              <li>
                {hasTrace
                  ? hasCensus
                    ? "No price series was retrieved for this investigation."
                    : hasPriceSeries
                      ? "No full holder census was retrieved for this investigation."
                      : "No price series or full holder census were retrieved for this investigation."
                  : hasCensus
                    ? "No wallet-relationship records were retrieved for this investigation."
                    : hasPriceSeries
                      ? "No full holder census or wallet-relationship records were retrieved for this investigation."
                      : "No price series, full holder census, or wallet-relationship records were retrieved for this investigation."}
              </li>
            )}
            <li>
              Whether {identity.symbol ?? "this token"} is safe or
              risky — that conclusion is not drawn.
            </li>
            <li>{report.verdict_rule}</li>
            <li>
              No signal is validated. This report contains no numeric
              score, no Signal A outcome, and no risk tier.
            </li>
            {report.errors.map((e, i) => (
              <li key={i} className="text-danger">
                {e === "Pool discovery failed"
                  ? "Pool discovery failed for this check: the pool list may be incomplete, and no pool was measured from it."
                  : e}
              </li>
            ))}
          </ul>
          {/* Plan §3.4: the unknowns list as a whole gets its "so
              what" line, in both modes. */}
          <p className="mt-2 text-xs leading-relaxed text-fg-muted">
            {soWhatForSection("A", report)}
          </p>
        </div>

        <div>
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
            What to investigate next
          </h3>
          <p className="text-sm leading-relaxed text-fg-muted">
            Open the measured pool in{" "}
            <a
              href="#liquidity"
              className="text-accent underline-offset-4 hover:underline"
            >
              §B Liquidity and pools
            </a>
            , check the{" "}
            {market?.volume_complete ? "trade record" : "capped trade record"} in{" "}
            <a
              href="#trading"
              className="text-accent underline-offset-4 hover:underline"
            >
              §D Trading activity
            </a>
            , and read the gathered record in{" "}
            <a
              href="#evidence"
              className="text-accent underline-offset-4 hover:underline"
            >
              §F Evidence and verification
            </a>
            .{" "}
            {hasTrace
              ? "Wallet relationships (§E) show the transfer trace observed for this record."
              : "Wallet relationships (§E) cannot be investigated further from this record — nothing was retrieved for them."}{" "}
            {hasCensus
              ? "Holders (§C) show the holder census and the largest accounts where retrieved; beyond them, nothing further can be established from this record."
              : "Holders (§C) show the largest accounts where retrieved; beyond them, nothing further can be established from this record."}
          </p>
        </div>
      </SpineSection>

      {/* B — Liquidity and pools. */}
      <SpineSection
        id="liquidity"
        letter="B"
        title="Liquidity and pools"
        question="Where is its liquidity?"
        description="How much liquidity was measured in one pool, and which pools were only identified, not measured."
        soWhat={soWhatForSection("B", report)}
        legacyAnchor="pools"
        walkthrough="explore"
        state={
          <span className="font-mono text-xs text-fg-muted">
            {hasUsableMeasurement ? 1 : 0} of {pools.length} measured
          </span>
        }
      >
        <p className="text-sm leading-relaxed text-fg-muted">
          Boundary liquidity is the amount Tailproof measured in one
          pool at a specific time, using stated rules. It is a
          measurement of that pool at that moment — not a live price,
          not a guarantee of how much could be traded now, and not the
          token&apos;s total liquidity across all pools. It is never
          summed across pools, and never presented as volume.
        </p>
        <p className="text-xs leading-relaxed text-fg-faint">
          Sources, kept apart: pool discovery is{" "}
          {report.degraded_mode
            ? "independent Solana RPC (degraded mode — CoinGecko unavailable)"
            : `CoinGecko (cached, checked ${formatGeneratedAt(generatedAt)})`}
          ; the boundary-liquidity measurement is independently
          verified on-chain (E4). EXACT classifies only the
          boundary-liquidity measurement — not the pool, not its
          creation time, not the token. The {identifiedOnlyCount}{" "}
          identified-only pools are named, not measured: their venue
          and creation time are shown below; no liquidity figure was
          retrieved for them.
        </p>

        <LiquidityPointChart
          obs={measuredObs && !measuredObs.error ? measuredObs : null}
          poolCreatedAt={measuredPool?.pool_created_at ?? null}
        />

        <PoolComparisonChart
          pools={pools}
          measured={selectedCandidate}
          measuredObs={selectedCandidateObservation}
          generatedAt={generatedAt}
          onSelectPool={onSelectPool}
        />
        <span id="liq" className="sr-only" />

        {measuredObs ? (
          <LiquidityObservationView obs={measuredObs} mode={mode} />
        ) : selectedCandidateObservation ? (
          <div className="space-y-2 border-y border-line py-3">
            <p className="text-sm leading-relaxed text-fg-muted">
              {selectedCandidateObservation.error
                ? "The selected pool measurement attempt returned an error."
                : selectedCandidateObservation.classification === "UNAVAILABLE"
                  ? "The selected pool has an observation classified UNAVAILABLE."
                  : "An observation exists for the selected pool, but it does not contain a usable classified boundary-liquidity figure."}
              {" "}No liquidity amount is reported; missing or unusable evidence is not zero.
            </p>
            {selectedCandidateObservation.limitation ? (
              <p className="text-xs leading-relaxed text-fg-faint">
                {selectedCandidateObservation.limitation}
              </p>
            ) : null}
          </div>
        ) : (
          <p className="text-sm text-fg-muted">
            {selectedCandidate
              ? "No liquidity observation was returned for the selected pool candidate."
              : "No pool was selected for a liquidity measurement in this check."}
          </p>
        )}

        {/* Exit simulation (report.executability, insight 04):
            Jupiter exit quotes for the measured pool — what a
            $500 / $2,500 / $10,000 sell would actually realise,
            each OBSERVED with its quote time, plus the
            CoinGecko-spot-vs-Jupiter gap in bps. Renders in both
            modes; older records without the field keep the
            explicit UNKNOWN fallback. */}
        <ExecutabilitySection
          executability={report.executability}
          executableLiquidity={report.executable_liquidity}
          manipulationCost={report.manipulation_cost}
          mode={mode}
        />

        {/* Owner scan (report.owner_scan): every in-scope pool
            found on-chain, each marked "in provider lists" or
            "on-chain-only", with vault balances when read and the
            coverage limit stated verbatim. An on-chain-only pool
            carries NO boundary-liquidity figure — its boundary
            liquidity is UNAVAILABLE, never a number. Renders in
            both modes; older records keep the explicit fallback. */}
        <div>
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
            On-chain owner scan
          </h3>
          {hasScan ? (
            <>
              <p className="text-sm leading-relaxed text-fg-muted">
                {(ownerScan?.pool_count ?? 0).toLocaleString("en-US")}{" "}
                in-scope pool(s) found on-chain;{" "}
                {(ownerScan?.on_chain_only_count ?? 0).toLocaleString(
                  "en-US",
                )}{" "}
                on-chain-only; provider lists{" "}
                {ownerScan?.provider_lists_complete
                  ? "complete"
                  : "incomplete"}
                . Scanned{" "}
                {(ownerScan?.owners_scanned ?? 0).toLocaleString("en-US")}{" "}
                census owners, as of{" "}
                {formatGeneratedAt(
                  ownerScan?.observed_at_utc ?? generatedAt,
                )}
                .
              </p>
              <p className="mt-1 text-xs leading-relaxed text-fg-faint">
                {ownerScan?.coverage}
              </p>
              <ul className="mt-3 space-y-2">
                {(ownerScan?.pools ?? []).map((pool) => (
                  <li
                    key={pool.address}
                    className="text-sm leading-relaxed text-fg-muted"
                  >
                    {mode === "verify" ? (
                      <a
                        href={solscanAccountUrl(pool.address)}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-xs break-all text-accent underline-offset-4 hover:underline"
                      >
                        {pool.address}
                      </a>
                    ) : (
                      <span className="font-mono text-xs">
                        {shortAddress(pool.address)}
                      </span>
                    )}{" "}
                    <Badge
                      variant={
                        pool.in_provider_lists ? "default" : "warn"
                      }
                    >
                      {pool.in_provider_lists
                        ? "in provider lists"
                        : "on-chain-only"}
                    </Badge>{" "}
                    {pool.dex ? `(${pool.dex})` : null}
                    {pool.vault_balances_verified ? (
                      <>
                        {" "}
                        — base vault{" "}
                        {pool.base_vault_amount_raw != null
                          ? `${formatInt(pool.base_vault_amount_raw)} raw units`
                          : "UNKNOWN"}
                        ; quote vault{" "}
                        {pool.quote_vault_amount_raw != null
                          ? `${formatInt(pool.quote_vault_amount_raw)} raw units`
                          : "UNKNOWN"}{" "}
                        (observed{" "}
                        {formatGeneratedAt(
                          pool.vault_balances_observed_at ??
                            generatedAt,
                        )}
                        ; vault mints verified).
                      </>
                    ) : pool.vault_balance_error ? (
                      <>
                        {" "}
                        — current vault balances UNKNOWN:{" "}
                        {pool.vault_balance_error}
                      </>
                    ) : (
                      <>
                        {" "}
                        — vault balances not read (bounded reads in
                        this check).
                      </>
                    )}
                    {pool.in_provider_lists ? null : (
                      <span className="text-fg">
                        {" "}
                        Boundary liquidity: UNAVAILABLE — this pool
                        has no boundary trade, so no
                        boundary-liquidity figure is reported.
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </>
          ) : ownerScan ? (
            <p className="text-sm leading-relaxed text-fg-muted">
              No owner scan ran for this investigation
              {ownerScan.error ? `: ${ownerScan.error}` : "."}
            </p>
          ) : (
            <p className="text-sm leading-relaxed text-fg-muted">
              No owner scan ran for this investigation.
            </p>
          )}
        </div>

        <div>
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
            What remains unknown
          </h3>
          <p className="text-sm leading-relaxed text-fg-muted">
            {identifiedOnlyCount} pools were identified but not
            measured. No liquidity figures are shown for them, because
            none were retrieved — their venue and creation time were
            retrieved and are shown above.
            {/* F3: the "none has been verified" claim is false on
                records where the migration link is attested — the
                link is shown in the Overview above instead. */}
            {attestedMigrationLinks(identity).length === 0 ? (
              <>
                {" "}
                No migration relationship is asserted for{" "}
                {identity.symbol ?? "this token"} — none has been verified.
              </>
            ) : null}
            {!hasUsableCurrentLiquidityRead ? (
              <>
                {" "}
                Current liquidity is also unknown: the measured figure
                is a historical measurement at T, not liquidity now.
              </>
            ) : currentLiquidityUsd == null ? (
              <>
                {" "}
                Current liquidity in USD is also unknown — no price was
                available — but the vaults&apos; native balances were
                observed above.
              </>
            ) : null}
          </p>
          {/* Audit 7.11: "migration relationship" needs a plain line. */}
          <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
            Migration relationship: {plainLine("Migration relationship")}
          </p>
        </div>
      </SpineSection>

      {/* D — Trading activity. */}
      <SpineSection
        id="trading"
        letter="D"
        title="Trading activity"
        question="What trading was measured?"
        description="What trading was measured in the pool's first 24 hours, and how complete that count is."
        soWhat={soWhatForSection("D", report)}
        legacyAnchor="mkt"
        state={
          market && !market.volume_complete ? (
            <Badge variant="warn">PARTIAL</Badge>
          ) : undefined
        }
      >
        {market ? (
          <>
            <p className="text-sm leading-relaxed text-fg-muted">
              {measuredPool ? "On the measured pool" : "On the selected pool candidate"}, in its first 24 hours (
              <span title={`${formatUtc(market.from_iso)} → ${formatUtc(market.to_iso)}`}>
                {formatUtcShort(market.from_iso)} →{" "}
                {formatUtcShort(market.to_iso)}
              </span>
              ):{" "}
              <span className="font-mono font-semibold text-fg tabular-nums">
                {market.trade_count !== null
                  ? formatInt(market.trade_count)
                  : "Unknown"}
              </span>{" "}
              trades,{" "}
              <span className="font-mono font-semibold text-fg tabular-nums">
                {market.volume_usd !== null
                  ? formatUsd(market.volume_usd)
                  : "Unknown"}
              </span>{" "}
              {market.volume_complete ? (
                <Badge variant="outline">Complete</Badge>
              ) : (
                <Badge variant="warn">PARTIAL</Badge>
              )}{" "}
              <span className="text-xs">(E5)</span>. This is a bounded
              measurement, not a live feed. Source: CoinGecko trade
              page — cached data from the stored report (checked{" "}
              {formatGeneratedAt(generatedAt)}), not live.
            </p>
            <p className="text-sm leading-relaxed text-fg-muted">
              {market.volume_complete ? (
                "The window was fully retrieved."
              ) : (
                <>
                  The trade page was capped at{" "}
                  {market.pages_fetched !== null
                    ? `${market.pages_fetched} pages × 100 trades`
                    : "200 pages × 100 trades"}
                  , so the figures are a lower bound.{" "}
                  <span className="font-medium text-fg">
                    {COVERAGE_CAPTION}
                  </span>
                </>
              )}
            </p>
            {/* Beginner readability (slice 3, plan §6.2): the
                "Aggregate measurement only" methodology paragraph
                is Evidence only — it explains why a chart is not
                drawn, not what was found. */}
            {mode === "verify" ? (
              <div className="border-y border-line py-3">
                <p className="text-sm font-semibold tracking-tight text-fg">
                  Aggregate measurement only
                </p>
                <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                  The stored report contains one first-24-hour aggregate for this
                  pool, not a price series or time-bucket breakdown. Tailproof
                  therefore shows the measured totals and their coverage below
                  instead of drawing a time-series chart from invented buckets.
                </p>
                <button
                  type="button"
                  onClick={() => onSelectEvidence("E5")}
                  className="mt-2 min-h-11 touch-manipulation text-sm font-medium text-accent underline-offset-4 hover:underline"
                >
                  Inspect the E5 market evidence →
                </button>
              </div>
            ) : null}
            <MeasuredPeriodChart
              id="C2"
              title="Volume history — first 24 hours"
              question="How much trading was observed in the pool's first 24 hours — and how much of the picture is missing?"
              valueLabel={
                market.volume_usd !== null
                  ? formatUsd(market.volume_usd)
                  : "Unknown"
              }
              barLabel={
                market.trade_count !== null
                  ? `${formatInt(market.trade_count)} trades · first 24 hours · ${measuredPool ? "measured pool" : "selected pool candidate"}`
                  : "First 24 hours · trade count unknown"
              }
              windowLabel={`${formatUtcShort(market.from_iso)} → ${formatUtcShort(market.to_iso)}`}
              partial={!market.volume_complete}
              pagesFetched={market.pages_fetched}
              tradeCount={market.trade_count}
              generatedAt={generatedAt}
              mode={mode}
              onSelect={() => onSelectEvidence("E5")}
            />
            <MarketSummaryView m={market} pools={pools} mode={mode} />

            <div>
              <h3 className="mb-2 text-sm font-semibold tracking-tight text-fg">
                Records
              </h3>
              <ul className="divide-y divide-line border-y border-line">
                {boundaryTradeEntry ? (
                  <li className="py-2.5">
                    <button
                      type="button"
                      onClick={() => onSelectRecord(boundaryTradeEntry)}
                      className="w-full touch-manipulation text-left text-sm text-fg-muted underline-offset-4 hover:text-fg hover:underline"
                    >
                      Record 1 of {report.evidence_entries.length} stored
                      — Boundary trade (Route C), stored evidence file,
                      sha256 (E4)
                    </button>
                  </li>
                ) : null}
                {walkEntries.map((e, i) => (
                  <li key={`${e.filename}-${e.sha256}`} className="py-2.5">
                    <button
                      type="button"
                      onClick={() => onSelectRecord(e)}
                      className="w-full touch-manipulation text-left text-sm text-fg-muted underline-offset-4 hover:text-fg hover:underline"
                    >
                      Record {i + 2} of {report.evidence_entries.length}{" "}
                      stored — Vault-walk page {i + 1} of{" "}
                      {walkEntries.length} (E4)
                    </button>
                  </li>
                ))}
                <li className="py-2.5 text-sm text-fg-muted">
                  {market.trade_count !== null
                    ? formatInt(market.trade_count)
                    : "Unknown"}{" "}
                  trades (aggregate) — first-24h trade page
                  {market.volume_complete ? ", complete" : ", capped"}. No
                  individual trade is listed — the count is an aggregate,
                  not a list of records. (E5)
                </li>
              </ul>
              {/* Audit 8.5: "sha256", "Vault-walk page" and "Route C"
                  need plain lines. Route C is defined under §A "What
                  was checked"; the two file terms are defined here. */}
              <p className="mt-2 text-xs leading-relaxed text-fg-muted">
                sha256: {plainLine("sha256")}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                Vault walk: {plainLine("Vault walk (walk)")}
              </p>
              {/* Beginner readability (glossary render coverage):
                  "Vaults" needs its plain line beside the
                  vault-walk records. */}
              <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                Vaults: {plainLine("Vaults")}
              </p>
              {measuredObs?.limitation ? (
                <p className="mt-2 text-xs leading-relaxed text-fg-faint">
                  Walk record: {measuredObs.limitation}
                </p>
              ) : null}
            </div>

            <div>
              <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
                What remains unknown
              </h3>
              <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-muted">
                {!(market?.volume_complete ?? false) && (
                  <li>
                    Trading beyond the page cap — {COVERAGE_CAPTION}
                  </li>
                )}
                <li>
                  {market.volume_complete
                    ? "No individual trade is listed — the count is an aggregate, not a list of records."
                    : "No individual trade is listed — the count is an aggregate from the capped trade page, not a list of records."}
                </li>
                <li>
                  No buy/sell split is surfaced in this report,
                  although the raw trade data carries it.
                </li>
                <li>
                  No price history for this pool — the figures above
                  describe the pool&apos;s first 24 hours, not the
                  trailing 24 hours and not current activity.
                </li>
                {/* Beginner readability (slice 3, plan §6.2): the
                    activity-over-time (C6) paragraph is Evidence
                    only — it explains why a chart is not drawn, not
                    what was found. */}
                {mode === "verify" ? (
                  <li>
                    The activity-over-time view (C6) is this same
                    measured period — one aggregate, not a second
                    series. No per-bucket breakdown is drawn: the engine
                    stores the aggregate count for the window, not a
                    bucket series; splitting it would invent data.
                  </li>
                ) : null}
              </ul>
              {/* Audit 8.6: "buy/sell split" and the aggregate terms
                  need plain lines. */}
              <p className="mt-2 text-xs leading-relaxed text-fg-muted">
                Buy/sell split: {plainLine("Buy/sell split")}
              </p>
              <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                Aggregates: {plainLine("Aggregates / time buckets")}
              </p>
            </div>
          </>
        ) : (
          <p className="text-sm text-fg-muted">
            No market summary was produced for this check.
          </p>
        )}
      </SpineSection>

      {/* C — Holders and distribution: the holder census renders
          when the engine retrieved one; Route 1 renders the
          largest token accounts when the engine retrieved them;
          older records keep the explicit unpopulated text state.
          No empty chart, no zeros, no "coming soon". */}
      <SpineSection
        id="holders"
        letter="C"
        title="Holders and distribution"
        question="Who holds it?"
        description={
          hasCensus
            ? `${(holderCensus?.holder_count ?? 0).toLocaleString("en-US")} holders (distinct owners), as of ${formatGeneratedAt(holderCensus?.observed_at_utc ?? generatedAt)}.`
            : hasLargest
              ? `The ${largestAccounts?.accounts_returned ?? largestAccounts?.accounts?.length ?? 0} largest token accounts, as of ${formatGeneratedAt(largestAccounts?.observed_at_utc ?? generatedAt)}.`
              : "Who holds this token — not established by this investigation."
        }
        soWhat={soWhatForSection("C", report)}
        state={
          hasCensus ? (
            <Badge variant="default">OBSERVED — holder census</Badge>
          ) : hasLargest ? (
            <Badge variant="default">OBSERVED — largest accounts</Badge>
          ) : (
            <Badge variant="muted">Not yet established</Badge>
          )
        }
      >
        {hasCensus ? (
          <>
            <p className="text-sm leading-relaxed text-fg-muted">
              Holder census: {plainLine("Holder census")}
            </p>
            <p className="mt-1 text-sm leading-relaxed text-fg-muted">
              {(holderCensus?.holder_count ?? 0).toLocaleString("en-US")}{" "}
              holders — distinct wallets holding{" "}
              {identity.symbol ?? "this token"}, counted once each
              however many accounts they hold — as of{" "}
              {formatGeneratedAt(
                holderCensus?.observed_at_utc ?? generatedAt,
              )}
              .{" "}
              {(holderCensus?.account_count ?? 0).toLocaleString("en-US")}{" "}
              token accounts in total, of which{" "}
              {(holderCensus?.zero_balance_account_count ?? 0).toLocaleString(
                "en-US",
              )}{" "}
              hold nothing. This is a snapshot at that time, not
              the holders at any earlier time.
            </p>
            <ul className="mt-3 space-y-1 text-sm leading-relaxed text-fg-muted">
              <li>
                Top 10 holders:{" "}
                {formatPct(holderCensus?.top_10_share_pct)} of supply.
              </li>
              {typeof holderCensus?.top_10_non_vault_share_pct ===
              "number" ? (
                <li>
                  Top 10 non-vault holders:{" "}
                  {formatPct(
                    holderCensus.top_10_non_vault_share_pct,
                  )}{" "}
                  of supply. Labelled pool vaults are excluded from
                  this concentration figure
                  {typeof holderCensus.pool_vault_share_pct ===
                    "number" &&
                  holderCensus.pool_vault_share_pct > 0
                    ? ` — they hold ${formatPct(holderCensus.pool_vault_share_pct)} of supply across ${holderCensus.labelled_pool_vault_owner_count ?? 0} vault owner(s), other people's liquidity rather than supply under one holder's control`
                    : ""}
                  , and remain labelled in the census.
                </li>
              ) : null}
              <li>
                Top 25 holders:{" "}
                {formatPct(holderCensus?.top_25_share_pct)} of supply.
              </li>
              <li>
                Top 50 holders:{" "}
                {formatPct(holderCensus?.top_50_share_pct)} of supply.
              </li>
              <li>
                Top 100 holders:{" "}
                {formatPct(holderCensus?.top_100_share_pct)} of supply.
              </li>
              <li>
                The remaining{" "}
                {Math.max(
                  (holderCensus?.holder_count ?? 0) - 100,
                  0,
                ).toLocaleString("en-US")}{" "}
                holders (the long tail):{" "}
                {formatPct(holderCensus?.long_tail_share_pct)} of
                supply.
              </li>
            </ul>
            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
              Long tail: {plainLine("Long tail")}
            </p>
            <p className="mt-1 text-sm leading-relaxed text-fg-muted">
              This is the raw distribution: one person can hold
              this token in many wallets, so the real concentration
              could be higher than these shares show. Known pool
              vaults stay labelled and visible in this census;
              they are excluded only from the top-10 non-vault
              concentration figure above.
            </p>
          </>
        ) : null}
        {hasLargest ? (
          <>
            <p className="text-sm leading-relaxed text-fg-muted">
              Largest token accounts:{" "}
              {plainLine("Largest token accounts")}
            </p>
            <p className="mt-1 text-sm leading-relaxed text-fg-muted">
              These are the largest token accounts, not verified human
              holders — pool vaults are included. Known vaults are
              labelled; unrecognised pool vaults may remain in this
              list.{" "}
              {hasCensus
                ? "The holder count comes from the census above, not from this list, and no historical claim is made from it."
                : "No holder count is established by this list, and no historical claim is made from it."}
            </p>
            <ul className="mt-3 space-y-2">
              {largestAccounts?.accounts?.map((account, index) => (
                <li
                  key={account.address}
                  className="text-sm leading-relaxed text-fg-muted"
                >
                  <span className="font-medium text-fg">
                    #{index + 1}
                  </span>{" "}
                  {mode === "verify" ? (
                    <a
                      href={solscanAccountUrl(account.address)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-xs break-all text-accent underline-offset-4 hover:underline"
                    >
                      {account.address}
                    </a>
                  ) : (
                    <span className="font-mono text-xs">
                      {shortAddress(account.address)}
                    </span>
                  )}{" "}
                  — {formatTokenAmount(account.amount_raw, decimalsOk)}{" "}
                  {symbol} (
                  {formatPct(account.share_of_supply_pct)} of supply)
                  {account.vault_label ? (
                    <span className="text-fg-faint">
                      {" "}
                      — {account.vault_label}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
            <p className="mt-2 text-sm leading-relaxed text-fg-muted">
              Together, the{" "}
              {largestAccounts?.accounts_returned ??
                largestAccounts?.accounts?.length ??
                0}{" "}
              largest token accounts hold{" "}
              {formatPct(largestAccounts?.total_share_of_supply_pct)}{" "}
              of supply.
            </p>
            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
              Share of supply: {plainLine("Share of supply")}
            </p>
            {mintFacts && !mintFacts.error ? (
              <div className="mt-3">
                <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
                  Supply and authorities
                </h3>
                <p className="text-sm leading-relaxed text-fg-muted">
                  Current supply:{" "}
                  {mintFacts.supply != null
                    ? `${formatTokenAmount(mintFacts.supply, decimalsOk)} ${symbol}`
                    : "Unknown"}
                  . Mint authority:{" "}
                  {mintFacts.mint_authority
                    ? shortAddress(mintFacts.mint_authority)
                    : "disabled (none)"}
                  . Freeze authority:{" "}
                  {mintFacts.freeze_authority
                    ? shortAddress(mintFacts.freeze_authority)
                    : "disabled (none)"}
                  .
                </p>
                <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                  Mint authority: {plainLine("Mint authority")}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                  Freeze authority: {plainLine("Freeze authority")}
                </p>
              </div>
            ) : null}
            <div className="mt-3">
              <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
                What remains unknown
              </h3>
              <p className="text-sm leading-relaxed text-fg-muted">
                {hasCensus
                  ? "How long each account has held. No holder is labelled — an address is never called an insider, team wallet, fund, or whale, and no attribution is inferred."
                  : "How many holders there are in total, and how long each account has held. No holder is labelled — an address is never called an insider, team wallet, fund, or whale, and no attribution is inferred."}
              </p>
              {/* Audit 9.3: the insider labels need a plain line. */}
              <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
                Insider / team wallet / fund / whale:{" "}
                {plainLine("Insider / team wallet / fund / whale")}
              </p>
            </div>
          </>
        ) : largestAccounts?.error ? (
          <p className="text-sm leading-relaxed text-fg-muted">
            Largest token accounts UNKNOWN — the lookup failed (
            {largestAccounts.error}). No account list is reported for
            this investigation.
          </p>
        ) : hasCensus ? (
          <div>
            <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
              What remains unknown
            </h3>
            <p className="text-sm leading-relaxed text-fg-muted">
              The largest token accounts were not retrieved in this
              check. How long each account has held is also unknown.
              No holder is labelled — an address is never called an
              insider, team wallet, fund, or whale, and no
              attribution is inferred.
            </p>
            {/* Audit 9.3: the insider labels need a plain line. */}
            <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
              Insider / team wallet / fund / whale:{" "}
              {plainLine("Insider / team wallet / fund / whale")}
            </p>
          </div>
        ) : (
          <>
            <p className="text-sm leading-relaxed text-fg-muted">
              This question cannot be answered for this investigation. No
              holder census was retrieved — no distribution, no top
              holders, no seniority breakdown. The reason is stated
              plainly:{" "}
              {holderCensus?.error ??
                "no holder retrieval ran for this investigation."}
            </p>
            <HolderDistributionChart />
            <p className="text-xs leading-relaxed text-fg-faint">
              This section is text, not a visualisation, until the engine
              can populate it. No empty chart, no zero-holder figure, no
              &lsquo;coming soon&rsquo;.
            </p>
            <div>
              <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
                What remains unknown
              </h3>
              <p className="text-sm leading-relaxed text-fg-muted">
                Everything in this section: who holds{" "}
                {identity.symbol ?? "this token"}, in what amounts, and for
                how long. No holder is labelled — an address is never
                called an insider, team wallet, fund, or whale, and no
                attribution is inferred. What would populate this section:
                a holder snapshot at a stated time, with the exclusion set
                specified.
              </p>
              {/* Audit 9.3: the insider labels need a plain line. */}
              <p className="mt-1.5 text-xs leading-relaxed text-fg-muted">
                Insider / team wallet / fund / whale:{" "}
                {plainLine("Insider / team wallet / fund / whale")}
              </p>
            </div>
          </>
        )}
      </SpineSection>

      {/* E — Wallet relationships: the transfer trace when one
          was walked (observed direct transfers, same findings
          in both modes), otherwise the explicit unpopulated
          state + the clearly-marked future-capability
          demonstration (C7). */}
      <SpineSection
        id="relationships"
        letter="E"
        title="Wallet relationships"
        question="How do participants relate?"
        description={
          hasTrace
            ? `${transferTrace?.transfer_count ?? 0} direct transfer${(transferTrace?.transfer_count ?? 0) === 1 ? "" : "s"} observed across ${transferTrace?.wallets_traced ?? 0} traced wallet${(transferTrace?.wallets_traced ?? 0) === 1 ? "" : "s"} — transfers only, not relationships.`
            : "Whether wallets are linked through this token — not established by this investigation."
        }
        soWhat={soWhatForSection("E", report)}
        state={
          hasTrace ? (
            <Badge variant="info">OBSERVED — transfer trace</Badge>
          ) : (
            <Badge variant="muted">Not yet established</Badge>
          )
        }
      >
        {hasTrace && transferTrace ? (
          <>
            <TransferTraceList
              trace={transferTrace}
              mode={mode}
              decimalsOk={decimalsOk}
              symbol={symbol}
            />
            <p className="text-sm leading-relaxed text-fg-muted">
              Interaction alone is not a relationship — two wallets
              in one transaction, a shared pool, or a shared
              counterparty establishes interaction, nothing more.
            </p>
            {/* Audit 10.1: "funding graph", "clustering rule" and
                "counterparty" need plain lines. */}
            <p className="text-xs leading-relaxed text-fg-muted">
              Funding graph / clustering rule:{" "}
              {plainLine("Funding graph / clustering rule")}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
              Counterparty: {plainLine("Counterparty")}
            </p>
            <div>
              <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
                What remains unknown
              </h3>
              <p className="text-sm leading-relaxed text-fg-muted">
                Whether any of these wallets are related, under
                common control, or coordinating — observed transfers
                do not establish that, and no relationship is
                inferred from them. Transfers by wallets other than
                the traced ones are not covered, and where a
                window is BOUNDED the earlier history of that
                wallet has not been walked yet. No holder is
                labelled — an address is never called an insider,
                team wallet, fund, or whale, and no attribution is
                inferred.
              </p>
            </div>
          </>
        ) : (
          <>
            <p className="text-sm leading-relaxed text-fg-muted">
              No wallet relationships are established by this
              investigation. No funding graph exists, no clustering rule
              is specified, and no provider supplies one.
            </p>
            {transferTrace ? (
              <p className="text-sm leading-relaxed text-fg-muted">
                A transfer trace was attempted but did not produce a
                walked window:{" "}
                {transferTrace.error ??
                  "no trace record was produced for this investigation."}
              </p>
            ) : (
              <p className="text-sm leading-relaxed text-fg-muted">
                No transfer trace ran for this investigation.
              </p>
            )}
            <p className="text-sm leading-relaxed text-fg-muted">
              Interaction alone is not a relationship — two wallets in one
              transaction, a shared pool, or a shared counterparty
              establishes interaction, nothing more.
            </p>
            {/* Audit 10.1: "funding graph", "clustering rule" and
                "counterparty" need plain lines. */}
            <p className="text-xs leading-relaxed text-fg-muted">
              Funding graph / clustering rule:{" "}
              {plainLine("Funding graph / clustering rule")}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-fg-muted">
              Counterparty: {plainLine("Counterparty")}
            </p>
            <WalletFlowsDemo />
            <div>
              <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
                What remains unknown
              </h3>
              <p className="text-sm leading-relaxed text-fg-muted">
                Everything in this section: which wallets transacted with
                each other, shared counterparties, and common tokens. No
                relationship is established for this investigation, and
                none is inferred from co-occurrence — interaction alone is
                not a relationship. What would populate this section: a
                transfer set with from/to, value, and timestamp, plus a
                stated clustering rule.
              </p>
            </div>
          </>
        )}
      </SpineSection>

      {/* F — Evidence and verification: the persistent layer + index
          at the foot of the spine. */}
      <SpineSection
        id="evidence"
        letter="F"
        title="Evidence and verification"
        question="What record supports each conclusion?"
        description="Every record behind the findings above, each with a link you can check."
        soWhat={soWhatForSection("F", report)}
        legacyAnchor="evid"
        walkthrough="verify"
        state={
          <span className="font-mono text-xs text-fg-muted">
            Evidence · {report.evidence_entries.length} file
            {report.evidence_entries.length === 1 ? "" : "s"}
          </span>
        }
      >
        <EvidenceIndex
          report={report}
          mode={mode}
          investigationId={investigation.investigation_id}
          onSelectRef={onSelectEvidence}
        />
        <div>
          <h3 className="mb-1 text-sm font-semibold tracking-tight text-fg">
            What remains unknown
          </h3>
          <p className="text-sm leading-relaxed text-fg-muted">
            This index lists only the records this investigation
            stored — it does not establish that no other record
            exists, and pools that were only identified have no
            evidence here, because nothing was retrieved for them.
          </p>
        </div>
      </SpineSection>

      {/* G — Risk-relevant facts (Route 4, report §10): the facts
          that bear on risk, each with its value, evidence,
          observation time and classification, plus what it means
          and what it does not establish. Facts only — the section
          draws no risk conclusion. Rendered from
          report.risk_facts in both modes: the same facts, the
          same classifications, the same verdict. Only an
          authority address is mode-aware (shortened in
          Understand, full + Solscan link in Evidence), as in §C.
          Older records predate the section and render the
          explicit not-recorded state. */}
      <SpineSection
        id="risk-facts"
        letter="G"
        title="Risk-relevant facts"
        question="What do the facts say?"
        description={
          report.risk_facts
            ? "The risk-relevant facts with their evidence — what each fact means, and what it does not establish. Passing these checks does not prove a token is risk-free: they state what was measured, and draw no risk conclusion."
            : "The risk-relevant facts with their evidence — what each fact means, and what it does not establish."
        }
        soWhat={soWhatForSection("G", report)}
        state={
          report.risk_facts ? (
            <Badge variant="muted">Facts only — no verdict</Badge>
          ) : (
            <Badge variant="muted">Not recorded</Badge>
          )
        }
      >
        {report.risk_facts ? (
          <>
            {/* L6 three honest states (readability programme) —
                the same three states named in the conclusion
                block, as they stand in this section: the facts
                below are the evidence of risk, stated as facts. */}
            <p className="mb-4 text-sm leading-relaxed text-fg-muted">
              <span className="font-semibold text-fg">
                Evidence of risk:{" "}
              </span>
              {riskStates.evidenceOfRisk}{" "}
              <span className="font-semibold text-fg">
                Absence of detected risk:{" "}
              </span>
              {riskStates.absenceOfDetectedRisk}{" "}
              <span className="font-semibold text-fg">
                Insufficient evidence:{" "}
              </span>
              {riskStates.insufficientEvidence}
            </p>
            <ol className="space-y-5">
            {report.risk_facts.map((fact) => (
              <li key={fact.id}>
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm leading-relaxed">
                  <FindingLevelTag level={fact.classification} />
                  <span className="font-medium text-fg">
                    {fact.subject}
                  </span>
                </p>
                <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                  {fact.value}
                  {fact.address ? (
                    <>
                      {" "}
                      {mode === "verify" ? (
                        <a
                          href={solscanAccountUrl(fact.address)}
                          target="_blank"
                          rel="noreferrer"
                          className="font-mono text-xs break-all text-accent underline-offset-4 hover:underline"
                        >
                          {fact.address}
                        </a>
                      ) : (
                        <span className="font-mono text-xs">
                          {shortAddress(fact.address)}
                        </span>
                      )}
                    </>
                  ) : null}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                  Evidence: {fact.evidence} — observed{" "}
                  {formatGeneratedAt(fact.observed_at_utc)}.{" "}
                  {/* Freshness M3: the fact's own recorded
                      observation time. */}
                  <ClaimFreshness observedAt={fact.observed_at_utc} />
                </p>
                <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                  What this means: {fact.means}
                </p>
                <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                  What this does not establish:{" "}
                  {fact.does_not_establish}
                </p>
                {fact.id === "liquidity_lock" ? (
                  <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                    Liquidity lock: {plainLine("Liquidity lock")}
                  </p>
                ) : null}
                {fact.id === "deployer_share" ? (
                  <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                    Deployer share: {plainLine("Deployer share")}
                  </p>
                ) : null}
              </li>
            ))}
          </ol>
          </>
        ) : (
          <p className="text-sm leading-relaxed text-fg-muted">
            This investigation predates the risk-relevant facts
            section (§10 of the report); no risk facts were recorded
            for it. Nothing here says whether the token is safe or
            risky — that conclusion is not drawn.{" "}
            <span className="font-semibold text-fg">
              Evidence of risk:{" "}
            </span>
            none recorded here.{" "}
            <span className="font-semibold text-fg">
              Absence of detected risk:{" "}
            </span>
            {riskStates.absenceOfDetectedRisk}{" "}
            <span className="font-semibold text-fg">
              Insufficient evidence:{" "}
            </span>
            {riskStates.insufficientEvidence}
          </p>
        )}
      </SpineSection>

      {/* H — Source disagreements (report §11): both values for
          every compared pair; a disagreement is UNKNOWN, never
          resolved silently. Older records predate the section and
          render the explicit not-recorded state. */}
      <SpineSection
        id="source-disagreements"
        letter="H"
        title="Source disagreements"
        question="Do the sources agree?"
        description="Where two sources report the same fact, both values with their source and observation time — disagreements stay UNKNOWN."
        soWhat={soWhatForSection("H", report)}
        state={
          report.disagreements ? (
            <Badge variant="muted">Both values shown</Badge>
          ) : (
            <Badge variant="muted">Not recorded</Badge>
          )
        }
      >
        <DisagreementSection
          disagreements={report.disagreements}
          mode={mode}
        />
      </SpineSection>

      {/* I — Adversarial review (report §12): each material
          finding challenged with the evidence in the record.
          Surviving never means safe; not-run challenges stay
          open; a failed challenge is recorded and revision
          goes through R6, never an edit here. */}
      <SpineSection
        id="adversarial-review"
        letter="I"
        title="Adversarial review"
        question="Would the findings survive an attempt to disprove them?"
        description="For each material finding: what evidence would overturn it, whether that evidence exists in this record, and why the conclusion was retained or not."
        soWhat={soWhatForSection("I", report)}
        state={
          report.adversarial_review ? (
            <Badge variant="muted">
              {report.adversarial_review.summary.survived}{" "}
              survived (as scoped; not a safety claim)
              {" · "}
              {report.adversarial_review.summary.did_not_survive}{" "}
              did not
              {" · "}
              {report.adversarial_review.summary.not_run} not run
            </Badge>
          ) : (
            <Badge variant="muted">Not recorded</Badge>
          )
        }
      >
        <AdversarialSection review={report.adversarial_review} />
      </SpineSection>
    </div>
  );
}
