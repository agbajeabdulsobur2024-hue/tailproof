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
  HealthResponse,
  Investigation,
  InvestigationSummary,
} from "./types";

export const API_INTERNAL_URL =
  process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";

async function parseError(res: Response): Promise<Error> {
  // Plain-language mapping only (audit §3): the HTTP status and
  // the backend's `detail`/`error` field are diagnostics, never
  // user-facing text — a raw status or exception used to reach
  // the user through every `catch (err) { setError(err.message) }`.
  // The status is logged to the console for debugging; call sites
  // render their own specific plain-language message. The body is
  // not read: nothing in it is shown to the user.
  if (typeof console !== "undefined") {
    console.warn("Tailproof request failed", res.status, res.url);
  }
  return new Error("That request couldn't be completed. Try again.");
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

export async function sendAssistantMessage(body: {
  session_id?: string | null;
  message: string;
  mint?: string | null;
  investigation_id?: string | null;
}): Promise<AssistantResponse> {
  const res = await fetch("/api/assistant", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return json<AssistantResponse>(res);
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
): Promise<InvestigationSummary[] | null> {
  try {
    const res = await fetch(
      `${serverApiBase()}/api/investigations?limit=${limit}`,
      { cache: "no-store" },
    );
    if (!res.ok) return null;
    return (await res.json()) as InvestigationSummary[];
  } catch {
    return null;
  }
}
