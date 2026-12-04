"""Tailproof FastAPI backend — HTTP API over the shared engine.

Endpoints (the frontend builds against exactly this surface):

- ``GET /health`` → ``{"status": "ok", "version": "0.1.0",
  "coingecko": {"used": N, "limit": 500000},
  "store": "postgres" | "memory",
  "database": {"status": "ok" | "unavailable" | "not_configured"}}``.
  The CoinGecko monthly total is NEVER read live by default
  (no-live-cost mode, E2, 3 Dec 2026): it comes from the existing
  usage cache when a fresh live value is present; otherwise the
  persisted last-known snapshot is reported labelled
  ``"snapshot"`` (within its 1-hour freshness window) or
  ``"stale"`` (past it, with its observation time) — never
  presented as live — and ``coingecko`` reports
  ``{"status": "unavailable", "limit": 500000, "used": null}``
  when nothing is known (founder decision 2, FD-2026-12-04-05).
  The live read is re-enabled only with
  ``TAILPROOF_HEALTH_LIVE_USAGE=1``
  (``BackendConfig.health_live_usage``). ``store`` names the
  active storage backend so a production deploy can be
  distinguished from a MemoryStore fallback at a glance.
  ``database`` reports Postgres readiness from a cached lightweight
  ``SELECT 1`` (30 s cache, so health stays cheap); it reports,
  it does not fail the check — the fail-loud mechanism is the
  startup guard (D-30), which refuses to start in production
  without a reachable, schema-ready PostgreSQL.
- ``POST /api/investigate`` ``{"mint", "pool"?}`` → 202
  ``{"investigation_id", "status": "running"}`` immediately.
  Investigations take ~24 s+ live; the run happens in a background
  thread and the request never blocks. Invalid mint → 422.
  The CoinGecko budget breaker is ENFORCED on every
  investigation start (BRK-2026-12-04-01, reconciled
  BRK-2026-12-04-02): the gate runs in the worker thread
  immediately before the engine is invoked. Unknown usage or
  usage at/above 90% of the monthly allowance refuses the
  CoinGecko SPEND, not the investigation — the record is created
  and reaches a terminal ``failed`` state carrying the breaker's
  plain-language reason, with zero CoinGecko calls made and the
  engine never invoked. The same gate covers the assistant's
  ``investigate_token`` tool — both share the
  ``start_investigation`` starter, so no entry point can bypass
  the breaker.
- ``GET /api/investigations/{id}`` → the investigation record
  (``running`` | ``completed`` | ``failed``); 404 when unknown.
  Report fields are present only when completed; ``error`` only
  when failed.
- ``GET /api/investigations`` → recent investigations, newest
  first (summary fields; ``?limit=`` default 20, max 100).
- ``POST /api/assistant`` ``{"session_id"?, "message", "mint"?,
  "investigation_id"?, "retry"?}`` → ``{"session_id", "reply", "tool_calls",
  "evidence_refs", "provider", "fallback"}``. Session context
  (current mint/investigation) persists in the store, so a
  follow-up never requires repeating the mint. ``retry: true``
  re-asks the previous question: the old assistant entry is
  superseded instead of duplicating the user entry (D7).
- ``POST /api/comparisons`` ``{"investigation_a_id",
  "investigation_b_id"}`` → the stored comparison record
  (Phase E Tier 1), wrapped in the shared response-contract
  envelope (``{"data", "meta"}``). 404 for an unknown id, 400
  for a slot that is not a completed investigation.
- ``GET /api/comparisons/{id}`` → a stored comparison; 404 when
  unknown. ``GET /api/comparisons`` → recent comparisons,
  newest first (``?limit=`` default 20, max 100). Both return
  the response-contract envelope. Comparison ``meta`` carries
  the cached CoinGecko budget status (reported only — a
  comparison spends no CoinGecko calls, so the breaker does
  not gate it; enforcement applies to investigation starts,
  BRK-2026-12-04-01).
- ``GET /api/investigations/{id}/transcript`` → the stored
  per-investigation transcript ``{"investigation_id", "entries",
  "truncated"}`` (superseded entries excluded, seq ascending);
  404 when the investigation is unknown, ``[]`` when it has no
  turns yet (D7).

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
from backend.circuit_breaker import (
    BudgetRefused,
    check_coingecko_budget,
    enforce_coingecko_budget,
)
from backend.comparison import (
    ComparisonError,
    build_comparison,
    load_completed_investigation,
)
from backend.config import BackendConfig, load_backend_config
from backend.response_contract import envelope
from backend.engine import (
    coingecko_usage_status,
    get_coingecko_usage_live,
    run_investigation,
    seed_coingecko_usage_cache,
)
from backend.store import create_store, new_investigation, new_session
from backend.task_service import recover_tasks
from backend.tools import build_tools
from tailproof.service import validate_mint_address

logger = logging.getLogger("tailproof.backend")

__all__ = ["app", "create_app"]

# Bounded execution (P0, 3 Dec 2026): the engine runner has no
# overall timeout of its own. Per-call transports are bounded
# (Solana RPC 30s, CoinGecko 30s/120s per attempt), but a
# pathological run can stack retries and pages far beyond the
# ~25s the page promises — and a stalled run previously left the
# record "running" forever. 600s is ~24x the promised duration
# and above any single request's worst-case retry chain, while
# still far short of "forever"; a run that needs longer is cut
# off with a truthful timeout error and the user can retry.
INVESTIGATION_TIMEOUT_S = 600.0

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


def _queue_status(store) -> dict:
    """Queue observability for /health (WS1, spec §10/§15,
    D62 partial): depth by status, oldest pending delivery,
    expired leases. Best-effort and never failing: a store
    without queue support reports unavailable, and the health
    check itself still returns 200."""
    queue_stats = getattr(store, "queue_stats", None)
    if queue_stats is None:
        return {"status": "unavailable"}
    try:
        return dict(queue_stats())
    except Exception:  # noqa: BLE001 - health must never fail here
        return {"status": "unavailable"}
# -- request bodies ---------------------------------------------------------

class InvestigateRequest(BaseModel):
    mint: str
    pool: str | None = None


class AssistantRequest(BaseModel):
    session_id: str | None = None
    message: str
    mint: str | None = None
    investigation_id: str | None = None
    # True when the frontend re-asks the previous question: the
    # backend supersedes the old assistant entry instead of
    # appending a duplicate user entry (D7 §5).
    retry: bool = False


class CompareRequest(BaseModel):
    investigation_a_id: str
    investigation_b_id: str


# -- app factory ------------------------------------------------------------

def _store_503(exc: Exception) -> HTTPException:
    """Map a store failure to a plain-language 503.

    A database that dies after startup must not surface as an
    unhandled 500: the user gets a retryable, plain-language
    error, and the server log carries the cause. HTTPExceptions
    raised by the caller (422/404 validation) are never routed
    through here.
    """
    logger.warning(json.dumps({
        "event": "store_unavailable",
        "error": str(exc) or exc.__class__.__name__,
    }))
    return HTTPException(
        status_code=503,
        detail=(
            "The investigation store is unavailable right now. "
            "Please try again shortly."
        ),
    )


def _plain_investigation_error(exc: BaseException) -> str:
    """Map a runner exception to a plain-language failure kind.

    The full exception is logged by the caller; the stored record
    carries only the kind — never a raw exception string (audit
    §3: ``str(exc)`` used to reach the user through the failed
    state, the assistant's failed-investigation reply, and the
    Recent rows). The kinds are matched on the engine's own
    ValueError messages for caller-input errors; everything else
    is the generic kind.
    """
    message = str(exc) or ""
    if isinstance(exc, BudgetRefused):
        # Budget refusal (BRK-2026-12-04-02): the CoinGecko spend
        # was refused, not the investigation — the record exists
        # and carries the breaker's own plain-language reason
        # (written for users; it contains no internals), plus
        # what still works.
        return (
            f"{exc} Past investigations and their reports are "
            "still available."
        )
    if "not a discovered base-side pool" in message:
        return (
            "That pool wasn't found among this token's discovered "
            "pools, so it couldn't be measured."
        )
    if "is identified but not measured" in message:
        return (
            "That pool was identified but isn't measurable for "
            "this token."
        )
    return (
        "This investigation failed before a report could be produced."
    )


def _reconcile_running_investigations(store) -> int:
    """Mark pre-existing "running" investigations as failed.

    A fresh process has no background threads, so any record still
    marked "running" at startup is orphaned — most plausibly by a
    process restart mid-investigation (live defect, 3 Dec 2026:
    investigation dc65ba55… stayed "running" for 15+ minutes
    across a redeploy). The record is marked "failed" with a retry
    instruction instead of being left "running" forever. Returns
    the number reconciled. Best-effort: a store failure here is
    logged and startup continues.
    """
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - startup must not fail here
        logger.warning(json.dumps({
            "event": "investigation_reconcile_list_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return 0
    reconciled = 0
    for record in records:
        if record.get("status") != "running":
            continue
        record["status"] = "failed"
        record["error"] = (
            "Interrupted by a service restart before completion; "
            "no report was produced — please retry."
        )
        try:
            store.save_investigation(record)
        except Exception as exc:  # noqa: BLE001 - best-effort sweep
            logger.warning(json.dumps({
                "event": "investigation_reconcile_save_failed",
                "investigation_id": record.get("investigation_id"),
                "error": str(exc) or exc.__class__.__name__,
            }))
            continue
        reconciled += 1
        logger.info(json.dumps({
            "event": "investigation_reconciled",
            "investigation_id": record.get("investigation_id"),
            "mint": record.get("mint"),
        }))
    return reconciled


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
    _injected_store = store is not None
    store = (
        store
        if store is not None
        else create_store(config.database_url, require_postgres=config.require_postgres)
    )
    # D-28.7 accounting enforcement (BEI-2026-12-04-01): in production
    # the CoinGecko usage ledger must persist across restarts — without
    # TAILPROOF_ACCOUNTING_PATH the count lives only in memory and is
    # silently lost on every restart, so the budget is undercounted.
    # The live Railway deploy sets /app/evidence/accounting.json, so
    # this binds only a misconfigured deploy. It runs after the D-30
    # store guard, so a missing database still reports DATABASE_URL
    # first. An explicitly injected store (tests, local dev) bypasses
    # it, mirroring the D-30 guard.
    if (
        not _injected_store
        and config.require_postgres
        and config.accounting_path is None
    ):
        raise RuntimeError(
            "TAILPROOF_ACCOUNTING_PATH is required in production: "
            "without it CoinGecko usage is counted in memory only and "
            "lost on every restart. Set it to a durable path "
            "(Railway: /app/evidence/accounting.json)."
        )
    # Startup reconciliation: any record still "running" is orphaned
    # by construction (a fresh process has no background threads).
    # See _reconcile_running_investigations.
    _reconcile_running_investigations(store)
    # Usage-cache seeding (founder decision 2, FD-2026-12-04-05):
    # the in-memory usage cache starts empty after a restart, and
    # the breaker refuses new spend until a live /key read
    # repopulates it. Seed from the persisted last-known snapshot
    # when it is within the freshness window. Best-effort: seeding
    # never fails startup, and a stale snapshot is never seeded
    # as live usage (see backend/engine.py).
    try:
        seed_outcome = seed_coingecko_usage_cache(config)
        logger.info(json.dumps({
            "event": "usage_cache_seed",
            **seed_outcome,
        }))
    except Exception as exc:  # noqa: BLE001 - seeding never fails startup
        logger.warning(json.dumps({
            "event": "usage_cache_seed_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
    # WS1 durable task recovery (spec §7.1, §12 WS1 step 8):
    # reclaim expired leases, re-queue unfinished tasks from
    # their checkpoints, re-enqueue queued tasks that lost their
    # delivery. Best-effort — a store failure here is logged
    # inside recover_tasks and startup continues.
    recover_tasks(store)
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
    def _save_terminal(record: dict) -> None:
        """Persist a terminal (completed/failed) record — never
        silently leave it "running".

        Live defect (3 Dec 2026): if the final save raised, the
        exception escaped the daemon thread uncaught and the record
        stayed "running" forever with nothing logged. Retried once,
        then logged loudly with the investigation id so the orphan
        is visible; the in-memory record still carries the terminal
        status.
        """
        try:
            store.save_investigation(record)
        except Exception:  # noqa: BLE001 - last-resort guard
            try:
                store.save_investigation(record)
            except Exception as exc:  # noqa: BLE001 - last-resort guard
                logger.error(json.dumps({
                    "event": "investigation_save_failed",
                    "investigation_id": record.get("investigation_id"),
                    "mint": record.get("mint"),
                    "status": record.get("status"),
                    "error": str(exc) or exc.__class__.__name__,
                }))

    def start_investigation(mint: str, pool: str | None = None) -> dict:
        # CoinGecko budget breaker (BRK-2026-12-04-01, reconciled
        # BRK-2026-12-04-02): the single choke point for every
        # investigation start — the /api/investigate endpoint AND
        # the assistant's investigate_token tool share this
        # starter, so no entry point can bypass the gate by
        # calling the starter directly. The gate runs in the
        # worker thread immediately before the engine is invoked
        # (see _work): unknown usage or usage at/above 90% of
        # the monthly allowance refuses the CoinGecko SPEND, not
        # the investigation — the record is created and reaches
        # a terminal "failed" state with the breaker's
        # plain-language reason, and no CoinGecko call is made.
        # Refusing before the record existed made the whole
        # product unusable whenever usage was unknown (the
        # production usage cache starts empty); the REFUSE
        # policy for CoinGecko spend is unchanged.
        record = new_investigation(mint, pool)
        store.save_investigation(record)
        investigation_id = record["investigation_id"]

        def _run() -> None:
            started = time.monotonic()
            # Bounded execution: run the engine in a child thread
            # and join with a deadline (see INVESTIGATION_TIMEOUT_S).
            # On timeout the record reaches a truthful terminal
            # state ("failed", timed out) and the user can retry.
            # The child is a daemon: if it ever returns, nobody
            # reads its result, so it cannot resurrect the record
            # or create an inconsistent state.
            outcome: dict = {}

            def _work() -> None:
                # Budget gate (BRK-2026-12-04-02): the engine is
                # never invoked while the breaker refuses — the
                # refusal is recorded as the run's error, so the
                # record reaches "failed" with the plain-language
                # reason instead of the endpoint 503ing with no
                # record. Zero CoinGecko calls are spent here:
                # the check reads the cache only.
                try:
                    enforce_coingecko_budget(config)
                except BudgetRefused as exc:
                    logger.warning(json.dumps({
                        "event": "investigation_refused_budget",
                        "investigation_id": investigation_id,
                        "mint": mint,
                        "reason": str(exc),
                    }))
                    outcome["error"] = exc
                    return
                try:
                    outcome["fields"] = runner(mint, pool)
                except BaseException as exc:  # noqa: BLE001 - the
                    # worker must never die silently; the parent
                    # turns any failure into a terminal record.
                    outcome["error"] = exc

            worker = threading.Thread(
                target=_work,
                name=f"investigate-work-{investigation_id[:8]}",
                daemon=True,
            )
            worker.start()
            worker.join(timeout=INVESTIGATION_TIMEOUT_S)
            if worker.is_alive():
                record["status"] = "failed"
                record["error"] = (
                    f"Investigation timed out after "
                    f"{int(INVESTIGATION_TIMEOUT_S)}s without "
                    "returning; no report was produced — please retry."
                )
                record["duration_s"] = round(time.monotonic() - started, 1)
                _save_terminal(record)
                logger.warning(json.dumps({
                    "event": "investigation_timeout",
                    "investigation_id": investigation_id,
                    "mint": mint,
                    "timeout_s": INVESTIGATION_TIMEOUT_S,
                }))
                return
            if "error" in outcome:
                exc = outcome["error"]
                # The raw exception goes to the server log; the
                # stored record carries only the plain kind.
                raw = str(exc) or exc.__class__.__name__
                record["status"] = "failed"
                record["error"] = _plain_investigation_error(exc)
                record["duration_s"] = round(time.monotonic() - started, 1)
                _save_terminal(record)
                logger.info(json.dumps({
                    "event": "investigation_failed",
                    "investigation_id": investigation_id,
                    "mint": mint,
                    "error": raw,
                }))
                return
            fields = outcome["fields"]
            record.update(fields)
            record["status"] = fields.get("status", "completed")
            record["duration_s"] = round(time.monotonic() - started, 1)
            _save_terminal(record)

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
        # No-live-cost mode (E2, 3 Dec 2026): /health never triggers
        # a live CoinGecko /key call by default — a health-check loop
        # used to burn one credit per fresh process (the +2 credits
        # in Track 1's verification). Usage comes from the existing
        # cache when a fresh live value is present; otherwise it
        # reports the persisted last-known snapshot labelled
        # "snapshot" (within its freshness window) or "stale"
        # (past it, with its observation time) — never presented
        # as live — or "unavailable" when nothing is known
        # (founder decision 2, FD-2026-12-04-05). The live read is
        # re-enabled only with TAILPROOF_HEALTH_LIVE_USAGE=1
        # (config.health_live_usage).
        if config.health_live_usage:
            usage = get_coingecko_usage_live(config)
            if usage is None:
                coingecko = {
                    "status": "unavailable",
                    "used": None,
                    "limit": 500000,
                }
            else:
                coingecko = {"used": usage["used"], "limit": usage["limit"]}
        else:
            coingecko = coingecko_usage_status(config)
        return {
            "status": "ok",
            "version": __version__,
            "coingecko": coingecko,
            "store": getattr(store, "kind", "memory"),
            "database": _database_status(store),
            "queue": _queue_status(store),
        }

    @app.post("/api/investigate", status_code=202)
    def investigate(body: InvestigateRequest):
        try:
            mint = validate_mint_address(body.mint)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        try:
            record = start_investigation(mint, body.pool)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return {
            "investigation_id": record["investigation_id"],
            "status": "running",
        }

    @app.get("/api/investigations/{investigation_id}")
    def get_investigation(investigation_id: str):
        try:
            record = store.get_investigation(investigation_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"unknown investigation: {investigation_id}",
            )
        return record

    @app.get("/api/investigations")
    def list_investigations(limit: int = 20):
        limit = max(1, min(int(limit), 100))
        try:
            records = store.list_investigations(limit=limit)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        summaries = []
        for record in records:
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
        try:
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
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if session is None:
            # Unknown session id (e.g. after a restart with the memory
            # store): start a fresh session rather than failing the
            # turn. The response carries the new session id.
            session = new_session()
        try:
            return handle_assistant(
                store, tools, session, body.message.strip(),
                mint, investigation_id, retry=body.retry,
            )
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)

    # -- comparisons (Phase E Tier 1, compare-design §§4–5) ------------
    # Stored-report comparison only: zero CoinGecko calls, zero
    # re-investigation. The response-contract envelope wraps every
    # comparison response; meta carries the cached CoinGecko
    # budget status (reported, not enforced — see
    # backend/circuit_breaker.py). No refresh endpoint exists in
    # Tier 1 (explicitly excluded).

    def _comparison_meta(record: dict) -> dict:
        """Envelope meta for a comparison record."""
        evidence = []
        for slot in (record.get("slot_a") or {}, record.get("slot_b") or {}):
            evidence.append({
                "ref": slot.get("investigation_id"),
                "source": "stored investigation report",
            })
        return {
            "as_of": record.get("created_at"),
            "coverage": (
                "Two stored investigation reports compared as "
                "measured; no fresh data was fetched and no "
                "investigation was re-run."
            ),
            "limitations": list(record.get("comparability_warnings") or []),
            "evidence": evidence,
            "coingecko_budget": check_coingecko_budget(config),
        }

    @app.post("/api/comparisons", status_code=201)
    def create_comparison(body: CompareRequest):
        try:
            record_a = load_completed_investigation(
                store, body.investigation_a_id, "A"
            )
            record_b = load_completed_investigation(
                store, body.investigation_b_id, "B"
            )
        except ComparisonError as exc:
            raise HTTPException(
                status_code=exc.status_code, detail=str(exc)
            )
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        record = build_comparison(record_a, record_b)
        try:
            record = store.save_comparison(record)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, _comparison_meta(record))

    @app.get("/api/comparisons/{comparison_id}")
    def get_comparison(comparison_id: str):
        try:
            record = store.get_comparison(comparison_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"unknown comparison: {comparison_id}",
            )
        return envelope(record, _comparison_meta(record))

    @app.get("/api/comparisons")
    def list_comparisons(limit: int = 20):
        limit = max(1, min(int(limit), 100))
        try:
            records = store.list_comparisons(limit=limit)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(records, {
            "coverage": (
                "Stored comparisons, newest first; each compares two "
                "stored investigation reports as measured."
            ),
            "coingecko_budget": check_coingecko_budget(config),
        })

    @app.get("/api/investigations/{investigation_id}/transcript")
    def get_investigation_transcript(investigation_id: str):
        """Per-investigation assistant transcript (D7).

        ``{investigation_id, entries, truncated}``: entries are the
        stored turns in seq order, superseded retry entries
        excluded. 404 for an unknown investigation (checked first);
        a known investigation with no turns returns ``entries: []``.
        ``truncated`` is True when older turns were dropped by the
        10-turn cap — visible as the first returned entry having a
        seq above 1. Turns before this endpoint shipped have no
        server transcript, so they also return ``[]`` (pre-ship gap).
        """
        try:
            record = store.get_investigation(investigation_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"unknown investigation: {investigation_id}",
            )
        try:
            transcript = store.get_transcript(investigation_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        stored = transcript.get("entries", []) if transcript else []
        entries = [
            dict(e) for e in stored if not e.get("superseded")
        ]
        entries.sort(key=lambda e: e.get("seq", 0))
        truncated = bool(entries) and entries[0].get("seq", 1) > 1
        return {
            "investigation_id": investigation_id,
            "entries": entries,
            "truncated": truncated,
        }

    return app


app = create_app()
