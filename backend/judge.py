"""Judge verification path (insights-programme lane 7).

The hackathon's Execution criterion is "a judge can run it from the
README". This module is the backend half of that path:

- :func:`load_fixture_record` — the frozen seeded JOB investigation
  (``aa440eb7c9ec487884b20011717af3f9``), byte-for-byte the stored
  record served by the deployed app, committed at
  ``evidence/judge/job-fixture-aa440eb7.json`` with provenance in
  ``job-fixture-aa440eb7.provenance.json``. Loading it reads local
  files only: no engine run, no provider call, no store access.
- :func:`build_job_record` — the same record rebuilt from the repo's
  own write-once evidence (``evidence/checks/20261203T082911Z_check-9Pq7aLAb.json``
  + ``.md``), a repo-native port of the documented
  ``seed_job.build_job_record()`` (which lives outside this repo).
  The rebuild is the independent check that the frozen fixture is
  the real stored record: the deterministic core of both must match
  (see :func:`classifications_core`).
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
JOB_INVESTIGATION_ID = "aa440eb7c9ec487884b20011717af3f9"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"

# Documented JOB run (docs/VERIFICATION_A1_B.md): started
# 2026-12-03 11:06:31 UTC, completed in 6.4 s, 15 CoinGecko calls.
JOB_CREATED_AT = "2026-12-03T11:06:31Z"
JOB_DURATION_S = 6.4
JOB_COINGECKO_CALLS_THIS_RUN = 15

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_PATH = (
    _REPO_ROOT / "evidence" / "judge" / "job-fixture-aa440eb7.json"
)
_PROVENANCE_PATH = (
    _REPO_ROOT / "evidence" / "judge" / "job-fixture-aa440eb7.provenance.json"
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


def fixture_provenance() -> dict:
    """Provenance of the frozen fixture (source, fetch time, hashes).

    The committed provenance file is the record; the fixture's own
    sha256 is recomputed from the file on disk here and kept under
    ``fixture_sha256``, while the value recorded at fetch time stays
    under ``recorded_fixture_sha256`` — a tampered fixture is caught
    by the two disagreeing, not trusted on its word.
    """
    provenance = json.loads(_PROVENANCE_PATH.read_text())
    provenance = dict(provenance)
    provenance["recorded_fixture_sha256"] = provenance["fixture_sha256"]
    provenance["fixture_sha256"] = _sha256_file(_FIXTURE_PATH)
    provenance["check_json_sha256"] = _sha256_file(_CHECK_JSON_PATH)
    provenance["check_md_sha256"] = _sha256_file(_CHECK_MD_PATH)
    return provenance


def load_fixture_record() -> dict:
    """The frozen seeded JOB record. Local files only — no network."""
    return json.loads(_FIXTURE_PATH.read_text())


def build_job_record() -> dict:
    """Rebuild the documented JOB record from the repo's own evidence.

    Same inputs and assertions as the documented
    ``seed_job.build_job_record()``: the 08:29:11Z check JSON carries
    the corrected limitation text, the verdict is the engine's own,
    and the mint matches. The rebuild's deterministic core equals
    the frozen fixture's (see :func:`classifications_core`); only
    point-in-time CURRENT figures (current FDV / reserve / price at
    check time) and generated timestamps differ between the 08:29
    local check and the 11:06 stored run, and the report itself
    labels those CURRENT, never history.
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
        "investigation_id": JOB_INVESTIGATION_ID,
        "status": "completed",
        "mint": JOB_MINT,
        "pool": JOB_POOL,
        "verdict": report["verdict"],
        "verdict_reason": report["verdict_reason"],
        "report_markdown": _CHECK_MD_PATH.read_text(),
        "report": report,
        "evidence_entries": list(report["evidence_entries"]),
        "coingecko_calls_this_run": JOB_COINGECKO_CALLS_THIS_RUN,
        "duration_s": JOB_DURATION_S,
        "error": None,
        "created_at": JOB_CREATED_AT,
        "updated_at": JOB_CREATED_AT,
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
    resolver is VERIFIED, and originality — deployer and creator
    not established — is UNKNOWN. Anything outside the four known
    labels renders UNKNOWN rather than inventing a level.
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
            "detail": (
                "Deployer and creator are not established by this "
                "investigation — both are UNKNOWN — and LaunchLab "
                "lineage is UNKNOWN. No originality claim is made."
            ),
        },
    ]
    return rows
