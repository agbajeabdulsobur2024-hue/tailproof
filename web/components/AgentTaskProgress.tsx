"use client";

import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { PlanSteps } from "@/components/PlanSteps";
import { shortAddress } from "@/lib/format";
import type { LinkedTaskView } from "@/lib/types";

/**
 * PR 2 (B3–B6): the linked agent task's live progress, as carried
 * on the async-turn poll (`linked_task` — the turn's router
 * started this task; the agent's `investigate_token` starts the
 * engine). Rendered on the pending page while the investigation
 * is being found, and on the investigation page while the task
 * runs and once it finishes.
 *
 * Everything shown is persisted state from the task record —
 * stage, completed actions, waiting/needs-input, evidence refs,
 * and the stored result summary once terminal. Nothing is
 * inferred: a missing piece renders as its own honest line
 * ("No progress recorded yet"), never a zero or a placeholder.
 * The full task record stays one click away at /tasks/[id]
 * (gated for anonymous browsers — see TaskDetailView — so this
 * panel is the web UI's live view, not a duplicate of it).
 */

const TERMINAL_STATES = new Set([
  "completed",
  "partial",
  "failed",
  "cancelled",
]);

function stateBadge(state: string) {
  if (state === "completed")
    return <Badge className="border-ok/40 text-ok">Completed</Badge>;
  if (state === "failed")
    return <Badge className="border-danger/40 text-danger">Failed</Badge>;
  if (state === "needs_user_input")
    return <Badge className="border-accent/40 text-accent">Needs input</Badge>;
  if (TERMINAL_STATES.has(state))
    return <Badge className="border-line-strong text-fg-muted">{state}</Badge>;
  return <Badge className="border-accent/40 text-accent">{state}</Badge>;
}

export function AgentTaskProgress({
  linked,
  turnState,
  objective,
  investigationHref,
  liveInvestigationStatus,
}: {
  /** The linked task view from the turn poll, or null while the
   *  turn has started no task yet. */
  linked: LinkedTaskView | null;
  /** The turn's own state (queued / running / needs_input /
   *  completed / failed / cancelled) — for the waiting line
   *  while no task exists yet. */
  turnState: string;
  /** The submitted objective, persisted on the turn (B2). */
  objective: string | null;
  /** Link to the investigation this task produced, when known
   *  and the caller is not already on that page. */
  investigationHref: string | null;
  /** The investigation's live status as polled by the owning
   *  page, when it has the record (the investigation page
   *  does; the pending page does not). See the note on
   *  investigationStatus below. */
  liveInvestigationStatus?: string | null;
}) {
  const progress = linked?.progress ?? null;
  const summary = linked?.result_summary ?? null;
  /** The investigation's status for the Stage line. The task's
   *  own snapshot freezes at task end — a task that ended
   *  while the engine was still running keeps "running" in
   *  the stored progress forever, while the investigation
   *  itself can complete afterwards and the report renders
   *  below this panel. Prefer the live status so the panel
   *  never contradicts the report on the same page; fall back
   *  to the snapshot when the caller has no live record. */
  const investigationStatus =
    liveInvestigationStatus ?? progress?.investigation_status ?? null;
  const turnTerminal = ["completed", "failed", "cancelled"].includes(
    turnState,
  );

  return (
    <section
      aria-label="Agent task"
      className="space-y-3 border border-border bg-surface/60 p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Agent task
        </h2>
        {linked ? (
          stateBadge(linked.state)
        ) : (
          <Badge className="border-line-strong text-fg-muted">
            {turnState}
          </Badge>
        )}
      </div>

      {objective && (
        <p className="min-w-0 break-words text-sm leading-relaxed text-fg">
          {objective}
        </p>
      )}

      {!linked ? (
        <p className="text-sm leading-relaxed text-fg-muted">
          {turnTerminal
            ? "This turn finished without starting an agent task — no investigation was produced for it."
            : "The agent task hasn't started yet — the turn is still working. This panel updates when the task starts."}
        </p>
      ) : (
        <div className="space-y-3 text-sm leading-relaxed text-fg-muted">
          <p>
            <span className="font-medium text-fg">Stage:</span>{" "}
            {progress?.stage ?? linked.state}
            {investigationStatus
              ? ` · investigation ${investigationStatus}`
              : ""}
            {progress
              ? ` · ${progress.actions_completed} action(s) completed`
              : ""}
          </p>
          {/* Gap 1: the plan itself, from the start — the steps
            * the agent planned, each ticking off as it completes.
            * The panel polls every 2.5s, so a step's status
            * updates without a reload. */}
          <PlanSteps plan={progress?.plan ?? null} />
          {(progress?.completed_actions ?? []).length > 0 && (
            <div>
              <p className="font-medium text-fg">Actions taken</p>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {(progress?.completed_actions ?? []).map((a, i) => (
                  <li key={i}>
                    {a.tool ?? "action"}
                    {a.status ? ` — ${a.status}` : ""}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {progress?.waiting && (
            <p>
              <span className="font-medium text-fg">Waiting:</span>{" "}
              {progress.waiting}
            </p>
          )}
          {progress?.needs_user_input && progress.needs_input_reason && (
            <p>
              <span className="font-medium text-fg">Needs your input:</span>{" "}
              {progress.needs_input_reason}
            </p>
          )}
          {linked.evidence_refs.length > 0 && (
            <div>
              <p className="font-medium text-fg">
                Evidence ({linked.evidence_refs.length})
              </p>
              <ul className="mt-1 list-disc space-y-1 pl-5 font-mono text-xs">
                {linked.evidence_refs.map((r) => (
                  <li key={r} className="break-all">
                    {r}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {summary ? (
            <div className="space-y-2">
              {/* The stored summary is a snapshot written when
                  the task ended — its "Investigation: running"
                  line can be stale once the engine finishes
                  afterwards. Label it as of task end so it never
                  reads as the live state; the Stage line above
                  carries the live status. The stored text itself
                  is never rewritten. */}
              <p className="font-mono text-xs text-fg-faint">
                Result when the task ended
              </p>
              {summary.summary && (
                <p className="text-fg">{summary.summary}</p>
              )}
              {summary.termination && (
                <p>
                  <span className="font-medium text-fg">Ended:</span>{" "}
                  {summary.termination}
                  {summary.termination_reason
                    ? ` — ${summary.termination_reason}`
                    : ""}
                </p>
              )}
              {(summary.gaps ?? []).length > 0 && (
                <div>
                  <p className="font-medium text-fg">Gaps</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {(summary.gaps ?? []).map((g, i) => (
                      <li key={i}>{g}</li>
                    ))}
                  </ul>
                </div>
              )}
              {(summary.unknowns ?? []).length > 0 && (
                <div>
                  <p className="font-medium text-fg">Unknowns</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {(summary.unknowns ?? []).map((u, i) => (
                      <li key={i}>{u}</li>
                    ))}
                  </ul>
                </div>
              )}
              {(summary.conflicts ?? []).length > 0 && (
                <div>
                  <p className="font-medium text-fg">Conflicts</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {(summary.conflicts ?? []).map((c, i) => (
                      <li key={i}>{c}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            TERMINAL_STATES.has(linked.state) && (
              <p>
                No result summary — this task {linked.state} before
                producing one. The progress above shows what it did.
              </p>
            )
          )}
          <p className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-fg-faint">
            <span>Task {shortAddress(linked.task_id, 8, 8)}</span>
            <Link
              href={`/tasks/${linked.task_id}`}
              className="text-accent underline-offset-4 hover:underline"
            >
              View task →
            </Link>
            {investigationHref && linked.investigation_id && (
              <Link
                href={investigationHref}
                className="text-accent underline-offset-4 hover:underline"
              >
                Open the investigation →
              </Link>
            )}
          </p>
        </div>
      )}
    </section>
  );
}
