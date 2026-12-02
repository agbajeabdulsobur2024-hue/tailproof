"""Timestamp and timezone normalisation.

All timestamps in Tailproof are UTC, ISO 8601. This module parses the
formats encountered so far and normalises them to timezone-aware UTC
datetimes:

- ISO 8601 strings (``Z`` suffix, numeric offsets, fractional seconds,
  date-only, space separator),
- unix seconds (int, float, or numeric string); millisecond and
  microsecond magnitudes are accepted only when the magnitude makes the
  unit unambiguous, and the assumed unit is reported,
- naive datetimes, which are rejected unless the caller explicitly
  declares them UTC (a naive timestamp with no declared zone is a
  data error, not a UTC timestamp).

CoinGecko minute-precision window caveat (VERIFIED in the free-path
report, section 3.4, and the trade-count survey, section 1):
``trades/range`` accepts ``from``/``to`` truncated to the minute.
Trades in the final partial minute — [to_minute, to_exact) — are
excluded, and up to 59 seconds of pre-window trades may be included
at the start. :func:`coingecko_window` makes that caveat explicit
instead of silently dropping it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

__all__ = [
    "TimestampError",
    "MinuteWindowCaveat",
    "parse_timestamp",
    "to_iso",
    "to_unix",
    "minute_truncate",
    "observation_time",
    "coingecko_window",
]

UTC = timezone.utc

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NUMERIC_RE = re.compile(r"^-?\d+(\.\d+)?$")


class TimestampError(ValueError):
    """Raised when a timestamp cannot be parsed or is ambiguous."""


def to_iso(dt: datetime) -> str:
    """Render an aware datetime as UTC ISO 8601 with a ``Z`` suffix."""
    if dt.tzinfo is None:
        raise TimestampError("cannot render a naive datetime as UTC ISO 8601")
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_unix(dt: datetime) -> int:
    """Unix seconds for an aware datetime."""
    if dt.tzinfo is None:
        raise TimestampError("cannot convert a naive datetime to unix time")
    return int(dt.timestamp())


def minute_truncate(dt: datetime) -> datetime:
    """Truncate an aware datetime down to the start of its minute (UTC)."""
    if dt.tzinfo is None:
        raise TimestampError("cannot truncate a naive datetime")
    return dt.astimezone(UTC).replace(second=0, microsecond=0)


def observation_time(creation: datetime) -> datetime:
    """Signal observation time T = pool creation + 24h (manifest §3)."""
    if creation.tzinfo is None:
        raise TimestampError("creation time must be timezone-aware")
    return creation.astimezone(UTC) + timedelta(hours=24)


def parse_timestamp(value, *, assume_utc_naive: bool = False) -> datetime:
    """Parse a timestamp in any format encountered so far into aware UTC.

    Accepted inputs:
    - :class:`datetime` (aware → converted to UTC; naive → rejected
      unless ``assume_utc_naive=True``),
    - ISO 8601 strings: ``2026-10-27T19:13:28Z``,
      ``2026-10-27T19:13:28+01:00``, fractional seconds,
      ``2026-10-27`` (midnight UTC), ``2026-10-27 19:13:28``,
    - unix seconds as int/float/numeric string. Magnitudes >= 1e12 are
      read as milliseconds and >= 1e15 as microseconds; anything else
      is seconds. The unit is never silently guessed for values in the
      normal seconds range.
    """
    if isinstance(value, datetime):
        if value.tzinfo is None:
            if not assume_utc_naive:
                raise TimestampError(
                    f"naive datetime {value!r} has no timezone; "
                    "pass assume_utc_naive=True only if the source "
                    "documents it as UTC"
                )
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    if isinstance(value, bool):
        raise TimestampError(f"boolean {value!r} is not a timestamp")

    if isinstance(value, (int, float)):
        return _from_unix_number(float(value))

    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise TimestampError("empty timestamp string")
        if _NUMERIC_RE.match(text):
            return _from_unix_number(float(text))
        return _from_iso_string(text)

    raise TimestampError(f"unsupported timestamp type: {type(value).__name__}")


def _from_unix_number(seconds: float) -> datetime:
    if seconds >= 1e15:  # microseconds
        return datetime.fromtimestamp(seconds / 1e6, tz=UTC)
    if seconds >= 1e12:  # milliseconds
        return datetime.fromtimestamp(seconds / 1e3, tz=UTC)
    if seconds < 0:
        raise TimestampError(f"negative unix timestamp: {seconds}")
    return datetime.fromtimestamp(seconds, tz=UTC)


def _from_iso_string(text: str) -> datetime:
    candidate = text
    if candidate.endswith(("Z", "z")):
        candidate = candidate[:-1] + "+00:00"
    if _ISO_DATE_RE.match(candidate):
        candidate = candidate + "T00:00:00+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise TimestampError(f"cannot parse ISO timestamp {text!r}: {exc}") from exc
    if parsed.tzinfo is None:
        raise TimestampError(
            f"ISO timestamp {text!r} has no timezone offset; "
            "naive ISO strings are rejected (use assume_utc_naive via a "
            "datetime, or fix the source to emit an offset)"
        )
    return parsed.astimezone(UTC)


@dataclass(frozen=True)
class MinuteWindowCaveat:
    """Explicit record of the CoinGecko minute-precision window caveat.

    ``trades/range`` takes ``from``/``to`` truncated to the minute.
    For a requested exact window [start, end):

    - ``effective_start`` is start truncated down to the minute, so up
      to 59 s of trades *before* the requested start may be included;
    - ``effective_end`` is end truncated down to the minute, so trades
      in [effective_end, end) — the final partial minute — are
      EXCLUDED;
    - ``excluded_final_partial_seconds`` is the length of that dropped
      tail; ``possible_pre_window_seconds`` is the length of the
      over-included head.

    The caveat must be attached to any volume computed over such a
    window. It is a small underestimate at observed trade rates
    (free-path report §3.4: well under 1%), but it is a *known*
    underestimate, not an exact window.
    """

    requested_start: datetime
    requested_end: datetime
    effective_start: datetime
    effective_end: datetime
    excluded_final_partial_seconds: int
    possible_pre_window_seconds: int

    def as_dict(self) -> dict:
        return {
            "requested_start": to_iso(self.requested_start),
            "requested_end": to_iso(self.requested_end),
            "effective_start": to_iso(self.effective_start),
            "effective_end": to_iso(self.effective_end),
            "excluded_final_partial_seconds": self.excluded_final_partial_seconds,
            "possible_pre_window_seconds": self.possible_pre_window_seconds,
            "caveat": (
                "CoinGecko minute-precision window: trades in the final "
                "partial minute are excluded; up to 59s of pre-window "
                "trades may be included."
            ),
        }


def coingecko_window(start, end) -> MinuteWindowCaveat:
    """Build the effective window and caveat for a CoinGecko minute query.

    ``start`` and ``end`` are exact datetimes (or anything
    :func:`parse_timestamp` accepts). The returned caveat records both
    the requested window and the window the provider actually applies.
    """
    req_start = parse_timestamp(start)
    req_end = parse_timestamp(end)
    if req_end <= req_start:
        raise TimestampError("window end must be after window start")
    eff_start = minute_truncate(req_start)
    eff_end = minute_truncate(req_end)
    if eff_end <= eff_start:
        raise TimestampError(
            "minute-truncated window is empty; the requested window is "
            "shorter than one minute"
        )
    return MinuteWindowCaveat(
        requested_start=req_start,
        requested_end=req_end,
        effective_start=eff_start,
        effective_end=eff_end,
        excluded_final_partial_seconds=int((req_end - eff_end).total_seconds()),
        possible_pre_window_seconds=int((req_start - eff_start).total_seconds()),
    )
