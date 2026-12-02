"""Tests for timestamp normalisation. Synthetic fixtures only."""

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tailproof.experiments.timestamps import (  # noqa: E402
    TimestampError,
    coingecko_window,
    observation_time,
    parse_timestamp,
    to_iso,
    to_unix,
)


class TestParseTimestamp(unittest.TestCase):
    def test_iso_z(self):
        self.assertEqual(parse_timestamp("2026-10-27T19:13:28Z"),
                         datetime(2026, 10, 27, 19, 13, 28, tzinfo=timezone.utc))

    def test_iso_offset_converted_to_utc(self):
        # 19:13:28+01:00 is 18:13:28 UTC.
        self.assertEqual(parse_timestamp("2026-10-27T19:13:28+01:00"),
                         datetime(2026, 10, 27, 18, 13, 28, tzinfo=timezone.utc))

    def test_iso_fractional_seconds(self):
        self.assertEqual(parse_timestamp("2026-10-27T19:13:28.500Z"),
                         datetime(2026, 10, 27, 19, 13, 28, 500000,
                                  tzinfo=timezone.utc))

    def test_date_only_is_midnight_utc(self):
        self.assertEqual(parse_timestamp("2026-10-27"),
                         datetime(2026, 10, 27, 0, 0, 0, tzinfo=timezone.utc))

    def test_unix_seconds_int(self):
        self.assertEqual(parse_timestamp(1793128408),
                         datetime(2026, 10, 27, 19, 13, 28, tzinfo=timezone.utc))

    def test_unix_seconds_string(self):
        self.assertEqual(parse_timestamp("1793128408"),
                         datetime(2026, 10, 27, 19, 13, 28, tzinfo=timezone.utc))

    def test_unix_milliseconds_magnitude(self):
        self.assertEqual(parse_timestamp(1793128408000),
                         datetime(2026, 10, 27, 19, 13, 28, tzinfo=timezone.utc))

    def test_unix_zero_is_epoch(self):
        self.assertEqual(parse_timestamp(0),
                         datetime(1970, 1, 1, tzinfo=timezone.utc))

    def test_naive_datetime_rejected_by_default(self):
        with self.assertRaises(TimestampError):
            parse_timestamp(datetime(2026, 10, 27, 19, 13, 28))

    def test_naive_datetime_accepted_when_declared_utc(self):
        self.assertEqual(
            parse_timestamp(datetime(2026, 10, 27, 19, 13, 28),
                            assume_utc_naive=True),
            datetime(2026, 10, 27, 19, 13, 28, tzinfo=timezone.utc))

    def test_naive_iso_string_rejected(self):
        with self.assertRaises(TimestampError):
            parse_timestamp("2026-10-27T19:13:28")

    def test_garbage_rejected(self):
        with self.assertRaises(TimestampError):
            parse_timestamp("not a time")

    def test_empty_string_rejected(self):
        with self.assertRaises(TimestampError):
            parse_timestamp("  ")

    def test_negative_unix_rejected(self):
        with self.assertRaises(TimestampError):
            parse_timestamp(-1)

    def test_round_trip(self):
        dt = datetime(2026, 10, 27, 19, 13, 28, tzinfo=timezone.utc)
        self.assertEqual(parse_timestamp(to_iso(dt)), dt)
        self.assertEqual(parse_timestamp(to_unix(dt)), dt)


class TestObservationAndWindow(unittest.TestCase):
    def test_observation_time_is_creation_plus_24h(self):
        creation = datetime(2026, 10, 27, 19, 13, 28, tzinfo=timezone.utc)
        self.assertEqual(observation_time(creation),
                         datetime(2026, 10, 28, 19, 13, 28, tzinfo=timezone.utc))

    def test_coingecko_window_minute_caveat(self):
        # JOB case from the free-path report: T = creation+24h with a
        # 28-second partial minute.
        caveat = coingecko_window("2026-10-27T19:13:28Z",
                                  "2026-10-28T19:13:28Z")
        self.assertEqual(to_iso(caveat.effective_start), "2026-10-27T19:13:00Z")
        self.assertEqual(to_iso(caveat.effective_end), "2026-10-28T19:13:00Z")
        self.assertEqual(caveat.excluded_final_partial_seconds, 28)
        self.assertEqual(caveat.possible_pre_window_seconds, 28)

    def test_coingecko_window_on_minute_boundary_has_no_caveat(self):
        caveat = coingecko_window("2026-10-27T19:13:00Z",
                                  "2026-10-28T19:13:00Z")
        self.assertEqual(caveat.excluded_final_partial_seconds, 0)
        self.assertEqual(caveat.possible_pre_window_seconds, 0)

    def test_coingecko_window_end_before_start_rejected(self):
        with self.assertRaises(TimestampError):
            coingecko_window("2026-10-28T19:13:28Z", "2026-10-27T19:13:28Z")

    def test_coingecko_window_shorter_than_a_minute_rejected(self):
        with self.assertRaises(TimestampError):
            coingecko_window("2026-10-27T19:13:10Z",
                             "2026-10-27T19:13:40Z")


if __name__ == "__main__":
    unittest.main()
