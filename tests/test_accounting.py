"""Tests for run logs and request accounting. Synthetic fixtures only."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.experiments.accounting import RequestLedger, RunLogger  # noqa: E402


class TestRunLogger(unittest.TestCase):
    def test_json_lines_with_run_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "run.log.jsonl"
            logger = RunLogger(log_path, "run-test-001")
            logger.info("started", pools=10)
            logger.warning("caveat", note="minute window")
            lines = log_path.read_text().splitlines()
            self.assertEqual(len(lines), 2)
            first = json.loads(lines[0])
            self.assertEqual(first["run_id"], "run-test-001")
            self.assertEqual(first["level"], "INFO")
            self.assertEqual(first["event"], "started")
            self.assertEqual(first["detail"]["pools"], 10)
            self.assertIn("timestamp_utc", first)
            self.assertEqual(json.loads(lines[1])["level"], "WARNING")


class TestRequestLedger(unittest.TestCase):
    def test_record_and_cumulative(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = RequestLedger(
                Path(tmp) / "ledger.jsonl",
                allowances={"coingecko": 500000, "birdeye": 30000})
            entry = ledger.record("coingecko", "trades/range", 172,
                                  note="JOB 24h volume")
            self.assertEqual(entry.cumulative_calls, 172)
            self.assertEqual(entry.remaining, 500000 - 172)
            ledger.record("coingecko", "trades/range", 10)
            self.assertEqual(ledger.cumulative("coingecko"), 182)
            self.assertEqual(ledger.remaining("coingecko"), 500000 - 182)

    def test_exceeding_allowance_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = RequestLedger(Path(tmp) / "ledger.jsonl",
                                   allowances={"birdeye": 100})
            ledger.record("birdeye", "ohlcv", 90)
            with self.assertRaises(ValueError):
                ledger.record("birdeye", "ohlcv", 20)
            # Explicit override is recorded, not silently allowed.
            entry = ledger.record("birdeye", "ohlcv", 20, force=True,
                                  note="approved override")
            self.assertEqual(entry.cumulative_calls, 110)

    def test_provider_reported_cumulative_reconciles(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = RequestLedger(Path(tmp) / "ledger.jsonl",
                                   allowances={"coingecko": 500000})
            ledger.record("coingecko", "trades/range", 100)
            # /key says 360 used, but the ledger only saw 100 of them:
            # the ledger adopts the provider figure and notes the drift.
            entry = ledger.record(
                "coingecko", "/key", 0,
                provider_reported_cumulative=360)
            self.assertEqual(entry.cumulative_calls, 360)
            self.assertIn("provider-reported", entry.note)
            self.assertEqual(ledger.cumulative("coingecko"), 360)

    def test_unknown_provider_has_no_allowance(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = RequestLedger(Path(tmp) / "ledger.jsonl")
            entry = ledger.record("public-rpc", "getTransaction", 5)
            self.assertIsNone(entry.allowance)
            self.assertIsNone(entry.remaining)

    def test_entries_persist_across_instances(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.jsonl"
            RequestLedger(path, allowances={"coingecko": 500000}).record(
                "coingecko", "trades/range", 50)
            reopened = RequestLedger(path, allowances={"coingecko": 500000})
            self.assertEqual(reopened.cumulative("coingecko"), 50)


if __name__ == "__main__":
    unittest.main()
