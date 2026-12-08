"""Tests for the holder census in the report — SYNTHETIC fixtures
only. These prove the §10 holder-count fact is OBSERVED with a
completed census (and UNKNOWN with the reason without one, or
with a failed / incomplete one), that the §10 largest-accounts
fact gains the full-distribution shares, that the normalized
census record carries the distribution with vault labels, and
that the §5 / §7 / §9 copy follows the census state. They are
NOT historical validation.
"""

from __future__ import annotations

from tailproof.identity.lineage import (
    Confidence,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.report import (
    FORBIDDEN_VERDICTS,
    HOLDER_CENSUS_CAVEAT,
    _normalize_holder_census,
    build_report,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
SOL_VAULT = "SolVault11111111111111111111111111111111111"
TOK_VAULT = "TokVault11111111111111111111111111111111111"

OWNER_A = "OwnerA11111111111111111111111111111111111"
OWNER_B = "OwnerB11111111111111111111111111111111111"
OWNER_C = "OwnerC11111111111111111111111111111111111"
SUPPLY = 1_000_000

FORBIDDEN_STRINGS = (
    "risk_score", "risk score", "LOWER CONCERN", "HIGH RISK", "CAUTION",
    "Signal A flag", "signal_a_flag", "safety score",
)


def _pool(address=JOB_POOL, *, dex="pumpswap", base=JOB_MINT, quote=WSOL,
          created="2026-10-27T19:13:28Z"):
    return DiscoveredPool(address=address, name="JOB / SOL", dex=dex,
                          base_token_address=base,
                          quote_token_address=quote,
                          pool_created_at=created, queried_mint=JOB_MINT)


def _resolution(*, pools=None, confidence=None):
    pools = list(pools) if pools is not None else [_pool()]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side])
    assess_confidence(record)
    if confidence is not None:
        record.confidence = confidence
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=pools, pools_complete=True)


def _census_record(*, status="complete", holder_count=3, error=None,
                   supply_match=True):
    return {
        "status": status,
        "mint": JOB_MINT,
        "holder_count": holder_count if status == "complete" else None,
        "account_count": 5,
        "zero_balance_account_count": 1,
        "distinct_owners_all": 4,
        "non_zero_supply_sum_raw": SUPPLY,
        "supply": SUPPLY,
        "supply_match": supply_match if status == "complete" else None,
        "supply_known": True,
        "top_owners": [
            {"owner": OWNER_A, "amount_raw": 500_000,
             "account_addresses": [TOK_VAULT, "acct-a2"]},
            {"owner": OWNER_B, "amount_raw": 300_000,
             "account_addresses": ["acct-b1"]},
            {"owner": OWNER_C, "amount_raw": 200_000,
             "account_addresses": ["acct-c1"]},
        ],
        "pages_walked": 2,
        "pages_walked_this_run": 2,
        "walk_attempts": 1,
        "walk_complete": status == "complete",
        "last_indexed_slot": 478914654,
        "observed_at_utc": "2026-12-08T08:00:00Z",
        "retrieved_from": "live_walk",
        "error": error,
    }


def _solana_mint():
    return {
        "supply": SUPPLY,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": None,
        "freeze_authority": None,
        "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def _largest_accounts():
    return {
        "slot": 478914654,
        "accounts": [
            {"address": TOK_VAULT, "amount": 500_000, "decimals": 6,
             "ui_amount": 0.5},
            {"address": "acct-b1", "amount": 300_000, "decimals": 6,
             "ui_amount": 0.3},
        ],
    }


def _report(*, holder_census=None, largest_accounts=None,
            solana_mint=None, solana_pool_facts=None):
    return build_report(
        resolution=_resolution(),
        market_summaries=[],
        observations=[],
        evidence_entries=[],
        errors=[],
        solana_mint=(
            solana_mint if solana_mint is not None else _solana_mint()
        ),
        largest_accounts=(
            largest_accounts if largest_accounts is not None
            else _largest_accounts()
        ),
        solana_pool_facts=solana_pool_facts or [],
        holder_census=holder_census,
    )


def _fact(report, fact_id):
    return next(
        f for f in report.data["risk_facts"] if f["id"] == fact_id
    )


def _pool_facts():
    # The measured pool's vaults: TOK_VAULT is a known vault, so
    # the census top owner holding it is labelled at report time.
    return [{
        "address": JOB_POOL,
        "dex": "pumpswap",
        "base_vault": TOK_VAULT,
        "quote_vault": SOL_VAULT,
    }]


# -- §10 holder-count fact ----------------------------------------------

def test_holder_count_observed_with_completed_census():
    report = _report(holder_census=_census_record(),
                     solana_pool_facts=_pool_facts())
    fact = _fact(report, "holder_count")
    assert fact["classification"] == "OBSERVED"
    assert fact["value"] == (
        "3 holders (distinct owners with a non-zero balance)"
    )
    assert "Helius DAS getTokenAccounts" in fact["evidence"]
    assert "2 page(s) walked" in fact["evidence"]
    assert "1,000,000 raw units" in fact["evidence"]
    assert "supply cross-check passed" in fact["evidence"]
    assert "2026-12-08T08:00:00Z" in fact["evidence"]
    assert "current snapshot" in fact["means"]
    assert "bundling" in fact["does_not_establish"]
    assert "historical" in fact["does_not_establish"]


def test_holder_count_unknown_without_a_census():
    report = _report()
    fact = _fact(report, "holder_count")
    assert fact["classification"] == "UNKNOWN"
    assert fact["value"] == (
        "UNKNOWN — no holder-census lookup ran in this check."
    )
    assert "no holder-census lookup ran" in fact["evidence"]


def test_holder_count_unknown_with_a_failed_census():
    report = _report(holder_census=_census_record(
        status="failed", error="holder-census walk failed: boom"))
    fact = _fact(report, "holder_count")
    assert fact["classification"] == "UNKNOWN"
    assert "holder-census walk failed: boom" in fact["value"]


def test_holder_count_unknown_with_a_supply_mismatch():
    # A mismatch is NOT a complete census: no partial count is
    # ever presented as complete.
    report = _report(holder_census=_census_record(
        status="incomplete",
        error="holder census is not complete: the supply cross-check "
              "failed — non-zero balances sum to 999,999 raw units "
              "but total supply is 1,000,000 raw units"))
    fact = _fact(report, "holder_count")
    assert fact["classification"] == "UNKNOWN"
    assert "supply cross-check failed" in fact["value"]
    assert "3 holders" not in fact["value"]
    assert report.data["holder_census"]["holder_count"] is None


# -- normalized record + distribution shares ------------------------------

def test_normalized_census_carries_distribution_and_shares():
    report = _report(holder_census=_census_record(),
                     solana_pool_facts=_pool_facts())
    census = report.data["holder_census"]
    assert census["status"] == "complete"
    assert census["holder_count"] == 3
    assert census["account_count"] == 5
    assert census["zero_balance_account_count"] == 1
    assert census["distinct_owners_all"] == 4
    assert census["source"] == "Helius DAS getTokenAccounts"
    assert census["observed_at_utc"] == "2026-12-08T08:00:00Z"
    assert census["total_share_of_supply_pct"] == 100.0
    assert census["top_10_share_pct"] == 100.0
    assert census["top_25_share_pct"] == 100.0
    assert census["top_50_share_pct"] == 100.0
    assert census["top_100_share_pct"] == 100.0
    assert census["long_tail_share_pct"] == 0.0
    assert census["supply_match"] is True
    assert census["supply_known"] is True
    assert census["non_zero_supply_sum_raw"] == SUPPLY
    assert census["walk_attempts"] == 1
    dist = census["distribution"]
    assert [(d["owner"], d["amount_raw"]) for d in dist] == [
        (OWNER_A, 500_000), (OWNER_B, 300_000), (OWNER_C, 200_000),
    ]
    assert dist[0]["share_of_supply_pct"] == 50.0
    assert dist[1]["share_of_supply_pct"] == 30.0
    assert dist[2]["share_of_supply_pct"] == 20.0
    # Owner A holds TOK_VAULT, a known pool vault: labelled, not
    # removed. The other owners hold no known vault.
    assert dist[0]["is_pool_vault"] is True
    assert dist[0]["vault_label"] == f"pool vault of pool `{JOB_POOL}`"
    assert dist[1]["is_pool_vault"] is False
    assert dist[1]["vault_label"] is None


def _normalized_census_record():
    """A census record in the NORMALIZED form Postgres stores:
    the top-owner list is ``distribution`` and the supply is
    ``supply_raw`` — no ``top_owners`` / ``supply`` key. This
    is what the backend hands back as the prior record on the
    next investigation (DEFECT-1, 8 Dec 2026)."""
    return {
        "status": "complete",
        "mint": JOB_MINT,
        "holder_count": 3,
        "account_count": 5,
        "zero_balance_account_count": 1,
        "distinct_owners_all": 4,
        "non_zero_supply_sum_raw": SUPPLY,
        "supply_raw": SUPPLY,
        "supply_match": True,
        "supply_known": True,
        "distribution": [
            {"owner": OWNER_A, "amount_raw": 500_000,
             "share_of_supply_pct": 50.0,
             "account_addresses": [TOK_VAULT, "acct-a2"],
             "is_pool_vault": True,
             "vault_label": f"pool vault of pool `{JOB_POOL}`"},
            {"owner": OWNER_B, "amount_raw": 300_000,
             "share_of_supply_pct": 30.0,
             "account_addresses": ["acct-b1"],
             "is_pool_vault": False, "vault_label": None},
            {"owner": OWNER_C, "amount_raw": 200_000,
             "share_of_supply_pct": 20.0,
             "account_addresses": ["acct-c1"],
             "is_pool_vault": False, "vault_label": None},
        ],
        "total_share_of_supply_pct": 100.0,
        "top_10_share_pct": 100.0,
        "top_25_share_pct": 100.0,
        "top_50_share_pct": 100.0,
        "top_100_share_pct": 100.0,
        "long_tail_share_pct": 0.0,
        "pages_walked": 2,
        "walk_attempts": 1,
        "retrieved_from": "prior_investigation_record",
        "observed_at_utc": "2026-12-08T08:00:00Z",
        "error": None,
    }


def test_normalized_prior_record_reuse_keeps_distribution():
    """DEFECT-1 (required test 1): a prior record in the
    stored normalized form re-normalizes with its full
    distribution, top shares, long tail and supply_raw
    intact — the exact values the production reuse lost."""
    # Direct double round-trip: raw -> normalize (stored) ->
    # normalize again (fresh report). Idempotent.
    stored = _normalize_holder_census(
        _census_record(), supply=SUPPLY, known_vaults={},
        observed_at="2026-12-08T08:00:00Z",
    )
    assert "top_owners" not in stored and "supply" not in stored
    again = _normalize_holder_census(
        stored, supply=SUPPLY, known_vaults={},
        observed_at="2026-12-08T09:00:00Z",
    )
    assert [(d["owner"], d["amount_raw"]) for d in again["distribution"]] == [
        (OWNER_A, 500_000), (OWNER_B, 300_000), (OWNER_C, 200_000),
    ]
    assert again["top_10_share_pct"] == 100.0
    assert again["top_25_share_pct"] == 100.0
    assert again["top_50_share_pct"] == 100.0
    assert again["top_100_share_pct"] == 100.0
    assert again["long_tail_share_pct"] == 0.0
    assert again["supply_raw"] == SUPPLY
    # The same stored form through the full report build.
    report = _report(holder_census=_normalized_census_record(),
                     solana_pool_facts=_pool_facts())
    census = report.data["holder_census"]
    assert census["status"] == "complete"
    assert census["holder_count"] == 3
    assert [(d["owner"], d["amount_raw"]) for d in census["distribution"]] == [
        (OWNER_A, 500_000), (OWNER_B, 300_000), (OWNER_C, 200_000),
    ]
    assert census["top_10_share_pct"] == 100.0
    assert census["top_100_share_pct"] == 100.0
    assert census["long_tail_share_pct"] == 0.0
    assert census["supply_raw"] == SUPPLY
    assert "top 10 holders hold 100.00% of supply" in report.markdown
    assert "top 10 holders hold 0.00% of supply" not in report.markdown


def test_distribution_less_complete_census_marks_shares_unknown():
    """DEFECT-1 (required test 2, backstop): a complete census
    naming holders but carrying no owner list must NOT render
    0.00% shares — the shares stay None (UNKNOWN) and the
    report says the distribution is not available, not that
    supply is unknown (supply is known here)."""
    record = _census_record()
    record["top_owners"] = []
    report = _report(holder_census=record,
                     solana_pool_facts=_pool_facts())
    census = report.data["holder_census"]
    assert census["status"] == "complete"
    assert census["holder_count"] == 3
    assert census["distribution"] == []
    assert census["top_10_share_pct"] is None
    assert census["top_25_share_pct"] is None
    assert census["top_50_share_pct"] is None
    assert census["top_100_share_pct"] is None
    assert census["long_tail_share_pct"] is None
    assert census["top_10_share_pct"] != 0.0
    assert census["long_tail_share_pct"] != 100.0
    assert "top 10 holders hold 0.00% of supply" not in report.markdown
    assert (
        "Distribution of supply (holder census): the holder "
        "distribution is not available for this census, so shares "
        "of supply are not shown."
    ) in report.markdown
    largest = _fact(report, "largest_accounts")
    assert "the holder distribution is not available" in largest["value"]
    assert "supply is unknown" not in largest["value"]


def test_census_absent_leaves_holder_census_null():
    report = _report()
    assert report.data["holder_census"] is None


def test_shares_are_none_when_supply_is_unknown():
    report = _report(holder_census=_census_record(),
                     solana_mint={
                         "supply": None, "decimals": 6,
                         "is_initialized": True,
                         "mint_authority": None,
                         "freeze_authority": None,
                     })
    census = report.data["holder_census"]
    assert census["status"] == "complete"
    assert census["holder_count"] == 3
    assert census["supply_known"] is False
    assert census["top_10_share_pct"] is None
    assert census["long_tail_share_pct"] is None
    assert census["distribution"][0]["share_of_supply_pct"] is None


# -- §10 largest-accounts fact gains the distribution ----------------------

def test_largest_accounts_fact_gains_distribution_with_census():
    report = _report(holder_census=_census_record())
    fact = _fact(report, "largest_accounts")
    assert fact["classification"] == "OBSERVED"
    assert "full distribution (holder census" in fact["value"]
    assert "top 10 holders hold 100.00% of supply" in fact["value"]
    assert "top 25 100.00%" in fact["value"]
    assert "top 50 100.00%" in fact["value"]
    assert "top 100 100.00%" in fact["value"]
    assert "remaining 0 holders hold 0.00%" in fact["value"]
    assert "The full distribution:" in fact["means"]


def test_largest_accounts_fact_unchanged_without_census():
    report = _report()
    fact = _fact(report, "largest_accounts")
    assert "full distribution" not in fact["value"]
    assert "full distribution" not in fact["means"]


# -- Markdown §5 / §7 / §9 ---------------------------------------------------

def test_markdown_renders_census_block_and_caveat():
    report = _report(holder_census=_census_record(),
                     solana_pool_facts=_pool_facts())
    md = report.markdown
    assert "Holder census (Helius DAS `getTokenAccounts`" in md
    assert "3 holders (distinct owners with a non-zero balance)" in md
    assert "5 token accounts (1 zero-balance)" in md
    assert "top 10 holders hold 100.00% of supply" in md
    assert HOLDER_CENSUS_CAVEAT in md
    assert f"`{OWNER_A}`" in md
    assert "pool vault of pool" in md


def test_markdown_has_no_holder_count_unknown_with_census():
    report = _report(holder_census=_census_record())
    assert "Holder count is UNKNOWN" not in report.markdown
    assert "Establish the holder count for this token" not in report.markdown


def test_markdown_records_census_failure_with_reason():
    report = _report(holder_census=_census_record(
        status="failed", error="holder-census walk failed: boom"))
    assert "Holder census (Helius DAS `getTokenAccounts`): FAILED" in \
        report.markdown
    assert "holder-census walk failed: boom" in report.markdown
    assert "- Holder count is UNKNOWN: the holder-census lookup " \
        "did not complete (holder-census walk failed: boom)." in \
        report.markdown
    assert "Establish the holder count for this token. Blocker: " \
        "holder-census walk failed: boom" in report.markdown


def test_markdown_records_no_census_lookup_plainly():
    report = _report()
    assert "No holder-census lookup ran in this check" in report.markdown
    assert "Establish the holder count for this token. Blocker: no " \
        "holder-census lookup ran in this check" in report.markdown


def test_no_forbidden_claims_anywhere():
    for census in (None, _census_record(),
                   _census_record(status="failed",
                                  error="holder-census walk failed")):
        report = _report(holder_census=census)
        blob = report.markdown + "\n".join(
            f"{f['subject']} {f['value']} {f['means']} "
            f"{f['does_not_establish']}" for f in report.data["risk_facts"]
        )
        for forbidden in FORBIDDEN_VERDICTS + FORBIDDEN_STRINGS:
            assert forbidden not in blob
