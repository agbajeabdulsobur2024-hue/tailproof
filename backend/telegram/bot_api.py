"""Minimal Telegram Bot API client (stdlib urllib only).

Long polling first (``getUpdates``); no webhook, no new ingress.
The client carries no intelligence: it sends and receives plain
Telegram objects and nothing else.

The token is passed in by the caller and is never logged, printed,
or included in an exception message. For tests, ``request_fn`` is
an injectable transport ``(method, params) -> result`` returning
the parsed ``result`` payload of a Bot API response, so no network
and no token are needed.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

DEFAULT_API_BASE = "https://api.telegram.org"
LONG_POLL_TIMEOUT_S = 30


class TelegramApiError(RuntimeError):
    """A Bot API call failed (HTTP error or ``ok: false``)."""


def inline_keyboard(rows: list[list[dict]]) -> dict:
    """Build an inline-keyboard ``reply_markup`` from button rows.

    Each button is ``{"text": ..., "callback_data": ...}``.
    """
    return {"inline_keyboard": rows}


class BotApi:
    """Thin wrapper over the Telegram Bot API (``bot<token>/``)."""

    def __init__(
        self,
        token: str,
        *,
        api_base: str = DEFAULT_API_BASE,
        request_fn=None,
    ) -> None:
        # The token is stored only to build request URLs. It is
        # never logged or printed anywhere in this module.
        self._token = token
        self._api_base = api_base.rstrip("/")
        self._request = request_fn or self._default_request

    # -- transport ---------------------------------------------------------

    def _default_request(self, method: str, params: dict) -> dict:
        url = f"{self._api_base}/bot{self._token}/{method}"
        body = json.dumps(params).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request, timeout=LONG_POLL_TIMEOUT_S + 15
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise TelegramApiError(
                f"Telegram Bot API HTTP {exc.code} on {method}"
            ) from exc
        except urllib.error.URLError as exc:
            raise TelegramApiError(
                f"Telegram Bot API unreachable on {method}: "
                f"{exc.__class__.__name__}"
            ) from exc
        if not payload.get("ok"):
            raise TelegramApiError(
                f"Telegram Bot API error on {method}: "
                f"{payload.get('description', 'unknown error')}"
            )
        return payload.get("result")

    def _call(self, method: str, params: dict) -> dict:
        return self._request(method, params)

    # -- Bot API methods ---------------------------------------------------

    def get_me(self) -> dict:
        """Return the bot's own user record (id, username)."""
        return self._call("getMe", {})

    def get_chat(self, chat_id: int) -> dict:
        """Return the Chat object for a chat id (getChat).

        Used to learn a discussion group's linked channel:
        the returned object carries ``linked_chat_id`` when the
        group is linked to a channel. Raises
        :class:`TelegramApiError` when the chat is unknown or
        the bot is not a member.
        """
        return self._call("getChat", {"chat_id": chat_id})

    def get_updates(self, *, offset: int | None = None, timeout: int = LONG_POLL_TIMEOUT_S) -> list[dict]:
        """Long-poll ``getUpdates``. Returns a list of update dicts."""
        params: dict = {"timeout": timeout}
        if offset is not None:
            params["offset"] = offset
        result = self._call("getUpdates", params)
        return result if isinstance(result, list) else []

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
    ) -> dict:
        """Send one plain-text message (caller enforces ≤4096 chars)."""
        params: dict = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            params["reply_markup"] = reply_markup
        return self._call("sendMessage", params)

    def answer_callback_query(
        self, callback_query_id: str, *, text: str | None = None
    ) -> dict:
        """Acknowledge a callback query (dismisses the client spinner)."""
        params: dict = {"callback_query_id": callback_query_id}
        if text:
            params["text"] = text
        return self._call("answerCallbackQuery", params)
