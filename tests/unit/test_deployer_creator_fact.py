"""Tests for the deployer/creator fact — the §10 creator facts and
Finding 05 naming the creator — SYNTHETIC fixtures only. The
fixture values are the probe's JOB values (probe report,
8 Dec 2026), used here as fixtures; production code never
hardcodes them. These prove the section names the creator with
its evidence, the holding is re-derived from the largest
accounts, deployer share and originality stay UNKNOWN, and
failure paths degrade to UNKNOWN, never a crash; they are NOT
historical validation.

Covered: fourteen facts in order, each with value + evidence +
observation time + classification + both plain-language lines,
in Markdown and in JSON from the same list; creator VERIFIED
with the three-confirmation evidence; holding OBSERVED with
rank/share re-derived from the largest-accounts fixture (and
via the token-accounts fallback outside the top 20);
deployer share + originality still UNKNOWN with the updated
reasons; failure paths degrade to UNKNOWN, never a crash (walk
incomplete, walk failed, unsupported launch, unconfirmed
creation, no lookup ran, creator not in top 20, holding
unreadable, zero balance); forbidden-phrase sweep over the new
§10 text; verdict unchanged; Finding 05 names the creator in
Markdown and in the structured findings; the §9 creator step
fires only while the walk is incomplete.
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
    LiquidityObservation,
    build_report,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
SOL_VAULT = "SolVault11111111111111111111111111111111111"
TOK_VAULT = "TokVault11111111111111111111111111111111111"
POOL_TOKEN_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"

# Probe values (8 Dec 2026), fixtures only.
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
CREATOR_ATA = "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2"
CREATION_SIG = (
    "eijpZFAXyeMJvgVoJGBv8x3jcb9h2gRAeZRmPb4CcLiFgN5nsfFNaEeNqedLkXAKmFwAJrHXf9snN8NBFmqCQY7"
)
CREATION_SLOT = 462184814
CREATION_BLOCK_TIME = "2026-10-27T19:13:28Z"
FIRST_PURCHASE_RAW = 10_099_058_765_812  # 10,099,058.765812 JOB
HOLDING_RAW = 10_159_706_835_745  # 10,159,706.835745 JOB
SUPPLY_RAW = 974_087_433_448_798

# Phrases the section must never contain (case-insensitive) —
# mirrors the Route 4 list: forbidden verdicts, score/tier/
# severity language, any trade-recommendation wording. "hold"
# is deliberately NOT in this list (Route 1 share phrasing).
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


def _mint_info(*, supply=SUPPLY_RAW, mint_authority=None,
               freeze_authority=None):
    return {
        "supply": supply,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": mint_authority,
        "freeze_authority": freeze_authority,
        "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def _largest_accounts(*, creator_in_top_20=True):
    accounts = [
        {"address": POOL_TOKEN_VAULT, "amount": 26_289_898_568_412,
         "decimals": 6, "ui_amount": 26_289_898.568412},
    ]
    if creator_in_top_20:
        accounts.append(
            {"address": CREATOR_ATA, "amount": HOLDING_RAW,
             "decimals": 6, "ui_amount": 10_159_706.835745},
        )
    return {"slot": 462590060, "accounts": accounts}


def _creator_record(*, status="complete", holding_source="largest_accounts",
                    holding_raw=HOLDING_RAW, holding_error=None,
                    pages_walked=1055, signatures_walked=1_054_702,
                    error=None):
    record = {
        "status": status,
        "mint": JOB_MINT,
        "creator": CREATOR if status == "complete" else None,
        "creation_signature": (
            CREATION_SIG if status in (
                "complete", "unsupported", "unconfirmed") else None
        ),
        "creation_slot": (
            CREATION_SLOT if status in (
                "complete", "unsupported", "unconfirmed") else None
        ),
        "creation_block_time": (
            CREATION_BLOCK_TIME if status in (
                "complete", "unsupported", "unconfirmed") else None
        ),
        "creation_block_time_unix": (
            1793128408 if status in (
                "complete", "unsupported", "unconfirmed") else None
        ),
        "token_name": "DogWifJob",
        "token_symbol": "JOB",
        "confirmations": (
            ["fee_payer_and_signer", "creator_argument",
             "first_purchase"]
            if status == "complete" else []
        ),
        "first_purchase_amount_raw": FIRST_PURCHASE_RAW,
        "first_purchase_token_account": CREATOR_ATA,
        "pages_walked": pages_walked,
        "pages_walked_this_run": 55 if status == "complete" else 200,
        "signatures_walked": signatures_walked,
        "walk_complete": status == "complete",
        "observed_at_utc": "2026-12-08T02:23:00Z",
        "retrieved_from": "live_walk",
        "error": error,
        "holding": None,
        "holding_error": holding_error,
    }
    if status == "complete" and holding_error is None:
        record["holding"] = {
            "source": holding_source,
            "balance_raw": holding_raw,
            "token_account": CREATOR_ATA,
            "observed_at_utc": "2026-12-08T05:00:00Z",
        }
    return record


def _report(*, creator=None, largest_accounts=None, solana_mint=None,
            observations=None, market_summaries=None, resolution=None):
    return build_report(
        resolution=resolution if resolution is not None else _resolution(),
        market_summaries=list(market_summaries or []),
        observations=list(
            observations if observations is not None else [_observation()]
        ),
        evidence_entries=[], errors=[],
        solana_mint=solana_mint if solana_mint is not None else _mint_info(),
        largest_accounts=(
            largest_accounts if largest_accounts is not None
            else _largest_accounts()
        ),
        creator=creator,
    )


def _full_report():
    """A report with every read present, an EXACT measurement and
    a complete creator record — the richest §10."""
    return _report(
        creator=_creator_record(),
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


def _finding_05_markdown(report):
    lines = report.markdown.splitlines()
    found = [l for l in lines
             if "UNKNOWN — whether this mint is the original token" in l]
    assert len(found) == 1
    return found[0]


def _finding_05_structured(report):
    found = [f for f in report.data["findings"]
             if f["subject"]
             == "whether this mint is the original token or a copycat"]
    assert len(found) == 1
    return found[0]


# -- section shape ----------------------------------------------------------

def test_section_now_has_thirteen_facts_in_order():
    """§10 exists with all eighteen facts (the ten Route 4 facts
    plus deployer / creator and creator holding, after deployer
    share, plus pool-list completeness from the owner scan and
    the transfer trace, plus the four insight-08 underused-
    evidence facts), each carrying value + evidence +
    observation time + classification + both plain-language
    lines, in Markdown and in JSON from the same list."""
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
    assert report.data["creator"]["status"] == "complete"
    assert report.data["creator"]["creator"] == CREATOR


def test_verdict_unchanged_by_new_facts():
    """The new facts add facts only: the verdict line is exactly
    the frozen wording on an all-EXACT report, and INSUFFICIENT
    EVIDENCE otherwise."""
    assert _full_report().verdict == (
        "Checks run as described below; no risk conclusion is drawn.")
    assert _report(
        creator=_creator_record(),
    ).verdict == "INSUFFICIENT EVIDENCE"


# -- the new VERIFIED / OBSERVED facts --------------------------------------

def test_creator_verified_with_three_confirmations():
    """The creator fact is VERIFIED with the creation signature,
    slot and block time and the three confirmations in the
    evidence; the does-not-establish line carries the two limits
    plus the pool-creator nuance."""
    report = _full_report()
    fact = _fact(report, "deployer_creator")
    assert fact["classification"] == "VERIFIED"
    assert fact["value"] == "identified"
    assert fact["address"] == CREATOR
    assert CREATION_SIG in fact["evidence"]
    assert str(CREATION_SLOT) in fact["evidence"]
    assert CREATION_BLOCK_TIME in fact["evidence"]
    assert "DogWifJob" in fact["evidence"]
    assert "fee payer and signer" in fact["evidence"]
    assert "named `creator` argument" in fact["evidence"]
    assert "first purchase in the same transaction" in fact["evidence"]
    assert "10099058.765812" in fact["evidence"]
    assert CREATOR_ATA in fact["evidence"]
    assert "wallet that launched this token is identified" in fact["means"]
    assert "controls no other holdings" in fact["does_not_establish"]
    assert "token is original" in fact["does_not_establish"]
    assert "not the pool's recorded creator" in fact["does_not_establish"]
    section = _section_10(report)
    assert CREATOR in section
    assert CREATION_SIG in section
    _check_no_forbidden_in_section(report, where="creator verified")


def test_creator_holding_observed_from_largest_accounts():
    """The holding fact is OBSERVED with the balance, the share
    re-derived from the raw amounts (1.04%), and rank #2 — the
    code computes the share, the fixture only supplies raw
    amounts."""
    report = _full_report()
    fact = _fact(report, "creator_holding")
    assert fact["classification"] == "OBSERVED"
    assert fact["address"] == CREATOR
    assert "10159706.835745 JOB" in fact["value"]
    assert "1.04% of supply" in fact["value"]
    assert "#2 largest account" in fact["value"]
    assert "getTokenLargestAccounts" in fact["evidence"]
    assert "holds 1.04% of the supply" in fact["means"]
    assert "at or above the first purchase of 10099058.765812 JOB" \
        in fact["means"]
    assert "not the deployer share" in fact["does_not_establish"]
    assert "other accounts or wallets" in fact["does_not_establish"]
    _check_no_forbidden_in_section(report, where="holding observed")


def test_creator_holding_fallback_outside_top_20():
    """When the creator's token account is not in the top 20,
    the holding comes from the token-accounts fallback: OBSERVED
    with the share re-derived and the outside-top-20 rank
    stated, never a crash."""
    report = _report(
        creator=_creator_record(holding_source="token_accounts_by_owner",
                                holding_raw=5_000_000_000_000),
        largest_accounts=_largest_accounts(creator_in_top_20=False),
    )
    fact = _fact(report, "creator_holding")
    assert fact["classification"] == "OBSERVED"
    assert "5000000 JOB" in fact["value"]
    assert "0.51% of supply" in fact["value"]
    assert "outside the top 20 largest accounts" in fact["value"]
    assert "getTokenAccountsByOwner" in fact["evidence"]
    assert "holds 0.51% of the supply" in fact["means"]
    assert "below the first purchase of 10099058.765812 JOB" \
        in fact["means"]
    assert "one wallet's holding only" in fact["does_not_establish"]


def test_creator_holding_zero_balance_is_observed_not_unknown():
    """A zero balance is a real answer (the creator holds
    nothing in this wallet), not missing data: OBSERVED with
    the zero stated."""
    report = _report(
        creator=_creator_record(holding_source="token_accounts_by_owner",
                                holding_raw=0),
        largest_accounts=_largest_accounts(creator_in_top_20=False),
    )
    fact = _fact(report, "creator_holding")
    assert fact["classification"] == "OBSERVED"
    assert "0 JOB" in fact["value"]
    assert "holds no JOB in this wallet" in fact["means"]


# -- deployer share + originality stay UNKNOWN ------------------------------

def test_deployer_share_and_originality_still_unknown():
    """With the creator identified, deployer share stays UNKNOWN
    with the updated reason (one wallet is not a share of
    everything the deployer controls); originality stays
    UNKNOWN. Without a creator record the old reason stands."""
    report = _full_report()
    deployer = _fact(report, "deployer_share")
    assert deployer["classification"] == "UNKNOWN"
    assert "no multi-wallet attribution source" in deployer["evidence"]
    assert "total share of supply" in deployer["means"]
    assert "not the deployer's total share" in (
        deployer["does_not_establish"])
    assert "other wallets" in deployer["does_not_establish"]

    originality = _fact(report, "originality")
    assert originality["classification"] == "UNKNOWN"
    assert "the pools have no creation signature of their own" in (
        originality["evidence"])
    assert "do not establish whether this mint is the original" in (
        originality["means"])
    assert "does not distinguish originals from copycats" in (
        originality["does_not_establish"])

    holders = _fact(report, "holder_count")
    assert holders["classification"] == "UNKNOWN"

    no_creator = _report(creator=None)
    deployer = _fact(no_creator, "deployer_share")
    assert deployer["classification"] == "UNKNOWN"
    assert "no deployer-share source is wired" in deployer["evidence"]
    assert "has not been identified" in deployer["does_not_establish"]
    _check_no_forbidden_in_section(report, where="unknown facts")


# -- failure paths ----------------------------------------------------------

def test_failure_paths_degrade_to_unknown_not_crash():
    """An incomplete walk, a failed walk, an unsupported launch,
    an unconfirmed creation, and no lookup at all each degrade
    both new facts to UNKNOWN with a reason — no crash, no
    guessed wallet, no invented holding."""
    incomplete = _report(
        creator=_creator_record(
            status="incomplete", pages_walked=200,
            signatures_walked=200_000),
    )
    fact = _fact(incomplete, "deployer_creator")
    assert fact["classification"] == "UNKNOWN"
    assert "walk is incomplete" in fact["value"]
    assert "200 page(s) walked" in fact["value"]
    assert "resume in a later investigation" in fact["value"]
    holding = _fact(incomplete, "creator_holding")
    assert holding["classification"] == "UNKNOWN"
    assert "creator wallet is not identified" in holding["value"]
    assert "Identify the token's creator" in incomplete.markdown
    assert "resume in a later investigation" in incomplete.markdown

    failed = _report(
        creator=_creator_record(
            status="failed",
            error="creation-signature walk failed: boom"),
    )
    assert _fact(failed, "deployer_creator")["classification"] == "UNKNOWN"
    assert "walk failed: boom" in (
        _fact(failed, "deployer_creator")["value"])
    assert _fact(failed, "creator_holding")["classification"] == "UNKNOWN"

    unsupported = _report(
        creator=_creator_record(
            status="unsupported",
            error="no pump.fun create instruction in the creation "
                  "transaction"),
    )
    fact = _fact(unsupported, "deployer_creator")
    assert fact["classification"] == "UNKNOWN"
    assert "not a pump.fun launch" in fact["value"]
    assert CREATION_SIG in fact["evidence"]

    unconfirmed = _report(
        creator=_creator_record(
            status="unconfirmed",
            error="the fee payer and the named creator argument "
                  "disagree"),
    )
    fact = _fact(unconfirmed, "deployer_creator")
    assert fact["classification"] == "UNKNOWN"
    assert "fee payer and the named creator argument disagree" in (
        fact["value"])

    never_ran = _report(creator=None)
    assert _fact(never_ran, "deployer_creator")["classification"] == "UNKNOWN"
    assert "no creator lookup ran" in (
        _fact(never_ran, "deployer_creator")["value"])
    assert _fact(never_ran, "creator_holding")["classification"] == "UNKNOWN"
    assert "no creator lookup ran" not in (
        _fact(never_ran, "creator_holding")["evidence"])
    assert "not identified" in (
        _fact(never_ran, "creator_holding")["value"])
    assert "Identify the token's creator" not in never_ran.markdown
    _check_no_forbidden_in_section(never_ran, where="failure paths")

    unreadable_holding = _report(
        creator=_creator_record(
            holding_error="creator-holding lookup failed: boom"),
    )
    assert _fact(unreadable_holding, "deployer_creator")[
        "classification"] == "VERIFIED"
    fact = _fact(unreadable_holding, "creator_holding")
    assert fact["classification"] == "UNKNOWN"
    assert "lookup failed: boom" in fact["value"]


def test_no_forbidden_language_anywhere_in_section():
    """The whole §10 — Markdown slice plus the JSON facts —
    carries no score, tier, verdict, severity, or
    trade-recommendation wording, on the richest and the
    emptiest reports."""
    for report in (
        _full_report(),
        _report(creator=None),
        _report(creator=_creator_record(status="incomplete",
                                        pages_walked=200,
                                        signatures_walked=200_000)),
    ):
        _check_no_forbidden_in_section(report, where="forbidden sweep")


# -- Finding 05 -------------------------------------------------------------

def test_finding_05_names_creator_and_stays_unknown_on_originality():
    """Finding 05 names the creator wallet with the creation
    signature, slot and block time, in the Markdown line and in
    the structured finding — and stays UNKNOWN on originality,
    with the cap now stated as the pools having no creation
    signature of their own."""
    report = _full_report()
    line = _finding_05_markdown(report)
    assert "UNKNOWN — whether this mint is the original token" in line
    assert "confidence MEDIUM" in line
    assert "the pools have no creation signature of their own" in line
    assert "No originality claim is made" in line
    assert CREATOR in line
    assert CREATION_SIG in line
    assert str(CREATION_SLOT) in line
    assert CREATION_BLOCK_TIME in line
    assert "see §10" in line

    structured = _finding_05_structured(report)
    assert structured["label"] == "UNKNOWN"
    assert "the pools have no creation signature of their own" in (
        structured["text"])
    assert CREATOR in structured["text"]
    assert CREATION_SIG in structured["text"]
    assert "No originality claim is made" in structured["text"]

    no_creator = _report(creator=None)
    line = _finding_05_markdown(no_creator)
    assert CREATOR not in line
    assert "the pools have no creation signature of their own" in line
    assert "No originality claim is made" in line
    assert CREATOR not in _finding_05_structured(no_creator)["text"]


def test_section_7_and_9_creator_copy():
    """§7 states the MEDIUM cap as the pools having no creation
    signature of their own; §9 gains
    the creator step only while the walk is incomplete, and
    keeps the creation-signature step wording."""
    report = _full_report()
    assert "the pools have no creation signature of their own" in (
        report.markdown)
    assert "Identify the token's creator" not in report.markdown
    assert "Obtain a creation signature to lift the identity " \
        "confidence cap" in report.markdown

    incomplete = _report(
        creator=_creator_record(
            status="incomplete", pages_walked=200,
            signatures_walked=200_000),
    )
    assert "Identify the token's creator" in incomplete.markdown
    assert "resume in a later investigation" in incomplete.markdown
