"""Build (and verify) the judge fixture's frontend copy.

The frozen demo JOB record lives canonically at
``evidence/judge/job-fixture-7d9b7560.json`` — byte-for-byte the
stored record served by the deployed app (see its
``.provenance.json`` sidecar). The frontend renders fixture mode
from a bundled copy, ``web/lib/job-fixture.json``, so
``/judge?demo=1`` makes zero runtime fetches: the page works with
the backend stopped and the providers unreachable. The retired
3 Dec record is preserved at
``evidence/judge/job-fixture-aa440eb7-2026-12-03.json`` (R3 pointer
swap, 10 Dec 2026).

This script is the single writer of that copy:

- ``python scripts/build_job_fixture.py`` — copy the canonical
  fixture to ``web/lib/job-fixture.json`` (byte-identical), then
  verify the copy: the current fixture's classifications core
  against its documented figures, and the retired fixture's core
  against a fresh rebuild from the repo's own write-once evidence
  (``backend.judge.build_retired_job_record``).
- ``python scripts/build_job_fixture.py --check`` — verify only,
  no write. Fails if the copies differ, if the current fixture's
  figures no longer match the documented record, or if the retired
  fixture's deterministic core no longer matches the evidence
  rebuild.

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
    RETIRED_JOB_INVESTIGATION_ID,
    build_retired_job_record,
    classifications_core,
    fixture_provenance,
    load_fixture_record,
    load_retired_fixture_record,
    retired_fixture_provenance,
)

_CANONICAL = (
    _REPO_ROOT / "evidence" / "judge" / "job-fixture-7d9b7560.json"
)
_RETIRED_CANONICAL = (
    _REPO_ROOT
    / "evidence"
    / "judge"
    / "job-fixture-aa440eb7-2026-12-03.json"
)
_FRONTEND_COPY = _REPO_ROOT / "web" / "lib" / "job-fixture.json"

# Documented figures of the current demo record (R3 gate,
# 10 Dec 2026): the fixture must carry exactly these. The current
# record has no repo-native rebuild — its evidence payloads live on
# the production volume — so its integrity check is the fetch-time
# provenance plus these figures, not a rebuild.
EXPECTED_CORE = {
    "investigation_id": JOB_INVESTIGATION_ID,
    "boundary_liquidity_usd": "131859.8152311924669298374029",
    "boundary_classification": "EXACT",
    "classification_version": "2026-12-03.3",
    "trade_count": 16910,
    "volume_usd": "903181.4792070998999720388575",
    "volume_complete": True,
    "pool_count": 27,
    "base_side_pools": 9,
    "measurable_pools": 1,
    "identity_confidence": "MEDIUM",
}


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
            "fixture investigation_id is not the demo JOB record: "
            f"{record['investigation_id']}"
        )
    if record["status"] != "completed":
        failures.append(f"fixture status is {record['status']!r}, not completed")
    core = classifications_core(record)
    for key, expected in EXPECTED_CORE.items():
        if core[key] != expected:
            failures.append(
                f"classifications core differs on {key}: "
                f"fixture {core[key]!r} vs documented {expected!r}"
            )
    # Retired fixture: preserved under its dated name, still
    # verified against the evidence rebuild.
    retired_provenance = retired_fixture_provenance()
    if (
        retired_provenance["fixture_sha256"]
        != retired_provenance["recorded_fixture_sha256"]
    ):
        failures.append(
            "retired fixture sha256 mismatch: file on disk "
            f"{retired_provenance['fixture_sha256']} != recorded at fetch time "
            f"{retired_provenance['recorded_fixture_sha256']}"
        )
    retired = load_retired_fixture_record()
    if retired["investigation_id"] != RETIRED_JOB_INVESTIGATION_ID:
        failures.append(
            "retired fixture investigation_id is not the 3 Dec record: "
            f"{retired['investigation_id']}"
        )
    rebuilt = build_retired_job_record()
    core_retired = classifications_core(retired)
    core_rebuilt = classifications_core(rebuilt)
    if core_retired != core_rebuilt:
        for key in core_retired:
            if core_retired[key] != core_rebuilt.get(key):
                failures.append(
                    f"retired classifications core differs on {key}: "
                    f"fixture {core_retired[key]!r} vs "
                    f"evidence rebuild {core_rebuilt.get(key)!r}"
                )
    if _FRONTEND_COPY.is_file():
        frontend_bytes = _FRONTEND_COPY.read_bytes()
        if frontend_bytes != _CANONICAL.read_bytes():
            failures.append(
                "web/lib/job-fixture.json differs from the canonical "
                "evidence/judge/job-fixture-7d9b7560.json — "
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
    print("  classifications core matches the documented figures, and")
    print("  the retired fixture matches the evidence rebuild.")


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
