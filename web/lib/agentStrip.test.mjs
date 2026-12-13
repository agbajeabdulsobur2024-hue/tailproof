/**
 * Tests for the "How this was investigated" strip derivation
 * (web/lib/agentStrip.ts, readability programme Phase 1 lane L5).
 *
 * Run: node --test web/lib/agentStrip.test.mjs
 *
 * This is a plain .mjs file on purpose: the repo has no JS test
 * framework (no vitest/jest in web/package.json), and Node 24
 * runs TypeScript directly via type stripping, so the built-in
 * node:test runner needs no new dependency — the same pattern as
 * web/lib/plainLanguage.test.mjs.
 *
 * Note on scope: Node cannot import .tsx, so the JSX renderer
 * (web/components/AgentStrip.tsx) itself is not executed here.
 * What is asserted is the strip's content derivation — the part
 * that decides what the strip shows from the stored record — and
 * the renderer is a thin map over that model. The live render is
 * the independent verifier's check.
 *
 * Fixtures are stored-record shapes, never invented data:
 * - the retired 3 Dec JOB record
 *   (evidence/judge/job-fixture-aa440eb7-2026-12-03.json):
 *   investigation aa440eb7c9ec487884b20011717af3f9, started
 *   2026-12-03T11:06:31Z, 6.4 s, 15 CoinGecko calls, no
 *   classification, no task link.
 * - the demo JOB record (evidence/judge/job-fixture-7d9b7560.json,
 *   10 Dec 2026, R3 pointer swap): investigation
 *   7d9b7560e66d43beaeb0bc0062ca3cdb, started 2026-12-10T18:27:12Z,
 *   47.5 s, 68 CoinGecko calls, classification with coverage and
 *   completion "unknown" but an empty action trace, no task link.
 * - a stored-trace record: classification with an action trace,
 *   completion and unknowns, as the completion hook attaches them.
 * Variants (failed run, objective supplied) are derived by copying
 * and changing the relevant fields, so the tests prove the
 * derivation is record-driven, not hardcoded to JOB.
 */
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  agentStripFromInvestigation,
  agentStripToolLabel,
} from "./agentStrip.ts";

/** The retired 3 Dec JOB record's stored shape (top-level fields
 *  only — the strip reads the record, never the report body). */
function retiredJobRecord() {
  return {
    investigation_id: "aa440eb7c9ec487884b20011717af3f9",
    status: "completed",
    mint: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    pool: "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
    verdict:
      "Checks run as described below; no risk conclusion is drawn.",
    verdict_reason: null,
    coingecko_calls_this_run: 15,
    duration_s: 6.4,
    error: null,
    created_at: "2026-12-03T11:06:31Z",
    report: null,
    evidence_entries: [],
  };
}

/** Merge alias: main's F4 tests call the retired 3 Dec record
 *  `seededJobRecord()`; the swap renamed it `retiredJobRecord()`
 *  when the demo record took over. Same record, same shape. */
function seededJobRecord() {
  return retiredJobRecord();
}

/** The demo JOB record's stored shape (10 Dec 2026): a
 *  classification is present, but its action trace is empty and
 *  completion is "unknown" — the strip is still the engine-only
 *  form, with the completion state stated, not assumed. */
function demoJobRecord() {
  return {
    investigation_id: "7d9b7560e66d43beaeb0bc0062ca3cdb",
    status: "completed",
    mint: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    pool: "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
    verdict:
      "Checks run as described below; no risk conclusion is drawn.",
    verdict_reason: null,
    coingecko_calls_this_run: 68,
    duration_s: 47.5,
    error: null,
    created_at: "2026-12-10T18:27:12Z",
    report: null,
    evidence_entries: [],
    classification: {
      mint: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
      generated_at_utc: "2026-12-10T18:28:00Z",
      verdict: "Checks run as described below; no risk conclusion is drawn.",
      completion: {
        status: "unknown",
        reason:
          "This report does not say whether every check finished, so Tailproof does not claim it did.",
      },
      claims: [],
      coverage: [
        { area: "token_identity", status: "available" },
        { area: "pool_discovery", status: "available" },
        { area: "market_context", status: "available" },
        { area: "liquidity_measurement", status: "available" },
        { area: "on_chain_evidence", status: "available" },
      ],
      conflicts: [],
      unknowns: [],
      action_trace: [],
      attribution: {},
      violations: [],
    },
  };
}

/** A stored record whose classification carries an action trace. */
function storedTraceRecord() {
  return {
    ...retiredJobRecord(),
    classification: {
      mint: "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
      generated_at_utc: "2026-12-03T11:06:37Z",
      verdict: "Checks run as described below; no risk conclusion is drawn.",
      completion: {
        status: "partial",
        reason: "risk criterion left open: no risk conclusion is drawn",
      },
      claims: [],
      coverage: [],
      conflicts: [],
      unknowns: ["Liquidity lock status was not checked."],
      action_trace: [
        {
          action_id: "a1",
          tool: "investigate_token",
          kind: "tool_call",
          status: "completed",
          created_at: "2026-12-03T11:06:31Z",
        },
        {
          action_id: "a2",
          tool: "get_risk_findings",
          kind: "tool_call",
          status: "completed",
          created_at: "2026-12-03T11:06:35Z",
        },
        {
          action_id: "a3",
          tool: null,
          kind: "tool_call",
          status: "completed",
          created_at: "2026-12-03T11:06:36Z",
        },
      ],
      attribution: {},
      violations: [],
    },
  };
}

describe("agentStripFromInvestigation — retired JOB record", () => {
  it("renders the engine-only strip: no trace, no objective, gap recorded", () => {
    const model = agentStripFromInvestigation(retiredJobRecord(), null);
    assert.equal(model.source, "engine-only");
    assert.deepEqual(model.tools, []);
    assert.equal(model.objective, null);
    assert.equal(model.objectiveMissing, true);
    // Open-check outcome: the stored record carries no task link.
    assert.equal(model.taskLinkMissing, true);
    assert.equal(model.termination, "Engine check completed");
    assert.equal(model.terminationReason, null);
    assert.equal(model.completionStatus, null);
    assert.deepEqual(model.unknowns, []);
    // Engine-run facts come from the stored record, verbatim.
    assert.equal(model.engine.startedAt, "2026-12-03T11:06:31Z");
    assert.equal(model.engine.durationS, 6.4);
    assert.equal(model.engine.coingeckoCalls, 15);
    assert.equal(model.engine.status, "completed");
  });

  it("carries a supplied objective verbatim when the caller has one", () => {
    const model = agentStripFromInvestigation(
      retiredJobRecord(),
      "Investigate 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    );
    assert.equal(
      model.objective,
      "Investigate 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    );
    assert.equal(model.objectiveMissing, false);
  });
});

describe("agentStripFromInvestigation — demo JOB record", () => {
  it("renders the engine-only strip with completion unknown, not assumed", () => {
    const model = agentStripFromInvestigation(demoJobRecord(), null);
    assert.equal(model.source, "engine-only");
    assert.deepEqual(model.tools, []);
    assert.equal(model.taskLinkMissing, true);
    assert.equal(model.termination, "Engine check completed");
    assert.equal(model.completionStatus, "unknown");
    assert.equal(
      model.completionReason,
      "This report does not say whether every check finished, so Tailproof does not claim it did.",
    );
    assert.equal(model.engine.startedAt, "2026-12-10T18:27:12Z");
    assert.equal(model.engine.durationS, 47.5);
    assert.equal(model.engine.coingeckoCalls, 68);
    assert.equal(model.engine.status, "completed");
  });
});

describe("agentStripFromInvestigation — F4 task link + objective", () => {
  it("renders the task link and the stored objective from the record", () => {
    const record = {
      ...storedTraceRecord(),
      task_id: "2b4cff80e83f4aabae206a8e5417cee9",
      objective: "Investigate 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    };
    const model = agentStripFromInvestigation(record, null);
    assert.equal(model.taskId, "2b4cff80e83f4aabae206a8e5417cee9");
    assert.equal(model.taskLinkMissing, false);
    assert.equal(
      model.objective,
      "Investigate 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    );
    assert.equal(model.objectiveMissing, false);
  });

  it("prefers the stored objective over a caller-supplied one", () => {
    const record = {
      ...seededJobRecord(),
      task_id: "task-abc",
      objective: "Investigate the token, focus on risk",
    };
    const model = agentStripFromInvestigation(
      record,
      "A different caller message",
    );
    assert.equal(model.objective, "Investigate the token, focus on risk");
    assert.equal(model.taskId, "task-abc");
    assert.equal(model.taskLinkMissing, false);
  });

  it("falls back to the caller objective when the record has none", () => {
    const record = { ...seededJobRecord(), task_id: "task-abc" };
    const model = agentStripFromInvestigation(
      record,
      "Investigate 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    );
    assert.equal(model.taskId, "task-abc");
    assert.equal(model.taskLinkMissing, false);
    assert.equal(
      model.objective,
      "Investigate 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
    );
  });

  it("task link with no stored trace is not a direct engine check", () => {
    // Live shape observed 11 Dec 2026 (c703e259…): objective +
    // task_id stored, classification action_trace empty. The
    // strip must not call that a direct engine check.
    const record = {
      ...seededJobRecord(),
      task_id: "e8b6a598a9674aaf82f378ae299247e0",
      objective: "Investigate JOB.",
    };
    const model = agentStripFromInvestigation(record, null);
    assert.equal(model.source, "agent-task-no-trace");
    assert.equal(model.tools.length, 0);
    assert.equal(model.taskLinkMissing, false);
  });

  it("treats a blank stored task id / objective as absent", () => {
    const record = {
      ...seededJobRecord(),
      task_id: "   ",
      objective: "  ",
    };
    const model = agentStripFromInvestigation(record, null);
    assert.equal(model.taskId, null);
    assert.equal(model.taskLinkMissing, true);
    assert.equal(model.objective, null);
    assert.equal(model.objectiveMissing, true);
  });
});

describe("agentStripFromInvestigation — stored action trace", () => {
  it("renders tools used from the stored classification trace", () => {
    const model = agentStripFromInvestigation(storedTraceRecord(), null);
    assert.equal(model.source, "stored-trace");
    // The trace entry with no tool is dropped, never rendered as a
    // generic step.
    assert.equal(model.tools.length, 2);
    assert.equal(model.tools[0].tool, "investigate_token");
    assert.equal(model.tools[0].label, "Start an investigation");
    assert.equal(model.tools[0].status, "completed");
    assert.equal(model.tools[0].at, "2026-12-03T11:06:31Z");
    assert.equal(model.tools[1].tool, "get_risk_findings");
    assert.equal(
      model.tools[1].label,
      "Check what the investigation establishes about risk — no risk conclusion is drawn",
    );
    assert.equal(model.completionStatus, "partial");
    assert.equal(
      model.completionReason,
      "risk criterion left open: no risk conclusion is drawn",
    );
    assert.deepEqual(model.unknowns, [
      "Liquidity lock status was not checked.",
    ]);
    // The trace comes from the record, not from a task fetch — the
    // missing task link is still recorded.
    assert.equal(model.taskLinkMissing, true);
  });
});

describe("agentStripFromInvestigation — failed run", () => {
  it("states the failure and its stored error, never a success line", () => {
    const record = {
      ...retiredJobRecord(),
      status: "failed",
      error: "CoinGecko unavailable during market read.",
    };
    const model = agentStripFromInvestigation(record, null);
    assert.equal(model.source, "engine-only");
    assert.equal(model.termination, "Engine check failed");
    assert.equal(
      model.terminationReason,
      "CoinGecko unavailable during market read.",
    );
  });
});

describe("agentStripToolLabel", () => {
  it("labels known tools in plain language and falls back to the tool name", () => {
    assert.equal(
      agentStripToolLabel("investigate_token"),
      "Start an investigation",
    );
    assert.equal(
      agentStripToolLabel("get_liquidity_observations"),
      "Check liquidity — on-chain evidence",
    );
    assert.equal(agentStripToolLabel("some_future_tool"), "some_future_tool");
    assert.equal(agentStripToolLabel(null), "Planned step");
  });
});
