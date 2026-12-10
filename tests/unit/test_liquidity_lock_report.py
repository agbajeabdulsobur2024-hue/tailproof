"""Tests for the liquidity-lock wiring in the report — SYNTHETIC
fixtures only. Covered: the §10 liquidity-lock fact renders the
check's result (locked / unlocked / mixed, with each pool named
and its reason) instead of the hardcoded UNKNOWN; a failed check
or no check renders UNKNOWN with the reason; the normalized
record carries the per-pool determinations and counts into
``data["liquidity_lock"]``; the Markdown renders the fact. They
are NOT historical validation.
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
    _normalize_liquidity_lock,
    build_report,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
LP_MINT = "5dgT8286qy4nRPqKid6DFZuoD8zWbbwJUdnhxWWNend5"
OTHER_POOL = "OtherPool1111111111111111111111111111111111"
OTHER_LP_MINT = "OtherLpMint1111111111111111111111111111111"
WSOL = "So11111111111111111111111111111111111111112"
SOL_VAULT = "SolVault11111111111111111111111111111111111"
TOK_VAULT = "TokVault11111111111111111111111111111111111"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
HOLDER_B = "52xusPktoLA1HpgDYqoGfX2cA74f7MMbgZTL72i8GG37"
SUPPLY = 1_000_000
LP_SUPPLY = 1_000_000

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


def _locked_pool():
    # Probe-faithful (STEP0_GAP_PROBE.md §5): the JOB pool's LP
    # mint supply is 0, the holder walk is complete with 0
    # accounts, the LP mint authority is the pool itself.
    return {
        "pool": JOB_POOL,
        "dex": "pumpswap",
        "lp_mint": LP_MINT,
        "status": "locked",
        "lp_mint_supply": 0,
        "lp_mint_decimals": 9,
        "lp_mint_authority": JOB_POOL,
        "lp_mint_freeze_authority": None,
        "lp_holder_count": 0,
        "lp_accounts_walked": 0,
        "lp_pages_walked": 1,
        "lp_walk_complete": True,
        "lp_top_holders": [],
        "lp_non_zero_sum_raw": 0,
        "lp_supply_reconciled": True,
        "evidence": [
            f"Solana RPC getAccountInfo for LP mint `{LP_MINT}`",
            "Helius DAS getTokenAccounts for LP mint "
            f"`{LP_MINT}`, 1 page(s) walked",
        ],
        "observed_at_utc": "2026-12-10T15:50:00Z",
        "reason": (
            "all LP tokens burned: the LP mint supply is 0 and no "
            "LP token account holds a balance"
        ),
        "limitation": (
            "No recognized locker-program registry is consulted in "
            "this check: an LP holder that is a locker program is "
            "reported as a holder, not as a lock."
        ),
    }


def _unlocked_pool():
    return {
        "pool": OTHER_POOL,
        "dex": "raydium",
        "lp_mint": OTHER_LP_MINT,
        "status": "unlocked",
        "lp_mint_supply": LP_SUPPLY,
        "lp_mint_decimals": 9,
        "lp_mint_authority": OTHER_POOL,
        "lp_mint_freeze_authority": None,
        "lp_holder_count": 2,
        "lp_accounts_walked": 2,
        "lp_pages_walked": 1,
        "lp_walk_complete": True,
        "lp_top_holders": [
            {
                "owner": CREATOR,
                "amount_raw": 600_000,
                "share_of_lp_supply_pct": 60.0,
                "account_addresses": ["lp-acct-creator"],
                "is_creator": True,
            },
            {
                "owner": HOLDER_B,
                "amount_raw": 400_000,
                "share_of_lp_supply_pct": 40.0,
                "account_addresses": ["lp-acct-b"],
                "is_creator": False,
            },
        ],
        "lp_non_zero_sum_raw": LP_SUPPLY,
        "lp_supply_reconciled": True,
        "evidence": [
            f"Solana RPC getAccountInfo for LP mint `{OTHER_LP_MINT}`",
            "Helius DAS getTokenAccounts for LP mint "
            f"`{OTHER_LP_MINT}`, 1 page(s) walked",
        ],
        "observed_at_utc": "2026-12-10T15:50:00Z",
        "reason": (
            "LP tokens are in circulation: 2 holder(s) hold "
            "1,000,000 LP tokens; the largest holder holds 60.0% "
            "of LP supply; the creator wallet holds 600,000 LP "
            "tokens (60.0% of LP supply)"
        ),
        "limitation": (
            "No recognized locker-program registry is consulted in "
            "this check: an LP holder that is a locker program is "
            "reported as a holder, not as a lock."
        ),
    }


def _unresolved_pool():
    return {
        "pool": OTHER_POOL,
        "dex": "pumpswap",
        "lp_mint": None,
        "status": "unresolved",
        "lp_mint_supply": None,
        "lp_mint_decimals": None,
        "lp_mint_authority": None,
        "lp_mint_freeze_authority": None,
        "lp_holder_count": None,
        "lp_accounts_walked": 0,
        "lp_pages_walked": 0,
        "lp_walk_complete": False,
        "lp_top_holders": [],
        "lp_non_zero_sum_raw": 0,
        "lp_supply_reconciled": None,
        "evidence": [],
        "observed_at_utc": "2026-12-10T15:50:00Z",
        "reason": (
            "no LP mint is established for this pool (program "
            "pumpswap); lock status cannot be determined without "
            "the LP mint"
        ),
        "limitation": (
            "No recognized locker-program registry is consulted in "
            "this check: an LP holder that is a locker program is "
            "reported as a holder, not as a lock."
        ),
    }


def _lock_record(*, status="complete", pools=None, error=None):
    pools = pools if pools is not None else [_locked_pool()]
    determined = sum(
        1 for p in pools if p["status"] in ("locked", "unlocked")
    )
    return {
        "status": status,
        "mint": JOB_MINT,
        "pools": pools,
        "pools_attempted": len(pools),
        "pools_determined": determined,
        "pools_unresolved": len(pools) - determined,
        "pools_skipped": 0,
        "observed_at_utc": "2026-12-10T15:50:00Z",
        "retrieved_from": "live_reads",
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
        ],
    }


def _report(*, liquidity_lock=None, solana_mint=None):
    return build_report(
        resolution=_resolution(),
        market_summaries=[],
        observations=[],
        evidence_entries=[],
        errors=[],
        solana_mint=(
            solana_mint if solana_mint is not None else _solana_mint()
        ),
        largest_accounts=_largest_accounts(),
        solana_pool_facts=[],
        liquidity_lock=liquidity_lock,
    )


def _fact(report, fact_id):
    return next(
        f for f in report.data["risk_facts"] if f["id"] == fact_id
    )


# -- §10 liquidity-lock fact -------------------------------------------

def test_lock_fact_observed_locked():
    report = _report(liquidity_lock=_lock_record())
    fact = _fact(report, "liquidity_lock")
    assert fact["classification"] == "OBSERVED"
    assert "Locked" in fact["value"]
    assert JOB_POOL in fact["value"]
    assert "all LP tokens burned" in fact["value"]
    assert f"LP mint `{LP_MINT}`" in fact["evidence"]
    assert "1 page(s) walked" in fact["evidence"]
    assert "2026-12-10T15:50:00Z" in fact["evidence"]
    assert "no holder can remove the liquidity" in fact["means"]
    assert "locker-program registry" in fact["does_not_establish"]
    assert "does not establish the token is safe" in (
        fact["does_not_establish"]
    )


def test_lock_fact_observed_unlocked():
    report = _report(liquidity_lock=_lock_record(
        pools=[_unlocked_pool()]))
    fact = _fact(report, "liquidity_lock")
    assert fact["classification"] == "OBSERVED"
    assert "Unlocked" in fact["value"]
    assert OTHER_POOL in fact["value"]
    assert "2 holder(s) hold 1,000,000 LP tokens" in fact["value"]
    assert "60.0% of LP supply" in fact["value"]
    assert "in circulation" in fact["means"]
    assert "can burn LP tokens to withdraw" in fact["means"]


def test_lock_fact_mixed_incomplete_names_both():
    report = _report(liquidity_lock=_lock_record(
        status="incomplete",
        pools=[_locked_pool(), _unresolved_pool()],
        error="1 of 2 pool(s) could not be determined; see each "
              "pool's reason",
    ))
    fact = _fact(report, "liquidity_lock")
    assert fact["classification"] == "OBSERVED"
    assert "Locked" in fact["value"]
    assert "Unresolved" in fact["value"]
    assert JOB_POOL in fact["value"]
    assert OTHER_POOL in fact["value"]
    assert "no LP mint is established" in fact["value"]
    assert "nothing is established about lock status" in fact["means"]


def test_lock_fact_unknown_with_a_failed_check():
    failed_pool = _unresolved_pool()
    failed_pool["reason"] = (
        "LP mint account lookup failed: transport error"
    )
    report = _report(liquidity_lock=_lock_record(
        status="failed",
        pools=[failed_pool],
        error="no pool's lock status could be determined; see each "
              "pool's reason",
    ))
    fact = _fact(report, "liquidity_lock")
    assert fact["classification"] == "UNKNOWN"
    assert "no pool's lock status could be determined" in fact["value"]
    assert "LP mint account lookup failed" in fact["evidence"]
    assert "Locked" not in fact["value"]


def test_lock_fact_unknown_without_a_check():
    # The pre-wiring wording is preserved byte-for-byte: a
    # record that predates the check still renders the same
    # UNKNOWN fact (the seeded JOB record's case).
    report = _report()
    fact = _fact(report, "liquidity_lock")
    assert fact["classification"] == "UNKNOWN"
    assert fact["value"] == "UNKNOWN"
    assert fact["evidence"] == (
        "None — no liquidity-lock check runs in this check."
    )
    assert fact["means"] == (
        "Nothing is established about whether the measured "
        "pool's LP tokens are burned or locked."
    )


# -- normalized record ----------------------------------------------------

def test_normalized_lock_record_carries_pools_and_counts():
    report = _report(liquidity_lock=_lock_record())
    lock = report.data["liquidity_lock"]
    assert lock is not None
    assert lock["status"] == "complete"
    assert lock["pools_attempted"] == 1
    assert lock["pools_determined"] == 1
    assert lock["pools_unresolved"] == 0
    assert lock["pools_skipped"] == 0
    pool = lock["pools"][0]
    assert pool["pool"] == JOB_POOL
    assert pool["status"] == "locked"
    assert pool["lp_mint"] == LP_MINT
    assert pool["lp_mint_supply"] == 0
    assert pool["lp_holder_count"] == 0
    assert pool["lp_supply_reconciled"] is True
    assert pool["lp_mint_authority"] == JOB_POOL
    assert pool["lp_top_holders"] == []


def test_normalized_lock_record_carries_top_holders():
    report = _report(liquidity_lock=_lock_record(
        pools=[_unlocked_pool()]))
    pool = report.data["liquidity_lock"]["pools"][0]
    assert pool["status"] == "unlocked"
    assert pool["lp_holder_count"] == 2
    assert [h["owner"] for h in pool["lp_top_holders"]] == [
        CREATOR, HOLDER_B,
    ]
    assert pool["lp_top_holders"][0]["is_creator"] is True
    assert pool["lp_top_holders"][0]["share_of_lp_supply_pct"] == 60.0


def test_lock_absent_leaves_liquidity_lock_null():
    report = _report()
    assert report.data["liquidity_lock"] is None


def test_normalize_rejects_a_non_object_record():
    record = _normalize_liquidity_lock(
        "not a record", observed_at="2026-12-10T00:00:00Z"
    )
    assert record["status"] == "failed"
    assert "not an object" in record["error"]


def test_normalize_keeps_an_unresolved_pool_reason():
    record = _normalize_liquidity_lock(
        _lock_record(status="failed", pools=[_unresolved_pool()],
                     error="no pool's lock status could be determined"),
        observed_at="2026-12-10T00:00:00Z",
    )
    assert record["status"] == "failed"
    assert record["pools_determined"] == 0
    assert record["pools_unresolved"] == 1
    assert "no LP mint is established" in record["pools"][0]["reason"]


# -- Markdown + forbidden claims -------------------------------------------

def test_markdown_renders_lock_fact():
    report = _report(liquidity_lock=_lock_record())
    assert "Liquidity lock status" in report.markdown
    assert "Locked" in report.markdown
    assert "all LP tokens burned" in report.markdown


def test_markdown_records_no_lock_lookup_plainly():
    report = _report()
    assert "Liquidity lock status" in report.markdown
    assert "no liquidity-lock check runs in this check" in (
        report.markdown
    )


def test_no_forbidden_claims_anywhere():
    report = _report(liquidity_lock=_lock_record(
        pools=[_locked_pool(), _unlocked_pool()]))
    text = report.markdown + "\n".join(
        f"{f['subject']} {f['value']} {f['means']} "
        f"{f['does_not_establish']}" for f in report.data["risk_facts"]
    )
    for forbidden in FORBIDDEN_STRINGS + FORBIDDEN_VERDICTS:
        assert forbidden not in text
