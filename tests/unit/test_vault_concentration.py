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
    serve_time_markdown_view,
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


def test_truncated_distribution_fallback_as_recorded_not_significant():
    """D1: a truncated distribution (100 listed, fewer than 10
    non-vault, more holders beyond) cannot prove the
    vault-excluded figure. The vault-inclusive stored figure
    stays visible, honestly titled as recorded, and never
    manufactures Significant however large it is."""
    distribution = [
        _entry(f"Vault{i}", 1.0, vault=True) for i in range(95)
    ] + [_entry(f"Holder{i}", 0.1) for i in range(5)]
    record = _record(distribution)
    record["holder_census"]["holder_count"] = 500
    assert _concentration_figures(record) is None
    conclusion = conclusion_from_report_data(record)
    assert not _severity(conclusion, "Top-10 non-vault holders")
    fallback = _severity(conclusion, "Top-10 holders hold")
    assert len(fallback) == 1
    assert fallback[0]["finding"] == (
        "Top-10 holders hold 10.00% of supply as recorded "
        "(labelled pool vaults not excluded)"
    )
    assert fallback[0]["severity_class"] == "Noting"
    # Even a stored figure above the 25% threshold is Noting.
    record["holder_census"]["top_10_share_pct"] = 99.18
    conclusion = conclusion_from_report_data(record)
    fallback = _severity(conclusion, "Top-10 holders hold")[0]
    assert "99.18%" in fallback["finding"]
    assert fallback["severity_class"] == "Noting"
    assert not [
        item for item in conclusion["severity"]
        if item["severity_class"] == "Significant"
        and "Top-10" in item["finding"]
    ]
    # The adversarial finding is titled the same honest way.
    review = build_adversarial_review(
        {**record, "conclusion": conclusion}
    )
    concentration = next(
        c for c in review["challenges"] if c["id"] == "concentration"
    )
    assert concentration["finding"].startswith(
        "Top-10 holders hold 99.18% of supply as recorded "
        "(labelled pool vaults not excluded)"
    )


def test_no_distribution_fallback_as_recorded_not_significant():
    """D1, older/synthetic shape: no distribution at all."""
    record = _record([_entry("Holder0", 1.0)])
    record["holder_census"]["distribution"] = []
    record["holder_census"]["holder_count"] = 500
    record["holder_census"]["top_10_share_pct"] = 100.0
    conclusion = conclusion_from_report_data(record)
    fallback = _severity(conclusion, "Top-10 holders hold")[0]
    assert fallback["finding"] == (
        "Top-10 holders hold 100.00% of supply as recorded "
        "(labelled pool vaults not excluded)"
    )
    assert fallback["severity_class"] == "Noting"


def test_serve_view_corrects_risk_fact_and_markdown_copy_on_write():
    """D2: a stored record built before the ruling serves a
    largest_accounts fact and Markdown carrying the
    vault-excluded sentence/finding beside the census
    distribution, mirroring fresh-build wording; the stored
    record is untouched and re-serving is idempotent."""
    distribution = [_entry("PoolVaultOwner", 99.97, vault=True)] + [
        _entry(f"Holder{i}", 0.01) for i in range(3)
    ]
    record = _record(distribution)
    record["risk_facts"][0]["means"] = (
        "The 20 largest token accounts hold 100.00% of the "
        "supply between them. The full distribution: the top "
        "10 holders hold 100.00% of supply, top 25 100.00%, "
        "top 50 100.00%, top 100 100.00%, and the remaining "
        "0 holders hold 0.00%."
    )
    markdown = "\n".join([
        "- Distribution of supply (holder census): the top 10 "
        "holders hold 100.00% of supply, top 25 100.00%, top "
        "50 100.00%, top 100 100.00%, and the remaining 0 "
        "holders hold 0.00% (the long tail).",
        "- What this means: The full distribution: the top 10 "
        "holders hold 100.00% of supply.",
        "- Finding: Top-10 holders hold 100.00% of supply "
        "across 4 holders (completed census, observed "
        "2026-12-11T00:00:00Z).",
    ])
    stored = copy.deepcopy(record)
    view = serve_time_concentration_view(record)
    served_markdown = serve_time_markdown_view(markdown, view)
    assert record == stored
    fact = view["risk_facts"][0]
    assert "top 10 non-vault holders hold 0.03% of supply" in (
        fact["means"]
    )
    assert "labelled pool vaults in the census distribution "
    "hold 99.97% of supply" in fact["means"]
    assert served_markdown.count(
        "Concentration excluding labelled pool vaults: the "
        "top 10 non-vault holders hold 0.03% of supply"
    ) == 2
    assert (
        "- Finding: Top-10 non-vault holders hold 0.03% of "
        "supply across 4 holders" in served_markdown
    )
    assert "Top-10 holders hold 100.00%" not in served_markdown
    # Idempotent: serving the served view changes nothing.
    assert serve_time_concentration_view(view) == view
    assert serve_time_markdown_view(served_markdown, view) == (
        served_markdown
    )


def test_serve_markdown_unprovable_finding_as_recorded():
    """D1/D2: truncated distribution — the Markdown finding
    line is restated as recorded, with no vault-excluded
    sentence manufactured."""
    distribution = [
        _entry(f"Vault{i}", 1.0, vault=True) for i in range(95)
    ] + [_entry(f"Holder{i}", 0.1) for i in range(5)]
    record = _record(distribution)
    record["holder_census"]["holder_count"] = 500
    markdown = (
        "- Finding: Top-10 holders hold 10.00% of supply "
        "across 500 holders (completed census, observed "
        "2026-12-11T00:00:00Z)."
    )
    served = serve_time_markdown_view(markdown, record)
    assert served.startswith(
        "- Finding: Top-10 holders hold 10.00% of supply as "
        "recorded (labelled pool vaults not excluded)"
    )
    assert "non-vault holders hold" not in served
