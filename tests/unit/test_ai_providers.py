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


# -- HTTP 429 retry (live Groq, 4 Dec 2026) ----------------------------------
# A tool-calling turn sends two large rounds; round 2 routinely
# 429s on the 8,000 TPM free tier even in isolation (round 1 used
# 1,955 tokens, round 2 requested 6,537). The provider retries
# once after Retry-After; a second 429 raises as before.

def _rate_limited(retry_after: str | None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    raise urllib.error.HTTPError(
        "https://api.groq.com/openai/v1/chat/completions",
        429,
        "Too Many Requests",
        headers,
        io.BytesIO(b'{"error": {"message": "Rate limit reached"}}'),
    )


def test_429_retries_once_after_retry_after(monkeypatch, no_keys):
    calls = {"n": 0, "slept": []}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            _rate_limited("0")
        return _FakeResponse(GROQ_REPLY)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr(
        "tailproof.ai.providers.time.sleep",
        lambda seconds: calls["slept"].append(seconds),
    )
    reply = GroqProvider(api_key="fake-key").complete(
        [{"role": "user", "content": "Is the volume unusual?"}]
    )
    assert reply.text == "The volume looks high."
    assert calls["n"] == 2
    assert calls["slept"] == [2.0]  # Retry-After 0 + 2s margin


def test_429_without_retry_after_uses_default_wait(monkeypatch, no_keys):
    calls = {"n": 0, "slept": []}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            _rate_limited(None)
        return _FakeResponse(GROQ_REPLY)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr(
        "tailproof.ai.providers.time.sleep",
        lambda seconds: calls["slept"].append(seconds),
    )
    reply = GroqProvider(api_key="fake-key").complete(
        [{"role": "user", "content": "Is the volume unusual?"}]
    )
    assert reply.text == "The volume looks high."
    assert calls["slept"] == [12.0]  # default 10s + 2s margin


def test_429_twice_raises_after_one_retry(monkeypatch, no_keys):
    from tailproof.ai import LLMError

    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        _rate_limited("0")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr("tailproof.ai.providers.time.sleep", lambda s: None)
    with pytest.raises(LLMError, match="HTTP 429"):
        GroqProvider(api_key="fake-key").complete(
            [{"role": "user", "content": "Is the volume unusual?"}]
        )
    assert calls["n"] == 2  # initial + exactly one retry
