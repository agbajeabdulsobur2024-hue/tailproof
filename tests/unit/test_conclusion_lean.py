"""Tests for the D4 evidence lean (founder decision, 10 Dec 2026).

The conclusion must not stop at Inconclusive: it says what the
available evidence suggests, with the evidence below. Under D4 the
lean was a ``lean`` object on the conclusion — ``direction`` (one
of ``towards_risk`` / ``away_from_identified_risk`` /
``not_established``), ``statement``, ``reasoning`` (specific
findings, each tied to an existing report field) and ``unresolved``
(what prevents a firmer conclusion). R1 subsumes D4 (founder Q4):
the served conclusion carries the direction as its own
``direction`` field and NO separate ``lean`` key, so these tests
call ``_conclusion_lean`` directly (via the ``_lean`` helper) —
the function stays in report.py as the comparison target for the
R1 direction tests. The verdict is untouched and the assessment
stays "Inconclusive" in these D4 tests.

The lean rules (written down in src/tailproof/report.py, next to
the builder) are deterministic from existing report fields only:
no LLM, no new engine check, no new measurement, no new data
source. Conservative default is ``not_established`` — a direction
is set ONLY when specific verified findings meet the rules:

- Suspicious (verified): mint authority present; freeze authority
  present; a restrictive Token-2022 extension present on a
  COMPLETE extensions audit (permanent delegate, transfer hook,
  transfer fee above zero, new accounts starting frozen).
- Reassuring (verified): mint authority disabled; freeze
  authority disabled.
- Suspicious only -> towards_risk; reassuring only ->
  away_from_identified_risk; both -> not_established (mixed);
  neither -> not_established. Unmeasured pools and partial volume
  are uncertainty, never evidence of risk on their own.

These tests prove the rules fire on evidence, not absence; they
are NOT historical validation.
"""

from __future__ import annotations

import json
from pathlib import Path

from tailproof.report import (
    _collect_conclusion_gaps,
    _conclusion_lean,
    _conclusion_market,
    _conclusion_usable_measurements,
    build_report,
    conclusion_from_report_data,
)
from tests.unit.test_conclusion import (
    CHECKS_RUN,
    JOB_MINT,
    JOB_POOL,
    _complete_record,
    _pool,
    _resolution,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SEEDED_JOB_JSON = (
    _REPO_ROOT
    / "evidence"
    / "checks"
    / "20261203T082911Z_check-9Pq7aLAb.json"
)

FORBIDDEN_IN_LEAN = (
    "risk_score", "risk score", "LOWER CONCERN", "HIGH RISK", "CAUTION",
    "Signal A flag", "signal_a_flag", "safety score", "R > 50",
    "safe", "scam",
)


def _lean_text(lean: dict) -> str:
    """All string values in the lean, joined — keys excluded."""
    values: list[str] = []

    def walk(node):
        if isinstance(node, str):
            values.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(lean)
    return " ".join(values)


def _check_no_forbidden(lean: dict, *, where: str) -> None:
    text = _lean_text(lean)
    for banned in FORBIDDEN_IN_LEAN:
        assert banned not in text.lower(), f"{where}: forbidden {banned!r}"
        assert banned not in text, f"{where}: forbidden {banned!r}"


def _mint(*, mint_authority=None, freeze_authority=None, error=None):
    record = {
        "mint_authority": mint_authority,
        "freeze_authority": freeze_authority,
        "supply": 1_000_000,
        "decimals": 6,
    }
    if error is not None:
        record["error"] = error
    return record


def _extensions(*, status="complete", program="token-2022", audited=None):
    return {
        "status": status,
        "program": program,
        "mint": JOB_MINT,
        "audited": audited
        or {
            "permanent_delegate": {"present": False},
            "transfer_hook": {"present": False},
            "transfer_fee_config": {"present": False},
            "default_account_state": {"present": False},
        },
        "extensions": [],
    }


def _record_with(*, solana_mint=None, token_extensions=None):
    """A complete record (HIGH identity, full coverage, complete
    volume) plus the given lean inputs — so any direction comes
    from those inputs alone, never from coverage gaps."""
    record = _complete_record()
    if solana_mint is not None:
        record["solana_mint"] = solana_mint
    if token_extensions is not None:
        record["underused_evidence"] = {
            "token_extensions": token_extensions,
            "top_trader_flow": None,
            "dev_holding": None,
            "wash_tape": None,
        }
    return record


def _lean(record: dict) -> dict:
    """The D4 lean as the D4 code itself computes it (commit
    c3edb8f): call _conclusion_lean directly. R1 subsumes D4
    (founder Q4) — the served conclusion carries NO "lean" key,
    so these tests never read conclusion["lean"]; the function
    stays in report.py as the comparison target for the R1
    direction tests (see tests/unit/test_r1_risk_conclusion.py)."""
    usable, discovered, measured = _conclusion_usable_measurements(record)
    market = _conclusion_market(record, usable)
    gaps = _collect_conclusion_gaps(
        record,
        usable=usable,
        discovered=discovered,
        measured=measured,
        market=market,
    )
    return _conclusion_lean(
        record,
        gaps=gaps,
        discovered=discovered,
        measured=measured,
        market=market,
    )


# -- Seeded JOB record ------------------------------------------------------

EXPECTED_JOB_LEAN = {
    "direction": "not_established",
    "statement": "The direction cannot yet be established.",
    "reasoning": [
        {
            "text": (
                "No verified finding indicates suspicious activity; "
                "the uncertainty comes from the unmeasured pools and "
                "the partial volume."
            ),
            "evidence_refs": [
                "identity.pools: 17 discovered",
                "liquidity_observations: 1 measured",
                "market: volume_complete=false, 999 trades, "
                "10 pages fetched",
            ],
        },
        {
            "text": (
                "No verified reassuring finding was recorded in this "
                "check."
            ),
            "evidence_refs": ["solana_mint: not recorded"],
        },
    ],
    "unresolved": [
        "liquidity in the other 16 discovered pools",
        "the true first-24h trading total",
        "full attestation of the token's identity",
        "whether this is the original JOB or a copy",
        "who holds this token",
        "whether the provider pool list is complete",
        "the token's transfer history",
        "current liquidity for the measured pool",
        "OHLCV candles for this pool",
    ],
}


def test_seeded_job_record_lean_is_not_established():
    """JOB (16 of 17 pools unmeasured, partial volume) MUST lean
    not_established: the uncertainty does not, by itself, establish
    that JOB is risky. The reasoning says that explicitly."""
    report = json.loads(_SEEDED_JOB_JSON.read_text())
    conclusion = conclusion_from_report_data(report)
    assert conclusion["assessment"] == "Inconclusive"
    assert "lean" not in conclusion
    assert _lean(report) == EXPECTED_JOB_LEAN
    _check_no_forbidden(_lean(report), where="seeded JOB lean")


# -- Towards risk: evidence, not absence ------------------------------------

def test_mint_authority_present_leans_towards_risk():
    """Verified present mint + freeze authorities are suspicious
    findings: the holders can create new tokens and freeze token
    accounts. (One authority present and the other disabled is
    mixed evidence, not towards_risk — see
    test_mixed_evidence_is_not_established.)"""
    lean = _lean(
        _record_with(
            solana_mint=_mint(
                mint_authority="Auth11111111111111111111111111111111",
                freeze_authority="Auth22222222222222222222222222222222",
            )
        )
    )
    assert lean["direction"] == "towards_risk"
    assert lean["statement"] == "The evidence leans towards risk."
    assert lean["reasoning"] == [
        {
            "text": (
                "The mint authority is present, so the holder of "
                "that authority can create new tokens."
            ),
            "evidence_refs": ["solana_mint.mint_authority: present"],
        },
        {
            "text": (
                "The freeze authority is present, so the holder of "
                "that authority can freeze token accounts."
            ),
            "evidence_refs": ["solana_mint.freeze_authority: present"],
        },
    ]
    assert (
        "who holds the mint authority, and whether it will be renounced"
        in lean["unresolved"]
    )
    assert (
        "who holds the freeze authority, and whether it will be renounced"
        in lean["unresolved"]
    )
    _check_no_forbidden(lean, where="mint-authority lean")


def test_freeze_authority_present_is_a_suspicious_finding():
    """The freeze-authority finding fires on its own evidence:
    with the mint authority also present, the lean is towards
    risk and the freeze finding is in the reasoning."""
    lean = _lean(
        _record_with(
            solana_mint=_mint(
                mint_authority="Auth11111111111111111111111111111111",
                freeze_authority="Auth22222222222222222222222222222222",
            )
        )
    )
    assert lean["direction"] == "towards_risk"
    assert {
        "text": (
            "The freeze authority is present, so the holder of "
            "that authority can freeze token accounts."
        ),
        "evidence_refs": ["solana_mint.freeze_authority: present"],
    } in lean["reasoning"]
    _check_no_forbidden(lean, where="freeze-authority lean")


def test_transfer_fee_present_leans_towards_risk():
    """A complete Token-2022 audit showing a transfer fee above
    zero is a suspicious finding; the fee figure is quoted."""
    audited = {
        "permanent_delegate": {"present": False},
        "transfer_hook": {"present": False},
        "transfer_fee_config": {
            "present": True,
            "details": {
                "newer_transfer_fee": {"transfer_fee_basis_points": 500}
            },
        },
        "default_account_state": {"present": False},
    }
    lean = _lean(
        _record_with(token_extensions=_extensions(audited=audited))
    )
    assert lean["direction"] == "towards_risk"
    assert lean["reasoning"] == [
        {
            "text": (
                "A transfer fee is configured on this Token-2022 "
                "mint: transfers carry a fee of 500 basis points "
                "(5.00%)."
            ),
            "evidence_refs": [
                "underused_evidence.token_extensions.audited."
                "transfer_fee_config: present (500 basis points)"
            ],
        }
    ]
    assert (
        "how the present Token-2022 extension is used in practice, "
        "and whether it can change" in lean["unresolved"]
    )
    _check_no_forbidden(lean, where="transfer-fee lean")


def test_permanent_delegate_present_leans_towards_risk():
    audited = {
        "permanent_delegate": {
            "present": True,
            "details": {"delegate": "Delg11111111111111111111111111111111"},
        },
        "transfer_hook": {"present": False},
        "transfer_fee_config": {"present": False},
        "default_account_state": {"present": False},
    }
    lean = _lean(
        _record_with(token_extensions=_extensions(audited=audited))
    )
    assert lean["direction"] == "towards_risk"
    assert lean["reasoning"][0]["text"] == (
        "A permanent delegate is present on this Token-2022 mint, "
        "so the delegate can move or burn tokens from any holder."
    )
    _check_no_forbidden(lean, where="permanent-delegate lean")


def test_incomplete_extensions_audit_establishes_nothing():
    """An incomplete audit is not a finding: a present extension
    in a truncated read does not fire the lean."""
    audited = {
        "permanent_delegate": {"present": True},
        "transfer_hook": {"present": False},
        "transfer_fee_config": {"present": False},
        "default_account_state": {"present": False},
    }
    lean = _lean(
        _record_with(
            token_extensions=_extensions(status="incomplete", audited=audited)
        )
    )
    assert lean["direction"] == "not_established"
    assert lean["reasoning"][0]["text"].startswith(
        "No verified finding indicates suspicious activity"
    )


def test_failed_mint_lookup_establishes_nothing():
    """A failed mint lookup is unknown, never a finding either
    way — even though the record carries authority fields."""
    lean = _lean(
        _record_with(
            solana_mint=_mint(
                mint_authority="Auth11111111111111111111111111111111",
                error="getAccountInfo failed: timeout",
            )
        )
    )
    assert lean["direction"] == "not_established"
    assert lean["reasoning"][0]["text"].startswith(
        "No verified finding indicates suspicious activity"
    )


# -- Away from identified risk ----------------------------------------------

def test_both_authorities_disabled_leans_away():
    """Verified disabled mint + freeze authorities are reassuring:
    the evidence leans away from the identified risk — while the
    unresolved list states what remains unchecked, including the
    liquidity lock status no check establishes."""
    lean = _lean(_record_with(solana_mint=_mint()))
    assert lean["direction"] == "away_from_identified_risk"
    assert lean["statement"] == (
        "The evidence leans away from the identified risk."
    )
    assert lean["reasoning"] == [
        {
            "text": (
                "The mint authority is disabled (none), so no new "
                "tokens can be created through a mint authority."
            ),
            "evidence_refs": [
                "solana_mint.mint_authority: disabled (none)"
            ],
        },
        {
            "text": (
                "The freeze authority is disabled (none), so token "
                "accounts cannot be frozen through a freeze "
                "authority."
            ),
            "evidence_refs": [
                "solana_mint.freeze_authority: disabled (none)"
            ],
        },
    ]
    assert (
        "liquidity lock status — no liquidity-lock check runs in "
        "this check, so whether the pool's LP tokens are locked or "
        "burned is unknown" in lean["unresolved"]
    )
    _check_no_forbidden(lean, where="authorities-disabled lean")


# -- Mixed / gaps only: no direction -----------------------------------------

def test_mixed_evidence_is_not_established():
    """One suspicious finding and one reassuring finding point in
    both directions: neither side wins by default."""
    lean = _lean(
        _record_with(
            solana_mint=_mint(
                mint_authority="Auth11111111111111111111111111111111"
            )
        )
    )
    assert lean["direction"] == "not_established"
    assert lean["reasoning"][0]["text"] == (
        "The mint authority is present, so the holder of that "
        "authority can create new tokens."
    )
    assert lean["reasoning"][1]["text"] == (
        "The freeze authority is disabled (none), so token accounts "
        "cannot be frozen through a freeze authority."
    )
    assert lean["reasoning"][2]["text"] == (
        "The evidence points in both directions, so no direction "
        "can yet be established."
    )
    _check_no_forbidden(lean, where="mixed-evidence lean")


def test_only_gaps_exist_is_not_established():
    """Only gaps exist (no mint lookup, no extensions audit): the
    direction cannot be established, and the reasoning names the
    uncertainty as uncertainty — the unmeasured pools and the
    partial volume are not evidence of risk."""
    record = _complete_record()
    record["liquidity_observations"] = record["liquidity_observations"][:1]
    record["market"] = [dict(record["market"][0], volume_complete=False)]
    lean = _lean(record)
    assert lean["direction"] == "not_established"
    assert lean["reasoning"][0]["text"] == (
        "No verified finding indicates suspicious activity; the "
        "uncertainty comes from the unmeasured pools and the "
        "partial volume."
    )
    _check_no_forbidden(lean, where="gaps-only lean")


def test_empty_record_lean_is_not_established():
    """A record with no usable fields at all degrades to
    not_established instead of crashing."""
    lean = _lean({})
    assert lean["direction"] == "not_established"
    assert lean["statement"] == "The direction cannot yet be established."
    assert lean["reasoning"][0]["text"] == (
        "No verified finding indicates suspicious activity, and no "
        "verified reassuring finding was recorded; the checks that "
        "ran establish what they measured and nothing beyond them."
    )
    assert lean["unresolved"]
    _check_no_forbidden(lean, where="empty-record lean")


def test_complete_record_with_no_mint_lookup_is_not_established():
    """Even a complete record with nothing unknown leans nowhere
    when no directional finding was recorded: completeness is not
    reassurance, and absence of a lookup is not a finding."""
    lean = _lean(_complete_record())
    assert lean["direction"] == "not_established"
    assert lean["reasoning"][0]["text"] == (
        "No verified finding indicates suspicious activity, and no "
        "verified reassuring finding was recorded; the checks that "
        "ran establish what they measured and nothing beyond them."
    )
    _check_no_forbidden(lean, where="complete-record lean")


# -- Lock check determined: not unresolved ----------------------------------

# The exact phrase the lean appends when no lock check ran (kept as
# one value so the tests and the builder cannot drift apart).
LOCK_UNKNOWN_PHRASE = (
    "liquidity lock status — no liquidity-lock check runs in "
    "this check, so whether the pool's LP tokens are locked or "
    "burned is unknown"
)


def _lock_pool(*, status, pool=JOB_POOL):
    return {
        "pool": pool,
        "dex": "pumpswap",
        "lp_mint": "5dgT8286qy4nRPqKid6DFZuoD8zWbbwJUdnhxWWNend5",
        "status": status,
        "lp_mint_supply": 0 if status == "locked" else 1_000_000,
        "lp_mint_decimals": 9,
        "lp_mint_authority": pool,
        "lp_mint_freeze_authority": None,
        "lp_holder_count": 0,
        "lp_accounts_walked": 0,
        "lp_pages_walked": 1,
        "lp_walk_complete": True,
        "lp_top_holders": [],
        "lp_non_zero_sum_raw": 0,
        "lp_supply_reconciled": True,
        "evidence": [],
        "observed_at_utc": "2026-12-10T15:50:00Z",
        "reason": (
            "all LP tokens burned: the LP mint supply is 0 and no "
            "LP token account holds a balance"
            if status == "locked"
            else (
                "LP tokens are in circulation"
                if status == "unlocked"
                else "no LP mint is established for this pool"
            )
        ),
        "limitation": (
            "No recognized locker-program registry is consulted "
            "in this check."
        ),
    }


def _lock_record(*, pools, status=None, error=None):
    determined = sum(
        1 for p in pools if p["status"] in ("locked", "unlocked")
    )
    return {
        "status": status
        or ("complete" if determined == len(pools) else "incomplete"),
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


def _away_record_with_lock(*, pools=None, lock=None):
    """A complete record leaning away from identified risk (both
    authorities disabled) plus the given lock record — so any
    change to the unresolved list comes from the lock record
    alone."""
    record = _record_with(solana_mint=_mint())
    record["liquidity_lock"] = (
        lock if lock is not None else _lock_record(pools=pools or [])
    )
    return record


def test_locked_pool_is_not_listed_as_unresolved():
    """The contradiction fix: the lock check ran and determined
    LOCKED, so the lean must not claim no lock check runs. The
    direction and reasoning are unchanged — only the false
    unknown is gone."""
    lean = _lean(
        _away_record_with_lock(pools=[_lock_pool(status="locked")])
    )
    assert lean["direction"] == "away_from_identified_risk"
    assert LOCK_UNKNOWN_PHRASE not in lean["unresolved"]
    assert not any(
        "liquidity lock status" in phrase for phrase in lean["unresolved"]
    )
    _check_no_forbidden(lean, where="locked-pool lean")


def test_unlocked_pool_is_not_listed_as_unresolved():
    """An UNLOCKED determination is equally established: the
    lock status is not unknown just because it is unlocked."""
    lean = _lean(
        _away_record_with_lock(pools=[_lock_pool(status="unlocked")])
    )
    assert lean["direction"] == "away_from_identified_risk"
    assert LOCK_UNKNOWN_PHRASE not in lean["unresolved"]
    _check_no_forbidden(lean, where="unlocked-pool lean")


def test_mixed_lock_record_is_not_listed_as_unresolved():
    """One determined pool is enough: the phrase claims NO lock
    check runs, which is false when any pool was determined.
    The unresolved pool's status stays visible in the §10 fact,
    not in the lean."""
    lean = _lean(
        _away_record_with_lock(pools=[
            _lock_pool(status="locked"),
            _lock_pool(
                status="unresolved",
                pool="OtherPool1111111111111111111111111111111111",
            ),
        ])
    )
    assert lean["direction"] == "away_from_identified_risk"
    assert LOCK_UNKNOWN_PHRASE not in lean["unresolved"]
    _check_no_forbidden(lean, where="mixed-lock lean")


def test_all_unresolved_lock_record_stays_unknown():
    """No pool determined means the lock status really is
    unknown: the phrase stays. The fix removes a false unknown,
    never a true one."""
    lean = _lean(
        _away_record_with_lock(pools=[
            _lock_pool(
                status="unresolved",
                pool="OtherPool1111111111111111111111111111111111",
            ),
        ])
    )
    assert lean["direction"] == "away_from_identified_risk"
    assert LOCK_UNKNOWN_PHRASE in lean["unresolved"]
    _check_no_forbidden(lean, where="all-unresolved-lock lean")


def test_failed_lock_lookup_stays_unknown():
    """A failed lock lookup determines nothing: unknown stays,
    with the reason recorded on the lock record, not guessed."""
    lean = _lean(
        _away_record_with_lock(
            lock=_lock_record(
                pools=[], status="failed",
                error="liquidity-lock lookup failed",
            )
        )
    )
    assert lean["direction"] == "away_from_identified_risk"
    assert LOCK_UNKNOWN_PHRASE in lean["unresolved"]
    _check_no_forbidden(lean, where="failed-lock lean")


def test_build_report_with_lock_stores_matching_lean():
    """build_report with a determined lock check stores the R1
    conclusion (no lean key) and the lock record, and the D4 lean
    computed directly from the stored data drops the lock-unknown
    phrase — the build-time conclusion and the stored-record
    derivation cannot disagree. The R1 direction agrees with the
    lean's direction."""
    from decimal import Decimal

    from tailproof.market import MarketSummary
    from tailproof.report import LiquidityObservation

    resolution = _resolution()
    market = MarketSummary(
        pool=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13",
        trade_count=3, volume_usd=Decimal("1234.50"),
        volume_complete=True, volume_data_quality="ok",
        pages_fetched=1, current_price_usd="0.001",
        current_fdv_usd="100000", current_reserve_in_usd="50000",
        current_as_of="CURRENT (pool state at check time, not history)",
        error=None)
    observation = LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification="EXACT",
        classification_reasons=[],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=True, deposit_detection_verified=True,
        boundary_verified_onchain_last=True,
        lp_event_count=0, unknown_event_count=0,
        error=None,
        evidence_refs=["sigboundary", JOB_POOL])
    report = build_report(
        resolution=resolution, market_summaries=[market],
        observations=[observation], evidence_entries=[],
        solana_mint=_mint(),
        liquidity_lock=_lock_record(pools=[_lock_pool(status="locked")]),
    )
    assert report.verdict == CHECKS_RUN
    assert report.data["verdict"] == CHECKS_RUN
    assert "lean" not in report.data["conclusion"]
    lean = _lean(report.data)
    assert lean["direction"] == "away_from_identified_risk"
    assert LOCK_UNKNOWN_PHRASE not in lean["unresolved"]
    assert report.data["liquidity_lock"]["pools_determined"] == 1
    assert conclusion_from_report_data(report.data)["direction"] == (
        lean["direction"]
    )
    _check_no_forbidden(lean, where="build_report locked lean")


# -- build_report integration ---------------------------------------------------

def test_build_report_stores_lean_without_changing_verdict():
    """build_report stores the R1 conclusion (no lean key) in the
    report JSON, the verdict is untouched, and the D4 lean is
    still computable directly from the stored data — the
    stored-dict builder agrees exactly."""
    from decimal import Decimal

    from tailproof.market import MarketSummary
    from tailproof.report import LiquidityObservation

    resolution = _resolution()
    market = MarketSummary(
        pool=JOB_POOL, token_mint=JOB_MINT,
        from_iso="2026-10-27T19:13", to_iso="2026-10-28T19:13",
        trade_count=3, volume_usd=Decimal("1234.50"),
        volume_complete=True, volume_data_quality="ok",
        pages_fetched=1, current_price_usd="0.001",
        current_fdv_usd="100000", current_reserve_in_usd="50000",
        current_as_of="CURRENT (pool state at check time, not history)",
        error=None)
    observation = LiquidityObservation(
        pool=JOB_POOL, token_mint=JOB_MINT,
        horizon_iso="2026-10-28T19:13:28Z",
        boundary_tx_hash="sigboundary",
        boundary_liquidity_usd="131333.00", side_gap_pct="0.95",
        data_quality="ok", classification="EXACT",
        classification_reasons=[],
        classification_version="2026-12-03.3",
        limitation="boundary balance is the liquidity seconds before T",
        walk_complete=True, deposit_detection_verified=True,
        boundary_verified_onchain_last=True,
        lp_event_count=0, unknown_event_count=0,
        error=None,
        evidence_refs=["sigboundary", JOB_POOL])
    report = build_report(
        resolution=resolution, market_summaries=[market],
        observations=[observation], evidence_entries=[],
        solana_mint=_mint(),
    )
    assert report.verdict == CHECKS_RUN
    assert report.data["verdict"] == CHECKS_RUN
    assert report.data["conclusion"]["assessment"] == "Inconclusive"
    assert "lean" not in report.data["conclusion"]
    lean = _lean(report.data)
    assert lean["direction"] == "away_from_identified_risk"
    assert conclusion_from_report_data(report.data)["direction"] == (
        "away_from_identified_risk"
    )
    _check_no_forbidden(lean, where="build_report lean")
