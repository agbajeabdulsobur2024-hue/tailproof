"""Autonomy bundle: plain-words watch rules, check cap/log,
withheld claim. Deterministic templates only; no live calls."""

import json
import pathlib

import pytest

from backend.monitoring import MonitoringValidationError
from backend.watch_rules import check_log, parse_watch_rule, withheld_claim

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOW = "2026-12-13T22:00:00Z"


def test_price_rule_preview_is_strict_and_bounded():
    preview = parse_watch_rule(
        "Alert me if the price moves 10% from the baseline, "
        "check every hour for 7 days", now=NOW)
    assert preview["conditions"] == [
        {"type": "price_change_pct", "threshold_pct": 10.0}]
    assert preview["cadence_seconds"] == 3600
    assert preview["max_checks"] == 168
    assert preview["expires_at"] == "2026-12-20T22:00:00Z"
    joined = " ".join(preview["preview_lines"])
    assert "never buy, sell, swap or block" in joined
    assert "never give a safety score" in joined
    assert "fired, skipped or gap" in joined


def test_multi_condition_and_daily_cadence():
    preview = parse_watch_rule(
        "Tell me if liquidity changes 25% or a new pool appears, "
        "check daily for 14 days", now=NOW)
    assert {c["type"] for c in preview["conditions"]} == {
        "liquidity_change_pct", "new_pool"}
    assert preview["cadence_seconds"] == 86400
    assert preview["max_checks"] == 14
    # Liquidity honesty: revision, not a live move.
    assert "not a live" in " ".join(preview["checks"])


def test_unsupported_words_are_refused_not_guessed():
    with pytest.raises(MonitoringValidationError) as exc:
        parse_watch_rule("Watch this token and keep me safe", now=NOW)
    assert "will not guess" in str(exc.value)


def test_aggressive_cadence_and_long_duration_refused():
    with pytest.raises(MonitoringValidationError):
        parse_watch_rule(
            "Alert me if price moves 5%, check every 1 minutes",
            now=NOW)
    with pytest.raises(MonitoringValidationError):
        parse_watch_rule(
            "Alert me if price moves 5% for 90 days", now=NOW)


def _observation(oid, at, price, status="collected"):
    return {
        "observation_id": oid, "observed_at": at, "status": status,
        "investigation_id": None, "error": "boom" if status != "collected" else None,
        "gaps": [],
        "market": {"pool1": {"current_price_usd": price,
                             "volume_usd": None, "trade_count": None}},
        "liquidity": {},
    }


def test_check_log_fired_skipped_gap_baseline():
    subscription = {"baseline_observation_id": "o1"}
    observations = [
        _observation("o1", "2026-12-13T00:00:00Z", "1.0"),
        _observation("o2", "2026-12-13T01:00:00Z", "1.01"),
        _observation("o3", "2026-12-13T02:00:00Z", "0.8"),
        _observation("o4", "2026-12-13T03:00:00Z", None, "failed"),
    ]
    events = [{
        "event_id": "e1", "current_observation_id": "o3",
        "event_type": "price_change",
        "baseline_value": "1.00000000000000000001",
        "current_value": "0.80000000000000000001",
        "delta_pct": -20.0, "units": "USD per token",
    }]
    log = check_log(subscription, observations, events)
    assert [e["status"] for e in log] == [
        "baseline", "skipped", "fired", "gap"]
    assert "not no change" in log[3]["reason"]
    # Fired reason rounds for reading; stored evidence unchanged.
    assert "fell 20.00%, from $1 per token to $0.8 per token" in (
        log[2]["reason"])
    assert "crossed your watch rule" in log[2]["reason"]
    assert "1.00000000000000000001" not in log[2]["reason"]
    assert log[2]["evidence_values"]["pool1"]["current_price_usd"] == "0.8"


def test_withheld_claim_from_recorded_demo():
    demo = json.loads((ROOT / "web/lib/job-fixture.json").read_text())
    withheld = withheld_claim(demo["report"])
    assert withheld is not None
    assert "26" in withheld["withheld"]
    assert withheld["evidence_refs"]
    assert withheld_claim({}) is None
    assert withheld_claim(None) is None


def test_specimen_is_recorded_replay_with_fired_and_skipped():
    specimen = json.loads(
        (ROOT / "web/lib/watch-specimen.json").read_text())
    assert specimen["kind"] == "recorded_replay"
    statuses = [e["status"] for e in specimen["check_log"]]
    assert statuses[0] == "baseline"
    assert "skipped" in statuses and statuses[-1] == "fired"
    assert all(e["source_file"] for e in specimen["check_log"])
    assert specimen["receipt"]["evidence_entries"]
    assert all(
        len(e["sha256"]) == 64
        for e in specimen["receipt"]["evidence_entries"])


def test_watch_rule_service_cap_and_log():
    from backend.monitoring import extract_observation
    from backend.monitor_service import MonitorService
    from backend.store import MemoryStore
    from backend.task_service import TaskService

    mint = "So11111111111111111111111111111111111111112"
    pool = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
    clock = {"now": "2026-12-13T00:00:00Z"}
    prices = iter(["1.0", "1.01", "0.8"])

    def report(price):
        return {
            "mint": mint,
            "identity": {"name": "Wrapped SOL", "symbol": "SOL",
                         "pools": [{"address": pool}]},
            "market": [{"pool": pool, "current_price_usd": price,
                        "volume_usd": "1000", "trade_count": 42,
                        "volume_complete": True,
                        "from_iso": "2026-12-01T00:00",
                        "to_iso": "2026-12-02T00:00:00Z"}],
            "liquidity_observations": [{
                "pool": pool, "boundary_liquidity_usd": "500",
                "classification": "EXACT", "evidence_refs": []}],
        }

    class Collector:
        def collect(self, subscription):
            return {"status": "collected", "observation":
                    extract_observation(
                        report(next(prices)),
                        subscription_id=subscription["subscription_id"],
                        owner=subscription["owner"],
                        observed_at=clock["now"])}

    store = MemoryStore()
    service = MonitorService(
        store, TaskService(store, now_fn=lambda: clock["now"]), collector=Collector(),
        now_fn=lambda: clock["now"])
    record = service.create_watch_rule(
        "web:test", mint,
        "Alert me if the price moves 10%, check every hour for 1 days")
    # Async baseline: create returns fast, status collecting,
    # then the worker collects and activates the rule.
    assert record["baseline_status"] == "collecting"
    assert record["state"] == "paused"
    outcome = service.run_next_observation("w1")
    assert outcome["outcome"] == "baseline_collected"
    record = service.get_subscription(record["subscription_id"])
    assert record["state"] == "active"
    assert record["baseline_status"] == "complete"
    assert record["max_checks"] == 24
    assert record["watch_rule"]["conditions"][0]["type"] == "price_change_pct"
    # Force a tiny cap to prove enforcement, then run two checks.
    record["max_checks"] = 2
    store.save_monitor_subscription(record)
    for hour in ("01", "02"):
        clock["now"] = f"2026-12-13T{hour}:00:00Z"
        sub = service.get_subscription(record["subscription_id"])
        sub["next_observation_at"] = clock["now"]
        store.save_monitor_subscription(sub)
        service.run_due(now=clock["now"])
        assert service.run_next_observation("w1") is not None
    log = service.list_check_log(record["subscription_id"])
    assert [e["status"] for e in log] == ["baseline", "skipped", "fired"]
    clock["now"] = "2026-12-13T03:00:00Z"
    sub = service.get_subscription(record["subscription_id"])
    sub["next_observation_at"] = clock["now"]
    store.save_monitor_subscription(sub)
    result = service.run_due(now=clock["now"])
    assert result["enqueued"] == []
    assert service.get_subscription(
        record["subscription_id"])["state"] == "expired"


def test_preview_expiry_carried_through_exactly():
    preview = parse_watch_rule(
        "Alert me if the price moves 10%, check every hour "
        "for 7 days", now=NOW,
        expires_at="2026-12-20T21:59:00Z")
    assert preview["expires_at"] == "2026-12-20T21:59:00Z"
    assert "2026-12-20T21:59:00Z" in " ".join(
        preview["preview_lines"])
    # Extending beyond the previewed duration is refused.
    with pytest.raises(MonitoringValidationError):
        parse_watch_rule(
            "Alert me if the price moves 10%, check every hour "
            "for 7 days", now=NOW,
            expires_at="2027-01-20T22:00:00Z")


def test_withheld_refs_from_matching_row_only():
    report = {"conclusion": {
        "meaning": {
            "not_established": [
                "liquidity in the other 26 discovered pools"],
            "why_caution": "caution"},
        "reasons": [
            {"title": "Identity confidence capped",
             "detail": "identity not attested",
             "evidence_refs": ["identity.confidence: MEDIUM"]},
            {"title": "26 of 27 discovered pools unmeasured",
             "detail": "liquidity covers one pool",
             "evidence_refs": ["identity.pools: 27 discovered"]},
        ]}}
    withheld = withheld_claim(report)
    assert withheld["evidence_refs"] == [
        "identity.pools: 27 discovered"]


def test_watch_rule_telegram_wiring_idempotency_and_expiry():
    from backend.identity import new_identity_link
    from backend.monitoring import extract_observation
    from backend.monitor_service import MonitorService
    from backend.store import MemoryStore
    from backend.task_service import TaskService

    mint = "So11111111111111111111111111111111111111112"
    pool = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
    clock = {"now": "2026-12-13T00:00:00Z"}

    def report():
        return {
            "mint": mint,
            "identity": {"name": "Wrapped SOL", "symbol": "SOL",
                         "pools": [{"address": pool}]},
            "market": [{"pool": pool, "current_price_usd": "1.0",
                        "volume_usd": "1000", "trade_count": 42,
                        "volume_complete": True,
                        "from_iso": "2026-12-01T00:00",
                        "to_iso": "2026-12-02T00:00:00Z"}],
            "liquidity_observations": [{
                "pool": pool, "boundary_liquidity_usd": "500",
                "classification": "EXACT", "evidence_refs": []}],
        }

    class Collector:
        def collect(self, subscription):
            return {"status": "collected", "observation":
                    extract_observation(
                        report(),
                        subscription_id=subscription["subscription_id"],
                        owner=subscription["owner"],
                        observed_at=clock["now"])}

    store = MemoryStore()
    store.save_identity_link(new_identity_link(424242, "web:test"))
    service = MonitorService(
        store, TaskService(store, now_fn=lambda: clock["now"]),
        collector=Collector(), now_fn=lambda: clock["now"])
    record = service.create_watch_rule(
        "web:test", mint,
        "Alert me if the price moves 10%, check every hour "
        "for 7 days",
        idempotency_key="confirm-1",
        preview_expires_at="2026-12-19T23:59:00Z")
    # Telegram wired from the linked account.
    assert record["notify_channels"]["telegram_chat_id"] == 424242
    # Stored expiry equals previewed expiry exactly.
    assert record["expires_at"] == "2026-12-19T23:59:00Z"
    assert record["watch_rule"]["expires_at"] == (
        "2026-12-19T23:59:00Z")
    # Refresh-retry with the same key: same rule, no duplicate.
    again = service.create_watch_rule(
        "web:test", mint,
        "Alert me if the price moves 10%, check every hour "
        "for 7 days",
        idempotency_key="confirm-1",
        preview_expires_at="2026-12-19T23:59:00Z")
    assert again["subscription_id"] == record["subscription_id"]
    assert len(store.list_monitor_subscriptions(
        owner="web:test")) == 1
    # Unlinked owner gets no Telegram channel.
    other = service.create_watch_rule(
        "web:other", mint,
        "Alert me if the price moves 10%, check every hour "
        "for 7 days")
    assert "telegram_chat_id" not in other["notify_channels"]


def _watch_service(collector, clock):
    from backend.monitor_service import MonitorService
    from backend.store import MemoryStore
    from backend.task_service import TaskService

    store = MemoryStore()
    service = MonitorService(
        store, TaskService(store, now_fn=lambda: clock["now"]),
        collector=collector, now_fn=lambda: clock["now"])
    return store, service


def _sol_collector(clock, prices=("1.0",)):
    from backend.monitoring import extract_observation

    mint = "So11111111111111111111111111111111111111112"
    pool = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
    remaining = iter(prices)

    class Collector:
        def collect(self, subscription):
            price = next(remaining)
            report = {
                "mint": mint,
                "identity": {"name": "Wrapped SOL", "symbol": "SOL",
                             "pools": [{"address": pool}]},
                "market": [{"pool": pool,
                            "current_price_usd": price,
                            "volume_usd": "1000", "trade_count": 42,
                            "volume_complete": True,
                            "from_iso": "2026-12-01T00:00",
                            "to_iso": "2026-12-02T00:00:00Z"}],
                "liquidity_observations": [{
                    "pool": pool, "boundary_liquidity_usd": "500",
                    "classification": "EXACT", "evidence_refs": []}],
            }
            return {"status": "collected", "observation":
                    extract_observation(
                        report,
                        subscription_id=subscription["subscription_id"],
                        owner=subscription["owner"],
                        observed_at=clock["now"])}

    return mint, Collector()


def test_pause_during_collecting_not_overridden_by_baseline():
    clock = {"now": "2026-12-13T00:00:00Z"}
    mint, collector = _sol_collector(clock)
    _store, service = _watch_service(collector, clock)
    record = service.create_watch_rule(
        "web:test", mint,
        "Alert me if the price moves 10%, check every hour for 1 days")
    assert record["baseline_status"] == "collecting"
    paused = service.pause_subscription(record["subscription_id"])
    assert paused["pause_reason"] == "paused by owner"
    outcome = service.run_next_observation("w1")
    assert outcome["outcome"] == "baseline_collected"
    record = service.get_subscription(record["subscription_id"])
    # Baseline landed, but the owner's pause stands.
    assert record["baseline_status"] == "complete"
    assert record["state"] == "paused"
    assert record["pause_reason"] == "paused by owner"
    # Resume is what activates and schedules the next slot.
    resumed = service.resume_subscription(record["subscription_id"])
    assert resumed["state"] == "active"
    assert resumed["next_observation_at"] is not None


def test_collector_exception_baseline_missing_then_resume_retries():
    clock = {"now": "2026-12-13T00:00:00Z"}
    mint, good = _sol_collector(clock)
    calls = {"n": 0}

    class Flaky:
        def collect(self, subscription):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("upstream exploded")
            return good.collect(subscription)

    _store, service = _watch_service(Flaky(), clock)
    record = service.create_watch_rule(
        "web:test", mint,
        "Alert me if the price moves 10%, check every hour for 1 days")
    assert record["baseline_status"] == "collecting"
    outcome = service.run_next_observation("w1")
    assert outcome["outcome"] == "baseline_failed"
    record = service.get_subscription(record["subscription_id"])
    assert record["baseline_status"] == "missing"
    assert record["state"] == "paused"
    assert record["pause_reason"] == "baseline_unavailable"
    # Resume re-attempts collection and activates on success.
    resumed = service.resume_subscription(record["subscription_id"])
    assert resumed["baseline_status"] == "complete"
    assert resumed["state"] == "active"


def test_cancel_during_failing_collect_not_overwritten():
    clock = {"now": "2026-12-13T00:00:00Z"}
    mint, _good = _sol_collector(clock)
    holder = {}

    class Cancelling:
        def collect(self, subscription):
            holder["service"].cancel_subscription(
                subscription["subscription_id"])
            raise RuntimeError("upstream exploded")

    _store, service = _watch_service(Cancelling(), clock)
    holder["service"] = service
    record = service.create_watch_rule(
        "web:test", mint,
        "Alert me if the price moves 10%, check every hour for 1 days")
    outcome = service.run_next_observation("w1")
    assert outcome["outcome"] == "baseline_failed"
    record = service.get_subscription(record["subscription_id"])
    # The owner's cancel stands; failure does not resurrect it.
    assert record["state"] == "cancelled"
    assert record["baseline_status"] == "missing"


def test_owner_pause_during_failing_collect_not_overwritten():
    clock = {"now": "2026-12-13T00:00:00Z"}
    mint, _good = _sol_collector(clock)
    holder = {}

    class Pausing:
        def collect(self, subscription):
            holder["service"].pause_subscription(
                subscription["subscription_id"])
            raise RuntimeError("upstream exploded")

    _store, service = _watch_service(Pausing(), clock)
    holder["service"] = service
    record = service.create_watch_rule(
        "web:test", mint,
        "Alert me if the price moves 10%, check every hour for 1 days")
    outcome = service.run_next_observation("w1")
    assert outcome["outcome"] == "baseline_failed"
    record = service.get_subscription(record["subscription_id"])
    assert record["state"] == "paused"
    assert record["pause_reason"] == "paused by owner"
    assert record["baseline_status"] == "missing"
