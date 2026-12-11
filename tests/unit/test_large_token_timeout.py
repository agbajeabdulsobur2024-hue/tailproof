"""Large-token investigation timeout fix (11 Dec 2026 validation).

Five large tokens (mSOL, bSOL, rhea, chex, HNT) hit the 600s
investigation timeout with no report: each optional identity stage
was individually page-bounded, but the bounds summed far beyond
600s, and pool-creation walks were bounded per pool (200 pages)
with no shared total, so N busy pools meant N x 200 sequential
pages. These tests pin: the shared pool-creation page budget with
honest incomplete labelling and resume; small-token behaviour
unchanged when budgets do not bind; and the investigation time
budget scaling optional-stage caps (disclosed in report errors)
while the core still produces a report.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tailproof import service
from tailproof.identity.liquidity_lock import resolve_liquidity_lock
from tailproof.identity.pool_creation import resolve_pool_creations
from tailproof.identity.transfer_trace import resolve_transfer_trace
from tailproof.liquidity.walk import walk_pool_vaults

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


class EndlessRpc:
    """Every pool has endless full signature pages."""

    def __init__(self):
        self.calls = []

    def get_signatures_for_address(self, address, limit=1000,
                                   before=None, until=None):
        self.calls.append(address)
        start = 0
        if before is not None:
            start = int(before.rsplit("-", 1)[1]) + 1
        return [
            {"signature": f"{address}-{start + i}", "slot": 1,
             "blockTime": 1}
            for i in range(limit)
        ]

    def get_transaction(self, signature,
                        max_supported_transaction_version=1):
        return {}


def _pools(n):
    return [
        {"address": f"Pool{i}", "dex": "orca",
         "pool_created_at": "2026-10-27T19:13:28Z"}
        for i in range(n)
    ]


def test_pool_creations_shared_budget_caps_total_pages():
    rpc = EndlessRpc()
    record = resolve_pool_creations(
        rpc, _pools(5), mint=MINT,
        max_pages_per_pool=10, max_pages_total=25, pace_s=0,
    )
    assert record["pages_walked_this_run"] == 25
    assert record["pages_budget_total"] == 25
    assert record["status"] == "incomplete"
    assert record["attested_count"] == 0
    assert record["pool_count"] == 5
    entries = list(record["pools"].values())
    assert all(e["status"] == "incomplete" for e in entries)
    # Pools beyond the shared budget were not walked, say so, and
    # keep a resume cursor slot.
    unwalked = [e for e in entries if e["pages_walked_this_run"] == 0]
    assert len(unwalked) == 2
    assert all("shared" in e["error"] for e in unwalked)
    assert all("cursor" in e for e in entries)


def test_pool_creations_shared_budget_resumes_next_run():
    rpc = EndlessRpc()
    first = resolve_pool_creations(
        rpc, _pools(5), mint=MINT,
        max_pages_per_pool=10, max_pages_total=25, pace_s=0,
    )
    second = resolve_pool_creations(
        rpc, _pools(5), mint=MINT,
        max_pages_per_pool=10, max_pages_total=25, pace_s=0,
        prior_record=first,
    )
    assert second["pages_walked_this_run"] == 25
    total = sum(e["pages_walked"] for e in second["pools"].values())
    assert total == 50


def test_pool_creations_small_token_unchanged_when_budget_not_binding():
    class ShortRpc(EndlessRpc):
        def get_signatures_for_address(self, address, limit=1000,
                                       before=None, until=None):
            self.calls.append(address)
            return [{"signature": f"{address}-0", "slot": 1,
                     "blockTime": 1}]

    record = resolve_pool_creations(
        ShortRpc(), _pools(2), mint=MINT, pace_s=0,
    )
    assert record["pages_walked_this_run"] == 2
    assert all(
        "shared" not in (e["error"] or "")
        for e in record["pools"].values()
    )


def test_budget_scaling_only_bites_when_time_is_short():
    roomy = service._InvestigationBudget(420.0)
    assert roomy.scaled("creator walk", 200, 0.6) == 200
    roomy.confirm("creator walk", {"status": "complete"})
    assert roomy.errors == []

    tight = service._InvestigationBudget(60.0)
    assert tight.scaled("creator walk", 200, 0.6) in (99, 100)
    # Pending until confirm: nothing disclosed yet.
    assert tight.errors == []
    tight.confirm("creator walk", {"status": "incomplete"})
    assert len(tight.errors) == 1
    assert "partial" in tight.errors[0]

    # Exhausted: expensive stages scale to 0 (skip), no floor
    # authorising live work.
    exhausted = service._InvestigationBudget(0.0)
    assert exhausted.scaled(
        "holder census", 50, service._UNIT_CENSUS_PAGE_S) == 0
    assert exhausted.scaled(
        "transfer trace", 1000,
        service._UNIT_TRACE_SIGNATURE_S) == 0
    assert exhausted.scaled(
        "liquidity lock", 10, service._UNIT_LIQUIDITY_POOL_S) == 0
    # Cheap stages keep a 1-unit floor for zero-call reuse.
    assert exhausted.scaled(
        "creator walk", 200, service._UNIT_CREATOR_PAGE_S,
        floor=1) == 1


def test_unit_estimates_include_multipliers():
    # Census walks up to 2x its page cap (supply-mismatch retry).
    assert service._UNIT_CENSUS_PAGE_S == 4.0
    # Liquidity lock: up to 10 DAS pages per pool at 2.0s.
    assert service._UNIT_LIQUIDITY_POOL_S == 20.0
    # Pool creations: page + per-completed-pool tx fetch.
    assert service._UNIT_POOL_CREATION_PAGE_S >= 1.0
    budget = service._InvestigationBudget(100.0)
    assert budget.scaled(
        "holder census", 50, service._UNIT_CENSUS_PAGE_S) in (24, 25)
    budget = service._InvestigationBudget(100.0)
    assert budget.scaled(
        "liquidity lock", 10, service._UNIT_LIQUIDITY_POOL_S) in (4, 5)


def test_owner_scan_split_sizing_does_not_double_claim():
    budget = service._InvestigationBudget(120.0)
    batches = budget.scaled(
        "owner scan", 500, service._UNIT_OWNER_BATCH_S, share=0.5)
    census = budget.scaled(
        "owner-scan census", 50, service._UNIT_CENSUS_PAGE_S,
        share=0.5)
    # Together they fit the 120s remaining, not 120s each.
    total = (batches * service._UNIT_OWNER_BATCH_S
             + census * service._UNIT_CENSUS_PAGE_S)
    assert total <= 120.0
    assert batches in (99, 100)
    assert census in (14, 15)


def test_conditional_disclosure_complete_vs_incomplete():
    # Reduced cap but stage completed (reuse / short walk):
    # no partial-coverage claim.
    budget = service._InvestigationBudget(10.0)
    budget.scaled("holder census", 50, service._UNIT_CENSUS_PAGE_S)
    budget.confirm("holder census", {"status": "complete"})
    assert budget.errors == []
    # No re-walk happened (record None): owner-census reduction
    # is dropped, not disclosed.
    budget.scaled(
        "owner-scan census", 50, service._UNIT_CENSUS_PAGE_S)
    budget.confirm("owner-scan census", None)
    assert budget.errors == []
    # Incomplete and skipped stages are disclosed.
    budget.scaled("liquidity lock", 10,
                  service._UNIT_LIQUIDITY_POOL_S)
    budget.confirm("liquidity lock", {"status": "incomplete"})
    budget.scaled("transfer trace", 1000,
                  service._UNIT_TRACE_SIGNATURE_S)
    budget.confirm("transfer trace", None, skipped=True)
    assert len(budget.errors) == 2
    assert all("partial" in e for e in budget.errors)


def test_reduction_not_disclosed_when_cap_never_bound():
    # Cap reduced (400 -> ~329 at the soft budget) but the stage
    # used far fewer units and is incomplete for another reason:
    # no time-budget disclosure.
    budget = service._InvestigationBudget()
    value = budget.scaled(
        "pool creations", 400, service._UNIT_POOL_CREATION_PAGE_S,
        floor=1)
    assert value < 400
    budget.confirm(
        "pool creations", {"status": "partial"}, used=3)
    assert budget.errors == []
    # When usage reaches the reduced cap, it is disclosed.
    budget = service._InvestigationBudget()
    value = budget.scaled(
        "pool creations", 400, service._UNIT_POOL_CREATION_PAGE_S,
        floor=1)
    budget.confirm(
        "pool creations", {"status": "incomplete"}, used=value)
    assert len(budget.errors) == 1


def test_gate_skips_unscaled_stages_when_exhausted():
    budget = service._InvestigationBudget(30.0)
    assert budget.gate("token extensions", 15.0) is True
    assert budget.gate("GeckoTerminal cross-check", 50.0) is False
    assert len(budget.errors) == 1
    assert "skipped" in budget.errors[0]


def test_elapsed_before_counts_against_budget():
    budget = service._InvestigationBudget(
        330.0, elapsed_before_s=300.0)
    assert budget.remaining_s() <= 30.0
    assert budget.scaled(
        "holder census", 50, service._UNIT_CENSUS_PAGE_S) <= 7


def test_walk_caps_reserve_tail():
    fresh = service._InvestigationBudget()
    pages, fetches = fresh.walk_caps()
    assert pages == 100  # full cap while time is ample
    assert fetches > 0
    # Past the walk deadline: skip entirely.
    late = service._InvestigationBudget(elapsed_before_s=500.0)
    assert late.walk_caps() == (0, 0)
    # Near the deadline: scaled down, both dimensions.
    near = service._InvestigationBudget(elapsed_before_s=460.0)
    pages, fetches = near.walk_caps()
    assert 0 < pages < 100
    assert 0 < fetches < 100


def test_market_core_scaled_reserves_tail():
    budget = service._InvestigationBudget(elapsed_before_s=360.0)
    pages = budget.core_scaled(
        "market summary", 200, service._UNIT_MARKET_PAGE_S)
    # Deadline 400 - 30 reserve - 360 elapsed = 10s => 20 pages.
    assert pages in (19, 20)
    exhausted = service._InvestigationBudget(elapsed_before_s=500.0)
    assert exhausted.core_scaled(
        "market summary", 200, service._UNIT_MARKET_PAGE_S) == 1


def test_transfer_trace_total_cap_across_wallets():
    class TraceRpc:
        def __init__(self):
            self.tx_fetches = 0

        def get_signatures_for_address(self, address, limit=1000,
                                       before=None, until=None):
            start = 0
            if before is not None:
                start = int(before.rsplit("-", 1)[1]) + 1
            return [
                {"signature": f"{address}-{start + i}",
                 "slot": 1, "blockTime": 1, "err": None}
                for i in range(limit)
            ]

        def get_transaction(self, signature, **kw):
            self.tx_fetches += 1
            if signature == "creation-sig":
                return {"transaction": {"message": {
                    "accountKeys": [
                        {"pubkey": "CreatorWallet", "signer": True},
                        {"pubkey": "SignerTwo", "signer": True},
                        {"pubkey": "SignerThree", "signer": True},
                    ]}}}
            return {}

    rpc = TraceRpc()
    record = resolve_transfer_trace(
        rpc, MINT,
        creator_record={
            "status": "complete", "creator": "CreatorWallet",
            "creation_signature": "creation-sig",
        },
        max_signatures=1000, max_signatures_total=10,
        pace_s=0, tx_pace_s=0,
    )
    assert len(record["targets"]) == 3
    assert record["signatures_walked_this_run"] == 10
    assert record["status"] == "incomplete"
    # Wallets beyond the shared total were not walked and say so.
    unwalked = [t for t in record["targets"]
                if t["signatures_walked_this_run"] == 0]
    assert len(unwalked) == 2
    assert all("shared" in (t["error"] or "") for t in unwalked)


def test_walk_tx_fetch_cap_marks_incomplete():
    class WalkRpc:
        def __init__(self):
            self.pages = [
                [{"signature": f"sig{i}", "slot": 10 - i,
                  "blockTime": 150} for i in range(5)],
                [], [], [],
            ]
            self.fetches = 0

        def call(self, method, params):
            return self.pages.pop(0)

        def get_transaction(self, signature, **kw):
            self.fetches += 1
            return {}

    rpc = WalkRpc()
    walk = walk_pool_vaults(
        rpc, pool="Pool", token_mint=MINT,
        sol_vault="SolVault", token_vault="TokVault",
        boundary_signature="boundary",
        boundary_block_time_unix=100, horizon_unix=200,
        max_pages_per_vault=10, max_tx_fetches=2,
    )
    assert rpc.fetches == 2
    assert walk.walk_complete is False
    assert walk.intervening_check_partial is True
    assert any("fetch cap" in r for r in walk.walk_reasons)


def test_liquidity_lock_skipped_pools_not_complete():
    class Das:
        def get_token_accounts(self, mint, page=1, limit=1000):
            return {"token_accounts": []}

    class Rpc:
        def get_account_info(self, address):
            return {"data": {"parsed": {"info": {
                "supply": "0", "decimals": 6}}}}

    pools = [
        {"address": f"pool-{i}", "dex": "orca",
         "lp_mint": f"lp-{i}"}
        for i in range(3)
    ]
    record = resolve_liquidity_lock(
        Rpc(), Das(), MINT, pools=pools, max_pools=2, pace_s=0)
    assert record["pools_skipped"] == 1
    assert record["status"] != "complete"


def test_pool_creations_validates_and_dedupes():
    with pytest.raises(ValueError):
        resolve_pool_creations(
            EndlessRpc(), _pools(1), mint=MINT,
            max_pages_total=0, pace_s=0)
    rpc = EndlessRpc()
    record = resolve_pool_creations(
        rpc, _pools(1) + _pools(1), mint=MINT,
        max_pages_per_pool=3, max_pages_total=10, pace_s=0)
    # Duplicate address walked once, not twice.
    assert record["pages_walked_this_run"] == 3
    assert record["pool_count"] == 1


def test_check_mint_exhausted_budget_still_produces_report(monkeypatch):
    seen = {}

    def recorder(name, result=None):
        def _fn(*args, **kwargs):
            seen[name] = kwargs
            return result
        return _fn

    resolution = SimpleNamespace(
        pools_error=None, pools=[], base_side_pools=[],
        measurable_candidates=[], name="X", symbol="X",
        confidence=SimpleNamespace(value="high"),
        pools_response=None,
    )
    monkeypatch.setattr(service, "resolve_token",
                        lambda mint, cg: resolution)
    monkeypatch.setattr(service, "_collect_solana_mint_evidence",
                        recorder("mint"))
    monkeypatch.setattr(service, "_collect_largest_accounts",
                        recorder("largest"))
    monkeypatch.setattr(service, "_collect_creator",
                        recorder("creator"))
    monkeypatch.setattr(service, "_collect_pool_creations",
                        recorder("pool_creations"))
    monkeypatch.setattr(service, "_collect_originality",
                        recorder("originality"))
    monkeypatch.setattr(service, "_collect_candidate_discovery",
                        recorder("candidate"))
    monkeypatch.setattr(service, "_collect_holder_census",
                        recorder("census"))
    monkeypatch.setattr(service, "_collect_geckoterminal_pools",
                        recorder("gt"))
    monkeypatch.setattr(service, "_collect_owner_scan",
                        recorder("owner", (None, None)))
    monkeypatch.setattr(service, "_collect_liquidity_lock",
                        recorder("liquidity"))
    monkeypatch.setattr(service, "_collect_transfer_trace",
                        recorder("trace"))
    monkeypatch.setattr(service, "_collect_token_extensions",
                        recorder("extensions"))
    monkeypatch.setattr(service, "_collect_top_trader_flow",
                        recorder("top_trader"))
    captured = {}

    def fake_build_report(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr(service, "build_report", fake_build_report)
    monkeypatch.setattr(service, "store_report",
                        lambda store, mint, report: [])

    outcome = service.check_mint(
        MINT, coingecko=object(), rpc=object(), store=object(),
        geckoterminal=object(), time_budget_s=0.0,
    )
    assert outcome.status == "completed"
    # Cheap stages keep a 1-unit floor (zero-call reuse);
    # expensive stages and unscaled stages are skipped outright
    # at exhaustion, not run on floors — and every skip/reduction
    # is disclosed in the errors the report carries.
    assert seen["creator"]["max_pages"] == 1
    assert seen["pool_creations"]["max_pages_total"] == 1
    for skipped in ("census", "owner", "liquidity", "trace",
                    "gt", "extensions", "top_trader"):
        assert skipped not in seen, skipped
    reductions = [e for e in captured["errors"]
                  if "investigation time budget" in e]
    assert len(reductions) >= 3
    assert all("partial" in e for e in reductions)
