"""Public Solana RPC client (keyless, stdlib only).

Used by Route C for exactly one call per pool: ``getTransaction`` on
the boundary transaction hash, with ``maxSupportedTransactionVersion:
1``. The version parameter is REQUIRED: versioned (v1) transactions
fail with JSON-RPC error -32015 when it is 0 or absent (verified on
the GROKTIMUS boundary transaction, 2 Dec 2026).

Endpoint: ``https://api.mainnet-beta.solana.com`` (public, no account).
No credentials exist for this client and none are ever logged.
"""

from __future__ import annotations

import json
import logging
import random
import time
import urllib.error
import urllib.request
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"
VERSION_UNSUPPORTED_CODE = -32015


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
        max_retries: int = 3,
        backoff_base_s: float = 1.0,
        sleep: bool = True,
    ):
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
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    env = json.loads(resp.read().decode())
            except (urllib.error.URLError, TimeoutError, OSError) as err:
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
