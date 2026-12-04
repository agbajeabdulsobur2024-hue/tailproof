"use client";

import {
  createContext,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { Badge } from "@/components/ui/badge";
import { CopyButton } from "@/components/CopyButton";
import { programLabel } from "@/components/PoolCharts";
import type { CheckReport } from "@/lib/types";
import {
  formatBoundaryLiquidity,
  formatGeneratedAt,
  formatInt,
  formatUsd,
  formatUtc,
  formatUtcShort,
  shortAddress,
  solscanAccountUrl,
  solscanTxUrl,
  truncateHash,
} from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Understand / Verify dual mode (doc 06 §2, DESIGN_INVENTORY §4).
 *
 * Signature Tailproof interaction, protected by the founder
 * (4 Dec 2026). Understand is the default on every investigation,
 * every visit; Verify is one toggle away. Both modes render the
 * SAME findings, conclusions, classifications, coverage limitations,
 * unknowns, and the exact engine verdict — Verify only adds the
 * technical detail behind those same findings, inline, in place.
 * Verify never upgrades confidence and never introduces a finding
 * Understand omits. Mode is per-investigation, per-session state;
 * switching never scrolls, never closes a panel, never changes
 * the current area.
 *
 * This file owns ONLY the mode state, the toggle, and the
 * mode-aware finding renderer. It does NOT render the report
 * itself (ReportView does that) and it does NOT edit any other
 * component — the integration agent wires ModeToggle into the
 * workspace header and ModeFindingsList into the spine.
 *
 * VERIFIED tag colour: DECIDED by the founder (4 Dec 2026 ~13:19 WAT,
 * register FE-2026-12-04-01): reuse the existing semantic
 * success/verified green token from the design system — in this app
 * `--color-ok` (#54D69A), used via the `text-ok` / `border-ok`
 * utilities, no hardcoded hex. This supersedes the design
 * inventory's "must not use green" and the Terminal direction's
 * "ok is completed-state only" for the VERIFIED tag specifically.
 * VERIFIED means the evidence was checked against its stated source
 * and methodology — NOT that the broader interpretation or
 * conclusion is guaranteed true. Keep VERIFIED visually distinct
 * from the other classifications, and apply the token consistently
 * wherever VERIFIED appears.
 *
 * COINGECKO CENTRALITY (founder, 4 Dec 2026 ~13:23 WAT): CoinGecko
 * stays central — identity resolution, pool discovery, market
 * intelligence. In this file: every CoinGecko-sourced figure
 * carries its provenance (method) and check timestamp in BOTH
 * modes, labelled as a cached record, never as live data; market
 * observations (CoinGecko) are visibly distinct from independently
 * verified on-chain evidence (Solana RPC + vault walk) and are
 * never stated as the same kind of fact. No provider is
 * substituted; no live calls (the freeze stands).
 */

export type UnderstandVerifyMode = "understand" | "verify";

/** Verbatim coverage caption (C4 F7 / DESIGN_INVENTORY §7). */
export const COVERAGE_CAPTION = "Coverage beyond the cap is unknown, not zero.";

/** Verbatim engine verdict for the seeded JOB record — always read
 *  from the report at render time; this constant is only the
 *  fallback when a report carries no verdict (never for JOB). */
export const PLAIN_LANGUAGE_VERDICT =
  "Checks run as described below; no risk conclusion is drawn.";

interface UnderstandVerifyContextValue {
  mode: UnderstandVerifyMode;
  setMode: (mode: UnderstandVerifyMode) => void;
}

const UnderstandVerifyContext =
  createContext<UnderstandVerifyContextValue | null>(null);

/**
 * Mode state owner. Mount once per investigation, keyed by
 * investigation id (the integration agent passes a new
 * investigationId per investigation, or keys the provider) —
 * switching investigations resets the mode to Understand.
 */
export function UnderstandVerifyProvider({
  investigationId,
  initialMode = "understand",
  children,
}: {
  investigationId: string;
  /** Test / deep-link hook only — the live default is always
   *  Understand. The integration agent does not pass this. */
  initialMode?: UnderstandVerifyMode;
  children: ReactNode;
}) {
  const [mode, setModeState] = useState<UnderstandVerifyMode>(initialMode);
  // A new investigation always starts in Understand (doc 06 §2.5).
  // Render-phase reset (the documented "adjusting state when a prop
  // changes" pattern): no effect, no cascading render.
  const [prevId, setPrevId] = useState(investigationId);
  if (prevId !== investigationId) {
    setPrevId(investigationId);
    setModeState("understand");
  }

  const value = useMemo(
    () => ({
      mode,
      setMode: (next: UnderstandVerifyMode) => setModeState(next),
    }),
    [mode],
  );

  return (
    <UnderstandVerifyContext.Provider value={value}>
      {children}
    </UnderstandVerifyContext.Provider>
  );
}

export function useUnderstandVerify(): UnderstandVerifyContextValue {
  const ctx = useContext(UnderstandVerifyContext);
  if (!ctx) {
    throw new Error(
      "useUnderstandVerify must be used inside <UnderstandVerifyProvider>.",
    );
  }
  return ctx;
}

/**
 * The single mode toggle (doc 06 §2.5): one control, both mode
 * names labelled, current mode marked. Desktop: inline segmented
 * control in the persistent investigation header. Mobile:
 * full-width segmented control, min 48px height, both labels
 * visible. Switching expands/collapses Verify detail in place —
 * the toggle itself never navigates or scrolls.
 */
export function ModeToggle({ className }: { className?: string }) {
  const { mode, setMode } = useUnderstandVerify();
  return (
    <div
      role="group"
      aria-label="Understand or Verify"
      className={cn(
        "grid w-full grid-cols-2 border border-line-strong sm:inline-grid sm:w-auto",
        className,
      )}
    >
      {(
        [
          { id: "understand", label: "Understand" },
          { id: "verify", label: "Verify" },
        ] as const
      ).map((option) => {
        const active = mode === option.id;
        return (
          <button
            key={option.id}
            type="button"
            aria-pressed={active}
            onClick={() => setMode(option.id)}
            className={cn(
              "min-h-12 touch-manipulation px-4 py-2 text-sm font-semibold select-none",
              active
                ? "bg-accent text-accent-ink"
                : "text-fg-muted hover:text-fg",
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

/** The invariant line that sits beside the toggle (prototype
 *  workspace header, verbatim in substance). */
export function ModeNote({ className }: { className?: string }) {
  return (
    <p className={cn("text-xs leading-relaxed text-fg-muted", className)}>
      Verify adds detail. It never changes a finding, a classification,
      or the verdict.
    </p>
  );
}

/* ------------------------------------------------------------------ */
/* Tags — same mapping as ReportView, except VERIFIED. VERIFIED uses */
/* the decided semantic token (founder 4 Dec 2026 ~13:19 WAT): the   */
/* existing `--color-ok` token, via the `text-ok` / `border-ok`      */
/* utilities — no hardcoded hex, no new green. A tag never carries   */
/* meaning alone; the word is always present. VERIFIED means the      */
/* evidence was checked against its stated source and methodology —  */
/* not that the broader conclusion is guaranteed true.               */
/* ------------------------------------------------------------------ */

export type FindingLevel = "VERIFIED" | "OBSERVED" | "INFERRED" | "UNKNOWN";

/** Square, hairline, mono tag base — mirrors the shared Badge. */
const TAG_BASE =
  "inline-flex items-center border px-1.5 py-px font-mono text-[10px] uppercase leading-4 tracking-[0.08em] whitespace-nowrap";

export function FindingLevelTag({ level }: { level: FindingLevel }) {
  if (level === "VERIFIED")
    return (
      <span
        className={`${TAG_BASE} border-ok text-ok`}
        title="VERIFIED — the evidence was checked against its stated source and methodology; not a guarantee the broader conclusion is true."
      >
        VERIFIED
      </span>
    );
  if (level === "OBSERVED") return <Badge variant="info">OBSERVED</Badge>;
  if (level === "UNKNOWN") return <Badge variant="muted">UNKNOWN</Badge>;
  return <Badge variant="violet">INFERRED</Badge>;
}

export function ClassificationTag({
  classification,
}: {
  classification: string | null;
}) {
  if (classification === "EXACT")
    return <Badge variant="accent">EXACT</Badge>;
  if (classification === "PARTIAL")
    return <Badge variant="warn">PARTIAL</Badge>;
  if (classification === "APPROXIMATE")
    return <Badge variant="default">APPROXIMATE</Badge>;
  if (classification === "UNAVAILABLE")
    return <Badge variant="default">UNAVAILABLE</Badge>;
  return <Badge variant="muted">{classification ?? "Unclassified"}</Badge>;
}

/* ------------------------------------------------------------------ */
/* Findings — one object per finding, rendered identically in both    */
/* modes. `understand` is the whole finding as read in Understand    */
/* (plain language + classification + coverage + evidence ref).      */
/* `verifyDetail` is ADDITIONAL technical detail shown only in       */
/* Verify, inline beneath the same finding. It never restates,       */
/* strengthens, softens, or rewords the conclusion, and it never     */
/* introduces a finding Understand omits.                            */
/*                                                                    */
/* Built ONLY from the report record. Missing data renders as        */
/* UNKNOWN — never zero, never borrowed from another pool or         */
/* investigation. R (volume / liquidity) is never computed or       */
/* shown anywhere in this file.                                       */
/* ------------------------------------------------------------------ */

/**
 * Where a finding's figures came from. CoinGecko centrality
 * (founder 4 Dec 2026 ~13:23 WAT): market observations from
 * CoinGecko and independently verified on-chain evidence are two
 * different kinds of fact and are never blurred into one
 * undifferentiated figure. The provenance line renders in BOTH
 * modes, next to the finding it qualifies; Verify adds the method
 * detail behind it.
 */
export type FindingProvenanceKind = "coingecko" | "onchain" | "engine";

export interface FindingProvenance {
  kind: FindingProvenanceKind;
  /** Plain-language source line, shown in both modes, e.g.
   *  "CoinGecko market observation · checked 3 Dec 2026, 08:29 UTC
   *  · cached record, not live". */
  label: string;
  /** Check / measurement time, shown in Verify. */
  checkedAt: string | null;
}

export interface ModeFinding {
  /** Stable id for anchor/scroll targeting. */
  id: string;
  level: FindingLevel;
  title: string;
  /** Evidence ref (E1–E5) carried visibly in BOTH modes. */
  evidenceRef: string;
  /** Report section the ref resolves to (#overview / #liquidity /
   *  #liq / #trading / #evidence in the live app). */
  evidenceHref: string;
  /** Provenance — source + timestamp — carried visibly in BOTH
   *  modes. Understand must not simplify a CoinGecko market
   *  observation into the same kind of statement as an on-chain
   *  measurement. */
  provenance: FindingProvenance;
  /** The finding in Understand — plain language, classification,
   *  coverage limitation, and unknowns included. */
  understand: ReactNode;
  /** Verify-only detail: addresses, methodology, walk counts,
   *  explorer links, stored-file refs — in Geist Mono, inline. */
  verifyDetail: ReactNode;
}

/**
 * The stored `from_iso` is a minute floor (JOB "2026-10-27T19:13"),
 * so it is rendered at second precision as 19:13:00Z — seconds are
 * never invented (C4 F15). A bare "YYYY-MM-DDTHH:mm" without a
 * timezone parses as LOCAL time in JS, so the UTC designator is
 * attached before formatting.
 */
export function asUtcIso(iso: string | null | undefined): string | null {
  if (!iso) return null;
  if (/Z$|[+-]\d{2}:\d{2}$/.test(iso)) return iso;
  if (/T\d{2}:\d{2}$/.test(iso)) return `${iso}:00Z`;
  if (/T\d{2}:\d{2}:\d{2}$/.test(iso)) return `${iso}Z`;
  return iso;
}

function VerifyDetailBlock({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="mt-3 border-t border-line pt-3">
      <p className="font-mono text-label tracking-widest text-fg-faint uppercase">
        {label}
      </p>
      <div className="mt-2 space-y-2 text-sm leading-relaxed text-fg-muted">
        {children}
      </div>
      <p className="mt-2 text-xs leading-relaxed text-fg-faint">
        The finding above does not change — this detail is the record
        behind it, not a stronger conclusion.
      </p>
    </div>
  );
}

function ExplorerLink({
  href,
  children,
}: {
  href: string;
  children: ReactNode;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="font-mono text-xs text-accent underline-offset-4 hover:underline break-all"
    >
      {children}
    </a>
  );
}

/**
 * Derive the mode findings from the engine report. The finding
 * list is the report's own findings (identity, pool set, one row
 * per liquidity observation, trading activity, unknowns) — the
 * same list in both modes; Verify only deepens each row.
 */
export function buildModeFindings(report: CheckReport): ModeFinding[] {
  const identity = report.identity;
  const pools = identity.pools ?? [];
  const measurable = pools.filter((p) => p.measurable_candidate);
  const identifiedOnly = pools.filter((p) => !p.measurable_candidate);
  const market = report.market[0] ?? null;
  const obs = report.liquidity_observations[0] ?? null;
  const measuredPool =
    (obs && pools.find((p) => p.address === obs.pool)) ?? measurable[0] ?? null;
  const tokenName = identity.name ?? "Unknown token";
  const tokenSymbol = identity.symbol ? ` / ${identity.symbol}` : "";
  const findings: ModeFinding[] = [];
  /** Check time for every CoinGecko-sourced figure: the report's
   *  generated_at — a cached record, never presented as live data. */
  const generatedAt = report.generated_at_utc;
  const checkedLabel = `checked ${formatGeneratedAt(asUtcIso(generatedAt))} · cached record, not live`;

  /* 1 — Token identity (mint). C4 F2: the mint IS the identity;
   * name/symbol matching is not identity proof. */
  findings.push({
    id: "identity-mint",
    level: "VERIFIED",
    title: "Token identity (mint)",
    evidenceRef: "E1",
    evidenceHref: "#overview",
    provenance: {
      kind: "coingecko",
      label: `CoinGecko market data (get_token) · ${checkedLabel}`,
      checkedAt: generatedAt,
    },
    understand: (
      <>
        The mint address is the token&apos;s identity —{" "}
        <span className="font-mono text-xs break-all">
          {shortAddress(report.mint, 8, 8)}
        </span>
        .{" "}
        {tokenName}
        {tokenSymbol} was presented as the token from CoinGecko
        metadata; a matching name and symbol is not identity proof.
        Identity classification:{" "}
        <strong className="font-semibold text-fg">
          {identity.confidence ?? "Unknown"}
        </strong>
        .
      </>
    ),
    verifyDetail: (
      <>
        <p className="flex flex-wrap items-center gap-1">
          <span className="text-fg-faint">Mint&nbsp;</span>
          <span className="font-mono text-xs text-fg break-all">
            {report.mint}
          </span>
          <CopyButton value={report.mint} />
        </p>
        <p>
          <ExplorerLink href={solscanAccountUrl(report.mint)}>
            Mint on Solscan
          </ExplorerLink>
        </p>
        <p>
          Identity is assessed {identity.confidence ?? "Unknown"} on the
          mint and its pools alone. No creation signature was
          available, so confidence is capped at MEDIUM.
        </p>
        <p>
          <span className="text-fg-faint">Source&nbsp;</span>
          CoinGecko <span className="font-mono text-xs">get_token</span>{" "}
          (token metadata) · {checkedLabel} · CoinGecko response at
          check time, not stored.
        </p>
      </>
    ),
  });

  /* 2 — Originality: UNKNOWN, never collapsed into finding 1. */
  findings.push({
    id: "identity-originality",
    level: "UNKNOWN",
    title: "Whether this mint is the original token or a copycat",
    evidenceRef: "E1",
    evidenceHref: "#overview",
    provenance: {
      kind: "engine",
      label: "Tailproof engine assessment · no external source establishes originality",
      checkedAt: generatedAt,
    },
    understand: (
      <>
        Whether this mint is the original token or a copycat is{" "}
        <strong className="font-semibold text-fg">UNKNOWN</strong>.
        Confidence is {identity.confidence ?? "Unknown"} — capped
        because no creation signature was available, so originality
        cannot be verified from the available evidence. No
        originality claim is made.
      </>
    ),
    verifyDetail: (
      <>
        <p>
          Deployer, creator and authority are not established by this
          investigation — all three are UNKNOWN. There is no deployer
          field, no creator field, and no authority field in the
          engine&apos;s identity record.
        </p>
        <p>LaunchLab lineage is UNKNOWN. No wallet is connected.</p>
        <p>
          <span className="text-fg-faint">Source&nbsp;</span>
          Engine assessment — no creation signature, deployer,
          creator, or authority record exists for this investigation.
        </p>
      </>
    ),
  });

  /* v2.1 alignment (FE merge, 4 Dec 2026; register
   * CRV-2026-12-04-01): venue + creation time WERE retrieved for
   * all 17 pools — only liquidity figures were not retrieved for
   * the 16. Verify shows the retrieved fields grouped by venue,
   * same as the workspace pool comparison (C4). */
  const identifiedGroups = (() => {
    const groups = new Map<string, typeof identifiedOnly>();
    for (const p of identifiedOnly) {
      const key = p.program ?? "Unknown program";
      const list = groups.get(key) ?? [];
      list.push(p);
      groups.set(key, list);
    }
    return [...groups.entries()]
      .map(([program, list]) => ({ program, list }))
      .sort((a, b) => b.list.length - a.list.length);
  })();

  /* 3 — Pool set: identified is not measured. */
  findings.push({
    id: "pool-set",
    level: "OBSERVED",
    title: "Pool set — identified vs measured",
    evidenceRef: "E2",
    evidenceHref: "#liquidity",
    provenance: {
      kind: "coingecko",
      label: `CoinGecko pool discovery (get_token_pools) · ${checkedLabel} · provider-bounded`,
      checkedAt: generatedAt,
    },
    understand: (
      <>
        {formatInt(pools.length)} trading places (pools) were
        identified for {tokenName}. Liquidity was measurable for{" "}
        {formatInt(measurable.length)} of them
        {measurable.length === 1 && measuredPool
          ? ` — the ${measuredPool.program ?? "unknown-program"} pool created ${measuredPool.pool_created_at ? formatUtcShort(asUtcIso(measuredPool.pool_created_at)) : "at an unknown time"}`
          : ""}
        . The other {formatInt(identifiedOnly.length)} places were
        identified only — no figures are shown for them, because none
        were retrieved.
        {!identity.pools_complete &&
          " The search covers the sources Tailproof can reach; an incomplete search is not proof no other pools exist."}
      </>
    ),
    verifyDetail: (
      <>
        <p>
          The {formatInt(pools.length)} pool records, listed
          individually: {formatInt(measurable.length)} measured,{" "}
          {formatInt(identifiedOnly.length)} identified-only.
        </p>
        {measuredPool ? (
          <p className="flex flex-wrap items-center gap-1">
            <span className="text-fg-faint">Measured pool&nbsp;</span>
            <span className="font-mono text-xs text-fg break-all">
              {measuredPool.address}
            </span>
            <CopyButton value={measuredPool.address} />
            <ExplorerLink href={solscanAccountUrl(measuredPool.address)}>
              Pool on Solscan
            </ExplorerLink>
          </p>
        ) : (
          <p>No pool was measured in this investigation.</p>
        )}
        {identifiedOnly.length > 0 && (
          <div className="space-y-3">
            <p className="text-xs leading-relaxed text-fg-muted">
              <strong className="font-semibold text-fg">
                The {formatInt(identifiedOnly.length)} identified-only
                pools, grouped by venue.
              </strong>{" "}
              Venue and creation time were retrieved for each; no
              liquidity figure was retrieved for any of them.
            </p>
            {identifiedGroups.map((g) => (
              <div key={g.program}>
                <p className="flex flex-wrap items-baseline gap-x-2 border-b border-line pb-1 text-sm">
                  <span className="font-semibold tracking-tight text-fg">
                    {programLabel(g.program)} — {g.list.length} pool
                    {g.list.length === 1 ? "" : "s"}
                  </span>
                  <span className="text-xs text-fg-faint">
                    · liquidity not measured
                  </span>
                </p>
                <ul className="divide-y divide-line">
                  {[...g.list]
                    .sort((a, b) =>
                      (a.pool_created_at ?? "").localeCompare(
                        b.pool_created_at ?? "",
                      ),
                    )
                    .map((p) => (
                      <li
                        key={p.address}
                        className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 py-1.5 font-mono text-xs"
                      >
                        <span className="text-fg-muted">
                          {shortAddress(p.address, 8, 5)}
                        </span>
                        <span
                          className="text-fg-faint"
                          title={
                            p.pool_created_at
                              ? formatUtc(asUtcIso(p.pool_created_at))
                              : undefined
                          }
                        >
                          created{" "}
                          {p.pool_created_at
                            ? formatUtcShort(asUtcIso(p.pool_created_at))
                            : "Unknown"}
                        </span>
                      </li>
                    ))}
                </ul>
              </div>
            ))}
          </div>
        )}
        <p className="text-xs leading-relaxed text-fg-faint">
          The {formatInt(identifiedOnly.length)} identified-only pools
          stay identified-only in Verify too — no liquidity figure
          for them, and no bar. Same presentation as the workspace
          pool comparison (C4): the retrieved venue, address and
          creation time are shown; what was not retrieved is not
          shown and never drawn as zero.
        </p>
        <p>
          <span className="text-fg-faint">Source&nbsp;</span>
          CoinGecko{" "}
          <span className="font-mono text-xs">get_token_pools</span>{" "}
          (pool discovery) · {checkedLabel} · provider-bounded: an
          incomplete search is not proof no other pools exist.
        </p>
      </>
    ),
  });

  /* 4 — Boundary liquidity: the headline measured figure. */
  if (obs && !obs.error) {
    const figure = formatBoundaryLiquidity(
      obs.boundary_liquidity_usd,
      obs.classification,
    );
    findings.push({
      id: "boundary-liquidity",
      level: "VERIFIED",
      title: "Boundary liquidity — measured pool",
      evidenceRef: "E4",
      evidenceHref: "#liq",
      provenance: {
        kind: "onchain",
        label: `On-chain evidence (Solana RPC + vault walk, Route C) · measured at T = ${obs.horizon_iso ? formatUtcShort(asUtcIso(obs.horizon_iso)) : "unknown"} · stored evidence files`,
        checkedAt: obs.horizon_iso,
      },
      understand: (
        <>
          Boundary liquidity{" "}
          <strong className="font-semibold text-fg tabular-nums">
            {figure}
          </strong>{" "}
          <ClassificationTag classification={obs.classification} />{" "}
          under rules {obs.classification_version ?? "unknown"}, at T ={" "}
          {obs.horizon_iso
            ? formatUtcShort(asUtcIso(obs.horizon_iso))
            : "unknown"}{" "}
          (creation+24h). It is an on-chain measurement of that pool
          at that moment — verified from the pool&apos;s own vaults
          and the boundary transaction — not a live price, not the
          token&apos;s total liquidity, and never a safety judgement.
          It is the balance at the boundary transaction, seconds
          before T; the intervening walk found no vault-affecting
          event between the boundary and T (
          {formatInt(obs.lp_event_count ?? 0)} LP events,{" "}
          {formatInt(obs.unknown_event_count ?? 0)} unknown events),
          which is what EXACT means under rules{" "}
          {obs.classification_version ?? "unknown"}.
        </>
      ),
      verifyDetail: (
        <>
          {measuredPool && (
            <p className="flex flex-wrap items-center gap-1">
              <span className="text-fg-faint">Pool&nbsp;</span>
              <span className="font-mono text-xs text-fg break-all">
                {measuredPool.address}
              </span>
              <CopyButton value={measuredPool.address} />
            </p>
          )}
          {measuredPool?.pool_created_at && (
            <p>
              <span className="text-fg-faint">Pool created&nbsp;</span>
              <span className="font-mono text-xs text-fg">
                {measuredPool.pool_created_at}
              </span>
            </p>
          )}
          {obs.boundary_tx_hash && (
            <p className="flex flex-wrap items-center gap-1">
              <span className="text-fg-faint">Boundary tx&nbsp;</span>
              <ExplorerLink href={solscanTxUrl(obs.boundary_tx_hash)}>
                {obs.boundary_tx_hash}
              </ExplorerLink>
              <CopyButton value={obs.boundary_tx_hash} />
            </p>
          )}
          <p>
            <span className="text-fg-faint">Walk over (boundary,
            T]&nbsp;</span>
            <span className="font-mono text-xs text-fg">
              {obs.walk_complete ? "complete" : "incomplete"} ·{" "}
              {formatInt(obs.lp_event_count ?? 0)} LP events ·{" "}
              {formatInt(obs.unknown_event_count ?? 0)} unknown events
            </span>
          </p>
          <p>
            <span className="text-fg-faint">Side gap&nbsp;</span>
            <span className="font-mono text-xs text-fg">
              {obs.side_gap_pct !== null && obs.side_gap_pct !== undefined
                ? `${Number(obs.side_gap_pct).toFixed(2)}%`
                : "Unknown"}
            </span>
            {obs.limitation ? (
              <>
                {" · "}
                <span className="text-fg-faint">Method&nbsp;</span>
                {obs.limitation}
              </>
            ) : null}
          </p>
          {report.evidence_entries.length > 0 && (
            <p>
              <span className="text-fg-faint">Stored evidence&nbsp;</span>
              <span className="font-mono text-xs text-fg">
                {report.evidence_entries.length} files, write-once,
                sha256:{" "}
                {report.evidence_entries
                  .map((e) => `${e.filename} ${truncateHash(e.sha256)}`)
                  .join(" · ")}
              </span>
            </p>
          )}
          <p>
            <span className="text-fg-faint">Source&nbsp;</span>
            Solana RPC{" "}
            <span className="font-mono text-xs">getTransaction</span>{" "}
            + vault walk (Route C) · measured at T ={" "}
            <span className="font-mono text-xs">
              {obs.horizon_iso ?? "unknown"}
            </span>{" "}
            · independently verified on-chain evidence, not a provider
            observation.
          </p>
        </>
      ),
    });
  } else {
    findings.push({
      id: "boundary-liquidity",
      level: "UNKNOWN",
      title: "Boundary liquidity — measured pool",
      evidenceRef: "E4",
      evidenceHref: "#liq",
      provenance: {
        kind: "onchain",
        label: "On-chain evidence (Solana RPC + vault walk, Route C) · no usable measurement in this investigation",
        checkedAt: obs?.horizon_iso ?? null,
      },
      understand: (
        <>
          No usable liquidity measurement was produced for this
          investigation — boundary liquidity is{" "}
          <strong className="font-semibold text-fg">UNKNOWN</strong>,
          not zero. A measurement without its required evidence is
          not reported as a figure.
        </>
      ),
      verifyDetail: (
        <p>
          {obs?.error
            ? "The measurement failed; the engine error is recorded in the report."
            : "No liquidity observation exists in this report."}
        </p>
      ),
    });
  }

  /* 5 — Trading activity: PARTIAL lower bound, never a total. */
  if (market && market.trade_count !== null && market.volume_usd !== null) {
    findings.push({
      id: "trading-activity",
      level: "OBSERVED",
      title: "Trading activity — first 24 hours, measured pool",
      evidenceRef: "E5",
      evidenceHref: "#trading",
      provenance: {
        kind: "coingecko",
        label: `CoinGecko market observation (trades/range) · ${checkedLabel} · page-capped`,
        checkedAt: generatedAt,
      },
      understand: (
        <>
          On the measured pool, in its first 24 hours (
          {formatUtcShort(asUtcIso(market.from_iso))} →{" "}
          {formatUtcShort(asUtcIso(market.to_iso))}):{" "}
          <strong className="font-semibold text-fg tabular-nums">
            {formatInt(market.trade_count)} trades,{" "}
            {formatUsd(market.volume_usd)}
          </strong>{" "}
          <ClassificationTag classification="PARTIAL" />. This is a
          CoinGecko market observation — what the provider returned
          at check time — not an on-chain measurement, and not a live
          feed. The trade page was capped at{" "}
          {formatInt(market.pages_fetched ?? 0)} pages × 100 trades,
          so the figures are a lower bound.{" "}
          <strong className="font-semibold text-fg">
            {COVERAGE_CAPTION}
          </strong>
        </>
      ),
      verifyDetail: (
        <>
          <p>
            <span className="text-fg-faint">Window&nbsp;</span>
            <span className="font-mono text-xs text-fg">
              {market.from_iso} → {market.to_iso}
            </span>
            <span className="text-fg-faint">
              {" "}
              (pool&apos;s first 24 hours, not trailing-24h, not
              current activity)
            </span>
          </p>
          <p>
            <span className="text-fg-faint">Cap&nbsp;</span>
            <span className="font-mono text-xs text-fg">
              {formatInt(market.pages_fetched ?? 0)} pages × 100 trades
              · volume_complete:{" "}
              {market.volume_complete ? "true" : "false"}
            </span>
          </p>
          <p>
            No individual trade is listed — {formatInt(market.trade_count)}{" "}
            is an aggregate count from the capped trade page, not a
            list of trade records. No buy/sell split is surfaced in
            this report.
          </p>
          <p>
            <span className="text-fg-faint">Stored file&nbsp;</span>
            None — CoinGecko response at check time, not stored. Its
            checkable artefact is the report section.
          </p>
          <p>
            Boundary liquidity (
            {obs && !obs.error
              ? formatBoundaryLiquidity(
                  obs.boundary_liquidity_usd,
                  obs.classification,
                )
              : "Unknown"}
            ) is not volume. The two figures are never mixed.
          </p>
          <p>
            <span className="text-fg-faint">Source&nbsp;</span>
            CoinGecko{" "}
            <span className="font-mono text-xs">trades/range</span>{" "}
            (trade page) · {checkedLabel} · market observation, not an
            on-chain measurement.
          </p>
        </>
      ),
    });
  } else {
    findings.push({
      id: "trading-activity",
      level: "UNKNOWN",
      title: "Trading activity — first 24 hours, measured pool",
      evidenceRef: "E5",
      evidenceHref: "#trading",
      provenance: {
        kind: "coingecko",
        label: `CoinGecko market observation (trades/range) · ${checkedLabel}`,
        checkedAt: generatedAt,
      },
      understand: (
        <>
          No market summary was produced for this check, so trading
          activity is{" "}
          <strong className="font-semibold text-fg">UNKNOWN</strong> —
          missing data is never zero.
        </>
      ),
      verifyDetail: (
        <p>
          {market?.error
            ? "Market data for this pool could not be retrieved."
            : "No market window exists in this report."}
        </p>
      ),
    });
  }

  /* 6 — What remains unknown, stated identically in both modes. */
  findings.push({
    id: "unknowns",
    level: "UNKNOWN",
    title: "What remains unknown",
    evidenceRef: "E2 · E5",
    evidenceHref: "#evidence",
    provenance: {
      kind: "engine",
      label: `Stated from the investigation record · checked ${formatGeneratedAt(asUtcIso(generatedAt))}`,
      checkedAt: generatedAt,
    },
    understand: (
      <>
        The {formatInt(identifiedOnly.length)} identified-only pools;
        trading beyond the page cap; who holds {tokenName} — no holder
        census was retrieved, so there is no distribution, no top
        holders, no seniority breakdown; how wallets relate; whether{" "}
        {tokenName} is safe or risky — that conclusion is not drawn.
        Signal A: INCONCLUSIVE — no validated outcome.
      </>
    ),
    verifyDetail: (
      <>
        <p>
          No holder retrieval runs in the current engine, and no
          holder method exists in the data source. No relationship
          records exist: no funding graph, no clustering rule, and no
          provider supplies one. Interaction alone is not a
          relationship.
        </p>
        <p>
          Checked and not found: the {formatInt(identifiedOnly.length)}{" "}
          identified-only pools (no figures); no holder census; no
          relationship records; no price series. Current price / FDV
          are not shown — they describe the pool at check time, not
          history — and reserve is never shown as liquidity (verified
          unreliable).
        </p>
        <p>
          <span className="text-fg-faint">Source&nbsp;</span>
          The investigation record itself ·{" "}
          {formatGeneratedAt(asUtcIso(generatedAt))}.
        </p>
      </>
    ),
  });

  return findings;
}

/**
 * One finding, rendered the same in both modes. In Verify the
 * technical detail expands in place beneath it — the finding, its
 * order, and its classifications do not move, and nothing visible
 * in Understand disappears.
 */
export function UnderstandVerifyFinding({
  finding,
}: {
  finding: ModeFinding;
}) {
  const { mode } = useUnderstandVerify();
  return (
    <li className="border-t border-line py-3 first:border-t-0 first:pt-0">
      <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm">
        <FindingLevelTag level={finding.level} />
        <span className="text-[15px] font-semibold tracking-tight">
          {finding.title}
        </span>
      </p>
      <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">
        {finding.understand}
      </p>
      {/* Provenance, in BOTH modes (CoinGecko centrality, founder
          4 Dec 2026 ~13:23 WAT): source + timestamp next to the
          finding. A CoinGecko market observation is labelled as one
          — cached, not live — and is never stated as the same kind
          of fact as on-chain evidence. */}
      <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
        <span className="font-mono text-fg-faint">
          {finding.provenance.kind === "coingecko"
            ? "Market observation — "
            : finding.provenance.kind === "onchain"
              ? "On-chain evidence — "
              : "Engine assessment — "}
          {finding.provenance.label}
        </span>
      </p>
      <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <span className="font-mono text-fg-faint">
          Evidence {finding.evidenceRef}
        </span>
        <a
          href={finding.evidenceHref}
          className="text-accent underline-offset-4 hover:underline"
        >
          Evidence ↓
        </a>
      </p>
      {mode === "verify" && (
        <VerifyDetailBlock label="Verify detail — the records behind this finding">
          {finding.verifyDetail}
        </VerifyDetailBlock>
      )}
    </li>
  );
}

/** The engine verdict, verbatim, in both modes (invariant 6). */
export function ModeVerdict({ report }: { report: CheckReport }) {
  return (
    <div className="py-3">
      <p className="text-lg leading-snug">
        <span className="font-mono text-label tracking-widest text-fg-faint uppercase">
          Verdict —{" "}
        </span>
        <span className="font-semibold text-fg">
          {report.verdict || PLAIN_LANGUAGE_VERDICT}
        </span>
      </p>
      {report.verdict_reason && (
        <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">
          <span className="font-mono text-label tracking-widest text-fg-faint uppercase">
            Reason —{" "}
          </span>
          {report.verdict_reason}
        </p>
      )}
      <p className="mt-1.5 text-xs leading-relaxed text-fg-faint">
        Generated {formatUtc(asUtcIso(report.generated_at_utc))} — the
        figures below are as of that check, not live.
      </p>
    </div>
  );
}

/**
 * The findings list for one investigation, in the current mode.
 * The integration agent renders this where the spine's findings
 * live; the toggle (ModeToggle, in the workspace header) controls
 * the mode for the whole spine at once.
 */
export function ModeFindingsList({ report }: { report: CheckReport }) {
  const findings = useMemo(() => buildModeFindings(report), [report]);
  return (
    <div>
      <ModeVerdict report={report} />
      <ol>
        {findings.map((finding) => (
          <UnderstandVerifyFinding key={finding.id} finding={finding} />
        ))}
      </ol>
      <p className="mt-3 text-xs leading-relaxed text-fg-faint">
        Each finding is labelled VERIFIED, OBSERVED, INFERRED or
        UNKNOWN, and links to its evidence — the link is the
        finding&apos;s row, not a separate tab-hunt. VERIFIED means
        the evidence was checked against its stated source and
        methodology; it does not guarantee the broader conclusion is
        true. CoinGecko market observations carry their check time
        and are cached records, never live data; on-chain evidence
        carries its transaction and measurement time. Switching
        between Understand and Verify changes how much detail is
        shown, never what the investigation concludes.
      </p>
    </div>
  );
}
