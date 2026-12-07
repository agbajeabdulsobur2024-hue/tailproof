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

    A guided question (beginner readability, slice 1, D1) is
    never a current-state question: the four guided questions
    are, by construction, questions about what the STORED report
    established — Q2 asks what the report left unknown, and the
    word "still" in it is about the report's unknowns, not about
    what is true now. Answering one from the stored report is
    the correct behaviour at any age, so it must not trigger a
    fresh investigation. The matcher is imported locally (the
    same pattern as classify_question below) to avoid a
    top-level import cycle.
    """
    text = (message or "").lower()
    try:
        from backend.assistant import _match_guided_question

        if _match_guided_question(message) is not None:
            return False
    except Exception:  # noqa: BLE001 - matcher failure is not stale
        pass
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

# -- D-V-2: the plan-gap branch of the sufficiency check --------------
#
# The G2 spec (IMPLEMENTATION_PLAN §5) defines sufficiency as also
# failing when "the plan has a gap a new investigation would close
# (no-investigation, report-pending, comparison-single with a
# second mint named)". The original assess_follow_up takes no plan,
# so that branch was never a distinct check — the second-mint case
# passed only via the pre-existing §2 new-mint routing, and a
# follow-up whose plan carried one of these gaps was answered from
# the stored report as an unknown instead of routed to a task.
#
# assess_plan_gaps is that distinct check. It consults ONLY the
# deterministic plan's gaps (gap topics + the mint of the plan's
# investigate_token step, if any) and answers whether a new
# investigation would close one of them. It creates nothing and
# routes nothing — the caller (route_assistant_turn §3/§4) decides
# what to do with an insufficient verdict. Returns None when no
# gap is closable by a new investigation, else the same shape as
# assess_follow_up: {"sufficient": False, "reason": ...,
# "gap": <topic>, "mint": <mint to investigate>}.
#
# Closability, gap by gap:
# - "comparison-single" + a second mint named: closable. The
#   comparison needs a second completed investigation; a task for
#   the second mint closes it.
# - "no-investigation" + a mint available: closable. There is no
#   stored report to answer from; a task for the mint closes it.
# - "report-pending": closable ONLY when the plan carries an
#   investigate_token step for a mint — i.e. nothing is in flight
#   and the report comes into being only by starting one. When
#   the plan has the gap with NO investigate step, the
#   investigation is already running and its report is pending:
#   a second investigation would duplicate work, so the gap is
#   NOT closable by a new task and the turn falls through to the
#   legacy path (which answers from the running investigation's
#   progress / the gap as an unknown).
# Any other gap (copycat, volume-signal, recent-change,
# investigation-failed, other-mint, ...) is not closable by a new
# investigation and never fires here.


def assess_plan_gaps(
    gap_topics, *, second_mint: str | None = None,
    mint: str | None = None,
    investigate_mint: str | None = None,
) -> dict | None:
    """Distinct plan-gap sufficiency check (D-V-2).

    ``gap_topics`` is the plan's gap topics in order
    (``[g.topic for g in plan.gaps]``); ``second_mint`` is a
    second token's mint named this turn (comparison); ``mint``
    is the token in context; ``investigate_mint`` is the mint
    of the plan's ``investigate_token`` step, when the plan
    carries one. Returns None when no gap is closable by a new
    investigation, else the insufficient verdict for the first
    closable gap (comparison-single first — it names the token
    to investigate most precisely).
    """
    topics = list(gap_topics or [])
    if "comparison-single" in topics and second_mint:
        return {
            "sufficient": False,
            "reason": "plan_gap_comparison_single",
            "gap": "comparison-single",
            "mint": second_mint,
        }
    if "no-investigation" in topics and (mint or investigate_mint):
        return {
            "sufficient": False,
            "reason": "plan_gap_no_investigation",
            "gap": "no-investigation",
            "mint": investigate_mint or mint,
        }
    if "report-pending" in topics and investigate_mint:
        return {
            "sufficient": False,
            "reason": "plan_gap_report_pending",
            "gap": "report-pending",
            "mint": investigate_mint,
        }
    return None
