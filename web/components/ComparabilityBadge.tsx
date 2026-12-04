/**
 * Comparability badge (Screen D, compare-design §6): one field row's
 * comparability — comparable / partial / not comparable — with the
 * reason one tap away (a native <details>, no JS state).
 *
 * Colour roles follow the Analytical Terminal tokens and nothing
 * else: "partial" wears the PARTIAL/cap marker (warn); "not
 * comparable" wears the UNKNOWN grey — it is an absence of a
 * like-for-like measurement, not a failure; "comparable" is plain
 * foreground with a strong border. No green, no tick, no judgement:
 * comparability is a property of the measurement, not a verdict
 * on either token.
 */
import type { Comparability } from "@/lib/types";
import { cn } from "@/lib/utils";

const LABEL: Record<Comparability, string> = {
  yes: "Comparable",
  partial: "Partially comparable",
  no: "Not comparable",
};

export function ComparabilityBadge({
  comparable,
  reason,
}: {
  comparable: Comparability;
  reason: string | null;
}) {
  const label = LABEL[comparable] ?? "Not comparable";
  const body = reason?.trim()
    ? reason
    : comparable === "yes"
      ? "Both values were measured the same way over a compatible window with compatible coverage."
      : "No reason was recorded for this field.";
  return (
    <details className="group">
      <summary
        className={cn(
          "inline-flex cursor-pointer list-none touch-manipulation items-center border px-2 py-1 font-mono text-[11px] font-semibold tracking-wider uppercase select-none marker:hidden",
          comparable === "yes" &&
            "border-line-strong text-fg",
          comparable === "partial" &&
            "border-warn/50 text-warn",
          comparable === "no" && "border-line-strong text-unknown",
        )}
        aria-label={`${label}. Tap for the reason.`}
      >
        {label}
        <span aria-hidden className="ml-1.5 text-fg-faint transition-transform group-open:rotate-90">
          ›
        </span>
      </summary>
      <p className="mt-2 text-xs leading-relaxed text-fg-muted">{body}</p>
    </details>
  );
}
