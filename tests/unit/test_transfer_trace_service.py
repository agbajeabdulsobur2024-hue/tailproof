"""Tests for the transfer-trace wiring in the service layer —
SYNTHETIC fixtures + stub clients only. Covered: the trace is
collected on the normal path (after the creator collection) and
on the degraded path (Helius RPC only, like the census); a fresh
prior trace record is reused with zero RPC calls; no
getSignaturesForAddress method means no trace ran; no identified
creator means the trace is not attempted with its reason; the
trace record reaches the report and the §10 fact. They are NOT
historical validation.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tailproof.experiments.evidence import EvidenceStore
from tailproof.identity.creator import PUMPFUN_PROGRAM_ID
from tailproof.providers.coingecko.client import (
    TokenPool,
    TokenPoolsResult,
)
from tailproof.providers.solana_rpc.client import (
    base58_decode,
    base58_encode,
)
from tailproof.service import _collect_transfer_trace, check_mint

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
CREATOR_ATA = "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2"
BUYER2 = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz"
BUYER2_ATA = "2Ndgr9sNMQkWCLqhxaXGz534PzKNxMHfAXgL9dNeJsgx"
OTHER_WALLET = "OtherWallet1111111111111111111111111111111"
ATA_OTHER = "OtherAcct111111111111111111111111111111111"
TOKEN_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
CREATION_SIG = "earliestSig111111111111111111111111111111111"
FIRST_PURCHASE_RAW = 10_099_058_765_812
# Census pages (owner-scan test): page 1 has 1000 accounts, page
# 2 (short) has 3. Non-zero sum 2,000,997; holders 5.
SUPPLY = 2_000_997
BASE_TIME = 1793128408


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _borsh_str(value: str) -> bytes:
    raw = value.encode("utf-8")
    return len(raw).to_bytes(4, "little") + raw


def _create_data(*, creator=CREATOR):
    raw = (
        bytes.fromhex("d6904cec5f8b31b4")
        + _borsh_str("DogWifJob")
        + _borsh_str("JOB")
        + _borsh_str("https://example.invalid/ipfs/QmTest")
        + base58_decode(creator)
    )
    return base58_encode(raw)


def _creation_tx():
    return {
        "slot": 462184814,
        "blockTime": BASE_TIME,
        "transaction": {"message": {
            "accountKeys": [
                {"pubkey": CREATOR, "signer": True, "writable": True},
                {"pubkey": JOB_MINT, "signer": True, "writable": True},
                {"pubkey": BUYER2, "signer": True, "writable": True},
                {"pubkey": CREATOR_ATA, "signer": False,
                 "writable": True},
            ],
            "instructions": [{
                "programId": PUMPFUN_PROGRAM_ID,
                "data": _create_data(),
            }],
        }},
        "meta": {"postTokenBalances": [{
            "accountIndex": 3,
            "mint": JOB_MINT,
            "owner": CREATOR,
            "uiTokenAmount": {
                "amount": str(FIRST_PURCHASE_RAW),
                "uiAmountString": "10099058.765812",
                "decimals": 6,
            },
        }], "err": None},
    }


def _keys():
    return [
        CREATOR, JOB_MINT, BUYER2, CREATOR_ATA, BUYER2_ATA, ATA_OTHER,
        TOKEN_2022,
    ]


def _balance(index, owner, amount):
    return {
        "accountIndex": index,
        "mint": JOB_MINT,
        "owner": owner,
        "uiTokenAmount": {"amount": str(amount), "decimals": 6},
    }


def _transfer_tx(signature, source, destination, amount=1_000_000,
                 *, block_time=BASE_TIME + 1000):
    source_index = _keys().index(source)
    dest_index = _keys().index(destination)
    source_owner = CREATOR if source == CREATOR_ATA else (
        BUYER2 if source == BUYER2_ATA else OTHER_WALLET)
    dest_owner = CREATOR if destination == CREATOR_ATA else (
        BUYER2 if destination == BUYER2_ATA else OTHER_WALLET)
    return {
        "slot": 462184900,
        "blockTime": block_time,
        "transaction": {
            "signatures": [signature],
            "message": {
                "accountKeys": _keys(),
                "instructions": [{
                    "programId": TOKEN_2022,
                    "parsed": {
                        "type": "transferChecked",
                        "info": {
                            "source": source,
                            "destination": destination,
                            "authority": CREATOR,
                            "mint": JOB_MINT,
                            "tokenAmount": {
                                "amount": str(amount), "decimals": 6,
                            },
                        },
                    },
                }],
            },
        },
        "meta": {
            "err": None,
            "preTokenBalances": [
                _balance(source_index, source_owner, amount),
                _balance(dest_index, dest_owner, 0),
            ],
            "postTokenBalances": [
                _balance(source_index, source_owner, 0),
                _balance(dest_index, dest_owner, amount),
            ],
            "innerInstructions": [],
        },
    }


def _plain_tx(signature, *, block_time=BASE_TIME + 500):
    return {
        "slot": 462184850,
        "blockTime": block_time,
        "transaction": {
            "signatures": [signature],
            "message": {"accountKeys": _keys(), "instructions": []},
        },
        "meta": {
            "err": None,
            "preTokenBalances": [],
            "postTokenBalances": [],
            "innerInstructions": [],
        },
    }


def _sig(signature, block_time):
    return {
        "signature": signature,
        "slot": 462184900,
        "blockTime": block_time,
        "err": None,
    }


def _creator_record():
    return {
        "status": "complete",
        "mint": JOB_MINT,
        "creator": CREATOR,
        "creation_signature": CREATION_SIG,
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
        "first_purchase_token_account": CREATOR_ATA,
    }


def _account(address, owner, amount):
    return {
        "address": address, "mint": JOB_MINT, "owner": owner,
        "amount": amount, "delegated_amount": 0, "frozen": False,
    }


def _census_pages():
    owner_a = "OwnerA11111111111111111111111111111111111"
    owner_b = "OwnerB11111111111111111111111111111111111"
    owner_c = "OwnerC11111111111111111111111111111111111"
    owner_d = "OwnerD11111111111111111111111111111111111"
    owner_filler = "OwnerFiller11111111111111111111111111111"
    page1 = [
        _account("acct-a1", owner_a, 300_000),
        _account("acct-a2", owner_a, 200_000),
        _account("acct-b1", owner_b, 300_000),
    ]
    page1 += [
        _account(f"acct-f{i:03d}", owner_filler, 1)
        for i in range(997)
    ]
    page2 = [
        _account("acct-c1", owner_c, 200_000),
        _account("acct-d1", owner_d, 0),
        _account("acct-hauv", JOB_POOL, 1_000_000),
    ]
    assert len(page1) == 1000
    return {1: page1, 2: page2}


class FakeDas:
    def __init__(self):
        self.calls: list[tuple] = []

    def get_token_accounts(self, mint, *, page, limit):
        self.calls.append((mint, page, limit))
        return {
            "last_indexed_slot": 478914654,
            "total": limit,
            "limit": limit,
            "token_accounts": list(_census_pages().get(page, [])),
        }


class StubRpc:
    """Minimal RPC stub: mint facts, largest accounts, creator
    walk (one mint signature: the creation transaction), owner
    scan (no pools), and the transfer trace."""

    def __init__(self, *, with_trace_methods=True):
        self._with_trace_methods = with_trace_methods
        self.sig_calls: list[tuple] = []
        self.tx_calls: list[str] = []
        self.sig_lists = {
            JOB_MINT: [_sig(CREATION_SIG, BASE_TIME)],
            CREATOR: [
                _sig("c1", BASE_TIME + 5000),
                _sig("c2", BASE_TIME + 4000),
            ],
            BUYER2: [_sig("b1", BASE_TIME + 4500)],
        }
        self.txs = {
            CREATION_SIG: _creation_tx(),
            "c1": _transfer_tx("c1", CREATOR_ATA, ATA_OTHER,
                               block_time=BASE_TIME + 5000),
            "c2": _plain_tx("c2", block_time=BASE_TIME + 4000),
            "b1": _transfer_tx("b1", BUYER2_ATA, ATA_OTHER,
                               amount=9_000_000,
                               block_time=BASE_TIME + 4500),
        }

    def get_mint_info(self, mint):
        return {
            "supply": SUPPLY,
            "decimals": 6,
            "is_initialized": True,
            "mint_authority": None,
            "freeze_authority": None,
            "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        }

    def get_token_largest_accounts(self, mint):
        return {
            "slot": 478914654,
            "accounts": [
                {"address": "acct-hauv", "amount": 1_000_000,
                 "decimals": 6, "ui_amount": 1.0},
            ],
        }

    def get_multiple_accounts(self, addresses):
        return [None for _ in addresses]

    def get_signatures_for_address(self, address, *, limit=1000,
                                   before=None, until=None):
        if not self._with_trace_methods:
            raise AttributeError("no getSignaturesForAddress")
        self.sig_calls.append((address, before, until))
        entries = list(self.sig_lists.get(address, []))
        if until is not None:
            idx = next(
                (i for i, e in enumerate(entries)
                 if e["signature"] == until),
                None,
            )
            if idx is not None:
                entries = entries[:idx]
        if before is not None:
            idx = next(
                (i for i, e in enumerate(entries)
                 if e["signature"] == before),
                None,
            )
            if idx is not None:
                entries = entries[idx + 1:]
        return [dict(e) for e in entries[:limit]]

    def get_transaction(self, signature):
        self.tx_calls.append(signature)
        if signature not in self.txs:
            raise RuntimeError(f"unknown signature {signature}")
        return self.txs[signature]

    def get_token_accounts_by_owner(self, owner, mint):
        accounts = {
            CREATOR: [CREATOR_ATA],
            BUYER2: [BUYER2_ATA],
        }.get(owner, [])
        return {
            "accounts": [{"address": a} for a in accounts],
        }


class NoTraceRpc(StubRpc):
    """RPC stub without the trace methods: no trace can run."""

    get_signatures_for_address = None
    get_transaction = None


class StubCoinGecko:
    """Minimal CoinGecko stub: one identified-only pool, so the
    normal path stops at 'no measurable pool' without Route C."""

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


# -- _collect_transfer_trace --------------------------------------------

def test_collect_returns_none_without_sig_methods(tmp_path):
    record = _collect_transfer_trace(
        NoTraceRpc(), JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
    )
    assert record is None


def test_collect_returns_not_attempted_without_creator(tmp_path):
    rpc = StubRpc()
    record = _collect_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path, creator_record=None,
    )
    assert record is not None
    assert record["status"] == "not_attempted"
    assert "creator" in (record.get("error") or "").lower()
    assert rpc.sig_calls == []


def test_collect_traces_from_creator_record(tmp_path):
    rpc = StubRpc()
    record = _collect_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
    )
    assert record is not None
    assert record["status"] == "complete"
    assert record["transfer_count"] == 2
    assert [t["wallet"] for t in record["targets"]] == [
        CREATOR, BUYER2,
    ]


def test_collect_reuses_fresh_prior_record(tmp_path):
    rpc = StubRpc()
    record = _collect_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        creator_record=_creator_record(),
    )
    assert record["status"] == "complete"
    sig_calls_before = len(rpc.sig_calls)
    tx_calls_before = len(rpc.tx_calls)
    reused = _collect_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path,
        prior_trace_record=record,
        creator_record=_creator_record(),
    )
    assert reused["status"] == "complete"
    assert reused["retrieved_from"] == "prior_investigation_record"
    assert len(rpc.sig_calls) == sig_calls_before
    assert len(rpc.tx_calls) == tx_calls_before


# -- check_mint: normal path --------------------------------------------

def test_normal_path_collects_the_trace(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
    )
    assert outcome.status == "completed"
    trace = outcome.report.data["transfer_trace"]
    assert trace is not None
    assert trace["status"] == "complete"
    assert trace["transfer_count"] == 2
    assert trace["wallets_traced"] == 2
    fact = next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "transfer_trace"
    )
    assert fact["classification"] == "OBSERVED"
    assert "2 direct transfer(s) observed" in fact["value"]
    assert (
        "do not establish a relationship, common control, or "
        "coordination"
    ) in fact["does_not_establish"]
    assert "Transfer trace" in outcome.report.markdown


def test_normal_path_without_sig_methods_has_no_trace(tmp_path):
    cg = StubCoinGecko()
    rpc = NoTraceRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
    )
    assert outcome.status == "completed"
    assert outcome.report.data["transfer_trace"] is None
    fact = next(
        f for f in outcome.report.data["risk_facts"]
        if f["id"] == "transfer_trace"
    )
    assert fact["classification"] == "UNKNOWN"
    assert "no transfer-trace lookup ran" in fact["value"]


def test_normal_path_reuses_fresh_prior_trace_record(tmp_path):
    cg = StubCoinGecko()
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    prior = _collect_transfer_trace(
        rpc, JOB_MINT, checkpoint_dir=tmp_path / "checkpoints",
        creator_record=_creator_record(),
    )
    assert prior["status"] == "complete"
    wallet_sig_calls_before = [
        call for call in rpc.sig_calls
        if call[0] in (CREATOR, BUYER2)
    ]
    wallet_tx_calls_before = [
        sig for sig in rpc.tx_calls if sig in ("c1", "c2", "b1")
    ]
    outcome = check_mint(
        JOB_MINT, coingecko=cg, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
        prior_trace_record=prior,
    )
    assert outcome.status == "completed"
    trace = outcome.report.data["transfer_trace"]
    assert trace["retrieved_from"] == "prior_investigation_record"
    # The trace wallets were never re-walked and their
    # transactions never re-fetched. (The creator walk itself
    # re-runs here — no prior creator record was passed — so the
    # mint's own signature page and the creation transaction are
    # read again; that is the creator lane's behaviour, not the
    # trace's.)
    assert [
        call for call in rpc.sig_calls
        if call[0] in (CREATOR, BUYER2)
    ] == wallet_sig_calls_before
    assert [
        sig for sig in rpc.tx_calls if sig in ("c1", "c2", "b1")
    ] == wallet_tx_calls_before


# -- check_mint: degraded path ------------------------------------------

def test_degraded_path_collects_the_trace(tmp_path):
    rpc = StubRpc()
    das = FakeDas()
    store = EvidenceStore(tmp_path / "evidence")
    outcome = check_mint(
        JOB_MINT, coingecko=None, rpc=rpc, store=store, das=das,
        creator_checkpoint_dir=tmp_path / "checkpoints",
        coingecko_block_reason="budget block",
    )
    # No get_program_accounts on the stub: the legacy
    # could_not_run path — but the trace still ran (RPC only).
    assert outcome.status == "could_not_run"
    trace = outcome.report.data["transfer_trace"]
    assert trace is not None
    assert trace["status"] == "complete"
    assert trace["transfer_count"] == 2
