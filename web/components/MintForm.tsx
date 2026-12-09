"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Button,
  ClassificationPill,
  cn,
  EyebrowLabel,
} from "@/components/ui/telemetry";
import { isStoreUnavailableError, startAgentInvestigation } from "@/lib/api";
import { setPendingInvestigation } from "@/lib/persistence";
import { JOB_INVESTIGATION_ID } from "@/lib/constants";
import { validateMint } from "@/lib/format";

/** Seeded JOB investigation — the labelled worked example. The
 *  demo path navigates here (a stored replay), it never starts a
 *  live investigation. (Id lives in lib/constants so server
 *  components can import it too.) */

/** Example objectives (design spec §3): each fills the
 *  objective field; submitting sends it as the investigation
 *  objective. */
const EXAMPLE_QUESTIONS = [
  "What do we know about this token?",
  "What is happening with its liquidity?",
  "Which pools matter most?",
];

/**
 * The questions an investigation is organised around (IA §1–§2,
 * founder 4 Dec 2026: organise the investigation around the
 * questions a user naturally asks). Each row states honestly what
 * the engine can answer today — one question has no backend
 * answer yet and says so, instead of promising a finding that does
 * not exist. Tapping a question puts it in the objective box above;
 * submitting sends it as the investigation objective. Coverage is
 * figure is named; a new investigation's coverage is its own.
 */
const INVESTIGATION_QUESTIONS: {
  question: string;
  coverage: string;
}[] = [
  {
    question: "What is this token?",
    coverage: "Answered — identity resolved from the mint.",
  },
  {
    question: "Where is its liquidity?",
    // Rule 4: the pool-coverage numbers (17 identified, 1
    // measured) live in the hero report slice on this page, so
    // this coverage line states the shape without restating them.
    coverage:
      "Partial — measured pools and only-identified pools, kept apart.",
  },
  {
    question: "Who holds it?",
    coverage:
      "Partial — top 20 largest accounts, total supply and mint/freeze authority retrieved on-chain; holder count unknown.",
  },
  {
    question: "Who is buying and selling?",
    coverage:
      "Partial — trade count and volume on the measured pool only; no buy/sell split is surfaced.",
  },
  {
    question: "What is happening on-chain?",
    coverage:
      "Partial — one boundary transaction and the vault walk for the measured pool.",
  },
  {
    question: "Which wallets are connected?",
    coverage:
      "Not established — no wallet-relationship records exist.",
  },
  {
    question: "What evidence supports these findings?",
    coverage:
      "Answered — every finding carries its evidence reference and classification.",
  },
];

/**
 * Screen A primary action — the ordinary path (D-33 condition 2:
 * the command line is gone; this form is the way in). Mint input +
 * optional plain-language investigation objective, in the
 * prototype's rounded mint card: mono input, accent "Start
 * investigation →" key. Submitting sends the objective to the
 * agent runtime as an async assistant turn (PR 2, B1: POST
 * /api/assistant with async_turn=true — the turn's router starts
 * the investigation as a durable agent task, and the agent's
 * investigate_token starts the engine; there is no second
 * investigation system) and routes to the pending page, which
 * polls the turn until the linked task reports an investigation
 * id and hands over to the report page. With no objective typed,
 * the canned `Investigate <mint>` is sent instead, exactly as
 * before. The JOB demo link below navigates to the stored
 * worked-example report — it never starts a live investigation.
 *
 * Spec §6.3 (Investigate): live validation feedback and
 * deterministic status progress states. The status is derived from
 * the current input on every render — AWAITING MINT (empty) →
 * INVALID MINT (fails validateMint) → VALID MINT (passes) →
 * STARTING INVESTIGATION (submit in flight) — rendered as a
 * ClassificationPill with an explicit text label, so the state is
 * never carried by colour alone. What the form submits and where it
 * navigates are unchanged.
 */
export function MintForm() {
  const router = useRouter();
  const [mint, setMint] = useState("");
  const [objective, setObjective] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  // Live validation: derived from the input on every render, so
  // the pill and the message below it can never disagree with
  // what is typed. validateMint is the same check submit uses.
  const trimmed = mint.trim();
  const liveProblem = trimmed ? validateMint(mint) : null;

  const status = starting
    ? "starting"
    : liveProblem
      ? "invalid"
      : error
        ? "failed"
        : trimmed
          ? "valid"
          : "idle";

  const statusPill =
    status === "starting"
      ? { tone: "accent" as const, label: "Starting investigation" }
      : status === "invalid"
        ? { tone: "alert" as const, label: "Invalid mint" }
        : status === "failed"
          ? { tone: "alert" as const, label: "Could not start" }
          : status === "valid"
            ? { tone: "exact" as const, label: "Valid mint" }
            : { tone: "neutral" as const, label: "Awaiting mint" };

  const statusMessage =
    status === "starting"
      ? "Starting the investigation — the agent task is starting; you will be taken to the report when it exists."
      : status === "invalid"
        ? (error ?? liveProblem)
        : status === "failed"
          ? error
          : status === "valid"
            ? "Valid base58 mint address — ready to investigate."
            : "A base58 Solana address, 32–44 characters. The mint is the token's identity — a matching name or symbol is not proof of identity.";

  function onMintChange(value: string) {
    setMint(value);
    // A stale submit error belongs to the previous attempt; the
    // live status below takes over as soon as the input changes.
    if (error) setError(null);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const problem = validateMint(mint);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    setStarting(true);
    try {
      // One submit, one turn: the idempotency key dedupes a
      // re-sent submit server-side, so a double submit never
      // starts a duplicate agent task.
      const key =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `mint-${Date.now()}`;
      const turn = await startAgentInvestigation(mint.trim(), {
        idempotencyKey: key,
        // The objective, when typed, IS the message the runtime
        // interprets as the investigation objective. With no
        // objective, startAgentInvestigation sends the canned
        // `Investigate <mint>` instead. The objective is not
        // also sent as `?q=`: it already drives the
        // investigation, so re-asking it as a post-report first
        // question would answer the same question twice.
        objective: objective.trim() || undefined,
      });
      // B2: persist the objective + turn association so a
      // reload on the pending page recovers the journey.
      // `question` stays null: the objective already drives the
      // investigation, and the pending page would otherwise
      // re-append it as `?q=` at handover and ask the same
      // question again as a post-report first turn.
      setPendingInvestigation({
        mint: mint.trim(),
        turnId: turn.turn_id,
        sessionId: turn.session_id,
        objective: turn.message ?? `Investigate ${mint.trim()}`,
        question: null,
        createdAt: Date.now(),
      });
      const params = new URLSearchParams({
        turn: turn.turn_id,
        mint: mint.trim(),
      });
      if (turn.session_id) params.set("session", turn.session_id);
      router.push(`/investigations/pending?${params.toString()}`);
    } catch (err) {
      // Plain language only (audit B11): the failure text is fixed
      // here, never the API error or an HTTP status — except a
      // 503, whose backend detail is itself the plain-language
      // outage message (see lib/api.ts).
      setError(
        isStoreUnavailableError(err)
          ? err.message
          : "That investigation couldn't be started. Check the mint address and try again; if it keeps failing, try again in a moment.",
      );
      setStarting(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5" aria-label="Investigate a token">
      <div>
        <label
          htmlFor="mint"
          className="mb-2 block font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint"
        >
          Mint — Solana token mint address
        </label>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <input
            id="mint"
            value={mint}
            onChange={(e) => onMintChange(e.target.value)}
            placeholder="e.g. 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            inputMode="text"
            aria-invalid={status === "invalid" || status === "failed"}
            aria-describedby="mint-status"
            className={cn(
              "h-11 w-full min-w-0 rounded-[var(--radius-control)] border bg-surface px-3.5 font-mono text-sm text-ink placeholder:text-dim focus:bg-ground focus:border-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent",
              status === "invalid" || status === "failed"
                ? "border-chip-alert-border"
                : "border-border",
            )}
          />
          <div className="flex shrink-0 items-center gap-3">
            <Button
              type="submit"
              variant="primary"
              size="lg"
              disabled={starting}
              className="h-11 shrink-0 px-5 max-sm:flex-1"
            >
              {starting ? "Starting…" : "Start investigation →"}
            </Button>
          </div>
        </div>
        <div
          id="mint-status"
          aria-live="polite"
          className="mt-2 flex flex-wrap items-center gap-2"
        >
          <ClassificationPill tone={statusPill.tone} label={statusPill.label} />
          <p
            className={cn(
              "text-xs leading-relaxed",
              status === "invalid" || status === "failed"
                ? "text-chip-alert-text"
                : "text-faint",
            )}
          >
            {statusMessage}
          </p>
        </div>
      </div>

      <div>
        <label
          htmlFor="objective"
          className="mb-2 block font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-faint"
        >
          What do you want to find out? <span className="normal-case tracking-normal text-faint">(optional)</span>
        </label>
        <input
          id="objective"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          placeholder="What's happening with this token?"
          autoComplete="off"
          className="h-10 w-full rounded-[var(--radius-control)] border border-border bg-surface px-3.5 text-sm text-ink placeholder:text-dim focus:bg-ground focus:border-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        />
        <EyebrowLabel className="mt-3">Example questions</EyebrowLabel>
        <ul className="mt-1 divide-y divide-border border-y border-border">
          {EXAMPLE_QUESTIONS.map((q) => (
            <li key={q}>
              <button
                type="button"
                onClick={() => setObjective(q)}
                className="flex min-h-9 w-full touch-manipulation items-center gap-2 py-1.5 text-left text-xs text-muted underline-offset-4 hover:text-ink hover:underline"
              >
                <span aria-hidden className="text-faint">›</span>
                {q}
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <EyebrowLabel>What an investigation answers</EyebrowLabel>
        <p className="mt-1 text-xs leading-relaxed text-faint">
          Tap a question to make it what the investigation sets out
          to find out. One question has no answer yet, and says so.
        </p>
        <ul className="mt-2 divide-y divide-border border-y border-border">
          {INVESTIGATION_QUESTIONS.map(({ question, coverage }) => (
            <li key={question}>
              <button
                type="button"
                onClick={() => setObjective(question)}
                className="flex min-h-11 w-full touch-manipulation flex-col items-start gap-0.5 py-2 text-left"
              >
                <span className="text-sm text-ink underline-offset-4 hover:underline">
                  <span aria-hidden className="mr-1.5 text-faint">›</span>
                  {question}
                </span>
                <span className="pl-4 text-xs leading-relaxed text-faint">
                  {coverage}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>

      {/* Demo path — navigates to the stored JOB worked-example
          report. This used to only fill the mint input, which looked
          like nothing happened (the button did nothing visible when
          clicked); the demo is a replay, so it links to the stored
          record instead of starting a live investigation. */}
      <Link
        href={`/investigations/${JOB_INVESTIGATION_ID}`}
        className="text-left font-mono text-xs text-faint underline-offset-4 hover:text-accent hover:underline"
      >
        Try the JOB demo token — a completed example investigation
      </Link>
    </form>
  );
}
