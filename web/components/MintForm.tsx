"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { isStoreUnavailableError, startInvestigation } from "@/lib/api";
import { validateMint } from "@/lib/format";

/** Demo token from the product milestone (JOB, PumpSwap). */
export const DEMO_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump";

/** Example questions (design spec §3): each fills the question
 *  field; submitting starts the investigation and opens the
 *  assistant with that question as the first turn. */
const EXAMPLE_QUESTIONS = [
  "What do we know about this token?",
  "What is happening with its liquidity?",
  "Which pools matter most?",
];

/**
 * Screen A primary action — the ordinary path (D-33 condition 2:
 * the command line is an accelerator, not the only way in). Mint
 * input + optional natural-language question, in the command-line
 * grammar: mono input, amber INVESTIGATE key. Submitting starts an
 * investigation (202) and routes to the report page, which polls
 * until the report lands. The question, when given, is sent to the
 * assistant there as the first turn.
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
                ? "h-14 border-danger py-3 font-mono text-base focus-visible:border-danger focus-visible:ring-danger"
                : "h-14 py-3 font-mono text-base"
            }
            aria-describedby={error ? "mint-error" : "mint-hint"}
          />
          <div className="flex shrink-0 items-center gap-3">
            <Button type="submit" size="lg" disabled={starting} className="h-14 shrink-0 px-6 max-sm:flex-1">
              {starting ? "Starting…" : "Investigate"}
            </Button>
            <span className="text-xs whitespace-nowrap text-fg-faint">
              Usually ~25 seconds
            </span>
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

      <button
        type="button"
        onClick={() => setMint(DEMO_MINT)}
        className="text-left font-mono text-xs text-fg-muted underline-offset-4 hover:text-fg hover:underline"
      >
        Try the JOB demo token — a completed example investigation
      </button>

      {/* CoinGecko freeze (founder stop order, 3 Dec 2026; centrality
          decision 4 Dec 2026): no live investigation can run while
          it stands. The JOB demo replays a stored record — cached
          CoinGecko data from 3 Dec 2026, not live, not current
          market activity. */}
      <p className="border border-line bg-surface-2 px-3 py-2 text-xs leading-relaxed text-fg-muted">
        CoinGecko freeze in force — a new investigation cannot run
        until it lifts. The JOB demo replays a stored record (checked
        3 Dec 2026), not live data.
      </p>
    </form>
  );
}
