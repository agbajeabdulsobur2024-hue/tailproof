/**
 * Browser persistence for the Tailproof web app — the current
 * investigation, tour seen-state, and the auth session id.
 * Client-only helpers; every read is guarded for server
 * rendering (window absent → null/false). Keys are namespaced
 * `tailproof.*`. No account, no backend call.
 */

/** The investigation the user is currently looking at — set when an
 *  investigation page loads or a run starts, read by /assistant and
 *  by the shell's "Continue" link. Survives navigation and reload. */
export const CURRENT_INVESTIGATION_KEY = "tailproof.currentInvestigationId";

export function getCurrentInvestigationId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(CURRENT_INVESTIGATION_KEY);
  } catch {
    return null;
  }
}

export function setCurrentInvestigationId(id: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(CURRENT_INVESTIGATION_KEY, id);
  } catch {
    /* Storage unavailable — the app still works; the assistant page
       just shows the way in instead of the stored investigation. */
  }
}

export function clearCurrentInvestigationId(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(CURRENT_INVESTIGATION_KEY);
  } catch {
    /* ignore */
  }
}

/**
 * PR 2 (B2): the pending mint journey — the objective the user
 * submitted and the async turn carrying it, persisted so a
 * reload on the pending page (or a lost `?turn=` URL) still
 * recovers the journey instead of losing the investigation.
 * The durable server-side link is the turn task itself
 * (objective + subject mint/session, then the linked task id in
 * its stored response); this is the client-side recovery key
 * for it. One journey at a time: the mint journey is the entry
 * point and a fresh submit replaces the pending record.
 */
export interface PendingInvestigation {
  mint: string;
  turnId: string;
  sessionId: string | null;
  objective: string;
  question: string | null;
  createdAt: number;
}

export const PENDING_INVESTIGATION_KEY =
  "tailproof.pendingInvestigation";

export function getPendingInvestigation(): PendingInvestigation | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(PENDING_INVESTIGATION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PendingInvestigation>;
    if (
      typeof parsed.mint !== "string" ||
      typeof parsed.turnId !== "string"
    ) {
      return null;
    }
    return {
      mint: parsed.mint,
      turnId: parsed.turnId,
      sessionId: typeof parsed.sessionId === "string"
        ? parsed.sessionId
        : null,
      objective: typeof parsed.objective === "string"
        ? parsed.objective
        : `Investigate ${parsed.mint}`,
      question: typeof parsed.question === "string"
        ? parsed.question
        : null,
      createdAt: typeof parsed.createdAt === "number"
        ? parsed.createdAt
        : Date.now(),
    };
  } catch {
    return null;
  }
}

export function setPendingInvestigation(
  pending: PendingInvestigation,
): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(
      PENDING_INVESTIGATION_KEY,
      JSON.stringify(pending),
    );
  } catch {
    /* Storage unavailable — the URL still carries the turn id. */
  }
}

export function clearPendingInvestigation(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(PENDING_INVESTIGATION_KEY);
  } catch {
    /* ignore */
  }
}

/**
 * PR 2 (B2): the turn that started one investigation, keyed by
 * investigation id — so the investigation page recovers its
 * linked agent task on reload even when the `?turn=` URL
 * parameter is gone (shared link, back navigation). Set when
 * the pending page hands over to the investigation page.
 */
export function investigationTurnKey(investigationId: string): string {
  return `tailproof:investigation-turn:${investigationId}`;
}

export function getInvestigationTurnId(
  investigationId: string,
): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(
      investigationTurnKey(investigationId),
    );
  } catch {
    return null;
  }
}

export function setInvestigationTurnId(
  investigationId: string,
  turnId: string,
): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(
      investigationTurnKey(investigationId),
      turnId,
    );
  } catch {
    /* Storage unavailable — the ?turn= URL still carries it. */
  }
}

/**
 * Tour seen-state — two layers. Layer 1: one flag per tour
 * (`tailproof.tour.<name>` = "seen" | "skipped"). Layer 2: a global
 * opt-out (`tailproof.tours.optOut` = "1") that suppresses every
 * tour. The investigation walkthrough keeps its own existing key
 * (`tailproof_walkthrough_seen`) — these keys are for the home
 * spotlight tour and the feature tours only.
 */
export function tourKey(tour: string): string {
  return `tailproof.tour.${tour}`;
}

export const TOUR_OPT_OUT_KEY = "tailproof.tours.optOut";

export function tourSeen(tour: string): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(tourKey(tour)) !== null;
  } catch {
    return false;
  }
}

export function markTourSeen(
  tour: string,
  value: "seen" | "skipped" = "seen",
): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(tourKey(tour), value);
  } catch {
    /* ignore */
  }
}

export function toursOptedOut(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(TOUR_OPT_OUT_KEY) === "1";
  } catch {
    return false;
  }
}

export function setToursOptedOut(value: boolean): void {
  if (typeof window === "undefined") return;
  try {
    if (value) window.localStorage.setItem(TOUR_OPT_OUT_KEY, "1");
    else window.localStorage.removeItem(TOUR_OPT_OUT_KEY);
  } catch {
    /* ignore */
  }
}

/** Replay a tour on demand. The TourMount component listens for
 *  this event and starts the named tour. */
export const REPLAY_TOUR_EVENT = "tailproof:replay-tour";

export function replayTour(tour: string): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent(REPLAY_TOUR_EVENT, { detail: { tour } }),
  );
}

/**
 * Auth session id — the session passed to /api/auth/login (as its
 * `session_id` query parameter) when sign-in starts, so that
 * /api/auth/me?session_id=<id> can confirm the sign-in across
 * reloads. The backend only returns a tenant id for an
 * authenticated session — no user name or email is stored here
 * or displayed anywhere. Same SSR guard and try/catch pattern
 * as the other helpers: storage failure degrades to signed-out.
 */
export const AUTH_SESSION_KEY = "tailproof.authSessionId";

export function getAuthSessionId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(AUTH_SESSION_KEY);
  } catch {
    return null;
  }
}

export function setAuthSessionId(id: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(AUTH_SESSION_KEY, id);
  } catch {
    /* Storage unavailable — sign-in still completes server-side;
       the header just cannot confirm it across reloads. */
  }
}

export function clearAuthSessionId(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(AUTH_SESSION_KEY);
  } catch {
    /* ignore */
  }
}
