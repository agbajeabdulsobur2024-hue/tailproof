import { MonitorView } from "@/components/MonitorView";

/**
 * Monitoring (spec §3.1): subscriptions, observations, events.
 * The view calls the real WS5 backend through the same-origin
 * public API, credentialed by the signed-in session; when the
 * deployment's public surface is disabled or this browser is
 * signed out, it renders the honest gated state instead of data
 * — never a failure, never fake data.
 */
export default async function MonitoringPage({
  searchParams,
}: {
  searchParams: Promise<{ mint?: string }>;
}) {
  const { mint } = await searchParams;
  return (
    <div className="space-y-6">
      <section aria-label="Monitoring">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Monitoring
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-fg-muted">
          You leave. The token changes. Write a watch rule in plain
          words, confirm the strict preview, and Tailproof checks on
          its own — every check logged fired, skipped or gap. Creating
          a rule needs sign-in; the recorded specimen on the judge page
          needs no account. It alerts you; it never trades for you.
        </p>
      </section>
      <MonitorView initialMint={mint ?? null} />
    </div>
  );
}
