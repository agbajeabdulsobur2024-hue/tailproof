"""Tailproof FastAPI backend — HTTP API over the shared engine.

Endpoints (the frontend builds against exactly this surface):

- ``GET /health`` → ``{"status": "ok", "version": "0.1.0",
  "coingecko": {"used": N, "limit": 500000},
  "store": "postgres" | "memory",
  "database": {"status": "ok" | "unavailable" | "not_configured"}}``.
  The CoinGecko monthly total is read live from ``/key`` (60 s cache so a
  health-check loop does not burn a call per probe). When the
  lookup fails, ``coingecko`` reports ``{"status": "unavailable",
  "limit": 500000, "used": null}`` — never a faked number.
  ``store`` names the active storage backend so a production deploy
  can be distinguished from a MemoryStore fallback at a glance.
  ``database`` reports Postgres readiness from a cached lightweight
  ``SELECT 1`` (30 s cache, so health stays cheap); it reports,
  it does not fail the check — the fail-loud mechanism is the
  startup guard (D-30), which refuses to start in production
  without a reachable, schema-ready PostgreSQL.
- ``POST /api/investigate`` ``{"mint", "pool"?}`` → 202
  ``{"investigation_id", "status": "running"}`` immediately.
  Investigations take ~24 s+ live; the run happens in a background
  thread and the request never blocks. Invalid mint → 422.
- ``GET /api/investigations/{id}`` → the investigation record
  (``running`` | ``completed`` | ``failed``); 404 when unknown.
  Report fields are present only when completed; ``error`` only
  when failed.
- ``GET /api/investigations`` → recent investigations, newest
  first (summary fields; ``?limit=`` default 20, max 100).
- ``POST /api/assistant`` ``{"session_id"?, "message", "mint"?,
  "investigation_id"?}`` → ``{"session_id", "reply", "tool_calls",
  "evidence_refs", "provider", "fallback"}``. Session context
  (current mint/investigation) persists in the store, so a
  follow-up never requires repeating the mint.

Storage: :func:`backend.store.create_store` — ``MemoryStore``
when ``DATABASE_URL`` is unset (local dev), ``PostgresStore``
when it is set (Railway managed Postgres). No Railway-specific
logic lives in this app.

Structured logs: one JSON line per request (request id, route,
duration, outcome) on the ``tailproof.backend`` logger.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend import __version__
from backend.assistant import handle_assistant
from backend.config import BackendConfig, load_backend_config
from backend.engine import get_coingecko_usage_live, run_investigation
from backend.store import create_store, new_investigation, new_session
from backend.tools import build_tools
from tailproof.service import validate_mint_address

logger = logging.getLogger("tailproof.backend")

__all__ = ["app", "create_app"]

# Database-readiness cache for /health: a lightweight SELECT 1 is
# cheap, but a health-check loop still should not hit the database
# on every probe. Same pattern as the CoinGecko /key cache.
_DB_CACHE_TTL_S = 30.0
_db_cache_lock = threading.Lock()
_db_cache: dict = {"at": 0.0, "value": None}


def _database_status(store) -> dict:
    """Health reporting for the store (D-30).

    MemoryStore has no database: ``not_configured``. PostgresStore
    reports the cached result of a lightweight ping: ``ok`` or
    ``unavailable``. This reports readiness; it never fails the
    health check — a database that dies after startup is visible
    here, while the startup guard is what refuses to start without
    a working database in the first place.
    """
    if getattr(store, "kind", "memory") != "postgres":
        return {"status": "not_configured"}
    now = time.monotonic()
    with _db_cache_lock:
        if (
            _db_cache["value"] is not None
            and now - _db_cache["at"] < _DB_CACHE_TTL_S
        ):
            return dict(_db_cache["value"])
    ok = store.ping()
    value = {"status": "ok" if ok else "unavailable"}
    with _db_cache_lock:
        _db_cache["at"] = now
        _db_cache["value"] = dict(value)
    return value


# -- request bodies ---------------------------------------------------------

class InvestigateRequest(BaseModel):
    mint: str
    pool: str | None = None


class AssistantRequest(BaseModel):
    session_id: str | None = None
    message: str
    mint: str | None = None
    investigation_id: str | None = None


# -- app factory ------------------------------------------------------------

def create_app(
    *,
    config: BackendConfig | None = None,
    store=None,
    engine_runner=None,
) -> FastAPI:
    """Build the app. ``store`` / ``engine_runner`` are injectable for tests.

    ``engine_runner(mint, pool)`` runs one investigation through the
    engine and returns its record fields (status ``completed`` plus
    verdict/report/evidence, or raises). The default wraps
    :func:`backend.engine.run_investigation`.
    """
    config = config or load_backend_config()
    # Startup logging for the LLM provider (Phase B fix 5: the
    # llm_provider_configured flag was previously computed and
    # consumed by nothing). Logs the provider NAME and whether a
    # key is present (boolean) — never a key value, never an env
    # var value. An unconfigured provider is a normal state.
    logger.info(json.dumps({
        "event": "llm_provider",
        "provider": config.llm_provider or "none",
        "configured": config.llm_provider_configured,
    }))
    # No injected store: the default path. In production this enforces
    # the D-30 guard — missing/unreachable/uninitialisable PostgreSQL
    # raises here and the app fails startup instead of silently
    # falling back to MemoryStore. An explicitly injected store is a
    # deliberate choice (local dev, tests) and bypasses the guard.
    store = (
        store
        if store is not None
        else create_store(config.database_url, require_postgres=config.require_postgres)
    )
    runner = engine_runner or (lambda mint, pool: run_investigation(
        mint, pool, config))
    app = FastAPI(title="Tailproof API", version=__version__)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[config.frontend_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    # -- structured request logging ----------------------------------------
    @app.middleware("http")
    async def _log_requests(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        started = time.monotonic()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        except Exception:
            raise
        finally:
            duration_ms = round((time.monotonic() - started) * 1000, 1)
            logger.info(json.dumps({
                "request_id": request_id,
                "method": request.method,
                "route": request.url.path,
                "status": status,
                "duration_ms": duration_ms,
                "outcome": "ok" if status < 400 else "error",
            }))
        response.headers["X-Request-Id"] = request_id
        return response

    # -- investigation starter (shared by the endpoint + the tools) --------
    def start_investigation(mint: str, pool: str | None = None) -> dict:
        record = new_investigation(mint, pool)
        store.save_investigation(record)
        investigation_id = record["investigation_id"]

        def _run() -> None:
            started = time.monotonic()
            try:
                fields = runner(mint, pool)
            except Exception as exc:  # engine/pool failure: record it
                record["status"] = "failed"
                record["error"] = str(exc) or exc.__class__.__name__
                record["duration_s"] = round(time.monotonic() - started, 1)
                store.save_investigation(record)
                logger.info(json.dumps({
                    "event": "investigation_failed",
                    "investigation_id": investigation_id,
                    "mint": mint,
                    "error": record["error"],
                }))
                return
            record.update(fields)
            record["status"] = fields.get("status", "completed")
            record["duration_s"] = round(time.monotonic() - started, 1)
            store.save_investigation(record)

        thread = threading.Thread(
            target=_run, name=f"investigate-{investigation_id[:8]}",
            daemon=True,
        )
        thread.start()
        return dict(record)

    tools = build_tools(store, start_investigation)
    app.state.config = config
    app.state.store = store
    app.state.tools = tools
    app.state.start_investigation = start_investigation

    # -- endpoints ----------------------------------------------------------

    @app.get("/health")
    def health():
        usage = get_coingecko_usage_live(config)
        if usage is None:
            coingecko = {
                "status": "unavailable",
                "used": None,
                "limit": 500000,
            }
        else:
            coingecko = {"used": usage["used"], "limit": usage["limit"]}
        return {
            "status": "ok",
            "version": __version__,
            "coingecko": coingecko,
            "store": getattr(store, "kind", "memory"),
            "database": _database_status(store),
        }

    @app.post("/api/investigate", status_code=202)
    def investigate(body: InvestigateRequest):
        try:
            mint = validate_mint_address(body.mint)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        record = start_investigation(mint, body.pool)
        return {
            "investigation_id": record["investigation_id"],
            "status": "running",
        }

    @app.get("/api/investigations/{investigation_id}")
    def get_investigation(investigation_id: str):
        record = store.get_investigation(investigation_id)
        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"unknown investigation: {investigation_id}",
            )
        return record

    @app.get("/api/investigations")
    def list_investigations(limit: int = 20):
        limit = max(1, min(int(limit), 100))
        summaries = []
        for record in store.list_investigations(limit=limit):
            summaries.append({
                "investigation_id": record["investigation_id"],
                "status": record["status"],
                "mint": record["mint"],
                "pool": record["pool"],
                "verdict": record.get("verdict"),
                "verdict_reason": record.get("verdict_reason"),
                "coingecko_calls_this_run": record.get(
                    "coingecko_calls_this_run"),
                "duration_s": record.get("duration_s"),
                "error": record.get("error"),
                "created_at": record.get("created_at"),
            })
        return summaries

    @app.post("/api/assistant")
    def assistant(body: AssistantRequest):
        if not isinstance(body.message, str) or not body.message.strip():
            raise HTTPException(
                status_code=422, detail="message is empty; a message is required"
            )
        mint = None
        if body.mint is not None:
            try:
                mint = validate_mint_address(body.mint)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc))
        investigation_id = body.investigation_id
        if investigation_id is not None:
            if store.get_investigation(investigation_id) is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"unknown investigation: {investigation_id}",
                )
        if body.session_id:
            session = store.get_session(body.session_id)
        else:
            session = None
        if session is None:
            # Unknown session id (e.g. after a restart with the memory
            # store): start a fresh session rather than failing the
            # turn. The response carries the new session id.
            session = new_session()
        return handle_assistant(
            store, tools, session, body.message.strip(),
            mint, investigation_id,
        )

    return app


app = create_app()
