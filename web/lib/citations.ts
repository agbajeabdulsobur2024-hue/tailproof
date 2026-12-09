/**
 * Raw-payload citations (insight 05).
 *
 * The backend resolves every evidence ref in an investigation to
 * a citation: the stored payload file (endpoint URL, UTC
 * timestamp, raw JSON excerpt, sha256) or — when no payload was
 * stored — a `missing` citation that says so. This module is the
 * typed client for that endpoint plus the pure ref parser. It
 * invents nothing: every field comes from the backend response.
 */

/** One citation as served by GET /api/investigations/{id}/citations. */
export interface RawPayloadCitationData {
  filename: string;
  sha256: string | null;
  timestamp_utc: string | null;
  label: string | null;
  note: string | null;
  size_bytes: number | null;
  /** CoinGecko endpoint URL when the payload records one; null
   *  for on-chain artifacts (see `source`). */
  endpoint_url: string | null;
  /** Retrieval method as recorded (e.g. "Solana RPC
   *  getSignaturesForAddress", "CoinGecko"). */
  source: string | null;
  excerpt: {
    text: string;
    truncated: boolean;
    total_chars: number;
  } | null;
  status: "resolved" | "missing" | "missing_file" | "hash_mismatch";
  /** Why a non-resolved citation is not resolved; null when resolved. */
  reason: string | null;
  /** The original ref string, only on `missing` citations. */
  ref?: string | null;
}

export type CitationStatus = RawPayloadCitationData["status"];

/**
 * `(filename, sha256)` from an evidence-ref string
 * ("evidence <file> sha256 <hash>"), or null for other ref forms
 * ("boundary tx …", "pool …"). Pure — no fetch, no store.
 */
export function parseEvidenceRef(
  ref: string,
): { filename: string; sha256: string } | null {
  if (typeof ref !== "string") return null;
  const match = ref.match(/evidence\s+(\S+)\s+sha256\s+([0-9a-fA-F]{64})/);
  if (!match) return null;
  return { filename: match[1], sha256: match[2] };
}

/** Same-origin API URL for the raw payload bytes (opens raw JSON). */
export function rawPayloadApiUrl(
  investigationId: string,
  filename: string,
): string {
  return `/api/investigations/${encodeURIComponent(investigationId)}/evidence/${encodeURIComponent(filename)}`;
}

/** In-app viewer URL for the raw payload. */
export function rawPayloadPageUrl(
  investigationId: string,
  filename: string,
): string {
  return `/investigations/${encodeURIComponent(investigationId)}/evidence/${encodeURIComponent(filename)}`;
}

/** Anchor id for a citation row (scroll target `#evidence-<file>`). */
export function citationAnchorId(filename: string): string {
  return `evidence-${filename}`;
}

function isCitation(value: unknown): value is RawPayloadCitationData {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.filename === "string" &&
    typeof record.status === "string" &&
    ["resolved", "missing", "missing_file", "hash_mismatch"].includes(
      record.status,
    )
  );
}

/**
 * Fetch the resolved citations for one investigation (same-origin
 * `/api/*`, rewritten server-side to the backend — the browser
 * never calls the backend directly). Returns the bare list the
 * backend serves, including `missing` citations: a claim whose
 * payload was never stored is reported, never dropped.
 */
export async function fetchInvestigationCitations(
  investigationId: string,
): Promise<RawPayloadCitationData[]> {
  const res = await fetch(
    `/api/investigations/${encodeURIComponent(investigationId)}/citations`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(
      `Citations request failed with status ${res.status}`,
    );
  }
  const body: unknown = await res.json();
  if (!Array.isArray(body) || !body.every(isCitation)) {
    throw new Error("Citations response was not a citation list");
  }
  return body;
}
