import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from scripts.build_report import parse_fixture_kickoff, unique_recent_matches, merge_player_history_rows


class ReportPlayerHistoryMergeTests(unittest.TestCase):
    def test_fixture_kickoff_parses_12_hour_time_correctly(self):
        start = parse_fixture_kickoff({"date": "2026-12-28", "time": "1:45 PM IST"})
        self.assertEqual((start.hour, start.minute), (13, 45))

    def test_fixture_kickoff_parses_24_hour_time_correctly(self):
        start = parse_fixture_kickoff({"date": "2026-12-28", "time": "13:45"})
        self.assertEqual((start.hour, start.minute), (13, 45))

    def test_fixture_kickoff_preserves_explicit_utc_timezone(self):
        start = parse_fixture_kickoff({"date": "2026-12-28", "time": "13:45 UTC"})
        self.assertEqual(start.utcoffset().total_seconds(), 0)

    def test_partial_hub_rows_do_not_hide_retained_player_history(self):
        hub_rows = [
            {"date": "2026-01-02", "opponent": "Team A", "format": "T20",
             "batting": {"runs": 25}, "bowling": {}},
        ]
        retained_rows = [
            {"date": "2026-01-01", "opponent": "Team B", "format": "T20",
             "batting": {"runs": 40}, "bowling": {"wickets": 1}},
        ]
        merged = merge_player_history_rows(hub_rows, retained_rows)
        self.assertEqual(len(merged), 2)
        self.assertEqual({row["opponent"] for row in merged}, {"Team A", "Team B"})

    def test_distinct_t20_formats_on_same_date_and_opponent_are_preserved(self):
        rows = [
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20",
             "batting": {"runs": 35}, "bowling": {}},
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20I",
             "batting": {"runs": 12}, "bowling": {}},
        ]
        result = unique_recent_matches(rows)
        self.assertEqual(len(result), 2)
        self.assertEqual({row["format"] for row in result}, {"T20", "T20I"})

    def test_duplicate_provider_rows_merge_batting_and_bowling_details(self):
        rows = [
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20",
             "batting": {"runs": 35}, "bowling": {}},
            {"date": "2026-01-01", "opponent": "Opponent", "format": "T20",
             "batting": {}, "bowling": {"wickets": 2}},
        ]
        result = unique_recent_matches(rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["batting"]["runs"], 35)
        self.assertEqual(result[0]["bowling"]["wickets"], 2)


if __name__ == "__main__":
    unittest.main()
