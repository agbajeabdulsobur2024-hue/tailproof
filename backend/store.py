"""Storage for investigations, sessions and conversation context.

Two implementations behind one interface:

- :class:`MemoryStore` (default): in-process dicts. Used when
  ``DATABASE_URL`` is unset, i.e. local dev. Data is lost on restart.
- :class:`PostgresStore`: used only when ``DATABASE_URL`` is set
  (Railway managed Postgres in production). One connection per
  operation; no connection pooling (P0 scale). Schema is created
  lazily on first use.

Record shapes (plain JSON-serialisable dicts, shared by both stores):

- Investigation: ``investigation_id``, ``status``
  (``running`` | ``completed`` | ``failed``), ``mint``, ``pool``,
  ``verdict``, ``verdict_reason``, ``report_markdown``, ``report``
  (the engine's JSON report dict), ``evidence_entries``,
  ``coingecko_calls_this_run``, ``duration_s``, ``error``,
  ``created_at``, ``updated_at``.
- Session: ``session_id``, ``current_mint``,
  ``current_investigation_id``, ``messages`` (bounded list of
  ``{"role", "content"}``), ``created_at``, ``updated_at``.
  ``comparison`` is an ADDITIVE object on the session
  (Phase E Tier 1, compare-design §3): ``slot_a`` / ``slot_b``
  hold investigation ids (or null), ``created_at``, ``basis``.
  Slots are filled explicitly only — the latest investigation is
  never silently assumed to be slot B. The primary slot
  (``current_mint`` / ``current_investigation_id``) is untouched
  by comparison: it stays the transcript-attribution key and the
  LLM-context key (D7 invariant, D7-2026-12-04-01); comparison
  is never implemented by rebinding the primary slot.
- Comparison: ``comparison_id``, ``slot_a_investigation_id``,
  ``slot_b_investigation_id``, ``slot_a`` / ``slot_b`` metadata,
  ``basis``, ``status`` (``complete`` | ``partial``),
  ``field_comparisons``, ``difference_summary``,
  ``comparability_warnings``, ``staleness``, ``created_at``,
  ``updated_at``. See :mod:`backend.comparison`.
- Transcript (one row per investigation, own table): see
  ``TRANSCRIPT_MAX_ENTRIES`` and ``_append_to_transcript_record``.
- Task (WS1, durable agent task foundation): ``task_id``,
  ``objective``, ``owner``, ``subject``, ``success_criteria``,
  ``constraints``, ``budgets``, ``requested_output``, ``source``,
  ``idempotency_key``, ``state`` (one of the 13 states in
  :mod:`backend.tasks`), ``result``, ``error``, ``checkpoint``,
  ``attempts``, ``created_at``, ``updated_at``, ``started_at``,
  ``completed_at``. See :mod:`backend.tasks` for the state
  machine; state changes go through
  ``transition_task`` (compare-and-swap on the current state),
  never a blind save.
- Queue delivery (WS1): one row per task (``delivery_id`` ==
  ``task_id``), ``status`` (``pending`` | ``claimed`` | ``done``
  | ``failed`` | ``dead`` | ``cancelled``), ``attempts``,
  ``max_attempts``, ``available_at`` (next eligible time),
  ``claimed_by`` (worker id), ``lease_expires_at``,
  ``last_heartbeat_at``, ``dead_letter_reason``. Claiming is
  atomic (``SELECT ... FOR UPDATE SKIP LOCKED`` + guarded
  ``UPDATE`` in one transaction; one lock in MemoryStore).
- Task action (WS1): one row per (task, action_id) — the row id
  is ``f"{task_id}:{action_id}"``, so recording the same action
  twice is a no-op (idempotency). ``kind``, ``status``
  (``completed`` | ``failed``), ``payload``, ``result``,
  ``error``, ``attempt``.
- Token profile (WS3, memory layer 2): one row per (owner,
  mint) — row id is ``f"{owner}:{mint}"`` (a mint is base58 and
  can never contain ``":"``, so the id is unambiguous).
  Canonical mint, chain, resolved identity, known pools, stable
  metadata, last investigation refs, timestamps. Each field
  carries the investigation it was observed in.
- Investigation history (WS3, memory layer 3): one append-only
  row per completed investigation — row id is a uuid. ``owner``,
  ``mint``, ``task_id``, ``investigation_id``, ``verdict``,
  ``status``, finding labels, evidence refs, ``observed_at``,
  ``supersedes`` (the prior row's id, or null). Superseded rows
  are never edited; bounded retention drops the oldest rows
  beyond ``MAX_HISTORY_PER_MINT_OWNER`` per (owner, mint).
- Monitoring subscription (WS5, spec §10.2): one row per
  subscription — ``subscription_id``, ``owner``, chain/mint/
  optional pool scope, objective, ``state`` (``active`` |
  ``paused`` | ``cancelled`` | ``expired``), cadence + timezone,
  deterministic conditions, cooldown, baseline snapshot
  reference + status, last attempted/successful observation,
  next scheduled observation, last event/notification ids.
- Monitoring observation (WS5, spec §10.3/§10.6): one row per
  collection attempt — ``observation_id``, ``subscription_id``,
  ``status`` (``collected`` | ``failed``), per-pool market and
  liquidity values with source timestamps, coverage, gaps.
  A failed observation carries NO values, so the detector can
  never compare against it.
- Monitoring event (WS5, spec §10.4/§10.5): one row per detected
  event — ``event_id``, ``event_type``, scope, baseline + current
  observation refs, delta + units, rule/version, detected
  timestamp, severity inputs, ``dedup_key`` (unique per
  underlying change), ``status``, follow-up task and
  notification refs.
- Monitoring notification (WS5, spec §10.7): one row per event
  notification — ``notification_id``, ``event_id``, alert
  record, channel results, ``status`` (``sent`` | ``failed``),
  attempts, delivered time. Idempotent on the event: one event
  has at most one notification row.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Protocol

logger = logging.getLogger("tailproof.store")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now_ms() -> int:
    return int(time.time() * 1000)


# -- WS1 durable tasks ------------------------------------------------------
#
# Lease/clock helpers. Records store ISO-8601 UTC strings
# (``_now_iso`` format); all WS1 methods accept an explicit
# ``now`` so tests can move time without sleeping. ``fromisoformat``
# parses the trailing ``Z`` on Python 3.11+.

def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _add_seconds_iso(value: str, seconds: int) -> str:
    moment = _parse_iso(value) + timedelta(seconds=seconds)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_delivery(
    task_id: str, *, max_attempts: int, available_at: str | None
) -> dict:
    now = _now_iso()
    return {
        "delivery_id": task_id,
        "task_id": task_id,
        "status": "pending",
        "attempts": 0,
        "max_attempts": max_attempts,
        "available_at": available_at or now,
        "claimed_by": None,
        "lease_expires_at": None,
        "last_heartbeat_at": None,
        "dead_letter_reason": None,
        "created_at": now,
        "updated_at": now,
    }


def _delivery_row_id(task_id: str) -> str:
    return task_id


def _action_row_id(task_id: str, action_id: str) -> str:
    return f"{task_id}:{action_id}"


# -- per-investigation transcripts (D7, 4 Dec 2026) -------------------------
#
# One transcript record per investigation, in its own table
# (``tailproof_transcripts``) — NEVER a field on the investigation
# record: whole-record terminal saves would clobber it, and
# embedding it would bloat every investigation fetch.
#
# Record shape: ``{investigation_id, entries, created_at,
# updated_at}``. Entry shapes:
#
# - user: ``{seq, role: "user", content, ts}``
# - assistant: ``{seq, role: "assistant", content, ts, tool_calls,
#   evidence_refs, provider, fallback, fallback_reason,
#   superseded: false}``
#
# ``seq`` is server-assigned, monotonic per investigation, assigned
# inside the atomic append, and keeps increasing across truncation
# (truncation drops the oldest turns, never resets the counter).
# Entries are never ordered by wall-clock ``ts`` — ``seq`` is the
# order. ``ts`` is server milliseconds at append time.

TRANSCRIPT_MAX_ENTRIES = 20  # 10 turns, matching MAX_HISTORY_MESSAGES
TRANSCRIPT_MAX_TURNS = 10


def _truncate_transcript_entries(entries: list[dict]) -> list[dict]:
    """Cap a transcript to the last 10 turns, by whole pairs.

    Drops whole oldest turns first (a user entry plus its assistant
    entries, including any superseded retry of that turn), so no
    orphan user or assistant entry is ever left at the front. If
    the cap is still exceeded by superseded assistant entries
    inside the kept turns, the oldest superseded entries go first.
    Final guard: drop whole oldest turns until the entry cap holds.
    """
    entries = list(entries)
    while True:
        starts = [
            i for i, e in enumerate(entries) if e.get("role") == "user"
        ]
        if len(starts) <= TRANSCRIPT_MAX_TURNS:
            break
        entries = entries[starts[1]:]
    while len(entries) > TRANSCRIPT_MAX_ENTRIES:
        idx = next(
            (
                i
                for i, e in enumerate(entries)
                if e.get("role") == "assistant" and e.get("superseded")
            ),
            None,
        )
        if idx is None:
            break
        del entries[idx]
    while len(entries) > TRANSCRIPT_MAX_ENTRIES:
        starts = [
            i for i, e in enumerate(entries) if e.get("role") == "user"
        ]
        if len(starts) <= 1:
            break
        entries = entries[starts[1]:]
    return entries


def _append_to_transcript_record(
    record: dict, entries: list[dict], *, supersede_last_assistant: bool
) -> dict:
    """Mutate ``record`` in place: assign seq/ts, supersede, truncate.

    Shared by both stores so MemoryStore and PostgresStore apply
    exactly the same semantics; the stores differ only in how the
    record is read and written atomically. Callers pass entries
    WITHOUT ``seq`` (assigned here) and optionally without ``ts``
    (filled with server ms here).
    """
    stored = record.setdefault("entries", [])
    if supersede_last_assistant:
        for entry in reversed(stored):
            if entry.get("role") == "assistant":
                entry["superseded"] = True
                break
    next_seq = max((e.get("seq", 0) for e in stored), default=0) + 1
    for entry in entries:
        new_entry = dict(entry)
        new_entry["seq"] = next_seq
        next_seq += 1
        new_entry.setdefault("ts", _now_ms())
        if new_entry.get("role") == "assistant":
            new_entry.setdefault("superseded", False)
        stored.append(new_entry)
    record["entries"] = _truncate_transcript_entries(stored)
    record["updated_at"] = _now_iso()
    return record


def _copy_transcript(record: dict | None) -> dict | None:
    if record is None:
        return None
    copied = dict(record)
    copied["entries"] = [dict(e) for e in record.get("entries", [])]
    return copied


def new_investigation(mint: str, pool: str | None) -> dict:
    """A fresh investigation record in ``running`` state."""
    now = _now_iso()
    return {
        "investigation_id": uuid.uuid4().hex,
        "status": "running",
        "mint": mint,
        "pool": pool,
        "verdict": None,
        "verdict_reason": None,
        "report_markdown": None,
        "report": None,
        "evidence_entries": [],
        "coingecko_calls_this_run": None,
        # Per-request CoinGecko ledger for this run (WS7 GAP 52):
        # one record per attempt, attributed to this investigation.
        # Empty until the run fills it (a breaker-refused run
        # carries the single refusal record instead).
        "coingecko_request_records": [],
        "duration_s": None,
        "error": None,
        "created_at": now,
        "updated_at": now,
    }


def new_session() -> dict:
    """A fresh assistant session with no token context yet.

    The ``comparison`` object is additive (Phase E Tier 1):
    slots hold investigation ids, never mints, and are filled
    explicitly only. ``current_mint`` /
    ``current_investigation_id`` keep their existing meaning.
    """
    now = _now_iso()
    return {
        "session_id": uuid.uuid4().hex,
        "current_mint": None,
        "current_investigation_id": None,
        "comparison": {
            "slot_a": None,
            "slot_b": None,
            "created_at": now,
            "basis": "stored-reports",
        },
        "messages": [],
        "created_at": now,
        "updated_at": now,
    }


def set_comparison_slots(
    session: dict,
    slot_a_id: str | None,
    slot_b_id: str | None,
    *,
    basis: str = "stored-reports",
) -> dict:
    """Set the session's comparison slots explicitly (in place).

    Only ever called on an explicit compare request (the user
    asked to compare two investigations, or the assistant ran
    ``compare_tokens`` for two ids). Never called implicitly from
    the latest investigation, and never touches the primary slot
    (D7 invariant: the primary slot is the transcript-attribution
    and LLM-context key). Returns the session.
    """
    session["comparison"] = {
        "slot_a": slot_a_id,
        "slot_b": slot_b_id,
        "created_at": _now_iso(),
        "basis": basis,
    }
    return session


def comparison_slots(session: dict) -> dict:
    """The session's comparison slots, tolerating old records.

    Sessions created before Phase E Tier 1 have no ``comparison``
    key; they read as two empty slots rather than failing.
    """
    comparison = session.get("comparison") or {}
    return {
        "slot_a": comparison.get("slot_a"),
        "slot_b": comparison.get("slot_b"),
        "basis": comparison.get("basis") or "stored-reports",
    }


class Store(Protocol):
    """The storage interface both implementations satisfy."""

    def save_investigation(self, record: dict) -> dict: ...
    def get_investigation(self, investigation_id: str) -> dict | None: ...
    def list_investigations(self, limit: int = 20) -> list[dict]: ...
    def save_session(self, record: dict) -> dict: ...
    def get_session(self, session_id: str) -> dict | None: ...
    def save_comparison(self, record: dict) -> dict: ...
    def get_comparison(self, comparison_id: str) -> dict | None: ...
    def list_comparisons(self, limit: int = 20) -> list[dict]: ...
    def get_transcript(self, investigation_id: str) -> dict | None: ...
    def append_transcript(
        self, investigation_id: str, entries: list[dict], *,
        supersede_last_assistant: bool = False,
    ) -> dict: ...
    # -- WS1 durable tasks (spec §7.1, §12 WS1) -------------------------
    def save_task(self, record: dict) -> dict: ...
    def get_task(self, task_id: str) -> dict | None: ...
    def get_task_by_idempotency_key(
        self, owner: str, key: str,
    ) -> dict | None: ...
    def list_tasks(
        self, limit: int = 20, state: str | None = None,
        owner: str | None = None,
    ) -> list[dict]: ...
    # ``owner`` (WS6, decision 6): when given, only that owner's
    # tasks are listed — the public API never lists globally.
    def transition_task(
        self, task_id: str, expected_states, new_state: str, **updates,
    ) -> dict | None: ...
    def enqueue_task(
        self, task_id: str, *, max_attempts: int = 3,
        available_at: str | None = None,
    ) -> dict: ...
    def requeue_task(
        self, task_id: str, *, available_at: str | None = None,
    ) -> dict | None: ...
    def get_delivery(self, task_id: str) -> dict | None: ...
    def claim_next_task(
        self, worker_id: str, lease_seconds: int, *, now: str | None = None,
    ) -> tuple[dict, dict] | None: ...
    def heartbeat_delivery(
        self, delivery_id: str, worker_id: str, lease_seconds: int,
        *, now: str | None = None,
    ) -> dict | None: ...
    def complete_delivery(
        self, delivery_id: str, worker_id: str, *, now: str | None = None,
    ) -> dict | None: ...
    def finish_delivery(
        self, delivery_id: str, worker_id: str, outcome: str,
        *, now: str | None = None,
    ) -> dict | None: ...
    def cancel_delivery(
        self, delivery_id: str, *, now: str | None = None,
    ) -> dict | None: ...
    def reclaim_lease(
        self, task_id: str, *, now: str | None = None,
    ) -> tuple[dict, dict] | None: ...
    def fail_delivery(
        self, delivery_id: str, worker_id: str, error: str, *,
        retry_delay_s: int, now: str | None = None,
    ) -> dict | None: ...
    def list_dead_letters(self, limit: int = 20) -> list[dict]: ...
    def queue_stats(self, *, now: str | None = None) -> dict: ...
    def record_action(
        self, task_id: str, action_id: str, kind: str, status: str,
        payload: dict | None, result: dict | None, error: dict | None,
        attempt: int,
    ) -> tuple[dict, bool]: ...
    def list_actions(self, task_id: str) -> list[dict]: ...
    # -- WS3 memory (spec §8, §12 WS3) ----------------------------------
    def save_token_profile(self, record: dict) -> dict: ...
    def get_token_profile(self, profile_id: str) -> dict | None: ...
    def list_token_profiles(
        self, owner: str, limit: int = 20,
    ) -> list[dict]: ...
    def save_investigation_history(self, record: dict) -> dict: ...
    def list_investigation_history(
        self, owner: str, mint: str, limit: int = 10,
    ) -> list[dict]: ...
    def prune_investigation_history(
        self, owner: str, mint: str, keep: int,
    ) -> int: ...
    # -- WS5 monitoring (spec §10, §12 WS5) -------------------------------
    def save_monitor_subscription(self, record: dict) -> dict: ...
    def get_monitor_subscription(
        self, subscription_id: str,
    ) -> dict | None: ...
    def list_monitor_subscriptions(
        self, owner: str | None = None, state: str | None = None,
        limit: int = 100,
    ) -> list[dict]: ...
    def save_monitor_observation(self, record: dict) -> dict: ...
    def get_monitor_observation(
        self, observation_id: str,
    ) -> dict | None: ...
    def list_monitor_observations(
        self, subscription_id: str, limit: int = 20,
    ) -> list[dict]: ...
    def save_monitor_event(self, record: dict) -> dict: ...
    def get_monitor_event(self, event_id: str) -> dict | None: ...
    def get_monitor_event_by_dedup_key(
        self, dedup_key: str,
    ) -> dict | None: ...
    def get_last_notified_at(
        self, subscription_id: str, event_type: str,
    ) -> str | None: ...
    def list_monitor_events(
        self, subscription_id: str | None, limit: int = 20,
    ) -> list[dict]: ...
    def save_monitor_notification(self, record: dict) -> dict: ...
    def get_monitor_notification(
        self, notification_id: str,
    ) -> dict | None: ...
    def get_monitor_notification_by_event(
        self, event_id: str,
    ) -> dict | None: ...
    def list_monitor_notifications(
        self, subscription_id: str | None, limit: int = 20,
    ) -> list[dict]: ...
    # -- G55-B identity links (chat_id -> tenant_id) ----------------------
    # One link per chat (keyed by chat id): a re-link replaces the
    # previous binding. The link table is the durable binding
    # behind resolve_telegram_owner; the session's tenant_id is
    # the same binding cached on the chat's session record.
    def save_identity_link(self, record: dict) -> dict: ...
    def get_identity_link_by_chat(
        self, chat_id: int,
    ) -> dict | None: ...
    def delete_identity_link(self, chat_id: int) -> bool: ...
    def list_identity_links(
        self, tenant_id: str | None = None, limit: int = 100,
    ) -> list[dict]: ...
    # -- used link codes (single-use link codes, 6 Dec 2026) --------
    # One row per consumed code, keyed by the code's SHA-256
    # fingerprint (never the code itself — it is a bearer token
    # while it lives). claim_used_link_code atomically records
    # a fingerprint as used: True when this call consumed it
    # (first use), False when it was already used. The claim
    # is the durable guard: in production the store is the
    # shared Postgres, so the API process, the worker process
    # and a restarted worker all agree, and two concurrent
    # /link attempts cannot both win. is_used_link_code
    # reports whether a fingerprint is already recorded;
    # release_used_link_code removes the record (rollback when
    # the link save fails after the claim, so a bot error
    # leaves the code usable).
    def claim_used_link_code(
        self, code_hash: str, record: dict,
    ) -> bool: ...
    def is_used_link_code(self, code_hash: str) -> bool: ...
    def release_used_link_code(self, code_hash: str) -> bool: ...
    # -- WS7 health reporting (IDs 61/63): one heartbeat row per
    # worker, keyed by worker_id; the API reads it for /health.
    def save_worker_heartbeat(self, record: dict) -> dict: ...
    def get_worker_heartbeat(
        self, worker_id: str,
    ) -> dict | None: ...
    # -- Telegram update dedup (master closure D1) ----------------------
    # Claim-before-handle: True when this update_id is newly
    # claimed (caller processes it), False when already seen
    # (caller skips it). Telegram re-delivers an update when a
    # poller restarts before its next getUpdates confirms the
    # offset, and two concurrent pollers both receive it — the
    # claim is the durable guard against a double reply.
    def claim_telegram_update(self, update_id: int) -> bool: ...
    # -- WS5 claim-by-id (kind-filtered worker claim) --------------------
    def claim_task(
        self, task_id: str, worker_id: str, lease_seconds: int,
        *, now: str | None = None,
    ) -> tuple[dict, dict] | None: ...


class MemoryStore:
    """In-process store. Default when DATABASE_URL is unset."""

    kind = "memory"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._investigations: dict[str, dict] = {}
        self._sessions: dict[str, dict] = {}
        self._comparisons: dict[str, dict] = {}
        self._transcripts: dict[str, dict] = {}
        # WS1 durable tasks.
        self._tasks: dict[str, dict] = {}
        self._queue: dict[str, dict] = {}
        self._actions: dict[str, dict] = {}
        # WS3 memory: token profiles + investigation history.
        self._token_profiles: dict[str, dict] = {}
        self._investigation_history: dict[str, dict] = {}
        # WS5 monitoring: subscriptions, observations, events,
        # notifications.
        self._monitor_subscriptions: dict[str, dict] = {}
        self._monitor_observations: dict[str, dict] = {}
        self._monitor_events: dict[str, dict] = {}
        self._monitor_notifications: dict[str, dict] = {}
        # G55-B identity links, keyed by chat id.
        self._identity_links: dict[int, dict] = {}
        # Used link codes (single-use, 6 Dec 2026), keyed by the
        # code's SHA-256 fingerprint. In-process only here —
        # MemoryStore data is lost on restart by design; the
        # durable record lives in PostgresStore.
        self._used_link_codes: dict[str, dict] = {}
        # WS7 health reporting (IDs 61/63): worker heartbeats,
        # keyed by worker id.
        self._worker_heartbeats: dict[str, dict] = {}
        # Telegram update dedup (master closure D1): claimed
        # update ids -> claim time (ISO). Pruned on claim.
        self._telegram_updates: dict[int, str] = {}

    def save_investigation(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._investigations[record["investigation_id"]] = record
            return dict(record)

    def get_investigation(self, investigation_id: str) -> dict | None:
        with self._lock:
            record = self._investigations.get(investigation_id)
            return dict(record) if record is not None else None

    def list_investigations(self, limit: int = 20) -> list[dict]:
        with self._lock:
            ordered = sorted(
                self._investigations.values(),
                key=lambda r: r["created_at"],
                reverse=True,
            )
            return [dict(r) for r in ordered[:limit]]

    def save_session(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._sessions[record["session_id"]] = record
            return dict(record)

    def get_session(self, session_id: str) -> dict | None:
        with self._lock:
            record = self._sessions.get(session_id)
            return dict(record) if record is not None else None

    def save_comparison(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._comparisons[record["comparison_id"]] = record
            return dict(record)

    def get_comparison(self, comparison_id: str) -> dict | None:
        with self._lock:
            record = self._comparisons.get(comparison_id)
            return dict(record) if record is not None else None

    def list_comparisons(self, limit: int = 20) -> list[dict]:
        with self._lock:
            ordered = sorted(
                self._comparisons.values(),
                key=lambda r: r["created_at"],
                reverse=True,
            )
            return [dict(r) for r in ordered[:limit]]

    def get_transcript(self, investigation_id: str) -> dict | None:
        with self._lock:
            return _copy_transcript(
                self._transcripts.get(investigation_id)
            )

    def append_transcript(
        self, investigation_id: str, entries: list[dict], *,
        supersede_last_assistant: bool = False,
    ) -> dict:
        """Append entries to one investigation's transcript.

        Lock-held, so concurrent appends from threads cannot lose
        entries or reuse a seq. Creates the record on first use.
        Returns a copy of the updated record.
        """
        with self._lock:
            record = self._transcripts.get(investigation_id)
            if record is None:
                now = _now_iso()
                record = {
                    "investigation_id": investigation_id,
                    "entries": [],
                    "created_at": now,
                    "updated_at": now,
                }
                self._transcripts[investigation_id] = record
            _append_to_transcript_record(
                record, entries,
                supersede_last_assistant=supersede_last_assistant,
            )
            return _copy_transcript(record)

    def ping(self) -> bool:
        """In-process store: always available."""
        return True

    # -- WS1 durable tasks --------------------------------------------------
    #
    # One lock guards every task/queue/action mutation, so the
    # MemoryStore has exactly the same atomicity contract as the
    # Postgres single-transaction operations below: a claim, a
    # transition, a heartbeat and an action record are each
    # indivisible from a concurrent caller's point of view.

    def save_task(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._tasks[record["task_id"]] = record
            return dict(record)

    def get_task(self, task_id: str) -> dict | None:
        with self._lock:
            record = self._tasks.get(task_id)
            return dict(record) if record is not None else None

    def get_task_by_idempotency_key(
        self, owner: str, key: str,
    ) -> dict | None:
        with self._lock:
            for record in self._tasks.values():
                if (
                    record.get("owner") == owner
                    and record.get("idempotency_key") == key
                ):
                    return dict(record)
            return None

    def list_tasks(
        self, limit: int = 20, state: str | None = None,
        owner: str | None = None,
    ) -> list[dict]:
        with self._lock:
            ordered = sorted(
                (
                    r for r in self._tasks.values()
                    if (state is None or r.get("state") == state)
                    and (owner is None or r.get("owner") == owner)
                ),
                key=lambda r: r["created_at"],
                reverse=True,
            )
            return [dict(r) for r in ordered[:limit]]

    def transition_task(
        self, task_id: str, expected_states, new_state: str, **updates,
    ) -> dict | None:
        """Compare-and-swap on the current state.

        Returns None (and changes nothing) when the task is
        missing or its current state is not in ``expected_states``
        — the caller lost a race. Raises InvalidTransitionError
        when the transition itself is illegal from the current
        state. Imported lazily from backend.tasks to keep the
        module importable without the task package.
        """
        from backend.tasks import transition_record

        with self._lock:
            record = self._tasks.get(task_id)
            if record is None:
                return None
            if record.get("state") not in expected_states:
                return None
            transition_record(record, new_state, **updates)
            return dict(record)

    def enqueue_task(
        self, task_id: str, *, max_attempts: int = 3,
        available_at: str | None = None,
    ) -> dict:
        """Idempotent enqueue: a delivery row already present for
        the task is returned untouched — a second enqueue never
        resets an in-flight or retried delivery."""
        with self._lock:
            existing = self._queue.get(_delivery_row_id(task_id))
            if existing is not None:
                return dict(existing)
            delivery = _new_delivery(
                task_id, max_attempts=max_attempts,
                available_at=available_at,
            )
            self._queue[_delivery_row_id(task_id)] = delivery
            return dict(delivery)

    def requeue_task(
        self, task_id: str, *, available_at: str | None = None,
    ) -> dict | None:
        """Return a finished delivery to ``pending`` so the task
        can be claimed and run again (WS6 resume/continue).

        ``enqueue_task`` is idempotent by design — it never
        touches an existing row — so a task parked by
        ``park_task`` (delivery finished ``done``) could never
        be re-run after ``resume_task``: the state moved back
        to ``planning`` while the delivery stayed finished and
        every claim returned None. Requeue is the explicit
        reset: only a ``done``/``failed`` delivery moves back
        to pending, with the claim fields cleared and the
        attempt count kept (retry/dead-letter accounting is
        unchanged). Returns None when no delivery exists or
        it is still pending/claimed.
        """
        now = available_at or _now_iso()
        with self._lock:
            delivery = self._queue.get(_delivery_row_id(task_id))
            if delivery is None or delivery.get("status") not in (
                "done", "failed",
            ):
                return None
            delivery["status"] = "pending"
            delivery["available_at"] = now
            delivery["claimed_by"] = None
            delivery["lease_expires_at"] = None
            delivery["last_heartbeat_at"] = None
            delivery["updated_at"] = now
            return dict(delivery)

    def get_delivery(self, task_id: str) -> dict | None:
        with self._lock:
            delivery = self._queue.get(_delivery_row_id(task_id))
            return dict(delivery) if delivery is not None else None

    def claim_next_task(
        self, worker_id: str, lease_seconds: int, *, now: str | None = None,
    ) -> tuple[dict, dict] | None:
        """Atomically claim the oldest due delivery and take
        ownership of its task.

        The task must be non-terminal. A ``queued`` task moves
        to ``planning`` on first claim; a task re-claimed after
        a failed attempt keeps its working state — the worker
        resumes from the checkpoint, it does not restart the
        state machine. A delivery whose task is terminal or
        missing is marked cancelled and skipped — it must not
        block the queue. Returns None when nothing is due.
        """
        from backend.tasks import transition_record

        now = now or _now_iso()
        lease_expires_at = _add_seconds_iso(now, lease_seconds)
        with self._lock:
            due = [
                d for d in self._queue.values()
                if d["status"] == "pending" and d["available_at"] <= now
            ]
            due.sort(key=lambda d: (d["created_at"], d["delivery_id"]))
            for delivery in due:
                task = self._tasks.get(delivery["task_id"])
                if task is None or task.get("state") in (
                    "completed", "partial", "failed", "cancelled",
                ):
                    delivery["status"] = "cancelled"
                    delivery["updated_at"] = now
                    continue
                delivery["status"] = "claimed"
                delivery["claimed_by"] = worker_id
                delivery["lease_expires_at"] = lease_expires_at
                delivery["last_heartbeat_at"] = now
                delivery["attempts"] += 1
                delivery["updated_at"] = now
                task["attempts"] = delivery["attempts"]
                if task.get("state") == "queued":
                    transition_record(task, "planning")
                return dict(task), dict(delivery)
            return None

    def heartbeat_delivery(
        self, delivery_id: str, worker_id: str, lease_seconds: int,
        *, now: str | None = None,
    ) -> dict | None:
        """Extend the lease. Returns None when the delivery is
        not claimed by this worker (lease lost, task cancelled,
        or already finished) — the worker must stop."""
        now = now or _now_iso()
        with self._lock:
            delivery = self._queue.get(delivery_id)
            if (
                delivery is None
                or delivery.get("status") != "claimed"
                or delivery.get("claimed_by") != worker_id
            ):
                return None
            delivery["lease_expires_at"] = _add_seconds_iso(now, lease_seconds)
            delivery["last_heartbeat_at"] = now
            delivery["updated_at"] = now
            return dict(delivery)

    def complete_delivery(
        self, delivery_id: str, worker_id: str, *, now: str | None = None,
    ) -> dict | None:
        return self.finish_delivery(
            delivery_id, worker_id, "done", now=now
        )

    def finish_delivery(
        self, delivery_id: str, worker_id: str, outcome: str,
        *, now: str | None = None,
    ) -> dict | None:
        """Mark a claimed delivery terminal: ``done`` when the
        task completed/partialled, ``failed`` when it failed.
        Only the lease owner may finish it; returns None when
        the delivery is not claimed by this worker."""
        if outcome not in ("done", "failed"):
            raise ValueError(f"unknown delivery outcome: {outcome!r}")
        now = now or _now_iso()
        with self._lock:
            delivery = self._queue.get(delivery_id)
            if (
                delivery is None
                or delivery.get("status") != "claimed"
                or delivery.get("claimed_by") != worker_id
            ):
                return None
            delivery["status"] = outcome
            delivery["claimed_by"] = None
            delivery["lease_expires_at"] = None
            delivery["updated_at"] = now
            return dict(delivery)

    def cancel_delivery(
        self, delivery_id: str, *, now: str | None = None,
    ) -> dict | None:
        """Cancel a pending or claimed delivery (operator action:
        the task was cancelled or failed without this delivery
        finishing). Returns None when missing or already in a
        terminal delivery state."""
        now = now or _now_iso()
        with self._lock:
            delivery = self._queue.get(delivery_id)
            if delivery is None or delivery.get("status") not in (
                "pending",
                "claimed",
            ):
                return None
            delivery["status"] = "cancelled"
            delivery["claimed_by"] = None
            delivery["lease_expires_at"] = None
            delivery["updated_at"] = now
            return dict(delivery)

    def reclaim_lease(
        self, task_id: str, *, now: str | None = None,
    ) -> tuple[dict, dict] | None:
        """Atomically reclaim an expired lease (step 8): the
        delivery returns to pending (available now) and its
        unfinished task returns to queued with its checkpoint
        intact, for a fresh claim. Returns None when the
        delivery is not claimed, its lease has not expired, or
        the task is terminal (that case belongs to recovery
        step 3, not here)."""
        from backend.tasks import is_terminal, reset_for_recovery

        now = now or _now_iso()
        with self._lock:
            delivery = self._queue.get(_delivery_row_id(task_id))
            if (
                delivery is None
                or delivery.get("status") != "claimed"
                or not delivery.get("lease_expires_at")
                or _parse_iso(delivery["lease_expires_at"]) > _parse_iso(now)
            ):
                return None
            task = self._tasks.get(task_id)
            if task is None or is_terminal(task.get("state")):
                return None
            delivery["status"] = "pending"
            delivery["claimed_by"] = None
            delivery["lease_expires_at"] = None
            delivery["available_at"] = now
            delivery["updated_at"] = now
            reset_for_recovery(task)
            return dict(task), dict(delivery)

    def fail_delivery(
        self, delivery_id: str, worker_id: str, error: str, *,
        retry_delay_s: int, now: str | None = None,
    ) -> dict | None:
        """A failed attempt. While attempts remain, the delivery
        goes back to pending at now + retry_delay_s; when
        attempts are exhausted it becomes a dead letter with the
        reason retained. Returns None when the delivery is not
        claimed by this worker."""
        now = now or _now_iso()
        with self._lock:
            delivery = self._queue.get(delivery_id)
            if (
                delivery is None
                or delivery.get("status") != "claimed"
                or delivery.get("claimed_by") != worker_id
            ):
                return None
            delivery["claimed_by"] = None
            delivery["lease_expires_at"] = None
            delivery["updated_at"] = now
            if delivery["attempts"] >= delivery["max_attempts"]:
                delivery["status"] = "dead"
                delivery["dead_letter_reason"] = error
            else:
                delivery["status"] = "pending"
                delivery["available_at"] = _add_seconds_iso(now, retry_delay_s)
            return dict(delivery)

    def list_dead_letters(self, limit: int = 20) -> list[dict]:
        with self._lock:
            dead = [
                d for d in self._queue.values() if d["status"] == "dead"
            ]
            dead.sort(key=lambda d: d["updated_at"], reverse=True)
            return [dict(d) for d in dead[:limit]]

    def queue_stats(self, *, now: str | None = None) -> dict:
        """Queue observability (spec §10/§15, D62 partial):
        depth by status, oldest pending delivery, expired leases
        (claimed deliveries whose lease has passed). ``now`` is
        injectable so tests can move time without sleeping."""
        now = now or _now_iso()
        with self._lock:
            counts: dict[str, int] = {}
            oldest_pending: str | None = None
            expired_leases = 0
            for delivery in self._queue.values():
                status = delivery["status"]
                counts[status] = counts.get(status, 0) + 1
                if status == "pending":
                    if (
                        oldest_pending is None
                        or delivery["created_at"] < oldest_pending
                    ):
                        oldest_pending = delivery["created_at"]
                if (
                    status == "claimed"
                    and delivery.get("lease_expires_at")
                    and delivery["lease_expires_at"] <= now
                ):
                    expired_leases += 1
            return {
                "pending": counts.get("pending", 0),
                "claimed": counts.get("claimed", 0),
                "done": counts.get("done", 0),
                "failed": counts.get("failed", 0),
                "dead": counts.get("dead", 0),
                "cancelled": counts.get("cancelled", 0),
                "oldest_pending_at": oldest_pending,
                "expired_leases": expired_leases,
            }

    def record_action(
        self, task_id: str, action_id: str, kind: str, status: str,
        payload: dict | None, result: dict | None, error: dict | None,
        attempt: int,
    ) -> tuple[dict, bool]:
        """Idempotent action record. The row id is
        ``task_id:action_id``: recording the same action twice
        returns the original record with created=False and never
        duplicates it."""
        now = _now_iso()
        row_id = _action_row_id(task_id, action_id)
        with self._lock:
            existing = self._actions.get(row_id)
            if existing is not None:
                return dict(existing), False
            record = {
                "action_id": action_id,
                "task_id": task_id,
                "kind": kind,
                "status": status,
                "payload": payload,
                "result": result,
                "error": error,
                "attempt": attempt,
                "created_at": now,
                "updated_at": now,
            }
            self._actions[row_id] = record
            return dict(record), True

    def list_actions(self, task_id: str) -> list[dict]:
        with self._lock:
            rows = [
                a for a in self._actions.values()
                if a["task_id"] == task_id
            ]
            rows.sort(key=lambda a: a["created_at"])
            return [dict(a) for a in rows]

    # -- WS3 memory (spec §8) ---------------------------------------------
    #
    # Same contract as the WS1 tables: one lock guards every
    # mutation, so MemoryStore has exactly the same atomicity as
    # the Postgres single-transaction operations below. Profiles
    # are upserted by (owner, mint); history rows are append-only
    # (a uuid id; the ``supersedes`` link points at the prior
    # row, which is never edited).

    def save_token_profile(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._token_profiles[record["profile_id"]] = record
            return dict(record)

    def get_token_profile(self, profile_id: str) -> dict | None:
        with self._lock:
            record = self._token_profiles.get(profile_id)
            return dict(record) if record is not None else None

    def list_token_profiles(
        self, owner: str, limit: int = 20,
    ) -> list[dict]:
        with self._lock:
            rows = [
                r for r in self._token_profiles.values()
                if r.get("owner") == owner
            ]
            rows.sort(key=lambda r: r.get("updated_at", ""), reverse=True)
            return [dict(r) for r in rows[:limit]]

    def save_investigation_history(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._investigation_history[record["history_id"]] = record
            return dict(record)

    def list_investigation_history(
        self, owner: str, mint: str, limit: int = 10,
    ) -> list[dict]:
        with self._lock:
            rows = [
                r for r in self._investigation_history.values()
                if r.get("owner") == owner and r.get("mint") == mint
            ]
            # Newest first by observation time. Rows sharing one
            # observation second have unspecified relative order
            # (history ids are random uuids); the supersedes link,
            # not list position, is the chain.
            rows.sort(
                key=lambda r: (r.get("observed_at", ""), r["history_id"]),
                reverse=True,
            )
            return [dict(r) for r in rows[:limit]]

    def prune_investigation_history(
        self, owner: str, mint: str, keep: int,
    ) -> int:
        """Drop the oldest history rows beyond ``keep`` for
        (owner, mint). Returns how many were dropped. Bounded
        retention (§8.3): the drop is oldest-first and counted,
        never silent."""
        with self._lock:
            rows = [
                r for r in self._investigation_history.values()
                if r.get("owner") == owner and r.get("mint") == mint
            ]
            rows.sort(
                key=lambda r: (r.get("observed_at", ""), r["history_id"]),
                reverse=True,
            )
            excess = rows[keep:]
            for row in excess:
                del self._investigation_history[row["history_id"]]
            return len(excess)

    # -- WS5 monitoring (spec §10) -----------------------------------------
    #
    # Same contract as the WS1 tables: one lock guards every
    # mutation, so MemoryStore has exactly the same atomicity as
    # the Postgres single-transaction operations below.
    # Subscriptions upsert by id; observations, events and
    # notifications are write-once rows keyed by their own ids
    # (an event's dedup key is looked up, never overwritten;
    # a notification is unique per event).

    def save_monitor_subscription(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._monitor_subscriptions[record["subscription_id"]] = record
            return dict(record)

    def get_monitor_subscription(
        self, subscription_id: str,
    ) -> dict | None:
        with self._lock:
            record = self._monitor_subscriptions.get(subscription_id)
            return dict(record) if record is not None else None

    def list_monitor_subscriptions(
        self, owner: str | None = None, state: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        with self._lock:
            rows = [
                r for r in self._monitor_subscriptions.values()
                if (owner is None or r.get("owner") == owner)
                and (state is None or r.get("state") == state)
            ]
            rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
            return [dict(r) for r in rows[:limit]]

    def save_monitor_observation(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._monitor_observations[record["observation_id"]] = record
            return dict(record)

    def get_monitor_observation(
        self, observation_id: str,
    ) -> dict | None:
        with self._lock:
            record = self._monitor_observations.get(observation_id)
            return dict(record) if record is not None else None

    def list_monitor_observations(
        self, subscription_id: str, limit: int = 20,
    ) -> list[dict]:
        with self._lock:
            rows = [
                r for r in self._monitor_observations.values()
                if r.get("subscription_id") == subscription_id
            ]
            rows.sort(
                key=lambda r: r.get("observed_at", ""), reverse=True
            )
            return [dict(r) for r in rows[:limit]]

    def save_monitor_event(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            # D-WS5V-2: dedup is enforced at the save, under the
            # store lock — not only by the caller's lookup. A
            # second row with the same dedup_key but a different
            # event_id is the same underlying change detected
            # twice (E39); the save returns the FIRST row
            # unchanged instead of creating a duplicate. Re-saving
            # the SAME event_id (status updates) always applies.
            dedup_key = record.get("dedup_key")
            if dedup_key:
                for existing in self._monitor_events.values():
                    if (
                        existing.get("dedup_key") == dedup_key
                        and existing.get("event_id")
                        != record["event_id"]
                    ):
                        return dict(existing)
            self._monitor_events[record["event_id"]] = record
            return dict(record)

    def get_monitor_event(self, event_id: str) -> dict | None:
        with self._lock:
            record = self._monitor_events.get(event_id)
            return dict(record) if record is not None else None

    def get_monitor_event_by_dedup_key(
        self, dedup_key: str,
    ) -> dict | None:
        with self._lock:
            for record in self._monitor_events.values():
                if record.get("dedup_key") == dedup_key:
                    return dict(record)
            return None

    def get_last_notified_at(
        self, subscription_id: str, event_type: str,
    ) -> str | None:
        """D-WS5V-1: most recent notification time for
        (subscription, event type), answered from the whole event
        set — never from a newest-N page. The in-memory scan is
        over the subscription's own rows only; the Postgres
        implementation filters server-side (see below).
        """
        with self._lock:
            latest: str | None = None
            for record in self._monitor_events.values():
                if record.get("subscription_id") != subscription_id:
                    continue
                if record.get("event_type") != event_type:
                    continue
                notified_at = record.get("notified_at")
                if notified_at and (latest is None or notified_at > latest):
                    latest = notified_at
            return latest

    def list_monitor_events(
        self, subscription_id: str | None, limit: int = 20,
    ) -> list[dict]:
        with self._lock:
            rows = [
                r for r in self._monitor_events.values()
                if subscription_id is None
                or r.get("subscription_id") == subscription_id
            ]
            rows.sort(
                key=lambda r: r.get("detected_at", ""), reverse=True
            )
            return [dict(r) for r in rows[:limit]]

    def save_monitor_notification(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._monitor_notifications[record["notification_id"]] = record
            return dict(record)

    def get_monitor_notification(
        self, notification_id: str,
    ) -> dict | None:
        with self._lock:
            record = self._monitor_notifications.get(notification_id)
            return dict(record) if record is not None else None

    def get_monitor_notification_by_event(
        self, event_id: str,
    ) -> dict | None:
        with self._lock:
            for record in self._monitor_notifications.values():
                if record.get("event_id") == event_id:
                    return dict(record)
            return None

    def list_monitor_notifications(
        self, subscription_id: str | None, limit: int = 20,
    ) -> list[dict]:
        with self._lock:
            rows = [
                r for r in self._monitor_notifications.values()
                if subscription_id is None
                or r.get("subscription_id") == subscription_id
            ]
            rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
            return [dict(r) for r in rows[:limit]]

    # -- G55-B identity links ---------------------------------------------
    # One link per chat, keyed by chat id (not link id): a re-link
    # replaces the previous binding for that chat.

    def save_identity_link(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._identity_links[int(record["chat_id"])] = record
            return dict(record)

    def get_identity_link_by_chat(
        self, chat_id: int,
    ) -> dict | None:
        with self._lock:
            record = self._identity_links.get(int(chat_id))
            return dict(record) if record is not None else None

    def delete_identity_link(self, chat_id: int) -> bool:
        with self._lock:
            return self._identity_links.pop(int(chat_id), None) is not None

    def list_identity_links(
        self, tenant_id: str | None = None, limit: int = 100,
    ) -> list[dict]:
        with self._lock:
            rows = [
                r for r in self._identity_links.values()
                if tenant_id is None or r.get("tenant_id") == tenant_id
            ]
            rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
            return [dict(r) for r in rows[:limit]]

    # -- used link codes (single-use, 6 Dec 2026) ----------------------
    # The claim is check-and-set under one lock: True when this
    # call consumed the code, False when it was already used.

    def claim_used_link_code(
        self, code_hash: str, record: dict,
    ) -> bool:
        with self._lock:
            if code_hash in self._used_link_codes:
                return False
            self._used_link_codes[code_hash] = dict(record)
            return True

    def is_used_link_code(self, code_hash: str) -> bool:
        with self._lock:
            return code_hash in self._used_link_codes

    def release_used_link_code(self, code_hash: str) -> bool:
        with self._lock:
            return self._used_link_codes.pop(code_hash, None) is not None

    def save_worker_heartbeat(self, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        with self._lock:
            self._worker_heartbeats[str(record["worker_id"])] = record
            return dict(record)

    def get_worker_heartbeat(
        self, worker_id: str,
    ) -> dict | None:
        with self._lock:
            record = self._worker_heartbeats.get(str(worker_id))
            return dict(record) if record is not None else None

    def claim_telegram_update(self, update_id: int) -> bool:
        """Claim one Telegram update id (master closure D1).

        True when newly claimed (process it), False when already
        seen (skip it — a re-delivery after a restart, or a
        second concurrent poller). Rows older than the 48 h
        retention window (Telegram only re-delivers within 24 h)
        are pruned on claim so the set stays bounded.
        """
        now = _now_iso()
        cutoff = (
            datetime.now(timezone.utc) - timedelta(hours=48)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            for seen_id in [
                k for k, v in self._telegram_updates.items()
                if v < cutoff
            ]:
                del self._telegram_updates[seen_id]
            if update_id in self._telegram_updates:
                return False
            self._telegram_updates[update_id] = now
            return True

    def claim_task(
        self, task_id: str, worker_id: str, lease_seconds: int,
        *, now: str | None = None,
    ) -> tuple[dict, dict] | None:
        """Claim ONE task by id (WS5 kind-filtered worker claim).

        Same atomicity and task handling as
        :meth:`claim_next_task`, but for a specific task: the
        delivery must be pending and due, the task non-terminal.
        Returns None when the task is missing, terminal, not
        due, or already claimed — the caller moves on. A
        ``queued`` task moves to ``planning`` on claim, exactly
        as in claim_next_task.
        """
        from backend.tasks import transition_record

        now = now or _now_iso()
        lease_expires_at = _add_seconds_iso(now, lease_seconds)
        with self._lock:
            delivery = self._queue.get(_delivery_row_id(task_id))
            if (
                delivery is None
                or delivery.get("status") != "pending"
                or delivery.get("available_at") > now
            ):
                return None
            task = self._tasks.get(task_id)
            if task is None or task.get("state") in (
                "completed", "partial", "failed", "cancelled",
            ):
                return None
            delivery["status"] = "claimed"
            delivery["claimed_by"] = worker_id
            delivery["lease_expires_at"] = lease_expires_at
            delivery["last_heartbeat_at"] = now
            delivery["attempts"] += 1
            delivery["updated_at"] = now
            task["attempts"] = delivery["attempts"]
            if task.get("state") == "queued":
                transition_record(task, "planning")
            return dict(task), dict(delivery)


# -- Postgres ---------------------------------------------------------------
#
# SQL uses ``%s::jsonb`` with a pre-serialised JSON string so the same
# statements work through a mocked connection in tests (no psycopg
# type adaptation needed at the call site). Reads accept either a
# dict (psycopg returns jsonb as dict) or a JSON string.

# WS1 durable task foundation (spec §7.1, §12 WS1): the last
# three tables are task records, one queue delivery per task, and
# one action row per (task_id, action_id) — the action row id IS
# the idempotency key, so a duplicate record is a no-op by
# construction. WS3 memory (spec §8, §12 WS3) appends two more
# tables after them: token profiles (one row per owner+mint)
# and investigation history (one append-only row per completed
# investigation). WS5 monitoring (spec §10, §12 WS5) appends four
# more: subscriptions, observations, events and notifications.
# The comment lives here, not inside the SQL:
# the schema test splits _SCHEMA on ";" and expects every
# statement to be one CREATE TABLE, plus the two D-WS5V-2
# migration statements below. Existing tables are
# untouched: WS5 extends the schema, it does not migrate or
# rewrite records.
#
# D-WS5V-2 migration (6 Dec 2026, master closure B4): the
# dedup race (lookup-then-save in backend/monitor_service.py)
# is closed at the database by a UNIQUE index on the monitor
# event dedup_key. This repo has no migration runner — schema
# initialisation IS the migration mechanism — so the migration
# runs here, inside _ensure_schema, on every fresh store:
#   1. de-duplicate any rows a pre-fix deployment already
#      wrote (same dedup_key twice): keep the earliest
#      (created_at, id), delete the rest. Rows with no
#      dedup_key are untouched (the index below is partial).
#   2. CREATE UNIQUE INDEX IF NOT EXISTS on the
#      (data->>'dedup_key') expression, partial to non-NULL
#      keys. IF NOT EXISTS makes the migration idempotent and
#      safe to re-run on every startup; a database that already
#      has the index (or no duplicates) changes nothing.
# Rollback: DROP INDEX IF EXISTS
# tailproof_monitor_events_dedup_key_uidx (see
# scripts/migrations/001_monitor_events_dedup_key_down.sql) —
# dropping the index restores lookup-then-save behaviour (the
# race returns) but deletes no rows; re-running the forward
# migration re-creates it.

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tailproof_investigations (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_sessions (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_comparisons (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_transcripts (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_tasks (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_task_queue (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_task_actions (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_token_profiles (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_investigation_history (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_monitor_subscriptions (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_monitor_observations (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_monitor_events (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_monitor_notifications (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_identity_links (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_used_link_codes (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS tailproof_worker_heartbeats (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
DELETE FROM tailproof_monitor_events a USING tailproof_monitor_events b
WHERE a.data->>'dedup_key' IS NOT NULL
AND a.data->>'dedup_key' = b.data->>'dedup_key'
AND (a.created_at, a.id) > (b.created_at, b.id);
CREATE UNIQUE INDEX IF NOT EXISTS tailproof_monitor_events_dedup_key_uidx
ON tailproof_monitor_events ((data->>'dedup_key'))
WHERE data->>'dedup_key' IS NOT NULL;
CREATE TABLE IF NOT EXISTS tailproof_telegram_updates (
    id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
"""


# Advisory-lock key serialising schema initialisation across
# connections (see _ensure_schema). Any 63-bit integer works;
# this one is arbitrary and fixed so every store agrees on it.
_SCHEMA_ADVISORY_LOCK_KEY = 727271


def _is_unique_violation(exc: Exception) -> bool:
    """True when ``exc`` is a Postgres unique-violation (SQLSTATE
    23505). psycopg raises ``errors.UniqueViolation`` with
    ``pgcode == "23505"``; the class-name check keeps the test
    doubles (which raise a stand-in with the same name/pgcode)
    working without importing psycopg here.
    """
    return (
        getattr(exc, "pgcode", None) == "23505"
        or exc.__class__.__name__ == "UniqueViolation"
    )


class PostgresStore:
    """Postgres-backed store. Used only when DATABASE_URL is set.

    ``connection_factory`` is injectable for tests: it must be a
    zero-argument callable returning a connection with the psycopg
    ``cursor()`` / ``commit()`` / ``close()`` interface. The default
    factory is ``psycopg.connect(DATABASE_URL)``. The ``psycopg``
    import is deferred so importing this module never requires the
    driver (local dev without Postgres).
    """

    kind = "postgres"

    def __init__(self, database_url: str, *, connection_factory=None) -> None:
        self._database_url = database_url
        self._connection_factory = connection_factory
        self._schema_ready = False
        self._lock = threading.Lock()

    def _connect(self):
        if self._connection_factory is not None:
            return self._connection_factory()
        import psycopg  # deferred: only needed when DATABASE_URL is set

        # Bounded so an unreachable host fails in seconds, not after
        # a long default timeout — this is the startup-guard path.
        return psycopg.connect(self._database_url, connect_timeout=5)

    def verify(self) -> None:
        """Startup check: connect and initialise the schema.

        Raises ``RuntimeError`` (chaining the underlying error) when
        PostgreSQL cannot be reached or the schema cannot be created.
        Called by :func:`create_store` in production before the app
        accepts traffic, so a bad database fails startup loudly
        instead of surfacing at the first investigation write.
        """
        try:
            conn = self._connect()
        except Exception as exc:
            raise RuntimeError(
                "production database unreachable: could not connect "
                "to PostgreSQL with DATABASE_URL "
                f"({exc.__class__.__name__}: {exc})"
            ) from exc
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        except Exception as exc:
            raise RuntimeError(
                "production database not ready: schema initialisation "
                f"or readiness check failed "
                f"({exc.__class__.__name__}: {exc})"
            ) from exc
        finally:
            conn.close()

    def ping(self) -> bool:
        """Cheap readiness probe (``SELECT 1``). Never raises: the
        health endpoint reports ``False`` rather than failing."""
        try:
            conn = self._connect()
        except Exception:
            return False
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            return True
        except Exception:
            return False
        finally:
            conn.close()

    def _ensure_schema(self, conn) -> None:
        if self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            with conn.cursor() as cur:
                # Serialize schema initialisation across
                # connections (integration fix, 6 Dec 2026).
                # _ensure_schema runs on EVERY fresh store
                # instance, so 8 worker threads each with their
                # own store — or two services starting at once
                # after a deploy — used to run this DDL
                # concurrently. With the D-WS5V-2 migration in
                # _SCHEMA (unconditional pre-dedupe DELETE +
                # CREATE UNIQUE INDEX), that deadlocked
                # (DeadlockDetected on ShareLock) and collided
                # (UniqueViolation: two sessions both seeing the
                # index missing and both creating it) — reproduced
                # 5/8 concurrent verify() calls failing on the
                # integration branch. The transaction-scoped
                # advisory lock makes one initialiser run at a
                # time; the commit below releases it. The lock is
                # taken on this connection, in the same transaction
                # as the DDL.
                cur.execute(
                    "SELECT pg_advisory_xact_lock(%s)",
                    (_SCHEMA_ADVISORY_LOCK_KEY,),
                )
                cur.execute(_SCHEMA)
            conn.commit()
            # D-WS5V-2 (workstream B, kept at integration): the
            # UNIQUE index on the monitor event dedup key lives
            # in _SCHEMA above (with a pre-dedupe DELETE, so the
            # build cannot fail on pre-existing duplicate keys).
            # Workstream D's separate best-effort creation of a
            # second index on the same expression is not kept —
            # one UNIQUE index is the single enforcement point;
            # see INTEGRATION.md.
            self._schema_ready = True

    @staticmethod
    def _decode(raw) -> dict:
        if isinstance(raw, dict):
            return raw
        return json.loads(raw)

    def _upsert(self, table: str, record_id: str, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
        # G55-A fix (latent WS5 defect, found by the G55-A live
        # test): observations from extract_observation and events
        # from detect_events carry observed_at / detected_at but
        # no created_at, so the first real threshold crossing
        # crashed on Postgres (KeyError) while MemoryStore —
        # which never reads created_at — passed. The store owns
        # the row timestamps (it already overwrites updated_at
        # here), so a missing created_at defaults to the row's
        # write time instead of failing the save. Records that
        # carry created_at are untouched.
        record.setdefault("created_at", record["updated_at"])
        payload = json.dumps(record)
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO {table} (id, data, created_at, updated_at)"
                    " VALUES (%s, %s::jsonb, %s, %s)"
                    " ON CONFLICT (id) DO UPDATE SET"
                    " data = EXCLUDED.data, updated_at = EXCLUDED.updated_at",
                    (record_id, payload, record["created_at"],
                     record["updated_at"]),
                )
            conn.commit()
        finally:
            conn.close()
        return record

    def save_investigation(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_investigations", record["investigation_id"], record
        )

    def get_investigation(self, investigation_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_investigations WHERE id = %s",
                    (investigation_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def list_investigations(self, limit: int = 20) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_investigations"
                    " ORDER BY created_at DESC LIMIT %s",
                    (limit,),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def save_session(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_sessions", record["session_id"], record
        )

    def get_session(self, session_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_sessions WHERE id = %s",
                    (session_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def save_comparison(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_comparisons", record["comparison_id"], record
        )

    def get_comparison(self, comparison_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_comparisons WHERE id = %s",
                    (comparison_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def get_transcript(self, investigation_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_transcripts WHERE id = %s",
                    (investigation_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def list_comparisons(self, limit: int = 20) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_comparisons"
                    " ORDER BY created_at DESC LIMIT %s",
                    (limit,),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def append_transcript(
        self, investigation_id: str, entries: list[dict], *,
        supersede_last_assistant: bool = False,
    ) -> dict:
        """Append entries to one investigation's transcript.

        ``SELECT ... FOR UPDATE`` + ``UPDATE`` in one connection /
        transaction, so concurrent appends serialise on the row
        lock and cannot lose entries or reuse a seq. The row is
        inserted on first use, with ``ON CONFLICT (id) DO UPDATE``
        (matching ``_upsert``) as the safety net for the
        first-insert race: two concurrent first appends can both
        ``SELECT`` no row, and without it the loser's plain
        ``INSERT`` would die on a unique violation. One commit for
        the whole append.
        """
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_transcripts"
                    " WHERE id = %s FOR UPDATE",
                    (investigation_id,),
                )
                row = cur.fetchone()
                if row:
                    record = self._decode(row[0])
                    existed = True
                else:
                    now = _now_iso()
                    record = {
                        "investigation_id": investigation_id,
                        "entries": [],
                        "created_at": now,
                        "updated_at": now,
                    }
                    existed = False
                _append_to_transcript_record(
                    record, entries,
                    supersede_last_assistant=supersede_last_assistant,
                )
                payload = json.dumps(record)
                if existed:
                    cur.execute(
                        "UPDATE tailproof_transcripts SET"
                        " data = %s::jsonb, updated_at = %s"
                        " WHERE id = %s",
                        (payload, record["updated_at"], investigation_id),
                    )
                else:
                    cur.execute(
                        "INSERT INTO tailproof_transcripts"
                        " (id, data, created_at, updated_at)"
                        " VALUES (%s, %s::jsonb, %s, %s)"
                        " ON CONFLICT (id) DO UPDATE SET"
                        " data = EXCLUDED.data,"
                        " updated_at = EXCLUDED.updated_at",
                        (
                            investigation_id,
                            payload,
                            record["created_at"],
                            record["updated_at"],
                        ),
                    )
            conn.commit()
        finally:
            conn.close()
        return _copy_transcript(record)

    # -- WS1 durable tasks --------------------------------------------------
    #
    # Same contract as MemoryStore, but each operation runs in one
    # connection/transaction with row locks, so concurrent API and
    # worker processes get the same atomicity the in-process lock
    # gives MemoryStore. The atomicity-critical paths are:
    #
    # - transition_task: SELECT ... FOR UPDATE + guarded UPDATE
    #   (compare-and-swap on the current state).
    # - claim_next_task: SELECT ... FOR UPDATE SKIP LOCKED picks
    #   one due delivery; the delivery claim and the task
    #   queued -> planning transition commit together.
    # - record_action: INSERT ... ON CONFLICT DO NOTHING on the
    #   (task_id, action_id) row id — a duplicate is a no-op.
    #
    # SQL uses ``%s::jsonb`` with a pre-serialised JSON string,
    # matching the existing methods, so the same statements work
    # through a mocked connection in tests.

    def save_task(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_tasks", record["task_id"], record
        )

    def get_task(self, task_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_tasks WHERE id = %s",
                    (task_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def get_task_by_idempotency_key(
        self, owner: str, key: str,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_tasks"
                    " WHERE data->>'owner' = %s"
                    " AND data->>'idempotency_key' = %s"
                    " LIMIT 1",
                    (owner, key),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def list_tasks(
        self, limit: int = 20, state: str | None = None,
        owner: str | None = None,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                clauses: list[str] = []
                params: list = []
                if state is not None:
                    clauses.append("data->>'state' = %s")
                    params.append(state)
                if owner is not None:
                    clauses.append("data->>'owner' = %s")
                    params.append(owner)
                where = (
                    " WHERE " + " AND ".join(clauses)
                    if clauses else ""
                )
                params.append(limit)
                cur.execute(
                    "SELECT data FROM tailproof_tasks"
                    + where +
                    " ORDER BY created_at DESC LIMIT %s",
                    tuple(params),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def transition_task(
        self, task_id: str, expected_states, new_state: str, **updates,
    ) -> dict | None:
        """Compare-and-swap on the current state (see MemoryStore
        for the contract). The row lock serialises concurrent
        transitions; the guarded UPDATE is the second safety net
        and its rowcount decides the outcome."""
        from backend.tasks import transition_record

        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_tasks"
                    " WHERE id = %s FOR UPDATE",
                    (task_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                record = self._decode(row[0])
                if record.get("state") not in expected_states:
                    return None
                transition_record(record, new_state, **updates)
                payload = json.dumps(record)
                cur.execute(
                    "UPDATE tailproof_tasks SET data = %s::jsonb,"
                    " updated_at = %s WHERE id = %s"
                    " AND data->>'state' = ANY(%s::text[])",
                    (
                        payload,
                        record["updated_at"],
                        task_id,
                        list(expected_states),
                    ),
                )
                if cur.rowcount == 0:
                    return None
            conn.commit()
        finally:
            conn.close()
        return record

    def enqueue_task(
        self, task_id: str, *, max_attempts: int = 3,
        available_at: str | None = None,
    ) -> dict:
        """Idempotent enqueue: INSERT ... ON CONFLICT DO NOTHING —
        a delivery row already present is returned untouched."""
        delivery = _new_delivery(
            task_id, max_attempts=max_attempts, available_at=available_at
        )
        payload = json.dumps(delivery)
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO tailproof_task_queue"
                    " (id, task_id, data, created_at, updated_at)"
                    " VALUES (%s, %s, %s::jsonb, %s, %s)"
                    " ON CONFLICT (id) DO NOTHING RETURNING data",
                    (
                        _delivery_row_id(task_id),
                        task_id,
                        payload,
                        delivery["created_at"],
                        delivery["updated_at"],
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "SELECT data FROM tailproof_task_queue WHERE id = %s",
                        (_delivery_row_id(task_id),),
                    )
                    row = cur.fetchone()
            conn.commit()
        finally:
            conn.close()
        return self._decode(row[0])

    def requeue_task(
        self, task_id: str, *, available_at: str | None = None,
    ) -> dict | None:
        """Return a finished delivery to ``pending`` (see
        MemoryStore for the contract)."""
        now = available_at or _now_iso()
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_task_queue"
                    " WHERE id = %s FOR UPDATE",
                    (_delivery_row_id(task_id),),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                delivery = self._decode(row[0])
                if delivery.get("status") not in ("done", "failed"):
                    return None
                delivery["status"] = "pending"
                delivery["available_at"] = now
                delivery["claimed_by"] = None
                delivery["lease_expires_at"] = None
                delivery["last_heartbeat_at"] = None
                delivery["updated_at"] = now
                self._save_delivery(cur, delivery, now)
            conn.commit()
        finally:
            conn.close()
        return delivery

    def get_delivery(self, task_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_task_queue WHERE id = %s",
                    (_delivery_row_id(task_id),),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def claim_next_task(
        self, worker_id: str, lease_seconds: int, *, now: str | None = None,
    ) -> tuple[dict, dict] | None:
        """Atomically claim the oldest due delivery and take
        ownership of its task (see MemoryStore for the
        contract). One transaction: the SKIP LOCKED pick, the
        delivery claim and the task transition commit together,
        so two workers can never claim the same task."""
        from backend.tasks import is_terminal, transition_record

        now = now or _now_iso()
        lease_expires_at = _add_seconds_iso(now, lease_seconds)
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                while True:
                    cur.execute(
                        "SELECT id FROM tailproof_task_queue"
                        " WHERE data->>'status' = 'pending'"
                        " AND data->>'available_at' <= %s"
                        " ORDER BY data->>'created_at' ASC, id ASC"
                        " LIMIT 1 FOR UPDATE SKIP LOCKED",
                        (now,),
                    )
                    picked = cur.fetchone()
                    if picked is None:
                        return None
                    delivery_id = picked[0]
                    cur.execute(
                        "SELECT data FROM tailproof_task_queue"
                        " WHERE id = %s FOR UPDATE",
                        (delivery_id,),
                    )
                    delivery = self._decode(cur.fetchone()[0])
                    cur.execute(
                        "SELECT data FROM tailproof_tasks"
                        " WHERE id = %s FOR UPDATE",
                        (delivery["task_id"],),
                    )
                    task_row = cur.fetchone()
                    if task_row is None:
                        delivery["status"] = "cancelled"
                        delivery["updated_at"] = now
                        cur.execute(
                            "UPDATE tailproof_task_queue SET"
                            " data = %s::jsonb, updated_at = %s"
                            " WHERE id = %s",
                            (
                                json.dumps(delivery),
                                now,
                                delivery_id,
                            ),
                        )
                        conn.commit()
                        continue
                    task = self._decode(task_row[0])
                    if is_terminal(task.get("state")):
                        delivery["status"] = "cancelled"
                        delivery["updated_at"] = now
                        cur.execute(
                            "UPDATE tailproof_task_queue SET"
                            " data = %s::jsonb, updated_at = %s"
                            " WHERE id = %s",
                            (
                                json.dumps(delivery),
                                now,
                                delivery_id,
                            ),
                        )
                        conn.commit()
                        continue
                    delivery["status"] = "claimed"
                    delivery["claimed_by"] = worker_id
                    delivery["lease_expires_at"] = lease_expires_at
                    delivery["last_heartbeat_at"] = now
                    delivery["attempts"] += 1
                    delivery["updated_at"] = now
                    task["attempts"] = delivery["attempts"]
                    if task.get("state") == "queued":
                        transition_record(task, "planning")
                    cur.execute(
                        "UPDATE tailproof_task_queue SET"
                        " data = %s::jsonb, updated_at = %s WHERE id = %s",
                        (json.dumps(delivery), now, delivery_id),
                    )
                    cur.execute(
                        "UPDATE tailproof_tasks SET data = %s::jsonb,"
                        " updated_at = %s WHERE id = %s",
                        (
                            json.dumps(task),
                            task["updated_at"],
                            task["task_id"],
                        ),
                    )
                    conn.commit()
                    return task, delivery
        finally:
            conn.close()

    def _delivery_for_update(
        self, cur, delivery_id: str, worker_id: str,
    ) -> dict | None:
        """Load a delivery row locked for update and verify this
        worker owns its lease. Returns None when the row is
        missing, not claimed, or claimed by another worker."""
        cur.execute(
            "SELECT data FROM tailproof_task_queue WHERE id = %s FOR UPDATE",
            (delivery_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        delivery = self._decode(row[0])
        if (
            delivery.get("status") != "claimed"
            or delivery.get("claimed_by") != worker_id
        ):
            return None
        return delivery

    def _save_delivery(self, cur, delivery: dict, now: str) -> None:
        cur.execute(
            "UPDATE tailproof_task_queue SET data = %s::jsonb,"
            " updated_at = %s WHERE id = %s",
            (json.dumps(delivery), now, delivery["delivery_id"]),
        )

    def heartbeat_delivery(
        self, delivery_id: str, worker_id: str, lease_seconds: int,
        *, now: str | None = None,
    ) -> dict | None:
        now = now or _now_iso()
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                delivery = self._delivery_for_update(
                    cur, delivery_id, worker_id
                )
                if delivery is None:
                    return None
                delivery["lease_expires_at"] = _add_seconds_iso(
                    now, lease_seconds
                )
                delivery["last_heartbeat_at"] = now
                delivery["updated_at"] = now
                self._save_delivery(cur, delivery, now)
            conn.commit()
        finally:
            conn.close()
        return delivery

    def complete_delivery(
        self, delivery_id: str, worker_id: str, *, now: str | None = None,
    ) -> dict | None:
        return self.finish_delivery(
            delivery_id, worker_id, "done", now=now
        )

    def finish_delivery(
        self, delivery_id: str, worker_id: str, outcome: str,
        *, now: str | None = None,
    ) -> dict | None:
        if outcome not in ("done", "failed"):
            raise ValueError(f"unknown delivery outcome: {outcome!r}")
        now = now or _now_iso()
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                delivery = self._delivery_for_update(
                    cur, delivery_id, worker_id
                )
                if delivery is None:
                    return None
                delivery["status"] = outcome
                delivery["claimed_by"] = None
                delivery["lease_expires_at"] = None
                delivery["updated_at"] = now
                self._save_delivery(cur, delivery, now)
            conn.commit()
        finally:
            conn.close()
        return delivery

    def cancel_delivery(
        self, delivery_id: str, *, now: str | None = None,
    ) -> dict | None:
        now = now or _now_iso()
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_task_queue"
                    " WHERE id = %s FOR UPDATE",
                    (delivery_id,),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                delivery = self._decode(row[0])
                if delivery.get("status") not in ("pending", "claimed"):
                    return None
                delivery["status"] = "cancelled"
                delivery["claimed_by"] = None
                delivery["lease_expires_at"] = None
                delivery["updated_at"] = now
                self._save_delivery(cur, delivery, now)
            conn.commit()
        finally:
            conn.close()
        return delivery

    def reclaim_lease(
        self, task_id: str, *, now: str | None = None,
    ) -> tuple[dict, dict] | None:
        """Atomically reclaim an expired lease (see MemoryStore
        for the contract). One transaction: the delivery claim
        and the task reset commit together."""
        from backend.tasks import is_terminal, reset_for_recovery

        now = now or _now_iso()
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_task_queue"
                    " WHERE id = %s FOR UPDATE",
                    (_delivery_row_id(task_id),),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                delivery = self._decode(row[0])
                if (
                    delivery.get("status") != "claimed"
                    or not delivery.get("lease_expires_at")
                    or delivery["lease_expires_at"] > now
                ):
                    return None
                cur.execute(
                    "SELECT data FROM tailproof_tasks"
                    " WHERE id = %s FOR UPDATE",
                    (task_id,),
                )
                task_row = cur.fetchone()
                if task_row is None:
                    return None
                task = self._decode(task_row[0])
                if is_terminal(task.get("state")):
                    return None
                delivery["status"] = "pending"
                delivery["claimed_by"] = None
                delivery["lease_expires_at"] = None
                delivery["available_at"] = now
                delivery["updated_at"] = now
                reset_for_recovery(task)
                self._save_delivery(cur, delivery, now)
                cur.execute(
                    "UPDATE tailproof_tasks SET data = %s::jsonb,"
                    " updated_at = %s WHERE id = %s",
                    (json.dumps(task), task["updated_at"], task_id),
                )
            conn.commit()
        finally:
            conn.close()
        return task, delivery

    def fail_delivery(
        self, delivery_id: str, worker_id: str, error: str, *,
        retry_delay_s: int, now: str | None = None,
    ) -> dict | None:
        now = now or _now_iso()
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                delivery = self._delivery_for_update(
                    cur, delivery_id, worker_id
                )
                if delivery is None:
                    return None
                delivery["claimed_by"] = None
                delivery["lease_expires_at"] = None
                delivery["updated_at"] = now
                if delivery["attempts"] >= delivery["max_attempts"]:
                    delivery["status"] = "dead"
                    delivery["dead_letter_reason"] = error
                else:
                    delivery["status"] = "pending"
                    delivery["available_at"] = _add_seconds_iso(
                        now, retry_delay_s
                    )
                self._save_delivery(cur, delivery, now)
            conn.commit()
        finally:
            conn.close()
        return delivery

    def list_dead_letters(self, limit: int = 20) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_task_queue"
                    " WHERE data->>'status' = 'dead'"
                    " ORDER BY data->>'updated_at' DESC LIMIT %s",
                    (limit,),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def queue_stats(self, *, now: str | None = None) -> dict:
        now = now or _now_iso()
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data->>'status', COUNT(*)"
                    " FROM tailproof_task_queue"
                    " GROUP BY data->>'status'"
                )
                counts = {row[0]: row[1] for row in cur.fetchall()}
                cur.execute(
                    "SELECT MIN(data->>'created_at')"
                    " FROM tailproof_task_queue"
                    " WHERE data->>'status' = 'pending'"
                )
                oldest_row = cur.fetchone()
                cur.execute(
                    "SELECT COUNT(*) FROM tailproof_task_queue"
                    " WHERE data->>'status' = 'claimed'"
                    " AND data->>'lease_expires_at' <= %s",
                    (now,),
                )
                expired_row = cur.fetchone()
        finally:
            conn.close()
        return {
            "pending": counts.get("pending", 0),
            "claimed": counts.get("claimed", 0),
            "done": counts.get("done", 0),
            "failed": counts.get("failed", 0),
            "dead": counts.get("dead", 0),
            "cancelled": counts.get("cancelled", 0),
            "oldest_pending_at": (
                oldest_row[0] if oldest_row else None
            ),
            "expired_leases": expired_row[0] if expired_row else 0,
        }

    def record_action(
        self, task_id: str, action_id: str, kind: str, status: str,
        payload: dict | None, result: dict | None, error: dict | None,
        attempt: int,
    ) -> tuple[dict, bool]:
        """Idempotent action record: INSERT ... ON CONFLICT (id)
        DO NOTHING on the ``task_id:action_id`` row id. A
        duplicate returns the original record with created=False.
        """
        now = _now_iso()
        row_id = _action_row_id(task_id, action_id)
        record = {
            "action_id": action_id,
            "task_id": task_id,
            "kind": kind,
            "status": status,
            "payload": payload,
            "result": result,
            "error": error,
            "attempt": attempt,
            "created_at": now,
            "updated_at": now,
        }
        payload_json = json.dumps(record)
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO tailproof_task_actions"
                    " (id, task_id, data, created_at, updated_at)"
                    " VALUES (%s, %s, %s::jsonb, %s, %s)"
                    " ON CONFLICT (id) DO NOTHING RETURNING data",
                    (row_id, task_id, payload_json, now, now),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "SELECT data FROM tailproof_task_actions"
                        " WHERE id = %s",
                        (row_id,),
                    )
                    row = cur.fetchone()
                    created = False
                else:
                    created = True
            conn.commit()
        finally:
            conn.close()
        return self._decode(row[0]), created

    def list_actions(self, task_id: str) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_task_actions"
                    " WHERE task_id = %s ORDER BY created_at ASC",
                    (task_id,),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    # -- WS3 memory (spec §8) ----------------------------------------------
    #
    # Same contract as MemoryStore, one connection/transaction
    # per operation. Profiles upsert by (owner, mint); history
    # rows are append-only inserts (the ``supersedes`` link is
    # written once, the prior row is never updated); retention
    # deletes the oldest rows beyond ``keep`` in one statement
    # and reports the deleted count via rowcount.

    def save_token_profile(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_token_profiles", record["profile_id"], record
        )

    def get_token_profile(self, profile_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_token_profiles"
                    " WHERE id = %s",
                    (profile_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def list_token_profiles(
        self, owner: str, limit: int = 20,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_token_profiles"
                    " WHERE data->>'owner' = %s"
                    " ORDER BY data->>'updated_at' DESC LIMIT %s",
                    (owner, limit),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def save_investigation_history(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_investigation_history",
            record["history_id"], record,
        )

    def list_investigation_history(
        self, owner: str, mint: str, limit: int = 10,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_investigation_history"
                    " WHERE data->>'owner' = %s"
                    " AND data->>'mint' = %s"
                    " ORDER BY data->>'observed_at' DESC, id DESC"
                    " LIMIT %s",
                    (owner, mint, limit),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def prune_investigation_history(
        self, owner: str, mint: str, keep: int,
    ) -> int:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM tailproof_investigation_history"
                    " WHERE id IN ("
                    " SELECT id FROM tailproof_investigation_history"
                    " WHERE data->>'owner' = %s"
                    " AND data->>'mint' = %s"
                    " ORDER BY data->>'observed_at' DESC, id DESC"
                    " OFFSET %s)",
                    (owner, mint, keep),
                )
                deleted = cur.rowcount
            conn.commit()
        finally:
            conn.close()
        return deleted

    # -- WS5 monitoring (spec §10) ------------------------------------------
    #
    # Same contract as MemoryStore, one connection/transaction
    # per operation. Subscriptions upsert by id; observations,
    # events and notifications are write-once rows keyed by
    # their own ids.

    def save_monitor_subscription(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_monitor_subscriptions",
            record["subscription_id"], record,
        )

    def get_monitor_subscription(
        self, subscription_id: str,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_monitor_subscriptions"
                    " WHERE id = %s",
                    (subscription_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def list_monitor_subscriptions(
        self, owner: str | None = None, state: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                conditions = []
                params: list = []
                if owner is not None:
                    conditions.append("data->>'owner' = %s")
                    params.append(owner)
                if state is not None:
                    conditions.append("data->>'state' = %s")
                    params.append(state)
                where = (
                    " WHERE " + " AND ".join(conditions)
                    if conditions else ""
                )
                params.append(limit)
                cur.execute(
                    "SELECT data FROM tailproof_monitor_subscriptions"
                    + where +
                    " ORDER BY created_at DESC LIMIT %s",
                    tuple(params),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def save_monitor_observation(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_monitor_observations",
            record["observation_id"], record,
        )

    def get_monitor_observation(
        self, observation_id: str,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_monitor_observations"
                    " WHERE id = %s",
                    (observation_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def list_monitor_observations(
        self, subscription_id: str, limit: int = 20,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_monitor_observations"
                    " WHERE data->>'subscription_id' = %s"
                    " ORDER BY data->>'observed_at' DESC LIMIT %s",
                    (subscription_id, limit),
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def save_monitor_event(self, record: dict) -> dict:
        """Dedup-aware event save (D-WS5V-2).

        Same upsert-on-id as :meth:`_upsert`, but a row whose
        dedup_key already belongs to a DIFFERENT event_id is
        refused by the database UNIQUE index (see _SCHEMA) and
        the FIRST row is returned unchanged instead — the
        second save loses the race, it does not create a
        duplicate and does not overwrite the winner. Re-saving
        the SAME event_id (status updates) always applies. The
        insert runs behind a SAVEPOINT so the unique violation
        does not poison the connection: on violation the save
        rolls back to the savepoint, reads the existing row by
        dedup_key and returns it. Any other error propagates.
        """
        record = dict(record)
        record["updated_at"] = _now_iso()
        record.setdefault("created_at", record["updated_at"])
        payload = json.dumps(record)
        dedup_key = record.get("dedup_key")
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT monitor_event_save")
                try:
                    cur.execute(
                        "INSERT INTO tailproof_monitor_events"
                        " (id, data, created_at, updated_at)"
                        " VALUES (%s, %s::jsonb, %s, %s)"
                        " ON CONFLICT (id) DO UPDATE SET"
                        " data = EXCLUDED.data,"
                        " updated_at = EXCLUDED.updated_at",
                        (record["event_id"], payload,
                         record["created_at"], record["updated_at"]),
                    )
                except Exception as exc:
                    if not _is_unique_violation(exc):
                        raise
                    cur.execute("ROLLBACK TO SAVEPOINT monitor_event_save")
                    cur.execute(
                        "SELECT data FROM tailproof_monitor_events"
                        " WHERE data->>'dedup_key' = %s LIMIT 1",
                        (dedup_key,),
                    )
                    row = cur.fetchone()
                    conn.commit()
                    if row is not None:
                        return self._decode(row[0])
                    raise
                cur.execute("RELEASE SAVEPOINT monitor_event_save")
            conn.commit()
        finally:
            conn.close()
        return record

    def get_monitor_event(self, event_id: str) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_monitor_events"
                    " WHERE id = %s",
                    (event_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def get_monitor_event_by_dedup_key(
        self, dedup_key: str,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_monitor_events"
                    " WHERE data->>'dedup_key' = %s LIMIT 1",
                    (dedup_key,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def get_last_notified_at(
        self, subscription_id: str, event_type: str,
    ) -> str | None:
        """D-WS5V-1: most recent notification time for
        (subscription, event type), filtered server-side — the
        cooldown check never pages through newest-N events.
        ``notified_at`` is an ISO UTC string, so ordering by it
        orders by time. None when no notification of this type
        was ever sent for the subscription.
        """
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data->>'notified_at'"
                    " FROM tailproof_monitor_events"
                    " WHERE data->>'subscription_id' = %s"
                    " AND data->>'event_type' = %s"
                    " AND data->>'notified_at' IS NOT NULL"
                    " ORDER BY data->>'notified_at' DESC LIMIT 1",
                    (subscription_id, event_type),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return row[0] if row else None

    def list_monitor_events(
        self, subscription_id: str | None, limit: int = 20,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                if subscription_id is None:
                    cur.execute(
                        "SELECT data FROM tailproof_monitor_events"
                        " ORDER BY data->>'detected_at' DESC LIMIT %s",
                        (limit,),
                    )
                else:
                    cur.execute(
                        "SELECT data FROM tailproof_monitor_events"
                        " WHERE data->>'subscription_id' = %s"
                        " ORDER BY data->>'detected_at' DESC LIMIT %s",
                        (subscription_id, limit),
                    )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    def save_monitor_notification(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_monitor_notifications",
            record["notification_id"], record,
        )

    def get_monitor_notification(
        self, notification_id: str,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_monitor_notifications"
                    " WHERE id = %s",
                    (notification_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def get_monitor_notification_by_event(
        self, event_id: str,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_monitor_notifications"
                    " WHERE data->>'event_id' = %s LIMIT 1",
                    (event_id,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def list_monitor_notifications(
        self, subscription_id: str | None, limit: int = 20,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                if subscription_id is None:
                    cur.execute(
                        "SELECT data FROM tailproof_monitor_notifications"
                        " ORDER BY created_at DESC LIMIT %s",
                        (limit,),
                    )
                else:
                    cur.execute(
                        "SELECT data FROM tailproof_monitor_notifications"
                        " WHERE data->>'subscription_id' = %s"
                        " ORDER BY created_at DESC LIMIT %s",
                        (subscription_id, limit),
                    )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    # -- G55-B identity links (Postgres) ----------------------------------
    # One link per chat, keyed by chat id: the row id IS the chat
    # id, so a re-link upserts over the previous binding.

    def save_identity_link(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_identity_links", str(int(record["chat_id"])), record
        )

    def get_identity_link_by_chat(
        self, chat_id: int,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_identity_links"
                    " WHERE id = %s",
                    (str(int(chat_id)),),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def delete_identity_link(self, chat_id: int) -> bool:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM tailproof_identity_links WHERE id = %s",
                    (str(int(chat_id)),),
                )
                deleted = cur.rowcount > 0
            conn.commit()
        finally:
            conn.close()
        return deleted

    def list_identity_links(
        self, tenant_id: str | None = None, limit: int = 100,
    ) -> list[dict]:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                if tenant_id is None:
                    cur.execute(
                        "SELECT data FROM tailproof_identity_links"
                        " ORDER BY created_at DESC LIMIT %s",
                        (limit,),
                    )
                else:
                    cur.execute(
                        "SELECT data FROM tailproof_identity_links"
                        " WHERE data->>'tenant_id' = %s"
                        " ORDER BY created_at DESC LIMIT %s",
                        (tenant_id, limit),
                    )
                rows = cur.fetchall()
        finally:
            conn.close()
        return [self._decode(row[0]) for row in rows]

    # -- used link codes (Postgres, single-use, 6 Dec 2026) ------------
    # One row per consumed code, row id = the code's SHA-256
    # fingerprint. The claim is INSERT ... ON CONFLICT DO
    # NOTHING RETURNING id: the primary key makes the claim
    # atomic across processes, so two concurrent /link
    # attempts — or a worker and a restarted worker — cannot
    # both consume the same code. This mirrors
    # claim_telegram_update (master closure D1).

    def claim_used_link_code(
        self, code_hash: str, record: dict,
    ) -> bool:
        record = dict(record)
        record.setdefault("created_at", _now_iso())
        record["updated_at"] = _now_iso()
        payload = json.dumps(record)
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO tailproof_used_link_codes"
                    " (id, data, created_at, updated_at)"
                    " VALUES (%s, %s::jsonb, %s, %s)"
                    " ON CONFLICT (id) DO NOTHING RETURNING id",
                    (
                        code_hash,
                        payload,
                        record["created_at"],
                        record["updated_at"],
                    ),
                )
                claimed = cur.fetchone() is not None
            conn.commit()
            return claimed
        finally:
            conn.close()

    def is_used_link_code(self, code_hash: str) -> bool:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_used_link_codes"
                    " WHERE id = %s",
                    (code_hash,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return row is not None

    def release_used_link_code(self, code_hash: str) -> bool:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM tailproof_used_link_codes WHERE id = %s",
                    (code_hash,),
                )
                released = cur.rowcount > 0
            conn.commit()
        finally:
            conn.close()
        return released

    def save_worker_heartbeat(self, record: dict) -> dict:
        return self._upsert(
            "tailproof_worker_heartbeats", str(record["worker_id"]), record
        )

    def get_worker_heartbeat(
        self, worker_id: str,
    ) -> dict | None:
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_worker_heartbeats"
                    " WHERE id = %s",
                    (str(worker_id),),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        return self._decode(row[0]) if row else None

    def claim_telegram_update(self, update_id: int) -> bool:
        """Claim one Telegram update id (master closure D1).

        INSERT ... ON CONFLICT DO NOTHING is the atomic claim:
        True when this process inserted the row (process the
        update), False when another poller — or an earlier
        incarnation of this worker across a restart — already
        claimed it (skip it). Rows older than 48 h are pruned
        best-effort on claim; a prune failure never blocks the
        claim itself.
        """
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            now = _now_iso()
            with conn.cursor() as cur:
                try:
                    cur.execute(
                        "DELETE FROM tailproof_telegram_updates"
                        " WHERE created_at < NOW() - INTERVAL '48 hours'"
                    )
                except Exception:  # noqa: BLE001 - best-effort prune
                    try:
                        conn.rollback()
                    except Exception:  # noqa: BLE001 - best-effort
                        pass
                cur.execute(
                    "INSERT INTO tailproof_telegram_updates"
                    " (id, data, created_at, updated_at)"
                    " VALUES (%s, %s::jsonb, %s, %s)"
                    " ON CONFLICT (id) DO NOTHING RETURNING id",
                    (
                        str(update_id),
                        json.dumps({"update_id": update_id}),
                        now,
                        now,
                    ),
                )
                claimed = cur.fetchone() is not None
            conn.commit()
            return claimed
        finally:
            conn.close()

    # -- WS5 claim-by-id (kind-filtered worker claim) ------------------------

    def claim_task(
        self, task_id: str, worker_id: str, lease_seconds: int,
        *, now: str | None = None,
    ) -> tuple[dict, dict] | None:
        """Claim ONE task by id (see MemoryStore for the
        contract). One transaction: the delivery row lock, the
        due/pending check, the delivery claim and the task
        queued -> planning transition commit together, so two
        workers can never claim the same task."""
        from backend.tasks import is_terminal, transition_record

        now = now or _now_iso()
        lease_expires_at = _add_seconds_iso(now, lease_seconds)
        conn = self._connect()
        try:
            self._ensure_schema(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT data FROM tailproof_task_queue"
                    " WHERE id = %s FOR UPDATE",
                    (_delivery_row_id(task_id),),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                delivery = self._decode(row[0])
                if (
                    delivery.get("status") != "pending"
                    or delivery.get("available_at") > now
                ):
                    return None
                cur.execute(
                    "SELECT data FROM tailproof_tasks"
                    " WHERE id = %s FOR UPDATE",
                    (task_id,),
                )
                task_row = cur.fetchone()
                if task_row is None:
                    return None
                task = self._decode(task_row[0])
                if is_terminal(task.get("state")):
                    return None
                delivery["status"] = "claimed"
                delivery["claimed_by"] = worker_id
                delivery["lease_expires_at"] = lease_expires_at
                delivery["last_heartbeat_at"] = now
                delivery["attempts"] += 1
                delivery["updated_at"] = now
                task["attempts"] = delivery["attempts"]
                if task.get("state") == "queued":
                    transition_record(task, "planning")
                self._save_delivery(cur, delivery, now)
                cur.execute(
                    "UPDATE tailproof_tasks SET data = %s::jsonb,"
                    " updated_at = %s WHERE id = %s",
                    (
                        json.dumps(task),
                        task["updated_at"],
                        task["task_id"],
                    ),
                )
                conn.commit()
                return task, delivery
        finally:
            conn.close()


def create_store(database_url: str | None, *, require_postgres: bool = False) -> Store:
    """Select the store: Postgres when DATABASE_URL is set, else memory.

    ``require_postgres`` is True only in production (D-30): a missing
    DATABASE_URL, an unreachable PostgreSQL, or a schema that cannot
    be initialised all raise ``RuntimeError`` here, so the app fails
    startup loudly instead of silently falling back to MemoryStore.
    Development and tests keep deliberate MemoryStore use by leaving
    ``require_postgres`` False (the default) or by injecting a store
    explicitly into :func:`backend.main.create_app`.
    """
    if require_postgres:
        if not database_url:
            raise RuntimeError(
                "production requires DATABASE_URL: refusing to start "
                "on MemoryStore because production data would be "
                "lost on restart. Set DATABASE_URL to the Railway "
                "PostgreSQL connection string."
            )
        store = PostgresStore(database_url)
        store.verify()
        return store
    if database_url:
        return PostgresStore(database_url)
    return MemoryStore()
