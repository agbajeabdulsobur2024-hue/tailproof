"""AI investigator end-to-end tests (mocked provider only).

Covers: the deterministic path executes the plan's tools and
returns plan / tool_results / interpretation; the two Groq
evaluation defects (4 Dec 2026) — (1) the deterministic reply
and the LLM-path pool appendix list ALL identified-only pools,
(2) a VERIFIED-claiming LLM reply carries evidence refs;
follow-up context retention via D7 transcript seeding with a
fresh session id; transcript persistence; and the Gemini-only
environment resolving to no provider (Gemini hard-excluded,
6 Dec 2026).

No live LLM calls. Persistence here is the MemoryStore path
through the API; the live Postgres round-trip is covered by the
gated suite in tests/backend/test_store_live.py
(TAILPROOF_LIVE_POSTGRES=1 + DATABASE_URL), not re-run here.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.assistant import AssistantReply
from backend.main import create_app
from backend.store import MemoryStore
from test_api import (
    JOB_MINT,
    JOB_POOL,
    _fake_runner,
    _poll_completed,
    _test_config,
)
from test_assistant import (
    RecordingProvider,
    _17_pool_record,
    _completed_investigation,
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


def test_compact_market_overview_parses_numeric_strings(client, monkeypatch):
    """Regression (live, 4 Dec 2026): the real JOB record stores
    volume_usd as a string, so the compact trace reported
    total_volume_usd 0.0 for a real $53,796.66 total."""
    from backend.assistant import _compact_tool_result

    compact = _compact_tool_result(
        "get_market_overview",
        {
            "mint": JOB_MINT,
            "verdict": "Checks run as described below; no risk conclusion is drawn.",
            "identity": {"pools": [{"address": JOB_POOL}]},
            "market": [
                {
                    "pool": JOB_POOL,
                    "trade_count": 999,
                    "volume_usd": "53796.66289089655007565247499",
                    "volume_complete": False,
                }
            ],
        },
    )
    assert compact["total_trades"] == 999
    assert compact["total_volume_usd"] == pytest.approx(53796.66, rel=1e-6)
    assert compact["volume_partial"] is True
    assert compact["pools_discovered"] == 1


def test_deterministic_path_returns_plan_trace_and_interpretation(
    client, monkeypatch
):
    """The full contract: plan + tool_results + interpretation."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What did you find?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert body["provider"] == "deterministic-fallback"
    assert body["fallback_reason"] == "not_configured"
    assert body["plan"]["category"] == "general"
    assert body["plan"]["answerable"] is True
    assert [s["tool"] for s in body["plan"]["steps"]] == [
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    ]
    assert [t["tool"] for t in body["tool_results"]] == [
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
    ]
    assert all(t["ok"] is True for t in body["tool_results"])
    interpretation = body["interpretation"]
    assert interpretation["claims"]
    assert any(
        c["classification"] == "VERIFIED"
        for c in interpretation["claims"]
    )
    assert interpretation["evidence_refs"]
    # The interpretation is the reply: claims render verbatim.
    for claim in interpretation["claims"][:3]:
        assert claim["text"] in body["reply"]


def test_deterministic_reply_lists_all_17_pools(client, monkeypatch):
    """Defect 1 (deterministic path): 16 identified-only pools,
    all listed — the evaluation's 4-of-16 cannot recur here."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _17_pool_record()
    client.store.save_investigation(record)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": (
                "Which pools were measured vs only identified, and "
                "what was the 24h volume on the measured pool?"
            ),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    pools = record["report"]["identity"]["pools"]
    assert len(pools) == 17
    for pool in pools:
        assert pool["address"] in body["reply"]
    assert "identified only" in body["reply"]
    assert "measurable candidate" in body["reply"]
    # The interpretation carries one claim per pool.
    pool_claims = [
        c
        for c in body["interpretation"]["claims"]
        if c["text"].startswith("Pool ")
    ]
    assert len(pool_claims) == 17


def test_llm_path_pool_appendix_lists_all_17_pools(client, monkeypatch):
    """Defect 1 (LLM path): the model lists one pool; the delivered
    reply still carries all 17 via the deterministic appendix."""
    record = _17_pool_record()
    client.store.save_investigation(record)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="fake-llm",
        first=lambda messages: AssistantReply(
            text=(
                "VERIFIED: the measured pool has 24h volume "
                "$53796.66 across 999 trades (PARTIAL lower bound)."
            ),
            provider="fake-llm",
        ),
        final_text="unused",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": (
                "Which pools were measured vs only identified, and "
                "what was the 24h volume on the measured pool?"
            ),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is False
    assert "Complete pool list" in body["reply"]
    assert "not a sample" in body["reply"]
    pools = record["report"]["identity"]["pools"]
    for pool in pools:
        assert pool["address"] in body["reply"]
    # Defect 2 in the same turn: the VERIFIED claim cites evidence.
    assert body["evidence_refs"]


def test_llm_path_verified_claim_without_pools_has_no_appendix(
    client, monkeypatch
):
    """The appendix is gated on pool questions: a liquidity
    question gets no pool list appended."""
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    provider = RecordingProvider(
        name="fake-llm",
        first=lambda messages: AssistantReply(
            text="Liquidity is $131859.82, classification EXACT.",
            provider="fake-llm",
        ),
        final_text="unused",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": "What is the liquidity?",
        },
    )
    assert resp.status_code == 200
    assert "Complete pool list" not in resp.json()["reply"]


def test_followup_retains_context_via_transcript_seed(
    client, monkeypatch
):
    """D7: a fresh session with the same investigation id seeds
    its LLM history from the transcript, so the follow-up builds
    on the first turn without repeating the mint."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    first = client.post(
        "/api/assistant",
        json={"investigation_id": inv, "message": "What did you find?"},
    )
    assert first.status_code == 200

    provider = RecordingProvider(
        name="fake-llm",
        first=lambda messages: AssistantReply(
            text="The evidence file is check-9Pq7aLAb.md.",
            provider="fake-llm",
        ),
        final_text="unused",
    )
    monkeypatch.setattr(
        "backend.assistant._load_provider", lambda: provider
    )
    # Fresh session: no session_id sent, only the investigation.
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": "And the evidence?",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["session_id"] != first.json()["session_id"]
    joined = "\n".join(
        str(m.get("content", "")) for m in provider.seen_messages[0]
    )
    assert "What did you find?" in joined
    assert JOB_MINT not in resp.json()["reply"]


def test_transcript_persists_turn_with_plan(client, monkeypatch):
    """Persistence: the turn (user + assistant + plan) survives in
    the per-investigation transcript and reads back."""
    monkeypatch.setattr("backend.assistant._load_provider", lambda: None)
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    resp = client.post(
        "/api/assistant",
        json={"investigation_id": inv, "message": "What did you find?"},
    )
    assert resp.status_code == 200
    payload = client.get(f"/api/investigations/{inv}/transcript").json()
    assert len(payload["entries"]) == 2
    assistant = payload["entries"][1]
    assert assistant["content"] == resp.json()["reply"]
    assert assistant["plan"]["category"] == "general"
    assert assistant["tool_calls"] == resp.json()["tool_calls"]
    assert assistant["evidence_refs"] == resp.json()["evidence_refs"]
    # The investigation itself persists in the store.
    assert client.store.get_investigation(inv)["status"] == "completed"


def test_gemini_key_alone_means_no_live_provider(client, monkeypatch):
    """GEMINI HARD-EXCLUDED: only GEMINI_API_KEY set → the real
    chain is empty and the endpoint degrades to the deterministic
    path. No provider is patched here: the chain resolution is
    real."""
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "What did you find?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "deterministic-fallback"
    assert body["fallback"] is True
    assert body["fallback_reason"] == "not_configured"
    assert "131859.82" in body["reply"]
