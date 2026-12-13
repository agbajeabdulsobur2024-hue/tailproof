"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { CheckReport } from "@/lib/types";
import {
  formatBoundaryLiquidity,
  formatUtcShort,
  shortAddress,
} from "@/lib/format";
import {
  asUtcIso,
  useUnderstandVerifyOptional,
} from "@/components/UnderstandVerify";
import {
  buildWalkthroughSteps,
  deriveWalkthroughData,
  DEMONSTRATION_LABEL,
  JOB_WORKED_EXAMPLE_DATA,
  WALKTHROUGH_STAGES,
  WORKED_EXAMPLE_LABEL,
  type WalkthroughData,
  type WalkthroughStep,
} from "@/components/walkthroughSteps";
import { cn } from "@/lib/utils";
import { JOB_DEMO_GENERATED_AT } from "@/lib/constants";

/**
 * Four-stage learning walkthrough (doc 06 §1, DESIGN_INVENTORY §5)
 * + contextual advanced-feature walkthroughs (doc 06 §4).
 *
 * Protected by the founder (4 Dec 2026): an investigative LEARNING
 * experience — Identify / Explore / Interpret / Verify — not a tour
 * of interface controls. Each stage teaches what the user is looking
 * at, why it matters, what the evidence establishes, and what to
 * investigate next, using the ACTUAL investigation data being
 * viewed. JOB only as the labelled worked example, via an explicit
 * link.
 *
 * FOUNDER STAGE LABELS (4 Dec 2026 ~13:19 WAT) govern the card and
 * the demo render: 1 Identify the token · 2 Explore market and
 * on-chain activity · 3 Understand the findings · 4 Verify the
 * evidence. Stage 3 "Understand the findings" is doc 06's
 * "Interpret" stage — same content, founder's label governs; the
 * stage id / data-walkthrough anchor stays "interpret".
 *
 * Hard rules, implemented here (doc 06 + founder no-dim rule):
 * - NO dimming: the page stays at full brightness. Doc 06's 82%
 *   dim overlay is REJECTED and is not implemented.
 * - NO glow ring: the anchored section is marked with a solid
 *   accent outline (2px) + 1px accent hairline at 30% opacity
 *   only — in the light theme the accent is deep blue #1D4ED8.
 * - NO full-screen overlay: contextual in-context cards only.
 * - Progressive, dismissible, nonblocking: skip/close from any
 *   stage, no lock-in, no completion gate; the investigation behind
 *   the card stays live and usable throughout.
 * - On demand only (readability F1, 10 Dec 2026): the tour NEVER
 *   auto-opens. The once-only auto-show on first load is removed:
 *   it covered the conclusion on arrival, so a first-time reader's
 *   first view was the walkthrough, not the report. The tour is
 *   entered deliberately — the "How to investigate" link above the
 *   report, or the labelled JOB worked-example demo link. Skipping
 *   or closing still counts as seen (localStorage
 *   `tailproof_walkthrough_seen`, survives reload).
 * - Mobile: the card is a bottom sheet (full width, docked above
 *   the bottom edge, drag handle); the anchor is scrolled into the
 *   upper half before the card appears; identical copy.
 *
 * DEMO RENDER (founder decision 4 Dec 2026 ~13:19 WAT): the card
 * itself shows a real visual demonstration of the four-stage
 * walkthrough — a four-stage overview strip inside the card, driven
 * by real investigation data (the seeded JOB record), labelled as a
 * demonstration. No separate demo page, no walkthrough redesign.
 * In demonstration mode the overview strip is visible and its rows
 * jump between stages; in the live first-investigation flow the
 * strip is hidden (doc 06 §1.7: no stage previews a later stage).
 * Dismissing the demonstration does NOT mark the live walkthrough
 * seen — the demo is explicitly requested, not the once-only flow.
 */

export const WALKTHROUGH_SEEN_KEY = "tailproof_walkthrough_seen";
export const FEATURE_WALKTHROUGH_KEY_PREFIX = "tailproof_walkthrough_";

/**
 * Focus treatment (doc 06 §5.4, light theme): solid accent outline
 * (2px) + a 1px accent hairline at 30% opacity around the anchored
 * element — no glow, no blur. The hairline is the accent token
 * #1D4ED8 at 30% opacity; the amber `rgba(255,160,40,0.3)` shadow
 * was a leftover from the superseded obsidian/amber direction and
 * is removed here (blue-box defect, 6 Dec 2026). These class names
 * must stay literal in this file so Tailwind generates them.
 *
 * Clearing (blue-box defect): classes added at runtime must clear
 * on EVERY exit path, not just via the focus effect's cleanup.
 * `clearWalkthroughFocus` is the single clearing primitive — it
 * removes the classes from the tracked element AND sweeps every
 * anchored element, so a node replaced between add and cleanup
 * (React reconciliation on a mode switch / investigation refresh)
 * can never strand a highlight. It is called explicitly from
 * dismiss, from the final Next, from the investigation-change
 * reset, from unmount, and from every effect cleanup below.
 */
export const WALKTHROUGH_FOCUS_CLASSES =
  "outline-2 outline-solid outline-accent outline-offset-2 shadow-[0_0_0_1px_rgba(29,78,216,0.3)]";

const FOCUS_CLASS_LIST = WALKTHROUGH_FOCUS_CLASSES.split(" ");

/** The element currently carrying the focus treatment, if any. */
let focusedWalkthroughEl: HTMLElement | null = null;

/**
 * Remove the focus treatment from every element that could carry
 * it: the tracked element, plus a sweep over all tour anchors.
 * Safe to call when nothing is focused; safe on the server (no-op
 * without a document). This is the guarantee behind "no outline
 * remains with no tour active": with no tour active, nothing holds
 * these classes, because every exit path funnels through here.
 */
export function clearWalkthroughFocus(): void {
  if (typeof document === "undefined") return;
  if (focusedWalkthroughEl) {
    focusedWalkthroughEl.classList.remove(...FOCUS_CLASS_LIST);
    focusedWalkthroughEl = null;
  }
  for (const el of document.querySelectorAll(
    "[data-walkthrough], [data-feature-walkthrough]",
  )) {
    el.classList.remove(...FOCUS_CLASS_LIST);
  }
}

/** Apply the focus treatment to one element, clearing any previous
 *  highlight first (step changes never leave two highlights). */
function applyWalkthroughFocus(el: HTMLElement): void {
  clearWalkthroughFocus();
  el.classList.add(...FOCUS_CLASS_LIST);
  focusedWalkthroughEl = el;
}

/* ------------------------------------------------------------------ */
/* Spec §7.3 — responsive tour-target mapping                          */
/*                                                                    */
/* A step that targets the desktop SpineRail or the desktop           */
/* Assistant rail on viewports < 1280px is retargeted to the mobile   */
/* horizontal jump strip (the visible `nav[aria-label="Investigation */
/* sections"]`) or the mobile Assistant trigger button                */
/* (`[aria-label="Ask the assistant"]`) instead. The desktop rail    */
/* carries `hidden lg:block` and the mobile strip `lg:hidden`, so     */
/* the visible one is picked by layout, never by assuming which       */
/* breakpoint class is active — the tour never points at a hidden     */
/* element. Named anchors "spine" / "assistant-rail" resolve the      */
/* same way for any future step that names the rail directly.         */
/* ------------------------------------------------------------------ */

/** The currently visible investigation-sections nav (desktop rail
 *  or mobile jump strip, whichever the viewport shows). */
function visibleSectionsNav(): HTMLElement | null {
  if (typeof document === "undefined") return null;
  for (const n of document.querySelectorAll(
    'nav[aria-label="Investigation sections"]',
  )) {
    if (n instanceof HTMLElement && n.getClientRects().length > 0) {
      return n;
    }
  }
  return null;
}

/** The mobile Assistant trigger button, when it is on screen. */
function visibleAssistantTrigger(): HTMLElement | null {
  if (typeof document === "undefined") return null;
  const trigger = document.querySelector('[aria-label="Ask the assistant"]');
  if (trigger instanceof HTMLElement && trigger.getClientRects().length > 0) {
    return trigger;
  }
  return null;
}

/**
 * §7.3: retarget a resolved element that is (or sits inside) the
 * desktop-only SpineRail / desktop Assistant rail to its mobile
 * equivalent on viewports < 1280px. At >= 1280px, and for targets
 * that are neither rail, the element is returned unchanged.
 */
function resolveResponsiveTourTarget(
  el: HTMLElement | null,
): HTMLElement | null {
  if (!el || typeof window === "undefined") return el;
  if (window.matchMedia("(min-width: 1280px)").matches) return el;
  // Desktop SpineRail: the `hidden lg:block` nav. Its mobile
  // equivalent is the visible sections nav (the jump strip).
  const rail = el.closest('nav[aria-label="Investigation sections"]');
  if (rail instanceof HTMLElement && rail.classList.contains("hidden")) {
    return visibleSectionsNav() ?? el;
  }
  // Desktop Assistant rail (marked [data-assistant-rail] by the
  // workspace): its mobile equivalent is the ASK trigger button.
  if (el.closest("[data-assistant-rail]")) {
    return visibleAssistantTrigger() ?? el;
  }
  return el;
}

/** Resolve a walkthrough anchor id to the element the tour should
 *  point at, applying the §7.3 responsive mapping. */
function resolveWalkthroughTarget(anchorId: string): HTMLElement | null {
  if (typeof document === "undefined") return null;
  if (anchorId === "spine") return visibleSectionsNav();
  if (anchorId === "assistant-rail") {
    if (typeof window !== "undefined" &&
        window.matchMedia("(max-width: 1279px)").matches) {
      return visibleAssistantTrigger();
    }
    const rail = document.querySelector("[data-assistant-rail]");
    return rail instanceof HTMLElement ? rail : null;
  }
  const el = document.querySelector(`[data-walkthrough="${anchorId}"]`);
  return resolveResponsiveTourTarget(
    el instanceof HTMLElement ? el : null,
  );
}

function readSeen(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function markSeen(key: string): void {
  try {
    window.localStorage.setItem(key, "1");
  } catch {
    // Storage unavailable — the walkthrough may reappear; the
    // investigation itself is unaffected.
  }
}

/* ------------------------------------------------------------------ */
/* Four-stage walkthrough provider + step engine                       */
/* ------------------------------------------------------------------ */

interface WalkthroughContextValue {
  /** Current stage index (0–3), or null when not showing. */
  stage: number | null;
  step: WalkthroughStep | null;
  steps: WalkthroughStep[];
  total: number;
  /** True when the card is showing the labelled JOB demonstration. */
  demonstration: boolean;
  /** True once the live walkthrough has been seen (skip/close/
   *  complete) — persisted. */
  seen: boolean;
  /** The live investigation's own walkthrough data, or null when
   *  there is no completed investigation to teach from. The
   *  verify-mode feature card reads this (never the JOB worked
   *  example) for its concrete example. */
  liveData: WalkthroughData | null;
  next: () => void;
  dismiss: () => void;
  goToStage: (index: number) => void;
  /** Open the four-stage demonstration (seeded JOB, labelled). */
  openDemonstration: () => void;
  /** Re-open the live walkthrough on demand (the "How to
   *  investigate" re-entry point — founder decision 4 Dec 2026
   *  ~15:08 WAT, approved; rendered by WalkthroughReentryLink). */
  reopen: () => void;
  /** Switch the Understand/Verify mode (stage 4 try-it). Wired by
   *  the integration agent from UnderstandVerifyProvider. */
  onRequestModeChange: ((mode: "understand" | "verify") => void) | null;
}

const WalkthroughContext = createContext<WalkthroughContextValue | null>(null);

export function useWalkthrough(): WalkthroughContextValue {
  const ctx = useContext(WalkthroughContext);
  if (!ctx) {
    throw new Error(
      "useWalkthrough must be used inside <WalkthroughProvider>.",
    );
  }
  return ctx;
}

export function WalkthroughProvider({
  investigationId,
  report,
  onRequestModeChange = null,
  initialStage = null,
  initialDemonstration = false,
  children,
}: {
  /** The investigation the walkthrough belongs to. A new id
   *  dismisses the walkthrough; navigating away unmounts the
   *  provider and dismisses it. The tour never auto-opens (F1,
   *  10 Dec 2026) — it is entered deliberately, via the
   *  "How to investigate" link or the worked-example demo link. */
  investigationId: string;
  /** The completed investigation's report, or null while it has
   *  none (running / failed — the walkthrough does not run).
   *  Live data derives from this; with no report the tour has
   *  nothing to teach from and `reopen` is a no-op. */
  report: CheckReport | null;
  onRequestModeChange?: ((mode: "understand" | "verify") => void) | null;
  /** Test / demo hooks only — the live flow starts from a
   *  deliberate open (reopen / openDemonstration). The
   *  integration agent does not pass these. */
  initialStage?: number | null;
  initialDemonstration?: boolean;
  children: ReactNode;
}) {
  const [stage, setStage] = useState<number | null>(initialStage);
  const [demonstration, setDemonstration] = useState(initialDemonstration);
  const [seen, setSeen] = useState<boolean>(() =>
    typeof window === "undefined" ? false : readSeen(WALKTHROUGH_SEEN_KEY),
  );
  const scrollOnStageChangeRef = useRef(false);
  // §7.1 fix (6 Dec 2026) — founder decision: the tour must NOT
  // automatically scroll the page on first load. The stage effect
  // below scrolls the stage anchor into view ONLY when this flag
  // is set, and the flag is set ONLY by a deliberate user action
  // that opens or advances the tour (next, goToStage, reopen,
  // openDemonstration). The flag is consumed by the stage effect,
  // so a later stage change never inherits a stale "scroll"
  // instruction. (F1, 10 Dec 2026: there is no auto-show at all
  // any more — the tour opens only deliberately — so the first
  // stage always opens from a user action.)

  const liveData = useMemo(() => deriveWalkthroughData(report), [report]);
  // JOB is the labelled worked example ONLY. When there is no live
  // investigation data the live walkthrough has nothing to teach
  // from: `data` is null, `steps` is empty, and the card renders
  // nothing — JOB figures are never presented as the current
  // investigation's data (doc 06 §1.4). `reopen` is guarded on
  // liveData the same way: with no live data there is nothing
  // to replay.
  const data: WalkthroughData | null = demonstration
    ? JOB_WORKED_EXAMPLE_DATA
    : liveData;
  const steps = useMemo(
    () => (data ? buildWalkthroughSteps(data) : []),
    [data],
  );

  const dismiss = useCallback(() => {
    // Dismissing the demonstration does not consume the once-only
    // live walkthrough (it was explicitly requested, not the
    // first-investigation flow).
    if (!demonstration) {
      markSeen(WALKTHROUGH_SEEN_KEY);
      setSeen(true);
    }
    clearWalkthroughFocus();
    setStage(null);
    setDemonstration(false);
  }, [demonstration]);

  const next = useCallback(() => {
    if (stage === null) return;
    if (stage >= WALKTHROUGH_STAGES.length - 1) {
      // Final stage: "Got it — let's go" ends the walkthrough.
      if (!demonstration) {
        markSeen(WALKTHROUGH_SEEN_KEY);
        setSeen(true);
      }
      clearWalkthroughFocus();
      setStage(null);
      return;
    }
    // Deliberate advance: bring the next stage into view (§7.1).
    scrollOnStageChangeRef.current = true;
    setStage(stage + 1);
  }, [stage, demonstration]);

  const goToStage = useCallback((index: number) => {
    if (index < 0 || index >= WALKTHROUGH_STAGES.length) return;
    // Deliberate jump (stage dots): bring the stage into view.
    scrollOnStageChangeRef.current = true;
    setStage(index);
  }, []);

  const openDemonstration = useCallback(() => {
    setDemonstration(true);
    // Deliberate open: bring the first stage into view.
    scrollOnStageChangeRef.current = true;
    setStage(0);
  }, []);

  const reopen = useCallback(() => {
    // Re-entry replays the LIVE tour on the current
    // investigation's own data. With no live data there is nothing
    // to replay — JOB is never substituted for it.
    if (!liveData) return;
    setDemonstration(false);
    // Deliberate re-entry: bring the first stage into view.
    scrollOnStageChangeRef.current = true;
    setStage(0);
  }, [liveData]);

  // Investigation change: the tour belongs to the investigation it
  // started on. If this provider survives a navigation (the route
  // normally remounts it via key={id}, but the tour must not
  // depend on the parent's key), the tour dismisses itself without
  // counting as seen, and the highlight clears.
  const prevInvestigationIdRef = useRef(investigationId);
  useEffect(() => {
    if (prevInvestigationIdRef.current === investigationId) return;
    prevInvestigationIdRef.current = investigationId;
    clearWalkthroughFocus();
    setStage(null);
    setDemonstration(false);
  }, [investigationId]);

  // Unmount (route change, provider teardown): the highlight
  // clears even if no other exit path ran.
  useEffect(() => () => clearWalkthroughFocus(), []);

  // F1 (readability programme, 10 Dec 2026): NO once-only
  // auto-show. The effect that opened stage 0 on the first
  // completed investigation lived here and is removed: the
  // walkthrough auto-opened over the report and covered the
  // conclusion on arrival. The tour opens only deliberately —
  // `reopen` ("How to investigate") or `openDemonstration`
  // (the labelled JOB worked example) — both of which set the
  // scroll flag, so a deliberate open still brings the first
  // stage into view. Nothing here opens a stage on mount.

  // Anchor focus + scroll: the anchored section gets the solid
  // accent outline + hairline while its stage is shown. Spec §7.1:
  // the anchor is scrolled into view (smooth, centred) BEFORE the
  // focus is applied and before the card computes its popover
  // coordinates from the anchor's rect (the card measures in rAF
  // after paint, and re-measures on scroll while the smooth scroll
  // is in flight). The §7.3 responsive mapping in
  // resolveWalkthroughTarget retargets rail steps on < 1280px
  // viewports. No dimming, no overlay. Missing anchors are a
  // no-op, not a crash. Clearing is belt-and-braces: the apply
  // clears any previous highlight first, and the cleanup sweeps
  // every anchor — so a step change, a dismiss, a skip, a tour
  // end, an unmount, and a route change all clear it.
  //
  // §7.1 fix (6 Dec 2026) — DEVIATION from spec §7.1, founder
  // decision governs: the scroll runs ONLY when the stage change
  // was deliberately initiated by the user (next / goToStage /
  // reopen / openDemonstration set scrollOnStageChangeRef). There
  // is no auto-show any more (F1, 10 Dec 2026), so every stage
  // change is deliberate and the flag is always set when a stage
  // opens. The focus outline is still applied on every stage.
  useEffect(() => {
    if (stage === null) return;
    const anchorId = WALKTHROUGH_STAGES[stage].anchor;
    const el = resolveWalkthroughTarget(anchorId);
    if (!(el instanceof HTMLElement)) return;
    const shouldScroll = scrollOnStageChangeRef.current;
    scrollOnStageChangeRef.current = false;
    if (shouldScroll) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    applyWalkthroughFocus(el);
    return () => {
      clearWalkthroughFocus();
    };
  }, [stage]);

  const value = useMemo<WalkthroughContextValue>(
    () => ({
      stage,
      step: stage === null ? null : (steps[stage] ?? null),
      steps,
      total: WALKTHROUGH_STAGES.length,
      demonstration,
      seen,
      liveData,
      next,
      dismiss,
      goToStage,
      openDemonstration,
      reopen,
      onRequestModeChange,
    }),
    [
      stage,
      steps,
      demonstration,
      seen,
      liveData,
      next,
      dismiss,
      goToStage,
      openDemonstration,
      reopen,
      onRequestModeChange,
    ],
  );

  return (
    <WalkthroughContext.Provider value={value}>
      {children}
    </WalkthroughContext.Provider>
  );
}

/* ------------------------------------------------------------------ */
/* The walkthrough card                                                */
/* ------------------------------------------------------------------ */

/**
 * The walkthrough card. The integration agent mounts this in the
 * workspace `walkthrough` slot: fixed near the anchored element on
 * desktop (below it where space allows, above it where there is
 * room, otherwise docked at the viewport bottom so the anchored
 * section's heading stays visible), fixed bottom sheet on mobile.
 * It never covers the anchored finding, a classification tag, the
 * verdict, or an explorer link — the anchor scrolls into view
 * above it, and the card itself is dismissible and nonblocking.
 *
 * D10 (6 Dec 2026): the card used to be in-flow on desktop, above
 * §A, so the stage scroll (`block: "nearest"`) left it above the
 * viewport at every stage. It is now fixed-positioned on desktop
 * from the anchor's bounding rect at stage activation (and on
 * viewport resize), so it never scrolls off-screen while a stage
 * is active.
 *
 * D3 fix (6 Dec 2026): the wrapper takes no space in normal flow
 * on desktop (zero in-flow height, overflow visible) — the old
 * placeholder height added 639px of document height while open,
 * pushed the report below the fold, and auto-scrolled the page on
 * first load. The card is hidden until its fixed position is
 * computed, so the first paint shows no card at the wrong place;
 * visibility:hidden still reports layout height, so measurement
 * is unaffected. Mobile is untouched: the wrapper stays the fixed
 * bottom sheet.
 *
 * §7.1 fix (6 Dec 2026): the tour no longer auto-scrolls on first
 * load, so the stage-1 anchor can be entirely below the viewport
 * when the card first opens. In that case the card bottom-docks
 * fully visible (the heading clamp does not apply — the heading
 * is off-screen too); once the user scrolls or advances with Next,
 * the card tracks the anchor as before.
 */
export function WalkthroughCard() {
  const {
    stage,
    step,
    steps,
    total,
    demonstration,
    next,
    dismiss,
    goToStage,
    onRequestModeChange,
  } = useWalkthrough();

  // D10 desktop positioning (6 Dec 2026): while a stage is active
  // the card is fixed on desktop, positioned from the anchored
  // section's bounding rect — below the anchor where space allows,
  // above it where there is room, otherwise docked at the viewport
  // bottom (the anchor's heading stays visible above the card).
  // D3 fix (6 Dec 2026): no placeholder height — the wrapper is
  // zero-height on desktop, so opening the walkthrough adds no
  // document height and never shifts the page layout or the anchor
  // the stage effect just scrolled into view. The card is hidden
  // until this position is computed (see the card's className).
  // Mobile is untouched: the wrapper stays the fixed bottom sheet
  // and this state stays null below the lg breakpoint.
  const cardRef = useRef<HTMLDivElement | null>(null);
  // D11/D12 (6 Dec 2026): the height the current desktop position was
  // computed from, and the stage it belongs to. The follow-up
  // re-measure compares against this so it only writes when the
  // fixed-width height differs materially — no update loop.
  const lastMeasuredRef = useRef<{ stage: number; height: number } | null>(
    null,
  );
  const [desktopPos, setDesktopPos] = useState<{
    top: number;
    left: number;
    width: number;
    maxHeight?: number;
  } | null>(null);

  useEffect(() => {
    let raf = 0;
    let raf2 = 0;
    let raf3 = 0;
    let cancelled = false;
    const compute = (remeasure: boolean) => {
      if (cancelled) return;
      if (stage === null || !step) {
        lastMeasuredRef.current = null;
        setDesktopPos(null);
        return;
      }
      if (!window.matchMedia("(min-width: 1024px)").matches) {
        lastMeasuredRef.current = null;
        setDesktopPos(null);
        return;
      }
      const cardEl = cardRef.current;
      if (!cardEl) return;
      const anchorId = WALKTHROUGH_STAGES[stage].anchor;
      // §7.3: the same responsive mapping as the provider effect —
      // a rail step retargets to the mobile jump strip / trigger.
      const anchor = resolveWalkthroughTarget(anchorId);
      // Natural height of the card's content. offsetHeight is the
      // rendered height, but it is capped once maxHeight applies;
      // scrollHeight still reports the full content height, so the
      // max of the two is the true height in both cases. The
      // re-measure must see the content height, not the cap (D11).
      const cardHeight = Math.max(cardEl.offsetHeight, cardEl.scrollHeight);
      if (cardHeight === 0) return;
      // D11 re-measure: only write when the fixed-width height
      // differs materially from the height the current position was
      // computed from. Within 2px means the first pass already
      // measured at the rendered width (stages 2–4).
      if (remeasure) {
        const last = lastMeasuredRef.current;
        if (
          last &&
          last.stage === stage &&
          Math.abs(cardHeight - last.height) <= 2
        ) {
          return;
        }
      }
      const vh = window.innerHeight;
      const vw = window.innerWidth;
      const GAP = 12;
      // Sticky app header is ~63px tall; keep the card clear of it.
      const HEADER = 72;
      const EDGE = 16;
      const rect =
        anchor instanceof HTMLElement
          ? anchor.getBoundingClientRect()
          : null;
      // D12: the anchored section's heading — the first h2/h3 inside
      // the anchor (the section's own h2, or the "Findings" h3 for
      // the interpret anchor). A bottom-docked card must start below
      // it, never cover it.
      const heading =
        anchor instanceof HTMLElement ? anchor.querySelector("h2, h3") : null;
      const headingBottom =
        heading instanceof HTMLElement
          ? heading.getBoundingClientRect().bottom
          : null;
      const width = rect
        ? Math.min(rect.width, vw - EDGE * 2)
        : Math.min(560, vw - EDGE * 2);
      const left = rect
        ? Math.min(Math.max(rect.left, EDGE), vw - width - EDGE)
        : Math.max(EDGE, vw - width - EDGE);
      let top: number;
      if (rect) {
        const below = vh - rect.bottom - GAP - EDGE;
        const above = rect.top - HEADER - GAP - EDGE;
        if (rect.top > vh) {
          // §7.1 fix (6 Dec 2026): the anchor is entirely below
          // the viewport — the first-load case now that the tour
          // no longer auto-scrolls. The "above" branch would
          // compute a top from the anchor's document position and
          // the D12 heading clamp would push it off-screen,
          // leaving only a ~104px sliver visible. Bottom-dock the
          // card fully visible instead; the heading clamp does
          // not apply — the heading is off-screen too. Once the
          // user scrolls or advances (Next), the scroll listener
          // re-measures and the card tracks the anchor as before.
          top = vh - cardHeight - EDGE;
        } else if (cardHeight <= below) top = rect.bottom + GAP;
        else if (cardHeight <= above) top = rect.top - GAP - cardHeight;
        else {
          // Bottom-docked (D12): dock to the viewport bottom, but
          // never above the anchored section's heading — the card's
          // top stays below heading bottom + gap, and maxHeight
          // below caps the card so it still fits to the viewport
          // bottom, with internal scroll for the overflow.
          top = vh - cardHeight - EDGE;
          if (headingBottom !== null) {
            top = Math.max(top, headingBottom + GAP);
          }
        }
      } else {
        // No anchor in the DOM: fixed corner below the header.
        top = HEADER;
      }
      top = Math.max(HEADER, Math.min(top, vh - 120));
      const maxHeight =
        top + cardHeight > vh - EDGE ? vh - top - EDGE : undefined;
      lastMeasuredRef.current = { stage, height: cardHeight };
      // D3 fix (6 Dec 2026): no placeholder height is stored — the
      // wrapper is zero-height on desktop, so fixing the card never
      // shifts the page layout; the re-measure corrects
      // top/maxHeight only.
      setDesktopPos({
        top,
        left,
        width,
        maxHeight,
      });
      // D11: one follow-up re-measure, after the fixed position has
      // been applied and painted (double rAF), so the card is
      // measured at the width it actually renders at. Bounded: the
      // re-measure never schedules another.
      if (!remeasure) {
        raf2 = requestAnimationFrame(() => {
          raf3 = requestAnimationFrame(() => compute(true));
        });
      }
    };
    // requestAnimationFrame: the provider's stage effect (which
    // scrolls the anchor into view) runs after this component's
    // effects, so measure after paint, once the scroll has landed.
    raf = requestAnimationFrame(() => compute(false));
    const onResize = () => compute(false);
    window.addEventListener("resize", onResize);
    // §7.1: the provider scrolls smooth, so the anchor is still
    // moving when the first measure lands — re-measure on scroll
    // (rAF-throttled) so the popover tracks the anchor until the
    // smooth scroll settles, instead of freezing mid-scroll
    // coordinates. Removed with the effect cleanup.
    let scrollRaf = 0;
    const onScroll = () => {
      if (scrollRaf) return;
      scrollRaf = requestAnimationFrame(() => {
        scrollRaf = 0;
        compute(false);
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      cancelAnimationFrame(raf2);
      cancelAnimationFrame(raf3);
      cancelAnimationFrame(scrollRaf);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("scroll", onScroll);
    };
  }, [stage, step, demonstration]);

  // No tour stage showing: the tour card renders nothing — but
  // the slot can host the contextual verify-mode feature card
  // (which itself renders null unless its feature is active, so
  // this is a no-op on most renders). The feature card lives in
  // the same header slot as the tour card, directly beside the
  // Verdict/Evidence toggle it explains.
  if (stage === null || !step) return <VerifyModeFeatureCard />;
  const isLast = stage === total - 1;

  return (
    <div
      role="dialog"
      aria-label={`Walkthrough, stage ${stage + 1} of ${total}: ${step.meta.label}`}
      // D3 fix (6 Dec 2026): zero in-flow height on desktop with
      // visible overflow — the wrapper reserves no document space
      // (the old placeholder height added 639px while open and
      // pushed the report below the fold). Mobile bottom sheet
      // unchanged (max-lg:fixed).
      className="max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-50 lg:h-0 lg:overflow-visible"
    >
      <div
        ref={cardRef}
        className={cn(
          // Spec §7.2, exact: no backdrop blur, no drop-shadow glow.
          // The desktop fixed width below (inline style) overrides
          // the width class on desktop; on mobile the sheet wrapper
          // is full-width and mx-auto centres the 360px card.
          "w-[min(360px,calc(100vw-2rem))] rounded-[var(--radius-card)] border border-border-strong bg-ground p-4 text-ink mx-auto",
          desktopPos?.maxHeight !== undefined && "overflow-y-auto",
          // D3 fix (6 Dec 2026): hidden on desktop until the fixed
          // position is computed, so the card never flashes at its
          // in-flow spot on first paint. visibility:hidden still
          // reports layout height, so the measurement above is
          // unaffected. Mobile is untouched: desktopPos is null
          // below lg, but lg:invisible only applies at >= 1024px.
          desktopPos === null && "lg:invisible",
        )}
        style={{
          ...(desktopPos
            ? {
                position: "fixed",
                top: desktopPos.top,
                left: desktopPos.left,
                width: desktopPos.width,
                zIndex: 40,
                ...(desktopPos.maxHeight !== undefined
                  ? { maxHeight: desktopPos.maxHeight }
                  : null),
              }
            : null),
        }}
      >
        {/* Drag handle — mobile bottom sheet only. */}
        <div aria-hidden className="flex justify-center pt-2 lg:hidden">
          <span className="h-1 w-10 rounded-full bg-border-strong" />
        </div>

        <div className="pt-2">
          {/* Dots + counter + close. Dots: active 22px, inactive
              5px, accent only (doc 06 §5.4 — accent is deep blue
              in the light theme). */}
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-1.5" aria-hidden>
              {steps.map((s, i) => (
                <span
                  key={s.meta.id}
                  className={i === stage ? "h-1 bg-accent" : "h-1 bg-border-strong"}
                  style={{ width: i === stage ? 22 : 5 }}
                />
              ))}
            </div>
            <p className="tabular-data font-mono text-xs text-faint">
              {stage + 1} of {total}
            </p>
            <button
              type="button"
              onClick={dismiss}
              aria-label="Close walkthrough"
              className="flex size-8 touch-manipulation items-center justify-center rounded-full border border-border-strong text-base text-muted select-none hover:text-ink"
            >
              ×
            </button>
          </div>

          {/* Stage header: number tile + badge + founder label. */}
          <div className="mt-3 flex items-start gap-3">
            <span
              aria-hidden
              className="flex size-10 shrink-0 items-center justify-center rounded-[var(--radius-card)] border border-accent/30 bg-accent/10 text-lg font-extrabold text-accent"
            >
              {stage + 1}
            </span>
            <div className="min-w-0">
              <span className="inline-block border border-accent/40 bg-accent/15 px-2 py-0.5 font-mono text-[10px] font-bold tracking-[0.15em] text-accent uppercase">
                {step.meta.badge}
              </span>
              <h3 className="mt-1.5 text-[17px] leading-snug font-extrabold tracking-tight text-ink">
                {step.meta.label}
              </h3>
            </div>
          </div>

          {/* Four-part copy (§1.2): what / why / concrete / next. */}
          <div className="mt-3 max-h-[38vh] space-y-2 overflow-y-auto text-[13px] leading-relaxed text-muted lg:max-h-none lg:overflow-visible">
            <p>
              <strong className="font-semibold text-ink">
                What is this?{" "}
              </strong>
              {step.whatIs}
            </p>
            <p>
              <strong className="font-semibold text-ink">
                What does it do for me?{" "}
              </strong>
              {step.whatDoes}
            </p>
            <p>
              <strong className="font-semibold text-ink">
                One concrete thing it tells me:{" "}
              </strong>
              {step.concrete}
            </p>
            <p>
              <strong className="font-semibold text-ink">
                What to look at next:{" "}
              </strong>
              {step.next}
            </p>
            {demonstration ? (
              <p className="text-xs text-faint">{DEMONSTRATION_LABEL}</p>
            ) : null}
          </div>

          {/* Four-stage demo overview (founder decision 4 Dec 2026
              ~13:19 WAT): a visual demonstration of all four
              stages, inside the card, driven by real investigation
              data — not four generic tooltips. Shown only in
              demonstration mode; the live flow never previews a
              later stage (doc 06 §1.7). */}
          {demonstration && (
            <div className="mt-4 border-t border-border pt-3">
              <p className="font-mono text-label tracking-widest text-faint uppercase">
                The four stages
              </p>
              <p className="mt-1 text-xs text-faint">
                {WORKED_EXAMPLE_LABEL}
              </p>
              <ol className="mt-2 space-y-1">
                {steps.map((s, i) => {
                  const current = i === stage;
                  return (
                    <li key={s.meta.id}>
                      <button
                        type="button"
                        onClick={() => goToStage(i)}
                        aria-current={current ? "step" : undefined}
                        className={cn(
                          "flex w-full touch-manipulation items-start gap-2.5 border px-2.5 py-2 text-left",
                          current
                            ? "border-accent/60 bg-accent/5"
                            : "border-border hover:border-border-strong",
                        )}
                      >
                        <span
                          aria-hidden
                          className={cn(
                            "mt-0.5 flex size-5 shrink-0 items-center justify-center font-mono text-[11px] font-bold",
                            current
                              ? "bg-accent text-white"
                              : "bg-surface text-muted",
                          )}
                        >
                          {i + 1}
                        </span>
                        <span className="min-w-0">
                          <span
                            className={cn(
                              "block text-[13px] font-semibold",
                              current ? "text-ink" : "text-muted",
                            )}
                          >
                            {s.meta.label}
                          </span>
                          <span className="mt-0.5 block text-xs leading-relaxed text-faint">
                            {s.demoFact}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            </div>
          )}

          {/* Stage 4 try-it (doc 06 §3.1): operate the mode switch
              on the user's own data — switch to Evidence, look at one
              concrete record, switch back, confirm the finding did
              not change. Rendered only when the integration agent
              wired the mode setter. */}
          {step.meta.id === "verify" && onRequestModeChange && (
            <div className="mt-4 flex flex-wrap gap-2 border-t border-border pt-3">
              <p className="w-full text-xs leading-relaxed text-muted">
                Try it: switch to Evidence, look at the measured
                pool&apos;s address and creation time, then switch back
                — the finding does not change.
              </p>
              <button
                type="button"
                onClick={() => onRequestModeChange("verify")}
                className="min-h-11 touch-manipulation border border-border-strong px-3 py-2 text-sm font-medium text-ink hover:border-accent hover:text-accent"
              >
                Switch to Evidence
              </button>
              <button
                type="button"
                onClick={() => onRequestModeChange("understand")}
                className="min-h-11 touch-manipulation border border-border-strong px-3 py-2 text-sm font-medium text-ink hover:border-accent hover:text-accent"
              >
                Back to Verdict
              </button>
            </div>
          )}

          {/* Counter + primary action + skip. No glow here: the
              spec forbids box-shadow glows anywhere — the primary
              action is solid accent blue, never a gradient.
              D12: when the card scrolls internally (maxHeight set),
              the footer is sticky at the card's bottom edge, on a
              solid ground background with a hairline above it, so
              Skip / progress / Next stay visible and reachable
              without scrolling the card body to the bottom. When the
              card fits, the footer is plain in-flow content,
              exactly as before (mobile included: desktopPos is null
              below lg, so nothing here changes the bottom sheet). */}
          <div
            className={cn(
              desktopPos?.maxHeight !== undefined &&
                "sticky bottom-0 -mx-4 border-t border-border bg-ground px-4 pt-3",
            )}
          >
            <p
              className={cn(
                "tabular-data text-center font-mono text-xs text-faint",
                desktopPos?.maxHeight === undefined && "mt-4",
              )}
            >
              {stage + 1} of {total}
            </p>
            <button
              type="button"
              onClick={next}
              className="mt-2 flex min-h-12 w-full touch-manipulation items-center justify-center gap-2 rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-extrabold text-white select-none"
            >
              {isLast ? "Got it — let's go" : "Next →"}
            </button>
            <button
              type="button"
              onClick={dismiss}
              className="mt-1 min-h-11 w-full touch-manipulation px-2 py-2 text-center text-xs text-muted select-none hover:text-ink"
            >
              Skip walkthrough
            </button>
            <p className="mt-1 text-center text-[11px] leading-relaxed text-faint">
              Skipping counts as seen. No dimming, no glow ring: the
              page stays at full brightness.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

/**
 * "See a worked example" — the explicit entry to the labelled JOB
 * demonstration (doc 06 §1.4/§1.6). Must be used inside
 * <WalkthroughProvider>. Opens the card in demonstration mode; the
 * card itself carries the demonstration label and the four-stage
 * overview. The link text never substitutes JOB for the user's own
 * investigation.
 */
export function WalkthroughDemoLink({ className }: { className?: string }) {
  const { openDemonstration } = useWalkthrough();
  return (
    <button
      type="button"
      onClick={openDemonstration}
      className={cn(
        "min-h-11 touch-manipulation text-left text-sm text-accent underline-offset-4 hover:underline",
        className,
      )}
    >
      See a worked example — JOB, investigated{" "}
      {JOB_DEMO_GENERATED_AT.slice(0, 10)}
    </button>
  );
}

/* ------------------------------------------------------------------ */
/* Verify-mode contextual walkthrough (doc 06 §4, IA §5.1)            */
/*                                                                    */
/* "First switching to Verify mode" is the named example trigger     */
/* for a contextual advanced-feature walkthrough. The card is         */
/* requested the first time the user switches to Evidence mode       */
/* while no tour stage is showing — decoupled from the four-stage     */
/* tour's seen flag (D1, 6 Dec 2026): the tour taught the spine;      */
/* this card teaches Evidence mode itself (IA §5.1, doc 03 §4), so    */
/* it fires once on the first Evidence switch even after the tour     */
/* was seen or skipped. It is gated only by its own per-feature       */
/* seen key (`tailproof_walkthrough_verify-mode`). One card at a       */
/* time (the feature queue), once per feature, dismissible,           */
/* nonblocking — the toggle keeps working while the card is           */
/* visible. The example is computed from the LIVE investigation's     */
/* data via `liveData` — the measured pool's address, creation        */
/* time, and boundary-liquidity figure with its classification, or    */
/* an honest "no measured pool" line. JOB figures are never used      */
/* here: the card never reads the worked example.                     */
/* ------------------------------------------------------------------ */

function FeatureMono({ children }: { children: ReactNode }) {
  return (
    <span className="font-mono text-xs text-ink break-all">{children}</span>
  );
}

function VerifyModeFeatureCard() {
  const featureCtx = useContext(FeatureWalkthroughContext);
  const modeCtx = useUnderstandVerifyOptional();
  const { stage, liveData } = useWalkthrough();
  const requestedRef = useRef(false);

  const mode = modeCtx?.mode ?? null;
  useEffect(() => {
    if (!featureCtx || mode !== "verify") return;
    if (stage !== null) return; // never stack on the four-stage tour
    // Decoupled from the four-stage tour's seen flag (D1, 6 Dec
    // 2026): the tour's seen/skipped state must not gate this
    // card — it fires once on the first Evidence switch, even
    // after the tour was seen or skipped. Only its own
    // per-feature seen key gates it (also enforced by
    // FeatureWalkthroughProvider.request).
    if (readSeen(FEATURE_WALKTHROUGH_KEY_PREFIX + "verify-mode")) return;
    if (requestedRef.current) return;
    requestedRef.current = true;
    featureCtx.request("verify-mode");
  }, [featureCtx, mode, stage]);

  if (!featureCtx) return null;
  const measured = liveData?.measuredPool ?? null;
  const liquidity =
    measured && measured.liquidityUsd
      ? formatBoundaryLiquidity(measured.liquidityUsd, measured.classification)
      : null;

  return (
    <FeatureWalkthroughCard
      feature="verify-mode"
      title="Evidence mode"
      whatIs={
        <>
          Evidence mode shows the records behind each finding — pool
          addresses, creation times, the measurement rules — beside
          the same findings Verdict shows.
        </>
      }
      whatDoes={
        <>
          It lets you check a claim against its record instead of
          taking the finding on trust. The findings do not change —
          only the detail shown. More detail is not more certainty.
        </>
      }
      example={
        measured ? (
          <>
            On this investigation, the measured pool is{" "}
            <FeatureMono>{shortAddress(measured.address, 8, 8)}</FeatureMono>
            {measured.createdAt ? (
              <>
                {" "}
                created{" "}
                <FeatureMono>
                  {formatUtcShort(asUtcIso(measured.createdAt))}
                </FeatureMono>
              </>
            ) : null}
            {liquidity ? (
              <>
                {" "}
                — boundary liquidity{" "}
                <FeatureMono>{liquidity}</FeatureMono>{" "}
                {measured.classification ?? "Unknown"}.
              </>
            ) : (
              "."
            )}
          </>
        ) : (
          <>
            This investigation has no measured pool, so Evidence
            shows the identified pools with no figures attached —
            nothing is invented for them.
          </>
        )
      }
    />
  );
}

/**
 * "How to investigate" — the on-demand entry to the live four-stage
 * walkthrough (founder decision 4 Dec 2026 ~15:08 WAT). Renders
 * whenever the live tour can run (live data exists) and no card is
 * currently showing: the tour never auto-opens any more (F1,
 * 10 Dec 2026 — the first-load auto-show covered the conclusion),
 * so this link is the entry, not a re-entry after an auto-shown
 * tour; before live data exists there is nothing to open, and while
 * the card is open the link would be redundant. Opens the live
 * tour from Identify on the current investigation's actual data —
 * it does not touch the once-only flag, so a run can never cause
 * an auto-restart on later visits.
 * Discreet by design: a small muted text link — not a button, not
 * the accent colour, not prominent.
 */
export function WalkthroughReentryLink() {
  const { reopen, liveData, stage } = useWalkthrough();
  if (!liveData || stage !== null) return null;
  return (
    <button
      type="button"
      onClick={reopen}
      aria-label="Replay the How to investigate walkthrough"
      className="min-h-11 touch-manipulation text-xs text-muted underline-offset-4 hover:text-ink hover:underline"
    >
      How to investigate
    </button>
  );
}

/* ------------------------------------------------------------------ */
/* Contextual advanced-feature walkthroughs (doc 06 §4)                */
/*                                                                    */
/* Separate from the four-stage tour: a small card in context, next   */
/* to the feature, never a full-screen overlay, no dimming. Three     */
/* short points (what it is / what it does for you / one concrete     */
/* example from the current investigation's real data — or an honest  */
/* "this investigation has no data for this feature" when none).      */
/* Shown once per feature, per user, on any investigation;            */
/* dismissing counts as seen; one feature at a time (a second waits,  */
/* never stacks); never on a timer. A walkthrough may only be         */
/* attached to a feature whose capability exists.                     */
/* ------------------------------------------------------------------ */

interface FeatureWalkthroughContextValue {
  /** Request a feature's walkthrough (first encounter). No-op when
   *  already seen, already queued, or already active. */
  request: (feature: string) => void;
  /** Dismiss the active feature walkthrough (counts as seen). */
  dismissActive: () => void;
  active: string | null;
}

const FeatureWalkthroughContext =
  createContext<FeatureWalkthroughContextValue | null>(null);

export function FeatureWalkthroughProvider({
  children,
}: {
  children: ReactNode;
}) {
  const [queue, setQueue] = useState<string[]>([]);
  const active = queue[0] ?? null;

  const request = useCallback((feature: string) => {
    try {
      if (window.localStorage.getItem("tailproof.onboarding.v1") === null)
        return;
    } catch {
      /* storage unavailable: do not block the feature card */
    }
    if (readSeen(FEATURE_WALKTHROUGH_KEY_PREFIX + feature)) return;
    setQueue((current) =>
      current.includes(feature) ? current : [...current, feature],
    );
  }, []);

  const dismissActive = useCallback(() => {
    clearWalkthroughFocus();
    setQueue((current) => {
      const [first, ...rest] = current;
      if (first) markSeen(FEATURE_WALKTHROUGH_KEY_PREFIX + first);
      return rest;
    });
  }, []);

  // Unmount: the highlight clears even if no dismiss ran.
  useEffect(() => () => clearWalkthroughFocus(), []);

  const value = useMemo(
    () => ({ request, dismissActive, active }),
    [request, dismissActive, active],
  );

  return (
    <FeatureWalkthroughContext.Provider value={value}>
      {children}
    </FeatureWalkthroughContext.Provider>
  );
}

/** First-encounter trigger for one feature. Call `request()` from
 *  the feature's first enable / open / visit handler — never on a
 *  timer, never on a return visit. */
export function useFeatureWalkthrough(feature: string) {
  const ctx = useContext(FeatureWalkthroughContext);
  if (!ctx) {
    throw new Error(
      "useFeatureWalkthrough must be used inside <FeatureWalkthroughProvider>.",
    );
  }
  const request = useCallback(
    () => ctx.request(feature),
    [ctx, feature],
  );
  return {
    request,
    /** True while this feature's walkthrough is the visible one. */
    isActive: ctx.active === feature,
    dismiss: ctx.dismissActive,
  };
}

/**
 * The contextual card for one advanced feature. Renders only when
 * it is the active feature. The feature's element should carry
 * `data-feature-walkthrough="<feature>"` for the focus treatment.
 * Mobile: bottom sheet, same as the four-stage card. Desktop: the
 * position is measured from the anchor's rect (below the anchor
 * where space allows, above it where there is room, otherwise
 * bottom-docked) — O6 fix (6 Dec 2026): the old fixed bottom-left
 * placement covered the tabs it explains, so the tabs were not
 * visible until the card was dismissed.
 */
export function FeatureWalkthroughCard({
  feature,
  title,
  whatIs,
  whatDoes,
  example,
}: {
  /** Per-feature key, e.g. "compare" — seen-state is
   *  `tailproof_walkthrough_<feature>`. */
  feature: string;
  title: string;
  whatIs: ReactNode;
  whatDoes: ReactNode;
  /** One concrete example from the current investigation's real
   *  data — or "This investigation has no holder data to show"
   *  when none. Never invented data. */
  example: ReactNode;
}) {
  const ctx = useContext(FeatureWalkthroughContext);
  const isActive = ctx?.active === feature;

  // Focus the feature's element with the same solid-accent
  // treatment while this card is visible. Cleared by the shared
  // sweep on dismiss, on unmount, and when the next feature's
  // card takes over — never left behind. §7.3: the responsive
  // mapping retargets rail elements on < 1280px.
  //
  // D2 fix (6 Dec 2026) — DEVIATION from spec §7.1, founder
  // acceptance governs: §7.1 mandates a smooth centred scroll
  // before focus, but centring the tabs scrolled the page to
  // scrollY ~580 while this card sat in-flow near the top of the
  // document, pushing its "Got it" button to y=-118 — above the
  // viewport until the user scrolled back to the top. Two changes:
  // (1) scroll only when the anchor is not already fully visible,
  // and then only the minimal `block: "nearest"` scroll — in the
  // normal first-entry case (user at the top of the page, tabs in
  // view) no scroll happens at all; (2) the card itself is out of
  // normal flow on desktop (fixed bottom-left, see below), so no
  // scroll can ever move it off-screen. Focus is still applied
  // exactly as before.
  useEffect(() => {
    if (!isActive) return;
    const raw = document.querySelector(
      `[data-feature-walkthrough="${feature}"]`,
    );
    const el = resolveResponsiveTourTarget(
      raw instanceof HTMLElement ? raw : null,
    );
    if (!(el instanceof HTMLElement)) return;
    const rect = el.getBoundingClientRect();
    const fullyVisible =
      rect.top >= 0 && rect.bottom <= window.innerHeight;
    if (!fullyVisible) {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    applyWalkthroughFocus(el);
    return () => {
      clearWalkthroughFocus();
    };
  }, [isActive, feature]);

  // O6 fix (6 Dec 2026): desktop position is measured from the
  // anchor's rect — below the tabs where space allows, above them
  // where there is room, otherwise bottom-docked with internal
  // scroll — so the card NEVER covers the tabs it explains. The
  // old fixed bottom-left placement (D2) covered the tabs region
  // (591–624 at 1440×900) while open: the tabs were not visible
  // until "Got it" dismissed the card. The D2 scroll behaviour
  // (the effect above) is untouched; only the card's placement
  // changes. Left stays at the viewport edge (16px), which covers
  // the least report content — the content column starts ~175px
  // in, so the card sits mostly over the left margin. The card is
  // hidden until its position is computed (lg:invisible below;
  // visibility:hidden still reports layout height, so the
  // measurement is unaffected). Mobile bottom sheet unchanged.
  // The position re-measures on scroll (rAF-throttled, like the
  // four-stage card) so it tracks the anchor while the D2 minimal
  // scroll settles, and on resize; the write guard below keeps it
  // from looping. The card stays fully in-viewport in every case
  // (top clamped to [72, vh-120]), so "Got it" can never be
  // pushed off-screen — the D2 guarantee is preserved.
  const cardRef = useRef<HTMLDivElement | null>(null);
  const [desktopPos, setDesktopPos] = useState<{
    top: number;
    left: number;
    width: number;
    maxHeight?: number;
  } | null>(null);
  const lastFeaturePosRef = useRef<{
    top: number;
    left: number;
    width: number;
    maxHeight?: number;
  } | null>(null);

  useEffect(() => {
    let raf = 0;
    let raf2 = 0;
    let raf3 = 0;
    let cancelled = false;
    const compute = (remeasure: boolean) => {
      if (cancelled) return;
      if (!isActive) {
        // Inactive: clear the position (guarded by the ref so a
        // scroll while inactive does not call setState every time).
        // The setState lives in this rAF callback, not in the
        // effect body (react-hooks/set-state-in-effect).
        if (lastFeaturePosRef.current !== null) {
          lastFeaturePosRef.current = null;
          setDesktopPos(null);
        }
        return;
      }
      if (!window.matchMedia("(min-width: 1024px)").matches) {
        lastFeaturePosRef.current = null;
        setDesktopPos(null);
        return;
      }
      const cardEl = cardRef.current;
      if (!cardEl) return;
      const raw = document.querySelector(
        `[data-feature-walkthrough="${feature}"]`,
      );
      const anchor = resolveResponsiveTourTarget(
        raw instanceof HTMLElement ? raw : null,
      );
      // Natural height of the card's content. offsetHeight is the
      // rendered height, but it is capped once maxHeight applies;
      // scrollHeight still reports the full content height, so the
      // max of the two is the true height in both cases.
      const cardHeight = Math.max(cardEl.offsetHeight, cardEl.scrollHeight);
      if (cardHeight === 0) return;
      const vh = window.innerHeight;
      const vw = window.innerWidth;
      const GAP = 12;
      // Sticky app header is ~63px tall; keep the card clear of it.
      const HEADER = 72;
      const EDGE = 16;
      const width = Math.min(360, vw - EDGE * 2);
      const rect =
        anchor instanceof HTMLElement
          ? anchor.getBoundingClientRect()
          : null;
      const left = EDGE;
      let top: number;
      let maxHeight: number | undefined;
      if (rect) {
        const below = vh - rect.bottom - GAP - EDGE;
        const above = rect.top - HEADER - GAP - EDGE;
        if (rect.top > vh) {
          // Anchor entirely below the viewport (the D2 minimal
          // scroll still in flight): bottom-dock fully visible
          // rather than computing a top from a document position
          // that is off-screen.
          top = vh - cardHeight - EDGE;
        } else if (cardHeight <= below) top = rect.bottom + GAP;
        else if (cardHeight <= above) top = rect.top - GAP - cardHeight;
        else {
          // Neither below nor above fits: bottom-dock, capped to
          // the viewport bottom with internal scroll.
          top = vh - cardHeight - EDGE;
          maxHeight = vh - top - EDGE;
        }
      } else {
        // No anchor in the DOM: fixed corner below the header.
        top = HEADER;
      }
      top = Math.max(HEADER, Math.min(top, vh - 120));
      if (maxHeight !== undefined) {
        maxHeight = vh - top - EDGE;
      }
      const pos = { top, left, width, maxHeight };
      const last = lastFeaturePosRef.current;
      if (
        last &&
        last.top === pos.top &&
        last.left === pos.left &&
        last.width === pos.width &&
        last.maxHeight === pos.maxHeight
      ) {
        return;
      }
      lastFeaturePosRef.current = pos;
      setDesktopPos(pos);
      // One follow-up re-measure, after the fixed position has
      // been applied and painted (double rAF), so the card is
      // measured at the width it actually renders at. Bounded: the
      // re-measure never schedules another.
      if (!remeasure) {
        raf2 = requestAnimationFrame(() => {
          raf3 = requestAnimationFrame(() => compute(true));
        });
      }
    };
    // requestAnimationFrame: the D2 focus effect above runs before
    // this component's effects, so measure after paint, once the
    // minimal scroll (if any) has landed.
    raf = requestAnimationFrame(() => compute(false));
    const onResize = () => compute(false);
    window.addEventListener("resize", onResize);
    let scrollRaf = 0;
    const onScroll = () => {
      if (scrollRaf) return;
      scrollRaf = requestAnimationFrame(() => {
        scrollRaf = 0;
        compute(false);
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      cancelAnimationFrame(raf2);
      cancelAnimationFrame(raf3);
      cancelAnimationFrame(scrollRaf);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("scroll", onScroll);
    };
  }, [isActive, feature]);

  if (!isActive || !ctx) return null;

  return (
    <div
      role="dialog"
      aria-label={`About ${title}`}
      // O6 fix (6 Dec 2026): out of normal flow on desktop too —
      // fixed, positioned from the anchor's rect (see the effect
      // above), clear of the docked "Ask assistant" trigger
      // (bottom-right, < 1280px) and never covering the tabs. The
      // mobile bottom sheet is unchanged (max-lg:fixed).
      className={cn(
        "max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-50 lg:fixed lg:z-50",
        desktopPos === null && "lg:invisible",
      )}
      style={
        desktopPos
          ? {
              top: desktopPos.top,
              left: desktopPos.left,
              width: desktopPos.width,
              zIndex: 50,
            }
          : undefined
      }
    >
      <div
        ref={cardRef}
        // Spec §7.2, exact — same popover as the four-stage card.
        className={cn(
          "w-[min(360px,calc(100vw-2rem))] rounded-[var(--radius-card)] border border-border-strong bg-ground p-4 text-ink mx-auto",
          desktopPos?.maxHeight !== undefined && "overflow-y-auto",
        )}
        style={
          desktopPos?.maxHeight !== undefined
            ? { maxHeight: desktopPos.maxHeight }
            : undefined
        }
      >
        <div aria-hidden className="flex justify-center pt-2 lg:hidden">
          <span className="h-1 w-10 rounded-full bg-border-strong" />
        </div>
        <div className="pt-2">
          <div className="flex items-start justify-between gap-3">
            <h3 className="text-[15px] leading-snug font-bold tracking-tight text-ink">
              {title}
            </h3>
            <button
              type="button"
              onClick={ctx.dismissActive}
              aria-label={`Dismiss the ${title} explanation`}
              className="flex size-8 shrink-0 touch-manipulation items-center justify-center rounded-full border border-border-strong text-base text-muted select-none hover:text-ink"
            >
              ×
            </button>
          </div>
          <div className="mt-2 space-y-2 text-[13px] leading-relaxed text-muted">
            <p>
              <strong className="font-semibold text-ink">
                What is this?{" "}
              </strong>
              {whatIs}
            </p>
            <p>
              <strong className="font-semibold text-ink">
                What does it do for you?{" "}
              </strong>
              {whatDoes}
            </p>
            <p>
              <strong className="font-semibold text-ink">
                One concrete example:{" "}
              </strong>
              {example}
            </p>
          </div>
          <button
            type="button"
            onClick={ctx.dismissActive}
            className="mt-4 min-h-11 w-full touch-manipulation rounded-[var(--radius-control)] border border-border-strong px-3 py-2 text-sm font-medium text-ink hover:border-accent hover:text-accent"
          >
            Got it
          </button>
        </div>
      </div>
    </div>
  );
}
