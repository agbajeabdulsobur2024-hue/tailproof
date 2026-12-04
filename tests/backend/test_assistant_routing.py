"""Routing regression tests: bare "vs" must not route to comparison.

Workstream B (fallback-routing correction): the classifier used to
treat the bare word "vs" as comparison intent, and comparison won
every tie, so "Which pools were measured vs only identified, and
what was the 24h volume on the measured pool?" hit the
"Comparison needs two completed investigations" early-return and
never quoted the report. Comparison now requires a genuine
two-entity signal to win a tie; on a tie a substantive category
wins. No live calls: classify_question is deterministic.
"""

from __future__ import annotations

import pytest

from backend.assistant import classify_question
from test_api import JOB_MINT

# Wrapped SOL mint — a second, distinct valid mint address, used
# only as a two-entity signal in comparison tests. Never investigated.
WSOL_MINT = "So11111111111111111111111111111111111111112"

ORIGINAL_QUESTION = (
    "Which pools were measured vs only identified, and what was "
    "the 24h volume on the measured pool?"
)


# (1) The original measured-vs-identified question --------------------
def test_original_measured_vs_identified_question_not_comparison():
    """The exact question that misrouted: volume-market, not comparison."""
    for has_investigation in (True, False):
        primary, tied = classify_question(
            ORIGINAL_QUESTION, has_investigation=has_investigation
        )
        assert primary == "volume-market"
        assert "comparison" not in tied
        assert set(tied) == {"volume-market", "identity"}


# (2) Incidental uses of "vs" -----------------------------------------
@pytest.mark.parametrize(
    "question",
    [
        "What is the volume vs liquidity?",
        "Measured vs identified pools — what volume?",
        "Which pools were measured versus only identified?",
        "Is the volume high vs yesterday?",
        "What was the volume vs the liquidity at the boundary?",
    ],
)
def test_incidental_vs_does_not_establish_comparison(question):
    primary, tied = classify_question(question, has_investigation=True)
    assert primary != "comparison"
    assert "comparison" not in tied


# (3) Genuine two-entity comparison requests ---------------------------
@pytest.mark.parametrize(
    "question",
    [
        "Compare these two tokens.",
        "Compare the volume of these two tokens.",
        "Which is better, this token or the other one?",
        "What is the difference between this token and the other one?",
        # Two distinct mints named: the two-entity signal, even
        # though "vs" ties 1-1 with volume.
        f"What is the volume of {JOB_MINT} vs {WSOL_MINT}?",
        f"Compare {JOB_MINT} vs {WSOL_MINT} — which has higher volume?",
    ],
)
def test_genuine_two_entity_comparison_still_routes_to_comparison(question):
    primary, tied = classify_question(question, has_investigation=True)
    assert primary == "comparison"
    assert "comparison" in tied


# (4) Volume questions containing numerical values --------------------
@pytest.mark.parametrize(
    "question",
    [
        "What was the 24h volume on the measured pool?",
        "Is $53,796.66 of volume vs $131,859.82 liquidity unusual?",
        "Volume was 53796.66 — what was the 24h volume?",
        "The pool did 999 trades for 53796.66 in volume — is that high?",
    ],
)
def test_volume_questions_with_numbers_route_to_volume_market(question):
    primary, tied = classify_question(question, has_investigation=True)
    assert primary == "volume-market"
    assert "comparison" not in tied


# (5) Tie-breaking between comparison and substantive categories -------
def test_tie_breaking_substantive_category_beats_weak_comparison():
    """1-1-1 tie (comparison/volume-market/identity): substantive wins."""
    primary, tied = classify_question(
        ORIGINAL_QUESTION, has_investigation=True
    )
    assert primary == "volume-market"
    assert "comparison" not in tied
    # Liquidity outranks volume-market among the substantive
    # categories, so it wins this 1-1 tie.
    primary, tied = classify_question(
        "What is the volume vs liquidity?", has_investigation=True
    )
    assert primary == "liquidity"
    assert "comparison" not in tied


def test_comparison_wins_when_strictly_greater():
    """Weak trigger still wins when it strictly outscores the rest.

    "Compare ... vs ..." scores comparison 2 against volume 1, so
    comparison wins outright — the gate only demotes comparison
    on a tie, it does not remove the weak patterns.
    """
    primary, _tied = classify_question(
        "Compare this token vs that one — what is its volume?",
        has_investigation=True,
    )
    assert primary == "comparison"


def test_bare_vs_alone_with_nothing_else_still_routes_to_comparison():
    """No substantive category to answer from: comparison is all there is.

    With no other keyword, comparison strictly outscores everything
    (1 vs 0), so it wins — the gate only changes ties. The
    comparison template is then the honest reply: there is no
    factual section to quote for "A vs B?".
    """
    primary, tied = classify_question("A vs B?", has_investigation=True)
    assert primary == "comparison"
    assert tied == ["comparison"]
