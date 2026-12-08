"""WS2 — registered tool execution with the §6.3 result envelope.

Only registered tools execute, through this module. The executor:

- calls the tool server-side with validated arguments;
- wraps every result — success or failure — in a predictable
  envelope (action id, tool, status, timing, provider, usage,
  observations, evidence refs, coverage, structured error);
- maps tool failures to structured error codes
  (``provider_unavailable``, ``rate_limited``, ``timeout``,
  ``invalid_subject``, ``not_found``, ``not_ready``,
  ``partial_data``, ``internal_error``). A failed tool call is
  NEVER treated as evidence: the envelope carries the error and
  no observation, and the evaluator turns it into a gap.

Tool results are untrusted data: nothing in a result is executed,
and no result text is ever parsed as an instruction (the
deterministic planner keys off structured fields only; the LLM
planner receives results inside an explicitly untrusted-data
block — see :mod:`backend.agent_planner`).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

# Failures worth one bounded retry (transient only). Invalid
# input, authorisation failures and hard budget blocks are never
# retried — re-running them cannot succeed.
TRANSIENT_ERROR_CODES = frozenset({
    "provider_unavailable", "rate_limited", "timeout", "partial_data",
})

MAX_PERSISTED_RESULT_CHARS = 8000


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _error_code_for(result: dict) -> str:
    """Classify a tool's ``{"error": ...}`` dict into a code."""
    text = str(result.get("error") or "").lower()
    if "unknown investigation" in text:
        return "not_found"
    if "still running" in text:
        return "not_ready"
    if "invalid mint" in text:
        return "invalid_subject"
    if "rate limit" in text or "429" in text:
        return "rate_limited"
    if "timed out" in text or "timeout" in text:
        return "timeout"
    if "failed" in text and "investigation" in text:
        return "upstream_failed"
    if "unavailable" in text:
        return "provider_unavailable"
    return "internal_error"


def _evidence_refs_for(tool_name: str, result: dict) -> list[str]:
    """Evidence references a tool result actually carries."""
    refs: list[str] = []
    if tool_name == "investigate_token":
        if result.get("investigation_id"):
            refs.append(str(result["investigation_id"]))
    elif tool_name == "await_investigation":
        if result.get("investigation_id"):
            refs.append(str(result["investigation_id"]))
        refs.extend(str(r) for r in result.get("evidence_refs") or [])
    elif tool_name == "get_market_overview":
        # Pool addresses are identifiers in the payload, not
        # retrievable evidence records: listing them here would
        # send the agent on a fruitless get_evidence lookup.
        # Evidence refs come from the liquidity observations and
        # the await summary instead.
        pass
    elif tool_name == "get_liquidity_observations":
        for obs in result.get("liquidity_observations") or []:
            if not isinstance(obs, dict):
                continue
            if obs.get("boundary_tx_hash"):
                refs.append(str(obs["boundary_tx_hash"]))
            refs.extend(str(r) for r in obs.get("evidence_refs") or [])
    elif tool_name == "get_evidence":
        for match in result.get("matches") or []:
            if isinstance(match, str):
                refs.append(match)
            elif isinstance(match, dict) and match.get("filename"):
                refs.append(str(match["filename"]))
    # De-duplicate, preserving order.
    seen: set[str] = set()
    unique: list[str] = []
    for ref in refs:
        if ref and ref not in seen:
            seen.add(ref)
            unique.append(ref)
    return unique


def _coverage_for(tool_name: str, result: dict) -> dict:
    """What the result establishes about source coverage."""
    if tool_name == "get_market_overview":
        market = result.get("market")
        return {
            "market_data": "available" if market else "empty",
            "identity": "available"
            if (result.get("identity") or {}).get("name")
            else "empty",
        }
    if tool_name == "get_liquidity_observations":
        observations = result.get("liquidity_observations")
        return {
            "solana_evidence": "available" if observations else "empty",
        }
    if tool_name == "get_evidence":
        return {"evidence": "found" if result.get("found") else "not_found"}
    if tool_name == "await_investigation":
        return {"investigation": result.get("status") or "unknown"}
    if tool_name == "investigate_token":
        return {"investigation": result.get("status") or "unknown"}
    return {}


# String keys whose values are identifiers and must never be
# cut by compaction (pool/mint addresses, hashes, filenames).
_IDENTIFIER_KEYS = frozenset({
    "address", "pool", "mint", "token_mint", "base_token_address",
    "quote_token_address", "boundary_tx_hash", "investigation_id",
    "filename", "task_id",
})


def _compact_value(value, *, in_list_item: bool = False,
                   key: str | None = None):
    """Recursively compact a tool result for persistence.

    Drops the bulk no envelope consumer reads while keeping
    every structured field the evaluator, result composer and
    memory recorder read from ``data`` (identity name/symbol/
    pools, market rows and their trade/volume scalars, verdict,
    relationship, liquidity observations):

    - a list nested inside a list item is dropped outright —
      the bulk in practice (a market row's ``ohlcv_candles``,
      25 candles, is ~6,000 chars on the JOB record);
    - a string longer than 120 chars is cut to 120 chars
      (long prose such as ``not_measured_reason`` /
      ``ohlcv_status`` stays present, shortened); inside a
      list item the cut is 48 chars for non-identifier strings
      — a 26-pool identity list carries 26 long
      ``not_measured_reason`` strings, and at 120 chars each
      the compacted copy still exceeds the cap and the fit
      step below would have to drop whole pools to fit, which
      would understate the pool count. Identifier strings
      (addresses, hashes, mints) are never cut, so pool sets
      and evidence refs stay exact;
    - scalars, short strings and list-item dicts are kept whole,
      so counts (``len(pools)``, ``len(market)``) and pool
      addresses survive compaction.
    """
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if isinstance(item, list) and in_list_item:
                continue
            # A list item's own scalar values inherit its flag
            # (so the 48-char cut applies to them); a nested
            # dict/list under a non-item keeps the 120-char cut.
            out[key] = _compact_value(
                item, in_list_item=in_list_item, key=key,
            )
        return out
    if isinstance(value, list):
        return [
            _compact_value(item, in_list_item=True) for item in value
        ]
    if isinstance(value, str):
        limit = 120
        if in_list_item and key not in _IDENTIFIER_KEYS:
            limit = 48
        if len(value) > limit:
            return value[:limit] + "…"
    return value


def _fit_to_budget(compacted: dict, budget: int) -> dict | None:
    """Trim the largest lists until ``compacted`` fits ``budget``.

    Last resort for pathological results whose compacted form
    still exceeds the cap (e.g. a token with far more pools
    than JOB's 26): drop trailing items of the largest list,
    largest first, so the structured scalars always survive.
    Returns None when no list can be trimmed any further.
    """
    while len(json.dumps(compacted, default=str)) > budget:
        lists: list[list] = []

        def _collect(value) -> None:
            if isinstance(value, dict):
                for item in value.values():
                    _collect(item)
            elif isinstance(value, list):
                lists.append(value)
                for item in value:
                    _collect(item)

        _collect(compacted)
        trimmable = [lst for lst in lists if len(lst) > 1]
        if not trimmable:
            return None
        largest = max(
            trimmable,
            key=lambda lst: len(json.dumps(lst, default=str)),
        )
        largest.pop()
    return compacted


def _truncate(result: dict) -> dict:
    """Bound the persisted copy of a tool result.

    The envelope keeps the full structured fields the evaluator
    needs (status, refs, coverage); the raw ``data`` payload is
    truncated so a large report cannot bloat the action store.

    The truncation must stay structured: the evaluator, the
    result composer and the memory recorder all read
    ``data``'s identity/market/liquidity fields. Replacing a
    large result with an opaque text summary destroyed exactly
    those fields — a completed JOB investigation (26 pools,
    15,222-char market overview) read back as pools 0 / market
    0 and ended PARTIAL on identity and market context even
    though the engine report was complete (market-overview
    data-path gap, 8 Dec 2026). The full result is still
    carried untruncated in the envelope's ``observations``; the
    compacted ``data`` copy keeps the same fields, minus bulk.
    """
    text = json.dumps(result, default=str)
    if len(text) <= MAX_PERSISTED_RESULT_CHARS:
        return result
    if not isinstance(result, dict):
        return {
            "_truncated": True,
            "_chars": len(text),
            "summary": text[:MAX_PERSISTED_RESULT_CHARS],
        }
    compacted = _compact_value(result)
    fitted = _fit_to_budget(
        compacted, MAX_PERSISTED_RESULT_CHARS - 64
    )
    if fitted is None:
        return {
            "_truncated": True,
            "_chars": len(text),
            "summary": text[:MAX_PERSISTED_RESULT_CHARS],
        }
    fitted["_truncated"] = True
    fitted["_chars"] = len(text)
    return fitted


def execute_action(registry: dict, action: dict) -> dict:
    """Execute one validated action; return the §6.3 envelope.

    ``action`` must already have passed
    :class:`backend.agent_policy.PolicyValidator` — this function
    never re-validates the model, it executes the registry.
    """
    tool_name = action["tool_name"]
    tool = registry[tool_name]
    started = _now_iso()
    provider = getattr(tool, "provider", None) or "tailproof"
    try:
        result = tool(action["arguments"])
    except Exception as exc:  # noqa: BLE001 - tool failure → envelope
        return {
            "action_id": action["action_id"],
            "tool_name": tool_name,
            "status": "failed",
            "started_at": started,
            "completed_at": _now_iso(),
            "provider": provider,
            "usage": {"request_count": 1},
            "observations": [],
            "evidence_refs": [],
            "coverage": {},
            "data": None,
            "error": {
                "code": "timeout"
                if isinstance(exc, TimeoutError)
                else "internal_error",
                "message": str(exc) or exc.__class__.__name__,
            },
        }
    if not isinstance(result, dict):
        result = {"value": result}
    completed = _now_iso()
    if "error" in result:
        return {
            "action_id": action["action_id"],
            "tool_name": tool_name,
            "status": "failed",
            "started_at": started,
            "completed_at": completed,
            "provider": provider,
            "usage": {"request_count": 1},
            "observations": [],
            "evidence_refs": [],
            "coverage": {},
            "data": _truncate(result),
            "error": {
                "code": _error_code_for(result),
                "message": str(result.get("error")),
            },
        }
    return {
        "action_id": action["action_id"],
        "tool_name": tool_name,
        "status": "succeeded",
        "started_at": started,
        "completed_at": completed,
        "provider": provider,
        "usage": {"request_count": 1},
        "observations": [result],
        "evidence_refs": _evidence_refs_for(tool_name, result),
        "coverage": _coverage_for(tool_name, result),
        "data": _truncate(result),
        "error": None,
    }
