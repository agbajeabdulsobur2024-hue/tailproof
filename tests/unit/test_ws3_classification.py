"""WS3 — report-level evidence classification (founder decision 5).

Acceptance C18–C25 (spec §17). Deterministic fixtures only; zero
live calls. The classifier consumes the WS2 evaluator's
``to_dict()`` output and the engine's structured report JSON; it
never changes the evaluator and never silently changes an engine
finding's label.
"""

from __future__ import annotations

import pytest

from backend.agent_classification import (
    CLASSIFICATIONS,
    classify_claim,
    classify_report,
)

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"


def _finding(label="VERIFIED", subject="token identity (mint)",
             refs=None, **extra):
    finding = {
        "label": label,
        "subject": subject,
        "text": "the mint address is the token's identity.",
        "evidence_refs": list(refs if refs is not None else ["ev.json"]),
        "limitation": "name/symbol matching is not identity proof.",
    }
    finding.update(extra)
    return finding


def _report(findings=None, **overrides):
    report = {
        "mint": MINT,
        "generated_at_utc": "2026-12-05T00:00:00Z",
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "verdict_reason": "Every measurement classified EXACT.",
        "attribution": {
            "market_data": "Powered by CoinGecko (https://www.coingecko.com)",
            "on_chain_evidence": "Independent Solana RPC observations",
        },
        "identity": {
            "name": "JOB", "symbol": "JOB", "decimals": 6,
            "confidence": "MEDIUM",
            "pools": [{"address": POOL}],
            "pools_complete": True,
        },
        "market": [{
            "pool": POOL,
            "from_iso": "2026-10-27T00:00",
            "to_iso": "2026-10-28T00:00",
            "trade_count": 42,
            "volume_usd": "1000",
            "volume_complete": True,
            "pages_fetched": 1,
            "current_price_usd": "1.5",
            "current_fdv_usd": "1500000",
        }],
        "liquidity_observations": [{
            "pool": POOL,
            "boundary_liquidity_usd": "131859.82",
            "side_gap_pct": "0.5",
            "horizon_iso": "2026-10-28T00:00:00Z",
            "boundary_tx_hash": TX,
            "classification": "EXACT",
            "classification_version": "v2026-12-03.3",
            "evidence_refs": [f"boundary tx {TX}", f"pool {POOL}"],
        }],
        "findings": findings if findings is not None else [
            _finding(refs=["evidence cg.json sha256 abc"]),
            _finding(label="UNKNOWN",
                     subject="whether this mint is the original token or a copycat",
                     refs=[]),
        ],
        "errors": [],
        "evidence_entries": [],
    }
    report.update(overrides)
    return report


def _evaluation(decision="complete", **overrides):
    evaluation = {
        "decision": decision,
        "reason": "All checkable success criteria are satisfied.",
        "criteria": {},
        "gaps": [],
        "conflicts": [],
        "unknowns": [],
        "next_tool": None,
        "next_arguments": None,
    }
    evaluation.update(overrides)
    return evaluation


# -- C18: every material claim has evidence refs or an explicit inference --

def test_engine_finding_labels_are_preserved_not_changed():
    report = _report()
    classified = classify_report(report, _evaluation())
    labels = [c["classification"] for c in classified["claims"]]
    assert labels == ["VERIFIED", "UNKNOWN"]
    assert classified["claims"][0]["subject"] == "token identity (mint)"
    assert classified["claims"][0]["evidence_refs"] == [
        "evidence cg.json sha256 abc"
    ]
    # The verdict is the engine's, unchanged.
    assert classified["verdict"] == report["verdict"]
    assert classified["verdict_source"].startswith("deterministic engine")


def test_verified_finding_without_refs_keeps_label_and_flags_c18():
    report = _report(findings=[_finding(refs=[])])
    classified = classify_report(report, _evaluation())
    assert classified["claims"][0]["classification"] == "VERIFIED"
    assert classified["claims"][0]["evidence_status"] == "missing"
    assert any(
        v["rule"] == "C18" and "no evidence reference" in v["detail"]
        for v in classified["violations"]
    )


def test_unknown_finding_needs_explanation_not_refs():
    report = _report(findings=[
        _finding(label="UNKNOWN", subject="originality", refs=[]),
    ])
    classified = classify_report(report, _evaluation())
    assert classified["claims"][0]["classification"] == "UNKNOWN"
    assert classified["claims"][0]["evidence_status"] == "not_applicable"
    assert classified["violations"] == []


def test_unknown_classification_label_is_rejected_to_unknown():
    claim, violations = classify_claim(
        _finding(label="MAYBE", refs=["ev.json"]),
        index=0, generated_at="2026-12-05T00:00:00Z",
    )
    assert claim["classification"] == "UNKNOWN"
    assert any(v["rule"] == "C18" for v in violations)


# -- INFERRED: stated basis required; never invented to fill the category --

def test_no_current_finding_qualifies_as_inferred():
    classified = classify_report(_report(), _evaluation())
    assert classified["inferred_claims"] == []
    assert "No finding in this report qualifies as INFERRED" in (
        classified["inferred_note"]
    )
    assert "Nothing was invented" in classified["inferred_note"]


def test_inferred_with_basis_is_emitted_with_basis_stated():
    report = _report(findings=[
        _finding(
            label="INFERRED",
            subject="pool migration",
            refs=["evidence walk.json sha256 def"],
            inference_basis=(
                "Two pools share the base mint and the earlier pool's "
                "curve reserve is $0; the later pool was created after "
                "the earlier pool's last trade."
            ),
        ),
    ])
    classified = classify_report(report, _evaluation())
    assert len(classified["inferred_claims"]) == 1
    claim = classified["inferred_claims"][0]
    assert claim["classification"] == "INFERRED"
    assert "curve reserve is $0" in (claim["inference_basis"] or "")
    assert classified["violations"] == []


def test_inferred_without_basis_is_emitted_as_unknown():
    report = _report(findings=[
        _finding(label="INFERRED", subject="pool migration", refs=[]),
    ])
    classified = classify_report(report, _evaluation())
    claim = classified["claims"][0]
    assert claim["classification"] == "UNKNOWN"
    assert claim["inference_basis"] is None
    assert any(
        v["rule"] == "C18" and "no stated inference basis" in v["detail"]
        for v in classified["violations"]
    )
    assert classified["inferred_claims"] == []


# -- C19/C20: numerical values — source, unit, observation time, method --

def test_numeric_values_carry_source_unit_time_and_methodology():
    classified = classify_report(_report(), _evaluation())
    by_subject = {v["subject"]: v for v in classified["numeric_values"]}
    liquidity = by_subject[f"boundary liquidity for {POOL}"]
    assert liquidity["value"] == "131859.82"
    assert liquidity["unit"] == "USD"
    assert "Route C" in liquidity["source"]
    assert liquidity["observed_at"] == "2026-10-28T00:00:00Z"
    assert "v2026-12-03.3" in liquidity["methodology"]
    assert liquidity["classification"] == "VERIFIED"
    volume = by_subject[f"market volume for {POOL}"]
    assert volume["value"] == "1000"
    assert volume["unit"] == "USD"
    assert volume["source"] == "CoinGecko trades/range"
    assert "2026-10-27T00:00 → 2026-10-28T00:00" in volume["observed_at"]
    assert volume["classification"] == "OBSERVED"
    trades = by_subject[f"trade count for {POOL}"]
    assert trades["value"] == "42" and trades["unit"] == "trades"
    price = by_subject[f"current price for {POOL}"]
    assert price["value"] == "1.5"
    assert "never used as history" in price["freshness"]


def test_missing_numerical_value_is_unknown_never_zero():
    report = _report()
    report["market"][0]["trade_count"] = None
    report["market"][0]["volume_usd"] = None
    report["liquidity_observations"][0]["boundary_liquidity_usd"] = None
    classified = classify_report(report, _evaluation())
    assert not any(
        v["subject"].startswith("market volume")
        for v in classified["numeric_values"]
    )
    assert any(
        "market volume" in u and "UNKNOWN" in u
        for u in classified["unknowns"]
    )
    assert any(
        "boundary liquidity" in u and "UNKNOWN" in u
        for u in classified["unknowns"]
    )


# -- C21: stale/cached data is labelled --

def test_partial_volume_is_labelled_a_lower_bound_not_a_total():
    report = _report()
    report["market"][0]["volume_complete"] = False
    report["market"][0]["pages_fetched"] = 10
    classified = classify_report(report, _evaluation())
    volume = next(
        v for v in classified["numeric_values"]
        if v["subject"] == f"market volume for {POOL}"
    )
    assert "PARTIAL lower bound" in volume["freshness"]
    assert "true window total is unknown" in volume["freshness"]
    coverage = {
        c["area"]: c for c in classified["coverage"]
    }
    assert coverage["market_context"]["status"] == "partial"


def test_current_figures_are_labelled_current_not_history():
    classified = classify_report(_report(), _evaluation())
    fdv = next(
        v for v in classified["numeric_values"]
        if v["subject"] == f"current FDV for {POOL}"
    )
    assert "CURRENT pool state at check time" in fdv["freshness"]
    assert fdv["observed_at"] == "2026-12-05T00:00:00Z"


# -- C22: conflicting sources are surfaced, not silently reconciled --

def test_evaluator_conflicts_surface_as_unknown_claims():
    evaluation = _evaluation(conflicts=[{
        "kind": "pool_set_mismatch",
        "detail": "Pools listed in the market overview differ from "
                  "pools with liquidity observations.",
        "market_pools": [POOL],
        "liquidity_pools": [],
    }])
    classified = classify_report(_report(), evaluation)
    assert classified["conflicts"] == evaluation["conflicts"]
    conflict_claims = [
        c for c in classified["claims"]
        if c["subject"] == "conflicting observations"
    ]
    assert len(conflict_claims) == 1
    assert conflict_claims[0]["classification"] == "UNKNOWN"
    assert "neither source is treated as authoritative" in (
        conflict_claims[0]["text"]
    )


# -- C23: Understand and Verify show identical conclusions and confidence --

def test_understand_and_verify_render_identically_from_classification():
    """Regression guard: both presentations are pure renderings of
    the same classified claims — same verdict, same labels in the
    same order, same evidence refs. The classifier is
    presentation-independent (classify twice → identical)."""
    classified = classify_report(_report(), _evaluation())
    again = classify_report(_report(), _evaluation())
    assert classified == again

    def understand_view(result):
        return {
            "verdict": result["verdict"],
            "claims": [
                (c["subject"], c["classification"], c["text"])
                for c in result["claims"]
            ],
        }

    def verify_view(result):
        return {
            "verdict": result["verdict"],
            "claims": [
                (c["subject"], c["classification"], c["text"])
                for c in result["claims"]
            ],
            "evidence": [
                (c["subject"], c["evidence_refs"], c.get("limitation"))
                for c in result["claims"]
            ],
            "methodology": [
                v["methodology"] for v in result["numeric_values"]
            ],
        }

    understand = understand_view(classified)
    verify = verify_view(classified)
    assert understand["verdict"] == verify["verdict"]
    assert understand["claims"] == [
        (subject, label, text)
        for (subject, label, text) in verify["claims"]
    ]
    # Verify adds technical detail; it must not alter confidence.
    assert [label for _, label, _ in understand["claims"]] == [
        label for _, label, _ in verify["claims"]
    ]


# -- C24: missing evidence is never described as evidence of absence --

def test_gaps_become_unknowns_not_absence_claims():
    evaluation = _evaluation(decision="partial", gaps=[{
        "criterion": "solana_evidence",
        "what": "Collect relevant independent Solana evidence",
        "why": "liquidity observations could not be read",
    }])
    classified = classify_report(_report(), evaluation)
    assert any(
        "not evidence that it does not exist" in u
        for u in classified["unknowns"]
    )
    assert not any(
        "no pools exist" in (c["text"] + c["subject"]).lower()
        for c in classified["claims"]
    )


def test_no_report_still_classifies_gaps_without_inventing_claims():
    classified = classify_report(None, _evaluation(
        decision="failed",
        reason="No success criterion was satisfied.",
        gaps=[{"criterion": "resolve_identity",
               "what": "Resolve token identity",
               "why": "market overview could not be read"}],
    ))
    assert classified["claims"] == []
    assert classified["completion"]["status"] == "failed"
    assert classified["verdict"] is None
    assert any(
        "Resolve token identity" in u for u in classified["unknowns"]
    )
    assert all(
        area["status"] in ("unavailable", "not_collected")
        for area in classified["coverage"]
    )


# -- C25: CoinGecko attribution present in relevant outputs --

def test_attribution_present_when_coingecko_data_present():
    classified = classify_report(_report(), _evaluation())
    assert classified["attribution"]["status"] == "present"
    assert classified["violations"] == []


def test_missing_attribution_with_coingecko_data_flags_c25():
    report = _report()
    report["attribution"] = {"market_data": "something else"}
    classified = classify_report(report, _evaluation())
    assert classified["attribution"]["status"] == "absent"
    assert any(v["rule"] == "C25" for v in classified["violations"])


def test_attribution_not_applicable_without_coingecko_data():
    report = _report(market=[], identity={
        "name": None, "symbol": None, "pools": [],
        "pools_complete": True, "confidence": "UNRESOLVED",
    }, attribution={"market_data": "CoinGecko data unavailable"})
    classified = classify_report(report, _evaluation())
    assert classified["attribution"]["status"] == "not_applicable"
    assert not any(v["rule"] == "C25" for v in classified["violations"])


# -- §7.5 items 8/11/12: coverage matrix, action trace, completion status --

def test_coverage_matrix_covers_all_five_areas():
    classified = classify_report(_report(), _evaluation())
    areas = {c["area"]: c for c in classified["coverage"]}
    assert set(areas) == {
        "token_identity", "pool_discovery", "market_context",
        "liquidity_measurement", "on_chain_evidence",
    }
    assert areas["token_identity"]["status"] == "available"
    assert areas["pool_discovery"]["status"] == "available"
    assert areas["liquidity_measurement"]["status"] == "available"
    assert areas["on_chain_evidence"]["status"] == "available"
    assert all(c["source"] for c in classified["coverage"])
    assert all(c["observed_at"] for c in classified["coverage"])


def test_pool_discovery_failure_marks_coverage_unavailable():
    report = _report(identity={
        "name": None, "symbol": None, "pools": [],
        "pools_complete": False, "confidence": "UNRESOLVED",
        "pools_error": "Pool discovery failed",
    }, market=[], liquidity_observations=[])
    classified = classify_report(report, _evaluation())
    areas = {c["area"]: c for c in classified["coverage"]}
    assert areas["pool_discovery"]["status"] == "unavailable"
    assert areas["token_identity"]["status"] == "unavailable"
    assert areas["market_context"]["status"] == "not_collected"


def test_action_trace_normalises_ws1_records_and_envelopes():
    trace = classify_report(_report(), _evaluation(), action_trace=[
        {
            "action_id": "a1#r1", "kind": "tool_call",
            "status": "completed",
            "payload": {"tool": "investigate_token"},
            "created_at": "2026-12-05T00:00:01Z",
        },
        {
            "action_id": "a2#r2", "tool_name": "await_investigation",
            "status": "succeeded",
            "completed_at": "2026-12-05T00:00:03Z",
        },
    ])["action_trace"]
    assert trace == [
        {"action_id": "a1#r1", "tool": "investigate_token",
         "kind": "tool_call", "status": "completed",
         "created_at": "2026-12-05T00:00:01Z"},
        {"action_id": "a2#r2", "tool": "await_investigation",
         "kind": "tool_call", "status": "succeeded",
         "created_at": "2026-12-05T00:00:03Z"},
    ]


def test_completion_status_follows_the_evaluator_decision():
    assert classify_report(
        _report(), _evaluation(decision="complete")
    )["completion"]["status"] == "complete"
    partial = classify_report(
        _report(), _evaluation(decision="partial",
                               reason="1 of 4 criteria unsatisfied.")
    )["completion"]
    assert partial["status"] == "partial"
    assert "1 of 4" in partial["reason"]
    assert classify_report(_report(), None)["completion"]["status"] == "unknown"


def test_classification_vocabulary_is_exactly_the_four_decision_5_labels():
    assert CLASSIFICATIONS == ("VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN")
