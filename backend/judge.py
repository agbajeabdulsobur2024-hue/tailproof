"""Judge verification path (insights-programme lane 7).

The hackathon's Execution criterion is "a judge can run it from the
README". This module is the backend half of that path:

- :func:`load_fixture_record` — the frozen demo JOB investigation
  (``7d9b7560e66d43beaeb0bc0062ca3cdb``), byte-for-byte the stored
  record served by the deployed app, committed at
  ``evidence/judge/job-fixture-7d9b7560.json`` with provenance in
  ``job-fixture-7d9b7560.provenance.json``. Loading it reads local
  files only: no engine run, no provider call, no store access.
  The fixture files are packaged into the deployed image at
  ``backend/judge_fixture/`` (see ``backend/Dockerfile``): the
  Railway volume mounts at ``/app/evidence`` and would shadow any
  copy shipped under ``evidence/``, which is why
  ``GET /api/judge/fixture`` returned HTTP 500 on builds
  ``9e7fed6`` and ``ac86f39e`` — the files were never in the image.
- :func:`build_retired_job_record` — the retired 3 Dec record
  rebuilt from the repo's own write-once evidence
  (``evidence/checks/20261203T082911Z_check-9Pq7aLAb.json`` +
  ``.md``), a repo-native port of the documented
  ``seed_job.build_job_record()`` (which lives outside this repo).
  The rebuild is the independent check that the retired frozen
  fixture is the real stored record: the deterministic core of both
  must match (see :func:`classifications_core`). The retired
  fixture is preserved at
  ``evidence/judge/job-fixture-aa440eb7-2026-12-03.json``.
- :func:`classifications_table` — the Section A findings as plain
  data (level / subject / figure), projected from a record with the
  same rules the frontend's ``ReportView`` uses to synthesise its
  findings list. This is presentation of the record, not a new
  methodology: no level is invented, and anything outside the four
  known labels renders UNKNOWN.

No score, no safe/scam verdict, ever. Nothing here changes the
evaluator semantics, Signal A, the frozen manifest, D-19
eligibility, or Route C.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_INVESTIGATION_ID = "7d9b7560e66d43beaeb0bc0062ca3cdb"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"

# Regenerated demo record (R3, D2; 10 Dec 2026): genuine fresh
# investigation via POST /api/assistant, started 2026-12-10
# 18:27:12 UTC, completed in 47.5 s, 68 CoinGecko calls,
# generated 2026-12-10T18:28:00Z.
JOB_CREATED_AT = "2026-12-10T18:27:12Z"
JOB_DURATION_S = 47.5
JOB_COINGECKO_CALLS_THIS_RUN = 68

# Retired demo record (3 Dec 2026, seeded): retained for audit
# history and as the L8/R1 cold-read baseline. The demo pointer
# moved to JOB_INVESTIGATION_ID above (R3 pointer swap, 10 Dec
# 2026); nothing here deletes or overwrites the retired record.
RETIRED_JOB_INVESTIGATION_ID = "aa440eb7c9ec487884b20011717af3f9"
RETIRED_JOB_CREATED_AT = "2026-12-03T11:06:31Z"
RETIRED_JOB_DURATION_S = 6.4
RETIRED_JOB_COINGECKO_CALLS_THIS_RUN = 15

_REPO_ROOT = Path(__file__).resolve().parents[1]
# Fixture resolution. In a repo checkout the canonical files live
# under evidence/judge/. In the deployed image they are packaged at
# backend/judge_fixture/ (backend/Dockerfile) — the Railway volume
# mounts at /app/evidence and shadows anything shipped under
# evidence/, so the packaged location is the live one and the repo
# path is the local-dev fallback. The retired fixture is only ever
# read from the repo path (tests); it is not packaged.
_PACKAGED_JUDGE_DIR = _REPO_ROOT / "backend" / "judge_fixture"
_FIXTURE_PATH = (
    _REPO_ROOT / "evidence" / "judge" / "job-fixture-7d9b7560.json"
)
_PROVENANCE_PATH = (
    _REPO_ROOT
    / "evidence"
    / "judge"
    / "job-fixture-7d9b7560.provenance.json"
)
_RETIRED_FIXTURE_PATH = (
    _REPO_ROOT
    / "evidence"
    / "judge"
    / "job-fixture-aa440eb7-2026-12-03.json"
)
_RETIRED_PROVENANCE_PATH = (
    _REPO_ROOT
    / "evidence"
    / "judge"
    / "job-fixture-aa440eb7-2026-12-03.provenance.json"
)
_CHECK_JSON_PATH = (
    _REPO_ROOT
    / "evidence"
    / "checks"
    / "20261203T082911Z_check-9Pq7aLAb.json"
)
_CHECK_MD_PATH = (
    _REPO_ROOT / "evidence" / "checks" / "20261203T082911Z_check-9Pq7aLAb.md"
)

_EXPECTED_VERDICT = "Checks run as described below; no risk conclusion is drawn."


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve_fixture_paths() -> tuple[Path, Path]:
    """Return the (fixture, provenance) paths to read.

    Packaged location first when present (the deployed image),
    repo location otherwise (local dev and tests).
    """
    packaged_fixture = _PACKAGED_JUDGE_DIR / _FIXTURE_PATH.name
    packaged_provenance = _PACKAGED_JUDGE_DIR / _PROVENANCE_PATH.name
    if packaged_fixture.is_file() and packaged_provenance.is_file():
        return packaged_fixture, packaged_provenance
    return _FIXTURE_PATH, _PROVENANCE_PATH


def fixture_provenance() -> dict:
    """Provenance of the frozen demo fixture (source, fetch time, hashes).

    The committed provenance file is the record; the fixture's own
    sha256 is recomputed from the file on disk here and kept under
    ``fixture_sha256``, while the value recorded at fetch time stays
    under ``recorded_fixture_sha256`` — a tampered fixture is caught
    by the two disagreeing, not trusted on its word.
    """
    _fixture_path, provenance_path = _resolve_fixture_paths()
    provenance = json.loads(provenance_path.read_text())
    provenance = dict(provenance)
    provenance["recorded_fixture_sha256"] = provenance["fixture_sha256"]
    provenance["fixture_sha256"] = _sha256_file(_fixture_path)
    return provenance


def load_fixture_record() -> dict:
    """The frozen demo JOB record. Local files only — no network."""
    fixture_path, _provenance_path = _resolve_fixture_paths()
    return json.loads(fixture_path.read_text())


def retired_fixture_provenance() -> dict:
    """Provenance of the retired 3 Dec fixture (same tamper check as
    :func:`fixture_provenance`, plus the write-once check-file hashes
    the retired record's rebuild is verified against). Test-only:
    the retired fixture is not packaged into the image and is never
    served by ``GET /api/judge/fixture``.
    """
    provenance = json.loads(_RETIRED_PROVENANCE_PATH.read_text())
    provenance = dict(provenance)
    provenance["recorded_fixture_sha256"] = provenance["fixture_sha256"]
    provenance["fixture_sha256"] = _sha256_file(_RETIRED_FIXTURE_PATH)
    provenance["check_json_sha256"] = _sha256_file(_CHECK_JSON_PATH)
    provenance["check_md_sha256"] = _sha256_file(_CHECK_MD_PATH)
    return provenance


def load_retired_fixture_record() -> dict:
    """The retired 3 Dec JOB record, preserved under its dated name.
    Local files only — no network. Test-only."""
    return json.loads(_RETIRED_FIXTURE_PATH.read_text())


def build_retired_job_record() -> dict:
    """Rebuild the RETIRED 3 Dec JOB record from the repo's own evidence.

    Same inputs and assertions as the documented
    ``seed_job.build_job_record()``: the 08:29:11Z check JSON carries
    the corrected limitation text, the verdict is the engine's own,
    and the mint matches. The rebuild's deterministic core equals
    the retired frozen fixture's (see :func:`classifications_core`);
    only point-in-time CURRENT figures (current FDV / reserve / price at
    check time) and generated timestamps differ between the 08:29
    local check and the 11:06 stored run, and the report itself
    labels those CURRENT, never history.

    The current demo fixture (``7d9b7560…``) has no repo-native
    rebuild: it is a live-engine record whose evidence payloads live
    on the production volume, not in this repo. Its integrity check
    is the fetch-time provenance (source URL, fetch time, sha256),
    not a rebuild — see :func:`fixture_provenance` and the
    provenance sidecar.
    """
    report = json.loads(_CHECK_JSON_PATH.read_text())
    assert report["mint"] == JOB_MINT, "check JSON mint mismatch"
    assert report["verdict"] == _EXPECTED_VERDICT, (
        "check JSON verdict mismatch"
    )
    assert "584 rows examined" in report["liquidity_observations"][0][
        "limitation"
    ], "check JSON does not carry the corrected limitation"
    return {
        "investigation_id": RETIRED_JOB_INVESTIGATION_ID,
        "status": "completed",
        "mint": JOB_MINT,
        "pool": JOB_POOL,
        "verdict": report["verdict"],
        "verdict_reason": report["verdict_reason"],
        "report_markdown": _CHECK_MD_PATH.read_text(),
        "report": report,
        "evidence_entries": list(report["evidence_entries"]),
        "coingecko_calls_this_run": RETIRED_JOB_COINGECKO_CALLS_THIS_RUN,
        "duration_s": RETIRED_JOB_DURATION_S,
        "error": None,
        "created_at": RETIRED_JOB_CREATED_AT,
        "updated_at": RETIRED_JOB_CREATED_AT,
    }


def classifications_core(record: dict) -> dict:
    """The classifications-relevant core of a JOB record.

    The fields the judge's classifications table is built from:
    boundary liquidity + its classification + rules version, first-24h
    trading (count + volume), pool set (count, base-side, measurable),
    identity confidence, the verdict, and the evidence-entry hashes.
    Point-in-time CURRENT figures are deliberately excluded: they are
    pool state at check time, never part of a classification.
    """
    report = record["report"]
    obs = report["liquidity_observations"][0]
    market = report["market"][0]
    pools = report["identity"]["pools"]
    return {
        "investigation_id": record["investigation_id"],
        "mint": record["mint"],
        "verdict": record["verdict"],
        "boundary_liquidity_usd": obs["boundary_liquidity_usd"],
        "boundary_classification": obs["classification"],
        "classification_version": obs["classification_version"],
        "trade_count": market["trade_count"],
        "volume_usd": market["volume_usd"],
        "volume_complete": market["volume_complete"],
        "pool_count": len(pools),
        "base_side_pools": sum(1 for p in pools if p["is_base_side"]),
        "measurable_pools": sum(
            1 for p in pools if p["measurable_candidate"]
        ),
        "identity_confidence": report["identity"]["confidence"],
        "evidence_sha256": [e["sha256"] for e in record["evidence_entries"]],
    }


def classifications_table(record: dict) -> list[dict]:
    """Section A findings as plain data, in render order.

    The same five rows the frontend's ``ReportView`` synthesises
    from the record, in the same order: boundary liquidity, trading
    activity, pool set, token identity, original/copycat. Levels are
    the record's own: an EXACT boundary observation is VERIFIED, a
    page-capped market window is OBSERVED, identity resolved by the
    resolver is VERIFIED, and originality is UNKNOWN. The
    originality detail follows the record: when the creator is
    identified (``report.creator`` complete) it says so, with the
    wallet and creation transaction — originality itself stays
    UNKNOWN either way, because an identified creator is not mint
    chronology. Anything outside the four known labels renders
    UNKNOWN rather than inventing a level.
    """
    report = record["report"]
    identity = report["identity"]
    pools = identity["pools"]
    measurable = [p for p in pools if p["measurable_candidate"]]
    obs = report["liquidity_observations"][0]
    market = report["market"][0]

    def _level(value: str) -> str:
        return (
            value
            if value in ("VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN")
            else "UNKNOWN"
        )

    boundary_usd = float(obs["boundary_liquidity_usd"])
    creator = (
        report["creator"]
        if "creator" in report and isinstance(report["creator"], dict)
        else {}
    )
    creator_complete = (
        "status" in creator
        and creator["status"] == "complete"
        and "creator" in creator
        and creator["creator"]
    )
    if creator_complete:
        # Mirrors ReportView's originality finding (creator-complete
        # branch): the creator is identified, originality stays
        # UNKNOWN. Short forms match web/lib/format shortAddress(8, 8).
        creator_sig = (
            creator["creation_signature"]
            if "creation_signature" in creator
            and creator["creation_signature"]
            else ""
        )
        creator_slot = (
            creator["creation_slot"]
            if "creation_slot" in creator and creator["creation_slot"]
            else "UNKNOWN"
        )
        creator_block_time = (
            creator["creation_block_time"]
            if "creation_block_time" in creator
            and creator["creation_block_time"]
            else "UNKNOWN"
        )
        originality_detail = (
            "The token's creator is identified: "
            f"{_short_address(creator['creator'])} "
            "(creation transaction "
            f"{_short_address(creator_sig)}, "
            f"slot {creator_slot}, "
            "block time "
            f"{creator_block_time}); "
            "see \u00a710. LaunchLab lineage is UNKNOWN. "
            "No originality claim is made."
        )
    else:
        originality_detail = (
            "Deployer and creator are not established by this "
            "investigation \u2014 both are UNKNOWN \u2014 and LaunchLab "
            "lineage is UNKNOWN. No originality claim is made."
        )
    rows: list[dict] = [
        {
            "level": _level(
                "VERIFIED" if obs["classification"] == "EXACT" else "UNKNOWN"
            ),
            "subject": "Boundary liquidity",
            "figure": f"${boundary_usd:,.2f}",
            "detail": (
                f"classified {obs['classification']} under rules "
                f"{obs['classification_version']}"
            ),
        },
        {
            "level": _level("OBSERVED"),
            "subject": "Trading activity — first 24 hours, measured pool",
            "figure": (
                f"{market['trade_count']} trades / "
                f"${float(market['volume_usd']):,.2f}"
            ),
            "detail": (
                "PARTIAL — page-capped, a lower bound, not the window total"
                if not market["volume_complete"]
                else "provider reports the window as complete"
            ),
        },
        {
            "level": _level("OBSERVED"),
            "subject": "Pool set",
            "figure": f"{len(pools)} pools discovered, {len(measurable)} measured",
            "detail": (
                "the search covers the sources Tailproof can reach; "
                "an incomplete search is not proof no other pools exist"
            ),
        },
        {
            "level": _level(
                "VERIFIED" if identity["confidence"] != "UNRESOLVED" else "UNKNOWN"
            ),
            "subject": "Token identity (mint)",
            "figure": f"confidence {identity['confidence']}",
            "detail": (
                "name/symbol matching is not identity proof; "
                "confidence is at most MEDIUM"
                if identity["confidence"] == "MEDIUM"
                else f"confidence is {identity['confidence']}"
            ),
        },
        {
            "level": _level("UNKNOWN"),
            "subject": "Whether this mint is the original token or a copycat",
            "figure": "UNKNOWN",
            "detail": originality_detail,
        },
    ]
    return rows


def _short_address(value: str) -> str:
    """First 8 + ellipsis + last 8, mirroring web shortAddress(8, 8)."""
    if not value:
        return "UNKNOWN"
    if len(value) <= 8 + 8 + 3:
        return value
    return f"{value[:8]}\u2026{value[-8:]}"
