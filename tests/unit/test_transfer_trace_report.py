"""Tests for the transfer trace in the report — SYNTHETIC fixtures
only. These prove the §10 transfer-trace fact is OBSERVED with a
complete trace (and OBSERVED with its BOUNDED window stated for
an incomplete one, UNKNOWN with the reason otherwise), that every
transfer fact states plainly that observed transfers are
transfers only and do not establish a relationship, common
control, or coordination, that §5 lists each transfer with
from/to, value, and timestamp, that a counterparty whose owner
is not established is reported as a token account (never as a
wallet), and that §7/§9 carry the trace's unknowns and next step.
They are NOT historical validation.
"""

from __future__ import annotations

from tailproof.identity.lineage import (
    PoolRecord,
    TokenRecord,
    assess_confidence,
)
from tailproof.identity.resolve import DiscoveredPool, TokenResolution
from tailproof.report import TRANSFER_TRACE_CAVEAT, build_report

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
JOB_POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
WSOL = "So11111111111111111111111111111111111111112"
CREATOR = "BjRpXg6AFH2MKF6GH8iT7aTSC21UNuaJhEtCc96FeHuo"
BUYER2 = "2q8oHP1aLA7ss9wS9VJLkc4s2D8soReb7gG8KvLMXEBz"
OTHER_WALLET = "OtherWallet1111111111111111111111111111111"
ATA_CREATOR = "3wsX8xVfii8jSduCpGsvjcEb6WZ1PShKneSycV2VcUt2"
ATA_BUYER2 = "2Ndgr9sNMQkWCLqhxaXGz534PzKNxMHfAXgL9dNeJsgx"
ATA_OTHER = "OtherAcct111111111111111111111111111111111"
ATA_UNKNOWN = "UnknownAcct11111111111111111111111111111111"
SUPPLY = 974_087_433_448_798

CREATION_SIG = (
    "eijpZFAXyeMJvgVoJGBv8x3jcb9h2gRAeZRmPb4CcLiFgN5nsfFNaEeNqed"
    "LkXAKmFwAJrHXf9snN8NBFmqCQY7"
)


def _pool(address=JOB_POOL, *, dex="pumpswap", base=JOB_MINT, quote=WSOL,
          created="2026-10-27T19:13:28Z"):
    return DiscoveredPool(address=address, name="JOB / SOL", dex=dex,
                          base_token_address=base,
                          quote_token_address=quote,
                          pool_created_at=created, queried_mint=JOB_MINT)


def _resolution(*, pools=None):
    pools = list(pools) if pools is not None else [_pool()]
    record = TokenRecord(
        mint=JOB_MINT,
        pools=[PoolRecord(address=p.address, launchpad=p.dex or "unknown",
                          creation_ts=p.pool_created_at)
               for p in pools if p.is_base_side])
    assess_confidence(record)
    return TokenResolution(
        mint=JOB_MINT, name="JOB", symbol="JOB", decimals=6,
        record=record, pools=pools, pools_complete=True)


def _target(wallet, role, *, status="complete", found=1,
            window_complete=True,
            newest="2026-11-28T14:13:40Z",
            oldest="2026-10-18T15:17:22Z"):
    return {
        "wallet": wallet,
        "role": role,
        "status": status,
        "token_accounts": [],
        "signatures_walked": 63 if wallet == BUYER2 else 1000,
        "transactions_fetched": 63 if wallet == BUYER2 else 1000,
        "transfers_found": found,
        "window_newest_signature": "sig-newest",
        "window_oldest_signature": "sig-oldest",
        "window_newest": newest,
        "window_oldest": oldest,
        "window_complete": window_complete,
        "error": None,
    }


def _event(signature, *, amount_raw=1_000_000, traced,
           source=ATA_CREATOR, destination=ATA_OTHER,
           source_owner=CREATOR, destination_owner=OTHER_WALLET,
           block_time="2026-11-28T14:13:40Z", kind="transferChecked"):
    return {
        "signature": signature,
        "instruction_index": "0",
        "instruction_type": kind,
        "slot": 474982764,
        "block_time": block_time,
        "block_time_unix": 1794370420,
        "amount_raw": amount_raw,
        "source_token_account": source,
        "destination_token_account": destination,
        "source_owner": source_owner,
        "source_owner_established": source_owner is not None,
        "destination_owner": destination_owner,
        "destination_owner_established": destination_owner is not None,
        "traced": traced,
    }


def _trace_record(*, status="complete", targets=None, transfers=None,
                  error=None):
    targets = (
        list(targets) if targets is not None else [
            _target(CREATOR, "creator", found=1,
                    newest="2026-12-08T07:44:56Z",
                    oldest="2026-11-23T16:35:13Z"),
            _target(BUYER2, "creation_transaction_signer", found=1),
        ]
    )
    transfers = (
        list(transfers) if transfers is not None else [
            _event("sig-out-1", traced={CREATOR: "out"}),
            _event("sig-out-2", amount_raw=9_000_000,
                   traced={BUYER2: "out"}, source=ATA_BUYER2,
                   source_owner=BUYER2,
                   block_time="2026-11-28T14:13:40Z"),
        ]
    )
    return {
        "status": status,
        "mint": JOB_MINT,
        "targets": targets if status in ("complete", "incomplete") else [],
        "transfers": transfers if status in ("complete", "incomplete") else [],
        "transfer_count": len(transfers) if status in (
            "complete", "incomplete") else 0,
        "wallets_traced": len(targets) if status in (
            "complete", "incomplete") else 0,
        "signatures_walked": 1063,
        "transactions_fetched": 1063,
        "transactions_skipped_failed": 0,
        "transactions_fetch_failed": 0,
        "transfers_skipped_unverified": 0,
        "instructions_unparsed": 0,
        "derivation": "trace targets derived from the creation "
                      f"transaction `{CREATION_SIG}`",
        "creation_signature": CREATION_SIG,
        "observed_at_utc": "2026-12-08T12:00:00Z",
        "retrieved_from": "live_walk",
        "error": error,
    }


def _solana_mint():
    return {
        "supply": SUPPLY,
        "decimals": 6,
        "is_initialized": True,
        "mint_authority": None,
        "freeze_authority": None,
        "account_owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    }


def _creator_record(*, status="complete"):
    return {
        "status": status,
        "mint": JOB_MINT,
        "creator": CREATOR,
        "creation_signature": CREATION_SIG,
        "creation_slot": 462184814,
        "creation_block_time": "2026-10-27T19:13:28Z",
        "first_purchase_token_account": ATA_CREATOR,
    }


def _report(*, transfer_trace=None, creator=None, solana_mint=None):
    return build_report(
        resolution=_resolution(),
        market_summaries=[],
        observations=[],
        evidence_entries=[],
        errors=[],
        solana_mint=(
            solana_mint if solana_mint is not None else _solana_mint()
        ),
        creator=creator,
        transfer_trace=transfer_trace,
    )


def _fact(report, fact_id):
    found = [
        f for f in report.data["risk_facts"] if f["id"] == fact_id
    ]
    assert len(found) == 1, f"expected one {fact_id} fact"
    return found[0]


def _section(markdown, number):
    start = markdown.index(f"## {number}.")
    rest = markdown[start:]
    next_marker = f"\n## {number + 1}."
    end = rest.find(next_marker)
    return rest if end == -1 else rest[:end]


def _fact_text(fact):
    return " ".join([
        fact["subject"], fact["value"], fact["evidence"],
        fact["means"], fact["does_not_establish"],
    ])


def test_fact_observed_with_complete_trace():
    report = _report(transfer_trace=_trace_record())
    fact = _fact(report, "transfer_trace")
    assert fact["classification"] == "OBSERVED"
    assert "2 direct transfer(s) observed for 2 traced wallet(s)" in (
        fact["value"])
    assert CREATOR in fact["value"]
    assert BUYER2 in fact["value"]
    assert "1 JOB out" in fact["value"]
    assert "9 JOB out" in fact["value"]
    assert "full history walked" in fact["value"]
    assert CREATION_SIG in fact["evidence"]
    assert "getSignaturesForAddress" in fact["evidence"]
    assert "transferChecked" in fact["evidence"]
    # The required disclaimer, verbatim in substance.
    assert (
        "do not establish a relationship, common control, or "
        "coordination"
    ) in fact["does_not_establish"]
    # No claiming language anywhere in the fact.
    text = _fact_text(fact)
    for phrase in (
        "are related", "linked wallets", "same entity", "cluster",
        "controlled by", "is related",
    ):
        assert phrase not in text, phrase


def test_fact_observed_with_bounded_window_states_the_bound():
    targets = [
        _target(CREATOR, "creator", status="incomplete", found=1,
                window_complete=False,
                newest="2026-12-08T07:44:56Z",
                oldest="2026-11-23T16:35:13Z"),
        _target(BUYER2, "creation_transaction_signer", found=1),
    ]
    report = _report(
        transfer_trace=_trace_record(status="incomplete",
                                     targets=targets)
    )
    fact = _fact(report, "transfer_trace")
    assert fact["classification"] == "OBSERVED"
    assert "BOUNDED window" in fact["value"]
    assert "2026-11-23T16:35:13Z" in fact["value"]
    assert "transfers before 2026-11-23T16:35:13Z are not established" in (
        fact["does_not_establish"])
    assert (
        "do not establish a relationship, common control, or "
        "coordination"
    ) in fact["does_not_establish"]


def test_fact_observed_with_zero_transfers_in_walked_window():
    record = _trace_record(transfers=[])
    record["targets"] = [
        _target(CREATOR, "creator", found=0,
                newest="2026-12-08T07:44:56Z",
                oldest="2026-11-23T16:35:13Z"),
        _target(BUYER2, "creation_transaction_signer", found=0),
    ]
    report = _report(transfer_trace=record)
    fact = _fact(report, "transfer_trace")
    assert fact["classification"] == "OBSERVED"
    assert "0 direct transfer(s) observed" in fact["value"]


def test_fact_unknown_with_no_trace():
    report = _report(transfer_trace=None)
    fact = _fact(report, "transfer_trace")
    assert fact["classification"] == "UNKNOWN"
    assert "no transfer-trace lookup ran in this check" in fact["value"]


def test_fact_unknown_with_failed_trace():
    record = _trace_record(
        status="failed", error="transfer-trace lookup failed")
    report = _report(transfer_trace=record)
    fact = _fact(report, "transfer_trace")
    assert fact["classification"] == "UNKNOWN"
    assert "transfer-trace lookup failed" in fact["value"]


def test_fact_unknown_with_not_attempted_trace():
    record = _trace_record(
        status="not_attempted",
        error="no transfer trace ran in this check: the creator "
              "wallet is not identified, so no trace targets exist")
    report = _report(transfer_trace=record)
    fact = _fact(report, "transfer_trace")
    assert fact["classification"] == "UNKNOWN"
    assert "creator wallet is not identified" in fact["value"]


def test_fact_order_after_pool_list_before_originality():
    report = _report(transfer_trace=_trace_record())
    ids = [f["id"] for f in report.data["risk_facts"]]
    assert ids.index("transfer_trace") == (
        ids.index("pool_list_completeness") + 1
    )
    assert ids.index("transfer_trace") == ids.index("originality") - 1


def test_section_5_lists_transfers_with_value_and_timestamp():
    report = _report(transfer_trace=_trace_record())
    section = _section(report.markdown, 5)
    assert "Transfer trace" in section
    assert "2 direct transfer(s) observed" in section
    assert "1 JOB" in section
    assert "9 JOB" in section
    assert "2026-11-28T14:13:40Z" in section
    assert "sig-out-1" in section
    assert "https://solscan.io/tx/sig-out-1" in section
    assert ATA_CREATOR in section
    assert ATA_OTHER in section
    assert TRANSFER_TRACE_CAVEAT in section


def test_section_5_counterparty_owner_not_established():
    event = _event(
        "sig-out-3", traced={CREATOR: "out"},
        destination=ATA_UNKNOWN, destination_owner=None,
    )
    record = _trace_record(transfers=[event])
    record["targets"] = [_target(CREATOR, "creator", found=1)]
    report = _report(transfer_trace=record)
    section = _section(report.markdown, 5)
    assert ATA_UNKNOWN in section
    assert "(owner not established)" in section


def test_section_5_failed_trace_reports_no_transfers():
    record = _trace_record(
        status="failed", error="transfer-trace lookup failed")
    report = _report(transfer_trace=record)
    section = _section(report.markdown, 5)
    assert "Transfer trace: FAILED" in section
    assert "No transfers are reported" in section


def test_section_7_bounded_window_is_unknown():
    targets = [
        _target(CREATOR, "creator", status="incomplete", found=1,
                window_complete=False,
                newest="2026-12-08T07:44:56Z",
                oldest="2026-11-23T16:35:13Z"),
        _target(BUYER2, "creation_transaction_signer", found=1),
    ]
    report = _report(
        transfer_trace=_trace_record(status="incomplete",
                                     targets=targets)
    )
    section = _section(report.markdown, 7)
    assert "Transfer trace is BOUNDED" in section
    assert "transfers before 2026-11-23T16:35:13Z are not established" in (
        section)


def test_section_7_no_trace_is_unknown():
    report = _report(transfer_trace=None)
    section = _section(report.markdown, 7)
    assert "Transfer trace is UNKNOWN" in section
    assert "no transfer-trace lookup ran" in section


def test_section_9_next_step_for_incomplete_trace():
    targets = [
        _target(CREATOR, "creator", status="incomplete", found=1,
                window_complete=False,
                newest="2026-12-08T07:44:56Z",
                oldest="2026-11-23T16:35:13Z"),
        _target(BUYER2, "creation_transaction_signer", found=1),
    ]
    report = _report(
        transfer_trace=_trace_record(status="incomplete",
                                     targets=targets),
        creator=_creator_record(),
    )
    section = _section(report.markdown, 9)
    assert "Extend the transfer-trace window" in section


def test_section_9_next_step_when_no_trace_but_creator_identified():
    report = _report(transfer_trace=None, creator=_creator_record())
    section = _section(report.markdown, 9)
    assert "Trace the observed direct transfers" in section


def test_section_9_no_trace_step_without_creator():
    # Without an identified creator the creator step covers it;
    # the trace adds no duplicate step.
    report = _report(transfer_trace=None, creator=None)
    section = _section(report.markdown, 9)
    assert "Trace the observed direct transfers" not in section


def test_normalized_record_in_json():
    report = _report(transfer_trace=_trace_record())
    trace = report.data["transfer_trace"]
    assert trace["status"] == "complete"
    assert trace["transfer_count"] == 2
    assert trace["wallets_traced"] == 2
    assert len(trace["targets"]) == 2
    assert len(trace["transfers"]) == 2
    assert trace["transfers"][0]["traced"] == {CREATOR: "out"}
    assert trace["transfers"][0]["amount_raw"] == 1_000_000
    assert trace["transfers"][0]["source_owner_established"] is True
    assert trace["creation_signature"] == CREATION_SIG


def test_non_object_trace_record_is_failed():
    report = _report(transfer_trace="not-a-record")
    trace = report.data["transfer_trace"]
    assert trace["status"] == "failed"
    assert trace["transfer_count"] == 0
    fact = _fact(report, "transfer_trace")
    assert fact["classification"] == "UNKNOWN"
