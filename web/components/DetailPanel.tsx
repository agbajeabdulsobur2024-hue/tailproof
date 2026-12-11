/**
 * Detail panel — the deep-dive / evidence-detail shell.
 *
 * DESIGN_INVENTORY.md §2: deep-dives are contextual panels opened
 * from a finding. Desktop: a panel beside the spine (here it
 * occupies the workspace's right-hand zone; the spine stays visible
 * and in place behind it). Mobile: a bottom sheet — full width,
 * docked at the bottom edge, drag handle, dismissible, dismissing
 * returns to the same scroll position. One level deep at most; the
 * panel never opens another deep-dive without replacing itself.
 *
 * The panel is a pure shell: the content is chosen by the
 * `selection` (pool deep-dive, evidence-ref detail, stored-record
 * detail). Selection state lives in InvestigationPage; this shell
 * only renders and closes.
 */

import { X } from "lucide-react";
import { useEffect } from "react";
import type { CheckReport, EvidenceEntry } from "@/lib/types";
import { formatUtc, truncateHash } from "@/lib/format";
import { CopyButton } from "@/components/CopyButton";
import { PoolDeepDive } from "@/components/PoolDeepDive";
import {
  EvidenceRefDetail,
  type EvidenceRefId,
} from "@/components/EvidenceIndex";
import type { WorkspaceMode } from "@/components/ReportView";
import { cn } from "@/lib/utils";
import { AudienceLead } from "@/components/AudienceMode";

export type WorkspaceSelection =
  | { kind: "pool"; poolAddress: string }
  | { kind: "evidence"; ref: EvidenceRefId }
  | { kind: "record"; entry: EvidenceEntry };

export function selectionTitle(
  selection: WorkspaceSelection,
): string {
  if (selection.kind === "pool") return "Pool deep-dive";
  if (selection.kind === "evidence")
    return `Evidence ${selection.ref}`;
  return "Stored record";
}

export function selectionBackLabel(
  selection: WorkspaceSelection,
): string {
  if (selection.kind === "pool") return "Liquidity and pools";
  if (selection.kind === "evidence") return "Evidence index";
  return "Trading activity";
}

function RecordDetail({
  entry,
  mode,
}: {
  entry: EvidenceEntry;
  /** The workspace mode: the hash is Evidence only (plan §6.2). */
  mode: WorkspaceMode;
}) {
  return (
    <div className="space-y-4">
      <p className="font-mono text-xs text-fg-faint">
        Trading activity → Stored records
      </p>
      <div>
        <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
          File
        </p>
        <p className="mt-1 font-mono text-sm break-all text-fg">
          {entry.filename}
        </p>
        {entry.note ? (
          <p className="mt-1 text-sm leading-relaxed text-fg-muted">
            {entry.note}
          </p>
        ) : null}
      </div>
      {mode === "verify" ? (
        <div className="border-t border-line pt-3">
          <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
            SHA-256
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 font-mono text-xs break-all text-fg-muted">
            <span title={entry.sha256}>{truncateHash(entry.sha256)}</span>
            <CopyButton value={entry.sha256} label="Copy full SHA-256" />
          </p>
          <p className="mt-1 text-xs leading-relaxed text-fg-faint">
            The full hash is available via copy. A hash on its own does
            not prove the file.
          </p>
        </div>
      ) : (
        <div className="border-t border-line pt-3">
          <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
            SHA-256
          </p>
          <p className="mt-1 text-sm leading-relaxed text-fg-muted">
            Stored file — switch to Evidence above to see its hash.
          </p>
        </div>
      )}
      <div className="border-t border-line pt-3">
        <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
          Stored
        </p>
        <p className="mt-1 text-sm text-fg-muted">
          {entry.timestamp_utc
            ? formatUtc(entry.timestamp_utc)
            : "Unknown"}
          {typeof entry.size_bytes === "number"
            ? ` · ${entry.size_bytes.toLocaleString("en-US")} bytes`
            : ""}
        </p>
      </div>
      <p className="border-t border-line pt-3 text-sm leading-relaxed text-fg-muted">
        Stored evidence is write-once: the file was written at
        investigation time and is referenced here by name
        {mode === "verify" ? " and hash" : ""}. There is no download
        endpoint — the reference is the record.
      </p>
    </div>
  );
}

export function DetailPanel({
  report,
  selection,
  mode,
  tokenLabel,
  onClose,
  onSelectEvidence,
  onBackToSection,
  backToAskLabel,
  onBackToAsk,
}: {
  report: CheckReport;
  selection: WorkspaceSelection;
  /** The workspace mode — hashes are Evidence only (plan §6.2),
   *  and the detail panel is reachable from both modes. */
  mode: WorkspaceMode;
  /** e.g. "JOB · Identity MEDIUM" — stays visible in the panel. */
  tokenLabel: string;
  onClose: () => void;
  onSelectEvidence: (ref: EvidenceRefId) => void;
  onBackToSection: (sectionId: string) => void;
  /** Label for returning to the assistant (right-zone sharing). */
  backToAskLabel?: string;
  onBackToAsk?: () => void;
}) {
  // Esc closes the panel from anywhere; the spine position behind
  // it is untouched, so closing returns to the same place.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const backSectionId =
    selection.kind === "pool"
      ? "liquidity"
      : selection.kind === "evidence"
        ? "evidence"
        : "trading";

  return (
    <aside
      aria-label={selectionTitle(selection)}
      className={cn(
        "border border-line-strong bg-surface",
        // Mobile: bottom sheet — fixed, full width, docked at the
        // bottom edge, own scroll, drag handle. No dimming scrim:
        // the sheet never covers the spine's scroll position, and
        // dismissing returns to the same place.
        "max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-50 max-lg:max-h-[85dvh] max-lg:overflow-y-auto max-lg:border-x-0 max-lg:border-b-0",
        // Desktop: the right-hand zone beside the spine.
        "lg:sticky lg:top-8 lg:max-h-[calc(100dvh-4rem)] lg:overflow-y-auto",
      )}
    >
      {/* Mobile drag handle. */}
      <div aria-hidden className="flex justify-center pt-2 lg:hidden">
        <span className="h-1 w-10 bg-line-strong" />
      </div>
      <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold tracking-tight text-fg">
            {selectionTitle(selection)}
          </p>
          <p className="mt-0.5 truncate font-mono text-[11px] text-fg-faint">
            {tokenLabel}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close detail panel"
          className="flex min-h-11 min-w-11 shrink-0 touch-manipulation items-center justify-center border border-line-strong text-fg-muted hover:border-accent hover:text-fg"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>
      <div className="px-4 pt-4">
        <AudienceLead surface="detail-panel" />
      </div>
      <div className="px-4 py-4">
        {selection.kind === "pool" ? (
          <PoolDeepDive
            report={report}
            poolAddress={selection.poolAddress}
            onSelectEvidence={onSelectEvidence}
            onOpenTrading={() => {
              onClose();
              onBackToSection("trading");
            }}
            onBack={() => {
              onClose();
              onBackToSection(backSectionId);
            }}
          />
        ) : selection.kind === "evidence" ? (
          <EvidenceRefDetail
            report={report}
            refId={selection.ref}
            mode={mode}
            onBack={() => {
              onClose();
              onBackToSection(backSectionId);
            }}
          />
        ) : (
          <RecordDetail entry={selection.entry} mode={mode} />
        )}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-2 border-t border-line px-4 py-3">
        <button
          type="button"
          onClick={() => {
            onClose();
            onBackToSection(backSectionId);
          }}
          className="text-sm text-accent underline-offset-4 hover:underline"
        >
          ← Back to {selectionBackLabel(selection)}
        </button>
        {onBackToAsk && backToAskLabel ? (
          <button
            type="button"
            onClick={() => {
              onClose();
              onBackToAsk();
            }}
            className="text-sm text-fg-muted underline-offset-4 hover:text-fg hover:underline"
          >
            {backToAskLabel}
          </button>
        ) : null}
      </div>
    </aside>
  );
}
