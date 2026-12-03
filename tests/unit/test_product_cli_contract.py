"""Contract tests for the finished Tailproof product surface (Track B).

These test the specified interface — ``scripts/tailproof_check.py
<mint> [--pool] [--out-dir]`` producing a Markdown + JSON report with
the eight sections (identity / pool overview / market activity /
liquidity observations / on-chain evidence / findings / unknowns &
limitations / evidence references) — and skip cleanly while Track A
is still building it. A skip here means "interface not landed yet",
never "behaviour verified".

Live behaviour (a real token end to end) is covered by the smoke test
the verification track runs by hand and saves under ``evidence/``;
the report-file checks at the bottom of this module validate any
such saved report the smoke test produces.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CLI = REPO / "scripts" / "tailproof_check.py"

CLI_MISSING = not CLI.is_file()
cli_missing_reason = "scripts/tailproof_check.py not landed yet (Track A)"

# Real mint addresses from repo evidence (fixture values only; the
# invalid-mint cases below never touch the network).
ACT_MINT = "GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump"

INVALID_MINTS = [
    ("", "empty string"),
    ("not-a-mint", "not base58 / far too short"),
    ("0" * 44, "base58-invalid character '0'"),
    ("O" * 44, "base58-invalid character 'O'"),
    ("I" * 44, "base58-invalid character 'I'"),
    ("l" * 44, "base58-invalid character 'l'"),
    ("abc", "too short to be a 32-byte address"),
    ("GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump" + "A",
     "45 chars: decodes to more than 32 bytes"),
]


def _run_cli(*args, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True, text=True, timeout=timeout, cwd=REPO)


@pytest.mark.skipif(CLI_MISSING, reason=cli_missing_reason)
def test_cli_help_exits_zero():
    result = _run_cli("--help")
    assert result.returncode == 0
    assert "mint" in result.stdout.lower()


@pytest.mark.skipif(CLI_MISSING, reason=cli_missing_reason)
def test_cli_missing_mint_argument_fails():
    result = _run_cli()
    assert result.returncode != 0


@pytest.mark.skipif(CLI_MISSING, reason=cli_missing_reason)
@pytest.mark.parametrize("mint,why", INVALID_MINTS)
def test_cli_rejects_invalid_mint_without_writing_a_report(mint, why, tmp_path):
    """An invalid mint is a usage error, not an investigation: the CLI
    exits non-zero, names the mint problem, and writes no report that
    could be mistaken for a finding about a token."""
    out_dir = tmp_path / "out"
    result = _run_cli(mint, "--out-dir", str(out_dir))
    assert result.returncode != 0, f"invalid mint accepted ({why}): {mint!r}"
    combined = result.stdout + result.stderr
    assert "base58" in combined.lower() or "mint" in combined.lower(), (
        f"error does not name the mint problem ({why}): {combined!r}")
    reports = list(out_dir.rglob("*")) if out_dir.exists() else []
    assert reports == [], f"report written for invalid mint ({why})"


@pytest.mark.skipif(CLI_MISSING, reason=cli_missing_reason)
def test_cli_unknown_flag_fails():
    result = _run_cli(ACT_MINT, "--no-such-flag")
    assert result.returncode != 0


# -- report module contract (skips until Track A lands it) ----------------

def _load_report_module():
    """The report builder, wherever Track A puts it. Returns the module
    or None (caller skips). Candidate paths in order."""
    import importlib
    for name in ("tailproof.report", "tailproof.product.report",
                 "tailproof.reporting"):
        try:
            return importlib.import_module(name)
        except ImportError:
            continue
    return None


REPORT_SECTIONS = (
    "identity",
    "pool overview",
    "market activity",
    "liquidity observations",
    "on-chain evidence",
    "findings",
    "unknowns",
    "evidence references",
)

FORBIDDEN_VERDICT_STRINGS = (
    "risk_score",
    "LOWER CONCERN",
    "HIGH RISK",
    "CAUTION",
    "Signal A flag",
)


def _check_report_text(text: str, *, where: str) -> None:
    lowered = text.lower()
    for section in REPORT_SECTIONS:
        assert section in lowered, f"{where}: missing section {section!r}"
    for banned in FORBIDDEN_VERDICT_STRINGS:
        assert banned not in text, f"{where}: forbidden claim {banned!r}"
    # NOTE: no INSUFFICIENT EVIDENCE phrase is required here: a report
    # whose measurement classifies EXACT legitimately carries the
    # plain-language summary instead. The INSUFFICIENT EVIDENCE paths
    # are covered in tests/unit/test_product_report.py.


def test_report_module_contract():
    """The report builder exists (Track A landed src/tailproof/report.py)
    and exposes the build_report entry point. Thorough report-honesty
    coverage lives in tests/unit/test_product_report.py."""
    module = _load_report_module()
    if module is None:
        pytest.skip("no report module landed yet (Track A)")
    assert callable(getattr(module, "build_report", None)), (
        "report module must expose a callable build_report")
    assert getattr(module, "INSUFFICIENT_EVIDENCE", None) == "INSUFFICIENT EVIDENCE"


# -- saved smoke-test reports (validate what the live run produced) -------

def _smoke_reports():
    """Markdown/JSON reports saved under evidence/ by the smoke test."""
    demo_dir = REPO / "evidence" / "product_demo"
    if not demo_dir.is_dir():
        return []
    return sorted(demo_dir.glob("*.md")) + sorted(demo_dir.glob("*.json"))


def test_saved_smoke_test_reports_are_honest():
    reports = _smoke_reports()
    if not reports:
        pytest.skip("no smoke-test report saved yet under evidence/product_demo/")
    assert reports, "expected at least one saved smoke-test report"
    for path in reports:
        text = path.read_text()
        if path.suffix == ".md":
            _check_report_text(text, where=f"saved report {path.name}")
        else:
            data = json.loads(text)
            for banned in FORBIDDEN_VERDICT_STRINGS:
                assert banned not in text, (
                    f"saved report {path.name}: forbidden claim {banned!r}")
            assert data["verdict"], f"{path.name}: no verdict"
            assert "identity" in data and "market" in data \
                and "liquidity_observations" in data, (
                f"{path.name}: report JSON missing investigation sections")
            assert data["evidence_entries"], (
                f"{path.name}: report JSON has no evidence entries")
            for entry in data["evidence_entries"]:
                assert entry.get("sha256"), (
                    f"{path.name}: evidence entry without sha256")
