#!/usr/bin/env python3
"""Test driver for signal/crash tests (not collected by pytest).

Runs :func:`run_capture` with a fake WebSocket that emits ``count``
notifications starting at ``start_slot`` and then idles until the
process is signalled or ``duration`` elapses. Used by
``test_capture_gap_persistence.py`` to prove gap persistence across
SIGTERM / SIGINT / SIGKILL from a real separate process.

Usage:
    python3 _capture_signal_driver.py OUT_DIR START_SLOT COUNT [DURATION] [FLUSH_SECONDS]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from tailproof.capture.websocket_logs import run_capture  # noqa: E402


class DriverWS:
    """Fake StdlibWebSocket: scripted messages, then idle."""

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
            return self.script.pop(0)
        time.sleep(0.05)
        return None

    def close(self):
        self.connected = False


def _sub_confirm(rid: int, sub_id: int) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": rid, "result": sub_id})


def _logs_msg(sub_id: int, slot: int, sig: str) -> str:
    return json.dumps({
        "jsonrpc": "2.0",
        "method": "logsNotification",
        "params": {
            "result": {
                "context": {"slot": slot},
                "value": {"signature": sig, "err": None, "logs": ["a"]},
            },
            "subscription": sub_id,
        },
    })


def main() -> int:
    out_dir = sys.argv[1]
    start_slot = int(sys.argv[2])
    count = int(sys.argv[3])
    duration = (
        float(sys.argv[4])
        if len(sys.argv) > 4 and sys.argv[4] != "None"
        else None
    )
    flush = float(sys.argv[5]) if len(sys.argv) > 5 else 0.5
    script = [_sub_confirm(1, 11), _sub_confirm(2, 12)] + [
        _logs_msg(11, start_slot + i, f"sig{start_slot + i}")
        for i in range(count)
    ]
    summary = run_capture(
        out_dir, duration_seconds=duration, ws_url="wss://fake.invalid",
        ws_factory=lambda url: DriverWS(script),
        max_reconnects=0, summary_flush_seconds=flush,
    )
    print(json.dumps({
        "stored": summary["stored"],
        "interrupted": summary["interrupted"],
        "signal": summary["interrupt_signal"],
        "sessions": summary["gaps"]["sessions"],
        "gaps": len(summary["gaps"]["gaps"]),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
