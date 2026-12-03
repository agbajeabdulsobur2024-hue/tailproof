import { Suspense } from "react";
import { ArrowDownRight, ArrowUpRight, Fingerprint, Layers3, Waves, ScanSearch, CircleHelp, ShieldCheck, Clock3 } from "lucide-react";
import { MintForm } from "@/components/MintForm";
import { RecentInvestigations } from "@/components/RecentInvestigations";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchRecentServer } from "@/lib/api";

async function RecentSection() {
  const recent = await fetchRecentServer(10);
  return <RecentInvestigations items={recent} unavailable={recent === null} />;
}

const RESEARCH_AREAS = [
  { n: "01", title: "Token identity", desc: "Resolve the mint and distinguish what is known from what remains uncertain.", icon: Fingerprint, tag: "IDENTITY" },
  { n: "02", title: "Market activity", desc: "Review available volume and transaction behaviour, with coverage limits visible.", icon: Waves, tag: "MARKET" },
  { n: "03", title: "Pool discovery", desc: "See discovered pools and which candidates can be measured.", icon: Layers3, tag: "VENUES" },
  { n: "04", title: "Liquidity evidence", desc: "Inspect boundary measurements, transaction walks and source records.", icon: ScanSearch, tag: "MEASUREMENT" },
];

export default function Home() {
  return (
    <div className="space-y-16 md:space-y-20">
      <section aria-label="Start an investigation" className="relative">
        <div className="mb-7 flex flex-wrap items-center gap-2 text-[10px] font-medium uppercase tracking-[.2em] text-fg-faint">
          <span className="text-accent">Research desk</span><span className="text-line-strong">/</span><span>Solana mainnet</span>
          <span className="ml-auto inline-flex items-center gap-2 rounded-full border border-line px-2.5 py-1 tracking-[.12em] text-fg-muted">
            <span className="size-1.5 rounded-full bg-accent" /> EVIDENCE-LED
          </span>
        </div>

        <div className="grid gap-9 xl:grid-cols-[minmax(0,1fr)_260px] xl:items-end">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[.2em] text-accent">Look closer. Know what holds up.</p>
            <h1 className="mt-4 max-w-[850px] text-[clamp(2.7rem,6.2vw,5.6rem)] font-medium leading-[.99] tracking-[-.065em]">
              Every token has<br className="hidden sm:block" /> a story. <span className="text-fg-muted">Follow the evidence.</span>
            </h1>
            <p className="mt-6 max-w-[620px] text-[15px] leading-[1.8] text-fg-muted md:text-base">
              Investigate a Solana token across identity, market activity, pools and liquidity. See what the data establishes — and where it stops.
            </p>
          </div>
          <aside className="hidden border-l border-line pl-5 pb-1 xl:block">
            <p className="text-[9px] uppercase tracking-[.2em] text-fg-faint">The Tailproof standard</p>
            <p className="mt-3 text-[13px] leading-[1.8] text-fg-muted">No invented certainty.<br />No missing data treated as zero.<br />No verdict without evidence.</p>
          </aside>
        </div>

        <div className="mt-10 max-w-[920px] border-y border-line bg-gradient-to-r from-surface/90 to-transparent px-4 py-5 sm:px-6 sm:py-7">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div>
              <p className="text-[10px] uppercase tracking-[.18em] text-fg-faint">Start with a mint</p>
              <p className="mt-1 text-sm text-fg-muted">One address. A structured investigation.</p>
            </div>
            <span className="hidden items-center gap-1.5 text-[10px] text-fg-faint sm:inline-flex"><ShieldCheck className="size-3.5 text-accent" aria-hidden /> No wallet connection</span>
          </div>
          <MintForm />
        </div>
      </section>

      <section aria-label="Investigation workflow">
        <div className="mb-5 flex items-end justify-between gap-4">
          <div>
            <p className="text-[10px] uppercase tracking-[.2em] text-fg-faint">Inside an investigation</p>
            <h2 className="mt-2 text-2xl font-medium tracking-[-.04em] sm:text-[30px]">Four connected lines of inquiry</h2>
          </div>
          <span className="hidden text-[10px] uppercase tracking-[.16em] text-fg-faint sm:block">01 — 04</span>
        </div>
        <div className="grid overflow-hidden border-y border-line sm:grid-cols-2 xl:grid-cols-4">
          {RESEARCH_AREAS.map(({ n, title, desc, icon: Icon, tag }, i) => (
            <article key={n} className={`group relative min-w-0 py-5 sm:px-5 sm:py-6 ${i % 2 ? "sm:border-l sm:border-line" : ""} ${i >= 2 ? "sm:border-t sm:border-line xl:border-t-0" : ""} ${i > 0 && i < 2 ? "sm:border-t-0" : ""} xl:border-t-0 xl:border-l xl:first:border-l-0`}>
              <div className="flex items-center justify-between">
                <span className="font-mono text-[10px] text-fg-faint">{n}</span>
                <Icon className="size-[17px] text-accent/80" aria-hidden />
              </div>
              <p className="mt-6 text-[9px] uppercase tracking-[.17em] text-fg-faint">{tag}</p>
              <h3 className="mt-2 text-[15px] font-medium tracking-[-.02em]">{title}</h3>
              <p className="mt-2 max-w-[260px] text-[12px] leading-[1.75] text-fg-muted">{desc}</p>
              <ArrowUpRight className="absolute bottom-5 right-5 size-4 text-fg-faint opacity-0 transition-all group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:opacity-100" aria-hidden />
            </article>
          ))}
        </div>
      </section>

      <section className="grid gap-8 border-t border-line pt-8 lg:grid-cols-[1fr_1fr]" aria-label="Evidence principles">
        <div>
          <p className="text-[10px] uppercase tracking-[.2em] text-fg-faint">How to read the research</p>
          <h2 className="mt-2 max-w-lg text-2xl font-medium leading-tight tracking-[-.04em] sm:text-[30px]">A finding is only as useful as the evidence behind it.</h2>
          <p className="mt-3 max-w-xl text-sm leading-[1.8] text-fg-muted">Tailproof separates verified facts, observed data, inferences and unknowns. Each report shows its source material so you can inspect the reasoning yourself.</p>
          <a href="#about" className="mt-4 inline-flex items-center gap-2 text-xs text-accent hover:underline">Read the methodology <ArrowDownRight className="size-3.5" aria-hidden /></a>
        </div>
        <div className="grid grid-cols-2 gap-px border border-line bg-line">
          {[
            ["VERIFIED", "Directly supported by source evidence."],
            ["OBSERVED", "Reported by an identified data source."],
            ["INFERRED", "An interpretation, not a confirmed fact."],
            ["UNKNOWN", "Not established by available evidence."],
          ].map(([label, desc]) => (
            <div key={label} className="bg-surface p-4 sm:p-5">
              <p className={`text-[10px] font-semibold tracking-[.16em] ${label === "VERIFIED" ? "text-accent" : label === "OBSERVED" ? "text-info" : label === "INFERRED" ? "text-warn" : "text-fg-faint"}`}>{label}</p>
              <p className="mt-2 text-[11px] leading-[1.7] text-fg-muted">{desc}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="recent" className="scroll-mt-24 border-t border-line pt-8">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-[10px] uppercase tracking-[.2em] text-fg-faint">Your workspace</p>
            <h2 className="mt-2 text-2xl font-medium tracking-[-.04em]">Research history</h2>
          </div>
          <span className="inline-flex items-center gap-1.5 text-[10px] text-fg-faint"><Clock3 className="size-3.5" aria-hidden /> Past investigations</span>
        </div>
        <Suspense fallback={<div className="space-y-2" aria-label="Loading research history"><Skeleton className="h-12 w-full" /><Skeleton className="h-12 w-full" /></div>}>
          <RecentSection />
        </Suspense>
      </section>

      <section id="about" className="scroll-mt-24 border-t border-line pt-8" aria-label="Methodology">
        <div className="grid gap-6 md:grid-cols-[.7fr_1.3fr]">
          <div>
            <p className="text-[10px] uppercase tracking-[.2em] text-fg-faint">Methodology / 001</p>
            <h2 className="mt-2 text-2xl font-medium tracking-[-.04em]">What Tailproof can — and cannot — say.</h2>
          </div>
          <div className="max-w-3xl">
            <p className="text-sm leading-[1.8] text-fg-muted">Reports describe the evidence available at investigation time. They do not predict price, certify safety or validate a trading signal.</p>
            <ul className="mt-5 space-y-3 border-t border-line pt-4 text-[13px] leading-[1.8] text-fg-muted">
              <li className="flex gap-3"><CircleHelp className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden /><span><strong className="text-fg">INSUFFICIENT EVIDENCE</strong> means required evidence is missing, unresolved or not measured exactly. It is not a risk rating.</span></li>
              <li className="flex gap-3"><CircleHelp className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden /><span><strong className="text-fg">CURRENT</strong> figures describe pool state at check time. <strong className="text-fg">PARTIAL</strong> volume is a lower bound, not a complete window total.</span></li>
              <li className="flex gap-3"><CircleHelp className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden /><span>Missing data remains unknown, never zero. No token is labelled safe because a check found no issue.</span></li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}
