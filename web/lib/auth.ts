/**
 * Auth plumbing for the Tailproof web app (6 Dec 2026).
 *
 * Sign-in is OIDC (Auth0) on the backend. A bare probe of
 * GET /api/auth/login (no session id, no start flag) answers 200
 * with {"data": {"available": true, "session_id": null}} and
 * creates no session (B5, 6 Dec 2026); a probe with a stored
 * session id answers 302 to the identity provider; a real login
 * start passes start=1 and answers 302, creating a session when
 * none was supplied (6 Dec 2026 — the /signin button always
 * passes start=1, so it starts a login even with no stored
 * session id); an unconfigured deployment answers 503. So
 * nothing here links a visitor straight at the login endpoint
 * without start=1 — checkLoginAvailable() is the gate, and the
 * /signin page shows the honest state instead of a broken
 * button.
 *
 * Every call is same-origin (`/api/auth/*`), rewritten server-side
 * by Next.js to the FastAPI backend (see next.config.ts). The
 * browser never calls the backend directly.
 *
 * Errors are plain language only — no status codes, no backend
 * detail strings reach the user.
 */

export type AuthMe = {
  authenticated: boolean;
  tenant_id: string | null;
  session_id: string | null;
};

function unwrapAuthMe(body: unknown): AuthMe {
  const record =
    body !== null &&
    typeof body === "object" &&
    "data" in body &&
    (body as { data: unknown }).data !== null &&
    typeof (body as { data: unknown }).data === "object"
      ? (body as { data: Record<string, unknown> }).data
      : (body as Record<string, unknown>);
  return {
    authenticated: record?.authenticated === true,
    tenant_id:
      typeof record?.tenant_id === "string" ? record.tenant_id : null,
    session_id:
      typeof record?.session_id === "string" ? record.session_id : null,
  };
}

/**
 * Who is signed in for this session, if anyone. GET
 * /api/auth/me?session_id=<id>. Throws a plain-language error on
 * any failure — the caller renders its own "couldn't check" state.
 */
export async function fetchAuthMe(sessionId?: string | null): Promise<AuthMe> {
  const suffix = sessionId
    ? `?session_id=${encodeURIComponent(sessionId)}`
    : "";
  let res: Response;
  try {
    res = await fetch(`/api/auth/me${suffix}`, { cache: "no-store" });
  } catch {
    throw new Error("Couldn't check sign-in right now. Try again.");
  }
  if (!res.ok) {
    throw new Error("Couldn't check sign-in right now. Try again.");
  }
  try {
    return unwrapAuthMe(await res.json());
  } catch {
    throw new Error("Couldn't check sign-in right now. Try again.");
  }
}

/**
 * Is sign-in actually set up on this deployment? Fetches
 * /api/auth/login with redirect: "manual". A probe with a stored
 * session id answers with a redirect to the identity provider;
 * a bare probe answers 200 with {"data": {"available": ...}}
 * and creates no session (B5); an unconfigured deployment
 * answers 503. Never throws. The probe never passes start=1 —
 * that flag marks a real login start (the /signin button always
 * passes it) — so this call can never start a login or mint a
 * session by itself.
 *
 * `checked` is false when the answer could not be established at
 * all (network failure, unparseable 200 body, or an unexpected
 * status such as the 500 a sandbox rewrite produces) — the caller
 * shows "couldn't check right now" instead of claiming sign-in
 * is or isn't set up.
 *
 * M-10 (6 Dec 2026): pass the stored session id when one exists.
 * The backend creates a new session record when none is supplied
 * (backend/main.py: the login handler loads or creates one), so a
 * bare probe minted an orphan server session on every /signin
 * visit. Passing the id reuses the stored session instead. When
 * no session id exists yet there is nothing to reuse — since B5
 * the backend answers the bare probe with 200 + available and
 * creates nothing, so no orphan session is minted.
 */
export async function checkLoginAvailable(
  sessionId?: string | null,
): Promise<{
  available: boolean;
  checked: boolean;
}> {
  try {
    const suffix = sessionId
      ? `?session_id=${encodeURIComponent(sessionId)}`
      : "";
    const res = await fetch(`/api/auth/login${suffix}`, {
      redirect: "manual",
    });
    // A redirect is the configured answer. Browsers report a
    // manual redirect as status 0 / type "opaqueredirect"; a
    // same-origin 302 surfaces as status 302. Either means the
    // login endpoint is live.
    if (res.status === 302 || res.type === "opaqueredirect") {
      return { available: true, checked: true };
    }
    // 503 is the backend's own answer for "OIDC login is not
    // configured on this deployment" — a definite unavailable.
    if (res.status === 503) {
      return { available: false, checked: true };
    }
    // 200 is the backend's availability-only answer for a bare
    // probe (no session id): {"data": {"available": true,
    // "session_id": null}, ...} — B5, 6 Dec 2026. A probe with a
    // stored session id gets the 302 above instead.
    if (res.status === 200) {
      try {
        const body: unknown = await res.json();
        const data =
          body !== null &&
          typeof body === "object" &&
          "data" in body &&
          (body as { data: unknown }).data !== null &&
          typeof (body as { data: unknown }).data === "object"
            ? (body as { data: Record<string, unknown> }).data
            : null;
        return { available: data?.available === true, checked: true };
      } catch {
        return { available: false, checked: false };
      }
    }
    return { available: false, checked: false };
  } catch {
    return { available: false, checked: false };
  }
}

/**
 * Sign out for this session. POST /api/auth/logout with
 * { session_id }. Throws a plain-language error on failure.
 */
export async function signOut(sessionId?: string | null): Promise<void> {
  let res: Response;
  try {
    res = await fetch("/api/auth/logout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId ?? null }),
    });
  } catch {
    throw new Error("Couldn't sign out right now. Try again.");
  }
  if (!res.ok) {
    throw new Error("Couldn't sign out right now. Try again.");
  }
}
