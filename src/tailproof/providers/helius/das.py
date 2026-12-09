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
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "DAS_CREDITS_PER_CALL",
    "DasAsset",
    "HeliusDasClient",
    "HeliusDasError",
    "HeliusDasTransportError",
    "parse_asset",
]

DEFAULT_PAGE_LIMIT = 1000
# DAS credit cost basis (Helius docs, DAS API: "All DAS methods cost
# 10 credits per request"; free plan 1,000,000 credits/month, no
# card; DAS 2 req/s on the free plan). The client counts calls
# (``calls_made``); the caller multiplies by this constant and
# records the spend per investigation — the 80%-of-allowance pause
# rule (PLAN.md §10 decision 3) is enforced against recorded
# spend, because no Helius endpoint exposes the remaining balance.
DAS_CREDITS_PER_CALL = 10
# getAssetBatch takes up to 1,000 asset ids per call (Helius docs).
DAS_BATCH_MAX_IDS = 1000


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

    def get_asset(self, mint: str) -> dict:
        """``getAsset`` for one mint (D-19A metadata).

        Returns the raw ``result`` object (``content`` /
        ``creators`` / ``authorities`` / ``mutable`` / ``interface``
        / ``token_info``). One call = 10 credits (see
        ``DAS_CREDITS_PER_CALL``). Transport/RPC errors propagate
        — the caller records the failure, never a silent empty
        asset. Verified live 9 Dec 2026 on the registered
        connector (JOB: name/symbol/description/json_uri/links
        returned; creators [] for a pump.fun token).
        """
        if not isinstance(mint, str) or not mint.strip():
            raise ValueError("mint address is empty; a mint address is required")
        result = self.call("getAsset", {"id": mint.strip()})
        if result is None:
            raise HeliusDasError("getAsset returned a null result")
        if not isinstance(result, dict):
            raise HeliusDasError("getAsset returned a non-object result")
        return result

    def get_asset_batch(self, mints: list[str]) -> list[dict]:
        """``getAssetBatch`` for up to 1,000 mints in one call.

        One call = 10 credits whatever the batch size (Helius
        docs) — this is how D-19A enriches a whole candidate set
        for the cost of one call. Returns the raw ``result`` list
        (one asset object per returned mint, in no guaranteed
        order — the caller matches by ``id``). Mints Helius does
        not return are missing data — the caller records them
        unreturned, never as non-existent. Verified live 9 Dec
        2026 (JOB + CLuL5fpf in one call, both returned).
        """
        cleaned: list[str] = []
        seen: set[str] = set()
        for mint in mints or []:
            if isinstance(mint, str) and mint.strip() \
                    and mint.strip() not in seen:
                seen.add(mint.strip())
                cleaned.append(mint.strip())
        if not cleaned:
            raise ValueError(
                "getAssetBatch needs at least one mint address"
            )
        if len(cleaned) > DAS_BATCH_MAX_IDS:
            raise ValueError(
                f"getAssetBatch takes at most {DAS_BATCH_MAX_IDS} mints "
                "per call"
            )
        result = self.call("getAssetBatch", {"ids": cleaned})
        if result is None:
            raise HeliusDasError("getAssetBatch returned a null result")
        if not isinstance(result, list):
            raise HeliusDasError(
                "getAssetBatch returned a non-list result"
            )
        return result


@dataclass
class DasAsset:
    """One token's Metaplex metadata from Helius DAS ``getAsset``.

    Identity fields are kept verbatim from the DAS response:
    ``mint`` (``id``), ``name`` / ``symbol`` / ``description``
    (``content.metadata``), ``json_uri`` (``content.json_uri``),
    ``image_uri`` and ``website`` (``content.links``), ``creators``
    (each ``{address, verified}`` — Metaplex verified creators;
    an empty list means DAS reports no creators for this mint,
    which for pump.fun tokens is the observed shape, not proof
    of no creator), ``authorities`` (``{address, scopes}``),
    ``mutable``, ``interface`` (``FungibleToken`` for SPL /
    Token-2022 mints), ``token_program``. ``raw`` is the full
    asset object, for the write-once evidence store.
    """

    mint: str
    name: str | None = None
    symbol: str | None = None
    description: str | None = None
    json_uri: str | None = None
    image_uri: str | None = None
    website: str | None = None
    creators: list[dict] = field(default_factory=list)
    authorities: list[dict] = field(default_factory=list)
    mutable: bool | None = None
    interface: str | None = None
    token_program: str | None = None
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "mint": self.mint,
            "name": self.name,
            "symbol": self.symbol,
            "description": self.description,
            "json_uri": self.json_uri,
            "image_uri": self.image_uri,
            "website": self.website,
            "creators": [dict(c) for c in self.creators],
            "authorities": [dict(a) for a in self.authorities],
            "mutable": self.mutable,
            "interface": self.interface,
            "token_program": self.token_program,
        }


def parse_asset(result: object) -> DasAsset:
    """Parse one DAS ``getAsset`` result object, or raise.

    ``id`` (the mint) must be a non-empty string; every other
    field is optional — a missing field is missing data, never a
    default. Creator entries keep only ``address`` + ``verified``
    (both as returned); authority entries keep ``address`` +
    ``scopes``.
    """
    if not isinstance(result, dict):
        raise HeliusDasError("DAS asset result was not a JSON object")
    mint = result.get("id")
    if not isinstance(mint, str) or not mint:
        raise HeliusDasError("DAS asset result has no usable mint (id)")
    content = result.get("content")
    if not isinstance(content, dict):
        content = {}
    metadata = content.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    links = content.get("links")
    if not isinstance(links, dict):
        links = {}
    creators: list[dict] = []
    for entry in result.get("creators") or []:
        if not isinstance(entry, dict):
            continue
        address = entry.get("address")
        if not isinstance(address, str) or not address:
            continue
        creators.append({
            "address": address,
            "verified": entry.get("verified")
            if isinstance(entry.get("verified"), bool) else None,
        })
    authorities: list[dict] = []
    for entry in result.get("authorities") or []:
        if not isinstance(entry, dict):
            continue
        address = entry.get("address")
        if not isinstance(address, str) or not address:
            continue
        scopes = entry.get("scopes")
        authorities.append({
            "address": address,
            "scopes": list(scopes)
            if isinstance(scopes, list) else None,
        })
    token_info = result.get("token_info")
    if not isinstance(token_info, dict):
        token_info = {}
    mutable = result.get("mutable")
    if mutable is not None and not isinstance(mutable, bool):
        mutable = None
    return DasAsset(
        mint=mint,
        name=metadata.get("name")
        if isinstance(metadata.get("name"), str) else None,
        symbol=metadata.get("symbol")
        if isinstance(metadata.get("symbol"), str) else None,
        description=metadata.get("description")
        if isinstance(metadata.get("description"), str) else None,
        json_uri=content.get("json_uri")
        if isinstance(content.get("json_uri"), str) else None,
        image_uri=links.get("image")
        if isinstance(links.get("image"), str) else None,
        website=links.get("external_url")
        if isinstance(links.get("external_url"), str) else None,
        creators=creators,
        authorities=authorities,
        mutable=mutable,
        interface=result.get("interface")
        if isinstance(result.get("interface"), str) else None,
        token_program=token_info.get("token_program")
        if isinstance(token_info.get("token_program"), str) else None,
        raw=result,
    )
