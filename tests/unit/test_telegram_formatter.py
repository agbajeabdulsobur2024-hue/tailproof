"""Tests for the Telegram formatter (plain-text, ≤4096 chars).

No network, no token, no live Telegram calls. The formatter
renders fields that already exist on a stored investigation
record; it invents nothing.
"""

from __future__ import annotations

from backend.telegram.formatter import (
    MAX_TELEGRAM_MESSAGE,
    format_alert,
    format_assistant_reply,
    format_evidence_links,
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
