"""WS3 — CoinGecko token→pools evidence artifact (spec §7.1).

Closes the artifact hole: the identity finding's evidence was the
CoinGecko token→pools response, which was never stored as a file,
so its refs list was empty by design. Now the response already
fetched by resolve_token() is persisted write-once through the
evidence store and threaded into the report. Fixture responses
only; zero live CoinGecko calls (the artifact reuses the fetched
response — get_token_pools is called exactly once per check).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from tailproof.experiments.evidence import EvidenceStore
from tailproof.identity.lineage import Confidence
from tailproof.identity.resolve import resolve_token
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
    Trade,
    TradesResult,
)
from tailproof.providers.coingecko.errors import CoinGeckoError
from tailproof.report import build_report
from tailproof.service import check_mint

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
SOL_VAULT = "DdMN1AS238XbjwWwX32AymdVtPwMRR9ELCtkRbj5N39D"
TOK_VAULT = "58wMRxQsqXFpvDNw7sFru43U8StJD4P5jHh8d18AR7Ww"


def _raw_pool_item(address, *, dex="pumpswap", base=JOB_MINT, quote=WSOL):
    """One token→pools ``data`` item exactly as the provider returns it."""
    return {
        "id": f"solana_{address}",
        "type": "pool",
        "attributes": {
            "address": address,
            "name": "JOB / SOL",
            "pool_created_at": "2026-10-27T19:13:00Z",
            "fdv_usd": "100000",
            "reserve_in_usd": "50000",
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{base}", "type": "token"}},
            "quote_token": {"data": {"id": f"solana_{quote}", "type": "token"}},
            "dex": {"data": {"id": dex, "type": "dex"}},
        },
    }


def _token_pool(item):
    return TokenPool(
        address=item["attributes"]["address"],
        name="JOB / SOL", dex="pumpswap",
        base_token_address=JOB_MINT, quote_token_address=WSOL,
        pool_created_at="2026-10-27T19:13:00Z",
        fdv_usd="100000", reserve_in_usd="50000",
        queried_mint=JOB_MINT, raw=item,
    )


class StubCoinGecko:
    """Counts get_token_pools calls: the artifact must reuse the
    fetched response, never fetch it again."""

    def __init__(self, *, pools=None, fail_pools=False):
        self._pools = pools if pools is not None else [
            _token_pool(_raw_pool_item(JOB_POOL)),
        ]
        self._fail_pools = fail_pools
        self.get_token_pools_calls = 0

    def get_token(self, network, mint):
        return {"name": "JOB", "symbol": "JOB", "decimals": 6}

    def get_token_pools(self, mint, **kw):
        self.get_token_pools_calls += 1
        if self._fail_pools:
            raise CoinGeckoError("pool discovery failed")
        return TokenPoolsResult(
            mint=mint, pools=self._pools, pages_fetched=1, complete=True,
        )

    def get_pool(self, network, pool):
        return {"base_token_price_usd": "0.001", "fdv_usd": "100000",
                "reserve_in_usd": "50000"}

    def trades_range(self, pool, from_iso, to_iso, **kw):
        trade = Trade(
            tx_hash="sigboundary",
            block_timestamp="2026-10-28T19:12:04Z",
            kind="sell", volume_in_usd=Decimal("21.89"),
            from_token_address=JOB_MINT, to_token_address=WSOL,
            from_token_amount="9396.663248",
            to_token_amount="0.214635558",
            price_from_in_usd=Decimal("0.002330461028255312"),
            price_to_in_usd=Decimal("102.026699113401249"),
            raw={},
        )
        return TradesResult(
            pool=pool, from_iso=from_iso, to_iso=to_iso, trades=[trade],
            pages_fetched=1, total_volume_usd=Decimal("21.89"),
            data_quality="ok", complete=True,
        )

    def last_trade_at_or_before(self, pool, from_iso, to_iso, **kw):
        return None


class StubRpc:
    def __init__(self):
        self.calls_made = 0

    def call(self, method, params):
        assert method == "getSignaturesForAddress"
        self.calls_made += 1
        return []

    def get_transaction(self, signature, **kw):
        return {
            "slot": 462590060,
            "blockTime": 1793214724,
            "transaction": {"message": {"accountKeys": [
                "somebody", SOL_VAULT, TOK_VAULT,
            ]}},
            "meta": {"postTokenBalances": [
                {"accountIndex": 1, "mint": WSOL, "owner": JOB_POOL,
                 "uiTokenAmount": {"amount": "637506038260",
                                  "uiAmountString": "637.50603826",
                                  "decimals": 9}},
                {"accountIndex": 2, "mint": JOB_MINT, "owner": JOB_POOL,
                 "uiTokenAmount": {"amount": "28445069730258",
                                  "uiAmountString": "28445069.730258",
                                  "decimals": 6}},
            ]},
        }


def _identity_finding(report):
    return next(
        f for f in report.data["findings"]
        if f["subject"] == "token identity (mint)"
    )


# -- resolve_token captures the already-fetched response -------------------

def test_resolve_token_captures_pools_response_as_returned():
    raw = _raw_pool_item(JOB_POOL)
    cg = StubCoinGecko()
    resolution = resolve_token(JOB_MINT, cg)
    assert cg.get_token_pools_calls == 1
    response = resolution.pools_response
    assert response is not None
    assert response["endpoint"] == (
        f"/onchain/networks/solana/tokens/{JOB_MINT}/pools"
    )
    assert response["mint"] == JOB_MINT
    assert response["network"] == "solana"
    assert response["pages_fetched"] == 1
    assert response["complete"] is True
    assert response["observed_at"]  # ISO UTC observation time
    # Pool records are the raw items as returned — not the
    # resolver's normalised view of them.
    assert response["pools"] == [raw]
    assert response["pools"][0]["attributes"]["address"] == JOB_POOL
    # The raw response is NOT in the report-facing dict: the report
    # JSON must not carry raw provider envelopes.
    assert "pools_response" not in resolution.to_dict()


def test_resolve_token_failure_has_no_pools_response():
    cg = StubCoinGecko(fail_pools=True)
    resolution = resolve_token(JOB_MINT, cg)
    assert resolution.pools_error is not None
    assert resolution.pools_response is None
    assert resolution.confidence is Confidence.UNRESOLVED


# -- check_mint persists the artifact and threads the ref ------------------

def test_check_mint_stores_identity_artifact_and_threads_ref(tmp_path):
    cg = StubCoinGecko()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=StubRpc(), store=store)
    assert outcome.status == "completed"
    # Zero new live calls: the artifact reuses the fetched response.
    assert cg.get_token_pools_calls == 1
    artifact_entries = [
        e for e in outcome.evidence_entries
        if e["label"].startswith("coingecko-token-pools-")
    ]
    assert len(artifact_entries) == 1
    entry = artifact_entries[0]
    assert entry["filename"].endswith(".json")
    assert len(entry["sha256"]) == 64
    # The stored file is the normalised response, exactly as
    # documented: endpoint, mint, observation time, pool records
    # as returned.
    stored = json.loads((store.root / entry["filename"]).read_text())
    assert stored["endpoint"] == (
        f"/onchain/networks/solana/tokens/{JOB_MINT}/pools"
    )
    assert stored["mint"] == JOB_MINT
    assert stored["observed_at"]
    assert stored["pools"][0]["attributes"]["address"] == JOB_POOL
    assert store.verify().ok is True
    # The identity finding carries the real artifact reference in
    # the "filename sha256 ..." format used elsewhere.
    finding = _identity_finding(outcome.report)
    assert finding["label"] == "VERIFIED"
    assert finding["evidence_refs"] == [
        f"evidence {entry['filename']} sha256 {entry['sha256']}"
    ]
    assert entry["filename"] in outcome.report.markdown
    # §8 lists the artifact alongside the other evidence files.
    assert any(
        entry["filename"] in line
        for line in outcome.report.markdown.splitlines()
        if line.startswith("- `")
    )
    # The report JSON carries no raw provider envelope.
    assert "attributes" not in json.dumps(outcome.report.data)
    assert "relationships" not in json.dumps(outcome.report.data)


def test_check_mint_no_measurable_pool_still_stores_artifact(tmp_path):
    # Quote-side only: discovered, never measured, identity
    # UNRESOLVED — but the token→pools response was fetched and
    # stored, and it IS the evidence for the UNRESOLVED finding.
    raw = _raw_pool_item(JOB_POOL, base="other-mint", quote=JOB_MINT)
    pool = TokenPool(
        address=JOB_POOL, name="OTHER / JOB", dex="pumpswap",
        base_token_address="other-mint", quote_token_address=JOB_MINT,
        pool_created_at="2026-10-27T19:13:00Z",
        queried_mint=JOB_MINT, raw=raw,
    )
    cg = StubCoinGecko(pools=[pool])
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=StubRpc(), store=store)
    assert outcome.status == "completed"
    assert cg.get_token_pools_calls == 1
    assert any(
        e["label"].startswith("coingecko-token-pools-")
        for e in outcome.evidence_entries
    )
    finding = outcome.report.data["findings"][0]
    assert finding["subject"] == "token identity"
    assert finding["label"] == "UNKNOWN"
    assert len(finding["evidence_refs"]) == 1
    assert finding["evidence_refs"][0].startswith("evidence ")
    assert "sha256" in finding["evidence_refs"][0]


def test_check_mint_pool_discovery_failure_has_no_artifact(tmp_path):
    cg = StubCoinGecko(fail_pools=True)
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(JOB_MINT, coingecko=cg, rpc=StubRpc(), store=store)
    assert outcome.status == "could_not_run"
    assert cg.get_token_pools_calls == 1
    assert not [
        e for e in outcome.evidence_entries
        if e["label"].startswith("coingecko-token-pools-")
    ]
    assert not list(store.root.glob("*coingecko-token-pools-*"))
    # The identity finding stays UNKNOWN with empty refs and an
    # explicit explanation — missing evidence is never described
    # as evidence of absence.
    findings = outcome.report.data["findings"]
    assert [f["label"] for f in findings] == ["UNKNOWN"]
    assert findings[0]["subject"] == "token identity"
    assert findings[0]["evidence_refs"] == []
    assert "CoinGecko data was unavailable" in outcome.report.markdown


def test_two_checks_same_mint_store_two_artifacts(tmp_path):
    """Same-second label collision retries (1.1 s) instead of
    overwriting: write-once, never overwritten."""
    cg = StubCoinGecko()
    store = EvidenceStore(tmp_path / "evidence")
    first = check_mint(JOB_MINT, coingecko=cg, rpc=StubRpc(), store=store)
    second = check_mint(JOB_MINT, coingecko=cg, rpc=StubRpc(), store=store)
    first_file = next(
        e["filename"] for e in first.evidence_entries
        if e["label"].startswith("coingecko-token-pools-")
    )
    second_file = next(
        e["filename"] for e in second.evidence_entries
        if e["label"].startswith("coingecko-token-pools-")
    )
    assert first_file != second_file
    assert store.verify().ok is True


# -- build_report backwards compatibility -----------------------------------

def test_build_report_without_artifact_keeps_empty_identity_refs():
    from tailproof.identity.resolve import TokenResolution
    from tailproof.identity.lineage import TokenRecord

    resolution = TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=TokenRecord(mint=JOB_MINT, pools=[]),
        pools=[],
    )
    resolution.record.confidence = Confidence.MEDIUM
    report = build_report(
        resolution=resolution, market_summaries=[], observations=[],
        evidence_entries=[], errors=[],
    )
    finding = next(
        f for f in report.data["findings"]
        if f["subject"] == "token identity (mint)"
    )
    assert finding["evidence_refs"] == []
