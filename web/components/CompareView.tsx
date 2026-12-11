"use client";

import {
  useCallback,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ComparabilityBadge } from "@/components/ComparabilityBadge";
import { CopyButton } from "@/components/CopyButton";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Button,
  ClassificationPill,
  EyebrowLabel,
  SurfaceCard,
} from "@/components/ui/telemetry";
import {
  createComparison,
  fetchComparison,
  fetchInvestigation,
  isStoreUnavailableError,
  listComparisons,
} from "@/lib/api";
import { buildCompareUrl } from "@/lib/compareLink";
import { setCurrentInvestigationId } from "@/lib/persistence";
import {
  formatBoundaryLiquidity,
  formatUsd,
  formatUtcShort,
  shortAddress,
} from "@/lib/format";
import type {
  CheckReport,
  Comparison,
  ComparisonFieldRow,
  Investigation,
  ReportConclusion,
} from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * Screen D — /compare (Phase E, compare-design §6; spec §6.3).
 *
 * Two completed investigation reports side by side in a 2-column
 * SurfaceCard grid (spec §6.3): one card per slot, each card
 * carrying the same field list in contract order, with the cards
 * as subgrid rows of one parent grid so matching metric rows
 * align horizontally. Each metric row shows its tabular-data
 * figure, the pair-level ClassificationPill delta, and the
 * side's own classification pill where the backend recorded one.
 * The deterministic difference summary sits above the grid;
 * comparability warnings are in the primary view, not a footnote,
 * and each field's comparability reason is one tap away in the
 * Comparability section below the grid. Every row also carries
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
 * Tone for a per-side classification pill (same mapping as
 * ReportView's verdict-prose pills): EXACT / VERIFIED wear the
 * exact tint, PARTIAL / APPROXIMATE / MEDIUM the partial tint,
 * everything else neutral — no judgement is added.
 */
function classificationTone(
  word: string,
): "exact" | "partial" | "neutral" {
  if (word === "EXACT" || word === "VERIFIED") return "exact";
  if (word === "PARTIAL" || word === "APPROXIMATE" || word === "MEDIUM")
    return "partial";
  return "neutral";
}

/**
 * Spec §6.3 delta pill for one field: the pair-level outcome,
 * derived only from the backend's `comparable` / `difference`
 * (differenceText's old wording, shortened to pill length).
 * Higher / lower / equal are stated neutrally — a difference is
 * not a ranking, so no tone ever implies one side is better.
 * "Partially comparable" wears the partial tint; anything that
 * cannot be compared the same way is neutral, not an alert.
 */
function deltaPill(row: ComparisonFieldRow): {
  label: string;
  tone: "exact" | "partial" | "neutral";
} {
  if (row.comparable === "yes") {
    if (row.difference === "higher")
      return { label: "A higher", tone: "neutral" };
    if (row.difference === "lower")
      return { label: "A lower", tone: "neutral" };
    if (row.difference === "equal")
      return { label: "Equal", tone: "neutral" };
    return { label: "Comparable", tone: "neutral" };
  }
  if (row.comparable === "partial")
    return { label: "Partially comparable", tone: "partial" };
  return { label: "Not comparable", tone: "neutral" };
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

/**
 * Spec §6.3 — one side of one compared field, rendered inside
 * that slot's SurfaceCard. Every card renders the same fields in
 * the same order with the same structure, and the two cards are
 * subgrid rows of one parent grid (see the "Compared fields"
 * section below), so matching metric rows align horizontally
 * across the two columns even when one side's value wraps and
 * the other's does not. The figure is `tabular-data` (spec §3.1:
 * JetBrains Mono, tabular-nums); the delta is the pair-level
 * ClassificationPill, identical in both cards; the side's own
 * classification, when the backend recorded one, is a second
 * pill under the figure. Provenance and check time stay on the
 * row, as before — market rows are stored CoinGecko data, never
 * live; liquidity rows are on-chain evidence from the same
 * stored report. Nothing here computes a figure: every value
 * comes from `displayValue` over the comparison data.
 */
function MetricCell({
  row,
  side,
  name,
  otherName,
  checked,
}: {
  row: ComparisonFieldRow;
  side: "a" | "b";
  name: string;
  otherName: string;
  /** When this slot's stored report was generated
   *  (report.generated_at_utc — the data-freshness timestamp; the
   *  record's created_at is only a fallback). */
  checked: string | null;
}) {
  const delta = deltaPill(row);
  const provenance = provenanceFor(row.field);
  const classification =
    side === "a" ? row.classification_a : row.classification_b;
  const numericSelf = BAR_FIELDS.has(row.field)
    ? parseNumeric(side === "a" ? row.value_a : row.value_b)
    : null;
  const numericOther = BAR_FIELDS.has(row.field)
    ? parseNumeric(side === "a" ? row.value_b : row.value_a)
    : null;
  const showBars =
    numericSelf !== null &&
    numericOther !== null &&
    Math.max(numericSelf, numericOther) > 0;
  const barMax = showBars ? Math.max(numericSelf, numericOther) : 0;
  const isUnknown =
    (side === "a" ? row.value_a : row.value_b) === null ||
    (side === "a" ? row.value_a : row.value_b) === "";
  return (
    <div className="min-w-0 border-t border-border pt-3">
      <div className="flex items-start justify-between gap-2">
        <EyebrowLabel>{fieldLabel(row.field)}</EyebrowLabel>
        <ClassificationPill label={delta.label} tone={delta.tone} />
      </div>
      <p
        className={cn(
          "tabular-data mt-2 font-mono text-sm break-words",
          isUnknown &&
            row.field !== "risk.observations" &&
            "text-faint",
        )}
      >
        {displayValue(row, side)}
      </p>
      {showBars && (
        <ValueBar
          value={numericSelf}
          max={barMax}
          label={`${fieldLabel(row.field)} — ${name}: ${displayValue(row, side)} vs ${otherName}: ${displayValue(row, side === "a" ? "b" : "a")}`}
        />
      )}
      {classification && (
        <ClassificationPill
          label={classification}
          tone={classificationTone(classification)}
          className="mt-2"
        />
      )}
      <p className="mt-2 text-xs text-faint">
        Source: {provenance.source} — {provenance.note}
      </p>
      {row.field !== "risk.observations" && checked && (
        <p className="mt-0.5 text-xs text-faint">
          Checked {formatUtcShort(checked)}
        </p>
      )}
    </div>
  );
}

/**
 * Slot header block: the first row of a slot's SurfaceCard (not
 * a card of its own — the card is the slot's column). Token
 * identity + a link back to its full report, as before.
 */
function SlotHeaderBlock({
  slot,
  label,
}: {
  slot: "A" | "B";
  label: Investigation | null;
}) {
  const name = label?.report?.identity?.name ?? "Unknown token";
  const symbol = label?.report?.identity?.symbol;
  return (
    <div className="min-w-0">
      <EyebrowLabel>
        {slot === "A" ? "First investigation · Slot A" : "Second investigation · Slot B"}
      </EyebrowLabel>
      <p className="mt-2 truncate text-base font-semibold text-ink">
        {name}
        {symbol ? <span className="text-muted"> / {symbol}</span> : null}
      </p>
      {label && (
        <>
          <p className="tabular-data mt-0.5 font-mono text-xs text-faint break-all">
            {label.mint}
          </p>
          <p className="mt-0.5 text-xs text-faint">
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
    <SurfaceCard>
      <form onSubmit={submit} className="space-y-3">
      <p className="text-sm leading-relaxed text-muted">
        A comparison needs two completed investigations. Paste their
        investigation ids — or{" "}
        <Link
          href="/history"
          className="text-accent underline-offset-4 hover:underline"
        >
          pick two from history
        </Link>{" "}
        — or open a report and choose{" "}
        <span className="text-ink">“Compare with another token”</span>.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="text-xs font-medium text-muted">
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
          <span className="text-xs font-medium text-muted">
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
      <Button
        type="submit"
        variant="primary"
        disabled={!a.trim() || !b.trim()}
      >
        Compare
      </Button>
      </form>
    </SurfaceCard>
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
      <EyebrowLabel>Recent comparisons</EyebrowLabel>
      {items === null && !failed ? (
        <p className="mt-2 text-sm text-muted">Loading…</p>
      ) : null}
      {failed ? (
        <p className="mt-2 text-sm leading-relaxed text-muted">
          Recent comparisons couldn&apos;t be loaded — the comparison
          list is unavailable right now. Comparing two investigations
          above still works.
        </p>
      ) : null}
      {items !== null && items.length === 0 ? (
        <p className="mt-2 text-sm leading-relaxed text-muted">
          No stored comparisons yet — compare two completed
          investigations above, and they will appear here.
        </p>
      ) : null}
      {items !== null && items.length > 0 ? (
        <ul className="mt-2 divide-y divide-border border-y border-border">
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
                  className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2.5 text-sm hover:text-ink"
                >
                  <span className="font-medium text-ink">
                    {nameA} <span className="text-faint">vs</span>{" "}
                    {nameB}
                  </span>
                  <span className="font-mono text-xs text-faint">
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

/** R5 (C1–C2) — one slot's conclusion, rendered from the slot
 *  investigation's own L1 conclusion object (fetched through the
 *  API, which derives it at serve time for older records). The
 *  first §9 next step renders with it when the slot's report
 *  carries `next_steps` (post-L3 records only); absence renders
 *  the honest line, never a fabricated step. Nothing here merges
 *  next steps across tokens: each stays attached to its own token.
 */
function SlotConclusion({
  slot,
  name,
  investigationId,
  conclusion,
  report,
}: {
  slot: "A" | "B";
  name: string;
  investigationId: string | null;
  conclusion: ReportConclusion | null;
  report: CheckReport | null;
}) {
  if (!conclusion) {
    return (
      <div className="min-w-0">
        <EyebrowLabel>
          {slot === "A" ? "First investigation" : "Second investigation"}
          {" · "}
          {name}
        </EyebrowLabel>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          No conclusion is recorded for this investigation&apos;s stored
          report — open the full report to read what it established.
        </p>
      </div>
    );
  }
  const steps = nextStepsOf(report);
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2">
        <EyebrowLabel>
          {slot === "A" ? "First investigation" : "Second investigation"}
          {" · "}
          {name}
        </EyebrowLabel>
        <ClassificationPill label={conclusion.assessment} tone="partial" />
      </div>
      <p className="mt-2 text-sm font-semibold leading-snug text-ink">
        {conclusion.summary}
      </p>
      <p className="mt-1 text-sm leading-relaxed text-muted">
        <span className="font-semibold text-ink">Stance: </span>
        {conclusion.stance}
      </p>
      <p className="mt-1 text-sm leading-relaxed text-muted">
        <span className="font-semibold text-ink">Confidence: </span>
        {conclusion.confidence.level}
        {" — "}
        {conclusion.confidence.basis}
      </p>
      {steps.length > 0 ? (
        <p className="mt-2 text-sm leading-relaxed text-muted">
          <span className="font-semibold text-ink">Next step: </span>
          {steps[0].step}
          {steps[0].blocker ? ` (Blocker: ${steps[0].blocker})` : ""}
        </p>
      ) : (
        <p className="mt-2 text-sm leading-relaxed text-muted">
          No next steps were recorded for this check.
        </p>
      )}
      {investigationId && (
        <Link
          href={`/investigations/${investigationId}#conclusion`}
          className="mt-2 inline-block text-sm text-accent underline-offset-4 hover:underline"
        >
          Read the full conclusion →
        </Link>
      )}
    </div>
  );
}

/** R5 (C1) — the combined conclusion for a pair.
 *
 * Each slot's own conclusion renders first (assessment, summary,
 * stance, confidence, next step). The combined sentence is a fixed
 * template over the two assessments only: both "Inconclusive" —
 * the only assessment this build produces — yields the sentence
 * below. Any other pair of assessments renders no combined
 * sentence at all, only the two conclusions side by side: a
 * combined verdict across tokens would be a new inference, and
 * this build makes none. The block is rendered from the fresh slot
 * fetches, never stored in the comparison record (C5), so
 * re-opening a stored comparison cannot serve a stale conclusion.
 */
function CombinedConclusion({
  invA,
  invB,
  nameA,
  nameB,
  aId,
  bId,
}: {
  invA: Investigation | null;
  invB: Investigation | null;
  nameA: string;
  nameB: string;
  aId: string | null;
  bId: string | null;
}) {
  const conclusionA = invA?.report?.conclusion ?? null;
  const conclusionB = invB?.report?.conclusion ?? null;
  if (!conclusionA && !conclusionB) return null;
  const bothInconclusive =
    conclusionA?.assessment === "Inconclusive" &&
    conclusionB?.assessment === "Inconclusive";
  return (
    <SurfaceCard
      id="combined-conclusion"
      className="border-l-4 border-l-accent space-y-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <EyebrowLabel>Combined conclusion</EyebrowLabel>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <SlotConclusion
          slot="A"
          name={nameA}
          investigationId={aId}
          conclusion={conclusionA}
          report={invA?.report ?? null}
        />
        <SlotConclusion
          slot="B"
          name={nameB}
          investigationId={bId}
          conclusion={conclusionB}
          report={invB?.report ?? null}
        />
      </div>
      {bothInconclusive ? (
        <p className="text-sm leading-relaxed text-muted">
          <span className="font-semibold text-ink">
            What the comparison establishes:{" "}
          </span>
          Neither investigation reaches a firmer conclusion on its
          own, so the comparison cannot establish which token is
          better supported by evidence — it can only show where their
          evidence differs. The field differences below are the
          comparison.
        </p>
      ) : (
        <p className="text-sm leading-relaxed text-muted">
          The two investigations reach different assessments, so no
          single combined statement is drawn — read each conclusion
          above, then the field differences below.
        </p>
      )}
    </SurfaceCard>
  );
}

/** R5 — §9 next steps from a report's `next_steps` JSON list
 *  ("- <step>[ Blocker: <blocker>]"). Same split as ReportView's
 *  L3 parser, kept local so this lane does not touch
 *  ReportView.tsx (D4's file). Absent or unparseable yields no
 *  steps, never a made-up one. */
function nextStepsOf(report: CheckReport | null): {
  step: string;
  blocker: string | null;
}[] {
  if (!report) return [];
  const raw = (report as unknown as { next_steps?: unknown }).next_steps;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((item): item is string => typeof item === "string")
    .map((bullet) => {
      const text = bullet.startsWith("- ") ? bullet.slice(2) : bullet;
      const at = text.indexOf(" Blocker: ");
      if (at < 0) return { step: text, blocker: null };
      return {
        step: text.slice(0, at),
        blocker: text.slice(at + " Blocker: ".length),
      };
    })
    .filter(({ step }) => step.trim().length > 0);
}

/** The page origin never changes during a session, so there is
 *  nothing to subscribe to; the store exists only to give React a
 *  server snapshot ("") that differs from the client snapshot
 *  (the real origin) without a hydration mismatch. */
function subscribeNever(): () => void {
  return () => {};
}

function getOriginSnapshot(): string {
  return window.location.origin;
}

function getServerOriginSnapshot(): string {
  return "";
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
  // The origin exists only in the browser, so it is read through
  // useSyncExternalStore with an empty server snapshot: hydration
  // renders exactly what the server rendered (no copy-link row),
  // then React re-renders with the real origin. Computing it in
  // render from `window` made the first client render differ
  // from the server HTML — React hydration error #418.
  const origin = useSyncExternalStore(
    subscribeNever,
    getOriginSnapshot,
    getServerOriginSnapshot,
  );
  const compareUrl = buildCompareUrl(origin, aId, bId);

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
          <span className="inline-flex items-center gap-1 border border-border-strong px-2 py-1 text-sm text-ink">
            Copy comparison link
            <CopyButton value={compareUrl} label="Copy comparison link" />
          </span>
          <span className="ml-2 text-xs text-faint">
            This link re-opens the same two reports.
          </span>
        </p>
      )}

      {(!aId || !bId) && <SlotPicker aId={aId} bId={bId} />}

      {(!aId || !bId) && <RecentComparisons />}

      {aId && bId && aId === bId && (
        <div className="border border-chip-partial-border bg-chip-partial-bg p-4 sm:p-5">
          <p className="text-sm font-medium text-chip-partial-text">
            Both slots point to the same investigation
          </p>
          <p className="mt-1 text-sm text-muted">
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
        <div className="border border-chip-alert-border bg-chip-alert-bg p-4 sm:p-5">
          <p className="text-sm font-medium text-chip-alert-text">{error.title}</p>
          <p className="mt-1 text-sm leading-relaxed text-muted">
            {error.message}
          </p>
          <Button
            type="button"
            variant="secondary"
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
            <div className="border border-chip-partial-border bg-chip-partial-bg p-4 sm:p-5">
              <p className="text-sm font-medium text-chip-partial-text">
                Partial comparison — one report is stale or incomplete
              </p>
              <p className="mt-1 text-sm leading-relaxed text-muted">
                {comparison.staleness?.note?.trim() ||
                  "The rows below are still shown, labelled with what each report does and doesn't establish. Do not treat a stale or incomplete side as current."}
              </p>
            </div>
          )}

          <CombinedConclusion
            invA={invA}
            invB={invB}
            nameA={nameA}
            nameB={nameB}
            aId={aId}
            bId={bId}
          />

          <section aria-label="Difference summary">
            <EyebrowLabel>Difference summary</EyebrowLabel>
            <p className="mt-2 text-sm leading-relaxed text-ink">
              {comparison.difference_summary?.trim()
                ? comparison.difference_summary
                : "No difference summary was recorded for this comparison."}
            </p>
          </section>

          <SurfaceCard className="flex flex-wrap items-center gap-3">
            <p className="text-sm leading-relaxed text-muted">
              Want the differences explained in plain English? Ask
              the assistant — it answers from the first
              investigation&apos;s stored report ({nameA}, slot A)
              only. It does not yet answer from the second
              investigation&apos;s report ({nameB}, slot B), so the
              explanation covers slot A, not the comparison.
            </p>
            <Button
              type="button"
              variant="primary"
              onClick={explainDifferences}
              className="ml-auto"
            >
              Explain the differences
            </Button>
          </SurfaceCard>

          {comparison.comparability_warnings.length > 0 && (
            <section aria-label="Comparability warnings">
              <EyebrowLabel>Comparability warnings</EyebrowLabel>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-muted">
                {comparison.comparability_warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </section>
          )}

          <section aria-label="Compared fields">
            <EyebrowLabel>Compared fields</EyebrowLabel>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              Market rows are CoinGecko data from each stored check —
              not live. Liquidity rows are on-chain evidence from the
              same stored reports. The two are different kinds of
              measurement, and every row below is labelled with its
              source and check time.
            </p>
            {comparison.field_comparisons.length === 0 ? (
              <p className="mt-2 text-sm leading-relaxed text-muted">
                No fields could be compared between these two reports
                — the reports do not share a comparable measurement.
                The warnings above say why.
              </p>
            ) : (
              /**
               * Spec §6.3 — side-by-side 2-column SurfaceCard
               * comparison grid. Each card is one slot's column:
               * its header row plus one MetricCell per field, in
               * contract order. The cards are subgrid rows of this
               * parent grid (`grid-rows-subgrid`, each card
               * spanning header + all field rows), so the parent's
               * row tracks are shared: a matching metric row in
               * slot A and slot B always sits on the same
               * horizontal track, whatever each side's value
               * wraps to. Below lg the cards stack in one column
               * and each keeps its own rows. No page-level
               * horizontal overflow: long values wrap inside
               * their cell.
               */
              <div className="mt-4 grid gap-3 lg:grid-cols-2">
                <SurfaceCard
                  className="grid min-w-0 grid-rows-subgrid"
                  style={{
                    gridRow: `span ${comparison.field_comparisons.length + 1}`,
                  }}
                >
                  <SlotHeaderBlock slot="A" label={invA} />
                  {comparison.field_comparisons.map((row) => (
                    <MetricCell
                      key={row.field}
                      row={row}
                      side="a"
                      name={nameA}
                      otherName={nameB}
                      checked={checkedA}
                    />
                  ))}
                </SurfaceCard>
                <SurfaceCard
                  className="grid min-w-0 grid-rows-subgrid"
                  style={{
                    gridRow: `span ${comparison.field_comparisons.length + 1}`,
                  }}
                >
                  <SlotHeaderBlock slot="B" label={invB} />
                  {comparison.field_comparisons.map((row) => (
                    <MetricCell
                      key={row.field}
                      row={row}
                      side="b"
                      name={nameB}
                      otherName={nameA}
                      checked={checkedB}
                    />
                  ))}
                </SurfaceCard>
              </div>
            )}
          </section>

          {comparison.field_comparisons.length > 0 && (
            <section aria-label="Comparability">
              <EyebrowLabel>Comparability</EyebrowLabel>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                Whether each field was measured the same way for both
                tokens. Open a field for the reason.
              </p>
              <ul className="mt-3 space-y-2">
                {comparison.field_comparisons.map((row) => (
                  <li
                    key={row.field}
                    className="flex flex-wrap items-center gap-x-3 gap-y-1"
                  >
                    <span className="text-sm font-medium text-ink">
                      {fieldLabel(row.field)}
                    </span>
                    <ComparabilityBadge
                      comparable={row.comparable}
                      reason={row.comparability_reason}
                    />
                  </li>
                ))}
              </ul>
            </section>
          )}

          <p className="font-mono text-xs text-faint">
            Comparison {shortAddress(comparison.comparison_id, 8, 8)} ·
            basis {comparison.basis ?? "stored-reports"} · compared
            from the stored reports as measured, not re-investigated.
          </p>
        </div>
      )}
    </div>
  );
}
