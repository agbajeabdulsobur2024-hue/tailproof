"""Measured executability (insight 04): Jupiter exit simulation.

Two kinds of fixtures live here, kept strictly apart:

- REAL quotes: ``fixtures/jupiter/jupiter_quote_job_*_2026-12-09.json``
  — verbatim Jupiter Swap API v1 responses fetched live 9 Dec 2026
  (see ``fixtures/jupiter/PROVENANCE.md`` for source, date and
  sha256). The simulation math and the bps-gap tests run against
  these; nothing in them is invented.
- SYNTHETIC plumbing fakes (``_SyntheticJupiter`` and the stub
  providers below): they prove the code runs end-to-end through
  ``check_mint`` — they are NOT measurements and never stand in
  for a real quote.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.executability import (
    EXIT_TIERS_USD,
    render_executability_lines,
    simulate_exit,
    unknown_executability,
)
from tailproof.providers.jupiter.client import (
    JupiterClient,
    JupiterError,
    parse_quote_response,
)

REPO = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "jupiter"

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
# The GeckoTerminal spot price the probe sized the tiers from
# (see fixtures/jupiter/PROVENANCE.md). Jupiter's own
# swapUsdValue across the three saved quotes implies a SOL price
# of ~$60.22; the tests use Decimal("60.22") as the SOL price so
# the realised USD can be checked against Jupiter's own USD
# valuation as a cross-check.
PROBE_SPOT = "0.003479898354"
PROBE_SOL_PRICE = "60.22"

EXPECTED_SHA256 = {
    "jupiter_quote_job_500_2026-12-09.json": (
        "b01ee877c8e9e258c389b75b92fab766b911de6cbf9f1f50d48ac8407f52387b"
    ),
    "jupiter_quote_job_2500_2026-12-09.json": (
        "01569438aaa9e3b10616f129d2acf2c62be9c917fae5bf2d95f63aa44d2b002b"
    ),
    "jupiter_quote_job_10000_2026-12-09.json": (
        "297b17359feb0ab9b0b425e4e7628a07e5d08f2a488154de466dd37b63103f9b"
    ),
}


def _fixture(tier: str) -> dict:
    return json.loads(
        (FIXTURES / f"jupiter_quote_job_{tier}_2026-12-09.json").read_text()
    )


# -- real-quote fixtures ---------------------------------------------------

def test_fixture_hashes_match_provenance():
    """Write-once integrity: the saved real quotes hash as recorded."""
    for filename, expected in EXPECTED_SHA256.items():
        path = FIXTURES / filename
        assert path.is_file(), f"missing fixture {filename}"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == expected, f"{filename} changed since save"


def test_parse_real_quote_fixtures():
    """Each saved real quote parses: outAmount, route, impact."""
    for tier in ("500", "2500", "10000"):
        body = _fixture(tier)
        quote = parse_quote_response(
            body, input_mint=JOB_MINT, output_mint=WSOL,
            quoted_at_utc="2026-12-09T07:19:00Z",
            endpoint="https://api.jup.ag/swap/v1/quote",
        )
        assert quote.in_amount_raw == body["inAmount"]
        assert quote.out_amount_raw == body["outAmount"]
        assert quote.out_amount_raw.isdigit()
        # Every tier routed 100% through the measurable pool.
        assert quote.route_amm_keys == [JOB_POOL]
        assert quote.price_impact_pct == body["priceImpactPct"]
        assert quote.swap_usd_value == body["swapUsdValue"]


class _FixtureJupiter:
    """Fake client replaying the saved REAL quotes, by amount.

    Dispatches on the exact base-unit amount ``simulate_exit``
    computes from the probe spot price — the fixture inAmounts
    are exactly those amounts, so the replay is faithful, not
    approximate. Records every call.
    """

    def __init__(self):
        self.calls: list[int] = []

    def get_quote(self, *, input_mint, output_mint, amount_raw,
                  slippage_bps=50):
        self.calls.append(amount_raw)
        for tier in ("500", "2500", "10000"):
            body = _fixture(tier)
            if int(body["inAmount"]) == amount_raw:
                return parse_quote_response(
                    body, input_mint=input_mint, output_mint=output_mint,
                    quoted_at_utc="2026-12-09T07:19:00Z",
                    endpoint="https://api.jup.ag/swap/v1/quote",
                )
        raise JupiterError(f"no saved quote for amount {amount_raw}")


def test_simulate_exit_from_real_quotes():
    """The three tiers, computed from the real quotes.

    Realised USD is outAmount SOL x the SOL price, recomputed
    here independently; slippage and the bps gap are recomputed
    from the two real prices (CoinGecko spot vs Jupiter-implied
    price). Realised USD also agrees with Jupiter's own
    swapUsdValue within 0.5% — a cross-check, not the basis.
    """
    result = simulate_exit(
        jupiter=_FixtureJupiter(), mint=JOB_MINT, pool=JOB_POOL,
        spot_price_usd=PROBE_SPOT, sol_price_usd=PROBE_SOL_PRICE,
        decimals=6,
    )
    assert result.status == "ok"
    assert result.classification == "OBSERVED"
    assert [t.sell_usd for t in result.tiers] == ["500", "2500", "10000"]
    spot = Decimal(PROBE_SPOT)
    sol_price = Decimal(PROBE_SOL_PRICE)
    for tier, tier_size in zip(result.tiers, EXIT_TIERS_USD):
        body = _fixture(str(tier_size))
        out_sol = Decimal(body["outAmount"]) / Decimal(10) ** 9
        expected_realised = out_sol * sol_price
        assert Decimal(tier.realised_usd) == expected_realised
        tokens_ui = Decimal(body["inAmount"]) / Decimal(10) ** 6
        expected_price = expected_realised / tokens_ui
        assert Decimal(tier.jupiter_price_usd) == expected_price
        expected_slippage = (
            (Decimal(tier_size) - expected_realised)
            / Decimal(tier_size) * Decimal(100)
        )
        assert Decimal(tier.slippage_pct) == expected_slippage
        expected_gap = (expected_price - spot) / spot * Decimal(10000)
        assert Decimal(tier.gap_bps) == expected_gap
        # Jupiter's own USD valuation agrees (cross-check).
        assert abs(
            Decimal(tier.realised_usd) - Decimal(body["swapUsdValue"])
        ) / Decimal(body["swapUsdValue"]) < Decimal("0.005")
        assert tier.route_uses_measurable_pool is True
        assert tier.route_pool_addresses == [JOB_POOL]
        assert tier.quoted_at_utc == "2026-12-09T07:19:00Z"


def test_bps_gap_is_computed_from_the_two_real_prices():
    """The $500 tier's gap, hand-computed from spot vs Jupiter price."""
    result = simulate_exit(
        jupiter=_FixtureJupiter(), mint=JOB_MINT, pool=JOB_POOL,
        spot_price_usd=PROBE_SPOT, sol_price_usd=PROBE_SOL_PRICE,
        decimals=6,
    )
    tier = result.tiers[0]
    body = _fixture("500")
    jupiter_price = (
        (Decimal(body["outAmount"]) / Decimal(10) ** 9)
        * Decimal(PROBE_SOL_PRICE)
        / (Decimal(body["inAmount"]) / Decimal(10) ** 6)
    )
    expected_gap = (
        (jupiter_price - Decimal(PROBE_SPOT)) / Decimal(PROBE_SPOT)
        * Decimal(10000)
    )
    assert Decimal(tier.gap_bps) == expected_gap
    # The gap is negative: Jupiter executes below the spot.
    assert Decimal(tier.gap_bps) < 0


# -- UNKNOWN paths: never a number -----------------------------------------

def test_no_measurable_pool_yields_unknown_not_a_number():
    """No measurable pool: UNKNOWN, no quote attempted, no figure."""
    fake = _FixtureJupiter()
    result = simulate_exit(
        jupiter=fake, mint=JOB_MINT, pool=None,
        spot_price_usd=PROBE_SPOT, sol_price_usd=PROBE_SOL_PRICE,
        decimals=6,
    )
    assert result.status == "unknown"
    assert result.classification == "UNKNOWN"
    assert result.tiers == []
    assert fake.calls == []
    assert "measurable pool" in (result.reason or "")
    lines = render_executability_lines(result.to_dict())
    text = "\n".join(lines)
    assert "UNKNOWN" in text
    assert "would realise" not in text


def test_missing_spot_price_yields_unknown_without_quoting():
    fake = _FixtureJupiter()
    result = simulate_exit(
        jupiter=fake, mint=JOB_MINT, pool=JOB_POOL,
        spot_price_usd=None, sol_price_usd=PROBE_SOL_PRICE,
        decimals=6,
    )
    assert result.status == "unknown"
    assert result.tiers == []
    assert fake.calls == []


def test_quote_failure_yields_unknown_not_a_number():
    class _Failing:
        def get_quote(self, **kw):
            raise JupiterError("Jupiter quote HTTP 503")

    result = simulate_exit(
        jupiter=_Failing(), mint=JOB_MINT, pool=JOB_POOL,
        spot_price_usd=PROBE_SPOT, sol_price_usd=PROBE_SOL_PRICE,
        decimals=6,
    )
    assert result.status == "unknown"
    assert result.classification == "UNKNOWN"
    assert result.tiers == []
    assert "503" in (result.reason or "")


def test_partial_failure_reports_quoted_tiers_and_unknown_rest():
    """Two tiers quote, one fails: partial — quoted tiers stand,
    the failed tier is UNKNOWN with its reason, never a number."""
    class _FailOnce(_FixtureJupiter):
        def get_quote(self, *, input_mint, output_mint, amount_raw,
                      slippage_bps=50):
            if amount_raw == int(_fixture("10000")["inAmount"]):
                raise JupiterError("Jupiter quote HTTP 503")
            return super().get_quote(
                input_mint=input_mint, output_mint=output_mint,
                amount_raw=amount_raw, slippage_bps=slippage_bps)

    result = simulate_exit(
        jupiter=_FailOnce(), mint=JOB_MINT, pool=JOB_POOL,
        spot_price_usd=PROBE_SPOT, sol_price_usd=PROBE_SOL_PRICE,
        decimals=6,
    )
    assert result.status == "partial"
    assert result.classification == "OBSERVED"
    assert [t.sell_usd for t in result.tiers] == ["500", "2500"]
    assert len(result.failed_tiers) == 1
    assert result.failed_tiers[0]["sell_usd"] == "10000"
    lines = render_executability_lines(result.to_dict())
    text = "\n".join(lines)
    assert "would realise" in text
    assert "could not be quoted" in text


def test_render_unknown_and_not_run_lines():
    unknown = unknown_executability(
        mint=JOB_MINT, pool=None,
        reason="No measurable pool exists for this token.",
    )
    text = "\n".join(render_executability_lines(unknown.to_dict()))
    assert "### Exit simulation (Jupiter quote)" in text
    assert "UNKNOWN" in text
    assert "No measurable pool exists" in text
    not_run = "\n".join(render_executability_lines(None))
    assert "UNKNOWN" in not_run
    assert "would realise" not in not_run


def test_render_ok_lines_carry_tiers_timestamps_and_pool():
    result = simulate_exit(
        jupiter=_FixtureJupiter(), mint=JOB_MINT, pool=JOB_POOL,
        spot_price_usd=PROBE_SPOT, sol_price_usd=PROBE_SOL_PRICE,
        decimals=6,
    )
    text = "\n".join(render_executability_lines(result.to_dict()))
    assert "### Exit simulation (Jupiter quote)" in text
    assert "OBSERVED" in text
    assert "would realise" in text
    assert "2026-12-09T07:19:00Z" in text
    assert JOB_POOL in text
    assert "bps" in text
    # No risk label, ever.
    assert "low liquidity risk" not in text.lower()
    assert "safe" not in text.lower()


# -- client transport behaviour --------------------------------------------

class _FakeTransport:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def request(self, method, path):
        self.calls += 1
        return self._responses.pop(0)


def test_jupiter_client_retries_then_parses():
    transport = _FakeTransport([
        (503, {}, {"error": "unavailable"}),
        (200, {}, _fixture("500")),
    ])
    client = JupiterClient(
        transport=transport, min_interval_s=0, sleep=lambda _: None,
    )
    quote = client.get_quote(input_mint=JOB_MINT, amount_raw=143682357683)
    assert transport.calls == 2
    assert quote.out_amount_raw == _fixture("500")["outAmount"]


def test_jupiter_client_does_not_retry_404():
    transport = _FakeTransport([(404, {}, {"error": "not found"})])
    client = JupiterClient(
        transport=transport, min_interval_s=0, sleep=lambda _: None,
    )
    with pytest.raises(JupiterError, match="HTTP 404"):
        client.get_quote(input_mint=JOB_MINT, amount_raw=1000)
    assert transport.calls == 1


def test_parse_quote_response_rejects_missing_out_amount():
    with pytest.raises(JupiterError, match="outAmount"):
        parse_quote_response(
            {"inAmount": "1000"}, input_mint=JOB_MINT, output_mint=WSOL,
        )


# -- service wiring ---------------------------------------------------------
# Stub providers mirroring tests/unit/test_product_service_layer.py
# (self-contained: no import from another test module).

from tailproof.providers.coingecko.client import (  # noqa: E402
    TokenPool,
    TokenPoolsResult,
    Trade,
)
from tailproof.liquidity.walk import WalkResult  # noqa: E402


class _StubCoinGecko:
    def __init__(self, *, token_attrs, pools, trades):
        self._token_attrs = token_attrs
        self._pools = pools
        self._trades = trades
        self.trades_range_calls: list = []
        self.ohlcv_calls: list = []
        self.ohlcv_result = None

    def get_token(self, network, mint):
        return self._token_attrs

    def get_token_pools(self, mint, **kw):
        return TokenPoolsResult(mint=mint, pools=self._pools,
                                pages_fetched=1, complete=True)

    def ohlcv_hourly(self, pool, from_iso, to_iso, **kw):
        self.ohlcv_calls.append((pool, from_iso, to_iso, dict(kw)))
        if self.ohlcv_result is None:
            raise AssertionError(
                "ohlcv_hourly called without a scripted result")
        return self.ohlcv_result

    def get_pool(self, network, pool):
        return {"base_token_price_usd": "0.001",
                "quote_token_price_usd": PROBE_SOL_PRICE,
                "fdv_usd": "100000", "reserve_in_usd": "50000"}

    def trades_range(self, pool, from_iso, to_iso, **kw):
        from tailproof.providers.coingecko.client import TradesResult
        self.trades_range_calls.append((pool, from_iso, to_iso, dict(kw)))
        return TradesResult(pool=pool, from_iso=from_iso, to_iso=to_iso,
                            trades=self._trades, pages_fetched=1,
                            total_volume_usd=Decimal("21.89"),
                            data_quality="ok", complete=True)

    def last_trade_at_or_before(self, pool, from_iso, to_iso, **kw):
        return self._trades[0] if self._trades else None


def _token_pool(address, *, dex, base, quote):
    return TokenPool(address=address, name="JOB / SOL", dex=dex,
                     base_token_address=base, quote_token_address=quote,
                     pool_created_at="2026-10-27T19:13:00Z",
                     fdv_usd="100000", reserve_in_usd="50000",
                     queried_mint=JOB_MINT)


def _trade(*, tx_hash="sigboundary"):
    return Trade(
        tx_hash=tx_hash, block_timestamp="2026-10-28T19:12:04Z",
        kind="sell", volume_in_usd=Decimal("21.89"),
        from_token_address=JOB_MINT, to_token_address=WSOL,
        from_token_amount="9396.663248", to_token_amount="0.214635558",
        price_from_in_usd=Decimal("0.002330461028255312"),
        price_to_in_usd=Decimal("102.026699113401249"),
        raw={},
    )


_SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
_TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


def _tx(owner):
    return {
        "slot": 462590060,
        "blockTime": 1793214724,
        "transaction": {"message": {"accountKeys": [
            "somebody", _SOL_VAULT, _TOK_VAULT,
        ]}},
        "meta": {"postTokenBalances": [
            {"accountIndex": 1, "mint": WSOL, "owner": owner,
             "uiTokenAmount": {"amount": "637506038260",
                               "uiAmountString": "637.50603826",
                               "decimals": 9}},
            {"accountIndex": 2, "mint": JOB_MINT, "owner": owner,
             "uiTokenAmount": {"amount": "28445069730258",
                               "uiAmountString": "28445069.730258",
                               "decimals": 6}},
        ]},
    }


class _StubRpc:
    def __init__(self, tx, *, pages=None):
        self._tx = tx
        self._pages = list(pages) if pages is not None else []

    def call(self, method, params):
        assert method == "getSignaturesForAddress"
        return self._pages.pop(0) if self._pages else []

    def get_transaction(self, signature, **kw):
        return self._tx

    def get_mint_info(self, address):
        return {"supply": 974087362501499, "decimals": 6,
                "is_initialized": True, "mint_authority": None,
                "freeze_authority": None, "account_owner": "Tokenkeg"}


def _stub_clients(*, pools=None, trades=None, token_attrs=None):
    cg = _StubCoinGecko(
        token_attrs=token_attrs
        if token_attrs is not None
        else {"name": "JOB", "symbol": "JOB", "decimals": 6},
        pools=pools if pools is not None else [
            _token_pool(JOB_POOL, dex="pumpswap", base=JOB_MINT,
                        quote=WSOL)],
        trades=trades if trades is not None else [_trade()])
    rpc = _StubRpc(_tx(JOB_POOL))
    return cg, rpc


class _SyntheticJupiter:
    """SYNTHETIC plumbing fake only — a fixed 1 SOL output per
    tier, routed through the measured pool. Proves the wiring
    runs; it is NOT a measurement. Real-quote math is covered
    by the fixture tests above."""

    def __init__(self):
        self.calls: list[int] = []

    def get_quote(self, *, input_mint, output_mint, amount_raw,
                  slippage_bps=50):
        from tailproof.providers.jupiter.client import parse_quote_response
        self.calls.append(amount_raw)
        return parse_quote_response(
            {"inputMint": input_mint, "outputMint": output_mint,
             "inAmount": str(amount_raw), "outAmount": "1000000000",
             "priceImpactPct": "0.01", "swapUsdValue": "60.22",
             "routePlan": [{"swapInfo": {"ammKey": JOB_POOL}}]},
            input_mint=input_mint, output_mint=output_mint,
            quoted_at_utc="2026-12-09T07:19:00Z",
            endpoint="https://api.jup.ag/swap/v1/quote",
        )


def test_check_mint_no_measurable_pool_executability_unknown(tmp_path):
    """Service level: every pool identified-not-measured means the
    report's executability is UNKNOWN — never a simulated number
    from an unmeasured pool — and no quote is attempted."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients(pools=[
        _token_pool("bonding-pool", dex="pump-fun", base=JOB_MINT,
                    quote=WSOL)])
    store = EvidenceStore(tmp_path / "evidence")
    fake = _SyntheticJupiter()
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store,
                         jupiter=fake)
    assert outcome.status == "completed"
    assert fake.calls == []
    executability = outcome.report.data["executability"]
    assert executability["status"] == "unknown"
    assert executability["classification"] == "UNKNOWN"
    assert executability["tiers"] == []
    assert "measurable pool" in (executability["reason"] or "")
    assert "UNKNOWN" in outcome.report.markdown
    assert "would realise" not in outcome.report.markdown


def test_check_mint_measurable_pool_executability_ok(tmp_path):
    """Service level: a measured pool gets three quoted tiers in
    the report data and Markdown, with raw quotes in the evidence
    store (write-once, with refs)."""
    from tailproof.experiments.evidence import EvidenceStore
    from tailproof.service import check_mint

    cg, rpc = _stub_clients()
    store = EvidenceStore(tmp_path / "evidence")
    fake = _SyntheticJupiter()
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=rpc, store=store,
                         jupiter=fake)
    assert outcome.status == "completed"
    assert len(fake.calls) == 3
    executability = outcome.report.data["executability"]
    assert executability["status"] == "ok"
    assert executability["classification"] == "OBSERVED"
    assert executability["pool"] == JOB_POOL
    assert [t["sell_usd"] for t in executability["tiers"]] == [
        "500", "2500", "10000"]
    assert all(
        t["route_uses_measurable_pool"] for t in executability["tiers"])
    assert executability["evidence_refs"] != []
    assert "### Exit simulation (Jupiter quote)" in outcome.report.markdown
    assert "would realise" in outcome.report.markdown
    assert store.verify().ok is True
    stored_names = {p.name for p in store.root.iterdir()}
    assert any("jupiter-quote" in name for name in stored_names)
