"""API + unit tests for R1 serve-time re-derivation (V4 remedy (a)).

GET /api/investigations/{id} re-derives a pre-R1 stored conclusion
(a D4 ``lean``, no ``direction``) with R1 at serve time, copy-on-write:
the stored record is never rewritten, the verdict is untouched, and no
new investigation runs. R1-shaped stored conclusions serve as-is, and
records with no conclusion derive as before.

The CASH tests use the REAL stored record from
evidence/r1-validation/01-CASH-dc5def94cebb49a496de2f35ca868f8d.json.
The lock-determined tests use SYNTHETIC fixtures built on that real
CASH report skeleton: the real 854a831a / 43524a7c record dicts were
not retrievable in this checkout (live-only, no live access here), so
the fixtures replicate their described shape exactly — a post-R4
report whose §10 lock is OBSERVED (a ``liquidity_lock`` record with
determined pools) beside a stored pre-R1 conclusion listing
lock-unknown — in both variants: (A) the stored ``risk_facts`` agree
(OBSERVED) and (B) the stored ``risk_facts`` still say UNKNOWN. These
prove the serve-time code, not the live records; the verification
lane swaps the real dicts in. Synthetic pool addresses below are
fixtures, not real pools.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app
from backend.store import MemoryStore
from tailproof.report import (
    conclusion_from_report_data,
    is_pre_r1_conclusion,
    rederive_conclusion_for_serve,
    report_lock_is_determined,
    serve_time_report_view,
)

_REPO = Path(__file__).resolve().parents[2]
CASH_PATH = (
    _REPO
    / "evidence"
    / "r1-validation"
    / "01-CASH-dc5def94cebb49a496de2f35ca868f8d.json"
)
CASH_ID = "dc5def94cebb49a496de2f35ca868f8d"

# The D4 lock-unknown phrase, verbatim from _lean_no_direction_reasoning
# (src/tailproof/report.py): appended to a stored conclusion's
# lean.unresolved whenever the D4 direction was away_from_identified_risk,
# regardless of the lock fact — the stale phrase the defect records carry.
D4_LOCK_UNKNOWN = (
    "liquidity lock status — no liquidity-lock check runs "
    "in this check, so whether the pool's LP tokens are "
    "locked or burned is unknown"
)

# Synthetic lock-check pools (fixture addresses, not real pools).
LOCKED_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
UNLOCKED_POOL = "52xusPktoLA1HpgDYqoGfX2cA74f7MMbgZTL72i8GG37"


def _test_config(tmp_path) -> BackendConfig:
    return BackendConfig(
        frontend_origin="http://localhost:3000",
        port=8000,
        database_url=None,
        solana_rpc_url="https://api.mainnet-beta.solana.com",
        accounting_path=None,
        evidence_dir=tmp_path / "evidence",
        coingecko_key_configured=False,
        llm_provider_configured=False,
        health_live_usage=False,
    )


def _load_cash_record() -> dict:
    return json.loads(CASH_PATH.read_text())


def _client_with_record(tmp_path, record) -> tuple[TestClient, MemoryStore]:
    store = MemoryStore()
    store.save_investigation(record)
    app = create_app(config=_test_config(tmp_path), store=store)
    return TestClient(app), store


def _conclusion_text(conclusion: dict) -> str:
    """All served-conclusion prose, lowercased, for phrase absence."""
    parts = [
        conclusion.get("summary") or "",
        conclusion.get("stance") or "",
        (conclusion.get("confidence") or {}).get("basis") or "",
        " ".join(conclusion.get("unresolved") or []),
        " ".join((conclusion.get("meaning") or {}).get("not_established") or []),
        (conclusion.get("meaning") or {}).get("why_caution") or "",
        " ".join(
            (reason or {}).get("detail") or ""
            for reason in conclusion.get("reasons") or []
        ),
    ]
    return " ".join(parts).lower()


def _lock_record(*, observed_at: str, mint: str) -> dict:
    """A normalized lock record (post-R4 shape) with one locked and
    one unlocked pool: the lock is determined."""
    return {
        "status": "complete",
        "mint": mint,
        "observed_at_utc": observed_at,
        "source": "Solana RPC getAccountInfo + Helius DAS getTokenAccounts",
        "pools": [
            {
                "pool": LOCKED_POOL,
                "dex": "Raydium AMM V4",
                "lp_mint": "5dgT8286qy4nRPqKid6DFZuoD8zWbbwJUdnhxWWNend5",
                "status": "locked",
                "lp_mint_supply": 0,
                "lp_mint_decimals": 9,
                "lp_mint_authority": None,
                "lp_mint_freeze_authority": None,
                "lp_holder_count": 0,
                "lp_accounts_walked": 0,
                "lp_pages_walked": 0,
                "lp_walk_complete": True,
                "lp_top_holders": [],
                "lp_non_zero_sum_raw": 0,
                "lp_supply_reconciled": True,
                "evidence": ["lp_mint.supply: 0"],
                "observed_at_utc": observed_at,
                "reason": (
                    "LP mint supply is 0 with a reconciled empty holder walk"
                ),
                "limitation": None,
            },
            {
                "pool": UNLOCKED_POOL,
                "dex": "PumpSwap",
                "lp_mint": "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo",
                "status": "unlocked",
                "lp_mint_supply": 1000000,
                "lp_mint_decimals": 9,
                "lp_mint_authority": "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA",
                "lp_mint_freeze_authority": None,
                "lp_holder_count": 2,
                "lp_accounts_walked": 2,
                "lp_pages_walked": 1,
                "lp_walk_complete": True,
                "lp_top_holders": [
                    {
                        "owner": "52xusPktoLA1HpgDYqoGfX2cA74f7MMbgZTL72i8GG37",
                        "amount_raw": 600000,
                        "share_of_lp_supply_pct": 60.0,
                        "account_addresses": [],
                        "is_creator": False,
                    }
                ],
                "lp_non_zero_sum_raw": 1000000,
                "lp_supply_reconciled": True,
                "evidence": ["lp_holder_walk: 2 holders"],
                "observed_at_utc": observed_at,
                "reason": "LP tokens are held by wallets that can burn them",
                "limitation": None,
            },
        ],
        "pools_attempted": 2,
        "pools_determined": 2,
        "pools_unresolved": 0,
        "pools_skipped": 0,
        "retrieved_from": None,
        "error": None,
    }


def _defect_record(*, risk_facts_agree: bool, investigation_id: str) -> dict:
    """A defect-record-shaped fixture on the real CASH skeleton:
    post-R4 report (lock record determined, stored conclusion
    pre-R1 with the D4 lock-unknown phrase in lean.unresolved).
    ``risk_facts_agree`` selects variant (A) stored risk_facts
    OBSERVED, or (B) stored risk_facts still UNKNOWN."""
    record = _load_cash_record()
    record["investigation_id"] = investigation_id
    report = record["report"]
    generated_at = report["generated_at_utc"]
    report["liquidity_lock"] = _lock_record(
        observed_at=generated_at, mint=report["mint"]
    )
    if risk_facts_agree:
        for fact in report["risk_facts"]:
            if fact.get("id") == "liquidity_lock":
                fact["classification"] = "OBSERVED"
                fact["value"] = (
                    f"Locked — pool `{LOCKED_POOL}` "
                    "(Raydium AMM V4): LP mint supply is 0 with a "
                    "reconciled empty holder walk; Unlocked — pool "
                    f"`{UNLOCKED_POOL}` (PumpSwap): LP tokens are "
                    "held by wallets that can burn them"
                )
                fact["evidence"] = (
                    "lp_mint.supply: 0; lp_holder_walk: 2 holders "
                    f"(observed {generated_at})"
                )
    # The stored conclusion is the D4 shape the defect records
    # carry: lean away from the identified risk, lock-unknown in
    # lean.unresolved (the builder appends it for that direction
    # without consulting the lock fact).
    stored = report["conclusion"]
    stored["lean"]["direction"] = "away_from_identified_risk"
    stored["lean"]["statement"] = (
        "The evidence leans away from the identified risk."
    )
    stored["lean"]["unresolved"] = [
        *stored["lean"]["unresolved"],
        D4_LOCK_UNKNOWN,
    ]
    return record


# --- pre-R1 re-derivation on the real CASH record -----------------------


def test_pre_r1_cash_serves_r1_conclusion(tmp_path):
    """V4's CASH case, live-shaped: the stored pre-R1 conclusion
    (lean, confidence low) is replaced at serve time by the R1
    conclusion — High risk / not_established / limited — while the
    INSUFFICIENT EVIDENCE verdict stands beside it (the CASH
    disclosure, preserved exactly)."""
    client, _store = _client_with_record(tmp_path, _load_cash_record())
    resp = client.get(f"/api/investigations/{CASH_ID}")
    assert resp.status_code == 200
    served = resp.json()
    conclusion = served["report"]["conclusion"]
    assert conclusion["assessment"] == "High risk"
    assert conclusion["direction"] == "not_established"
    assert conclusion["confidence"]["level"] == "limited"
    assert "lean" not in conclusion
    assert served["verdict"] == "INSUFFICIENT EVIDENCE"
    assert served["report"]["verdict"] == "INSUFFICIENT EVIDENCE"
    # CASH disclosure: the High-risk stance names the lock as the
    # open question that could change it (no lock check ran here).
    assert "the liquidity-lock status could change it" in conclusion["stance"]


def test_serve_does_not_rewrite_the_store_byte_identical(tmp_path):
    """Copy-on-write: the stored record — including its pre-R1
    conclusion — is byte-identical after serving."""
    record = _load_cash_record()
    client, store = _client_with_record(tmp_path, record)
    before = json.dumps(
        store.get_investigation(CASH_ID), sort_keys=True
    )
    resp = client.get(f"/api/investigations/{CASH_ID}")
    assert resp.status_code == 200
    assert "lean" not in resp.json()["report"]["conclusion"]
    after = json.dumps(store.get_investigation(CASH_ID), sort_keys=True)
    assert after == before
    assert "lean" in store.get_investigation(CASH_ID)["report"]["conclusion"]


def test_no_conclusion_record_derives_as_before(tmp_path):
    """A record with no conclusion key derives exactly as before —
    the same R1 conclusion the pre-R1 record re-derives to."""
    record = _load_cash_record()
    del record["report"]["conclusion"]
    client, _store = _client_with_record(tmp_path, record)
    resp = client.get(f"/api/investigations/{CASH_ID}")
    assert resp.status_code == 200
    conclusion = resp.json()["report"]["conclusion"]
    assert conclusion["assessment"] == "High risk"
    assert conclusion["direction"] == "not_established"
    assert conclusion["confidence"]["level"] == "limited"
    assert "lean" not in conclusion


def test_r1_shaped_conclusion_serves_as_is(tmp_path):
    """An R1-shaped stored conclusion (direction, no lean) is served
    verbatim — the endpoint never recomputes over it."""
    record = _load_cash_record()
    r1_conclusion = conclusion_from_report_data(record["report"])
    record["report"]["conclusion"] = r1_conclusion
    client, _store = _client_with_record(tmp_path, record)
    resp = client.get(f"/api/investigations/{CASH_ID}")
    assert resp.status_code == 200
    assert resp.json()["report"]["conclusion"] == r1_conclusion


# --- lock-determined records: no lock-unknown after re-derivation ------


def test_lock_determined_risk_facts_agree_serves_no_lock_unknown(tmp_path):
    """Defect shape (A): §10 lock OBSERVED and stored risk_facts
    agree — the re-derived conclusion lists no lock-unknown
    anywhere, and only the deployer's share remains unknown."""
    record = _defect_record(
        risk_facts_agree=True, investigation_id="defect-lock-a"
    )
    assert report_lock_is_determined(record["report"])
    assert D4_LOCK_UNKNOWN in record["report"]["conclusion"]["lean"]["unresolved"]
    client, _store = _client_with_record(tmp_path, record)
    resp = client.get("/api/investigations/defect-lock-a")
    assert resp.status_code == 200
    conclusion = resp.json()["report"]["conclusion"]
    assert "lean" not in conclusion
    assert "direction" in conclusion
    text = _conclusion_text(conclusion)
    assert "liquidity-lock" not in text
    assert "liquidity lock" not in text
    assert "locked or burned" not in text
    assert conclusion["coverage"]["material_unknown_count"] == 1


def test_lock_determined_stale_risk_facts_serves_no_lock_unknown(tmp_path):
    """Defect shape (B) — the load-bearing lock-rule test: the
    stored risk_facts still call the lock UNKNOWN, but the
    report's lock record determines two pools. The re-derived
    conclusion must NOT reintroduce the lock-unknown phrase, and
    the stored risk_facts must stay UNKNOWN (store untouched)."""
    record = _defect_record(
        risk_facts_agree=False, investigation_id="defect-lock-b"
    )
    report = record["report"]
    assert report_lock_is_determined(report)
    stored_lock = next(
        f for f in report["risk_facts"] if f.get("id") == "liquidity_lock"
    )
    assert stored_lock["classification"] == "UNKNOWN"
    client, store = _client_with_record(tmp_path, record)
    resp = client.get("/api/investigations/defect-lock-b")
    assert resp.status_code == 200
    conclusion = resp.json()["report"]["conclusion"]
    assert "lean" not in conclusion
    text = _conclusion_text(conclusion)
    assert "liquidity-lock" not in text
    assert "liquidity lock" not in text
    assert "locked or burned" not in text
    assert conclusion["coverage"]["material_unknown_count"] == 1
    # The open question that caps confidence is now the
    # deployer's share, not the lock.
    assert "deployer" in conclusion["confidence"]["basis"]
    # Store untouched: the stored risk_fact still says UNKNOWN.
    stored_after = store.get_investigation("defect-lock-b")["report"]
    assert (
        next(
            f
            for f in stored_after["risk_facts"]
            if f.get("id") == "liquidity_lock"
        )["classification"]
        == "UNKNOWN"
    )
    assert D4_LOCK_UNKNOWN in stored_after["conclusion"]["lean"]["unresolved"]


def test_lock_undetermined_still_lists_lock_unknown(tmp_path):
    """Negative control: no lock check ran (CASH as stored) — the
    re-derived conclusion still lists the lock as unknown, as it
    should. The lock rule only fires on a determined record."""
    client, _store = _client_with_record(tmp_path, _load_cash_record())
    resp = client.get(f"/api/investigations/{CASH_ID}")
    assert resp.status_code == 200
    conclusion = resp.json()["report"]["conclusion"]
    assert conclusion["unresolved"][0].startswith("Liquidity lock status")
    assert conclusion["coverage"]["material_unknown_count"] == 2


# --- unit-level: predicate, view, and no-op-when-facts-agree ----------


def test_is_pre_r1_conclusion_predicate():
    assert is_pre_r1_conclusion({"lean": {}, "assessment": "Inconclusive"})
    assert not is_pre_r1_conclusion(
        {"direction": "not_established", "assessment": "Inconclusive"}
    )
    # Both keys: R1-shaped wins (served as-is; the R4 correction
    # owns a contradiction in that shape, not this path).
    assert not is_pre_r1_conclusion(
        {"lean": {}, "direction": "not_established"}
    )
    # Neither key (e.g. a test marker): served as-is.
    assert not is_pre_r1_conclusion({"assessment": "Inconclusive"})
    assert not is_pre_r1_conclusion(None)
    assert not is_pre_r1_conclusion("Inconclusive")


def test_serve_time_view_does_not_mutate_report():
    """The view corrects a stale lock fact on a copy only: the
    original report dict and its risk_facts list are untouched."""
    record = _defect_record(
        risk_facts_agree=False, investigation_id="defect-lock-b"
    )
    report = record["report"]
    snapshot = copy.deepcopy(report)
    view = serve_time_report_view(report)
    assert report == snapshot
    assert view is not report
    assert view["risk_facts"] is not report["risk_facts"]
    view_lock = next(
        f for f in view["risk_facts"] if f.get("id") == "liquidity_lock"
    )
    assert view_lock["classification"] == "OBSERVED"
    assert view_lock["value"].startswith("Locked — pool")
    assert "Raydium AMM V4" in view_lock["value"]
    original_lock = next(
        f for f in report["risk_facts"] if f.get("id") == "liquidity_lock"
    )
    assert original_lock["classification"] == "UNKNOWN"


def test_rederive_matches_offline_builder_when_facts_agree():
    """No-op proof: where the stored risk_facts already agree with
    the lock record, re-derivation equals a plain offline builder
    call — the lock correction changes nothing for CASH (no lock
    record) or for defect shape (A) (risk_facts OBSERVED)."""
    cash = _load_cash_record()["report"]
    assert rederive_conclusion_for_serve(cash) == conclusion_from_report_data(
        cash
    )
    defect_a = _defect_record(
        risk_facts_agree=True, investigation_id="defect-lock-a"
    )["report"]
    assert rederive_conclusion_for_serve(
        defect_a
    ) == conclusion_from_report_data(defect_a)


def test_report_lock_is_determined_rule():
    """The determination rule: locked / unlocked pool counts;
    unresolved-only, failed, and missing records do not."""
    base = _lock_record(observed_at="2026-12-10T19:04:38Z", mint="MINT")
    assert report_lock_is_determined({"liquidity_lock": base})
    unresolved_only = copy.deepcopy(base)
    for pool in unresolved_only["pools"]:
        pool["status"] = "unresolved"
    assert not report_lock_is_determined({"liquidity_lock": unresolved_only})
    assert not report_lock_is_determined({"liquidity_lock": {"status": "failed", "pools": []}})
    assert not report_lock_is_determined({"liquidity_lock": None})
    assert not report_lock_is_determined({})
    assert not report_lock_is_determined(None)
