"""WS7 gap 46 — full degraded-mode investigation (spec §17 ID 46).

When CoinGecko is blocked/unavailable — breaker/budget refusal,
outage (5xx), rate limit (429), timeout — the investigation must
still proceed on Solana evidence: identity resolution and pool
discovery from the public Solana RPC (Raydium AMM V4 + PumpSwap
``getProgramAccounts``), plus current vault balances for the
discovered pools. The report marks CoinGecko coverage
unavailable/blocked explicitly, never presents unavailable/stale/
cached CoinGecko data as live, never substitutes another source
as CoinGecko (IDs 47/48), and its verdict stays INSUFFICIENT
EVIDENCE (ID 54). A hard budget block prevents CoinGecko calls
(ID 50): the degraded run builds no CoinGecko client at all.

All fixtures are SYNTHETIC; no live CoinGecko or Solana RPC calls
are made. Every CoinGecko failure mode is a fake (breaker refusal,
HTTP 429/5xx via the error taxonomy, timeout via TransportError,
budget block via ``coingecko=None``).
"""

from __future__ import annotations

import base64
import json
import struct
import time

import pytest
from fastapi.testclient import TestClient

import backend.engine as engine_mod
import backend.main as main_mod
from backend.main import create_app
from backend.store import MemoryStore
from tailproof.experiments.evidence import EvidenceStore
from tailproof.identity.lineage import Confidence
from tailproof.identity.resolve import failure_kind
from tailproof.identity.solana_resolve import build_degraded_resolution
from tailproof.providers.coingecko.errors import (
    AuthError,
    RateLimitError,
    ServerError,
    TransportError,
)
from tailproof.providers.solana_rpc.client import (
    SolanaRpcClient,
    base58_decode,
    base58_encode,
    parse_spl_mint_account,
    parse_spl_token_account,
)
from tailproof.providers.solana_rpc.pools import (
    PUMPSWAP_PROGRAM_ID,
    RAYDIUM_AMM_V4_PROGRAM_ID,
    collect_pool_vault_balances,
    discover_pools_for_mint,
    parse_pumpswap_pool,
    parse_raydium_amm_v4_pool,
)
from tailproof.report import build_report
from tailproof.service import check_mint
from test_api import JOB_MINT, JOB_POOL, _fake_report, _poll_completed, _test_config

WSOL = "So11111111111111111111111111111111111111112"


# -- synthetic on-chain accounts --------------------------------------------

def _pubkey_bytes(seed: int) -> bytes:
    """32 deterministic bytes (never the zero key)."""
    return bytes(((seed + i) % 251 + 1) for i in range(32))


def _raydium_account(*, mint: str, quote_mint: str, pool_open_time: int,
                     base_vault: str, quote_vault: str) -> bytes:
    """Synthetic 752-byte Raydium AMM V4 pool state account."""
    data = bytearray(752)
    struct.pack_into("<Q", data, 224, pool_open_time)
    data[336:368] = base58_decode(base_vault)
    data[368:400] = base58_decode(quote_vault)
    data[400:432] = base58_decode(mint)
    data[432:464] = base58_decode(quote_mint)
    data[464:496] = _pubkey_bytes(90)
    return bytes(data)


def _pumpswap_account(*, mint: str, quote_mint: str,
                      base_vault: str, quote_vault: str) -> bytes:
    """Synthetic 244-byte PumpSwap Pool account."""
    data = bytearray(244)
    data[8] = 254  # pool_bump
    struct.pack_into("<H", data, 9, 0)  # index (canonical)
    data[11:43] = _pubkey_bytes(70)  # creator
    data[43:75] = base58_decode(mint)
    data[75:107] = base58_decode(quote_mint)
    data[107:139] = _pubkey_bytes(80)  # lp_mint
    data[139:171] = base58_decode(base_vault)
    data[171:203] = base58_decode(quote_vault)
    struct.pack_into("<Q", data, 203, 123456)
    data[211:243] = _pubkey_bytes(60)  # coin_creator
    data[243] = 0  # is_mayhem_mode
    return bytes(data)


def _token_account(*, mint: str, amount: int) -> bytes:
    """Synthetic 165-byte SPL token account (vault)."""
    data = bytearray(165)
    data[0:32] = base58_decode(mint)
    data[32:64] = _pubkey_bytes(50)  # owner
    struct.pack_into("<Q", data, 64, amount)
    data[108] = 1  # state: initialized
    return bytes(data)


def _mint_bytes() -> bytes:
    """Synthetic 82-byte SPL mint account (6 decimals)."""
    data = bytearray(82)
    struct.pack_into("<I", data, 0, 1)
    data[4:36] = _pubkey_bytes(1)
    struct.pack_into("<Q", data, 36, 1_000_000_000)
    data[44] = 6
    data[45] = 1
    struct.pack_into("<I", data, 46, 0)
    return bytes(data)


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


# -- fakes --------------------------------------------------------------------

class _FailingCoinGecko:
    """CoinGecko stub that fails every lookup with one error kind."""

    def __init__(self, error):
        self._error = error
        self.calls: list[str] = []

    def get_token(self, network, mint):
        self.calls.append("get_token")
        raise self._error

    def get_token_pools(self, mint, **kw):
        self.calls.append("get_token_pools")
        raise self._error


class _PartialCoinGecko:
    """Token lookup succeeds (live CoinGecko metadata); pools fail."""

    def __init__(self, pools_error):
        self._pools_error = pools_error
        self.calls: list[str] = []

    def get_token(self, network, mint):
        self.calls.append("get_token")
        return {"name": "JOB", "symbol": "JOB", "decimals": 6,
                "launchpad_details": None}

    def get_token_pools(self, mint, **kw):
        self.calls.append("get_token_pools")
        raise self._pools_error


class _FakeRpc:
    """Stub RPC with canned mint, program-accounts and vault data."""

    def __init__(self, *, mint_info=None, raydium=None, pumpswap=None,
                 vaults=None, program_errors=None):
        self._mint_info = mint_info
        self._raydium = raydium or []
        self._pumpswap = pumpswap or []
        self._vaults = vaults or {}
        self._program_errors = program_errors or {}
        self.program_filters: list[tuple] = []
        self.calls: list[str] = []

    def get_mint_info(self, address):
        self.calls.append("get_mint_info")
        return self._mint_info

    def get_program_accounts(self, program_id, filters=None):
        self.calls.append("get_program_accounts")
        self.program_filters.append((program_id, filters))
        if program_id in self._program_errors:
            raise self._program_errors[program_id]
        items = (
            self._raydium
            if program_id == RAYDIUM_AMM_V4_PROGRAM_ID
            else self._pumpswap
        )
        return [
            {"pubkey": addr,
             "account": {"data": [_b64(raw), "base64"],
                         "owner": program_id}}
            for addr, raw in items
        ]

    def get_account_info(self, address):
        self.calls.append("get_account_info")
        raw = self._vaults.get(address)
        if raw is None:
            return None
        return {"data": [_b64(raw), "base64"],
                "owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                "lamports": 2039280, "executable": False}


def _mint_info():
    return {
        "supply": 1_000_000_000,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": base58_encode(_pubkey_bytes(1)),
        "freeze_authority": None,
        "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def _discovery_rpc(*, program_errors=None):
    """Fake RPC: one Raydium pool + one PumpSwap pool for JOB_MINT."""
    raydium_pool = base58_encode(_pubkey_bytes(101))
    pumpswap_pool = base58_encode(_pubkey_bytes(111))
    raydium_base_vault = base58_encode(_pubkey_bytes(121))
    raydium_quote_vault = base58_encode(_pubkey_bytes(131))
    pumpswap_base_vault = base58_encode(_pubkey_bytes(141))
    pumpswap_quote_vault = base58_encode(_pubkey_bytes(151))
    return _FakeRpc(
        mint_info=_mint_info(),
        raydium=[(raydium_pool, _raydium_account(
            mint=JOB_MINT, quote_mint=WSOL, pool_open_time=1793145600,
            base_vault=raydium_base_vault,
            quote_vault=raydium_quote_vault))],
        pumpswap=[(pumpswap_pool, _pumpswap_account(
            mint=JOB_MINT, quote_mint=WSOL,
            base_vault=pumpswap_base_vault,
            quote_vault=pumpswap_quote_vault))],
        vaults={
            raydium_base_vault: _token_account(
                mint=JOB_MINT, amount=500_000_000_000),
            raydium_quote_vault: _token_account(
                mint=WSOL, amount=123_456_789),
            pumpswap_base_vault: _token_account(
                mint=JOB_MINT, amount=250_000_000_000),
            pumpswap_quote_vault: _token_account(
                mint=WSOL, amount=98_765_432),
        },
        program_errors=program_errors,
    ), {
        "raydium_pool": raydium_pool,
        "pumpswap_pool": pumpswap_pool,
        "raydium_base_vault": raydium_base_vault,
        "raydium_quote_vault": raydium_quote_vault,
        "pumpswap_base_vault": pumpswap_base_vault,
        "pumpswap_quote_vault": pumpswap_quote_vault,
    }


def _finding_labels(report):
    """Labels of the §6 Markdown findings, in order."""
    lines = report.markdown.splitlines()
    start = lines.index("## 6. Findings")
    labels = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            labels.append(line[2:].split(" — ", 1)[0])
    return labels


def _degraded_outcome(tmp_path, *, coingecko=None, rpc=None, mint=JOB_MINT,
                      pool=None, block_reason=None):
    store = EvidenceStore(tmp_path / "evidence")
    kwargs = {}
    if coingecko is not None:
        kwargs["coingecko"] = coingecko
    if block_reason is not None:
        kwargs["coingecko_block_reason"] = block_reason
    outcome = check_mint(
        mint, rpc=rpc if rpc is not None else _discovery_rpc()[0],
        store=store, pool=pool, **kwargs,
    )
    return outcome


# -- (a) RPC primitives -------------------------------------------------------

def test_base58_decode_vectors():
    assert base58_decode("") == b""
    assert base58_decode("1") == b"\x00"
    assert base58_decode("112") == b"\x00\x00\x01"
    assert base58_decode(base58_encode(b"hello world")) == b"hello world"
    with pytest.raises(ValueError):
        base58_decode("0")  # '0' is not in the base58 alphabet


def test_parse_spl_token_account():
    parsed = parse_spl_token_account(
        _token_account(mint=JOB_MINT, amount=42)
    )
    assert parsed["mint"] == JOB_MINT
    assert parsed["amount"] == 42
    with pytest.raises(ValueError):
        parse_spl_token_account(bytes(164))


def test_parse_raydium_amm_v4_pool_offsets():
    """The layout offsets are the verified SDK layout (752 bytes)."""
    raw = _raydium_account(
        mint=JOB_MINT, quote_mint=WSOL, pool_open_time=1793145600,
        base_vault=base58_encode(_pubkey_bytes(121)),
        quote_vault=base58_encode(_pubkey_bytes(131)),
    )
    parsed = parse_raydium_amm_v4_pool(raw, "POOLADDR")
    assert parsed is not None
    assert parsed["dex"] == "raydium"
    assert parsed["base_mint"] == JOB_MINT
    assert parsed["quote_mint"] == WSOL
    assert parsed["base_vault"] == base58_encode(_pubkey_bytes(121))
    assert parsed["quote_vault"] == base58_encode(_pubkey_bytes(131))
    assert parsed["pool_open_time"] == 1793145600
    assert parsed["pool_created_at"] == "2026-10-28T00:00:00Z"
    assert parse_raydium_amm_v4_pool(bytes(751), "POOLADDR") is None


def test_parse_pumpswap_pool_offsets():
    """PumpSwap Pool layout: base_mint @43, vaults @139/@171."""
    raw = _pumpswap_account(
        mint=JOB_MINT, quote_mint=WSOL,
        base_vault=base58_encode(_pubkey_bytes(141)),
        quote_vault=base58_encode(_pubkey_bytes(151)),
    )
    parsed = parse_pumpswap_pool(raw, "POOLADDR")
    assert parsed is not None
    assert parsed["dex"] == "pumpswap"
    assert parsed["base_mint"] == JOB_MINT
    assert parsed["quote_mint"] == WSOL
    assert parsed["base_vault"] == base58_encode(_pubkey_bytes(141))
    assert parsed["quote_vault"] == base58_encode(_pubkey_bytes(151))
    assert parsed["pool_created_at"] is None  # no creation time on-chain
    assert parse_pumpswap_pool(bytes(243), "POOLADDR") is None


# -- (b) on-chain pool discovery ----------------------------------------------

def test_discover_pools_for_mint_finds_both_programs():
    rpc, addrs = _discovery_rpc()
    discovery = discover_pools_for_mint(rpc, JOB_MINT)
    assert [p.dex for p in discovery.pools] == ["raydium", "pumpswap"]
    assert [p.address for p in discovery.pools] == [
        addrs["raydium_pool"], addrs["pumpswap_pool"]]
    raydium = discovery.pools[0]
    assert raydium.base_mint == JOB_MINT
    assert raydium.quote_mint == WSOL
    assert raydium.pool_created_at == "2026-10-28T00:00:00Z"
    assert discovery.pools[1].pool_created_at is None
    assert discovery.errors == {}
    # The memcmp filter carries the mint at the verified offsets.
    by_program = dict(rpc.program_filters)
    raydium_filters = by_program[RAYDIUM_AMM_V4_PROGRAM_ID]
    assert raydium_filters == [
        {"memcmp": {"offset": 400, "bytes": JOB_MINT}}]
    pumpswap_filters = by_program[PUMPSWAP_PROGRAM_ID]
    assert pumpswap_filters == [
        {"memcmp": {"offset": 43, "bytes": JOB_MINT}}]


def test_discover_pools_drops_wrong_base_mint_and_records_program_error():
    rpc, addrs = _discovery_rpc(
        program_errors={PUMPSWAP_PROGRAM_ID: RuntimeError("RPC 429")})
    # A Raydium account whose parsed base mint is NOT the queried mint.
    other_mint = base58_encode(_pubkey_bytes(200))
    rpc._raydium.append((base58_encode(_pubkey_bytes(201)),
                         _raydium_account(
                             mint=other_mint, quote_mint=WSOL,
                             pool_open_time=1793145600,
                             base_vault=base58_encode(_pubkey_bytes(121)),
                             quote_vault=base58_encode(_pubkey_bytes(131)))))
    discovery = discover_pools_for_mint(rpc, JOB_MINT)
    assert [p.address for p in discovery.pools] == [addrs["raydium_pool"]]
    assert discovery.errors["pumpswap"].startswith(
        "Solana pool discovery for pumpswap failed")
    assert "raydium" in discovery.attempted_programs


def test_collect_pool_vault_balances_verifies_vault_mints():
    rpc, addrs = _discovery_rpc()
    discovery = discover_pools_for_mint(rpc, JOB_MINT)
    collect_pool_vault_balances(rpc, discovery.pools)
    raydium, pumpswap = discovery.pools
    assert raydium.base_vault_amount_raw == 500_000_000_000
    assert raydium.quote_vault_amount_raw == 123_456_789
    assert raydium.vault_balances_verified is True
    assert raydium.vault_balance_error is None
    assert pumpswap.base_vault_amount_raw == 250_000_000_000
    assert pumpswap.quote_vault_amount_raw == 98_765_432
    # A vault holding the wrong mint is a recorded failure, never a balance.
    rpc._vaults[addrs["raydium_base_vault"]] = _token_account(
        mint=WSOL, amount=999)
    discovery = discover_pools_for_mint(rpc, JOB_MINT)
    collect_pool_vault_balances(rpc, discovery.pools)
    assert discovery.pools[0].base_vault_amount_raw is None
    assert discovery.pools[0].vault_balances_verified is False
    assert "different mint" in discovery.pools[0].vault_balance_error


# -- (c) failure-kind taxonomy --------------------------------------------------

def test_failure_kind_taxonomy():
    assert failure_kind(RateLimitError("429")) == "rate_limited"
    assert failure_kind(ServerError("500")) == "server_error"
    assert failure_kind(TransportError("timeout")) == "transport_error"
    assert failure_kind(AuthError("401")) == "auth_error"


# -- (d) full degraded-mode investigation --------------------------------------

def test_check_mint_rate_limited_runs_degraded(tmp_path):
    """CoinGecko 429: Solana work proceeds; nothing is presented as live."""
    cg = _FailingCoinGecko(RateLimitError("CoinGecko HTTP 429"))
    rpc, addrs = _discovery_rpc()
    outcome = _degraded_outcome(tmp_path, coingecko=cg, rpc=rpc)
    assert outcome.status == "completed"
    assert outcome.report is not None
    data = outcome.report.data
    assert data["degraded_mode"] is True
    assert data["coingecko_coverage"]["status"] == "unavailable"
    assert data["coingecko_coverage"]["kind"] == "rate_limited"
    assert "429" in data["coingecko_coverage"]["reason"]
    assert "Re-run" in data["coingecko_coverage"]["recovery"]
    assert data["verdict"] == "INSUFFICIENT EVIDENCE"
    assert "Degraded investigation" in data["verdict_reason"]
    # Identity + pools from Solana, labelled as such.
    assert data["identity"]["pools_source"] == "solana"
    assert data["identity"]["pools_error_kind"] == "rate_limited"
    assert data["identity"]["confidence"] == "LOW"
    # LOW, not MEDIUM: the PumpSwap pool carries no creation
    # timestamp on-chain (frozen lineage rule), so the record
    # cannot be MEDIUM — and the verdict is insufficient either way.
    assert [p["address"] for p in data["identity"]["pools"]] == [
        addrs["raydium_pool"], addrs["pumpswap_pool"]]
    assert data["identity"]["name"] is None  # never invented
    assert data["solana_mint"]["supply"] == 1_000_000_000
    assert data["solana_mint"]["decimals"] == 6
    # Current vault balances, raw units, no USD value anywhere.
    assert len(data["solana_pools"]) == 2
    assert data["solana_pools"][0]["base_vault_amount_raw"] == 500_000_000_000
    assert data["solana_pools"][0]["quote_vault_amount_raw"] == 123_456_789
    assert data["market"] == []
    assert data["liquidity_observations"] == []
    # Markdown and structured findings agree, including the new ones.
    labels = _finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]
    assert labels == ["VERIFIED", "UNKNOWN", "UNKNOWN", "OBSERVED",
                      "OBSERVED", "OBSERVED", "OBSERVED"]
    subjects = [f["subject"] for f in data["findings"]]
    assert subjects[2] == "CoinGecko market coverage"
    assert subjects[3] == "on-chain mint (Solana RPC)"
    assert subjects[4] == "pool set (Solana RPC)"
    assert subjects[5].startswith("current vault balances for")
    # Attribution: no CoinGecko data is presented as live.
    assert data["attribution"]["market_data"] == (
        "CoinGecko data unavailable in this check"
    )
    assert data["attribution"]["on_chain_evidence"] == (
        "Independent Solana RPC observations"
    )
    assert "Powered by CoinGecko" not in outcome.report.markdown
    assert "Market data: CoinGecko data was unavailable" in (
        outcome.report.markdown)
    assert "Re-run this investigation when CoinGecko is available" in (
        outcome.report.markdown)
    # The report never claims a risk conclusion or a measurement.
    assert "no risk conclusion is drawn" in data["verdict_reason"]
    assert "USD value" not in json.dumps(data["solana_pools"])
    # CoinGecko was called (and failed) — the degraded path made no
    # further CoinGecko calls after the failure.
    assert cg.calls == ["get_token", "get_token_pools"]
    # The discovery artifact is stored and referenced.
    assert any(
        e.get("label", "").startswith("solana-pools-")
        for e in outcome.evidence_entries)
    assert outcome.evidence_entries


def test_check_mint_budget_blocked_runs_degraded_with_zero_coingecko_calls(
        tmp_path):
    """coingecko=None (breaker refusal): no client exists to call."""
    rpc, addrs = _discovery_rpc()
    outcome = _degraded_outcome(
        tmp_path, rpc=rpc,
        block_reason=(
            "CoinGecko usage unknown: no fresh cached value exists "
            "and no live read was performed. New spend is refused "
            "until usage is known."
        ),
    )
    assert outcome.status == "completed"
    data = outcome.report.data
    assert data["degraded_mode"] is True
    assert data["coingecko_coverage"]["status"] == "blocked"
    assert data["coingecko_coverage"]["kind"] == "budget_blocked"
    assert data["identity"]["pools_error_kind"] == "budget_blocked"
    assert data["identity"]["pools_source"] == "solana"
    assert [p["address"] for p in data["identity"]["pools"]] == [
        addrs["raydium_pool"], addrs["pumpswap_pool"]]
    labels = _finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]
    assert "CoinGecko usage unknown" in outcome.report.markdown


def test_check_mint_server_error_and_timeout_run_degraded(tmp_path):
    """5xx and transport/timeout failures take the same degraded path."""
    for error, kind in [
        (ServerError("CoinGecko HTTP 503"), "server_error"),
        (TransportError("RPC timeout"), "transport_error"),
        (AuthError("CoinGecko HTTP 401"), "auth_error"),
    ]:
        outcome = _degraded_outcome(
            tmp_path, coingecko=_FailingCoinGecko(error),
            rpc=_discovery_rpc()[0])
        assert outcome.status == "completed"
        assert outcome.report.data["coingecko_coverage"]["kind"] == kind
        assert outcome.report.data["verdict"] == "INSUFFICIENT EVIDENCE"


def test_check_mint_partial_coingecko_keeps_live_token_metadata(tmp_path):
    """Token lookup succeeded but pools failed: the live name/symbol
    are kept (labelled CoinGecko) and pools come from Solana."""
    rpc, addrs = _discovery_rpc()
    outcome = _degraded_outcome(
        tmp_path,
        coingecko=_PartialCoinGecko(ServerError("CoinGecko HTTP 500")),
        rpc=rpc)
    assert outcome.status == "completed"
    data = outcome.report.data
    assert data["identity"]["name"] == "JOB"
    assert data["identity"]["symbol"] == "JOB"
    assert data["identity"]["pools_source"] == "solana"
    # The name/symbol ARE CoinGecko data, so attribution stands.
    assert data["attribution"]["market_data"] == (
        "Powered by CoinGecko (https://www.coingecko.com)")
    assert "Market data: Powered by CoinGecko" in outcome.report.markdown
    assert data["coingecko_coverage"]["kind"] == "server_error"


def test_check_mint_degraded_without_pool_discovery_keeps_ws4_path(tmp_path):
    """RPC without get_program_accounts: the WS4 mint-facts path is
    preserved exactly (could_not_run, mint facts, no invented pools)."""
    class _MintOnlyRpc:
        def get_mint_info(self, address):
            return _mint_info()

    outcome = _degraded_outcome(
        tmp_path, coingecko=_FailingCoinGecko(
            ServerError("CoinGecko HTTP 500")),
        rpc=_MintOnlyRpc())
    assert outcome.status == "could_not_run"
    assert outcome.exit_code == 2
    data = outcome.report.data
    assert data["degraded_mode"] is False
    assert data["solana_mint"]["supply"] == 1_000_000_000
    assert data["identity"]["pools"] == []
    labels = _finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]
    assert labels == ["UNKNOWN", "OBSERVED"]


def test_check_mint_degraded_mint_lookup_fails_is_could_not_run(tmp_path):
    """Mint lookup AND pool discovery fail: nothing is established,
    recorded as unknown — never as a negative finding."""
    class _FailingRpc:
        def get_mint_info(self, address):
            raise RuntimeError("RPC down")

        def get_program_accounts(self, program_id, filters=None):
            raise RuntimeError("RPC down")

        def get_account_info(self, address):
            raise RuntimeError("RPC down")

    outcome = _degraded_outcome(
        tmp_path, coingecko=_FailingCoinGecko(
            TransportError("timeout")),
        rpc=_FailingRpc())
    assert outcome.status == "could_not_run"
    data = outcome.report.data
    assert data["degraded_mode"] is True
    assert data["solana_mint"] == {"error": "Solana mint lookup failed"}
    assert data["identity"]["confidence"] == "UNRESOLVED"
    assert data["identity"]["pools"] == []
    labels = _finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]
    assert labels == ["UNKNOWN", "UNKNOWN", "UNKNOWN"]
    assert data["findings"][2]["subject"] == "on-chain mint (Solana RPC)"


def test_check_mint_degraded_zero_pools_is_completed_with_unknowns(tmp_path):
    """Mint verified but no pools on-chain: completed, with the
    absence stated as a search result — never as proof no pools exist."""
    rpc = _FakeRpc(mint_info=_mint_info())
    outcome = _degraded_outcome(
        tmp_path, coingecko=_FailingCoinGecko(
            ServerError("CoinGecko HTTP 500")),
        rpc=rpc)
    assert outcome.status == "completed"
    data = outcome.report.data
    assert data["identity"]["pools"] == []
    assert data["identity"]["confidence"] == "LOW"
    assert "No pools were found on-chain" in outcome.report.markdown
    assert "not proof no other pools exist" in outcome.report.markdown
    labels = _finding_labels(outcome.report)
    assert labels == [f["label"] for f in data["findings"]]


def test_check_mint_degraded_unknown_requested_pool_raises(tmp_path):
    """A requested pool that Solana did not discover is a caller-input
    error, raised before anything is stored."""
    store = EvidenceStore(tmp_path / "evidence")
    rpc, _ = _discovery_rpc()
    with pytest.raises(ValueError, match="not a discovered base-side pool"):
        check_mint(
            JOB_MINT, coingecko=_FailingCoinGecko(
                ServerError("CoinGecko HTTP 500")),
            rpc=rpc, store=store, pool=JOB_POOL)
    evidence_dir = tmp_path / "evidence"
    assert not list(evidence_dir.glob("check-*.md"))
    assert not list(evidence_dir.glob("solana-pools-*.json"))


def test_build_degraded_resolution_confidence_rules():
    """Mint verified + dated pools only → MEDIUM; any undated pool
    → LOW (frozen lineage rule); mint not verified → UNRESOLVED."""
    rpc, addrs = _discovery_rpc()
    raydium_only = discover_pools_for_mint(
        _FakeRpc(mint_info=_mint_info(), raydium=rpc._raydium), JOB_MINT)
    resolved = build_degraded_resolution(
        mint=JOB_MINT, solana_mint=_mint_info(), discovery=raydium_only)
    assert resolved.record.confidence is Confidence.MEDIUM
    assert resolved.pools_source == "solana"
    both = discover_pools_for_mint(rpc, JOB_MINT)
    resolved = build_degraded_resolution(
        mint=JOB_MINT, solana_mint=_mint_info(), discovery=both)
    # The PumpSwap pool has no creation timestamp on-chain.
    assert resolved.record.confidence is Confidence.LOW
    # A failed mint lookup does not unresolve pools that were
    # discovered on-chain naming this mint as base; it stays LOW
    # (the mint facts are the unattested part, recorded UNKNOWN).
    resolved = build_degraded_resolution(
        mint=JOB_MINT, solana_mint={"error": "x"}, discovery=both)
    assert resolved.record.confidence is Confidence.LOW
    # No pools AND no verified mint: genuinely unresolved.
    resolved = build_degraded_resolution(
        mint=JOB_MINT, solana_mint={"error": "x"}, discovery=None)
    assert resolved.record.confidence is Confidence.UNRESOLVED


# -- (e) report rendering ------------------------------------------------------

def test_report_degraded_marks_coverage_and_recovery():
    """Direct build_report check: degraded rendering, JSON keys, and
    the Markdown/structured findings agreement."""
    from test_backend_integration import _report_resolution

    resolution = _report_resolution(pools=[])
    resolution.record.confidence = Confidence.MEDIUM
    resolution.name = None
    resolution.symbol = None
    resolution.pools_error = "Pool discovery failed"
    resolution.pools_error_kind = "rate_limited"
    resolution.pools_source = "solana"
    coverage = {
        "status": "unavailable", "kind": "rate_limited",
        "reason": "CoinGecko rate-limited the request (HTTP 429).",
        "observed_at": "2026-12-05T20:00:00Z",
        "recovery": "Re-run this investigation when CoinGecko is available.",
    }
    report = build_report(
        resolution=resolution, market_summaries=[], observations=[],
        evidence_entries=[], errors=["Pool discovery failed"],
        solana_mint=_mint_info(),
        degraded_mode=True, coingecko_coverage=coverage,
        solana_pool_facts=[{
            "address": "POOL", "dex": "raydium",
            "base_mint": JOB_MINT, "quote_mint": WSOL,
            "base_vault": "VAULT", "quote_vault": "QVAULT",
            "lp_mint": None, "pool_open_time": 1793145600,
            "pool_created_at": "2026-10-28T00:00:00Z",
            "base_vault_amount_raw": 100, "quote_vault_amount_raw": 200,
            "vault_balances_observed_at": "2026-12-05T20:00:00Z",
            "vault_balances_verified": True,
            "vault_balance_error": None,
        }],
    )
    assert report.data["degraded_mode"] is True
    assert report.data["coingecko_coverage"]["kind"] == "rate_limited"
    assert report.verdict == "INSUFFICIENT EVIDENCE"
    assert "Degraded investigation" in report.verdict_reason
    assert "CoinGecko coverage: unavailable" in report.markdown
    assert "current vault balances" in report.markdown
    assert "Re-run this investigation when CoinGecko is available" in (
        report.markdown)
    labels = _finding_labels(report)
    assert labels == [f["label"] for f in report.data["findings"]]
    assert "Powered by CoinGecko" not in report.markdown


# -- (f) engine blocked mode ---------------------------------------------------

def test_run_investigation_blocked_builds_no_coingecko_client(
        tmp_path, monkeypatch):
    """The blocked engine path never builds a CoinGecko client."""
    monkeypatch.setattr(
        engine_mod, "load_config",
        lambda: __import__("types").SimpleNamespace(
            solana_rpc_url="https://example.invalid"),
    )
    monkeypatch.setattr(
        engine_mod, "build_client",
        lambda **kw: (_ for _ in ()).throw(
            AssertionError("build_client must not be called when blocked")),
    )
    monkeypatch.setattr(
        engine_mod, "SolanaRpcClient", lambda url: object())
    monkeypatch.setattr(
        engine_mod, "EvidenceStore", lambda d: object())

    seen = {}

    def _fake_check_mint(mint, **kw):
        seen.update(kw)
        return __import__("types").SimpleNamespace(
            report=__import__("types").SimpleNamespace(
                verdict="INSUFFICIENT EVIDENCE",
                verdict_reason="Degraded investigation.",
                markdown="# report", data={"mint": mint},
            ),
            selected_pool=None, evidence_entries=[],
            status="completed", exit_code=0, report_entries=[],
        )

    monkeypatch.setattr(engine_mod, "check_mint", _fake_check_mint)
    result = engine_mod.run_investigation(
        JOB_MINT, None, _test_config(tmp_path),
        coingecko_blocked=True,
        coingecko_block_reason="CoinGecko usage unknown",
    )
    assert seen["coingecko"] is None
    assert seen["coingecko_block_reason"] == "CoinGecko usage unknown"
    assert result["status"] == "completed"
    assert result["coingecko_calls_this_run"] == 0
    assert result["degraded_mode"] is True
    assert result["coingecko_block_reason"] == "CoinGecko usage unknown"


# -- (g) starter: budget refusal runs the degraded investigation -------------

def _clear_cache() -> None:
    from backend.engine import _key_cache, _key_cache_lock
    with _key_cache_lock:
        _key_cache["value"] = None
        _key_cache["at"] = 0.0


@pytest.fixture(autouse=True)
def _empty_usage_cache():
    _clear_cache()
    yield
    _clear_cache()


def _degraded_fields(mint, pool, reason, *, tmp_path):
    """A degraded runner over the real pipeline with fake providers."""
    rpc, _ = _discovery_rpc()
    outcome = check_mint(
        mint, coingecko=None, rpc=rpc,
        store=EvidenceStore(tmp_path / "evidence"),
        pool=pool, coingecko_block_reason=reason,
    )
    report = outcome.report
    return {
        "status": outcome.status,
        "exit_code": outcome.exit_code,
        "pool": pool,
        "verdict": report.verdict,
        "verdict_reason": report.verdict_reason,
        "report_markdown": report.markdown,
        "report": report.data,
        "evidence_entries": list(outcome.evidence_entries),
        "report_entries": (
            list(outcome.report_entries)
            if outcome.report_entries is not None else []),
        "coingecko_calls_this_run": 0,
        "degraded_mode": True,
        "coingecko_block_reason": reason,
        "error": None,
    }


def _app_with_degraded(tmp_path, normal_calls, degraded_calls):
    def _recording_runner(mint, pool):
        normal_calls.append(mint)
        report = _fake_report(mint)
        return {
            "status": "completed", "pool": pool or JOB_POOL,
            "verdict": report["verdict"],
            "verdict_reason": report["verdict_reason"],
            "report_markdown": "# Tailproof check — fake",
            "report": report, "evidence_entries": [],
            "coingecko_calls_this_run": 17, "error": None,
        }

    def _degraded_runner(mint, pool, reason):
        degraded_calls.append((mint, reason))
        return _degraded_fields(mint, pool, reason, tmp_path=tmp_path)

    return create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=_recording_runner,
        degraded_runner=_degraded_runner,
    )


def test_starter_budget_refusal_runs_degraded(tmp_path):
    """Unknown usage + degraded runner: the record completes degraded,
    the normal runner is never called, zero CoinGecko calls spent."""
    normal_calls, degraded_calls = [], []
    client = TestClient(_app_with_degraded(
        tmp_path, normal_calls, degraded_calls))
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    assert record["degraded_mode"] is True
    assert "CoinGecko usage unknown" in record["coingecko_block_reason"]
    assert record["coingecko_calls_this_run"] == 0
    assert record["report"]["degraded_mode"] is True
    assert record["report"]["verdict"] == "INSUFFICIENT EVIDENCE"
    assert record["report"]["coingecko_coverage"]["kind"] == "budget_blocked"
    assert normal_calls == []
    assert len(degraded_calls) == 1
    assert "CoinGecko usage unknown" in degraded_calls[0][1]


def test_starter_without_degraded_runner_keeps_legacy_refusal(tmp_path):
    """No degraded runner configured: the legacy terminal-failed
    refusal is preserved (breaker behaviour, zero spend)."""
    def _recording_runner(mint, pool):
        raise AssertionError("normal runner must not be called on refusal")

    client = TestClient(create_app(
        config=_test_config(tmp_path),
        store=MemoryStore(),
        engine_runner=_recording_runner,
    ))
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "failed"
    assert "CoinGecko usage unknown" in record["error"]
    assert record["report"] is None


def test_production_default_wires_degraded_runner(tmp_path, monkeypatch):
    """create_app with no injected runner wires the real degraded
    runner: a budget refusal calls run_investigation blocked."""
    calls = []

    def _recording_run(mint, pool, config, **kw):
        calls.append(kw)
        report = _fake_report(mint)
        return {
            "status": "completed", "pool": pool or JOB_POOL,
            "verdict": report["verdict"],
            "verdict_reason": report["verdict_reason"],
            "report_markdown": "# Tailproof check — fake",
            "report": report, "evidence_entries": [],
            "report_entries": [],
            "coingecko_calls_this_run": 0,
            "degraded_mode": kw.get("coingecko_blocked", False),
            "coingecko_block_reason": kw.get("coingecko_block_reason"),
            "error": None,
        }

    monkeypatch.setattr(main_mod, "run_investigation", _recording_run)
    client = TestClient(create_app(
        config=_test_config(tmp_path), store=MemoryStore()))
    resp = client.post("/api/investigate", json={"mint": JOB_MINT})
    assert resp.status_code == 202
    record = _poll_completed(client, resp.json()["investigation_id"])
    assert record["status"] == "completed"
    assert len(calls) == 1
    assert calls[0].get("coingecko_blocked") is True
    assert "CoinGecko usage unknown" in (
        calls[0].get("coingecko_block_reason") or "")


# -- (h) agent runtime: a degraded investigation ends partial -----------------

def test_agent_task_with_degraded_report_is_partial_not_completed():
    """A degraded report (identity + pools, no market, no liquidity)
    leaves the agent task partial — never falsely completed."""
    from test_ws2_agent_runtime import _run_objective, _setup

    degraded_report = {
        "mint": JOB_MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": (
            "Degraded investigation: CoinGecko coverage is unavailable "
            "(rate_limited), so no market data or liquidity measurement "
            "is available."),
        "attribution": "CoinGecko data unavailable in this check",
        "identity": {
            "name": None, "symbol": None, "decimals": 6,
            "confidence": "MEDIUM",
            "pools": [{"address": "POOLADDR", "program": "raydium",
                       "name": None, "dex": "raydium"}],
            "pools_source": "solana",
        },
        "market": [],
        "liquidity_observations": [],
        "degraded_mode": True,
        "coingecko_coverage": {
            "status": "unavailable", "kind": "rate_limited",
            "reason": "CoinGecko rate-limited the request (HTTP 429).",
        },
        "solana_pools": [],
    }
    service, store, starter, runtime = _setup(report=degraded_report)
    task, outcome = _run_objective(
        service, runtime, f"Investigate {JOB_MINT}")
    assert outcome.outcome == "partial"
    assert outcome.result["gaps"], "gaps must be explicit"
    assert outcome.result["investigation_status"] == "completed"
