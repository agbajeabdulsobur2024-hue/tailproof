"""WS2 — evaluator (agent spec §5.3).

After each action the evaluator answers, from persisted tool
observations only:

- which success criteria are satisfied, and by what evidence;
- which are not, and why (gap);
- whether observations conflict;
- what is unknown because data is missing;
- whether another action is justified — and if so, which tool.

The evaluator is deterministic. It never invents a finding, and
it never treats a tool error as evidence (a failed envelope
satisfies nothing; it becomes a gap). It does NOT emit
report-level evidence classifications: founder decision 5
reserves VERIFIED / OBSERVED / INFERRED / UNKNOWN as WS3
report-level classes. The evaluator's vocabulary is coverage
(``satisfied`` / ``open`` / ``blocked`` / ``finishable``),
gaps, conflicts and unknowns — the report layer classifies
claims later, from this record.

Decisions: ``continue`` (a justified next tool exists),
``complete`` (all checkable criteria satisfied),
``partial`` (useful result, some criteria blocked),
``needs_input`` (essential input missing),
``failed`` (no usable result and no way forward).
``replan`` is a seventh decision value in the founder's
vocabulary (autonomous-agent spec, 6 Dec 2026): the plan was
rejected or invalid, so a new plan must be generated. It is
recorded by the runtime on plan rejection (see
``backend.agent_runtime``) — ``evaluate`` itself never returns
it, because the evaluator does not see plan rejections.
``cancelled`` is a WS1 task state, not an evaluator decision:
cancellation is user-initiated and the runtime enforces it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# The founder's autonomous-decision vocabulary (spec §10):
# CONTINUE / REPLAN / NEEDS_USER_INPUT / PARTIAL / COMPLETED /
# FAILED, plus CANCELLED as a WS1 task state. ``evaluate`` returns
# the five values it can decide from observations; ``replan`` is
# recorded by the runtime on plan rejection.
DECISIONS = (
    "continue",
    "replan",
    "complete",
    "partial",
    "needs_input",
    "failed",
)

# Criterion id -> the tool whose success can satisfy it.
# G4: ``risk`` is satisfied by get_risk_findings (verdict +
# none_drawn); ``volume_liquidity_relationship`` by
# analyse_volume_liquidity_relationship (market + liquidity side
# by side, relationship not_assessed).
_CRITERION_TOOL = {
    "resolve_identity": "get_market_overview",
    "market_context": "get_market_overview",
    "solana_evidence": "get_liquidity_observations",
    "evidence_references": "get_evidence",
    "risk": "get_risk_findings",
    "volume_liquidity_relationship": "analyse_volume_liquidity_relationship",
}


def _criterion_kind(description: str) -> str | None:
    """Map a caller-supplied criterion to a known kind by keyword."""
    text = (description or "").lower()
    if "identit" in text:
        return "resolve_identity"
    if "market" in text or "coingecko" in text:
        return "market_context"
    if "solana" in text or "liquidit" in text or "on-chain" in text:
        return "solana_evidence"
    if "evidence" in text or "reference" in text:
        return "evidence_references"
    if "explain" in text or "finding" in text or "unknown" in text:
        return "findings_explained"
    if (
        "risk" in text or "safe" in text or "scam" in text
        or "rug" in text
    ):
        return "risk"
    if "volume" in text and "liquid" in text:
        return "volume_liquidity_relationship"
    return None


@dataclass
class Evaluation:
    """The evaluator's verdict for one loop iteration."""

    decision: str
    reason: str
    criteria: dict = field(default_factory=dict)
    gaps: list[dict] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    next_tool: str | None = None
    next_arguments: dict | None = None

    def to_dict(self) -> dict:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "criteria": self.criteria,
            "gaps": self.gaps,
            "conflicts": self.conflicts,
            "unknowns": self.unknowns,
            "next_tool": self.next_tool,
            "next_arguments": self.next_arguments,
        }


def _successful(observations: list[dict], tool_name: str) -> list[dict]:
    return [
        env for env in observations
        if env.get("tool_name") == tool_name
        and env.get("status") == "succeeded"
    ]


def _failed(observations: list[dict], tool_name: str) -> list[dict]:
    return [
        env for env in observations
        if env.get("tool_name") == tool_name
        and env.get("status") == "failed"
    ]


def _criterion_status(criterion: dict, observations: list[dict],
                      state) -> tuple[str, str]:
    """(status, note) for one criterion from observations.

    Statuses: satisfied / open / blocked. ``finishable``
    criteria are satisfied by the runtime composing the final
    result, so they never block the loop.
    """
    kind = criterion.get("id") if criterion.get("id") in _CRITERION_TOOL \
        else _criterion_kind(criterion.get("description", ""))
    if criterion.get("finishable") or kind == "findings_explained":
        return "finishable", "satisfied by the final result summary"
    if kind is None:
        return "blocked", (
            "criterion is not machine-checkable against tool "
            "observations; reported as unknown in the result"
        )
    tool = _CRITERION_TOOL[kind]
    succeeded = _successful(observations, tool)
    if kind == "resolve_identity":
        for env in succeeded:
            identity = ((env.get("data") or {}).get("identity") or {})
            if identity.get("name") and identity.get("symbol"):
                return "satisfied", "identity name and symbol returned"
        if succeeded:
            return "open", "market overview returned no usable identity"
        if _failed(observations, tool):
            return "blocked", "market overview could not be read"
        return "open", "market overview not yet collected"
    if kind == "market_context":
        for env in succeeded:
            data = env.get("data") or {}
            if data.get("market"):
                return "satisfied", "market data returned"
        if succeeded:
            return "open", "market overview returned no market data"
        if _failed(observations, tool):
            return "blocked", "market overview could not be read"
        return "open", "market overview not yet collected"
    if kind == "solana_evidence":
        for env in succeeded:
            data = env.get("data") or {}
            if data.get("liquidity_observations"):
                return "satisfied", "liquidity observations returned"
        if succeeded:
            return "open", "no liquidity observations were recorded"
        if _failed(observations, tool):
            return "blocked", "liquidity observations could not be read"
        return "open", "liquidity observations not yet collected"
    if kind == "evidence_references":
        for env in succeeded:
            if (env.get("data") or {}).get("found"):
                return "satisfied", "a stored evidence record was retrieved"
        if succeeded:
            return "open", "evidence lookup returned no match"
        if not state.evidence_refs:
            return "blocked", "no evidence references exist to retrieve"
        return "open", "evidence references not yet retrieved"
    if kind == "risk":
        # The criterion is about the risk tool having been run and
        # its (non-)conclusion recorded — the engine draws no risk
        # conclusion, so the tool's verdict + none_drawn is the
        # satisfaction, never a risk judgement.
        for env in succeeded:
            data = env.get("data") or {}
            if data.get("verdict") and data.get("risk_conclusion") == "none_drawn":
                return (
                    "satisfied",
                    "risk tool returned the verdict with no risk conclusion drawn",
                )
        if succeeded:
            return "open", "risk tool returned no verdict"
        if _failed(observations, tool):
            return "blocked", "risk tool could not be read"
        return "open", "risk tool not yet run"
    if kind == "volume_liquidity_relationship":
        for env in succeeded:
            data = env.get("data") or {}
            if (
                "market" in data
                and "liquidity_observations" in data
                and data.get("relationship") == "not_assessed"
            ):
                return (
                    "satisfied",
                    "volume and liquidity returned side by side; no relationship assessed",
                )
        if succeeded:
            return "open", "relationship tool returned no market/liquidity data"
        if _failed(observations, tool):
            return "blocked", "relationship tool could not be read"
        return "open", "relationship tool not yet run"
    return "blocked", "no coverage rule for this criterion"


def _detect_conflicts(observations: list[dict]) -> list[dict]:
    """Deterministic conflict detection between observations.

    Pool-set and verdict mismatches between the market overview
    and the liquidity observations are surfaced, never silently
    reconciled (acceptance 22 is WS3's report rule; the
    evaluator records the conflict here so the report can).
    """
    conflicts: list[dict] = []
    markets = _successful(observations, "get_market_overview")
    liquidities = _successful(observations, "get_liquidity_observations")
    if not markets or not liquidities:
        return conflicts
    market_data = markets[-1].get("data") or {}
    liq_data = liquidities[-1].get("data") or {}
    market_pools = {
        (p.get("address") if isinstance(p, dict) else p)
        for p in ((market_data.get("identity") or {}).get("pools") or [])
    }
    liq_pools = {
        (o.get("pool") if isinstance(o, dict) else None)
        for o in (liq_data.get("liquidity_observations") or [])
    }
    liq_pools.discard(None)
    if market_pools and liq_pools and market_pools != liq_pools:
        conflicts.append({
            "kind": "pool_set_mismatch",
            "detail": (
                "Pools listed in the market overview differ from "
                "pools with liquidity observations."
            ),
            "market_pools": sorted(market_pools),
            "liquidity_pools": sorted(liq_pools),
        })
    market_verdict = market_data.get("verdict")
    liq_verdict = liq_data.get("verdict")
    if (
        market_verdict and liq_verdict
        and market_verdict != liq_verdict
    ):
        conflicts.append({
            "kind": "verdict_mismatch",
            "detail": (
                "Market overview and liquidity observations report "
                "different verdicts."
            ),
            "market_verdict": market_verdict,
            "liquidity_verdict": liq_verdict,
        })
    return conflicts


def evaluate(objective, state, *, budgets_exhausted: bool = False,
             budget_reason: str = "",
             no_further_action: bool = False) -> Evaluation:
    """Evaluate coverage, gaps, conflicts and uncertainty.

    ``state`` is the runtime :class:`WorkingState`. The decision
    never depends on model prose — only on persisted envelopes.
    ``no_further_action`` is set by the runtime when the planner
    proposes nothing further: a ``continue`` decision is then
    not available and the task terminates honestly.
    """
    criteria: dict = {}
    gaps: list[dict] = []
    unknowns: list[str] = []
    for criterion in objective.success_criteria:
        status, note = _criterion_status(criterion, state.observations, state)
        criteria[criterion["id"]] = {
            "description": criterion.get("description", criterion["id"]),
            "status": status,
            "note": note,
        }
        if status in ("open", "blocked"):
            gaps.append({
                "criterion": criterion["id"],
                "what": criterion.get("description", criterion["id"]),
                "why": note,
            })
            unknowns.append(
                f"{criterion.get('description', criterion['id'])}: {note}"
            )
    conflicts = _detect_conflicts(state.observations)
    for conflict in conflicts:
        unknowns.append(f"conflict: {conflict['detail']}")
    # WS3 memory continuity (§8.3): the evaluator consults the
    # memory the runtime loaded at task start. Two deterministic
    # uses only — memory never overrides engine findings:
    # (a) prior coverage is noted, with its observation time, so
    # a follow-up can see what was already established and when;
    # (b) a pool set that changed since the prior investigation
    # is surfaced as a conflict, never silently reconciled.
    memory = getattr(state, "memory_context", None) or {}
    prior = (memory.get("prior_investigations") or [])
    if prior:
        latest = prior[0]
        unknowns.append(
            "prior investigation "
            f"{latest.get('investigation_id') or latest.get('task_id')}"
            f" observed at {latest.get('observed_at')}: "
            "superseded observations are preserved in memory; "
            "they are not current live values."
        )
        prior_pools = set(memory.get("prior_pools") or [])
        markets = _successful(state.observations, "get_market_overview")
        if markets and prior_pools:
            current_pools = {
                (p.get("address") if isinstance(p, dict) else p)
                for p in (
                    ((markets[-1].get("data") or {}).get("identity") or {})
                    .get("pools") or []
                )
            }
            current_pools.discard(None)
            if current_pools and current_pools != prior_pools:
                conflicts.append({
                    "kind": "pool_set_changed_since_prior",
                    "detail": (
                        "Pools for this mint differ from the prior "
                        "investigation remembered in memory."
                    ),
                    "prior_pools": sorted(prior_pools),
                    "current_pools": sorted(current_pools),
                })
                unknowns.append(
                    "conflict: Pools for this mint differ from the "
                    "prior investigation remembered in memory."
                )
    # Tool errors are gaps, never evidence.
    for env in state.observations:
        if env.get("status") == "failed":
            error = env.get("error") or {}
            unknowns.append(
                f"{env.get('tool_name')} failed "
                f"({error.get('code', 'internal_error')}): "
                f"{error.get('message', '')}"
            )
    if objective.mint is None:
        return Evaluation(
            decision="needs_input",
            reason=objective.needs_input_reason
            or "No token mint was supplied.",
            criteria=criteria, gaps=gaps, conflicts=conflicts,
            unknowns=unknowns,
        )
    if state.investigation_status == "failed":
        attempts = sum(
            1 for env in state.observations
            if env.get("tool_name") == "investigate_token"
        )
        if attempts < 3 and not budgets_exhausted:
            return Evaluation(
                decision="continue",
                reason="The investigation failed; a retry is justified.",
                criteria=criteria, gaps=gaps, conflicts=conflicts,
                unknowns=unknowns,
                next_tool="investigate_token",
            )
    checkable = {
        cid: info for cid, info in criteria.items()
        if info["status"] != "finishable"
    }
    satisfied = [cid for cid, info in checkable.items()
                 if info["status"] == "satisfied"]
    open_criteria = [cid for cid, info in checkable.items()
                     if info["status"] == "open"]
    # A further tool is justified only while an open criterion
    # has an unexecuted tool that can address it and budget
    # remains. This is what stops the agent calling tools merely
    # to consume remaining budget (acceptance 16). A tool that
    # already succeeded cannot add evidence by re-running.
    if open_criteria and not budgets_exhausted and not no_further_action:
        for cid in open_criteria:
            kind = _criterion_kind(
                criteria[cid]["description"]
            ) or cid
            tool = _CRITERION_TOOL.get(kind)
            if tool is None:
                continue
            if _successful(state.observations, tool):
                continue
            # Evidence retrieval needs an unretrieved ref; the
            # other tools are single-shot per investigation.
            if tool == "get_evidence" and not state.unretrieved_refs:
                continue
            return Evaluation(
                decision="continue",
                reason=f"Criterion {cid!r} is open; {tool} can address it.",
                criteria=criteria, gaps=gaps, conflicts=conflicts,
                unknowns=unknowns, next_tool=tool,
            )
    if checkable and len(satisfied) == len(checkable):
        return Evaluation(
            decision="complete",
            reason="All checkable success criteria are satisfied.",
            criteria=criteria, gaps=gaps, conflicts=conflicts,
            unknowns=unknowns,
        )
    if satisfied:
        return Evaluation(
            decision="partial",
            reason=(
                "Useful evidence was collected, but "
                f"{len(checkable) - len(satisfied)} of "
                f"{len(checkable)} checkable criteria remain "
                "unsatisfied"
                + (f" ({budget_reason})" if budgets_exhausted else "")
                + "."
            ),
            criteria=criteria, gaps=gaps, conflicts=conflicts,
            unknowns=unknowns,
        )
    if state.investigation_status == "failed" or not state.observations:
        return Evaluation(
            decision="failed",
            reason=(
                "No success criterion was satisfied and no usable "
                "evidence was collected."
                + (f" ({budget_reason})" if budgets_exhausted else "")
            ),
            criteria=criteria, gaps=gaps, conflicts=conflicts,
            unknowns=unknowns,
        )
    return Evaluation(
        decision="partial",
        reason=(
            "Tool calls succeeded but no success criterion was "
            "satisfied; the collected observations are reported "
            "with their gaps."
            + (f" ({budget_reason})" if budgets_exhausted else "")
        ),
        criteria=criteria, gaps=gaps, conflicts=conflicts,
        unknowns=unknowns,
    )
