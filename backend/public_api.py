"""WS6 — authorized public operations (agent spec §13.1/§13.4/§14,
governing spec §9, founder decision 6, FD-2026-12-04-05).

This module is the ONE place public task / monitoring / evidence
operations are implemented. The FastAPI routes
(``backend/main.py``) and the MCP server (``backend/mcp_server.py``)
are thin transports over it, so API and MCP invoke the same task
and tool contracts with the same authorisation and permission
model — the agent gains no broader access through MCP.

Authorisation rules (decision 6), enforced here on every
operation, not just at the entry point:

- The caller must present an authenticated :class:`Principal`
  (``backend.auth``); ``principal is None`` is always denied.
- Every record is owned by exactly one tenant
  (``owner == tenant_id``). A foreign id is reported as unknown
  (404), never as forbidden: existence must not leak across
  tenants. An unowned record is never readable.
- Lists are always owner-scoped — there is no globally listable
  investigation, task, subscription or event on this surface.
- Creation is rate-limited per tenant (``backend.auth``).
- The deterministic engine remains the analytical authority and
  the WS1/WS2/WS5 services remain the only writers: this module
  never plans, never investigates, and never invents findings.
"""

from __future__ import annotations

import threading

from backend.agent_service import submit_objective
from backend.monitoring import describe_event
from backend.auth import (
    AuthError,
    Principal,
    TenantRateLimiter,
    require_owner,
)
from backend.progress import build_progress
from backend.task_service import (
    InvalidTransitionError,
    TaskNotFoundError,
    TaskValidationError,
)


class PublicError(RuntimeError):
    """A public-operation failure with an HTTP status.

    404 is used for unknown AND foreign ids alike (no existence
    leak); 409 for a state that cannot perform the operation;
    422 for a malformed request; 503 when a required service
    (e.g. the monitor service) is not configured.
    """

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _require_tenant(principal: Principal | None) -> Principal:
    """Default deny: no principal, no operation."""
    if principal is None:
        raise PublicError(
            "Authentication is required.",
            status=401,
        )
    return principal


def _owned_task(tasks, principal: Principal, task_id: str) -> dict:
    """Fetch a task the principal owns, or 404 (foreign ids are
    indistinguishable from unknown ones)."""
    try:
        task = tasks.get_task(task_id)
    except TaskNotFoundError:
        raise PublicError(f"unknown task: {task_id}", status=404)
    try:
        require_owner(principal, task.get("owner"))
    except AuthError:
        raise PublicError(f"unknown task: {task_id}", status=404)
    return task


def _owned_subscription(monitor, principal: Principal,
                        subscription_id: str) -> dict:
    try:
        record = monitor.get_subscription(subscription_id)
    except KeyError:
        raise PublicError(
            f"unknown subscription: {subscription_id}", status=404
        )
    try:
        require_owner(principal, record.get("owner"))
    except AuthError:
        raise PublicError(
            f"unknown subscription: {subscription_id}", status=404
        )
    return record


def _task_summary(task: dict) -> dict:
    """Public-safe task fields. The checkpoint (working state)
    and the full result are not part of a summary — they are
    served by the progress/result endpoints."""
    return {
        "task_id": task.get("task_id"),
        "state": task.get("state"),
        "objective": task.get("objective"),
        "owner": task.get("owner"),
        "subject": task.get("subject"),
        "success_criteria": task.get("success_criteria"),
        "budgets": task.get("budgets"),
        "source": task.get("source"),
        "created_at": task.get("created_at"),
        "updated_at": task.get("updated_at"),
    }


def start_task_run(task_service, runtime, task_id: str,
                   *, worker_prefix: str = "public") -> None:
    """Run one task in a background thread (WS6 interface runs).

    Claims the specific task and runs it through the WS2
    runtime; a task that is already claimed, terminal, or not
    due is left alone (the claimer runs it). The thread is a
    daemon: it never blocks the request that created the task,
    and a worker crash is WS1 recovery's job, not the caller's.
    """
    worker_id = f"{worker_prefix}-{task_id[:8]}"

    def _run() -> None:
        claimed = task_service.claim_task(task_id, worker_id)
        if claimed is None:
            return
        runtime.run_task(task_id, worker_id)

    thread = threading.Thread(
        target=_run, name=f"task-run-{task_id[:8]}", daemon=True,
    )
    thread.start()


class PublicServices:
    """The services the public operations run over.

    ``run_task`` starts a background runtime run for a task id
    (``start_task_run`` above, bound to the app's runtime); the
    operations never run the runtime inline, so no public
    request blocks on an investigation.
    """

    def __init__(
        self, *, store, tasks, monitor=None, run_task=None,
        rate_limiter: TenantRateLimiter | None = None,
    ) -> None:
        self.store = store
        self.tasks = tasks
        self.monitor = monitor
        self.run_task = run_task
        self.rate_limiter = (
            rate_limiter or TenantRateLimiter()
        )


# -- tasks ---------------------------------------------------------------

def create_task_op(services: PublicServices, principal: Principal | None,
                   objective: str, *,
                   success_criteria: list | None = None,
                   constraints: dict | None = None,
                   budgets: dict | None = None,
                   requested_output: str | None = None,
                   idempotency_key: str | None = None,
                   source: str = "api") -> dict:
    """Create an agent task from a natural-language objective
    (§13.1). The task is owned by the caller's tenant; the
    runtime run starts in the background."""
    principal = _require_tenant(principal)
    if not isinstance(objective, str) or not objective.strip():
        raise PublicError("objective is required", status=422)
    services.rate_limiter.check(principal.tenant_id, "task")
    from backend.agent_budgets import BudgetError

    try:
        task = submit_objective(
            services.tasks,
            objective.strip(),
            principal.tenant_id,
            success_criteria=success_criteria,
            constraints=constraints,
            budgets=budgets,
            requested_output=requested_output,
            source=source,
            idempotency_key=idempotency_key,
        )
    except (BudgetError, TaskValidationError, ValueError) as exc:
        raise PublicError(str(exc), status=422)
    if services.run_task is not None:
        services.run_task(task["task_id"])
    return _task_summary(task)


def list_tasks_op(services: PublicServices,
                  principal: Principal | None,
                  *, limit: int = 20,
                  state: str | None = None) -> list[dict]:
    """List the caller's own tasks only — never global (§13.1,
    decision 6)."""
    principal = _require_tenant(principal)
    limit = max(1, min(int(limit), 100))
    tasks = services.tasks.list_tasks(
        limit=limit, state=state, owner=principal.tenant_id,
    )
    return [_task_summary(t) for t in tasks]


def get_task_op(services: PublicServices, principal: Principal | None,
                task_id: str) -> dict:
    principal = _require_tenant(principal)
    return _task_summary(
        _owned_task(services.tasks, principal, task_id)
    )


def get_task_progress_op(services: PublicServices,
                         principal: Principal | None,
                         task_id: str) -> dict:
    """§13.2 progress view for one owned task."""
    principal = _require_tenant(principal)
    task = _owned_task(services.tasks, principal, task_id)
    actions = services.tasks.list_actions(task_id)
    result = task.get("result") or {}
    return build_progress(
        task, actions,
        classification=result.get("classification"),
    )


def get_task_result_op(services: PublicServices,
                       principal: Principal | None,
                       task_id: str) -> dict:
    """The stored task result/report (§13.1). No result exists
    until the task reaches a terminal or waiting state — a
    running task is 409 with its current state, never a
    fabricated partial report."""
    principal = _require_tenant(principal)
    task = _owned_task(services.tasks, principal, task_id)
    result = task.get("result")
    if result is None:
        raise PublicError(
            f"task {task_id} is {task.get('state')}; no result "
            "is available yet",
            status=409,
        )
    return {
        "task_id": task.get("task_id"),
        "state": task.get("state"),
        "result": result,
    }


def get_task_evidence_op(services: PublicServices,
                         principal: Principal | None,
                         task_id: str) -> dict:
    """Evidence details for one owned task (§13.1): the evidence
    references from the stored task result plus the stored
    investigation report's evidence entries, with the WS3
    classification's claims. Only persisted evidence is ever
    returned; an investigation that has not produced evidence
    yet reports none, never an invented reference."""
    principal = _require_tenant(principal)
    task = _owned_task(services.tasks, principal, task_id)
    result = task.get("result") or {}
    refs = list(result.get("evidence_refs") or [])
    classification = result.get("classification") or {}
    investigation_id = result.get("investigation_id")
    entries: list[dict] = []
    if investigation_id:
        record = services.store.get_investigation(investigation_id)
        if record is not None:
            entries = list(record.get("evidence_entries") or [])
            report = record.get("report") or {}
            for finding in report.get("findings") or []:
                if not isinstance(finding, dict):
                    continue
                for ref in finding.get("evidence_refs") or []:
                    if ref not in refs:
                        refs.append(ref)
            if not classification:
                classification = record.get("classification") or {}
    return {
        "task_id": task.get("task_id"),
        "investigation_id": investigation_id,
        "evidence_refs": refs,
        "evidence_entries": entries,
        "classification": classification,
    }


def continue_task_op(services: PublicServices,
                     principal: Principal | None,
                     task_id: str) -> dict:
    """Resume a permitted task (§13.1). A needs-input task
    resumes from its checkpoint and re-runs; a queued task is
    (re)started; a running task is already running; a terminal
    task cannot resume; a schedule/event-waiting task resumes
    when its schedule/event fires, not via continue."""
    principal = _require_tenant(principal)
    task = _owned_task(services.tasks, principal, task_id)
    state = task.get("state")
    if state in ("completed", "partial", "failed", "cancelled"):
        raise PublicError(
            f"task {task_id} is {state}; a terminal task cannot "
            "be continued",
            status=409,
        )
    if state in ("waiting_for_schedule", "waiting_for_event"):
        raise PublicError(
            f"task {task_id} is {state}; it resumes when its "
            "schedule or event fires, not via continue",
            status=409,
        )
    if state == "needs_user_input":
        try:
            services.tasks.resume_task(task_id, f"public-{task_id[:8]}")
        except (TaskValidationError, InvalidTransitionError) as exc:
            raise PublicError(str(exc), status=409)
    if services.run_task is not None:
        services.run_task(task_id)
    return _task_summary(services.tasks.get_task(task_id))


def cancel_task_op(services: PublicServices,
                   principal: Principal | None,
                   task_id: str) -> dict:
    """Cancel an owned task (§13.1, D32). A foreign id is 404;
    a terminal task is 409."""
    principal = _require_tenant(principal)
    _owned_task(services.tasks, principal, task_id)
    try:
        task = services.tasks.cancel_task(
            task_id, owner=principal.tenant_id,
        )
    except TaskValidationError:
        raise PublicError(f"unknown task: {task_id}", status=404)
    except InvalidTransitionError as exc:
        raise PublicError(str(exc), status=409)
    return _task_summary(task)


# -- monitoring ------------------------------------------------------------

def _require_monitor(services: PublicServices):
    if services.monitor is None:
        raise PublicError(
            "Monitoring is not configured on this deployment.",
            status=503,
        )
    return services.monitor


def create_subscription_op(services: PublicServices,
                           principal: Principal | None,
                           mint: str, *,
                           pool: str | None = None,
                           objective: str = "",
                           conditions=None,
                           cadence_seconds: int | None = None,
                           cooldown_seconds: int | None = None,
                           notify_channels: dict | None = None,
                           expires_at: str | None = None) -> dict:
    """Create a monitoring subscription for the caller's tenant
    (§13.1, §10). The baseline is established by the monitor
    service through the budget-gated engine collector; a
    subscription that cannot establish a baseline starts paused
    with the reason recorded (WS5 semantics, unchanged)."""
    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    services.rate_limiter.check(
        principal.tenant_id, "subscription"
    )
    from backend.monitor_service import MonitoringValidationError

    try:
        record = monitor.create_subscription(
            principal.tenant_id, mint,
            pool=pool,
            objective=objective,
            conditions=conditions,
            cadence_seconds=cadence_seconds,
            cooldown_seconds=cooldown_seconds,
            notify_channels=notify_channels,
            expires_at=expires_at,
        )
    except MonitoringValidationError as exc:
        raise PublicError(str(exc), status=422)
    except ValueError as exc:
        # Mint validation (and any other malformed field the
        # service raises as ValueError) is a caller error.
        raise PublicError(str(exc), status=422)
    return record


def list_subscriptions_op(services: PublicServices,
                          principal: Principal | None,
                          *, state: str | None = None,
                          limit: int = 100) -> list[dict]:
    """List the caller's own subscriptions only (§13.1)."""
    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    limit = max(1, min(int(limit), 100))
    return monitor.list_subscriptions(
        owner=principal.tenant_id, state=state, limit=limit,
    )


def get_subscription_op(services: PublicServices,
                        principal: Principal | None,
                        subscription_id: str) -> dict:
    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    return _owned_subscription(monitor, principal, subscription_id)


def _subscription_transition_op(services, principal, subscription_id,
                                action: str) -> dict:
    from backend.monitor_service import MonitoringValidationError

    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    _owned_subscription(monitor, principal, subscription_id)
    try:
        if action == "pause":
            return monitor.pause_subscription(subscription_id)
        if action == "resume":
            return monitor.resume_subscription(subscription_id)
        if action == "cancel":
            return monitor.cancel_subscription(subscription_id)
    except MonitoringValidationError as exc:
        raise PublicError(str(exc), status=409)
    raise PublicError(f"unknown subscription action: {action}",
                      status=422)


def pause_subscription_op(services, principal, subscription_id):
    return _subscription_transition_op(
        services, principal, subscription_id, "pause"
    )


def resume_subscription_op(services, principal, subscription_id):
    return _subscription_transition_op(
        services, principal, subscription_id, "resume"
    )


def cancel_subscription_op(services, principal, subscription_id):
    return _subscription_transition_op(
        services, principal, subscription_id, "cancel"
    )


def list_events_op(services: PublicServices,
                   principal: Principal | None,
                   *, subscription_id: str | None = None,
                   limit: int = 20) -> list[dict]:
    """List the caller's own monitoring events (§13.1), newest
    first, with each event's related follow-up investigation.
    A subscription filter must belong to the caller."""
    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    limit = max(1, min(int(limit), 100))
    if subscription_id is not None:
        _owned_subscription(monitor, principal, subscription_id)
        events = monitor.list_events(subscription_id, limit=limit)
    else:
        owned_ids = {
            s["subscription_id"]
            for s in monitor.list_subscriptions(
                owner=principal.tenant_id, limit=10000,
            )
        }
        events = []
        for sub_id in owned_ids:
            events.extend(
                monitor.list_events(sub_id, limit=limit)
            )
        events.sort(
            key=lambda e: e.get("detected_at") or "", reverse=True,
        )
        events = events[:limit]
    return [_event_view(e) for e in events]


def get_event_op(services: PublicServices,
                 principal: Principal | None,
                 event_id: str) -> dict:
    """One owned event with its related follow-up investigation
    (§13.1). A foreign event is 404."""
    principal = _require_tenant(principal)
    _require_monitor(services)
    record = services.store.get_monitor_event(event_id)
    if record is None:
        raise PublicError(f"unknown event: {event_id}", status=404)
    try:
        require_owner(principal, record.get("owner"))
    except AuthError:
        raise PublicError(f"unknown event: {event_id}", status=404)
    return _event_view(record)


def _event_view(event: dict) -> dict:
    # R5 (M1): the plain-language description is derived at serve
    # time by describe_event — the same single implementation the
    # alert pipeline uses — so the web event list and the Telegram
    # alert can never disagree about what changed. The raw
    # baseline/current values stay beside it as verifiable detail.
    return {
        "event_id": event.get("event_id"),
        "subscription_id": event.get("subscription_id"),
        "mint": event.get("mint"),
        "event_type": event.get("event_type"),
        "description": describe_event(event),
        "scope": event.get("scope"),
        "rule": event.get("rule"),
        "baseline_value": event.get("baseline_value"),
        "current_value": event.get("current_value"),
        "delta": event.get("delta"),
        "delta_pct": event.get("delta_pct"),
        "units": event.get("units"),
        "detected_at": event.get("detected_at"),
        "status": event.get("status"),
        "follow_up_task_id": event.get("follow_up_task_id"),
        "investigation_id": event.get("investigation_id"),
        "notification_id": event.get("notification_id"),
    }


def list_observations_op(services: PublicServices,
                         principal: Principal | None,
                         subscription_id: str, *,
                         limit: int = 20) -> list[dict]:
    """Observations for one owned subscription (§3.1 Monitoring:
    inspect conditions, cadence, observations, events)."""
    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    _owned_subscription(monitor, principal, subscription_id)
    limit = max(1, min(int(limit), 100))
    return monitor.list_observations(subscription_id, limit=limit)


def preview_watch_rule_op(services: PublicServices,
                          principal: Principal | None,
                          rule_text: str) -> dict:
    """Strict preview of a plain-words watch rule. No data is
    collected and nothing is created: the user confirms the
    preview before any autonomous check can run."""
    _require_tenant(principal)
    from backend.monitoring import MonitoringValidationError
    from backend.watch_rules import parse_watch_rule

    try:
        return parse_watch_rule(rule_text)
    except MonitoringValidationError as exc:
        raise PublicError(str(exc), status=422)


def create_watch_rule_op(services: PublicServices,
                         principal: Principal | None,
                         mint: str, rule_text: str, *,
                         pool: str | None = None,
                         notify_channels: dict | None = None,
                         idempotency_key: str | None = None,
                         preview_expires_at: str | None = None) -> dict:
    """Create a confirmed autonomous watch rule for the caller."""
    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    services.rate_limiter.check(principal.tenant_id, "subscription")
    from backend.monitoring import MonitoringValidationError

    try:
        return monitor.create_watch_rule(
            principal.tenant_id, mint, rule_text,
            pool=pool, notify_channels=notify_channels,
            idempotency_key=idempotency_key,
            preview_expires_at=preview_expires_at,
        )
    except MonitoringValidationError as exc:
        raise PublicError(str(exc), status=422)
    except ValueError as exc:
        raise PublicError(str(exc), status=422)


def list_check_log_op(services: PublicServices,
                      principal: Principal | None,
                      subscription_id: str, *,
                      limit: int = 100) -> list[dict]:
    """Fired/skipped check log for one owned subscription."""
    principal = _require_tenant(principal)
    monitor = _require_monitor(services)
    _owned_subscription(monitor, principal, subscription_id)
    limit = max(1, min(int(limit), 500))
    return monitor.list_check_log(subscription_id, limit=limit)
