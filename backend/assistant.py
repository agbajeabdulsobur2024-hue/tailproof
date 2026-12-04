"""AI assistant handler: session context + provider + tool execution.

Flow for ``POST /api/assistant``:

1. Resolve the session (create one when ``session_id`` is absent).
   The session carries ``current_mint`` / ``current_investigation_id``
   so a follow-up never requires repeating the mint.
2. Classify the question deterministically
   (:func:`classify_question` — keyword/phrase based, no LLM, no new
   dependencies). The classifier selects the relevant report
   section(s) and, in the LLM path, the relevant tool(s).
3. Resolve the LLM provider chain via Track E's protocol
   (``tailproof.ai.providers.get_provider_chain``): Gemini first,
   then Groq (D-25). When no provider is configured, or every
   configured provider fails, degrade cleanly to a question-aware
   deterministic reply built from the stored report JSON — no
   invented claims, ``fallback=true``, and the reply states that
   it is quoted from the stored report, not generated AI.
4. With a provider: send the system prompt, a BOUNDED summary of
   the stored report (verdict, identity, market, liquidity,
   evidence refs — built from the stored record only, never the
   full raw report), the bounded session history, and a context
   note (mint + investigation id). The provider is an
   INVESTIGATOR, not a report summariser (founder principle 2):
   the summary is grounding only. The classifier pre-selects the
   tool(s) the question needs, the routing hint requires the
   model to call the pre-selected tool and ground its answer in
   the tool result, and the tool calls execute server-side via
   :func:`complete_with_tools` (``tailproof.ai.tools``) — the
   backend no longer re-implements the tool loop inline. A reply
   that only restates the summary, without tool-grounded
   investigation, is below this standard; the deterministic
   fallback is explicitly NOT investigation — it is a labelled
   quote of the stored report, used only when no provider is
   configured or every provider fails.

Honesty boundary (founder vision, docs/PRODUCT_VISION.md): the
engine cannot fully answer every question the vision lists, and
the assistant must say so — UNKNOWN with why, and what would
close the gap — never invent certainty:

- copycat / original: identity confidence caps at MEDIUM without
  a creation signature; lineage is UNKNOWN; no copycat verdict.
- coordinated trading: UNKNOWN — no coordinated-trading
  detection exists; CoinGecko trade records carry no trader or
  wallet field; volume alone is not evidence of coordination.
- what changed recently: UNKNOWN / partial — the engine covers a
  single window (creation → creation+24h + one Route C
  measurement); multi-window comparison is Phase C work.
- compare two tokens: built in Phase E Tier 1 (the
  ``compare_tokens`` tool + ``POST /api/comparisons``). With two
  completed investigations in the session's comparison slots
  (``session["comparison"]`` — slot A / slot B, additive, never
  the primary slot), it compares only fields both reports
  establish, with comparability stated per field; without two,
  it must not invent a comparison. Inside a comparison, "the
  first one" / "the second one" resolve to slot A / slot B; an
  unqualified "its liquidity" is ambiguous and must be
  clarified, not guessed. Comparison turns attribute to the
  primary investigation's transcript; /compare itself computes
  from stored reports, not transcripts (D7 invariant,
  D7-2026-12-04-01).
- unusual volume / rising or disappearing liquidity: answer only
  from what the report establishes (observed figures, PARTIAL /
  EXACT labels, ``verdict_reason``); unusual-ness is not a
  validated claim.

Dead-code resolution (Phase B audit §2, fix 5) — one owner, one
path:

- Deterministic rendering is owned by
  ``DeterministicFallback.complete`` (``tailproof.ai``): the
  backend's ``_deterministic_reply`` classifies the question,
  builds a section-filtered report dict, and passes it as a
  system message (report JSON) to ``DeterministicFallback``,
  then adds the "quoted from the stored report" label and the
  question-relevant evidence refs. The backend keeps NO parallel
  report renderer.
- The tool loop is owned by ``complete_with_tools``
  (``tailproof.ai.tools``): the backend's LLM path calls it
  instead of re-implementing the loop inline.
- ``llm_provider_configured`` is consumed by startup logging in
  ``backend.main`` (provider name + configured boolean only —
  never a key value).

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
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger("tailproof.backend")

MAX_TOOL_ROUNDS = 2
MAX_HISTORY_MESSAGES = 20
MAX_SUMMARY_CHARS = 4000

_SYSTEM_PROMPT = (
    "You are Tailproof's investigation assistant. Answer only from "
    "the investigation report summary and tool results provided in "
    "this conversation. Never invent a price, volume, liquidity "
    "figure, classification, or verdict. When evidence is missing, "
    "say what is unknown and what would establish it. Distinguish "
    "VERIFIED / OBSERVED / INFERRED / UNKNOWN. Do not claim a token "
    "is safe, and do not present a non-EXACT measurement as exact. "
    "No signal is validated: never present volume, liquidity, or "
    "trading activity as proof of anything unusual, coordinated, or "
    "risky on its own. If a question needs data the report does not "
    "contain — coordinated trading, a change versus an earlier "
    "window, a second token for comparison — say UNKNOWN, say what "
    "evidence would close the gap, and never invent it. If no "
    "investigation exists for the token being asked about, call "
    "investigate_token first."
)

_MINT_RE = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")


# -- question classifier ----------------------------------------------------
# Deterministic, keyword/phrase based. No LLM, no new dependencies.
# A question can match several categories (e.g. "liquidity and
# volume"); the classifier returns the primary category plus every
# category tied at the top score, so the answer draws on the union
# of their sections. Ties break by _CATEGORY_PRIORITY: the
# honesty-boundary categories (comparison, coordination,
# recent-change) win ties, because a question that is partly one of
# those is first a question about what the engine cannot establish.
# EXCEPTION: comparison does not win a tie on a bare lexical
# trigger alone (see _has_two_entity_signal) — "measured vs only
# identified" is a question about one report, not a comparison.

_CATEGORY_PRIORITY = (
    "comparison",
    "coordination",
    "recent-change",
    "evidence",
    "liquidity",
    "volume-market",
    "identity",
    "new-mint",
)

_CATEGORY_PATTERNS: dict[str, tuple[str, ...]] = {
    "liquidity": (
        r"\bliquid",
        r"\bboundary\b",
        r"\bclassificat",
        r"\bwalk\b",
        r"\bvault",
        r"\bdepth\b",
        r"\bslippage\b",
        r"\broute c\b",
        r"\bdeposit",
        r"\blp\b",
    ),
    "volume-market": (
        r"\bvolume",
        r"\bsuspicious\b",
        r"\bunusual\b",
        r"\btrade",
        r"\bprice",
        r"\bmarket",
        r"\bactivit",
        r"\bvolatil",
        r"\bbuy\b",
        r"\bsell\b",
        r"\bpump\b",
        r"\bdump\b",
    ),
    "identity": (
        r"\bidentity\b",
        r"\bname\b",
        r"\bsymbol\b",
        r"\bcreator\b",
        r"\bcreated\b",
        r"\blaunch",
        r"\bpool",
        r"\bmint\b",
        r"\bdecimals\b",
        r"\bconfidence\b",
        r"\bdeployer\b",
        r"\bowner\b",
        r"\bsupply\b",
        r"\bcopycat\b",
        r"\boriginal\b",
        r"\bfake\b",
        r"\breal token\b",
        r"\bwhat is this\b",
    ),
    "evidence": (
        r"\bevidence\b",
        r"\bproof\b",
        r"\bprove\b",
        r"\breceipt",
        r"\bsolscan\b",
        r"\bverif",
        r"\btransaction",
        r"\btx\b",
        r"\bhash\b",
        r"\bsignature\b",
        r"\bsource\b",
        r"\blink\b",
        r"\bfile\b",
        r"\bexplorer\b",
        r"\bconclusion\b",
        r"\bsupport",
    ),
    "new-mint": (
        r"\binvestigat",
        r"\banalys",
        r"\banalyz",
        r"\bscan\b",
        r"\blook into\b",
        r"\bcheck this\b",
        r"\bnew token\b",
    ),
    "coordination": (
        r"\bcoordinat",
        r"\bwash trad",
        r"\bmanipulat",
        r"\binsider",
        r"\bsame wallet",
        r"\bcluster",
        r"\bsybil\b",
    ),
    "recent-change": (
        r"\bchang",
        r"\brecent",
        r"\bincreas",
        r"\bdisappear",
        r"\bdecreas",
        r"\bdrying\b",
        r"\bdraining\b",
        r"\blately\b",
        r"\bcompared to\b",
        r"\bnow vs\b",
    ),
    "comparison": (
        r"\bcompar",
        r"\bversus\b",
        r"\bvs\b",
        r"\bdifference between\b",
        r"\bwhich is better\b",
        r"\btwo tokens\b",
    ),
}

# Comparison needs a genuine two-entity signal. The weak lexical
# triggers (``vs`` / ``versus`` / ``compar*``) also appear inside
# single-report questions ("measured vs only identified", "volume
# vs liquidity"), so on their own they must not win a tie against
# a substantive factual category. Strong signals are the explicit
# two-entity phrases and two distinct valid mint addresses.
_COMPARISON_STRONG_PATTERNS = (
    r"\btwo tokens\b",
    r"\bdifference between\b",
    r"\bwhich is better\b",
)


def _distinct_valid_mints(message: str) -> set[str]:
    """Distinct valid mint addresses named in the message."""
    from tailproof.service import validate_mint_address

    found: set[str] = set()
    for candidate in _MINT_RE.findall(message or ""):
        try:
            found.add(validate_mint_address(candidate))
        except ValueError:
            continue
    return found


def _has_two_entity_signal(message: str, text: str) -> bool:
    """True when the message names two entities to compare.

    An explicit two-entity phrase (``two tokens``, ``difference
    between``, ``which is better``) or two distinct valid mint
    addresses. Bare ``vs`` / ``versus`` / ``compar*`` is not a
    signal on its own.
    """
    if any(
        re.search(pattern, text)
        for pattern in _COMPARISON_STRONG_PATTERNS
    ):
        return True
    return len(_distinct_valid_mints(message)) >= 2


# Report sections each category answers from. "verdict" is always
# included so the answer carries the report's own conclusion (or
# its explicit absence of one) alongside the section.
_CATEGORY_SECTIONS: dict[str, frozenset] = {
    "liquidity": frozenset({"verdict", "liquidity"}),
    "volume-market": frozenset({"verdict", "market"}),
    "identity": frozenset({"verdict", "identity"}),
    "evidence": frozenset({"verdict", "evidence"}),
    "new-mint": frozenset({"verdict", "general"}),
    "general": frozenset(
        {"verdict", "identity", "market", "liquidity", "evidence"}
    ),
    "coordination": frozenset({"verdict", "market"}),
    "recent-change": frozenset({"verdict", "market", "liquidity"}),
    "comparison": frozenset({"verdict"}),
}

# Tools the LLM path offers per category. investigate_token is
# listed in every category because a question may name a token
# with no investigation yet — but it is NOT always offered:
# handle_assistant removes it when a completed (or still running)
# investigation for the token being asked about is already in
# context (see _investigation_already_covers_token). Without that
# guard a follow-up about an already-investigated token could
# start a duplicate engine run. The classifier pre-selects; the
# model still decides whether to call. get_evidence is offered
# for evidence questions; the model must supply a ref fragment
# (a filename, tx hash, or pool address from the summary).
_CATEGORY_TOOLS: dict[str, tuple[str, ...]] = {
    "liquidity": ("investigate_token", "get_liquidity_observations"),
    "volume-market": ("investigate_token", "get_market_overview"),
    "identity": ("investigate_token", "get_market_overview"),
    "evidence": (
        "investigate_token",
        "get_evidence",
        "get_market_overview",
    ),
    "new-mint": ("investigate_token",),
    "general": (
        "investigate_token",
        "get_market_overview",
        "get_liquidity_observations",
        "get_evidence",
    ),
    "coordination": ("investigate_token", "get_market_overview"),
    "recent-change": (
        "investigate_token",
        "get_market_overview",
        "get_liquidity_observations",
    ),
    "comparison": (
        "investigate_token",
        "compare_tokens",
        "get_market_overview",
        "get_liquidity_observations",
    ),
}

# Honesty-boundary notes: appended to the deterministic reply (and
# mirrored as routing hints in the LLM path) when the question
# touches what the engine cannot establish. Each names what is
# missing and what investigation or capability would close the
# gap — a named, deferred capability, never a vague refusal.
_VOLUME_MARKET_NOTE = (
    "No validated signal exists for this token, so no conclusion "
    "is drawn about whether the volume or trading activity is "
    "unusual or suspicious. The volume above is a lower bound "
    "where marked PARTIAL (page-capped fetch), never a total."
)
_COORDINATION_NOTE = (
    "Whether trading was coordinated is UNKNOWN: no "
    "coordinated-trading detection exists in the engine, and the "
    "trade records used here carry no trader or wallet field, so "
    "coordination cannot be established from them. Volume alone "
    "is not evidence of coordination. What would close the gap: "
    "trader-level clustering across wallets — coordinated-trading "
    "detection is a later-milestone capability, not built yet."
)
_RECENT_CHANGE_NOTE = (
    "What changed recently is UNKNOWN from this report: the "
    "engine covers a single window only (creation to "
    "creation+24h, plus one Route C liquidity measurement at T). "
    "There is no second window to compare against. What would "
    "close the gap: multi-window historical comparison — Phase C "
    "work, not built yet."
)
_COPYCAT_NOTE = (
    "Whether this is the original token or a copycat is UNKNOWN: "
    "identity confidence caps at MEDIUM without a creation "
    "signature, and lineage is UNKNOWN. What would resolve it: "
    "an attested creation/lineage link. No copycat verdict is drawn."
)
# Comparison with one investigation in context: the comparison
# itself cannot be made (P1, not built), but the one available
# report's findings are still quoted — discarding them because
# the second investigation is missing would throw away evidence
# the user already has. The note states the limit first, then
# the quoted findings follow.
_COMPARISON_NOTE = (
    "Comparison needs two completed investigations, and this "
    "conversation has one investigation in context. I cannot "
    "compare tokens from a single report, and I will not invent "
    "a comparison. What follows is what the one available "
    "investigation establishes. Investigate the second token "
    "first — send its mint address — then ask to compare them."
)

_COPYCAT_RE = re.compile(r"\b(copycat|fake|original|real token)\b")

_ROUTING_HINTS: dict[str, str] = {
    "liquidity": (
        "Question type: liquidity. Call get_liquidity_observations "
        "with the current investigation id and ground your answer "
        "in its result. The summary is grounding only — investigate "
        "with the tool, do not merely restate the summary."
    ),
    "volume-market": (
        "Question type: market/volume. Call get_market_overview "
        "with the current investigation id and ground your answer "
        "in its result. The summary is grounding only — investigate "
        "with the tool, do not merely restate it. Unusual-ness is "
        "not a validated claim: report the observed figures and "
        "their PARTIAL/complete labels, and state that no validated "
        "signal exists."
    ),
    "identity": (
        "Question type: identity. Call get_market_overview with the "
        "current investigation id and ground your answer in its "
        "result. The summary is grounding only — investigate with "
        "the tool, do not merely restate it. Identity confidence "
        "caps at MEDIUM without a creation signature and lineage is "
        "UNKNOWN; if asked whether this is the original token or a "
        "copycat, say UNKNOWN, state what would resolve it (an "
        "attested creation/lineage link), and draw no copycat verdict."
    ),
    "evidence": (
        "Question type: evidence. Call get_evidence with the "
        "current investigation id and a ref fragment from the "
        "summary (a filename, transaction hash, or pool address) "
        "and ground your answer in the matches it returns. The "
        "summary is grounding only — investigate with the tool, do "
        "not merely restate it."
    ),
    "coordination": (
        "Question type: coordinated trading. No coordinated-trading "
        "detection exists in the engine and the trade records "
        "carry no trader or wallet field. Answer UNKNOWN on "
        "coordination; do not infer it from volume. Say what "
        "evidence would be needed (trader-level clustering across "
        "wallets). Ground any figures you cite in the summary or "
        "in a get_market_overview result."
    ),
    "recent-change": (
        "Question type: what changed recently. The engine covers a "
        "single window only (creation to creation+24h, plus one "
        "Route C measurement). Multi-window comparison is not "
        "built. Answer UNKNOWN or partial on recent change; say "
        "what is missing. Ground any figures you cite in the "
        "summary or in a tool result."
    ),
    "comparison": (
        "Question type: comparison. If the context note names "
        "comparison slots A and B, call compare_tokens with those "
        "investigation ids and ground your answer in its field "
        "rows, difference summary, and warnings — compare only "
        "fields both completed reports establish, state "
        "comparability per field, and draw no verdict, ranking, "
        "or score. If no slots are set, say a second completed "
        "investigation is needed and invite the user to send the "
        "second token's mint; do NOT invent a comparison. "
        "'The first one' means slot A, 'the second one' means "
        "slot B; an unqualified 'its liquidity' or 'its volume' "
        "inside a comparison is ambiguous — ask which token is "
        "meant instead of guessing."
    ),
}


def classify_question(
    message: str, has_investigation: bool = False
) -> tuple[str, list[str]]:
    """Classify a question deterministically.

    Returns ``(primary_category, tied_categories)`` where
    ``tied_categories`` are all categories tied at the top score
    (the answer draws on the union of their sections). Categories:
    ``liquidity``, ``volume-market``, ``identity``, ``evidence``,
    ``new-mint``, ``general``, ``coordination``, ``recent-change``,
    ``comparison``. No keywords match → ``general``.

    A mint address in the message with no investigation in context
    is a ``new-mint`` question (investigate first — there is
    nothing to answer from yet). A ``new-mint`` match with an
    investigation already in context is treated as ``general``:
    the token is already being investigated, so the question is
    answered from its report.

    Comparison is gated: a bare ``vs`` / ``versus`` / ``compar*``
    does not establish comparison intent. Comparison wins a tie
    only with a genuine two-entity signal (see
    ``_has_two_entity_signal``); without one, a tied substantive
    category wins, and comparison wins only when its score is
    strictly greater than every other category's.
    """
    text = (message or "").lower()
    scores: dict[str, int] = {}
    for category, patterns in _CATEGORY_PATTERNS.items():
        score = sum(
            1 for pattern in patterns if re.search(pattern, text)
        )
        if score:
            scores[category] = score
    if not scores:
        if not has_investigation and _extract_mint(message):
            return "new-mint", ["new-mint"]
        return "general", ["general"]
    top = max(scores.values())
    tied = [c for c, s in scores.items() if s == top]
    if not has_investigation and _extract_mint(message):
        return "new-mint", ["new-mint"]
    if has_investigation:
        tied = [c for c in tied if c != "new-mint"]
        if not tied:
            return "general", ["general"]
    if (
        "comparison" in tied
        and len(tied) > 1
        and not _has_two_entity_signal(message, text)
    ):
        # Weak-only comparison trigger tied with a substantive
        # category: the question is first about the report's own
        # facts (e.g. "measured vs only identified" + volume), not
        # about comparing two tokens. Drop comparison so the
        # substantive category wins the tie.
        tied = [c for c in tied if c != "comparison"]
    primary = next(c for c in _CATEGORY_PRIORITY if c in tied)
    return primary, tied


def _sections_for(categories: list[str]) -> set:
    """Union of the report sections the given categories need."""
    sections: set = set()
    for category in categories:
        sections |= set(_CATEGORY_SECTIONS.get(category, set()))
    return sections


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


def _investigation_already_covers_token(
    current_record: dict | None, mint: str | None, message: str
) -> bool:
    """True when starting a fresh investigation would only duplicate one.

    The investigation in context already covers the token being
    asked about when its status is ``completed`` (a stored report
    exists to answer from) or ``running`` (an engine run for that
    token is already in flight), and this turn names no different
    mint — neither the request's ``mint`` nor any valid mint in
    the message text. A ``failed`` investigation covers nothing:
    there is no report and no run in flight, so a retry stays
    possible. A different mint is not covered by definition, so
    investigating it (e.g. the second token of a comparison)
    stays possible. Every mint found in the message is checked,
    not just the first: "compare A and B" names the current token
    first and the new one second.
    """
    if current_record is None:
        return False
    if current_record.get("status") not in ("completed", "running"):
        return False
    current_mint = current_record.get("mint")
    if mint is not None and mint != current_mint:
        return False
    from tailproof.service import validate_mint_address

    for candidate in _MINT_RE.findall(message or ""):
        try:
            named = validate_mint_address(candidate)
        except ValueError:
            continue
        if named != current_mint:
            return False
    return True


def _load_provider_chain() -> list:
    """Ordered configured providers (Gemini, then Groq), or [].

    Reads ``tailproof.ai.providers.get_provider_chain``; an ai
    package without it (or any construction failure) yields an
    empty chain, and the caller degrades to the deterministic
    reply. Never raises for a missing key.
    """
    try:
        from tailproof.ai.providers import get_provider_chain
    except ImportError:
        return []
    try:
        return list(get_provider_chain())
    except Exception:
        return []


def _load_provider():
    """Return the first configured provider, or None.

    None covers: no provider configured (no key for any provider),
    and any provider-construction failure. The caller degrades to
    the deterministic reply. The chain behind this is
    ``tailproof.ai.providers.get_provider_chain`` (Gemini, then
    Groq); see :func:`_load_next_provider` for the fallback step.
    """
    chain = _load_provider_chain()
    return chain[0] if chain else None


def _load_next_provider(failed_name: str):
    """Next provider after ``failed_name`` in the chain, or None.

    The chain fallback: when the primary provider fails before any
    tool has executed, the backend retries the turn with the next
    configured provider (Groq after Gemini) instead of degrading
    straight to the deterministic reply. A missing next provider
    is a normal state — the caller then degrades.
    """
    chain = _load_provider_chain()
    seen_failed = False
    for provider in chain:
        if seen_failed:
            return provider
        if getattr(provider, "name", "") == failed_name:
            seen_failed = True
    return None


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


# -- bounded report summary (LLM path) --------------------------------------

def _build_report_summary(record: dict, max_chars: int = MAX_SUMMARY_CHARS) -> str:
    """Bounded summary of the stored report, for the LLM's context.

    Built from the stored investigation record only — never invents
    data. Verdict, identity (incl. confidence), market summaries,
    liquidity observations, evidence refs. Capped in entries and
    in total characters; never the full raw report. The summary
    carries the honesty labels (PARTIAL lower bound, EXACT vs
    non-EXACT, no validated signal, historical window) so the model
    can answer directly and tools become a supplement.

    The pool list is COMPLETE, never sampled: every discovered
    pool is listed. Pool lines are compact (address, name,
    measurable flag, reason when present) so a 17-pool inventory
    still fits the character cap with the evidence refs and
    footer intact; the per-pool on-chain program is omitted here
    and left to get_market_overview, which returns the full pool
    records. Truncating the inventory would let the model present
    five pools as though they were the whole identified set.
    """
    report = record.get("report") or {}
    mint = report.get("mint") or record.get("mint") or "UNKNOWN"
    lines = [
        "Investigation report summary (stored report for mint "
        f"{mint}, investigation {record.get('investigation_id')}).",
        "",
    ]
    verdict = str(report.get("verdict") or "")
    lines.append(f"Verdict: {verdict}")
    if report.get("verdict_reason"):
        lines.append(str(report["verdict_reason"]))
    lines.append("")
    identity = report.get("identity") or {}
    if identity:
        pools = identity.get("pools") or []
        lines.append(
            f"Identity: {identity.get('name') or 'UNKNOWN'} / "
            f"{identity.get('symbol') or 'UNKNOWN'}; confidence "
            f"{identity.get('confidence') or 'UNKNOWN'}; "
            f"{len(pools)} pool(s) discovered."
        )
        for pool in pools:
            if isinstance(pool, dict):
                line = (
                    f"- {pool.get('address')}: "
                    f"{pool.get('name') or pool.get('dex') or 'unnamed'}; "
                    f"measurable={pool.get('measurable_candidate')}"
                )
                reason = pool.get("not_measured_reason")
                if reason:
                    line += f"; {reason}"
                lines.append(line)
        lines.append(
            f"Listed above: all {len(pools)} discovered pool(s); "
            "the list is complete, not a sample."
        )
        lines.append("")
    market = report.get("market") or []
    for summary in market[:5]:
        if not isinstance(summary, dict):
            continue
        if summary.get("trade_count") is None:
            lines.append(
                f"Market for pool {summary.get('pool')}: trade count "
                "and volume UNKNOWN (missing data is never zero)."
            )
        else:
            completeness = (
                "complete"
                if summary.get("volume_complete")
                else "PARTIAL (page-capped fetch — a lower bound, not the total)"
            )
            price = summary.get("current_price_usd")
            lines.append(
                f"Market for pool {summary.get('pool')}: "
                f"{summary.get('trade_count')} trades, volume "
                f"${summary.get('volume_usd')} ({completeness})"
                + (f", current price ${price}." if price else ".")
            )
    if market:
        lines.append("")
    observations = report.get("liquidity_observations") or []
    for obs in observations[:5]:
        if not isinstance(obs, dict):
            continue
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
    if observations:
        lines.append("")
    refs: list[str] = []
    for entry in record.get("evidence_entries") or []:
        refs.append(
            f"{entry.get('filename', '?')} sha256 {entry.get('sha256', '?')}"
        )
    for obs in observations:
        refs.extend(obs.get("evidence_refs") or [])
    for ref in refs[:10]:
        lines.append(f"Evidence: {ref}")
    if refs:
        lines.append("")
    lines.append(
        "No validated signal exists (no Signal A outcome, no numeric "
        "score, no safety conclusion). Missing data is UNKNOWN, "
        "never zero. Figures cover the creation to creation+24h "
        "window plus one Route C measurement — historical, not current."
    )
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit("\n", 1)[0]
        text += "\n[summary truncated]"
    return text


# -- deterministic fallback (question-aware) ---------------------------------

def _filtered_report(
    record: dict, report: dict, sections: set
) -> dict:
    """Report dict with only the selected sections, for the fallback.

    Always carries mint/verdict/verdict_reason; other sections
    only when selected. The deterministic renderer
    (``DeterministicFallback``) renders exactly the sections
    present, so a question about one section gets that section —
    not the full dump. Evidence entries come from the record (the
    report JSON itself does not carry them).
    """
    filtered: dict = {
        "mint": report.get("mint"),
        "verdict": report.get("verdict"),
        "verdict_reason": report.get("verdict_reason"),
    }
    if "identity" in sections or "general" in sections:
        filtered["identity"] = report.get("identity") or {}
    if "market" in sections or "general" in sections:
        filtered["market"] = report.get("market") or []
    if "liquidity" in sections or "general" in sections:
        filtered["liquidity_observations"] = (
            report.get("liquidity_observations") or []
        )
    if "evidence" in sections or "general" in sections:
        filtered["evidence_entries"] = record.get("evidence_entries") or []
    if "evidence" in sections and "liquidity" not in sections:
        # Evidence-only answers otherwise omit the on-chain refs:
        # the fallback renders evidence_entries (the files) but the
        # boundary transaction, pool and mint live in the
        # observations, which this section does not include. Carry
        # just those refs so the body can cite them; the general
        # path already renders the observations themselves.
        on_chain = [
            r
            for r in _deduped_evidence_refs(record, report)
            if " sha256 " not in r
        ]
        if on_chain:
            filtered["evidence_refs"] = on_chain
    return filtered


def _deduped_evidence_refs(record: dict, report: dict) -> list[str]:
    """All evidence refs for an investigation, deduplicated.

    Built from the record's own fields — never from the
    observation ``evidence_refs`` strings, which repeat the file
    entries with an ``"evidence "`` prefix (service.py builds them
    that way for the report). Order: mint, then per observation the
    boundary transaction and pool, then the stored evidence files.
    """
    refs: list[str] = []
    mint = report.get("mint") or record.get("mint")
    if mint:
        refs.append(f"mint {mint}")
    for obs in report.get("liquidity_observations") or []:
        if not isinstance(obs, dict):
            continue
        tx_hash = obs.get("boundary_tx_hash")
        if tx_hash:
            refs.append(f"boundary tx {tx_hash}")
        pool = obs.get("pool")
        if pool:
            refs.append(f"pool {pool}")
    for entry in record.get("evidence_entries") or []:
        refs.append(
            f"{entry.get('filename', '?')} sha256 {entry.get('sha256', '?')}"
        )
    seen: set[str] = set()
    deduped: list[str] = []
    for ref in refs:
        if ref not in seen:
            seen.add(ref)
            deduped.append(ref)
    return deduped


def _section_evidence_refs(
    record: dict, report: dict, primary: str
) -> list:
    """Evidence refs for the asked-about section(s), not the full dump.

    Liquidity questions get the on-chain refs only (boundary tx +
    pool — never the file list, which the liquidity section does
    not cite); volume/identity/coordination questions get the
    stored files only; evidence/general questions get the full
    deduplicated set, mint first. Comparison gets the full set
    too: it quotes the one available report, so it carries that
    report's refs — returning none here used to empty the LLM
    path's evidence_refs for any comparison-classified question,
    even though the record held evidence.
    """
    refs = _deduped_evidence_refs(record, report)
    files = [r for r in refs if " sha256 " in r]
    on_chain = [r for r in refs if " sha256 " not in r]
    if primary == "liquidity":
        return on_chain
    if primary in ("volume-market", "identity", "coordination"):
        return files
    return refs


_VERIFIED_RE = re.compile(r"\bVERIFIED\b")


def _attach_evidence_refs(
    record: dict, report: dict, primary: str, reply_text: str
) -> tuple[str, list]:
    """Attach the evidence refs for a reply, enforcing provenance.

    Section refs first (see ``_section_evidence_refs``) — no
    category returns none while the record holds evidence, so a
    comparison classification can no longer bypass provenance.
    A reply that labels a claim VERIFIED must cite evidence: if
    the section refs are empty for such a reply, widen to the
    full deduplicated set instead of returning a VERIFIED claim
    with no refs. If the record holds no evidence at all, the
    claim is returned with an explicit uncited caveat rather
    than standing as though it were cited.
    """
    refs = _section_evidence_refs(record, report, primary)
    if refs:
        return reply_text, refs
    if not _VERIFIED_RE.search(reply_text or ""):
        return reply_text, refs
    full = _deduped_evidence_refs(record, report)
    if full:
        return reply_text, full
    return (
        reply_text
        + "\n\nNote: this reply labels a claim VERIFIED but the "
        "stored investigation record holds no evidence reference "
        "to cite for it — treat that claim as uncited.",
        [],
    )


def _deterministic_reply(
    store, session: dict, message: str,
) -> tuple[str, list]:
    """Build a question-aware reply from the stored report JSON only.

    Returns ``(text, evidence_refs)``. The question is classified,
    the stored report is filtered to the relevant section(s), and
    the rendering is delegated to ``DeterministicFallback.complete``
    — the single deterministic renderer (see module docstring).
    Every claim in the text comes from the stored investigation
    record; when there is no usable report the reply says so and
    asks for a mint. Honesty-boundary notes are appended for
    questions the engine cannot fully answer.

    The label is one fixed sentence (audit B7): it states the
    provenance — a quote of the stored report, not generated AI —
    and never states whether a model is configured or failed.
    That distinction is internal wiring; the frontend banner is
    the one place that distinguishes the two fallback reasons,
    and only so the user knows whether to expect generated
    answers at all.
    """
    investigation_id = session.get("current_investigation_id")
    record = (
        store.get_investigation(investigation_id)
        if investigation_id
        else None
    )
    if record is None:
        return (
            "No investigation is in context for this conversation "
            "yet, so I can only quote a stored investigation "
            "report. Send a token mint address to start an "
            "investigation, then ask about it.",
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
            "That investigation failed, so no report was produced "
            "and there is nothing to quote. Try the investigation "
            "again, or investigate a different mint.",
            [],
        )
    report = record.get("report") or {}
    if not report:
        return (
            "This investigation completed but has no stored report, "
            "so there is nothing to quote.",
            [],
        )
    primary, tied = classify_question(message, has_investigation=True)
    # One fixed provenance label (audit B7): a quote of the stored
    # report, not generated AI. No configuration fact, no provider
    # name, no mint — the mint is in the report header already.
    label = (
        "Quoted from the investigation report — not generated by "
        "an AI model."
    )
    # A comparison question no longer early-returns: the single
    # report in context still holds substantive findings, and
    # discarding them (with empty evidence refs) because the
    # second investigation is missing throws away evidence the
    # user already has. Instead the reply quotes the full
    # available report (general sections) and states up front
    # that no comparison can be made from one report. No
    # comparison is ever invented: comparison is P1, not built,
    # and the session holds one investigation in context.
    # A comparison question with both slots set is answered from
    # the stored reports' deterministic comparison — no generated
    # claims, no verdict. Without slots, the existing path below
    # quotes the one available report and states the limit.
    comparison = primary == "comparison"
    if comparison:
        comp_text, comp_refs = _deterministic_comparison_reply(
            store, session
        )
        if comp_text is not None:
            return label + "\n\n" + comp_text, comp_refs
        tied = ["general"]
    # An unqualified field question inside a comparison ("its
    # liquidity", "the volume") names no slot: clarify, do not
    # guess which report to quote. Only when both slots are set —
    # otherwise the primary slot resolves "its" as before.
    if (
        primary in ("liquidity", "volume-market", "identity")
        and _comparison_ambiguous(store, session, message)
    ):
        return label + "\n\n" + _COMPARISON_AMBIGUOUS_NOTE, []
    from tailproof.ai.fallback import DeterministicFallback

    filtered = _filtered_report(
        record, report, _sections_for(tied)
    )
    rendered = DeterministicFallback().complete(
        [
            {
                "role": "system",
                "content": "Investigation report JSON:\n"
                + json.dumps(filtered),
            },
            {"role": "user", "content": message},
        ]
    )
    if comparison:
        text = label + "\n\n" + _COMPARISON_NOTE + "\n\n" + rendered.text
        return _attach_evidence_refs(record, report, primary, text)
    text = label + "\n\n" + rendered.text
    note = None
    if primary == "volume-market":
        note = _VOLUME_MARKET_NOTE
    elif primary == "coordination":
        note = _COORDINATION_NOTE
    elif primary == "recent-change":
        note = _RECENT_CHANGE_NOTE
    elif primary == "identity" and _COPYCAT_RE.search(message or ""):
        note = _COPYCAT_NOTE
    if note:
        text += "\n\n" + note
    return _attach_evidence_refs(record, report, primary, text)


# -- comparison referents (Phase E Tier 1, compare-design §3) -----------
#
# The session carries an ADDITIVE ``comparison`` object (slot A /
# slot B, investigation ids). The primary slot
# (``current_mint`` / ``current_investigation_id``) is NEVER
# rebound for a comparison (D7 invariant, D7-2026-12-04-01): it
# stays the transcript-attribution key and the LLM-context key.
# Slots are filled explicitly only — by an explicit compare
# request, or by a successful ``compare_tokens`` tool call (see
# ``execute_tool`` in ``handle_assistant``).

_COMPARISON_AMBIGUOUS_NOTE = (
    "This conversation is comparing two tokens, and the question "
    "does not say which one it is about. Please say whether you "
    "mean the first one (slot A) or the second one (slot B) — I "
    "will not guess, because the two reports may say different "
    "things."
)

# Phrases that name a comparison slot explicitly.
_SLOT_A_PATTERNS = (r"\bfirst (one|token)\b", r"\bslot a\b")
_SLOT_B_PATTERNS = (r"\bsecond (one|token)\b", r"\bslot b\b")

# Field words whose unqualified use inside a comparison is
# ambiguous ("its liquidity", "the volume", "what is the price").
_COMPARISON_FIELD_PATTERNS = (
    r"\bliquid",
    r"\bvolume\b",
    r"\btrade",
    r"\bprice\b",
    r"\bpool",
    r"\bidentit",
    r"\bname\b",
    r"\bsymbol\b",
    r"\bmarket\b",
)


def _session_comparison_slots(session: dict) -> dict:
    """The session's comparison slots (empty when never set)."""
    from backend.store import comparison_slots

    return comparison_slots(session)


def _comparison_referent(message: str) -> str | None:
    """Which comparison slot a message names: "a", "b", or None."""
    text = (message or "").lower()
    if any(re.search(p, text) for p in _SLOT_A_PATTERNS):
        return "a"
    if any(re.search(p, text) for p in _SLOT_B_PATTERNS):
        return "b"
    return None


def _comparison_context_note(session: dict, store) -> str | None:
    """System note carrying the slot A/B labels for the LLM path.

    Returns None when the session has no complete pair of slots.
    The note names each slot's token and investigation id (so the
    model can call ``compare_tokens`` with them) and states the
    referent + clarification rules.
    """
    slots = _session_comparison_slots(session)
    if not slots["slot_a"] or not slots["slot_b"]:
        return None
    record_a = store.get_investigation(slots["slot_a"])
    record_b = store.get_investigation(slots["slot_b"])
    if record_a is None or record_b is None:
        return None

    def _label(record: dict) -> str:
        report = record.get("report") or {}
        identity = report.get("identity") or {}
        name = identity.get("symbol") or identity.get("name") or ""
        mint = record.get("mint") or ""
        return (
            f"{name + ' ' if name else ''}({mint[:8]}…)"
            if mint
            else (name or "unknown token")
        )

    return (
        "Comparison in this conversation: slot A is "
        f"{_label(record_a)} (investigation {slots['slot_a']}); "
        f"slot B is {_label(record_b)} (investigation "
        f"{slots['slot_b']}). 'The first one' / 'first token' means "
        "slot A; 'the second one' / 'second token' means slot B. "
        "To compare them, call compare_tokens with those two "
        "investigation ids. An unqualified 'its liquidity', 'its "
        "volume', or similar inside this comparison is ambiguous — "
        "ask which token is meant instead of guessing."
    )


def _comparison_ambiguous(store, session: dict, message: str) -> bool:
    """True when a field question inside a comparison names no slot.

    Both slots must be set (otherwise the primary slot resolves
    "its"), the message must ask about a compared field, and it
    must name no referent: no slot phrase, no "both"/"each", no
    comparison word, and neither slot's mint, symbol, or name.
    """
    slots = _session_comparison_slots(session)
    if not slots["slot_a"] or not slots["slot_b"]:
        return False
    text = (message or "").lower()
    if not any(re.search(p, text) for p in _COMPARISON_FIELD_PATTERNS):
        return False
    if _comparison_referent(message) is not None:
        return False
    if re.search(r"\b(compar\w*|both|each|versus|vs)\b", text):
        return False
    for slot_id in (slots["slot_a"], slots["slot_b"]):
        record = store.get_investigation(slot_id)
        if record is None:
            continue
        mint = (record.get("mint") or "").lower()
        if mint and mint in text:
            return False
        identity = (record.get("report") or {}).get("identity") or {}
        for token in (
            (identity.get("symbol") or ""),
            (identity.get("name") or ""),
        ):
            if token and len(token) >= 2 and token.lower() in text:
                return False
    return True


def _deterministic_comparison_reply(store, session: dict):
    """Deterministic comparison reply from the stored reports.

    Returns ``(text, evidence_refs)`` when both comparison slots
    are set and both investigations are completed, else
    ``(None, [])`` so the caller falls back to the single-report
    path. The text is the deterministic difference summary plus
    one line per field row — no generated claims, no verdict.
    """
    from backend.comparison import (
        ComparisonError,
        compute_field_comparisons,
        load_completed_investigation,
    )

    slots = _session_comparison_slots(session)
    if not slots["slot_a"] or not slots["slot_b"]:
        return None, []
    try:
        record_a = load_completed_investigation(store, slots["slot_a"], "A")
        record_b = load_completed_investigation(store, slots["slot_b"], "B")
    except ComparisonError:
        return None, []
    computed = compute_field_comparisons(record_a, record_b)
    lines = [computed["difference_summary"], ""]
    for row in computed["field_comparisons"]:
        line = (
            f"- {row['field']}: A {row['value_a']} vs B {row['value_b']} "
            f"— comparable: {row['comparable']}"
        )
        if row["comparable"] != "yes" and row["comparability_reason"]:
            line += f" ({row['comparability_reason']})"
        elif row["difference"]:
            line += f" (difference: {row['difference']})"
        lines.append(line)
    refs = []
    for record in (record_a, record_b):
        refs.extend(
            _deduped_evidence_refs(record, record.get("report") or {})
        )
    seen: set[str] = set()
    deduped = [r for r in refs if not (r in seen or seen.add(r))]
    return "\n".join(lines), deduped


# -- main handler ------------------------------------------------------------

def handle_assistant(store, tools, session, message, mint, investigation_id):
    """Handle one assistant turn. Returns the API response dict.

    ``session`` is the stored session record (already resolved by
    the caller, which also applied the request's ``mint`` /
    ``investigation_id`` to it). ``tools`` is the registry from
    :func:`backend.tools.build_tools`. Mutates and persists the
    session's context + bounded message history via ``store``.
    Response shape is unchanged: ``session_id``, ``reply``,
    ``tool_calls``, ``evidence_refs``, ``provider``, ``fallback``.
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
    fallback_reason: str | None = None

    if provider is None:
        text, evidence_refs = _deterministic_reply(
            store, session, message
        )
        reply_text = text
        provider_name = "deterministic-fallback"
        fallback = True
        fallback_reason = "not_configured"
    else:
        primary, tied = classify_question(
            message,
            has_investigation=bool(session.get("current_investigation_id")),
        )
        provider_name = getattr(provider, "name", "llm")
        fallback = False
        current = session.get("current_investigation_id")
        current_record = (
            store.get_investigation(current) if current else None
        )
        if current_record and current_record.get("status") == "completed":
            summary = _build_report_summary(current_record)
        elif current_record:
            summary = (
                "No completed investigation report is in context yet: "
                f"investigation {current} is "
                f"{current_record.get('status')}. Answer only from "
                "tool results; do not invent a report."
            )
        else:
            summary = (
                "No investigation is in context yet. If the user "
                "names a token, call investigate_token first."
            )
        messages = [{"role": "system", "content": _SYSTEM_PROMPT}]
        messages.append(
            {
                "role": "system",
                "content": "Investigation report summary:\n" + summary,
            }
        )
        messages.extend(session["messages"])
        context_note = (
            f"Current mint in this conversation: "
            f"{session.get('current_mint') or 'none'}. Current "
            f"investigation: "
            f"{session.get('current_investigation_id') or 'none'}."
        )
        messages.append({"role": "system", "content": context_note})
        comparison_note = _comparison_context_note(session, store)
        if comparison_note:
            messages.append(
                {"role": "system", "content": comparison_note}
            )
        if primary != "general" and primary in _ROUTING_HINTS:
            messages.append(
                {"role": "system", "content": _ROUTING_HINTS[primary]}
            )
        tool_names = _CATEGORY_TOOLS.get(primary, _CATEGORY_TOOLS["general"])
        if not current:
            # No investigation yet: only starting one is useful.
            tool_names = ("investigate_token",)
        elif _investigation_already_covers_token(
            current_record, mint, message
        ):
            # A completed (or still running) investigation for the
            # token being asked about is already in context.
            # Offering investigate_token as well would let the
            # model start a duplicate engine run for that token
            # (~15 live CoinGecko calls; start_investigation has
            # no dedup / already-investigated guard), so only the
            # read tools for the stored report are offered. A
            # different mint named this turn, and a failed
            # investigation (retry), are not covered — see the
            # helper — so investigate_token stays offered for them.
            tool_names = tuple(
                name for name in tool_names if name != "investigate_token"
            )
        tool_schemas = [
            tool.schema()
            for name, tool in tools.items()
            if name in tool_names
        ]

        def execute_tool(call) -> dict:
            tool = tools.get(call.name)
            if tool is None:
                return {"error": f"unknown tool: {call.name}"}
            try:
                result = tool(call.arguments)
            except Exception as exc:
                result = {"error": f"tool {call.name} failed: {exc}"}
            tool_calls_executed.append(
                {"name": call.name, "arguments": call.arguments}
            )
            if (
                call.name == "investigate_token"
                and isinstance(result, dict)
                and result.get("investigation_id")
            ):
                session["current_investigation_id"] = result[
                    "investigation_id"
                ]
                session["current_mint"] = result.get(
                    "mint", session.get("current_mint")
                )
            if (
                call.name == "compare_tokens"
                and isinstance(result, dict)
                and "error" not in result
                and result.get("investigation_a_id")
                and result.get("investigation_b_id")
            ):
                # Explicit compare request: fill the session's
                # comparison slots with the two ids just compared.
                # Additive only — the primary slot is never
                # rebound (D7 invariant, D7-2026-12-04-01).
                from backend.store import set_comparison_slots

                set_comparison_slots(
                    session,
                    result["investigation_a_id"],
                    result["investigation_b_id"],
                )
            return result

        from tailproof.ai.tools import complete_with_tools

        reply = None
        failed_providers: list[str] = []
        try:
            raw = complete_with_tools(
                provider, messages, tool_schemas, execute_tool,
                max_rounds=MAX_TOOL_ROUNDS,
            )
            reply = _normalise_reply(raw, provider_name)
        except Exception as exc:
            failed_providers.append(f"{provider_name} ({exc})")
            # Chain fallback (Gemini → Groq): retry the turn with
            # the next configured provider, but ONLY when no tool
            # has executed yet — re-running after a tool call could
            # start a second investigation or repeat a side effect.
            if not tool_calls_executed:
                nxt = _load_next_provider(provider_name)
                if nxt is not None:
                    provider_name = getattr(nxt, "name", "llm")
                    try:
                        raw = complete_with_tools(
                            nxt, messages, tool_schemas, execute_tool,
                            max_rounds=MAX_TOOL_ROUNDS,
                        )
                        reply = _normalise_reply(raw, provider_name)
                    except Exception as exc2:
                        failed_providers.append(
                            f"{provider_name} ({exc2})"
                        )
        if reply is not None:
            reply_text = reply.text or (
                "The provider returned no text. The executed tool "
                "calls are listed in this reply."
            )
            # Evidence refs come from the current investigation's
            # stored report, when one exists and is complete —
            # restricted to the asked-about section(s), with the
            # VERIFIED-claim rule enforced (see
            # ``_attach_evidence_refs``): no VERIFIED claim goes
            # out without refs while the record holds evidence.
            current = session.get("current_investigation_id")
            if current:
                current_record = store.get_investigation(current)
                if current_record and current_record.get("status") == "completed":
                    reply_text, evidence_refs = _attach_evidence_refs(
                        current_record,
                        current_record.get("report") or {},
                        primary,
                        reply_text,
                    )
        else:
            text, evidence_refs = _deterministic_reply(
                store, session, message
            )
            # The raw provider errors are logged server-side only.
            # The user-facing note is one fixed sentence (audit
            # B6): the assistant couldn't answer, so this reply
            # quotes the report. No provider name, no error payload
            # — the old preamble dumped truncated error JSON.
            logger.warning(json.dumps({
                "event": "assistant_provider_failed",
                "providers": failed_providers,
                "investigation_id": session.get(
                    "current_investigation_id"),
            }))
            reply_text = (
                "The AI assistant couldn't answer right now, so "
                "this reply quotes the investigation report "
                "directly."
                f"\n\n{text}"
            )
            provider_name = "deterministic-fallback"
            fallback = True
            fallback_reason = "provider_failed"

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
        "fallback_reason": fallback_reason,
    }
