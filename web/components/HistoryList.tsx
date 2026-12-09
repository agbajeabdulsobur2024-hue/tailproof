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

/**
 * Verdict badge. Only a completed investigation has a verdict to
 * show — running/failed rows carry their status pill only.
 * Insufficient evidence is a partial finding (tone "partial", the
 * same mapping ReportView uses for PARTIAL); "checks run" draws no
 * risk conclusion, so it stays neutral rather than claiming an
 * exact or verified result.
 */
function verdictPill(inv: InvestigationSummary) {
  if (inv.status !== "completed") return null;
  if (!inv.verdict)
    return <ClassificationPill label="No verdict" tone="neutral" />;
  if (inv.verdict === INSUFFICIENT_EVIDENCE)
    return (
      <ClassificationPill label="Insufficient evidence" tone="partial" />
    );
  // Full verdict wording on desktop; the short form on phones, where
  // the row is already tall and the full verdict appears in the
  // reason line below (R-13, same as RecentInvestigations).
  return (
    <>
      <ClassificationPill
        label="Checks run"
        tone="neutral"
        className="sm:hidden"
      />
      <ClassificationPill
        label="Checks run — no risk conclusion"
        tone="neutral"
        className="hidden sm:inline-flex"
      />
    </>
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
 * Spec §6.3 (Investigations): the row is a filterable index with
 * tabular-data columns for Liquidity, Volume, Pools Measured,
 * Timestamp, and ClassificationPill status badges. The list
 * endpoint's InvestigationSummary carries NO liquidity, volume, or
 * pools-measured fields (only mint, status, verdict, duration,
 * timestamp), so those three columns render honestly as "Unknown"
 * — no figure is invented, and a missing figure is never presented
 * as a number. Duration and Timestamp render the fields that do
 * exist; a null duration or timestamp likewise reads "Unknown".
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
            {filtered.length === 1 ? "" : "s"} (newest first)
            {items.length >= 100
              ? " — the list endpoint returns at most 100"
              : ""}
            . Historical findings — not current market conditions.
            Liquidity, volume and pools measured are not returned by
            the list endpoint, so those columns read Unknown — no
            figure is invented.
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
                  className="group flex min-w-0 flex-1 flex-col gap-2 py-3 transition-colors hover:bg-surface-2/50 sm:px-2"
                >
                  <span className="flex min-w-0 flex-wrap items-center gap-2">
                    <span className="tabular-data min-w-0 break-all font-mono text-sm group-hover:underline group-hover:underline-offset-4">
                      {shortAddress(inv.mint, 8, 8)}
                    </span>
                    {statusPill(inv)}
                    {verdictPill(inv)}
                    <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-xs text-fg-muted">
                      {inv.status === "running" ? "Continue" : "Open"}
                      <ArrowRight className="size-3.5" aria-hidden />
                    </span>
                  </span>
                  <span className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-5">
                    <MetricCell
                      label="Liquidity"
                      value="Unknown"
                      title="Not returned by the list endpoint"
                    />
                    <MetricCell
                      label="Volume"
                      value="Unknown"
                      title="Not returned by the list endpoint"
                    />
                    <MetricCell
                      label="Pools measured"
                      value="Unknown"
                      title="Not returned by the list endpoint"
                    />
                    <MetricCell
                      label="Duration"
                      value={
                        inv.duration_s !== null && inv.duration_s !== undefined
                          ? `${inv.duration_s}s`
                          : "Unknown"
                      }
                    />
                    <MetricCell
                      label="Timestamp"
                      value={formatGeneratedAt(inv.created_at)}
                      title={formatGeneratedAt(inv.created_at)}
                      noTruncate
                    />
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
              variant="surface"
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
