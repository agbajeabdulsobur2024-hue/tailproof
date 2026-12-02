"""Tests for versioned experiment manifests.

Synthetic fixtures only — these tests prove the loader, validation,
tamper detection and amendment mechanism behave; they are NOT
experiment results.
"""

import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.experiments.manifests import (  # noqa: E402
    Amendment,
    AmendmentError,
    ManifestTamperedError,
    UnknownVersionError,
    load_manifest,
    load_manifest_with_amendments,
    validate_manifest_dict,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
V1_PATH = REPO_ROOT / "research" / "manifest" / "EXPERIMENT_MANIFEST_V1.json"
V1_SHA256 = "c00492af3edaa59bea877b4b58d1b6c05221bc54bdeaa7e769cdd2ab66edf0cc"


def _v1_dict() -> dict:
    return json.loads(V1_PATH.read_text())


class TestLoadV1Verbatim(unittest.TestCase):
    def test_v1_loads_and_validates(self):
        manifest = load_manifest(V1_PATH)
        self.assertEqual(manifest.version, "1.0.0")
        self.assertEqual(manifest.file_sha256, V1_SHA256)
        self.assertEqual(manifest.signal_threshold, 50.0)
        self.assertEqual(manifest.bootstrap_seed, 20261202)
        self.assertEqual(manifest.amendments_applied, [])

    def test_v1_dict_validates_clean(self):
        self.assertEqual(validate_manifest_dict(_v1_dict()), [])


class TestValidation(unittest.TestCase):
    def test_missing_required_field(self):
        data = _v1_dict()
        del data["signal"]
        self.assertIn("missing required field: signal",
                      validate_manifest_dict(data))

    def test_wrong_denominator_rejected(self):
        data = _v1_dict()
        data["signal"]["denominator"] = "fdv"
        errors = validate_manifest_dict(data)
        self.assertTrue(any("denominator" in e for e in errors))

    def test_zero_threshold_rejected(self):
        data = _v1_dict()
        data["signal"]["threshold"] = 0
        self.assertTrue(any("threshold" in e
                            for e in validate_manifest_dict(data)))

    def test_overlapping_cohorts_rejected(self):
        data = _v1_dict()
        data["cohorts"][1]["start"] = "2026-04-01T00:00:00Z"
        self.assertTrue(any("overlaps" in e
                            for e in validate_manifest_dict(data)))

    def test_missing_test_cohort_rejected(self):
        data = _v1_dict()
        data["cohorts"] = [c for c in data["cohorts"] if c["name"] != "test"]
        self.assertTrue(any("missing cohort: test" in e
                            for e in validate_manifest_dict(data)))

    def test_two_primary_outcomes_rejected(self):
        data = _v1_dict()
        data["outcomes"][1]["primary"] = True
        self.assertTrue(any("exactly one primary" in e
                            for e in validate_manifest_dict(data)))

    def test_bad_code_hash_rejected(self):
        data = _v1_dict()
        data["code"]["sha256"] = "deadbeef"
        self.assertTrue(any("code.sha256" in e
                            for e in validate_manifest_dict(data)))


class TestTamperDetection(unittest.TestCase):
    def test_tampered_manifest_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            tampered = Path(tmp) / "manifest.json"
            data = _v1_dict()
            data["signal"]["threshold"] = 25.0  # in-place edit: forbidden
            tampered.write_text(json.dumps(data, sort_keys=True))
            with self.assertRaises(ManifestTamperedError):
                load_manifest(tampered)

    def test_unknown_version_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            unknown = Path(tmp) / "manifest.json"
            data = _v1_dict()
            data["version"] = "9.9.9"
            unknown.write_text(json.dumps(data, sort_keys=True))
            with self.assertRaises(UnknownVersionError):
                load_manifest(unknown)

    def test_invalid_json_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "manifest.json"
            bad.write_text("{not json")
            with self.assertRaises(ValueError):
                load_manifest(bad)


class TestAmendments(unittest.TestCase):
    def _amendment(self, **overrides) -> dict:
        base = {
            "amendment_id": "AMD-2026-12-03-01",
            "manifest_version": "1.0.0",
            "manifest_sha256": V1_SHA256,
            "changes": [{
                "field": "metrics.ci_method",
                "old_value": "Wilson 95%",
                "new_value": "Wilson 95% (amended)",
                "rationale": "synthetic test change",
            }],
            "rationale": "synthetic fixture",
            "approved_by": "test",
            "approved_date": "2026-12-03",
        }
        base.update(overrides)
        return base

    def test_amendment_applies_and_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            amd_dir = Path(tmp) / "amendments"
            amd_dir.mkdir()
            (amd_dir / "AMD-2026-12-03-01.json").write_text(
                json.dumps(self._amendment()))
            manifest = load_manifest_with_amendments(V1_PATH, amd_dir)
            self.assertEqual(manifest.data["metrics"]["ci_method"],
                             "Wilson 95% (amended)")
            self.assertEqual(manifest.amendments_applied,
                             ["AMD-2026-12-03-01"])
            self.assertNotEqual(manifest.effective_sha256,
                                manifest.file_sha256)
            # Base file untouched, frozen parameters unchanged.
            self.assertEqual(manifest.signal_threshold, 50.0)

    def test_amendment_wrong_old_value_refused(self):
        amendment = Amendment.from_dict(self._amendment())
        data = _v1_dict()
        data["metrics"]["ci_method"] = "something else"
        with self.assertRaises(AmendmentError):
            amendment.apply(data)

    def test_amendment_wrong_base_hash_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            amd_dir = Path(tmp) / "amendments"
            amd_dir.mkdir()
            (amd_dir / "AMD-2026-12-03-01.json").write_text(json.dumps(
                self._amendment(manifest_sha256="0" * 64)))
            with self.assertRaises(AmendmentError):
                load_manifest_with_amendments(V1_PATH, amd_dir)

    def test_amendment_wrong_version_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            amd_dir = Path(tmp) / "amendments"
            amd_dir.mkdir()
            (amd_dir / "AMD-2026-12-03-01.json").write_text(json.dumps(
                self._amendment(manifest_version="2.0.0")))
            with self.assertRaises(AmendmentError):
                load_manifest_with_amendments(V1_PATH, amd_dir)

    def test_amendment_to_frozen_threshold_is_explicit(self):
        # Changing a frozen parameter via amendment is allowed ONLY
        # through the explicit amendment path (never silently).
        with tempfile.TemporaryDirectory() as tmp:
            amd_dir = Path(tmp) / "amendments"
            amd_dir.mkdir()
            (amd_dir / "AMD-2026-12-03-02.json").write_text(json.dumps(
                self._amendment(
                    amendment_id="AMD-2026-12-03-02",
                    changes=[{
                        "field": "signal.threshold",
                        "old_value": 50.0,
                        "new_value": 25.0,
                        "rationale": "synthetic test of frozen-param path",
                    }]))
            )
            manifest = load_manifest_with_amendments(V1_PATH, amd_dir)
            self.assertEqual(manifest.signal_threshold, 25.0)
            self.assertEqual(manifest.file_sha256, V1_SHA256)

    def test_no_amendments_dir_loads_unamended(self):
        manifest = load_manifest_with_amendments(V1_PATH)
        self.assertEqual(manifest.amendments_applied, [])
        self.assertEqual(manifest.effective_sha256, manifest.file_sha256)


if __name__ == "__main__":
    unittest.main()
