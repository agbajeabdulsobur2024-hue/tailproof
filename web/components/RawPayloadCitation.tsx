"use client";

import { useState } from "react";
import Link from "next/link";
import { ExternalLink, FileJson, FileWarning } from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { ClassificationPill } from "@/components/ui/telemetry";
import {
  citationAnchorId,
  rawPayloadApiUrl,
  rawPayloadPageUrl,
  type RawPayloadCitationData,
} from "@/lib/citations";
import { formatUtc, truncateHash } from "@/lib/format";

/**
 * Raw-payload citation (insight 05) — one clickable citation to
 * a stored raw payload, read from the existing evidence ledger.
 *
 * Resolved: endpoint URL (when the payload records one), UTC
 * timestamp, payload hash (truncated, full via copy), raw JSON
 * excerpt behind a disclosure, and links that open the raw
 * payload (same-origin API URL, new tab) and the in-app viewer.
 * The row carries `id="evidence-<filename>"` so a citation link
 * scrolls to it.
 *
 * Missing (`missing` / `missing_file` / `hash_mismatch`): the gap
 * is shown with its reason, never hidden — a claim whose payload
 * was never stored stays visible as a missing citation.
 *
 * Precision Paper & Ink: 12px card radius, hairline borders,
 * stone surface, tabular mono figures, single accent; no score,
 * no verdict, no safe/scam language anywhere.
 */
export function RawPayloadCitation({
  citation,
  investigationId,
}: {
  citation: RawPayloadCitationData;
  investigationId: string;
}) {
  const [showFullHash, setShowFullHash] = useState(false);
  const resolved = citation.status === "resolved";
  const displayHash =
    citation.sha256 == null
      ? null
      : showFullHash
        ? citation.sha256
        : truncateHash(citation.sha256);

  return (
    <li
      id={citationAnchorId(citation.filename)}
      className="scroll-mt-24 rounded-[var(--radius-card)] border border-line bg-surface p-3 sm:p-4"
    >
      <p className="flex flex-wrap items-start gap-2">
        {resolved ? (
          <FileJson
            className="mt-0.5 size-4 shrink-0 text-fg-faint"
            aria-hidden
          />
        ) : (
          <FileWarning
            className="mt-0.5 size-4 shrink-0 text-chip-partial-text"
            aria-hidden
          />
        )}
        <span className="min-w-0 flex-1 font-mono text-xs break-all text-fg">
          {citation.filename}
        </span>
        <ClassificationPill
          label={resolved ? "Stored payload" : "Missing payload"}
          tone={resolved ? "exact" : "partial"}
        />
      </p>

      {citation.note ? (
        <p className="mt-1.5 pl-6 text-xs leading-relaxed text-fg-muted">
          {citation.note}
        </p>
      ) : null}

      {!resolved && citation.reason ? (
        <p className="mt-1.5 pl-6 text-xs leading-relaxed text-chip-partial-text">
          {citation.reason}
        </p>
      ) : null}

      <dl className="mt-2 space-y-1 pl-6 text-xs">
        <div className="flex flex-wrap gap-x-1.5">
          <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
            Source
          </dt>
          <dd className="text-fg-muted">
            {citation.endpoint_url ? (
              <a
                href={citation.endpoint_url}
                target="_blank"
                rel="noreferrer"
                className="font-mono break-all text-accent underline-offset-4 hover:underline"
              >
                {citation.endpoint_url}
                <ExternalLink
                  className="ml-1 inline size-3"
                  aria-hidden
                />
              </a>
            ) : (
              <span>{citation.source ?? "stored evidence file"}</span>
            )}
          </dd>
        </div>
        {citation.timestamp_utc ? (
          <div className="flex flex-wrap gap-x-1.5">
            <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
              Stored
            </dt>
            <dd className="tabular-data font-mono text-fg-muted">
              {formatUtc(citation.timestamp_utc)}
              {typeof citation.size_bytes === "number" &&
                ` · ${citation.size_bytes.toLocaleString("en-US")} bytes`}
            </dd>
          </div>
        ) : null}
        {citation.sha256 ? (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <dt className="font-mono text-[11px] tracking-widest text-fg-faint uppercase">
              SHA-256
            </dt>
            <dd
              className="tabular-data font-mono break-all text-fg-muted"
              title={citation.sha256}
            >
              {displayHash}
            </dd>
            <CopyButton value={citation.sha256} label="Copy full SHA-256" />
            <button
              type="button"
              onClick={() => setShowFullHash((v) => !v)}
              aria-expanded={showFullHash}
              className="font-mono text-[11px] tracking-widest text-accent uppercase underline-offset-4 hover:underline"
            >
              {showFullHash ? "Hide full hash" : "Show full hash"}
            </button>
          </div>
        ) : null}
      </dl>

      {resolved && citation.excerpt ? (
        <details className="mt-2.5 pl-6">
          <summary className="cursor-pointer text-xs font-medium text-accent underline-offset-4 hover:underline">
            Show raw JSON excerpt
            {citation.excerpt.truncated
              ? ` (first ${citation.excerpt.text.length.toLocaleString("en-US")} of ${citation.excerpt.total_chars.toLocaleString("en-US")} characters)`
              : ""}
          </summary>
          <pre className="tabular-data mt-2 max-h-64 overflow-auto rounded-[var(--radius-control)] border border-line bg-ground p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-fg-muted break-all">
            {citation.excerpt.text}
          </pre>
        </details>
      ) : null}

      {resolved ? (
        /* DESIGN.md rule 5: one row per destination, each with
           its own scope line and link. */
        <div className="mt-2.5 space-y-1 pl-6 text-xs">
          <p>
            <span className="text-fg-faint">
              Raw JSON — the stored payload bytes, in a new tab:{" "}
            </span>
            <a
              href={rawPayloadApiUrl(investigationId, citation.filename)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 font-medium text-accent underline-offset-4 hover:underline"
            >
              Open raw payload
              <ExternalLink className="size-3" aria-hidden />
            </a>
          </p>
          <p>
            <span className="text-fg-faint">
              In-app viewer — the same payload with its citation:{" "}
            </span>
            <Link
              href={rawPayloadPageUrl(investigationId, citation.filename)}
              className="font-medium text-accent underline-offset-4 hover:underline"
            >
              View in app →
            </Link>
          </p>
        </div>
      ) : null}
    </li>
  );
}
