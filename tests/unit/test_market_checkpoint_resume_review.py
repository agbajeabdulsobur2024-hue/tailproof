"""Regression tests adopted from the C1 independent review probes.

Source: the reviewer's independent probes, preserved at
~/workspace/tailproof-c1-review/probes/ (test_review_probes.py and
test_review_probes_g.py) and adopted verbatim here, fixtures
deduplicated. See REVIEW_C1.md §3a/§3g and §4.

These pin the blocking defect found by the review: a missing or
corrupt market aggregate with a partial client checkpoint silently
dropped already-fetched pages and reported volume_complete: True
($75.00 reported for a $175.00 window, no error). The guard in
``_summarize_with_resume`` (discard the checkpoint and re-fetch
cleanly when the aggregate is missing but the checkpoint holds
fetched pages) must keep the three failing probes passing.

SYNTHETIC fixtures + mocked transport only. These prove the code
runs; they are NOT historical validation and must never be presented
as such.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from tailproof.market import (
    _checkpoint_paths,
    _load_market_aggregate,
    summarize_pool_market,
)
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.checkpoint import load_checkpoint
from tailproof.providers.coingecko.client import CoinGeckoClient

WSOL = "So11111111111111111111111111111111111111112"
TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
FROM = "2026-10-27T19:13"
TO = "2026-10-28T19:13:28Z"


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


def _client(transport):
    return CoinGeckoClient(transport, accounting=RequestAccounting(), sleep=False)


def _three_pages():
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


def _summarize(client, checkpoint_dir, *, max_new_pages=1):
    return summarize_pool_market(
        client, pool_address=POOL, token_mint=TOKEN,
        from_iso=FROM, to_iso=TO,
        checkpoint_dir=checkpoint_dir, max_new_pages=max_new_pages,
    )


def _agg_on_disk(ckpt_dir):
    _, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    return _load_market_aggregate(agg_path)


def _ckpt_on_disk(ckpt_dir):
    ckpt_path, _ = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    return load_checkpoint(ckpt_path)


# -- (a) invalidation: the missing-aggregate hole ---------------------------
# Run 1 fetches page 1 (volume 100.00). The aggregate save is then
# lost (kill between the client's checkpoint save and the aggregate
# save, or a deleted/corrupt aggregate file). Run 2 must NOT resume
# from the checkpoint and accumulate from zero — it must discard the
# checkpoint and re-fetch cleanly, or the reported "complete" volume
# silently drops page 1.

def test_missing_aggregate_with_partial_checkpoint_must_refetch(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("100.00")
    assert s1.pages_fetched == 1
    assert s1.volume_complete is False

    _, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    agg_path.unlink()  # aggregate save lost; checkpoint survives

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("175.00"), (
        f"page 1 volume lost: got {s2.volume_usd}, expected 175.00")
    assert s2.trade_count == 3
    assert s2.volume_complete is True
    assert "cursor=" not in t2.requests[0][1]  # clean re-fetch


def test_corrupt_aggregate_with_partial_checkpoint_must_refetch(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("100.00")

    _, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    agg_path.write_text("{not json")  # torn/corrupt aggregate

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("175.00"), (
        f"page 1 volume lost: got {s2.volume_usd}, expected 175.00")
    assert s2.trade_count == 3
    assert s2.volume_complete is True


# -- (a) invalidation: aggregate AHEAD of checkpoint -------------------------
# Symmetric to the implementer's checkpoint-ahead test: the aggregate
# claims more pages than the checkpoint. Must discard both and
# re-fetch cleanly.

def test_aggregate_ahead_of_checkpoint_discards_and_refetches(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.pages_fetched == 1

    _, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    agg = json.loads(agg_path.read_text())
    agg["pages_fetched"] = 2  # aggregate claims a page never fetched
    agg_path.write_text(json.dumps(agg))

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("175.00")
    assert s2.trade_count == 3
    assert s2.volume_complete is True
    assert "cursor=" not in t2.requests[0][1]


# -- (a) invalidation: corrupt checkpoint file -------------------------------
# A torn checkpoint JSON loads as None, so the (valid) aggregate must
# be discarded too and the window re-fetched cleanly.

def test_corrupt_checkpoint_discards_aggregate_and_refetches(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("100.00")

    ckpt_path, _ = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    ckpt_path.write_text("{not json")

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("175.00")
    assert s2.trade_count == 3
    assert s2.volume_complete is True


# -- (c) per-run budget: boundary completion ---------------------------------
# A 3-page window with a 2-page budget: run 1 fetches 2 (incomplete),
# run 2 fetches the last page and completes. And a window whose size
# equals the budget completes in one run (not truncated).

def test_budget_boundary_completion(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()
    s1 = _summarize(
        _client(FakeTransport([pages[0], pages[1], (200, {}, _pool_body())])),
        ckpt_dir, max_new_pages=2)
    assert s1.pages_fetched == 2
    assert s1.volume_usd == Decimal("150.00")
    assert s1.volume_complete is False

    s2 = _summarize(
        _client(FakeTransport([pages[2], (200, {}, _pool_body())])),
        ckpt_dir, max_new_pages=2)
    assert s2.pages_fetched == 3
    assert s2.volume_usd == Decimal("175.00")
    assert s2.volume_complete is True


def test_window_exactly_at_budget_completes_in_one_run(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = _three_pages()[:2]
    # Make page 2 terminal (no cursor) so the window is 2 pages.
    pages[1] = (200, {}, _page(
        [_trade(2, volume="50.00", ts="2026-10-28T19:12:30Z")],
        next_cursor=None))
    s1 = _summarize(
        _client(FakeTransport([pages[0], pages[1], (200, {}, _pool_body())])),
        ckpt_dir, max_new_pages=2)
    assert s1.pages_fetched == 2
    assert s1.volume_usd == Decimal("150.00")
    assert s1.volume_complete is True


# -- (d) invariant: missing-volume trade across resume -----------------------
# A trade with volume_in_usd None is skipped (never $0) and the skip
# is counted once across the resume, not once per run.

def test_missing_volume_trade_counted_once_across_resume(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    novol = _trade(8, volume=None, ts="2026-10-28T19:12:10Z")
    novol["attributes"]["volume_in_usd"] = None
    good = _trade(1, volume="100.00", ts="2026-10-28T19:12:04Z")
    s1 = _summarize(
        _client(FakeTransport([
            (200, {}, _page([good, novol], next_cursor="c1")),
            (200, {}, _pool_body()),
        ])),
        ckpt_dir)
    assert s1.trade_count == 2  # the no-volume trade still counts
    assert s1.volume_usd == Decimal("100.00")
    assert s1.skipped_missing_volume == 1
    assert s1.volume_complete is False

    s2 = _summarize(
        _client(FakeTransport([
            (200, {}, _page([_trade(2, volume="50.00")], next_cursor=None)),
            (200, {}, _pool_body()),
        ])),
        ckpt_dir)
    assert s2.trade_count == 3
    assert s2.volume_usd == Decimal("150.00")
    assert s2.skipped_missing_volume == 1  # not double-counted
    assert s2.volume_complete is True

# -- (g1) accumulation: aggregate grows by the new trades ONLY -------------
def test_g1_repeated_check_accumulates_new_trades_only(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    # Check 1: page 1 carries trades A ($100) and B ($40); window has
    # more pages the first check does not reach (budget 1).
    page1 = (200, {}, _page([
        _trade(1, volume="100.00", ts="2026-10-28T19:12:04Z"),
        _trade(2, volume="40.00", ts="2026-10-28T19:12:20Z"),
    ], next_cursor="c1"))
    s1 = _summarize(
        _client(FakeTransport([page1, (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("140.00")
    assert s1.trade_count == 2
    assert s1.volume_complete is False
    agg1 = _agg_on_disk(ckpt_dir)
    ckpt1 = _ckpt_on_disk(ckpt_dir)
    assert agg1 is not None and ckpt1 is not None
    assert agg1.volume_usd == "140.00" and agg1.trade_count == 2
    assert agg1.pages_fetched == 1 and ckpt1.pages_fetched == 1
    assert agg1.complete is False and ckpt1.complete is False

    # Between checks, new trades C ($50) and D ($25) become visible on
    # the not-yet-fetched pages 2 and 3.
    page2 = (200, {}, _page([
        _trade(3, volume="50.00", ts="2026-10-28T19:12:30Z"),
    ], next_cursor="c2"))
    page3 = (200, {}, _page([
        _trade(4, volume="25.00", ts="2026-10-28T19:12:50Z"),
    ], next_cursor=None))
    s2 = _summarize(
        _client(FakeTransport([page2, page3, (200, {}, _pool_body())])),
        ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("215.00")  # 140 + 50 + 25 only
    assert s2.trade_count == 4
    assert s2.volume_complete is True
    agg2 = _agg_on_disk(ckpt_dir)
    ckpt2 = _ckpt_on_disk(ckpt_dir)
    assert agg2 is not None and ckpt2 is not None
    # Evidence provenance: the on-disk aggregate grew by exactly the
    # new trades; the checkpoint advanced in lockstep.
    assert agg2.volume_usd == "215.00" and agg2.trade_count == 4
    assert agg2.pages_fetched == 3 and ckpt2.pages_fetched == 3
    assert agg2.complete is True and ckpt2.complete is True
    assert Decimal(agg2.volume_usd) - Decimal(agg1.volume_usd) == Decimal("75.00")
    assert agg2.trade_count - agg1.trade_count == 2

    # Check 3 (a further repeated investigation): zero new trades,
    # zero trades/range calls, same aggregate — no phantom growth.
    t3 = FakeTransport([(200, {}, _pool_body())])
    s3 = _summarize(_client(t3), ckpt_dir, max_new_pages=10)
    assert s3.volume_usd == Decimal("215.00")
    assert s3.trade_count == 4
    assert s3.volume_complete is True
    assert len(t3.requests) == 1
    assert "trades/range" not in t3.requests[0][1]
    assert _agg_on_disk(ckpt_dir).volume_usd == "215.00"


# -- (g2) checkpoint missing entirely: clean re-fetch -----------------------
def test_g2_both_files_missing_after_partial_refetches_cleanly(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = [
        (200, {}, _page([_trade(1, volume="100.00")], next_cursor="c1")),
        (200, {}, _page([_trade(2, volume="50.00")], next_cursor=None)),
    ]
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("100.00")

    ckpt_path, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    ckpt_path.unlink()
    agg_path.unlink()

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("150.00")
    assert s2.trade_count == 2
    assert s2.volume_complete is True
    assert s2.error is None
    assert "cursor=" not in t2.requests[0][1]  # fresh fetch, no resume


# -- (g3) checkpoint missing, aggregate present: discard + re-fetch ---------
def test_g3_checkpoint_missing_aggregate_present_refetches_cleanly(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = [
        (200, {}, _page([_trade(1, volume="100.00")], next_cursor="c1")),
        (200, {}, _page([_trade(2, volume="50.00")], next_cursor=None)),
    ]
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("100.00")

    ckpt_path, _ = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    ckpt_path.unlink()  # checkpoint lost; aggregate survives

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.volume_usd == Decimal("150.00")
    assert s2.trade_count == 2
    assert s2.volume_complete is True
    assert s2.error is None


# -- (g4) stale cursor (provider rejects the resume): loud error ------------
def test_g4_stale_cursor_is_a_loud_error_not_a_silent_partial(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = [
        (200, {}, _page([_trade(1, volume="100.00")], next_cursor="c1")),
        (200, {}, _page([_trade(2, volume="50.00")], next_cursor=None)),
    ]
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("100.00")
    assert s1.volume_complete is False

    # The saved cursor is rejected (e.g. expired): the provider
    # answers 400 on the resumed request. The user must see an
    # error, never a partial volume presented as data.
    bad = (400, {}, {"error": "invalid cursor"})
    t2 = FakeTransport([bad, bad, bad, bad])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    assert s2.error is not None
    assert "windowed volume lookup failed" in s2.error
    assert s2.volume_usd is None
    assert s2.trade_count is None  # missing data is never zero
    assert s2.volume_complete is False


# -- (g5) aggregate missing, partial checkpoint: the silent-partial hole ----
# Same defect as review probe (a); restated in the (g) framing: the
# checkpoint advances (pages 1 -> 4) while the aggregate LOSES real
# evidence, and the user is shown a "complete" volume that is wrong.
def test_g5_missing_aggregate_partial_checkpoint_silent_partial(tmp_path):
    ckpt_dir = tmp_path / "checkpoints"
    pages = [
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
    s1 = _summarize(
        _client(FakeTransport([pages[0], (200, {}, _pool_body())])),
        ckpt_dir)
    assert s1.volume_usd == Decimal("100.00")
    assert s1.volume_complete is False

    _, agg_path = _checkpoint_paths(ckpt_dir, POOL, FROM, TO)
    agg_path.unlink()  # aggregate save lost; checkpoint survives

    t2 = FakeTransport(pages + [(200, {}, _pool_body())])
    s2 = _summarize(_client(t2), ckpt_dir, max_new_pages=10)
    # Correct behaviour would be a clean re-fetch: 175.00, 3 trades.
    assert s2.volume_usd == Decimal("175.00"), (
        f"aggregate lost page 1: got {s2.volume_usd}, expected 175.00")
    assert s2.trade_count == 3
    assert s2.volume_complete is True
