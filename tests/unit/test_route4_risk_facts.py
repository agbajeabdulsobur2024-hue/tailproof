"""Tests for Route 4 — the §10 risk-relevant facts section in the
report — SYNTHETIC fixtures only. These prove the section is facts
with evidence, never a verdict; they are NOT historical validation.

Covered: all eighteen facts present, each with value + evidence +
observation time + classification + a plain-language "means" line
and a "does not establish" line, in Markdown and in JSON from the
same list; authorities and supply VERIFIED from the existing mint
read; largest accounts OBSERVED with the vault caveat; pool
concentration OBSERVED from the boundary measurement + market
summary; LP events classified as the observation is; the
deployer / creator and creator-holding facts UNKNOWN when no
creator lookup ran (their VERIFIED / OBSERVED states are covered
in test_deployer_creator_fact.py); liquidity lock, deployer
share, holder count and originality stay UNKNOWN with their
reasons; failure paths degrade to UNKNOWN, never a crash; no
forbidden risk-tier / score / trade-recommendation language
anywhere in the section; the verdict is unchanged; the §9
identity next step (restored from a dead branch) fires when
identity is LOW.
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
MINT_AUTH = "MintAuth1111111111111111111111111111111111"
FREEZE_AUTH = "FreezeAuth11111111111111111111111111111111"

# Phrases the section must never contain (case-insensitive): the
# report's forbidden verdicts, plus score/tier/severity language
# and any trade-recommendation wording. "hold" is deliberately NOT
# in this list — "together they hold X% of supply" is Route 1's
# established share phrasing, not a recommendation.
FORBIDDEN_SECTION_STRINGS = (
    "risk_score", "risk score", "safety score", "risk tier",
    "lower concern", "caution", "high risk", "severity",
    "safe", "scam", "buy", "sell", "avoid", "recommend",
    "watch out", "top holders",
)

EXPECTED_FACT_IDS = (
    "mint_authority",
    "freeze_authority",
    "total_supply",
    "largest_accounts",
    "pool_concentration",
    "lp_events",
    "liquidity_lock",
    "deployer_share",
    "deployer_creator",
    "creator_holding",
    "holder_count",
    "pool_list_completeness",
    "transfer_trace",
    "originality",
    "token_extensions",
    "top_trader_flow",
    "dev_holding",
    "wash_tape",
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


def _market(*, pool=JOB_POOL, volume="53796.66", complete=False,
            trades=999):
    from decimal import Decimal
    return MarketSummary(
        pool=pool, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13",
        trade_count=trades, volume_usd=Decimal(volume),
        volume_complete=complete, volume_data_quality="ok",
        pages_fetched=10, current_price_usd="0.001",
        current_fdv_usd="100000", current_reserve_in_usd="50000",
        current_as_of="CURRENT (pool state at check time, not history)",
        error=None)


def _observation(*, classification="APPROXIMATE", walk_complete=False,
                 lp_events=None, unknown_events=None, error=None):
    return LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification=classification,
        classification_reasons=["intervening_activity_unchecked"],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=walk_complete, deposit_detection_verified=False,
        boundary_verified_onchain_last=False,
        lp_event_count=lp_events, unknown_event_count=unknown_events,
        sol_vault=SOL_VAULT, token_vault=TOK_VAULT,
        error=error,
        evidence_refs=["sigboundary", JOB_POOL])


def _mint_info(*, supply=1_000_000_000_000, mint_authority=None,
               freeze_authority=None):
    return {
        "supply": supply,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": mint_authority,
        "freeze_authority": freeze_authority,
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


def _report(*, solana_mint=None, largest_accounts=None, observations=None,
            market_summaries=None, resolution=None):
    return build_report(
        resolution=resolution if resolution is not None else _resolution(),
        market_summaries=list(market_summaries or []),
        observations=list(
            observations if observations is not None else [_observation()]
        ),
        evidence_entries=[], errors=[],
        solana_mint=solana_mint,
        largest_accounts=largest_accounts,
    )


def _full_report():
    """A report with every Route 1 read present and an EXACT
    measurement with a clean walk — the richest §10."""
    return _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
        observations=[_observation(
            classification="EXACT", walk_complete=True,
            lp_events=0, unknown_events=0,
        )],
        market_summaries=[_market()],
    )


def _section_10(report):
    """The §10 Markdown slice (up to §11; §11/§12 follow it
    before the attribution footer, and §12's required wording —
    surviving a challenge never means safe — is outside this
    section's forbidden-language scope)."""
    text = report.markdown
    start = text.index("## 10. Risk-relevant facts")
    end = text.index("## 11. Source disagreements", start)
    return text[start:end]


def _fact(report, fact_id):
    return next(
        f for f in report.data["risk_facts"] if f["id"] == fact_id
    )


def _check_no_forbidden_in_section(report, *, where):
    text = _section_10(report).lower()
    text += json.dumps(report.data["risk_facts"], default=str).lower()
    for banned in FORBIDDEN_SECTION_STRINGS:
        assert banned not in text, f"{where}: forbidden phrase {banned!r}"
    for banned in FORBIDDEN_VERDICTS:
        assert banned.lower() not in text, (
            f"{where}: forbidden verdict {banned!r}")
    assert "risk score" not in text


# -- section shape ----------------------------------------------------------

def test_section_present_with_all_ten_facts():
    """§10 exists with all eighteen facts, each carrying value +
    evidence + observation time + classification + both
    plain-language lines, in Markdown and in JSON."""
    report = _full_report()
    assert "## 10. Risk-relevant facts" in report.markdown
    assert "10. Risk-relevant facts" in report.data["sections"]
    facts = report.data["risk_facts"]
    assert [f["id"] for f in facts] == list(EXPECTED_FACT_IDS)
    section = _section_10(report)
    for fact in facts:
        assert fact["classification"] in (
            "VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN")
        for key in ("value", "evidence", "observed_at_utc", "means",
                    "does_not_establish"):
            assert fact[key], f"{fact['id']}: {key} must not be empty"
        assert fact["observed_at_utc"].endswith("Z")
        assert f"### {fact['subject']}" in section
        assert f"Classification: **{fact['classification']}**" in section
        assert fact["means"] in section
        assert fact["does_not_establish"] in section
    assert "draws no risk conclusion" in section


def test_verdict_unchanged_by_section():
    """§10 adds facts only: the verdict line is exactly the
    frozen wording on an all-EXACT report, and INSUFFICIENT
    EVIDENCE otherwise."""
    assert _full_report().verdict == (
        "Checks run as described below; no risk conclusion is drawn.")
    assert _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
    ).verdict == "INSUFFICIENT EVIDENCE"


# -- the VERIFIED / OBSERVED facts ------------------------------------------

def test_authorities_verified_when_disabled():
    """Renounced authorities are VERIFIED facts with the plain
    meaning stated."""
    report = _full_report()
    for fact_id, means in (
        ("mint_authority",
         "No new tokens can be created through a mint authority"),
        ("freeze_authority",
         "Token accounts cannot be frozen through a freeze authority"),
    ):
        fact = _fact(report, fact_id)
        assert fact["classification"] == "VERIFIED"
        assert fact["value"] == "disabled (none)"
        assert fact["address"] is None
        assert means in fact["means"]
        assert "Solana RPC `getAccountInfo`" in fact["evidence"]
        assert "who holds the authority" in fact["does_not_establish"]
    _check_no_forbidden_in_section(report, where="authorities disabled")


def test_authorities_verified_when_present_carry_the_pubkey():
    """A present authority is VERIFIED as present, with the
    pubkey carried as the fact's address (not invented)."""
    report = _report(
        solana_mint=_mint_info(
            mint_authority=MINT_AUTH, freeze_authority=FREEZE_AUTH),
        largest_accounts=_largest_accounts(),
    )
    mint_fact = _fact(report, "mint_authority")
    assert mint_fact["classification"] == "VERIFIED"
    assert mint_fact["value"] == "present"
    assert mint_fact["address"] == MINT_AUTH
    assert MINT_AUTH in _section_10(report)
    assert "can create new tokens" in mint_fact["means"]
    freeze_fact = _fact(report, "freeze_authority")
    assert freeze_fact["address"] == FREEZE_AUTH
    assert "can freeze token accounts" in freeze_fact["means"]


def test_supply_verified_from_mint_read():
    """Total supply + decimals are VERIFIED from the same mint
    read — no second data path."""
    report = _full_report()
    fact = _fact(report, "total_supply")
    assert fact["classification"] == "VERIFIED"
    assert fact["value"] == "1,000,000,000,000 raw units (6 decimals)"
    assert "total number of tokens recorded on-chain" in fact["means"]
    assert "how the supply is distributed" in fact["does_not_establish"]


def test_largest_accounts_observed_with_shares_and_caveat():
    """The largest-accounts fact is OBSERVED, with shares, and
    its does-not-establish line is the Route 1 vault caveat
    verbatim — the list is never shown without it."""
    report = _full_report()
    fact = _fact(report, "largest_accounts")
    assert fact["classification"] == "OBSERVED"
    assert "36.41% of supply" in fact["value"]
    assert "26.41% of supply" in fact["value"]
    assert "36.41% of the supply between them" in fact["means"]
    assert fact["does_not_establish"] == LARGEST_ACCOUNTS_CAVEAT
    assert "getTokenLargestAccounts" in fact["evidence"]
    _check_no_forbidden_in_section(report, where="largest accounts")


def test_pool_concentration_observed_with_market():
    """Pool concentration is OBSERVED: boundary liquidity +
    trade count/volume from the market summary, with the
    boundary (not now) limit stated."""
    report = _full_report()
    fact = _fact(report, "pool_concentration")
    assert fact["classification"] == "OBSERVED"
    assert "$131,333.00" in fact["value"]
    assert "(EXACT)" in fact["value"]
    assert "999 trades, $53,796.66 (PARTIAL lower bound)" in fact["value"]
    assert "held $131,333.00 of liquidity" in fact["means"]
    assert "999 trades totalling $53,796.66" in fact["means"]
    assert "not the liquidity now" in fact["does_not_establish"]
    assert "Boundary transaction `sigboundary`" in fact["evidence"]


def test_lp_events_classification_follows_observation():
    """LP events carry the observation's own classification:
    VERIFIED when the measurement is EXACT with a clean walk,
    OBSERVED otherwise — and the 0/0 meaning line is the
    report's own wording."""
    exact = _full_report()
    fact = _fact(exact, "lp_events")
    assert fact["classification"] == "VERIFIED"
    assert "LP events: 0; unknown events: 0" in fact["value"]
    assert "Nothing was found that would change the boundary balance" \
        in fact["means"]
    assert "only the window (boundary, T]" in fact["does_not_establish"]

    approx = _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
        observations=[_observation(
            classification="APPROXIMATE", walk_complete=True,
            lp_events=2, unknown_events=1,
        )],
        market_summaries=[_market()],
    )
    fact = _fact(approx, "lp_events")
    assert fact["classification"] == "OBSERVED"
    assert "LP events: 2; unknown events: 1" in fact["value"]
    assert "2 LP event(s) and 1 unknown event(s) were found" in fact["means"]


# -- the UNKNOWN facts ------------------------------------------------------

def test_unknown_facts_stay_unknown_with_reasons():
    """Liquidity lock, deployer share, holder count and
    originality are UNKNOWN with their reasons on a full
    report — never guessed, never VERIFIED."""
    report = _full_report()
    lock = _fact(report, "liquidity_lock")
    assert lock["classification"] == "UNKNOWN"
    assert "no liquidity-lock check runs in this check" in lock["evidence"]
    assert "burned or locked" in lock["means"]
    assert "separate investigation per program" in (
        lock["does_not_establish"])

    deployer = _fact(report, "deployer_share")
    assert deployer["classification"] == "UNKNOWN"
    assert "no deployer-share source is wired" in deployer["evidence"]
    assert "has not been identified" in deployer["does_not_establish"]

    holders = _fact(report, "holder_count")
    assert holders["classification"] == "UNKNOWN"
    assert "not how many holders exist" in holders["does_not_establish"]
    assert "no holder-census lookup ran in this check" in (
        holders["does_not_establish"])

    originality = _fact(report, "originality")
    assert originality["classification"] == "UNKNOWN"
    assert "do not establish whether this mint is the original" in (
        originality["means"])
    assert "does not distinguish originals from copycats" in (
        originality["does_not_establish"])
    _check_no_forbidden_in_section(report, where="unknown facts")


def test_failure_paths_degrade_to_unknown_not_crash():
    """A failed mint lookup, a failed largest-accounts lookup,
    and no measurement at all each degrade their facts to
    UNKNOWN with a reason — no crash, no invented value."""
    failed = _report(
        solana_mint={"error": "Solana mint account was not established"},
        largest_accounts={"error": "Largest token accounts lookup failed"},
        observations=[_observation(error="boom")],
    )
    assert _fact(failed, "mint_authority")["classification"] == "UNKNOWN"
    assert "lookup failed" in _fact(failed, "mint_authority")["value"]
    assert _fact(failed, "freeze_authority")["classification"] == "UNKNOWN"
    assert _fact(failed, "total_supply")["classification"] == "UNKNOWN"
    assert _fact(failed, "largest_accounts")["classification"] == "UNKNOWN"
    assert "lookup failed" in _fact(failed, "largest_accounts")["value"]
    assert _fact(failed, "pool_concentration")["classification"] == "UNKNOWN"
    assert "no pool was measured" in _fact(failed, "pool_concentration")["value"]
    assert _fact(failed, "lp_events")["classification"] == "UNKNOWN"
    assert _fact(failed, "liquidity_lock")["classification"] == "UNKNOWN"
    _check_no_forbidden_in_section(failed, where="failure paths")

    never_ran = _report(
        solana_mint=None, largest_accounts=None, observations=[],
    )
    assert _fact(never_ran, "mint_authority")["classification"] == "UNKNOWN"
    assert "no mint lookup ran" in _fact(never_ran, "mint_authority")["value"]
    assert _fact(never_ran, "largest_accounts")["classification"] == "UNKNOWN"
    assert "no largest-accounts lookup ran" in (
        _fact(never_ran, "largest_accounts")["value"])
    assert _fact(never_ran, "pool_concentration")["classification"] == "UNKNOWN"


def test_no_forbidden_language_anywhere_in_section():
    """The whole §10 — Markdown slice plus the JSON facts —
    carries no score, tier, verdict, severity, or
    trade-recommendation wording."""
    for report in (
        _full_report(),
        _report(solana_mint=_mint_info(),
                largest_accounts=_largest_accounts()),
        _report(solana_mint=None, largest_accounts=None, observations=[]),
    ):
        _check_no_forbidden_in_section(report, where="forbidden sweep")


# -- §9 fix (Route 4 scope) -------------------------------------------------

def test_section_9_identity_step_fires_when_identity_low():
    """The old `elif largest is not None:` was always true, so
    the identity next step could never run. It is now a separate
    step: LOW identity adds it, alongside the holder-count step
    when the largest-accounts read succeeded."""
    report = _report(
        solana_mint=_mint_info(),
        largest_accounts=_largest_accounts(),
        resolution=_resolution(confidence=Confidence.LOW),
    )
    assert "Establish the token's identity with attested pools" in (
        report.markdown)
    assert "Establish the holder count for this token" in report.markdown

    medium = _full_report()
    assert "Establish the token's identity with attested pools" not in (
        medium.markdown)
    assert "Establish the holder count for this token" in medium.markdown
