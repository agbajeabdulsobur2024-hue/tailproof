"""Stage 2 activation tests (6 Dec 2026): new tools, risk category,
provider health endpoint.

Covers: the 8-tool registry (6 existing + get_risk_findings +
analyse_volume_liquidity_relationship); the risk question category
and its honesty-boundary gap; the deterministic assistant path
answering a risk question from the stored report (no provider
configured — no LLM, no live calls); the volume-liquidity
relationship tool in the plan; and GET /api/llm/health (empty
chain unconfigured, Groq health when configured, mocked HTTP).
"""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.assistant import classify_question
from backend.main import create_app
from backend.store import MemoryStore
from backend.tools import build_tools
from tailproof.ai.interpreter import (
    _interpret_risk_findings,
    _interpret_volume_liquidity_relationship,
)
from tailproof.ai.planner import PlanContext, build_plan
from tailproof.ai.providers import reset_health_cache, reset_usage
from tailproof.ai.uncertainty import GAP_CATALOG
from test_api import JOB_MINT, _fake_runner, _poll_completed, _test_config
from test_assistant import _completed_investigation


@pytest.fixture(autouse=True)
def _clean_llm_env(monkeypatch):
    for var in (
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    reset_usage()
    reset_health_cache()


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


class _FakeResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


MODELS_REPLY = {"object": "list", "data": [{"id": "openai/gpt-oss-120b"}]}


# -- tool registry -----------------------------------------------------------


def test_registry_has_eight_tools_with_valid_schemas():
    tools = build_tools(store=None, start_investigation=lambda m, p: {})
    assert sorted(tools) == sorted(
        [
            "investigate_token",
            "await_investigation",
            "get_market_overview",
            "get_liquidity_observations",
            "compare_tokens",
            "get_evidence",
            "get_risk_findings",
            "analyse_volume_liquidity_relationship",
        ]
    )
    for tool in tools.values():
        schema = tool.schema()
        assert schema["type"] == "function"
        assert schema["function"]["parameters"]["type"] == "object"
        assert (
            schema["function"]["parameters"].get("additionalProperties")
            is False
        )
    # Only investigate_token starts work; the rest are read-only.
    assert tools["investigate_token"].read_only is False
    assert all(
        tool.read_only
        for name, tool in tools.items()
        if name != "investigate_token"
    )


def test_get_risk_findings_returns_verdict_and_no_conclusion(client):
    record = _completed_investigation(client)
    tools = build_tools(
        store=client.store, start_investigation=lambda m, p: {}
    )
    result = tools["get_risk_findings"](
        {"investigation_id": record["investigation_id"]}
    )
    assert result["verdict"] == record["report"]["verdict"]
    assert result["risk_conclusion"] == "none_drawn"
    assert "No risk conclusion is drawn" in result["note"]
    # The fake JOB report has 1 pool and 1 liquidity observation
    # (the real JOB report has 17 pools; the fake stands in for
    # the shape, not the counts).
    assert result["pools_discovered"] == 1
    assert result["liquidity_observations"] == 1


def test_get_risk_findings_unknown_investigation_is_an_error(client):
    tools = build_tools(
        store=client.store, start_investigation=lambda m, p: {}
    )
    result = tools["get_risk_findings"]({"investigation_id": "nope"})
    assert "error" in result
    assert "unknown investigation" in result["error"]


def test_analyse_volume_liquidity_relationship(client):
    record = _completed_investigation(client)
    tools = build_tools(
        store=client.store, start_investigation=lambda m, p: {}
    )
    result = tools["analyse_volume_liquidity_relationship"](
        {"investigation_id": record["investigation_id"]}
    )
    assert result["relationship"] == "not_assessed"
    assert "No validated relationship" in result["note"]
    assert len(result["market"]) == len(record["report"]["market"])
    assert len(result["liquidity_observations"]) == 1
    # The figures are the report's own figures, quoted verbatim.
    assert result["market"][0]["trade_count"] == 999


# -- risk category -----------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "Is this token safe?",
        "Is this token risky?",
        "Is this a scam?",
        "Should I buy this?",
        "Is there a rug pull risk here?",
    ],
)
def test_risk_questions_classify_as_risk(message):
    primary, tied = classify_question(message, has_investigation=True)
    assert primary == "risk"
    assert "risk" in tied


def test_risk_gap_is_in_the_catalog():
    entry = GAP_CATALOG["risk"]
    assert "risky or safe" in entry["what"]
    assert "does not score risk" in entry["why"]


def test_planner_plans_risk_tool_and_carries_the_gap(client):
    record = _completed_investigation(client)
    tools = build_tools(
        store=client.store, start_investigation=lambda m, p: {}
    )
    from backend.assistant import _CATEGORY_TOOLS

    plan = build_plan(
        PlanContext(
            message="Is this token safe?",
            primary="risk",
            tied=["risk"],
            has_investigation=True,
            investigation_id=record["investigation_id"],
            investigation_status="completed",
            current_mint=JOB_MINT,
            category_tools=_CATEGORY_TOOLS,
            available_tools=frozenset(tools),
        )
    )
    planned = [step.tool for step in plan.steps]
    assert "get_risk_findings" in planned
    assert "investigate_token" not in planned
    assert any(gap.topic == "risk" for gap in plan.gaps)


def test_deterministic_path_answers_risk_question_from_the_report(
    client,
):
    """No provider configured: the risk question is answered
    deterministically from the stored report — the verdict is
    quoted, the risk gap is stated, and no risk conclusion is
    drawn anywhere in the reply."""
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "Is this token safe?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["fallback"] is True
    assert body["provider"] == "deterministic-fallback"
    assert any(
        call["name"] == "get_risk_findings"
        for call in body["tool_calls"]
    )
    assert any(
        gap["topic"] == "risk" for gap in body["plan"]["gaps"]
    )
    interpretation = body["interpretation"]
    assert record["report"]["verdict"] in interpretation["text"]
    assert "No risk conclusion is drawn" in interpretation["text"]
    assert "No risk conclusion is drawn" in body["reply"]
    # No safety verdict is concluded in any claim. (The risk gap
    # itself legitimately asks "whether this token is risky or
    # safe" — a question, not a conclusion — so the check is on
    # the claims, not the whole reply.)
    claim_texts = [c["text"] for c in interpretation["claims"]]
    assert not any(
        "is safe" in t.lower() or "is risky" in t.lower()
        for t in claim_texts
    )


def test_single_section_question_does_not_plan_relationship_tool(
    client,
):
    """Question-aware separation: a question about one section
    only must not plan the relationship tool — it returns both
    sections, so planning it would leak the other section's
    figures into the answer."""
    record = _completed_investigation(client)
    for message, forbidden in [
        ("What is the liquidity?", "999 trades"),
        ("Is the volume suspicious?", "131859.82"),
    ]:
        resp = client.post(
            "/api/assistant",
            json={
                "investigation_id": record["investigation_id"],
                "message": message,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert not any(
            call["name"] == "analyse_volume_liquidity_relationship"
            for call in body["tool_calls"]
        )
        assert forbidden not in body["reply"]


def test_deterministic_path_plans_relationship_tool(client):
    record = _completed_investigation(client)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": record["investigation_id"],
            "message": "How does the volume relate to the liquidity?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert any(
        call["name"] == "analyse_volume_liquidity_relationship"
        for call in body["tool_calls"]
    )
    assert (
        "No validated relationship"
        in body["interpretation"]["text"]
    )


# -- interpreters ------------------------------------------------------------


def test_interpret_risk_findings_quotes_verdict_and_note():
    claims = _interpret_risk_findings(
        {
            "verdict": "INSUFFICIENT EVIDENCE",
            "verdict_reason": "Only 1 of 17 pools measurable.",
            "risk_conclusion": "none_drawn",
            "note": "No risk conclusion is drawn.",
        }
    )
    texts = [claim.text for claim in claims]
    assert any("INSUFFICIENT EVIDENCE" in t for t in texts)
    assert any("No risk conclusion is drawn." in t for t in texts)
    assert all(
        claim.classification == "OBSERVED" for claim in claims
    )
    assert _interpret_risk_findings({"error": "unknown"}) == []


def test_interpret_volume_liquidity_relationship_counts_sections():
    claims = _interpret_volume_liquidity_relationship(
        {
            "market": [{"trades": 999}],
            "liquidity_observations": [{"boundary": 1}],
            "relationship": "not_assessed",
            "note": "No validated relationship is assessed.",
        }
    )
    texts = [claim.text for claim in claims]
    assert any("1 market section" in t for t in texts)
    assert any("1 liquidity observation" in t for t in texts)
    assert any(
        "No validated relationship is assessed." in t for t in texts
    )


# -- /api/llm/health ----------------------------------------------------------


def test_llm_health_endpoint_unconfigured(client):
    resp = client.get("/api/llm/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["chain"] == []
    assert body["providers"] == []
    assert body["fallback"] == "deterministic-fallback"


def test_llm_health_endpoint_configured_reports_groq(
    client, monkeypatch
):
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(MODELS_REPLY),
    )
    monkeypatch.setenv("GROQ_API_KEY", "sk-test-fake-key")
    resp = client.get("/api/llm/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["chain"] == ["groq"]
    entry = body["providers"][0]
    assert entry["name"] == "groq"
    assert entry["model"] == "openai/gpt-oss-120b"
    assert entry["health"]["ok"] is True
    assert entry["health"]["models"] == 1
    assert "sk-test-fake-key" not in json.dumps(body)
