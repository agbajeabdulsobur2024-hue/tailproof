"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Command, Loader2, Search } from "lucide-react";
import { fetchRecentInvestigations, startInvestigation } from "@/lib/api";
import type { InvestigationSummary } from "@/lib/types";
import { formatGeneratedAt, shortAddress, validateMint } from "@/lib/format";
import { STAGES } from "@/components/StageRail";
import { cn } from "@/lib/utils";

/**
 * ⌘K command palette (reference synthesis §10: command palette +
 * keyboard as the fast path). One place to: enter a mint and start
 * an investigation, jump to a stage of the investigation on screen,
 * or reopen a recent investigation. Opens on Cmd/Ctrl+K or `/`
 * when not typing in a field; closes on Escape.
 *
 * It never shows backend status, usage counters or versions — the
 * customer-facing information principle. It never invents data:
 * recent investigations come from the backend list endpoint.
 */
export function CommandPalette({
  investigationId,
}: {
  investigationId: string | null;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [recent, setRecent] = useState<InvestigationSummary[] | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const close = useCallback(() => {
    setOpen(false);
    setQuery("");
    setError(null);
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      const typing =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((v) => !v);
        return;
      }
      if (e.key === "/" && !open && !typing) {
        e.preventDefault();
        setOpen(true);
        return;
      }
      if (e.key === "Escape" && open) {
        e.preventDefault();
        close();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, close]);

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
    let cancelled = false;
    fetchRecentInvestigations(5)
      .then((items) => {
        if (!cancelled) setRecent(items);
      })
      .catch(() => {
        if (!cancelled) setRecent(null);
      });
    return () => {
      cancelled = true;
    };
  }, [open ]);

  async function investigate() {
    const mint = query.trim();
    const problem = validateMint(mint);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    setStarting(true);
    try {
      const { investigation_id } = await startInvestigation(mint);
      close();
      router.push(`/investigations/${investigation_id}`);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not start the investigation.",
      );
      setStarting(false);
    }
  }

  const q = query.trim().toLowerCase();
  const looksLikeMint = q.length >= 8;
  const stageMatches = STAGES.filter((s) =>
    `${s.label} ${s.note}`.toLowerCase().includes(q),
  );

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex min-h-10 items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm text-fg-muted transition-colors hover:border-line-strong hover:text-fg"
        aria-label="Open command palette — investigate a token, jump to a stage, or reopen a recent investigation"
      >
        <Search className="size-4" aria-hidden />
        <span className="hidden sm:inline">Investigate…</span>
        <kbd className="hidden items-center gap-0.5 rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-fg-faint md:inline-flex">
          <Command className="size-3" aria-hidden />K
        </kbd>
      </button>

      {open && (
        <div
          className="fixed inset-0 z-[60] flex items-start justify-center bg-ink/60 px-4 pt-[12vh]"
          role="presentation"
          onClick={close}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Command palette"
            className="w-full max-w-lg overflow-hidden rounded-lg border border-line bg-surface shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void investigate();
              }}
              className="flex items-center gap-2 border-b border-line px-4"
            >
              <Search className="size-4 shrink-0 text-fg-faint" aria-hidden />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Paste a mint address, or type a stage…"
                autoComplete="off"
                autoCapitalize="off"
                autoCorrect="off"
                spellCheck={false}
                className="h-12 min-w-0 flex-1 bg-transparent font-mono text-sm text-fg placeholder:font-sans placeholder:text-fg-faint focus:outline-none"
                aria-label="Mint address or stage"
              />
              <button
                type="submit"
                disabled={starting || !looksLikeMint}
                className="inline-flex min-h-9 shrink-0 items-center gap-1 rounded-md bg-accent px-3 text-sm font-semibold text-accent-ink disabled:opacity-40"
              >
                {starting ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                ) : (
                  <>
                    Investigate
                    <ArrowRight className="size-4" aria-hidden />
                  </>
                )}
              </button>
            </form>

            <div className="max-h-[50vh] overflow-y-auto p-2">
              {error && (
                <p role="alert" className="px-2 py-2 text-sm text-danger">
                  {error}
                </p>
              )}

              {investigationId && stageMatches.length > 0 && (
                <div>
                  <p className="px-2 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-widest text-fg-faint">
                    Jump to a stage
                  </p>
                  <ul>
                    {stageMatches.map((s) => (
                      <li key={s.id}>
                        <a
                          href={`/investigations/${investigationId}#${s.id}`}
                          onClick={close}
                          className="flex items-center gap-3 rounded-md px-2 py-2 text-sm text-fg-muted hover:bg-surface-2 hover:text-fg"
                        >
                          <span className="flex size-6 shrink-0 items-center justify-center rounded-full border border-line-strong font-mono text-[11px] tabular-nums">
                            {s.n}
                          </span>
                          {s.label}
                          <span className="ml-auto text-xs text-fg-faint">
                            {s.note}
                          </span>
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div>
                <p className="px-2 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-widest text-fg-faint">
                  Recent investigations
                </p>
                {recent === null ? (
                  <p className="px-2 py-2 text-sm text-fg-muted">
                    Recent investigations are unavailable right now.
                  </p>
                ) : recent.length === 0 ? (
                  <p className="px-2 py-2 text-sm text-fg-muted">
                    No investigations yet — paste a mint above to start
                    one.
                  </p>
                ) : (
                  <ul>
                    {recent.map((inv) => (
                      <li key={inv.investigation_id}>
                        <a
                          href={`/investigations/${inv.investigation_id}`}
                          onClick={close}
                          className={cn(
                            "flex items-center gap-3 rounded-md px-2 py-2 text-sm hover:bg-surface-2",
                            inv.investigation_id === investigationId
                              ? "text-fg"
                              : "text-fg-muted hover:text-fg",
                          )}
                        >
                          <span className="font-mono text-xs">
                            {shortAddress(inv.mint, 8, 8)}
                          </span>
                          <span className="ml-auto text-xs tabular-nums text-fg-faint">
                            {formatGeneratedAt(inv.created_at)}
                          </span>
                        </a>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <p className="border-t border-line px-2 pb-1 pt-2 text-[11px] leading-relaxed text-fg-faint">
                ⌘K to open · Esc to close · Enter investigates the mint
                above. An investigation takes about 25 seconds live and
                uses exactly 15 CoinGecko calls.
              </p>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
