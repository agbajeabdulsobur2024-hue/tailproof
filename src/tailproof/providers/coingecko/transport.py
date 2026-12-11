"""Transports for the CoinGecko Pro API.

Two transports, one interface — ``request(method, path)`` returns
``(status, headers, body)`` where ``body`` is the parsed JSON (or raw
text when the payload is not JSON):

- :class:`UrllibTransport`: direct HTTPS to ``pro-api.coingecko.com``
  with the key from the ``COINGECKO_API_KEY`` environment variable
  (standalone use outside Muse). The key is held in memory only and
  never logged.
- :class:`HelperTransport`: shells out to the existing registered
  helper (``custom.coingecko/bin/coingecko.py``). The key reaches the
  request through the surrogate mechanism; it never appears in this
  code, in the subprocess arguments, or in logs. This is the default
  inside this workspace.

Both transports refuse redirects (the helper does so itself; the
urllib transport installs a no-redirect opener).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any, Protocol

from pathlib import Path

from .errors import TransportError, TransportUnavailableError

BASE_URL = "https://pro-api.coingecko.com/api/v3"
HELPER_PATH = (
    "/home/hatch/workspace/custom-connectors/custom.coingecko/bin/coingecko.py"
)


class Transport(Protocol):
    """Minimal interface the client needs from any transport."""

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        """Perform one HTTP request; return (status, headers, parsed body)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # noqa: D102 - redirect refused
        raise RuntimeError("redirect refused, verify the endpoint")


class UrllibTransport:
    """Direct HTTPS transport using a key from the environment.

    The key is read once from ``COINGECKO_API_KEY`` at construction.
    It is sent only in the ``x-cg-pro-api-key`` header to the registered
    host, and is never written to any log or error message.
    """

    def __init__(self, api_key: str | None = None, timeout: float = 30.0):
        key = api_key if api_key is not None else os.environ.get("COINGECKO_API_KEY")
        # Blank/whitespace counts as absent at this edge too, not
        # only in build_client/config: a blank key sent as a header
        # can only fail, and must degrade as not-configured.
        key = key.strip() if isinstance(key, str) else key
        if not key:
            raise TransportUnavailableError(
                "no CoinGecko API key: set COINGECKO_API_KEY or use "
                "HelperTransport (registered custom.coingecko connection)"
            )
        self._api_key = key
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        req = urllib.request.Request(BASE_URL + path, method=method)
        req.add_header("accept", "application/json")
        req.add_header("x-cg-pro-api-key", self._api_key)
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, dict(resp.headers), _parse(resp.read())
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), _parse(err.read())
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise TransportError(f"network failure calling {path}: {err}") from err


class UnavailableTransport:
    """Transport that always fails as not-configured.

    Used by ``build_client(use_helper=False)`` when no key is
    configured: construction of the client succeeds and the first
    request raises :class:`TransportUnavailableError` through the
    client's normal attempt path, so the attempt is accounted
    exactly like the missing-helper path (one record, distinct
    ``transport_unavailable`` kind) instead of vanishing at
    construction with no record. Direct ``UrllibTransport``
    construction still rejects a missing/blank key immediately.
    """

    def __init__(self, reason: str):
        self._reason = reason

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        raise TransportUnavailableError(self._reason)


class HelperTransport:
    """Transport via the registered ``custom.coingecko`` helper subprocess.

    The helper prints a JSON envelope ``{"status": int, "body": ...}``
    and always exits 0 unless the request cannot be made at all. The
    key never appears in the argv (only method + path are passed).
    """

    def __init__(self, helper_path: str = HELPER_PATH, timeout: float = 120.0):
        self.helper_path = helper_path
        self.timeout = timeout

    def request(self, method: str, path: str) -> tuple[int, dict, Any]:
        # Key-absent degradation (11 Dec 2026): with no
        # COINGECKO_API_KEY the client selects this transport, but
        # the helper script only exists inside the Muse workspace
        # — on Railway the path is absent. That is a permanent
        # configuration state, not a transient failure: fail fast
        # with a non-retryable error instead of spawning a doomed
        # subprocess per attempt and letting the client's retry
        # backoff (~32 s over 6 attempts) block /health past every
        # healthcheck timeout.
        if not Path(self.helper_path).is_file():
            raise TransportUnavailableError(
                "CoinGecko helper not available on this host "
                f"({self.helper_path} does not exist) and no "
                "COINGECKO_API_KEY is configured"
            )
        try:
            proc = subprocess.run(
                [sys.executable, self.helper_path, method, path],
                capture_output=True, text=True, timeout=self.timeout,
            )
        except subprocess.TimeoutExpired as err:
            raise TransportError(f"helper subprocess failed for {path}: {err}") from err
        except (FileNotFoundError, PermissionError) as err:
            # Permanent spawn failure (interpreter/helper missing
            # or not executable): retrying cannot fix it.
            raise TransportUnavailableError(
                f"helper subprocess could not start for {path}: {err}"
            ) from err
        except OSError as err:
            # Transient spawn failure (EAGAIN, ENOMEM, ...): the
            # host is momentarily unable to fork/exec. Retryable
            # transport failure, not a configuration state.
            raise TransportError(
                f"helper subprocess could not start for {path}: {err}"
            ) from err
        try:
            env = json.loads(proc.stdout)
        except json.JSONDecodeError as err:
            raise TransportError(
                f"helper returned unparseable output for {path}: "
                f"{proc.stdout[:200]!r} stderr={proc.stderr[:200]!r}"
            ) from err
        status = env.get("status")
        if status is None:
            raise TransportError(
                f"helper returned no status for {path}: {str(env)[:200]}"
            )
        return int(status), {}, env.get("body")


def _parse(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return raw.decode("utf-8", "replace")
