"""Judge verification path tests (insights-programme lane 7).

Covers the three properties the lane promises:

(a) Fixture replay renders classifications identical to the seeded
    record: the frozen fixture's classifications core equals a fresh
    rebuild from the repo's own write-once evidence, and the
    frontend copy is byte-identical to the canonical fixture.
(b) Fixture mode makes zero provider calls: the fixture endpoint
    and the fixture builder answer with every network path patched
    to raise and with no provider keys in the environment — and the
    fixture module imports no provider code at all.
(c) The judge entry point exists, renders, and requires no auth:
    GET /api/judge/fixture returns 200 with no credentials of any
    kind (no bearer token, no API key, no session cookie) on an app
    built with no keys configured.

No live calls: the app under test uses a MemoryStore and a
counting engine runner that fails the test if it is ever invoked.
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.judge import (
    JOB_COINGECKO_CALLS_THIS_RUN,
    JOB_DURATION_S,
    JOB_INVESTIGATION_ID,
    JOB_MINT,
    build_job_record,
    classifications_core,
    classifications_table,
    fixture_provenance,
    load_fixture_record,
)
from backend.main import create_app
from backend.store import MemoryStore

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FIXTURE = _REPO_ROOT / "evidence" / "judge" / "job-fixture-aa440eb7.json"
_FRONTEND_COPY = _REPO_ROOT / "web" / "lib" / "job-fixture.json"

EXPECTED_TABLE = [
    ("VERIFIED", "Boundary liquidity", "$131,859.82"),
    ("OBSERVED", "Trading activity — first 24 hours, measured pool", "999 trades / $53,796.66"),
    ("OBSERVED", "Pool set", "17 pools discovered, 1 measured"),
    ("VERIFIED", "Token identity (mint)", "confidence MEDIUM"),
    ("UNKNOWN", "Whether this mint is the original token or a copycat", "UNKNOWN"),
]


def _no_keys_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "COINGECKO_API_KEY",
        "BIRDEYE_API_KEY",
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "LLM_API_KEY",
        "TAILPROOF_API_KEYS",
    ):
        monkeypatch.delenv(var, raising=False)


def _app_with_counting_runner(tmp_path: Path) -> tuple[TestClient, dict]:
    calls: dict = {"engine": 0}

    def _counting_runner(mint: str, pool=None):  # noqa: ANN001, ANN202
        calls["engine"] += 1
        raise AssertionError("engine runner must never run for the fixture path")

    config = BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,  # injected MemoryStore below; None = memory
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        health_live_usage=False,
    )
    app = create_app(
        config=config,
        store=MemoryStore(),
        engine_runner=_counting_runner,
    )
    return TestClient(app), calls


# (a) Fixture replay renders classifications identical to the seeded record.


def test_fixture_core_matches_evidence_rebuild() -> None:
    """The frozen fixture IS the seeded record: its classifications
    core equals a fresh rebuild from the repo's own evidence."""
    fixture = load_fixture_record()
    rebuilt = build_job_record()
    assert fixture["investigation_id"] == JOB_INVESTIGATION_ID
    assert fixture["mint"] == JOB_MINT
    assert fixture["status"] == "completed"
    assert classifications_core(fixture) == classifications_core(rebuilt)


def test_fixture_key_figures_are_the_documented_ones() -> None:
    core = classifications_core(load_fixture_record())
    assert core["boundary_liquidity_usd"] == "131859.8152311924669298374029"
    assert core["boundary_classification"] == "EXACT"
    assert core["classification_version"] == "2026-12-03.3"
    assert core["trade_count"] == 999
    assert core["volume_usd"] == "53796.66289089655007565247499"
    assert core["volume_complete"] is False
    assert core["pool_count"] == 17
    assert core["base_side_pools"] == 9
    assert core["measurable_pools"] == 1
    assert core["identity_confidence"] == "MEDIUM"
    assert core["verdict"] == (
        "Checks run as described below; no risk conclusion is drawn."
    )
    assert core["evidence_sha256"] == [
        "848f027f843699f0f6ee7176cb6f775d5c2a110edf331d9add34d204a7db5e9d",
        "37009abfb1cd86e9a2e4a7533b07adffeaf65999ad763935eb166e5861015bde",
        "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
        "36220760f1d7d862bb246aaddd1efddf629ae28b72e28d350117a64d8943453f",
        "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
    ]


def test_fixture_classifications_table_rows() -> None:
    """The five Section A rows, in render order, with the levels the
    record itself carries — no score, no verdict language."""
    rows = classifications_table(load_fixture_record())
    assert [
        (row["level"], row["subject"], row["figure"]) for row in rows
    ] == EXPECTED_TABLE
    assert all(
        row["level"] in ("VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN")
        for row in rows
    )
    assert "score" not in json.dumps(rows).lower()
    assert "safe" not in json.dumps(rows).lower()
    assert "scam" not in json.dumps(rows).lower()


def test_fixture_run_metadata() -> None:
    record = load_fixture_record()
    assert record["duration_s"] == JOB_DURATION_S
    assert record["coingecko_calls_this_run"] == JOB_COINGECKO_CALLS_THIS_RUN
    assert record["created_at"] == "2026-12-03T11:06:31Z"


def test_frontend_copy_is_byte_identical_to_canonical_fixture() -> None:
    assert _FRONTEND_COPY.is_file(), "web/lib/job-fixture.json is missing"
    assert _FRONTEND_COPY.read_bytes() == _FIXTURE.read_bytes()


def test_fixture_provenance_hash_matches_file_on_disk() -> None:
    provenance = fixture_provenance()
    assert provenance["fixture_sha256"] == provenance["recorded_fixture_sha256"]
    assert provenance["investigation_id"] == JOB_INVESTIGATION_ID
    assert provenance["source_url"].endswith(
        f"/api/investigations/{JOB_INVESTIGATION_ID}"
    )


# (b) Fixture mode makes zero provider calls.


def _raise_network(*args, **kwargs):  # noqa: ANN001, ANN002, ANN202
    raise AssertionError("a network call was attempted in fixture mode")


def test_fixture_builder_makes_zero_network_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The builder reads local files only, with the network patched
    away entirely."""
    _no_keys_env(monkeypatch)
    monkeypatch.setattr(urllib.request, "urlopen", _raise_network)
    monkeypatch.setattr(http.client.HTTPConnection, "request", _raise_network)
    monkeypatch.setattr(http.client.HTTPSConnection, "request", _raise_network)
    record = load_fixture_record()
    rebuilt = build_job_record()
    assert classifications_core(record) == classifications_core(rebuilt)
    assert classifications_table(record)[0]["level"] == "VERIFIED"


def test_fixture_endpoint_makes_zero_provider_calls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """GET /api/judge/fixture answers with the network patched away
    and no keys configured — and the counting engine runner is never
    invoked."""
    _no_keys_env(monkeypatch)
    monkeypatch.setattr(urllib.request, "urlopen", _raise_network)
    monkeypatch.setattr(http.client.HTTPConnection, "request", _raise_network)
    monkeypatch.setattr(http.client.HTTPSConnection, "request", _raise_network)
    client, calls = _app_with_counting_runner(tmp_path)
    res = client.get("/api/judge/fixture")
    assert res.status_code == 200
    assert calls["engine"] == 0
    body = res.json()
    assert body["record"]["investigation_id"] == JOB_INVESTIGATION_ID
    assert body["provenance"]["fixture_sha256"] == (
        fixture_provenance()["fixture_sha256"]
    )


def test_fixture_module_imports_no_provider_code() -> None:
    """The fixture path cannot call a provider it never imports:
    parse the module's imports and calls — the bare word
    ``coingecko`` also appears in the record field
    ``coingecko_calls_this_run``, which is data, not a provider."""
    import ast

    import backend.judge as judge_module

    tree = ast.parse(Path(judge_module.__file__).read_text())
    imported: set[str] = set()
    called: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node, ast.Call) and isinstance(
            node.func, ast.Attribute
        ):
            called.add(node.func.attr)
    for forbidden in ("coingecko", "birdeye", "geckoterminal", "helius",
                      "httpx", "requests", "urllib", "socket"):
        assert forbidden not in imported, (
            f"backend/judge.py imports {forbidden!r}"
        )
    for forbidden in ("urlopen", "get", "post", "request"):
        assert forbidden not in called, (
            f"backend/judge.py calls {forbidden!r}"
        )


# (c) The judge entry point exists, renders, and requires no auth.


def test_judge_fixture_endpoint_requires_no_auth(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No bearer token, no API key, no session cookie, no keys
    configured on the app — the endpoint still returns 200."""
    _no_keys_env(monkeypatch)
    client, _calls = _app_with_counting_runner(tmp_path)
    res = client.get("/api/judge/fixture")
    assert res.status_code == 200
    body = res.json()
    assert body["record"]["investigation_id"] == JOB_INVESTIGATION_ID
    assert body["record"]["mint"] == JOB_MINT
    assert body["record"]["status"] == "completed"
    assert body["record"]["report"]["identity"]["confidence"] == "MEDIUM"
    assert len(body["record"]["report"]["identity"]["pools"]) == 17


def test_judge_fixture_cli_prints_classifications_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`scripts/judge.py fixture` prints the table with no keys in
    the environment. (The command itself reads only local files;
    the subprocess inherits the scrubbed env.)"""
    _no_keys_env(monkeypatch)
    proc = subprocess.run(
        [sys.executable, "scripts/judge.py", "fixture"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(os.environ),
    )
    assert proc.returncode == 0, proc.stderr
    assert JOB_INVESTIGATION_ID in proc.stdout
    assert "$131,859.82" in proc.stdout
    assert "999 trades / $53,796.66" in proc.stdout
    assert "[VERIFIED] Boundary liquidity" in proc.stdout
    assert "[UNKNOWN] Whether this mint is the original token or a copycat" in proc.stdout
