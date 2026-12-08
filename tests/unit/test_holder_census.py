"""Unit tests for the holder census (Helius DAS getTokenAccounts)
— SYNTHETIC fixtures only. These prove the census groups by
owner, excludes zero balances, stops on a short page (never on
the ``total`` field), stops on an empty page, cross-checks the
supply, reuses a fresh completed record for 24 hours, and
resumes from a checkpoint. They are NOT historical validation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tailproof.identity.census import (
    CENSUS_REUSE_MAX_AGE_HOURS,
    _is_fresh,
    resolve_holder_census,
    validate_completed_census_record,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"

# Synthetic owners: A holds 500,000 across two accounts, B holds
# 300,000, C holds 200,000, D holds nothing (zero-balance account).
# Supply 1,000,000 — the non-zero sum matches exactly.
OWNER_A = "OwnerA11111111111111111111111111111111111"
OWNER_B = "OwnerB11111111111111111111111111111111111"
OWNER_C = "OwnerC11111111111111111111111111111111111"
OWNER_D = "OwnerD11111111111111111111111111111111111"
SUPPLY = 1_000_000


def _account(address, owner, amount):
    return {
        "address": address,
        "mint": JOB_MINT,
        "owner": owner,
        "amount": amount,
        "delegated_amount": 0,
        "frozen": False,
    }


def _page1():
    # A full page of 1000 accounts is unrealistic to spell out;
    # the page-size behaviour is tested with small limits via
    # FakeDas below (limit is a parameter of the walk call).
    return [
        _account("acct-a1", OWNER_A, 300_000),
        _account("acct-a2", OWNER_A, 200_000),
        _account("acct-b1", OWNER_B, 300_000),
    ]


def _page2():
    return [
        _account("acct-c1", OWNER_C, 200_000),
        _account("acct-d1", OWNER_D, 0),
    ]


class FakeDas:
    """Scripted DAS client: pages by number, or raises."""

    def __init__(self, pages=None, *, fail_on_page=None):
        # pages: {page_number: [accounts]}; a missing page is [].
        self.pages = dict(pages or {})
        self.fail_on_page = fail_on_page
        self.calls: list[tuple] = []

    def get_token_accounts(self, mint, *, page, limit):
        self.calls.append((mint, page, limit))
        if self.fail_on_page is not None and page == self.fail_on_page:
            raise RuntimeError("DAS transport failed")
        accounts = self.pages.get(page, [])
        # The probe's trap, scripted: total reports the limit.
        return {
            "last_indexed_slot": 478914654,
            "total": limit,
            "limit": limit,
            "token_accounts": list(accounts),
        }


def _fresh_record(**overrides):
    record = {
        "status": "complete",
        "mint": JOB_MINT,
        "holder_count": 3,
        "account_count": 5,
        "zero_balance_account_count": 1,
        "distinct_owners_all": 4,
        "non_zero_supply_sum_raw": SUPPLY,
        "supply": SUPPLY,
        "supply_match": True,
        "supply_known": True,
        "top_owners": [
            {"owner": OWNER_A, "amount_raw": 500_000,
             "account_addresses": ["acct-a1", "acct-a2"]},
            {"owner": OWNER_B, "amount_raw": 300_000,
             "account_addresses": ["acct-b1"]},
            {"owner": OWNER_C, "amount_raw": 200_000,
             "account_addresses": ["acct-c1"]},
        ],
        "pages_walked": 2,
        "pages_walked_this_run": 0,
        "walk_complete": True,
        "last_indexed_slot": 478914654,
        "observed_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "retrieved_from": "live_walk",
        "error": None,
    }
    record.update(overrides)
    return record


def _observed_hours_ago(hours):
    return (
        datetime.now(timezone.utc) - timedelta(hours=hours)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


# -- the walk ---------------------------------------------------------------

def test_complete_walk_groups_by_owner_and_excludes_zero_balances():
    das = FakeDas({1: _page1(), 2: _page2()})
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=SUPPLY, limit=3
    )
    assert record["status"] == "complete"
    assert record["walk_complete"] is True
    assert record["pages_walked"] == 2
    assert record["pages_walked_this_run"] == 2
    assert record["walk_attempts"] == 1
    # Holder count is the distinct-owner NON-ZERO count (3), not
    # the raw account count (5) and not the all-owners count (4).
    assert record["holder_count"] == 3
    assert record["account_count"] == 5
    assert record["zero_balance_account_count"] == 1
    assert record["distinct_owners_all"] == 4
    assert record["non_zero_supply_sum_raw"] == SUPPLY
    assert record["supply_match"] is True
    assert record["supply_known"] is True
    assert record["error"] is None
    # Owner A is summed across its two accounts; top owners are
    # ranked by balance, largest first.
    top = record["top_owners"]
    assert [(t["owner"], t["amount_raw"]) for t in top] == [
        (OWNER_A, 500_000),
        (OWNER_B, 300_000),
        (OWNER_C, 200_000),
    ]
    assert top[0]["account_addresses"] == ["acct-a1", "acct-a2"]
    assert record["retrieved_from"] == "live_walk"


def test_supply_mismatch_checkpoint_is_not_resumed(tmp_path):
    # DEFECT-1 (8 Dec 2026): a supply-mismatch record is
    # "incomplete" AND walk_complete — resuming it as an
    # unfinished walk certifies the stale run-1 totals as a
    # fresh complete census. Run 2 must re-walk from page 1
    # and certify the FRESH count, never the stale one.
    das = FakeDas({1: _page1(), 2: _page2()})
    ckpt = tmp_path / "checkpoints"
    first = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=999_999, limit=3,
        checkpoint_dir=ckpt,
    )
    assert first["status"] == "incomplete"
    assert first["walk_complete"] is True
    assert first["holder_count"] is None
    # On-chain data changes between runs: OwnerB empties, so
    # the true holder count drops from 3 to 2 (A and C only).
    das.pages[1] = [
        _account("acct-a1", OWNER_A, 300_000),
        _account("acct-a2", OWNER_A, 200_000),
        _account("acct-b1", OWNER_B, 0),
    ]
    das.pages[2] = [
        _account("acct-c1", OWNER_C, 200_000),
        _account("acct-d1", OWNER_D, 0),
    ]
    calls_before_second = len(das.calls)
    second = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=700_000, limit=3,
        checkpoint_dir=ckpt,
    )
    # Run 2 re-walked from page 1 — pages 1 and 2 were re-read,
    # not just the next page after the run-1 checkpoint.
    assert [call[1] for call in das.calls[calls_before_second:]] == [1, 2]
    assert second["status"] == "complete"
    assert second["retrieved_from"] == "live_walk"
    assert second["walk_attempts"] == 1
    # The FRESH count (2), never the stale run-1 count (3).
    assert second["holder_count"] == 2
    assert second["non_zero_supply_sum_raw"] == 700_000
    assert second["supply_match"] is True


class RetryingFakeDas(FakeDas):
    """First walk sees a torn page 1 (OwnerB short by 1, as if
    a transfer crossed a page boundary mid-walk); every later
    walk sees the settled pages."""

    def get_token_accounts(self, mint, *, page, limit):
        torn = len(self.calls) < 2  # first walk only
        result = super().get_token_accounts(
            mint, page=page, limit=limit
        )
        if torn and page == 1:
            result = {
                **result,
                "token_accounts": [
                    _account("acct-a1", OWNER_A, 300_000),
                    _account("acct-a2", OWNER_A, 200_000),
                    _account("acct-b1", OWNER_B, 299_999),
                ],
            }
        return result


def test_supply_mismatch_retries_once_from_page_one():
    das = RetryingFakeDas({1: _page1(), 2: _page2()})
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=SUPPLY, limit=3
    )
    assert record["status"] == "complete"
    assert record["holder_count"] == 3
    assert record["supply_match"] is True
    assert record["walk_attempts"] == 2
    # The retry re-walked from page 1, not from the next page
    # after the mismatched walk.
    assert [call[1] for call in das.calls] == [1, 2, 1, 2]
    assert record["pages_walked"] == 2
    assert record["pages_walked_this_run"] == 4


def test_walk_stops_on_short_page_and_never_trusts_total():
    # Page 1 is full (limit 3) and reports total=3; page 2 is
    # short. The walk must still fetch page 2 — total=3 is the
    # limit, not the true total — and must stop there.
    das = FakeDas({1: _page1(), 2: _page2()})
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=SUPPLY, max_pages=50, limit=3
    )
    assert record["status"] == "complete"
    assert [call[1] for call in das.calls] == [1, 2]
    assert record["pages_walked"] == 2


def test_walk_stops_on_empty_page():
    # A full first page, then an empty page: the walk is complete
    # (the Helius V2 lesson — an empty page terminates, a
    # pagination key alone never does).
    das = FakeDas({1: _page1(), 2: []})
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=800_000, limit=3
    )
    assert record["status"] == "complete"
    assert record["walk_complete"] is True
    assert record["pages_walked"] == 2
    assert record["holder_count"] == 2  # A and B only
    assert record["non_zero_supply_sum_raw"] == 800_000


def test_first_page_empty_is_a_complete_empty_census():
    das = FakeDas({1: []})
    record = resolve_holder_census(das, JOB_MINT, pace_s=0)
    assert record["status"] == "complete"
    assert record["holder_count"] == 0
    assert record["account_count"] == 0
    assert record["supply_match"] is None
    assert record["supply_known"] is False


def test_page_budget_stops_the_walk_as_incomplete(tmp_path):
    das = FakeDas({1: _page1(), 2: _page2(), 3: _page1()})
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=SUPPLY, max_pages=1, limit=3,
        checkpoint_dir=tmp_path / "checkpoints",
    )
    assert record["status"] == "incomplete"
    assert record["holder_count"] is None
    assert "budget" in (record["error"] or "")
    assert record["pages_walked"] == 1
    assert len(das.calls) == 1


def test_checkpoint_resume_completes_across_runs(tmp_path):
    das = FakeDas({1: _page1(), 2: _page2()})
    ckpt = tmp_path / "checkpoints"
    first = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=SUPPLY, max_pages=1, limit=3,
        checkpoint_dir=ckpt,
    )
    assert first["status"] == "incomplete"
    assert len(das.calls) == 1
    second = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=SUPPLY, max_pages=50, limit=3,
        checkpoint_dir=ckpt,
    )
    assert second["status"] == "complete"
    # The second run resumed at page 2 — page 1 was not re-walked.
    assert [call[1] for call in das.calls] == [1, 2]
    assert second["holder_count"] == 3
    assert second["non_zero_supply_sum_raw"] == SUPPLY
    assert second["supply_match"] is True


def test_das_failure_mid_walk_is_failed_never_a_crash(tmp_path):
    das = FakeDas({1: _page1()}, fail_on_page=2)
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=SUPPLY, limit=3,
        checkpoint_dir=tmp_path / "checkpoints",
    )
    assert record["status"] == "failed"
    assert record["holder_count"] is None
    assert "walk failed" in (record["error"] or "")
    assert record["pages_walked"] == 1


def test_top_owners_are_bounded_to_100():
    accounts = [
        _account(f"acct-{i:03d}", f"Owner{i:03d}11111111111111111111111",
                 1000 + i)
        for i in range(150)
    ]
    das = FakeDas({1: accounts})
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=sum(1000 + i for i in range(150))
    )
    assert record["status"] == "complete"
    assert record["holder_count"] == 150
    assert len(record["top_owners"]) == 100
    assert record["top_owners"][0]["amount_raw"] == 1000 + 149


# -- supply cross-check -----------------------------------------------------

def test_supply_mismatch_is_incomplete_with_no_holder_count():
    das = FakeDas({1: _page1(), 2: _page2()})
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, supply=999_999, limit=3
    )
    assert record["status"] == "incomplete"
    assert record["holder_count"] is None
    assert record["supply_match"] is False
    assert "supply cross-check failed" in (record["error"] or "")
    assert "1,000,000" in (record["error"] or "")
    assert "999,999" in (record["error"] or "")
    # The retry also mismatched, so the census stays incomplete
    # — honestly — and the retry is recorded in the record.
    assert record["walk_attempts"] == 2
    assert [call[1] for call in das.calls] == [1, 2, 1, 2]


def test_supply_unknown_completes_without_a_cross_check():
    das = FakeDas({1: _page1(), 2: _page2()})
    record = resolve_holder_census(das, JOB_MINT, pace_s=0, limit=3)
    assert record["status"] == "complete"
    assert record["holder_count"] == 3
    assert record["supply_match"] is None
    assert record["supply_known"] is False


# -- reuse rule -------------------------------------------------------------

def test_fresh_prior_record_is_reused_with_zero_calls():
    das = FakeDas({1: _page1(), 2: _page2()})
    prior = _fresh_record()
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, prior_census_record=prior,
        supply=SUPPLY,
    )
    assert record["status"] == "complete"
    assert record["holder_count"] == 3
    assert record["retrieved_from"] == "prior_investigation_record"
    assert record["pages_walked_this_run"] == 0
    assert das.calls == []
    # The distribution the prior record carried survives reuse.
    assert [o["owner"] for o in record["top_owners"]] == [
        OWNER_A, OWNER_B, OWNER_C,
    ]


def _normalized_prior_record(**overrides):
    """A prior record in the NORMALIZED form Postgres stores:
    the top-owner list is ``distribution`` and the supply is
    ``supply_raw`` — there is no ``top_owners`` / ``supply``
    key. This is the exact shape of the stored record for
    investigation 5342e838… whose reuse lost the distribution
    (DEFECT-1, 8 Dec 2026)."""
    record = {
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
             "account_addresses": ["acct-a1", "acct-a2"],
             "is_pool_vault": False, "vault_label": None},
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
        "pages_walked_this_run": 0,
        "walk_attempts": 1,
        "retrieved_from": "live_walk",
        "observed_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "error": None,
    }
    record.update(overrides)
    return record


def test_reused_normalized_prior_record_keeps_distribution():
    """DEFECT-1: a stored (normalized) prior record is reused
    with its distribution and supply intact — no live walk,
    and the record the report re-normalizes still carries the
    top owners and supply_raw."""
    class NoDas:
        def get_token_accounts(self, *args, **kwargs):
            raise AssertionError("reuse must not walk")

    record = resolve_holder_census(
        NoDas(), JOB_MINT, pace_s=0,
        prior_census_record=_normalized_prior_record(),
        supply=SUPPLY,
    )
    assert record["status"] == "complete"
    assert record["holder_count"] == 3
    assert record["retrieved_from"] == "prior_investigation_record"
    assert record["pages_walked_this_run"] == 0
    assert [o["owner"] for o in record["distribution"]] == [
        OWNER_A, OWNER_B, OWNER_C,
    ]
    assert [o["amount_raw"] for o in record["distribution"]] == [
        500_000, 300_000, 200_000,
    ]
    assert record["supply_raw"] == SUPPLY
    assert record["top_10_share_pct"] == 100.0
    assert record["long_tail_share_pct"] == 0.0


def test_distribution_less_prior_record_is_rewalked_not_reused():
    """DEFECT-1 fallback: a cached copy that names holders but
    carries no owner list (neither ``top_owners`` nor
    ``distribution``) is NEVER reused as-is — the walk runs
    instead, so no report can render its distribution as
    0.00% shares."""
    das = FakeDas({1: _page1(), 2: _page2()})
    # The distribution-less cached copy: holders named, but
    # neither ``top_owners`` nor ``distribution`` carried.
    prior = _fresh_record(top_owners=[])
    prior.pop("distribution", None)
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, prior_census_record=prior,
        supply=SUPPLY, limit=3,
    )
    assert record["retrieved_from"] == "live_walk"
    assert len(das.calls) == 2
    assert record["status"] == "complete"
    assert record["holder_count"] == 3
    assert [o["owner"] for o in record["top_owners"]] == [
        OWNER_A, OWNER_B, OWNER_C,
    ]


def test_carries_distribution_gate():
    from tailproof.identity.census import _carries_distribution

    assert _carries_distribution(_fresh_record()) is True
    assert _carries_distribution(_normalized_prior_record()) is True
    assert _carries_distribution(
        _fresh_record(top_owners=[], distribution=None)) is False
    # Zero holders: nothing to distribute, so an empty list is
    # not a loss and the record stays reusable.
    assert _carries_distribution(
        _fresh_record(holder_count=0, top_owners=[])) is True
    assert _carries_distribution(None) is False
    assert _carries_distribution("not-a-record") is False


def test_stale_prior_record_is_refetched():
    das = FakeDas({1: _page1(), 2: _page2()})
    prior = _fresh_record(
        observed_at_utc=_observed_hours_ago(
            CENSUS_REUSE_MAX_AGE_HOURS + 1
        )
    )
    record = resolve_holder_census(
        das, JOB_MINT, pace_s=0, prior_census_record=prior,
        supply=SUPPLY, limit=3,
    )
    assert record["retrieved_from"] == "live_walk"
    assert len(das.calls) == 2
    assert record["holder_count"] == 3


def test_invalid_prior_records_are_refetched():
    for bad in (
        _fresh_record(mint="OtherMint11111111111111111111111111111"),
        _fresh_record(status="incomplete", holder_count=None),
        _fresh_record(holder_count=None),
        _fresh_record(observed_at_utc=None),
        "not-a-record",
    ):
        das = FakeDas({1: _page1(), 2: _page2()})
        record = resolve_holder_census(
            das, JOB_MINT, pace_s=0, prior_census_record=bad,
            supply=SUPPLY, limit=3,
        )
        assert record["retrieved_from"] == "live_walk"
        assert len(das.calls) == 2


def test_freshness_boundary_is_inclusive_at_24_hours():
    now = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
    exactly_24h = _fresh_record(
        observed_at_utc="2026-12-07T12:00:00Z"
    )
    assert _is_fresh(exactly_24h, now=now) is True
    just_over = _fresh_record(
        observed_at_utc="2026-12-07T11:59:59Z"
    )
    assert _is_fresh(just_over, now=now) is False
    assert _is_fresh(_fresh_record(observed_at_utc="not-a-time"),
                     now=now) is False
    assert _is_fresh(_fresh_record(observed_at_utc=None),
                     now=now) is False


# -- validation + never-raises ----------------------------------------------

def test_validate_completed_census_record():
    assert validate_completed_census_record(_fresh_record(), JOB_MINT)
    assert not validate_completed_census_record(
        _fresh_record(mint="OtherMint11111111111111111111111111111"),
        JOB_MINT)
    assert not validate_completed_census_record(
        _fresh_record(status="failed", holder_count=None), JOB_MINT)
    assert not validate_completed_census_record(
        _fresh_record(holder_count=None), JOB_MINT)
    assert not validate_completed_census_record(
        _fresh_record(holder_count=-1), JOB_MINT)
    assert not validate_completed_census_record(
        _fresh_record(observed_at_utc=""), JOB_MINT)
    assert not validate_completed_census_record(None, JOB_MINT)
    assert not validate_completed_census_record("record", JOB_MINT)


def test_bad_mint_raises_value_error_only():
    das = FakeDas({1: _page1()})
    with pytest.raises(ValueError, match="mint address is empty"):
        resolve_holder_census(das, "   ", pace_s=0)


def test_client_without_lookup_is_not_attempted():
    record = resolve_holder_census(object(), JOB_MINT, pace_s=0)
    assert record["status"] == "not_attempted"
    assert record["holder_count"] is None
    assert "no holder census ran" in (record["error"] or "")
