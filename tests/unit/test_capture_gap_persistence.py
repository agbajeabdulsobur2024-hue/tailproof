"""Tests for durable capture-gap tracking and recovery/replay.

Proves the capture-gap fix (4 Dec 2026): sessions, gaps and the
pending gap are persisted incrementally, so SIGTERM / SIGINT /
SIGKILL leave an accurate gap record; a restart into the same
out-dir reconciles unfinished sessions; the dedupe set is bounded;
and the recovery path (reconstruction + bounded backfill planning
and execution) is honest about what it can and cannot recover.

SYNTHETIC fixtures + fake transports only. No live network calls.
The signal/crash tests run the capture in a real separate process
via ``_capture_signal_driver.py`` and signal it for real.
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tailproof.capture.recovery import (
    backfill_gap,
    plan_backfill,
    reconstruct_gaps_from_events,
)
from tailproof.capture.websocket_logs import (
    DEFAULT_MAX_SEEN_PER_PROGRAM,
    TIER1_PROGRAMS,
    DurableGapStore,
    EventStore,
    GapTracker,
    LogsSubscribeClient,
    Notification,
    WebSocketError,
    run_capture,
)

DRIVER = Path(__file__).with_name("_capture_signal_driver.py")


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _note(slot: int, sig: str, program: str = "raydium_amm_v4",
           session: str = "s1", received_at: str = "2026-12-04T04:00:00Z",
           provenance: str = "live") -> Notification:
    return Notification(
        slot=slot, signature=sig, program_id=TIER1_PROGRAMS[program],
        program_name=program, subscription_id=7, session_id=session,
        received_at=_dt(received_at), provenance=provenance,
    )


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# DurableGapStore
# ---------------------------------------------------------------------------


def test_durable_store_round_trip(tmp_path):
    store = DurableGapStore(tmp_path)
    sessions = [{"session_id": "s1", "started_at": "2026-12-04T04:00:00Z",
                 "ended_at": "2026-12-04T04:01:00Z"}]
    store.write_sessions(sessions)
    store.append_gap({"ended_session_id": "s1", "reason": "connection dropped"})
    store.write_pending_gap({"ended_session_id": "s1", "resumed_at": None})
    assert store.load_sessions() == sessions
    assert store.load_gaps() == [{"ended_session_id": "s1", "reason": "connection dropped"}]
    assert store.load_pending_gap() == {"ended_session_id": "s1", "resumed_at": None}
    store.write_pending_gap(None)
    assert store.load_pending_gap() is None
    assert not (tmp_path / "pending_gap.json").exists()


def test_durable_store_tolerates_corrupt_lines(tmp_path):
    (tmp_path / "sessions.jsonl").write_text(
        '{"session_id": "s1"}\nnot json\n{"session_id": "s2"}\n')
    (tmp_path / "gaps.jsonl").write_text('{"a": 1}\n[broken\n')
    store = DurableGapStore(tmp_path)
    assert [s["session_id"] for s in store.load_sessions()] == ["s1", "s2"]
    assert store.load_gaps() == [{"a": 1}]
    assert store.load_summary() is None


def test_durable_store_atomic_write_leaves_no_temp(tmp_path):
    store = DurableGapStore(tmp_path)
    store.write_summary({"a": 1})
    assert json.loads((tmp_path / "summary.json").read_text()) == {"a": 1}
    assert not list(tmp_path.glob("*.tmp"))


# ---------------------------------------------------------------------------
# GapTracker persistence + reload
# ---------------------------------------------------------------------------


def test_gap_tracker_persists_sessions_and_gaps_incrementally(tmp_path):
    store = DurableGapStore(tmp_path)
    g = GapTracker(store=store)
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(100, "a", session="s1"))
    # Session record is on disk BEFORE the session ends.
    sessions = store.load_sessions()
    assert len(sessions) == 1 and sessions[0]["ended_at"] is None
    g.session_ended("s1", "connection dropped", _dt("2026-12-04T04:02:00Z"))
    # Pending gap is on disk before any new session starts.
    assert store.load_pending_gap() is not None
    assert store.load_pending_gap()["ended_session_id"] == "s1"
    g.session_started("s2", _dt("2026-12-04T04:02:30Z"))
    g.note_notification(_note(130, "b", session="s2"))
    # Gap finalised AND appended to gaps.jsonl immediately.
    assert len(store.load_gaps()) == 1
    assert store.load_gaps()[0]["first_slot_after"] == 130
    assert store.load_pending_gap() is None
    assert json.loads((tmp_path / "gaps.json").read_text())[0]["downtime_seconds"] == 30.0


def test_gap_tracker_reload_restores_state_and_finalises_pending(tmp_path):
    store = DurableGapStore(tmp_path)
    g = GapTracker(store=store)
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(100, "a", session="s1"))
    g.session_ended("s1", "connection dropped", _dt("2026-12-04T04:02:00Z"))
    # Simulate a process restart: fresh tracker over the same store.
    g2 = GapTracker(store=DurableGapStore(tmp_path))
    assert g2.reconciliation["sessions_loaded"] == 1
    assert g2.report()["pending_gap"] is not None
    g2.session_started("s2", _dt("2026-12-04T04:02:30Z"))
    g2.note_notification(_note(130, "b", session="s2"))
    rep = g2.report()
    assert len(rep["gaps"]) == 1
    assert rep["gaps"][0]["last_slot_before"] == 100
    assert rep["gaps"][0]["first_slot_after"] == 130
    assert rep["max_slot"] == 130


def test_gap_tracker_reconciles_unfinished_session(tmp_path):
    store = DurableGapStore(tmp_path)
    events = EventStore(tmp_path)
    g = GapTracker(store=store)
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    note = _note(100, "a", session="s1", received_at="2026-12-04T04:00:30Z")
    events.add(note)  # as run_capture does: events are append-written
    g.note_notification(note)
    # Process dies mid-session: no session_ended, no summary flush
    # of the session end. Only the session start + events are on disk.
    g2 = GapTracker(store=DurableGapStore(tmp_path))
    assert g2.reconciliation["sessions_reconciled"] == 1
    assert g2.reconciliation["reconciled_session_ids"] == ["s1"]
    sessions = store.load_sessions()
    assert sessions[0]["ended_at"] == "2026-12-04T04:00:30Z"  # last event
    assert sessions[0]["reconciled"] is True
    assert sessions[0]["ended_at_source"] == "last_event_received_at"
    pending = store.load_pending_gap()
    assert pending is not None
    assert pending["reconciled"] is True
    # The reconciled gap finalises on the next session's first event.
    g2.session_started("s2", _dt("2026-12-04T04:05:00Z"))
    g2.note_notification(_note(200, "b", session="s2"))
    gap = g2.report()["gaps"][0]
    assert gap["reconciled"] is True
    assert "without clean shutdown" in gap["reason"]
    assert gap["last_slot_before"] == 100
    assert gap["first_slot_after"] == 200


def test_gap_tracker_clean_stop_gap_finalises_on_next_run(tmp_path):
    # A clean stop leaves a pending gap; the inter-run downtime is
    # unobserved time and is recorded honestly on the next run.
    store = DurableGapStore(tmp_path)
    g = GapTracker(store=store)
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(100, "a", session="s1"))
    g.session_ended("s1", "stopped", _dt("2026-12-04T04:01:00Z"))
    g.close_pending_gap_without_notification(_dt("2026-12-04T04:01:00Z"))
    assert g.report()["gaps"] == []  # not finalised: no resume yet
    g2 = GapTracker(store=DurableGapStore(tmp_path))
    g2.session_started("s2", _dt("2026-12-04T05:00:00Z"))
    g2.note_notification(_note(500, "b", session="s2"))
    gap = g2.report()["gaps"][0]
    assert gap["reason"] == "stopped"
    assert gap["downtime_seconds"] == 3540.0  # 04:01 -> 05:00
    assert gap["first_slot_after"] == 500


def test_gap_tracker_without_store_is_unchanged(tmp_path):
    g = GapTracker()
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(100, "a", session="s1"))
    g.session_ended("s1", "connection dropped", _dt("2026-12-04T04:02:00Z"))
    assert g.report()["pending_gap"] is not None
    assert not (tmp_path / "sessions.jsonl").exists()


# ---------------------------------------------------------------------------
# EventStore bounded dedupe
# ---------------------------------------------------------------------------


def test_event_store_dedupe_bound_evicts_oldest_and_counts(tmp_path):
    store = EventStore(tmp_path, max_seen_per_program=3)
    for i in range(5):
        assert store.add(_note(100 + i, f"sig{i}")) == "stored"
    assert store.evicted == 2
    assert store.stats() == {"stored": 5, "duplicates": 0}
    # The two oldest keys were evicted: a replay re-stores (counted
    # as stored, not as a duplicate) — the documented trade-off.
    assert store.add(_note(100, "sig0")) == "stored"
    assert store.evicted == 3
    # Recent keys still dedupe.
    assert store.add(_note(104, "sig4")) == "duplicate"


def test_event_store_reload_keeps_most_recent_keys(tmp_path):
    store = EventStore(tmp_path, max_seen_per_program=3)
    for i in range(5):
        store.add(_note(100 + i, f"sig{i}"))
    store2 = EventStore(tmp_path, max_seen_per_program=3)
    # Loading 5 keys past a cap of 3 evicted 2 (sig0, sig1).
    assert store2.evicted == 2
    assert store2.add(_note(104, "sig4")) == "duplicate"
    assert store2.add(_note(102, "sig2")) == "duplicate"
    assert store2.add(_note(100, "sig0")) == "stored"  # evicted on load
    assert store2.evicted == 3


def test_event_store_default_cap_is_large():
    assert DEFAULT_MAX_SEEN_PER_PROGRAM == 250_000


# ---------------------------------------------------------------------------
# run_capture: accumulation across runs + periodic flush
# ---------------------------------------------------------------------------


class FakeWS:
    """Fake StdlibWebSocket: replays scripted messages, then idles."""

    def __init__(self, script):
        self.script = list(script)
        self.sent: list[str] = []
        self.connected = False

    def connect(self):
        self.connected = True

    def send_text(self, text: str):
        self.sent.append(text)

    def recv_message(self, timeout=None):
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        time.sleep(0.01)
        return None

    def close(self):
        self.connected = False


def _sub_confirm(rid: int, sub_id: int) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": rid, "result": sub_id})


def _logs_msg(sub_id: int, slot: int, sig: str) -> str:
    return json.dumps({
        "jsonrpc": "2.0", "method": "logsNotification",
        "params": {"result": {"context": {"slot": slot},
                              "value": {"signature": sig, "err": None,
                                        "logs": ["a"]}},
                   "subscription": sub_id},
    })


def test_run_capture_accumulates_across_runs(tmp_path):
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg(11, 500, "sigA"), WebSocketError("drop")])
    ws2 = FakeWS([_sub_confirm(3, 21), _sub_confirm(4, 22),
                  _logs_msg(21, 520, "sigB")])
    conns = iter([ws1, ws2])
    s1 = run_capture(tmp_path, duration_seconds=2, ws_url="wss://fake.invalid",
                     ws_factory=lambda url: next(conns), max_reconnects=1)
    assert s1["stored"] == 2 and len(s1["gaps"]["gaps"]) == 1
    # Second run into the SAME out-dir: sessions accumulate and the
    # clean-stop -> restart interval is recorded as a gap.
    ws3 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg(11, 600, "sigC")])
    s2 = run_capture(tmp_path, duration_seconds=2, ws_url="wss://fake.invalid",
                     ws_factory=lambda url: ws3, max_reconnects=0)
    assert s2["gaps"]["sessions"] == 3
    assert len(s2["gaps"]["gaps"]) == 2
    assert s2["gaps"]["gaps"][1]["reason"] == "stopped"
    assert s2["gaps"]["gaps"][1]["first_slot_after"] == 600
    assert s2["stored"] == 3
    assert len(_read_jsonl(tmp_path / "gaps.jsonl")) == 2


class TimedFakeWS(FakeWS):
    """FakeWS that yields messages at scheduled wall-clock times."""

    def __init__(self, schedule):
        # schedule: list of (delay_seconds_from_start, message)
        super().__init__([])
        self.schedule = list(schedule)
        self.started = time.monotonic()

    def recv_message(self, timeout=None):
        now = time.monotonic() - self.started
        if self.schedule and now >= self.schedule[0][0]:
            return self.schedule.pop(0)[1]
        time.sleep(0.01)
        return None


def test_run_capture_periodic_summary_flush(tmp_path):
    ws = TimedFakeWS([
        (0.0, _sub_confirm(1, 11)), (0.0, _sub_confirm(2, 12)),
        (0.3, _logs_msg(11, 500, "sigA")),
        (0.6, _logs_msg(11, 501, "sigB")),
    ])
    result: dict = {}
    t = threading.Thread(
        target=lambda: result.update(run_capture(
            tmp_path, duration_seconds=2.0, ws_url="wss://fake.invalid",
            ws_factory=lambda url: ws, max_reconnects=0,
            summary_flush_seconds=0.2)),
        daemon=True)
    t.start()
    deadline = time.time() + 10
    mid_run = None
    while time.time() < deadline:
        summary_path = tmp_path / "summary.json"
        if summary_path.exists():
            mid_run = json.loads(summary_path.read_text())
            if mid_run["stored"] >= 1 and t.is_alive():
                break
        time.sleep(0.05)
    t.join(timeout=10)
    assert mid_run is not None, "summary.json was never flushed mid-run"
    assert mid_run["stored"] >= 1
    assert result["stored"] == 2


# ---------------------------------------------------------------------------
# Signal / crash tests (real separate processes)
# ---------------------------------------------------------------------------


def _wait_for_lines(path: Path, n: int, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists() and len(
                path.read_text(encoding="utf-8").splitlines()) >= n:
            return
        time.sleep(0.1)
    raise AssertionError(f"{path} did not reach {n} lines in {timeout}s")


def _start_driver(tmp_path, start_slot, count, duration="None", flush="0.5"):
    return subprocess.Popen(
        [sys.executable, str(DRIVER), str(tmp_path), str(start_slot),
         str(count), duration, flush],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


def test_sigterm_writes_summary_and_exits_cleanly(tmp_path):
    proc = _start_driver(tmp_path, 500, 10)
    try:
        _wait_for_lines(tmp_path / "raydium_amm_v4.jsonl", 10)
        proc.send_signal(signal.SIGTERM)
        out, err = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["stored"] == 10
    assert summary["interrupted"] is True
    assert summary["interrupt_signal"] == signal.SIGTERM
    assert summary["durable_gap_tracking"] is True
    sessions = _read_jsonl(tmp_path / "sessions.jsonl")
    assert len(sessions) == 1
    assert sessions[0]["ended_at"] is not None
    assert sessions[0]["reason"] == "stopped"
    assert (tmp_path / "gaps.json").exists()
    assert json.loads(out)["stored"] == 10


def test_sigint_ctrl_c_writes_summary_and_exits_cleanly(tmp_path):
    proc = _start_driver(tmp_path, 500, 10)
    try:
        _wait_for_lines(tmp_path / "raydium_amm_v4.jsonl", 10)
        proc.send_signal(signal.SIGINT)
        out, err = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["stored"] == 10
    assert summary["interrupted"] is True
    assert summary["interrupt_signal"] == signal.SIGINT


def test_sigkill_then_restart_reconciles_death_gap(tmp_path):
    proc = _start_driver(tmp_path, 500, 10)
    try:
        _wait_for_lines(tmp_path / "raydium_amm_v4.jsonl", 10)
        # Let the 0.5 s periodic flush fire, so a summary exists
        # mid-run before the kill (the restart path also covers the
        # no-summary case via the event-file scan fallback).
        time.sleep(0.7)
        proc.kill()  # SIGKILL: no handler can run
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == -signal.SIGKILL
    # Durable state WITHOUT any restart: session unfinished, events
    # intact, summary current as of the last periodic flush.
    sessions = _read_jsonl(tmp_path / "sessions.jsonl")
    assert len(sessions) == 1 and sessions[0]["ended_at"] is None
    dead_session_id = sessions[0]["session_id"]
    assert not (tmp_path / "pending_gap.json").exists()
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["stored"] == 10
    # Restart into the same out-dir: one more event, clean stop.
    proc2 = _start_driver(tmp_path, 900, 1, duration="2", flush="0.5")
    out2, _ = proc2.communicate(timeout=20)
    assert proc2.returncode == 0
    summary2 = json.loads((tmp_path / "summary.json").read_text())
    assert summary2["reconciliation"]["sessions_reconciled"] == 1
    assert summary2["reconciliation"]["reconciled_session_ids"] == [dead_session_id]
    gaps = json.loads((tmp_path / "gaps.json").read_text())
    assert len(gaps) == 1
    assert gaps[0]["reconciled"] is True
    assert "without clean shutdown" in gaps[0]["reason"]
    assert gaps[0]["last_slot_before"] == 509
    assert gaps[0]["first_slot_after"] == 900
    sessions2 = _read_jsonl(tmp_path / "sessions.jsonl")
    assert len(sessions2) == 2
    assert sessions2[0]["reconciled"] is True
    assert sessions2[0]["ended_at_source"] == "last_event_received_at"


# ---------------------------------------------------------------------------
# Recovery: reconstruction
# ---------------------------------------------------------------------------


def _write_event(path: Path, slot: int, sig: str, received_at: str):
    rec = _note(slot, sig, received_at=received_at).to_dict()
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


def test_reconstruct_finds_receipt_time_jump(tmp_path):
    events = tmp_path / "raydium_amm_v4.jsonl"
    _write_event(events, 100, "a", "2026-12-04T04:00:00Z")
    _write_event(events, 101, "b", "2026-12-04T04:00:10Z")
    _write_event(events, 500, "c", "2026-12-04T04:10:00Z")  # 590 s jump
    _write_event(events, 501, "d", "2026-12-04T04:10:05Z")
    gaps = reconstruct_gaps_from_events(tmp_path, idle_threshold_seconds=120.0)
    assert len(gaps) == 1
    gap = gaps[0]
    assert gap["kind"] == "reconstructed_from_event_files"
    assert gap["last_slot_before"] == 101
    assert gap["first_slot_after"] == 500
    assert gap["downtime_seconds"] == 590.0
    assert gap["coverage"] == "unknown count, unrecoverable"
    assert "approximate" in gap["reason"]


def test_reconstruct_skips_windows_already_on_record(tmp_path):
    events = tmp_path / "raydium_amm_v4.jsonl"
    _write_event(events, 100, "a", "2026-12-04T04:00:00Z")
    _write_event(events, 500, "b", "2026-12-04T04:10:00Z")
    (tmp_path / "gaps.jsonl").write_text(json.dumps({
        "ended_session_id": "s1",
        "ended_at": "2026-12-04T03:59:00Z",
        "resumed_at": "2026-12-04T04:11:00Z",
        "downtime_seconds": 720.0,
        "last_slot_before": 99,
        "first_slot_after": 501,
        "reason": "connection dropped",
    }) + "\n")
    assert reconstruct_gaps_from_events(tmp_path) == []


def test_reconstruct_ignores_small_jumps_and_empty_dirs(tmp_path):
    events = tmp_path / "raydium_amm_v4.jsonl"
    _write_event(events, 100, "a", "2026-12-04T04:00:00Z")
    _write_event(events, 101, "b", "2026-12-04T04:00:30Z")
    assert reconstruct_gaps_from_events(tmp_path) == []
    assert reconstruct_gaps_from_events(tmp_path / "missing") == []


# ---------------------------------------------------------------------------
# Recovery: backfill planning
# ---------------------------------------------------------------------------


def test_plan_backfill_small_gap_feasible():
    plan = plan_backfill({"last_slot_before": 100, "first_slot_after": 150})
    assert plan["feasible"] is True
    assert plan["slots_to_fetch"] == 49
    assert plan["estimated_calls"] == 49
    assert plan["estimated_seconds"] == pytest.approx(24.5)


def test_plan_backfill_adjacent_slots_nothing_to_fetch():
    plan = plan_backfill({"last_slot_before": 100, "first_slot_after": 101})
    assert plan["feasible"] is True
    assert plan["slots_to_fetch"] == 0


def test_plan_backfill_large_gap_unrecoverable():
    plan = plan_backfill({"last_slot_before": 100, "first_slot_after": 10_100})
    assert plan["feasible"] is False
    assert plan["slots_to_fetch"] == 9999
    assert "unrecoverable" in plan["reason"]


def test_plan_backfill_unknown_bounds_unrecoverable():
    plan = plan_backfill({"last_slot_before": None, "first_slot_after": 500})
    assert plan["feasible"] is False
    assert plan["slots_to_fetch"] is None


# ---------------------------------------------------------------------------
# Recovery: backfill execution with a fixture transport
# ---------------------------------------------------------------------------

PUMPSWAP_ID = TIER1_PROGRAMS["pumpswap"]
RAYDIUM_ID = TIER1_PROGRAMS["raydium_amm_v4"]


def _fixture_block(slot: int, txs: list) -> dict:
    return {"blockTime": 1_700_000_000 + slot, "transactions": txs}


def _fixture_tx(sig: str, program_ids: list, logs: list, err=None) -> dict:
    return {
        "transaction": {
            "signatures": [sig],
            "message": {"accountKeys": ["11111111111111111111111111111111"]
                        + program_ids},
        },
        "meta": {"err": err, "logMessages": logs},
    }


def test_backfill_gap_recovers_creations_and_marks_provenance(tmp_path):
    store = EventStore(tmp_path)
    blocks = {
        101: _fixture_block(101, [
            _fixture_tx("recA", [PUMPSWAP_ID], [
                "Program pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA invoke [1]",
                "Program log: Instruction: CreatePool",
            ]),
            _fixture_tx("recB", [RAYDIUM_ID], ["Program log: ray_log: AAAA"]),
        ]),
        102: None,  # skipped slot: recorded, never as empty
        103: _fixture_block(103, [
            _fixture_tx("recC", [PUMPSWAP_ID], ["Program log: Instruction: Buy"]),
        ]),
    }

    def fetch_block(slot):
        return blocks[slot]

    gap = {"last_slot_before": 100, "first_slot_after": 104}
    report = backfill_gap(gap, fetch_block, store, rate_per_second=1000.0)
    assert report["status"] == "complete"
    assert report["slots_fetched"] == 2
    assert report["slots_skipped"] == [102]
    assert report["slots_failed"] == []
    assert report["transactions_scanned"] == 3
    assert report["candidates_found"] == 3
    assert report["stored"] == 3
    lines = _read_jsonl(tmp_path / "pumpswap.jsonl")
    assert len(lines) == 2  # recA + recC (recB is Raydium)
    assert all(r["provenance"] == "backfilled" for r in lines)
    assert lines[0]["creation_kind"] == "create_pool"
    assert lines[0]["slot"] == 101
    assert lines[0]["block_time"] == 1_700_000_000 + 101
    ray_lines = _read_jsonl(tmp_path / "raydium_amm_v4.jsonl")
    assert len(ray_lines) == 1
    assert ray_lines[0]["creation_kind"] is None  # mention, not a creation


def test_backfill_gap_dedupes_already_live_events(tmp_path):
    store = EventStore(tmp_path)
    store.add(_note(101, "recA", program="pumpswap"))  # captured live

    def fetch_block(slot):
        return _fixture_block(slot, [
            _fixture_tx("recA", [PUMPSWAP_ID], [
                "Program log: Instruction: CreatePool"]),
        ])

    report = backfill_gap({"last_slot_before": 100, "first_slot_after": 102},
                          fetch_block, store, rate_per_second=1000.0)
    assert report["stored"] == 0
    assert report["duplicates"] == 1
    assert len(_read_jsonl(tmp_path / "pumpswap.jsonl")) == 1


def test_backfill_gap_records_fetch_failures_and_continues(tmp_path):
    store = EventStore(tmp_path)

    def fetch_block(slot):
        if slot == 101:
            raise RuntimeError("public RPC 429")
        return _fixture_block(slot, [])

    report = backfill_gap({"last_slot_before": 100, "first_slot_after": 103},
                          fetch_block, store, rate_per_second=1000.0)
    assert report["status"] == "complete"
    assert len(report["slots_failed"]) == 1
    assert report["slots_failed"][0]["slot"] == 101
    assert report["slots_fetched"] == 1


def test_backfill_gap_refuses_infeasible_plan(tmp_path):
    store = EventStore(tmp_path)
    calls: list[int] = []

    def fetch_block(slot):
        calls.append(slot)
        return _fixture_block(slot, [])

    report = backfill_gap({"last_slot_before": 100, "first_slot_after": 10_100},
                          fetch_block, store, rate_per_second=1000.0)
    assert report["status"] == "not_attempted"
    assert calls == []  # nothing fetched for an infeasible gap
