"""Circuit-breaker + per-caller rate limits (Phase E Tier 1, 1.2).

Covers: cached-only CoinGecko budget check (never a live /key
call), the 90%-of-allowance refusal, unknown usage refusing with
an honest reason (founder decision 4 Dec 2026: refuse when usage
is unknown), and the in-memory per-caller sliding window.
"""

from __future__ import annotations

import pytest

from backend import circuit_breaker
from backend.circuit_breaker import (
    check_caller_rate,
    check_coingecko_budget,
    reset_rate_limits,
)
from backend.config import BackendConfig


def _config() -> BackendConfig:
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir="/tmp",
        coingecko_key_configured=False,
        llm_provider_configured=False,
    )


@pytest.fixture(autouse=True)
def _clean_rate_limits():
    reset_rate_limits()
    yield
    reset_rate_limits()


def test_budget_unknown_when_no_fresh_cache(monkeypatch):
    """No cached usage → refused, used None, honest reason.

    The check must not invent a number and must not call live:
    patch the live reader to raise so any live call fails loudly.
    Unknown usage refuses (founder decision 4 Dec 2026) — an
    unknown budget must not become an open tap.
    """
    monkeypatch.setattr(
        "backend.engine.get_coingecko_usage_live",
        lambda config: (_ for _ in ()).throw(
            AssertionError("live /key call from the breaker")
        ),
    )
    # Force the cache empty (fresh process state).
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = None
        _key_cache["at"] = 0.0
    result = check_coingecko_budget(_config())
    assert result == {
        "allowed": False,
        "used": None,
        "limit": 500000,
        "reason": (
            "CoinGecko usage unknown: no fresh cached value "
            "exists and no live read was performed. New spend "
            "is refused until usage is known."
        ),
    }


def test_budget_unknown_when_cached_value_has_no_total():
    """A cached value with no usable total is unknown → refused.

    Same policy as no cache at all (founder decision 4 Dec 2026):
    the breaker must not spend against a total it cannot see.
    """
    from backend.engine import _key_cache, _key_cache_lock
    import time

    with _key_cache_lock:
        _key_cache["value"] = {"used": None, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    try:
        result = check_coingecko_budget(_config())
    finally:
        with _key_cache_lock:
            _key_cache["value"] = None
            _key_cache["at"] = 0.0
    assert result["allowed"] is False
    assert result["used"] is None
    assert result["limit"] == 500000
    assert "unknown" in result["reason"].lower()


def test_budget_allowed_below_ninety_percent(monkeypatch):
    from backend.engine import _KEY_CACHE_TTL_S, _key_cache, _key_cache_lock
    import time

    with _key_cache_lock:
        _key_cache["value"] = {"used": 100000, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    try:
        result = check_coingecko_budget(_config())
    finally:
        with _key_cache_lock:
            _key_cache["value"] = None
            _key_cache["at"] = 0.0
    assert result["allowed"] is True
    assert result["used"] == 100000
    assert result["limit"] == 500000


def test_budget_refused_at_or_above_ninety_percent():
    from backend.engine import _key_cache, _key_cache_lock
    import time

    with _key_cache_lock:
        _key_cache["value"] = {"used": 450000, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    try:
        result = check_coingecko_budget(_config())
    finally:
        with _key_cache_lock:
            _key_cache["value"] = None
            _key_cache["at"] = 0.0
    assert result["allowed"] is False
    assert result["used"] == 450000
    assert "90%" in result["reason"]


def _snapshot_config(tmp_path) -> BackendConfig:
    """Config whose usage snapshot lives under tmp_path."""
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
    )


def _write_snapshot(tmp_path, *, used, limit=500000, age_s=0):
    """A snapshot file as a live /key read would have written it."""
    import json
    from datetime import datetime, timedelta, timezone

    from backend.engine import usage_snapshot_path

    config = _snapshot_config(tmp_path)
    observed = (
        datetime.now(timezone.utc) - timedelta(seconds=age_s)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = usage_snapshot_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "used": used, "limit": limit, "observed_at": observed,
    }))
    return config


def _empty_cache():
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = None
        _key_cache["at"] = 0.0


def test_budget_allows_spend_from_fresh_snapshot_when_cache_empty(
    tmp_path, monkeypatch,
):
    """D-A2: a fresh persisted snapshot re-seeds the breaker when
    the in-memory cache is empty (a fresh deploy whose only live
    read happened after startup). No live /key call is made: the
    live reader is patched to raise, so any live call fails loudly.
    (A–M acceptance run, 6 Dec 2026: the breaker refused spend
    75 s after the last /health live read because the running
    process never re-read the snapshot.)"""
    monkeypatch.setattr(
        "backend.engine.get_coingecko_usage_live",
        lambda config: (_ for _ in ()).throw(
            AssertionError("live /key call from the breaker")
        ),
    )
    config = _write_snapshot(tmp_path, used=6647)
    _empty_cache()
    try:
        result = check_coingecko_budget(config)
    finally:
        _empty_cache()
    assert result["allowed"] is True
    assert result["used"] == 6647
    assert result["limit"] == 500000


def test_budget_still_refuses_when_snapshot_stale(tmp_path):
    """D-A2: a snapshot past the freshness window never seeds —
    the breaker still refuses on unknown usage, exactly as
    before. The re-seed does not weaken the refusal policy."""
    from backend.engine import USAGE_SNAPSHOT_FRESHNESS_S

    config = _write_snapshot(
        tmp_path, used=6000,
        age_s=USAGE_SNAPSHOT_FRESHNESS_S + 60,
    )
    _empty_cache()
    try:
        result = check_coingecko_budget(config)
    finally:
        _empty_cache()
    assert result["allowed"] is False
    assert result["used"] is None
    assert "unknown" in result["reason"].lower()


def test_budget_refuses_fresh_snapshot_at_or_above_threshold(tmp_path):
    """D-A2: spend is refused only when genuinely over the breaker
    threshold — a fresh snapshot at/above 90% still refuses."""
    config = _write_snapshot(tmp_path, used=450000)
    _empty_cache()
    try:
        result = check_coingecko_budget(config)
    finally:
        _empty_cache()
    assert result["allowed"] is False
    assert result["used"] == 450000
    assert "90%" in result["reason"]


def test_caller_rate_allows_up_to_limit_then_refuses():
    for _ in range(3):
        result = check_caller_rate("caller-1", 3)
        assert result == {"allowed": True, "retry_after_s": 0}
    refused = check_caller_rate("caller-1", 3)
    assert refused["allowed"] is False
    assert refused["retry_after_s"] > 0
    # A different caller is unaffected.
    assert check_caller_rate("caller-2", 3)["allowed"] is True


def test_caller_rate_non_positive_limit_refuses():
    assert check_caller_rate("caller-1", 0)["allowed"] is False


def test_caller_rate_retry_after_is_bounded_by_one_hour():
    check_caller_rate("caller-1", 1)
    refused = check_caller_rate("caller-1", 1)
    assert 0 < refused["retry_after_s"] <= 3601
