"""Tests for the F3 LaunchLab follow-through — SYNTHETIC fixtures only.

Covered: the lineage note follows the token's own launch evidence
(a base-side pump.fun bonding-curve pool makes LaunchLab "not
applicable"; anything else keeps the honest UNKNOWN) on both the
live and degraded resolve paths; attested migration links travel in
the report JSON as structured data; §1 and §7 render the note
verbatim; the §9 migration step fires only when no attested link
exists and names the actual lineage question; no live calls.
"""

from __future__ import annotations

from tailproof.identity.lineage import (
    Confidence,
    MigrationLink,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import (
    LAUNCHLAB_LINEAGE_UNKNOWN,
    LAUNCHLAB_NOT_APPLICABLE_PUMPFUN,
    DiscoveredPool,
    TokenResolution,
    launchpad_note_for_pools,
    resolve_token,
)
from tailproof.identity.solana_resolve import build_degraded_resolution
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
)
from tailproof.providers.solana_rpc.pools import (
    SolanaPool,
    SolanaPoolDiscovery,
)
from tailproof.report import build_report

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
BONDING = "GxTmE6dZZt79NF1G67ra7dNVbHi8QhaxCftWa3kvccYJ"
HAUV = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
RAYDIUM_POOL = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
MIG_SIG = "4M31S4Bbe2z3WavmY1RTiYyPXRmAxN4UJZYH4UYj5MHeSELWVtHLkfRzTCeNaqxBY6kgEGTmLnrALGgfrSwFGMLw"


class _StubResolveClient:
    """Minimal stub for resolve_token: token + pools, no transport."""

    def __init__(self, *, pools=None):
        self._pools = pools or []

    def get_token(self, network, mint):
        return {"name": "DogWifJob", "symbol": "JOB", "decimals": 6}

    def get_token_pools(self, mint, **kw):
        return TokenPoolsResult(
            mint=mint, pools=self._pools, pages_fetched=1, complete=True
        )


def _token_pool(address, *, dex, base=JOB_MINT, quote=WSOL):
    return TokenPool(
        address=address, name="JOB / SOL", dex=dex,
        base_token_address=base, quote_token_address=quote,
        pool_created_at="2026-10-27T19:13:28Z", queried_mint=JOB_MINT,
    )


def _pool_record(address, *, launchpad="unknown", migration=None):
    return PoolRecord(
        address=address, launchpad=launchpad,
        creation_ts="2026-10-27T19:13:28Z",
        creation_slot=462184814, creation_signature="sigC",
        migration=migration,
    )


def _attested_link():
    return MigrationLink(
        source_pool=BONDING, destination_pool=HAUV, slot=462184814,
        signature=MIG_SIG, evidence_ref="creation transaction " + MIG_SIG,
    )


def _resolution(*, pool_records, note=None):
    record = TokenRecord(mint=JOB_MINT, pools=list(pool_records))
    assess_confidence(record)
    pools = [
        DiscoveredPool(
            address=p.address, name="JOB / SOL", dex="pumpswap",
            base_token_address=JOB_MINT, quote_token_address=WSOL,
            pool_created_at="2026-10-27T19:13:28Z", queried_mint=JOB_MINT,
        )
        for p in pool_records
    ]
    kwargs = {}
    if note is not None:
        kwargs["launchpad_note"] = note
    return TokenResolution(
        mint=JOB_MINT, name="DogWifJob", symbol="JOB", decimals=6,
        record=record, pools=pools, pools_complete=True, **kwargs,
    )


def _report(resolution):
    return build_report(
        resolution=resolution, market_summaries=[], observations=[],
        evidence_entries=[], errors=[],
    )


def _section(report, heading):
    start = report.markdown.index(heading)
    end = report.markdown.find("\n## ", start + 1)
    if end == -1:
        end = len(report.markdown)
    return report.markdown[start:end]


def _next_steps(report):
    return report.data.get("next_steps") or []


# -- F3-1: the lineage note -------------------------------------------------

def test_launchpad_note_for_pools_pumpfun_is_not_applicable():
    assert launchpad_note_for_pools(
        [_pool_record(BONDING, launchpad="pump-fun")]
    ) == LAUNCHLAB_NOT_APPLICABLE_PUMPFUN


def test_launchpad_note_for_pools_without_pumpfun_stays_unknown():
    assert launchpad_note_for_pools(
        [_pool_record(HAUV, launchpad="pumpswap"),
         _pool_record(RAYDIUM_POOL, launchpad="raydium")]
    ) == LAUNCHLAB_LINEAGE_UNKNOWN
    assert launchpad_note_for_pools([]) == LAUNCHLAB_LINEAGE_UNKNOWN
    assert launchpad_note_for_pools(None) == LAUNCHLAB_LINEAGE_UNKNOWN


def test_resolve_token_pumpfun_pool_sets_na_note():
    client = _StubResolveClient(pools=[
        _token_pool(HAUV, dex="pumpswap"),
        _token_pool(BONDING, dex="pump-fun"),
    ])
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.launchpad_note == LAUNCHLAB_NOT_APPLICABLE_PUMPFUN


def test_resolve_token_without_pumpfun_pool_stays_unknown():
    client = _StubResolveClient(pools=[
        _token_pool(HAUV, dex="pumpswap"),
        _token_pool(RAYDIUM_POOL, dex="raydium"),
    ])
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.launchpad_note == LAUNCHLAB_LINEAGE_UNKNOWN


def test_resolve_token_quote_side_pumpfun_pool_does_not_set_na_note():
    # A pump-fun pool where this mint is only the quote asset is not
    # this token's bonding curve — the lineage stays UNKNOWN.
    client = _StubResolveClient(pools=[
        _token_pool(HAUV, dex="pumpswap"),
        _token_pool(
            "quote-pool", dex="pump-fun", base=RAYDIUM_POOL, quote=JOB_MINT
        ),
    ])
    resolution = resolve_token(JOB_MINT, client)
    assert resolution.launchpad_note == LAUNCHLAB_LINEAGE_UNKNOWN


def test_degraded_resolution_keeps_unknown_without_pumpfun_pool():
    # Degraded on-chain discovery searches Raydium AMM V4 + PumpSwap
    # only, so no pump.fun pool can appear — the note stays UNKNOWN.
    discovery = SolanaPoolDiscovery(
        mint=JOB_MINT,
        pools=[
            SolanaPool(
                address=HAUV, dex="pumpswap", base_mint=JOB_MINT,
                quote_mint=WSOL, base_vault="vaultA", quote_vault="vaultB",
                pool_created_at="2026-10-27T19:13:28Z",
            ),
        ],
        attempted_programs=["pumpswap", "raydium"],
    )
    resolution = build_degraded_resolution(
        mint=JOB_MINT, coingecko_resolution=None,
        solana_mint={"decimals": 6}, discovery=discovery,
        coingecko_block_reason=None, pool_creations=None,
    )
    assert resolution.launchpad_note == LAUNCHLAB_LINEAGE_UNKNOWN


# -- F3-2: migration links in the JSON --------------------------------------

def test_to_dict_serialises_attested_migration_link():
    resolution = _resolution(pool_records=[
        _pool_record(BONDING, launchpad="pump-fun",
                     migration=_attested_link()),
        _pool_record(HAUV, launchpad="pumpswap"),
    ])
    links = resolution.to_dict()["migration_links"]
    assert links == [{
        "source_pool": BONDING,
        "destination_pool": HAUV,
        "slot": 462184814,
        "signature": MIG_SIG,
        "evidence_ref": "creation transaction " + MIG_SIG,
    }]


def test_to_dict_omits_unattested_migration_link():
    unattested = MigrationLink(
        source_pool=BONDING, destination_pool=HAUV,
        slot=None, signature=None, evidence_ref=None,
    )
    resolution = _resolution(pool_records=[
        _pool_record(BONDING, launchpad="pump-fun",
                     migration=unattested),
    ])
    assert "migration_links" not in resolution.to_dict()


# -- F3-1/F3-3: Markdown §1 and §7 follow the note --------------------------

def test_section_1_renders_na_note_verbatim_for_pumpfun_token():
    resolution = _resolution(
        pool_records=[_pool_record(BONDING, launchpad="pump-fun")],
        note=LAUNCHLAB_NOT_APPLICABLE_PUMPFUN,
    )
    section_1 = _section(_report(resolution), "## 1. Token identity")
    assert (
        "- LaunchLab: Not applicable — launched on Pump.fun."
        in section_1
    )
    assert "UNKNOWN" not in section_1.split(
        "Pump.fun migration link attested")[0]


def test_section_1_renders_unknown_note_verbatim_otherwise():
    resolution = _resolution(
        pool_records=[_pool_record(HAUV, launchpad="pumpswap")],
    )
    section_1 = _section(_report(resolution), "## 1. Token identity")
    assert "LaunchLab lineage is UNKNOWN" in section_1


def test_section_7_follows_the_note():
    na = _section(
        _report(_resolution(
            pool_records=[_pool_record(BONDING, launchpad="pump-fun")],
            note=LAUNCHLAB_NOT_APPLICABLE_PUMPFUN,
        )),
        "## 7. Unknowns and limitations",
    )
    assert "not applicable — launched on Pump.fun" in na
    unknown = _section(
        _report(_resolution(
            pool_records=[_pool_record(HAUV, launchpad="pumpswap")],
        )),
        "## 7. Unknowns and limitations",
    )
    assert "LaunchLab lineage is UNKNOWN" in unknown


# -- F3-3: §9 migration step -------------------------------------------------

def test_next_step_absent_when_migration_link_attested():
    # The live contradiction F3 fixes: §1 attests the link while §9
    # still asks for it. With the link attested, no step appears.
    resolution = _resolution(
        pool_records=[
            _pool_record(BONDING, launchpad="pump-fun",
                         migration=_attested_link()),
            _pool_record(HAUV, launchpad="pumpswap"),
        ],
        note=LAUNCHLAB_NOT_APPLICABLE_PUMPFUN,
    )
    steps = _next_steps(_report(resolution))
    assert not any("migration link" in s for s in steps)


def test_next_step_names_pumpfun_migration_when_no_link_attested():
    resolution = _resolution(
        pool_records=[_pool_record(BONDING, launchpad="pump-fun")],
        note=LAUNCHLAB_NOT_APPLICABLE_PUMPFUN,
    )
    steps = _next_steps(_report(resolution))
    pumpfun_steps = [s for s in steps if "migration link" in s]
    assert len(pumpfun_steps) == 1
    assert "Pump.fun migration link" in pumpfun_steps[0]
    assert "LaunchLab lineage" not in pumpfun_steps[0]


def test_next_step_keeps_launchlab_wording_when_origin_unknown():
    resolution = _resolution(
        pool_records=[_pool_record(HAUV, launchpad="pumpswap")],
    )
    steps = _next_steps(_report(resolution))
    assert any(
        "for the LaunchLab lineage" in s for s in steps
    )
