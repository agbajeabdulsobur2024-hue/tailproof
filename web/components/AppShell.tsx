"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

/**
 * Clean site header (approved research-led redesign, PROPOSAL.md /
 * home-desktop.html + workspace-desktop.html): wordmark "TAILPROOF."
 * + the spec's frontend nav (Product & Technical Implementation
 * Specification §3.1): Overview / Investigate / Investigations /
 * Monitoring / Comparisons / Evidence / Settings. This replaces the
 * earlier three-item nav (Investigate / Recent / About, founder
 * decision FE-2026-12-04-11): the founder's 5 Dec 2026 reframe —
 * "the frontend does not reflect our backend" — makes the spec nav
 * the picture, so every backend capability has a named place in the
 * header. /history keeps its URL; its nav label is "Investigations".
 * No command line, no function codes, no clock, no investigation-id
 * chip. The header is static (prototype), not sticky; the D-33
 * obsidian ground + amber accent come from the body's layered
 * background (globals.css) and the design tokens — the shell root is
 * transparent so that background shows through.
 *
 * The nav wraps below the wordmark on narrow viewports (flex-wrap
 * on the container and on the nav itself) — no horizontal scroll,
 * no clipping. Active state follows the pathname + hash: Investigate
 * is active on /#investigate, Overview on / (including #recent and
 * #about, which are sections of the Overview), Investigations on
 * /history and on /investigations/*, Monitoring on /monitoring,
 * Comparisons on /compare, Evidence on /evidence, Settings on
 * /settings. /tasks/* has no nav item (reached from the Overview
 * and from assistant replies) and shows none active. The header
 * reads the URL, so it lives behind a Suspense boundary (same
 * pattern as the footer and the mobile nav).
 */

const NAV_ITEMS = [
  { href: "/", label: "Overview", key: "overview" },
  { href: "/#investigate", label: "Investigate", key: "investigate" },
  { href: "/history", label: "Investigations", key: "investigations" },
  { href: "/monitoring", label: "Monitoring", key: "monitoring" },
  { href: "/compare", label: "Comparisons", key: "comparisons" },
  { href: "/evidence", label: "Evidence", key: "evidence" },
  { href: "/settings", label: "Settings", key: "settings" },
] as const;

type NavKey = (typeof NAV_ITEMS)[number]["key"];

function activeNav(pathname: string | null, hash: string): NavKey | null {
  if (hash === "#investigate") return "investigate";
  if (pathname === "/history" || pathname?.startsWith("/investigations/"))
    return "investigations";
  if (pathname === "/monitoring") return "monitoring";
  if (pathname === "/compare") return "comparisons";
  if (pathname === "/evidence") return "evidence";
  if (pathname === "/settings") return "settings";
  if (pathname === "/") return "overview";
  return null;
}

function SiteHeader() {
  const pathname = usePathname();
  const [hash, setHash] = useState("");

  useEffect(() => {
    const sync = () => setHash(window.location.hash);
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);

  const active = activeNav(pathname, hash);

  return (
    <header className="border-b border-line">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap items-baseline gap-x-7 gap-y-2 px-5 py-[22px] sm:px-10">
        <Link
          href="/"
          className="text-[19px] font-bold tracking-[0.22em] text-fg"
          aria-label="Tailproof — home"
        >
          TAILPROOF<span className="text-accent">.</span>
        </Link>
        <nav
          className="ml-auto flex flex-wrap gap-x-5 gap-y-1.5 text-sm sm:gap-x-[26px] max-sm:ml-0 max-sm:w-full"
          aria-label="Primary"
        >
          {NAV_ITEMS.map((item) => {
            const isActive = active === item.key;
            return (
              <Link
                key={item.key}
                href={item.href}
                aria-current={isActive ? "page" : undefined}
                className={
                  isActive
                    ? "border-b border-accent pb-0.5 text-fg"
                    : "text-fg-muted hover:text-fg"
                }
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}

function SiteHeaderFallback() {
  return (
    <header className="border-b border-line">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap items-baseline gap-x-7 gap-y-2 px-5 py-[22px] sm:px-10">
        <span className="text-[19px] font-bold tracking-[0.22em] text-fg">
          TAILPROOF<span className="text-accent">.</span>
        </span>
        <nav
          className="ml-auto flex flex-wrap gap-x-5 gap-y-1.5 text-sm sm:gap-x-[26px] max-sm:ml-0 max-sm:w-full"
          aria-label="Primary"
        >
          {NAV_ITEMS.map((item) => (
            <Link key={item.key} href={item.href} className="text-fg-muted">
              {item.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}

/** Quiet footer (prototype footer copy). No health, usage, or
 *  version. R-08: investigation pages carry their own status bar
 *  (ENGINE / DURATION / INV) — the global footer would stack a
 *  second footer ~40px below it, so it is hidden on
 *  /investigations/*. This reads the pathname, so it renders behind
 *  a Suspense boundary (the fallback shows the footer; it swaps out
 *  after hydration on investigation pages). */
function ShellFooter() {
  const pathname = usePathname();
  if (pathname?.startsWith("/investigations/")) return null;
  return (
    <footer>
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap justify-between gap-x-6 gap-y-1 px-5 py-8 text-[13px] text-fg-faint sm:px-10">
        <span>
          Tailproof — evidence-led token investigation. No trade
          execution. No universal safety score. No Signal A claim.
        </span>
        <span>Rules 2026-12-03.3</span>
      </div>
    </footer>
  );
}

function ShellFooterFallback() {
  return (
    <footer>
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap justify-between gap-x-6 gap-y-1 px-5 py-8 text-[13px] text-fg-faint sm:px-10">
        <span>
          Tailproof — evidence-led token investigation. No trade
          execution. No universal safety score. No Signal A claim.
        </span>
        <span>Rules 2026-12-03.3</span>
      </div>
    </footer>
  );
}

/** Mobile bottom nav — the four primary destinations. The
 *  investigation-page phone switcher (Report / Pools / Ask) belongs
 *  to workstream C, not this nav. Comparisons, Evidence and Settings
 *  are reachable from the header nav, which wraps on mobile. R-07:
 *  the active item wears amber + aria-current. Reads pathname +
 *  hash, so it renders behind a Suspense boundary like the footer.
 *
 *  360px fix (handover known defect): the links are flex-1, and a
 *  flex item's min-width:auto floor is its mono label's min-content
 *  width — on a narrow viewport (or a wider fallback mono, or scaled
 *  text) the row's floor exceeded the viewport and the nav painted
 *  past 360px. Links now carry min-w-0 so the row can never exceed
 *  the nav box, the nav clips any bleed at its own edges
 *  (overflow-hidden), and labels shrink slightly below 400px so
 *  "INVESTIGATIONS" keeps margin inside its share. */
function MobileNav() {
  const pathname = usePathname();
  const [hash, setHash] = useState("");
  useEffect(() => {
    const sync = () => setHash(window.location.hash);
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const mobileActive =
    pathname === "/monitoring"
      ? "Monitoring"
      : pathname === "/history" || pathname?.startsWith("/investigations/")
        ? "Investigations"
        : pathname === "/"
          ? hash === "#investigate"
            ? "Investigate"
            : "Overview"
          : null;
  return (
    <nav
      className="fixed inset-x-0 bottom-0 z-40 flex w-full items-stretch justify-around overflow-hidden border-t border-line bg-surface-2 pb-[env(safe-area-inset-bottom)] md:hidden"
      aria-label="Primary mobile"
    >
      {[
        { href: "/", label: "Overview" },
        { href: "/#investigate", label: "Investigate" },
        { href: "/history", label: "Investigations" },
        { href: "/monitoring", label: "Monitoring" },
      ].map(({ href, label }) => {
        const active = mobileActive === label;
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={
              active
                ? "flex min-h-14 min-w-0 flex-1 items-center justify-center border-t-2 border-accent font-mono text-xs uppercase tracking-[0.08em] text-accent max-[400px]:text-[11px] max-[400px]:tracking-[0.02em]"
                : "flex min-h-14 min-w-0 flex-1 items-center justify-center border-t-2 border-transparent font-mono text-xs uppercase tracking-[0.08em] text-fg-muted hover:text-fg max-[400px]:text-[11px] max-[400px]:tracking-[0.02em]"
            }
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

function MobileNavFallback() {
  return (
    <nav
      className="fixed inset-x-0 bottom-0 z-40 flex w-full items-stretch justify-around overflow-hidden border-t border-line bg-surface-2 pb-[env(safe-area-inset-bottom)] md:hidden"
      aria-label="Primary mobile"
    >
      {[
        { href: "/", label: "Overview" },
        { href: "/#investigate", label: "Investigate" },
        { href: "/history", label: "Investigations" },
        { href: "/monitoring", label: "Monitoring" },
      ].map(({ href, label }) => (
        <Link
          key={href}
          href={href}
          className="flex min-h-14 min-w-0 flex-1 items-center justify-center border-t-2 border-transparent font-mono text-xs uppercase tracking-[0.08em] text-fg-muted hover:text-fg max-[400px]:text-[11px] max-[400px]:tracking-[0.02em]"
        >
          {label}
        </Link>
      ))}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col text-fg">
      {/* Clean header — wordmark + nav, no command line. The shell
          root is transparent so the body's layered background
          (globals.css: amber lighting, 56px grid, film grain)
          shows through, as in the prototype. */}
      <Suspense fallback={<SiteHeaderFallback />}>
        <SiteHeader />
      </Suspense>

      {/* Content — the prototype's 1180px measure, 40px gutters on
          desktop, 20px on mobile. */}
      <main className="mx-auto w-full max-w-[1180px] flex-1 px-5 pb-28 pt-5 sm:px-10 lg:pb-16 lg:pt-6">
        {children}
      </main>

      <Suspense fallback={<ShellFooterFallback />}>
        <ShellFooter />
      </Suspense>

      <Suspense fallback={<MobileNavFallback />}>
        <MobileNav />
      </Suspense>
    </div>
  );
}
