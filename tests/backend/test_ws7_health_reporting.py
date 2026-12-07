"""WS7 IDs 61/63 — worker/scheduler health reporting (D-WS7F-1/2)
plus the comparison staleness-grammar fix (D-WS7F-3).

The shared monitoring worker writes one heartbeat row per tick
to the shared store; /health exposes it as separate ``worker``
and ``scheduler`` entries. No heartbeat at all reads as
"unknown", never "healthy" — absence of a heartbeat is not
evidence the worker is alive.

Zero live CoinGecko calls: the worker tick here runs over the
scripted fake collector from the WS5/G55 test helpers, and the
/health tests use a MemoryStore with a stub engine runner.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))

from backend.comparison import compute_field_comparisons  # noqa: E402
from backend.config import BackendConfig  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.monitor_service import (  # noqa: E402
    DEFAULT_WORKER_ID,
    MonitorService,
)
from backend.monitor_worker import MonitorWorker  # noqa: E402
from backend.store import MemoryStore  # noqa: E402
from backend.task_service import TaskService  # noqa: E402
from test_comparison import MINT_A, MINT_B, _record  # noqa: E402
from test_g55_monitor_worker import _crossing_service  # noqa: E402
from test_ws5_monitor_service import Clock  # noqa: E402


# -- store round-trip ---------------------------------------------------------


def test_store_worker_heartbeat_round_trip():
    store = MemoryStore()
    assert store.get_worker_heartbeat("monitor-worker-1") is None
    record = {
        "worker_id": "monitor-worker-1",
        "started_at": "2026-12-06T00:00:00Z",
        "last_tick_at": "2026-12-06T00:01:00Z",
        "last_tick_status": "ok",
        "last_tick_error": None,
        "tick_count": 3,
        "poll_interval_s": 60.0,
        "last_tick": {"enqueued": 1, "expired": 0,
                      "observations": 1, "follow_ups": 0},
    }
    saved = store.save_worker_heartbeat(record)
    assert saved["tick_count"] == 3
    assert saved["updated_at"]
    got = store.get_worker_heartbeat("monitor-worker-1")
    assert got == saved
    assert store.get_worker_heartbeat("someone-else") is None


# -- service: record + read ---------------------------------------------------


def _service(*, clock=None):
    store = MemoryStore()
    clock = clock or Clock()
    tasks = TaskService(store, now_fn=clock)
    service = MonitorService(store, tasks, now_fn=clock)
    return store, service, clock


def test_record_heartbeat_counts_ticks_and_preserves_started_at():
    _, service, clock = _service()
    first = service.record_worker_heartbeat(
        DEFAULT_WORKER_ID,
        tick_summary={"enqueued": ["t1"], "expired": [],
                      "observations": [{"x": 1}], "follow_ups": []},
        poll_interval_s=60.0,
    )
    assert first["tick_count"] == 1
    assert first["started_at"] == "2026-12-05T00:00:00Z"
    assert first["last_tick_at"] == "2026-12-05T00:00:00Z"
    assert first["last_tick_status"] == "ok"
    assert first["last_tick"] == {"enqueued": 1, "expired": 0,
                                  "observations": 1, "follow_ups": 0}
    assert first["poll_interval_s"] == 60.0
    clock.now = "2026-12-05T00:01:00Z"
    second = service.record_worker_heartbeat(DEFAULT_WORKER_ID)
    assert second["tick_count"] == 2
    assert second["started_at"] == first["started_at"]
    assert second["last_tick_at"] == "2026-12-05T00:01:00Z"
    assert second["last_tick"] == {}


def test_worker_health_unknown_without_heartbeat():
    _, service, _ = _service()
    worker = service.worker_health()
    assert worker["status"] == "unknown"
    assert worker["worker_id"] == DEFAULT_WORKER_ID
    assert worker["last_tick_at"] is None
    assert worker["seconds_since_tick"] is None
    assert worker["tick_count"] == 0
    scheduler = service.scheduler_health()
    assert scheduler["status"] == "unknown"
    assert scheduler["last_tick_at"] is None
    assert scheduler["tick_count"] == 0


def test_worker_health_healthy_then_stale():
    _, service, clock = _service()
    service.record_worker_heartbeat(
        DEFAULT_WORKER_ID, poll_interval_s=60.0,
    )
    worker = service.worker_health()
    assert worker["status"] == "healthy"
    assert worker["seconds_since_tick"] == 0.0
    assert worker["tick_count"] == 1
    scheduler = service.scheduler_health()
    assert scheduler["status"] == "healthy"
    assert scheduler["poll_interval_s"] == 60.0
    assert scheduler["last_tick_status"] == "ok"
    # 200 s later (past the 180 s staleness threshold) the same
    # row reads stale; nothing was deleted.
    clock.now = "2026-12-05T00:03:20Z"
    assert service.worker_health()["status"] == "stale"
    assert service.scheduler_health()["status"] == "stale"
    assert service.worker_health()["seconds_since_tick"] == 200.0


def test_worker_health_unparseable_timestamp_is_unknown_not_healthy():
    store, service, _ = _service()
    store.save_worker_heartbeat({
        "worker_id": DEFAULT_WORKER_ID,
        "started_at": "2026-12-05T00:00:00Z",
        "last_tick_at": "not-a-timestamp",
        "last_tick_status": "ok",
        "tick_count": 1,
    })
    assert service.worker_health()["status"] == "unknown"
    assert service.scheduler_health()["status"] == "unknown"


# -- worker tick writes the heartbeat ------------------------------------------


def test_worker_tick_writes_heartbeat():
    _, _, service, clock, worker = _crossing_service()
    from test_ws5_monitor_service import _create

    _create(service)
    clock.now = "2026-12-05T01:00:00Z"
    summary = worker.run_once()
    assert len(summary["observations"]) == 1
    heartbeat = service.store.get_worker_heartbeat(DEFAULT_WORKER_ID)
    assert heartbeat is not None
    assert heartbeat["tick_count"] == 1
    assert heartbeat["last_tick_status"] == "ok"
    assert heartbeat["last_tick_at"] == "2026-12-05T01:00:00Z"
    assert heartbeat["last_tick"]["enqueued"] == 1
    assert heartbeat["last_tick"]["observations"] == 1
    assert heartbeat["started_at"] == "2026-12-05T01:00:00Z"
    # A second tick keeps counting from the stored row.
    worker.run_once()
    assert service.store.get_worker_heartbeat(
        DEFAULT_WORKER_ID
    )["tick_count"] == 2


def test_failed_tick_records_error_heartbeat_and_reraises(monkeypatch):
    _, _, service, _, worker = _crossing_service()

    def _boom():
        raise RuntimeError("collector exploded")

    monkeypatch.setattr(service, "run_due", _boom)
    with pytest.raises(RuntimeError, match="collector exploded"):
        worker.run_once()
    heartbeat = service.store.get_worker_heartbeat(DEFAULT_WORKER_ID)
    assert heartbeat is not None
    assert heartbeat["tick_count"] == 1
    assert heartbeat["last_tick_status"] == "error"
    assert heartbeat["last_tick_error"] == "collector exploded"


def test_run_forever_records_poll_interval():
    _, _, service, _, worker = _crossing_service()
    worker = MonitorWorker(service, sleep_fn=lambda s: None)
    assert worker.run_forever(
        poll_interval_s=123.0, stop_after=1,
    ) == 1
    heartbeat = service.store.get_worker_heartbeat(DEFAULT_WORKER_ID)
    assert heartbeat["poll_interval_s"] == 123.0
    assert heartbeat["tick_count"] == 1


# -- /health entries ------------------------------------------------------------


def _config(tmp_path) -> BackendConfig:
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        health_live_usage=False,
    )


def _client(tmp_path):
    store = MemoryStore()
    app = create_app(
        config=_config(tmp_path),
        store=store,
        engine_runner=lambda m, p: {},
    )
    return TestClient(app), store, app


def test_health_reports_worker_and_scheduler_unknown_by_default(tmp_path):
    client, _, _ = _client(tmp_path)
    body = client.get("/health").json()
    assert body["status"] == "ok"
    # Gap 65 deployment key and the monitoring counts are intact.
    assert "deployment" in body
    assert "monitoring" in body
    assert body["worker"]["status"] == "unknown"
    assert body["worker"]["last_tick_at"] is None
    assert body["scheduler"]["status"] == "unknown"
    assert body["scheduler"]["tick_count"] == 0


def test_health_reports_healthy_worker_after_heartbeat(tmp_path):
    client, _, app = _client(tmp_path)
    app.state.monitor_service.record_worker_heartbeat(
        DEFAULT_WORKER_ID, poll_interval_s=60.0,
    )
    body = client.get("/health").json()
    assert body["worker"]["status"] == "healthy"
    assert body["worker"]["tick_count"] == 1
    assert body["worker"]["last_tick_at"] is not None
    assert body["worker"]["seconds_since_tick"] is not None
    assert body["worker"]["seconds_since_tick"] >= 0.0
    assert body["scheduler"]["status"] == "healthy"
    assert body["scheduler"]["poll_interval_s"] == 60.0
    assert body["scheduler"]["last_tick_status"] == "ok"


def test_health_reports_stale_worker_for_old_heartbeat(tmp_path):
    client, _, app = _client(tmp_path)
    # A heartbeat written an hour ago (service clock is real
    # time here, so pass an explicit old timestamp).
    app.state.monitor_service.record_worker_heartbeat(
        DEFAULT_WORKER_ID, now="2026-12-05T00:00:00Z",
    )
    body = client.get("/health").json()
    assert body["worker"]["status"] == "stale"
    assert body["scheduler"]["status"] == "stale"
    assert body["worker"]["seconds_since_tick"] > 180.0


def test_health_survives_monitor_service_without_health_methods(tmp_path):
    # /health must never fail because the monitor service cannot
    # report health: a stub without the new methods reads as
    # "unavailable", not a 500.
    store = MemoryStore()
    app = create_app(
        config=_config(tmp_path),
        store=store,
        engine_runner=lambda m, p: {},
        monitor_service=object(),
    )
    body = TestClient(app).get("/health").json()
    assert body["status"] == "ok"
    assert body["worker"] == {"status": "unavailable"}
    assert body["scheduler"] == {"status": "unavailable"}


# -- D-WS7F-3: staleness-note grammar -------------------------------------------


def test_staleness_note_both_slots_plural():
    old_a = _record("aaa", MINT_A, created_at="2026-12-01T09:00:00Z")
    old_b = _record("bbb", MINT_B, created_at="2026-12-01T09:00:00Z")
    computed = compute_field_comparisons(old_a, old_b)
    assert computed["status"] == "partial"
    assert (
        "Slots A and B are stale (older than 24h)"
        in computed["staleness"]["note"]
    )


def test_staleness_note_single_slot_singular():
    # Time-robust: build the two records relative to real "now".
    # compute_field_comparisons reads the wall clock and takes no
    # `now` argument, so a fixed "fresh" timestamp goes stale once
    # the calendar passes it (that is how this test broke on
    # 2026-12-07). The fresh slot is 1h old and the old slot 25h
    # old, so each sits 23h from the 24h staleness boundary and the
    # slot states can never flip with the date. The assertions
    # below are unchanged: singular wording, never plural.
    now = datetime.now(timezone.utc)
    fresh_at = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    old_at = (now - timedelta(hours=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fresh = _record("aaa", MINT_A, created_at=fresh_at)
    old = _record("bbb", MINT_B, created_at=old_at)
    note_a = compute_field_comparisons(old, fresh)["staleness"]["note"]
    assert "Slot A is stale (older than 24h)" in note_a
    assert "are stale" not in note_a
    note_b = compute_field_comparisons(fresh, old)["staleness"]["note"]
    assert "Slot B is stale (older than 24h)" in note_b
    assert "are stale" not in note_b
