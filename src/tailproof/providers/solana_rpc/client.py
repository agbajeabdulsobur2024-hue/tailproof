"""Public Solana RPC client (keyless, stdlib only).

Used by Route C for exactly one call per pool: ``getTransaction`` on
the boundary transaction hash, with ``maxSupportedTransactionVersion:
1``. The version parameter is REQUIRED: versioned (v1) transactions
fail with JSON-RPC error -32015 when it is 0 or absent (verified on
the GROKTIMUS boundary transaction, 2 Dec 2026).

Endpoint: ``https://api.mainnet-beta.solana.com`` (public, no account).
No credentials exist for this client and none are ever logged.

The client also exposes ``get_mint_info`` (founder decision 4,
FD-2026-12-04-05): independent on-chain mint facts (supply,
decimals, mint/freeze authority) via ``getAccountInfo``, used when
CoinGecko cannot establish pools. It complements CoinGecko; it
does not replace it — no pool discovery or market intelligence
comes from this path.

Degraded-mode pool discovery (WS7 gap 46) adds
``get_program_accounts``: Raydium AMM V4 and PumpSwap pools are
found on-chain by program id + base-mint memcmp (see
``tailproof.providers.solana_rpc.pools``), with vault balances
read from the vault token accounts. Pool discovery from the
public RPC is the independent source when CoinGecko is
unavailable; it covers only those two programs, never claims
completeness, and never substitutes for CoinGecko market data.

The creator walk (``tailproof.identity.creator``) adds
``get_signatures_for_address`` (page a mint's history
newest-first to its earliest signature) and
``get_token_accounts_by_owner`` (the creator-holding fallback
when the creator's token account is not in the top 20). Both
are bounded per run and cost 1 Helius credit per call.
"""

from __future__ import annotations

import base64
import binascii
import gzip
import http.client
import json
import logging
import random
import struct
import time
import urllib.error
import urllib.request
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"
VERSION_UNSUPPORTED_CODE = -32015

_BASE58_ALPHABET = (
    "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
)


def base58_encode(data: bytes) -> str:
    """Encode bytes as base58 (Bitcoin alphabet)."""
    if not data:
        return ""
    leading = len(data) - len(data.lstrip(b"\x00"))
    num = int.from_bytes(data, "big")
    chars = []
    while num > 0:
        num, rem = divmod(num, 58)
        chars.append(_BASE58_ALPHABET[rem])
    return "1" * leading + "".join(reversed(chars))


def base58_decode(data: str) -> bytes:
    """Decode a base58 string (Bitcoin alphabet) to raw bytes."""
    if not data:
        return b""
    leading = len(data) - len(data.lstrip("1"))
    num = 0
    for char in data:
        digit = _BASE58_ALPHABET.find(char)
        if digit < 0:
            raise ValueError(f"not base58: {data!r}")
        num = num * 58 + digit
    raw = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    return b"\x00" * leading + raw


def parse_spl_token_account(data: bytes) -> dict:
    """Parse an SPL Token / Token-2022 token account (165 bytes).

    Layout: mint pubkey (0..32), owner pubkey (32..64), amount
    u64 LE (64..72), then delegate/state fields. Only the first
    72 bytes are read here; the account must be at least 165
    bytes (the full Token account size) so a truncated or
    non-account blob is never parsed as a balance.

    Returns ``{"mint", "owner", "amount"}`` with pubkeys base58
    and ``amount`` in raw token units. Raises ValueError when
    the data is not a token account.
    """
    if len(data) < 165:
        raise ValueError(
            f"token account data is {len(data)} bytes, expected >= 165"
        )
    return {
        "mint": base58_encode(data[0:32]),
        "owner": base58_encode(data[32:64]),
        "amount": struct.unpack_from("<Q", data, 64)[0],
    }


def parse_spl_mint_account(data: bytes) -> dict:
    """Parse an 82-byte SPL Token / Token-2022 mint account.

    Layout (first 82 bytes are identical for SPL Token and
    Token-2022; extensions, if any, follow): mint-authority
    option u32, mint authority 32 bytes, supply u64 LE, decimals
    u8, is-initialized u8, freeze-authority option u32, freeze
    authority 32 bytes.

    Returns ``{"supply": int, "decimals": int, "is_initialized":
    bool, "mint_authority": str | None, "freeze_authority":
    str | None}``. Raises ValueError when the data is not a mint
    account (too short, or an authority option that is neither
    0 nor 1).
    """
    if len(data) < 82:
        raise ValueError(
            f"mint account data is {len(data)} bytes, expected >= 82"
        )
    mint_opt = struct.unpack_from("<I", data, 0)[0]
    freeze_opt = struct.unpack_from("<I", data, 46)[0]
    if mint_opt not in (0, 1) or freeze_opt not in (0, 1):
        raise ValueError(
            "mint account authority options are not 0/1: "
            f"mint={mint_opt}, freeze={freeze_opt}"
        )
    return {
        "supply": struct.unpack_from("<Q", data, 36)[0],
        "decimals": data[44],
        "is_initialized": data[45] != 0,
        "mint_authority": (
            base58_encode(data[4:36]) if mint_opt == 1 else None
        ),
        "freeze_authority": (
            base58_encode(data[50:82]) if freeze_opt == 1 else None
        ),
    }


def resolve_account_keys(tx: dict) -> list[str]:
    """Full account table for a ``getTransaction`` result.

    ``postTokenBalances`` ``accountIndex`` values address this table,
    which is the static ``message.accountKeys`` followed by the
    addresses loaded from lookup tables: ``meta.loadedAddresses``
    ``writable`` first, then ``readonly``. A versioned transaction
    that uses an ALT has indices beyond the static keys; resolving
    against the static keys alone would return the wrong account
    (or raise out-of-range). ``accountKeys`` entries may be plain
    strings or ``{"pubkey": ...}`` dicts (``jsonParsed`` encoding).
    """
    message = (tx.get("transaction") or {}).get("message") or {}
    keys: list[str] = []
    for key in message.get("accountKeys") or []:
        keys.append(key if isinstance(key, str) else key.get("pubkey", ""))
    loaded = (tx.get("meta") or {}).get("loadedAddresses") or {}
    keys.extend(loaded.get("writable") or [])
    keys.extend(loaded.get("readonly") or [])
    return keys


class SolanaRpcError(Exception):
    """Base class for Solana RPC errors."""


class TransactionNotFoundError(SolanaRpcError):
    """``getTransaction`` returned a null result for the signature."""


class VersionUnsupportedError(SolanaRpcError):
    """The node rejected the transaction version (error -32015).

    Re-raise / fix by requesting ``maxSupportedTransactionVersion: 1``.
    """


class RpcTransportError(SolanaRpcError):
    """Network failure or unparseable RPC response. Retryable."""


class SolanaRpcClient:
    """Minimal JSON-RPC client for the public Solana endpoint."""

    def __init__(
        self,
        rpc_url: str = DEFAULT_RPC_URL,
        *,
        timeout: float = 30.0,
        max_retries: int = 5,
        backoff_base_s: float = 1.0,
        sleep: bool = True,
    ):
        # max_retries=5 (6 attempts): measured 2 Dec 2026, the public
        # endpoint drops connections in bursts (RemoteDisconnected /
        # IncompleteRead through this environment's proxy path); 3
        # retries still failed ~1 in 10 calls under load, 5 retries
        # makes a single-pool measurement reliable. Worst case adds
        # ~31 s of backoff to one call.
        self.rpc_url = rpc_url
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self._sleep_enabled = sleep
        self.calls_made = 0

    def _sleep(self, seconds: float) -> None:
        if self._sleep_enabled and seconds > 0:
            time.sleep(seconds)

    def call(self, method: str, params: list) -> Any:
        """One JSON-RPC call with retry on transport failures."""
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        ).encode()
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self.calls_made += 1
            req = urllib.request.Request(
                self.rpc_url, data=payload,
                headers={"Content-Type": "application/json",
                         # gzip: measured 2 Dec 2026 — without it, large
                         # getTransaction responses (~13 KB) were cut
                         # mid-read (IncompleteRead) on ~5/6 attempts
                         # through this environment's proxy path; with
                         # gzip the same call succeeded 5/6 times. The
                         # server may still answer identity; both are
                         # handled below.
                         "Accept-Encoding": "gzip"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    headers = getattr(resp, "headers", None) or {}
                    if headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    env = json.loads(raw.decode())
            except (urllib.error.URLError, TimeoutError, OSError,
                    http.client.HTTPException) as err:
                # http.client.HTTPException covers IncompleteRead (a large
                # response cut mid-read, e.g. a 465-signature
                # getSignaturesForAddress page) and RemoteDisconnected:
                # transient transport failures, retryable like URLError.
                last_error = RpcTransportError(f"RPC {method} failed: {err}")
                if attempt == self.max_retries:
                    raise last_error from err
                self._sleep(self.backoff_base_s * (2 ** attempt)
                            + random.uniform(0, 0.5))
                continue
            except json.JSONDecodeError as err:
                raise RpcTransportError(
                    f"RPC {method} returned unparseable JSON"
                ) from err
            if "error" in env and env["error"] is not None:
                error = env["error"]
                code = error.get("code")
                message = error.get("message", "")
                if code == VERSION_UNSUPPORTED_CODE:
                    raise VersionUnsupportedError(
                        f"RPC {method} error {code}: {message}. "
                        "Retry with maxSupportedTransactionVersion: 1."
                    )
                raise SolanaRpcError(f"RPC {method} error {code}: {message}")
            return env.get("result")
        raise last_error or SolanaRpcError("RPC call failed without an error")

    def get_transaction(
        self, signature: str, *, max_supported_transaction_version: int = 1
    ) -> dict:
        """``getTransaction`` with full token balances.

        ``encoding: "jsonParsed"`` and ``maxSupportedTransactionVersion:
        1`` are required for Route C: the vault balances come from
        ``meta.postTokenBalances``. Raises
        :class:`TransactionNotFoundError` when the result is null
        (missing data — recorded as missing, never as zero).
        """
        result = self.call("getTransaction", [
            signature,
            {
                "encoding": "jsonParsed",
                "maxSupportedTransactionVersion": max_supported_transaction_version,
            },
        ])
        if result is None:
            raise TransactionNotFoundError(
                f"getTransaction returned null for signature {signature}"
            )
        if not isinstance(result, dict):
            raise SolanaRpcError(
                f"getTransaction returned non-object for {signature}"
            )
        logger.info("getTransaction ok signature=%s slot=%s",
                    signature[:12], result.get("slot"))
        return result

    def get_signatures_for_address(
        self, address: str, *, limit: int = 1000,
        before: str | None = None, until: str | None = None,
    ) -> list:
        """``getSignaturesForAddress`` for one address, newest-first.

        Returns the raw ``result`` list (``{"signature", "slot",
        "blockTime", "err", ...}`` items, newest first) or ``[]``
        when the address has no signatures in the requested range.
        ``limit`` is capped at 1000 by the RPC (the maximum page);
        ``before`` pages backwards from a signature (exclusive),
        ``until`` stops at a signature (exclusive). Transport/RPC
        errors propagate — the caller records the failure, never a
        silent empty list. Used by the creator walk
        (``tailproof.identity.creator``): one call costs 1 credit
        on the Helius free tier (1,000,000/month), so callers page
        under a per-run budget and resume from a checkpoint.
        """
        params: dict = {"limit": limit}
        if before is not None:
            params["before"] = before
        if until is not None:
            params["until"] = until
        result = self.call("getSignaturesForAddress", [address, params])
        if result is None:
            return []
        if not isinstance(result, list):
            raise SolanaRpcError(
                "getSignaturesForAddress returned a non-list result"
            )
        return result

    def get_token_accounts_by_owner(
        self, owner: str, mint: str
    ) -> dict | None:
        """``getTokenAccountsByOwner`` for one wallet + mint.

        Returns ``{"slot": int | None, "accounts": [...]}`` where
        each account is ``{"address", "amount", "decimals",
        "ui_amount"}`` with ``amount`` in raw token units — the
        wallet's token accounts for this mint only (the RPC
        filters by mint). ``accounts`` is empty when the wallet
        holds no accounts for the mint — an empty list is a real
        answer (zero accounts), never an error. Returns None when
        the RPC returns a null result. Transport failures retry
        through :meth:`call`; RPC errors propagate, and the caller
        records the failure. Used as the creator-holding fallback
        when the creator's token account is not in the top 20:
        one call, 1 Helius credit.
        """
        result = self.call("getTokenAccountsByOwner", [
            owner,
            {"mint": mint},
            {"encoding": "jsonParsed"},
        ])
        if result is None:
            return None
        if not isinstance(result, dict):
            raise SolanaRpcError(
                "getTokenAccountsByOwner returned a non-object result"
            )
        value = result.get("value")
        if value is None:
            return None
        if not isinstance(value, list):
            raise SolanaRpcError(
                "getTokenAccountsByOwner returned a non-list value"
            )
        accounts: list[dict] = []
        for entry in value:
            if not isinstance(entry, dict):
                continue
            address = entry.get("pubkey")
            info = ((entry.get("account") or {}).get("data") or {}).get(
                "parsed", {}
            ).get("info", {})
            token_amount = info.get("tokenAmount") or {}
            if not isinstance(address, str) or not address:
                continue
            try:
                amount = int(token_amount["amount"])
            except (KeyError, TypeError, ValueError):
                continue
            accounts.append({
                "address": address,
                "amount": amount,
                "decimals": token_amount.get("decimals"),
                "ui_amount": token_amount.get("uiAmountString"),
            })
        context = result.get("context")
        slot = (
            context.get("slot")
            if isinstance(context, dict) else None
        )
        return {"slot": slot, "accounts": accounts}

    def get_program_accounts(
        self, program_id: str, filters: list | None = None
    ) -> list:
        """``getProgramAccounts`` for one program id.

        Returns the raw ``result`` list (``{"pubkey", "account"}``
        items) or ``[]`` when the program owns no matching
        account. ``filters`` are passed through verbatim
        (``dataSize`` / ``memcmp``). Transport/RPC errors
        propagate — the caller records the failure per program.
        Used by degraded-mode pool discovery (WS7 gap 46): the
        public endpoint rate-limits this method, so callers must
        treat a failure as "pool discovery for this program is
        UNKNOWN", never as "no pools exist".
        """
        params: list = [program_id]
        if filters:
            params.append({"encoding": "base64", "filters": filters})
        else:
            params.append({"encoding": "base64"})
        result = self.call("getProgramAccounts", params)
        if result is None:
            return []
        if not isinstance(result, list):
            raise SolanaRpcError(
                "getProgramAccounts returned a non-list result"
            )
        return result

    def get_multiple_accounts(self, addresses: list[str]) -> list:
        """``getMultipleAccounts`` for up to 100 addresses, base64.

        Returns the ``value`` list positionally aligned with the
        requested addresses: each entry is an account dict
        (``data``, ``owner``, ``lamports``, ...) or None when no
        account exists at that address. A null account is a real
        answer (no account), never an error — a pool PDA must
        exist on-chain, so a null cannot hide a pool. The result
        must be a list of the same length as ``addresses``;
        anything else raises :class:`SolanaRpcError` (a
        misaligned result must never be read as owners). Transport
        failures retry through :meth:`call`; RPC errors propagate,
        and the caller records the failure. Used by the owner scan
        (``tailproof.identity.owner_scan``): one call per 100
        census owners, 1 Helius credit each.
        """
        result = self.call("getMultipleAccounts", [
            list(addresses), {"encoding": "base64"},
        ])
        if result is None:
            raise SolanaRpcError(
                "getMultipleAccounts returned a null result"
            )
        if not isinstance(result, dict):
            raise SolanaRpcError(
                "getMultipleAccounts returned a non-object result"
            )
        value = result.get("value")
        if value is None:
            raise SolanaRpcError(
                "getMultipleAccounts returned a null value"
            )
        if not isinstance(value, list):
            raise SolanaRpcError(
                "getMultipleAccounts returned a non-list value"
            )
        if len(value) != len(addresses):
            raise SolanaRpcError(
                "getMultipleAccounts returned "
                f"{len(value)} accounts for {len(addresses)} "
                "requested addresses"
            )
        return value

    def get_account_info(self, address: str) -> dict | None:
        """``getAccountInfo`` with base64 data, or None.

        Returns the account object (``data``, ``owner``,
        ``lamports``, ...) or None when the account does not exist.
        Transport/RPC errors propagate — the caller decides how a
        failed lookup is recorded.
        """
        result = self.call("getAccountInfo", [
            address, {"encoding": "base64"},
        ])
        if not isinstance(result, dict):
            return None
        value = result.get("value")
        return value if isinstance(value, dict) else None

    def get_token_largest_accounts(self, mint: str) -> dict | None:
        """``getTokenLargestAccounts`` for a mint (Route 1).

        Returns ``{"slot": int | None, "accounts": [...]}`` where
        each account is ``{"address", "amount", "decimals",
        "ui_amount"}`` with ``amount`` in raw token units
        (parsed from the RPC's string form; entries without an
        address or a parseable amount are skipped, never
        invented). The list is the 20 largest token accounts
        at the returned slot — a current snapshot, not a holder
        count and not a historical claim. Returns None when the
        RPC returns a null result. Transport failures retry
        through :meth:`call`; RPC errors propagate, and the
        caller records the failure (largest accounts UNKNOWN,
        never a crash).
        """
        result = self.call("getTokenLargestAccounts", [
            mint, {"commitment": "confirmed"},
        ])
        if result is None:
            return None
        if not isinstance(result, dict):
            raise SolanaRpcError(
                "getTokenLargestAccounts returned a non-object result"
            )
        value = result.get("value")
        if value is None:
            return None
        if not isinstance(value, list):
            raise SolanaRpcError(
                "getTokenLargestAccounts returned a non-list value"
            )
        accounts: list[dict] = []
        for entry in value:
            if not isinstance(entry, dict):
                continue
            address = entry.get("address")
            if not isinstance(address, str) or not address:
                continue
            try:
                amount = int(entry.get("amount"))
            except (TypeError, ValueError):
                continue
            accounts.append({
                "address": address,
                "amount": amount,
                "decimals": entry.get("decimals"),
                "ui_amount": entry.get("uiAmount"),
            })
        context = result.get("context")
        slot = (
            context.get("slot")
            if isinstance(context, dict) else None
        )
        return {"slot": slot, "accounts": accounts}

    def get_token_account_balance(self, address: str) -> dict | None:
        """``getTokenAccountBalance`` for one token account (Route 2).

        Returns ``{"slot": int | None, "amount": int, "decimals":
        int, "ui_amount": str}`` where ``amount`` is the raw
        balance in base units and ``decimals`` is read from the
        account itself — decimals are never hardcoded. ``ui_amount``
        is the exact decimal string derived from those two values
        (``amount / 10**decimals``), not the RPC's float
        ``uiAmount``, so no precision is lost to float rounding.
        Returns None when the RPC returns a null result. Transport
        failures retry through :meth:`call`; RPC errors and
        unparseable values propagate, and the caller records the
        failure (current liquidity UNKNOWN, never a partial or
        invented figure).
        """
        result = self.call("getTokenAccountBalance", [
            address, {"commitment": "confirmed"},
        ])
        if result is None:
            return None
        if not isinstance(result, dict):
            raise SolanaRpcError(
                "getTokenAccountBalance returned a non-object result"
            )
        value = result.get("value")
        if value is None:
            return None
        if not isinstance(value, dict):
            raise SolanaRpcError(
                "getTokenAccountBalance returned a non-object value"
            )
        try:
            amount = int(value["amount"])
            decimals = int(value["decimals"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SolanaRpcError(
                "getTokenAccountBalance returned an unparseable "
                f"value for {address}"
            ) from exc
        if amount < 0 or decimals < 0:
            raise SolanaRpcError(
                "getTokenAccountBalance returned a negative "
                f"amount/decimals for {address}"
            )
        context = result.get("context")
        slot = (
            context.get("slot")
            if isinstance(context, dict) else None
        )
        # Exact decimal string from raw + decimals, with trailing
        # zeros stripped (``500.000000000`` reads as ``500``) —
        # never the RPC's float ``uiAmount``.
        ui_amount = Decimal(amount).scaleb(-decimals)
        ui_text = (
            format(ui_amount.normalize(), "f")
            if ui_amount != 0 else "0"
        )
        return {
            "slot": slot,
            "amount": amount,
            "decimals": decimals,
            "ui_amount": ui_text,
        }

    def get_mint_info(self, address: str) -> dict | None:
        """SPL Token / Token-2022 mint facts for an address, or None.

        Returns ``{"supply", "decimals", "is_initialized",
        "mint_authority", "freeze_authority", "account_owner"}``.
        None when the account does not exist, is not a mint
        account, or its data cannot be parsed — missing data is
        never a zero or a fabricated authority. RPC errors
        propagate; the caller records the failure.
        """
        account = self.get_account_info(address)
        if account is None:
            return None
        data = account.get("data")
        if not isinstance(data, list) or not data:
            return None
        raw_b64 = data[0]
        if not isinstance(raw_b64, str):
            return None
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except (ValueError, binascii.Error):
            return None
        try:
            parsed = parse_spl_mint_account(raw)
        except ValueError:
            return None
        parsed["account_owner"] = account.get("owner")
        return parsed
