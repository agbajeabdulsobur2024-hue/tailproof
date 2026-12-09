"""Tests for the HTTP LLM providers — mocked HTTP only.

No live LLM call is made anywhere in this file. ``urlopen`` is
monkeypatched to return canned provider responses (and to record
the request, so tests can assert the key is sent only in a header
and never appears in error messages).
"""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from tailproof.ai import (
    GroqProvider,
    NotConfigured,
    OpenRouterProvider,
)
from tailproof.ai.tools import complete_with_tools

FAKE_KEY = "sk-test-fake-key-do-not-use"


class _FakeResponse:
    def __init__(self, payload: dict, status: int = 200):
        self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Recorder:
    """Fake urlopen: records the request, returns the canned payload."""

    def __init__(self, payload: dict):
        self.payload = payload
        self.requests: list = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        return _FakeResponse(self.payload)


@pytest.fixture
def no_keys(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)


def _install(monkeypatch, payload):
    recorder = _Recorder(payload)
    monkeypatch.setattr("urllib.request.urlopen", recorder)
    return recorder


GROQ_REPLY = {
    "choices": [
        {
            "message": {
                "content": "The volume looks high.",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "get_liquidity_observations",
                            "arguments": json.dumps({"pool": "POOLADDR"}),
                        },
                    }
                ],
            }
        }
    ],
    "usage": {"prompt_tokens": 120, "completion_tokens": 9},
}


def test_providers_raise_not_configured_without_keys(no_keys):
    for cls in (GroqProvider, OpenRouterProvider):
        with pytest.raises(NotConfigured) as excinfo:
            cls()
        assert "LLM_API_KEY" in str(excinfo.value)
        assert FAKE_KEY not in str(excinfo.value)


def test_providers_read_key_from_env(monkeypatch, no_keys):
    monkeypatch.setenv("LLM_API_KEY", FAKE_KEY)
    assert GroqProvider().model == "openai/gpt-oss-120b"
    assert OpenRouterProvider().model == "openrouter/free"


def test_groq_parses_text_and_tool_calls(monkeypatch, no_keys):
    recorder = _install(monkeypatch, GROQ_REPLY)
    reply = GroqProvider(api_key=FAKE_KEY, model="openai/gpt-oss-20b").complete(
        [{"role": "user", "content": "Is the volume unusual?"}],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "get_liquidity_observations",
                    "description": "Get liquidity observations.",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
    )
    assert reply.provider == "groq"
    assert reply.text == "The volume looks high."
    assert len(reply.tool_calls) == 1
    assert reply.tool_calls[0].name == "get_liquidity_observations"
    assert reply.tool_calls[0].arguments == {"pool": "POOLADDR"}
    assert reply.usage["prompt_tokens"] == 120
    request = recorder.requests[0]
    assert request.full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert request.get_header("Authorization") == f"Bearer {FAKE_KEY}"
    assert FAKE_KEY not in request.full_url
    body = json.loads(request.data.decode("utf-8"))
    assert body["model"] == "openai/gpt-oss-20b"
    assert body["tools"][0]["function"]["name"] == "get_liquidity_observations"


def test_openrouter_parses_reply_and_identifies_app(monkeypatch, no_keys):
    recorder = _install(monkeypatch, GROQ_REPLY)
    reply = OpenRouterProvider(api_key=FAKE_KEY).complete(
        [{"role": "user", "content": "Hello"}]
    )
    assert reply.provider == "openrouter"
    assert reply.tool_calls[0].name == "get_liquidity_observations"
    request = recorder.requests[0]
    assert request.full_url == "https://openrouter.ai/api/v1/chat/completions"
    # urllib capitalises header names ("X-Title" is stored as "X-title").
    assert request.get_header("X-title") == "Tailproof"
    assert request.get_header("Authorization") == f"Bearer {FAKE_KEY}"


def test_all_providers_send_descriptive_user_agent(monkeypatch, no_keys):
    """Regression: the inconclusive Groq evaluation (4 Dec 2026).

    The single authorised Groq call died at Cloudflare's edge
    (HTTP 403, error 1010) before reaching Groq's API, with only
    Authorization + Content-Type set — so urllib sent its default
    "Python-urllib/3.x". Every outbound LLM request must carry the
    descriptive Tailproof User-Agent instead. (urllib capitalises
    header names, so "User-Agent" is stored as "User-agent".)
    """
    for cls, reply in (
        (GroqProvider, GROQ_REPLY),
        (OpenRouterProvider, GROQ_REPLY),
    ):
        recorder = _install(monkeypatch, reply)
        cls(api_key=FAKE_KEY).complete([{"role": "user", "content": "hi"}])
        request = recorder.requests[0]
        assert request.get_header("User-agent") == "Tailproof/1.0"


def test_malformed_tool_arguments_become_empty_dict(monkeypatch, no_keys):
    payload = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "type": "function",
                            "function": {
                                "name": "some_tool",
                                "arguments": "{not valid json",
                            },
                        }
                    ],
                }
            }
        ]
    }
    _install(monkeypatch, payload)
    reply = GroqProvider(api_key=FAKE_KEY).complete(
        [{"role": "user", "content": "hi"}], tools=[]
    )
    assert reply.tool_calls[0].name == "some_tool"
    assert reply.tool_calls[0].arguments == {}


def test_http_error_never_leaks_the_key(monkeypatch, no_keys):
    def _raise(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error": "invalid api key"}'),
        )

    monkeypatch.setattr("urllib.request.urlopen", _raise)
    with pytest.raises(Exception) as excinfo:
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    assert "401" in str(excinfo.value)
    assert FAKE_KEY not in str(excinfo.value)


def test_non_json_response_is_an_llm_error(monkeypatch, no_keys):
    class _BadResponse(_FakeResponse):
        def __init__(self):
            self._body = b"not json at all"

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda req, timeout=None: _BadResponse()
    )
    with pytest.raises(Exception) as excinfo:
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    assert "non-JSON" in str(excinfo.value)
    assert FAKE_KEY not in str(excinfo.value)


class _ScriptedProvider:
    """Fake provider: returns tool calls once, then a final answer."""

    name = "scripted"

    def __init__(self):
        self.calls = 0

    def complete(self, messages, tools=None):
        from tailproof.ai import AssistantReply, ToolCall

        self.calls += 1
        if self.calls == 1:
            return AssistantReply(
                text="Checking the evidence.",
                tool_calls=[ToolCall("get_market_overview", {"pool": "P"})],
                provider=self.name,
            )
        return AssistantReply(text="Done: see the tool result.", provider=self.name)


def test_complete_with_tools_runs_one_round_then_final_answer():
    provider = _ScriptedProvider()
    executed: list = []

    def execute(call):
        executed.append(call)
        return {"pool": "P", "volume_usd": "100"}

    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "What is the volume?"}],
        tools=[
            {
                "type": "function",
                "function": {"name": "get_market_overview", "parameters": {}},
            }
        ],
        execute_tool=execute,
    )
    assert reply.text == "Done: see the tool result."
    assert executed[0].name == "get_market_overview"
    assert provider.calls == 2  # one tool round + one final answer


def test_complete_with_tools_stops_after_tool_call_budget():
    from tailproof.ai import AssistantReply, ToolCall

    class _AlwaysTools:
        name = "always-tools"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            return AssistantReply(
                text="more tools",
                tool_calls=[ToolCall("t", {})],
                provider=self.name,
            )

    provider = _AlwaysTools()
    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "hi"}],
        tools=[],
        execute_tool=lambda call: {},
        max_tool_calls=2,
    )
    # 2 tool executions + 1 final complete = 3 calls, then it stops.
    assert provider.calls == 3
    assert reply.tool_calls  # last reply still wants tools; loop ended anyway


def test_complete_with_tools_flags_budget_truncation_dv1():
    """D-V-1: a turn cut off by the tool budget says so on the reply.

    Same always-tools provider as the budget test above: the loop
    stops with the model still wanting tools, so the returned
    reply must carry budget_truncated=True and keep the
    unexecuted calls on tool_calls.
    """
    from tailproof.ai import AssistantReply, ToolCall

    class _AlwaysTools:
        name = "always-tools"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            return AssistantReply(
                text="more tools",
                tool_calls=[ToolCall("t", {})],
                provider=self.name,
            )

    provider = _AlwaysTools()
    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "hi"}],
        tools=[],
        execute_tool=lambda call: {},
        max_tool_calls=2,
    )
    assert reply.budget_truncated is True
    assert reply.tool_calls  # unexecuted calls stay visible


def test_complete_with_tools_no_truncation_flag_on_clean_finish():
    """D-V-1: a turn that finishes inside the budget is not flagged."""
    from tailproof.ai import AssistantReply, ToolCall

    class _OneToolThenDone:
        name = "one-tool"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                return AssistantReply(
                    text="",
                    tool_calls=[ToolCall("t", {})],
                    provider=self.name,
                )
            return AssistantReply(
                text="done", tool_calls=[], provider=self.name
            )

    provider = _OneToolThenDone()
    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "hi"}],
        tools=[],
        execute_tool=lambda call: {},
        max_tool_calls=2,
    )
    assert reply.budget_truncated is False
    assert reply.text == "done"


def test_complete_with_tools_allows_more_than_two_tool_calls():
    # G1 (autonomous-agent spec): the old fixed two-round cap cut
    # off a follow-up needing three tools. A budget of 6 lets a
    # three-tool turn complete.
    from tailproof.ai import AssistantReply, ToolCall

    wanted = ["get_market_overview", "get_liquidity_observations", "get_evidence"]
    calls: list[str] = []

    class _ThreeTools:
        name = "three-tools"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls <= len(wanted):
                return AssistantReply(
                    text="",
                    tool_calls=[ToolCall(wanted[self.calls - 1], {})],
                    provider=self.name,
                )
            return AssistantReply(
                text="done", tool_calls=[], provider=self.name
            )

    provider = _ThreeTools()
    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "hi"}],
        tools=[],
        execute_tool=lambda call: calls.append(call.name) or {},
    )
    assert calls == wanted
    assert reply.text == "done"
    assert not reply.tool_calls


def test_complete_with_tools_never_exceeds_budget_in_one_round():
    # A round returning more calls than the remaining budget is
    # skipped whole: no tool call is left without its result.
    from tailproof.ai import AssistantReply, ToolCall

    executed: list[str] = []

    class _Greedy:
        name = "greedy"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                return AssistantReply(
                    text="",
                    tool_calls=[ToolCall("a", {}), ToolCall("b", {}), ToolCall("c", {})],
                    provider=self.name,
                )
            return AssistantReply(text="done", tool_calls=[], provider=self.name)

    provider = _Greedy()
    reply = complete_with_tools(
        provider,
        [{"role": "user", "content": "hi"}],
        tools=[],
        execute_tool=lambda call: executed.append(call.name) or {},
        max_tool_calls=2,
    )
    # The 3-call round does not fit the budget of 2, so nothing
    # executes and the loop ends with the unexecuted reply.
    assert executed == []
    assert provider.calls == 1
    assert reply.tool_calls


# -- HTTP 429: fail fast, never sleep (Gap 2, 9 Dec 2026) ------------------
# The provider used to retry once after Retry-After (+2s, capped
# 30s). That retry was the follow-up latency gap: a rate-limited
# turn measured 26.5s (one 429, 23s sleep) and 47.2s (two 429s,
# 20s + 23s sleeps) against the <5s target, the sleeps 87–94% of
# the turn. Its premise (4 Dec 2026: round 2 routinely 429d even
# in isolation, round 1 1,955 + round 2 6,537 tokens over the
# 8,000/min budget) is obsolete: the 6 Dec per-turn budget keeps
# one turn at ~5,400–6,300 actual tokens, inside 8,000 alone.
# The 429s that remain are cross-turn accumulation (two turns
# ≈ 12,000 tokens in one rolling minute), which no in-turn wait
# can fix — so a 429 raises at once and the caller degrades to
# the deterministic fallback, which answers the same
# stored-evidence question from the report in ~10ms.

def _rate_limited(retry_after: str | None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    raise urllib.error.HTTPError(
        "https://api.groq.com/openai/v1/chat/completions",
        429,
        "Too Many Requests",
        headers,
        io.BytesIO(b'{"error": {"message": "Rate limit reached"}}'),
    )


def test_429_raises_immediately_without_retrying(monkeypatch, no_keys):
    from tailproof.ai import LLMError

    calls = {"n": 0, "slept": []}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        _rate_limited("0")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr(
        "tailproof.ai.providers.time.sleep",
        lambda seconds: calls["slept"].append(seconds),
    )
    with pytest.raises(LLMError, match="HTTP 429"):
        GroqProvider(api_key="fake-key").complete(
            [{"role": "user", "content": "Is the volume unusual?"}]
        )
    assert calls["n"] == 1  # no retry attempt
    assert calls["slept"] == []  # no wait slept out


def test_429_without_retry_after_raises_immediately(monkeypatch, no_keys):
    from tailproof.ai import LLMError

    calls = {"n": 0, "slept": []}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        _rate_limited(None)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr(
        "tailproof.ai.providers.time.sleep",
        lambda seconds: calls["slept"].append(seconds),
    )
    with pytest.raises(LLMError, match="HTTP 429"):
        GroqProvider(api_key="fake-key").complete(
            [{"role": "user", "content": "Is the volume unusual?"}]
        )
    assert calls["n"] == 1
    assert calls["slept"] == []


def test_429_with_long_retry_after_raises_immediately(monkeypatch, no_keys):
    """The observed live case: Retry-After 21s must not be slept out.

    On base this slept 23s (21 + 2s margin) and then retried; the
    turn took 26.5s for one 429. With the fix the first 429 raises
    at once: one attempt, no sleep, and the caller falls back.
    """
    from tailproof.ai import LLMError

    calls = {"n": 0, "slept": []}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        _rate_limited("21")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr(
        "tailproof.ai.providers.time.sleep",
        lambda seconds: calls["slept"].append(seconds),
    )
    with pytest.raises(LLMError, match="HTTP 429"):
        GroqProvider(api_key="fake-key").complete(
            [{"role": "user", "content": "Is the volume unusual?"}]
        )
    assert calls["n"] == 1
    assert calls["slept"] == []
