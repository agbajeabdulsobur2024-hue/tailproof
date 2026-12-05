"""G55-B — standard OIDC client tests (agent spec §13, §17 G55).

The client is written against the OIDC standard and tested here
with a locally generated RSA keypair and a mocked provider —
no Auth0 account, no network, $0. The key below is TEST-ONLY:
generated with openssl for this file, never used in production,
and the "provider" is an in-memory dict of HTTP responses.

Covers: discovery (incl. issuer mismatch), authorization URL +
PKCE, code exchange, ID-token validation (happy path + wrong
signature / wrong iss / wrong aud / expired / future iat /
wrong nonce / unknown kid / wrong alg), JWKS refresh on
unknown kid, and tenant-id derivation. The RS256 verifier
itself is additionally cross-checked against OpenSSL (see the
G55 report): a real openssl signature verifies, a tampered
message does not.
"""

from __future__ import annotations

import base64
import hashlib
import json

import pytest

from backend.oidc import (
    OidcClient,
    OidcConfig,
    OidcError,
    oidc_tenant_id,
    verify_rs256,
)

ISSUER = "https://tailproof-test.eu.auth0.com"
CLIENT_ID = "test-client-id"
REDIRECT_URI = "https://tailproof.example/api/auth/callback"
KID = "test-key-1"
NOW = 1_700_000_000.0

# TEST-ONLY RSA-2048 keypair (openssl genrsa 2048, 5 Dec 2026).
# The private exponent signs test tokens in this file only.
_TEST_N_B64 = (
    "AKien-TzlFKCw36hyrmI4ZNWluQXhGTBpkkKeOJMSwnhWRf0sE2zpRgN_qNx9dCXuJm"
    "zEfwJuF4qMkIKVAC-nsCc0z4ajfI3MaF2Abp3OZo73H8ZNPUoL_0KnygslaARfdkpxC"
    "6cdlst7dFVkCRYVKFmLag36_w0ynmwtapEhOB-T1l3XtfkMXgLXsrFuMV5IiRoXrSwA"
    "2Dj2rytnbJvxVySD4IGQEKutnz3WE17E6SzFsS3eplDy3Jps8fp-gnWeUqqe-1GrPz"
    "Kd04LuachZ7ZqSgUzJtWVpzM2e2ELjyRQ7lq1vY_hchpS3WNUyOe8rhEB9Se2MA6rb"
    "QaCd2a7V_s"
)
_TEST_D_B64 = (
    "E7ihuNRoR5I1rSzdGgARafsZoMnDWUlw2mAYLVeA-0HY-r1KlXvqVjrkylb8yg3EsG"
    "1KMDEu2AyVXjX5BzFEPgDZkAzpByg_bMPxhc6F9S0FJ_RZxkaR_kVswfUc9uC02F5T"
    "LKRuD1H6253nQuj11P6vXlpUBmZiPANX6_chl2PdoJKXUv6o_q1qFTvjjMoD2Z_-uK"
    "bexbGjMdGnmSFeStqZ4Z868ME_kzI3VOzlhM0Rdhc__NzeVp0BFPFWmLY5EZDxDB16"
    "VYANulf-MdPPbm8eilx2n5HTSWHRhlaCWPzyUCawbPsS599DsuCIv6InLRLdZtqTb"
    "OYVCqGbxBnViQ"
)
_TEST_E_B64 = "AQAB"

_SHA256_DIGEST_INFO_PREFIX = bytes.fromhex(
    "3031300d060960864801650304020105000420"
)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _sign(signing_input: bytes) -> bytes:
    """RS256-sign with the test private exponent (pow, stdlib)."""
    n = int.from_bytes(_b64url_decode(_TEST_N_B64), "big")
    d = int.from_bytes(_b64url_decode(_TEST_D_B64), "big")
    digest = hashlib.sha256(signing_input).digest()
    t = _SHA256_DIGEST_INFO_PREFIX + digest
    klen = (n.bit_length() + 7) // 8
    em = b"\x00\x01" + b"\xff" * (klen - len(t) - 3) + b"\x00" + t
    return pow(int.from_bytes(em, "big"), d, n).to_bytes(klen, "big")


def _id_token(*, claims=None, header=None, key="good"):
    header = {"alg": "RS256", "typ": "JWT", "kid": KID, **(header or {})}
    payload = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "auth0|user-123",
        "exp": int(NOW) + 3600,
        "iat": int(NOW),
        "nonce": "test-nonce",
        **(claims or {}),
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64url(json.dumps(payload, separators=(",", ":")).encode())
    ).encode("ascii")
    if key == "good":
        signature = _sign(signing_input)
    elif key == "bad":
        # Signed over different bytes: the signature will not match.
        signature = _sign(signing_input + b"x")
    else:
        raise ValueError(key)
    return signing_input.decode("ascii") + "." + _b64url(signature)


def _jwks_document(kid=KID, n_b64=_TEST_N_B64):
    return {"keys": [{
        "kty": "RSA", "use": "sig", "kid": kid,
        "n": n_b64, "e": _TEST_E_B64,
    }]}


def _discovery_document(issuer=ISSUER):
    return {
        "issuer": issuer,
        "authorization_endpoint": issuer + "/authorize",
        "token_endpoint": issuer + "/oauth/token",
        "jwks_uri": issuer + "/.well-known/jwks.json",
    }


def _client(*, http_get=None, http_post=None):
    config = OidcConfig.from_discovery(
        ISSUER, _discovery_document(),
        client_id=CLIENT_ID, redirect_uri=REDIRECT_URI,
    )
    return OidcClient(config, http_get=http_get, http_post=http_post)


# -- discovery ---------------------------------------------------------------

def test_discovery_builds_client_from_the_standard_document():
    seen = {}

    def http_get(url):
        seen["url"] = url
        return _discovery_document()

    client = OidcClient.discover(
        ISSUER, client_id=CLIENT_ID, redirect_uri=REDIRECT_URI,
        http_get=http_get,
    )
    assert seen["url"] == ISSUER + "/.well-known/openid-configuration"
    assert client.config.authorization_endpoint == ISSUER + "/authorize"
    assert client.config.token_endpoint == ISSUER + "/oauth/token"
    assert client.config.jwks_uri == ISSUER + "/.well-known/jwks.json"


def test_discovery_rejects_an_issuer_mismatch():
    with pytest.raises(OidcError, match="issuer mismatch"):
        OidcConfig.from_discovery(
            ISSUER, _discovery_document(issuer="https://evil.example"),
            client_id=CLIENT_ID, redirect_uri=REDIRECT_URI,
        )


def test_discovery_rejects_a_document_missing_endpoints():
    doc = _discovery_document()
    del doc["token_endpoint"]
    with pytest.raises(OidcError, match="no 'token_endpoint'"):
        OidcConfig.from_discovery(
            ISSUER, doc, client_id=CLIENT_ID, redirect_uri=REDIRECT_URI,
        )


def test_discovery_accepts_a_trailing_slash_issuer_document():
    """F4: Auth0's discovery document issuer carries a trailing
    slash. discover must accept it for either spelling of the
    configured issuer, and the DOCUMENT's issuer stays canonical
    so later ID-token iss validation matches the real token."""
    doc_issuer = ISSUER + "/"

    def http_get(url):
        return _discovery_document(issuer=doc_issuer)

    for configured in (ISSUER, doc_issuer):
        client = OidcClient.discover(
            configured, client_id=CLIENT_ID, redirect_uri=REDIRECT_URI,
            http_get=http_get,
        )
        assert client.config.issuer == doc_issuer
        assert client.config.authorization_endpoint == (
            _discovery_document(issuer=doc_issuer)["authorization_endpoint"]
        )


def test_from_discovery_normalizes_trailing_slash_both_ways():
    """F4: configured issuer with a slash against a document
    without one also matches, and the document issuer stays
    canonical."""
    config = OidcConfig.from_discovery(
        ISSUER + "/", _discovery_document(),
        client_id=CLIENT_ID, redirect_uri=REDIRECT_URI,
    )
    assert config.issuer == ISSUER


def test_discovery_trailing_slash_issuer_validates_token_iss():
    """F4: with a trailing-slash document issuer, an ID token
    whose iss carries the trailing slash validates."""
    doc_issuer = ISSUER + "/"

    def http_get(url):
        if "jwks" in url:
            return _jwks_document()
        return _discovery_document(issuer=doc_issuer)

    client = OidcClient.discover(
        ISSUER, client_id=CLIENT_ID, redirect_uri=REDIRECT_URI,
        http_get=http_get,
    )
    claims = client.validate_id_token(
        _id_token(claims={"iss": doc_issuer}), nonce="test-nonce", now=NOW,
    )
    assert claims["iss"] == doc_issuer


# -- authorization URL + PKCE -------------------------------------------------

def test_authorization_url_carries_pkce_challenge():
    client = _client()
    url, verifier = client.authorization_url("state-1", "nonce-1")
    assert url.startswith(ISSUER + "/authorize?")
    assert "response_type=code" in url
    assert "client_id=test-client-id" in url
    assert "state=state-1" in url
    assert "nonce=nonce-1" in url
    assert "code_challenge_method=S256" in url
    # The challenge is SHA-256 of the verifier (never the verifier).
    from urllib.parse import parse_qs, urlparse

    query = parse_qs(urlparse(url).query)
    challenge = query["code_challenge"][0]
    assert challenge == _b64url(
        hashlib.sha256(verifier.encode("ascii")).digest()
    )
    assert verifier not in url


# -- code exchange ------------------------------------------------------------

def test_exchange_code_returns_tokens_and_requires_id_token():
    posted = {}

    def http_post(url, data):
        posted.update(data)
        assert url == ISSUER + "/oauth/token"
        return {"id_token": "id.token.here", "access_token": "at"}

    client = _client(http_post=http_post)
    tokens = client.exchange_code("auth-code", "verifier-1")
    assert tokens["id_token"] == "id.token.here"
    assert posted["grant_type"] == "authorization_code"
    assert posted["code"] == "auth-code"
    assert posted["code_verifier"] == "verifier-1"

    def http_post_no_id(url, data):
        return {"access_token": "at"}

    with pytest.raises(OidcError, match="no id_token"):
        _client(http_post=http_post_no_id).exchange_code("c", "v")


# -- ID-token validation -------------------------------------------------------

def test_validate_id_token_happy_path_returns_claims():
    client = _client(http_get=lambda url: _jwks_document())
    claims = client.validate_id_token(
        _id_token(), nonce="test-nonce", now=NOW,
    )
    assert claims["sub"] == "auth0|user-123"
    assert claims["iss"] == ISSUER


def test_validate_id_token_rejects_tampered_and_wrong_key_tokens():
    client = _client(http_get=lambda url: _jwks_document())
    # Bad signature (signed over different bytes).
    with pytest.raises(OidcError, match="signature verification failed"):
        client.validate_id_token(_id_token(key="bad"), now=NOW)
    # Tampered payload with the original signature.
    token = _id_token()
    header_b64, payload_b64, sig_b64 = token.split(".")
    payload = json.loads(_b64url_decode(payload_b64))
    payload["sub"] = "auth0|attacker"
    tampered = (
        header_b64 + "."
        + _b64url(json.dumps(payload, separators=(",", ":")).encode())
        + "." + sig_b64
    )
    with pytest.raises(OidcError, match="signature verification failed"):
        client.validate_id_token(tampered, now=NOW)


def test_validate_id_token_rejects_wrong_issuer_audience_and_nonce():
    client = _client(http_get=lambda url: _jwks_document())
    with pytest.raises(OidcError, match="issuer mismatch"):
        client.validate_id_token(
            _id_token(claims={"iss": "https://evil.example"}), now=NOW,
        )
    with pytest.raises(OidcError, match="audience mismatch"):
        client.validate_id_token(
            _id_token(claims={"aud": "other-client"}), now=NOW,
        )
    with pytest.raises(OidcError, match="nonce mismatch"):
        client.validate_id_token(
            _id_token(), nonce="different-nonce", now=NOW,
        )


def test_validate_id_token_rejects_expired_and_future_tokens():
    client = _client(http_get=lambda url: _jwks_document())
    with pytest.raises(OidcError, match="expired"):
        client.validate_id_token(
            _id_token(claims={"exp": int(NOW) - 3600}), now=NOW,
        )
    with pytest.raises(OidcError, match="issued in the future"):
        client.validate_id_token(
            _id_token(claims={"iat": int(NOW) + 3600}), now=NOW,
        )
    # Within leeway (60 s): an exp 30 s in the past still validates.
    client.validate_id_token(
        _id_token(claims={"exp": int(NOW) - 30}), now=NOW,
    )


def test_validate_id_token_rejects_wrong_alg_and_missing_kid():
    client = _client(http_get=lambda url: _jwks_document())
    with pytest.raises(OidcError, match="unsupported.*alg"):
        client.validate_id_token(
            _id_token(header={"alg": "HS256"}), now=NOW,
        )
    with pytest.raises(OidcError, match="no kid"):
        client.validate_id_token(
            _id_token(header={"kid": None}), now=NOW,
        )
    with pytest.raises(OidcError, match="not a compact JWS"):
        client.validate_id_token("not-a-token", now=NOW)


def test_validate_id_token_refreshes_jwks_on_unknown_kid():
    calls = {"n": 0}

    def http_get(url):
        calls["n"] += 1
        # First fetch has no matching kid; the refresh adds it.
        if calls["n"] == 1:
            return _jwks_document(kid="other-key")
        return _jwks_document()

    client = _client(http_get=http_get)
    claims = client.validate_id_token(_id_token(), now=NOW)
    assert claims["sub"] == "auth0|user-123"
    assert calls["n"] == 2
    # A still-unknown kid after refresh is rejected, not retried forever.
    with pytest.raises(OidcError, match="unknown kid"):
        client.validate_id_token(
            _id_token(header={"kid": "no-such-key"}), now=NOW,
        )


def test_verify_rs256_rejects_a_short_signature():
    n = int.from_bytes(_b64url_decode(_TEST_N_B64), "big")
    assert verify_rs256(b"x", b"\x01\x02", n=n, e=65537) is False


# -- tenant derivation ---------------------------------------------------------

def test_oidc_tenant_id_is_namespaced_by_issuer_host():
    assert oidc_tenant_id(ISSUER, "auth0|user-123") == (
        "oidc:tailproof-test.eu.auth0.com:auth0|user-123"
    )
    assert oidc_tenant_id(
        "https://other.example", "auth0|user-123"
    ) == "oidc:other.example:auth0|user-123"
