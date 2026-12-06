"""WS1 — live-Postgres verification, committed as a repeatable test.

Ports the 42-check scratch-Postgres verification and the 8-check
migration-rollback verification (4 Dec 2026, previously throwaway
scripts in /tmp) into the repo as live-gated pytest tests. Gated
behind ``TAILPROOF_LIVE_POSTGRES=1`` plus ``DATABASE_URL``, like
``tests/backend/test_store_live.py``: the default suite stays fast
and needs no database.

Each test creates its own throwaway database on the server named by
``DATABASE_URL`` and drops it afterwards. ``DATABASE_URL`` must
name a DISPOSABLE LOCAL Postgres server (127.0.0.1 / localhost) —
the tests refuse any other host, so they can never run against
production data or credentials.

Run (local PostgreSQL 16, $0 apt install; user needs CREATEDB):
    TAILPROOF_LIVE_POSTGRES=1 \\
        DATABASE_URL=postgresql://tailproof:tailproof-local@127.0.0.1:5432/tailproof \\
        .venv/bin/python -m pytest tests/integration/test_ws1_live_postgres.py -q
"""

from __future__ import annotations

import os
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path.home() / "workspace" / "tailproof-terminal-plan"))

pytestmark = pytest.mark.skipif(
    os.environ.get("TAILPROOF_LIVE_POSTGRES") != "1"
    or not os.environ.get("DATABASE_URL"),
    reason=(
        "live-Postgres test: set TAILPROOF_LIVE_POSTGRES=1 and "
        "DATABASE_URL to a disposable LOCAL Postgres to run"
    ),
)

import psycopg  # noqa: E402

from backend.store import PostgresStore  # noqa: E402
from backend.task_service import LeaseLostError, TaskService  # noqa: E402
from backend.tasks import InvalidTransitionError  # noqa: E402

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


def _server_url() -> str:
    # DATABASE_URL names a database on the server; the throwaway DB
    # is created on the same server via the maintenance database.
    return os.environ["DATABASE_URL"]


def _require_local_scratch_server(url: str) -> None:
    """Refuse anything that is not a disposable LOCAL Postgres.

    This test must never run against production: the URL has to
    name a localhost server, and must not mention Railway or any
    remote host.
    """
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
    dbname = f"tailproof_ws1_live_{uuid.uuid4().hex[:12]}"
    maint = _db_url("postgres")
    with psycopg.connect(maint, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{dbname}"')
    try:
        yield _db_url(dbname)
    finally:
        with psycopg.connect(maint, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{dbname}"')


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _add(now: str, seconds: int) -> str:
    moment = datetime.fromisoformat(now.replace("Z", "+00:00"))
    return (moment + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Clock:
    """Mutable clock: real time plus a forward-only offset.

    The store stamps deliveries with REAL time, so a frozen clock
    goes stale the moment real time passes it (the same trap the
    repo's WS1 tests fell into with their hardcoded 21:00:00Z).
    This clock tracks real time and only ever moves forward.
    """

    def __init__(self) -> None:
        self._offset = timedelta(0)

    def __call__(self) -> str:
        return (datetime.now(timezone.utc) + self._offset).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

    def advance(self, seconds: int) -> None:
        self._offset += timedelta(seconds=seconds)


def _service(url: str, clock: _Clock, **kwargs) -> TaskService:
    return TaskService(PostgresStore(url), now_fn=clock, **kwargs)


def _task(service: TaskService, **overrides) -> dict:
    kwargs = {
        "objective": f"Investigate mint {MINT}",
        "owner": "telegram:12345",
        "subject": {"kind": "token", "mint": MINT},
    }
    kwargs.update(overrides)
    return service.create_task(**kwargs)


def test_ws1_task_surface_on_real_postgres(live_db_url):
    """WS1 durable-task surface against a REAL PostgreSQL server.

    The 42 checks from the 4 Dec 2026 scratch verification: schema,
    create/get + idempotency, transition CAS, atomic claiming with a
    real cross-connection race, leases/heartbeats, checkpoints,
    worker restart + recovery, retries / dead-letter, cancellation,
    queue stats, restart survival, existing records, lease
    enforcement. Current time throughout — no hardcoded clock.
    """
    url = live_db_url
    store = PostgresStore(url)
    store.verify()

    # 1. Schema: all 16 tables exist, WS1 tables have the standard columns.
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public'"
                " AND tablename LIKE 'tailproof_%'"
            )
            tables = {row[0] for row in cur.fetchall()}
            cur.execute(
                "SELECT table_name, column_name FROM information_schema.columns"
                " WHERE table_name IN ('tailproof_tasks','tailproof_task_queue',"
                "'tailproof_task_actions')"
            )
            cols: dict[str, set[str]] = {}
            for table, col in cur.fetchall():
                cols.setdefault(table, set()).add(col)
    expected = {
        "tailproof_investigations", "tailproof_sessions",
        "tailproof_comparisons", "tailproof_transcripts",
        "tailproof_tasks", "tailproof_task_queue", "tailproof_task_actions",
        # WS3 memory tables (5 Dec 2026).
        "tailproof_token_profiles", "tailproof_investigation_history",
        # WS5 monitoring tables (5 Dec 2026).
        "tailproof_monitor_subscriptions", "tailproof_monitor_observations",
        "tailproof_monitor_events", "tailproof_monitor_notifications",
        # G55-B identity table (5 Dec 2026).
        "tailproof_identity_links",
        # WS7 health reporting table (6 Dec 2026).
        "tailproof_worker_heartbeats",
        # D telegram update-claim table (6 Dec 2026, master closure D1).
        "tailproof_telegram_updates",
    }
    assert expected <= tables, f"schema: all 16 tables exist, found={sorted(tables)}"
    assert all(
        {"id", "data", "created_at", "updated_at"} <= cols.get(t, set())
        for t in ("tailproof_tasks", "tailproof_task_queue",
                  "tailproof_task_actions")
    ), f"schema: WS1 tables have id/data/created_at/updated_at, cols={cols}"

    clock = _Clock()
    service = _service(url, clock)

    # 2. Task round-trip + idempotent create (owner-scoped).
    task = _task(service, idempotency_key="live-1")
    fetched = service.get_task(task["task_id"])
    assert fetched["state"] == "queued" and fetched["objective"] == task["objective"], \
        "task: create/get round-trip, state queued"
    again = _task(service, idempotency_key="live-1")
    assert again["task_id"] == task["task_id"], \
        "task: idempotent create returns original"
    assert task["task_id"] in [t["task_id"] for t in service.list_tasks()], \
        "task: list_tasks finds it"

    # 3. Transition CAS (store level): valid, stale, illegal.
    moved = store.transition_task(task["task_id"], ["queued"], "planning")
    assert moved is not None and moved["state"] == "planning", \
        "transition: queued->planning CAS succeeds"
    stale = store.transition_task(task["task_id"], ["queued"], "validating")
    assert stale is None and store.get_task(task["task_id"])["state"] == "planning", \
        "transition: stale expected state loses CAS"
    with pytest.raises(InvalidTransitionError):
        store.transition_task(task["task_id"], ["planning"], "completed")
    # Cleanup: cancel the task so its still-pending delivery does
    # not shadow later claims (claim picks the oldest due delivery).
    cancelled = service.cancel_task(task["task_id"], owner="telegram:12345")
    assert cancelled["state"] == "cancelled", \
        "cleanup: transition-test task cancelled, queue clean"

    # 4. Enqueue/claim/heartbeat/finish on a fresh task (store level).
    task2 = _task(service)
    d1 = store.enqueue_task(task2["task_id"])
    d2 = store.enqueue_task(task2["task_id"])
    assert d1 == d2 and d1["status"] == "pending", \
        "queue: second enqueue is a no-op"
    claimed = store.claim_next_task("worker-a", 60, now=clock())
    assert claimed is not None and claimed[0]["task_id"] == task2["task_id"] \
        and claimed[0]["state"] == "planning" \
        and claimed[1]["status"] == "claimed" \
        and claimed[1]["claimed_by"] == "worker-a", \
        "claim: oldest due task claimed, queued->planning"
    assert store.claim_next_task("worker-b", 60, now=clock()) is None, \
        "claim: nothing else due while claimed"
    # Lease heartbeat: one clock read for both the call and the
    # expectation — two separate clock() reads straddle a second
    # boundary and fail by exactly 1 s (pre-existing test flake,
    # fixed at integration; the behaviour is unchanged).
    now30 = _add(clock(), 30)
    renewed = store.heartbeat_delivery(
        task2["task_id"], "worker-a", 60, now=now30)
    assert renewed is not None \
        and renewed["lease_expires_at"] == _add(now30, 60), \
        "lease: owner heartbeat extends lease"
    assert store.heartbeat_delivery(
        task2["task_id"], "worker-b", 60, now=_add(clock(), 30)) is None, \
        "lease: other worker heartbeat refused"
    done = store.finish_delivery(task2["task_id"], "worker-a", "done", now=clock())
    assert done is not None and done["status"] == "done", \
        "queue: finish_delivery marks done"
    # Cleanup: finish_delivery leaves the task in planning; cancel
    # it (planning -> cancelled is legal) so it shadows nothing.
    cancelled2 = service.cancel_task(task2["task_id"], owner="telegram:12345")
    assert cancelled2["state"] == "cancelled", \
        "cleanup: finish-test task cancelled"

    # 5. Real cross-connection atomic claim race: 8 threads, 1 task.
    race_task = _task(service)
    barrier = threading.Barrier(8)
    winners: list[str] = []
    errors: list[str] = []

    def racer(worker: str) -> None:
        try:
            svc = _service(url, _Clock())
            barrier.wait(timeout=30)
            got = svc.claim_next(worker)
            if got is not None:
                winners.append(worker)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{worker}: {exc!r}")

    threads = [threading.Thread(target=racer, args=(f"w{i}",)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert len(winners) == 1 and not errors, \
        f"race: 8 threads x 1 task = exactly 1 winner, winners={winners} errors={errors}"
    # The winner owns the lease; the other 7 saw nothing due.
    assert store.get_task(race_task["task_id"])["attempts"] == 1, \
        "race: task claimed exactly once in DB"
    # Finish it properly (drive to evaluating, then complete_task
    # finishes the delivery itself) so it does not pollute later claims.
    service.transition(race_task["task_id"], "validating")
    service.transition(race_task["task_id"], "executing")
    service.transition(race_task["task_id"], "evaluating")
    service.complete_task(race_task["task_id"], winners[0])
    assert service.get_task(race_task["task_id"])["state"] == "completed", \
        "cleanup: race task completed"

    # 6. 5 tasks x 5 threads: each claimed exactly once.
    five = [_task(service) for _ in range(5)]
    barrier5 = threading.Barrier(5)
    claimed_ids: list[str] = []
    errors5: list[str] = []

    def racer5(worker: str) -> None:
        try:
            svc = _service(url, _Clock())
            barrier5.wait(timeout=30)
            got = svc.claim_next(worker)
            if got is not None:
                claimed_ids.append(got[0]["task_id"])
        except Exception as exc:  # noqa: BLE001
            errors5.append(f"{worker}: {exc!r}")

    threads = [threading.Thread(target=racer5, args=(f"v{i}",)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert sorted(claimed_ids) == sorted(t["task_id"] for t in five) and not errors5, \
        f"race: 5 threads x 5 tasks = each claimed once, claimed={len(claimed_ids)} errors={errors5}"
    for t in five:
        owner = store.get_delivery(t["task_id"])["claimed_by"]
        service.transition(t["task_id"], "validating")
        service.transition(t["task_id"], "executing")
        service.transition(t["task_id"], "evaluating")
        service.complete_task(t["task_id"], owner)
    assert all(service.get_task(t["task_id"])["state"] == "completed"
               for t in five), "cleanup: all 5 race tasks completed"


    # 7. Fail delivery: backoff, re-claim keeps working state, dead letter.
    clock7 = _Clock()
    svc7 = _service(url, clock7, max_attempts=2, retry_base_delay_s=5)
    ft = _task(svc7)
    got = svc7.claim_next("worker-a")
    assert got is not None, "retry: claim succeeds"
    svc7.transition(ft["task_id"], "validating")
    svc7.transition(ft["task_id"], "executing")
    delivery, dead = svc7.fail_attempt(ft["task_id"], "worker-a", "boom-1")
    assert delivery["status"] == "pending" and dead is False, \
        "retry: first failure re-queues, not dead"
    assert svc7.claim_next("worker-b") is None, \
        "retry: nothing due during backoff"
    clock7.advance(6)
    got2 = svc7.claim_next("worker-b")
    assert got2 is not None and got2[0]["state"] == "executing" \
        and got2[1]["attempts"] == 2, \
        "retry: re-claim after backoff keeps working state"
    _, dead2 = svc7.fail_attempt(ft["task_id"], "worker-b", "boom-2")
    assert dead2 is True \
        and svc7.get_task(ft["task_id"])["state"] == "failed", \
        "retry: second failure dead-letters and fails task"
    assert ft["task_id"] in [d["task_id"] for d in svc7.list_dead_letters()], \
        "retry: dead letter listed"

    # 8. Lease reclaim + cancel (store level).
    clock8 = _Clock()
    svc8 = _service(url, clock8)
    lt = _task(svc8)
    svc8.claim_next("worker-a")
    svc8.transition(lt["task_id"], "validating")
    svc8.transition(lt["task_id"], "executing")
    assert store.reclaim_lease(lt["task_id"], now=clock8()) is None, \
        "reclaim: no reclaim before lease expiry"
    clock8.advance(61)
    reclaimed_task, reclaimed = store.reclaim_lease(lt["task_id"], now=clock8())
    assert reclaimed["status"] == "pending" and reclaimed_task["state"] == "queued" \
        and reclaimed["attempts"] == 1, \
        "reclaim: expired lease returns delivery pending, task queued"
    cancelled = store.cancel_delivery(lt["task_id"])
    assert cancelled is not None and cancelled["status"] == "cancelled", \
        "cancel: pending delivery cancelled"
    svc8.cancel_task(lt["task_id"], owner="telegram:12345")
    assert svc8.get_task(lt["task_id"])["state"] == "cancelled", \
        "cancel: task terminal cancelled"

    # 9. Checkpoints + restart recovery (service level, new instances).
    clock9 = _Clock()
    svc9 = _service(url, clock9)
    ct = _task(svc9)
    got = svc9.claim_next("worker-a")
    assert got is not None
    svc9.checkpoint(ct["task_id"], "worker-a", "ckpt-1", 1, {"pools": 17})
    rec, created = svc9.record_action(
        ct["task_id"], "worker-a", "act-1", "tool_call", "completed",
        {"tool": "get_market_overview"}, {"pools": 17})
    assert created is True, "checkpoint: action recorded once"
    rec2, created2 = svc9.record_action(
        ct["task_id"], "worker-a", "act-1", "tool_call", "completed",
        {"tool": "get_market_overview"}, {"pools": 17})
    assert created2 is False and len(svc9.list_actions(ct["task_id"])) == 2, \
        "checkpoint: duplicate action returns original, not duplicated"
    # Worker dies: lease expires, new service instance recovers.
    clock9.advance(61)
    svc9b = _service(url, clock9)
    summary = svc9b.recover()
    assert summary["reclaimed_leases"] == 1, \
        f"recovery: expired lease reclaimed, summary={summary}"
    resumed = svc9b.claim_next("worker-b")
    assert resumed is not None and resumed[0]["task_id"] == ct["task_id"] \
        and resumed[0]["checkpoint"]["step"] == 1 \
        and resumed[0]["checkpoint"]["data"] == {"pools": 17}, \
        "recovery: re-claim resumes, checkpoint intact"
    assert len(svc9b.list_actions(ct["task_id"])) == 2, \
        "recovery: actions not duplicated after restart"
    svc9b.transition(ct["task_id"], "validating")
    svc9b.transition(ct["task_id"], "executing")
    svc9b.transition(ct["task_id"], "evaluating")
    svc9b.complete_task(ct["task_id"], "worker-b")
    assert svc9b.get_task(ct["task_id"])["state"] == "completed", \
        "recovery: resumed task completes"

    # 10. Queue stats + restart survival of task records (new store).
    stats = service.queue_stats()
    assert isinstance(stats.get("pending"), int) and isinstance(stats.get("done"), int), \
        f"stats: queue_stats reports counts, stats={stats}"
    store2 = PostgresStore(url)
    assert store2.get_task(task["task_id"])["state"] == "cancelled" \
        and store2.get_task(ct["task_id"])["state"] == "completed", \
        "restart: new store instance reads the same tasks"

    # 11. Existing investigation records intact alongside task tables.
    # Isolated seed import (see tests/_seed_job_isolated.py): a direct
    # `from seed_job import ...` inserts the stale
    # tailproof-product-ux/src at sys.path[0], breaking later
    # `import tailproof...` when the live tests run as a small subset.
    from tests._seed_job_isolated import seed_job_record

    job = seed_job_record()
    store.save_investigation(job)
    got_job = store2.get_investigation(job["investigation_id"])
    assert got_job is not None and got_job["status"] == "completed" \
        and got_job["report"]["liquidity_observations"][0]["classification"] == "EXACT", \
        "existing records: JOB investigation survives with task tables"
    assert store2.list_tasks(limit=100) != [], \
        "existing records: task tables still present after investigation write"

    # 12. Lease enforcement: mutation without the lease fails.
    clock12 = _Clock()
    svc12 = _service(url, clock12)
    et = _task(svc12)
    svc12.claim_next("worker-a")
    with pytest.raises(LeaseLostError):
        svc12.checkpoint(et["task_id"], "worker-b", "ckpt-x", 1)


def test_ws1_migration_rollback_on_real_postgres(live_db_url):
    """WS1 migration rollback, on a REAL PostgreSQL server.

    The 8 checks from the 4 Dec 2026 scratch verification: the
    migration applies (16 tables); dropping the 3 WS1 tables leaves
    the 4 pre-existing tables, the 2 WS3 tables, the 4 WS5 tables,
    the G55-B identity table, the WS7 health table and the D
    telegram-updates table and their data byte-identical;
    re-running verify() recreates the
    WS1 tables empty (migration is idempotent / re-runnable). Safe
    recovery procedure: ``DROP TABLE IF EXISTS
    tailproof_task_actions, tailproof_task_queue, tailproof_tasks``.
    """
    url = live_db_url
    store = PostgresStore(url)
    store.verify()

    def _tables(conn) -> set[str]:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public'"
                " AND tablename LIKE 'tailproof_%'"
            )
            return {row[0] for row in cur.fetchall()}

    def _count(conn, table: str) -> int:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            return cur.fetchone()[0]

    with psycopg.connect(url) as conn:
        before = _tables(conn)
    assert before == {
        "tailproof_investigations", "tailproof_sessions",
        "tailproof_comparisons", "tailproof_transcripts",
        "tailproof_tasks", "tailproof_task_queue",
        "tailproof_task_actions",
        # WS3 memory tables (5 Dec 2026).
        "tailproof_token_profiles", "tailproof_investigation_history",
        # WS5 monitoring tables (5 Dec 2026).
        "tailproof_monitor_subscriptions", "tailproof_monitor_observations",
        "tailproof_monitor_events", "tailproof_monitor_notifications",
        # G55-B identity table (5 Dec 2026).
        "tailproof_identity_links",
        # WS7 health reporting table (6 Dec 2026).
        "tailproof_worker_heartbeats",
        # D telegram update-claim table (6 Dec 2026, master closure D1).
        "tailproof_telegram_updates",
    }, f"migrate: all 16 tables created, found={sorted(before)}"

    # Pre-existing data (what production already holds) + WS1 data.
    # Isolated seed import (see tests/_seed_job_isolated.py).
    from tests._seed_job_isolated import seed_job_record

    job = seed_job_record()
    store.save_investigation(job)
    service = TaskService(store)
    task = service.create_task(
        objective=f"Investigate mint {MINT}",
        owner="telegram:12345",
        subject={"kind": "token", "mint": MINT},
    )
    service.claim_next("worker-a")
    service.checkpoint(task["task_id"], "worker-a", "ckpt-1", 1, {"pools": 17})
    with psycopg.connect(url) as conn:
        pre_counts = {t: _count(conn, t) for t in sorted(before)}
    assert pre_counts["tailproof_tasks"] == 1 \
        and pre_counts["tailproof_task_queue"] == 1 \
        and pre_counts["tailproof_task_actions"] == 1 \
        and pre_counts["tailproof_investigations"] == 1, \
        f"migrate: task + investigation rows written, counts={pre_counts}"

    # ROLLBACK: drop only the 3 WS1 tables.
    with psycopg.connect(url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS tailproof_task_actions")
            cur.execute("DROP TABLE IF EXISTS tailproof_task_queue")
            cur.execute("DROP TABLE IF EXISTS tailproof_tasks")
    with psycopg.connect(url) as conn:
        after = _tables(conn)
        post_counts = {t: _count(conn, t) for t in sorted(after)}
    assert after == {
        "tailproof_investigations", "tailproof_sessions",
        "tailproof_comparisons", "tailproof_transcripts",
        # WS3 memory tables (5 Dec 2026): untouched by a WS1 rollback.
        "tailproof_token_profiles", "tailproof_investigation_history",
        # WS5 monitoring tables (5 Dec 2026): untouched by a WS1 rollback.
        "tailproof_monitor_subscriptions", "tailproof_monitor_observations",
        "tailproof_monitor_events", "tailproof_monitor_notifications",
        # G55-B identity table (5 Dec 2026): untouched by a WS1 rollback.
        "tailproof_identity_links",
        # WS7 health reporting table (6 Dec 2026): untouched by a
        # WS1 rollback.
        "tailproof_worker_heartbeats",
        # D telegram update-claim table (6 Dec 2026): untouched by a
        # WS1 rollback.
        "tailproof_telegram_updates",
    }, f"rollback: WS1 tables gone, 4 pre-existing + 2 WS3 + 4 WS5 + 1 G55-B + 1 WS7 + 1 D-telegram tables remain, remaining={sorted(after)}"
    assert all(post_counts[t] == pre_counts[t] for t in after), \
        f"rollback: pre-existing row counts unchanged, before={pre_counts} after={post_counts}"
    got = store.get_investigation(job["investigation_id"])
    assert got is not None and got["status"] == "completed" \
        and got["report"]["liquidity_observations"][0]["classification"] == "EXACT" \
        and got["report"]["liquidity_observations"][0][
            "boundary_liquidity_usd"].startswith("131859."), \
        "rollback: JOB investigation still retrievable, EXACT intact"

    # Migration is re-runnable: verify() recreates the WS1 tables.
    store2 = PostgresStore(url)
    store2.verify()
    with psycopg.connect(url) as conn:
        recreated = _tables(conn)
        ws1_empty = all(_count(conn, t) == 0 for t in (
            "tailproof_tasks", "tailproof_task_queue", "tailproof_task_actions"))
    assert recreated == before, \
        f"migrate: re-running verify() recreates WS1 tables, tables={sorted(recreated)}"
    assert ws1_empty, "migrate: recreated WS1 tables start empty"
    got2 = store2.get_investigation(job["investigation_id"])
    assert got2 is not None and got2["status"] == "completed", \
        "migrate: investigation still intact after re-migration"
