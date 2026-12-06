"""Uncertainty explanation for the Tailproof investigator.

Every claim the investigator cannot establish is an explicit
``Unknown``: what is unknown, why it cannot be established from
the evidence available, and what evidence or capability would
close the gap. A missing observation is never zero, an
unavailable capability is never silently skipped, and no
uncertainty is ever converted into confidence.

The gap catalog is the single home of the honesty-boundary
wording (previously scattered as module constants in
``backend/assistant.py``). The planner creates gaps from it; the
interpreter renders them. Nothing here calls an LLM, a provider,
or a live service.
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["Unknown", "GAP_CATALOG", "explain_unknowns", "gap_for"]


@dataclass
class Unknown:
    """One thing the investigator cannot establish."""

    topic: str
    what: str
    why: str
    closes_gap: str

    def to_dict(self) -> dict:
        return {
            "topic": self.topic,
            "what": self.what,
            "why": self.why,
            "closes_gap": self.closes_gap,
        }


# Canonical gap definitions. ``what`` states the missing fact,
# ``why`` states the evidence or capability limit, ``closes_gap``
# names the concrete evidence or capability that would resolve it.
# Wording is user-facing: no branch names, no internal jargon.
GAP_CATALOG: dict[str, dict[str, str]] = {
    "coordination": {
        "what": "Whether trading was coordinated.",
        "why": (
            "No coordinated-trading detection exists in the engine, "
            "and the trade records used here carry no trader or "
            "wallet field, so coordination cannot be established "
            "from them. Volume alone is not evidence of coordination."
        ),
        "closes_gap": (
            "Trader-level clustering across wallets — "
            "coordinated-trading detection is a later-milestone "
            "capability, not built yet."
        ),
    },
    "recent-change": {
        "what": "What changed recently.",
        "why": (
            "The engine covers a single window only (creation to "
            "creation+24h, plus one Route C liquidity measurement "
            "at T). There is no second window to compare against."
        ),
        "closes_gap": (
            "Multi-window historical comparison — Phase C work, "
            "not built yet."
        ),
    },
    "copycat": {
        "what": "Whether this is the original token or a copycat.",
        "why": (
            "Identity confidence caps at MEDIUM without a creation "
            "signature, and lineage is UNKNOWN."
        ),
        "closes_gap": (
            "An attested creation/lineage link. No copycat verdict "
            "is drawn."
        ),
    },
    "comparison-single": {
        "what": "A comparison between two tokens.",
        "why": (
            "Comparison needs two completed investigations, and "
            "this conversation has one investigation in context. "
            "A comparison cannot be made from a single report."
        ),
        "closes_gap": (
            "Investigate the second token first — send its mint "
            "address — then ask to compare them."
        ),
    },
    "comparison-unavailable": {
        "what": "A comparison between two tokens.",
        "why": (
            "The comparison capability is not available in this "
            "build, so two completed investigations cannot be "
            "compared yet."
        ),
        "closes_gap": (
            "The token-comparison capability, which compares only "
            "fields both completed reports establish."
        ),
    },
    "report-pending": {
        "what": "The investigation report.",
        "why": (
            "The investigation is still running, so its report is "
            "not available yet."
        ),
        "closes_gap": "Ask again once the investigation completes.",
    },
    "investigation-failed": {
        "what": "The investigation report.",
        "why": (
            "That investigation failed, so no report was produced."
        ),
        "closes_gap": (
            "Try the investigation again, or investigate a "
            "different mint."
        ),
    },
    "no-investigation": {
        "what": "Any finding about this token.",
        "why": (
            "No investigation is in context for this conversation "
            "yet, so there is no stored report to answer from."
        ),
        "closes_gap": (
            "Send a token mint address to start an investigation, "
            "then ask about it."
        ),
    },
    "no-mint": {
        "what": "Which token to investigate.",
        "why": "No token mint was supplied in this conversation.",
        "closes_gap": (
            "Send a token mint address to start an investigation."
        ),
    },
    "investigation-start": {
        "what": "A new investigation for this token.",
        "why": (
            "The deterministic assistant only answers from stored "
            "investigation reports; it does not start new engine "
            "runs from a conversation."
        ),
        "closes_gap": (
            "Start the investigation from the web application and "
            "ask again once it completes."
        ),
    },
    "other-mint": {
        "what": "Findings about the other token named in the question.",
        "why": (
            "The question names a token with no investigation in "
            "context, so this answer is from the investigation "
            "already in context — not from an investigation of the "
            "named token."
        ),
        "closes_gap": (
            "Investigate the named token, then ask about it."
        ),
    },
    "tool-unavailable": {
        "what": "The tool result.",
        "why": (
            "The tool is not available in this build, so the "
            "evidence it would return cannot be read."
        ),
        "closes_gap": (
            "The tool, registered against the investigation engine."
        ),
    },
    "volume-signal": {
        "what": "Whether the volume or trading activity is unusual or suspicious.",
        "why": (
            "No validated signal exists for this token, so no "
            "conclusion is drawn about whether the volume or "
            "trading activity is unusual or suspicious. Volume "
            "marked PARTIAL is a lower bound (page-capped fetch), "
            "never a total."
        ),
        "closes_gap": (
            "A validated signal for this token — no signal is "
            "validated, so none is claimed."
        ),
    },
    "risk": {
        "what": "Whether this token is risky or safe.",
        "why": (
            "Tailproof measures evidence; it does not score risk, "
            "and no validated risk model exists in this build. "
            "The investigation's evidence verdict is not a safety "
            "judgement, and no volume or liquidity figure on its "
            "own proves a token safe or risky."
        ),
        "closes_gap": (
            "A validated risk model, with the evidence it would "
            "require stated in advance — no such model exists, "
            "so none is claimed."
        ),
    },
    # D-INT-3 (master closure, 6 Dec 2026): the deterministic
    # fallback used to answer any unclassifiable question by
    # dumping the generic report. A question that is not about
    # the investigation at all, or that names a token with no
    # investigation, cannot be answered from the stored report —
    # the gap says so instead of quoting unrelated sections.
    "out-of-scope": {
        "what": "An answer to a question outside this investigation.",
        "why": (
            "The assistant answers questions about the token "
            "already investigated in this conversation, from its "
            "stored report. A question about something else is "
            "not covered by that report, so no section of it "
            "answers the question."
        ),
        "closes_gap": (
            "Ask a question about the investigated token — its "
            "identity, pools, market activity, liquidity, or "
            "evidence — or send another token's mint to start a "
            "new investigation."
        ),
    },
    "new-token": {
        "what": "Findings about the newly named token.",
        "why": (
            "The question names a token symbol with no mint "
            "address and no investigation in this conversation. "
            "A symbol cannot be resolved to a mint by guessing, "
            "and the stored report is about a different token, "
            "so answering from it would be misattribution."
        ),
        "closes_gap": (
            "Send the named token's Solana mint address, then "
            "ask about it — a new investigation will be started "
            "for that mint."
        ),
    },
}


def gap_for(topic: str, **overrides: str) -> Unknown:
    """Build an ``Unknown`` from the catalog, with optional overrides.

    Unknown topics raise KeyError: a gap the catalog does not know
    is a code error, not a user-facing state — the investigator
    must never invent gap wording at runtime.
    """
    entry = GAP_CATALOG[topic]
    return Unknown(
        topic=topic,
        what=overrides.get("what", entry["what"]),
        why=overrides.get("why", entry["why"]),
        closes_gap=overrides.get("closes_gap", entry["closes_gap"]),
    )


def explain_unknowns(plan, tool_results: list) -> list[Unknown]:
    """Unknowns for a turn: plan gaps plus tool failures.

    Plan gaps (capability limits, honesty boundaries) come first,
    in plan order. Each failed tool step adds a ``tool-error``
    unknown naming the tool and the error: a tool that cannot
    establish something is reported, never silently dropped. A
    tool result carrying an ``error`` key is a failed step even
    when the call itself returned a dict.
    """
    unknowns: list[Unknown] = []
    for gap in getattr(plan, "gaps", []) or []:
        # Gaps arrive as PlanGap dataclass objects from the
        # planner (attribute access); dicts are accepted too, so
        # callers that build plans by hand keep working.
        if isinstance(gap, dict):
            topic = gap.get("topic", "unknown")
            what = gap.get("what", "")
            why = gap.get("why", "")
            closes_gap = gap.get("closes_gap", "")
        else:
            topic = getattr(gap, "topic", "unknown")
            what = getattr(gap, "what", "")
            why = getattr(gap, "why", "")
            closes_gap = getattr(gap, "closes_gap", "")
        unknowns.append(
            Unknown(
                topic=topic,
                what=what,
                why=why,
                closes_gap=closes_gap,
            )
        )
    for entry in tool_results or []:
        result = entry.get("result") or {}
        error = result.get("error") if isinstance(result, dict) else None
        if error:
            unknowns.append(
                Unknown(
                    topic="tool-error",
                    what=f"The {entry.get('tool')} result.",
                    why=f"The tool reported an error: {error}",
                    closes_gap=(
                        "A successful run of the same tool once "
                        "its underlying data is available."
                    ),
                )
            )
    return unknowns
