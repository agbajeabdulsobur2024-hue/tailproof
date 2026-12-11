/**
 * compareLink.ts — the shareable /compare deep link.
 *
 * The link needs the page origin, which only exists in the
 * browser. Reading `window.location.origin` during render made
 * the first client render differ from the server render (server:
 * no origin, no copy-link row; client: origin, copy-link row),
 * which is React hydration error #418 on /compare?a=&b=.
 *
 * The component therefore reads the origin through
 * useSyncExternalStore with an empty server snapshot: hydration
 * renders exactly what the server rendered (no link), then React
 * re-renders with the real origin and the copy-link row appears.
 * This helper is the pure part: no origin (server / pre-hydration)
 * or a missing slot yields no link, never a partial one.
 */
export function buildCompareUrl(
  origin: string,
  aId: string | null,
  bId: string | null,
): string {
  if (!origin || !aId || !bId) return "";
  return `${origin}/compare?a=${encodeURIComponent(aId)}&b=${encodeURIComponent(bId)}`;
}
