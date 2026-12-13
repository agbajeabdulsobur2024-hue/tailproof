"use client";

/**
 * Autonomy bundle (13 Dec 2026): judge-page recorded specimen of
 * an autonomous watch rule, the struck/withheld line, and the
 * evidence receipt.
 *
 * The specimen is a recorded replay (web/lib/watch-specimen.json,
 * built by scripts/build_watch_specimen.py): Tailproof's real
 * deterministic detector applied to JOB observations stored on
 * 3 Dec 2026. It is labelled as recorded everywhere it appears;
 * no value is invented and no network call is made.
 *
 * Dual mode: Beginner gets the gist first; Professional gets the
 * full log, hashes and source files. Same truth either way, and
 * Beginner never hides the limits.
 */

import { useState } from "react";
import { useAudienceMode } from "@/components/AudienceMode";
import { Badge } from "@/components/ui/badge";
import specimen from "@/lib/watch-specimen.json";
import type { EvidenceEntry, Investigation } from "@/lib/types";
import { formatPriceUsd, formatUtcShort } from "@/lib/format";

interface SpecimenEntry {
  checked_at: string;
  status: string;
  reason: string;
  source_file: string;
  solana_evidence?: Record<
    string,
    {
      solana_slot: number | null;
      measured_liquidity_usd: string | null;
      boundary_tx_hash: string | null;
    }
  >;
  evidence_values: Record<
    string,
    Record<string, string | number | null>
  >;
}

const ENTRIES = specimen.check_log as unknown as SpecimenEntry[];
const RECEIPT_ENTRIES = specimen.receipt
  .evidence_entries as unknown as EvidenceEntry[];

function statusBadge(status: string) {
  if (status === "fired")
    return <Badge className="border-ok/40 text-ok">Fired</Badge>;
  if (status === "baseline") return <Badge>Baseline</Badge>;
  if (status === "gap")
    return <Badge className="border-accent/40 text-accent">Gap</Badge>;
  return <Badge className="border-line-strong text-fg-muted">Skipped</Badge>;
}

function entryPrice(entry: SpecimenEntry): string | null {
  for (const values of Object.values(entry.evidence_values)) {
    const price = values.current_price_usd;
    if (typeof price === "string") return price;
  }
  return null;
}

/** One claim the agent withheld, struck through, with why.
 *  Presentation over the report's own not-established data. */
export function WithheldLine({
  withheld,
  why,
  alsoWithheld,
  wouldChange,
}: {
  withheld: string;
  why: string;
  alsoWithheld?: string[];
  wouldChange?: string;
}) {
  const { mode } = useAudienceMode();
  return (
    <div>
      <p className="text-sm leading-relaxed">
        <span className="font-semibold">Withheld: </span>
        <s className="decoration-accent decoration-2">{withheld}</s>
      </p>
      <p className="mt-1 text-sm leading-relaxed text-fg-muted">
        {mode === "beginner"
          ? "Tailproof will not claim this, because the evidence in this record does not establish it."
          : why}
      </p>
      {wouldChange && (
        <p className="mt-1 text-sm leading-relaxed text-fg-muted">
          {wouldChange}
        </p>
      )}
      {mode === "professional" &&
        alsoWithheld &&
        alsoWithheld.length > 0 && (
          <p className="mt-1 text-xs leading-relaxed text-faint">
            Also withheld: {alsoWithheld.join("; ")}.
          </p>
        )}
    </div>
  );
}

/** Evidence receipt: stored payload hashes, with a verify moment.
 *  Verify re-fetches the citations for a live investigation and
 *  reports each payload's recorded status (resolved / missing /
 *  hash mismatch) from the backend — existing hashes only. */
export function EvidenceReceipt({
  investigationId,
  entries,
}: {
  investigationId: string | null;
  entries: EvidenceEntry[];
}) {
  const { mode } = useAudienceMode();
  const [verifyState, setVerifyState] = useState<
    "idle" | "checking" | "done" | "failed"
  >("idle");
  const [verifyNote, setVerifyNote] = useState<string | null>(null);
  const [fileStatus, setFileStatus] = useState<Record<string, string>>({});
  if (entries.length === 0) return null;
  const shown = entries;

  async function verify() {
    if (!investigationId) return;
    setVerifyState("checking");
    try {
      const { fetchInvestigationCitations } = await import(
        "@/lib/citations"
      );
      const citations = await fetchInvestigationCitations(investigationId);
      const resolved = citations.filter(
        (c) => c.status === "resolved",
      ).length;
      const mismatched = citations.filter(
        (c) => c.status === "hash_mismatch",
      ).length;
      setFileStatus(
        Object.fromEntries(citations.map((c) => [c.filename, c.status])),
      );
      setVerifyNote(
        mismatched > 0
          ? `${resolved} of ${citations.length} stored files still match their fingerprints; ${mismatched} changed — treat those figures as unverified. This checks internal consistency, not independent proof the original data was correct.`
          : `${resolved} of ${citations.length} stored files still match their fingerprints. Missing files are named, never hidden. This checks internal consistency, not independent proof the original data was correct.`,
      );
      setVerifyState("done");
    } catch {
      setVerifyNote(
        "Verification could not run just now. The hashes below are still the recorded ones.",
      );
      setVerifyState("failed");
    }
  }

  return (
    <div>
      <p className="text-sm leading-relaxed text-fg-muted">
        {mode === "beginner"
          ? `All ${entries.length} stored evidence files are shown, each with a fingerprint. Verify checks they have not changed since storage — internal consistency, not independent proof the original data was correct.`
          : `All ${entries.length} stored evidence files with recorded sha256. Verify re-checks each stored file against its fingerprint; that is internal consistency, not independent proof of the original data.`}
      </p>
      <ol className="mt-3">
        {shown.map((entry, index) => (
          <li
            key={`${entry.filename}-${index}`}
            className="border-t border-line py-2 first:border-t-0"
          >
            <p className="font-mono text-xs break-all">{entry.filename}</p>
            {typeof entry.size_bytes === "number" && entry.size_bytes <= 2 && (
              <p className="text-xs text-fg-muted">
                Empty page — no records on this page; kept in the count
                so the receipt stays complete.
              </p>
            )}
            {fileStatus[entry.filename] && (
              <p className="text-xs font-semibold">
                {fileStatus[entry.filename] === "resolved"
                  ? "Matches its fingerprint"
                  : fileStatus[entry.filename] === "hash_mismatch"
                    ? "Changed — fingerprint mismatch"
                    : "Missing from storage"}
              </p>
            )}
            <p className="font-mono text-xs break-all text-faint">
              sha256 {entry.sha256}
              {entry.timestamp_utc
                ? ` · ${formatUtcShort(entry.timestamp_utc)}`
                : ""}
            </p>
          </li>
        ))}
      </ol>

      {investigationId && (
        <p className="mt-3">
          <button
            type="button"
            onClick={verify}
            disabled={verifyState === "checking"}
            className="min-h-11 border border-line-strong px-4 py-2 text-sm font-semibold transition-[background-color,transform] duration-150 ease-out-strong motion-reduce:active:scale-100 active:scale-[0.98] disabled:opacity-60"
          >
            {verifyState === "checking"
              ? "Verifying…"
              : "Verify the evidence receipt"}
          </button>
        </p>
      )}
      {verifyNote && (
        <p className="mt-2 text-sm leading-relaxed" aria-live="polite">
          {verifyNote}
        </p>
      )}
    </div>
  );
}

/** Withheld line + receipt for a live investigation report. */
export function InvestigationTrustPanel({
  investigation,
}: {
  investigation: Investigation;
}) {
  const meaning = investigation.report?.conclusion?.meaning;
  const withheld = meaning?.not_established?.[0];
  const entries = investigation.evidence_entries ?? [];
  if (!withheld && entries.length === 0) return null;
  return (
    <section
      aria-label="Withheld claim and evidence receipt"
      className="border border-line p-4 md:p-5"
    >
      <h2 className="text-base font-semibold">
        What Tailproof refused to claim — and the receipt
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        An AI can sound confident about anything. Here is what this
        one refused to claim, and the stored evidence files behind
        the figures that cite them, so neither has to be taken on trust.
      </p>
      {withheld && (
        <div className="mt-3">
          <WithheldLine
            withheld={withheld}
            why={meaning?.why_caution ?? ""}
            alsoWithheld={meaning?.not_established?.slice(1)}
            wouldChange={`Evidence that would change this: a measurement that actually establishes ${withheld} — until then it stays withheld.`}
          />
        </div>
      )}
      <div className="mt-4">
        <EvidenceReceipt
          investigationId={investigation.investigation_id ?? null}
          entries={entries}
        />
      </div>
    </section>
  );
}

/** Judge-page specimen: autonomous watching, recorded replay. */
export function AutonomySpecimen() {
  const { mode } = useAudienceMode();
  const preview = specimen.preview;
  return (
    <section
      aria-label="Autonomous watching — recorded specimen"
      className="border border-line p-4 md:p-5"
    >
      <p className="text-xs font-semibold tracking-wide text-accent uppercase">
        Autonomous watching · recorded specimen · no account needed
      </p>
      <h2 className="mt-2 text-lg font-semibold">
        You leave. The token changes. Nobody is watching — until now.
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        An investigation goes stale the moment you close it. So you
        set a rule in plain words, confirm the strict preview, and
        Tailproof keeps checking on its own.
      </p>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        {specimen.label}
      </p>
      <p className="mt-3 text-sm leading-relaxed">
        <span className="font-semibold">Rule as written: </span>
        &ldquo;{preview.rule_text}&rdquo;
      </p>
      <div className="mt-3 border border-line-strong p-3">
        <p className="text-xs font-semibold tracking-wide uppercase">
          Strict preview — confirmed before anything runs
        </p>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-fg-muted">
          {(mode === "professional"
            ? preview.preview_lines
            : preview.preview_lines.filter(
                (line, index, lines) =>
                  index < 3 ||
                  index >= lines.length - 3 ||
                  line.includes("Telegram"),
              )
          ).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>
      <ol className="mt-4">
        {ENTRIES.map((entry, index) => {
          const price = entryPrice(entry);
          return (
            <li
              key={`${entry.checked_at}-${index}`}
              className="border-t border-line py-3 first:border-t-0"
            >
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                <span className="font-mono text-xs tabular-nums text-fg-muted">
                  {String(index + 1).padStart(2, "0")}
                </span>
                {statusBadge(entry.status)}
                <span>{formatUtcShort(entry.checked_at)}</span>
                {price && (
                  <span className="text-fg-muted">
                    JOB price {formatPriceUsd(price)}
                  </span>
                )}
              </p>
              <p className="mt-1 text-sm leading-relaxed text-fg-muted">
                {entry.status === "fired" && mode === "beginner"
                  ? "Price had moved more than 10% from the baseline, so the rule fired in this replay. On a live rule, this firing would re-investigate the token and alert you here in the app and on Telegram if your account is linked, with the updated conclusion."
                  : entry.reason}
              </p>
              {mode === "professional" && (
                <p className="mt-1 font-mono text-xs break-all text-faint">
                  source {entry.source_file}
                  {Object.values(entry.solana_evidence ?? {}).map(
                    (sol) =>
                      sol.solana_slot
                        ? ` · Solana slot ${sol.solana_slot}`
                        : sol.boundary_tx_hash
                          ? ` · boundary tx ${sol.boundary_tx_hash.slice(0, 8)}… (slot not recorded in this 3 Dec record)`
                          : "",
                  )}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      <p className="mt-2 text-sm leading-relaxed text-fg-muted">
        In this replay, six stored observations were skipped
        and one fired. On a live rule, a firing re-investigates
        the token itself, holder
        concentration, creator and mint authority and executable
        liquidity re-checked on Solana, then alerts you in
        the app and on Telegram if your account is linked, with
        the updated conclusion and blind spots. That log — fired,
        skipped, or gap, with measured values and Solana slot and
        measured pool liquidity on live checks — is what a
        signed-in watch rule keeps. It never buys, sells, swaps,
        blocks, or scores.
      </p>
      {specimen.withheld && (
        <div className="mt-5 border-t border-line pt-4">
          <p className="mb-2 text-sm leading-relaxed text-fg-muted">
            Counts below are from the stored JOB demo record of
            10 December 2026: 27 pools were found then and 1 was
            measured, leaving 26 unmeasured. A fresh check can find
            more pools, so its unmeasured count can differ.
            Missing-data entries in a report count missing fields
            across pools, not unmeasured pools, so that count will
            not match either unmeasured-pool number.
          </p>
          <WithheldLine
            withheld={specimen.withheld.withheld}
            why={specimen.withheld.why}
            alsoWithheld={specimen.withheld.also_withheld}
            wouldChange={specimen.withheld.would_change}
          />
        </div>
      )}
      <div className="mt-5 border-t border-line pt-4">
        <h3 className="text-base font-semibold">Evidence receipt</h3>
        <p className="mt-1 text-sm leading-relaxed text-fg-muted">
          This receipt is from the recorded JOB demo
          investigation of 10 December 2026, not from the
          3 December replay checks above. In that record the Solana
          slot and measured pool liquidity for replay checks were not
          recorded, so they are shown as absent — live checks record
          them where measured.
        </p>
        <div className="mt-2">
          <EvidenceReceipt
            investigationId={specimen.receipt.investigation_id}
            entries={RECEIPT_ENTRIES}
          />
        </div>
      </div>
    </section>
  );
}
