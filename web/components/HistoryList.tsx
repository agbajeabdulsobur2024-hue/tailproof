"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, Search } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import type { InvestigationSummary } from "@/lib/types";
import { INSUFFICIENT_EVIDENCE } from "@/lib/types";
import { formatGeneratedAt, shortAddress } from "@/lib/format";

const PAGE_SIZE = 20;

function verdictBadge(inv: InvestigationSummary) {
  if (inv.status === "running")
    return <Badge variant="info">Running</Badge>;
  if (inv.status === "failed") return <Badge variant="danger">Failed</Badge>;
  if (!inv.verdict) return <Badge variant="muted">No verdict</Badge>;
  if (inv.verdict === INSUFFICIENT_EVIDENCE)
    return <Badge variant="warn">Insufficient evidence</Badge>;
  // Full verdict wording on desktop; the short form on phones, where
  // the row is already 4 lines tall and the full verdict appears in
  // the reason line below (R-13, same as RecentInvestigations).
  return (
    <Badge variant="accent">
      <span className="sm:hidden">Checks run</span>
      <span className="hidden sm:inline">
        Checks run — no risk conclusion
      </span>
    </Badge>
  );
}

/**
 * History list (Screen E, UI brief §6): search + incremental
 * loading over the investigations the list endpoint returns
 * (max 100, newest first). Search is client-side over mint, verdict
 * and verdict reason — the backend offers no search parameter, so
 * none is pretended. A row reopens the investigation; the assistant
 * transcript for it is restored from this browser only.
 *
 * Row shape follows the home monitor (RecentInvestigations): same
 * verdict badges, same mint shortening, same duration. One
 * deliberate difference: the verdict reason stays visible at all
 * sizes here — this page is the findings index, and search matches
 * on reason text, so hiding the matched text on desktop would hide
 * why a row matched.
 *
 * Compare picker: each completed row carries a checkbox (outside
 * the row link, so picking never navigates). Two picked rows enable
 * "Compare selected", which goes to /compare?a=<id>&b=<id>.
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
          [inv.mint, inv.verdict ?? "", inv.verdict_reason ?? "", inv.status]
            .join(" ")
            .toLowerCase()
            .includes(q),
        );
  const shown = filtered.slice(0, visible);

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
          placeholder="Search by mint, verdict, or status…"
          aria-label="Search investigations"
          autoComplete="off"
          className="pl-9"
        />
      </div>

      {filtered.length === 0 ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          {q === ""
            ? "No investigations yet."
            : `No investigation matches “${query.trim()}”. The search covers mints, verdicts and statuses — nothing was hidden, only filtered.`}
        </p>
      ) : (
        <>
          {/* Compare-slot picker bar. Always visible while rows exist
              so the picker is discoverable without selecting first;
              the Compare button enables only once two completed
              investigations are picked. */}
          <div
            aria-label="Compare investigations"
            className="mb-4 border border-line bg-surface p-4"
          >
            <p className="text-sm font-medium text-fg">
              Compare two investigations
            </p>
            <p className="mt-0.5 text-sm leading-relaxed text-fg-muted">
              Tick the box on two completed rows, then compare them
              side by side.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
              <span className="text-xs text-fg-faint tabular-nums">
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
                  size="sm"
                  disabled={selected.length !== 2}
                  onClick={compareSelected}
                >
                  Compare selected
                </Button>
              </span>
            </div>
          </div>
          <p className="mb-2 text-xs text-fg-faint">
            Showing {shown.length} of {filtered.length} investigation
            {filtered.length === 1 ? "" : "s"} (newest first)
            {items.length >= 100
              ? " — the list endpoint returns at most 100"
              : ""}
            . Historical findings — not current market conditions.
          </p>
          <ul className="divide-y divide-line border-y border-line">
            {shown.map((inv) => {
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
                  className="group flex min-w-0 flex-1 flex-col gap-1 py-3 transition-colors hover:bg-surface-2/50 sm:flex-row sm:items-center sm:gap-4 sm:px-2"
                >
                  <span className="flex min-w-0 shrink-0 flex-wrap items-center gap-2">
                    <span className="min-w-0 break-all font-mono text-sm group-hover:underline group-hover:underline-offset-4">
                      {shortAddress(inv.mint, 8, 8)}
                    </span>
                    {verdictBadge(inv)}
                  </span>
                  <span className="flex shrink-0 items-center gap-3 text-xs text-fg-faint sm:ml-auto">
                    <span className="tabular-nums whitespace-nowrap">
                      {formatGeneratedAt(inv.created_at)}
                    </span>
                    {inv.duration_s !== null && inv.duration_s !== undefined && (
                      <span className="tabular-nums">{inv.duration_s}s</span>
                    )}
                    <span className="inline-flex items-center gap-1 text-fg-muted">
                      {inv.status === "running" ? "Continue" : "Open"}
                      <ArrowRight className="size-3.5" aria-hidden />
                    </span>
                  </span>
                  {inv.verdict_reason && (
                    <span className="line-clamp-1 min-w-0 text-sm text-fg-muted">
                      {inv.verdict_reason}
                    </span>
                  )}
                </Link>
              </li>
              );
            })}
          </ul>
          {visible < filtered.length && (
            <Button
              type="button"
              variant="outline"
              className="mt-4"
              onClick={() => setVisible((v) => v + PAGE_SIZE)}
            >
              Show more ({filtered.length - visible} remaining)
            </Button>
          )}
        </>
      )}
    </div>
  );
}
