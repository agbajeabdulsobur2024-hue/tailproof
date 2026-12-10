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

Long decimals are compared exactly: all arithmetic in the
comparison runs in a context widened to the operands' digit
counts, so a stored price quoted at full precision
(``0.00358850736091339073274097416403959030651279302901396426943998025``)
is never truncated to the default 28 significant digits before
comparison (that truncation was a false positive on build
``0dc99a3``, acceptance check 9). The rounding rule stays
strict at every precision: a figure wrong in its last displayed
digit fails, so ``$131859.81`` and a 10-decimal ``903181.4792070998``
both fail against their facts.

WHAT IS CHECKED, AND WHAT IS SKIPPED
------------------------------------
Checked: every standalone number in the prose — dollar figures,
counts, percentages, prices, ratios.

Thousands separators: a comma, a comma followed by a space, a
space, a non-breaking/thin space, or a full-width comma between
3-digit groups (``$131,859.82``, ``$131, 859.82``,
``$131 859.82``) is one number. The space separator never
crosses a newline, so a number at the end of one line never
merges with a 3-digit number starting the next. A single-letter
magnitude may follow a space (``$132 k`` = $132,000).

Digit-grouped fractions: when the integer part is itself
thousands-grouped, the fraction may continue in 3-digit groups
(``131 859.815 231 192 466 929 837 4029`` is one number — the
stored boundary figure rendered grouped across the decimal
point). The continuation needs at least one full 3-digit group
after the decimal point, with an optional final ragged group of
1–4 digits (left-to-right grouping leaves the tail ragged).
An ungrouped decimal never takes a grouped continuation:
``1.5 231`` and ``0.0035 231 trades`` stay two numbers — the
grouped integer part is what signals a grouped rendering.

Skipped (documented, deliberate — these are not measured claims):

- ISO dates, datetimes and rules-version strings (``2026-12-03``,
  ``2026-12-03.3``, ``2026-12-03T19:18:01Z``), masked before
  extraction — with ``-``, ``/`` or en/em-dash separators, so a
  version quoted as ``2026/12/03.3`` or ``2026–12–03.3`` is
  masked too, as is the short month-day form (``12-03.3``).
- Bare times (``19:13:28``, ``13:56``), masked before extraction —
  including a bare ``T``-prefixed time (``T19:13:28Z``) and a
  trailing ``Z`` / numeric zone (``19:13:28Z``).
- Month-name dates, with or without a year (``October 28, 2026``,
  ``28 October 2026``, ``Oct 28``, ``12 Dec 2026``), and
  day-first numeric dates (``28/10/2026``, ``28-10-2026``),
  masked before extraction — their day/month digits are date
  fragments, never measurements.
- Zero-padded fragments (``03``, ``09``, ``03.3``): an integer
  part with a leading zero and more than one digit is a
  date/time/version fragment, never a measurement.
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
from decimal import Decimal, ROUND_HALF_UP, localcontext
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
    "retry_correction_text",
]

# ---------------------------------------------------------------------------
# Number extraction
# ---------------------------------------------------------------------------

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

# Dates, datetimes, times and version strings are not figures:
# mask them before extraction so their digits never become
# numbers. The old date-only mask let the live K1/J drafts
# through: the rules version quoted with slash/en-dash
# separators ("2026/12/03.3", "2026–12–03.3") or in short
# month-day form ("12-03.3") leaked "12" + "03.3", and bare
# times ("19:13:28") and ISO datetimes ("2026-12-03T19:18:01Z")
# leaked "19", "13", "18", "28" (acceptance check 9, build
# 0dc99a3). Masks are applied datetime-first so a date never
# leaves its time behind. The follow-up lane (bc7fcbf prod-verify)
# added the residual leaks: a bare T-prefixed time ("T19:13:28Z",
# where the T defeats the \b in _TIME_RE and only "13" escapes),
# month-name dates ("October 28, 2026", "Oct 28") and day-first
# numeric dates ("28/10/2026") all leaked their day/month.
_SEP_DATE = r"[-/\u2013\u2014]"
_DATETIME_RE = re.compile(
    r"\d{4}" + _SEP_DATE + r"\d{1,2}" + _SEP_DATE + r"\d{1,2}"
    r"(?:[T ]\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?"
    r"(?:\.\d+)?"
)
# A time with no date in front of it, with an optional T prefix
# ("T19:13:28Z" as quoted from a timestamp) and an optional
# trailing Z / numeric zone ("19:13:28Z"). The Z matters: without
# it the trailing \b fails on "28Z" and the match backtracks to
# "19:13", leaving ":28Z" behind.
_T_TIME_RE = re.compile(
    r"T\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)
_TIME_RE = re.compile(
    r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"
)
_SHORT_VERSION_RE = re.compile(r"\b\d{1,2}[-/]\d{1,2}\.\d+\b")

# Month-name dates, month-first or day-first, with or without a
# year ("October 28, 2026", "28 October 2026", "Oct 28",
# "12 Dec 2026", "Dec 12, 2026", "October 28th, 2026"). A month
# name followed by a day number is a date in this domain; the
# day it would otherwise leak is a date fragment, never a
# measurement.
_MONTHS = (
    r"(?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|"
    r"Sept|Sep|Oct|Nov|Dec)"
)
_MONTH_DATE_RE = re.compile(
    r"\b" + _MONTHS + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:\s*,?\s*\d{4})?\b"
    r"|\b\d{1,2}(?:st|nd|rd|th)?\s+" + _MONTHS + r"\.?(?:\s*,?\s*\d{4})?\b",
    re.IGNORECASE,
)

# Day-first numeric dates ("28/10/2026", "28-10-2026", and the
# slash form with a 2-digit year, "28/10/26"). Slash-only for the
# 2-digit year: a "a/b/c" in prose is a date, while a dashed
# "a-b-cc" is too easily a range or version fragment.
_DAY_FIRST_DATE_RE = re.compile(
    r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{2}\b"
)

# Separator characters stripped from a thousands-grouped integer
# part when computing the mantissa.
_SEPARATOR_STRIP_RE = re.compile(r"[,\s\uFF0C]")

# A thousands separator: a comma (optionally followed by a
# space), a space, a non-breaking/thin space, or a full-width
# comma. Restricted to non-newline whitespace so a number at the
# end of one line never merges with a 3-digit number starting
# the next; every group after the first is exactly 3 digits, so
# "1 2" never merges.
_THOUSANDS_SEP = r"(?:[,\uFF0C][ \t\u00a0]?|[ \t\u00a0\u202f\u2009])"

# Continuation of a digit-grouped fraction: after the decimal
# point, one or more separator + exactly-3-digit groups, with an
# optional final separator + 1-4 digit ragged group. Each 3-digit
# group must not be followed by another digit, so a ragged tail
# ("...837 4029") is never eaten 3 digits at a time. Applied
# only when the integer part is itself thousands-grouped (see
# extract_numbers): an ungrouped decimal never takes this.
_GROUPED_FRAC_CONT_RE = re.compile(
    r"(?:" + _THOUSANDS_SEP + r"\d{3}(?!\d))+"
    r"(?:" + _THOUSANDS_SEP + r"\d{1,4})?"
)

# A standalone number: optional $, digits with optional thousands
# separators or a leading-decimal form, optional decimals, optional
# magnitude (letter or word — the letter may follow a space,
# "$132 k"), optional %. The guards keep digits inside
# identifiers (addresses, hashes, filenames) out: a number may
# not touch a letter, digit or underscore on either side, and may
# not sit inside a longer decimal (``1.2.3``) — but a trailing
# sentence period is punctuation, not part of the number, so ``.``
# is only excluded when a digit follows it.
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?<!\d\.)"
    r"(?P<currency>\$)?"
    r"(?P<int>(?:\d{1,3}(?:" + _THOUSANDS_SEP + r"\d{3})+|\d+)|(?:\.\d+))"
    r"(?:\.(?P<frac>\d+))?"
    r"(?:[ \t]*(?P<magnitude>[kKmMbB]))?"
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
        """The full value the prose number claims.

        Computed in a context widened to the mantissa's digit
        count: a long decimal (e.g. a full-precision price) must
        not be truncated to the default 28 significant digits by
        the multiplication — the live J draft quoted the stored
        price exactly and the validator still flagged it, because
        ``mantissa * 1`` under the default context dropped the
        trailing digits (acceptance check 9).
        """
        precision = _wide_precision(self.mantissa, extra=4)
        with localcontext() as ctx:
            ctx.prec = precision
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
        and len(_SEPARATOR_STRIP_RE.sub("", number.raw.lstrip("$"))) == 4
    )


def _is_zero_padded_fragment(int_part: str) -> bool:
    """True for ``03``, ``09``, ``03.3`` — an integer part with a
    leading zero and more than one digit. That is a date, time or
    version fragment, never a measurement: prose quotes counts
    as ``3`` or ``9``, never ``03`` or ``09``. A leading-decimal
    form (``.5``) and a plain ``0`` are not fragments.
    """
    if int_part.startswith("."):
        return False
    digits = _SEPARATOR_STRIP_RE.sub("", int_part)
    return len(digits) > 1 and digits.startswith("0")


def _is_grouped_int(int_part: str) -> bool:
    """True when the integer part carries a thousands separator
    ("131 859", "131,859") — the signal of a digit-grouped
    rendering, as opposed to a plain integer ("131859", "1.5").
    """
    return any(not ch.isdigit() for ch in int_part)


def _is_horizon(text: str, number: ProseNumber) -> bool:
    tail = text[number.end:]
    return bool(_TIME_SUFFIX_RE.match(tail))


def _mask_non_figures(text: str) -> str:
    """Dates, datetimes, times and version strings blanked out.

    Each match is replaced by spaces of the same length so token
    positions are preserved. Datetime first (so a date never
    leaves its time behind), then T-prefixed times, then bare
    times, then month-name and day-first dates, then short
    month-day versions.
    """
    masked = _DATETIME_RE.sub(lambda m: " " * len(m.group(0)), text or "")
    masked = _T_TIME_RE.sub(lambda m: " " * len(m.group(0)), masked)
    masked = _TIME_RE.sub(lambda m: " " * len(m.group(0)), masked)
    masked = _MONTH_DATE_RE.sub(lambda m: " " * len(m.group(0)), masked)
    masked = _DAY_FIRST_DATE_RE.sub(lambda m: " " * len(m.group(0)), masked)
    masked = _SHORT_VERSION_RE.sub(lambda m: " " * len(m.group(0)), masked)
    return masked


def extract_numbers(text: str) -> tuple[list[ProseNumber], int]:
    """Extract checkable numbers from prose.

    Returns ``(numbers, skipped)``: ``numbers`` are the prose
    numbers to validate; ``skipped`` counts tokens dropped by the
    year / horizon / fragment rules above. ISO dates, datetimes,
    times and rules-version strings are masked before matching,
    so their digits never appear as numbers at all.
    """
    masked = _mask_non_figures(text)
    numbers: list[ProseNumber] = []
    skipped = 0
    # A manual scan (not finditer): a digit-grouped fraction
    # extends the match past its end (see below), and the next
    # search must start after the extension, not after the
    # regex match — otherwise the continuation groups are
    # re-tokenised as separate numbers.
    pos = 0
    while True:
        match = _NUMBER_RE.search(masked, pos)
        if match is None:
            break
        int_part = match.group("int")
        frac_part = match.group("frac") or ""
        end = match.end()
        # Digit-grouped fraction: when the integer part is itself
        # thousands-grouped, separator + 3-digit groups after the
        # decimal point continue the same number (the live K1
        # rendering "131 859.815 231 192 466 929 837 4029"). An
        # ungrouped decimal never extends: "1.5 231" stays two
        # numbers, and the continuation needs at least one full
        # 3-digit group, so "$903 181.48 16 910 trades" does not
        # swallow the following count.
        if frac_part and _is_grouped_int(int_part):
            cont = _GROUPED_FRAC_CONT_RE.match(masked, end)
            if cont:
                frac_part += cont.group(0)
                end = cont.end()
        if int_part.startswith("."):
            mantissa_text = int_part  # ".5" -> 0.5, decimals from frac
            decimals = len(int_part) - 1
            mantissa = Decimal(mantissa_text)
        else:
            digits_only = _SEPARATOR_STRIP_RE.sub("", int_part)
            frac_digits = _SEPARATOR_STRIP_RE.sub("", frac_part)
            mantissa_text = digits_only + (
                f".{frac_digits}" if frac_digits else ""
            )
            decimals = len(frac_digits)
            mantissa = Decimal(mantissa_text)
        magnitude = match.group("magnitude") or ""
        word_magnitude = match.group("word_magnitude") or ""
        multiplier = _MAGNITUDES.get(
            (magnitude or word_magnitude).lower(), Decimal("1")
        )
        number = ProseNumber(
            raw=masked[match.start():end],
            mantissa=mantissa,
            decimals=decimals,
            multiplier=multiplier,
            is_percent=bool(match.group("percent")),
            start=match.start(),
            end=end,
        )
        if (
            _is_zero_padded_fragment(int_part)
            or _is_year(number)
            or _is_horizon(masked, number)
        ):
            skipped += 1
            pos = end
            continue
        numbers.append(number)
        pos = end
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

def _wide_precision(*values: Decimal, extra: int = 4) -> int:
    """Context precision wide enough for exact arithmetic on ``values``.

    The default 28-digit context silently truncates long stored
    figures (a 65-digit price) on division and multiplication —
    that truncation was the identical-value false positive in
    acceptance check 9. The string constructor is exact, so the
    digits are all here; arithmetic must not drop them.
    """
    digits = 0
    for value in values:
        digits = max(digits, len(value.as_tuple().digits))
    return max(28, digits + extra)


def _rounded(value: Decimal, decimals: int) -> Decimal:
    """``value`` rounded to ``decimals`` places, ROUND_HALF_UP.

    Uses a local context wide enough for the value: a stored
    figure with more than 28 significant digits (e.g. a long
    price decimal) must round, never raise InvalidOperation
    from the default 28-digit context.
    """
    quantum = Decimal(1).scaleb(-decimals)  # 1 for 0dp, 0.01 for 2dp
    precision = max(28, len(value.as_tuple().digits) + decimals + 2)
    with localcontext() as ctx:
        ctx.prec = precision
        return value.quantize(quantum, rounding=ROUND_HALF_UP)


def round_matches(prose: ProseNumber, fact: Decimal) -> bool:
    """True when fact round-matches the prose number (see module doc).

    The scaling is done in a widened context: ``fact / multiplier``
    under the default 28-digit context truncated the stored price
    before rounding, so the identical full-precision price was
    flagged as a mismatch on build 0dc99a3.
    """
    precision = _wide_precision(
        fact, prose.mantissa, extra=prose.decimals + 4
    )
    with localcontext() as ctx:
        ctx.prec = precision
        scaled = fact / prose.multiplier
        if prose.is_percent:
            if _rounded(scaled, prose.decimals) == prose.mantissa:
                return True
            scaled = fact * Decimal("100") / prose.multiplier
        return _rounded(scaled, prose.decimals) == prose.mantissa


def _nearest_fact(prose: ProseNumber, facts: dict[str, Decimal]) -> tuple[Decimal | None, str | None]:
    """Closest fact to the prose value by relative distance, for reporting.

    Distances are computed in a widened context so a long stored
    figure is not truncated before the comparison (reporting
    only — matching never uses this).
    """
    best: Decimal | None = None
    best_path: str | None = None
    best_distance: Decimal | None = None
    target = prose.value
    precision = _wide_precision(target, extra=4)
    for value in facts.values():
        precision = max(precision, _wide_precision(value, extra=4))
    with localcontext() as ctx:
        ctx.prec = precision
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
# Validator-guided retry (R7)
# ---------------------------------------------------------------------------
# Founder decision 9 Dec 2026: when the validator rejects a draft
# for figure mismatches, retry ONCE with the exact stored figures
# as the correction, then re-validate. A rewrite that still
# mismatches keeps the exact-quote fallback — the tripwire is
# unchanged; only the correction text lives here, never the retry
# loop itself (that is the caller's job, in backend/assistant.py).

# A nearest stored figure is offered as the correction only when
# it is this close to the figure the draft wrote (relative
# distance): close enough to plausibly be the figure the draft
# meant — a slip, a rounding error, a one-row miscount. A figure
# farther away is NOT offered, so the model cannot swap in an
# unrelated stored figure for a claim the report does not support
# (the old-record 584 restatement: the nearest stored figure is
# the 999 trade count, 71% away, so no substitute is offered and
# the correction says to drop the figure). The threshold shapes
# the hint only; validation itself has no tolerance.
_RETRY_CLOSE_RELATIVE = Decimal("0.01")


def _relative_distance(prose_value: Decimal, fact_value: Decimal) -> Decimal:
    """``|fact - prose| / |prose|`` (exact Decimal arithmetic).

    A prose value of zero has no relative scale, so the distance
    is the fact's own magnitude (zero only when both are zero).
    """
    precision = _wide_precision(prose_value, fact_value, extra=4)
    with localcontext() as ctx:
        ctx.prec = precision
        if prose_value == 0:
            return abs(fact_value)
        return abs(fact_value - prose_value) / abs(prose_value)


def retry_correction_text(mismatches: list[Mismatch]) -> str:
    """Correction message for one validator-guided retry (R7).

    One line per mismatched figure: the figure as written, and —
    only when the nearest stored figure is close (see
    ``_RETRY_CLOSE_RELATIVE``) — that figure at its exact stored
    precision with its facts path, to be used only if the sentence
    was about that stored figure. A mismatch with no close stored
    figure is told to drop the figure, never to substitute
    another. Every other number in the draft is to be kept
    exactly as written. No new facts are introduced: the nearest
    fact is a stored figure the validator already computed.
    """
    lines = [
        "Your previous reply was set aside because these figures in it "
        "did not match the stored investigation report. Rewrite the same "
        "answer, keeping every other number exactly as you wrote it, "
        "with the figures below corrected:",
    ]
    for mismatch in mismatches:
        prose = mismatch.prose
        nearest = mismatch.nearest_fact
        if (
            nearest is not None
            and mismatch.nearest_path is not None
            and _relative_distance(prose.value, nearest)
            <= _RETRY_CLOSE_RELATIVE
        ):
            lines.append(
                f"- You wrote {prose.raw}. The closest stored figure is "
                f"{mismatch.nearest_path}: {nearest}. Use exactly this "
                "figure if your sentence was about that stored figure; "
                "otherwise remove the figure."
            )
        else:
            lines.append(
                f"- You wrote {prose.raw}. It matches no stored figure. "
                "Remove the figure from your answer; do not substitute "
                "a different figure."
            )
    lines.append(
        "Use only figures from the stored report, at the exact "
        "precision given above. Do not invent any figure."
    )
    return "\n".join(lines)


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
