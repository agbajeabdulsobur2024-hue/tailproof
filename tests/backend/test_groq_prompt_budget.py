"""Groq prompt-size budget tests (6 Dec 2026).

Root cause (ACCEPTANCE_RUN_3 §5 + live /api/llm/health counters):
the deployed app's follow-up completion requests exceed Groq's
8,000 tokens-per-minute ceiling for ``openai/gpt-oss-120b`` and
Groq rejects them with HTTP 413 "Request too large … on tokens
per minute". Four compounding, uncapped growth vectors:

1. The report summary lists every pool and is capped only at
   4,000 chars — for the real ABR investigation (39 pools) the
   truncation cut 4 pool addresses out of the inventory entirely.
2. Session history is capped at 20 messages by COUNT, not by
   size — every prior assistant reply (a ~9.5 KB deterministic-
   fallback quote) goes back verbatim, so each failed turn makes
   the next turn's prompt ~2,400 tokens larger (a ratchet:
   failure guarantees the next failure).
3. Tool results are fed back untruncated — ``get_market_overview``
   returns the full pool records (21,646 chars / ~5,400 tokens
   for ABR) as one ``role: "tool"`` message.
4. Tool schemas ride on every round, unbudgeted.

The fix budgets every vector (see ``tailproof.ai.budget``):
grouped pool inventory in the summary, a char budget on history
with per-message truncation of long assistant replies, compact
pool records from ``get_market_overview``, per-result + per-round
truncation of tool-result feedback, a per-call pre-flight token
estimate in the provider, and a per-turn cumulative token budget
in the tool loop. A prompt that is still too large raises
``PromptTooLargeError`` BEFORE any HTTP call, and the assistant
degrades to the deterministic fallback instead of retrying it on
another provider.

These tests use a synthetic 39-pool record mirroring the real
ABR investigation (39 pools, 28 measurable, 11 identified-only)
and the real run-3 reply sizes. No live LLM call is made.
"""

from __future__ import annotations

import io
import json
import time
import urllib.error

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.store import MemoryStore
from test_api import _fake_runner, _test_config

from backend.assistant import (
    MAX_ASSISTANT_MESSAGE_CHARS,
    MAX_HISTORY_CHARS,
    MAX_SUMMARY_CHARS,
    _build_report_summary,
    _truncate_history,
)
from backend.tools import build_tools
from tailproof.ai.budget import (
    MAX_PROMPT_TOKENS_PER_CALL,
    MAX_PROMPT_TOKENS_PER_TURN,
    MAX_TOOL_RESULTS_CHARS_PER_ROUND,
    MAX_TOOL_RESULT_CHARS,
    estimate_prompt_tokens,
)
from tailproof.ai.interpreter import pool_inventory_lines
from tailproof.ai.protocol import AssistantReply, LLMError, PromptTooLargeError, ToolCall
from tailproof.ai.providers import (
    GroqProvider,
    get_usage_snapshot,
    reset_usage,
)
from tailproof.ai.tools import complete_with_tools

# -- 39-pool fixture (mirrors the real ABR investigation) ------------------

_QUOTE_REASON = (
    "identified, not measured — the token is the quote asset of "
    "this pool, not the base asset"
)
_PUMPFUN_REASON = (
    "identified, not measured — dex pump-fun is outside the D-19 "
    "Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)"
)
_METEORA_REASON = (
    "identified, not measured — dex meteora-damm-v2 is outside the "
    "D-19 Route C measurement scope (Raydium AMM V4 / PumpSwap SOL-quote only)"
)


def _39_pool_record() -> dict:
    """Completed record with 39 pools: 28 measurable, 11 identified-only."""
    pools = []
    for i in range(39):
        if i < 28:
            pools.append(
                {
                    "address": f"pool{i:02d}" + "C" * 38,
                    "name": "ABR / SOL",
                    "dex": "pumpswap",
                    "program": "pumpswap",
                    "pool_created_at": "2026-11-29T17:24:56Z",
                    "fdv_usd": "8146.9151707083",
                    "reserve_in_usd": "1641496090.8174",
                    "base_token_address": "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump",
                    "quote_token_address": "So11111111111111111111111111111111111111112",
                    "is_base_side": True,
                    "quote_is_wsol": True,
                    "measurable_candidate": True,
                    "not_measured_reason": None,
                }
            )
        else:
            reason = (
                _QUOTE_REASON
                if i < 37
                else _PUMPFUN_REASON
                if i == 37
                else _METEORA_REASON
            )
            pools.append(
                {
                    "address": f"pool{i:02d}" + "C" * 38,
                    "name": "ABR / SOL",
                    "dex": "pumpfun" if i == 37 else "meteora-damm-v2" if i == 38 else "raydium",
                    "program": "pumpfun" if i == 37 else "meteora-damm-v2" if i == 38 else "raydium",
                    "pool_created_at": "2026-11-29T17:24:56Z",
                    "fdv_usd": "8146.9151707083",
                    "reserve_in_usd": "1641496090.8174",
                    "base_token_address": "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump",
                    "quote_token_address": "So11111111111111111111111111111111111111112",
                    "is_base_side": False,
                    "quote_is_wsol": True,
                    "measurable_candidate": False,
                    "not_measured_reason": reason,
                }
            )
    return {
        "investigation_id": "0a22dde38c25418293768ac58a5ef924",
        "mint": "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump",
        "status": "completed",
        "report": {
            "mint": "R9Gr9oUoJYPSoudnAgWDQX1HY3Cbv3LQujToNE6pump",
            "verdict": "Checks run as described below; no risk conclusion is drawn.",
            "verdict_reason": "Market and liquidity evidence collected.",
            "identity": {
                "name": "ABR",
                "symbol": "ABR",
                "decimals": 6,
                "confidence": "MEDIUM",
                "pools": pools,
            },
            "market": [
                {
                    "pool": "pool00" + "C" * 38,
                    "trade_count": 998,
                    "volume_usd": "17662.62",
                    "volume_complete": False,
                    "current_price_usd": "0.000008146919267",
                }
            ],
            "liquidity_observations": [
                {
                    "pool": "pool00" + "C" * 38,
                    "boundary_liquidity_usd": "3802282.52",
                    "boundary_tx_hash": "4k9aLRuQckh8YXm5dgpdxs8gxPNiSzKpD2SYP1v2znMPRR7KEqpe7xeBuYaYPfxvhAYRg2irtizkJmuG1Nf4aMpv",
                    "classification": "EXACT",
                    "classification_version": "2026-12-03.3",
                    "evidence_refs": [
                        "boundary tx 4k9aLRuQckh8YXm5dgpdxs8gxPNiSzKpD2SYP1v2znMPRR7KEqpe7xeBuYaYPfxvhAYRg2irtizkJmuG1Nf4aMpv",
                        "pool pool00" + "C" * 38,
                    ],
                }
            ],
        },
        "evidence_entries": [
            {
                "filename": f"20261206T083100Z_check-0a22dde3-{n}.md",
                "sha256": f"{n}" * 64,
            }
            for n in range(6)
        ],
    }


def _fallback_reply(n: int) -> str:
    """A deterministic-fallback quote the size of run 3's (~9.5 KB)."""
    return (
        "The AI assistant couldn't answer right now, so this reply "
        "quotes the investigation report directly.\n\n"
        "Quoted from the investigation report — not generated by "
        "an AI model.\n\n" + ("Report text line. " * 520) + f"turn {n}"
    )


# -- 1. summary: complete inventory inside the budget ----------------------

def test_summary_lists_all_39_pools_within_budget():
    """39-pool summary: every address present, no truncation, footer intact.

    Pre-fix the 4,000-char cap truncated the summary mid-inventory
    and 4 of the 39 pool addresses never reached the model at all.
    """
    record = _39_pool_record()
    summary = _build_report_summary(record)
    pools = record["report"]["identity"]["pools"]
    assert len(pools) == 39
    for pool in pools:
        assert pool["address"] in summary
    assert "39 pool(s) discovered" in summary
    assert "the list is complete, not a sample" in summary
    assert "[summary truncated]" not in summary
    # The summary fits its own cap with the footer intact: the
    # honest floor for a complete 39-pool inventory is ~3,500
    # chars (39 addresses alone are ~1,755), so the bound is the
    # cap itself, not an arbitrary smaller number.
    assert len(summary) <= MAX_SUMMARY_CHARS
    assert "No validated signal exists" in summary
    assert "3802282.52" in summary


# -- 2. history: char budget breaks the failure ratchet ---------------------

def test_history_budget_breaks_the_failure_ratchet():
    """Four prior ~9.5 KB fallback replies must not all go back verbatim.

    Pre-fix the history was capped at 20 messages by count only, so
    after the first failed turn every later turn's prompt carried
    ~2,400 extra tokens per failed turn — failure guaranteeing the
    next failure.
    """
    messages = []
    for turn in range(4):
        messages.append({"role": "user", "content": f"Question {turn}?"})
        messages.append({"role": "assistant", "content": _fallback_reply(turn)})
    messages.append({"role": "user", "content": "What is the boundary liquidity?"})
    assert len(_fallback_reply(0)) > 9000
    kept = _truncate_history(messages)
    total = sum(len(m.get("content", "")) for m in kept)
    assert total <= MAX_HISTORY_CHARS
    assert len(kept) <= 20
    # The current question is never dropped or truncated.
    assert kept[-1] == {"role": "user", "content": "What is the boundary liquidity?"}
    # No single kept assistant reply carries the full ~10 KB quote:
    # each is capped at the per-message limit plus its marker.
    assert all(
        len(m.get("content", "")) <= MAX_ASSISTANT_MESSAGE_CHARS + 100
        for m in kept
    )


def test_history_keeps_short_conversations_whole():
    """A short history passes through untouched (no over-truncation)."""
    messages = [
        {"role": "user", "content": "What did you find?"},
        {"role": "assistant", "content": "The report says the boundary is EXACT."},
        {"role": "user", "content": "And the volume?"},
    ]
    assert _truncate_history(messages) == messages


# -- 3. tool results: feedback truncated at the LLM boundary ---------------

class _OverviewProvider:
    """Calls get_market_overview once, then answers from the result."""

    name = "fake-llm"

    def __init__(self):
        self.calls = 0
        self.seen: list[list[dict]] = []

    def complete(self, messages, tools=None):
        self.calls += 1
        self.seen.append(list(messages))
        if self.calls == 1:
            return AssistantReply(
                text="",
                tool_calls=[
                    ToolCall(
                        name="get_market_overview",
                        arguments={"investigation_id": "0a22dde3"},
                        id="call_1",
                    )
                ],
                provider=self.name,
            )
        return AssistantReply(text="Done.", provider=self.name)


def test_tool_result_feedback_is_truncated():
    """A 21,646-char get_market_overview result is not fed back whole.

    Pre-fix the full JSON went into a role:"tool" message (~5,400
    tokens), which is what pushed round 2 over Groq's 8,000 TPM.
    The oversized result here is built from the fixture's full
    13-field pool records — the shape the tool returned pre-fix —
    so the test pins the loop's truncation, not the tool's
    compaction (covered separately below).
    """
    record = _39_pool_record()
    full = {
        "mint": record["report"]["mint"],
        "verdict": record["report"]["verdict"],
        "verdict_reason": record["report"]["verdict_reason"],
        "identity": {
            "name": "ABR",
            "symbol": "ABR",
            "decimals": 6,
            "confidence": "MEDIUM",
            "pools_discovered": 39,
            "pools": record["report"]["identity"]["pools"],
        },
        "market": record["report"]["market"],
    }
    assert len(json.dumps(full, default=str)) > 20000  # the pre-fix size
    provider = _OverviewProvider()
    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "What is the market overview?"}],
        None,
        lambda call: full,
    )
    assert reply.text == "Done."
    assert provider.calls == 2
    round2 = provider.seen[1]
    tool_msgs = [m for m in round2 if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert len(tool_msgs[0]["content"]) <= MAX_TOOL_RESULT_CHARS + 200
    assert "truncated" in tool_msgs[0]["content"]
    total_feedback = sum(len(m["content"]) for m in tool_msgs)
    assert total_feedback <= MAX_TOOL_RESULTS_CHARS_PER_ROUND + 200


# -- 4. pre-flight: oversized prompt never reaches the wire -----------------

def test_preflight_rejects_oversized_call_without_http(monkeypatch):
    """A >5,000-token prompt raises before any HTTP call is spent."""
    reset_usage()
    called = {"n": 0}

    def _boom(request, timeout=None):
        called["n"] += 1
        raise AssertionError("no HTTP call must be made")

    monkeypatch.setattr("urllib.request.urlopen", _boom)
    big = [{"role": "user", "content": "x" * 30000}]
    assert estimate_prompt_tokens(big) > MAX_PROMPT_TOKENS_PER_CALL
    with pytest.raises(PromptTooLargeError):
        GroqProvider(api_key="<redacted>").complete(big)
    assert called["n"] == 0
    usage = get_usage_snapshot()["groq"]
    assert usage["too_large_hits"] == 1
    assert usage["errors"] == 1


def test_turn_budget_stops_before_the_second_round_overspends():
    """Round 1 under the per-call ceiling + round 2 over the turn budget.

    The loop must raise PromptTooLargeError instead of sending a
    round-2 request whose tokens, added to round 1's, would exceed
    the per-minute budget.
    """
    initial = [{"role": "user", "content": "y" * 12000}]
    assert estimate_prompt_tokens(initial) <= MAX_PROMPT_TOKENS_PER_CALL

    class _AlwaysTools:
        name = "fake-llm"
        calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            return AssistantReply(
                text="",
                tool_calls=[
                    ToolCall(
                        name="get_market_overview",
                        arguments={"investigation_id": "0a22dde3"},
                        id=f"call_{self.calls}",
                    )
                ],
                provider=self.name,
            )

    provider = _AlwaysTools()
    with pytest.raises(PromptTooLargeError):
        complete_with_tools(
            provider,
            initial,
            None,
            lambda call: {"data": "z" * 12000},
        )
    # Round 1 was sent; round 2 was refused before the wire.
    assert provider.calls == 1


# -- 5. providers: 413 surfaced distinctly, last_error no longer clipped ---

def test_413_recorded_distinctly_and_last_error_surfaced(monkeypatch):
    """HTTP 413 increments too_large_hits and last_error keeps 'Requested'.

    Pre-fix _record clipped last_error at 200 chars, so the health
    endpoint cut off before Groq's 'Limit ... Requested ...' tail.
    """
    reset_usage()
    body = json.dumps(
        {
            "error": {
                "message": (
                    "Request too large for model "
                    "`openai/gpt-oss-120b` in organization org-test "
                    "on tokens per minute (TPM): Limit 8000, "
                    "Requested 9521, in this minute. Try reducing "
                    "the length of the input, or the maximum tokens "
                    "to generate. Visit https://console.groq.com/docs/"
                    "rate-limits for more information. "
                    + "detail " * 40
                ),
                "type": "tokens_per_minute_exceeded",
                "code": "rate_limit_exceeded",
            }
        }
    ).encode("utf-8")

    def _too_large(request, timeout=None):
        raise urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            413,
            "Request Entity Too Large",
            {},
            io.BytesIO(body),
        )

    monkeypatch.setattr("urllib.request.urlopen", _too_large)
    with pytest.raises(LLMError, match="HTTP 413"):
        GroqProvider(api_key="<redacted>").complete(
            [{"role": "user", "content": "What is the volume?"}]
        )
    usage = get_usage_snapshot()["groq"]
    assert usage["errors"] == 1
    assert usage["too_large_hits"] == 1
    assert usage["rate_limit_hits"] == 0
    assert len(usage["last_error"]) > 200
    assert "Requested 9521" in usage["last_error"]
    assert "Limit 8000" in usage["last_error"]


def test_413_is_not_retried(monkeypatch):
    """A 413 fails fast: no Retry-After wait, no second attempt."""
    reset_usage()
    calls = {"n": 0, "slept": []}

    def _too_large(request, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            413,
            "Request Entity Too Large",
            {"Retry-After": "5"},
            io.BytesIO(b'{"error": {"message": "Request too large"}}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", _too_large)
    monkeypatch.setattr(
        "tailproof.ai.providers.time.sleep",
        lambda seconds: calls["slept"].append(seconds),
    )
    with pytest.raises(LLMError, match="HTTP 413"):
        GroqProvider(api_key="<redacted>").complete(
            [{"role": "user", "content": "What is the volume?"}]
        )
    assert calls["n"] == 1  # exactly one attempt: a 413 is not retryable
    assert calls["slept"] == []


# -- 6. get_market_overview: compact pools, same consumers ------------------

def test_get_market_overview_returns_compact_pools():
    """Pool records carry only what every consumer reads.

    Pre-fix each pool carried 13 fields (fdv, reserve, program,
    timestamps, base/quote addresses) — 21,646 chars for 39 pools —
    and no consumer in src/, backend/ or tests reads any of them.
    """
    record = _39_pool_record()

    class _Store:
        def get_investigation(self, iid):
            return record

    tools = build_tools(_Store(), lambda m, p=None: {})
    result = tools["get_market_overview"]({"investigation_id": "0a22dde3"})
    assert result["identity"]["pools_discovered"] == 39
    assert len(result["identity"]["pools"]) == 39
    for pool in result["identity"]["pools"]:
        assert set(pool) == {
            "address",
            "name",
            "dex",
            "measurable_candidate",
            "not_measured_reason",
        }
    assert len(json.dumps(result, default=str)) <= 10000  # pre-fix: 21,646
    # The deterministic interpreter still gets its full inventory.
    lines = pool_inventory_lines(result["identity"])
    assert len(lines) == 39
    assert all(
        pool["address"] in " ".join(lines)
        for pool in result["identity"]["pools"]
    )


# -- 7. assistant: a too-large prompt degrades, it is not retried -----------

# Local TestClient fixture (same shape as test_assistant.py's):
# the assistant endpoint needs a store with a completed record.


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    return test_client


class _TooLargeProvider:
    """Raises PromptTooLargeError on every complete (pre-flight trip)."""

    name = "groq"
    calls = 0

    def complete(self, messages, tools=None):
        type(self).calls += 1
        raise PromptTooLargeError("prompt too large: ~9000 estimated tokens")


def test_assistant_does_not_retry_too_large_prompt_on_next_provider(
    client, monkeypatch
):
    """A too-large prompt falls back deterministically, once.

    Retrying the same oversized prompt on the next provider would
    burn that provider's budget for the same certain failure.
    """
    from test_assistant import _17_pool_record

    record = _17_pool_record()
    client.store.save_investigation(record)
    inv = record["investigation_id"]
    _TooLargeProvider.calls = 0

    class _SecondProvider:
        name = "openrouter"
        calls = 0

        def complete(self, messages, tools=None):
            type(self).calls += 1
            return AssistantReply(text="second provider answered", provider=self.name)

    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: _TooLargeProvider()
    )
    monkeypatch.setattr(
        "backend.assistant._load_next_provider",
        lambda name: _SecondProvider(),
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": "What did the investigation find?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert body["fallback_reason"] == "provider_failed"
    assert body["provider"] == "deterministic-fallback"
    assert _TooLargeProvider.calls == 1
    assert _SecondProvider.calls == 0  # never retried on the next provider
