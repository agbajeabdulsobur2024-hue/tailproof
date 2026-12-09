"""LLM number validator tests (insight 05).

Covers: matching numbers pass; one wrong number triggers the
deterministic fallback; prose with no numbers is unaffected;
percentages, large numbers, and rounding; the skip rules (years,
horizons, dates, identifiers); and the assistant-level wiring —
a scripted provider writing a wrong figure gets its prose
replaced by the deterministic template, while a correct figure
passes through unchanged.
"""

from __future__ import annotations

import time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from backend.assistant import AssistantReply, ToolCall
from backend.main import create_app
from backend.number_validator import (
    collect_fact_numbers,
    deterministic_fallback_text,
    extract_numbers,
    facts_from_record,
    round_matches,
    validate_prose_numbers,
)
from backend.store import MemoryStore
from test_api import (
    JOB_MINT,
    JOB_POOL,
    _fake_report,
    _fake_runner,
    _test_config,
)
from test_assistant import ScriptedProvider, _completed_investigation


# -- fixtures ---------------------------------------------------------------

def _record():
    report = _fake_report(JOB_MINT)
    return {
        "investigation_id": "a" * 32,
        "mint": JOB_MINT,
        "status": "completed",
        "report": report,
        "evidence_entries": report["evidence_entries"],
    }


@pytest.fixture()
def facts():
    return facts_from_record(_record())


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.main.get_coingecko_usage_live",
        lambda config: {"used": 4723, "limit": 500000},
    )
    from backend.engine import _key_cache, _key_cache_lock

    with _key_cache_lock:
        _key_cache["value"] = {"used": 4723, "limit": 500000}
        _key_cache["at"] = time.monotonic()
    store = MemoryStore()
    app = create_app(
        config=_test_config(tmp_path),
        store=store,
        engine_runner=_fake_runner,
    )
    test_client = TestClient(app)
    test_client.store = store
    return test_client


# -- unit: matching numbers pass --------------------------------------------

def test_matching_numbers_pass(facts):
    result = validate_prose_numbers(
        "Liquidity for JOB: boundary liquidity $131859.82, "
        "classification EXACT.",
        facts,
    )
    assert result.ok
    assert result.checked == 1
    assert result.mismatches == []


def test_matching_volume_and_trade_count_pass(facts):
    result = validate_prose_numbers(
        "$53796.66 across 999 trades (PARTIAL lower bound).", facts
    )
    assert result.ok
    assert result.checked == 2


def test_prose_with_no_numbers_is_unaffected(facts):
    result = validate_prose_numbers(
        "The measurement is EXACT and the identity is MEDIUM.", facts
    )
    assert result.ok
    assert result.checked == 0


def test_comma_formatted_figure_matches(facts):
    result = validate_prose_numbers(
        "Boundary liquidity is $131,859.82.", facts
    )
    assert result.ok


# -- unit: one wrong number triggers the fallback ---------------------------

def test_one_wrong_number_fails(facts):
    result = validate_prose_numbers(
        "Liquidity for JOB: boundary liquidity $131859.81, "
        "classification EXACT.",
        facts,
    )
    assert not result.ok
    assert len(result.mismatches) == 1
    assert result.mismatches[0].prose.raw == "$131859.81"
    # The nearest fact is named, so the failure is auditable.
    assert result.mismatches[0].nearest_fact is not None


def test_wrong_number_among_right_numbers_still_fails(facts):
    result = validate_prose_numbers(
        "Volume $53796.66 across 999 trades; liquidity $100.00.", facts
    )
    assert not result.ok
    assert [m.prose.raw for m in result.mismatches] == ["$100.00"]


def test_invented_figure_with_no_fact_fails(facts):
    result = validate_prose_numbers(
        "The token has 42,000 holders.", facts
    )
    assert not result.ok


# -- unit: rounding -----------------------------------------------------------

def test_rounding_boundary(facts):
    # Stored boundary liquidity is 131859.82 (exact in the fake);
    # the real JOB value 131859.815231... rounds to .82, not .81.
    real_facts = collect_fact_numbers(
        {"boundary_liquidity_usd": "131859.8152311924669298374029"}
    )
    assert validate_prose_numbers("$131859.82", real_facts).ok
    assert not validate_prose_numbers("$131859.81", real_facts).ok
    # At 1dp the fact rounds to .8, so .8 passes and .9 fails.
    assert validate_prose_numbers("$131859.8", real_facts).ok
    assert not validate_prose_numbers("$131859.9", real_facts).ok


def test_rounding_more_decimals_than_stored(facts):
    # Prose showing more precision than the fact still matches
    # when the fact rounds to it: 53796.66 -> 53796.660 is the
    # same value at 3dp.
    assert validate_prose_numbers("$53796.660", facts).ok
    assert not validate_prose_numbers("$53796.661", facts).ok


# -- unit: percentages --------------------------------------------------------

def test_percent_matches_percent_units(facts):
    # side_gap_pct is stored as 1.45 (percent units).
    assert validate_prose_numbers("The side gap is 1.45%.", facts).ok
    assert not validate_prose_numbers("The side gap is 1.46%.", facts).ok


def test_percent_matches_fraction_units():
    fraction_facts = collect_fact_numbers({"gap": 0.0145})
    assert validate_prose_numbers("The side gap is 1.45%.", fraction_facts).ok
    assert not validate_prose_numbers("The side gap is 1.46%.", fraction_facts).ok


def test_bare_decimal_is_not_a_percent(facts):
    # "1.45" with no % sign matches the stored 1.45 as a plain
    # number; "0.0145" does not match the percent-units fact.
    assert validate_prose_numbers("The gap is 1.45.", facts).ok
    assert not validate_prose_numbers("The gap is 0.0145.", facts).ok


# -- unit: large numbers and magnitudes --------------------------------------

def test_magnitude_suffix_matches(facts):
    big = collect_fact_numbers({"fdv_usd": 6243865.19})
    assert validate_prose_numbers("FDV is about $6.24M.", big).ok
    assert not validate_prose_numbers("FDV is about $6.25M.", big).ok


def test_thousands_suffix_matches():
    facts_k = collect_fact_numbers({"holders": 53000})
    assert validate_prose_numbers("About 53k holders.", facts_k).ok
    assert not validate_prose_numbers("About 54k holders.", facts_k).ok


def test_word_magnitude_matches():
    facts_m = collect_fact_numbers({"volume_usd": 2500000})
    assert validate_prose_numbers("Volume was $2.5 million.", facts_m).ok


# -- unit: skip rules ----------------------------------------------------------

def test_years_horizons_dates_and_versions_are_skipped(facts):
    result = validate_prose_numbers(
        "In 2026, over the first 24 hours (rules 2026-12-03.3), "
        "the 7 day window showed $131859.82.",
        facts,
    )
    assert result.ok
    assert result.checked == 1  # only the dollar figure is checked
    assert result.skipped >= 3  # 2026, 24 hours, 7 day


def test_identifiers_are_not_numbers(facts):
    result = validate_prose_numbers(
        f"Mint {JOB_MINT} pool {JOB_POOL} has 1 pool.",
        facts,
    )
    assert result.ok
    # Only "1" (the pool count) is extracted: the mint/pool
    # digits are never numbers.
    assert result.checked == 1


def test_evidence_filename_digits_are_not_numbers(facts):
    result = validate_prose_numbers(
        "See 20261203T075142Z_boundary-trade-HAUVBmNt-52uZBtUy.json.",
        facts,
    )
    assert result.ok
    assert result.checked == 0


# -- unit: acceptance-case reproductions (0dc99a3, check 9) -----------------
# Live K1/J values from the autonomous-runtime acceptance lane
# (investigation bb551ef6e60546e1be637667710035ab): the stored
# report carries full-precision figures, and the LLM quoted them
# with space-separated thousands, slash/en-dash version strings
# and bare times. Before the fix both follow-ups fell back to
# the deterministic quote on every turn.

_LIVE_BOUNDARY = "131859.8152311924669298374029"
_LIVE_VOLUME = "903181.4792070998999720388575"
_LIVE_PRICE = (
    "0.00358850736091339073274097416403959030651279302901396426943998025"
)


def _live_facts():
    return collect_fact_numbers(
        {
            "boundary_liquidity_usd": _LIVE_BOUNDARY,
            "volume_usd": _LIVE_VOLUME,
            "trade_count": 16910,
            "current_price_usd": _LIVE_PRICE,
            "pools_total": 26,
            "measurable_count": 1,
        }
    )


def test_acceptance_k1_exact_figures_do_not_fall_back():
    # K1 boundary question, as the LLM drafted it: comma-separated
    # thousands, a bare time, a slash-date rules version, and the
    # rounded $131,860 form.
    result = validate_prose_numbers(
        "Boundary liquidity for JOB is $131,859.82 (classification EXACT). "
        "The boundary was measured at 19:13:28 UTC on 2026-10-28 "
        "under rules 2026/12/03.3. First-24h volume was $903,181.48 "
        "across 16,910 trades; roughly $131,860.",
        _live_facts(),
    )
    assert result.ok, result.to_dict()
    assert result.mismatches == []


def test_acceptance_k1_space_separated_thousands():
    result = validate_prose_numbers(
        "Boundary liquidity is $131 859.82. Volume $903 181.48 "
        "across 16 910 trades.",
        _live_facts(),
    )
    assert result.ok, result.to_dict()


def test_acceptance_k1_comma_space_separator():
    result = validate_prose_numbers(
        "Boundary liquidity is $131, 859.82; volume $903, 181.48.",
        _live_facts(),
    )
    assert result.ok, result.to_dict()


def test_acceptance_j_full_precision_price_matches_identical_fact():
    # J full-report question: the LLM quoted the stored price at
    # full precision and the volume rounded at 10 decimals.
    result = validate_prose_numbers(
        f"The current price is {_LIVE_PRICE}. "
        "Boundary liquidity $131,859.8152311924669298374029; "
        "volume $903,181.4792070999.",
        _live_facts(),
    )
    assert result.ok, result.to_dict()


def test_acceptance_wrong_long_figure_still_fails():
    # A long figure wrong in its last displayed digit is a
    # genuine mismatch: 903181.4792070998 is one unit in the
    # 10th decimal below the fact's rounding (…0999).
    assert not validate_prose_numbers(
        "Volume $903,181.4792070998.", _live_facts()
    ).ok
    assert not validate_prose_numbers(
        "Boundary liquidity $131,859.8152311924669298374028.",
        _live_facts(),
    ).ok


def test_acceptance_wrong_short_figure_still_fails():
    # The strict rounding rule stands below 6 displayed decimals.
    assert not validate_prose_numbers(
        "Boundary liquidity $131,859.81.", _live_facts()
    ).ok
    assert not validate_prose_numbers(
        "Volume $903,181.49.", _live_facts()
    ).ok


# -- unit: follow-up reproductions (bc7fcbf prod-verify, 9 Dec 2026) --------
# The first fix's three classes are gone live, but both follow-ups
# on the fresh record still fell back on residual classes: the
# K1 draft rendered the stored boundary figure digit-grouped
# across the decimal point, and the J draft leaked small-integer
# fragments from dates/times.

def test_acceptance_k1_digit_grouped_fraction_matches():
    # Live K1 on fresh 9ef16d7e: the LLM rendered the stored
    # boundary figure with narrow no-break spaces (U+202F)
    # across the decimal point — "131 859.815 231 192 466 929
    # 837 4029". Removing the grouping recovers the exact stored
    # figure, so the whole rendering is one number that matches.
    nbsp = "\u202f"
    grouped = nbsp.join(
        ["131", "859.815", "231", "192", "466", "929", "837", "4029"]
    )
    result = validate_prose_numbers(
        f"Boundary liquidity is {grouped}.", _live_facts()
    )
    assert result.ok, result.to_dict()
    assert result.checked == 1
    numbers, _ = extract_numbers(f"Boundary liquidity is {grouped}.")
    assert numbers[0].value == Decimal(_LIVE_BOUNDARY)
    assert numbers[0].decimals == 22
    # Plain spaces group the same way.
    result = validate_prose_numbers(
        "Boundary liquidity is 131 859.815 231 192 466 929 837 4029.",
        _live_facts(),
    )
    assert result.ok, result.to_dict()


def test_acceptance_k1_digit_grouped_fraction_wrong_tail_still_fails():
    # A grouped fraction wrong in its last displayed digit is a
    # genuine mismatch, not a tokenizer artefact.
    assert not validate_prose_numbers(
        "Boundary liquidity is 131 859.815 231 192 466 929 837 4028.",
        _live_facts(),
    ).ok
    assert not validate_prose_numbers(
        "Boundary liquidity is 131 859.815 231 192 466 929 837 4030.",
        _live_facts(),
    ).ok


# -- unit: tokenizer — separators, masks, fragments --------------------------

def test_space_separated_thousands_are_one_token():
    numbers, skipped = extract_numbers(
        "Liquidity $131 859.82 and volume $903 181.48 across 16 910 trades."
    )
    assert [n.raw for n in numbers] == [
        "$131 859.82",
        "$903 181.48",
        "16 910",
    ]
    assert numbers[0].value == Decimal("131859.82")
    assert numbers[1].value == Decimal("903181.48")
    assert numbers[2].value == Decimal("16910")
    assert skipped == 0


def test_comma_space_and_nbsp_separators_are_one_token():
    numbers, _ = extract_numbers("Liquidity $131, 859.82.")
    assert [n.raw for n in numbers] == ["$131, 859.82"]
    numbers, _ = extract_numbers("Liquidity $131\u00a0859.82.")
    assert [n.raw for n in numbers] == ["$131\u00a0859.82"]
    numbers, _ = extract_numbers("Liquidity $131\uff0c859.82.")
    assert [n.raw for n in numbers] == ["$131\uff0c859.82"]


def test_space_before_letter_magnitude():
    numbers, _ = extract_numbers("About $132 k.")
    assert len(numbers) == 1
    assert numbers[0].value == Decimal("132000")


def test_times_and_datetimes_are_masked():
    for text in (
        "Boundary time 19:13:28 UTC.",
        "Pool created 2026-12-03T19:18:01Z.",
        "Measured on 2026-10-28 19:13:28 UTC.",
        "As of 2026-12-09 13:56 UTC.",
    ):
        numbers, _ = extract_numbers(text)
        assert numbers == [], text


def test_slash_en_dash_and_short_versions_are_masked():
    for text in (
        "Under rules 2026/12/03.3.",
        "Under rules 2026\u201312\u201303.3.",
        "Rules 12-03.3 apply.",
    ):
        numbers, _ = extract_numbers(text)
        assert numbers == [], text


def test_zero_padded_fragments_are_skipped():
    numbers, skipped = extract_numbers("Version 03.3 and 09 pools.")
    assert numbers == []
    assert skipped == 2
    # A plain zero and a leading-decimal are still real numbers.
    numbers, _ = extract_numbers("0 pools measured and .5 SOL.")
    assert [n.raw for n in numbers] == ["0", ".5"]


def test_numbers_do_not_merge_across_lines():
    numbers, _ = extract_numbers("Volume 903\n181 trades.")
    assert [n.raw for n in numbers] == ["903", "181"]


def test_ungrouped_decimal_does_not_take_grouped_continuation():
    # The grouped integer part is what signals a grouped
    # rendering: a plain decimal followed by a separate 3-digit
    # count stays two numbers.
    numbers, _ = extract_numbers("Value 1.5 231.")
    assert [n.raw for n in numbers] == ["1.5", "231"]
    numbers, _ = extract_numbers("Price 0.0035 231 trades.")
    assert [n.raw for n in numbers] == ["0.0035", "231"]
    numbers, _ = extract_numbers("Ratio 2.5 100.")
    assert [n.raw for n in numbers] == ["2.5", "100"]


def test_grouped_decimal_does_not_swallow_following_count():
    # The continuation needs a full 3-digit group, so a grouped
    # figure followed by a short count keeps the count separate.
    numbers, _ = extract_numbers("Volume $903 181.48 16 910 trades.")
    assert [n.raw for n in numbers] == ["$903 181.48", "16 910"]
    numbers, _ = extract_numbers("Boundary $131 859.82 5 pools measured.")
    assert [n.raw for n in numbers] == ["$131 859.82", "5"]


def test_t_prefixed_and_z_suffixed_times_are_masked():
    for text in (
        "At T19:13:28Z the pool was live.",
        "Created 2026-10-27T19:13:28Z.",
        "Measured at 19:13:28Z.",
        "As of 19:13:28.5Z.",
    ):
        numbers, _ = extract_numbers(text)
        assert numbers == [], text


def test_month_name_dates_are_masked():
    for text in (
        "On October 28, 2026 the pool was created.",
        "On 28 October 2026 the pool was created.",
        "Oct 28 saw the launch.",
        "12 Dec 2026 was the date.",
        "Dec 12, 2026 was the date.",
        "On October 28th, 2026 the pool was created.",
        "On 28 October, 2026 the pool was created.",
        "Created Oct. 28, 2026.",
    ):
        numbers, _ = extract_numbers(text)
        assert numbers == [], text


def test_day_first_numeric_dates_are_masked():
    for text in (
        "Created 28/10/2026.",
        "Created 28/10/26.",
        "Created 28-10-2026.",
    ):
        numbers, _ = extract_numbers(text)
        assert numbers == [], text


# -- unit: facts collection -----------------------------------------------------

def test_facts_from_numeric_strings(facts):
    # The fake report stores figures as strings; they are facts.
    assert facts["liquidity_observations[0].boundary_liquidity_usd"] == Decimal(
        "131859.82"
    )


def test_facts_include_derived_counts(facts):
    assert facts["derived.pools_total"] == 1
    assert facts["derived.pools_measured"] == 1
    assert facts["derived.pools_identified_only"] == 0
    assert facts["derived.evidence_files"] == 1


def test_prose_only_walk_row_count_still_falls_back():
    # Follow-up decision (bc7fcbf prod-verify): "584 rows
    # examined" is the vault-walk row count, stated only in the
    # stored limitation prose ("584 rows examined",
    # src/tailproof/service.py:2381 renders walk.rows_seen into
    # the limitation string; LiquidityObservation in
    # src/tailproof/report.py:2334 carries walk_complete,
    # lp_event_count and unknown_event_count but no rows_seen).
    # The report exposes no 584 fact, so a correct restatement
    # of the limitation still falls back — that is the tripwire
    # working as designed, not a validator defect. The fix
    # belongs to the report owner: expose the count structurally
    # (LiquidityObservation + service.py construction) so future
    # records carry it as a fact. Stored records are immutable
    # snapshots and keep carrying it in prose only.
    obs_facts = collect_fact_numbers(
        {
            "liquidity_observations": [
                {
                    "walk_complete": True,
                    "lp_event_count": 0,
                    "unknown_event_count": 0,
                    "limitation": (
                        "The intervening vault walk over (boundary, T] "
                        "is complete: 584 rows examined, 0 LP events, "
                        "0 unknown events."
                    ),
                }
            ],
            "creator": {"pages_walked": 1059},
            "holder_census": {"pages_walked": 11},
            "transfer_trace": {"signatures_walked": 3409},
        }
    )
    result = validate_prose_numbers(
        "The vault walk is complete: 584 rows examined, "
        "0 LP events, 0 unknown events.",
        obs_facts,
    )
    assert not result.ok
    assert [m.prose.raw for m in result.mismatches] == ["584"]
    # The structurally exposed walk counts DO match — the
    # distinction is structural exposure, not "walk counts are
    # exempt". The sibling counts are different walks (1059
    # creator pages, 11 holder-census pages, 3409 transfer
    # signatures), never the vault-walk 584.
    assert validate_prose_numbers(
        "The creator walk covered 1059 pages.", obs_facts
    ).ok
    assert validate_prose_numbers(
        "The transfer trace walked 3409 signatures.", obs_facts
    ).ok


def test_walk_rows_examined_fact_matches_restatement():
    # Validator-584-fact (founder decision 9 Dec 2026): the
    # vault-walk row count is now a stored fact — field
    # walk_rows_examined on LiquidityObservation
    # (src/tailproof/report.py), populated from walk.rows_seen
    # (src/tailproof/service.py). A NEW record carrying it must let
    # a correct "584 rows examined" restatement pass. The old-record
    # behaviour is pinned by
    # test_prose_only_walk_row_count_still_falls_back above: stored
    # records keep falling back on the restatement, by design.
    record = _record()
    record["report"] = dict(record["report"])
    record["report"]["liquidity_observations"] = [
        dict(
            record["report"]["liquidity_observations"][0],
            walk_rows_examined=584,
        )
    ]
    facts = facts_from_record(record)
    assert facts["liquidity_observations[0].walk_rows_examined"] == Decimal(
        584
    )
    assert validate_prose_numbers(
        "The vault walk is complete: 584 rows examined, "
        "0 LP events, 0 unknown events.",
        facts,
    ).ok


def test_walk_rows_examined_wrong_count_still_fails():
    # The tripwire is unchanged: a wrong row count must still fail
    # even now that the true count is a fact. No epsilon, no
    # tolerance — 585 and 583 are not 584.
    record = _record()
    record["report"] = dict(record["report"])
    record["report"]["liquidity_observations"] = [
        dict(
            record["report"]["liquidity_observations"][0],
            walk_rows_examined=584,
        )
    ]
    facts = facts_from_record(record)
    result = validate_prose_numbers(
        "The vault walk examined 585 rows.", facts
    )
    assert not result.ok
    assert [m.prose.raw for m in result.mismatches] == ["585"]
    result = validate_prose_numbers(
        "The vault walk examined 583 rows.", facts
    )
    assert not result.ok
    assert [m.prose.raw for m in result.mismatches] == ["583"]


def test_round_matches_direct():
    numbers, _ = extract_numbers("$131859.82")
    assert round_matches(numbers[0], Decimal("131859.8152"))
    assert not round_matches(numbers[0], Decimal("131859.81"))


def test_validate_llm_prose_unions_two_records():
    from backend.number_validator import validate_llm_prose

    record_b = _record()
    record_b["report"] = dict(record_b["report"])
    record_b["report"]["liquidity_observations"] = [
        dict(
            record_b["report"]["liquidity_observations"][0],
            boundary_liquidity_usd="777.77",
        )
    ]
    # A figure from the SECOND report matches: paths are
    # per-record, so the first report's value does not shadow it.
    assert validate_llm_prose(
        "Liquidity is $777.77.", [_record(), record_b]
    ).ok
    assert validate_llm_prose("Liquidity is $131859.82.", [_record(), record_b]).ok
    assert not validate_llm_prose(
        "Liquidity is $888.88.", [_record(), record_b]
    ).ok


def test_validate_llm_prose_with_no_records_checks_nothing():
    from backend.number_validator import validate_llm_prose

    result = validate_llm_prose("Liquidity is $999999.99.", [])
    assert result.ok
    assert result.checked == 0


def test_digit_only_sha256_is_not_a_fact_and_never_raises():
    # Fixture hashes such as "1" * 64 are all digits; a naive
    # numeric-string rule would take them as 64-digit facts and
    # then raise InvalidOperation rounding them. They are
    # identifiers, never measurements.
    facts = collect_fact_numbers(
        {
            "evidence_entries": [
                {"filename": "x.json", "sha256": "1" * 64},
                {"filename": "y.json", "sha256": "0" * 64},
            ],
            "boundary_liquidity_usd": "131859.82",
        }
    )
    assert not any("sha256" in path for path in facts)
    assert validate_prose_numbers("$131859.82", facts).ok
    assert not validate_prose_numbers("$11111111111111111111.00", facts).ok


def test_long_decimal_price_rounds_without_error():
    facts = collect_fact_numbers(
        {
            "current_price_usd": (
                "0.00636529715867528046852889507093076406111010199588247504696086496"
            )
        }
    )
    assert validate_prose_numbers("The price is $0.00637.", facts).ok


# -- unit: deterministic fallback ----------------------------------------------

def test_deterministic_fallback_quotes_stored_figures():
    record = _record()
    result = validate_prose_numbers("Liquidity is $999999.99.", facts_from_record(record))
    text = deterministic_fallback_text(record, result.mismatches)
    assert "$999999.99" in text  # the rejected figure is named
    assert "$131,859.82" in text  # the stored figure is quoted
    assert "999 trades" in text
    assert "score" not in text.lower()
    assert "safe" not in text.lower()


def test_deterministic_fallback_with_no_figures():
    record = {"status": "completed", "report": {}}
    text = deterministic_fallback_text(record, [])
    assert "no figures to quote" in text


# -- assistant level ------------------------------------------------------------

def _ask_with_final_text(client, monkeypatch, inv, final_text):
    provider = ScriptedProvider(
        first=lambda messages: AssistantReply(
            text="",
            tool_calls=[
                ToolCall(
                    name="get_liquidity_observations",
                    arguments={"investigation_id": inv},
                )
            ],
            provider="fake-llm",
        ),
        final_text=final_text,
    )
    monkeypatch.setattr("backend.assistant._load_provider", lambda: provider)
    resp = client.post(
        "/api/assistant",
        json={
            "investigation_id": inv,
            "message": "What is happening with its liquidity?",
        },
    )
    assert resp.status_code == 200
    return resp.json()


def test_assistant_wrong_number_falls_back_to_template(client, monkeypatch):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask_with_final_text(
        client,
        monkeypatch,
        inv,
        "Liquidity for JOB: boundary liquidity $131859.81, "
        "classification EXACT.",
    )
    assert body["fallback"] is True
    assert body["fallback_reason"] == "number_validation"
    assert body["number_validation"]["ok"] is False
    # The rejected figure is named in the template, not silently
    # dropped — and the stored figure is quoted in its place.
    assert "Figure not matched to the stored report: $131859.81." in body["reply"]
    assert "$131,859.82" in body["reply"]
    assert "did not match the stored investigation report" in body["reply"]


def test_assistant_right_number_passes_through(client, monkeypatch):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask_with_final_text(
        client,
        monkeypatch,
        inv,
        "Liquidity for JOB: boundary liquidity $131859.82, "
        "classification EXACT.",
    )
    assert body["fallback"] is False
    assert "131859.82" in body["reply"]
    assert body["number_validation"]["ok"] is True
    assert body["number_validation"]["checked"] == 1


def test_assistant_exact_figures_in_live_forms_pass_through(client, monkeypatch):
    # The K1 follow-up as drafted live: space-separated thousands,
    # a bare time, a slash-date rules version. Before the fix this
    # fell back to the deterministic quote on every turn.
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask_with_final_text(
        client,
        monkeypatch,
        inv,
        "Boundary liquidity is $131 859.82 (classification EXACT). "
        "Measured at 19:13:28 UTC under rules 2026/12/03.3. "
        "Volume $53 796.66 across 999 trades.",
    )
    assert body["fallback"] is False
    assert body["number_validation"]["ok"] is True


def test_assistant_wrong_space_separated_figure_falls_back(client, monkeypatch):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask_with_final_text(
        client,
        monkeypatch,
        inv,
        "Boundary liquidity is $131 859.81.",
    )
    assert body["fallback"] is True
    assert body["fallback_reason"] == "number_validation"
    assert "$131,859.82" in body["reply"]


def test_assistant_prose_with_no_numbers_unaffected(client, monkeypatch):
    record = _completed_investigation(client)
    inv = record["investigation_id"]
    body = _ask_with_final_text(
        client,
        monkeypatch,
        inv,
        "The measurement is EXACT.",
    )
    assert body["fallback"] is False
    assert "The measurement is EXACT." in body["reply"]
    assert body["number_validation"]["checked"] == 0
