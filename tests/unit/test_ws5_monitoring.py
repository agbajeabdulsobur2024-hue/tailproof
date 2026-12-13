"""WS5 monitoring tests: deterministic model, baseline extraction
and event detection (agent spec §10, §17 E34–E45). Pure logic —
no store, no queue, no live calls. Acceptance IDs covered here:
34 (baseline), 35 (partial baseline), 37 (threshold crossing),
38 (event refs), 42 (failed observation is never zero/change).
"""

import pytest

from backend.monitoring import (
    DEFAULT_CADENCE_SECONDS,
    MAX_CADENCE_SECONDS,
    MIN_CADENCE_SECONDS,
    MONITOR_VERSION,
    MonitoringValidationError,
    baseline_summary,
    compose_notification,
    describe_event,
    detect_events,
    extract_observation,
    failed_observation,
    new_subscription,
    validate_cadence,
    validate_conditions,
    validate_cooldown,
    validate_timezone,
)

MINT = "So11111111111111111111111111111111111111112"
POOL = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
POOL2 = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"
TX = "5xK7QyGvN2pHm8wQ9rT4sU6vB3nM1kL0jH9gF8dS7aP6oI5uY4tR3eW2qA1zX9cV8bN7mK6j"
WINDOW_FROM = "2026-12-01T00:00"
WINDOW_TO = "2026-12-02T00:00:00Z"


def _report(*, price="1.5", volume="1000", trades=42,
            liquidity="500", classification="EXACT",
            pools=None, market_pools=None, liquidity_pools=None):
    pools = pools if pools is not None else [POOL]
    market_pools = market_pools if market_pools is not None else pools
    liquidity_pools = (
        liquidity_pools if liquidity_pools is not None else pools
    )
    return {
        "mint": MINT,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
        "identity": {
            "name": "Wrapped SOL", "symbol": "SOL", "decimals": 9,
            "confidence": "HIGH",
            "pools": [
                {"address": p, "program": "Raydium", "name": "SOL/USDC"}
                for p in pools
            ],
        },
        "market": [
            {
                "pool": p, "trade_count": trades,
                "volume_usd": volume, "volume_complete": True,
                "from_iso": WINDOW_FROM, "to_iso": WINDOW_TO,
                "current_price_usd": price,
                "current_fdv_usd": "1500000",
                "current_reserve_in_usd": "900",
            }
            for p in market_pools
        ],
        "liquidity_observations": [
            {
                "pool": p, "boundary_liquidity_usd": liquidity,
                "boundary_tx_hash": TX, "classification": classification,
                "evidence_refs": ["ev1.json"],
            }
            for p in liquidity_pools
        ],
    }


def _observation(report, *, subscription_id="sub-1", owner="web:user",
                  observed_at="2026-12-05T00:00:00Z"):
    return extract_observation(
        report, subscription_id=subscription_id, owner=owner,
        investigation_id="inv-1", observed_at=observed_at,
    )


def _subscription(conditions, **kwargs):
    kwargs.setdefault("owner", "web:user")
    return new_subscription(
        kwargs.pop("owner"), MINT, conditions=conditions,
        now="2026-12-05T00:00:00Z", **kwargs,
    )


# -- validation -------------------------------------------------------------

def test_conditions_require_explicit_supported_types():
    with pytest.raises(MonitoringValidationError):
        validate_conditions([])
    with pytest.raises(MonitoringValidationError):
        validate_conditions([{"type": "signal_a"}])
    with pytest.raises(MonitoringValidationError):
        validate_conditions([{"type": "price_change_pct"}])
    with pytest.raises(MonitoringValidationError):
        validate_conditions(
            [{"type": "price_change_pct", "threshold_pct": 0}]
        )
    with pytest.raises(MonitoringValidationError):
        validate_conditions(
            [{"type": "price_change_pct", "threshold_pct": 99999}]
        )
    with pytest.raises(MonitoringValidationError):
        validate_conditions([
            {"type": "price_change_pct", "threshold_pct": 50},
            {"type": "price_change_pct", "threshold_pct": 60},
        ])
    valid = validate_conditions([
        {"type": "liquidity_change_pct", "threshold_pct": 50},
        {"type": "new_pool"},
        {"type": "pool_lifecycle_change"},
    ])
    assert [c["type"] for c in valid] == [
        "liquidity_change_pct", "new_pool", "pool_lifecycle_change",
    ]
    # No universal default is invented: the threshold the caller
    # gave is the threshold stored.
    assert valid[0]["threshold_pct"] == 50.0


def test_cadence_enforced_within_system_limits():
    assert validate_cadence(DEFAULT_CADENCE_SECONDS) == 3600
    with pytest.raises(MonitoringValidationError):
        validate_cadence(MIN_CADENCE_SECONDS - 1)
    with pytest.raises(MonitoringValidationError):
        validate_cadence(MAX_CADENCE_SECONDS + 1)
    with pytest.raises(MonitoringValidationError):
        validate_cadence("hourly")


def test_cooldown_and_timezone_validated():
    assert validate_cooldown(3600) == 3600
    with pytest.raises(MonitoringValidationError):
        validate_cooldown(60)
    assert validate_timezone("UTC") == "UTC"
    assert validate_timezone("Africa/Lagos") == "Africa/Lagos"
    with pytest.raises(MonitoringValidationError):
        validate_timezone("Not/AZone")


def test_new_subscription_defaults_are_the_approved_ones():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    assert sub["state"] == "active"
    assert sub["cadence_seconds"] == 3600
    assert sub["cooldown_seconds"] == 3600
    assert sub["timezone"] == "UTC"
    assert sub["chain"] == "solana"
    assert sub["baseline_status"] == "missing"
    assert sub["next_observation_at"] == "2026-12-05T01:00:00Z"
    assert sub["consecutive_failures"] == 0


# -- baseline extraction (E34/E35) ------------------------------------------

def test_extract_observation_full_report_has_no_gaps():
    obs = _observation(_report())
    assert obs["status"] == "collected"
    assert obs["coverage"]["pools_discovered"] == [POOL]
    assert obs["coverage"]["pools_discovered_complete"] is True
    assert obs["market"][POOL]["volume_usd"] == "1000"
    assert obs["market"][POOL]["current_price_usd"] == "1.5"
    assert obs["liquidity"][POOL]["boundary_liquidity_usd"] == "500"
    assert obs["liquidity"][POOL]["classification"] == "EXACT"
    assert obs["gaps"] == []
    assert baseline_summary(obs)["status"] == "complete"


def test_extract_observation_partial_report_discloses_gaps():
    obs = _observation(_report(liquidity_pools=[]))
    assert obs["status"] == "collected"
    assert any("liquidity observation missing" in g for g in obs["gaps"])
    summary = baseline_summary(obs)
    assert summary["status"] == "partial"
    assert summary["missing"] == obs["gaps"]


def test_extract_observation_empty_report_is_not_a_baseline():
    obs = _observation({
        "mint": MINT, "identity": {}, "market": [],
        "liquidity_observations": [],
    })
    assert obs["gaps"]
    assert baseline_summary(obs)["status"] == "partial"
    assert baseline_summary(None)["status"] == "missing"
    assert baseline_summary(
        failed_observation(
            subscription_id="sub-1", owner="web:user", mint=MINT,
            error="boom",
        )
    )["status"] == "missing"


def test_failed_observation_carries_no_values():
    obs = failed_observation(
        subscription_id="sub-1", owner="web:user", mint=MINT,
        error="coingecko timeout",
    )
    assert obs["status"] == "failed"
    assert obs["market"] == {} and obs["liquidity"] == {}
    assert obs["coverage"]["pools_discovered"] == []
    assert "coingecko timeout" in obs["gaps"][0]


# -- detection (E37/E38) ------------------------------------------------------

def test_liquidity_threshold_crossing_creates_event():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="500"))
    current = _observation(
        _report(liquidity="200"), observed_at="2026-12-05T01:00:00Z",
    )
    events, incomparable = detect_events(sub, baseline, current)
    assert incomparable == []
    assert len(events) == 1
    event = events[0]
    assert event["event_type"] == "liquidity_change"
    assert event["scope"] == POOL
    assert event["baseline_observation_id"] == baseline["observation_id"]
    assert event["current_observation_id"] == current["observation_id"]
    assert event["baseline_value"] == "500"
    assert event["current_value"] == "200"
    assert event["delta"] == "-300"
    assert event["delta_pct"] == pytest.approx(-60.0)
    assert event["units"] == "USD"
    assert event["rule_version"] == MONITOR_VERSION
    assert event["dedup_key"].startswith(sub["subscription_id"])
    assert event["severity_inputs"]["direction"] == "decrease"
    assert event["severity_inputs"]["threshold_pct"] == 50.0


def test_below_threshold_creates_no_event():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="500"))
    current = _observation(_report(liquidity="400"))
    events, _ = detect_events(sub, baseline, current)
    assert events == []


def test_missing_value_is_never_compared():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="500"))
    current = _observation(_report(liquidity="500"))
    # Simulate a provider gap: the current liquidity value is gone.
    current["liquidity"][POOL]["boundary_liquidity_usd"] = None
    events, incomparable = detect_events(sub, baseline, current)
    assert events == []
    assert incomparable == []


def test_move_from_zero_baseline_fires_without_percent():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="0"))
    current = _observation(_report(liquidity="25"))
    events, _ = detect_events(sub, baseline, current)
    assert len(events) == 1
    assert events[0]["delta_pct"] is None
    assert events[0]["delta"] == "25"


def test_price_change_uses_current_pool_state():
    sub = _subscription([{"type": "price_change_pct", "threshold_pct": 50}])
    baseline = _observation(_report(price="1.5"))
    current = _observation(_report(price="3.0"))
    events, _ = detect_events(sub, baseline, current)
    assert len(events) == 1
    assert events[0]["event_type"] == "price_change"
    assert events[0]["delta_pct"] == pytest.approx(100.0)
    assert events[0]["units"] == "USD per token"


def test_volume_change_requires_the_same_window():
    sub = _subscription([{"type": "volume_change_pct", "threshold_pct": 50}])
    baseline = _observation(_report(volume="1000"))
    current = _observation(_report(volume="1600"))
    events, incomparable = detect_events(sub, baseline, current)
    assert len(events) == 1
    assert events[0]["event_type"] == "volume_change"
    assert "fixed" in (events[0]["severity_inputs"]["value_note"] or "")
    # A different window is incomparable, never a change.
    current["market"][POOL]["window_to"] = "2026-12-03T00:00:00Z"
    events, incomparable = detect_events(sub, baseline, current)
    assert events == []
    assert incomparable
    # A PARTIAL window volume is a lower bound, incomparable.
    current["market"][POOL]["window_to"] = WINDOW_TO
    current["market"][POOL]["volume_complete"] = False
    events, incomparable = detect_events(sub, baseline, current)
    assert events == []
    assert incomparable


def test_trade_count_change_same_window_revision():
    sub = _subscription(
        [{"type": "trade_count_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(trades=42))
    current = _observation(_report(trades=100))
    events, _ = detect_events(sub, baseline, current)
    assert len(events) == 1
    assert events[0]["event_type"] == "trade_count_change"
    assert events[0]["units"] == "trades"


def test_new_pool_detected_only_when_discovery_complete():
    sub = _subscription([{"type": "new_pool"}])
    baseline = _observation(_report(pools=[POOL]))
    current = _observation(_report(pools=[POOL, POOL2]))
    events, _ = detect_events(sub, baseline, current)
    assert len(events) == 1
    assert events[0]["event_type"] == "new_pool"
    assert events[0]["scope"] == POOL2
    assert events[0]["current_value"] == POOL2
    # Incomplete current discovery: no new-pool claim.
    current["coverage"]["pools_discovered_complete"] = False
    events, incomparable = detect_events(sub, baseline, current)
    assert events == []
    assert incomparable


def test_pool_lifecycle_change_disappearance_and_classification():
    sub = _subscription([{"type": "pool_lifecycle_change"}])
    baseline = _observation(_report(pools=[POOL, POOL2]))
    current = _observation(_report(pools=[POOL]))
    events, _ = detect_events(sub, baseline, current)
    assert len(events) == 1
    assert events[0]["event_type"] == "pool_lifecycle_change"
    assert events[0]["scope"] == POOL2
    assert events[0]["baseline_value"] == "present"
    assert events[0]["current_value"] == "absent"
    current = _observation(
        _report(pools=[POOL, POOL2], classification="UNAVAILABLE")
    )
    events, _ = detect_events(sub, baseline, current)
    assert len(events) == 2
    assert {e["scope"] for e in events} == {POOL, POOL2}
    changed = next(e for e in events if e["scope"] == POOL)
    assert changed["baseline_value"] == "EXACT"
    assert changed["current_value"] == "UNAVAILABLE"


def test_failed_observation_never_creates_an_event():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50},
         {"type": "new_pool"}]
    )
    baseline = _observation(_report())
    current = failed_observation(
        subscription_id="sub-1", owner="web:user", mint=MINT,
        error="provider down",
    )
    events, incomparable = detect_events(sub, baseline, current)
    assert events == []
    assert incomparable == ["current observation failed; no comparison made"]


def test_dedup_key_identifies_the_same_change():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="500"))
    current = _observation(_report(liquidity="200"))
    first, _ = detect_events(sub, baseline, current)
    second, _ = detect_events(sub, baseline, current)
    assert first[0]["dedup_key"] == second[0]["dedup_key"]
    # A different delta is a different event.
    further = _observation(_report(liquidity="100"))
    third, _ = detect_events(sub, baseline, further)
    assert third[0]["dedup_key"] != first[0]["dedup_key"]


def test_condition_pool_scope_limits_detection():
    sub = _subscription([
        {"type": "liquidity_change_pct", "threshold_pct": 50,
         "pool": POOL2},
    ])
    baseline = _observation(
        _report(pools=[POOL, POOL2], liquidity="500")
    )
    current = _observation(
        _report(pools=[POOL, POOL2], liquidity="200")
    )
    events, _ = detect_events(sub, baseline, current)
    assert len(events) == 1
    assert events[0]["scope"] == POOL2


# -- notification composition -------------------------------------------------

def test_describe_event_and_notification_are_evidence_led():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="500"))
    current = _observation(_report(liquidity="200"))
    event, _ = detect_events(sub, baseline, current)
    event = event[0]
    text = describe_event(event)
    assert "60.00%" in text and "500" in text and "200" in text
    alert = compose_notification(
        event,
        investigation_result={
            "summary": "Token investigation for mint So11111111111111111111111111111111111111112.",
            "unknowns": ["liquidity classification unchanged"],
        },
    )
    assert alert["trigger"] == "liquidity_change"
    assert "500" in alert["detail"] and "200" in alert["detail"]
    assert baseline["observation_id"] in alert["detail"]
    assert current["observation_id"] in alert["detail"]
    assert "re-investigated the token on its own" in alert["detail"]
    assert "Main blind spot: Liquidity classification unchanged." in (
        alert["detail"]
    )
    assert "Token investigation for mint" not in alert["detail"]
    assert alert["mint"] == MINT


def test_compose_notification_refuses_forbidden_trigger():
    event = {
        "event_type": "M4", "mint": MINT,
        "baseline_observation_id": "b", "current_observation_id": "c",
        "detected_at": "2026-12-05T01:00:00Z",
        "severity_inputs": {},
    }
    with pytest.raises(ValueError):
        compose_notification(event)


# -- R5 readability coverage --------------------------------------------------

def test_compose_notification_carries_follow_up_conclusion():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="500"))
    current = _observation(_report(liquidity="200"))
    event, _ = detect_events(sub, baseline, current)
    event = event[0]
    alert = compose_notification(
        event,
        investigation_result={
            "summary": "Token investigation for mint "
            "So11111111111111111111111111111111111111112.",
            "unknowns": [],
            "conclusion": {
                "assessment": "Inconclusive",
                "stance": (
                    "insufficient information to make a reliable "
                    "assessment"
                ),
                "summary": "Assessment: Inconclusive. ...",
            },
        },
    )
    # Only assessment + stance travel in the alert record; the full
    # conclusion stays on the investigation report.
    assert alert["follow_up_conclusion"] == {
        "assessment": "Inconclusive",
        "stance": (
            "insufficient information to make a reliable assessment"
        ),
    }


def test_compose_notification_without_conclusion_has_no_follow_up_key():
    sub = _subscription(
        [{"type": "liquidity_change_pct", "threshold_pct": 50}]
    )
    baseline = _observation(_report(liquidity="500"))
    current = _observation(_report(liquidity="200"))
    event, _ = detect_events(sub, baseline, current)
    event = event[0]
    alert = compose_notification(
        event,
        investigation_result={"summary": "Follow-up ran.", "unknowns": []},
    )
    assert "follow_up_conclusion" not in alert


def test_live_price_alert_copy_is_plain_and_rounded():
    # Regression: 13 Dec 2026 live JOB alert pasted by the founder
    # carried full-precision prices, MEDIUM/Engine-verdict summary
    # dump, the same blind spot three times, and internal rule
    # syntax. The alert must read beginner-first instead.
    from backend.telegram.formatter import format_alert

    event = {
        "event_type": "price_change",
        "mint": "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump",
        "scope": "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8",
        "baseline_value": "0.0016946404292565533774360144361511387612515672298736638303118745",
        "current_value": "0.0017062261701911858296990616521663219989241318426636695537071299",
        "delta": "0.0000115857409346324522625876388488612384884321144363361692432554254",
        "delta_pct": 0.68,
        "units": "USD per token",
        "baseline_observation_id": "878577310ae34c1eac1fa0326702438c",
        "current_observation_id": "2ba5fcdbf7764499903294ed40337efd",
        "detected_at": "2026-12-13T21:56:41Z",
        "investigation_id": "60789b02591a4314a39c7aa2028e11df",
        "rule": "price_change_pct threshold_pct=0.1 (rule ws5-1)",
        "severity_inputs": {"threshold_pct": 0.1},
    }
    blind = (
        "Pools listed in the market overview differ from pools "
        "with liquidity observations"
    )
    alert = compose_notification(
        event,
        investigation_result={
            "summary": (
                "Token investigation for mint "
                "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump. "
                "Identity: DogWifJob (JOB), confidence MEDIUM. "
                "Engine verdict: Checks run as described below. "
                f"Conflicts: {blind}. Unknowns: conflict: {blind}."
            ),
            "unknowns": [f"conflict: {blind}", blind, blind + "."],
            "conclusion": {
                "assessment": "Inconclusive",
                "stance": (
                    "insufficient information to make a reliable "
                    "assessment"
                ),
            },
        },
    )
    text = format_alert(alert, "https://x.test")
    assert "Price moved +0.68% — past your 0.1% watch rule" in text
    assert "rose 0.68%, from $0.001695 per token to $0.001706 per token" in text
    assert "What Tailproof found next: Inconclusive" in text
    assert text.count(blind) == 1
    assert "Main blind spot:" in text
    assert "878577310ae34c1eac1fa0326702438c" in text
    assert "/investigations/60789b02591a4314a39c7aa2028e11df" in text
    assert "It never trades for you" in text
    for jargon in (
        "MEDIUM", "Engine verdict", "threshold_pct", "ws5-1",
        "deterministic condition", "Monitor event:", "price_change for",
        "0.00169464042925655337",
    ):
        assert jargon not in text
