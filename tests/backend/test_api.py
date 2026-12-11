"""Backend API endpoint tests (mocked engine for speed).

Covers: health (opt-in live usage + unavailable, never live by
default), investigate 202 + poll to completed, invalid mint 422,
unknown investigation 404, list ordering. The one live-engine test
lives in test_live_engine.py and is gated behind
TAILPROOF_LIVE_TEST=1. The no-live-cost /health behaviour is
covered in detail in test_health_usage.py.
"""

from __future__ import annotations

import logging
import time

import pytest
from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore, new_investigation

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
# Real JOB boundary tx (3 Dec 2026 live measurement). Test fakes that
# assert the $131,859.82 figure must cite this hash, not a fabrication
# (BEI-2026-12-04-01).
JOB_BOUNDARY_TX = (
    "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp"
)


def _fake_report(mint: str) -> dict:
    return {
        "mint": mint,
        "generated_at_utc": "2026-12-03T09:00:00Z",
        "verdict": "Checks run as described below; no risk conclusion is drawn.",
        "verdict_reason": (
            "Every liquidity measurement in this check classified EXACT "
            "under the current rules, and the identity is resolved."
        ),
        "identity": {
            "mint": mint,
            "name": "JOB",
            "symbol": "JOB",
            "decimals": 6,
            "confidence": "MEDIUM",
            "pools": [
                {
                    "address": JOB_POOL,
                    "name": "JOB / SOL",
                    "dex": "pumpswap",
                    "program": "pumpswap",
                    "pool_created_at": "2026-10-27T19:13:28Z",
                    "measurable_candidate": True,
                    "not_measured_reason": None,
                }
            ],
            "pools_complete": True,
        },
        "market": [
            {
                "pool": JOB_POOL,
                "trade_count": 999,
                "volume_usd": "53796.66",
                "volume_complete": False,
                # Real JOB value is "ok" ("PARTIAL" is not a real
                # TradesResult value — BEI-2026-12-04-01). "ok" only
                # means no trades were skipped for missing volume;
                # completeness is carried by volume_complete=false.
                "volume_data_quality": "ok",
            }
        ],
        "liquidity_observations": [
            {
                "pool": JOB_POOL,
                "token_mint": mint,
                # Real JOB boundary tx (BEI-2026-12-04-01): the fake
                # used a fabricated hash while asserting the real
                # $131,859.82 figure. The fake is labelled fake by
                # its report markdown; its refs must not be.
                "boundary_tx_hash": JOB_BOUNDARY_TX,
                "boundary_liquidity_usd": "131859.82",
                "side_gap_pct": "1.45",
                "classification": "EXACT",
                "classification_version": "2026-12-03.3",
                "classification_reasons": [],
                "walk_complete": True,
                "deposit_detection_verified": True,
                "lp_event_count": 0,
                "unknown_event_count": 0,
                "error": None,
                "evidence_refs": [
                    f"boundary tx {JOB_BOUNDARY_TX}",
                    f"pool {JOB_POOL}",
                ],
            }
        ],
        "errors": [],
        "evidence_entries": [
            {
                "filename": "20261203T090000Z_check-9Pq7aLAb.md",
                "sha256": "a" * 64,
                "label": "check-9Pq7aLAb",
            }
        ],
    }


def _fake_runner(mint: str, pool: str | None) -> dict:
    """Fast stand-in for the engine: instant completed investigation."""
    time.sleep(0.05)
    report = _fake_report(mint)
    return {
        "status": "completed",
        "pool": pool or JOB_POOL,
        "verdict": report["verdict"],
        "verdict_reason": report["verdict_reason"],
        "report_markdown": "# Tailproof check — fake\n\nVerdict: checks run.",
        "report": report,
        "evidence_entries": report["evidence_entries"],
        "coingecko_calls_this_run": 17,
        "error": None,
    }


def _test_config(tmp_path, health_live_usage: bool = False) -> BackendConfig:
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


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    # Breaker enforcement (BRK-2026-12-04-01): POST /api/investigate
    # refuses when CoinGecko usage is unknown. Seed the engine's
    # usage cache with the same value this fixture's live mock
    # returns, so the request reaches the runner.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    return test_client


def _poll_completed(client, investigation_id, timeout_s=10.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = client.get(f"/api/investigations/{investigation_id}")
        assert resp.status_code == 200
        record = resp.json()
        if record["status"] != "running":
            return record
        time.sleep(0.1)
    raise AssertionError(f"investigation {investigation_id} never completed")


def test_health_reports_live_coingecko_usage_only_when_opted_in(
    tmp_path, monkeypatch
):
    """Opt-in path: TAILPROOF_HEALTH_LIVE_USAGE=1 re-enables the live read.

    The default path never calls the live function (see
    test_health_usage.py); this test proves the opt-in still works
    with a mocked live call.
    """
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    config = _test_config(tmp_path, health_live_usage=True)
    app = create_app(
        config=config, store=MemoryStore(), engine_runner=_fake_runner
    )
    resp = TestClient(app).get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["coingecko"] == {
        "status": "live", "used": 4723, "limit": 500000,
    }
    # D-30 reporting intact on the opt-in path too.
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}


def test_health_reports_coingecko_unavailable_not_faked(client, monkeypatch):
    """Default path: no cached value → unavailable, live never called.

    The stub raises if invoked, so a live /key call would fail this
    test outright — the default /health must not make one.
    """
    # The shared client fixture seeds a known usage (so its
    # investigate calls reach the runner); this test needs the
    # opposite precondition — an empty cache — so /health reports
    # unavailable, never a faked value.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = None
        _key_cache["at"] = 0.0

    def _raise_if_called(config):
        raise AssertionError("live CoinGecko /key call from /health")

    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live", _raise_if_called
    )
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["coingecko"]["status"] == "unavailable"
    assert body["coingecko"]["used"] is None
    assert body["coingecko"]["limit"] == 500000
    # D-30 reporting intact: store + database still reported.
    assert body["store"] == "memory"
    assert body["database"] == {"status": "not_configured"}


def test_investigate_returns_202_immediately_then_completes(client):
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "running"
    investigation_id = body["investigation_id"]
    record = _poll_completed(client, investigation_id)
    assert record["status"] == "completed"
    assert record["mint"] == JOB_MINT
    assert record["pool"] == JOB_POOL
    assert record["verdict"].startswith("Checks run as described")
    assert record["verdict_reason"]
    assert record["report_markdown"].startswith("# Tailproof check")
    assert record["report"]["mint"] == JOB_MINT
    assert record["report"]["liquidity_observations"][0]["classification"] == "EXACT"
    assert record["evidence_entries"]
    assert record["coingecko_calls_this_run"] == 17
    assert record["duration_s"] is not None
    assert record["duration_s"] >= 0
    assert record["error"] is None


def test_investigate_with_explicit_pool(client):
    resp = client.post(
        "/api/investigate", json={"mint": JOB_MINT, "pool": JOB_POOL}
    )
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    assert record["pool"] == JOB_POOL


def test_investigate_invalid_mint_422(client):
    for bad in ("not-a-mint", "", "0" * 31, "l" * 40, "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump!"):
        resp = client.post("/api/investigate", json={"mint": bad})
        assert resp.status_code == 422, bad
        assert resp.json()["detail"]
    # No investigation was created for the bad mints.
    assert client.get("/api/investigations").json() == []


def test_get_unknown_investigation_404(client):
    resp = client.get("/api/investigations/does-not-exist")
    assert resp.status_code == 404


def test_list_investigations_newest_first(client):
    store = client.store
    from backend.store import new_investigation

    older = new_investigation(JOB_MINT, None)
    older["created_at"] = "2026-12-03T09:00:00Z"
    older["status"] = "completed"
    newer = new_investigation(JOB_MINT, None)
    newer["created_at"] = "2026-12-03T10:00:00Z"
    newer["status"] = "completed"
    store.save_investigation(older)
    store.save_investigation(newer)
    resp = client.get("/api/investigations")
    assert resp.status_code == 200
    items = resp.json()
    assert [i["investigation_id"] for i in items] == [
        newer["investigation_id"],
        older["investigation_id"],
    ]
    assert all("verdict" in i for i in items)


def test_investigate_engine_failure_marks_failed(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )

    def _failing_runner(mint, pool):
        raise ValueError(
            f"pool {pool} is not a discovered base-side pool for mint {mint}"
        )

    app = create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=_failing_runner,
    )
    failing = TestClient(app)
    resp = failing.post(
        "/api/investigate", json={"mint": JOB_MINT, "pool": "BadPool11111111111111111111111111111"}
    )
    assert resp.status_code == 202
    record = _poll_completed(failing, resp.json()["investigation_id"])
    assert record["status"] == "failed"
    # The stored error is the plain-language kind (audit §3) — the
    # engine's raw ValueError message must not leak into the record.
    assert (
        "That pool wasn't found among this token's discovered pools"
        in record["error"]
    )
    assert "not a discovered base-side pool" not in record["error"]
    assert record["report"] is None
    assert record["verdict"] is None

class _FlakySaveStore(MemoryStore):
    """Fails the 2nd, 3rd and 4th saves: the terminal save, its
    retry, and the WS6 completion hook's save.

    The initial "running" save (call 1) succeeds; the terminal save
    after the runner completes (call 2) and the retry (call 3)
    raise; the completion hook's classification-attach save (call
    4, WS6) raises too — it runs in the same failure window and
    is swallowed by the hook. Later saves succeed, so a restart
    reconciliation can still persist the failed status.
    """

    def __init__(self):
        super().__init__()
        self.save_calls = 0

    def save_investigation(self, record):
        self.save_calls += 1
        if self.save_calls in (2, 3, 4):
            raise RuntimeError("simulated store failure")
        return super().save_investigation(record)


def test_investigation_terminal_save_failure_is_logged_and_reconciled(
    tmp_path, monkeypatch, caplog
):
    """Regression: a failed terminal save left the record "running" forever.

    Live defect (3 Dec 2026): if the final save raised, the
    exception escaped the daemon thread uncaught — status stuck at
    "running", nothing logged. Now the save is retried once and the
    failure is logged loudly, and a restart reconciliation marks
    the orphaned record "failed" with a retry instruction.
    """
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    # Breaker enforcement (BRK-2026-12-04-01): POST /api/investigate
    # refuses when CoinGecko usage is unknown. Seed the engine's
    # usage cache with the same value this test's live mock returns,
    # so the request reaches the runner.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    # The reconciliation log is INFO; capture it.
    caplog.set_level(logging.INFO, logger="tailproof.backend")
    store = _FlakySaveStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    investigation_id = resp.json()["investigation_id"]
    # The runner finishes in ~0.05s; wait for the thread to attempt
    # the terminal save (call 2), the retry (call 3) and the WS6
    # completion hook's save (call 4).
    deadline = time.monotonic() + 5
    while store.save_calls < 4 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert store.save_calls == 4
    assert "investigation_save_failed" in caplog.text
    # The stored record is still "running": both terminal saves
    # failed, and nothing else could have persisted the outcome.
    record = store.get_investigation(investigation_id)
    assert record["status"] == "running"

    # Simulate a restart: a fresh app over the same store reconciles
    # the orphaned record instead of leaving it "running" forever.
    create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    record = store.get_investigation(investigation_id)
    assert record["status"] == "failed"
    assert "restart" in record["error"]
    assert "please retry" in record["error"]
    assert "investigation_reconciled" in caplog.text


def test_startup_reconciliation_leaves_completed_records_alone(
    tmp_path, monkeypatch
):
    """Reconciliation marks only "running" records; completed stay completed."""
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    store = MemoryStore()
    orphan = new_investigation(JOB_MINT, None)
    store.save_investigation(orphan)
    done = new_investigation(JOB_MINT, None)
    done["status"] = "completed"
    store.save_investigation(done)
    create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    assert (
        store.get_investigation(orphan["investigation_id"])["status"]
        == "failed"
    )
    assert (
        store.get_investigation(done["investigation_id"])["status"]
        == "completed"
    )

def test_investigation_timeout_reaches_terminal_failed_state(
    tmp_path, monkeypatch
):
    """P0: a runner that never returns must not leave "running" forever.

    The background run is bounded by INVESTIGATION_TIMEOUT_S; on
    timeout the record is "failed" with a timeout error and the
    user can retry. The test patches the timeout short so the
    suite does not wait 600s.
    """
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    # Breaker enforcement (BRK-2026-12-04-01): POST /api/investigate
    # refuses when CoinGecko usage is unknown. Seed the engine's
    # usage cache with the same value this test's live mock returns,
    # so the request reaches the runner.
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    # WS6: the starter (and its timeout constant) moved to
    # backend/investigation_starter.py with no behaviour change;
    # the patch target moves with it.
    monkeypatch.setattr(
        "backend.investigation_starter.INVESTIGATION_TIMEOUT_S", 0.5
    )

    def _never_returns(mint, pool):
        time.sleep(10)
        return {"status": "completed"}

    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_never_returns,
    )
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    investigation_id = resp.json()["investigation_id"]
    record = _poll_completed(client, investigation_id, timeout_s=5.0)
    assert record["status"] == "failed"
    assert "timed out" in record["error"]
    assert "please retry" in record["error"]
    # The orphaned worker thread cannot resurrect the record: it
    # finished (or is still sleeping) with nobody reading its
    # result, and the stored record stays failed.
    time.sleep(0.2)
    assert (
        store.get_investigation(investigation_id)["status"] == "failed"
    )
