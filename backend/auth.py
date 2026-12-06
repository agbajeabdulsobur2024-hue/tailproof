"""WS6 — authentication, tenant isolation and per-tenant limits
(agent spec §13.4/§14, governing spec §9/§10, founder decision 6,
FD-2026-12-04-05).

Decision 6 requires authenticated, tenant-isolated access for the
public API and MCP: authenticated principals with explicit
ownership, authorisation on every read and write, no cross-tenant
access, no globally listable investigations, per-user/per-tenant
rate and resource limits, the same model for API and MCP, and
default deny when identity or ownership cannot be established.
Public exposure stays gated: nothing is exposed until the
authentication mechanism, tenant boundaries and authorisation
tests are implemented and verified — and any unresolved
authentication-*provider* choice goes back to the founder rather
than being invented here.

What this module is — and is not:

- It IS the mechanism: bearer-token principals bound to a tenant,
  owner checks on every public operation, per-tenant creation
  limits, and a master ``public_api_enabled`` switch that keeps
  every public route and every MCP tool denied until it is
  explicitly turned on. Keys are configured from the environment
  (``TAILPROOF_API_KEYS``, ``tenant_id:secret`` pairs, comma
  separated) — the same env-only secret pattern as every other
  credential in this repo. Secret values are never logged, never
  returned, and compared in constant time.
- It is NOT a provider choice. No external identity provider,
  OAuth flow, or managed user directory is selected here: whether
  keys stay env-configured, move to a managed provider, or are
  replaced by per-user login is the unresolved provider choice
  that WS6 sends back to the founder (see
  ``docs/WS6_INTERFACE_INTEGRATION_2026-12-05.md``). Until the
  founder approves a provider AND enables the switch, the public
  surface stays denied by default — the mechanism is implemented
  and verified, exposure is not.

Tenant model: a principal carries ``tenant_id``; every public
task, investigation, subscription and event is owned by exactly
one tenant, and the owner stored on the record IS the tenant id
(``owner == tenant_id``), so the same owner string is enforced by
the WS1 task service, the WS3 memory service and the WS5 monitor
service without a second ownership mapping. API and MCP share
this module, so the same principal, the same owner checks and
the same limits apply on both surfaces.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from dataclasses import dataclass


# Per-tenant creation limits (spec §14: per-user limits). Defaults
# are mechanism choices, documented here so the founder can tune
# them: a tenant may start at most this many agent tasks per hour
# and own at most this many monitoring subscriptions. The WS5
# per-owner subscription cap (20) is enforced again by the monitor
# service itself; the value here matches it.
MAX_TASKS_PER_TENANT_PER_HOUR = 20
MAX_SUBSCRIPTIONS_PER_TENANT = 20
_RATE_WINDOW_S = 3600


@dataclass(frozen=True)
class Principal:
    """An authenticated caller: a tenant, never a bare user.

    ``key_id`` names the credential that authenticated the call
    (for audit logs); it is never a secret and never the token
    itself. ``tenant_id`` is the ownership scope: every record
    this principal creates or reads must carry
    ``owner == tenant_id``.
    """

    tenant_id: str
    key_id: str


class AuthError(RuntimeError):
    """Authentication/authorisation failure (default deny).

    ``status`` is the HTTP status the public surface maps it to:
    401 when no usable credential was presented, 403 when the
    credential is valid but the caller may not do this (public
    surface disabled or foreign record), and 429 when a per-tenant
    rate limit is exceeded.
    """

    def __init__(self, message: str, *, status: int = 401) -> None:
        super().__init__(message)
        self.status = status


def parse_api_keys(raw: str | None) -> dict[str, str]:
    """Parse ``TAILPROOF_API_KEYS`` into ``{tenant_id: secret}``.

    Entries are ``tenant_id:secret`` pairs, comma separated.
    Whitespace is stripped; empty entries are ignored; a malformed
    entry (no ``:`` or an empty side) raises ValueError so a
    misconfigured deploy fails loudly at config load instead of
    silently running with no usable keys. Secrets are held in
    memory only, never logged.

    Split is on the LAST ``:`` (``rpartition``), so tenant ids may
    contain ``:`` — notably OIDC tenant ids, which are
    ``oidc:{host}:{sub}`` (three segments). The env format is
    unchanged: the secret is the final segment.

    Secrets must NOT contain ``:``. A ``:`` in a secret is
    undetectable from the string alone — the tenant silently
    absorbs part of the secret, creating a phantom tenant and
    leaving the intended tenant keyless (a silent identity
    mis-mapping in the ownership path). So a colon-bearing tenant
    that is not a well-formed ``oidc:{host}:{sub}`` raises
    ValueError here, at config load, per this module's fail-loud
    rule. Consequence: a future tenant-id format containing ``:``
    must add its shape to this parser; until then it fails loudly
    at startup, never silently mis-maps.
    """
    keys: dict[str, str] = {}
    if not raw:
        return keys
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        tenant_id, sep, secret = entry.rpartition(":")
        if not sep or not tenant_id.strip() or not secret.strip():
            raise ValueError(
                "TAILPROOF_API_KEYS entries must be "
                "'tenant_id:secret' pairs"
            )
        tenant_id = tenant_id.strip()
        secret = secret.strip()
        if ":" in tenant_id and not _is_oidc_tenant_id(tenant_id):
            raise ValueError(
                "TAILPROOF_API_KEYS: secrets must not contain ':'; "
                "a tenant id containing ':' must be a well-formed "
                f"OIDC tenant id 'oidc:{{host}}:{{sub}}', got "
                f"{tenant_id!r}"
            )
        keys[tenant_id] = secret
    return keys


def _is_oidc_tenant_id(tenant_id: str) -> bool:
    """True when ``tenant_id`` is a well-formed OIDC tenant id.

    Exactly three ``:``-separated segments, ``oidc:{host}:{sub}``,
    with host and sub non-empty. This is the only colon-bearing
    tenant-id shape in the system (``backend/oidc.py`` builds
    tenant ids as ``oidc:{host}:{sub}``; an Auth0 host carries no
    ``:`` and a sub such as ``auth0|...`` carries none either).
    """
    parts = tenant_id.split(":")
    return (
        len(parts) == 3
        and parts[0] == "oidc"
        and bool(parts[1])
        and bool(parts[2])
    )


def load_api_keys_from_env(env: dict | None = None) -> dict[str, str]:
    """Read the configured API keys from the environment."""
    source = env if env is not None else os.environ
    return parse_api_keys(source.get("TAILPROOF_API_KEYS"))


class ApiKeyAuthenticator:
    """Bearer-token authentication against configured keys.

    ``authenticate(token)`` returns the :class:`Principal` for a
    presented secret, or ``None`` — callers treat ``None`` as
    "unauthenticated" and deny. Comparison is constant-time over
    a SHA-256 digest of the presented token against each stored
    digest, so neither timing nor the stored secret leaks which
    key (if any) matched. With no keys configured, nothing
    authenticates: default deny.
    """

    def __init__(self, keys: dict[str, str] | None = None) -> None:
        self._digests: dict[str, bytes] = {}
        for tenant_id, secret in dict(keys or {}).items():
            # The key id is a stable, non-secret label for audit
            # logs: tenant + first 8 hex chars of the digest.
            digest = hashlib.sha256(secret.encode("utf-8")).digest()
            self._digests[tenant_id] = digest

    @property
    def configured(self) -> bool:
        """True when at least one key is configured."""
        return bool(self._digests)

    def key_id(self, tenant_id: str) -> str:
        digest = self._digests[tenant_id]
        return f"{tenant_id}:{digest.hex()[:8]}"

    def authenticate(self, token: str | None) -> Principal | None:
        """Authenticate a presented bearer token, or None."""
        if not token or not self._digests:
            return None
        presented = hashlib.sha256(token.encode("utf-8")).digest()
        for tenant_id, digest in self._digests.items():
            if hmac.compare_digest(presented, digest):
                return Principal(
                    tenant_id=tenant_id,
                    key_id=self.key_id(tenant_id),
                )
        return None


def bearer_token(authorization: str | None) -> str | None:
    """Extract the token from an ``Authorization: Bearer <token>``
    header, or None when the header is absent or not a bearer
    token. The token value is never logged by this module."""
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def require_principal(
    authenticator: ApiKeyAuthenticator,
    authorization: str | None,
    *,
    public_api_enabled: bool,
) -> Principal:
    """Authenticate a public-surface request, or raise AuthError.

    Order matters for the gate (decision 6): the public surface
    must be explicitly enabled first — a disabled surface denies
    even a valid key, so a configured key alone can never expose
    anything. Then a missing/invalid credential is 401.
    """
    if not public_api_enabled:
        raise AuthError(
            "The public API is not enabled on this deployment.",
            status=403,
        )
    principal = authenticator.authenticate(
        bearer_token(authorization)
    )
    if principal is None:
        raise AuthError(
            "Authentication is required: present a valid "
            "Authorization: Bearer token.",
            status=401,
        )
    return principal


def resolve_session_principal(store, session_id: str | None) -> Principal | None:
    """Resolve an authenticated OIDC web session to a principal.

    The session record is server-side state: ``tenant_id`` is set
    on it only by the OIDC callback (``backend/main.py``) after
    full ID-token validation — signature against the JWKS, iss,
    aud, exp, nonce, plus the PKCE/state checks. A session
    without a tenant is anonymous; an unknown session id is
    anonymous too. Either way this returns None and the caller
    denies — a session id presented on its own is never trusted,
    and the session id itself never appears in the principal
    (``key_id`` is the non-secret audit label ``session:<tenant>``,
    never the session id or any token value).

    The caller must additionally require OIDC to be fully
    configured (see ``BackendConfig.oidc_configured``): a session
    recorded while OIDC was configured must stop authenticating
    once the OIDC configuration (including the client secret)
    is removed.
    """
    if not session_id:
        return None
    session = store.get_session(session_id)
    if session is None:
        return None
    tenant_id = session.get("tenant_id")
    if not tenant_id:
        return None
    return Principal(
        tenant_id=tenant_id,
        key_id=f"session:{tenant_id}",
    )


def require_owner(principal: Principal, owner: str | None) -> None:
    """Enforce ownership on one record (decision 6).

    A record whose owner is not this principal's tenant is
    treated exactly as if it did not exist: 403 here, and the
    public operations map a foreign id to 404 so existence never
    leaks across tenants. Default deny: an unowned record
    (``owner`` missing/empty) is never readable by anyone.
    """
    if not owner or owner != principal.tenant_id:
        raise AuthError(
            "This record belongs to a different tenant.",
            status=403,
        )


class TenantRateLimiter:
    """In-memory per-tenant creation limits (spec §14).

    A fixed-window counter per (tenant, operation): at most
    ``limit`` creations per window. Exceeding it raises
    AuthError (429). This is the public-surface backstop, not a
    replacement for the WS1/WS5 per-owner caps it sits above.
    Counts live in memory only — a restart resets the window,
    which can only make the limit stricter, never looser, for a
    fresh window.
    """

    def __init__(
        self,
        *,
        limit: int = MAX_TASKS_PER_TENANT_PER_HOUR,
        window_s: int = _RATE_WINDOW_S,
        clock=None,
    ) -> None:
        self.limit = limit
        self.window_s = window_s
        self._clock = clock or time.monotonic
        self._counts: dict[tuple[str, str], list[float]] = {}

    def check(self, tenant_id: str, operation: str) -> None:
        """Allow one creation, or raise when the tenant is over
        its limit for this operation in the current window."""
        now = self._clock()
        key = (tenant_id, operation)
        window_start = now - self.window_s
        stamps = [t for t in self._counts.get(key, []) if t > window_start]
        if len(stamps) >= self.limit:
            raise AuthError(
                f"Tenant {tenant_id!r} has reached its limit of "
                f"{self.limit} {operation} creations per hour.",
                status=429,
            )
        stamps.append(now)
        self._counts[key] = stamps
