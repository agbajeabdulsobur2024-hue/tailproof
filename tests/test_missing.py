"""Tests for the missing-data taxonomy. Synthetic fixtures only."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.experiments.missing import (  # noqa: E402
    HANDLING_RULES,
    MissingDataError,
    MissingReason,
    MissingRecord,
    MissingRegistry,
    missing_value,
)


class TestTaxonomy(unittest.TestCase):
    def test_all_six_required_reasons_exist(self):
        for name in ("NOT_COLLECTED", "EMPTY_RESPONSE", "CENSORED_AT_CAP",
                     "UNINDEXED", "FAILED_TRANSACTION", "AMBIGUOUS_ZERO"):
            self.assertIn(name, MissingReason.__members__)

    def test_no_reason_maps_to_treat_as_zero(self):
        for reason, rule in HANDLING_RULES.items():
            self.assertNotIn("zero", rule["action"],
                             f"{reason} must never map to zero")

    def test_missing_value_is_none_not_zero(self):
        self.assertIsNone(missing_value(MissingReason.NOT_COLLECTED))
        self.assertIsNot(missing_value(MissingReason.AMBIGUOUS_ZERO), 0)

    def test_missing_value_requires_a_reason(self):
        with self.assertRaises(MissingDataError):
            missing_value("NOT_COLLECTED")  # plain string, not the enum

    def test_ambiguous_zero_flagged_for_review(self):
        rule = HANDLING_RULES[MissingReason.AMBIGUOUS_ZERO]
        self.assertEqual(rule["action"], "exclude_and_flag_for_review")

    def test_censored_at_cap_is_lower_bound_only(self):
        rule = HANDLING_RULES[MissingReason.CENSORED_AT_CAP]
        self.assertEqual(rule["action"], "exclude_from_point_estimate")


class TestRegistry(unittest.TestCase):
    def test_record_and_summary(self):
        registry = MissingRegistry()
        registry.record_missing(
            "POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "liquidity_at_T",
            "2026-10-27T19:13:28Z", "2026-10-28T19:13:28Z",
            MissingReason.PROVIDER_GATED, "Birdeye liquidity/history 401")
        registry.record_missing(
            "POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "volume_24h_usd",
            "2026-10-27T19:13:28Z", "2026-10-28T19:13:28Z",
            MissingReason.CENSORED_AT_CAP, "250-page cap hit")
        registry.record_missing(
            "POOLbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "liquidity_at_T",
            "2026-10-27T19:13:28Z", "2026-10-28T19:13:28Z",
            MissingReason.NOT_COLLECTED)
        summary = registry.summary()
        self.assertEqual(summary["total_missing"], 3)
        self.assertEqual(summary["by_reason"]["PROVIDER_GATED"], 1)
        self.assertEqual(summary["by_reason"]["CENSORED_AT_CAP"], 1)
        self.assertEqual(summary["excluded_pools"], 2)

    def test_jsonl_round_trip(self):
        registry = MissingRegistry()
        registry.record_missing(
            "POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "trades",
            "2026-10-27T19:13:28Z", "2026-10-28T19:13:28Z",
            MissingReason.EMPTY_RESPONSE, "provider returned empty page")
        restored = MissingRegistry.from_jsonl(registry.to_jsonl())
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored.summary()["total_missing"], 1)

    def test_record_carries_handling_rule(self):
        record = MissingRecord(
            pool_address="POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            field="liquidity_at_T",
            window_start="2026-10-27T19:13:28Z",
            window_end="2026-10-28T19:13:28Z",
            reason=MissingReason.UNINDEXED)
        self.assertEqual(record.handling()["action"], "exclude")
        self.assertIn("handling", record.as_dict())


if __name__ == "__main__":
    unittest.main()
