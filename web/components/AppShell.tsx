"use client";

import { Suspense } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AppNav } from "@/components/AppNav";
import { TourMount } from "@/components/TourMount";
import { FeatureWalkthroughProvider } from "@/components/Walkthrough";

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
 * KEPT: the footer (with the More row), TourMount (inside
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
 *  from the footer's "More:" row — not from the primary nav. */
const MORE_ITEMS = [
  { href: "/tasks", label: "Agent tasks" },
  { href: "/monitoring", label: "Monitoring" },
  { href: "/evidence", label: "Evidence search" },
  { href: "/settings", label: "Settings" },
] as const;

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

/** Quiet footer. No health, usage, or version. R-08: investigation
 *  pages carry their own status bar (ENGINE / DURATION / INV) — the
 *  global footer would stack a second footer ~40px below it, so it
 *  is hidden on /investigations/*. This reads the pathname, so it
 *  renders behind a Suspense boundary (the fallback shows the
 *  footer; it swaps out after hydration on investigation pages). */
function ShellFooter() {
  const pathname = usePathname();
  if (pathname?.startsWith("/investigations/")) return null;
  return (
    <footer className="border-t border-line">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap justify-between gap-x-6 gap-y-1 px-5 pb-2 pt-8 text-[13px] text-fg-faint sm:px-10">
        <span>
          Tailproof — evidence-led token investigation. No trade
          execution. No universal safety score. No Signal A claim.
        </span>
        <span>Rules 2026-12-03.3</span>
      </div>
      <nav
        aria-label="More pages"
        className="mx-auto flex w-full max-w-[1180px] flex-wrap items-center gap-x-4 gap-y-1 px-5 pb-8 text-[13px] text-fg-faint sm:px-10"
      >
        <span>More:</span>
        {MORE_ITEMS.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className="hover:text-fg"
          >
            {item.label}
          </Link>
        ))}
      </nav>
    </footer>
  );
}

function ShellFooterFallback() {
  return (
    <footer className="border-t border-line">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap justify-between gap-x-6 gap-y-1 px-5 pb-2 pt-8 text-[13px] text-fg-faint sm:px-10">
        <span>
          Tailproof — evidence-led token investigation. No trade
          execution. No universal safety score. No Signal A claim.
        </span>
        <span>Rules 2026-12-03.3</span>
      </div>
      <nav
        aria-label="More pages"
        className="mx-auto flex w-full max-w-[1180px] flex-wrap items-center gap-x-4 gap-y-1 px-5 pb-8 text-[13px] text-fg-faint sm:px-10"
      >
        <span>More:</span>
        {MORE_ITEMS.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className="hover:text-fg"
          >
            {item.label}
          </Link>
        ))}
      </nav>
    </footer>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <FeatureWalkthroughProvider>
      {/* Shell ground is the spec page ground (#FFFFFF). The old
          `bg-surface` here rendered white under the old tokens;
          under the spec `bg-surface` is #F8F8F7, so the wrapper
          now uses `bg-ground` to keep the page ground white. */}
      <div className="flex min-h-dvh flex-col bg-ground text-fg">
        <Suspense fallback={<AppNavFallback />}>
          <AppNav />
        </Suspense>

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
      </div>
    </FeatureWalkthroughProvider>
  );
}
