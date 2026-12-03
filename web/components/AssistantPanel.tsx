"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2, MessageSquareText, Send, Wrench } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { sendAssistantMessage } from "@/lib/api";
import type { AssistantToolCall } from "@/lib/types";
import { shortAddress, solscanTxUrl } from "@/lib/format";
import { cn } from "@/lib/utils";

interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  toolCalls?: AssistantToolCall[];
  evidenceRefs?: string[];
  provider?: string;
  fallback?: boolean;
}

const SESSION_KEY = (investigationId: string) =>
  `tailproof:assistant-session:${investigationId}`;

/** Render one evidence ref line; link bare signatures to Solscan. */
function EvidenceRefLine({ text }: { text: string }) {
  const match = text.match(/\b([1-9A-HJ-NP-Za-km-z]{32,88})\b/);
  if (!match) return <span className="break-all">{text}</span>;
  const addr = match[1];
  const before = text.slice(0, match.index);
  const after = text.slice((match.index ?? 0) + addr.length);
  const isTx = addr.length >= 80;
  return (
    <span className="break-all">
      {before}
      <a
        href={isTx ? solscanTxUrl(addr) : `https://solscan.io/account/${addr}`}
        target="_blank"
        rel="noreferrer"
        className="text-accent underline-offset-4 hover:underline"
      >
        {shortAddress(addr, 8, 8)}
      </a>
      {after}
    </span>
  );
}

/**
 * Screen C — AI investigation assistant.
 *
 * Right-hand panel on desktop, full-screen sheet on mobile (the page
 * renders this component in both places). It talks only to the
 * backend assistant endpoint, which owns session context and tool
 * calls; the frontend never invents an answer.
 *
 * Honest fallback: when the backend reports `fallback: true` (no LLM
 * configured), the reply is a quote of the stored deterministic
 * report — the panel says so, every time, and never presents it as
 * generated AI.
 */
export function AssistantPanel({
  mint,
  investigationId,
  ready,
  initialQuestion,
  compact = false,
}: {
  mint: string;
  investigationId: string;
  /** True once the investigation completed or failed. */
  ready: boolean;
  initialQuestion?: string | null;
  compact?: boolean;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fallbackSeen, setFallbackSeen] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(() => {
    // Lazy initializer (not an effect): read the persisted session id
    // once. Guarded for server rendering, where localStorage is absent.
    if (typeof window === "undefined") return null;
    try {
      return localStorage.getItem(SESSION_KEY(investigationId));
    } catch {
      return null;
    }
  });
  const autoSentRef = useRef(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const idRef = useRef(0);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setError(null);
    setSending(true);
    const userMsg: ChatMessage = {
      id: ++idRef.current,
      role: "user",
      content: trimmed,
    };
    setMessages((m) => [...m, userMsg]);
    setInput("");
    try {
      const res = await sendAssistantMessage({
        session_id: sessionId,
        message: trimmed,
        mint,
        investigation_id: investigationId,
      });
      setSessionId(res.session_id);
      try {
        localStorage.setItem(SESSION_KEY(investigationId), res.session_id);
      } catch {
        // Non-fatal.
      }
      if (res.fallback) setFallbackSeen(true);
      setMessages((m) => [
        ...m,
        {
          id: ++idRef.current,
          role: "assistant",
          content: res.reply,
          toolCalls: res.tool_calls ?? [],
          evidenceRefs: res.evidence_refs ?? [],
          provider: res.provider,
          fallback: res.fallback,
        },
      ]);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "The assistant did not respond. Try again.",
      );
    } finally {
      setSending(false);
    }
  }

  // First turn from the home screen's question box, sent once the
  // investigation has finished so the assistant can quote the report.
  useEffect(() => {
    if (ready && initialQuestion && !autoSentRef.current) {
      autoSentRef.current = true;
      send(initialQuestion);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, initialQuestion]);

  return (
    <div
      className={cn(
        "flex min-h-0 flex-col",
        compact ? "h-full" : "h-[560px] lg:h-[calc(100vh-14rem)] lg:sticky lg:top-8",
      )}
    >
      <div className="border-b border-line pb-3">
        <h2 className="flex items-center gap-2 text-base font-semibold tracking-tight">
          <MessageSquareText className="size-4 text-accent" aria-hidden />
          Investigation assistant
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-fg-muted">
          Ask follow-up questions about this token. The assistant keeps
          the investigation in context — you don&apos;t need to repeat
          the mint address.
        </p>
        {fallbackSeen && (
          <p className="mt-2 rounded-md border border-warn/40 bg-warn/10 px-2.5 py-2 text-xs leading-relaxed text-warn">
            No language model is configured for this deployment, so
            answers are quoted from the deterministic investigation
            report — not generated AI. The report itself is still
            shown in full.
          </p>
        )}
      </div>

      <div
        className="min-h-0 flex-1 space-y-4 overflow-y-auto py-4 pr-1"
        aria-live="polite"
      >
        {messages.length === 0 && !sending && (
          <div className="space-y-2 text-sm text-fg-muted">
            <p>Try asking:</p>
            <ul className="space-y-1.5">
              {[
                "What's happening with this token?",
                "Is the volume suspicious?",
                "Show me the evidence.",
              ].map((q) => (
                <li key={q}>
                  <button
                    type="button"
                    onClick={() => send(q)}
                    disabled={!ready}
                    className="rounded-full border border-line bg-surface-2 px-3 py-1.5 text-xs text-fg-muted transition-colors hover:border-line-strong hover:text-fg disabled:opacity-50"
                  >
                    {q}
                  </button>
                </li>
              ))}
            </ul>
            {!ready && (
              <p className="text-xs text-fg-faint">
                The investigation is still running — you can ask once
                the report is ready.
              </p>
            )}
          </div>
        )}
        {messages.map((m) => (
          <div
            key={m.id}
            className={cn(
              "rounded-lg border p-3",
              m.role === "user"
                ? "ml-6 border-line-strong bg-surface-2"
                : "mr-2 border-line bg-surface",
            )}
          >
            <p className="mb-1 text-xs font-medium text-fg-faint">
              {m.role === "user" ? "You" : "Tailproof"}
              {m.provider && m.role === "assistant" && (
                <span className="ml-2 font-normal">via {m.provider}</span>
              )}
              {m.fallback && (
                <Badge variant="warn" className="ml-2">
                  deterministic quote
                </Badge>
              )}
            </p>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-fg">
              {m.content}
            </p>
            {m.toolCalls && m.toolCalls.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {m.toolCalls.map((t, i) => (
                  <Badge key={i} variant="outline" className="font-mono">
                    <Wrench className="mr-1 size-3" aria-hidden />
                    {t.name}
                  </Badge>
                ))}
              </div>
            )}
            {m.evidenceRefs && m.evidenceRefs.length > 0 && (
              <details className="mt-2">
                <summary className="cursor-pointer text-xs text-fg-muted hover:text-fg">
                  Evidence refs ({m.evidenceRefs.length})
                </summary>
                <ul className="mt-1.5 space-y-1 font-mono text-xs text-fg-muted">
                  {m.evidenceRefs.map((r, i) => (
                    <li key={i}>
                      <EvidenceRefLine text={r} />
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        ))}
        {sending && (
          <div className="space-y-2">
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-4 w-1/2" />
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {error && (
        <p role="alert" className="pb-2 text-sm text-danger">
          {error}
        </p>
      )}

      <form
        className="flex gap-2 border-t border-line pt-3"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <Input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about this investigation…"
          aria-label="Ask the investigation assistant"
          autoComplete="off"
          disabled={sending}
        />
        <Button type="submit" disabled={sending || !input.trim()} aria-label="Send">
          {sending ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <Send className="size-4" aria-hidden />
          )}
        </Button>
      </form>
    </div>
  );
}
