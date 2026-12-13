"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { AudienceLead } from "@/components/AudienceMode";
import { checkLoginAvailable, fetchAuthMe } from "@/lib/auth";
import {
  getAuthSessionId,
  getCurrentInvestigationId,
  setAuthSessionId,
} from "@/lib/persistence";

/**
 * Sign-in page (/signin). Plain language, no storytelling.
 *
 * Sign-in is NOT set up on this deployment today (the backend's
 * OIDC login returns 503 — verified 6 Dec 2026), so this page
 * checks availability first and never shows a sign-in button that
 * leads to a raw error. When sign-in is unavailable there is no
 * button at all — only what works now.
 *
 * This page must also work when the /api/* rewrites 500 in a
 * sandbox (the known D1 environment limitation): a failed check
 * shows "Couldn't check right now", never a raw error.
 */

type CheckState = "checking" | "available" | "unavailable" | "unknown";

function readAssistantSessionId(): string | null {
  // The assistant session for the current investigation, stored
  // by AssistantPanel under `tailproof:assistant-session:<id>`.
  if (typeof window === "undefined") return null;
  const investigationId = getCurrentInvestigationId();
  if (!investigationId) return null;
  try {
    return window.localStorage.getItem(
      `tailproof:assistant-session:${investigationId}`,
    );
  } catch {
    return null;
  }
}

function newBrowserSessionId(): string | null {
  // Fresh browser, no stored session: mint the id the return
  // trip (?auth=linked) will confirm the login through. The
  // backend adopts it only when it is a well-formed UUID.
  // crypto.randomUUID is a secure-context API (HTTPS +
  // localhost); without it the button still starts a login via
  // start=1, but the return cannot be confirmed here.
  if (typeof window === "undefined") return null;
  try {
    return window.crypto?.randomUUID?.() ?? null;
  } catch {
    return null;
  }
}

function SignInContent({ authParam }: { authParam: string | null }) {
  const [state, setState] = useState<CheckState>("checking");
  // The login URL, built on mount. start=1 marks a real login
  // start (the backend 302s to the provider); without it a bare
  // request is the availability probe and answers 200 JSON. The
  // session id passed is the stored auth session id if one
  // exists, else the current investigation's assistant session
  // id, else one minted here for this browser — so the button
  // always starts a login, even on a fresh browser with no
  // stored session. The id used is stored as the auth session id
  // BEFORE any navigation, so the return trip can confirm it.
  const [loginHref, setLoginHref] = useState("/api/auth/login?start=1");

  useEffect(() => {
    // Reads localStorage once on mount (an external system) to
    // build the login URL — the sanctioned effect use; the
    // set-state-in-effect rule is disabled for this one call
    // because there is no render-time source for this value.
    const sessionId =
      getAuthSessionId() ??
      readAssistantSessionId() ??
      newBrowserSessionId();
    if (sessionId) {
      setAuthSessionId(sessionId);
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setLoginHref(
        `/api/auth/login?session_id=${encodeURIComponent(sessionId)}&start=1`,
      );
    }
  }, []);
  // ?auth=linked return: "signed-in" once confirmed, "unconfirmed"
  // when the check cannot verify it, null when not a return trip.
  const [linked, setLinked] = useState<
    "signed-in" | "unconfirmed" | null
  >(null);

  useEffect(() => {
    let cancelled = false;
    async function run() {
      // M-10: pass the stored session id so the availability probe
      // reuses it instead of minting an orphan server session.
      const sessionId = getAuthSessionId() ?? readAssistantSessionId();
      const { available, checked } =
        await checkLoginAvailable(sessionId);
      if (cancelled) return;
      setState(!checked ? "unknown" : available ? "available" : "unavailable");
      if (authParam === "linked") {
        try {
          const me = await fetchAuthMe(getAuthSessionId());
          if (cancelled) return;
          setLinked(me.authenticated ? "signed-in" : "unconfirmed");
        } catch {
          if (cancelled) return;
          setLinked("unconfirmed");
        }
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [authParam]);

  return (
    <div className="space-y-6">
      <section aria-label="Sign in">
        <h1 className="text-[28px] font-extrabold leading-[1.15] tracking-[-0.01em] text-fg">
          Sign in
        </h1>
        <AudienceLead surface="signin" className="mt-3" headingClassName="sr-only" />

        {authParam === "error" && (
          <p className="mt-4 rounded-xl border border-line bg-surface px-4 py-3.5 text-sm leading-relaxed text-fg-muted">
            Sign-in couldn&apos;t be completed. Nothing was changed. Try
            again, or keep using Tailproof without signing in.
          </p>
        )}

        {authParam === "linked" && linked === "signed-in" && (
          <p className="mt-4 rounded-xl border border-line bg-surface px-4 py-3.5 text-sm leading-relaxed text-fg-muted">
            Signed in.
          </p>
        )}
        {authParam === "linked" && linked === "unconfirmed" && (
          <p className="mt-4 rounded-xl border border-line bg-surface px-4 py-3.5 text-sm leading-relaxed text-fg-muted">
            Sign-in finished, but it couldn&apos;t be confirmed here.
            Your investigations and the assistant still work without
            signing in.
          </p>
        )}

        {state === "checking" && (
          <p className="mt-4 text-sm leading-relaxed text-fg-muted">
            Checking…
          </p>
        )}

        {state === "unknown" && (
          <p className="mt-4 text-sm leading-relaxed text-fg-muted">
            Couldn&apos;t check right now. Try again later — or keep
            using Tailproof without signing in.
          </p>
        )}

        {state === "unavailable" && (
          <>
            <p className="mt-4 text-sm leading-relaxed text-fg-muted">
              Sign-in isn&apos;t set up on this deployment yet.
            </p>
            <p className="mt-3 text-sm leading-relaxed text-fg-muted">
              What works now: investigations and the assistant work
              without sign-in. Monitoring works in Telegram (
              <a
                href="https://t.me/tailproof_bot"
                target="_blank"
                rel="noreferrer"
                className="text-accent underline-offset-4 hover:underline"
              >
                @tailproof_bot
              </a>
              ). Tasks and creating your own watch rule need sign-in
              once it is set up. The recorded watching specimen on the
              judge page needs no account.
            </p>
          </>
        )}

        {state === "available" && (
          <>
            <p className="mt-4 text-sm leading-relaxed text-fg-muted">
              Sign in to use tasks and web monitoring. Investigations
              and the assistant work without sign-in.
            </p>
            <p className="mt-4">
              <a
                href={loginHref}
                className="inline-flex min-h-11 items-center justify-center rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:opacity-90"
              >
                Continue to sign in
              </a>
            </p>
          </>
        )}
      </section>

      <p className="text-sm">
        <Link
          href="/"
          className="text-accent underline-offset-4 hover:underline"
        >
          Back to the overview →
        </Link>
      </p>
    </div>
  );
}

function SignInWithParams() {
  // useSearchParams needs a Suspense boundary for prerendering.
  const params = useSearchParams();
  return <SignInContent authParam={params.get("auth")} />;
}

export default function SignInPage() {
  return (
    <Suspense
      fallback={
        <div className="space-y-6">
          <h1 className="text-[28px] font-extrabold leading-[1.15] tracking-[-0.01em] text-fg">
            Sign in
          </h1>
          <p className="text-sm leading-relaxed text-fg-muted">
            Checking…
          </p>
        </div>
      }
    >
      <SignInWithParams />
    </Suspense>
  );
}
