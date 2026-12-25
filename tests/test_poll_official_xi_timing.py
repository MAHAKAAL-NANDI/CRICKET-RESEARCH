import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from datetime import timedelta
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "poll_official_xi", Path(__file__).resolve().parents[1] / "scripts" / "poll_official_xi.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PollOfficialXITimingTests(unittest.TestCase):
    def test_ist_kickoff_has_one_hour_activation_boundary(self):
        kickoff = MODULE.parse_kickoff_ist({"date": "2026-12-26", "time": "12:35 PM IST"})
        self.assertEqual((kickoff - timedelta(hours=1)).isoformat(), "2026-12-26T11:35:00+05:30")

    def test_utc_kickoff_is_converted_not_relabelled(self):
        kickoff = MODULE.parse_kickoff_ist({"date": "2026-12-26", "time": "07:05 UTC"})
        self.assertEqual(kickoff.isoformat(), "2026-12-26T12:35:00+05:30")
        self.assertEqual((kickoff - timedelta(hours=1)).isoformat(), "2026-12-26T11:35:00+05:30")

    def test_polling_is_closed_before_one_hour_boundary(self):
        kickoff = MODULE.parse_kickoff_ist({"date": "2026-12-26", "time": "12:35 PM IST"})
        self.assertFalse(MODULE.xi_watch_window_open(kickoff, kickoff - timedelta(hours=1, seconds=1)))

    def test_polling_opens_exactly_one_hour_before_kickoff(self):
        kickoff = MODULE.parse_kickoff_ist({"date": "2026-12-26", "time": "12:35 PM IST"})
        self.assertTrue(MODULE.xi_watch_window_open(kickoff, kickoff - timedelta(hours=1)))

    def test_polling_remains_open_after_kickoff_until_xi_is_confirmed(self):
        kickoff = MODULE.parse_kickoff_ist({"date": "2026-12-26", "time": "12:35 PM IST"})
        self.assertTrue(MODULE.xi_watch_window_open(kickoff, kickoff + timedelta(hours=24)))

    def test_near_midnight_ist_keeps_previous_day_activation(self):
        kickoff = MODULE.parse_kickoff_ist({"date": "2026-12-27", "time": "12:15 AM IST"})
        self.assertEqual(kickoff.isoformat(), "2026-12-27T00:15:00+05:30")
        self.assertEqual((kickoff - timedelta(hours=1)).isoformat(), "2026-12-26T23:15:00+05:30")

    def test_zero_timeout_poller_runs_one_verification_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "research.json"
            data.write_text(json.dumps({
                "target_match": {
                    "date": "2020-01-01",
                    "time": "12:35 PM IST",
                    "competition": "T20",
                }
            }), encoding="utf-8")
            with patch.object(MODULE, "DATA", data), \
                 patch.object(MODULE.subprocess, "run") as run, \
                 patch.object(MODULE, "validate_official_xi", return_value=(False, "pending")), \
                 patch("sys.argv", ["poll_official_xi.py", "--timeout-seconds", "0"]):
                self.assertEqual(MODULE.main(), 0)
                run.assert_called_once()

    def test_missing_or_malformed_fixture_time_fails_closed(self):
        for fixture in (
            {"date": "2026-12-26"},
            {"date": "2026-12-26", "time": "not-a-time"},
            {"date": "bad-date", "time": "12:35 PM IST"},
        ):
            with self.subTest(fixture=fixture):
                with self.assertRaises(ValueError):
                    MODULE.parse_kickoff_ist(fixture)
