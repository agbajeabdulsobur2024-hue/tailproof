"""API tests for the L1 conclusion block served on stored records.

GET /api/investigations/{id} derives the conclusion at serve time for
records completed before the conclusion existed (the retired 3 Dec
JOB record included), from the stored report dict itself — the stored
record is never rewritten and the frozen judge fixture route is untouched.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.judge import (
    RETIRED_JOB_INVESTIGATION_ID,
    build_retired_job_record,
)
from backend.main import create_app
from backend.store import MemoryStore
from tailproof.report import (
    conclusion_from_report_data,
    rederive_conclusion_for_serve,
)
from tests.unit.test_conclusion import _complete_record
from tests.unit.test_conclusion_lean import (
    LOCK_UNKNOWN_PHRASE,
    _lean,
    _lock_pool,
    _lock_record,
    _mint,
)
from tests.unit.test_r1_risk_conclusion import _fact

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
STANCE = "insufficient information to make a reliable assessment"
# A synthetic investigation id for the contradiction fixtures
# (distinct from the seeded JOB record's id).
CONTRADICTION_ID = "aaaaaaaabbbbbbbbccccccccdddddddd"
NO_LOCK_ID = "eeeeeeeeffffffff0000000011111111"


def _away_report_with_stale_conclusion(*, lock):
    """A complete record leaning away from identified risk whose
    STORED conclusion was built before the lock fix — so it still
    claims the lock status is unknown — plus the given lock
    record. That is the exact shape of the live contradictory
    records (854a831ad69e498689e0c3208df129c5 /
    43524a7ca6214cfcad5022066630de63): a determined LOCKED pool in
    the stored lock record beside a stored conclusion that says
    no lock check runs.

    The stale conclusion is a legacy D4-shaped dict built by
    hand: on the merged tree conclusion_from_report_data returns
    the R1 shape (no "lean" key), so it can no longer build one.
    Its lean is the real D4 lean on the base record (no lock
    record yet) — direction away, with the false lock-unknown
    phrase in unresolved. The other top-level fields are the
    legacy D4 constants; only the lean is ever read by the
    serve-time contradiction check, and the re-derivation
    replaces the whole conclusion.

    The stored §10 facts are as build_report emits them for the
    same lock input — the §10 fact and the lock record come from
    one lock argument in one build_report call, so they always
    agree: liquidity_lock OBSERVED when the lock record
    determines a pool, UNKNOWN when it does not; the deployer
    share genuinely UNKNOWN; the two authority facts VERIFIED
    (both authorities disabled on the mint record). R1 derives
    its material unknowns from these facts, so the served
    re-derivation drops the false lock question exactly when
    they say OBSERVED — as on the live records."""
    base = _complete_record()
    base["solana_mint"] = _mint()
    lean = _lean(base)
    assert lean["direction"] == "away_from_identified_risk"
    assert LOCK_UNKNOWN_PHRASE in lean["unresolved"]
    stale = {
        "assessment": "Inconclusive",
        "summary": "Legacy D4 conclusion stored before the lock fix.",
        "stance": "insufficient information to make a reliable assessment",
        "confidence": {"level": "limited", "basis": "legacy D4 basis"},
        "meaning": {
            "established": [],
            "not_established": [],
            "why_caution": "legacy D4",
        },
        "reasons": [],
        "lean": lean,
    }
    base["risk_facts"] = [
        _fact(
            "liquidity_lock",
            "OBSERVED" if lock is not None else "UNKNOWN",
        ),
        _fact("deployer_share", "UNKNOWN"),
        _fact("mint_authority", "VERIFIED"),
        _fact("freeze_authority", "VERIFIED"),
    ]
    report = dict(base, conclusion=stale)
    if lock is not None:
        report["liquidity_lock"] = lock
    return report


def _test_config(tmp_path) -> BackendConfig:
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


def _client_with_retired_job(tmp_path) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    store.save_investigation(build_retired_job_record())
    app = create_app(config=_test_config(tmp_path), store=store)
    return TestClient(app), store


def test_retired_job_served_with_d0_conclusion(tmp_path):
    """The stored JOB record has no conclusion key; the served record
    carries the founder-approved D0 conclusion derived from it."""
    client, _store = _client_with_retired_job(tmp_path)
    resp = client.get(f"/api/investigations/{RETIRED_JOB_INVESTIGATION_ID}")
    assert resp.status_code == 200
    conclusion = resp.json()["report"]["conclusion"]
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "not_established"
    assert "lean" not in conclusion
    assert conclusion["stance"] == STANCE
    assert conclusion["confidence"]["level"] == "limited"
    assert conclusion["confidence"]["basis"] == (
        "Identity confidence is MEDIUM (moderate); 1 of 17 "
        "discovered pools measured (6%, limited); first-24h volume "
        "is a partial lower bound and 2 material fact(s) are unknown "
        "(limited). Confidence is capped at limited because the "
        "liquidity-lock status could change the assessment."
    )
    assert conclusion["coverage"] == {
        "pools_measured": 1,
        "pools_discovered": 17,
        "volume_complete": False,
        "material_unknown_count": 2,
    }
    assert conclusion["unresolved"][0].startswith("Liquidity lock status")
    assert [r["title"] for r in conclusion["reasons"]] == [
        "16 of 17 discovered pools unmeasured",
        "First-24h volume is a partial lower bound",
        "Identity confidence capped at MEDIUM",
    ]
    assert "$131,859.82" in conclusion["summary"]
    assert "$53,796.66" in conclusion["summary"]


def test_serve_time_derivation_does_not_rewrite_the_store(tmp_path):
    """Copy-on-write: the stored record keeps no conclusion key after
    the endpoint derived one for the response."""
    client, store = _client_with_retired_job(tmp_path)
    assert "conclusion" not in store.get_investigation(
        RETIRED_JOB_INVESTIGATION_ID
    )["report"]
    resp = client.get(f"/api/investigations/{RETIRED_JOB_INVESTIGATION_ID}")
    assert resp.status_code == 200
    assert "conclusion" in resp.json()["report"]
    assert "conclusion" not in store.get_investigation(
        RETIRED_JOB_INVESTIGATION_ID
    )["report"]


def test_record_with_conclusion_is_served_unchanged(tmp_path):
    """A record that already carries a conclusion (a fresh report) is
    served verbatim — the endpoint never recomputes over it."""
    store = MemoryStore()
    record = build_retired_job_record()
    marker = {"assessment": "Inconclusive", "marker": "already-present"}
    record["report"] = {**record["report"], "conclusion": marker}
    store.save_investigation(record)
    app = create_app(config=_test_config(tmp_path), store=store)
    resp = TestClient(app).get(f"/api/investigations/{RETIRED_JOB_INVESTIGATION_ID}")
    assert resp.status_code == 200
    assert resp.json()["report"]["conclusion"] == marker


def test_stored_lock_contradiction_is_rederived_at_serve_time(tmp_path):
    """A stored conclusion that contradicts its own stored lock
    record is re-derived at serve time (copy on write): the served
    conclusion drops the false unknown and nothing else changes;
    the stored record keeps the stale conclusion."""
    store = MemoryStore()
    record = build_retired_job_record()
    report = _away_report_with_stale_conclusion(
        lock=_lock_record(pools=[_lock_pool(status="locked")])
    )
    record = {**record, "investigation_id": CONTRADICTION_ID,
              "report": report}
    store.save_investigation(record)
    app = create_app(config=_test_config(tmp_path), store=store)
    resp = TestClient(app).get(f"/api/investigations/{CONTRADICTION_ID}")
    assert resp.status_code == 200
    served = resp.json()["report"]["conclusion"]
    stale = report["conclusion"]
    # The served conclusion is the R1 derivation of the stored
    # dict (no "lean" key): the false lock-unknown is gone, the
    # direction the stale lean carried is preserved, and the
    # genuinely-unknown deployer question stays.
    assert "lean" not in served
    assert served["assessment"] == "Inconclusive"
    assert served["direction"] == stale["lean"]["direction"]
    assert served == conclusion_from_report_data(report)
    assert not any(
        "liquidity lock status" in phrase.lower()
        for phrase in served["unresolved"]
    )
    assert any(
        "deployer" in phrase.lower() for phrase in served["unresolved"]
    )
    assert served["coverage"]["material_unknown_count"] == 1
    # Copy on write: the store still holds the stale conclusion.
    assert store.get_investigation(CONTRADICTION_ID)["report"][
        "conclusion"
    ] == stale


def test_stored_conclusion_without_determined_lock_is_served_verbatim(
    tmp_path,
):
    """No determined pool, no re-derivation: an R1-shaped stored
    conclusion that (correctly) says the lock status is unknown
    is served verbatim, phrase included — unknown stays unknown.

    The pre-R1 (D4 lean) fixture this test used to serve verbatim
    is re-derived on the merged tree — the lane's deliberately
    changed behaviour — so the verbatim case is now built
    R1-shaped (``direction``, no ``lean``). The re-derivation of
    that same pre-R1 fixture still carries the lock-unknown
    phrase, so unknown stays unknown through re-derivation too.
    The phrase check is case-insensitive: R1 capitalises the
    phrase as a sentence start and appends "Answering this could
    change the assessment.", the D4 wording is otherwise exact.
    """
    store = MemoryStore()
    record = build_retired_job_record()
    report = _away_report_with_stale_conclusion(lock=None)
    # The pre-R1 stored conclusion is re-derived at serve time;
    # the re-derived conclusion still says the lock is unknown.
    rederived = rederive_conclusion_for_serve(report)
    assert "lean" not in rederived
    assert rederived["direction"] == "away_from_identified_risk"
    assert any(
        LOCK_UNKNOWN_PHRASE.lower() in phrase.lower()
        for phrase in rederived["unresolved"]
    )
    # The verbatim case is that R1-shaped conclusion: no lean, a
    # direction, not pre-R1 and not lock-contradicted, so the
    # serve path leaves it untouched.
    report = {**report, "conclusion": rederived}
    record = {**record, "investigation_id": NO_LOCK_ID,
              "report": report}
    store.save_investigation(record)
    app = create_app(config=_test_config(tmp_path), store=store)
    resp = TestClient(app).get(f"/api/investigations/{NO_LOCK_ID}")
    assert resp.status_code == 200
    assert resp.json()["report"]["conclusion"] == report["conclusion"]
    assert any(
        LOCK_UNKNOWN_PHRASE.lower() in phrase.lower()
        for phrase in resp.json()["report"]["conclusion"]["unresolved"]
    )
    # Copy on write: the store still holds the same conclusion.
    assert store.get_investigation(NO_LOCK_ID)["report"][
        "conclusion"
    ] == report["conclusion"]
