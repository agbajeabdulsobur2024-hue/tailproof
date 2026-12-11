"""R6 tests — conclusion updating on new evidence (11 Dec 2026).

When a follow-up investigation for the same mint completes, the
stored conclusion is re-evaluated deterministically from the
latest accepted evidence: the current conclusion updates, the
previous conclusion is preserved in history with provenance, an
unchanged conclusion records an explicit no-change revision, and
the prior record is annotated superseded. Assessment and verdict
stay independent (no verdict gate), pre-R1 records still serve
correctly, and defect records never regain the lock-unknown
phrase in the current conclusion.

Fixtures are synthetic records built from real field shapes
(tests/unit helpers) plus the real stored CASH record from
evidence/r1-validation/ — no new investigation, no provider
call. Synthetic fixtures prove the code runs; they are not
historical validation.
"""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.conclusion_revision import revise_stored_conclusion
from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore, new_investigation
from tailproof.report import (
    apply_conclusion_revision,
    conclusion_from_report_data,
    revise_conclusion,
)
from tests.backend.test_conclusion_api import (
    _away_report_with_stale_conclusion,
)
from tests.unit.test_conclusion import JOB_MINT, _complete_record
from tests.unit.test_conclusion_lean import _lock_pool, _lock_record
from tests.unit.test_r1_risk_conclusion import _base_record, _with_mint

_REPO = Path(__file__).resolve().parents[2]
_CASH_PATH = (
    _REPO
    / "evidence"
    / "r1-validation"
    / "01-CASH-dc5def94cebb49a496de2f35ca868f8d.json"
)
REVISED_AT = "2026-12-11T09:00:00Z"
LOCK_UNKNOWN = "no liquidity-lock check runs"


def _prior_report() -> dict:
    """Both authorities disabled; lock/share UNKNOWN (engine today)."""
    report = _with_mint(_base_record())
    report["conclusion"] = conclusion_from_report_data(report)
    return report


def _latest_report() -> dict:
    """Same token, new evidence: both authorities now present —
    two independent Material findings (Class A)."""
    report = _with_mint(
        _base_record(),
        mint_authority="Auth11111111111111111111111111111111",
        freeze_authority="Auth22222222222222222222222222222222",
    )
    report["conclusion"] = conclusion_from_report_data(report)
    return report


def _record(report: dict, *, investigation_id: str, created_at: str) -> dict:
    record = new_investigation(report["mint"], None)
    record.update({
        "investigation_id": investigation_id,
        "status": "completed",
        "verdict": report.get("verdict"),
        "verdict_reason": report.get("verdict_reason"),
        "report": report,
        "created_at": created_at,
        "updated_at": created_at,
    })
    return record


# -- Core revision ------------------------------------------------------


def test_revision_when_findings_change():
    prior, latest = _prior_report(), _latest_report()
    assert prior["conclusion"]["assessment"] == "Inconclusive"
    revised = apply_conclusion_revision(
        latest, prior,
        revised_at=REVISED_AT,
        prior_investigation_id="prior-id",
        source_investigation_id="latest-id",
        source="direct",
    )
    # Current conclusion reflects the latest accepted evidence,
    # derived by the same R1 builder.
    assert revised["conclusion"] == conclusion_from_report_data(latest)
    assert revised["conclusion"]["assessment"] == "High risk"
    assert revised["conclusion"]["direction"] == "towards_risk"
    revision = revised["conclusion_revision"]
    assert revision["changed"] is True
    assert revision["revised_at"] == REVISED_AT
    assert revision["prior_investigation_id"] == "prior-id"
    assert revision["source_investigation_id"] == "latest-id"
    assert revision["source"] == "direct"
    assert revision["previous_assessment"] == "Inconclusive"
    assert revision["current_assessment"] == "High risk"
    assert any(
        "Assessment changed from Inconclusive to High risk" in change
        for change in revision["changes"]
    )
    assert any(
        "Severity finding added: Mint authority present" in change
        for change in revision["changes"]
    )
    # Inputs are never mutated.
    assert "conclusion_revision" not in latest
    assert "conclusion_history" not in prior


def test_no_change_records_explicit_no_change_revision():
    prior = _prior_report()
    latest = copy.deepcopy(prior)
    revised = apply_conclusion_revision(
        latest, prior,
        revised_at=REVISED_AT,
        prior_investigation_id="prior-id",
        source_investigation_id="latest-id",
        source="monitoring",
    )
    revision = revised["conclusion_revision"]
    assert revision["changed"] is False
    assert revision["changes"] == []
    assert revision["previous_assessment"] == (
        revision["current_assessment"]
    )
    # Nothing appended to history; conclusion unchanged.
    assert revised["conclusion_history"] == []
    assert revised["conclusion"] == prior["conclusion"]


def test_history_preserved_and_carried_forward():
    first = _prior_report()
    second = apply_conclusion_revision(
        _latest_report(), first,
        revised_at=REVISED_AT,
        prior_investigation_id="id-1",
        source_investigation_id="id-2",
        source="direct",
    )
    assert len(second["conclusion_history"]) == 1
    entry = second["conclusion_history"][0]
    assert entry["conclusion"] == first["conclusion"]
    assert entry["investigation_id"] == "id-1"
    assert entry["superseded_by_investigation_id"] == "id-2"
    assert entry["superseded_at"] == REVISED_AT
    assert entry["changes"]

    # A third investigation (authorities disabled again) revises
    # back; both superseded conclusions stay inspectable, in order.
    third = apply_conclusion_revision(
        _prior_report(), second,
        revised_at="2026-12-12T09:00:00Z",
        prior_investigation_id="id-2",
        source_investigation_id="id-3",
        source="agent_runtime",
    )
    assert third["conclusion"]["assessment"] == "Inconclusive"
    history = third["conclusion_history"]
    assert len(history) == 2
    assert history[0]["conclusion"]["assessment"] == "Inconclusive"
    assert history[1]["conclusion"]["assessment"] == "High risk"
    assert history[1]["investigation_id"] == "id-2"


def test_assessment_verdict_independence_through_revision():
    """High risk beside INSUFFICIENT EVIDENCE, and the same
    assessment beside a checks-run verdict: the verdict neither
    gates nor alters the assessment, before or after revision."""
    prior = _prior_report()
    latest = _latest_report()
    latest["verdict"] = "INSUFFICIENT EVIDENCE"
    revised = apply_conclusion_revision(
        latest, prior, revised_at=REVISED_AT,
        prior_investigation_id="p", source_investigation_id="n",
        source="direct",
    )
    assert revised["conclusion"]["assessment"] == "High risk"
    assert revised["verdict"] == "INSUFFICIENT EVIDENCE"
    revision = revised["conclusion_revision"]
    assert revision["current_verdict"] == "INSUFFICIENT EVIDENCE"
    assert revision["previous_verdict"] == prior["verdict"]

    latest_checks_run = _latest_report()
    assert latest_checks_run["verdict"] != "INSUFFICIENT EVIDENCE"
    revised2 = apply_conclusion_revision(
        latest_checks_run, prior, revised_at=REVISED_AT,
        prior_investigation_id="p", source_investigation_id="n",
        source="direct",
    )
    assert revised2["conclusion"]["assessment"] == "High risk"
    # Stance never stronger than assessment/confidence justify:
    # the revised stance is the builder's own for this evidence.
    assert revised["conclusion"]["stance"] == (
        conclusion_from_report_data(latest)["stance"]
    )


def test_pre_r1_prior_preserved_verbatim_and_rederived():
    """A pre-R1 (D4 lean) stored conclusion: the previous
    conclusion is the R1 re-derivation the serve path shows, the
    verbatim stored dict is preserved in history, and the
    current conclusion carries no lean."""
    prior = _away_report_with_stale_conclusion(
        lock=_lock_record(pools=[_lock_pool(status="locked")])
    )
    latest = _latest_report()
    outcome = revise_conclusion(
        prior, latest, revised_at=REVISED_AT,
        prior_investigation_id="p", source_investigation_id="n",
        source="direct",
    )
    assert outcome["changed"] is True
    assert "lean" not in outcome["previous_conclusion"]
    assert "direction" in outcome["previous_conclusion"]
    assert "lean" not in outcome["current_conclusion"]
    entry = outcome["history_entry"]
    assert entry["stored_conclusion"] == prior["conclusion"]
    assert "lean" in entry["stored_conclusion"]


def test_defect_record_does_not_regain_lock_unknown_phrase():
    """Defect shape (854a831a / 43524a7c): lock determined in the
    stored lock record, §10 fact still UNKNOWN, stored conclusion
    listing lock-unknown. The revised current conclusion — and
    the re-derived previous one — must not carry the phrase."""
    prior = _away_report_with_stale_conclusion(
        lock=_lock_record(pools=[_lock_pool(status="locked")])
    )
    # Make the §10 fact stale-UNKNOWN, as on the defect records.
    for fact in prior["risk_facts"]:
        if fact["id"] == "liquidity_lock":
            fact["classification"] = "UNKNOWN"
    latest = copy.deepcopy(prior)
    latest.pop("conclusion", None)
    revised = apply_conclusion_revision(
        latest, prior, revised_at=REVISED_AT,
        prior_investigation_id="p", source_investigation_id="n",
        source="direct",
    )
    current_text = json.dumps(revised["conclusion"])
    assert LOCK_UNKNOWN not in current_text
    for entry in revised["conclusion_history"]:
        assert LOCK_UNKNOWN not in json.dumps(entry["conclusion"])


def test_real_cash_record_revises_against_itself_no_change():
    """The real stored CASH record (dc5def94): High risk beside
    INSUFFICIENT EVIDENCE. Re-evaluating it against identical
    evidence is an explicit no-change, assessment intact."""
    stored = json.loads(_CASH_PATH.read_text())
    report = stored["report"]
    revised = apply_conclusion_revision(
        copy.deepcopy(report), copy.deepcopy(report),
        revised_at=REVISED_AT,
        prior_investigation_id="dc5def94cebb49a496de2f35ca868f8d",
        source_investigation_id="dc5def94cebb49a496de2f35ca868f8d",
        source="direct",
    )
    assert revised["conclusion"]["assessment"] == "High risk"
    assert revised["conclusion_revision"]["changed"] is False
    assert revised["conclusion_revision"]["current_verdict"] == (
        "INSUFFICIENT EVIDENCE"
    )


# -- Store-facing hook ----------------------------------------------------


def test_revise_stored_conclusion_annotates_prior_superseded():
    store = MemoryStore()
    prior = _record(
        _prior_report(),
        investigation_id="prior-id",
        created_at="2026-12-10T09:00:00Z",
    )
    store.save_investigation(prior)
    latest = _record(
        _latest_report(),
        investigation_id="latest-id",
        created_at="2026-12-11T09:00:00Z",
    )
    store.save_investigation(latest)
    revision = revise_stored_conclusion(store, latest, "agent_runtime")
    assert revision["changed"] is True
    assert latest["report"]["conclusion"]["assessment"] == "High risk"
    assert len(latest["report"]["conclusion_history"]) == 1

    stored_prior = store.get_investigation("prior-id")
    superseded = stored_prior["report"]["conclusion_superseded_by"]
    assert superseded["investigation_id"] == "latest-id"
    assert superseded["changed"] is True
    assert superseded["current_assessment"] == "High risk"
    # The prior stored conclusion itself is preserved verbatim.
    assert stored_prior["report"]["conclusion"] == (
        prior["report"]["conclusion"]
    )


def test_revise_stored_conclusion_no_prior_is_noop():
    store = MemoryStore()
    latest = _record(
        _latest_report(),
        investigation_id="only-id",
        created_at="2026-12-11T09:00:00Z",
    )
    store.save_investigation(latest)
    assert revise_stored_conclusion(store, latest, "direct") is None
    assert "conclusion_revision" not in latest["report"]


def test_revise_stored_conclusion_ignores_other_mints_and_failed():
    store = MemoryStore()
    other = _prior_report()
    other["mint"] = "OtherMint1111111111111111111111111111111111"
    store.save_investigation(_record(
        other, investigation_id="other-id",
        created_at="2026-12-10T09:00:00Z",
    ))
    failed = _record(
        _prior_report(), investigation_id="failed-id",
        created_at="2026-12-10T10:00:00Z",
    )
    failed["status"] = "failed"
    store.save_investigation(failed)
    latest = _record(
        _latest_report(), investigation_id="latest-id",
        created_at="2026-12-11T09:00:00Z",
    )
    store.save_investigation(latest)
    assert revise_stored_conclusion(store, latest, "direct") is None


def test_could_not_run_follow_up_does_not_revise_or_supersede():
    """A could_not_run follow-up carries an incomplete report; it
    brings no accepted evidence, so it must not revise the
    stored conclusion, supersede the prior completed record, or
    append history — even when its report would change the
    assessment."""
    store = MemoryStore()
    prior = _record(
        _prior_report(),
        investigation_id="prior-id",
        created_at="2026-12-10T09:00:00Z",
    )
    store.save_investigation(prior)
    latest = _record(
        _latest_report(),
        investigation_id="could-not-run-id",
        created_at="2026-12-11T09:00:00Z",
    )
    latest["status"] = "could_not_run"
    store.save_investigation(latest)
    assert revise_stored_conclusion(store, latest, "direct") is None
    assert "conclusion_revision" not in latest["report"]
    assert "conclusion_history" not in latest["report"]
    stored_prior = store.get_investigation("prior-id")
    assert "conclusion_superseded_by" not in stored_prior["report"]
    assert stored_prior["report"]["conclusion"] == (
        prior["report"]["conclusion"]
    )


# -- API end-to-end (mocked engine, zero provider calls) -----------------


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


def test_follow_up_investigation_revises_conclusion_via_api(tmp_path):
    """A follow-up investigation completing through the shared
    starter revises the stored conclusion: the new record serves
    the current conclusion + history, the prior record serves
    its preserved conclusion marked superseded."""
    store = MemoryStore()
    store.save_investigation(_record(
        _prior_report(),
        investigation_id="prior-id",
        created_at="2026-12-10T09:00:00Z",
    ))

    def runner(mint, pool):
        report = _latest_report()
        return {
            "status": "completed",
            "pool": pool,
            "verdict": report["verdict"],
            "verdict_reason": report["verdict_reason"],
            "report_markdown": "# fake",
            "report": report,
            "evidence_entries": [],
            "coingecko_calls_this_run": 0,
        }

    # Seed known CoinGecko usage so the budget breaker lets the
    # mocked runner run (same pattern as tests/backend/test_api.py;
    # the runner itself makes zero provider calls).
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    app = create_app(
        config=_test_config(tmp_path), store=store,
        engine_runner=runner,
    )
    client = TestClient(app)
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    investigation_id = resp.json()["investigation_id"]
    deadline = time.time() + 10
    record = None
    while time.time() < deadline:
        record = client.get(
            f"/api/investigations/{investigation_id}"
        ).json()
        if record["status"] == "completed" and (
            record["report"].get("conclusion_revision")
        ):
            break
        time.sleep(0.05)
    assert record["status"] == "completed"
    report = record["report"]
    assert report["conclusion"]["assessment"] == "High risk"
    assert report["conclusion_revision"]["changed"] is True
    assert report["conclusion_revision"]["prior_investigation_id"] == (
        "prior-id"
    )
    assert len(report["conclusion_history"]) == 1
    assert report["conclusion_history"][0]["conclusion"][
        "assessment"
    ] == "Inconclusive"

    prior_served = client.get("/api/investigations/prior-id").json()
    assert prior_served["report"]["conclusion"]["assessment"] == (
        "Inconclusive"
    )
    assert prior_served["report"]["conclusion_superseded_by"][
        "current_assessment"
    ] == "High risk"
