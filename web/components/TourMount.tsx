"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { usePathname } from "next/navigation";
import {
  markTourSeen,
  replayTour,
  REPLAY_TOUR_EVENT,
  setToursOptedOut,
  tourSeen,
  toursOptedOut,
} from "@/lib/persistence";
import { cn } from "@/lib/utils";
import { shouldShowOnboarding } from "@/lib/onboarding";

/**
 * Mount point for the guided tours: the home spotlight tour and
 * the compare feature tour (founder, 6 Dec 2026).
 *
 * Two-layer seen-state (lib/persistence.ts): one flag per tour
 * (`tailproof.tour.<name>`) + a global opt-out
 * (`tailproof.tours.optOut`) that suppresses every tour. The
 * investigation walkthrough keeps its own existing key
 * (`tailproof_walkthrough_seen`) and is untouched by this file.
 *
 * Spotlight rules (same as the investigation walkthrough):
 * - NO dimming: the page stays at full brightness — no overlay.
 * - NO glow ring: the anchored element gets a solid accent
 *   outline (2px) + 1px accent hairline at 30% opacity only.
 * - Progressive, dismissible, nonblocking: Next / Back / Skip
 *   from any step; skipping counts as seen.
 * - Missing anchor: the step is skipped, never a crash. If no
 *   step has an anchor when a tour is requested, the tour does
 *   not start and is not marked seen, so it retries on the next
 *   visit. The home-page `#tour-*` ids all exist in
 *   web/app/page.tsx (see the note on HOME_TOUR_STEPS).
 * - Mobile-safe at 360px: the tooltip sits below the highlighted
 *   element (above it, or docked to the bottom, when there is no
 *   room below) and never overflows the viewport.
 *
 * Rendered inside a Suspense boundary by the shell (usePathname).
 */

type TourName = "home" | "compare";

/** One spotlight step. `anchors` is a list of candidate selectors,
 *  first match wins; an empty list means an anchorless step — the
 *  tooltip is shown centred, with no element highlighted. */
interface SpotlightStep {
  id: string;
  title: string;
  body: string;
  anchors: string[];
}

/**
 * Home spotlight tour (tour "home"). Anchors are the ids on the
 * home page: #tour-mint, #tour-verdict, #tour-evidence,
 * #tour-assistant, #tour-history. All five exist in
 * web/app/page.tsx (verified 6 Dec 2026): #tour-mint (line 130),
 * #tour-assistant (line 168, rendered from the "how it works"
 * steps), #tour-verdict (line 280), #tour-evidence (line 303),
 * #tour-history (line 386). An earlier BLOCKER note claiming
 * none of them existed was stale and has been removed — the tour
 * starts on first visit as designed.
 */
const HOME_TOUR_STEPS: SpotlightStep[] = [
  {
    id: "mint",
    title: "Start with a token address",
    body: "Paste a Solana token address — called a mint — and Tailproof investigates that one token. Everything after this is about that token only.",
    anchors: ["#tour-mint"],
  },
  {
    id: "verdict",
    title: "Read the conclusion first",
    body: "Every investigation ends with a short conclusion in plain words: what was found, what was only identified, and what is not known. Tailproof never says a token is safe or risky — that call is yours.",
    anchors: ["#tour-verdict"],
  },
  {
    id: "evidence",
    title: "Every claim shows its evidence",
    body: "Each finding links to the record behind it — the pool, the transactions, the time it was checked. Open a record and check it yourself.",
    anchors: ["#tour-evidence"],
  },
  {
    id: "assistant",
    title: "Ask the assistant",
    body: "On any investigation, the assistant answers questions in plain words, using that investigation's own evidence. It says when it does not know.",
    anchors: ["#tour-assistant"],
  },
  {
    id: "history",
    title: "Come back to past investigations",
    body: "Everything you investigate is saved here. Reopen one, compare two side by side, or pick up where you left off.",
    anchors: ["#tour-history"],
  },
];

/**
 * Compare feature tour (tour "compare"). Triggered on first visit
 * to /compare. No ids were added to CompareView.tsx (that file
 * belongs to another agent), so the steps anchor to selectors
 * that already exist there: the slot-picker form (the only form
 * on /compare) and the difference summary / compared-fields
 * sections. There is no assistant UI on /compare — the assistant
 * lives on investigation pages — so the third step is anchorless:
 * a centred card explaining where to ask.
 */
const COMPARE_TOUR_STEPS: SpotlightStep[] = [
  {
    id: "slots",
    title: "Pick two investigations",
    body: "A comparison needs two finished investigations. Paste their ids here — or pick two from history.",
    anchors: [
      'form:has(input[placeholder="Investigation id"])',
      "form",
    ],
  },
  {
    id: "differences",
    title: "Read what is different",
    body: "The comparison lines the two tokens up side by side, so you can see where they differ — and where the evidence is too thin to compare. A blank is unknown, never zero.",
    anchors: [
      'section[aria-label="Difference summary"]',
      'section[aria-label="Compared fields"]',
    ],
  },
  {
    id: "assistant",
    title: "Ask the assistant to explain it",
    body: "Open either investigation and ask the assistant to explain the difference in plain words. It answers from that investigation's own evidence — and says when it does not know.",
    anchors: [],
  },
];

const TOUR_STEPS: Record<TourName, SpotlightStep[]> = {
  home: HOME_TOUR_STEPS,
  compare: COMPARE_TOUR_STEPS,
};

const EMPTY_STEPS: SpotlightStep[] = [];

function tourForPath(pathname: string | null): TourName | null {
  if (pathname === "/") return "home";
  if (pathname === "/compare") return "compare";
  return null;
}

/** First element matching any of the step's candidate selectors. */
function resolveAnchor(step: SpotlightStep): HTMLElement | null {
  for (const selector of step.anchors) {
    try {
      const el = document.querySelector(selector);
      if (el instanceof HTMLElement) return resolveResponsiveTourTarget(el);
    } catch {
      // Invalid selector — try the next candidate.
    }
  }
  return null;
}

/* ------------------------------------------------------------------ */
/* Spec §7.3 — responsive tour-target mapping (same rule as           */
/* Walkthrough.tsx): a step targeting the desktop SpineRail or the    */
/* desktop Assistant rail on viewports < 1280px retargets to the     */
/* mobile horizontal jump strip (the visible sections nav) or the     */
/* mobile Assistant trigger button instead. The desktop rail          */
/* carries `hidden lg:block` and the mobile strip `lg:hidden`, so     */
/* the visible one is picked by layout — the tour never points at a   */
/* hidden element.                                                    */
/* ------------------------------------------------------------------ */
function resolveResponsiveTourTarget(el: HTMLElement): HTMLElement {
  if (typeof window === "undefined") return el;
  if (window.matchMedia("(min-width: 1280px)").matches) return el;
  const rail = el.closest('nav[aria-label="Investigation sections"]');
  if (rail instanceof HTMLElement && rail.classList.contains("hidden")) {
    for (const n of document.querySelectorAll(
      'nav[aria-label="Investigation sections"]',
    )) {
      if (n instanceof HTMLElement && n.getClientRects().length > 0) {
        return n;
      }
    }
    return el;
  }
  if (el.closest("[data-assistant-rail]")) {
    const trigger = document.querySelector('[aria-label="Ask the assistant"]');
    if (trigger instanceof HTMLElement && trigger.getClientRects().length > 0) {
      return trigger;
    }
  }
  return el;
}

/** First displayable step at or after `from` (anchorless steps
 *  always display; anchored steps need a matching element). */
function firstDisplayableStep(
  steps: SpotlightStep[],
  from: number,
): number {
  for (let i = from; i < steps.length; i += 1) {
    if (steps[i].anchors.length === 0 || resolveAnchor(steps[i])) {
      return i;
    }
  }
  return -1;
}

/**
 * Focus treatment: solid accent outline + 1px accent hairline at
 * 30% opacity — no glow, no dimming. These class names must stay
 * literal in this file so Tailwind generates them. Semantic tokens
 * only, so the light retheme applies without a change here. The
 * hairline is the accent token #1D4ED8 at 30% opacity, matching
 * the walkthrough's treatment (Walkthrough.tsx) — one focus
 * treatment for both tours.
 *
 * Clearing (blue-box defect, 6 Dec 2026): `clearSpotlightFocus`
 * is the single clearing primitive — it removes the classes from
 * the tracked element AND sweeps every tour anchor, so a node
 * replaced between add and cleanup can never strand a highlight.
 * It is called explicitly from finishTour, from the route-change
 * branch, and from unmount — never only from the layout effect's
 * cleanup.
 */
const SPOTLIGHT_FOCUS_CLASSES = [
  "outline-2",
  "outline-solid",
  "outline-accent",
  "outline-offset-2",
  "shadow-[0_0_0_1px_rgba(29,78,216,0.3)]",
];

/** The element currently carrying the focus treatment, if any. */
let focusedSpotlightEl: HTMLElement | null = null;

/** Remove the focus treatment from every element that could carry
 *  it: the tracked element, plus a sweep over all tour anchors. */
function clearSpotlightFocus(): void {
  if (typeof document === "undefined") return;
  if (focusedSpotlightEl) {
    focusedSpotlightEl.classList.remove(...SPOTLIGHT_FOCUS_CLASSES);
    focusedSpotlightEl = null;
  }
  const selectors = new Set<string>();
  for (const steps of Object.values(TOUR_STEPS)) {
    for (const step of steps) {
      for (const anchor of step.anchors) selectors.add(anchor);
    }
  }
  for (const selector of selectors) {
    let els: NodeListOf<Element>;
    try {
      els = document.querySelectorAll(selector);
    } catch {
      continue; // invalid selector — the anchor never resolved
    }
    for (const el of els) {
      el.classList.remove(...SPOTLIGHT_FOCUS_CLASSES);
    }
  }
}

/** Apply the focus treatment to one element, clearing any previous
 *  highlight first (step changes never leave two highlights). */
function applySpotlightFocus(el: HTMLElement): void {
  clearSpotlightFocus();
  el.classList.add(...SPOTLIGHT_FOCUS_CLASSES);
  focusedSpotlightEl = el;
}

type Placement =
  | { key: string; kind: "below" | "above"; top: number; left: number; width: number }
  | { key: string; kind: "sheet" };

export function TourMount() {
  const pathname = usePathname();
  const [activeTour, setActiveTour] = useState<TourName | null>(null);
  const [stepIndex, setStepIndex] = useState(0);
  const [placement, setPlacement] = useState<Placement | null>(null);
  const tipRef = useRef<HTMLDivElement>(null);
  const activeTourRef = useRef<TourName | null>(null);
  // §7.1 fix (6 Dec 2026) — mirrors Walkthrough.tsx (commit
  // 0c1f885): the tour must NOT automatically scroll the page on
  // first load. The anchor effect below scrolls the stage anchor
  // into view ONLY when this flag is set, and the flag is set ONLY
  // by a deliberate user action that opens or advances the tour
  // (Next / Back, or a forced replay via "Take the tour"). The
  // once-only auto-show (the 700ms route timer below) never sets
  // it, so the first stage opens with the page unmoved (scrollY
  // stays 0) and the tooltip bottom-docks when its anchor is
  // off-screen (see the positioning effect). The flag is consumed
  // by the anchor effect, so a later automatic stage change
  // (e.g. the missing-anchor skip) never inherits a stale
  // "scroll" instruction — except that a skip does NOT consume
  // it, so a deliberate advance that lands on a missing-anchor
  // step still scrolls once it reaches the next displayable step.
  const scrollOnStepChangeRef = useRef(false);

  const steps = activeTour ? TOUR_STEPS[activeTour] : EMPTY_STEPS;
  const step = steps[stepIndex] ?? null;
  const positionKey = activeTour ? `${activeTour}:${stepIndex}` : "";

  const finishTour = useCallback(
    (tour: TourName, value: "seen" | "skipped") => {
      markTourSeen(tour, value);
      clearSpotlightFocus();
      activeTourRef.current = null;
      // §7.1: never let a "scroll" instruction survive the tour
      // ending — a later auto-show must start with it clear.
      scrollOnStepChangeRef.current = false;
      setActiveTour(null);
      setStepIndex(0);
      setPlacement(null);
    },
    [],
  );

  /** Start a tour at its first displayable step. Returns false
   *  when nothing can be shown (no step has an anchor) — the
   *  tour is not marked seen, so it retries on the next visit. */
  const startTour = useCallback(
    (tour: TourName, opts?: { force?: boolean }) => {
      if (activeTourRef.current === tour) return false;
      if (!opts?.force && (tourSeen(tour) || toursOptedOut())) {
        return false;
      }
      const first = firstDisplayableStep(TOUR_STEPS[tour], 0);
      if (first === -1) return false;
      // §7.1: `force` is set only by the explicit replay request
      // ("Take the tour") — a deliberate user action, so the
      // first stage scrolls into view. The once-only auto-show
      // passes no opts, so it explicitly clears the flag and the
      // page stays unmoved on first load.
      scrollOnStepChangeRef.current = Boolean(opts?.force);
      activeTourRef.current = tour;
      setStepIndex(first);
      setActiveTour(tour);
      return true;
    },
    [],
  );

  // Route watching: leaving a tour's route ends it without
  // marking it seen; arriving on a tour's route auto-starts it
  // on first visit (not seen, not opted out).
  useEffect(() => {
    const tour = tourForPath(pathname);
    if (activeTourRef.current && activeTourRef.current !== tour) {
      clearSpotlightFocus();
      activeTourRef.current = null;
      setActiveTour(null);
      setStepIndex(0);
      setPlacement(null);
    }
    if (!tour) return;
    if (tourSeen(tour) || toursOptedOut()) return;
    // First-open onboarding owns the first visit on home (it ends
    // with its own guided tour and marks this tour seen); never
    // stack the spotlight tour underneath it.
    if (tour === "home" && shouldShowOnboarding()) return;
    // Let the page settle (and, on /compare, the comparison
    // load) before resolving anchors.
    const timer = window.setTimeout(() => startTour(tour), 700);
    return () => window.clearTimeout(timer);
  }, [pathname, startTour]);

  // Unmount: the highlight clears even if no other exit path ran.
  useEffect(() => () => clearSpotlightFocus(), []);

  // Replay: an explicit "Take the tour" request starts the named
  // tour even when it was already seen or tours were opted out.
  // Only on the tour's own route — a replay for another route is
  // ignored (TourMount does not navigate).
  useEffect(() => {
    const onReplay = (event: Event) => {
      const detail = (event as CustomEvent<{ tour?: unknown }>).detail;
      const tour = detail?.tour;
      if (tour !== "home" && tour !== "compare") return;
      if (tourForPath(pathname) !== tour) return;
      startTour(tour, { force: true });
    };
    window.addEventListener(REPLAY_TOUR_EVENT, onReplay);
    return () => window.removeEventListener(REPLAY_TOUR_EVENT, onReplay);
  }, [pathname, startTour]);

  // Escape dismisses (counts as seen, like Skip).
  useEffect(() => {
    if (!activeTour) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") finishTour(activeTour, "skipped");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [activeTour, finishTour]);

  // Anchor resolution for the current step: highlight the
  // element and scroll it into view ONLY when the step change
  // was deliberately initiated by the user (§7.1 fix — the
  // once-only auto-show never scrolls, so first load stays at
  // scrollY 0); a step whose anchor is missing is skipped
  // (advance, or finish if it was the last displayable step). Layout effect so no paint happens with a
  // stale highlight. This effect only touches the DOM — it sets
  // no state in its body (react-hooks/set-state-in-effect); the
  // skip is deferred to a timer callback, and tooltip
  // positioning lives in the effect below, which resolves the
  // anchor itself.
  useLayoutEffect(() => {
    if (!activeTour || !step) return;
    const el = resolveAnchor(step);
    if (!el && step.anchors.length > 0) {
      // Missing anchor: skip this step. The state change is
      // deferred to a callback — setState must not run
      // synchronously in the effect body. The tooltip stays
      // hidden until the next step resolves (its placement key
      // does not match), so the skip paints nothing.
      const timer = window.setTimeout(() => {
        const next = firstDisplayableStep(steps, stepIndex + 1);
        if (next === -1) {
          // The tour ran as far as the page allows.
          finishTour(activeTour, "seen");
        } else {
          setStepIndex(next);
        }
      }, 0);
      return () => window.clearTimeout(timer);
    }
    if (el) {
      applySpotlightFocus(el);
      // §7.1 fix (6 Dec 2026) — DEVIATION from spec §7.1, founder
      // decision governs (mirrors Walkthrough.tsx, commit
      // 0c1f885): the scroll runs ONLY when the stage change was
      // deliberately initiated by the user (Next / Back / replay
      // set scrollOnStepChangeRef). The once-only auto-show on
      // first load does NOT scroll — the page stays at scrollY 0
      // and the tooltip bottom-docks (positioning effect handles
      // an off-screen anchor). The focus outline is still applied
      // on every stage, including the unscrolled first load; it
      // is simply off-screen until the user scrolls or advances.
      // The flag is consumed here, so a later automatic stage
      // change never inherits a stale "scroll" instruction. The
      // missing-anchor skip above does NOT consume it, so a
      // deliberate advance that lands on a missing-anchor step
      // still scrolls once it reaches the next displayable step.
      const shouldScroll = scrollOnStepChangeRef.current;
      scrollOnStepChangeRef.current = false;
      if (shouldScroll) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }
    return () => {
      clearSpotlightFocus();
    };
  }, [activeTour, step, stepIndex, steps, finishTour]);

  // Tooltip positioning for anchored steps: below the element
  // when there is room, above it when there is not, docked to
  // the bottom as a sheet when neither fits. Recomputed on
  // scroll/resize. Anchorless steps are centred by CSS and need
  // no measurement. Runs after the effect above, so the scroll
  // has already happened when the element is measured.
  useLayoutEffect(() => {
    if (!activeTour || !step || step.anchors.length === 0) return;
    const anchorEl = resolveAnchor(step);
    if (!anchorEl) return;
    const reposition = () => {
      const tip = tipRef.current;
      if (!tip || !anchorEl.isConnected) return;
      const rect = anchorEl.getBoundingClientRect();
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const width = Math.min(360, vw - 32);
      const left = Math.max(16, Math.min(rect.left, vw - width - 16));
      const height = tip.offsetHeight;
      const gap = 12;
      if (rect.top > vh) {
        // §7.1 fix (6 Dec 2026): the anchor is entirely below the
        // viewport — the first-load case now that the tour no
        // longer auto-scrolls. The "above" branch below would
        // compute a top from the anchor's document position and
        // could place the tooltip off-screen (below the viewport
        // entirely). Bottom-dock the tooltip fully visible
        // instead; once the user scrolls or advances (Next), the
        // scroll listener re-measures and the tooltip tracks the
        // anchor as before.
        setPlacement({ key: positionKey, kind: "sheet" });
        return;
      }
      if (rect.bottom + gap + height <= vh - 8) {
        setPlacement({
          key: positionKey,
          kind: "below",
          top: rect.bottom + gap,
          left,
          width,
        });
      } else if (rect.top - gap - height >= 8) {
        setPlacement({
          key: positionKey,
          kind: "above",
          top: rect.top - gap - height,
          left,
          width,
        });
      } else {
        setPlacement({ key: positionKey, kind: "sheet" });
      }
    };
    reposition();
    tipRef.current?.focus();
    window.addEventListener("scroll", reposition, { passive: true });
    window.addEventListener("resize", reposition);
    return () => {
      window.removeEventListener("scroll", reposition);
      window.removeEventListener("resize", reposition);
    };
  }, [activeTour, step, positionKey]);

  if (!activeTour || !step) return null;

  const isLastDefinedStep = stepIndex === steps.length - 1;

  const goNext = () => {
    const next = firstDisplayableStep(steps, stepIndex + 1);
    if (next === -1) {
      finishTour(activeTour, "seen");
    } else {
      // Deliberate advance: bring the next stage into view (§7.1).
      scrollOnStepChangeRef.current = true;
      setStepIndex(next);
    }
  };

  const goBack = () => {
    for (let i = stepIndex - 1; i >= 0; i -= 1) {
      if (steps[i].anchors.length === 0 || resolveAnchor(steps[i])) {
        // Deliberate step back: bring the stage into view (§7.1).
        scrollOnStepChangeRef.current = true;
        setStepIndex(i);
        return;
      }
    }
  };

  const skip = () => finishTour(activeTour, "skipped");

  const optOut = () => {
    setToursOptedOut(true);
    finishTour(activeTour, "skipped");
  };

  const anchored = step.anchors.length > 0;
  const placed = placement?.key === positionKey;
  const centredWidth =
    typeof window === "undefined"
      ? 360
      : Math.min(360, window.innerWidth - 32);

  return (
    <div
      ref={tipRef}
      role="dialog"
      aria-label={`Tour, step ${stepIndex + 1} of ${steps.length}: ${step.title}`}
      tabIndex={-1}
      className={cn(
        // Spec §7.2, exact: no backdrop blur, no drop-shadow glow.
        // The inline width (below/above) and the centred width
        // match this class (min(360px, 100vw - 2rem)); mx-auto
        // centres the sheet kind, which spans inset-x-0.
        "z-50 max-h-[70vh] overflow-y-auto w-[min(360px,calc(100vw-2rem))] rounded-[var(--radius-card)] border border-border-strong bg-ground p-4 text-ink mx-auto outline-none",
        placement?.kind === "sheet"
          ? "fixed inset-x-0 bottom-0"
          : "fixed",
        !anchored && "left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2",
      )}
      style={
        anchored
          ? placement?.kind === "below" || placement?.kind === "above"
            ? {
                top: placement.top,
                left: placement.left,
                width: placement.width,
                visibility: placed ? "visible" : "hidden",
              }
            : placement?.kind === "sheet"
              ? { visibility: placed ? "visible" : "hidden" }
              : { visibility: "hidden" }
          : { width: centredWidth }
      }
    >
      <div>
        <div className="flex items-center justify-between gap-3">
          <p className="tabular-data font-mono text-xs text-faint">
            Step {stepIndex + 1} of {steps.length}
          </p>
          <button
            type="button"
            onClick={skip}
            aria-label="Close tour"
            className="flex size-8 touch-manipulation items-center justify-center rounded-full border border-border-strong text-base text-muted select-none hover:text-ink"
          >
            ×
          </button>
        </div>

        <h3 className="mt-3 text-[17px] leading-snug font-extrabold tracking-tight text-ink">
          {step.title}
        </h3>
        <p className="mt-2 text-[13px] leading-relaxed text-muted">
          {step.body}
        </p>

        <div className="mt-4 flex gap-2">
          {stepIndex > 0 && (
            <button
              type="button"
              onClick={goBack}
              className="min-h-11 touch-manipulation rounded-[var(--radius-control)] border border-border-strong px-3 py-2 text-sm font-medium text-ink hover:border-accent hover:text-accent"
            >
              ← Back
            </button>
          )}
          <button
            type="button"
            onClick={goNext}
            className="min-h-11 flex-1 touch-manipulation rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-extrabold text-white select-none"
          >
            {isLastDefinedStep ? "Got it" : "Next →"}
          </button>
        </div>
        <button
          type="button"
          onClick={skip}
          className="mt-1 min-h-11 w-full touch-manipulation px-2 py-2 text-center text-xs text-muted select-none hover:text-ink"
        >
          Skip tour
        </button>
        <button
          type="button"
          onClick={optOut}
          className="min-h-11 w-full touch-manipulation px-2 py-2 text-center text-[11px] text-faint select-none hover:text-muted"
        >
          Don&apos;t show tours again
        </button>
      </div>
    </div>
  );
}

/**
 * "Take the tour" button. Rendered on the home page (tour "home")
 * or the compare page (tour "compare"); dispatches the replay
 * event for the named tour, which TourMount listens for. `tour`
 * is "home" (spotlight tour) or a feature name ("compare",
 * "assistant"). Unknown tour names are ignored by TourMount.
 */
export function TourLauncher({
  tour,
  label,
  className,
}: {
  tour: string;
  label?: string;
  className?: string;
}) {
  return (
    <button type="button" className={className} onClick={() => replayTour(tour)}>
      {label ?? "Take the tour"}
    </button>
  );
}
