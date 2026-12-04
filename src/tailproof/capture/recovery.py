"""Recovery / replay for deferred capture periods.

Honest position first (VERIFIED, 4 Dec 2026 — see the soak-readiness
assessment, ``tailproof-four-tracks/capture-soak/``):

- The public ``logsSubscribe`` path has **no replay at all**: no
  ``from_slot``, no cursor, no server-side position. Every gap on
  this path is unrecoverable from the moment it opens.
- The "replay buffers ≤ ~4 days" figure belongs to **Yellowstone
  gRPC (Triton Fumarole, 4-day rolling cache)** — a different path,
  needing an endpoint/account this project does not hold. It does
  not apply to this capture.
- Deferral therefore costs coverage daily, with no recovery, for
  any gap — starting now, not at day 4.

What this module *can* do, within those facts:

1. **Reconcile** — on restart, the durable gap record is loaded
   and unfinished sessions are closed as explicit, labelled gaps
   (``GapTracker.load_prior_state`` in ``websocket_logs``). This
   recovers the *gap record*, not the missed events.
2. **Reconstruct** — :func:`reconstruct_gaps_from_events` scans the
   stored event files for receipt-time jumps and reports windows
   the durable record does not cover (legacy / pre-fix runs). The
   bounds are approximate and labelled as such; reconstruction
   recovers the gap record only.
3. **Backfill (bounded, planned, not executed here)** —
   :func:`plan_backfill` computes the exact ``getBlock`` cost of a
   gap from its slot bounds, and :func:`backfill_gap` executes it
   against an injected ``fetch_block`` transport. The only
   defensible $0 source is public-RPC ``getBlock`` (one call per
   missed slot, ~4.7 MB mean per block); at a conservative 2 req/s
   a 500-slot gap costs ~250 s and ~2.4 GB of transfer, so the
   default ``max_slots`` is 500 — larger gaps are reported
   UNRECOVERABLE via this path, not silently skipped. Backfill is
   also the *only* path that can recover Raydium creations for a
   gap: the log stream cannot see them, but a block contains the
   full transaction data. Live execution needs separate founder
   authorisation for live network use and is NOT performed by this
   workstream; the executor is tested here with fixture transports
   only.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from .websocket_logs import (
    PUBLIC_HTTP_URL,
    TIER1_PROGRAMS,
    EventStore,
    Notification,
    classify_creation,
    iso,
    utcnow,
)

# Default bound for a defensible public-RPC backfill: 500 slots
# (~200 s of chain time, ~250 s of fetching at 2 req/s, ~2.4 GB of
# block data). Larger gaps are reported unrecoverable via this path.
DEFAULT_MAX_BACKFILL_SLOTS = 500
# Conservative public-RPC rate for planning (the public endpoint is
# shared and rate-limits aggressively; 2 req/s is a planning
# assumption, not a measured guarantee).
DEFAULT_BACKFILL_RATE_PER_SECOND = 2.0


def _parse_received_at(value) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def reconstruct_gaps_from_events(
    out_dir: str | Path, idle_threshold_seconds: float = 120.0
) -> list[dict]:
    """Reconstruct gap windows from stored event files.

    Scans every ``<program>.jsonl`` under ``out_dir``, merges the
    records by ``received_at``, and reports every consecutive pair
    separated by more than ``idle_threshold_seconds`` that is not
    already covered by the durable gap record (``gaps.jsonl`` /
    ``gaps.json`` / ``pending_gap.json``).

    The returned records are labelled
    ``reconstructed_from_event_files`` and their bounds are
    approximate: the true gap may start before the last stored event
    and end after the first stored event (the endpoint may have been
    down before the last receipt and after the next). Reconstruction
    recovers the *gap record* only — the missed events are gone.
    """
    out = Path(out_dir)
    events: list[dict] = []
    for name in TIER1_PROGRAMS:
        path = out / f"{name}.jsonl"
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            at = _parse_received_at(rec.get("received_at"))
            slot = rec.get("slot")
            if at is None or not isinstance(slot, int):
                continue
            events.append({"at": at, "slot": slot})
    events.sort(key=lambda e: e["at"])

    # Durable gaps already on record (any window they cover is not
    # re-reported).
    covered: list[tuple[datetime, datetime]] = []
    for fname in ("gaps.jsonl", "gaps.json"):
        path = out / fname
        if not path.exists():
            continue
        records: list[dict] = []
        try:
            if fname == "gaps.jsonl":
                for line in path.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
            else:
                raw = json.loads(path.read_text(encoding="utf-8"))
                records = raw if isinstance(raw, list) else []
        except OSError:
            continue
        for g in records:
            if not isinstance(g, dict):
                continue
            start = _parse_received_at(g.get("ended_at"))
            end = _parse_received_at(g.get("resumed_at"))
            if start is not None and end is not None:
                covered.append((start, end))
    pending_path = out / "pending_gap.json"
    if pending_path.exists():
        try:
            pg = json.loads(pending_path.read_text(encoding="utf-8"))
            start = _parse_received_at(pg.get("ended_at"))
            if start is not None:
                covered.append((start, datetime.now(timezone.utc)))
        except (json.JSONDecodeError, OSError):
            pass

    found: list[dict] = []
    for prev, nxt in zip(events, events[1:]):
        downtime = (nxt["at"] - prev["at"]).total_seconds()
        if downtime <= idle_threshold_seconds:
            continue
        if any(s <= prev["at"] and e >= nxt["at"] for s, e in covered):
            continue
        found.append({
            "kind": "reconstructed_from_event_files",
            "started_at": iso(prev["at"]),
            "ended_at": iso(nxt["at"]),
            "downtime_seconds": downtime,
            "last_slot_before": prev["slot"],
            "first_slot_after": nxt["slot"],
            "reason": (
                f"no events observed for >{idle_threshold_seconds:g}s "
                "(reconstructed from stored event files; bounds are "
                "approximate — the true gap may start before the last "
                "stored event and end after the first stored event)"
            ),
            "coverage": "unknown count, unrecoverable",
            "recovered_events": (
                "none — reconstruction recovers the gap record only, "
                "not the missed events"
            ),
        })
    return found


def plan_backfill(
    gap: dict,
    max_slots: int = DEFAULT_MAX_BACKFILL_SLOTS,
    rate_per_second: float = DEFAULT_BACKFILL_RATE_PER_SECOND,
) -> dict:
    """Plan a public-RPC ``getBlock`` backfill for one gap.

    Pure planning math, no network. The gap must carry integer
    ``last_slot_before`` / ``first_slot_after`` bounds; the slots to
    fetch are the open interval between them (one ``getBlock`` call
    per slot). Gaps wider than ``max_slots`` are reported
    unrecoverable via this path — fetching them at $0 on the public
    endpoint is not defensible (transfer alone is ~4.7 MB/slot).
    """
    last_slot = gap.get("last_slot_before")
    first_slot = gap.get("first_slot_after")
    if not isinstance(last_slot, int) or not isinstance(first_slot, int):
        return {
            "feasible": False,
            "slots_to_fetch": None,
            "estimated_calls": None,
            "estimated_seconds": None,
            "reason": (
                "slot bounds unknown — cannot enumerate the slots to "
                "fetch; the gap is unrecoverable via getBlock backfill"
            ),
        }
    span = first_slot - last_slot - 1
    if span <= 0:
        return {
            "feasible": True,
            "slots_to_fetch": 0,
            "estimated_calls": 0,
            "estimated_seconds": 0.0,
            "reason": "slot bounds are adjacent — no slots to fetch",
        }
    seconds = span / rate_per_second if rate_per_second > 0 else None
    if span > max_slots:
        return {
            "feasible": False,
            "slots_to_fetch": span,
            "estimated_calls": span,
            "estimated_seconds": seconds,
            "reason": (
                f"{span} slots exceeds the {max_slots}-slot backfill "
                f"bound (~{span * 4.7 / 1024:.1f} GB of block data at "
                "4.7 MB/slot); unrecoverable via public-RPC backfill "
                "at $0"
            ),
        }
    return {
        "feasible": True,
        "slots_to_fetch": span,
        "estimated_calls": span,
        "estimated_seconds": seconds,
        "reason": (
            f"{span} getBlock calls at {rate_per_second:g} req/s "
            f"(~{seconds:.0f} s, ~{span * 4.7 / 1024:.1f} GB of block data)"
        ),
    }


def _mentions_program(block_tx: dict, program_id: str) -> bool:
    """True if a getBlock transaction's account keys include the program."""
    try:
        keys = block_tx["transaction"]["message"]["accountKeys"]
    except (KeyError, TypeError):
        return False
    return isinstance(keys, list) and program_id in keys


def backfill_gap(
    gap: dict,
    fetch_block: Callable[[int], Optional[dict]],
    store: EventStore,
    max_slots: int = DEFAULT_MAX_BACKFILL_SLOTS,
    rate_per_second: float = DEFAULT_BACKFILL_RATE_PER_SECOND,
) -> dict:
    """Execute a bounded getBlock backfill for one gap.

    ``fetch_block(slot)`` returns the parsed ``getBlock`` result for
    the slot (``{"blockTime": ..., "transactions": [...]}``) or None
    for a skipped/unavailable slot — which is recorded as skipped,
    never as empty. Transactions mentioning a Tier 1 program are
    stored via ``store`` as ``provenance="backfilled"`` records
    (dedupe by (signature, slot) still applies, so events already
    captured live are not duplicated). A failed fetch is recorded
    per-slot and does not abort the rest of the range.

    The caller supplies the transport: pass ``http_fetch_block``
    for a live run (separate founder authorisation required — this
    workstream never calls it), or a fixture transport in tests.
    """
    plan = plan_backfill(gap, max_slots=max_slots, rate_per_second=rate_per_second)
    report: dict = {
        "gap": gap,
        "plan": plan,
        "status": "not_attempted",
        "slots_fetched": 0,
        "slots_skipped": [],
        "slots_failed": [],
        "transactions_scanned": 0,
        "candidates_found": 0,
        "stored": 0,
        "duplicates": 0,
    }
    if not plan["feasible"]:
        return report
    last_slot = gap["last_slot_before"]
    first_slot = gap["first_slot_after"]
    delay = 1.0 / rate_per_second if rate_per_second and rate_per_second > 0 else 0.0
    for slot in range(last_slot + 1, first_slot):
        try:
            block = fetch_block(slot)
        except Exception as exc:  # noqa: BLE001 — per-slot failure is data
            report["slots_failed"].append({"slot": slot, "error": str(exc)})
            continue
        if block is None:
            report["slots_skipped"].append(slot)
            continue
        report["slots_fetched"] += 1
        for txn in block.get("transactions") or []:
            report["transactions_scanned"] += 1
            try:
                signatures = txn["transaction"]["signatures"]
                meta = txn.get("meta") or {}
                logs = meta.get("logMessages") or []
            except (KeyError, TypeError):
                continue
            if not signatures:
                continue
            for program_name, program_id in TIER1_PROGRAMS.items():
                if not _mentions_program(txn, program_id):
                    continue
                report["candidates_found"] += 1
                note = Notification(
                    slot=slot,
                    signature=signatures[0],
                    program_id=program_id,
                    program_name=program_name,
                    subscription_id=0,
                    session_id="backfill",
                    received_at=utcnow(),
                    block_time=block.get("blockTime"),
                    err=meta.get("err"),
                    log_count=len(logs) if isinstance(logs, list) else 0,
                    creation_kind=classify_creation(program_name, logs),
                    provenance="backfilled",
                )
                if store.add(note) == "stored":
                    report["stored"] += 1
                else:
                    report["duplicates"] += 1
        if delay:
            time.sleep(delay)
    report["status"] = "complete"
    return report


def http_fetch_block(
    rpc_url: str, slot: int, timeout: float = 30.0
) -> Optional[dict]:
    """Default getBlock transport over stdlib urllib.

    Provided for a future authorised backfill run. NOT called by
    this workstream: live execution needs separate founder
    authorisation for live network use. Returns the parsed
    ``getBlock`` result, or None for a skipped slot.
    """
    import urllib.error
    import urllib.request

    payload = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "getBlock",
        "params": [
            slot,
            {
                "encoding": "json",
                "transactionDetails": "full",
                "maxSupportedTransactionVersion": 1,
                "rewards": False,
            },
        ],
    }).encode("utf-8")
    req = urllib.request.Request(
        rpc_url, data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"getBlock HTTP {exc.code} for slot {slot}") from exc
    if body.get("error") is not None:
        raise RuntimeError(f"getBlock error for slot {slot}: {body['error']}")
    return body.get("result")
