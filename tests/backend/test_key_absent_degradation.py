"""Key-absent degradation (11 Dec 2026 live defect).

Founder renamed ``COINGECKO_API_KEY`` away on Railway; the API was
unreachable for 509 s and the monitor worker never recovered.
Root causes proven locally before the fix:

1. ``/health`` with live usage on called ``key_info()`` through
   the helper transport (selected when the key is absent; the
   helper script does not exist in the Railway image). The
   missing-helper failure was retryable, so one probe blocked
   ~32.4 s over 6 attempts with backoff — past the Railway
   healthcheck, external probes (15 s) and the monitor worker's
   30 s health timeout. The deployment never became reachable.
2. The monitor worker exited on the startup health-check failure
   (a bare ``TimeoutError``, not even the ``BackendError`` it
   caught) into a platform restart loop that never recovered.

Required behaviour pinned here: key absent = degraded-but-serving.
``/health`` answers promptly with the key reported not configured
and usage unavailable (live mode) or honestly labelled
snapshot/stale (cached mode); stored records serve; new
investigations degrade honestly; the worker waits out an
unreachable API with capped backoff and ticks again when it
returns. Zero live provider calls: every transport is scripted.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import backend.engine as engine_mod
import backend.monitor_worker as monitor_worker_mod
from backend.circuit_breaker import check_coingecko_budget
from backend.config import load_backend_config
from backend.engine import (
    HEALTH_USAGE_TIMEOUT_S,
    USAGE_SNAPSHOT_FRESHNESS_S,
    get_coingecko_usage_live,
)
from backend.main import create_app
from backend.monitor_worker import MonitorWorker
from backend.store import MemoryStore, new_investigation
from backend.telegram.worker import (
    BackendClient,
    BackendError,
    wait_for_backend,
)
from tailproof.providers.coingecko.client import CoinGeckoClient, build_client
from tailproof.providers.coingecko.errors import TransportUnavailableError
from tailproof.providers.coingecko.transport import HelperTransport
from test_api import JOB_MINT, _poll_completed, _test_config
from test_ws7_gap46_degraded_mode import _discovery_rpc

MISSING_HELPER = "/nonexistent/custom.coingecko/bin/coingecko.py"


def _missing_helper_client(**kwargs) -> CoinGeckoClient:
    """Real client over the Railway condition: helper path absent."""
    return CoinGeckoClient(
        HelperTransport(helper_path=MISSING_HELPER), **kwargs
    )


def _write_snapshot(tmp_path, *, age_s: float, used: int = 4723) -> None:
    observed = (
        datetime.now(timezone.utc) - timedelta(seconds=age_s)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    (tmp_path / "coingecko_usage_snapshot.json").write_text(json.dumps({
        "used": used, "limit": 500000, "observed_at": observed,
    }))


# -- transport / client fail-fast --------------------------------------------


def test_missing_helper_fails_fast_single_attempt():
    """No retry chain: one attempt, well under a second (was
    ~32.4 s over 6 attempts before the fix)."""
    client = _missing_helper_client()
    started = time.monotonic()
    with pytest.raises(TransportUnavailableError):
        client.key_info()
    assert time.monotonic() - started < 2.0
    assert client.calls_made == 1


def test_build_client_key_absent_selects_helper_with_timeout(
    monkeypatch,
):
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    seen = {}

    def _helper(**kwargs):
        seen.update(kwargs)
        return HelperTransport(helper_path=MISSING_HELPER, **kwargs)

    monkeypatch.setattr(
        "tailproof.providers.coingecko.client.HelperTransport", _helper
    )
    client = build_client(timeout=HEALTH_USAGE_TIMEOUT_S, max_retries=0)
    assert seen == {"timeout": HEALTH_USAGE_TIMEOUT_S}
    assert client.max_retries == 0
    with pytest.raises(TransportUnavailableError):
        client.key_info()
    assert client.calls_made == 1


@pytest.mark.parametrize("value", [None, "", "   "])
def test_blank_or_absent_key_reports_not_configured(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    else:
        monkeypatch.setenv("COINGECKO_API_KEY", value)
    assert load_backend_config().coingecko_key_configured is False


# -- /health promptness -------------------------------------------------------


def test_health_live_usage_key_absent_answers_promptly_unavailable(
    tmp_path, monkeypatch,
):
    """The 11 Dec probe: live-usage /health, key absent, helper
    absent. Prompt 200, key not configured, usage unavailable —
    and the failure is cached so the next probe makes no new
    provider attempt."""
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    builds = []

    def _build(**kwargs):
        builds.append(kwargs)
        return _missing_helper_client(
            max_retries=kwargs.get("max_retries", 5)
        )

    monkeypatch.setattr(engine_mod, "build_client", _build)
    store = MemoryStore()
    stored = new_investigation(JOB_MINT, None)
    stored.update({
        "status": "completed",
        "verdict": "INSUFFICIENT EVIDENCE",
        "report": {"mint": JOB_MINT, "verdict": "INSUFFICIENT EVIDENCE"},
    })
    store.save_investigation(stored)
    app = create_app(
        config=_test_config(tmp_path, health_live_usage=True),
        store=store,
        engine_runner=lambda m, p: {},
    )
    client = TestClient(app)

    started = time.monotonic()
    resp = client.get("/health")
    elapsed = time.monotonic() - started
    assert resp.status_code == 200
    assert elapsed < 2.0
    body = resp.json()
    assert body["status"] == "ok"
    assert body["deployment"]["coingecko_key_configured"] is False
    assert body["coingecko"] == {
        "status": "unavailable", "used": None, "limit": 500000,
    }
    # The live read was bounded: single attempt, short timeout.
    assert builds == [{
        "accounting_path": None,
        "timeout": HEALTH_USAGE_TIMEOUT_S,
        "max_retries": 0,
    }]

    # Second probe inside the TTL: cached failure, no new attempt.
    started = time.monotonic()
    assert client.get("/health").status_code == 200
    assert time.monotonic() - started < 2.0
    assert len(builds) == 1

    # Stored records serve while degraded, unrewritten.
    record = client.get(f"/api/investigations/{stored['investigation_id']}")
    assert record.status_code == 200
    assert record.json()["verdict"] == "INSUFFICIENT EVIDENCE"
    assert store.get_investigation(
        stored["investigation_id"]
    )["report"] == stored["report"]


def test_live_usage_failure_recovers_after_ttl(tmp_path, monkeypatch):
    """A cached failure expires: the next read after the TTL
    retries and can succeed (recovery is not stuck unavailable)."""
    attempts = []

    class _Flaky:
        def key_info(self):
            attempts.append(1)
            if len(attempts) == 1:
                raise TransportUnavailableError("helper absent")
            return {
                "current_total_monthly_calls": 6000,
                "monthly_call_credit": 500000,
            }

    monkeypatch.setattr(
        engine_mod, "build_client", lambda **kw: _Flaky()
    )
    config = _test_config(tmp_path, health_live_usage=True)
    assert get_coingecko_usage_live(config) is None
    assert get_coingecko_usage_live(config) is None
    assert len(attempts) == 1  # failure cached
    with engine_mod._key_cache_lock:
        engine_mod._key_cache["at"] -= engine_mod._KEY_CACHE_TTL_S + 1
    value = get_coingecko_usage_live(config)
    assert value["used"] == 6000
    assert len(attempts) == 2


def test_health_fresh_snapshot_labelled_and_breaker_allows(
    tmp_path, monkeypatch,
):
    """Key absent + fresh snapshot: /health labels last-known
    usage ``snapshot`` (never live); the breaker policy is
    unchanged (fresh snapshot = known usage below 90%)."""
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    _write_snapshot(tmp_path, age_s=60)
    app = create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )
    body = TestClient(app).get("/health").json()
    assert body["deployment"]["coingecko_key_configured"] is False
    assert body["coingecko"]["status"] == "snapshot"
    assert body["coingecko"]["used"] == 4723
    assert body["coingecko"]["observed_at"]
    assert check_coingecko_budget(_test_config(tmp_path))["allowed"] is True


def test_health_stale_snapshot_labelled_and_breaker_refuses(
    tmp_path, monkeypatch,
):
    """Key absent + stale snapshot: labelled ``stale``, never
    seeded as live, breaker refuses new spend (unchanged policy)."""
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    _write_snapshot(
        tmp_path, age_s=USAGE_SNAPSHOT_FRESHNESS_S + 60, used=6000,
    )
    app = create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=lambda m, p: {},
    )
    body = TestClient(app).get("/health").json()
    assert body["coingecko"]["status"] == "stale"
    assert body["coingecko"]["used"] == 6000
    budget = check_coingecko_budget(_test_config(tmp_path))
    assert budget["allowed"] is False
    assert "unknown" in budget["reason"].lower()


# -- investigation honesty ----------------------------------------------------


def test_investigation_key_absent_degrades_honestly_and_promptly(
    tmp_path, monkeypatch,
):
    """Fresh-snapshot branch: the breaker allows the run, every
    CoinGecko attempt fails fast at the missing helper, and the
    investigation completes degraded on Solana evidence with
    INSUFFICIENT EVIDENCE — promptly, no invented conclusion."""
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    rpc, _ = _discovery_rpc()
    monkeypatch.setattr(
        engine_mod, "load_config",
        lambda: SimpleNamespace(
            solana_rpc_url="https://example.invalid"
        ),
    )
    monkeypatch.setattr(
        engine_mod, "build_client",
        lambda **kw: _missing_helper_client(),
    )
    monkeypatch.setattr(
        engine_mod, "SolanaRpcClient", lambda url: rpc
    )
    started = time.monotonic()
    result = engine_mod.run_investigation(
        JOB_MINT, None, _test_config(tmp_path)
    )
    assert time.monotonic() - started < 10.0
    assert result["status"] in ("completed", "could_not_run")
    assert result["verdict"] == "INSUFFICIENT EVIDENCE"
    # Attempts happened and failed at transport; none succeeded,
    # and the count is small (no retry multiplication).
    assert 1 <= result["coingecko_calls_this_run"] <= 4
    assert "Powered by CoinGecko" not in result["report_markdown"]


def test_stale_snapshot_investigation_runs_degraded_zero_calls(
    tmp_path, monkeypatch,
):
    """Stale-snapshot branch through the real starter wiring:
    breaker refuses spend, degraded runner serves Solana-only,
    zero CoinGecko calls, INSUFFICIENT EVIDENCE."""
    monkeypatch.delenv("COINGECKO_API_KEY", raising=False)
    _write_snapshot(
        tmp_path, age_s=USAGE_SNAPSHOT_FRESHNESS_S + 60,
    )
    degraded_calls = []

    def _degraded(mint, pool, reason):
        degraded_calls.append(reason)
        return {
            "status": "completed", "pool": pool,
            "verdict": "INSUFFICIENT EVIDENCE",
            "verdict_reason": "Degraded investigation.",
            "report_markdown": "# report",
            "report": {"mint": mint, "verdict": "INSUFFICIENT EVIDENCE"},
            "evidence_entries": [], "coingecko_calls_this_run": 0,
            "degraded_mode": True, "coingecko_block_reason": reason,
            "error": None,
        }

    def _normal(mint, pool):
        raise AssertionError("normal runner must not run on refusal")

    app = create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=_normal,
        degraded_runner=_degraded,
    )
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["degraded_mode"] is True
    assert record["coingecko_calls_this_run"] == 0
    assert record["verdict"] == "INSUFFICIENT EVIDENCE"
    assert len(degraded_calls) == 1


# -- worker survival and recovery ---------------------------------------------


class _ScriptedBackend:
    """health() fails as scripted (incl. bare TimeoutError, the
    11 Dec signature), then answers."""

    def __init__(self, failures):
        self._failures = list(failures)
        self.health_calls = 0

    def health(self):
        self.health_calls += 1
        if self._failures:
            raise self._failures.pop(0)
        return {"status": "ok"}


def test_wait_for_backend_survives_timeouts_with_capped_backoff():
    backend = _ScriptedBackend([
        TimeoutError("timed out"),
        BackendError("backend /health returned 502"),
        OSError("connection reset"),
        TimeoutError("timed out"),
        TimeoutError("timed out"),
        TimeoutError("timed out"),
    ])
    sleeps = []
    assert wait_for_backend(
        backend, sleep_fn=sleeps.append,
        initial_delay_s=2.0, max_delay_s=10.0,
    ) is True
    assert backend.health_calls == 7
    # Bounded backoff: doubling, capped, never unbounded.
    assert sleeps == [2.0, 4.0, 8.0, 10.0, 10.0, 10.0]


def test_wait_for_backend_finite_bound_returns_false():
    backend = _ScriptedBackend([TimeoutError("x")] * 5)
    sleeps = []
    assert wait_for_backend(
        backend, sleep_fn=sleeps.append, max_attempts=3,
    ) is False
    assert backend.health_calls == 3
    assert sleeps == [2.0, 4.0]


def test_backend_client_wraps_read_timeout_as_backend_error(monkeypatch):
    def _timeout(request, timeout=None):
        raise TimeoutError("The read operation timed out")

    monkeypatch.setattr(
        "backend.telegram.worker.urllib.request.urlopen", _timeout
    )
    with pytest.raises(BackendError, match="TimeoutError"):
        BackendClient("http://127.0.0.1:9").health()


def test_monitor_worker_main_recovers_and_ticks(monkeypatch):
    """Unreachable-then-recovering API: main() does not exit, the
    worker starts once health answers and ticks again."""
    backend = _ScriptedBackend([
        TimeoutError("timed out"), TimeoutError("timed out"),
    ])
    ticks = []

    class _Service:
        store = SimpleNamespace(kind="memory")

        def run_due(self):
            ticks.append("run_due")
            return {"enqueued": [], "expired": []}

        def run_next_observation(self, worker_id):
            return None

        def process_pending_follow_ups(self, worker_id):
            return []

        def record_worker_heartbeat(self, *a, **kw):
            ticks.append("heartbeat")

    worker = MonitorWorker(_Service(), sleep_fn=lambda s: None)
    monkeypatch.setattr(
        monitor_worker_mod, "build_monitor_worker",
        lambda **kw: (worker, backend),
    )
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    sleeps = []
    # One tick, then stop: run_forever with stop_after via the
    # real loop would run indefinitely, so cap it here.
    real_run_forever = worker.run_forever
    worker.run_forever = (
        lambda **kw: real_run_forever(stop_after=1, **kw)
    )
    assert monitor_worker_mod.main(_sleep_fn=sleeps.append) == 0
    assert backend.health_calls == 3
    assert sleeps == [2.0, 4.0]
    assert ticks == ["run_due", "heartbeat"]
