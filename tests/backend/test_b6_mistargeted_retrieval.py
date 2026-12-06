"""B6 — Step-B mistargeted retrieval (master closure).

Run 3 step B called ``get_market_overview`` with a TASK id where
an INVESTIGATION id was required (both are hex UUIDs, and the
model had seen the task id in the acknowledgement reply). The
fix is two layers:

1. ``backend.tools.validate_investigation_id`` — a task id is a
   distinct error from an unknown id, and when the task's stored
   result carries the investigation it produced, the error names
   it as ``resolved_investigation_id``.
2. ``backend.assistant._make_tool_executor`` — a pre-execution
   guard: a retrieval call addressed to a task id (or an unknown
   id) is refused before the tool function runs and is NOT
   recorded in ``tool_calls_executed``. The refusal is still
   recorded in ``results`` (when given) so the LLM loop feeds the
   correction back and the deterministic path records the gap.
"""

from tailproof.ai.protocol import ToolCall

from backend.assistant import _make_tool_executor
from backend.store import MemoryStore, new_session
from backend.tasks import new_task
from backend.tools import build_tools, validate_investigation_id

INVESTIGATION_ID = "0a22dde3-0000-4000-8000-000000000001"
TASK_ID = "278077e9-0000-4000-8000-000000000002"
OTHER_TASK_ID = "278077e9-0000-4000-8000-000000000003"
MINT = "So11111111111111111111111111111111111111112"


def _store_with_investigation_and_task():
    store = MemoryStore()
    store.save_investigation({
        "investigation_id": INVESTIGATION_ID,
        "mint": MINT,
        "status": "completed",
        "report": {
            "mint": MINT,
            "identity": {"pools": []},
            "market": [],
            "liquidity_observations": [],
        },
        "evidence_entries": [],
    })
    task = new_task(
        objective="Investigate token",
        owner="session:test",
        subject={"kind": "investigation", "mint": MINT},
        source="assistant",
    )
    task["task_id"] = TASK_ID
    task["state"] = "completed"
    task["result"] = {"investigation_id": INVESTIGATION_ID}
    store.save_task(task)
    task2 = new_task(
        objective="Investigate token",
        owner="session:test",
        subject={"kind": "investigation", "mint": MINT},
        source="assistant",
    )
    task2["task_id"] = OTHER_TASK_ID
    task2["state"] = "failed"
    store.save_task(task2)
    return store


def test_validate_accepts_a_real_investigation_id():
    store = _store_with_investigation_and_task()
    record, error = validate_investigation_id(store, INVESTIGATION_ID)
    assert error is None
    assert record["investigation_id"] == INVESTIGATION_ID


def test_validate_task_id_is_a_distinct_error_with_resolution():
    store = _store_with_investigation_and_task()
    record, error = validate_investigation_id(store, TASK_ID)
    assert record is None
    assert "task id" in error["error"]
    assert "never a task id" in error["error"]
    assert error["task_id"] == TASK_ID
    # The task's stored result names the investigation it
    # produced, so the caller can retry with the right id.
    assert error["resolved_investigation_id"] == INVESTIGATION_ID


def test_validate_task_id_without_a_result_has_no_resolution():
    store = _store_with_investigation_and_task()
    record, error = validate_investigation_id(store, OTHER_TASK_ID)
    assert record is None
    assert "task id" in error["error"]
    assert "resolved_investigation_id" not in error


def test_validate_unknown_id_is_not_a_task_id_error():
    store = _store_with_investigation_and_task()
    record, error = validate_investigation_id(
        store, "11111111-0000-4000-8000-000000000099"
    )
    assert record is None
    assert error == {
        "error": (
            "unknown investigation: "
            "11111111-0000-4000-8000-000000000099"
        )
    }
    assert validate_investigation_id(store, "")[1] is not None


def test_retrieval_tools_return_the_task_id_error():
    store = _store_with_investigation_and_task()
    tools = build_tools(
        store, start_investigation=lambda m, p: {},
    )
    for name in (
        "get_market_overview",
        "get_liquidity_observations",
        "get_risk_findings",
        "analyse_volume_liquidity_relationship",
        "await_investigation",
    ):
        result = tools[name]({"investigation_id": TASK_ID})
        assert "task id" in result["error"], name
        assert result["resolved_investigation_id"] == INVESTIGATION_ID
    assert "task id" in tools["get_evidence"]({
        "investigation_id": TASK_ID, "ref": "x",
    })["error"]
    # compare_tokens validates BOTH ids.
    assert "task id" in tools["compare_tokens"]({
        "investigation_a_id": TASK_ID,
        "investigation_b_id": INVESTIGATION_ID,
    })["error"]
    assert "task id" in tools["compare_tokens"]({
        "investigation_a_id": INVESTIGATION_ID,
        "investigation_b_id": TASK_ID,
    })["error"]
    # And a valid investigation id still works end to end.
    overview = tools["get_market_overview"]({
        "investigation_id": INVESTIGATION_ID,
    })
    assert "error" not in overview


def test_executor_guard_refuses_mistargeted_call_without_executing():
    store = _store_with_investigation_and_task()
    tools = build_tools(
        store, start_investigation=lambda m, p: {},
    )
    calls = []

    def _spy(arguments):
        calls.append(arguments)
        return {"spied": True}

    tools["get_market_overview"] = _spy  # type: ignore[assignment]
    session = new_session()
    executed: list[dict] = []
    results: list[dict] = []
    execute_tool = _make_tool_executor(
        store, tools, session, executed, results=results,
    )
    result = execute_tool(ToolCall(
        name="get_market_overview",
        arguments={"investigation_id": TASK_ID},
    ))
    assert "task id" in result["error"]
    assert result["resolved_investigation_id"] == INVESTIGATION_ID
    assert calls == []  # the tool function was never invoked
    assert executed == []  # never recorded as an executed call
    # The refusal IS recorded in results, so the turn's
    # interpretation sees the gap instead of a silent skip.
    assert len(results) == 1
    assert results[0]["result"] == result
    # A correctly addressed call still executes and records.
    tools["get_market_overview"] = build_tools(
        store, start_investigation=lambda m, p: {},
    )["get_market_overview"]
    execute_tool = _make_tool_executor(
        store, tools, session, executed, results=results,
    )
    ok = execute_tool(ToolCall(
        name="get_market_overview",
        arguments={"investigation_id": INVESTIGATION_ID},
    ))
    assert "error" not in ok
    assert len(executed) == 1
