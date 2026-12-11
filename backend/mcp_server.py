"""WS6 — MCP server (agent spec §13.4, governing spec §9,
founder decision 6, FD-2026-12-04-05; decision 7 confirms MCP
implementation under WS6, subject to the decision-6 gate).

A bounded, typed MCP surface over the SAME authorized operations
as the public API (``backend/public_api.py``): the same task and
tool contracts, the same principals, the same tenant isolation,
the same per-tenant limits. The agent gains no broader access
simply because it was invoked through MCP.

Transport: newline-delimited JSON-RPC 2.0 over stdio (the
standard local-MCP shape — no new dependencies, $0). Methods:
``initialize``, ``ping``, ``tools/list``, ``tools/call``.
Notifications (``notifications/initialized`` and friends) are
acknowledged with no response.

Authorisation (decision 6): the server process authenticates
once at startup from ``TAILPROOF_MCP_API_KEY`` — a bearer token
that must authenticate against the same configured keys as the
API (``backend.auth.ApiKeyAuthenticator``). The resulting
principal (one tenant) owns every task, subscription and event
the server touches. Two gates, in order, on every tool call:
the public surface must be enabled
(``TAILPROOF_PUBLIC_API_ENABLED=1``) AND the server must hold a
valid principal. A disabled surface or a missing/invalid key
denies every tool — the mechanism is implemented and verified,
public exposure stays off until the founder approves the
authentication provider AND enables it.

Tools (bounded, typed — no shell, no SQL, no filesystem, no
unrestricted RPC, no wallet signing anywhere in this module):

- ``create_task`` — submit a natural-language objective.
- ``get_task_status`` — state + §13.2 progress for an owned task.
- ``get_task_result`` — the stored result/report.
- ``get_task_evidence`` — evidence refs + entries + claims.
- ``list_tasks`` — the caller's own tasks only.
- ``continue_task`` — resume a permitted task.
- ``cancel_task`` — cancel an owned task.
- ``list_subscriptions`` / ``list_events`` — the caller's own
  monitoring state.
"""

from __future__ import annotations

import json
import sys

from backend.auth import (
    ApiKeyAuthenticator,
    AuthError,
    Principal,
    load_api_keys_from_env,
)
from backend.public_api import (
    PublicError,
    PublicServices,
    cancel_task_op,
    continue_task_op,
    create_task_op,
    get_event_op,
    get_task_evidence_op,
    get_task_op,
    get_task_progress_op,
    get_task_result_op,
    list_events_op,
    list_subscriptions_op,
    list_tasks_op,
)

SERVER_NAME = "tailproof"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2024-11-05"


def _tool(name: str, description: str, properties: dict,
          required: list[str]) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


TOOLS: list[dict] = [
    _tool(
        "create_task",
        "Submit a natural-language token-investigation objective. "
        "Returns the created task; the investigation runs in the "
        "background — poll get_task_status for progress.",
        {
            "objective": {
                "type": "string",
                "description": (
                    "Natural-language objective, e.g. "
                    "'Investigate <mint>'."
                ),
            },
            "idempotency_key": {
                "type": "string",
                "description": (
                    "Optional caller key: a repeat create with the "
                    "same key returns the original task."
                ),
            },
        },
        ["objective"],
    ),
    _tool(
        "get_task_status",
        "Task state and §13.2 progress: stage, purpose, completed "
        "actions, source availability, waiting state, remaining "
        "budget. Never exposes chain-of-thought.",
        {"task_id": {"type": "string"}},
        ["task_id"],
    ),
    _tool(
        "get_task_result",
        "The stored task result/report. A running task has no "
        "result yet (error, not a fabricated report).",
        {"task_id": {"type": "string"}},
        ["task_id"],
    ),
    _tool(
        "get_task_evidence",
        "Evidence details for a task: evidence references, stored "
        "evidence entries, and the report-level classification.",
        {"task_id": {"type": "string"}},
        ["task_id"],
    ),
    _tool(
        "list_tasks",
        "The caller's own tasks only, newest first. Never global.",
        {
            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            "state": {"type": "string"},
        },
        [],
    ),
    _tool(
        "continue_task",
        "Resume a permitted task from its checkpoint. A "
        "needs-input task re-runs and parks again unless new "
        "information is supplied in a fresh task.",
        {"task_id": {"type": "string"}},
        ["task_id"],
    ),
    _tool(
        "cancel_task",
        "Cancel an owned task. A cancelled task executes no "
        "further actions.",
        {"task_id": {"type": "string"}},
        ["task_id"],
    ),
    _tool(
        "list_subscriptions",
        "The caller's own monitoring subscriptions only.",
        {
            "state": {"type": "string"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
        },
        [],
    ),
    _tool(
        "list_events",
        "The caller's own monitoring events, newest first, with "
        "each event's related follow-up investigation.",
        {
            "subscription_id": {"type": "string"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
        },
        [],
    ),
    _tool(
        "get_event",
        "One owned monitoring event with its related follow-up "
        "investigation.",
        {"event_id": {"type": "string"}},
        ["event_id"],
    ),
]

_TOOLS_BY_NAME = {t["name"]: t for t in TOOLS}


class MCPServer:
    """JSON-RPC 2.0 MCP server over :class:`PublicServices`.

    ``principal`` is the startup-authenticated tenant (or None
    when no valid ``TAILPROOF_MCP_API_KEY`` was presented — the
    server then denies every tool). ``public_api_enabled`` is
    the master switch: a disabled surface denies every tool
    even for a valid principal.
    """

    def __init__(self, services: PublicServices, *,
                 principal: Principal | None,
                 public_api_enabled: bool) -> None:
        self.services = services
        self.principal = principal
        self.public_api_enabled = public_api_enabled

    # -- gating ---------------------------------------------------------

    def _require_access(self) -> Principal:
        """Both gates, in order: enabled surface, then a valid
        principal. Raises AuthError (mapped to a JSON-RPC
        error); the caller never reaches an operation denied."""
        if not self.public_api_enabled:
            raise AuthError(
                "The public API/MCP surface is not enabled on "
                "this deployment.",
                status=403,
            )
        if self.principal is None:
            raise AuthError(
                "MCP is not authenticated: no valid "
                "TAILPROOF_MCP_API_KEY was presented at startup.",
                status=401,
            )
        return self.principal

    # -- JSON-RPC ---------------------------------------------------------

    def handle_request(self, request: dict) -> dict | None:
        """Handle one JSON-RPC request dict; return the response
        dict, or None for a notification (no response). Malformed
        input (not a dict / no method) returns a -32600 error
        response when an id can be recovered."""
        if not isinstance(request, dict):
            return _error_response(None, -32600, "Invalid Request")
        method = request.get("method")
        request_id = request.get("id")
        is_notification = "id" not in request
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                self._require_access()
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._call_tool(request.get("params") or {})
            elif isinstance(method, str) and method.startswith(
                "notifications/"
            ):
                return None
            else:
                return _error_response(
                    request_id, -32601,
                    f"Method not found: {method}",
                )
        except AuthError as exc:
            return _error_response(
                request_id, -32001, str(exc),
                data={"status": exc.status},
            )
        except PublicError as exc:
            return _error_response(
                request_id, -32000, str(exc),
                data={"status": exc.status},
            )
        except Exception as exc:  # noqa: BLE001 - JSON-RPC must answer
            return _error_response(
                request_id, -32603,
                f"Internal error: {exc.__class__.__name__}",
            )
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _call_tool(self, params: dict) -> dict:
        """Dispatch one tools/call to the shared public ops."""
        principal = self._require_access()
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise PublicError(
                "tools/call arguments must be an object", status=422
            )
        tool = _TOOLS_BY_NAME.get(name)
        if tool is None:
            raise PublicError(f"unknown tool: {name}", status=404)
        services = self.services
        if name == "create_task":
            data = create_task_op(
                services, principal,
                arguments.get("objective") or "",
                idempotency_key=arguments.get("idempotency_key"),
                source="mcp",
            )
        elif name == "get_task_status":
            task = get_task_op(
                services, principal, arguments.get("task_id") or ""
            )
            progress = get_task_progress_op(
                services, principal, arguments.get("task_id") or ""
            )
            data = {"task": task, "progress": progress}
        elif name == "get_task_result":
            data = get_task_result_op(
                services, principal, arguments.get("task_id") or ""
            )
        elif name == "get_task_evidence":
            data = get_task_evidence_op(
                services, principal, arguments.get("task_id") or ""
            )
        elif name == "list_tasks":
            data = {
                "tasks": list_tasks_op(
                    services, principal,
                    limit=arguments.get("limit") or 20,
                    state=arguments.get("state"),
                )
            }
        elif name == "continue_task":
            data = continue_task_op(
                services, principal, arguments.get("task_id") or ""
            )
        elif name == "cancel_task":
            data = cancel_task_op(
                services, principal, arguments.get("task_id") or ""
            )
        elif name == "list_subscriptions":
            data = {
                "subscriptions": list_subscriptions_op(
                    services, principal,
                    state=arguments.get("state"),
                    limit=arguments.get("limit") or 100,
                )
            }
        elif name == "list_events":
            data = {
                "events": list_events_op(
                    services, principal,
                    subscription_id=arguments.get("subscription_id"),
                    limit=arguments.get("limit") or 20,
                )
            }
        elif name == "get_event":
            data = get_event_op(
                services, principal, arguments.get("event_id") or ""
            )
        else:  # pragma: no cover - guarded by _TOOLS_BY_NAME above
            raise PublicError(f"unknown tool: {name}", status=404)
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(data, sort_keys=True),
                }
            ],
            "structuredContent": data,
        }


def _error_response(request_id, code: int, message: str,
                    data: dict | None = None) -> dict:
    error: dict = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": error,
    }


def build_server_from_env(services: PublicServices, *,
                          env=None) -> MCPServer:
    """Build the server with its startup authentication.

    ``TAILPROOF_MCP_API_KEY`` is the bearer token for this MCP
    process; it must authenticate against the configured
    ``TAILPROOF_API_KEYS``. The token value is never logged.
    ``TAILPROOF_PUBLIC_API_ENABLED=1`` is the master switch.
    """
    import os

    source = env if env is not None else os.environ
    authenticator = ApiKeyAuthenticator(
        load_api_keys_from_env(source)
    )
    principal = authenticator.authenticate(
        source.get("TAILPROOF_MCP_API_KEY")
    )
    return MCPServer(
        services,
        principal=principal,
        public_api_enabled=(
            source.get("TAILPROOF_PUBLIC_API_ENABLED") == "1"
        ),
    )


def serve_stdio(server: MCPServer, *,
                stdin=None, stdout=None) -> None:
    """Serve newline-delimited JSON-RPC on stdio until EOF."""
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            stdout.write(json.dumps(
                _error_response(None, -32700, "Parse error")
            ) + "\n")
            stdout.flush()
            continue
        response = server.handle_request(request)
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()


def main(argv: list[str] | None = None) -> int:
    """Standalone MCP server process (``python -m backend.mcp_server``).

    Builds the same store, task service, agent runtime and
    monitor service as the API app (D-30 guard applies: in
    production a reachable PostgreSQL is mandatory), then serves
    stdio. The process authenticates once at startup; a missing
    or invalid ``TAILPROOF_MCP_API_KEY`` does not crash the
    process — the server starts denied and every tool call
    explains why, so a misconfigured deploy is visible, not
    silently open.
    """
    import os

    from backend.agent_service import build_runtime
    from backend.conclusion_revision import revise_stored_conclusion
    from backend.config import load_backend_config
    from backend.investigation_starter import (
        make_investigation_starter,
    )
    from backend.monitor_service import (
        EngineObservationCollector,
        MonitorService,
    )
    from backend.public_api import PublicServices, start_task_run
    from backend.store import create_store
    from backend.task_service import TaskService, recover_tasks

    config = load_backend_config()
    store = create_store(
        config.database_url, require_postgres=config.require_postgres
    )
    recover_tasks(store)
    from backend.engine import run_investigation

    def _on_completed(record, source):
        # R6: re-evaluate the stored conclusion from the latest
        # evidence, preserving history (backend/conclusion_revision.py).
        # The caller persists the record; the prior record is
        # annotated superseded inside the revision.
        if revise_stored_conclusion(store, record, source) is not None:
            store.save_investigation(record)

    runner = make_investigation_starter(
        store,
        lambda mint, pool: run_investigation(mint, pool, config),
        config,
        on_completed=_on_completed,
        # Degraded mode (WS7 gap 46): a budget refusal runs the
        # investigation on Solana evidence instead of failing it.
        degraded_runner=lambda mint, pool, reason: run_investigation(
            mint, pool, config,
            coingecko_blocked=True,
            coingecko_block_reason=reason,
        ),
    )
    task_service = TaskService(store)
    runtime = build_runtime(task_service, store, runner)
    monitor = MonitorService(
        store, task_service,
        collector=EngineObservationCollector(runner, store),
        runtime=runtime,
    )
    services = PublicServices(
        store=store,
        tasks=task_service,
        monitor=monitor,
        run_task=lambda task_id: start_task_run(
            task_service, runtime, task_id, worker_prefix="mcp"
        ),
    )
    server = build_server_from_env(services, env=os.environ)
    serve_stdio(server)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
