"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  isAuthDeniedError,
  isStoreUnavailableError,
  listTasks,
} from "@/lib/api";
import type { AgentTask } from "@/lib/types";
import { formatUtcShort, shortAddress, solscanAccountUrl } from "@/lib/format";

/**
 * Agent tasks (spec §3.1 Investigations / §3.2 parts 2 and 9): the
 * durable WS1/WS2/WS6 task surface the web never showed. The
 * assistant creates these tasks behind the scenes; this list makes
 * them visible — objective, state, subject token, timestamps —
 * with the detail page carrying progress, result, evidence and the
 * action trace.
 *
 * Same gating as Monitoring: the routes are decision-6 gated and
 * the web UI holds no key, so an unauthenticated browser gets the
 * honest gated panel, never a failure or fake data.
 */

const TERMINAL_STATES = new Set(["completed", "partial", "failed", "cancelled"]);

type Filter = "all" | "active" | "needs_input" | "completed" | "partial" | "failed" | "cancelled";

function bucketOf(state: string): Filter {
  if (state === "needs_user_input") return "needs_input";
  if (state === "completed") return "completed";
  if (state === "partial") return "partial";
  if (state === "failed") return "failed";
  if (state === "cancelled") return "cancelled";
  return "active";
}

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

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "active", label: "Active" },
  { value: "needs_input", label: "Needs input" },
  { value: "completed", label: "Completed" },
  { value: "partial", label: "Partial" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
];

type LoadState = "loading" | "gated" | "ready" | "error";

export function TaskListView() {
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [errorDetail, setErrorDetail] = useState<string | null>(null);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [filter, setFilter] = useState<Filter>("all");

  const load = useCallback(async () => {
    setLoadState("loading");
    setErrorDetail(null);
    try {
      setTasks(await listTasks(null, { limit: 50 }));
      setLoadState("ready");
    } catch (err) {
      if (isAuthDeniedError(err)) {
        setLoadState("gated");
      } else if (isStoreUnavailableError(err)) {
        setErrorDetail(err.message);
        setLoadState("error");
      } else {
        setLoadState("error");
      }
    }
  }, []);

  useEffect(() => {
    async function run() {
      await Promise.resolve();
      await load();
    }
    void run();
  }, [load]);

  const visible = useMemo(
    () =>
      filter === "all"
        ? tasks
        : tasks.filter((t) => bucketOf(t.state) === filter),
    [tasks, filter],
  );

  if (loadState === "loading") {
    return (
      <p className="border-y border-line py-4 text-sm text-fg-muted">
        Loading tasks…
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
          <Link href="/signin" className="text-accent underline-offset-4 hover:underline">
            Sign in
          </Link>{" "}
          to see your agent tasks here. Tasks already
          run behind the assistant today: ask the investigator about
          a token and the work is tracked as a durable task, with its
          own progress, result and evidence.
        </p>
        <p>
          <Link href="/settings" className="text-sm text-accent underline-offset-4 hover:underline">
            See access in Settings →
          </Link>
        </p>
      </div>
    );
  }

  if (loadState === "error") {
    return (
      <div className="space-y-3">
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          {errorDetail ?? "Tasks couldn't be loaded. Try again."}
        </p>
        <Button variant="outline" onClick={() => void load()}>
          Try again
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter tasks by state">
        {FILTERS.map((f) => (
          <Button
            key={f.value}
            variant={filter === f.value ? "default" : "outline"}
            size="sm"
            onClick={() => setFilter(f.value)}
          >
            {f.label}
          </Button>
        ))}
      </div>
      {visible.length === 0 ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          {tasks.length === 0
            ? "No tasks yet. Ask the investigator about a token — the work is tracked as a task."
            : "No tasks in this state."}
        </p>
      ) : (
        <ul className="divide-y divide-line border-y border-line">
          {visible.map((task) => (
            <li key={task.task_id} className="py-4">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <Link
                  href={`/tasks/${task.task_id}`}
                  className="min-w-0 break-all text-sm font-medium text-fg underline-offset-4 hover:text-accent hover:underline"
                >
                  {task.objective}
                </Link>
                {stateBadge(task.state)}
              </div>
              <p className="mt-1 text-xs text-fg-faint">
                {task.subject?.mint ? (
                  <>
                    <a
                      href={solscanAccountUrl(task.subject.mint)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-accent underline-offset-4 hover:underline"
                    >
                      {shortAddress(task.subject.mint, 8, 8)}
                    </a>
                    {" · "}
                  </>
                ) : null}
                {task.created_at
                  ? `created ${formatUtcShort(task.created_at)}`
                  : ""}
                {task.updated_at && task.updated_at !== task.created_at
                  ? ` · updated ${formatUtcShort(task.updated_at)}`
                  : ""}
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
