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

/** Compact USD for table cells ($53.8k, $131.9k, $6.24m). */
export function formatUsdCompact(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return UNKNOWN;
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return UNKNOWN;
  return `$${Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 2,
  }).format(n)}`;
}

export function formatPriceUsd(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return UNKNOWN;
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return UNKNOWN;
  if (n === 0) return "$0";
  if (n < 0.0001) return `$${n.toExponential(2)}`;
  return `$${n.toLocaleString("en-US", { maximumFractionDigits: 6 })}`;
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

export function solscanTxUrl(signature: string): string {
  return `https://solscan.io/tx/${signature}`;
}

export function solscanAccountUrl(address: string): string {
  return `https://solscan.io/account/${address}`;
}

export function solscanTokenUrl(mint: string): string {
  return `https://solscan.io/token/${mint}`;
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
