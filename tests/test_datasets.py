"""Tests for dataset and population manifests. Synthetic fixtures only."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.data.datasets import (  # noqa: E402
    load_dataset_manifest,
    load_population_manifest,
    validate_dataset_manifest,
    validate_population_manifest,
)

GOOD_DATASET = {
    "dataset_id": "bitquery-sample-20261001",
    "source_provider": "bitquery",
    "source_dataset": "solana_amm_lp_liquidity",
    "source_location": "evidence/bitquery_sample_20261001.parquet",
    "coverage_start": "2026-10-01T00:00:00Z",
    "coverage_end": "2026-10-01T06:40:02Z",
    "row_count": 1333,
    "sha256": "961dbbf32d4c7e3dc402679dabc2dafeb87da70adff0f41e07d9b0a7db6fd82b",
    "known_omissions": [{
        "description": "sample covers 1 Oct 2026 00:00-06:40 UTC only",
        "reason": "COVERAGE_GAP",
        "estimated_impact": "cannot test reconstruction for other dates",
    }],
}

GOOD_POPULATION = {
    "population_id": "synthetic-frame-1",
    "experiment_manifest_version": "1.0.0",
    "frame_definition": "synthetic creation-event frame",
    "launchpads": ["pump.fun"],
    "frame_start": "2026-02-01T00:00:00Z",
    "frame_end": "2026-09-30T23:59:59Z",
    "cohorts": [
        {"name": "train", "start": "2026-02-01T00:00:00Z",
         "end": "2026-04-30T23:59:59Z"},
        {"name": "validation", "start": "2026-05-01T00:00:00Z",
         "end": "2026-06-30T23:59:59Z"},
        {"name": "test", "start": "2026-07-01T00:00:00Z",
         "end": "2026-09-30T23:59:59Z"},
    ],
    "inclusion_rules": ["created by pump.fun program"],
    "pools": [{
        "pool_address": "POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "mint": "MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "launchpad": "pump.fun",
        "creation_ts": "2026-03-15T10:00:00Z",
        "entered_frame_via_source": "bitquery-solana-amm-lp-liquidity",
        "entered_frame_via_evidence": "evidence/sample.parquet#sha256:abcd",
    }],
    "exclusions": [],
}


class TestDatasetManifest(unittest.TestCase):
    def test_valid_dataset_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dataset.json"
            path.write_text(json.dumps(GOOD_DATASET))
            manifest = load_dataset_manifest(path)
            self.assertEqual(manifest.row_count, 1333)
            self.assertEqual(len(manifest.known_omissions), 1)

    def test_valid_dataset_dict_validates_clean(self):
        self.assertEqual(validate_dataset_manifest(GOOD_DATASET), [])

    def test_reversed_coverage_rejected(self):
        data = dict(GOOD_DATASET, coverage_start="2026-10-02T00:00:00Z")
        self.assertTrue(any("coverage_end" in e
                            for e in validate_dataset_manifest(data)))

    def test_bad_sha_rejected(self):
        data = dict(GOOD_DATASET, sha256="xyz")
        self.assertTrue(any("sha256" in e
                            for e in validate_dataset_manifest(data)))

    def test_negative_row_count_rejected(self):
        data = dict(GOOD_DATASET, row_count=-1)
        self.assertTrue(any("row_count" in e
                            for e in validate_dataset_manifest(data)))

    def test_missing_known_omissions_field_rejected(self):
        data = dict(GOOD_DATASET)
        del data["known_omissions"]
        self.assertTrue(any("known_omissions" in e
                            for e in validate_dataset_manifest(data)))

    def test_omission_without_description_rejected(self):
        data = dict(GOOD_DATASET, known_omissions=[{"reason": "COVERAGE_GAP"}])
        self.assertTrue(any("description" in e
                            for e in validate_dataset_manifest(data)))


class TestPopulationManifest(unittest.TestCase):
    def test_valid_population_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "population.json"
            path.write_text(json.dumps(GOOD_POPULATION))
            manifest = load_population_manifest(path)
            self.assertEqual(manifest.pool_count(), 1)

    def test_duplicate_pool_rejected(self):
        data = json.loads(json.dumps(GOOD_POPULATION))
        data["pools"].append(dict(data["pools"][0]))
        self.assertTrue(any("duplicate pool" in e
                            for e in validate_population_manifest(data)))

    def test_missing_lineage_rejected(self):
        data = json.loads(json.dumps(GOOD_POPULATION))
        del data["pools"][0]["entered_frame_via_evidence"]
        self.assertTrue(any("entered_frame_via_evidence" in e
                            for e in validate_population_manifest(data)))

    def test_pool_outside_frame_rejected(self):
        data = json.loads(json.dumps(GOOD_POPULATION))
        data["pools"][0]["creation_ts"] = "2026-12-01T00:00:00Z"
        self.assertTrue(any("outside the frame window" in e
                            for e in validate_population_manifest(data)))

    def test_cohort_outside_frame_rejected(self):
        data = json.loads(json.dumps(GOOD_POPULATION))
        data["cohorts"][0]["start"] = "2026-01-01T00:00:00Z"
        self.assertTrue(any("outside the frame window" in e
                            for e in validate_population_manifest(data)))

    def test_empty_frame_is_valid_but_empty(self):
        data = json.loads(json.dumps(GOOD_POPULATION))
        data["pools"] = []
        self.assertEqual(validate_population_manifest(data), [])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "population.json"
            path.write_text(json.dumps(data))
            self.assertEqual(load_population_manifest(path).pool_count(), 0)


if __name__ == "__main__":
    unittest.main()
