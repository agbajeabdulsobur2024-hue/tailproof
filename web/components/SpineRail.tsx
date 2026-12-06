/**
 * Section rail — the investigation spine's navigation.
 *
 * DESIGN_INVENTORY.md §9 C3 resolves the navigation question: the
 * rail governs, there is no tab bar. The rail is a compact list of
 * the spine sections; tapping one scrolls the spine (it does not
 * navigate away or unload anything). It tracks the scroll position
 * and marks the section in view. Unpopulated sections (C, E) are
 * labelled "Not yet established" in plain wording — not a disabled
 * style implying a locked feature, and not hidden.
 *
 * Desktop: sticky vertical rail beside the spine. Mobile: a
 * horizontally scrolling jump list at the top of the workspace
 * (same sections, same order, same content).
 */

import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export interface SpineSectionMeta {
  id: string;
  letter: string;
  title: string;
  /** Short status note shown beside the title, e.g. "1 of 17 measured". */
  note?: string;
  /** Plain-wording state for unpopulated sections. */
  state?: "populated" | "partial" | "not-established";
}

export const SPINE_SECTIONS: SpineSectionMeta[] = [
  { id: "overview", letter: "A", title: "Overview", state: "populated" },
  {
    id: "liquidity",
    letter: "B",
    title: "Liquidity and pools",
    note: "Measured vs identified only",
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
    id: "trading",
    letter: "D",
    title: "Trading activity",
    note: "Bounded measurement",
    state: "partial",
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
];

function RailItem({
  section,
  active,
  onNavigate,
}: {
  section: SpineSectionMeta;
  active: boolean;
  onNavigate: (id: string) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onNavigate(section.id)}
      aria-current={active ? "true" : undefined}
      className={cn(
        "flex min-h-11 w-full touch-manipulation items-start gap-2 border-l-2 px-2 py-2 text-left",
        active
          ? "border-accent bg-surface-2"
          : "border-line bg-transparent hover:border-line-hard",
      )}
    >
      <span
        className={cn(
          "mt-0.5 shrink-0 font-mono text-xs font-semibold",
          active ? "text-accent" : "text-fg-faint",
        )}
      >
        {section.letter}.
      </span>
      <span className="min-w-0">
        <span
          className={cn(
            "block text-[13px] leading-snug font-medium",
            active ? "text-fg" : "text-fg-muted",
          )}
        >
          {section.title}
        </span>
        {section.note ? (
          <span className="mt-0.5 block font-mono text-[11px] leading-snug text-fg-faint">
            {section.note}
          </span>
        ) : null}
      </span>
    </button>
  );
}

export function SpineRail({
  sections,
  activeId,
  onNavigate,
}: {
  sections: SpineSectionMeta[];
  activeId: string | null;
  onNavigate: (id: string) => void;
}) {
  return (
    <>
      {/* Desktop rail: sticky beside the spine. */}
      <nav
        aria-label="Investigation sections"
        className="sticky top-8 hidden self-start lg:block"
      >
        <p className="mb-2 px-2 font-mono text-label tracking-widest text-fg-faint uppercase">
          Sections
        </p>
        <ul className="space-y-1">
          {sections.map((s) => (
            <li key={s.id}>
              <RailItem
                section={s}
                active={activeId === s.id}
                onNavigate={onNavigate}
              />
            </li>
          ))}
        </ul>
        <p className="mt-3 px-2 text-xs leading-relaxed text-fg-faint">
          F is the evidence layer — the same evidence attached to
          every finding above, gathered in one index.
        </p>
      </nav>

      {/* Mobile jump list: same sections, same order — wrapping,
          not a horizontal scroll (approved design, 09-CHANGE_LOG §2:
          "rail becomes a wrapping jump list"). Each chip stays whole
          (whitespace-nowrap on the button); wrapping happens between
          chips. Fixed 5 Dec 2026: the scroll strip's off-screen
          chips sat past the 360px viewport (scrollWidth 1070 vs
          clientWidth 328). */}
      <nav
        aria-label="Investigation sections"
        className="sticky top-0 z-10 -mx-1 border-b border-line bg-ink px-1 py-2 lg:hidden"
      >
        <ul className="flex flex-wrap gap-1.5">
          {sections.map((s) => (
            <li key={s.id}>
              <button
                type="button"
                onClick={() => onNavigate(s.id)}
                aria-current={activeId === s.id ? "true" : undefined}
                className={cn(
                  "flex min-h-11 touch-manipulation items-center gap-1.5 border px-2.5 py-2 font-mono text-xs whitespace-nowrap",
                  activeId === s.id
                    ? "border-accent text-accent"
                    : "border-line-strong text-fg-muted",
                )}
              >
                <span className="font-semibold">{s.letter}.</span>
                {s.title}
              </button>
            </li>
          ))}
        </ul>
      </nav>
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
