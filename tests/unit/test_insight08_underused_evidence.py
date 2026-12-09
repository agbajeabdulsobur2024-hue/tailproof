"""Tests for insight-08 §10 facts + disclaimers.

The four records are built from the live fixtures through the
resolvers (fakes returning the saved responses), so the facts
carry JOB's real figures. Covered: all four facts present, each
with value + evidence + observation time + classification + a
plain-language "means" line and a "does not establish" line, in
fact-dict form and in the Markdown rendering; unrun / blocked /
failed reads degrade to UNKNOWN, never a crash; no forbidden
risk-tier / score / trade-recommendation language anywhere in
the section — the same phrase list as
``tests/unit/test_route4_risk_facts.py``; the written disclaimer
is present and introduces no verdict language; the DAC present
path renders the fee as configured.
"""

from __future__ import annotations

import json
from pathlib import Path

from tailproof.identity.dev_holding import resolve_dev_holding
from tailproof.identity.token_extensions import resolve_token_extensions
from tailproof.identity.top_trader_flow import resolve_top_trader_flow
from tailproof.identity.underused_evidence import (
    UNDERUSED_EVIDENCE_DISCLAIMER,
    UNDERUSED_EVIDENCE_FACT_IDS,
    build_underused_evidence_facts,
    render_underused_evidence_markdown,
)
from tailproof.identity.wash_tape import resolve_wash_tape
from tailproof.providers.coingecko.errors import AuthError
from tailproof.report import FORBIDDEN_VERDICTS

FIXTURES = Path(__file__).parent / "fixtures" / "insight08"
JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
DAC_MINT = "4m9XHiFaZcoUiMxaJH9DbxSXJXuQuXASw3q35hZPjghb"
GENERATED_AT = "2026-12-09T07:24:00Z"

# The §10 forbidden phrases (same list as test_route4_risk_facts.py).
FORBIDDEN_SECTION_STRINGS = (
    "risk_score", "risk score", "safety score", "risk tier",
    "lower concern", "caution", "high risk", "severity",
    "safe", "scam", "buy", "sell", "avoid", "recommend",
    "watch out", "top holders",
)


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


class _FakeRpc:
    def __init__(self, body: dict):
        self.body = body

    def get_account_info(self, address):
        return self.body["result"]["value"]


def _job_records():
    extensions = resolve_token_extensions(
        _FakeRpc(_load("mint_account_job_2026-12-09.json")),
        JOB_MINT, observed_at=GENERATED_AT,
    )
    top_traders = resolve_top_trader_flow(
        None, JOB_MINT, observed_at=GENERATED_AT,
        request=lambda method, path: (
            _load("top_traders_job_2026-12-09.json")["body"]
        ),
    )
    dev_holding = resolve_dev_holding(
        None, JOB_POOL, mint=JOB_MINT, observed_at=GENERATED_AT,
        request=lambda method, path: (
            _load("pool_info_job_2026-12-09.json")["body"]
        ),
    )
    wash_tape = resolve_wash_tape(
        JOB_POOL,
        fetch_trades=lambda pool: _load("pool_trades_job_2026-12-09.json"),
        observed_at=GENERATED_AT,
    )
    return extensions, top_traders, dev_holding, wash_tape


def _job_facts():
    extensions, top_traders, dev_holding, wash_tape = _job_records()
    facts = build_underused_evidence_facts(
        token_extensions=extensions,
        top_trader_flow=top_traders,
        dev_holding=dev_holding,
        wash_tape=wash_tape,
        generated_at=GENERATED_AT,
    )
    return {fact["id"]: fact for fact in facts}


def _assert_no_forbidden_text(text: str, where: str):
    lowered = text.lower()
    for banned in FORBIDDEN_SECTION_STRINGS:
        assert banned not in lowered, f"{where}: forbidden phrase {banned!r}"
    for banned in FORBIDDEN_VERDICTS:
        assert banned.lower() not in lowered, (
            f"{where}: forbidden verdict {banned!r}")


def test_job_facts_carry_real_figures():
    facts = _job_facts()
    assert tuple(facts) == UNDERUSED_EVIDENCE_FACT_IDS
    for fact in facts.values():
        assert fact["value"]
        assert fact["evidence"]
        assert fact["observed_at_utc"] == GENERATED_AT
        assert fact["classification"] in (
            "VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN",
        )
        assert fact["means"]
        assert fact["does_not_establish"]

    extensions = facts["token_extensions"]
    assert extensions["classification"] == "VERIFIED"
    assert "permanent delegate: absent" in extensions["value"]
    assert "transfer hook: absent" in extensions["value"]
    assert "transfer fee: absent" in extensions["value"]
    assert "default account state: absent" in extensions["value"]
    assert (
        "other extensions present: metadata pointer, token metadata"
        in extensions["value"]
    )
    assert "Solana RPC `getAccountInfo`" in extensions["evidence"]

    flow = facts["top_trader_flow"]
    assert flow["classification"] == "OBSERVED"
    assert "10 traders returned" in flow["value"]
    assert "2 of 10 show outflow-only flow" in flow["value"]
    assert "6n8TKSZ2Bp2443qZULB7u2FoZBbrrie5nyR5t1HkB98e" in flow["value"]
    assert "GPWitdZ5AUmQdqs89C424GmewkWvC4zWDwKLu7mt22xf" in flow["value"]
    assert "$13,858.43" in flow["value"]
    assert "$10,191.67" in flow["value"]

    dev = facts["dev_holding"]
    assert dev["classification"] == "OBSERVED"
    assert "1.04% of supply" in dev["value"]
    assert "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo" in dev["value"]

    tape = facts["wash_tape"]
    assert tape["classification"] == "OBSERVED"
    assert "300 recent trades" in tape["value"]
    assert "2026-12-09T06:57:18Z to 2026-12-09T07:21:29Z" in tape["value"]
    assert "77 wallets" in tape["value"]
    assert "54 wallets traded in both directions" in tape["value"]
    assert "Wash trading is not established" in tape["value"]


def test_dac_present_fee_renders_as_configured():
    record = resolve_token_extensions(
        _FakeRpc(_load("mint_account_dac_2026-12-09.json")),
        DAC_MINT, observed_at=GENERATED_AT,
    )
    facts = build_underused_evidence_facts(
        token_extensions=record, generated_at=GENERATED_AT,
    )
    extensions = facts[0]
    assert extensions["classification"] == "VERIFIED"
    assert "transfer fee: present (50 basis points, 0.50%)" in (
        extensions["value"]
    )
    assert "default account state: present (initialized)" in (
        extensions["value"]
    )
    assert "50 basis points" in extensions["means"]


def test_unrun_blocked_and_failed_reads_render_unknown():
    facts = build_underused_evidence_facts(generated_at=GENERATED_AT)
    for fact in facts:
        assert fact["classification"] == "UNKNOWN"
        assert "did not run" in fact["value"] or "UNKNOWN" in fact["value"]

    def blocked(method, path):
        raise AuthError("CoinGecko HTTP 401", status=401)

    flow_record = resolve_top_trader_flow(
        None, JOB_MINT, request=blocked,
    )
    facts = build_underused_evidence_facts(
        top_trader_flow=flow_record, generated_at=GENERATED_AT,
    )
    flow = facts[1]
    assert flow["classification"] == "UNKNOWN"
    assert "not available on the current CoinGecko plan" in flow["value"]
    assert "401" in flow["value"]


def test_no_forbidden_language_anywhere_in_the_section():
    extensions, top_traders, dev_holding, wash_tape = _job_records()
    facts = build_underused_evidence_facts(
        token_extensions=extensions,
        top_trader_flow=top_traders,
        dev_holding=dev_holding,
        wash_tape=wash_tape,
        generated_at=GENERATED_AT,
    )
    for fact in facts:
        text = (
            f"{fact['subject']} {fact['value']} {fact['means']} "
            f"{fact['does_not_establish']}"
        )
        _assert_no_forbidden_text(text, fact["id"])
    lines = render_underused_evidence_markdown(facts)
    _assert_no_forbidden_text("\n".join(lines), "markdown")


def test_markdown_rendering_matches_section_10_shape():
    extensions, top_traders, dev_holding, wash_tape = _job_records()
    facts = build_underused_evidence_facts(
        token_extensions=extensions,
        top_trader_flow=top_traders,
        dev_holding=dev_holding,
        wash_tape=wash_tape,
        generated_at=GENERATED_AT,
    )
    lines = render_underused_evidence_markdown(facts)
    text = "\n".join(lines)
    assert lines[0] == UNDERUSED_EVIDENCE_DISCLAIMER
    assert "does not prove a token is risk-free" in text
    for fact in facts:
        assert f"### {fact['subject']}" in text
        assert (
            f"- Classification: **{fact['classification']}**" in text
        )
        assert f"- Value: {fact['value']}" in text
        assert f"- What this means: {fact['means']}" in text
        assert (
            "- What this does not establish: "
            f"{fact['does_not_establish']}" in text
        )
    # Without the disclaimer the facts still render.
    lines = render_underused_evidence_markdown(
        facts, include_disclaimer=False,
    )
    assert UNDERUSED_EVIDENCE_DISCLAIMER not in "\n".join(lines)
