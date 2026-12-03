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
 * Screen A — home / investigation workspace.
 *
 * One dominant investigation moment: the mint input is the hero,
 * not a card. Example questions are the entry to the assistant.
 * Recent investigations are a compact list (the P0 history surface).
 * The four explainer cards are folded into a single quiet strip, and
 * every "no score / no safety" statement lives in one collapsible
 * disclosure — not repeated through the page.
 */
export default function Home() {
  return (
    <div className="space-y-10 md:space-y-12">
      <section aria-label="Investigate a token">
        <p className="text-xs font-medium uppercase tracking-widest text-accent">
          Solana token intelligence
        </p>
        <h1 className="mt-3 max-w-3xl text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
          Investigate a token. See the evidence, not just a verdict.
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-fg-muted md:text-lg">
          Tailproof resolves a token&apos;s identity, discovers its
          pools, measures liquidity from on-chain evidence, and reports
          exactly what the evidence establishes — and what it
          doesn&apos;t.
        </p>

        <div className="mt-8 max-w-3xl">
          <MintForm />
        </div>

        <p className="mt-4 text-xs leading-relaxed text-fg-faint">
          An investigation usually takes about 25 seconds.
        </p>
      </section>

      {/* What an investigation covers — one quiet strip, not four cards. */}
      <section aria-label="What an investigation covers">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 border-y border-line py-4 md:grid-cols-4">
          {[
            {
              title: "Identity",
              body: "Name, symbol, decimals, confidence.",
            },
            {
              title: "Pools",
              body: "Every pool found — and which can be measured.",
            },
            {
              title: "Market",
              body: "Volume and trades, labelled PARTIAL when capped.",
            },
            {
              title: "Liquidity & evidence",
              body: "Boundary measurement, walk, evidence files with verifiable hashes.",
            },
          ].map((c) => (
            <div key={c.title}>
              <dt className="text-sm font-semibold">{c.title}</dt>
              <dd className="mt-0.5 text-xs leading-relaxed text-fg-muted">
                {c.body}
              </dd>
            </div>
          ))}
        </dl>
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
