/**
 * First-open onboarding — pure state/copy logic (founder, 11 Dec 2026).
 *
 * Flow: typing agent intro → optional name → Beginner/Professional
 * choice (sets the existing product-wide audience mode) → guided
 * tour of the real home UI. Shown on first visit only; skipping or
 * finishing records completion so returning users never see it
 * again unless they replay it from Settings or the home help area.
 *
 * Local only: the name and completion flag live in this browser's
 * localStorage. No account, no backend call, no investigation, no
 * stored record is read or rewritten. Presentation only — the same
 * evidence is shown in both modes; no score, no safe/scam tag.
 */

import type { AudienceMode } from "./plainLanguage";

export const ONBOARDING_DONE_KEY = "tailproof.onboarding.v1";
export const DISPLAY_NAME_KEY = "tailproof.displayName";
export const REPLAY_ONBOARDING_EVENT = "tailproof:replay-onboarding";
/** Session flag set by Settings replay before navigating home, so
 *  the tour anchors (home UI) exist when onboarding opens. */
export const ONBOARDING_REPLAY_PENDING_KEY =
  "tailproof.onboarding.replayPending";

export type OnboardingPhase = "intro" | "name" | "mode" | "tour";
export const ONBOARDING_PHASES: readonly OnboardingPhase[] = [
  "intro",
  "name",
  "mode",
  "tour",
];

/** Plain-words intro, typed by the agent. No fake safe/scam tag. */
export const ONBOARDING_INTRO_LINES: readonly string[] = [
  "Hello. I am Tailproof.",
  "I investigate Solana tokens: CoinGecko finds the token and pools, Solana checks the evidence on-chain.",
  "I show my blind spots and an evidence receipt you can verify, so you can judge for yourself.",
  "After you leave, I can keep watching in plain words and alert you. I never trade for you, and I never stamp a token “safe” or “scam”.",
];

export const RECOMMENDED_MODE: AudienceMode = "beginner";

export const MODE_CHOICES: readonly {
  id: AudienceMode;
  label: string;
  hint: string;
  recommended: boolean;
}[] = [
  {
    id: "beginner",
    label: "Beginner",
    hint: "Plain words, the gist first, blind spots up front. Full detail stays one tap below.",
    recommended: true,
  },
  {
    id: "professional",
    label: "Professional",
    hint: "Full detail, figures, classifications and methodology first.",
    recommended: false,
  },
];

export interface OnboardingTourStep {
  id: string;
  title: string;
  body: string;
  /** Candidate selectors on the real home UI; first match wins. */
  anchors: string[];
}

/** Six steps over real UI. The toggle step names its exact
 *  location: the bar above the content on every page, and Settings. */
export const ONBOARDING_TOUR_STEPS: readonly OnboardingTourStep[] = [
  {
    id: "investigate",
    title: "Start here: paste a token address",
    body: "Paste a Solana token address — called a mint — and Tailproof investigates that one token. No account and no wallet connection needed.",
    anchors: ["#tour-mint"],
  },
  {
    id: "conclusion",
    title: "Read the conclusion gist first",
    body: "Every investigation leads with a short conclusion in plain words: what was found and what it means. The full detail sits below it — the same evidence either way.",
    anchors: ["#tour-verdict"],
  },
  {
    id: "blind-spots",
    title: "Blind spots are shown, never hidden",
    body: "What Tailproof could not see is labelled UNKNOWN, like this finding. A blind spot is not a clean bill of health — it is a limit on what anyone can claim.",
    anchors: ["#tour-blind-spots"],
  },
  {
    id: "evidence",
    title: "Check the evidence yourself",
    body: "Each finding links to the record behind it. In a full report, the evidence map and bubble map show pools, holders and wallets as far as the evidence goes — and stop where it stops.",
    anchors: ["#tour-evidence"],
  },
  {
    id: "monitoring",
    title: "Keep watching after the check",
    body: "Write a watch rule in plain words and confirm the strict preview of exactly what Tailproof will check. It then checks on its own, logs every check fired, skipped or gap, and alerts you in the app and on Telegram if your account is linked. It never trades for you.",
    anchors: ["#tour-monitoring"],
  },
  {
    id: "mode-toggle",
    title: "Switch Beginner / Professional here",
    body: "This toggle sits in the bar above the content on every page, and again in Settings. Switch any time: the words change, the evidence and figures do not. Your choice is remembered on this device.",
    anchors: ["[data-audience-bar] [data-audience-toggle]"],
  },
];

interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function browserStorage(): StorageLike | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** First visit = no completion record. Anything else (finished or
 *  skipped) means a returning user: never auto-show again. */
export function shouldShowOnboarding(
  storage: StorageLike | null = browserStorage(),
): boolean {
  if (!storage) return false;
  try {
    return storage.getItem(ONBOARDING_DONE_KEY) === null;
  } catch {
    return false;
  }
}

export function markOnboardingDone(
  value: "seen" | "skipped",
  storage: StorageLike | null = browserStorage(),
): void {
  try {
    storage?.setItem(ONBOARDING_DONE_KEY, value);
  } catch {
    /* Storage unavailable: onboarding simply may reappear. */
  }
}

/** Optional display name: trimmed, single-spaced, capped. Empty
 *  means "no name" — the greeting then stays generic/absent. */
export function sanitiseDisplayName(raw: string): string {
  return raw.replace(/\s+/g, " ").trim().slice(0, 40);
}

export function readDisplayName(
  storage: StorageLike | null = browserStorage(),
): string {
  try {
    return sanitiseDisplayName(storage?.getItem(DISPLAY_NAME_KEY) ?? "");
  } catch {
    return "";
  }
}

export function saveDisplayName(
  raw: string,
  storage: StorageLike | null = browserStorage(),
): string {
  const name = sanitiseDisplayName(raw);
  try {
    if (name) storage?.setItem(DISPLAY_NAME_KEY, name);
    else storage?.removeItem(DISPLAY_NAME_KEY);
  } catch {
    /* ignore */
  }
  return name;
}

export function greetingFor(name: string): string | null {
  const clean = sanitiseDisplayName(name);
  return clean ? `Welcome back, ${clean}.` : null;
}

/** Tour navigation bounds: Back from step 0 stays; Next past the
 *  last step finishes (returns -1). */
export function nextTourStep(index: number, total: number): number {
  return index + 1 >= total ? -1 : index + 1;
}
export function previousTourStep(index: number): number {
  return Math.max(0, index - 1);
}

/** Ask the mounted onboarding to replay (same route: home). */
export function replayOnboarding(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(REPLAY_ONBOARDING_EVENT));
}
