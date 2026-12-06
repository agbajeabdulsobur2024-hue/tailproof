"use client";

import { useEffect, useState } from "react";

/**
 * System status — a small, plain-language section for the
 * Overview. Two lines only: investigations and the assistant.
 * No usage numbers, no version, no diagnostics.
 *
 * - /api/health `status: "ok"` → "Investigations: working."
 * - /api/llm/health groq provider `health.ok` → "Assistant:
 *   working."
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

function groqOk(body: unknown): boolean {
  const root = unwrap(body);
  const providers = root.providers;
  if (!Array.isArray(providers)) {
    // Some shapes report a top-level ok instead.
    return root.ok === true;
  }
  const groq = providers.find(
    (p): p is Record<string, unknown> =>
      p !== null &&
      typeof p === "object" &&
      (p as Record<string, unknown>).name === "groq",
  );
  if (!groq) return false;
  const health = groq.health;
  if (health !== null && typeof health === "object") {
    return (health as Record<string, unknown>).ok === true;
  }
  return groq.ok === true;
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
        const ok = groqOk(await res.json());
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
