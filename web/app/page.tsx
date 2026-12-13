import { Suspense } from "react";
import Link from "next/link";
import {
  JOB_DEMO_GENERATED_AT,
  JOB_INVESTIGATION_ID,
} from "@/lib/constants";
import { AuthReturnNotice } from "@/components/AuthReturnNotice";
import { MintForm } from "@/components/MintForm";
import { AudienceKpiLabel, AudienceLead, ModeDetail } from "@/components/AudienceMode";
import { RecentInvestigations } from "@/components/RecentInvestigations";
import { SystemStatus } from "@/components/SystemStatus";
import { TourLauncher } from "@/components/TourMount";
import {
  OnboardingGreeting,
  ReplayOnboardingButton,
} from "@/components/Onboarding";
import {
  Button,
  ClassificationPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import { Skeleton } from "@/components/ui/skeleton";
import {
  fetchInvestigationServer,
  fetchRecentServer,
  listComparisonsServer,
} from "@/lib/api";
import { formatUtcShort, shortAddress } from "@/lib/format";
import { deriveGist } from "@/lib/plainLanguage";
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

/** The demo JOB record's conclusion, rendered from the report's
 *  own conclusion object — never hardcoded, so it cannot drift
 *  from the report if the demo record changes. Fetches the
 *  demo JOB investigation server-side (its conclusion is stored
 *  on the record; the API derives one at serve time only for
 *  records predating it); the pill
 *  is conclusion.assessment and the paragraph is
 *  conclusion.summary, verbatim, as on the investigation page
 *  (ReportView). Absence renders nothing — never a fallback
 *  conclusion, never a throw that breaks the page. */
async function SeededJobConclusion() {
  const investigation = await fetchInvestigationServer(
    JOB_INVESTIGATION_ID,
  );
  const conclusion = investigation?.report?.conclusion ?? null;
  if (!conclusion) return null;
  const gist = deriveGist(investigation?.report ?? null);
  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-center gap-2">
        <EyebrowLabel><AudienceKpiLabel label="Conclusion" /></EyebrowLabel>
        <ClassificationPill label={conclusion.assessment} tone="partial" />
      </div>
      {gist ? (
        <div className="mt-2 space-y-1 text-base leading-snug text-ink">
          <p className="font-semibold">{gist.headline}</p>
          <p className="text-sm text-muted">{gist.blindSpots}</p>
          <p className="text-sm text-muted">{gist.nextStep}</p>
        </div>
      ) : null}
      <ModeDetail beginnerSummary="Show the full conclusion — same truth">
        <p className="mt-2 text-base font-semibold leading-snug text-ink">
          {conclusion.summary}
        </p>
      </ModeDetail>
    </div>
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
      className="border-b border-border pb-8 md:pb-10"
    >
      <EyebrowLabel>Recent comparisons</EyebrowLabel>
      {comparisons.length === 0 ? (
        <p className="mt-3 text-sm leading-relaxed text-muted">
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
        <ul className="mt-3 divide-y divide-border border-y border-border">
          {comparisons.map((c) => (
            <li key={c.comparison_id} className="py-3">
              <Link
                href={`/compare?a=${c.slot_a_investigation_id}&b=${c.slot_b_investigation_id}`}
                className="text-sm font-medium text-ink underline-offset-4 hover:text-accent hover:underline"
              >
                {comparisonSlotLabel(c, "a")} vs {comparisonSlotLabel(c, "b")}
              </Link>
              <span className="tabular-data ml-3 text-xs text-faint">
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
 * Home — the overview page. Clean header lives in the AppShell;
 * this page is the landing: evidence pill, hero, replay notice,
 * mint card, the report itself as the hero's proof (a slice of the
 * seeded JOB investigation, same structure and wording as the
 * investigation page), four numbered steps, three central
 * experiences, capability table, recent investigations,
 * recent comparisons, monitoring note, "How to read" disclosure.
 * No hero KPI/stat strip, no fabricated figures. Figures appear
 * only with their classification and window from the backend record
 * (or, in the hero report slice, from the seeded JOB record).
 * Rule 4 (one fact in exactly one place): every JOB figure in the
 * slice appears nowhere else on the page — the old worked-example
 * section is gone (its facts all live in the slice now), the
 * MintForm "Where is its liquidity?" coverage line carries no JOB
 * numbers, and step 02 no longer restates the deployer/creator
 * unknown (the slice's originality finding states it). One
 * exception, by design: the conclusion paragraph is the report's
 * own wording rendered verbatim from the conclusion object, so its
 * figures repeat the KPI grid below — as on the investigation page.
 * Copy is simple, concise English: short sentences, no story.
 *
 * Spec §6.3 (Overview): centered single-column hero (max-w-3xl),
 * direct token address input, quick-launch seeded prototype cards
 * (SurfaceCard with hover border transition), methodology
 * guarantees. Route mapping: "Investigate (/investigate)" is this
 * page's #investigate section — there is no /investigate route —
 * so the spec's Investigate styling is applied to that section
 * below.
 */
export default function Home() {
  return (
    <div className="mx-auto max-w-3xl space-y-8 md:space-y-10">
      {/* M-02: the OIDC callback lands here with ?auth=linked /
          ?auth=error — the notice reads it on this page, so a
          failed login says so instead of landing silently. */}
      <Suspense fallback={null}>
        <AuthReturnNotice />
      </Suspense>
      <section
        id="investigate"
        aria-label="Investigate a token"
        className="scroll-mt-20 border-b border-border pb-8 md:pb-10"
      >
        <p>
          <ClassificationPill
            tone="accent"
            label="Evidence-led · every claim cites its record"
          />
        </p>
        <div className="mt-4 empty:hidden">
          <OnboardingGreeting />
        </div>
        <h1 className="mt-[22px] text-[28px] font-bold leading-[1.2] tracking-[-0.025em] text-ink">
          Check a token
          <br />
          <span className="text-accent">before you trust it.</span>
        </h1>
        <AudienceLead surface="home" className="mt-4 max-w-[34em]" headingClassName="sr-only" />
        <p className="mt-4 flex flex-wrap gap-3 text-sm font-semibold">
          <Link href="/monitoring" className="text-accent underline-offset-4 hover:underline">Watch a token — plain-words rule, strict preview →</Link>
          <Link href="/judge" className="text-accent underline-offset-4 hover:underline">See the recorded watching specimen, no account →</Link>
        </p>

        <div className="mt-4 flex items-center gap-2.5 rounded-[var(--radius-control)] border border-chip-partial-border bg-chip-partial-bg px-3.5 py-2 text-xs text-chip-partial-text">
          <p className="leading-relaxed">
            <b>
              Demo record, not a live investigation.
            </b>{" "}
            The report below is from the genuine JOB investigation
            stored on {JOB_DEMO_GENERATED_AT.slice(0, 10)}{" "}
            (investigation{" "}
            <span className="font-mono text-xs">7d9b7560…ca3cdb</span>,
            generated {JOB_DEMO_GENERATED_AT}). Nothing here is
            current market activity.
          </p>
        </div>

        <SurfaceCard id="tour-mint" className="mt-[34px]">
          <EyebrowLabel><AudienceKpiLabel label="Start — Paste a mint" /></EyebrowLabel>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <EyebrowLabel>Chain</EyebrowLabel>
            <Button variant="surface" size="sm" aria-pressed="true">
              Solana
            </Button>
            <span className="text-xs text-faint">
              Solana is the only chain investigated.
            </span>
          </div>
          <div className="mt-3">
            <MintForm />
          </div>
          <p className="mt-3.5 text-sm leading-relaxed text-muted">
            No account. No wallet connection. No trade execution.
            Tailproof investigates. It never trades. An invalid mint is
            rejected at the input, in plain language. No investigation
            runs on it.
          </p>
        </SurfaceCard>

        {/* The proof: a slice of the actual JOB investigation
            report (demo record, investigation 7d9b7560…ca3cdb),
            in the report's own structure and wording — header,
            the conclusion (assessment + summary, rendered verbatim
            from the report's conclusion object — its figures repeat
            the KPI grid below, as on the investigation page), the four
            KPI figures with their classifications, Verdict +
            Reason, one finding, provenance. It is a slice, not the
            whole report: each figure appears here and nowhere else
            on the page (rule 4, outside the conclusion), so the
            findings that would restate a KPI figure are left out — the full report carries
            them, including the conclusion's main reasons. No new
            headline, no second action: the mint form above stays
            the hero's action. tour-verdict lives on the verdict
            line (it was on the removed worked-example card). */}
        <SurfaceCard className="mt-6 border-l-4 border-l-accent">
          <EyebrowLabel>
            The report — JOB, investigated{" "}
            {JOB_DEMO_GENERATED_AT.slice(0, 10)}
          </EyebrowLabel>
          <p className="mt-2 text-lg font-semibold leading-[1.35] tracking-[-0.015em] text-ink">
            DogWifJob (JOB)
          </p>
          <p className="mt-1 font-mono text-xs leading-relaxed text-faint">
            9Pq7aLAb…HWuypump · ID 7d9b7560…ca3cdb
          </p>
          {/* L1 conclusion block, first in the slice: the D0
              conclusion for the seeded record, rendered from the
              report's own conclusion object (SeededJobConclusion
              above) — assessment pill + summary verbatim, as on the
              investigation page. Its figures repeat the KPI grid
              below: the summary is the report's own wording, and
              rule 4's one-place rule holds for the slice's figures
              outside the conclusion. */}
          <Suspense fallback={null}>
            <SeededJobConclusion />
          </Suspense>
          <div className="mt-4 grid grid-cols-2 gap-x-4 gap-y-5 lg:grid-cols-4">
            <div>
              <EyebrowLabel><AudienceKpiLabel label="Identity" /></EyebrowLabel>
              <p className="tabular-data mt-1 text-[22px] font-semibold leading-[1.2] text-ink">
                MEDIUM
              </p>
              <ClassificationPill
                label="MEDIUM CONFIDENCE"
                tone="partial"
                className="mt-2.5"
              />
            </div>
            <div>
              <EyebrowLabel><AudienceKpiLabel label="Boundary Liquidity" /></EyebrowLabel>
              <p className="tabular-data mt-1 text-[22px] font-semibold leading-[1.2] text-ink">
                $131,859.82
              </p>
              <ClassificationPill
                label="EXACT AT T"
                tone="exact"
                className="mt-2.5"
              />
            </div>
            <div>
              <EyebrowLabel><AudienceKpiLabel label="First-24h Volume" /></EyebrowLabel>
              <p className="tabular-data mt-1 text-[22px] font-semibold leading-[1.2] text-ink">
                $903,181.48
              </p>
              <ClassificationPill
                label="COMPLETE"
                tone="neutral"
                className="mt-2.5"
              />
            </div>
            <div>
              <EyebrowLabel><AudienceKpiLabel label="Pool Coverage" /></EyebrowLabel>
              <p className="tabular-data mt-1 text-[22px] font-semibold leading-[1.2] text-ink">
                1 / 27 pools in the 10 Dec 2026 demo record
              </p>
              <ClassificationPill
                label="16,910 TRADES"
                tone="neutral"
                className="mt-2.5"
              />
            </div>
          </div>
          <hr className="mt-5 border-border" />
          <EyebrowLabel className="mt-4"><AudienceKpiLabel label="Verdict" /></EyebrowLabel>
          <p
            id="tour-verdict"
            className="mt-1 text-base font-semibold leading-snug text-ink sm:text-lg"
          >
            Checks run as described below; no risk conclusion is drawn.
          </p>
          <hr className="mt-4 border-border" />
          <EyebrowLabel className="mt-4"><AudienceKpiLabel label="Reason" /></EyebrowLabel>
          <p className="mt-1 text-sm leading-relaxed text-muted">
            The measured pool figure passed every check, and the token
            identity was checked with medium confidence. That states
            what was checked — it is not a safety claim or a score.
          </p>
          <hr className="mt-5 border-border" />
          <div id="tour-blind-spots" className="mt-4 scroll-mt-24">
            <p className="flex flex-wrap items-center gap-2 text-sm font-semibold leading-[1.35] text-ink">
              Whether this mint is the original token or a copycat
              <ClassificationPill label="UNKNOWN" tone="neutral" />
            </p>
            <p className="mt-1 text-sm leading-relaxed text-muted">
              We still cannot prove whether this is the original JOB
              or a copy, so Tailproof makes no originality claim. The
              creator wallet was identified; the full record is in the
              report below.
            </p>
          </div>
          <p className="mt-4 text-xs leading-relaxed text-faint">
            CoinGecko supplied the stored identity, pool and trading
            data. Solana checked the measured pool money on-chain.
            The sources stay separate, and stored data is never
            presented as live.
          </p>
          <p className="mt-3 text-sm">
            <Link
              href={`/investigations/${JOB_INVESTIGATION_ID}`}
              className="font-mono text-xs text-accent underline-offset-4 hover:underline"
            >
              See the full report →
            </Link>
          </p>
          <p className="mt-2 text-xs leading-relaxed text-faint">
            It is offered as an example, never substituted for your own
            investigation.
          </p>
        </SurfaceCard>

        {/* Steps: a sequence, not four boxes. Plain list rows with a
            hairline rule — the numbers do the work, so no card chrome
            and no hover affordance on elements that are not
            interactive. Body at the spec 14px/1.6 (was 11px). */}
        <ol className="mt-[34px] grid gap-x-6 gap-y-5 sm:grid-cols-2">
          {[
            {
              n: "01",
              title: "Paste a mint",
              id: undefined as string | undefined,
              body: "One address is the whole starting point.",
            },
            {
              n: "02",
              title: "Read the identity",
              id: undefined as string | undefined,
              body: "What this token is, in plain words. Only the mint and its pools.",
            },
            {
              n: "03",
              title: "Check the pools",
              id: undefined as string | undefined,
              body: "Measured pools and only-identified pools, kept apart.",
            },
            {
              n: "04",
              title: "Ask the investigator",
              id: "tour-assistant",
              body: "Answers that cite their evidence. They say when the evidence is not stored.",
            },
          ].map((step) => (
            <li
              key={step.n}
              id={step.id}
              className="border-t border-border pt-4"
            >
              <p className="tabular-data font-mono text-xs font-medium text-accent">
                {step.n}
              </p>
              <p className="mt-2 text-sm font-semibold leading-[1.35] text-ink">
                {step.title}
              </p>
              <p className="mt-1 text-sm leading-[1.6] text-muted">
                {step.body}
              </p>
            </li>
          ))}
        </ol>
      </section>

      <section
        aria-label="Three central experiences"
        className="border-b border-border pb-8 md:pb-10"
      >
        <EyebrowLabel>Three central experiences</EyebrowLabel>
        <h2 className="mt-3 text-lg font-semibold leading-[1.35] tracking-[-0.015em] text-ink">
          Understand the token. Investigate the participants. Verify the
          findings.
        </h2>
        {/* The three experiences are a statement, not three boxes:
            plain editorial columns separated by hairlines, at the
            spec 14px/1.6 body size (was 17px titles / 15px body in
            uniform SurfaceCards with a hover border that implied
            they were clickable — they are not). */}
        <div className="mt-6 grid gap-6 md:grid-cols-3 md:gap-0 md:divide-x md:divide-border">
          {[
            {
              title: "Understand the token",
              body: "What this token is, where it trades, and how much liquidity and trading was measured. Each finding is in plain language, with its classification and its limit attached.",
            },
            {
              title: "Investigate the participants",
              body: "Pools, holders and wallets, followed as far as the evidence goes. Where the evidence stops, the screen says so. It never draws a picture of data that was never retrieved.",
            },
            {
              title: "Verify the findings",
              body: "Every finding carries its evidence reference and classification. Open the record — the pool address, the measurement rule, the stored evidence file — and check it yourself.",
            },
          ].map((card) => (
            <div
              key={card.title}
              className="border-t border-border pt-6 first:border-t-0 first:pt-0 md:border-t-0 md:px-6 md:pt-0 md:first:pl-0 md:last:pr-0"
            >
              <h3 className="text-sm font-semibold leading-[1.35] text-ink">
                {card.title}
              </h3>
              <p className="mt-1 text-sm leading-[1.6] text-muted">
                {card.body}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section
        id="tour-evidence"
        aria-label="What this investigation can and cannot answer"
        className="border-b border-border pb-8 md:pb-10"
      >
        <EyebrowLabel>What this investigation can and cannot answer</EyebrowLabel>
        <h2 className="mt-3 text-lg font-semibold leading-[1.35] tracking-[-0.015em] text-ink">
          Honest coverage, stated up front.
        </h2>
        <AudienceLead surface="classifications" className="mt-3" headingClassName="sr-only" />
        <ModeDetail beginnerSummary="Show the full capability table — same facts">
        <div className="overflow-x-auto">
        <table className="mt-4 w-full border-y border-border text-sm">
          <caption className="sr-only">
            Capability and source for each thing an investigation covers
          </caption>
          <thead>
            <tr className="border-b border-border text-left font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint">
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
          <tbody className="divide-y divide-border">
            {[
              {
                capability: "Pool identification",
                status: { label: "Supported", tone: "exact" as const },
                source:
                  "CoinGecko found the pools; GeckoTerminal cross-checks them. A search can miss pools.",
              },
              {
                capability: "Boundary liquidity (one pool)",
                status: { label: "Partial", tone: "partial" as const },
                source:
                  "Solana on-chain measurement of that one pool",
              },
              {
                capability: "First-24h trading volume",
                status: { label: "Supported", tone: "exact" as const },
                source:
                  "CoinGecko trade page — window complete (16,910 trades)",
              },
              {
                capability: "Price history",
                status: { label: "Partial", tone: "partial" as const },
                source:
                  "GeckoTerminal hourly candles (PumpSwap) · CoinGecko (Raydium) — third-party data, not independently verified",
              },
              {
                capability: "Holder distribution",
                status: { label: "Partial", tone: "partial" as const },
                source:
                  "On-chain (Helius RPC) — top 20 accounts, supply, authorities; holder count 2,858",
              },
              {
                capability: "Wallet relationships",
                status: { label: "Partial", tone: "partial" as const },
                source:
                  "On-chain transfer trace — 26 transfers across 2 traced wallets",
              },
            ].map((row) => (
              <tr key={row.capability}>
                <td className="py-2.5 pr-3 font-medium text-ink">
                  {row.capability}
                </td>
                <td className="py-2.5 pr-3 whitespace-nowrap">
                  <ClassificationPill
                    label={row.status.label}
                    tone={row.status.tone}
                  />
                </td>
                <td className="py-2.5 text-xs text-faint">
                  {row.source}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
        </ModeDetail>
        <p className="mt-3 text-sm leading-relaxed text-muted">
          Not shown in an investigation report, by design: exchange
          flows, Smart Money labels, PnL, risk scores or a safety
          conclusion. The report does not present a live price as a
          finding; watch rules can still alert on measured price
          changes. Pool reserve is unreliable and is never liquidity.
        </p>
      </section>

      <section
        id="tour-history"
        aria-label="Recent investigations"
        className="border-b border-border pb-8 md:pb-10"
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
            className="space-y-2 border-b border-border pb-8 md:pb-10"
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
        id="tour-monitoring"
        aria-label="Monitoring"
        className="scroll-mt-24 border-b border-border pb-8 md:pb-10"
      >
        <EyebrowLabel>Monitoring</EyebrowLabel>
        {/* Monitoring, split into its two destinations: one row per
            channel, each with its own one-line scope and its own
            link. Was a single wall of text in a plain SurfaceCard. */}
        <SurfaceCard className="mt-3">
          <ul className="divide-y divide-border">
            <li className="flex flex-col gap-1 pb-4 sm:flex-row sm:items-baseline sm:justify-between sm:gap-6">
              <div>
                <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint">
                  Web
                </p>
                <p className="mt-1 text-sm leading-[1.6] text-muted">
                  Write a watch rule in plain words, confirm the strict
                  preview, and Tailproof checks on its own — every check
                  logged fired, skipped or gap. Creating your own rule
                  needs sign-in. It alerts you; it never trades for you.
                  No account? See the recorded specimen on the judge page.
                </p>
              </div>
              <Link
                href="/monitoring"
                className="shrink-0 text-sm font-medium text-accent underline-offset-4 hover:underline"
              >
                Open Watching →
              </Link>
            </li>
            <li className="flex flex-col gap-1 pt-4 sm:flex-row sm:items-baseline sm:justify-between sm:gap-6">
              <div>
                <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint">
                  Telegram
                </p>
                <p className="mt-1 text-sm leading-[1.6] text-muted">
                  Plain-words rules are created on the web for now;
                  alerts can also arrive in Telegram if your account is
                  linked. Manual watches work in Telegram (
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
              </div>
              <a
                href="https://t.me/tailproof_bot"
                target="_blank"
                rel="noreferrer"
                className="shrink-0 text-sm font-medium text-accent underline-offset-4 hover:underline"
              >
                Open Telegram →
              </a>
            </li>
          </ul>
        </SurfaceCard>
      </section>

      <section
        aria-label="System status"
        className="border-b border-border pb-8 md:pb-10"
      >
        <EyebrowLabel>System status</EyebrowLabel>
        <div className="mt-3">
          <SystemStatus />
        </div>
      </section>

      <section id="about" aria-label="About Tailproof" className="scroll-mt-20">
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
          <p className="text-lg font-semibold leading-[1.35] tracking-[-0.015em] text-ink">
            New here? Take the tour.
          </p>
          <span className="flex flex-wrap gap-2">
          <Suspense fallback={null}>
            <ReplayOnboardingButton
              label="Replay the welcome"
              className="inline-flex min-h-11 items-center justify-center rounded-[var(--radius-control)] border border-border-strong bg-surface px-4 py-2 text-sm font-medium text-ink transition-[background-color,transform] duration-[160ms] ease-out-strong hover:bg-surface-hover active:scale-[0.97] motion-reduce:active:scale-100"
            />
          </Suspense>
          <TourLauncher
            tour="home"
            label="Take the tour"
            className="inline-flex min-h-11 items-center justify-center rounded-[var(--radius-control)] border border-border-strong bg-surface px-4 py-2 text-sm font-medium text-ink transition-[background-color,transform] duration-[160ms] ease-out-strong hover:bg-surface-hover active:scale-[0.97] motion-reduce:active:scale-100"
          />
          </span>
        </div>
        <details className="group mt-5 border-t border-border pt-5">
          <summary className="cursor-pointer list-none text-lg font-semibold leading-[1.35] tracking-[-0.015em] marker:hidden">
            <span className="inline-flex items-center gap-2">
              How to read a Tailproof report
              <span
                aria-hidden
                className="text-faint transition-transform duration-[200ms] ease-out-strong group-open:rotate-90 motion-reduce:transition-none"
              >
                ›
              </span>
            </span>
          </summary>
          <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
            <li>
              <strong className="text-ink">INSUFFICIENT EVIDENCE</strong> is
              the verdict when identity is unresolved or low, required
              evidence is missing, a retrieval failed, or any liquidity
              measurement is not EXACT. It is about the evidence. It is
              not a risk rating.
            </li>
            <li>
              <strong className="text-ink">CURRENT</strong> figures are pool
              state at check time, never history.{" "}
              <strong className="text-ink">PARTIAL</strong> volume is a lower
              bound, never the window total. Missing data is shown as
              unknown, never zero.
            </li>
            <li>
              Stored evidence files carry fingerprints. Verify checks
              those files have not changed since they were stored; it
              is an internal consistency check, not independent proof
              that the original data was correct.
            </li>
            <li>
              Nothing here is a safety claim.
              Absence of suspicious activity is not evidence a token is
              safe. No numeric score is ever shown.
            </li>
          </ul>
        </details>
      </section>
    </div>
  );
}
