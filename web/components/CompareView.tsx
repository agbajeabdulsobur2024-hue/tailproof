"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ComparabilityBadge } from "@/components/ComparabilityBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  createComparison,
  fetchInvestigation,
  isStoreUnavailableError,
} from "@/lib/api";
import { formatUtcShort, shortAddress } from "@/lib/format";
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
 * are in the primary view, not a footnote.
 *
 * No ranking, no score, no "winner", no safety tick, no "better
 * token" badge: the most the view renders is the backend's
 * deterministic difference summary. Risk observations are not
 * comparable (no validated risk findings exist) and Signal A is
 * frozen — neither appears as a compared field.
 *
 * States: loading (slots resolving), partial (one slot stale or
 * incomplete — shown, labelled), error (a slot is not a completed
 * investigation — plain-language message, no empty table).
 * Mobile: stacked field cards, one field per card. No page-level
 * horizontal overflow (the same grid markup becomes a single
 * column below lg).
 */

const FIELD_LABELS: Record<string, string> = {
  "identity.confidence": "Identity confidence",
  "pools.discovered_count": "Pools discovered",
  "market.volume_24h_usd": "24h volume",
  "market.trade_count": "Trade count (24h window)",
  "market.completeness": "Market window completeness",
  "liquidity.measurement_classification": "Liquidity measurement",
  "liquidity.value_usd": "Boundary liquidity",
  "data.completeness": "Data completeness",
  "data.coverage": "Data completeness",
};

function fieldLabel(field: string): string {
  if (FIELD_LABELS[field]) return FIELD_LABELS[field];
  return field
    .split(/[._]/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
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

function differenceText(row: ComparisonFieldRow): string | null {
  if (row.comparable !== "yes") return null;
  if (row.difference === "higher") return "A is higher than B";
  if (row.difference === "lower") return "A is lower than B";
  if (row.difference === "equal") return "Equal";
  return null;
}

/** One field row: a bordered card below lg, a table row at lg+. */
function FieldRow({
  row,
  nameA,
  nameB,
}: {
  row: ComparisonFieldRow;
  nameA: string;
  nameB: string;
}) {
  const diff = differenceText(row);
  return (
    <section
      aria-label={fieldLabel(row.field)}
      className="grid grid-cols-1 gap-3 border border-line bg-surface p-4 lg:grid-cols-[minmax(0,180px)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,200px)] lg:items-start lg:gap-4 lg:p-3"
    >
      <div className="min-w-0">
        <h3 className="text-sm font-semibold text-fg">{fieldLabel(row.field)}</h3>
        <p className="mt-0.5 font-mono text-[11px] text-fg-faint break-all">
          {row.field}
        </p>
        {diff && (
          <p className="mt-1 font-mono text-[11px] text-fg-muted">{diff}</p>
        )}
      </div>
      <div className="min-w-0">
        <p className="font-mono text-[11px] tracking-widest text-fg-faint uppercase lg:hidden">
          {nameA} ·
        </p>
        <p
          className={cn(
            "font-mono text-sm break-words tabular-nums",
            (row.value_a === null || row.value_a === "") && "text-fg-faint",
          )}
        >
          {formatValue(row.value_a)}
        </p>
        {row.classification_a && (
          <p className={classificationClassName(row.classification_a)}>
            {row.classification_a}
          </p>
        )}
      </div>
      <div className="min-w-0">
        <p className="font-mono text-[11px] tracking-widest text-fg-faint uppercase lg:hidden">
          {nameB} ·
        </p>
        <p
          className={cn(
            "font-mono text-sm break-words tabular-nums",
            (row.value_b === null || row.value_b === "") && "text-fg-faint",
          )}
        >
          {formatValue(row.value_b)}
        </p>
        {row.classification_b && (
          <p className={classificationClassName(row.classification_b)}>
            {row.classification_b}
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
      <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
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
            Checked {formatUtcShort(label.created_at)}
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
        investigation ids — or open a report and choose{" "}
        <span className="text-fg">“Compare with another token”</span>.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="font-mono text-label tracking-widest text-fg-faint uppercase">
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
          <span className="font-mono text-label tracking-widest text-fg-faint uppercase">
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

export default function CompareView({
  aId,
  bId,
}: {
  aId: string | null;
  bId: string | null;
}) {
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
  const [error, setError] = useState<string | null>(null);

  // The fetch itself (pure: no setState). Slot headers are
  // best-effort — the comparison is the deliverable; a failed header
  // fetch falls back to the ids.
  const fetchRecord = useCallback(async (a: string, b: string) => {
    const record = await createComparison(a, b);
    const [ra, rb] = await Promise.all([
      fetchInvestigation(a).catch(() => null),
      fetchInvestigation(b).catch(() => null),
    ]);
    return { record, invA: ra, invB: rb };
  }, []);

  const errorMessage = (err: unknown): string =>
    isStoreUnavailableError(err)
      ? err.message
      : "That comparison couldn't be made. A comparison needs two completed investigation reports — a running or failed investigation can't be a slot, and the link may point at an investigation that no longer exists. Check both ids, or try again.";

  useEffect(() => {
    if (!aId || !bId) return;
    if (aId === bId) return;
    // Narrowed locals: TS does not carry the guards into the
    // nested async function.
    const a: string = aId;
    const b: string = bId;
    let cancelled = false;
    async function run() {
      try {
        const { record, invA: ra, invB: rb } = await fetchRecord(a, b);
        if (cancelled) return;
        setComparison(record);
        setInvA(ra);
        setInvB(rb);
      } catch (err) {
        if (!cancelled) setError(errorMessage(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [aId, bId, fetchRecord]);

  const nameA =
    invA?.report?.identity?.name ??
    comparison?.slot_a?.name ??
    (aId ? shortAddress(aId, 8, 8) : "First");
  const nameB =
    invB?.report?.identity?.name ??
    comparison?.slot_b?.name ??
    (bId ? shortAddress(bId, 8, 8) : "Second");

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-fg sm:text-3xl">
          Compare investigations
        </h1>
        <p className="mt-1 text-sm leading-relaxed text-fg-muted">
          Two completed reports, side by side, over the same fields.
          A difference is only stated where both values were measured
          the same way — otherwise the row says why they can&apos;t be
          compared.
        </p>
      </div>

      {(!aId || !bId) && <SlotPicker aId={aId} bId={bId} />}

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
          <p className="text-sm font-medium text-danger">
            Could not compare these investigations
          </p>
          <p className="mt-1 text-sm leading-relaxed text-fg-muted">
            {error}
          </p>
          <Button
            type="button"
            variant="outline"
            className="mt-3"
            onClick={() => {
              setLoading(true);
              setError(null);
              setComparison(null);
              void fetchRecord(aId, bId)
                .then(({ record, invA: ra, invB: rb }) => {
                  setComparison(record);
                  setInvA(ra);
                  setInvB(rb);
                })
                .catch((err: unknown) => setError(errorMessage(err)))
                .finally(() => setLoading(false));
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
