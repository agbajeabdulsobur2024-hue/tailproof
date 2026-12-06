"""Master closure — public API enablement: authenticated web access.

Covers the approved enablement track over the FastAPI app with a
fake engine runner and a fake baseline collector (zero live
CoinGecko calls): an Auth0-authenticated web session (server-side
session record carrying the tenant_id set by the validated OIDC
callback) can use the same tenant-isolated task / subscription
surface as an API-key bearer token, under the same decision-6
gate. The 14 acceptance tests map to the test names below:

 1. web session creates a task            -> test_01_web_session_creates_task
 2. retrieves the task                    -> test_02_web_session_retrieves_task
 3. progress + result                     -> test_03_task_progress_and_result
 4. continues a permitted task            -> test_04_continue_permitted_task
 5. cancels a permitted task              -> test_05_cancel_permitted_task
 6. creates a subscription                -> test_06_web_session_creates_subscription
 7. pauses and resumes it                 -> test_07_pause_and_resume_subscription
 8. cancels it                            -> test_08_cancel_subscription
 9. reload restores existing records      -> test_09_reload_restores_records
10. User A cannot access User B's records -> test_10_cross_tenant_isolation
11. unauthenticated requests denied       -> test_11_unauthenticated_denied
12. invalid / revoked API keys denied     -> test_12_invalid_and_revoked_keys_denied
13. authorised external integrations work -> test_13_api_key_integration_still_works
14. missing configuration fails safely    -> test_14_missing_configuration_fails_safe

Sessions in these tests are seeded directly on the server-side
store with a tenant_id — in production that field is set only by
the OIDC callback after full ID-token validation (signature,
iss, aud, exp, nonce, PKCE, state); the session id is never
trusted on its own. The fake OIDC secret below is a test-only
placeholder, never a real credential.
"""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from backend.auth import TenantRateLimiter, resolve_session_principal
from backend.config import BackendConfig
from backend.main import create_app
from backend.monitoring import extract_observation
from backend.monitor_service import MonitorService
from backend.public_api import PublicServices
from backend.store import MemoryStore, new_session
from backend.task_service import TaskService
from test_api import JOB_MINT, _fake_report, _fake_runner, _test_config
from test_ws6_interfaces import AUTH_A, AUTH_B

ISSUER = "https://tailproof.eu.auth0.com/"
CLIENT_ID = "F1PlSMJ1bNPTGH2jfnfuBlWPbUoNZhRn"
REDIRECT_URI = "https://tailproof-production.up.railway.app/api/auth/callback"
# Test-only placeholder, never a real credential.
TEST_OIDC_SECRET = "test-only-placeholder-secret"

TENANT_A = "oidc:tailproof.eu.auth0.com:auth0|user-a"
TENANT_B = "oidc:tailproof.eu.auth0.com:auth0|user-b"
OBJECTIVE = f"Investigate {JOB_MINT}"


class _FakeCollector:
    """One collected baseline observation, built from the fake report."""

    def __init__(self, report):
        self._report = report

    def collect(self, subscription):
        return {
            "status": "collected",
            "observation": extract_observation(
                self._report,
                subscription_id=subscription["subscription_id"],
                owner=subscription["owner"],
                investigation_id="inv-1",
                observed_at="2026-12-05T00:00:00Z",
            ),
        }


def _papi_config(tmp_path, *, enabled=True, api_keys=None,
                 oidc_secret=TEST_OIDC_SECRET) -> BackendConfig:
    base = _test_config(tmp_path)
    return dataclasses.replace(
        base,
        api_keys=(
            {"tenant-a": "secret-a", "tenant-b": "secret-b"}
            if api_keys is None else api_keys
        ),
        public_api_enabled=enabled,
        oidc_issuer=ISSUER,
        oidc_client_id=CLIENT_ID,
        oidc_client_secret=oidc_secret,
        oidc_redirect_uri=REDIRECT_URI,
    )


def _make_client(tmp_path, *, store=None, enabled=True, api_keys=None,
                 oidc_secret=TEST_OIDC_SECRET, rate_limit=None):
    """App with run_task=None: tasks stay queued, nothing runs the
    engine — deterministic, zero CoinGecko calls. The fake
    collector gives subscriptions a complete baseline."""
    store = store if store is not None else MemoryStore()
    service = TaskService(store)
    fake_monitor = MonitorService(
        store, service, collector=_FakeCollector(_fake_report(JOB_MINT)),
    )
    limiter = (
        TenantRateLimiter(limit=rate_limit, window_s=3600)
        if rate_limit is not None else None
    )
    public_services = PublicServices(
        store=store, tasks=service, monitor=fake_monitor,
        run_task=None, rate_limiter=limiter,
    )
    app = create_app(
        config=_papi_config(
            tmp_path, enabled=enabled, api_keys=api_keys,
            oidc_secret=oidc_secret,
        ),
        store=store, engine_runner=_fake_runner,
        monitor_service=fake_monitor, public_services=public_services,
    )
    client = TestClient(app)
    client.store = store
    client.task_service = app.state.task_service
    return client


def _login_session(store, tenant_id: str) -> str:
    """A server-side session as the OIDC callback leaves it:
    tenant_id set, nothing else trusted."""
    session = new_session()
    session["tenant_id"] = tenant_id
    store.save_session(session)
    return session["session_id"]


@pytest.fixture()
def client(tmp_path):
    return _make_client(tmp_path)


@pytest.fixture()
def sessions(client):
    return {
        "a": _login_session(client.store, TENANT_A),
        "b": _login_session(client.store, TENANT_B),
        "anon": new_session()["session_id"],
    }


@pytest.fixture()
def session_a(client, sessions):
    return {"X-Session-Id": sessions["a"]}


def _create_task(client, headers, objective=OBJECTIVE):
    resp = client.post(
        "/api/tasks", json={"objective": objective}, headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def _create_subscription(client, headers, mint=JOB_MINT):
    resp = client.post(
        "/api/subscriptions",
        json={
            "mint": mint,
            "conditions": [
                {"type": "price_change_pct", "threshold_pct": 50.0}
            ],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def _drive_to_completed(client, task_id: str) -> dict:
    """Drive a queued task to completed through the real state
    machine (claim -> planning -> validating -> executing ->
    evaluating -> completed) with a stored result."""
    service = client.task_service
    claimed = service.claim_task(task_id, "test-worker")
    assert claimed is not None
    for state in ("validating", "executing", "evaluating"):
        service.transition(task_id, state)
    return service.complete_task(task_id, "test-worker", result={
        "summary": "stored test result",
        "classification": {"completion": {"status": "complete"}},
        "evidence_refs": ["ev-1"],
    })


# -- (1) authenticated web user creates a task -------------------------------

def test_01_web_session_creates_task(client, session_a):
    task = _create_task(client, session_a)
    assert task["owner"] == TENANT_A
    assert task["state"] == "queued"
    assert task["objective"] == OBJECTIVE
    # Validation: an empty objective is a caller error, not a task.
    resp = client.post(
        "/api/tasks", json={"objective": "  "}, headers=session_a,
    )
    assert resp.status_code == 422


def test_01b_session_id_query_param_authenticates(client, sessions):
    resp = client.post(
        "/api/tasks",
        json={"objective": OBJECTIVE},
        params={"session_id": sessions["a"]},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["data"]["owner"] == TENANT_A


# -- (2) retrieves the task --------------------------------------------------

def test_02_web_session_retrieves_task(client, session_a):
    task = _create_task(client, session_a)
    resp = client.get(f"/api/tasks/{task['task_id']}", headers=session_a)
    assert resp.status_code == 200
    assert resp.json()["data"]["task_id"] == task["task_id"]
    listed = client.get("/api/tasks", headers=session_a)
    assert listed.status_code == 200
    assert [t["task_id"] for t in listed.json()["data"]] == [task["task_id"]]


# -- (3) progress and results -------------------------------------------------

def test_03_task_progress_and_result(client, session_a):
    task = _create_task(client, session_a)
    task_id = task["task_id"]
    progress = client.get(
        f"/api/tasks/{task_id}/progress", headers=session_a,
    )
    assert progress.status_code == 200
    assert progress.json()["data"]["state"] == "queued"
    # A running/queued task has no result yet: 409, never a
    # fabricated partial report.
    result = client.get(f"/api/tasks/{task_id}/result", headers=session_a)
    assert result.status_code == 409
    _drive_to_completed(client, task_id)
    result = client.get(f"/api/tasks/{task_id}/result", headers=session_a)
    assert result.status_code == 200
    assert result.json()["data"]["result"]["summary"] == "stored test result"
    evidence = client.get(
        f"/api/tasks/{task_id}/evidence", headers=session_a,
    )
    assert evidence.status_code == 200
    assert evidence.json()["data"]["evidence_refs"] == ["ev-1"]


# -- (4) continues a permitted task -------------------------------------------

def test_04_continue_permitted_task(client, session_a):
    task = _create_task(client, session_a)
    resp = client.post(
        f"/api/tasks/{task['task_id']}/continue", headers=session_a,
    )
    assert resp.status_code == 200, resp.text
    # A needs-input task resumes from its checkpoint.
    parked = _create_task(client, session_a, objective=f"{OBJECTIVE} parked")
    service = client.task_service
    service.claim_task(parked["task_id"], "test-worker")
    service.transition(parked["task_id"], "needs_user_input")
    resp = client.post(
        f"/api/tasks/{parked['task_id']}/continue", headers=session_a,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["state"] == "planning"
    # A terminal task cannot be continued.
    _drive_to_completed(client, task["task_id"])
    resp = client.post(
        f"/api/tasks/{task['task_id']}/continue", headers=session_a,
    )
    assert resp.status_code == 409


# -- (5) cancels a permitted task ----------------------------------------------

def test_05_cancel_permitted_task(client, session_a):
    task = _create_task(client, session_a)
    resp = client.post(
        f"/api/tasks/{task['task_id']}/cancel", headers=session_a,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["state"] == "cancelled"
    # Cancelling a terminal task is a conflict, not a silent no-op.
    resp = client.post(
        f"/api/tasks/{task['task_id']}/cancel", headers=session_a,
    )
    assert resp.status_code == 409


# -- (6) creates a subscription --------------------------------------------------

def test_06_web_session_creates_subscription(client, session_a):
    record = _create_subscription(client, session_a)
    assert record["owner"] == TENANT_A
    assert record["mint"] == JOB_MINT
    assert record["state"] == "active"
    assert record["baseline_status"] == "complete"
    # Validation: a malformed mint is a caller error.
    resp = client.post(
        "/api/subscriptions", json={"mint": "not-a-mint"},
        headers=session_a,
    )
    assert resp.status_code == 422


# -- (7) pauses and resumes it --------------------------------------------------

def test_07_pause_and_resume_subscription(client, session_a):
    record = _create_subscription(client, session_a)
    sub_id = record["subscription_id"]
    paused = client.post(
        f"/api/subscriptions/{sub_id}/pause", headers=session_a,
    )
    assert paused.status_code == 200, paused.text
    assert paused.json()["data"]["state"] == "paused"
    resumed = client.post(
        f"/api/subscriptions/{sub_id}/resume", headers=session_a,
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["state"] == "active"


# -- (8) cancels it ----------------------------------------------------------------

def test_08_cancel_subscription(client, session_a):
    record = _create_subscription(client, session_a)
    sub_id = record["subscription_id"]
    cancelled = client.post(
        f"/api/subscriptions/{sub_id}/cancel", headers=session_a,
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["state"] == "cancelled"
    # A cancelled subscription cannot be paused or resumed.
    assert client.post(
        f"/api/subscriptions/{sub_id}/pause", headers=session_a,
    ).status_code == 409
    assert client.post(
        f"/api/subscriptions/{sub_id}/resume", headers=session_a,
    ).status_code == 409


# -- (9) reload restores existing records ----------------------------------------

def test_09_reload_restores_records(tmp_path, client, session_a):
    task = _create_task(client, session_a)
    record = _create_subscription(client, session_a)
    # A fresh app over the same (durable) store — the reload path —
    # restores both records for the same session.
    reloaded = _make_client(tmp_path, store=client.store)
    got_task = reloaded.get(
        f"/api/tasks/{task['task_id']}", headers=session_a,
    )
    assert got_task.status_code == 200
    assert got_task.json()["data"]["objective"] == OBJECTIVE
    got_sub = reloaded.get(
        f"/api/subscriptions/{record['subscription_id']}",
        headers=session_a,
    )
    assert got_sub.status_code == 200
    assert got_sub.json()["data"]["state"] == "active"
    listed = reloaded.get("/api/tasks", headers=session_a)
    assert task["task_id"] in [t["task_id"] for t in listed.json()["data"]]


# -- (10) User A cannot access User B's resources ---------------------------------

def test_10_cross_tenant_isolation(client, sessions):
    headers_a = {"X-Session-Id": sessions["a"]}
    headers_b = {"X-Session-Id": sessions["b"]}
    task = _create_task(client, headers_a)
    record = _create_subscription(client, headers_a)
    # Foreign ids are unknown (404), never forbidden — existence
    # must not leak across tenants.
    assert client.get(
        f"/api/tasks/{task['task_id']}", headers=headers_b,
    ).status_code == 404
    assert client.get(
        f"/api/subscriptions/{record['subscription_id']}",
        headers=headers_b,
    ).status_code == 404
    assert client.post(
        f"/api/tasks/{task['task_id']}/cancel", headers=headers_b,
    ).status_code == 404
    assert client.post(
        f"/api/subscriptions/{record['subscription_id']}/cancel",
        headers=headers_b,
    ).status_code == 404
    # Lists are owner-scoped, never global.
    assert client.get("/api/tasks", headers=headers_b).json()["data"] == []
    assert client.get(
        "/api/subscriptions", headers=headers_b,
    ).json()["data"] == []
    # Unknown ids are indistinguishable from foreign ones.
    assert client.get(
        "/api/tasks/does-not-exist", headers=headers_a,
    ).status_code == 404
    # The API-key tenant is a different tenant from the web user.
    assert client.get(
        f"/api/tasks/{task['task_id']}",
        headers=AUTH_A,
    ).status_code == 404


# -- (11) unauthenticated requests denied --------------------------------------------

def test_11_unauthenticated_denied(client, sessions):
    task = _create_task(client, {"X-Session-Id": sessions["a"]})
    # No credential at all.
    assert client.get(f"/api/tasks/{task['task_id']}").status_code == 401
    assert client.post(
        "/api/tasks", json={"objective": OBJECTIVE},
    ).status_code == 401
    assert client.get("/api/tasks").status_code == 401
    # An anonymous session (no tenant_id) authenticates nobody.
    anon = {"X-Session-Id": sessions["anon"]}
    assert client.get("/api/tasks", headers=anon).status_code == 401
    # An unknown session id authenticates nobody.
    assert client.get(
        "/api/tasks", headers={"X-Session-Id": "no-such-session"},
    ).status_code == 401
    # A non-bearer Authorization header is not a credential.
    assert client.get(
        "/api/tasks", headers={"Authorization": "Basic abc"},
    ).status_code == 401


def test_11b_disabled_surface_denies_valid_session_and_key(tmp_path):
    disabled = _make_client(tmp_path, enabled=False)
    session_id = _login_session(disabled.store, TENANT_A)
    headers = {"X-Session-Id": session_id}
    assert disabled.get("/api/tasks", headers=headers).status_code == 403
    assert disabled.get(
        "/api/tasks",
        headers=AUTH_A,
    ).status_code == 403
    assert disabled.post(
        "/api/tasks", json={"objective": OBJECTIVE}, headers=headers,
    ).status_code == 403


# -- (12) invalid and revoked API keys denied ------------------------------------------

def test_12_invalid_and_revoked_keys_denied(tmp_path, client):
    assert client.get(
        "/api/tasks", headers={"Authorization": "Bearer <redacted>"},
    ).status_code == 401
    assert client.get(
        "/api/tasks", headers={"Authorization": "Bearer <redacted>"},
    ).status_code == 401
    # Revocation = the key is removed from the configuration and
    # the service restarts: rebuild the app without tenant-a's key.
    revoked = _make_client(
        tmp_path, store=client.store, api_keys={"tenant-b": "secret-b"},
    )
    assert revoked.get(
        "/api/tasks", headers=AUTH_A,
    ).status_code == 401
    # The surviving tenant's key still works.
    assert revoked.get(
        "/api/tasks", headers=AUTH_B,
    ).status_code == 200


# -- (13) authorised external integrations continue working ------------------------------



def test_13_api_key_integration_still_works(client):
    key_a = AUTH_A
    task = _create_task(client, key_a)
    assert task["owner"] == "tenant-a"
    resp = client.get(f"/api/tasks/{task['task_id']}", headers=key_a)
    assert resp.status_code == 200
    record = _create_subscription(client, key_a)
    assert record["owner"] == "tenant-a"
    assert client.post(
        f"/api/subscriptions/{record['subscription_id']}/pause",
        headers=key_a,
    ).status_code == 200
    assert client.post(
        f"/api/subscriptions/{record['subscription_id']}/resume",
        headers=key_a,
    ).status_code == 200
    assert client.post(
        f"/api/subscriptions/{record['subscription_id']}/cancel",
        headers=key_a,
    ).status_code == 200
    assert client.post(
        f"/api/tasks/{task['task_id']}/cancel", headers=key_a,
    ).status_code == 200
    # The telegram-link route shares the same gate.
    resp = client.post(
        "/api/identity/telegram-link", headers=key_a,
    )
    # Linking is unconfigured in this test app (no link secret),
    # so the authenticated call reaches the 503, not a 401/403.
    assert resp.status_code == 503


def test_13b_api_key_takes_precedence_over_session(client, sessions):
    both = {**AUTH_A, "X-Session-Id": sessions["a"]}
    task = _create_task(client, both)
    assert task["owner"] == "tenant-a"


# -- (14) missing configuration fails safely ----------------------------------------------

def test_14_missing_configuration_fails_safe(tmp_path):
    # Enabled but no keys and no OIDC secret: nothing
    # authenticates, and login reports itself unconfigured.
    bare = _make_client(tmp_path, api_keys={}, oidc_secret="")
    assert bare.get("/health").json()["public_api"] == {
        "enabled": True,
        "keys_configured": 0,
        "oidc_configured": False,
    }
    assert bare.get("/api/tasks").status_code == 401
    assert bare.get("/api/auth/login").status_code == 503
    # A session recorded while OIDC was configured stops working
    # once the OIDC configuration (secret included) is removed.
    session_id = _login_session(bare.store, TENANT_A)
    assert bare.get(
        "/api/tasks", headers={"X-Session-Id": session_id},
    ).status_code == 401


def test_health_reports_public_api_without_secrets(client):
    body = client.get("/health").json()
    assert body["public_api"] == {
        "enabled": True,
        "keys_configured": 2,
        "oidc_configured": True,
    }
    assert "secret-a" not in str(body)
    assert TEST_OIDC_SECRET not in str(body)


def test_rate_limit_is_enforced_per_tenant(tmp_path):
    limited = _make_client(tmp_path, rate_limit=2)
    session_id = _login_session(limited.store, TENANT_A)
    headers = {"X-Session-Id": session_id}
    _create_task(limited, headers)
    _create_task(limited, headers, objective=f"{OBJECTIVE} 2")
    resp = limited.post(
        "/api/tasks", json={"objective": f"{OBJECTIVE} 3"},
        headers=headers,
    )
    assert resp.status_code == 429


# -- session principal resolution (unit level) -------------------------------------

def test_resolve_session_principal_requires_a_tenant():
    store = MemoryStore()
    assert resolve_session_principal(store, None) is None
    assert resolve_session_principal(store, "no-such-session") is None
    anon = new_session()
    store.save_session(anon)
    assert resolve_session_principal(store, anon["session_id"]) is None
    session = new_session()
    session["tenant_id"] = TENANT_A
    store.save_session(session)
    principal = resolve_session_principal(store, session["session_id"])
    assert principal is not None
    assert principal.tenant_id == TENANT_A
    # The audit label never carries the session id.
    assert session["session_id"] not in principal.key_id
