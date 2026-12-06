"use client";

import { useEffect, useState } from "react";

/**
 * System status — a small, plain-language section for the
 * Overview. Two lines only: investigations and the assistant.
 * No usage numbers, no version, no diagnostics.
 *
 * - /api/health `status: "ok"` → "Investigations: working."
 * - /api/llm/health: any provider in the reported chain whose
 *   health check passes → "Assistant: working." (M-14: the old
 *   code only recognised Groq by name, so an OpenRouter-only
 *   chain would have read "not working" while a provider was
 *   healthy. The provider set comes from the health response —
 *   `chain` names the configured providers, `providers[]` carries
 *   each one's `health.ok`.)
 * - Any fetch failure → "System status: couldn't check right
 *   now." (honest, not an error.)
 *
 * Note: the footer deliberately carries no status. R-08 is cited
 * in AppShell but no such decision exists elsewhere in the repo;
 * the founder's 6 Dec instruction that every backend capability
 * be reflected supersedes the footer's no-status stance — so the
 * status lives here on the Overview, not in the footer.
 */

type Status = "checking" | "working" | "not-working" | "unknown";

function unwrap(body: unknown): Record<string, unknown> {
  if (
    body !== null &&
    typeof body === "object" &&
    "data" in body &&
    (body as { data: unknown }).data !== null &&
    typeof (body as { data: unknown }).data === "object"
  ) {
    return (body as { data: Record<string, unknown> }).data;
  }
  return body as Record<string, unknown>;
}

function providerHealthOk(provider: unknown): boolean {
  if (provider === null || typeof provider !== "object") return false;
  const record = provider as Record<string, unknown>;
  const health = record.health;
  if (health !== null && typeof health === "object") {
    return (health as Record<string, unknown>).ok === true;
  }
  return record.ok === true;
}

/** True when any provider in the /api/llm/health response is
 *  healthy. The response names its chain (`chain: [names]`) and
 *  reports each provider's health (`providers[].health.ok`) — the
 *  check follows that set instead of hard-coding a provider name.
 *  A provider entry marked configured but unhealthy does not count;
 *  an empty or absent provider list is not healthy. */
function anyProviderOk(body: unknown): boolean {
  const root = unwrap(body);
  const providers = root.providers;
  if (Array.isArray(providers)) {
    return providers.some(providerHealthOk);
  }
  // Some shapes report a top-level ok instead.
  return root.ok === true;
}

export function SystemStatus() {
  const [investigations, setInvestigations] =
    useState<Status>("checking");
  const [assistant, setAssistant] = useState<Status>("checking");

  useEffect(() => {
    let cancelled = false;
    async function run() {
      try {
        const res = await fetch("/api/health", { cache: "no-store" });
        if (!res.ok) throw new Error("health check failed");
        const body = unwrap(await res.json());
        if (!cancelled) {
          setInvestigations(
            body.status === "ok" ? "working" : "not-working",
          );
        }
      } catch {
        if (!cancelled) setInvestigations("unknown");
      }
      try {
        const res = await fetch("/api/llm/health", {
          cache: "no-store",
        });
        if (!res.ok) throw new Error("llm health check failed");
        const ok = anyProviderOk(await res.json());
        if (!cancelled) setAssistant(ok ? "working" : "not-working");
      } catch {
        if (!cancelled) setAssistant("unknown");
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, []);

  if (investigations === "unknown" && assistant === "unknown") {
    return (
      <p className="mt-3 text-sm leading-relaxed text-fg-muted">
        System status: couldn&apos;t check right now.
      </p>
    );
  }

  return (
    <div className="mt-3 space-y-1 text-sm leading-relaxed text-fg-muted">
      <p>
        Investigations:{" "}
        {investigations === "checking"
          ? "checking…"
          : investigations === "working"
            ? "working."
            : investigations === "not-working"
              ? "not working right now."
              : "couldn't check right now."}
      </p>
      <p>
        Assistant:{" "}
        {assistant === "checking"
          ? "checking…"
          : assistant === "working"
            ? "working."
            : assistant === "not-working"
              ? "not working right now."
              : "couldn't check right now."}
      </p>
    </div>
  );
}
