"""Uncertainty catalog tests (no LLM, no live calls).

Every gap the investigator can report lives in the catalog with
user-facing wording: what is unknown, why, and what would close
it. Covers the honesty-boundary gaps (coordination, recent
change, copycat, comparison) and explain_unknowns' handling of
plan gaps (PlanGap objects and dicts) plus errored tools.
"""

from __future__ import annotations

import pytest

from tailproof.ai.planner import InvestigationPlan, PlanGap
from tailproof.ai.uncertainty import GAP_CATALOG, explain_unknowns, gap_for


def test_catalog_covers_every_planner_gap_topic():
    # Every topic the planner can emit must exist in the catalog
    # with non-empty user-facing wording; a missing topic is a
    # code error (gap_for raises KeyError), never a silent skip.
    for topic in (
        "coordination",
        "recent-change",
        "copycat",
        "comparison-single",
        "comparison-unavailable",
        "report-pending",
        "investigation-failed",
        "no-investigation",
        "no-mint",
        "investigation-start",
        "other-mint",
        "tool-unavailable",
        "volume-signal",
    ):
        unknown = gap_for(topic)
        assert unknown.topic == topic
        assert unknown.what
        assert unknown.why
        assert unknown.closes_gap


def test_gap_for_unknown_topic_raises():
    with pytest.raises(KeyError):
        gap_for("not-a-gap")


def test_coordination_gap_states_the_limit():
    unknown = gap_for("coordination")
    assert "coordinated-trading detection" in unknown.why.lower()
    assert "no trader or wallet field" in unknown.why.lower()
    assert "Volume alone is not evidence of coordination" in unknown.why
    assert "Trader-level clustering" in unknown.closes_gap


def test_recent_change_gap_states_single_window():
    unknown = gap_for("recent-change")
    assert "single window" in unknown.why.lower()
    assert "Multi-window" in unknown.closes_gap
    assert "Phase C" in unknown.closes_gap


def test_copycat_gap_caps_at_medium_without_verdict():
    unknown = gap_for("copycat")
    assert "MEDIUM" in unknown.why
    assert "attested creation/lineage link" in unknown.closes_gap
    assert "No copycat verdict is drawn" in unknown.closes_gap


def test_comparison_single_gap_needs_second_investigation():
    unknown = gap_for("comparison-single")
    assert "two completed investigations" in unknown.why
    assert "cannot be made from a single report" in unknown.why
    assert "second token" in unknown.closes_gap


def test_gap_for_override_replaces_only_the_given_field():
    unknown = gap_for(
        "other-mint",
        what="Findings about the token named (OTHER).",
    )
    assert unknown.what == "Findings about the token named (OTHER)."
    assert unknown.why == GAP_CATALOG["other-mint"]["why"]
    assert unknown.closes_gap == GAP_CATALOG["other-mint"]["closes_gap"]


def test_explain_unknowns_accepts_plangap_objects_and_dicts():
    # Regression: explain_unknowns read gaps as dicts (.get) while
    # the planner emits PlanGap objects — the deterministic path
    # 503d on every question with a gap until this was fixed.
    plan = InvestigationPlan(
        category="general",
        categories=["general"],
        gaps=[
            PlanGap(
                topic="coordination",
                what="Whether trading was coordinated.",
                why="No detection exists.",
                closes_gap="Trader-level clustering.",
            ),
            {
                "topic": "volume-signal",
                "what": "Whether the volume is unusual.",
                "why": "No validated signal exists.",
                "closes_gap": "A validated signal.",
            },
        ],
    )
    unknowns = explain_unknowns(plan, [])
    assert [u.topic for u in unknowns] == [
        "coordination",
        "volume-signal",
    ]


def test_explain_unknowns_adds_tool_error_unknown():
    plan = InvestigationPlan(
        category="liquidity",
        categories=["liquidity"],
        gaps=[],
    )
    unknowns = explain_unknowns(
        plan,
        [
            {
                "tool": "get_liquidity_observations",
                "arguments": {},
                "result": {"error": "unknown investigation: x"},
            }
        ],
    )
    assert len(unknowns) == 1
    assert unknowns[0].topic == "tool-error"
    assert "get_liquidity_observations" in unknowns[0].what
    assert "unknown investigation: x" in unknowns[0].why


def test_explain_unknowns_plan_gaps_come_before_tool_errors():
    plan = InvestigationPlan(
        category="coordination",
        categories=["coordination"],
        gaps=[
            PlanGap(
                topic="coordination",
                what="Whether trading was coordinated.",
                why="No detection exists.",
                closes_gap="Trader-level clustering.",
            )
        ],
    )
    unknowns = explain_unknowns(
        plan,
        [
            {
                "tool": "get_market_overview",
                "arguments": {},
                "result": {"error": "boom"},
            }
        ],
    )
    assert [u.topic for u in unknowns] == ["coordination", "tool-error"]
