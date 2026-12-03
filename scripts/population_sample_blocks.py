#!/usr/bin/env python3
"""Stratified public-RPC block sample for the Route A one-day test.

Fetches ``getBlock`` (encoding json, full transactions) for a
stratified random sample of slots on 1 Oct 2026 plus positive-control
slots, decodes PumpSwap ``create_pool`` with
``tailproof.population.decode_block``, and compares against the
Bitquery expected set (``research/population/evidence/
bitquery_create_pool_expected_20261001.json``).

This script is DECODER VALIDATION and a CROSS-CHECK COMPLETENESS
PROBE, not the Old Faithful test itself: the blocks come from the
public RPC endpoint (which is BigTable-backed for old slots —
verified 2 Dec 2026: getBlock/getBlockTime return Oct 2026 data),
not from Old Faithful CAR files. The Old Faithful scan itself runs
via the Jetstreamer plugin in ~/workspace/jetstreamer-build/
(pumpswap-scan); see research/population/old_faithful_one_day_report.md.

Why sample this way: the Bitquery sample contains ZERO pool-creation
rows of any protocol after 02:13:20 UTC although other LP activity
continues to 06:40:02 — the sample is very likely truncated for
creation events. Random slots in hours 03-06 test whether creations
continued (any hit disproves the sample's completeness); control
slots test whether the decoder reproduces the 427 exactly.

Slot ranges (empirical, from the Bitquery sample + RPC getBlockTime):
  hour 00: 452119504-452132922   hour 03: 452158931-452173101
  hour 01: 452132923-452146371   hour 04: 452173102-452186613
  hour 02: 452146372-452158930   hour 05: 452186614-452199659
  hour 06: 452199660-452209354 (sample ends 06:40:02)

Raw block JSONs are large (~1-2 MB each) and are NOT committed:
they are written to --raw-dir (default /tmp, ephemeral) and each
file's sha256 is recorded in the run log, so any block can be
re-fetched deterministically by slot from the public RPC.
Decoded records + the run summary are written to --out-dir as
small JSON/JSONL and are the durable evidence.

Usage:
  python3 scripts/population_sample_blocks.py \
    --out-dir research/population/evidence \
    --per-hour-early 60 --per-hour-late 100 --seed 20261202
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import random
import sys
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tailproof.population import decode_block  # noqa: E402

RPC_URL = "https://api.mainnet-beta.solana.com"

# Hour -> (first slot, last slot), UTC 1 Oct 2026. Derived from the
# Bitquery sample's per-hour max slot + RPC getBlockTime spot checks
# (2 Dec 2026). Boundaries are approximate by a few slots; blocks are
# bucketed by their authoritative blockTime after fetching.
HOUR_RANGES = {
    0: (452119504, 452132922),
    1: (452132923, 452146371),
    2: (452146372, 452158930),
    3: (452158931, 452173101),
    4: (452173102, 452186613),
    5: (452186614, 452199659),
    6: (452199660, 452209354),
}

# The Bitquery sample covers only 00:00:10-06:40:02 UTC, not the full
# day. Hours 00-02 contain the 427 cross-check records; hours 03-06
# are the completeness probe (zero creation rows in the sample).
EARLY_HOURS = (0, 1, 2)
LATE_HOURS = (3, 4, 5, 6)


def fetch_block(slot: int, timeout: float = 180.0,
                max_retries: int = 4) -> dict | None:
    """One getBlock call via curl.

    NOTE (2 Dec 2026): stdlib urllib reliably fails on these large
    responses with ``http.client.IncompleteRead`` (reproduced twice:
    ~2.4 MB read of a ~7.7 MB body, connection closed early), while
    curl completes the same call. The cause is unconfirmed (proxy /
    connection handling); curl is used instead and the failure is
    recorded here so a future run can re-test urllib.
    Returns the block dict, None for a skipped / unavailable slot,
    and raises after retries on transport errors.
    """
    payload = json.dumps({
        "jsonrpc": "2.0", "id": slot, "method": "getBlock",
        "params": [slot, {
            "encoding": "json",
            "maxSupportedTransactionVersion": 1,
            "transactionDetails": "full",
            "rewards": False,
        }],
    })
    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            proc = subprocess.run(
                ["curl", "-sS", "--fail", "-m", str(int(timeout)),
                 "-X", "POST", RPC_URL,
                 "-H", "Content-Type: application/json",
                 "--data", payload],
                capture_output=True, timeout=timeout + 30,
            )
        except (subprocess.TimeoutExpired, OSError) as err:
            last_err = err
            if attempt == max_retries:
                raise
            time.sleep(2.0 * (2 ** attempt))
            continue
        if proc.returncode != 0:
            last_err = RuntimeError(
                f"curl exit {proc.returncode}: "
                f"{proc.stderr.decode(errors='replace')[:300]}")
            if attempt == max_retries:
                raise last_err
            time.sleep(2.0 * (2 ** attempt))
            continue
        try:
            env = json.loads(proc.stdout.decode())
        except json.JSONDecodeError as err:
            raise RuntimeError(
                f"getBlock slot {slot} returned unparseable JSON") from err
        if env.get("error"):
            raise RuntimeError(f"RPC error for slot {slot}: {env['error']}")
        return env.get("result")
    raise last_err or RuntimeError(f"getBlock failed for slot {slot}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--raw-dir", default="/tmp/population_blocks_20261001")
    ap.add_argument("--expected",
                    default="research/population/evidence/"
                    "bitquery_create_pool_expected_20261001.json")
    ap.add_argument("--controls",
                    default="research/population/evidence/"
                    "control_slots_20261001.json")
    ap.add_argument("--per-hour-early", type=int, default=60)
    ap.add_argument("--per-hour-late", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rate-per-second", type=float, default=6.0)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs(args.raw_dir, exist_ok=True)

    expected = json.load(open(args.expected))
    exp_by_sig = {r["signature"]: r for r in expected}
    exp_by_slot: dict[int, list[dict]] = {}
    for r in expected:
        exp_by_slot.setdefault(r["slot"], []).append(r)

    controls: list[int] = json.load(open(args.controls))
    rng = random.Random(args.seed)
    sampled: dict[int, str] = {}  # slot -> stratum
    for h in EARLY_HOURS:
        lo, hi = HOUR_RANGES[h]
        for s in rng.sample(range(lo, hi + 1), args.per_hour_early):
            sampled.setdefault(s, f"random-h{h:02d}")
    for h in LATE_HOURS:
        lo, hi = HOUR_RANGES[h]
        for s in rng.sample(range(lo, hi + 1), args.per_hour_late):
            sampled.setdefault(s, f"random-h{h:02d}")
    for s in controls:
        sampled.setdefault(s, "control")
    slots = sorted(sampled)
    print(f"slots to fetch: {len(slots)} "
          f"({len(controls)} controls, "
          f"{len(slots) - len(controls)} random)")

    # Simple aggregate rate limiter shared by workers.
    lock = threading.Lock()
    next_ok = [0.0]

    def fetch_one(slot: int):
        with lock:
            wait = next_ok[0] - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            next_ok[0] = max(time.monotonic(),
                             next_ok[0]) + 1.0 / args.rate_per_second
        t0 = time.time()
        try:
            block = fetch_block(slot)
        except Exception as err:  # noqa: BLE001 - recorded, run continues
            return {"slot": slot, "stratum": sampled[slot],
                    "status": "error", "error": str(err),
                    "fetch_s": round(time.time() - t0, 2)}
        if block is None:
            return {"slot": slot, "stratum": sampled[slot],
                    "status": "null", "fetch_s": round(time.time() - t0, 2)}
        raw = json.dumps(block, separators=(",", ":")).encode()
        sha = hashlib.sha256(raw).hexdigest()
        with open(os.path.join(args.raw_dir, f"block_{slot}.json"),
                  "wb") as fh:
            fh.write(raw)
        recs = decode_block(block, slot=slot)
        bt = block.get("blockTime")
        hour = None
        if bt:
            hour = datetime.datetime.fromtimestamp(
                bt, datetime.timezone.utc).hour
        return {
            "slot": slot, "stratum": sampled[slot], "status": "ok",
            "block_time": bt, "hour": hour,
            "tx_count": len(block.get("transactions") or []),
            "sha256": sha, "raw_bytes": len(raw),
            "fetch_s": round(time.time() - t0, 2),
            "records": [r.__dict__ for r in recs],
        }

    t_start = time.time()
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for res in pool.map(fetch_one, slots):
            results.append(res)
            if len(results) % 100 == 0:
                print(f"  fetched {len(results)}/{len(slots)} "
                      f"({time.time() - t_start:.0f}s)")

    # ---- comparison against the Bitquery expected set ----
    decoded_ok = [r for res in results for r in res.get("records", [])
                  if r["success"]]
    decoded_failed = [r for res in results for r in res.get("records", [])
                      if not r["success"]]
    matched, missing_from_rpc, extra = [], [], []
    for r in decoded_ok:
        exp = exp_by_sig.get(r["signature"])
        if exp is None:
            extra.append(r)
        elif (exp["pool"] == r["pool"]
                and exp["base_mint"] == r["base_mint"]
                and exp["quote_mint"] == r["quote_mint"]
                and exp["slot"] == r["slot"]):
            matched.append(r)
        else:
            extra.append({**r, "expected": exp})
    # Expected rows in a fetched slot that the decoder did NOT reproduce.
    fetched_slots = {res["slot"] for res in results
                     if res["status"] == "ok"}
    for slot in sorted(fetched_slots):
        for exp in exp_by_slot.get(slot, []):
            if exp["success"] and exp["signature"] not in {
                    r["signature"] for r in decoded_ok}:
                missing_from_rpc.append(exp)
    control_results = []
    for res in results:
        if res["stratum"] == "control":
            control_results.append({
                "slot": res["slot"], "status": res["status"],
                "expected": exp_by_slot.get(res["slot"], []),
                "decoded": res.get("records", []),
            })

    summary = {
        "date": "2026-10-01",
        "method": "public-RPC getBlock stratified sample (decoder "
                  "validation + completeness probe; NOT Old Faithful)",
        "rpc_url": RPC_URL,
        "seed": args.seed,
        "slots_requested": len(slots),
        "slots_ok": sum(1 for r in results if r["status"] == "ok"),
        "slots_null": sum(1 for r in results if r["status"] == "null"),
        "slots_error": sum(1 for r in results if r["status"] == "error"),
        "errors": [r for r in results if r["status"] == "error"],
        "txs_in_fetched_blocks": sum(
            r.get("tx_count", 0) for r in results if r["status"] == "ok"),
        "raw_bytes_total": sum(
            r.get("raw_bytes", 0) for r in results if r["status"] == "ok"),
        "elapsed_s": round(time.time() - t_start, 1),
        "decoded_create_pool_success": len(decoded_ok),
        "decoded_create_pool_failed": len(decoded_failed),
        "matched_expected": len(matched),
        "missing_from_rpc_decoder": missing_from_rpc,
        "extra_vs_expected": extra,
        "decoded_failed_records": decoded_failed,
        "by_hour": {},
    }
    for h in range(7):
        hour_res = [r for r in results if r.get("hour") == h]
        summary["by_hour"][f"{h:02d}"] = {
            "slots_fetched": len(hour_res),
            "decoded_success": sum(
                1 for r in hour_res for x in r.get("records", [])
                if x["success"]),
            "decoded_failed": sum(
                1 for r in hour_res for x in r.get("records", [])
                if not x["success"]),
        }
    run_tag = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ")
    with open(os.path.join(
            args.out_dir, f"rpc_block_sample_{run_tag}.json"), "w") as fh:
        json.dump({"summary": summary, "results": results,
                   "control_results": control_results}, fh, indent=1)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
