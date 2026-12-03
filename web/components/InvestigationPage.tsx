"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, Loader2, MessageSquareText } from "lucide-react";
import Link from "next/link";
import { AssistantPanel } from "@/components/AssistantPanel";
import { ReportView } from "@/components/ReportView";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchInvestigation } from "@/lib/api";
import type { Investigation } from "@/lib/types";
import { formatUtc, shortAddress } from "@/lib/format";

const POLL_MS = 2500;

const RUNNING_NOTE =
  "A live investigation takes about 25 seconds. The engine works through identity, market, liquidity, and classification — the backend does not stream live stage events in P0, so no stage is claimed here; this page updates automatically when the report lands.";

/**
 * Screen B — token investigation report — with Screen C (assistant)
 * alongside: a right-hand panel on xl screens, a full-screen sheet
 * on smaller screens. Polls the backend until the investigation
 * completes or fails; the page never shows a fake instant result.
 */
export default function InvestigationPage({ id }: { id: string }) {
  const searchParams = useSearchParams();
  const initialQuestion = searchParams.get("q");
  const [inv, setInv] = useState<Investigation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [assistantOpen, setAssistantOpen] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(async (investigationId: string) => {
    try {
      const record = await fetchInvestigation(investigationId);
      setInv(record);
      setError(null);
      return record.status;
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load this investigation.",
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

  return (
    <div className="space-y-4">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 text-sm text-fg-muted transition-colors hover:text-fg"
      >
        <ArrowLeft className="size-4" aria-hidden />
        New investigation
      </Link>

      {error && !inv ? (
        <Card>
          <CardContent className="py-6">
            <p className="text-sm font-medium text-danger">
              Could not load this investigation
            </p>
            <p className="mt-1 text-sm text-fg-muted">{error}</p>
            <p className="mt-2 text-xs text-fg-faint">
              The id may be unknown (investigations are lost when the
              backend restarts in local development), or the backend may
              be unreachable.
            </p>
          </CardContent>
        </Card>
      ) : !inv ? (
        <div className="space-y-3" aria-label="Loading investigation">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      ) : (
        <div className="xl:grid xl:grid-cols-[minmax(0,1fr)_380px] xl:gap-6">
          <div className="min-w-0 space-y-4">
            <div>
              <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">
                Investigation{" "}
                <span className="font-mono text-base break-all sm:text-lg">
                  {shortAddress(inv.mint, 8, 8)}
                </span>
              </h1>
              <p className="mt-1 font-mono text-xs text-fg-faint break-all">
                {inv.mint}
              </p>
              <p className="mt-1 text-xs text-fg-faint">
                Started {formatUtc(inv.created_at)}
                {inv.duration_s !== null && inv.duration_s !== undefined
                  ? ` · took ${inv.duration_s}s`
                  : ""}
              </p>
            </div>

            {inv.status === "running" && (
              <Card>
                <CardContent className="py-5">
                  <p className="flex items-center gap-2 text-sm font-medium">
                    <Loader2 className="size-4 animate-spin text-accent" aria-hidden />
                    Investigation running…
                  </p>
                  <p className="mt-2 text-sm text-fg-muted">
                    {RUNNING_NOTE}
                  </p>
                  <div className="mt-3 space-y-2">
                    <Skeleton className="h-4 w-full" />
                    <Skeleton className="h-4 w-2/3" />
                  </div>
                </CardContent>
              </Card>
            )}

            {inv.status === "failed" && (
              <Card>
                <CardContent className="py-5">
                  <p className="text-sm font-medium text-danger">
                    Investigation failed
                  </p>
                  <p className="mt-1 text-sm text-fg-muted break-all">
                    {inv.error ?? "Unknown error."}
                  </p>
                  <p className="mt-2 text-xs text-fg-faint">
                    No report was produced. The failure is recorded, not
                    hidden — try again, or investigate a different mint.
                  </p>
                </CardContent>
              </Card>
            )}

            {inv.status === "completed" && <ReportView investigation={inv} />}
          </div>

          {/* Desktop: persistent right-hand assistant panel */}
          <aside className="mt-6 hidden min-w-0 xl:mt-0 xl:block">
            <div className="rounded-lg border border-line bg-surface p-4">
              <AssistantPanel
                mint={inv.mint}
                investigationId={inv.investigation_id}
                ready={ready}
                initialQuestion={initialQuestion}
              />
            </div>
          </aside>
        </div>
      )}

      {/* Mobile / tablet: assistant as a full-screen sheet */}
      <div className="xl:hidden">
        <Button
          type="button"
          onClick={() => setAssistantOpen(true)}
          className="fixed bottom-20 right-4 z-40 shadow-lg"
          aria-label="Open the investigation assistant"
        >
          <MessageSquareText className="size-4" aria-hidden />
          Ask assistant
        </Button>
        <Dialog open={assistantOpen} onOpenChange={setAssistantOpen}>
          <DialogContent side="right" className="p-4">
            <DialogHeader>
              <DialogTitle className="sr-only">
                Investigation assistant
              </DialogTitle>
            </DialogHeader>
            {inv && (
              <AssistantPanel
                mint={inv.mint}
                investigationId={inv.investigation_id}
                ready={ready}
                initialQuestion={initialQuestion}
                compact
              />
            )}
          </DialogContent>
        </Dialog>
      </div>
    </div>
  );
}
