/** Display formatting. Missing data stays visibly unknown — never 0. */

export const UNKNOWN = "Unknown";

export function shortAddress(value: string | null | undefined, head = 6, tail = 6): string {
  if (!value) return UNKNOWN;
  if (value.length <= head + tail + 3) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

export function formatUsd(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return UNKNOWN;
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return UNKNOWN;
  return n.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  });
}

/**
 * Token price in USD. Sub-cent prices are the norm for long-tail
 * tokens, so formatUsd's 2-decimal currency rendering would show
 * "$0.00" for a real price — a missing-data lookalike. Mirrors
 * ReportView's observed-price precision: up to 8 decimals below
 * $1, 4 above, exponential below $0.0001. Missing stays Unknown.
 */
export function formatPriceUsd(
  value: string | number | null | undefined,
): string {
  if (value === null || value === undefined || value === "") return UNKNOWN;
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return UNKNOWN;
  if (n === 0) return "$0";
  if (Math.abs(n) < 0.0001) return `$${n.toExponential(2)}`;
  return `$${n.toLocaleString("en-US", {
    maximumFractionDigits: Math.abs(n) < 1 ? 8 : 4,
  })}`;
}

export function formatPct(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return UNKNOWN;
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return UNKNOWN;
  return `${n.toFixed(2)}%`;
}

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined) return UNKNOWN;
  return value.toLocaleString("en-US");
}

export function formatUtc(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").replace("Z", " UTC");
}

/** Short UTC timestamp for dense cells ("27 Oct 2026, 19:13 UTC") —
 *  additive helper (R-19). The full value stays in `title`. */
export function formatUtcShort(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return (
    d.toLocaleString("en-GB", {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: "UTC",
    }) + " UTC"
  );
}

/** "Generated 3 Dec 2026, 07:51 UTC" — the freshness label for a report. */
export function formatGeneratedAt(iso: string | null | undefined): string {
  if (!iso) return UNKNOWN;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: "UTC",
  }) + " UTC";
}

/** Middle-truncate a SHA-256 hash for display (settled decision D1):
 *  the full value stays available via copy / on request, never in the
 *  visible text. Short values pass through unchanged. */
export function truncateHash(
  value: string | null | undefined,
  head = 12,
  tail = 8,
): string {
  if (!value) return UNKNOWN;
  if (value.length <= head + tail + 3) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

/**
 * Boundary-liquidity figure qualified by its Route C classification
 * (display only — the engine's value and classification are
 * unchanged):
 * - EXACT (or unclassified): the figure as-is.
 * - APPROXIMATE: prefixed with ≈ — a defensible estimate, never an
 *   exact figure; a precise-looking dollar amount on its own would
 *   read as exact.
 * - UNAVAILABLE: "Unknown" — required evidence is missing or
 *   contradictory, so the number the engine computed is not a
 *   usable measurement and is never shown as one. (service.py sets
 *   boundary_liquidity_usd regardless of classification, so the
 *   figure must be withheld here, not merely badged.)
 */
export function formatBoundaryLiquidity(
  value: string | number | null | undefined,
  classification: string | null | undefined,
): string {
  if (classification === "UNAVAILABLE") return UNKNOWN;
  const formatted = formatUsd(value);
  if (formatted === UNKNOWN) return UNKNOWN;
  if (classification === "APPROXIMATE") return `≈${formatted}`;
  return formatted;
}

/** De-snake-case an engine classification-reason code into plain
 *  language ("missing_boundary_trade" → "Missing boundary trade").
 *  Mechanical rewording only — the reason itself is the engine's. */
export function humanizeReasonCode(code: string): string {
  const words = code.replace(/_/g, " ").trim().toLowerCase();
  if (!words) return code;
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** Unix-seconds timestamp (e.g. a Solana block time) as a UTC
 *  string, same style as formatUtc. */
export function formatUnixSeconds(
  value: number | null | undefined,
): string {
  if (value === null || value === undefined) return UNKNOWN;
  const d = new Date(value * 1000);
  if (Number.isNaN(d.getTime())) return UNKNOWN;
  return d.toISOString().replace("T", " ").replace("Z", " UTC");
}

export function solscanTxUrl(signature: string): string {
  return `https://solscan.io/tx/${signature}`;
}

export function solscanAccountUrl(address: string): string {
  return `https://solscan.io/account/${address}`;
}

/** Solscan block page for a Solana slot — the on-chain locator
 *  for a boundary measurement (BEI-2026-12-04-01). */
export function solscanBlockUrl(slot: number): string {
  return `https://solscan.io/block/${slot}`;
}

export function jupiterTokenUrl(mint: string): string {
  return `https://jup.ag/tokens/${mint}`;
}

/** Base58 Solana mint validation, mirroring the backend (32–44 chars). */
const B58 = new Set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz");

export function validateMint(mint: string): string | null {
  const text = mint.trim();
  if (!text) return "Enter a Solana token mint address.";
  if (text.length < 32 || text.length > 44)
    return `That address has ${text.length} characters; a Solana mint address is 32–44 characters.`;
  const bad = [...text].filter((c) => !B58.has(c));
  if (bad.length > 0)
    return "That address contains characters outside base58 — a mint address uses only base58 characters.";
  return null;
}
