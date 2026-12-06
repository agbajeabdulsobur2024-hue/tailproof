"""CoinGecko budget circuit-breaker + per-caller rate limits.

Phase E Tier 1 (roadmap 1.2; design in
``tailproof-four-tracks/phase-e/telegram-api-mcp-planning.md``
§§1.5/2.3). Shared by every outward-facing interface (web,
Telegram, public API, MCP) — build once, inherit everywhere.

Contract (the Telegram worker codes against exactly this):

- ``check_coingecko_budget(config)`` → ``{"allowed": bool,
  "used": int | None, "limit": int, "reason": str}``. Reads
  USABLE cached CoinGecko usage only — a live read within the
  60 s TTL, or a seeded last-known snapshot within its freshness
  window (``backend.engine.get_cached_usage``; founder decision
  2, FD-2026-12-04-05). It NEVER triggers a live ``/key`` call
  and never changes the cache. When no usable cached value
  exists, usage is UNKNOWN and the breaker REFUSES new spend
  (founder decision 4 Dec 2026: refuse when usage is unknown —
  the safer behaviour, consistent across Tier 1 and Telegram;
  the previous allow-on-unknown policy is superseded). When a
  usable value exists and usage is at or above 90% of the
  monthly allowance, the breaker refuses. D-A2: when the
  in-memory cache has no usable value, the check first re-seeds
  from the persisted snapshot (``seed_coingecko_usage_cache``)
  — a disk read only, never a live ``/key`` call — so an
  investigation submitted at an arbitrary time is not refused
  merely because the 60 s live-read TTL expired while a fresh
  snapshot sits on disk. A stale snapshot never seeds, so an
  unknown budget still refuses.
- ``check_caller_rate(caller_key, limit_per_hour)`` → ``{"allowed":
  bool, "retry_after_s": int}``. In-memory per-caller sliding
  window (1 hour). ``retry_after_s`` is 0 when allowed, else the
  seconds until the oldest call in the window expires.

Wiring status (Tier 1 + breaker wiring, 4 Dec 2026; reconciled
BRK-2026-12-04-02; extended WS7 gap 46): the breaker is used to REPORT budget status
in the comparison endpoints' ``meta`` and to ENFORCE it in
``start_investigation`` (``backend/main.py``) — every
investigation start (the ``POST /api/investigate`` endpoint and
the assistant's ``investigate_token`` tool, which share that
starter) passes through :func:`enforce_coingecko_budget`
immediately before the engine is invoked. A refusal raises
:class:`BudgetRefused` before the engine runs and before any
CoinGecko call is made; with a degraded runner configured (the
production wiring) the investigation then proceeds in degraded
mode on Solana evidence and the record carries that report —
the breaker refuses the CoinGecko SPEND, not the investigation
(founder nuance 4 Dec 2026: an unknown budget must not make the
whole product unusable). Without a degraded runner the record
reaches a terminal ``failed`` state carrying the breaker reason.
The refusal is honest (the breaker reason), never an invented
result. The Telegram worker gates first via ``backend/telegram/budget.py``
(which consults the API's /health for the cached usage — the
worker's own process has no live usage source) and the API
enforces again as the backstop.
"""

from __future__ import annotations

import threading
import time
from collections import deque

# Monthly CoinGecko allowance (Analyst plan). Also the default
# ``limit`` reported by /health when no cached value exists.
COINGECKO_MONTHLY_LIMIT = 500_000

# Refuse new spend at or above 90% of the monthly allowance.
# The threshold is a stated policy, not a measured fact: at 90%
# the remaining 10% (~50k calls, ~3,300 investigations at ~15
# calls each) is held back so one caller cannot burn the month.
BUDGET_REFUSE_FRACTION = 0.90

_RATE_WINDOW_S = 3600.0

_rate_lock = threading.Lock()
# caller_key -> deque of monotonic timestamps of allowed calls.
_rate_calls: dict[str, deque] = {}


class BudgetRefused(RuntimeError):
    """Raised when the CoinGecko budget breaker refuses new spend.

    Carries the breaker's plain-language reason (unknown usage,
    or usage at/above 90% of the monthly allowance). Raised
    BEFORE any investigation record is created and before any
    CoinGecko call is made, so a refusal never spends and never
    leaves an orphaned record. Callers surface the reason
    honestly; they never invent a result in its place.
    """


def check_coingecko_budget(config) -> dict:
    """Cached-only CoinGecko budget check.

    ``config`` is a :class:`backend.config.BackendConfig` (only its
    existence is needed today — the limit comes from the cached
    usage value when present, else ``COINGECKO_MONTHLY_LIMIT``).
    Never a live ``/key`` call: the no-live-cost rule (E2) holds.
    Unknown usage REFUSES new spend (founder decision 4 Dec 2026):
    an unknown budget must not become an open tap. A seeded
    last-known snapshot within its freshness window counts as
    known usage (founder decision 2, FD-2026-12-04-05); a stale
    snapshot never authorises spend.

    D-A2: when the in-memory cache has no usable value, the
    check re-seeds from the persisted snapshot before refusing.
    The cache is seeded only at startup, so after a fresh
    deploy a live read can write a snapshot that the running
    process never sees — and once the 60 s live-read TTL
    expires the breaker refuses every investigation even
    though a fresh snapshot sits on disk. Re-seeding reads the
    snapshot file only (never a live ``/key`` call) and seeds
    only within the freshness window, so the refusal policy is
    unchanged: unknown or stale usage still refuses, and spend
    is allowed only on known usage below 90% of the allowance.
    """
    from backend.engine import get_cached_usage, seed_coingecko_usage_cache

    usage = get_cached_usage()
    if usage is None:
        # D-A2: re-seed from the persisted snapshot (disk read
        # only — seed_coingecko_usage_cache never performs a live
        # /key call and never seeds a stale snapshot).
        seed_coingecko_usage_cache(config)
        usage = get_cached_usage()
    if usage is None:
        return {
            "allowed": False,
            "used": None,
            "limit": COINGECKO_MONTHLY_LIMIT,
            "reason": (
                "CoinGecko usage unknown: no fresh cached value "
                "exists and no live read was performed. New spend "
                "is refused until usage is known."
            ),
        }
    used = usage.get("used")
    limit = usage.get("limit") or COINGECKO_MONTHLY_LIMIT
    if used is None:
        return {
            "allowed": False,
            "used": None,
            "limit": limit,
            "reason": (
                "CoinGecko usage unknown: the cached value carries "
                "no usable total and no live read was performed. "
                "New spend is refused until usage is known."
            ),
        }
    if used >= BUDGET_REFUSE_FRACTION * limit:
        return {
            "allowed": False,
            "used": used,
            "limit": limit,
            "reason": (
                f"CoinGecko usage is at or above 90% of the monthly "
                f"allowance ({used}/{limit}); new spend is refused."
            ),
        }
    return {
        "allowed": True,
        "used": used,
        "limit": limit,
        "reason": (
            f"CoinGecko usage {used}/{limit} is below 90% of the "
            "monthly allowance."
        ),
    }


def enforce_coingecko_budget(config) -> dict:
    """Enforce the budget gate, or raise :class:`BudgetRefused`.

    Returns the allowed check result (``{"allowed": True, ...}``)
    when usage is known and below 90% of the monthly allowance.
    Otherwise raises :class:`BudgetRefused` with the breaker's
    plain-language reason — before any spend. This is the
    enforcement entry point for investigation starts: every
    caller that can spend CoinGecko calls goes through it, so
    no entry point can bypass the breaker by calling the engine
    starter directly. Callers that start investigations record
    the refusal as the run's terminal state (see
    ``backend/main.py``); the spend stays refused.
    """
    result = check_coingecko_budget(config)
    if not result["allowed"]:
        raise BudgetRefused(result["reason"])
    return result


def check_caller_rate(caller_key: str, limit_per_hour: int) -> dict:
    """In-memory per-caller rate limit (sliding 1-hour window).

    Returns ``{"allowed": bool, "retry_after_s": int}``. An allowed
    call is recorded; a refused call is not. ``limit_per_hour``
    must be positive; a non-positive limit refuses everything.
    """
    if limit_per_hour <= 0:
        return {"allowed": False, "retry_after_s": 0}
    now = time.monotonic()
    with _rate_lock:
        calls = _rate_calls.setdefault(caller_key, deque())
        while calls and now - calls[0] >= _RATE_WINDOW_S:
            calls.popleft()
        if len(calls) >= limit_per_hour:
            retry_after = int(_RATE_WINDOW_S - (now - calls[0])) + 1
            return {"allowed": False, "retry_after_s": max(retry_after, 1)}
        calls.append(now)
        return {"allowed": True, "retry_after_s": 0}


def reset_rate_limits() -> None:
    """Clear all recorded per-caller calls. Tests only."""
    with _rate_lock:
        _rate_calls.clear()
