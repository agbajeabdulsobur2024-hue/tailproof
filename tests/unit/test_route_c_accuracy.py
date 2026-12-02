"""Route C accuracy tests — SYNTHETIC fixtures + mocked clients, EXCEPT
the tests marked HISTORICAL EVIDENCE, which replay the saved real
boundary transactions in ``evidence/route_c_live_20261202/`` (offline,
no network) and the saved real boundary trades in the research
workspace. Synthetic tests prove the code runs; historical-evidence
tests prove the saved measurements reproduce. Neither is a live
verification — live checks live in
``tests/integration/test_route_c_accuracy_live.py``.

Covered here (gaps the original unit tests did not cover):
- vault identification with dict-shaped ``accountKeys`` (the real
  getTransaction shape: ``{"pubkey": ...}`` objects, incl. lookup-table
  entries) and with a wrong/migrated token mint;
- USD valuation for a BUY-oriented boundary trade and for a trade that
  does not price the vault token;
- minute truncation of the CoinGecko window (creation 19:13:28Z ->
  ``to=...19:13``) and the stale-boundary quality flag;
- empty page with ``next_cursor`` set (inconsistent pagination state);
- checkpoint recovery: corrupt file, complete-checkpoint reuse, resume
  de-duplication across overlapping pages;
- boundary-trade selection when the newest trade has no ``tx_hash``;
- CoinGecko ``liquidity_events`` behaviour per program (Raydium 400,
  PumpSwap sparse/empty) via the client's error taxonomy;
- vault-balance reconciliation: pre/post deltas of a real boundary
  transaction equal the boundary trade's amounts (JOB, historical);
- saved-evidence reproduction: all five pools' vaults, side gaps and
  USD totals recompute from the saved raw transactions.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.liquidity.route_c import (
    find_vaults,
    measure_boundary_liquidity,
    value_vaults,
)
from tailproof.providers.coingecko.accounting import RequestAccounting
from tailproof.providers.coingecko.checkpoint import (
    FetchCheckpoint,
    load_checkpoint,
    save_checkpoint,
)
from tailproof.providers.coingecko.client import (
    CoinGeckoClient,
    Trade,
    parse_trade,
)
from tailproof.providers.coingecko.errors import (
    BadRequestError,
    MissingDataError,
)
from tailproof.providers.solana_rpc.client import SolanaRpcClient  # noqa: F401  (re-export guard)

WSOL = "So11111111111111111111111111111111111111112"
TOKEN = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL_PUMP = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
POOL_RAY = "B4PHSkL6CeZbxVqm1aUPQuVpc5ERFcaZj7u9dhtphmVX"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"
RAYDIUM_AUTHORITY = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"
REPO = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = REPO / "evidence" / "route_c_live_20261202"
# Saved real boundary trades (research workspace, read-only).
RESEARCH_TRADES = {
    "ACT": Path("/home/hatch/workspace/tailproof-experiment/free-path/evidence/20261202T190710Z_ACT_boundary_trade.json"),
    "JOB": Path("/home/hatch/workspace/tailproof-experiment/free-path/evidence/20261202T190446Z_JOB_boundary_trade.json"),
    "ABR": Path("/home/hatch/workspace/tailproof-experiment/free-path/evidence/20261202T190610Z_ABR_boundary_trade.json"),
    "GROKTIMUS": Path("/home/hatch/workspace/tailproof-experiment/free-path/evidence/20261202T190646Z_GROK_boundary_trade.json"),
    "Pnut": Path("/home/hatch/workspace/tailproof-experiment/free-path/evidence/20261202T190710Z_Pnut_boundary_trade.json"),
}


def _tx(owner, *, sol_ui="637.50603826", tok_ui="28445069.730258",
        token_mint=TOKEN, dict_keys=False):
    """Synthetic boundary transaction in the real getTransaction shape."""
    keys = ["somebody", SOL_VAULT, TOK_VAULT]
    if dict_keys:
        # Real shape: accountKeys are {"pubkey", "signer", "source",
        # "writable"} objects (lookup-table entries included).
        keys = [{"pubkey": k, "signer": False, "source": "transaction",
                 "writable": False} for k in keys]
    return {
        "slot": 462590060,
        "blockTime": 1793214724,
        "transaction": {"message": {"accountKeys": keys}},
        "meta": {"postTokenBalances": [
            {"accountIndex": 1, "mint": WSOL, "owner": owner,
             "uiTokenAmount": {"amount": "637506038260",
                               "uiAmountString": sol_ui, "decimals": 9}},
            {"accountIndex": 2, "mint": token_mint, "owner": owner,
             "uiTokenAmount": {"amount": "28445069730258",
                               "uiAmountString": tok_ui, "decimals": 6}},
        ]},
    }


def _trade(*, tx_hash="sigboundary", timestamp="2026-10-28T19:12:04Z",
           kind="sell", from_token=TOKEN, to_token=WSOL,
           price_from="0.002330461028255312", price_to="102.026699113401249"):
    return Trade(
        tx_hash=tx_hash, block_timestamp=timestamp, kind=kind,
        volume_in_usd=Decimal("21.89"),
        from_token_address=from_token, to_token_address=to_token,
        from_token_amount="9396.663248", to_token_amount="0.214635558",
        price_from_in_usd=Decimal(price_from) if price_from is not None else None,
        price_to_in_usd=Decimal(price_to) if price_to is not None else None,
        raw={},
    )


class _FakeCG:
    def __init__(self, trade):
        self.trade = trade
        self.calls = []

    def last_trade_at_or_before(self, pool, from_iso, to_iso, network="solana"):
        self.calls.append((pool, from_iso, to_iso))
        return self.trade


class _FakeRPC:
    def __init__(self, tx):
        self.tx = tx

    def get_transaction(self, signature, **kw):
        assert kw.get("max_supported_transaction_version", 1) == 1
        return self.tx


def _page(trades, next_cursor=None):
    return {"data": trades, "meta": {"next_cursor": next_cursor}}


def _cg_trade(i, *, tx=None, volume="10.00"):
    return {
        "id": f"trade-{i}",
        "attributes": {
            "tx_hash": tx if tx is not None else f"sig{i:04d}",
            "block_timestamp": "2026-10-28T19:12:04Z",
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


def _client(transport, **kw):
    kw.setdefault("sleep", False)
    return CoinGeckoClient(transport, accounting=RequestAccounting(), **kw)


# -- vault identification: real tx shape + identity ----------------------

def test_find_vaults_with_dict_account_keys_real_shape():
    """HISTORICAL SHAPE (synthetic values): real getTransaction
    accountKeys are dicts, not strings. find_vaults must resolve them."""
    sol, tok = find_vaults(_tx(POOL_PUMP, dict_keys=True), POOL_PUMP, TOKEN)
    assert sol.address == SOL_VAULT
    assert tok.address == TOK_VAULT


def test_find_vaults_wrong_token_mint_raises():
    """Token/pool identity: a vault set for a different mint is not
    silently accepted as this pool's token vault."""
    tx = _tx(POOL_PUMP, token_mint="OtherMint11111111111111111111111111111111")
    with pytest.raises(Exception, match="exactly 1 SOL vault and 1 token vault"):
        find_vaults(tx, POOL_PUMP, TOKEN)


def test_find_vaults_migrated_mint_raises_not_guessed():
    """Migration handling: if the token migrated and only the old-mint
    vault is present, the measurement fails loudly instead of valuing
    the wrong mint's vault."""
    tx = _tx(POOL_PUMP, token_mint="OldMintBeforeMigration111111111111111")
    with pytest.raises(Exception):
        find_vaults(tx, POOL_PUMP, TOKEN)


def test_find_vaults_pool_owned_accepted_for_any_pool():
    """Ownership semantics: find_vaults accepts vaults owned by the pool
    account itself OR by the Raydium AMM V4 authority, for any pool.
    A Raydium pool's real vaults are authority-owned, but a pool-owned
    balance is not rejected — the owners set is {pool, authority}."""
    sol, tok = find_vaults(_tx(POOL_RAY), POOL_RAY, TOKEN)
    assert sol.owner == POOL_RAY and sol.address == SOL_VAULT
    assert tok.owner == POOL_RAY and tok.address == TOK_VAULT


# -- valuation ------------------------------------------------------------

def test_value_vaults_buy_orientation_prices_both_sides():
    """A BUY boundary trade (from=WSOL, to=token) prices the same way
    as a SELL: the WSOL side is whichever side's token is the WSOL mint."""
    sol, tok = find_vaults(_tx(POOL_PUMP), POOL_PUMP, TOKEN)
    trade = _trade(kind="buy", from_token=WSOL, to_token=TOKEN,
                   price_from="102.026699113401249",
                   price_to="0.002330461028255312")
    sol_usd, tok_usd = value_vaults(trade, sol, tok)
    assert sol_usd == pytest.approx(Decimal("65043"), rel=Decimal("0.001"))
    assert tok_usd == pytest.approx(Decimal("66290"), rel=Decimal("0.001"))


def test_value_vaults_trade_not_pricing_vault_token_raises():
    """Identity: a boundary trade for a different token pair cannot
    value this pool's vaults — missing data, never a guessed price."""
    sol, tok = find_vaults(_tx(POOL_PUMP), POOL_PUMP, TOKEN)
    trade = _trade(from_token="UnrelatedMint11111111111111111111111111",
                   to_token=WSOL)
    with pytest.raises(MissingDataError, match="does not price both"):
        value_vaults(trade, sol, tok)


# -- window / timestamp boundaries ----------------------------------------

def test_measure_passes_full_precision_horizon_to_client():
    """Route C passes T at FULL (second) precision to the boundary-trade
    lookup (fixed 2 Dec 2026 — accuracy investigation). The old
    minute-truncated form missed every trade in the final partial
    minute [minute(T), T]: 23 trades for ACT, 2 for JOB, 2 for ABR.
    The client widens to the ceiling minute for the API call and
    filters client-side to trades <= T."""
    cg = _FakeCG(_trade())
    rpc = _FakeRPC(_tx(POOL_PUMP))
    measure_boundary_liquidity(
        pool_address=POOL_PUMP, token_mint=TOKEN,
        creation_iso="2026-10-27T19:13:28Z", coingecko=cg, rpc=rpc)
    assert cg.calls == [(POOL_PUMP, "2026-10-27T19:13", "2026-10-28T19:13:28Z")]


def test_measure_stale_boundary_flagged_over_300s():
    cg = _FakeCG(_trade(timestamp="2026-10-28T19:02:04Z"))
    rpc = _FakeRPC(_tx(POOL_PUMP))
    result = measure_boundary_liquidity(
        pool_address=POOL_PUMP, token_mint=TOKEN,
        creation_iso="2026-10-27T19:13:28Z", coingecko=cg, rpc=rpc)
    assert result.boundary_seconds_before_t == pytest.approx(684, abs=1)
    assert result.data_quality == "stale_boundary"


def test_measure_explicit_horizon_on_minute_boundary():
    cg = _FakeCG(_trade(timestamp="2026-10-28T19:13:00Z"))
    rpc = _FakeRPC(_tx(POOL_PUMP))
    result = measure_boundary_liquidity(
        pool_address=POOL_PUMP, token_mint=TOKEN,
        creation_iso="2026-10-27T19:13:28Z",
        horizon_iso="2026-10-28T19:13:00Z", coingecko=cg, rpc=rpc)
    assert result.boundary_seconds_before_t == pytest.approx(0, abs=0.5)
    assert result.data_quality == "ok"


# -- pagination edge cases -------------------------------------------------

def test_empty_page_with_cursor_set_raises_inconsistent_state():
    """An empty page that still carries next_cursor is inconsistent
    pagination state — it must raise, never spin or look complete."""
    t = FakeTransport([(200, {}, _page([], next_cursor="c1"))])
    with pytest.raises(MissingDataError, match="empty page with next_cursor"):
        _client(t).trades_range(POOL_PUMP, "2026-10-27T19:13", "2026-10-28T19:13")


def test_last_trade_skips_hashless_newest_trade():
    """A trade without tx_hash cannot be a boundary trade (no tx to
    fetch). The client skips it and takes the next-newest trade — and
    counts the skip. Documented behaviour, not silent: the boundary is
    then NOT the newest trade in the window."""
    bad = _cg_trade(1, tx=None)
    bad["attributes"]["tx_hash"] = None
    t = FakeTransport([(200, {}, _page([bad, _cg_trade(2)]))])
    client = _client(t)
    trade = client.last_trade_at_or_before(
        POOL_PUMP, "2026-10-27T19:13", "2026-10-28T19:13")
    assert trade is not None and trade.tx_hash == "sig0002"


# -- checkpoint recovery ----------------------------------------------------

def test_checkpoint_corrupt_file_loads_none(tmp_path):
    path = tmp_path / "ckpt.json"
    path.write_text("{not json")
    assert load_checkpoint(path) is None


def test_checkpoint_complete_reuse_rejected(tmp_path):
    """A complete checkpoint must not be silently re-run or resumed."""
    path = tmp_path / "ckpt.json"
    save_checkpoint(path, FetchCheckpoint(
        pool=POOL_PUMP, from_iso="2026-10-27T19:13",
        to_iso="2026-10-28T19:13", complete=True))
    with pytest.raises(ValueError, match="already complete"):
        _client(FakeTransport([])).trades_range(
            POOL_PUMP, "2026-10-27T19:13", "2026-10-28T19:13",
            checkpoint_path=path)


def test_checkpoint_resume_dedupes_overlapping_pages(tmp_path):
    """Resume after a crash mid-page-2: page 2 repeats a trade already
    seen on page 1 — it must not be double-counted in volume."""
    path = tmp_path / "ckpt.json"
    t1 = FakeTransport([
        (200, {}, _page([_cg_trade(1, volume="10"), _cg_trade(2, volume="20")],
                        next_cursor="c1")),
    ])
    with pytest.raises(Exception):  # TruncatedError via max_pages=1
        _client(t1).trades_range(
            POOL_PUMP, "2026-10-27T19:13", "2026-10-28T19:13",
            max_pages=1, checkpoint_path=path)
    t2 = FakeTransport([
        (200, {}, _page([_cg_trade(2, volume="20"), _cg_trade(3, volume="5")],
                        next_cursor=None)),
    ])
    result = _client(t2).trades_range(
        POOL_PUMP, "2026-10-27T19:13", "2026-10-28T19:13",
        checkpoint_path=path)
    assert result.total_volume_usd == Decimal("35.00")
    assert result.duplicates_seen == 1
    assert result.trade_count == 1  # only this run's new trade


# -- liquidity_events detection (synthetic responses) -----------------------

def test_liquidity_events_raydium_400_is_bad_request():
    """Raydium pools: CoinGecko returns 400 'not tracked for this
    network or DEX'. The client surfaces it as BadRequestError — the
    caller must treat LP-event detection as unavailable, not empty."""
    body = {"error": "Liquidity events are not tracked for this network or DEX."}
    t = FakeTransport([(400, {}, body)])
    with pytest.raises(BadRequestError, match="400"):
        _client(t)._request(
            "GET",
            f"/onchain/networks/solana/pools/{POOL_RAY}/liquidity_events")


def test_liquidity_events_pumpswap_empty_is_not_evidence_of_absence():
    """PumpSwap pools return 200 with an (often empty) list. Zero events
    is a fact about CoinGecko's coverage, NOT proof that no LP event
    happened — the accuracy investigation records it as such."""
    t = FakeTransport([(200, {}, {"data": [], "meta": {}})])
    body = _client(t)._request(
        "GET", f"/onchain/networks/solana/pools/{POOL_PUMP}/liquidity_events")
    assert body == {"data": [], "meta": {}}


# -- boundary-trade selection: full-precision T (fix, 2 Dec 2026) ----

def _cg_trade_at(i, ts, *, tx=None):
    t = _cg_trade(i, tx=tx)
    t["attributes"]["block_timestamp"] = ts
    return t


def test_last_trade_filters_to_full_precision_T_act_case():
    """REGRESSION (accuracy investigation, live ACT case): T =
    2024-10-20T11:36:39Z. The old minute-truncated query (to=11:36)
    returned the 11:36:00 trade as 'boundary' and missed 23 trades,
    including the true boundary at 11:36:39Z. With full-precision T
    the API is queried to the ceiling minute (11:37) and the page is
    filtered client-side to trades <= T."""
    t = FakeTransport([(200, {}, _page([
        _cg_trade_at(1, "2024-10-20T11:37:00Z", tx="sig_after_T"),
        _cg_trade_at(2, "2024-10-20T11:36:39Z", tx="sig_true_boundary"),
        _cg_trade_at(3, "2024-10-20T11:36:38Z", tx="sig_earlier"),
        _cg_trade_at(4, "2024-10-20T11:36:00Z", tx="sig_old_boundary"),
    ], next_cursor="c9"))])
    trade = _client(t).last_trade_at_or_before(
        POOL_PUMP, "2024-10-19T11:36", "2024-10-20T11:36:39Z")
    assert trade is not None and trade.tx_hash == "sig_true_boundary"
    assert "to=2024-10-20T11:37" in t.requests[0][1]


def test_last_trade_finds_boundary_on_page_2_grok_case():
    """REGRESSION (accuracy investigation, live GROKTIMUS case): the
    [22:22, 22:23) minute held 148 trades; page 1 (newest 100) was
    entirely AFTER T=22:22:07Z, so a page-1-only lookup returned
    'no boundary trade'. The lookup pages forward until a trade <= T
    is found — here on page 2."""
    t = FakeTransport([
        (200, {}, _page([
            _cg_trade_at(1, "2026-11-30T22:22:59Z", tx="sig_after_T"),
            _cg_trade_at(2, "2026-11-30T22:22:30Z", tx="sig_after_T2"),
        ], next_cursor="c1")),
        (200, {}, _page([
            _cg_trade_at(3, "2026-11-30T22:22:07Z", tx="sig_true_boundary"),
            _cg_trade_at(4, "2026-11-30T22:22:00Z", tx="sig_old_boundary"),
        ], next_cursor="c2")),
    ])
    trade = _client(t).last_trade_at_or_before(
        POOL_PUMP, "2026-11-29T22:22", "2026-11-30T22:22:07Z")
    assert trade is not None and trade.tx_hash == "sig_true_boundary"
    assert len(t.requests) == 2
    assert "to=2026-11-30T22:23" in t.requests[0][1]
    assert "cursor=c1" in t.requests[1][1]


def test_last_trade_none_when_page1_all_after_T():
    """If every trade in the window is after T (and no further pages
    exist), the result is None — missing data, never a wrong (post-T)
    trade presented as the boundary."""
    t = FakeTransport([(200, {}, _page([
        _cg_trade_at(1, "2024-10-20T11:36:45Z", tx="sig_after_T"),
        _cg_trade_at(2, "2024-10-20T11:36:40Z", tx="sig_after_T2"),
    ]))])
    assert _client(t).last_trade_at_or_before(
        POOL_PUMP, "2024-10-19T11:36", "2024-10-20T11:36:39Z") is None


def test_last_trade_minute_boundary_T_unchanged():
    """T exactly on a minute boundary: the ceiling minute is T itself
    and selection is unchanged (no widening, no filtering effect)."""
    t = FakeTransport([(200, {}, _page([
        _cg_trade_at(1, "2026-10-28T19:13:00Z", tx="sig0001"),
        _cg_trade_at(2, "2026-10-28T19:12:04Z", tx="sig0002"),
    ]))])
    trade = _client(t).last_trade_at_or_before(
        POOL_PUMP, "2026-10-27T19:13", "2026-10-28T19:13:00Z")
    assert trade is not None and trade.tx_hash == "sig0001"
    assert "to=2026-10-28T19:13" in t.requests[0][1]
    assert "to=2026-10-28T19:14" not in t.requests[0][1]


# -- RPC transport robustness (live failure, 2 Dec 2026) --------------------

def test_rpc_incomplete_read_retries_then_succeeds():
    """LIVE FAILURE (accuracy probe, ACT pool): a 465-signature
    getSignaturesForAddress page (~120 KB) was cut mid-read with
    http.client.IncompleteRead, which the client did NOT retry — the
    probe crashed. IncompleteRead is a transient transport failure
    and must be retried like URLError."""
    import http.client
    import json as _json
    from unittest.mock import patch

    from tailproof.providers.solana_rpc.client import SolanaRpcClient

    calls = {"n": 0}

    class _Resp:
        def __init__(self, payload):
            self._payload = _json.dumps(payload).encode()

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def flaky(req, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise http.client.IncompleteRead(b'{"jsonrpc":', 1294)
        return _Resp({"jsonrpc": "2.0", "id": 1,
                      "result": {"slot": 123, "blockTime": 456, "meta": {}}})

    with patch("urllib.request.urlopen", flaky):
        result = SolanaRpcClient(sleep=False).get_transaction("sig123")
    assert result["slot"] == 123
    assert calls["n"] == 2


def test_rpc_gzip_response_is_decompressed():
    """LIVE MEASUREMENT (2 Dec 2026): without Accept-Encoding: gzip,
    a ~13 KB getTransaction response was cut mid-read (IncompleteRead)
    on 5/6 attempts through this environment's proxy path; with gzip
    it succeeded 5/6 times. The client must request gzip and
    decompress a gzipped response — and still accept an identity one."""
    import gzip as _gzip
    import json as _json
    from unittest.mock import patch

    from tailproof.providers.solana_rpc.client import SolanaRpcClient

    payload = {"jsonrpc": "2.0", "id": 1,
               "result": {"slot": 123, "blockTime": 456, "meta": {}}}
    seen = {}

    class _GzipResp:
        def __init__(self, raw, headers):
            self._raw = raw
            self.headers = headers

        def read(self):
            return self._raw

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_open(req, timeout=None):
        seen["accept_encoding"] = req.get_header("Accept-encoding")
        return _GzipResp(_gzip.compress(_json.dumps(payload).encode()),
                         {"Content-Encoding": "gzip"})

    with patch("urllib.request.urlopen", fake_open):
        result = SolanaRpcClient(sleep=False).get_transaction("sig123")
    assert result["slot"] == 123
    assert seen["accept_encoding"] == "gzip"


def test_rpc_identity_response_still_accepted():
    """A server that ignores Accept-Encoding: gzip and answers
    identity must still work (no Content-Encoding header)."""
    import json as _json
    from unittest.mock import patch

    from tailproof.providers.solana_rpc.client import SolanaRpcClient

    class _Resp:
        def __init__(self, raw):
            self._raw = raw
            self.headers = {}

        def read(self):
            return self._raw

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    payload = {"jsonrpc": "2.0", "id": 1,
               "result": {"slot": 7, "blockTime": 8, "meta": {}}}
    with patch("urllib.request.urlopen",
               lambda req, timeout=None: _Resp(_json.dumps(payload).encode())):
        result = SolanaRpcClient(sleep=False).get_transaction("sig123")
    assert result["slot"] == 7


def test_rpc_incomplete_read_exhaustion_raises_transport_error():
    """IncompleteRead on every attempt exhausts retries as a transport
    error, not a crash with a raw http.client exception."""
    import http.client
    from unittest.mock import patch

    from tailproof.providers.solana_rpc.client import (
        RpcTransportError, SolanaRpcClient)

    def always_cut(req, timeout=None):
        raise http.client.IncompleteRead(b"", 10)

    with patch("urllib.request.urlopen", always_cut):
        with pytest.raises(RpcTransportError):
            SolanaRpcClient(sleep=False, max_retries=2).get_transaction("sig123")


# -- HISTORICAL EVIDENCE: vault reconciliation + reproduction -------------

def _load_evidence(name):
    return json.loads((EVIDENCE_DIR / f"{name}.json").read_text())


def test_historical_job_vault_deltas_match_boundary_trade_amounts():
    """HISTORICAL EVIDENCE (JOB): the boundary transaction's vault
    pre->post deltas equal the boundary trade's amounts exactly —
    token vault +9,396.663248 JOB, SOL vault -0.214635558 SOL to the
    trader and -0.000054119 SOL fee (total -0.214689677), as verified
    in free-path REPORT.md §3.3. This is the reconciliation check the
    accuracy investigation applies to every pool."""
    ev = _load_evidence("JOB")
    tx = ev["raw_transaction"]
    meta = tx["meta"]
    pre = {b["mint"]: Decimal(b["uiTokenAmount"]["uiAmountString"])
           for b in meta["preTokenBalances"]
           if b["owner"] == POOL_PUMP}
    post = {b["mint"]: Decimal(b["uiTokenAmount"]["uiAmountString"])
            for b in meta["postTokenBalances"]
            if b["owner"] == POOL_PUMP}
    assert post[TOKEN] - pre[TOKEN] == Decimal("9396.663248")
    assert post[WSOL] - pre[WSOL] == Decimal("-0.214689677")


@pytest.mark.parametrize("name", ["ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"])
def test_historical_saved_evidence_vaults_and_totals_reproduce(name):
    """HISTORICAL EVIDENCE (offline): re-running find_vaults on each
    pool's saved raw boundary transaction reproduces the saved vault
    addresses, balances, side gap and total exactly. This pins the
    2 Dec 2026 measurements as reproducible from their own evidence."""
    ev = _load_evidence(name)
    sol, tok = find_vaults(ev["raw_transaction"], ev["pool"], ev["token_mint"])
    assert sol.address == ev["sol_vault"]["address"]
    assert tok.address == ev["token_vault"]["address"]
    assert sol.ui_amount == Decimal(ev["sol_vault"]["ui_amount"])
    assert tok.ui_amount == Decimal(ev["token_vault"]["ui_amount"])
    total = Decimal(ev["sol_usd"]) + Decimal(ev["token_usd"])
    assert total == Decimal(ev["boundary_liquidity_usd"])
    gap = (abs(Decimal(ev["sol_usd"]) - Decimal(ev["token_usd"])) / total * 100)
    assert gap == Decimal(ev["side_gap_pct"])
    assert ev["data_quality"] == "ok"
    assert "NOT proven exact" in ev["limitation"]


@pytest.mark.parametrize("name", ["ACT", "JOB", "ABR", "GROKTIMUS", "Pnut"])
def test_historical_saved_evidence_valuation_reproduces(name):
    """HISTORICAL EVIDENCE (offline): valuing the saved vault balances
    with the saved real boundary trade's own prices reproduces the
    saved USD totals exactly. Skipped if the research-workspace trade
    file is absent (it is read-only source evidence, not committed)."""
    path = RESEARCH_TRADES[name]
    if not path.exists():
        pytest.skip(f"research evidence absent: {path}")
    ev = _load_evidence(name)
    trade = parse_trade(json.loads(path.read_text())["body"]["data"][0])
    assert trade.tx_hash == ev["boundary_tx_hash"]
    sol, tok = find_vaults(ev["raw_transaction"], ev["pool"], ev["token_mint"])
    sol_usd, tok_usd = value_vaults(trade, sol, tok)
    assert sol_usd == Decimal(ev["sol_usd"])
    assert tok_usd == Decimal(ev["token_usd"])
    assert sol_usd + tok_usd == Decimal(ev["boundary_liquidity_usd"])
