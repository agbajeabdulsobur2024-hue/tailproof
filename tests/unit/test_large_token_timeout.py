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

from tailproof import service
from tailproof.identity.pool_creation import resolve_pool_creations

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
    assert roomy.reductions == []

    tight = service._InvestigationBudget(60.0)
    assert tight.scaled("creator walk", 200, 0.6) in (99, 100)
    assert len(tight.reductions) == 1
    assert "partial" in tight.reductions[0]

    exhausted = service._InvestigationBudget(0.0)
    assert exhausted.scaled("holder census", 50, 2.0) == 1
    assert exhausted.scaled("transfer trace", 1000, 0.25,
                            floor=10) == 10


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
        time_budget_s=0.0,
    )
    assert outcome.status == "completed"
    # Every optional stage was scaled to its floor, not skipped
    # silently, and the reductions are disclosed in the errors
    # the report carries.
    assert seen["creator"]["max_pages"] == 1
    assert seen["pool_creations"]["max_pages_total"] == 1
    assert seen["census"]["max_pages"] == 1
    assert seen["owner"]["max_batches"] == 1
    assert seen["trace"]["max_signatures"] == 10
    reductions = [e for e in captured["errors"]
                  if "investigation time budget" in e]
    assert len(reductions) >= 5
    assert all("partial" in e for e in reductions)
