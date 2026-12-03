import { fetchHealthServer } from "@/lib/api";
import { cn } from "@/lib/utils";

/**
 * Async server components for backend health. They fetch with
 * `no-store` (live data) and always render inside a <Suspense>
 * boundary, so a slow or dead backend streams in (or shows its
 * fallback) instead of blocking the page shell.
 */

export async function HealthCard() {
  const health = await fetchHealthServer();
  if (!health) {
    return (
      <p className="text-xs text-fg-faint">
        Backend status unknown — the API did not respond.
      </p>
    );
  }
  const cg = health.coingecko;
  return (
    <div className="space-y-1 text-xs">
      <p className="flex items-center gap-1.5 text-fg-muted">
        <span
          className={cn(
            "size-2 rounded-full",
            health.status === "ok" ? "bg-accent" : "bg-warn",
          )}
          aria-hidden
        />
        Backend {health.status === "ok" ? "ok" : health.status}
        {health.version ? ` · v${health.version}` : ""}
      </p>
      <p className="text-fg-faint">
        {cg && cg.used !== null && cg.used !== undefined
          ? `CoinGecko ${cg.used.toLocaleString("en-US")} / ${cg.limit.toLocaleString("en-US")} calls this month`
          : "CoinGecko usage unavailable"}
      </p>
    </div>
  );
}

export async function HealthDot() {
  const health = await fetchHealthServer();
  const ok = health?.status === "ok";
  return (
    <span
      className={cn(
        "flex items-center gap-1.5 text-xs",
        ok ? "text-fg-muted" : "text-warn",
      )}
    >
      <span
        className={cn("size-2 rounded-full", ok ? "bg-accent" : "bg-warn")}
        aria-hidden
      />
      {ok ? "Backend ok" : "Backend unreachable"}
    </span>
  );
}
