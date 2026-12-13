"""Tailproof FastAPI backend — HTTP API over the shared engine.

Endpoints (the frontend builds against exactly this surface):

- ``GET /health`` → ``{"status": "ok", "version": "0.1.0",
  "coingecko": {"used": N, "limit": 500000},
  "store": "postgres" | "memory",
  "database": {"status": "ok" | "unavailable" | "not_configured"},
  "deployment": {"version", "commit_sha", "commit_source",
  "commit_branch", "environment", "railway_environment",
  "railway_service", "railway_deployment_id", "public_api_enabled",
  "health_live_usage", "llm_provider", "coingecko_key_configured",
  "telegram_configured"}}``.
  ``deployment`` (WS7 gap 65, spec §17 ID 65) records the exact
  deployed commit and the non-sensitive environment configuration
  so the running deployment can be identified from outside without
  the Railway dashboard: ``commit_sha`` comes from
  ``RAILWAY_GIT_COMMIT_SHA`` when Railway provides it, else the
  ``TAILPROOF_DEPLOY_SHA`` override, else the build-time
  ``backend/VERSION`` file, else the local git HEAD, else the
  honest ``"unknown"`` — never a fabricated SHA. ``commit_source``
  names which of those provided it. The deployment fields carry
  names and booleans only — never a secret, key, token, password
  or connection string. ``deployment`` is resolved once at startup
  (``backend/deployment.py``); a deployment's identity cannot
  change without a restart/redeploy.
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
  ``start_investigation`` starter (``backend/investigation_starter.py``,
  WS6 extraction with no behaviour change), so no entry point can
  bypass the breaker.
- ``GET /api/investigations/{id}`` → the investigation record
  (``running`` | ``completed`` | ``failed``); 404 when unknown.
  Report fields are present only when completed; ``error`` only
  when failed.
- ``GET /api/investigations`` → recent investigations, newest
  first (summary fields; ``?limit=`` default 20, max 100).
- ``POST /api/assistant`` ``{"session_id"?, "message", "mint"?,
  "investigation_id"?, "comparison"?, "retry"?}`` → ``{"session_id", "reply", "tool_calls",
  "evidence_refs", "provider", "fallback"}``. Session context
  (current mint/investigation) persists in the store, so a
  follow-up never requires repeating the mint. ``retry: true``
  re-asks the previous question: the old assistant entry is
  superseded instead of duplicating the user entry (D7).
  With ``"async_turn": true`` the turn is created as a WS1
  task and the request returns 202 immediately with the turn
  stub (D-INT-2); the answer is polled at
  ``GET /api/assistant/turns/{turn_id}`` (``GET
  /api/assistant/turns?session_id=…`` lists a session's
  turns for reload recovery).
  ``comparison`` (M-01) is a per-turn pair
  ``{"investigation_a_id", "investigation_b_id"}`` naming the two
  stored reports a comparison question is about; both ids are
  validated server-side (unknown → 404, not completed → 400)
  and the pair applies to that turn only — it is never written
  to the session, and no client-supplied session-slot mutation
  exists.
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
- ``GET /api/investigations/{id}/citations`` → every evidence
  entry and every evidence ref in the report resolved to a
  citation (endpoint URL, UTC timestamp, raw JSON excerpt,
  sha256, source); refs with no stored payload are reported
  ``missing``, never dropped (insight 05).
- ``GET /api/investigations/{id}/evidence/{filename}`` → the
  raw payload file for one citation; 404 when the record does
  not list it, hash-mismatch files are never served (insight 05).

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
import secrets
import threading
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from backend import __version__
from backend.agent_classification import classify_report
from backend.agent_memory import AgentMemory
from backend.agent_service import build_runtime
from backend.assistant_tasks import _session_owner, route_assistant_turn
from backend.assistant_turns import (
    TURN_SUBJECT_KIND,
    create_assistant_turn,
    reconcile_assistant_turns_at_startup,
    reconcile_turn,
    start_turn_run,
    turn_view,
)
from backend.tasks import is_terminal as _is_task_terminal
from backend.auth import (
    ApiKeyAuthenticator,
    AuthError,
    bearer_token,
    resolve_session_principal,
)
from backend.circuit_breaker import check_coingecko_budget
from backend.conclusion_revision import revise_stored_conclusion
from backend.investigation_starter import make_investigation_starter
from backend.judge import fixture_provenance, load_fixture_record
from backend.identity import (
    LINK_CODE_TTL_S,
    issue_telegram_link_code,
)
from backend.monitor_service import (
    EngineObservationCollector,
    MonitorService,
)
from backend.oidc import OidcClient, OidcError, oidc_tenant_id
from backend.public_api import (
    PublicError,
    PublicServices,
    cancel_subscription_op,
    cancel_task_op,
    continue_task_op,
    create_subscription_op,
    create_watch_rule_op,
    create_task_op,
    get_event_op,
    get_subscription_op,
    get_task_evidence_op,
    get_task_op,
    get_task_progress_op,
    get_task_result_op,
    list_events_op,
    list_check_log_op,
    list_observations_op,
    list_subscriptions_op,
    list_tasks_op,
    pause_subscription_op,
    preview_watch_rule_op,
    resume_subscription_op,
    start_task_run,
)
from backend.task_service import TaskService
from backend.comparison import (
    ComparisonError,
    build_comparison,
    load_completed_investigation,
)
from backend.time_comparison import build_time_comparison_for_mint
from backend.config import BackendConfig, load_backend_config
from backend.deployment import build_deployment_info
from backend.response_contract import envelope
from tailproof.identity.census import validate_completed_census_record
from tailproof.identity.owner_scan import (
    validate_completed_owner_scan_record,
)
from tailproof.identity.transfer_trace import (
    validate_transfer_trace_record,
)
from tailproof.identity.creator import validate_completed_creator_record
from tailproof.identity.originality import (
    validate_completed_originality_record,
)
from tailproof.identity.pool_creation import (
    validate_pool_creations_record,
)
from backend.engine import (
    coingecko_usage_status,
    get_coingecko_usage_live,
    run_investigation,
    seed_coingecko_usage_cache,
)
from backend.evidence_payload import build_evidence_router
from backend.store import create_store, new_investigation, new_session
from backend.task_service import recover_tasks
from backend.tools import build_tools
from tailproof.adversarial import build_adversarial_review
from tailproof.executable_liquidity import (
    build_executable_liquidity_from_report,
)
from tailproof.manipulation_cost import (
    build_manipulation_cost_from_report,
)
from tailproof.report import (
    is_pre_r1_conclusion,
    rederive_conclusion_for_serve,
    serve_time_concentration_view,
    serve_time_markdown_view,
    stored_conclusion_lock_contradicted,
    stored_conclusion_superseded,
)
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


class AssistantComparisonRequest(BaseModel):
    """Per-turn comparison context for POST /api/assistant (M-01).

    Both slot ids are explicit and required together. The pair is
    validated server-side (both investigations must exist and be
    completed, exactly like POST /api/comparisons) and applies to
    THIS turn only: it is never written to the session. There is
    deliberately no field that sets session comparison slots —
    a client must not be able to rebind a session's stored slots.
    """

    investigation_a_id: str
    investigation_b_id: str


class AssistantRequest(BaseModel):
    session_id: str | None = None
    message: str
    mint: str | None = None
    investigation_id: str | None = None
    # Per-turn comparison context (M-01): both stored reports the
    # question is about. Validated in the endpoint; see
    # AssistantComparisonRequest. Absent means "no comparison
    # context supplied with this turn" (session slots, set only by
    # a server-side compare_tokens execution, still apply).
    comparison: AssistantComparisonRequest | None = None
    # True when the frontend re-asks the previous question: the
    # backend supersedes the old assistant entry instead of
    # appending a duplicate user entry (D7 §5).
    retry: bool = False
    # Product-wide presentation mode (founder, 11 Dec 2026):
    # wording only — beginner gist-first plain words, professional
    # full detail. Never changes evidence or figures.
    audience_mode: str = "beginner"
    # D-INT-2 (async turns): when true the turn is created as a
    # WS1 task and this request returns 202 immediately with the
    # turn stub; the answer is polled at
    # GET /api/assistant/turns/{turn_id}. When false (default)
    # the turn runs inline and returns 200 with the reply, as
    # before — the Telegram worker and existing callers keep
    # that path.
    async_turn: bool = False
    # Idempotency key for async turns (a header
    # ``Idempotency-Key`` wins over this field): creating twice
    # with the same key returns the original turn, never a
    # duplicate execution.
    idempotency_key: str | None = None


class CompareRequest(BaseModel):
    investigation_a_id: str
    investigation_b_id: str


class TaskCreateRequest(BaseModel):
    objective: str
    success_criteria: list[str] | None = None
    constraints: dict | None = None
    budgets: dict | None = None
    requested_output: str | None = None
    idempotency_key: str | None = None


class WatchRuleRequest(BaseModel):
    mint: str | None = None
    rule_text: str
    pool: str | None = None
    notify_channels: dict | None = None
    idempotency_key: str | None = None
    preview_expires_at: str | None = None


class SubscriptionCreateRequest(BaseModel):
    mint: str
    pool: str | None = None
    objective: str = ""
    conditions: list[dict] | None = None
    cadence_seconds: int | None = None
    cooldown_seconds: int | None = None
    notify_channels: dict | None = None
    expires_at: str | None = None


class LogoutRequest(BaseModel):
    session_id: str | None = None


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


def _evidence_coverage_summary(classification: dict) -> dict | None:
    """Project the stored WS3 classification to a list-size shape.

    Master-closure C3. Returns None when the record carries no
    stored classification (running / failed / legacy record) —
    the list never recomputes a classification and never reports
    zero coverage for a record that was never classified. When
    present, the shape is additive and backward-compatible: the
    five coverage areas (``token_identity``, ``pool_discovery``,
    ``market_context``, ``liquidity_measurement``,
    ``on_chain_evidence`` — see
    ``backend.agent_classification._coverage_matrix``) with their
    stored status, plus claim counts by evidence classification
    (VERIFIED / OBSERVED / INFERRED / UNKNOWN) counted from the
    stored claims. Pure projection of already-fetched record
    data: no extra store read, no recomputation.
    """
    if not isinstance(classification, dict) or not classification:
        return None
    coverage = classification.get("coverage")
    claims = classification.get("claims")
    if not isinstance(coverage, list) and not isinstance(claims, list):
        return None
    areas = [
        {"area": entry.get("area"), "status": entry.get("status")}
        for entry in (coverage or [])
        if isinstance(entry, dict)
    ]
    counts: dict[str, int] = {}
    for claim in claims or []:
        if not isinstance(claim, dict):
            continue
        label = claim.get("classification") or "UNKNOWN"
        counts[label] = counts.get(label, 0) + 1
    return {
        "areas": areas,
        "claims_by_classification": counts,
    }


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


def _latest_completed_creator_record(store, mint: str) -> dict | None:
    """Latest completed creator record for ``mint``, or None.

    The durable path for the creator walk: a completed walk is
    stored in the investigation report data (``report["creator"]``)
    and therefore persists in Postgres with the investigation
    record. The next investigation for the same mint reuses it
    with zero walk calls instead of re-paging the mint's history.
    The in-flight ``checkpoints/`` file sits next to the evidence
    store (``BackendConfig.checkpoint_dir``) — on the Railway
    volume in the production layout, ephemeral only when the
    evidence dir itself is; this Postgres lookup survives a
    deploy regardless of layout. Best-effort: a store failure
    or an invalid record is the same as no record (the walk runs instead). Never
    raises. ``list_investigations`` is newest-first, so the first
    match for the mint is the latest.
    """
    if not mint:
        return None
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - lookup is best-effort
        logger.warning(json.dumps({
            "event": "creator_prior_record_list_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("mint") != mint:
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        creator = report.get("creator")
        if validate_completed_creator_record(creator, mint):
            return dict(creator)
    return None


def _latest_completed_census_record(store, mint: str) -> dict | None:
    """Latest completed holder-census record for ``mint``, or None.

    The durable path for the census: a completed census is
    stored in the investigation report data
    (``report["holder_census"]``, normalized) and therefore
    persists in Postgres with the investigation record. The
    next investigation for the same mint reuses it with zero
    DAS calls when it was observed within 24 hours — the
    freshness decision itself lives in
    ``tailproof.identity.census.resolve_holder_census``; this
    lookup returns the latest validated completed record
    regardless of age, mirroring
    :func:`_latest_completed_creator_record`, and the reuse
    decision re-fetches when it is stale. The in-flight
    ``checkpoints/`` file sits next to the evidence store
    (``BackendConfig.checkpoint_dir``) — on the Railway volume
    in the production layout; this Postgres lookup survives a
    deploy regardless of layout. Best-effort: a store failure
    or an invalid record is the same as no record (the walk runs instead). Never
    raises. ``list_investigations`` is newest-first, so the
    first match for the mint is the latest.
    """
    if not mint:
        return None
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - lookup is best-effort
        logger.warning(json.dumps({
            "event": "census_prior_record_list_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("mint") != mint:
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        census = report.get("holder_census")
        if validate_completed_census_record(census, mint):
            return dict(census)
    return None


def _latest_completed_owner_scan_record(store, mint: str) -> dict | None:
    """Latest completed owner-scan record for ``mint``, or None.

    The durable path for the owner scan: a completed scan is
    stored in the investigation report data
    (``report["owner_scan"]``, normalized) and therefore
    persists in Postgres with the investigation record. The
    next investigation for the same mint reuses it with zero
    RPC calls when it was observed within 24 hours AND was
    computed from the same census snapshot — the freshness and
    snapshot decisions themselves live in
    ``tailproof.identity.owner_scan.resolve_owner_scan``; this
    lookup returns the latest validated completed record
    regardless of age, mirroring
    :func:`_latest_completed_census_record`, and the reuse
    decision re-scans when it is stale or snapshot-mismatched.
    The in-flight ``checkpoints/`` file sits next to the evidence
    store (``BackendConfig.checkpoint_dir``) — on the Railway
    volume in the production layout; this Postgres lookup
    survives a deploy regardless of layout. Best-effort: a store failure
    or an invalid record is the same as no record (the scan runs
    instead). Never raises. ``list_investigations`` is
    newest-first, so the first match for the mint is the latest.
    """
    if not mint:
        return None
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - lookup is best-effort
        logger.warning(json.dumps({
            "event": "owner_scan_prior_record_list_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("mint") != mint:
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        scan = report.get("owner_scan")
        if validate_completed_owner_scan_record(scan, mint):
            return dict(scan)
    return None


def _latest_transfer_trace_record(store, mint: str) -> dict | None:
    """Latest transfer-trace record for ``mint``, or None.

    The durable path for the transfer trace: a trace record is
    stored in the investigation report data
    (``report["transfer_trace"]``, normalized) and therefore
    persists in Postgres with the investigation record. Unlike
    the creator/census/owner-scan lookups, which return only
    completed records, this lookup returns the latest
    structurally valid record whether complete or incomplete:
    a creator-scale wallet cannot complete its trace in one
    run, so the durable resume state (cursor + transfers found
    so far) must survive a deploy — otherwise the walk would
    restart at the newest 1,000 signatures after every deploy
    and never progress. The reuse/refresh/resume decision
    itself lives in
    ``tailproof.identity.transfer_trace.resolve_transfer_trace``:
    a complete record observed within 24 hours is reused with
    zero RPC calls, a stale complete record refreshes
    incrementally, and an incomplete record resumes from its
    cursor. The in-flight ``checkpoints/`` file sits next to
    the evidence store (``BackendConfig.checkpoint_dir``) — on the Railway
    volume in the production layout; this Postgres lookup
    survives a deploy regardless of layout. Best-effort: a store failure
    or an invalid record is the same as no record (the trace runs
    instead). Never raises. ``list_investigations`` is
    newest-first, so the first match for the mint is the latest.
    """
    if not mint:
        return None
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - lookup is best-effort
        logger.warning(json.dumps({
            "event": "transfer_trace_prior_record_list_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("mint") != mint:
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        trace = report.get("transfer_trace")
        if validate_transfer_trace_record(trace, mint):
            return dict(trace)
    return None


def _latest_completed_pool_creations_record(store, mint: str) -> dict | None:
    """Latest pool-creation record for ``mint``, or None.

    The durable path for the pool-creation walk: a record is
    stored in the investigation report data
    (``report["pool_creations"]``) and therefore persists in
    Postgres with the investigation record. Like the transfer-
    trace lookup this returns the latest structurally valid
    record whether complete or incomplete: a heavy pool cannot
    complete its oldest-signature walk in one run, so the
    durable resume state (per-pool cursors + attested entries
    so far) must survive a deploy — otherwise the walk would
    restart at the newest 1,000 signatures after every deploy
    and never progress. The reuse/resume decision itself lives
    in ``tailproof.identity.pool_creation.resolve_pool_creations``:
    completed per-pool entries are reused with zero RPC calls
    and incomplete entries resume from their stored cursors.
    The in-flight ``checkpoints/`` file sits next to the evidence
    store (``BackendConfig.checkpoint_dir``) — on the Railway
    volume in the production layout, ephemeral only when the
    evidence dir itself is; this Postgres lookup survives a
    deploy regardless of layout. Best-effort: a store failure
    or an invalid record is the same as no record (the walk runs instead). Never
    raises. ``list_investigations`` is newest-first, so the first
    match for the mint is the latest.
    """
    if not mint:
        return None
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - lookup is best-effort
        logger.warning(json.dumps({
            "event": "pool_creations_prior_record_list_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("mint") != mint:
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        pool_creations = report.get("pool_creations")
        if validate_pool_creations_record(pool_creations, mint):
            return dict(pool_creations)
    return None


def _latest_completed_originality_record(store, mint: str) -> dict | None:
    """Latest completed same-symbol ordering record for ``mint``.

    The durable path for the ordering search: a complete record
    is stored in the investigation report data
    (``report["originality"]``) and therefore persists in
    Postgres with the investigation record. The next
    investigation for the same mint reuses it with zero
    CoinGecko calls when it was observed within 24 hours — the
    freshness decision itself lives in
    ``tailproof.identity.originality.resolve_originality``; this
    lookup returns the latest validated completed record
    regardless of age, mirroring
    :func:`_latest_completed_creator_record`, and the reuse
    decision re-searches when it is stale. The in-flight
    checkpoint state sits next to the evidence store
    (``BackendConfig.checkpoint_dir``) — on the Railway
    volume in the production layout; this Postgres lookup
    survives a deploy regardless of layout. Best-effort: a store
    failure or an invalid record is the same as no record (the
    search runs instead). Never raises. ``list_investigations``
    is newest-first, so the first match for the mint is the
    latest.
    """
    if not mint:
        return None
    try:
        records = store.list_investigations(limit=1000)
    except Exception as exc:  # noqa: BLE001 - lookup is best-effort
        logger.warning(json.dumps({
            "event": "originality_prior_record_list_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
        return None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("mint") != mint:
            continue
        report = record.get("report")
        if not isinstance(report, dict):
            continue
        originality = report.get("originality")
        if validate_completed_originality_record(originality, mint):
            return dict(originality)
    return None


def _record_direct_memory(store, record: dict) -> dict:
    """WS6 (item 3): record a direct POST /api/investigate run in
    WS3 memory.

    Only persisted observations are recorded — verdict, finding
    labels, evidence refs, identity, pools — never model prose
    as fact. The owner is ``"direct"``: the direct endpoint is
    the pre-auth product surface, so its investigations share
    one owner bucket (tenant isolation for direct investigations
    arrives with the decision-6 auth provider; the authorized
    API/MCP surface records under the tenant id instead, via
    the runtime). Best-effort: a memory failure never fails the
    investigation, and the outcome is recorded on the record.
    """
    report = record.get("report") or {}
    identity = report.get("identity") or {}
    refs: list[str] = []
    for finding in report.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        for ref in finding.get("evidence_refs") or []:
            if ref not in refs:
                refs.append(ref)
    for obs in report.get("liquidity_observations") or []:
        if not isinstance(obs, dict):
            continue
        for ref in obs.get("evidence_refs") or []:
            if ref not in refs:
                refs.append(ref)
    pools = [
        p.get("address")
        for p in (identity.get("pools") or [])
        if isinstance(p, dict) and p.get("address")
    ]
    try:
        outcome = AgentMemory(store).record_investigation(
            owner="direct",
            mint=record.get("mint"),
            task_id=None,
            investigation_id=record.get("investigation_id"),
            verdict=record.get("verdict"),
            status=record.get("status"),
            finding_labels=[
                f.get("label")
                for f in (report.get("findings") or [])
                if isinstance(f, dict) and f.get("label")
            ],
            evidence_refs=refs,
            name=identity.get("name"),
            symbol=identity.get("symbol"),
            decimals=identity.get("decimals"),
            confidence=identity.get("confidence"),
            pools=pools,
        )
        return {
            "recorded": True,
            "history_id": outcome["history"]["history_id"],
            "pruned": outcome["pruned"],
        }
    except Exception as exc:  # noqa: BLE001 - never fail the run
        logger.warning(json.dumps({
            "event": "direct_memory_record_failed",
            "investigation_id": record.get("investigation_id"),
            "error": str(exc) or exc.__class__.__name__,
        }))
        return {"recorded": False, "error": str(exc)}


def _on_investigation_completed(store, record: dict, source: str) -> None:
    """WS6 completion hook (item 2 + item 3), called by the
    investigation starter after a run completes successfully.

    - Classification (item 2): the WS3 classified output
      (claims, coverage matrix, completion status, action trace)
      is attached to the stored report as
      ``record["classification"]``, so every interface that reads
      the record — web, Telegram, API, MCP — sees the same
      coverage/trace/completion. Without an evaluator record
      (direct engine runs have none) the completion status is
      ``unknown`` with its reason, never assumed complete.
    - Memory (item 3): direct (``source == "direct"``)
      investigations are recorded in WS3 memory. Agent-runtime
      and monitoring investigations are NOT recorded here — the
      runtime records its own runs under the task owner, and
      monitoring observations are not user investigations.
    - Conclusion revision (R6, 11 Dec 2026): when a prior
      completed investigation exists for the same mint, the
      stored conclusion is re-evaluated deterministically from
      this run's evidence — the current conclusion, revision
      provenance and preserved history land on this record, and
      the prior record is annotated superseded (see
      ``backend/conclusion_revision.py``). Applies to every
      source: direct, agent-runtime follow-ups and monitoring
      follow-up investigations all bring new evidence to a mint.
    One save persists the additions; a failure is logged and
    the completed record stands.
    """
    revise_stored_conclusion(store, record, source)
    try:
        record["classification"] = classify_report(
            record.get("report")
        )
    except Exception as exc:  # noqa: BLE001 - classification is advisory
        logger.warning(json.dumps({
            "event": "classification_failed",
            "investigation_id": record.get("investigation_id"),
            "error": str(exc) or exc.__class__.__name__,
        }))
    if source == "direct":
        record["memory_recorded"] = _record_direct_memory(store, record)
    try:
        store.save_investigation(record)
    except Exception as exc:  # noqa: BLE001 - the record already stands
        logger.warning(json.dumps({
            "event": "investigation_completion_save_failed",
            "investigation_id": record.get("investigation_id"),
            "error": str(exc) or exc.__class__.__name__,
        }))


def create_app(
    *,
    config: BackendConfig | None = None,
    store=None,
    engine_runner=None,
    degraded_runner=None,
    task_service=None,
    agent_runtime=None,
    monitor_service=None,
    public_services=None,
    deployment_info: dict | None = None,
    oidc_client=None,
    assistant_route_fn=None,
) -> FastAPI:
    """Build the app. ``store`` / ``engine_runner`` are injectable for tests.

    ``deployment_info`` is injectable for tests; the default
    resolves the deployed commit + environment configuration once
    at startup (``backend/deployment.py``) and ``/health`` reports
    it under ``"deployment"`` (WS7 gap 65, spec §17 ID 65).

    ``engine_runner(mint, pool)`` runs one investigation through the
    engine and returns its record fields (status ``completed`` plus
    verdict/report/evidence, or raises). The default wraps
    :func:`backend.engine.run_investigation`.

    ``degraded_runner(mint, pool, reason)`` runs one investigation
    with CoinGecko blocked (WS7 gap 46) and is invoked by the
    starter when the budget breaker refuses the CoinGecko spend.
    The default wraps :func:`backend.engine.run_investigation`
    with ``coingecko_blocked=True`` — but only when no
    ``engine_runner`` was injected: an injected runner is a test
    harness, and the harness opts into degraded simulation
    explicitly by passing ``degraded_runner`` (with no degraded
    runner, a refusal keeps the legacy terminal-``failed``
    record). Production (no injected runner) always gets the
    real degraded runner.

    ``task_service`` / ``agent_runtime`` / ``monitor_service`` /
    ``public_services`` are injectable for tests; the defaults build
    the WS1 task service, the WS2 runtime (deterministic planner
    unless a provider is configured), the WS5 monitor service over
    the budget-gated engine collector, and the WS6 authorized
    public operations over them. ``assistant_route_fn`` is
    injectable for tests (D-INT-2: the async turn worker's
    router); the default is ``route_assistant_turn``.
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
    def _default_runner(mint, pool):
        # Prior-record lookups run inside the starter's 600s
        # window; their elapsed time counts against the engine's
        # investigation time budget.
        started = time.monotonic()
        priors = dict(
            prior_creator_record=_latest_completed_creator_record(
                store, mint),
            prior_census_record=_latest_completed_census_record(
                store, mint),
            prior_owner_scan_record=(
                _latest_completed_owner_scan_record(store, mint)),
            prior_trace_record=_latest_transfer_trace_record(
                store, mint),
            prior_pool_creations_record=(
                _latest_completed_pool_creations_record(store, mint)),
            prior_originality_record=(
                _latest_completed_originality_record(store, mint)),
        )
        return run_investigation(
            mint, pool, config,
            elapsed_before_s=time.monotonic() - started,
            **priors,
        )

    runner = engine_runner or _default_runner
    # Degraded mode (WS7 gap 46): the production default runs a
    # budget-refused investigation on Solana evidence. An injected
    # engine_runner is a test harness — it opts into degraded
    # simulation explicitly via degraded_runner (see docstring).
    if degraded_runner is None and engine_runner is None:
        def _default_degraded_runner(mint, pool, reason):
            started = time.monotonic()
            priors = dict(
                prior_creator_record=_latest_completed_creator_record(
                    store, mint),
                prior_census_record=_latest_completed_census_record(
                    store, mint),
                prior_owner_scan_record=(
                    _latest_completed_owner_scan_record(store, mint)),
                prior_trace_record=_latest_transfer_trace_record(
                    store, mint),
                prior_pool_creations_record=(
                    _latest_completed_pool_creations_record(
                        store, mint)),
            )
            return run_investigation(
                mint, pool, config,
                coingecko_blocked=True,
                coingecko_block_reason=reason,
                elapsed_before_s=time.monotonic() - started,
                **priors,
            )

        degraded_runner = _default_degraded_runner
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

    # The investigation starter is the shared choke point for every
    # investigation start (WS6: extracted to
    # backend/investigation_starter.py with no behaviour change, so
    # the MCP server can use it without importing this app module).
    # The completion hook attaches the WS3 classification to the
    # stored report and records direct investigations in memory
    # (see _on_investigation_completed).
    start_investigation = make_investigation_starter(
        store, runner, config,
        on_completed=lambda record, source: (
            _on_investigation_completed(store, record, source)
        ),
        degraded_runner=degraded_runner,
    )

    # Entry-point sources: the starter's default source is
    # "direct" (POST /api/investigate). Agent-runtime and
    # monitoring starts are labelled at the call site so the
    # completion hook can tell them apart — the runtime records
    # its own runs in memory under the task owner, and monitoring
    # observations are not user investigations.
    def _agent_start(mint, pool=None):
        return start_investigation(mint, pool, source="agent_runtime")

    def _monitor_start(mint, pool=None):
        return start_investigation(mint, pool, source="monitoring")

    tools = build_tools(store, _agent_start)
    # WS1 task service + WS2 agent runtime (the WS6 seam: the
    # assistant endpoint and the public task routes run through
    # these, never through a second planner or engine).
    task_service = task_service or TaskService(store)
    agent_runtime = agent_runtime or build_runtime(
        task_service, store, _agent_start
    )
    # G55-A: this MonitorService is CRUD-only (subscription
    # create/list/get/pause/resume/cancel + event/observation
    # reads for the public routes). It deliberately has NO
    # runtime attached and never runs the observation loop — the
    # single shared monitoring worker (backend/monitor_worker.py)
    # owns run_due / run_next_observation / process_pending_follow_ups
    # and is the only place the runtime is attached to a monitor
    # service. The collector stays: subscription creation still
    # needs a baseline observation through the budget-gated
    # starter. An event detected by the worker is investigated
    # there; an event left awaiting_investigation is picked up
    # by the worker's process_pending_follow_ups.
    monitor_service = monitor_service or MonitorService(
        store, task_service,
        collector=EngineObservationCollector(_monitor_start, store),
    )
    public_services = public_services or PublicServices(
        store=store,
        tasks=task_service,
        monitor=monitor_service,
        run_task=lambda task_id: start_task_run(
            task_service, agent_runtime, task_id,
            worker_prefix="api",
        ),
    )
    authenticator = ApiKeyAuthenticator(config.api_keys)
    # WS7 gap 65 (spec §17 ID 65): the deployed commit + environment
    # configuration, resolved once at startup — a deployment's
    # identity cannot change without a restart/redeploy, and
    # /health must stay cheap (no git subprocess per probe).
    deployment = deployment_info or build_deployment_info(
        config, version=__version__
    )
    app.state.config = config
    app.state.deployment_info = dict(deployment)
    app.state.store = store
    app.state.tools = tools
    app.state.start_investigation = start_investigation
    app.state.task_service = task_service
    app.state.agent_runtime = agent_runtime
    # D-INT-2: the router the async turn worker executes.
    # Injectable for tests (a slow/failing fake proves the
    # request path unblocks); the default is the real router.
    app.state.assistant_route_fn = (
        assistant_route_fn or route_assistant_turn
    )
    # D-INT-2 startup sweep (after recover_tasks, after the
    # tools exist): interrupted turns fail honestly, completed
    # turns finish from their checkpoint, never-started turns
    # respawn. Best-effort — a sweep failure is logged and
    # startup continues.
    try:
        reconcile_assistant_turns_at_startup(
            store, task_service, tools,
            route_fn=app.state.assistant_route_fn,
            runtime=agent_runtime,
            run_task=lambda task_id: start_task_run(
                task_service, agent_runtime, task_id,
                worker_prefix="assistant",
            ),
        )
    except Exception as exc:  # noqa: BLE001 - startup must not fail
        logger.warning(json.dumps({
            "event": "assistant_turn_startup_sweep_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))
    app.state.monitor_service = monitor_service
    app.state.public_services = public_services
    app.state.authenticator = authenticator
    # G55-B: injectable OIDC client (tests inject a client over a
    # mocked provider); None means "build lazily from config on
    # first login" — discovery is fetched once and cached.
    app.state.oidc_client = oidc_client

    def _oidc_client():
        """The OIDC client for this app, or None when login is
        not configured. Discovery is fetched once per process."""
        client = app.state.oidc_client
        if client is not None:
            return client
        if not config.oidc_configured:
            return None
        try:
            client = OidcClient.discover(
                config.oidc_issuer,
                client_id=config.oidc_client_id,
                client_secret=config.oidc_client_secret,
                redirect_uri=config.oidc_redirect_uri,
            )
        except OidcError as exc:
            logger.warning(json.dumps({
                "event": "oidc_discovery_failed",
                "error": str(exc),
            }))
            return None
        app.state.oidc_client = client
        return client

    # -- endpoints ----------------------------------------------------------
    # Insight 05 (raw-payload citations): the citations router resolves
    # every evidence entry and every evidence ref in a report to a
    # citation (endpoint URL, UTC timestamp, raw JSON excerpt, sha256,
    # source) and serves the raw payload files. It is the first
    # APIRouter in this app — every other endpoint is defined inline
    # below — and it reads the same store record as
    # GET /api/investigations/{id}, so no wider surface.
    app.include_router(build_evidence_router(store, config.evidence_dir))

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
                # Labelled with status + observation time
                # (criterion-10 accounting fix): a value served
                # from the 60 s cache is as of observed_at, which
                # can be mid-investigation — never present it as
                # a fresh total. See backend/engine.py's three-
                # counters note.
                coingecko = {
                    "status": (
                        "cached"
                        if usage.get("served_from_cache")
                        else "live"
                    ),
                    "used": usage["used"],
                    "limit": usage["limit"],
                }
                if usage.get("observed_at"):
                    coingecko["observed_at"] = usage["observed_at"]
        else:
            coingecko = coingecko_usage_status(config)
        public_api = {
            "enabled": config.public_api_enabled,
            "keys_configured": len(config.api_keys),
            # Non-secret boolean only: whether OIDC login (and
            # therefore session-based web access to the public
            # surface) is fully configured, client secret
            # included. Lets the founder verify login readiness
            # from /health without the Railway dashboard.
            "oidc_configured": config.oidc_configured,
        }
        try:
            monitoring = monitor_service.monitor_stats()
        except Exception:  # noqa: BLE001 - health must never fail here
            monitoring = {"status": "unavailable"}
        try:
            # WS7 IDs 61/63: worker liveness + scheduler loop
            # state, read from the heartbeat the shared worker
            # writes per tick. "unknown" when no heartbeat has
            # ever been written — never "healthy" by default.
            worker_health = monitor_service.worker_health()
            scheduler_health = monitor_service.scheduler_health()
        except Exception:  # noqa: BLE001 - health must never fail here
            worker_health = {"status": "unavailable"}
            scheduler_health = {"status": "unavailable"}
        return {
            "status": "ok",
            "version": __version__,
            "deployment": dict(deployment),
            "coingecko": coingecko,
            "store": getattr(store, "kind", "memory"),
            "database": _database_status(store),
            "queue": _queue_status(store),
            "public_api": public_api,
            "monitoring": monitoring,
            "worker": worker_health,
            "scheduler": scheduler_health,
            # WS7 gap 46: whether a budget-refused investigation
            # degrades to a Solana-only run instead of failing.
            # True exactly when the starter was wired with a
            # degraded runner (production default; see
            # create_app). The Telegram worker reads this flag to
            # decide whether a budget refusal may proceed degraded.
            "degraded_investigations": degraded_runner is not None,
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
        # L1 conclusion block (readability programme, founder D0),
        # extended by R1 serve-time re-derivation (V4 remedy (a)):
        # records completed before the conclusion existed gain it at
        # serve time, derived from their own stored report dict by
        # the same builder build_report uses — one implementation,
        # so the served conclusion can never disagree with a fresh
        # report's. Records whose stored conclusion is pre-R1
        # shaped (a D4 ``lean``, no ``direction``) are re-derived
        # the same way, so the live API stops serving stale
        # pre-R1 conclusions. R1-shaped stored conclusions serve
        # as-is. The stored record is never rewritten (copy on
        # write); the frozen judge fixture route below is untouched.
        # The re-derivation consults the report's liquidity-lock
        # record, so a lock-determined record never re-serves the
        # lock-unknown phrase — including an R1-shaped stored
        # conclusion that still contradicts the lock record (R4):
        # the same view-correcting re-derivation serves both
        # cases. Best-effort: a record too malformed to derive
        # from is still served as stored, without a conclusion
        # (or with its stored conclusion, for the pre-R1 case).
        report = record.get("report") if isinstance(record, dict) else None
        # Vault concentration (founder ruling 11 Dec 2026): the
        # served census/largest-accounts view carries current
        # pool-vault labelling (any quote asset) and the
        # vault-excluded top-10 figure. Copy-on-write; the
        # stored record is never rewritten. The served
        # report_markdown is corrected the same way (D2), so
        # it cannot contradict the served conclusion.
        if isinstance(report, dict):
            try:
                viewed = serve_time_concentration_view(report)
                if viewed is not report:
                    record = {**record, "report": viewed}
                    report = viewed
                markdown = serve_time_markdown_view(
                    record.get("report_markdown"), report
                )
                if markdown != record.get("report_markdown"):
                    record = {**record, "report_markdown": markdown}
            except Exception as exc:  # noqa: BLE001 - serve as stored
                logger.warning(json.dumps({
                    "event": "concentration_view_failed",
                    "investigation_id": investigation_id,
                    "error": str(exc) or exc.__class__.__name__,
                }))
        if isinstance(report, dict) and (
            "conclusion" not in report
            or is_pre_r1_conclusion(report.get("conclusion"))
            or stored_conclusion_lock_contradicted(report)
            or stored_conclusion_superseded(report)
        ):
            try:
                record = {
                    **record,
                    "report": {
                        **report,
                        "conclusion": rederive_conclusion_for_serve(report),
                    },
                }
                report = record["report"]
                # The adversarial review challenges the conclusion
                # actually served: when the conclusion was
                # re-derived, a stored review challenging the old
                # concentration figure is re-derived too, from
                # the served report, by the same builder.
                if "adversarial_review" in report:
                    try:
                        record = {
                            **record,
                            "report": {
                                **report,
                                "adversarial_review": (
                                    build_adversarial_review(report)
                                ),
                            },
                        }
                        report = record["report"]
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(json.dumps({
                            "event": "adversarial_rederive_failed",
                            "investigation_id": investigation_id,
                            "error": (
                                str(exc) or exc.__class__.__name__
                            ),
                        }))
            except Exception as exc:  # noqa: BLE001 - serve as stored
                logger.warning(json.dumps({
                    "event": "conclusion_derive_failed",
                    "investigation_id": investigation_id,
                    "error": str(exc) or exc.__class__.__name__,
                }))
        # Ko-Rema executable-liquidity first slice: records stored
        # before the section existed gain it at serve time, derived
        # deterministically from their own stored exit tiers and
        # discovered-pool list by the same builder build_report
        # uses. No provider call, no fresh investigation, stored
        # record never rewritten. Best-effort like the conclusion
        # derivation above.
        if isinstance(report, dict) and "executable_liquidity" not in report:
            try:
                record = {
                    **record,
                    "report": {
                        **report,
                        "executable_liquidity": (
                            build_executable_liquidity_from_report(report)
                        ),
                    },
                }
                report = record["report"]
            except Exception as exc:  # noqa: BLE001 - serve as stored
                logger.warning(json.dumps({
                    "event": "executable_liquidity_derive_failed",
                    "investigation_id": investigation_id,
                    "error": str(exc) or exc.__class__.__name__,
                }))
        # Ko-Rema manipulation cost: same serve-time derivation
        # from the stored tiers, pool list, price-verification
        # pairs (or the stored CoinGecko request log for the
        # spot observation time, D-11). Stored record never
        # rewritten; best-effort like the derivations above.
        # Runs before the adversarial review below so the review
        # challenges the manipulation-cost figures actually
        # served, matching generation time in build_report.
        if isinstance(report, dict) and "manipulation_cost" not in report:
            try:
                record = {
                    **record,
                    "report": {
                        **report,
                        "manipulation_cost": (
                            build_manipulation_cost_from_report(
                                report,
                                coingecko_request_records=(
                                    record.get(
                                        "coingecko_request_records")
                                    if isinstance(record, dict)
                                    else None
                                ),
                            )
                        ),
                    },
                }
                report = record["report"]
            except Exception as exc:  # noqa: BLE001 - serve as stored
                logger.warning(json.dumps({
                    "event": "manipulation_cost_derive_failed",
                    "investigation_id": investigation_id,
                    "error": str(exc) or exc.__class__.__name__,
                }))
        # Ko-Rema adversarial investigation, bounded first slice:
        # records stored before the review existed gain it at
        # serve time, derived deterministically from their own
        # stored report dict (after the conclusion,
        # executable-liquidity and manipulation-cost derivations
        # above, so the review challenges exactly what is
        # served) by the same builder build_report uses.
        # Report-only: it never edits the conclusion, the stored
        # record is never rewritten, and no investigation or
        # provider call runs. Best-effort like the derivations
        # above.
        if isinstance(report, dict) and "adversarial_review" not in report:
            try:
                record = {
                    **record,
                    "report": {
                        **report,
                        "adversarial_review": (
                            build_adversarial_review(report)
                        ),
                    },
                }
            except Exception as exc:  # noqa: BLE001 - serve as stored
                logger.warning(json.dumps({
                    "event": "adversarial_review_derive_failed",
                    "investigation_id": investigation_id,
                    "error": str(exc) or exc.__class__.__name__,
                }))
        return record

    # Judge verification (insights-programme lane 7): the frozen
    # seeded JOB record, served with its provenance. Public, no
    # auth — the record is already served publicly at
    # /api/investigations/{id}. Reads local files only: no engine
    # run, no provider call, no store access, so it answers with
    # the providers disabled or the network unavailable. It is a
    # distinct literal path, so it never collides with the
    # /api/investigations/{investigation_id} parameter route.
    @app.get("/api/judge/fixture")
    def get_judge_fixture():
        return {
            "record": load_fixture_record(),
            "provenance": fixture_provenance(),
        }

    @app.get("/api/investigations")
    def list_investigations(limit: int = 20):
        limit = max(1, min(int(limit), 100))
        try:
            records = store.list_investigations(limit=limit)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        summaries = []
        for record in records:
            classification = record.get("classification") or {}
            completion = classification.get("completion") or {}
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
                # WS6: the WS3 completion status rides on the
                # summary so list views can show it without
                # fetching every record (None until the run
                # completes and the classification is attached).
                "completion_status": completion.get("status"),
                # Master-closure C3: the stored WS3 evidence
                # coverage, projected small (per-area status +
                # claim counts by classification) so a list view
                # can show what each report establishes without
                # fetching every record. None when no stored
                # classification exists (running / failed /
                # legacy unclassified record) — never computed
                # on the fly here, and never zero-filled: a
                # missing classification is missing, not empty
                # coverage. No "objective" field: the list does
                # not project one (F4 stores the objective on
                # the investigation record itself, for task-backed
                # runs; direct investigations have none), so a
                # list field for it would be invented data on
                # most rows.
                "evidence_coverage": _evidence_coverage_summary(
                    classification
                ),
            })
        return summaries

    @app.get("/api/llm/health")
    def llm_health(refresh: bool = False):
        """AI-layer provider status (Stage 2, 6 Dec 2026).

        The configured provider chain (Groq primary, OpenRouter
        optional secondary), each provider's health probe (GET
        /models — a metadata call, no chat tokens, no
        investigation cost) and its usage counters (requests,
        tokens, errors, rate-limit hits). Health probes are
        cached for 60s unless ``refresh=true``. No key value is
        ever included; the endpoint carries no user data and no
        credentials, like /health. Gemini is hard-excluded and
        never appears here.
        """
        try:
            from tailproof.ai.providers import get_llm_health
        except ImportError:
            return {
                "chain": [],
                "providers": [],
                "fallback": "deterministic-fallback",
            }
        return get_llm_health(force_refresh=bool(refresh))

    @app.post("/api/assistant")
    def assistant(body: AssistantRequest, request: Request):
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
        comparison_context: tuple[str, str] | None = None
        comparison_records: tuple[dict, dict] | None = None
        if body.comparison is not None:
            # M-01 per-turn comparison context: both ids explicit,
            # both validated server-side with the same rules as
            # POST /api/comparisons (unknown → 404, running /
            # failed / no report → 400). The pair is passed to the
            # turn handler for this turn only — it is never
            # written to the session (no client-controlled session
            # mutation exists anywhere in this path).
            from backend.comparison import ComparisonError as _CmpErr

            comp = body.comparison
            if comp.investigation_a_id == comp.investigation_b_id:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "A comparison needs two different "
                        "investigations: slot A and slot B are the "
                        "same investigation."
                    ),
                )
            try:
                record_a = load_completed_investigation(
                    store, comp.investigation_a_id, "A"
                )
                record_b = load_completed_investigation(
                    store, comp.investigation_b_id, "B"
                )
            except _CmpErr as exc:
                raise HTTPException(
                    status_code=exc.status_code, detail=str(exc)
                )
            except Exception as exc:  # noqa: BLE001 - store → 503
                raise _store_503(exc)
            comparison_context = (
                comp.investigation_a_id,
                comp.investigation_b_id,
            )
            comparison_records = (record_a, record_b)
            if (
                investigation_id is not None
                and investigation_id not in comparison_context
            ):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "investigation_id must be one of the two "
                        "comparison investigations (slot A or slot "
                        "B); it names a third investigation."
                    ),
                )
            if mint is not None and mint not in (
                record_a.get("mint"),
                record_b.get("mint"),
            ):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "mint must be the mint of one of the two "
                        "comparison investigations (slot A or slot "
                        "B); it names a third token."
                    ),
                )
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
        if body.async_turn:
            # D-INT-2: create the durable turn task and return
            # 202 immediately; the turn executes in a background
            # worker thread and the client polls
            # GET /api/assistant/turns/{turn_id}. Nothing on
            # this path runs the router inline, so a slow turn
            # never blocks the request (and never meets the
            # proxy timeout).
            try:
                return _assistant_async(
                    body, request, session, mint, investigation_id,
                )
            except HTTPException:
                raise
            except Exception as exc:  # noqa: BLE001 - store failure → 503
                raise _store_503(exc)
        try:
            # WS6: the assistant investigates through task
            # creation (backend/assistant_tasks.py) — the WS2
            # seam (submit_objective + build_runtime). The legacy
            # single-turn Q&A path (handle_assistant) still serves
            # general questions and report-grounded follow-ups;
            # investigation objectives become durable tasks run by
            # the agent runtime in the background.
            return route_assistant_turn(
                store, tools, session, body.message.strip(),
                mint, investigation_id, retry=body.retry,
                audience_mode=body.audience_mode,
                comparison_context=comparison_context,
                task_service=task_service,
                runtime=agent_runtime,
                run_task=lambda task_id: start_task_run(
                    task_service, agent_runtime, task_id,
                    worker_prefix="assistant",
                ),
            )
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)

    def _assistant_async(body, request, session, mint, investigation_id):
        """Create an async turn task and return its 202 stub.

        Idempotency first (same owner + key returns the
        original turn, never a duplicate execution), then the
        one-active-turn-per-session guard (409 with the active
        turn id), then creation + background worker start.
        """
        owner = _session_owner(session)
        key = (
            request.headers.get("Idempotency-Key")
            or body.idempotency_key
        )
        if key:
            existing = store.get_task_by_idempotency_key(owner, key)
            if existing is not None and (
                (existing.get("subject") or {}).get("kind")
                == TURN_SUBJECT_KIND
            ):
                return JSONResponse(
                    turn_view(existing, store=store), status_code=202,
                )
        active_id = session.get("current_turn_id")
        if active_id:
            active = store.get_task(active_id)
            if active is not None and (
                (active.get("subject") or {}).get("kind")
                == TURN_SUBJECT_KIND
            ):
                active = reconcile_turn(store, task_service, active)
                if not _is_task_terminal(active.get("state")):
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "error": "turn_already_active",
                            "message": (
                                "This session already has an "
                                "assistant turn running. Poll it "
                                "to completion, then send the next "
                                "message."
                            ),
                            "active_turn_id": active.get("task_id"),
                        },
                    )
        task = create_assistant_turn(
            task_service, store, session, body.message.strip(),
            mint=mint, investigation_id=investigation_id,
            retry=body.retry, owner=owner, idempotency_key=key,
        )
        start_turn_run(
            task_service, store, tools, task["task_id"],
            route_fn=app.state.assistant_route_fn,
            runtime=agent_runtime,
            run_task=lambda task_id: start_task_run(
                task_service, agent_runtime, task_id,
                worker_prefix="assistant",
            ),
        )
        return JSONResponse(turn_view(task, store=store), status_code=202)

    @app.get("/api/assistant/turns/{turn_id}")
    def get_assistant_turn(turn_id: str):
        """Poll one async turn. Pure read of the persisted
        task: polling never re-executes tools. A turn whose
        worker died mid-turn is reconciled here to ``failed``
        (honest interruption, no re-execution). The view also
        carries the linked investigation task's live progress
        (PR 2: the mint journey's turn -> task -> investigation
        link), read from the persisted task record."""
        try:
            task = store.get_task(turn_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if task is None or (
            (task.get("subject") or {}).get("kind")
            != TURN_SUBJECT_KIND
        ):
            raise HTTPException(
                status_code=404, detail=f"unknown turn: {turn_id}",
            )
        task = reconcile_turn(store, task_service, task)
        return turn_view(task, store=store)

    @app.get("/api/assistant/turns")
    def list_assistant_turns(session_id: str | None = None,
                             limit: int = 20):
        """List a session's async turns, newest first (reload
        recovery when the client kept the session id but lost
        the turn id). ``session_id`` is required; ``limit``
        clamps to 1–100."""
        if not session_id:
            raise HTTPException(
                status_code=422,
                detail="session_id is required",
            )
        limit = max(1, min(100, int(limit)))
        try:
            tasks = store.list_tasks(limit=100)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        turns = [
            turn_view(
                reconcile_turn(store, task_service, task), store=store,
            )
            for task in tasks
            if (task.get("subject") or {}).get("kind")
            == TURN_SUBJECT_KIND
            and (task.get("subject") or {}).get("session_id")
            == session_id
        ]
        return {"session_id": session_id, "turns": turns[:limit]}

    # -- public API (WS6, decision 6) --------------------------------------
    # Authenticated, tenant-isolated task / monitoring / evidence
    # operations (backend/public_api.py — the same operations the
    # MCP server exposes). Default deny: the surface must be
    # explicitly enabled AND the caller must authenticate. Two
    # credential types share the one gate and the one ownership
    # model (master closure, public-API enablement):
    #   1. API-key bearer token — external integrations. The key
    #      maps to a tenant in TAILPROOF_API_KEYS; the secret is
    #      never in frontend code.
    #   2. Authenticated OIDC web session — the browser user. The
    #      session id is sent as the X-Session-Id header (preferred)
    #      or the session_id query parameter (the /api/auth/me
    #      convention) and resolved server-side; only a session
    #      carrying a tenant_id set by the validated OIDC callback
    #      authenticates, and only while OIDC is fully configured
    #      (client secret included). An API key takes precedence
    #      when both are presented.
    # A disabled surface or a missing/invalid credential denies
    # every route here; nothing on this surface is ever globally
    # listable. See backend/auth.py.

    def _public_principal(request: Request):
        """Authenticate one public-surface request, or 401/403.

        The decision-6 gate comes first and covers both
        credential types: a disabled surface denies even a valid
        key or a logged-in session, so no credential alone can
        ever expose anything. Audit: success and denial are both
        logged with tenant + method + non-secret key id only —
        no token or session value is ever logged.
        """
        if not config.public_api_enabled:
            logger.info(json.dumps({
                "event": "public_auth_denied",
                "reason": "public_api_disabled",
                "status": 403,
            }))
            raise HTTPException(
                status_code=403,
                detail="The public API is not enabled on this deployment.",
            )
        _auth_header = request.headers.get("Authorization")
        principal = authenticator.authenticate(bearer_token(_auth_header))
        method = "api_key"
        if principal is None:
            principal = _session_principal(request)
            method = "oidc_session"
        if principal is None:
            logger.info(json.dumps({
                "event": "public_auth_denied",
                "reason": "no_valid_credential",
                "status": 401,
            }))
            raise HTTPException(
                status_code=401,
                detail=(
                    "Authentication is required: present a valid "
                    "Authorization: Bearer token or an authenticated "
                    "web session."
                ),
            )
        logger.info(json.dumps({
            "event": "public_auth",
            "method": method,
            "tenant_id": principal.tenant_id,
            "key_id": principal.key_id,
        }))
        return principal

    def _session_principal(request: Request):
        """Resolve an OIDC web session to a principal, or None.

        The session id arrives as the X-Session-Id header
        (preferred — it stays out of URLs) or the session_id
        query parameter. Resolution is server-side only
        (backend/auth.py: only a session whose tenant_id was set
        by the validated OIDC callback authenticates), and only
        while OIDC is fully configured — removing the OIDC
        configuration disables session access too. A store
        failure is a 503, never a silent anonymous fallback.
        """
        if not config.oidc_configured:
            return None
        session_id = (
            request.headers.get("X-Session-Id")
            or request.query_params.get("session_id")
        )
        if not session_id:
            return None
        try:
            return resolve_session_principal(store, session_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)

    def _public_error(exc: PublicError) -> HTTPException:
        return HTTPException(status_code=exc.status, detail=str(exc))

    @app.post("/api/tasks", status_code=201)
    def create_task(request: Request, body: TaskCreateRequest):
        principal = _public_principal(request)
        try:
            task = create_task_op(
                public_services,
                principal,
                body.objective,
                success_criteria=body.success_criteria,
                constraints=body.constraints,
                budgets=body.budgets,
                requested_output=body.requested_output,
                idempotency_key=(
                    request.headers.get("Idempotency-Key")
                    or body.idempotency_key
                ),
                source="api",
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(task, {
            "coverage": (
                "Agent task owned by the authenticated tenant; "
                "the investigation runs in the background."
            ),
        })

    @app.get("/api/tasks")
    def list_tasks(request: Request, limit: int = 20,
                   state: str | None = None):
        principal = _public_principal(request)
        try:
            tasks = list_tasks_op(
                public_services, principal,
                limit=limit, state=state,
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(tasks, {
            "coverage": (
                "The authenticated tenant's own tasks only, "
                "newest first; never global."
            ),
        })

    @app.get("/api/tasks/{task_id}")
    def get_task(request: Request, task_id: str):
        principal = _public_principal(request)
        try:
            task = get_task_op(public_services, principal, task_id)
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(task, {
            "coverage": "One task owned by the authenticated tenant.",
        })

    @app.get("/api/tasks/{task_id}/progress")
    def get_task_progress(request: Request, task_id: str):
        principal = _public_principal(request)
        try:
            progress = get_task_progress_op(
                public_services, principal, task_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(progress, {
            "coverage": (
                "Progress from the persisted task record: state, "
                "stage, completed actions, source availability, "
                "waiting state, remaining budget. No "
                "chain-of-thought is ever exposed."
            ),
        })

    @app.get("/api/tasks/{task_id}/result")
    def get_task_result(request: Request, task_id: str):
        principal = _public_principal(request)
        try:
            result = get_task_result_op(
                public_services, principal, task_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(result, {
            "coverage": (
                "The stored task result: deterministic summary, "
                "WS3 classification (claims, coverage, completion, "
                "action trace), gaps, conflicts, evidence refs."
            ),
        })

    @app.get("/api/tasks/{task_id}/evidence")
    def get_task_evidence(request: Request, task_id: str):
        principal = _public_principal(request)
        try:
            evidence = get_task_evidence_op(
                public_services, principal, task_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(evidence, {
            "coverage": (
                "Persisted evidence only: references from the "
                "stored result and the stored investigation report."
            ),
        })

    @app.post("/api/tasks/{task_id}/continue")
    def continue_task(request: Request, task_id: str):
        principal = _public_principal(request)
        try:
            task = continue_task_op(
                public_services, principal, task_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(task, {
            "coverage": (
                "The task resumes from its checkpoint; a "
                "needs-input task parks again unless new "
                "information is supplied in a fresh task."
            ),
        })

    @app.post("/api/tasks/{task_id}/cancel")
    def cancel_task(request: Request, task_id: str):
        principal = _public_principal(request)
        try:
            task = cancel_task_op(
                public_services, principal, task_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(task, {
            "coverage": "The task is cancelled; no further actions run.",
        })

    @app.post("/api/watch-rules/preview")
    def preview_watch_rule(request: Request, body: WatchRuleRequest):
        principal = _public_principal(request)
        try:
            preview = preview_watch_rule_op(
                public_services, principal, body.rule_text)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(preview, {
            "coverage": (
                "Strict preview only: nothing was created and no "
                "check runs until the rule is confirmed."
            ),
        })

    @app.post("/api/watch-rules", status_code=201)
    def create_watch_rule(request: Request, body: WatchRuleRequest):
        principal = _public_principal(request)
        if not body.mint:
            raise HTTPException(
                status_code=422, detail="mint is required")
        try:
            record = create_watch_rule_op(
                public_services, principal, body.mint,
                body.rule_text, pool=body.pool,
                notify_channels=body.notify_channels,
                idempotency_key=body.idempotency_key,
                preview_expires_at=body.preview_expires_at,
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, {
            "coverage": (
                "Autonomous watch rule owned by the authenticated "
                "tenant: bounded checks, fired/skipped/gap log, no "
                "buying, selling, swap, blocking or safety score."
            ),
        })

    @app.get("/api/subscriptions/{subscription_id}/check-log")
    def list_check_log(request: Request, subscription_id: str,
                       limit: int = 100):
        principal = _public_principal(request)
        try:
            records = list_check_log_op(
                public_services, principal, subscription_id,
                limit=limit,
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(records, {
            "coverage": (
                "Every autonomous check for one owned "
                "subscription, logged fired, skipped or gap, "
                "with measured values."
            ),
        })

    @app.post("/api/subscriptions", status_code=201)
    def create_subscription(request: Request,
                            body: SubscriptionCreateRequest):
        principal = _public_principal(request)
        try:
            record = create_subscription_op(
                public_services,
                principal,
                body.mint,
                pool=body.pool,
                objective=body.objective,
                conditions=body.conditions,
                cadence_seconds=body.cadence_seconds,
                cooldown_seconds=body.cooldown_seconds,
                notify_channels=body.notify_channels,
                expires_at=body.expires_at,
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, {
            "coverage": (
                "Monitoring subscription owned by the "
                "authenticated tenant; the baseline is established "
                "through the budget-gated engine collector."
            ),
        })

    @app.get("/api/subscriptions")
    def list_subscriptions(request: Request, limit: int = 100,
                           state: str | None = None):
        principal = _public_principal(request)
        try:
            records = list_subscriptions_op(
                public_services, principal,
                state=state, limit=limit,
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(records, {
            "coverage": (
                "The authenticated tenant's own subscriptions only, "
                "never global."
            ),
        })

    @app.get("/api/subscriptions/{subscription_id}")
    def get_subscription(request: Request, subscription_id: str):
        principal = _public_principal(request)
        try:
            record = get_subscription_op(
                public_services, principal, subscription_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, {
            "coverage": (
                "One subscription owned by the authenticated tenant."
            ),
        })

    @app.post("/api/subscriptions/{subscription_id}/pause")
    def pause_subscription(request: Request, subscription_id: str):
        principal = _public_principal(request)
        try:
            record = pause_subscription_op(
                public_services, principal, subscription_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, {
            "coverage": "The subscription is paused by its owner.",
        })

    @app.post("/api/subscriptions/{subscription_id}/resume")
    def resume_subscription(request: Request, subscription_id: str):
        principal = _public_principal(request)
        try:
            record = resume_subscription_op(
                public_services, principal, subscription_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, {
            "coverage": (
                "The subscription resumes; a missing baseline is "
                "re-established first."
            ),
        })

    @app.post("/api/subscriptions/{subscription_id}/cancel")
    def cancel_subscription(request: Request, subscription_id: str):
        principal = _public_principal(request)
        try:
            record = cancel_subscription_op(
                public_services, principal, subscription_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, {
            "coverage": "The subscription is cancelled by its owner.",
        })

    @app.get("/api/subscriptions/{subscription_id}/observations")
    def list_subscription_observations(
        request: Request, subscription_id: str, limit: int = 20,
    ):
        principal = _public_principal(request)
        try:
            records = list_observations_op(
                public_services, principal, subscription_id,
                limit=limit,
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(records, {
            "coverage": (
                "Stored observations for one owned subscription; "
                "a failed observation is a gap, never a zero."
            ),
        })

    @app.get("/api/events")
    def list_events(request: Request, limit: int = 20,
                    subscription_id: str | None = None):
        principal = _public_principal(request)
        try:
            events = list_events_op(
                public_services, principal,
                subscription_id=subscription_id, limit=limit,
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(events, {
            "coverage": (
                "The authenticated tenant's own monitoring events, "
                "newest first, with each event's related follow-up "
                "investigation."
            ),
        })

    @app.get("/api/events/{event_id}")
    def get_event(request: Request, event_id: str):
        principal = _public_principal(request)
        try:
            event = get_event_op(
                public_services, principal, event_id
            )
        except AuthError as exc:
            # Auth failures raised inside a public operation (rate
            # limit, foreign record) carry their own status; they
            # are not store failures and must never surface as 503.
            raise HTTPException(status_code=exc.status, detail=str(exc))
        except PublicError as exc:
            raise _public_error(exc)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(event, {
            "coverage": (
                "One monitoring event owned by the authenticated "
                "tenant, with its related follow-up investigation."
            ),
        })

    # -- unified identity (G55-B, FD-2026-12-05-01) ----------------------
    # Web login through standard OIDC (Auth0 selected; the tenant
    # and application configuration is deliberately deferred, so
    # login is denied while OIDC is unconfigured) and Telegram
    # account linking via short-lived HMAC codes. A logged-in web
    # session carries tenant_id, so its assistant tasks are owned
    # by the tenant — the same ownership model as API/MCP for
    # that user. These routes are NOT part of the gated public
    # surface: login/logout/me are anonymous web endpoints (the
    # session id is the lookup key, as on POST /api/assistant),
    # while issuing a link code requires the authenticated public
    # principal, exactly like every other public operation.

    def _adoptable_session_id(value: str | None) -> str | None:
        """A client-minted session id — or None.

        The /signin button mints a UUID when the browser holds no
        stored session id, so the return trip can confirm the
        login through it. The value is adopted verbatim, so every
        later lookup with the id the browser stored finds the
        session; only a well-formed UUID is adopted, and anything
        else returns None so the caller falls back to a
        server-minted id.
        """
        if not value:
            return None
        try:
            uuid.UUID(value)
        except (ValueError, AttributeError, TypeError):
            return None
        return value

    @app.get("/api/auth/login")
    def auth_login(
        request: Request,
        session_id: str | None = None,
        start: str | None = None,
    ):
        client = _oidc_client()
        if client is None:
            raise HTTPException(
                status_code=503,
                detail="OIDC login is not configured on this deployment",
            )
        if not session_id and start != "1":
            # M-10 residual (master closure B5): a bare request
            # with no stored session id and no start flag is the
            # /signin availability probe — it must NOT create a
            # persistent session. Answer availability only (200 +
            # available) and create nothing. A real login start
            # passes start=1 (the /signin button always does, even
            # with no stored session id) and takes the redirect
            # path below, creating a session when none was
            # supplied; the OIDC state/nonce/PKCE binding below
            # needs a session to live on.
            return envelope({
                "available": True,
                "session_id": None,
            }, {"coverage": (
                "Login availability only; no session was created. "
                "Pass session_id or start=1 to start a login."
            )})
        try:
            session = (
                store.get_session(session_id) if session_id else None
            )
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if session is None:
            session = new_session()
            # A fresh browser has no stored session id, so the
            # /signin button mints one client-side (crypto.
            # randomUUID) and passes it here. Adopt it — the
            # return trip (?auth=linked) confirms the login
            # through that id — but only when it is a well-formed
            # UUID; anything else falls back to the server-minted
            # id, so a junk or hostile value can never choose the
            # session key. No fixation vector: the id is minted
            # fresh in the user's own browser on the click, never
            # taken from a URL or any other party's input.
            adopted = _adoptable_session_id(session_id)
            if adopted is not None:
                session["session_id"] = adopted
        # state binds the callback to this session; nonce binds
        # the ID token to this login; the PKCE verifier stays
        # server-side on the session record, never in a cookie.
        state = f"{session['session_id']}.{secrets.token_hex(16)}"
        nonce = secrets.token_hex(16)
        try:
            url, verifier = client.authorization_url(state, nonce)
        except OidcError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        session["oidc_state"] = state
        session["oidc_nonce"] = nonce
        session["oidc_code_verifier"] = verifier
        try:
            store.save_session(session)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return RedirectResponse(url, status_code=302)

    @app.get("/api/auth/callback")
    def auth_callback(
        request: Request, code: str | None = None,
        state: str | None = None,
    ):
        # Every failure lands on the frontend with a generic flag:
        # no token, code or provider detail ever leaks into the
        # redirect URL; the detail is logged server-side.
        def _fail(reason: str):
            logger.warning(json.dumps({
                "event": "oidc_callback_failed",
                "reason": reason,
            }))
            return RedirectResponse(
                config.frontend_origin + "?auth=error", status_code=302,
            )

        client = _oidc_client()
        if client is None:
            return _fail("oidc_not_configured")
        if not code or not state or "." not in state:
            return _fail("missing_code_or_state")
        session_id = state.split(".", 1)[0]
        try:
            session = store.get_session(session_id)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if session is None or session.get("oidc_state") != state:
            return _fail("state_mismatch")
        try:
            tokens = client.exchange_code(
                code, session.get("oidc_code_verifier") or "",
            )
            claims = client.validate_id_token(
                tokens["id_token"],
                nonce=session.get("oidc_nonce"),
            )
        except (OidcError, KeyError) as exc:
            return _fail(f"token_validation_failed: {exc}")
        tenant_id = oidc_tenant_id(client.config.issuer, claims["sub"])
        session["tenant_id"] = tenant_id
        for key in (
            "oidc_state", "oidc_nonce", "oidc_code_verifier",
        ):
            session.pop(key, None)
        try:
            store.save_session(session)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        logger.info(json.dumps({
            "event": "oidc_login",
            "tenant_id": tenant_id,
            "session_id": session["session_id"],
        }))
        return RedirectResponse(
            config.frontend_origin + "?auth=linked", status_code=302,
        )

    @app.get("/api/auth/me")
    def auth_me(session_id: str | None = None):
        try:
            session = (
                store.get_session(session_id) if session_id else None
            )
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if session is None:
            return envelope({
                "authenticated": False,
                "tenant_id": None,
                "session_id": session_id,
            }, {"coverage": "No session is logged in."})
        tenant_id = session.get("tenant_id")
        return envelope({
            "authenticated": bool(tenant_id),
            "tenant_id": tenant_id,
            "session_id": session["session_id"],
        }, {"coverage": (
            "The session's login state; an authenticated session "
            "resolves to its tenant on every interface."
        )})

    @app.post("/api/auth/logout")
    def auth_logout(body: LogoutRequest):
        try:
            session = (
                store.get_session(body.session_id)
                if body.session_id else None
            )
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        if session is None:
            # M-10 residual (same principle as the login probe):
            # logging out with no stored session must not mint a
            # persistent session for the sake of recording an
            # anonymous logout. There is nothing to clear.
            return envelope({
                "authenticated": False,
                "tenant_id": None,
                "session_id": body.session_id,
            }, {"coverage": "No session was logged in."})
        session.pop("tenant_id", None)
        for key in (
            "oidc_state", "oidc_nonce", "oidc_code_verifier",
        ):
            session.pop(key, None)
        try:
            store.save_session(session)
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope({
            "authenticated": False,
            "tenant_id": None,
            "session_id": session["session_id"],
        }, {"coverage": "The session is anonymous again."})

    @app.post("/api/identity/telegram-link", status_code=201)
    def issue_telegram_link(request: Request):
        principal = _public_principal(request)
        if not config.telegram_linking_configured:
            raise HTTPException(
                status_code=503,
                detail="Telegram linking is not configured on this deployment",
            )
        try:
            public_services.rate_limiter.check(
                principal.tenant_id, "telegram_link",
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc))
        code = issue_telegram_link_code(
            principal.tenant_id, config.telegram_link_secret,
        )
        return envelope({
            "code": code,
            "expires_in_s": LINK_CODE_TTL_S,
            "tenant_id": principal.tenant_id,
        }, {"coverage": (
            "A short-lived code for /link in a private Telegram "
            "chat. The code expires after 10 minutes; send it only "
            "to the bot, never to a group or channel."
        )})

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

    def _time_comparison_meta(record: dict) -> dict:
        """Envelope meta for a time-comparison record.

        First/latest-aware, not a reuse of ``_comparison_meta``:
        a time record carries ``first``/``latest`` slots (not
        ``slot_a``/``slot_b``) and no ``comparability_warnings``
        list, so the Tier 1 meta builder would yield empty
        evidence and limitations here. The record is never
        persisted — this GET endpoint builds it from stored
        reports and returns it; the comparison store keys on
        ``comparison_id``, which a time record does not carry.
        """
        evidence = []
        for slot in (record.get("first") or {}, record.get("latest") or {}):
            evidence.append({
                "ref": slot.get("investigation_id"),
                "source": "stored investigation report",
            })
        return {
            "as_of": record.get("created_at"),
            "coverage": (
                "Two stored investigation reports for the same mint "
                "compared as measured — the first completed run and "
                "the latest completed run; no fresh data was fetched "
                "and no investigation was re-run."
            ),
            "limitations": [],
            "evidence": evidence,
            "coingecko_budget": check_coingecko_budget(config),
        }

    @app.get("/api/time-comparison")
    def get_time_comparison(mint: str):
        """First-vs-latest stored runs for one mint (Insight 06).

        ``TimeComparisonError`` extends ``ComparisonError`` with
        the same 404/400 contract, so the existing mapping below
        applies: fewer than two completed runs for the mint is a
        404, anything else a 400. No persistence: the record is
        built from stored reports and returned, never saved.
        """
        try:
            record = build_time_comparison_for_mint(store, mint)
        except ComparisonError as exc:
            raise HTTPException(
                status_code=exc.status_code, detail=str(exc)
            )
        except Exception as exc:  # noqa: BLE001 - store failure → 503
            raise _store_503(exc)
        return envelope(record, _time_comparison_meta(record))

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
