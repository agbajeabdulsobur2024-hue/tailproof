"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { fetchAuthMe } from "@/lib/auth";
import { getAuthSessionId } from "@/lib/persistence";

/**
 * Auth return notice (M-02, 6 Dec 2026).
 *
 * The OIDC callback redirects to the site root with `?auth=linked`
 * or `?auth=error` (backend/main.py: the redirect target is
 * `frontend_origin + "?auth=…"`), but only /signin read that
 * param — so a failed login landed on the home page with no
 * message, and the "Signed in." confirmation was unreachable via
 * the real callback. This component reads the param here, on the
 * page the callback actually lands on, and shows the same
 * plain-language states /signin shows. Anything else renders
 * nothing.
 */
export function AuthReturnNotice() {
  const params = useSearchParams();
  const auth = params.get("auth");
  // ?auth=linked return: "signed-in" once confirmed via
  // /api/auth/me, "unconfirmed" when the check cannot verify it,
  // null when not a return trip. Same states as /signin.
  const [linked, setLinked] = useState<
    "signed-in" | "unconfirmed" | null
  >(null);

  useEffect(() => {
    if (auth !== "linked") return;
    let cancelled = false;
    void fetchAuthMe(getAuthSessionId())
      .then((me) => {
        if (cancelled) return;
        setLinked(me.authenticated ? "signed-in" : "unconfirmed");
      })
      .catch(() => {
        if (cancelled) return;
        setLinked("unconfirmed");
      });
    return () => {
      cancelled = true;
    };
  }, [auth]);

  if (auth === "error") {
    return (
      <p
        role="status"
        className="rounded-xl border border-line bg-surface px-4 py-3.5 text-sm leading-relaxed text-fg-muted"
      >
        Sign-in couldn&apos;t be completed. Nothing was changed. Try
        again, or keep using Tailproof without signing in.
      </p>
    );
  }
  if (auth === "linked" && linked === "signed-in") {
    return (
      <p
        role="status"
        className="rounded-xl border border-line bg-surface px-4 py-3.5 text-sm leading-relaxed text-fg-muted"
      >
        Signed in.
      </p>
    );
  }
  if (auth === "linked" && linked === "unconfirmed") {
    return (
      <p
        role="status"
        className="rounded-xl border border-line bg-surface px-4 py-3.5 text-sm leading-relaxed text-fg-muted"
      >
        Sign-in finished, but it couldn&apos;t be confirmed here. Your
        investigations and the assistant still work without signing
        in.
      </p>
    );
  }
  return null;
}
