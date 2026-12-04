"""Prospective WebSocket capture of Solana program logs.

Local, zero-cost engineering exercise (4 Dec 2026): subscribe to the
free public Solana WebSocket endpoint's ``logsSubscribe`` with a
``mentions`` filter for the Tier 1 programs and persist every
notification with enough metadata to detect and report connection
gaps.

Scope limits (founder-approved, governing):

- Public endpoint only (``wss://api.mainnet-beta.solana.com``), no
  paid endpoint, no account, no SLA, no replay. Gaps on this path
  are unrecoverable from the moment they open — there is no replay
  buffer to fall back on (the "≤ ~4 days" figure belongs to
  Yellowstone/Fumarole, a different path). This module records gaps
  durably, reconciles them across restarts, reconstructs them from
  stored event files, and plans bounded public-RPC backfills
  (``tailproof.capture.recovery``); it does not pretend a gap's
  missed events can be recovered when they cannot.
- Prospective only: it accumulates FUTURE creation events. It does
  NOT solve the Feb-Sep 2026 historical population gap.
- Stdlib only, matching the engine convention (``src/tailproof/``
  stays dependency-free). The WebSocket client below is a minimal
  RFC 6455 implementation over :mod:`socket` + :mod:`ssl`.
- No CoinGecko, no LLM, no production dependency, no Scout VPS.
"""

from __future__ import annotations

from .recovery import (
    backfill_gap,
    http_fetch_block,
    plan_backfill,
    reconstruct_gaps_from_events,
)
from .websocket_logs import (
    CREATION_LOG_MARKERS,
    DEFAULT_MAX_SEEN_PER_PROGRAM,
    PUBLIC_HTTP_URL,
    PUBLIC_WS_URL,
    TIER1_PROGRAMS,
    CaptureStats,
    DurableGapStore,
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
    "DEFAULT_MAX_SEEN_PER_PROGRAM",
    "PUBLIC_HTTP_URL",
    "PUBLIC_WS_URL",
    "TIER1_PROGRAMS",
    "CaptureStats",
    "DurableGapStore",
    "EventStore",
    "GapTracker",
    "LogsSubscribeClient",
    "Notification",
    "StdlibWebSocket",
    "backfill_gap",
    "classify_creation",
    "http_fetch_block",
    "parse_logs_notification",
    "plan_backfill",
    "reconstruct_gaps_from_events",
    "run_capture",
]
