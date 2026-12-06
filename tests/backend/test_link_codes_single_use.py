"""Single-use Telegram link codes (founder decision, 6 Dec 2026).

A link code is consumed on the FIRST successful ``/link``: the
worker records the code's SHA-256 fingerprint in the shared
store and a second ``/link`` with the same code fails with the
same generic message as an invalid code. Failed attempts never
consume a code, the 10-minute expiry is unchanged, and the
used-code record lives in the durable store (Postgres in
production), not in worker memory.

Covers: (a) a fresh code links; (b) the same code fails on a
second /link (different chat and same chat, identical message
to an invalid code); (c) failed attempts (wrong code, tampered
code, group chat, expired code) do not consume a valid code;
(d) the 10-minute expiry is still enforced; (e) the used-code
record survives a restart — a fresh store instance on the
same database still rejects the code (PostgresStore path) and
a fresh worker on the same store still rejects it (the
worker/API separate-process case). The live-Postgres variant
of (e) is in tests/backend/test_store_live.py (gated behind
TAILPROOF_LIVE_POSTGRES=1 + DATABASE_URL).
"""

from __future__ import annotations

import json
import time

from backend.identity import (
    LINK_CODE_TTL_S,
    issue_telegram_link_code,
    link_code_fingerprint,
    new_used_link_code,
    verify_telegram_link_code,
)
from backend.store import MemoryStore, PostgresStore
from test_g55_identity import (
    CHAT_ID,
    OTHER_TENANT,
    SECRET,
    TENANT,
    _message,
    _worker,
)
from test_store import _FakeConnection

OTHER_CHAT_ID = 222
INVALID_MESSAGE = (
    "That code didn't work — it may have expired, or "
    "it isn't a link code. Get a fresh code and try again."
)


def _link_sent_texts(worker, chat_id, code, chat_type="private"):
    before = len(worker._transport.sent)
    worker.handle_update(_message(chat_id, f"/link {code}", chat_type=chat_type))
    return worker._transport.sent[before:]


# -- (a) a fresh code links ---------------------------------------------------

def test_fresh_code_links_successfully():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    texts = _link_sent_texts(worker, CHAT_ID, code)
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT
    assert store.get_session("tg-111").get("tenant_id") == TENANT
    assert any("linked to your Tailproof account" in t for t in texts)
    # The used-code record exists — and it holds the fingerprint,
    # never the bearer code itself.
    fingerprint = link_code_fingerprint(code)
    assert store.is_used_link_code(fingerprint) is True
    record = store._used_link_codes[fingerprint]
    assert record["tenant_id"] == TENANT
    assert record["chat_id"] == CHAT_ID
    assert code not in json.dumps(record)


def test_fingerprint_is_a_stable_non_reversible_hash():
    code = issue_telegram_link_code(TENANT, SECRET, now=1_700_000_000.0)
    fingerprint = link_code_fingerprint(code)
    assert len(fingerprint) == 64
    assert all(c in "0123456789abcdef" for c in fingerprint)
    assert fingerprint == link_code_fingerprint(code)
    other = issue_telegram_link_code(OTHER_TENANT, SECRET, now=1_700_000_000.0)
    assert link_code_fingerprint(other) != fingerprint


def test_used_link_code_store_round_trip():
    store = MemoryStore()
    fingerprint = link_code_fingerprint(
        issue_telegram_link_code(TENANT, SECRET, now=1_700_000_000.0)
    )
    assert store.is_used_link_code(fingerprint) is False
    assert store.release_used_link_code(fingerprint) is False
    assert store.claim_used_link_code(
        fingerprint, new_used_link_code(fingerprint, TENANT, CHAT_ID),
    ) is True
    assert store.claim_used_link_code(
        fingerprint, new_used_link_code(fingerprint, TENANT, CHAT_ID),
    ) is False
    assert store.is_used_link_code(fingerprint) is True
    assert store.release_used_link_code(fingerprint) is True
    assert store.is_used_link_code(fingerprint) is False
    assert store.claim_used_link_code(
        fingerprint, new_used_link_code(fingerprint, TENANT, CHAT_ID),
    ) is True


# -- (b) the same code fails on a second /link -------------------------------

def test_same_code_fails_on_second_link_from_another_chat():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    _link_sent_texts(worker, CHAT_ID, code)
    assert store.get_identity_link_by_chat(CHAT_ID) is not None
    texts = _link_sent_texts(worker, OTHER_CHAT_ID, code)
    assert texts == [INVALID_MESSAGE]
    assert store.get_identity_link_by_chat(OTHER_CHAT_ID) is None
    # The first link is untouched by the reuse attempt.
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT


def test_same_code_fails_on_second_link_from_the_same_chat():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    _link_sent_texts(worker, CHAT_ID, code)
    texts = _link_sent_texts(worker, CHAT_ID, code)
    assert texts == [INVALID_MESSAGE]
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT


def test_reused_code_message_is_identical_to_invalid_code_message():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    _link_sent_texts(worker, CHAT_ID, code)
    reuse_texts = _link_sent_texts(worker, OTHER_CHAT_ID, code)
    invalid_texts = _link_sent_texts(worker, OTHER_CHAT_ID, "not-a-code")
    assert reuse_texts == invalid_texts == [INVALID_MESSAGE]
    # No leak in either direction: the tenant id and the code
    # never appear in any reply.
    assert TENANT not in " ".join(worker._transport.sent)
    assert code not in " ".join(worker._transport.sent)


# -- (c) failed attempts do not consume a valid code --------------------------

def test_wrong_code_does_not_consume_valid_code():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    texts = _link_sent_texts(worker, CHAT_ID, "not-a-code")
    assert texts == [INVALID_MESSAGE]
    assert store.is_used_link_code(link_code_fingerprint(code)) is False
    _link_sent_texts(worker, CHAT_ID, code)
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT


def test_tampered_code_does_not_consume_valid_code():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    tampered = code[:-2] + ("AA" if code[-2:] != "AA" else "BB")
    texts = _link_sent_texts(worker, CHAT_ID, tampered)
    assert texts == [INVALID_MESSAGE]
    assert store.is_used_link_code(link_code_fingerprint(code)) is False
    _link_sent_texts(worker, CHAT_ID, code)
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT


def test_group_link_attempt_does_not_consume_valid_code():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    before = len(worker._transport.sent)
    worker.handle_update(_message(CHAT_ID, f"/link {code}", chat_type="group"))
    assert any("private chat" in t for t in worker._transport.sent[before:])
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert store.is_used_link_code(link_code_fingerprint(code)) is False
    _link_sent_texts(worker, CHAT_ID, code)
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT


class _FailOnceLinkStore(MemoryStore):
    """Simulates a store outage on the first link save only."""

    def __init__(self):
        super().__init__()
        self.fail_next_save = True

    def save_identity_link(self, record):
        if self.fail_next_save:
            self.fail_next_save = False
            raise RuntimeError("simulated store outage")
        return super().save_identity_link(record)


def test_link_save_failure_does_not_consume_the_code():
    store = _FailOnceLinkStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    texts = _link_sent_texts(worker, CHAT_ID, code)
    assert any("Something went wrong" in t for t in texts)
    assert any("same code again" in t for t in texts)
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    # The bot error left the code usable: the retry links.
    assert store.is_used_link_code(link_code_fingerprint(code)) is False
    _link_sent_texts(worker, CHAT_ID, code)
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT


# -- (d) the 10-minute expiry is still enforced ------------------------------

def test_expired_code_fails_and_is_not_consumed():
    store = MemoryStore()
    worker = _worker(store)
    expired = issue_telegram_link_code(
        TENANT, SECRET, now=time.time() - LINK_CODE_TTL_S - 60,
    )
    assert verify_telegram_link_code(expired, SECRET) is None
    texts = _link_sent_texts(worker, CHAT_ID, expired)
    assert texts == [INVALID_MESSAGE]
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert store.is_used_link_code(link_code_fingerprint(expired)) is False


def test_code_valid_until_expiry_then_rejected():
    now = 1_700_000_000.0
    code = issue_telegram_link_code(TENANT, SECRET, now=now)
    assert verify_telegram_link_code(code, SECRET, now=now + LINK_CODE_TTL_S - 1) == TENANT
    assert verify_telegram_link_code(code, SECRET, now=now + LINK_CODE_TTL_S) is None


# -- (e) the used-code record survives a restart -----------------------------

def test_used_code_survives_store_reinstantiation_on_postgres_fake():
    """The Postgres claim goes through the durable table: a brand-new
    store instance on the same backing database still rejects the
    code. This is the restart boundary — the worker and the API are
    separate processes sharing this table in production."""
    conn = _FakeConnection()
    factory = lambda: conn
    first = PostgresStore(
        "postgresql://user:pass@localhost:5432/tailproof",
        connection_factory=factory,
    )
    code = issue_telegram_link_code(TENANT, SECRET, now=1_700_000_000.0)
    fingerprint = link_code_fingerprint(code)
    record = new_used_link_code(fingerprint, TENANT, CHAT_ID)
    assert first.claim_used_link_code(fingerprint, record) is True
    # The claim ran _ensure_schema, so the durable table exists.
    assert any(
        "CREATE TABLE IF NOT EXISTS tailproof_used_link_codes" in s
        for s in conn.executed
    )
    # A fresh store instance — same database, new connections.
    second = PostgresStore(
        "postgresql://user:pass@localhost:5432/tailproof",
        connection_factory=factory,
    )
    assert second.is_used_link_code(fingerprint) is True
    assert second.claim_used_link_code(fingerprint, record) is False
    # And a different code is still claimable.
    other = link_code_fingerprint(
        issue_telegram_link_code(OTHER_TENANT, SECRET, now=1_700_000_000.0)
    )
    assert second.is_used_link_code(other) is False
    assert second.claim_used_link_code(
        other, new_used_link_code(other, OTHER_TENANT, OTHER_CHAT_ID),
    ) is True
    # Release round-trips through the same table.
    assert second.release_used_link_code(other) is True
    assert second.is_used_link_code(other) is False


def test_used_code_survives_worker_restart_on_the_same_store():
    """A fresh worker instance sharing the store — the separate
    process / restart case — still rejects the consumed code."""
    store = MemoryStore()
    first_worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    _link_sent_texts(first_worker, CHAT_ID, code)
    second_worker = _worker(store)
    texts = _link_sent_texts(second_worker, OTHER_CHAT_ID, code)
    assert texts == [INVALID_MESSAGE]
    assert store.get_identity_link_by_chat(OTHER_CHAT_ID) is None
