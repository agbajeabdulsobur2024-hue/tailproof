"""Tests for the Telegram budget adapter (circuit-breaker seam).

The adapter wraps the Tier 1 contract exactly:
``check_coingecko_budget(config)`` and
``check_caller_rate(caller_key, limit_per_hour)`` from
``backend.circuit_breaker``. Absence is simulated by patching the
adapter's loader (the real Tier 1 module exists in the shared
working tree); when it is absent, the budget is unknown and the
worker must refuse rather than guess.
"""

from __future__ import annotations

import pytest

from backend.config import load_backend_config
from backend.telegram import budget
from backend.telegram.budget import (
    COINGECKO_CALLS_PER_INVESTIGATION,
    COINGECKO_MONTHLY_LIMIT,
    TELEGRAM_INVESTIGATIONS_PER_HOUR,
    check_chat_rate,
    check_global_budget,
    gate_investigation,
    reset_fallback_rate_limits,
)

# The real loader, captured before the autouse fixture patches it.
_REAL_LOADER = budget._load_circuit_breaker


class FakeBreaker:
    """Fake circuit-breaker with the exact Tier 1 contract."""

    def __init__(self, *, budget_allowed=True, rate_allowed=True):
        self.budget_allowed = budget_allowed
        self.rate_allowed = rate_allowed
        self.rate_calls: list[tuple[str, int]] = []

    def check_coingecko_budget(self, config):
        return {
            "allowed": self.budget_allowed,
            "used": 4206,
            "limit": 500_000,
            "reason": "ok" if self.budget_allowed else "limit_reached",
        }

    def check_caller_rate(self, caller_key, limit_per_hour):
        self.rate_calls.append((caller_key, limit_per_hour))
        return {
            "allowed": self.rate_allowed,
            "retry_after_s": 0 if self.rate_allowed else 1800,
        }


@pytest.fixture(autouse=True)
def _no_breaker(monkeypatch):
    """Every test starts with no circuit-breaker module available.

    Simulated by patching the loader (the real Tier 1 module
    exists in the shared working tree, so deleting the
    ``sys.modules`` entry alone would not simulate absence).
    """
    monkeypatch.setattr(budget, "_load_circuit_breaker", lambda: None)
    reset_fallback_rate_limits()
    yield
    reset_fallback_rate_limits()


def _install(monkeypatch, breaker):
    monkeypatch.setattr(budget, "_load_circuit_breaker", lambda: breaker)
    return breaker


def test_per_chat_limit_number_and_budget_math():
    # Decision recorded in the register: 3 investigations/hour/chat.
    assert TELEGRAM_INVESTIGATIONS_PER_HOUR == 3
    assert COINGECKO_CALLS_PER_INVESTIGATION == 15
    # One chat, sustained 24/7 at the limit: 3 x 15 x 24 x 30.
    worst_case_month = (
        TELEGRAM_INVESTIGATIONS_PER_HOUR
        * COINGECKO_CALLS_PER_INVESTIGATION
        * 24
        * 30
    )
    assert worst_case_month == 32_400
    assert worst_case_month / COINGECKO_MONTHLY_LIMIT < 0.07


def test_global_budget_delegates_to_circuit_breaker(monkeypatch):
    breaker = _install(monkeypatch, FakeBreaker())
    result = check_global_budget(config=None)
    assert result == {
        "allowed": True,
        "used": 4206,
        "limit": 500_000,
        "reason": "ok",
    }
    breaker.budget_allowed = False
    result = check_global_budget(config=None)
    assert result["allowed"] is False
    assert result["reason"] == "limit_reached"


def test_global_budget_unknown_when_module_absent():
    result = check_global_budget(config=None)
    assert result["allowed"] is False
    assert result["used"] is None
    assert result["limit"] == COINGECKO_MONTHLY_LIMIT
    assert result["reason"] == "budget_unavailable"


def test_global_budget_unknown_usage_refused_even_when_breaker_allows(monkeypatch):
    # The Tier 1 breaker ALLOWS on unknown usage (no fresh cached
    # total); the Telegram adapter refuses — Telegram is an
    # unauthenticated surface and must not spend blind.
    class UnknownUsageBreaker:
        def check_coingecko_budget(self, config):
            return {
                "allowed": True,
                "used": None,
                "limit": 500_000,
                "reason": "usage unknown",
            }

        def check_caller_rate(self, caller_key, limit_per_hour):
            return {"allowed": True, "retry_after_s": 0}

    _install(monkeypatch, UnknownUsageBreaker())
    result = check_global_budget(config=None)
    assert result["allowed"] is False
    assert result["used"] is None
    assert result["reason"] == "budget_unavailable"


def test_chat_rate_delegates_with_telegram_caller_key(monkeypatch):
    breaker = _install(monkeypatch, FakeBreaker())
    result = check_chat_rate(111)
    assert result == {"allowed": True, "retry_after_s": 0}
    assert breaker.rate_calls == [
        ("telegram:111", TELEGRAM_INVESTIGATIONS_PER_HOUR)
    ]


def test_chat_rate_fallback_limits_per_chat():
    # No circuit-breaker module: the in-memory sliding window
    # enforces the same contract (3/hour per chat).
    for _ in range(TELEGRAM_INVESTIGATIONS_PER_HOUR):
        assert check_chat_rate(111)["allowed"] is True
    denied = check_chat_rate(111)
    assert denied["allowed"] is False
    assert denied["retry_after_s"] > 0
    # A different chat is unaffected.
    assert check_chat_rate(222)["allowed"] is True


def test_gate_allows_when_budget_and_rate_allow(monkeypatch):
    _install(monkeypatch, FakeBreaker())
    allowed, refusal = gate_investigation(111, config=None)
    assert allowed is True
    assert refusal is None


def test_gate_refuses_plainly_when_budget_unknown():
    allowed, refusal = gate_investigation(111, config=None)
    assert allowed is False
    assert "budget is unavailable" in refusal
    assert "monthly allowance" in refusal


def test_gate_refuses_plainly_when_budget_exceeded(monkeypatch):
    _install(monkeypatch, FakeBreaker(budget_allowed=False))
    allowed, refusal = gate_investigation(111, config=None)
    assert allowed is False
    assert "monthly allowance" in refusal


def test_gate_refuses_plainly_when_rate_exceeded(monkeypatch):
    _install(monkeypatch, FakeBreaker(rate_allowed=False))
    allowed, refusal = gate_investigation(111, config=None)
    assert allowed is False
    assert "3 per hour" in refusal
    assert "try again" in refusal


def test_adapter_delegates_to_real_circuit_breaker(monkeypatch):
    # No loader patching: the real Tier 1 module present in the
    # tree. A unique chat id keeps the shared in-memory rate state
    # from leaking between tests. Branch-self-contained: on a tree
    # without the Tier 1 module (this branch alone) the delegation
    # cannot be exercised here — it is covered by the combined-tree
    # conformance test instead.
    import uuid

    pytest.importorskip("backend.circuit_breaker")

    from backend import circuit_breaker

    monkeypatch.setattr(budget, "_load_circuit_breaker", _REAL_LOADER)
    chat_id = uuid.uuid4().int % 10**12
    try:
        for _ in range(TELEGRAM_INVESTIGATIONS_PER_HOUR):
            assert check_chat_rate(chat_id)["allowed"] is True
        assert check_chat_rate(chat_id)["allowed"] is False
        result = check_global_budget(config=None)
        assert set(result) == {"allowed", "used", "limit", "reason"}
        if result["used"] is None:
            assert result["allowed"] is False
    finally:
        circuit_breaker.reset_rate_limits()
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert load_backend_config().telegram_bot_token_configured is False
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "secret-value")
    config = load_backend_config()
    assert config.telegram_bot_token_configured is True
    # The value itself is never on the config object.
    assert not hasattr(config, "telegram_bot_token")
