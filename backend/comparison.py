"""Deterministic two-report comparison (Phase E Tier 1, 2.1).

Design: ``tailproof-four-tracks/phase-e/compare-design.md`` §§4–5.
A comparison is two COMPLETED investigation reports, placed side
by side, with field-level comparability stated explicitly — not
two sets of numbers pasted next to each other, and not a score.

Hard rules (from the design; violations are defects, not gaps):

- Both slots must be ``completed`` investigations. A ``running``
  or ``failed`` investigation cannot be a slot; creation refuses
  with a plain-language error (:class:`ComparisonError`).
- NO Signal A / volume-liquidity ratio comparison — Signal A is
  INCONCLUSIVE and frozen. No ratio field exists anywhere in
  this module. No risk ranking, no score, no winner, no verdict.
- A numeric difference is stated ONLY when both values were
  measured the same way over a compatible window with compatible
  coverage. Otherwise the row says WHY it cannot be compared.
- Staleness is stated on the record, not hidden. A slot older
  than :data:`STALE_AFTER_HOURS` (24h) makes the comparison
  ``partial``. The 24h threshold is a stated labelling rule for
  this record (the design requires staleness to be stated but
  sets no threshold); it is not a measurement rule.
- NO refresh: there is no re-investigation path here. ``basis``
  is ``stored-reports`` unless the caller explicitly passes
  ``fresh-reinvestigation`` (no caller does in Tier 1; the
  refresh endpoint is excluded from this build).

Field rows (§4.2): ``field``, ``value_a`` / ``value_b``,
``comparable`` (``yes`` / ``no`` / ``partial``),
``comparability_reason`` (when not ``yes``),
``classification_a`` / ``classification_b`` (evidence
classification of each value), ``difference`` (``higher`` /
``lower`` / ``equal`` / ``not-comparable`` — only when
``comparable`` is ``yes``).

Comparability mapping (§4.3), as implemented:

- ``identity.confidence`` — ``partial``: same confidence rules,
  but the evidence basis differs per token (code-MEDIUM is not
  spec-MEDIUM), so the label alone does not prove the same
  basis. (Design says "Yes, with caveats"; the three-valued
  field encodes that as ``partial`` with the caveat as the
  reason.)
- ``pools.discovered_count`` — ``partial``: provider-bounded
  discovery; comparable as discovery coverage, never as totals.
- ``market.trade_count`` / ``market.volume_24h_usd`` —
  ``yes`` only within the same window AND only when both windows
  are complete; ``partial`` when a window is PARTIAL
  (page-capped); ``no`` when windows differ or data is missing.
- ``market.completeness`` — ``yes``: a comparison of how much
  we know, always honest.
- ``liquidity.measurement_classification`` — ``yes``: the
  classification itself is directly comparable.
- ``liquidity.value_usd`` — ``yes`` ONLY when each report has
  exactly one observation and both are EXACT; otherwise ``no``
  with the classifications named.
- ``risk.observations`` — ``no``: no validated risk findings
  exist; there is nothing to compare.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

# A slot investigation older than this is labelled stale and the
# comparison is ``partial``. Stated labelling rule (see module
# docstring), not a measurement rule.
STALE_AFTER_HOURS = 24.0

# Evidence-classification mapping for a Route C classification.
_CLASSIFICATION_TO_EVIDENCE = {
    "EXACT": "VERIFIED",
    "APPROXIMATE": "OBSERVED",
    "UNAVAILABLE": "UNKNOWN",
}

_FIELD_ORDER = (
    "identity.confidence",
    "pools.discovered_count",
    "market.trade_count",
    "market.volume_24h_usd",
    "market.completeness",
    "liquidity.measurement_classification",
    "liquidity.value_usd",
    "risk.observations",
)


class ComparisonError(ValueError):
    """Plain-language refusal to build a comparison.

    ``status_code`` is 404 for an unknown investigation id, 400
    otherwise (not a completed investigation). Endpoints map it
    directly; tools return its message as ``{"error": ...}``.
    """

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None


def _age_hours(created_at: str | None, now: datetime) -> float | None:
    parsed = _parse_iso(created_at)
    if parsed is None:
        return None
    return max(0.0, (now - parsed).total_seconds() / 3600.0)


def _fmt_usd(value) -> str:
    """Format a stored USD figure for the difference summary.

    R5 (C3): the summary used to render raw Decimal strings
    (e.g. ``53796.66289089655007565247499``). Two decimals with
    thousands separators, matching the frontend's ``formatUsd``.
    An unparseable value renders verbatim — never a guessed
    figure, never zero.
    """
    parsed = _parse_decimal(value)
    if parsed is None:
        return str(value)
    return f"${parsed:,.2f}"


def _format_age(age_hours: float | None) -> str:
    if age_hours is None:
        return "age unknown"
    if age_hours < 1:
        return f"{int(age_hours * 60)}m ago"
    if age_hours < 48:
        return f"{age_hours:.1f}h ago"
    return f"{age_hours / 24:.1f}d ago"


def load_completed_investigation(store, investigation_id: str, label: str) -> dict:
    """Load a slot investigation, refusing anything not completed.

    ``label`` is ``"A"`` or ``"B"`` for the error message.
    Raises :class:`ComparisonError` (404 unknown; 400 running /
    failed / no stored report).
    """
    record = store.get_investigation(investigation_id)
    if record is None:
        raise ComparisonError(
            f"unknown investigation: {investigation_id}",
            status_code=404,
        )
    status = record.get("status")
    if status == "running":
        raise ComparisonError(
            f"Investigation {label} ({investigation_id}) is still "
            "running. Only completed investigations can be compared "
            "— please wait for it to finish and try again."
        )
    if status == "failed":
        raise ComparisonError(
            f"Investigation {label} ({investigation_id}) failed, so "
            "it produced no report to compare. "
            f"{record.get('error') or 'Try the investigation again.'}"
        )
    if status != "completed" or not isinstance(record.get("report"), dict):
        raise ComparisonError(
            f"Investigation {label} ({investigation_id}) has no "
            "completed report to compare."
        )
    return record


def _slot_meta(record: dict) -> dict:
    report = record.get("report") or {}
    identity = report.get("identity") or {}
    return {
        "investigation_id": record["investigation_id"],
        "mint": record.get("mint"),
        "name": identity.get("name"),
        "symbol": identity.get("symbol"),
        "created_at": record.get("created_at"),
        "verdict": record.get("verdict"),
    }


def _identity_confidence(report: dict) -> str | None:
    return (report.get("identity") or {}).get("confidence")


def _pools(report: dict) -> list:
    return (report.get("identity") or {}).get("pools") or []


def _market(report: dict) -> list:
    return [s for s in (report.get("market") or []) if isinstance(s, dict)]


def _observations(report: dict) -> list:
    return [
        o
        for o in (report.get("liquidity_observations") or [])
        if isinstance(o, dict)
    ]


def _market_aggregate(report: dict) -> dict:
    """Aggregate windowed market figures across a report's pools.

    Returns ``trade_count`` / ``volume_usd`` totals (None when any
    summary lacks them — missing data is never zero), the window
    set, and whether every window is complete.
    """
    summaries = _market(report)
    if not summaries:
        return {
            "trade_count": None,
            "volume_usd": None,
            "windows": (),
            "complete": False,
            "has_data": False,
        }
    trade_total = 0
    volume_total = Decimal("0")
    windows = set()
    complete = True
    for summary in summaries:
        windows.add((summary.get("from_iso"), summary.get("to_iso")))
        trade_count = summary.get("trade_count")
        volume = _parse_decimal(summary.get("volume_usd"))
        if trade_count is None or volume is None:
            return {
                "trade_count": None,
                "volume_usd": None,
                "windows": tuple(sorted(w for w in windows if w[0])),
                "complete": False,
                "has_data": False,
            }
        trade_total += int(trade_count)
        volume_total += volume
        if not summary.get("volume_complete"):
            complete = False
    return {
        "trade_count": trade_total,
        "volume_usd": volume_total,
        "windows": tuple(sorted(windows)),
        "complete": complete,
        "has_data": True,
    }


def _window_label(windows: tuple) -> str:
    if not windows:
        return "no measured window"
    parts = []
    for start, end in windows:
        parts.append(f"{start or '?'} → {end or '?'}")
    return "; ".join(parts)


def _completeness_label(report: dict) -> str:
    summaries = _market(report)
    if not summaries:
        return "no market window measured"
    complete = sum(1 for s in summaries if s.get("volume_complete"))
    if complete == len(summaries):
        return "complete"
    return f"PARTIAL ({complete} of {len(summaries)} windows complete)"


def _liquidity_classifications(report: dict) -> list[str]:
    classes = []
    for obs in _observations(report):
        if obs.get("error"):
            continue
        classification = obs.get("classification") or "UNCLASSIFIED"
        if classification not in classes:
            classes.append(classification)
    return sorted(classes)


def _row(
    field: str,
    value_a,
    value_b,
    comparable: str,
    classification_a: str,
    classification_b: str,
    reason: str | None = None,
    difference: str | None = None,
) -> dict:
    """One §4.2 field row. ``difference`` only when comparable yes."""
    return {
        "field": field,
        "value_a": value_a,
        "value_b": value_b,
        "comparable": comparable,
        "comparability_reason": reason,
        "classification_a": classification_a,
        "classification_b": classification_b,
        "difference": difference if comparable == "yes" else None,
    }


def _numeric_difference(a, b) -> str:
    if a is None or b is None:
        return "not-comparable"
    if a > b:
        return "higher"
    if a < b:
        return "lower"
    return "equal"


def compute_field_comparisons(record_a: dict, record_b: dict) -> dict:
    """Compute the §4.2 rows, difference summary and warnings.

    Pure function of two COMPLETED investigation records (callers
    validate with :func:`load_completed_investigation` first).
    Returns ``{"field_comparisons", "difference_summary",
    "comparability_warnings", "status", "staleness"}``.
    """
    report_a = record_a.get("report") or {}
    report_b = record_b.get("report") or {}
    rows: list[dict] = []

    # -- identity.confidence: partial (basis differs per token) ----
    conf_a = _identity_confidence(report_a)
    conf_b = _identity_confidence(report_b)
    rows.append(
        _row(
            "identity.confidence",
            conf_a,
            conf_b,
            "partial",
            "VERIFIED" if conf_a else "UNKNOWN",
            "VERIFIED" if conf_b else "UNKNOWN",
            reason=(
                "Same confidence rules, but the evidence basis "
                "differs per token (code-MEDIUM is not spec-MEDIUM); "
                "the label alone does not prove the same basis."
            ),
        )
    )

    # -- pools.discovered_count: partial (discovery coverage) -------
    pools_a = _pools(report_a)
    pools_b = _pools(report_b)
    rows.append(
        _row(
            "pools.discovered_count",
            len(pools_a),
            len(pools_b),
            "partial",
            "OBSERVED",
            "OBSERVED",
            reason=(
                "Discovery is provider-bounded "
                "(CoinGecko/GeckoTerminal); counts are 'pools found', "
                "never 'pools that exist'. Comparable as discovery "
                "coverage, not as total pools."
            ),
        )
    )

    # -- market.trade_count / market.volume_24h_usd -----------------
    agg_a = _market_aggregate(report_a)
    agg_b = _market_aggregate(report_b)
    market_reason = None
    market_comparable = None
    if not agg_a["has_data"] or not agg_b["has_data"]:
        market_comparable = "no"
        market_reason = (
            "One or both reports have no measured market window "
            "(trade count or volume UNKNOWN); missing data is never "
            "zero and cannot be compared."
        )
    elif agg_a["windows"] != agg_b["windows"]:
        market_comparable = "no"
        market_reason = (
            "Different measurement windows: A covers "
            f"{_window_label(agg_a['windows'])}, B covers "
            f"{_window_label(agg_b['windows'])}."
        )
    elif not agg_a["complete"] or not agg_b["complete"]:
        market_comparable = "partial"
        states = []
        for label, agg in (("A", agg_a), ("B", agg_b)):
            states.append(
                f"{label}'s market window is "
                f"{'complete' if agg['complete'] else 'PARTIAL (page-capped)'}"
            )
        market_reason = (
            "; ".join(states)
            + ". A PARTIAL window is a lower bound, not the window "
            "total, so the figures are not like-for-like."
        )
    else:
        market_comparable = "yes"
    trade_class_a = "OBSERVED" if agg_a["has_data"] else "UNKNOWN"
    trade_class_b = "OBSERVED" if agg_b["has_data"] else "UNKNOWN"
    rows.append(
        _row(
            "market.trade_count",
            agg_a["trade_count"],
            agg_b["trade_count"],
            market_comparable,
            trade_class_a,
            trade_class_b,
            reason=market_reason,
            difference=_numeric_difference(
                agg_a["trade_count"], agg_b["trade_count"]
            )
            if market_comparable == "yes"
            else None,
        )
    )
    rows.append(
        _row(
            "market.volume_24h_usd",
            str(agg_a["volume_usd"]) if agg_a["volume_usd"] is not None else None,
            str(agg_b["volume_usd"]) if agg_b["volume_usd"] is not None else None,
            market_comparable,
            trade_class_a,
            trade_class_b,
            reason=market_reason,
            difference=_numeric_difference(
                agg_a["volume_usd"], agg_b["volume_usd"]
            )
            if market_comparable == "yes"
            else None,
        )
    )

    # -- market.completeness: yes -----------------------------------
    comp_a = _completeness_label(report_a)
    comp_b = _completeness_label(report_b)
    rows.append(
        _row(
            "market.completeness",
            comp_a,
            comp_b,
            "yes",
            "OBSERVED",
            "OBSERVED",
            difference="equal" if comp_a == comp_b else "not-comparable",
        )
    )

    # -- liquidity.measurement_classification: yes ------------------
    classes_a = _liquidity_classifications(report_a)
    classes_b = _liquidity_classifications(report_b)
    value_a = ", ".join(classes_a) if classes_a else "none (no measurement)"
    value_b = ", ".join(classes_b) if classes_b else "none (no measurement)"
    rows.append(
        _row(
            "liquidity.measurement_classification",
            value_a,
            value_b,
            "yes",
            _CLASSIFICATION_TO_EVIDENCE.get(
                classes_a[0] if classes_a else None, "UNKNOWN"
            ),
            _CLASSIFICATION_TO_EVIDENCE.get(
                classes_b[0] if classes_b else None, "UNKNOWN"
            ),
            difference="equal" if classes_a == classes_b else "not-comparable",
        )
    )

    # -- liquidity.value_usd: yes only when both single + EXACT ----
    obs_a = [o for o in _observations(report_a) if not o.get("error")]
    obs_b = [o for o in _observations(report_b) if not o.get("error")]
    failed_a = any(o.get("error") for o in _observations(report_a))
    failed_b = any(o.get("error") for o in _observations(report_b))
    val_a = _parse_decimal(obs_a[0].get("boundary_liquidity_usd")) if len(obs_a) == 1 else None
    val_b = _parse_decimal(obs_b[0].get("boundary_liquidity_usd")) if len(obs_b) == 1 else None
    liq_reason = None
    liq_comparable = None
    if not obs_a or not obs_b:
        liq_comparable = "no"
        liq_reason = (
            "No liquidity measurement in one or both reports; a "
            "missing measurement is never zero."
        )
    elif failed_a or failed_b:
        liq_comparable = "no"
        liq_reason = (
            "A liquidity measurement failed in one or both reports, "
            "so no like-for-like value exists."
        )
    elif len(obs_a) != 1 or len(obs_b) != 1:
        liq_comparable = "no"
        liq_reason = (
            f"Multiple liquidity measurements per token "
            f"(A: {len(obs_a)}, B: {len(obs_b)}); there is no single "
            "like-for-like value to compare."
        )
    elif (
        obs_a[0].get("classification") != "EXACT"
        or obs_b[0].get("classification") != "EXACT"
    ):
        liq_comparable = "no"
        liq_reason = (
            f"A is {obs_a[0].get('classification') or 'UNCLASSIFIED'}, "
            f"B is {obs_b[0].get('classification') or 'UNCLASSIFIED'}; "
            "liquidity values are only comparable when both "
            "measurements are EXACT."
        )
    else:
        liq_comparable = "yes"
    rows.append(
        _row(
            "liquidity.value_usd",
            str(val_a) if val_a is not None else None,
            str(val_b) if val_b is not None else None,
            liq_comparable,
            _CLASSIFICATION_TO_EVIDENCE.get(
                obs_a[0].get("classification") if len(obs_a) == 1 else None,
                "UNKNOWN",
            ),
            _CLASSIFICATION_TO_EVIDENCE.get(
                obs_b[0].get("classification") if len(obs_b) == 1 else None,
                "UNKNOWN",
            ),
            reason=liq_reason,
            difference=_numeric_difference(val_a, val_b)
            if liq_comparable == "yes"
            else None,
        )
    )

    # -- risk.observations: no (nothing validated to compare) ------
    rows.append(
        _row(
            "risk.observations",
            None,
            None,
            "no",
            "UNKNOWN",
            "UNKNOWN",
            reason=(
                "No validated risk findings exist for either token; "
                "there is nothing to compare, and no ranking is drawn."
            ),
        )
    )

    # -- warnings, summary, staleness -------------------------------
    warnings = [
        f"{row['field']}: {row['comparability_reason']}"
        for row in rows
        if row["comparable"] != "yes" and row["comparability_reason"]
    ]
    summary = _difference_summary(record_a, record_b, rows)
    now = datetime.now(timezone.utc)
    age_a = _age_hours(record_a.get("created_at"), now)
    age_b = _age_hours(record_b.get("created_at"), now)
    stale_a = age_a is not None and age_a > STALE_AFTER_HOURS
    stale_b = age_b is not None and age_b > STALE_AFTER_HOURS
    staleness_note = (
        f"Slot A report created {record_a.get('created_at')} "
        f"({_format_age(age_a)}); slot B report created "
        f"{record_b.get('created_at')} ({_format_age(age_b)})."
    )
    if stale_a or stale_b:
        stale_labels = [
            label
            for label, stale in (("A", stale_a), ("B", stale_b))
            if stale
        ]
        if len(stale_labels) == 2:
            staleness_note += (
                " Slots A and B are stale (older than "
                f"{int(STALE_AFTER_HOURS)}h); the comparison is partial."
            )
        else:
            staleness_note += (
                f" Slot {stale_labels[0]} is stale (older than "
                f"{int(STALE_AFTER_HOURS)}h); the comparison is partial."
            )
    return {
        "field_comparisons": rows,
        "difference_summary": summary,
        "comparability_warnings": warnings,
        "status": "partial" if (stale_a or stale_b) else "complete",
        "staleness": {
            "slot_a_created_at": record_a.get("created_at"),
            "slot_b_created_at": record_b.get("created_at"),
            "slot_a_age_hours": age_a,
            "slot_b_age_hours": age_b,
            "slot_a_stale": stale_a,
            "slot_b_stale": stale_b,
            "note": staleness_note,
        },
    }


def _difference_summary(record_a: dict, record_b: dict, rows: list[dict]) -> str:
    """Deterministic template summary from the field rows.

    Fixed field order, fixed templates, no generated text. The
    summary states material differences and names every place the
    reports cannot be compared directly.
    """
    by_field = {row["field"]: row for row in rows}
    meta_a = _slot_meta(record_a)
    meta_b = _slot_meta(record_b)
    label_a = f"{meta_a['symbol'] or meta_a['mint'] or 'Token A'} (slot A)"
    label_b = f"{meta_b['symbol'] or meta_b['mint'] or 'Token B'} (slot B)"
    sentences = []

    conf = by_field["identity.confidence"]
    sentences.append(
        f"Identity confidence: {label_a} is {conf['value_a'] or 'UNKNOWN'}, "
        f"{label_b} is {conf['value_b'] or 'UNKNOWN'} "
        "(evidence basis differs per token; the labels alone do not "
        "prove the same basis)."
    )
    pools = by_field["pools.discovered_count"]
    sentences.append(
        f"{label_a} has {pools['value_a']} pool(s) discovered, "
        f"{label_b} has {pools['value_b']}; counts are discovery "
        "coverage, not totals."
    )
    trades = by_field["market.trade_count"]
    volume = by_field["market.volume_24h_usd"]
    if trades["comparable"] == "yes":
        direction = trades["difference"]
        sentences.append(
            f"Over the same complete window, {label_a} recorded "
            f"{trades['value_a']} trades and {_fmt_usd(volume['value_a'])} "
            f"volume, {label_b} recorded {trades['value_b']} trades "
            f"and {_fmt_usd(volume['value_b'])} volume — slot A's volume is "
            f"{direction}."
        )
    else:
        sentences.append(
            "Trade count and volume cannot be compared directly: "
            f"{trades['comparability_reason']}"
        )
    completeness = by_field["market.completeness"]
    sentences.append(
        f"Market coverage: {label_a} is {completeness['value_a']}, "
        f"{label_b} is {completeness['value_b']}."
    )
    liq_class = by_field["liquidity.measurement_classification"]
    sentences.append(
        f"Liquidity measurement: {label_a} is {liq_class['value_a']}, "
        f"{label_b} is {liq_class['value_b']}."
    )
    liq_value = by_field["liquidity.value_usd"]
    if liq_value["comparable"] == "yes":
        sentences.append(
            f"Boundary liquidity: {label_a} {_fmt_usd(liq_value['value_a'])}, "
            f"{label_b} {_fmt_usd(liq_value['value_b'])} — slot A's value is "
            f"{liq_value['difference']}."
        )
    else:
        sentences.append(
            "Liquidity value cannot be compared directly: "
            f"{liq_value['comparability_reason']}"
        )
    sentences.append(
        "No validated risk findings exist for either token; no "
        "ranking, score, or winner is drawn."
    )
    return " ".join(sentences)


def build_comparison(
    record_a: dict, record_b: dict, *, basis: str = "stored-reports"
) -> dict:
    """Build the stored comparison record (§4.1) from two reports.

    Callers validate the slots with
    :func:`load_completed_investigation` first. Pure: no store
    access, no new investigation, no provider call.
    """
    computed = compute_field_comparisons(record_a, record_b)
    now = _now_iso()
    return {
        "comparison_id": uuid.uuid4().hex,
        "slot_a_investigation_id": record_a["investigation_id"],
        "slot_b_investigation_id": record_b["investigation_id"],
        "slot_a": _slot_meta(record_a),
        "slot_b": _slot_meta(record_b),
        "basis": basis,
        "status": computed["status"],
        "field_comparisons": computed["field_comparisons"],
        "difference_summary": computed["difference_summary"],
        "comparability_warnings": computed["comparability_warnings"],
        "staleness": computed["staleness"],
        "created_at": now,
        "updated_at": now,
    }
