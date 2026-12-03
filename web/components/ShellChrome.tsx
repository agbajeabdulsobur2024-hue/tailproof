"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowLeftRight, Clock, Home, Search } from "lucide-react";
import { CommandPalette } from "@/components/CommandPalette";
import { StageRail } from "@/components/StageRail";

/**
 * Shell chrome — the only client part of the app shell. It reads
 * the pathname (which investigation is on screen, which stage the
 * reader is at) so the stage rail and ⌘K palette can point at the
 * right investigation. It lives behind a <Suspense> boundary in
 * AppShell because usePathname() blocks prerendering otherwise.
 */
function CompareEntry({ mobile = false }: { mobile?: boolean }) {
  if (mobile) {
    return (
      <span
        aria-disabled="true"
        title="Token comparison is coming in a later milestone (P1)"
        className="flex min-h-14 flex-1 cursor-not-allowed flex-col items-center justify-center gap-1 text-xs text-fg-faint"
      >
        <ArrowLeftRight className="size-5" aria-hidden />
        Compare
        <span className="rounded-full border border-line px-1.5 py-px text-[10px] font-medium uppercase tracking-wide text-fg-faint">
          Soon
        </span>
      </span>
    );
  }
  return (
    <span
      aria-disabled="true"
      title="Token comparison is coming in a later milestone (P1)"
      className="flex min-h-11 cursor-not-allowed items-center gap-2 px-3 text-sm text-fg-faint"
    >
      <ArrowLeftRight className="size-4" aria-hidden />
      Compare
      <span className="rounded-full border border-line px-1.5 py-px text-[10px] font-medium uppercase tracking-wide text-fg-faint">
        Soon
      </span>
    </span>
  );
}

export function ShellChrome() {
  const pathname = usePathname();
  const [activeStage, setActiveStage] = useState<string | null>(null);

  const investigationMatch = pathname?.match(/^\/investigations\/([^/]+)/);
  const investigationId = investigationMatch?.[1] ?? null;

  useEffect(() => {
    function sync() {
      setActiveStage(window.location.hash.replace(/^#/, "") || null);
    }
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, [pathname]);

  return (
    <>
      {/* Minimal top bar — every width. */}
      <header className="sticky top-0 z-40 border-b border-line bg-ink/95 backdrop-blur">
        <div className="mx-auto flex min-h-14 w-full max-w-[1100px] items-center gap-3 px-4 sm:px-6 lg:max-w-none lg:px-10">
          <Link href="/" className="flex min-w-0 items-baseline gap-2">
            <span className="font-serif text-xl font-semibold tracking-tight">
              Tailproof
            </span>
            <span className="hidden text-xs text-fg-faint sm:inline">
              Solana token intelligence
            </span>
          </Link>
          <div className="ml-auto flex items-center gap-2">
            <CommandPalette investigationId={investigationId} />
            <Link
              href="/#recent"
              className="hidden min-h-10 items-center gap-1.5 rounded-md px-3 text-sm text-fg-muted transition-colors hover:text-fg sm:inline-flex"
            >
              <Clock className="size-4" aria-hidden />
              History
            </Link>
          </div>
        </div>
      </header>

      {/* Left stage rail — desktop ≥1024px. */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-line bg-ink pt-20 lg:flex">
        <StageRail
          investigationId={investigationId}
          activeStage={activeStage}
        />
        <div className="mt-auto px-6 pb-6 pt-4">
          <p className="text-xs leading-relaxed text-fg-faint">
            <Link
              href="/#about"
              className="underline-offset-4 hover:text-fg hover:underline"
            >
              How to read a Tailproof report →
            </Link>
          </p>
          <p className="mt-2 text-xs leading-relaxed text-fg-faint">
            No safety scores. No trading. No invented data.
          </p>
        </div>
      </aside>

      {/* Mobile bottom nav */}
      <nav
        className="fixed inset-x-0 bottom-0 z-40 flex items-stretch justify-around border-t border-line bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden"
        aria-label="Primary mobile"
      >
        {[
          { href: "/", label: "Investigate", icon: Search },
          { href: "/#recent", label: "Recent", icon: Clock },
          { href: "/#about", label: "About", icon: Home },
        ].map(({ href, label, icon: Icon }) => (
          <Link
            key={href}
            href={href}
            className="flex min-h-14 flex-1 flex-col items-center justify-center gap-1 text-xs text-fg-muted transition-colors hover:text-fg"
          >
            <Icon className="size-5" aria-hidden />
            {label}
          </Link>
        ))}
        <CompareEntry mobile />
      </nav>
    </>
  );
}
