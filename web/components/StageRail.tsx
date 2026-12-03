import Link from "next/link";
import { cn } from "@/lib/utils";

/**
 * The seven-stage investigation spine — one investigation, one
 * fixed spine: mint → identity → result → market → pools →
 * liquidity → evidence → report. (Reference synthesis §2.)
 *
 * On an investigation page the stages are anchor links into the
 * report; on the home page the same spine is shown as the workflow
 * outline, so the reader always sees where an investigation goes
 * before starting one. The current stage is the one the reader is
 * looking at — the rail never claims a stage the engine has not
 * reached; while an investigation is running the stages below the
 * report are simply not linked yet.
 */
export const STAGES = [
  { n: 1, id: "identity", label: "Token identity", note: "Mint, name, confidence" },
  { n: 2, id: "findings", label: "Result & confidence", note: "What the evidence establishes" },
  { n: 3, id: "market", label: "Market activity", note: "Price, volume, coverage" },
  { n: 4, id: "pools", label: "Pool intelligence", note: "Discovered pools, measurability" },
  { n: 5, id: "liquidity", label: "Liquidity findings", note: "Boundary measurement" },
  { n: 6, id: "evidence", label: "Evidence & verification", note: "Transactions, hashes, files" },
  { n: 7, id: "unknowns", label: "Unknowns & limits", note: "What is not established" },
] as const;

export function StageRail({
  investigationId,
  activeStage,
}: {
  investigationId: string | null;
  activeStage?: string | null;
}) {
  return (
    <nav aria-label="Investigation stages" className="px-4">
      <p className="px-2 text-[11px] font-semibold uppercase tracking-widest text-fg-faint">
        Investigation
      </p>
      <ol className="mt-3 space-y-0.5">
        {STAGES.map((stage) => {
          const active = activeStage === stage.id;
          const inner = (
            <>
              <span
                aria-hidden
                className={cn(
                  "flex size-6 shrink-0 items-center justify-center rounded-full border font-mono text-[11px] tabular-nums",
                  active
                    ? "border-accent bg-accent text-accent-ink"
                    : "border-line-strong bg-surface text-fg-muted",
                )}
              >
                {stage.n}
              </span>
              <span className="min-w-0">
                <span
                  className={cn(
                    "block truncate text-[13px] leading-tight",
                    active ? "font-semibold text-fg" : "text-fg-muted",
                  )}
                >
                  {stage.label}
                </span>
                <span className="block truncate text-[11px] leading-tight text-fg-faint">
                  {stage.note}
                </span>
              </span>
            </>
          );
          const cls =
            "flex items-start gap-2.5 rounded-md px-2 py-2 text-left transition-colors hover:bg-surface-2";
          return (
            <li key={stage.id}>
              {investigationId ? (
                <Link
                  href={`/investigations/${investigationId}#${stage.id}`}
                  aria-current={active ? "step" : undefined}
                  className={cls}
                >
                  {inner}
                </Link>
              ) : (
                <span className={cls} aria-current={active ? "step" : undefined}>
                  {inner}
                </span>
              )}
            </li>
          );
        })}
      </ol>
      <p className="mt-4 px-2 text-[11px] leading-relaxed text-fg-faint">
        One investigation, one spine. Every stage reads from the same
        report — selecting a pool re-points market, liquidity and
        evidence together.
      </p>
    </nav>
  );
}
