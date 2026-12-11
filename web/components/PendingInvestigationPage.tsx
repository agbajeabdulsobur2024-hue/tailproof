"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { AgentTaskProgress } from "@/components/AgentTaskProgress";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  fetchAssistantTurn,
  isStoreUnavailableError,
  listAssistantTurns,
} from "@/lib/api";
import {
  clearPendingInvestigation,
  getPendingInvestigation,
  setInvestigationTurnId,
} from "@/lib/persistence";
import type { AssistantTurn } from "@/lib/types";
import { shortAddress } from "@/lib/format";
import { AudienceLead } from "@/components/AudienceMode";

const POLL_MS = 2500;

/**
 * PR 2 (B1–B2): the mint journey's waiting room. MintForm submits
 * the objective as an async assistant turn and routes here with
 * `?turn=` — there is no investigation id yet, because the agent
 * task starts the engine and the investigation id only exists
 * once its `investigate_token` runs. This page polls the turn
 * (GET /api/assistant/turns/{turn_id}); the poll carries the
 * linked task's live progress, and the moment the linked task
 * reports an investigation id this page hands over to the
 * investigation page — the destination for the completed
 * investigation — with the turn id attached (`?turn=`) so the
 * investigation page keeps showing the linked task.
 *
 * Reload recovery (B2): the turn id comes from the URL first,
 * then the persisted pending journey, then the session's newest
 * turn for this mint (GET /api/assistant/turns?session_id=).
 * The turn task itself is the durable record (objective +
 * subject mint/session, then the linked task id in its stored
 * response), so a reload re-reads the same persisted state —
 * never a second task, never a lost investigation.
 *
 * Polling contract (same shape as InvestigationPage's D6): a
 * failed poll attempt is retried with exponential backoff
 * (2.5s → 5s → 10s → 20s → 30s cap) and the retry state is
 * surfaced, never hidden. Polling stops after 600s from the
 * turn's creation (the engine's hard limit, from the same
 * clock the investigation page uses) with a "Check again"
 * resume, instead of polling forever. A failure on the very
 * first load is a terminal load error with a manual retry.
 */

const POLL_HARD_TIMEOUT_MS = 600_000;
const POLL_MAX_BACKOFF_MS = 30_000;

const LINKED_TERMINAL = new Set([
  "completed",
  "partial",
  "failed",
  "cancelled",
]);

export function PendingInvestigationPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const paramTurn = searchParams.get("turn");
  const paramMint = searchParams.get("mint");
  const paramSession = searchParams.get("session");
  const paramQuestion = searchParams.get("q");

  const [turn, setTurn] = useState<AssistantTurn | null>(null);
  // The turn id is derived at mount, no effect needed: `?turn=`
  // first, then the persisted pending journey. The session-list
  // fallback below only runs when both are absent.
  const [resolvedTurnId, setResolvedTurnId] = useState<string | null>(
    () => paramTurn ?? getPendingInvestigation()?.turnId ?? null,
  );
  const [mint, setMint] = useState<string | null>(
    () =>
      paramMint ?? getPendingInvestigation()?.mint ?? null,
  );
  const [question] = useState<string | null>(
    () => paramQuestion ?? getPendingInvestigation()?.question ?? null,
  );
  const [error, setError] = useState<string | null>(null);
  const [pollFailures, setPollFailures] = useState(0);
  const [reconnecting, setReconnecting] = useState(false);
  const [nextRetryIn, setNextRetryIn] = useState<number | null>(null);
  const [timedOut, setTimedOut] = useState(false);
  const [pollEpoch, setPollEpoch] = useState(0);
  const handedOver = useRef(false);

  // Resolve the turn id when neither the URL nor the persisted
  // pending journey supplied one: the session's newest turn for
  // this mint (GET /api/assistant/turns?session_id=). State is
  // only set in the async callbacks, never synchronously in the
  // effect body. With no session id either, there is nothing to
  // resolve — the render below shows the empty state.
  useEffect(() => {
    if (resolvedTurnId || !paramSession) return;
    let cancelled = false;
    void listAssistantTurns(paramSession, 20)
      .then(({ turns }) => {
        if (cancelled) return;
        const match =
          turns.find(
            (t) =>
              (!paramMint || t.mint === paramMint) &&
              (t.linked_task?.investigation_id == null ||
                t.state !== "completed"),
          ) ?? turns[0] ?? null;
        if (match) {
          setResolvedTurnId(match.turn_id);
          if (match.mint) setMint(match.mint);
        } else {
          setError(
            "No investigation turn was found for this session. Start a new investigation.",
          );
        }
      })
      .catch(() => {
        if (cancelled) return;
        setError(
          "That investigation turn couldn't be loaded. Try again, or start a new investigation.",
        );
      });
    return () => {
      cancelled = true;
    };
    // Resolve once per mount / retry: the params are the recovery
    // key, not live state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resolvedTurnId, paramSession, pollEpoch]);

  const handOver = useCallback(
    (turnId: string, investigationId: string) => {
      if (handedOver.current) return;
      handedOver.current = true;
      setInvestigationTurnId(investigationId, turnId);
      clearPendingInvestigation();
      const q = question?.trim();
      router.replace(
        `/investigations/${investigationId}?turn=${encodeURIComponent(turnId)}${q ? `&q=${encodeURIComponent(q)}` : ""}`,
      );
    },
    [question, router],
  );

  useEffect(() => {
    if (!resolvedTurnId) return;
    const id = resolvedTurnId;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let failures = 0;
    let deadline = 0;

    async function tick() {
      if (stopped) return;
      if (Date.now() > deadline) {
        setTimedOut(true);
        setReconnecting(false);
        setNextRetryIn(null);
        return;
      }
      try {
        const view = await fetchAssistantTurn(id);
        if (stopped) return;
        failures = 0;
        setPollFailures(0);
        setReconnecting(false);
        setNextRetryIn(null);
        setTurn(view);
        setError(null);
        const linked = view.linked_task ?? null;
        if (linked?.investigation_id) {
          handOver(view.turn_id, linked.investigation_id);
          return;
        }
        const linkedDone =
          linked !== null && LINKED_TERMINAL.has(linked.state);
        const turnDone = ["completed", "failed", "cancelled"].includes(
          view.state,
        );
        // Keep polling while the turn runs, or while the linked
        // task runs (the turn finishes first — it only starts
        // the task). Stop when the linked task ends without an
        // investigation, or the turn itself failed.
        if (linkedDone || (turnDone && linked === null)) {
          return;
        }
        if (view.state === "failed" || view.state === "cancelled") {
          return;
        }
        timer = setTimeout(tick, POLL_MS);
      } catch (err) {
        if (stopped) return;
        failures += 1;
        setPollFailures(failures);
        setReconnecting(true);
        const delay = Math.min(
          POLL_MS * 2 ** (failures - 1),
          POLL_MAX_BACKOFF_MS,
        );
        setNextRetryIn(Math.round(delay / 1000));
        timer = setTimeout(tick, delay);
        if (isStoreUnavailableError(err)) {
          setError(err.message);
        }
      }
    }

    async function start() {
      try {
        const view = await fetchAssistantTurn(id);
        if (stopped) return;
        setTurn(view);
        const createdAt = view.created_at
          ? Date.parse(view.created_at)
          : NaN;
        deadline = Number.isFinite(createdAt)
          ? createdAt + POLL_HARD_TIMEOUT_MS
          : Date.now() + POLL_HARD_TIMEOUT_MS;
        const linked = view.linked_task ?? null;
        if (linked?.investigation_id) {
          handOver(view.turn_id, linked.investigation_id);
          return;
        }
        const linkedDone =
          linked !== null && LINKED_TERMINAL.has(linked.state);
        const turnDone = ["completed", "failed", "cancelled"].includes(
          view.state,
        );
        if (linkedDone || (turnDone && linked === null)) return;
        if (view.state === "failed" || view.state === "cancelled") {
          return;
        }
        timer = setTimeout(tick, POLL_MS);
      } catch (err) {
        // First load only: a failure here is a terminal load
        // error (unknown turn, store down) with a manual retry.
        if (stopped) return;
        setError(
          isStoreUnavailableError(err)
            ? err.message
            : "That investigation turn couldn't be loaded. The link may be wrong, or the turn may no longer be available. Try again, or start a new investigation.",
        );
      }
    }
    start();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [resolvedTurnId, handOver, pollEpoch]);

  function retryLoad() {
    setError(null);
    setTimedOut(false);
    setReconnecting(false);
    setPollFailures(0);
    setNextRetryIn(null);
    setPollEpoch((e) => e + 1);
  }

  function resumePolling() {
    setTimedOut(false);
    setReconnecting(false);
    setPollFailures(0);
    setNextRetryIn(null);
    setPollEpoch((e) => e + 1);
  }

  const linked = turn?.linked_task ?? null;
  const linkedDone = linked !== null && LINKED_TERMINAL.has(linked.state);
  const turnFailed =
    turn !== null &&
    (turn.state === "failed" || turn.state === "cancelled");
  const turnNeedsInput = turn !== null && turn.state === "needs_input";
  const turnReply = turn?.result?.reply ?? null;

  return (
    <div className="mx-auto w-full max-w-4xl space-y-4">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-faint hover:text-ink"
      >
        ← New investigation
      </Link>

      {!resolvedTurnId && !paramSession && !turn ? (
        <div className="border border-border p-4 sm:p-5">
          <p className="text-sm font-medium text-fg">
            No pending investigation
          </p>
          <p className="mt-1 text-sm text-fg-muted">
            This page needs an investigation turn to follow — open
            it from the investigation form, where submitting a mint
            starts the agent task.
          </p>
          <div className="mt-3">
            <Button type="button" variant="outline" asChild>
              <Link href="/">Start a new investigation</Link>
            </Button>
          </div>
        </div>
      ) : error && !turn ? (
        <div className="border border-danger/40 p-4 sm:p-5">
          <p className="text-sm font-medium text-danger">
            Could not load this investigation
          </p>
          <p className="mt-1 text-sm text-fg-muted">{error}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button type="button" onClick={retryLoad}>
              Try loading again
            </Button>
            <Button type="button" variant="outline" asChild>
              <Link href="/">Start a new investigation</Link>
            </Button>
          </div>
        </div>
      ) : !turn ? (
        <div className="space-y-3" aria-label="Loading investigation">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : (
        <div className="space-y-8">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              Starting the investigation
            </h1>
            <AudienceLead surface="pending" className="mt-2" headingClassName="sr-only" />
            {mint && (
              <p className="mt-1 font-mono text-xs text-fg-faint break-all">
                {mint}
              </p>
            )}
            <p className="mt-1 text-xs text-fg-faint">
              Submitted as an agent task — the agent works through
              the engine step by step, and this page hands over to
              the report as soon as the investigation exists.
            </p>
          </div>

          {!linkedDone && !turnFailed && !turnNeedsInput && !timedOut && (
            <div className="py-2">
              <p className="flex items-center gap-2 text-sm font-medium">
                <Loader2
                  className="size-4 animate-spin text-accent"
                  aria-hidden
                />
                Agent working…
              </p>
              <p className="mt-2 text-sm leading-relaxed text-fg-muted">
                The agent starts the engine investigation for this
                token and reports what it finds. This page updates
                automatically and moves to the report when it
                exists.
              </p>
              {reconnecting && (
                <p
                  role="status"
                  className="mt-2 text-sm leading-relaxed text-warn"
                >
                  Connection interrupted while checking the task —
                  retrying (attempt {pollFailures}
                  {nextRetryIn !== null
                    ? `, next check in ${nextRetryIn}s`
                    : ""}
                  ). The task keeps running on the server; nothing
                  was lost.
                </p>
              )}
            </div>
          )}

          {timedOut && !linkedDone && (
            <div className="border border-warn/50 p-4 sm:p-5">
              <p className="text-sm font-medium text-fg">
                This investigation has been starting for more than 10
                minutes
              </p>
              <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                The page stopped checking so it would not poll
                forever. The task may still be running on the server
                — check again to resume, or start a new
                investigation.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button type="button" onClick={resumePolling}>
                  Check again
                </Button>
                <Button type="button" variant="outline" asChild>
                  <Link href="/">Start a new investigation</Link>
                </Button>
              </div>
            </div>
          )}

          {turnFailed && (
            <div className="border border-danger/40 p-4 sm:p-5">
              <p className="text-sm font-medium text-danger">
                The investigation turn failed
              </p>
              <p className="mt-1 text-sm text-fg-muted">
                {turnReply ??
                  "The assistant turn failed before an agent task could start. No investigation was produced."}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button type="button" onClick={retryLoad}>
                  Check again
                </Button>
                <Button type="button" variant="outline" asChild>
                  <Link href="/">Start a new investigation</Link>
                </Button>
              </div>
            </div>
          )}

          {turnNeedsInput && (
            <div className="border border-warn/50 p-4 sm:p-5">
              <p className="text-sm font-medium text-fg">
                The agent needs more information
              </p>
              <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                {turnReply ??
                  "The investigation task is waiting for input before it can start."}
              </p>
              <div className="mt-3">
                <Button type="button" variant="outline" asChild>
                  <Link href="/">Start a new investigation</Link>
                </Button>
              </div>
            </div>
          )}

          {linkedDone && !linked?.investigation_id && (
            <div className="border border-danger/40 p-4 sm:p-5">
              <p className="text-sm font-medium text-danger">
                The investigation task {linked?.state ?? "ended"} before
                producing an investigation
              </p>
              <p className="mt-1 text-sm text-fg-muted">
                {linked?.result_summary?.termination_reason ??
                  "No investigation record was created, so there is no report to open. The progress below shows what the task did."}
              </p>
              <div className="mt-3">
                <Button type="button" variant="outline" asChild>
                  <Link href="/">Start a new investigation</Link>
                </Button>
              </div>
            </div>
          )}

          <AgentTaskProgress
            linked={linked}
            turnState={turn.state}
            objective={turn.message}
            investigationHref={
              linked?.investigation_id
                ? `/investigations/${linked.investigation_id}`
                : null
            }
          />

          <footer className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line pt-3 font-mono text-xs text-fg-faint">
            <span>
              TURN{" "}
              <span className="text-fg-muted">
                {shortAddress(turn.turn_id, 8, 8)}
              </span>
            </span>
            {linked && (
              <span>
                TASK{" "}
                <span className="text-fg-muted">
                  {shortAddress(linked.task_id, 8, 8)}
                </span>
              </span>
            )}
          </footer>
        </div>
      )}
    </div>
  );
}
