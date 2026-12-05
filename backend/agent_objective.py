"""WS2 — objective interpretation (agent spec §4.1, §5.1).

A natural-language objective becomes a structured objective:
subject (mint), success criteria, constraints, budgets,
requested output. The interpretation is deterministic and
conservative:

- A mint is accepted only when it validates as a Solana mint
  address. A bare symbol (``BONK``, ``$BONK``) is NEVER resolved
  to a mint by guessing — an ambiguous symbol is a
  ``needs_user_input`` outcome (acceptance 2).
- A missing subject is ``needs_user_input``, not a guessed
  investigation (acceptance 3).
- Text that is not a token-investigation request at all is an
  ``unsupported_objective`` outcome, not a fabricated task.
- Budgets are resolved through the central ceilings
  (:mod:`backend.agent_budgets`); the model never sets them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from backend.agent_budgets import resolve_budgets

_MINT_RE = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")
_SYMBOL_RE = re.compile(r"\$([A-Za-z]{2,10})\b")
_INVESTIGATE_VERB_RE = re.compile(
    r"\b(investigat\w*|analys\w*|analyz\w*|scan\b|look into|check\b|"
    r"research\b|review\b|explain\b|monitor\b|watch\b)\b",
    re.IGNORECASE,
)
_BARE_SYMBOL_RE = re.compile(
    r"\b(?:investigat\w*|analys\w*|analyz\w*|check|scan|review)\s+"
    r"(?:the\s+)?([A-Z]{2,10})\b",
    re.IGNORECASE,
)

# Words that look like bare symbols but are ordinary language.
_SYMBOL_STOPWORDS = frozenset({
    "TOKEN", "SOLANA", "THIS", "THAT", "WHAT", "WHEN", "WHY", "HOW",
    "THE", "AND", "FOR", "WITH", "FROM", "ABOUT", "WHICH", "YOUR",
    "MINT", "POOL", "MARKET", "PRICE", "RISK", "LIQUIDITY",
})


@dataclass
class StructuredObjective:
    """The interpreted objective the runtime plans against."""

    objective_id: str
    request: str
    subject_kind: str = "token_investigation"
    mint: str | None = None
    success_criteria: list[dict] = field(default_factory=list)
    constraints: dict = field(default_factory=dict)
    budgets: dict = field(default_factory=dict)
    requested_output: str = "evidence_backed_report"
    needs_input_reason: str | None = None
    unsupported_reason: str | None = None

    def to_dict(self) -> dict:
        return {
            "objective_id": self.objective_id,
            "request": self.request,
            "subject": {"kind": self.subject_kind, "mint": self.mint},
            "success_criteria": list(self.success_criteria),
            "constraints": dict(self.constraints),
            "budgets": dict(self.budgets),
            "requested_output": self.requested_output,
            "needs_input_reason": self.needs_input_reason,
            "unsupported_reason": self.unsupported_reason,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "StructuredObjective":
        subject = data.get("subject") or {}
        return cls(
            objective_id=data.get("objective_id", ""),
            request=data.get("request", ""),
            subject_kind=subject.get("kind", "token_investigation"),
            mint=subject.get("mint"),
            success_criteria=list(data.get("success_criteria") or []),
            constraints=dict(data.get("constraints") or {}),
            budgets=dict(data.get("budgets") or {}),
            requested_output=data.get(
                "requested_output", "evidence_backed_report"
            ),
            needs_input_reason=data.get("needs_input_reason"),
            unsupported_reason=data.get("unsupported_reason"),
        )


def default_success_criteria() -> list[dict]:
    """Default criteria for a token investigation.

    Each criterion names the evidence that satisfies it; the
    evaluator checks them against persisted tool observations
    only. ``findings_explained`` is finishable: it is satisfied
    by the runtime composing the final result with its gaps and
    unknowns stated — no tool call addresses it.
    """
    return [
        {
            "id": "resolve_identity",
            "description": "Resolve token identity",
            "evidence": "get_market_overview identity with name and symbol",
        },
        {
            "id": "market_context",
            "description": "Collect available CoinGecko market context",
            "evidence": "get_market_overview with non-empty market data",
        },
        {
            "id": "solana_evidence",
            "description": "Collect relevant independent Solana evidence",
            "evidence": "get_liquidity_observations with observations",
        },
        {
            "id": "evidence_references",
            "description": "Attach traceable evidence references",
            "evidence": "get_evidence returning a matching record",
        },
        {
            "id": "findings_explained",
            "description": "Explain material findings and unknowns",
            "evidence": "final result summary with gaps stated",
            "finishable": True,
        },
    ]


def _validate_mint(candidate: str) -> str | None:
    from tailproof.service import validate_mint_address

    try:
        return validate_mint_address(candidate)
    except ValueError:
        return None


def extract_mint(text: str) -> str | None:
    """First validating mint address in ``text``, else None."""
    for candidate in _MINT_RE.findall(text or ""):
        mint = _validate_mint(candidate)
        if mint is not None:
            return mint
    return None


def extract_ambiguous_symbol(text: str) -> str | None:
    """A bare token symbol named without a mint, else None.

    ``$BONK`` or ``investigate BONK`` names a symbol the runtime
    cannot resolve reliably. Ordinary words are excluded via the
    stopword list; a symbol is only reported when the request is
    plausibly an investigation request.
    """
    text = text or ""
    match = _SYMBOL_RE.search(text)
    if match:
        return match.group(1).upper()
    if not _INVESTIGATE_VERB_RE.search(text):
        return None
    match = _BARE_SYMBOL_RE.search(text)
    if match and match.group(1).upper() not in _SYMBOL_STOPWORDS:
        return match.group(1).upper()
    return None


def interpret_objective(
    request: str,
    objective_id: str,
    *,
    subject: dict | None = None,
    success_criteria: list | None = None,
    constraints: dict | None = None,
    budgets: dict | None = None,
    requested_output: str | None = None,
) -> StructuredObjective:
    """Interpret a natural-language objective deterministically.

    The returned objective always carries
    ``needs_input_reason`` or ``unsupported_reason`` when the
    request cannot proceed — the runtime turns those into
    ``needs_user_input`` / ``failed`` instead of guessing.
    """
    subject = dict(subject or {})
    mint = subject.get("mint") or extract_mint(request or "")
    if mint is not None:
        mint = _validate_mint(mint)
    criteria = _normalise_criteria(success_criteria)
    resolved_budgets = resolve_budgets(budgets, constraints)
    objective = StructuredObjective(
        objective_id=objective_id,
        request=request or "",
        subject_kind=subject.get("kind") or "token_investigation",
        mint=mint,
        success_criteria=criteria,
        constraints=dict(constraints or {}),
        budgets=resolved_budgets,
        requested_output=requested_output or "evidence_backed_report",
    )
    if not (request or "").strip():
        objective.unsupported_reason = "empty objective"
        return objective
    if mint is None:
        symbol = extract_ambiguous_symbol(request)
        if symbol is not None:
            objective.needs_input_reason = (
                f"Token symbol {symbol!r} was named without a mint "
                "address; the mint cannot be guessed from a symbol. "
                "Please supply the Solana mint address."
            )
            return objective
        if _INVESTIGATE_VERB_RE.search(request):
            objective.needs_input_reason = (
                "No token mint was supplied; the token to investigate "
                "cannot be identified. Please supply the Solana mint "
                "address."
            )
            return objective
        objective.unsupported_reason = (
            "Not a token investigation objective: no mint address "
            "and no investigation request were found."
        )
        return objective
    return objective


def _normalise_criteria(success_criteria: list | None) -> list[dict]:
    """Caller criteria (strings or dicts) -> criterion dicts.

    Plain strings keep their text; the evaluator maps known
    keywords (identity / market / liquidity / evidence) to
    coverage and reports unmapped criteria as unknowns rather
    than blocking on them. Defaults apply when none are given.
    """
    if not success_criteria:
        return default_success_criteria()
    by_description = {
        c["description"]: c["id"] for c in default_success_criteria()
    }
    criteria: list[dict] = []
    for index, item in enumerate(success_criteria):
        if isinstance(item, dict) and item.get("id"):
            criteria.append(dict(item))
        elif isinstance(item, str) and item.strip():
            text = item.strip()
            # A known description keeps its canonical id, so the
            # evaluator's coverage mapping works identically
            # whether criteria came from defaults or the caller.
            criteria.append({
                "id": by_description.get(text, f"custom_{index}"),
                "description": text,
            })
    return criteria or default_success_criteria()
