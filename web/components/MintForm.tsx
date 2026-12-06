"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { isStoreUnavailableError, startInvestigation } from "@/lib/api";
import { JOB_INVESTIGATION_ID } from "@/lib/constants";
import { validateMint } from "@/lib/format";

/** Seeded JOB investigation — the labelled worked example. The
 *  demo path navigates here (a stored replay), it never starts a
 *  live investigation. (Id lives in lib/constants so server
 *  components can import it too.) */

/** Example questions (design spec §3): each fills the question
 *  field; submitting starts the investigation and opens the
 *  assistant with that question as the first turn. */
const EXAMPLE_QUESTIONS = [
  "What do we know about this token?",
  "What is happening with its liquidity?",
  "Which pools matter most?",
];

/**
 * The questions an investigation is organised around (IA §1–§2,
 * founder 4 Dec 2026: organise the investigation around the
 * questions a user naturally asks). Each row states honestly what
 * the engine can answer today — two questions have no backend
 * answer yet and say so, instead of promising a finding that does
 * not exist. Tapping a question puts it in the question box above;
 * it becomes the assistant's first question once the investigation
 * runs. Coverage is stated for the worked example (JOB) where a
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
    coverage:
      "Partial — in the worked example, 17 pools identified, 1 measured.",
  },
  {
    question: "Who holds it?",
    coverage:
      "Not established — no holder retrieval in the current engine run.",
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
 * optional natural-language question, in the prototype's rounded
 * mint card: mono input, accent "Start investigation →" key.
 * Submitting starts an investigation (202) and routes to the report
 * page, which polls until the report lands. The question, when
 * given, is sent to the assistant there as the first turn. The JOB
 * demo link below navigates to the stored worked-example report —
 * it never starts a live investigation.
 */
export function MintForm() {
  const router = useRouter();
  const [mint, setMint] = useState("");
  const [question, setQuestion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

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
      const { investigation_id } = await startInvestigation(mint.trim());
      const q = question.trim();
      router.push(
        `/investigations/${investigation_id}${q ? `?q=${encodeURIComponent(q)}` : ""}`,
      );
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
          className="mb-2 block font-mono text-xs uppercase tracking-[0.1em] text-fg-muted"
        >
          Mint — Solana token mint address
        </label>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <Input
            id="mint"
            value={mint}
            onChange={(e) => setMint(e.target.value)}
            placeholder="e.g. 9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            inputMode="text"
            className={
              error
                ? "h-14 rounded-xl border-danger py-3 font-mono text-base focus-visible:border-danger focus-visible:ring-danger"
                : "h-14 rounded-xl py-3 font-mono text-base"
            }
            aria-describedby={error ? "mint-error" : "mint-hint"}
          />
          <div className="flex shrink-0 items-center gap-3">
            <Button
              type="submit"
              size="lg"
              disabled={starting}
              className="h-14 shrink-0 rounded-[18px] px-6 font-sans text-base font-extrabold normal-case tracking-normal shadow-glow-primary max-sm:flex-1"
            >
              {starting ? "Starting…" : "Start investigation →"}
            </Button>
          </div>
        </div>
        {error ? (
          <p id="mint-error" role="alert" className="mt-2 text-sm text-danger">
            {error}
          </p>
        ) : (
          <p id="mint-hint" className="mt-2 text-xs leading-relaxed text-fg-faint">
            A base58 Solana address, 32–44 characters. The mint is the
            token&apos;s identity — a matching name or symbol is not proof
            of identity.
          </p>
        )}
      </div>

      <div>
        <label
          htmlFor="question"
          className="mb-1.5 block font-mono text-xs uppercase tracking-[0.1em] text-fg-muted"
        >
          Ask a question <span className="normal-case tracking-normal text-fg-faint">(optional)</span>
        </label>
        <Input
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="What's happening with this token?"
          autoComplete="off"
          className="text-sm"
        />
        <p className="mt-2 text-xs leading-relaxed text-fg-faint">
          <span className="font-mono uppercase tracking-[0.1em] text-fg-muted">
            Example questions
          </span>
        </p>
        <ul className="mt-1 divide-y divide-line border-y border-line">
          {EXAMPLE_QUESTIONS.map((q) => (
            <li key={q}>
              <button
                type="button"
                onClick={() => setQuestion(q)}
                className="flex min-h-9 w-full touch-manipulation items-center gap-2 py-1.5 text-left text-xs text-fg-muted underline-offset-4 hover:text-fg hover:underline"
              >
                <span aria-hidden className="text-fg-faint">›</span>
                {q}
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <p className="font-mono text-xs uppercase tracking-[0.1em] text-fg-muted">
          What an investigation answers
        </p>
        <p className="mt-1 text-xs leading-relaxed text-fg-faint">
          Tap a question to ask it about the mint above — it becomes
          the assistant&apos;s first question. Two questions have no
          answer yet, and say so.
        </p>
        <ul className="mt-2 divide-y divide-line border-y border-line">
          {INVESTIGATION_QUESTIONS.map(({ question, coverage }) => (
            <li key={question}>
              <button
                type="button"
                onClick={() => setQuestion(question)}
                className="flex min-h-11 w-full touch-manipulation flex-col items-start gap-0.5 py-2 text-left"
              >
                <span className="text-sm text-fg underline-offset-4 hover:underline">
                  <span aria-hidden className="mr-1.5 text-fg-faint">›</span>
                  {question}
                </span>
                <span className="pl-4 text-xs leading-relaxed text-fg-faint">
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
        className="text-left font-mono text-xs text-fg-muted underline-offset-4 hover:text-accent hover:underline"
      >
        Try the JOB demo token — a completed example investigation
      </Link>
    </form>
  );
}
