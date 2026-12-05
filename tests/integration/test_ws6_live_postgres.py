"""WS6 — live-Postgres verification, committed as a repeatable test.

Gated behind ``TAILPROOF_LIVE_POSTGRES=1`` plus ``DATABASE_URL``,
like ``tests/integration/test_ws1_live_postgres.py``: the default
suite stays fast and needs no database. Each test creates its own
throwaway database on the server named by ``DATABASE_URL`` and
drops it afterwards. ``DATABASE_URL`` must name a DISPOSABLE
LOCAL Postgres server (127.0.0.1 / localhost) — the tests refuse
any other host, so they can never run against production data.

Run (local PostgreSQL 16, $0 apt install; user needs CREATEDB):
    TAILPROOF_LIVE_POSTGRES=1 \\
        DATABASE_URL=postgresql://tailproof:tailproof-local@127.0.0.1:5432/tailproof \\
        .venv/bin/python -m pytest tests/integration/test_ws6_live_postgres.py -q

Covers, against a REAL PostgreSQL server (zero live CoinGecko
calls — every investigation uses the fake engine runner):
- ``list_tasks(owner=...)`` parity: owner-scoped lists return
  only that owner's tasks (the WS6 tenant-isolation seam,
  ``data->>'owner'`` filtering).
- Full task flow over HTTP: create via the public API, run to
  completed with the WS3 classification on the result.
- Resume requeue (the WS6 seam fix in ``resume_task`` /
  ``requeue_task``): a parked needs-input task's delivery is
  finished ``done``; continue must reset it to pending so the
  task actually re-runs and parks again.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_POSTGRES") != "1"
    or not os.environ.get("DATABASE_URL"),
    reason=(
        "live-Postgres test: set TAILPROOF_LIVE_POSTGRES=1 and "
        "DATABASE_URL to a disposable LOCAL Postgres to run"
    ),
)

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.agent_service import build_runtime  # noqa: E402
from backend.config import BackendConfig  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.monitoring import extract_observation  # noqa: E402
from backend.monitor_service import MonitorService  # noqa: E402
from backend.public_api import start_task_run  # noqa: E402
from backend.store import PostgresStore  # noqa: E402
from backend.task_service import TaskService  # noqa: E402
from test_api import (  # noqa: E402
    JOB_MINT,
    _fake_report,
    _fake_runner,
    _test_config,
)

AUTH_A = {"Authorization": "Bearer secret-a"}


def _server_url() -> str:
    return os.environ["DATABASE_URL"]


def _require_local_scratch_server(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    assert host in ("localhost", "127.0.0.1", "::1"), (
        f"refusing non-local Postgres host {host!r}: this test only "
        "runs against a disposable local server, never production"
    )
    assert "railway" not in url.lower(), (
        "refusing Railway URL: this test only runs against a "
        "disposable local server, never production"
    )


def _db_url(dbname: str) -> str:
    base = _server_url()
    return base.rsplit("/", 1)[0] + "/" + dbname


@pytest.fixture
def live_db_url():
    """A throwaway database, created and dropped around the test."""
    _require_local_scratch_server(_server_url())
    dbname = f"tailproof_ws6_live_{uuid.uuid4().hex[:12]}"
    maint = _db_url("postgres")
    with psycopg.connect(maint, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')
    try:
        yield _db_url(dbname)
    finally:
        with psycopg.connect(maint, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{dbname}"')


class _FakeCollector:
    def __init__(self, report):
        self._report = report

    def collect(self, subscription):
        return {
            "status": "collected",
            "observation": extract_observation(
                self._report,
                subscription_id=subscription["subscription_id"],
                owner=subscription["owner"],
                investigation_id="inv-1",
                observed_at="2026-12-05T00:00:00Z",
            ),
        }


def _live_client(tmp_path, monkeypatch, url):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = PostgresStore(url)
    store.verify()
    base = _test_config(tmp_path)
    config = BackendConfig(
        frontend_origin=base.frontend_origin,
        port=base.port,
        database_url=base.database_url,
        solana_rpc_url=base.solana_rpc_url,
        accounting_path=base.accounting_path,
        evidence_dir=base.evidence_dir,
        coingecko_key_configured=base.coingecko_key_configured,
        llm_provider_configured=base.llm_provider_configured,
        llm_provider=base.llm_provider,
        environment=base.environment,
        health_live_usage=base.health_live_usage,
        telegram_bot_token_configured=base.telegram_bot_token_configured,
        api_keys={"tenant-a": "secret-a", "tenant-b": "secret-b"},
        public_api_enabled=True,
    )
    app = create_app(
        config=config, store=store, engine_runner=_fake_runner
    )
    service = app.state.task_service
    wrapped = lambda mint, pool=None: app.state.start_investigation(
        mint, pool, source="agent_runtime"
    )
    fast_runtime = build_runtime(
        service, store, wrapped,
        sleep_fn=time.sleep, poll_interval_s=0.05,
    )
    app.state.agent_runtime = fast_runtime
    app.state.public_services.run_task = (
        lambda task_id: start_task_run(
            service, fast_runtime, task_id, worker_prefix="api"
        )
    )
    fake_monitor = MonitorService(
        store, service,
        collector=_FakeCollector(_fake_report(JOB_MINT)),
        runtime=fast_runtime,
    )
    app.state.monitor_service = fake_monitor
    app.state.public_services.monitor = fake_monitor
    client = TestClient(app)
    client.store = store
    return client


def _wait_task(store, task_id, states, timeout_s=20.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        task = store.get_task(task_id)
        if task is not None and task.get("state") in states:
            return task
        time.sleep(0.05)
    raise AssertionError(
        f"task {task_id} never reached {states}; last state: "
        f"{(store.get_task(task_id) or {}).get('state')}"
    )


def test_ws6_list_tasks_owner_scoped_on_real_postgres(live_db_url):
    """Owner-scoped list parity on real Postgres (WS6 §13.1/G58).

    The ``data->>'owner'`` filter in PostgresStore must return
    only the caller's tasks — the seam the public API's tenant
    isolation rests on.
    """
    store = PostgresStore(live_db_url)
    store.verify()
    service = TaskService(store)
    a1 = service.create_task(
        f"Investigate {JOB_MINT}", "tenant-a",
        {"kind": "token_investigation", "mint": JOB_MINT},
    )
    service.create_task(
        "Investigate BONK", "tenant-b",
        {"kind": "token_investigation", "mint": None},
    )
    a2 = service.create_task(
        "Investigate BONK", "tenant-a",
        {"kind": "token_investigation", "mint": None},
    )
    mine = store.list_tasks(limit=20, owner="tenant-a")
    assert {t["task_id"] for t in mine} == {
        a1["task_id"], a2["task_id"],
    }
    theirs = store.list_tasks(limit=20, owner="tenant-b")
    assert len(theirs) == 1
    assert theirs[0]["owner"] == "tenant-b"
    # State filter composes with the owner filter.
    assert store.list_tasks(
        limit=20, state="queued", owner="tenant-a"
    ) == mine
    assert store.list_tasks(
        limit=20, state="completed", owner="tenant-a"
    ) == []
    # No owner filter (internal use only) still sees everything.
    assert len(store.list_tasks(limit=20)) == 3


def test_ws6_task_flow_on_real_postgres(tmp_path, monkeypatch,
                                        live_db_url):
    """Full public-API task flow on real Postgres: create, run to
    completed, classification on the stored result."""
    client = _live_client(tmp_path, monkeypatch, live_db_url)
    resp = client.post(
        "/api/tasks",
        json={"objective": f"Investigate {JOB_MINT}"},
        headers=AUTH_A,
    )
    assert resp.status_code == 201, resp.text
    task_id = resp.json()["data"]["task_id"]
    done = _wait_task(
        client.store, task_id, ("completed", "partial", "failed")
    )
    assert done["state"] == "completed"
    classification = done["result"]["classification"]
    assert len(classification["coverage"]) == 5
    assert classification["completion"]["status"] == "complete"
    assert classification["action_trace"]
    # The API result endpoint serves the same stored result.
    result = client.get(
        f"/api/tasks/{task_id}/result", headers=AUTH_A
    )
    assert result.status_code == 200
    assert result.json()["data"]["result"]["classification"] \
        == classification


def test_ws6_resume_requeues_on_real_postgres(tmp_path, monkeypatch,
                                              live_db_url):
    """Resume requeue on real Postgres (WS6 seam fix).

    A parked needs-input task's delivery is finished ``done``;
    continue must reset it to pending via ``requeue_task`` so
    the task actually re-runs and parks again — not sit in
    ``planning`` forever.
    """
    client = _live_client(tmp_path, monkeypatch, live_db_url)
    resp = client.post(
        "/api/tasks",
        json={"objective": "Investigate BONK"},
        headers=AUTH_A,
    )
    assert resp.status_code == 201, resp.text
    task_id = resp.json()["data"]["task_id"]
    _wait_task(client.store, task_id, ("needs_user_input",))
    delivery = client.store.get_delivery(task_id)
    assert delivery["status"] == "done"
    continued = client.post(
        f"/api/tasks/{task_id}/continue", headers=AUTH_A
    )
    assert continued.status_code == 200
    _wait_task(client.store, task_id, ("needs_user_input",))
    assert client.store.get_delivery(task_id)["status"] == "done"
    # Requeue is a no-op for a delivery that is still pending —
    # it never resets in-flight work. (A fresh queued task's
    # delivery is pending, so requeue returns None for it.)
    from backend.task_service import TaskService as _TaskService

    fresh = _TaskService(client.store).create_task(
        "Investigate BONK", "tenant-a",
        {"kind": "token_investigation", "mint": None},
    )
    assert client.store.get_delivery(fresh["task_id"])["status"] \
        == "pending"
    assert client.store.requeue_task(fresh["task_id"]) is None
    assert client.store.get_delivery(fresh["task_id"])["status"] \
        == "pending"
