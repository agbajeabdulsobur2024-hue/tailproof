"""G55-B — standard OAuth 2.0 / OpenID Connect client (no provider
account needed to write or test this code).

Auth0 is the selected provider (FD-2026-12-05-01), but the
foundation is standard OIDC, not any Auth0-specific feature:
this module speaks only the public standard — discovery
(``/.well-known/openid-configuration``), authorization code
flow with PKCE (RFC 7636), and ID-token validation
(OpenID Connect Core §3.1.3.7) against the provider JWKS.

Dependencies: the standard library only (plus ``httpx``, which
the backend already depends on, for the default transport).
ID tokens from Auth0 are RS256; RSA verification is done here
with the built-in ``pow`` (RSASSA-PKCS1-v1_5 with SHA-256) —
no new dependency, no new account, and fully testable with a
locally generated keypair and a mocked provider (see
``tests/unit/test_g55_oidc.py``).

What this module does NOT do: it creates no tenant, no
application, and no user; it never enables the public API/MCP
surface; it never stores a token. The login routes in
``backend/main.py`` hold the session binding (``tenant_id`` on
the session record) and the callback exchanges the code. The
external Auth0 tenant/application configuration remains a
deliberately deferred step that needs its own go-ahead — this
code is verifiable without it, and end-to-end verification
against a real tenant is the recorded boundary (see the G55
report).

Security notes: the ID token is validated on every login —
signature against the JWKS (``kid``-matched, unknown ``kid``
triggers one JWKS refresh), ``iss`` == configured issuer,
``aud`` == this client, ``exp`` / ``iat`` within leeway,
``nonce`` equal to the one stored on the session. A token
failing any check is rejected with no claims returned. The
``state`` / ``nonce`` / ``code_verifier`` live on the session
record server-side, never in a cookie the browser can forge.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlparse

# DER prefix for SHA-256 DigestInfo (PKCS#1 v1.5).
_SHA256_DIGEST_INFO_PREFIX = bytes.fromhex(
    "3031300d060960864801650304020105000420"
)


class OidcError(RuntimeError):
    """OIDC flow / token validation failure (default deny)."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    if not isinstance(value, str):
        raise OidcError("base64url value is not a string")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _b64url_decode_json(value: str) -> dict:
    try:
        parsed = json.loads(_b64url_decode(value).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - malformed token part
        raise OidcError(f"malformed token part: {exc}") from exc
    if not isinstance(parsed, dict):
        raise OidcError("token part is not a JSON object")
    return parsed


def verify_rs256(signing_input: bytes, signature: bytes, *, n: int, e: int) -> bool:
    """Verify an RS256 signature with stdlib-only RSA.

    ``pow`` does the modular exponentiation; the padding and
    DigestInfo are checked in constant time. Returns False
    (never raises) for a bad signature, a wrong-size key, or a
    malformed encoded message.
    """
    try:
        modulus_len = (n.bit_length() + 7) // 8
        if modulus_len < 64 or e < 3:
            return False
        sig_int = int.from_bytes(signature, "big")
        if sig_int >= n:
            return False
        em = pow(sig_int, e, n).to_bytes(modulus_len, "big")
        digest = hashlib.sha256(signing_input).digest()
        t = _SHA256_DIGEST_INFO_PREFIX + digest
        if modulus_len < len(t) + 11:
            return False
        expected = (
            b"\x00\x01" + b"\xff" * (modulus_len - len(t) - 3) + b"\x00" + t
        )
        return hmac.compare_digest(em, expected)
    except (ValueError, OverflowError):
        return False


@dataclass(frozen=True)
class OidcConfig:
    """Resolved OIDC client configuration (secrets never logged)."""

    issuer: str
    client_id: str
    redirect_uri: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    client_secret: str = field(default="", repr=False)
    scopes: str = "openid"
    leeway_s: int = 60

    @classmethod
    def from_discovery(cls, issuer: str, document: dict, *,
                       client_id: str, client_secret: str = "",
                       redirect_uri: str, scopes: str = "openid",
                       leeway_s: int = 60) -> "OidcConfig":
        """Build from a discovery document, enforcing the OIDC
        issuer check: the document's ``issuer`` must match the
        configured issuer up to a trailing slash. The DOCUMENT's
        issuer is kept as the canonical ``config.issuer``, so
        later ID-token ``iss`` validation matches the real token
        (Auth0's document and tokens carry a trailing slash)."""
        if not isinstance(document, dict):
            raise OidcError("discovery document is not a JSON object")
        doc_issuer = document.get("issuer")
        if (not isinstance(doc_issuer, str)
                or not isinstance(issuer, str)
                or doc_issuer.rstrip("/") != issuer.rstrip("/")):
            raise OidcError(
                "discovery issuer mismatch: "
                f"{document.get('issuer')!r} != {issuer!r}"
            )
        for key in (
            "authorization_endpoint", "token_endpoint", "jwks_uri",
        ):
            if not document.get(key):
                raise OidcError(
                    f"discovery document has no {key!r}"
                )
        return cls(
            issuer=doc_issuer,
            client_id=client_id,
            redirect_uri=redirect_uri,
            authorization_endpoint=document["authorization_endpoint"],
            token_endpoint=document["token_endpoint"],
            jwks_uri=document["jwks_uri"],
            client_secret=client_secret,
            scopes=scopes,
            leeway_s=leeway_s,
        )


def oidc_tenant_id(issuer: str, sub: str) -> str:
    """Tenant id for an OIDC subject: ``oidc:{host}:{sub}``.

    Namespaced by issuer host so the same ``sub`` from two
    issuers can never collide, and distinct from plain API-key
    tenant ids. The owner stored on records IS this id.
    """
    host = urlparse(issuer).hostname or issuer
    return f"oidc:{host}:{sub}"


def _default_http_get(url: str) -> dict:
    import httpx

    response = httpx.get(url, timeout=30.0)
    response.raise_for_status()
    parsed = response.json()
    if not isinstance(parsed, dict):
        raise OidcError(f"expected a JSON object from {url}")
    return parsed


def _default_http_post(url: str, data: dict) -> dict:
    import httpx

    response = httpx.post(url, data=data, timeout=30.0)
    response.raise_for_status()
    parsed = response.json()
    if not isinstance(parsed, dict):
        raise OidcError(f"expected a JSON object from {url}")
    return parsed


class OidcClient:
    """OIDC authorization-code flow against a standard provider.

    ``http_get`` / ``http_post`` are injectable transports
    ``(url) -> dict`` / ``(url, data) -> dict`` for tests; the
    defaults use httpx. The JWKS is fetched lazily and cached
    by ``kid``; an unknown ``kid`` triggers exactly one refresh.
    """

    def __init__(self, config: OidcConfig, *, http_get=None,
                 http_post=None, clock=None) -> None:
        self.config = config
        self._http_get = http_get or _default_http_get
        self._http_post = http_post or _default_http_post
        self._clock = clock or time.time
        self._jwks: dict[str, dict] = {}
        self._jwks_fetched = False

    @classmethod
    def discover(cls, issuer: str, *, client_id: str,
                 client_secret: str = "", redirect_uri: str,
                 scopes: str = "openid", http_get=None,
                 http_post=None, clock=None) -> "OidcClient":
        """Fetch the discovery document and build a client."""
        http_get = http_get or _default_http_get
        issuer = issuer.rstrip("/")
        document = http_get(
            issuer + "/.well-known/openid-configuration"
        )
        config = OidcConfig.from_discovery(
            issuer, document, client_id=client_id,
            client_secret=client_secret, redirect_uri=redirect_uri,
            scopes=scopes,
        )
        return cls(
            config, http_get=http_get, http_post=http_post, clock=clock,
        )

    def authorization_url(self, state: str, nonce: str) -> tuple[str, str]:
        """Authorization URL + PKCE verifier (S256).

        Returns ``(url, code_verifier)``; the caller stores the
        verifier server-side (on the session record) and sends
        it at the code exchange. The verifier is never in the
        URL.
        """
        verifier = _b64url(secrets.token_bytes(32))
        challenge = _b64url(
            hashlib.sha256(verifier.encode("ascii")).digest()
        )
        query = urlencode({
            "response_type": "code",
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "scope": self.config.scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })
        return self.config.authorization_endpoint + "?" + query, verifier

    def exchange_code(self, code: str, code_verifier: str) -> dict:
        """Exchange an authorization code for tokens."""
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.config.redirect_uri,
            "client_id": self.config.client_id,
            "code_verifier": code_verifier,
        }
        if self.config.client_secret:
            data["client_secret"] = self.config.client_secret
        try:
            tokens = self._http_post(self.config.token_endpoint, data)
        except Exception as exc:  # noqa: BLE001 - transport failure
            raise OidcError(f"token exchange failed: {exc}") from exc
        if not tokens.get("id_token"):
            raise OidcError("token response has no id_token")
        return tokens

    def _fetch_jwks(self) -> None:
        try:
            document = self._http_get(self.config.jwks_uri)
        except Exception as exc:  # noqa: BLE001 - transport failure
            raise OidcError(f"JWKS fetch failed: {exc}") from exc
        keys = document.get("keys")
        if not isinstance(keys, list):
            raise OidcError("JWKS document has no keys list")
        for key in keys:
            if isinstance(key, dict) and key.get("kid"):
                self._jwks[str(key["kid"])] = key
        self._jwks_fetched = True

    def validate_id_token(self, id_token: str, *, nonce: str | None = None,
                          now: float | None = None) -> dict:
        """Validate an ID token and return its claims.

        Checks, in order: three-part compact form, ``alg``
        RS256, ``kid`` present and in the JWKS (one refresh on
        unknown ``kid``), RSA signature, ``iss``, ``aud``,
        ``exp`` / ``iat``, ``nonce`` when one was stored, and a
        present ``sub``. Any failure raises OidcError and
        returns no claims.
        """
        now = now if now is not None else self._clock()
        try:
            header_b64, payload_b64, signature_b64 = id_token.split(".")
        except ValueError as exc:
            raise OidcError("id_token is not a compact JWS") from exc
        header = _b64url_decode_json(header_b64)
        if header.get("alg") != "RS256":
            raise OidcError(
                f"unsupported id_token alg {header.get('alg')!r}"
            )
        kid = header.get("kid")
        if not kid:
            raise OidcError("id_token has no kid")
        if not self._jwks_fetched:
            self._fetch_jwks()
        key = self._jwks.get(str(kid))
        if key is None:
            # Key rotation: exactly one refresh before giving up.
            self._fetch_jwks()
            key = self._jwks.get(str(kid))
        if key is None:
            raise OidcError(f"unknown kid {kid!r}")
        if key.get("kty") != "RSA" or not key.get("n") or not key.get("e"):
            raise OidcError(f"kid {kid!r} is not an RSA JWK")
        try:
            n = int.from_bytes(_b64url_decode(key["n"]), "big")
            e = int.from_bytes(_b64url_decode(key["e"]), "big")
            signature = _b64url_decode(signature_b64)
        except Exception as exc:  # noqa: BLE001 - malformed JWK/token
            raise OidcError(f"malformed RSA key or signature: {exc}") from exc
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        if not verify_rs256(signing_input, signature, n=n, e=e):
            raise OidcError("id_token signature verification failed")
        claims = _b64url_decode_json(payload_b64)
        if claims.get("iss") != self.config.issuer:
            raise OidcError("id_token issuer mismatch")
        aud = claims.get("aud")
        aud_values = aud if isinstance(aud, list) else [aud]
        if self.config.client_id not in aud_values:
            raise OidcError("id_token audience mismatch")
        exp = claims.get("exp")
        if not isinstance(exp, (int, float)) or exp <= now - self.config.leeway_s:
            raise OidcError("id_token is expired")
        iat = claims.get("iat")
        if isinstance(iat, (int, float)) and iat > now + self.config.leeway_s:
            raise OidcError("id_token was issued in the future")
        if nonce is not None and claims.get("nonce") != nonce:
            raise OidcError("id_token nonce mismatch")
        if not claims.get("sub"):
            raise OidcError("id_token has no sub")
        return claims
