import { Suspense } from "react";
import Link from "next/link";
import { MintForm } from "@/components/MintForm";
import { RecentInvestigations } from "@/components/RecentInvestigations";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchRecentServer } from "@/lib/api";

/** Seeded JOB investigation — the labelled worked example. */
const JOB_INVESTIGATION_ID = "aa440eb7c9ec487884b20011717af3f9";

async function RecentSection() {
  const { items: recent, unavailableDetail } = await fetchRecentServer(10);
  return (
    <RecentInvestigations
      items={recent}
      unavailable={recent === null}
      unavailableDetail={unavailableDetail}
    />
  );
}

/**
 * Screen A — home, approved research-led redesign (DESIGN_INVENTORY §3).
 *
 * Order: eyebrow → H1 → lede → freeze/replay note → mint box →
 * four steps → three central experiences → worked example (JOB,
 * labelled) → capability table → "not shown anywhere" → recent
 * investigations → identity strip → "How to read" disclosure.
 * No hero, no KPI/stat strip, no fabricated figures. Figures appear
 * only with their classification and window from the backend record
 * (or, in the labelled worked example, from the seeded JOB record);
 * the ACT/ABR figures in the prototype carry no classification or
 * window, so no such figures are rendered here.
 */
export default function Home() {
  return (
    <div className="space-y-8 md:space-y-10">
      <section aria-label="Investigate a token">
        <p className="font-mono text-label uppercase text-fg-muted">
          Evidence-led · every claim cites its record
        </p>
        <h1 className="mt-3 text-3xl font-bold tracking-tight text-fg sm:text-4xl">
          Check a token
          <br />
          before you trust it.
        </h1>
        <p className="mt-3 max-w-2xl text-base leading-relaxed text-fg-muted">
          Paste a Solana token mint. Tailproof writes down what it found,
          what it only identified, and what it does not know — in plain
          language, with the evidence next to every claim.
        </p>

        <p className="mt-4 max-w-2xl border-y border-line py-3 text-sm leading-relaxed text-fg-muted">
          Prototype replay, not a live investigation. This screen replays
          the seeded JOB record from 2026-12-03 (investigation{" "}
          <span className="font-mono text-xs">aa440eb7…af3f9</span>,
          generated 2026-12-03T08:29:11Z). A CoinGecko freeze is in force,
          so no live investigation can run for a new token until it lifts.
          Nothing here is current market activity.
        </p>

        <div className="mt-6">
          <h2 className="font-mono text-label uppercase text-fg">
            Start — Paste a mint
          </h2>
          <div className="mt-3">
            <MintForm />
          </div>
          <p className="mt-3 text-xs leading-relaxed text-fg-faint">
            No account. No wallet connection. No trade execution —
            Tailproof investigates; it never trades. An invalid mint is
            rejected at the input, in plain language; no investigation
            runs on it.
          </p>
        </div>
      </section>

      <section aria-label="How it works">
        <h2 className="font-mono text-label uppercase text-fg">
          Four steps
        </h2>
        <ol className="mt-3 space-y-3">
          {[
            {
              n: "1",
              title: "Paste a mint",
              body: "One address is the whole starting point.",
            },
            {
              n: "2",
              title: "Read the identity",
              body: "What this token is, in plain words. The mint and its pools only — deployer, creator and authority are not established by an investigation (all UNKNOWN).",
            },
            {
              n: "3",
              title: "Check the pools",
              body: "Measured vs only identified, kept apart.",
            },
            {
              n: "4",
              title: "Ask the investigator",
              body: "Answers that cite their evidence — and say when the evidence is not stored.",
            },
          ].map((step) => (
            <li key={step.n} className="flex gap-3">
              <span
                aria-hidden
                className="flex h-6 w-6 shrink-0 items-center justify-center border border-accent-dim font-mono text-xs font-bold text-accent"
              >
                {step.n}
              </span>
              <p className="text-sm leading-relaxed text-fg-muted">
                <strong className="font-semibold text-fg">
                  {step.title} —{" "}
                </strong>
                {step.body}
              </p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-label="Three central experiences">
        <h2 className="text-xl font-semibold tracking-tight text-fg">
          Three central experiences
        </h2>
        <p className="mt-1 text-sm text-fg-muted">
          Understand the token. Investigate the participants. Verify the
          findings.
        </p>
        <div className="mt-4 grid gap-3 md:grid-cols-3">
          {[
            {
              title: "Understand the token",
              body: "Identity, markets, pools, liquidity, activity — in plain language, with classification and coverage limit attached.",
            },
            {
              title: "Investigate the participants",
              body: "Holders, wallets, flows, relationships — followed only as far as evidence goes. An address is described by what it did, never by claimed identity.",
            },
            {
              title: "Verify the findings",
              body: "Every finding carries its evidence reference and classification wherever it appears; the evidence index gathers the audit trail in one place.",
            },
          ].map((card) => (
            <article key={card.title} className="glass p-4">
              <h3 className="text-base font-semibold tracking-tight text-fg">
                {card.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-fg-muted">
                {card.body}
              </p>
            </article>
          ))}
        </div>
      </section>

      <section aria-label="Worked example">
        <h2 className="text-xl font-semibold tracking-tight text-fg">
          One concrete thing it tells me, from the worked example
        </h2>
        <p className="mt-1 font-mono text-xs text-fg-faint">
          Worked example — JOB, investigated 2026-12-03.
        </p>
        <div className="glass mt-4 p-4">
          <p className="text-sm leading-relaxed text-fg-muted">
            One pool was measured and sixteen were only identified. The
            measured pool recorded{" "}
            <strong className="font-mono font-semibold text-fg">
              999 trades worth $53,796.66
            </strong>{" "}
            in its first 24 hours — a lower bound, not a complete total.{" "}
            <Badge variant="warn">Partial</Badge>
          </p>
          <p className="mt-2 font-mono text-xs leading-relaxed text-fg-muted">
            Source: CoinGecko trade page at check time (not stored) —
            cached from the 2026-12-03 investigation, not live. Coverage
            beyond the cap is unknown, not zero.
          </p>
          <p className="mt-3 text-sm leading-relaxed text-fg-muted">
            Verdict:{" "}
            <span className="text-fg">
              &ldquo;Checks run as described below; no risk conclusion is
              drawn.&rdquo;
            </span>
          </p>
          <p className="mt-3 text-sm">
            <Link
              href={`/investigations/${JOB_INVESTIGATION_ID}`}
              className="font-mono text-xs text-accent underline-offset-4 hover:underline"
            >
              See the worked example →
            </Link>
          </p>
          <p className="mt-2 text-xs leading-relaxed text-fg-faint">
            It is offered as an example, never substituted for your own
            investigation.
          </p>
        </div>
      </section>

      <section aria-label="What this investigation can and cannot answer">
        <h2 className="text-xl font-semibold tracking-tight text-fg">
          What this investigation can and cannot answer
        </h2>
        <p className="mt-1 text-sm text-fg-muted">
          Honest coverage, stated up front.
        </p>
        <table className="mt-4 w-full border-y border-line text-sm">
          <caption className="sr-only">
            Capability and source for each thing an investigation covers
          </caption>
          <thead>
            <tr className="border-b border-line text-left font-mono text-label uppercase text-fg-faint">
              <th scope="col" className="py-2 pr-3 font-medium">
                Capability
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                Status
              </th>
              <th scope="col" className="py-2 font-medium">
                Source
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {[
              {
                capability: "Pool identification",
                status: "◆ Supported",
                source: "CoinGecko — provider-bounded",
              },
              {
                capability: "Boundary liquidity (one pool)",
                status: "◔ Partial",
                source: "On-chain measurement (Route C)",
              },
              {
                capability: "First-24h trading volume",
                status: "◔ Partial",
                source: "CoinGecko trade page — page-capped",
              },
              {
                capability: "Price history",
                status: "○ Unavailable",
                source: "No verified price source",
              },
              {
                capability: "Holder distribution",
                status: "○ Unavailable",
                source: "No holder retrieval",
              },
              {
                capability: "Wallet relationships",
                status: "○ Future only",
                source: "No transfer set verified",
              },
            ].map((row) => (
              <tr key={row.capability}>
                <td className="py-2.5 pr-3 font-medium text-fg">
                  {row.capability}
                </td>
                <td className="py-2.5 pr-3 font-mono text-xs whitespace-nowrap text-fg-muted">
                  {row.status}
                </td>
                <td className="py-2.5 text-xs text-fg-faint">
                  {row.source}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-3 text-sm leading-relaxed text-fg-muted">
          Not shown anywhere, by design: exchange flows, Smart Money
          labels, PnL, risk scores, a safety conclusion. Current price /
          FDV / reserve are not shown either — reserve is verified
          unreliable and is never liquidity.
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

      <section aria-label="Identity strip">
        <h2 className="font-mono text-label uppercase text-fg">
          Identity strip — D-33: Obsidian ground, one amber accent.
        </h2>
        <ul className="mt-3 flex flex-wrap gap-2">
          {[
            { swatch: "#000000", label: "Black · Ground" },
            { swatch: "#0B0B0D", label: "Obsidian · Panels" },
            { swatch: "#F4F4F2", label: "Ink · Text" },
            { swatch: "#FFA028", label: "Amber · The single accent" },
            { swatch: "#7FB3D9", label: "Observed blue · OBSERVED" },
            { swatch: "#A78BFA", label: "Inferred violet · INFERRED" },
            { swatch: "#8A9A92", label: "Unknown grey · UNKNOWN, never red" },
          ].map((item) => (
            <li
              key={item.label}
              className="flex items-center gap-2 border border-line px-2 py-1.5"
            >
              <span
                aria-hidden
                className="h-4 w-4 shrink-0 border border-line"
                style={{ backgroundColor: item.swatch }}
              />
              <span className="font-mono text-[11px] text-fg-muted">
                {item.label}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-3 font-mono text-[11px] leading-relaxed text-fg-faint">
          grid 56px · 0.032 · glass 3.5% fill / 7% border / blur 14px ·
          radius 0.75rem · glow 0 8px 28px amber 28%, primary action only ·
          film grain ~3.5% · orbs restrained 4–9%
        </p>
      </section>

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
