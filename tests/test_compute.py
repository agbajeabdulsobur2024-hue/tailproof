"""Tests for deterministic computation helpers. Synthetic fixtures only."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.experiments.compute import (  # noqa: E402
    canonical_json,
    median,
    median_iqr,
    seeded_random,
    sha256_object,
)


class TestDeterminism(unittest.TestCase):
    def test_canonical_json_is_order_independent(self):
        a = canonical_json({"b": 1, "a": {"d": 4, "c": 3}})
        b = canonical_json({"a": {"c": 3, "d": 4}, "b": 1})
        self.assertEqual(a, b)

    def test_sha256_object_is_stable(self):
        self.assertEqual(sha256_object({"x": [1, 2, 3]}),
                         sha256_object({"x": [1, 2, 3]}))
        self.assertNotEqual(sha256_object({"x": [1, 2, 3]}),
                            sha256_object({"x": [1, 2, 4]}))

    def test_seeded_random_reproduces_sequence(self):
        first = [seeded_random(20261202).random() for _ in range(1)]
        rng_a = seeded_random(20261202)
        rng_b = seeded_random(20261202)
        self.assertEqual([rng_a.random() for _ in range(5)],
                         [rng_b.random() for _ in range(5)])
        self.assertEqual(first, [seeded_random(20261202).random()])

    def test_seeded_random_rejects_non_integer_seed(self):
        with self.assertRaises(ValueError):
            seeded_random("20261202")

    def test_median(self):
        self.assertEqual(median([3, 1, 2]), 2.0)
        self.assertEqual(median([4, 1, 2, 3]), 2.5)
        self.assertIsNone(median([]))

    def test_median_iqr_lead_time(self):
        summary = median_iqr([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0])
        self.assertEqual(summary["n"], 8)
        self.assertEqual(summary["median"], 4.5)
        self.assertAlmostEqual(summary["q1"], 2.75)
        self.assertAlmostEqual(summary["q3"], 6.25)

    def test_median_iqr_empty(self):
        summary = median_iqr([])
        self.assertEqual(summary["n"], 0)
        self.assertIsNone(summary["median"])


if __name__ == "__main__":
    unittest.main()
