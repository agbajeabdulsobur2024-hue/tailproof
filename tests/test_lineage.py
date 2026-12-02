"""Tests for token-to-pool lineage and identity confidence.

Synthetic fixtures only — mint/pool addresses below are invented.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.identity.lineage import (  # noqa: E402
    INSUFFICIENT_EVIDENCE,
    Confidence,
    InsufficientEvidence,
    MigrationLink,
    PoolRecord,
    TokenRecord,
    assess_confidence,
    downstream_outcome,
    require_resolved,
)


def _pool(**overrides):
    base = {
        "address": "POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "launchpad": "pump.fun",
        "creation_ts": "2026-10-27T19:13:28Z",
        "creation_slot": 400000000,
        "creation_signature": "sig00000000000000000000000000000000000000000000000000000000000001",
    }
    base.update(overrides)
    return PoolRecord(**base)


class TestConfidence(unittest.TestCase):
    def test_high_when_fully_attested(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool(migration=MigrationLink(
                source_pool="CURVEaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                destination_pool="POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                slot=400010000,
                signature="sigmig0000000000000000000000000000000000000000000000000000000001",
                evidence_ref="evidence/20261202T000000Z_migration.json",
            ))],
        )
        self.assertEqual(assess_confidence(record), Confidence.HIGH)

    def test_medium_when_creation_signature_missing(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool(creation_signature=None)],
        )
        self.assertEqual(assess_confidence(record), Confidence.MEDIUM)

    def test_low_when_migration_unattested(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool(migration=MigrationLink(
                source_pool="CURVEaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                destination_pool="POOLaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            ))],
        )
        self.assertEqual(assess_confidence(record), Confidence.LOW)

    def test_low_when_creation_timestamp_missing(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool(creation_ts=None)],
        )
        self.assertEqual(assess_confidence(record), Confidence.LOW)

    def test_unresolved_when_no_mint(self):
        record = TokenRecord(mint=None, pools=[_pool()])
        self.assertEqual(assess_confidence(record), Confidence.UNRESOLVED)

    def test_unresolved_when_conflicting_mints(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            claimed_mints=("MINTbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",),
            pools=[_pool()],
        )
        self.assertEqual(assess_confidence(record), Confidence.UNRESOLVED)

    def test_unresolved_when_no_pools(self):
        record = TokenRecord(mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
        self.assertEqual(assess_confidence(record), Confidence.UNRESOLVED)

    def test_unresolved_when_pool_has_no_address(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool(address="")],
        )
        self.assertEqual(assess_confidence(record), Confidence.UNRESOLVED)


class TestDownstreamGate(unittest.TestCase):
    def test_require_resolved_raises_on_unresolved(self):
        record = TokenRecord(mint=None, pools=[_pool()])
        with self.assertRaises(InsufficientEvidence):
            require_resolved(record)

    def test_require_resolved_passes_when_resolved(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool()])
        self.assertIs(require_resolved(record), record)

    def test_downstream_outcome_forces_insufficient_evidence(self):
        record = TokenRecord(mint=None, pools=[_pool()])
        self.assertEqual(downstream_outcome(record), INSUFFICIENT_EVIDENCE)

    def test_downstream_outcome_resolved_when_confident(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool()])
        self.assertEqual(downstream_outcome(record), "RESOLVED")

    def test_destination_pools_listed(self):
        record = TokenRecord(
            mint="MINTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            pools=[_pool(migration=MigrationLink(
                source_pool="CURVEaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                destination_pool="DESTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                slot=1, signature="sig"))],
        )
        self.assertEqual(record.destination_pools(),
                         ["DESTaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"])


if __name__ == "__main__":
    unittest.main()
