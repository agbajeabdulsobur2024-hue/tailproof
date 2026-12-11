"use client";

/**
 * Product-wide Beginner/Professional presentation mode (founder,
 * 11 Dec 2026 ~22:27 WAT): the mode affects everything in the page,
 * how Tailproof shows things in its entirety — not only the
 * investigation conclusion.
 *
 * One provider (mounted in AppShell, so every route is covered),
 * one preference (localStorage `tailproof_audience_mode`, Beginner
 * by default), one toggle component reused by the shell bar, the
 * investigation conclusion and Settings. Changing it anywhere
 * updates every surface in the same tab (custom event), in other
 * tabs (storage event), across navigation (provider stays mounted)
 * and across reload (localStorage + the layout flash guard).
 *
 * Presentation only: same evidence, same conclusion, same figures
 * in both modes. No score, no safe/scam tag in either mode.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";
import {
  AUDIENCE_MODE_EVENT,
  AUDIENCE_MODE_STORAGE_KEY,
  audienceCopy,
  kpiLabel,
  parseAudienceMode,
  type AudienceMode,
  type AudienceSurface,
} from "@/lib/plainLanguage";
import { cn } from "@/lib/utils";

interface AudienceModeState {
  mode: AudienceMode;
  setMode: (next: AudienceMode) => void;
}

const AudienceModeContext = createContext<AudienceModeState | null>(null);

function readStoredMode(): AudienceMode {
  try {
    return parseAudienceMode(
      window.localStorage.getItem(AUDIENCE_MODE_STORAGE_KEY),
    );
  } catch {
    return "beginner";
  }
}

export function AudienceModeProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const stored = useSyncExternalStore(
    (onChange) => {
      window.addEventListener("storage", onChange);
      window.addEventListener(AUDIENCE_MODE_EVENT, onChange);
      return () => {
        window.removeEventListener("storage", onChange);
        window.removeEventListener(AUDIENCE_MODE_EVENT, onChange);
      };
    },
    readStoredMode,
    () => "beginner" as AudienceMode,
  );
  const [override, setOverride] = useState<AudienceMode | null>(null);
  const mode = override ?? stored;

  const setMode = useCallback((next: AudienceMode) => {
    setOverride(next);
    try {
      window.localStorage.setItem(AUDIENCE_MODE_STORAGE_KEY, next);
    } catch {
      // Storage unavailable: the toggle still works for this visit.
    }
    document.documentElement.setAttribute("data-audience", next);
    window.dispatchEvent(new Event(AUDIENCE_MODE_EVENT));
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-audience", mode);
  }, [mode]);

  return (
    <AudienceModeContext.Provider value={{ mode, setMode }}>
      {children}
    </AudienceModeContext.Provider>
  );
}

/** The current mode + setter. Outside the provider (isolated
 *  renders in tests) it degrades to Beginner with a no-op setter —
 *  the default presentation, never a crash. */
export function useAudienceMode(): AudienceModeState {
  const ctx = useContext(AudienceModeContext);
  return ctx ?? { mode: "beginner", setMode: () => {} };
}

const OPTIONS = [
  { id: "beginner", label: "Beginner", hint: "Plain words, gist first" },
  { id: "professional", label: "Professional", hint: "Full detail first" },
] as const;

/** The one toggle, reused everywhere so it looks and behaves the
 *  same on every surface, phone and desktop. */
export function AudienceModeToggle({
  showHint = false,
  className,
}: {
  showHint?: boolean;
  className?: string;
}) {
  const { mode, setMode } = useAudienceMode();
  return (
    <div className={className}>
      <div
        role="group"
        aria-label="Beginner or Professional"
        data-audience-toggle=""
        className="grid w-full scroll-mt-24 grid-cols-2 border border-line-strong sm:inline-grid sm:w-auto"
      >
        {OPTIONS.map((option) => {
          const active = mode === option.id;
          return (
            <button
              key={option.id}
              type="button"
              aria-pressed={active}
              onClick={() => setMode(option.id)}
              className={cn(
                "min-h-12 touch-manipulation px-4 py-2 text-sm font-semibold select-none transition-[background-color,color,transform] duration-150 ease-out-strong motion-reduce:active:scale-100 active:scale-[0.98]",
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
      {showHint ? (
        <p className="mt-2 text-sm leading-relaxed text-muted">
          {mode === "beginner"
            ? "Beginner: plain words, the gist first, blind spots and next step up front. Full detail stays below — same figures."
            : "Professional: full detail, figures, classifications and methodology first. Same evidence as Beginner."}
        </p>
      ) : null}
    </div>
  );
}

/** Shell bar: the toggle is obvious on every page, phone and
 *  desktop, above the content it changes. */
export function AudienceModeBar() {
  const { mode } = useAudienceMode();
  return (
    <div
      data-audience-bar={mode}
      className="scroll-mt-20 border-b border-border bg-ground"
    >
      <div className="mx-auto flex w-full max-w-[1180px] flex-col gap-2 px-5 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-10">
        <p className="text-sm leading-snug text-muted">
          <span className="font-semibold text-ink">
            How Tailproof explains things:{" "}
          </span>
          {mode === "beginner"
            ? "plain words, gist first, blind spots up front."
            : "full detail, figures and methodology first."}{" "}
          Same evidence either way.
        </p>
        <AudienceModeToggle />
      </div>
    </div>
  );
}

/** A surface's heading + lead in the current mode's words. The
 *  copy registry (lib/plainLanguage.ts) owns the wording; this
 *  only renders it. */
export function AudienceLead({
  surface,
  className,
  headingClassName,
}: {
  surface: AudienceSurface;
  className?: string;
  headingClassName?: string;
}) {
  const { mode } = useAudienceMode();
  const copy = audienceCopy(surface, mode);
  return (
    <div data-audience-surface={surface} data-audience-mode={mode} className={className}>
      <h2
        className={cn(
          "text-lg font-semibold leading-[1.35] tracking-[-0.015em] text-ink",
          headingClassName,
        )}
      >
        {copy.heading}
      </h2>
      <p className="mt-1.5 text-sm leading-relaxed text-muted">{copy.lead}</p>
    </div>
  );
}

/** Beginner defers technical detail behind one obvious disclosure;
 *  Professional shows it open. The children are identical — same
 *  figures, same classifications — only the presentation differs. */
export function ModeDetail({
  children,
  beginnerSummary = "Show the full detail — same figures, same proof",
}: {
  children: React.ReactNode;
  beginnerSummary?: string;
}) {
  const { mode } = useAudienceMode();
  if (mode === "professional") return <>{children}</>;
  return (
    <details data-audience-detail="beginner">
      <summary className="cursor-pointer py-2 text-sm font-semibold text-ink">
        {beginnerSummary}
      </summary>
      <div className="pt-2">{children}</div>
    </details>
  );
}

/** KPI/eyebrow label in the current mode's words (figures beside
 *  it are identical in both modes). Usable from server components. */
export function AudienceKpiLabel({ label }: { label: string }) {
  const { mode } = useAudienceMode();
  return <>{kpiLabel(label, mode)}</>;
}
