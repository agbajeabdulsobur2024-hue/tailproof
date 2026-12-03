import { Suspense } from "react";
import Link from "next/link";
import { Activity, ArrowLeftRight, Clock, Home, Search } from "lucide-react";
import { HealthCard, HealthDot } from "@/components/HealthStatus";

const NAV = [
  { href: "/", label: "Investigate", icon: Search },
  { href: "/#recent", label: "Recent", icon: Clock },
  { href: "/#about", label: "About", icon: Activity },
];

/**
 * Comparison (Screen D) is P1: the entry is visible but disabled, so
 * the information architecture is complete without a feature that
 * does not exist yet. The deferred capability is labelled in plain
 * words — it is never silently absent and never faked.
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
      className="flex min-h-11 cursor-not-allowed flex-col justify-center gap-0.5 rounded-md px-3 py-1.5 text-sm text-fg-faint"
    >
      <span className="flex items-center gap-3">
        <ArrowLeftRight className="size-4" aria-hidden />
        Compare
        <span className="rounded-full border border-line px-1.5 py-px text-[10px] font-medium uppercase tracking-wide text-fg-faint">
          Soon
        </span>
      </span>
      <span className="pl-7 text-[11px] leading-tight">
        Coming in a later milestone
      </span>
    </span>
  );
}

/**
 * App shell: desktop sidebar (lg+), mobile bottom nav, content column.
 * Mobile-first: the sidebar is hidden below lg; the bottom nav is
 * hidden at lg and up. Content never overflows horizontally.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-ink text-fg lg:pl-64">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col border-r border-line bg-surface lg:flex">
        <div className="flex items-center gap-2.5 px-5 pb-4 pt-6">
          <span
            className="flex size-9 items-center justify-center rounded-md bg-accent text-accent-ink text-lg font-bold"
            aria-hidden
          >
            T
          </span>
          <div>
            <p className="text-base font-semibold leading-tight tracking-tight">
              Tailproof
            </p>
            <p className="text-xs text-fg-faint leading-tight">
              Solana token intelligence
            </p>
          </div>
        </div>
        <nav className="flex flex-col gap-1 px-3" aria-label="Primary">
          {NAV.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              className="flex min-h-11 items-center gap-3 rounded-md px-3 text-sm text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          ))}
          <CompareEntry />
        </nav>
        <div className="mt-auto space-y-3 px-5 pb-6 pt-4">
          <div className="rounded-md border border-line bg-surface-2 p-3">
            <Suspense
              fallback={
                <p className="text-xs text-fg-faint">Checking backend…</p>
              }
            >
              <HealthCard />
            </Suspense>
          </div>
          <p className="text-xs leading-relaxed text-fg-faint">
            <Link href="/#about" className="underline-offset-4 hover:text-fg hover:underline">
              How to read a Tailproof report →
            </Link>
          </p>
        </div>
      </aside>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-40 flex min-h-14 items-center justify-between border-b border-line bg-ink/95 px-4 backdrop-blur lg:hidden">
        <Link href="/" className="flex items-center gap-2">
          <span
            className="flex size-8 items-center justify-center rounded-md bg-accent text-accent-ink text-base font-bold"
            aria-hidden
          >
            T
          </span>
          <span className="text-base font-semibold tracking-tight">
            Tailproof
          </span>
        </Link>
        <Suspense
          fallback={
            <span className="flex items-center gap-1.5 text-xs text-fg-faint">
              <span className="size-2 rounded-full bg-line-strong" aria-hidden />
              Checking backend…
            </span>
          }
        >
          <HealthDot />
        </Suspense>
      </header>

      {/* Content */}
      <main className="mx-auto w-full max-w-5xl px-4 pb-24 pt-6 sm:px-6 lg:px-10 lg:pb-12 lg:pt-8">
        {children}
      </main>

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
    </div>
  );
}
