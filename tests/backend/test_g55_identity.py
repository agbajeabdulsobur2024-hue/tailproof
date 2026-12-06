"""G55-B — unified identity, code portion (agent spec §13, §17 G55).

Web login through standard OIDC, Telegram account linking, and
one ownership model across web, Telegram, API and MCP — on top
of the verified auth mechanism (G58/G59 PASS), extended, not
rewritten. Zero live CoinGecko calls; the OIDC provider here is
a fake client (the real standard client is covered by
tests/unit/test_g55_oidc.py with a local keypair); no Auth0
account, no network, $0.

Covers: link-code issue/verify (incl. expiry, tamper, wrong
secret), owner resolution (anonymous fallback preserved on
both surfaces), identity-link store round-trip, assistant task
ownership for linked vs anonymous web sessions, Telegram
/link + /unlink + /monitor ownership, the login/logout/me
routes, and link-code issuance on the authenticated public
surface (incl. its rate limit and its deny-by-default gates).
"""

from __future__ import annotations

import dataclasses
import pathlib
import time
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.agent_service import build_runtime
from backend.identity import (
    LINK_CODE_TTL_S,
    issue_telegram_link_code,
    new_identity_link,
    resolve_session_owner,
    resolve_telegram_owner,
    verify_telegram_link_code,
)
from backend.main import create_app
from backend.monitor_service import MonitorService
from backend.public_api import start_task_run
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.telegram.bot_api import BotApi
from backend.telegram.worker import TelegramWorker
from test_api import JOB_MINT, _fake_runner, _test_config
from test_ws5_monitor_service import (
    FakeCollector,
    FakeNotifier,
    _collected,
    _full_report,
)
from test_ws6_interfaces import _enabled_config

TENANT = "oidc:tailproof-test.eu.auth0.com:auth0|user-123"
OTHER_TENANT = "tenant-b"
SECRET = "test-link-secret"
CHAT_ID = 111


# -- link codes ----------------------------------------------------------------

def test_link_code_round_trip_and_expiry():
    code = issue_telegram_link_code(TENANT, SECRET, now=1_700_000_000.0)
    assert verify_telegram_link_code(
        code, SECRET, now=1_700_000_000.0 + 60
    ) == TENANT
    assert verify_telegram_link_code(
        code, SECRET, now=1_700_000_000.0 + LINK_CODE_TTL_S
    ) is None  # expired at exactly the TTL
    assert verify_telegram_link_code(
        code, SECRET, now=1_700_000_000.0 + LINK_CODE_TTL_S + 1
    ) is None


def test_link_code_rejects_tamper_wrong_secret_and_garbage():
    code = issue_telegram_link_code(TENANT, SECRET, now=1_700_000_000.0)
    assert verify_telegram_link_code(code, "wrong-secret") is None
    tampered = code[:-2] + ("AA" if code[-2:] != "AA" else "BB")
    assert verify_telegram_link_code(tampered, SECRET) is None
    assert verify_telegram_link_code("not-a-code", SECRET) is None
    assert verify_telegram_link_code("", SECRET) is None
    assert verify_telegram_link_code(code, "") is None
    assert verify_telegram_link_code(None, SECRET) is None
    # An OIDC-style tenant id (colons, pipes) encodes fine.
    assert issue_telegram_link_code(
        "oidc:example.com:auth0|user-1", SECRET
    ).split(".")[0] == "v1"


def test_link_code_needs_a_secret():
    with pytest.raises(ValueError, match="link secret is required"):
        issue_telegram_link_code(TENANT, "")


# -- owner resolution + store ---------------------------------------------------

def test_owner_resolution_keeps_the_anonymous_fallback():
    assert resolve_session_owner({"session_id": "abc"}) == "session:abc"
    assert resolve_session_owner(
        {"session_id": "abc", "tenant_id": TENANT}
    ) == TENANT
    store = MemoryStore()
    assert resolve_telegram_owner(CHAT_ID, store) == "telegram:111"
    assert resolve_telegram_owner(CHAT_ID, None) == "telegram:111"
    store.save_identity_link(new_identity_link(CHAT_ID, TENANT))
    assert resolve_telegram_owner(CHAT_ID, store) == TENANT


def test_identity_link_store_round_trip():
    store = MemoryStore()
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert store.delete_identity_link(CHAT_ID) is False
    link = store.save_identity_link(new_identity_link(CHAT_ID, TENANT))
    assert link["chat_id"] == CHAT_ID
    assert link["tenant_id"] == TENANT
    assert store.get_identity_link_by_chat(CHAT_ID)["link_id"] == link["link_id"]
    # A re-link replaces the binding for that chat (one link per chat).
    store.save_identity_link(new_identity_link(CHAT_ID, OTHER_TENANT))
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == OTHER_TENANT
    assert len(store.list_identity_links()) == 1
    assert len(store.list_identity_links(tenant_id=OTHER_TENANT)) == 1
    assert store.list_identity_links(tenant_id=TENANT) == []
    assert store.delete_identity_link(CHAT_ID) is True
    assert store.get_identity_link_by_chat(CHAT_ID) is None


# -- web assistant: linked session tasks are tenant-owned -----------------------

def _make_client(tmp_path, monkeypatch, *, oidc_client=None,
                 public_api_enabled=True, link_secret=""):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = MemoryStore()
    config = _enabled_config(tmp_path, public_api_enabled=public_api_enabled)
    config = dataclasses.replace(config, telegram_link_secret=link_secret)
    app = create_app(
        config=config, store=store, engine_runner=_fake_runner,
        oidc_client=oidc_client,
    )
    service = app.state.task_service
    wrapped = lambda mint, pool=None: app.state.start_investigation(
        mint, pool, source="agent_runtime"
    )
    fast_runtime = build_runtime(
        service, store, wrapped,
        sleep_fn=time.sleep, poll_interval_s=0.05,
    )
    app.state.agent_runtime = fast_runtime
    app.state.public_services.run_task = (
        lambda task_id: start_task_run(
            service, fast_runtime, task_id, worker_prefix="assistant",
        )
    )
    client = TestClient(app)
    client.store = store
    return client


def _wait_task(store, task_id, states, timeout_s=15.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        task = store.get_task(task_id)
        if task is not None and task.get("state") in states:
            return task
        time.sleep(0.05)
    raise AssertionError(
        f"task {task_id} never reached {states}; "
        f"last state: {(store.get_task(task_id) or {}).get('state')}"
    )


def test_linked_web_session_creates_tenant_owned_tasks(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    session_id = "web-session-1"
    client.store.save_session({
        "session_id": session_id, "tenant_id": TENANT,
        "current_mint": None, "current_investigation_id": None,
        "comparison": {"slot_a": None, "slot_b": None},
        "messages": [], "created_at": "2026-12-05T00:00:00Z",
        "updated_at": "2026-12-05T00:00:00Z",
    })
    resp = client.post("/api/assistant", json={
        "session_id": session_id, "message": f"Investigate {JOB_MINT}",
    })
    assert resp.status_code == 200, resp.text
    task = _wait_task(
        client.store, resp.json()["task_id"],
        ("completed", "partial", "failed"),
    )
    assert task["owner"] == TENANT
    # Memory is recorded under the tenant, not the session id.
    history = client.store.list_investigation_history(
        TENANT, JOB_MINT, limit=5
    )
    assert len(history) == 1
    assert client.store.list_investigation_history(
        f"session:{session_id}", JOB_MINT, limit=5
    ) == []


def test_anonymous_web_session_keeps_session_owner(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    resp = client.post("/api/assistant", json={
        "message": f"Investigate {JOB_MINT}",
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()
    task = _wait_task(
        client.store, data["task_id"], ("completed", "partial", "failed"),
    )
    assert task["owner"] == f"session:{data['session_id']}"


# -- Telegram linking ------------------------------------------------------------

class FakeTransport:
    def __init__(self):
        self.sent: list[str] = []

    def __call__(self, method, params):
        if method == "sendMessage":
            self.sent.append(params.get("text", ""))
            return {"message_id": len(self.sent)}
        if method == "getMe":
            return {"id": 1, "username": "tailproof_test_bot"}
        return {"ok": True, "result": {}}


class FakeBackend:
    def __init__(self):
        self.assistant_calls: list[tuple] = []

    def health(self):
        return {"status": "ok"}

    def assistant(self, session_id, message, **kwargs):
        self.assistant_calls.append((session_id, message))
        return {"reply": "ok"}


def _worker(store=None, *, link_secret=SECRET, monitor=None):
    transport = FakeTransport()
    bot = BotApi("fake-token", request_fn=transport)
    store = store if store is not None else MemoryStore()
    config = dataclasses.replace(
        _test_config(pathlib.Path("/tmp")),
        telegram_link_secret=link_secret,
    )
    worker = TelegramWorker(
        bot, FakeBackend(), store,
        frontend_origin="https://tailproof.example",
        config=config, monitor_service=monitor,
    )
    worker._transport = transport
    return worker


def _message(chat_id, text, chat_type="private"):
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "date": 1700000000,
            "chat": {"id": chat_id, "type": chat_type},
            "from": {"id": chat_id, "first_name": "Test"},
            "text": text,
        },
    }


def test_telegram_link_binds_chat_and_session_to_the_tenant():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    worker.handle_update(_message(CHAT_ID, f"/link {code}"))
    assert store.get_identity_link_by_chat(CHAT_ID)["tenant_id"] == TENANT
    session = store.get_session("tg-111")
    assert session is not None and session.get("tenant_id") == TENANT
    assert any("linked to your Tailproof account" in t
               for t in worker._transport.sent)
    assert TENANT not in " ".join(worker._transport.sent)
    assert code not in " ".join(worker._transport.sent)


def test_telegram_link_rejects_bad_codes_and_groups():
    store = MemoryStore()
    worker = _worker(store)
    worker.handle_update(_message(CHAT_ID, "/link not-a-code"))
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert any("didn't work" in t for t in worker._transport.sent)
    code = issue_telegram_link_code(TENANT, SECRET)
    worker.handle_update(_message(222, f"/link {code}", chat_type="group"))
    assert store.get_identity_link_by_chat(222) is None
    assert any("private chat" in t for t in worker._transport.sent)


def test_telegram_link_disabled_without_a_secret(monkeypatch):
    monkeypatch.delenv("TAILPROOF_LINK_SECRET", raising=False)
    store = MemoryStore()
    worker = _worker(store, link_secret="")
    code = issue_telegram_link_code(TENANT, SECRET)
    worker.handle_update(_message(CHAT_ID, f"/link {code}"))
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert any("isn't set up" in t for t in worker._transport.sent)


def test_telegram_unlink_removes_binding_and_session_tenant():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    worker.handle_update(_message(CHAT_ID, f"/link {code}"))
    assert store.get_identity_link_by_chat(CHAT_ID) is not None
    worker.handle_update(_message(CHAT_ID, "/unlink"))
    assert store.get_identity_link_by_chat(CHAT_ID) is None
    assert store.get_session("tg-111").get("tenant_id") is None
    assert any("unlinked" in t for t in worker._transport.sent)
    worker.handle_update(_message(CHAT_ID, "/unlink"))
    assert any("wasn't linked" in t for t in worker._transport.sent)


def test_telegram_monitor_owner_follows_the_link():
    store = MemoryStore()
    monitor = MonitorService(
        store, TaskService(store),
        collector=FakeCollector([_collected(_full_report())]),
        notifier=FakeNotifier(),
    )
    worker = _worker(store, monitor=monitor)
    # Unlinked: the subscription is owned by the chat.
    worker.handle_update(
        _message(CHAT_ID, f"/monitor {JOB_MINT} price 50")
    )
    subs = monitor.list_subscriptions(owner="telegram:111")
    assert len(subs) == 1
    # Linked: the next subscription is owned by the tenant.
    code = issue_telegram_link_code(TENANT, SECRET)
    worker.handle_update(_message(CHAT_ID, f"/link {code}"))
    monitor.collector = FakeCollector([_collected(_full_report())])
    worker.handle_update(
        _message(CHAT_ID, f"/monitor {JOB_MINT} price 50")
    )
    assert len(monitor.list_subscriptions(owner=TENANT)) == 1
    assert len(monitor.list_subscriptions(owner="telegram:111")) == 1


def test_telegram_followup_syncs_a_linked_session_to_the_tenant():
    store = MemoryStore()
    worker = _worker(store)
    code = issue_telegram_link_code(TENANT, SECRET)
    worker.handle_update(_message(CHAT_ID, f"/link {code}"))
    # Drop the cached tenant on the session: the follow-up must
    # re-sync it from the durable link before calling the backend.
    session = store.get_session("tg-111")
    session.pop("tenant_id", None)
    store.save_session(session)
    worker.handle_update(_message(CHAT_ID, "what changed?"))
    assert store.get_session("tg-111").get("tenant_id") == TENANT
    assert worker._backend.assistant_calls[0][0] == "tg-111"


# -- login routes (fake OIDC client) ---------------------------------------------

class FakeOidcClient:
    """A stand-in for OidcClient: no crypto, no network."""

    def __init__(self, *, issuer="https://tailproof-test.eu.auth0.com",
                 sub="auth0|user-123"):
        self.config = SimpleNamespace(issuer=issuer)
        self._sub = sub
        self.calls = []

    def authorization_url(self, state, nonce):
        self.calls.append(("authorize", state, nonce))
        return (
            f"{self.config.issuer}/authorize?state={state}&nonce={nonce}",
            "verifier-1",
        )

    def exchange_code(self, code, code_verifier):
        self.calls.append(("exchange", code, code_verifier))
        assert code_verifier == "verifier-1"
        return {"id_token": "fake-id-token"}

    def validate_id_token(self, id_token, *, nonce=None):
        self.calls.append(("validate", id_token, nonce))
        assert id_token == "fake-id-token"
        return {"sub": self._sub, "iss": self.config.issuer, "nonce": nonce}


def _oidc_config(tmp_path):
    base = _test_config(tmp_path)
    return dataclasses.replace(
        base,
        oidc_issuer="https://tailproof-test.eu.auth0.com",
        oidc_client_id="test-client-id",
        oidc_redirect_uri=(
            "https://tailproof.example/api/auth/callback"
        ),
    )


def test_login_denied_when_oidc_not_configured(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    resp = client.get("/api/auth/login", follow_redirects=False)
    assert resp.status_code == 503


def test_login_probe_without_session_id_creates_no_session(
    tmp_path, monkeypatch,
):
    """M-10 residual (B5): the bare availability probe — GET
    /api/auth/login with no stored session id — answers
    availability and creates NO persistent session, whether
    OIDC is configured or not.
    """
    fake = FakeOidcClient()
    client = _make_client(
        tmp_path, monkeypatch, oidc_client=fake,
    )
    before = set(client.store._sessions)
    resp = client.get("/api/auth/login", follow_redirects=False)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["available"] is True
    assert resp.json()["data"]["session_id"] is None
    assert set(client.store._sessions) == before
    assert fake.calls == []  # no authorization URL was built
    # The probe still answers 503 when OIDC is not configured.
    client2 = _make_client(tmp_path, monkeypatch)
    before2 = set(client2.store._sessions)
    resp2 = client2.get("/api/auth/login", follow_redirects=False)
    assert resp2.status_code == 503
    assert set(client2.store._sessions) == before2


def test_login_start_without_session_id_redirects(tmp_path, monkeypatch):
    """The /signin button with no stored session id: GET
    /api/auth/login?start=1 starts a real login — 302 to the
    provider, a session created and bound with state/nonce/PKCE —
    instead of the bare probe's 200 JSON. Unconfigured OIDC still
    fails closed with 503 and creates nothing.
    """
    fake = FakeOidcClient()
    client = _make_client(
        tmp_path, monkeypatch, oidc_client=fake,
    )
    before = set(client.store._sessions)
    resp = client.get(
        "/api/auth/login", params={"start": "1"},
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.text
    assert resp.headers["location"].startswith(
        "https://tailproof-test.eu.auth0.com/authorize?"
    )
    after = set(client.store._sessions)
    assert len(after - before) == 1
    session_id = next(iter(after - before))
    state = fake.calls[0][1]
    assert state.split(".", 1)[0] == session_id
    stored = client.store.get_session(session_id)
    assert stored is not None
    assert stored["oidc_state"] == state
    assert stored["oidc_nonce"]
    assert stored["oidc_code_verifier"] == "verifier-1"
    # Fail-closed: an unconfigured deployment still 503s on a
    # start, and creates nothing.
    client2 = _make_client(tmp_path, monkeypatch)
    before2 = set(client2.store._sessions)
    resp2 = client2.get(
        "/api/auth/login", params={"start": "1"},
        follow_redirects=False,
    )
    assert resp2.status_code == 503
    assert set(client2.store._sessions) == before2


def test_login_start_adopts_client_minted_session_id(
    tmp_path, monkeypatch,
):
    """Fresh browser, no stored session: the /signin button mints
    a UUID client-side and passes it with start=1. The backend
    adopts it as the new session's id, so the ?auth=linked return
    trip can confirm the login through the id the browser stored.
    Full round trip: the callback binds the tenant and /me
    confirms it under that id.
    """
    fake = FakeOidcClient()
    client = _make_client(
        tmp_path, monkeypatch, oidc_client=fake,
    )
    minted = str(uuid.uuid4())
    resp = client.get(
        "/api/auth/login",
        params={"session_id": minted, "start": "1"},
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.text
    adopted = minted
    assert adopted in client.store._sessions
    state = fake.calls[0][1]
    assert state.split(".", 1)[0] == adopted
    # The callback with the stored state binds the tenant.
    resp = client.get(
        "/api/auth/callback",
        params={"code": "auth-code", "state": state},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["location"] == (
        "http://localhost:3000?auth=linked"
    )
    session = client.store.get_session(adopted)
    assert session["tenant_id"] == (
        "oidc:tailproof-test.eu.auth0.com:auth0|user-123"
    )
    me = client.get(
        "/api/auth/me", params={"session_id": minted}
    ).json()["data"]
    assert me["authenticated"] is True
    assert me["tenant_id"] == session["tenant_id"]


def test_login_start_with_malformed_session_id_mints_server_id(
    tmp_path, monkeypatch,
):
    """A junk session_id on a login start can never choose the
    session key: the backend falls back to a server-minted id
    and still redirects.
    """
    fake = FakeOidcClient()
    client = _make_client(
        tmp_path, monkeypatch, oidc_client=fake,
    )
    resp = client.get(
        "/api/auth/login",
        params={"session_id": "not-a-uuid", "start": "1"},
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.text
    assert "not-a-uuid" not in client.store._sessions
    state = fake.calls[0][1]
    session_id = state.split(".", 1)[0]
    assert session_id != "not-a-uuid"
    assert client.store.get_session(session_id) is not None


def test_logout_without_session_id_creates_no_session(
    tmp_path, monkeypatch,
):
    """M-10 residual (B5), logout half: logging out with no
    stored session is a no-op that mints no session.
    """
    client = _make_client(tmp_path, monkeypatch)
    before = set(client.store._sessions)
    resp = client.post("/api/auth/logout", json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["authenticated"] is False
    assert set(client.store._sessions) == before
    resp = client.post(
        "/api/auth/logout", json={"session_id": "no-such-session"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["session_id"] == "no-such-session"
    assert set(client.store._sessions) == before


def test_login_callback_sets_the_session_tenant(tmp_path, monkeypatch):
    fake = FakeOidcClient()
    client = _make_client(
        tmp_path, monkeypatch, oidc_client=fake,
    )
    # A client without OIDC config still uses the injected client.
    # M-10 residual (B5): a login start supplies the stored
    # session id — a bare GET is the availability probe now and
    # creates no session.
    from backend.store import new_session

    session = new_session()
    client.store.save_session(session)
    resp = client.get(
        "/api/auth/login",
        params={"session_id": session["session_id"]},
        follow_redirects=False,
    )
    assert resp.status_code == 302, resp.text
    assert resp.headers["location"].startswith(
        "https://tailproof-test.eu.auth0.com/authorize?"
    )
    # The login stored state/nonce/verifier on the supplied
    # session; the state embeds that session's id.
    state = fake.calls[0][1]
    assert state.split(".", 1)[0] == session["session_id"]
    stored = client.store.get_session(session["session_id"])
    assert stored is not None
    assert stored["oidc_state"] == state
    assert stored["oidc_nonce"]
    assert stored["oidc_code_verifier"] == "verifier-1"
    # The callback with the stored state binds the tenant.
    resp = client.get(
        "/api/auth/callback",
        params={"code": "auth-code", "state": state},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["location"] == (
        "http://localhost:3000?auth=linked"
    )
    session = client.store.get_session(stored["session_id"])
    assert session["tenant_id"] == (
        "oidc:tailproof-test.eu.auth0.com:auth0|user-123"
    )
    assert "oidc_state" not in session
    # /me reflects the login; logout clears it.
    me = client.get(
        "/api/auth/me", params={"session_id": stored["session_id"]}
    ).json()["data"]
    assert me["authenticated"] is True
    assert me["tenant_id"] == session["tenant_id"]
    out = client.post(
        "/api/auth/logout",
        json={"session_id": stored["session_id"]},
    ).json()["data"]
    assert out["authenticated"] is False
    assert client.store.get_session(
        stored["session_id"]
    ).get("tenant_id") is None


def test_callback_with_a_wrong_state_does_not_log_in(tmp_path, monkeypatch):
    fake = FakeOidcClient()
    client = _make_client(tmp_path, monkeypatch, oidc_client=fake)
    resp = client.get(
        "/api/auth/callback",
        params={"code": "auth-code", "state": "no-such-session.xyz"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["location"] == "http://localhost:3000?auth=error"
    assert fake.calls == []  # no exchange ever happened


def test_me_is_anonymous_without_a_session(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    me = client.get("/api/auth/me").json()["data"]
    assert me["authenticated"] is False
    assert me["tenant_id"] is None


# -- link-code issuance on the authenticated public surface ----------------------

def test_issue_link_code_gates(tmp_path, monkeypatch):
    # Disabled surface denies even a valid key.
    client = _make_client(
        tmp_path, monkeypatch, public_api_enabled=False,
        link_secret=SECRET,
    )
    resp = client.post(
        "/api/identity/telegram-link",
        headers={"Authorization": "Bearer secret-a"},
    )
    assert resp.status_code == 403
    # Enabled surface needs a valid key.
    client = _make_client(
        tmp_path, monkeypatch, public_api_enabled=True,
        link_secret=SECRET,
    )
    assert client.post("/api/identity/telegram-link").status_code == 401
    assert client.post(
        "/api/identity/telegram-link",
        headers={"Authorization": "Bearer wrong"},
    ).status_code == 401
    # No link secret configured: denied, not open.
    client = _make_client(
        tmp_path, monkeypatch, public_api_enabled=True, link_secret="",
    )
    assert client.post(
        "/api/identity/telegram-link",
        headers={"Authorization": "Bearer secret-a"},
    ).status_code == 503
    # Valid call issues a verifiable code for the caller's tenant.
    client = _make_client(
        tmp_path, monkeypatch, public_api_enabled=True,
        link_secret=SECRET,
    )
    resp = client.post(
        "/api/identity/telegram-link",
        headers={"Authorization": "Bearer secret-a"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()["data"]
    assert data["tenant_id"] == "tenant-a"
    assert data["expires_in_s"] == LINK_CODE_TTL_S
    assert verify_telegram_link_code(data["code"], SECRET) == "tenant-a"
    # The per-tenant creation limit applies (20/hour): the 21st
    # issuance in the hour is refused, like task creation.
    for _ in range(19):
        assert client.post(
            "/api/identity/telegram-link",
            headers={"Authorization": "Bearer secret-a"},
        ).status_code == 201
    assert client.post(
        "/api/identity/telegram-link",
        headers={"Authorization": "Bearer secret-a"},
    ).status_code == 429
