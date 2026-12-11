"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { FEATURE_WALKTHROUGH_KEY_PREFIX, WALKTHROUGH_SEEN_KEY } from "@/components/Walkthrough";
import { fetchAuthMe } from "@/lib/auth";
import { AUTH_SESSION_KEY, getAuthSessionId } from "@/lib/persistence";
import { AudienceLead, AudienceModeToggle } from "@/components/AudienceMode";
import { ReplayOnboardingButton } from "@/components/Onboarding";
import {
  DISPLAY_NAME_KEY,
  ONBOARDING_DONE_KEY,
  readDisplayName,
  saveDisplayName,
} from "@/lib/onboarding";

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
        key === WALKTHROUGH_SEEN_KEY ||
        key === ONBOARDING_DONE_KEY ||
        key === DISPLAY_NAME_KEY
      )
        total += 1;
    }
  } catch {
    // Storage unreadable — report zero rather than fail the page.
  }
  return { sessions, total };
}

/**
 * Signed-in state that stays current without a reload.
 *
 * The header sign-out (AppNav) clears the stored session id in
 * this same tab and does not reload, and the `storage` event
 * does not fire in the tab that made the change — so listening
 * for `storage` alone leaves this surface saying "Signed in"
 * after sign-out until a reload. Re-check instead on:
 * `storage` (sign-in/out in another tab), window focus,
 * becoming visible again, pathname change (footer, via
 * recheckKey), and — the same-tab case — a 1s interval that
 * only reads the stored session id from localStorage and
 * re-checks over the network only when that id actually
 * changed. The API is never polled.
 *
 * Overlapping checks are sequenced: each check takes a token
 * and only the latest may publish, so a slow pre-sign-out
 * check resolving late cannot overwrite the signed-out result.
 *
 * This block is duplicated in AppShell.tsx and SettingsView.tsx,
 * the two surfaces that show sign-in state. The tests extract
 * createSignedInWatcher from both files, assert the copies are
 * identical, and run it against fake events, timers and fetch.
 */
type SignedInWatcherDeps = {
  getSessionId: () => string | null;
  fetchMe: (
    sessionId: string | null,
  ) => Promise<{ authenticated: boolean }>;
  sessionKey: string;
  onChange: (signedIn: boolean) => void;
  isVisible: () => boolean;
  on: (
    type: string,
    handler: (event: { key?: string | null }) => void,
  ) => () => void;
  setIntervalFn: (fn: () => void, ms: number) => number;
  clearIntervalFn: (id: number) => void;
};

function createSignedInWatcher(deps: SignedInWatcherDeps) {
  const {
    getSessionId,
    fetchMe,
    sessionKey,
    onChange,
    isVisible,
    on,
    setIntervalFn,
    clearIntervalFn,
  } = deps;
  let seq = 0;
  let stopped = false;
  let lastSessionId: string | null | undefined;
  const unsubscribes: Array<() => void> = [];
  const timers: number[] = [];

  async function check() {
    const mySeq = ++seq;
    const sessionId = getSessionId();
    lastSessionId = sessionId;
    try {
      const me = await fetchMe(sessionId);
      if (!stopped && mySeq === seq) onChange(me.authenticated === true);
    } catch {
      if (!stopped && mySeq === seq) onChange(false);
    }
  }

  function checkIfSessionChanged() {
    if (getSessionId() !== lastSessionId) void check();
  }

  function start() {
    lastSessionId = getSessionId();
    unsubscribes.push(
      on("storage", (event) => {
        if (!event || event.key == null || event.key === sessionKey) {
          void check();
        }
      }),
    );
    unsubscribes.push(on("focus", () => void check()));
    unsubscribes.push(
      on("visibilitychange", () => {
        if (isVisible()) void check();
      }),
    );
    timers.push(setIntervalFn(checkIfSessionChanged, 1000));
  }

  function stop() {
    stopped = true;
    seq += 1;
    for (const unsubscribe of unsubscribes) unsubscribe();
    for (const timer of timers) clearIntervalFn(timer);
  }

  return { check, start, stop };
}

function useSignedIn(recheckKey?: string | null): boolean {
  const [signedIn, setSignedIn] = useState(false);
  const watcherRef = useRef<ReturnType<typeof createSignedInWatcher> | null>(
    null,
  );

  useEffect(() => {
    const watcher = createSignedInWatcher({
      getSessionId: getAuthSessionId,
      fetchMe: fetchAuthMe,
      sessionKey: AUTH_SESSION_KEY,
      onChange: setSignedIn,
      isVisible: () => document.visibilityState === "visible",
      on: (type, handler) => {
        const target = type === "visibilitychange" ? document : window;
        target.addEventListener(type, handler as EventListener);
        return () =>
          target.removeEventListener(type, handler as EventListener);
      },
      setIntervalFn: (fn, ms) => window.setInterval(fn, ms),
      clearIntervalFn: (id) => window.clearInterval(id),
    });
    watcherRef.current = watcher;
    watcher.start();
    return () => {
      watcher.stop();
      watcherRef.current = null;
    };
  }, []);

  // Initial check on mount, then again whenever recheckKey
  // changes (footer: pathname, so navigation re-checks even if
  // the interval has not ticked yet).
  useEffect(() => {
    void watcherRef.current?.check();
  }, [recheckKey]);

  return signedIn;
}

export function SettingsView() {
  const [counts, setCounts] = useState({ sessions: 0, total: 0 });
  const [cleared, setCleared] = useState(false);
  const [displayName, setDisplayName] = useState("");
  const [nameSaved, setNameSaved] = useState(false);
  // Kept current across same-tab and other-tab sign-out by
  // useSignedIn (see above) — not a mount-only check.
  const signedIn = useSignedIn();

  useEffect(() => {
    async function run() {
      await Promise.resolve();
      setCounts(countLocalKeys());
      setDisplayName(readDisplayName());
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
            key === WALKTHROUGH_SEEN_KEY ||
            key === ONBOARDING_DONE_KEY ||
            key === DISPLAY_NAME_KEY)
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
      <section aria-label="How Tailproof explains things">
        <AudienceLead surface="settings" />
        <AudienceModeToggle showHint className="mt-4" />
        <p className="mt-3 text-sm leading-relaxed text-fg-muted">
          This choice applies everywhere on the web — home,
          investigations, monitoring, history and the assistant —
          and is remembered on this device. Telegram cannot read
          it, so Telegram has its own choice: send{" "}
          <span className="font-mono text-xs">/mode beginner</span> or{" "}
          <span className="font-mono text-xs">/mode professional</span>{" "}
          there. Clearing local data below does not remove this
          choice.
        </p>
      </section>
      <section aria-label="Welcome and name">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Welcome &amp; name
        </h2>
        <p className="mt-3 text-sm leading-relaxed text-fg-muted">
          The welcome tour runs on your first visit only. Replay it
          any time — it goes back to the home page, where the tour
          points at the real controls. Your name is optional, kept
          only in this browser, and used only to greet you.
        </p>
        <form
          className="mt-3 flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            setDisplayName(saveDisplayName(displayName));
            window.dispatchEvent(new Event("tailproof:display-name"));
            setNameSaved(true);
          }}
        >
          <div>
            <label
              htmlFor="settings-display-name"
              className="block text-sm font-semibold text-fg"
            >
              What Tailproof calls you (optional)
            </label>
            <input
              id="settings-display-name"
              type="text"
              value={displayName}
              maxLength={40}
              autoComplete="given-name"
              placeholder="e.g. Ada"
              onChange={(event) => {
                setDisplayName(event.target.value);
                setNameSaved(false);
              }}
              className="mt-1.5 min-h-12 w-64 max-w-full rounded-[var(--radius-control)] border border-line-strong bg-ground px-3 py-2 text-base text-fg outline-none focus:border-accent"
            />
          </div>
          <Button type="submit" variant="outline">
            Save name
          </Button>
          <Suspense fallback={null}>
            <ReplayOnboardingButton className="inline-flex min-h-11 items-center justify-center rounded-[var(--radius-control)] border border-line-strong px-4 py-2 text-sm font-medium text-fg transition-[border-color,color,transform] duration-[160ms] ease-out-strong hover:border-accent hover:text-accent active:scale-[0.97] motion-reduce:active:scale-100" />
          </Suspense>
        </form>
        {nameSaved && (
          <p className="mt-2 text-sm text-fg-muted">
            {displayName
              ? `Saved. Tailproof will greet you as ${displayName}.`
              : "Name removed."}
          </p>
        )}
      </section>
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
            : `${counts.total} item${counts.total === 1 ? "" : "s"} stored in this browser (assistant sessions and transcripts, walkthrough and welcome seen-state, your optional name).`}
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
