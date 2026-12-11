"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AppNav } from "@/components/AppNav";
import { TourMount } from "@/components/TourMount";
import { OnboardingMount } from "@/components/Onboarding";
import { FeatureWalkthroughProvider } from "@/components/Walkthrough";
import { fetchAuthMe } from "@/lib/auth";
import {
  AudienceModeBar,
  AudienceModeProvider,
  useAudienceMode,
} from "@/components/AudienceMode";
import { audienceCopy } from "@/lib/plainLanguage";
import { AUTH_SESSION_KEY, getAuthSessionId } from "@/lib/persistence";

/**
 * Site shell — spec §5.1 AppNav is the header (sticky 64px, desktop
 * links, Radix Dialog drawer < 768px, Continue CTA, Sign in).
 *
 * REMOVED in the spec refactor (recorded):
 * - SiteHeader / SiteHeaderFallback — replaced by <AppNav />.
 * - MoreMenu (header "More" dropdown) — the spec's AppNav has no
 *   "More" dropdown in the header. The secondary pages
 *   (Tasks / Monitoring / Evidence / Settings) remain reachable via
 *   the footer "More:" row below, which is kept.
 * - ContinueLink (deep link to the stored investigation) —
 *   replaced by AppNav's static Continue CTA to /#investigate.
 *   Investigation persistence itself (lib/persistence.ts) is
 *   unaffected — an open investigation still survives reload.
 * - AuthStatus — moved into AppNav.tsx, restyled with the spec's
 *   Button (same /api/auth/me logic).
 * - MobileNav / MobileNavFallback (mobile bottom nav) — replaced
 *   by the AppNav drawer per spec §6.2.
 *
 * KEPT: the footer (brand + principle, grouped directory of real
 * routes, More group, honesty line), TourMount (inside
 * Suspense), FeatureWalkthroughProvider, and the Suspense
 * boundaries. The footer is hidden on /investigations/* (R-08):
 * investigation pages carry their own status bar, and the global
 * footer would stack a second footer ~40px below it.
 *
 * The header and footer read the URL, so they live behind Suspense
 * boundaries. TourMount also reads the pathname, so it renders
 * inside a Suspense boundary too; it is mounted once, here.
 *
 * FeatureWalkthroughProvider (Walkthrough.tsx) wraps the shell so
 * contextual feature walkthroughs — e.g. the first-switch
 * Evidence-mode card — can trigger from any page. It renders
 * nothing itself; the cards render in context next to their
 * feature, once per feature, dismissible, never blocking.
 */

/** Secondary pages: real routes that ship in the build, reached
 *  from the footer's "More" group — not from the primary nav. */
const MORE_ITEMS = [
  { href: "/tasks", label: "Agent tasks" },
  { href: "/monitoring", label: "Monitoring" },
  { href: "/evidence", label: "Evidence search" },
  { href: "/settings", label: "Settings" },
] as const;

/** Primary product pages: real routes that ship in the build. */
const PRODUCT_ITEMS = [
  { href: "/", label: "Overview" },
  { href: "/investigations", label: "Investigations" },
  { href: "/history", label: "History" },
  { href: "/compare", label: "Compare" },
] as const;

const FOOTER_LINK_CLASS =
  "text-sm text-muted transition-[color] duration-[200ms] ease-out-strong hover:text-ink";

function FooterLinkGroup({
  heading,
  items,
  ariaLabel,
}: {
  heading: string;
  items: readonly { href: string; label: string }[];
  ariaLabel?: string;
}) {
  return (
    <nav aria-label={ariaLabel ?? heading}>
      <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint">
        {heading}
      </p>
      <ul className="mt-3 space-y-2">
        {items.map((item) => (
          <li key={item.href}>
            <Link href={item.href} className={FOOTER_LINK_CLASS}>
              {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** The footer itself: brand + product principle, a grouped
 *  directory of real routes only, the honesty line, and the
 *  CoinGecko attribution badge. No invented links, no claimed
 *  capability Tailproof does not have. */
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

function FooterContent({ pathname }: { pathname: string }) {
  // Footer sign-in state matches the header (AppNav AuthStatus):
  // a signed-in browser must not be told to "Sign in" here. Same
  // check — stored session id confirmed via /api/auth/me; any
  // failure degrades to the Sign in link. useSignedIn keeps it
  // current across same-tab sign-out (see above); pathname
  // changes re-check too.
  const signedIn = useSignedIn(pathname);
  const { mode } = useAudienceMode();
  const footerCopy = audienceCopy("footer", mode);
  return (
    <footer className="border-t border-border">
      <div className="mx-auto w-full max-w-[1180px] px-5 py-10 sm:px-10">
        <div className="flex flex-col gap-8 md:flex-row md:justify-between">
          <div className="max-w-[34em]">
            <p className="text-sm font-bold uppercase tracking-[0.08em] text-ink">
              Tailproof<span className="text-accent">.</span>
            </p>
            <p className="mt-3 text-sm leading-[1.6] text-muted">
              {footerCopy.lead}
            </p>
            <p className="mt-2 text-sm leading-[1.6] text-muted">
              {mode === "beginner"
                ? "No score. No safe or scam tag. What we cannot see is shown as a blind spot, never hidden."
                : "No trade execution. No universal safety score. No Signal A claim."}
            </p>
          </div>
          <div className="flex gap-12 sm:gap-16">
            <FooterLinkGroup heading="Product" items={PRODUCT_ITEMS} />
            <FooterLinkGroup
              heading="More"
              items={MORE_ITEMS}
              ariaLabel="More pages"
            />
          </div>
        </div>
        <div className="mt-8 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-border pt-5">
          <p className="text-xs leading-relaxed text-faint">
            No trade execution. No universal safety score. No Signal A
            claim.
          </p>
          <p className="flex items-center gap-4 text-xs text-faint">
            {/* CoinGecko attribution (founder decision 3,
                FD-2026-12-04-05): the literal "Powered by
                CoinGecko" badge with a link, wherever
                CoinGecko-derived market data is presented. An
                external attribution link, not a route (DESIGN
                rule 6) and not a capability claim (rule 7). */}
            <a
              href="https://www.coingecko.com"
              target="_blank"
              rel="noreferrer"
              className="text-xs text-muted transition-[color] duration-[200ms] ease-out-strong hover:text-ink"
            >
              Powered by CoinGecko
            </a>
            {signedIn ? (
              <span className="text-xs text-muted">Signed in</span>
            ) : (
              <Link
                href="/signin"
                className="text-xs text-muted transition-[color] duration-[200ms] ease-out-strong hover:text-ink"
              >
                Sign in
              </Link>
            )}
            <span>Rules 2026-12-03.3</span>
          </p>
        </div>
      </div>
    </footer>
  );
}

/** Pre-hydration header fallback: brand + Sign in link only; the
 *  nav, drawer, and auth state need JS and appear after hydration. */
function AppNavFallback() {
  return (
    <header className="sticky top-0 z-30 border-b border-border bg-ground">
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <span className="font-sans text-base font-bold tracking-[0.08em] text-ink uppercase">
          TAILPROOF<span className="text-accent">.</span>
        </span>
        <Link href="/signin" className="text-sm font-medium text-muted">
          Sign in
        </Link>
      </div>
    </header>
  );
}

/** Quiet footer, one shared FooterContent for the live footer and
 *  the pre-hydration fallback (previously two duplicated copies
 *  that could drift). R-08: investigation pages carry their own
 *  status bar (ENGINE / DURATION / INV) — the global footer would
 *  stack a second footer ~40px below it, so it is hidden on
 *  /investigations/*. This reads the pathname, so it renders behind
 *  a Suspense boundary. The pathname is null until the route is
 *  known (SSR / pre-hydration), and on investigation pages the
 *  footer must never appear — not even in the loading skeleton
 *  before the investigation data arrives — so a null pathname
 *  renders nothing: the footer appears after hydration on pages
 *  that have one, and never flashes on investigation pages. */
function ShellFooter() {
  const pathname = usePathname();
  if (!pathname || pathname.startsWith("/investigations/")) return null;
  return <FooterContent pathname={pathname} />;
}

/** Pre-hydration footer fallback: nothing. The fallback renders
 *  before hydration, when the pathname is not yet known, so
 *  rendering the footer here would flash it on investigation pages
 *  (R-08) during the loading skeleton and then remove it once the
 *  live footer mounts. On other pages the footer simply appears
 *  once hydrated instead. */
function ShellFooterFallback() {
  return null;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <AudienceModeProvider>
    <FeatureWalkthroughProvider>
      {/* Shell ground is the spec page ground (#FFFFFF). The old
          `bg-surface` here rendered white under the old tokens;
          under the spec `bg-surface` is #F8F8F7, so the wrapper
          now uses `bg-ground` to keep the page ground white. */}
      <div className="flex min-h-dvh flex-col bg-ground text-fg">
        <Suspense fallback={<AppNavFallback />}>
          <AppNav />
        </Suspense>

        {/* Product-wide Beginner/Professional (founder, 11 Dec
            2026): the toggle sits above the content it changes on
            every route — home, investigation, monitoring, settings,
            history, assistant — obvious on phone and desktop. */}
        <AudienceModeBar />

        {/* Content — the prototype's 1180px measure, 40px gutters on
            desktop, 20px on mobile. */}
        <main className="mx-auto w-full max-w-[1180px] flex-1 px-5 pb-28 pt-5 sm:px-10 lg:pb-16 lg:pt-6">
          {children}
        </main>

        <Suspense fallback={<ShellFooterFallback />}>
          <ShellFooter />
        </Suspense>

        {/* Guided tours (home spotlight tour + feature tours). Mounted
            once, here; it reads the pathname, so it sits inside a
            Suspense boundary like the other pathname readers. */}
        <Suspense fallback={null}>
          <TourMount />
        </Suspense>
        {/* First-open onboarding: typing intro, optional name,
            Beginner/Professional choice, guided tour. Inside the
            audience provider so the choice sets the product-wide
            mode; first visit only, replay from Settings/help. */}
        <Suspense fallback={null}>
          <OnboardingMount />
        </Suspense>
      </div>
    </FeatureWalkthroughProvider>
    </AudienceModeProvider>
  );
}
