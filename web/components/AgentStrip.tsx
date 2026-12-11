"use client";

import Link from "next/link";

import { agentStripFromInvestigation } from "@/lib/agentStrip";
import { formatUtc } from "@/lib/format";
import type { Investigation } from "@/lib/types";

/**
 * L5 (readability programme, Phase 1): "How this was investigated"
 * strip for stored/seeded reports — the investigation page's agent
 * visibility where no live task panel exists.
 *
 * Live runs already show the linked task through AgentTaskProgress
 * (wired in InvestigationPage from the assistant turn's
 * `linked_task`); this strip mounts only when there is no linked
 * turn, so the two never duplicate. Everything it shows comes from
 * the stored investigation record via agentStripFromInvestigation
 * (web/lib/agentStrip.ts) — tools used from the stored action
 * trace when one exists, engine-run facts otherwise, the stored
 * task link and objective when the record carries them (F4), and
 * the recorded gaps stated plainly instead of filled in where
 * the record carries neither (direct engine checks, pre-F4
 * records, and the seeded JOB record).
 *
 * No risk tier, no safety score, no invented finding: the strip
 * presents the investigation's own trace and outcome, never a
 * conclusion about the token.
 *
 * Design (DESIGN.md): a sequence of steps is an ordered list with
 * hairline rules and mono numerals, never boxes. Non-interactive
 * elements carry no hover state.
 */
export function AgentStrip({
  investigation,
  objective,
}: {
  /** The stored investigation record. */
  investigation: Investigation;
  /**
   * The objective as the agent understood it, when the caller has
   * one (the linked turn's message on live runs). Null on stored
   * reports — no objective is stored on the record (tracker C3),
   * and the strip says so instead of inventing one.
   */
  objective?: string | null;
}) {
  const model = agentStripFromInvestigation(
    investigation,
    objective ?? null,
  );

  return (
    <section
      aria-label="How this was investigated"
      className="space-y-3 border border-border bg-surface/60 p-4 sm:p-5"
    >
      <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
        How this was investigated
      </h2>

      {model.objective ? (
        <p className="text-sm leading-relaxed text-fg">
          <span className="font-medium">What the agent understood: </span>
          {model.objective}
        </p>
      ) : (
        <p className="text-sm leading-relaxed text-fg-muted">
          <span className="font-medium text-fg">
            What the agent understood:{" "}
          </span>
          No objective was stored with this investigation — the record
          does not say what the agent was asked to do.
        </p>
      )}

      {model.source === "stored-trace" ? (
        <div>
          <p className="text-sm font-medium text-fg">Tools used</p>
          <ol className="mt-1">
            {model.tools.map((step, i) => (
              <li
                key={`${step.tool}-${i}`}
                className="flex items-start gap-3 border-t border-line py-2 text-sm leading-relaxed text-fg-muted first:border-t-0"
              >
                <span
                  aria-hidden
                  className="shrink-0 font-mono text-xs text-fg-faint"
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <span className="min-w-0">
                  <span className="text-fg">{step.label}</span>
                  {step.status ? (
                    <span className="font-mono text-[11px] uppercase tracking-wider text-fg-faint">
                      {" "}
                      — {step.status}
                    </span>
                  ) : null}
                  {step.at ? (
                    <span className="block font-mono text-xs text-fg-faint">
                      {formatUtc(step.at)}
                    </span>
                  ) : null}
                </span>
              </li>
            ))}
          </ol>
        </div>
      ) : model.source === "agent-task-no-trace" ? (
        <p className="text-sm leading-relaxed text-fg-muted">
          This report came from an agent task, but no plan or tool
          list is stored with this investigation — open the agent
          task record below for what the task recorded.
        </p>
      ) : (
        <p className="text-sm leading-relaxed text-fg-muted">
          This report came from a direct engine check, not an agent
          task. No plan or tool list is stored with it.
        </p>
      )}

      <p className="text-sm leading-relaxed text-fg-muted">
        <span className="font-medium text-fg">Ended: </span>
        {model.termination}
        {model.terminationReason
          ? ` — ${model.terminationReason}`
          : ""}
      </p>

      {model.completionStatus ? (
        <p className="text-sm leading-relaxed text-fg-muted">
          <span className="font-medium text-fg">Completion: </span>
          {model.completionStatus}
          {model.completionReason
            ? ` — ${model.completionReason}`
            : ""}
        </p>
      ) : null}

      {model.unknowns.length > 0 ? (
        <div>
          <p className="text-sm font-medium text-fg">Unknowns</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm leading-relaxed text-fg-muted">
            {model.unknowns.map((u, i) => (
              <li key={i}>{u}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {model.taskId ? (
        <p className="text-sm leading-relaxed text-fg-muted">
          <span className="font-medium text-fg">Agent task: </span>
          <Link
            href={`/tasks/${model.taskId}`}
            className="text-accent underline-offset-4 hover:underline"
          >
            Open the agent task record →
          </Link>
        </p>
      ) : (
        <p className="text-sm leading-relaxed text-fg-muted">
          No agent task is linked to this investigation — the stored
          record carries no task id, so the full task record cannot
          be opened from here.
        </p>
      )}

      <p className="font-mono text-xs text-fg-faint">
        Started {formatUtc(model.engine.startedAt)}
        {model.engine.coingeckoCalls !== null
          ? ` · ${model.engine.coingeckoCalls} CoinGecko calls this run`
          : ""}
      </p>
    </section>
  );
}
