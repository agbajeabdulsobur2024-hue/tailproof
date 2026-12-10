/**
 * "How this was investigated" strip — view-model derivation
 * (readability programme, Phase 1, lane L5).
 *
 * The strip renders ONLY what the stored investigation record
 * carries. It never invents a plan, a tool list, a termination
 * reason, or an objective.
 *
 * Open check (L5, 10 Dec 2026 — verified against the stored
 * record shape, backend/main.py, backend/agent_classification.py
 * and the frozen demo JOB fixture
 * evidence/judge/job-fixture-7d9b7560.json):
 *
 * - The stored investigation record carries NO task link. The
 *   `Investigation` type has no `task_id` field, and
 *   `GET /api/tasks` accepts only `limit`/`state` — there is no
 *   investigation→task lookup. The only task id lives on the
 *   assistant turn (`AssistantTurn.linked_task.task_id`), which
 *   the investigation page already polls; the live-run panel
 *   (`AgentTaskProgress`) is wired to that and is untouched here.
 * - The record CAN carry a WS3 classification (`record
 *   ["classification"]`, attached by the completion hook), whose
 *   `action_trace` lists the tools the agent used — but the hook
 *   calls `classify_report` with no action trace and no
 *   evaluation, so for direct engine runs the trace is empty and
 *   completion is "unknown". A non-empty trace only ever arrives
 *   via the agent runtime's own task result, which is NOT stored
 *   on the investigation record. The strip therefore renders a
 *   trace when one is present and says so plainly when it is not.
 * - The demo JOB record (`7d9b7560e66d43beaeb0bc0062ca3cdb`)
 *   carries no task link, and its classification holds coverage
 *   (5 areas, all available) with an empty action trace and
 *   completion "unknown" — only the engine-run facts (started
 *   2026-12-10T18:27:12Z, 47.5 s, 68 CoinGecko calls) beyond
 *   that. Its strip is the engine-only form, with the
 *   missing-link gap stated, not filled. (The retired 3 Dec
 *   record `aa440eb7…` carried neither a task link nor a
 *   classification at all.)
 * - No objective is stored on any investigation record (tracker
 *   C3). Objective persistence needs a backend change outside
 *   this lane's files, so it is recorded as a Phase 2 gap; the
 *   strip states the absence instead of inventing an objective.
 *   When a caller does have an objective (the linked turn's
 *   message on live runs), it is rendered verbatim.
 *
 * Pure function, no I/O: the component test
 * (web/lib/agentStrip.test.mjs) asserts this derivation from
 * stored-record fixtures. The component itself
 * (web/components/AgentStrip.tsx) is a thin renderer of the model.
 */

import type {
  ClassificationAction,
  Investigation,
} from "./types";

/** One tool the agent used, from the stored action trace. */
export interface AgentStripToolStep {
  /** Raw tool name as stored (e.g. "investigate_token"). */
  tool: string;
  /** Plain-language label — what the agent did, not the internal
   *  function name. Wording mirrors PlanSteps.stepLabel
   *  (web/components/PlanSteps.tsx), which is module-private;
   *  keep the two identical when either changes. */
  label: string;
  /** Stored status, verbatim when present (never reinterpreted). */
  status: string | null;
  /** Stored timestamp, verbatim when present. */
  at: string | null;
}

/** Engine-run facts carried on every stored investigation record. */
export interface AgentStripEngineFacts {
  startedAt: string | null;
  durationS: number | null;
  coingeckoCalls: number | null;
  status: string;
  error: string | null;
}

export interface AgentStripModel {
  /**
   * Where the strip's content comes from:
   * - "stored-trace": the record's classification carries a
   *   non-empty action trace (tools used, from stored state).
   * - "engine-only": no trace on the record — the strip shows
   *   the engine-run facts and states the missing-link gap.
   */
  source: "stored-trace" | "engine-only";
  /** The objective as the agent understood it, when the caller
   *  has one (the linked turn's message). Null on stored reports:
   *  no objective is stored on the record (C3). */
  objective: string | null;
  /** True when no objective is available anywhere reachable —
   *  the strip states the gap instead of inventing one. */
  objectiveMissing: boolean;
  /** Tools used, from the stored action trace (empty when the
   *  record carries no trace). */
  tools: AgentStripToolStep[];
  /** How the run ended, from the stored record only:
   *  "Engine check completed" / "Engine check failed" /
   *  "Engine check <status>". Never a task termination — the
   *  task record is unreachable from the investigation record. */
  termination: string;
  /** The stored error, when the run failed. */
  terminationReason: string | null;
  /** Completion status/reason from the stored classification,
   *  when present (direct runs: "unknown" — no evaluator record
   *  was supplied; stated, never assumed complete). */
  completionStatus: string | null;
  completionReason: string | null;
  /** Unknowns from the stored classification, when present. */
  unknowns: string[];
  /** The recorded gap: the stored record carries no task link,
   *  so `GET /api/tasks/{id}` cannot be reached from it. Always
   *  true — the record shape has no task field. */
  taskLinkMissing: boolean;
  /** Engine-run facts from the stored record. */
  engine: AgentStripEngineFacts;
}

/**
 * Plain-language label for a stored tool name. Same wording as
 * PlanSteps.stepLabel — what the agent did, not the internal
 * function name. Unknown tools fall back to the tool name itself
 * rather than a generic label.
 */
export function agentStripToolLabel(tool: string | null): string {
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

function traceSteps(
  trace: ClassificationAction[] | null | undefined,
): AgentStripToolStep[] {
  const steps: AgentStripToolStep[] = [];
  for (const entry of trace ?? []) {
    if (!entry || typeof entry !== "object") continue;
    const tool = entry.tool;
    if (!tool) continue;
    steps.push({
      tool,
      label: agentStripToolLabel(tool),
      status: entry.status ?? null,
      at: entry.created_at ?? null,
    });
  }
  return steps;
}

/**
 * Derive the strip's view model from a stored investigation
 * record. `objective` is the linked turn/task objective when the
 * caller has one; pass null for stored/seeded reports, where no
 * objective exists on the record.
 */
export function agentStripFromInvestigation(
  inv: Investigation,
  objective: string | null,
): AgentStripModel {
  const classification = inv.classification ?? null;
  const tools = traceSteps(classification?.action_trace);
  const completion = classification?.completion ?? null;
  return {
    source: tools.length > 0 ? "stored-trace" : "engine-only",
    objective: objective ?? null,
    objectiveMissing: objective === null || objective === undefined,
    tools,
    termination:
      inv.status === "completed"
        ? "Engine check completed"
        : inv.status === "failed"
          ? "Engine check failed"
          : `Engine check ${inv.status}`,
    terminationReason: inv.error ?? null,
    completionStatus: completion?.status ?? null,
    completionReason: completion?.reason ?? null,
    unknowns: [...(classification?.unknowns ?? [])],
    // Open-check outcome: the stored record has no task field,
    // so no task id can be recovered from it. Recorded, not
    // worked around — there is no investigation→task lookup.
    taskLinkMissing: true,
    engine: {
      startedAt: inv.created_at ?? null,
      durationS: inv.duration_s ?? null,
      coingeckoCalls: inv.coingecko_calls_this_run ?? null,
      status: inv.status,
      error: inv.error ?? null,
    },
  };
}
