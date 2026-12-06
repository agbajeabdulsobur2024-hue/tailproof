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
    # D-A4 (6 Dec 2026): "find"/"found" after "investigation"
    # ("What did the investigation find?") are ordinary verbs,
    # never tickers.
    "FIND", "FOUND",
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


# G4 (autonomous-agent spec, 6 Dec 2026): the topic detectors
# that decide whether the runtime's criteria include the Stage 2
# tools. The risk patterns are the assistant's risk category
# (``backend.assistant._CATEGORY_PATTERNS["risk"]``); the
# volume/liquidity patterns are the assistant's volume-market and
# liquidity categories, reduced to their head terms so a combined
# question is detected without the category tie-break rules.
_RISK_PATTERNS = (
    r"\brisk",
    r"\bdanger",
    r"\bsafe\b",
    r"\bsafety\b",
    r"\bscam\b",
    r"\brug pull\b",
    r"\brugpull\b",
    r"\bshould i buy\b",
    r"\bshould i sell\b",
)
_VOLUME_PATTERNS = (r"\bvolume\b", r"\btrade\b", r"\bmarket\b")
_LIQUIDITY_PATTERNS = (r"\bliquid", r"\bboundary\b", r"\bdepth\b")


def asks_about_risk(request: str | None) -> bool:
    """True when the objective asks about risk/safety."""
    text = (request or "").lower()
    return any(re.search(p, text) for p in _RISK_PATTERNS)


def asks_about_volume_and_liquidity(request: str | None) -> bool:
    """True when the objective asks about both volume and liquidity."""
    text = (request or "").lower()
    has_volume = any(re.search(p, text) for p in _VOLUME_PATTERNS)
    has_liquidity = any(re.search(p, text) for p in _LIQUIDITY_PATTERNS)
    return has_volume and has_liquidity


def default_success_criteria(request: str | None = None) -> list[dict]:
    """Default criteria for a token investigation.

    Each criterion names the evidence that satisfies it; the
    evaluator checks them against persisted tool observations
    only. ``findings_explained`` is finishable: it is satisfied
    by the runtime composing the final result with its gaps and
    unknowns stated — no tool call addresses it.

    G4 (autonomous-agent spec, 6 Dec 2026): when the objective
    itself asks about risk, a ``risk`` criterion is added (the
    runtime must call ``get_risk_findings`` and record that no
    risk conclusion is drawn); when it asks about both volume
    and liquidity, a ``volume_liquidity_relationship`` criterion
    is added (the runtime must call
    ``analyse_volume_liquidity_relationship``). Without those
    topics in the request the criteria are the plain five, so a
    plain investigation's plan is unchanged.
    """
    criteria = [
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
    ]
    if asks_about_risk(request):
        criteria.append({
            "id": "risk",
            "description": "Assess the risk question from the stored report",
            "evidence": (
                "get_risk_findings returning the verdict with "
                "risk_conclusion none_drawn"
            ),
        })
    if asks_about_volume_and_liquidity(request):
        criteria.append({
            "id": "volume_liquidity_relationship",
            "description": (
                "Relate the volume to the liquidity from the stored report"
            ),
            "evidence": (
                "analyse_volume_liquidity_relationship returning market "
                "and liquidity side by side with relationship not_assessed"
            ),
        })
    criteria.append({
        "id": "findings_explained",
        "description": "Explain material findings and unknowns",
        "evidence": "final result summary with gaps stated",
        "finishable": True,
    })
    return criteria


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

    D-A4 (6 Dec 2026): the bare-symbol pattern is
    case-insensitive, so an ordinary lowercase word after
    "investigation" — "find" in "What did the investigation
    find?" — was reported as the symbol "FIND". That is fixed
    by the stopwords (FIND/FOUND are ordinary verbs, never
    tickers), NOT by requiring the candidate to be uppercase:
    D-A4-R1 showed an uppercase requirement breaks the
    assistant's §3 gate, which reuses this function as its
    new-token detector — a lowercase "investigate bonk" would
    then be answered from the old token's report instead of
    demanding the mint. Symbol detection stays case-insensitive
    (a lowercase ticker is still a ticker); only the stopwords
    exclude ordinary words.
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


def symbol_needs_input_reason(symbol: str) -> str:
    """The needs-input reason for a bare symbol without a mint."""
    return (
        f"Token symbol {symbol!r} was named without a mint "
        "address; the mint cannot be guessed from a symbol. "
        "Please supply the Solana mint address."
    )


# D-A6 (6 Dec 2026, ACCEPTANCE_RUN_3.md §5): the "What about X"
# form — the symbol follows "about", not an investigation verb,
# so extract_ambiguous_symbol misses it ("What about BONK —
# investigate that too" captures only "THAT", a stopword). The
# §3 gate in backend/assistant_tasks.py uses the wider detector
# below instead: a bare symbol named in a turn that asks to turn
# to a new token.
_WHAT_ABOUT_RE = re.compile(
    r"\b(?:what|how)\s+about\s+(?:\$)?([A-Za-z]{2,10})\b",
    re.IGNORECASE,
)
_AND_SYMBOL_RE = re.compile(
    r"\b(?:and|also)\s+(?:\$)?([A-Za-z]{2,10})\b\s*[?.!]*$",
    re.IGNORECASE,
)
_LOOK_AT_RE = re.compile(
    r"\blook\s+at\s+(?:the\s+)?([A-Za-z]{2,10})\b",
    re.IGNORECASE,
)
# D-INT-3 (master closure, 6 Dec 2026): the possessive form —
# "What is BONK's liquidity?" names a new token just as "What
# about BONK" does, and answering it from the current token's
# report would be silent misattribution. The field word after
# the possessive keeps ordinary possessives ("today's volume",
# "the token's liquidity") out: the candidate still has to pass
# the stopwords and the current-symbol exclusion below.
_POSSESSIVE_SYMBOL_RE = re.compile(
    r"\b([A-Za-z]{2,10})['\u2019]s\s+(?:liquid\w*|volume|price|"
    r"market|pools?|trades?|supply|identity|risk|holders?|chart)\b",
    re.IGNORECASE,
)

# Words that can sit in the symbol slot of those constructions
# in an ordinary follow-up about the finished task — never
# tickers there. The shared _SYMBOL_STOPWORDS apply as well.
# Pronouns / function words ("What about it?", "...and then?"),
# and report-content nouns ("Look at the report / volume /
# boundary liquidity") that a "look at" question names.
_NEW_TOKEN_EXTRA_STOPWORDS = frozenset({
    "IT", "ITS", "ME", "MY", "US", "YOU", "HE", "SHE", "WE",
    "THEY", "HIM", "HER", "THEM", "SO", "TOO", "MORE", "ALL",
    "ANY", "ONE", "THEN", "NOW", "HERE", "THERE", "MEAN",
    "REPORT", "VOLUME", "BOUNDARY", "FINDINGS", "EVIDENCE",
    "TRADES", "ACTIVITY", "DATA", "RESULTS", "SUMMARY", "CHART",
    "PROGRESS", "STATUS", "DETAILS", "OVERVIEW", "IDENTITY",
    "VERDICT", "HISTORY", "POOLS",
    # D-INT-3: time words in the possessive slot ("today's
    # volume") are ordinary language, never tickers.
    "TODAY", "YESTERDAY", "TONIGHT",
})


def extract_new_token_symbol(
    text: str, *, current_symbol: str | None = None,
) -> str | None:
    """A NEW token symbol named in a follow-up turn, else None.

    The verb-anchored / ``$`` detection of
    :func:`extract_ambiguous_symbol` first (unchanged — a
    lowercase ticker after "investigate" is still a ticker,
    D-A4-R1), then the forms that detector misses:

    - "What about X" / "How about X" (the D-A6 evidence form),
    - "And X?" / "Also X" with the symbol ending the turn,
    - "look at X" ("Also look at WIF"),
    - "X's <field>" ("What is BONK's liquidity?", D-INT-3).

    A candidate is excluded when it is a stopword (shared or
    the extra set above — ordinary words in the symbol slot)
    or when it is the current token's own symbol (a turn about
    the token already in context is a follow-up, not a new
    token). The exclusion applies only to the three wider
    forms: the verb-anchored / ``$`` path is preserved exactly
    as it was, so no existing behaviour changes there.
    """
    text = text or ""
    symbol = extract_ambiguous_symbol(text)
    if symbol is not None:
        return symbol
    current = (current_symbol or "").upper() or None
    for pattern in (
        _WHAT_ABOUT_RE,
        _AND_SYMBOL_RE,
        _LOOK_AT_RE,
        _POSSESSIVE_SYMBOL_RE,
    ):
        match = pattern.search(text)
        if not match:
            continue
        candidate = match.group(1).upper()
        if candidate in _SYMBOL_STOPWORDS:
            continue
        if candidate in _NEW_TOKEN_EXTRA_STOPWORDS:
            continue
        if current is not None and candidate == current:
            continue
        return candidate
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
    criteria = _normalise_criteria(success_criteria, request)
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
            objective.needs_input_reason = symbol_needs_input_reason(
                symbol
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


def _normalise_criteria(
    success_criteria: list | None, request: str | None = None,
) -> list[dict]:
    """Caller criteria (strings or dicts) -> criterion dicts.

    Plain strings keep their text; the evaluator maps known
    keywords (identity / market / liquidity / evidence / risk /
    volume-liquidity) to coverage and reports unmapped criteria
    as unknowns rather than blocking on them. Defaults apply
    when none are given — and the defaults are request-aware
    (G4): a risk or volume+liquidity objective gains the
    matching criterion, so the runtime must collect that
    evidence before it can complete.
    """
    if not success_criteria:
        return default_success_criteria(request)
    by_description = {
        c["description"]: c["id"]
        for c in default_success_criteria(request)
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
    return criteria or default_success_criteria(request)
