"use client";

import { Suspense, useEffect, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { TourMount } from "@/components/TourMount";
import { FeatureWalkthroughProvider } from "@/components/Walkthrough";
import {
  clearAuthSessionId,
  getAuthSessionId,
  getCurrentInvestigationId,
} from "@/lib/persistence";

/**
 * Site shell — proper light theme (founder direction, 6 Dec 2026).
 * Five primary pages: Overview / Investigate / Assistant /
 * Investigations / Comparisons. The investigation persists across
 * navigation and reload (localStorage, lib/persistence.ts), and the
 * header shows a "Continue" link to it whenever one is stored.
 *
 * Navigation is self-explanatory: the header is sticky and white,
 * the active page is always visible (blue text + blue underline on
 * desktop, blue text + blue top border on mobile), and every page
 * carries a clear header of its own. Active state follows the
 * pathname + hash: Investigate is active on /#investigate, Overview
 * on / (including #recent and #about, which are sections of the
 * Overview), Assistant on /assistant, Investigations on /history
 * and on /investigations/*, Comparisons on /compare.
 *
 * The four secondary pages — Agent tasks (/tasks), Monitoring
 * (/monitoring), Evidence search (/evidence), Settings (/settings)
 * — DO exist as pages and ship in the build. They have no primary
 * nav item; they are reached from the header "More" dropdown and
 * from the footer's "More:" row, both in this file. /tasks is
 * additionally reached from assistant replies and from monitoring
 * events (not from the Overview). When the current route is one of
 * the four, the "More" button wears the active state and no
 * primary item does.
 *
 * Sign-in: the header shows a "Sign in" link to /signin, or
 * "Signed in" (plain text — the backend returns only a tenant
 * id, never a name or email) with a sign-out action when
 * /api/auth/me confirms the stored session. The auth check
 * degrades silently to the "Sign in" link when the endpoint is
 * unavailable.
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

const NAV_ITEMS = [
  { href: "/", label: "Overview", key: "overview", mobile: "Home" },
  {
    href: "/#investigate",
    label: "Investigate",
    key: "investigate",
    mobile: "Investigate",
  },
  { href: "/assistant", label: "Assistant", key: "assistant", mobile: "Assistant" },
  {
    href: "/history",
    label: "Investigations",
    key: "investigations",
    mobile: "History",
  },
  { href: "/compare", label: "Comparisons", key: "comparisons", mobile: "Compare" },
] as const;

type NavKey = (typeof NAV_ITEMS)[number]["key"];

function activeNav(pathname: string | null, hash: string): NavKey | null {
  if (hash === "#investigate") return "investigate";
  if (pathname === "/assistant") return "assistant";
  if (pathname === "/history" || pathname?.startsWith("/investigations/"))
    return "investigations";
  if (pathname === "/compare") return "comparisons";
  if (pathname === "/") return "overview";
  return null;
}

/** Secondary pages: real routes that ship in the build, reached
 *  from the header "More" dropdown and the footer "More:" row —
 *  not from the primary nav, and not from the mobile bottom nav
 *  (five items only, for the 360px guard). */
const MORE_ITEMS = [
  { href: "/tasks", label: "Agent tasks" },
  { href: "/monitoring", label: "Monitoring" },
  { href: "/evidence", label: "Evidence search" },
  { href: "/settings", label: "Settings" },
] as const;

function isMoreRoute(pathname: string | null): boolean {
  if (!pathname) return false;
  return MORE_ITEMS.some(
    (item) =>
      pathname === item.href || pathname.startsWith(`${item.href}/`),
  );
}

/** Accessible "More" dropdown for the secondary pages. Button +
 *  menu roles, closes on Escape and outside click, keyboard
 *  navigable (ArrowDown/ArrowUp to open and move, Home/End,
 *  Escape returns focus to the button). Closes on navigation.
 *  Wears the active (accent) state when the current route is one
 *  of the four secondary pages. */
function MoreMenu() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLAnchorElement | null)[]>([]);

  const isActive = isMoreRoute(pathname);

  // Close on navigation: the render-phase state adjustment
  // (React's "adjusting state when a prop changes" pattern) —
  // a setState call inside an effect for this is a lint error
  // (react-hooks/set-state-in-effect).
  const [prevPathname, setPrevPathname] = useState(pathname);
  if (prevPathname !== pathname) {
    setPrevPathname(pathname);
    setOpen(false);
  }

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [open ]);

  const focusItem = (index: number) => {
    const count = MORE_ITEMS.length;
    const next = ((index % count) + count) % count;
    itemRefs.current[next]?.focus();
  };

  const closeAndFocusButton = () => {
    setOpen(false);
    buttonRef.current?.focus();
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls="more-menu"
        onClick={() => setOpen((prev) => !prev)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setOpen(true);
            // Focus after the menu renders.
            window.setTimeout(() => focusItem(0), 0);
          } else if (event.key === "ArrowUp") {
            event.preventDefault();
            setOpen(true);
            window.setTimeout(() => focusItem(MORE_ITEMS.length - 1), 0);
          } else if (event.key === "Escape" && open) {
            event.preventDefault();
            closeAndFocusButton();
          }
        }}
        className={
          isActive
            ? "border-b-2 border-accent pb-0.5 font-semibold text-accent"
            : "pb-0.5 text-fg-muted hover:text-fg"
        }
      >
        More {open ? "▴" : "▾"}
      </button>
      {open && (
        <ul
          id="more-menu"
          role="menu"
          aria-label="More pages"
          className="absolute right-0 top-full z-50 mt-2 min-w-44 rounded-lg border border-line-strong bg-surface py-1 shadow-lg"
        >
          {MORE_ITEMS.map((item, index) => {
            const itemActive =
              pathname === item.href ||
              pathname?.startsWith(`${item.href}/`);
            return (
              <li key={item.href} role="none">
                <Link
                  ref={(el) => {
                    itemRefs.current[index] = el;
                  }}
                  href={item.href}
                  role="menuitem"
                  aria-current={itemActive ? "page" : undefined}
                  onClick={() => setOpen(false)}
                  onKeyDown={(event) => {
                    if (event.key === "ArrowDown") {
                      event.preventDefault();
                      focusItem(index + 1);
                    } else if (event.key === "ArrowUp") {
                      event.preventDefault();
                      focusItem(index - 1);
                    } else if (event.key === "Home") {
                      event.preventDefault();
                      focusItem(0);
                    } else if (event.key === "End") {
                      event.preventDefault();
                      focusItem(MORE_ITEMS.length - 1);
                    } else if (event.key === "Escape") {
                      event.preventDefault();
                      closeAndFocusButton();
                    } else if (event.key === "Tab") {
                      setOpen(false);
                    }
                  }}
                  className={
                    itemActive
                      ? "block px-4 py-2 text-sm font-semibold text-accent hover:bg-surface-muted"
                      : "block px-4 py-2 text-sm text-fg-muted hover:bg-surface-muted hover:text-fg"
                  }
                >
                  {item.label}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/** Sign-in entry. Before hydration (and whenever no session is
 *  stored) this renders the "Sign in" link. With a stored session
 *  id it asks /api/auth/me whether that session is authenticated:
 *  authenticated → plain "Signed in" text (no name or email —
 *  the backend returns only a tenant id) plus a sign-out button
 *  that POSTs /api/auth/logout with the stored session id and
 *  clears it. Any failure of the check (404/500 while the
 *  rewrite is still being added, network error, bad payload)
 *  degrades silently to the "Sign in" link — never a raw error. */
function AuthStatus() {
  const [signedIn, setSignedIn] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      const sessionId = getAuthSessionId();
      if (!sessionId) {
        if (!cancelled) setSignedIn(false);
        return;
      }
      try {
        const res = await fetch(
          `/api/auth/me?session_id=${encodeURIComponent(sessionId)}`,
        );
        if (!res.ok) {
          if (!cancelled) setSignedIn(false);
          return;
        }
        const body: unknown = await res.json();
        const data =
          (body as { data?: { authenticated?: unknown } } | null)?.data ??
          body;
        const authenticated = (data as { authenticated?: unknown })
          ?.authenticated;
        if (!cancelled) setSignedIn(authenticated === true);
      } catch {
        if (!cancelled) setSignedIn(false);
      }
    };
    check();
    // Re-check when another tab signs in or out.
    window.addEventListener("storage", check);
    return () => {
      cancelled = true;
      window.removeEventListener("storage", check);
    };
  }, []);

  const signOut = async () => {
    const sessionId = getAuthSessionId();
    try {
      if (sessionId) {
        await fetch("/api/auth/logout", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId }),
        });
      }
    } catch {
      /* Logout is best-effort here — the local session is cleared
         below either way, so the header never claims a session
         that is gone. */
    } finally {
      clearAuthSessionId();
      setSignedIn(false);
    }
  };

  if (!signedIn) {
    return (
      <Link href="/signin" className="pb-0.5 text-fg-muted hover:text-fg">
        Sign in
      </Link>
    );
  }
  return (
    <span className="flex items-center gap-x-3 pb-0.5">
      <span className="text-fg-muted">Signed in</span>
      <button
        type="button"
        onClick={signOut}
        className="text-fg-muted underline hover:text-fg"
      >
        Sign out
      </button>
    </span>
  );
}

/** "Continue" link to the stored current investigation, if one
 *  exists. The stored id is an external store (localStorage), so it
 *  is read with useSyncExternalStore: server snapshot is null, the
 *  client snapshot reads localStorage (already SSR-guarded in the
 *  helper), and it re-reads on every header render — so the link
 *  appears after navigation as well as reload. Cross-tab changes
 *  arrive via the storage event. */
function subscribeToInvestigationId(onChange: () => void): () => void {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

function ContinueLink() {
  const investigationId = useSyncExternalStore(
    subscribeToInvestigationId,
    getCurrentInvestigationId,
    () => null,
  );

  if (!investigationId) return null;
  return (
    <Link
      href={`/investigations/${investigationId}`}
      className="rounded-lg bg-accent px-3 py-1.5 text-sm font-semibold text-accent-ink hover:bg-accent-bright"
    >
      Continue →
    </Link>
  );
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
    <header className="sticky top-0 z-40 border-b border-line bg-surface">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap items-center gap-x-7 gap-y-2 px-5 py-4 sm:px-10">
        <Link
          href="/"
          className="text-[19px] font-bold tracking-[0.22em] text-fg"
          aria-label="Tailproof — home"
        >
          TAILPROOF<span className="text-accent">.</span>
        </Link>
        {/* Mobile header is one row: brand + Sign in only. The
            full nav link row is not rendered below md — the bottom
            tab bar is the mobile navigation (D7, 6 Dec 2026). */}
        <nav
          className="ml-auto hidden flex-wrap items-center gap-x-5 gap-y-1.5 text-sm sm:gap-x-[26px] md:flex"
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
                    ? "border-b-2 border-accent pb-0.5 font-semibold text-accent"
                    : "pb-0.5 text-fg-muted hover:text-fg"
                }
              >
                {item.label}
              </Link>
            );
          })}
          <MoreMenu />
          <AuthStatus />
          <ContinueLink />
        </nav>
        <div className="ml-auto flex items-center text-sm md:hidden">
          <AuthStatus />
        </div>
      </div>
    </header>
  );
}

function SiteHeaderFallback() {
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-surface">
      <div className="mx-auto flex w-full max-w-[1180px] flex-wrap items-center gap-x-7 gap-y-2 px-5 py-4 sm:px-10">
        <span className="text-[19px] font-bold tracking-[0.22em] text-fg">
          TAILPROOF<span className="text-accent">.</span>
        </span>
        <nav
          className="ml-auto hidden flex-wrap items-center gap-x-5 gap-y-1.5 text-sm sm:gap-x-[26px] md:flex"
          aria-label="Primary"
        >
          {NAV_ITEMS.map((item) => (
            <Link key={item.key} href={item.href} className="pb-0.5 text-fg-muted">
              {item.label}
            </Link>
          ))}
          {/* Pre-hydration fallback: the More dropdown needs JS, so
              it appears after hydration; the Sign in link works
              without it. */}
          <Link href="/signin" className="pb-0.5 text-fg-muted">
            Sign in
          </Link>
        </nav>
        <div className="ml-auto flex items-center text-sm md:hidden">
          <Link href="/signin" className="pb-0.5 text-fg-muted">
            Sign in
          </Link>
        </div>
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

/** Mobile bottom nav — the five pages, with short labels so nothing
 *  overflows at 360px: Home, Investigate, Assistant, History,
 *  Compare. The active item wears blue + aria-current. Reads
 *  pathname + hash, so it renders behind a Suspense boundary like
 *  the footer.
 *
 *  360px guard: the links are flex-1 with min-w-0 (a flex item's
 *  min-width:auto floor is its label's min-content width — without
 *  min-w-0 the row's floor can exceed the viewport), the nav clips
 *  any bleed at its own edges (overflow-hidden), labels truncate,
 *  and they shrink below 400px. */
function MobileNav() {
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
    <nav
      className="fixed inset-x-0 bottom-0 z-40 flex w-full items-stretch justify-around overflow-hidden border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
      aria-label="Primary mobile"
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
                ? "flex min-h-14 min-w-0 flex-1 items-center justify-center truncate border-t-2 border-accent px-1 text-xs font-semibold text-accent max-[400px]:text-[11px]"
                : "flex min-h-14 min-w-0 flex-1 items-center justify-center truncate border-t-2 border-transparent px-1 text-xs text-fg-muted hover:text-fg max-[400px]:text-[11px]"
            }
          >
            {item.mobile}
          </Link>
        );
      })}
    </nav>
  );
}

function MobileNavFallback() {
  return (
    <nav
      className="fixed inset-x-0 bottom-0 z-40 flex w-full items-stretch justify-around overflow-hidden border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
      aria-label="Primary mobile"
    >
      {NAV_ITEMS.map((item) => (
        <Link
          key={item.key}
          href={item.href}
          className="flex min-h-14 min-w-0 flex-1 items-center justify-center truncate border-t-2 border-transparent px-1 text-xs text-fg-muted hover:text-fg max-[400px]:text-[11px]"
        >
          {item.mobile}
        </Link>
      ))}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <FeatureWalkthroughProvider>
      <div className="flex min-h-dvh flex-col bg-surface text-fg">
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
