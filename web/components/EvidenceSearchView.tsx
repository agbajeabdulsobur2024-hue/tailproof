"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fetchInvestigation } from "@/lib/api";
import type { InvestigationSummary } from "@/lib/types";
import { formatUtcShort, shortAddress } from "@/lib/format";

/**
 * Evidence search (spec §3.1 Evidence): one place to find stored
 * evidence by token, mint, pool, transaction, investigation or
 * source — without a backend search route (none exists on main:
 * evidence is per-investigation). The page searches what the web
 * can already fetch:
 *
 * - Mint / investigation id: matched instantly against the stored
 *   investigation list (GET /api/investigations, max 100).
 * - Pool, boundary transaction, evidence file/hash, token name:
 *   matched by reading the stored full record of each listed
 *   investigation and scanning its pools, liquidity observations
 *   and evidence entries. The page states how many records it
 *   searched, and reads stored records only — no live calls, no
 *   re-investigation.
 *
 * Matches link into the investigation's evidence index (section F).
 */

interface PoolMatch {
  investigationId: string;
  mint: string;
  kind: "pool" | "transaction" | "evidence" | "token";
  detail: string;
  /** R5 (E1): the investigation's conclusion assessment, from the
   *  full record the deep scan already read (the API derives it at
   *  serve time for older records). */
  conclusion?: string | null;
}

/**
 * R5 (E1) — one matched investigation's conclusion assessment,
 * fetched lazily per matched row (the list summaries carry status
 * and verdict only). Cached per investigation id for the page's
 * lifetime. A failed fetch renders nothing, never a fallback
 * conclusion.
 */
const rowConclusionCache = new Map<string, string | null>();

function RowConclusion({ investigationId }: { investigationId: string }) {
  const [conclusion, setConclusion] = useState<string | null | "loading">(
    "loading",
  );
  useEffect(() => {
    let cancelled = false;
    async function run() {
      // Yield once so no state update runs synchronously inside
      // the effect body (react-hooks/set-state-in-effect): the
      // fetch below is the effect's external-system sync, and its
      // state updates land in the async callback.
      await Promise.resolve();
      const cached = rowConclusionCache.get(investigationId);
      if (cached !== undefined) {
        if (!cancelled) setConclusion(cached);
        return;
      }
      try {
        const inv = await fetchInvestigation(investigationId);
        const value = inv.report?.conclusion?.assessment ?? null;
        rowConclusionCache.set(investigationId, value);
        if (!cancelled) setConclusion(value);
      } catch {
        rowConclusionCache.set(investigationId, null);
        if (!cancelled) setConclusion(null);
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [investigationId]);
  if (conclusion === "loading" || conclusion === null) return null;
  return <span> · {conclusion}</span>;
}

export function EvidenceSearchView({
  items,
  unavailableDetail,
}: {
  items: InvestigationSummary[] | null;
  unavailableDetail: string | null;
}) {
  const [query, setQuery] = useState("");
  const [searched, setSearched] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scanProgress, setScanProgress] = useState("");
  const [scannedCount, setScannedCount] = useState(0);
  const [mintMatches, setMintMatches] = useState<InvestigationSummary[]>([]);
  const [deepMatches, setDeepMatches] = useState<PoolMatch[]>([]);
  const scanRun = useRef(0);

  if (items === null) {
    return (
      <p className="border-y border-line py-4 text-sm text-fg-muted">
        {unavailableDetail ??
          "Evidence is unavailable right now — this may be temporary; try reloading the page. Nothing here is cached or faked."}
      </p>
    );
  }

  async function search(e: React.FormEvent) {
    e.preventDefault();
    const q = query.trim();
    if (!q) return;
    const run = ++scanRun.current;
    setSearched(true);
    setScanning(true);
    setScannedCount(0);
    setScanProgress("");
    // Instant matches from the list: exact mint, or an
    // investigation id (full or an 8+ character prefix).
    const lower = q.toLowerCase();
    setMintMatches(
      items!.filter(
        (it) =>
          it.mint === q ||
          it.investigation_id === q ||
          (q.length >= 8 &&
            it.investigation_id.toLowerCase().startsWith(lower)),
      ),
    );
    // Deep matches: read each stored full record and scan its
    // pools, boundary transactions, evidence entries and identity.
    const found: PoolMatch[] = [];
    const total = items!.length;
    const batch = 5;
    for (let i = 0; i < total; i += batch) {
      if (scanRun.current !== run) return;
      setScanProgress(`Checking stored record ${i + 1} of ${total}…`);
      const slice = items!.slice(i, i + batch);
      const records = await Promise.all(
        slice.map((it) => fetchInvestigation(it.investigation_id).catch(() => null)),
      );
      if (scanRun.current !== run) return;
      for (let j = 0; j < slice.length; j++) {
        const inv = records[j];
        const item = slice[j];
        if (!inv?.report) continue;
        // R5 (E1): the deep scan already holds the full record, so
        // each match carries its investigation's conclusion
        // assessment — no extra fetch.
        const conclusion = inv.report.conclusion?.assessment ?? null;
        const name = inv.report.identity?.name ?? "";
        const symbol = inv.report.identity?.symbol ?? "";
        if (
          (name && name.toLowerCase().includes(lower)) ||
          (symbol && symbol.toLowerCase().includes(lower))
        ) {
          found.push({
            investigationId: item.investigation_id,
            mint: item.mint,
            kind: "token",
            detail: `${name || "Unnamed"}${symbol ? ` (${symbol})` : ""}`,
            conclusion,
          });
        }
        for (const pool of inv.report.identity?.pools ?? []) {
          if (pool.address === q) {
            found.push({
              investigationId: item.investigation_id,
              mint: item.mint,
              kind: "pool",
              detail: `Pool ${shortAddress(pool.address, 8, 8)}${pool.dex ? ` · ${pool.dex}` : ""}${pool.name ? ` · ${pool.name}` : ""}`,
              conclusion,
            });
          }
        }
        for (const obs of inv.report.liquidity_observations ?? []) {
          if (obs.boundary_tx_hash && obs.boundary_tx_hash === q) {
            found.push({
              investigationId: item.investigation_id,
              mint: item.mint,
              kind: "transaction",
              detail: `Boundary transaction ${shortAddress(obs.boundary_tx_hash, 8, 8)} for pool ${shortAddress(obs.pool, 8, 8)}`,
              conclusion,
            });
          }
        }
        for (const entry of inv.evidence_entries ?? []) {
          if (
            entry.filename.toLowerCase().includes(lower) ||
            entry.sha256.toLowerCase() === lower
          ) {
            found.push({
              investigationId: item.investigation_id,
              mint: item.mint,
              kind: "evidence",
              detail: `Evidence file ${entry.filename} · sha256 ${entry.sha256.slice(0, 16)}…`,
              conclusion,
            });
          }
        }
      }
      setScannedCount(Math.min(i + batch, total));
    }
    if (scanRun.current !== run) return;
    setDeepMatches(found);
    setScanProgress("");
    setScanning(false);
  }

  const hasResults = mintMatches.length > 0 || deepMatches.length > 0;

  return (
    <div className="space-y-10">
      <section aria-label="Search evidence">
        <form onSubmit={search} className="flex flex-wrap gap-2">
          <Input
            aria-label="Search stored evidence"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Mint, pool, transaction, investigation id, token name, evidence file…"
            autoComplete="off"
            spellCheck={false}
            className="min-w-0 flex-1"
          />
          <Button type="submit" disabled={scanning || !query.trim()}>
            {scanning ? "Searching…" : "Search"}
          </Button>
        </form>
        <p className="mt-2 text-xs leading-relaxed text-fg-faint">
          Searches the stored investigations on this deployment (at
          most 100, newest first). Pool, transaction and evidence
          matches read each stored record — no live calls, no
          re-investigation. Nothing is presented as current market
          activity: every match names the stored investigation and
          its check time.
        </p>
      </section>

      {searched && (
        <section aria-label="Search results">
          <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
            Results
          </h2>
          {scanning ? (
            <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
              {scanProgress || "Searching…"}
            </p>
          ) : !hasResults ? (
            <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
              Nothing in the stored investigations matches{" "}
              <span className="font-mono text-xs text-fg">{query.trim()}</span>.
              {scannedCount > 0
                ? ` ${scannedCount} stored record${scannedCount === 1 ? "" : "s"} searched.`
                : ""}
            </p>
          ) : (
            <div className="mt-3 space-y-4">
              {mintMatches.length > 0 && (
                <div>
                  <p className="text-sm font-medium text-fg">
                    Investigations
                  </p>
                  <ul className="mt-1.5 divide-y divide-line border-y border-line">
                    {mintMatches.map((it) => (
                      <li key={it.investigation_id} className="py-3">
                        <Link
                          href={`/investigations/${it.investigation_id}#evidence`}
                          className="text-sm font-medium text-fg underline-offset-4 hover:text-accent hover:underline"
                        >
                          {shortAddress(it.mint, 8, 8)}
                        </Link>
                        <span className="ml-3 text-xs text-fg-faint">
                          {it.status}
                          {it.verdict ? ` · ${it.verdict}` : ""}
                          <RowConclusion
                            investigationId={it.investigation_id}
                          />
                          {it.created_at
                            ? ` · ${formatUtcShort(it.created_at)}`
                            : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {deepMatches.length > 0 && (
                <div>
                  <p className="text-sm font-medium text-fg">
                    Pools, transactions &amp; evidence files
                  </p>
                  <ul className="mt-1.5 divide-y divide-line border-y border-line">
                    {deepMatches.map((m, i) => (
                      <li key={i} className="py-3">
                        <Link
                          href={`/investigations/${m.investigationId}#evidence`}
                          className="text-sm text-fg underline-offset-4 hover:text-accent hover:underline"
                        >
                          {m.detail}
                        </Link>
                        <span className="ml-3 text-xs text-fg-faint">
                          {m.kind}
                          {m.conclusion ? ` · ${m.conclusion}` : ""} · in
                          the {shortAddress(m.mint, 8, 8)} investigation
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="text-xs text-fg-faint">
                {scannedCount} stored record
                {scannedCount === 1 ? "" : "s"} searched.
              </p>
            </div>
          )}
        </section>
      )}

      <section aria-label="Stored investigations">
        <h2 className="font-mono text-label uppercase tracking-widest text-fg-muted">
          Stored investigations — evidence index per investigation
        </h2>
        {items.length === 0 ? (
          <p className="mt-3 border-y border-line py-4 text-sm text-fg-muted">
            No investigations stored yet.
          </p>
        ) : (
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {items.map((it) => (
              <li key={it.investigation_id} className="py-3">
                <Link
                  href={`/investigations/${it.investigation_id}#evidence`}
                  className="text-sm font-medium text-fg underline-offset-4 hover:text-accent hover:underline"
                >
                  {shortAddress(it.mint, 8, 8)}
                </Link>
                <span className="ml-3 text-xs text-fg-faint">
                  {it.status}
                  {it.verdict ? ` · ${it.verdict}` : ""}
                  {it.created_at
                    ? ` · ${formatUtcShort(it.created_at)}`
                    : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
