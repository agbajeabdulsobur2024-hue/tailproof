"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Loader2, FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { startInvestigation } from "@/lib/api";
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
 * Screen A primary action: mint input + optional natural-language
 * question. Submitting starts an investigation (202) and routes to
 * the report page, which polls until the report lands. The question,
 * when given, is sent to the assistant there as the first turn.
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
    } catch {
      // Plain language only (audit B11): the failure text is fixed
      // here, never the API error or an HTTP status.
      setError(
        "That investigation couldn't be started. Check the mint address and try again; if it keeps failing, try again in a moment.",
      );
      setStarting(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5" aria-label="Investigate a token">
      <div>
        <label
          htmlFor="mint"
          className="mb-2 block text-sm font-medium text-fg"
        >
          Solana token mint address
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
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
            className="h-14 py-3 font-mono text-base"
            aria-describedby={error ? "mint-error" : "mint-hint"}
          />
          <Button type="submit" size="lg" disabled={starting} className="h-14 w-full shrink-0 px-6 sm:w-auto">
            {starting ? (
              <>
                <Loader2 className="size-4 animate-spin" aria-hidden />
                Starting…
              </>
            ) : (
              <>
                Investigate
                <ArrowRight className="size-4" aria-hidden />
              </>
            )}
          </Button>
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
          className="mb-1.5 block text-sm font-medium text-fg"
        >
          Ask a question <span className="font-normal text-fg-faint">(optional)</span>
        </label>
        <Input
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="What's happening with this token?"
          autoComplete="off"
          className="text-sm"
        />
        <div className="mt-2 flex flex-wrap gap-2" aria-label="Example questions">
          {EXAMPLE_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => setQuestion(q)}
              className="rounded-full border border-line bg-surface-2 px-3 py-1.5 text-xs text-fg-muted transition-colors hover:border-line-strong hover:text-fg"
            >
              {q}
            </button>
          ))}
        </div>
      </div>

      <button
        type="button"
        onClick={() => setMint(DEMO_MINT)}
        className="inline-flex items-center gap-1.5 text-xs text-fg-muted underline-offset-4 hover:text-fg hover:underline"
      >
        <FlaskConical className="size-3.5" aria-hidden />
        Try the JOB demo token — a completed example investigation
      </button>
    </form>
  );
}
