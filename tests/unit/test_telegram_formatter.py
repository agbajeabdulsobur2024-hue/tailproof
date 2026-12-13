"""Tests for the Telegram formatter (plain-text, ≤4096 chars).

No network, no token, no live Telegram calls. The formatter
renders fields that already exist on a stored investigation
record; it invents nothing.
"""

from __future__ import annotations

from backend.telegram.formatter import (
    MAX_TELEGRAM_MESSAGE,
    describe_condition,
    format_alert,
    format_assistant_reply,
    format_evidence_links,
    format_group_publish_notice,
    format_investigation_summary,
    split_text,
    strip_markdown,
)

MINT = "So11111111111111111111111111111111111111112"
ORIGIN = "https://tailproof.example"


def _completed_record(**overrides):
    record = {
        "investigation_id": "abc123",
        "status": "completed",
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Liquidity could not be measured exactly.",
        "report_markdown": "# Report\n\n**Verdict:** INSUFFICIENT EVIDENCE\n\nSome detail.",
        "evidence_entries": [
            {"signature": "5x" + "a" * 86},
            {"pool": MINT},
        ],
    }
    record.update(overrides)
    return record


def test_split_text_short_passthrough():
    assert split_text("hello") == ["hello"]
    assert split_text("") == []
    assert split_text("   ") == []


def test_split_text_hard_splits_long_line():
    text = "x" * (MAX_TELEGRAM_MESSAGE * 2 + 10)
    chunks = split_text(text)
    assert len(chunks) == 3
    assert all(len(c) <= MAX_TELEGRAM_MESSAGE for c in chunks)
    assert "".join(chunks) == text


def test_split_text_prefers_paragraph_boundaries():
    first = "a" * 4080
    text = f"{first}\n\nsecond paragraph"
    chunks = split_text(text)
    assert chunks[0] == first
    assert chunks[1] == "second paragraph"


def test_strip_markdown_removes_markup():
    assert strip_markdown("**bold** and `code`") == "bold and code"
    assert strip_markdown("# Heading\n\n- item") == "Heading\n\n- item"
    assert strip_markdown("[text](https://example.com)") == "text"


def test_summary_contains_verdict_reason_and_links():
    messages = format_investigation_summary(_completed_record(), ORIGIN)
    assert messages
    assert all(len(m) <= MAX_TELEGRAM_MESSAGE for m in messages)
    first = messages[0]
    assert "INSUFFICIENT EVIDENCE" in first
    assert "Liquidity could not be measured exactly." in first
    assert f"{ORIGIN}/investigations/abc123" in first
    assert f"https://solscan.io/token/{MINT}" in first
    assert "**" not in first


def test_summary_includes_evidence_solscan_links():
    messages = format_investigation_summary(_completed_record(), ORIGIN)
    joined = "\n".join(messages)
    assert "https://solscan.io/tx/5x" in joined
    assert f"https://solscan.io/account/{MINT}" in joined


def test_summary_never_pastes_full_long_report():
    long_markdown = "\n\n".join(f"Paragraph {i} " + ("detail " * 200) for i in range(20))
    record = _completed_record(report_markdown=long_markdown)
    messages = format_investigation_summary(record, ORIGIN)
    # Summary + at most 3 follow-up chunks: a long report is never
    # pasted as a wall of text; the web link carries the rest.
    assert len(messages) <= 4
    assert all(len(m) <= MAX_TELEGRAM_MESSAGE for m in messages)
    assert f"{ORIGIN}/investigations/abc123" in messages[0]


def test_failed_record_renders_honestly():
    record = _completed_record(
        status="failed",
        error="This investigation failed before a report could be produced.",
    )
    messages = format_investigation_summary(record, ORIGIN)
    assert len(messages) == 1
    assert "failed" in messages[0].lower()
    assert "INSUFFICIENT EVIDENCE" not in messages[0]


def test_running_record_renders_honestly():
    record = _completed_record(status="running")
    messages = format_investigation_summary(record, ORIGIN)
    assert "still running" in messages[0]
    assert "INSUFFICIENT EVIDENCE" not in messages[0]


def test_assistant_reply_split():
    reply = "word " * 2000
    messages = format_assistant_reply(reply)
    assert len(messages) > 1
    assert all(len(m) <= MAX_TELEGRAM_MESSAGE for m in messages)


def test_evidence_links_without_investigation_fields():
    record = {"investigation_id": "abc123", "mint": MINT, "evidence_entries": []}
    messages = format_evidence_links(record, ORIGIN)
    assert f"{ORIGIN}/investigations/abc123" in messages[0]
    assert "No per-item evidence links" in messages[0]


def test_format_alert_renders_deterministic_alert():
    alert = {
        "trigger": "M1",
        "title": "Verified liquidity withdrawal",
        "detail": "USD liquidity in the main pool fell 62% within 1h.",
        "mint": MINT,
        "investigation_id": "abc123",
        "evidence": [
            {"label": "removal tx", "url": "https://solscan.io/tx/abc"},
        ],
        "occurred_at": "2026-12-04T10:00:00Z",
    }
    text = format_alert(alert, ORIGIN)
    assert len(text) <= MAX_TELEGRAM_MESSAGE
    assert "Verified liquidity withdrawal" in text
    assert "62%" in text
    assert "https://solscan.io/tx/abc" in text
    assert f"{ORIGIN}/investigations/abc123" in text


def test_format_alert_refuses_signal_a_trigger():
    alert = {
        "trigger": "M4",
        "title": "Unusual volume/liquidity relationship",
        "detail": "R > 50",
        "mint": MINT,
    }
    try:
        format_alert(alert, ORIGIN)
    except ValueError as exc:
        assert "M4" in str(exc) or "Signal A" in str(exc)
    else:
        raise AssertionError("M4 alert must be refused")


# -- R5 readability coverage --------------------------------------------------

_CONCLUSION = {
    "assessment": "Inconclusive",
    "summary": (
        "Assessment: Inconclusive. Liquidity could not be measured "
        "exactly. With this unresolved, the available evidence cannot "
        "support a reliable overall assessment."
    ),
    "stance": "insufficient information to make a reliable assessment",
    "confidence": {
        "level": "limited",
        "basis": (
            "Identity confidence is MEDIUM; 1 of 17 discovered pools "
            "measured; first-24h volume is a partial lower bound."
        ),
    },
    "meaning": {
        "established": [
            "JOB was identified at MEDIUM confidence.",
            "17 pools were discovered where this token trades; "
            "1 was measured.",
            "One PumpSwap pool (HAUVBmNt…cx4C8) held $131,859.82 in "
            "liquidity 24 hours after creation "
            "(2026-10-28T19:13:28Z), measured EXACT.",
        ],
        "not_established": ["liquidity in the other 16 discovered pools"],
        "why_caution": "Liquidity could not be measured exactly.",
    },
    "reasons": [
        {
            "title": "16 of 17 discovered pools unmeasured",
            "detail": "Only 1 of the 17 pools was measured.",
            "evidence_refs": ["identity.pools: 17 discovered"],
        }
    ],
}


def _record_with_report(report):
    return _completed_record(report=report)


def test_summary_leads_with_conclusion_when_present():
    record = _record_with_report({
        "identity": {"name": "DogWifJob", "symbol": "JOB"},
        "verdict": "INSUFFICIENT EVIDENCE",
        "conclusion": {
            **_CONCLUSION,
            "coverage": {
                "pools_measured": 1,
                "pools_discovered": 17,
                "volume_complete": False,
                "material_unknown_count": 2,
            },
            "severity": [],
            "reassuring": [],
            "unresolved": [],
        },
        "next_steps": [
            "- Measure the remaining pools. Blocker: Route C needs CoinGecko trades.",
            "- Re-run the volume window.",
        ],
    })
    # A verdict reason distinct from the conclusion summary, so the
    # test can tell whether the reason is pasted a second time.
    record["verdict_reason"] = "Route C measured one pool only."
    messages = format_investigation_summary(record, ORIGIN)
    assert messages
    assert all(len(m) <= MAX_TELEGRAM_MESSAGE for m in messages)
    first = messages[0]
    # Gist first (plain words), then the full detail verbatim.
    assert first.startswith(
        "Tailproof investigation\n\nThe gist:\n"
        "We cannot call JOB safe or risky yet."
    )
    assert "We measured 1 of 17 trading pools" in first
    assert "Blind spots — we still cannot see the money in the other 16 trading pools." in first
    assert "Next step: measure more of its trading pools, then check again." in first
    assert "Risk check: Inconclusive. Evidence check: not enough evidence" in first
    assert first.index("The gist:") < first.index("Full detail:")
    assert "Conclusion: Inconclusive" in first
    assert "insufficient information to make a reliable assessment" in first
    assert "Confidence: limited" in first
    assert "1 of 17 discovered pools measured" in first
    # The key finding carries figure, pool, venue and horizon.
    assert "$131,859.82" in first
    assert "HAUVBmNt" in first
    assert "PumpSwap" in first
    assert "2026-10-28T19:13:28Z" in first
    # What could not be established, and the next steps with blocker.
    assert "liquidity in the other 16 discovered pools" in first
    assert "What to do next:" in first
    assert "Measure the remaining pools." in first
    assert "Blocker: Route C needs CoinGecko trades." in first
    # The verdict still names the engine verdict; the reason is not
    # pasted again — the conclusion summary already carries the
    # why-caution.
    assert "Verdict: INSUFFICIENT EVIDENCE" in first
    assert "Route C measured one pool only." not in first
    # Links unchanged.
    assert f"{ORIGIN}/investigations/abc123" in first
    assert f"https://solscan.io/token/{MINT}" in first


def test_summary_honest_line_when_next_steps_absent():
    # A pre-L3 record carries a conclusion but no next_steps key.
    record = _record_with_report({"conclusion": _CONCLUSION})
    messages = format_investigation_summary(record, ORIGIN)
    assert "No next steps were recorded for this check" in messages[0]


def test_summary_falls_back_without_conclusion():
    # A record whose report carries no conclusion keeps the exact
    # pre-R5 verdict-led format (existing behaviour, pinned here).
    record = _record_with_report({})
    messages = format_investigation_summary(record, ORIGIN)
    assert "Conclusion:" not in messages[0]
    assert "Liquidity could not be measured exactly." in messages[0]
    assert "No next steps were recorded for this check" in messages[0]


def test_group_notice_carries_conclusion_assessment():
    notice = format_group_publish_notice(
        mint=MINT,
        verdict="INSUFFICIENT EVIDENCE",
        frontend_origin=ORIGIN,
        investigation_id="abc123",
        conclusion=_CONCLUSION,
    )
    assert "Inconclusive: insufficient information" in notice
    assert "INSUFFICIENT EVIDENCE" not in notice
    assert f"{ORIGIN}/investigations/abc123" in notice
    plain = format_group_publish_notice(
        mint=MINT,
        verdict="INSUFFICIENT EVIDENCE",
        frontend_origin=ORIGIN,
        investigation_id="abc123",
    )
    assert f"{MINT} — INSUFFICIENT EVIDENCE" in plain


def test_format_alert_leads_with_follow_up_conclusion():
    alert = {
        "trigger": "M1",
        "title": "Verified liquidity withdrawal",
        "detail": "USD liquidity in the main pool fell 62% within 1h.",
        "mint": MINT,
        "investigation_id": "abc123",
        "follow_up_conclusion": {
            "assessment": "Inconclusive",
            "stance": (
                "insufficient information to make a reliable "
                "assessment"
            ),
        },
        "occurred_at": "2026-12-04T10:00:00Z",
    }
    text = format_alert(alert, ORIGIN)
    assert len(text) <= MAX_TELEGRAM_MESSAGE
    assert (
        "What Tailproof found next: Inconclusive — insufficient "
        "information to make a reliable assessment" in text
    )
    # The conclusion leads: it appears before the detail body.
    assert text.index("What Tailproof found next") < text.index("62%")
    assert "Verified liquidity withdrawal" in text


def test_describe_condition_uses_plain_labels():
    assert describe_condition(
        {"type": "price_change_pct", "threshold_pct": 50}
    ) == "Price changes by at least 50%"
    assert describe_condition(
        {"type": "liquidity_change_pct", "threshold_pct": 50.0}
    ) == "Boundary liquidity changes by at least 50%"
    assert describe_condition({"type": "new_pool"}) == "A new pool appears"
    assert describe_condition(
        {"type": "pool_lifecycle_change"}
    ) == "A pool vanishes or changes classification"
    # Unknown types fall back to the raw string, never a guess.
    assert describe_condition({"type": "mystery_type"}) == "mystery_type"


def test_gist_guards_mirror_web():
    # Measured more than half: never "most ... unseen".
    conclusion = {
        **_CONCLUSION,
        "coverage": {
            "pools_measured": 20,
            "pools_discovered": 27,
            "volume_complete": True,
            "material_unknown_count": 1,
        },
        "severity": [
            {"finding": "Permanent delegate present", "severity_class": "Material"}
        ],
        "reassuring": [],
        "unresolved": [],
    }
    record = _record_with_report({
        "identity": {"name": "DogWifJob", "symbol": "JOB"},
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Required data retrieval failed; coverage is partial",
        "conclusion": conclusion,
    })
    first = format_investigation_summary(record, ORIGIN)[0]
    assert "so part of JOB is still unseen" in first
    assert "most of JOB is still unseen" not in first
    # Unmapped Material finding is framed, not dropped.
    assert "One serious check found: permanent delegate present." in first
    # Partial retrieval wording, not pool money only.
    assert "some data could not be retrieved and coverage is partial" in first


def test_gist_caution_full_coverage_no_blind_spots():
    conclusion = {
        **_CONCLUSION,
        "assessment": "Caution advised",
        "meaning": {"established": [], "not_established": [], "why_caution": ""},
        "coverage": {
            "pools_measured": 5,
            "pools_discovered": 5,
            "volume_complete": True,
            "material_unknown_count": 0,
        },
        "severity": [
            {"finding": "Mint authority present", "severity_class": "Material"}
        ],
        "reassuring": [],
        "unresolved": [],
    }
    record = _record_with_report({
        "identity": {"name": "XYZ", "symbol": "XYZ"},
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "conclusion": conclusion,
    })
    first = format_investigation_summary(record, ORIGIN)[0]
    assert "until the blind spots are closed" not in first
    assert "treat it as risky — read the full detail before deciding" in first
