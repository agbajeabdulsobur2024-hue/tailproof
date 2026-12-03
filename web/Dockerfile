# Tailproof web app — Next.js + TypeScript.
#
# BUILD CONTEXT: repo root. Railway service settings:
#   Root Directory: (empty — repo root)
#   Dockerfile Path: web/Dockerfile
#   Watch Paths: /web/**
#
# RECONCILED 3 Dec 2026 with the web track as landed (web/package.json,
# web/package-lock.json, web/next.config.ts — all now present):
# Next.js 16.5.0, React 19, Tailwind 4.3.3, npm scripts `build`
# (next build) and `start` (next start). This Dockerfile uses exactly
# those scripts — no custom build/start commands. `npm ci` works: the
# lockfile exists. Do NOT switch to `npm install`: reproducible builds
# need the lockfile.
#
# /api/* SERVER-SIDE PROXY — landed in web/next.config.ts: rewrites()
# proxies same-origin /api/* to the backend at API_INTERNAL_URL, read
# when `next start` loads the config (a RUNTIME value, not build-time).
# That is why this Dockerfile copies next.config.ts into the runner
# stage. NEXT_PUBLIC_API_URL is intentionally NOT used (per the config
# file's own comment): the browser never calls the backend directly.
#
# BUILD-TIME vs RUNTIME env: Next.js inlines NEXT_PUBLIC_* variables
# at build time. This app is designed to need none (no direct
# browser-to-backend calls), so no build args are set here. If the web
# track adds a NEXT_PUBLIC_* variable later, it must be set on the
# service BEFORE the build runs, or the built output will carry a
# stale/empty value.
#
# HEALTHCHECK below is for portability (docker run / other hosts).
# Railway ignores Dockerfile HEALTHCHECK and uses its own check:
# set Healthcheck Path to / in the service dashboard (see
# docs/RAILWAY_SETUP_CHECKLIST.md).
#
# NOTE on build memory: this VM showed ~700 MB RAM free at check time
# (3 Dec 2026) — Next.js builds are memory-heavy. Railway builds in
# the cloud, so that local figure is a note only, not a constraint.
# No extra build workers or flags are set here; default `next build`.
#
# PORTABILITY: no Railway-specific logic. The same image runs anywhere
# that sets $PORT and API_INTERNAL_URL.

# ---- deps: reproducible install from the lockfile -------------------------
FROM node:24-slim AS deps

WORKDIR /app

# Fails loud if package-lock.json is absent (see header note).
COPY web/package.json web/package-lock.json ./
RUN npm ci

# ---- builder: compile the app ---------------------------------------------
FROM node:24-slim AS builder

WORKDIR /app

ENV NEXT_TELEMETRY_DISABLED=1

# Railway Dockerfile builds do not expose service variables to build stages
# unless they are declared as ARG. next.config.ts generates the /api/* rewrite
# destinations during next build, so the backend URL must be available here.
# This is a non-secret private service URL, not a credential.
ARG API_INTERNAL_URL
ENV API_INTERNAL_URL=${API_INTERNAL_URL}

COPY --from=deps /app/node_modules ./node_modules
COPY web/ ./
RUN npm run build

# ---- runner: production image, no build tools ------------------------------
FROM node:24-slim AS runner

WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1

# Keep the same backend target when next start loads next.config.ts.
# Declaring ARG in this stage is required because Docker ARG scope is per-stage.
ARG API_INTERNAL_URL
ENV API_INTERNAL_URL=${API_INTERNAL_URL}

# next.config.ts is copied so runtime config (headers, rewrites if the
# web track adds any) is honoured by `next start`.
COPY --from=builder --chown=node:node /app/package.json ./package.json
COPY --from=builder --chown=node:node /app/next.config.ts ./next.config.ts
COPY --from=builder --chown=node:node /app/node_modules ./node_modules
COPY --from=builder --chown=node:node /app/.next ./.next
COPY --from=builder --chown=node:node /app/public ./public

USER node

# Documentary only — Railway detects the port from $PORT at runtime.
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:' + (process.env.PORT || 3000) + '/').then(r => { if (!r.ok) process.exit(1); }).catch(() => process.exit(1));"

# Shell form is deliberate: $PORT is injected by Railway at runtime,
# and Docker does NOT expand ${PORT} in exec-form CMD at build time.
CMD ["sh", "-c", "exec npx next start -H 0.0.0.0 -p ${PORT:-3000}"]
