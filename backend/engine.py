"""Engine wiring: run the shared intelligence engine for the API.

The backend WRAPS :func:`tailproof.service.check_mint` — it never
reimplements the pipeline. One investigation run builds fresh
provider clients (CoinGecko via the registered helper or
``COINGECKO_API_KEY``, public Solana RPC), runs the engine against
a write-once :class:`EvidenceStore`, and returns the investigation
record fields. CoinGecko calls for the run are measured from the
client's own local accounting (before/after snapshot on the same
client instance, so retries are counted too).

``get_coingecko_usage_live`` reads the monthly total from CoinGecko
``/key`` (the server-side count, which covers every consumer of the
shared key — not just this process). It is cached for 60 seconds so
a health-check loop does not burn a call per probe; the cache is
deliberately short so the number stays live. When the lookup fails
the caller reports CoinGecko as unavailable — never a faked number.

Three different counters — do not reconcile them against each other
(criterion-10 accounting investigation, 11 Dec 2026):

1. ``/health`` ``coingecko.used`` — CoinGecko's server-side monthly
   total from ``/key``, as last observed (live read, 60 s cache, or
   persisted snapshot; ``status`` + ``observed_at`` say which and
   when). It covers every consumer of the shared key, it only moves
   when a live ``/key`` read happens, and a reading taken during or
   just after a run can be a cached mid-run value — so its delta
   across a run is NOT the run's spend.
2. Local accounting ``total_calls`` — live HTTP attempts recorded
   by this deployment in the shared accounting ledger (every
   writer on that path: investigations, live ``/key`` reads).
   Cached and breaker-refused records cost 0 and never move it.
3. A record's ``coingecko_calls_this_run`` — live attempts made
   through that run's own client instance (retries and failures
   included), identical to the sum of ``cost_calls`` over the
   run's attributed ``coingecko_request_records``. This is the
   only figure that states what one investigation spent.

CoinGecko freeze, REMOVED (founder decision 1, revised 4 Dec 2026,
FD-2026-12-04-05): CoinGecko must never be deliberately blocked,
frozen or disabled by Tailproof. There is no freeze guard here any
more — no investigation-entry block and no provider-level freeze.
Budget enforcement is the circuit breaker (``backend/
circuit_breaker.py``), which refuses new CoinGecko SPEND when usage
is unknown or at/above 90% of the monthly allowance; quota
exhaustion is reported, not a silent removal, and work can resume
when access is available.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from tailproof.config.client import load_config
from tailproof.experiments.evidence import EvidenceStore
from tailproof.providers.coingecko.client import build_client
from tailproof.providers.geckoterminal.client import GeckoTerminalClient
from tailproof.providers.jupiter.client import (
    JupiterClient,
    JupiterTokenClient,
)
from tailproof.providers.solana_rpc.client import SolanaRpcClient
from tailproof.service import check_mint

from .config import BackendConfig

__all__ = [
    "HEALTH_USAGE_TIMEOUT_S",
    "USAGE_SNAPSHOT_FRESHNESS_S",
    "coingecko_usage_status",
    "current_investigation_id",
    "get_cached_usage",
    "get_coingecko_usage_live",
    "investigation_context",
    "read_usage_snapshot",
    "run_investigation",
    "seed_coingecko_usage_cache",
    "usage_snapshot_path",
]

logger = logging.getLogger("tailproof.backend")

_COINGECKO_LIMIT = 500_000
_KEY_CACHE_TTL_S = 60.0
# /health live-usage bound (key-absent degradation, 11 Dec 2026):
# the live /key read behind /health is a SINGLE attempt with a
# short transport timeout — never the client's default retry
# chain (6 attempts, 30 s/120 s each, ~32 s of backoff alone when
# the helper was missing), which blocked /health past the Railway
# healthcheck, the monitor worker's 30 s health timeout and every
# external probe, so the deployment never became reachable. A
# failed read is cached for the same TTL as a successful one
# (``source: "unavailable"`` sentinel) so a healthcheck loop
# cannot re-trigger the provider call on every probe; recovery
# is observed within one TTL, and a redeploy (the usual way a
# restored key arrives) starts with an empty cache anyway.
HEALTH_USAGE_TIMEOUT_S = 5.0
_key_cache_lock = threading.Lock()
_key_cache: dict = {"at": 0.0, "value": None, "failure_at": None}
# ``failure_at`` (monotonic) is deliberately separate from the
# cached ``value``: the breaker re-seeds ``value`` from a fresh
# snapshot when it holds no usable usage, and that re-seed used
# to overwrite the cached-failure sentinel — re-arming a second
# live /key attempt (and a second cost-1 accounting record for a
# call that never reached the provider) inside the 60 s TTL.
# The snapshot still seeds for breaker/labelling purposes; the
# failure TTL survives it.
# Single-flight for the live /key fetch: concurrent /health
# probes share one bounded attempt instead of each spawning its
# own provider call.
_key_fetch_lock = threading.Lock()

# Per-request attribution (WS7 GAP 52): the investigation id the
# current run belongs to. The investigation starter sets it around
# the runner call (the runner protocol is ``(mint, pool)`` and the
# id is created by the starter, so it travels in context, not in
# the signature). ``run_investigation`` reads it when no explicit
# ``investigation_id`` is passed, and attributes every CoinGecko
# request the run makes to it. ContextVar, not thread-local: the
# starter and the engine run in the same worker thread, and a
# context manager restores the previous value on exit.
_current_investigation_id: ContextVar[str | None] = ContextVar(
    "tailproof_current_investigation_id", default=None
)


@contextmanager
def investigation_context(investigation_id: str | None):
    """Attribute CoinGecko requests in this block to an investigation."""
    token = _current_investigation_id.set(investigation_id)
    try:
        yield
    finally:
        _current_investigation_id.reset(token)


def current_investigation_id() -> str | None:
    """Investigation id set by :func:`investigation_context`, if any."""
    return _current_investigation_id.get()

# Usage-snapshot seeding (founder decision 2, FD-2026-12-04-05):
# after a restart the in-memory usage cache starts empty and the
# breaker refuses new spend until a live /key read repopulates it.
# The last-known /key reading is persisted to a snapshot file
# whenever a live read succeeds; at startup the cache is seeded
# from that snapshot when it is within the freshness window.
# A snapshot older than the window is stale: it is never seeded
# as live usage and never authorises spend — it is only reported
# by /health labelled "stale", with its observation time.
#
# The window is 1 hour. Rationale: within an hour, usage drift is
# bounded against the breaker's 90%-of-allowance threshold (the
# threshold holds back ~50,000 calls; the per-minute rate limit
# caps an hour's drift well below that headroom in any realistic
# run). Beyond an hour the snapshot is stale, not live.
USAGE_SNAPSHOT_FRESHNESS_S = 3600.0
USAGE_SNAPSHOT_FILENAME = "coingecko_usage_snapshot.json"


def _now_iso() -> str:
    """Current UTC time, seconds precision, Z-suffixed."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_observed_at(raw) -> datetime | None:
    """Parse an ISO observation timestamp; None when unusable."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def usage_snapshot_path(config: BackendConfig) -> Path:
    """Durable path for the last-known usage snapshot.

    Next to the accounting ledger when one is configured
    (Railway: /app/evidence/), else next to the evidence dir.
    The file holds counts + an observation timestamp only —
    never keys, never response bodies.
    """
    if config.accounting_path is not None:
        return Path(config.accounting_path).parent / USAGE_SNAPSHOT_FILENAME
    return config.evidence_dir.parent / USAGE_SNAPSHOT_FILENAME


def _valid_snapshot(data) -> dict | None:
    """Validate a parsed snapshot file body; None when unusable."""
    if not isinstance(data, dict):
        return None
    used, limit = data.get("used"), data.get("limit")
    if (
        not isinstance(used, int)
        or isinstance(used, bool)
        or not isinstance(limit, int)
        or isinstance(limit, bool)
    ):
        return None
    observed = _parse_observed_at(data.get("observed_at"))
    if observed is None:
        return None
    return {
        "used": used,
        "limit": limit,
        "observed_at": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def read_usage_snapshot(config: BackendConfig) -> dict | None:
    """Last-known usage snapshot from disk, or None.

    Never raises: a missing or corrupt snapshot is the same as no
    snapshot (the cache simply starts empty). The returned dict
    carries ``used``, ``limit`` and ``observed_at`` (ISO UTC).
    """
    try:
        data = json.loads(usage_snapshot_path(config).read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return _valid_snapshot(data)


def _persist_usage_snapshot(config: BackendConfig, value: dict) -> None:
    """Best-effort persist of a live /key reading. Never raises."""
    try:
        path = usage_snapshot_path(config)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "used": int(value["used"]),
            "limit": int(value["limit"]),
            "observed_at": value.get("observed_at") or _now_iso(),
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 - snapshot is best-effort
        logger.warning(json.dumps({
            "event": "usage_snapshot_persist_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))


def seed_coingecko_usage_cache(config: BackendConfig) -> dict:
    """Seed the in-memory usage cache from the persisted snapshot.

    Called once at startup, and by the breaker when the cache
    holds no usable usage. Seeds only when the snapshot is within
    the freshness window; a stale snapshot is never seeded as live
    usage. Seeding replaces the cached value only — a cached
    live-read failure (``failure_at``) inside its TTL survives
    the re-seed, so the live attempt is not re-armed early.
    Returns a small outcome dict for startup logging.
    Never raises.
    """
    try:
        snapshot = read_usage_snapshot(config)
    except Exception:  # noqa: BLE001 - seeding never fails startup
        return {"seeded": False, "reason": "snapshot unreadable"}
    if snapshot is None:
        return {"seeded": False, "reason": "no snapshot"}
    observed = _parse_observed_at(snapshot["observed_at"])
    age_s = (datetime.now(timezone.utc) - observed).total_seconds()
    if age_s >= USAGE_SNAPSHOT_FRESHNESS_S:
        return {
            "seeded": False,
            "reason": "snapshot stale",
            "observed_at": snapshot["observed_at"],
            "age_s": round(age_s, 1),
        }
    value = {
        "used": snapshot["used"],
        "limit": snapshot["limit"],
        "observed_at": snapshot["observed_at"],
        "source": "snapshot",
    }
    with _key_cache_lock:
        _key_cache["at"] = time.monotonic()
        _key_cache["value"] = dict(value)
    return {
        "seeded": True,
        "used": value["used"],
        "limit": value["limit"],
        "observed_at": value["observed_at"],
        "age_s": round(age_s, 1),
    }


def get_cached_usage() -> dict | None:
    """Usable cached usage for budget decisions, or None.

    A live read within the 60 s TTL, or a seeded snapshot within
    the freshness window. A stale snapshot never authorises spend.
    Legacy entries (no ``source``/``observed_at``) are treated as
    live reads under the 60 s TTL.
    """
    now = time.monotonic()
    with _key_cache_lock:
        value = _key_cache["value"]
        at = _key_cache["at"]
        if value is None:
            return None
        value = dict(value)
    if value.get("source") == "unavailable":
        # Cached live-read failure: usage is unknown, never a
        # number — the breaker refuses (or re-seeds from a fresh
        # snapshot) exactly as for an empty cache.
        return None
    if value.get("source") == "snapshot":
        observed = _parse_observed_at(value.get("observed_at"))
        if observed is None:
            return None
        age_s = (datetime.now(timezone.utc) - observed).total_seconds()
        if age_s >= USAGE_SNAPSHOT_FRESHNESS_S:
            return None
        return value
    if now - at < _KEY_CACHE_TTL_S:
        return value
    return None


def coingecko_usage_status(config: BackendConfig) -> dict:
    """Labeled usage state for /health. Never a live /key call.

    - ``{"status": "cached", "used", "limit", "observed_at"}`` when
      a live read is within the 60 s TTL — the value is as of
      ``observed_at`` (when present), not as of now, and is
      labelled cached so a mid-run value is never mistaken for a
      fresh post-run total.
    - ``{"status": "snapshot", "used", "limit", "observed_at"}``
      when the cache holds a seeded snapshot within the freshness
      window — last-known usage, labelled as such, never live.
    - ``{"status": "stale", "used", "limit", "observed_at"}`` when
      a snapshot exists but is past the window — budget visibility
      without presenting it as live.
    - ``{"status": "unavailable", "used": None, "limit": 500000}``
      when nothing is known.
    """
    now = time.monotonic()
    with _key_cache_lock:
        value = dict(_key_cache["value"]) if _key_cache["value"] else None
        at = _key_cache["at"]
    if value is not None:
        if value.get("source") == "unavailable":
            # Cached live-read failure: fall through to the
            # snapshot file (labelled snapshot/stale) or report
            # unavailable below — never a substituted number.
            pass
        elif value.get("source") == "snapshot":
            observed = _parse_observed_at(value.get("observed_at"))
            if observed is not None:
                age_s = (
                    datetime.now(timezone.utc) - observed
                ).total_seconds()
                if age_s < USAGE_SNAPSHOT_FRESHNESS_S:
                    return {
                        "status": "snapshot",
                        "used": value["used"],
                        "limit": value["limit"],
                        "observed_at": value["observed_at"],
                    }
            # Seeded entry aged past the window: fall through to
            # the snapshot file, which labels it stale.
        elif now - at < _KEY_CACHE_TTL_S:
            cached = {
                "status": "cached",
                "used": value["used"],
                "limit": value["limit"],
            }
            if value.get("observed_at"):
                cached["observed_at"] = value["observed_at"]
            return cached
    snapshot = read_usage_snapshot(config)
    if snapshot is not None:
        observed = _parse_observed_at(snapshot["observed_at"])
        age_s = (datetime.now(timezone.utc) - observed).total_seconds()
        status = (
            "snapshot"
            if age_s < USAGE_SNAPSHOT_FRESHNESS_S
            else "stale"
        )
        return {
            "status": status,
            "used": snapshot["used"],
            "limit": snapshot["limit"],
            "observed_at": snapshot["observed_at"],
        }
    return {"status": "unavailable", "used": None, "limit": _COINGECKO_LIMIT}


def _cached_live_usage() -> dict | None:
    """Fresh cached live value, or None (also None on cached failure
    is indistinguishable here — see _live_failure_cached)."""
    now = time.monotonic()
    with _key_cache_lock:
        value = _key_cache["value"]
        if (
            value is not None
            and value.get("source", "live") == "live"
            and now - _key_cache["at"] < _KEY_CACHE_TTL_S
        ):
            return dict(value)
    return None


def _live_failure_cached() -> bool:
    """True while a failed live read is inside its cache TTL.

    Reads ``failure_at``, not the cached value: a breaker re-seed
    may have replaced the sentinel value with a fresh snapshot
    (breaker/labelling behaviour unchanged) without re-arming
    the live attempt inside the TTL.
    """
    now = time.monotonic()
    with _key_cache_lock:
        failure_at = _key_cache.get("failure_at")
        if failure_at is not None:
            return now - failure_at < _KEY_CACHE_TTL_S
        value = _key_cache["value"]
        return bool(
            value is not None
            and value.get("source") == "unavailable"
            and now - _key_cache["at"] < _KEY_CACHE_TTL_S
        )


def _cache_live_failure() -> None:
    with _key_cache_lock:
        _key_cache["at"] = time.monotonic()
        _key_cache["failure_at"] = _key_cache["at"]
        _key_cache["value"] = {
            "source": "unavailable",
            "observed_at": _now_iso(),
        }


def get_coingecko_usage_live(config: BackendConfig) -> dict | None:
    """Live CoinGecko monthly usage, or None when it cannot be read.

    Returns ``{"used": int, "limit": 500000}`` (plus ``observed_at``
    and ``source`` metadata). ``None`` means the
    client could not be built or ``/key`` failed — the caller must
    report CoinGecko as unavailable, never substitute a number.

    A cached value satisfies a live read only when it is itself a
    live read within the 60 s TTL: a seeded snapshot never stands
    in for a live read (a live read is a live read — it performs
    the /key call and refreshes the snapshot). A successful live
    read persists the snapshot for the next restart.

    Bounded for /health (11 Dec 2026): the fetch is a single
    attempt (``max_retries=0``) with a
    :data:`HEALTH_USAGE_TIMEOUT_S` transport timeout, single-flight
    across concurrent probes, and a failure is cached for the TTL
    so a healthcheck loop neither blocks on nor re-triggers the
    provider call per probe. Key absent + helper absent fails
    fast as ``TransportUnavailableError`` inside that attempt.
    """
    cached = _cached_live_usage()
    if cached is not None:
        # Cached read (WS7 GAP 52): a /key value served from
        # the 60 s cache spends zero live calls and is
        # accounted as ``cached`` — explicitly labelled, never
        # presented as a live call. Best-effort; a failed
        # record never fails the read.
        _record_cached_key_read(config)
        return {**cached, "served_from_cache": True}
    if _live_failure_cached():
        return None
    with _key_fetch_lock:
        # Re-check inside the single-flight lock: a concurrent
        # probe may have just fetched (or just failed).
        cached = _cached_live_usage()
        if cached is not None:
            _record_cached_key_read(config)
            return {**cached, "served_from_cache": True}
        if _live_failure_cached():
            return None
        try:
            client = build_client(
                accounting_path=config.accounting_path,
                timeout=HEALTH_USAGE_TIMEOUT_S,
                max_retries=0,
            )
            info = client.key_info()
            used = info.get("current_total_monthly_calls")
            limit = info.get("monthly_call_credit") or _COINGECKO_LIMIT
            if not isinstance(used, int) or isinstance(used, bool):
                _cache_live_failure()
                return None
            value = {
                "used": used,
                "limit": int(limit),
                "observed_at": _now_iso(),
                "source": "live",
                "served_from_cache": False,
            }
        except Exception:
            _cache_live_failure()
            return None
        with _key_cache_lock:
            _key_cache["at"] = time.monotonic()
            _key_cache["value"] = dict(value)
            _key_cache["failure_at"] = None
        _persist_usage_snapshot(config, value)
        return value


def _record_cached_key_read(config: BackendConfig) -> None:
    """Best-effort ``cached`` record for a /key read served from cache.

    WS7 GAP 52: the read spent no live call, so the record costs
    0 and is labelled ``cached``. No accounting path configured
    means nowhere durable to write — the record is skipped, the
    same as the aggregate is today. Never raises: accounting
    must not fail a health/usage read.
    """
    if config.accounting_path is None:
        return
    try:
        from tailproof.providers.coingecko.accounting import RequestAccounting

        RequestAccounting(config.accounting_path).record_request(
            "/key", method="GET", outcome="cached", source="cache",
        )
    except Exception as exc:  # noqa: BLE001 - accounting never fails a read
        logger.warning(json.dumps({
            "event": "cached_key_read_record_failed",
            "error": str(exc) or exc.__class__.__name__,
        }))


def _set_client_request_context(client, **context) -> None:
    """Attribute a client's requests, when it supports attribution.

    Duck-typed on purpose: the real client implements
    ``set_request_context``; test fakes standing in for the client
    (``usage_summary`` only) keep working without it. Never raises.
    """
    setter = getattr(client, "set_request_context", None)
    if callable(setter):
        try:
            setter(**context)
        except Exception as exc:  # noqa: BLE001 - attribution is advisory
            logger.warning(json.dumps({
                "event": "client_request_context_failed",
                "error": str(exc) or exc.__class__.__name__,
            }))


def _client_request_seq(client) -> int:
    """Last record sequence a client's accounting has seen, or 0.

    Duck-typed like :func:`_set_client_request_context`: the real
    accounting object exposes it via ``summary()["request_seq"]``;
    a fake client without accounting yields 0.
    """
    accounting = getattr(client, "accounting", None)
    summary = getattr(accounting, "summary", None)
    if not callable(summary):
        return 0
    try:
        return int(summary().get("request_seq", 0) or 0)
    except Exception:  # noqa: BLE001 - records are advisory, not the run
        return 0


def _client_request_records(
    client, *, investigation_id: str | None = None, before_seq: int = 0
) -> list:
    """Per-request records made through a client for one run, or [].

    Attributed first: when an investigation id is known, the
    records are the ones carrying it (``requests_for``) — that
    stays exact even when the accounting file is shared with
    other runs, whose records a fresh client loads into its tail
    on construction. Without an id, the fallback is the records
    sequenced after ``before_seq`` (the sequence when the run
    started). Duck-typed: a fake client without an accounting
    object yields [].
    """
    accounting = getattr(client, "accounting", None)
    if accounting is None:
        return []
    if investigation_id is not None:
        requests_for = getattr(accounting, "requests_for", None)
        if callable(requests_for):
            try:
                return [
                    dict(record)
                    for record in requests_for(
                        investigation_id=investigation_id
                    )
                ]
            except Exception:  # noqa: BLE001 - records are advisory
                return []
    all_records = getattr(accounting, "all_records", None)
    if not callable(all_records):
        return []
    try:
        return [
            dict(record)
            for record in all_records()
            if int(record.get("seq", 0) or 0) > before_seq
        ]
    except Exception:  # noqa: BLE001 - records are advisory, not the run
        return []


def run_investigation(
    mint: str,
    pool: str | None,
    config: BackendConfig,
    investigation_id: str | None = None,
    *,
    coingecko_blocked: bool = False,
    coingecko_block_reason: str | None = None,
    prior_creator_record: dict | None = None,
    prior_census_record: dict | None = None,
    prior_owner_scan_record: dict | None = None,
    prior_trace_record: dict | None = None,
    prior_pool_creations_record: dict | None = None,
    prior_originality_record: dict | None = None,
    elapsed_before_s: float = 0.0,
) -> dict:
    """Run one investigation through the shared engine.

    Returns the investigation record fields (status ``completed``
    or ``could_not_run``, verdict, report Markdown + JSON, evidence
    entries, CoinGecko calls this run). Raises ``ValueError`` for
    caller-input errors (unknown or unmeasurable requested pool)
    and propagates engine failures — the caller marks the
    investigation ``failed``. The mint is validated by the API
    layer before this is called.

    CoinGecko is never deliberately blocked here (founder decision
    1, revised 4 Dec 2026, FD-2026-12-04-05): there is no freeze
    guard. Budget enforcement is the circuit breaker, applied by
    the caller before invoking the engine.

    ``coingecko_blocked`` (WS7 gap 46) is the degraded-mode entry
    point: the caller (the investigation starter, on a budget
    refusal) has already established that no CoinGecko spend is
    allowed for this run. No CoinGecko client is built at all —
    the run cannot spend a call it does not have — and the
    engine runs :func:`tailproof.service.check_mint` with
    ``coingecko=None`` so the investigation proceeds on Solana
    evidence. ``coingecko_calls_this_run`` is 0 by construction.
    Per-request accounting (WS7 GAP 52): every CoinGecko request
    the run makes is attributed to the investigation (explicit
    ``investigation_id``, else the id set by
    :func:`investigation_context` around the runner call) and the
    run's per-request records are returned as
    ``coingecko_request_records`` alongside the aggregate
    ``coingecko_calls_this_run``. A degraded run makes no
    CoinGecko calls, so its record list is empty by construction.

    ``prior_creator_record`` is a completed creator record from
    a stored investigation for this mint (the durable path —
    the backend looks it up from the Postgres-backed store
    before the run; see ``backend.main``). When valid it is
    reused with zero walk calls and only the holding is re-read
    fresh; without it the walk resumes from the ``checkpoints/``
    file or starts from scratch. The creator checkpoint dir is
    the same ``checkpoints/`` sibling as the market checkpoint
    dir (``BackendConfig.checkpoint_dir``) — on the Railway
    volume in the production layout, so checkpoint files
    survive a redeploy there; a completed record (in Postgres,
    via the stored report) survives regardless of layout.

    ``prior_census_record`` is a completed holder-census record
    from a stored investigation for this mint (the durable path
    — the backend looks it up from the Postgres-backed store
    before the run; see ``backend.main``). When valid AND
    observed within 24 hours it is reused with zero DAS calls;
    when older, absent, or invalid the census is re-fetched.

    ``prior_trace_record`` is a transfer-trace record from a
    stored investigation for this mint (the durable path — the
    backend looks it up from the Postgres-backed store before
    the run; see ``backend.main``). Unlike the creator/census/
    owner-scan lookups, which return only completed records, this
    lookup returns the latest structurally valid record whether
    complete or incomplete: a creator-scale wallet cannot
    complete its trace in one run, so the durable resume state
    (cursor + transfers found so far) must survive a deploy.
    When the record is complete AND observed within 24 hours it
    is reused with zero RPC calls; when complete but stale it
    refreshes incrementally; when incomplete it resumes from its
    cursor.

    ``prior_pool_creations_record`` is a pool-creation record
    from a stored investigation for this mint (the durable path
    — the backend looks it up from the Postgres-backed store
    before the run; see ``backend.main``). Like the trace lookup
    it returns the latest structurally valid record whether
    complete or incomplete: a heavy pool cannot complete its
    oldest-signature walk in one run, so the durable resume
    state (per-pool cursors + attested entries so far) must
    survive a deploy. Completed per-pool entries are reused with
    zero RPC calls; incomplete entries resume from their stored
    cursors.

    ``prior_originality_record`` is a same-symbol ordering record
    from a stored investigation for this mint (the durable path —
    the backend looks it up from the Postgres-backed store
    before the run; see ``backend.main``). When complete AND
    observed within 24 hours it is reused with zero CoinGecko
    calls; when older, absent, or invalid the search re-runs.
    """
    cfg = load_config()
    rpc = SolanaRpcClient(cfg.solana_rpc_url)
    store = EvidenceStore(config.evidence_dir)
    def _progress(message: str) -> None:
        # Stage lines for the server log. The engine emits no stage
        # logging of its own, and the backend previously passed no
        # progress callback, so a stalled run was undiagnosable from
        # logs alone (P0, 3 Dec 2026: the hung investigation's last
        # reached stage is unknowable). Each line carries the mint
        # so a future stall can be traced to its last stage.
        logger.info(json.dumps({
            "event": "investigation_progress",
            "mint": mint,
            "stage": message,
        }))

    # Market checkpoint resume (Phase C, C1): checkpoints live in a
    # `checkpoints/` sibling of the evidence store, on the same
    # Railway volume, so windowed market fetches survive restarts
    # and complete across checks. They are mutable working state,
    # not write-once evidence — the EvidenceStore never manages
    # them.
    if coingecko_blocked:
        # Degraded mode (WS7 gap 46): no CoinGecko client is
        # built, so this run cannot make a CoinGecko call.
        outcome = check_mint(
            mint, coingecko=None, rpc=rpc, store=store, pool=pool,
            market_checkpoint_dir=config.checkpoint_dir,
            creator_checkpoint_dir=config.checkpoint_dir,
            prior_creator_record=prior_creator_record,
            prior_census_record=prior_census_record,
            prior_owner_scan_record=prior_owner_scan_record,
            prior_trace_record=prior_trace_record,
            prior_pool_creations_record=prior_pool_creations_record,
            progress=_progress,
            coingecko_block_reason=coingecko_block_reason,
            **({"elapsed_before_s": elapsed_before_s}
               if elapsed_before_s else {}),
        )
        calls_this_run = 0
        # No CoinGecko client exists on this path, so there are no
        # per-request records to attribute (WS7 GAP 52).
        request_records = []
    else:
        cg = build_client(accounting_path=config.accounting_path)
        # Route 3: the GeckoTerminal pool-list cross-check — a
        # keyless client against a separate free endpoint, zero
        # CoinGecko cost. Built only on the non-blocked path: in
        # degraded mode there is no CoinGecko list to cross-check.
        gt = GeckoTerminalClient()
        # Insight 04: the Jupiter exit simulation — a keyless
        # client against the Swap API v1 quote endpoint, zero
        # cost. Built only on the non-blocked path: in degraded
        # mode there is no CoinGecko spot price to size the tiers.
        jup = JupiterClient()
        # D-19A: candidate discovery's Jupiter source — a keyless
        # client against the Token API v2 search endpoint, zero
        # cost. Built only on the non-blocked path: in degraded
        # mode there is no name/symbol to search by.
        jup_tokens = JupiterTokenClient()
        # Per-request accounting (WS7 GAP 52): attribute this run's
        # CoinGecko requests to the investigation.
        inv_id = investigation_id or current_investigation_id()
        _set_client_request_context(
            cg, investigation_id=inv_id, mint=mint,
        )
        before_seq = _client_request_seq(cg)
        before = cg.usage_summary()["total_calls"]
        # The run's own spend is measured on its own client
        # instance (criterion-10 accounting fix): the shared
        # accounting total also moves for concurrent writers
        # (another investigation, a live /key read from /health),
        # so a shared-total delta overstates this run whenever
        # anything else spends during it. Fake clients without
        # the counter keep the shared-delta fallback.
        before_own = getattr(cg, "calls_made", None)
        outcome = check_mint(
            mint, coingecko=cg, rpc=rpc, store=store, pool=pool,
            market_checkpoint_dir=config.checkpoint_dir,
            creator_checkpoint_dir=config.checkpoint_dir,
            prior_creator_record=prior_creator_record,
            prior_census_record=prior_census_record,
            prior_owner_scan_record=prior_owner_scan_record,
            prior_trace_record=prior_trace_record,
            prior_pool_creations_record=prior_pool_creations_record,
            prior_originality_record=prior_originality_record,
            progress=_progress,
            geckoterminal=gt,
            jupiter=jup,
            jupiter_tokens=jup_tokens,
            **({"elapsed_before_s": elapsed_before_s}
               if elapsed_before_s else {}),
        )
        own_calls = getattr(cg, "calls_made", None)
        if isinstance(own_calls, int) and isinstance(before_own, int):
            calls_this_run = own_calls - before_own
        else:
            calls_this_run = cg.usage_summary()["total_calls"] - before
        request_records = _client_request_records(
            cg, investigation_id=inv_id, before_seq=before_seq,
        )
    report = outcome.report
    assert report is not None  # the engine always stores a report
    selected = outcome.selected_pool
    return {
        # Propagate the engine's own status (BEI-2026-12-04-01):
        # pool-discovery failure returns "could_not_run" from
        # check_mint; hardcoding "completed" here used to report
        # a check that could not run as completed. The record
        # still carries the report (the engine writes one even
        # when it could not run), so callers can show it.
        "status": outcome.status,
        "exit_code": outcome.exit_code,
        "pool": getattr(selected, "address", None) or pool,
        "verdict": report.verdict,
        "verdict_reason": report.verdict_reason,
        "report_markdown": report.markdown,
        "report": report.data,
        "evidence_entries": list(outcome.evidence_entries),
        # Report file refs (BEI-2026-12-04-01): store_report's
        # md+json entries used to stop at the evidence-dir ledger
        # and never reach the stored record, so the record's
        # evidence pointed at files with no reverse lookup. The
        # record now carries them (filename, sha256, timestamp).
        "report_entries": (
            list(outcome.report_entries)
            if outcome.report_entries is not None
            else []
        ),
        "coingecko_calls_this_run": calls_this_run,
        "degraded_mode": coingecko_blocked,
        "coingecko_block_reason": coingecko_block_reason,
        # Per-request ledger for this run (WS7 GAP 52): one record
        # per CoinGecko attempt the run made, attributed to this
        # investigation — the stored record carries its own
        # accounting, not just the aggregate count. Empty on the
        # degraded path (no CoinGecko client, no calls).
        "coingecko_request_records": request_records,
        "error": None,
    }
