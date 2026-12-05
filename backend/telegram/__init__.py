"""Telegram worker package (Phase E, P1).

Thin renderer over the shared Tailproof backend: the worker polls
the Telegram Bot API, routes chat messages to the same backend
endpoints the web app calls (``POST /api/investigate``,
``POST /api/assistant``), and formats the replies for Telegram.

No intelligence lives here: no investigation logic, no pool
discovery, no market logic, no evidence logic. If a capability
cannot be reached through an existing backend endpoint, the worker
says it is not available instead of reimplementing it.

Stdlib only (urllib) — no new dependencies, no paid services.
The bot token is a credential: it is passed in, never logged,
never printed, never stored in a file.
"""

from __future__ import annotations

from backend.telegram.bot_api import BotApi, TelegramApiError
from backend.telegram.budget import (
    TELEGRAM_INVESTIGATIONS_PER_HOUR,
    backend_supports_degraded,
    chat_rate_refusal,
    gate_investigation,
    gate_investigation_kind,
)
from backend.telegram.formatter import (
    MAX_TELEGRAM_MESSAGE,
    format_alert,
    format_assistant_reply,
    format_evidence_links,
    format_investigation_summary,
    split_text,
)
from backend.telegram.session import (
    get_or_create_session,
    new_telegram_session,
    set_comparison_slot,
    telegram_session_id,
)

__all__ = [
    "BotApi",
    "TelegramApiError",
    "TELEGRAM_INVESTIGATIONS_PER_HOUR",
    "backend_supports_degraded",
    "chat_rate_refusal",
    "gate_investigation",
    "gate_investigation_kind",
    "MAX_TELEGRAM_MESSAGE",
    "format_alert",
    "format_assistant_reply",
    "format_evidence_links",
    "format_investigation_summary",
    "split_text",
    "get_or_create_session",
    "new_telegram_session",
    "set_comparison_slot",
    "telegram_session_id",
]
