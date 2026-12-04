/**
 * Regression guard — D1 (4 Dec 2026).
 *
 * `fetchRecentServer` returns `{ items, unavailableDetail }` — an
 * object, never an array and never null. The sibling checkout's
 * working tree regressed by treating the result as an array
 * (`const items = await fetchRecentServer(100); if (items === null)`):
 * the null check never fires, the 503 detail is dropped, and an
 * object is passed where `InvestigationSummary[]` is expected.
 * This branch's history page (`app/history/page.tsx`) destructures
 * the object correctly; this file exists so `tsc` and `next build`
 * FAIL if the shape is ever mis-handled again.
 *
 * This file is never imported at runtime — it is type-checked only
 * (tsconfig includes `**\/*.ts`). Do not delete it without a
 * replacement guard, and do not weaken the assertions below to
 * make a red build green: fix the call site instead.
 */
import { fetchRecentServer } from "./api";
import type { InvestigationSummary } from "./types";

type RecentResult = Awaited<ReturnType<typeof fetchRecentServer>>;

type Expect<T extends true> = T;
type Equal<X, Y> =
  (<T>() => T extends X ? 1 : 2) extends <T>() => T extends Y ? 1 : 2
    ? true
    : false;

// 1. The result is exactly the object { items, unavailableDetail }.
type _ShapeIsObject = Expect<
  Equal<
    RecentResult,
    { items: InvestigationSummary[] | null; unavailableDetail: string | null }
  >
>;

// 2. The result is NOT an array: any code treating it as one must
//    fail type-checking.
type _ShapeIsNotArray = Expect<
  RecentResult extends readonly unknown[] ? false : true
>;

// 3. The correct call-site handling, mirroring
//    app/history/page.tsx: destructure the object; the null check
//    is on `items`, never on the result itself — and the 503 detail
//    is read, not dropped.
async function _correctHandling(): Promise<InvestigationSummary[] | null> {
  const { items, unavailableDetail } = await fetchRecentServer(100);
  const _detail: string | null = unavailableDetail;
  void _detail;
  if (items === null) return null;
  const _rows: InvestigationSummary[] = items;
  return _rows;
}

export type { _ShapeIsObject, _ShapeIsNotArray };
export { _correctHandling };
