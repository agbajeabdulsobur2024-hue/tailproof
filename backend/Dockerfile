# Tailproof backend API — FastAPI + the Stage 1 intelligence engine.
#
# BUILD CONTEXT: repo root. Railway service settings:
#   Root Directory: (empty — repo root; do NOT set it to /backend, the
#   backend shares src/ with the rest of the repo)
#   Dockerfile Path: backend/Dockerfile
#   Watch Paths: /backend/**, /src/**, /pyproject.toml
#
# CONTRACT — reconciled with the backend track as landed 3 Dec 2026
# (backend/main.py, backend/requirements.txt, backend/README.md):
#   backend/main.py      exposes `app` (a FastAPI instance) with GET /health
#   backend/requirements.txt  pins fastapi==0.165.0, uvicorn==0.55.0,
#   httpx==0.29.0, psycopg[binary]==3.3.9
#   Start command (from the repo root, per backend/README.md):
#   uvicorn backend.main:app --host 0.0.0.0 --port $PORT
# `backend/__init__.py` inserts src/ into sys.path on import, so the app
# runs from the repo root without PYTHONPATH. The engine itself
# (src/tailproof, stdlib-only) is installed from pyproject.toml into
# the venv AND copied as src/ so the image mirrors a repo checkout.
# The backend wraps service.check_mint() and must not reimplement
# the pipeline. It runs without Postgres only in local dev:
# PostgresStore is used when DATABASE_URL is set, otherwise an
# in-memory store (data lost on restart). In production
# (TAILPROOF_ENV=production) the D-30 guard fails startup loudly
# without DATABASE_URL — there is no in-memory fallback there.
# (Correction 3 Dec 2026: the earlier wording implied the
# in-memory store was the general behaviour; it is local-dev only.)
#
# RUNTIME: uvicorn listens on $PORT (injected by Railway) on 0.0.0.0.
# Single worker (default): the EvidenceStore / CoinGecko accounting
# ledger are single-writer files — do not add --workers.
# uvicorn has no default request timeout, which is what we want:
# a live investigation took ~24 s (JOB demo) and the budget is >= 120 s.
# Do NOT add a timeout flag here; timeouts are enforced at the
# Railway/frontend layers, not by killing the worker mid-investigation.
#
# HEALTHCHECK below is for portability (docker run / other hosts).
# Railway ignores Dockerfile HEALTHCHECK and uses its own check:
# set Healthcheck Path to /health in the service dashboard (see
# docs/RAILWAY_SETUP_CHECKLIST.md). /health must include the
# CoinGecko accounting read (per docs/IMPLEMENTATION_ASSESSMENT.md §5).
#
# PORTABILITY: no Railway-specific logic. The same image runs anywhere
# that sets $PORT and the env vars in docs/RAILWAY_SETUP_CHECKLIST.md.

# ---- builder: install the engine + API deps into a venv -------------------
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# API dependencies first (better layer caching: requirements change less
# often than application code). Reconciled 3 Dec 2026: pinned
# fastapi==0.165.0, uvicorn==0.55.0, httpx==0.29.0,
# psycopg[binary]==3.3.9 — do not add these to pyproject.toml; the
# engine stays stdlib-only.
COPY backend/requirements.txt ./backend-requirements.txt
RUN pip install --no-cache-dir -r backend-requirements.txt

# The intelligence engine: stdlib-only package, installed non-editable
# so the runtime image does not need the source tree on sys.path.
COPY pyproject.toml ./
COPY src/ ./src/
RUN pip install --no-cache-dir .

# ---- runtime: venv + backend code + engine source -------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Repo root in the image. WORKDIR matters: the documented start command
# (backend/README.md) is `uvicorn backend.main:app`, run from the root,
# and the default evidence dir is <root>/evidence/checks.
WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /app/src ./src/
COPY backend/ ./backend/

# Judge fixture (R3 pointer swap, 10 Dec 2026): the frozen demo
# record + provenance, packaged OUTSIDE /app/evidence. The Railway
# volume mounts at /app/evidence and would shadow anything shipped
# under evidence/ — which is why GET /api/judge/fixture returned
# HTTP 500 on builds 9e7fed6 and ac86f39e (the files were never in
# the image). backend/judge.py reads the packaged copy first and
# falls back to evidence/judge/ in a repo checkout.
COPY evidence/judge/ ./backend/judge_fixture/

# WS7 gap 65 (spec §17 ID 65): record the deployed commit at build
# time. Railway injects RAILWAY_GIT_COMMIT_SHA into builds of
# GitHub-triggered deploys (docs.railway.com/variables/reference:
# "The git SHA of the commit that triggered the deployment"); when
# present it is written to backend/VERSION so the runtime can
# report it even if the variable is absent at runtime. When the
# variable is absent (manual deploy, local build) any stale file
# is removed and /health falls back to the runtime env override /
# local git SHA / honest "unknown" — never a fabricated SHA.
# (The git fallback cannot fire in the image: .dockerignore
# excludes .git from the build context, so the build-time file and
# the runtime variable are the only in-image sources.)
ARG RAILWAY_GIT_COMMIT_SHA
RUN if [ -n "$RAILWAY_GIT_COMMIT_SHA" ]; then \
      printf '%s' "$RAILWAY_GIT_COMMIT_SHA" > /app/backend/VERSION; \
    else \
      rm -f /app/backend/VERSION; \
    fi

# Conventional mount point for the Railway volume that persists
# write-once evidence + the CoinGecko accounting ledger across
# deploys/restarts (see the checklist: attach the volume at
# /app/evidence and set TAILPROOF_EVIDENCE_DIR=/app/evidence/checks
# and TAILPROOF_ACCOUNTING_PATH under /app/evidence).
RUN mkdir -p /app/evidence

# Documentary only — Railway detects the port from $PORT at runtime.
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=10)"

# Shell form is deliberate: $PORT is injected by Railway at runtime,
# and Docker does NOT expand ${PORT} in exec-form CMD at build time.
# Module path matches backend/README.md exactly: backend.main:app,
# run from the repo root (WORKDIR /app above).
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
