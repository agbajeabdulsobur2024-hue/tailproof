"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AssistantPanel } from "@/components/AssistantPanel";
import { Button } from "@/components/ui/button";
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
    <div className="space-y-6">
      <section aria-label="Assistant">
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Assistant
        </h1>
        <p className="mt-1 max-w-2xl text-sm leading-relaxed text-fg-muted">
          Ask questions about the investigation you&apos;re looking
          at. Answers quote the stored report — market figures are
          CoinGecko data from when the investigation ran, not live.
        </p>
        <p className="mt-2 text-xs leading-relaxed text-fg-muted">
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
          <p className="mt-3 border border-line bg-surface p-3 text-sm leading-relaxed text-fg">
            The assistant is answering about this investigation:
            <span className="font-semibold">
              {" "}
              {inv.status === "completed" || inv.status === "failed"
                ? `${tokenName}${tokenSymbol ? ` / ${tokenSymbol}` : ""}`
                : "Investigation in progress"}
            </span>{" "}
            <span className="font-mono text-xs text-fg-muted break-all">
              {shortAddress(inv.mint, 8, 8)}
            </span>
            {checkedAt && (
              <span className="block text-xs text-fg-faint tabular-nums sm:inline sm:before:content-['·_']">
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
        <div className="border border-line bg-surface p-4 sm:p-5">
          <p className="text-sm font-medium text-fg">
            No investigation open yet
          </p>
          <p className="mt-1 text-sm leading-relaxed text-fg-muted">
            The assistant answers questions about an investigation
            you&apos;re looking at. Start one, or pick one you
            already ran.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Button asChild>
              <Link href="/#investigate">Start an investigation</Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/history">Pick one from history</Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/tasks">View agent tasks</Link>
            </Button>
          </div>
        </div>
      )}

      {phase === "error" && (
        <div className="border border-danger/40 p-4 sm:p-5">
          <p className="text-sm font-medium text-danger">
            Couldn&apos;t open the current investigation
          </p>
          <p className="mt-1 text-sm leading-relaxed text-fg-muted">
            {errorMessage}
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            {storedId && (
              <Button
                type="button"
                variant="outline"
                onClick={() => void load(storedId)}
              >
                Try again
              </Button>
            )}
            <Button asChild>
              <Link href="/#investigate">Start an investigation</Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/history">Pick one from history</Link>
            </Button>
          </div>
        </div>
      )}

      {phase === "ready" && inv && (
        <div className="space-y-4">
          {inv.status === "running" && (
            <div className="border border-line bg-surface p-4">
              <p className="text-sm leading-relaxed text-fg-muted">
                {askDisabledReason} Asking is disabled until the
                report is ready.
              </p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="mt-3"
                onClick={() => void load(inv.investigation_id)}
              >
                Check again
              </Button>
            </div>
          )}
          {inv.status === "failed" && (
            <p className="border border-line bg-surface p-4 text-sm leading-relaxed text-fg-muted">
              {askDisabledReason} {inv.error ? `(${inv.error})` : ""}
              Run a new investigation for the same mint instead.
            </p>
          )}
          <AssistantPanel
            mint={inv.mint}
            investigationId={inv.investigation_id}
            ready={ready}
            initialQuestion={initialQuestion}
            contextLabel={`${tokenName}${tokenSymbol ? ` / ${tokenSymbol}` : ""}`}
            askDisabledReason={askDisabledReason}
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
