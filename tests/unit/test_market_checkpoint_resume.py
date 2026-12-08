"""Unit tests for market checkpoint resume (Phase C, C1) — SYNTHETIC
fixtures + mocked transport only. These prove the code runs; they
are NOT historical validation and must never be presented as such.

Covered: the per-run page budget (`max_new_pages`) in the client,
and `summarize_pool_market` resuming a page-capped windowed fetch
across checks via a checkpoint directory — cumulative filtered
volume/trade counts, exclusion of the ceiling-minute tail across a
resume, zero-call reuse of a completed window, and fail-loud
recovery when the client checkpoint and the market aggregate
disagree.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.market import (
    DEFAULT_TRADES_PAGE_BUDGET,
    MarketAggregate,
    _checkpoint_paths,
    summarize_pool_market,
)
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.checkpoint import (
    load_checkpoint,
    save_checkpoint,
)
from tailproof.providers.coingecko.client import CoinGeckoClient
from tailproof.providers.coingecko.errors import TruncatedError

WSOL = "So11111111111111111111111111111111111111112"
TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
FROM = "2026-10-27T19:13"
TO = "2026-10-28T19:13:28Z"  # second precision: ceiling minute 19:14


def _trade(i, *, volume="10.00", ts="2026-10-28T19:12:04Z", tx=None):
    return {
        "id": f"trade-{i}",
        "attributes": {
            "tx_hash": tx or f"sig{i:04d}",
            "block_timestamp": ts,
            "kind": "buy",
            "volume_in_usd": volume,
            "from_token_address": WSOL,
            "to_token_address": TOKEN,
            "from_token_amount": "0.1",
            "to_token_amount": "100",
            "price_from_in_usd": "100.0",
            "price_to_in_usd": "0.001",
        },
    }


def _page(trades, next_cursor=None):
    return {"data": trades, "meta": {"next_cursor": next_cursor}}


def _pool_body():
    return {"data": {"attributes": {
        "base_token_price_usd": "0.001",
        "fdv_usd": "100000",
        "reserve_in_usd": "50000",
    }}}


class FakeTransport:
    """Mocked transport: scripted (status, headers, body) per request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def request(self, method, path):
        self.requests.append((method, path))
        if not self.responses:
            raise AssertionError(f"unexpected request {method} {path}")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _client(transport, **kw):
    kw.setdefault("sleep", False)
    accounting = kw.pop("accounting", None) or RequestAccounting()
    return CoinGeckoClient(transport, accounting=accounting, **kw)


def _summarize(client, checkpoint_dir, *, max_new_pages=1):
    return summarize_pool_market(
        client, pool_address=POOL, token_mint=TOKEN,
        from_iso=FROM, to_iso=TO,
        checkpoint_dir=checkpoint_dir, max_new_pages=max_new_pages,
    )


# -- client: max_new_pages ----------------------------------------------------

def test_max_new_pages_budgets_one_run_only(tmp_path):
    path = tmp_path / "ckpt.json"
    t = FakeTransport([
        (200, {}, _page([_trade(1, volume="10")], next_cursor="c1")),
        (200, {}, _page([_trade(2, volume="20")], next_cursor="c2")),
        (200, {}, _page([_trade(3, volume="30")], next_cursor=None)),
    ])
    result = _client(t).trades_range(
        POOL, FROM, "2026-10-28T19:13", checkpoint_path=path,
        max_new_pages=1, truncate_ok=True,
    )
    assert result.complete is False
    assert result.pages_fetched == 1
    assert len(t.requests) == 1  # exactly one new page this run


def test_max_new_pages_without_truncate_ok_raises(tmp_path):
    path = tmp_path / "ckpt.json"
    t = FakeTransport([
        (200, {}, _page([_trade(1)], next_cursor="c1")),
    ])
    with pytest.raises(TruncatedError, match="max_new_pages=1"):
        _client(t).trades_range(
            POOL, FROM, "2026-10-28T19:13", checkpoint_path=path,
            max_new_pages=1,
        )


def test_max_new_pages_counts_only_new_pages_on_resume(tmp_path):
    """The trap this exists for: `max_pages` is a TOTAL cap, so a
    resumed fetch with max_pages=1 would fetch zero pages once the
    checkpoint already holds 1 page. The per-run budget must count
    only pages fetched in THIS run."""
    path = tmp_path / "ckpt.json"
    t1 = FakeTransport([
        (200, {}, _page([_trade(1, volume="10")], next_cursor="c1")),
    ])
    _client(t1).trades_range(
        POOL, FROM, "2026-10-28T19:13", checkpoint_path=path,
        max_new_pages=1, truncate_ok=True,
    )
    assert load_checkpoint(path).pages_fetched == 1

    t2 = FakeTransport([
        (200, {}, _page([_trade(2, volume="20")], next_cursor="c2")),
        (200, {}, _page([_trade(3, volume="30")], next_cursor=None)),
    ])
    result = _client(t2).trades_range(
        POOL, FROM, "2026-10-28T19:13", checkpoint_path=path,
        max_new_pages=1, truncate_ok=True,
    )
    assert result.pages_fetched == 2  # exactly one NEW page
    assert result.total_volume_usd == Decimal("30.00")
    assert len(t2.requests) == 1
    assert "cursor=c1" in t2.requests[0][1]


def test_max_new_pages_zero_rejected():
    with pytest.raises(ValueError, match="max_new_pages must be >= 1"):
        _client(FakeTransport([])).trades_range(
            POOL, FROM, "2026-10-28T19:13", max_new_pages=0
        )


def test_total_cap_still_applies_alongside_per_run_budget(tmp_path):
    path = tmp_path / "ckpt.json"
    t = FakeTransport([
        (200, {}, _page([_trade(1)], next_cursor="c1")),
        (200, {}, _page([_trade(2)], next_cursor="c2")),
    ])
    result = _client(t).trades_range(
        POOL, FROM, "2026-10-28T19:13", checkpoint_path=path,
        max_pages=1, max_new_pages=10, truncate_ok=True,
    )
    assert result.complete is False
    assert result.pages_fetched == 1  # total cap hit first
    assert len(t.requests) == 1


# -- market: resume across checks ---------------------------------------------

def _three_pages():
    """Page 1 carries a ceiling-minute tail trade (past TO) that
    must never enter the reported volume, on any run."""
    return [
        (200, {}, _page([
            _trade(1, volume="100.00", ts="2026-10-28T19:12:04Z"),
            _trade(9, volume="999.00", ts="2026-10-28T19:13:45Z"),
        ], next_cursor="c1")),
        (200, {}, _page([
            _trade(2, volume="50.00", ts="2026-10-28T19:12:30Z"),
        ], next_cursor="c2")),
        (200, {}, _page([
            _trade(3, volume="25.00", ts="2026-10-28T19:12:50Z"),
        ], next_cursor=None)),
    ]


def test_resume_completes_window_across_checks(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    # Run 1: one new page (trade 1 in-window; tail trade excluded).
    s1 = _summarize(
        _client(FakeTransport([_three_pages()[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.trade_count == 1
    assert s1.volume_usd == Decimal("100.00")  # tail 999.00 excluded
    assert s1.volume_complete is False
    assert s1.pages_fetched == 1
    assert s1.error is None

    # Run 2: resumes from cursor c1, one new page (trade 2).
    s2 = _summarize(
        _client(FakeTransport([_three_pages()[1], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s2.trade_count == 2
    assert s2.volume_usd == Decimal("150.00")
    assert s2.volume_complete is False
    assert s2.pages_fetched == 2

    # Run 3: resumes from cursor c2, final page (trade 3) — complete.
    s3 = _summarize(
        _client(FakeTransport([_three_pages()[2], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s3.trade_count == 3
    assert s3.volume_usd == Decimal("175.00")
    assert s3.volume_complete is True
    assert s3.pages_fetched == 3
    assert s3.volume_data_quality == "ok"
    assert s3.current_price_usd == "0.001"  # current state re-fetched


def test_completed_window_reused_with_zero_trades_calls(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    # One run with a budget large enough to finish the window.
    s1 = _summarize(
        _client(FakeTransport(pages + [(200, {}, _pool_body())])),
        ckpt_dir, max_new_pages=10)
    assert s1.volume_complete is True
    assert s1.volume_usd == Decimal("175.00")

    # Second check: no trades/range request at all — only get_pool.
    t2 = FakeTransport([(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.trade_count == 3
    assert s2.volume_usd == Decimal("175.00")
    assert s2.volume_complete is True
    assert len(t2.requests) == 1
    assert "/pools/" in t2.requests[0][1]
    assert "trades/range" not in t2.requests[0][1]


def test_unparseable_timestamp_counted_across_resume(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    bad = _trade(7, volume="50.00", ts="not-a-timestamp")
    good = _trade(1, volume="100.00", ts="2026-10-28T19:12:04Z")
    s1 = _summarize(
        _client(FakeTransport([
            (200, {}, _page([good, bad], next_cursor="c1")),
            (200, {}, _pool_body()),
        ])),
        ckpt_dir)
    assert s1.trade_count == 1
    assert s1.volume_usd == Decimal("100.00")
    assert s1.skipped_missing_volume == 1
    assert s1.volume_complete is False

    s2 = _summarize(
        _client(FakeTransport([
            (200, {}, _page([_trade(2, volume="50.00")], next_cursor=None)),
            (200, {}, _pool_body()),
        ])),
        ckpt_dir)
    assert s2.trade_count == 2
    assert s2.volume_usd == Decimal("150.00")
    assert s2.skipped_missing_volume == 1  # carried, not double-counted
    assert s2.volume_complete is True


def test_aggregate_window_mismatch_is_an_error_not_a_mix(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    ckpt_path, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    agg_path.parent.mkdir(parents=True, exist_ok=True)
    agg_path.write_text(json.dumps({
        "pool": "SomeOtherPool11111111111111111111111111111111",
        "from_iso": FROM, "to_iso": TO, "volume_usd": "5",
        "trade_count": 1, "skipped_missing_volume": 0,
        "unparseable_skipped": 0, "volume_data_quality": "ok",
        "pages_fetched": 1, "complete": False,
    }))
    t = FakeTransport([])
    summary = _summarize(_client(t), ckpt_dir)
    assert summary.volume_usd is None
    assert summary.error is not None and "does not match" in summary.error
    assert len(t.requests) == 0  # no fetch attempted on mismatch


def test_complete_checkpoint_without_aggregate_refetches_cleanly(tmp_path):
    """The crash window: the client saved a complete checkpoint but
    the aggregate save never landed. The next check must re-fetch
    the window from scratch, not reuse a missing aggregate."""
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    s1 = _summarize(
        _client(FakeTransport(pages + [(200, {}, _pool_body())])),
        ckpt_dir, max_new_pages=10)
    assert s1.volume_complete is True
    _, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    agg_path.unlink()  # simulate the lost aggregate save

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("175.00")
    assert s2.trade_count == 3
    assert s2.volume_complete is True
    # First trades request has no cursor: a clean re-fetch.
    assert "cursor=" not in t2.requests[0][1]


def test_checkpoint_ahead_of_aggregate_discards_and_refetches(tmp_path):
    """A run saved a client page the summary never processed
    (provider failure / kill mid-run). The checkpoint is ahead of
    the aggregate: both files are discarded and the window is
    re-fetched, so a 'complete' volume is never reported with
    pages missing."""
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.pages_fetched == 1

    # Simulate the failed run: client checkpoint advanced to 2
    # pages, aggregate still at 1 (its pages were never summarised).
    ckpt_path, _ = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    ckpt = load_checkpoint(ckpt_path)
    assert ckpt is not None
    ckpt.pages_fetched = 2
    ckpt.cursor = "c2"
    save_checkpoint(ckpt_path, ckpt)

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("175.00")
    assert s2.trade_count == 3
    assert s2.volume_complete is True
    assert "cursor=" not in t2.requests[0][1]  # clean re-fetch


def test_no_checkpoint_dir_writes_no_files(tmp_path):
    """Without a checkpoint directory the summary behaves exactly
    as before and creates no state anywhere."""
    ckpt_dir = tmp_path / "checkpoints"
    summary = summarize_pool_market(
        _client(FakeTransport([
            (200, {}, _page([_trade(1, volume="10.00")])),
            (200, {}, _pool_body()),
        ])),
        pool_address=POOL, token_mint=TOKEN,
        from_iso=FROM, to_iso=TO,
    )
    assert summary.trade_count == 1
    assert summary.volume_usd == Decimal("10.00")
    assert not ckpt_dir.exists()
    assert list(tmp_path.iterdir()) == []


def test_aggregate_round_trip_preserves_decimals(tmp_path):
    path = tmp_path / "market.json"
    from tailproof.market import _save_market_aggregate, _load_market_aggregate
    agg = MarketAggregate(
        pool=POOL, from_iso=FROM, to_iso=TO,
        volume_usd="123456.789012345678", trade_count=17100,
        skipped_missing_volume=3, unparseable_skipped=1,
        volume_data_quality="partial_skipped", pages_fetched=171,
        complete=False,
    )
    _save_market_aggregate(path, agg)
    loaded = _load_market_aggregate(path)
    assert loaded is not None
    assert loaded.volume_usd == "123456.789012345678"
    assert Decimal(loaded.volume_usd) == Decimal("123456.789012345678")
    assert loaded.trade_count == 17100
    assert loaded.pages_fetched == 171


# -- Route 5: default page budget is 200 pages -------------------------------
#
# A 12-page window exceeds the old 10-page default (it would have
# stopped PARTIAL at 10 pages) but fits the new 200-page default, so
# these tests pin the new defaults on both paths without passing any
# explicit page args. SYNTHETIC fixtures + mocked transport only.

def _twelve_page_transport():
    pages = [
        (200, {}, _page(
            [_trade(i, volume="10.00")],
            next_cursor=f"c{i}" if i < 12 else None,
        ))
        for i in range(1, 13)
    ]
    return FakeTransport(pages + [(200, {}, _pool_body())])


def test_default_budget_fetches_beyond_ten_pages_single_shot():
    assert DEFAULT_TRADES_PAGE_BUDGET == 200
    summary = summarize_pool_market(
        _client(_twelve_page_transport()),
        pool_address=POOL, token_mint=TOKEN,
        from_iso=FROM, to_iso=TO,
    )
    assert summary.pages_fetched == 12
    assert summary.trade_count == 12
    assert summary.volume_usd == Decimal("120.00")
    assert summary.volume_complete is True


def test_default_budget_fetches_beyond_ten_pages_resume_path(tmp_path):
    assert DEFAULT_TRADES_PAGE_BUDGET == 200
    summary = summarize_pool_market(
        _client(_twelve_page_transport()),
        pool_address=POOL, token_mint=TOKEN,
        from_iso=FROM, to_iso=TO,
        checkpoint_dir=tmp_path / "checkpoints",
    )
    assert summary.pages_fetched == 12
    assert summary.trade_count == 12
    assert summary.volume_usd == Decimal("120.00")
    assert summary.volume_complete is True
