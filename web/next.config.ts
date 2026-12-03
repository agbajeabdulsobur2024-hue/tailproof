import type { NextConfig } from "next";

/**
 * Tailproof web — Next.js frontend.
 *
 * Browser calls NEVER go to the backend directly. They go to same-origin
 * `/api/*` paths on this Next.js server, which rewrites (server-side
 * proxy) them to the FastAPI backend at API_INTERNAL_URL.
 *
 * API_INTERNAL_URL is read when `next start` loads this config, so the
 * value is a runtime value (Railway private URL in production), not a
 * build-time value. Local default is the backend on 127.0.0.1:8000.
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
      {
        source: "/api/assistant",
        destination: `${API_INTERNAL_URL}/api/assistant`,
      },
    ];
  },
};

export default nextConfig;
