"""Product-wide Beginner/Professional mode (founder, 11 Dec 2026).

Telegram formatter + assistant presentation instruction: same
evidence/figures both modes, gist-first Beginner, detail-first
Professional, honest note that Telegram cannot read the web
preference. No score, no safe/scam tag.
"""

from backend.assistant import AUDIENCE_PRESENTATION, parse_audience_mode
from backend.telegram.formatter import (
    format_alert,
    format_assistant_reply,
    format_evidence_links,
    format_investigation_summary,
)

RECORD = {
    "mint": "Mint1111111111111111111111111111111111111",
    "investigation_id": "inv-1",
    "status": "completed",
    "verdict": "INSUFFICIENT EVIDENCE",
    "verdict_reason": "coverage partial",
    "report": {
        "verdict": "INSUFFICIENT EVIDENCE",
        "identity": {"symbol": "JOB", "name": "JOB"},
        "next_steps": ["- Measure more pools Blocker: budget"],
        "conclusion": {
            "assessment": "Inconclusive",
            "summary": "Summary with 1 of 27 pools measured.",
            "stance": "Wait.",
            "confidence": {"level": "limited", "basis": "partial coverage"},
            "meaning": {
                "established": ["Identity resolved."],
                "not_established": [
                    "liquidity in the other 26 discovered pools"
                ],
                "why_caution": "Coverage is partial.",
            },
            "severity": [],
            "reassuring": [],
            "coverage": {
                "pools_measured": 1,
                "pools_discovered": 27,
                "volume_complete": True,
                "material_unknown_count": 2,
            },
            "unresolved": [],
        },
    },
    "report_markdown": "",
    "evidence_entries": [],
    "classification": {},
}


def test_beginner_gist_first_professional_detail_first_same_figures():
    beginner = "\n".join(
        format_investigation_summary(RECORD, "https://x.test", "beginner")
    )
    professional = "\n".join(
        format_investigation_summary(
            RECORD, "https://x.test", "professional"
        )
    )
    assert beginner.index("The gist:") < beginner.index("Full detail:")
    assert professional.index("Full detail:") < professional.index("The gist:")
    for text in (beginner, professional):
        assert "1 of 27" in text
        assert "26" in text
        assert "Inconclusive" in text
        assert "cannot read your web" in text
        assert "/mode beginner" in text
    assert "Blind spots" in beginner


def test_default_is_beginner_and_junk_is_beginner():
    default = format_investigation_summary(RECORD, "https://x.test")
    junk = format_investigation_summary(RECORD, "https://x.test", "junk")
    assert default == junk
    assert parse_audience_mode(None) == "beginner"
    assert parse_audience_mode("professional") == "professional"


def test_evidence_alert_assistant_wording_by_mode():
    b = "\n".join(format_evidence_links(RECORD, "https://x.test", "beginner"))
    p = "\n".join(
        format_evidence_links(RECORD, "https://x.test", "professional")
    )
    assert b.startswith("The proof")
    assert p.startswith("Evidence")
    alert = {"trigger": "M1", "title": "Liquidity moved", "detail": "x"}
    assert "what changed" in format_alert(alert, "https://x.test", "beginner")
    assert "what changed" not in format_alert(
        alert, "https://x.test", "professional"
    )
    reply_b = "\n".join(format_assistant_reply("Answer.", "beginner"))
    reply_p = "\n".join(format_assistant_reply("Answer.", "professional"))
    assert reply_b.startswith("The gist")
    assert reply_p.startswith("Full detail")
    assert "Answer." in reply_b and "Answer." in reply_p


def test_assistant_presentation_instruction_wording_only():
    assert "plain" in AUDIENCE_PRESENTATION["beginner"]
    assert "blind spots" in AUDIENCE_PRESENTATION["beginner"]
    assert "full detail" in AUDIENCE_PRESENTATION["professional"]
    for text in AUDIENCE_PRESENTATION.values():
        assert "Same evidence" in text
        assert "No score" in text
