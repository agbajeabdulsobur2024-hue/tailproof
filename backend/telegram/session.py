"""Telegram chat-id → session mapping.

One session per Telegram chat id, stored server-side in the
existing sessions table (Postgres in production) through the
existing ``store.save_session`` / ``store.get_session`` — this
module changes no store code.

- Session ids are DETERMINISTIC: ``"tg-<chat_id>"``. The worker
  NEVER accepts a ``session_id`` from a Telegram user; the chat
  id IS the session key, so there is no cross-chat leakage path
  by construction and no "list other users' sessions" operation.
- Group sessions are separate records keyed by the group chat id
  and hold no ``current_mint`` carried over from a private chat:
  a group investigation is a fresh, group-scoped session.
- Comparison slots use the same additive shape as the web
  (compare-design.md §3): ``comparison: {slot_a, slot_b,
  created_at, basis}`` holding investigation ids, never mints.
  The single-slot fields are kept for back-compat; comparison
  never rebinds the primary slot.
"""

from __future__ import annotations

from datetime import datetime, timezone

from backend.store import new_session

GROUP_CHAT_TYPES = frozenset({"group", "supergroup"})

COMPARISON_BASIS_STORED_REPORTS = "stored-reports"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def telegram_session_id(chat_id: int) -> str:
    """Deterministic session id for a Telegram chat."""
    return f"tg-{chat_id}"


def new_telegram_session(chat_id: int, *, chat_type: str = "private") -> dict:
    """A fresh session record for one Telegram chat.

    Same base shape as :func:`backend.store.new_session` plus the
    Telegram chat key, the chat type, and the additive comparison
    slots. A group session starts with no ``current_mint``: groups
    never inherit private-chat context.
    """
    record = new_session()
    record["session_id"] = telegram_session_id(chat_id)
    record["telegram_chat_id"] = chat_id
    record["chat_type"] = chat_type
    record["comparison"] = {
        "slot_a": None,
        "slot_b": None,
        "created_at": _now_iso(),
        "basis": COMPARISON_BASIS_STORED_REPORTS,
    }
    return record


def get_or_create_session(store, chat_id: int, *, chat_type: str = "private") -> dict:
    """Load the session for a chat, creating it when absent.

    Sessions created before comparison slots existed are migrated
    additively (the ``comparison`` object is added, nothing else
    changes) and re-saved. A group record that somehow carries a
    ``current_mint`` is reset to no context: group sessions must
    never carry private-chat context.
    """
    session_id = telegram_session_id(chat_id)
    record = store.get_session(session_id)
    if record is None:
        record = new_telegram_session(chat_id, chat_type=chat_type)
        return store.save_session(record)
    changed = False
    if "comparison" not in record or not isinstance(record.get("comparison"), dict):
        record["comparison"] = {
            "slot_a": None,
            "slot_b": None,
            "created_at": _now_iso(),
            "basis": COMPARISON_BASIS_STORED_REPORTS,
        }
        changed = True
    if chat_type in GROUP_CHAT_TYPES and record.get("current_mint") is not None:
        record["current_mint"] = None
        record["current_investigation_id"] = None
        changed = True
    if changed:
        return store.save_session(record)
    return record


def set_comparison_slot(
    session: dict, slot: str, investigation_id: str | None
) -> dict:
    """Fill (or clear) one comparison slot with an investigation id.

    Slots hold investigation ids, not mints: a comparison compares
    stored reports. A slot is filled explicitly — by the assistant's
    ``compare_tokens`` tool, or by
    :func:`record_completed_investigation` when an investigation
    completes in this chat — never by inference, and never by
    rebinding the primary slot (the D7 invariant).
    """
    if slot not in ("slot_a", "slot_b"):
        raise ValueError(f"unknown comparison slot {slot!r}")
    comparison = session.setdefault(
        "comparison",
        {
            "slot_a": None,
            "slot_b": None,
            "created_at": _now_iso(),
            "basis": COMPARISON_BASIS_STORED_REPORTS,
        },
    )
    comparison[slot] = investigation_id
    return session


def record_completed_investigation(
    session: dict, investigation_id: str
) -> dict:
    """Record a completed investigation in the comparison slots.

    Most-recent-two rule: the just-completed investigation becomes
    ``slot_b``; the previous ``slot_b`` shifts to ``slot_a``. A
    re-investigation of the same token does not shift the slots.
    This is what makes ``/compare`` work after two investigations
    in a chat ("the two most recent ones in this chat") without
    the user naming ids — Telegram has no picker UI like the
    web's ``/compare?a=…&b=…`` route. It is an explicit record of
    the user's own completed investigations in this chat, not an
    inference, and it never touches the primary slot
    (``current_mint`` / ``current_investigation_id``). Failed or
    still-running investigations are never recorded here — the
    caller only passes completed ids.
    """
    comparison = session.setdefault(
        "comparison",
        {
            "slot_a": None,
            "slot_b": None,
            "created_at": _now_iso(),
            "basis": COMPARISON_BASIS_STORED_REPORTS,
        },
    )
    if comparison.get("slot_b") is None:
        comparison["slot_b"] = investigation_id
    elif comparison.get("slot_b") != investigation_id:
        comparison["slot_a"] = comparison.get("slot_b")
        comparison["slot_b"] = investigation_id
    return session
