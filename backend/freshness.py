"""G2 (autonomous-agent spec, 6 Dec 2026) — follow-up freshness
and sufficiency.

A stored investigation report is historical by construction: the
engine covers creation to creation+24h plus one Route C
measurement. A follow-up asked long after the investigation must
not be answered from stale evidence when the question is about
current state — the agent must start a fresh investigation
instead. A question about what the stored report *said* is still
answerable from it, but the reply must state the report's age.

The freshness horizon is a named, founder-adjustable constant:
``FRESHNESS_HOURS = 24``, matching the engine's 24h coverage
window. A report older than the horizon is stale for
current-state questions. An unparseable timestamp never makes a
report stale — the router falls back to the legacy path rather
than creating tasks on a timestamp it cannot read.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

# Freshness horizon (hours). A stored report older than this is
# stale for questions about current state. Matches the engine's
# 24h coverage window (creation -> creation+24h). Founder-
# adjustable; it is a policy choice, not a derived fact.
FRESHNESS_HOURS = 24

# Current-state phrasing: the question asks what is true now,
# not what the stored report said. The ``recent-change``
# category (change / recent / increase / lately / now vs) is the
# classifier's own signal; these patterns catch the bare
# "now / still / current / latest" forms it does not.
_CURRENT_STATE_PATTERNS = (
    r"\bnow\b",
    r"\bcurrent",
    r"\bstill\b",
    r"\blatest\b",
    r"\btoday\b",
    r"\bhas (it|the|this)\b",
)


def _parse_iso(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def report_generated_at(record: dict | None) -> datetime | None:
    """The stored report's observation time, or None."""
    if not record:
        return None
    report = record.get("report") or {}
    generated = _parse_iso(report.get("generated_at_utc"))
    if generated is not None:
        return generated
    return _parse_iso(record.get("created_at"))


def report_age_hours(
    record: dict | None, now: datetime | None = None,
) -> float | None:
    """Age of the stored report in hours, or None if unknowable."""
    generated = report_generated_at(record)
    if generated is None:
        return None
    moment = now or datetime.now(timezone.utc)
    return max(0.0, (moment - generated).total_seconds() / 3600.0)


def is_stale(record: dict | None, now: datetime | None = None) -> bool:
    """True when the stored report is older than the horizon."""
    age = report_age_hours(record, now=now)
    return age is not None and age > FRESHNESS_HOURS


def asks_about_current_state(message: str) -> bool:
    """True when the question asks what is true now.

    The classifier's ``recent-change`` category is the primary
    signal; the current-state patterns catch the bare forms.
    """
    text = (message or "").lower()
    if any(re.search(p, text) for p in _CURRENT_STATE_PATTERNS):
        return True
    try:
        from backend.assistant import classify_question

        primary, _tied = classify_question(message, has_investigation=True)
        return primary == "recent-change"
    except Exception:  # noqa: BLE001 - classifier failure is not stale
        return False


def assess_follow_up(
    message: str, record: dict | None, now: datetime | None = None,
) -> dict:
    """Decide whether stored evidence answers a follow-up.

    Returns ``{"sufficient": bool, "reason": str, "age_hours":
    float | None, "stale": bool}``. Sufficient is False only
    when a stored report exists, is stale, and the question is
    about current state — that is the one case where a fresh
    investigation is required. Every other case is answered
    from the stored evidence (zero new calls).
    """
    age = report_age_hours(record, now=now)
    stale = age is not None and age > FRESHNESS_HOURS
    if record is None:
        return {
            "sufficient": True, "reason": "no_record",
            "age_hours": age, "stale": False,
        }
    if not stale:
        return {
            "sufficient": True, "reason": "fresh",
            "age_hours": age, "stale": False,
        }
    if asks_about_current_state(message):
        return {
            "sufficient": False, "reason": "stale_current_state",
            "age_hours": age, "stale": True,
        }
    return {
        "sufficient": True, "reason": "stale_but_historical",
        "age_hours": age, "stale": True,
    }


def staleness_note(record: dict | None, now: datetime | None = None) -> str | None:
    """Plain-language age disclosure for a stale stored report."""
    age = report_age_hours(record, now=now)
    if age is None or age <= FRESHNESS_HOURS:
        return None
    generated = report_generated_at(record)
    when = (
        generated.strftime("%Y-%m-%d %H:%M UTC")
        if generated is not None else "an unknown time"
    )
    days = age / 24.0
    age_text = (
        f"{days:.1f} days" if days >= 2 else f"{age:.0f} hours"
    )
    return (
        f"Note: this report was generated {when} ({age_text} ago); "
        "it describes the investigation window, not current state. "
        "Ask for a fresh investigation if you need what is true now."
    )
