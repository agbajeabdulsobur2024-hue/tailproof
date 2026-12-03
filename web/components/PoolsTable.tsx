"use client";

import { useMemo, useState } from "react";
import { ChevronDown, ExternalLink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { CopyButton } from "@/components/CopyButton";
import type { DiscoveredPool } from "@/lib/types";
import {
  MEASUREMENT_SCOPE,
  MEASUREMENT_SCOPE_DEFINITION,
  displayScopeText,
  formatUsdCompact,
  formatUtc,
  shortAddress,
  solscanAccountUrl,
} from "@/lib/format";
import { cn } from "@/lib/utils";

/** Display label for a pool program value from the engine. */
export function programLabel(program: string | null): string {
  switch ((program ?? "").toLowerCase()) {
    case "pump.fun bonding curve":
      return "Pump.fun bonding curve";
    case "manifest":
      return "Manifest";
    case "meteora-damm-v2":
      return "Meteora DAMM v2";
    case "pumpswap":
      return "PumpSwap";
    case "orca":
      return "Orca";
    case "meteora":
      return "Meteora";
    default:
      return program ?? "Unknown program";
  }
}

type Filter = "all" | "measurable" | "not-measured";

/**
 * Pool intelligence — table-first (reference synthesis §8: tables
 * for anything compared; no card per pool). One row per pool with
 * enough context to triage without opening it; detail opens on
 * demand (expandable rows). Filter by measurability and program.
 *
 * Below md the table becomes stacked labelled rows — never
 * horizontal overflow. Measurability is always stated in words,
 * never colour alone; the measurable row is marked in the teal
 * accent, the rest in quiet grey. The pending segment-colour
 * mapping is NOT applied here — colours stay within the brief's
 * light paper palette and muted semantic colours.
 *
 * "Measurement scope" is the settled display wording (founder,
 * 3 Dec 2026); the verbatim definition is shown under the table.
 * Engine `not_measured_reason` text is translated for display only
 * (see displayScopeText); the engine field is unchanged.
 */
export function PoolsTable({
  pools,
  poolsComplete,
}: {
  pools: DiscoveredPool[];
  poolsComplete: boolean;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const [program, setProgram] = useState<string>("all");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const programs = useMemo(
    () =>
      [...new Set(pools.map((p) => programLabel(p.program)))].sort(),
    [pools],
  );

  const visible = useMemo(
    () =>
      pools.filter((p) => {
        if (filter === "measurable" && !p.measurable_candidate) return false;
        if (filter === "not-measured" && p.measurable_candidate) return false;
        if (program !== "all" && programLabel(p.program) !== program)
          return false;
        return true;
      }),
    [pools, filter, program],
  );

  const measurableCount = pools.filter((p) => p.measurable_candidate).length;

  function toggle(address: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(address)) next.delete(address);
      else next.add(address);
      return next;
    });
  }

  if (pools.length === 0) {
    return (
      <p className="text-sm text-fg-muted">
        No pools were returned for this mint. That is the
        provider&apos;s answer for this query, not proof no pools
        exist.
      </p>
    );
  }

  const filterButton = (value: Filter, label: string, count: number) => (
    <button
      key={value}
      type="button"
      onClick={() => setFilter(value)}
      aria-pressed={filter === value}
      className={cn(
        "min-h-10 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
        filter === value
          ? "border-accent bg-accent text-accent-ink"
          : "border-line bg-surface text-fg-muted hover:border-line-strong hover:text-fg",
      )}
    >
      {label} · <span className="tabular-nums">{count}</span>
    </button>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {filterButton("all", "All pools", pools.length)}
        {filterButton("measurable", "Measurable", measurableCount)}
        {filterButton(
          "not-measured",
          "Not measured",
          pools.length - measurableCount,
        )}
        <label className="ml-auto flex min-h-10 items-center gap-2 text-xs text-fg-muted">
          Program
          <select
            value={program}
            onChange={(e) => setProgram(e.target.value)}
            className="min-h-10 rounded-md border border-line bg-surface px-2 py-1.5 text-xs text-fg"
            aria-label="Filter pools by program"
          >
            <option value="all">All programs</option>
            {programs.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>
      </div>

      {!poolsComplete && (
        <p className="text-sm text-warn">
          Discovery incomplete — the pool list may be incomplete; the
          discovery hit a provider limit.
        </p>
      )}

      {visible.length === 0 ? (
        <p className="border-y border-line py-4 text-sm text-fg-muted">
          No pools match these filters. Loosen the filters to see the
          full discovered set — nothing was removed, only hidden.
        </p>
      ) : (
        <>
          {/* Desktop / tablet table */}
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full border-y border-line text-sm">
              <caption className="sr-only">
                Discovered pools: pair, program, creation time, status
                and current FDV. Expand a row for addresses and the
                reason a pool was not measured.
              </caption>
              <thead>
                <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-fg-faint">
                  <th scope="col" className="py-2.5 pr-3 font-medium">Pool</th>
                  <th scope="col" className="py-2.5 pr-3 font-medium">Program</th>
                  <th scope="col" className="py-2.5 pr-3 font-medium">Created</th>
                  <th scope="col" className="py-2.5 pr-3 font-medium">Status</th>
                  <th scope="col" className="py-2.5 pr-3 text-right font-medium">Current FDV</th>
                  <th scope="col" className="w-10 py-2.5">
                    <span className="sr-only">Expand</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {visible.map((p) => {
                  const open = expanded.has(p.address);
                  return (
                    <PoolRow
                      key={p.address}
                      pool={p}
                      open={open}
                      onToggle={() => toggle(p.address)}
                      variant="table"
                    />
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobile stacked rows — same data, labelled, no overflow. */}
          <ul className="divide-y divide-line border-y border-line md:hidden">
            {visible.map((p) => {
              const open = expanded.has(p.address);
              return (
                <PoolRow
                  key={p.address}
                  pool={p}
                  open={open}
                  onToggle={() => toggle(p.address)}
                  variant="stacked"
                />
              );
            })}
          </ul>
        </>
      )}

      <p className="text-xs leading-relaxed text-fg-faint">
        {MEASUREMENT_SCOPE_DEFINITION} — that is the{" "}
        {MEASUREMENT_SCOPE}: only pools inside it are measurable.
        Pools outside it were identified, not measured.{" "}
        {poolsComplete
          ? "Discovery complete."
          : "Discovery incomplete — an incomplete search is not proof no other pools exist."}
      </p>
    </div>
  );
}

function PoolRow({
  pool: p,
  open,
  onToggle,
  variant,
}: {
  pool: DiscoveredPool;
  open: boolean;
  onToggle: () => void;
  variant: "table" | "stacked";
}) {
  const status = p.measurable_candidate ? (
    <Badge variant="accent">Measurable</Badge>
  ) : (
    <Badge variant="muted">Not measured</Badge>
  );
  const reason = p.not_measured_reason
    ? displayScopeText(p.not_measured_reason)
    : null;

  const detail = (
    <div className="space-y-2 py-3 text-xs leading-relaxed text-fg-muted">
      <p className="flex flex-wrap items-center gap-1 font-mono break-all">
        <a
          href={solscanAccountUrl(p.address)}
          target="_blank"
          rel="noreferrer"
          className="text-accent underline-offset-4 hover:underline"
        >
          {p.address}
          <ExternalLink className="ml-1 inline size-3" aria-hidden />
        </a>
        <CopyButton value={p.address} />
      </p>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
        <div>
          <dt className="text-fg-faint">Side</dt>
          <dd>
            {p.is_base_side ? "Base-side" : "Quote-side"}
            {p.quote_is_wsol ? " · SOL quote" : ""}
          </dd>
        </div>
        <div>
          <dt className="text-fg-faint">Base token</dt>
          <dd className="font-mono break-all">
            {p.base_token_address
              ? shortAddress(p.base_token_address, 8, 6)
              : "Unknown"}
          </dd>
        </div>
        <div>
          <dt className="text-fg-faint">Quote token</dt>
          <dd className="font-mono break-all">
            {p.quote_token_address
              ? shortAddress(p.quote_token_address, 8, 6)
              : "Unknown"}
          </dd>
        </div>
        <div>
          <dt className="text-fg-faint">DEX</dt>
          <dd>{p.dex ?? "Unknown"}</dd>
        </div>
      </dl>
      {reason && (
        <p>
          <span className="font-medium text-fg">Not measured — </span>
          {reason}
        </p>
      )}
    </div>
  );

  if (variant === "table") {
    return (
      <>
        <tr
          className={cn(
            "border-b border-line align-top",
            p.measurable_candidate && "bg-accent/[0.04]",
          )}
        >
          <td className="py-3 pr-3">
            <button
              type="button"
              onClick={onToggle}
              aria-expanded={open}
              className="text-left font-medium text-fg hover:text-accent"
            >
              {p.name ?? "Unnamed pool"}
            </button>
            <span className="mt-0.5 block font-mono text-xs text-fg-faint">
              {shortAddress(p.address, 8, 6)}
            </span>
          </td>
          <td className="py-3 pr-3 text-fg-muted">
            {programLabel(p.program)}
          </td>
          <td className="py-3 pr-3 tabular-nums text-fg-muted">
            {p.pool_created_at ? formatUtc(p.pool_created_at) : "Unknown"}
          </td>
          <td className="py-3 pr-3">{status}</td>
          <td className="py-3 pr-3 text-right tabular-nums text-fg-muted">
            {formatUsdCompact(p.fdv_usd)}{" "}
            <span className="text-fg-faint">(CURRENT)</span>
          </td>
          <td className="py-3 text-right">
            <button
              type="button"
              onClick={onToggle}
              aria-expanded={open}
              aria-label={`${open ? "Collapse" : "Expand"} details for ${p.name ?? "unnamed pool"}`}
              className="inline-flex min-h-10 min-w-10 items-center justify-center rounded-md text-fg-muted hover:bg-surface-2 hover:text-fg"
            >
              <ChevronDown
                className={cn(
                  "size-4 transition-transform",
                  open && "rotate-180",
                )}
                aria-hidden
              />
            </button>
          </td>
        </tr>
        {open && (
          <tr className="border-b border-line">
            <td colSpan={6}>{detail}</td>
          </tr>
        )}
      </>
    );
  }

  return (
    <li
      className={cn(
        "py-3",
        p.measurable_candidate && "bg-accent/[0.04]",
      )}
    >
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex w-full items-start justify-between gap-2 text-left"
      >
        <span>
          <span className="block text-sm font-medium">
            {p.name ?? "Unnamed pool"}
          </span>
          <span className="mt-0.5 block text-xs text-fg-muted">
            {programLabel(p.program)}
            {" · "}
            {p.pool_created_at
              ? formatUtc(p.pool_created_at)
              : "Created unknown"}
          </span>
          <span className="mt-1.5 flex flex-wrap items-center gap-2">
            {status}
            <span className="text-xs tabular-nums text-fg-muted">
              FDV {formatUsdCompact(p.fdv_usd)} (CURRENT)
            </span>
          </span>
        </span>
        <ChevronDown
          className={cn(
            "mt-1 size-4 shrink-0 text-fg-muted transition-transform",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>
      {open && detail}
    </li>
  );
}
