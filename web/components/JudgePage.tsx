"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { DetailPanel, type WorkspaceSelection } from "@/components/DetailPanel";
import type { EvidenceRefId } from "@/components/EvidenceIndex";
import { InvestigationWorkspace } from "@/components/InvestigationWorkspace";
import type { WorkspaceMode } from "@/components/ReportView";
import {
  Button,
  ClassificationPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import {
  fetchAssistantTurn,
  isAuthDeniedError,
  isStoreUnavailableError,
  startAgentInvestigation,
} from "@/lib/api";
import { JOB_INVESTIGATION_ID, JOB_MINT } from "@/lib/constants";
import jobFixture from "@/lib/job-fixture.json";
import { formatUtcShort } from "@/lib/format";
import type { EvidenceEntry, Investigation } from "@/lib/types";

/** The frozen seeded JOB record, bundled with the page — fixture
 *  mode renders from this import and makes zero runtime fetches.
 *  It is the real stored record (see evidence/judge/
 *  job-fixture-aa440eb7.provenance.json); the cast only bridges
 *  the JSON import to the Investigation type. */
const FIXTURE_INVESTIGATION = jobFixture as unknown as Investigation;
const FIXTURE_SHA256 =
  "be9a4dd47244fee229e0430ee6b490ccee84d967aae7c567a40a6f2a86b48c78";

const POLL_MS = 2500;
const LIVE_HARD_TIMEOUT_MS = 600_000;

/** Live run states: idle → starting → running → handed over
 *  (router.replace to the report) or failed. The elapsed timer
 *  starts on submit and stops at handover; the target is 60–90 s. */
type LiveState = "idle" | "starting" | "running" | "failed";

function formatElapsed(ms: number): string {
  const total = Math.floor(ms / 1000);
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return minutes > 0 ? `${minutes}m ${seconds}s` : `${seconds}s`;
}

/**
 * Judge verification — the 60–90 second zero-key path.
 *
 * Live mode (default `/judge`): one button runs a live JOB
 * investigation through the same web-to-agent path the mint form
 * uses (POST /api/assistant, async turn; the pending page's
 * polling contract), then hands over to the report page. No
 * sign-in, no API key, no env config.
 *
 * Fixture mode (`/judge?demo=1`): replays the frozen seeded JOB
 * record from a bundled import — zero runtime fetches — through
 * the same InvestigationWorkspace (ReportHeader + ReportView +
 * spine rail) the live report page uses, so the classifications
 * table is the same table. No assistant panel, no walkthrough:
 * nothing on this page can make a network call in fixture mode.
 *
 * No score, no safe/scam verdict, ever — the verdict shown is
 * the engine's own text.
 */
export function JudgePage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const demo = searchParams.get("demo") === "1";

  const [liveState, setLiveState] = useState<LiveState>("idle");
  const [liveError, setLiveError] = useState<string | null>(null);
  const [liveStage, setLiveStage] = useState<string | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [mode, setMode] = useState<WorkspaceMode>("understand");
  const [selection, setSelection] = useState<WorkspaceSelection | null>(null);

  const startedAtRef = useRef<number | null>(null);
  const handedOverRef = useRef(false);

  // Elapsed timer: ticks while a live run is in flight.
  useEffect(() => {
    if (liveState !== "starting" && liveState !== "running") return;
    const timer = setInterval(() => {
      if (startedAtRef.current !== null) {
        setElapsedMs(Date.now() - startedAtRef.current);
      }
    }, 250);
    return () => clearInterval(timer);
  }, [liveState]);

  const runLive = useCallback(async () => {
    if (liveState === "starting" || liveState === "running") return;
    setLiveError(null);
    setLiveStage(null);
    setLiveState("starting");
    startedAtRef.current = Date.now();
    setElapsedMs(0);
    handedOverRef.current = false;
    try {
      const key =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `judge-${Date.now()}`;
      const turn = await startAgentInvestigation(JOB_MINT, {
        idempotencyKey: key,
      });
      setLiveState("running");
      const deadline = Date.now() + LIVE_HARD_TIMEOUT_MS;
      let failures = 0;
      // Poll the turn until the linked agent task reports an
      // investigation id — the pending page's contract (2.5 s
      // poll, exponential backoff to 30 s, 600 s hard timeout).
      for (;;) {
        if (Date.now() > deadline) {
          throw new Error("timeout");
        }
        try {
          const view = await fetchAssistantTurn(turn.turn_id);
          failures = 0;
          setLiveStage(
            view.progress?.state_label ?? view.progress?.stage ?? view.state,
          );
          const linked = view.linked_task ?? null;
          if (linked?.investigation_id && !handedOverRef.current) {
            handedOverRef.current = true;
            // Hand over with the turn id, like the pending page:
            // the report page then shows the agent task's live
            // progress while the investigation runs to completion.
            router.replace(
              `/investigations/${linked.investigation_id}?turn=${encodeURIComponent(turn.turn_id)}`,
            );
            return;
          }
          const linkedDone =
            linked !== null &&
            ["completed", "failed", "cancelled"].includes(linked.state);
          const turnDone = ["completed", "failed", "cancelled"].includes(
            view.state,
          );
          if (linkedDone || (turnDone && linked === null)) {
            throw new Error("ended-without-investigation");
          }
          if (view.state === "failed" || view.state === "cancelled") {
            throw new Error("ended-without-investigation");
          }
        } catch (err) {
          if (
            err instanceof Error &&
            (err.message === "timeout" ||
              err.message === "ended-without-investigation")
          ) {
            throw err;
          }
          failures += 1;
          if (failures > 5) throw err;
        }
        await new Promise((resolve) =>
          setTimeout(
            resolve,
            Math.min(POLL_MS * 2 ** Math.max(0, failures - 1), 30_000),
          ),
        );
      }
    } catch (err) {
      setLiveState("failed");
      setLiveError(
        err instanceof Error && err.message === "timeout"
          ? "The live investigation did not finish within 10 minutes. Try again, or check the frozen replay below — it needs no network."
          : isStoreUnavailableError(err)
            ? err.message
            : isAuthDeniedError(err)
              ? "The live investigation needs sign-in on this deployment right now. The frozen replay below still works — it needs no network."
              : "That live investigation couldn't be started. Check again in a moment, or use the frozen replay below — it needs no network.",
      );
    }
  }, [liveState, router]);

  const selectPool = useCallback((poolAddress: string) => {
    setSelection({ kind: "pool", poolAddress });
  }, []);
  const selectEvidence = useCallback((ref: EvidenceRefId) => {
    setSelection({ kind: "evidence", ref });
  }, []);
  const selectRecord = useCallback((entry: EvidenceEntry) => {
    setSelection({ kind: "record", entry });
  }, []);
  const closeSelection = useCallback(() => setSelection(null), []);
  const backToSection = useCallback((sectionId: string) => {
    document
      .getElementById(sectionId)
      ?.scrollIntoView({ behavior: "auto", block: "start" });
  }, []);
  const backToReport = useCallback(() => {
    setSelection(null);
    document
      .getElementById("judge-report")
      ?.scrollIntoView({ behavior: "auto", block: "start" });
  }, []);

  const running = liveState === "starting" || liveState === "running";

  return (
    <div className="mx-auto max-w-3xl space-y-8 md:space-y-10">
      <section aria-label="Judge verification" className="border-b border-border pb-8 md:pb-10">
        <p>
          <ClassificationPill
            tone="accent"
            label="Judge verification · no keys · no sign-in"
          />
        </p>
        <h1 className="mt-[22px] text-[28px] font-bold leading-[1.2] tracking-[-0.025em] text-ink">
          Run Tailproof
          <br />
          <span className="text-accent">in 60–90 seconds on a warm run.</span>
        </h1>
        <p className="mt-4 max-w-[34em] text-sm leading-[1.6] text-muted">
          Two ways in. Live runs a fresh JOB investigation on the
          deployed app and shows the classifications table when it
          lands. The frozen replay shows the same table from the
          seeded JOB record — no network calls at all. The 60–90
          second target is for a warm run with checkpoints already
          present; a cold first run after a deploy can take longer.
        </p>

        {demo ? (
          <div className="mt-4 rounded-[var(--radius-control)] border border-chip-partial-border bg-chip-partial-bg px-3.5 py-2 text-xs leading-relaxed text-chip-partial-text">
            <p>
              <b>Frozen replay, not a live investigation.</b> This
              page replays the seeded JOB record from 2026-12-03
              (investigation{" "}
              <span className="font-mono text-xs">aa440eb7…af3f9</span>,
              generated 2026-12-03T11:06:37Z). Nothing here is current
              market activity, and no network call was made to render
              it. This frozen record was generated before the
              conclusion block and the next-steps list existed, so
              this replay shows the report without them — the live
              report leads with both. What to check here instead: the
              classifications table — Boundary liquidity VERIFIED
              ($131,859.82 EXACT), Trading activity OBSERVED (999
              trades / $53,796.66 PARTIAL), Pool set OBSERVED, Token
              identity VERIFIED (MEDIUM), original vs copycat UNKNOWN.
            </p>
            <p className="mt-1 font-mono break-all">
              fixture sha256 {FIXTURE_SHA256}
            </p>
            <p className="mt-2">
              <Link
                href="/judge"
                className="text-accent underline-offset-4 hover:underline"
              >
                Run the live investigation instead →
              </Link>
            </p>
          </div>
        ) : (
          <SurfaceCard className="mt-[34px]">
            <EyebrowLabel>Live — fresh JOB investigation</EyebrowLabel>
            <p className="mt-3 text-sm leading-relaxed text-muted">
              Runs JOB (
              <span className="font-mono text-xs">
                9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump
              </span>
              ) through the agent runtime — the same path as pasting
              the mint on the home page. Target: 60–90 seconds from
              button to report on a warm run.
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <Button
                type="button"
                variant="primary"
                size="lg"
                disabled={running}
                onClick={runLive}
                className="h-11 px-5"
              >
                {running
                  ? `Running… ${formatElapsed(elapsedMs)}`
                  : "Run the live JOB investigation →"}
              </Button>
              {running && liveStage && (
                <span className="text-xs text-faint" aria-live="polite">
                  {liveStage}
                </span>
              )}
            </div>
            {liveState === "failed" && liveError && (
              <p className="mt-3 text-sm leading-relaxed text-chip-alert-text" role="alert">
                {liveError}
              </p>
            )}
            <p className="mt-3 text-xs leading-relaxed text-faint">
              No account. No wallet connection. No API key. What you
              should see: the conclusion first — what the evidence
              establishes, what remains unknown, and why caution is
              warranted — then the report&apos;s classifications table:
              boundary liquidity, trading activity, pool set, token
              identity and originality, each with its classification.
              A fresh live run finds more pools than the seeded
              record&apos;s 17 — pool count grows as new pools appear;
              the figures will differ from the frozen replay, and the
              classifications are what to check.
            </p>
            <p className="mt-3 text-sm">
              <Link
                href="/judge?demo=1"
                className="font-mono text-xs text-accent underline-offset-4 hover:underline"
              >
                Or check the frozen replay — no network needed →
              </Link>
            </p>
          </SurfaceCard>
        )}
      </section>

      {demo && (
        <section
          id="judge-report"
          aria-label="Frozen JOB replay"
          className="scroll-mt-20"
        >
          <div className="space-y-8">
            <InvestigationWorkspace
              investigation={FIXTURE_INVESTIGATION}
              mode={mode}
              onModeChange={setMode}
              onSelectPool={selectPool}
              onSelectEvidence={selectEvidence}
              onSelectRecord={selectRecord}
            />
            {selection && FIXTURE_INVESTIGATION.report && (
              <DetailPanel
                report={FIXTURE_INVESTIGATION.report}
                selection={selection}
                mode={mode}
                tokenLabel="JOB · Identity MEDIUM"
                onClose={closeSelection}
                onSelectEvidence={selectEvidence}
                onBackToSection={backToSection}
                backToAskLabel="Back to report"
                onBackToAsk={backToReport}
              />
            )}
            <p className="text-xs leading-relaxed text-faint">
              Seeded record: investigation{" "}
              <span className="font-mono">
                {JOB_INVESTIGATION_ID}
              </span>
              , generated{" "}
              {formatUtcShort(
                FIXTURE_INVESTIGATION.report?.generated_at_utc ?? null,
              )}
              . Verdict:{" "}
              <span className="text-muted">
                &ldquo;Checks run as described below; no risk conclusion
                is drawn.&rdquo;
              </span>{" "}
              The verdict above is the engine&apos;s own text; the live
              report frames it with the conclusion — what was
              established, what remains unknown, and the stance. The
              same record is served live at{" "}
              <Link
                href={`/investigations/${JOB_INVESTIGATION_ID}`}
                className="font-mono text-accent underline-offset-4 hover:underline"
              >
                /investigations/{JOB_INVESTIGATION_ID.slice(0, 8)}…
              </Link>{" "}
              and by the frozen fixture (
              <span className="font-mono">GET /api/judge/fixture</span>
              ).
            </p>
          </div>
        </section>
      )}
    </div>
  );
}
