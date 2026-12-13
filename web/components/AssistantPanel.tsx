"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Check, Copy, Loader2, RotateCcw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Markdown } from "@/lib/markdown";
import { ClassificationPill } from "@/components/ui/telemetry";
import { useUnderstandVerifyOptional } from "@/components/UnderstandVerify";
import { isStoreUnavailableError, fetchInvestigation, fetchTranscript, sendAssistantMessage } from "@/lib/api";
import type {
  AssistantInterpretation,
  AssistantPlan,
  AssistantToolCall,
  AssistantToolResult,
  CheckReport,
  TranscriptEntry,
} from "@/lib/types";
import {
  formatBoundaryLiquidity,
  formatGeneratedAt,
  formatInt,
  formatUsd,
  shortAddress,
  solscanTxUrl,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import { AudienceLead, useAudienceMode } from "@/components/AudienceMode";
/* Beginner readability (slice 1): the guided questions are
   derived from this investigation's own report, and a guided
   answer is a deterministic plain-language answer written from
   that stored report — the same whether the LLM is available
   or not. Slice 2: the proactive intro is derived from the
   same report (deriveIntro) — deterministic, frontend-only,
   never a server turn. */
import {
  deriveIntro,
  guidedQuestions as deriveGuidedQuestions,
  type GuidedQuestion,
} from "@/lib/plainLanguage";

interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  /** Unix ms; rendered as a quiet timestamp under the message. */
  ts: number;
  toolCalls?: AssistantToolCall[];
  evidenceRefs?: string[];
  provider?: string;
  fallback?: boolean;
  /** Why this reply fell back, when it did (see AssistantResponse). */
  fallbackReason?: string | null;
  /** WS6: the agent task this turn concerns, when the backend
   *  ran it through task creation. Stored D7 transcripts carry no
   *  task id, so restored turns have none — only live turns link. */
  taskId?: string | null;
  taskState?: string | null;
  /** M-05: the execution trace for this turn — the backend's plan,
   *  the compact results of the tools it ran, and the
   *  interpreter's reading of those results. Restored transcript
   *  turns carry the plan only (tool results and interpretation
   *  are not stored in the transcript). */
  plan?: AssistantPlan | null;
  toolResults?: AssistantToolResult[] | null;
  interpretation?: AssistantInterpretation | null;
}

const SESSION_KEY = (investigationId: string) =>
  `tailproof:assistant-session:${investigationId}`;
const TRANSCRIPT_KEY = (investigationId: string) =>
  `tailproof:assistant-transcript:${investigationId}`;
const AUTOSENT_KEY = (investigationId: string) =>
  `tailproof:assistant-autosent:${investigationId}`;

/**
 * Plain-language label for a tool the assistant called (audit D8).
 * The label stays as provenance — what the assistant did — but the
 * raw function name is internal wiring, not customer-facing text.
 * Unknown tools fall back to a generic label rather than the name.
 *
 * Tier 1: `compare_tokens` names its slots — slot A is "the first
 * one", slot B "the second one" — by investigation id when the call
 * carried them. An unqualified "its liquidity" / "its volume" inside
 * a comparison is ambiguous: the backend asks which token is meant,
 * and that clarification renders as the reply text — the frontend
 * never guesses a slot.
 *
 * CoinGecko centrality (founder, 4 Dec 2026): a tool result's
 * provenance survives into its label — market observations are
 * CoinGecko data from the stored report (never live), liquidity
 * observations are independently verified on-chain evidence. The
 * two sources are never blurred into one undifferentiated figure.
 */
function toolLabel(call: AssistantToolCall): string {
  switch (call.name) {
    case "investigate_token":
      return "Started an investigation";
    case "get_market_overview":
      return "Checked market data — CoinGecko (stored report, not live)";
    case "get_liquidity_observations":
      return "Checked liquidity — on-chain evidence";
    case "get_evidence":
      return "Looked up stored evidence";
    case "get_risk_findings":
      return "Checked what the investigation establishes about risk — no risk conclusion is drawn";
    case "analyse_volume_liquidity_relationship":
      return "Compared volume and liquidity side by side — no validated relationship assessed";
    case "await_investigation":
      return "Checked whether the investigation had finished";
    case "compare_tokens": {
      const args = call.arguments ?? {};
      const a =
        typeof args.investigation_a_id === "string"
          ? args.investigation_a_id
          : null;
      const b =
        typeof args.investigation_b_id === "string"
          ? args.investigation_b_id
          : null;
      if (a && b) {
        return `Compared two tokens — A ${shortAddress(a, 6, 4)} vs B ${shortAddress(b, 6, 4)} (stored reports)`;
      }
      return "Compared two tokens (stored reports)";
    }
    default:
      return "Checked the report";
  }
}

/** Map one stored D7 transcript entry onto a panel message. The
 *  server `seq` becomes the local id (unique per investigation);
 *  the caller keeps the id counter ahead of restored entries. */
function transcriptEntryToMessage(entry: TranscriptEntry): ChatMessage | null {
  if (
    !entry ||
    typeof entry.content !== "string" ||
    (entry.role !== "user" && entry.role !== "assistant")
  ) {
    return null;
  }
  return {
    id: entry.seq,
    role: entry.role,
    content: entry.content,
    ts: typeof entry.ts === "number" ? entry.ts : Date.now(),
    toolCalls: entry.tool_calls ?? [],
    evidenceRefs: entry.evidence_refs ?? [],
    provider: entry.provider,
    fallback: entry.fallback,
    fallbackReason: entry.fallback_reason ?? null,
    plan: entry.plan ?? null,
  };
}

/** Read the persisted transcript (empty array when absent/unreadable). */
function readTranscript(investigationId: string): ChatMessage[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(TRANSCRIPT_KEY(investigationId));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as ChatMessage[];
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (m) => m && typeof m.content === "string" && m.role,
    );
  } catch {
    return [];
  }
}

/** Follow-up chips shown after each assistant answer (design
 *  spec §5). */
const FOLLOW_UPS = [
  "What remains unverified?",
  "What should we investigate next?",
  "Explain this in plain English.",
];

/** L3 next steps (readability programme, Phase 1) — the follow-up
 *  chip the backend has no answering path for. It is answered
 *  locally and deterministically from the report's own §9 list
 *  (`report.next_steps`), never from the LLM and never as a server
 *  turn — like deriveIntro, a view over the stored report. The
 *  list is absent on records completed before the field existed;
 *  then the chip is not offered and the question falls through to
 *  the backend as before. */
const NEXT_STEPS_QUESTION = "What should we investigate next?";

/** The deterministic answer to NEXT_STEPS_QUESTION from the
 *  report's §9 list, or null when the report carries no list.
 *  Each bullet is rendered verbatim (minus its "- " prefix) as a
 *  numbered step — blocker included, since the bullet already
 *  states it. No rewording, no new inference. */
function nextStepsAnswer(report: CheckReport | null): string | null {
  if (!report) return null;
  const raw = (report as unknown as { next_steps?: unknown }).next_steps;
  if (!Array.isArray(raw)) return null;
  const steps = raw
    .filter((item): item is string => typeof item === "string")
    .map((bullet) => (bullet.startsWith("- ") ? bullet.slice(2) : bullet))
    .filter((step) => step.trim().length > 0);
  if (steps.length === 0) return null;
  return (
    "The report's suggested next investigations, from this check's own gaps:\n\n" +
    steps.map((step, i) => `${i + 1}. ${step}`).join("\n")
  );
}

/* -------------------------------------------------------------------------- */
/* In-reply citation pills (spec §6.1.5)                                      */
/*                                                                            */
/* Field references inside assistant replies — `pools_discovered`,           */
/* `PumpSwap`, `boundary_liquidity`, first-24h volume, E4/E5 evidence        */
/* refs, and the same family of stored-report fields — are parsed into        */
/* interactive ClassificationPill buttons (tone="exact"). Clicking a         */
/* pill switches the Tabs value to "evidence", smooth-scrolls to the          */
/* matching evidence section, and highlights its border for 1500ms.          */
/*                                                                            */
/* The reference → section map mirrors InvestigationPage's                   */
/* CITATION_TARGETS (the rail-level pills in AssistantRailExtras) so         */
/* the two pill sets always land on the same section; the target ids         */
/* are the spine section ids in ReportView (`liquidity`, `trading`,          */
/* `evidence`).                                                                */
/*                                                                            */
/* Parsing runs on prose only: fenced code blocks and inline `code`          */
/* spans are quoted content, not prose, so references inside them are        */
/* left verbatim — the same rule the Markdown renderer applies to            */
/* formatting. Corner case: a reference used as Markdown link text          */
/* is split at the pill, leaving the URL part as plain text —               */
/* assistant replies do not link field names, so this is not a              */
/* supported shape.                                                          */
/*                                                                            */
/* Rendering limit (honest): the Markdown renderer lives in                  */
/* lib/markdown.tsx, outside this file, so a citation cannot be              */
/* injected inline into a paragraph. Each prose segment between pills        */
/* is rendered through the unchanged <Markdown> component, which             */
/* means a mid-sentence citation breaks the paragraph around the pill        */
/* instead of sitting inside the sentence. Messages with no citation         */
/* render exactly as before — a single <Markdown> over the whole text.      */
/* -------------------------------------------------------------------------- */

/** Section id a citation reference jumps to. */
const CITATION_TARGET_BY_REF: Record<string, string> = {
  pools_discovered: "liquidity",
  pools_with_market: "liquidity",
  boundary_liquidity: "liquidity",
  pumpswap: "liquidity",
  "first-24h volume": "trading",
  "first 24h volume": "trading",
  total_trades: "trading",
  total_volume_usd: "trading",
  e4: "evidence",
  "e4 evidence": "evidence",
  e5: "evidence",
  "e5 evidence": "evidence",
};

/** One citation alternative, longest first so "E4 evidence" wins
 *  over bare "E4". Matched case-insensitively. Snake_case field
 *  references render a plain-language pill label (below) instead
 *  of the code identifier; every other match keeps the reply's
 *  own casing as its label. */
const CITATION_RE =
  /\b(pools_discovered|pools_with_market|boundary_liquidity|total_volume_usd|total_trades|PumpSwap|first-24h volume|first 24h volume|E[45](?:\s+evidence)?)\b/gi;

/** Plain-language pill label for each snake_case field reference,
 *  keyed by the same normalised match as CITATION_TARGET_BY_REF.
 *  Wording follows the plain language the report already uses
 *  ("pools discovered" / "with market data" in the trading
 *  summary; "first-24h volume" in the monitor and the E5 plain
 *  line) — the pill says what the evidence is, not the field
 *  name that stores it. */
const CITATION_LABEL_BY_REF: Record<string, string> = {
  pools_discovered: "pools discovered",
  pools_with_market: "pools with market data",
  boundary_liquidity: "boundary liquidity",
  total_volume_usd: "first-24h volume",
  total_trades: "trades",
};

/** Fenced code blocks (``` … ```) and inline `code` spans. */
const CODE_REGION_RE = /```[\s\S]*?(?:```|$)|`[^`\n]+`/g;

type ReplyPart =
  | { kind: "text"; text: string }
  | { kind: "cite"; label: string; targetId: string };

/** Split reply text into prose segments and citation pills.
 *  Code regions pass through as untouched prose; only prose is
 *  scanned for references. Returns a single text part when the
 *  reply carries no citation, so the caller can render it exactly
 *  as before. */
function splitReplyIntoCitationParts(text: string): ReplyPart[] {
  const parts: ReplyPart[] = [];
  const pushText = (segment: string) => {
    if (segment) parts.push({ kind: "text", text: segment });
  };
  const pushCitations = (prose: string) => {
    let last = 0;
    CITATION_RE.lastIndex = 0;
    let m: RegExpExecArray | null;
    while ((m = CITATION_RE.exec(prose)) !== null) {
      const key = m[1].toLowerCase().replace(/\s+/g, " ");
      const targetId = CITATION_TARGET_BY_REF[key];
      if (!targetId) continue;
      if (m.index > last) pushText(prose.slice(last, m.index));
      parts.push({
        kind: "cite",
        label: CITATION_LABEL_BY_REF[key] ?? m[1],
        targetId,
      });
      last = m.index + m[0].length;
    }
    if (last < prose.length) pushText(prose.slice(last));
  };
  // Walk the reply region by region: code regions are prose as
  // far as citation parsing is concerned (never scanned), prose
  // regions are scanned.
  let last = 0;
  CODE_REGION_RE.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = CODE_REGION_RE.exec(text)) !== null) {
    if (m.index > last) pushCitations(text.slice(last, m.index));
    pushText(m[0]);
    last = m.index + m[0].length;
  }
  if (last < text.length) pushCitations(text.slice(last));
  if (parts.length === 0) parts.push({ kind: "text", text });
  return parts;
}

/** One in-reply citation pill: the rail pills' exact shape — a
 *  button wrapping a ClassificationPill (tone="exact"). Rendered
 *  as a plain (non-button) pill when no jump is available, so a
 *  pill never pretends to be interactive. */
function CitationPill({
  label,
  targetId,
  onCite,
}: {
  label: string;
  targetId: string;
  onCite: ((targetId: string) => void) | null;
}) {
  const pill = <ClassificationPill tone="exact" label={label} />;
  if (!onCite) return pill;
  return (
    <button
      type="button"
      onClick={() => onCite(targetId)}
      aria-label={`Jump to evidence for ${label}`}
      className="my-1 cursor-pointer rounded-[var(--radius-chip)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      {pill}
    </button>
  );
}

/** An assistant reply with its field references parsed into
 *  citation pills. Citation-free replies render through the
 *  unchanged single-<Markdown> path. */
function AssistantReply({
  text,
  onCite,
}: {
  text: string;
  /** Null when no jump is available (standalone page): pills
   *  render as plain labels rather than dead buttons. */
  onCite: ((targetId: string) => void) | null;
}) {
  const parts = splitReplyIntoCitationParts(text);
  if (parts.length === 1 && parts[0].kind === "text") {
    return <Markdown text={text} />;
  }
  return (
    <>
      {parts.map((part, i) =>
        part.kind === "cite" ? (
          <CitationPill
            key={i}
            label={part.label}
            targetId={part.targetId}
            onCite={onCite}
          />
        ) : (
          <Markdown key={i} text={part.text} />
        ),
      )}
    </>
  );
}

function formatTime(ts: number): string {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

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

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
        } catch {
          // Clipboard unavailable; fall back to selecting via a
          // temporary textarea is overkill for a convenience button.
          return;
        }
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
      className="inline-flex items-center gap-1 px-1 py-1 text-xs text-fg-faint hover:text-fg"
    >
      {copied ? (
        <Check className="size-3.5 text-accent" aria-hidden />
      ) : (
        <Copy className="size-3.5" aria-hidden />
      )}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

/** M-05: one compact tool result, rendered as plain language.
 *  The backend returns only the key scalars per tool
 *  (backend/assistant.py `_compact_tool_result`) — never the full
 *  result — so each known shape is read field by field, and an
 *  unknown shape falls back to its field names rather than raw
 *  JSON. A failed tool shows its error verbatim (truncated
 *  server-side). */
function ToolResultLine({ result }: { result: AssistantToolResult }) {
  const label = toolLabel({ name: result.tool });
  if (!result.ok) {
    return (
      <li>
        {label} — failed
        {typeof result.error === "string" && result.error
          ? `: ${result.error}`
          : ""}
      </li>
    );
  }
  switch (result.tool) {
    case "get_market_overview": {
      const trades =
        typeof result.total_trades === "number"
          ? formatInt(result.total_trades)
          : null;
      const volume =
        typeof result.total_volume_usd === "number"
          ? formatUsd(result.total_volume_usd)
          : null;
      return (
        <li>
          {label} —{" "}
          {typeof result.pools_discovered === "number"
            ? `${result.pools_discovered} pools discovered`
            : "pools discovered: unknown"}
          {typeof result.pools_with_market === "number"
            ? `, ${result.pools_with_market} with market data`
            : ""}
          {trades !== null ? `, ${trades} trades` : ""}
          {volume !== null ? `, ${volume}` : ""}
          {result.volume_partial === true ? " (partial, lower bound)" : ""}
        </li>
      );
    }
    case "get_liquidity_observations": {
      const observations = Array.isArray(result.observations)
        ? result.observations
        : [];
      if (observations.length === 0) {
        return <li>{label} — no observations returned.</li>;
      }
      return (
        <li>
          {label} —
          <ul className="mt-0.5 list-disc pl-5">
            {observations.map((o, i) => {
              if (o === null || typeof o !== "object") return null;
              const obs = o as Record<string, unknown>;
              const pool =
                typeof obs.pool === "string" ? obs.pool : null;
              const classification =
                typeof obs.classification === "string"
                  ? obs.classification
                  : null;
              const figure = formatBoundaryLiquidity(
                typeof obs.boundary_liquidity_usd === "string" ||
                  typeof obs.boundary_liquidity_usd === "number"
                  ? obs.boundary_liquidity_usd
                  : null,
                classification,
              );
              return (
                <li key={i}>
                  {pool ? shortAddress(pool, 8, 6) : "Unknown pool"}
                  {classification ? ` — ${classification}` : ""}
                  {figure !== "Unknown" ? ` ${figure}` : ""}
                </li>
              );
            })}
          </ul>
        </li>
      );
    }
    case "get_evidence":
      return (
        <li>
          {label} —{" "}
          {result.found === true ? "match found" : "no match"}
          {typeof result.matches === "number"
            ? `, ${result.matches} match${result.matches === 1 ? "" : "es"}`
            : ""}
        </li>
      );
    case "compare_tokens":
      return (
        <li>
          {label} —{" "}
          {typeof result.rows === "number"
            ? `${result.rows} field rows compared`
            : "compared"}
          {typeof result.warnings === "number"
            ? `, ${result.warnings} warning${result.warnings === 1 ? "" : "s"}`
            : ""}
        </li>
      );
    case "investigate_token":
      return (
        <li>
          {label} —{" "}
          {typeof result.investigation_id === "string"
            ? `investigation ${shortAddress(result.investigation_id, 8, 6)}`
            : "investigation started"}
          {typeof result.status === "string" ? ` (${result.status})` : ""}
        </li>
      );
    default: {
      const keys = Array.isArray(result.keys)
        ? (result.keys as unknown[]).map(String)
        : Object.keys(result).filter(
            (k) => k !== "tool" && k !== "ok" && k !== "error",
          );
      return (
        <li>
          {label}
          {keys.length > 0 ? ` — fields: ${keys.join(", ")}` : ""}
        </li>
      );
    }
  }
}

/** M-05: the execution trace for one assistant turn — what the
 *  backend planned, which tools ran in what order with their
 *  results, and what the interpreter concluded. The plan is the
 *  backend's own demonstrability mechanism; the trace is shown
 *  here so tool execution is visible, not just claimed in the
 *  reply prose. Collapsed by default: the reply is the answer,
 *  the trace is the check. */
function TraceDetails({
  message,
}: {
  message: ChatMessage;
}) {
  const hasPlan = message.plan != null;
  const hasResults =
    Array.isArray(message.toolResults) && message.toolResults.length > 0;
  const hasInterpretation = message.interpretation != null;
  if (!hasPlan && !hasResults && !hasInterpretation) return null;
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-xs text-fg-muted hover:text-fg">
        How this answer was reached
      </summary>
      <div className="mt-1.5 space-y-2 border-l-2 border-line pl-3 text-xs leading-relaxed text-fg-muted">
        {hasPlan && message.plan ? (
          <div>
            <p className="font-medium text-fg">Plan — {message.plan.category}</p>
            {message.plan.summary ? (
              <p>{message.plan.summary}</p>
            ) : null}
            {message.plan.steps.length > 0 ? (
              <ol className="mt-1 list-decimal space-y-0.5 pl-5">
                {message.plan.steps.map((step, i) => (
                  <li key={i}>
                    {toolLabel({
                      name: step.tool,
                      arguments: step.arguments,
                    })}
                    {step.purpose ? ` — ${step.purpose}` : ""}
                  </li>
                ))}
              </ol>
            ) : null}
            {message.plan.answerable === false ? (
              <p>
                The plan marked this question unanswerable from the
                stored report.
              </p>
            ) : null}
            {message.plan.gaps.length > 0 ? (
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {message.plan.gaps.map((gap, i) => (
                  <li key={i}>
                    Could not establish: {gap.what} ({gap.why})
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
        {hasResults && message.toolResults ? (
          <div>
            <p className="font-medium text-fg">Tool results</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-5">
              {message.toolResults.map((r, i) => (
                <ToolResultLine key={`${r.tool}-${i}`} result={r} />
              ))}
            </ul>
          </div>
        ) : null}
        {hasInterpretation && message.interpretation ? (
          <div>
            <p className="font-medium text-fg">Interpretation</p>
            {message.interpretation.claims.length > 0 ? (
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {message.interpretation.claims.map((claim, i) => (
                  <li key={i}>
                    <span className="font-mono">{claim.classification}</span>
                    {" — "}
                    {claim.text}
                  </li>
                ))}
              </ul>
            ) : null}
            {message.interpretation.unknowns.length > 0 ? (
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {message.interpretation.unknowns.map((u, i) => (
                  <li key={i}>
                    Unknown: {u.what} ({u.why})
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>
    </details>
  );
}

/**
 * Screen C — AI investigation assistant, the ASK function
 * (terminal.html §6).
 *
 * Terminal shape, not a chat product: plain paragraphs with speaker
 * labels (You / Tailproof), separated by hairlines — no bubbles, no
 * rounded message cards, no avatar, no greeting. Amber appears only
 * on the ASK button and the sending state. The panel is one instance
 * mounted by the investigation page: a docked side panel at lg+ and
 * the third standalone phone below lg, so the transcript survives
 * view and breakpoint changes alike.
 *
 * It talks only to the backend assistant endpoint, which owns
 * session context and tool calls; the frontend never invents an
 * answer.
 *
 * Honest fallback: when the backend reports `fallback: true`, the
 * reply is a quote of the stored deterministic report — the panel
 * says so, every time, and never presents it as generated AI. The
 * banner distinguishes the two fallback reasons the backend
 * reports: "not_configured" (no LLM set up) and "provider_failed"
 * (a configured model failed this turn).
 *
 * Motion: none. Asking is a keyboard action used repeatedly, so per
 * the animate skill's gate it must not animate — view switches and
 * scrolling after a send are instant, never smooth.
 */
export function AssistantPanel({
  mint,
  investigationId,
  ready,
  initialQuestion,
  onClose,
  contextLabel,
  externalAsk,
  askDisabledReason,
  standalone,
  onCite,
  guidedQuestions,
  report,
  showIntro = true,
}: {
  mint: string;
  investigationId: string;
  /** True once the investigation completed or failed. */
  ready: boolean;
  initialQuestion?: string | null;
  /** Panel close control (dismisses at lg+, returns to the report
   *  below lg). */
  onClose?: () => void;
  /** Token label for the header context line, e.g. "JOB". */
  contextLabel?: string | null;
  /** A question sent from the ASK docked strip: when the nonce
   *  changes, the panel sends the text (or focuses the input when
   *  the text is empty). */
  externalAsk?: { text: string; nonce: number } | null;
  /** When set, asking is disabled and this plain-language reason is
   *  shown instead (failed investigation, or still running). */
  askDisabledReason?: string | null;
  /** Standalone page use (/assistant): the page header above takes
   *  vertical room, so the panel fills the remaining viewport
   *  instead of the investigation page's right-hand zone height. */
  standalone?: boolean;
  /** Citation jump (spec §6.1.5): called with the spine section id
   *  when an in-reply citation pill is clicked. The investigation
   *  page wires this to its jumpToEvidence, which owns the mode
   *  switch, the Dialog close below xl, the smooth scroll, and
   *  the 1500ms highlight. When absent, the panel performs the
   *  same jump itself through the UnderstandVerify context (see
   *  citeJump) — that path cannot close the Dialog, so the parent
   *  wiring is the complete one. */
  onCite?: (targetId: string) => void;
  /** Beginner readability (slice 1): the guided questions derived
   *  from this investigation's own report. When provided, the
   *  follow-up chips after each answer are these questions —
   *  the chip shows the short label and sends the full question. */
  guidedQuestions?: GuidedQuestion[];
  /** Beginner readability (slice 2): this investigation's
   *  report. When present, the panel opens with the proactive
   *  deterministic intro (deriveIntro) instead of an empty
   *  "Try asking" list, and the guided questions are derived
   *  from it when the parent did not pass them. Null while the
   *  investigation is running or failed — the panel then keeps
   *  its current empty state. The intro is a view, never a
   *  server turn: it re-derives identically on reload. */
  report?: CheckReport | null;
  /** F1 (readability programme, fix c): hide the proactive
   *  intro in this panel. The investigation page renders the
   *  same summary (deriveIntro) on the report itself, directly
   *  under the conclusion, so a panel beside the report must
   *  not show a second verbatim copy of it. Defaults to true:
   *  the standalone /assistant page keeps the intro, because
   *  no report-page copy sits beside it there. Hiding the
   *  intro never hides the guided questions — they render on
   *  their own, with the same answers. */
  showIntro?: boolean;
}) {
  const { mode: audience } = useAudienceMode();
  const [messages, setMessages] = useState<ChatMessage[]>(() =>
    // Lazy initializer: restore the persisted transcript once.
    readTranscript(investigationId),
  );
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Lazy initializer: restore the fallback banner reason from the
  // LATEST stored assistant reply (the banner tracks the latest
  // answer — see send()). Transcripts written before the reason
  // field existed default to "not_configured".
  const [fallbackReason, setFallbackReason] = useState<
    | "not_configured"
    | "provider_failed"
    | "guided_question"
    | "number_validation"
    | null
  >(() => {
    const stored = [...readTranscript(investigationId)]
      .reverse()
      .find((m) => m.role === "assistant");
    if (!stored || !stored.fallback) return null;
    if (stored.fallbackReason === "provider_failed")
      return "provider_failed";
    if (stored.fallbackReason === "guided_question")
      return "guided_question";
    if (stored.fallbackReason === "number_validation")
      return "number_validation";
    return "not_configured";
  });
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
  /** D9: message count the auto-scroll baseline was last synced
   *  to. The auto-scroll only fires when the count grows past
   *  this baseline — a new message added during an active
   *  conversation. Mount and transcript restore sync the
   *  baseline instead of scrolling, so loading or restoring a
   *  stored transcript never moves the window. */
  const baselineMessageCountRef = useRef<number | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const externalAskRef = useRef<{ text: string; nonce: number } | null>(null);
  const idRef = useRef(0);
  const messagesRef = useRef(messages);
  // D7 transcript restore: the messages present when the restore
  // started, and which investigation it ran for. A message sent
  // while the fetch was in flight is newer than the snapshot — the
  // restore must not clobber it.
  const restoreSnapshotRef = useRef<ChatMessage[] | null>(null);
  const restoreInFlightRef = useRef<string | null>(null);
  const restoredForRef = useRef<string | null>(null);
  /** True once the server transcript was fetched and came back
   *  empty — an honest empty state, not an error. */
  const [serverTranscriptEmpty, setServerTranscriptEmpty] = useState(false);
  /** True when the 10-turn cap dropped older turns (D7). */
  const [transcriptTruncated, setTranscriptTruncated] = useState(false);
  /** True when a stored session id came back as a different id:
   *  the backend silently started a fresh session, so earlier
   *  context was lost. Not an error — but said honestly. */
  const [sessionReset, setSessionReset] = useState(false);
  /** The stored report's observation time (`generated_at_utc`),
   *  for the provenance line below. Null when it could not be
   *  read — the line then states cached-ness without a date,
   *  never an invented timestamp. */
  const [reportGeneratedAt, setReportGeneratedAt] = useState<string | null>(
    null,
  );
  const generatedAtForRef = useRef<string | null>(null);

  /** Citation jump (spec §6.1.5): the Tabs value is the
   *  Understand/Verify mode — "verify" is the Evidence tab, the
   *  same value VerdictEvidenceTabs writes. When the parent wired
   *  onCite (the investigation page's jumpToEvidence), the request
   *  goes there: the parent owns the mode switch for the
   *  controlled path, the Dialog close below xl, the scroll, and
   *  the highlight. Otherwise the panel performs the same jump
   *  itself through the mode context, mirroring jumpToEvidence's
   *  120ms settle delay and 1500ms highlight. On the standalone
   *  /assistant page there is no provider and no onCite, so the
   *  jump is unavailable and pills render as plain labels. */
  const modeCtx = useUnderstandVerifyOptional();
  const highlightTimerRef = useRef<number | null>(null);
  const citeJump = useCallback(
    (targetId: string) => {
      if (onCite) {
        onCite(targetId);
        return;
      }
      if (!modeCtx) return;
      modeCtx.setMode("verify");
      window.setTimeout(() => {
        const el = document.getElementById(targetId);
        if (!el) return;
        el.scrollIntoView({ behavior: "smooth", block: "center" });
        el.classList.add("border-accent", "bg-accent-tint/40");
        if (highlightTimerRef.current !== null) {
          window.clearTimeout(highlightTimerRef.current);
        }
        highlightTimerRef.current = window.setTimeout(() => {
          el.classList.remove("border-accent", "bg-accent-tint/40");
        }, 1500);
      }, 120);
    },
    [onCite, modeCtx],
  );
  /** A pill is a button only when a jump can actually happen. */
  const citeHandler = onCite ?? (modeCtx ? citeJump : null);

  // Keep the id counter ahead of any restored messages.
  useEffect(() => {
    const maxId = messages.reduce((acc, m) => Math.max(acc, m.id), 0);
    if (maxId > idRef.current) idRef.current = maxId;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    messagesRef.current = messages;
    try {
      localStorage.setItem(TRANSCRIPT_KEY(investigationId), JSON.stringify(messages));
    } catch {
      // Non-fatal: transcript just won't survive a reload.
    }
  }, [messages, investigationId]);

  // D7 transcript restore: the server transcript is the durable
  // conversation view — restore it in server seq order on open,
  // replacing the localStorage copy (which stays as the fallback).
  // A 404 means the backend has no D7 endpoint: the localStorage
  // transcript already loaded stays in place. Any other failure
  // does the same. `entries: []` is an honest empty state, not an
  // error. The restore is skipped if the user already sent a
  // message while the fetch was in flight (local is newer).
  useEffect(() => {
    if (restoredForRef.current === investigationId) return;
    if (restoreInFlightRef.current === investigationId) return;
    restoreInFlightRef.current = investigationId;
    restoreSnapshotRef.current = messagesRef.current;
    let cancelled = false;
    void fetchTranscript(investigationId)
      .then((res) => {
        if (cancelled) return;
        if (messagesRef.current !== restoreSnapshotRef.current) return;
        const restored = [...(res.entries ?? [])]
          .sort((a, b) => a.seq - b.seq)
          .map(transcriptEntryToMessage)
          .filter((m): m is ChatMessage => m !== null);
        if (restored.length > 0) {
          const maxId = restored.reduce((acc, m) => Math.max(acc, m.id), 0);
          if (maxId > idRef.current) idRef.current = maxId;
        }
        setTranscriptTruncated(res.truncated === true);
        setServerTranscriptEmpty(restored.length === 0);
        setMessages(restored);
        // D9: the restore replaced the transcript — sync the
        // scroll baseline to the restored length so the restore
        // itself never triggers a scroll. This assignment and the
        // setMessages above run in the same callback, so the
        // re-render's scroll effect sees the updated baseline.
        baselineMessageCountRef.current = restored.length;
        // The banner tracks the latest answer: sync it from the
        // latest restored assistant reply.
        const latestAssistant = [...restored]
          .reverse()
          .find((m) => m.role === "assistant");
        setFallbackReason(
          latestAssistant?.fallback
            ? latestAssistant.fallbackReason === "provider_failed"
              ? "provider_failed"
              : latestAssistant.fallbackReason === "guided_question"
                ? "guided_question"
                : latestAssistant.fallbackReason === "number_validation"
                  ? "number_validation"
                  : "not_configured"
            : null,
        );
        restoredForRef.current = investigationId;
      })
      .catch(() => {
        if (cancelled) return;
        // 404 (backend without D7) or any other failure: keep the
        // localStorage transcript already loaded. Best-effort —
        // never an error state for the panel. Do not refetch.
        restoredForRef.current = investigationId;
      })
      .finally(() => {
        if (restoreInFlightRef.current === investigationId) {
          restoreInFlightRef.current = null;
        }
      });
    return () => {
      cancelled = true;
      if (restoreInFlightRef.current === investigationId) {
        restoreInFlightRef.current = null;
      }
    };
    // Runs once per investigation; the snapshot guard above, not
    // the dependency list, owns the race with sends.
  }, [investigationId]);

  // Instant scroll, never smooth: sending is a keyboard action and
  // the animate skill's gate forbids animating it.
  // D9: scroll only when a NEW message is added during an active
  // conversation. Mount records the baseline without scrolling,
  // and transcript restore syncs the baseline (see the restore
  // effect), so loading or restoring a stored transcript never
  // moves the window.
  useEffect(() => {
    const baseline = baselineMessageCountRef.current;
    if (baseline === null) {
      baselineMessageCountRef.current = messages.length;
      return;
    }
    if (messages.length > baseline) {
      bottomRef.current?.scrollIntoView({ behavior: "auto", block: "end" });
    }
    baselineMessageCountRef.current = messages.length;
  }, [messages, sending]);

  // Provenance timestamp (CoinGecko centrality): the stored
  // report's observation time, for the provenance line. Read once
  // per investigation when it is ready; a failed read leaves the
  // line dateless rather than inventing a timestamp.
  useEffect(() => {
    if (!ready || generatedAtForRef.current === investigationId) return;
    generatedAtForRef.current = investigationId;
    let cancelled = false;
    void fetchInvestigation(investigationId)
      .then((inv) => {
        if (cancelled) return;
        const ts = inv.report?.generated_at_utc ?? null;
        if (typeof ts === "string" && ts) setReportGeneratedAt(ts);
      })
      .catch(() => {
        // Best-effort: the provenance line renders without a date.
      });
    return () => {
      cancelled = true;
    };
  }, [ready, investigationId]);

  const askDisabled = sending || !ready || askDisabledReason != null;

  /* Beginner readability (slice 2): the proactive intro — the
     top 3 things about THIS token, derived from the report by a
     pure function. It is deterministic and frontend-only, so it
     renders identically whether Groq is live or the assistant is
     in deterministic fallback, and it costs no LLM call. It is a
     view, not a message: it is never stored as a server turn and
     never enters the persisted transcript — it renders at the top
     of the panel, above any stored transcript, and re-derives
     identically on reload. Null when there is no report
     (running/failed), so those states keep the current empty
     state.
     The guided questions are the parent's when provided, else
     derived from the same report — one source of truth either
     way; the follow-ups after each answer and the intro's chips
     use the same list. */
  const intro = useMemo(() => deriveIntro(report ?? null), [report]);
  const guided = useMemo(() => {
    const base =
      guidedQuestions && guidedQuestions.length > 0
        ? guidedQuestions
        : report
          ? deriveGuidedQuestions(report)
          : [];
    // L3: the "What should we investigate next?" chip joins the
    // guided list whenever the report carries a §9 list to answer
    // from. The intro chips and the follow-ups share this list,
    // so the chip is offered in both places and answered locally
    // in send(). Records without the list keep the guided list
    // unchanged.
    if (nextStepsAnswer(report ?? null) === null) return base;
    if (base.some((g) => g.question === NEXT_STEPS_QUESTION)) return base;
    return [
      ...base,
      { chip: NEXT_STEPS_QUESTION, question: NEXT_STEPS_QUESTION },
    ];
  }, [guidedQuestions, report]);

  async function send(
    text: string,
    opts?: { appendUser?: boolean; retry?: boolean },
  ) {
    const trimmed = text.trim();
    if (!trimmed || sending || askDisabledReason != null) return;
    // L3: "What should we investigate next?" is answered locally
    // from the report's §9 list — the backend has no answering
    // path for it, and the list is already in the stored report.
    // A view, never a server turn: no LLM call, no CoinGecko
    // spend. It is labelled a guided answer (written from the
    // stored report), like the other deterministic answers, and
    // the banner tracks it as the latest reply. When the report
    // carries no list, the question falls through to the backend
    // as before.
    const localNextSteps = nextStepsAnswer(report ?? null);
    if (
      localNextSteps !== null &&
      trimmed.toLowerCase() === NEXT_STEPS_QUESTION.toLowerCase()
    ) {
      setError(null);
      setInput("");
      setFallbackReason("guided_question");
      setMessages((m) => [
        ...m,
        {
          id: ++idRef.current,
          role: "user",
          content: trimmed,
          ts: Date.now(),
        },
        {
          id: ++idRef.current,
          role: "assistant",
          content: localNextSteps,
          ts: Date.now(),
          fallback: true,
          fallbackReason: "guided_question",
        },
      ]);
      return;
    }
    setError(null);
    setSending(true);
    const appendUser = opts?.appendUser ?? true;
    if (appendUser) {
      const userMsg: ChatMessage = {
        id: ++idRef.current,
        role: "user",
        content: trimmed,
        // send() is an event/effect-driven action, never render; the
        // timestamp is recorded at send time by design.
        ts: Date.now(),
      };
      setMessages((m) => [...m, userMsg]);
    }
    setInput("");
    // The session id sent, for the reset check below: the backend
    // owns sessions, and an unknown id silently starts a fresh one.
    const sentSessionId = sessionId;
    try {
      const res = await sendAssistantMessage({
        session_id: sessionId,
        message: trimmed,
        mint,
        investigation_id: investigationId,
        retry: opts?.retry ?? false,
        audience_mode: audience,
      });
      // A changed id is not an error, but context was lost — say
      // so honestly instead of pretending the follow-up carried
      // the earlier conversation over.
      if (sentSessionId && res.session_id !== sentSessionId) {
        setSessionReset(true);
      }
      setSessionId(res.session_id);
      try {
        localStorage.setItem(SESSION_KEY(investigationId), res.session_id);
      } catch {
        // Non-fatal.
      }
      // The banner tracks the LATEST reply, not any reply: with a
      // live provider (Groq) a fallback turn and a live turn can
      // sit in one transcript, and each answer is labelled on its
      // own message ("Deterministic quote" tag). A live reply
      // clears a banner left by an earlier fallback turn.
      setFallbackReason(
        res.fallback ? (res.fallback_reason ?? "not_configured") : null,
      );
      setMessages((m) => [
        ...m,
        {
          id: ++idRef.current,
          role: "assistant",
          content: res.reply,
          // The reply's arrival time, recorded in send().
          ts: Date.now(),
          toolCalls: res.tool_calls ?? [],
          evidenceRefs: res.evidence_refs ?? [],
          provider: res.provider,
          fallback: res.fallback,
          fallbackReason: res.fallback_reason ?? null,
          taskId: res.task_id ?? null,
          taskState: res.task_state ?? null,
          plan: res.plan ?? null,
          toolResults: res.tool_results ?? null,
          interpretation: res.interpretation ?? null,
        },
      ]);
    } catch (err) {
      // Plain language only (audit B10): the failure text is
      // fixed here, never the API error or an HTTP status —
      // except a 503, whose backend detail is itself the
      // plain-language outage message (see lib/api.ts).
      setError(
        isStoreUnavailableError(err)
          ? err.message
          : "The assistant didn't answer. Try again.",
      );
    } finally {
      setSending(false);
    }
  }

  /** A question from the ASK docked strip: send it once per nonce,
   *  or focus the panel input when the strip sent no text. The send
   *  is deferred past the commit: the strip's submit is a user
   *  event, not render work, so sending synchronously inside this
   *  effect would be a cascading render. */
  useEffect(() => {
    if (!externalAsk) return;
    if (externalAskRef.current?.nonce === externalAsk.nonce) return;
    externalAskRef.current = externalAsk;
    if (!externalAsk.text.trim()) {
      inputRef.current?.focus();
      return;
    }
    const timer = setTimeout(() => void send(externalAsk.text), 0);
    return () => clearTimeout(timer);
    // send is intentionally not a dependency: this effect answers
    // the strip's nonce, not the current send closure.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externalAsk]);

  /** Re-ask the question behind an assistant reply, replacing it. */
  function retry(messageId: number) {
    if (sending) return;
    const current = messagesRef.current;
    const idx = current.findIndex((m) => m.id === messageId);
    if (idx < 0) return;
    let user: ChatMessage | undefined;
    for (let i = idx - 1; i >= 0; i--) {
      if (current[i].role === "user") {
        user = current[i];
        break;
      }
    }
    if (!user) return;
    setError(null);
    // D7: `retry: true` only supersedes the old assistant entry
    // when this is the latest pair — the backend matches on its
    // last stored user message. Re-asking an older reply is a
    // plain re-ask (retry: false), not a supersede.
    const isLatestPair = idx === current.length - 1;
    setMessages(current.slice(0, idx));
    // send() appends nothing when appendUser is false; the original
    // user message stays in place.
    void send(user.content, { appendUser: false, retry: isLatestPair });
  }

  // First turn from the home screen's question box, sent once the
  // investigation has finished so the assistant can quote the report.
  // The autosent flag survives reload, so a restored transcript is
  // never re-asked.
  useEffect(() => {
    if (!ready || !initialQuestion || autoSentRef.current) return;
    let alreadySent = false;
    try {
      alreadySent =
        localStorage.getItem(AUTOSENT_KEY(investigationId)) === "1" ||
        messagesRef.current.some(
          (m) => m.role === "user" && m.content === initialQuestion,
        );
    } catch {
      alreadySent = messagesRef.current.some(
        (m) => m.role === "user" && m.content === initialQuestion,
      );
    }
    if (alreadySent) return;
    autoSentRef.current = true;
    try {
      localStorage.setItem(AUTOSENT_KEY(investigationId), "1");
    } catch {
      // Non-fatal.
    }
    void send(initialQuestion);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, initialQuestion]);

  const lastMessage = messages[messages.length - 1];
  const showFollowUps =
    !sending && lastMessage?.role === "assistant" && ready && askDisabledReason == null;

  /* F1 (c): the intro block is shown only when the caller wants
     it. The guided questions are a separate element: they render
     with the intro when it shows, and on their own when it does
     not, so hiding the duplicated summary never hides the
     guided answers. */
  const showIntroBlock = showIntro && intro !== null;
  const guidedList =
    guided.length > 0 ? (
      <div className="space-y-1.5">
        <p className="text-xs text-fg-faint">Ask about this report:</p>
        <ul className="divide-y divide-line border-y border-line">
          {guided.map((g) => (
            <li key={g.chip}>
              <button
                type="button"
                onClick={() => void send(g.question)}
                disabled={askDisabled}
                className="flex min-h-11 w-full touch-manipulation items-center gap-2 py-2 text-left text-sm text-fg select-none disabled:opacity-50"
              >
                <span aria-hidden className="text-fg-faint">›</span>
                {g.chip}
              </button>
            </li>
          ))}
        </ul>
      </div>
    ) : null;

  return (
    <div
      className={cn(
        "flex min-h-0 w-full min-w-0 flex-1 flex-col",
        standalone
          ? "lg:h-[calc(100dvh-13rem)] lg:min-h-[420px]"
          : "lg:h-[calc(100dvh-5rem)]",
      )}
    >
      <div className="border-b border-line pb-3">
        <div className="flex items-start justify-between gap-2">
          <h2 className="font-mono text-xs font-semibold uppercase tracking-widest">
            <span className="text-accent">ASK</span>
            <span className="text-fg"> — Assistant</span>
            {contextLabel && (
              <span className="font-normal normal-case tracking-normal text-fg-muted">
                {" "}· Context: {contextLabel}
              </span>
            )}
          </h2>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close assistant"
              className="p-1.5 text-fg-muted hover:text-fg"
            >
              <X className="size-5" aria-hidden />
            </button>
          )}
        </div>
        <AudienceLead surface="assistant" className="mt-2" headingClassName="sr-only" />
        <p className="mt-1 text-xs leading-relaxed text-fg-faint">
          Ask follow-up questions — the investigation stays in context.
        </p>
        <p className="mt-1 text-xs leading-relaxed text-fg-faint">
          Answering about investigation{" "}
          <span className="font-mono text-fg-muted">
            {shortAddress(investigationId, 8, 6)}
          </span>
          {contextLabel ? ` — ${contextLabel}` : ""}. The answers
          below are about that investigation&apos;s stored report,
          not about any other token.
        </p>
        <p className="mt-1 text-xs leading-relaxed text-fg-faint">
          Answers quote the stored report. Market figures are
          CoinGecko data
          {reportGeneratedAt
            ? ` as of ${formatGeneratedAt(reportGeneratedAt)}`
            : " from when this investigation ran"}
          {" — "}not live. Liquidity figures are verified on-chain
          evidence.
        </p>
        {fallbackReason !== null && (
          <p className="mt-2 border-l-2 border-line-strong pl-3 text-xs leading-relaxed text-fg-muted">
            {fallbackReason === "provider_failed"
              ? "The language model is unavailable — answers are quoted from the stored report, not generated."
              : fallbackReason === "guided_question"
                ? "Guided answer — a plain-language summary written from the stored report, the same whether the language model is available or not."
                : fallbackReason === "number_validation"
                  ? "A figure the language model wrote did not match the stored report, so this reply quotes the report directly instead."
                  : "No language model is configured — answers are quoted from the stored report, not generated."}
          </p>
        )}
        {sessionReset && (
          <p className="mt-2 border-l-2 border-line-strong pl-3 text-xs leading-relaxed text-fg-muted">
            Previous conversation context was reset — starting a fresh
            conversation. Earlier context was not carried over.
          </p>
        )}
      </div>

      <div
        className="min-h-0 min-w-0 flex-1 space-y-4 overflow-x-hidden overflow-y-auto py-4 pr-1"
        aria-live="polite"
      >
        {transcriptTruncated && messages.length > 0 && (
          <p className="text-xs leading-relaxed text-fg-faint">
            Earlier turns in this conversation were dropped — only the
            last 10 turns are kept.
          </p>
        )}
        {showIntroBlock && intro && (
          /* Beginner readability (slice 2): the proactive intro —
             the top 3 things about THIS token, in plain English,
             with the guided questions directly beneath it as
             tappable rows. It is the first thing in the panel, not
             a chat reply: a view derived from the report, never
             stored as a server turn, so it re-derives identically
             on reload and renders above any stored transcript
             (the seeded report's transcript is non-empty, so an
             empty-only intro would never show there). It renders
             whenever a completed report exists and the caller
             wants it (showIntro); running/failed investigations
             have no report and keep the empty state below. */
          <div className="space-y-3 border-b border-line pb-4">
            <p className="text-xs font-semibold uppercase tracking-widest text-fg">
              {intro.heading}
            </p>
            <ol className="list-decimal space-y-2 pl-5 text-sm leading-relaxed text-fg">
              {intro.lines.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ol>
            {guidedList}
          </div>
        )}
        {!showIntroBlock && guidedList !== null && (
          /* F1 (c): the intro is hidden beside the report page
             (its summary already renders there), but the guided
             questions stay — same list, same answers, first thing
             in the panel. */
          <div className="space-y-3 border-b border-line pb-4">
            {guidedList}
          </div>
        )}
        {messages.length === 0 && !sending && !intro && (
          <div className="space-y-2 text-sm text-fg-muted">
            {serverTranscriptEmpty && (
              <p className="text-xs leading-relaxed text-fg-faint">
                No stored conversation for this investigation yet —
                earlier turns were not saved.
              </p>
            )}
            <p>Try asking:</p>
            <ul className="divide-y divide-line border-y border-line">
              {[
                "What's happening with this token?",
                "Is the volume suspicious?",
                "Show me the evidence.",
              ].map((q) => (
                <li key={q}>
                  <button
                    type="button"
                    onClick={() => void send(q)}
                    disabled={askDisabled}
                    className="flex min-h-11 w-full touch-manipulation items-center gap-2 py-2 text-left text-sm text-fg select-none disabled:opacity-50"
                  >
                    <span aria-hidden className="text-fg-faint">›</span>
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {messages.map((m) => (
          <div
            key={m.id}
            className="min-w-0 border-t border-line pt-3 first:border-t-0 first:pt-0"
          >
            <p className="flex flex-wrap items-baseline gap-x-2 text-xs text-fg-faint">
              <span className="text-sm font-semibold tracking-tight text-fg">
                {m.role === "user" ? "You" : "Tailproof"}
              </span>
              {m.fallback && (
                <span className="font-mono uppercase tracking-widest">
                  Deterministic quote
                </span>
              )}
              {m.fallback && m.fallbackReason === "provider_failed" && (
                <span className="font-mono">— model unavailable</span>
              )}
              {m.fallback && m.fallbackReason === "not_configured" && (
                <span className="font-mono">— no model configured</span>
              )}
              {m.fallback && m.fallbackReason === "guided_question" && (
                <span className="font-mono">
                  Guided answer — written from the stored report
                </span>
              )}
              {m.fallback && m.fallbackReason === "number_validation" && (
                <span className="font-mono">
                  Figure check failed — quoted from the stored report
                </span>
              )}
              <span className="ml-auto tabular-nums">
                {formatTime(m.ts)}
              </span>
            </p>
            <div className="mt-1.5 min-w-0 text-sm leading-relaxed break-words text-fg">
              {m.role === "assistant" ? (
                <AssistantReply text={m.content} onCite={citeHandler} />
              ) : (
                <p className="whitespace-pre-wrap break-words">{m.content}</p>
              )}
            </div>
            {m.toolCalls && m.toolCalls.length > 0 && (
              <p className="mt-2 text-xs leading-relaxed text-fg-muted">
                Tools —{" "}
                {m.toolCalls.map((t) => toolLabel(t)).join(" · ")}
              </p>
            )}
            {m.role === "assistant" && <TraceDetails message={m} />}
            {m.evidenceRefs && m.evidenceRefs.length > 0 && (
              <details className="mt-2">
                <summary className="cursor-pointer text-xs text-fg-muted hover:text-fg">
                  Evidence refs ({m.evidenceRefs.length})
                </summary>
                <ul className="mt-1.5 space-y-1 font-mono text-xs break-all text-fg-muted">
                  {m.evidenceRefs.map((r, i) => (
                    <li key={i}>
                      <EvidenceRefLine text={r} />
                    </li>
                  ))}
                </ul>
              </details>
            )}
            <div className="mt-2 flex items-center gap-3">
              <CopyButton text={m.content} label="Copy message" />
              {m.role === "assistant" && m.taskId && (
                <Link
                  href={`/tasks/${m.taskId}`}
                  className="text-xs text-accent underline-offset-4 hover:underline"
                >
                  View task{m.taskState ? ` — ${m.taskState}` : ""}
                </Link>
              )}
              {m.role === "assistant" && (
                <button
                  type="button"
                  onClick={() => retry(m.id)}
                  disabled={sending || !ready || askDisabledReason != null}
                  className="inline-flex items-center gap-1 px-1 py-1 text-xs text-fg-faint hover:text-fg disabled:opacity-50"
                >
                  <RotateCcw className="size-3.5" aria-hidden />
                  Retry
                </button>
              )}
            </div>
          </div>
        ))}
        {sending && (
          <p
            className="flex items-center gap-2 text-sm text-fg-muted"
            aria-label="Assistant is answering"
          >
            <Loader2 className="size-4 animate-spin text-accent" aria-hidden />
            Checking the report…
          </p>
        )}
        {showFollowUps && (
          <div className="space-y-1.5">
            <p className="text-xs text-fg-faint">Follow up:</p>
            <ul className="divide-y divide-line border-y border-line">
              {/* Beginner readability (slices 1–2): the follow-ups
                  are the guided questions — the chip shows the
                  short label and sends the full question. They
                  come from the parent when provided, otherwise
                  they are derived from the report (see `guided`
                  above); the static FOLLOW_UPS are the fallback
                  only when there is no report. */}
              {(guided.length > 0
                ? guided.map((g) => ({
                    label: g.chip,
                    question: g.question,
                  }))
                : FOLLOW_UPS.map((q) => ({ label: q, question: q }))
              ).map((c) => (
                <li key={c.label}>
                  <button
                    type="button"
                    onClick={() => void send(c.question)}
                    className="flex min-h-11 w-full touch-manipulation items-center gap-2 py-2 text-left text-sm text-fg select-none"
                  >
                    <span aria-hidden className="text-fg-faint">›</span>
                    {c.label}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {error && (
        <p role="alert" className="pt-2 text-sm text-danger">
          {error}
        </p>
      )}

      <form
        className="flex gap-2 border-t border-line pt-3"
        onSubmit={(e) => {
          e.preventDefault();
          void send(input);
        }}
      >
        <Input
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={
            ready
              ? "Ask about this investigation…"
              : "Wait for the investigation to finish…"
          }
          aria-label="Ask the investigation assistant"
          autoComplete="off"
          enterKeyHint="send"
          disabled={askDisabled}
          className="text-base"
        />
        <Button
          type="submit"
          disabled={askDisabled || !input.trim()}
          aria-label="Send question"
          className={cn("font-mono uppercase")}
        >
          {sending ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            "ASK"
          )}
        </Button>
      </form>
      {askDisabledReason != null && (
        <p className="pt-2 text-xs leading-relaxed text-fg-muted">
          {askDisabledReason}
        </p>
      )}
    </div>
  );
}
