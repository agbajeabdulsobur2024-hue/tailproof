"""Reproducible experiment runs.

A run is fully described by a run record: code version (git SHA),
manifest version and hashes, input files with hashes, outputs with
hashes, seed, and timestamps. Any run can be re-executed from its
record and verified:

- :func:`run_signal_a` loads the reference implementation
  (``signal_a.py``) by path, verifies its sha256 against the manifest's
  pinned code hash, runs ``evaluate()`` on the recorded input records,
  and writes a deterministic (canonical-JSON) output.
- :func:`create_run_record` writes the run record.
- :func:`verify_run` re-executes from the record and compares output
  hashes; a mismatch is a failed verification, not a warning.

The reference implementation is loaded by path (it lives in the
research workspace, owned by another track) and is never copied or
edited here — the runner verifies its hash instead of trusting it.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from tailproof.experiments.compute import (
    canonical_json,
    sha256_bytes,
    sha256_file,
)
from tailproof.experiments.manifests import Manifest

__all__ = [
    "RunRecord",
    "git_sha",
    "load_reference_implementation",
    "run_signal_a",
    "create_run_record",
    "verify_run",
]

REPO_ROOT = Path(__file__).resolve().parents[3]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git_sha(repo_root: str | Path | None = None) -> str:
    """Current git HEAD sha, or ``"unavailable"`` if not a git repo."""
    root = Path(repo_root) if repo_root else REPO_ROOT
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
            text=True, timeout=10, check=True,
        )
        return result.stdout.strip()
    except (subprocess.SubprocessError, OSError, FileNotFoundError):
        return "unavailable"


def load_reference_implementation(code_path: str | Path,
                                  expected_sha256: str):
    """Load ``signal_a.py`` by path after verifying its hash.

    Raises ValueError if the hash does not match the manifest's pinned
    code hash — the run must not proceed on unpinned code.
    """
    path = Path(code_path)
    if not path.is_file():
        raise ValueError(f"reference implementation not found: {path}")
    actual = sha256_file(path)
    if actual != expected_sha256:
        raise ValueError(
            f"reference implementation {path} sha256 {actual} does not "
            f"match manifest-pinned {expected_sha256}; refusing to run"
        )
    spec = importlib.util.spec_from_file_location("signal_a_reference", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("signal_a_reference", module)
    spec.loader.exec_module(module)
    return module


@dataclass
class RunRecord:
    """Everything needed to re-execute and verify a run."""

    run_id: str
    started_utc: str
    finished_utc: str
    code_version_git_sha: str
    code_path: str
    code_sha256: str
    manifest_version: str
    manifest_sha256: str
    manifest_effective_sha256: str
    amendments_applied: list[str] = field(default_factory=list)
    seed: int | None = None
    inputs: list[dict] = field(default_factory=list)  # [{path, sha256}]
    outputs: list[dict] = field(default_factory=list)  # [{path, sha256}]
    command: list[str] = field(default_factory=list)
    notes: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def run_signal_a(records: list[dict], manifest: Manifest,
                 code_path: str | Path,
                 output_path: str | Path) -> tuple[dict, str]:
    """Run the reference ``evaluate()`` on records; write output.

    Returns ``(metrics, output_sha256)``. The output is canonical JSON
    so the same inputs always produce the same bytes and hash.
    """
    expected = manifest.data["code"]["sha256"]
    module = load_reference_implementation(code_path, expected)
    metrics = module.evaluate(records)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = canonical_json(metrics)
    output_path.write_bytes(payload)
    return metrics, sha256_bytes(payload)


def create_run_record(run_id: str, manifest: Manifest, code_path: str | Path,
                      input_paths: list[str | Path],
                      output_paths: list[str | Path],
                      started_utc: str, finished_utc: str | None = None,
                      seed: int | None = None, command: list[str] | None = None,
                      notes: str = "") -> RunRecord:
    code_path = Path(code_path)
    return RunRecord(
        run_id=run_id,
        started_utc=started_utc,
        finished_utc=finished_utc or _utc_now_iso(),
        code_version_git_sha=git_sha(),
        code_path=str(code_path),
        code_sha256=sha256_file(code_path),
        manifest_version=manifest.version,
        manifest_sha256=manifest.file_sha256,
        manifest_effective_sha256=manifest.effective_sha256,
        amendments_applied=list(manifest.amendments_applied),
        seed=seed if seed is not None else manifest.bootstrap_seed,
        inputs=[{"path": str(p), "sha256": sha256_file(p)}
                for p in input_paths],
        outputs=[{"path": str(p), "sha256": sha256_file(p)}
                 for p in output_paths],
        command=list(command or []),
        notes=notes,
    )


def save_run_record(record: RunRecord, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(record.as_dict()))
    return path


def load_run_record(path: str | Path) -> RunRecord:
    data = json.loads(Path(path).read_text())
    return RunRecord(**data)


def verify_run(record_path: str | Path,
               records_input_path: str | Path | None = None,
               output_path: str | Path | None = None) -> dict:
    """Re-execute a run from its record and compare output hashes.

    Steps: (1) check every recorded input still hashes to its recorded
    value; (2) check every recorded output file still hashes to its
    recorded value (a stored output that was tampered with after the
    run fails verification even though re-execution would reproduce
    the correct value); (3) re-run the reference implementation on
    the recorded inputs; (4) compare the new output hash with the
    recorded output hash. Returns a report dict with ``verified: bool``
    and a list of ``problems``. A run that cannot be re-executed is
    NOT verified.
    """
    record = load_run_record(record_path)
    problems: list[str] = []

    input_paths = [Path(i["path"]) for i in record.inputs]
    if records_input_path is not None:
        input_paths = [Path(records_input_path)]
    records: list[dict] = []
    for entry, path in zip(record.inputs, input_paths):
        if not path.is_file():
            problems.append(f"input missing: {path}")
            continue
        actual = sha256_file(path)
        if actual != entry["sha256"]:
            problems.append(
                f"input hash mismatch: {path} is {actual}, "
                f"record says {entry['sha256']}"
            )
        records.extend(json.loads(path.read_text()))

    for entry in record.outputs:
        path = Path(entry["path"])
        if not path.is_file():
            problems.append(f"output missing: {path}")
            continue
        actual = sha256_file(path)
        if actual != entry["sha256"]:
            problems.append(
                f"output hash mismatch: stored output {path} is {actual}, "
                f"record says {entry['sha256']}"
            )

    manifest_data = {
        "code": {"sha256": record.code_sha256},
        "metrics": {"cluster_bootstrap_seed": record.seed},
    }
    manifest = Manifest(
        data=manifest_data, version=record.manifest_version,
        source_path=Path("<from run record>"),
        file_sha256=record.manifest_sha256,
        amendments_applied=record.amendments_applied,
    )
    out_target = Path(output_path) if output_path else Path(
        record.outputs[0]["path"] + ".reverify") if record.outputs else None
    if out_target is None:
        problems.append("run record lists no outputs to verify")
        return {"verified": False, "run_id": record.run_id,
                "problems": problems}
    if not problems:
        try:
            _, new_hash = run_signal_a(records, manifest, record.code_path,
                                       out_target)
        except Exception as exc:  # re-execution failure is a failed verify
            problems.append(f"re-execution failed: {exc}")
            new_hash = None
        if new_hash is not None and record.outputs:
            expected = record.outputs[0]["sha256"]
            if new_hash != expected:
                problems.append(
                    f"output hash mismatch: re-run produced {new_hash}, "
                    f"record says {expected}"
                )
    return {
        "verified": not problems,
        "run_id": record.run_id,
        "problems": problems,
        "output_sha256": (
            sha256_file(out_target) if out_target.is_file() else None),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI: verify a run record, or run Signal A on a records file.

    Usage:
      python -m tailproof.experiments.runner verify <run-record.json>
      python -m tailproof.experiments.runner run <manifest.json> \\
          <code signal_a.py> <records.json> <output.json> <run-record.json>
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="tailproof.experiments.runner",
        description="Reproducible Signal A runs: execute and verify.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_verify = sub.add_parser("verify", help="re-execute and verify a run record")
    p_verify.add_argument("run_record")
    p_run = sub.add_parser("run", help="run signal_a.evaluate on records")
    p_run.add_argument("manifest")
    p_run.add_argument("code")
    p_run.add_argument("records")
    p_run.add_argument("output")
    p_run.add_argument("run_record")
    args = parser.parse_args(argv)

    if args.command == "verify":
        report = verify_run(args.run_record)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["verified"] else 1

    from tailproof.experiments.manifests import load_manifest

    manifest = load_manifest(args.manifest)
    records = json.loads(Path(args.records).read_text())
    started = _utc_now_iso()
    metrics, _ = run_signal_a(records, manifest, args.code, args.output)
    record = create_run_record(
        run_id=f"run-{started.replace(':', '').replace('-', '')}",
        manifest=manifest, code_path=args.code,
        input_paths=[args.records], output_paths=[args.output],
        started_utc=started, command=sys.argv,
        notes="Signal A evaluate() via reproducible runner.",
    )
    save_run_record(record, args.run_record)
    print(json.dumps(metrics, indent=2, sort_keys=True))
    print(f"run record: {args.run_record}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
