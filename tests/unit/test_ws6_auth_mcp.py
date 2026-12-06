"""WS6 — authorisation mechanism + MCP server unit tests.

Covers founder decision 6 (FD-2026-12-04-05) at the mechanism
level: bearer principals bound to a tenant, default deny (a
disabled surface denies even a valid key; no key denies), owner
checks on every operation, no globally listable data, per-tenant
creation limits, and the same model for API and MCP. Zero live
calls: in-process stores, no network.
"""

from __future__ import annotations

import pytest

from backend.agent_service import submit_objective
from backend.auth import (
    ApiKeyAuthenticator,
    AuthError,
    Principal,
    TenantRateLimiter,
    bearer_token,
    load_api_keys_from_env,
    parse_api_keys,
    require_owner,
    require_principal,
)
from backend.mcp_server import MCPServer, TOOLS
from backend.public_api import PublicServices
from backend.store import MemoryStore
from backend.task_service import TaskService

JOB_MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"


# -- key parsing ------------------------------------------------------------

def test_parse_api_keys_valid_and_empty():
    assert parse_api_keys(None) == {}
    assert parse_api_keys("") == {}
    assert parse_api_keys("tenant-a:secret-a, tenant-b:secret-b") == {
        "tenant-a": "secret-a",
        "tenant-b": "secret-b",
    }


def test_parse_api_keys_malformed_raises():
    with pytest.raises(ValueError):
        parse_api_keys("no-colon-here")
    with pytest.raises(ValueError):
        parse_api_keys(":secret-only")
    with pytest.raises(ValueError):
        parse_api_keys("tenant-only:")


# -- F1: last-colon split (OIDC tenant ids contain ":") ---------------------
# OIDC tenant ids are oidc:{host}:{sub}; splitting on the first ":"
# truncated them to "oidc" and made the tail the secret, so an OIDC
# tenant could never be an env API-key tenant.

OIDC_TENANT = "oidc:tailproof.eu.auth0.com:auth0|6b148a066375fb983aaaa90d"


def test_parse_api_keys_oidc_tenant_id():
    assert parse_api_keys(f"{OIDC_TENANT}:secret-oidc") == {
        OIDC_TENANT: "secret-oidc",
    }


def test_parse_api_keys_mixed_plain_and_oidc_tenants():
    assert parse_api_keys(
        f"tenant-a:secret-a, {OIDC_TENANT}:secret-oidc"
    ) == {
        "tenant-a": "secret-a",
        OIDC_TENANT: "secret-oidc",
    }


def test_parse_api_keys_colon_in_secret_raises():
    # A ":" in a secret is undetectable from the string alone (the
    # tenant silently absorbs part of the secret), so the parser
    # fails loudly instead: any colon-bearing tenant that is not a
    # well-formed oidc:{host}:{sub} raises at config load.
    with pytest.raises(ValueError):
        parse_api_keys("tenant-a:secret:with:colons")
    with pytest.raises(ValueError):
        parse_api_keys(f"{OIDC_TENANT}:part1:part2")
    with pytest.raises(ValueError):
        parse_api_keys("custom:a:b:secret")
    with pytest.raises(ValueError):
        parse_api_keys("oidc::auth0|sub:secret")
    with pytest.raises(ValueError):
        parse_api_keys("oidc:tailproof.eu.auth0.com::secret")


def test_load_api_keys_from_env():
    assert load_api_keys_from_env(
        {"TAILPROOF_API_KEYS": "t1:s1"}
    ) == {"t1": "s1"}
    assert load_api_keys_from_env({}) == {}


# -- authenticator ----------------------------------------------------------

def test_authenticator_accepts_configured_key_only():
    auth = ApiKeyAuthenticator({"tenant-a": "secret-a"})
    assert auth.configured
    principal = auth.authenticate("secret-a")
    assert principal is not None
    assert principal.tenant_id == "tenant-a"
    assert auth.authenticate("wrong") is None
    assert auth.authenticate(None) is None
    assert auth.authenticate("") is None


def test_authenticator_without_keys_denies_everything():
    auth = ApiKeyAuthenticator({})
    assert not auth.configured
    assert auth.authenticate("anything") is None


def test_key_id_never_carries_the_secret():
    auth = ApiKeyAuthenticator({"tenant-a": "secret-a"})
    key_id = auth.key_id("tenant-a")
    assert "secret-a" not in key_id
    assert key_id.startswith("tenant-a:")


def test_bearer_token_extraction():
    assert bearer_token("Bearer abc123") == "abc123"
    assert bearer_token("bearer abc123") == "abc123"
    assert bearer_token("Basic abc123") is None
    assert bearer_token("Bearer ") is None
    assert bearer_token(None) is None


# -- gating (decision 6: disabled surface denies even a valid key) ----------

def test_require_principal_disabled_surface_denies_valid_key():
    auth = ApiKeyAuthenticator({"tenant-a": "secret-a"})
    with pytest.raises(AuthError) as excinfo:
        require_principal(
            auth, "Bearer secret-a", public_api_enabled=False
        )
    assert excinfo.value.status == 403


def test_require_principal_enabled_surface_needs_valid_key():
    auth = ApiKeyAuthenticator({"tenant-a": "secret-a"})
    assert require_principal(
        auth, "Bearer secret-a", public_api_enabled=True
    ).tenant_id == "tenant-a"
    with pytest.raises(AuthError) as excinfo:
        require_principal(auth, None, public_api_enabled=True)
    assert excinfo.value.status == 401
    with pytest.raises(AuthError) as excinfo:
        require_principal(
            auth, "Bearer wrong", public_api_enabled=True
        )
    assert excinfo.value.status == 401


def test_require_owner_enforces_tenant():
    principal = Principal(tenant_id="tenant-a", key_id="tenant-a:1")
    require_owner(principal, "tenant-a")  # no raise
    with pytest.raises(AuthError) as excinfo:
        require_owner(principal, "tenant-b")
    assert excinfo.value.status == 403
    with pytest.raises(AuthError):
        require_owner(principal, None)
    with pytest.raises(AuthError):
        require_owner(principal, "")


# -- rate limiter -----------------------------------------------------------

def test_rate_limiter_enforces_per_tenant_limit():
    now = [1000.0]
    limiter = TenantRateLimiter(
        limit=2, window_s=3600, clock=lambda: now[0]
    )
    limiter.check("tenant-a", "task")
    limiter.check("tenant-a", "task")
    with pytest.raises(AuthError) as excinfo:
        limiter.check("tenant-a", "task")
    assert excinfo.value.status == 429
    # Another tenant is unaffected; another operation is unaffected.
    limiter.check("tenant-b", "task")
    limiter.check("tenant-a", "subscription")


def test_rate_limiter_window_expiry():
    now = [1000.0]
    limiter = TenantRateLimiter(
        limit=1, window_s=60, clock=lambda: now[0]
    )
    limiter.check("tenant-a", "task")
    with pytest.raises(AuthError):
        limiter.check("tenant-a", "task")
    now[0] += 61.0
    limiter.check("tenant-a", "task")  # new window: allowed again


# -- MCP server --------------------------------------------------------------

def _mcp_services():
    store = MemoryStore()
    return PublicServices(
        store=store, tasks=TaskService(store), monitor=None,
        run_task=None,
    )


def _mcp_server(*, enabled=True, tenant="tenant-a"):
    services = _mcp_services()
    principal = (
        Principal(tenant_id=tenant, key_id=f"{tenant}:test")
        if tenant else None
    )
    return MCPServer(
        services, principal=principal, public_api_enabled=enabled
    ), services


def test_mcp_initialize_and_ping():
    server, _ = _mcp_server()
    init = server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    )
    assert init["result"]["serverInfo"]["name"] == "tailproof"
    assert init["result"]["protocolVersion"]
    assert server.handle_request(
        {"jsonrpc": "2.0", "id": 2, "method": "ping"}
    )["result"] == {}


def test_mcp_notification_gets_no_response():
    server, _ = _mcp_server()
    assert server.handle_request(
        {"jsonrpc": "2.0", "method": "notifications/initialized"}
    ) is None


def test_mcp_unknown_method_and_malformed_request():
    server, _ = _mcp_server()
    assert server.handle_request(
        {"jsonrpc": "2.0", "id": 3, "method": "bogus/method"}
    )["error"]["code"] == -32601
    assert server.handle_request("not-a-dict")["error"]["code"] == -32600


def test_mcp_tools_list_denied_when_surface_disabled():
    server, _ = _mcp_server(enabled=False)
    resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert resp["error"]["code"] == -32001
    assert resp["error"]["data"]["status"] == 403


def test_mcp_tools_list_denied_without_principal():
    server, _ = _mcp_server(enabled=True, tenant=None)
    resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert resp["error"]["code"] == -32001
    assert resp["error"]["data"]["status"] == 401


def test_mcp_tools_list_bounded_and_typed():
    server, _ = _mcp_server()
    resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    names = [t["name"] for t in resp["result"]["tools"]]
    assert names == [t["name"] for t in TOOLS]
    for tool in resp["result"]["tools"]:
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False


def test_mcp_create_task_uses_same_owner_model_as_api():
    server, services = _mcp_server()
    resp = server.handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {
            "name": "create_task",
            "arguments": {"objective": f"Investigate {JOB_MINT}"},
        },
    })
    assert "error" not in resp
    data = resp["result"]["structuredContent"]
    assert data["owner"] == "tenant-a"
    assert data["state"] == "queued"
    assert data["task_id"]


def test_mcp_cross_tenant_task_is_unknown():
    server, services = _mcp_server()
    # A task owned by another tenant, created directly.
    other = submit_objective(
        services.tasks, f"Investigate {JOB_MINT}", "tenant-b",
        source="api",
    )
    resp = server.handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {
            "name": "get_task_status",
            "arguments": {"task_id": other["task_id"]},
        },
    })
    assert resp["error"]["code"] == -32000
    assert resp["error"]["data"]["status"] == 404


def test_mcp_list_tasks_never_global():
    server, services = _mcp_server()
    submit_objective(
        services.tasks, f"Investigate {JOB_MINT}", "tenant-b",
        source="api",
    )
    server.handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {
            "name": "create_task",
            "arguments": {"objective": f"Investigate {JOB_MINT}"},
        },
    })
    resp = server.handle_request({
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "list_tasks", "arguments": {}},
    })
    tasks = resp["result"]["structuredContent"]["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["owner"] == "tenant-a"


def test_mcp_unknown_tool_is_an_error_not_a_call():
    server, _ = _mcp_server()
    resp = server.handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "delete_everything", "arguments": {}},
    })
    assert resp["error"]["code"] == -32000
    assert resp["error"]["data"]["status"] == 404
