"""WS6 — POST /api/assistant rewired through task creation
(agent spec §13.1/§13.3, governing spec §9, WS2 seam
``backend/agent_service.py``: ``submit_objective`` +
``build_runtime``).

The assistant now investigates using the engine via the durable
task runtime — it never invents findings. Investigation
objectives become WS1 tasks, run by the WS2 runtime in the
background; the reply is an acknowledgement carrying the task
id, and follow-ups read the task's persisted progress/result.

Routing (the session/transcript contract from D7 is preserved —
WS2 deliberately did not rewire this endpoint because the
contract is WS6-sized; this module is that change):

- A turn naming a token the session is NOT already investigating
  (new mint, or an explicit fresh run: "again" / "re-investigate"
  / "re-run" / "new investigation" / "fresh") creates a task.
- A turn while a task is active returns the task's persisted
  progress — never a fabricated answer, never a second task for
  the same turn.
- A turn naming a token the session already has a completed or
  failed task/investigation for is a follow-up: failed tasks
  answer directly from the stored result; completed/partial
  tasks answer through the existing report-grounded
  ``handle_assistant`` path (bound to the task's investigation),
  so follow-up behaviour, evidence refs and the D7 transcript
  are unchanged.
- Anything that is not an investigation objective (general
  questions, follow-ups about a stored report) keeps the
  existing ``handle_assistant`` path untouched.
- A turn that names a bare symbol or asks to investigate without
  a mint creates a task that parks as ``needs_user_input`` with
  the reason — exactly the WS2 semantics — and the reply carries
  that reason immediately. Nothing is guessed from a symbol.

The frontend sends ``mint`` + ``investigation_id`` with every
turn (the panel is bound to one investigation), so a supplied
mint that matches the session's current token is NOT a new
objective on its own: only a different mint, or an explicit
fresh-run request, starts a new task.

Response shape: the ``handle_assistant`` response, plus
``task_id`` (the task this turn concerns, else None),
``task_state`` and, for task turns, ``progress``. Existing
clients ignore the new keys.
"""

from __future__ import annotations

import re

from backend.agent_objective import (
    extract_mint,
    extract_new_token_symbol,
    interpret_objective,
    symbol_needs_input_reason,
)
from backend.agent_service import submit_objective
from backend.assistant import (
    _CATEGORY_TOOLS,
    _append_transcript_best_effort,
    _distinct_valid_mints,
    _investigation_already_covers_token,
    _truncate_history,
    classify_question,
    handle_assistant,
)
from backend.freshness import (
    assess_follow_up,
    assess_plan_gaps,
    staleness_note,
)
from backend.progress import build_progress
from backend.tasks import is_terminal
from tailproof.ai.planner import PlanContext, build_plan

# D-A4-R1 (6 Dec 2026): "Investigate this token fresh" — "fresh"
# trailing the request, with no noun after it — is an explicit
# fresh-run request too (the A-M run's own objective uses this
# wording). Without it the turn falls through to the old task's
# report instead of demanding the mint for the fresh run.
_FRESH_RUN_RE = re.compile(
    r"\b(again|re-?investigat\w*|re-?run|re-?check|"
    r"new investigation|fresh (investigation|check|look))\b"
    r"|\bfresh\s*[?.!]*$",
    re.IGNORECASE,
)
_INVESTIGATE_VERB_RE = re.compile(
    r"\b(investigat\w*|analys\w*|analyz\w*|scan\b|look into|"
    r"check\b|research\b|review\b|explain\b|monitor\b|watch\b)\b",
    re.IGNORECASE,
)


def _stored_investigation(store, session, investigation_id):
    """The stored investigation in context, or None.

    The request's investigation id wins; else the session's
    current investigation. A missing record is None, never an
    error — the router falls back to the legacy path.
    """
    record_id = investigation_id or session.get("current_investigation_id")
    if not record_id:
        return None
    try:
        return store.get_investigation(record_id)
    except Exception:  # noqa: BLE001 - treat as no record
        return None


def _create_follow_up_task(
    store, session, task_service, run_task, message, mint, reason,
):
    """Create a fresh investigation task for a stale follow-up.

    G2: the stored report is stale and the question is about
    current state, so the stored evidence cannot answer it. The
    task's objective is the follow-up message; the mint comes
    from the stored investigation (the message need not repeat
    it). The reply is the task acknowledgement, so the user sees
    a new task, never a stale answer.
    """
    task = submit_objective(
        task_service,
        message,
        _session_owner(session),
        source="assistant",
        subject={"kind": "token_investigation", "mint": mint},
    )
    session["current_task_id"] = task["task_id"]
    session["current_mint"] = mint
    if run_task is not None:
        run_task(task["task_id"])
    reply = (
        "The stored report for this token is over a day old and "
        "this question is about what is true now, so the stored "
        "evidence cannot answer it. I've started a fresh "
        f"investigation task (task {task['task_id']}) and I'll "
        "report what it finds. Ask me for progress any time."
    )
    return _task_turn(store, session, message, task, reply)


def _create_plan_gap_task(
    store, session, task_service, run_task, message, mint, gap, reason,
):
    """Create a fresh investigation task for a closable plan gap.

    D-V-2: the deterministic plan carries a gap a new
    investigation would close (comparison-single with a second
    mint, no-investigation, or report-pending with an
    investigate step) — so the turn starts a task for that mint
    instead of being answered from the stored report as an
    unknown. Mirrors _create_follow_up_task, with a gap-specific
    reply instead of the stale-report one.
    """
    task = submit_objective(
        task_service,
        message,
        _session_owner(session),
        source="assistant",
        subject={"kind": "token_investigation", "mint": mint},
    )
    session["current_task_id"] = task["task_id"]
    session["current_mint"] = mint
    if run_task is not None:
        run_task(task["task_id"])
    if gap == "comparison-single":
        reply = (
            "A comparison needs two completed investigations, and "
            "only one is in context. I've started an investigation "
            f"task for {mint} (task {task['task_id']}) — once it "
            "completes, ask to compare them and I'll answer from "
            "both reports."
        )
    elif gap == "no-investigation":
        reply = (
            "There's no investigation in context for this token "
            "yet, so there's no stored report to answer from. "
            f"I've started an investigation task for {mint} (task "
            f"{task['task_id']}) and I'll report what it finds. "
            "Ask me for progress any time."
        )
    else:  # report-pending with an investigate step
        reply = (
            "There's no report in context yet for this token. "
            f"I've started an investigation task for {mint} (task "
            f"{task['task_id']}) and I'll report what it finds. "
            "Ask me for progress any time."
        )
    return _task_turn(store, session, message, task, reply)


def _plan_gap_assessment(
    store, tools, session, message, mint, record,
):
    """Consult the deterministic plan's gaps (D-V-2).

    Builds the same plan handle_assistant would build for this
    turn — same classifier, same context (the stored record in
    context, the session's comparison slots, the
    already-covers-token guard) — and returns the plan-gap
    verdict from assess_plan_gaps, or None when no gap is
    closable by a new investigation. ``execute_investigations``
    is True here on purpose: the question is whether a new
    investigation (a task) could close the gap, not whether the
    deterministic path could start one. The plan is consulted
    only; nothing is executed and no state is mutated.
    """
    current = (
        (record or {}).get("investigation_id")
        or session.get("current_investigation_id")
    )
    current_record = record
    if current_record is None and current:
        try:
            current_record = store.get_investigation(current)
        except Exception:  # noqa: BLE001 - treat as no record
            current_record = None
    primary, tied = classify_question(
        message,
        has_investigation=bool(current),
    )
    comparison = session.get("comparison")
    comparison_slots = None
    if isinstance(comparison, dict):
        comparison_slots = (
            comparison.get("slot_a"),
            comparison.get("slot_b"),
        )
    current_mint = session.get("current_mint") or (
        (current_record or {}).get("mint")
    )
    named_mints = tuple(sorted(_distinct_valid_mints(message)))
    plan = build_plan(
        PlanContext(
            message=message,
            primary=primary,
            tied=tied,
            has_investigation=bool(current),
            investigation_id=current,
            investigation_status=(
                current_record.get("status")
                if current_record else None
            ),
            current_mint=current_mint,
            named_mints=named_mints,
            comparison_slots=comparison_slots,
            allow_investigate=not _investigation_already_covers_token(
                current_record, mint, message
            ),
            execute_investigations=True,
            category_tools=_CATEGORY_TOOLS,
            available_tools=frozenset(tools),
        )
    )
    gap_topics = [gap.topic for gap in plan.gaps]
    # D-V-2 scope (master closure B2 repair, 6 Dec 2026): the
    # "comparison-single" gap is deliberately NOT consulted
    # here. The verification records that case as passing via
    # the pre-existing §2 new-mint routing — and §2's own rule
    # (route_assistant_turn §2) says a comparison naming a
    # second token about an investigation already in context
    # is a follow-up, not an objective: it falls through to the
    # report-grounded path, where the LLM path offers
    # investigate_token for the second token and the
    # deterministic path answers from the single report
    # (guarded by test_assistant.py: the LLM comparison keeps
    # its evidence refs, the no-provider comparison quotes the
    # one report, and a different mint stays investigable).
    # Every comparison-single case that reaches §3/§4 has
    # already passed §2, so it is exactly a fall-through case;
    # routing it to a task here would hijack those answers.
    # The distinct check therefore covers no-investigation and
    # report-pending — the gaps the verification names as
    # otherwise answered from the stored report as an unknown.
    gap_topics = [t for t in gap_topics if t != "comparison-single"]
    investigate_mint = next(
        (
            step.arguments.get("mint")
            for step in plan.steps
            if step.tool == "investigate_token"
            and step.arguments.get("mint")
        ),
        None,
    )
    other_mints = [
        m for m in named_mints if m != current_mint
    ]
    return assess_plan_gaps(
        gap_topics,
        second_mint=other_mints[0] if other_mints else None,
        mint=mint or current_mint,
        investigate_mint=investigate_mint,
    )


def _session_owner(session: dict) -> str:
    """Owner for assistant tasks created in a session (G55-B).

    An authenticated session (``tenant_id`` set by the OIDC
    login callback, or by a Telegram link sync) resolves to the
    tenant, so web, Telegram, API and MCP share the same
    ownership model for that user — the same tenant's tasks are
    visible and continuable from every interface. An anonymous
    session keeps ``session:{session_id}``; the fallback is
    preserved, never removed. See ``backend/identity.py``.
    """
    from backend.identity import resolve_session_owner

    return resolve_session_owner(session)


def _task_for_session(store, session: dict) -> dict | None:
    task_id = session.get("current_task_id")
    if not task_id:
        return None
    try:
        return store.get_task(task_id)
    except Exception:  # noqa: BLE001 - a missing task clears the link
        return None


def _task_mint(task: dict | None) -> str | None:
    if not task:
        return None
    subject = task.get("subject") or {}
    return subject.get("mint")


def _acknowledge(store, session: dict, task: dict, reply: str, *,
                 progress: dict | None = None) -> dict:
    """Build a task-path turn response and persist the session.

    The assistant message joins the bounded session history
    (D7); the turn is also appended to the investigation
    transcript when the session already has an investigation in
    context. The reply itself is deterministic — composed by
    the caller from persisted state, never model prose. The
    session is saved with ``current_task_id`` set, so the next
    turn finds the task.
    """
    session.setdefault("messages", [])
    session["messages"].append({"role": "assistant", "content": reply})
    session["messages"] = _truncate_history(session["messages"])
    session["current_task_id"] = task.get("task_id")
    try:
        store.save_session(session)
    except Exception:  # noqa: BLE001 - the reply stands regardless
        pass
    response = {
        "session_id": session.get("session_id"),
        "reply": reply,
        "tool_calls": [],
        "evidence_refs": [],
        "provider": "agent-runtime",
        "fallback": False,
        "fallback_reason": None,
        "task_id": task.get("task_id"),
        "task_state": task.get("state"),
    }
    if progress is not None:
        response["progress"] = progress
    investigation_id = session.get("current_investigation_id")
    if investigation_id:
        _append_transcript_best_effort(
            store,
            investigation_id,
            [
                {
                    "role": "assistant",
                    "content": reply,
                    "ts": _now_ms(),
                    "tool_calls": [],
                    "evidence_refs": [],
                    "provider": "agent-runtime",
                    "fallback": False,
                    "fallback_reason": None,
                },
            ],
            supersede_last_assistant=False,
        )
    return response


def _now_ms() -> int:
    import time

    return int(time.time() * 1000)


def _render_progress_reply(task: dict, progress: dict) -> str:
    """Deterministic progress reply from persisted progress."""
    lines = [
        f"Still working on it — the task is {progress['stage']}.",
    ]
    if progress.get("purpose"):
        lines.append(progress["purpose"])
    lines.append(
        f"Completed {progress['actions_completed']} action(s); "
        f"{progress['remaining_budget']['tool_calls']} tool call(s) "
        "remaining in this task's budget."
    )
    if progress.get("investigation_status"):
        lines.append(
            "Investigation: "
            f"{progress['investigation_status']}."
        )
    if progress.get("waiting"):
        lines.append(f"Waiting: {progress['waiting']}.")
    lines.append(
        "Ask me again for an update, or wait — I'll have the "
        "report when the task finishes."
    )
    return " ".join(lines)


def _render_terminal_reply(task: dict) -> str:
    """Deterministic reply for a failed/cancelled task, from the
    stored result only."""
    result = task.get("result") or {}
    reason = result.get("termination_reason") or ""
    state = task.get("state")
    if state == "failed":
        text = (
            f"The investigation task {task.get('task_id')} failed"
        )
        if reason:
            text += f": {reason}"
        else:
            text += " before a report could be produced."
        text += (
            " You can start a fresh investigation with the mint."
        )
        return text
    return (
        f"The investigation task {task.get('task_id')} was "
        f"{state}."
        + (f" {reason}" if reason else "")
    )


def _render_result_summary(task: dict) -> str:
    """Deterministic summary of a completed/partial task's stored
    result (used when there is no investigation to bind a
    report-grounded follow-up to)."""
    result = task.get("result") or {}
    summary = result.get("summary") or ""
    classification = result.get("classification") or {}
    completion = classification.get("completion") or {}
    parts = [summary] if summary else []
    if completion.get("status"):
        parts.append(
            f"Completion: {completion['status']}."
            + (
                f" {completion.get('reason')}"
                if completion.get("reason") else ""
            )
        )
    return " ".join(parts) or (
        f"Task {task.get('task_id')} is {task.get('state')}."
    )


def route_assistant_turn(
    store, tools, session, message, mint, investigation_id, *,
    retry: bool = False,
    comparison_context: tuple[str, str] | None = None,
    audience_mode: str = "beginner",
    task_service=None,
    runtime=None,
    run_task=None,
) -> dict:
    """Route one assistant turn: task path or legacy Q&A path.

    ``task_service`` / ``runtime`` are the WS1/WS2 services
    (built by the app factory); ``run_task(task_id)`` starts a
    background runtime run. When no task services are supplied
    the task path is unavailable and every turn takes the legacy
    path — the endpoint never fails for want of a runtime.

    ``comparison_context`` (M-01) is a server-validated pair of
    completed investigation ids supplied with this turn only
    (see ``POST /api/assistant``). A turn carrying one is a
    stored-report comparison question, never a new investigation
    objective and never a task-status check: it bypasses the
    task routing below (§1–§3) and the G2 fresh-task creation
    entirely and goes straight to ``handle_assistant`` with the
    pair, which grounds the answer in both reports. The pair is
    not persisted to the session by this router.
    """
    # The session's current investigation (bound by the caller
    # from body.investigation_id / body.mint before this call in
    # the legacy path) is resolved here from the request values
    # so routing sees the same context handle_assistant sees.
    requested_record = None
    if investigation_id:
        try:
            requested_record = store.get_investigation(investigation_id)
        except Exception:  # noqa: BLE001 - treat as no record
            requested_record = None
    message_mint = extract_mint(message or "")
    effective_mint = mint or message_mint
    current_task = _task_for_session(store, session)
    current_task_mint = _task_mint(current_task)
    current_investigation_mint = (
        requested_record.get("mint")
        if requested_record else session.get("current_mint")
    )
    fresh_run = bool(_FRESH_RUN_RE.search(message or ""))
    has_investigation_verb = bool(
        _INVESTIGATE_VERB_RE.search(message or "")
    )
    # An investigation already in context (requested by id, or
    # bound to the session): a question naming another token —
    # e.g. a comparison — is a follow-up about that report, not
    # a new objective, unless the turn asks to investigate it
    # or explicitly re-runs. Without this guard a comparison
    # question is misrouted into a fresh task for the second
    # token and the stored report is never consulted.
    in_context = (
        requested_record is not None
        or session.get("current_investigation_id") is not None
        or session.get("current_mint") is not None
    )

    # -- 0. an explicit per-turn comparison context: stored reports --
    # M-01: the question is about two completed investigations the
    # caller named with this turn. It is not a new objective, not
    # a task-status check, and not a fresh-task candidate (G2 does
    # not apply — a comparison is by definition about stored
    # reports, and staleness is disclosed by the comparison
    # itself). Route straight to the report-grounded path with
    # the pair; no task is created, resumed, or reported.
    if comparison_context is not None:
        record_a = None
        try:
            record_a = store.get_investigation(comparison_context[0])
        except Exception:  # noqa: BLE001 - treat as no record
            record_a = None
        response = handle_assistant(
            store, tools, session, message, mint, investigation_id,
            retry=retry,
            comparison_context=comparison_context,
            audience_mode=audience_mode,
            staleness_note=staleness_note(record_a),
        )
        response["task_id"] = None
        response["task_state"] = None
        return response

    # -- 1. an active task: progress, needs-input, or a new token --
    if current_task is not None and not is_terminal(
        current_task.get("state")
    ):
        state = current_task.get("state")
        # A different mint is a new objective, not a status check
        # — but only when the turn asks to investigate it (or
        # re-runs it); a question naming another token while a
        # task runs is answered with the task's progress below.
        if (
            effective_mint
            and current_task_mint
            and effective_mint != current_task_mint
            and (has_investigation_verb or fresh_run)
        ):
            pass  # fall through to new-task creation below
        elif (
            effective_mint
            and state == "needs_user_input"
            and current_task_mint is None
        ):
            # D-A1: the missing mint arrived. When the turn
            # supplies the mint for this parked investigation —
            # the mint matches the token the session is already
            # about, or the turn is not asking for a new
            # investigation — resume the ORIGINAL task with the
            # mint attached. The runtime re-interprets from the
            # updated subject on its next run, so the mint
            # resolves and the investigation proceeds; no fresh
            # task is created and the parked task does not stay
            # parked. When the turn asks to investigate a
            # different token it is a new objective: fall through
            # to section 2, which creates a fresh task.
            if task_service is not None and (
                effective_mint == current_investigation_mint
                or not (has_investigation_verb or fresh_run)
            ):
                resumed = task_service.resume_task(
                    current_task["task_id"],
                    f"assistant-{current_task['task_id'][:8]}",
                    subject={
                        "kind": "token_investigation",
                        "mint": effective_mint,
                    },
                )
                session["current_mint"] = effective_mint
                if run_task is not None:
                    run_task(current_task["task_id"])
                reply = (
                    f"Got it — the mint is {effective_mint}. I've "
                    f"resumed the investigation task "
                    f"(task {current_task['task_id']}) with it and "
                    "it will run now. Ask me for progress any time."
                )
                return _task_turn(
                    store, session, message, resumed, reply,
                )
            # New objective naming a mint: fresh task below.
        elif state == "needs_user_input":
            result = current_task.get("result") or {}
            reason = result.get("termination_reason") or (
                "I need more information to continue this "
                "investigation."
            )
            reply = (
                f"{reason} (Task {current_task.get('task_id')} is "
                "waiting for input — send the mint address and "
                "I'll continue.)"
            )
            return _task_turn(
                store, session, message, current_task, reply,
            )
        else:
            progress = build_progress(
                current_task,
                task_service.list_actions(current_task["task_id"])
                if task_service is not None else [],
                classification=(
                    (current_task.get("result") or {})
                    .get("classification")
                ),
            )
            return _task_turn(
                store, session, message, current_task,
                _render_progress_reply(current_task, progress),
                progress=progress,
            )

    # -- 2. a new investigation objective -> create a task ---------
    # A supplied mint starts a task when the session is not
    # already investigating that token (or the user explicitly
    # asks for a fresh run). A mint that matches the session's
    # current investigation is a follow-up, not a new task.
    already_covered = (
        effective_mint is not None
        and current_investigation_mint is not None
        and effective_mint == current_investigation_mint
        and not fresh_run
    )
    interpreted = interpret_objective(
        message or "",
        objective_id="pending",
        subject={"mint": effective_mint} if effective_mint else {},
    )
    wants_new_task = False
    if effective_mint and not already_covered:
        # A token this session is not investigating: the task
        # must actually run, so both services are required. But
        # a question about an investigation already in context
        # (a comparison naming a second token, a follow-up) is
        # not an objective unless it asks to investigate that
        # token or re-run it — it falls through to the
        # report-grounded path below. A bare mint with nothing
        # in context is still an objective.
        wants_new_task = (
            task_service is not None and runtime is not None
            and (
                has_investigation_verb
                or fresh_run
                or not in_context
            )
        )
    elif (
        interpreted.needs_input_reason
        and current_task is None
        and requested_record is None
    ):
        # Bare symbol / investigation verb without a mint, and
        # nothing in context to answer from: the task parks as
        # needs_user_input with the reason, and the reply carries
        # that reason immediately — no runtime run is needed to
        # answer it, so the task service alone suffices.
        wants_new_task = task_service is not None
    if wants_new_task:
        # D-A1: the mint the web UI supplies as a separate field
        # (or extracted from the message) is the task's subject.
        # Without it the runtime cannot resolve the subject and
        # parks the task at needs_user_input even though the user
        # supplied the mint. The G2 subject parameter exists for
        # exactly this case.
        task = submit_objective(
            task_service,
            message,
            _session_owner(session),
            source="assistant",
            subject=(
                {"kind": "token_investigation", "mint": effective_mint}
                if effective_mint else None
            ),
        )
        session["current_task_id"] = task["task_id"]
        if effective_mint:
            session["current_mint"] = effective_mint
        if interpreted.needs_input_reason:
            # The task still needs its runtime run: the WS2
            # semantics park it as needs_user_input with the
            # reason on the stored result. Without the run the
            # task would sit "queued" forever and neither
            # continue/resume nor the needs-input branch of a
            # later turn could ever see it. The reply carries
            # the reason immediately regardless.
            if run_task is not None:
                run_task(task["task_id"])
            reply = (
                f"{interpreted.needs_input_reason} (Task "
                f"{task['task_id']} is waiting for input.)"
            )
            return _task_turn(store, session, message, task, reply)
        if run_task is not None:
            run_task(task["task_id"])
        mint_label = effective_mint or "the token you named"
        reply = (
            f"I've started an investigation task for {mint_label} "
            f"(task {task['task_id']}). It runs step by step "
            "through the engine — market data, pools, liquidity "
            "and on-chain evidence — and I'll report what it "
            "finds. Ask me for progress any time."
        )
        return _task_turn(store, session, message, task, reply)

    # -- 3. a terminal task in context: follow-up, not a new task --
    if current_task is not None and is_terminal(
        current_task.get("state")
    ):
        result = current_task.get("result") or {}
        investigation_id = result.get("investigation_id")
        record = None
        if investigation_id:
            try:
                record = store.get_investigation(investigation_id)
            except Exception:  # noqa: BLE001 - treat as no record
                record = None
        # D-A4: a mint-less follow-up about the finished task
        # (progress, findings, report) is answered from the
        # task's stored result below — the session already
        # knows the token (session current_mint / task
        # objective mint), so demanding the mint again is
        # wrong. Only a turn asking to investigate a NEW
        # token (a named symbol) or explicitly requesting a
        # fresh run is a needs-input case here.
        # D-A6: the new-token check uses the widened detector —
        # the verb-anchored one misses the "What about X" form,
        # where the symbol follows "about" rather than a verb
        # ("What about BONK — investigate that too" captures
        # only stopword "THAT"). The widened detector also
        # catches "How about X", "And X?" and "look at X", and
        # excludes the current token's own symbol (from the
        # stored report) and ordinary words in the symbol slot,
        # so a follow-up about the finished task still returns
        # the stored report. A no-verb form ("What about BONK")
        # sets no needs_input_reason, so the symbol reason is
        # built here; when the interpreter did name a symbol
        # the two reasons are the same text.
        current_symbol = (
            ((record or {}).get("report") or {}).get("identity") or {}
        ).get("symbol")
        symbol = extract_new_token_symbol(
            message or "", current_symbol=current_symbol,
        )
        if symbol is not None or (
            fresh_run and interpreted.needs_input_reason
        ):
            # "Investigate BONK" with a finished task in
            # context: the mint is still missing — say so,
            # don't guess.
            if symbol is not None:
                reason = symbol_needs_input_reason(symbol)
            else:
                reason = interpreted.needs_input_reason
            return _task_turn(
                store, session, message, current_task,
                f"{reason} (Task "
                f"{current_task['task_id']} is finished; send the "
                "mint address to start a fresh investigation.)",
            )
        # Else: fall through to the report-grounded path below —
        # the follow-up is about the finished task.
        state = current_task.get("state")
        if state in ("failed", "cancelled"):
            return _task_turn(
                store, session, message, current_task,
                _render_terminal_reply(current_task),
            )
        if investigation_id:
            # D-V-2: consult the deterministic plan's gaps BEFORE
            # answering from the stored report. A gap a new
            # investigation would close (comparison-single with a
            # second mint, no-investigation, report-pending with
            # an investigate step) starts a task for that mint
            # instead of an answer-from-the-report unknown. The
            # staleness check below still applies when no plan
            # gap fires.
            plan_gap = _plan_gap_assessment(
                store, tools, session, message, mint, record,
            )
            if (
                plan_gap is not None
                and task_service is not None
                and runtime is not None
            ):
                return _create_plan_gap_task(
                    store, session, task_service, run_task, message,
                    plan_gap["mint"], plan_gap["gap"],
                    plan_gap["reason"],
                )
            # G2: before answering from the stored report, decide
            # whether it can answer this follow-up. A stale report
            # plus a current-state question starts a fresh
            # investigation task instead of a stale answer; a
            # stale report asked about historically is answered
            # from it, with its age disclosed. (The record was
            # fetched above for the D-A6 symbol check.)
            assessment = assess_follow_up(message, record)
            if (
                not assessment["sufficient"]
                and task_service is not None
                and runtime is not None
            ):
                return _create_follow_up_task(
                    store, session, task_service, run_task, message,
                    result.get("objective", {}).get("mint")
                    or current_investigation_mint,
                    assessment["reason"],
                )
            # Report-grounded follow-up: bind the session to the
            # task's investigation and use the existing path, so
            # evidence refs and the D7 transcript are unchanged.
            session["current_investigation_id"] = investigation_id
            if result.get("objective", {}).get("mint"):
                session["current_mint"] = result["objective"]["mint"]
            response = handle_assistant(
                store, tools, session, message, mint,
                investigation_id, retry=retry,
                audience_mode=audience_mode,
                staleness_note=staleness_note(record),
            )
            response["task_id"] = current_task["task_id"]
            response["task_state"] = state
            return response
        return _task_turn(
            store, session, message, current_task,
            _render_result_summary(current_task),
        )

    # -- 4. everything else: the existing assistant path ----------
    # G2: the same sufficiency decision applies when a stored
    # investigation is in context but no task is — a stale report
    # plus a current-state question starts a fresh task; a stale
    # report asked about historically is answered with its age
    # disclosed. With no stored investigation the assessment is
    # a no-op and the legacy path is unchanged.
    record = _stored_investigation(store, session, investigation_id)
    # D-V-2: the plan-gap branch, as a distinct check, before the
    # staleness decision and the legacy path (see §3 above).
    plan_gap = _plan_gap_assessment(
        store, tools, session, message, mint, record,
    )
    if (
        plan_gap is not None
        and task_service is not None
        and runtime is not None
    ):
        return _create_plan_gap_task(
            store, session, task_service, run_task, message,
            plan_gap["mint"], plan_gap["gap"], plan_gap["reason"],
        )
    assessment = assess_follow_up(message, record)
    if (
        not assessment["sufficient"]
        and record is not None
        and task_service is not None
        and runtime is not None
    ):
        return _create_follow_up_task(
            store, session, task_service, run_task, message,
            record.get("mint") or current_investigation_mint,
            assessment["reason"],
        )
    response = handle_assistant(
        store, tools, session, message, mint, investigation_id,
        retry=retry, audience_mode=audience_mode,
        staleness_note=staleness_note(record),
    )
    response["task_id"] = session.get("current_task_id")
    response["task_state"] = (
        current_task.get("state") if current_task else None
    )
    return response


def _task_turn(store, session, message, task, reply, *,
               progress: dict | None = None) -> dict:
    """Record a task-path turn on the session and build its
    response (see ``_acknowledge``)."""
    session.setdefault("messages", [])
    session["messages"].append({"role": "user", "content": message})
    session["messages"] = _truncate_history(session["messages"])
    return _acknowledge(store, session, task, reply, progress=progress)
