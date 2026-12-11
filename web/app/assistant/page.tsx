"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AssistantPanel } from "@/components/AssistantPanel";
import { AudienceLead } from "@/components/AudienceMode";
import {
  Button,
  ClassificationPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import { Skeleton } from "@/components/ui/skeleton";
import {
  fetchInvestigation,
  isStoreUnavailableError,
} from "@/lib/api";
import { getCurrentInvestigationId } from "@/lib/persistence";
import { formatGeneratedAt, shortAddress } from "@/lib/format";
import type { Investigation } from "@/lib/types";

/**
 * Screen C as a first-class page — /assistant.
 *
 * The assistant is chat, and chat belongs here: questions and
 * follow-ups about the investigation the user is currently looking
 * at, with that investigation kept in context. The current
 * investigation survives navigation and reload (localStorage,
 * lib/persistence.ts) — this page reads it, loads it, and hands it
 * to the shared AssistantPanel, which owns the transcript, the
 * session, and the ask itself. The panel is reused unchanged from
 * the investigation page; only its layout adapts (standalone).
 *
 * The route file is a client component with a Suspense-wrapped
 * inner: the inner reads `?q=` (a first question, e.g. from
 * /compare's "Explain the differences") via useSearchParams, and
 * that hook must stay behind a Suspense boundary so prerendering
 * does not fail. A separate server wrapper file was not an option
 * — the route is a single new file by assignment.
 *
 * States, all plain language, never an empty dead end:
 * - no investigation stored → the way in (start one, or pick one
 *   from history);
 * - stored id cannot be loaded → the reason, plus the way in;
 * - running → the reason, asking disabled, with a check-again
 *   action;
 * - failed → the reason, asking disabled;
 * - completed → the panel, ready to ask.
 *
 * Spec §6.3 (Assistant): telemetry primitives + spec tokens for
 * visual consistency. Assistant functionality is unchanged. The
 * report workspace's assistant rail is untouched — the citation
 * jump links live there.
 */
function AssistantPageInner() {
  const searchParams = useSearchParams();
  const initialQuestion = searchParams.get("q");
  // Lazy initializers (not an effect): the stored id is read once
  // from localStorage — guarded for server rendering, where it is
  // absent and the page shows the way in.
  const [storedId] = useState<string | null>(() =>
    getCurrentInvestigationId(),
  );
  const [phase, setPhase] = useState<
    "loading" | "ready" | "missing" | "error"
  >(() => (getCurrentInvestigationId() ? "loading" : "missing"));
  const [inv, setInv] = useState<Investigation | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const load = useCallback(async (id: string) => {
    setPhase("loading");
    setErrorMessage(null);
    try {
      const record = await fetchInvestigation(id);
      setInv(record);
      setPhase("ready");
    } catch (err) {
      if (isStoreUnavailableError(err)) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage(
          "That investigation could not be found. It may have been removed, or the stored id may be out of date.",
        );
      }
      setPhase("error");
    }
  }, []);

  useEffect(() => {
    if (!storedId) return;
    // Narrowed local: TS does not carry the guard into the
    // nested async function.
    const id: string = storedId;
    let cancelled = false;
    async function run() {
      // Yield once so no state update runs synchronously inside
      // the effect body (react-hooks/set-state-in-effect): the
      // fetch below is the effect's external-system sync, and its
      // state updates land in the async callback.
      await Promise.resolve();
      if (cancelled) return;
      await load(id);
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [storedId, load]);

  const ready = inv?.status === "completed" || inv?.status === "failed";
  const askDisabledReason =
    inv?.status === "failed"
      ? "No report to ask about — investigation failed."
      : inv?.status === "running"
        ? "The investigation is still running — you can ask once the report is ready."
        : null;

  const identity = inv?.report?.identity;
  const tokenName = identity?.name ?? "Unknown token";
  const tokenSymbol = identity?.symbol;
  const checkedAt =
    inv?.report?.generated_at_utc ?? inv?.created_at ?? null;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section aria-label="Assistant">
        <EyebrowLabel>Assistant</EyebrowLabel>
        <h1 className="mt-3 text-[28px] font-bold leading-[1.2] tracking-[-0.025em] text-ink">
          Assistant
        </h1>
        <AudienceLead surface="assistant" className="mt-4 max-w-2xl" headingClassName="sr-only" />
        <p className="mt-2 max-w-2xl text-sm leading-[1.6] text-muted">
          Answers quote the stored report — market figures are
          CoinGecko data from when the investigation ran, not live.
        </p>
        <p className="mt-2 text-xs leading-relaxed text-muted">
          Agent tasks are the durable record of the assistant&apos;s
          investigations.{" "}
          <Link
            href="/tasks"
            className="text-accent underline-offset-4 hover:underline"
          >
            View agent tasks
          </Link>
        </p>
        {inv && (
          <SurfaceCard className="mt-3">
            <p className="text-sm leading-relaxed text-ink">
              The assistant is answering about this investigation:
              <span className="font-semibold">
                {" "}
                {inv.status === "completed" || inv.status === "failed"
                  ? `${tokenName}${tokenSymbol ? ` / ${tokenSymbol}` : ""}`
                  : "Investigation in progress"}
              </span>{" "}
              <span className="tabular-data font-mono text-xs text-muted break-all">
                {shortAddress(inv.mint, 8, 8)}
              </span>
              {inv.status === "completed" && (
                <ClassificationPill
                  label="Completed"
                  tone="exact"
                  className="ml-2 align-middle"
                />
              )}
              {inv.status === "running" && (
                <ClassificationPill
                  label="Running"
                  tone="accent"
                  className="ml-2 align-middle"
                />
              )}
              {inv.status === "failed" && (
                <ClassificationPill
                  label="Failed"
                  tone="alert"
                  className="ml-2 align-middle"
                />
              )}
              {checkedAt && (
                <span className="tabular-data block text-xs text-faint sm:inline sm:before:content-['·_']">
                  Checked {formatGeneratedAt(checkedAt)}
                </span>
              )}
              <Link
                href={`/investigations/${inv.investigation_id}`}
                className="block text-sm text-accent underline-offset-4 hover:underline sm:mt-1"
              >
                Open the full report
              </Link>
            </p>
          </SurfaceCard>
        )}
      </section>

      {phase === "loading" && (
        <div className="space-y-3" aria-label="Loading investigation">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      )}

      {phase === "missing" && (
        <SurfaceCard>
          <p className="text-sm font-medium text-ink">
            No investigation open yet
          </p>
          <p className="mt-1 text-sm leading-relaxed text-muted">
            The assistant answers questions about an investigation
            you&apos;re looking at. Start one, or pick one you
            already ran.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Button asChild variant="primary">
              <Link href="/#investigate">Start an investigation</Link>
            </Button>
            <Button asChild variant="secondary">
              <Link href="/history">Pick one from history</Link>
            </Button>
            <Button asChild variant="secondary">
              <Link href="/tasks">View agent tasks</Link>
            </Button>
          </div>
        </SurfaceCard>
      )}

      {phase === "error" && (
        <div className="rounded-[var(--radius-card)] border border-chip-alert-border bg-chip-alert-bg p-4 sm:p-5">
          <p className="text-sm font-medium text-chip-alert-text">
            Couldn&apos;t open the current investigation
          </p>
          <p className="mt-1 text-sm leading-relaxed text-muted">
            {errorMessage}
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            {storedId && (
              <Button
                type="button"
                variant="secondary"
                onClick={() => void load(storedId)}
              >
                Try again
              </Button>
            )}
            <Button asChild variant="primary">
              <Link href="/#investigate">Start an investigation</Link>
            </Button>
            <Button asChild variant="secondary">
              <Link href="/history">Pick one from history</Link>
            </Button>
          </div>
        </div>
      )}

      {phase === "ready" && inv && (
        <div className="space-y-4">
          {inv.status === "running" && (
            <SurfaceCard>
              <p className="text-sm leading-relaxed text-muted">
                {askDisabledReason} Asking is disabled until the
                report is ready.
              </p>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                className="mt-3"
                onClick={() => void load(inv.investigation_id)}
              >
                Check again
              </Button>
            </SurfaceCard>
          )}
          {inv.status === "failed" && (
            <SurfaceCard>
              <p className="text-sm leading-relaxed text-muted">
                {askDisabledReason} {inv.error ? `(${inv.error})` : ""}
                Run a new investigation for the same mint instead.
              </p>
            </SurfaceCard>
          )}
          <AssistantPanel
            mint={inv.mint}
            investigationId={inv.investigation_id}
            ready={ready}
            initialQuestion={initialQuestion}
            contextLabel={`${tokenName}${tokenSymbol ? ` / ${tokenSymbol}` : ""}`}
            askDisabledReason={askDisabledReason}
            report={inv.report}
            standalone
          />
        </div>
      )}
    </div>
  );
}

export default function AssistantRoute() {
  return (
    <Suspense
      fallback={
        <div className="space-y-3" aria-label="Loading assistant">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      }
    >
      <AssistantPageInner />
    </Suspense>
  );
}
