"use client";

import { Check, Circle, Loader2 } from "lucide-react";
import type { TaskPlan } from "@/lib/types";

/**
 * Gap 1 (9 Dec 2026): the agent's current plan, as carried on the
 * §13.2 progress view (`progress.plan`, built from the stored
 * task checkpoint in backend/progress.py). Rendered by both
 * panels that show a task — AgentTaskProgress (the live panel on
 * the pending/investigation pages) and TaskDetailView (/tasks/[id])
 * — so the plan is one component, one rendering, in both places.
 *
 * What is shown is the planner's own stored plan: its one-sentence
 * reasoning summary and its planned steps, each with the status
 * the backend derived from persisted state — Done (a completed
 * tool record matches the step's tool + arguments), In progress
 * (the step the agent is executing now), Planned (neither yet).
 * No score, no verdict language, no methodology change: the plan
 * is displayed, never reinterpreted. Null plan renders nothing —
 * a task that has planned nothing yet shows no plan section,
 * never an empty placeholder.
 *
 * Motion: the in-progress spinner is a status indicator, not a
 * keyboard-action animation; it reuses the Loader2 already used
 * for the panel's sending state. Step rows themselves do not
 * animate — the panel polls every 2.5s and rows update in place.
 */

/** Plain-language label for a planned tool (same wording as the
 *  AssistantPanel tool labels — what the agent did, not the
 *  internal function name). Unknown tools fall back to the tool
 *  name itself rather than a generic label. */
function stepLabel(tool: string | null): string {
  switch (tool) {
    case "investigate_token":
      return "Start an investigation";
    case "await_investigation":
      return "Check whether the investigation had finished";
    case "get_market_overview":
      return "Check market data — CoinGecko (stored report, not live)";
    case "get_liquidity_observations":
      return "Check liquidity — on-chain evidence";
    case "get_evidence":
      return "Look up stored evidence";
    case "get_risk_findings":
      return "Check what the investigation establishes about risk — no risk conclusion is drawn";
    case "analyse_volume_liquidity_relationship":
      return "Compare volume and liquidity side by side — no validated relationship assessed";
    case "compare_tokens":
      return "Compare two tokens (stored reports)";
    default:
      return tool ?? "Planned step";
  }
}

function StepStatusIcon({ status }: { status: string }) {
  if (status === "done") {
    return (
      <Check
        className="mt-0.5 size-3.5 shrink-0 text-ok"
        aria-hidden
      />
    );
  }
  if (status === "in_progress") {
    return (
      <Loader2
        className="mt-0.5 size-3.5 shrink-0 animate-spin text-accent"
        aria-hidden
      />
    );
  }
  return (
    <Circle
      className="mt-0.5 size-3.5 shrink-0 text-fg-faint"
      aria-hidden
    />
  );
}

function statusWord(status: string): string {
  if (status === "done") return "Done";
  if (status === "in_progress") return "In progress";
  return "Planned";
}

/** The purpose adds information only when it says something the
 *  plain-language label does not: the planner's purpose for the
 *  await step ("Check whether the background investigation
 *  finished.") is the label itself ("Check whether the
 *  investigation had finished"), so rendering both reads as a
 *  stutter. Near-duplicates are caught by word overlap (≥60% of
 *  the shorter text's words appear in the longer); a purpose
 *  that genuinely adds detail (e.g. "Retrieve the stored
 *  evidence for ev1.json.") still renders. */
function extraPurpose(label: string, purpose: string | null): string | null {
  if (!purpose) return null;
  const words = (s: string) =>
    new Set(
      s
        .toLowerCase()
        .replace(/[^a-z0-9\s]/g, " ")
        .split(/\s+/)
        .filter(Boolean),
    );
  const l = words(label);
  const p = words(purpose);
  if (p.size === 0) return null;
  let shared = 0;
  for (const w of p) if (l.has(w)) shared += 1;
  if (shared / Math.min(l.size, p.size) >= 0.6) return null;
  return purpose;
}

/** Display wording for a stored plan summary. The plan is shown as
 *  stored, never reinterpreted — with one founder-ordered exception
 *  (9 Dec 2026): the deterministic planner writes the await plan's
 *  summary while the investigation is running ("The investigation
 *  is running; await its result before reading any report."), and
 *  that wording is frozen in the task checkpoint. On a completed
 *  investigation it then reads as a live status next to a Stage
 *  line that says "investigation completed" and an await step
 *  marked DONE. The stored record is untouched; only the display
 *  drops the stale status clause, leaving the step description.
 *  The replacement reads correctly in both states: while running
 *  it is what the agent is doing; after completion it is the step
 *  that was taken. Any other summary renders verbatim. */
function displaySummary(summary: string): string {
  if (
    summary ===
    "The investigation is running; await its result before reading any report."
  ) {
    return "Await the investigation's result before reading any report.";
  }
  return summary;
}

export function PlanSteps({ plan }: { plan: TaskPlan | null }) {
  if (!plan || plan.steps.length === 0) return null;
  return (
    <div>
      <p className="font-medium text-fg">Plan</p>
      {plan.reasoning_summary ? (
        <p className="mt-1">{displaySummary(plan.reasoning_summary)}</p>
      ) : null}
      <ol className="mt-1.5 space-y-1.5">
        {plan.steps.map((step, i) => {
          const label = stepLabel(step.tool);
          const extra = extraPurpose(label, step.purpose);
          return (
            <li
              key={step.action_id ?? `${step.tool ?? "step"}-${i}`}
              className="flex items-start gap-2"
            >
              <StepStatusIcon status={step.status} />
              <span className="min-w-0">
                <span className="text-fg">
                  {label}
                  {extra ? ` — ${extra}` : ""}
                </span>{" "}
                <span className="font-mono text-[11px] uppercase tracking-wider text-fg-faint">
                  {statusWord(step.status)}
                </span>
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
