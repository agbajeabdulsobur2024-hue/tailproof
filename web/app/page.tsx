import { Suspense } from "react";
import Link from "next/link";
import { JOB_INVESTIGATION_ID } from "@/lib/constants";
import { MintForm } from "@/components/MintForm";
import { RecentInvestigations } from "@/components/RecentInvestigations";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchRecentServer, listComparisonsServer } from "@/lib/api";
import { formatUtcShort, shortAddress } from "@/lib/format";
import type { Comparison } from "@/lib/types";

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

function comparisonSlotLabel(c: Comparison, slot: "a" | "b"): string {
  const s = slot === "a" ? c.slot_a : c.slot_b;
  const mint = slot === "a" ? c.slot_a_investigation_id : c.slot_b_investigation_id;
  if (s?.name) return s.symbol ? `${s.name} (${s.symbol})` : s.name;
  if (s?.mint) return shortAddress(s.mint, 8, 8);
  return shortAddress(mint, 8, 8);
}

/** Overview: recent stored comparisons (real data, server-side).
 *  An empty list is an honest empty state with the way in, not an
 *  omitted section — Comparisons is a named nav item now. */
async function ComparisonsSection() {
  const comparisons = await listComparisonsServer(5);
  return (
    <section
      aria-label="Recent comparisons"
      className="border-b border-line pb-8 md:pb-10"
    >
      <p className="font-mono text-label uppercase tracking-[0.2em] text-accent-dim">
        Recent comparisons
      </p>
      {comparisons.length === 0 ? (
        <p className="mt-3 text-sm leading-relaxed text-fg-muted">
          No comparisons stored yet —{" "}
          <Link
            href="/compare"
            className="text-accent underline-offset-4 hover:underline"
          >
            compare two investigations
          </Link>{" "}
          from History.
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-line border-y border-line">
          {comparisons.map((c) => (
            <li key={c.comparison_id} className="py-3">
              <Link
                href={`/compare?a=${c.slot_a_investigation_id}&b=${c.slot_b_investigation_id}`}
                className="text-sm font-medium text-fg underline-offset-4 hover:text-accent hover:underline"
              >
                {comparisonSlotLabel(c, "a")} vs {comparisonSlotLabel(c, "b")}
              </Link>
              <span className="ml-3 text-xs text-fg-faint">
                {c.status}
                {c.created_at ? ` · ${formatUtcShort(c.created_at)}` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/**
 * Screen A — home, approved research-led redesign (DESIGN_INVENTORY §3,
 * home-desktop.html): clean header lives in the AppShell; this page
 * is the prototype landing — amber evidence pill, hero with the
 * second line in amber, replay notice, rounded mint card,
 * four numbered step cards in a 2x2 grid, three central experiences,
 * worked example (JOB, labelled), capability table, "not shown
 * anywhere", recent investigations, "How to read"
 * disclosure. No hero KPI/stat strip, no fabricated figures. Figures
 * appear only with their classification and window from the backend
 * record (or, in the labelled worked example, from the seeded JOB
 * record); the ACT/ABR figures in the prototype carry no
 * classification or window, so no such figures are rendered here.
 */
export default function Home() {
  return (
    <div className="space-y-8 md:space-y-10">
      <section
        id="investigate"
        aria-label="Investigate a token"
        className="scroll-mt-20 border-b border-line pb-8 md:pb-10"
      >
        <p>
          <span className="inline-flex items-center gap-2 rounded-full border border-accent/25 bg-accent/10 px-3.5 py-1.5 text-[11.5px] font-semibold tracking-[0.04em] text-accent">
            <span
              aria-hidden
              className="h-[7px] w-[7px] rounded-full bg-accent"
            />
            Evidence-led · every claim cites its record
          </span>
        </p>
        <h1 className="mt-[22px] text-[36px] font-extrabold leading-[1.02] tracking-[-0.035em] text-fg sm:text-[50px]">
          Check a token
          <br />
          <span className="text-accent">before you trust it.</span>
        </h1>
        <p className="mt-4 max-w-[34em] text-[18px] leading-[1.65] text-fg-muted sm:text-xl">
          Paste a Solana token mint. Tailproof writes down what it found,
          what it only identified, and what it does not know — in plain
          language, with the evidence next to every claim.
        </p>

        <div className="mt-[18px] rounded-xl border border-accent/35 bg-accent/5 px-4 py-3.5">
          <p className="text-sm leading-relaxed text-fg-muted">
            <b className="text-fg">
              Prototype replay, not a live investigation.
            </b>{" "}
            This screen replays the seeded JOB record from 2026-12-03
            (investigation{" "}
            <span className="font-mono text-xs">aa440eb7…af3f9</span>,
            generated 2026-12-03T08:29:11Z). Nothing here is current
            market activity.
          </p>
        </div>

        <div className="glass mt-[34px] p-6 sm:p-7">
          <h2 className="font-mono text-label uppercase tracking-[0.18em] text-fg-muted">
            Start — Paste a mint
          </h2>
          <div className="mt-3">
            <MintForm />
          </div>
          <p className="mt-3.5 text-sm leading-relaxed text-fg-muted">
            No account. No wallet connection. No trade execution —
            Tailproof investigates; it never trades. An invalid mint is
            rejected at the input, in plain language; no investigation
            runs on it.
          </p>
        </div>

        <div className="mt-[34px] grid gap-2 sm:grid-cols-2">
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
            <div key={step.n} className="glass flex items-start gap-2.5 p-3">
              <span
                aria-hidden
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[10px] bg-accent/15 text-sm font-extrabold text-accent"
              >
                {step.n}
              </span>
              <div>
                <p className="text-xs font-bold leading-[1.35] text-fg">
                  {step.title}
                </p>
                <p className="mt-0.5 text-[11px] leading-[1.4] text-fg-muted">
                  {step.body}
                </p>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section
        aria-label="Three central experiences"
        className="border-b border-line pb-8 md:pb-10"
      >
        <p className="font-mono text-label uppercase tracking-[0.2em] text-accent-dim">
          Three central experiences
        </p>
        <h2 className="mt-3 text-[22px] font-extrabold leading-[1.25] tracking-[-0.01em] text-fg sm:text-[28px]">
          Understand the token. Investigate the participants. Verify the
          findings.
        </h2>
        <div className="mt-6 grid gap-3 md:grid-cols-3">
          {[
            {
              title: "Understand the token",
              body: "What this token is, where it trades, how much liquidity was measured, and what trading was measured — each finding in plain language, with its classification and its limit attached.",
            },
            {
              title: "Investigate the participants",
              body: "Pools, holders and wallets, followed as far as the evidence goes. Where the evidence stops, the screen says so in plain language instead of drawing a picture of data that was never retrieved.",
            },
            {
              title: "Verify the findings",
              body: "Every finding carries its evidence reference and classification where it appears. Open the record — the pool address, the measurement rule, the stored evidence file where one exists — and check it yourself.",
            },
          ].map((card) => (
            <article key={card.title} className="glass p-[22px]">
              <h3 className="text-[17px] font-bold text-fg">
                {card.title}
              </h3>
              <p className="mt-2 text-[15px] leading-relaxed text-fg-muted">
                {card.body}
              </p>
            </article>
          ))}
        </div>
        <p className="mt-6 text-[15px] leading-relaxed text-fg-muted">
          One concrete thing it tells me, from the worked example (JOB,
          investigated 2026-12-03): one pool was measured and sixteen
          were only identified. The measured pool recorded{" "}
          <b className="font-semibold text-fg">
            999 trades worth $53,796.66
          </b>{" "}
          in its first 24 hours — a lower bound, not a complete total.{" "}
          <Badge variant="warn">Partial</Badge>{" "}
          &ldquo;Coverage beyond the cap is unknown, not zero.&rdquo;
        </p>
        <p className="mt-3 text-sm text-fg-muted">
          Worked example — JOB, investigated 2026-12-03.{" "}
          <Link
            href={`/investigations/${JOB_INVESTIGATION_ID}`}
            className="text-accent underline-offset-4 hover:underline"
          >
            See the worked example →
          </Link>{" "}
          It is offered as an example, never substituted for your own
          investigation.
        </p>
      </section>

      <section
        aria-label="Worked example"
        className="border-b border-line pb-8 md:pb-10"
      >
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

      <section
        aria-label="What this investigation can and cannot answer"
        className="border-b border-line pb-8 md:pb-10"
      >
        <p className="font-mono text-label uppercase tracking-[0.2em] text-accent-dim">
          What this investigation can and cannot answer
        </p>
        <h2 className="mt-3 text-[22px] font-extrabold leading-[1.25] tracking-[-0.01em] text-fg sm:text-[28px]">
          Honest coverage, stated up front.
        </h2>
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

      <section
        aria-label="Recent investigations"
        className="border-b border-line pb-8 md:pb-10"
      >
        <Suspense
          fallback={
            <div
              className="space-y-2"
              aria-label="Loading recent investigations"
            >
              <Skeleton className="h-6 w-48" />
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          }
        >
          <RecentSection />
        </Suspense>
      </section>

      <Suspense
        fallback={
          <div
            className="space-y-2 border-b border-line pb-8 md:pb-10"
            aria-label="Loading recent comparisons"
          >
            <Skeleton className="h-6 w-48" />
            <Skeleton className="h-12 w-full" />
          </div>
        }
      >
        <ComparisonsSection />
      </Suspense>

      <section
        aria-label="Monitoring"
        className="border-b border-line pb-8 md:pb-10"
      >
        <p className="font-mono text-label uppercase tracking-[0.2em] text-accent-dim">
          Monitoring
        </p>
        <div className="glass mt-3 p-5">
          <p className="text-sm leading-relaxed text-fg-muted">
            Watch a token for changes — boundary liquidity, price,
            first-24h volume, trade count, new pools. Monitoring on
            the web needs sign-in, which arrives with the Auth0 login;
            it works today in Telegram (
            <a
              href="https://t.me/tailproof_bot"
              target="_blank"
              rel="noreferrer"
              className="text-accent underline-offset-4 hover:underline"
            >
              @tailproof_bot
            </a>
            , <span className="font-mono text-xs">/monitor</span>).
          </p>
          <p className="mt-2">
            <Link
              href="/monitoring"
              className="text-sm text-accent underline-offset-4 hover:underline"
            >
              Open Monitoring →
            </Link>
          </p>
        </div>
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
