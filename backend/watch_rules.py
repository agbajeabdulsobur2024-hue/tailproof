"""Autonomous watch rules: plain words → strict, bounded rule.

Founder direction 13 Dec 2026 (autonomy bundle). A signed-in user
writes a watch rule in plain words; this module parses it with
bounded deterministic templates only — never an LLM guess — into
the monitoring conditions the existing detector already supports
(:mod:`backend.monitoring`), plus a cadence, an expiry and a hard
cap on total checks. The strict preview states exactly what will
be checked, how often, when it stops, and what it will never do:
no buying, selling, swap or blocking, and no safety score.

Anything outside the templates is rejected with examples, never
silently reinterpreted. Metrics are only those the existing
monitoring observation can re-check: price, boundary-liquidity
re-measurement, first-24h volume / trade-count revision, new
pool, pool lifecycle. Live liquidity movement is NOT claimed:
boundary liquidity is a fixed-point measurement and a change is a
revision of that measurement (see backend/monitoring.py).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from backend.monitoring import (
    DEFAULT_CADENCE_SECONDS,
    MAX_CADENCE_SECONDS,
    MIN_CADENCE_SECONDS,
    MonitoringValidationError,
    validate_conditions,
)

WATCH_RULE_VERSION = "watch-rule-1"

# Hard bounds: a watch rule can never run forever or poll
# aggressively. Defaults: hourly for 7 days.
DEFAULT_DURATION_DAYS = 7
MAX_DURATION_DAYS = 30
MAX_TOTAL_CHECKS = 1000

NEVER_DOES = [
    "It will never buy, sell, swap or block a trade.",
    "It will never give a safety score or a safe/scam verdict.",
    "It will never act on a value it could not measure: a failed "
    "check is logged as a gap, never as no change.",
]

EXAMPLES = [
    "Alert me if the price moves 10% from the baseline, check "
    "every hour for 7 days",
    "Watch for a new pool appearing, check every 6 hours",
    "Tell me if boundary liquidity changes 25% or a pool "
    "disappears, check daily for 14 days",
]

_METRIC_PATTERNS = [
    ("price_change_pct", re.compile(
        r"\bprice\b[^.]*?(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)),
    ("liquidity_change_pct", re.compile(
        r"\bliquidity\b[^.]*?(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)),
    ("volume_change_pct", re.compile(
        r"\bvolume\b[^.]*?(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)),
    ("trade_count_change_pct", re.compile(
        r"\btrade(?:s| count)?\b[^.]*?(\d+(?:\.\d+)?)\s*(?:%|percent)",
        re.I)),
]

_METRIC_LABEL = {
    "price_change_pct": "price",
    "liquidity_change_pct": "boundary liquidity (re-measured at "
                            "creation+24h; a change is a revision "
                            "of that fixed measurement, not a live "
                            "liquidity move)",
    "volume_change_pct": "first-24h volume (same fixed window; a "
                         "change is a data revision)",
    "trade_count_change_pct": "first-24h trade count (same fixed "
                              "window; a change is a data revision)",
    "new_pool": "a new pool appearing",
    "pool_lifecycle_change": "a pool disappearing or changing "
                             "classification",
}


def _cadence(text: str) -> int:
    lowered = text.lower()
    match = re.search(
        r"every\s+(\d+)\s*(minutes?|mins?|hours?|hrs?|days?)", lowered)
    if match:
        amount = int(match.group(1))
        unit = match.group(2)
        seconds = amount * (
            60 if unit.startswith("min")
            else 3600 if unit.startswith(("hour", "hr"))
            else 86400
        )
    elif "every hour" in lowered or "hourly" in lowered:
        seconds = 3600
    elif "every day" in lowered or "daily" in lowered:
        seconds = 86400
    elif "every week" in lowered or "weekly" in lowered:
        seconds = 604800
    else:
        seconds = DEFAULT_CADENCE_SECONDS
    if not MIN_CADENCE_SECONDS <= seconds <= MAX_CADENCE_SECONDS:
        raise MonitoringValidationError(
            "Checks must run between every 15 minutes and every "
            "week. Faster polling is refused, not silently slowed."
        )
    return seconds


def _duration_days(text: str) -> int:
    match = re.search(r"\bfor\s+(\d+)\s*(days?|weeks?)", text.lower())
    if not match:
        return DEFAULT_DURATION_DAYS
    days = int(match.group(1)) * (7 if match.group(2).startswith("week") else 1)
    if days < 1 or days > MAX_DURATION_DAYS:
        raise MonitoringValidationError(
            f"A watch rule runs for between 1 and {MAX_DURATION_DAYS} "
            "days, then stops. Longer is refused, not silently cut."
        )
    return days


def parse_watch_rule(text: str, *, now: str | None = None,
                     expires_at: str | None = None) -> dict:
    """Parse plain words into a strict watch-rule preview.

    Returns the preview dict (also stored on the subscription as
    ``watch_rule``). Raises MonitoringValidationError with
    examples when the words match no supported template.
    """
    if not isinstance(text, str) or not text.strip():
        raise MonitoringValidationError(
            "Write the rule in plain words, for example: "
            + EXAMPLES[0]
        )
    text = " ".join(text.strip().split())
    conditions: list[dict] = []
    for cond_type, pattern in _METRIC_PATTERNS:
        match = pattern.search(text)
        if match:
            conditions.append({
                "type": cond_type,
                "threshold_pct": float(match.group(1)),
            })
    lowered = text.lower()
    if re.search(r"\bnew pool\b", lowered):
        conditions.append({"type": "new_pool"})
    if re.search(
        r"\b(pool disappears|pool vanishes|pool lifecycle|"
        r"classification changes)\b", lowered,
    ):
        conditions.append({"type": "pool_lifecycle_change"})
    if not conditions:
        raise MonitoringValidationError(
            "I could not turn those words into a check I can "
            "actually run, so I will not guess. Supported rules "
            "name a metric and a percent (price, liquidity, "
            "volume, trades), a new pool, or a pool disappearing. "
            "For example: " + " · ".join(EXAMPLES)
        )
    conditions = validate_conditions(conditions)
    cadence = _cadence(text)
    days = _duration_days(text)
    max_checks = min(MAX_TOTAL_CHECKS, (days * 86400) // cadence)
    if max_checks < 1:
        raise MonitoringValidationError(
            "That cadence and duration allow no checks at all."
        )
    moment = (
        datetime.fromisoformat(now.replace("Z", "+00:00"))
        if now else datetime.now(timezone.utc)
    )
    if expires_at is not None:
        # Confirm carries the previewed expiry through exactly,
        # so stored expiry equals previewed expiry. It may not
        # extend beyond the previewed duration or sit in the past.
        try:
            expiry_moment = datetime.fromisoformat(
                expires_at.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            raise MonitoringValidationError(
                "Preview expiry is not a valid timestamp; "
                "preview the rule again.")
        if expiry_moment.tzinfo is None:
            expiry_moment = expiry_moment.replace(tzinfo=timezone.utc)
        if not moment < expiry_moment <= moment + timedelta(days=days):
            raise MonitoringValidationError(
                "Preview expiry is outside the previewed duration; "
                "preview the rule again.")
        expires_at = expiry_moment.astimezone(
            timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        expires_at = (moment + timedelta(days=days)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    checks = []
    for condition in conditions:
        label = _METRIC_LABEL[condition["type"]]
        if "threshold_pct" in condition:
            checks.append(
                f"Alert if {label} changes by at least "
                f"{condition['threshold_pct']:g}% from the "
                "baseline recorded when the rule starts."
            )
        else:
            checks.append(f"Alert if {label} is observed.")
    cadence_label = (
        "every hour" if cadence == 3600
        else "every day" if cadence == 86400
        else f"every {cadence // 60} minutes" if cadence < 3600
        else f"every {cadence // 3600} hours"
    )
    return {
        "version": WATCH_RULE_VERSION,
        "rule_text": text,
        "conditions": conditions,
        "cadence_seconds": cadence,
        "cadence_label": cadence_label,
        "duration_days": days,
        "expires_at": expires_at,
        "max_checks": max_checks,
        "checks": checks,
        "never_does": list(NEVER_DOES),
        "preview_lines": [
            *checks,
            f"Checks run {cadence_label} on their own, at most "
            f"{max_checks} checks, stopping {expires_at} (UTC) "
            "or sooner if you pause or cancel.",
            "Every check is logged as fired, skipped or gap, with the "
            "reason, the measured values and the Solana slot and "
            "measured pool liquidity behind it.",
            "When a check fires, Tailproof re-investigates the "
            "token itself — holder concentration, creator and "
            "mint authority, executable liquidity, all "
            "Solana-verified — and alerts you with the updated "
            "conclusion, evidence and blind spots, here in the "
            "app and on Telegram if your account is linked. "
            "Not merely a "
            "threshold-crossed ping.",
            *NEVER_DOES,
        ],
    }


def check_log(subscription: dict, observations: list[dict],
              events: list[dict]) -> list[dict]:
    """Fired/skipped log derived from stored observations+events.

    Pure presentation over persisted records: the baseline entry,
    then one entry per later observation. An observation with a
    matching event fired; a collected observation with no event
    was skipped (threshold not crossed); a failed observation is
    a gap, never no-change. Evidence values are copied from the
    stored observation, never recomputed or invented.
    """
    events_by_observation: dict[str, list[dict]] = {}
    for event in events:
        key = event.get("current_observation_id")
        if key:
            events_by_observation.setdefault(key, []).append(event)
    baseline_id = subscription.get("baseline_observation_id")
    entries: list[dict] = []
    ordered = sorted(
        observations, key=lambda o: o.get("observed_at") or "")
    for observation in ordered:
        values = {}
        for pool, row in (observation.get("market") or {}).items():
            values[pool] = {
                "current_price_usd": row.get("current_price_usd"),
                "volume_usd": row.get("volume_usd"),
                "trade_count": row.get("trade_count"),
            }
        for pool, row in (observation.get("liquidity") or {}).items():
            values.setdefault(pool, {})["boundary_liquidity_usd"] = (
                row.get("boundary_liquidity_usd"))
        fired = events_by_observation.get(
            observation.get("observation_id"), [])
        if observation.get("observation_id") == baseline_id:
            status, reason = (
                "baseline",
                "Baseline recorded. Later checks compare against "
                "these values.",
            )
        elif observation.get("status") != "collected":
            status, reason = (
                "gap",
                "Check could not collect usable evidence: "
                + (observation.get("error") or "observation failed")
                + ". This is a gap, not no change.",
            )
        elif fired:
            status = "fired"
            reason = "; ".join(
                f"{e.get('event_type')} crossed the rule "
                f"({e.get('baseline_value')} → "
                f"{e.get('current_value')} {e.get('units') or ''})"
                .strip()
                for e in fired
            )
        else:
            status, reason = (
                "skipped",
                "Checked; no condition crossed its threshold, so "
                "no alert was sent.",
            )
        entries.append({
            "checked_at": observation.get("observed_at"),
            "status": status,
            "reason": reason,
            "observation_id": observation.get("observation_id"),
            "investigation_id": observation.get("investigation_id"),
            "evidence_values": values,
            "solana_evidence": {
                pool: {
                    "solana_slot": row.get("solana_slot"),
                    "boundary_slot": row.get("boundary_slot"),
                    "measured_liquidity_usd": row.get(
                        "measured_liquidity_usd"),
                    "measured_liquidity_classification": row.get(
                        "measured_liquidity_classification"),
                    "measured_at_utc": row.get("measured_at_utc"),
                    "boundary_tx_hash": row.get("boundary_tx_hash"),
                }
                for pool, row in (
                    observation.get("liquidity") or {}).items()
            },
            "gaps": list(observation.get("gaps") or []),
            "event_ids": [e.get("event_id") for e in fired],
        })
    return entries


def withheld_claim(report: dict | None) -> dict | None:
    """One claim the agent withheld, from existing report data.

    Presentation only: the first not-established item (or
    unresolved item) with the report's own why-caution reason and
    evidence refs from the matching reason row. Returns None when
    the report records nothing withheld — never invented.
    """
    if not isinstance(report, dict):
        return None
    conclusion = report.get("conclusion") or {}
    meaning = conclusion.get("meaning") or {}
    not_established = meaning.get("not_established") or []
    unresolved = (conclusion.get("lean") or {}).get("unresolved") or []
    items = [i for i in [*not_established, *unresolved]
             if isinstance(i, str) and i.strip()]
    if not items:
        return None
    claim = items[0].strip()
    # Refs from the matching reason row only: the row whose
    # title/detail shares the most significant words (numbers
    # included) with the withheld claim. No match, no refs —
    # never every reason's refs presented as this claim's.
    stop = {"the", "a", "an", "of", "in", "or", "is", "this",
            "that", "whether", "full"}
    claim_words = {
        w for w in re.findall(r"[a-z0-9]+", claim.lower())
        if w not in stop}
    best, best_score = None, 0
    for reason in conclusion.get("reasons") or []:
        if not isinstance(reason, dict):
            continue
        row_words = set(re.findall(
            r"[a-z0-9]+",
            f"{reason.get('title') or ''} "
            f"{reason.get('detail') or ''}".lower()))
        score = len(claim_words & row_words)
        if score > best_score:
            best, best_score = reason, score
    refs = [
        r for r in (best or {}).get("evidence_refs") or []
        if isinstance(r, str)] if best_score else []
    return {
        "withheld": claim,
        "would_change": (
            "Evidence that would change this: a measurement that "
            f"actually establishes {claim} — until then it stays "
            "withheld, however confident the rest of the record "
            "sounds."
        ),
        "why": meaning.get("why_caution") or (
            "The evidence in this record does not establish it, "
            "so the agent does not claim it."
        ),
        "evidence_refs": refs,
        "also_withheld": list(dict.fromkeys(items[1:])),
    }
