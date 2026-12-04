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
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      // Backend health lives at /health; expose it same-origin so the
      // UI can show live CoinGecko usage without a direct backend call.
      { source: "/api/health", destination: `${API_INTERNAL_URL}/health` },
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
      {
        source: "/api/assistant",
        destination: `${API_INTERNAL_URL}/api/assistant`,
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
    ];
  },
};

export default nextConfig;
