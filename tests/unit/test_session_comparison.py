"""Multi-investigation session model (Phase E Tier 1, 1.1).

Covers: the additive ``comparison`` object on ``new_session``,
explicit-only slot filling via ``set_comparison_slots``, the
primary slot staying untouched by comparison (D7 invariant), and
old sessions without a ``comparison`` key reading as empty slots.
"""

from __future__ import annotations

from backend.store import (
    comparison_slots,
    new_session,
    set_comparison_slots,
)


def test_new_session_carries_empty_comparison_slots():
    session = new_session()
    assert session["comparison"] == {
        "slot_a": None,
        "slot_b": None,
        "created_at": session["comparison"]["created_at"],
        "basis": "stored-reports",
    }
    # Primary slot behaviour unchanged.
    assert session["current_mint"] is None
    assert session["current_investigation_id"] is None
    assert session["messages"] == []


def test_set_comparison_slots_is_explicit_and_additive():
    session = new_session()
    session["current_mint"] = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
    session["current_investigation_id"] = "primary123"
    set_comparison_slots(session, "aaa111", "bbb222")
    slots = comparison_slots(session)
    assert slots["slot_a"] == "aaa111"
    assert slots["slot_b"] == "bbb222"
    assert slots["basis"] == "stored-reports"
    # The primary slot is never rebound by setting comparison slots
    # (D7 invariant: primary slot is the transcript-attribution
    # and LLM-context key).
    assert session["current_mint"] == (
        "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
    )
    assert session["current_investigation_id"] == "primary123"


def test_slots_hold_investigation_ids_not_mints():
    session = new_session()
    set_comparison_slots(session, "inv-a", "inv-b")
    slots = comparison_slots(session)
    assert slots["slot_a"] == "inv-a"
    assert slots["slot_b"] == "inv-b"


def test_old_session_without_comparison_key_reads_empty():
    session = {
        "session_id": "old",
        "current_mint": "mint",
        "current_investigation_id": "inv",
        "messages": [],
    }
    slots = comparison_slots(session)
    assert slots == {
        "slot_a": None,
        "slot_b": None,
        "basis": "stored-reports",
    }


def test_clearing_slots_is_explicit_too():
    session = new_session()
    set_comparison_slots(session, "aaa111", "bbb222")
    set_comparison_slots(session, None, None)
    assert comparison_slots(session)["slot_a"] is None
    assert comparison_slots(session)["slot_b"] is None
