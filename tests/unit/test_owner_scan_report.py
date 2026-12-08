"""Tests for the owner scan in the report — SYNTHETIC fixtures
only. These prove the §10 pool-list-completeness fact is OBSERVED
with a completed scan (and UNKNOWN with the reason without one,
or with a failed / incomplete one), that the §2 markdown lists
every in-scope pool with its in-provider-lists / on-chain-only
mark plus the coverage-limit statement verbatim, that
on-chain-only pools carry UNAVAILABLE (never a number) for
boundary liquidity, that an unrun/incomplete/failed scan is
UNKNOWN in §7, and that the scan pools' vaults join the
known-vault set (labelling census top owners) without merging
into `solana_pools`. They are NOT historical validation.
"""

from __future__ import annotations

from tailproof.identity.lineage import (
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.owner_scan import OWNER_SCAN_COVERAGE
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.report import build_report

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
OTHER_POOL = "OtherPool111111111111111111111111111111111"
WSOL = "So11111111111111111111111111111111111111112"
HAUV_BASE_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
HAUV_QUOTE_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
SUPPLY = 1_000_000


def _pool(address=JOB_POOL, *, dex="pumpswap", base=JOB_MINT, quote=WSOL,
          created="2026-10-27T19:13:28Z"):
    return DiscoveredPool(address=address, name="JOB / SOL", dex=dex,
                          base_token_address=base,
                          quote_token_address=quote,
                          pool_created_at=created, queried_mint=JOB_MINT)


def _resolution(*, pools=None):
    pools = list(pools) if pools is not None else [_pool()]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side])
    assess_confidence(record)
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=pools, pools_complete=True)


def _scan_pool(address=JOB_POOL, *, in_provider_lists=True, dex="pumpswap",
               base_vault=HAUV_BASE_VAULT, quote_vault=HAUV_QUOTE_VAULT,
               base_amount=28_013_694_880_000, quote_amount=5_000_000_000):
    return {
        "address": address,
        "dex": dex,
        "base_mint": JOB_MINT,
        "quote_mint": WSOL,
        "base_vault": base_vault,
        "quote_vault": quote_vault,
        "lp_mint": None,
        "pool_open_time": None,
        "pool_created_at": None,
        "in_provider_lists": in_provider_lists,
        "base_vault_amount_raw": base_amount,
        "quote_vault_amount_raw": quote_amount,
        "vault_balances_observed_at": "2026-12-08T10:05:00Z",
        "vault_balances_verified": True,
        "vault_balance_error": None,
    }


def _scan_record(*, status="complete", pools=None, error=None,
                 owners_scanned=10070, batches=101):
    pools = list(pools) if pools is not None else [_scan_pool()]
    return {
        "status": status,
        "mint": JOB_MINT,
        "pools": pools if status == "complete" else [],
        "pool_count": len(pools) if status == "complete" else 0,
        "on_chain_only_count": sum(
            1 for p in pools if not p["in_provider_lists"]
        ) if status == "complete" else 0,
        "in_provider_lists_count": sum(
            1 for p in pools if p["in_provider_lists"]
        ) if status == "complete" else 0,
        "provider_lists_complete": all(
            p["in_provider_lists"] for p in pools
        ) if status == "complete" else None,
        "owners_scanned": owners_scanned,
        "batches": batches,
        "census_observed_at_utc": "2026-12-08T10:00:00Z",
        "observed_at_utc": "2026-12-08T10:05:00Z",
        "retrieved_from": "live_scan",
        "error": error,
        "coverage": OWNER_SCAN_COVERAGE,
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


def _report(*, owner_scan=None, holder_census=None,
            largest_accounts=None, solana_mint=None):
    return build_report(
        resolution=_resolution(),
        market_summaries=[],
        observations=[],
        evidence_entries=[],
        errors=[],
        solana_mint=(
            solana_mint if solana_mint is not None else _solana_mint()
        ),
        largest_accounts=largest_accounts,
        holder_census=holder_census,
        owner_scan=owner_scan,
    )


def _fact(report, fact_id):
    return next(
        f for f in report.data["risk_facts"] if f["id"] == fact_id
    )


def _section(markdown, heading):
    parts = markdown.split(f"## {heading}")
    assert len(parts) == 2, f"missing section {heading}"
    return parts[1].split("## ", 1)[0]


# -- §10 pool-list-completeness fact ---------------------------------------

def test_pool_list_completeness_observed_with_completed_scan():
    report = _report(owner_scan=_scan_record())
    fact = _fact(report, "pool_list_completeness")
    assert fact["classification"] == "OBSERVED"
    assert fact["subject"] == "Pool-list completeness (on-chain scan)"
    assert fact["value"] == (
        "1 in-scope pool(s) found on-chain; 0 on-chain-only; "
        "provider lists complete"
    )
    assert "getMultipleAccounts" in fact["evidence"]
    assert "10,070 census owners" in fact["evidence"]
    assert "101 batches" in fact["evidence"]
    assert "2026-12-08T10:05:00Z" in fact["evidence"]
    assert "2026-12-08T10:00:00Z" in fact["evidence"]
    assert "provider lists are complete" in fact["means"]
    assert "Raydium AMM V4 and PumpSwap" in fact["does_not_establish"]
    assert "vaults were closed" in fact["does_not_establish"]
    assert "UNAVAILABLE, not a number" in fact["does_not_establish"]


def test_pool_list_completeness_observed_with_on_chain_only_pool():
    report = _report(owner_scan=_scan_record(pools=[
        _scan_pool(),
        _scan_pool(address=OTHER_POOL, in_provider_lists=False,
                   base_vault="BaseVault22222222222222222222222222222",
                   quote_vault="QuoteVault22222222222222222222222222"),
    ]))
    fact = _fact(report, "pool_list_completeness")
    assert fact["classification"] == "OBSERVED"
    assert fact["value"] == (
        "2 in-scope pool(s) found on-chain; 1 on-chain-only; "
        "provider lists incomplete"
    )
    assert "provider lists are incomplete" in fact["means"]


def test_pool_list_completeness_unknown_without_a_scan():
    report = _report()
    fact = _fact(report, "pool_list_completeness")
    assert fact["classification"] == "UNKNOWN"
    assert fact["value"] == "UNKNOWN — no owner scan ran in this check."
    assert "no owner scan ran" in fact["evidence"]


def test_pool_list_completeness_unknown_with_a_failed_scan():
    report = _report(owner_scan=_scan_record(
        status="failed", error="owner scan failed: boom"))
    fact = _fact(report, "pool_list_completeness")
    assert fact["classification"] == "UNKNOWN"
    assert "owner scan failed: boom" in fact["value"]


def test_pool_list_completeness_unknown_with_not_attempted_scan():
    report = _report(owner_scan=_scan_record(
        status="not_attempted",
        error="no owner scan ran in this check: the holder census is incomplete"))
    fact = _fact(report, "pool_list_completeness")
    assert fact["classification"] == "UNKNOWN"
    assert "holder census is incomplete" in fact["value"]


# -- normalized record + known vaults ---------------------------------------

def test_normalized_scan_record_carries_pools_and_coverage():
    report = _report(owner_scan=_scan_record())
    scan = report.data["owner_scan"]
    assert scan["status"] == "complete"
    assert scan["pool_count"] == 1
    assert scan["on_chain_only_count"] == 0
    assert scan["provider_lists_complete"] is True
    assert scan["owners_scanned"] == 10070
    assert scan["batches"] == 101
    assert scan["coverage"] == OWNER_SCAN_COVERAGE
    assert scan["pools"][0]["in_provider_lists"] is True
    assert scan["pools"][0]["base_vault_amount_raw"] == 28_013_694_880_000


def test_scan_absent_leaves_owner_scan_null():
    report = _report()
    assert report.data["owner_scan"] is None


def test_scan_pools_vaults_join_known_vaults_without_touching_solana_pools():
    """The scan pools' vaults label census top owners — from the
    owner_scan record, NOT by merging into solana_pools."""
    census = {
        "status": "complete", "mint": JOB_MINT, "holder_count": 2,
        "account_count": 3, "zero_balance_account_count": 0,
        "distinct_owners_all": 2, "non_zero_supply_sum_raw": SUPPLY,
        "supply": SUPPLY, "supply_match": True, "supply_known": True,
        "top_owners": [
            {"owner": "OwnerA11111111111111111111111111111111111",
             "amount_raw": 500_000,
             "account_addresses": [HAUV_BASE_VAULT]},
            {"owner": "OwnerB11111111111111111111111111111111111",
             "amount_raw": 300_000,
             "account_addresses": ["acct-b1"]},
        ],
        "pages_walked": 1, "walk_attempts": 1, "walk_complete": True,
        "last_indexed_slot": 478914654,
        "observed_at_utc": "2026-12-08T08:00:00Z",
        "retrieved_from": "live_walk", "error": None,
    }
    report = _report(owner_scan=_scan_record(), holder_census=census)
    distribution = report.data["holder_census"]["distribution"]
    assert distribution[0]["is_pool_vault"] is True
    assert "on-chain pool" in distribution[0]["vault_label"]
    assert distribution[1]["is_pool_vault"] is False
    # solana_pools semantics untouched: still empty on the normal path.
    assert report.data["solana_pools"] == []


# -- §2 markdown ------------------------------------------------------------

def test_markdown_lists_every_pool_with_marks_and_coverage():
    report = _report(owner_scan=_scan_record(pools=[
        _scan_pool(),
        _scan_pool(address=OTHER_POOL, in_provider_lists=False,
                   base_vault="BaseVault22222222222222222222222222222",
                   quote_vault="QuoteVault22222222222222222222222222"),
    ]))
    section2 = _section(report.markdown, "2. Pool overview")
    assert "On-chain owner scan" in section2
    assert "2 in-scope pool(s) found on-chain" in section2
    assert "1 on-chain-only" in section2
    assert f"`{JOB_POOL}`" in section2
    assert "in provider lists" in section2
    assert f"`{OTHER_POOL}`" in section2
    assert "on-chain-only" in section2
    assert "28,013,694,880,000 raw units" in section2
    assert OWNER_SCAN_COVERAGE in section2


def test_markdown_on_chain_only_pool_has_unavailable_never_a_number():
    report = _report(owner_scan=_scan_record(pools=[
        _scan_pool(address=OTHER_POOL, in_provider_lists=False,
                   base_vault="BaseVault22222222222222222222222222222",
                   quote_vault="QuoteVault22222222222222222222222222"),
    ]))
    section2 = _section(report.markdown, "2. Pool overview")
    other_line = next(
        line for line in section2.splitlines() if OTHER_POOL in line
    )
    assert "Boundary liquidity: UNAVAILABLE" in other_line
    assert "no boundary-liquidity figure is reported" in other_line
    # No Route C figure anywhere near the on-chain-only pool.
    assert "$" not in other_line


def test_markdown_records_failed_scan_with_reason():
    report = _report(owner_scan=_scan_record(
        status="failed", error="owner scan failed: boom"))
    section2 = _section(report.markdown, "2. Pool overview")
    assert "Owner scan: FAILED" in section2
    assert "owner scan failed: boom" in section2
    assert "No on-chain pool list is reported" in section2


def test_markdown_records_no_scan_plainly():
    report = _report()
    section2 = _section(report.markdown, "2. Pool overview")
    assert "No owner scan ran in this check." in section2


# -- §7 unknowns ------------------------------------------------------------

def test_markdown_no_scan_unknown_in_section_7():
    report = _report()
    section7 = _section(report.markdown, "7. Unknowns and limitations")
    assert "Pool-list completeness is UNKNOWN" in section7
    assert "no owner scan ran" in section7


def test_markdown_no_scan_unknown_with_completed_scan():
    report = _report(owner_scan=_scan_record())
    section7 = _section(report.markdown, "7. Unknowns and limitations")
    assert "Pool-list completeness is UNKNOWN" not in section7


def test_markdown_failed_scan_unknown_in_section_7():
    report = _report(owner_scan=_scan_record(
        status="failed", error="owner scan failed: boom"))
    section7 = _section(report.markdown, "7. Unknowns and limitations")
    assert "Pool-list completeness is UNKNOWN" in section7
    assert "owner scan failed: boom" in section7
