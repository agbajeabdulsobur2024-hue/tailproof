"""Tests for the Insight 03 source-disagreement detector —
SYNTHETIC fixtures only. These prove the detector shows both
values and returns UNKNOWN on a genuine disagreement, never a
silent resolution. They are NOT historical validation.

Covered: agree / disagree / one-side-missing / both-missing for
every pair (decimals, mint authority, freeze authority, pool
set, pool coverage); a disabled (None) authority is a measured
value, never a missing one; an incomplete or truncated pool list
cannot support a disagreement claim; the Markdown §11 render and
the JSON records carry the same facts; no score, verdict, or
safe/scam language anywhere in the output.
"""

from __future__ import annotations

import json

from tailproof.disagreement import (
    OUTCOME_AGREE,
    OUTCOME_BOTH_UNMEASURED,
    OUTCOME_DISAGREE,
    OUTCOME_ONE_SIDE_UNMEASURED,
    detect_disagreements,
    render_disagreement_section,
)
from tailproof.identity.lineage import (
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.report import LiquidityObservation

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
JOB_POOL_2 = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
WSOL = "So11111111111111111111111111111111111111112"
MINT_AUTH = "Auth1111111111111111111111111111111111111111"
GENERATED_AT = "2026-12-09T08:00:00Z"
CG_OBSERVED_AT = "2026-12-09T07:59:00Z"
GT_OBSERVED_AT = "2026-12-09T07:59:30Z"

FORBIDDEN_STRINGS = (
    "risk_score", "risk score", "safety score", "safe", "scam",
    "verdict", "score:", "LOW RISK", "HIGH RISK",
)


def _pool(address=JOB_POOL, *, dex="pumpswap"):
    return DiscoveredPool(
        address=address, name="JOB / SOL", dex=dex,
        base_token_address=JOB_MINT, quote_token_address=WSOL,
        pool_created_at="2026-10-27T19:13:28Z", queried_mint=JOB_MINT)


def _resolution(*, pools=None, decimals=6, pools_error=None,
                pools_complete=None, pools_response=None):
    pools = list(pools) if pools is not None else [_pool()]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side])
    assess_confidence(record)
    if pools_complete is None:
        pools_complete = pools_error is None
    if pools_response is None and pools_error is None:
        pools_response = {
            "endpoint": f"/onchain/networks/solana/tokens/{JOB_MINT}/pools",
            "observed_at": CG_OBSERVED_AT,
            "pages_fetched": 1,
            "complete": pools_complete,
            "pools": [],
        }
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=decimals,
        record=record, pools=pools, pools_error=pools_error,
        pools_complete=pools_complete, pools_response=pools_response)


def _solana_mint(*, decimals=6, mint_authority=MINT_AUTH,
                 freeze_authority=None):
    return {
        "supply": 1_000_000_000_000,
        "decimals": decimals,
        "is_initialized": True,
        "mint_authority": mint_authority,
        "freeze_authority": freeze_authority,
    }


def _gt_pools(*, addresses=None, status="ok", truncated=False,
              error=None):
    addresses = list(addresses) if addresses is not None else [JOB_POOL]
    return {
        "source": "geckoterminal",
        "mint": JOB_MINT,
        "status": status,
        "pools": [{"address": a} for a in addresses],
        "pool_count": len(addresses),
        "pages_fetched": 1,
        "attempts": 1,
        "empty_responses": 0,
        "retries": 0,
        "truncated": truncated,
        "observed_at_utc": GT_OBSERVED_AT,
        "error": error,
        "comparison": None,
    }


def _observation(*, pool=JOB_POOL, error=None):
    return LiquidityObservation(
        pool=pool, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification="APPROXIMATE",
        classification_reasons=["intervening_activity_unchecked"],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=False, deposit_detection_verified=False,
        boundary_verified_onchain_last=False,
        lp_event_count=None, unknown_event_count=None,
        error=error, evidence_refs=["sigboundary", pool])


def _detect(**kwargs):
    kwargs.setdefault("generated_at", GENERATED_AT)
    return detect_disagreements(**kwargs)


def _by_id(records):
    return {r["pair_id"]: r for r in records}


def _full_agree_kwargs():
    """Inputs where every comparable pair agrees."""
    return {
        "resolution": _resolution(),
        "solana_mint": _solana_mint(),
        "geckoterminal_pools": _gt_pools(),
        "observations": [_observation()],
    }


# -- shape -----------------------------------------------------------------

def test_detect_always_returns_records_in_pair_order():
    records = _detect()
    assert [r["pair_id"] for r in records] == [
        "token_decimals", "mint_authority", "freeze_authority",
        "pool_set", "pool_coverage",
        # Ko-Rema Lane A: price verification pair, visible as
        # both-unmeasured when no exit simulation ran.
        "pool_price_spot_vs_execution",
    ]
    for record in records:
        assert record["outcome"] in (
            OUTCOME_AGREE, OUTCOME_DISAGREE,
            OUTCOME_ONE_SIDE_UNMEASURED, OUTCOME_BOTH_UNMEASURED,
        )
        assert len(record["sources"]) == 2
        assert record["note"]


def test_detect_with_no_inputs_is_both_unmeasured_everywhere():
    records = _by_id(_detect())
    assert records["token_decimals"]["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert records["token_decimals"]["classification"] == "UNKNOWN"
    assert records["mint_authority"]["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert records["freeze_authority"]["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert records["pool_set"]["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert records["pool_coverage"]["outcome"] == OUTCOME_BOTH_UNMEASURED


# -- token decimals ----------------------------------------------------------

def test_decimals_agree_is_verified():
    record = _by_id(_detect(**_full_agree_kwargs()))["token_decimals"]
    assert record["outcome"] == OUTCOME_AGREE
    assert record["classification"] == "VERIFIED"
    assert record["sources"][0]["value"] == 6
    assert record["sources"][1]["value"] == 6
    assert record["sources"][0]["observed_at_utc"] == CG_OBSERVED_AT
    assert record["sources"][1]["observed_at_utc"] == GENERATED_AT


def test_decimals_disagree_is_unknown_with_both_values():
    kwargs = _full_agree_kwargs()
    kwargs["solana_mint"] = _solana_mint(decimals=9)
    record = _by_id(_detect(**kwargs))["token_decimals"]
    assert record["outcome"] == OUTCOME_DISAGREE
    assert record["classification"] == "UNKNOWN"
    assert record["sources"][0]["value"] == 6
    assert record["sources"][1]["value"] == 9
    # Neither side is declared right: the note says so, and the
    # record carries no winning value.
    assert "does not establish which source is right" in record["note"]
    assert "6" in record["sources"][0]["value_text"]
    assert "9" in record["sources"][1]["value_text"]


def test_decimals_coingecko_missing_is_one_side_unmeasured():
    kwargs = _full_agree_kwargs()
    kwargs["resolution"] = _resolution(decimals=None)
    record = _by_id(_detect(**kwargs))["token_decimals"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert record["classification"] is None
    assert record["sources"][0]["measured"] is False
    assert record["sources"][1]["measured"] is True


def test_decimals_rpc_missing_is_one_side_unmeasured():
    kwargs = _full_agree_kwargs()
    kwargs["solana_mint"] = None
    record = _by_id(_detect(**kwargs))["token_decimals"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert record["sources"][0]["measured"] is True
    assert record["sources"][1]["measured"] is False
    assert "no mint lookup ran" in record["sources"][1]["value_text"]


def test_decimals_rpc_failed_is_one_side_unmeasured_with_reason():
    kwargs = _full_agree_kwargs()
    kwargs["solana_mint"] = {"error": "Solana mint lookup failed"}
    record = _by_id(_detect(**kwargs))["token_decimals"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert "mint lookup failed" in record["sources"][1]["value_text"]


def test_decimals_both_missing_is_unknown():
    kwargs = _full_agree_kwargs()
    kwargs["resolution"] = _resolution(decimals=None)
    kwargs["solana_mint"] = None
    record = _by_id(_detect(**kwargs))["token_decimals"]
    assert record["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert record["classification"] == "UNKNOWN"


# -- mint / freeze authority -------------------------------------------------

def test_authorities_are_one_side_unmeasured_not_a_disagreement():
    # CoinGecko never measures authorities in this pipeline, so
    # the pair is unmeasured on one side — never a disagreement,
    # never resolved in either direction.
    records = _by_id(_detect(**_full_agree_kwargs()))
    mint = records["mint_authority"]
    assert mint["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert mint["classification"] is None
    assert mint["sources"][0]["measured"] is False
    assert mint["sources"][1]["measured"] is True
    assert mint["sources"][1]["value"] == MINT_AUTH
    assert MINT_AUTH in mint["sources"][1]["value_text"]
    assert "CoinGecko returns no mint or freeze authority" in (
        mint["sources"][0]["value_text"]
    )
    freeze = records["freeze_authority"]
    assert freeze["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    # A None freeze authority is a measured "disabled", not missing.
    assert freeze["sources"][1]["measured"] is True
    assert freeze["sources"][1]["value"] is None
    assert freeze["sources"][1]["value_text"] == "disabled (none)"


def test_authorities_both_unmeasured_when_mint_lookup_failed():
    kwargs = _full_agree_kwargs()
    kwargs["solana_mint"] = {"error": "Solana mint lookup failed"}
    records = _by_id(_detect(**kwargs))
    assert records["mint_authority"]["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert records["mint_authority"]["classification"] == "UNKNOWN"
    assert records["freeze_authority"]["outcome"] == OUTCOME_BOTH_UNMEASURED


def test_authority_agree_when_coingecko_source_supplied():
    kwargs = _full_agree_kwargs()
    kwargs["coingecko_mint_authority"] = MINT_AUTH
    kwargs["coingecko_freeze_authority"] = None
    records = _by_id(_detect(**kwargs))
    assert records["mint_authority"]["outcome"] == OUTCOME_AGREE
    assert records["mint_authority"]["classification"] == "VERIFIED"
    assert records["freeze_authority"]["outcome"] == OUTCOME_AGREE
    assert records["freeze_authority"]["classification"] == "VERIFIED"


def test_authority_disagree_is_unknown_with_both_values():
    kwargs = _full_agree_kwargs()
    kwargs["coingecko_mint_authority"] = (
        "Other111111111111111111111111111111111111111"
    )
    record = _by_id(_detect(**kwargs))["mint_authority"]
    assert record["outcome"] == OUTCOME_DISAGREE
    assert record["classification"] == "UNKNOWN"
    assert record["sources"][0]["value"].startswith("Other")
    assert record["sources"][1]["value"] == MINT_AUTH
    assert "neither value is treated as the correct one" in record["note"]


# -- pool set ------------------------------------------------------------------

def test_pool_set_agree_claims_no_completeness():
    record = _by_id(_detect(**_full_agree_kwargs()))["pool_set"]
    assert record["outcome"] == OUTCOME_AGREE
    # Agreement between two lists that read the same underlying
    # data never establishes completeness.
    assert record["classification"] is None
    assert "does not establish the list is complete" in record["note"]
    assert "D-19" in record["note"]


def test_pool_set_disagree_is_unknown_with_both_lists():
    kwargs = _full_agree_kwargs()
    kwargs["geckoterminal_pools"] = _gt_pools(addresses=[JOB_POOL_2])
    record = _by_id(_detect(**kwargs))["pool_set"]
    assert record["outcome"] == OUTCOME_DISAGREE
    assert record["classification"] == "UNKNOWN"
    assert record["sources"][0]["value"] == [JOB_POOL]
    assert record["sources"][1]["value"] == [JOB_POOL_2]
    assert "1 only in CoinGecko" in record["note"]
    assert "1 only in GeckoTerminal" in record["note"]
    assert "does not establish either list is wrong" in record["note"]
    assert JOB_POOL in record["note"]
    assert JOB_POOL_2 in record["note"]


def test_pool_set_geckoterminal_failed_is_one_side_unmeasured():
    kwargs = _full_agree_kwargs()
    kwargs["geckoterminal_pools"] = _gt_pools(
        status="failed", error="GeckoTerminal pool lookup failed")
    record = _by_id(_detect(**kwargs))["pool_set"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert record["classification"] is None
    assert record["sources"][1]["measured"] is False
    assert "failed" in record["sources"][1]["value_text"]


def test_pool_set_truncated_geckoterminal_cannot_support_disagreement():
    # A truncated list's omissions may be pagination artefacts,
    # so the comparison is unusable — never a disagreement.
    kwargs = _full_agree_kwargs()
    kwargs["geckoterminal_pools"] = _gt_pools(
        addresses=[JOB_POOL_2], truncated=True)
    record = _by_id(_detect(**kwargs))["pool_set"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert record["sources"][1]["complete"] is False
    assert "cannot be treated as a disagreement" in record["note"]


def test_pool_set_incomplete_coingecko_cannot_support_disagreement():
    kwargs = _full_agree_kwargs()
    kwargs["resolution"] = _resolution(pools_complete=False)
    kwargs["geckoterminal_pools"] = _gt_pools(addresses=[JOB_POOL_2])
    record = _by_id(_detect(**kwargs))["pool_set"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert record["sources"][0]["complete"] is False


def test_pool_set_both_missing_is_unknown():
    kwargs = _full_agree_kwargs()
    kwargs["resolution"] = _resolution(
        pools=[], pools_error="pool discovery failed",
        pools_response=None)
    kwargs["geckoterminal_pools"] = None
    record = _by_id(_detect(**kwargs))["pool_set"]
    assert record["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert record["classification"] == "UNKNOWN"


# -- pool coverage ---------------------------------------------------------------

def test_pool_coverage_agree_when_every_pool_measured():
    record = _by_id(_detect(**_full_agree_kwargs()))["pool_coverage"]
    assert record["outcome"] == OUTCOME_AGREE
    assert record["classification"] == "VERIFIED"


def test_pool_coverage_gap_is_one_side_unmeasured_not_a_disagreement():
    kwargs = _full_agree_kwargs()
    kwargs["resolution"] = _resolution(
        pools=[_pool(JOB_POOL), _pool(JOB_POOL_2)])
    record = _by_id(_detect(**kwargs))["pool_coverage"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert record["classification"] is None
    assert JOB_POOL_2 in record["note"]
    assert "not absent, and not measured as zero" in record["note"]
    assert record["sources"][1]["value"] == [JOB_POOL]


def test_pool_coverage_failed_observation_does_not_count_as_measured():
    kwargs = _full_agree_kwargs()
    kwargs["observations"] = [
        _observation(error="measurement failed")]
    record = _by_id(_detect(**kwargs))["pool_coverage"]
    assert record["outcome"] == OUTCOME_ONE_SIDE_UNMEASURED
    assert record["sources"][1]["value"] == []


def test_pool_coverage_overview_failed_is_both_unmeasured():
    kwargs = _full_agree_kwargs()
    kwargs["resolution"] = _resolution(
        pools=[], pools_error="pool discovery failed",
        pools_response=None)
    record = _by_id(_detect(**kwargs))["pool_coverage"]
    assert record["outcome"] == OUTCOME_BOTH_UNMEASURED
    assert record["classification"] == "UNKNOWN"


# -- section rendering -------------------------------------------------------------

def test_render_markdown_and_json_carry_the_same_facts():
    kwargs = _full_agree_kwargs()
    kwargs["solana_mint"] = _solana_mint(decimals=9)
    records = _detect(**kwargs)
    lines, json_records = render_disagreement_section(records)
    markdown = "\n".join(lines)
    assert lines[0] == "## 11. Source disagreements"
    assert json_records == records
    # The disagreement shows both values in both renderings.
    assert "6" in markdown and "9" in markdown
    assert "UNKNOWN" in markdown
    assert MINT_AUTH in markdown
    assert JOB_POOL in markdown
    # The JSON is a deep copy: mutating it does not change a
    # fresh render of the same records.
    json_records[0]["note"] = "tampered"
    lines2, _ = render_disagreement_section(records)
    assert "tampered" not in "\n".join(lines2)


def test_render_has_no_forbidden_language():
    records = _detect(**_full_agree_kwargs())
    lines, json_records = render_disagreement_section(records)
    text = "\n".join(lines) + json.dumps(json_records, default=str)
    for banned in FORBIDDEN_STRINGS:
        assert banned.lower() not in text.lower(), (
            f"forbidden language {banned!r} in section output"
        )


def test_render_empty_input_still_renders_the_section_heading():
    lines, json_records = render_disagreement_section([])
    assert lines[0] == "## 11. Source disagreements"
    assert json_records == []
