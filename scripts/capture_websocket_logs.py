#!/usr/bin/env python3
"""Public WebSocket logsSubscribe capture — CLI entry point.

Local, zero-cost engineering exercise. Subscribes to the free public
Solana WebSocket endpoint with a mentions filter for the Tier 1
programs (Raydium AMM V4, PumpSwap) and persists notifications as
JSONL, with gap and duplicate accounting.

Usage:
    python3 scripts/capture_websocket_logs.py --out-dir data/capture --duration 120

No CoinGecko, no LLM, no paid endpoint, no production dependency.
Press Ctrl-C to stop; a summary.json is written on exit (including
on Ctrl-C / SIGTERM — the runner finalises the gap record before
returning). A restart into the same --out-dir resumes the durable
gap record and reconciles any unfinished session.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.capture import PUBLIC_WS_URL, run_capture  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, help="output directory for JSONL + summary")
    parser.add_argument("--duration", type=float, default=None,
                        help="capture duration in seconds (default: run until Ctrl-C)")
    parser.add_argument("--ws-url", default=PUBLIC_WS_URL)
    parser.add_argument("--max-reconnects", type=int, default=None,
                        help="max reconnect attempts (default: unlimited)")
    parser.add_argument("--creation-only", action="store_true",
                        help="store only creation-candidate notifications "
                             "(log-marker matches: Raydium initialize2, "
                             "PumpSwap create_pool); all received "
                             "notifications still count in summary.json")
    parser.add_argument("--summary-flush-seconds", type=float, default=300.0,
                        help="rewrite summary.json at least this often "
                             "during a run (default 300 s); 0 disables "
                             "periodic flush (shutdown flush still runs)")
    args = parser.parse_args()
    try:
        summary = run_capture(
            out_dir=args.out_dir,
            duration_seconds=args.duration,
            ws_url=args.ws_url,
            max_reconnects=args.max_reconnects,
            creation_only=args.creation_only,
            summary_flush_seconds=args.summary_flush_seconds,
        )
    except KeyboardInterrupt:
        # run_capture finalises the gap record and returns normally
        # on interrupt; reaching here means the interrupt arrived
        # outside the runner (e.g. during argument handling). The
        # durable files in --out-dir are still current as of the
        # last session/gap event and periodic flush.
        print("interrupted before capture started; no summary written",
              file=sys.stderr)
        return 130
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
