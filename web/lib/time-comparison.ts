/**
 * Time comparison (insight lane 6) — frontend contract for the
 * "what changed since" record built by backend/time_comparison.py.
 *
 * The backend endpoint is NOT wired in this lane: backend/main.py
 * is owned by another in-flight lane, so the merge coordinator
 * wires `GET /api/time-comparison?mint=...` onto
 * `build_time_comparison_for_mint` (same envelope shape as the
 * comparison endpoints). This file is the client side of that
 * contract: the record types, and the fetch the mounting page
 * calls. It follows web/lib/api.ts's conventions (same-origin
 * `/api/*` fetch, `{data, meta}` envelope unwrapped here, bare
 * record accepted) without editing api.ts.
 *
 * Values are the backend's display strings/numbers, or null when
 * the figure was not measured in that run — a missing value is
 * never zero and the view must say so (see TimeComparisonView).
 */
import type { Comparability } from "./types";

export type TimeComparisonDifference =
  | "higher"
  | "lower"
  | "equal"
  | "different"
  | "not-comparable"
  | null;

/** One field row of a time comparison (backend/time_comparison.py). */
export interface TimeComparisonRow {
  field: string;
  label: string;
  value_first: string | number | null;
  value_latest: string | number | null;
  /** When each value was measured (run time, or the figure's own
   *  observed_at for census / current-liquidity figures). Null on
   *  the side that did not measure the figure. */
  measured_at_first: string | null;
  measured_at_latest: string | null;
  comparable: Comparability;
  comparability_reason: string | null;
  classification_first: string | null;
  classification_latest: string | null;
  /** Describes the FIRST value relative to the latest (the Tier 1
   *  convention): "higher" means the first run's figure was the
   *  higher one. Null unless comparable is "yes". */
  difference: TimeComparisonDifference;
  /** "first" / "latest" when the figure was measured in one run
   *  and not the other; null otherwise. */
  not_measured_in: "first" | "latest" | null;
}

/** One slot: the investigation behind a column. */
export interface TimeComparisonSlot {
  label: "first" | "latest";
  investigation_id: string;
  mint: string | null;
  name: string | null;
  symbol: string | null;
  created_at: string | null;
  generated_at_utc: string | null;
  duration_s: number | null;
  coingecko_calls_this_run: number | null;
}

/** A time-comparison record (backend/time_comparison.py). */
export interface TimeComparison {
  time_comparison_id: string;
  mint: string;
  first_investigation_id: string;
  latest_investigation_id: string;
  first: TimeComparisonSlot;
  latest: TimeComparisonSlot;
  gap_hours: number | null;
  basis: string;
  status: "complete";
  field_comparisons: TimeComparisonRow[];
  difference_summary: string | null;
  created_at: string | null;
  updated_at: string | null;
}

function unwrapTimeComparison(body: unknown): TimeComparison {
  if (
    body !== null &&
    typeof body === "object" &&
    "data" in body &&
    (body as { data: unknown }).data !== null &&
    typeof (body as { data: unknown }).data === "object"
  ) {
    return (body as { data: TimeComparison }).data;
  }
  return body as TimeComparison;
}

/**
 * Fetch the stored first-vs-latest comparison for a mint.
 *
 * Endpoint to be wired by the merge coordinator (see the header
 * comment). Throws a plain Error on a non-OK response; call sites
 * render their own plain-language message, never the status.
 */
export async function fetchTimeComparison(
  mint: string,
): Promise<TimeComparison> {
  const res = await fetch(
    `/api/time-comparison?mint=${encodeURIComponent(mint)}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(
      "The time comparison for this token is unavailable right now.",
    );
  }
  return unwrapTimeComparison(await res.json());
}
