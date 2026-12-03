"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Loader2, MessageSquareText } from "lucide-react";
import Link from "next/link";
import { AssistantPanel } from "@/components/AssistantPanel";
import { ReportHeader, ReportView } from "@/components/ReportView";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchInvestigation, startInvestigation } from "@/lib/api";
import type { Investigation } from "@/lib/types";
import { formatUtc, shortAddress } from "@/lib/format";
import { cn } from "@/lib/utils";

const POLL_MS = 2500;

const RUNNING_NOTE =
  "A live investigation takes about 25 seconds. The engine works through identity, market, liquidity, and classification; this page updates automatically when the report lands.";

/**
 * Screen B — token investigation report — with Screen C (assistant)
 * alongside.
 *
 * ONE AssistantPanel instance: below lg it is a right-hand sheet
 * (opened by the floating button, closed by its own X), at lg+ it
 * is the persistent side panel in the grid. The switch is pure CSS,
 * so the transcript and session survive a breakpoint change.
 */
export default function InvestigationPage({ id }: { id: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialQuestion = searchParams.get("q");
  const [inv, setInv] = useState<Investigation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [assistantOpen, setAssistantOpen] = useState(
    searchParams.get("assistant") === "1",
  );
  // Dismissed at lg+: the close control in the panel header hides
  // the panel at desktop widths too. Distinct from assistantOpen
  // (the mobile sheet): the resting state is panel VISIBLE at lg
  // (CSS) and sheet closed below lg, so a single boolean cannot
  // express "closed the panel at lg" without also changing the
  // resting state. Reopening clears both flags.
  const [panelDismissed, setPanelDismissed] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(async (investigationId: string) => {
    try {
      const record = await fetchInvestigation(investigationId);
      setInv(record);
      setError(null);
      return record.status;
    } catch {
      // Plain language only (audit A7): no backend detail or HTTP
      // status reaches the user; the load error is one fixed
      // sentence.
      setError(
        "That investigation couldn't be loaded. The link may be wrong, or the investigation may no longer be available. Try again, or start a new investigation.",
      );
      return "error";
    }
  }, []);

  useEffect(() => {
    let stopped = false;
    async function startPolling() {
      const status = await load(id);
      if (stopped || status !== "running") return;
      pollRef.current = setInterval(async () => {
        const s = await load(id);
        if (s !== "running" && pollRef.current) {
          clearInterval(pollRef.current);
        }
      }, POLL_MS);
    }
    startPolling();
    return () => {
      stopped = true;
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [id, load]);

  const ready = inv?.status === "completed" || inv?.status === "failed";
  const identity = inv?.report?.identity;
  const tokenName = identity?.name ?? "Unknown token";
  const tokenSymbol = identity?.symbol;

  /** Retry a failed investigation as a NEW record for the same mint.

    Recovery (P0, 3 Dec 2026): a failed or timed-out run ends in a
    truthful terminal state, and the user can retry without
    creating an inconsistent record — the retry starts a fresh
    investigation and navigates to it; the failed record stays in
    Recent with its own status and error, never mutated. */
  async function retryInvestigation() {
    if (!inv || retrying) return;
    setRetrying(true);
    setError(null);
    try {
      const res = await startInvestigation(inv.mint, inv.pool ?? null);
      router.push(`/investigations/${res.investigation_id}`);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not retry this investigation.",
      );
      setRetrying(false);
    }
  }

  return (
    <div className="space-y-4">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 text-sm text-fg-muted transition-colors hover:text-fg"
      >
        <ArrowLeft className="size-4" aria-hidden />
        New investigation
      </Link>

      {inv && inv.investigation_id.startsWith("demo-") && (
        <div
          className="rounded-md border border-warn/40 bg-warn/10 px-4 py-3"
          role="note"
        >
          <p className="text-sm font-medium text-warn">
            Demo record — seeded locally from the JOB reference data
          </p>
          <p className="mt-1 text-xs leading-relaxed text-fg-muted">
            This is not a live investigation: it was seeded on this
            machine from the stored JOB reference report
            (evidence/product_demo/check-job.json) for local
            verification only, under the live-call freeze. Figures are
            the real recorded values from 3 Dec 2026, not current
            market conditions.
          </p>
        </div>
      )}

      {error && !inv ? (
        <div className="rounded-lg border border-danger/40 bg-danger/10 p-4 sm:p-5">
          <p className="text-sm font-medium text-danger">
            Could not load this investigation
          </p>
          <p className="mt-1 text-sm text-fg-muted">{error}</p>
        </div>
      ) : !inv ? (
        <div className="space-y-3" aria-label="Loading investigation">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      ) : (
        <div className="space-y-8">
          <div>
            <h1 className="font-serif text-2xl font-semibold tracking-tight sm:text-3xl">
              {tokenName}
              {tokenSymbol ? (
                <span className="text-fg-muted"> / {tokenSymbol}</span>
              ) : null}
            </h1>
            <p className="mt-1 font-mono text-xs text-fg-faint break-all">
              {inv.mint}
            </p>
            <p className="mt-1 text-xs text-fg-faint">
              Investigation {shortAddress(inv.investigation_id, 8, 8)} ·
              started {formatUtc(inv.created_at)}
              {inv.duration_s !== null && inv.duration_s !== undefined
                ? ` · took ${inv.duration_s}s`
                : ""}
            </p>
          </div>

          {inv.status === "running" && (
            <div className="py-2">
              <p className="flex items-center gap-2 text-sm font-medium">
                <Loader2 className="size-4 animate-spin text-accent" aria-hidden />
                Investigation running…
              </p>
              <p className="mt-2 text-sm leading-relaxed text-fg-muted">
                {RUNNING_NOTE}
              </p>
              <div className="mt-3 space-y-2">
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-2/3" />
              </div>
            </div>
          )}

          {inv.status === "failed" && (
            <div className="rounded-lg border border-danger/40 bg-danger/10 p-4 sm:p-5">
              <p className="text-sm font-medium text-danger">
                Investigation failed
              </p>
              <p className="mt-1 text-sm text-fg-muted">
                This investigation failed, so no report was produced.
                The failure is recorded, not hidden. Try again, or
                investigate a different mint.
              </p>
              <Button
                type="button"
                onClick={() => void retryInvestigation()}
                disabled={retrying}
                className="mt-3"
              >
                {retrying ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                ) : null}
                Retry investigation
              </Button>
            </div>
          )}

          {inv.status === "completed" && (
            /* Verdict + key figures, full content width: the
               statement table cannot fit in the narrow report column
               beside the assistant panel. */
            <ReportHeader investigation={inv} />
          )}

          {/* One assistant instance in all states, in the same tree
              position, so its state survives the running → completed
              transition and breakpoint changes alike. */}
          <div
            className={
              panelDismissed
                ? undefined
                : "xl:grid xl:grid-cols-[minmax(0,1fr)_360px] xl:gap-8"
            }
          >
            <div className="min-w-0">
              {inv.status === "completed" && (
                <ReportView investigation={inv} />
              )}
            </div>

            {/* Sheet below xl (1280px), side panel at xl+ — layout
                by CSS. Resting state: visible at xl (xl:flex), sheet
                closed below xl. The header close control sets
                panelDismissed, which hides it at xl too (xl:hidden);
                the floating button below reopens it. */}
            <div
              className={cn(
                "min-w-0",
                assistantOpen
                  ? "fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l border-line bg-surface p-4 sm:max-w-md md:max-w-lg"
                  : "hidden",
                panelDismissed
                  ? "xl:hidden"
                  : "xl:static xl:z-auto xl:flex xl:w-auto xl:max-w-none xl:self-start xl:border-0 xl:bg-transparent xl:p-0 xl:sticky xl:top-20",
              )}
            >
              <AssistantPanel
                mint={inv.mint}
                investigationId={inv.investigation_id}
                ready={ready}
                initialQuestion={initialQuestion}
                onClose={() => {
                  setAssistantOpen(false);
                  setPanelDismissed(true);
                }}
              />
            </div>
          </div>
        </div>
      )}

      {/* Floating assistant button — the reopen affordance. It shows
          whenever the panel is not visible: sheet closed below xl,
          or dismissed at xl (where it is NOT xl:hidden). Hidden
          while the panel is visible at xl, so it never sits beside
          the open panel. */}
      {inv && (!assistantOpen || panelDismissed) && (
        <Button
          type="button"
          onClick={() => {
            setPanelDismissed(false);
            setAssistantOpen(true);
          }}
          className={cn(
            "fixed bottom-20 right-4 z-40 shadow-lg",
            !panelDismissed && "xl:hidden",
          )}
          aria-label="Open the investigation assistant"
        >
          <MessageSquareText className="size-4" aria-hidden />
          Ask assistant
        </Button>
      )}
    </div>
  );
}
