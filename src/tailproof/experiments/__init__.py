"""Reproducible experiment infrastructure: manifests, evidence store,
timestamps, missing-data taxonomy, accounting, run records.
"""

from tailproof.experiments.accounting import RequestLedger, RunLogger
from tailproof.experiments.compute import (
    canonical_json,
    median_iqr,
    seeded_random,
    sha256_file,
    sha256_object,
)
from tailproof.experiments.evidence import EvidenceStore
from tailproof.experiments.eligibility import (
    AdmissionReport,
    BoundaryTrade,
    EligibilityDecision,
    EligibilityError,
    admit_observations,
    attach_boundary_trade,
    check_pool_eligibility,
    prepare_experiment_records,
    save_boundary_trade,
)
from tailproof.experiments.manifests import (
    load_manifest,
    load_manifest_with_amendments,
)
from tailproof.experiments.missing import MissingReason, MissingRegistry
from tailproof.experiments.timestamps import (
    coingecko_window,
    parse_timestamp,
    to_iso,
)

__all__ = [
    "RequestLedger",
    "RunLogger",
    "canonical_json",
    "median_iqr",
    "seeded_random",
    "sha256_file",
    "sha256_object",
    "EvidenceStore",
    "AdmissionReport",
    "BoundaryTrade",
    "EligibilityDecision",
    "EligibilityError",
    "admit_observations",
    "attach_boundary_trade",
    "check_pool_eligibility",
    "prepare_experiment_records",
    "save_boundary_trade",
    "load_manifest",
    "load_manifest_with_amendments",
    "MissingReason",
    "MissingRegistry",
    "coingecko_window",
    "parse_timestamp",
    "to_iso",
]
