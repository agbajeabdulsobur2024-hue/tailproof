#!/usr/bin/env python3
"""Reconstruct capture gaps and plan backfills — offline only.

Reads an existing capture out-dir and reports:

- durable gaps already on record (``gaps.jsonl`` / ``gaps.json`` /
  ``pending_gap.json``);
- reconstructed gap windows found by scanning the stored event
  files for receipt-time jumps (``--idle-threshold-seconds``);
- with ``--plan-backfill``, a getBlock backfill plan per gap
  (calls, time, feasibility).

No network calls are made. Live backfill execution is NOT part of
this tool: it needs separate founder authorisation for live network
use. See ``tailproof.capture.recovery`` and the recovery design doc
in ``tailproof-four-tracks/capture-soak/``.

Usage:
    python3 scripts/recover_capture_gaps.py --out-dir data/capture
    python3 scripts/recover_capture_gaps.py --out-dir data/capture --plan-backfill
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.capture.recovery import (  # noqa: E402
    plan_backfill,
    reconstruct_gaps_from_events,
)
from tailproof.capture.websocket_logs import DurableGapStore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True,
                        help="capture output directory to inspect")
    parser.add_argument("--idle-threshold-seconds", type=float, default=120.0,
                        help="receipt-time jump that counts as a gap "
                             "(default 120 s)")
    parser.add_argument("--plan-backfill", action="store_true",
                        help="include a getBlock backfill plan per gap")
    parser.add_argument("--max-backfill-slots", type=int, default=500,
                        help="slots above this are unrecoverable via "
                             "public-RPC backfill (default 500)")
    parser.add_argument("--rate-per-second", type=float, default=2.0,
                        help="assumed public-RPC rate for planning "
                             "(default 2.0 req/s)")
    args = parser.parse_args()
    out = Path(args.out_dir)
    store = DurableGapStore(out)
    durable_gaps = store.load_gaps()
    pending = store.load_pending_gap()
    reconstructed = reconstruct_gaps_from_events(
        out, idle_threshold_seconds=args.idle_threshold_seconds
    )
    report = {
        "out_dir": str(out),
        "durable_gaps": durable_gaps,
        "pending_gap": pending,
        "reconstructed_gaps": reconstructed,
        "note": (
            "Reconstructed gaps recover the gap record only, not the "
            "missed events. Live backfill execution needs separate "
            "founder authorisation for live network use."
        ),
    }
    if args.plan_backfill:
        plans = []
        for gap in durable_gaps + reconstructed:
            plans.append({
                "gap": gap,
                "plan": plan_backfill(
                    gap, max_slots=args.max_backfill_slots,
                    rate_per_second=args.rate_per_second,
                ),
            })
        report["backfill_plans"] = plans
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
