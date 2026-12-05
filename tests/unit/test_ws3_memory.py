"""WS3 — memory service (agent spec §8).

Token profiles + investigation history over MemoryStore, with
owner scoping, append-only history, bounded retention,
provenance/freshness on every observation, and deterministic
follow-up resolution (§8.2). Fixtures only; no live calls.
"""

from __future__ import annotations

import pytest

from backend.agent_memory import (
    MAX_HISTORY_PER_MINT_OWNER,
    AgentMemory,
    resolve_follow_up,
)
from backend.store import MemoryStore
from backend.tasks import new_task

MINT_A = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
MINT_B = "So11111111111111111111111111111111111111112"
POOL_A = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
POOL_B = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVZRdeMZZ"
OWNER = "web:test-user"
OTHER_OWNER = "web:someone-else"


def _memory():
    return AgentMemory(MemoryStore())


def _record(memory, mint=MINT_A, owner=OWNER, **kwargs):
    params = {
        "owner": owner, "mint": mint,
        "task_id": "task-1", "investigation_id": "inv-1",
        "verdict": "INSUFFICIENT EVIDENCE", "status": "completed",
        "finding_labels": ["VERIFIED", "UNKNOWN"],
        "evidence_refs": ["evidence cg.json sha256 abc"],
        "name": "JOB", "symbol": "JOB", "decimals": 6,
        "confidence": "MEDIUM", "pools": [POOL_A],
        "observed_at": "2026-12-05T00:00:00Z",
    }
    params.update(kwargs)
    return memory.record_investigation(**params)


# -- token profile ----------------------------------------------------------

def test_profile_upsert_keeps_provenance_and_last_refs():
    memory = _memory()
    result = _record(memory)
    profile = result["profile"]
    assert profile["owner"] == OWNER
    assert profile["mint"] == MINT_A
    assert profile["chain"] == "solana"
    assert profile["name"] == "JOB"
    assert profile["confidence"] == "MEDIUM"
    assert profile["pools"] == [POOL_A]
    assert profile["last_investigation_id"] == "inv-1"
    assert profile["last_task_id"] == "task-1"
    assert profile["last_observed_at"] == "2026-12-05T00:00:00Z"
    assert memory.get_token_profile(OWNER, MINT_A) == profile
    assert memory.get_token_profile(OTHER_OWNER, MINT_A) is None
    assert memory.get_token_profile(OWNER, MINT_B) is None


def test_profile_update_only_touches_supplied_fields():
    memory = _memory()
    _record(memory)
    updated = memory.save_token_profile(
        OWNER, MINT_A, confidence="HIGH",
        investigation_id="inv-2", observed_at="2026-12-05T01:00:00Z",
    )
    assert updated["name"] == "JOB"  # untouched field preserved
    assert updated["confidence"] == "HIGH"
    assert updated["last_investigation_id"] == "inv-2"


def test_profile_requires_owner_and_mint():
    memory = _memory()
    with pytest.raises(ValueError):
        memory.get_token_profile("", MINT_A)
    with pytest.raises(ValueError):
        memory.save_token_profile(OWNER, "")


def test_profile_pool_list_is_capped():
    memory = _memory()
    pools = [f"pool-{i:03d}" for i in range(250)]
    profile = memory.save_token_profile(
        OWNER, MINT_A, pools=pools, investigation_id="inv-1",
    )
    assert len(profile["pools"]) == 200
    assert profile["pools_truncated"] is True


# -- investigation history: append-only, superseded preserved --------------

def test_history_append_links_supersedes_and_never_edits_prior_row():
    memory = _memory()
    first = _record(memory)["history"]
    second = _record(
        memory, task_id="task-2", investigation_id="inv-2",
        observed_at="2026-12-05T01:00:00Z",
    )["history"]
    assert second["supersedes"] == first["history_id"]
    rows = memory.list_investigations(OWNER, MINT_A)
    assert [r["history_id"] for r in rows] == [
        second["history_id"], first["history_id"],
    ]
    # The superseded row is untouched: same payload as written.
    prior = next(r for r in rows if r["history_id"] == first["history_id"])
    assert prior["investigation_id"] == "inv-1"
    assert prior["verdict"] == "INSUFFICIENT EVIDENCE"
    assert prior["finding_labels"] == ["VERIFIED", "UNKNOWN"]
    assert prior["evidence_refs"] == ["evidence cg.json sha256 abc"]
    assert "superseded_by" not in prior


def test_history_rows_carry_provenance_and_freshness_labels():
    memory = _memory()
    _record(memory)
    row = memory.list_investigations(OWNER, MINT_A)[0]
    assert row["observed_at"] == "2026-12-05T00:00:00Z"
    assert row["age_seconds"] is not None and row["age_seconds"] >= 0
    assert row["freshness"].startswith(
        "observed at 2026-12-05T00:00:00Z — not a live value"
    )


def test_history_is_owner_scoped():
    memory = _memory()
    _record(memory)
    _record(memory, owner=OTHER_OWNER, investigation_id="inv-other")
    assert len(memory.list_investigations(OWNER, MINT_A)) == 1
    assert len(memory.list_investigations(OTHER_OWNER, MINT_A)) == 1
    assert memory.list_investigations(OWNER, MINT_B) == []


def test_history_records_only_observations_never_model_prose():
    memory = _memory()
    row = _record(memory)["history"]
    assert set(row) == {
        "history_id", "owner", "mint", "task_id", "investigation_id",
        "verdict", "status", "finding_labels", "evidence_refs",
        "observed_at", "supersedes", "created_at", "updated_at",
    }
    assert "summary" not in row and "narrative" not in row


def test_bounded_retention_drops_oldest_first_and_counts():
    memory = _memory()
    for index in range(MAX_HISTORY_PER_MINT_OWNER + 3):
        _record(
            memory, task_id=f"task-{index}",
            investigation_id=f"inv-{index}",
            observed_at=f"2026-12-05T{index:02d}:00:00Z"
            if index < 24 else f"2026-12-06T{index - 24:02d}:00:00Z",
        )
    rows = memory.list_investigations(
        OWNER, MINT_A, limit=MAX_HISTORY_PER_MINT_OWNER + 10
    )
    assert len(rows) == MAX_HISTORY_PER_MINT_OWNER
    # Oldest dropped: inv-0..inv-2 are gone, inv-3 is the oldest kept.
    kept = {r["investigation_id"] for r in rows}
    assert "inv-0" not in kept and "inv-2" not in kept
    assert "inv-3" in kept


# -- task-start load ---------------------------------------------------------

def test_load_task_memory_returns_profile_plus_prior_history():
    memory = _memory()
    _record(memory)
    context = memory.load_task_memory(OWNER, MINT_A)
    assert context["has_prior_context"] is True
    assert context["profile"]["mint"] == MINT_A
    assert context["prior_pools"] == [POOL_A]
    assert len(context["prior_investigations"]) == 1
    assert "not current live values" in context["notes"][0]


def test_load_task_memory_without_context_is_empty_not_an_error():
    memory = _memory()
    context = memory.load_task_memory(OWNER, MINT_A)
    assert context["has_prior_context"] is False
    assert context["profile"] is None
    assert context["prior_investigations"] == []
    assert context["notes"] == []


# -- follow-up resolution (§8.2) --------------------------------------------

def _store_with_task(store, mint=MINT_A, owner=OWNER):
    task = new_task(
        owner=owner, objective=f"Investigate {mint}",
        subject={"kind": "token_investigation", "mint": mint},
        success_criteria=[],
    )
    return store.save_task(task)


def test_follow_up_by_mint_resolves_to_prior_investigation():
    store = MemoryStore()
    memory = AgentMemory(store)
    _record(memory)
    resolved = resolve_follow_up(store, OWNER, mint=MINT_A)
    assert resolved["status"] == "resolved"
    assert resolved["mint"] == MINT_A
    assert resolved["task_id"] == "task-1"
    assert resolved["investigation_id"] == "inv-1"
    assert resolved["memory"]["has_prior_context"] is True


def test_follow_up_by_mint_without_memory_is_no_context():
    store = MemoryStore()
    resolved = resolve_follow_up(store, OWNER, mint=MINT_A)
    assert resolved["status"] == "no_context"


def test_follow_up_by_task_id_resolves():
    store = MemoryStore()
    memory = AgentMemory(store)
    task = _store_with_task(store)
    _record(memory, task_id=task["task_id"])
    resolved = resolve_follow_up(store, OWNER, task_id=task["task_id"])
    assert resolved["status"] == "resolved"
    assert resolved["mint"] == MINT_A
    assert resolved["task_id"] == task["task_id"]


def test_follow_up_unknown_task_is_clarification_not_a_guess():
    store = MemoryStore()
    resolved = resolve_follow_up(store, OWNER, task_id="no-such-task")
    assert resolved["status"] == "needs_user_input"
    assert "No task" in resolved["question"]


def test_follow_up_task_of_another_owner_is_not_resolved():
    store = MemoryStore()
    task = _store_with_task(store)
    resolved = resolve_follow_up(store, OTHER_OWNER, task_id=task["task_id"])
    assert resolved["status"] == "needs_user_input"


def test_follow_up_task_and_mint_disagreeing_is_clarification():
    store = MemoryStore()
    task = _store_with_task(store, mint=MINT_A)
    resolved = resolve_follow_up(
        store, OWNER, task_id=task["task_id"], mint=MINT_B
    )
    assert resolved["status"] == "needs_user_input"
    assert len(resolved["candidates"]) == 2


def test_follow_up_continue_with_one_token_resolves_it():
    store = MemoryStore()
    memory = AgentMemory(store)
    _record(memory)
    resolved = resolve_follow_up(store, OWNER, text="continue")
    assert resolved["status"] == "resolved"
    assert resolved["mint"] == MINT_A


def test_follow_up_continue_with_several_tokens_asks_which():
    store = MemoryStore()
    memory = AgentMemory(store)
    _record(memory, mint=MINT_A)
    _record(memory, mint=MINT_B, name="Wrapped SOL", symbol="SOL",
            pools=[POOL_B], investigation_id="inv-b")
    resolved = resolve_follow_up(store, OWNER, text="what changed since the last check?")
    assert resolved["status"] == "needs_user_input"
    assert len(resolved["candidates"]) == 2
    assert {c["mint"] for c in resolved["candidates"]} == {MINT_A, MINT_B}


def test_follow_up_continue_with_no_memory_is_no_context():
    store = MemoryStore()
    resolved = resolve_follow_up(store, OWNER, text="continue")
    assert resolved["status"] == "no_context"


def test_follow_up_non_follow_up_text_without_subject_is_no_context():
    store = MemoryStore()
    memory = AgentMemory(store)
    _record(memory)
    resolved = resolve_follow_up(store, OWNER, text="hello there")
    assert resolved["status"] == "no_context"


def test_follow_up_requires_owner():
    store = MemoryStore()
    with pytest.raises(ValueError):
        resolve_follow_up(store, "", text="continue")
