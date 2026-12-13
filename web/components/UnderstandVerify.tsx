"use client";

import {
  createContext,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";

/**
 * Verdict / Evidence dual mode (founder, 6 Dec 2026 ~11:03 WAT):
 * the plain verdict first, the evidence one toggle away.
 *
 * Verdict is the default on every investigation, every visit;
 * Evidence is one toggle away. Both modes render the SAME
 * findings, conclusions, classifications, coverage limitations,
 * unknowns, and the exact engine verdict — Evidence only adds
 * the technical detail behind those same findings, inline, in
 * place (addresses, walk detail, transactions, methodology, the
 * evidence explorer, proof links). Evidence never upgrades
 * confidence and never introduces a finding Verdict omits. Mode
 * is per-investigation, per-session state; switching never
 * scrolls, never closes a panel, never changes the current area.
 *
 * The mode VALUES stay "understand" | "verify" (the
 * WorkspaceMode type is unchanged — the walkthrough code depends
 * on those values). Only the user-facing labels are "Verdict" and
 * "Evidence".
 *
 * This file owns ONLY the mode state and the toggle. It does NOT
 * render the report itself (ReportView does that) and it does NOT
 * edit any other component — the integration agent wires ModeToggle
 * into the workspace header. (FE-2026-12-04-01, 4 Dec 2026: the
 * mode-aware findings list that used to sit above the spine was
 * removed — Section A in ReportView is the single findings list;
 * the toggle still controls Evidence detail in place.)
 *
 * VERIFIED tag colour: DECIDED by the founder (4 Dec 2026 ~13:19 WAT,
 * register FE-2026-12-04-01): reuse the existing semantic
 * success/verified green token from the design system — in this app
 * `--color-ok` (#54D69A), used via the `text-ok` / `border-ok`
 * utilities, no hardcoded hex. This supersedes the design
 * inventory's "must not use green" and the Terminal direction's
 * "ok is completed-state only" for the VERIFIED tag specifically.
 * VERIFIED means the evidence was checked against its stated source
 * and methodology — NOT that the broader interpretation or
 * conclusion is guaranteed true. Keep VERIFIED visually distinct
 * from the other classifications, and apply the token consistently
 * wherever VERIFIED appears.
 *
 * COINGECKO CENTRALITY (founder, 4 Dec 2026 ~13:23 WAT): CoinGecko
 * stays central — identity resolution, pool discovery, market
 * intelligence. In the report (Section A): every CoinGecko-sourced
 * figure carries its provenance (method) and check timestamp in
 * BOTH modes, labelled as a cached record, never as live data;
 * market observations (CoinGecko) are visibly distinct from
 * independently verified on-chain evidence (Solana RPC + vault
 * walk) and are never stated as the same kind of fact. No provider
 * is substituted; rendering a stored report makes no live calls.
 */

export type UnderstandVerifyMode = "understand" | "verify";

/** Verbatim coverage caption (C4 F7 / DESIGN_INVENTORY §7). */
export const COVERAGE_CAPTION = "Coverage beyond the cap is unknown, not zero.";

interface UnderstandVerifyContextValue {
  mode: UnderstandVerifyMode;
  setMode: (mode: UnderstandVerifyMode) => void;
}

const UnderstandVerifyContext =
  createContext<UnderstandVerifyContextValue | null>(null);

/**
 * Mode state owner. Mount once per investigation, keyed by
 * investigation id (the integration agent passes a new
 * investigationId per investigation, or keys the provider) —
 * switching investigations resets the mode to Understand.
 */
export function UnderstandVerifyProvider({
  investigationId,
  initialMode = "understand",
  children,
}: {
  investigationId: string;
  /** Test / deep-link hook only — the live default is always
   *  Verdict. The integration agent does not pass this. */
  initialMode?: UnderstandVerifyMode;
  children: ReactNode;
}) {
  const [mode, setModeState] = useState<UnderstandVerifyMode>(initialMode);
  // A new investigation always starts in Verdict (doc 06 §2.5).
  // Render-phase reset (the documented "adjusting state when a prop
  // changes" pattern): no effect, no cascading render.
  const [prevId, setPrevId] = useState(investigationId);
  if (prevId !== investigationId) {
    setPrevId(investigationId);
    setModeState("understand");
  }

  const value = useMemo(
    () => ({
      mode,
      setMode: (next: UnderstandVerifyMode) => setModeState(next),
    }),
    [mode],
  );

  return (
    <UnderstandVerifyContext.Provider value={value}>
      {children}
    </UnderstandVerifyContext.Provider>
  );
}

export function useUnderstandVerify(): UnderstandVerifyContextValue {
  const ctx = useContext(UnderstandVerifyContext);
  if (!ctx) {
    throw new Error(
      "useUnderstandVerify must be used inside <UnderstandVerifyProvider>.",
    );
  }
  return ctx;
}

/**
 * Null-safe read of the mode context. The verify-mode feature
 * walkthrough (Walkthrough.tsx) renders in slots that always sit
 * inside the provider on investigation pages, but it must degrade
 * to "no card" rather than throw if it ever renders outside one.
 */
export function useUnderstandVerifyOptional(): UnderstandVerifyContextValue | null {
  return useContext(UnderstandVerifyContext);
}

/**
 * The single mode toggle (doc 06 §2.5): one control, both mode
 * names labelled, current mode marked. Desktop: inline segmented
 * control in the persistent investigation header. Mobile:
 * full-width segmented control, min 48px height, both labels
 * visible. Switching expands/collapses Evidence detail in place —
 * the toggle itself never navigates or scrolls. Labels are
 * "Verdict" | "Evidence" (founder, 6 Dec 2026); the mode values
 * stay "understand" | "verify".
 */
export function ModeToggle({ className }: { className?: string }) {
  const { mode, setMode } = useUnderstandVerify();
  return (
    <div
      role="group"
      aria-label="Verdict or Evidence"
      // Anchor for the verify-mode feature walkthrough
      // (Walkthrough.tsx): the contextual card highlights this
      // toggle when it first explains Evidence mode.
      data-feature-walkthrough="verify-mode"
      className={cn(
        "grid w-full grid-cols-2 border border-line-strong sm:inline-grid sm:w-auto",
        className,
      )}
    >
      {(
        [
          { id: "understand", label: "Verdict" },
          { id: "verify", label: "Evidence" },
        ] as const
      ).map((option) => {
        const active = mode === option.id;
        return (
          <button
            key={option.id}
            type="button"
            aria-pressed={active}
            onClick={() => setMode(option.id)}
            className={cn(
              "min-h-12 touch-manipulation px-4 py-2 text-sm font-semibold select-none transition-colors duration-150 ease-out-strong active:scale-[0.98]",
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
  );
}

/** The invariant line that sits beside the toggle (prototype
 *  workspace header, verbatim in substance). In Evidence mode it
 *  also links out to evidence search, so a person standing in
 *  Evidence mode can search every stored investigation's evidence
 *  in one click. */
export function ModeNote({ className }: { className?: string }) {
  const { mode } = useUnderstandVerify();
  return (
    <div className={className}>
      <p className="text-xs leading-relaxed text-fg-muted">
        Evidence adds detail. It never changes a finding, how sure
        Tailproof is, or the conclusion.
      </p>
      {mode === "verify" ? (
        <p className="mt-1 text-xs leading-relaxed text-fg-muted">
          Search every stored investigation&apos;s evidence.{" "}
          <Link
            href="/evidence"
            className="text-accent underline-offset-4 hover:underline"
          >
            Search all evidence →
          </Link>
        </p>
      ) : null}
    </div>
  );
}

/**
 * The stored `from_iso` is a minute floor (JOB "2026-10-27T19:13"),
 * so it is rendered at second precision as 19:13:00Z — seconds are
 * never invented (C4 F15). A bare "YYYY-MM-DDTHH:mm" without a
 * timezone parses as LOCAL time in JS, so the UTC designator is
 * attached before formatting.
 */
export function asUtcIso(iso: string | null | undefined): string | null {
  if (!iso) return null;
  if (/Z$|[+-]\d{2}:\d{2}$/.test(iso)) return iso;
  if (/T\d{2}:\d{2}$/.test(iso)) return `${iso}:00Z`;
  if (/T\d{2}:\d{2}:\d{2}$/.test(iso)) return `${iso}Z`;
  return iso;
}
