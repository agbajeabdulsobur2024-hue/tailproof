import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { CopyButton } from "@/components/CopyButton";
import { ClassificationPill } from "@/components/ui/telemetry";
import { serverApiBase } from "@/lib/api";
import type { RawPayloadCitationData } from "@/lib/citations";
import { formatUtc, truncateHash } from "@/lib/format";

/**
 * Raw-payload viewer (insight 05): one stored evidence file,
 * opened from its citation.
 *
 * Server component: fetches the raw bytes from the backend
 * directly (serverApiBase, no browser-to-backend call) plus the
 * citation metadata for the same file, and renders the payload
 * verbatim in a scrollable <pre> — never reformatted, never
 * summarised. A file the backend cannot serve (unknown
 * investigation, unknown file) is a 404, not an empty viewer.
 * A citation whose payload is missing links here only when the
 * backend serves it; otherwise the citation row itself states
 * the gap.
 */

export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string; filename: string }>;
}): Promise<Metadata> {
  const { filename } = await params;
  return { title: `Tailproof — raw payload ${decodeURIComponent(filename)}` };
}

async function fetchCitation(
  id: string,
  filename: string,
): Promise<RawPayloadCitationData | null> {
  try {
    const res = await fetch(
      `${serverApiBase()}/api/investigations/${encodeURIComponent(id)}/citations`,
      { cache: "no-store" },
    );
    if (!res.ok) return null;
    const citations = (await res.json()) as RawPayloadCitationData[];
    return (
      citations.find((c) => c.filename === filename) ?? null
    );
  } catch {
    return null;
  }
}

export default function RawPayloadPage({
  params,
}: {
  params: Promise<{ id: string; filename: string }>;
}) {
  // The payload is fetched live from the backend per request, so
  // the data access stays behind a Suspense boundary (the pattern
  // web/app/investigations/[id]/page.tsx uses) instead of blocking
  // prerendering. `export const dynamic` is not compatible with
  // the repo's `cacheComponents: true`.
  return (
    <Suspense
      fallback={
        <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
          <p className="text-sm text-fg-muted">Loading raw payload…</p>
        </main>
      }
    >
      <RawPayloadInner params={params} />
    </Suspense>
  );
}

async function RawPayloadInner({
  params,
}: {
  params: Promise<{ id: string; filename: string }>;
}) {
  const { id, filename: encoded } = await params;
  const filename = decodeURIComponent(encoded);
  const res = await fetch(
    `${serverApiBase()}/api/investigations/${encodeURIComponent(id)}/evidence/${encodeURIComponent(filename)}`,
    { cache: "no-store" },
  );
  if (!res.ok) notFound();
  const raw = await res.text();
  const sha256 = res.headers.get("X-Tailproof-Sha256");
  const storedAt = res.headers.get("X-Tailproof-Stored-At");
  const citation = await fetchCitation(id, filename);

  return (
    <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
      <p className="text-xs font-medium text-fg-faint">
        <Link
          href={`/investigations/${encodeURIComponent(id)}#evidence`}
          className="text-accent underline-offset-4 hover:underline"
        >
          ← Back to investigation evidence
        </Link>
      </p>
      <h1 className="mt-4 text-xl font-bold tracking-tight text-fg sm:text-2xl">
        Raw payload
      </h1>
      <p className="mt-1 font-mono text-xs break-all text-fg-muted">
        {filename}
      </p>
      <p className="mt-3">
        <ClassificationPill label="Stored payload" tone="exact" />
      </p>

      <dl className="mt-4 space-y-1.5 rounded-[var(--radius-card)] border border-line bg-surface p-4 text-xs">
        {citation?.endpoint_url ? (
          <div className="flex flex-wrap gap-x-1.5">
            <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
              Endpoint
            </dt>
            <dd>
              <a
                href={citation.endpoint_url}
                target="_blank"
                rel="noreferrer"
                className="font-mono break-all text-accent underline-offset-4 hover:underline"
              >
                {citation.endpoint_url}
              </a>
            </dd>
          </div>
        ) : (
          <div className="flex flex-wrap gap-x-1.5">
            <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
              Source
            </dt>
            <dd className="text-fg-muted">
              {citation?.source ?? "stored evidence file"}
            </dd>
          </div>
        )}
        {(storedAt ?? citation?.timestamp_utc) ? (
          <div className="flex flex-wrap gap-x-1.5">
            <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
              Stored
            </dt>
            <dd className="tabular-data font-mono text-fg-muted">
              {formatUtc(storedAt ?? citation?.timestamp_utc)}
              {typeof citation?.size_bytes === "number" &&
                ` · ${citation.size_bytes.toLocaleString("en-US")} bytes`}
            </dd>
          </div>
        ) : null}
        {sha256 ? (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
              SHA-256
            </dt>
            <dd
              className="tabular-data font-mono break-all text-fg-muted"
              title={sha256}
            >
              {truncateHash(sha256)}
            </dd>
            <CopyButton value={sha256} label="Copy full SHA-256" />
          </div>
        ) : null}
        {citation?.note ? (
          <div className="flex flex-wrap gap-x-1.5">
            <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
              Note
            </dt>
            <dd className="text-fg-muted">{citation.note}</dd>
          </div>
        ) : null}
      </dl>

      <pre className="tabular-data mt-4 max-h-[70vh] overflow-auto rounded-[var(--radius-card)] border border-line bg-surface p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-fg-muted break-all">
        {raw}
      </pre>
      <p className="mt-3 text-xs leading-relaxed text-fg-faint">
        The payload above is served verbatim from the investigation’s
        write-once evidence store. Its SHA-256 is shown in the header;
        a file whose hash does not match its ledger entry is never
        served.
      </p>
    </main>
  );
}
