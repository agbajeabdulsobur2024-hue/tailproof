"""Tests for Route 1 — holder data (top-20 token accounts) in the
report — SYNTHETIC fixtures only. These prove the report is honest
about holders; they are NOT historical validation.

Covered: supply / mint / freeze authority rows reuse the existing
``get_mint_info`` path (no duplication); the top-20 accounts render
in §1/§5 with each account's share of supply; the measured pool's
vaults are labelled; the vault-account caveat is present wherever
the accounts are shown; the §6 finding and the structured finding
agree in label and order; a failed lookup is UNKNOWN, never a
crash; holder count stays UNKNOWN with its reason; no forbidden
risk-tier or score claim appears.
"""

from __future__ import annotations

import json

from tailproof.identity.lineage import (
    Confidence,
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.market import MarketSummary
from tailproof.report import (
    FORBIDDEN_VERDICTS,
    LARGEST_ACCOUNTS_CAVEAT,
    LiquidityObservation,
    build_report,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
SOL_VAULT = "SolVault11111111111111111111111111111111111"
TOK_VAULT = "TokVault11111111111111111111111111111111111"

FORBIDDEN_STRINGS = (
    "risk_score", "risk score", "LOWER CONCERN", "HIGH RISK", "CAUTION",
    "Signal A flag", "signal_a_flag", "safety score", "R > 50",
    "top holders",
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


def _observation(*, classification="APPROXIMATE"):
    return LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification=classification,
        classification_reasons=["intervening_activity_unchecked"],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=False, deposit_detection_verified=False,
        boundary_verified_onchain_last=False,
        lp_event_count=None, unknown_event_count=None,
        sol_vault=SOL_VAULT, token_vault=TOK_VAULT,
        evidence_refs=["sigboundary", JOB_POOL])


def _mint_info(*, supply=1_000_000_000_000):
    return {
        "supply": supply,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": None,
        "freeze_authority": None,
        "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def _largest_accounts(*, accounts=None):
    if accounts is None:
        accounts = [
            {"address": TOK_VAULT, "amount": 264_092_760_000,
             "decimals": 6, "ui_amount": 264_092.76},
            {"address": "HolderAddr2222222222222222222222222222222",
             "amount": 100_000_000_000, "decimals": 6,
             "ui_amount": 100_000.0},
        ]
    return {"slot": 462590060, "accounts": accounts}


def _report(*, solana_mint=None, largest_accounts=None, observations=None):
    return build_report(
        resolution=_resolution(),
        market_summaries=[],
        observations=list(observations or [_observation()]),
        evidence_entries=[], errors=[],
        solana_mint=solana_mint,
        largest_accounts=largest_accounts,
    )


def _markdown_finding_labels(report):
    lines = report.markdown.splitlines()
    start = lines.index("## 6. Findings")
    labels = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            labels.append(line[2:].split(" — ", 1)[0])
    return labels


def _check_no_forbidden(report, *, where):
    text = report.markdown + json.dumps(report.data, default=str)
    for banned in FORBIDDEN_STRINGS:
        assert banned not in text, f"{where}: forbidden claim {banned!r}"
    for banned in FORBIDDEN_VERDICTS:
        assert banned not in report.verdict, (
            f"{where}: verdict claims risk tier {banned!r}")


# -- the genuinely new data: top-20 accounts -------------------------------

def test_largest_accounts_render_with_shares_and_vault_label():
    """§1/§5 list the accounts with shares; the measured pool's
    token vault is labelled, not presented as a human holder."""
    report = _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
    )
    # §1 summary: 264,092,760,000 / 1,000,000,000 raw = 26.41%.
    assert "Largest token accounts" in report.markdown
    assert "26.41% of supply" in report.markdown
    # §5 rows: raw units + share, vault labelled.
    assert "264,092,760,000 raw units (26.41% of supply)" in report.markdown
    assert "pool vault of the measured pool" in report.markdown
    assert "100,000,000,000 raw units (10.00% of supply)" in report.markdown
    # Together: 36.41% of supply.
    assert "Together, the 2 largest token accounts hold 36.41% of supply" in report.markdown
    # JSON record carries the normalized accounts.
    data = report.data["largest_accounts"]
    assert data["accounts_returned"] == 2
    assert data["total_share_of_supply_pct"] == 36.4093
    assert data["accounts"][0]["share_of_supply_pct"] == 26.4093
    assert data["accounts"][0]["is_pool_vault"] is True
    assert data["accounts"][0]["vault_label"] is not None
    assert data["accounts"][1]["is_pool_vault"] is False
    assert data["accounts"][1]["vault_label"] is None
    _check_no_forbidden(report, where="largest accounts")


def test_vault_caveat_present_wherever_accounts_are_shown():
    """The vault-account caveat is in §5 and in the §6 finding's
    limitation — the list is never shown without it."""
    report = _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
    )
    assert LARGEST_ACCOUNTS_CAVEAT in report.markdown
    assert "includes pool vaults" in report.markdown
    assert "unrecognised pool vaults may remain" in report.markdown
    finding = next(
        f for f in report.data["findings"]
        if f["subject"] == "largest token accounts (Solana RPC)"
    )
    assert "pool vaults" in finding["limitation"]
    assert "no holder count" in finding["limitation"]


def test_largest_accounts_finding_agrees_markdown_and_structured():
    """The §6 finding and the structured finding agree in count,
    label and order — the new finding sits after the mint finding
    and before the pool-set finding."""
    report = _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
    )
    labels = _markdown_finding_labels(report)
    assert labels == [f["label"] for f in report.data["findings"]]
    subjects = [f["subject"] for f in report.data["findings"]]
    assert subjects.index("on-chain mint (Solana RPC)") < subjects.index(
        "largest token accounts (Solana RPC)"
    ) < subjects.index("pool set")
    finding = report.data["findings"][
        subjects.index("largest token accounts (Solana RPC)")
    ]
    assert finding["label"] == "OBSERVED"
    assert "36.41% of supply" in finding["text"]
    assert finding["evidence_refs"] == [
        "Solana RPC getTokenLargestAccounts for this mint"
    ]


def test_holder_count_stays_unknown_with_reason():
    """The top-20 read lists accounts, not a holder count — §7
    says so, and §9 names the blocker (no holder-census lookup
    ran in this check). No holder count is ever invented."""
    report = _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
    )
    assert "Holder count is UNKNOWN" in report.markdown
    assert "not how many holders exist" in report.markdown
    assert "No holder-census lookup ran in this check" in (
        report.markdown
    )
    assert "holder_count" not in json.dumps(report.data["largest_accounts"])
    _check_no_forbidden(report, where="holder count unknown")


def test_supply_and_authorities_reuse_existing_mint_path():
    """Supply / mint / freeze authority come from the existing
    get_mint_info path — the report already surfaced them, and
    Route 1 adds no second mint read."""
    report = _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
    )
    # §1 + §5 + §6 already carry the mint facts (pre-existing).
    assert "supply 1,000,000,000,000 raw units" in report.markdown
    assert "mint authority disabled (none)" in report.markdown
    assert "freeze authority disabled (none)" in report.markdown
    assert report.data["solana_mint"]["supply"] == 1_000_000_000_000
    # The largest-accounts read adds no mint fact of its own.
    assert "mint_authority" not in report.data["largest_accounts"]


def test_largest_accounts_lookup_failure_is_unknown_not_crash():
    """A failed lookup is UNKNOWN in §1/§5/§6/§7 — no account
    list, no shares, no crash."""
    report = _report(
        solana_mint=_mint_info(),
        largest_accounts={"error": "Largest token accounts lookup failed"},
    )
    assert "FAILED — Largest token accounts lookup failed" in report.markdown
    assert "largest token accounts" in report.markdown.lower()
    finding = next(
        f for f in report.data["findings"]
        if f["subject"] == "largest token accounts (Solana RPC)"
    )
    assert finding["label"] == "UNKNOWN"
    assert "No account list is reported" in finding["text"]
    assert report.data["largest_accounts"] == {
        "error": "Largest token accounts lookup failed"
    }
    assert "Largest token accounts are UNKNOWN" in report.markdown
    _check_no_forbidden(report, where="largest accounts failure")


def test_no_largest_accounts_lookup_adds_no_finding():
    """When no lookup ran (old client, no method), the report
    adds no largest-accounts finding — but §7 still states the
    gap instead of staying silent about holders."""
    report = _report(solana_mint=_mint_info(), largest_accounts=None)
    subjects = [f["subject"] for f in report.data["findings"]]
    assert "largest token accounts (Solana RPC)" not in subjects
    assert report.data["largest_accounts"] is None
    assert "Largest token accounts were not retrieved" in report.markdown
    assert "who holds the token is UNKNOWN" in report.markdown


def test_shares_unknown_when_supply_unknown():
    """Without a known supply, amounts render but shares do not
    — a share without a supply would be invented."""
    report = _report(
        solana_mint={"error": "Solana mint account was not established"},
        largest_accounts=_largest_accounts(),
    )
    assert "share of supply UNKNOWN (supply unknown)" in report.markdown
    assert "supply is unknown, so shares of supply are not shown" in (
        report.markdown
    )
    data = report.data["largest_accounts"]
    assert data["supply_known"] is False
    assert data["total_share_of_supply_pct"] is None
    assert data["accounts"][0]["share_of_supply_pct"] is None


def test_degraded_pool_fact_vaults_are_labelled():
    """In degraded mode the on-chain pool facts' vaults are
    labelled from solana_pool_facts, not only Route C vaults."""
    report = build_report(
        resolution=_resolution(),
        market_summaries=[], observations=[],
        evidence_entries=[], errors=[],
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(accounts=[
            {"address": "DegradedVault1111111111111111111111111",
             "amount": 500_000_000_000, "decimals": 6,
             "ui_amount": 500_000.0},
        ]),
        solana_pool_facts=[{
            "address": JOB_POOL, "dex": "pumpswap",
            "base_vault": "DegradedVault1111111111111111111111111",
            "quote_vault": "QuoteVault111111111111111111111111111",
            "vault_balances_verified": True,
            "base_vault_amount_raw": 500_000_000_000,
            "quote_vault_amount_raw": 123,
            "vault_balances_observed_at": "2026-12-07T17:00:00Z",
        }],
    )
    assert "pool vault of pool" in report.markdown
    assert report.data["largest_accounts"]["accounts"][0][
        "is_pool_vault"
    ] is True
