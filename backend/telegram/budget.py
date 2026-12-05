"""CoinGecko budget + per-chat rate-limit adapter for Telegram.

MERGE-TIME SEAM (explicit): the Tier 1 worker implements
``backend/circuit_breaker.py`` on its branch with this exact
contract::

    check_coingecko_budget(config) -> {
        "allowed": bool, "used": int | None,
        "limit": int, "reason": str}
    check_caller_rate(caller_key, limit_per_hour) -> {
        "allowed": bool, "retry_after_s": int}

This module is a thin adapter over those two names. It lazy-imports
``backend.circuit_breaker`` so this package works (and tests run)
on a branch where that module does not exist yet. When it lands,
the merge is a one-import seam: nothing in this module changes
except the fallback paths below stop being taken.

Fallback behaviour while the module is absent:

- Global budget: NO fallback. If the module is absent, or the
  module reports usage as UNKNOWN (``used`` is None — no fresh
  cached CoinGecko total and no live read was performed), the
  worker refuses new investigations with a plain-language
  message instead of burning allowance. There is no safe way to
  guess the monthly usage.

  NOTE — policy, reconciled with the Tier 1 breaker: since
  commit 65330b1 the breaker itself REFUSES on unknown usage
  (founder decision 4 Dec 2026: REFUSE when usage is unknown,
  consistent across adapters and breakers). This adapter's
  refusal is the same policy, kept as defence-in-depth:
  Telegram is a new, unauthenticated surface (chat id is the
  only identity), so an unknown budget must not become an open
  tap. The earlier divergence (breaker allowed, Telegram
  refused) is closed by the founder decision and 65330b1
  (register TEL-2026-12-04-02).

  Production note (BRK-2026-12-04-01): the worker's own
  process never populates the in-process usage cache, so the
  in-process check would refuse EVERY investigation, even when
  usage is known and fine. In production the worker passes its
  BackendClient to ``check_global_budget`` /
  ``gate_investigation``, which read the API's /health
  (cached-only, no live /key call) as the source of truth for
  usage. The in-process path remains for unit tests and the
  no-API case.
- Per-chat rate: an in-memory sliding-window limiter with the
  same contract, so per-chat abuse control works without the
  Tier 1 module. Once ``circuit_breaker`` exists, delegation
  wins and the fallback is never used (it is process-local and
  resets on restart; the delegated limiter is the durable one).

Rate-limit decision (recorded in the decision register):

- ``TELEGRAM_INVESTIGATIONS_PER_HOUR = 3`` per chat.
- One investigation costs ~15 CoinGecko calls, so one chat can
  burn at most 3 x 15 = 45 calls/hour, ~32,400 calls/month if
  sustained 24/7 — ~6.5% of the 500,000/month Analyst allowance.
  The per-chat limit bounds a single abusive chat; the global
  circuit-breaker is the binding guard for the allowance as a
  whole, because even 3/hour across many chats would exceed it.

Channel limits (TEL-2026-12-04-05, channel capability):

- ``TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR = 3`` per channel.
  A channel is a second publish surface, not a second budget:
  every investigation published to a channel goes through the
  same global budget gate first. The per-channel limit bounds
  how many results one channel can receive per hour — a popular
  channel cannot crowd out every other chat, and a compromised
  or spammy discussion group cannot turn its channel into an
  open tap. 3/hour x 15 calls = 45 calls/hour per channel.
- ``TELEGRAM_USER_INVESTIGATIONS_PER_HOUR = 2`` per user within
  a group chat. Groups are public request surfaces: without a
  per-user limit, one member could spend the whole group quota
  (3/hour) and crowd out everyone else. 2/hour per user keeps
  the group quota shareable. DMs need no per-user limit (one
  user is the whole chat, already bounded by the per-chat
  limit); channel posts carry no sender identity, so no
  per-user limit applies there either.
"""

from __future__ import annotations

import threading
import time
from collections import deque

# One investigation ≈ 15 CoinGecko calls (planning §1.5; a deployed
# JOB investigation cost ~15 calls). Monthly Analyst allowance.
COINGECKO_CALLS_PER_INVESTIGATION = 15
COINGECKO_MONTHLY_LIMIT = 500_000

# Per-chat investigation limit: 3/hour. See the module docstring
# for the budget math.
TELEGRAM_INVESTIGATIONS_PER_HOUR = 3

# Per-channel investigation limit: 3/hour per publish-target
# channel (TEL-2026-12-04-05). Bounds one channel's share of
# the allowance independently of the requesting group.
TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR = 3

# Per-user investigation limit inside a group chat: 2/hour per
# user per group (TEL-2026-12-04-05). Keeps a public request
# surface shareable — one member cannot spend the group quota.
TELEGRAM_USER_INVESTIGATIONS_PER_HOUR = 2


def _load_circuit_breaker():
    """Return the ``backend.circuit_breaker`` module, or None.

    Lazy import: the module is implemented by the Tier 1 worker
    on a parallel branch and may not exist on this branch yet.
    ``importlib.import_module`` is used deliberately (not
    ``from backend import circuit_breaker``): the from-import
    falls back to a stale ``backend.circuit_breaker`` attribute
    left on the parent package after a test removes the
    ``sys.modules`` entry, and would silently return a dead
    module instead of None.
    """
    try:
        import importlib

        return importlib.import_module("backend.circuit_breaker")
    except ImportError:
        return None


# -- in-memory per-chat fallback limiter (see module docstring) --------

_fallback_lock = threading.Lock()
_fallback_windows: dict[str, deque] = {}


def _fallback_check_caller_rate(
    caller_key: str, limit_per_hour: int
) -> dict:
    """Sliding-window rate check, same contract as the Tier 1 one."""
    now = time.monotonic()
    window_start = now - 3600.0
    with _fallback_lock:
        window = _fallback_windows.setdefault(caller_key, deque())
        while window and window[0] <= window_start:
            window.popleft()
        if len(window) >= limit_per_hour:
            retry_after = int(window[0] + 3600.0 - now) + 1
            return {"allowed": False, "retry_after_s": max(retry_after, 1)}
        window.append(now)
        return {"allowed": True, "retry_after_s": 0}


def reset_fallback_rate_limits() -> None:
    """Clear the in-memory fallback windows (tests only)."""
    with _fallback_lock:
        _fallback_windows.clear()


# -- adapter ---------------------------------------------------------------

def check_global_budget(config, *, backend=None) -> dict:
    """Global CoinGecko budget check via the Tier 1 contract.

    Returns ``{"allowed", "used", "limit", "reason"}``.

    When a backend client is given (the Telegram worker's
    ``BackendClient``), the API's /health is the source of
    truth for usage: the worker's own process has no live usage
    source — its in-process ``_key_cache`` is never populated,
    so the in-process check would refuse EVERY investigation,
    even when usage is known and fine. /health is cached-only
    (no live /key call by default), so consulting it costs no
    CoinGecko credits. A /health failure refuses (fail closed:
    an unverifiable budget must not become an open tap).

    Without a backend client, falls back to the in-process
    check (unit tests and the no-API path). When the
    circuit-breaker module is absent, or when it reports usage
    as UNKNOWN (``used`` is None), the check refuses
    (``allowed: False``, ``reason: "budget_unavailable"``) — the
    Telegram worker never spends allowance it cannot see. This
    matches the breaker's own refuse-on-unknown policy (see the
    module docstring).
    """
    if backend is not None:
        try:
            payload = backend.health()
        except Exception:  # noqa: BLE001 - fail closed on any health failure
            return {
                "allowed": False,
                "used": None,
                "limit": COINGECKO_MONTHLY_LIMIT,
                "reason": "budget_unavailable",
            }
        coingecko = (payload or {}).get("coingecko") or {}
        used = coingecko.get("used")
        limit = coingecko.get("limit") or COINGECKO_MONTHLY_LIMIT
        if used is None:
            return {
                "allowed": False,
                "used": None,
                "limit": limit,
                "reason": "budget_unavailable",
            }
        module = _load_circuit_breaker()
        fraction = (
            getattr(module, "BUDGET_REFUSE_FRACTION", 0.90)
            if module is not None
            else 0.90
        )
        if used >= fraction * limit:
            return {
                "allowed": False,
                "used": used,
                "limit": limit,
                "reason": (
                    "CoinGecko usage is at or above 90% of the monthly "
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
    module = _load_circuit_breaker()
    if module is None:
        return {
            "allowed": False,
            "used": None,
            "limit": COINGECKO_MONTHLY_LIMIT,
            "reason": "budget_unavailable",
        }
    result = module.check_coingecko_budget(config)
    used = result.get("used")
    if used is None:
        # Usage unknown: refuse rather than spend blind (Telegram
        # policy — see module docstring).
        return {
            "allowed": False,
            "used": None,
            "limit": result.get("limit", COINGECKO_MONTHLY_LIMIT),
            "reason": "budget_unavailable",
        }
    return {
        "allowed": bool(result.get("allowed")),
        "used": used,
        "limit": result.get("limit", COINGECKO_MONTHLY_LIMIT),
        "reason": str(result.get("reason") or ""),
    }


def check_chat_rate(
    chat_id: int, *, limit_per_hour: int = TELEGRAM_INVESTIGATIONS_PER_HOUR
) -> dict:
    """Per-chat investigation rate check.

    Delegates to ``check_caller_rate("telegram:<chat_id>", limit)``
    when the circuit-breaker module exists; otherwise the
    in-memory sliding-window fallback (same contract).
    """
    caller_key = f"telegram:{chat_id}"
    module = _load_circuit_breaker()
    if module is not None:
        result = module.check_caller_rate(caller_key, limit_per_hour)
        return {
            "allowed": bool(result.get("allowed")),
            "retry_after_s": int(result.get("retry_after_s", 0)),
        }
    return _fallback_check_caller_rate(caller_key, limit_per_hour)


def check_user_rate(
    user_id: int,
    chat_id: int,
    *,
    limit_per_hour: int = TELEGRAM_USER_INVESTIGATIONS_PER_HOUR,
) -> dict:
    """Per-user investigation rate check inside a group chat.

    Caller key ``telegram:<chat_id>:user:<user_id>`` — the same
    user has a separate quota in each group. Same delegation /
    fallback contract as :func:`check_chat_rate`.
    """
    caller_key = f"telegram:{chat_id}:user:{user_id}"
    module = _load_circuit_breaker()
    if module is not None:
        result = module.check_caller_rate(caller_key, limit_per_hour)
        return {
            "allowed": bool(result.get("allowed")),
            "retry_after_s": int(result.get("retry_after_s", 0)),
        }
    return _fallback_check_caller_rate(caller_key, limit_per_hour)


def check_channel_rate(
    channel_id: int,
    *,
    limit_per_hour: int = TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR,
) -> dict:
    """Per-channel investigation rate check (publish target).

    Caller key ``telegram:channel:<channel_id>``. This bounds
    results published to one channel, independently of which
    group requested them. Same delegation / fallback contract
    as :func:`check_chat_rate`.
    """
    caller_key = f"telegram:channel:{channel_id}"
    module = _load_circuit_breaker()
    if module is not None:
        result = module.check_caller_rate(caller_key, limit_per_hour)
        return {
            "allowed": bool(result.get("allowed")),
            "retry_after_s": int(result.get("retry_after_s", 0)),
        }
    return _fallback_check_caller_rate(caller_key, limit_per_hour)


def chat_rate_refusal(retry_after_s: int) -> str:
    """Plain-language per-chat rate-limit refusal.

    Shared by :func:`gate_investigation` and the Telegram worker's
    degraded path (WS7 gap 46), where the rate is enforced
    separately because the budget-first gate never reached it.
    """
    minutes = max(1, retry_after_s // 60)
    return (
        "You've reached the investigation limit for this chat "
        f"({TELEGRAM_INVESTIGATIONS_PER_HOUR} per hour) — "
        f"please try again in about {minutes} minute(s)."
    )


def gate_investigation_kind(
    chat_id: int, config, *, backend=None
) -> tuple[bool, str | None, str | None]:
    """Gate one new investigation for a chat, with the refusal cause.

    Same checks and messages as :func:`gate_investigation`; the
    third element names the refusal — ``"budget"`` when the global
    CoinGecko budget refuses the spend (usage unknown or at/above
    90% of the monthly allowance), ``"rate"`` when the per-chat
    rate refuses, ``None`` when allowed. The worker needs the
    cause: a budget refusal can proceed on the degraded path
    (WS7 gap 46 — the spend is refused, not the investigation)
    while a rate refusal cannot.
    """
    budget = check_global_budget(config, backend=backend)
    if not budget["allowed"]:
        if budget["reason"] == "budget_unavailable":
            return False, (
                "I can't start an investigation right now: the "
                "CoinGecko usage budget is unavailable, so I won't "
                "risk spending the monthly allowance blind. "
                "Please try again later."
            ), "budget"
        return False, (
            "I can't start an investigation right now: CoinGecko "
            "usage is close to the monthly allowance. "
            "Please try again later."
        ), "budget"
    rate = check_chat_rate(chat_id)
    if not rate["allowed"]:
        return False, chat_rate_refusal(rate["retry_after_s"]), "rate"
    return True, None, None


def gate_investigation(
    chat_id: int, config, *, backend=None
) -> tuple[bool, str | None]:
    """Gate one new investigation for a chat.

    Returns ``(allowed, refusal_message)``. The global budget is
    checked first, then the per-chat rate. A refusal message is
    plain language for the user, never a bare error code. When a
    backend client is given, the global budget is read from the
    API's /health (see :func:`check_global_budget`); without
    one, the in-process check applies.
    """
    allowed, refusal, _kind = gate_investigation_kind(
        chat_id, config, backend=backend
    )
    return allowed, refusal


def backend_supports_degraded(backend) -> bool:
    """Whether the backend advertises degraded investigations.

    Reads the API's /health ``degraded_investigations`` flag (set
    by ``backend.main.create_app`` when a degraded runner is
    wired; WS7 gap 46). The Telegram worker is a separate process
    that talks to the API over HTTP — it must not assume the API
    build it reaches can degrade. An absent flag (older API
    build), a failed /health read, or a non-dict payload all mean
    "not supported": the worker keeps the legacy budget refusal.
    /health is cached-only, so consulting it costs no CoinGecko
    credits.
    """
    try:
        payload = backend.health()
    except Exception:  # noqa: BLE001 - fail closed on any health failure
        return False
    if not isinstance(payload, dict):
        return False
    return bool(payload.get("degraded_investigations"))
