"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import * as Dialog from "@radix-ui/react-dialog";
import { ArrowLeft, Loader2, MessageSquareText, X } from "lucide-react";
import Link from "next/link";
import { AssistantPanel } from "@/components/AssistantPanel";
import { InvestigationTrustPanel } from "@/components/AutonomySpecimen";
import { AgentTaskProgress } from "@/components/AgentTaskProgress";
import { DetailPanel, type WorkspaceSelection } from "@/components/DetailPanel";
import { InvestigationWorkspace } from "@/components/InvestigationWorkspace";
import { TimeComparisonView } from "@/components/TimeComparisonView";
import { CrossInvestigationTimeline } from "@/components/CrossInvestigationTimeline";
import type { CrossInvestigationRun } from "@/lib/relationshipGraph";
import {
  fetchTimeComparison,
  type TimeComparison,
} from "@/lib/time-comparison";
import {
  UnderstandVerifyProvider,
  useUnderstandVerify,
} from "@/components/UnderstandVerify";
import {
  WalkthroughCard,
  WalkthroughDemoLink,
  WalkthroughProvider,
  WalkthroughReentryLink,
} from "@/components/Walkthrough";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Button as TelemetryButton,
  ClassificationPill,
} from "@/components/ui/telemetry";
import type { EvidenceRefId } from "@/components/EvidenceIndex";
import type { WorkspaceMode } from "@/components/ReportView";
import {
  fetchAssistantTurn,
  fetchInvestigation,
  isStoreUnavailableError,
  startAgentInvestigation,
} from "@/lib/api";
import {
  getInvestigationTurnId,
  setCurrentInvestigationId,
  setInvestigationTurnId,
  setPendingInvestigation,
} from "@/lib/persistence";
import type {
  AssistantTurn,
  EvidenceEntry,
  Investigation,
} from "@/lib/types";
/* Beginner readability (slice 1): the guided questions are
   derived from this investigation's own report, so a beginner
   taps a question about what was actually found. */
import {
  firstQuestionChip,
  guidedQuestions,
  type GuidedQuestion,
} from "@/lib/plainLanguage";
import { formatUtc, shortAddress } from "@/lib/format";
import { cn } from "@/lib/utils";

const POLL_MS = 2500;

/**
 * Polling contract (API_CONTRACT.md §1 + acceptance defect D6).
 *
 * POST /api/investigate → 202 → poll GET /api/investigations/{id}
 * every 2.5s until the record reaches completed/failed. The engine
 * run takes ~25s live and has a 600s hard timeout, after which the
 * record becomes failed (a record left running at backend startup
 * is reconciled to failed) — so this page also stops polling after
 * 600s from the run's start and says so, instead of polling forever.
 *
 * D6 — transient fetch failures must never end the investigation
 * silently. A failed poll attempt is retried with exponential
 * backoff (2.5s → 5s → 10s → 20s → 30s cap), attempts unbounded
 * inside the 600s hard timeout, and the retry state is surfaced
 * honestly ("Connection interrupted — retrying, attempt N") while
 * the last-known record stays on screen. The poll loop only runs
 * once a record has loaded with status "running", so a failure
 * there is transient by construction (the record existed moments
 * ago); a failure on the very first load is a terminal load error
 * with a manual "Try loading again".
 */
const POLL_HARD_TIMEOUT_MS = 600_000;
const POLL_MAX_BACKOFF_MS = 30_000;

const RUNNING_NOTE =
  "The engine works through identity, market, liquidity, and classification; this page updates automatically when the report lands.";

/** The example question carried by the ASK strip (terminal.html
 *  §6). A real question about this investigation's own figures, not
 *  a generic prompt. Fallback only: once the report has loaded,
 *  the strip shows Q1's chip text instead (see exampleQuestion
 *  in InvestigationPageInner). */
const EXAMPLE_QUESTION =
  "Why is the deployer's share still unknown?";

/** Desktop breakpoint for the 3-column workspace (spec §6.2):
 *  >= 1280px the assistant is a docked rail; below it the
 *  assistant opens from the docked trigger in a Dialog. */
function useIsXl() {
  const [isXl, setIsXl] = useState(
    () =>
      typeof window === "undefined" ||
      window.matchMedia("(min-width: 1280px)").matches,
  );
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1280px)");
    const onChange = () => setIsXl(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return isXl;
}

/** Prompt suggestion chips above the assistant input bar
 *  (spec §6.1.5) — the panel's own follow-up questions, as chips.
 *  Fallback only: once the report has loaded, the guided
 *  questions (derived from that report) replace these. */
const PROMPT_CHIPS = [
  "What remains unverified?",
  "What should we investigate next?",
  "Explain this in plain English.",
];

/**
 * Citation jump targets (spec §6.1.5): field references an
 * assistant reply may cite, mapped to the spine section that holds
 * the matching evidence. Evidence cards carry no DOM ids of their
 * own, so the jump lands on the section (the EvidenceIndex
 * sectionAnchor values are these same ids).
 */
const CITATION_TARGETS: { ref: string; label: string; targetId: string }[] = [
  { ref: "pools_discovered", label: "pools discovered", targetId: "liquidity" },
  { ref: "PumpSwap", label: "PumpSwap", targetId: "liquidity" },
  { ref: "boundary_liquidity", label: "boundary liquidity", targetId: "liquidity" },
  { ref: "first-24h volume", label: "first-24h volume", targetId: "trading" },
  { ref: "E4 evidence", label: "E4 evidence", targetId: "evidence" },
  { ref: "E5 evidence", label: "E5 evidence", targetId: "evidence" },
];

/**
 * Assistant-rail extras (spec §6.1.5): prompt suggestion chips and
 * interactive citation jump pills, rendered above the assistant
 * panel in the rail — on desktop above the docked panel, in the
 * Dialog above the panel below xl.
 *
 * Beginner readability (slice 1): when `guided` is provided, the
 * chips are the guided questions — the chip shows the short label
 * and sends the FULL question, so the backend's deterministic
 * guided answers can match it. When no report has loaded yet,
 * the static PROMPT_CHIPS are the fallback.
 *
 * NOTE (cross-file): parsing field references *inside* assistant
 * replies into pills needs AssistantPanel's message rendering,
 * which this file does not own. These pills are the rail-level
 * equivalent: the same known references, with the spec's exact
 * click behaviour (switch to Evidence, smooth-scroll to the
 * matching section, highlight its border for 1500ms).
 */
function AssistantRailExtras({
  disabled,
  onAsk,
  onCite,
  guided,
}: {
  disabled: boolean;
  onAsk: (question: string) => void;
  onCite: (targetId: string) => void;
  guided?: GuidedQuestion[];
}) {
  const chips: { label: string; question: string }[] =
    guided && guided.length > 0
      ? guided.map((g) => ({ label: g.chip, question: g.question }))
      : PROMPT_CHIPS.map((q) => ({ label: q, question: q }));
  return (
    <div className="space-y-2 border-b border-border pb-3">
      {/* F1 (readability programme): the chips wrap instead of
          scrolling horizontally — in the 380px rail the row
          clipped the last chip ("What is still…") at the panel
          edge with no affordance that more was off-screen. Every
          chip is now visible without swiping. */}
      <div className="flex flex-wrap gap-1.5">
        {chips.map((c) => (
          <button
            key={c.label}
            type="button"
            onClick={() => onAsk(c.question)}
            disabled={disabled}
            className="rounded-[var(--radius-chip)] border border-border bg-ground px-3 py-1 text-xs text-muted hover:border-accent hover:text-accent disabled:opacity-50 cursor-pointer"
          >
            {c.label}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-faint">Jump to evidence:</span>
        {CITATION_TARGETS.map((c) => (
          <button
            key={c.ref}
            type="button"
            onClick={() => onCite(c.targetId)}
            aria-label={`Jump to evidence for ${c.label}`}
            className="cursor-pointer rounded-[var(--radius-chip)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <ClassificationPill tone="exact" label={c.label} />
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * Screen B — the investigation workspace — with Screen C (assistant)
 * as the ASK function (terminal.html §6).
 *
 * No floating chatbot: the assistant is reached through the ASK
 * docked strip at the foot of the page (md+) and, below xl, through
 * the docked bottom-right trigger that opens it in a Radix Dialog
 * (spec §6.2: slide-over on tablet, 85vh sheet on mobile). The
 * panel is docked beside the workspace at xl+ (sticky top-16,
 * w-[380px], border-l, bg-surface/60). The detail panel (pool
 * deep-dive / evidence detail / stored record) shares the
 * right-hand zone with the assistant at xl+: opening a deep-dive
 * swaps the zone to the panel, closing it returns to the assistant
 * with its transcript intact (the in-flow AssistantPanel instance
 * stays mounted; the Dialog instance restores the same persisted
 * transcript). Below xl the detail panel is a bottom sheet.
 *
 * Motion: none. View switching and scrolling after an ASK are
 * instant state changes — asking is a keyboard action and the
 * animate skill's gate forbids animating it. Citation jumps are
 * the exception: spec §6.1.5 requires smooth scrolling there.
 *
 * Understand/Verify + walkthrough mount points (integration
 * contract — the sibling modules are wired by the integration
 * agent, not built here):
 * - `mode` / `onModeChange`: the current mode, default
 *   'understand' (labelled "Verdict"). Controlled when `mode` is
 *   supplied; otherwise this page owns the state, defaulting to
 *   'understand' on every investigation, every visit. Switching
 *   never scrolls, never closes the detail panel, never clears a
 *   selection.
 * - The Verdict/Evidence switch is VerdictEvidenceTabs (spec
 *   §6.1.3), rendered by ReportHeader between the KPI grid and the
 *   Verdict & Reason card. It is no longer passed down as a
 *   `modeToggle` render function (removed 6 Dec 2026): the mode
 *   state still flows from this page through InvestigationWorkspace
 *   into ReportHeader, which renders the only Tabs instance.
 * - `walkthrough`: the sibling walkthrough node, rendered in the
 *   workspace header area. Spine sections carry
 *   data-walkthrough="identify|explore|interpret|verify" anchors.
 */
/**
 * Integration wiring (FE merge, 4 Dec 2026): the Understand/Verify
 * provider owns the mode for this investigation (Verdict default,
 * per-investigation, per-session). The inner page reads the mode
 * from that provider; the walkthrough provider sits inside it so
 * stage 4's "Switch to Evidence" / "Back to Verdict" try-it
 * buttons drive the same mode state. The "How to investigate"
 * re-entry link (WalkthroughReentryLink) renders in the workspace
 * header slot: the founder approved it 4 Dec 2026 ~15:08 WAT, and
 * it replays the live walkthrough from Identify on demand.
 */
export default function InvestigationPage({
  id,
  mode: controlledMode,
  onModeChange,
  walkthrough,
}: {
  id: string;
  mode?: WorkspaceMode;
  onModeChange?: (mode: WorkspaceMode) => void;
  walkthrough?: React.ReactNode;
}) {
  return (
    <UnderstandVerifyProvider investigationId={id}>
      <InvestigationPageInner
        id={id}
        mode={controlledMode}
        onModeChange={onModeChange}
        walkthrough={walkthrough}
      />
    </UnderstandVerifyProvider>
  );
}

function InvestigationPageInner({
  id,
  mode: controlledMode,
  onModeChange,
  walkthrough,
}: {
  id: string;
  mode?: WorkspaceMode;
  onModeChange?: (mode: WorkspaceMode) => void;
  walkthrough?: React.ReactNode;
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialQuestion = searchParams.get("q");
  const [inv, setInv] = useState<Investigation | null>(null);
  /* Beginner readability (slice 1): the guided questions are
     derived from this investigation's own report — a beginner
     taps a question about what was actually found. Until the
     report loads, the guided list is empty and the static
     PROMPT_CHIPS / EXAMPLE_QUESTION are the fallback. */
  const guided = useMemo(
    () => guidedQuestions(inv?.report ?? null),
    [inv?.report],
  );
  const exampleQuestion =
    firstQuestionChip(inv?.report ?? null) ?? EXAMPLE_QUESTION;
  const [error, setError] = useState<string | null>(null);
  // Dismissed at lg+: the close control in the panel header hides
  // the panel at desktop widths too. The resting state is panel
  // VISIBLE at lg (CSS), so a single boolean cannot express "closed
  // the panel at lg" without also changing the resting state.
  // Reopening (ASK strip submit, or the Ask entry) clears the flag.
  const [panelDismissed, setPanelDismissed] = useState(false);
  const [stripInput, setStripInput] = useState("");
  /** A question handed to the panel by the ASK strip, once per nonce. */
  const [askRequest, setAskRequest] = useState<{
    text: string;
    nonce: number;
  } | null>(null);
  const isXl = useIsXl();
  /** Assistant Dialog open state (< 1280px: slide-over / sheet). */
  const [assistantOpen, setAssistantOpen] = useState(false);
  /** Citation-highlight timer, cleared on unmount. */
  const highlightTimer = useRef<number | null>(null);
  useEffect(() => {
    return () => {
      if (highlightTimer.current !== null) {
        window.clearTimeout(highlightTimer.current);
      }
    };
  }, []);
  const [retrying, setRetrying] = useState(false);
  /** Deep-dive / evidence-detail selection (the detail panel). */
  const [selection, setSelection] = useState<WorkspaceSelection | null>(null);
  /** Time comparison (Insight 06): first vs latest completed run
   *  for this mint, rendered below the report. Null while loading
   *  and when the mint has fewer than two completed runs — a 404
   *  is the normal single-run case, so it renders nothing, not
   *  an error banner. The render below gates on the completed
   *  status and the mint, so a value fetched for a previous
   *  investigation never shows under a different one (no
   *  synchronous reset in the effect: that would be a cascading
   *  render). */
  const [timeComparison, setTimeComparison] =
    useState<TimeComparison | null>(null);
  useEffect(() => {
    if (inv?.status !== "completed" || !inv.mint) return;
    let cancelled = false;
    fetchTimeComparison(inv.mint)
      .then((comparison) => {
        if (!cancelled) setTimeComparison(comparison);
      })
      .catch(() => {
        if (!cancelled) setTimeComparison(null);
      });
    return () => {
      cancelled = true;
    };
  }, [inv?.status, inv?.mint]);

  /** Cross-investigation timeline (readability programme, Phase
   *  2, R2): the first and latest completed runs for this mint,
   *  fetched as stored records (pure reads, $0) once the time
   *  comparison names them. Null while loading and when the
   *  mint has fewer than two completed runs — a failed fetch
   *  renders nothing, not an error banner. Duplicate ids (one
   *  run serving as both first and latest) collapse to one. */
  const [crossRuns, setCrossRuns] = useState<
    CrossInvestigationRun[] | null
  >(null);
  useEffect(() => {
    if (inv?.status !== "completed" || !timeComparison) return;
    let cancelled = false;
    const ids = [
      ...new Set([
        timeComparison.first_investigation_id,
        timeComparison.latest_investigation_id,
      ]),
    ];
    Promise.all(
      ids.map((id) =>
        fetchInvestigation(id)
          .then((record) =>
            record.report !== null
              ? { investigationId: id, report: record.report }
              : null,
          )
          .catch(() => null),
      ),
    ).then((results) => {
      if (cancelled) return;
      const runs = results.filter(
        (run): run is CrossInvestigationRun => run !== null,
      );
      setCrossRuns(runs.length > 0 ? runs : null);
    });
    return () => {
      cancelled = true;
    };
  }, [inv?.status, timeComparison]);

  /* ---- Verdict/Evidence mode: controlled when the parent passes
     `mode`, otherwise owned by UnderstandVerifyProvider (default
     'understand', labelled "Verdict", reset per investigation).
     The Tabs control (VerdictEvidenceTabs, spec §6.1.3) is
     rendered by ReportHeader; it changes the mode through
     onModeChange. This page funnels every mode change through
     handleModeChange so the controlled and provider paths behave
     identically. ---- */
  const { mode: providerMode, setMode } = useUnderstandVerify();
  const mode: WorkspaceMode = controlledMode ?? providerMode;
  const handleModeChange = useCallback(
    (next: WorkspaceMode) => {
      if (onModeChange) onModeChange(next);
      else setMode(next);
    },
    [onModeChange, setMode],
  );

  /* ---- Polling state (D6 + 600s hard timeout). ---- */
  /** Consecutive failed poll attempts (resets on any success). */
  const [pollFailures, setPollFailures] = useState(0);
  /** A poll attempt failed and the loop is backing off. */
  const [reconnecting, setReconnecting] = useState(false);
  /** Seconds until the next poll attempt, while reconnecting. */
  const [nextRetryIn, setNextRetryIn] = useState<number | null>(null);
  /** The 600s hard timeout was reached while still running. */
  const [timedOut, setTimedOut] = useState(false);
  /** Bumps to restart the poll loop (the timeout panel's
   *  "Check again"). */
  const [pollEpoch, setPollEpoch] = useState(0);

  /* ---- Linked agent task (PR 2, B3–B6). ----
   * The turn that started this investigation, when one did:
   * `?turn=` first (set by the pending page's handover), then
   * the persisted per-investigation link (reload without the
   * parameter). Direct/engine investigations have no turn, and
   * the panel simply does not render — absence is honest, not
   * an empty placeholder. The turn is polled while its linked
   * task runs, so the page shows the task's live progress,
   * completed actions and evidence, and its final result once
   * terminal. Polling is a pure read of persisted state. */
  const paramTurn = searchParams.get("turn");
  const [turn, setTurn] = useState<AssistantTurn | null>(null);
  // The turn id is derived at mount: `?turn=` first, then the
  // persisted per-investigation link. No effect is needed to
  // derive it — the value is stable for this page instance
  // (the route is keyed by investigation id).
  const [turnId] = useState<string | null>(
    () => paramTurn ?? getInvestigationTurnId(id),
  );
  // Persist the link for reloads without the parameter.
  useEffect(() => {
    if (turnId) setInvestigationTurnId(id, turnId);
  }, [id, turnId]);
  useEffect(() => {
    if (!turnId) return;
    const id = turnId;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    async function tick() {
      if (stopped) return;
      try {
        const view = await fetchAssistantTurn(id);
        if (stopped) return;
        setTurn(view);
        const linked = view.linked_task ?? null;
        const linkedDone =
          linked !== null &&
          ["completed", "partial", "failed", "cancelled"].includes(
            linked.state,
          );
        const turnDone = ["completed", "failed", "cancelled"].includes(
          view.state,
        );
        // Keep polling while the turn runs, or while the linked
        // task runs (the turn finishes first — it only starts
        // the task). A failed turn, or a terminal linked task,
        // ends the loop with the last-known view on screen.
        if (linkedDone || (turnDone && linked === null)) return;
        if (view.state === "failed" || view.state === "cancelled") {
          return;
        }
        timer = setTimeout(tick, POLL_MS);
      } catch {
        // Transient turn-poll failure: retry on the same
        // cadence as the investigation poll. The last-known
        // task view stays on screen; the investigation poll
        // above is unaffected.
        if (stopped) return;
        timer = setTimeout(tick, POLL_MS);
      }
    }
    void tick();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [turnId]);

  /** Fetch the record and store it. Throws on any fetch failure —
   *  callers decide whether the failure is terminal or transient.
   *  A loaded record becomes the current investigation, so it
   *  survives navigation and reload (localStorage, no backend
   *  call). */
  const fetchRecord = useCallback(async (investigationId: string) => {
    const record = await fetchInvestigation(investigationId);
    setInv(record);
    setError(null);
    setCurrentInvestigationId(record.investigation_id);
    return record;
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let failures = 0;
    /** Hard deadline: the run's start + 600s (the engine's hard
     *  limit). Falls back to first observation + 600s when the
     *  record carries no start time. */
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
        const record = await fetchRecord(id);
        if (stopped) return;
        failures = 0;
        setPollFailures(0);
        setReconnecting(false);
        setNextRetryIn(null);
        if (record.status === "running") {
          timer = setTimeout(tick, POLL_MS);
        }
        // completed / failed are terminal: the loop ends.
      } catch {
        if (stopped) return;
        // D6: transient failure — retry with backoff, never end the
        // investigation silently. The last-known record stays on
        // screen; the retry state is shown, not hidden.
        failures += 1;
        setPollFailures(failures);
        setReconnecting(true);
        const delay = Math.min(
          POLL_MS * 2 ** (failures - 1),
          POLL_MAX_BACKOFF_MS,
        );
        setNextRetryIn(Math.round(delay / 1000));
        timer = setTimeout(tick, delay);
      }
    }

    async function start() {
      try {
        const record = await fetchRecord(id);
        if (stopped) return;
        if (record.status === "running") {
          const startedAt = record.created_at
            ? Date.parse(record.created_at)
            : NaN;
          deadline = Number.isFinite(startedAt)
            ? startedAt + POLL_HARD_TIMEOUT_MS
            : Date.now() + POLL_HARD_TIMEOUT_MS;
          timer = setTimeout(tick, POLL_MS);
        }
      } catch (err) {
        // First load only: a failure here is a terminal load error
        // (unknown id, store down) with a manual retry — the record
        // never loaded, so there is nothing to keep polling.
        if (stopped) return;
        setError(
          isStoreUnavailableError(err)
            ? err.message
            : "That investigation couldn't be loaded. The link may be wrong, or the investigation may no longer be available. Try again, or start a new investigation.",
        );
      }
    }
    start();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [id, fetchRecord, pollEpoch]);

  const ready = inv?.status === "completed" || inv?.status === "failed";
  const identity = inv?.report?.identity;
  const tokenName = identity?.name ?? "Unknown token";
  const tokenSymbol = identity?.symbol;

  /** Why asking is disabled right now, if it is (terminal.html §6:
   *  a failed investigation disables ASK with the reason stated,
   *  instead of inviting a question it cannot answer). */
  const askDisabledReason =
    inv?.status === "failed"
      ? "No report to ask about — investigation failed."
      : inv?.status === "running"
        ? "The investigation is still running — you can ask once the report is ready."
        : null;

  /** Engine rules version, read from the investigation record —
   *  the first liquidity observation's classification version. */
  const rulesVersion =
    inv?.report?.liquidity_observations?.[0]?.classification_version ?? null;

  /** The ASK strip: hand the question to the panel, reopen it if
   *  dismissed, and bring it into view. Instant, no animation.
   *  Below xl the panel lives in the Dialog, so submit opens it. */
  function submitStrip(e: React.FormEvent) {
    e.preventDefault();
    const question = stripInput.trim();
    if (!question || askDisabledReason) return;
    setPanelDismissed(false);
    setStripInput("");
    setAskRequest({ text: question, nonce: Date.now() });
    if (!isXl) {
      setAssistantOpen(true);
      return;
    }
    document
      .getElementById("ask")
      ?.scrollIntoView({ behavior: "auto", block: "start" });
  }

  /** Hand a question to the assistant (prompt chips): reopen the
   *  panel if dismissed, and open the Dialog below xl. */
  function askQuestion(text: string) {
    const question = text.trim();
    if (!question || askDisabledReason) return;
    setPanelDismissed(false);
    setAskRequest({ text: question, nonce: Date.now() });
    if (!isXl) setAssistantOpen(true);
  }

  /** Citation jump (spec §6.1.5): switch the Tabs value to
   *  "evidence", smooth-scroll to the matching evidence section,
   *  and highlight its border for 1500ms. The delay lets the mode
   *  change settle and the Dialog close before scrolling. */
  function jumpToEvidence(targetId: string) {
    handleModeChange("verify");
    if (assistantOpen) setAssistantOpen(false);
    window.setTimeout(() => {
      const el = document.getElementById(targetId);
      if (!el) return;
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("border-accent", "bg-accent-tint/40");
      if (highlightTimer.current !== null) {
        window.clearTimeout(highlightTimer.current);
      }
      highlightTimer.current = window.setTimeout(() => {
        el.classList.remove("border-accent", "bg-accent-tint/40");
      }, 1500);
    }, 120);
  }

  /** Focus the docked panel's own input (R-32 focus-affordance):
   *  at lg, when the panel is visible, the ASK strip is an
   *  affordance that opens/focuses the panel instead of a second
   *  input. The panel input is reached through the DOM — the
   *  panel owns its ref. */
  function focusPanelInput() {
    document
      .getElementById("ask")
      ?.scrollIntoView({ behavior: "auto", block: "start" });
    setTimeout(() => {
      document
        .querySelector<HTMLElement>("#ask input")
        ?.focus();
    }, 0);
  }

  /** Retry a failed investigation as a NEW run for the same mint.

    Recovery (P0, 3 Dec 2026): a failed or timed-out run ends in a
    truthful terminal state, and the user can retry without
    creating an inconsistent record — the retry goes through the
    same agent journey as MintForm (PR 2, B1: async turn → agent
    task → engine), and the pending page hands over to the new
    investigation; the failed record stays in Recent with its own
    status and error, never mutated. */
  async function retryInvestigation() {
    if (!inv || retrying) return;
    setRetrying(true);
    setError(null);
    try {
      const key =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `retry-${Date.now()}`;
      const turn = await startAgentInvestigation(inv.mint, {
        idempotencyKey: key,
      });
      setPendingInvestigation({
        mint: inv.mint,
        turnId: turn.turn_id,
        sessionId: turn.session_id,
        objective: turn.message ?? `Investigate ${inv.mint}`,
        question: null,
        createdAt: Date.now(),
      });
      const params = new URLSearchParams({
        turn: turn.turn_id,
        mint: inv.mint,
      });
      if (turn.session_id) params.set("session", turn.session_id);
      router.push(`/investigations/pending?${params.toString()}`);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not retry this investigation.",
      );
      setRetrying(false);
    }
  }

  /** Manual retry for a failed first load (terminal load error). */
  function retryLoad() {
    setError(null);
    setTimedOut(false);
    setReconnecting(false);
    setPollFailures(0);
    setNextRetryIn(null);
    setPollEpoch((e) => e + 1);
  }

  /** The timeout panel's "Check again": resume polling once. */
  function resumePolling() {
    setTimedOut(false);
    setReconnecting(false);
    setPollFailures(0);
    setNextRetryIn(null);
    setPollEpoch((e) => e + 1);
  }

  const selectPool = useCallback((poolAddress: string) => {
    setSelection({ kind: "pool", poolAddress });
    setPanelDismissed(false);
  }, []);
  const selectEvidence = useCallback((ref: EvidenceRefId) => {
    setSelection({ kind: "evidence", ref });
    setPanelDismissed(false);
  }, []);
  const selectRecord = useCallback((entry: EvidenceEntry) => {
    setSelection({ kind: "record", entry });
    setPanelDismissed(false);
  }, []);
  const closeSelection = useCallback(() => setSelection(null), []);
  const backToSection = useCallback((sectionId: string) => {
    document
      .getElementById(sectionId)
      ?.scrollIntoView({ behavior: "auto", block: "start" });
  }, []);
  const backToAsk = useCallback(() => {
    setPanelDismissed(false);
    if (!isXl) {
      setAssistantOpen(true);
      return;
    }
    document
      .getElementById("ask")
      ?.scrollIntoView({ behavior: "auto", block: "start" });
  }, [isXl]);

  /* Walkthrough: the tour runs only on a completed investigation
     with a report (live data derives from the report; with no
     report the tour has nothing to teach from). The provider
     wraps the whole page so the card and demo link (in the
     workspace header slot) share its state; stage 4's try-it
     buttons drive the mode through the UnderstandVerify setter.
     The tour never auto-opens (F1, 10 Dec 2026). */
  const walkthroughReport = inv?.report ?? null;

  return (
    <WalkthroughProvider
      investigationId={id}
      report={walkthroughReport}
      onRequestModeChange={setMode}
    >
    {/* F1 D-F2-3: bottom clearance on phones for the full-width
        "Ask assistant" bottom bar (see the Dialog trigger below):
        the bar is ~52–70px tall with safe-area padding, so the
        page reserves 80px at the bottom and the last content can
        always scroll clear of it. */}
    <div className="mx-auto w-full max-w-4xl space-y-4 max-sm:pb-20 xl:max-w-[1440px]">
      {/* The page-level breadcrumb shows only while the report has
          not landed; for a completed investigation the compact
          command header in ReportHeader owns Row 1 (spec §6.1.1). */}
      {(!inv || inv.status !== "completed") && (
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-faint hover:text-ink"
        >
          <ArrowLeft className="size-4" aria-hidden />
          New investigation
        </Link>
      )}

      {error && !inv ? (
        <div className="border border-danger/40 p-4 sm:p-5">
          <p className="text-sm font-medium text-danger">
            Could not load this investigation
          </p>
          <p className="mt-1 text-sm text-fg-muted">{error}</p>
          <Button type="button" onClick={retryLoad} className="mt-3">
            Try loading again
          </Button>
        </div>
      ) : !inv ? (
        <div className="space-y-3" aria-label="Loading investigation">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : (
        <div className="space-y-8">
          {/* PR 2 (B3–B6): the agent task that started this
              investigation, when one did — live progress,
              completed actions and evidence while it runs, and
              its final result once terminal. Direct/engine
              investigations have no turn, so no panel renders. */}
          {turnId && (
            <AgentTaskProgress
              linked={turn?.linked_task ?? null}
              turnState={turn?.state ?? "queued"}
              objective={turn?.message ?? null}
              investigationHref={null}
              /* Panel-freeze fix: the task's stored progress
                 freezes at task end, so the panel's
                 "investigation …" line would stay "running"
                 after the engine finishes. The page polls the
                 investigation record itself — pass its live
                 status so the panel agrees with the report. */
              liveInvestigationStatus={inv.status}
            />
          )}

          {/* Non-completed identity line: the workspace header owns
              identity once the report lands; while running or
              failed only the mint is known. */}
          {inv.status !== "completed" && (
            <div>
              <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                {tokenName}
                {tokenSymbol ? (
                  <span className="text-fg-muted"> / {tokenSymbol}</span>
                ) : null}
              </h1>
              <p className="mt-1 font-mono text-xs text-fg-faint break-all">
                {inv.mint}
              </p>
              <p className="mt-1 text-xs text-fg-faint">
                Started {formatUtc(inv.created_at)}
              </p>
            </div>
          )}

          {inv.status === "running" && !timedOut && (
            <div className="py-2">
              <p className="flex items-center gap-2 text-sm font-medium">
                <Loader2 className="size-4 animate-spin text-accent" aria-hidden />
                Investigation running…
              </p>
              <p className="mt-2 text-sm leading-relaxed text-fg-muted">
                {RUNNING_NOTE}
              </p>
              {/* D6: the retry state is surfaced, not hidden. The
                  last-known record stays on screen; the run
                  continues on the server. */}
              {reconnecting && (
                <p
                  role="status"
                  className="mt-2 text-sm leading-relaxed text-warn"
                >
                  Connection interrupted while checking for the report
                  — retrying (attempt {pollFailures}
                  {nextRetryIn !== null
                    ? `, next check in ${nextRetryIn}s`
                    : ""}
                  ). The investigation keeps running on the server;
                  nothing was lost, and this page will update when the
                  report lands.
                </p>
              )}
              {/* Skeletons shaped like the report that will land
                  (R-34): overview line + DES rows, so the layout
                  does not jump when the report arrives. */}
              <div className="mt-3 space-y-2" aria-hidden>
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-11/12" />
                <Skeleton className="h-4 w-2/3" />
                <Skeleton className="h-4 w-3/4" />
              </div>
            </div>
          )}

          {inv.status === "running" && timedOut && (
            <div className="border border-warn/50 p-4 sm:p-5">
              <p className="text-sm font-medium text-fg">
                This investigation has been running for more than 10
                minutes
              </p>
              <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                The engine&apos;s hard limit is 10 minutes: a run that
                has not finished by then is marked failed on the
                server. The page stopped checking so it would not poll
                forever. Check again to resume, or retry as a new
                investigation.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button type="button" onClick={resumePolling}>
                  Check again
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void retryInvestigation()}
                  disabled={retrying}
                >
                  {retrying ? (
                    <Loader2 className="size-4 animate-spin" aria-hidden />
                  ) : null}
                  Retry as a new investigation
                </Button>
              </div>
            </div>
          )}

          {inv.status === "failed" && (
            <div className="border border-danger/40 p-4 sm:p-5">
              <p className="text-sm font-medium text-danger">
                Investigation failed
              </p>
              <p className="mt-1 text-sm text-fg-muted">
                This investigation failed, so no report was produced.
                The failure is recorded, not hidden. Try again, or
                investigate a different mint.
              </p>
              <Button
                type="button"
                onClick={() => void retryInvestigation()}
                disabled={retrying}
                className="mt-3"
              >
                {retrying ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                ) : null}
                Retry investigation
              </Button>
            </div>
          )}

          {/* The completed-investigation command header (Compare /
              Copy summary / Share, token title, hashes, KPI grid,
              verdict card) lives in ReportHeader (spec §6.1); the
              assistant below xl opens from the docked trigger in a
              Dialog (spec §6.2), not from an entry link here. */}

          {/* One assistant instance in all states, in the same tree
              position, so its state survives the running → completed
              transition, view switches, and breakpoint changes alike.
              At lg+ the right-hand zone shows the detail panel while
              a deep-dive is open and the assistant otherwise; the
              assistant stays mounted (hidden) so its transcript
              survives the swap. Below lg the detail panel is a
              bottom sheet and the assistant sits in flow after the
              spine. */}
          <div
            className={
              panelDismissed && !selection
                ? undefined
                : "xl:grid xl:grid-cols-[minmax(0,1fr)_380px] xl:gap-8"
            }
          >
            <div
              id="investigation-report"
              // F1 (readability programme): the O8 companion
              // spacing (max-sm:pt-8) is gone with the top-docked
              // mobile trigger it cleared — the trigger is now a
              // bottom bar on phones (see the Dialog trigger
              // below), so nothing docks over the top of the
              // report and no top clearance is needed. Desktop and
              // tablet geometry unchanged.
              className="min-w-0 scroll-mt-24"
            >
              {inv.status === "completed" && (
                <InvestigationWorkspace
                  investigation={inv}
                  mode={mode}
                  onModeChange={handleModeChange}
                  /* F1 (d): the agent strip moved up into the
                     workspace, directly after the header — the
                     gate is unchanged (no linked turn; live runs
                     already show the linked task above the
                     header), only the position moved. */
                  showAgentStrip={inv.status === "completed" && !turnId}
                  agentObjective={turn?.message ?? null}
                  walkthrough={
                    walkthrough ?? (
                      <>
                        <WalkthroughCard />
                        {/* The two text links share one row: the demo
                            link and the re-entry link are inline
                            buttons, so without a gap they run together
                            ("...2026-12-03How to investigate"). */}
                        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                          <WalkthroughDemoLink />
                          <WalkthroughReentryLink />
                        </div>
                      </>
                    )
                  }
                  onSelectPool={selectPool}
                  onSelectEvidence={selectEvidence}
                  onSelectRecord={selectRecord}
                />
              )}
              {inv.status === "completed" && (
                <div className="mt-12">
                  <InvestigationTrustPanel investigation={inv} />
                </div>
              )}
              {inv.status === "completed" && inv.mint && (
                <section
                  aria-label="Watch this token"
                  className="mt-12 border border-line p-4 md:p-5"
                >
                  <h2 className="text-base font-semibold">
                    Keep watching this token
                  </h2>
                  <p className="mt-2 text-sm leading-relaxed text-fg-muted">
                    This investigation goes stale the moment you
                    close it. Write a watch rule in plain words,
                    confirm the strict preview, and Tailproof
                    checks on its own — every check logged fired,
                    skipped or gap — and alerts you in the app
                    and on Telegram if your account is linked. It
                    never trades for you. Sign-in is needed to
                    create a rule; nothing is created until you
                    preview and confirm it.
                  </p>
                  <p className="mt-3">
                    <Link
                      href={`/monitoring?mint=${encodeURIComponent(inv.mint)}`}
                      className="inline-flex min-h-11 items-center border border-line-strong px-4 py-2 text-sm font-semibold transition-[background-color,transform] duration-150 ease-out-strong motion-reduce:active:scale-100 active:scale-[0.98]"
                    >
                      Watch this token
                    </Link>
                  </p>
                </section>
              )}
              {/* Time comparison (Insight 06): what changed since
                  the first memo for this mint — the first completed
                  run next to the latest one, below the report.
                  Renders only for a completed investigation whose
                  mint matches the fetched comparison; a single-run
                  mint shows nothing here. */}
              {inv.status === "completed" &&
              timeComparison?.mint === inv.mint ? (
                <div className="mt-12">
                  <TimeComparisonView comparison={timeComparison} />
                </div>
              ) : null}
              {/* Cross-investigation timeline (readability
                  programme, Phase 2, R2): the first and latest
                  runs' events on one timeline, with the run
                  comparison — what each run actually established.
                  Renders only once both stored run reports have
                  been fetched; a single-run mint shows nothing
                  here. */}
              {inv.status === "completed" &&
              crossRuns !== null &&
              crossRuns.length > 0 ? (
                <div className="mt-12">
                  <CrossInvestigationTimeline runs={crossRuns} />
                </div>
              ) : null}
            </div>

            <div
              id="ask"
              className="min-w-0 scroll-mt-24 xl:border-l xl:border-border xl:bg-surface/60 xl:pl-6"
            >
              {selection && inv.report ? (
                <DetailPanel
                  report={inv.report}
                  selection={selection}
                  mode={mode}
                  tokenLabel={`${tokenName}${tokenSymbol ? ` / ${tokenSymbol}` : ""} · Identity ${identity?.confidence ?? "Unknown"}`}
                  onClose={closeSelection}
                  onSelectEvidence={selectEvidence}
                  onBackToSection={backToSection}
                  backToAskLabel="Back to Ask"
                  onBackToAsk={backToAsk}
                />
              ) : null}
              {/* Assistant-rail extras (spec §6.1.5): prompt chips +
                  citation jump pills, above the docked panel. They
                  sit outside the sticky wrapper so the panel keeps
                  its own height (top-16 + 100dvh-5rem) and the ASK
                  form stays visible. */}
              <div
                className={cn(
                  "mb-3",
                  selection || panelDismissed ? "hidden" : "hidden xl:block",
                )}
              >
                <AssistantRailExtras
                  disabled={askDisabledReason !== null}
                  onAsk={askQuestion}
                  onCite={jumpToEvidence}
                  guided={guided}
                />
              </div>
              <div
                className={cn(
                  "flex-col",
                  selection
                    ? "hidden"
                    : panelDismissed
                      ? "hidden"
                      : "hidden xl:flex xl:sticky xl:top-16",
                )}
              >
                <AssistantPanel
                  mint={inv.mint}
                  investigationId={inv.investigation_id}
                  ready={ready}
                  initialQuestion={initialQuestion}
                  contextLabel={tokenSymbol}
                  externalAsk={isXl ? askRequest : null}
                  askDisabledReason={askDisabledReason}
                  onCite={jumpToEvidence}
                  guidedQuestions={guided}
                  report={inv.report}
                  /* F1 (c): the plain-English summary (deriveIntro)
                     already renders on the report itself, directly
                     under the conclusion — the panel must not show
                     a second verbatim copy beside it. The panel
                     keeps its guided questions and answers. */
                  showIntro={false}
                  onClose={() => {
                    setPanelDismissed(true);
                  }}
                />
              </div>
            </div>
          </div>

          {/* Assistant trigger (< 1280px, spec §6.2): docked button
              opening the assistant in a Radix Dialog — slide-over
              (max-w-md) on tablet, 85vh sheet on mobile. The Dialog
              mounts its own AssistantPanel instance; the transcript
              is shared through the persisted store, so either
              instance restores it. The in-flow instance keeps
              externalAsk only at xl, so a question is never sent
              twice. F1 D-F2-3 (readability programme): on phones
              (< 640px) the trigger is a full-width bottom bar, not
              a floating button — the O8 top-docked button (top-16)
              covered the right-hand end of whichever block's top
              lines sat under it while scrolling, and the earlier
              bottom-right dock covered the Verdict card's Reason
              prose. A full-width bar with an opaque background
              never partially covers a line's end: text scrolls
              under its top edge whole, and the page's
              max-sm:pb-20 clearance (outer container below) keeps
              the last content clear of it. Tablet (sm–xl) keeps
              the bottom-right dock; desktop (xl+) keeps the rail. */}
          <Dialog.Root open={assistantOpen} onOpenChange={setAssistantOpen}>
            {!assistantOpen && (
              <Dialog.Trigger asChild>
                <TelemetryButton
                  variant="primary"
                  size="lg"
                  disabled={askDisabledReason !== null}
                  className="fixed inset-x-0 bottom-0 z-40 w-full justify-center max-sm:h-auto max-sm:rounded-none max-sm:py-4 max-sm:[padding-bottom:calc(1rem+env(safe-area-inset-bottom))] sm:inset-x-auto sm:right-4 sm:bottom-4 sm:w-auto xl:hidden"
                >
                  <MessageSquareText className="h-4 w-4" aria-hidden />
                  Ask assistant
                </TelemetryButton>
              </Dialog.Trigger>
            )}
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/25" />
              <Dialog.Content className="fixed inset-x-0 bottom-0 z-50 flex h-[85vh] flex-col overflow-y-auto border-t border-border bg-ground p-4 sm:inset-y-0 sm:right-0 sm:left-auto sm:h-full sm:w-full sm:max-w-md sm:border-t-0 sm:border-l">
                <Dialog.Title className="sr-only">
                  Ask about this investigation
                </Dialog.Title>
                <Dialog.Close asChild>
                  <TelemetryButton
                    variant="ghost"
                    size="icon"
                    aria-label="Close assistant"
                    className="absolute top-3 right-3 z-10"
                  >
                    <X className="h-4 w-4" aria-hidden />
                  </TelemetryButton>
                </Dialog.Close>
                <div className="flex min-h-0 flex-1 flex-col gap-3">
                  <AssistantRailExtras
                    disabled={askDisabledReason !== null}
                    onAsk={askQuestion}
                    onCite={jumpToEvidence}
                    guided={guided}
                  />
                  <AssistantPanel
                    mint={inv.mint}
                    investigationId={inv.investigation_id}
                    ready={ready}
                    initialQuestion={initialQuestion}
                    contextLabel={tokenSymbol}
                    externalAsk={!isXl ? askRequest : null}
                    askDisabledReason={askDisabledReason}
                    onCite={jumpToEvidence}
                    guidedQuestions={guided}
                    report={inv.report}
                    /* F1 (c): as the rail instance above — no
                       second copy of the report-page summary in
                       the Dialog panel either. */
                    showIntro={false}
                    onClose={() => setAssistantOpen(false)}
                  />
                </div>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>

          {/* ASK docked strip (terminal.html §6, .askline).
              R-32 (focus-affordance): at xl, when the panel is
              already visible, the strip is a focus/open affordance
              — one question input is enough, and the panel's own
              input is the real one. It stays a real input below xl
              (tablet/mobile: the panel opens in a Dialog) and at xl
              when the panel is dismissed. Shown at md+; below md
              the Ask phone's own input is the question entry. */}
          <div className="border-t border-line pt-3 max-md:hidden">
            {!panelDismissed && !selection ? (
              <div className="hidden xl:block">
                <button
                  type="button"
                  onClick={focusPanelInput}
                  disabled={askDisabledReason !== null}
                  className="flex w-full items-center gap-2 border border-line-strong bg-surface px-3 py-2.5 text-left text-sm text-fg-faint hover:border-accent hover:text-fg disabled:opacity-50"
                >
                  <span aria-hidden className="font-mono font-semibold text-accent">
                    ASK&gt;
                  </span>
                  <span className="min-w-0 flex-1 truncate">
                    {exampleQuestion}
                  </span>
                  <span className="shrink-0 font-mono text-xs text-fg-faint">
                    panel open — ask there
                  </span>
                </button>
                <p className="mt-2 text-xs text-fg-muted">
                  The assistant panel is open beside the report — type
                  your question there.
                </p>
              </div>
            ) : null}
            <form
              onSubmit={submitStrip}
              className={cn(
                "flex flex-wrap items-center gap-2",
                !panelDismissed && !selection && "xl:hidden",
              )}
            >
              <span
                aria-hidden
                className="font-mono text-sm font-semibold text-accent"
              >
                ASK&gt;
              </span>
              <Input
                value={stripInput}
                onChange={(e) => setStripInput(e.target.value)}
                placeholder={exampleQuestion}
                aria-label="Ask the investigation assistant"
                autoComplete="off"
                enterKeyHint="send"
                disabled={askDisabledReason !== null}
                className="min-w-40 flex-1 text-base"
              />
              <Button
                type="submit"
                disabled={!stripInput.trim() || askDisabledReason !== null}
                aria-label="Ask the assistant"
                className="font-mono uppercase max-sm:w-full"
              >
                ASK
              </Button>
            </form>
            <p className={cn("mt-2 text-xs text-fg-muted", !panelDismissed && !selection && "xl:hidden")}>
              <button
                type="button"
                onClick={() => setStripInput(exampleQuestion)}
                disabled={askDisabledReason !== null}
                className="text-left underline-offset-4 hover:underline disabled:opacity-50"
              >
                Try: &ldquo;{exampleQuestion}&rdquo;
              </button>
            </p>
            {askDisabledReason && (
              <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                {askDisabledReason}
              </p>
            )}
          </div>

          {/* Status bar (terminal.html §3.3): engine rules version +
              duration + investigation id ONLY, read from the
              investigation record. No provider-health, usage,
              backend-version, or health display of any kind. */}
          <footer
            aria-label="Investigation status"
            className="flex flex-wrap gap-x-6 gap-y-1 border-t border-line pt-3 font-mono text-xs text-fg-faint"
          >
            <span>
              ENGINE{" "}
              <span className="text-fg-muted">
                rules {rulesVersion ?? "unknown"}
              </span>
            </span>
            <span>
              DURATION{" "}
              <span className="text-fg-muted">
                {inv.duration_s !== null && inv.duration_s !== undefined
                  ? `${inv.duration_s}s`
                  : "unknown"}
              </span>
            </span>
            <span className="min-w-0 break-all" title={inv.investigation_id}>
              INV{" "}
              <span className="text-fg-muted">
                {shortAddress(inv.investigation_id, 8, 8)}
              </span>
            </span>
          </footer>
        </div>
      )}
    </div>
    </WalkthroughProvider>
  );
}
