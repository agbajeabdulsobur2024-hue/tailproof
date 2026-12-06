/**
 * InvestigationWorkspace — the investigation desk.
 *
 * Three zones on desktop: (1) the top zone — persistent
 * investigation header (token identity, engine verdict verbatim,
 * Understand/Verify mount point, investigation context); (2) the
 * main zone — the spine (Sections A–F) with the section rail
 * beside it; (3) the detail zone — the deep-dive / evidence panel,
 * rendered by InvestigationPage in the right-hand column when a
 * selection is open. Single-column re-flow on mobile, with the
 * detail panel as a bottom sheet.
 *
 * The design decision is closed: no redesign, no new direction, no
 * layout/UX change. This file composes the spine; it does not
 * restyle it.
 *
 * Understand/Verify + walkthrough integration points (see the
 * mount-point contract in the delivery report):
 * - `mode` / `onModeChange` live on InvestigationPage; this
 *   workspace receives the current `mode` and renders the spine
 *   accordingly (Evidence adds detail in place; nothing moves).
 *   The mode values stay "understand" | "verify"; the user-facing
 *   labels are "Verdict" | "Evidence" (founder, 6 Dec 2026).
 * - `modeToggle` is the sibling Verdict/Evidence toggle component,
 *   rendered in the header zone when supplied. Until it is wired,
 *   the header states the current mode in plain text.
 * - `walkthrough` is the sibling walkthrough node, rendered in the
 *   header area below the header. Spine sections carry
 *   `data-walkthrough="identify|explore|interpret|verify"` anchors.
 */

import { useMemo } from "react";
import { ReportHeader, ReportView, type WorkspaceMode } from "@/components/ReportView";
import {
  SPINE_SECTIONS,
  SpineRail,
  scrollToSpineSection,
  useActiveSpineSection,
} from "@/components/SpineRail";
import type { EvidenceRefId } from "@/components/EvidenceIndex";
import type { WorkspaceSelection } from "@/components/DetailPanel";
import type { EvidenceEntry, Investigation } from "@/lib/types";
import { formatGeneratedAt, shortAddress } from "@/lib/format";

/** The seeded JOB record (API_CONTRACT.md §1): the only record for
 *  which the prototype-replay note applies. Any other record is a
 *  live investigation result, not a replay. */
const SEEDED_JOB_INVESTIGATION_ID =
  "aa440eb7c9ec487884b20011717af3f9";

export type { WorkspaceSelection };

export function InvestigationWorkspace({
  investigation,
  mode,
  onModeChange,
  modeToggle,
  walkthrough,
  onSelectPool,
  onSelectEvidence,
  onSelectRecord,
}: {
  investigation: Investigation;
  mode: WorkspaceMode;
  onModeChange: (mode: WorkspaceMode) => void;
  /** Sibling Verdict/Evidence toggle, rendered in the header zone
   *  when supplied — either as a node, or as a render function
   *  receiving `{ mode, onModeChange }`. Falls back to a plain-text
   *  mode label. */
  modeToggle?:
    | React.ReactNode
    | ((props: {
        mode: WorkspaceMode;
        onModeChange: (mode: WorkspaceMode) => void;
      }) => React.ReactNode);
  /** Sibling walkthrough node, rendered in the header area. */
  walkthrough?: React.ReactNode;
  onSelectPool: (poolAddress: string) => void;
  onSelectEvidence: (ref: EvidenceRefId) => void;
  onSelectRecord: (entry: EvidenceEntry) => void;
}) {
  const report = investigation.report;
  const identity = report?.identity;
  const tokenName = identity?.name ?? "Unknown token";
  const tokenSymbol = identity?.symbol;
  const ready = investigation.status === "completed" && report !== null;
  const sectionIds = useMemo(
    () => SPINE_SECTIONS.map((s) => s.id),
    [],
  );
  const activeId = useActiveSpineSection(sectionIds, ready);
  const isSeededJob =
    investigation.investigation_id === SEEDED_JOB_INVESTIGATION_ID;
  /* Rail notes are derived from this investigation's own record —
     never hardcoded JOB figures (the static SPINE_SECTIONS notes
     are the fallback shape only). */
  const sections = useMemo(() => {
    const pools = report?.identity.pools ?? [];
    const measuredPairs = (report?.liquidity_observations ?? [])
      .map((observation) => ({
        observation,
        pool: pools.find(
          (pool) =>
            pool.address === observation.pool && pool.measurable_candidate,
        ) ?? null,
      }))
      .filter(
        ({ observation, pool }) =>
          pool !== null &&
          !observation.error &&
          Boolean(observation.classification) &&
          observation.classification !== "UNAVAILABLE" &&
          observation.boundary_liquidity_usd !== null,
      );
    const measuredAddresses = new Set(
      measuredPairs.map(({ pool }) => pool!.address),
    );
    const measured = measuredAddresses.size;
    const selectedCandidate =
      measuredPairs[0]?.pool ??
      pools.find((pool) => pool.measurable_candidate) ??
      null;
    const market = report?.market.find((item) =>
      selectedCandidate ? item.pool === selectedCandidate.address : false,
    ) ?? null;
    return SPINE_SECTIONS.map((s) => {
      if (s.id === "liquidity")
        return { ...s, note: `${measured} of ${pools.length} measured` };
      if (s.id === "trading")
        return {
          ...s,
          note: market
            ? market.volume_complete
              ? "Complete"
              : "PARTIAL"
            : "No market summary",
        };
      return s;
    });
  }, [report]);

  return (
    <div className="space-y-6">
      {/* Top zone — persistent investigation header. */}
      <div className="space-y-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            {tokenName}
            {tokenSymbol ? (
              <span className="text-fg-muted"> / {tokenSymbol}</span>
            ) : null}
          </h1>
          <p className="mt-1 font-mono text-xs text-fg-faint break-all">
            {investigation.mint}
          </p>
          <p className="mt-1 text-xs text-fg-faint">
            Investigation {shortAddress(investigation.investigation_id, 8, 6)}
            {identity?.confidence
              ? ` · Identity ${identity.confidence}`
              : ""}
            {report?.generated_at_utc
              ? ` · Generated ${formatGeneratedAt(report.generated_at_utc)}`
              : ""}
          </p>
        </div>

        {isSeededJob && report ? (
          <p className="border border-line bg-surface-2 px-3 py-2 text-xs leading-relaxed text-fg-muted">
            Seeded record — prototype replay, not a live investigation.
            This screen replays the seeded JOB record from{" "}
            {formatGeneratedAt(report.generated_at_utc)} (investigation{" "}
            {shortAddress(investigation.investigation_id, 8, 6)}).
            Nothing here is current market activity.
          </p>
        ) : null}

        {/* Verdict/Evidence mount point. The sibling toggle renders
            here when the integration agent supplies it (node, or
            render function receiving the live mode + setter); until
            then the header states the mode in plain text. The toggle
            (or its absence) never moves a finding. */}
        {typeof modeToggle === "function"
          ? modeToggle({ mode, onModeChange })
          : (modeToggle ?? (
              <p className="text-xs leading-relaxed text-fg-muted">
                <span className="font-mono font-semibold text-fg">
                  {mode === "verify" ? "Evidence" : "Verdict"} mode
                </span>{" "}
                — Evidence adds detail. It never changes a finding, a
                classification, or the verdict.
              </p>
            ))}

        {/* Walkthrough slot: the sibling walkthrough node renders in
            the header area. It never covers a finding, a
            classification tag, the verdict, or an explorer link. */}
        {walkthrough}
      </div>

      {/* Verdict + overview line (ReportHeader), full content width. */}
      <ReportHeader investigation={investigation} />

      {/* Main zone — rail + spine. */}
      <div className="lg:grid lg:grid-cols-[176px_minmax(0,1fr)] lg:gap-8">
        <SpineRail
          sections={sections}
          activeId={activeId}
          onNavigate={scrollToSpineSection}
        />
        <div className="min-w-0">
          <ReportView
            investigation={investigation}
            mode={mode}
            onSelectPool={onSelectPool}
            onSelectEvidence={onSelectEvidence}
            onSelectRecord={onSelectRecord}
          />
        </div>
      </div>
    </div>
  );
}
