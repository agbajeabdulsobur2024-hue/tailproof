"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Loader2 } from "lucide-react";
import Link from "next/link";
import { AssistantPanel } from "@/components/AssistantPanel";
import { ReportHeader, ReportView } from "@/components/ReportView";
import { ShareInvestigation } from "@/components/ShareInvestigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { fetchInvestigation, isStoreUnavailableError, startInvestigation } from "@/lib/api";
import type { Investigation } from "@/lib/types";
import { formatUtc, shortAddress } from "@/lib/format";
import { cn } from "@/lib/utils";

const POLL_MS = 2500;

const RUNNING_NOTE =
  "A live investigation takes about 25 seconds. The engine works through identity, market, liquidity, and classification; this page updates automatically when the report lands.";

/** The example question carried by the ASK strip (terminal.html
 *  §6). A real question about this investigation's own figures, not
 *  a generic prompt. */
const EXAMPLE_QUESTION =
  "Why is the boundary liquidity EXACT but the volume only PARTIAL?";

/** Mobile views (terminal.html §7): three standalone phones —
 *  report, pools + evidence, assistant. The switcher below lg is
 *  the only navigation between them; AppShell's bottom nav stays
 *  top-level only. One AssistantPanel and one ReportView instance
 *  serve all views, so the transcript and session survive switching. */
type MobileView = "report" | "pools" | "ask";

const MOBILE_VIEWS: { id: MobileView; label: string }[] = [
  { id: "report", label: "Report" },
  { id: "pools", label: "Pools" },
  { id: "ask", label: "Ask" },
];

/**
 * Screen B — token investigation report — with Screen C (assistant)
 * as the ASK function (terminal.html §6).
 *
 * No floating button: a floating chatbot is banned. The assistant
 * is reached through the ASK docked strip at the foot of the page
 * (md+, where the strip is docked) and through the mobile
 * phone-switcher (Report / Pools / Ask) below lg. The panel is
 * docked beside the report at lg+ and the third standalone phone
 * below lg — never a sheet, never a bubble.
 *
 * Motion: none. View switching and scrolling after an ASK are
 * instant state changes — asking is a keyboard action and the
 * animate skill's gate forbids animating it.
 */
export default function InvestigationPage({ id }: { id: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialQuestion = searchParams.get("q");
  const [inv, setInv] = useState<Investigation | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Dismissed at lg+: the close control in the panel header hides
  // the panel at desktop widths too. The resting state is panel
  // VISIBLE at lg (CSS) and the Ask phone reached via the switcher
  // below lg, so a single boolean cannot express "closed the panel
  // at lg" without also changing the resting state. Reopening (ASK
  // strip submit, or the Ask tab) clears the flag.
  const [panelDismissed, setPanelDismissed] = useState(false);
  const [mobileView, setMobileView] = useState<MobileView>("report");
  const [stripInput, setStripInput] = useState("");
  /** A question handed to the panel by the ASK strip, once per nonce. */
  const [askRequest, setAskRequest] = useState<{
    text: string;
    nonce: number;
  } | null>(null);
  const [retrying, setRetrying] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(async (investigationId: string) => {
    try {
      const record = await fetchInvestigation(investigationId);
      setInv(record);
      setError(null);
      return record.status;
    } catch (err) {
      // Plain language only (audit A7): no backend detail or HTTP
      // status reaches the user; the load error is one fixed
      // sentence — except a 503, whose backend detail is itself the
      // plain-language outage message (see lib/api.ts).
      setError(
        isStoreUnavailableError(err)
          ? err.message
          : "That investigation couldn't be loaded. The link may be wrong, or the investigation may no longer be available. Try again, or start a new investigation.",
      );
      return "error";
    }
  }, []);

  useEffect(() => {
    let stopped = false;
    async function startPolling() {
      const status = await load(id);
      if (stopped || status !== "running") return;
      pollRef.current = setInterval(async () => {
        const s = await load(id);
        if (s !== "running" && pollRef.current) {
          clearInterval(pollRef.current);
        }
      }, POLL_MS);
    }
    startPolling();
    return () => {
      stopped = true;
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [id, load]);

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

  /** Switch mobile phones. Instant, no animation; the new phone's
   *  top is brought into view (closing the Ask phone back to the
   *  report deliberately does not scroll — the reader returns to
   *  the report exactly where they left it). */
  function switchMobileView(view: MobileView) {
    setMobileView(view);
    if (view === "ask") {
      setPanelDismissed(false);
      setTimeout(() => {
        document
          .getElementById("ask")
          ?.scrollIntoView({ behavior: "auto", block: "start" });
      }, 0);
    } else {
      setTimeout(() => {
        document
          .getElementById("investigation-report")
          ?.scrollIntoView({ behavior: "auto", block: "nearest" });
      }, 0);
    }
  }

  /** The ASK strip: hand the question to the panel, reopen it if
   *  dismissed, and bring it into view. Instant, no animation.
   *  R-31: the strip also switches to the Ask phone below lg —
   *  without it, at tablet widths the question was sent but the
   *  user saw nothing (#ask hidden unless mobileView === "ask"). */
  function submitStrip(e: React.FormEvent) {
    e.preventDefault();
    const question = stripInput.trim();
    if (!question || askDisabledReason) return;
    setPanelDismissed(false);
    setMobileView("ask");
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

  return (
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
          <div className={cn(mobileView !== "report" && "hidden lg:block")}>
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

          {/* Mobile phone-switcher (C owns): Report / Pools / Ask.
              Below lg only; AppShell's bottom nav stays top-level.
              R-30: it sits directly under the token identity block,
              so at 360/768px the reader reaches it without scrolling
              past the overview + verdict. Touch targets are min-h-11;
              the active phone's code wears the accent. No animation
              on switch. */}
          <div
            role="tablist"
            aria-label="Investigation views"
            className="grid grid-cols-3 border-y border-line lg:hidden"
          >
            {MOBILE_VIEWS.map((view) => (
              <button
                key={view.id}
                type="button"
                role="tab"
                aria-selected={mobileView === view.id}
                onClick={() => switchMobileView(view.id)}
                className={cn(
                  "min-h-11 touch-manipulation border-b-2 px-2 py-2 font-mono text-xs font-semibold uppercase tracking-widest select-none",
                  mobileView === view.id
                    ? "border-accent text-accent"
                    : "border-transparent text-fg-muted",
                )}
              >
                {view.label}
              </button>
            ))}
          </div>

          {inv.status === "running" && (
            <div className="py-2">
              <p className="flex items-center gap-2 text-sm font-medium">
                <Loader2 className="size-4 animate-spin text-accent" aria-hidden />
                Investigation running…
              </p>
              <p className="mt-2 text-sm leading-relaxed text-fg-muted">
                {RUNNING_NOTE}
              </p>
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
            /* Verdict + KPI strip, full content width: the spec's
               five-column strip cannot fit in the narrow report
               column beside the assistant panel. */
            <div
              className={cn(mobileView !== "report" && "hidden lg:block")}
            >
              <ReportHeader investigation={inv} />
            </div>
          )}

          {inv.status === "completed" && (
            /* Screen D entry (Phase E): the comparison needs a
               second completed investigation, and history selection
               is a follow-up gated on the tracked history files
               landing — so this entry lands on /compare with this
               report as slot A and a picker for slot B. The share
               action sits beside it: stable link + plain-text
               summary (the Blinks alternative). */
            <div
              className={cn(
                "space-y-3",
                mobileView !== "report" && "hidden lg:block",
              )}
            >
              <Link
                href={`/compare?a=${inv.investigation_id}`}
                className="inline-flex min-h-11 touch-manipulation items-center border border-line-strong px-3 py-2 text-sm text-fg hover:border-accent hover:text-accent"
              >
                Compare with another token
              </Link>
              <ShareInvestigation investigation={inv} />
            </div>
          )}

          {/* One assistant instance in all states, in the same tree
              position, so its state survives the running → completed
              transition, view switches, and breakpoint changes alike. */}
          <div
            className={
              panelDismissed
                ? undefined
                : "lg:grid lg:grid-cols-[minmax(0,1fr)_380px] lg:gap-8"
            }
          >
            <div
              id="investigation-report"
              className={cn(
                "min-w-0 scroll-mt-24",
                mobileView === "ask" && "hidden lg:block",
                mobileView === "pools" && "investigation-pools-only",
              )}
            >
              {mobileView === "pools" && (
                /* Child combinators only: the filter must hide just the
                   top-level report sections (direct children of
                   ReportView's root div, plus MKT/LIQ inside its grid
                   wrapper div). A descendant selector also hid the
                   nested sections inside #evid (EvidenceExplorer's
                   "On-chain references" / "Stored evidence files"),
                   leaving only the evidence header visible. */
                <style>{`@media (max-width: 1023px){.investigation-pools-only>div>section:not(#pools):not(#evid){display:none}.investigation-pools-only>div>div>section:not(#pools):not(#evid){display:none}.investigation-pools-only>div>p:last-child{display:none}}`}</style>
              )}
              {inv.status === "completed" && (
                <ReportView investigation={inv} />
              )}
            </div>

            {/* Docked panel at lg+ (sticky, 380px column); the third
                standalone phone below lg, shown when the Ask tab is
                selected. The header close control sets
                panelDismissed, which hides it at lg too; the ASK
                strip or the Ask tab reopens it. Anchor #ask: the
                command bar's ASK function code links here. */}
            <div
              id="ask"
              className={cn(
                "min-w-0 scroll-mt-24",
                mobileView === "ask" ? "flex flex-col" : "hidden",
                panelDismissed
                  ? "lg:hidden"
                  : "lg:sticky lg:top-8 lg:flex lg:flex-col",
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
                  setMobileView("report");
                }}
              />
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
            {!panelDismissed ? (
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
                !panelDismissed && "lg:hidden",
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
            <p className={cn("mt-2 text-xs text-fg-muted", !panelDismissed && "lg:hidden")}>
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
  );
}
