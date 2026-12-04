"use client";

import { useMemo } from "react";
import { CopyButton } from "@/components/CopyButton";
import { buildShareSummary } from "@/lib/share";
import type { Investigation } from "@/lib/types";

/**
 * Share action for a completed investigation (Phase E share-link
 * feature — the Blinks alternative: wallets-blinks-feasibility.md
 * §2.4. Blinks are closed; a Blink cannot express a read-only
 * verdict. The real need is a stable link plus a plain-text
 * summary, both here).
 *
 * - "Copy link": the stable investigation URL, via the existing
 *   CopyButton.
 * - "Copy summary": the plain-text rendering of the verdict object
 *   (lib/share.ts) — classifications and coverage caveats included,
 *   never a safety claim, capped at 1,000 characters.
 * - The summary text itself is shown one tap away in a <details>,
 *   so it can be read or pasted without clipboard access.
 * No Blink / Solana Actions code of any kind exists in this file.
 */
export function ShareInvestigation({
  investigation,
}: {
  investigation: Investigation;
}) {
  const url = useMemo(() => {
    if (typeof window === "undefined") return "";
    return `${window.location.origin}/investigations/${investigation.investigation_id}`;
  }, [investigation.investigation_id]);

  const summary = useMemo(
    () => buildShareSummary(investigation, url),
    [investigation, url],
  );

  if (!url) return null;

  return (
    <section
      aria-label="Share this investigation"
      className="border border-line bg-surface p-4"
    >
      <h2 className="font-mono text-label tracking-widest text-fg-faint uppercase">
        Share
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        Share the report as a link, or as a plain-text summary for a
        chat or feed. The summary carries the verdict, its reason, the
        classifications, and the coverage caveats — it never claims a
        token is safe.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 border border-line-strong px-2 py-1 text-sm text-fg">
          Copy link
          <CopyButton value={url} label="Copy investigation link" />
        </span>
        <span className="inline-flex items-center gap-1 border border-line-strong px-2 py-1 text-sm text-fg">
          Copy summary
          <CopyButton value={summary} label="Copy plain-text summary" />
        </span>
      </div>
      <details className="group mt-3">
        <summary className="cursor-pointer list-none text-sm text-accent underline-offset-4 hover:underline marker:hidden">
          Read the share summary
          <span
            aria-hidden
            className="ml-1 inline-block text-fg-faint transition-transform group-open:rotate-90"
          >
            ›
          </span>
        </summary>
        <pre className="mt-2 overflow-x-auto border border-line bg-surface-2 p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap text-fg-muted">
          {summary}
        </pre>
      </details>
    </section>
  );
}
