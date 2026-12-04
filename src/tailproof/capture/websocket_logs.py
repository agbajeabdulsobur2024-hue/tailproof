"""Public WebSocket ``logsSubscribe`` capture for Tier 1 programs.

Stdlib-only. Two layers:

1. :class:`StdlibWebSocket` — minimal RFC 6455 client (text frames,
   fragmentation, ping/pong, close). Enough for JSON-RPC over the
   public Solana endpoint; not a general-purpose client.
2. :class:`LogsSubscribeClient` — JSON-RPC ``logsSubscribe`` with a
   ``mentions`` filter per Tier 1 program, reconnect with backoff,
   resubscribe on reconnect, and gap bookkeeping via
   :class:`GapTracker`. Every notification is handed to an
   :class:`EventStore` that appends JSONL and dedupes by
   ``(signature, slot)``.

A notification is one transaction's logs mentioning a Tier 1
program. It is NOT yet a creation event: creation classification
(Raydium pool ``initialize2`` / PumpSwap pool creation) is a
downstream decode step. This layer persists everything the filter
yields so the downstream step can run over a complete local record —
and so a gap is visible as a gap instead of silently absent data.

Creation filtering (``creation_only``): the log stream itself
carries no instruction data — only log lines — so the in-stream
filter is a **log-line marker** match, not a discriminator decode
(see :func:`classify_creation`). A matched notification is a
creation *candidate*; the discriminator decode over
``getTransaction`` remains the authority downstream, and a matched
notification whose transaction errored (``err`` non-null) is still
stored with ``err`` preserved. The marker table is PumpSwap-only:
Raydium AMM V4 never emits an instruction-name log line (verified
live 4 Dec 2026 — see :data:`CREATION_LOG_MARKERS`), so a filtered
run captures PumpSwap creations and zero Raydium creations.
"""

from __future__ import annotations

import base64
import collections
import hashlib
import json
import os
import secrets
import signal
import socket
import ssl
import struct
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from tailproof.liquidity.events import (
    PUMPSWAP_PROGRAM_ID,
    RAYDIUM_AMM_V4_PROGRAM_ID,
)

PUBLIC_WS_URL = "wss://api.mainnet-beta.solana.com"
PUBLIC_HTTP_URL = "https://api.mainnet-beta.solana.com"

TIER1_PROGRAMS: dict[str, str] = {
    "raydium_amm_v4": RAYDIUM_AMM_V4_PROGRAM_ID,
    "pumpswap": PUMPSWAP_PROGRAM_ID,
}

# Commitment for the subscription. "confirmed" is the documented
# default for logsSubscribe and the level the November demonstration
# used; "finalized" would lag creation detection by ~13s+ and is not
# needed for a prospective capture whose downstream step re-checks
# finality via RPC.
COMMITMENT = "confirmed"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Notification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Notification:
    """One ``logsNotification`` result, plus capture metadata.

    ``slot`` is the context slot from the notification. ``block_time``
    is present only when the RPC node includes it (it does not for
    logs notifications on the public endpoint — recorded as None
    rather than invented). ``received_at`` is the local receipt time
    and is the only timestamp this layer guarantees.
    """

    slot: int
    signature: str
    program_id: str
    program_name: str
    subscription_id: int
    session_id: str
    received_at: datetime
    block_time: Optional[int] = None
    err: Optional[dict] = None
    log_count: int = 0
    # Creation kind from the log-line marker filter (see
    # classify_creation), or None when no creation marker matched.
    # This is a candidate flag, not a decoded classification.
    creation_kind: Optional[str] = None
    # Provenance of the record: "live" for notifications received
    # over the WebSocket, "backfilled" for records recovered by the
    # replay/backfill path (see tailproof.capture.recovery). Old
    # JSONL files predate this field and load as "live".
    provenance: str = "live"

    def key(self) -> tuple[str, int]:
        """Dedupe key: a signature is unique per slot."""
        return (self.signature, self.slot)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["received_at"] = iso(self.received_at)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Notification":
        d = dict(d)
        d["received_at"] = datetime.fromisoformat(
            d["received_at"].replace("Z", "+00:00")
        )
        return cls(**d)


def parse_logs_notification(
    message: dict, program_id: str, program_name: str,
    subscription_id: int, session_id: str,
    received_at: Optional[datetime] = None,
) -> Optional[Notification]:
    """Parse one JSON-RPC ``logsNotification`` message.

    Returns None for non-notification messages (subscription
    confirmations, pong equivalents, errors) and for malformed
    notifications. A notification whose transaction errored
    (``err`` non-null) is still returned — the downstream decoder
    decides what an errored transaction means; this layer must not
    silently drop it.
    """
    if message.get("method") != "logsNotification":
        return None
    params = message.get("params") or {}
    result = params.get("result") or {}
    context = result.get("context") or {}
    value = result.get("value") or {}
    signature = value.get("signature")
    slot = context.get("slot")
    if not isinstance(signature, str) or not signature:
        return None
    if not isinstance(slot, int):
        return None
    logs = value.get("logs") or []
    return Notification(
        slot=slot,
        signature=signature,
        program_id=program_id,
        program_name=program_name,
        subscription_id=subscription_id,
        session_id=session_id,
        received_at=received_at or utcnow(),
        block_time=value.get("blockTime"),
        err=value.get("err"),
        log_count=len(logs) if isinstance(logs, list) else 0,
        creation_kind=classify_creation(program_name, logs),
    )


# ---------------------------------------------------------------------------
# Creation filter — log-line markers
# ---------------------------------------------------------------------------

# How a creation is identifiable from the log stream. The
# logsSubscribe notification carries log lines only — no instruction
# data — so the in-stream filter matches the program's own
# instruction-name log line. The discriminator decode (PumpSwap
# create_pool ``e992d18ecf6840bc``; Raydium initialize2 first data
# byte 1 — see tailproof.liquidity.events) remains the downstream
# authority; a marker match is a creation CANDIDATE.
#
# Live status (4 Dec 2026, two 180 s samples, 91,684 + 81,182
# notifications):
# - PumpSwap "Instruction: CreatePool": VERIFIED live. 8 + 11
#   matches, all top-level ``Program pAMMBay… invoke [1]`` followed
#   immediately by the marker line, all err None (sample
#   signatures 2s1ZzVmX85dYzCLBWpLA…, 5VAVXRMVZzeCAkyF8EHf…,
#   2tyV4A3ipzi45oyygbCq…).
# - Raydium "Instruction: Initialize2": NOT A USABLE MARKER, and
#   therefore DELIBERATELY ABSENT from this table. 0 occurrences
#   in 5,330 Raydium notifications (3,229 + 2,101) including 534
#   confirmed AMM V4 invocations, and 0 occurrences of
#   "Instruction: SwapBaseIn" despite swaps being the dominant
#   activity. AMM V4's own log lines in the sampled invocations
#   are only "Program ID: …", "Number of accounts: N", and
#   "ray_log: <base64>" — it never emits an "Instruction: …" line.
#   A hypothetical "Instruction: Initialize2" line in a
#   Raydium-mentioning transaction could only come from another
#   program, so matching it would be a false positive, not a
#   creation. Raydium creations are therefore NOT detectable from
#   the log stream: they need getTransaction discriminator decode
#   (first data byte 1), which at ~12 Raydium notifications/s is
#   not feasible against the public RPC rate limits. OPEN
#   QUESTION: the 57-byte ray_log payload's layout is unknown
#   (first bytes 0x03 / 0x04 in two sampled swaps — not the
#   instruction discriminator); whether it encodes the instruction
#   is UNKNOWN and needs a known initialize2 transaction to test.
#   Consequence: this filter is PumpSwap-only. A filtered soak
#   captures PumpSwap creations and ZERO Raydium creations; that
#   asymmetry is recorded in every summary, not hidden.
# Residual risk (PumpSwap): the match is a substring over the
# whole log array, so a creation invoked via CPI is caught (its
# log line is still emitted), but in principle an unrelated
# program in the same transaction could emit the same instruction
# name. No such collision is known for "CreatePool"; a match is
# therefore a candidate, never proof, and downstream decode
# decides.
CREATION_LOG_MARKERS: dict[str, tuple[str, str]] = {
    # program_name -> (log-line substring, creation_kind)
    "pumpswap": ("Instruction: CreatePool", "create_pool"),
}


def classify_creation(program_name: str, logs) -> Optional[str]:
    """Return the creation kind if ``logs`` contains the program's
    creation-instruction log line, else None.

    ``logs`` is the ``value.logs`` array of a logsNotification.
    Non-list input and unknown programs return None. A failed
    transaction still matches — the instruction-name line is logged
    at entry, before the failure — so callers must check ``err``
    before treating a match as a successful creation.
    """
    marker = CREATION_LOG_MARKERS.get(program_name)
    if marker is None or not isinstance(logs, list):
        return None
    needle, kind = marker
    for line in logs:
        if isinstance(line, str) and needle in line:
            return kind
    return None


# ---------------------------------------------------------------------------
# EventStore — JSONL append + dedupe
# ---------------------------------------------------------------------------


# Bound on the in-memory dedupe set, per program. The set exists to
# absorb resubscribe replays (seconds of traffic) and within-session
# duplicates; it must not grow without bound over a long run. A
# filtered (--creation-only) 7-day soak holds ~20k-40k keys, far
# below this cap; an unfiltered 7-day run would hold ~200-350M keys
# (tens of GB) and is infeasible on memory alone — which is one
# reason a soak, if ever run, must be --creation-only. Keys evicted
# past the cap are counted (``evicted``); a replay of an evicted key
# would be re-stored as a new record, so the cap is deliberately far
# above any plausible replay window (replays cover seconds).
DEFAULT_MAX_SEEN_PER_PROGRAM = 250_000


class EventStore:
    """Append-only JSONL store with dedupe by (signature, slot).

    One file per program (``<program_name>.jsonl``) under ``out_dir``.
    Seen keys are loaded from the existing files on init, so a
    restart does not re-store notifications replayed after a
    resubscribe. Duplicates are counted, not stored. The in-memory
    seen set is bounded (``max_seen_per_program``): the oldest keys
    are evicted past the cap, and evictions are counted — the JSONL
    files themselves remain the complete durable record.
    """

    def __init__(
        self,
        out_dir: str | Path,
        max_seen_per_program: int = DEFAULT_MAX_SEEN_PER_PROGRAM,
    ):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.max_seen_per_program = max_seen_per_program
        self._seen: dict[str, collections.OrderedDict[tuple[str, int], None]] = {}
        self._lock = threading.Lock()
        self.stored = 0
        self.duplicates = 0
        self.evicted = 0
        for name in TIER1_PROGRAMS:
            seen: collections.OrderedDict[tuple[str, int], None] = collections.OrderedDict()
            path = self._path(name)
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    try:
                        rec = json.loads(line)
                        key = (rec["signature"], int(rec["slot"]))
                    except (KeyError, ValueError, TypeError):
                        continue
                    if key not in seen:
                        seen[key] = None
                        if len(seen) > self.max_seen_per_program:
                            seen.popitem(last=False)
                            self.evicted += 1
            self._seen[name] = seen
            self.stored += len(seen)

    def _path(self, program_name: str) -> Path:
        return self.out_dir / f"{program_name}.jsonl"

    def add(self, note: Notification) -> str:
        """Store ``note`` unless already seen. Returns "stored" or "duplicate"."""
        with self._lock:
            seen = self._seen.setdefault(note.program_name, collections.OrderedDict())
            if note.key() in seen:
                self.duplicates += 1
                return "duplicate"
            seen[note.key()] = None
            if len(seen) > self.max_seen_per_program:
                seen.popitem(last=False)
                self.evicted += 1
            with self._path(note.program_name).open(
                "a", encoding="utf-8"
            ) as fh:
                fh.write(json.dumps(note.to_dict()) + "\n")
            self.stored += 1
            return "stored"

    def stats(self) -> dict:
        return {"stored": self.stored, "duplicates": self.duplicates}


# ---------------------------------------------------------------------------
# DurableGapStore — incremental, crash-safe persistence for gap/session
# accounting (capture-gap fix, 4 Dec 2026)
# ---------------------------------------------------------------------------


class DurableGapStore:
    """Durable, incremental persistence for gap/session accounting.

    The pre-fix design wrote ``gaps.json``, ``sessions.jsonl`` and
    ``summary.json`` only on a clean return of ``run_capture`` — so
    any interruption (SIGTERM, SIGKILL, Ctrl-C, VM replacement) lost
    the entire gap record for that process lifetime. This store
    writes state as it happens, so a kill at any instant leaves at
    most the in-flight notification unwritten:

    - ``sessions.jsonl`` — consolidated session records, rewritten
      atomically on every session start/end.
    - ``gaps.jsonl`` — append-only, one line per finalised gap.
    - ``gaps.json`` — consolidated gap report, rewritten atomically
      on every gap finalisation (same content as the shutdown report).
    - ``pending_gap.json`` — the currently open (unfinalised) gap, or
      absent when there is none. Rewritten atomically on change.
    - ``summary.json`` — rewritten atomically on every mutation and
      periodically by the runner.

    Atomic rewrite = write a temp file in the same directory, flush,
    fsync, ``os.replace``. Append = open in append mode, write one
    line, flush, fsync. A torn write can therefore leave either the
    old or the new content, never a half-written file.
    """

    def __init__(self, out_dir: str | Path):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_path = self.out_dir / "sessions.jsonl"
        self.gaps_path = self.out_dir / "gaps.jsonl"
        self.gaps_report_path = self.out_dir / "gaps.json"
        self.pending_path = self.out_dir / "pending_gap.json"
        self.summary_path = self.out_dir / "summary.json"

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        tmp = path.with_name(path.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)

    @staticmethod
    def _append_line(path: Path, record: dict) -> None:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def write_sessions(self, sessions: list[dict]) -> None:
        self._atomic_write(
            self.sessions_path,
            "".join(json.dumps(s) + "\n" for s in sessions),
        )

    def append_gap(self, gap: dict) -> None:
        self._append_line(self.gaps_path, gap)

    def write_gaps_report(self, gaps: list[dict]) -> None:
        self._atomic_write(
            self.gaps_report_path, json.dumps(gaps, indent=2)
        )

    def write_pending_gap(self, pending: Optional[dict]) -> None:
        if pending is None:
            try:
                self.pending_path.unlink()
            except FileNotFoundError:
                pass
            return
        self._atomic_write(self.pending_path, json.dumps(pending, indent=2))

    def write_summary(self, summary: dict) -> None:
        self._atomic_write(self.summary_path, json.dumps(summary, indent=2))

    @staticmethod
    def _read_jsonl(path: Path) -> list[dict]:
        if not path.exists():
            return []
        records: list[dict] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                records.append(rec)
        return records

    def load_sessions(self) -> list[dict]:
        return self._read_jsonl(self.sessions_path)

    def load_gaps(self) -> list[dict]:
        return self._read_jsonl(self.gaps_path)

    def load_pending_gap(self) -> Optional[dict]:
        if not self.pending_path.exists():
            return None
        try:
            rec = json.loads(self.pending_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return rec if isinstance(rec, dict) else None

    def load_summary(self) -> Optional[dict]:
        if not self.summary_path.exists():
            return None
        try:
            rec = json.loads(self.summary_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return rec if isinstance(rec, dict) else None

    def scan_event_bounds(self) -> tuple[Optional[int], Optional[datetime]]:
        """Scan event JSONL files for (max slot, last received_at).

        Used only when no summary exists to restore them from (a
        process that died inside the first flush interval).
        Line-by-line so memory stays flat; for a filtered run the
        files are small.
        """
        max_slot: Optional[int] = None
        last_at: Optional[datetime] = None
        for name in TIER1_PROGRAMS:
            path = self.out_dir / f"{name}.jsonl"
            if not path.exists():
                continue
            try:
                fh = path.open("r", encoding="utf-8")
            except OSError:
                continue
            with fh:
                for line in fh:
                    if not line.strip():
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    slot = rec.get("slot")
                    if isinstance(slot, int) and (
                        max_slot is None or slot > max_slot
                    ):
                        max_slot = slot
                    at = rec.get("received_at")
                    if isinstance(at, str):
                        try:
                            dt = datetime.fromisoformat(
                                at.replace("Z", "+00:00")
                            )
                        except ValueError:
                            continue
                        if last_at is None or dt > last_at:
                            last_at = dt
        return max_slot, last_at


# ---------------------------------------------------------------------------
# GapTracker — connection sessions and unobserved windows
# ---------------------------------------------------------------------------


@dataclass
class Gap:
    """An unobserved window: connection down between two sessions.

    ``last_slot_before`` / ``first_slot_after`` bound the window in
    slot space. They do NOT bound the number of missed events: any
    number of matching transactions may have landed in the window,
    and the public endpoint offers no replay to recover them. A gap
    is therefore reported as "unknown count, unrecoverable", never
    as zero missed events.

    ``reconciled`` marks a gap whose session end was reconstructed
    on restart (the previous process died without a clean shutdown,
    so ``ended_at`` is estimated from the last observed event, not
    measured — see :meth:`GapTracker.load_prior_state`).
    """

    ended_session_id: str
    ended_at: str
    resumed_at: str
    downtime_seconds: float
    last_slot_before: Optional[int]
    first_slot_after: Optional[int]
    reason: str
    reconciled: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


class GapTracker:
    """Tracks sessions and the gaps between them.

    A gap opens when a session ends (drop, error, clean close) and
    closes when the next session's first notification arrives — or
    when the next session is established if no notification ever
    arrives (then ``first_slot_after`` stays None and the gap is
    "open-ended: no post-gap notification observed yet").

    With a :class:`DurableGapStore`, every session start/end and
    every gap finalisation is persisted immediately, and prior
    state is loaded and reconciled on construction — so the record
    accumulates across process lifetimes instead of resetting, and
    a process that died mid-session is reconciled on the next start
    (see :meth:`load_prior_state`). Without a store the tracker
    behaves exactly as before (in-memory only).
    """

    def __init__(self, store: Optional[DurableGapStore] = None) -> None:
        self._lock = threading.Lock()
        self.sessions: list[dict] = []
        self.gaps: list[Gap] = []
        self._max_slot: Optional[int] = None
        self._current_session: Optional[str] = None
        self._pending_gap: Optional[dict] = None
        self.slot_regressions = 0  # notification slot < max slot seen
        self._last_event_at: Optional[datetime] = None
        self._store = store
        # Reconciliation report from loading prior durable state
        # (empty when no store, or when no prior state existed).
        self.reconciliation: dict = {
            "sessions_loaded": 0,
            "gaps_loaded": 0,
            "pending_gap_restored": False,
            "sessions_reconciled": 0,
            "reconciled_session_ids": [],
            "pending_gap_restored_from_session": False,
        }
        if store is not None:
            self.load_prior_state()

    # -- durable persistence (no-op without a store) ---------------------
    def _persist_sessions(self) -> None:
        if self._store is not None:
            self._store.write_sessions(self.sessions)

    def _persist_gap(self, gap: Gap) -> None:
        if self._store is not None:
            self._store.append_gap(gap.to_dict())
            self._store.write_gaps_report([g.to_dict() for g in self.gaps])

    def _persist_pending(self) -> None:
        if self._store is not None:
            self._store.write_pending_gap(self._pending_gap)

    # -- load + reconcile -------------------------------------------------
    def load_prior_state(self) -> dict:
        """Load sessions/gaps/pending gap from the durable store and
        reconcile unfinished sessions.

        An unfinished session (``ended_at`` None) means its process
        died without a clean shutdown — SIGKILL, VM replacement, or
        a kill between the session start and any session end. It is
        closed with ``ended_at`` estimated from the last observed
        event (never later than that; the true end is unknown, so
        the downtime that follows is a lower bound), marked
        ``reconciled``, and a pending gap is opened for it. A
        pending gap left by a clean stop is restored as-is: the
        interval between a clean stop and the next start is
        unobserved time, and it finalises honestly when the next
        session's first notification arrives.

        Also repairs the narrow window where a process died during
        ``session_ended`` after the session record was written but
        before the pending gap was persisted: if the latest ended
        session has no finalised gap referencing it and no pending
        gap was restored, a pending gap is synthesised from the
        session record itself.
        """
        store = self._store
        assert store is not None
        rep = self.reconciliation
        sessions = store.load_sessions()
        gaps = store.load_gaps()
        pending = store.load_pending_gap()
        summary = store.load_summary()
        self.sessions = [dict(s) for s in sessions]
        self.gaps = []
        for g in gaps:
            try:
                self.gaps.append(Gap(**{k: v for k, v in g.items()
                                        if k in Gap.__dataclass_fields__}))
            except TypeError:
                continue
        rep["sessions_loaded"] = len(self.sessions)
        rep["gaps_loaded"] = len(self.gaps)
        if summary is not None:
            gap_report = summary.get("gaps") or {}
            if isinstance(gap_report.get("max_slot"), int):
                self._max_slot = gap_report["max_slot"]
            if isinstance(gap_report.get("slot_regressions"), int):
                self.slot_regressions = gap_report["slot_regressions"]
            last_ev = summary.get("last_event_received_at")
            if isinstance(last_ev, str):
                try:
                    self._last_event_at = datetime.fromisoformat(
                        last_ev.replace("Z", "+00:00")
                    )
                except ValueError:
                    pass
        # Fallback when no summary exists (died inside the first
        # flush interval): recover the bounds from the event files
        # themselves, which are append-written per event.
        if self._max_slot is None or self._last_event_at is None:
            scanned_slot, scanned_at = store.scan_event_bounds()
            if self._max_slot is None:
                self._max_slot = scanned_slot
            if self._last_event_at is None:
                self._last_event_at = scanned_at
        if pending is not None:
            self._pending_gap = dict(pending)
            rep["pending_gap_restored"] = True
        # Reconcile unfinished sessions (process died mid-session).
        for s in self.sessions:
            if s.get("ended_at") is not None:
                continue
            started = s.get("started_at")
            try:
                started_dt = datetime.fromisoformat(
                    str(started).replace("Z", "+00:00")
                )
            except (ValueError, TypeError):
                started_dt = utcnow()
            est = self._last_event_at or started_dt
            if est < started_dt:
                est = started_dt
            s["ended_at"] = iso(est)
            s["reason"] = (
                "process ended without clean shutdown (reconciled on restart)"
            )
            s["reconciled"] = True
            s["ended_at_source"] = "last_event_received_at"
            rep["sessions_reconciled"] += 1
            rep["reconciled_session_ids"].append(s.get("session_id"))
            if self._pending_gap is None:
                self._pending_gap = {
                    "ended_session_id": s.get("session_id"),
                    "ended_at": iso(est),
                    "resumed_at": None,
                    "last_slot_before": self._max_slot,
                    "first_slot_after": None,
                    "reason": (
                        "process ended without clean shutdown "
                        "(reconciled on restart)"
                    ),
                    "reconciled": True,
                }
        # Repair a pending gap lost mid-persist during session_ended.
        if self._pending_gap is None and self.sessions:
            last = self.sessions[-1]
            if last.get("ended_at") is not None:
                ended_id = last.get("session_id")
                covered = any(
                    g.ended_session_id == ended_id for g in self.gaps
                )
                if not covered and last.get("reason") != "stopped":
                    self._pending_gap = {
                        "ended_session_id": ended_id,
                        "ended_at": last["ended_at"],
                        "resumed_at": None,
                        "last_slot_before": self._max_slot,
                        "first_slot_after": None,
                        "reason": (
                            last.get("reason", "connection dropped")
                            + " (pending gap restored from session record; "
                            "persist interrupted)"
                        ),
                    }
                    rep["pending_gap_restored_from_session"] = True
        if rep["sessions_reconciled"] or rep["pending_gap_restored_from_session"]:
            self._persist_sessions()
            self._persist_pending()
        return rep

    def session_started(self, session_id: str, at: Optional[datetime] = None) -> None:
        at = at or utcnow()
        with self._lock:
            self._current_session = session_id
            self.sessions.append(
                {"session_id": session_id, "started_at": iso(at), "ended_at": None}
            )
            if self._pending_gap is not None:
                self._pending_gap["resumed_at"] = iso(at)
                # first_slot_after filled by the next notification.
            self._persist_sessions()
            self._persist_pending()

    def session_ended(
        self, session_id: str, reason: str, at: Optional[datetime] = None
    ) -> None:
        at = at or utcnow()
        with self._lock:
            for s in self.sessions:
                if s["session_id"] == session_id and s["ended_at"] is None:
                    s["ended_at"] = iso(at)
                    s["reason"] = reason
            if self._current_session == session_id:
                self._current_session = None
            # A previous gap that resumed but never saw a notification
            # is finalised open-ended before opening a new one.
            if (
                self._pending_gap is not None
                and self._pending_gap["resumed_at"] is not None
            ):
                self._finalise_pending_gap()
            self._pending_gap = {
                "ended_session_id": session_id,
                "ended_at": iso(at),
                "resumed_at": None,
                "last_slot_before": self._max_slot,
                "first_slot_after": None,
                "reason": reason,
            }
            self._persist_sessions()
            self._persist_pending()

    def _finalise_pending_gap(self) -> None:
        """Append the pending gap. Caller must hold the lock and must
        have checked ``resumed_at`` is set."""
        pg = self._pending_gap
        assert pg is not None and pg["resumed_at"] is not None
        gap = Gap(
            ended_session_id=pg["ended_session_id"],
            ended_at=pg["ended_at"],
            resumed_at=pg["resumed_at"],
            downtime_seconds=(
                datetime.fromisoformat(pg["resumed_at"].replace("Z", "+00:00"))
                - datetime.fromisoformat(pg["ended_at"].replace("Z", "+00:00"))
            ).total_seconds(),
            last_slot_before=pg["last_slot_before"],
            first_slot_after=pg["first_slot_after"],
            reason=pg["reason"],
            reconciled=bool(pg.get("reconciled", False)),
        )
        self.gaps.append(gap)
        self._pending_gap = None
        self._persist_gap(gap)
        self._persist_pending()

    def note_notification(self, note: Notification) -> None:
        with self._lock:
            self._last_event_at = note.received_at
            if self._max_slot is not None and note.slot < self._max_slot:
                self.slot_regressions += 1
            if self._max_slot is None or note.slot > self._max_slot:
                self._max_slot = note.slot
            if self._pending_gap is not None:
                if self._pending_gap["resumed_at"] is not None:
                    self._pending_gap["first_slot_after"] = note.slot
                    self._finalise_pending_gap()
                # else: session ended but no new session yet; keep pending.

    def close_pending_gap_without_notification(
        self, at: Optional[datetime] = None
    ) -> None:
        """Close a pending gap at session start when no notification
        has arrived yet (gap stays open-ended on first_slot_after)."""
        at = at or utcnow()
        with self._lock:
            if self._pending_gap is not None and self._pending_gap["resumed_at"] is not None:
                self._finalise_pending_gap()

    def report(self) -> dict:
        with self._lock:
            return {
                "sessions": len(self.sessions),
                "gaps": [g.to_dict() for g in self.gaps],
                "pending_gap": self._pending_gap,
                "max_slot": self._max_slot,
                "slot_regressions": self.slot_regressions,
                "last_event_received_at": (
                    iso(self._last_event_at) if self._last_event_at else None
                ),
            }


# ---------------------------------------------------------------------------
# StdlibWebSocket — minimal RFC 6455 client
# ---------------------------------------------------------------------------


class WebSocketError(Exception):
    pass


class StdlibWebSocket:
    """Minimal WebSocket client over stdlib socket+ssl.

    Supports ``ws://`` and ``wss://``, text frames (including
    fragmented and 64-bit lengths), server ping -> client pong, and
    close frames. Binary frames raise :class:`WebSocketError` —
    the Solana endpoint sends text only.
    """

    def __init__(self, url: str, timeout: float = 30.0):
        self.url = url
        self.timeout = timeout
        self._sock: Optional[socket.socket] = None
        self._buf = bytearray()
        self._frag_parts: list[bytes] = []
        self._frag_opcode: Optional[int] = None

    # -- connection ------------------------------------------------------
    def _connect_via_proxy(self, host: str, port: int) -> socket.socket:
        """Open a TCP connection, tunnelling through the HTTPS proxy
        named by the environment when one is configured.

        This VM's egress goes through an HTTP proxy; a direct TLS
        handshake to the public endpoint fails there (the sandbox
        answers plain bytes). The proxy address and any credentials
        come from the environment and are never logged.
        """
        from urllib.parse import urlparse

        proxy_url = (
            os.environ.get("https_proxy")
            or os.environ.get("HTTPS_PROXY")
            or os.environ.get("all_proxy")
            or os.environ.get("ALL_PROXY")
        )
        if not proxy_url:
            return socket.create_connection((host, port), timeout=self.timeout)
        parts = urlparse(proxy_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return socket.create_connection((host, port), timeout=self.timeout)
        no_proxy = os.environ.get("no_proxy", "") or os.environ.get("NO_PROXY", "")
        if any(
            host == entry.strip() or host.endswith("." + entry.strip())
            for entry in no_proxy.split(",")
            if entry.strip()
        ):
            return socket.create_connection((host, port), timeout=self.timeout)
        raw = socket.create_connection(
            (parts.hostname, parts.port or 3128), timeout=self.timeout
        )
        req = (
            f"CONNECT {host}:{port} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
        )
        if parts.username:
            from urllib.parse import unquote

            creds = unquote(parts.username or "")
            if parts.password:
                creds += ":" + unquote(parts.password)
            req += "Proxy-Authorization: Basic " + base64.b64encode(
                creds.encode()
            ).decode() + "\r\n"
        req += "\r\n"
        raw.sendall(req.encode())
        raw.settimeout(self.timeout)
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = raw.recv(4096)
            if not chunk:
                raise WebSocketError("proxy CONNECT: connection closed")
            resp += chunk
        status = resp.split(b"\r\n", 1)[0].decode(errors="replace")
        if " 200" not in status:
            raise WebSocketError(f"proxy CONNECT failed: {status}")
        return raw

    def connect(self) -> None:
        from urllib.parse import urlparse

        parts = urlparse(self.url)
        if parts.scheme not in ("ws", "wss"):
            raise WebSocketError(f"unsupported scheme: {parts.scheme}")
        host = parts.hostname or ""
        port = parts.port or (443 if parts.scheme == "wss" else 80)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        raw = self._connect_via_proxy(host, port)
        if parts.scheme == "wss":
            ctx = ssl.create_default_context()
            raw = ctx.wrap_socket(raw, server_hostname=host)
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        raw.sendall(req.encode())
        raw.settimeout(self.timeout)
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = raw.recv(4096)
            if not chunk:
                raise WebSocketError("handshake: connection closed")
            resp += chunk
        head, _, tail = resp.partition(b"\r\n\r\n")
        # The handshake read may have over-read into the first frames;
        # keep the remainder for the frame reader.
        self._buf = bytearray(tail)
        status = head.split(b"\r\n", 1)[0].decode(errors="replace")
        if "101" not in status:
            raise WebSocketError(f"handshake failed: {status}")
        accept_expected = base64.b64encode(
            hashlib.sha1(
                (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
            ).digest()
        ).decode()
        headers = resp.decode(errors="replace").lower()
        if accept_expected.lower() not in headers:
            raise WebSocketError("handshake: bad Sec-WebSocket-Accept")
        self._sock = raw

    # -- sending ---------------------------------------------------------
    def send_text(self, text: str) -> None:
        if self._sock is None:
            raise WebSocketError("not connected")
        payload = text.encode("utf-8")
        header = bytearray([0x81])  # FIN + text opcode
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", length)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", length)
        mask = secrets.token_bytes(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def close(self) -> None:
        if self._sock is None:
            return
        try:
            self._sock.sendall(bytes([0x88, 0x80]) + secrets.token_bytes(4))
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass
        self._sock = None

    # -- receiving -------------------------------------------------------
    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            if self._sock is None:
                raise WebSocketError("not connected")
            chunk = self._sock.recv(65536)
            if not chunk:
                raise WebSocketError("connection closed by peer")
            self._buf += chunk
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def recv_message(self, timeout: Optional[float] = None) -> Optional[str]:
        """Return the next complete text message, or None on timeout.

        ``timeout=None`` waits up to ``self.timeout``. Server pings
        are answered with pongs transparently. A close frame raises
        :class:`WebSocketError`.
        """
        if self._sock is None:
            raise WebSocketError("not connected")
        self._sock.settimeout(self.timeout if timeout is None else timeout)
        while True:
            try:
                b1, b2 = self._read_exact(2)
            except socket.timeout:
                return None
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            payload = self._read_exact(length)
            if mask is not None:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x9:  # ping -> pong
                self._send_frame(0xA, payload)
                continue
            if opcode == 0x8:  # close
                raise WebSocketError("close frame received")
            if opcode == 0x2:
                raise WebSocketError("binary frame not supported")
            if opcode == 0x0:  # continuation
                if self._frag_opcode is None:
                    raise WebSocketError("continuation without start")
                self._frag_parts.append(payload)
                if fin:
                    data = b"".join(self._frag_parts)
                    self._frag_parts, self._frag_opcode = [], None
                    return data.decode("utf-8")
                continue
            if opcode == 0x1:  # text
                if fin:
                    return payload.decode("utf-8")
                self._frag_parts = [payload]
                self._frag_opcode = opcode
                continue
            # Unknown control frame: ignore.

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        if self._sock is None:
            return
        header = bytearray([0x80 | opcode, 0x80 | len(payload)])
        mask = secrets.token_bytes(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)


# ---------------------------------------------------------------------------
# LogsSubscribeClient
# ---------------------------------------------------------------------------


@dataclass
class CaptureStats:
    sessions_started: int = 0
    reconnects: int = 0
    notifications_received: int = 0
    stored: int = 0
    duplicates: int = 0
    errors: list[str] = field(default_factory=list)
    # Creation filter (counts cover ALL received notifications,
    # whether or not creation_only is on).
    creation_matched: int = 0
    creation_by_program: dict[str, int] = field(default_factory=dict)
    creation_errored: int = 0  # matched but transaction err non-null
    filtered_out: int = 0  # received but not stored (creation_only only)


class LogsSubscribeClient:
    """Subscribe to Tier 1 program logs; reconnect and resubscribe.

    ``ws_factory`` builds a fresh connection per attempt (injectable
    for tests). ``on_notification`` receives each parsed
    :class:`Notification`. The client owns session ids and gap
    bookkeeping; the caller owns persistence via the callback.
    """

    def __init__(
        self,
        ws_url: str = PUBLIC_WS_URL,
        programs: Optional[dict[str, str]] = None,
        ws_factory: Optional[Callable[[str], StdlibWebSocket]] = None,
        gap_tracker: Optional[GapTracker] = None,
        max_reconnects: Optional[int] = None,
        base_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 60.0,
        creation_only: bool = False,
    ):
        self.ws_url = ws_url
        self.programs = programs or dict(TIER1_PROGRAMS)
        self.ws_factory = ws_factory or (lambda url: StdlibWebSocket(url))
        self.gaps = gap_tracker or GapTracker()
        self.max_reconnects = max_reconnects
        self.base_backoff = base_backoff_seconds
        self.max_backoff = max_backoff_seconds
        self.creation_only = creation_only
        self.stats = CaptureStats()
        self._request_id = 0
        self._sub_by_request: dict[int, str] = {}  # request id -> program name
        self._program_by_sub: dict[int, str] = {}  # subscription id -> program name
        self._stop = False
        # Set by stop(); the reconnect backoff waits on it so a
        # SIGTERM/SIGINT shutdown is prompt instead of sleeping out
        # the full backoff (up to 60 s).
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop = True
        self._stop_event.set()

    def _next_request_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _subscribe_all(self, ws: StdlibWebSocket) -> None:
        for name, program_id in self.programs.items():
            rid = self._next_request_id()
            self._sub_by_request[rid] = name
            ws.send_text(json.dumps({
                "jsonrpc": "2.0",
                "id": rid,
                "method": "logsSubscribe",
                "params": [
                    {"mentions": [program_id]},
                    {"commitment": COMMITMENT},
                ],
            }))

    def _handle_message(
        self, raw: str, session_id: str,
        on_notification: Callable[[Notification], None],
    ) -> None:
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            self.stats.errors.append("unparseable message")
            return
        if "id" in message and "result" in message:
            # Subscription confirmation.
            name = self._sub_by_request.pop(message["id"], None)
            if name is not None and isinstance(message["result"], int):
                self._program_by_sub[message["result"]] = name
            return
        if message.get("method") == "logsNotification":
            params = message.get("params") or {}
            sub_id = params.get("subscription")
            name = self._program_by_sub.get(sub_id)
            if name is None:
                self.stats.errors.append(f"notification for unknown subscription {sub_id}")
                return
            note = parse_logs_notification(
                message, self.programs[name], name, sub_id, session_id
            )
            if note is None:
                self.stats.errors.append("malformed logsNotification")
                return
            self.stats.notifications_received += 1
            # Gap/slot bookkeeping sees EVERY notification, filtered
            # or not: a creation-only run must still bound its gaps
            # in slot space from the full stream.
            self.gaps.note_notification(note)
            if note.creation_kind is not None:
                self.stats.creation_matched += 1
                self.stats.creation_by_program[note.program_name] = (
                    self.stats.creation_by_program.get(note.program_name, 0) + 1
                )
                if note.err is not None:
                    self.stats.creation_errored += 1
            if self.creation_only and note.creation_kind is None:
                self.stats.filtered_out += 1
                return
            on_notification(note)
            return
        if "error" in message:
            self.stats.errors.append(f"rpc error: {message['error']}")

    def run(
        self,
        on_notification: Callable[[Notification], None],
        duration_seconds: Optional[float] = None,
    ) -> CaptureStats:
        """Run until ``duration_seconds`` elapses, ``stop()`` is called,
        or reconnects are exhausted. Returns final stats."""
        started = time.monotonic()
        attempt = 0
        while not self._stop:
            if duration_seconds is not None and time.monotonic() - started >= duration_seconds:
                break
            if (
                self.max_reconnects is not None
                and attempt > self.max_reconnects
            ):
                break
            session_id = str(uuid.uuid4())
            ws = self.ws_factory(self.ws_url)
            try:
                ws.connect()
            except Exception as exc:  # noqa: BLE001 — reconnect on any failure
                self.stats.errors.append(f"connect failed: {exc}")
                attempt += 1
                if attempt > 0:
                    self.stats.reconnects += 1
                self._sleep_backoff(attempt, duration_seconds, started)
                continue
            self.stats.sessions_started += 1
            self.gaps.session_started(session_id)
            # NOTE: do NOT finalise a pending gap here. It stays pending
            # until the first post-gap notification arrives, so the gap
            # records its first_slot_after; run_capture() finalises any
            # gap still pending at shutdown as open-ended.
            self._sub_by_request.clear()
            self._program_by_sub.clear()
            try:
                self._subscribe_all(ws)
                while not self._stop:
                    if duration_seconds is not None and time.monotonic() - started >= duration_seconds:
                        break
                    try:
                        raw = ws.recv_message(timeout=5.0)
                    except (WebSocketError, OSError, socket.timeout) as exc:
                        self.stats.errors.append(f"recv failed: {exc}")
                        break
                    if raw is None:
                        continue  # idle timeout; keep waiting
                    self._handle_message(raw, session_id, on_notification)
            finally:
                try:
                    ws.close()
                except Exception:  # noqa: BLE001 — close is best-effort
                    pass
                if not self._stop and not (
                    duration_seconds is not None
                    and time.monotonic() - started >= duration_seconds
                ):
                    self.gaps.session_ended(session_id, reason="connection dropped")
                    attempt += 1
                    self.stats.reconnects += 1
                    self._sleep_backoff(attempt, duration_seconds, started)
                else:
                    self.gaps.session_ended(session_id, reason="stopped")
        return self.stats

    def _sleep_backoff(
        self, attempt: int, duration_seconds: Optional[float], started: float
    ) -> None:
        delay = min(self.base_backoff * (2 ** max(0, attempt - 1)), self.max_backoff)
        if duration_seconds is not None:
            delay = min(delay, max(0.0, duration_seconds - (time.monotonic() - started)))
        if delay > 0:
            # Interruptible: stop() sets the event, so a shutdown
            # signal ends the backoff immediately instead of
            # sleeping it out.
            self._stop_event.wait(delay)


# ---------------------------------------------------------------------------
# Runner — ties client + store + gap report together
# ---------------------------------------------------------------------------


def run_capture(
    out_dir: str | Path,
    duration_seconds: Optional[float] = None,
    ws_url: str = PUBLIC_WS_URL,
    programs: Optional[dict[str, str]] = None,
    ws_factory: Optional[Callable[[str], StdlibWebSocket]] = None,
    max_reconnects: Optional[int] = None,
    creation_only: bool = False,
    summary_flush_seconds: float = 300.0,
    max_seen_per_program: int = DEFAULT_MAX_SEEN_PER_PROGRAM,
) -> dict:
    """Run a capture session and write ``events`` + ``summary.json``.

    Files under ``out_dir``: ``<program>.jsonl`` (notifications),
    ``sessions.jsonl`` (one record per session), ``gaps.jsonl``
    (one record per finalised gap), ``gaps.json`` (consolidated gap
    report), ``pending_gap.json`` (the open gap, if any),
    ``summary.json`` (stats + gap report).

    Durability (capture-gap fix, 4 Dec 2026): sessions, gaps and
    the pending gap are persisted incrementally as they happen, and
    ``summary.json`` is rewritten periodically (every
    ``summary_flush_seconds``) and at shutdown — so SIGTERM,
    SIGINT (Ctrl-C) and SIGKILL leave an accurate gap record, not
    an empty directory. A restart into the same ``out_dir`` loads
    the prior record and reconciles any unfinished session (see
    :meth:`GapTracker.load_prior_state`). SIGTERM/SIGINT/SIGHUP are
    handled (main thread only) by stopping the client cleanly; a
    KeyboardInterrupt raised anywhere else is caught the same way.
    Shutdown latency after a signal is bounded by the socket
    receive timeout (5 s) or a connect attempt (30 s).

    With ``creation_only`` only creation-candidate notifications
    (log-marker matches) are stored; every received notification
    still counts in the summary, so the creation fraction is
    recoverable from ``summary.json`` alone.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    store = EventStore(out, max_seen_per_program=max_seen_per_program)
    gap_store = DurableGapStore(out)
    gaps = GapTracker(store=gap_store)
    client = LogsSubscribeClient(
        ws_url=ws_url, programs=programs, ws_factory=ws_factory,
        gap_tracker=gaps, max_reconnects=max_reconnects,
        creation_only=creation_only,
    )
    state = {"finalised": False, "interrupted": False, "signal": None}

    def build_summary() -> dict:
        gap_report = gaps.report()
        return {
            "ws_url": ws_url,
            "programs": programs or dict(TIER1_PROGRAMS),
            "commitment": COMMITMENT,
            "creation_only": creation_only,
            "durable_gap_tracking": True,
            "sessions_started": client.stats.sessions_started,
            "reconnects": client.stats.reconnects,
            "notifications_received": client.stats.notifications_received,
            "stored": store.stats()["stored"],
            "duplicates": store.stats()["duplicates"],
            "dedupe_evicted": store.evicted,
            "creation_matched": client.stats.creation_matched,
            "creation_by_program": client.stats.creation_by_program,
            "creation_errored": client.stats.creation_errored,
            "filtered_out": client.stats.filtered_out,
            # Bytes of stored event JSONL (per-program files only) — the
            # number the storage projection is built from.
            "event_jsonl_bytes": sum(
                (out / f"{name}.jsonl").stat().st_size
                for name in (programs or TIER1_PROGRAMS)
                if (out / f"{name}.jsonl").exists()
            ),
            "errors": client.stats.errors,
            "gaps": gap_report,
            "last_event_received_at": gap_report["last_event_received_at"],
            "reconciliation": gaps.reconciliation,
            "interrupted": state["interrupted"],
            "interrupt_signal": state["signal"],
            "generated_at": iso(utcnow()),
        }

    def finalise() -> dict:
        """Write every output file once (idempotent). Returns summary."""
        if state["finalised"]:
            return gap_store.load_summary() or build_summary()
        state["finalised"] = True
        # A gap whose resumed session never delivered a notification is
        # recorded open-ended (first_slot_after None), not dropped.
        gaps.close_pending_gap_without_notification()
        summary = build_summary()
        gap_store.write_gaps_report(summary["gaps"]["gaps"])
        gap_store.write_sessions(gaps.sessions)
        gap_store.write_pending_gap(summary["gaps"]["pending_gap"])
        gap_store.write_summary(summary)
        return summary

    def on_notification(note: Notification) -> None:
        store.add(note)

    # -- periodic summary flush (background thread) ---------------------
    # Notification-driven flushing is not enough: a burst of events
    # followed by idleness would never flush, so a SIGKILL in the
    # idle period would leave no summary at all. A daemon thread
    # rewrites summary.json every ``summary_flush_seconds``
    # regardless of traffic; it is best-effort (a concurrent
    # snapshot may lag the counters by one interval) and the
    # shutdown finalise below is authoritative.
    stop_flush = threading.Event()
    flush_thread: Optional[threading.Thread] = None

    def _periodic_flush() -> None:
        while not stop_flush.wait(
            summary_flush_seconds if summary_flush_seconds > 0 else 3600.0
        ):
            try:
                gap_store.write_summary(build_summary())
            except Exception:  # noqa: BLE001 — flush is best-effort
                pass

    if summary_flush_seconds is not None and summary_flush_seconds > 0:
        flush_thread = threading.Thread(target=_periodic_flush, daemon=True)
        flush_thread.start()

    # -- graceful shutdown on signals (main thread only) ----------------
    prev_handlers: dict = {}

    def _signal_handler(signum, _frame):  # noqa: ANN001, ANN202
        state["interrupted"] = True
        state["signal"] = signum
        client.stop()

    handled_signals = [signal.SIGTERM, signal.SIGINT]
    if hasattr(signal, "SIGHUP"):
        handled_signals.append(signal.SIGHUP)
    installed = False
    if threading.current_thread() is threading.main_thread():
        for sig in handled_signals:
            try:
                prev_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _signal_handler)
                installed = True
            except (ValueError, OSError, RuntimeError):
                continue
    try:
        try:
            client.run(on_notification, duration_seconds=duration_seconds)
        except KeyboardInterrupt:
            # Raised despite the SIGINT handler (e.g. a signal that
            # arrived before installation, or a non-main-thread run):
            # same graceful path, not a bare 130 with no summary.
            state["interrupted"] = True
            client.stop()
    finally:
        # Stop the periodic flusher BEFORE the authoritative
        # finalise, so a stale periodic snapshot can never overwrite
        # the final summary. Idempotent: also covers the path where
        # client.run raised an unexpected exception — the gap record
        # is written even then, and the exception still propagates
        # to the caller.
        stop_flush.set()
        if flush_thread is not None:
            flush_thread.join(timeout=5)
        summary = finalise()
        if installed:
            for sig, prev in prev_handlers.items():
                try:
                    signal.signal(sig, prev)
                except (ValueError, OSError, RuntimeError):
                    continue
    return summary
