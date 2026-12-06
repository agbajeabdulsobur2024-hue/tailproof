"""Investigation planner for the Tailproof investigator.

The planner turns a classified question and the conversation's
investigation context into an explicit, deterministic plan: which
registered backend tools to call, in what order, with what
arguments — and what cannot be established, as gaps. No LLM is
involved: the plan is derived from the question category, the
investigation's state, and the tools actually registered.

Registry-driven: a step is planned only when its tool is present
in the registry. A tool the registry does not have (e.g.
``compare_tokens`` before the Tier 1 comparison work merges)
becomes a gap, never a planned call that cannot execute. The
planner never plans a duplicate investigation: when the
investigation in context already covers the token being asked
about, ``investigate_token`` is not planned (the caller computes
that guard with the same rule as the assistant's
``_investigation_already_covers_token`` and passes it in as
``allow_investigate``).

The plan is exposed in the assistant response (``plan`` field) so
the investigation is demonstrable end-to-end without a live LLM:
the deterministic path executes exactly these steps through the
registered tools and the interpreter renders the results.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .uncertainty import GAP_CATALOG, gap_for

__all__ = [
    "PlanContext",
    "PlanGap",
    "PlanStep",
    "InvestigationPlan",
    "build_plan",
]

_COPYCAT_RE = re.compile(r"\b(copycat|fake|original|real token)\b")

# Explicit investigation verbs: a different token named in the
# message is treated as a new investigation subject only when the
# question asks to investigate it. Without a verb, a base58
# address in the message is more likely a pool or transaction
# reference than a new token.
_INVESTIGATE_VERB_RE = re.compile(
    r"\b(investigat\w*|analys\w*|analyz\w*|scan\b|look into|check this)\b",
    re.IGNORECASE,
)

# Questions that are first about what the engine cannot establish:
# the plan still grounds its figures in the read tools, and the
# unanswerable part is a gap.
_HONESTY_BOUNDARY_TOPICS: dict[str, str] = {
    "coordination": "coordination",
    "recent-change": "recent-change",
    "risk": "risk",
}

# Categories whose read tools answer the question from the stored
# report. ``general`` reads both market and liquidity sections.
_READ_CATEGORIES: frozenset[str] = frozenset(
    {"liquidity", "volume-market", "identity", "evidence", "general"}
)


@dataclass
class PlanStep:
    """One tool call in the plan."""

    tool: str
    arguments: dict
    purpose: str

    def to_dict(self) -> dict:
        return {
            "tool": self.tool,
            "arguments": dict(self.arguments),
            "purpose": self.purpose,
        }


@dataclass
class PlanGap:
    """One thing the plan cannot establish."""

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


@dataclass
class InvestigationPlan:
    """The plan for one assistant turn."""

    category: str
    categories: list[str]
    steps: list[PlanStep] = field(default_factory=list)
    gaps: list[PlanGap] = field(default_factory=list)
    answerable: bool = True
    summary: str = ""

    def to_dict(self) -> dict:
        return {
            "category": self.category,
            "categories": list(self.categories),
            "steps": [step.to_dict() for step in self.steps],
            "gaps": [gap.to_dict() for gap in self.gaps],
            "answerable": self.answerable,
            "summary": self.summary,
        }


@dataclass
class PlanContext:
    """Everything the planner needs; the caller computes it."""

    message: str
    primary: str
    tied: list[str]
    has_investigation: bool
    investigation_id: str | None
    investigation_status: str | None  # completed/running/failed/None
    current_mint: str | None
    named_mints: tuple[str, ...] = ()
    comparison_slots: tuple[str | None, str | None] | None = None
    allow_investigate: bool = True
    # False in the deterministic path: it only reads stored
    # reports and never starts an engine run (and so spends no
    # live CoinGecko calls). True in the LLM path, where
    # investigate_token is offered to the model.
    execute_investigations: bool = True
    category_tools: dict[str, tuple[str, ...]] = field(default_factory=dict)
    available_tools: frozenset[str] = frozenset()
    # D-INT-3: the symbol a "new-token" question names (no mint,
    # no investigation for it). Carried so the plan's gap can name
    # the token instead of speaking about it abstractly.
    new_token_symbol: str | None = None


def _gap(topic: str, **overrides: str) -> PlanGap:
    unknown = gap_for(topic, **overrides)
    return PlanGap(
        topic=unknown.topic,
        what=unknown.what,
        why=unknown.why,
        closes_gap=unknown.closes_gap,
    )


def _read_steps_for(
    ctx: PlanContext, categories: list[str]
) -> tuple[list[PlanStep], list[PlanGap]]:
    """Read-tool steps for the tied categories, registry-checked.

    Each category's tools come from the caller's category→tools
    mapping; a tool absent from the registry becomes a gap instead
    of a step. Duplicate tools across tied categories are planned
    once. ``investigate_token`` is never a read step — it is
    planned separately, only when a new investigation is needed.
    """
    steps: list[PlanStep] = []
    gaps: list[PlanGap] = []
    seen: set[str] = set()
    for category in categories:
        for tool_name in ctx.category_tools.get(category, ()):
            if tool_name == "investigate_token":
                continue
            if tool_name in seen:
                continue
            seen.add(tool_name)
            if tool_name not in ctx.available_tools:
                gaps.append(
                    _gap(
                        "tool-unavailable",
                        what=f"The {tool_name} result.",
                        why=(
                            f"The {tool_name} tool is not available "
                            "in this build, so the evidence it "
                            "would return cannot be read."
                        ),
                        closes_gap=(
                            f"The {tool_name} tool, registered "
                            "against the investigation engine."
                        ),
                    )
                )
                continue
            arguments: dict = {
                "investigation_id": ctx.investigation_id,
            }
            if tool_name == "get_evidence":
                arguments["ref"] = _evidence_ref_fragment(ctx.message)
            steps.append(
                PlanStep(
                    tool=tool_name,
                    arguments=arguments,
                    purpose=(
                        f"Read the {category} evidence for "
                        f"investigation {ctx.investigation_id}."
                    ),
                )
            )
    return steps, gaps


def _evidence_ref_fragment(message: str) -> str:
    """A reference fragment for get_evidence, or "" for all evidence.

    A 32–44 char base58 token in the message (a tx hash, pool, or
    mint address) is used as the fragment; otherwise the empty
    fragment, which matches all stored evidence — the right
    behaviour for "show me the evidence", where filtering would
    hide records the user asked to see.
    """
    found = re.findall(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b", message or "")
    return found[0] if found else ""


def build_plan(ctx: PlanContext) -> InvestigationPlan:
    """Build the investigation plan for one turn.

    The plan is deterministic: same question + context always
    yields the same steps and gaps. It never invents a tool, an
    investigation id, or a mint — every argument comes from the
    context the caller established.
    """
    gaps: list[PlanGap] = []
    steps: list[PlanStep] = []
    answerable = True
    summary = ""

    # D-INT-3 (master closure, 6 Dec 2026): an out-of-scope
    # question, or one naming a token with no investigation,
    # cannot be answered from the stored report — plan no read
    # steps at all, so neither the deterministic path nor the LLM
    # grounding pass can quote unrelated report sections as an
    # answer. Scoped to a conversation that HAS an investigation:
    # with none in context the existing no-investigation branch
    # below already answers honestly ("no token supplied"), and
    # its wording is pinned by existing tests.
    if ctx.primary in ("out-of-scope", "new-token") and ctx.has_investigation:
        if ctx.primary == "new-token" and ctx.new_token_symbol:
            gaps.append(
                _gap(
                    "new-token",
                    what=(
                        "Findings about the newly named token "
                        f"({ctx.new_token_symbol})."
                    ),
                )
            )
            summary = (
                f"Token {ctx.new_token_symbol} was named without "
                "a mint; no investigation exists for it."
            )
        else:
            gaps.append(_gap("out-of-scope"))
            summary = (
                "The question is not about the investigation in "
                "context."
            )
        return InvestigationPlan(
            category=ctx.primary,
            categories=list(ctx.tied),
            steps=steps,
            gaps=gaps,
            answerable=False,
            summary=summary,
        )

    # -- honesty-boundary topics: figures are grounded, the verdict
    #    itself is a gap -------------------------------------------
    for category in ctx.tied:
        topic = _HONESTY_BOUNDARY_TOPICS.get(category)
        if topic:
            gaps.append(_gap(topic))
    if ctx.primary == "identity" and _COPYCAT_RE.search(ctx.message or ""):
        gaps.append(_gap("copycat"))
    if ctx.primary == "volume-market":
        gaps.append(_gap("volume-signal"))

    # -- no investigation in context --------------------------------
    # M-01: a comparison turn whose two slot reports are both
    # known has its context already — the pair IS the context, so
    # it falls through to the comparison branch below instead of
    # refusing for want of a primary investigation. (The frontend
    # normally sends investigation_id = slot A as well; this
    # covers a pair sent on its own.)
    _comparison_ready = (
        ctx.primary == "comparison"
        and bool(ctx.comparison_slots)
        and bool(ctx.comparison_slots[0])
        and bool(ctx.comparison_slots[1])
    )
    if (
        (not ctx.has_investigation or not ctx.investigation_id)
        and not _comparison_ready
    ):
        if ctx.named_mints or ctx.current_mint:
            mint = (ctx.named_mints or (ctx.current_mint,))[0]
            if (
                ctx.allow_investigate
                and ctx.execute_investigations
                and "investigate_token" in ctx.available_tools
            ):
                steps.append(
                    PlanStep(
                        tool="investigate_token",
                        arguments={"mint": mint},
                        purpose=(
                            "Start an investigation for the named "
                            "mint; no report exists yet to answer from."
                        ),
                    )
                )
                gaps.append(_gap("report-pending"))
                summary = (
                    f"Start an investigation for mint {mint}; the "
                    "report is not available yet."
                )
            elif ctx.execute_investigations:
                gaps.append(_gap("no-investigation"))
                answerable = False
                summary = "No investigation is in context."
            else:
                # Deterministic path: it reads stored reports and
                # never starts an engine run.
                gaps.append(_gap("investigation-start"))
                answerable = False
                summary = (
                    "No investigation is in context; a new one "
                    "cannot be started from this conversation."
                )
        else:
            gaps.append(_gap("no-mint"))
            answerable = False
            summary = "No token was supplied to investigate."
        return InvestigationPlan(
            category=ctx.primary,
            categories=list(ctx.tied),
            steps=steps,
            gaps=gaps,
            answerable=answerable,
            summary=summary,
        )

    # -- investigation exists: state decides what can be read -----
    status = ctx.investigation_status
    if status == "running":
        gaps.append(_gap("report-pending"))
        answerable = False
        summary = "The investigation is still running."
        return InvestigationPlan(
            category=ctx.primary,
            categories=list(ctx.tied),
            steps=steps,
            gaps=gaps,
            answerable=answerable,
            summary=summary,
        )
    if status == "failed":
        gaps.append(_gap("investigation-failed"))
        if (
            ctx.allow_investigate
            and ctx.execute_investigations
            and "investigate_token" in ctx.available_tools
        ):
            steps.append(
                PlanStep(
                    tool="investigate_token",
                    arguments={"mint": ctx.current_mint},
                    purpose=(
                        "Retry the failed investigation for the "
                        "token in context."
                    ),
                )
            )
            summary = "The investigation failed; retry it."
        else:
            if not ctx.execute_investigations:
                gaps.append(_gap("investigation-start"))
            answerable = False
            summary = "The investigation failed."
        return InvestigationPlan(
            category=ctx.primary,
            categories=list(ctx.tied),
            steps=steps,
            gaps=gaps,
            answerable=answerable,
            summary=summary,
        )

    # -- completed investigation: read tools, plus comparison ------
    if ctx.primary == "comparison":
        comparison_steps, comparison_gaps = _comparison_plan(ctx)
        steps.extend(comparison_steps)
        gaps.extend(comparison_gaps)
        # A comparison question still quotes the one available
        # report (general read) when no compare_tokens step was
        # planned — discarding it would throw away evidence the
        # user already has. The gap states the comparison itself
        # cannot be made.
        if not any(s.tool == "compare_tokens" for s in comparison_steps):
            read_steps, read_gaps = _read_steps_for(ctx, ["general"])
            steps.extend(read_steps)
            gaps.extend(read_gaps)
        summary = (
            "Compare two completed investigations."
            if any(s.tool == "compare_tokens" for s in comparison_steps)
            else "Quote the one available investigation; comparison needs a second."
        )
        return InvestigationPlan(
            category=ctx.primary,
            categories=list(ctx.tied),
            steps=steps,
            gaps=gaps,
            answerable=bool(steps),
            summary=summary,
        )

    # A different token named: when the question explicitly asks to
    # investigate it, start that investigation instead of answering
    # from the current report. Otherwise answer from the current
    # report AND say so — the named token has no investigation in
    # context, and answering about it from another token's report
    # would be silent misattribution. A base58 address in the
    # message is often a pool or transaction reference, not a new
    # token, so the verb check keeps those questions on the
    # current report.
    other_mints = [m for m in ctx.named_mints if m != ctx.current_mint]
    if other_mints and _INVESTIGATE_VERB_RE.search(ctx.message or ""):
        if (
            ctx.allow_investigate
            and ctx.execute_investigations
            and "investigate_token" in ctx.available_tools
        ):
            steps.append(
                PlanStep(
                    tool="investigate_token",
                    arguments={"mint": other_mints[0]},
                    purpose=(
                        "Start an investigation for the newly named "
                        "mint; the current report is about a "
                        "different token."
                    ),
                )
            )
            gaps.append(_gap("report-pending"))
            summary = (
                f"Start an investigation for mint {other_mints[0]}; "
                "the report is not available yet."
            )
            return InvestigationPlan(
                category=ctx.primary,
                categories=list(ctx.tied),
                steps=steps,
                gaps=gaps,
                answerable=answerable,
                summary=summary,
            )
        gaps.append(_gap("investigation-start"))
    elif other_mints:
        gaps.append(
            _gap(
                "other-mint",
                what=(
                    "Findings about the token named in the question "
                    f"({other_mints[0]})."
                ),
            )
        )

    read_steps, read_gaps = _read_steps_for(ctx, ctx.tied)
    steps.extend(read_steps)
    gaps.extend(read_gaps)
    # A question about BOTH volume and liquidity gets the
    # relationship tool (the two sections side by side, with the
    # explicit no-validated-relationship statement). A question
    # about one section only does NOT — the relationship tool
    # returns both sections, so planning it for a single-section
    # question would leak the other section's figures into the
    # answer and break the question-aware separation the
    # deterministic path guarantees. The LLM path offers exactly
    # the plan's tools, so this rule governs both paths.
    if (
        "volume-market" in ctx.tied
        and "liquidity" in ctx.tied
        and "analyse_volume_liquidity_relationship"
        in ctx.available_tools
        and not any(
            s.tool == "analyse_volume_liquidity_relationship"
            for s in steps
        )
    ):
        steps.append(
            PlanStep(
                tool="analyse_volume_liquidity_relationship",
                arguments={"investigation_id": ctx.investigation_id},
                purpose=(
                    "Report volume and liquidity side by side for "
                    "a question about both."
                ),
            )
        )
    if not steps:
        answerable = False
        summary = "No tool can establish this question."
    else:
        summary = (
            f"Answer from the stored report via "
            f"{', '.join(s.tool for s in steps)}."
        )
    return InvestigationPlan(
        category=ctx.primary,
        categories=list(ctx.tied),
        steps=steps,
        gaps=gaps,
        answerable=answerable,
        summary=summary,
    )


def _comparison_plan(
    ctx: PlanContext,
) -> tuple[list[PlanStep], list[PlanGap]]:
    """Comparison steps, or the gaps explaining why none exist.

    compare_tokens runs only when the registry has it AND both
    investigation ids are known. A second mint named without a
    completed investigation plans investigate_token for it (when
    allowed) instead of inventing a comparison.
    """
    steps: list[PlanStep] = []
    gaps: list[PlanGap] = []
    slots = ctx.comparison_slots or (None, None)
    slot_a, slot_b = slots
    # The current investigation fills an empty slot.
    if slot_a is None and ctx.investigation_id:
        slot_a = ctx.investigation_id
    if slot_a and slot_b:
        if "compare_tokens" in ctx.available_tools:
            steps.append(
                PlanStep(
                    tool="compare_tokens",
                    arguments={
                        "investigation_a_id": slot_a,
                        "investigation_b_id": slot_b,
                    },
                    purpose=(
                        "Compare the two completed investigations "
                        "field by field."
                    ),
                )
            )
            return steps, gaps
        gaps.append(_gap("comparison-unavailable"))
        return steps, gaps
    # One investigation known; a second mint named this turn can be
    # investigated so the comparison becomes possible afterwards.
    # In the deterministic path (execute_investigations False) the
    # step is not planned — the gap below states the comparison
    # cannot be made yet.
    other_mints = [m for m in ctx.named_mints if m != ctx.current_mint]
    if (
        other_mints
        and ctx.allow_investigate
        and ctx.execute_investigations
        and "investigate_token" in ctx.available_tools
    ):
        steps.append(
            PlanStep(
                tool="investigate_token",
                arguments={"mint": other_mints[0]},
                purpose=(
                    "Start an investigation for the second token so "
                    "the two can be compared once it completes."
                ),
            )
        )
    gaps.append(_gap("comparison-single"))
    return steps, gaps
