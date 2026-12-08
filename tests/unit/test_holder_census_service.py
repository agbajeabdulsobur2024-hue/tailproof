"""Tests for the holder-census wiring in the service layer —
SYNTHETIC fixtures + stub clients only. Covered: the census is
collected on the normal path (after the largest-accounts read)
and on the degraded path (DAS needs no CoinGecko data); a fresh
prior record is reused with zero DAS calls and a stale one is
re-fetched; no DAS client means no census lookup ran; a failing
DAS lookup is a failed record, never a crash; the DAS client is
built from the RPC URL only for a Helius host. They are NOT
historical validation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tailproof.experiments.evidence import EvidenceStore
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
)
from tailproof.service import (
    _build_das_client,
    _collect_holder_census,
    check_mint,
)

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
# Page 1 is a genuinely full page (1000 accounts, the DAS limit):
# A (300,000 + 200,000), B (300,000) and 997 one-unit accounts of
# a filler owner — so the walk must fetch page 2. Page 2 is short
# (C 200,000 + D 0). Non-zero sum 1,000,997; holders A, B, C and
# the filler owner = 4; accounts 1,002; zero-balance 1.
SUPPLY = 1_000_997

OWNER_A = "OwnerA11111111111111111111111111111111111"
OWNER_B = "OwnerB11111111111111111111111111111111111"
OWNER_C = "OwnerC11111111111111111111111111111111111"
OWNER_D = "OwnerD11111111111111111111111111111111111"
OWNER_FILLER = "OwnerFiller11111111111111111111111111111"


def _account(address, owner, amount):
    return {
        "address": address,
        "mint": JOB_MINT,
        "owner": owner,
        "amount": amount,
        "delegated_amount": 0,
        "frozen": False,
    }


def _pages():
    page1 = [
        _account("acct-a1", OWNER_A, 300_000),
        _account("acct-a2", OWNER_A, 200_000),
        _account("acct-b1", OWNER_B, 300_000),
    ]
    page1 += [
        _account(f"acct-f{i:03d}", OWNER_FILLER, 1)
        for i in range(997)
    ]
    page2 = [
        _account("acct-c1", OWNER_C, 200_000),
        _account("acct-d1", OWNER_D, 0),
    ]
    assert len(page1) == 1000
    return {1: page1, 2: page2}


class FakeDas:
    """Scripted DAS client: pages by number, full first page."""

    def __init__(self, *, fail=False):
        self.fail = fail
        self.calls: list[tuple] = []

    def get_token_accounts(self, mint, *, page, limit):
        self.calls.append((mint, page, limit))
        if self.fail:
            raise RuntimeError("DAS transport failed")
        return {
            "last_indexed_slot": 478914654,
            "total": limit,
            "limit": limit,
            "token_accounts": list(_pages().get(page, [])),
        }


class StubRpc:
    """Minimal RPC stub: mint facts + largest accounts only."""

    def __init__(self, *, supply=SUPPLY, largest=True, rpc_url=None):
        self._supply = supply
        self._largest = largest
        self.rpc_url = rpc_url

    def get_mint_info(self, mint):
        return {
            "supply": self._supply,
            "decimals": 6,
            "is_initialized": True,
            "mint_authority": None,
            "freeze_authority": None,
            "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        }

    def get_token_largest_accounts(self, mint):
        if not self._largest:
            return None
        return {
            "slot": 478914654,
            "accounts": [
                {"address": "acct-a1", "amount": 300_000, "decimals": 6,
                 "ui_amount": 0.3},
            ],
        }


class StubCoinGecko:
    """Minimal CoinGecko stub: one identified-only pool, so the
    normal path stops at 'no measurable pool' without Route C."""

    def __init__(self):
        pass

    def get_token(self, network, mint):
        return {"name": "JOB", "symbol": "JOB", "decimals": 6}

    def get_token_pools(self, mint, **kw):
        pool = TokenPool(
            address=JOB_POOL, name="JOB / USDC", dex="pumpswap",
            base_token_address=JOB_MINT, quote_token_address=USDC,
            pool_created_at="2026-10-27T19:13:00Z",
            fdv_usd="100000", reserve_in_usd="50000",
            queried_mint=JOB_MINT)
        return TokenPoolsResult(mint=mint, pools=[pool],
                                pages_fetched=1, complete=True)


def _fresh_prior_record():
    return {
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


# -- _collect_holder_census ----------------------------------------------

def test_collect_returns_none_without_a_das_client():
    assert _collect_holder_census(None, JOB_MINT) is None
    assert _collect_holder_census(object(), JOB_MINT) is None


def test_collect_returns_a_failed_record_on_das_failure():
    record = _collect_holder_census(
        FakeDas(fail=True), JOB_MINT, supply=SUPPLY
    )
    assert record is not None
    assert record["status"] == "failed"
    assert record["holder_count"] is None
    assert "holder-census walk failed" in record["error"]


def test_collect_passes_supply_for_the_cross_check():
    das = FakeDas()
    record = _collect_holder_census(das, JOB_MINT, supply=SUPPLY)
    assert record["status"] == "complete"
    assert record["holder_count"] == 4
    assert record["supply_match"] is True


# -- _build_das_client -----------------------------------------------------

def test_build_das_client_only_for_a_helius_host():
    class Rpc:
        def __init__(self, url):
            self.rpc_url = url

    client = _build_das_client(Rpc(
        "https://mainnet.helius-rpc.com/?api-key=x"))
    assert client is not None
    assert client.rpc_url.startswith("https://mainnet.helius-rpc.com/")
    # The public endpoint does not serve DAS: no lookup is
    # attempted there, and no slow doomed retry is burned.
    assert _build_das_client(Rpc(
        "https://api.mainnet-beta.solana.com")) is None
    assert _build_das_client(Rpc(None)) is None
    assert _build_das_client(object()) is None


# -- check_mint: normal path -----------------------------------------------

def test_normal_path_collects_the_census(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das
    )
    assert outcome.status == "completed"
    census = outcome.report.data["holder_census"]
    assert census is not None
    assert census["status"] == "complete"
    assert census["holder_count"] == 4
    assert census["supply_match"] is True
    fact = next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "holder_count"
    )
    assert fact["classification"] == "OBSERVED"
    assert "4 holders" in fact["value"]


def test_normal_path_without_a_das_client_has_no_census(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()  # no rpc_url: no DAS client can be built
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store)
    assert outcome.status == "completed"
    assert outcome.report.data["holder_census"] is None
    fact = next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "holder_count"
    )
    assert fact["classification"] == "UNKNOWN"
    assert "no holder-census lookup ran" in fact["value"]


def test_normal_path_reuses_a_fresh_prior_record(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        prior_census_record=_fresh_prior_record(),
    )
    assert outcome.status == "completed"
    assert das.calls == []
    census = outcome.report.data["holder_census"]
    assert census["holder_count"] == 3
    assert census["retrieved_from"] == "prior_investigation_record"
    # DEFECT-1: the reused record's distribution survives into
    # the fresh report — never 0.00% shares.
    assert [d["owner"] for d in census["distribution"]] == [
        OWNER_A, OWNER_B, OWNER_C,
    ]
    assert census["top_10_share_pct"] is not None
    assert census["top_10_share_pct"] > 99.0
    assert census["supply_raw"] == SUPPLY


def test_normal_path_refetches_a_stale_prior_record(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    stale = _fresh_prior_record()
    stale["observed_at_utc"] = (
        datetime.now(timezone.utc) - timedelta(hours=25)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        prior_census_record=stale,
    )
    assert outcome.status == "completed"
    assert len(das.calls) == 2
    assert outcome.report.data["holder_census"]["holder_count"] == 4


# -- check_mint: degraded path ----------------------------------------------

def test_degraded_path_collects_the_census(tmp_path):
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=None, rpc=rpc, store=store, das=das,
        coingecko_block_reason="budget block",
    )
    # No get_program_accounts on the stub: the legacy
    # could_not_run path — the census still ran (DAS needs no
    # CoinGecko data).
    assert outcome.status == "could_not_run"
    census = outcome.report.data["holder_census"]
    assert census is not None
    assert census["status"] == "complete"
    assert census["holder_count"] == 4
    fact = next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "holder_count"
    )
    assert fact["classification"] == "OBSERVED"


def test_degraded_path_reuses_a_fresh_prior_record(tmp_path):
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=None, rpc=rpc, store=store, das=das,
        coingecko_block_reason="budget block",
        prior_census_record=_fresh_prior_record(),
    )
    assert das.calls == []
    assert outcome.report.data["holder_census"]["holder_count"] == 3
