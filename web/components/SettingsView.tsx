"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { FEATURE_WALKTHROUGH_KEY_PREFIX, WALKTHROUGH_SEEN_KEY } from "@/components/Walkthrough";
import { fetchAuthMe } from "@/lib/auth";
import { getAuthSessionId } from "@/lib/persistence";

/**
 * Settings (spec §3.1): access, monitoring & notifications,
 * connected interfaces, data controls. Everything here is real
 * and honest about what does not exist yet:
 *
 * - Signed out, sessions are anonymous — one per investigation,
 *   with the session id kept only in this browser. No account,
 *   no password, nothing to recover. Signed in (Auth0), the
 *   session is stored server-side and tied to your account; the
 *   browser holds only the session id. Sign-in has a real entry
 *   point at /signin; that page says whether the deployment has
 *   sign-in set up. No login button is faked anywhere.
 * - There is no backend preferences store — web notification
 *   preferences are stated as unavailable, not invented.
 * - The public API is enabled on this deployment (decision 6,
 *   founder-approved): bearer-key authenticated for integrations,
 *   and the signed-in web session for this browser; MCP is not
 *   exposed. Nothing here holds a key.
 * - Data controls act on this browser's localStorage only — the
 *   keys the app itself writes (assistant sessions/transcripts,
 *   walkthrough seen-state). Stored investigations live on the
 *   backend and are not touched.
 */

const LOCAL_PREFIXES = [
  "tailproof:assistant-session:",
  "tailproof:assistant-transcript:",
  "tailproof:assistant-autosent:",
  FEATURE_WALKTHROUGH_KEY_PREFIX,
];

function countLocalKeys(): { sessions: number; total: number } {
  if (typeof window === "undefined") return { sessions: 0, total: 0 };
  let sessions = 0;
  let total = 0;
  try {
    for (let i = 0; i < window.localStorage.length; i++) {
      const key = window.localStorage.key(i);
      if (!key) continue;
      if (key.startsWith("tailproof:assistant-session:")) sessions += 1;
      if (
        LOCAL_PREFIXES.some((p) => key.startsWith(p)) ||
        key === WALKTHROUGH_SEEN_KEY
      )
        total += 1;
    }
  } catch {
    // Storage unreadable — report zero rather than fail the page.
  }
  return { sessions, total };
}

export function SettingsView() {
  const [counts, setCounts] = useState({ sessions: 0, total: 0 });
  const [cleared, setCleared] = useState(false);
  const [signedIn, setSignedIn] = useState(false);

  useEffect(() => {
    async function run() {
      await Promise.resolve();
      setCounts(countLocalKeys());
      try {
        const me = await fetchAuthMe(getAuthSessionId());
        setSignedIn(me.authenticated);
      } catch {
        setSignedIn(false);
      }
    }
    void run();
  }, []);

  function clearLocalData() {
    try {
      const doomed: string[] = [];
      for (let i = 0; i < window.localStorage.length; i++) {
        const key = window.localStorage.key(i);
        if (
          key &&
          (LOCAL_PREFIXES.some((p) => key.startsWith(p)) ||
            key === WALKTHROUGH_SEEN_KEY)
        )
          doomed.push(key);
      }
      for (const key of doomed) window.localStorage.removeItem(key);
      setCounts({ sessions: 0, total: 0 });
      setCleared(true);
    } catch {
      // Storage unavailable — nothing was cleared; say nothing
      // happened rather than claim success.
    }
  }

  return (
    <div className="space-y-10">
      <section aria-label="Access">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Access
        </h2>
        {signedIn ? (
          <p className="mt-3 text-sm leading-relaxed text-fg-muted">
            You are signed in. Your session is stored on the server,
            tied to your account; the browser holds only the session
            id. Your tasks, subscriptions, investigations, and
            Telegram link belong to your account, and only your
            account can read or change them. Your investigations are
            reachable from History, and your assistant conversations
            are restored per investigation.
          </p>
        ) : (
          <p className="mt-3 text-sm leading-relaxed text-fg-muted">
            Signed out, this browser uses anonymous sessions — one per
            investigation, with the session id kept only in this
            browser. There is no account, no password, and nothing to
            recover.{" "}
            <Link
              href="/signin"
              className="text-accent underline-offset-4 hover:underline"
            >
              Sign in
            </Link>{" "}
            creates a session stored on the server, tied to your
            account; the browser holds only the session id. Signed in,
            your tasks, subscriptions, investigations, and Telegram
            link belong to your account, and only your account can read
            or change them. Your investigations are reachable from
            History, and your assistant conversations are restored per
            investigation.
          </p>
        )}
        <p className="mt-2 text-sm leading-relaxed text-fg-muted">
          {counts.sessions === 0
            ? "No assistant sessions stored in this browser yet."
            : `${counts.sessions} assistant session${counts.sessions === 1 ? "" : "s"} stored in this browser.`}
        </p>
      </section>

      <section aria-label="Monitoring and notifications">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Monitoring &amp; notifications
        </h2>
        <p className="mt-3 text-sm leading-relaxed text-fg-muted">
          Alerts arrive in Telegram and in-app on the Monitoring page.
          When a watched change fires, the alert names what changed,
          its baseline, and the follow-up investigation. Open the
          linked investigation and read its conclusion first — the
          alert alone is not a risk verdict. Web notification
          preferences aren&apos;t stored yet — there
          is no backend preferences store — so there is nothing to
          configure here. {signedIn
            ? "You are signed in, so your subscriptions and events are on the Monitoring page; you can also set up monitoring in Telegram ("
            : "Sign in to use the Monitoring page, or set up monitoring in Telegram ("}
          <a
            href="https://t.me/tailproof_bot"
            target="_blank"
            rel="noreferrer"
            className="text-accent underline-offset-4 hover:underline"
          >
            @tailproof_bot
          </a>
          , <span className="font-mono text-xs">/monitor</span>) or on
          the{" "}
          <Link href="/monitoring" className="text-accent underline-offset-4 hover:underline">
            Monitoring page
          </Link>
          .
        </p>
      </section>

      <section aria-label="Connected interfaces">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Connected interfaces
        </h2>
        <ul className="mt-3 divide-y divide-line border-y border-line text-sm text-fg-muted">
          <li className="py-3">
            <span className="font-medium text-fg">Web</span> — this
            browser. Signed out, anonymous sessions; signed in, use
            is tied to your account. Investigations, comparisons
            and evidence are read from the stored backend records.
          </li>
          <li className="py-3">
            <span className="font-medium text-fg">Telegram</span> —{" "}
            <a
              href="https://t.me/tailproof_bot"
              target="_blank"
              rel="noreferrer"
              className="text-accent underline-offset-4 hover:underline"
            >
              @tailproof_bot
            </a>
            . Investigate, monitor and get alerts from chat. Telegram
            and web share the same investigation store.
          </li>
          <li className="py-3">
            <span className="font-medium text-fg">Public API &amp; MCP</span>{" "}
            — the public API is enabled on this deployment: bearer-key
            authenticated for integrations, and your signed-in session
            for this browser. MCP is not exposed. Nothing here holds
            a key.
          </li>
        </ul>
      </section>

      <section aria-label="Data">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Data in this browser
        </h2>
        <p className="mt-3 text-sm leading-relaxed text-fg-muted">
          {counts.total === 0
            ? "Nothing stored in this browser by Tailproof yet."
            : `${counts.total} item${counts.total === 1 ? "" : "s"} stored in this browser (assistant sessions and transcripts, walkthrough seen-state).`}
          {" "}Stored investigations live on the backend and are not
          touched by this. Clearing removes the local copies only —
          assistant conversations fall back to the server-stored
          transcript where one exists.
        </p>
        <div className="mt-3">
          <Button
            variant="outline"
            disabled={counts.total === 0}
            onClick={clearLocalData}
          >
            Clear local data
          </Button>
          {cleared && (
            <p className="mt-2 text-sm text-fg-muted">
              Local data cleared.
            </p>
          )}
        </div>
      </section>

      <section aria-label="About">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          About
        </h2>
        <p className="mt-3 text-sm leading-relaxed text-fg-muted">
          Tailproof — evidence-led token investigation. No trade
          execution. No universal safety score. No Signal A claim.
          Rules 2026-12-03.3.{" "}
          <Link href="/#about" className="text-accent underline-offset-4 hover:underline">
            How to read a Tailproof report →
          </Link>
        </p>
      </section>
    </div>
  );
}
