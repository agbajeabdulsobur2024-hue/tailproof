"use client";

/**
 * First-open onboarding (founder, 11 Dec 2026): a typing agent
 * intro in plain words, an optional name, a Beginner/Professional
 * choice that sets the existing product-wide audience mode, then a
 * guided tour highlighting the real home UI. First visit only —
 * finishing or skipping records completion (lib/onboarding.ts) so
 * returning users are never interrupted again; replay lives in
 * Settings and the home help area.
 *
 * The older home spotlight tour (TourMount) is gated while
 * onboarding is pending and marked seen when onboarding ends, so
 * the two never stack. Presentation only: same evidence in both
 * modes, no score, no safe/scam tag, no investigation is run.
 */

import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAudienceMode } from "@/components/AudienceMode";
import {
  MODE_CHOICES,
  ONBOARDING_DONE_KEY,
  ONBOARDING_INTRO_LINES,
  ONBOARDING_REPLAY_PENDING_KEY,
  ONBOARDING_TOUR_STEPS,
  RECOMMENDED_MODE,
  REPLAY_ONBOARDING_EVENT,
  greetingFor,
  markOnboardingDone,
  nextTourStep,
  previousTourStep,
  readDisplayName,
  replayOnboarding,
  saveDisplayName,
  shouldShowOnboarding,
  type OnboardingPhase,
} from "@/lib/onboarding";
import { markTourSeen } from "@/lib/persistence";
import type { AudienceMode } from "@/lib/plainLanguage";
import { cn } from "@/lib/utils";

const NAME_CHANGED_EVENT = "tailproof:display-name";
const INTRO_TEXT = ONBOARDING_INTRO_LINES.join("\n");
const HIGHLIGHT_CLASSES = [
  "outline-2",
  "outline-solid",
  "outline-accent",
  "outline-offset-2",
  "shadow-[0_0_0_1px_rgba(29,78,216,0.3)]",
];

function prefersReducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

const PRIMARY_BTN =
  "min-h-11 touch-manipulation rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-extrabold text-white select-none transition-[background-color,transform] duration-[160ms] ease-out-strong hover:bg-accent-hover active:scale-[0.97] motion-reduce:active:scale-100";
const QUIET_BTN =
  "min-h-11 touch-manipulation rounded-[var(--radius-control)] border border-border-strong px-3 py-2 text-sm font-medium text-ink select-none transition-[color,border-color,transform] duration-[160ms] ease-out-strong hover:border-accent hover:text-accent active:scale-[0.97] motion-reduce:active:scale-100";
const SKIP_BTN =
  "min-h-11 touch-manipulation px-2 py-2 text-center text-xs text-muted select-none transition-[color] duration-[160ms] ease-out-strong hover:text-ink";

export function OnboardingMount() {
  const pathname = usePathname();
  const { mode, setMode } = useAudienceMode();
  const [phase, setPhase] = useState<OnboardingPhase | null>(null);
  const [tourIndex, setTourIndex] = useState(0);
  const [name, setName] = useState("");
  const [selectedMode, setSelectedMode] =
    useState<AudienceMode>(RECOMMENDED_MODE);
  const [typed, setTyped] = useState(0);
  const cardRef = useRef<HTMLDivElement>(null);
  const phaseRef = useRef<OnboardingPhase | null>(null);
  useEffect(() => {
    phaseRef.current = phase;
  }, [phase]);

  const open = useCallback(
    (firstVisit: boolean) => {
      setName(readDisplayName());
      setSelectedMode(firstVisit ? RECOMMENDED_MODE : mode);
      setTyped(prefersReducedMotion() ? INTRO_TEXT.length : 0);
      setTourIndex(0);
      setPhase("intro");
    },
    [mode],
  );

  // First visit on the home page, or a replay handed over from
  // Settings via the session flag. Deep links are never interrupted.
  useEffect(() => {
    if (pathname !== "/" || phaseRef.current) return;
    let replayPending = false;
    try {
      replayPending =
        window.sessionStorage.getItem(ONBOARDING_REPLAY_PENDING_KEY) ===
        "1";
      if (replayPending) {
        window.sessionStorage.removeItem(ONBOARDING_REPLAY_PENDING_KEY);
      }
    } catch {
      /* ignore */
    }
    if (!replayPending && !shouldShowOnboarding()) return;
    const timer = window.setTimeout(() => open(!replayPending), 400);
    return () => window.clearTimeout(timer);
  }, [pathname, open]);

  useEffect(() => {
    const onReplay = () => {
      if (pathname === "/") open(false);
    };
    window.addEventListener(REPLAY_ONBOARDING_EVENT, onReplay);
    return () =>
      window.removeEventListener(REPLAY_ONBOARDING_EVENT, onReplay);
  }, [pathname, open]);

  const finish = useCallback((value: "seen" | "skipped") => {
    markOnboardingDone(value);
    // The guided tour above replaces the older home spotlight
    // tour for this user; never stack the second one on top.
    markTourSeen("home", value);
    window.dispatchEvent(new Event(NAME_CHANGED_EVENT));
    setPhase(null);
  }, []);

  // Typing intro. Reduced motion shows the full text at once.
  useEffect(() => {
    if (phase !== "intro" || typed >= INTRO_TEXT.length) return;
    const timer = window.setInterval(() => {
      setTyped((n) => Math.min(INTRO_TEXT.length, n + 2));
    }, 24);
    return () => window.clearInterval(timer);
  }, [phase, typed]);

  // Focus the card on every phase/step change (keyboard + SR).
  useEffect(() => {
    if (phase) cardRef.current?.focus();
  }, [phase, tourIndex]);

  // Escape skips onboarding entirely (counts as skipped).
  useEffect(() => {
    if (!phase) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") finish("skipped");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [phase, finish]);

  // Tour highlight: outline the real element and bring it into
  // view. A missing anchor advances instead of crashing.
  useEffect(() => {
    if (phase !== "tour") return;
    const step = ONBOARDING_TOUR_STEPS[tourIndex];
    let el: HTMLElement | null = null;
    for (const selector of step.anchors) {
      const found = document.querySelector(selector);
      if (found instanceof HTMLElement) {
        el = found;
        break;
      }
    }
    if (!el) {
      const next = nextTourStep(tourIndex, ONBOARDING_TOUR_STEPS.length);
      const timer = window.setTimeout(() => {
        if (next === -1) finish("seen");
        else setTourIndex(next);
      }, 0);
      return () => window.clearTimeout(timer);
    }
    el.classList.add(...HIGHLIGHT_CLASSES);
    el.scrollIntoView({
      behavior:
        prefersReducedMotion() || step.id === "mode-toggle"
          ? "auto"
          : "smooth",
      // The mode bar sits at the very top under the sticky header:
      // centre-scrolling it pushes it off a phone screen.
      block: step.id === "mode-toggle" ? "start" : "center",
    });
    return () => el.classList.remove(...HIGHLIGHT_CLASSES);
  }, [phase, tourIndex, finish]);

  if (!phase) return null;

  const trapTab = (event: React.KeyboardEvent) => {
    if (event.key !== "Tab" || !cardRef.current) return;
    const focusable = cardRef.current.querySelectorAll<HTMLElement>(
      'button, input, [href], [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const typingDone = typed >= INTRO_TEXT.length;
  const visibleIntro = INTRO_TEXT.slice(0, typed).split("\n");
  const step = ONBOARDING_TOUR_STEPS[tourIndex];
  const isTour = phase === "tour";

  const card = (
    <div
      ref={cardRef}
      role="dialog"
      aria-modal={!isTour}
      aria-label={
        isTour
          ? `Guided tour, step ${tourIndex + 1} of ${ONBOARDING_TOUR_STEPS.length}: ${step.title}`
          : "Welcome to Tailproof"
      }
      tabIndex={-1}
      onKeyDown={trapTab}
      className={cn(
        "max-h-[86dvh] w-[min(440px,calc(100vw-2rem))] overflow-y-auto rounded-[var(--radius-card)] border border-border-strong bg-ground p-5 text-ink outline-none",
        isTour &&
          "fixed inset-x-0 bottom-4 z-50 mx-auto shadow-[0_8px_30px_rgba(17,24,39,0.18)]",
      )}
    >
      <div className="flex items-center justify-between gap-3">
        <p className="font-mono text-xs text-faint">
          {isTour
            ? `Step ${tourIndex + 1} of ${ONBOARDING_TOUR_STEPS.length}`
            : "Welcome to Tailproof"}
        </p>
        <button
          type="button"
          onClick={() => finish("skipped")}
          aria-label="Skip onboarding"
          className="flex size-8 touch-manipulation items-center justify-center rounded-full border border-border-strong text-base text-muted select-none transition-[color] duration-[160ms] ease-out-strong hover:text-ink"
        >
          ×
        </button>
      </div>

      {phase === "intro" && (
        <>
          <h2 className="mt-3 text-lg font-extrabold tracking-tight">
            Before you check a token
          </h2>
          {/* Screen readers get the whole intro at once; the
              typing is visual only. */}
          <div className="mt-3 space-y-2" aria-label={INTRO_TEXT}>
            {ONBOARDING_INTRO_LINES.map((line, i) => (
              <p
                key={line}
                aria-hidden="true"
                className="min-h-[1.5em] text-[15px] leading-relaxed text-muted"
              >
                {visibleIntro[i] ?? ""}
                {!typingDone &&
                  i === visibleIntro.length - 1 && (
                    <span className="animate-pulse text-accent motion-reduce:animate-none">
                      ▌
                    </span>
                  )}
              </p>
            ))}
          </div>
          <button
            type="button"
            className={cn(PRIMARY_BTN, "mt-5 w-full")}
            onClick={() =>
              typingDone ? setPhase("name") : setTyped(INTRO_TEXT.length)
            }
          >
            {typingDone ? "Continue" : "Show the rest"}
          </button>
          <button
            type="button"
            className={cn(SKIP_BTN, "w-full")}
            onClick={() => finish("skipped")}
          >
            Skip — take me straight in
          </button>
        </>
      )}

      {phase === "name" && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            saveDisplayName(name);
            window.dispatchEvent(new Event(NAME_CHANGED_EVENT));
            setPhase("mode");
          }}
        >
          <h2 className="mt-3 text-lg font-extrabold tracking-tight">
            What should I call you?
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            Optional. It is kept only in this browser, and you can
            change or remove it in Settings.
          </p>
          <label
            htmlFor="onboarding-name"
            className="mt-4 block text-sm font-semibold"
          >
            Your name (optional)
          </label>
          <input
            id="onboarding-name"
            type="text"
            value={name}
            maxLength={40}
            autoComplete="given-name"
            placeholder="e.g. Ada"
            onChange={(event) => setName(event.target.value)}
            className="mt-1.5 min-h-12 w-full rounded-[var(--radius-control)] border border-border-strong bg-ground px-3 py-2 text-base text-ink outline-none focus:border-accent"
          />
          <button type="submit" className={cn(PRIMARY_BTN, "mt-5 w-full")}>
            Continue
          </button>
          <div className="flex items-center justify-between">
            <button
              type="button"
              className={SKIP_BTN}
              onClick={() => setPhase("intro")}
            >
              ← Back
            </button>
            <button
              type="button"
              className={SKIP_BTN}
              onClick={() => setPhase("mode")}
            >
              Skip this step
            </button>
          </div>
        </form>
      )}

      {phase === "mode" && (
        <>
          <h2 className="mt-3 text-lg font-extrabold tracking-tight">
            {name.trim()
              ? `How should I explain things, ${name.trim().split(/\s+/)[0]}?`
              : "How should I explain things?"}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            Same evidence and figures either way — only the words
            change. You can switch any time from the bar above the
            content on every page, or in Settings.
          </p>
          <div
            role="group"
            aria-label="Beginner or Professional"
            className="mt-4 space-y-2"
          >
            {MODE_CHOICES.map((choice) => {
              const active = selectedMode === choice.id;
              return (
                <button
                  key={choice.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSelectedMode(choice.id)}
                  className={cn(
                    "w-full touch-manipulation rounded-[var(--radius-control)] border px-4 py-3 text-left select-none transition-[border-color,background-color,transform] duration-[160ms] ease-out-strong active:scale-[0.99] motion-reduce:active:scale-100",
                    active
                      ? "border-accent bg-accent-tint"
                      : "border-border-strong hover:border-accent",
                  )}
                >
                  <span className="flex items-center gap-2 text-sm font-extrabold">
                    {choice.label}
                    {choice.recommended && (
                      <span className="rounded-[var(--radius-chip)] bg-accent px-2 py-0.5 text-[11px] font-bold text-white">
                        Recommended
                      </span>
                    )}
                  </span>
                  <span className="mt-1 block text-sm leading-relaxed text-muted">
                    {choice.hint}
                  </span>
                </button>
              );
            })}
          </div>
          <button
            type="button"
            className={cn(PRIMARY_BTN, "mt-5 w-full")}
            onClick={() => {
              // Sets the existing product-wide provider: persisted,
              // shared across pages, reload and other tabs.
              setMode(selectedMode);
              setTourIndex(0);
              setPhase("tour");
            }}
          >
            Start the short tour
          </button>
          <div className="flex items-center justify-between">
            <button
              type="button"
              className={SKIP_BTN}
              onClick={() => setPhase("name")}
            >
              ← Back
            </button>
            <button
              type="button"
              className={SKIP_BTN}
              onClick={() => {
                setMode(selectedMode);
                finish("seen");
              }}
            >
              Skip the tour
            </button>
          </div>
        </>
      )}

      {isTour && (
        <>
          <h2 className="mt-3 text-[17px] leading-snug font-extrabold tracking-tight">
            {step.title}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            {step.body}
          </p>
          <div className="mt-4 flex gap-2">
            {tourIndex > 0 && (
              <button
                type="button"
                className={QUIET_BTN}
                onClick={() => setTourIndex(previousTourStep(tourIndex))}
              >
                ← Back
              </button>
            )}
            <button
              type="button"
              className={cn(PRIMARY_BTN, "flex-1")}
              onClick={() => {
                const next = nextTourStep(
                  tourIndex,
                  ONBOARDING_TOUR_STEPS.length,
                );
                if (next === -1) finish("seen");
                else setTourIndex(next);
              }}
            >
              {tourIndex === ONBOARDING_TOUR_STEPS.length - 1
                ? "Got it — start checking"
                : "Next →"}
            </button>
          </div>
          <button
            type="button"
            className={cn(SKIP_BTN, "w-full")}
            onClick={() => finish("seen")}
          >
            Skip tour
          </button>
        </>
      )}
    </div>
  );

  if (isTour) return card;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/40 p-4 pb-[max(1rem,env(safe-area-inset-bottom))] sm:items-center">
      {card}
    </div>
  );
}

/** "Welcome back, <name>." on the home page when a name is stored;
 *  renders nothing otherwise. Updates live after onboarding or a
 *  Settings edit, and across tabs via the storage event. */
export function OnboardingGreeting() {
  const [greeting, setGreeting] = useState<string | null>(null);
  useEffect(() => {
    const read = () => {
      // No "welcome back" mid-onboarding: greet only once the
      // first visit is complete (or on later visits/replays).
      let done = false;
      try {
        done = window.localStorage.getItem(ONBOARDING_DONE_KEY) !== null;
      } catch { /* ignore */ }
      setGreeting(done ? greetingFor(readDisplayName()) : null);
    };
    read();
    window.addEventListener(NAME_CHANGED_EVENT, read);
    window.addEventListener("storage", read);
    return () => {
      window.removeEventListener(NAME_CHANGED_EVENT, read);
      window.removeEventListener("storage", read);
    };
  }, []);
  if (!greeting) return null;
  return (
    <p className="text-sm font-semibold text-accent">{greeting}</p>
  );
}

/** Replay entry point for Settings and the home help area. From
 *  another route it hands over via sessionStorage and goes home,
 *  where the tour anchors live. */
export function ReplayOnboardingButton({
  label = "Replay the welcome tour",
  className,
}: {
  label?: string;
  className?: string;
}) {
  const pathname = usePathname();
  const router = useRouter();
  return (
    <button
      type="button"
      className={className}
      onClick={() => {
        if (pathname === "/") {
          replayOnboarding();
          return;
        }
        try {
          window.sessionStorage.setItem(
            ONBOARDING_REPLAY_PENDING_KEY,
            "1",
          );
        } catch {
          /* ignore */
        }
        router.push("/");
      }}
    >
      {label}
    </button>
  );
}
