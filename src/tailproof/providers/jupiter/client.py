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


# -- Token API v2 (D-19A candidate discovery) -------------------------------
#
# ``GET /tokens/v2/search`` — search any Solana token by name, symbol
# or mint and get its metadata, verification status, Organic Score
# and trading stats in one request. Keyless: no API key, no account,
# $0 (Jupiter docs, developers.jup.ag/docs/tokens — "answers without
# an API key for testing"; keyless tier 0.5 RPS on api.jup.ag).
#
# Verified live 9 Dec 2026 (keyless probe, no key sent):
# - ``GET /tokens/v2/search?query=JOB`` -> HTTP 200, 20 tokens
#   (the documented default — "closest matches for a name or symbol
#   (20 by default)"), first result the submitted JOB mint itself.
# - Batch mint lookup (2 mints, comma-separated) -> HTTP 200, both
#   tokens resolved with name/symbol/verification/dev/launchpad/
#   createdAt. Docs allow up to 100 mints per call.
# - Rate-limit headers present: ``x-ratelimit-remaining`` /
#   ``x-ratelimit-current`` / ``x-ratelimit-reset``.
#
# Coverage the caller must disclose: a name/symbol search returns
# the 20 closest matches by default — it is NOT a complete
# historical inventory. A query that returns exactly 20 results
# may be truncated, so the discovery record marks the Jupiter
# source capped and the combined search incomplete. The token
# object's ``createdAt`` is Jupiter's provider-reported timestamp;
# per PLAN.md §1 it is pool chronology (Jupiter's /recent orders by
# first pool creation), never attested mint chronology — it is
# recorded as ``jupiter_created_at`` and never as a mint creation
# time. ``dev`` is the token's launch (deployer) address as
# reported by Jupiter; a shared ``dev`` is a related-launch
# signal, never proof of common ownership.

TOKEN_SEARCH_PATH = "/tokens/v2/search"
# A name/symbol search returns the 20 closest matches by default;
# a result set of exactly this size may be truncated.
TOKEN_SEARCH_DEFAULT_CAP = 20
# Batch mint lookup: up to 100 comma-separated mints per call.
TOKEN_LOOKUP_MAX_MINTS = 100
# Keyless tier is 0.5 RPS: pace token searches at 2 s by default.
TOKEN_DEFAULT_MIN_INTERVAL_S = 2.0
TOKEN_DEFAULT_MAX_ATTEMPTS = 3


class JupiterTokenError(Exception):
    """A Jupiter Token API failure: the lookup is unavailable, never empty."""


@dataclass
class JupiterToken:
    """One token from the Jupiter Token API v2 search endpoint.

    Identity fields are kept verbatim from Jupiter's response:
    ``mint`` (``id``), ``name``, ``symbol``, ``icon``, ``decimals``,
    ``token_program``. Project links (``website`` / ``twitter`` /
    ``telegram``) and ``dev`` (the launch address) are the
    candidate-matching inputs. ``is_verified`` is Jupiter's
    verification level as reported (True / False / None when the
    field is absent — absence is not a verdict). ``created_at`` is
    Jupiter's provider-reported timestamp (pool chronology, never
    mint chronology). ``organic_score`` and ``audit`` are kept
    verbatim for the record. ``raw`` is the full token object, for
    the write-once evidence store.
    """

    mint: str
    name: str | None = None
    symbol: str | None = None
    icon: str | None = None
    decimals: int | None = None
    token_program: str | None = None
    website: str | None = None
    twitter: str | None = None
    telegram: str | None = None
    dev: str | None = None
    launchpad: str | None = None
    first_pool: str | None = None
    graduated_pool: str | None = None
    graduated_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    is_verified: bool | None = None
    organic_score: float | None = None
    organic_score_label: str | None = None
    audit: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "mint": self.mint,
            "name": self.name,
            "symbol": self.symbol,
            "icon": self.icon,
            "decimals": self.decimals,
            "token_program": self.token_program,
            "website": self.website,
            "twitter": self.twitter,
            "telegram": self.telegram,
            "dev": self.dev,
            "launchpad": self.launchpad,
            "first_pool": self.first_pool,
            "graduated_pool": self.graduated_pool,
            "graduated_at": self.graduated_at,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "is_verified": self.is_verified,
            "organic_score": self.organic_score,
            "organic_score_label": self.organic_score_label,
            "audit": dict(self.audit),
        }


def parse_token(body: object) -> JupiterToken:
    """Parse one Jupiter Token API token object, or raise.

    ``id`` (the mint) must be a non-empty string; every other
    field is optional — a missing field is missing data, never a
    default. ``isVerified`` is kept as True / False / None (None
    when absent: Jupiter did not state a verification level for
    this token, which is not the same as "unverified").
    """
    if not isinstance(body, dict):
        raise JupiterTokenError(
            "Jupiter token response was not a JSON object"
        )
    mint = body.get("id")
    if not isinstance(mint, str) or not mint:
        raise JupiterTokenError(
            "Jupiter token object has no usable mint (id)"
        )
    is_verified = body.get("isVerified")
    if is_verified is not None and not isinstance(is_verified, bool):
        is_verified = None
    decimals = body.get("decimals")
    if decimals is not None and not isinstance(decimals, int):
        decimals = None
    organic_score = body.get("organicScore")
    if organic_score is not None and not isinstance(
        organic_score, (int, float)
    ):
        organic_score = None
    audit = body.get("audit")
    if not isinstance(audit, dict):
        audit = {}
    return JupiterToken(
        mint=mint,
        name=body.get("name") if isinstance(body.get("name"), str) else None,
        symbol=body.get("symbol")
        if isinstance(body.get("symbol"), str) else None,
        icon=body.get("icon") if isinstance(body.get("icon"), str) else None,
        decimals=decimals,
        token_program=body.get("tokenProgram")
        if isinstance(body.get("tokenProgram"), str) else None,
        website=body.get("website")
        if isinstance(body.get("website"), str) else None,
        twitter=body.get("twitter")
        if isinstance(body.get("twitter"), str) else None,
        telegram=body.get("telegram")
        if isinstance(body.get("telegram"), str) else None,
        dev=body.get("dev") if isinstance(body.get("dev"), str) else None,
        launchpad=body.get("launchpad")
        if isinstance(body.get("launchpad"), str) else None,
        first_pool=body.get("firstPool")
        if isinstance(body.get("firstPool"), str) else None,
        graduated_pool=body.get("graduatedPool")
        if isinstance(body.get("graduatedPool"), str) else None,
        graduated_at=body.get("graduatedAt")
        if isinstance(body.get("graduatedAt"), str) else None,
        created_at=body.get("createdAt")
        if isinstance(body.get("createdAt"), str) else None,
        updated_at=body.get("updatedAt")
        if isinstance(body.get("updatedAt"), str) else None,
        is_verified=is_verified,
        organic_score=float(organic_score)
        if organic_score is not None else None,
        organic_score_label=body.get("organicScoreLabel")
        if isinstance(body.get("organicScoreLabel"), str) else None,
        audit=audit,
        raw=body,
    )


@dataclass
class JupiterTokenSearchResult:
    """One ``/tokens/v2/search`` call, parsed.

    ``tokens`` are the parsed token objects in Jupiter's returned
    order (closest matches first). ``skipped`` counts response
    items that were not usable token objects — skipped, never
    invented. ``may_be_capped`` is True when the call returned
    exactly the default 20: the search may have truncated further
    matches, so the caller records the Jupiter source as capped.
    ``raw`` is the full parsed response body, for the write-once
    evidence store.
    """

    query: str
    tokens: list[JupiterToken] = field(default_factory=list)
    skipped: int = 0
    searched_at_utc: str = ""
    raw: list = field(default_factory=list)

    @property
    def returned_count(self) -> int:
        return len(self.tokens)

    @property
    def may_be_capped(self) -> bool:
        return len(self.tokens) >= TOKEN_SEARCH_DEFAULT_CAP


class JupiterTokenClient:
    """Keyless client for the Jupiter Token API v2 search endpoint.

    ``transport`` is a test seam (the default is the live HTTPS
    transport, shared with the quote client). One search per call;
    the caller paces calls with ``min_interval_s`` (2 s default —
    the keyless tier is 0.5 RPS). Never returns an empty list as a
    "no token exists" claim: an empty result is an empty result
    (recorded as such by the caller), and a failed search raises
    :class:`JupiterTokenError` after retries — the caller records
    the failure, never a silent empty set.
    """

    def __init__(
        self,
        transport: Transport | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_S,
        min_interval_s: float = TOKEN_DEFAULT_MIN_INTERVAL_S,
        max_attempts: int = TOKEN_DEFAULT_MAX_ATTEMPTS,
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

    def _get(self, path: str) -> Any:
        """One GET with retry on 429 / 5xx / transport failure.

        Returns the parsed body on HTTP 200. 400 / 401 / 403 / 404
        are not retried. Raises :class:`JupiterTokenError` when
        the call is unavailable after retries.
        """
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            self._pace()
            try:
                status, headers, body = self._transport.request(
                    "GET", path
                )
            except TransportError as exc:
                last_error = exc
                logger.warning(
                    "Jupiter token API transport failure "
                    "(attempt %d/%d)",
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
                    "Jupiter token API HTTP %d (attempt %d/%d)",
                    status, attempt, self.max_attempts,
                )
                last_error = JupiterTokenError(
                    f"Jupiter token API HTTP {status}"
                )
                if attempt < self.max_attempts:
                    self._backoff(attempt, retry_after=retry_after)
                    continue
                break
            if status != 200:
                raise JupiterTokenError(
                    f"Jupiter token API HTTP {status}"
                )
            return body
        raise JupiterTokenError(
            "Jupiter token API unavailable after retries: "
            f"{last_error}" if last_error is not None
            else "Jupiter token API unavailable after retries"
        )

    def search(self, query: str) -> JupiterTokenSearchResult:
        """Search tokens by name, symbol, or mint.

        Returns the parsed result in Jupiter's order (closest
        matches first). An empty ``tokens`` list means Jupiter
        returned no matches for this query — recorded as such by
        the caller, never as proof no matching token exists: the
        search is relevance-ordered and capped at 20 by default.
        """
        if not isinstance(query, str) or not query.strip():
            raise JupiterTokenError(
                "Jupiter token search needs a non-empty query"
            )
        query = query.strip()
        path = (
            f"{TOKEN_SEARCH_PATH}?"
            f"{urllib.parse.urlencode({'query': query})}"
        )
        body = self._get(path)
        if not isinstance(body, list):
            raise JupiterTokenError(
                "Jupiter token search returned a non-list body"
            )
        tokens: list[JupiterToken] = []
        skipped = 0
        for item in body:
            try:
                tokens.append(parse_token(item))
            except JupiterTokenError:
                skipped += 1
                logger.warning(
                    "Jupiter token search: skipped an unusable "
                    "token object for query %s",
                    query[:32],
                )
        return JupiterTokenSearchResult(
            query=query,
            tokens=tokens,
            skipped=skipped,
            searched_at_utc=_now_iso(),
            raw=body,
        )

    def lookup(self, mints: list[str]) -> list[JupiterToken]:
        """Resolve known mints (batch, up to 100 per call).

        The same search endpoint with comma-separated mints
        returns the exact tokens for those mints (docs: "the
        exact tokens for up to 100 comma-separated mints").
        Mints Jupiter does not return are missing data — the
        caller records them unreturned, never as non-existent.
        """
        cleaned = []
        seen = set()
        for mint in mints or []:
            if isinstance(mint, str) and mint.strip() \
                    and mint.strip() not in seen:
                seen.add(mint.strip())
                cleaned.append(mint.strip())
        if not cleaned:
            raise JupiterTokenError(
                "Jupiter token lookup needs at least one mint"
            )
        if len(cleaned) > TOKEN_LOOKUP_MAX_MINTS:
            raise JupiterTokenError(
                f"Jupiter token lookup takes at most "
                f"{TOKEN_LOOKUP_MAX_MINTS} mints per call"
            )
        path = (
            f"{TOKEN_SEARCH_PATH}?"
            f"{urllib.parse.urlencode({'query': ','.join(cleaned)})}"
        )
        body = self._get(path)
        if not isinstance(body, list):
            raise JupiterTokenError(
                "Jupiter token lookup returned a non-list body"
            )
        tokens: list[JupiterToken] = []
        for item in body:
            try:
                tokens.append(parse_token(item))
            except JupiterTokenError:
                logger.warning(
                    "Jupiter token lookup: skipped an unusable "
                    "token object"
                )
        return tokens
