import type { NextConfig } from "next";

/**
 * Tailproof web — Next.js frontend.
 *
 * Browser calls NEVER go to the backend directly. They go to same-origin
 * `/api/*` paths on this Next.js server, which rewrites (server-side
 * proxy) them to the FastAPI backend at API_INTERNAL_URL.
 *
 * API_INTERNAL_URL is read when this config is evaluated — which
 * happens at BUILD time as well as runtime: `next build` generates
 * the `/api/*` rewrite destinations from it. Railway does not expose
 * service variables to build stages unless declared as ARG, so the
 * value must be available during the build (web/Dockerfile declares
 * `ARG API_INTERNAL_URL` in both stages — founder's fix, commit
 * 538fa30, "Fix Railway Next.js backend URL build configuration");
 * the same value is then used at runtime by `next start`. Local
 * default is the backend on 127.0.0.1:8000.
 * NEXT_PUBLIC_API_URL is intentionally NOT used: no browser-to-backend
 * calls exist, so no API base is ever inlined into client code.
 */
const API_INTERNAL_URL =
  process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // D-INT-1 (6 Dec 2026): the /api/* rewrite proxy destroys the
    // upstream socket after 30 s by default (Next.js
    // proxy-request.js: `proxyTimeout || 30000`; httpxy
    // `setTimeout(proxyTimeout, destroy)`), so any backend turn
    // slower than ~30 s 500s through the UI even when the backend
    // answers — reproduced in production `next start`, not just
    // `next dev` (35 s upstream → 500 in 30.02 s, "socket hang
    // up"). 120 s covers the slowest successful assistant turns
    // observed live (23.6 s / 28.6 s) with headroom. Turns slower
    // than 120 s still fail at the proxy — that residual is D-INT-2
    // (slow turns server-side) and needs async/polling, a backend
    // change, not a longer timeout.
    proxyTimeout: 120_000,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async redirects() {
    return [
      // O8-note-1 (6 Dec 2026): /investigations has no list route —
      // app/investigations/ holds only [id] (the per-investigation
      // report), so the bare path 404'd on the deployed app even
      // though the nav "Investigations" link already points at
      // /history, which IS the investigations list. Redirect the
      // bare path (and its trailing-slash form) to /history instead
      // of building a second list page. Exact path only, so
      // /investigations/[id] keeps resolving to the report; the
      // trailing-slash form (/investigations/) is normalised to
      // /investigations by Next.js first, so it lands here too.
      { source: "/investigations", destination: "/history", permanent: true },
    ];
  },
  async rewrites() {
    return [
      // Backend health lives at /health; expose it same-origin so the
      // UI can show live CoinGecko usage without a direct backend call.
      { source: "/api/health", destination: `${API_INTERNAL_URL}/health` },
      // LLM provider health (D-A3): GET /api/llm/health was the one
      // /api/* route without a rewrite, so the web app 404'd on it.
      {
        source: "/api/llm/health",
        destination: `${API_INTERNAL_URL}/api/llm/health`,
      },
      // Auth (6 Dec 2026): OIDC sign-in plumbing. Same-origin
      // rewrites as the rest — the browser never calls the backend
      // directly. Sign-in is NOT configured on the deployed backend
      // today (GET /api/auth/login returns 503 "OIDC login is not
      // configured on this deployment"), so the /signin page checks
      // availability first (web/lib/auth.ts) and never links a
      // visitor straight at a raw 503.
      {
        source: "/api/auth/login",
        destination: `${API_INTERNAL_URL}/api/auth/login`,
      },
      {
        source: "/api/auth/callback",
        destination: `${API_INTERNAL_URL}/api/auth/callback`,
      },
      {
        source: "/api/auth/me",
        destination: `${API_INTERNAL_URL}/api/auth/me`,
      },
      {
        source: "/api/auth/logout",
        destination: `${API_INTERNAL_URL}/api/auth/logout`,
      },
      {
        source: "/api/investigate",
        destination: `${API_INTERNAL_URL}/api/investigate`,
      },
      {
        source: "/api/investigations",
        destination: `${API_INTERNAL_URL}/api/investigations`,
      },
      {
        source: "/api/investigations/:id",
        destination: `${API_INTERNAL_URL}/api/investigations/:id`,
      },
      // D7 transcript restore: per-investigation stored turns.
      // Must sit before nothing in particular — `:id` is a single
      // segment and cannot match this two-segment path — but it is
      // listed with the investigation rewrites it belongs to.
      {
        source: "/api/investigations/:id/transcript",
        destination: `${API_INTERNAL_URL}/api/investigations/:id/transcript`,
      },
      // Insight 05: raw-payload citations. Same-origin rewrites
      // as the rest — the browser never calls the backend directly.
      // The citations list resolves every evidence ref to its
      // stored payload (or reports it missing); the raw endpoint
      // serves the payload bytes verbatim.
      {
        source: "/api/investigations/:id/citations",
        destination: `${API_INTERNAL_URL}/api/investigations/:id/citations`,
      },
      {
        source: "/api/investigations/:id/evidence/:filename",
        destination: `${API_INTERNAL_URL}/api/investigations/:id/evidence/:filename`,
      },
      {
        source: "/api/assistant",
        destination: `${API_INTERNAL_URL}/api/assistant`,
      },
      // PR 2 (web-to-agent): the async-turn poll endpoints. Without
      // these rewrites the browser's GET /api/assistant/turns/{id}
      // never reaches the backend (Next.js 404s it as an unknown
      // route), so the mint journey could submit a turn but never
      // poll it to its investigation.
      {
        source: "/api/assistant/turns",
        destination: `${API_INTERNAL_URL}/api/assistant/turns`,
      },
      {
        source: "/api/assistant/turns/:id",
        destination: `${API_INTERNAL_URL}/api/assistant/turns/:id`,
      },
      // Screen D (Phase E): comparison endpoints. Same-origin
      // rewrite as the rest — the browser never calls the backend
      // directly. Implemented by the Tier 1 backend worker
      // (POST /api/comparisons, GET /api/comparisons/{id}).
      {
        source: "/api/comparisons",
        destination: `${API_INTERNAL_URL}/api/comparisons`,
      },
      {
        source: "/api/comparisons/:id",
        destination: `${API_INTERNAL_URL}/api/comparisons/:id`,
      },
      // Insight 06 (time dimension): the time-comparison endpoint.
      // Same-origin rewrite as the rest — without it the browser's
      // fetch of /api/time-comparison 404s in Next.js and the
      // TimeComparisonView never mounts.
      {
        source: "/api/time-comparison",
        destination: `${API_INTERNAL_URL}/api/time-comparison`,
      },
      // Frontend↔backend alignment (5 Dec 2026): the WS6 typed
      // client (web/lib/api.ts) already calls these same-origin
      // paths, but no rewrite existed — /api/tasks never reached
      // the backend (connection failure), /api/subscriptions and
      // /api/events 404'd. These rewrites only proxy; the backend
      // still enforces decision-6 default deny (disabled surface
      // or missing/invalid bearer key → 401/403), so an
      // unauthenticated browser gets an honest denial, not a 404.
      {
        source: "/api/tasks",
        destination: `${API_INTERNAL_URL}/api/tasks`,
      },
      {
        source: "/api/tasks/:id",
        destination: `${API_INTERNAL_URL}/api/tasks/:id`,
      },
      {
        source: "/api/tasks/:id/progress",
        destination: `${API_INTERNAL_URL}/api/tasks/:id/progress`,
      },
      {
        source: "/api/tasks/:id/result",
        destination: `${API_INTERNAL_URL}/api/tasks/:id/result`,
      },
      {
        source: "/api/tasks/:id/evidence",
        destination: `${API_INTERNAL_URL}/api/tasks/:id/evidence`,
      },
      {
        source: "/api/tasks/:id/continue",
        destination: `${API_INTERNAL_URL}/api/tasks/:id/continue`,
      },
      {
        source: "/api/tasks/:id/cancel",
        destination: `${API_INTERNAL_URL}/api/tasks/:id/cancel`,
      },
      {
        source: "/api/subscriptions",
        destination: `${API_INTERNAL_URL}/api/subscriptions`,
      },
      {
        source: "/api/subscriptions/:id",
        destination: `${API_INTERNAL_URL}/api/subscriptions/:id`,
      },
      {
        source: "/api/subscriptions/:id/pause",
        destination: `${API_INTERNAL_URL}/api/subscriptions/:id/pause`,
      },
      {
        source: "/api/subscriptions/:id/resume",
        destination: `${API_INTERNAL_URL}/api/subscriptions/:id/resume`,
      },
      {
        source: "/api/subscriptions/:id/cancel",
        destination: `${API_INTERNAL_URL}/api/subscriptions/:id/cancel`,
      },
      {
        source: "/api/subscriptions/:id/observations",
        destination: `${API_INTERNAL_URL}/api/subscriptions/:id/observations`,
      },
      // Autonomy watch rules: plain-words preview, create, and
      // the fired/skipped/gap check log. Without these rewrites the
      // browser fetches 404 in Next.js and never reach FastAPI.
      {
        source: "/api/watch-rules",
        destination: `${API_INTERNAL_URL}/api/watch-rules`,
      },
      {
        source: "/api/watch-rules/preview",
        destination: `${API_INTERNAL_URL}/api/watch-rules/preview`,
      },
      {
        source: "/api/subscriptions/:id/check-log",
        destination: `${API_INTERNAL_URL}/api/subscriptions/:id/check-log`,
      },
      {
        source: "/api/events",
        destination: `${API_INTERNAL_URL}/api/events`,
      },
      {
        source: "/api/events/:id",
        destination: `${API_INTERNAL_URL}/api/events/:id`,
      },
    ];
  },
};

export default nextConfig;
