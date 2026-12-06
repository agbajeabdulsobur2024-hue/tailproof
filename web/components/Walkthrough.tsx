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
 * - NO glow ring: the anchored section is marked with a solid amber
 *   outline (2px) + 1px amber hairline at 30% opacity only.
 * - NO full-screen overlay: contextual in-context cards only.
 * - Progressive, dismissible, nonblocking: skip/close from any
 *   stage, no lock-in, no completion gate; the investigation behind
 *   the card stays live and usable throughout.
 * - Once-only: skipping counts as seen; closing counts as seen
 *   (localStorage `tailproof_walkthrough_seen`, survives reload).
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
 * Focus treatment (doc 06 §5.4): solid amber outline + hairline,
 * no glow. Applied to the anchored `[data-walkthrough]` element
 * while its stage is shown. These class names must stay literal in
 * this file so Tailwind generates them.
 */
export const WALKTHROUGH_FOCUS_CLASSES =
  "outline-2 outline-solid outline-accent outline-offset-2 shadow-[0_0_0_1px_rgba(255,160,40,0.3)]";

const FOCUS_CLASS_LIST = WALKTHROUGH_FOCUS_CLASSES.split(" ");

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
  ready,
  onRequestModeChange = null,
  initialStage = null,
  initialDemonstration = false,
  children,
}: {
  /** The investigation the walkthrough belongs to. A new id
   *  re-evaluates the once-only auto-show; navigating away
   *  unmounts the provider and dismisses the walkthrough. */
  investigationId: string;
  /** The completed investigation's report, or null while it has
   *  none (running / failed — the walkthrough does not run). */
  report: CheckReport | null;
  /** True once the investigation record is loaded and completed. */
  ready: boolean;
  onRequestModeChange?: ((mode: "understand" | "verify") => void) | null;
  /** Test / demo hooks only — the live flow starts from the
   *  once-only auto-show. The integration agent does not pass
   *  these. */
  initialStage?: number | null;
  initialDemonstration?: boolean;
  children: ReactNode;
}) {
  const [stage, setStage] = useState<number | null>(initialStage);
  const [demonstration, setDemonstration] = useState(initialDemonstration);
  const [seen, setSeen] = useState<boolean>(() =>
    typeof window === "undefined" ? false : readSeen(WALKTHROUGH_SEEN_KEY),
  );
  // The auto-show fires once per mount; a manual dismiss must not
  // re-trigger it when `ready`/`report` settle afterwards.
  const dismissedRef = useRef(false);
  const autoShownRef = useRef(false);

  const liveData = useMemo(() => deriveWalkthroughData(report), [report]);
  const data: WalkthroughData = demonstration
    ? JOB_WORKED_EXAMPLE_DATA
    : (liveData ?? JOB_WORKED_EXAMPLE_DATA);
  const steps = useMemo(() => buildWalkthroughSteps(data), [data]);

  const dismiss = useCallback(() => {
    // Dismissing the demonstration does not consume the once-only
    // live walkthrough (it was explicitly requested, not the
    // first-investigation flow).
    if (!demonstration) {
      markSeen(WALKTHROUGH_SEEN_KEY);
      setSeen(true);
    }
    dismissedRef.current = true;
    setStage(null);
    setDemonstration(false);
  }, [demonstration]);

  const next = useCallback(() => {
    setStage((current) => {
      if (current === null) return null;
      if (current >= WALKTHROUGH_STAGES.length - 1) {
        // Final stage: "Got it — let's go" ends the walkthrough.
        if (!demonstration) {
          markSeen(WALKTHROUGH_SEEN_KEY);
          setSeen(true);
        }
        dismissedRef.current = true;
        return null;
      }
      return current + 1;
    });
  }, [demonstration]);

  const goToStage = useCallback((index: number) => {
    if (index < 0 || index >= WALKTHROUGH_STAGES.length) return;
    setStage(index);
  }, []);

  const openDemonstration = useCallback(() => {
    setDemonstration(true);
    setStage(0);
  }, []);

  const reopen = useCallback(() => {
    setDemonstration(false);
    setStage(0);
  }, []);

  // Once-only auto-show: on the first completed investigation, when
  // the walkthrough has never been seen. Skipping/closing counts as
  // seen, so it never reappears uninvited. Never overrides a stage
  // already showing (e.g. a test/demo hook).
  useEffect(() => {
    if (!ready || !liveData || seen || dismissedRef.current) return;
    if (autoShownRef.current || stage !== null) return;
    autoShownRef.current = true;
    setDemonstration(false);
    setStage(0);
  }, [ready, liveData, seen, investigationId, stage]);

  // Anchor focus + scroll: the anchored section gets the solid amber
  // outline + hairline while its stage is shown, and is scrolled
  // into view (upper half on mobile, so the bottom sheet never
  // covers it). No dimming, no overlay. Missing anchors (before the
  // integration agent adds data-walkthrough attributes) are a
  // no-op, not a crash.
  useEffect(() => {
    if (stage === null) return;
    const anchorId = WALKTHROUGH_STAGES[stage].anchor;
    const el = document.querySelector(`[data-walkthrough="${anchorId}"]`);
    if (!(el instanceof HTMLElement)) return;
    el.classList.add(...FOCUS_CLASS_LIST);
    const isMobile = window.matchMedia("(max-width: 1023px)").matches;
    el.scrollIntoView({
      behavior: "auto",
      block: isMobile ? "start" : "nearest",
    });
    return () => {
      el.classList.remove(...FOCUS_CLASS_LIST);
    };
  }, [stage]);

  const value = useMemo<WalkthroughContextValue>(
    () => ({
      stage,
      step: stage === null ? null : steps[stage],
      steps,
      total: WALKTHROUGH_STAGES.length,
      demonstration,
      seen,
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
 * workspace `walkthrough` slot: in-flow on desktop (near the
 * anchor, within the workspace), fixed bottom sheet on mobile.
 * It never covers the anchored finding, a classification tag, the
 * verdict, or an explorer link — the anchor scrolls into view
 * above it, and the card itself is dismissible and nonblocking.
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

  if (stage === null || !step) return null;
  const isLast = stage === total - 1;

  return (
    <div
      role="dialog"
      aria-label={`Walkthrough, stage ${stage + 1} of ${total}: ${step.meta.label}`}
      className="max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-50"
    >
      <div
        className="border border-line-strong bg-[#08080a]/97 shadow-[0_-8px_32px_rgba(0,0,0,0.5)] backdrop-blur-sm lg:shadow-none"
        style={{ borderRadius: "0.75rem" }}
      >
        {/* Drag handle — mobile bottom sheet only. */}
        <div aria-hidden className="flex justify-center pt-2 lg:hidden">
          <span className="h-1 w-10 rounded-full bg-line-strong" />
        </div>

        <div className="px-4 pt-3 pb-4 sm:px-5 sm:pb-5">
          {/* Dots + counter + close. Dots: active 22px, inactive
              5px, amber only (doc 06 §5.4). */}
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-1.5" aria-hidden>
              {steps.map((s, i) => (
                <span
                  key={s.meta.id}
                  className={i === stage ? "h-1 bg-accent" : "h-1 bg-line-strong"}
                  style={{ width: i === stage ? 22 : 5 }}
                />
              ))}
            </div>
            <p className="font-mono text-xs text-fg-faint tabular-nums">
              {stage + 1} of {total}
            </p>
            <button
              type="button"
              onClick={dismiss}
              aria-label="Close walkthrough"
              className="flex size-8 touch-manipulation items-center justify-center border border-line-strong text-base text-fg-muted select-none hover:text-fg"
              style={{ borderRadius: "999px" }}
            >
              ×
            </button>
          </div>

          {/* Stage header: number tile + badge + founder label. */}
          <div className="mt-3 flex items-start gap-3">
            <span
              aria-hidden
              className="flex size-10 shrink-0 items-center justify-center border border-accent/30 bg-accent/10 text-lg font-extrabold text-accent"
              style={{ borderRadius: "0.75rem" }}
            >
              {stage + 1}
            </span>
            <div className="min-w-0">
              <span className="inline-block border border-accent/40 bg-accent/15 px-2 py-0.5 font-mono text-[10px] font-bold tracking-[0.15em] text-accent uppercase">
                {step.meta.badge}
              </span>
              <h3 className="mt-1.5 text-[17px] leading-snug font-extrabold tracking-tight text-fg">
                {step.meta.label}
              </h3>
            </div>
          </div>

          {/* Four-part copy (§1.2): what / why / concrete / next. */}
          <div className="mt-3 max-h-[38vh] space-y-2 overflow-y-auto text-[13px] leading-relaxed text-fg-muted lg:max-h-none lg:overflow-visible">
            <p>
              <strong className="font-semibold text-fg">
                What is this?{" "}
              </strong>
              {step.whatIs}
            </p>
            <p>
              <strong className="font-semibold text-fg">
                What does it do for me?{" "}
              </strong>
              {step.whatDoes}
            </p>
            <p>
              <strong className="font-semibold text-fg">
                One concrete thing it tells me:{" "}
              </strong>
              {step.concrete}
            </p>
            <p>
              <strong className="font-semibold text-fg">
                What to look at next:{" "}
              </strong>
              {step.next}
            </p>
            {demonstration ? (
              <p className="text-xs text-fg-faint">{DEMONSTRATION_LABEL}</p>
            ) : null}
          </div>

          {/* Four-stage demo overview (founder decision 4 Dec 2026
              ~13:19 WAT): a visual demonstration of all four
              stages, inside the card, driven by real investigation
              data — not four generic tooltips. Shown only in
              demonstration mode; the live flow never previews a
              later stage (doc 06 §1.7). */}
          {demonstration && (
            <div className="mt-4 border-t border-line pt-3">
              <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
                The four stages
              </p>
              <p className="mt-1 text-xs text-fg-faint">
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
                            : "border-line hover:border-line-strong",
                        )}
                      >
                        <span
                          aria-hidden
                          className={cn(
                            "mt-0.5 flex size-5 shrink-0 items-center justify-center font-mono text-[11px] font-bold",
                            current
                              ? "bg-accent text-accent-ink"
                              : "bg-surface-2 text-fg-muted",
                          )}
                        >
                          {i + 1}
                        </span>
                        <span className="min-w-0">
                          <span
                            className={cn(
                              "block text-[13px] font-semibold",
                              current ? "text-fg" : "text-fg-muted",
                            )}
                          >
                            {s.meta.label}
                          </span>
                          <span className="mt-0.5 block text-xs leading-relaxed text-fg-faint">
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
            <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-3">
              <p className="w-full text-xs leading-relaxed text-fg-muted">
                Try it: switch to Evidence, look at the measured
                pool&apos;s address and creation time, then switch back
                — the finding does not change.
              </p>
              <button
                type="button"
                onClick={() => onRequestModeChange("verify")}
                className="min-h-11 touch-manipulation border border-line-strong px-3 py-2 text-sm font-medium text-fg hover:border-accent hover:text-accent"
              >
                Switch to Evidence
              </button>
              <button
                type="button"
                onClick={() => onRequestModeChange("understand")}
                className="min-h-11 touch-manipulation border border-line-strong px-3 py-2 text-sm font-medium text-fg hover:border-accent hover:text-accent"
              >
                Back to Verdict
              </button>
            </div>
          )}

          {/* Counter + primary action + skip. No glow here: the
              one-glow-per-screen rule (globals.css
              --shadow-glow-primary) puts the single permitted glow
              on the home mint card's "Start investigation →" key —
              solid amber, never a gradient. */}
          <p className="mt-4 text-center font-mono text-xs text-fg-faint tabular-nums">
            {stage + 1} of {total}
          </p>
          <button
            type="button"
            onClick={next}
            className="mt-2 flex min-h-12 w-full touch-manipulation items-center justify-center gap-2 bg-accent px-4 py-2 text-sm font-extrabold text-accent-ink select-none"
          >
            {isLast ? "Got it — let's go" : "Next →"}
          </button>
          <button
            type="button"
            onClick={dismiss}
            className="mt-1 min-h-11 w-full touch-manipulation px-2 py-2 text-center text-xs text-fg-muted select-none hover:text-fg"
          >
            Skip walkthrough
          </button>
          <p className="mt-1 text-center text-[11px] leading-relaxed text-fg-faint">
            Skipping counts as seen — this walkthrough shows once. No
            dimming, no glow ring: the page stays at full brightness.
          </p>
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
      See a worked example — JOB, investigated 2026-12-03
    </button>
  );
}

/**
 * "How to investigate" — the re-entry link for the live four-stage
 * walkthrough (founder decision 4 Dec 2026 ~15:08 WAT). Renders
 * only once the live walkthrough has been seen and no card is
 * currently showing (`seen && stage === null`): before the first
 * run there is nothing to re-enter (the tour auto-shows), and while
 * the card is open the link would be redundant. Replays the live
 * tour from Identify on the current investigation's actual data —
 * it does not touch the once-only flag or the auto-show guards, so
 * a replay can never cause an auto-restart on later visits.
 * Discreet by design: a small muted text link — not a button, not
 * amber, not prominent.
 */
export function WalkthroughReentryLink() {
  const { reopen, seen, stage } = useWalkthrough();
  if (!seen || stage !== null) return null;
  return (
    <button
      type="button"
      onClick={reopen}
      aria-label="Replay the How to investigate walkthrough"
      className="min-h-11 touch-manipulation text-xs text-fg-muted underline-offset-4 hover:text-fg hover:underline"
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
    if (readSeen(FEATURE_WALKTHROUGH_KEY_PREFIX + feature)) return;
    setQueue((current) =>
      current.includes(feature) ? current : [...current, feature],
    );
  }, []);

  const dismissActive = useCallback(() => {
    setQueue((current) => {
      const [first, ...rest] = current;
      if (first) markSeen(FEATURE_WALKTHROUGH_KEY_PREFIX + first);
      return rest;
    });
  }, []);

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
 * Mobile: bottom sheet, same as the four-stage card.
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

  // Focus the feature's element with the same solid-amber
  // treatment while this card is visible.
  useEffect(() => {
    if (!isActive) return;
    const el = document.querySelector(
      `[data-feature-walkthrough="${feature}"]`,
    );
    if (!(el instanceof HTMLElement)) return;
    el.classList.add(...FOCUS_CLASS_LIST);
    el.scrollIntoView({ behavior: "auto", block: "nearest" });
    return () => {
      el.classList.remove(...FOCUS_CLASS_LIST);
    };
  }, [isActive, feature]);

  if (!isActive || !ctx) return null;

  return (
    <div
      role="dialog"
      aria-label={`About ${title}`}
      className="max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 max-lg:z-50"
    >
      <div
        className="border border-line-strong bg-[#08080a]/97 backdrop-blur-sm"
        style={{ borderRadius: "0.75rem" }}
      >
        <div aria-hidden className="flex justify-center pt-2 lg:hidden">
          <span className="h-1 w-10 rounded-full bg-line-strong" />
        </div>
        <div className="px-4 pt-3 pb-4 sm:px-5 sm:pb-5">
          <div className="flex items-start justify-between gap-3">
            <h3 className="text-[15px] leading-snug font-bold tracking-tight text-fg">
              {title}
            </h3>
            <button
              type="button"
              onClick={ctx.dismissActive}
              aria-label={`Dismiss the ${title} explanation`}
              className="flex size-8 shrink-0 touch-manipulation items-center justify-center border border-line-strong text-base text-fg-muted select-none hover:text-fg"
              style={{ borderRadius: "999px" }}
            >
              ×
            </button>
          </div>
          <div className="mt-2 space-y-2 text-[13px] leading-relaxed text-fg-muted">
            <p>
              <strong className="font-semibold text-fg">
                What is this?{" "}
              </strong>
              {whatIs}
            </p>
            <p>
              <strong className="font-semibold text-fg">
                What does it do for you?{" "}
              </strong>
              {whatDoes}
            </p>
            <p>
              <strong className="font-semibold text-fg">
                One concrete example:{" "}
              </strong>
              {example}
            </p>
          </div>
          <button
            type="button"
            onClick={ctx.dismissActive}
            className="mt-4 min-h-11 w-full touch-manipulation border border-line-strong px-3 py-2 text-sm font-medium text-fg hover:border-accent hover:text-accent"
          >
            Got it
          </button>
        </div>
      </div>
    </div>
  );
}
