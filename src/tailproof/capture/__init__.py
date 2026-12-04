"""Prospective WebSocket capture of Solana program logs.

Local, zero-cost engineering exercise (4 Dec 2026): subscribe to the
free public Solana WebSocket endpoint's ``logsSubscribe`` with a
``mentions`` filter for the Tier 1 programs and persist every
notification with enough metadata to detect and report connection
gaps.

Scope limits (founder-approved, governing):

- Public endpoint only (``wss://api.mainnet-beta.solana.com``), no
  paid endpoint, no account, no SLA, no replay. Gaps older than the
  endpoint's replay buffer are unrecoverable; this module records
  gaps, it does not fill them.
- Prospective only: it accumulates FUTURE creation events. It does
  NOT solve the Feb-Sep 2026 historical population gap.
- Stdlib only, matching the engine convention (``src/tailproof/``
  stays dependency-free). The WebSocket client below is a minimal
  RFC 6455 implementation over :mod:`socket` + :mod:`ssl`.
- No CoinGecko, no LLM, no production dependency, no Scout VPS.
"""

from __future__ import annotations

from .websocket_logs import (
    CREATION_LOG_MARKERS,
    PUBLIC_WS_URL,
    TIER1_PROGRAMS,
    CaptureStats,
    EventStore,
    GapTracker,
    LogsSubscribeClient,
    Notification,
    StdlibWebSocket,
    classify_creation,
    parse_logs_notification,
    run_capture,
)

__all__ = [
    "CREATION_LOG_MARKERS",
    "PUBLIC_WS_URL",
    "TIER1_PROGRAMS",
    "CaptureStats",
    "EventStore",
    "GapTracker",
    "LogsSubscribeClient",
    "Notification",
    "StdlibWebSocket",
    "classify_creation",
    "parse_logs_notification",
    "run_capture",
]
