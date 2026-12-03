import { Suspense } from "react";
import Link from "next/link";
import { ShellChrome } from "@/components/ShellChrome";

/**
 * App shell v2 — editorial research workspace (server component).
 *
 * Minimal top bar on every width (serif wordmark, ⌘K entry,
 * history); left stage rail on desktop ≥1024px showing the
 * seven-stage spine with the current stage visible; editorial
 * content column (~1100px max); mobile bottom nav below lg.
 * The pathname-dependent chrome lives in ShellChrome behind a
 * <Suspense> boundary, so prerendering never blocks on it.
 *
 * CONFLICT NOTE (founder decision governs): the v1 shell showed
 * backend status and CoinGecko usage (HealthCard / HealthDot).
 * The customer-facing information principle forbids raw backend /
 * API status, internal service names and usage counters in the UI,
 * so the health display is deleted, not restyled. Useful
 * uncertainty — unavailable / incomplete / delayed market data —
 * stays visible in the report itself, where it qualifies a figure.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-ink text-fg lg:pl-60">
      <Suspense
        fallback={
          <header className="sticky top-0 z-40 border-b border-line bg-ink">
            <div className="flex min-h-14 items-center px-4 sm:px-6 lg:px-10">
              <Link href="/" className="flex min-w-0 items-baseline gap-2">
                <span className="font-serif text-xl font-semibold tracking-tight">
                  Tailproof
                </span>
                <span className="hidden text-xs text-fg-faint sm:inline">
                  Solana token intelligence
                </span>
              </Link>
            </div>
          </header>
        }
      >
        <ShellChrome />
      </Suspense>

      {/* Content — editorial column, ~1100px max. */}
      <main className="mx-auto w-full max-w-[1100px] px-4 pb-24 pt-6 sm:px-6 lg:px-10 lg:pb-12 lg:pt-8">
        {children}
        <footer className="mt-16 border-t border-line pt-4 text-xs leading-relaxed text-fg-faint">
          Tailproof investigates Solana tokens from on-chain evidence.
          Every figure carries its source; missing data is shown as
          unknown, never zero. Nothing here is a safety claim, and
          absence of suspicious activity is not evidence a token is
          safe.
        </footer>
      </main>
    </div>
  );
}
