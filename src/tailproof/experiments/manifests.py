"""Versioned experiment manifests: schema, loader, amendments.

A manifest is a JSON document. Rules:

- The loader validates a manifest against the schema and refuses to
  run on an unknown version.
- A frozen manifest file must hash to its registered sha256. An
  altered file is refused outright — changes never happen by editing
  the frozen file in place.
- Changes happen only through amendment documents (separate files,
  see ``research/manifest/AMENDMENTS.md``). An amendment lists
  field-level changes with old/new values, a rationale, and an
  approver. The loader applies amendments in order, verifying each
  old value matches, and records the amendment chain on the effective
  manifest. The effective manifest's hash is recorded in run records.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from tailproof.config.manifests import KNOWN_MANIFESTS
from tailproof.experiments.compute import canonical_json

__all__ = [
    "ManifestError",
    "UnknownVersionError",
    "ManifestTamperedError",
    "AmendmentError",
    "Manifest",
    "Amendment",
    "load_manifest",
    "load_manifest_with_amendments",
    "validate_manifest_dict",
    "REQUIRED_FIELDS",
]

REQUIRED_FIELDS = {
    "version": str,
    "manifest_kind": str,
    "status": str,
    "signal": dict,
    "cohorts": list,
    "outcomes": list,
    "metrics": dict,
}

# Frozen parameters: an amendment may change these only by naming them
# explicitly in its changes list; the loader never silently alters them.
FROZEN_PARAMETER_PATHS = (
    "signal.threshold",
    "signal.denominator",
    "signal.observation_offset_hours",
    "signal.volume_window_hours",
)


class ManifestError(ValueError):
    """Base class for manifest problems."""


class UnknownVersionError(ManifestError):
    """The manifest version is not in the registry."""


class ManifestTamperedError(ManifestError):
    """The manifest file's hash does not match the registry."""


class AmendmentError(ManifestError):
    """An amendment document is invalid or does not apply cleanly."""


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _get_nested(data: dict, dotted: str):
    node = data
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            raise AmendmentError(f"field path not present: {dotted}")
        node = node[part]
    return node


def _set_nested(data: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    node = data
    for part in parts[:-1]:
        if not isinstance(node, dict) or part not in node:
            raise AmendmentError(f"field path not present: {dotted}")
        node = node[part]
    node[parts[-1]] = value


def validate_manifest_dict(data: dict) -> list[str]:
    """Validate a manifest dict against the schema. Returns error list.

    An empty list means valid. Checks: required fields and types,
    signal parameters, cohorts chronological and non-overlapping with
    train before validation before test, outcomes include exactly one
    primary, metrics seed present, code hash present when code is given.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["manifest root must be a JSON object"]
    for name, kind in REQUIRED_FIELDS.items():
        if name not in data:
            errors.append(f"missing required field: {name}")
        elif not isinstance(data[name], kind):
            errors.append(f"field {name} must be {kind.__name__}")

    signal = data.get("signal")
    if isinstance(signal, dict):
        threshold = signal.get("threshold")
        if not isinstance(threshold, (int, float)) or threshold <= 0:
            errors.append("signal.threshold must be a positive number")
        if signal.get("denominator") not in ("liquidity",):
            errors.append(
                "signal.denominator must be 'liquidity' "
                "(never FDV/market cap)"
            )
        if signal.get("observation_offset_hours") != 24:
            errors.append("signal.observation_offset_hours must be 24")
        if signal.get("volume_window_hours") != 24:
            errors.append("signal.volume_window_hours must be 24")

    cohorts = data.get("cohorts")
    if isinstance(cohorts, list):
        names = [c.get("name") for c in cohorts if isinstance(c, dict)]
        for expected in ("train", "validation", "test"):
            if expected not in names:
                errors.append(f"missing cohort: {expected}")
        prev_end: str | None = None
        for cohort in cohorts:
            if not isinstance(cohort, dict):
                errors.append("cohort entries must be objects")
                continue
            start, end = cohort.get("start"), cohort.get("end")
            if not (isinstance(start, str) and isinstance(end, str)):
                errors.append(f"cohort {cohort.get('name')}: start/end must be ISO strings")
                continue
            if end <= start:
                errors.append(f"cohort {cohort.get('name')}: end must be after start")
            if prev_end is not None and start <= prev_end:
                errors.append(
                    f"cohort {cohort.get('name')}: overlaps or precedes previous cohort"
                )
            prev_end = end

    outcomes = data.get("outcomes")
    if isinstance(outcomes, list):
        primaries = [o for o in outcomes
                     if isinstance(o, dict) and o.get("primary") is True]
        if len(primaries) != 1:
            errors.append("outcomes must contain exactly one primary outcome")
        if not any(isinstance(o, dict) and o.get("id") == "O-A"
                   for o in outcomes):
            errors.append("outcomes must contain primary outcome O-A")

    metrics = data.get("metrics")
    if isinstance(metrics, dict):
        seed = metrics.get("cluster_bootstrap_seed")
        if not isinstance(seed, int):
            errors.append("metrics.cluster_bootstrap_seed must be an integer")

    code = data.get("code")
    if isinstance(code, dict):
        sha = code.get("sha256", "")
        if not (isinstance(sha, str) and len(sha) == 64
                and all(c in "0123456789abcdef" for c in sha)):
            errors.append("code.sha256 must be a 64-char lowercase hex digest")
    return errors


@dataclass
class Manifest:
    """A loaded, validated manifest plus provenance."""

    data: dict
    version: str
    source_path: Path
    file_sha256: str
    amendments_applied: list[str] = field(default_factory=list)

    @property
    def effective_sha256(self) -> str:
        """Hash of the effective (post-amendment) manifest content.

        Canonical JSON (sorted keys, compact separators), so the
        effective hash of an unamended manifest equals its file hash.
        """
        return _sha256_bytes(canonical_json(self.data))

    @property
    def signal_threshold(self) -> float:
        return float(self.data["signal"]["threshold"])

    @property
    def bootstrap_seed(self) -> int:
        return int(self.data["metrics"]["cluster_bootstrap_seed"])


@dataclass
class Amendment:
    """One amendment document (separate file, never an in-place edit)."""

    amendment_id: str
    manifest_version: str
    manifest_sha256: str
    changes: list[dict]
    rationale: str
    approved_by: str
    approved_date: str

    @classmethod
    def from_dict(cls, data: dict) -> "Amendment":
        required = ("amendment_id", "manifest_version", "manifest_sha256",
                    "changes", "rationale", "approved_by", "approved_date")
        missing = [k for k in required if k not in data]
        if missing:
            raise AmendmentError(f"amendment missing fields: {missing}")
        if not isinstance(data["changes"], list) or not data["changes"]:
            raise AmendmentError("amendment must list at least one change")
        for change in data["changes"]:
            for key in ("field", "old_value", "new_value"):
                if key not in change:
                    raise AmendmentError(f"amendment change missing {key}: {change}")
        return cls(
            amendment_id=data["amendment_id"],
            manifest_version=data["manifest_version"],
            manifest_sha256=data["manifest_sha256"],
            changes=data["changes"],
            rationale=data["rationale"],
            approved_by=data["approved_by"],
            approved_date=data["approved_date"],
        )

    def apply(self, manifest_data: dict) -> dict:
        """Apply the amendment to a copy of the manifest data.

        Each change's old_value must match the current value, so an
        amendment cannot silently apply to a different base.
        """
        updated = json.loads(json.dumps(manifest_data))
        for change in self.changes:
            field_path = change["field"]
            current = _get_nested(updated, field_path)
            if current != change["old_value"]:
                raise AmendmentError(
                    f"amendment {self.amendment_id}: field {field_path} "
                    f"is {current!r}, expected old_value "
                    f"{change['old_value']!r}; refusing to apply"
                )
            _set_nested(updated, field_path, change["new_value"])
        return updated


def load_manifest(path: str | Path) -> Manifest:
    """Load and validate a manifest file.

    Refuses (raises) on: unknown version, tampered file (hash mismatch
    against the registry), or schema validation errors.
    """
    path = Path(path)
    if not path.is_file():
        raise ManifestError(f"manifest file not found: {path}")
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ManifestError(f"manifest is not valid JSON: {exc}") from exc

    version = data.get("version") if isinstance(data, dict) else None
    if version not in KNOWN_MANIFESTS:
        raise UnknownVersionError(
            f"unknown manifest version {version!r}; known versions: "
            f"{sorted(KNOWN_MANIFESTS)} — refusing to run"
        )
    expected = KNOWN_MANIFESTS[version]["sha256"]
    actual = _sha256_bytes(raw)
    if actual != expected:
        raise ManifestTamperedError(
            f"manifest {path} sha256 {actual} does not match registered "
            f"{expected} for version {version}; the frozen manifest was "
            "altered — refusing to run. Changes require an amendment "
            "document, never an in-place edit."
        )
    errors = validate_manifest_dict(data)
    if errors:
        raise ManifestError(f"manifest validation failed: {errors}")
    return Manifest(data=data, version=version, source_path=path,
                    file_sha256=actual)


def load_manifest_with_amendments(path: str | Path,
                                  amendments_dir: str | Path | None = None
                                  ) -> Manifest:
    """Load a manifest and apply amendment documents from a directory.

    Amendment files are ``*.json`` in ``amendments_dir``, applied in
    ``amendment_id`` order. Each amendment must target this manifest's
    version and base sha256. The returned manifest records the applied
    amendment ids and its effective hash. If no amendments directory is
    given, the manifest loads unamended.
    """
    manifest = load_manifest(path)
    if amendments_dir is None:
        return manifest
    amendments_path = Path(amendments_dir)
    if not amendments_path.is_dir():
        raise AmendmentError(f"amendments directory not found: {amendments_path}")
    amendments: list[Amendment] = []
    for file in sorted(amendments_path.glob("*.json")):
        if file.name.startswith("TEMPLATE"):
            continue
        amendments.append(Amendment.from_dict(json.loads(file.read_text())))
    amendments.sort(key=lambda a: a.amendment_id)
    data = manifest.data
    applied: list[str] = []
    for amendment in amendments:
        if amendment.manifest_version != manifest.version:
            raise AmendmentError(
                f"amendment {amendment.amendment_id} targets version "
                f"{amendment.manifest_version}, manifest is {manifest.version}"
            )
        if amendment.manifest_sha256 != manifest.file_sha256:
            raise AmendmentError(
                f"amendment {amendment.amendment_id} targets base sha256 "
                f"{amendment.manifest_sha256}, manifest file is "
                f"{manifest.file_sha256}"
            )
        data = amendment.apply(data)
        applied.append(amendment.amendment_id)
    errors = validate_manifest_dict(data)
    if errors:
        raise ManifestError(
            f"manifest validation failed after amendments {applied}: {errors}"
        )
    manifest.data = data
    manifest.amendments_applied = applied
    return manifest
