/**
 * API client for the browser.
 *
 * Every call is same-origin (`/api/*`) and is rewritten server-side by
 * Next.js to the FastAPI backend (see next.config.ts). The browser
 * never calls the backend directly and no API base URL is inlined
 * into client code.
 *
 * Server components use `serverApiBase()` instead: they fetch the
 * backend directly with the server-side env var, because a server
 * fetch cannot go through the browser's same-origin rewrite.
 */
import type {
  AssistantResponse,
  Comparison,
  ComparisonList,
  HealthResponse,
  Investigation,
  InvestigationSummary,
  TranscriptResponse,
} from "./types";

export const API_INTERNAL_URL =
  process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";

async function parseError(res: Response): Promise<Error> {
  // Plain-language mapping only (audit §3): the HTTP status and
  // the backend's `detail`/`error` field are diagnostics, never
  // user-facing text — a raw status or exception used to reach
  // the user through every `catch (err) { setError(err.message) }`.
  // The status is logged to the console for debugging; call sites
  // render their own specific plain-language message.
  //
  // One exception, by design: a 503 from the backend carries a
  // deliberately plain-language, user-facing `detail` (see
  // backend/main.py `_store_503` — "The investigation store is
  // unavailable right now. Please try again shortly."). It is the
  // backend's own retryable-outage message, not a diagnostic, so
  // it is surfaced verbatim and flagged with `storeUnavailable`
  // for call sites to prefer over their generic text. Every other
  // status keeps the generic message and the body is not read.
  if (typeof console !== "undefined") {
    console.warn("Tailproof request failed", res.status, res.url);
  }
  if (res.status === 503) {
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail.trim()) {
        const err = new Error(body.detail) as Error & {
          storeUnavailable?: boolean;
        };
        err.storeUnavailable = true;
        return err;
      }
    } catch {
      // Unreadable body: fall through to the generic message.
    }
  }
  return new Error("That request couldn't be completed. Try again.");
}

/** True when `err` is a backend 503 surfaced by `parseError`. */
export function isStoreUnavailableError(err: unknown): err is Error {
  return (
    err instanceof Error &&
    (err as Error & { storeUnavailable?: boolean }).storeUnavailable ===
      true
  );
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) throw await parseError(res);
  return (await res.json()) as T;
}

/** Backend health, including live CoinGecko usage (or unavailable). */
export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch("/api/health", { cache: "no-store" });
  return json<HealthResponse>(res);
}

/** Start an investigation. Returns 202 with the investigation id. */
export async function startInvestigation(
  mint: string,
  pool?: string | null,
): Promise<{ investigation_id: string; status: string }> {
  const res = await fetch("/api/investigate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mint, pool: pool ?? null }),
  });
  return json(res);
}

export async function fetchInvestigation(id: string): Promise<Investigation> {
  const res = await fetch(`/api/investigations/${encodeURIComponent(id)}`, {
    cache: "no-store",
  });
  return json<Investigation>(res);
}

export async function fetchRecentInvestigations(
  limit = 20,
): Promise<InvestigationSummary[]> {
  const res = await fetch(`/api/investigations?limit=${limit}`, {
    cache: "no-store",
  });
  return json<InvestigationSummary[]>(res);
}

/**
 * /compare (Phase E, compare-design §5): create a comparison from
 * two completed investigation ids. 400 when either id is not a
 * completed investigation — parseError turns that into the generic
 * plain-language message; the call site renders its own specific
 * text for a non-completed slot.
 *
 * The Tier 1 backend wraps every comparison response in the shared
 * {data, meta} envelope (roadmap 1.3); unwrap `data` here so the
 * view only ever sees the record. A bare record is still accepted,
 * so a local mock stub without the envelope keeps working.
 */
export async function createComparison(
  investigationAId: string,
  investigationBId: string,
): Promise<Comparison> {
  const res = await fetch("/api/comparisons", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      investigation_a_id: investigationAId,
      investigation_b_id: investigationBId,
    }),
  });
  return unwrapComparison(await json<unknown>(res));
}

/** Retrieve a stored comparison by id. */
export async function fetchComparison(id: string): Promise<Comparison> {
  const res = await fetch(`/api/comparisons/${encodeURIComponent(id)}`, {
    cache: "no-store",
  });
  return unwrapComparison(await json<unknown>(res));
}

/**
 * Tier 1: recent stored comparisons, newest first (default limit
 * 20). Envelope-unwrapped like fetchComparison; a bare array is
 * also accepted. Stored reports only — no live calls, no
 * re-investigation.
 */
export async function listComparisons(limit = 20): Promise<ComparisonList> {
  const res = await fetch(`/api/comparisons?limit=${limit}`, {
    cache: "no-store",
  });
  return unwrapComparisonList(await json<unknown>(res));
}

function unwrapComparisonList(body: unknown): ComparisonList {
  if (
    body !== null &&
    typeof body === "object" &&
    "data" in body &&
    Array.isArray((body as { data: unknown }).data)
  ) {
    return (body as { data: ComparisonList }).data;
  }
  if (Array.isArray(body)) return body as ComparisonList;
  return [];
}

function unwrapComparison(body: unknown): Comparison {
  if (
    body !== null &&
    typeof body === "object" &&
    "data" in body &&
    (body as { data: unknown }).data !== null &&
    typeof (body as { data: unknown }).data === "object"
  ) {
    return (body as { data: Comparison }).data;
  }
  return body as Comparison;
}

export async function sendAssistantMessage(body: {
  session_id?: string | null;
  message: string;
  mint?: string | null;
  investigation_id?: string | null;
  /** D7 only: re-ask the previous question — the backend supersedes
   *  the old assistant entry instead of appending a duplicate user
   *  entry. Silently ignored on a backend without D7. */
  retry?: boolean;
}): Promise<AssistantResponse> {
  const res = await fetch("/api/assistant", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return json<AssistantResponse>(res);
}

/**
 * D7 transcript restore: the stored turns for one investigation, in
 * server seq order (see lib/types.ts). 404 means the backend has no
 * D7 endpoint (or an unknown id) — the caller keeps the localStorage
 * transcript as fallback instead of treating it as an error.
 * `entries: []` is an honest empty state, not an error.
 */
export async function fetchTranscript(
  investigationId: string,
): Promise<TranscriptResponse> {
  const res = await fetch(
    `/api/investigations/${encodeURIComponent(investigationId)}/transcript`,
    { cache: "no-store" },
  );
  return json<TranscriptResponse>(res);
}

/** Server-side only: absolute backend base for server components. */
export function serverApiBase(): string {
  return API_INTERNAL_URL.replace(/\/$/, "");
}

export async function fetchHealthServer(): Promise<HealthResponse | null> {
  try {
    const res = await fetch(`${serverApiBase()}/health`, {
      cache: "no-store",
    });
    if (!res.ok) return null;
    return (await res.json()) as HealthResponse;
  } catch {
    return null;
  }
}

export async function fetchRecentServer(
  limit = 10,
): Promise<{
  items: InvestigationSummary[] | null;
  /** Backend 503 detail when the store is down, else null. */
  unavailableDetail: string | null;
}> {
  try {
    const res = await fetch(
      `${serverApiBase()}/api/investigations?limit=${limit}`,
      { cache: "no-store" },
    );
    if (!res.ok) {
      // A 503 carries the backend's plain-language outage message
      // (see parseError); surface it instead of the generic text.
      if (res.status === 503) {
        try {
          const body = (await res.json()) as { detail?: unknown };
          if (typeof body.detail === "string" && body.detail.trim()) {
            return { items: null, unavailableDetail: body.detail };
          }
        } catch {
          // Fall through to the generic unavailable state.
        }
      }
      return { items: null, unavailableDetail: null };
    }
    return {
      items: (await res.json()) as InvestigationSummary[],
      unavailableDetail: null,
    };
  } catch {
    return { items: null, unavailableDetail: null };
  }
}
