"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import {
  Button,
  ClassificationPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import type { InvestigationSummary } from "@/lib/types";
import { INSUFFICIENT_EVIDENCE } from "@/lib/types";
import { formatGeneratedAt, shortAddress } from "@/lib/format";

const PAGE_SIZE = 20;

/**
 * Status badge (spec §6.3: ClassificationPill status badges).
 * Tone mapping matches the assistant rail (app/assistant/page.tsx):
 * completed → exact, running → accent, failed → alert.
 */
function statusPill(inv: InvestigationSummary) {
  if (inv.status === "running")
    return <ClassificationPill label="Running" tone="accent" />;
  if (inv.status === "failed")
    return <ClassificationPill label="Failed" tone="alert" />;
  return <ClassificationPill label="Completed" tone="exact" />;
}

/** Plain conclusion shown on each row. No safe or scam call. */
function conclusionLabel(inv: InvestigationSummary): string {
  if (inv.status === "running") return "Still checking";
  if (inv.status === "failed") return "Check did not finish";
  if (!inv.verdict) return "No conclusion recorded";
  if (inv.verdict === INSUFFICIENT_EVIDENCE)
    return "Not enough evidence to judge";
  return "Checks finished — no risk call";
}

function conclusionPill(inv: InvestigationSummary) {
  if (inv.status !== "completed") return null;
  return (
    <ClassificationPill
      label={conclusionLabel(inv)}
      tone={inv.verdict === INSUFFICIENT_EVIDENCE ? "partial" : "neutral"}
    />
  );
}

/**
 * One tabular-data column of the investigation index grid
 * (spec §6.3). Label is the spec's EyebrowLabel; value is
 * tabular-data so figures align down the column.
 */
function MetricCell({
  label,
  value,
  title,
  noTruncate,
}: {
  label: string;
  value: string;
  title?: string;
  // Timestamp only: the formatted value ("8 Dec 2026, 20:26 UTC")
  // needs ~172 px at 14 px but its sm:grid-cols-5 column is ~132 px,
  // so truncate cut the time off ("8 Dec 2026, 20:…") with no title
  // to recover it on hover. Without truncate it wraps to two lines
  // and the full time is visible; the other values are short enough
  // that they never wrap in practice.
  noTruncate?: boolean;
}) {
  return (
    <span className="min-w-0">
      <EyebrowLabel>{label}</EyebrowLabel>
      <span
        className={
          noTruncate
            ? "tabular-data mt-1 block text-sm text-ink"
            : "tabular-data mt-1 block truncate text-sm text-ink"
        }
        title={title}
      >
        {value}
      </span>
    </span>
  );
}

/**
 * History list: search + incremental loading, newest first.
 * Repeated checks of the same token are grouped under the latest
 * check so hourly re-runs do not read as a test log; earlier checks
 * stay one tap away and remain selectable for comparison. While
 * searching, rows show flat so every match is visible.
 *
 * The list carries token, status, conclusion, duration and date.
 * Liquidity, volume and pools measured live in the full report;
 * this list says so plainly instead of printing Unknown columns.
 * Unknown here would mean not shown, never zero.
 */
export function HistoryList({ items }: { items: InvestigationSummary[] }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [visible, setVisible] = useState(PAGE_SIZE);
  // Compare-slot picker (Screen D entry from history): two COMPLETED
  // investigations, picked here and compared at /compare?a=&b=.
  // Selection is by investigation id, so it survives search and
  // "Show more" paging. Only completed rows are selectable — a
  // running or failed investigation cannot be a comparison slot
  // (API_CONTRACT §4: 400), so those checkboxes stay disabled
  // instead of failing at /compare.
  const [selected, setSelected] = useState<string[]>([]);
  const selectedItems = selected
    .map((id) => items.find((inv) => inv.investigation_id === id))
    .filter((inv): inv is InvestigationSummary => inv !== undefined);
  function toggleSelect(id: string) {
    setSelected((prev) =>
      prev.includes(id)
        ? prev.filter((s) => s !== id)
        : prev.length >= 2
          ? prev
          : [...prev, id],
    );
  }
  function compareSelected() {
    if (selected.length !== 2) return;
    const params = new URLSearchParams({ a: selected[0], b: selected[1] });
    router.push(`/compare?${params.toString()}`);
  }
  const q = query.trim().toLowerCase();
  const filtered =
    q === ""
      ? items
      : items.filter((inv) =>
          [inv.mint, inv.verdict ?? "", conclusionLabel(inv), inv.verdict_reason ?? "", inv.status]
            .join(" ")
            .toLowerCase()
            .includes(q),
        );
  const groups: InvestigationSummary[][] = [];
  const groupIndex = new Map<string, number>();
  for (const inv of filtered) {
    const at = groupIndex.get(inv.mint);
    if (at === undefined) {
      groupIndex.set(inv.mint, groups.length);
      groups.push([inv]);
    } else {
      groups[at].push(inv);
    }
  }
  const shownGroups = q === "" ? groups.slice(0, visible) : groups;
  const shown = q === "" ? shownGroups.flat() : filtered.slice(0, visible);

  const renderRow = (inv: InvestigationSummary) => {
    const isSelected = selected.includes(inv.investigation_id);
    const selectable = inv.status === "completed";
    return (
      <li key={inv.investigation_id} className="flex items-start gap-2">
        <button
          type="button"
          aria-pressed={isSelected}
          aria-label={
            selectable
              ? `Select ${shortAddress(inv.mint, 8, 8)} for comparison`
              : `Cannot compare ${shortAddress(inv.mint, 8, 8)} — only completed investigations can be compared`
          }
          title={
            selectable
              ? "Select for comparison"
              : "Only completed investigations can be compared"
          }
          disabled={!selectable}
          onClick={() => toggleSelect(inv.investigation_id)}
          className="mt-3.5 flex size-5 shrink-0 touch-manipulation items-center justify-center border border-line-strong text-transparent transition-colors hover:border-accent disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:border-line-strong aria-pressed:border-accent aria-pressed:bg-accent/15 aria-pressed:text-accent"
        >
          <Check className="size-3.5" aria-hidden />
        </button>
        <Link
          href={`/investigations/${inv.investigation_id}`}
          className="group flex min-w-0 flex-1 flex-col gap-2 py-3 transition-colors hover:bg-surface-2/50 sm:px-2"
        >
          <span className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="tabular-data min-w-0 break-all font-mono text-sm group-hover:underline group-hover:underline-offset-4">
              {shortAddress(inv.mint, 8, 8)}
            </span>
            {statusPill(inv)}
            {conclusionPill(inv)}
            <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-xs text-fg-muted">
              {inv.status === "running" ? "Continue" : "Open report"}
              <ArrowRight className="size-3.5" aria-hidden />
            </span>
          </span>
          <span className="text-sm text-fg-muted">
            {conclusionLabel(inv)}
            {inv.verdict_reason ? ` — ${inv.verdict_reason}` : ""}
          </span>
          <span className="grid grid-cols-2 gap-x-4 gap-y-3">
            <MetricCell
              label="Checked"
              value={formatGeneratedAt(inv.created_at)}
              title={formatGeneratedAt(inv.created_at)}
              noTruncate
            />
            <MetricCell
              label="Took"
              value={
                inv.duration_s !== null && inv.duration_s !== undefined
                  ? `${inv.duration_s}s`
                  : "Not recorded"
              }
            />
          </span>
        </Link>
      </li>
    );
  };

  return (
    <div>
      <div className="relative mb-4 max-w-xl">
        <Search
          className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-faint"
          aria-hidden
        />
        <Input
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setVisible(PAGE_SIZE);
          }}
          placeholder="Search by token address, conclusion, or status…"
          aria-label="Search investigations"
          autoComplete="off"
          className="pl-9"
        />
      </div>

      {filtered.length === 0 ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          {q === ""
            ? "No investigations yet."
            : `No investigation matches “${query.trim()}”. The search covers token addresses, conclusions and statuses — nothing was hidden, only filtered.`}
        </p>
      ) : (
        <>
          {/* Compare-slot picker bar. Always visible while rows exist
              so the picker is discoverable without selecting first;
              the Compare button enables only once two completed
              investigations are picked. */}
          <SurfaceCard aria-label="Compare investigations" className="mb-4">
            <EyebrowLabel>Compare two investigations</EyebrowLabel>
            <p className="mt-1 text-sm leading-relaxed text-fg-muted">
              Tick the box on two completed rows, then compare them
              side by side.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
              <span className="tabular-data text-xs text-fg-faint">
                {selected.length} of 2 selected
                {selectedItems.length > 0
                  ? ` — ${selectedItems.map((inv) => shortAddress(inv.mint, 6, 4)).join(", ")}`
                  : ""}
              </span>
              <span className="ml-auto flex items-center gap-2">
                {selected.length > 0 && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setSelected([])}
                  >
                    Clear
                  </Button>
                )}
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  disabled={selected.length !== 2}
                  onClick={compareSelected}
                >
                  Compare selected
                </Button>
              </span>
            </div>
          </SurfaceCard>
          <p className="mb-2 text-xs text-fg-faint">
            Showing {shown.length} of {filtered.length} investigation
            {filtered.length === 1 ? "" : "s"} across {groups.length} token
            {groups.length === 1 ? "" : "s"} (newest first)
            {items.length >= 100 ? ", latest 100 shown" : ""}. Repeated
            checks of one token are grouped under its latest check.
            Historical findings — not current market conditions.
            Liquidity, volume and pools measured are in each full
            report, not this list.
          </p>
          <ul className="divide-y divide-line border-y border-line">
            {q !== ""
              ? shown.map(renderRow)
              : shownGroups.map((group) => (
                  <li key={group[0].mint} className="list-none">
                    <ul>{renderRow(group[0])}</ul>
                    {group.length > 1 && (
                      <details className="pb-3 pl-7">
                        <summary className="cursor-pointer text-xs text-fg-muted">
                          {group.length - 1} earlier check
                          {group.length - 1 === 1 ? "" : "s"} of this token
                        </summary>
                        <ul className="mt-1 divide-y divide-line">
                          {group.slice(1).map(renderRow)}
                        </ul>
                      </details>
                    )}
                  </li>
                ))}
          </ul>
          {(q === "" ? visible < groups.length : visible < filtered.length) && (
            <Button
              type="button"
              variant="surface"
              className="mt-4"
              onClick={() => setVisible((v) => v + PAGE_SIZE)}
            >
              Show more (
              {(q === "" ? groups.length : filtered.length) - visible}{" "}
              remaining)
            </Button>
          )}
        </>
      )}
    </div>
  );
}
