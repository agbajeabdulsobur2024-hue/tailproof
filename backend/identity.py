"""G55-B — one authorised identity across web and Telegram
(agent spec §13, §17 G55; founder decision FD-2026-12-05-01:
Auth0 selected, standard OAuth/OIDC as the foundation).

Before this module there were three separate owner namespaces
with no mapping between them: web assistant tasks owned by
``session:{session_id}`` (anonymous, per browser session),
Telegram subscriptions/tasks owned by ``telegram:{chat_id}``,
and API/MCP principals owned by ``tenant_id`` from env bearer
keys. This module is the additive unification on top of the
verified mechanism (``Principal``, ``require_principal``,
``owner == tenant_id``; G58/G59 PASS) — it extends the auth
mechanism and the tenant-isolation foundation, it does not
rewrite them:

- A web session that completed OIDC login carries
  ``tenant_id``; its tasks are then owned by that tenant, so
  the same authorised user sees the same tasks on web, API and
  MCP. A session without ``tenant_id`` keeps the anonymous
  ``session:{id}`` owner — anonymous fallback is preserved,
  never removed.
- A Telegram chat linked to a tenant (``/link <code>``) resolves
  to the same tenant id for its subscriptions and its assistant
  follow-ups; an unlinked chat keeps ``telegram:{chat_id}``.
  Linking is private chats only — a group chat has many
  members and must never act as one tenant.
- Link codes are HMAC-signed, single-purpose, short-lived
  bearer codes issued for one tenant by an authenticated API
  call. They carry no secret: the code is ``tenant_id`` +
  expiry + an HMAC under ``TAILPROOF_LINK_SECRET``. Without
  that secret configured, linking is disabled (deny by
  default). A code is verified without any database read; the
  durable binding is the ``identity_links`` store table
  (chat_id → tenant_id), written only after verification.
- Link codes are SINGLE-USE (founder decision, 6 Dec 2026):
  the first successful ``/link`` consumes the code — the
  worker records its fingerprint in the store's
  ``used_link_codes`` table (same durable store as the
  identity links, so the record survives a restart and is
  shared by the API and worker processes) and a second
  presentation fails with the same generic message as an
  invalid code, so a reused code leaks nothing about whether
  it was ever valid. A failed attempt never consumes a code:
  verification happens before any claim, and a link-save
  failure releases the claim, so the code stays usable.
  Codes are deterministic per (tenant, expiry second), so a
  code re-issued in the same second as a consumed one is
  byte-identical to the consumed code and is therefore
  rejected too — re-issue after the clock ticks and the code
  differs. The 10-minute expiry is unchanged.
- Tenant ids from OIDC are namespaced ``oidc:{host}:{sub}``
  (see :mod:`backend.oidc`); API-key tenants keep their plain
  ids. Owner strings never mix: a tenant id is the owner on
  every record it creates, on every surface.

No Auth0 account is needed for any of this code: the OIDC
client (:mod:`backend.oidc`) is written against the OIDC
standard and unit-tested with a local keypair and a mocked
provider. End-to-end verification against a real Auth0 tenant
is the deliberately deferred external configuration — see the
G55 report for the exact verification boundary.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
import uuid
from datetime import datetime, timezone

LINK_CODE_TTL_S = 600  # 10 minutes: enough to copy a code, too short to keep


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_session_owner(session: dict) -> str:
    """Owner for assistant tasks created in a web session.

    An authenticated session (``tenant_id`` set by the OIDC
    login callback) resolves to the tenant, so web, API and MCP
    share the same ownership model for that user. An anonymous
    session keeps ``session:{session_id}`` — the fallback is
    preserved, never removed.
    """
    tenant_id = (session or {}).get("tenant_id")
    if tenant_id:
        return str(tenant_id)
    return f"session:{(session or {}).get('session_id') or 'unknown'}"


def resolve_telegram_owner(chat_id: int, store) -> str:
    """Owner for Telegram subscriptions and tasks from a chat.

    A linked chat resolves to its tenant; an unlinked chat keeps
    ``telegram:{chat_id}``. ``store`` may be None (tests / a
    worker without a store), which always resolves unlinked.
    """
    if store is not None:
        link = store.get_identity_link_by_chat(int(chat_id))
        if link is not None and link.get("tenant_id"):
            return str(link["tenant_id"])
    return f"telegram:{chat_id}"


def new_identity_link(chat_id: int, tenant_id: str, *,
                      now: str | None = None) -> dict:
    """A durable chat → tenant binding (one link per chat)."""
    now = now or _now_iso()
    return {
        "link_id": uuid.uuid4().hex,
        "chat_id": int(chat_id),
        "tenant_id": str(tenant_id),
        "created_at": now,
        "updated_at": now,
    }


def link_code_fingerprint(code: str) -> str:
    """SHA-256 fingerprint of a link code (hex).

    The used-code record stores only the fingerprint, never
    the code itself: the code is a bearer token while it
    lives, and a stored copy would stay replayable until
    expiry. The fingerprint is enough to recognise a second
    presentation of the same code.
    """
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def new_used_link_code(code_hash: str, tenant_id: str, chat_id: int, *,
                       now: str | None = None) -> dict:
    """A durable record that one link code has been consumed.

    One row per successful link — the same cardinality as the
    identity links, and the audit trail for which chat spent
    which code for which tenant. The row id in the store is
    the fingerprint itself (see :func:`link_code_fingerprint`).
    No pruning: a code expires 10 minutes after issue, so a
    used-code row can never authorise a replay once its code
    is expired, and the table grows by one row per link.
    """
    now = now or _now_iso()
    return {
        "code_hash": str(code_hash),
        "tenant_id": str(tenant_id),
        "chat_id": int(chat_id),
        "used_at": now,
        "created_at": now,
        "updated_at": now,
    }


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def issue_telegram_link_code(tenant_id: str, secret: str, *,
                             ttl_s: int = LINK_CODE_TTL_S,
                             now: float | None = None) -> str:
    """Issue a short-lived Telegram link code for a tenant.

    Format: ``v1.<tenant_id_b64>.<expiry>.<hmac_b64>``. The
    tenant id is base64url-encoded (any characters are safe —
    the encoding never contains ``.``) and carried in the clear:
    it is not a secret, it is the ownership scope. The HMAC is
    what makes the code unforgeable.
    """
    if not secret:
        raise ValueError("a link secret is required to issue a code")
    tenant_id = str(tenant_id)
    if not tenant_id:
        raise ValueError("tenant_id must not be empty")
    expiry = int(now if now is not None else time.time()) + int(ttl_s)
    payload = f"v1.{_b64url(tenant_id.encode('utf-8'))}.{expiry}".encode()
    tag = hmac.new(
        secret.encode("utf-8"), payload, hashlib.sha256,
    ).digest()
    return payload.decode("ascii") + "." + _b64url(tag)


def verify_telegram_link_code(code: str, secret: str, *,
                              now: float | None = None) -> str | None:
    """Verify a link code, returning its tenant id or None.

    None covers every failure the same way — malformed, expired,
    wrong secret, tampered — so a caller cannot distinguish them
    (and cannot learn whether a tenant id exists from a code).
    """
    if not secret or not code or not isinstance(code, str):
        return None
    try:
        parts = code.strip().split(".")
        if len(parts) != 4 or parts[0] != "v1":
            return None
        _, tenant_b64, expiry_raw, tag_b64 = parts
        expiry = int(expiry_raw)
        payload = f"v1.{tenant_b64}.{expiry}".encode()
        expected = hmac.new(
            secret.encode("utf-8"), payload, hashlib.sha256,
        ).digest()
        presented = _b64url_decode(tag_b64)
        if not hmac.compare_digest(presented, expected):
            return None
        if expiry <= int(now if now is not None else time.time()):
            return None
        tenant_id = _b64url_decode(tenant_b64).decode("utf-8")
        if not tenant_id:
            return None
        return tenant_id
    except (ValueError, UnicodeDecodeError):
        return None
