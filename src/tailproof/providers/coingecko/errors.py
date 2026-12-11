"""Error taxonomy for the CoinGecko client.

Missing data is recorded as missing, never as zero: callers that cannot
obtain a value raise :class:`MissingDataError` (or return an explicit
``data_quality="missing"`` result) instead of substituting 0.
"""

from __future__ import annotations


class CoinGeckoError(Exception):
    """Base class for all CoinGecko client errors."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


class BadRequestError(CoinGeckoError):
    """HTTP 400 — malformed request (e.g. bad ``from``/``to`` range). Not retryable."""


class AuthError(CoinGeckoError):
    """HTTP 401/403 — key missing, wrong host/header, or rejected. Not retryable."""


class NotFoundError(CoinGeckoError):
    """HTTP 404 — unknown pool/token/network. Not retryable."""


class RateLimitError(CoinGeckoError):
    """HTTP 429 — rate limit hit. Retryable (after backoff / Retry-After)."""


class ServerError(CoinGeckoError):
    """HTTP 5xx — CoinGecko-side failure. Retryable."""


class TransportError(CoinGeckoError):
    """Network failure, timeout, or unparseable response. Retryable."""


class TransportUnavailableError(CoinGeckoError):
    """The transport itself is not configured in this environment.

    Permanent until configuration changes — e.g. no
    ``COINGECKO_API_KEY`` and the registered helper script does not
    exist on this host (the Railway image has no workspace helper).
    NOT retryable: retrying cannot create the missing key/helper,
    and the retry backoff chain (6 attempts, ~32 s) is what made
    ``/health`` block past every healthcheck timeout on 11 Dec 2026
    when the key variable was renamed away. Callers degrade
    honestly instead.

    Deliberately NOT a :class:`TransportError` subclass: that class
    is in :data:`RETRYABLE`, so subclassing made
    ``isinstance(err, RETRYABLE)`` true for a permanent failure and
    misled retry callers. It remains a :class:`CoinGeckoError`, so
    generic CoinGecko handling still catches it, and the sites that
    classify transport failures (client retry loop, accounting,
    identity ``failure_kind``) handle it explicitly and distinctly.
    """


class MissingDataError(CoinGeckoError):
    """The API answered but the data needed is absent or malformed.

    This is recorded as missing, never converted to zero by the caller.
    """


class TruncatedError(CoinGeckoError):
    """A caller-set page cap was hit while ``meta.next_cursor`` was still set.

    Raised (never silent) so a partial fetch can never be mistaken for a
    complete one. The checkpoint saved alongside the error lets the caller
    resume exactly where it stopped.
    """


RETRYABLE = (RateLimitError, ServerError, TransportError)


def is_retryable(err: BaseException) -> bool:
    """True when retrying ``err`` can plausibly succeed.

    The single retry predicate callers should use.
    ``TransportUnavailableError`` is never retryable (and, not
    being a ``TransportError`` subclass, is not in
    :data:`RETRYABLE` either).
    """
    if isinstance(err, TransportUnavailableError):
        return False
    return isinstance(err, RETRYABLE)


def error_for_status(status: int, body: object) -> CoinGeckoError:
    """Map an HTTP status + body to the matching error class."""
    detail = ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or err.get("code") or "")
        elif isinstance(err, str):
            detail = err
        elif body.get("message"):
            detail = str(body["message"])
    msg = f"CoinGecko HTTP {status}" + (f": {detail}" if detail else "")
    if status == 400:
        return BadRequestError(msg, status=status)
    if status in (401, 403):
        return AuthError(msg, status=status)
    if status == 404:
        return NotFoundError(msg, status=status)
    if status == 429:
        return RateLimitError(msg, status=status)
    if status >= 500:
        return ServerError(msg, status=status)
    return CoinGeckoError(msg, status=status)
