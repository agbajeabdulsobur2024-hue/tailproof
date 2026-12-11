"""Vault-concentration ruling tests (founder, 11 Dec 2026).

Labelled pool vaults are infrastructure holding other people's
liquidity, not holders controlling supply: they stay labelled and
visible in the census but come out of the top-10 concentration
figure, which is over non-vault holders only, with the exclusion
and vault share stated where the figure is shown. A discovered
pool's vault is a pool vault regardless of quote asset (the xmas
XMAS / AMZNx PumpSwap case). Thresholds unchanged.

Synthetic records prove the code runs; they are not historical
validation.
"""

from __future__ import annotations

import copy

from tailproof.adversarial import build_adversarial_review
from tailproof.report import (
    _concentration_figures,
    _normalize_holder_census,
    conclusion_from_report_data,
    serve_time_concentration_view,
    stored_conclusion_superseded,
)

SUPPLY = 1_000_000


def _fact(fact_id, classification):
    return {
        "id": fact_id,
        "subject": fact_id,
        "classification": classification,
        "value": "test",
        "address": None,
        "evidence": "test",
        "observed_at_utc": "2026-12-11T00:00:00Z",
        "means": "test",
        "does_not_establish": "test",
    }


def _entry(owner, pct, *, vault=False, accounts=None):
    return {
        "owner": owner,
        "amount_raw": int(SUPPLY * pct / 100),
        "share_of_supply_pct": pct,
        "account_addresses": accounts or [f"{owner}Acct"],
        "is_pool_vault": vault,
        "vault_label": (
            f"pool vault of the measured pool `{owner}`" if vault else None
        ),
    }


def _record(distribution, *, pools=None, largest=None, mint_authority=None):
    return {
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "No pool was measured.",
        "identity": {
            "name": "Test",
            "symbol": "TEST",
            "confidence": "HIGH",
            "pools": pools or [],
        },
        "solana_mint": {
            "mint_authority": mint_authority,
            "freeze_authority": None,
            "supply": SUPPLY,
            "decimals": 6,
        },
        "holder_census": {
            "status": "complete",
            "holder_count": len(distribution),
            "supply_raw": SUPPLY,
            "supply_known": True,
            "supply_match": True,
            "observed_at_utc": "2026-12-11T00:00:00Z",
            "top_10_share_pct": round(
                sum(e["share_of_supply_pct"] for e in distribution[:10]), 4
            ),
            "top_25_share_pct": 100.0,
            "top_50_share_pct": 100.0,
            "top_100_share_pct": 100.0,
            "distribution": distribution,
        },
        "largest_accounts": largest or {"accounts": []},
        "risk_facts": [
            _fact("largest_accounts", "OBSERVED"),
            _fact("mint_authority", "VERIFIED"),
            _fact("freeze_authority", "VERIFIED"),
            _fact("liquidity_lock", "UNKNOWN"),
            _fact("deployer_share", "UNKNOWN"),
        ],
    }


def _severity(conclusion, prefix):
    return [
        item for item in conclusion["severity"]
        if item["finding"].startswith(prefix)
    ]


def test_vault_excluded_top10_beavember_shape():
    """99.97% in one labelled vault: top-10 non-vault is the small
    remainder, Noting, with exclusion and vault share stated; no
    Significant concentration manufactures a row-5 lean."""
    distribution = [_entry("PoolVaultOwner", 99.97, vault=True)] + [
        _entry(f"Holder{i}", 0.01) for i in range(3)
    ]
    conclusion = conclusion_from_report_data(_record(distribution))
    top10 = _severity(conclusion, "Top-10 non-vault holders")
    assert len(top10) == 1
    assert top10[0]["finding"] == (
        "Top-10 non-vault holders hold 0.03% of supply"
    )
    assert top10[0]["severity_class"] == "Noting"
    assert conclusion["assessment"] == "Inconclusive"
    assert conclusion["direction"] == "away_from_identified_risk"


def test_vault_excluded_top10_text_states_exclusion_and_share():
    distribution = [_entry("PoolVaultOwner", 93.58, vault=True)] + [
        _entry(f"Holder{i}", 0.5) for i in range(10)
    ]
    record = _record(distribution)
    figures = _concentration_figures(record)
    assert figures["top_10_non_vault_share_pct"] == 5.0
    assert figures["pool_vault_share_pct"] == 93.58
    assert figures["labelled_pool_vault_owner_count"] == 1
    conclusion = conclusion_from_report_data(record)
    # The finding text (via summary/why-caution path is indirect;
    # check the derivation text through severity evidence + the
    # adversarial finding, which states the same figure).
    review = build_adversarial_review(
        {**record, "conclusion": conclusion}
    )
    concentration = next(
        c for c in review["challenges"] if c["id"] == "concentration"
    )
    assert "Top-10 non-vault holders hold 5.00%" in (
        concentration["finding"]
    )
    assert "93.58%" in concentration["finding"]
    assert "excluded" in concentration["finding"]


def test_mixed_vault_and_holders_threshold_unchanged():
    """Non-vault top-10 at/above 25% is still Significant."""
    distribution = [_entry("PoolVaultOwner", 50.0, vault=True)] + [
        _entry(f"Holder{i}", 3.0) for i in range(10)
    ]
    conclusion = conclusion_from_report_data(_record(distribution))
    top10 = _severity(conclusion, "Top-10 non-vault holders")[0]
    assert top10["finding"] == (
        "Top-10 non-vault holders hold 30.00% of supply"
    )
    assert top10["severity_class"] == "Significant"


def test_all_vault_top10():
    distribution = [
        _entry(f"Vault{i}", 10.0, vault=True) for i in range(10)
    ]
    conclusion = conclusion_from_report_data(_record(distribution))
    top10 = _severity(conclusion, "Top-10 non-vault holders")[0]
    assert top10["finding"] == (
        "Top-10 non-vault holders hold 0.00% of supply"
    )
    assert top10["severity_class"] == "Noting"


def test_unlabelled_vault_owner_is_discovered_pool_non_sol_quote():
    """xmas shape: the largest owner's account belongs to the
    discovered PumpSwap pool itself (non-SOL quote, unlabelled).
    It is a pool vault: excluded from top-10 and never named the
    largest non-vault account."""
    pool = "CmNhPoolAddress"
    distribution = [
        _entry(pool, 5.46, accounts=["VaultTokenAcct"]),
        _entry("HolderA", 1.55, accounts=["HolderAAcct"]),
        _entry("HolderB", 1.29, accounts=["HolderBAcct"]),
    ]
    largest = {
        "accounts": [
            {
                "address": "VaultTokenAcct",
                "amount_raw": 54600,
                "share_of_supply_pct": 5.46,
                "is_pool_vault": False,
                "vault_label": None,
            },
            {
                "address": "HolderAAcct",
                "amount_raw": 15500,
                "share_of_supply_pct": 1.55,
                "is_pool_vault": False,
                "vault_label": None,
            },
        ]
    }
    record = _record(
        distribution,
        pools=[{
            "address": pool,
            "name": "XMAS / AMZNx",
            "quote_is_wsol": False,
        }],
        largest=largest,
    )
    conclusion = conclusion_from_report_data(record)
    largest_finding = _severity(
        conclusion, "Largest non-vault account"
    )[0]
    assert largest_finding["finding"] == (
        "Largest non-vault account holds 1.55% of supply"
    )
    assert largest_finding["severity_class"] == "Noting"
    top10 = _severity(conclusion, "Top-10 non-vault holders")[0]
    assert top10["finding"] == (
        "Top-10 non-vault holders hold 2.84% of supply"
    )
    # Serve-time view labels it, stored record untouched.
    view = serve_time_concentration_view(record)
    entry = view["holder_census"]["distribution"][0]
    assert entry["is_pool_vault"] is True
    assert "pool vault of discovered pool" in entry["vault_label"]
    assert view["holder_census"]["top_10_non_vault_share_pct"] == 2.84
    assert view["holder_census"]["pool_vault_share_pct"] == 5.46
    account = view["largest_accounts"]["accounts"][0]
    assert account["is_pool_vault"] is True
    assert record["holder_census"]["distribution"][0][
        "is_pool_vault"
    ] is False


def test_census_normalization_labels_pool_owner_and_fields():
    census = _normalize_holder_census(
        {
            "status": "complete",
            "holder_count": 3,
            "supply": SUPPLY,
            "top_owners": [
                {
                    "owner": "PoolOwner",
                    "amount_raw": 900_000,
                    "account_addresses": ["VaultAcct"],
                },
                {
                    "owner": "HolderA",
                    "amount_raw": 60_000,
                    "account_addresses": ["HolderAAcct"],
                },
                {
                    "owner": "HolderB",
                    "amount_raw": 40_000,
                    "account_addresses": ["HolderBAcct"],
                },
            ],
        },
        supply=SUPPLY,
        known_vaults={},
        observed_at="2026-12-11T00:00:00Z",
        known_pool_owners={"PoolOwner"},
    )
    assert census["distribution"][0]["is_pool_vault"] is True
    assert census["top_10_share_pct"] == 100.0  # census unchanged
    assert census["top_10_non_vault_share_pct"] == 10.0
    assert census["pool_vault_share_pct"] == 90.0
    assert census["labelled_pool_vault_owner_count"] == 1


def test_elevated_risk_wording_and_stance_basis():
    """Row 2: meaning/reasons must not contradict Elevated risk,
    and the stance basis names the corroborating concentration."""
    distribution = [_entry(f"Holder{i}", 4.0) for i in range(10)]
    largest = {
        "accounts": [{
            "address": "Holder0Acct",
            "amount_raw": 40000,
            "share_of_supply_pct": 4.0,
            "is_pool_vault": False,
            "vault_label": None,
        }]
    }
    record = _record(
        distribution, largest=largest, mint_authority="Auth111"
    )
    conclusion = conclusion_from_report_data(record)
    assert conclusion["assessment"] == "Elevated risk"
    assert "a reliable overall assessment" not in (
        conclusion["meaning"]["not_established"]
    )
    assert "a reliable overall assessment" not in (
        conclusion["unresolved"]
    )
    titles = [r["title"] for r in conclusion["reasons"]]
    assert "Insufficient evidence" not in titles
    assert "Liquidity evidence is incomplete" in titles
    assert "based on Mint authority present, Top-10 non-vault" in (
        conclusion["stance"]
    )


def test_flow_limitation_in_severity_and_summary():
    distribution = [_entry(f"Holder{i}", 1.0) for i in range(10)]
    record = _record(distribution)
    record["underused_evidence"] = {
        "top_trader_flow": {
            "status": "complete",
            "trader_count": 10,
            "outflow_only": [
                {"address": "T1", "sell_usd": "15000"},
                {"address": "T2", "sell_usd": "9050.10"},
            ],
        }
    }
    record["risk_facts"].append(_fact("top_trader_flow", "OBSERVED"))
    conclusion = conclusion_from_report_data(record)
    flow = _severity(conclusion, "Outflow-only flow")[0]
    assert "no time window" in flow["finding"]
    assert flow["severity_class"] == "Significant"
    assert "no time window" in conclusion["summary"]


def test_stored_conclusion_superseded_detection():
    distribution = [_entry("PoolVaultOwner", 99.97, vault=True)] + [
        _entry(f"Holder{i}", 0.01) for i in range(3)
    ]
    record = _record(distribution)
    current = conclusion_from_report_data(record)
    record["conclusion"] = copy.deepcopy(current)
    assert stored_conclusion_superseded(record) is False
    # Old vault-inclusive stored conclusion is superseded.
    old = copy.deepcopy(current)
    old["severity"] = [{
        "finding": "Top-10 holders hold 100.00% of supply",
        "severity_class": "Significant",
        "evidence_refs": [],
    }]
    old["direction"] = "not_established"
    record["conclusion"] = old
    assert stored_conclusion_superseded(record) is True
