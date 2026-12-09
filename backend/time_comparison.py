"""Same-mint time comparison: what changed since the first memo.

Insight-programme lane 6 (time dimension). A one-shot memo is the
commodity; this module is the "second run" — it takes the stored
FIRST completed investigation for a mint and the stored LATEST
completed investigation for the same mint and states, field by
field, what changed since, with each figure carrying the timestamp
it was measured at.

Reuse, not rebuild:

- Persistence is the existing evidence store (``backend.store``):
  records are loaded with ``list_investigations`` /
  ``get_investigation`` — the same newest-first scan
  ``backend.main`` uses for its prior-record lookups. No second
  store, no second ledger, nothing new persisted here.
- The shared field rows (identity confidence, pool discovery,
  market window, liquidity boundary) are computed by
  ``backend.comparison.compute_field_comparisons`` — the Phase E
  Tier 1 comparability rules — with the slots relabelled
  first/latest. This module only adds the rows Tier 1 does not
  cover: holder concentration, mint/freeze authority, and the
  current-liquidity snapshot.
- The honesty model follows
  ``backend.monitoring.extract_observation``: anything absent is
  a gap, never synthesised, never zero-filled.

Hard rules (violations are defects, not gaps):

- Same mint only. Two different mints is a refusal, not a
  comparison.
- Only like-for-like measured figures. A figure measured in one
  run and not the other is shown as ``not measured in the first
  run`` / ``not measured in the latest run``, with that run's
  timestamp — never imputed, never carried forward silently.
  (One honest exception is labelled, not hidden: the holder
  census a run carries in from a prior record keeps the census's
  own ``observed_at_utc`` — the row states that timestamp and
  says the census was carried into the run, so the reader sees
  the measurement is older than the run.)
- A change is a measured difference, never a judgement. The
  summary uses only ``higher`` / ``lower`` / ``equal`` /
  ``different``. ``difference`` describes the FIRST value
  relative to the latest (the Tier 1 convention: in
  ``backend.comparison`` it describes slot A) — so "higher"
  means the first run's figure was the higher one. No
  "improved", "worsened", "better", "worse", no score, no
  verdict, no ranking, no safe/scam language.
- No Signal A field anywhere: no volume/liquidity ratio is
  computed, and the boundary liquidity and the market volume are
  never combined into one figure.
- "Current" figures (vault-balance current liquidity) are
  snapshots at their own ``observed_at`` — same method, different
  moments. That is the point of a time comparison, and the row
  states both timestamps. "Current" figures from a different
  method (the CoinGecko ``current_reserve_in_usd`` the engine
  itself warns is unreliable on long-tail pools) are NOT compared
  against vault-balance snapshots and do not appear as rows.
- Staleness: ``backend.comparison`` labels a slot older than 24h
  "stale" and downgrades the comparison to ``partial``. That rule
  is deliberately NOT applied here: the first run is supposed to
  be old — its age is the feature, not a defect. Run ages are
  reported in the slot meta; the record status is ``complete``
  whenever both slots are valid completed investigations and
  every row states its comparability.

Shape: the record mirrors ``backend.comparison.build_comparison``
(``field_comparisons`` rows, ``difference_summary``) with
first/latest slots instead of A/B, plus a per-row
``measured_at_first`` / ``measured_at_latest`` and a
``not_measured_in`` marker (``"first"`` / ``"latest"`` / ``None``).
No endpoint is wired here: ``backend.main`` is owned by another
in-flight lane, so the merge coordinator wires
``GET /api/time-comparison?mint=...`` onto
:func:`build_time_comparison_for_mint` (see
``web/lib/time-comparison.ts`` for the frontend contract).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from backend.comparison import (
    ComparisonError,
    compute_field_comparisons,
    load_completed_investigation,
)

# Words that would turn a measured difference into a judgement.
# The summary and every reason are checked against this list in
# tests; a row or summary containing one of them is a defect.
_JUDGEMENT_WORDS = (
    "improved",
    "worsened",
    "better",
    "worse",
    "safer",
    "riskier",
    "healthier",
    "unhealthier",
)

# Field order of the time-specific rows appended after the shared
# Tier 1 rows (which arrive in backend.comparison's fixed order).
_TIME_FIELD_ORDER = (
    "holders.top_10_share_pct",
    "holders.account_count",
    "mint.mint_authority",
    "mint.freeze_authority",
    "liquidity.current_usd",
)


class TimeComparisonError(ComparisonError):
    """Plain-language refusal to build a time comparison.

    Same contract as :class:`backend.comparison.ComparisonError`:
    ``status_code`` 404 for an unknown mint / no completed
    investigations, 400 otherwise. Endpoints map it directly.
    """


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


def _report(record: dict) -> dict:
    return record.get("report") or {}


def _generated_at(record: dict) -> str | None:
    """When the run's report was generated (else the run's start)."""
    return _report(record).get("generated_at_utc") or record.get("created_at")


def _slot_meta(record: dict, label: str) -> dict:
    report = _report(record)
    identity = report.get("identity") or {}
    return {
        "label": label,
        "investigation_id": record["investigation_id"],
        "mint": record.get("mint"),
        "name": identity.get("name"),
        "symbol": identity.get("symbol"),
        "created_at": record.get("created_at"),
        "generated_at_utc": _generated_at(record),
        "duration_s": record.get("duration_s"),
        "coingecko_calls_this_run": record.get("coingecko_calls_this_run"),
    }


def _validate_slot(record: dict, label: str) -> None:
    """Refuse anything that is not a completed investigation record."""
    status = record.get("status")
    investigation_id = record.get("investigation_id")
    if status == "running":
        raise TimeComparisonError(
            f"Investigation {label} ({investigation_id}) is still "
            "running. Only completed investigations can be compared "
            "— please wait for it to finish and try again."
        )
    if status == "failed":
        raise TimeComparisonError(
            f"Investigation {label} ({investigation_id}) failed, so "
            "it produced no report to compare. "
            f"{record.get('error') or 'Try the investigation again.'}"
        )
    if status != "completed" or not isinstance(record.get("report"), dict):
        raise TimeComparisonError(
            f"Investigation {label} ({investigation_id}) has no "
            "completed report to compare."
        )


def find_first_and_latest(store, mint: str) -> tuple[dict, dict]:
    """First and latest COMPLETED investigations for ``mint``.

    Same newest-first ``list_investigations(limit=1000)`` scan
    ``backend.main`` uses for its prior-record lookups; the scan
    is sorted oldest-first here so the first and last completed
    records for the mint are the pair. Running / failed records
    and other mints are ignored, never treated as slots.
    Raises :class:`TimeComparisonError` (404) when fewer than two
    completed investigations exist for the mint.
    """
    if not mint:
        raise TimeComparisonError(
            "no mint given: a time comparison needs a mint to look "
            "up its stored investigations.",
            status_code=404,
        )
    records = store.list_investigations(limit=1000)
    completed = [
        r
        for r in (records or [])
        if isinstance(r, dict)
        and r.get("mint") == mint
        and r.get("status") == "completed"
        and isinstance(r.get("report"), dict)
    ]
    completed.sort(key=lambda r: r.get("created_at") or "")
    if len(completed) < 2:
        raise TimeComparisonError(
            f"mint {mint} has {len(completed)} completed "
            "investigation(s) stored; a time comparison needs at "
            "least two — run the investigation again and try later.",
            status_code=404,
        )
    return completed[0], completed[-1]


def load_time_slots(
    store, first_id: str, latest_id: str
) -> tuple[dict, dict]:
    """Load two slots by id, refusing anything not completed.

    Thin wrapper over
    :func:`backend.comparison.load_completed_investigation` so
    the slot-validation wording stays identical to Tier 1.
    """
    first = load_completed_investigation(store, first_id, "first")
    latest = load_completed_investigation(store, latest_id, "latest")
    return first, latest


def _holder_census(report: dict) -> dict | None:
    """The run's holder census, or None when it was not measured.

    A census only counts as measured when it is present,
    ``status`` is ``complete`` and it carries no ``error`` — an
    incomplete or failed census is a gap, not a figure. The
    returned dict carries the census's own ``observed_at_utc``:
    a run may carry a census in from a prior record
    (``retrieved_from == "prior_investigation_record"``), in
    which case the measurement predates the run and the row says
    so instead of stamping the run's time on it.
    """
    census = report.get("holder_census")
    if not isinstance(census, dict):
        return None
    if census.get("error"):
        return None
    if census.get("status") != "complete":
        return None
    top_10 = _parse_decimal(census.get("top_10_share_pct"))
    account_count = census.get("account_count")
    if top_10 is None and account_count is None:
        return None
    return {
        "top_10_share_pct": top_10,
        "account_count": (
            int(account_count) if isinstance(account_count, int) else None
        ),
        "observed_at_utc": census.get("observed_at_utc"),
        "source": census.get("source"),
        "retrieved_from": census.get("retrieved_from"),
    }


def _solana_mint(report: dict) -> dict | None:
    """The run's on-chain mint facts, or None when not measured."""
    mint = report.get("solana_mint")
    if not isinstance(mint, dict):
        return None
    if mint.get("error"):
        return None
    return {
        "mint_authority": mint.get("mint_authority"),
        "freeze_authority": mint.get("freeze_authority"),
    }


def _current_liquidity(report: dict) -> dict | None:
    """The run's vault-balance current-liquidity snapshot, or None.

    Only the ``current_liquidity`` inside the liquidity
    observation counts — the CoinGecko ``current_reserve_in_usd``
    on the market row is a different method (and one the engine
    warns is unreliable on long-tail pools), so it is never used
    as this figure.
    """
    for obs in report.get("liquidity_observations") or []:
        if not isinstance(obs, dict) or obs.get("error"):
            continue
        current = obs.get("current_liquidity")
        if not isinstance(current, dict):
            continue
        value = _parse_decimal(current.get("liquidity_usd"))
        if value is None:
            continue
        return {
            "value_usd": value,
            "observed_at_utc": current.get("observed_at_utc"),
            "classification": current.get("classification") or "OBSERVED",
        }
    return None


def _authority_display(value) -> str:
    """``None`` authority is "disabled (none)"; else the address."""
    if value is None:
        return "disabled (none)"
    return str(value)


def _numeric_difference(a, b) -> str:
    if a is None or b is None:
        return "not-comparable"
    if a > b:
        return "higher"
    if a < b:
        return "lower"
    return "equal"


def _time_row(
    field: str,
    label: str,
    value_first,
    value_latest,
    measured_at_first: str | None,
    measured_at_latest: str | None,
    comparable: str,
    classification_first: str,
    classification_latest: str,
    reason: str | None = None,
    difference: str | None = None,
    not_measured_in: str | None = None,
) -> dict:
    """One time-comparison row. ``difference`` only when comparable."""
    return {
        "field": field,
        "label": label,
        "value_first": value_first,
        "value_latest": value_latest,
        "measured_at_first": measured_at_first,
        "measured_at_latest": measured_at_latest,
        "comparable": comparable,
        "comparability_reason": reason,
        "classification_first": classification_first,
        "classification_latest": classification_latest,
        "difference": difference if comparable == "yes" else None,
        "not_measured_in": not_measured_in,
    }


def _not_measured_row(
    field: str,
    label: str,
    *,
    missing: str,
    missing_run_generated_at: str | None,
    value_first,
    value_latest,
    measured_at_first: str | None,
    measured_at_latest: str | None,
    classification_first: str = "UNKNOWN",
    classification_latest: str = "UNKNOWN",
    note: str | None = None,
) -> dict:
    """Row for a figure measured in one run and not the other.

    ``missing`` is ``"first"`` or ``"latest"``; the reason names
    the unmeasured run and its timestamp — the figure is never
    imputed or carried forward silently. ``note`` is appended to
    the reason verbatim (provenance that qualifies the measured
    side, e.g. a carried-in census — see ``_carried_in_note``).
    """
    return _time_row(
        field,
        label,
        value_first,
        value_latest,
        measured_at_first,
        measured_at_latest,
        "no",
        classification_first,
        classification_latest,
        reason=(
            f"Not measured in the {missing} run "
            f"({missing_run_generated_at}); a missing measurement "
            "is never zero and cannot be compared."
            + (note or "")
        ),
        not_measured_in=missing,
    )


def _carried_in_note(census: dict | None, side: str) -> str:
    """Provenance note for a census a run carried in from a prior
    record (``retrieved_from == "prior_investigation_record"``).

    The census's own measurement timestamp then predates the run
    that carries it, and the row must say why — otherwise the
    reader sees an old timestamp with no explanation. Empty
    string when the census was measured by the run itself (or
    when there is no census). ``side`` is ``"first"`` or
    ``"latest"``, the run the census belongs to.
    """
    if not census:
        return ""
    if census.get("retrieved_from") != "prior_investigation_record":
        return ""
    return (
        f" The {side} run carried this census in from a prior "
        "record, so its measurement timestamp "
        f"({census.get('observed_at_utc')}) predates the "
        f"{side} run."
    )


def _shared_rows(record_first: dict, record_latest: dict) -> list[dict]:
    """Tier 1 rows, relabelled first/latest, with run timestamps.

    Comparability decisions come from
    ``backend.comparison.compute_field_comparisons`` unchanged;
    this only renames the slots and stamps each row with the run
    that measured it (the report's ``generated_at_utc``). The
    Tier 1 reasons name their slots "A"/"B"; those labels are
    translated to "the first run"/"the latest run" here, because
    "A" and "B" mean nothing on a time axis. The translation
    covers only the fixed template tokens Tier 1 emits.
    """
    computed = compute_field_comparisons(record_first, record_latest)
    generated_first = _generated_at(record_first)
    generated_latest = _generated_at(record_latest)
    rows = []
    for row in computed["field_comparisons"]:
        reason = row["comparability_reason"]
        if reason:
            reason = (
                reason.replace("slot A", "the first run")
                .replace("slot B", "the latest run")
                .replace("A's ", "the first run's ")
                .replace("B's ", "the latest run's ")
                .replace("A is ", "The first run is ")
                .replace("B is ", "the latest run is ")
            )
        rows.append(
            {
                "field": row["field"],
                "label": row["field"],
                "value_first": row["value_a"],
                "value_latest": row["value_b"],
                "measured_at_first": generated_first,
                "measured_at_latest": generated_latest,
                "comparable": row["comparable"],
                "comparability_reason": reason,
                "classification_first": row["classification_a"],
                "classification_latest": row["classification_b"],
                "difference": row["difference"],
                "not_measured_in": None,
            }
        )
    return rows


def _time_specific_rows(
    record_first: dict, record_latest: dict
) -> list[dict]:
    """Holder concentration, mint authority, current liquidity."""
    report_first = _report(record_first)
    report_latest = _report(record_latest)
    census_first = _holder_census(report_first)
    census_latest = _holder_census(report_latest)
    mint_first = _solana_mint(report_first)
    mint_latest = _solana_mint(report_latest)
    current_first = _current_liquidity(report_first)
    current_latest = _current_liquidity(report_latest)
    rows: list[dict] = []

    # -- holders.top_10_share_pct ----------------------------------
    if census_first is None and census_latest is None:
        rows.append(
            _time_row(
                "holders.top_10_share_pct",
                "Top-10 holders' share of supply",
                None,
                None,
                None,
                None,
                "no",
                "UNKNOWN",
                "UNKNOWN",
                reason=(
                    "Neither run measured a holder census; a missing "
                    "measurement is never zero and cannot be compared."
                ),
            )
        )
    elif census_first is None or census_latest is None:
        measured = census_first or census_latest
        value = (
            str(measured["top_10_share_pct"])
            if measured["top_10_share_pct"] is not None
            else None
        )
        rows.append(
            _not_measured_row(
                "holders.top_10_share_pct",
                "Top-10 holders' share of supply",
                missing="first" if census_first is None else "latest",
                missing_run_generated_at=_generated_at(record_first)
                if census_first is None
                else _generated_at(record_latest),
                value_first=value if census_first is not None else None,
                value_latest=value if census_latest is not None else None,
                measured_at_first=census_first["observed_at_utc"]
                if census_first
                else None,
                measured_at_latest=census_latest["observed_at_utc"]
                if census_latest
                else None,
                classification_first="OBSERVED"
                if census_first
                else "UNKNOWN",
                classification_latest="OBSERVED"
                if census_latest
                else "UNKNOWN",
                # The measured side's census may itself have been
                # carried in from a prior record — say so, so the
                # census timestamp predating the run is explained.
                note=_carried_in_note(
                    measured,
                    "first" if census_first is not None else "latest",
                ),
            )
        )
    else:
        carried = _carried_in_note(census_latest, "latest")
        source_note = None
        comparable = "yes"
        if census_first.get("source") != census_latest.get("source"):
            comparable = "partial"
            source_note = (
                "The two censuses came from different sources "
                f"({census_first.get('source')} vs "
                f"{census_latest.get('source')}); the shares are "
                "stated side by side, not treated as one series."
                + carried
            )
        rows.append(
            _time_row(
                "holders.top_10_share_pct",
                "Top-10 holders' share of supply",
                str(census_first["top_10_share_pct"])
                if census_first["top_10_share_pct"] is not None
                else None,
                str(census_latest["top_10_share_pct"])
                if census_latest["top_10_share_pct"] is not None
                else None,
                census_first["observed_at_utc"],
                census_latest["observed_at_utc"],
                comparable,
                "OBSERVED",
                "OBSERVED",
                reason=source_note or (carried.strip() or None),
                difference=_numeric_difference(
                    census_first["top_10_share_pct"],
                    census_latest["top_10_share_pct"],
                )
                if comparable == "yes"
                else None,
            )
        )

    # -- holders.account_count --------------------------------------
    if census_first is None and census_latest is None:
        rows.append(
            _time_row(
                "holders.account_count",
                "Token accounts counted in the census",
                None,
                None,
                None,
                None,
                "no",
                "UNKNOWN",
                "UNKNOWN",
                reason=(
                    "Neither run measured a holder census; a missing "
                    "measurement is never zero and cannot be compared."
                ),
            )
        )
    elif census_first is None or census_latest is None:
        measured = census_first or census_latest
        rows.append(
            _not_measured_row(
                "holders.account_count",
                "Token accounts counted in the census",
                missing="first" if census_first is None else "latest",
                missing_run_generated_at=_generated_at(record_first)
                if census_first is None
                else _generated_at(record_latest),
                value_first=measured["account_count"]
                if census_first is not None
                else None,
                value_latest=measured["account_count"]
                if census_latest is not None
                else None,
                measured_at_first=census_first["observed_at_utc"]
                if census_first
                else None,
                measured_at_latest=census_latest["observed_at_utc"]
                if census_latest
                else None,
                classification_first="OBSERVED"
                if census_first
                else "UNKNOWN",
                classification_latest="OBSERVED"
                if census_latest
                else "UNKNOWN",
                # As the top-10 row above: a carried-in census on
                # the measured side gets its provenance stated.
                note=_carried_in_note(
                    measured,
                    "first" if census_first is not None else "latest",
                ),
            )
        )
    else:
        rows.append(
            _time_row(
                "holders.account_count",
                "Token accounts counted in the census",
                census_first["account_count"],
                census_latest["account_count"],
                census_first["observed_at_utc"],
                census_latest["observed_at_utc"],
                "yes",
                "OBSERVED",
                "OBSERVED",
                difference=_numeric_difference(
                    census_first["account_count"],
                    census_latest["account_count"],
                ),
            )
        )

    # -- mint.mint_authority / mint.freeze_authority ----------------
    for field, label, key in (
        ("mint.mint_authority", "Mint authority", "mint_authority"),
        ("mint.freeze_authority", "Freeze authority", "freeze_authority"),
    ):
        if mint_first is None and mint_latest is None:
            rows.append(
                _time_row(
                    field,
                    label,
                    None,
                    None,
                    None,
                    None,
                    "no",
                    "UNKNOWN",
                    "UNKNOWN",
                    reason=(
                        "Neither run measured the on-chain mint "
                        "facts; a missing measurement is never zero "
                        "and cannot be compared."
                    ),
                )
            )
        elif mint_first is None or mint_latest is None:
            measured = mint_first or mint_latest
            rows.append(
                _not_measured_row(
                    field,
                    label,
                    missing="first" if mint_first is None else "latest",
                    missing_run_generated_at=_generated_at(record_first)
                    if mint_first is None
                    else _generated_at(record_latest),
                    value_first=_authority_display(measured[key])
                    if mint_first is not None
                    else None,
                    value_latest=_authority_display(measured[key])
                    if mint_latest is not None
                    else None,
                    measured_at_first=_generated_at(record_first)
                    if mint_first is not None
                    else None,
                    measured_at_latest=_generated_at(record_latest)
                    if mint_latest is not None
                    else None,
                    classification_first="OBSERVED"
                    if mint_first
                    else "UNKNOWN",
                    classification_latest="OBSERVED"
                    if mint_latest
                    else "UNKNOWN",
                )
            )
        else:
            same = mint_first[key] == mint_latest[key]
            rows.append(
                _time_row(
                    field,
                    label,
                    _authority_display(mint_first[key]),
                    _authority_display(mint_latest[key]),
                    _generated_at(record_first),
                    _generated_at(record_latest),
                    "yes",
                    "OBSERVED",
                    "OBSERVED",
                    difference="equal" if same else "different",
                )
            )

    # -- liquidity.current_usd --------------------------------------
    if current_first is None and current_latest is None:
        rows.append(
            _time_row(
                "liquidity.current_usd",
                "Current pool liquidity (vault balances)",
                None,
                None,
                None,
                None,
                "no",
                "UNKNOWN",
                "UNKNOWN",
                reason=(
                    "Neither run measured a vault-balance current "
                    "liquidity snapshot; a missing measurement is "
                    "never zero and cannot be compared."
                ),
            )
        )
    elif current_first is None or current_latest is None:
        measured = current_first or current_latest
        rows.append(
            _not_measured_row(
                "liquidity.current_usd",
                "Current pool liquidity (vault balances)",
                missing="first" if current_first is None else "latest",
                missing_run_generated_at=_generated_at(record_first)
                if current_first is None
                else _generated_at(record_latest),
                value_first=str(measured["value_usd"])
                if current_first is not None
                else None,
                value_latest=str(measured["value_usd"])
                if current_latest is not None
                else None,
                measured_at_first=current_first["observed_at_utc"]
                if current_first
                else None,
                measured_at_latest=current_latest["observed_at_utc"]
                if current_latest
                else None,
                classification_first=(
                    current_first["classification"]
                    if current_first
                    else "UNKNOWN"
                ),
                classification_latest=(
                    current_latest["classification"]
                    if current_latest
                    else "UNKNOWN"
                ),
            )
        )
    else:
        rows.append(
            _time_row(
                "liquidity.current_usd",
                "Current pool liquidity (vault balances)",
                str(current_first["value_usd"]),
                str(current_latest["value_usd"]),
                current_first["observed_at_utc"],
                current_latest["observed_at_utc"],
                "yes",
                current_first["classification"],
                current_latest["classification"],
                reason=(
                    "Each value is a snapshot at its own "
                    "measurement time, not the same moment."
                ),
                difference=_numeric_difference(
                    current_first["value_usd"], current_latest["value_usd"]
                ),
            )
        )
    return rows


def compute_time_rows(record_first: dict, record_latest: dict) -> list[dict]:
    """All rows: shared Tier 1 rows, then the time-specific rows."""
    return _shared_rows(record_first, record_latest) + _time_specific_rows(
        record_first, record_latest
    )


def _difference_summary(
    record_first: dict, record_latest: dict, rows: list[dict]
) -> str:
    """Deterministic template summary from the rows.

    Fixed field order, fixed templates, no generated text. Every
    sentence states a measured difference or names the place a
    figure was not measured; no sentence judges the change.
    """
    by_field = {row["field"]: row for row in rows}
    meta_first = _slot_meta(record_first, "first")
    meta_latest = _slot_meta(record_latest, "latest")
    name = meta_first["symbol"] or meta_first["mint"] or "This token"
    sentences = [
        f"First memo {meta_first['generated_at_utc']}; latest memo "
        f"{meta_latest['generated_at_utc']}."
    ]

    liq = by_field["liquidity.value_usd"]
    if liq["comparable"] == "yes":
        sentences.append(
            f"Boundary liquidity (the same historical moment, "
            f"creation+24h): ${liq['value_first']} in the first run, "
            f"${liq['value_latest']} in the latest run — the first "
            f"value is {liq['difference']}."
        )
    else:
        sentences.append(
            "Boundary liquidity cannot be compared directly: "
            f"{liq['comparability_reason']}"
        )
    pools = by_field["pools.discovered_count"]
    sentences.append(
        f"Pools discovered: {pools['value_first']} in the first run, "
        f"{pools['value_latest']} in the latest run; counts are "
        "discovery coverage, not totals."
    )
    trades = by_field["market.trade_count"]
    volume = by_field["market.volume_24h_usd"]
    if trades["comparable"] == "yes":
        sentences.append(
            f"Over the same complete window, the first run recorded "
            f"{trades['value_first']} trades and "
            f"${volume['value_first']} volume, the latest run "
            f"{trades['value_latest']} trades and "
            f"${volume['value_latest']} volume — the first run's volume "
            f"is {volume['difference']}."
        )
    else:
        sentences.append(
            "Trade count and volume cannot be compared directly: "
            f"{trades['comparability_reason']}"
        )
    top10 = by_field["holders.top_10_share_pct"]
    if top10["not_measured_in"] == "first":
        sentences.append(
            f"Top-10 holders' share of supply was not measured in "
            f"the first run; the latest run measured "
            f"{top10['value_latest']}% "
            f"(measured {top10['measured_at_latest']})."
        )
    elif top10["not_measured_in"] == "latest":
        sentences.append(
            f"Top-10 holders' share of supply was not measured in "
            f"the latest run; the first run measured "
            f"{top10['value_first']}% "
            f"(measured {top10['measured_at_first']})."
        )
    elif top10["comparable"] == "yes":
        sentences.append(
            f"Top-10 holders' share of supply: "
            f"{top10['value_first']}% in the first run, "
            f"{top10['value_latest']}% in the latest run — the "
            f"first value is {top10['difference']}."
        )
    else:
        sentences.append(
            "Top-10 holders' share of supply cannot be compared "
            f"directly: {top10['comparability_reason']}"
        )
    for field in ("mint.mint_authority", "mint.freeze_authority"):
        row = by_field[field]
        label = "Mint authority" if field.endswith("mint_authority") else (
            "Freeze authority"
        )
        if row["not_measured_in"]:
            sentences.append(
                f"{label} was not measured in the "
                f"{row['not_measured_in']} run; the "
                f"{'latest' if row['not_measured_in'] == 'first' else 'first'} "
                f"run measured it as "
                f"{row['value_latest'] if row['not_measured_in'] == 'first' else row['value_first']}."
            )
        elif row["difference"] == "equal":
            sentences.append(
                f"{label} is {row['value_first']} in both runs."
            )
        else:
            sentences.append(
                f"{label}: {row['value_first']} in the first run, "
                f"{row['value_latest']} in the latest run."
            )
    current = by_field["liquidity.current_usd"]
    if current["not_measured_in"] == "first":
        sentences.append(
            f"Current pool liquidity was not measured in the first "
            f"run; the latest run measured "
            f"${current['value_latest']} "
            f"(measured {current['measured_at_latest']})."
        )
    elif current["not_measured_in"] == "latest":
        sentences.append(
            f"Current pool liquidity was not measured in the latest "
            f"run; the first run measured "
            f"${current['value_first']} "
            f"(measured {current['measured_at_first']})."
        )
    elif current["comparable"] == "yes":
        sentences.append(
            f"Current pool liquidity: ${current['value_first']} "
            f"(measured {current['measured_at_first']}), "
            f"${current['value_latest']} (measured "
            f"{current['measured_at_latest']}) — the first value "
            f"is {current['difference']}."
        )
    else:
        sentences.append(
            "Current pool liquidity cannot be compared directly: "
            f"{current['comparability_reason']}"
        )
    sentences.append(
        "No score, ranking, or verdict is drawn from these figures."
    )
    return " ".join(sentences)


def build_time_comparison(
    record_first: dict, record_latest: dict, *, basis: str = "stored-reports"
) -> dict:
    """Build the time-comparison record from two stored reports.

    Pure: no store access, no new investigation, no provider
    call. Callers validate the slots first (or use
    :func:`build_time_comparison_for_mint`). The two records must
    be completed investigations for the SAME mint and must be
    different investigations.
    """
    _validate_slot(record_first, "first")
    _validate_slot(record_latest, "latest")
    mint_first = record_first.get("mint")
    mint_latest = record_latest.get("mint")
    if mint_first != mint_latest:
        raise TimeComparisonError(
            "a time comparison needs two investigations for the "
            f"same mint; the first run is for {mint_first}, the "
            f"latest run is for {mint_latest}."
        )
    if (
        record_first.get("investigation_id")
        == record_latest.get("investigation_id")
    ):
        raise TimeComparisonError(
            "the first and latest runs are the same investigation "
            f"({record_first.get('investigation_id')}); a time "
            "comparison needs two different runs."
        )
    rows = compute_time_rows(record_first, record_latest)
    summary = _difference_summary(record_first, record_latest, rows)
    for word in _JUDGEMENT_WORDS:
        if word in summary.lower():
            raise AssertionError(  # pragma: no cover - guard, not a path
                f"difference summary contains judgement word {word!r}"
            )
    now = _now_iso()
    created_first = _parse_iso(record_first.get("created_at"))
    created_latest = _parse_iso(record_latest.get("created_at"))
    gap_hours = None
    if created_first is not None and created_latest is not None:
        gap_hours = round(
            (created_latest - created_first).total_seconds() / 3600.0, 1
        )
    return {
        "time_comparison_id": uuid.uuid4().hex,
        "mint": mint_first,
        "first_investigation_id": record_first["investigation_id"],
        "latest_investigation_id": record_latest["investigation_id"],
        "first": _slot_meta(record_first, "first"),
        "latest": _slot_meta(record_latest, "latest"),
        "gap_hours": gap_hours,
        "basis": basis,
        "status": "complete",
        "field_comparisons": rows,
        "difference_summary": summary,
        "created_at": now,
        "updated_at": now,
    }


def build_time_comparison_for_mint(
    store, mint: str, *, basis: str = "stored-reports"
) -> dict:
    """Load the first + latest stored runs for ``mint`` and compare.

    The store lookup is the only impure step; the comparison
    itself is :func:`build_time_comparison`. Nothing is saved:
    the endpoint is a GET over stored reports and persists no
    record (the existing comparison store keys on
    ``comparison_id``, which a time record does not carry).
    """
    first, latest = find_first_and_latest(store, mint)
    return build_time_comparison(first, latest, basis=basis)
