"use client";

import { useMemo, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Share2, X } from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { Button, EyebrowLabel } from "./ui/telemetry";
import { buildShareSummary } from "@/lib/share";
import type { Investigation } from "@/lib/types";

/**
 * Share action for a completed investigation (Phase E share-link
 * feature — the Blinks alternative: wallets-blinks-feasibility.md
 * §2.4. Blinks are closed; a Blink cannot express a read-only
 * verdict. The real need is a stable link plus a plain-text
 * summary, both here).
 *
 * Spec §6.1.1: the static SHARE banner is collapsed into a header
 * `Share` button that opens a Radix Dialog containing the shareable
 * report URL, one-click `Copy link`, and the plain-text share
 * summary preview. The summary text itself is shown in the dialog,
 * so it can be read or pasted without clipboard access.
 * - "Copy link": the stable investigation URL, via the existing
 *   CopyButton.
 * - "Copy summary": the plain-text rendering of the verdict object
 *   (lib/share.ts) — classifications and coverage caveats included,
 *   never a safety claim, capped at 1,000 characters.
 * No Blink / Solana Actions code of any kind exists in this file.
 */
export function ShareInvestigation({
  investigation,
  className,
}: {
  investigation: Investigation;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const url = useMemo(() => {
    if (typeof window === "undefined") return "";
    return `${window.location.origin}/investigations/${investigation.investigation_id}`;
  }, [investigation.investigation_id]);

  const summary = useMemo(
    () => buildShareSummary(investigation, url),
    [investigation, url],
  );

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <Button variant="secondary" size="sm" className={className}>
          <Share2 className="h-4 w-4" aria-hidden />
          Share
        </Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/25" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 rounded-[var(--radius-card)] border border-border bg-ground p-5">
          <div className="flex items-start justify-between gap-2">
            <div>
              <Dialog.Title className="text-base font-semibold text-ink">
                Share this investigation
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm leading-relaxed text-muted">
                Share the report as a link, or as a plain-text summary
                for a chat or feed. The summary carries the conclusion,
                why, the main blind spot, coverage limits and the report link
                caveats — it never claims a token is safe.
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Close share dialog"
              >
                <X className="h-4 w-4" aria-hidden />
              </Button>
            </Dialog.Close>
          </div>

          <div className="mt-4 space-y-4">
            <div>
              <EyebrowLabel className="mb-1.5">Report link</EyebrowLabel>
              <div className="flex flex-wrap items-center gap-2">
                <span className="min-w-0 flex-1 truncate font-mono text-xs text-muted">
                  {url || "…"}
                </span>
                <span className="inline-flex items-center gap-1 border border-border px-2 py-1 text-sm text-ink">
                  Copy link
                  <CopyButton value={url} label="Copy investigation link" />
                </span>
              </div>
            </div>

            <div>
              <EyebrowLabel className="mb-1.5">Share summary</EyebrowLabel>
              <pre className="max-h-64 overflow-y-auto border border-border bg-surface p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap text-muted">
                {summary}
              </pre>
              <div className="mt-2">
                <span className="inline-flex items-center gap-1 border border-border px-2 py-1 text-sm text-ink">
                  Copy summary
                  <CopyButton value={summary} label="Copy plain-text summary" />
                </span>
              </div>
            </div>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
