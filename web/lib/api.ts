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
  AgentTask,
  AssistantResponse,
  AssistantTurn,
  Comparison,
  ComparisonList,
  Investigation,
  InvestigationSummary,
  MonitorEvent,
  MonitorObservation,
  MonitorSubscription,
  WatchCheckLogEntry,
  WatchRulePreview,
  TaskProgress,
  TranscriptResponse,
} from "./types";
import { getAuthSessionId } from "./persistence";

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
          status?: number;
        };
        err.storeUnavailable = true;
        err.status = res.status;
        return err;
      }
    } catch {
      // Unreadable body: fall through to the generic message.
    }
  }
  const err = new Error(
    "That request couldn't be completed. Try again.",
  ) as Error & { status?: number };
  // The status is a diagnostic, never user-facing text — but call
  // sites need it to choose the right plain-language state (a 401/403
  // from the decision-6 gate is a gated state, not a failure).
  err.status = res.status;
  return err;
}

/** True when `err` is a backend 503 surfaced by `parseError`. */
export function isStoreUnavailableError(err: unknown): err is Error {
  return (
    err instanceof Error &&
    (err as Error & { storeUnavailable?: boolean }).storeUnavailable ===
      true
  );
}

/** True when `err` is a 401/403 from the backend — the decision-6
 *  default deny: the public surface is disabled on the deployment,
 *  or the caller holds no valid bearer key. Call sites render the
 *  gated state (sign-in required), never the raw status. */
export function isAuthDeniedError(err: unknown): err is Error {
  return (
    err instanceof Error &&
    ((err as Error & { status?: number }).status === 401 ||
      (err as Error & { status?: number }).status === 403)
  );
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) throw await parseError(res);
  return (await res.json()) as T;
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

/** Retrieve a stored comparison by id. Restored at the F1/F4 merge:
 *  F1's D9 removal dropped this with zero callers, but compare deep
 *  links (GET /api/comparisons/{id}) need it — it is the only
 *  D9 removal reverted. */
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
  /** Product-wide presentation mode: wording only, never evidence. */
  audience_mode?: "beginner" | "professional";
}): Promise<AssistantResponse> {
  const res = await fetch("/api/assistant", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return json<AssistantResponse>(res);
}

/**
 * PR 2 (B1): start a token investigation through the agent
 * runtime — the mint journey's entry point. The objective is
 * submitted as an async assistant turn (`async_turn: true`),
 * which the backend routes through the existing task path
 * (route_assistant_turn §2 → submit_objective → the agent
 * runtime; the agent's `investigate_token` starts the engine —
 * no second investigation system). Returns 202 with the turn
 * stub immediately; the turn is polled at
 * GET /api/assistant/turns/{turn_id} (see fetchAssistantTurn).
 * The turn poll carries the linked task's live progress and,
 * once the agent starts the engine, the investigation id.
 *
 * The objective (when the caller supplies one) IS the message
 * sent to POST /api/assistant, so the runtime interprets it as
 * the investigation objective (backend/agent_objective.py:
 * the `mint` field identifies the token; the message is the
 * objective, request-aware criteria included). With no
 * objective, the canned `Investigate <mint>` is sent, exactly
 * as before.
 *
 * Idempotency: a caller-supplied key is sent as the
 * `Idempotency-Key` header, so a re-sent submit returns the
 * original turn instead of starting a duplicate task.
 */
export async function startAgentInvestigation(
  mint: string,
  opts: { idempotencyKey?: string; objective?: string } = {},
): Promise<AssistantTurn> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (opts.idempotencyKey) {
    headers["Idempotency-Key"] = opts.idempotencyKey;
  }
  const objective = opts.objective?.trim();
  const res = await fetch("/api/assistant", {
    method: "POST",
    headers,
    body: JSON.stringify({
      message: objective ? objective : `Investigate ${mint}`,
      mint,
      async_turn: true,
    }),
  });
  return json<AssistantTurn>(res);
}

/** PR 2 (B3–B6): poll one async turn. Pure read of the
 *  persisted turn task — polling never re-executes anything.
 *  The view carries the linked investigation task's live
 *  progress (`linked_task`) once the turn started one. */
export async function fetchAssistantTurn(
  turnId: string,
): Promise<AssistantTurn> {
  const res = await fetch(
    `/api/assistant/turns/${encodeURIComponent(turnId)}`,
    { cache: "no-store" },
  );
  return json<AssistantTurn>(res);
}

/** PR 2 (reload recovery): list a session's async turns,
 *  newest first — used when the client kept the session id but
 *  lost the turn id. `session_id` is required by the backend. */
export async function listAssistantTurns(
  sessionId: string,
  limit = 20,
): Promise<{ session_id: string; turns: AssistantTurn[] }> {
  const res = await fetch(
    `/api/assistant/turns?session_id=${encodeURIComponent(sessionId)}&limit=${limit}`,
    { cache: "no-store" },
  );
  return json<{ session_id: string; turns: AssistantTurn[] }>(res);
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

/**
 * WS6 — typed client for the authenticated public API
 * (POST/GET /api/tasks, /api/subscriptions, /api/events) and the
 * shared {data, meta} envelope (backend/response_contract.py).
 *
 * These routes are decision-6 gated: the public surface must be
 * explicitly enabled on the deployment AND the caller must present
 * a credential — a valid bearer key (`apiKey`, external
 * integrations) or the authenticated OIDC web session. The web UI
 * holds no key; it sends the stored Auth0 session id as the
 * `X-Session-Id` header, which the backend resolves server-side to
 * the tenant (backend/main.py `_session_principal` — only a
 * session whose tenant_id was set by the validated OIDC callback
 * authenticates). With neither credential the backend denies the
 * call (401/403) and call sites render the honest gated state —
 * the client never invents a credential. `unwrapEnvelope` accepts
 * a bare record too, so a local mock stub without the envelope
 * keeps working.
 */
function publicHeaders(apiKey?: string | null): Record<string, string> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (apiKey) {
    headers["Authorization"] = `Bearer ${apiKey}`;
  } else {
    // Signed-in web session (11 Dec 2026 defect fix): without this
    // header a signed-in browser was denied exactly like a
    // signed-out one, so /monitoring rendered its gated panel
    // under a "Signed in" header. An API key takes precedence
    // when both exist, mirroring the backend.
    const sessionId = getAuthSessionId();
    if (sessionId) headers["X-Session-Id"] = sessionId;
  }
  return headers;
}

function unwrapEnvelope<T>(body: unknown): T {
  if (
    body !== null &&
    typeof body === "object" &&
    "data" in body &&
    (body as { data: unknown }).data !== null &&
    typeof (body as { data: unknown }).data === "object"
  ) {
    return (body as { data: T }).data;
  }
  return body as T;
}

async function publicJson<T>(
  path: string,
  apiKey: string | null | undefined,
  init?: RequestInit,
): Promise<T> {
  const res = await fetch(path, {
    cache: "no-store",
    ...init,
    headers: { ...publicHeaders(apiKey), ...(init?.headers ?? {}) },
  });
  return unwrapEnvelope<T>(await json<unknown>(res));
}

export async function createTask(
  objective: string,
  opts: { apiKey?: string | null; idempotencyKey?: string } = {},
): Promise<AgentTask> {
  const headers: Record<string, string> = {};
  if (opts.idempotencyKey) {
    headers["Idempotency-Key"] = opts.idempotencyKey;
  }
  return publicJson<AgentTask>("/api/tasks", opts.apiKey, {
    method: "POST",
    headers,
    body: JSON.stringify({ objective }),
  });
}

export async function listTasks(
  apiKey?: string | null,
  opts: { limit?: number; state?: string } = {},
): Promise<AgentTask[]> {
  const query = new URLSearchParams();
  if (opts.limit) query.set("limit", String(opts.limit));
  if (opts.state) query.set("state", opts.state);
  const suffix = query.toString();
  return publicJson<AgentTask[]>(
    `/api/tasks${suffix ? `?${suffix}` : ""}`,
    apiKey,
  );
}

export async function fetchTask(
  taskId: string,
  apiKey?: string | null,
): Promise<AgentTask> {
  return publicJson<AgentTask>(
    `/api/tasks/${encodeURIComponent(taskId)}`,
    apiKey,
  );
}

export async function fetchTaskProgress(
  taskId: string,
  apiKey?: string | null,
): Promise<TaskProgress> {
  return publicJson<TaskProgress>(
    `/api/tasks/${encodeURIComponent(taskId)}/progress`,
    apiKey,
  );
}

export async function fetchTaskResult(
  taskId: string,
  apiKey?: string | null,
): Promise<{ task_id: string; state: string; result: unknown }> {
  return publicJson<{ task_id: string; state: string; result: unknown }>(
    `/api/tasks/${encodeURIComponent(taskId)}/result`,
    apiKey,
  );
}

export async function fetchTaskEvidence(
  taskId: string,
  apiKey?: string | null,
): Promise<{
  task_id: string;
  investigation_id: string | null;
  evidence_refs: string[];
  evidence_entries: unknown[];
  classification: unknown;
}> {
  return publicJson<{
    task_id: string;
    investigation_id: string | null;
    evidence_refs: string[];
    evidence_entries: unknown[];
    classification: unknown;
  }>(`/api/tasks/${encodeURIComponent(taskId)}/evidence`, apiKey);
}

export async function continueTask(
  taskId: string,
  apiKey?: string | null,
): Promise<AgentTask> {
  return publicJson<AgentTask>(
    `/api/tasks/${encodeURIComponent(taskId)}/continue`,
    apiKey,
    { method: "POST" },
  );
}

export async function cancelTask(
  taskId: string,
  apiKey?: string | null,
): Promise<AgentTask> {
  return publicJson<AgentTask>(
    `/api/tasks/${encodeURIComponent(taskId)}/cancel`,
    apiKey,
    { method: "POST" },
  );
}

export interface CreateSubscriptionBody {
  mint: string;
  pool?: string | null;
  objective?: string;
  conditions: { type: string; threshold_pct?: number }[];
  cadence_seconds?: number;
  cooldown_seconds?: number;
}

/** Autonomous watch rules (13 Dec 2026): plain words → strict
 *  preview → confirm. Preview creates nothing; create starts the
 *  bounded autonomous checks on the existing monitoring engine. */
export async function previewWatchRule(
  ruleText: string,
  apiKey?: string | null,
): Promise<WatchRulePreview> {
  // A 422 here carries the backend's deliberate plain-language
  // refusal (unsupported words are refused, never guessed) — the
  // user must see why, so this call reads that detail verbatim.
  const res = await fetch("/api/watch-rules/preview", {
    cache: "no-store",
    method: "POST",
    headers: publicHeaders(apiKey),
    body: JSON.stringify({ rule_text: ruleText }),
  });
  if (!res.ok) {
    if (res.status === 422) {
      try {
        const body = (await res.json()) as { detail?: unknown };
        if (typeof body.detail === "string" && body.detail.trim()) {
          throw new Error(body.detail);
        }
      } catch (err) {
        if (err instanceof Error && err.message) throw err;
      }
    }
    throw await parseError(res);
  }
  return unwrapEnvelope<WatchRulePreview>(await res.json());
}

export async function createWatchRule(
  mint: string,
  ruleText: string,
  apiKey?: string | null,
  opts: {
    idempotencyKey?: string;
    previewExpiresAt?: string;
  } = {},
): Promise<MonitorSubscription> {
  return publicJson<MonitorSubscription>("/api/watch-rules", apiKey, {
    method: "POST",
    body: JSON.stringify({
      mint,
      rule_text: ruleText,
      idempotency_key: opts.idempotencyKey,
      preview_expires_at: opts.previewExpiresAt,
    }),
  });
}

export async function fetchCheckLog(
  subscriptionId: string,
  apiKey?: string | null,
): Promise<WatchCheckLogEntry[]> {
  return publicJson<WatchCheckLogEntry[]>(
    `/api/subscriptions/${encodeURIComponent(subscriptionId)}/check-log`,
    apiKey,
  );
}

export async function createSubscription(
  body: CreateSubscriptionBody,
  apiKey?: string | null,
): Promise<MonitorSubscription> {
  return publicJson<MonitorSubscription>("/api/subscriptions", apiKey, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/**
 * Create with reconcile-on-ambiguous-outcome (11 Dec 2026 live
 * defect): the backend collects the baseline inline before it
 * persists or responds (backend/monitor_service.py
 * `create_subscription` → `collector.collect`, bounded at 300 s),
 * while the Next.js /api/* rewrite proxy destroys the upstream
 * socket at 120 s (web/next.config.ts `proxyTimeout`). A baseline
 * slower than the proxy therefore fails in the browser — 500 /
 * network error — while the backend keeps going and persists the
 * subscription. Reporting that as "couldn't be created, try
 * again" is false and invites a duplicate.
 *
 * So: a definite rejection (4xx — validation, auth, rate limit:
 * nothing was created) throws immediately, exactly as before. An
 * ambiguous outcome (network failure, or any 5xx from the proxy /
 * gateway / backend) is NOT reported as failure until the list
 * has been polled for a NEW subscription matching the exact
 * request — the subscription is only persisted once the baseline
 * finishes, so the poll window must cover the collector's
 * remaining bound after the proxy kill (300 s − 120 s, plus
 * persist margin). Found → success (`reconciled: true`), with
 * exactly one POST ever sent, so no duplicate. Not found after
 * the full window → the original error, flagged
 * `ambiguousUnresolved`, so the call site can say it couldn't
 * confirm and to check the list before retrying — never a plain
 * "try again" for a creation that may have succeeded.
 */
export interface CreateSubscriptionResult {
  subscription: MonitorSubscription;
  /** True when the create response was lost but the persisted
   *  subscription was found by polling the list. */
  reconciled: boolean;
}

/** True when a create's outcome could not be confirmed either
 *  way (see createSubscriptionReconciled). */
export function isUnresolvedCreateError(err: unknown): boolean {
  return (
    err instanceof Error &&
    (err as Error & { ambiguousUnresolved?: boolean })
      .ambiguousUnresolved === true
  );
}

function matchesCreateRequest(
  sub: MonitorSubscription,
  body: CreateSubscriptionBody,
): boolean {
  if (sub.mint !== body.mint) return false;
  if ((sub.pool ?? null) !== (body.pool ?? null)) return false;
  if ((sub.objective ?? "") !== (body.objective ?? "")) return false;
  // Backend defaults (backend/monitoring.py): hourly cadence and
  // cooldown when the request omits them.
  if (sub.cadence_seconds !== (body.cadence_seconds ?? 3600))
    return false;
  if (sub.cooldown_seconds !== (body.cooldown_seconds ?? 3600))
    return false;
  if (sub.conditions.length !== body.conditions.length) return false;
  return body.conditions.every((want, i) => {
    const got = sub.conditions[i];
    return (
      got.type === want.type &&
      (got.threshold_pct ?? null) === (want.threshold_pct ?? null)
    );
  });
}

export async function createSubscriptionReconciled(
  body: CreateSubscriptionBody,
  apiKey?: string | null,
  opts: {
    /** Ids already in the list before submit: a match must be a
     *  NEW subscription, never a pre-existing identical one. */
    existingIds?: Iterable<string>;
    pollIntervalMs?: number;
    maxPollMs?: number;
  } = {},
): Promise<CreateSubscriptionResult> {
  try {
    const subscription = await createSubscription(body, apiKey);
    return { subscription, reconciled: false };
  } catch (err) {
    const status = (err as Error & { status?: number })?.status;
    if (typeof status === "number" && status >= 400 && status < 500) {
      // Definite rejection: the backend refused before creating.
      throw err;
    }
    // Ambiguous: the creation may still be running server-side.
    const existing = new Set(opts.existingIds ?? []);
    const pollIntervalMs = opts.pollIntervalMs ?? 5_000;
    const maxPollMs = opts.maxPollMs ?? 210_000;
    const deadline = Date.now() + maxPollMs;
    for (;;) {
      try {
        const subs = await listSubscriptions(apiKey, { limit: 100 });
        const found = subs.find(
          (s) =>
            !existing.has(s.subscription_id) &&
            matchesCreateRequest(s, body),
        );
        if (found) return { subscription: found, reconciled: true };
      } catch {
        // A failed poll proves nothing either way — keep polling
        // until the window closes.
      }
      if (Date.now() >= deadline) break;
      await new Promise((resolve) =>
        setTimeout(
          resolve,
          Math.min(pollIntervalMs, Math.max(0, deadline - Date.now())),
        ),
      );
    }
    const unresolved = (
      err instanceof Error
        ? err
        : new Error("That request couldn't be completed. Try again.")
    ) as Error & { ambiguousUnresolved?: boolean };
    unresolved.ambiguousUnresolved = true;
    throw unresolved;
  }
}

export async function listSubscriptions(
  apiKey?: string | null,
  opts: { limit?: number; state?: string } = {},
): Promise<MonitorSubscription[]> {
  const query = new URLSearchParams();
  if (opts.limit) query.set("limit", String(opts.limit));
  if (opts.state) query.set("state", opts.state);
  const suffix = query.toString();
  return publicJson<MonitorSubscription[]>(
    `/api/subscriptions${suffix ? `?${suffix}` : ""}`,
    apiKey,
  );
}

export async function listMonitorEvents(
  apiKey?: string | null,
  opts: { limit?: number; subscriptionId?: string } = {},
): Promise<MonitorEvent[]> {
  const query = new URLSearchParams();
  if (opts.limit) query.set("limit", String(opts.limit));
  if (opts.subscriptionId) {
    query.set("subscription_id", opts.subscriptionId);
  }
  const suffix = query.toString();
  return publicJson<MonitorEvent[]>(
    `/api/events${suffix ? `?${suffix}` : ""}`,
    apiKey,
  );
}

/** Pause / resume / cancel one owned subscription (WS5, decision 7:
 *  subscriptions are pausable, resumable and cancellable). Each
 *  returns the updated subscription record. */
export async function pauseSubscription(
  subscriptionId: string,
  apiKey?: string | null,
): Promise<MonitorSubscription> {
  return publicJson<MonitorSubscription>(
    `/api/subscriptions/${encodeURIComponent(subscriptionId)}/pause`,
    apiKey,
    { method: "POST" },
  );
}

export async function resumeSubscription(
  subscriptionId: string,
  apiKey?: string | null,
): Promise<MonitorSubscription> {
  return publicJson<MonitorSubscription>(
    `/api/subscriptions/${encodeURIComponent(subscriptionId)}/resume`,
    apiKey,
    { method: "POST" },
  );
}

export async function cancelSubscription(
  subscriptionId: string,
  apiKey?: string | null,
): Promise<MonitorSubscription> {
  return publicJson<MonitorSubscription>(
    `/api/subscriptions/${encodeURIComponent(subscriptionId)}/cancel`,
    apiKey,
    { method: "POST" },
  );
}

/** Observations for one owned subscription, newest first
 *  (backend list_observations_op, limit clamped 1–100 server-side). */
export async function fetchSubscriptionObservations(
  subscriptionId: string,
  apiKey?: string | null,
  opts: { limit?: number } = {},
): Promise<MonitorObservation[]> {
  const query = new URLSearchParams();
  if (opts.limit) query.set("limit", String(opts.limit));
  const suffix = query.toString();
  return publicJson<MonitorObservation[]>(
    `/api/subscriptions/${encodeURIComponent(subscriptionId)}/observations${suffix ? `?${suffix}` : ""}`,
    apiKey,
  );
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

/**
 * Server-side only: one stored investigation by id (same pattern
 * as fetchRecentServer — direct backend fetch with the server-side
 * env var, no-store). The backend derives `report.conclusion` at
 * serve time for records predating it, so the returned report
 * carries the L1 conclusion object. Any failure returns null and
 * the caller renders nothing — never a fallback conclusion, never
 * a throw that breaks the page. Stored report only — no live
 * calls, no re-investigation.
 */
export async function fetchInvestigationServer(
  id: string,
): Promise<Investigation | null> {
  try {
    const res = await fetch(
      `${serverApiBase()}/api/investigations/${encodeURIComponent(id)}`,
      { cache: "no-store" },
    );
    if (!res.ok) return null;
    return (await res.json()) as Investigation;
  } catch {
    return null;
  }
}

/**
 * Server-side only: recent stored comparisons for the Overview
 * (same pattern as fetchRecentServer — direct backend fetch with
 * the server-side env var). An empty list is an honest empty state,
 * not an error: any failure returns [] and the section is omitted.
 * Stored reports only — no live calls, no re-investigation.
 */
export async function listComparisonsServer(
  limit = 5,
): Promise<ComparisonList> {
  try {
    const res = await fetch(
      `${serverApiBase()}/api/comparisons?limit=${limit}`,
      { cache: "no-store" },
    );
    if (!res.ok) return [];
    return unwrapComparisonList(await res.json());
  } catch {
    return [];
  }
}
