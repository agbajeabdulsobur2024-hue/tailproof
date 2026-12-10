/**
 * SpineRail — spec §5.2 (Precision Paper & Ink Telemetry).
 *
 * Desktop (>= 1280px): sticky left rail, `xl:block`, w-44, sticky
 * top-24. Mobile / tablet (< 1280px): horizontally scrollable jump
 * bar, `xl:hidden`. The section letter is carried in the label
 * (e.g. "A · Overview") and the unpopulated state for sections C
 * and E ("Not yet established") survives as a suffix in the label —
 * the spec's interface has no state field, so this is how that
 * information survives.
 *
 * Investigation order is A → B → D → C → E → F (D before C; the
 * letters are stable identifiers).
 *
 * Token fix (coordinator follow-up, 6 Dec 2026): the old mobile
 * strip used `bg-ink`, which under the old tokens was white but
 * under the spec `--color-ink` (#111827) renders dark. The spec's
 * strip uses `bg-ground`.
 *
 * Legacy caller compatibility: InvestigationWorkspace (not owned by
 * this refactor) still passes the pre-spec shape —
 * `SpineSectionMeta[]` with `onNavigate` and `activeId: string |
 * null`. This module accepts that shape too and normalises it into
 * the spec shape (letter + title → label, `not-established` state
 * → " — Not yet established" label suffix). Once the workspace is
 * updated to pass spec-shaped sections with `onSelect`, the legacy
 * adapter can be removed. `SPINE_SECTIONS`,
 * `useActiveSpineSection`, `scrollToSpineSection`, and
 * `SectionStateBadge` are kept exported for the same caller.
 */

"use client";

import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { cn, EyebrowLabel } from "@/components/ui/telemetry";

export interface SpineSection {
  id: string;
  label: string;
  count?: number;
}

/** Pre-spec section shape, still passed by InvestigationWorkspace. */
export interface SpineSectionMeta {
  id: string;
  letter: string;
  title: string;
  /** Short status note shown beside the title, e.g. "1 of 17 measured". */
  note?: string;
  /** Plain-wording state for unpopulated sections. */
  state?: "populated" | "partial" | "not-established";
}

export const SPINE_SECTIONS: SpineSection[] = [
  /* F1 fix (readability programme): "A · Overview" targets the
     §A section itself (id "overview-section"), not the KPI
     telemetry grid (id "overview"). The grid id stays — the
     EvidenceIndex E1 jump and the L2 tests address it — but the
     rail jump must land on §A: from deep in the page the grid
     target jumped upward past the section instead of to it. */
  { id: "overview-section", label: "A · Overview" },
  { id: "liquidity", label: "B · Liquidity and pools" },
  { id: "trading", label: "D · Trading activity" },
  {
    id: "holders",
    label: "C · Holders and distribution — Not yet established",
  },
  {
    id: "relationships",
    label: "E · Wallet relationships — Not yet established",
  },
  { id: "evidence", label: "F · Evidence and verification" },
  { id: "risk-facts", label: "G · Risk-relevant facts" },
];

/** The pre-spec section list, in spec label form, for callers that
 *  still read the legacy meta shape. */
export const SPINE_SECTIONS_META: SpineSectionMeta[] = [
  { id: "overview-section", letter: "A", title: "Overview", state: "populated" },
  {
    id: "liquidity",
    letter: "B",
    title: "Liquidity and pools",
    note: "Measured vs identified only",
    state: "partial",
  },
  {
    id: "trading",
    letter: "D",
    title: "Trading activity",
    note: "Bounded measurement",
    state: "partial",
  },
  {
    id: "holders",
    letter: "C",
    title: "Holders and distribution",
    note: "Not yet established",
    state: "not-established",
  },
  {
    id: "relationships",
    letter: "E",
    title: "Wallet relationships",
    note: "Not yet established",
    state: "not-established",
  },
  {
    id: "evidence",
    letter: "F",
    title: "Evidence and verification",
    note: "Index + explorer",
    state: "populated",
  },
  {
    id: "risk-facts",
    letter: "G",
    title: "Risk-relevant facts",
    note: "Facts only — no verdict",
    state: "populated",
  },
];

/** Normalise a legacy meta section into the spec shape. The
 *  per-investigation `note` (e.g. "1 of 17 measured") has no field
 *  in the spec interface and is not carried — that figure also
 *  appears in the KPI grid and in the section's own header. */
function toSpecSection(section: SpineSection | SpineSectionMeta): SpineSection {
  if ("label" in section) return section;
  return {
    id: section.id,
    label:
      `${section.letter} · ${section.title}` +
      (section.state === "not-established" ? " — Not yet established" : ""),
  };
}

export function SpineRail({
  sections,
  activeId,
  onSelect,
  onNavigate,
}: {
  sections: (SpineSection | SpineSectionMeta)[];
  activeId: string | null;
  onSelect?: (id: string) => void;
  /** Legacy alias for `onSelect`, still passed by InvestigationWorkspace. */
  onNavigate?: (id: string) => void;
}) {
  const handleSelect = onSelect ?? onNavigate ?? (() => {});
  const specSections = sections.map(toSpecSection);
  return (
    <>
      {/* Desktop Sticky Left Rail (>= 1280px) */}
      <aside
        aria-label="Report sections"
        className="hidden xl:block w-44 shrink-0 sticky top-24 self-start"
      >
        <EyebrowLabel className="mb-3 px-2.5">Sections</EyebrowLabel>
        <ul className="space-y-1 border-l border-border">
          {specSections.map((sec) => {
            const active = activeId === sec.id;
            return (
              <li key={sec.id}>
                <button
                  type="button"
                  onClick={() => handleSelect(sec.id)}
                  className={cn(
                    "-ml-px flex w-full items-center justify-between border-l-2 py-1.5 pl-3 pr-2 text-left text-xs font-medium transition-colors cursor-pointer",
                    active
                      ? "border-accent text-accent font-semibold"
                      : "border-transparent text-faint hover:border-border-strong hover:text-ink",
                  )}
                >
                  <span>{sec.label}</span>
                  {typeof sec.count === "number" && (
                    <span className="tabular-data text-[11px] text-dim">
                      {sec.count}
                    </span>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      </aside>

      {/* Mobile / Tablet Horizontal Jump Strip (< 1280px) */}
      <div className="xl:hidden -mx-4 sm:-mx-6 border-b border-border bg-ground px-4 sm:px-6 py-2 overflow-x-auto">
        <div className="flex items-center gap-1.5 min-w-max">
          {specSections.map((sec) => {
            const active = activeId === sec.id;
            return (
              <button
                key={sec.id}
                type="button"
                onClick={() => handleSelect(sec.id)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-[var(--radius-control)] px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer",
                  active
                    ? "bg-accent-tint text-accent"
                    : "text-muted hover:bg-surface hover:text-ink",
                )}
              >
                <span>{sec.label}</span>
                {typeof sec.count === "number" && (
                  <span className="tabular-data text-[11px] opacity-75">
                    ({sec.count})
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>
    </>
  );
}

/**
 * Tracks which spine section is in view (IntersectionObserver over
 * the section elements). The rail marks it; nothing navigates.
 * `ready` re-runs the observation once the spine is mounted (the
 * report lands after the running state).
 */
export function useActiveSpineSection(
  sectionIds: string[],
  ready: boolean,
): string | null {
  const [activeId, setActiveId] = useState<string | null>(null);
  useEffect(() => {
    if (!ready) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setActiveId(entry.target.id);
          }
        }
      },
      { rootMargin: "-20% 0px -70% 0px" },
    );
    for (const id of sectionIds) {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    }
    return () => observer.disconnect();
  }, [sectionIds, ready]);
  return activeId;
}

/** Scroll a spine section into view without navigating away. */
export function scrollToSpineSection(id: string) {
  document
    .getElementById(id)
    ?.scrollIntoView({ behavior: "smooth", block: "start" });
}

export function SectionStateBadge({
  state,
}: {
  state: SpineSectionMeta["state"];
}) {
  if (state === "not-established")
    return <Badge variant="muted">Not yet established</Badge>;
  if (state === "partial") return <Badge variant="warn">PARTIAL</Badge>;
  return null;
}
