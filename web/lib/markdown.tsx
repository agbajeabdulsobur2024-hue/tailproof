"use client";

import { useState, type ReactNode } from "react";
import { Check, Copy } from "lucide-react";
import { truncateHash } from "@/lib/format";

/**
 * Minimal Markdown renderer for assistant replies — hand-rolled, zero
 * new dependencies. Supports fenced code blocks, headings, bullet /
 * numbered lists, paragraphs, and inline **bold**, *italic*, `code`,
 * and [text](https://…) links.
 *
 * Safety: every text node is rendered as React text (never injected
 * as HTML), and links are only rendered for http(s) URLs — anything
 * else falls back to plain text. Assistant replies come from the
 * backend, but the renderer treats them as untrusted all the same.
 */

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  // code | bold | italic | link — in that order so formatting inside
  // code spans is never interpreted.
  const re =
    /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\n]+\*)|(\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\))/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last)
      nodes.push(
        ...renderTextWithHashes(text.slice(last, m.index), `${keyPrefix}-t${k}`),
      );
    const key = `${keyPrefix}-${k++}`;
    if (m[1]) {
      nodes.push(
        <code
          key={key}
          className="rounded bg-surface-3 px-1 py-0.5 font-mono text-[0.85em] text-fg"
        >
          {m[1].slice(1, -1)}
        </code>,
      );
    } else if (m[2]) {
      nodes.push(
        <strong key={key} className="font-semibold text-fg">
          {m[2].slice(2, -2)}
        </strong>,
      );
    } else if (m[3]) {
      nodes.push(<em key={key}>{m[3].slice(1, -1)}</em>);
    } else if (m[4]) {
      nodes.push(
        <a
          key={key}
          href={m[6]}
          target="_blank"
          rel="noreferrer"
          className="text-accent underline-offset-4 hover:underline"
        >
          {m[5]}
        </a>,
      );
    }
    last = m.index + m[0].length;
  }
  if (last < text.length)
    nodes.push(...renderTextWithHashes(text.slice(last), `${keyPrefix}-t${k}`));
  return nodes;
}

/**
 * One full SHA-256 hash inside assistant text, truncated on display
 * per settled decision D1 (same rule as EvidenceExplorer: 12…8) —
 * the deterministic fallback quote carries the stored evidence
 * files' hashes inline ("<file> sha256 <64-hex>"), and a full
 * 64-char hash in running text is unreadable and overflows narrow
 * panels. The complete hash stays reachable: copy copies the full
 * value, "show full" reveals it inline, and the message-level Copy
 * button still copies the untouched reply. The quote's wording is
 * unchanged — only the hash's display form changes.
 *
 * Only bare 64-hex runs are matched (word boundaries both sides),
 * so a hash inside a longer hex run is never half-truncated, and
 * hashes inside `code` spans and fenced code blocks are left
 * verbatim — code is quoted content, not prose.
 */
const HASH_SPLIT_RE = /(\b[0-9a-fA-F]{64}\b)/;
const HASH_ONLY_RE = /^[0-9a-fA-F]{64}$/;

function HashToken({ hash }: { hash: string }) {
  const [showFull, setShowFull] = useState(false);
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(hash);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard unavailable; the full hash is still reachable
      // via "show full".
    }
  }

  return (
    <span className="inline-flex flex-wrap items-center gap-x-1 font-mono text-[0.85em] break-all">
      <span title={showFull ? undefined : hash}>
        {showFull ? hash : truncateHash(hash)}
      </span>
      <button
        type="button"
        onClick={() => void copy()}
        aria-label="Copy full SHA-256 hash"
        title="Copy full hash"
        className="inline-flex items-center p-0.5 text-fg-faint hover:text-fg"
      >
        {copied ? (
          <Check className="size-3.5 text-accent" aria-hidden />
        ) : (
          <Copy className="size-3.5" aria-hidden />
        )}
        <span className="sr-only">{copied ? "Copied" : "Copy"}</span>
      </button>
      <button
        type="button"
        onClick={() => setShowFull((v) => !v)}
        aria-expanded={showFull}
        className="px-0.5 font-mono text-[0.85em] text-fg-faint underline-offset-4 hover:text-fg hover:underline"
      >
        {showFull ? "hide full" : "show full"}
      </button>
    </span>
  );
}

/** Split plain prose on bare 64-hex hashes, rendering each as a
 *  HashToken; non-hash segments pass through as text. */
function renderTextWithHashes(text: string, keyPrefix: string): ReactNode[] {
  return text.split(HASH_SPLIT_RE).map((part, i) => {
    if (HASH_ONLY_RE.test(part)) {
      return <HashToken key={`${keyPrefix}-h${i}`} hash={part} />;
    }
    return part;
  });
}

interface Block {
  type: "p" | "ul" | "ol" | "code" | "h";
  lines: string[];
  level?: number;
}

function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        code.push(lines[i]);
        i++;
      }
      i++; // closing fence
      blocks.push({ type: "code", lines: code });
      continue;
    }
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      blocks.push({
        type: "h",
        level: heading[1].length,
        lines: [heading[2]],
      });
      i++;
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
        i++;
      }
      blocks.push({ type: "ul", lines: items });
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+[.)]\s+/, ""));
        i++;
      }
      blocks.push({ type: "ol", lines: items });
      continue;
    }
    if (line.trim() === "") {
      i++;
      continue;
    }
    const para: string[] = [line];
    i++;
    while (
      i < lines.length &&
      lines[i].trim() !== "" &&
      !lines[i].trim().startsWith("```") &&
      !/^(#{1,3})\s+/.test(lines[i]) &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+[.)]\s+/.test(lines[i])
    ) {
      para.push(lines[i]);
      i++;
    }
    blocks.push({ type: "p", lines: para });
  }
  return blocks;
}

/** Render assistant Markdown as React nodes (no HTML injection). */
export function Markdown({ text }: { text: string }) {
  const blocks = parseBlocks(text);
  return (
    // break-words: assistant replies carry long unbroken tokens
    // (transaction signatures, sha256 hashes). Without it the
    // longest token sets the panel's min-content width and the
    // panel overflows the viewport (live defect, 3 Dec 2026:
    // 1919px, panel 2435px wide). min-w-0 lets the renderer
    // shrink inside the flex column.
    <div className="min-w-0 space-y-2.5 break-words text-sm leading-relaxed text-fg">
      {blocks.map((b, bi) => {
        if (b.type === "code") {
          return (
            <pre
              key={bi}
              className="overflow-x-auto rounded-md border border-line bg-surface-2 p-2.5 font-mono text-xs leading-relaxed text-fg-muted"
            >
              {b.lines.join("\n")}
            </pre>
          );
        }
        if (b.type === "h") {
          const Tag = `h${(b.level ?? 3) + 1}` as "h2" | "h3" | "h4";
          return (
            <Tag
              key={bi}
              className="pt-1 text-sm font-semibold tracking-tight text-fg"
            >
              {renderInline(b.lines[0], `h${bi}`)}
            </Tag>
          );
        }
        if (b.type === "ul") {
          return (
            <ul key={bi} className="list-disc space-y-1 pl-5">
              {b.lines.map((line, li) => (
                <li key={li}>{renderInline(line, `ul${bi}-${li}`)}</li>
              ))}
            </ul>
          );
        }
        if (b.type === "ol") {
          return (
            <ol key={bi} className="list-decimal space-y-1 pl-5">
              {b.lines.map((line, li) => (
                <li key={li}>{renderInline(line, `ol${bi}-${li}`)}</li>
              ))}
            </ol>
          );
        }
        return (
          <p key={bi}>
            {b.lines.map((line, li) => (
              <span key={li}>
                {li > 0 && <br />}
                {renderInline(line, `p${bi}-${li}`)}
              </span>
            ))}
          </p>
        );
      })}
    </div>
  );
}
