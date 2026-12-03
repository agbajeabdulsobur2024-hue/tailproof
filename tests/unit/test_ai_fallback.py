"""Tests for DeterministicFallback — SYNTHETIC fixtures only.

The fallback summarises a sample report JSON (shaped like
``tailproof.report.build_report`` ``.data``). These tests prove
it preserves the verdict, invents no facts, keeps UNKNOWN
unknown, labels the result as a quote of the stored report
rather than generated AI, and never returns tool calls. They
are not validation of any market claim.
"""

from __future__ import annotations

import json

from tailproof.ai import DeterministicFallback
from tailproof.ai.fallback import extract_report

MINT = "TestMint111111111111111111111111111111111"
POOL = "TestPool11111111111111111111111111111111"
SIG = "TestSig11111111111111111111111111111111111111111111111111111111"

SAMPLE_REPORT = {
    "mint": MINT,
    "verdict": "INSUFFICIENT EVIDENCE",
    "verdict_reason": (
        "At least one liquidity measurement is not EXACT "
        "(TestPool: APPROXIMATE). A non-EXACT measurement cannot "
        "support a conclusion beyond insufficient evidence."
    ),
    "identity": {
        "mint": MINT,
        "name": "TestToken",
        "symbol": "TEST",
        "confidence": "MEDIUM",
        "pools": [
            {
                "address": POOL,
                "name": "TEST/SOL",
                "program": "pumpswap",
            }
        ],
    },
    "market": [
        {
            "pool": POOL,
            "trade_count": 42,
            "volume_usd": "1234.56",
            "current_price_usd": "0.001",
            "error": None,
        }
    ],
    "liquidity_observations": [
        {
            "pool": POOL,
            "boundary_tx_hash": SIG,
            "boundary_liquidity_usd": "9876.54",
            "classification": "APPROXIMATE",
            "limitation": "Intervening walk not performed.",
            "error": None,
        }
    ],
    "errors": [],
}


def _messages(report=None):
    system = (
        "You explain Tailproof investigation reports. "
        "Investigation report JSON:\n" + json.dumps(report or SAMPLE_REPORT)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "What did the check find?"},
    ]


def test_fallback_preserves_verdict_and_figures():
    reply = DeterministicFallback().complete(_messages())
    assert reply.provider == "deterministic-fallback"
    assert reply.tool_calls == []
    assert "INSUFFICIENT EVIDENCE" in reply.text
    assert "At least one liquidity measurement is not EXACT" in reply.text
    assert "9876.54" in reply.text  # boundary liquidity, from the report
    assert "APPROXIMATE" in reply.text
    assert "1234.56" in reply.text  # window volume, from the report
    assert POOL in reply.text
    assert SIG in reply.text


def test_fallback_states_quote_provenance():
    reply = DeterministicFallback().complete(_messages())
    assert "quotes the investigation report directly" in reply.text
    assert "It states only what the report establishes" in reply.text
    assert "No LLM is configured" not in reply.text


def test_fallback_never_invents_missing_figures():
    report = json.loads(json.dumps(SAMPLE_REPORT))
    report["market"] = [
        {
            "pool": POOL,
            "trade_count": None,
            "volume_usd": None,
            "current_price_usd": None,
            "error": None,
        }
    ]
    report["liquidity_observations"] = []
    reply = DeterministicFallback().complete(_messages(report))
    assert "UNKNOWN" in reply.text
    assert "1234.56" not in reply.text
    assert "9876.54" not in reply.text
    assert "none recorded" in reply.text.lower()
    assert "INSUFFICIENT EVIDENCE" in reply.text


def test_fallback_reports_failed_measurement_without_a_figure():
    report = json.loads(json.dumps(SAMPLE_REPORT))
    report["liquidity_observations"] = [
        {"pool": POOL, "error": "Route C measurement failed: no boundary trade"}
    ]
    reply = DeterministicFallback().complete(_messages(report))
    assert "FAILED" in reply.text
    assert "No liquidity figure is reported for this pool" in reply.text
    assert "9876.54" not in reply.text


def test_fallback_without_a_report_cannot_answer():
    reply = DeterministicFallback().complete(
        [{"role": "user", "content": "Is this token safe?"}]
    )
    assert reply.provider == "deterministic-fallback"
    assert reply.tool_calls == []
    assert "No investigation summary was supplied" in reply.text
    assert "No LLM is configured" not in reply.text
    assert "cannot answer from evidence" in reply.text
    # It must not offer any market conclusion at all.
    assert "safe" not in reply.text.lower()
    assert "INSUFFICIENT EVIDENCE" not in reply.text


def test_fallback_never_claims_a_score_or_signal():
    reply = DeterministicFallback().complete(_messages())
    assert "no numeric score" in reply.text
    assert "no Signal A outcome" in reply.text
    assert "no risk conclusion beyond the verdict" in reply.text


def test_extract_report_finds_embedded_json():
    assert extract_report(_messages())["verdict"] == "INSUFFICIENT EVIDENCE"
    assert extract_report([{"role": "user", "content": "hello"}]) is None
    assert extract_report(
        [{"role": "system", "content": json.dumps(SAMPLE_REPORT)}]
    )["mint"] == MINT


def test_fallback_satisfies_the_provider_protocol():
    provider = DeterministicFallback()
    assert isinstance(provider.name, str) and provider.name
    reply = provider.complete(_messages())
    assert isinstance(reply.text, str) and reply.text
    assert isinstance(reply.tool_calls, list)
    assert isinstance(reply.usage, dict)

def test_fallback_renders_onchain_references_when_present():
    """Evidence-only answers carry the on-chain refs in the body.

    The backend attaches ``evidence_refs`` (mint, boundary tx,
    pool) when the question is evidence-only; the renderer lists
    them under "On-chain references:". Reports without the key
    render exactly as before.
    """
    report = dict(SAMPLE_REPORT)
    report["evidence_refs"] = [
        f"mint {MINT}",
        f"boundary tx {SIG}",
        f"pool {POOL}",
    ]
    reply = DeterministicFallback().complete(
        [{"role": "system", "content": json.dumps(report)}]
    )
    assert "On-chain references:" in reply.text
    assert SIG in reply.text
    assert MINT in reply.text


def test_fallback_without_evidence_refs_renders_no_onchain_section():
    reply = DeterministicFallback().complete(
        [{"role": "system", "content": json.dumps(SAMPLE_REPORT)}]
    )
    assert "On-chain references:" not in reply.text
