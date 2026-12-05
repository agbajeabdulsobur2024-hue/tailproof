"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  cancelTask,
  continueTask,
  fetchTask,
  fetchTaskEvidence,
  fetchTaskProgress,
  fetchTaskResult,
  isAuthDeniedError,
  isStoreUnavailableError,
} from "@/lib/api";
import type {
  AgentTask,
  ReportClassification,
  TaskProgress,
} from "@/lib/types";
import {
  formatInt,
  formatUtcShort,
  shortAddress,
  solscanAccountUrl,
} from "@/lib/format";

/**
 * One agent task (spec §3.2 parts 2 and 9): progress from the actual
 * persisted stages and actions, the deterministic result summary,
 * the evidence, and the action trace — the durable record, not a
 * live log. The result and evidence calls are independent: a task
 * that never ran has no progress, a task that never completed has
 * no result, and each missing piece renders as its own honest
 * empty state instead of failing the page.
 *
 * The runtime result is a plain dict (backend/agent_runtime.py
 * _compose_result): summary, termination + reason, gaps, unknowns,
 * conflicts, investigation_id, action_trace, classification.
 * Fields are read defensively — the frontend never assumes a key
 * the backend did not return.
 */

interface TaskResultShape {
  summary?: string | null;
  termination?: string | null;
  termination_reason?: string | null;
  gaps?: { what?: string }[] | null;
  unknowns?: string[] | null;
  conflicts?: { detail?: string }[] | null;
  investigation_id?: string | null;
  investigation_status?: string | null;
  attribution?: string | null;
  budgets_used?: Record<string, unknown> | null;
}

interface TaskEvidenceShape {
  task_id: string;
  investigation_id: string | null;
  evidence_refs: string[];
  evidence_entries: unknown[];
  classification: ReportClassification | null;
}

const TERMINAL_STATES = new Set(["completed", "partial", "failed", "cancelled"]);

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

function classificationBadge(classification: string) {
  if (classification === "VERIFIED")
    return <Badge className="border-ok/40 text-ok">Verified</Badge>;
  if (classification === "OBSERVED")
    return <Badge className="border-line-strong text-fg">Observed</Badge>;
  if (classification === "INFERRED")
    return <Badge className="border-accent/40 text-accent">Inferred</Badge>;
  return <Badge className="border-line-strong text-fg-muted">Unknown</Badge>;
}

type LoadState = "loading" | "gated" | "not_found" | "ready" | "error";

export function TaskDetailView({ taskId }: { taskId: string }) {
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [errorDetail, setErrorDetail] = useState<string | null>(null);
  const [task, setTask] = useState<AgentTask | null>(null);
  const [progress, setProgress] = useState<TaskProgress | null>(null);
  const [result, setResult] = useState<TaskResultShape | null>(null);
  const [evidence, setEvidence] = useState<TaskEvidenceShape | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const load = useCallback(async () => {
    setLoadState("loading");
    setErrorDetail(null);
    try {
      const t = await fetchTask(taskId);
      setTask(t);
      const [p, r, e] = await Promise.allSettled([
        fetchTaskProgress(taskId),
        fetchTaskResult(taskId),
        fetchTaskEvidence(taskId),
      ]);
      if (p.status === "fulfilled") setProgress(p.value);
      if (r.status === "fulfilled") {
        const raw = (r.value as { result?: unknown }).result;
        setResult(
          raw && typeof raw === "object" ? (raw as TaskResultShape) : null,
        );
      }
      if (e.status === "fulfilled") {
        // The evidence endpoint returns `classification: {}` when
        // no classification exists yet (e.g. a task that failed
        // before classification ran) — an empty object, not null.
        // Normalise at the boundary: a classification without any
        // of its arrays is absent, and every array defaults to []
        // so the render never reads `.length` of undefined.
        const raw = e.value as unknown as TaskEvidenceShape;
        const cls = raw.classification as ReportClassification | null;
        const hasContent =
          !!cls &&
          typeof cls === "object" &&
          (Array.isArray(cls.claims) ||
            Array.isArray(cls.coverage) ||
            Array.isArray(cls.action_trace) ||
            Array.isArray(cls.unknowns));
        setEvidence({
          task_id: raw.task_id,
          investigation_id: raw.investigation_id ?? null,
          evidence_refs: Array.isArray(raw.evidence_refs)
            ? raw.evidence_refs
            : [],
          evidence_entries: Array.isArray(raw.evidence_entries)
            ? raw.evidence_entries
            : [],
          classification: hasContent
            ? {
                ...cls,
                claims: Array.isArray(cls.claims) ? cls.claims : [],
                coverage: Array.isArray(cls.coverage) ? cls.coverage : [],
                action_trace: Array.isArray(cls.action_trace)
                  ? cls.action_trace
                  : [],
                unknowns: Array.isArray(cls.unknowns) ? cls.unknowns : [],
              }
            : null,
        });
      }
      setLoadState("ready");
    } catch (err) {
      if (isAuthDeniedError(err)) {
        setLoadState("gated");
      } else if (isStoreUnavailableError(err)) {
        setErrorDetail(err.message);
        setLoadState("error");
      } else {
        // A 404 here is a missing or foreign task: the backend
        // returns 404 for ids outside this tenant, never a 403
        // that would confirm the id exists.
        setLoadState("not_found");
      }
    }
  }, [taskId]);

  useEffect(() => {
    async function run() {
      await Promise.resolve();
      await load();
    }
    void run();
  }, [load]);

  async function runControl(fn: () => Promise<AgentTask>) {
    setActionBusy(true);
    try {
      setTask(await fn());
      await load();
    } catch {
      // The control failed; the page still shows the last known
      // state — no invented state change.
    } finally {
      setActionBusy(false);
    }
  }

  if (loadState === "loading") {
    return (
      <p className="border-y border-line py-4 text-sm text-fg-muted">
        Loading task…
      </p>
    );
  }

  if (loadState === "gated") {
    return (
      <div className="glass space-y-3 p-6">
        <h2 className="text-base font-semibold text-fg">
          Agent tasks need sign-in
        </h2>
        <p className="text-sm leading-relaxed text-fg-muted">
          This browser doesn&apos;t hold credentials for the agent API
          yet — sign-in arrives with the Auth0 login.
        </p>
        <p>
          <Link href="/settings" className="text-sm text-accent underline-offset-4 hover:underline">
            See access in Settings →
          </Link>
        </p>
      </div>
    );
  }

  if (loadState === "not_found") {
    return (
      <p className="border-y border-line py-4 text-sm text-fg-muted">
        This task doesn&apos;t exist, or it isn&apos;t visible to this
        browser.
      </p>
    );
  }

  if (loadState === "error" || !task) {
    return (
      <div className="space-y-3">
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          {errorDetail ?? "This task couldn't be loaded. Try again."}
        </p>
        <Button variant="outline" onClick={() => void load()}>
          Try again
        </Button>
      </div>
    );
  }

  const nonTerminal = !TERMINAL_STATES.has(task.state);
  const investigationId =
    result?.investigation_id ?? progress?.investigation_id ?? evidence?.investigation_id ?? null;

  return (
    <div className="space-y-10">
      <section aria-label="Task">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="min-w-0 break-all text-xl font-semibold leading-snug text-fg">
            {task.objective}
          </h1>
          {stateBadge(task.state)}
        </div>
        <p className="mt-2 font-mono text-xs text-fg-faint">
          Task {shortAddress(task.task_id, 8, 8)}
          {task.created_at ? ` · created ${formatUtcShort(task.created_at)}` : ""}
          {task.updated_at && task.updated_at !== task.created_at
            ? ` · updated ${formatUtcShort(task.updated_at)}`
            : ""}
        </p>
        {task.subject?.mint && (
          <p className="mt-2 text-sm text-fg-muted">
            Token{" "}
            <a
              href={solscanAccountUrl(task.subject.mint)}
              target="_blank"
              rel="noreferrer"
              className="font-mono text-accent underline-offset-4 hover:underline"
            >
              {shortAddress(task.subject.mint, 8, 8)}
            </a>
          </p>
        )}
        {task.success_criteria && task.success_criteria.length > 0 && (
          <div className="mt-3">
            <p className="font-mono text-label uppercase tracking-[0.18em] text-fg-muted">
              Success criteria
            </p>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm leading-relaxed text-fg-muted">
              {task.success_criteria.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
        )}
        {task.budgets && (
          <p className="mt-3 text-xs text-fg-faint">
            Budgets:{" "}
            {Object.entries(task.budgets)
              .map(([k, v]) => `${k} ${formatInt(typeof v === "number" ? v : null)}`)
              .join(" · ")}
          </p>
        )}
        {investigationId && (
          <p className="mt-3">
            <Link
              href={`/investigations/${investigationId}`}
              className="text-sm text-accent underline-offset-4 hover:underline"
            >
              Open the investigation this task produced →
            </Link>
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          {(task.state === "needs_user_input" ||
            progress?.needs_user_input) && (
            <Button
              disabled={actionBusy}
              onClick={() => void runControl(() => continueTask(task.task_id))}
            >
              Continue task
            </Button>
          )}
          {nonTerminal && (
            <Button
              variant="destructive"
              disabled={actionBusy}
              onClick={() => void runControl(() => cancelTask(task.task_id))}
            >
              Cancel task
            </Button>
          )}
        </div>
      </section>

      <section aria-label="Progress">
        <h2 className="font-mono text-label uppercase tracking-[0.18em] text-fg-muted">
          Progress
        </h2>
        {!progress ? (
          <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
            No progress recorded yet — this task hasn&apos;t started
            running.
          </p>
        ) : (
          <div className="mt-3 space-y-3 text-sm leading-relaxed text-fg-muted">
            <p>
              <span className="font-medium text-fg">Stage:</span>{" "}
              {progress.stage}
              {progress.investigation_status
                ? ` · investigation ${progress.investigation_status}`
                : ""}
            </p>
            {(progress.trying_to_establish ?? []).length > 0 && (
              <div>
                <p className="font-medium text-fg">Trying to establish</p>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {(progress.trying_to_establish ?? []).map((t, i) => (
                    <li key={i}>{t}</li>
                  ))}
                </ul>
              </div>
            )}
            {(progress.completed_actions ?? []).length > 0 && (
              <div>
                <p className="font-medium text-fg">Actions taken</p>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {(progress.completed_actions ?? []).map((a, i) => (
                    <li key={i}>
                      {a.tool ?? "action"}
                      {a.status ? ` — ${a.status}` : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {(progress.sources ?? []).length > 0 && (
              <div>
                <p className="font-medium text-fg">Sources</p>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {(progress.sources ?? []).map((s, i) => (
                    <li key={i}>
                      {s.area ?? "source"}
                      {s.status ? ` — ${s.status}` : ""}
                      {s.detail ? `: ${s.detail}` : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {progress.waiting && (
              <p>
                <span className="font-medium text-fg">Waiting:</span>{" "}
                {progress.waiting}
              </p>
            )}
            {progress.needs_user_input && progress.needs_input_reason && (
              <p>
                <span className="font-medium text-fg">Needs your input:</span>{" "}
                {progress.needs_input_reason}
              </p>
            )}
            <p className="text-xs text-fg-faint">
              Tool calls used: {progress.tool_calls} · actions completed:{" "}
              {progress.actions_completed} · remaining budget:{" "}
              {progress.remaining_budget.tool_calls} tool calls,{" "}
              {progress.remaining_budget.actions} actions
            </p>
          </div>
        )}
      </section>

      <section aria-label="Result">
        <h2 className="font-mono text-label uppercase tracking-[0.18em] text-fg-muted">
          Result
        </h2>
        {!result ? (
          <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
            {task.state === "failed"
              ? "No result — this task failed before producing one. The progress above shows what it did."
              : task.state === "cancelled"
                ? "No result — this task was cancelled before producing one."
                : "No result yet — this task hasn't finished."}
          </p>
        ) : (
          <div className="mt-3 space-y-3 text-sm leading-relaxed text-fg-muted">
            {result.summary && <p className="text-fg">{result.summary}</p>}
            {result.termination && (
              <p>
                <span className="font-medium text-fg">Ended:</span>{" "}
                {result.termination}
                {result.termination_reason
                  ? ` — ${result.termination_reason}`
                  : ""}
              </p>
            )}
            {(result.gaps ?? []).length > 0 && (
              <div>
                <p className="font-medium text-fg">Gaps</p>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {(result.gaps ?? []).map((g, i) => (
                    <li key={i}>{g.what ?? "gap"}</li>
                  ))}
                </ul>
              </div>
            )}
            {(result.unknowns ?? []).length > 0 && (
              <div>
                <p className="font-medium text-fg">Unknowns</p>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {(result.unknowns ?? []).map((u, i) => (
                    <li key={i}>{u}</li>
                  ))}
                </ul>
              </div>
            )}
            {(result.conflicts ?? []).length > 0 && (
              <div>
                <p className="font-medium text-fg">Conflicts</p>
                <ul className="mt-1 list-disc space-y-1 pl-5">
                  {(result.conflicts ?? []).map((c, i) => (
                    <li key={i}>{c.detail ?? "conflict"}</li>
                  ))}
                </ul>
              </div>
            )}
            {result.attribution && (
              <p className="text-xs text-fg-faint">{result.attribution}</p>
            )}
          </div>
        )}
      </section>

      <section aria-label="Evidence and action history">
        <h2 className="font-mono text-label uppercase tracking-[0.18em] text-fg-muted">
          Evidence &amp; action history
        </h2>
        {!evidence || !evidence.classification ? (
          <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
            No classified evidence attached to this task yet.
          </p>
        ) : (
          <div className="mt-3 space-y-4">
            {evidence.evidence_refs.length > 0 && (
              <div>
                <p className="text-sm font-medium text-fg">Evidence references</p>
                <ul className="mt-1 space-y-1 text-sm text-fg-muted">
                  {evidence.evidence_refs.map((ref, i) => (
                    <li key={i} className="break-all font-mono text-xs">
                      {ref}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {evidence.classification.claims.length > 0 && (
              <div>
                <p className="text-sm font-medium text-fg">Claims</p>
                <ul className="mt-2 space-y-2">
                  {evidence.classification.claims.map((claim) => (
                    <li key={claim.id} className="border border-line p-3">
                      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                        {classificationBadge(claim.classification)}
                        <span className="text-sm text-fg">{claim.text}</span>
                      </div>
                      {claim.limitation && (
                        <p className="mt-1 text-xs text-fg-faint">
                          Limitation: {claim.limitation}
                        </p>
                      )}
                      {claim.inference_basis && (
                        <p className="mt-1 text-xs text-fg-faint">
                          Basis: {claim.inference_basis}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {evidence.classification.action_trace.length > 0 && (
              <div>
                <p className="text-sm font-medium text-fg">
                  Action history — what the agent did, in order
                </p>
                <ul className="mt-2 divide-y divide-line border-y border-line text-sm text-fg-muted">
                  {evidence.classification.action_trace.map((a, i) => (
                    <li key={a.action_id ?? i} className="py-2">
                      {a.tool ?? a.kind ?? "action"}
                      {a.status ? ` — ${a.status}` : ""}
                      {a.created_at ? ` · ${formatUtcShort(a.created_at)}` : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {evidence.classification.unknowns.length > 0 && (
              <div>
                <p className="text-sm font-medium text-fg">Still unknown</p>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-fg-muted">
                  {evidence.classification.unknowns.map((u, i) => (
                    <li key={i}>{u}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
