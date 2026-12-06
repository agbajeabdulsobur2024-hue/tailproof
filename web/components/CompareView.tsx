"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ComparabilityBadge } from "@/components/ComparabilityBadge";
import { CopyButton } from "@/components/CopyButton";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  createComparison,
  fetchComparison,
  fetchInvestigation,
  isStoreUnavailableError,
  listComparisons,
} from "@/lib/api";
import { setCurrentInvestigationId } from "@/lib/persistence";
import {
  formatBoundaryLiquidity,
  formatUsd,
  formatUtcShort,
  shortAddress,
} from "@/lib/format";
import type {
  Comparison,
  ComparisonFieldRow,
  Investigation,
} from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * Screen D — /compare (Phase E, compare-design §6).
 *
 * Two completed investigation reports side by side over a shared
 * field list. Each field row shows value A, value B, and a
 * comparability badge with the reason one tap away. The deterministic
 * difference summary sits above the table; comparability warnings
 * are in the primary view, not a footnote. Every row also carries
 * its provenance visibly (founder decision, CoinGecko centrality,
 * 4 Dec 2026): market rows are CoinGecko data from each stored
 * check with its check time — never presented as live — while
 * liquidity rows are on-chain evidence from the same stored
 * reports; the two are never blurred into one undifferentiated
 * figure.
 *
 * No ranking, no score, no "winner", no safety tick, no "better
 * token" badge: the most the view renders is the backend's
 * deterministic difference summary. Risk observations are not
 * comparable (no validated risk findings exist) and Signal A is
 * frozen — neither appears as a compared field.
 *
 * States: loading (slots resolving), partial (one slot stale or
 * incomplete — shown, labelled), error (a slot is not a completed
 * investigation — plain-language message, no empty table), and
 * comparison-unavailable (the comparison service itself cannot be
 * reached — a labelled state, never a crash and never a fabricated
 * comparison). A stored comparison for the same pair is reused
 * (M-03): the view checks the stored list first and only POSTs a
 * new record when no record for this pair exists, so re-opening
 * the same deep link does not write a duplicate record per visit.
 * Mobile: stacked field cards, one field per card. No page-level
 * horizontal overflow (the same grid markup becomes a single
 * column below lg).
 */

/**
 * The contract's fixed 8 field rows (API_CONTRACT §4), in contract
 * order — verified against the emitter, Tier 1
 * `backend/comparison.py::_FIELD_ORDER` (4 Dec 2026, D5): the
 * backend emits exactly these 8, in this order; `data.completeness`
 * / `data.coverage` are never emitted and have no label here.
 * Labels are the task's plain-language names for them: identity,
 * pool structure, market activity, volume, data completeness,
 * liquidity evidence (classification + boundary liquidity are two
 * rows of the same evidence), risk observations. Anything outside
 * the 8 falls back to a title-cased field path — never invented,
 * never hidden.
 */
const FIELD_LABELS: Record<string, string> = {
  "identity.confidence": "Identity",
  "pools.discovered_count": "Pool structure",
  "market.trade_count": "Market activity",
  "market.volume_24h_usd": "Volume",
  "market.completeness": "Data completeness",
  "liquidity.measurement_classification": "Liquidity evidence",
  "liquidity.value_usd": "Boundary liquidity",
  "risk.observations": "Risk observations",
};

function fieldLabel(field: string): string {
  if (FIELD_LABELS[field]) return FIELD_LABELS[field];
  return field
    .split(/[._]/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

/**
 * Provenance per field (founder decision, CoinGecko centrality,
 * 4 Dec 2026): market observations and on-chain evidence must never
 * be presented as the same kind of measurement. The backend emits
 * no per-row source, so the source is fixed by the field — it is
 * the engine's own sourcing, not a per-row claim:
 * - CoinGecko: identity resolution, pool discovery, market activity
 *   and volume (CoinGecko trades/range; pool counts are "pools
 *   found" — comparison.py). Stored data from the check, never live.
 * - On-chain evidence: boundary liquidity, measured by the
 *   intervening on-chain walk at T and classified EXACT /
 *   APPROXIMATE / UNAVAILABLE.
 * - risk.observations has no source: nothing was validated.
 */
const PROVENANCE: Record<string, { source: string; note: string }> = {
  "identity.confidence": {
    source: "CoinGecko",
    note: "Identity from CoinGecko metadata",
  },
  "pools.discovered_count": {
    source: "CoinGecko",
    note: "Pool discovery — pools found, not pools that exist",
  },
  "market.trade_count": {
    source: "CoinGecko",
    note: "Stored check data, not live",
  },
  "market.volume_24h_usd": {
    source: "CoinGecko",
    note: "Stored check data, not live",
  },
  "market.completeness": {
    source: "CoinGecko",
    note: "Stored check data, not live",
  },
  "liquidity.measurement_classification": {
    source: "On-chain evidence",
    note: "Boundary walk in the stored report",
  },
  "liquidity.value_usd": {
    source: "On-chain evidence",
    note: "Boundary walk in the stored report",
  },
  "risk.observations": {
    source: "No measurement",
    note: "Nothing validated",
  },
};

function provenanceFor(field: string): { source: string; note: string } {
  return (
    PROVENANCE[field] ?? { source: "Unknown source", note: "Stored report" }
  );
}

function formatValue(value: string | number | null): string {
  if (value === null || value === undefined || value === "") return "Unknown";
  return String(value);
}

/**
 * Classification word under a field value. VERIFIED wears the
 * semantic verified token (founder decision, 4 Dec 2026); every
 * other classification keeps the faint treatment.
 */
function classificationClassName(classification: string | null): string {
  return classification === "VERIFIED"
    ? "mt-0.5 font-mono text-[11px] text-verified"
    : "mt-0.5 font-mono text-[11px] text-fg-faint";
}

/**
 * Risk observations (API_CONTRACT §4) always carry null values —
 * there is nothing to compare. The contract's fixed sentence is
 * rendered instead of a bare "Unknown" so the row states why:
 * no validated risk findings exist for either token.
 *
 * C2 (merge review, 4 Dec 2026): USD fields are formatted, never
 * rendered verbatim — the backend emits raw Decimal strings (e.g.
 * 24h volume 53796.66289089655007565247499). Volume uses
 * formatUsd; boundary liquidity uses formatBoundaryLiquidity so
 * APPROXIMATE (≈) / UNAVAILABLE (withheld) semantics are honoured.
 */
function displayValue(
  row: ComparisonFieldRow,
  side: "a" | "b",
): string {
  const value = side === "a" ? row.value_a : row.value_b;
  if (
    row.field === "risk.observations" &&
    row.value_a === null &&
    row.value_b === null
  ) {
    return "No validated risk findings for either token";
  }
  if (row.field === "market.volume_24h_usd") return formatUsd(value);
  if (row.field === "liquidity.value_usd") {
    const classification =
      side === "a" ? row.classification_a : row.classification_b;
    return formatBoundaryLiquidity(value, classification);
  }
  return formatValue(value);
}

function differenceText(row: ComparisonFieldRow): string | null {
  if (row.comparable !== "yes") return null;
  if (row.difference === "higher") return "A is higher than B";
  if (row.difference === "lower") return "A is lower than B";
  if (row.difference === "equal") return "Equal";
  return null;
}

/**
 * Honest local bars: only the fields that are plain quantities get
 * one, and only when BOTH slots have a real numeric value. The bar
 * is local to this comparison — each side's width is its share of
 * the larger of the two — never a score, never a ranking, and a
 * missing value renders "Unknown" with no bar, never zero.
 */
const BAR_FIELDS = new Set([
  "pools.discovered_count",
  "market.trade_count",
  "market.volume_24h_usd",
  "liquidity.value_usd",
]);

function parseNumeric(value: string | number | null): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : null;
}

/** Small side-by-side bar for one value cell. */
function ValueBar({
  value,
  max,
  label,
}: {
  value: number;
  max: number;
  label: string;
}) {
  const width = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  return (
    <div
      className="mt-2 h-1.5 w-full bg-fg/10"
      role="img"
      aria-label={label}
    >
      <div className="h-full bg-accent" style={{ width: `${width}%` }} />
    </div>
  );
}

/** One field row: a bordered card below lg, a table row at lg+. */
function FieldRow({
  row,
  nameA,
  nameB,
  checkedA,
  checkedB,
}: {
  row: ComparisonFieldRow;
  nameA: string;
  nameB: string;
  /** When each slot's stored report was generated
   *  (report.generated_at_utc — the data-freshness timestamp; the
   *  record's created_at is only a fallback). */
  checkedA: string | null;
  checkedB: string | null;
}) {
  const diff = differenceText(row);
  const provenance = provenanceFor(row.field);
  const numericA = BAR_FIELDS.has(row.field)
    ? parseNumeric(row.value_a)
    : null;
  const numericB = BAR_FIELDS.has(row.field)
    ? parseNumeric(row.value_b)
    : null;
  const showBars =
    numericA !== null && numericB !== null && Math.max(numericA, numericB) > 0;
  const barMax = showBars ? Math.max(numericA, numericB) : 0;
  return (
    <section
      aria-label={fieldLabel(row.field)}
      className="grid grid-cols-1 gap-3 border border-line bg-surface p-4 lg:grid-cols-[minmax(0,180px)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,200px)] lg:items-start lg:gap-4 lg:p-3"
    >
      <div className="min-w-0">
        <h3 className="text-sm font-semibold text-fg">{fieldLabel(row.field)}</h3>
        <p className="mt-1 text-xs text-fg-faint">
          Source: {provenance.source} — {provenance.note}
        </p>
        {diff && (
          <p className="mt-1 text-xs text-fg-muted">{diff}</p>
        )}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-medium text-fg-muted lg:hidden">
          {nameA}
        </p>
        <p
          className={cn(
            "font-mono text-sm break-words tabular-nums",
            (row.value_a === null || row.value_a === "") &&
              row.field !== "risk.observations" &&
              "text-fg-faint",
          )}
        >
          {displayValue(row, "a")}
        </p>
        {showBars && (
          <ValueBar
            value={numericA}
            max={barMax}
            label={`${fieldLabel(row.field)} — ${nameA}: ${displayValue(row, "a")} vs ${nameB}: ${displayValue(row, "b")}`}
          />
        )}
        {row.classification_a && (
          <p className={classificationClassName(row.classification_a)}>
            {row.classification_a}
          </p>
        )}
        {row.field !== "risk.observations" && checkedA && (
          <p className="mt-0.5 text-xs text-fg-faint">
            Checked {formatUtcShort(checkedA)}
          </p>
        )}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-medium text-fg-muted lg:hidden">
          {nameB}
        </p>
        <p
          className={cn(
            "font-mono text-sm break-words tabular-nums",
            (row.value_b === null || row.value_b === "") &&
              row.field !== "risk.observations" &&
              "text-fg-faint",
          )}
        >
          {displayValue(row, "b")}
        </p>
        {showBars && (
          <ValueBar
            value={numericB}
            max={barMax}
            label={`${fieldLabel(row.field)} — ${nameB}: ${displayValue(row, "b")} vs ${nameA}: ${displayValue(row, "a")}`}
          />
        )}
        {row.classification_b && (
          <p className={classificationClassName(row.classification_b)}>
            {row.classification_b}
          </p>
        )}
        {row.field !== "risk.observations" && checkedB && (
          <p className="mt-0.5 text-xs text-fg-faint">
            Checked {formatUtcShort(checkedB)}
          </p>
        )}
      </div>
      <div className="min-w-0">
        <ComparabilityBadge
          comparable={row.comparable}
          reason={row.comparability_reason}
        />
      </div>
    </section>
  );
}

/** Slot header: token identity + a link back to its full report. */
function SlotHeader({
  slot,
  label,
}: {
  slot: "A" | "B";
  label: Investigation | null;
}) {
  const name = label?.report?.identity?.name ?? "Unknown token";
  const symbol = label?.report?.identity?.symbol;
  return (
    <div className="min-w-0 border border-line bg-surface p-4">
      <p className="text-xs font-medium text-fg-muted">
        {slot === "A" ? "First investigation" : "Second investigation"}
      </p>
      <p className="mt-1 truncate text-base font-semibold text-fg">
        {name}
        {symbol ? <span className="text-fg-muted"> / {symbol}</span> : null}
      </p>
      {label && (
        <>
          <p className="mt-0.5 font-mono text-xs text-fg-faint break-all">
            {label.mint}
          </p>
          <p className="mt-0.5 text-xs text-fg-faint">
            Checked{" "}
            {formatUtcShort(
              label.report?.generated_at_utc ?? label.created_at,
            )}
          </p>
          <Link
            href={`/investigations/${label.investigation_id}`}
            className="mt-2 inline-block text-sm text-accent underline-offset-4 hover:underline"
          >
            Open full report
          </Link>
        </>
      )}
    </div>
  );
}

/** Slot picker: the direct /compare route also accepts ids typed in. */
function SlotPicker({
  aId,
  bId,
}: {
  aId: string | null;
  bId: string | null;
}) {
  const router = useRouter();
  const [a, setA] = useState(aId ?? "");
  const [b, setB] = useState(bId ?? "");
  function submit(e: React.FormEvent) {
    e.preventDefault();
    const params = new URLSearchParams();
    if (a.trim()) params.set("a", a.trim());
    if (b.trim()) params.set("b", b.trim());
    router.push(`/compare?${params.toString()}`);
  }
  return (
    <form
      onSubmit={submit}
      className="space-y-3 border border-line bg-surface p-4"
    >
      <p className="text-sm leading-relaxed text-fg-muted">
        A comparison needs two completed investigations. Paste their
        investigation ids — or{" "}
        <Link
          href="/history"
          className="text-accent underline-offset-4 hover:underline"
        >
          pick two from history
        </Link>{" "}
        — or open a report and choose{" "}
        <span className="text-fg">“Compare with another token”</span>.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="text-xs font-medium text-fg-muted">
            First investigation id
          </span>
          <Input
            value={a}
            onChange={(e) => setA(e.target.value)}
            placeholder="Investigation id"
            autoComplete="off"
            className="mt-1 font-mono text-sm"
          />
        </label>
        <label className="block">
          <span className="text-xs font-medium text-fg-muted">
            Second investigation id
          </span>
          <Input
            value={b}
            onChange={(e) => setB(e.target.value)}
            placeholder="Investigation id"
            autoComplete="off"
            className="mt-1 font-mono text-sm"
          />
        </label>
      </div>
      <Button type="submit" disabled={!a.trim() || !b.trim()}>
        Compare
      </Button>
    </form>
  );
}

/**
 * Recent stored comparisons (F4's listComparisons, wired at the FE
 * merge, 4 Dec 2026): shown under the slot picker when no pair is
 * being compared. Rows, not cards — the same language as
 * HistoryList. A row re-opens its stored pair through the
 * /compare?a=&b= deep link. The list endpoint lives on the Tier 1
 * backend; a failed load is an honest one-line note, never a
 * fabricated list and never a page error.
 */
function RecentComparisons() {
  const [items, setItems] = useState<Comparison[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const list = await listComparisons(20);
        if (!cancelled) setItems(list);
      } catch {
        if (!cancelled) setFailed(true);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, []);
  return (
    <section aria-label="Recent comparisons">
      <h2 className="font-mono text-label tracking-widest text-fg-faint uppercase">
        Recent comparisons
      </h2>
      {items === null && !failed ? (
        <p className="mt-2 text-sm text-fg-muted">Loading…</p>
      ) : null}
      {failed ? (
        <p className="mt-2 text-sm leading-relaxed text-fg-muted">
          Recent comparisons couldn&apos;t be loaded — the comparison
          list is unavailable right now. Comparing two investigations
          above still works.
        </p>
      ) : null}
      {items !== null && items.length === 0 ? (
        <p className="mt-2 text-sm leading-relaxed text-fg-muted">
          No stored comparisons yet — compare two completed
          investigations above, and they will appear here.
        </p>
      ) : null}
      {items !== null && items.length > 0 ? (
        <ul className="mt-2 divide-y divide-line border-y border-line">
          {items.map((c) => {
            const nameA =
              c.slot_a?.name ??
              shortAddress(c.slot_a_investigation_id, 8, 8);
            const nameB =
              c.slot_b?.name ??
              shortAddress(c.slot_b_investigation_id, 8, 8);
            return (
              <li key={c.comparison_id}>
                <Link
                  href={`/compare?a=${encodeURIComponent(c.slot_a_investigation_id)}&b=${encodeURIComponent(c.slot_b_investigation_id)}`}
                  className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2.5 text-sm hover:text-fg"
                >
                  <span className="font-medium text-fg">
                    {nameA} <span className="text-fg-faint">vs</span>{" "}
                    {nameB}
                  </span>
                  <span className="font-mono text-xs text-fg-faint">
                    {c.status === "partial" ? "Partial" : "Complete"}
                    {c.created_at
                      ? ` · ${formatUtcShort(c.created_at)}`
                      : ""}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}

export default function CompareView({
  aId,
  bId,
}: {
  aId: string | null;
  bId: string | null;
}) {
  const router = useRouter();
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [invA, setInvA] = useState<Investigation | null>(null);
  const [invB, setInvB] = useState<Investigation | null>(null);
  // Loading starts true when both slots are given (the effect below
  // fetches on mount); the route remounts this view per id pair
  // (key in app/compare/page.tsx), so a new pair never shows the
  // previous comparison while resolving.
  const [loading, setLoading] = useState(
    () => Boolean(aId && bId && aId !== bId),
  );
  const [error, setError] = useState<{
    title: string;
    message: string;
  } | null>(null);
  // The stored-comparison deep link (/compare?a=&b=) is shareable.
  // Computed in render (same pattern as ShareInvestigation): the
  // server render has no origin, so no link is rendered there.
  const compareUrl = useMemo(() => {
    if (typeof window === "undefined" || !aId || !bId) return "";
    return `${window.location.origin}/compare?a=${encodeURIComponent(aId)}&b=${encodeURIComponent(bId)}`;
  }, [aId, bId]);

  // One slot record, or null when the id is unknown
  // (fetchInvestigation throws on 404). A store outage (503) is
  // rethrown — it must not be misread as "unknown investigation".
  const fetchSlot = useCallback(async (id: string) => {
    try {
      return await fetchInvestigation(id);
    } catch (err) {
      if (isStoreUnavailableError(err)) throw err;
      return null;
    }
  }, []);

  // The fetch itself. The slots are validated FIRST (API_CONTRACT
  // §4: unknown id → 404, running/failed/no-report → 400), so each
  // of those states gets its own plain-language message. Only then
  // is a comparison obtained: a stored record for the same pair is
  // reused (M-03 — list, then fetch the stored record by id), and
  // a new record is POSTed only when no record for this pair
  // exists. Re-opening the same /compare?a=&b= link must not write
  // a duplicate comparison record per visit. A failed list lookup
  // falls through to the POST — the create path's own error state
  // then reports it, rather than a lookup failure masking a
  // working comparison endpoint.
  const runComparison = useCallback(
    async (a: string, b: string) => {
      setLoading(true);
      setError(null);
      setComparison(null);
      try {
        const [ra, rb] = await Promise.all([fetchSlot(a), fetchSlot(b)]);
        if (!ra || !rb) {
          setError({
            title: "Could not find one of these investigations",
            message:
              "The link may point at an investigation that no longer exists, or an id may be mistyped. Check both ids, or pick two completed investigations from history.",
          });
          return;
        }
        if (ra.status === "running" || rb.status === "running") {
          setError({
            title: "One investigation is still running",
            message:
              "A comparison needs two completed reports. Wait until the running investigation finishes, then try again.",
          });
          return;
        }
        const failed = [ra, rb].find((inv) => inv.status === "failed");
        if (failed) {
          setError({
            title: "One investigation failed",
            message: failed.error
              ? `That investigation failed: ${failed.error}. A failed investigation can't be compared — run a new investigation for the same mint instead.`
              : "A failed investigation can't be a comparison slot. Run a new investigation for the same mint instead.",
          });
          return;
        }
        if (!ra.report || !rb.report) {
          setError({
            title: "One investigation has no report yet",
            message:
              "A comparison needs two completed investigation reports. Open each report to check it finished.",
          });
          return;
        }
        // Reuse: same pair in the same slot order. A swapped pair
        // is a different record (its A/B columns swap), so it is
        // not a match — only the exact pair reuses.
        let record: Comparison | null = null;
        try {
          const stored = await listComparisons(100);
          const match = stored.find(
            (c) =>
              c.slot_a_investigation_id === a &&
              c.slot_b_investigation_id === b,
          );
          if (match) record = await fetchComparison(match.comparison_id);
        } catch {
          // Lookup failed: fall through to the create path below.
          record = null;
        }
        if (!record) record = await createComparison(a, b);
        setComparison(record);
        setInvA(ra);
        setInvB(rb);
      } catch (err) {
        if (isStoreUnavailableError(err)) {
          setError({
            title: "The investigation store is unavailable",
            message: err.message,
          });
        } else {
          setError({
            title: "Comparison isn't available right now",
            message:
              "The comparison service couldn't be reached. Nothing was compared and no figures were invented. Try again later, or open the two reports directly.",
          });
        }
      } finally {
        setLoading(false);
      }
    },
    [fetchSlot],
  );

  useEffect(() => {
    if (!aId || !bId) return;
    if (aId === bId) return;
    // Narrowed locals: TS does not carry the guards into the
    // nested async function.
    const a: string = aId;
    const b: string = bId;
    let cancelled = false;
    async function run() {
      // Yield once so no state update runs synchronously inside
      // the effect body (react-hooks/set-state-in-effect): the
      // fetch below is the effect's external-system sync, and its
      // state updates land in the async callback.
      await Promise.resolve();
      if (cancelled) return;
      await runComparison(a, b);
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [aId, bId, runComparison]);

  const nameA =
    invA?.report?.identity?.name ??
    comparison?.slot_a?.name ??
    (aId ? shortAddress(aId, 8, 8) : "First");
  const nameB =
    invB?.report?.identity?.name ??
    comparison?.slot_b?.name ??
    (bId ? shortAddress(bId, 8, 8) : "Second");

  // When each slot's stored report was generated — the provenance
  // timestamp for every row (CoinGecko rows are data as of this
  // check, never live; liquidity rows are the on-chain evidence
  // from this same stored report). The report's generated_at_utc
  // is the freshness timestamp; the record's created_at (and the
  // comparison slot / staleness created_at) is only a fallback
  // for slots whose full record did not load.
  const checkedA =
    invA?.report?.generated_at_utc ??
    invA?.created_at ??
    comparison?.slot_a?.created_at ??
    comparison?.staleness?.slot_a_created_at ??
    null;
  const checkedB =
    invB?.report?.generated_at_utc ??
    invB?.created_at ??
    comparison?.slot_b?.created_at ??
    comparison?.staleness?.slot_b_created_at ??
    null;

  /** Chat is where explaining belongs: open the assistant with a
   *  prefilled question naming both tokens plainly. Slot A becomes
   *  the current investigation first, so the assistant answers
   *  about the first token's report and the question is asked
   *  against it. M-01 is open: the explanation answers from slot A
   *  only — the assistant does not yet ground in slot B — so the
   *  box above says exactly that instead of claiming both reports.
   *  No slot-B grounding is invented here; that needs a founder
   *  product decision. */
  function explainDifferences() {
    if (!aId) return;
    setCurrentInvestigationId(aId);
    const question = `Explain the differences between ${nameA} and ${nameB}.`;
    router.push(`/assistant?q=${encodeURIComponent(question)}`);
  }

  return (
    <div className="space-y-6">
      {compareUrl && (
        <p>
          <span className="inline-flex items-center gap-1 border border-line-strong px-2 py-1 text-sm text-fg">
            Copy comparison link
            <CopyButton value={compareUrl} label="Copy comparison link" />
          </span>
          <span className="ml-2 text-xs text-fg-faint">
            This link re-opens the same two reports.
          </span>
        </p>
      )}

      {(!aId || !bId) && <SlotPicker aId={aId} bId={bId} />}

      {(!aId || !bId) && <RecentComparisons />}

      {aId && bId && aId === bId && (
        <div className="border border-warn/50 p-4 sm:p-5">
          <p className="text-sm font-medium text-warn">
            Both slots point to the same investigation
          </p>
          <p className="mt-1 text-sm text-fg-muted">
            Pick two different investigations to compare.
          </p>
          <div className="mt-3">
            <SlotPicker aId={aId} bId={null} />
          </div>
        </div>
      )}

      {aId && bId && aId !== bId && loading && (
        <div className="space-y-3" aria-label="Loading comparison">
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-12 w-full" />
        </div>
      )}

      {aId && bId && aId !== bId && error && !loading && (
        <div className="border border-danger/40 p-4 sm:p-5">
          <p className="text-sm font-medium text-danger">{error.title}</p>
          <p className="mt-1 text-sm leading-relaxed text-fg-muted">
            {error.message}
          </p>
          <Button
            type="button"
            variant="outline"
            className="mt-3"
            onClick={() => {
              void runComparison(aId, bId);
            }}
          >
            Try again
          </Button>
          <div className="mt-4">
            <SlotPicker aId={aId} bId={bId} />
          </div>
        </div>
      )}

      {comparison && !loading && (
        <div className="space-y-6">
          {comparison.status === "partial" && (
            <div className="border border-warn/50 p-4 sm:p-5">
              <p className="text-sm font-medium text-warn">
                Partial comparison — one report is stale or incomplete
              </p>
              <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                {comparison.staleness?.note?.trim() ||
                  "The rows below are still shown, labelled with what each report does and doesn't establish. Do not treat a stale or incomplete side as current."}
              </p>
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <SlotHeader slot="A" label={invA} />
            <SlotHeader slot="B" label={invB} />
          </div>

          <section aria-label="Difference summary">
            <h2 className="font-mono text-label tracking-widest text-fg-faint uppercase">
              Difference summary
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-fg">
              {comparison.difference_summary?.trim()
                ? comparison.difference_summary
                : "No difference summary was recorded for this comparison."}
            </p>
          </section>

          <div className="flex flex-wrap items-center gap-3 border border-line bg-surface p-4">
            <p className="text-sm leading-relaxed text-fg-muted">
              Want the differences explained in plain English? Ask
              the assistant — it answers from the first
              investigation&apos;s stored report ({nameA}, slot A)
              only. It does not yet answer from the second
              investigation&apos;s report ({nameB}, slot B), so the
              explanation covers slot A, not the comparison.
            </p>
            <Button
              type="button"
              onClick={explainDifferences}
              className="ml-auto"
            >
              Explain the differences
            </Button>
          </div>

          {comparison.comparability_warnings.length > 0 && (
            <section aria-label="Comparability warnings">
              <h2 className="font-mono text-label tracking-widest text-fg-faint uppercase">
                Comparability warnings
              </h2>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-fg-muted">
                {comparison.comparability_warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </section>
          )}

          <section aria-label="Compared fields">
            <h2 className="font-mono text-label tracking-widest text-fg-faint uppercase">
              Compared fields
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-fg-muted">
              Market rows are CoinGecko data from each stored check —
              not live. Liquidity rows are on-chain evidence from the
              same stored reports. The two are different kinds of
              measurement, and every row below is labelled with its
              source and check time.
            </p>
            {/* Desktop column heads; below lg the cards carry
                their own A/B labels. */}
            <div className="mt-2 hidden grid-cols-[minmax(0,180px)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,200px)] gap-4 px-3 pb-2 font-mono text-label tracking-widest text-fg-faint uppercase lg:grid">
              <span>Field</span>
              <span className="truncate">{nameA}</span>
              <span className="truncate">{nameB}</span>
              <span>Comparability</span>
            </div>
            {comparison.field_comparisons.length === 0 ? (
              <p className="mt-2 text-sm leading-relaxed text-fg-muted">
                No fields could be compared between these two reports
                — the reports do not share a comparable measurement.
                The warnings above say why.
              </p>
            ) : (
              <div className="space-y-3 lg:space-y-2">
                {comparison.field_comparisons.map((row) => (
                  <FieldRow
                    key={row.field}
                    row={row}
                    nameA={nameA}
                    nameB={nameB}
                    checkedA={checkedA}
                    checkedB={checkedB}
                  />
                ))}
              </div>
            )}
          </section>

          <p className="font-mono text-xs text-fg-faint">
            Comparison {shortAddress(comparison.comparison_id, 8, 8)} ·
            basis {comparison.basis ?? "stored-reports"} · compared
            from the stored reports as measured, not re-investigated.
          </p>
        </div>
      )}
    </div>
  );
}
