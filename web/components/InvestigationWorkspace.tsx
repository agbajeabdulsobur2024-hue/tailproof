/**
 * InvestigationWorkspace — the investigation desk.
 *
 * The report header (ReportHeader in ReportView.tsx) renders the
 * token title, identity line, seeded-record notice, verdict and
 * KPI telemetry — this workspace does not duplicate any of it.
 * Below the header: (1) the main zone — the spine (Sections A–F)
 * with the section rail beside it; (2) the detail zone — the
 * deep-dive / evidence panel, rendered by InvestigationPage in
 * the right-hand column when a selection is open. Single-column
 * re-flow on mobile, with the detail panel as a bottom sheet.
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
 * - The Verdict/Evidence switch is VerdictEvidenceTabs, rendered
 *   by ReportHeader between the KPI grid and the Verdict & Reason
 *   card (spec §6.1 item 3). The old `modeToggle` header-zone
 *   slot was removed 6 Dec 2026 once ReportHeader rendered the
 *   Tabs — the Tabs are the only mode switch.
 * - `walkthrough` is the sibling walkthrough node, rendered in the
 *   header area below the header. Spine sections carry
 *   `data-walkthrough="identify|explore|interpret|verify"` anchors.
 */

import { useMemo } from "react";
import { ReportHeader, ReportView, type WorkspaceMode } from "@/components/ReportView";
import { AgentStrip } from "@/components/AgentStrip";
import {
  SPINE_SECTIONS,
  SpineRail,
  scrollToSpineSection,
  useActiveSpineSection,
} from "@/components/SpineRail";
import type { EvidenceRefId } from "@/components/EvidenceIndex";
import type { WorkspaceSelection } from "@/components/DetailPanel";
import { hasLargestAccounts, hasTransferTrace } from "@/lib/plainLanguage";
import type { EvidenceEntry, Investigation } from "@/lib/types";

export type { WorkspaceSelection };

export function InvestigationWorkspace({
  investigation,
  mode,
  onModeChange,
  walkthrough,
  onSelectPool,
  onSelectEvidence,
  onSelectRecord,
  showAgentStrip,
  agentObjective,
}: {
  investigation: Investigation;
  mode: WorkspaceMode;
  onModeChange: (mode: WorkspaceMode) => void;
  /** Sibling walkthrough node, rendered in the header area. */
  walkthrough?: React.ReactNode;
  onSelectPool: (poolAddress: string) => void;
  onSelectEvidence: (ref: EvidenceRefId) => void;
  onSelectRecord: (entry: EvidenceEntry) => void;
  /** F1 (readability programme): show the "How this was
   *  investigated" strip for stored/seeded reports. The parent
   *  owns the gate (no linked turn — live runs already show the
   *  linked task above the header); the workspace owns the
   *  position: directly after the header, before the spine
   *  sections, so the reader meets it in the primary reading
   *  path instead of ~87% down the page after all sections. */
  showAgentStrip?: boolean;
  /** The objective the agent understood, when the parent has one. */
  agentObjective?: string | null;
}) {
  const report = investigation.report;
  const ready = investigation.status === "completed" && report !== null;
  const sectionIds = useMemo(
    () => SPINE_SECTIONS.map((s) => s.id),
    [],
  );
  const activeId = useActiveSpineSection(sectionIds, ready);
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
      if (s.id === "holders")
        return {
          ...s,
          label: hasLargestAccounts(report)
            ? "C · Holders and distribution — Largest accounts"
            : s.label,
        };
      /* E — the static label ("— Not yet established") is the
         no-trace fallback only. A walked transfer trace means
         wallet transfer records were retrieved, so the label
         names the trace instead. */
      if (s.id === "relationships")
        return {
          ...s,
          label: hasTransferTrace(report)
            ? "E · Wallet relationships — Transfer trace"
            : s.label,
        };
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
    <div className="flex flex-col gap-6">
      {/* Walkthrough slot: the sibling walkthrough node renders in
          the header area, above the report header. It never covers
          a finding, a classification tag, the verdict, or an
          explorer link. The Verdict/Evidence Tabs are NOT here:
          ReportHeader renders them between the KPI grid and the
          Verdict card (spec §6.1 item 3). */}
      {/* On phones the walkthrough links move below the report
          header so the Beginner gist is in the first screen
          (visual order only; DOM order unchanged). */}
      <div className="space-y-3 max-sm:order-2">
        {walkthrough}
      </div>

      {/* Verdict + overview line (ReportHeader), full content width.
          The Tabs control lives inside ReportHeader, after the KPI
          grid and before the Verdict card. */}
      <div className="max-sm:order-1">
        <ReportHeader
          investigation={investigation}
          mode={mode}
          onModeChange={onModeChange}
        />
      </div>

      {/* L5 (readability programme, Phase 1) — moved up in F1:
          "How this was investigated" sits directly after the
          header, before the spine sections. It renders only what
          the stored record carries (action trace when present,
          engine-run facts otherwise; the stored task link and
          objective when present, F4 Phase 2) and states the
          recorded gaps instead of filling them in. */}
      {showAgentStrip && ready ? (
        <div className="max-sm:order-3">
        <AgentStrip
          investigation={investigation}
          objective={agentObjective ?? null}
        />
        </div>
      ) : null}

      {/* Main zone — rail + spine. The grid is `xl:` because the
          rail itself is `xl:block` / `xl:hidden` (SpineRail): at
          1024–1279px the rail is a horizontal jump bar, so the
          176px rail column must not exist there either — a `lg:`
          grid left an empty gap at that width. */}
      <div className="xl:grid xl:grid-cols-[176px_minmax(0,1fr)] xl:gap-8 max-sm:order-4">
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
