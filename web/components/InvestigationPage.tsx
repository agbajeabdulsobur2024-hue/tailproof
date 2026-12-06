"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Loader2 } from "lucide-react";
import Link from "next/link";
import { AssistantPanel } from "@/components/AssistantPanel";
import { DetailPanel, type WorkspaceSelection } from "@/components/DetailPanel";
import { InvestigationWorkspace } from "@/components/InvestigationWorkspace";
import { ShareInvestigation } from "@/components/ShareInvestigation";
import {
  ModeNote,
  ModeToggle,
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
import type { EvidenceRefId } from "@/components/EvidenceIndex";
import type { WorkspaceMode } from "@/components/ReportView";
import { fetchInvestigation, isStoreUnavailableError, startInvestigation } from "@/lib/api";
import { setCurrentInvestigationId } from "@/lib/persistence";
import type { EvidenceEntry, Investigation } from "@/lib/types";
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
  "A live investigation takes about 25 seconds. The engine works through identity, market, liquidity, and classification; this page updates automatically when the report lands.";

/** The example question carried by the ASK strip (terminal.html
 *  §6). A real question about this investigation's own figures, not
 *  a generic prompt. */
const EXAMPLE_QUESTION =
  "Why is the boundary liquidity EXACT but the volume only PARTIAL?";

/**
 * Screen B — the investigation workspace — with Screen C (assistant)
 * as the ASK function (terminal.html §6).
 *
 * No floating button: a floating chatbot is banned. The assistant
 * is reached through the ASK docked strip at the foot of the page
 * (md+, where the strip is docked) and through the "Ask about this
 * investigation" entry below lg. The panel is docked beside the
 * workspace at lg+ — never a sheet, never a bubble. The detail
 * panel (pool deep-dive / evidence detail / stored record) shares
 * the right-hand zone with the assistant at lg+: opening a
 * deep-dive swaps the zone to the panel, closing it returns to the
 * assistant with its transcript intact (one AssistantPanel
 * instance, kept mounted). Below lg the detail panel is a bottom
 * sheet and the assistant sits in flow after the spine.
 *
 * Motion: none. View switching and scrolling after an ASK are
 * instant state changes — asking is a keyboard action and the
 * animate skill's gate forbids animating it.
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
 * - `modeToggle`: the sibling toggle component, rendered in the
 *   workspace header zone — either as a node, or as a render
 *   function receiving `{ mode, onModeChange }` so the toggle works
 *   identically in the controlled and uncontrolled paths. Until it
 *   is supplied, the header states the mode in plain text.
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
  modeToggle,
  walkthrough,
}: {
  id: string;
  mode?: WorkspaceMode;
  onModeChange?: (mode: WorkspaceMode) => void;
  modeToggle?:
    | React.ReactNode
    | ((props: {
        mode: WorkspaceMode;
        onModeChange: (mode: WorkspaceMode) => void;
      }) => React.ReactNode);
  walkthrough?: React.ReactNode;
}) {
  return (
    <UnderstandVerifyProvider investigationId={id}>
      <InvestigationPageInner
        id={id}
        mode={controlledMode}
        onModeChange={onModeChange}
        modeToggle={modeToggle}
        walkthrough={walkthrough}
      />
    </UnderstandVerifyProvider>
  );
}

function InvestigationPageInner({
  id,
  mode: controlledMode,
  onModeChange,
  modeToggle,
  walkthrough,
}: {
  id: string;
  mode?: WorkspaceMode;
  onModeChange?: (mode: WorkspaceMode) => void;
  modeToggle?:
    | React.ReactNode
    | ((props: {
        mode: WorkspaceMode;
        onModeChange: (mode: WorkspaceMode) => void;
      }) => React.ReactNode);
  walkthrough?: React.ReactNode;
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialQuestion = searchParams.get("q");
  const [inv, setInv] = useState<Investigation | null>(null);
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
  const [retrying, setRetrying] = useState(false);
  /** Deep-dive / evidence-detail selection (the detail panel). */
  const [selection, setSelection] = useState<WorkspaceSelection | null>(null);

  /* ---- Verdict/Evidence mode: controlled when the parent passes
     `mode`, otherwise owned by UnderstandVerifyProvider (default
     'understand', labelled "Verdict", reset per investigation).
     The sibling toggle (wired below) changes the mode through
     onModeChange; this page funnels every mode change through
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
   *  dismissed, and bring it into view. Instant, no animation. */
  function submitStrip(e: React.FormEvent) {
    e.preventDefault();
    const question = stripInput.trim();
    if (!question || askDisabledReason) return;
    setPanelDismissed(false);
    setStripInput("");
    setAskRequest({ text: question, nonce: Date.now() });
    document
      .getElementById("ask")
      ?.scrollIntoView({ behavior: "auto", block: "start" });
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

  /** Retry a failed investigation as a NEW record for the same mint.

    Recovery (P0, 3 Dec 2026): a failed or timed-out run ends in a
    truthful terminal state, and the user can retry without
    creating an inconsistent record — the retry starts a fresh
    investigation and navigates to it; the failed record stays in
    Recent with its own status and error, never mutated. */
  async function retryInvestigation() {
    if (!inv || retrying) return;
    setRetrying(true);
    setError(null);
    try {
      const res = await startInvestigation(inv.mint, inv.pool ?? null);
      router.push(`/investigations/${res.investigation_id}`);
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
    document
      .getElementById("ask")
      ?.scrollIntoView({ behavior: "auto", block: "start" });
  }, []);

  /* Walkthrough readiness: the tour runs only on a completed
     investigation with a report. The provider wraps the whole page
     so the card and demo link (in the workspace header slot) share
     its state; stage 4's try-it buttons drive the mode through
     the UnderstandVerify setter. */
  const walkthroughReady =
    inv?.status === "completed" && inv?.report !== null;
  const walkthroughReport = inv?.report ?? null;

  return (
    <WalkthroughProvider
      investigationId={id}
      report={walkthroughReport}
      ready={walkthroughReady}
      onRequestModeChange={setMode}
    >
    <div className="space-y-4">
      <Link
        href="/"
        className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"
      >
        <ArrowLeft className="size-4" aria-hidden />
        New investigation
      </Link>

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

          {inv.status === "completed" && (
            /* Screen D entry (Phase E): the comparison needs a
               second completed investigation, and history selection
               is a follow-up gated on the tracked history files
               landing — so this entry lands on /compare with this
               report as slot A and a picker for slot B. The share
               action sits beside it: stable link + plain-text
               summary (the Blinks alternative). Below lg, the Ask
               entry sits here too — the mobile Report/Pools/Ask
               tab bar is gone (the rail governs), so the assistant
               is reached by scrolling to it. */
            <div className="space-y-3">
              <Link
                href={`/compare?a=${inv.investigation_id}`}
                className="inline-flex min-h-11 touch-manipulation items-center border border-line-strong px-3 py-2 text-sm text-fg hover:border-accent hover:text-accent"
              >
                Compare with another token
              </Link>
              <ShareInvestigation investigation={inv} />
              <div className="lg:hidden">
                <button
                  type="button"
                  onClick={backToAsk}
                  disabled={askDisabledReason !== null}
                  className="inline-flex min-h-11 touch-manipulation items-center border border-line-strong px-3 py-2 text-sm text-fg hover:border-accent hover:text-accent disabled:opacity-50"
                >
                  Ask about this investigation ↓
                </button>
                {askDisabledReason && (
                  <p className="mt-1 text-xs leading-relaxed text-fg-muted">
                    {askDisabledReason}
                  </p>
                )}
              </div>
            </div>
          )}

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
                : "lg:grid lg:grid-cols-[minmax(0,1fr)_380px] lg:gap-8"
            }
          >
            <div
              id="investigation-report"
              className="min-w-0 scroll-mt-24"
            >
              {inv.status === "completed" && (
                <InvestigationWorkspace
                  investigation={inv}
                  mode={mode}
                  onModeChange={handleModeChange}
                  modeToggle={
                    modeToggle ?? (
                      <>
                        <ModeToggle />
                        <ModeNote />
                      </>
                    )
                  }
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
            </div>

            <div id="ask" className="min-w-0 scroll-mt-24">
              {selection && inv.report ? (
                <DetailPanel
                  report={inv.report}
                  selection={selection}
                  tokenLabel={`${tokenName}${tokenSymbol ? ` / ${tokenSymbol}` : ""} · Identity ${identity?.confidence ?? "Unknown"}`}
                  onClose={closeSelection}
                  onSelectEvidence={selectEvidence}
                  onBackToSection={backToSection}
                  backToAskLabel="Back to Ask"
                  onBackToAsk={backToAsk}
                />
              ) : null}
              <div
                className={cn(
                  "flex-col",
                  selection
                    ? "hidden"
                    : panelDismissed
                      ? "hidden lg:hidden"
                      : "flex lg:sticky lg:top-8 lg:flex",
                )}
              >
                <AssistantPanel
                  mint={inv.mint}
                  investigationId={inv.investigation_id}
                  ready={ready}
                  initialQuestion={initialQuestion}
                  contextLabel={tokenSymbol}
                  externalAsk={askRequest}
                  askDisabledReason={askDisabledReason}
                  onClose={() => {
                    setPanelDismissed(true);
                  }}
                />
              </div>
            </div>
          </div>

          {/* ASK docked strip (terminal.html §6, .askline).
              R-32 (focus-affordance): at lg, when the panel is
              already visible, the strip is a focus/open affordance
              — one question input is enough, and the panel's own
              input is the real one. It stays a real input below lg
              (tablet: the panel is a separate phone) and at lg when
              the panel is dismissed. Shown at md+; below md the Ask
              phone's own input is the question entry. */}
          <div className="border-t border-line pt-3 max-md:hidden">
            {!panelDismissed && !selection ? (
              <div className="hidden lg:block">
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
                    {EXAMPLE_QUESTION}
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
                !panelDismissed && !selection && "lg:hidden",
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
                placeholder={EXAMPLE_QUESTION}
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
            <p className={cn("mt-2 text-xs text-fg-muted", !panelDismissed && !selection && "lg:hidden")}>
              <button
                type="button"
                onClick={() => setStripInput(EXAMPLE_QUESTION)}
                disabled={askDisabledReason !== null}
                className="text-left underline-offset-4 hover:underline disabled:opacity-50"
              >
                Try: &ldquo;{EXAMPLE_QUESTION}&rdquo;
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
