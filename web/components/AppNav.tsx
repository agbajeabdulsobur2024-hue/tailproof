"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import * as Dialog from "@radix-ui/react-dialog";
import { ArrowRight, Menu, X } from "lucide-react";
import { Button, cn } from "./ui/telemetry";
import {
  clearAuthSessionId,
  getAuthSessionId,
} from "@/lib/persistence";

/* Reconciliation (a) — hrefs point to REAL routes. The spec's
   /investigate, /investigations and /comparisons pages do not
   exist and would 404:
   - Investigate → "/#investigate" (Overview section)
   - Investigations → "/history" (the actual list route;
     /investigations/[id] is the report)
   - Comparisons → "/compare"
   Overview "/" and Assistant "/assistant" are as specified.
   The Continue CTA links to "/#investigate". */
const NAV_ITEMS = [
  { label: "Overview", href: "/" },
  { label: "Investigate", href: "/#investigate" },
  { label: "Assistant", href: "/assistant" },
  { label: "Investigations", href: "/history" },
  { label: "Comparisons", href: "/compare" },
];

/* Active state follows the pathname + hash: Investigate is active
   on /#investigate (the hash is not part of the pathname, so it is
   tracked separately), Investigations is active on /history and on
   /investigations/* (the report route), Overview on / otherwise. */
function useNavHash(): string {
  const [hash, setHash] = React.useState("");
  React.useEffect(() => {
    const sync = () => setHash(window.location.hash);
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  return hash;
}

function isNavActive(
  itemHref: string,
  pathname: string | null,
  hash: string,
): boolean {
  if (itemHref === "/") {
    return pathname === "/" && hash !== "#investigate";
  }
  if (itemHref === "/#investigate") {
    return pathname === "/" && hash === "#investigate";
  }
  if (itemHref === "/history") {
    return (
      pathname === "/history" || pathname?.startsWith("/investigations/") === true
    );
  }
  return (
    pathname === itemHref || pathname?.startsWith(itemHref) === true
  );
}

/* Reconciliation (b) — Sign in area uses the existing AuthStatus
   logic (moved from AppShell.tsx), restyled with the spec's Button.
   Before hydration (and whenever no session is stored) this renders
   the "Sign in" link. With a stored session id it asks /api/auth/me
   whether that session is authenticated: authenticated → plain
   "Signed in" text (no name or email — the backend returns only a
   tenant id) plus a sign-out button that POSTs /api/auth/logout with
   the stored session id and clears it. Any failure of the check
   degrades silently to the "Sign in" link — never a raw error. */
function AuthStatus({ inDrawer = false }: { inDrawer?: boolean }) {
  const [signedIn, setSignedIn] = React.useState(false);

  React.useEffect(() => {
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
    if (inDrawer) {
      return (
        <Button variant="secondary" size="lg" asChild className="w-full">
          <Link href="/signin">Sign in</Link>
        </Button>
      );
    }
    return (
      <Button variant="ghost" size="sm" asChild className="hidden sm:inline-flex">
        <Link href="/signin">Sign in</Link>
      </Button>
    );
  }

  if (inDrawer) {
    return (
      <div className="flex flex-col gap-2">
        <span className="text-sm text-muted">Signed in</span>
        <Button variant="secondary" size="lg" onClick={signOut} className="w-full">
          Sign out
        </Button>
      </div>
    );
  }
  return (
    <span className="hidden items-center gap-2.5 sm:inline-flex">
      <span className="text-sm text-muted">Signed in</span>
      <Button variant="ghost" size="sm" onClick={signOut}>
        Sign out
      </Button>
    </span>
  );
}

export function AppNav() {
  const pathname = usePathname();
  const hash = useNavHash();
  const [mobileOpen, setMobileOpen] = React.useState(false);

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-ground">
      <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        {/* Brand Wordmark & Desktop Links */}
        <div className="flex items-center gap-8">
          <Link
            href="/"
            className="font-sans text-base font-bold tracking-[0.08em] text-ink uppercase"
          >
            TAILPROOF<span className="text-accent">.</span>
          </Link>

          <nav aria-label="Primary" className="hidden md:flex items-center gap-1">
            {NAV_ITEMS.map((item) => {
              const isActive = isNavActive(item.href, pathname, hash);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "relative rounded-[var(--radius-control)] px-3 py-1.5 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-accent-tint text-accent"
                      : "text-muted hover:bg-surface hover:text-ink"
                  )}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Right Actions */}
        <div className="flex items-center gap-2.5">
          <AuthStatus />
          <Button variant="primary" size="md" asChild>
            <Link href="/#investigate">
              <span>Continue</span>
              <ArrowRight className="h-4 w-4" />
            </Link>
          </Button>

          {/* Mobile Menu Drawer */}
          <Dialog.Root open={mobileOpen} onOpenChange={setMobileOpen}>
            <Dialog.Trigger asChild>
              <Button
                variant="secondary"
                size="icon"
                className="md:hidden"
                aria-label="Open navigation menu"
              >
                <Menu className="h-4 w-4" />
              </Button>
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/25" />
              <Dialog.Content className="fixed inset-y-0 right-0 z-50 flex w-full max-w-xs flex-col justify-between border-l border-border bg-ground p-6">
                <div>
                  <div className="flex items-center justify-between border-b border-border pb-4">
                    <Dialog.Title className="font-sans text-sm font-bold tracking-[0.08em] uppercase text-ink">
                      TAILPROOF<span className="text-accent">.</span>
                    </Dialog.Title>
                    <Dialog.Close asChild>
                      <Button variant="ghost" size="icon" aria-label="Close menu">
                        <X className="h-4 w-4" />
                      </Button>
                    </Dialog.Close>
                  </div>
                  <nav className="mt-4 flex flex-col gap-1">
                    {NAV_ITEMS.map((item) => {
                      const isActive = isNavActive(item.href, pathname, hash);
                      return (
                        <Link
                          key={item.href}
                          href={item.href}
                          onClick={() => setMobileOpen(false)}
                          className={cn(
                            "rounded-[var(--radius-control)] px-3 py-2.5 text-sm font-medium transition-colors",
                            isActive
                              ? "bg-accent-tint text-accent"
                              : "text-muted hover:bg-surface hover:text-ink"
                          )}
                        >
                          {item.label}
                        </Link>
                      );
                    })}
                  </nav>
                </div>

                <div className="border-t border-border pt-4" onClick={() => setMobileOpen(false)}>
                  <AuthStatus inDrawer />
                </div>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
        </div>
      </div>
    </header>
  );
}
