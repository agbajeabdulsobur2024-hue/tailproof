"""R5: the monitor-events API view carries a plain-language description.

The view derives it at serve time from the same ``describe_event``
the alert pipeline uses, so the web event list and the Telegram
alert can never disagree about what changed. No store, no network.
"""

from __future__ import annotations

from backend.monitoring import describe_event
from backend.public_api import _event_view

POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


def _event(**overrides):
    event = {
        "event_id": "ev-1",
        "subscription_id": "sub-1",
        "mint": "So11111111111111111111111111111111111111112",
        "event_type": "liquidity_change",
        "scope": POOL,
        "rule": "liquidity_change_pct >= 50",
        "baseline_value": "500",
        "current_value": "200",
        "delta": "-300",
        "delta_pct": -60.0,
        "units": "USD",
        "detected_at": "2026-12-05T01:00:00Z",
        "status": "notified",
        "follow_up_task_id": "task-1",
        "investigation_id": "inv-1",
        "notification_id": "notif-1",
    }
    event.update(overrides)
    return event


def test_event_view_carries_plain_language_description():
    view = _event_view(_event())
    assert view["description"] == describe_event(_event())
    assert "Boundary liquidity" in view["description"]
    assert "60.00%" in view["description"]
    # The raw values stay beside it as verifiable detail.
    assert view["baseline_value"] == "500"
    assert view["current_value"] == "200"
    assert view["delta_pct"] == -60.0


def test_event_view_description_for_new_pool():
    view = _event_view(
        _event(event_type="new_pool", scope=POOL, delta=None, delta_pct=None)
    )
    assert view["description"] == f"New associated pool appeared: {POOL}."
