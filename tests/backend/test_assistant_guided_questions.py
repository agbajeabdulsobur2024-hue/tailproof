"""Guided-question tests (beginner readability, slice 1, D1).

The four guided questions the report itself offers must receive
equally useful, plain-language answers whether Groq is available
or the deterministic fallback is active — the same text, the same
figures, the same four-part teaching structure (1. what the
finding means; 2. which actual report evidence supports it;
3. what the report cannot establish; 4. what to inspect next).
Bounded to the four known questions: anything else falls through
to the normal paths unchanged.

The fixture is the fake JOB report from test_api (1 PumpSwap
pool, 1 EXACT observation of $131,859.82, 999 trades /
$53,796.66 PARTIAL, MEDIUM identity). It carries NO pages_fetched
and NO horizon_iso — the answers must never claim a page count
or a horizon date the record does not carry. Variants
(no measurement, complete volume) are built by mutating the
stored record and re-saving it.
"""

from __future__ import annotations

import pytest

from test_assistant import _completed_investigation, client  # noqa: F401  (fixture)
from test_api import JOB_BOUNDARY_TX, JOB_MINT, JOB_POOL

# The four guided questions, as the frontend derives them for the
# fake JOB report (web/lib/plainLanguage.ts).
Q1 = "What does boundary liquidity mean in this investigation?"
Q1_CHIP = "What does 'boundary liquidity' mean here?"
Q2 = "What is still unknown about this token?"
Q3 = "Why is the first-24h volume only PARTIAL?"
Q4 = "Is this mint the original JOB token or a copycat?"


def _ask(client, record, message, provider=None):
    """POST one assistant turn; returns the response body."""
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": message,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _assert_teaching_structure(reply: str):
    """The founder's four-part teaching requirement, in order."""
    assert reply, "reply must not be empty"
    # Every guided answer carries these four parts, in this order:
    # (1) meaning, (2) supporting evidence, (3) what cannot be
    # established, (4) what to inspect next.
    assert "What this report cannot establish" in reply
    assert "What to inspect next" in reply
    assert reply.index("What this report cannot establish") < reply.index(
        "What to inspect next"
    )
    # Never a trade call, never a safety conclusion. The answers
    # may say what CANNOT be concluded ("cannot say whether the
    # token is safe or risky") — that is a negation, not a claim —
    # so the check is on affirmative recommendations only.
    lowered = reply.lower()
    for banned in (
        "you should buy",
        "you should sell",
        "you should hold",
        "you should avoid",
        "safe to buy",
        "safe to invest",
        "is a good buy",
        "is a good investment",
        "recommend buying",
        "recommend selling",
        "this token is safe",
        "this token is risky",
    ):
        assert banned not in lowered, f"guided answer says {banned!r}"


def test_guided_q1_with_provider_is_deterministic(client, monkeypatch):
    """Groq available: Q1 is still answered deterministically."""
    from backend.assistant import AssistantReply
    from test_assistant import ScriptedProvider

    provider = ScriptedProvider(
        lambda messages: AssistantReply(
            text="this must never be used", provider="fake-llm"
        ),
        "this must never be used",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    record = _completed_investigation(client)
    body = _ask(client, record, Q1)
    assert body["fallback"] is True
    assert body["provider"] == "deterministic-fallback"
    assert body["fallback_reason"] == "guided_question"
    # No tool ran: the answer is written from the stored record.
    assert body["tool_calls"] == []
    # The provider was never called.
    assert provider.calls == 0
    reply = body["reply"]
    _assert_teaching_structure(reply)
    assert "$131,859.82" in reply
    assert "EXACT" in reply
    assert "PumpSwap" in reply
    assert "one pool" in reply
    assert "not the token's total liquidity" in reply
    assert "not live" in reply
    # Evidence refs carry the boundary transaction and the pool.
    assert any(JOB_BOUNDARY_TX in r for r in body["evidence_refs"])
    assert any(JOB_POOL in r for r in body["evidence_refs"])
    # No invented page count or walk row count: the fake report
    # carries neither.
    assert "pages fetched" not in reply
    assert "rows examined" not in reply


def test_guided_q1_identical_with_and_without_provider(client, monkeypatch):
    """D1 core: the same Q1 answer with Groq and without it."""
    from backend.assistant import AssistantReply
    from test_assistant import ScriptedProvider

    record = _completed_investigation(client)
    provider = ScriptedProvider(
        lambda messages: AssistantReply(
            text="unused", provider="fake-llm"
        ),
        "unused",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    with_provider = _ask(client, record, Q1)
    assert with_provider["fallback_reason"] == "guided_question"
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    without_provider = _ask(client, record, Q1)
    assert without_provider["fallback_reason"] == "guided_question"
    assert without_provider["reply"] == with_provider["reply"]
    assert without_provider["provider"] == with_provider["provider"]
    assert provider.calls == 0


def test_guided_q1_chip_text_matches(client, monkeypatch):
    """The short chip text gets the same guided answer."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    body = _ask(client, record, Q1_CHIP)
    assert body["fallback_reason"] == "guided_question"
    assert "$131,859.82" in body["reply"]


def test_guided_q2_lists_the_unknowns(client, monkeypatch):
    """Q2 names each unknown with its reason, honestly."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    body = _ask(client, record, Q2)
    assert body["fallback_reason"] == "guided_question"
    assert body["tool_calls"] == []
    reply = body["reply"]
    _assert_teaching_structure(reply)
    # Identity: MEDIUM because the creation record was not checked.
    assert "MEDIUM" in reply
    assert "creation record" in reply
    # Volume: PARTIAL, only a lower bound.
    assert "at least $53,796.66" in reply
    # Holders and wallets: not established by this investigation.
    assert "Holders and wallets" in reply
    assert "not establish who holds the token" in reply
    # The one pool found WAS measured, so no pool unknown is listed.
    assert "could measure only 1" not in reply


def test_guided_q3_partial_volume(client, monkeypatch):
    """Q3 explains PARTIAL as a floor, with no invented page count."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    body = _ask(client, record, Q3)
    assert body["fallback_reason"] == "guided_question"
    reply = body["reply"]
    _assert_teaching_structure(reply)
    assert "at least $53,796.66" in reply
    assert "floor" in reply
    assert "999 trades" in reply
    assert "lower bound" in reply
    # The fake report carries no pages_fetched: no page count.
    assert "pages fetched" not in reply
    assert "10 pages" not in reply


def test_guided_q4_original_or_copycat(client, monkeypatch):
    """Q4 is an explicit unknown — no copycat verdict is drawn."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    body = _ask(client, record, Q4)
    assert body["fallback_reason"] == "guided_question"
    reply = body["reply"]
    _assert_teaching_structure(reply)
    assert "cannot say whether this mint is the original" in reply
    assert "copycat" in reply
    assert "MEDIUM" in reply
    assert "creation record" in reply
    assert "No copycat verdict is drawn" in reply
    assert JOB_MINT in reply


def test_guided_q2_creator_complete_says_record_checked(client, monkeypatch):
    """Q2 on a creator-complete record says the creation record
    was checked, and keeps the MEDIUM cap as the pools' lack of
    creation signatures."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    stored = client.store.get_investigation(record["investigation_id"])
    stored["report"]["creator"] = {
        "status": "complete",
        "creator": "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo",
        "creation_signature": "eijpZFAXyeMJvgVoJGBv8x3jcb9h2gRAeZRmPb4CcLiFgN5nsfFNaEeNqedLkXAKmFwAJrHXf9snN8NBFmqCQY7",
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
    }
    client.store.save_investigation(stored)
    body = _ask(client, record, Q2)
    assert body["fallback_reason"] == "guided_question"
    reply = body["reply"]
    _assert_teaching_structure(reply)
    assert "MEDIUM" in reply
    assert "We checked the token's creation record" in reply
    assert "creator is identified in §10" in reply
    assert "pools have no creation signature of their own" in reply
    assert "could not check" not in reply


def test_guided_q4_creator_complete_names_creation_transaction(
    client, monkeypatch
):
    """Q4 on a creator-complete record names the creation
    transaction instead of saying the report carries no
    creation link."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    stored = client.store.get_investigation(record["investigation_id"])
    stored["report"]["creator"] = {
        "status": "complete",
        "creator": "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo",
        "creation_signature": "eijpZFAXyeMJvgVoJGBv8x3jcb9h2gRAeZRmPb4CcLiFgN5nsfFNaEeNqedLkXAKmFwAJrHXf9snN8NBFmqCQY7",
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
    }
    client.store.save_investigation(stored)
    body = _ask(client, record, Q4)
    assert body["fallback_reason"] == "guided_question"
    reply = body["reply"]
    _assert_teaching_structure(reply)
    assert (
        "the report carries the token's creation transaction (see §10)"
        in reply
    )
    assert "no attested creation/lineage link" not in reply
    assert "cannot say whether this mint is the original" in reply


def test_guided_q2_complete_volume_closing(client, monkeypatch):
    """Q2 on a complete-volume record no longer says the full
    first-24h volume is unknown."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    stored = client.store.get_investigation(record["investigation_id"])
    stored["report"]["market"][0]["volume_complete"] = True
    client.store.save_investigation(stored)
    body = _ask(client, record, Q2)
    assert body["fallback_reason"] == "guided_question"
    reply = body["reply"]
    _assert_teaching_structure(reply)
    assert "what its full first-24h volume was" not in reply
    assert "what trading happened after the first 24 hours" in reply


def test_guided_non_guided_question_falls_through(client, monkeypatch):
    """Anything else takes the normal path, unchanged."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    body = _ask(client, record, "What did you find?")
    assert body["fallback_reason"] == "not_configured"
    assert body["tool_calls"]  # the deterministic path ran tools


def test_guided_q3_complete_volume_variant(client, monkeypatch):
    """Q3 on a complete-volume record renders the complete template."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    stored = client.store.get_investigation(record["investigation_id"])
    stored["report"]["market"][0]["volume_complete"] = True
    client.store.save_investigation(stored)
    body = _ask(client, record, Q3)
    assert body["fallback_reason"] == "guided_question"
    assert "count is complete" in body["reply"]
    # The PARTIAL language is gone (the complete template says
    # "not a floor" and "the page limit was not reached" — those
    # words appear only as negations).
    assert "at least $53,796.66" not in body["reply"]
    assert "lower bound" not in body["reply"]
    assert "stopped at a page limit" not in body["reply"]


def test_guided_q1_no_measurement_variant(client, monkeypatch):
    """Q1 with no usable measurement says so honestly."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    stored = client.store.get_investigation(record["investigation_id"])
    stored["report"]["liquidity_observations"] = []
    client.store.save_investigation(stored)
    body = _ask(client, record, Q1)
    assert body["fallback_reason"] == "guided_question"
    assert "no liquidity figure could be measured" in body["reply"]
    assert "$131,859.82" not in body["reply"]


def test_guided_q2_no_measurement_lists_liquidity_unknown(
    client, monkeypatch
):
    """Q2 with no measurement lists liquidity as unknown."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    stored = client.store.get_investigation(record["investigation_id"])
    stored["report"]["liquidity_observations"] = []
    stored["report"]["identity"]["pools"] = []
    client.store.save_investigation(stored)
    body = _ask(client, record, Q2)
    assert body["fallback_reason"] == "guided_question"
    assert "no liquidity figure could be measured" in body["reply"]
