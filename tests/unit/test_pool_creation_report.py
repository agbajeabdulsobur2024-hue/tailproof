"""Tests for the Gap 3 report wiring — pool creation signatures and
same-symbol ordering in the report — SYNTHETIC fixtures only.

Covered: the §10 originality fact is OBSERVED when a complete
search ran (earliest among N, or an earlier mint exists) with the
provider-bounded caveat in does_not_establish, UNKNOWN when the
search is incomplete or never ran, and NEVER VERIFIED original;
§6 F2 keeps the MEDIUM-cap sentence at MEDIUM and names the
unattested pools, and states the attested confidence at HIGH;
§7 names unattested and failed pools; §9 names the unattested
pools in the MEDIUM step and adds a step for an incomplete
ordering search; §1 renders an attested pump.fun migration link
while the "LaunchLab lineage" line is unchanged; the report data
stores pool_creations and originality verbatim; Markdown findings
and structured findings agree. No live calls.
"""

from __future__ import annotations

from tailproof.identity.lineage import (
    Confidence,
    MigrationLink,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.report import build_report

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
WSOL = "So11111111111111111111111111111111111111112"
BONDING = "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ"
HAUV = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
DAMM_V2 = "2BKNVmSEVoMVcUktzmjwquaysoVKyQ81ZUqZ6HRpBvDV"
MANIFEST = "BXTVU4WmxS79EJCwdfp7L9egrkaqAVMrgGigPBnQNdQt"
COPYCAT_A = "CLuL5fpfQds1RrREz5ZVDoM1frETjj5pfeVc55xupump"


def _pool_record(address, *, signature=None, slot=None, migration=None):
    return PoolRecord(
        address=address, launchpad="unknown",
        creation_ts="2026-10-27T19:13:28Z",
        creation_slot=slot, creation_signature=signature,
        migration=migration,
    )


def _resolution(*, pool_records):
    record = TokenRecord(mint=JOB_MINT, pools=list(pool_records))
    assess_confidence(record)
    pools = [
        DiscoveredPool(
            address=p.address, name="JOB / SOL", dex="pumpswap",
            base_token_address=JOB_MINT, quote_token_address=WSOL,
            pool_created_at="2026-10-27T19:13:28Z",
            queried_mint=JOB_MINT,
        )
        for p in pool_records
    ]
    return TokenResolution(
        mint=JOB_MINT, name="DogWifJob", symbol="JOB", decimals=6,
        record=record, pools=pools, pools_complete=True,
    )


def _pool_creations(*, status="partial", entries):
    return {
        "mint": JOB_MINT,
        "status": status,
        "pools": entries,
        "attested_count": sum(
            1 for e in entries.values() if e["status"] == "complete"
        ),
        "pool_count": len(entries),
        "pages_walked": 0,
        "pages_walked_this_run": 0,
        "observed_at_utc": "2026-12-09T06:00:00Z",
        "retrieved_from": "live_walk",
        "error": None,
    }


def _entry(pool, *, status="complete", signature="sig", error=None):
    return {
        "pool": pool,
        "dex": "pumpswap",
        "status": status,
        "creation_signature": signature if status == "complete" else None,
        "creation_slot": 1 if status == "complete" else None,
        "creation_block_time": "2026-10-27T19:13:28Z",
        "creation_block_time_unix": 1793128408,
        "verification_method": "instruction_create_pool",
        "evidence": "evidence",
        "error": error,
        "pages_walked": 1,
        "pages_walked_this_run": 1,
        "signatures_walked": 10,
        "walk_complete": status == "complete",
        "migration": None,
        "observed_at_utc": "2026-12-09T06:00:00Z",
        "retrieved_from": "live_walk",
    }


def _originality(*, status="complete", complete=True, is_earliest=True,
                 earlier_mint=None, earlier_created=None, error=None,
                 candidate_count=65):
    return {
        "status": status,
        "mint": JOB_MINT,
        "name": "DogWifJob",
        "symbol": "JOB",
        "query": "JOB",
        "network": "solana",
        "pages_fetched": 28,
        "complete": complete,
        "candidate_mints": [
            {
                "mint": JOB_MINT,
                "name": "DogWifJob",
                "symbol": "JOB",
                "earliest_pool_created_at": "2026-10-27T19:13:28Z",
                "earliest_pool": HAUV,
            },
        ],
        "candidate_count": candidate_count,
        "queried_mint_found": True,
        "is_earliest": is_earliest,
        "earlier_mint": earlier_mint,
        "earlier_mint_created_at": earlier_created,
        "earliest_mint": JOB_MINT if is_earliest is not False else (
            earlier_mint
        ),
        "earliest_mint_created_at": "2026-10-27T19:13:28Z",
        "error": error,
        "observed_at_utc": "2026-12-09T06:00:00Z",
        "retrieved_from": "live_search",
    }


def _report(*, resolution=None, pool_creations=None, originality=None):
    return build_report(
        resolution=resolution or _resolution(
            pool_records=[_pool_record(DAMM_V2), _pool_record(MANIFEST)],
        ),
        market_summaries=[], observations=[],
        evidence_entries=[], errors=[],
        pool_creations=pool_creations,
        originality=originality,
    )


def _fact(report, fact_id):
    return next(
        f for f in report.data["risk_facts"] if f["id"] == fact_id
    )


def _section(report, heading):
    start = report.markdown.index(heading)
    end = report.markdown.find("\n## ", start + 1)
    if end == -1:
        end = len(report.markdown)
    return report.markdown[start:end]


def _findings_text(report):
    return _section(report, "## 6. Findings")


# -- §10 originality fact -------------------------------------------------

def test_originality_fact_observed_earliest_with_caveat():
    report = _report(originality=_originality())
    fact = _fact(report, "originality")
    assert fact["classification"] == "OBSERVED"
    assert fact["value"] == (
        "Earliest pool created among 65 same-name/same-symbol "
        "mints found"
    )
    assert "provider-bounded" in fact["does_not_establish"]
    assert "absolute" in fact["does_not_establish"]
    assert "Earliest pool created among 65" in _section(
        report, "## 10. Risk-relevant facts")


def test_originality_fact_observed_earlier_mint_exists():
    report = _report(originality=_originality(
        is_earliest=False, earlier_mint=COPYCAT_A,
        earlier_created="2026-10-01T00:00:00Z",
    ))
    fact = _fact(report, "originality")
    assert fact["classification"] == "OBSERVED"
    assert COPYCAT_A in fact["value"]
    assert "2026-10-01T00:00:00Z" in fact["value"]
    assert "does not establish this mint is a copycat" in (
        fact["does_not_establish"]
    )


def test_originality_fact_unknown_when_search_incomplete():
    report = _report(originality=_originality(
        status="incomplete", complete=False, is_earliest=None,
        error="the search hit the 30-page cap with a full last page; "
              "the candidate set is incomplete and no earlier-mint "
              "claim can be made from it",
    ))
    fact = _fact(report, "originality")
    assert fact["classification"] == "UNKNOWN"
    assert fact["value"] == "UNKNOWN"
    assert "page cap" in fact["evidence"]


def test_originality_fact_unknown_when_no_search_ran():
    report = _report(originality=None)
    fact = _fact(report, "originality")
    assert fact["classification"] == "UNKNOWN"
    # The default fixture resolution is MEDIUM (pools without
    # creation signatures), so the evidence cites the §6 identity
    # finding with the MEDIUM-cap reason — the wording the
    # pre-existing deployer/creator fact test also asserts.
    assert "the pools have no creation signature of their own" in (
        fact["evidence"]
    )


def test_originality_fact_never_verified():
    for kwargs in (
        {},
        {"is_earliest": False, "earlier_mint": COPYCAT_A,
         "earlier_created": "2026-10-01T00:00:00Z"},
    ):
        report = _report(originality=_originality(**kwargs))
        assert _fact(report, "originality")["classification"] != "VERIFIED"


# -- §6 F2 ------------------------------------------------------------------

def test_section_6_medium_keeps_cap_sentence_and_names_unattested():
    pool_creations = _pool_creations(entries={
        DAMM_V2: _entry(DAMM_V2),
        MANIFEST: _entry(MANIFEST, status="unattested", signature=None,
                         error="Manifest market accounts are not "
                               "program-derived addresses"),
    })
    report = _report(pool_creations=pool_creations)
    text = _findings_text(report)
    assert "capped at MEDIUM" in text
    assert MANIFEST in text
    assert "Unattested pool(s)" in text


def test_section_6_high_states_attested_confidence_and_ordering():
    resolution = _resolution(pool_records=[
        _pool_record(DAMM_V2, signature="sigA", slot=1),
        _pool_record(HAUV, signature="sigB", slot=2),
    ])
    assert resolution.confidence is Confidence.HIGH
    report = _report(resolution=resolution, originality=_originality())
    text = _findings_text(report)
    assert "confidence HIGH" in text
    assert "every base-side pool carries a creation signature" in text
    assert "No earlier same-name/same-symbol mint was found" in text
    assert "capped at MEDIUM" not in text


def test_section_6_high_without_ordering_says_so():
    resolution = _resolution(pool_records=[
        _pool_record(DAMM_V2, signature="sigA", slot=1),
    ])
    report = _report(resolution=resolution, originality=None)
    text = _findings_text(report)
    assert "confidence HIGH" in text
    assert "no same-symbol ordering was established" in text


def test_markdown_and_structured_findings_agree_on_f2():
    pool_creations = _pool_creations(entries={
        DAMM_V2: _entry(DAMM_V2),
        MANIFEST: _entry(MANIFEST, status="unattested", signature=None,
                         error="Manifest market accounts are not "
                               "program-derived addresses"),
    })
    report = _report(pool_creations=pool_creations)
    structured = [
        f for f in report.data["findings"]
        if f["subject"] == (
            "whether this mint is the original token or a copycat"
        )
    ]
    assert len(structured) == 1
    assert structured[0]["label"] == "UNKNOWN"
    assert "capped at MEDIUM" in structured[0]["text"]
    assert MANIFEST in structured[0]["text"]
    # The Markdown line carries the same text.
    assert structured[0]["text"] in _findings_text(report)


# -- §1 migration link -------------------------------------------------------

def test_section_1_renders_attested_migration_link():
    link = MigrationLink(
        source_pool=BONDING, destination_pool=HAUV, slot=462200000,
        signature="migSig", evidence_ref="creation transaction migSig",
    )
    resolution = _resolution(pool_records=[
        _pool_record(BONDING, signature="sigC", slot=462184814,
                     migration=link),
        _pool_record(HAUV, signature="sigB", slot=462200000),
    ])
    report = _report(resolution=resolution)
    section_1 = _section(report, "## 1. Token identity")
    assert "Pump.fun migration link attested" in section_1
    assert BONDING in section_1
    assert HAUV in section_1
    assert "462200000" in section_1
    # The LaunchLab label is unchanged (founder decision).
    assert "LaunchLab lineage is UNKNOWN" in section_1


def test_section_1_no_migration_line_without_attested_link():
    report = _report()
    section_1 = _section(report, "## 1. Token identity")
    assert "migration link attested" not in section_1


# -- §7 / §9 -------------------------------------------------------------------

def test_section_7_names_unattested_and_failed_pools():
    pool_creations = _pool_creations(status="partial", entries={
        DAMM_V2: _entry(DAMM_V2, status="failed", signature=None,
                        error="creation-signature walk failed: RPC down"),
        MANIFEST: _entry(MANIFEST, status="unattested", signature=None,
                         error="Manifest market accounts are not "
                               "program-derived addresses"),
    })
    report = _report(pool_creations=pool_creations)
    section_7 = _section(report, "## 7. Unknowns and limitations")
    assert "capped at MEDIUM" in section_7
    assert MANIFEST in section_7
    assert "Pool creation lookup FAILED for" in section_7
    assert DAMM_V2 in section_7


def test_section_9_medium_step_names_unattested_pools():
    pool_creations = _pool_creations(entries={
        DAMM_V2: _entry(DAMM_V2),
        MANIFEST: _entry(MANIFEST, status="unattested", signature=None,
                         error="Manifest market accounts are not "
                               "program-derived addresses"),
    })
    report = _report(pool_creations=pool_creations)
    section_9 = _section(report, "## 9. Suggested next investigations")
    assert "Obtain a creation signature" in section_9
    assert MANIFEST in section_9


def test_section_9_incomplete_ordering_search_is_a_named_step():
    report = _report(originality=_originality(
        status="incomplete", complete=False, is_earliest=None,
        error="the search hit the 30-page cap with a full last page",
    ))
    section_9 = _section(report, "## 9. Suggested next investigations")
    assert "Complete the same-symbol first-creation search" in section_9
    assert "page cap" in section_9


def test_section_9_no_ordering_step_when_search_complete():
    report = _report(originality=_originality())
    section_9 = _section(report, "## 9. Suggested next investigations")
    assert "same-symbol first-creation search" not in section_9


# -- report data -------------------------------------------------------------

def test_report_data_stores_pool_creations_and_originality_verbatim():
    pool_creations = _pool_creations(entries={
        DAMM_V2: _entry(DAMM_V2),
    })
    originality = _originality()
    report = _report(pool_creations=pool_creations,
                     originality=originality)
    assert report.data["pool_creations"] is pool_creations
    assert report.data["originality"] is originality


def test_report_data_defaults_to_none_without_lookups():
    report = _report()
    assert report.data["pool_creations"] is None
    assert report.data["originality"] is None
