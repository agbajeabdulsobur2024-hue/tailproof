"""AI assistant handler: session context + provider + tool execution.

Flow for ``POST /api/assistant``:

1. Resolve the session (create one when ``session_id`` is absent).
   The session carries ``current_mint`` / ``current_investigation_id``
   so a follow-up never requires repeating the mint.
2. Resolve the LLM provider via Track E's protocol
   (``tailproof.ai.providers.get_provider``). When the ``ai`` package
   has not landed, or no provider is configured, or the provider
   fails, degrade cleanly to a deterministic reply built from the
   stored report JSON — no invented claims, ``fallback=true``, and
   the reply states that no LLM is configured.
3. With a provider: send bounded session context + the user message
   with the tool schemas; execute returned tool calls server-side
   via the registry; feed the structured results back for a final
   answer. The LLM never receives raw provider envelopes and never
   invents facts — tool results are the only evidence it may cite.

Provider protocol (Track E, verbatim)::

    @dataclass
    class ToolCall:
        name: str
        arguments: dict
    @dataclass
    class AssistantReply:
        text: str
        tool_calls: list[ToolCall] = field(default_factory=list)
        usage: dict = field(default_factory=dict)
        provider: str = "deterministic-fallback"
    class LLMProvider(Protocol):
        name: str
        def complete(self, messages, tools=None) -> AssistantReply: ...
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

MAX_TOOL_ROUNDS = 2
MAX_HISTORY_MESSAGES = 20

_SYSTEM_PROMPT = (
    "You are Tailproof's investigation assistant. Answer only from "
    "the tool results provided in this conversation and the "
    "investigation report they come from. Never invent a price, "
    "volume, liquidity figure, classification, or verdict. When "
    "evidence is missing, say what is unknown and what would "
    "establish it. Do not claim a token is safe, and do not present "
    "a non-EXACT measurement as exact. If no investigation exists "
    "for the token being asked about, call investigate_token first."
)

_MINT_RE = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")


@dataclass
class ToolCall:
    """A provider-requested tool call (Track E protocol shape)."""

    name: str
    arguments: dict


@dataclass
class AssistantReply:
    """A provider reply (Track E protocol shape)."""

    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    provider: str = "deterministic-fallback"


def _extract_mint(message: str) -> str | None:
    """Find a valid mint address in free text, if one is present."""
    from tailproof.service import validate_mint_address

    for candidate in _MINT_RE.findall(message or ""):
        try:
            return validate_mint_address(candidate)
        except ValueError:
            continue
    return None


def _load_provider():
    """Return Track E's configured provider, or None.

    The brief's protocol specifies
    ``tailproof.ai.providers.get_provider``; as landed by Track E,
    ``get_provider`` lives in the ``tailproof.ai`` package
    (``src/tailproof/ai/__init__.py``) and ``providers.py`` holds
    only the provider classes. Both paths are tried, brief-first,
    so the endpoint works with the landed code. None covers: the
    ``ai`` package not yet landed (ImportError), no provider
    configured (``get_provider`` returns the deterministic
    fallback — detected by name), and any provider-construction
    failure. The caller degrades to the deterministic reply.
    """
    get_provider = None
    for module in ("tailproof.ai.providers", "tailproof.ai"):
        try:
            imported = __import__(module, fromlist=["get_provider"])
            get_provider = getattr(imported, "get_provider", None)
        except ImportError:
            continue
        if get_provider is not None:
            break
    if get_provider is None:
        return None
    try:
        provider = get_provider()
    except Exception:
        return None
    if provider is None:
        return None
    if getattr(provider, "name", "") == "deterministic-fallback":
        return None
    return provider


def _normalise_reply(raw, provider_name: str) -> AssistantReply:
    """Coerce a provider's reply object into AssistantReply shape."""
    text = getattr(raw, "text", "") or ""
    calls = []
    for call in getattr(raw, "tool_calls", None) or []:
        name = getattr(call, "name", None)
        arguments = getattr(call, "arguments", None)
        if isinstance(call, dict):
            name = call.get("name")
            arguments = call.get("arguments")
        if not name:
            continue
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        calls.append(ToolCall(name=name, arguments=arguments))
    usage = getattr(raw, "usage", None) or {}
    if not isinstance(usage, dict):
        usage = {}
    return AssistantReply(
        text=text, tool_calls=calls, usage=usage, provider=provider_name
    )


def _deterministic_reply(store, session: dict, message: str) -> tuple[str, list]:
    """Build a reply from the stored report JSON only — no LLM.

    Returns ``(text, evidence_refs)``. Every claim in the text comes
    from the stored investigation record; when there is no usable
    report the reply says so and asks for a mint.
    """
    investigation_id = session.get("current_investigation_id")
    record = (
        store.get_investigation(investigation_id)
        if investigation_id
        else None
    )
    if record is None:
        return (
            "No investigation is in context for this conversation yet, "
            "and no LLM is configured, so I can only quote a stored "
            "investigation report. Send a token mint address to start "
            "an investigation, then ask about it.",
            [],
        )
    if record.get("status") == "running":
        return (
            f"Investigation {record['investigation_id']} for mint "
            f"{record['mint']} is still running. The report is not "
            "available yet — ask again once it completes.",
            [],
        )
    if record.get("status") == "failed":
        return (
            f"Investigation {record['investigation_id']} for mint "
            f"{record['mint']} failed: "
            f"{record.get('error') or 'unknown error'}. No report "
            "was produced, so there is nothing to quote.",
            [],
        )
    report = record.get("report") or {}
    if not report:
        return (
            "This investigation completed but has no stored report, "
            "so there is nothing to quote.",
            [],
        )
    identity = report.get("identity") or {}
    observations = report.get("liquidity_observations") or []
    market = report.get("market") or []
    verdict = str(report.get("verdict") or "")
    if verdict and not verdict.endswith("."):
        verdict += "."
    lines = [
        "Deterministic reply (no LLM configured) — quoted from the "
        f"stored investigation report for mint {report.get('mint')}:",
        "",
        f"Verdict: {verdict}",
        f"{report.get('verdict_reason') or ''}",
        "",
    ]
    name = identity.get("name") or "UNKNOWN"
    symbol = identity.get("symbol") or "UNKNOWN"
    lines.append(
        f"Identity: {name} / {symbol}; confidence "
        f"{identity.get('confidence') or 'UNKNOWN'}; "
        f"{len(identity.get('pools') or [])} pool(s) discovered."
    )
    for summary in market:
        if summary.get("trade_count") is None:
            lines.append(
                f"Market for pool {summary.get('pool')}: trade count and "
                "volume UNKNOWN (missing data is never zero)."
            )
        else:
            completeness = (
                "complete"
                if summary.get("volume_complete")
                else "PARTIAL (page-capped fetch — a lower bound, not the total)"
            )
            lines.append(
                f"Market for pool {summary.get('pool')}: "
                f"{summary.get('trade_count')} trades, volume "
                f"${summary.get('volume_usd')} ({completeness})."
            )
    if not observations:
        lines.append("No liquidity measurement was performed in this check.")
    for obs in observations:
        if obs.get("error"):
            lines.append(
                f"Liquidity for pool {obs.get('pool')}: measurement "
                f"failed — {obs.get('error')}"
            )
        else:
            lines.append(
                f"Liquidity for pool {obs.get('pool')}: boundary "
                f"liquidity ${obs.get('boundary_liquidity_usd')} at "
                f"transaction {obs.get('boundary_tx_hash')}, "
                f"classification {obs.get('classification')} "
                f"(rules {obs.get('classification_version')})."
            )
    lines.append("")
    lines.append(
        "This is a quote of the stored report, not a new analysis. "
        "No risk conclusion is drawn: no signal is validated."
    )
    evidence_refs = []
    for entry in record.get("evidence_entries") or []:
        evidence_refs.append(
            f"{entry.get('filename', '?')} sha256 {entry.get('sha256', '?')}"
        )
    for obs in observations:
        evidence_refs.extend(obs.get("evidence_refs") or [])
    return "\n".join(lines), evidence_refs


def handle_assistant(store, tools, session, message, mint, investigation_id):
    """Handle one assistant turn. Returns the API response dict.

    ``session`` is the stored session record (already resolved by
    the caller, which also applied the request's ``mint`` /
    ``investigation_id`` to it). ``tools`` is the registry from
    :func:`backend.tools.build_tools`. Mutates and persists the
    session's context + bounded message history via ``store``.
    """
    # -- resolve context from the request/session ----------------------
    if investigation_id:
        record = store.get_investigation(investigation_id)
        if record is not None:
            session["current_investigation_id"] = investigation_id
            session["current_mint"] = record["mint"]
    if mint:
        session["current_mint"] = mint
    if not session.get("current_mint"):
        found = _extract_mint(message)
        if found:
            session["current_mint"] = found
    # A mint in the message with no investigation yet starts one so
    # the follow-up has something to ask about — but only via the
    # tool path below (the provider) or the deterministic reply's
    # guidance; the deterministic path never invents a report.
    session.setdefault("messages", [])
    session["messages"].append({"role": "user", "content": message})
    session["messages"] = session["messages"][-MAX_HISTORY_MESSAGES:]

    provider = _load_provider()
    tool_calls_executed: list[dict] = []
    evidence_refs: list[str] = []

    if provider is None:
        text, evidence_refs = _deterministic_reply(store, session, message)
        reply_text = text
        provider_name = "deterministic-fallback"
        fallback = True
    else:
        provider_name = getattr(provider, "name", "llm")
        fallback = False
        messages = [{"role": "system", "content": _SYSTEM_PROMPT}]
        messages.extend(session["messages"])
        context_note = (
            f"Current mint in this conversation: "
            f"{session.get('current_mint') or 'none'}. Current "
            f"investigation: "
            f"{session.get('current_investigation_id') or 'none'}."
        )
        messages.append({"role": "system", "content": context_note})
        tool_schemas = [tool.schema() for tool in tools.values()]
        try:
            raw = provider.complete(messages, tools=tool_schemas)
            reply = _normalise_reply(raw, provider_name)
        except Exception as exc:
            text, evidence_refs = _deterministic_reply(
                store, session, message
            )
            reply_text = (
                f"The configured LLM provider ({provider_name}) "
                f"failed ({exc}); falling back to the stored report. "
                f"\n\n{text}"
            )
            provider_name = "deterministic-fallback"
            fallback = True
            reply = None
        if reply is not None:
            rounds = 0
            while reply.tool_calls and rounds < MAX_TOOL_ROUNDS:
                rounds += 1
                tool_messages = []
                for call in reply.tool_calls:
                    tool = tools.get(call.name)
                    if tool is None:
                        result = {
                            "error": f"unknown tool: {call.name}"
                        }
                    else:
                        try:
                            result = tool(call.arguments)
                        except Exception as exc:
                            result = {"error": f"tool {call.name} failed: {exc}"}
                    tool_calls_executed.append(
                        {"name": call.name, "arguments": call.arguments}
                    )
                    if call.name == "investigate_token" and isinstance(
                        result, dict
                    ) and result.get("investigation_id"):
                        session["current_investigation_id"] = result[
                            "investigation_id"
                        ]
                        session["current_mint"] = result.get(
                            "mint", session.get("current_mint")
                        )
                    tool_messages.append({
                        "role": "tool",
                        "name": call.name,
                        "content": json.dumps(result),
                    })
                messages.extend(tool_messages)
                try:
                    raw = provider.complete(messages, tools=tool_schemas)
                    reply = _normalise_reply(raw, provider_name)
                except Exception as exc:
                    reply = AssistantReply(
                        text=(
                            "The provider failed while answering with "
                            f"tool results ({exc}). The tool calls ran; "
                            "their results are listed in this reply."
                        ),
                        provider=provider_name,
                    )
                    break
            reply_text = reply.text or (
                "The provider returned no text. The executed tool "
                "calls are listed in this reply."
            )
            # Evidence refs come from the current investigation's
            # stored report, when one exists and is complete.
            current = session.get("current_investigation_id")
            if current:
                current_record = store.get_investigation(current)
                if current_record and current_record.get("status") == "completed":
                    for entry in current_record.get("evidence_entries") or []:
                        evidence_refs.append(
                            f"{entry.get('filename', '?')} sha256 "
                            f"{entry.get('sha256', '?')}"
                        )
                    report = current_record.get("report") or {}
                    for obs in report.get("liquidity_observations") or []:
                        evidence_refs.extend(obs.get("evidence_refs") or [])

    session["messages"].append({"role": "assistant", "content": reply_text})
    session["messages"] = session["messages"][-MAX_HISTORY_MESSAGES:]
    store.save_session(session)
    return {
        "session_id": session["session_id"],
        "reply": reply_text,
        "tool_calls": tool_calls_executed,
        "evidence_refs": evidence_refs,
        "provider": provider_name,
        "fallback": fallback,
    }
