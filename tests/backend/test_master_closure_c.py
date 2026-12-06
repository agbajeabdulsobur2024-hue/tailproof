"""Master-closure workstream C: C1 comparison context + C3 list coverage.

C1 (M-01): POST /api/assistant accepts a per-turn ``comparison``
pair naming two completed investigations. Both ids are validated
server-side (unknown -> 404, running/failed -> 400, same id twice
-> 400, one id only -> 422); the pair grounds the turn in BOTH
stored reports (plan, LLM summary, evidence refs, response echo)
and is never written to the session by the request path.

C3: GET /api/investigations carries an additive
``evidence_coverage`` projection from the stored WS3
classification (None when unclassified); no ``objective`` field
is added — no objective is stored on an investigation record.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.agent_classification import classify_report
from backend.assistant import AssistantReply
from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore, new_investigation, new_session
from test_api import (
    JOB_MINT,
    JOB_POOL,
    _fake_report,
    _fake_runner,
    _poll_completed,
    _test_config,
)
from test_assistant import OTHER_MINT, ScriptedProvider

COMPARE_MESSAGE = "Explain the differences between JOB and the other token."


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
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


def _completed(client, mint: str) -> dict:
    resp = client.post("/api/investigate", json={"mint": mint})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    return record


def _two_completed(client) -> tuple[dict, dict]:
    """Two completed investigations with distinguishable figures.

    A is the fake JOB report (999 trades, $131,859.82 EXACT). B is
    the same shape for the other mint, mutated to 7 trades and a
    $100.00 boundary value so a slot-A-only answer cannot pass:
    a genuine two-report reply must carry both figures.
    """
    record_a = _completed(client, JOB_MINT)
    record_b = _completed(client, OTHER_MINT)
    report_b = record_b["report"]
    report_b["market"][0]["trade_count"] = 7
    report_b["market"][0]["volume_usd"] = "100.00"
    report_b["liquidity_observations"][0]["boundary_liquidity_usd"] = (
        "100.00"
    )
    record_b["report"] = report_b
    client.store.save_investigation(record_b)
    return record_a, record_b


def _no_provider(monkeypatch):
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: None
    )


def _comparison_body(record_a, record_b, **extra):
    body = {
        "investigation_id": record_a["investigation_id"],
        "message": COMPARE_MESSAGE,
        "comparison": {
            "investigation_a_id": record_a["investigation_id"],
            "investigation_b_id": record_b["investigation_id"],
        },
    }
    body.update(extra)
    return body


# -- C1: the happy path ----------------------------------------------------


def test_comparison_context_answers_from_both_reports(
    client, monkeypatch
):
    """M-01 fixed (deterministic path): the reply quotes BOTH
    stored reports — both trade counts, both slots in the plan,
    evidence refs from both mints, and the comparison echo.
    """
    _no_provider(monkeypatch)
    record_a, record_b = _two_completed(client)
    resp = client.post(
        "/api/assistant", json=_comparison_body(record_a, record_b)
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert "cannot be made from a single report" not in body["reply"]
    # Both reports' figures appear: slot A (999) AND slot B (7).
    assert "999" in body["reply"]
    assert "7" in body["reply"]
    # The plan ran compare_tokens with exactly the supplied pair.
    compare_calls = [
        c for c in body["tool_calls"] if c["name"] == "compare_tokens"
    ]
    assert len(compare_calls) == 1
    assert compare_calls[0]["arguments"] == {
        "investigation_a_id": record_a["investigation_id"],
        "investigation_b_id": record_b["investigation_id"],
    }
    # Evidence is attributed to both reports (both mints cited).
    assert f"mint {JOB_MINT}" in body["evidence_refs"]
    assert f"mint {OTHER_MINT}" in body["evidence_refs"]
    # The response echoes the server-validated pair.
    assert body["comparison_context"]["slot_a"]["investigation_id"] == (
        record_a["investigation_id"]
    )
    assert body["comparison_context"]["slot_b"]["investigation_id"] == (
        record_b["investigation_id"]
    )
    assert body["comparison_context"]["status"] in (
        "complete",
        "partial",
    )
    # A comparison turn concerns no task.
    assert body["task_id"] is None
    assert body["task_state"] is None


def test_comparison_context_llm_path_grounded_in_both_reports(
    client, monkeypatch
):
    """M-01 fixed (LLM path): the prompt summary names both slots
    and the evidence union cites both mints — the model cannot
    answer from slot A alone because slot B is in its context.
    """
    record_a, record_b = _two_completed(client)
    seen: dict = {}

    def _first(messages):
        seen["messages"] = messages
        return AssistantReply(
            text="Slot A has more trades than slot B.",
            provider="fake-llm",
        )

    provider = ScriptedProvider(_first, "Slot A has more trades.")
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant", json=_comparison_body(record_a, record_b)
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "fake-llm"
    assert body["fallback"] is False
    prompt = "\n".join(m.get("content", "") for m in seen["messages"])
    assert record_a["investigation_id"] in prompt
    assert record_b["investigation_id"] in prompt
    assert "slot B" in prompt
    assert f"mint {JOB_MINT}" in body["evidence_refs"]
    assert f"mint {OTHER_MINT}" in body["evidence_refs"]
    assert body["comparison_context"]["slot_a"]["investigation_id"] == (
        record_a["investigation_id"]
    )


def test_comparison_context_without_session_slots_still_works(
    client, monkeypatch
):
    """The pair works on a brand-new session: no prior slot state
    is needed, and none is assumed."""
    _no_provider(monkeypatch)
    record_a, record_b = _two_completed(client)
    body = _comparison_body(record_a, record_b)
    body.pop("investigation_id")
    resp = client.post("/api/assistant", json=body)
    assert resp.status_code == 200
    assert "999" in resp.json()["reply"]
    assert "7" in resp.json()["reply"]


def test_per_turn_pair_overrides_session_slots(client, monkeypatch):
    """A per-turn pair wins over stored session slots: the plan's
    compare_tokens call carries the requested order (B, A), not
    the session's (A, B)."""
    _no_provider(monkeypatch)
    record_a, record_b = _two_completed(client)
    first = client.post(
        "/api/assistant", json=_comparison_body(record_a, record_b)
    )
    assert first.status_code == 200
    session_id = first.json()["session_id"]
    swapped = _comparison_body(record_a, record_b)
    swapped["session_id"] = session_id
    swapped["comparison"] = {
        "investigation_a_id": record_b["investigation_id"],
        "investigation_b_id": record_a["investigation_id"],
    }
    swapped["investigation_id"] = record_b["investigation_id"]
    resp = client.post("/api/assistant", json=swapped)
    assert resp.status_code == 200
    compare_calls = [
        c for c in resp.json()["tool_calls"]
        if c["name"] == "compare_tokens"
    ]
    assert compare_calls[0]["arguments"] == {
        "investigation_a_id": record_b["investigation_id"],
        "investigation_b_id": record_a["investigation_id"],
    }


# -- C1: no client-controlled session mutation ------------------------------


def test_comparison_context_is_not_persisted_to_session(
    client, monkeypatch
):
    """A non-comparison question carrying a pair must NOT write
    the pair into the session: the pair is per-turn only. The
    ambiguous-field rule still applies to the turn itself (it
    asks which token is meant), but the stored session keeps
    empty slots afterwards."""
    _no_provider(monkeypatch)
    record_a, record_b = _two_completed(client)
    resp = client.post(
        "/api/assistant",
        json={
            "message": "What is its liquidity?",
            "investigation_id": record_a["investigation_id"],
            "comparison": {
                "investigation_a_id": record_a["investigation_id"],
                "investigation_b_id": record_b["investigation_id"],
            },
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "does not say which one" in body["reply"]
    session = client.store.get_session(body["session_id"])
    assert session["comparison"]["slot_a"] is None
    assert session["comparison"]["slot_b"] is None
    # The echo is present (the turn carried a pair) even though
    # nothing was persisted.
    assert body["comparison_context"]["slot_a"]["investigation_id"] == (
        record_a["investigation_id"]
    )


# -- C1: missing / stale / invalid references -------------------------------


def test_comparison_unknown_investigation_404(client, monkeypatch):
    _no_provider(monkeypatch)
    record_a, _ = _two_completed(client)
    for pair in (
        {"investigation_a_id": "does-not-exist",
         "investigation_b_id": record_a["investigation_id"]},
        {"investigation_a_id": record_a["investigation_id"],
         "investigation_b_id": "does-not-exist"},
    ):
        resp = client.post(
            "/api/assistant",
            json={
                "message": COMPARE_MESSAGE,
                "comparison": pair,
            },
        )
        assert resp.status_code == 404, pair
        assert "unknown investigation" in resp.json()["detail"]


def test_comparison_same_investigation_twice_400(client, monkeypatch):
    _no_provider(monkeypatch)
    record_a, _ = _two_completed(client)
    resp = client.post(
        "/api/assistant",
        json={
            "message": COMPARE_MESSAGE,
            "comparison": {
                "investigation_a_id": record_a["investigation_id"],
                "investigation_b_id": record_a["investigation_id"],
            },
        },
    )
    assert resp.status_code == 400
    assert "two different investigations" in resp.json()["detail"]


def test_comparison_one_id_only_422(client, monkeypatch):
    _no_provider(monkeypatch)
    record_a, _ = _two_completed(client)
    resp = client.post(
        "/api/assistant",
        json={
            "message": COMPARE_MESSAGE,
            "comparison": {
                "investigation_a_id": record_a["investigation_id"],
            },
        },
    )
    assert resp.status_code == 422


def test_comparison_running_or_failed_slot_400(client, monkeypatch):
    _no_provider(monkeypatch)
    record_a, record_b = _two_completed(client)
    running = new_investigation(JOB_MINT, None)
    running["status"] = "running"
    client.store.save_investigation(running)
    failed = new_investigation(OTHER_MINT, None)
    failed["status"] = "failed"
    failed["error"] = "boom"
    client.store.save_investigation(failed)
    for pair in (
        {"investigation_a_id": running["investigation_id"],
         "investigation_b_id": record_b["investigation_id"]},
        {"investigation_a_id": record_a["investigation_id"],
         "investigation_b_id": failed["investigation_id"]},
    ):
        resp = client.post(
            "/api/assistant",
            json={"message": COMPARE_MESSAGE, "comparison": pair},
        )
        assert resp.status_code == 400, pair


def test_comparison_third_investigation_or_mint_400(client, monkeypatch):
    """No accidental substitution: investigation_id / mint naming
    a third token alongside the pair is refused, not silently
    re-resolved to slot A."""
    _no_provider(monkeypatch)
    record_a, record_b = _two_completed(client)
    record_c = _completed(client, JOB_MINT)
    assert record_c["investigation_id"] not in (
        record_a["investigation_id"],
        record_b["investigation_id"],
    )
    resp = client.post(
        "/api/assistant",
        json=_comparison_body(
            record_a, record_b,
            investigation_id=record_c["investigation_id"],
        ),
    )
    assert resp.status_code == 400
    resp = client.post(
        "/api/assistant",
        json=_comparison_body(
            record_a, record_b, mint=OTHER_MINT,
            investigation_id=record_b["investigation_id"],
        ),
    )
    # OTHER_MINT is slot B's mint: allowed (200) — it names a
    # slot, not a third token.
    assert resp.status_code == 200


def test_comparison_stale_pair_still_answers_as_partial(
    client, monkeypatch
):
    """Stale references are not refused: a pair older than 24h
    answers with status partial and per-slot staleness stated."""
    _no_provider(monkeypatch)
    record_a, record_b = _two_completed(client)
    for record in (record_a, record_b):
        record["created_at"] = "2026-12-01T09:00:00Z"
        client.store.save_investigation(record)
    resp = client.post(
        "/api/assistant", json=_comparison_body(record_a, record_b)
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "999" in body["reply"]
    assert "7" in body["reply"]
    assert body["comparison_context"]["status"] == "partial"
    assert body["comparison_context"]["staleness"]["slot_a_stale"] is True
    assert body["comparison_context"]["staleness"]["slot_b_stale"] is True


# -- C3: investigation list evidence coverage --------------------------------


def test_list_carries_evidence_coverage_from_stored_classification(
    client,
):
    """A completed, classified record projects its five coverage
    areas + claim counts; a running record carries None (never a
    zero-filled fabrication)."""
    record = _completed(client, JOB_MINT)
    assert record.get("classification") is not None
    running = new_investigation(JOB_MINT, None)
    running["status"] = "running"
    client.store.save_investigation(running)
    resp = client.get("/api/investigations")
    assert resp.status_code == 200
    items = {
        i["investigation_id"]: i for i in resp.json()
    }
    done = items[record["investigation_id"]]
    coverage = done["evidence_coverage"]
    assert coverage is not None
    assert [a["area"] for a in coverage["areas"]] == [
        "token_identity",
        "pool_discovery",
        "market_context",
        "liquidity_measurement",
        "on_chain_evidence",
    ]
    assert all(
        a["status"]
        in ("available", "partial", "unavailable", "not_collected")
        for a in coverage["areas"]
    )
    # Claim counts reconcile exactly with the stored classification
    # (the fake report carries no findings, so its claims list is
    # empty — counts sum to its length, never to invented claims).
    assert sum(coverage["claims_by_classification"].values()) == len(
        record["classification"]["claims"]
    )
    assert items[running["investigation_id"]]["evidence_coverage"] is None
    # Existing fields are untouched (backward-compatible).
    assert done["completion_status"] is not None
    assert done["mint"] == JOB_MINT
    assert done["status"] == "completed"


def test_list_legacy_unclassified_record_has_null_coverage(client):
    """A completed record with no stored classification (legacy
    shape) reports null coverage, not invented zeros."""
    legacy = new_investigation(JOB_MINT, None)
    legacy["status"] = "completed"
    legacy["report"] = _fake_report(JOB_MINT)
    client.store.save_investigation(legacy)
    resp = client.get("/api/investigations")
    assert resp.status_code == 200
    items = {
        i["investigation_id"]: i for i in resp.json()
    }
    assert items[legacy["investigation_id"]]["evidence_coverage"] is None


def test_list_has_no_objective_field(client):
    """C3 assessment outcome: no objective is stored on an
    investigation record, so the list invents none — the field
    is absent rather than null-filled."""
    _completed(client, JOB_MINT)
    resp = client.get("/api/investigations")
    assert resp.status_code == 200
    assert resp.json()
    assert all("objective" not in item for item in resp.json())


def test_evidence_coverage_projection_unit():
    """The projection is a pure function of the stored
    classification: areas in order, claims counted by label."""
    classification = classify_report(_fake_report(JOB_MINT))
    from backend.main import _evidence_coverage_summary

    summary = _evidence_coverage_summary(classification)
    assert summary is not None
    assert len(summary["areas"]) == 5
    assert sum(summary["claims_by_classification"].values()) == len(
        classification["claims"]
    )
    assert _evidence_coverage_summary({}) is None
    assert _evidence_coverage_summary({"coverage": [], "claims": []}) == {
        "areas": [],
        "claims_by_classification": {},
    }
