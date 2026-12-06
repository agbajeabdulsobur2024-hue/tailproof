"""Evidence interpreter for the Tailproof investigator.

The interpreter turns executed tool results into a structured
answer: claims, each classified VERIFIED / OBSERVED / INFERRED /
UNKNOWN with its evidence references, plus the unknowns the
results leave open. It is deterministic and it invents nothing:
every figure in a claim comes from a tool result, every missing
value is UNKNOWN (never zero), and a tool that errored yields an
unknown, never a fabricated finding.

The interpreter is what makes the deterministic path a genuine
investigation rather than a report quote: the planner selects the
tools, the backend executes them, and the interpreter renders
only what those results establish. The same interpretation is
attached to the assistant response (``interpretation`` field) so
the frontend can show claims, classifications, and unknowns
without parsing reply prose.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .uncertainty import Unknown, explain_unknowns

__all__ = [
    "Claim",
    "Interpretation",
    "interpret_tool_results",
    "pool_inventory_lines",
]

_CLASSIFICATIONS = ("VERIFIED", "OBSERVED", "INFERRED", "UNKNOWN")

_MAX_CLAIM_REFS = 10
_MAX_GENERIC_FIELDS = 8
_MAX_VALUE_CHARS = 120


@dataclass
class Claim:
    """One interpreted finding."""

    text: str
    classification: str
    evidence_refs: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.classification not in _CLASSIFICATIONS:
            raise ValueError(
                f"unknown classification: {self.classification!r}"
            )

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "classification": self.classification,
            "evidence_refs": list(self.evidence_refs),
        }


@dataclass
class Interpretation:
    """The interpreted answer for one turn."""

    claims: list[Claim] = field(default_factory=list)
    unknowns: list[Unknown] = field(default_factory=list)
    text: str = ""
    evidence_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "claims": [claim.to_dict() for claim in self.claims],
            "unknowns": [u.to_dict() for u in self.unknowns],
            "text": self.text,
            "evidence_refs": list(self.evidence_refs),
        }


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _short(value) -> str:
    text = str(value)
    return text if len(text) <= _MAX_VALUE_CHARS else text[:_MAX_VALUE_CHARS] + "…"


def pool_inventory_lines(identity: dict) -> list[str]:
    """One line per discovered pool, from the identity record.

    The list is COMPLETE, never sampled: every pool in
    ``identity["pools"]`` gets a line — address, name, and its
    measured/identified status with the record's own reason. The
    Groq evaluation (4 Dec 2026) identified 16 pools but listed
    only 4 in its reply; this function is the deterministic
    guarantee that defect cannot recur in the interpreter's
    claims or in the assistant's pool-list appendix, which both
    build from it. A pool is "measurable candidate" when the
    record flags it so; every other pool is "identified only"
    with its ``not_measured_reason`` (or "no reason recorded"
    when the record carries none — never an invented reason).
    """
    lines: list[str] = []
    for pool in (identity or {}).get("pools") or []:
        if not isinstance(pool, dict):
            continue
        address = pool.get("address") or "UNKNOWN"
        name = pool.get("name") or pool.get("dex") or "unnamed"
        if pool.get("measurable_candidate"):
            lines.append(
                f"{address} ({name}): measurable candidate — "
                "the pool the engine measures."
            )
        else:
            reason = pool.get("not_measured_reason") or (
                "no reason recorded"
            )
            lines.append(
                f"{address} ({name}): identified only — {reason}."
            )
    return lines


def _interpret_investigate_token(result: dict) -> list[Claim]:
    if result.get("error"):
        return []
    investigation_id = result.get("investigation_id")
    if not investigation_id:
        return []
    return [
        Claim(
            text=(
                f"Investigation {investigation_id} started for mint "
                f"{result.get('mint') or 'UNKNOWN'}; the report is "
                "not available yet."
            ),
            classification="OBSERVED",
            evidence_refs=[],
        )
    ]


def _interpret_market_overview(result: dict) -> list[Claim]:
    if result.get("error"):
        return []
    claims: list[Claim] = []
    mint = result.get("mint")
    if mint:
        # The mint address IS the token's identity (VERIFIED); the
        # name/symbol match and the confidence are separate claims
        # below. Originality (copycat or not) is a different
        # question and stays UNKNOWN — see the copycat gap.
        claims.append(
            Claim(
                text=(
                    f"The investigated token is mint {mint} — the "
                    "mint address is the token's identity."
                ),
                classification="VERIFIED",
                evidence_refs=[f"mint {mint}"],
            )
        )
    verdict = result.get("verdict")
    if verdict:
        text = f"Verdict: {verdict}."
        reason = result.get("verdict_reason")
        if reason:
            text += f" {reason}"
        claims.append(Claim(text=text, classification="OBSERVED"))
    identity = result.get("identity") or {}
    if isinstance(identity, dict) and identity:
        pools = identity.get("pools") or []
        claims.append(
            Claim(
                text=(
                    "Token identity: "
                    f"{identity.get('name') or 'UNKNOWN'} / "
                    f"{identity.get('symbol') or 'UNKNOWN'}; "
                    "identity confidence "
                    f"{identity.get('confidence') or 'UNKNOWN'}; "
                    f"{len(pools)} pool(s) discovered."
                ),
                classification="OBSERVED",
                evidence_refs=[
                    str(p.get("address"))
                    for p in pools
                    if isinstance(p, dict) and p.get("address")
                ][:_MAX_CLAIM_REFS],
            )
        )
        # Defect 1 (Groq evaluation, 4 Dec 2026): the reply
        # identified 16 pools but listed only 4. The interpreter
        # enumerates EVERY pool as its own claim — the count in
        # the summary claim above is never the only place the
        # pools appear.
        for line in pool_inventory_lines(identity):
            address = line.split(" ", 1)[0]
            claims.append(
                Claim(
                    text=f"Pool {line}",
                    classification="OBSERVED",
                    evidence_refs=[f"pool {address}"],
                )
            )
    for summary in result.get("market") or []:
        if not isinstance(summary, dict):
            continue
        pool = summary.get("pool") or "UNKNOWN"
        refs = [f"pool {pool}"]
        if summary.get("error"):
            claims.append(
                Claim(
                    text=(
                        f"Market activity for pool {pool}: "
                        f"UNKNOWN — {summary['error']}"
                    ),
                    classification="UNKNOWN",
                    evidence_refs=refs,
                )
            )
            continue
        if summary.get("trade_count") is None:
            claims.append(
                Claim(
                    text=(
                        f"Market activity for pool {pool}: trade "
                        "count and volume UNKNOWN (missing data is "
                        "never zero)."
                    ),
                    classification="UNKNOWN",
                    evidence_refs=refs,
                )
            )
            continue
        completeness = summary.get("volume_complete")
        if completeness is False:
            note = " (PARTIAL — page-capped fetch, a lower bound, not the total)"
        elif completeness is True:
            note = " (complete)"
        else:
            note = ""
        price = summary.get("current_price_usd")
        claims.append(
            Claim(
                text=(
                    f"Market activity for pool {pool}: "
                    f"{summary.get('trade_count')} trades, volume "
                    f"${summary.get('volume_usd')} USD{note}"
                    + (f", current price ${price} USD." if price else ".")
                ),
                classification="OBSERVED",
                evidence_refs=refs,
            )
        )
    return claims


def _interpret_liquidity_observations(result: dict) -> list[Claim]:
    if result.get("error"):
        return []
    claims: list[Claim] = []
    for obs in result.get("liquidity_observations") or []:
        if not isinstance(obs, dict):
            continue
        pool = obs.get("pool") or "UNKNOWN"
        refs = [f"pool {pool}"]
        tx_hash = obs.get("boundary_tx_hash")
        if tx_hash:
            refs.append(f"boundary tx {tx_hash}")
        if obs.get("error"):
            claims.append(
                Claim(
                    text=(
                        f"Liquidity for pool {pool}: measurement "
                        f"failed — {obs['error']}"
                    ),
                    classification="UNKNOWN",
                    evidence_refs=refs,
                )
            )
            continue
        text = (
            f"Liquidity for pool {pool}: boundary liquidity "
            f"${obs.get('boundary_liquidity_usd')} USD, "
            f"classification {obs.get('classification') or 'UNCLASSIFIED'} "
            f"(rules {obs.get('classification_version') or 'UNKNOWN'})."
        )
        limitation = obs.get("limitation")
        if limitation:
            text += f" Limitation: {limitation}"
        claims.append(
            Claim(text=text, classification="OBSERVED", evidence_refs=refs)
        )
    return claims


def _interpret_get_evidence(result: dict, arguments: dict) -> list[Claim]:
    if result.get("error"):
        return []
    ref = arguments.get("ref", "")
    if not result.get("found"):
        return [
            Claim(
                text=(
                    "No stored evidence matches "
                    f"'{ref or 'the requested reference'}'. That "
                    "means the evidence is not in this "
                    "investigation's record — not that the "
                    "referenced thing does not exist."
                ),
                classification="UNKNOWN",
                evidence_refs=[],
            )
        ]
    matches = result.get("matches") or []
    refs = [
        m if isinstance(m, str) else str(m.get("filename", m))
        for m in matches[:_MAX_CLAIM_REFS]
    ]
    # "Show me the evidence" must SHOW the evidence in the reply
    # text, not only in the refs field: stored files first, then
    # the on-chain references, each bounded (5 shown + a count).
    files = [m for m in matches if isinstance(m, dict)]
    on_chain = [m for m in matches if isinstance(m, str)]
    text = (
        f"Found {len(matches)} stored evidence "
        f"match(es) for '{ref or 'all evidence'}'."
    )
    if files:
        text += "\nStored evidence files:"
        for entry in files[:5]:
            text += (
                f"\n- {entry.get('filename', '?')} sha256 "
                f"{entry.get('sha256', '?')}"
            )
        if len(files) > 5:
            text += f"\n- and {len(files) - 5} more."
    if on_chain:
        text += "\nOn-chain references:"
        for ref_text in on_chain[:5]:
            text += f"\n- {ref_text}"
        if len(on_chain) > 5:
            text += f"\n- and {len(on_chain) - 5} more."
    return [
        Claim(
            text=text,
            classification="OBSERVED",
            evidence_refs=refs,
        )
    ]


def _interpret_compare_tokens(result: dict) -> list[Claim]:
    """Field-level comparison rows as claims (Tier 1 tool shape).

    Rows and the difference summary are quoted as returned; no
    verdict, ranking, or score is added — the comparator returns
    none, and the interpreter invents none. Warnings become
    UNKNOWN claims: they state a limit on the comparison, not a
    finding about either token.
    """
    if result.get("error"):
        return []
    claims: list[Claim] = []
    rows = (
        result.get("rows")
        or result.get("field_rows")
        or result.get("field_comparisons")
        or []
    )
    for row in rows:
        if not isinstance(row, dict):
            continue
        field_name = row.get("field") or row.get("name") or "field"
        # Tier 1 rows carry value_a/value_b (see
        # backend.comparison._row); the a/b keys are the
        # pre-Tier 1 shape, kept as a fallback.
        a = row.get("a")
        if a is None:
            a = row.get("value_a", "UNKNOWN")
        b = row.get("b")
        if b is None:
            b = row.get("value_b", "UNKNOWN")
        text = f"{field_name}: {_short(a)} vs {_short(b)}."
        note = row.get("note") or row.get("difference")
        if note:
            text += f" {_short(note)}"
        claims.append(Claim(text=text, classification="OBSERVED"))
    summary = result.get("difference_summary") or result.get("summary")
    if summary:
        claims.append(
            Claim(text=_short(summary), classification="OBSERVED")
        )
    for warning in result.get("comparability_warnings") or result.get(
        "warnings"
    ) or []:
        claims.append(
            Claim(
                text=f"Comparability warning: {_short(warning)}",
                classification="UNKNOWN",
            )
        )
    if not claims:
        claims.append(
            Claim(
                text=(
                    "The comparison returned no field rows to "
                    "interpret."
                ),
                classification="UNKNOWN",
            )
        )
    return claims


def _interpret_risk_findings(result: dict) -> list[Claim]:
    """The verdict, quoted — plus the explicit no-risk-conclusion.

    The verdict is an evidence verdict, not a safety judgement:
    it is rendered as an OBSERVED claim about what the
    investigation established, and the tool's own note (no risk
    conclusion is drawn) is carried verbatim so the answer can
    never be read as a safety claim.
    """
    if result.get("error"):
        return []
    claims: list[Claim] = []
    verdict = result.get("verdict")
    reason = result.get("verdict_reason")
    if verdict:
        text = f"Investigation verdict: {verdict}."
        if reason:
            text += f" {reason}"
        claims.append(Claim(text=text, classification="OBSERVED"))
    note = result.get("note")
    if note:
        claims.append(
            Claim(text=str(note), classification="OBSERVED")
        )
    return claims


def _interpret_volume_liquidity_relationship(
    result: dict,
) -> list[Claim]:
    """Volume and liquidity side by side, as the tool returns them.

    The tool states no validated relationship is assessed; the
    interpreter quotes that, and reports the counts of each
    section, without combining the figures into a finding the
    result does not state.
    """
    if result.get("error"):
        return []
    claims: list[Claim] = []
    market = result.get("market") or []
    observations = result.get("liquidity_observations") or []
    claims.append(
        Claim(
            text=(
                f"The stored report has {len(market)} market "
                f"section(s) and {len(observations)} liquidity "
                "observation(s)."
            ),
            classification="OBSERVED",
        )
    )
    note = result.get("note")
    if note:
        claims.append(
            Claim(text=str(note), classification="OBSERVED")
        )
    return claims


def _interpret_generic(tool: str, result: dict) -> list[Claim]:
    """Fallback for a tool with no dedicated interpreter.

    Scalar top-level fields are quoted as "key: value" lines —
    never interpreted, never combined into a finding the result
    does not state.
    """
    if result.get("error"):
        return []
    lines = []
    for key in sorted(result):
        if len(lines) >= _MAX_GENERIC_FIELDS:
            break
        value = result[key]
        if isinstance(value, (str, int, float, bool)) or value is None:
            lines.append(f"{key}: {_short(value)}")
    if not lines:
        return []
    return [
        Claim(
            text=f"{tool} returned: " + "; ".join(lines) + ".",
            classification="OBSERVED",
        )
    ]


_INTERPRETERS = {
    "investigate_token": _interpret_investigate_token,
    "get_market_overview": _interpret_market_overview,
    "get_liquidity_observations": _interpret_liquidity_observations,
    "get_evidence": _interpret_get_evidence,
    "compare_tokens": _interpret_compare_tokens,
    "get_risk_findings": _interpret_risk_findings,
    "analyse_volume_liquidity_relationship": (
        _interpret_volume_liquidity_relationship
    ),
}


def _render(claims: list[Claim], unknowns: list[Unknown]) -> str:
    lines: list[str] = []
    if claims:
        for claim in claims:
            lines.append(f"- [{claim.classification}] {claim.text}")
        lines.append("")
    if unknowns:
        lines.append("What is still unknown:")
        for unknown in unknowns:
            lines.append(
                f"- [UNKNOWN] {unknown.what} {unknown.why}"
            )
            lines.append(f"  What would close the gap: {unknown.closes_gap}")
        lines.append("")
    if not claims and not unknowns:
        lines.append(
            "Nothing could be established from the evidence "
            "available for this question."
        )
        lines.append("")
    lines.append(
        "No risk conclusion is drawn beyond what the evidence "
        "above establishes, and no signal is validated."
    )
    return "\n".join(lines)


def interpret_tool_results(plan, tool_results: list) -> Interpretation:
    """Interpret executed tool results into claims + unknowns.

    ``tool_results`` is a list of ``{"tool", "arguments",
    "result"}`` in plan order. Every claim comes from a result;
    every failed or errored step becomes an unknown. The plan's
    own gaps are carried through as unknowns, in plan order.
    """
    claims: list[Claim] = []
    for entry in tool_results or []:
        tool = entry.get("tool", "")
        result = entry.get("result") or {}
        if not isinstance(result, dict):
            continue
        interpreter = _INTERPRETERS.get(tool)
        if interpreter is None:
            claims.extend(_interpret_generic(tool, result))
        elif tool == "get_evidence":
            claims.extend(interpreter(result, entry.get("arguments") or {}))
        else:
            claims.extend(interpreter(result))
    unknowns = explain_unknowns(plan, tool_results)
    refs: list[str] = []
    seen: set[str] = set()
    for claim in claims:
        for ref in claim.evidence_refs:
            if ref not in seen:
                seen.add(ref)
                refs.append(ref)
    return Interpretation(
        claims=claims,
        unknowns=unknowns,
        text=_render(claims, unknowns),
        evidence_refs=refs,
    )
