"""D-A4 (6 Dec 2026): mint-less follow-ups on a finished task.

The A-M re-run (ACCEPTANCE_RUN_2.md) showed two mint-less
follow-ups — "What is the progress of the investigation?" and
"What did the investigation find?" — answered with a
needs-input demand instead of the finished task's report,
because route_assistant_turn section 3 interpreted the
follow-up as a new objective before checking the finished
task's report, and interpret_objective never used the session's
current_mint. The word "find" was also parsed as the token
symbol "FIND" (the bare-symbol pattern is case-insensitive).

A mint-less follow-up about the finished task must return the
task's report (or its progress), not demand the mint again.
A turn that names a NEW token (a symbol) or explicitly asks
for a fresh run still needs its mint — that behaviour is
preserved, not removed. Zero live CoinGecko calls.

D-A4-R1 (verifier RED, 6 Dec 2026): the first fix required the
bare-symbol candidate to be uppercase, which broke the §3 gate's
new-token detection — a lowercase "investigate bonk" was then
answered from the old token's report instead of demanding the
mint. The correction keeps symbol detection case-insensitive
and excludes ordinary words via the stopwords only (FIND/FOUND),
and widens the fresh-run check to a trailing "fresh". The four
D-A4-R1 tests below pass on the base AND on the corrected fix;
they guard the regression, they are not fail-before tests.

D-A6 (6 Dec 2026, ACCEPTANCE_RUN_3.md §5): "What about BONK —
investigate that too." was answered from the old token's report
instead of demanding BONK's mint. The §3 gate only recognised a
symbol directly following an investigation verb (or with a $
prefix); "BONK" follows "about", so it was missed, and
"investigate that" captures stopword "THAT". The D-A6 tests
below fail on the base and pass on the fix, except the guards
marked as passing on both: a turn naming the CURRENT token's
own symbol, or an ordinary word in the symbol slot, still
returns the stored report.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.agent_objective import extract_ambiguous_symbol
from backend.assistant_tasks import route_assistant_turn
from backend.store import MemoryStore
from backend.task_service import TaskService
from backend.tasks import new_task
from backend.tools import build_tools

MINT = "9Pq7aLAbhDG2tTnS22cm6kuysZVcZpLFE368HWuypump"
POOL = "HAUVBmNthCFmG9SRXMvZ1GAXNpU955hkPdSAsC2cx4C8"
TX = "52uZBtUyRxXG1B6u9S6i7YhmW1qHZuNFtpLsbSscMjYsrK2Wq796m9Wa2bW2bFL3nCA9iug2RA4cBV8iuM1aLYp"


def _report(generated_at: str) -> dict:
    return {
        "mint": MINT,
        "generated_at_utc": generated_at,
        "verdict": "INSUFFICIENT EVIDENCE",
        "verdict_reason": "Route C measured one pool only.",
        "attribution": "Powered by CoinGecko (https://www.coingecko.com)",
        "identity": {
            "name": "DogWifJob", "symbol": "JOB", "decimals": 6,
            "confidence": "MEDIUM",
            "pools": [{"address": POOL, "program": "pumpswap"}],
        },
        "market": [{
            "pool": POOL, "trade_count": 999,
            "volume_usd": "53796.66", "volume_complete": False,
        }],
        "liquidity_observations": [{
            "pool": POOL, "boundary_liquidity_usd": "131859.82",
            "boundary_tx_hash": TX, "classification": "EXACT",
            "evidence_refs": [f"boundary tx {TX}"],
        }],
        "errors": [],
        "evidence_entries": [
            {"filename": "check-9Pq7aLAb.md", "sha256": "a" * 64}
        ],
    }


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _setup(*, state: str = "completed"):
    """(store, service, tools, session, task, investigation_id).

    The stored investigation's report is fresh (1h old). The
    session has a terminal task bound to it, as in the A-M
    re-run (where the task finished "partial").
    """
    now = datetime.now(timezone.utc)
    generated = _iso(now - timedelta(hours=1))
    store = MemoryStore()
    investigation_id = "inv-da4"
    store.save_investigation({
        "investigation_id": investigation_id,
        "mint": MINT,
        "status": "completed",
        "created_at": generated,
        "report": _report(generated),
    })
    service = TaskService(store)
    task = new_task(
        f"Investigate {MINT}", "web:test",
        {"kind": "token_investigation", "mint": MINT},
    )
    task["state"] = state
    task["result"] = {
        "investigation_id": investigation_id,
        "objective": {"mint": MINT},
        "summary": "Token investigation for mint.",
        "termination": state,
    }
    store.save_task(task)
    tools = build_tools(store, lambda mint, pool=None: {
        "investigation_id": investigation_id,
        "status": "completed", "mint": mint,
    })
    session = {
        "session_id": "s-da4",
        "messages": [],
        "current_mint": MINT,
        "current_investigation_id": investigation_id,
        "current_task_id": task["task_id"],
    }
    return store, service, tools, session, task, investigation_id


def _route(store, service, tools, session, message):
    runs: list[str] = []
    response = route_assistant_turn(
        store, tools, session, message, None, None,
        task_service=service, runtime=object(),
        run_task=lambda task_id: runs.append(task_id),
    )
    return response, runs


# -- the symbol-parsing fault ------------------------------------------

def test_find_is_not_a_symbol():
    # The exact D-A4 evidence: "find" after "investigation" is an
    # ordinary verb, never a ticker.
    assert extract_ambiguous_symbol(
        "What did the investigation find?") is None
    assert extract_ambiguous_symbol(
        "What did the investigation find? Give me the full report."
    ) is None
    assert extract_ambiguous_symbol(
        "What is the progress of the investigation?") is None
    # Pinned behaviour preserved: a genuinely uppercase bare
    # symbol is still reported.
    assert extract_ambiguous_symbol("Investigate BONK") == "BONK"
    assert extract_ambiguous_symbol("analyse WIF") == "WIF"
    assert extract_ambiguous_symbol("Investigate this token") is None


# -- the follow-up routing fault ----------------------------------------

def test_mintless_progress_follow_up_returns_task_report():
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session,
        "What is the progress of the investigation?",
    )
    assert response["task_id"] == task["task_id"]
    assert response["task_state"] == "completed"
    assert runs == []
    assert "No token mint was supplied" not in response["reply"]
    assert "Token symbol" not in response["reply"]
    assert "131859.82" in response["reply"]


def test_mintless_find_follow_up_returns_task_report():
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session,
        "What did the investigation find? Give me the full report.",
    )
    assert response["task_id"] == task["task_id"]
    assert response["task_state"] == "completed"
    assert runs == []
    assert "No token mint was supplied" not in response["reply"]
    assert "Token symbol" not in response["reply"]
    assert "'FIND'" not in response["reply"]
    assert "131859.82" in response["reply"]


def test_mintless_follow_up_on_partial_task_returns_report():
    # The A-M re-run's task finished "partial", not "completed".
    store, service, tools, session, task, inv = _setup(
        state="partial")
    response, runs = _route(
        store, service, tools, session,
        "What did the investigation find?",
    )
    assert response["task_id"] == task["task_id"]
    assert response["task_state"] == "partial"
    assert runs == []
    assert "No token mint was supplied" not in response["reply"]
    assert "Token symbol" not in response["reply"]
    assert "131859.82" in response["reply"]


# -- guard: the needs-input behaviour is preserved, not removed --------

def test_new_token_follow_up_still_needs_input():
    # "Investigate BONK" with a finished task in context names a
    # NEW token without a mint: the mint must still be asked
    # for, never guessed. This passes before and after the fix;
    # it guards against the fix routing new objectives to the
    # old task's report.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "Investigate BONK",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'BONK'" in response["reply"]
    assert len(store.list_tasks()) == 1


# -- D-A4-R1: the §3 gate must see non-uppercase symbols and --------
# -- trailing "fresh" — these pass on the base AND on the fix. ---

def test_lowercase_new_token_follow_up_still_needs_input():
    # D-A4-R1: a lowercase ticker is still a ticker. The first
    # fix (uppercase-only symbol detection) answered this from
    # the OLD token's report — a regression vs base.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "investigate bonk",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'BONK'" in response["reply"]
    assert len(store.list_tasks()) == 1


def test_titlecase_new_token_follow_up_still_needs_input():
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "Investigate Bonk",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'BONK'" in response["reply"]
    assert len(store.list_tasks()) == 1


def test_lowercase_check_symbol_follow_up_still_needs_input():
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "check wif",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'WIF'" in response["reply"]
    assert len(store.list_tasks()) == 1


def test_trailing_fresh_follow_up_still_needs_input():
    # D-A4-R1: "Investigate this token fresh" is an explicit
    # fresh-run request (the A-M objective's own wording), even
    # though no noun follows "fresh". It must demand the mint
    # for the fresh run, not answer from the old report.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session,
        "Investigate this token fresh",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "No token mint was supplied" in response["reply"]
    assert len(store.list_tasks()) == 1


# -- D-A6: the "What about X" form names a NEW token --------------
# -- (ACCEPTANCE_RUN_3.md §5, 6 Dec 2026) -------------------------
# -- These fail on the base and pass on the fix, except the -------
# -- guards marked as passing on both. ----------------------------

def test_what_about_bonk_evidence_follow_up_still_needs_input():
    # D-A6: the exact evidence phrasing. "BONK" follows "about",
    # not an investigation verb, and "investigate that" captures
    # stopword "THAT" — the base answers from the OLD token's
    # report instead of demanding BONK's mint.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session,
        "What about BONK — investigate that too.",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'BONK'" in response["reply"]
    assert "131859.82" not in response["reply"]
    assert len(store.list_tasks()) == 1


def test_what_about_bare_follow_up_still_needs_input():
    # The bare form, with no investigation verb at all.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "What about BONK",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'BONK'" in response["reply"]
    assert "131859.82" not in response["reply"]
    assert len(store.list_tasks()) == 1


def test_how_about_follow_up_still_needs_input():
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "How about SOL",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'SOL'" in response["reply"]
    assert len(store.list_tasks()) == 1


def test_what_about_dollar_symbol_follow_up_still_needs_input():
    # Guard: passes on the base too ($ prefix is already
    # detected); pinned so the widened detector never loses it.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "What about $BONK",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'BONK'" in response["reply"]
    assert len(store.list_tasks()) == 1


def test_and_symbol_follow_up_still_needs_input():
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "And BONK?",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'BONK'" in response["reply"]
    assert "131859.82" not in response["reply"]
    assert len(store.list_tasks()) == 1


def test_look_at_symbol_follow_up_still_needs_input():
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "Also look at WIF",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol 'WIF'" in response["reply"]
    assert "131859.82" not in response["reply"]
    assert len(store.list_tasks()) == 1


def test_what_about_current_token_returns_report():
    # Guard: passes on the base too. "JOB" is the finished
    # task's own symbol — the turn is about the token already
    # in context, so it is answered from the stored report,
    # never a mint demand.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "What about JOB?",
    )
    assert response["task_id"] == task["task_id"]
    assert response["task_state"] == "completed"
    assert runs == []
    assert "Token symbol" not in response["reply"]
    assert "No token mint was supplied" not in response["reply"]
    assert "131859.82" in response["reply"]


def test_what_about_ordinary_word_returns_report():
    # Guard: passes on the base too. An ordinary word in the
    # symbol slot ("the", "volume") is not a token. The reply
    # quotes the stored report — for a volume question it
    # renders the market volume ($53796.66), not the boundary
    # liquidity figure the progress/find questions quote.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session,
        "What about the volume?",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol" not in response["reply"]
    assert "No token mint was supplied" not in response["reply"]
    assert "53796.66" in response["reply"]


def test_look_at_report_returns_report():
    # Guard: passes on the base too. "Look at the report" asks
    # about the finished task's report, not a new token.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session, "Look at the report",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol" not in response["reply"]
    assert "No token mint was supplied" not in response["reply"]
    assert "131859.82" in response["reply"]


def test_and_what_follow_up_returns_report():
    # Guard: passes on the base too. The A-M run's boundary
    # follow-up ends "...and what does it mean?" — "what" after
    # "and" is an ordinary word, never a token.
    store, service, tools, session, task, inv = _setup()
    response, runs = _route(
        store, service, tools, session,
        "What is the boundary liquidity for the main pool, "
        "and what does it mean?",
    )
    assert response["task_id"] == task["task_id"]
    assert runs == []
    assert "Token symbol" not in response["reply"]
    assert "No token mint was supplied" not in response["reply"]
    assert "131859.82" in response["reply"]


def test_what_about_symbol_detection():
    # Direct unit pin for the widened detector (imported here
    # so the file still collects on the base, where the
    # function does not exist yet — this test then fails).
    from backend.agent_objective import extract_new_token_symbol

    assert extract_new_token_symbol(
        "What about BONK — investigate that too.") == "BONK"
    assert extract_new_token_symbol("What about BONK") == "BONK"
    assert extract_new_token_symbol("How about SOL") == "SOL"
    assert extract_new_token_symbol("What about $BONK") == "BONK"
    assert extract_new_token_symbol("And BONK?") == "BONK"
    assert extract_new_token_symbol("Also look at WIF") == "WIF"
    # The verb-anchored path is preserved, not replaced.
    assert extract_new_token_symbol("Investigate BONK") == "BONK"
    assert extract_new_token_symbol("investigate bonk") == "BONK"
    # The current token's own symbol is excluded.
    assert extract_new_token_symbol(
        "What about JOB?", current_symbol="JOB") is None
    assert extract_new_token_symbol(
        "What about BONK?", current_symbol="JOB") == "BONK"
    # Ordinary words in the symbol slot are not tokens.
    assert extract_new_token_symbol("What about the volume?") is None
    assert extract_new_token_symbol("What about it?") is None
    assert extract_new_token_symbol("Look at the report") is None
    assert extract_new_token_symbol(
        "What is the boundary liquidity for the main pool, "
        "and what does it mean?") is None
    # The D-A4 follow-ups still detect nothing.
    assert extract_new_token_symbol(
        "What is the progress of the investigation?") is None
    assert extract_new_token_symbol(
        "What did the investigation find?") is None
