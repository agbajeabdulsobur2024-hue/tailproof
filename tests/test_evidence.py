"""Tests for the write-once evidence store. Synthetic fixtures only."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.experiments.evidence import EvidenceStore  # noqa: E402


class TestEvidenceStore(unittest.TestCase):
    def test_store_writes_timestamped_file_and_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(tmp)
            entry = store.store(b'{"a": 1}', "synthetic-probe", ".json")
            self.assertTrue(entry.filename.startswith("20"))
            self.assertTrue(entry.filename.endswith("_synthetic-probe.json"))
            self.assertEqual(entry.size_bytes, 8)
            ledger = (Path(tmp) / "evidence_manifest.jsonl").read_text()
            self.assertIn(entry.filename, ledger)
            self.assertIn(entry.sha256, ledger)

    def test_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(tmp)
            store.store(b"first", "same-label", timestamp="20261202T000000Z")
            with self.assertRaises(FileExistsError):
                store.store(b"second", "same-label",
                            timestamp="20261202T000000Z")

    def test_verify_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(tmp)
            store.store(b"one", "a")
            store.store(b"two", "b")
            report = store.verify()
            self.assertTrue(report.ok)
            self.assertEqual(report.checked, 2)
            self.assertEqual(report.mismatches, [])
            self.assertEqual(report.unledgered_files, [])

    def test_verify_detects_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(tmp)
            entry = store.store(b"original", "a")
            (Path(tmp) / entry.filename).write_bytes(b"tampered!")
            report = store.verify()
            self.assertFalse(report.ok)
            self.assertTrue(any(m["problem"] == "sha256 mismatch"
                                for m in report.mismatches))

    def test_verify_detects_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(tmp)
            entry = store.store(b"original", "a")
            (Path(tmp) / entry.filename).unlink()
            report = store.verify()
            self.assertFalse(report.ok)
            self.assertTrue(any(m["problem"] == "missing file"
                                for m in report.mismatches))

    def test_verify_detects_unledgered_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(tmp)
            store.store(b"one", "a")
            (Path(tmp) / "stray.json").write_text("{}")
            report = store.verify()
            self.assertFalse(report.ok)
            self.assertIn("stray.json", report.unledgered_files)

    def test_invalid_label_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EvidenceStore(tmp)
            with self.assertRaises(ValueError):
                store.store(b"x", "bad/label")


if __name__ == "__main__":
    unittest.main()
