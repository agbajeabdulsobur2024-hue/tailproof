"""WS5 — autonomous monitoring: deterministic subscription model,
baseline extraction and event detection (agent spec §10, §16 WS5).

Pure logic, no I/O: persistence lives in :mod:`backend.store`,
orchestration in :mod:`backend.monitor_service`. The detector —
not the LLM — decides whether a measurable event occurred.

Design constraints (founder decision 7, 4 Dec 2026):
- Default observation cadence is hourly; cadence is
  user-configurable only within enforced system limits, never
  silently aggressive.
- Only explicit, supported conditions. No invented universal
  thresholds: every threshold condition requires a
  user-configured threshold, validated for range.
- Detection is deterministic against the stored baseline.
- Deduplication + a one-hour cooldown per subscription/event
  type.
- Alerts originate only from persisted, evidence-backed
  deterministic events — never merely because the LLM finds
  something interesting.

Observation semantics — what the engine can actually observe
over time (verified against ``src/tailproof``):
- The engine's market window is FIXED (creation+24h). A later
  observation re-measures the same window, so a volume or trade
  count change is a DATA REVISION of that fixed window, never
  new trading activity in a new window. The detector only
  compares volume/trade count when both observations state the
  same window, and the event says so explicitly.
- Boundary liquidity is likewise a fixed-point measurement at
  creation+24h. A change is a re-measurement revision, and the
  event says so. Live liquidity movement is NOT observable
  through the current engine: ``current_reserve_in_usd`` is
  verified unreliable on long-tail pools (``market.py``
  ``RESERVE_WARNING`` — ABR $3.5B reserve vs $3.2k FDV) and is
  recorded for context only, never used as a detection input.
  That is a genuine remaining gap, recorded in the WS5 report.
- Genuinely time-varying: ``current_price_usd`` / ``current_fdv_usd``
  (current pool state) and the discovered pool set.
- Failed provider observations are gaps, never zero and never
  "no change": a missing value is never compared, and a failed
  collection produces no event at all (acceptance E42).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# -- version / limits -------------------------------------------------------

MONITOR_VERSION = "ws5-1"

# Founder decision 7: hourly default. The floor prevents
# silently aggressive polling; the ceiling keeps a subscription
# from going effectively dormant while still "active".
DEFAULT_CADENCE_SECONDS = 3600
MIN_CADENCE_SECONDS = 900  # 15 minutes
MAX_CADENCE_SECONDS = 7 * 24 * 3600  # one week

# Founder decision 7: one-hour cooldown per subscription/event
# type. Configurable within limits; the default is the approved
# initial value.
DEFAULT_COOLDOWN_SECONDS = 3600
MIN_COOLDOWN_SECONDS = 300
MAX_COOLDOWN_SECONDS = 24 * 3600

# Consecutive failed observations before the monitor auto-pauses
# (§10.6: pause when a source is unavailable). The pause reason
# is recorded on the subscription; resume re-attempts collection.
MAX_CONSECUTIVE_FAILED_OBSERVATIONS = 3

# Per-owner cap: bounds provider spend from one owner creating
# unbounded hourly monitors. WS6 authorisation may tighten it.
MAX_SUBSCRIPTIONS_PER_OWNER = 20

# Supported deterministic conditions (§10.4). Threshold
# conditions require an explicit user-configured threshold;
# threshold-free conditions need none. Anything else is rejected
# by validate_conditions — the detector never invents a rule.
SUPPORTED_CONDITION_TYPES = frozenset({
    "liquidity_change_pct",   # boundary_liquidity_usd, per pool
    "price_change_pct",       # current_price_usd, per pool
    "volume_change_pct",      # window volume_usd, same window only
    "trade_count_change_pct",  # window trade_count, same window only
    "new_pool",               # pool address not in the baseline set
    "pool_lifecycle_change",  # pool vanished / classification changed
})

# Thresholds are relative percent changes, validated to a sane
# range. Zero or negative would fire on any noise; above 10000%
# (100x) is not a meaningful monitoring threshold.
MIN_THRESHOLD_PCT = 0.0001
MAX_THRESHOLD_PCT = 10000.0

THRESHOLD_CONDITION_TYPES = frozenset({
    "liquidity_change_pct",
    "price_change_pct",
    "volume_change_pct",
    "trade_count_change_pct",
})

SUBSCRIPTION_STATES = frozenset({
    "active", "paused", "cancelled", "expired",
})

# Event types emitted by the detector (one per condition type,
# except lifecycle which keeps its own name).
EVENT_TYPES = frozenset({
    "liquidity_change",
    "price_change",
    "volume_change",
    "trade_count_change",
    "new_pool",
    "pool_lifecycle_change",
})

_CONDITION_TO_EVENT = {
    "liquidity_change_pct": "liquidity_change",
    "price_change_pct": "price_change",
    "volume_change_pct": "volume_change",
    "trade_count_change_pct": "trade_count_change",
    "new_pool": "new_pool",
    "pool_lifecycle_change": "pool_lifecycle_change",
}


class MonitoringValidationError(ValueError):
    """A subscription, condition or cadence is malformed."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _add_seconds_iso(value: str, seconds: int) -> str:
    moment = _parse_iso(value) + timedelta(seconds=seconds)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_decimal(value) -> Decimal | None:
    """Parse an engine numeric (Decimal string, int, float).

    Returns None for missing/non-numeric values — never zero.
    A value that cannot be parsed is missing, not 0.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _pct_change(old: Decimal, new: Decimal) -> float | None:
    """Relative percent change, or None when incomparable.

    old == 0 with new != 0 is a move from zero: the relative
    change is undefined, so the caller treats any non-zero move
    from a zero baseline as a firing change and records the
    absolute delta instead of a percent.
    """
    if old == 0:
        return None
    return float((new - old) / old * 100)


# -- validation -------------------------------------------------------------

def validate_timezone(timezone_name: str) -> str:
    """A valid IANA timezone name (scheduling stays UTC-anchored;
    the timezone is the subscription's display/policy label)."""
    if not isinstance(timezone_name, str) or not timezone_name.strip():
        raise MonitoringValidationError(
            "timezone must be a non-empty IANA name"
        )
    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise MonitoringValidationError(
            f"unknown timezone: {timezone_name!r}"
        )
    return timezone_name


def validate_cadence(cadence_seconds: int) -> int:
    """Cadence within the enforced system limits."""
    if (
        not isinstance(cadence_seconds, int)
        or isinstance(cadence_seconds, bool)
    ):
        raise MonitoringValidationError(
            "cadence_seconds must be an integer number of seconds"
        )
    if not MIN_CADENCE_SECONDS <= cadence_seconds <= MAX_CADENCE_SECONDS:
        raise MonitoringValidationError(
            "cadence_seconds must be between "
            f"{MIN_CADENCE_SECONDS} and {MAX_CADENCE_SECONDS} "
            f"(got {cadence_seconds})"
        )
    return cadence_seconds


def validate_cooldown(cooldown_seconds: int) -> int:
    if (
        not isinstance(cooldown_seconds, int)
        or isinstance(cooldown_seconds, bool)
    ):
        raise MonitoringValidationError(
            "cooldown_seconds must be an integer number of seconds"
        )
    if not MIN_COOLDOWN_SECONDS <= cooldown_seconds <= MAX_COOLDOWN_SECONDS:
        raise MonitoringValidationError(
            "cooldown_seconds must be between "
            f"{MIN_COOLDOWN_SECONDS} and {MAX_COOLDOWN_SECONDS} "
            f"(got {cooldown_seconds})"
        )
    return cooldown_seconds


def validate_conditions(conditions) -> list[dict]:
    """Validate the explicit supported conditions.

    Every threshold condition MUST carry its own threshold
    (``threshold_pct``); no universal default is invented. A
    condition naming an unknown type, a missing/out-of-range
    threshold, or a non-dict entry is rejected. An empty list is
    rejected: a monitor that can detect nothing is a
    misconfiguration, not a monitor.
    """
    if not isinstance(conditions, list) or not conditions:
        raise MonitoringValidationError(
            "conditions must be a non-empty list of supported "
            "monitoring conditions"
        )
    cleaned: list[dict] = []
    seen_types: set[str] = set()
    for condition in conditions:
        if not isinstance(condition, dict):
            raise MonitoringValidationError(
                "each condition must be a dict"
            )
        cond_type = condition.get("type")
        if cond_type not in SUPPORTED_CONDITION_TYPES:
            raise MonitoringValidationError(
                f"unsupported monitoring condition: {cond_type!r}; "
                "supported: "
                + ", ".join(sorted(SUPPORTED_CONDITION_TYPES))
            )
        if cond_type in seen_types:
            raise MonitoringValidationError(
                f"duplicate condition type: {cond_type!r}"
            )
        seen_types.add(cond_type)
        entry: dict = {"type": cond_type}
        if cond_type in THRESHOLD_CONDITION_TYPES:
            threshold = condition.get("threshold_pct")
            if (
                not isinstance(threshold, (int, float))
                or isinstance(threshold, bool)
            ):
                raise MonitoringValidationError(
                    f"condition {cond_type!r} requires an explicit "
                    "numeric 'threshold_pct' (no universal default "
                    "is invented)"
                )
            if not MIN_THRESHOLD_PCT <= float(threshold) <= MAX_THRESHOLD_PCT:
                raise MonitoringValidationError(
                    f"threshold_pct for {cond_type!r} must be between "
                    f"{MIN_THRESHOLD_PCT} and {MAX_THRESHOLD_PCT} "
                    f"(got {threshold})"
                )
            entry["threshold_pct"] = float(threshold)
        pool = condition.get("pool")
        if pool is not None:
            if not isinstance(pool, str) or not pool.strip():
                raise MonitoringValidationError(
                    "condition 'pool' must be a non-empty string "
                    "when given"
                )
            entry["pool"] = pool
        cleaned.append(entry)
    return cleaned


# -- subscription record ----------------------------------------------------

def new_subscription(
    owner: str,
    mint: str,
    *,
    pool: str | None = None,
    objective: str = "",
    conditions: list[dict] | None = None,
    cadence_seconds: int = DEFAULT_CADENCE_SECONDS,
    timezone_name: str = "UTC",
    cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
    notify_channels: dict | None = None,
    expires_at: str | None = None,
    now: str | None = None,
) -> dict:
    """Build a subscription record (state ``active``; the caller
    attaches the baseline before/after creation — see
    :mod:`backend.monitor_service`).

    Validation only; no I/O. Raises MonitoringValidationError on
    a malformed field.
    """
    if not isinstance(owner, str) or not owner.strip():
        raise MonitoringValidationError("owner must be a non-empty string")
    if not isinstance(mint, str) or not mint.strip():
        raise MonitoringValidationError("mint must be a non-empty string")
    if pool is not None and (not isinstance(pool, str) or not pool.strip()):
        raise MonitoringValidationError(
            "pool must be a non-empty string when given"
        )
    if not isinstance(objective, str):
        raise MonitoringValidationError("objective must be a string")
    conditions = validate_conditions(conditions)
    cadence_seconds = validate_cadence(cadence_seconds)
    timezone_name = validate_timezone(timezone_name)
    cooldown_seconds = validate_cooldown(cooldown_seconds)
    channels = dict(notify_channels or {})
    if channels.get("telegram_chat_id") is not None and not isinstance(
        channels.get("telegram_chat_id"), int
    ):
        raise MonitoringValidationError(
            "notify_channels.telegram_chat_id must be an integer "
            "chat id when given"
        )
    if expires_at is not None:
        expiry = _parse_iso(expires_at)
        moment = _parse_iso(now) if now else datetime.now(timezone.utc)
        if expiry <= moment:
            raise MonitoringValidationError(
                "expires_at must be in the future"
            )
    now = now or _now_iso()
    return {
        "subscription_id": uuid.uuid4().hex,
        "owner": owner,
        "chain": "solana",
        "mint": mint,
        "pool": pool,
        "objective": objective,
        "description": objective,
        "state": "active",
        "cadence_seconds": cadence_seconds,
        "timezone": timezone_name,
        "conditions": conditions,
        "cooldown_seconds": cooldown_seconds,
        "notify_channels": {"in_app": True, **channels},
        "baseline_observation_id": None,
        "baseline_status": "missing",
        "baseline_missing": [],
        "last_attempted_at": None,
        "last_successful_at": None,
        "next_observation_at": _add_seconds_iso(now, cadence_seconds),
        "last_event_id": None,
        "last_notification_id": None,
        "consecutive_failures": 0,
        "pause_reason": None,
        "expires_at": expires_at,
        "created_at": now,
        "updated_at": now,
    }


# -- observation extraction -------------------------------------------------
#
# An observation is the monitor's unit of evidence: one collection
# run over one subscription's scope, with per-pool values, source
# timestamps and coverage. Missing values stay None — never zero.

def extract_observation(
    report: dict,
    *,
    subscription_id: str,
    owner: str,
    investigation_id: str | None = None,
    observed_at: str | None = None,
) -> dict:
    """Build an observation from a stored engine report.

    The report is the engine's JSON (``report`` field of a
    completed investigation record). Identity, market rows and
    liquidity observations are copied with their values as
    returned; anything absent is recorded as a gap, never
    synthesised.
    """
    report = report or {}
    mint = report.get("mint")
    identity = report.get("identity") or {}
    discovered = identity.get("pools") or []
    pool_addresses: list[str] = []
    pools: list[dict] = []
    for pool in discovered:
        address = pool.get("address") if isinstance(pool, dict) else pool
        if isinstance(address, str) and address:
            pool_addresses.append(address)
            pools.append({
                "address": address,
                "name": pool.get("name") if isinstance(pool, dict) else None,
                "program": (
                    pool.get("program") if isinstance(pool, dict) else None
                ),
            })
    market: dict[str, dict] = {}
    for row in report.get("market") or []:
        if not isinstance(row, dict) or not row.get("pool"):
            continue
        market[row["pool"]] = {
            "volume_usd": row.get("volume_usd"),
            "trade_count": row.get("trade_count"),
            "volume_complete": bool(row.get("volume_complete")),
            "window_from": row.get("from_iso"),
            "window_to": row.get("to_iso"),
            "current_price_usd": row.get("current_price_usd"),
            "current_fdv_usd": row.get("current_fdv_usd"),
            # Recorded for context only: the engine has verified
            # reserve_in_usd unreliable on long-tail pools, so it
            # is NEVER a detection input (see module docstring).
            "current_reserve_in_usd": row.get("current_reserve_in_usd"),
            "reserve_warning": row.get("reserve_warning"),
            "error": row.get("error"),
        }
    liquidity: dict[str, dict] = {}
    for obs in report.get("liquidity_observations") or []:
        if not isinstance(obs, dict) or not obs.get("pool"):
            continue
        current_liq = obs.get("current_liquidity") or {}
        liquidity[obs["pool"]] = {
            "boundary_liquidity_usd": obs.get("boundary_liquidity_usd"),
            "classification": obs.get("classification"),
            "evidence_refs": list(obs.get("evidence_refs") or []),
            "boundary_tx_hash": obs.get("boundary_tx_hash"),
            # Solana-verified evidence for the check log (13 Dec
            # 2026 autonomy bundle): slots and measured pool
            # liquidity from the existing RPC paths, copied from
            # the report. Absent stays None — never invented.
            "boundary_slot": obs.get("boundary_slot"),
            "solana_slot": current_liq.get("sol_slot"),
            "measured_liquidity_usd": current_liq.get("liquidity_usd"),
            "measured_liquidity_classification": current_liq.get(
                "classification"),
            "measured_at_utc": current_liq.get("observed_at_utc"),
        }
    gaps: list[str] = []
    if not identity.get("name") and not identity.get("symbol"):
        gaps.append("token identity unresolved")
    if not pool_addresses:
        gaps.append("no pools discovered")
    for address in pool_addresses:
        if address not in market:
            gaps.append(f"market data missing for pool {address}")
        if address not in liquidity:
            gaps.append(
                f"liquidity observation missing for pool {address}"
            )
    observed_at = observed_at or _now_iso()
    return {
        "observation_id": uuid.uuid4().hex,
        "subscription_id": subscription_id,
        "owner": owner,
        "mint": mint,
        "status": "collected",
        "observed_at": observed_at,
        "investigation_id": investigation_id,
        "source": "coingecko+solana-rpc",
        "coverage": {
            "identity_resolved": bool(
                identity.get("name") or identity.get("symbol")
            ),
            "pools_discovered": list(pool_addresses),
            "pools_discovered_complete": bool(pool_addresses),
            "market_pools": len(market),
            "liquidity_pools": len(liquidity),
        },
        "pools": pools,
        "market": market,
        "liquidity": liquidity,
        "gaps": gaps,
        "error": None,
    }


def failed_observation(
    *,
    subscription_id: str,
    owner: str,
    mint: str,
    error: str,
    investigation_id: str | None = None,
    observed_at: str | None = None,
) -> dict:
    """An observation attempt that collected nothing usable.

    A failed provider observation is a gap, never zero and never
    "no change": it carries no values at all, so the detector
    can never compare against it (E42).
    """
    return {
        "observation_id": uuid.uuid4().hex,
        "subscription_id": subscription_id,
        "owner": owner,
        "mint": mint,
        "status": "failed",
        "observed_at": observed_at or _now_iso(),
        "investigation_id": investigation_id,
        "source": "coingecko+solana-rpc",
        "coverage": {
            "identity_resolved": False,
            "pools_discovered": [],
            "pools_discovered_complete": False,
            "market_pools": 0,
            "liquidity_pools": 0,
        },
        "pools": [],
        "market": {},
        "liquidity": {},
        "gaps": [f"observation failed: {error}"],
        "error": error,
    }


def baseline_summary(observation: dict | None) -> dict:
    """Baseline status for activation (§10.3, E34/E35).

    ``complete``: an observation with no gaps. ``partial``: an
    observation with gaps, disclosed. ``missing``: no usable
    observation — the monitor must not activate on it.
    """
    if observation is None or observation.get("status") != "collected":
        return {
            "status": "missing",
            "missing": [
                "no baseline observation could be collected",
            ],
        }
    gaps = list(observation.get("gaps") or [])
    if not gaps:
        return {"status": "complete", "missing": []}
    return {"status": "partial", "missing": gaps}


# -- deterministic detection ------------------------------------------------

def _condition_pools(condition: dict, subscription: dict,
                     baseline: dict) -> list[str]:
    """Pools a condition applies to: the condition's pool, else
    the subscription's pool, else every baseline pool."""
    if condition.get("pool"):
        return [condition["pool"]]
    if subscription.get("pool"):
        return [subscription["pool"]]
    return list(
        (baseline.get("coverage") or {}).get("pools_discovered") or []
    )


def _numeric_event(
    *, event_type: str, condition: dict, subscription: dict,
    baseline: dict, current: dict, pool: str,
    baseline_value, current_value, units: str, detected_at: str,
    value_note: str | None = None,
) -> dict | None:
    """Compare one numeric pair; None when incomparable or below
    threshold. Missing values are never compared (E42)."""
    old = _parse_decimal(baseline_value)
    new = _parse_decimal(current_value)
    if old is None or new is None:
        return None
    threshold = float(condition["threshold_pct"])
    if old == 0:
        # A move from a zero baseline has no defined percent
        # change; any non-zero move exceeds any positive
        # threshold, so it fires with the absolute delta.
        if new == 0:
            return None
        delta = new
        pct = None
        fired = True
    else:
        pct = _pct_change(old, new)
        if pct is None or abs(pct) < threshold:
            return None
        delta = new - old
        fired = True
    if not fired:
        return None
    direction = "increase" if delta > 0 else "decrease"
    return {
        "event_id": uuid.uuid4().hex,
        "subscription_id": subscription["subscription_id"],
        "owner": subscription["owner"],
        "mint": subscription["mint"],
        "event_type": event_type,
        "scope": pool,
        "rule": (
            f"{condition['type']} threshold_pct={threshold} "
            f"(rule {MONITOR_VERSION})"
        ),
        "rule_version": MONITOR_VERSION,
        "baseline_observation_id": baseline["observation_id"],
        "current_observation_id": current["observation_id"],
        "baseline_value": str(old),
        "current_value": str(new),
        "delta": str(delta),
        "delta_pct": pct,
        "units": units,
        "detected_at": detected_at,
        "severity_inputs": {
            "pct_change": pct,
            "threshold_pct": threshold,
            "direction": direction,
            "value_note": value_note,
        },
        "dedup_key": _dedup_key(
            subscription["subscription_id"], event_type, pool,
            MONITOR_VERSION, str(delta),
        ),
        "status": "detected",
        "follow_up_task_id": None,
        "investigation_id": None,
        "notification_id": None,
    }


def _dedup_key(subscription_id: str, event_type: str, scope: str,
               rule_version: str, delta_signature: str) -> str:
    """Identity of one detected change.

    The same underlying change (same subscription, type, scope
    and delta) detected again — e.g. a re-run over the same
    observations, or a new observation confirming the identical
    change against the fixed baseline — is the SAME event and
    must not create a second row (E39). A genuinely different
    delta is a different event.
    """
    return ":".join([
        subscription_id, event_type, scope, rule_version,
        delta_signature,
    ])


def detect_events(
    subscription: dict,
    baseline: dict,
    current: dict,
    *,
    detected_at: str | None = None,
) -> tuple[list[dict], list[str]]:
    """Deterministic detection of one observation against the
    stored baseline (§10.4, E37/E38).

    Returns (events, incomparable): events carry baseline +
    current observation refs, delta + units, rule/version,
    detected timestamp, severity inputs and dedup key.
    ``incomparable`` names every comparison that could not be
    made because a value was missing — never silently treated
    as no change.
    """
    detected_at = detected_at or _now_iso()
    events: list[dict] = []
    incomparable: list[str] = []
    if baseline.get("status") != "collected":
        return [], ["baseline observation is not collected"]
    if current.get("status") != "collected":
        return [], ["current observation failed; no comparison made"]
    baseline_pools = set(
        (baseline.get("coverage") or {}).get("pools_discovered") or []
    )
    current_pools = set(
        (current.get("coverage") or {}).get("pools_discovered") or []
    )
    current_complete = bool(
        (current.get("coverage") or {}).get("pools_discovered_complete")
    )
    baseline_complete = bool(
        (baseline.get("coverage") or {}).get("pools_discovered_complete")
    )
    for condition in subscription.get("conditions") or []:
        cond_type = condition.get("type")
        if cond_type == "new_pool":
            if not current_complete:
                incomparable.append(
                    "new_pool: current pool discovery incomplete; "
                    "pool set cannot be compared"
                )
                continue
            for pool in sorted(current_pools - baseline_pools):
                events.append({
                    "event_id": uuid.uuid4().hex,
                    "subscription_id": subscription["subscription_id"],
                    "owner": subscription["owner"],
                    "mint": subscription["mint"],
                    "event_type": "new_pool",
                    "scope": pool,
                    "rule": f"new_pool (rule {MONITOR_VERSION})",
                    "rule_version": MONITOR_VERSION,
                    "baseline_observation_id": baseline["observation_id"],
                    "current_observation_id": current["observation_id"],
                    "baseline_value": None,
                    "current_value": pool,
                    "delta": None,
                    "delta_pct": None,
                    "units": "pool_address",
                    "detected_at": detected_at,
                    "severity_inputs": {
                        "pct_change": None,
                        "threshold_pct": None,
                        "direction": "appeared",
                        "value_note": (
                            "Pool address was not in the baseline "
                            "discovered pool set."
                        ),
                    },
                    "dedup_key": _dedup_key(
                        subscription["subscription_id"], "new_pool",
                        pool, MONITOR_VERSION, pool,
                    ),
                    "status": "detected",
                    "follow_up_task_id": None,
                    "investigation_id": None,
                    "notification_id": None,
                })
        elif cond_type == "pool_lifecycle_change":
            if not (baseline_complete and current_complete):
                incomparable.append(
                    "pool_lifecycle_change: pool discovery "
                    "incomplete on baseline or current observation; "
                    "pool set cannot be compared"
                )
                continue
            for pool in sorted(baseline_pools - current_pools):
                events.append({
                    "event_id": uuid.uuid4().hex,
                    "subscription_id": subscription["subscription_id"],
                    "owner": subscription["owner"],
                    "mint": subscription["mint"],
                    "event_type": "pool_lifecycle_change",
                    "scope": pool,
                    "rule": (
                        "pool_lifecycle_change "
                        f"(rule {MONITOR_VERSION})"
                    ),
                    "rule_version": MONITOR_VERSION,
                    "baseline_observation_id": baseline["observation_id"],
                    "current_observation_id": current["observation_id"],
                    "baseline_value": "present",
                    "current_value": "absent",
                    "delta": None,
                    "delta_pct": None,
                    "units": "pool_presence",
                    "detected_at": detected_at,
                    "severity_inputs": {
                        "pct_change": None,
                        "threshold_pct": None,
                        "direction": "disappeared",
                        "value_note": (
                            "Pool was in the baseline discovered set "
                            "and is absent from the current discovered "
                            "set (discovery complete on both)."
                        ),
                    },
                    "dedup_key": _dedup_key(
                        subscription["subscription_id"],
                        "pool_lifecycle_change", pool,
                        MONITOR_VERSION, "present->absent",
                    ),
                    "status": "detected",
                    "follow_up_task_id": None,
                    "investigation_id": None,
                    "notification_id": None,
                })
            baseline_liq = baseline.get("liquidity") or {}
            current_liq = current.get("liquidity") or {}
            for pool in sorted(baseline_pools & current_pools):
                old_class = (baseline_liq.get(pool) or {}).get(
                    "classification"
                )
                new_class = (current_liq.get(pool) or {}).get(
                    "classification"
                )
                if old_class is None or new_class is None:
                    incomparable.append(
                        "pool_lifecycle_change: classification "
                        f"missing for pool {pool}"
                    )
                    continue
                if old_class != new_class:
                    events.append({
                        "event_id": uuid.uuid4().hex,
                        "subscription_id": subscription["subscription_id"],
                        "owner": subscription["owner"],
                        "mint": subscription["mint"],
                        "event_type": "pool_lifecycle_change",
                        "scope": pool,
                        "rule": (
                            "pool_lifecycle_change "
                            f"(rule {MONITOR_VERSION})"
                        ),
                        "rule_version": MONITOR_VERSION,
                        "baseline_observation_id": baseline["observation_id"],
                        "current_observation_id": current["observation_id"],
                        "baseline_value": old_class,
                        "current_value": new_class,
                        "delta": None,
                        "delta_pct": None,
                        "units": "classification",
                        "detected_at": detected_at,
                        "severity_inputs": {
                            "pct_change": None,
                            "threshold_pct": None,
                            "direction": "classification_changed",
                            "value_note": (
                                "Liquidity observation classification "
                                f"changed {old_class} -> {new_class}."
                            ),
                        },
                        "dedup_key": _dedup_key(
                            subscription["subscription_id"],
                            "pool_lifecycle_change", pool,
                            MONITOR_VERSION,
                            f"{old_class}->{new_class}",
                        ),
                        "status": "detected",
                        "follow_up_task_id": None,
                        "investigation_id": None,
                        "notification_id": None,
                    })
        elif cond_type in THRESHOLD_CONDITION_TYPES:
            for pool in _condition_pools(condition, subscription, baseline):
                baseline_market = (baseline.get("market") or {}).get(pool)
                current_market = (current.get("market") or {}).get(pool)
                baseline_liq = (baseline.get("liquidity") or {}).get(pool)
                current_liq = (current.get("liquidity") or {}).get(pool)
                if cond_type == "liquidity_change_pct":
                    if baseline_liq is None or current_liq is None:
                        incomparable.append(
                            "liquidity_change_pct: liquidity "
                            f"observation missing for pool {pool}"
                        )
                        continue
                    event = _numeric_event(
                        event_type="liquidity_change",
                        condition=condition,
                        subscription=subscription,
                        baseline=baseline, current=current, pool=pool,
                        baseline_value=baseline_liq.get(
                            "boundary_liquidity_usd"
                        ),
                        current_value=current_liq.get(
                            "boundary_liquidity_usd"
                        ),
                        units="USD",
                        detected_at=detected_at,
                        value_note=(
                            "Boundary liquidity at creation+24h, "
                            "re-measured: a change is a revision of "
                            "the same fixed-boundary measurement, not "
                            "a live liquidity move. Current reserve "
                            "is not used: it is verified unreliable "
                            "on long-tail pools."
                        ),
                    )
                elif cond_type == "price_change_pct":
                    if baseline_market is None or current_market is None:
                        incomparable.append(
                            "price_change_pct: market data missing "
                            f"for pool {pool}"
                        )
                        continue
                    event = _numeric_event(
                        event_type="price_change",
                        condition=condition,
                        subscription=subscription,
                        baseline=baseline, current=current, pool=pool,
                        baseline_value=baseline_market.get(
                            "current_price_usd"
                        ),
                        current_value=current_market.get(
                            "current_price_usd"
                        ),
                        units="USD per token",
                        detected_at=detected_at,
                    )
                elif cond_type in ("volume_change_pct", "trade_count_change_pct"):
                    if baseline_market is None or current_market is None:
                        incomparable.append(
                            f"{cond_type}: market data missing for "
                            f"pool {pool}"
                        )
                        continue
                    # The engine window is fixed (creation+24h):
                    # only compare identical windows, and say so.
                    if (
                        baseline_market.get("window_from")
                        != current_market.get("window_from")
                        or baseline_market.get("window_to")
                        != current_market.get("window_to")
                    ):
                        incomparable.append(
                            f"{cond_type}: observation windows differ "
                            f"for pool {pool}; volumes across "
                            "different windows are incomparable"
                        )
                        continue
                    if cond_type == "volume_change_pct":
                        if not (
                            baseline_market.get("volume_complete")
                            and current_market.get("volume_complete")
                        ):
                            incomparable.append(
                                "volume_change_pct: window volume is "
                                f"PARTIAL for pool {pool}; a partial "
                                "lower bound is incomparable"
                            )
                            continue
                        event = _numeric_event(
                            event_type="volume_change",
                            condition=condition,
                            subscription=subscription,
                            baseline=baseline, current=current, pool=pool,
                            baseline_value=baseline_market.get("volume_usd"),
                            current_value=current_market.get("volume_usd"),
                            units="USD",
                            detected_at=detected_at,
                            value_note=(
                                "Window volume over the fixed "
                                "creation+24h window "
                                f"[{baseline_market.get('window_from')}, "
                                f"{baseline_market.get('window_to')}): a "
                                "change is a revision from late-arriving "
                                "trade data, not new activity in a new "
                                "window."
                            ),
                        )
                    else:
                        event = _numeric_event(
                            event_type="trade_count_change",
                            condition=condition,
                            subscription=subscription,
                            baseline=baseline, current=current, pool=pool,
                            baseline_value=baseline_market.get("trade_count"),
                            current_value=current_market.get("trade_count"),
                            units="trades",
                            detected_at=detected_at,
                            value_note=(
                                "Trade count over the fixed creation+24h "
                                "window "
                                f"[{baseline_market.get('window_from')}, "
                                f"{baseline_market.get('window_to')}): a "
                                "change is a revision from late-arriving "
                                "trade data, not new activity in a new "
                                "window."
                            ),
                        )
                if event is not None:
                    events.append(event)
    return events, incomparable


# -- notification composition -----------------------------------------------
#
# Evidence-led notification text (§10.7): what changed, confirming
# evidence, why it may matter, what the agent checked next, what
# remains uncertain, link to the full investigation. Composed
# deterministically from the event + the follow-up task result —
# the LLM may explain significance in the investigation report,
# but the notification's facts (the change, the numbers) come
# only from the persisted event.

def _format_alert_value(value, units: str) -> str:
    """Round a measured value for reading: 4 significant figures,
    never the stored decimal's full precision. Stored values and
    firing maths are untouched; this is display only."""
    number = _parse_decimal(value)
    if number is None:
        return str(value)
    if units == "trades":
        return f"{number:,.0f}"
    if number == 0:
        text = "0"
    elif abs(number) >= 1000:
        text = f"{number:,.0f}"
    elif abs(number) >= 1:
        text = f"{number:,.4g}"
    else:
        text = f"{number:.4g}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if units == "USD per token":
        return f"${text} per token"
    if units == "USD":
        return f"${text}"
    return f"{text} {units}".strip()


def _short_address(address: str) -> str:
    address = str(address or "")
    if len(address) > 12:
        return f"{address[:4]}…{address[-4:]}"
    return address


_EVENT_LABELS = {
    "liquidity_change": "Measured liquidity",
    "price_change": "Price",
    "volume_change": "First-24h volume",
    "trade_count_change": "Trade count",
}


def describe_event(event: dict) -> str:
    """One plain-language line stating what changed, with rounded
    numbers, from the persisted event only."""
    event_type = event.get("event_type")
    scope = event.get("scope") or ""
    if event_type == "new_pool":
        return f"A new pool appeared: {_short_address(scope)}."
    if event_type == "pool_lifecycle_change":
        return (
            f"A pool changed or disappeared: {_short_address(scope)} "
            f"({event.get('baseline_value')} → "
            f"{event.get('current_value')})."
        )
    delta = event.get("delta")
    pct = event.get("delta_pct")
    units = event.get("units") or ""
    label = _EVENT_LABELS.get(event_type, "The watched value")
    baseline = _format_alert_value(event.get("baseline_value"), units)
    current = _format_alert_value(event.get("current_value"), units)
    pool = f" in pool {_short_address(scope)}" if scope else ""
    if pct is not None:
        direction = "rose" if pct > 0 else "fell" if pct < 0 else "moved"
        return (
            f"{label}{pool} {direction} {abs(pct):.2f}%, "
            f"from {baseline} to {current}."
        )
    if delta is not None:
        return (
            f"{label}{pool} changed from {baseline} to {current} "
            "(it started at zero, so no percent change applies)."
        )
    return f"{label}{pool} changed."


def _alert_title(event: dict) -> str:
    """Gist-first title: what moved, and the level the user set."""
    event_type = event.get("event_type")
    pct = event.get("delta_pct")
    threshold = (event.get("severity_inputs") or {}).get("threshold_pct")
    label = _EVENT_LABELS.get(event_type)
    if label and pct is not None:
        title = f"{label} moved {pct:+.2f}%"
        if isinstance(threshold, (int, float)):
            title += f" — past your {threshold:g}% watch rule"
        return title
    if event_type == "new_pool":
        return "A new pool appeared for a token you watch"
    if event_type == "pool_lifecycle_change":
        return "A watched pool changed or disappeared"
    return "A token you watch changed"


def _main_blind_spot(unknowns: list) -> str:
    """First unknown, stated once, internal prefixes stripped.
    The same sentence arriving as conflict, unknown and uncertain
    must not repeat three times in one alert."""
    seen: set[str] = set()
    for raw in unknowns or []:
        text = str(raw or "").strip()
        for prefix in ("conflict:", "unknown:", "gap:", "uncertain:"):
            if text.lower().startswith(prefix):
                text = text[len(prefix):].strip()
        if not text:
            continue
        key = text.lower().rstrip(".")
        if key in seen:
            continue
        seen.add(key)
        return text[0].upper() + text[1:]
    return ""


def compose_notification(
    event: dict,
    *,
    investigation_result: dict | None = None,
    frontend_origin: str = "",
) -> dict:
    """Build the alert record for the existing
    ``format_alert``/``send_alert`` renderer.

    ``trigger`` is the deterministic event type (never M4/Signal
    A — the formatter refuses those). ``detail`` is beginner-first:
    what changed in rounded numbers, that Tailproof re-investigated
    on its own, the main blind spot once, and the evidence IDs.
    The raw agent summary (identity confidence, engine wording,
    repeated conflicts) stays in the linked report, not the alert.

    ``investigation_result`` may also carry the follow-up
    investigation's L1 ``conclusion`` (set by the monitor service
    from the stored follow-up record); it passes through as
    ``follow_up_conclusion`` so the alert renderer can lead with
    it. A missing or malformed conclusion is dropped, never
    replaced with a fallback.
    """
    from backend.telegram.formatter import FORBIDDEN_ALERT_TRIGGERS

    trigger = event.get("event_type") or "monitor_event"
    if trigger in FORBIDDEN_ALERT_TRIGGERS:
        raise ValueError(
            f"refusing to compose a forbidden alert trigger {trigger!r}"
        )
    lines = [describe_event(event)]
    event_type = event.get("event_type")
    if event_type == "liquidity_change":
        lines.append(
            "Note: this liquidity figure is re-measured at the same "
            "fixed point, so a change can be a correction to that "
            "measurement, not money moving now."
        )
    elif event_type in ("volume_change", "trade_count_change"):
        lines.append(
            "Note: this covers the token's first 24 hours, so a "
            "change is late data arriving, not new activity now."
        )
    investigation_id = event.get("investigation_id")
    summary = ""
    unknowns: list[str] = []
    if isinstance(investigation_result, dict):
        summary = str(investigation_result.get("summary") or "")
        unknowns = list(investigation_result.get("unknowns") or [])
    if summary.startswith("Agent follow-up failed"):
        detail = summary.split(":", 1)[-1].strip().rstrip(".")
        lines.append(
            "Tailproof tried to re-investigate on its own, but that "
            f"check could not finish ({detail}). The change above "
            "is still measured evidence."
        )
    elif investigation_id or summary:
        lines.append(
            "Tailproof re-investigated the token on its own. "
            "The full report is linked below."
        )
    else:
        lines.append(
            "Tailproof has not finished re-investigating yet. "
            "The change above is measured evidence either way."
        )
    blind_spot = _main_blind_spot(unknowns)
    if blind_spot:
        lines.append(
            "Main blind spot: "
            + blind_spot.rstrip(".")
            + "."
        )
    lines.append(
        "This crossed the level in your watch rule. It is a prompt "
        "to look, not a safe or scam call."
    )
    lines.append(
        "Evidence: baseline observation "
        f"{event.get('baseline_observation_id')}; current "
        f"observation {event.get('current_observation_id')}."
    )
    evidence = [
        {
            "label": "baseline observation",
            "url": event.get("baseline_observation_id") or "",
        },
        {
            "label": "current observation",
            "url": event.get("current_observation_id") or "",
        },
    ]
    # R5: the follow-up investigation's conclusion, when the
    # caller passed it — assessment + stance only (see
    # _follow_up_conclusion). The alert renderer leads with it.
    follow_up_conclusion = _follow_up_conclusion(investigation_result)
    return {
        "trigger": trigger,
        "title": _alert_title(event),
        "detail": "\n\n".join(lines),
        "mint": event.get("mint") or "",
        "investigation_id": investigation_id,
        "evidence": evidence,
        "occurred_at": event.get("detected_at") or "",
        **(
            {"follow_up_conclusion": follow_up_conclusion}
            if follow_up_conclusion is not None
            else {}
        ),
    }

def _follow_up_conclusion(investigation_result: dict | None) -> dict | None:
    """Extract a renderable follow-up conclusion, or None.

    Only the assessment + stance travel in the alert record — the
    full conclusion object stays on the investigation report the
    alert links to. Anything malformed is dropped, never repaired
    with invented text.
    """
    if not isinstance(investigation_result, dict):
        return None
    raw = investigation_result.get("conclusion")
    if not isinstance(raw, dict):
        return None
    assessment = raw.get("assessment")
    if not isinstance(assessment, str) or not assessment.strip():
        return None
    stance = raw.get("stance")
    return {
        "assessment": assessment.strip(),
        "stance": (
            stance.strip()
            if isinstance(stance, str) and stance.strip()
            else ""
        ),
    }
