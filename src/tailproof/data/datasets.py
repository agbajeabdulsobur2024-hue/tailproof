"""Dataset and population manifests.

Schemas formalising the patterns in the research workspace:

- :class:`DatasetManifest` — a dataset manifest: source, coverage
  window, row counts, known omissions, and the sha256 of the file it
  describes (from ``data/DATA_COVERAGE_v1_2026-12-02.md``: every raw
  response file's hash is recorded at collection time, write-once).
- :class:`PopulationManifest` — a population manifest: cohort
  definition, inclusion rules, and the lineage of how each pool
  entered the frame (from
  ``population/POPULATION_MANIFEST_v1_2026-12-02.md``: the frame is a
  creation-event frame; every pool must record how it entered it).

Both validate strictly: missing fields, out-of-order windows,
duplicate pool addresses, pools outside the frame window, and
missing lineage are errors, not warnings.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

__all__ = [
    "DatasetManifest",
    "PopulationManifest",
    "PopulationPoolEntry",
    "validate_dataset_manifest",
    "validate_population_manifest",
    "load_dataset_manifest",
    "load_population_manifest",
]

_HEX64 = set("0123456789abcdef")


def _is_sha256(value) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(c in _HEX64 for c in value))


@dataclass
class DatasetManifest:
    """Manifest for one collected dataset file."""

    dataset_id: str
    source_provider: str
    source_dataset: str
    source_location: str  # URL or evidence-store path
    coverage_start: str  # ISO 8601 UTC
    coverage_end: str  # ISO 8601 UTC
    row_count: int
    sha256: str
    known_omissions: list[dict] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    created_at: str = ""
    created_by: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def validate_dataset_manifest(data: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["dataset manifest root must be a JSON object"]
    for name in ("dataset_id", "source_provider", "source_dataset",
                 "source_location", "coverage_start", "coverage_end",
                 "row_count", "sha256", "known_omissions"):
        if name not in data:
            errors.append(f"missing required field: {name}")
    if isinstance(data.get("coverage_start"), str) and isinstance(
            data.get("coverage_end"), str):
        if data["coverage_end"] <= data["coverage_start"]:
            errors.append("coverage_end must be after coverage_start")
    if "row_count" in data and (
            not isinstance(data["row_count"], int) or data["row_count"] < 0):
        errors.append("row_count must be a non-negative integer")
    if "sha256" in data and not _is_sha256(data["sha256"]):
        errors.append("sha256 must be a 64-char lowercase hex digest")
    omissions = data.get("known_omissions")
    if omissions is not None and not isinstance(omissions, list):
        errors.append("known_omissions must be a list")
    elif isinstance(omissions, list):
        for omission in omissions:
            if not isinstance(omission, dict) or "description" not in omission:
                errors.append("each known_omission needs a description")
    return errors


@dataclass
class PopulationPoolEntry:
    """One pool in the population frame, with its entry lineage."""

    pool_address: str
    mint: str
    launchpad: str
    creation_ts: str  # ISO 8601 UTC
    entered_frame_via_source: str  # e.g. "bitquery-solana-amm-lp-liquidity"
    entered_frame_via_evidence: str  # evidence-store path + sha256, or query ref
    migration_destination_pool: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class PopulationManifest:
    """Manifest for a creation-event population frame."""

    population_id: str
    experiment_manifest_version: str
    frame_definition: str
    launchpads: list[str]
    frame_start: str  # ISO 8601 UTC
    frame_end: str  # ISO 8601 UTC
    cohorts: list[dict]  # [{name, start, end}]
    inclusion_rules: list[str]
    pools: list[PopulationPoolEntry] = field(default_factory=list)
    exclusions: list[dict] = field(default_factory=list)
    created_at: str = ""

    def as_dict(self) -> dict:
        data = asdict(self)
        data["pools"] = [p.as_dict() for p in self.pools]
        return data

    def pool_count(self) -> int:
        return len(self.pools)


def validate_population_manifest(data: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["population manifest root must be a JSON object"]
    for name in ("population_id", "experiment_manifest_version",
                 "frame_definition", "launchpads", "frame_start",
                 "frame_end", "cohorts", "inclusion_rules", "pools"):
        if name not in data:
            errors.append(f"missing required field: {name}")
    if isinstance(data.get("frame_start"), str) and isinstance(
            data.get("frame_end"), str):
        if data["frame_end"] <= data["frame_start"]:
            errors.append("frame_end must be after frame_start")

    cohorts = data.get("cohorts")
    if isinstance(cohorts, list):
        for cohort in cohorts:
            if not isinstance(cohort, dict):
                errors.append("cohort entries must be objects")
                continue
            if cohort.get("start", "") < data.get("frame_start", "") or \
                    cohort.get("end", "") > data.get("frame_end", ""):
                errors.append(
                    f"cohort {cohort.get('name')} lies outside the frame window")

    pools = data.get("pools")
    if isinstance(pools, list):
        seen: set[str] = set()
        for pool in pools:
            if not isinstance(pool, dict):
                errors.append("pool entries must be objects")
                continue
            address = pool.get("pool_address")
            if not address:
                errors.append("pool entry missing pool_address")
                continue
            if address in seen:
                errors.append(f"duplicate pool address in frame: {address}")
            seen.add(address)
            for field_name in ("mint", "launchpad", "creation_ts",
                               "entered_frame_via_source",
                               "entered_frame_via_evidence"):
                if not pool.get(field_name):
                    errors.append(
                        f"pool {address}: missing {field_name} "
                        "(lineage of how each pool entered the frame is required)")
            creation = pool.get("creation_ts", "")
            if isinstance(creation, str) and creation:
                if creation < data.get("frame_start", "") or \
                        creation > data.get("frame_end", ""):
                    errors.append(
                        f"pool {address}: creation_ts {creation} outside "
                        "the frame window")
    return errors


def _load_json(path: str | Path) -> dict:
    path = Path(path)
    return json.loads(path.read_text())


def load_dataset_manifest(path: str | Path) -> DatasetManifest:
    data = _load_json(path)
    errors = validate_dataset_manifest(data)
    if errors:
        raise ValueError(f"dataset manifest invalid: {errors}")
    return DatasetManifest(**{k: v for k, v in data.items()
                              if k in DatasetManifest.__dataclass_fields__})


def load_population_manifest(path: str | Path) -> PopulationManifest:
    data = _load_json(path)
    errors = validate_population_manifest(data)
    if errors:
        raise ValueError(f"population manifest invalid: {errors}")
    pools = [PopulationPoolEntry(**p) for p in data.get("pools", [])]
    rest = {k: v for k, v in data.items()
            if k in PopulationManifest.__dataclass_fields__ and k != "pools"}
    return PopulationManifest(pools=pools, **rest)
