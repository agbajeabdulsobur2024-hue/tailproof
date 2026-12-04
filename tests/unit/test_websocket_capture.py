"""Unit tests for the public WebSocket logsSubscribe capture.

SYNTHETIC fixtures + fake transports only. These prove the code
runs — gap detection, dedupe, reconnection handling, and the stdlib
WebSocket framing against a loopback server. They are NOT historical
validation and they make NO live network calls (the smoke test is a
separate, manual, time-boxed run — see docs).
"""

from __future__ import annotations

import json
import socket
import struct
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tailproof.capture.websocket_logs import (
    CREATION_LOG_MARKERS,
    PUBLIC_WS_URL,
    TIER1_PROGRAMS,
    EventStore,
    GapTracker,
    LogsSubscribeClient,
    Notification,
    StdlibWebSocket,
    WebSocketError,
    classify_creation,
    parse_logs_notification,
    run_capture,
)


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _note(slot: int, sig: str, program: str = "raydium_amm_v4",
           session: str = "s1") -> Notification:
    return Notification(
        slot=slot, signature=sig, program_id=TIER1_PROGRAMS[program],
        program_name=program, subscription_id=7, session_id=session,
        received_at=_dt("2026-12-04T04:00:00Z"),
    )


def _logs_msg(sub_id: int, slot: int, sig: str, err=None) -> str:
    return json.dumps({
        "jsonrpc": "2.0",
        "method": "logsNotification",
        "params": {
            "result": {
                "context": {"slot": slot},
                "value": {"signature": sig, "err": err, "logs": ["a", "b"]},
            },
            "subscription": sub_id,
        },
    })


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_parse_logs_notification_ok():
    msg = json.loads(_logs_msg(7, 400_000_001, "sigAAA"))
    note = parse_logs_notification(msg, TIER1_PROGRAMS["raydium_amm_v4"],
                                   "raydium_amm_v4", 7, "sess-1")
    assert note is not None
    assert (note.slot, note.signature) == (400_000_001, "sigAAA")
    assert note.log_count == 2
    assert note.err is None
    assert note.key() == ("sigAAA", 400_000_001)


def test_parse_logs_notification_errored_tx_still_returned():
    msg = json.loads(_logs_msg(7, 400_000_002, "sigBBB", err={"InstructionError": [0, "Custom"]}))
    note = parse_logs_notification(msg, TIER1_PROGRAMS["pumpswap"],
                                   "pumpswap", 7, "sess-1")
    assert note is not None
    assert note.err == {"InstructionError": [0, "Custom"]}


def test_parse_ignores_non_notification_and_malformed():
    assert parse_logs_notification({"jsonrpc": "2.0", "id": 1, "result": 7},
                                   "x", "raydium_amm_v4", 7, "s") is None
    assert parse_logs_notification(
        {"method": "logsNotification", "params": {"result": {"context": {}, "value": {}}}},
        "x", "raydium_amm_v4", 7, "s") is None
    assert parse_logs_notification(
        {"method": "logsNotification",
         "params": {"result": {"context": {"slot": "not-an-int"},
                                "value": {"signature": "sig"}}}},
        "x", "raydium_amm_v4", 7, "s") is None


# ---------------------------------------------------------------------------
# EventStore dedupe
# ---------------------------------------------------------------------------


def test_event_store_dedupes_by_signature_and_slot(tmp_path):
    store = EventStore(tmp_path)
    assert store.add(_note(100, "sig1")) == "stored"
    assert store.add(_note(100, "sig1")) == "duplicate"  # exact replay
    assert store.add(_note(101, "sig1")) == "stored"     # same sig, new slot
    assert store.add(_note(100, "sig2")) == "stored"
    assert store.stats() == {"stored": 3, "duplicates": 1}
    lines = (tmp_path / "raydium_amm_v4.jsonl").read_text().splitlines()
    assert len(lines) == 3
    rec = json.loads(lines[0])
    assert rec["slot"] == 100 and rec["signature"] == "sig1"
    assert rec["received_at"].endswith("Z") and rec["session_id"] == "s1"


def test_event_store_reload_remembers_seen_keys(tmp_path):
    store = EventStore(tmp_path)
    store.add(_note(100, "sig1"))
    store2 = EventStore(tmp_path)  # restart: reloads from JSONL
    assert store2.add(_note(100, "sig1")) == "duplicate"
    assert store2.add(_note(102, "sig1")) == "stored"


# ---------------------------------------------------------------------------
# GapTracker
# ---------------------------------------------------------------------------


def test_gap_tracker_clean_session_has_no_gap():
    g = GapTracker()
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(100, "a", session="s1"))
    g.note_notification(_note(101, "b", session="s1"))
    g.session_ended("s1", "stopped", _dt("2026-12-04T04:01:00Z"))
    assert g.report()["gaps"] == []
    assert g.report()["max_slot"] == 101


def test_gap_tracker_records_drop_and_reconnect_window():
    g = GapTracker()
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(100, "a", session="s1"))
    g.session_ended("s1", "connection dropped", _dt("2026-12-04T04:02:00Z"))
    g.session_started("s2", _dt("2026-12-04T04:02:30Z"))
    # Gap closes on the next notification with the first post-gap slot.
    g.note_notification(_note(130, "b", session="s2"))
    rep = g.report()
    assert len(rep["gaps"]) == 1
    gap = rep["gaps"][0]
    assert gap["ended_session_id"] == "s1"
    assert gap["downtime_seconds"] == 30.0
    assert gap["last_slot_before"] == 100
    assert gap["first_slot_after"] == 130
    assert gap["reason"] == "connection dropped"


def test_gap_tracker_open_ended_gap_when_no_notification_after_reconnect():
    g = GapTracker()
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(100, "a", session="s1"))
    g.session_ended("s1", "connection dropped", _dt("2026-12-04T04:01:00Z"))
    g.session_started("s2", _dt("2026-12-04T04:01:10Z"))
    g.close_pending_gap_without_notification(_dt("2026-12-04T04:01:10Z"))
    gap = g.report()["gaps"][0]
    assert gap["first_slot_after"] is None
    assert gap["downtime_seconds"] == 10.0


def test_gap_tracker_counts_slot_regressions():
    g = GapTracker()
    g.session_started("s1", _dt("2026-12-04T04:00:00Z"))
    g.note_notification(_note(200, "a", session="s1"))
    g.note_notification(_note(199, "b", session="s1"))  # out-of-order / replay
    assert g.report()["slot_regressions"] == 1


# ---------------------------------------------------------------------------
# Client: reconnection + duplicate handling via fake transport
# ---------------------------------------------------------------------------


class FakeWS:
    """Fake StdlibWebSocket: replays scripted messages, then drops."""

    def __init__(self, script: list):
        self.script = list(script)
        self.sent: list[str] = []
        self.connected = False
        self.drop_after = None  # number of recv_message calls before raising

    def connect(self):
        self.connected = True

    def send_text(self, text: str):
        self.sent.append(text)

    def recv_message(self, timeout=None):
        if self.drop_after is not None:
            self.drop_after -= 1
            if self.drop_after < 0:
                raise WebSocketError("fake drop")
        if not self.script:
            time.sleep(0.01)
            return None
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.connected = False


def _sub_confirm(rid: int, sub_id: int) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": rid, "result": sub_id})


def test_client_reconnects_and_resubscribes_after_drop():
    # Connection 1: subscribes (rids 1,2), gets 1 notification, drops.
    # Connection 2: subscribes again (rids 3,4), gets 1 notification.
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg(11, 500, "sigA"), WebSocketError("drop")])
    ws2 = FakeWS([_sub_confirm(3, 21), _sub_confirm(4, 22),
                  _logs_msg(21, 520, "sigB")])
    conns = iter([ws1, ws2])
    received: list[Notification] = []
    gaps = GapTracker()
    client = LogsSubscribeClient(
        ws_url="wss://fake.invalid", gap_tracker=gaps,
        ws_factory=lambda url: next(conns),
        max_reconnects=1, base_backoff_seconds=0.0, max_backoff_seconds=0.0,
    )
    stats = client.run(received.append, duration_seconds=2)
    assert [n.signature for n in received] == ["sigA", "sigB"]
    assert stats.sessions_started == 2
    assert stats.reconnects == 1
    # Both connections (re)subscribed to both programs.
    assert len(json.loads(ws1.sent[0])["params"][0]["mentions"]) == 1
    assert len(ws1.sent) == 2 and len(ws2.sent) == 2
    assert gaps.report()["sessions"] == 2
    # Gap recorded: last slot 500 before drop, first slot 520 after.
    assert len(gaps.report()["gaps"]) == 1
    assert gaps.report()["gaps"][0]["last_slot_before"] == 500
    assert gaps.report()["gaps"][0]["first_slot_after"] == 520
    # Distinct session ids across the drop.
    assert received[0].session_id != received[1].session_id


def test_client_dedupes_replayed_notification_after_resubscribe(tmp_path):
    # After reconnect the server replays sigA (already seen). The
    # store must keep one copy and count the duplicate.
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg(11, 500, "sigA"), WebSocketError("drop")])
    ws2 = FakeWS([_sub_confirm(3, 21), _sub_confirm(4, 22),
                  _logs_msg(21, 500, "sigA"),  # replay of the same tx
                  _logs_msg(21, 501, "sigC")])
    conns = iter([ws1, ws2])
    store = EventStore(tmp_path)
    gaps = GapTracker()
    client = LogsSubscribeClient(
        ws_url="wss://fake.invalid", gap_tracker=gaps,
        ws_factory=lambda url: next(conns),
        max_reconnects=1, base_backoff_seconds=0.0, max_backoff_seconds=0.0,
    )
    client.run(lambda n: store.add(n), duration_seconds=2)
    assert store.stats() == {"stored": 2, "duplicates": 1}


def test_run_capture_writes_summary_and_gap_files(tmp_path):
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg(11, 500, "sigA"), WebSocketError("drop")])
    ws2 = FakeWS([_sub_confirm(3, 21), _sub_confirm(4, 22),
                  _logs_msg(21, 520, "sigB")])
    conns = iter([ws1, ws2])
    summary = run_capture(
        tmp_path, duration_seconds=2, ws_url="wss://fake.invalid",
        ws_factory=lambda url: next(conns), max_reconnects=1,
    )
    assert summary["stored"] == 2
    assert summary["reconnects"] == 1
    assert len(summary["gaps"]["gaps"]) == 1
    assert (tmp_path / "summary.json").exists()
    assert (tmp_path / "gaps.json").exists()
    assert (tmp_path / "sessions.jsonl").exists()
    assert (tmp_path / "raydium_amm_v4.jsonl").exists()


def test_client_gives_up_after_max_reconnects():
    class DeadWS(FakeWS):
        def connect(self):
            raise WebSocketError("refused")

    client = LogsSubscribeClient(
        ws_url="wss://fake.invalid",
        ws_factory=lambda url: DeadWS([]),
        max_reconnects=2, base_backoff_seconds=0.0, max_backoff_seconds=0.0,
    )
    stats = client.run(lambda n: None, duration_seconds=10)
    assert stats.sessions_started == 0
    assert stats.reconnects == 3  # initial + 2 retries counted as attempts
    assert any("connect failed" in e for e in stats.errors)


# ---------------------------------------------------------------------------
# StdlibWebSocket framing against a loopback server
# ---------------------------------------------------------------------------


def _ws_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    header = bytes([0x80 | opcode, len(payload)])
    return header + payload


def _read_http_request(conn: socket.socket) -> bytes:
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = conn.recv(4096)
        if not chunk:
            break
        buf += chunk
    return buf


def test_stdlib_websocket_loopback_text_and_ping():
    """Server: handshake, send text + ping; client must answer pong
    and return the text. Then client sends text; server decodes it."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    received_by_server: list[bytes] = []

    def serve():
        conn, _ = srv.accept()
        req = _read_http_request(conn)
        key = [l for l in req.decode().split("\r\n")
               if l.lower().startswith("sec-websocket-key")][0].split(": ", 1)[1]
        import base64, hashlib
        accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        conn.sendall(("HTTP/1.1 101 Switching Protocols\r\n"
                      "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        conn.sendall(_ws_frame(b"hello", 0x1))
        conn.sendall(_ws_frame(b"pingdata", 0x9))  # ping; expect pong
        # Read client's frames: text then pong (order may vary).
        buf = b""
        deadline = time.time() + 10
        while time.time() < deadline and len(received_by_server) < 2:
            try:
                conn.settimeout(1.0)
                chunk = conn.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while len(buf) >= 2:
                b1, b2 = buf[0], buf[1]
                ln = b2 & 0x7F
                off = 2
                if ln == 126:
                    ln = struct.unpack(">H", buf[2:4])[0]; off = 4
                elif ln == 127:
                    ln = struct.unpack(">Q", buf[2:10])[0]; off = 10
                mask = buf[off:off + 4]; off += 4
                if len(buf) < off + ln:
                    break
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(buf[off:off + ln]))
                received_by_server.append((b1 & 0x0F, payload))
                buf = buf[off + ln:]
        conn.close()
        srv.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    ws = StdlibWebSocket(f"ws://127.0.0.1:{port}", timeout=5.0)
    ws.connect()
    assert ws.recv_message() == "hello"
    # Second read consumes the buffered ping (answers pong) and then
    # times out waiting for further text — returns None.
    assert ws.recv_message(timeout=2.0) is None
    ws.send_text('{"jsonrpc":"2.0","id":1}')
    ws.close()
    t.join(timeout=6)
    opcodes = {op for op, _ in received_by_server}
    assert 0x1 in opcodes  # client text frame arrived, masked
    assert 0xA in opcodes  # client answered the ping with a pong
    text = [p for op, p in received_by_server if op == 0x1][0]
    assert json.loads(text) == {"jsonrpc": "2.0", "id": 1}


def test_public_ws_url_is_free_endpoint():
    assert PUBLIC_WS_URL == "wss://api.mainnet-beta.solana.com"
    assert set(TIER1_PROGRAMS) == {"raydium_amm_v4", "pumpswap"}


# ---------------------------------------------------------------------------
# Creation filter — log-line markers
# ---------------------------------------------------------------------------

PUMPSWAP_CREATE_LOGS = [
    "Program pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA invoke [1]",
    "Program log: Instruction: CreatePool",
    "Program pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA consumed 12345 of 200000 compute units",
    "Program pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA success",
]

# A Raydium log array containing a hypothetical "Instruction:
# Initialize2" line. AMM V4 never emits this line (verified live
# 4 Dec 2026: 0 occurrences in 5,330 Raydium notifications), so
# it must NOT classify — such a line could only come from another
# program in the same transaction.
RAYDIUM_INIT2_LOGS = [
    "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 invoke [1]",
    "Program log: Instruction: Initialize2",
    "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 success",
]

NON_CREATION_LOGS = {
    "pumpswap": [
        "Program pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA invoke [1]",
        "Program log: Instruction: Buy",
        "Program pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA success",
    ],
    "raydium_amm_v4": [
        "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 invoke [1]",
        "Program log: Instruction: SwapBaseIn",
        "Program 675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8 success",
    ],
}


def test_creation_markers_table_is_pumpswap_only():
    # Raydium is deliberately absent: AMM V4 never emits an
    # instruction-name log line (verified live 4 Dec 2026), so no
    # Raydium marker exists to match.
    assert set(CREATION_LOG_MARKERS) == {"pumpswap"}
    assert CREATION_LOG_MARKERS["pumpswap"][1] == "create_pool"


def test_classify_creation_matches_pumpswap_marker():
    assert classify_creation("pumpswap", PUMPSWAP_CREATE_LOGS) == "create_pool"


def test_classify_creation_rejects_raydium_initialize2_line():
    # Even a literal "Instruction: Initialize2" line in a Raydium
    # notification must not classify: AMM V4 never emits it, so it
    # could only come from another program in the same transaction.
    assert classify_creation("raydium_amm_v4", RAYDIUM_INIT2_LOGS) is None


def test_classify_creation_rejects_non_creation_logs():
    for program, logs in NON_CREATION_LOGS.items():
        assert classify_creation(program, logs) is None


def test_classify_creation_rejects_empty_and_bad_input():
    assert classify_creation("pumpswap", []) is None
    assert classify_creation("pumpswap", None) is None
    assert classify_creation("pumpswap", "Instruction: CreatePool") is None
    assert classify_creation("unknown_program", PUMPSWAP_CREATE_LOGS) is None
    # A non-string log line must not crash the scan.
    assert classify_creation("pumpswap", [None, 42, "Program log: Instruction: CreatePool"]) == "create_pool"


def test_classify_creation_marker_must_match_its_program():
    # CreatePool in a Raydium notification is not a Raydium creation
    # (and there is no Raydium marker at all).
    assert classify_creation("raydium_amm_v4", PUMPSWAP_CREATE_LOGS) is None
    assert classify_creation("pumpswap", RAYDIUM_INIT2_LOGS) is None


def _logs_msg_with_logs(sub_id: int, slot: int, sig: str, logs, err=None) -> str:
    return json.dumps({
        "jsonrpc": "2.0",
        "method": "logsNotification",
        "params": {
            "result": {
                "context": {"slot": slot},
                "value": {"signature": sig, "err": err, "logs": logs},
            },
            "subscription": sub_id,
        },
    })


def test_parse_sets_creation_kind():
    msg = json.loads(_logs_msg_with_logs(7, 400_000_001, "sigC", PUMPSWAP_CREATE_LOGS))
    note = parse_logs_notification(msg, TIER1_PROGRAMS["pumpswap"],
                                   "pumpswap", 7, "sess-1")
    assert note is not None and note.creation_kind == "create_pool"
    msg = json.loads(_logs_msg_with_logs(7, 400_000_002, "sigD", NON_CREATION_LOGS["pumpswap"]))
    note = parse_logs_notification(msg, TIER1_PROGRAMS["pumpswap"],
                                   "pumpswap", 7, "sess-1")
    assert note is not None and note.creation_kind is None


def test_parse_errored_creation_still_flagged():
    msg = json.loads(_logs_msg_with_logs(
        7, 400_000_003, "sigE", PUMPSWAP_CREATE_LOGS,
        err={"InstructionError": [0, "Custom"]}))
    note = parse_logs_notification(msg, TIER1_PROGRAMS["pumpswap"],
                                   "pumpswap", 7, "sess-1")
    assert note is not None
    assert note.creation_kind == "create_pool"
    assert note.err is not None  # downstream must exclude it; filter must not


def test_client_creation_only_stores_creations_but_counts_everything():
    # The Raydium "Initialize2" notification is filtered OUT: there
    # is no Raydium marker (AMM V4 never emits the line), so only
    # the PumpSwap creation is stored.
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg_with_logs(11, 500, "sigSwap", NON_CREATION_LOGS["raydium_amm_v4"]),
                  _logs_msg_with_logs(12, 501, "sigCreate", PUMPSWAP_CREATE_LOGS),
                  _logs_msg_with_logs(11, 502, "sigBuy", NON_CREATION_LOGS["pumpswap"]),
                  _logs_msg_with_logs(11, 503, "sigInit2", RAYDIUM_INIT2_LOGS)])
    received: list[Notification] = []
    gaps = GapTracker()
    client = LogsSubscribeClient(
        ws_url="wss://fake.invalid", gap_tracker=gaps,
        ws_factory=lambda url: ws1, max_reconnects=0,
        base_backoff_seconds=0.0, max_backoff_seconds=0.0,
        creation_only=True,
    )
    stats = client.run(received.append, duration_seconds=2)
    assert [n.signature for n in received] == ["sigCreate"]
    assert stats.notifications_received == 4
    assert stats.creation_matched == 1
    assert stats.creation_by_program == {"pumpswap": 1}
    assert stats.filtered_out == 3
    assert stats.creation_errored == 0
    # Gap/slot bookkeeping still saw the full stream: max slot 503,
    # not just the last creation's slot.
    assert gaps.report()["max_slot"] == 503


def test_client_creation_only_counts_errored_creation():
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg_with_logs(12, 501, "sigFail", PUMPSWAP_CREATE_LOGS,
                                      err={"InstructionError": [0, "Custom"]})])
    received: list[Notification] = []
    client = LogsSubscribeClient(
        ws_url="wss://fake.invalid",
        ws_factory=lambda url: ws1, max_reconnects=0,
        base_backoff_seconds=0.0, max_backoff_seconds=0.0,
        creation_only=True,
    )
    stats = client.run(received.append, duration_seconds=2)
    assert [n.signature for n in received] == ["sigFail"]
    assert stats.creation_matched == 1
    assert stats.creation_errored == 1


def test_client_without_creation_only_passes_everything_through():
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg_with_logs(11, 500, "sigSwap", NON_CREATION_LOGS["raydium_amm_v4"]),
                  _logs_msg_with_logs(12, 501, "sigCreate", PUMPSWAP_CREATE_LOGS)])
    received: list[Notification] = []
    client = LogsSubscribeClient(
        ws_url="wss://fake.invalid",
        ws_factory=lambda url: ws1, max_reconnects=0,
        base_backoff_seconds=0.0, max_backoff_seconds=0.0,
    )
    stats = client.run(received.append, duration_seconds=2)
    assert [n.signature for n in received] == ["sigSwap", "sigCreate"]
    assert stats.creation_matched == 1
    assert stats.filtered_out == 0  # nothing filtered when flag is off


def test_run_capture_creation_only_summary(tmp_path):
    ws1 = FakeWS([_sub_confirm(1, 11), _sub_confirm(2, 12),
                  _logs_msg_with_logs(11, 500, "sigSwap", NON_CREATION_LOGS["raydium_amm_v4"]),
                  _logs_msg_with_logs(12, 501, "sigCreate", PUMPSWAP_CREATE_LOGS)])
    summary = run_capture(
        tmp_path, duration_seconds=2, ws_url="wss://fake.invalid",
        ws_factory=lambda url: ws1, max_reconnects=0, creation_only=True,
    )
    assert summary["creation_only"] is True
    assert summary["notifications_received"] == 2
    assert summary["stored"] == 1
    assert summary["creation_matched"] == 1
    assert summary["creation_by_program"] == {"pumpswap": 1}
    assert summary["filtered_out"] == 1
    assert summary["event_jsonl_bytes"] > 0
    lines = (tmp_path / "pumpswap.jsonl").read_text().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["creation_kind"] == "create_pool"
    assert not (tmp_path / "raydium_amm_v4.jsonl").exists()


# ---------------------------------------------------------------------------
# Proxy CONNECT tunnelling (this VM's egress goes through an HTTP proxy)
# ---------------------------------------------------------------------------


def test_connect_via_proxy_issues_connect_and_tunnels(monkeypatch):
    """Fake proxy: expects CONNECT, replies 200; the returned socket
    must then carry plain bytes to the 'origin' side."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    seen: list[bytes] = []

    def serve():
        conn, _ = srv.accept()
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += conn.recv(4096)
        seen.append(buf)
        conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        conn.sendall(b"ORIGIN-HELLO")
        time.sleep(2)
        conn.close()
        srv.close()

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    monkeypatch.setenv("https_proxy", f"http://127.0.0.1:{port}")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("all_proxy", raising=False)
    monkeypatch.delenv("ALL_PROXY", raising=False)
    ws = StdlibWebSocket("wss://example.invalid/", timeout=5.0)
    sock = ws._connect_via_proxy("example.invalid", 443)
    try:
        assert seen[0].startswith(b"CONNECT example.invalid:443 HTTP/1.1\r\n")
        assert b"Proxy-Authorization" not in seen[0]  # no creds configured
        assert sock.recv(13) == b"ORIGIN-HELLO"
    finally:
        sock.close()
    t.join(timeout=3)


def test_connect_via_proxy_skips_no_proxy_hosts(monkeypatch):
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:1")  # dead proxy
    monkeypatch.setenv("no_proxy", "localhost")
    ws = StdlibWebSocket("ws://localhost:1/", timeout=2.0)
    # Direct connection to a closed port must fail with a connection
    # error, NOT a proxy error — proving the proxy was bypassed.
    with pytest.raises((ConnectionRefusedError, OSError)):
        ws._connect_via_proxy("localhost", 1)
