import Link from "next/link";
import { Activity, ArrowLeftRight, Clock3, Command, Search, ShieldCheck } from "lucide-react";

const NAV = [
  { href: "/", label: "New investigation", icon: Search },
  { href: "/#recent", label: "Research history", icon: Clock3 },
  { href: "/#about", label: "Methodology", icon: ShieldCheck },
];

function CompareEntry({ mobile = false }: { mobile?: boolean }) {
  return mobile ? (
    <span aria-disabled="true" title="Token comparison is planned for a later milestone"
      className="flex min-h-14 flex-1 cursor-not-allowed flex-col items-center justify-center gap-1 text-xs text-fg-faint">
      <ArrowLeftRight className="size-5" aria-hidden />Compare
    </span>
  ) : (
    <span aria-disabled="true" title="Token comparison is planned for a later milestone"
      className="flex min-h-10 cursor-not-allowed items-center gap-3 rounded-lg px-3 text-sm text-fg-faint">
      <ArrowLeftRight className="size-4" aria-hidden />Compare
      <span className="ml-auto rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-wider">Planned</span>
    </span>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-ink text-fg lg:pl-[248px]">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[248px] flex-col border-r border-line bg-[#10120f]/95 px-4 backdrop-blur-xl lg:flex">
        <Link href="/" className="flex items-center gap-3 px-2 pb-9 pt-7">
          <span className="flex size-9 items-center justify-center rounded-xl border border-accent/30 bg-accent/10 text-accent">
            <Activity className="size-[18px]" aria-hidden />
          </span>
          <span>
            <span className="block text-[15px] font-semibold tracking-[-.03em]">tailproof</span>
            <span className="mt-0.5 block text-[9px] uppercase tracking-[.2em] text-fg-faint">Solana intelligence</span>
          </span>
        </Link>

        <p className="mb-2 px-3 text-[9px] font-semibold uppercase tracking-[.19em] text-fg-faint">Workspace</p>
        <nav className="flex flex-col gap-1" aria-label="Primary">
          {NAV.map(({ href, label, icon: Icon }, i) => (
            <Link key={href} href={href}
              className={`group flex min-h-11 items-center gap-3 rounded-lg px-3 text-[13px] transition-colors ${i === 0 ? "border border-accent/15 bg-accent/[.07] text-fg" : "text-fg-muted hover:bg-surface-2 hover:text-fg"}`}>
              <Icon className={`size-[17px] ${i === 0 ? "text-accent" : "text-fg-faint group-hover:text-fg"}`} aria-hidden />
              {label}
              {i === 0 && <span className="ml-auto size-1.5 rounded-full bg-accent" />}
            </Link>
          ))}
          <CompareEntry />
        </nav>

        <div className="mt-auto mb-5 rounded-xl border border-line bg-surface/80 p-3.5">
          <div className="flex items-center gap-2 text-[11px] font-medium text-fg-muted">
            <span className="size-1.5 rounded-full bg-accent" />
            Evidence first
          </div>
          <p className="mt-2 text-[11px] leading-[1.65] text-fg-faint">
            Findings stay tied to their sources. Missing evidence stays unknown.
          </p>
          <Link href="/#about" className="mt-3 inline-flex items-center gap-1 text-[10px] text-accent hover:underline">
            How Tailproof works <span aria-hidden>↗</span>
          </Link>
        </div>
        <div className="flex items-center gap-2 border-t border-line px-2 py-4 text-[10px] text-fg-faint">
          <Command className="size-3.5" aria-hidden /> READ-ONLY RESEARCH
        </div>
      </aside>

      <header className="sticky top-0 z-40 flex min-h-[58px] items-center justify-between border-b border-line bg-ink/90 px-4 backdrop-blur-xl lg:hidden">
        <Link href="/" className="flex items-center gap-2.5">
          <span className="flex size-8 items-center justify-center rounded-lg border border-accent/30 bg-accent/10 text-accent"><Activity className="size-4" aria-hidden /></span>
          <span className="text-[15px] font-semibold tracking-[-.03em]">tailproof</span>
        </Link>
        <span className="text-[9px] uppercase tracking-[.17em] text-fg-faint">Solana intelligence</span>
      </header>

      <main className="mx-auto w-full max-w-[1480px] px-4 pb-28 pt-6 sm:px-6 md:pt-9 lg:px-10 lg:pb-12 lg:pt-10 xl:px-14">
        {children}
      </main>

      <nav className="fixed inset-x-0 bottom-0 z-40 flex items-stretch justify-around border-t border-line bg-[#10120f]/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl lg:hidden" aria-label="Primary mobile">
        {[
          { href: "/", label: "Investigate", icon: Search },
          { href: "/#recent", label: "History", icon: Clock3 },
          { href: "/#about", label: "Method", icon: ShieldCheck },
        ].map(({ href, label, icon: Icon }) => (
          <Link key={href} href={href} className="flex min-h-14 flex-1 flex-col items-center justify-center gap-1 text-[10px] text-fg-muted hover:text-fg">
            <Icon className="size-[18px]" aria-hidden />{label}
          </Link>
        ))}
        <CompareEntry mobile />
      </nav>
    </div>
  );
}
