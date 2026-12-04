"""Investigation planner tests (no LLM, no live calls).

The planner is deterministic: same question + context always
yields the same steps and gaps. Covers: read-tool selection per
category, registry-driven missing-tool gaps, comparison planning
with/without slots and with/without compare_tokens, the
investigate_token gate (execute_investigations False in the
deterministic path), and the other-mint verb rule.
"""

from __future__ import annotations

from tailproof.ai.planner import PlanContext, build_plan

INV = "a" * 32
INV_B = "b" * 32
MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
OTHER_MINT = "So11111111111111111111111111111111111111112"

_CATEGORY_TOOLS = {
    "liquidity": ("investigate_token", "get_liquidity_observations"),
    "volume-market": ("investigate_token", "get_market_overview"),
    "identity": ("investigate_token", "get_market_overview"),
    "evidence": ("investigate_token", "get_evidence"),
    "new-mint": ("investigate_token",),
    "general": (
        "investigate_token",
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
    ),
    "coordination": ("investigate_token", "get_market_overview"),
    "recent-change": (
        "investigate_token",
        "get_market_overview",
        "get_liquidity_observations",
    ),
    "comparison": (
        "investigate_token",
        "get_market_overview",
        "get_liquidity_observations",
    ),
}

_ALL_TOOLS = frozenset(
    {
        "investigate_token",
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "compare_tokens",
    }
)


def _ctx(**overrides):
    base = dict(
        message="What is the liquidity?",
        primary="liquidity",
        tied=["liquidity"],
        has_investigation=True,
        investigation_id=INV,
        investigation_status="completed",
        current_mint=MINT,
        category_tools=_CATEGORY_TOOLS,
        available_tools=_ALL_TOOLS,
    )
    base.update(overrides)
    return PlanContext(**base)


def _tools(plan):
    return [step.tool for step in plan.steps]


def _gap_topics(plan):
    return [gap.topic for gap in plan.gaps]


def test_liquidity_question_plans_liquidity_tool_only():
    plan = build_plan(_ctx())
    assert _tools(plan) == ["get_liquidity_observations"]
    assert plan.gaps == []
    assert plan.answerable is True
    assert plan.steps[0].arguments == {"investigation_id": INV}


def test_volume_question_plans_market_tool_and_volume_signal_gap():
    plan = build_plan(
        _ctx(
            message="Is the volume suspicious?",
            primary="volume-market",
            tied=["volume-market"],
        )
    )
    assert _tools(plan) == ["get_market_overview"]
    assert _gap_topics(plan) == ["volume-signal"]


def test_general_question_reads_all_three_tools():
    plan = build_plan(
        _ctx(
            message="What did you find?",
            primary="general",
            tied=["general"],
        )
    )
    assert _tools(plan) == [
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
    ]


def test_tied_categories_dedupe_shared_tools():
    # volume-market + identity both map to get_market_overview:
    # planned once, not twice.
    plan = build_plan(
        _ctx(
            message="What is the volume for this token?",
            primary="volume-market",
            tied=["volume-market", "identity"],
        )
    )
    assert _tools(plan) == ["get_market_overview"]


def test_missing_tool_becomes_gap_not_step():
    plan = build_plan(
        _ctx(
            message="Show me the evidence.",
            primary="evidence",
            tied=["evidence"],
            available_tools=frozenset(
                {"investigate_token", "get_market_overview"}
            ),
        )
    )
    assert _tools(plan) == []
    assert _gap_topics(plan) == ["tool-unavailable"]
    assert plan.answerable is False


def test_running_investigation_plans_nothing_but_pending_gap():
    plan = build_plan(_ctx(investigation_status="running"))
    assert _tools(plan) == []
    assert _gap_topics(plan) == ["report-pending"]
    assert plan.answerable is False


def test_failed_investigation_plans_retry_when_allowed():
    plan = build_plan(_ctx(investigation_status="failed"))
    assert _tools(plan) == ["investigate_token"]
    assert plan.steps[0].arguments == {"mint": MINT}
    assert _gap_topics(plan) == ["investigation-failed"]


def test_failed_investigation_deterministic_path_cannot_retry():
    plan = build_plan(
        _ctx(investigation_status="failed", execute_investigations=False)
    )
    assert _tools(plan) == []
    assert _gap_topics(plan) == [
        "investigation-failed",
        "investigation-start",
    ]
    assert plan.answerable is False


def test_no_investigation_with_mint_plans_investigate_token():
    plan = build_plan(
        _ctx(
            message=f"Investigate this token: {MINT}",
            primary="new-mint",
            tied=["new-mint"],
            has_investigation=False,
            investigation_id=None,
            investigation_status=None,
        )
    )
    assert _tools(plan) == ["investigate_token"]
    assert _gap_topics(plan) == ["report-pending"]


def test_no_investigation_deterministic_path_never_starts_run():
    # The deterministic path reads stored reports only: no
    # investigate_token step, an investigation-start gap instead.
    plan = build_plan(
        _ctx(
            message=f"Investigate this token: {MINT}",
            primary="new-mint",
            tied=["new-mint"],
            has_investigation=False,
            investigation_id=None,
            investigation_status=None,
            execute_investigations=False,
        )
    )
    assert _tools(plan) == []
    assert _gap_topics(plan) == ["investigation-start"]
    assert plan.answerable is False


def test_no_investigation_no_mint_is_no_mint_gap():
    plan = build_plan(
        _ctx(
            message="Hello, what can you do?",
            primary="general",
            tied=["general"],
            has_investigation=False,
            investigation_id=None,
            investigation_status=None,
            current_mint=None,
        )
    )
    assert _tools(plan) == []
    assert _gap_topics(plan) == ["no-mint"]


def test_comparison_with_both_slots_and_tool_plans_compare():
    plan = build_plan(
        _ctx(
            message="Compare these two tokens.",
            primary="comparison",
            tied=["comparison"],
            comparison_slots=(INV, INV_B),
        )
    )
    assert _tools(plan) == ["compare_tokens"]
    assert plan.gaps == []
    assert plan.steps[0].arguments == {
        "investigation_a_id": INV,
        "investigation_b_id": INV_B,
    }


def test_comparison_without_tool_is_unavailable_gap_plus_general_read():
    plan = build_plan(
        _ctx(
            message="Compare these two tokens.",
            primary="comparison",
            tied=["comparison"],
            comparison_slots=(INV, INV_B),
            available_tools=frozenset(
                {
                    "investigate_token",
                    "get_market_overview",
                    "get_liquidity_observations",
                    "get_evidence",
                }
            ),
        )
    )
    assert "compare_tokens" not in _tools(plan)
    assert "comparison-unavailable" in _gap_topics(plan)
    # The one available report is still quoted (general read).
    assert "get_market_overview" in _tools(plan)


def test_comparison_single_investigation_is_gap_plus_general_read():
    plan = build_plan(
        _ctx(
            message="Compare these two tokens.",
            primary="comparison",
            tied=["comparison"],
            comparison_slots=(None, None),
        )
    )
    assert "compare_tokens" not in _tools(plan)
    assert "comparison-single" in _gap_topics(plan)
    assert "get_market_overview" in _tools(plan)


def test_other_mint_with_investigate_verb_starts_new_investigation():
    plan = build_plan(
        _ctx(
            message=f"Investigate {OTHER_MINT} too.",
            primary="new-mint",
            tied=["new-mint"],
            named_mints=(MINT, OTHER_MINT),
        )
    )
    assert _tools(plan) == ["investigate_token"]
    assert plan.steps[0].arguments == {"mint": OTHER_MINT}
    assert _gap_topics(plan) == ["report-pending"]


def test_other_mint_without_verb_answers_from_current_report():
    # A pool/tx address in the message is not a new token: the
    # current report is read and the other mint is a gap.
    plan = build_plan(
        _ctx(
            message=f"What about {OTHER_MINT}?",
            primary="general",
            tied=["general"],
            named_mints=(MINT, OTHER_MINT),
        )
    )
    assert "investigate_token" not in _tools(plan)
    assert "get_market_overview" in _tools(plan)
    assert _gap_topics(plan) == ["other-mint"]


def test_honesty_boundary_topic_is_gap_with_grounded_read():
    plan = build_plan(
        _ctx(
            message="Are there signs of coordinated trading?",
            primary="coordination",
            tied=["coordination"],
        )
    )
    assert _tools(plan) == ["get_market_overview"]
    assert _gap_topics(plan) == ["coordination"]


def test_copycat_question_adds_copycat_gap():
    plan = build_plan(
        _ctx(
            message="Is this the original token or a copycat?",
            primary="identity",
            tied=["identity"],
        )
    )
    assert _tools(plan) == ["get_market_overview"]
    assert _gap_topics(plan) == ["copycat"]
