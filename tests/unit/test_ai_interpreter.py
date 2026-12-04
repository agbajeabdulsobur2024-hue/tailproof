"""Evidence interpreter tests (no LLM, no live calls).

Claims come only from tool results: every figure in a claim is
a figure the result carried, every missing value is UNKNOWN
(never zero), and an errored tool yields an unknown. Distinctive
numbers are used so a test fails if any figure is invented or
carried over from another result. Covers the Defect 1 fix: the
market-overview interpretation enumerates EVERY discovered pool.
"""

from __future__ import annotations

from tailproof.ai.interpreter import (
    interpret_tool_results,
    pool_inventory_lines,
)
from tailproof.ai.planner import InvestigationPlan, PlanGap, PlanStep

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"


def _plan(**overrides):
    base = dict(
        category="general",
        categories=["general"],
        steps=[],
        gaps=[],
        answerable=True,
        summary="",
    )
    base.update(overrides)
    return InvestigationPlan(**base)


def _market_result(pools=None, market=None):
    return {
        "mint": MINT,
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "verdict_reason": "Every measurement classified EXACT.",
        "identity": {
            "name": "JOB",
            "symbol": "JOB",
            "confidence": "MEDIUM",
            "pools": pools
            if pools is not None
            else [
                {
                    "address": POOL,
                    "name": "JOB / SOL",
                    "measurable_candidate": True,
                    "not_measured_reason": None,
                }
            ],
        },
        "market": market
        if market is not None
        else [
            {
                "pool": POOL,
                "trade_count": 424242,
                "volume_usd": "424242.42",
                "volume_complete": False,
            }
        ],
    }


def _tool(tool, result, arguments=None):
    return {
        "tool": tool,
        "arguments": arguments or {},
        "result": result,
    }


def test_market_overview_quotes_only_the_result_figures():
    plan = _plan(
        steps=[
            PlanStep(
                tool="get_market_overview",
                arguments={},
                purpose="read",
            )
        ]
    )
    out = interpret_tool_results(
        plan, [_tool("get_market_overview", _market_result())]
    )
    assert "424242.42" in out.text
    assert "424242 trades" in out.text
    assert "53796.66" not in out.text  # the real JOB figure: never here
    assert "131859.82" not in out.text
    assert any(
        c.classification == "VERIFIED" and f"mint {MINT}" in c.text
        for c in out.claims
    )
    assert any(
        c.classification == "VERIFIED"
        and f"mint {MINT}" in c.evidence_refs
        for c in out.claims
    )


def test_market_overview_enumerates_every_pool():
    """Defect 1 (Groq evaluation, 4 Dec 2026): 16 identified-only
    pools, 4 listed. The interpretation lists all 17."""
    pools = [
        {
            "address": POOL,
            "name": "JOB / SOL",
            "measurable_candidate": True,
            "not_measured_reason": None,
        }
    ]
    for i in range(16):
        pools.append(
            {
                "address": f"pool{i:02d}" + "B" * 38,
                "name": f"JOB / SOL (dex-{i})",
                "measurable_candidate": False,
                "not_measured_reason": "not selected as measurement candidate",
            }
        )
    plan = _plan(
        steps=[
            PlanStep(
                tool="get_market_overview",
                arguments={},
                purpose="read",
            )
        ]
    )
    out = interpret_tool_results(
        plan, [_tool("get_market_overview", _market_result(pools=pools))]
    )
    for pool in pools:
        assert pool["address"] in out.text
    pool_claims = [c for c in out.claims if c.text.startswith("Pool ")]
    assert len(pool_claims) == 17
    identified = [c for c in pool_claims if "identified only" in c.text]
    assert len(identified) == 16
    measurable = [c for c in pool_claims if "measurable candidate" in c.text]
    assert len(measurable) == 1
    # Every pool address is an evidence ref somewhere in the claims.
    for pool in pools:
        assert any(
            f"pool {pool['address']}" in c.evidence_refs
            for c in out.claims
        )


def test_pool_inventory_lines_use_the_record_reason():
    lines = pool_inventory_lines(
        {
            "pools": [
                {
                    "address": POOL,
                    "name": "JOB / SOL",
                    "measurable_candidate": True,
                },
                {
                    "address": "pool00" + "B" * 38,
                    "name": "JOB / SOL",
                    "measurable_candidate": False,
                    "not_measured_reason": "outside Route C scope",
                },
                {
                    "address": "pool01" + "B" * 38,
                    "name": "JOB / SOL",
                    "measurable_candidate": False,
                    "not_measured_reason": None,
                },
            ]
        }
    )
    assert len(lines) == 3
    assert "measurable candidate" in lines[0]
    assert "outside Route C scope" in lines[1]
    assert "no reason recorded" in lines[2]


def test_liquidity_observation_quotes_boundary_and_classification():
    plan = _plan(
        steps=[
            PlanStep(
                tool="get_liquidity_observations",
                arguments={},
                purpose="read",
            )
        ]
    )
    out = interpret_tool_results(
        plan,
        [
            _tool(
                "get_liquidity_observations",
                {
                    "liquidity_observations": [
                        {
                            "pool": POOL,
                            "boundary_liquidity_usd": "777777.77",
                            "classification": "EXACT",
                            "classification_version": "2026-12-03.3",
                            "boundary_tx_hash": "TxHash999",
                        }
                    ]
                },
            )
        ],
    )
    assert "777777.77" in out.text
    assert "EXACT" in out.text
    assert "131859.82" not in out.text
    assert any(f"pool {POOL}" in c.evidence_refs for c in out.claims)
    assert any("boundary tx TxHash999" in c.evidence_refs for c in out.claims)


def test_errored_tool_yields_unknown_not_a_finding():
    plan = _plan(
        steps=[
            PlanStep(
                tool="get_market_overview",
                arguments={},
                purpose="read",
            )
        ]
    )
    out = interpret_tool_results(
        plan,
        [_tool("get_market_overview", {"error": "unknown investigation: x"})],
    )
    assert out.claims == []
    assert any(u.topic == "tool-error" for u in out.unknowns)
    assert "424242" not in out.text


def test_missing_market_data_is_unknown_never_zero():
    plan = _plan(
        steps=[
            PlanStep(
                tool="get_market_overview",
                arguments={},
                purpose="read",
            )
        ]
    )
    result = _market_result(
        market=[{"pool": POOL, "trade_count": None, "volume_usd": None}]
    )
    out = interpret_tool_results(plan, [_tool("get_market_overview", result)])
    unknown_claims = [
        c for c in out.claims if c.classification == "UNKNOWN"
    ]
    assert len(unknown_claims) == 1
    assert "UNKNOWN" in unknown_claims[0].text
    assert "never zero" in unknown_claims[0].text
    assert "$0" not in out.text
    assert "0 trades" not in out.text


def test_evidence_match_lists_files_and_onchain_refs_in_text():
    plan = _plan(
        steps=[
            PlanStep(
                tool="get_evidence",
                arguments={"ref": ""},
                purpose="read",
            )
        ]
    )
    out = interpret_tool_results(
        plan,
        [
            _tool(
                "get_evidence",
                {
                    "found": True,
                    "matches": [
                        {
                            "filename": "20261203T090000Z_check-9Pq7aLAb.md",
                            "sha256": "a" * 64,
                        },
                        "boundary tx TxHash999",
                    ],
                },
                arguments={"ref": ""},
            )
        ],
    )
    assert "20261203T090000Z_check-9Pq7aLAb.md" in out.text
    assert "On-chain references:" in out.text
    assert "boundary tx TxHash999" in out.text


def test_evidence_no_match_is_unknown():
    plan = _plan(
        steps=[
            PlanStep(
                tool="get_evidence",
                arguments={"ref": "nope"},
                purpose="read",
            )
        ]
    )
    out = interpret_tool_results(
        plan,
        [_tool("get_evidence", {"found": False}, arguments={"ref": "nope"})],
    )
    assert len(out.claims) == 1
    assert out.claims[0].classification == "UNKNOWN"
    assert "not in this investigation's record" in out.claims[0].text


def test_plan_gaps_become_unknowns_in_plan_order():
    plan = _plan(
        gaps=[
            PlanGap(
                topic="coordination",
                what="Whether trading was coordinated.",
                why="No detection exists.",
                closes_gap="Trader-level clustering.",
            ),
            PlanGap(
                topic="volume-signal",
                what="Whether the volume is unusual.",
                why="No validated signal exists.",
                closes_gap="A validated signal.",
            ),
        ]
    )
    out = interpret_tool_results(plan, [])
    assert [u.topic for u in out.unknowns] == [
        "coordination",
        "volume-signal",
    ]
    assert "What is still unknown:" in out.text
    assert "[UNKNOWN] Whether trading was coordinated." in out.text


def test_compare_rows_quoted_without_verdict():
    plan = _plan(
        steps=[
            PlanStep(tool="compare_tokens", arguments={}, purpose="compare")
        ]
    )
    out = interpret_tool_results(
        plan,
        [
            _tool(
                "compare_tokens",
                {
                    "rows": [
                        {
                            "field": "boundary_liquidity_usd",
                            "a": "777777.77",
                            "b": "111111.11",
                        }
                    ],
                    "difference_summary": "A differs from B.",
                    "comparability_warnings": ["B is stale."],
                },
            )
        ],
    )
    assert "777777.77" in out.text
    assert "111111.11" in out.text
    assert "winner" not in out.text.lower()
    assert "safer" not in out.text.lower()
    assert any(
        "Comparability warning" in c.text for c in out.claims
    )
