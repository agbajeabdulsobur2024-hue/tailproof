"""Telegram worker: polling loop + command handlers.

The worker is a thin renderer over the shared backend. It polls
``getUpdates`` (long polling), routes each update to the same
backend endpoints the web app calls — ``POST /api/investigate``,
``POST /api/assistant`` — and formats the replies for Telegram
(:mod:`backend.telegram.formatter`). It contains no investigation
logic of its own.

Sessions: one per Telegram chat id, via
:mod:`backend.telegram.session` (deterministic ``"tg-<chat_id>"``
ids; the chat id IS the session key — a session id is never
accepted from a user).

Rate limits: every new investigation passes through
:func:`backend.telegram.budget.gate_investigation` (global
CoinGecko budget + per-chat hourly limit). If the budget is
unknown, the worker refuses instead of burning allowance.

Channels (TEL-2026-12-04-05): a channel owner adds the bot as a
channel admin with permission to post, and links the channel's
discussion group. Members request investigations in the group
(``/investigate``); the worker publishes the completed result
to the channel and confirms in the group. Admins may also post
``/investigate`` directly in the channel. Requests are never
restricted to the owner or admins — but every request is
attributed, and the per-user (in groups), per-group, and
per-channel hourly limits apply on top of the global budget
gate, so one channel cannot exhaust the shared allowance.
Only completed results are published to a channel; failures,
timeouts, and refusals go to the requesting chat, never to
the channel. Follow-up questions stay in the requesting chat.

Capabilities that do not exist yet (comparison, monitoring,
historical comparison, risk findings) answer "not available",
never improvise.

Run: ``python -m backend.telegram.worker``. Requires
``TELEGRAM_BOT_TOKEN`` in the environment — the worker fails
loudly at startup when it is absent instead of silently running
without it. The token value is never logged or printed.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import signal
import threading
import time
import urllib.error
import urllib.request

from backend.config import load_backend_config
from backend.store import create_store
from backend.telegram.bot_api import BotApi, TelegramApiError
from backend.telegram.budget import (
    TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR,
    TELEGRAM_USER_INVESTIGATIONS_PER_HOUR,
    backend_supports_degraded,
    chat_rate_refusal,
    check_channel_rate,
    check_chat_rate,
    check_user_rate,
    gate_investigation_kind,
)
from backend.monitoring import describe_event
from backend.telegram.formatter import (
    describe_condition,
    format_alert,
    format_assistant_reply,
    format_channel_publication,
    format_evidence_links,
    format_group_publish_notice,
    format_investigation_summary,
    request_attribution,
    split_text,
    web_report_url,
)
from backend.telegram.session import (
    GROUP_CHAT_TYPES,
    get_or_create_session,
    record_completed_investigation,
)
from tailproof.service import validate_mint_address

logger = logging.getLogger("tailproof.telegram")

HELP_TEXT = (
    "Tailproof — evidence-led Solana token investigation. "
    "Powered by CoinGecko; Solana checks the evidence on-chain.\n\n"
    "Watching: plain-words watch rules are created on the web for "
    "now — write the rule, confirm the strict preview, and alerts "
    "arrive in the app and here on Telegram if your account is "
    "linked. Pause, resume or cancel any time. It alerts you; it "
    "never trades for you and never gives a safety score.\n\n"
    "Commands:\n"
    "/investigate <mint> — investigate a token\n"
    "/evidence — evidence links for the current investigation\n"
    "/compare — compare two investigated tokens\n"
    "/monitor <mint> <metric> <pct> — watch a token for change\n"
    "    (metric: price, liquidity, volume, trades; or new_pool)\n"
    "/watch — list your watches\n"
    "/alerts — recent detected changes\n"
    "/mode beginner|professional — plain words first, or full detail first (this chat only; Telegram cannot read your web choice)\n"
    "/link <code> — link this chat to your Tailproof account\n"
    "/unlink — remove the account link\n"
    "/help — this message\n\n"
    "Or just ask a question about the token in this chat, "
    "for example \"What's happening with its liquidity?\" — "
    "follow-ups use the current investigation, no need to "
    "repeat the mint.\n\n"
    "Channel owners: add me to your channel as an admin and link "
    "its discussion group — investigations requested in the "
    "group are published to the channel for everyone.\n\n"
    "Comparison and monitoring are not available yet."
)

START_TEXT = (
    "Hello — I'm Tailproof, evidence-led Solana token "
    "investigation.\n\n"
    "Send /investigate <mint> to investigate a token, then ask "
    "follow-up questions in this chat.\n\n"
    "I report what the evidence supports — including when the "
    "evidence is insufficient — and I never give a safety score."
    "\n\n" + HELP_TEXT
)

COMPARE_UNAVAILABLE_TEXT = (
    "Comparison is not available yet — the comparison capability "
    "hasn't been built. I can't improvise a comparison from two "
    "reports. I'll say so here when it lands; until then, "
    "investigate each token with /investigate <mint> and read the "
    "full reports on the web."
)

MONITORING_UNAVAILABLE_TEXT = (
    "Monitoring is not available yet — there is no watchlist and "
    "no alert detection built. I can't watch a token for you "
    "until that exists."
)

NOT_AVAILABLE_TEXT = (
    "That isn't available — the capability hasn't been built, "
    "and I won't improvise an answer for it."
)

INVESTIGATION_WAIT_TIMEOUT_S = 660
INVESTIGATION_POLL_S = 5


# -- backend client ---------------------------------------------------------

class BackendError(RuntimeError):
    """A call to the Tailproof backend failed."""


class BudgetRefusedError(BackendError):
    """The backend refused an investigation on CoinGecko budget.

    Raised when ``POST /api/investigate`` answers 503 with a
    CoinGecko budget reason (unknown usage, or usage at/above
    90% of the monthly allowance). Distinct from a generic
    backend failure so the worker can send the honest refusal
    instead of "the backend didn't respond".
    """


class BackendClient:
    """HTTP client for the Tailproof backend (stdlib urllib).

    ``request_fn`` is an injectable transport
    ``(method, path, payload) -> (status_code, parsed_json)`` for
    tests; the default transport talks to the real backend.
    """

    def __init__(self, base_url: str, *, request_fn=None) -> None:
        # Railway's private domain is often supplied bare
        # (``tailproof.railway.internal``); urllib rejects a URL with
        # no scheme, so default to http:// and leave an explicit
        # scheme (https://) untouched.
        base_url = base_url.strip().rstrip("/")
        if "://" not in base_url:
            base_url = "http://" + base_url
        self._base_url = base_url
        self._request = request_fn or self._default_request

    def _default_request(self, method: str, path: str, payload: dict | None):
        url = f"{self._base_url}{path}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(
                    response.read().decode("utf-8")
                )
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8"))
            except Exception:  # noqa: BLE001 - best-effort detail
                detail = {}
            return exc.code, detail
        except urllib.error.URLError as exc:
            raise BackendError(
                f"backend unreachable on {method} {path}: "
                f"{exc.__class__.__name__}"
            ) from exc
        except (
            TimeoutError,
            OSError,
            http.client.HTTPException,
            json.JSONDecodeError,
            UnicodeDecodeError,
        ) as exc:
            # A read timeout surfaces as a bare TimeoutError, not
            # URLError (11 Dec 2026: the monitor worker died on
            # exactly this, uncaught, every ~35 s). A truncated
            # body raises http.client.IncompleteRead, and a 200
            # with a non-JSON (e.g. HTML proxy) or non-UTF-8 body
            # raises JSONDecodeError/UnicodeDecodeError — none of
            # them OSError subclasses, so they escaped too. Every
            # backend transport/decode failure is a BackendError —
            # callers must never need to know urllib's exception
            # taxonomy. KeyboardInterrupt/SystemExit are
            # BaseExceptions and still propagate.
            raise BackendError(
                f"backend unreachable on {method} {path}: "
                f"{exc.__class__.__name__}"
            ) from exc

    def health(self) -> dict:
        status, payload = self._request("GET", "/health", None)
        if status != 200:
            raise BackendError(f"backend /health returned {status}")
        return payload

    def investigate(self, mint: str) -> str:
        status, payload = self._request(
            "POST", "/api/investigate", {"mint": mint}
        )
        if status == 422:
            raise BackendError(
                "invalid mint: "
                + str(payload.get("detail", "not a valid mint address"))
            )
        if status == 503:
            # A budget refusal carries the breaker's
            # plain-language reason in `detail` (it always starts
            # with "CoinGecko usage"). Surface it distinctly so
            # the caller can answer honestly instead of reporting
            # a generic backend failure. Any other 503 is a store
            # or service failure.
            detail = payload.get("detail")
            if isinstance(detail, str) and detail.startswith(
                "CoinGecko usage"
            ):
                raise BudgetRefusedError(detail)
            raise BackendError(f"/api/investigate returned {status}")
        if status != 202:
            raise BackendError(f"/api/investigate returned {status}")
        return str(payload["investigation_id"])

    def get_investigation(self, investigation_id: str) -> dict | None:
        status, payload = self._request(
            "GET", f"/api/investigations/{investigation_id}", None
        )
        if status == 404:
            return None
        if status != 200:
            raise BackendError(
                f"/api/investigations/{investigation_id} returned {status}"
            )
        return payload

    def assistant(
        self,
        session_id: str,
        message: str,
        *,
        mint: str | None = None,
        investigation_id: str | None = None,
        audience_mode: str = "beginner",
    ) -> dict:
        payload: dict = {
            "session_id": session_id, "message": message,
            "audience_mode": audience_mode,
        }
        if mint is not None:
            payload["mint"] = mint
        if investigation_id is not None:
            payload["investigation_id"] = investigation_id
        status, result = self._request("POST", "/api/assistant", payload)
        if status != 200:
            raise BackendError(f"/api/assistant returned {status}")
        return result

    def wait_for_investigation(
        self,
        investigation_id: str,
        *,
        timeout_s: float = INVESTIGATION_WAIT_TIMEOUT_S,
        poll_s: float = INVESTIGATION_POLL_S,
    ) -> dict | None:
        """Poll until the investigation reaches a terminal state.

        Returns the record, or None on timeout (the record stays
        retrievable later; the caller says so honestly).
        """
        deadline = time.monotonic() + timeout_s
        while True:
            record = self.get_investigation(investigation_id)
            if record is not None and record.get("status") in (
                "completed",
                "failed",
            ):
                return record
            if time.monotonic() >= deadline:
                return None
            time.sleep(poll_s)

    def compare_supported(self) -> bool:
        """True only when the backend exposes the comparisons API.

        Probe: ``GET /api/comparisons`` — 200 means the Tier 1
        /compare work has landed; anything else means comparison
        is not available yet. No comparison is ever improvised.
        """
        try:
            status, _ = self._request("GET", "/api/comparisons", None)
        except BackendError:
            return False
        return status == 200

    def create_comparison(
        self, investigation_a_id: str, investigation_b_id: str
    ) -> dict:
        """Create a comparison from two stored investigations.

        The Tier 1 contract is ``POST /api/comparisons`` → **201**
        with an enveloped body ``{"data": <record>, "meta": ...}``
        (response contract, ``backend/response_contract.py``).
        The record is returned unwrapped; the caller renders
        ``difference_summary`` plus the comparability warnings.
        """
        status, payload = self._request(
            "POST",
            "/api/comparisons",
            {
                "investigation_a_id": investigation_a_id,
                "investigation_b_id": investigation_b_id,
            },
        )
        if status != 201:
            raise BackendError(f"/api/comparisons returned {status}")
        if isinstance(payload, dict) and isinstance(
            payload.get("data"), dict
        ):
            return payload["data"]
        return payload


def wait_for_backend(
    backend,
    *,
    sleep_fn=None,
    initial_delay_s: float = 2.0,
    max_delay_s: float = 60.0,
    max_attempts: int | None = None,
) -> bool:
    """Wait until ``backend.health()`` answers; True when it does.

    Worker startup survival (11 Dec 2026): both workers used to
    exit when the startup health check failed, so an API outage
    (the key-absent /health block) put the monitor worker into a
    platform restart loop that never recovered — monitoring
    stayed halted after the API returned. A worker must instead
    stay alive and keep probing with capped exponential backoff
    (``initial_delay_s`` doubling to ``max_delay_s``), then start
    ticking as soon as the API answers. ``max_attempts=None``
    (production) retries indefinitely — the backoff is bounded,
    the wait is not; a finite bound exists for tests, returning
    False when exhausted. Health failures of every transport
    kind (BackendError, TimeoutError, OSError, truncated reads,
    non-JSON/non-UTF-8 bodies) are retried, never fatal.
    KeyboardInterrupt/SystemExit still propagate.
    """
    sleep = sleep_fn or time.sleep
    delay = initial_delay_s
    attempt = 0
    while max_attempts is None or attempt < max_attempts:
        attempt += 1
        try:
            backend.health()
            if attempt > 1:
                logger.info(json.dumps({
                    "event": "backend_reachable",
                    "attempts": attempt,
                }))
            return True
        except (
            BackendError,
            TimeoutError,
            OSError,
            http.client.HTTPException,
            json.JSONDecodeError,
            UnicodeDecodeError,
        ) as exc:
            logger.warning(json.dumps({
                "event": "backend_health_wait",
                "attempt": attempt,
                "retry_in_s": delay,
                "error": str(exc) or exc.__class__.__name__,
            }))
            if max_attempts is not None and attempt >= max_attempts:
                return False
            sleep(delay)
            delay = min(delay * 2, max_delay_s)
    return False


# -- alert delivery seam ----------------------------------------------------

def send_alert(
    bot_api: BotApi,
    chat_id: int,
    alert_record: dict,
    frontend_origin: str,
) -> None:
    """Deliver one deterministic alert to a Telegram chat.

    DELIVERY SEAM for the future monitoring worker: detection
    lives elsewhere; this function only renders
    (:func:`backend.telegram.formatter.format_alert`) and sends.
    Alerts fire on deterministic conditions only; the AI explains,
    never triggers. M4 (Signal A) is forbidden — the formatter
    raises ``ValueError`` for it and nothing is sent.
    """
    text = format_alert(alert_record, frontend_origin)
    bot_api.send_message(chat_id, text)


# -- worker -----------------------------------------------------------------

class TelegramWorker:
    """Routes Telegram updates to the backend and back."""

    def __init__(
        self,
        bot_api: BotApi,
        backend: BackendClient,
        store,
        *,
        frontend_origin: str,
        config=None,
        compare_available: bool = False,
        bot_username: str | None = None,
        bot_id: int | None = None,
        monitor_service=None,
    ) -> None:
        """``monitor_service`` is the WS5 MonitorService (or None
        when monitoring is not wired: /watch, /monitor and /alerts
        then answer that monitoring is not available yet — the
        pre-WS6 behaviour, preserved). When wired, the service's
        collector establishes baselines through the backend; the
        owner is the Telegram chat (``telegram:<chat_id>``), so
        one chat's watches are never another chat's. The service
        is CRUD-only and has no runtime attached (G55-A): the
        single shared monitoring worker
        (``backend/monitor_worker.py``) owns the observation
        schedule and executes event follow-ups, including ones
        this service leaves ``awaiting_investigation``. Creating
        a subscription and reading its events work here; the
        observation schedule itself does not run from this
        process.
        """
        self._bot = bot_api
        self._backend = backend
        self._store = store
        self._frontend_origin = frontend_origin
        self._config = config
        self._compare_available = compare_available
        self._bot_username = bot_username
        self._bot_id = bot_id
        self._monitor = monitor_service
        # Graceful shutdown (master closure D1/D2): Railway stops
        # a service with SIGTERM. The flag is set by the signal
        # handler; run_forever() exits between polls/updates
        # instead of dying mid-reply.
        self._stop_requested = threading.Event()

    def _request_stop(self, signum, frame) -> None:
        self._stop_requested.set()
        logger.info(json.dumps({
            "event": "telegram_worker_stop_requested",
            "signal": signum,
        }))

    def _install_stop_handlers(self) -> None:
        """Install SIGTERM/SIGINT handlers (main thread only).

        Raises ValueError outside the main thread (tests) — the
        worker then simply has no signal handlers, which is the
        correct behaviour there.
        """
        try:
            signal.signal(signal.SIGTERM, self._request_stop)
            signal.signal(signal.SIGINT, self._request_stop)
        except ValueError:
            pass

    # -- sending ------------------------------------------------------------

    def _availability_sentence(self) -> str:
        """Trailing help sentence, from what is actually wired."""
        compare = (
            "Comparison is available: investigate two tokens, "
            "then /compare."
            if self._compare_available else
            "Comparison is not available yet."
        )
        monitor = (
            "Manual Telegram watches are available: /monitor <mint> "
            "<metric> <pct>, /watch to list them, /alerts for recent "
            "changes. Pause, resume or cancel web rules in the app."
            if self._monitor is not None else
            "Monitoring is not available yet."
        )
        return f"{compare} {monitor}"

    def _help_text(self) -> str:
        """Help text reflecting what this deployment can actually do."""
        return HELP_TEXT.replace(
            "Comparison and monitoring are not available yet.",
            self._availability_sentence(),
        )

    def _start_text(self) -> str:
        return START_TEXT.replace(
            "Comparison and monitoring are not available yet.",
            self._availability_sentence(),
        )

    def _send(self, chat_id: int, text: str, *, reply_markup=None) -> None:
        try:
            self._bot.send_message(chat_id, text, reply_markup=reply_markup)
        except TelegramApiError as exc:
            logger.warning(json.dumps({
                "event": "telegram_send_failed",
                "chat_id": chat_id,
                "error": str(exc),
            }))

    def _send_many(self, chat_id: int, texts: list[str]) -> None:
        for text in texts:
            self._send(chat_id, text)

    def send_alert(self, chat_id: int, alert_record: dict) -> None:
        """Worker-bound alert delivery (see module :func:`send_alert`)."""
        send_alert(self._bot, chat_id, alert_record, self._frontend_origin)

    # -- update routing ------------------------------------------------------

    def handle_update(self, update: dict) -> None:
        """Route one ``getUpdates`` update. Never raises: a bad
        update is logged and skipped so the poll loop continues.

        NOTE: duplicate delivery is guarded in run_forever()
        (the poll loop), not here. Telegram update ids are
        unique per delivery, but the existing handler tests
        (and the E2E harness) drive handle_update() directly
        with reused synthetic ids — claiming here would drop
        those legitimate direct calls. The poll loop is the
        only production entry point, and it claims each update
        before routing (see _claim_update).
        """
        try:
            if "message" in update:
                self._handle_message(update["message"])
            elif "channel_post" in update:
                self._handle_channel_post(update["channel_post"])
            elif "callback_query" in update:
                self._handle_callback(update["callback_query"])
        except Exception as exc:  # noqa: BLE001 - loop must survive
            logger.warning(json.dumps({
                "event": "telegram_update_failed",
                "update_id": update.get("update_id"),
                "error": exc.__class__.__name__,
            }))

    def _claim_update(self, update_id) -> bool:
        """Claim one polled update id in the shared store.

        True means process it; False means it was already
        claimed — a re-delivery after a restart, or a second
        concurrent poller — and the caller must skip it.
        Updates with no integer id are always processed.
        A claim failure (store unavailable) logs and processes
        the update anyway: dedup must never drop a live
        update. Stores without the seam (old test doubles)
        process as before.
        """
        if not isinstance(update_id, int):
            return True
        claim = getattr(self._store, "claim_telegram_update", None)
        if claim is None:
            return True
        try:
            if not claim(update_id):
                logger.info(json.dumps({
                    "event": "telegram_duplicate_update_skipped",
                    "update_id": update_id,
                }))
                return False
        except Exception as exc:  # noqa: BLE001 - fail open
            logger.warning(json.dumps({
                "event": "telegram_update_claim_failed",
                "update_id": update_id,
                "error": exc.__class__.__name__,
            }))
        return True

    def _handle_callback(self, callback: dict) -> None:
        query_id = callback.get("id", "")
        data = callback.get("data", "")
        message = callback.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            return
        try:
            self._bot.answer_callback_query(query_id)
        except TelegramApiError:
            pass
        if data == "evidence":
            self._handle_evidence(chat_id, chat.get("type", "private"))
        elif data == "compare":
            self._handle_compare(chat_id, chat.get("type", "private"))
        elif data == "help":
            self._send(chat_id, self._help_text())
        else:
            self._send(chat_id, self._help_text())

    def _handle_message(self, message: dict) -> None:
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        chat_type = chat.get("type", "private")
        text = (message.get("text") or "").strip()
        if chat_id is None or not text:
            return
        # Groups: read-only by default — answer only explicit
        # commands or messages mentioning the bot, never volunteer
        # anything (planning §1.3).
        if chat_type in GROUP_CHAT_TYPES and not self._addressed_to_bot(text):
            return
        # Strip a "@BotUsername" mention so "/investigate@Bot ..." parses.
        if self._bot_username:
            text = text.replace(f"@{self._bot_username}", "").strip()
        sender = message.get("from") or {}
        if text.startswith("/"):
            self._handle_command(
                chat_id,
                chat_type,
                text,
                sender=sender,
                source_label=chat.get("title"),
            )
            return
        self._handle_followup(chat_id, chat_type, text)

    def _handle_channel_post(self, post: dict) -> None:
        """Route one ``channel_post`` update (a post in a channel
        where the bot is an admin).

        A broadcast channel is not a conversation: ordinary
        subscribers cannot post, so only admins' posts arrive
        here, and only commands act. Anything else — the bot's
        own published results, plain posts, photos — is ignored
        silently, so the bot can never reply to itself or spam a
        channel. ``/investigate`` and ``/compare`` run through
        the same handlers as everywhere else, with the channel
        itself as both requesting chat and publish target.
        """
        chat = post.get("chat") or {}
        channel_id = chat.get("id")
        text = (post.get("text") or "").strip()
        if channel_id is None or not text or not text.startswith("/"):
            return
        # Own-post guard: never act on a post the bot itself made
        # (defence-in-depth — Telegram does not deliver a bot its
        # own channel posts, but a spoofed or relayed update must
        # not start an investigation loop either).
        sender = post.get("from") or {}
        if self._bot_id is not None and sender.get("id") == self._bot_id:
            return
        if self._bot_username:
            text = text.replace(f"@{self._bot_username}", "").strip()
        channel_title = chat.get("title") or "this channel"
        self._handle_command(
            channel_id,
            "channel",
            text,
            sender=sender,
            source_label=channel_title,
        )

    def _addressed_to_bot(self, text: str) -> bool:
        if text.startswith("/"):
            return True
        if self._bot_username and f"@{self._bot_username}" in text:
            return True
        return False

    # -- commands ------------------------------------------------------------

    def _handle_command(
        self,
        chat_id: int,
        chat_type: str,
        text: str,
        *,
        sender: dict | None = None,
        source_label: str | None = None,
    ) -> None:
        parts = text.split(None, 1)
        command = parts[0].lstrip("/").split("@")[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        if chat_type == "channel":
            # A channel is an audience, not a conversation: only
            # result-producing commands act here. Greetings, help,
            # and "not available" notices would publish noise to
            # every subscriber, so they are ignored silently.
            if command == "investigate":
                self._handle_investigate(
                    chat_id,
                    chat_type,
                    arg,
                    sender=sender or {},
                    source_label=source_label,
                )
            elif command == "compare":
                self._handle_compare(
                    chat_id,
                    chat_type,
                    sender=sender or {},
                    source_label=source_label,
                )
            elif command == "evidence":
                self._handle_evidence(chat_id, chat_type)
            return
        if command == "start":
            self._send(chat_id, self._start_text())
        elif command == "help":
            self._send(chat_id, self._help_text())
        elif command == "investigate":
            self._handle_investigate(
                chat_id,
                chat_type,
                arg,
                sender=sender or {},
                source_label=source_label,
            )
        elif command == "compare":
            self._handle_compare(
                chat_id, chat_type, sender=sender or {},
                source_label=source_label,
            )
        elif command == "evidence":
            self._handle_evidence(chat_id, chat_type)
        elif command == "watch":
            self._handle_watch(chat_id)
        elif command == "monitor":
            self._handle_monitor(chat_id, arg)
        elif command == "alerts":
            self._handle_alerts(chat_id)
        elif command == "link":
            self._handle_link(chat_id, chat_type, arg)
        elif command == "mode":
            self._handle_mode(chat_id, chat_type, arg)
        elif command == "unlink":
            self._handle_unlink(chat_id, chat_type)
        else:
            self._send(
                chat_id,
                "I don't know that command.\n\n" + self._help_text(),
            )

    # -- identity linking (G55-B) -------------------------------------------
    # /link <code> binds this private chat to the tenant that
    # issued the code (an authenticated API call:
    # POST /api/identity/telegram-link). /unlink removes the
    # binding. A linked chat's subscriptions and assistant
    # follow-ups are owned by the tenant — the same ownership
    # model as web/API/MCP for that user. Groups and channels
    # can never link: many members must never act as one tenant.
    # The code is HMAC-signed and expires after 10 minutes
    # (backend/identity.py); without TAILPROOF_LINK_SECRET
    # configured, linking is disabled (deny by default). The
    # tenant id is never sent back to the chat. Codes are
    # single-use: the first successful /link records the code's
    # fingerprint as used in the shared store, and a second
    # /link with the same code fails with the same generic
    # message as an invalid code.

    def _link_secret(self) -> str:
        config = self._config
        if config is not None and getattr(
            config, "telegram_link_secret", ""
        ):
            return str(config.telegram_link_secret)
        return os.environ.get("TAILPROOF_LINK_SECRET", "")

    def _sync_session_tenant(
        self, chat_id: int, chat_type: str,
    ) -> dict:
        """Bind a chat's session to its linked tenant, if any.

        The identity link is the durable binding; the session's
        ``tenant_id`` is the same binding cached where the
        assistant route reads it, so follow-up tasks are
        tenant-owned. A save happens only when the binding
        changed.
        """
        from backend.identity import resolve_telegram_owner

        session = get_or_create_session(
            self._store, chat_id, chat_type=chat_type,
        )
        owner = resolve_telegram_owner(chat_id, self._store)
        if owner.startswith("telegram:"):
            return session
        if session.get("tenant_id") != owner:
            session["tenant_id"] = owner
            self._store.save_session(session)
        return session

    def _handle_link(
        self, chat_id: int, chat_type: str, arg: str,
    ) -> None:
        from backend.identity import (
            link_code_fingerprint,
            new_identity_link,
            new_used_link_code,
            verify_telegram_link_code,
        )

        if chat_type != "private":
            self._send(
                chat_id,
                "Linking works in a private chat with me — a group "
                "has many members, so it can't act as one account.",
            )
            return
        secret = self._link_secret()
        if not secret:
            self._send(
                chat_id,
                "Account linking isn't set up on this deployment yet.",
            )
            return
        code = arg.split()[0] if arg.split() else ""
        if not code:
            self._send(
                chat_id,
                "Usage: /link <code>\n\nGet a link code from your "
                "Tailproof account, then send it here. Codes expire "
                "after 10 minutes.",
            )
            return
        tenant_id = verify_telegram_link_code(code, secret)
        if tenant_id is None:
            self._send(
                chat_id,
                "That code didn't work — it may have expired, or "
                "it isn't a link code. Get a fresh code and try again.",
            )
            return
        # Single-use (founder decision, 6 Dec 2026): consume
        # the code BEFORE the link is written, so a second
        # /link with the same code fails. The claim is atomic
        # in the shared store, so two concurrent attempts
        # cannot both win. A failed attempt never claims:
        # verification above returns None before any claim.
        # A reused code gets EXACTLY the invalid-code message
        # below — it must not leak whether the code was valid.
        # A store without the claim seam fails closed: the
        # link is refused rather than made without a record.
        fingerprint = link_code_fingerprint(code)
        claim = getattr(self._store, "claim_used_link_code", None)
        claimed = (
            claim(
                fingerprint,
                new_used_link_code(fingerprint, tenant_id, chat_id),
            )
            if claim is not None else False
        )
        if not claimed:
            self._send(
                chat_id,
                "That code didn't work — it may have expired, or "
                "it isn't a link code. Get a fresh code and try again.",
            )
            return
        try:
            self._store.save_identity_link(
                new_identity_link(chat_id, tenant_id)
            )
        except Exception:  # noqa: BLE001 - bot error: release
            # The link did not persist, so the code must stay
            # usable: release the claim and ask for a retry
            # with the same code, not a fresh one.
            release = getattr(
                self._store, "release_used_link_code", None,
            )
            if release is not None:
                try:
                    release(fingerprint)
                except Exception:  # noqa: BLE001 - best-effort
                    logger.warning(json.dumps({
                        "event": "telegram_link_claim_release_failed",
                        "chat_id": chat_id,
                    }))
            self._send(
                chat_id,
                "Something went wrong linking your account — "
                "please try sending the same code again.",
            )
            return
        self._sync_session_tenant(chat_id, chat_type)
        self._send(
            chat_id,
            "This chat is now linked to your Tailproof account. "
            "Watches and follow-ups from here use your account, "
            "and you can see them on the web too. Send /unlink to "
            "remove the link.",
        )

    def _handle_unlink(self, chat_id: int, chat_type: str) -> None:
        if chat_type != "private":
            self._send(
                chat_id,
                "Linking works in a private chat with me — a group "
                "has many members, so it can't act as one account.",
            )
            return
        removed = self._store.delete_identity_link(chat_id)
        session = get_or_create_session(
            self._store, chat_id, chat_type=chat_type,
        )
        if session.pop("tenant_id", None) is not None:
            self._store.save_session(session)
        self._send(
            chat_id,
            "This chat is unlinked from your Tailproof account."
            if removed else
            "This chat wasn't linked to an account.",
        )

    # -- monitoring (WS6, §13.3) -------------------------------------------
    # /monitor creates a WS5 subscription, /watch lists this chat's
    # subscriptions, /alerts lists this chat's detected events. The
    # owner is the Telegram chat id, so one chat never sees another
    # chat's watches or events. Conditions are explicit and
    # supported only — no universal threshold is ever invented
    # (decision 7). A subscription that cannot establish a baseline
    # starts paused with the reason recorded (WS5 semantics).

    _MONITOR_METRICS = {
        "price": "price_change_pct",
        "liquidity": "liquidity_change_pct",
        "volume": "volume_change_pct",
        "trades": "trade_count_change_pct",
    }

    def _monitor_owner(self, chat_id: int) -> str:
        """Owner for a chat's subscriptions (G55-B).

        A linked chat resolves to its tenant, so its watches are
        the same tenant's watches on web/API/MCP; an unlinked
        chat keeps ``telegram:{chat_id}``.
        """
        from backend.identity import resolve_telegram_owner

        return resolve_telegram_owner(chat_id, self._store)

    def _handle_monitor(self, chat_id: int, arg: str) -> None:
        if self._monitor is None:
            self._send(chat_id, MONITORING_UNAVAILABLE_TEXT)
            return
        parts = arg.split()
        usage = (
            "Usage: /monitor <mint> <metric> <pct>\n\n"
            "metric: price, liquidity, volume or trades — the "
            "percent change to watch for (for example 50). Or:\n"
            "/monitor <mint> new_pool — watch for a new pool.\n\n"
            "Example:\n/monitor So11111111111111111111111111111111111111112 "
            "price 50"
        )
        if len(parts) < 2:
            self._send(chat_id, usage)
            return
        try:
            mint = validate_mint_address(parts[0])
        except ValueError:
            self._send(
                chat_id,
                "That doesn't look like a valid Solana mint address. "
                "Send the full base58 mint.",
            )
            return
        metric = parts[1].lower()
        if metric == "new_pool":
            conditions = [{"type": "new_pool"}]
            condition_text = "a new pool appears"
        elif metric in self._MONITOR_METRICS:
            if len(parts) < 3:
                self._send(chat_id, usage)
                return
            try:
                threshold = float(parts[2])
            except ValueError:
                self._send(chat_id, usage)
                return
            conditions = [{
                "type": self._MONITOR_METRICS[metric],
                "threshold_pct": threshold,
            }]
            condition_text = (
                f"{metric} changes by {threshold:g}% or more"
            )
        else:
            self._send(chat_id, usage)
            return
        try:
            record = self._monitor.create_subscription(
                self._monitor_owner(chat_id),
                mint,
                objective=f"Telegram watch for {mint}",
                conditions=conditions,
            )
        except Exception as exc:  # noqa: BLE001 - plain-language reply
            logger.warning(json.dumps({
                "event": "telegram_monitor_create_failed",
                "chat_id": chat_id,
                "error": str(exc) or exc.__class__.__name__,
            }))
            self._send(
                chat_id,
                "I couldn't create that watch — "
                f"{exc}. Check the mint and the threshold and try again.",
            )
            return
        baseline = record.get("baseline_status") or "unknown"
        baseline_plain = {
            "partial": "starting point recorded from the pools that could be measured; the rest stays unknown",
            "collecting": "collecting the starting point",
            "missing": "starting point could not be collected yet",
            "collected": "starting point recorded",
        }.get(baseline, "starting point status unknown")
        self._send(
            chat_id,
            "Watching "
            f"{mint} — I'll flag it when {condition_text}.\n\n"
            f"Starting point: {baseline_plain}.\n"
            "This manual Telegram watch checks hourly. Plain-words "
            "rules on the web check at the interval in their strict "
            "preview. When this watch fires, I'll send an alert here "
            "and start a follow-up investigation. /watch lists your "
            "watches; /alerts shows recent changes.",
        )

    def _handle_watch(self, chat_id: int) -> None:
        if self._monitor is None:
            self._send(chat_id, MONITORING_UNAVAILABLE_TEXT)
            return
        try:
            records = self._monitor.list_subscriptions(
                owner=self._monitor_owner(chat_id), limit=20,
            )
        except Exception as exc:  # noqa: BLE001 - plain-language reply
            logger.warning(json.dumps({
                "event": "telegram_watch_list_failed",
                "chat_id": chat_id,
                "error": str(exc) or exc.__class__.__name__,
            }))
            self._send(
                chat_id,
                "I couldn't list your watches — the backend "
                "didn't respond. Please try again shortly.",
            )
            return
        if not records:
            self._send(
                chat_id,
                "You have no watches yet.\n\n"
                "Create one with /monitor <mint> <metric> <pct> — "
                "for example /monitor <mint> price 50.",
            )
            return
        lines = ["Your watches:", ""]
        for record in records:
            # R5: plain-English condition labels (describe_condition)
            # instead of the raw backend type names.
            conditions = "; ".join(
                describe_condition(c)
                for c in (record.get("conditions") or [])
                if isinstance(c, dict)
            )
            lines.append(
                f"- {record.get('mint')} — {record.get('state')} "
                f"({conditions or 'no conditions'})"
            )
        self._send(chat_id, "\n".join(lines))

    def _handle_alerts(self, chat_id: int) -> None:
        if self._monitor is None:
            self._send(chat_id, MONITORING_UNAVAILABLE_TEXT)
            return
        try:
            owned_ids = {
                s["subscription_id"]
                for s in self._monitor.list_subscriptions(
                    owner=self._monitor_owner(chat_id), limit=100,
                )
            }
            events: list[dict] = []
            for subscription_id in owned_ids:
                events.extend(
                    self._monitor.list_events(
                        subscription_id, limit=20,
                    )
                )
            events.sort(
                key=lambda e: e.get("detected_at") or "",
                reverse=True,
            )
            events = events[:10]
        except Exception as exc:  # noqa: BLE001 - plain-language reply
            logger.warning(json.dumps({
                "event": "telegram_alerts_list_failed",
                "chat_id": chat_id,
                "error": str(exc) or exc.__class__.__name__,
            }))
            self._send(
                chat_id,
                "I couldn't list recent changes — the backend "
                "didn't respond. Please try again shortly.",
            )
            return
        if not events:
            self._send(
                chat_id,
                "No changes detected yet for your watches.\n\n"
                "Alerts appear here only when a watched condition "
                "fires against a stored baseline — I never invent "
                "a change.",
            )
            return
        lines = ["Recent detected changes:", ""]
        for event in events:
            # R5: the plain-language line (describe_event) instead
            # of the hand-rolled raw values — the same wording the
            # alert pipeline and the web event list use.
            mint = event.get("mint")
            prefix = f"{mint}: " if mint else ""
            lines.append(f"- {prefix}{describe_event(event)}")
            if event.get("investigation_id"):
                lines.append(
                    "  Follow-up investigation: "
                    f"{event.get('investigation_id')}"
                )
        self._send(chat_id, "\n".join(lines))

    def _handle_investigate(
        self,
        chat_id: int,
        chat_type: str,
        arg: str,
        *,
        sender: dict | None = None,
        source_label: str | None = None,
    ) -> None:
        if not arg:
            self._send(
                chat_id,
                "Usage: /investigate <mint>\n\n"
                "Send a Solana token mint address, for example:\n"
                "/investigate So11111111111111111111111111111111111111112",
            )
            return
        mint = arg.split()[0]
        try:
            mint = validate_mint_address(mint)
        except ValueError:
            self._send(
                chat_id,
                "That doesn't look like a valid Solana mint address. "
                "Send the full base58 mint, for example:\n"
                "/investigate So11111111111111111111111111111111111111112",
            )
            return
        sender = sender or {}
        # Groups are a public request surface: one member must not
        # spend the whole group quota. The per-user check runs
        # first so a refused user does not consume the group's
        # slot. DMs need no per-user limit (one user is the chat);
        # channel posts carry no sender identity.
        if chat_type in GROUP_CHAT_TYPES:
            user_id = sender.get("id")
            if isinstance(user_id, int):
                user_rate = check_user_rate(user_id, chat_id)
                if not user_rate["allowed"]:
                    minutes = max(1, user_rate["retry_after_s"] // 60)
                    self._send(
                        chat_id,
                        "You've reached your investigation limit in "
                        "this chat "
                        f"({TELEGRAM_USER_INVESTIGATIONS_PER_HOUR} "
                        "per hour) — please try again in about "
                        f"{minutes} minute(s).",
                    )
                    return
        # The global budget gate consults the API's /health via
        # this worker's backend client (the API's cache is the
        # source of truth for usage — see
        # backend/telegram/budget.py). The API enforces the same
        # breaker again on POST /api/investigate as the backstop.
        #
        # Degraded mode (WS7 gap 46): a global-budget refusal
        # refuses the CoinGecko SPEND, not the investigation. When
        # the backend advertises degraded investigations, the
        # request proceeds to POST /api/investigate and the API's
        # starter runs the degraded runner (Solana evidence only,
        # zero CoinGecko calls); the degraded report is delivered
        # below like any completed record. The advertisement is
        # the worker's evidence that the API build it talks to can
        # degrade — without it the legacy refusal stands, so an
        # older API build keeps the old behaviour. A per-chat rate
        # refusal is never degradable, and the budget-first gate
        # never reaches the rate check on a budget refusal, so the
        # rate is enforced here before any backend call: a budget
        # refusal must not become a way around the rate limit.
        allowed, refusal, refusal_kind = gate_investigation_kind(
            chat_id, self._config, backend=self._backend
        )
        degraded = False
        if not allowed:
            if refusal_kind != "budget" or not backend_supports_degraded(
                self._backend
            ):
                self._send(chat_id, refusal or NOT_AVAILABLE_TEXT)
                return
            rate = check_chat_rate(chat_id)
            if not rate["allowed"]:
                self._send(chat_id, chat_rate_refusal(rate["retry_after_s"]))
                return
            degraded = True
        # A linked discussion group publishes to its channel: learn
        # the channel now (one getChat call) so the per-channel
        # limit can be enforced before any CoinGecko allowance is
        # spent. Unlinked groups and DMs publish nowhere.
        linked_channel = None
        if chat_type in GROUP_CHAT_TYPES:
            linked_channel = self._resolve_linked_channel(chat_id)
            if linked_channel is not None:
                channel_rate = check_channel_rate(linked_channel["id"])
                if not channel_rate["allowed"]:
                    minutes = max(1, channel_rate["retry_after_s"] // 60)
                    self._send(
                        chat_id,
                        "This channel has reached its investigation "
                        "limit "
                        f"({TELEGRAM_CHANNEL_INVESTIGATIONS_PER_HOUR} "
                        "per hour) — please try again in about "
                        f"{minutes} minute(s).",
                    )
                    return
        session = get_or_create_session(
            self._store, chat_id, chat_type=chat_type
        )
        try:
            investigation_id = self._backend.investigate(mint)
        except BudgetRefusedError as exc:
            # Race backstop: the gate allowed (fresh /health
            # read) but the API's cache expired before the
            # investigate call, so the API refused. The reason
            # is plain language — send it, don't claim the
            # backend didn't respond.
            logger.warning(json.dumps({
                "event": "telegram_investigate_refused_budget",
                "chat_id": chat_id,
                "error": str(exc),
            }))
            self._send(chat_id, str(exc))
            return
        except BackendError as exc:
            logger.warning(json.dumps({
                "event": "telegram_investigate_failed",
                "chat_id": chat_id,
                "error": str(exc),
            }))
            self._send(
                chat_id,
                "I couldn't start that investigation — the backend "
                "didn't respond. Please try again shortly.",
            )
            return
        session["current_mint"] = mint
        session["current_investigation_id"] = investigation_id
        self._store.save_session(session)
        if degraded:
            # The user is told up front that this run is
            # Solana-only: the degraded report delivered below
            # carries the same coverage note in full.
            self._send(
                chat_id,
                "CoinGecko data is unavailable right now, so I'll "
                f"investigate {mint} using on-chain Solana evidence "
                "only — no market data, and no risk conclusion. "
                "This usually takes under a minute; I'll send the "
                "summary when it's ready.",
            )
        else:
            self._send(
                chat_id,
                f"Investigating {mint} — this usually takes under a minute. "
                "I'll send the summary when it's ready.",
            )
        record = self._backend.wait_for_investigation(investigation_id)
        if record is None:
            self._send(
                chat_id,
                "The investigation is taking longer than expected. "
                "It is still running — ask me again in a bit, or "
                "open the web report once it completes.",
            )
            return
        if record.get("status") == "completed":
            # Record the completed investigation in the comparison
            # slots (most-recent-two) so /compare works after two
            # investigations in this chat. Additive only; the
            # primary slot is never rebound for comparison.
            record_completed_investigation(session, investigation_id)
            self._store.save_session(session)
        # Delivery: only completed results are published to a
        # channel. Failures and timeouts go to the requesting
        # chat, never to the channel audience.
        if record.get("status") == "completed" and linked_channel is not None:
            attribution = request_attribution(
                sender, source_label or "this group"
            )
            self._publish_to_channel(
                chat_id,
                linked_channel,
                format_channel_publication(
                    record,
                    self._frontend_origin,
                    attribution=attribution,
                ),
                notice_text=format_group_publish_notice(
                    mint=mint,
                    verdict=record.get("verdict") or "INSUFFICIENT EVIDENCE",
                    frontend_origin=self._frontend_origin,
                    investigation_id=investigation_id,
                    # R5: the group notice carries the conclusion
                    # assessment when the record has one.
                    conclusion=(
                        record["report"].get("conclusion")
                        if isinstance(record.get("report"), dict)
                        else None
                    ),
                ),
                fallback_messages=format_investigation_summary(
                    record, self._frontend_origin,
                    audience_mode=(
                        "professional"
                        if session.get("audience_mode") == "professional"
                        else "beginner"
                    ),
                ),
            )
            return
        if record.get("status") == "completed" and chat_type == "channel":
            attribution = request_attribution(
                sender, source_label or "this channel"
            )
            self._send_many(
                chat_id,
                format_channel_publication(
                    record,
                    self._frontend_origin,
                    attribution=attribution,
                ),
            )
            return
        self._send_many(
            chat_id,
            format_investigation_summary(
                record, self._frontend_origin,
                audience_mode=(
                    "professional"
                    if session.get("audience_mode") == "professional"
                    else "beginner"
                ),
            ),
        )

    def _resolve_linked_channel(self, chat_id: int) -> dict | None:
        """Return the linked channel for a discussion group, or None.

        One ``getChat`` call on the group: the returned Chat
        object carries ``linked_chat_id`` when the group is
        linked to a channel. Unlinked groups, lookup failures,
        and groups the bot cannot read all resolve to None —
        the request then behaves exactly as before (in-group
        reply, no channel publish).
        """
        try:
            chat = self._bot.get_chat(chat_id)
        except Exception as exc:  # noqa: BLE001 - a failed link
            # lookup must never block the investigation; the
            # request degrades to an in-group reply.
            logger.warning(json.dumps({
                "event": "telegram_get_chat_failed",
                "chat_id": chat_id,
                "error": exc.__class__.__name__,
            }))
            return None
        linked_id = chat.get("linked_chat_id")
        if not isinstance(linked_id, int):
            return None
        return {"id": linked_id}

    def _publish_to_channel(
        self,
        chat_id: int,
        channel: dict,
        messages: list[str],
        *,
        notice_text: str,
        fallback_messages: list[str],
    ) -> None:
        """Publish completed-result messages to a linked channel.

        On success the requesting chat gets the short notice
        (the channel post carries the result). On failure —
        typically the bot is not a channel admin with post
        permission — the requesting chat gets an honest note
        plus the full result in-chat, so the requester is still
        served. The channel never receives a failure notice.
        """
        channel_id = channel["id"]
        try:
            for text in messages:
                self._bot.send_message(channel_id, text)
        except TelegramApiError as exc:
            logger.warning(json.dumps({
                "event": "telegram_channel_publish_failed",
                "chat_id": chat_id,
                "channel_id": channel_id,
                "error": str(exc),
            }))
            self._send(
                chat_id,
                "I couldn't publish that to the linked channel — "
                "I need to be added as an admin with permission "
                "to post messages. Here is the result instead:",
            )
            self._send_many(chat_id, fallback_messages)
            return
        logger.info(json.dumps({
            "event": "telegram_channel_publish",
            "chat_id": chat_id,
            "channel_id": channel_id,
        }))
        self._send(chat_id, notice_text)

    def _handle_compare(
        self,
        chat_id: int,
        chat_type: str,
        sender: dict | None = None,
        source_label: str | None = None,
    ) -> None:
        if not self._compare_available:
            # In a channel this notice would publish to every
            # subscriber; stay silent there and let the admin ask
            # in DM instead.
            if chat_type != "channel":
                self._send(chat_id, COMPARE_UNAVAILABLE_TEXT)
            return
        session = get_or_create_session(
            self._store, chat_id, chat_type=chat_type
        )
        comparison = session.get("comparison") or {}
        slot_a = comparison.get("slot_a")
        slot_b = comparison.get("slot_b")
        if not slot_a or not slot_b:
            self._send(
                chat_id,
                "Comparison needs two completed investigations. "
                "Investigate two tokens first with /investigate "
                "<mint> — then /compare will use the two most "
                "recent ones in this chat.",
            )
            return
        try:
            result = self._backend.create_comparison(slot_a, slot_b)
        except BackendError:
            self._send(
                chat_id,
                "I couldn't build that comparison — the backend "
                "didn't respond. Please try again shortly.",
            )
            return
        summary = result.get("difference_summary") or (
            "Comparison built, but no difference summary was returned."
        )
        lines = ["Comparison", "", summary]
        warnings = result.get("comparability_warnings") or []
        if warnings:
            lines.append("")
            lines.append("Coverage notes:")
            for warning in warnings:
                lines.append(f"- {warning}")
        staleness = result.get("staleness") or {}
        note = staleness.get("note") if isinstance(staleness, dict) else ""
        if note:
            lines.append("")
            lines.append(str(note))
        # Delivery mirrors /investigate: a completed comparison
        # requested in a linked group is published to the
        # channel; one requested in the channel is published
        # there. Comparisons cost no CoinGecko calls, so no
        # budget gate applies — the same as in-chat /compare.
        attribution = request_attribution(
            sender or {},
            source_label
            or ("this channel" if chat_type == "channel" else "this group"),
        )
        messages = split_text("\n".join(lines) + "\n\n" + attribution)
        if chat_type == "channel":
            self._send_many(chat_id, messages)
            return
        if chat_type in GROUP_CHAT_TYPES:
            linked_channel = self._resolve_linked_channel(chat_id)
            if linked_channel is not None:
                notice_lines = [
                    "Comparison published to the linked channel.",
                    "",
                    "Reports:",
                    f"- {web_report_url(self._frontend_origin, slot_a)}",
                    f"- {web_report_url(self._frontend_origin, slot_b)}",
                ]
                self._publish_to_channel(
                    chat_id,
                    linked_channel,
                    messages,
                    notice_text="\n".join(notice_lines),
                    fallback_messages=messages,
                )
                return
        self._send_many(chat_id, messages)

    def _chat_audience_mode(self, chat_id: int, chat_type: str) -> str:
        """This chat's Beginner/Professional choice, stored on its
        session. Telegram cannot read the web preference, so the
        two are separate by design and stated as such."""
        try:
            session = get_or_create_session(
                self._store, chat_id, chat_type=chat_type
            )
        except Exception:  # noqa: BLE001 - default Beginner
            return "beginner"
        return (
            "professional"
            if session.get("audience_mode") == "professional"
            else "beginner"
        )

    def _handle_mode(
        self, chat_id: int, chat_type: str, arg: str
    ) -> None:
        choice = arg.strip().lower()
        session = get_or_create_session(
            self._store, chat_id, chat_type=chat_type
        )
        if choice in ("beginner", "professional"):
            session["audience_mode"] = choice
            self._store.save_session(session)
            self._send(
                chat_id,
                (
                    "Beginner mode for this chat: plain words, the "
                    "gist first, blind spots and next step up front. "
                    "Full detail still follows — same figures."
                    if choice == "beginner"
                    else "Professional mode for this chat: full "
                    "detail, figures and classifications first. "
                    "Same evidence as Beginner."
                )
                + "\n\nTelegram cannot read your web "
                "Beginner/Professional choice, so this choice is "
                "for this chat only.",
            )
            return
        current = (
            "professional"
            if session.get("audience_mode") == "professional"
            else "beginner"
        )
        self._send(
            chat_id,
            f"This chat is in {current} mode. Send /mode beginner "
            "for plain words and the gist first, or /mode "
            "professional for full detail first. Telegram cannot "
            "read your web choice, so this chat has its own.",
        )

    def _handle_evidence(self, chat_id: int, chat_type: str) -> None:
        session = get_or_create_session(
            self._store, chat_id, chat_type=chat_type
        )
        investigation_id = session.get("current_investigation_id")
        if not investigation_id:
            self._send(
                chat_id,
                "No investigation in this chat yet. Start one with "
                "/investigate <mint>, then ask for /evidence.",
            )
            return
        try:
            record = self._backend.get_investigation(investigation_id)
        except BackendError:
            self._send(
                chat_id,
                "I couldn't load that investigation — the backend "
                "didn't respond. Please try again shortly.",
            )
            return
        if record is None:
            self._send(
                chat_id,
                "That investigation is no longer available. Start a "
                "new one with /investigate <mint>.",
            )
            return
        self._send_many(
            chat_id,
            format_evidence_links(
                record, self._frontend_origin,
                audience_mode=(
                    "professional"
                    if session.get("audience_mode") == "professional"
                    else "beginner"
                ),
            ),
        )

    def _handle_followup(self, chat_id: int, chat_type: str, text: str) -> None:
        # G55-B: a linked chat's session carries the tenant, so
        # the assistant route creates tenant-owned tasks.
        session = self._sync_session_tenant(chat_id, chat_type)
        try:
            result = self._backend.assistant(
                session["session_id"], text,
                investigation_id=session.get("current_investigation_id"),
                audience_mode=(
                    "professional"
                    if session.get("audience_mode") == "professional"
                    else "beginner"
                ),
            )
        except BackendError:
            self._send(
                chat_id,
                "I couldn't answer that — the backend didn't respond. "
                "Please try again shortly.",
            )
            return
        reply = result.get("reply") or "I couldn't produce an answer."
        self._send_many(
            chat_id,
            format_assistant_reply(
                str(reply),
                audience_mode=(
                    "professional"
                    if session.get("audience_mode") == "professional"
                    else "beginner"
                ),
            ),
        )

    # -- polling loop ---------------------------------------------------------

    def run_forever(self, *, poll_timeout: int = 30) -> None:
        """Long-poll forever. A failed poll is logged and retried;
        the loop only exits on a stop request (SIGTERM/SIGINT)
        or KeyboardInterrupt. Shutdown completes within one poll
        cycle (<= ``poll_timeout`` + the backoff wait): the
        stop flag is checked between polls and between updates,
        and the poll-failure backoff waits on the flag instead
        of sleeping blindly, so a stop during backoff is prompt.

        NOTE on the offset: it advances BEFORE each update is
        handled, and Telegram only confirms it on the NEXT
        getUpdates call — so a restart in that window still
        re-delivers the update. That is now harmless: each
        polled update is claimed in the shared store before
        routing, so a re-delivery (restart, or a second
        concurrent poller during a Railway redeploy) is
        skipped — one /start can never produce two replies and
        one /investigate can never start two investigations.
        Claim-before-handle keeps the existing loss semantics:
        a crash mid-handle loses the update today, as the
        offset already advanced; the claim does not make that
        worse.
        """
        self._install_stop_handlers()
        offset: int | None = None
        while not self._stop_requested.is_set():
            try:
                updates = self._bot.get_updates(
                    offset=offset, timeout=poll_timeout
                )
            except TelegramApiError as exc:
                logger.warning(json.dumps({
                    "event": "telegram_poll_failed",
                    "error": str(exc),
                }))
                self._stop_requested.wait(5)
                continue
            for update in updates:
                if self._stop_requested.is_set():
                    break
                offset = update.get("update_id", 0) + 1
                if not self._claim_update(update.get("update_id")):
                    continue
                self.handle_update(update)
        logger.info(json.dumps({"event": "telegram_worker_stopped"}))


# -- entrypoint ---------------------------------------------------------------

def main(argv: list[str] | None = None, *,
         _health_max_attempts: int | None = None,
         _sleep_fn=None) -> int:
    """Start the Telegram worker. Fails loudly when the token is
    absent — never silently runs without it. An unreachable
    backend at startup is waited out with capped backoff
    (wait_for_backend), never an exit into a restart loop."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit(
            "TELEGRAM_BOT_TOKEN is not set: the Telegram worker "
            "cannot start without a bot token. The token is created "
            "by the founder via BotFather and set as the "
            "TELEGRAM_BOT_TOKEN Railway variable on the Telegram "
            "worker service — see "
            "tailproof-four-tracks/phase-e/TELEGRAM_SETUP_FOUNDER_STEPS.md. "
            "The token must never appear in chat, files, or logs."
        )
    config = load_backend_config()
    api_base = os.environ.get(
        "TAILPROOF_API_BASE_URL", "http://localhost:8000"
    )
    backend = BackendClient(api_base)
    if not wait_for_backend(
        backend, sleep_fn=_sleep_fn,
        max_attempts=_health_max_attempts,
    ):
        raise SystemExit(
            f"Tailproof backend at {api_base} is not reachable; "
            "refusing to start the Telegram worker."
        )
    store = create_store(
        config.database_url, require_postgres=config.require_postgres
    )
    # G55-A: this MonitorService is CRUD-only (subscriptions via
    # /monitor, /watch, /alerts). Baselines are established
    # through the backend: the collector starts an investigation
    # via the API and waits for it — the same budget-gated
    # starter the API uses. It deliberately has NO runtime
    # attached and never runs the observation loop: the single
    # shared monitoring worker (backend/monitor_worker.py) owns
    # run_due / run_next_observation / process_pending_follow_ups
    # and executes event follow-ups (including ones this service
    # leaves awaiting_investigation). This service creates
    # subscriptions and reads events; it does not run the
    # observation schedule.
    from backend.monitor_service import (
        EngineObservationCollector,
        MonitorService,
    )
    from backend.task_service import TaskService

    def _collect_start(mint, pool):
        investigation_id = backend.investigate(mint)
        record = backend.wait_for_investigation(investigation_id)
        if record is None:
            raise BackendError(
                "investigation did not finish in time"
            )
        return record

    monitor_service = MonitorService(
        store,
        TaskService(store),
        collector=EngineObservationCollector(_collect_start, store),
    )
    bot_api = BotApi(token)
    bot_username = None
    bot_id = None
    try:
        me = bot_api.get_me()
        bot_username = me.get("username")
        bot_id = me.get("id")
    except TelegramApiError as exc:
        logger.warning(json.dumps({
            "event": "telegram_get_me_failed",
            "error": str(exc),
        }))
    worker = TelegramWorker(
        bot_api,
        backend,
        store,
        frontend_origin=config.frontend_origin,
        config=config,
        compare_available=backend.compare_supported(),
        bot_username=bot_username,
        bot_id=bot_id,
        monitor_service=monitor_service,
    )
    logger.info(json.dumps({
        "event": "telegram_worker_started",
        "telegram_bot_token_configured": config.telegram_bot_token_configured,
        "compare_available": worker._compare_available,
        "store": getattr(store, "kind", "memory"),
    }))
    try:
        worker.run_forever()
    except KeyboardInterrupt:
        logger.info(json.dumps({"event": "telegram_worker_stopped"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
