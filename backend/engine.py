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
from datetime import datetime, timezone
from pathlib import Path

from tailproof.config.client import load_config
from tailproof.experiments.evidence import EvidenceStore
from tailproof.providers.coingecko.client import build_client
from tailproof.providers.solana_rpc.client import SolanaRpcClient
from tailproof.service import check_mint

from .config import BackendConfig

__all__ = [
    "USAGE_SNAPSHOT_FRESHNESS_S",
    "coingecko_usage_status",
    "get_cached_usage",
    "get_coingecko_usage_live",
    "read_usage_snapshot",
    "run_investigation",
    "seed_coingecko_usage_cache",
    "usage_snapshot_path",
]

logger = logging.getLogger("tailproof.backend")

_COINGECKO_LIMIT = 500_000
_KEY_CACHE_TTL_S = 60.0
_key_cache_lock = threading.Lock()
_key_cache: dict = {"at": 0.0, "value": None}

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

    Called once at startup. Seeds only when the snapshot is within
    the freshness window; a stale snapshot is never seeded as live
    usage. Returns a small outcome dict for startup logging.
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

    - ``{"used", "limit"}`` when a live read is within the 60 s TTL.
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
        if value.get("source") == "snapshot":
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
            return {"used": value["used"], "limit": value["limit"]}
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
    """
    now = time.monotonic()
    with _key_cache_lock:
        if (
            _key_cache["value"] is not None
            and _key_cache["value"].get("source", "live") == "live"
            and now - _key_cache["at"] < _KEY_CACHE_TTL_S
        ):
            return dict(_key_cache["value"])
    try:
        cfg = load_config()
        client = build_client(accounting_path=config.accounting_path)
        info = client.key_info()
        used = info.get("current_total_monthly_calls")
        limit = info.get("monthly_call_credit") or _COINGECKO_LIMIT
        if not isinstance(used, int):
            return None
        value = {
            "used": used,
            "limit": int(limit),
            "observed_at": _now_iso(),
            "source": "live",
        }
    except Exception:
        return None
    with _key_cache_lock:
        _key_cache["at"] = now
        _key_cache["value"] = dict(value)
    _persist_usage_snapshot(config, value)
    return value


def run_investigation(
    mint: str,
    pool: str | None,
    config: BackendConfig,
    *,
    coingecko_blocked: bool = False,
    coingecko_block_reason: str | None = None,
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
            market_checkpoint_dir=(
                config.evidence_dir.parent / "checkpoints"
            ),
            progress=_progress,
            coingecko_block_reason=coingecko_block_reason,
        )
        calls_this_run = 0
    else:
        cg = build_client(accounting_path=config.accounting_path)
        before = cg.usage_summary()["total_calls"]
        outcome = check_mint(
            mint, coingecko=cg, rpc=rpc, store=store, pool=pool,
            market_checkpoint_dir=config.evidence_dir.parent / "checkpoints",
            progress=_progress,
        )
        calls_this_run = cg.usage_summary()["total_calls"] - before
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
        "error": None,
    }
