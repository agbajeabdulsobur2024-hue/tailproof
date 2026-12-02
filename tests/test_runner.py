"""Tests for the reproducible runner: run records and verification.

Runs the reference implementation (signal_a.py) from the research
workspace on SYNTHETIC records only. The synthetic output proves the
run/verify machinery works; it is NOT an experiment result.
"""

import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.experiments.manifests import load_manifest  # noqa: E402
from tailproof.experiments.runner import (  # noqa: E402
    create_run_record,
    git_sha,
    load_reference_implementation,
    load_run_record,
    run_signal_a,
    save_run_record,
    verify_run,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
V1_PATH = REPO_ROOT / "research" / "manifest" / "EXPERIMENT_MANIFEST_V1.json"
SIGNAL_A = Path(os.environ.get(
    "TAILPROOF_SIGNAL_A",
    "/home/hatch/workspace/tailproof-experiment/code/signal_a.py"))
EXPECTED_CODE_SHA = (
    "769bebc5b466c77e5a9eb78c27996695b91d0f9fd462c537e22536d579d1f709")


def synthetic_records(n: int = 200, seed: int = 7) -> list[dict]:
    """Synthetic flagged/outcome records (same shape as signal_a tests)."""
    rng = random.Random(seed)
    records = []
    for i in range(n):
        flagged = rng.random() < 0.20
        p_out = 0.45 if flagged else 0.25
        records.append({"flagged": flagged,
                        "outcome": rng.random() < p_out,
                        "token": f"token_{i // 2}"})
    return records


@unittest.skipUnless(SIGNAL_A.is_file(),
                     f"reference implementation not found: {SIGNAL_A}")
class TestRunner(unittest.TestCase):
    def setUp(self):
        self.manifest = load_manifest(V1_PATH)

    def test_reference_hash_matches_manifest(self):
        module = load_reference_implementation(SIGNAL_A, EXPECTED_CODE_SHA)
        self.assertTrue(hasattr(module, "evaluate"))
        self.assertEqual(module.PRIMARY_THRESHOLD, 50.0)

    def test_reference_hash_mismatch_refused(self):
        with self.assertRaises(ValueError):
            load_reference_implementation(SIGNAL_A, "0" * 64)

    def test_run_signal_a_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            records = synthetic_records()
            out1 = Path(tmp) / "out1.json"
            out2 = Path(tmp) / "out2.json"
            _, hash1 = run_signal_a(records, self.manifest, SIGNAL_A, out1)
            _, hash2 = run_signal_a(records, self.manifest, SIGNAL_A, out2)
            self.assertEqual(hash1, hash2)
            metrics = json.loads(out1.read_text())
            self.assertEqual(metrics["n_eligible"], 200)
            self.assertEqual(metrics["n_usable"], 200)
            self.assertIsNotNone(metrics["absolute_risk_difference"])

    def test_run_record_round_trip_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            records_path = tmp / "records.json"
            records_path.write_text(json.dumps(synthetic_records()))
            output_path = tmp / "metrics.json"
            run_record_path = tmp / "run_record.json"
            started = "2026-12-02T22:00:00Z"
            run_signal_a(synthetic_records(), self.manifest, SIGNAL_A,
                         output_path)
            record = create_run_record(
                run_id="run-synthetic-test",
                manifest=self.manifest, code_path=SIGNAL_A,
                input_paths=[records_path], output_paths=[output_path],
                started_utc=started, seed=20261202,
                command=["synthetic-test"],
                notes="Synthetic fixture run — NOT an experiment result.",
            )
            self.assertEqual(record.manifest_version, "1.0.0")
            self.assertEqual(record.code_sha256, EXPECTED_CODE_SHA)
            self.assertEqual(record.seed, 20261202)
            self.assertNotEqual(record.code_version_git_sha, "")
            save_run_record(record, run_record_path)
            restored = load_run_record(run_record_path)
            self.assertEqual(restored.run_id, "run-synthetic-test")

            report = verify_run(run_record_path)
            self.assertTrue(report["verified"], report["problems"])
            self.assertEqual(report["problems"], [])

    def test_verify_fails_when_output_tampered(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            records_path = tmp / "records.json"
            records_path.write_text(json.dumps(synthetic_records()))
            output_path = tmp / "metrics.json"
            run_record_path = tmp / "run_record.json"
            run_signal_a(synthetic_records(), self.manifest, SIGNAL_A,
                         output_path)
            record = create_run_record(
                run_id="run-synthetic-tamper", manifest=self.manifest,
                code_path=SIGNAL_A, input_paths=[records_path],
                output_paths=[output_path], started_utc="2026-12-02T22:00:00Z")
            save_run_record(record, run_record_path)
            # Tamper with the recorded output after the record was made.
            output_path.write_text('{"tampered": true}')
            report = verify_run(run_record_path)
            self.assertFalse(report["verified"])
            self.assertTrue(any("mismatch" in p for p in report["problems"]))

    def test_verify_fails_when_input_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            records_path = tmp / "records.json"
            records_path.write_text(json.dumps(synthetic_records()))
            output_path = tmp / "metrics.json"
            run_record_path = tmp / "run_record.json"
            run_signal_a(synthetic_records(), self.manifest, SIGNAL_A,
                         output_path)
            record = create_run_record(
                run_id="run-synthetic-missing", manifest=self.manifest,
                code_path=SIGNAL_A, input_paths=[records_path],
                output_paths=[output_path], started_utc="2026-12-02T22:00:00Z")
            save_run_record(record, run_record_path)
            records_path.unlink()
            report = verify_run(run_record_path)
            self.assertFalse(report["verified"])
            self.assertTrue(any("missing" in p for p in report["problems"]))

    def test_git_sha_returns_a_value(self):
        sha = git_sha(REPO_ROOT)
        self.assertIsInstance(sha, str)
        self.assertTrue(len(sha) == 40 or sha == "unavailable")


if __name__ == "__main__":
    unittest.main()
