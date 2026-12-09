"""Jupiter provider: keyless exit quotes from the Jupiter Swap API.

Route: the Swap API v1 quote endpoint — ``GET
/api.jup.ag/swap/v1/quote`` — returns what a sell of a given
token amount would realise, routed across Solana AMMs. It is a
QUOTE only: no swap is built, signed, or executed, and no token
is bought or sold. Cost: $0, keyless, no account.

Why this endpoint and not the v6 host: the v6 quote host
(``quote-api.jup.ag``) returns an empty reply from this
environment (verified live 9 Dec 2026 — TLS handshake completes,
then the server closes the connection with no body), while the
v1 endpoint on ``api.jup.ag`` answers HTTP 200 with the same
quote shape. The response carries ``routePlan`` (the AMM pool
addresses the route uses), ``outAmount``, ``priceImpactPct``
and ``swapUsdValue`` — everything the exit simulation needs.

Verified live 9 Dec 2026 (JOB, three tiers): every tier routed
100% through the measurable PumpSwap pool
``HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8`` — see the
saved responses in ``tests/unit/fixtures/jupiter/``.

Rules enforced here (same as the GeckoTerminal client):

- **No secrets.** The endpoint is keyless; no key is read, sent,
  or logged. Only counts, status codes, and mint/pool addresses
  are ever logged; response bodies are never logged.
- **Retries.** 429 / 5xx / transport failures retry with
  exponential backoff (base 1 s, factor 2, jitter, max 3
  attempts per quote by default). 400 / 401 / 403 / 404 are not
  retried.
- **Missing data is missing, never zero.** A failed quote raises
  :class:`JupiterError`; the caller records the failure as
  UNKNOWN — never a simulated number.
- **No silent truncation.** The full parsed body is kept on the
  quote (``raw``) so the service layer can store it write-once
  in the evidence ledger.
"""

from __future__ import annotations

import json
import logging
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

logger = logging.getLogger(__name__)

BASE_URL = "https://api.jup.ag"
QUOTE_PATH = "/swap/v1/quote"
# The quote endpoint's output mint for a SOL exit: wrapped SOL.
WSOL_MINT = "So11111111111111111111111111111111111111112"
# WSOL has 9 decimals; the quote's ``outAmount`` is in lamports.
WSOL_DECIMALS = 9
DEFAULT_TIMEOUT_S = 15.0
DEFAULT_MIN_INTERVAL_S = 1.0
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_SLIPPAGE_BPS = 50  # 0.5%: quote parameter only, never executed
_BACKOFF_BASE_S = 1.0
_RETRY_AFTER_CAP_S = 60.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return raw.decode("utf-8", "replace")


class JupiterError(Exception):
    """A Jupiter quote failure: the quote is unavailable, never zero."""


class TransportError(Exception):
    """A transport-level failure (network down, timeout, redirect)."""


class Transport(Protocol):
    """Minimal interface the client needs from any transport."""

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        """Perform one HTTP request; return (status, headers, parsed body)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # noqa: D102 - redirect refused
        raise RuntimeError("redirect refused, verify the endpoint")


class UrllibTransport:
    """Direct keyless HTTPS transport to api.jup.ag.

    No key is read or sent. Redirects are refused, mirroring the
    CoinGecko / GeckoTerminal transports.
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT_S):
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        req = urllib.request.Request(BASE_URL + path, method=method)
        req.add_header("accept", "application/json")
        req.add_header("user-agent", "tailproof/1.0")
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, dict(resp.headers), _parse(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), _parse(err.read())
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise TransportError(
                f"network failure calling {path}: {err}"
            ) from err


@dataclass
class JupiterQuote:
    """One exit quote from the Jupiter Swap API v1 endpoint.

    Amounts are kept as the raw integer strings Jupiter returned
    (``inAmount`` in the input token's base units, ``outAmount``
    in lamports) — conversion to UI units happens in the caller
    (:mod:`tailproof.executability`), which owns the price basis.
    ``price_impact_pct`` is Jupiter's own reported field, kept
    verbatim as a string; ``swap_usd_value`` is Jupiter's own USD
    valuation of the output, kept verbatim as a cross-check — the
    simulation's realised USD is computed from ``outAmount`` and
    the CoinGecko SOL price instead, so the two USD bases never
    mix silently. ``route_amm_keys`` names the pools the route
    uses, in route order. ``raw`` is the full parsed response
    body, for the write-once evidence store.
    """

    input_mint: str
    output_mint: str
    in_amount_raw: str
    out_amount_raw: str
    price_impact_pct: str | None = None
    swap_usd_value: str | None = None
    route_amm_keys: list[str] = field(default_factory=list)
    quoted_at_utc: str = ""
    endpoint: str = ""
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "input_mint": self.input_mint,
            "output_mint": self.output_mint,
            "in_amount_raw": self.in_amount_raw,
            "out_amount_raw": self.out_amount_raw,
            "price_impact_pct": self.price_impact_pct,
            "swap_usd_value": self.swap_usd_value,
            "route_amm_keys": list(self.route_amm_keys),
            "quoted_at_utc": self.quoted_at_utc,
            "endpoint": self.endpoint,
        }


def _decimal_string(value: object) -> str | None:
    """A numeric value as its verbatim string, or None.

    The string is validated as a Decimal so a non-numeric value
    is missing data, never a number — but the original text is
    kept, never re-rendered, so the record stays verbatim.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        Decimal(str(value))
    except InvalidOperation:
        return None
    return str(value)


def parse_quote_response(
    body: object, *, input_mint: str, output_mint: str,
    quoted_at_utc: str | None = None, endpoint: str = "",
) -> JupiterQuote:
    """Parse one Jupiter quote response body, or raise JupiterError.

    A body without a usable ``inAmount`` / ``outAmount`` is a
    failed quote, never a zero-output quote: the caller records
    the failure as UNKNOWN. ``routePlan`` entries without an
    ``ammKey`` are skipped; an empty route is recorded as an
    empty list, never invented.
    """
    if not isinstance(body, dict):
        raise JupiterError("Jupiter quote response was not a JSON object")
    if isinstance(body.get("error"), str) and body["error"]:
        raise JupiterError(
            f"Jupiter quote returned an error: {body['error']}"
        )
    in_amount = body.get("inAmount")
    out_amount = body.get("outAmount")
    if not isinstance(in_amount, str) or not in_amount.isdigit():
        raise JupiterError(
            "Jupiter quote response has no usable inAmount"
        )
    if not isinstance(out_amount, str) or not out_amount.isdigit():
        raise JupiterError(
            "Jupiter quote response has no usable outAmount"
        )
    route_keys: list[str] = []
    route_plan = body.get("routePlan")
    if isinstance(route_plan, list):
        for leg in route_plan:
            if not isinstance(leg, dict):
                continue
            swap_info = leg.get("swapInfo")
            if not isinstance(swap_info, dict):
                continue
            amm_key = swap_info.get("ammKey")
            if isinstance(amm_key, str) and amm_key:
                route_keys.append(amm_key)
    return JupiterQuote(
        input_mint=input_mint,
        output_mint=output_mint,
        in_amount_raw=in_amount,
        out_amount_raw=out_amount,
        price_impact_pct=_decimal_string(body.get("priceImpactPct")),
        swap_usd_value=_decimal_string(body.get("swapUsdValue")),
        route_amm_keys=route_keys,
        quoted_at_utc=quoted_at_utc or _now_iso(),
        endpoint=endpoint,
        raw=body,
    )


class JupiterClient:
    """Keyless client for the Jupiter Swap API v1 quote endpoint.

    ``transport`` is a test seam (the default is the live HTTPS
    transport). One quote per call; the caller paces tiers with
    ``min_interval_s``. Never raises for a bad quote body — that
    is a :class:`JupiterError` the caller records as UNKNOWN.
    """

    def __init__(
        self,
        transport: Transport | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_S,
        min_interval_s: float = DEFAULT_MIN_INTERVAL_S,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        sleep: object = None,
    ):
        self._transport = transport or UrllibTransport(timeout=timeout)
        self.min_interval_s = min_interval_s
        self.max_attempts = max_attempts
        self._sleep = sleep or time.sleep
        self._last_call_at: float = 0.0

    def _pace(self) -> None:
        elapsed = time.monotonic() - self._last_call_at
        if elapsed < self.min_interval_s:
            self._sleep(self.min_interval_s - elapsed)

    def _backoff(self, attempt: int, *, retry_after: float | None) -> None:
        if retry_after is not None:
            delay = min(retry_after, _RETRY_AFTER_CAP_S)
        else:
            delay = _BACKOFF_BASE_S * (2 ** (attempt - 1))
            delay += random.uniform(0, delay * 0.1)
        self._sleep(delay)

    def get_quote(
        self,
        *,
        input_mint: str,
        output_mint: str = WSOL_MINT,
        amount_raw: int,
        slippage_bps: int = DEFAULT_SLIPPAGE_BPS,
    ) -> JupiterQuote:
        """Quote selling ``amount_raw`` base units of ``input_mint``.

        Returns the parsed quote. Raises :class:`JupiterError`
        when the quote is unavailable after retries — never a
        zero or invented quote.
        """
        if not isinstance(amount_raw, int) or isinstance(amount_raw, bool):
            raise JupiterError("quote amount must be an integer")
        if amount_raw <= 0:
            raise JupiterError("quote amount must be positive")
        if not input_mint or not output_mint:
            raise JupiterError("quote needs an input mint and an output mint")
        query = urllib.parse.urlencode({
            "inputMint": input_mint,
            "outputMint": output_mint,
            "amount": str(amount_raw),
            "slippageBps": str(slippage_bps),
        })
        path = f"{QUOTE_PATH}?{query}"
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            self._pace()
            try:
                status, headers, body = self._transport.request("GET", path)
            except TransportError as exc:
                last_error = exc
                logger.warning(
                    "Jupiter quote transport failure (attempt %d/%d)",
                    attempt, self.max_attempts,
                )
                if attempt < self.max_attempts:
                    self._backoff(attempt, retry_after=None)
                    continue
                break
            self._last_call_at = time.monotonic()
            if status == 429 or 500 <= status < 600:
                retry_after = None
                raw_retry = headers.get("Retry-After") or headers.get(
                    "retry-after"
                )
                if raw_retry is not None:
                    try:
                        retry_after = float(raw_retry)
                    except (TypeError, ValueError):
                        retry_after = None
                logger.warning(
                    "Jupiter quote HTTP %d (attempt %d/%d)",
                    status, attempt, self.max_attempts,
                )
                last_error = JupiterError(
                    f"Jupiter quote HTTP {status}"
                )
                if attempt < self.max_attempts:
                    self._backoff(attempt, retry_after=retry_after)
                    continue
                break
            if status != 200:
                raise JupiterError(
                    f"Jupiter quote HTTP {status}"
                )
            return parse_quote_response(
                body,
                input_mint=input_mint,
                output_mint=output_mint,
                endpoint=BASE_URL + path,
            )
        raise JupiterError(
            "Jupiter quote unavailable after retries: "
            f"{last_error}" if last_error is not None
            else "Jupiter quote unavailable after retries"
        )
