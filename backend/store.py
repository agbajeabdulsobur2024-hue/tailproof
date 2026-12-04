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
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Protocol


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now_ms() -> int:
    return int(time.time() * 1000)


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


class MemoryStore:
    """In-process store. Default when DATABASE_URL is unset."""

    kind = "memory"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._investigations: dict[str, dict] = {}
        self._sessions: dict[str, dict] = {}
        self._comparisons: dict[str, dict] = {}
        self._transcripts: dict[str, dict] = {}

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


# -- Postgres ---------------------------------------------------------------
#
# SQL uses ``%s::jsonb`` with a pre-serialised JSON string so the same
# statements work through a mocked connection in tests (no psycopg
# type adaptation needed at the call site). Reads accept either a
# dict (psycopg returns jsonb as dict) or a JSON string.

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
"""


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
                cur.execute(_SCHEMA)
            conn.commit()
            self._schema_ready = True

    @staticmethod
    def _decode(raw) -> dict:
        if isinstance(raw, dict):
            return raw
        return json.loads(raw)

    def _upsert(self, table: str, record_id: str, record: dict) -> dict:
        record = dict(record)
        record["updated_at"] = _now_iso()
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
