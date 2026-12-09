"""Build (and verify) the judge fixture's frontend copy.

The frozen seeded JOB record lives canonically at
``evidence/judge/job-fixture-aa440eb7.json`` — byte-for-byte the
stored record served by the deployed app (see its
``.provenance.json`` sidecar). The frontend renders fixture mode
from a bundled copy, ``web/lib/job-fixture.json``, so
``/judge?demo=1`` makes zero runtime fetches: the page works with
the backend stopped and the providers unreachable.

This script is the single writer of that copy:

- ``python scripts/build_job_fixture.py`` — copy the canonical
  fixture to ``web/lib/job-fixture.json`` (byte-identical), then
  verify the copy's classifications core against a fresh rebuild
  from the repo's own write-once evidence
  (``backend.judge.build_job_record``).
- ``python scripts/build_job_fixture.py --check`` — verify only,
  no write. Fails if the copies differ or if the frozen fixture's
  deterministic core no longer matches the evidence rebuild.

No network, no provider calls, no store access. $0.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO_ROOT))
sys.path.insert(0, str(_REPO_ROOT / "src"))

from backend.judge import (  # noqa: E402
    JOB_INVESTIGATION_ID,
    build_job_record,
    classifications_core,
    fixture_provenance,
    load_fixture_record,
)

_CANONICAL = (
    _REPO_ROOT / "evidence" / "judge" / "job-fixture-aa440eb7.json"
)
_FRONTEND_COPY = _REPO_ROOT / "web" / "lib" / "job-fixture.json"


def verify() -> list[str]:
    """Verify the fixture chain. Returns a list of failures (empty = ok)."""
    failures: list[str] = []
    provenance = fixture_provenance()
    if provenance["fixture_sha256"] != provenance["recorded_fixture_sha256"]:
        failures.append(
            "fixture sha256 mismatch: file on disk "
            f"{provenance['fixture_sha256']} != recorded at fetch time "
            f"{provenance['recorded_fixture_sha256']}"
        )
    record = load_fixture_record()
    if record["investigation_id"] != JOB_INVESTIGATION_ID:
        failures.append(
            "fixture investigation_id is not the seeded JOB record: "
            f"{record['investigation_id']}"
        )
    if record["status"] != "completed":
        failures.append(f"fixture status is {record['status']!r}, not completed")
    rebuilt = build_job_record()
    core_fixture = classifications_core(record)
    core_rebuilt = classifications_core(rebuilt)
    if core_fixture != core_rebuilt:
        for key in core_fixture:
            if core_fixture[key] != core_rebuilt.get(key):
                failures.append(
                    f"classifications core differs on {key}: "
                    f"fixture {core_fixture[key]!r} vs "
                    f"evidence rebuild {core_rebuilt.get(key)!r}"
                )
    if _FRONTEND_COPY.is_file():
        frontend_bytes = _FRONTEND_COPY.read_bytes()
        if frontend_bytes != _CANONICAL.read_bytes():
            failures.append(
                "web/lib/job-fixture.json differs from the canonical "
                "evidence/judge/job-fixture-aa440eb7.json — "
                "re-run scripts/build_job_fixture.py"
            )
    else:
        failures.append("web/lib/job-fixture.json is missing")
    return failures


def build() -> None:
    """Copy the canonical fixture to the frontend and verify."""
    _FRONTEND_COPY.write_bytes(_CANONICAL.read_bytes())
    failures = verify()
    if failures:
        raise SystemExit("fixture build failed:\n- " + "\n- ".join(failures))
    record = load_fixture_record()
    core = classifications_core(record)
    print(f"fixture: {record['investigation_id']} (completed)")
    print(
        "boundary liquidity: "
        f"${float(core['boundary_liquidity_usd']):,.2f} "
        f"{core['boundary_classification']} "
        f"(rules {core['classification_version']})"
    )
    print(
        f"trading: {core['trade_count']} trades / "
        f"${float(core['volume_usd']):,.2f} "
        f"({'complete' if core['volume_complete'] else 'PARTIAL'})"
    )
    print(
        f"pools: {core['pool_count']} discovered, "
        f"{core['measurable_pools']} measured; "
        f"identity {core['identity_confidence']}"
    )
    print(f"frontend copy: {_FRONTEND_COPY.relative_to(_REPO_ROOT)}")
    print("verify: ok — frontend copy byte-identical to canonical fixture,")
    print("  classifications core matches the evidence rebuild.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify only; do not write the frontend copy.",
    )
    args = parser.parse_args()
    if args.check:
        failures = verify()
        if failures:
            raise SystemExit("fixture check failed:\n- " + "\n- ".join(failures))
        print("fixture check: ok")
        return
    build()


if __name__ == "__main__":
    main()
