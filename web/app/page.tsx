import { Suspense } from "react";
import { MintForm } from "@/components/MintForm";
import { RecentInvestigations } from "@/components/RecentInvestigations";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchRecentServer } from "@/lib/api";

async function RecentSection() {
  const recent = await fetchRecentServer(10);
  return <RecentInvestigations items={recent} unavailable={recent === null} />;
}

/**
 * Screen A — home (terminal.html §7, desktop home specimen).
 *
 * No hero, no headline, no metric strip: the command line in the
 * shell leads, the mint input below it is the ordinary path, and a
 * recent-investigations monitor (MON) sits beneath it. Example
 * questions are text links. The "How to read a Tailproof report"
 * disclosure stays — it is HELP, the one findable place for what
 * EXACT / PARTIAL / UNKNOWN mean. The 4-cell "What an investigation
 * covers" strip is gone (tile-like).
 */
export default function Home() {
  return (
    <div className="space-y-8 md:space-y-10">
      <section aria-label="Investigate a token">
        <h1 className="font-mono text-xs uppercase tracking-[0.14em] text-fg-faint">
          Investigate a token
        </h1>

        <div className="mt-4 max-w-3xl">
          <MintForm />
        </div>

        <p className="mt-4 text-xs leading-relaxed text-fg-faint">
          An investigation usually takes about 25 seconds.
        </p>
      </section>

      <Suspense
        fallback={
          <div className="space-y-2" aria-label="Loading recent investigations">
            <Skeleton className="h-6 w-48" />
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        }
      >
        <RecentSection />
      </Suspense>

      <section id="about" aria-label="About Tailproof" className="scroll-mt-20">
        <details className="group border-t border-line pt-5">
          <summary className="cursor-pointer list-none text-base font-semibold tracking-tight marker:hidden">
            <span className="inline-flex items-center gap-2">
              How to read a Tailproof report
              <span
                aria-hidden
                className="text-fg-faint transition-transform group-open:rotate-90"
              >
                ›
              </span>
            </span>
          </summary>
          <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-muted">
            <li>
              <strong className="text-fg">INSUFFICIENT EVIDENCE</strong> is
              the verdict whenever identity is unresolved or low, required
              evidence is missing, a retrieval failed, or any liquidity
              measurement is not EXACT. It is a statement about the
              evidence, not a risk rating.
            </li>
            <li>
              <strong className="text-fg">CURRENT</strong> figures are pool
              state at check time, never history.{" "}
              <strong className="text-fg">PARTIAL</strong> volume is a lower
              bound, never the window total. Missing data is shown as
              unknown, never zero.
            </li>
            <li>
              Every finding carries its evidence: transaction signatures,
              pool addresses, and stored files with sha256 hashes. If a
              hash doesn&apos;t match, the evidence doesn&apos;t support
              the finding.
            </li>
            <li>
              No signal is validated. Nothing here is a safety claim, and
              absence of suspicious activity is not evidence a token is
              safe. No numeric score is ever shown.
            </li>
          </ul>
        </details>
      </section>
    </div>
  );
}
