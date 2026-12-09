"""LLM number validator (insight 05).

Every number an LLM writes in prose about a completed
investigation must round-match the facts JSON built from that
investigation's stored report. On ANY mismatch the caller
discards the LLM prose for that passage and renders a
deterministic template from the stored report instead
(:func:`deterministic_fallback_text`).

This module is a NEW check on LLM prose. It does not change the
evaluator, the report, the classifications, Signal A, or any
methodology: it only checks numbers the model wrote against
numbers the stored report already carries.

ROUND-MATCH — the precise rule
------------------------------
A prose number carries:

- a mantissa (the digits as written, e.g. ``131859.82``),
- ``d`` — the number of decimals displayed (``131859.82`` -> 2,
  ``999`` -> 0, ``1.45%`` -> 2),
- an optional magnitude multiplier ``M`` (``k`` = 1e3, ``M`` = 1e6,
  ``B`` = 1e9, and the words thousand / million / billion /
  trillion), so ``$1.24M`` means 1,240,000 with ``d`` = 2,
- an optional percent sign.

A fact value ``F`` (a number, or a numeric string, from the facts
JSON) round-matches the prose number when, after scaling, the
fact rounded to ``d`` decimals equals the mantissa:

- plain: ``round(F / M, d) == mantissa``,
- percent: ``round(F / M, d) == mantissa`` (``F`` already in percent
  units, e.g. ``side_gap_pct`` 1.45 matches ``1.45%``) OR
  ``round(F * 100 / M, d) == mantissa`` (``F`` a fraction, e.g. 0.0145
  matches ``1.45%``).

Rounding is ``ROUND_HALF_UP`` on exact ``Decimal`` values — the
rounding IS the tolerance; there is no extra epsilon. So the
stored ``boundary_liquidity_usd`` ``131859.815231...`` matches
prose ``$131859.82`` (rounds to 2dp) but not ``$131859.81``.
``$53,796.66`` matches ``53796.662890...``; ``999`` matches the
integer fact 999 exactly.

WHAT IS CHECKED, AND WHAT IS SKIPPED
------------------------------------
Checked: every standalone number in the prose — dollar figures,
counts, percentages, prices, ratios.

Skipped (documented, deliberate — these are not measured claims):

- ISO dates and rules-version strings (``2026-12-03``,
  ``2026-12-03.3``), masked before extraction.
- Years: a bare 4-digit integer in 1900–2100 (``2026``).
- Horizon labels: a number immediately followed by a time unit
  (``24h``, ``24 hours``, ``7 days``, ``T+7d``) — the horizon is a
  definition, not a measurement.
- Numbers embedded in identifiers: mint / pool / transaction
  addresses and evidence filenames (digits adjacent to letters,
  ``_`` or ``.`` are never standalone numbers).

LIMITATIONS (honest, by design)
-------------------------------
Matching is by VALUE against the whole facts set, not by semantic
binding: a prose number matches when ANY fact value round-matches
it. A wrong figure that coincidentally equals an unrelated fact
(e.g. a small count that also appears elsewhere in the report)
passes. The validator is a tripwire for invented figures — the
high-stakes USD figures, percentages and prices — not a proof
that each figure is attached to the right claim. A number that
matches NO fact at all is always a mismatch: an invented figure
can never pass.

Validation runs only when a completed investigation report is in
context (facts exist). A turn with no completed report has no
facts JSON to check against, so its prose is not validated here
— the existing no-report guardrails still apply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

__all__ = [
    "ProseNumber",
    "Mismatch",
    "ValidationResult",
    "collect_fact_numbers",
    "facts_from_record",
    "extract_numbers",
    "round_matches",
    "validate_prose_numbers",
    "validate_llm_prose",
    "deterministic_fallback_text",
]

# ---------------------------------------------------------------------------
# Number extraction
# ---------------------------------------------------------------------------

_DATE_VERSION_RE = re.compile(r"\d{4}-\d{2}-\d{2}(?:\.\d+)?")

_MAGNITUDES: dict[str, Decimal] = {
    "k": Decimal("1000"),
    "m": Decimal("1000000"),
    "b": Decimal("1000000000"),
    "thousand": Decimal("1000"),
    "million": Decimal("1000000"),
    "billion": Decimal("1000000000"),
    "trillion": Decimal("1000000000000"),
}

_TIME_UNITS = (
    r"h|hr|hrs|hour|hours|d|day|days|min|mins|minute|minutes|"
    r"s|sec|secs|second|seconds"
)

# A standalone number: optional $, digits with optional thousands
# separators or a leading-decimal form, optional decimals, optional
# magnitude (letter or word), optional %. The guards keep digits
# inside identifiers (addresses, hashes, filenames) out: a number
# may not touch a letter, digit or underscore on either side, and
# may not sit inside a longer decimal (``1.2.3``) — but a trailing
# sentence period is punctuation, not part of the number, so ``.``
# is only excluded when a digit follows it.
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?<!\d\.)"
    r"(?P<currency>\$)?"
    r"(?P<int>(?:\d{1,3}(?:,\d{3})+|\d+)|(?:\.\d+))"
    r"(?:\.(?P<frac>\d+))?"
    r"(?P<magnitude>[kKmMbB])?"
    r"(?:\s+(?P<word_magnitude>thousand|millions?|billions?|trillions?))?"
    r"(?P<percent>%)?"
    r"(?![A-Za-z0-9_])(?!\.\d)"
)

# A number immediately followed by a time unit is a horizon label
# ("24h", "24 hours", "24-hour", "7 days"), not a measurement.
_TIME_SUFFIX_RE = re.compile(
    r"^\s*(?:-|\u2013)?\s*(?:" + _TIME_UNITS + r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ProseNumber:
    """One number as written in LLM prose."""

    raw: str
    mantissa: Decimal  # digits as written, before magnitude scaling
    decimals: int  # decimals displayed
    multiplier: Decimal  # 1, or k/M/B/word magnitude
    is_percent: bool
    start: int
    end: int

    @property
    def value(self) -> Decimal:
        """The full value the prose number claims."""
        return self.mantissa * self.multiplier

    def __str__(self) -> str:  # pragma: no cover - repr aid
        return self.raw


@dataclass
class Mismatch:
    """A prose number that round-matches no fact."""

    prose: ProseNumber
    nearest_fact: Decimal | None  # closest fact by relative distance
    nearest_path: str | None

    def to_dict(self) -> dict:
        return {
            "prose": self.prose.raw,
            "value": str(self.prose.value),
            "nearest_fact": (
                str(self.nearest_fact) if self.nearest_fact is not None else None
            ),
            "nearest_fact_path": self.nearest_path,
        }


@dataclass
class ValidationResult:
    """Outcome of validating one LLM passage against facts."""

    ok: bool
    checked: int  # prose numbers checked
    skipped: int  # prose numbers skipped by rule (year / horizon / id)
    mismatches: list[Mismatch] = field(default_factory=list)
    matched: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "checked": self.checked,
            "skipped": self.skipped,
            "mismatches": [m.to_dict() for m in self.mismatches],
            "matched": self.matched,
        }


def _is_year(number: ProseNumber) -> bool:
    return (
        number.decimals == 0
        and number.multiplier == 1
        and not number.is_percent
        and Decimal("1900") <= number.mantissa <= Decimal("2100")
        and len(number.raw.lstrip("$").replace(",", "")) == 4
    )


def _is_horizon(text: str, number: ProseNumber) -> bool:
    tail = text[number.end:]
    return bool(_TIME_SUFFIX_RE.match(tail))


def extract_numbers(text: str) -> tuple[list[ProseNumber], int]:
    """Extract checkable numbers from prose.

    Returns ``(numbers, skipped)``: ``numbers`` are the prose
    numbers to validate; ``skipped`` counts tokens dropped by the
    year / horizon / identifier rules above. ISO dates and
    rules-version strings are masked before matching, so their
    digits never appear as numbers at all.
    """
    masked = _DATE_VERSION_RE.sub(lambda m: " " * len(m.group(0)), text or "")
    numbers: list[ProseNumber] = []
    skipped = 0
    for match in _NUMBER_RE.finditer(masked):
        int_part = match.group("int")
        frac_part = match.group("frac") or ""
        if int_part.startswith("."):
            mantissa_text = int_part  # ".5" -> 0.5, decimals from frac
            decimals = len(int_part) - 1
            mantissa = Decimal(mantissa_text)
        else:
            mantissa_text = int_part.replace(",", "") + (
                f".{frac_part}" if frac_part else ""
            )
            decimals = len(frac_part)
            mantissa = Decimal(mantissa_text)
        magnitude = match.group("magnitude") or ""
        word_magnitude = match.group("word_magnitude") or ""
        multiplier = _MAGNITUDES.get(
            (magnitude or word_magnitude).lower(), Decimal("1")
        )
        number = ProseNumber(
            raw=match.group(0),
            mantissa=mantissa,
            decimals=decimals,
            multiplier=multiplier,
            is_percent=bool(match.group("percent")),
            start=match.start(),
            end=match.end(),
        )
        if _is_year(number) or _is_horizon(masked, number):
            skipped += 1
            continue
        numbers.append(number)
    return numbers, skipped


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------

_NUMERIC_STRING_RE = re.compile(
    r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?$"
)


def _coerce_fact(value: Any) -> Decimal | None:
    """A facts-JSON leaf as a Decimal, or None when not numeric."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str):
        cleaned = value.strip().lstrip("$").replace(",", "")
        if not _NUMERIC_STRING_RE.match(cleaned):
            return None
        return Decimal(cleaned.rstrip("%"))
    return None


def collect_fact_numbers(facts: Any, _path: str = "") -> dict[str, Decimal]:
    """Flatten a facts JSON value to ``{dotted.path: Decimal}``.

    Walks nested dicts and lists; every numeric leaf (number, or a
    numeric string such as the report's ``"131859.82"``) is kept
    with its path. Dates, hashes, addresses, labels and booleans
    are not numeric and are dropped. A ``sha256`` leaf is an
    identifier even when it happens to be all digits (fixtures
    use ``"1" * 64``), never a measurement, so it is skipped by
    key name.
    """
    out: dict[str, Decimal] = {}
    if isinstance(facts, dict):
        for key, value in facts.items():
            if str(key).lower() in ("sha256", "hash"):
                continue
            out.update(collect_fact_numbers(value, f"{_path}.{key}" if _path else str(key)))
    elif isinstance(facts, list):
        for index, value in enumerate(facts):
            out.update(collect_fact_numbers(value, f"{_path}[{index}]"))
    else:
        coerced = _coerce_fact(facts)
        if coerced is not None and _path:
            out[_path] = coerced
    return out


def facts_from_record(record: dict) -> dict[str, Decimal]:
    """The facts JSON for one stored investigation record.

    All numeric leaves of the stored report, plus derived counts
    the LLM is shown in its summary (pool totals, measured /
    identified-only / measurable counts, stored-file count) so a
    correct restatement of the summary can never fail on a count
    the report only implies.
    """
    if not isinstance(record, dict):
        return {}
    report = record.get("report") or {}
    facts = collect_fact_numbers(report)
    identity = report.get("identity") or {}
    pools = [p for p in (identity.get("pools") or []) if isinstance(p, dict)]
    observations = [
        o
        for o in (report.get("liquidity_observations") or [])
        if isinstance(o, dict)
    ]
    measured = [
        o
        for o in observations
        if not o.get("error") and o.get("boundary_liquidity_usd") is not None
    ]
    facts["derived.pools_total"] = Decimal(len(pools))
    facts["derived.pools_measured"] = Decimal(len(measured))
    facts["derived.pools_identified_only"] = Decimal(len(pools) - len(measured))
    facts["derived.pools_measurable"] = Decimal(
        sum(1 for p in pools if p.get("measurable_candidate"))
    )
    facts["derived.evidence_files"] = Decimal(
        len(record.get("evidence_entries") or [])
    )
    return facts


# ---------------------------------------------------------------------------
# Round-match
# ---------------------------------------------------------------------------

def _rounded(value: Decimal, decimals: int) -> Decimal:
    """``value`` rounded to ``decimals`` places, ROUND_HALF_UP.

    Uses a local context wide enough for the value: a stored
    figure with more than 28 significant digits (e.g. a long
    price decimal) must round, never raise InvalidOperation
    from the default 28-digit context.
    """
    from decimal import localcontext

    quantum = Decimal(1).scaleb(-decimals)  # 1 for 0dp, 0.01 for 2dp
    precision = max(28, len(value.as_tuple().digits) + decimals + 2)
    with localcontext() as ctx:
        ctx.prec = precision
        return value.quantize(quantum, rounding=ROUND_HALF_UP)


def round_matches(prose: ProseNumber, fact: Decimal) -> bool:
    """True when fact round-matches the prose number (see module doc)."""
    scaled = fact / prose.multiplier
    if prose.is_percent:
        if _rounded(scaled, prose.decimals) == prose.mantissa:
            return True
        scaled = fact * Decimal("100") / prose.multiplier
    return _rounded(scaled, prose.decimals) == prose.mantissa


def _nearest_fact(prose: ProseNumber, facts: dict[str, Decimal]) -> tuple[Decimal | None, str | None]:
    """Closest fact to the prose value by relative distance, for reporting."""
    best: Decimal | None = None
    best_path: str | None = None
    best_distance: Decimal | None = None
    target = prose.value
    for path, value in facts.items():
        distance = abs(value - target)
        if target != 0:
            distance = distance / abs(target)
        if best_distance is None or distance < best_distance:
            best, best_path, best_distance = value, path, distance
    return best, best_path


def validate_prose_numbers(
    prose: str, facts: dict[str, Decimal]
) -> ValidationResult:
    """Validate every number in ``prose`` against ``facts``.

    ``ok`` is False when ANY checked number round-matches no fact.
    Prose with no numbers passes (``checked`` 0, ``ok`` True).
    """
    numbers, skipped = extract_numbers(prose or "")
    mismatches: list[Mismatch] = []
    matched: list[dict] = []
    for number in numbers:
        hit: str | None = None
        for path, value in facts.items():
            if round_matches(number, value):
                hit = path
                break
        if hit is not None:
            matched.append({"prose": number.raw, "fact_path": hit})
        else:
            nearest, nearest_path = _nearest_fact(number, facts)
            mismatches.append(
                Mismatch(prose=number, nearest_fact=nearest, nearest_path=nearest_path)
            )
    return ValidationResult(
        ok=not mismatches,
        checked=len(numbers),
        skipped=skipped,
        mismatches=mismatches,
        matched=matched,
    )


def validate_llm_prose(
    prose: str, records: list[dict]
) -> ValidationResult:
    """Validate LLM prose against the facts of one or more records.

    Facts are the union of :func:`facts_from_record` over the
    records (a comparison turn is grounded in two reports). Paths
    are prefixed per record, so two reports with the same field
    (e.g. both with a ``boundary_liquidity_usd``) both contribute
    their values — a figure from either report matches. With no
    records there is no facts JSON, so nothing is checked and the
    result passes with ``checked`` 0 — the caller records that no
    validation ran.
    """
    if not records:
        return ValidationResult(ok=True, checked=0, skipped=0)
    facts: dict[str, Decimal] = {}
    for index, record in enumerate(records or []):
        for path, value in facts_from_record(record).items():
            facts[f"record{index}.{path}"] = value
    return validate_prose_numbers(prose, facts)


# ---------------------------------------------------------------------------
# Deterministic fallback
# ---------------------------------------------------------------------------

def _fmt_amount(value: Any) -> str | None:
    """A stored USD figure as ``$1,234.56`` (or ``$1,234``), or None."""
    coerced = _coerce_fact(value)
    if coerced is None:
        return None
    if coerced == coerced.to_integral_value():
        return f"${coerced:,.0f}"
    return f"${coerced:,.2f}"


def deterministic_fallback_text(
    record: dict, mismatches: list[Mismatch]
) -> str:
    """Deterministic template quoted from the stored report.

    Rendered only from the stored record's own fields; a figure
    the record does not carry is omitted, never claimed. Names the
    rejected figure(s) so the substitution is auditable, and states
    plainly that the drafted reply was set aside because a figure
    did not match the stored report. No score, no verdict, no
    safe/scam language — only figures the report establishes.
    """
    report = (record or {}).get("report") or {}
    identity = report.get("identity") or {}
    name = identity.get("symbol") or identity.get("name") or "this token"
    lines = [
        "The drafted reply was set aside because a figure in it "
        "did not match the stored investigation report, so this "
        "reply quotes the report directly instead."
    ]
    if mismatches:
        rejected = ", ".join(m.prose.raw for m in mismatches)
        lines.append(f"Figure not matched to the stored report: {rejected}.")
    observations = [
        o
        for o in (report.get("liquidity_observations") or [])
        if isinstance(o, dict)
    ]
    measured = next(
        (
            o
            for o in observations
            if not o.get("error") and o.get("boundary_liquidity_usd") is not None
        ),
        None,
    )
    if measured is not None:
        amount = _fmt_amount(measured.get("boundary_liquidity_usd"))
        if amount is not None:
            lines.append(
                f"Boundary liquidity for {name}: {amount}"
                + (
                    f" (classification {measured.get('classification')})"
                    if measured.get("classification")
                    else ""
                )
                + "."
            )
    market_rows = [
        m for m in (report.get("market") or []) if isinstance(m, dict)
    ]
    if market_rows:
        row = market_rows[0]
        if measured is not None:
            row = next(
                (m for m in market_rows if m.get("pool") == measured.get("pool")),
                row,
            )
        volume = _fmt_amount(row.get("volume_usd"))
        trades = row.get("trade_count")
        if volume is not None or isinstance(trades, int):
            parts = []
            if volume is not None:
                parts.append(f"first-24h volume {volume}")
            if isinstance(trades, int):
                parts.append(f"{trades:,} trades")
            lines.append(
                f"Market for {name}: {'; '.join(parts)}"
                + (
                    " (partial — a lower bound, not the total)"
                    if row.get("volume_complete") is False
                    else ""
                )
                + "."
            )
    pools = [p for p in (identity.get("pools") or []) if isinstance(p, dict)]
    if pools:
        measured_count = sum(
            1
            for o in observations
            if not o.get("error") and o.get("boundary_liquidity_usd") is not None
        )
        lines.append(
            f"Pools discovered: {len(pools)}; "
            f"{measured_count} measured."
        )
    if len(lines) == 1:
        lines.append("The stored report contains no figures to quote.")
    return "\n\n".join(lines)
