"""``/health`` no-live-cost mode (E2, 3 Dec 2026).

Default: ``/health`` NEVER triggers a live CoinGecko ``/key`` call.
Usage comes from the existing usage cache when a fresh value is
present; otherwise ``coingecko`` reports unavailable — never a
faked number, never a live call. The live read is re-enabled only
with ``TAILPROOF_HEALTH_LIVE_USAGE=1``
(``BackendConfig.health_live_usage``).

These tests prove the zero-live-call property directly: the live
function is replaced with a stub that raises if invoked, so any
live call fails the test outright. No test here calls the live
endpoint. The D-30 store/database reporting is asserted alongside
so the mode change cannot silently drop it.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend import engine as engine_module
from backend.config import BackendConfig, load_backend_config
from backend.main import create_app
from backend.store import MemoryStore


def _config(tmp_path, health_live_usage: bool = False) -> BackendConfig:
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        health_live_usage=health_live_usage,
    )


@pytest.fixture(autouse=True)
def _reset_usage_cache():
    # The usage cache is process-global; reset between tests so one
    # test's seeded value cannot leak into the next.
    engine_module._key_cache["at"] = 0.0
    engine_module._key_cache["value"] = None
    yield
    engine_module._key_cache["at"] = 0.0
    engine_module._key_cache["value"] = None


@pytest.fixture()
def _never_live(monkeypatch):
    """Replace the live usage reader with a stub that fails if called."""

    def _raise_if_called(config):
        raise AssertionError("live CoinGecko /key call from /health")

    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live", _raise_if_called
    )


def _client(tmp_path, health_live_usage: bool = False) -> TestClient:
    app = create_app(
        config=_config(tmp_path, health_live_usage),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )
    return TestClient(app)


def test_default_health_makes_no_live_call_and_reports_unavailable(
    tmp_path, _never_live
):
    resp = _client(tmp_path).get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["coingecko"] == {
        "status": "unavailable",
        "used": None,
        "limit": 500000,
    }
    # D-30 reporting intact on the default path.
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}


def test_default_health_reports_fresh_cached_usage_without_live_call(
    tmp_path, _never_live
):
    # A fresh value already in the cache (e.g. from an earlier live
    # call elsewhere) is reported as-is — still zero live calls.
    engine_module._key_cache["at"] = time.monotonic()
    engine_module._key_cache["value"] = {"used": 5654, "limit": 500000}
    resp = _client(tmp_path).get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["coingecko"] == {
        "status": "cached", "used": 5654, "limit": 500000,
    }
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}


def test_default_health_ignores_stale_cached_usage(tmp_path, _never_live):
    # A value older than the cache TTL is not current: report
    # unavailable rather than present an old monthly total as live.
    engine_module._key_cache["at"] = (
        time.monotonic() - engine_module._KEY_CACHE_TTL_S - 1
    )
    engine_module._key_cache["value"] = {"used": 5654, "limit": 500000}
    resp = _client(tmp_path).get("/health")
    assert resp.status_code == 200
    assert resp.json()["coingecko"] == {
        "status": "unavailable",
        "used": None,
        "limit": 500000,
    }


def test_opt_in_health_calls_live_and_reports_its_value(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    resp = _client(tmp_path, health_live_usage=True).get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["coingecko"] == {
        "status": "live", "used": 4723, "limit": 500000,
    }
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}


def test_opt_in_health_reports_unavailable_when_live_lookup_fails(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live", lambda config: None
    )
    resp = _client(tmp_path, health_live_usage=True).get("/health")
    assert resp.status_code == 200
    assert resp.json()["coingecko"] == {
        "status": "unavailable",
        "used": None,
        "limit": 500000,
    }


def test_opt_in_health_ignores_cache_and_calls_live(
    tmp_path, monkeypatch
):
    # Opt-in reads live even when a fresh cached value exists: the
    # live function itself decides cache vs fetch.
    calls = []
    engine_module._key_cache["at"] = time.monotonic()
    engine_module._key_cache["value"] = {"used": 1111, "limit": 500000}

    def _live(config):
        calls.append(config)
        return {"used": 2222, "limit": 500000}

    monkeypatch.setattr("backend.main.get_coingecko_usage_live", _live)
    resp = _client(tmp_path, health_live_usage=True).get("/health")
    assert resp.status_code == 200
    assert resp.json()["coingecko"] == {
        "status": "live", "used": 2222, "limit": 500000,
    }
    assert len(calls) == 1


def test_env_var_enables_live_usage(monkeypatch, tmp_path):
    monkeypatch.setenv("TAILPROOF_HEALTH_LIVE_USAGE", "1")
    assert load_backend_config().health_live_usage is True


def test_env_var_defaults_to_no_live_usage(monkeypatch):
    monkeypatch.delenv("TAILPROOF_HEALTH_LIVE_USAGE", raising=False)
    assert load_backend_config().health_live_usage is False


@pytest.mark.parametrize("value", ["0", "yes", "true", ""])
def test_env_var_other_values_keep_live_usage_off(monkeypatch, value):
    monkeypatch.setenv("TAILPROOF_HEALTH_LIVE_USAGE", value)
    assert load_backend_config().health_live_usage is False
