"""Tests for structured Groq/provider failure detail capture.

9 Dec 2026: when a Groq call fails, the provider layer must
capture the underlying error detail — HTTP status when the
provider answered with one, error type, truncated body,
timestamp — where a later investigation can read it: on the
raised exception, in the bounded recent-errors ring, and on the
usage entry surfaced by GET /api/llm/health.

No live LLM call is made anywhere in this file: ``urlopen`` is
monkeypatched to raise or return canned failures.
"""

from __future__ import annotations

import io
import json
import urllib.error
from datetime import datetime

import pytest

from tailproof.ai.providers import (
    GroqProvider,
    _sanitize_detail,
    get_last_provider_error,
    get_recent_provider_errors,
    get_usage_snapshot,
    reset_provider_errors,
    reset_usage,
)

FAKE_KEY = "sk-test-fake-key-do-not-use"
# Deliberately NOT sk-prefixed: the sk- pattern would redact it
# regardless, masking gaps in the api_key pattern (D4, 9 Dec 2026).
FAKE_API_KEY = "d4-test-api-key-99887766"


class _FakeResponse:
    def __init__(self, payload, status: int = 200):
        if isinstance(payload, bytes):
            self._body = payload
        else:
            self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "GEMINI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    reset_usage()
    reset_provider_errors()


@pytest.fixture
def no_keys(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)


def _fail_complete(monkeypatch, fake_urlopen):
    """Drive one Groq complete() into failure; return the error."""
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(Exception) as excinfo:
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    return excinfo.value


def _http_error(status: int, body: bytes):
    def _raise(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, status, "Error", {}, io.BytesIO(body)
        )

    return _raise


def test_429_captures_status_type_body_and_timestamp(monkeypatch, no_keys):
    err = _fail_complete(
        monkeypatch,
        _http_error(
            429,
            b'{"error": {"message": "Rate limit reached for model", '
            b'"type": "rate_limit_error"}}',
        ),
    )
    assert "429" in str(err)
    detail = getattr(err, "provider_error_detail", None)
    assert detail is not None
    assert detail["provider"] == "groq"
    assert detail["status"] == 429
    assert detail["error_type"] == "HTTPError"
    assert "Rate limit reached" in detail["message"]
    assert len(detail["message"]) <= 500
    # Timestamp is a parseable ISO-8601 instant.
    datetime.fromisoformat(detail["at"])
    # Same detail is readable afterwards: latest-per-provider,
    # ring, and the usage entry surfaced by /api/llm/health.
    assert get_last_provider_error("groq") == detail
    assert get_recent_provider_errors("groq") == [detail]
    assert get_usage_snapshot()["groq"]["last_error_detail"] == detail
    assert FAKE_KEY not in json.dumps(detail)


def test_500_body_truncated_to_500_chars(monkeypatch, no_keys):
    err = _fail_complete(
        monkeypatch, _http_error(500, b"x" * 800)
    )
    detail = err.provider_error_detail
    assert detail["status"] == 500
    assert detail["error_type"] == "HTTPError"
    assert len(detail["message"]) == 500
    assert detail["message"] == "x" * 500


def test_timeout_captures_error_type_without_status(monkeypatch, no_keys):
    def _raise(request, timeout=None):
        raise TimeoutError("timed out")

    err = _fail_complete(monkeypatch, _raise)
    detail = err.provider_error_detail
    assert detail["provider"] == "groq"
    assert detail["status"] is None
    assert detail["error_type"] == "TimeoutError"
    assert "timed out" in detail["message"]
    datetime.fromisoformat(detail["at"])


def test_connection_error_captures_error_type(monkeypatch, no_keys):
    def _raise(request, timeout=None):
        raise urllib.error.URLError("[Errno 111] Connection refused")

    err = _fail_complete(monkeypatch, _raise)
    detail = err.provider_error_detail
    assert detail["status"] is None
    assert detail["error_type"] == "URLError"
    assert "Connection refused" in detail["message"]


def test_200_error_payload_captured(monkeypatch, no_keys):
    # The prod-verify shape: the API answers 200 with an error
    # payload, and the fallback fires with no underlying detail.
    # The payload must now be captured, not dropped.
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(
            {
                "error": {
                    "message": "The model is overloaded",
                    "type": "server_error",
                }
            }
        ),
    )
    with pytest.raises(Exception) as excinfo:
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    detail = excinfo.value.provider_error_detail
    assert detail["status"] is None
    assert detail["error_type"] == "ProviderError"
    assert "The model is overloaded" in detail["message"]


def test_200_non_json_body_captured(monkeypatch, no_keys):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(b"not json at all"),
    )
    with pytest.raises(Exception) as excinfo:
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    assert "non-JSON" in str(excinfo.value)
    detail = excinfo.value.provider_error_detail
    assert detail["error_type"] == "NonJSONResponse"
    assert "not json at all" in detail["message"]


def test_200_no_choices_body_captured(monkeypatch, no_keys):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(
            {"choices": [], "usage": {}}
        ),
    )
    with pytest.raises(Exception) as excinfo:
        GroqProvider(api_key=FAKE_KEY).complete(
            [{"role": "user", "content": "hi"}]
        )
    assert "no choices" in str(excinfo.value)
    detail = excinfo.value.provider_error_detail
    assert detail["error_type"] == "NoChoices"
    assert "choices" in detail["message"]


def test_captured_detail_never_contains_secrets(
    monkeypatch, no_keys, caplog
):
    # A misbehaving proxy echoing an Authorization header or a
    # key value in the error body must not leak it into the
    # captured detail — or into the server log line.
    body = (
        b'{"error": "auth failed for Bearer ' + FAKE_KEY.encode() +
        b' and \\"api_key\\": \\"' + FAKE_KEY.encode() + b'\\"}'
    )
    err = _fail_complete(monkeypatch, _http_error(500, body))
    detail = err.provider_error_detail
    assert FAKE_KEY not in json.dumps(detail)
    assert "Bearer " + FAKE_KEY not in detail["message"]
    assert "[REDACTED]" in detail["message"]
    assert FAKE_KEY not in caplog.text


def test_sanitize_detail_redacts_api_key_forms():
    """D4 (9 Dec 2026): the shared sanitiser's api_key pattern
    required ':' or '=' and allowed no backslash before quotes,
    so a space-separated ``api_key "value"`` in free text and a
    backslash-escaped ``\\"api_key\\": \\"value\\"`` leaked
    verbatim. Both forms must redact now — as must every form
    that already did, so the widened pattern cannot regress
    them. The secret is deliberately not sk-prefixed: the sk-
    pattern would redact it regardless and mask the gap."""
    forms = [
        '"api_key": "VALUE"',
        "api_key=VALUE",
        'api_key="VALUE"',
        "api_key: VALUE",
        "'api_key': 'VALUE'",
        'api_key "VALUE"',
        '\\"api_key\\": \\"VALUE\\"',
        "api-key: VALUE",
    ]
    for text in forms:
        rendered = text.replace("VALUE", FAKE_API_KEY)
        cleaned = _sanitize_detail(rendered)
        assert FAKE_API_KEY not in cleaned, text
        assert "[REDACTED]" in cleaned, text


def test_200_error_payload_with_nested_api_key_redacted(
    monkeypatch, no_keys, caplog
):
    """D4 (9 Dec 2026): the systematic escaped form. When a 200
    error payload's message itself contains ``"api_key":
    "value"``, _parse_json_response re-serialises the error
    object with json.dumps, so the value always arrives in the
    detail message backslash-escaped — the old pattern could
    never fire on it. The secret must appear nowhere: detail,
    ring, usage snapshot, or the ``provider call failed`` log
    line."""
    import logging

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(
            {
                "error": {
                    "message": (
                        'bad key; "api_key": "' + FAKE_API_KEY + '"'
                    ),
                    "type": "auth_error",
                }
            }
        ),
    )
    with caplog.at_level(logging.WARNING, logger="tailproof.ai.providers"):
        with pytest.raises(Exception) as excinfo:
            GroqProvider(api_key=FAKE_KEY).complete(
                [{"role": "user", "content": "hi"}]
            )
    detail = excinfo.value.provider_error_detail
    assert detail["error_type"] == "ProviderError"
    assert FAKE_API_KEY not in json.dumps(detail)
    assert "[REDACTED]" in detail["message"]
    assert FAKE_API_KEY not in json.dumps(get_recent_provider_errors())
    assert FAKE_API_KEY not in json.dumps(get_usage_snapshot())
    assert FAKE_API_KEY not in caplog.text


def test_recent_errors_ring_is_bounded(monkeypatch, no_keys):
    for i in range(25):
        _fail_complete(
            monkeypatch,
            _http_error(500, f"failure {i}".encode()),
        )
    recent = get_recent_provider_errors()
    assert len(recent) == 20
    assert "failure 5" in recent[0]["message"]
    assert "failure 24" in recent[-1]["message"]
    # Per-provider filter: nothing was ever recorded for
    # OpenRouter in this test.
    assert get_recent_provider_errors("openrouter") == []
    assert get_last_provider_error("openrouter") is None


def test_reset_provider_errors_clears_ring(monkeypatch, no_keys):
    _fail_complete(monkeypatch, _http_error(500, b"boom"))
    assert get_recent_provider_errors("groq") != []
    reset_provider_errors()
    assert get_recent_provider_errors() == []
    assert get_last_provider_error("groq") is None


def test_usage_snapshot_copy_protects_last_error_detail(
    monkeypatch, no_keys
):
    _fail_complete(
        monkeypatch,
        _http_error(
            429, b'{"error": "Rate limit reached"}'
        ),
    )
    snapshot = get_usage_snapshot()
    assert snapshot["groq"]["last_error_detail"]["status"] == 429
    snapshot["groq"]["last_error_detail"]["status"] = 999
    assert get_usage_snapshot()["groq"]["last_error_detail"]["status"] == 429


def test_health_check_transport_error_captured(monkeypatch, no_keys):
    """D3 (9 Dec 2026): a transport failure on the /models health
    probe used to raise a bare LLMError with no capture — the ring
    stayed empty and the health payload carried no detail. The
    failure is now captured like the chat path's transport
    failures."""
    from tailproof.ai.providers import (
        _get_json,
        check_provider_health,
    )

    def _raise(request, timeout=None):
        raise urllib.error.URLError("[Errno 111] Connection refused")

    monkeypatch.setattr("urllib.request.urlopen", _raise)
    with pytest.raises(Exception) as excinfo:
        _get_json(
            "https://api.groq.com/openai/v1/models",
            {"Authorization": "Bearer x"},
            provider="groq",
        )
    detail = excinfo.value.provider_error_detail
    assert detail["provider"] == "groq"
    assert detail["status"] is None
    assert detail["error_type"] == "URLError"
    assert "Connection refused" in detail["message"]
    datetime.fromisoformat(detail["at"])
    assert get_last_provider_error("groq") == detail
    assert get_usage_snapshot()["groq"]["last_error_detail"] == detail
    # Same failure through the health-check entry point: the
    # probe reports not-ok, and the capture survives it.
    result = check_provider_health(GroqProvider(api_key=FAKE_KEY))
    assert result["ok"] is False
    assert result["error"] is not None
    assert "Connection refused" in result["error"]
    assert get_recent_provider_errors("groq") != []
    assert (
        get_last_provider_error("groq")["error_type"] == "URLError"
    )


def test_usage_last_error_redacts_secrets(monkeypatch, no_keys):
    """D2 (9 Dec 2026): usage ``last_error`` was the pre-existing
    raw exception string surfaced on /api/llm/health — a
    secret-bearing body reached the health payload through it
    even though the new ``last_error_detail`` beside it was
    clean. It is sanitised with the same helper now."""
    body = (
        b'{"error": "auth failed for Bearer ' + FAKE_KEY.encode() +
        b' and \\"api_key\\": \\"' + FAKE_KEY.encode() + b'\\"}'
    )
    _fail_complete(monkeypatch, _http_error(500, body))
    last_error = get_usage_snapshot()["groq"]["last_error"]
    assert last_error is not None
    assert FAKE_KEY not in last_error
    assert "Bearer " + FAKE_KEY not in last_error
    assert "[REDACTED]" in last_error
