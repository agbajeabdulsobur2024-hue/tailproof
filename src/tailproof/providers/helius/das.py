"""Helius DAS (Digital Asset Standard) client — ``getTokenAccounts``.

The holder census (``tailproof.identity.census``) is built on DAS,
not on ``getProgramAccounts``: Helius rejects ``getProgramAccounts``
(v1 and V2) on the Token-2022 program with -32602 "Invalid param:
WrongSize" in every filter shape tried (probe-verified 8 Dec 2026 —
see ``~/workspace/tailproof-four-tracks/what-next-2026-12-08/
PROBE_REPORT.md``, probe #1). DAS ``getTokenAccounts`` is the
purpose-built, paginated endpoint for token accounts by mint, and
it works on the same host (probe #2: 11 calls, 9.2 s, 10,081
accounts for JOB).

DAS methods take JSON-RPC **named parameters** — ``params`` is a
single object, not an array::

    {"mint": <mint>, "page": 1, "limit": 1000,
     "options": {"showZeroBalance": true}}

Response::

    {"last_indexed_slot": ..., "total": ..., "limit": ...,
     "cursor": ..., "token_accounts": [{"address", "mint", "owner",
     "amount", "delegated_amount", "frozen", "burnt"}]}

Two traps the probe documented, enforced here and in the census
module: ``params`` must be an object (an array is silently the
wrong call), and the ``total`` field reports the limit (1000),
not the true total — the walk must stop on a short page, never
on ``total``.

Transport mirrors ``SolanaRpcClient.call`` (urllib, gzip, bounded
retries with backoff). The RPC URL carries the api-key query
param, so it is NEVER logged — no log line in this module
includes the URL, and no key value is ever printed, quoted, or
requested.
"""

from __future__ import annotations

import gzip
import http.client
import json
import logging
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "HeliusDasClient",
    "HeliusDasError",
    "HeliusDasTransportError",
]

DEFAULT_PAGE_LIMIT = 1000


class HeliusDasError(Exception):
    """Base class for Helius DAS errors."""


class HeliusDasTransportError(HeliusDasError):
    """Network failure or unparseable DAS response. Retryable."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: an authenticated request must never be
    redirected elsewhere with its credential attached."""

    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


class HeliusDasClient:
    """Minimal DAS client for ``getTokenAccounts``.

    ``rpc_url`` is the same Helius URL the ``SolanaRpcClient``
    uses (``SOLANA_RPC_URL`` — Helius host with the api-key
    query param). The URL is stored for the request only and is
    never logged.
    """

    def __init__(
        self,
        rpc_url: str,
        *,
        timeout: float = 120.0,
        max_retries: int = 5,
        backoff_base_s: float = 1.0,
        sleep: bool = True,
    ):
        if not isinstance(rpc_url, str) or not rpc_url.strip():
            raise ValueError("a Helius RPC URL is required")
        # DAS pages are large (~217 KB per full page for JOB);
        # the 120 s timeout matches the probe's page reads.
        self.rpc_url = rpc_url
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self._sleep_enabled = sleep
        self.calls_made = 0

    def _sleep(self, seconds: float) -> None:
        if self._sleep_enabled and seconds > 0:
            time.sleep(seconds)

    def call(self, method: str, params: dict) -> Any:
        """One DAS JSON-RPC call with retry on transport failures.

        ``params`` is a single object (named parameters) — never
        an array. A non-object ``params`` is a usage error and
        raises ValueError immediately: sending an array to a DAS
        method is the exact trap the probe documented, so the
        client refuses it rather than sending a wrong call.
        """
        if not isinstance(params, dict):
            raise ValueError(
                "DAS methods take named parameters: params must be "
                "a single object, not an array"
            )
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        ).encode()
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.calls_made += 1
            req = urllib.request.Request(
                self.rpc_url, data=payload,
                headers={"Content-Type": "application/json",
                         "Accept-Encoding": "gzip"},
            )
            opener = urllib.request.build_opener(_NoRedirect())
            try:
                with opener.open(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    headers = getattr(resp, "headers", None) or {}
                    if headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    env = json.loads(raw.decode())
            except (urllib.error.URLError, TimeoutError, OSError,
                    http.client.HTTPException) as err:
                last_error = HeliusDasTransportError(
                    f"DAS {method} failed: {err}"
                )
                if attempt == self.max_retries:
                    raise last_error from err
                self._sleep(self.backoff_base_s * (2 ** attempt)
                            + random.uniform(0, 0.5))
                continue
            except json.JSONDecodeError as err:
                raise HeliusDasTransportError(
                    f"DAS {method} returned unparseable JSON"
                ) from err
            except RuntimeError as err:
                # Redirect refused by _NoRedirect: a redirect is
                # not a retryable transport failure — fail loud so
                # a misdirected credential is never retried.
                raise HeliusDasTransportError(
                    f"DAS {method} failed: {err}"
                ) from err
            if "error" in env and env["error"] is not None:
                error = env["error"]
                code = error.get("code")
                message = error.get("message", "")
                raise HeliusDasError(
                    f"DAS {method} error {code}: {message}"
                )
            return env.get("result")
        raise last_error or HeliusDasError("DAS call failed without an error")

    def get_token_accounts(
        self, mint: str, *, page: int = 1, limit: int = DEFAULT_PAGE_LIMIT,
        show_zero_balance: bool = True,
    ) -> dict:
        """``getTokenAccounts`` for one mint + page.

        Returns the raw ``result`` object (``last_indexed_slot``,
        ``total``, ``limit``, ``cursor``, ``token_accounts``).
        ``token_accounts`` entries carry ``address``, ``mint``,
        ``owner``, ``amount`` (raw units), ``delegated_amount``,
        ``frozen`` and ``burnt``. The ``total`` field reports the
        page limit, not the true total — callers must walk pages
        until a short page and never trust ``total`` (see
        ``tailproof.identity.census``). Transport/RPC errors
        propagate — the caller records the failure, never a
        silent empty list.
        """
        if not isinstance(mint, str) or not mint.strip():
            raise ValueError("mint address is empty; a mint address is required")
        if page < 1:
            raise ValueError("DAS page numbers start at 1")
        if limit < 1 or limit > DEFAULT_PAGE_LIMIT:
            raise ValueError(
                f"DAS limit must be between 1 and {DEFAULT_PAGE_LIMIT}"
            )
        result = self.call("getTokenAccounts", {
            "mint": mint.strip(),
            "page": page,
            "limit": limit,
            "options": {"showZeroBalance": show_zero_balance},
        })
        if result is None:
            raise HeliusDasError(
                "getTokenAccounts returned a null result"
            )
        if not isinstance(result, dict):
            raise HeliusDasError(
                "getTokenAccounts returned a non-object result"
            )
        accounts = result.get("token_accounts")
        if accounts is not None and not isinstance(accounts, list):
            raise HeliusDasError(
                "getTokenAccounts returned a non-list token_accounts"
            )
        return result
